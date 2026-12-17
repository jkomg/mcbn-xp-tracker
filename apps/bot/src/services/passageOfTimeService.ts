import fs from 'node:fs';
import path from 'node:path';
import { AttachmentBuilder, ChannelType, type Client, type GuildTextBasedChannel, type TextChannel, type NewsChannel } from 'discord.js';
import { fetchCurrentWeather, formatWeatherLine } from '../commands/weather';
import { errorToMessage, logEvent } from '../logger';
import { liveConfig } from '../liveConfig';
import { daysBetweenUtc, localParts, toDateOnly } from './dateCadence';
import {
  expectCalendarSource,
  rememberCalendarState,
  scheduleInCharge,
  transitionKey,
  transitionMessage,
  type CalendarSource,
  type CalendarState,
  type CalendarTransition,
} from './serverCalendar';
import { writeJsonStateFile } from './stateFile';

type ScheduledEventConfig = {
  name: 'sunrise' | 'sunset' | 'downtime';
  weekdayLocal: number;
  hourLocal: number;
  minuteLocal: number;
  anchorDate: string;
  cadenceWeeks: number;
  body: string;
  imageFile?: string;
};

export const PASSAGE_SUNSET_MESSAGE = `The kindred of Nashville once again rule the night. Now the predatory denizens of Music City continue their attempts to rebuild, while thralls bound to their masters serve their every whim, and unknowing mortals expose themselves to danger by roaming in the dark.

Those of you who have not completed your experience submissions, please do so when you get the chance! This night shall end in two weeks!`;

export const PASSAGE_SUNRISE_MESSAGE = `The sun rises over Music City as creatures of the night retreat into their havens. Post your experience submissions through the player portal (https://mcbn.jkomg.us/player/) and begin wrapping up active scenes! You may continue roleplaying in your current scene until the next night begins, and if you wish to still continue a scene, then please move it into to-be-continued!

The next night begins on Tuesday at noon CT, and will last until two Sundays from now!`;

export const PASSAGE_DOWNTIME_MESSAGE = `It's that time again! Time for server downtime! Happening every 8 weeks (4 IC nights), it's time to spend your character's XP in your Character Story ticket and also to roll on Projects (8 rolls, remember). We'll see you in your tickets!`;

export function getPassageMessage(name: 'sunrise' | 'sunset' | 'downtime'): string {
  if (name === 'sunset') {
    return PASSAGE_SUNSET_MESSAGE;
  }
  if (name === 'downtime') {
    return PASSAGE_DOWNTIME_MESSAGE;
  }
  return PASSAGE_SUNRISE_MESSAGE;
}

type PassageOfTimeConfig = {
  enabled: boolean;
  guildId?: string;
  channelId?: string;
  testMode: boolean;
  testChannelId?: string;
  intervalMs: number;
  timezone: string;
  mentionRoleIds: string[];
  events: ScheduledEventConfig[];
  /** Category IDs whose channels get a lightweight "new night" broadcast when the sunset event fires. */
  newNightBroadcastCategoryIds: string[];
  /**
   * The web app's Server Time (#501). From its cutover on, announcements come
   * from here and the env events above stop. Omitted: env events only.
   */
  calendarSource?: CalendarSource;
  /** Where posted keys and the calendar cursor persist. Defaults to data/passage-of-time-state.json. */
  statePath?: string;
};

type ServiceState = {
  postedKeys: string[];
  /** Last cutover the web app reported, so a web outage after it can't revive the env events. */
  cutoverAt?: string | null;
  /** The web app said the game restarts at the cutover: the env cadence stays silent before it. */
  restart?: boolean;
  /** Schedule transitions are announced through this instant. */
  calendarCursor?: string;
};

/** A cursor older than this is replaced by "now": the web caps its window at seven days. */
const MAX_CURSOR_AGE_MS = 7 * 24 * 60 * 60 * 1000;

const BOT_ROOT = path.resolve(__dirname, '..', '..');
const STATE_PATH = path.join(BOT_ROOT, 'data', 'passage-of-time-state.json');
const CYCLE_DAYS = 7;

