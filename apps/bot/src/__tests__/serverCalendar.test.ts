import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { ChannelType } from 'discord.js';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const { mockLiveConfig } = vi.hoisted(() => ({
  mockLiveConfig: {
    passageOfTimeEnabled: true,
    newNightBroadcastEnabled: true,
    newNightBroadcastMessage: 'A new night.',
  },
}));

vi.mock('../config', () => ({
  config: {
    passageOfTimeTimezone: 'America/Chicago',
    passageSunsetWeekdayLocal: 2,
    passageSunsetHourLocal: 12,
    passageSunsetMinuteLocal: 0,
    passageSunsetAnchorDate: '2026-03-10',
  },
}));
vi.mock('../liveConfig', () => ({ liveConfig: mockLiveConfig }));
vi.mock('../commands/weather', () => ({
  fetchCurrentWeather: vi.fn().mockResolvedValue({}),
  formatWeatherLine: () => 'Weather: clear.',
}));

import { PassageOfTimeService } from '../services/passageOfTimeService';
import {
  expectCalendarSource,
  forgetCalendarStateForTests,
  formatCentral,
  rememberCalendarState,
  scheduleNightKey,
  transitionMessage,
  type CalendarState,
  type CalendarTransition,
} from '../services/serverCalendar';
import { activeIcNightKey } from '../services/sunsetSchedule';

const CUTOVER = '2027-01-11T12:00:00-06:00';

const nightStart = (n: number, at: string, sunriseFor: number | null): CalendarTransition => ({
  kind: 'session_start',
  at,
  nightNumber: n,
  sessionInStory: 1,
  sessionsPerStory: 6,
  storyInChronicle: 1,
  storiesPerChronicle: 4,
  sessionEndsAt: '2027-01-24T12:00:00-06:00',
  sunriseForNight: sunriseFor,
});

const downtimeStart: CalendarTransition = {
  kind: 'downtime_start',
  at: '2027-04-05T12:00:00-05:00',
  endsAt: '2027-04-12T12:00:00-05:00',
  storyInChronicle: 4,
  storiesPerChronicle: 4,
  chronicleEnds: true,
  sunriseForNight: 83,
};

const sessionEnd: CalendarTransition = {
  kind: 'session_end',
  at: '2027-01-24T12:00:00-06:00',
  nightNumber: 78,
  sessionInStory: 1,
  storyInChronicle: 1,
  daytimeUntil: '2027-01-25T12:00:00-06:00',
  nextIsDowntime: false,
};

function state(overrides: Partial<CalendarState> = {}): CalendarState {
  return { scheduleActive: true, cutoverAt: CUTOVER, nightKey: '2027-01-11', transitions: [], ...overrides };
}

describe('announcement text', () => {
  it('opens a night with its story position, when it ends, and sunrise for the last one', () => {
    const text = transitionMessage(nightStart(78, CUTOVER, 77));
    expect(text).toContain('**Night 78 begins** (Story 1 of 4, session 1 of 6)');
    expect(text).toContain('until Sunday, Jan 24, 12 PM CT');
    expect(text).toContain('Sunrise for Night 77');
    expect(text).toContain("Storyteller plot scenes may continue at the Storyteller's discretion");
  });

  it('a night after downtime has no sunrise line', () => {
    expect(transitionMessage(nightStart(84, '2027-04-12T12:00:00-05:00', null))).not.toContain('Sunrise for');
  });

  it('ends a session on Sunday with daytime rules, separate from Monday sunrise', () => {
    const text = transitionMessage(sessionEnd);
    expect(text).toContain('**Night 78 has ended.**');
    expect(text).toContain('Daytime until Monday, Jan 25, 12 PM CT');
    expect(text).toContain('No new scenes or hunts');
    expect(text).toContain('Scenes already underway may continue');
    expect(text).not.toContain('Sunrise for');
  });

  it('starts downtime with the chronicle year and no invented project-roll rule', () => {
    const text = transitionMessage(downtimeStart);
    expect(text).toContain("Story 4 of 4 is over, and with it the chronicle's year");
    expect(text).toContain('#character-diaries');
    expect(text).toContain('Sunrise for Night 83');
    expect(text).toContain('The next story begins Monday, Apr 12, 12 PM CT');
    expect(text).not.toMatch(/roll/i);
  });

  it('formats Central noon on both sides of daylight saving', () => {
    expect(formatCentral('2027-03-08T18:00:00Z')).toBe('Monday, Mar 8, 12 PM CT');
    expect(formatCentral('2027-03-22T17:00:00Z')).toBe('Monday, Mar 22, 12 PM CT');
  });
});

