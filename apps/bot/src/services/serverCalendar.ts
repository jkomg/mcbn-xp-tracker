import { z } from 'zod';

/**
 * Server Time (#501), as the web app reports it from `GET /api/calendar/state`.
 *
 * The web app owns the calendar. The bot keeps no schedule of its own after
 * the cutover. Before it (or while no cutover is set), passage-of-time keeps
 * posting from its env cadence as it always has.
 */

const transitionBase = { at: z.string() };

export const calendarTransitionSchema = z.discriminatedUnion('kind', [
  z.object({
    ...transitionBase,
    kind: z.literal('session_start'),
    nightNumber: z.number().int(),
    sessionInStory: z.number().int(),
    sessionsPerStory: z.number().int(),
    storyInChronicle: z.number().int(),
    storiesPerChronicle: z.number().int(),
    sessionEndsAt: z.string(),
    sunriseForNight: z.number().int().nullable(),
  }),
  z.object({
    ...transitionBase,
    kind: z.literal('session_end'),
    nightNumber: z.number().int(),
    sessionInStory: z.number().int(),
    storyInChronicle: z.number().int(),
    daytimeUntil: z.string(),
    nextIsDowntime: z.boolean(),
  }),
  z.object({
    ...transitionBase,
    kind: z.literal('downtime_start'),
    endsAt: z.string(),
    storyInChronicle: z.number().int().nullable(),
    storiesPerChronicle: z.number().int(),
    chronicleEnds: z.boolean(),
    sunriseForNight: z.number().int().nullable(),
  }),
]);

export const calendarStateSchema = z.object({
  scheduleActive: z.boolean(),
  cutoverAt: z.string().nullable(),
  // The game starts over at the cutover: nothing is announced before it.
  restart: z.boolean().optional(),
  nightKey: z.string().nullable(),
  // When the next night opens; the key must not be used past it unrefreshed.
  nightKeyUntil: z.string().nullable().optional(),
  clamped: z.boolean().optional(),
  transitions: z.array(calendarTransitionSchema),
});

export type CalendarTransition = z.infer<typeof calendarTransitionSchema>;
export type CalendarState = z.infer<typeof calendarStateSchema>;

export interface CalendarSource {
  getCalendarState(after: Date, until: Date): Promise<CalendarState>;
}

/** A stable identity for a transition, for "already posted" bookkeeping. */
export function transitionKey(t: CalendarTransition): string {
  return `schedule:${t.kind}:${t.at}`;
}

/** Whether `now` is at or past the cutover, i.e. the web schedule is in charge. */
export function scheduleInCharge(cutoverAt: string | null | undefined, now: Date): boolean {
  if (!cutoverAt) return false;
  const at = Date.parse(cutoverAt);
  return Number.isFinite(at) && now.getTime() >= at;
}

// -- last known state, for the synchronous night-key callers -----------------

let lastKnown: { cutoverAt: string | null; nightKey: string | null; nightKeyUntil: string | null } | null = null;

export function rememberCalendarState(
  state: Pick<CalendarState, 'cutoverAt' | 'nightKey'> & { nightKeyUntil?: string | null },
): void {
  lastKnown = { cutoverAt: state.cutoverAt, nightKey: state.nightKey, nightKeyUntil: state.nightKeyUntil ?? null };
}

let sourceConfigured = false;

/**
 * Called once a calendar source is wired up. From then on, until the first
 * fetch succeeds, the night is unknown (null) rather than the env cadence's
 * guess: after the cutover that guess is wrong, and a wrong key expires
 * rumors early.
 */
export function expectCalendarSource(): void {
  sourceConfigured = true;
}

export function forgetCalendarStateForTests(): void {
  lastKnown = null;
  sourceConfigured = false;
}

/**
 * The web schedule's night key once it is in charge; undefined when the env
 * cadence applies (no calendar source, or before the cutover); null when a
 * calendar source is configured but hasn't answered yet, so the night is
 * unknown and callers hold. Refreshed on every passage-of-time tick; from
 * the next night's start until the next successful refresh it is null too,
 * rather than the night that just ended.
 */
export function scheduleNightKey(now: Date): string | null | undefined {
  if (!lastKnown) return sourceConfigured ? null : undefined;
  if (!scheduleInCharge(lastKnown.cutoverAt, now)) return undefined;
  // Past the next night's start (a failed fetch, or the minutes before the
  // next tick), the remembered key is stale: unknown until refreshed, so a
  // new rumor isn't stamped with the night that just ended.
  const until = lastKnown.nightKeyUntil ? Date.parse(lastKnown.nightKeyUntil) : Number.NaN;
  if (Number.isFinite(until) && now.getTime() >= until) return null;
  return lastKnown.nightKey;
}

// -- announcement text ---------------------------------------------------------

const TZ = 'America/Chicago';

/** e.g. "Sunday, Jan 24, 12 PM CT". */
export function formatCentral(iso: string): string {
  const when = new Date(iso);
  const day = new Intl.DateTimeFormat('en-US', {
    timeZone: TZ, weekday: 'long', month: 'short', day: 'numeric',
  }).format(when);
  const hour = new Intl.DateTimeFormat('en-US', {
    timeZone: TZ, hour: 'numeric', minute: '2-digit',
  }).format(when).replace(':00', '');
  return `${day}, ${hour} CT`;
}

function sunriseLine(night: number | null): string | null {
  if (night == null) return null;
  return `**Sunrise for Night ${night}.** Scenes still open from Night ${night} must wrap up promptly: anyone still out risks the sun and daysleep. Storyteller plot scenes may continue at the Storyteller's discretion.`;
}

export function transitionMessage(t: CalendarTransition): string {
  if (t.kind === 'session_start') {
    return [
      `**Night ${t.nightNumber} begins** (Story ${t.storyInChronicle} of ${t.storiesPerChronicle}, session ${t.sessionInStory} of ${t.sessionsPerStory}).`,
      'The kindred of Nashville once again rule the night. Now the predatory denizens of Music City continue their attempts to rebuild, while thralls bound to their masters serve their every whim, and unknowing mortals expose themselves to danger by roaming in the dark.',
      `This night runs until ${formatCentral(t.sessionEndsAt)}.`,
      sunriseLine(t.sunriseForNight),
      'Those of you who have not completed your experience submissions, please do so when you get the chance!',
    ].filter(Boolean).join('\n\n');
  }
  if (t.kind === 'session_end') {
    return [
      `**Night ${t.nightNumber} has ended.** The sun rises over Music City as creatures of the night retreat into their havens.`,
      `Daytime until ${formatCentral(t.daytimeUntil)}: Kindred are in daysleep; ghouls and mortals may play a short scene. No new scenes or hunts from now on. Scenes already underway may continue until then, when sunrise reaches any still open.`,
      t.nextIsDowntime ? `Downtime begins ${formatCentral(t.daytimeUntil)}.` : null,
      'Post your experience submissions through the player portal (https://mcbn.jkomg.us/player/).',
    ].filter(Boolean).join('\n\n');
  }
  const story = t.storyInChronicle != null ? `Story ${t.storyInChronicle} of ${t.storiesPerChronicle}` : 'The story';
  return [
    `**Downtime.** ${story} is over${t.chronicleEnds ? ', and with it the chronicle\'s year' : ''}. One out-of-character week, standing for the rest of those three months in-game.`,
    sunriseLine(t.sunriseForNight),
    'Ordinary off-screen activity belongs to downtime and can be described in #character-diaries. Spend your character\'s XP in your Character Story ticket.',
    `The next story begins ${formatCentral(t.endsAt)}.`,
  ].filter(Boolean).join('\n\n');
}