function readState(statePath: string = STATE_PATH): ServiceState {
  try {
    const raw = fs.readFileSync(statePath, 'utf8');
    const parsed = JSON.parse(raw) as ServiceState;
    if (parsed && Array.isArray(parsed.postedKeys)) {
      return parsed;
    }
  } catch {
    // ignore
  }
  return { postedKeys: [] };
}

function writeState(state: ServiceState, statePath: string = STATE_PATH) {
  writeJsonStateFile(statePath, state);
}

function isCadenceDate(localDateKey: string, anchorDate: string, cadenceWeeks: number): boolean {
  const localDate = toDateOnly(localDateKey);
  const anchor = toDateOnly(anchorDate);
  if (!localDate || !anchor || cadenceWeeks < 1) {
    return false;
  }
  const delta = daysBetweenUtc(localDate, anchor);
  if (delta < 0) {
    return false;
  }
  return delta % (cadenceWeeks * CYCLE_DAYS) === 0;
}

function roleMentions(roleIds: string[]): string {
  const ids = roleIds.map((v) => String(v).trim()).filter((v) => /^\d{17,20}$/.test(v));
  return ids.map((id) => `<@&${id}>`).join(' ');
}

/**
 * Appends a current-conditions line to the sunset announcement, fetching
 * weather at the exact moment the new IC night begins (rather than lazily
 * on whoever first runs /weather) -- see icNightTracker.ts. Best-effort: a
 * weather-service hiccup must never block or fail the sunset announcement
 * itself, so any error here is logged and swallowed, returning the
 * original content unchanged.
 */
export async function appendSunsetWeather(content: string, now: Date): Promise<string> {
  try {
    const current = await fetchCurrentWeather(now);
    return `${content}\n\n${formatWeatherLine(current)}`;
  } catch (err) {
    logEvent('warn', 'passage_sunset_weather_failed', { error: errorToMessage(err) });
    return content;
  }
}

function isSendableChannelType(type: ChannelType): boolean {
  return (
    type === ChannelType.GuildText ||
    type === ChannelType.GuildAnnouncement ||
    type === ChannelType.PublicThread ||
    type === ChannelType.PrivateThread
  );
}

/**
 * Which channels the new-night broadcast should post to: sendable channel
 * types whose parent category is in the configured list. Pure and exported
 * so this selection logic is unit testable without mocking a full
 * discord.js Guild/channel collection.
 */
export function filterNewNightTargets<T extends { type: ChannelType; parentId?: string | null }>(
  channels: T[],
  categoryIds: string[],
): T[] {
  const categoryIdSet = new Set(categoryIds);
  return channels.filter(
    (c) => isSendableChannelType(c.type) && 'parentId' in c && categoryIdSet.has(c.parentId ?? ''),
  );
}

async function resolveTargetChannel(
  client: Client,
  guildId: string,
  channelId?: string,
  fallbackName?: string,
): Promise<GuildTextBasedChannel | null> {
  const guild = await client.guilds.fetch(guildId).catch((err) => {
    logEvent('warn', 'passage_resolve_guild_failed', { guildId, error: errorToMessage(err) });
    return null;
  });
  if (!guild) {
    return null;
  }

  if (channelId) {
    const channel = await guild.channels.fetch(channelId).catch((err) => {
      logEvent('warn', 'passage_resolve_channel_fetch_failed', { channelId, error: errorToMessage(err) });
      return null;
    });
    if (channel && isSendableChannelType(channel.type)) {
      return channel as TextChannel | NewsChannel;
    }
    if (channel) {
      logEvent('warn', 'passage_resolve_channel_wrong_type', { channelId, type: channel.type });
    }
  }

  if (!fallbackName) {
    return null;
  }

  const channels = await guild.channels.fetch();
  for (const channel of channels.values()) {
    if (!channel) {
      continue;
    }
    if (!isSendableChannelType(channel.type)) {
      continue;
    }
    if (channel.name.toLowerCase() === fallbackName.toLowerCase()) {
      return channel as TextChannel | NewsChannel;
    }
  }
  return null;
}

export class PassageOfTimeService {
  private readonly client: Client;
  private readonly config: PassageOfTimeConfig;
  private timer: NodeJS.Timeout | null = null;
  private running = false;
  private lastTickTime: Date;