describe('night key', () => {
  afterEach(() => forgetCalendarStateForTests());

  it('comes from the env cadence until the cutover, then from the web schedule', () => {
    rememberCalendarState({ cutoverAt: CUTOVER, nightKey: '2027-01-11' });
    expect(scheduleNightKey(new Date('2027-01-11T17:59:59Z'))).toBeUndefined();
    expect(scheduleNightKey(new Date('2027-01-11T18:00:00Z'))).toBe('2027-01-11');
    // Before the cutover, the legacy key: the last Tuesday-noon sunset.
    expect(activeIcNightKey(new Date('2026-12-30T18:00:00Z'))).toBe('2026-12-29');
    expect(activeIcNightKey(new Date('2027-01-20T18:00:00Z'))).toBe('2027-01-11');
  });

  it('is unknown, not the env guess, while a configured calendar has not answered yet', () => {
    expectCalendarSource();
    // 2027-01-20 under the env cadence would be 2027-01-12 (a Tuesday sunset);
    // the schedule says 2027-01-18. Unknown makes the rumor worker hold.
    expect(scheduleNightKey(new Date('2027-01-20T18:00:00Z'))).toBeNull();
    expect(activeIcNightKey(new Date('2027-01-20T18:00:00Z'))).toBeNull();
    rememberCalendarState({ cutoverAt: CUTOVER, nightKey: '2027-01-18' });
    expect(activeIcNightKey(new Date('2027-01-20T18:00:00Z'))).toBe('2027-01-18');
  });

  it('is unknown, not the ended night, from the next night until refreshed', () => {
    rememberCalendarState({ cutoverAt: CUTOVER, nightKey: '2027-01-11', nightKeyUntil: '2027-01-25T12:00:00-06:00' });
    expect(activeIcNightKey(new Date('2027-01-25T17:59:59Z'))).toBe('2027-01-11');
    // Web down, or the minutes before the next tick: don't hand out the old night.
    expect(activeIcNightKey(new Date('2027-01-25T18:00:00Z'))).toBeNull();
    expect(activeIcNightKey(new Date('2027-01-26T18:00:00Z'))).toBeNull();
  });

  it('stays on the env cadence while no cutover is set', () => {
    rememberCalendarState({ cutoverAt: null, nightKey: '2026-12-29' });
    expect(scheduleNightKey(new Date('2027-06-01T00:00:00Z'))).toBeUndefined();
  });
});