  constructor(client: Client, config: PassageOfTimeConfig) {
    this.client = client;
    this.config = config;
    this.lastTickTime = new Date(Date.now() - config.intervalMs);
    if (config.calendarSource) expectCalendarSource();
  }

  start() {
    if (this.timer) {
      return;
    }
    if (!this.config.guildId) {
      logEvent('warn', 'passage_service_disabled_missing_guild');
      // Without a guild nothing is posted, but the calendar is still fetched so
      // the night key /weather and rumors rely on stays known.
      if (!this.config.calendarSource) return;
    }
    this.timer = setInterval(() => {
      void this.tick();
    }, this.config.intervalMs);
    this.timer.unref();
    void this.tick();
    logEvent('info', 'passage_service_started', {
      intervalMs: this.config.intervalMs,
      timezone: this.config.timezone,
      testMode: this.config.testMode,
      events: this.config.events.map((e) => ({
        name: e.name,
        weekdayLocal: e.weekdayLocal,
        hourLocal: e.hourLocal,
        minuteLocal: e.minuteLocal,
        cadenceWeeks: e.cadenceWeeks,
        anchorDate: e.anchorDate,
      })),
    });
  }

  stop() {
    if (!this.timer) {
      return;
    }
    clearInterval(this.timer);
    this.timer = null;
  }

  private get statePath(): string {
    return this.config.statePath ?? STATE_PATH;
  }

  /**
   * Ask the web app for Server Time. Updates the night key the weather and
   * rumor code use, and remembers the cutover. Returns null when the web app
   * can't be reached (or no source is configured).
   */
  private async fetchCalendar(after: Date, until: Date): Promise<CalendarState | null> {
    const source = this.config.calendarSource;
    if (!source) return null;
    try {
      const state = await source.getCalendarState(after, until);
      rememberCalendarState(state);
      if (state.clamped) {
        logEvent('warn', 'passage_calendar_window_clamped', { after: after.toISOString(), until: until.toISOString() });
      }
      return state;
    } catch (error) {
      logEvent('warn', 'passage_calendar_fetch_failed', { error: errorToMessage(error) });
      return null;
    }
  }

  private calendarCursor(state: ServiceState, now: Date): Date {
    const saved = state.calendarCursor ? Date.parse(state.calendarCursor) : Number.NaN;
    if (Number.isFinite(saved) && saved < now.getTime() && now.getTime() - saved <= MAX_CURSOR_AGE_MS) {
      return new Date(saved);
    }
    if (Number.isFinite(saved) && saved < now.getTime()) {
      // Down longer than the endpoint's window: replay the most it will
      // report rather than skipping the week before recovery.
      return new Date(now.getTime() - MAX_CURSOR_AGE_MS);
    }
    return new Date(now.getTime() - this.config.intervalMs);
  }

  /** Exposed for tests: one pass of the scheduler. */
  async runOnceForTests(now: Date): Promise<void> {
    await this.tick(now);
  }