describe('passage of time after the cutover', () => {
  let dir: string;
  let statePath: string;
  let sent: string[];
  let broadcasts: string[];
  let channel: { id: string; type: ChannelType; send: ReturnType<typeof vi.fn> };
  let locationChannel: { id: string; type: ChannelType; parentId: string; send: ReturnType<typeof vi.fn> };
  let source: { getCalendarState: ReturnType<typeof vi.fn> };

  function service(events: ConstructorParameters<typeof PassageOfTimeService>[1]['events'] = []) {
    const guild = {
      channels: {
        fetch: vi.fn(async (id?: string) => (id ? channel : new Map([[locationChannel.id, locationChannel]]))),
      },
    };
    const client = { guilds: { fetch: vi.fn(async () => guild) } };
    const svc = new PassageOfTimeService(client as never, {
      enabled: true,
      guildId: 'guild',
      channelId: 'passage',
      testMode: false,
      intervalMs: 300_000,
      timezone: 'America/Chicago',
      mentionRoleIds: [],
      events,
      newNightBroadcastCategoryIds: ['locations'],
      calendarSource: source,
      statePath,
    });
    return svc;
  }

  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['setTimeout'] });
    dir = fs.mkdtempSync(path.join(os.tmpdir(), 'passage-'));
    statePath = path.join(dir, 'state.json');
    sent = [];
    broadcasts = [];
    channel = { id: 'passage', type: ChannelType.GuildText, send: vi.fn(async (m: { content: string }) => { sent.push(m.content); }) };
    locationChannel = {
      id: 'loc', type: ChannelType.GuildText, parentId: 'locations',
      send: vi.fn(async (m: { content: string }) => { broadcasts.push(m.content); }),
    };
    source = { getCalendarState: vi.fn() };
    mockLiveConfig.passageOfTimeEnabled = true;
  });

  afterEach(() => {
    vi.useRealTimers();
    forgetCalendarStateForTests();
    fs.rmSync(dir, { recursive: true, force: true });
  });

  async function run(svc: PassageOfTimeService, at: string) {
    const pending = svc.runOnceForTests(new Date(at));
    await vi.runAllTimersAsync();
    await pending;
  }

  it('posts each transition once, and broadcasts to locations for a new night only', async () => {
    source.getCalendarState.mockResolvedValue(state({ transitions: [nightStart(78, CUTOVER, 77)] }));
    const svc = service();
    await run(svc, '2027-01-11T18:00:00Z');
    await run(svc, '2027-01-11T18:05:00Z'); // same transition reported again
    expect(sent).toHaveLength(1);
    expect(sent[0]).toContain('Night 78 begins');
    expect(sent[0]).toContain('Weather: clear.');
    expect(broadcasts).toEqual(['A new night.']);

    source.getCalendarState.mockResolvedValue(state({ transitions: [downtimeStart] }));
    await run(svc, '2027-04-05T17:00:00Z');
    expect(sent).toHaveLength(2);
    expect(broadcasts).toHaveLength(1);
  });

  it('asks for the window since the last announced tick, across restarts', async () => {
    source.getCalendarState.mockResolvedValue(state());
    await run(service(), '2027-01-11T18:00:00Z');
    await run(service(), '2027-01-11T18:30:00Z');
    const [after, until] = source.getCalendarState.mock.calls[1];
    expect(after.toISOString()).toBe('2027-01-11T18:00:00.000Z');
    expect(until.toISOString()).toBe('2027-01-11T18:30:00.000Z');
  });

  it('holds when the web app is down after the cutover: no env events, window kept', async () => {
    const tuesdayNoonSunset = [{
      name: 'sunset' as const, weekdayLocal: 2, hourLocal: 12, minuteLocal: 0,
      anchorDate: '2027-01-12', cadenceWeeks: 1, body: 'OLD SUNSET',
    }];
    source.getCalendarState.mockResolvedValue(state());
    const svc = service(tuesdayNoonSunset);
    await run(svc, '2027-01-12T17:55:00Z');

    source.getCalendarState.mockRejectedValue(new Error('web down'));
    await run(svc, '2027-01-12T18:00:00Z');   // the old Tuesday sunset moment
    expect(sent).toEqual([]);

    source.getCalendarState.mockResolvedValue(state({ transitions: [] }));
    await run(svc, '2027-01-12T18:05:00Z');
    const [after] = source.getCalendarState.mock.calls[2];
    expect(after.toISOString()).toBe('2027-01-12T17:55:00.000Z');
    expect(sent).toEqual([]);
  });

  it('after an outage longer than a week, replays the last week rather than skipping it', async () => {
    source.getCalendarState.mockResolvedValue(state());
    await run(service(), '2027-03-28T18:00:00Z');
    source.getCalendarState.mockResolvedValue(state({ transitions: [downtimeStart] }));
    await run(service(), '2027-04-06T18:00:00Z');
    const [after, until] = source.getCalendarState.mock.calls[1];
    expect(until.getTime() - after.getTime()).toBe(7 * 24 * 60 * 60 * 1000);
    expect(sent.some((m) => m.includes('Downtime'))).toBe(true);
  });

  it('a failed fetch past the next night start leaves the night unknown', async () => {
    source.getCalendarState.mockResolvedValue(state({ nightKeyUntil: '2027-01-25T12:00:00-06:00' }));
    const svc = service();
    await run(svc, '2027-01-11T18:00:00Z');
    source.getCalendarState.mockRejectedValue(new Error('web down'));
    await run(svc, '2027-01-25T18:05:00Z');
    expect(activeIcNightKey(new Date('2027-01-25T18:05:00Z'))).toBeNull();
  });

  it('without a guild it posts nothing but still fetches the calendar for the night key', async () => {
    source.getCalendarState.mockResolvedValue(state({ transitions: [nightStart(1, CUTOVER, null)] }));
    const svc = new PassageOfTimeService({ guilds: { fetch: vi.fn() } } as never, {
      enabled: true, guildId: '', channelId: 'passage', testMode: false, intervalMs: 300_000,
      timezone: 'America/Chicago', mentionRoleIds: [], events: [], newNightBroadcastCategoryIds: [],
      calendarSource: source, statePath,
    });
    svc.start();
    await vi.waitFor(() => expect(source.getCalendarState).toHaveBeenCalled());
    svc.stop();
    expect(sent).toEqual([]);
    expect(activeIcNightKey(new Date('2027-01-11T18:00:00Z'))).toBe('2027-01-11');
  });

  it('a new service holds the night key until its first fetch answers', async () => {
    service();
    expect(activeIcNightKey(new Date('2027-01-20T18:00:00Z'))).toBeNull();
  });

  it('keeps the env cadence before the cutover', async () => {
    const sunset = [{
      name: 'sunset' as const, weekdayLocal: 2, hourLocal: 12, minuteLocal: 0,
      anchorDate: '2026-12-29', cadenceWeeks: 2, body: 'OLD SUNSET',
    }];
    source.getCalendarState.mockResolvedValue(state({ scheduleActive: false, transitions: [] }));
    const svc = service(sunset);
    await run(svc, '2026-12-29T17:55:00Z');
    await run(svc, '2026-12-29T18:00:00Z');
    expect(sent).toHaveLength(1);
    expect(sent[0]).toContain('OLD SUNSET');
  });

  it('before a restart cutover the old cadence stays quiet, even if the web app later fails', async () => {
    const sunset = [{
      name: 'sunset' as const, weekdayLocal: 2, hourLocal: 12, minuteLocal: 0,
      anchorDate: '2026-12-29', cadenceWeeks: 2, body: 'OLD SUNSET',
    }];
    // The env cadence's first window starts at construction time: pin it.
    vi.useFakeTimers({ toFake: ['setTimeout', 'Date'], now: new Date('2026-12-29T17:50:00Z') });
    source.getCalendarState.mockResolvedValue(state({ scheduleActive: false, restart: true, transitions: [] }));
    const svc = service(sunset);
    await run(svc, '2026-12-29T17:55:00Z');
    source.getCalendarState.mockRejectedValue(new Error('web down'));
    await run(svc, '2026-12-29T18:00:00Z');
    expect(sent).toEqual([]);
    expect(broadcasts).toEqual([]);

    source.getCalendarState.mockResolvedValue(state({ restart: true, transitions: [nightStart(1, CUTOVER, null)] }));
    await run(svc, '2027-01-11T18:00:00Z');
    expect(sent).toHaveLength(1);
    expect(sent[0]).toContain('Night 1');
  });

  it('remembers the restart even when the tick that learned it could not reach Discord', async () => {
    const sunset = [{
      name: 'sunset' as const, weekdayLocal: 2, hourLocal: 12, minuteLocal: 0,
      anchorDate: '2026-12-29', cadenceWeeks: 2, body: 'OLD SUNSET',
    }];
    vi.useFakeTimers({ toFake: ['setTimeout', 'Date'], now: new Date('2026-12-29T17:50:00Z') });
    source.getCalendarState.mockResolvedValue(state({ scheduleActive: false, restart: true, transitions: [] }));
    const realChannel = channel;
    channel = undefined as never; // Discord can't resolve the channel this tick
    await run(service(sunset), '2026-12-29T17:55:00Z');
    channel = realChannel;
    source.getCalendarState.mockRejectedValue(new Error('web down'));
    // A fresh service, as after a restart: only the state file carries the flag.
    const svc = service(sunset);
    await run(svc, '2026-12-29T17:58:00Z');
    await run(svc, '2026-12-29T18:00:00Z');
    expect(sent).toEqual([]);
    expect(broadcasts).toEqual([]);
  });

  it('switched off: nothing posted, but the night key still follows the schedule', async () => {
    mockLiveConfig.passageOfTimeEnabled = false;
    source.getCalendarState.mockResolvedValue(state({ transitions: [nightStart(78, CUTOVER, 77)] }));
    await run(service(), '2027-01-11T18:00:00Z');
    expect(sent).toEqual([]);
    expect(activeIcNightKey(new Date('2027-01-11T18:00:00Z'))).toBe('2027-01-11');
  });
});