  private async tick(now: Date = new Date()) {
    if (this.running) {
      return;
    }
    this.running = true;
    try {
      const state = readState(this.statePath);
      const cursor = this.calendarCursor(state, now);
      // Fetched even while announcements are switched off, so the night key
      // stays right for /weather and rumors.
      const calendar = await this.fetchCalendar(cursor, now);
      if (calendar) {
        state.cutoverAt = calendar.cutoverAt;
        state.restart = calendar.restart === true;
        // Saved now, before Discord is touched: a tick that fails to reach
        // Discord must not forget the cutover or the restart. The cursor is
        // left as it was, so nothing counts as announced.
        writeState(state, this.statePath);
      }

      if (!liveConfig.passageOfTimeEnabled) {
        // Switched off: let transitions pass unannounced rather than posting a
        // backlog when switched back on.
        if (calendar) {
          writeState({ ...state, calendarCursor: now.toISOString() }, this.statePath);
        }
        return;
      }

      const guildId = this.config.guildId;
      if (!guildId) {
        return;
      }
      const targetChannelId = this.config.testMode ? this.config.testChannelId : this.config.channelId;
      const channel = await resolveTargetChannel(
        this.client,
        guildId,
        targetChannelId,
        this.config.testMode ? 'bot-testing' : 'passage-of-time',
      );
      if (!channel) {
        logEvent('warn', 'passage_service_channel_missing', {
          guildId,
          channelId: targetChannelId,
          testMode: this.config.testMode,
        });
        return;
      }

      if (scheduleInCharge(state.cutoverAt, now)) {
        // From the cutover on, the web schedule decides. If the web app can't
        // be reached, post nothing and keep the cursor: the missed window is
        // asked for again next tick.
        if (calendar) {
          await this.postTransitions(channel, guildId, calendar.transitions, state);
          state.calendarCursor = now.toISOString();
          writeState(state, this.statePath);
        } else {
          logEvent('warn', 'passage_calendar_unavailable_holding', { cutoverAt: state.cutoverAt });
        }
        this.lastTickTime = now;
        return;
      }

      if (state.restart && state.cutoverAt) {
        // A new game starts at the cutover; the old cadence's nights don't
        // exist in it. Stay quiet until the web schedule takes over.
        logEvent('info', 'passage_quiet_before_restart', { cutoverAt: state.cutoverAt });
      } else {
        await this.postEnvEvents(channel, guildId, now, state);
      }
      if (calendar) {
        state.calendarCursor = now.toISOString();
        writeState(state, this.statePath);
      }
    } catch (error) {
      logEvent('warn', 'passage_service_error', { error: errorToMessage(error) });
    } finally {
      this.running = false;
    }
  }

  /** Post the web schedule's transitions, each once, oldest first. */
  private async postTransitions(
    channel: GuildTextBasedChannel,
    guildId: string,
    transitions: CalendarTransition[],
    state: ServiceState,
  ): Promise<void> {
    const posted = new Set(state.postedKeys);
    for (const transition of transitions) {
      const key = transitionKey(transition);
      if (posted.has(key)) continue;
      const mentionPrefix = this.config.testMode ? '' : roleMentions(this.config.mentionRoleIds);
      let content = transitionMessage(transition);
      if (mentionPrefix) content = `${mentionPrefix}\n\n${content}`;
      const opensNight = transition.kind === 'session_start';
      if (opensNight) {
        content = await appendSunsetWeather(content, new Date(transition.at));
      }
      const imageFile = this.imageFor(transition.kind === 'session_start' ? 'sunset'
        : transition.kind === 'session_end' ? 'sunrise' : 'downtime');
      await this.send(channel, content, imageFile);
      posted.add(key);
      // Saved after every post, so a failure part-way can't repeat earlier ones.
      state.postedKeys = Array.from(posted).slice(-1000);
      writeState(state, this.statePath);
      logEvent('info', 'passage_schedule_posted', {
        kind: transition.kind,
        at: transition.at,
        channelId: channel.id,
        testMode: this.config.testMode,
      });
      // The location channels hear about a new night only; never in downtime.
      if (opensNight && !this.config.testMode) {
        await this.broadcastNewNight(guildId);
      }
    }
  }

  private imageFor(name: 'sunrise' | 'sunset' | 'downtime'): string | undefined {
    return this.config.events.find((e) => e.name === name)?.imageFile;
  }

  private async send(channel: GuildTextBasedChannel, content: string, imageFile?: string): Promise<void> {
    if (imageFile && fs.existsSync(imageFile)) {
      const filename = path.basename(imageFile);
      const attachment = new AttachmentBuilder(imageFile, { name: filename });
      await channel.send({
        content,
        files: [attachment],
        embeds: [{ image: { url: `attachment://${filename}` } }],
      });
    } else {
      await channel.send({ content });
    }
  }

  /** The env cadence, used until the Server Time cutover. */
  private async postEnvEvents(channel: GuildTextBasedChannel, guildId: string, now: Date, state: ServiceState): Promise<void> {
    const parts = localParts(now, this.config.timezone);
    const prevParts = localParts(this.lastTickTime, this.config.timezone);
    this.lastTickTime = now;
    const posted = new Set(state.postedKeys);
    let postedCount = 0;

    for (const event of this.config.events) {
      if (!event.anchorDate || !/^\d{4}-\d{2}-\d{2}$/.test(event.anchorDate)) {
        continue;
      }
      if (parts.weekday !== event.weekdayLocal) {
        continue;
      }
      // Fire if the target time falls in the window (prevTick, now] — works regardless of tick alignment
      const targetMin = event.hourLocal * 60 + event.minuteLocal;
      const nowMin = parts.hour * 60 + parts.minute;
      const prevMin = prevParts.hour * 60 + prevParts.minute;
      if (nowMin < targetMin || prevMin >= targetMin) {
        continue;
      }
      if (!isCadenceDate(parts.dateKey, event.anchorDate, event.cadenceWeeks)) {
        continue;
      }

      const eventKey = `${event.name}:${parts.dateKey}`;
      if (posted.has(eventKey)) {
        continue;
      }

      const mentionPrefix = this.config.testMode ? '' : roleMentions(this.config.mentionRoleIds);
      let content = mentionPrefix ? `${mentionPrefix}\n\n${event.body}` : event.body;
      if (event.name === 'sunset') {
        content = await appendSunsetWeather(content, now);
      }

      await this.send(channel, content, event.imageFile);
      posted.add(eventKey);
      postedCount += 1;
      logEvent('info', 'passage_service_posted', {
        eventName: event.name,
        dateKey: parts.dateKey,
        channelId: channel.id,
        testMode: this.config.testMode,
      });

      if (event.name === 'sunset' && !this.config.testMode) {
        await this.broadcastNewNight(guildId);
      }
    }

    if (postedCount > 0) {
      state.postedKeys = Array.from(posted).slice(-1000);
      writeState(state, this.statePath);
    }
  }

  /**
   * Lightweight "a new night has begun" indicator posted to every channel
   * in the configured categories (city locations, Elysium, event locations,
   * active coteries) — distinct from the full sunset announcement in
   * #passage-of-time, which stays a single post. Gated live on
   * liveConfig.newNightBroadcastEnabled so staff can toggle it from the
   * dashboard without a restart; the category list itself is set at
   * construction (env-only).
   */
  private async broadcastNewNight(guildId: string): Promise<void> {
    if (!liveConfig.newNightBroadcastEnabled) return;
    const content = liveConfig.newNightBroadcastMessage;
    const missing: string[] = [];
    if (this.config.newNightBroadcastCategoryIds.length === 0) missing.push('category IDs (PASSAGE_NEW_NIGHT_BROADCAST_CATEGORY_IDS, env-only)');
    if (!content) missing.push('broadcast message');
    if (missing.length > 0) {
      // Fires at most once per sunset event (biweekly) — no rate-limiting needed, unlike the new-member gate's per-message checks.
      logEvent('warn', 'passage_new_night_broadcast_misconfigured', { missing });
      return;
    }

    const guild = await this.client.guilds.fetch(guildId).catch((err) => {
      logEvent('warn', 'passage_new_night_broadcast_guild_failed', { error: errorToMessage(err) });
      return null;
    });
    if (!guild) return;

    // Everything below is best-effort and must never throw out of this
    // method: broadcastNewNight() runs after the main sunset post already
    // succeeded, inside tick()'s event loop, before writeState() persists
    // the "already posted today" dedup key. An uncaught rejection here
    // (e.g. a transient channels.fetch() hiccup) would propagate up through
    // tick()'s outer catch, skip writeState(), and cause the full sunset
    // announcement in #passage-of-time to be resent on the next poll.
    try {
      const channels = await guild.channels.fetch();
      const targets = filterNewNightTargets(
        [...channels.values()].filter((c): c is NonNullable<typeof c> => c != null),
        this.config.newNightBroadcastCategoryIds,
      ) as TextChannel[];

      let sent = 0;
      for (const channel of targets) {
        try {
          await channel.send({ content });
          sent += 1;
        } catch (err) {
          logEvent('warn', 'passage_new_night_broadcast_channel_failed', {
            channelId: channel.id,
            error: errorToMessage(err),
          });
        }
        await new Promise((resolve) => setTimeout(resolve, 500));
      }
      logEvent('info', 'passage_new_night_broadcast_done', { guildId, targetCount: targets.length, sent });
    } catch (err) {
      logEvent('warn', 'passage_new_night_broadcast_failed', { guildId, error: errorToMessage(err) });
    }
  }
}
