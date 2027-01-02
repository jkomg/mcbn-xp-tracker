import { z } from 'zod';
import { calendarStateSchema, type CalendarState } from './serverCalendar';
import { randomUUID } from 'node:crypto';
import { errorToMessage, logEvent } from '../logger';
import type {
  AdapterHealthReport,
  BackgroundBlankResult,
  BackgroundReleaseEvent,
  BackgroundStatusResponse,
  ClaimContext,
  ClaimReminderSnapshot,
  ClaimPayload,
  ReviewEvent,
  SubmissionEvent,
  RequesterContext,
  SpendPayload,
  XpSummary,
} from '../types';

export interface BotConfigResponse {
  reviewNotifierEnabled: boolean | null;
  submissionNotifierEnabled: boolean | null;
  autoPeriodCreatorEnabled: boolean | null;
  autoPeriodCloserEnabled: boolean | null;
  claimReminderEnabled: boolean | null;
  passageOfTimeEnabled: boolean | null;
  newNightBroadcastEnabled: boolean | null;
  newNightBroadcastMessage: string | null;
  huntConsequenceEnabled: boolean | null;
  restartRequested: boolean | null;
  wikiSyncRequested: boolean | null;
  ccTicketMonitorEnabled: boolean | null;
  passageOfTimeIntervalMs: number | null;
  reviewNotifierIntervalMs: number | null;
  submissionNotifierIntervalMs: number | null;
  claimReminderIntervalMs: number | null;
  announcementsChannelId: string | null;
  ccTicketCategoryIds: string | null;
  cubbyArchiveForumId: string | null;
  activityIcCategoryIds: string | null;
  activityOocCategoryIds: string | null;
  activityRollsCategoryIds: string | null;
  honeypotEnabled: boolean | null;
  honeypotRequireYoungAccount: boolean | null;
  honeypotMaxAccountAgeDays: number | null;
  honeypotChannelId: string | null;
  honeypotModLogChannelId: string | null;
  honeypotWhitelistedRoleIds: string | null;
  mentionBreakerEnabled: boolean | null;
  mentionBreakerMaxMentions: number | null;
  mentionBreakerTimeoutMinutes: number | null;
  mentionBreakerExemptRoleIds: string | null;
  mentionBreakerModLogChannelId: string | null;
  verifiedMemberRoleId: string | null;
  newMemberGateEnabled: boolean | null;
  newMemberGateWelcomeChannelId: string | null;
  newMemberGateSheetInProgressRoleId: string | null;
  newMemberGateLurkerRoleId: string | null;
  staffDiscordIds: string[] | null;
  disabledCommands: string | null;
  correspondenceDeliveryChannelId: string | null;
  correspondenceContactChannelId: string | null;
  correspondencePrestationChannelId: string | null;
  correspondenceSocialChannelId: string | null;
  correspondenceCobwebChannelId: string | null;
  correspondenceRumorChannelId: string | null;
  correspondenceSceneRequestChannelId: string | null;
  rumorApprovalEnabled: boolean | null;
  plotRolePrefix: string | null;
}

const cubbyArchiveForumIdSchema = z.string().trim().nullish().transform((value) => value ?? null);

export interface TrackerAdapter {
  getResources(name: string, actor: string): Promise<ResourceState>;
  resourceOperation(name: string, payload: Record<string, unknown>): Promise<ResourceOperationResult>;
  getSummary(characterName: string, requester: RequesterContext, opts?: { includeHistory?: boolean }): Promise<XpSummary | null>;
  getClaimContext(requester: RequesterContext, opts?: { forceRefresh?: boolean }): Promise<ClaimContext>;
  getActiveRoster(): Promise<{ characters: string[] }>;
  getActiveRosterWithIds(): Promise<{ characters: Array<{ name: string; discordId: string | null }> }>;
  getActiveRosterWithChannelIds(): Promise<{ characters: Array<{ name: string; ticketChannelId: string | null }> }>;
  getPendingRetirementJobs(): Promise<{ jobs: Array<{ id: number; characterName: string; cubbyChannelId: string | null; requestedAt: string | null; nextRetryAt: string | null }> }>;
  completeRetirementJobDiscordWork(
    jobId: number,
    payload: { cubbyChannelId: string | null; childrenSourceThreadId: string | null; childrenRetiredThreadId: string | null },
  ): Promise<void>;
  failRetirementJobDiscordWork(jobId: number, payload: { error: string }): Promise<void>;
  requestRetirementWikiBatch(): Promise<{ ok: boolean; requested: boolean; pendingCount: number; reason?: string }>;
  setCharacterStatus(name: string, status: string, requesterName: string): Promise<{ ok: boolean; message: string }>;
  updateCharacterChannelId(name: string, ticketChannelId: string | null, requesterName: string): Promise<{ ok: boolean; message: string }>;
  getBackgroundStatus(characterName: string, requester: RequesterContext): Promise<BackgroundStatusResponse | null>;
  blankBackground(
    requester: RequesterContext,
    payload: { characterName: string; backgroundName: string; dots: number },
  ): Promise<{ ok: boolean; message: string; result?: BackgroundBlankResult; currentNight?: string }>;
  releaseDueBackgroundBlanks(): Promise<{ ok: boolean; currentNight: string | null; released: BackgroundReleaseEvent[] }>;
  getClaimReminderTargets(): Promise<ClaimReminderSnapshot>;
  getReviewEvents(opts?: {
    sinceEpoch?: number;
    sinceEventKey?: string;
    limit?: number;
  }): Promise<{ events: ReviewEvent[]; hasMore: boolean }>;
  autoCreatePeriod(): Promise<{ ok: boolean; created: boolean; reason?: string; periodLabel?: string }>;
  autoClosePeriod(): Promise<{
    ok: boolean;
    closed: boolean;
    reason?: string;
    periodLabel?: string;
    nightNumber?: number;
    reminderTargets?: Array<{ discordId: string; characterName: string }>;
  }>;
  getSubmissionEvents(opts?: {
    sinceEpoch?: number;
    sinceEventKey?: string;
    limit?: number;
  }): Promise<{ events: SubmissionEvent[]; hasMore: boolean }>;
  getCcSubmittedDrafts(opts?: {
    sinceEpoch?: number;
    limit?: number;
  }): Promise<{ events: CcSubmittedDraft[]; hasMore: boolean }>;
  getPendingSheetImports(opts?: {
    sinceEpoch?: number;
    limit?: number;
  }): Promise<{ events: PendingSheetImport[]; hasMore: boolean }>;
  getCcApprovedDrafts(opts?: {
    sinceEpoch?: number;
    limit?: number;
  }): Promise<{ events: CcApprovedDraft[]; hasMore: boolean }>;
  submitClaim(payload: ClaimPayload): Promise<{ ok: boolean; message: string }>;
  submitSpend(payload: SpendPayload): Promise<{ ok: boolean; message: string }>;
  getHealthReport(requester: RequesterContext): Promise<AdapterHealthReport>;
  getBotConfig(): Promise<BotConfigResponse>;
  ackBotRestart(): Promise<void>;
  ackWikiSync(
    status: 'running' | 'success' | 'error',
    error?: string,
    source?: 'manual' | 'scheduled',
    runId?: string,
    warnings?: string[],
  ): Promise<void>;
  postBotLog(entries: Array<Record<string, unknown>>): Promise<void>;
  postHeartbeat(liveState?: Record<string, boolean>): Promise<void>;
  getAllReminderPrefs(): Promise<Record<string, { optOut: boolean; snoozeUntilEpoch: number }>>;
  setReminderPref(discordId: string, prefs: { optOut: boolean; snoozeUntilEpoch: number }): Promise<void>;
  triggerSheetsReconcile(): Promise<SheetsReconcileSummary>;
  createCharacter(payload: {
    characterName: string;
    playerDiscord: string;
    playerDiscordName: string;
    clan: string;
    ageCategory: string;
    sect: string;
    consentLevel?: string;
    requesterDiscordId: string;
    requesterDiscordName: string;
  }): Promise<{ ok: boolean; message: string; characterName?: string }>;
  getCharacterDetails(name: string): Promise<CharacterDetails | null>;
  updateCharacter(
    name: string,
    updates: { clan?: string; ageCategory?: string; sect?: string; consentLevel?: string },
    requester: { requesterDiscordId: string; requesterDiscordName: string },
  ): Promise<{ ok: boolean; message: string }>;
  renameCharacter(
    name: string,
    newName: string,
    requester: { requesterDiscordId: string; requesterDiscordName: string },
  ): Promise<{ ok: boolean; message: string; newName?: string }>;
  deleteCharacter(
    name: string,
    requester: { requesterDiscordId: string; requesterDiscordName: string },
  ): Promise<{ ok: boolean; message: string; hasHistory?: boolean }>;
  recordDiscordActivity(
    entries: Array<{ discord_id: string; date: string; category: 'ic' | 'ooc' | 'rolls' | 'cubby'; count: number }>,
    names?: Record<string, string>,
    mode?: 'increment' | 'replace',
  ): Promise<void>;
  recordMemberEvents(
    events: Array<{ discord_id: string; event_type: 'join' | 'role_gain'; role: string; date: string }>,
    names?: Record<string, string>,
  ): Promise<void>;
  getRecentPeriods(count?: number): Promise<Array<{ label: string; nightNumber: number; startDate: string; endDate: string }>>;
  syncStaff(
    operations: Array<{ action: 'upsert' | 'remove'; discord_id: string; display_name: string; role: string }>,
    fullSync?: boolean,
  ): Promise<{ ok: boolean; processed: number }>;
  activateCoterie(
    name: string,
    discordChannelId: string,
  ): Promise<{
    ok: boolean;
    coterie: {
      id: number;
      name: string;
      slug: string;
      members: Array<{ character_name: string; player_discord_id: string; free_dots: number }>;
      free_pool_total: number;
    };
  }>;
  listCoteries(): Promise<Array<{
    id: number;
    name: string;
    slug: string;
    description: string;
    discord_channel_id: string | null;
    members: Array<{ character_name: string; clan: string; player_discord_id: string }>;
  }>>;
  getCoterieForCharacter(discordId: string, characterName?: string): Promise<{
    character_name: string;
    coterie: {
      id: number;
      name: string;
      slug: string;
      description: string;
      status: string;
      chasse: number;
      lien: number;
      portillon: number;
    } | null;
    members: Array<{ character_name: string; clan: string; player_discord_id: string; player_name: string }>;
  } | null>;
  createBoon(
    requester: RequesterContext,
    payload: { creditorCharacterName: string; debtorCharacterName: string; tier: BoonTier; reason: string },
  ): Promise<{ ok: boolean; message: string; boon?: BoonDetails }>;
  getBoonsForCharacter(
    discordId: string,
    characterName?: string,
    status?: string,
  ): Promise<{ character_name: string; boons: BoonSummary[] } | null>;
  actOnBoonRepay(
    boonId: number,
    requester: RequesterContext,
  ): Promise<{ ok: boolean; message: string; boon?: BoonDetails }>;
  createContactThread(
    requester: RequesterContext,
    payload: { senderCharacterName: string; recipientCharacterNames: string[]; body: string },
  ): Promise<{ ok: boolean; message: string; threadId?: number; participants?: ContactParticipant[] }>;
  getContactThreadsForCharacter(
    discordId: string,
    characterName?: string,
  ): Promise<{ character_name: string; threads: ContactThreadSummary[] } | null>;
  replyToContactThread(
    threadId: number,
    requester: RequesterContext,
    payload: { senderCharacterName: string; body: string },
  ): Promise<{ ok: boolean; message: string; otherParticipants?: ContactParticipant[] }>;
  createSceneRequest(
    requester: RequesterContext,
    payload: { characterName: string; spcName: string; playPeriod: string; justification: string },
  ): Promise<{ ok: boolean; message: string; request?: SceneRequestDetails }>;
  setSceneRequestQueueMessage(requestId: number, channelId: string, messageId: string): Promise<void>;
  claimSceneRequest(
    requestId: number,
    requester: RequesterContext,
  ): Promise<{ ok: boolean; message: string; request?: SceneRequestDetails; alreadyResolved?: boolean }>;
  rejectSceneRequest(
    requestId: number,
    requester: RequesterContext,
    reason: string,
  ): Promise<{ ok: boolean; message: string; request?: SceneRequestDetails; alreadyResolved?: boolean }>;
  startPlotScene(
    requester: RequesterContext,
    payload: { guildId: string; channelId: string; startMessageId: string; plots: Array<{ roleId: string; name: string }> },
  ): Promise<{ ok: boolean; message: string; created?: boolean; addedPlots?: string[]; scene?: PlotSceneDetails }>;
  getOpenPlotScene(channelId: string): Promise<PlotSceneDetails | null>;
  endPlotScene(
    requester: RequesterContext,
    payload: {
      sceneId: number;
      channelId: string;
      endMessageId: string;
      truncated: boolean;
      participants: PlotSceneParticipantInput[];
    },
  ): Promise<{ ok: boolean; message: string; scene?: PlotSceneDetails; notOpen?: boolean; stale?: boolean }>;
  listPlots(): Promise<PlotSummary[]>;
  getPlotScenes(roleId: string): Promise<{ plot: PlotDetails | null; scenes: PlotSceneDetails[] }>;
  exportPlot(
    roleId: string,
    requester: RequesterContext,
    payload: { title: string; bodyMarkdown: string },
  ): Promise<{ ok: boolean; message: string; status?: 'created' | 'updated'; slug?: string; pageStatus?: string; locked?: boolean }>;
  createRumor(
    requester: RequesterContext,
    payload: {
      discovery: string;
      rumorText: string;
      location: string;
      pointOfContact: string;
      roll: string;
      kind: 'permanent' | 'ephemeral';
      icNightKey: string;
      requesterCharacterName: string;
    },
  ): Promise<{ ok: boolean; message: string; rumor?: RumorDetails }>;
  setRumorCubbyMessage(rumorId: number, channelId: string, messageId: string): Promise<void>;
  setRumorPostedMessage(rumorId: number, channelId: string, messageId: string): Promise<boolean>;
  approveRumor(
    rumorId: number,
    requester: RequesterContext,
  ): Promise<{ ok: boolean; message: string; rumor?: RumorDetails; alreadyResolved?: boolean }>;
  rejectRumor(
    rumorId: number,
    requester: RequesterContext,
    reason: string,
  ): Promise<{ ok: boolean; message: string; rumor?: RumorDetails; alreadyResolved?: boolean }>;
  listActiveEphemeralRumors(): Promise<RumorDetails[]>;
  expireRumor(
    rumorId: number,
    requester: RequesterContext,
  ): Promise<{ ok: boolean; message: string; rumor?: RumorDetails; alreadyResolved?: boolean }>;
}

export type BoonTier = 'trivial' | 'minor' | 'major' | 'life';

export type BoonDetails = {
  id: number;
  creditor_character_name: string;
  debtor_character_name: string;
  tier: string;
  reason: string;
  status: string;
  created_at: string | null;
  resolved_at: string | null;
};

export type BoonSummary = {
  id: number;
  direction: 'owed_to_me' | 'i_owe';
  counterparty_name: string;
  tier: string;
  reason: string;
  status: string;
  created_at: string | null;
};

export type SceneRequestDetails = {
  id: number;
  requester_character_name: string;
  requester_discord_id: string;
  spc_name: string;
  play_period: string;
  justification: string;
  status: string;
  claimed_by_discord_id: string;
  claimed_by_name: string;
  rejected_reason: string;
  queue_channel_id: string | null;
  queue_message_id: string | null;
  created_at: string | null;
  resolved_at: string | null;
};

export type PlotDetails = { role_id: string; name: string; wiki_slug: string | null };

export type PlotSummary = PlotDetails & { scene_count: number; open_scene_count: number };

export type PlotSceneParticipantInput = { discordId: string; displayName: string; messageCount: number };

export type PlotSceneDetails = {
  id: number;
  guild_id: string;
  channel_id: string;
  start_message_id: string;
  end_message_id: string | null;
  start_url: string | null;
  end_url: string | null;
  status: 'open' | 'closed';
  opened_by_discord_id: string;
  opened_at: string | null;
  closed_by_discord_id: string;
  closed_at: string | null;
  participants_truncated: boolean;
  plots: PlotDetails[];
  participants: Array<{ discord_id: string; display_name: string; message_count: number }>;
};

export type RumorDetails = {
  id: number;
  discovery: string;
  rumor_text: string;
  location: string;
  point_of_contact: string;
  roll: string;
  kind: 'permanent' | 'ephemeral';
  ic_night_key: string;
  status: string;
  requester_discord_id: string;
  requester_character_name: string;
  cubby_channel_id: string | null;
  cubby_message_id: string | null;
  posted_channel_id: string | null;
  posted_message_id: string | null;
  approved_by_discord_id: string;
  approved_by_name: string;
  rejected_by_discord_id: string;
  rejected_by_name: string;
  rejected_reason: string;
  created_at: string | null;
  resolved_at: string | null;
};

export type ContactParticipant = { character_name: string; discord_id: string };

export type ContactThreadSummary = {
  id: number;
  participant_names: string[];
  last_message_at: string | null;
  message_count: number;
};

export type CharacterDetails = {
  character_name: string;
  player_discord: string;
  player_discord_name: string;
  clan: string;
  age_category: string;
  sect: string;
  /** '' when not recorded; absent from older web builds. */
  consent_level?: string;
  active: boolean;
};

export interface SheetsReconcileSummary {
  started_at: string;
  finished_at?: string;
  claims_appended: number;
  claims_status_updated: number;
  spends_appended: number;
  spends_status_updated: number;
  ledger_appended: number;
  characters_appended: number;
  audit_appended: number;
  errors: string[];
}

const summarySchema = z.object({
  characterName: z.string(),
  earnedXp: z.number(),
  totalXp: z.number(),
  totalSpends: z.number(),
  availableXp: z.number(),
  recentClaims: z
    .array(
      z.object({
        playPeriod: z.string(),
        approvedXp: z.number(),
        reviewDate: z.string().nullable().optional(),
      }),
    )
    .optional(),
  recentSpends: z
    .array(
      z.object({
        traitName: z.string(),
        category: z.string(),
        dots: z.string(),
        verifiedCost: z.number(),
        reviewDate: z.string().nullable().optional(),
      }),
    )
    .optional(),
});

const claimContextSchema = z.object({
  activeCharacters: z.array(z.string()),
  openPeriods: z.array(z.string()),
  currentNight: z.string().nullable(),
});

const reviewEventSchema = z.discriminatedUnion('kind', [
  z.object({
    eventKey: z.string(),
    kind: z.literal('claim'),
    rowIndex: z.number(),
    characterName: z.string(),
    playerDiscordId: z.string().optional(),
    status: z.enum(['approved', 'denied']),
    reviewedBy: z.string(),
    reviewDate: z.string(),
    reviewedAtEpoch: z.number(),
    staffNotes: z.string(),
    playPeriod: z.string(),
    requestedXp: z.number(),
    approvedXp: z.number(),
  }),
  z.object({
    eventKey: z.string(),
    kind: z.literal('spend'),
    rowIndex: z.number(),
    characterName: z.string(),
    playerDiscordId: z.string().optional(),
    status: z.enum(['approved', 'denied']),
    reviewedBy: z.string(),
    reviewDate: z.string(),
    reviewedAtEpoch: z.number(),
    staffNotes: z.string(),
    spendCategory: z.string(),
    traitName: z.string(),
    currentDots: z.number(),
    newDots: z.number(),
    requestedCost: z.number(),
    verifiedCost: z.number(),
  }),
]);

const reviewEventsSchema = z.object({
  events: z.array(reviewEventSchema),
  hasMore: z.boolean().optional(),
});

const activeRosterSchema = z.object({
  characters: z.array(z.string()),
});

const activeRosterWithIdsSchema = z.object({
  characters: z.array(z.object({ name: z.string(), discordId: z.string().nullable() })),
});

const activeRosterWithChannelIdsSchema = z.object({
  characters: z.array(z.object({ name: z.string(), ticketChannelId: z.string().nullable() })),
});

const pendingRetirementJobsSchema = z.object({
  jobs: z.array(z.object({
    id: z.number(),
    characterName: z.string(),
    cubbyChannelId: z.string().nullable(),
    requestedAt: z.string().nullable(),
    nextRetryAt: z.string().nullable(),
  })),
});

const retirementWikiBatchRequestSchema = z.object({
  ok: z.boolean(),
  requested: z.boolean(),
  pendingCount: z.number(),
  reason: z.string().optional(),
});

const retirementJobFailureSchema = z.object({
  ok: z.boolean(),
});

const claimReminderTargetsSchema = z.object({
  currentNight: z.string().nullable(),
  targets: z.array(
    z.object({
      discordId: z.string(),
      characterName: z.string(),
    }),
  ),
});

const backgroundStatusSchema = z.object({
  characterName: z.string(),
  currentNight: z.string().nullable(),
  currentNightNumber: z.number().nullable(),
  backgrounds: z.array(z.object({
    background_name: z.string(),
    dots_total: z.number(),
    dots_blanked: z.number(),
    dots_available: z.number(),
    blanked: z.boolean(),
    blanked_at_night_number: z.number().nullable(),
    release_night_number: z.number().nullable(),
    updated_at: z.string(),
    updated_by: z.string(),
  })),
});

const blankBackgroundResponseSchema = z.object({
  ok: z.boolean(),
  currentNight: z.string(),
  result: z.object({
    character_name: z.string(),
    background_name: z.string(),
    dots_blanked_now: z.number(),
    dots_total: z.number(),
    dots_blanked_total: z.number(),
    dots_available: z.number(),
    release_night_number: z.number(),
  }),
});

const releaseDueBackgroundsSchema = z.object({
  ok: z.boolean(),
  currentNight: z.string().nullable(),
  released: z.array(z.object({
    character_name: z.string(),
    background_name: z.string(),
    dots_released: z.number(),
    player_discord: z.string(),
  })),
});

const autoCreatePeriodSchema = z.object({
  created: z.boolean(),
  reason: z.string().optional(),
  periodLabel: z.string().optional(),
});

const autoClosePeriodSchema = z.object({
  closed: z.boolean(),
  reason: z.string().optional(),
  periodLabel: z.string().optional(),
  nightNumber: z.number().optional(),
  reminderTargets: z
    .array(z.object({ discordId: z.string(), characterName: z.string() }))
    .optional(),
});

const submissionEventBase = {
  eventKey: z.string(),
  rowIndex: z.number(),
  characterName: z.string(),
  playerDiscordId: z.string().optional(),
  submittedAt: z.string(),
  submittedAtEpoch: z.number(),
};

const submissionEventSchema = z.discriminatedUnion('kind', [
  z.object({
    ...submissionEventBase,
    kind: z.literal('claim'),
    playPeriod: z.string(),
    requestedXp: z.number(),
  }),
  z.object({
    ...submissionEventBase,
    kind: z.literal('spend'),
    spendCategory: z.string(),
    traitName: z.string(),
    currentDots: z.number(),
    newDots: z.number(),
    requestedCost: z.number(),
  }),
]);

const submissionEventsSchema = z.object({
  events: z.array(submissionEventSchema),
  hasMore: z.boolean().optional(),
});

const ccSubmittedDraftSchema = z.object({
  id: z.string(),
  character_name: z.string(),
  player_discord_id: z.string(),
  ticket_channel_id: z.string().nullable(),
  submitted_at_epoch: z.number(),
  age_category: z.string(),
  clan: z.string(),
  submission_notes: z.string(),
});

export type CcSubmittedDraft = z.infer<typeof ccSubmittedDraftSchema>;

const ccSubmittedDraftsSchema = z.object({
  events: z.array(ccSubmittedDraftSchema),
  has_more: z.boolean().optional(),
});

const pendingSheetImportSchema = z.object({
  id: z.string(),
  character_name: z.string(),
  player_discord_id: z.string(),
  submitted_at_epoch: z.number(),
  cubby_channel_id: z.string().nullable().optional(),
});
export type PendingSheetImport = z.infer<typeof pendingSheetImportSchema>;

const pendingSheetImportsSchema = z.object({
  events: z.array(pendingSheetImportSchema),
  has_more: z.boolean().optional(),
});

const ccApprovedDraftSchema = z.object({
  id: z.string(),
  character_name: z.string(),
  player_discord_id: z.string(),
  approved_at_epoch: z.number(),
  approved_by: z.string(),
  clan: z.string(),
  age_category: z.string(),
  predator_type: z.string(),
});
export type CcApprovedDraft = z.infer<typeof ccApprovedDraftSchema>;

const ccApprovedDraftsSchema = z.object({
  events: z.array(ccApprovedDraftSchema),
  has_more: z.boolean().optional(),
});

type AdapterOptions = {
  readToken?: string;
  writeToken?: string;
  requestTimeoutMs?: number;
  claimContextCacheTtlMs?: number;
  claimContextStaleIfErrorMs?: number;
  claimContextMaxRetries?: number;
  claimContextRetryBaseMs?: number;
};

type ClaimContextResult = {
  context: ClaimContext;
  source: 'cache' | 'network' | 'stale-cache';
  retries: number;
  latencyMs: number;
  cacheAgeMs: number;
};

export class WebAppAdapter implements TrackerAdapter {
  private claimContextCache = new Map<string, { value: ClaimContext; fetchedAt: number }>();
  private claimContextInFlight = new Map<string, Promise<ClaimContextResult>>();
  private readonly baseUrl: string;
  private readonly legacyToken?: string;
  private readonly readToken?: string;
  private readonly writeToken?: string;
  private readonly requestTimeoutMs: number;
  private readonly claimContextCacheTtlMs: number;
  private readonly claimContextStaleIfErrorMs: number;
  private readonly claimContextMaxRetries: number;
  private readonly claimContextRetryBaseMs: number;

  constructor(baseUrl: string, apiToken?: string, opts: AdapterOptions = {}) {
    this.baseUrl = baseUrl.replace(/\/+$/, '');
    this.legacyToken = apiToken;
    this.readToken = opts.readToken;
    this.writeToken = opts.writeToken;
    this.requestTimeoutMs = opts.requestTimeoutMs ?? 10_000;
    this.claimContextCacheTtlMs = opts.claimContextCacheTtlMs ?? 30_000;
    this.claimContextStaleIfErrorMs = opts.claimContextStaleIfErrorMs ?? 300_000;
    this.claimContextMaxRetries = opts.claimContextMaxRetries ?? 2;
    this.claimContextRetryBaseMs = opts.claimContextRetryBaseMs ?? 250;
  }

  async getResources(name: string, actor: string): Promise<ResourceState> {
    const resp = await this.fetchWithTimeout(`${this.baseUrl}/api/characters/${encodeURIComponent(name)}/resources?requesterDiscordId=${encodeURIComponent(actor)}`, { headers: this.readAuthHeaders() });
    const body = await resp.json() as ResourceState & { error?: string };
    if (!resp.ok) throw new Error(body.error ?? 'Unable to read resources');
    return body;
  }

  async resourceOperation(name: string, payload: Record<string, unknown>): Promise<ResourceOperationResult> {
    const resp = await this.fetchWithTimeout(`${this.baseUrl}/api/characters/${encodeURIComponent(name)}/resources`, {
      method: 'POST', headers: {
        ...this.writeAuthHeaders(), 'Content-Type': 'application/json',
        'X-Request-Timestamp': Math.floor(Date.now() / 1000).toString(),
        'X-Request-Nonce': randomUUID(),
      }, body: JSON.stringify(payload),
    });
    const body = await resp.json() as ResourceOperationResult & { error?: string };
    if (!resp.ok) throw new Error(body.error ?? 'Unable to update resources');
    return body;
  }

  async getSummary(characterName: string, requester: RequesterContext, opts: { includeHistory?: boolean } = {}): Promise<XpSummary | null> {
    const params = new URLSearchParams({ requesterDiscordId: requester.requesterDiscordId });
    if (requester.requesterDiscordName) {
      params.set('requesterDiscordName', requester.requesterDiscordName);
    }
    if (requester.testMode) {
      params.set('testMode', 'true');
    }
    if (requester.testAsDiscordId) {
      params.set('testAsDiscordId', requester.testAsDiscordId);
    }
    if (opts.includeHistory) {
      params.set('include_history', '1');
    }
    const url = `${this.baseUrl}/api/characters/${encodeURIComponent(characterName)}/summary?${params.toString()}`;
    const resp = await this.fetchWithTimeout(url, {
      headers: this.readAuthHeaders(),
    }).catch(() => null);

    if (!resp || resp.status === 404) {
      return null;
    }

    if (!resp.ok) {
      throw new Error(`Web app summary API failed (${resp.status})`);
    }

    const raw = await resp.json();
    return summarySchema.parse(raw);
  }

  async getClaimContext(requester: RequesterContext, opts: { forceRefresh?: boolean } = {}): Promise<ClaimContext> {
    const result = await this.getClaimContextResult(requester, opts.forceRefresh === true);
    return result.context;
  }

  async getActiveRoster(): Promise<{ characters: string[] }> {
    const resp = await this.fetchWithTimeout(`${this.baseUrl}/api/meta/active-roster`, {
      headers: this.readAuthHeaders(),
    }).catch((err: unknown) => {
      throw new Error('Unable to reach web app active-roster API.', { cause: err });
    });
    if (!resp.ok) {
      throw new Error(`Web app active-roster API failed (${resp.status})`);
    }
    const raw = await resp.json();
    return activeRosterSchema.parse(raw);
  }

  async getActiveRosterWithIds(): Promise<{ characters: Array<{ name: string; discordId: string | null }> }> {
    const resp = await this.fetchWithTimeout(`${this.baseUrl}/api/meta/active-roster?includeDiscordIds=1`, {
      headers: this.readAuthHeaders(),
    }).catch((err: unknown) => {
      throw new Error('Unable to reach web app active-roster API.', { cause: err });
    });
    if (!resp.ok) {
      throw new Error(`Web app active-roster API failed (${resp.status})`);
    }
    const raw = await resp.json();
    return activeRosterWithIdsSchema.parse(raw);
  }

  async getActiveRosterWithChannelIds(): Promise<{ characters: Array<{ name: string; ticketChannelId: string | null }> }> {
    const resp = await this.fetchWithTimeout(`${this.baseUrl}/api/meta/active-roster?includeChannelIds=1`, {
      headers: this.readAuthHeaders(),
    }).catch((err: unknown) => {
      throw new Error('Unable to reach web app active-roster API.', { cause: err });
    });
    if (!resp.ok) throw new Error(`Web app active-roster API failed (${resp.status})`);
    const raw = await resp.json();
    return activeRosterWithChannelIdsSchema.parse(raw);
  }

  async getPendingRetirementJobs(): Promise<{ jobs: Array<{ id: number; characterName: string; cubbyChannelId: string | null; requestedAt: string | null; nextRetryAt: string | null }> }> {
    const resp = await this.fetchWithTimeout(`${this.baseUrl}/api/retirement-automation/pending`, {
      headers: this.readAuthHeaders(),
    }).catch((err: unknown) => {
      throw new Error('Unable to reach retirement automation API.', { cause: err });
    });
    if (!resp.ok) throw new Error(`Retirement automation API failed (${resp.status})`);
    const raw = await resp.json();
    return pendingRetirementJobsSchema.parse(raw);
  }

  async completeRetirementJobDiscordWork(
    jobId: number,
    payload: { cubbyChannelId: string | null; childrenSourceThreadId: string | null; childrenRetiredThreadId: string | null },
  ): Promise<void> {
    const resp = await this.fetchWithTimeout(
      `${this.baseUrl}/api/retirement-automation/${jobId}/discord-complete`,
      {
        method: 'POST',
        headers: { ...this.writeAuthHeaders(), 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
    ).catch((err: unknown) => {
      throw new Error('Unable to reach retirement completion API.', { cause: err });
    });
    if (!resp.ok) throw new Error(`Retirement completion API failed (${resp.status})`);
  }

  async failRetirementJobDiscordWork(jobId: number, payload: { error: string }): Promise<void> {
    const resp = await this.fetchWithTimeout(
      `${this.baseUrl}/api/retirement-automation/${jobId}/discord-failed`,
      {
        method: 'POST',
        headers: { ...this.writeAuthHeaders(), 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
    ).catch((err: unknown) => {
      throw new Error('Unable to reach retirement failure API.', { cause: err });
    });
    if (!resp.ok) throw new Error(`Retirement failure API failed (${resp.status})`);
    retirementJobFailureSchema.parse(await resp.json());
  }

  async requestRetirementWikiBatch(): Promise<{ ok: boolean; requested: boolean; pendingCount: number; reason?: string }> {
    const resp = await this.fetchWithTimeout(
      `${this.baseUrl}/api/retirement-automation/wiki-batch-request`,
      {
        method: 'POST',
        headers: { ...this.writeAuthHeaders(), 'Content-Type': 'application/json' },
        body: '{}',
      },
    ).catch((err: unknown) => {
      throw new Error('Unable to reach retirement wiki batch API.', { cause: err });
    });
    if (!resp.ok) throw new Error(`Retirement wiki batch API failed (${resp.status})`);
    const raw = await resp.json();
    return retirementWikiBatchRequestSchema.parse(raw);
  }

  async setCharacterStatus(name: string, status: string, requesterName: string): Promise<{ ok: boolean; message: string }> {
    const resp = await this.fetchWithTimeout(
      `${this.baseUrl}/api/character/${encodeURIComponent(name)}/status`,
      {
        method: 'PUT',
        headers: { ...this.writeAuthHeaders(), 'Content-Type': 'application/json' },
        body: JSON.stringify({ status, requesterDiscordName: requesterName }),
      },
    ).catch(() => null);
    if (!resp) return { ok: false, message: 'Unable to reach web app API.' };
    if (resp.status === 404) return { ok: false, message: `Character "${name}" not found.` };
    if (!resp.ok) {
      const preview = await resp.text().then((v) => v.slice(0, 160)).catch(() => '');
      return { ok: false, message: preview || `API rejected request (status ${resp.status}).` };
    }
    return { ok: true, message: `Character "${name}" status set to "${status}".` };
  }

  async updateCharacterChannelId(name: string, ticketChannelId: string | null, requesterName: string): Promise<{ ok: boolean; message: string }> {
    const resp = await this.fetchWithTimeout(
      `${this.baseUrl}/api/roster/character/${encodeURIComponent(name)}`,
      {
        method: 'PATCH',
        headers: { ...this.writeAuthHeaders(), 'Content-Type': 'application/json' },
        body: JSON.stringify({ ticket_channel_id: ticketChannelId, requesterDiscordName: requesterName }),
      },
    ).catch(() => null);
    if (!resp) return { ok: false, message: 'Unable to reach web app API.' };
    if (!resp.ok) {
      const preview = await resp.text().then((v) => v.slice(0, 160)).catch(() => '');
      return { ok: false, message: preview || `API rejected request (status ${resp.status}).` };
    }
    return { ok: true, message: `Channel ID updated for "${name}".` };
  }

  async getBackgroundStatus(characterName: string, requester: RequesterContext): Promise<BackgroundStatusResponse | null> {
    const params = new URLSearchParams({
      requesterDiscordId: requester.requesterDiscordId,
      characterName,
    });
    if (requester.requesterDiscordName) {
      params.set('requesterDiscordName', requester.requesterDiscordName);
    }
    if (requester.testMode) {
      params.set('testMode', 'true');
    }
    if (requester.testAsDiscordId) {
      params.set('testAsDiscordId', requester.testAsDiscordId);
    }

    const resp = await this.fetchWithTimeout(`${this.baseUrl}/api/backgrounds/status?${params.toString()}`, {
      headers: this.readAuthHeaders(),
    }).catch(() => null);
    if (!resp || resp.status === 404) {
      return null;
    }
    if (!resp.ok) {
      throw new Error(`Web app backgrounds/status API failed (${resp.status})`);
    }
    const raw = await resp.json();
    return backgroundStatusSchema.parse(raw);
  }

  async blankBackground(
    requester: RequesterContext,
    payload: { characterName: string; backgroundName: string; dots: number },
  ): Promise<{ ok: boolean; message: string; result?: BackgroundBlankResult; currentNight?: string }> {
    const requestTimestamp = Math.floor(Date.now() / 1000).toString();
    const requestNonce = randomUUID();
    const resp = await this.fetchWithTimeout(`${this.baseUrl}/api/backgrounds/blank`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Request-Timestamp': requestTimestamp,
        'X-Request-Nonce': requestNonce,
        ...this.writeAuthHeaders(),
      },
      body: JSON.stringify({
        requesterDiscordId: requester.requesterDiscordId,
        requesterDiscordName: requester.requesterDiscordName,
        testMode: requester.testMode ?? false,
        testAsDiscordId: requester.testAsDiscordId,
        ...payload,
      }),
    }).catch(() => null);

    if (!resp) {
      return { ok: false, message: 'Unable to reach web app API.' };
    }
    if (!resp.ok) {
      const bodyPreview = await resp.text().then((v) => v.slice(0, 160)).catch(() => '');
      const userMessage = bodyPreview || `Request was rejected by the web API (status ${resp.status}).`;
      return { ok: false, message: userMessage };
    }
    const parsed = blankBackgroundResponseSchema.parse(await resp.json());
    return {
      ok: true,
      message: 'Background blanked.',
      result: parsed.result,
      currentNight: parsed.currentNight,
    };
  }

  async releaseDueBackgroundBlanks(): Promise<{ ok: boolean; currentNight: string | null; released: BackgroundReleaseEvent[] }> {
    const requestTimestamp = Math.floor(Date.now() / 1000).toString();
    const requestNonce = randomUUID();
    const resp = await this.fetchWithTimeout(`${this.baseUrl}/api/backgrounds/release-due`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Request-Timestamp': requestTimestamp,
        'X-Request-Nonce': requestNonce,
        ...this.writeAuthHeaders(),
      },
      body: JSON.stringify({}),
    }).catch(() => null);
    if (!resp || !resp.ok) {
      return { ok: false, currentNight: null, released: [] };
    }
    const parsed = releaseDueBackgroundsSchema.parse(await resp.json());
    return { ok: parsed.ok, currentNight: parsed.currentNight, released: parsed.released };
  }

  /** Server Time from the web app (#501): schedule on/off, night key, transitions in (after, until]. */
  async getCalendarState(after: Date, until: Date): Promise<CalendarState> {
    const query = new URLSearchParams({ after: after.toISOString(), until: until.toISOString() });
    const resp = await this.fetchWithTimeout(`${this.baseUrl}/api/calendar/state?${query}`, {
      headers: this.readAuthHeaders(),
    }).catch((err: unknown) => {
      throw new Error('Unable to reach web app calendar API.', { cause: err });
    });
    if (!resp.ok) {
      throw new Error(`Web app calendar API failed (${resp.status})`);
    }
    return calendarStateSchema.parse(await resp.json());
  }

  async getClaimReminderTargets(): Promise<ClaimReminderSnapshot> {
    const resp = await this.fetchWithTimeout(`${this.baseUrl}/api/meta/claim-reminder-targets`, {
      headers: this.readAuthHeaders(),
    }).catch((err: unknown) => {
      throw new Error('Unable to reach web app claim-reminder-targets API.', { cause: err });
    });
    if (!resp.ok) {
      throw new Error(`Web app claim-reminder-targets API failed (${resp.status})`);
    }
    const raw = await resp.json();
    return claimReminderTargetsSchema.parse(raw);
  }

  async getSubmissionEvents(opts: {
    sinceEpoch?: number;
    sinceEventKey?: string;
    limit?: number;
  } = {}): Promise<{ events: SubmissionEvent[]; hasMore: boolean }> {
    const params = new URLSearchParams();
    if (typeof opts.sinceEpoch === 'number' && Number.isFinite(opts.sinceEpoch) && opts.sinceEpoch > 0) {
      params.set('sinceEpoch', String(Math.floor(opts.sinceEpoch)));
    }
    if (typeof opts.limit === 'number' && Number.isFinite(opts.limit) && opts.limit > 0) {
      params.set('limit', String(Math.floor(opts.limit)));
    }
    if (opts.sinceEventKey) {
      params.set('sinceEventKey', opts.sinceEventKey);
    }

    const query = params.toString();
    const url = `${this.baseUrl}/api/submission-events${query ? `?${query}` : ''}`;
    const resp = await this.fetchWithTimeout(url, {
      headers: this.readAuthHeaders(),
    }).catch((err: unknown) => {
      throw new Error('Unable to reach web app submission-events API.', { cause: err });
    });
    if (!resp.ok) {
      throw new Error(`Web app submission-events API failed (${resp.status})`);
    }

    const raw = await resp.json();
    const parsed = submissionEventsSchema.parse(raw);
    return { events: parsed.events as SubmissionEvent[], hasMore: parsed.hasMore ?? false };
  }

  async getCcSubmittedDrafts(opts: {
    sinceEpoch?: number;
    limit?: number;
  } = {}): Promise<{ events: CcSubmittedDraft[]; hasMore: boolean }> {
    const params = new URLSearchParams();
    if (typeof opts.sinceEpoch === 'number' && Number.isFinite(opts.sinceEpoch) && opts.sinceEpoch > 0) {
      params.set('sinceEpoch', String(Math.floor(opts.sinceEpoch)));
    }
    if (typeof opts.limit === 'number' && Number.isFinite(opts.limit) && opts.limit > 0) {
      params.set('limit', String(Math.floor(opts.limit)));
    }
    const query = params.toString();
    const url = `${this.baseUrl}/api/cc/submitted-drafts${query ? `?${query}` : ''}`;
    const resp = await this.fetchWithTimeout(url, {
      headers: this.readAuthHeaders(),
    }).catch((err: unknown) => {
      throw new Error('Unable to reach web app cc/submitted-drafts API.', { cause: err });
    });
    if (!resp.ok) {
      throw new Error(`Web app cc/submitted-drafts API failed (${resp.status})`);
    }
    const raw = await resp.json();
    const parsed = ccSubmittedDraftsSchema.parse(raw);
    return { events: parsed.events, hasMore: parsed.has_more === true };
  }

  async getPendingSheetImports(opts: {
    sinceEpoch?: number;
    limit?: number;
  } = {}): Promise<{ events: PendingSheetImport[]; hasMore: boolean }> {
    const params = new URLSearchParams();
    if (typeof opts.sinceEpoch === 'number' && Number.isFinite(opts.sinceEpoch) && opts.sinceEpoch > 0) {
      params.set('sinceEpoch', String(Math.floor(opts.sinceEpoch)));
    }
    if (typeof opts.limit === 'number' && Number.isFinite(opts.limit) && opts.limit > 0) {
      params.set('limit', String(Math.floor(opts.limit)));
    }
    const query = params.toString();
    const url = `${this.baseUrl}/api/cc/pending-sheet-imports${query ? `?${query}` : ''}`;
    const resp = await this.fetchWithTimeout(url, {
      headers: this.readAuthHeaders(),
    }).catch((err: unknown) => {
      throw new Error('Unable to reach web app cc/pending-sheet-imports API.', { cause: err });
    });
    if (!resp.ok) {
      throw new Error(`Web app cc/pending-sheet-imports API failed (${resp.status})`);
    }
    const raw = await resp.json();
    const parsed = pendingSheetImportsSchema.parse(raw);
    return { events: parsed.events, hasMore: parsed.has_more === true };
  }

  async getCcApprovedDrafts(opts: {
    sinceEpoch?: number;
    limit?: number;
  } = {}): Promise<{ events: CcApprovedDraft[]; hasMore: boolean }> {
    const params = new URLSearchParams();
    if (typeof opts.sinceEpoch === 'number' && Number.isFinite(opts.sinceEpoch) && opts.sinceEpoch > 0) {
      params.set('sinceEpoch', String(Math.floor(opts.sinceEpoch)));
    }
    if (typeof opts.limit === 'number' && Number.isFinite(opts.limit) && opts.limit > 0) {
      params.set('limit', String(Math.floor(opts.limit)));
    }
    const query = params.toString();
    const url = `${this.baseUrl}/api/cc/approved-drafts${query ? `?${query}` : ''}`;
    const resp = await this.fetchWithTimeout(url, {
      headers: this.readAuthHeaders(),
    }).catch((err: unknown) => {
      throw new Error('Unable to reach web app cc/approved-drafts API.', { cause: err });
    });
    if (!resp.ok) throw new Error(`Web app cc/approved-drafts API failed (${resp.status})`);
    const raw = await resp.json();
    const parsed = ccApprovedDraftsSchema.parse(raw);
    return { events: parsed.events, hasMore: parsed.has_more === true };
  }

  async getReviewEvents(opts: {
    sinceEpoch?: number;
    sinceEventKey?: string;
    limit?: number;
  } = {}): Promise<{ events: ReviewEvent[]; hasMore: boolean }> {
    const params = new URLSearchParams();
    if (typeof opts.sinceEpoch === 'number' && Number.isFinite(opts.sinceEpoch) && opts.sinceEpoch > 0) {
      params.set('sinceEpoch', String(Math.floor(opts.sinceEpoch)));
    }
    if (typeof opts.limit === 'number' && Number.isFinite(opts.limit) && opts.limit > 0) {
      params.set('limit', String(Math.floor(opts.limit)));
    }
    if (opts.sinceEventKey) {
      params.set('sinceEventKey', opts.sinceEventKey);
    }

    const query = params.toString();
    const url = `${this.baseUrl}/api/review-events${query ? `?${query}` : ''}`;
    const resp = await this.fetchWithTimeout(url, {
      headers: this.readAuthHeaders(),
    }).catch((err: unknown) => {
      throw new Error('Unable to reach web app review-events API.', { cause: err });
    });
    if (!resp.ok) {
      throw new Error(`Web app review-events API failed (${resp.status})`);
    }

    const raw = await resp.json();
    const parsed = reviewEventsSchema.parse(raw);
    return { events: parsed.events, hasMore: parsed.hasMore === true };
  }

  async autoCreatePeriod(): Promise<{ ok: boolean; created: boolean; reason?: string; periodLabel?: string }> {
    const requestTimestamp = Math.floor(Date.now() / 1000).toString();
    const requestNonce = randomUUID();
    const resp = await this.fetchWithTimeout(`${this.baseUrl}/api/periods/auto-create`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Request-Timestamp': requestTimestamp,
        'X-Request-Nonce': requestNonce,
        ...this.writeAuthHeaders(),
      },
      body: JSON.stringify({}),
    }).catch(() => null);

    if (!resp) {
      return { ok: false, created: false, reason: 'unreachable' };
    }
    if (!resp.ok) {
      return { ok: false, created: false, reason: `http_${resp.status}` };
    }
    const raw = await resp.json();
    const parsed = autoCreatePeriodSchema.parse(raw);
    return {
      ok: true,
      created: parsed.created,
      reason: parsed.reason,
      periodLabel: parsed.periodLabel,
    };
  }

  async autoClosePeriod(): Promise<{
    ok: boolean;
    closed: boolean;
    reason?: string;
    periodLabel?: string;
    nightNumber?: number;
    reminderTargets?: Array<{ discordId: string; characterName: string }>;
  }> {
    const requestTimestamp = Math.floor(Date.now() / 1000).toString();
    const requestNonce = randomUUID();
    const resp = await this.fetchWithTimeout(`${this.baseUrl}/api/periods/auto-close`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Request-Timestamp': requestTimestamp,
        'X-Request-Nonce': requestNonce,
        ...this.writeAuthHeaders(),
      },
      body: JSON.stringify({}),
    }).catch(() => null);

    if (!resp) {
      return { ok: false, closed: false, reason: 'unreachable' };
    }
    if (!resp.ok) {
      return { ok: false, closed: false, reason: `http_${resp.status}` };
    }
    const raw = await resp.json();
    const parsed = autoClosePeriodSchema.parse(raw);
    return {
      ok: true,
      closed: parsed.closed,
      reason: parsed.reason,
      periodLabel: parsed.periodLabel,
      nightNumber: parsed.nightNumber,
      reminderTargets: parsed.reminderTargets,
    };
  }

  async submitClaim(payload: ClaimPayload): Promise<{ ok: boolean; message: string }> {
    return this.post('/api/claims', payload, 'Claim submitted to web app API.');
  }

  async submitSpend(payload: SpendPayload): Promise<{ ok: boolean; message: string }> {
    return this.post('/api/spends', payload, 'Spend request submitted to web app API.');
  }

  async getHealthReport(requester: RequesterContext): Promise<AdapterHealthReport> {
    const now = new Date().toISOString();
    const healthStart = Date.now();
    let webApi: AdapterHealthReport['webApi'];

    try {
      const resp = await this.fetchWithTimeout(`${this.baseUrl}/api/health`, {
        headers: this.readAuthHeaders(),
      });
      webApi = {
        ok: resp.ok,
        status: resp.status,
        latencyMs: Date.now() - healthStart,
      };
    } catch (error) {
      webApi = {
        ok: false,
        latencyMs: Date.now() - healthStart,
        error: errorToMessage(error),
      };
    }

    let claimContext: AdapterHealthReport['claimContext'];
    try {
      const result = await this.getClaimContextResult(requester, true);
      claimContext = {
        ok: true,
        status: 200,
        latencyMs: result.latencyMs,
        source: result.source,
        retries: result.retries,
        cacheAgeMs: result.cacheAgeMs,
        activeCharacters: result.context.activeCharacters.length,
        openPeriods: result.context.openPeriods.length,
        currentNight: result.context.currentNight,
      };
    } catch (error) {
      claimContext = {
        ok: false,
        latencyMs: 0,
        error: errorToMessage(error),
      };
    }

    return {
      timestamp: now,
      webApi,
      claimContext,
    };
  }

  async getBotConfig(): Promise<BotConfigResponse> {
    const url = `${this.baseUrl}/api/bot-config`;
    const res = await this.fetchWithTimeout(url, { headers: this.readAuthHeaders() });
    if (!res.ok) throw new Error(`bot-config fetch failed: ${res.status}`);
    const body = await res.json() as BotConfigResponse;
    return { ...body, cubbyArchiveForumId: cubbyArchiveForumIdSchema.parse(body.cubbyArchiveForumId) };
  }

  async ackBotRestart(): Promise<void> {
    const url = `${this.baseUrl}/api/bot-restart-ack`;
    const res = await this.fetchWithTimeout(url, {
      method: 'POST',
      headers: this.writeAuthHeaders(),
    });
    if (!res.ok) throw new Error(`bot-restart-ack POST failed: ${res.status}`);
  }

  async ackWikiSync(
    status: 'running' | 'success' | 'error',
    error?: string,
    source: 'manual' | 'scheduled' = 'manual',
    runId?: string,
    warnings?: string[],
  ): Promise<void> {
    const url = `${this.baseUrl}/api/wiki-sync-ack`;
    const res = await this.fetchWithTimeout(url, {
      method: 'POST',
      headers: { ...this.writeAuthHeaders(), 'Content-Type': 'application/json' },
      body: JSON.stringify({
        status,
        source,
        ...(runId ? { runId } : {}),
        ...(error ? { error } : {}),
        ...(warnings?.length ? { warnings } : {}),
      }),
    });
    if (!res.ok) throw new Error(`wiki-sync-ack POST failed: ${res.status}`);
  }

  async postBotLog(entries: Array<Record<string, unknown>>): Promise<void> {
    const url = `${this.baseUrl}/api/bot-log`;
    const res = await this.fetchWithTimeout(url, {
      method: 'POST',
      headers: { ...this.writeAuthHeaders(), 'Content-Type': 'application/json' },
      body: JSON.stringify(entries),
    });
    if (!res.ok) throw new Error(`bot-log POST failed: ${res.status}`);
  }

  async postHeartbeat(liveState?: Record<string, boolean>): Promise<void> {
    const url = `${this.baseUrl}/api/bot-heartbeat`;
    const res = await this.fetchWithTimeout(url, {
      method: 'POST',
      headers: { ...this.writeAuthHeaders(), 'Content-Type': 'application/json' },
      body: JSON.stringify(liveState ?? {}),
    });
    if (!res.ok) throw new Error(`heartbeat POST failed: ${res.status}`);
  }

  async getAllReminderPrefs(): Promise<Record<string, { optOut: boolean; snoozeUntilEpoch: number }>> {
    const schema = z.object({
      preferences: z.record(
        z.string(),
        z.object({ optOut: z.boolean(), snoozeUntilEpoch: z.number() }),
      ),
    });
    try {
      const res = await this.fetchWithTimeout(`${this.baseUrl}/api/reminder-prefs`, {
        headers: this.readAuthHeaders(),
      });
      if (!res.ok) return {};
      const parsed = schema.safeParse(await res.json());
      return parsed.success ? parsed.data.preferences : {};
    } catch {
      return {};
    }
  }

  async setReminderPref(discordId: string, prefs: { optOut: boolean; snoozeUntilEpoch: number }): Promise<void> {
    try {
      await this.fetchWithTimeout(`${this.baseUrl}/api/reminder-prefs/${discordId}`, {
        method: 'PUT',
        headers: { ...this.writeAuthHeaders(), 'Content-Type': 'application/json' },
        body: JSON.stringify({ optOut: prefs.optOut, snoozeUntilEpoch: prefs.snoozeUntilEpoch }),
      });
    } catch {
      // best-effort
    }
  }

  async triggerSheetsReconcile(): Promise<SheetsReconcileSummary> {
    const url = `${this.baseUrl}/api/sheets/reconcile`;
    const res = await this.fetchWithTimeout(url, {
      method: 'POST',
      headers: this.writeAuthHeaders(),
    });
    if (!res.ok) throw new Error(`sheets/reconcile POST failed: ${res.status}`);
    return res.json() as Promise<SheetsReconcileSummary>;
  }

  async createCharacter(payload: {
    characterName: string;
    playerDiscord: string;
    playerDiscordName: string;
    clan: string;
    ageCategory: string;
    sect: string;
    consentLevel?: string;
    requesterDiscordId: string;
    requesterDiscordName: string;
  }): Promise<{ ok: boolean; message: string; characterName?: string }> {
    const resp = await this.fetchWithTimeout(`${this.baseUrl}/api/roster/character`, {
      method: 'POST',
      headers: { ...this.writeAuthHeaders(), 'Content-Type': 'application/json' },
      body: JSON.stringify({
        character_name: payload.characterName,
        player_discord: payload.playerDiscord,
        player_discord_name: payload.playerDiscordName,
        clan: payload.clan,
        age_category: payload.ageCategory,
        sect: payload.sect,
        consent_level: payload.consentLevel ?? '',
        requesterDiscordId: payload.requesterDiscordId,
        requesterDiscordName: payload.requesterDiscordName,
      }),
    }).catch(() => null);

    if (!resp) {
      return { ok: false, message: 'Unable to reach web app API.' };
    }
    if (resp.status === 409) {
      return { ok: false, message: `Character "${payload.characterName}" already exists on the roster.` };
    }
    if (!resp.ok) {
      const bodyPreview = await resp.text().then((v) => v.slice(0, 160)).catch(() => '');
      return { ok: false, message: bodyPreview || `API rejected request (status ${resp.status}).` };
    }
    const raw = (await resp.json()) as { character_name?: string };
    return { ok: true, message: 'Character created.', characterName: raw.character_name };
  }

  async getCharacterDetails(name: string): Promise<CharacterDetails | null> {
    const resp = await this.fetchWithTimeout(
      `${this.baseUrl}/api/roster/character/${encodeURIComponent(name)}`,
      { headers: this.readAuthHeaders() },
    ).catch(() => null);
    if (!resp || resp.status === 404) return null;
    if (!resp.ok) throw new Error(`get character details failed (${resp.status})`);
    return resp.json() as Promise<CharacterDetails>;
  }

  async updateCharacter(
    name: string,
    updates: { clan?: string; ageCategory?: string; sect?: string; consentLevel?: string },
    requester: { requesterDiscordId: string; requesterDiscordName: string },
  ): Promise<{ ok: boolean; message: string }> {
    const body: Record<string, string> = {
      requesterDiscordId: requester.requesterDiscordId,
      requesterDiscordName: requester.requesterDiscordName,
    };
    if (updates.clan !== undefined) body.clan = updates.clan;
    if (updates.ageCategory !== undefined) body.age_category = updates.ageCategory;
    if (updates.sect !== undefined) body.sect = updates.sect;
    if (updates.consentLevel !== undefined) body.consent_level = updates.consentLevel;

    const resp = await this.fetchWithTimeout(
      `${this.baseUrl}/api/roster/character/${encodeURIComponent(name)}`,
      {
        method: 'PATCH',
        headers: { ...this.writeAuthHeaders(), 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      },
    ).catch(() => null);
    if (!resp) return { ok: false, message: 'Unable to reach web app API.' };
    if (!resp.ok) {
      const preview = await resp.text().then((v) => v.slice(0, 160)).catch(() => '');
      return { ok: false, message: preview || `API rejected request (status ${resp.status}).` };
    }
    return { ok: true, message: 'Character updated.' };
  }

  async renameCharacter(
    name: string,
    newName: string,
    requester: { requesterDiscordId: string; requesterDiscordName: string },
  ): Promise<{ ok: boolean; message: string; newName?: string }> {
    const resp = await this.fetchWithTimeout(
      `${this.baseUrl}/api/roster/character/${encodeURIComponent(name)}/rename`,
      {
        method: 'POST',
        headers: { ...this.writeAuthHeaders(), 'Content-Type': 'application/json' },
        body: JSON.stringify({
          new_name: newName,
          requesterDiscordId: requester.requesterDiscordId,
          requesterDiscordName: requester.requesterDiscordName,
        }),
      },
    ).catch(() => null);
    if (!resp) return { ok: false, message: 'Unable to reach web app API.' };
    if (resp.status === 409) return { ok: false, message: `Character "${newName}" already exists.` };
    if (!resp.ok) {
      const preview = await resp.text().then((v) => v.slice(0, 160)).catch(() => '');
      return { ok: false, message: preview || `API rejected request (status ${resp.status}).` };
    }
    const raw = (await resp.json()) as { new_name?: string };
    return { ok: true, message: 'Character renamed.', newName: raw.new_name };
  }

  async deleteCharacter(
    name: string,
    requester: { requesterDiscordId: string; requesterDiscordName: string },
  ): Promise<{ ok: boolean; message: string; hasHistory?: boolean }> {
    const resp = await this.fetchWithTimeout(
      `${this.baseUrl}/api/roster/character/${encodeURIComponent(name)}`,
      {
        method: 'DELETE',
        headers: { ...this.writeAuthHeaders(), 'Content-Type': 'application/json' },
        body: JSON.stringify({ requesterDiscordName: requester.requesterDiscordName }),
      },
    ).catch(() => null);
    if (!resp) return { ok: false, message: 'Unable to reach web app API.' };
    if (resp.status === 409) return { ok: false, hasHistory: true, message: 'Character has existing history — use retired or deceased status instead.' };
    if (resp.status === 404) return { ok: false, message: 'Character not found.' };
    if (!resp.ok) {
      const preview = await resp.text().then((v) => v.slice(0, 160)).catch(() => '');
      return { ok: false, message: preview || `API rejected request (status ${resp.status}).` };
    }
    return { ok: true, message: 'Character deleted.' };
  }

  async recordDiscordActivity(
    entries: Array<{ discord_id: string; date: string; category: 'ic' | 'ooc' | 'rolls' | 'cubby'; count: number }>,
    names?: Record<string, string>,
    mode?: 'increment' | 'replace',
  ): Promise<void> {
    const res = await this.fetchWithTimeout(`${this.baseUrl}/api/discord-activity/record`, {
      method: 'POST',
      headers: { ...this.writeAuthHeaders(), 'Content-Type': 'application/json' },
      body: JSON.stringify({ entries, ...(names ? { names } : {}), ...(mode ? { mode } : {}) }),
    });
    if (!res.ok) throw new Error(`discord-activity/record POST failed: ${res.status}`);
  }

  async recordMemberEvents(
    events: Array<{ discord_id: string; event_type: 'join' | 'role_gain'; role: string; date: string }>,
    names?: Record<string, string>,
  ): Promise<void> {
    const res = await this.fetchWithTimeout(`${this.baseUrl}/api/discord-member-events/record`, {
      method: 'POST',
      headers: { ...this.writeAuthHeaders(), 'Content-Type': 'application/json' },
      body: JSON.stringify({ events, ...(names ? { names } : {}) }),
    });
    if (!res.ok) throw new Error(`discord-member-events/record POST failed: ${res.status}`);
  }

  async getRecentPeriods(count = 2): Promise<Array<{ label: string; nightNumber: number; startDate: string; endDate: string }>> {
    const res = await this.fetchWithTimeout(`${this.baseUrl}/api/periods/recent?count=${count}`, {
      headers: this.readAuthHeaders(),
    });
    if (!res.ok) throw new Error(`periods/recent GET failed: ${res.status}`);
    const data = await res.json() as { periods: Array<{ label: string; nightNumber: number; startDate: string; endDate: string }> };
    return data.periods ?? [];
  }

  private async post(path: string, body: unknown, successMessage: string) {
    const requestTimestamp = Math.floor(Date.now() / 1000).toString();
    const requestNonce = randomUUID();
    const resp = await this.fetchWithTimeout(`${this.baseUrl}${path}`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Request-Timestamp': requestTimestamp,
        'X-Request-Nonce': requestNonce,
        ...this.writeAuthHeaders(),
      },
      body: JSON.stringify(body),
    }).catch(() => null);

    if (!resp) {
      return { ok: false, message: 'Unable to reach web app API.' };
    }

    if (!resp.ok) {
      const bodyPreview = await resp.text().then((v) => v.slice(0, 160)).catch(() => '');
      logEvent('warn', 'web_api_post_failed', { path, status: resp.status, bodyPreview });
      const message =
        resp.status >= 500
          ? 'Web API failed while processing the request. Please retry shortly.'
          : `Request was rejected by the web API (status ${resp.status}).`;
      return { ok: false, message };
    }

    return { ok: true, message: successMessage };
  }

  private getCacheAgeMs(requesterDiscordId: string): number {
    const cacheEntry = this.claimContextCache.get(requesterDiscordId);
    if (!cacheEntry) {
      return 0;
    }
    return Date.now() - cacheEntry.fetchedAt;
  }

  private async getClaimContextResult(requester: RequesterContext, forceRefresh = false): Promise<ClaimContextResult> {
    const cacheKey = requester.requesterDiscordId;
    const cached = this.claimContextCache.get(cacheKey);
    if (!forceRefresh && cached && this.getCacheAgeMs(cacheKey) <= this.claimContextCacheTtlMs) {
      return {
        context: cached.value,
        source: 'cache',
        retries: 0,
        latencyMs: 0,
        cacheAgeMs: this.getCacheAgeMs(cacheKey),
      };
    }

    const inFlight = this.claimContextInFlight.get(cacheKey);
    if (inFlight) {
      return inFlight;
    }

    const request = this.fetchClaimContextWithRetry(requester)
      .then((fresh) => {
        this.claimContextCache.set(cacheKey, { value: fresh.context, fetchedAt: Date.now() });
        return fresh;
      })
      .catch((error) => {
        const stale = this.claimContextCache.get(cacheKey);
        if (stale && this.getCacheAgeMs(cacheKey) <= this.claimContextStaleIfErrorMs) {
          logEvent('warn', 'claim_context_stale_cache_fallback', {
            error: errorToMessage(error),
            cacheAgeMs: this.getCacheAgeMs(cacheKey),
          });
          return {
            context: stale.value,
            source: 'stale-cache' as const,
            retries: this.claimContextMaxRetries,
            latencyMs: 0,
            cacheAgeMs: this.getCacheAgeMs(cacheKey),
          };
        }
        throw error;
      })
      .finally(() => {
        this.claimContextInFlight.delete(cacheKey);
      });

    this.claimContextInFlight.set(cacheKey, request);
    return request;
  }

  private async fetchClaimContextWithRetry(requester: RequesterContext): Promise<ClaimContextResult> {
    const startedAt = Date.now();
    let retries = 0;
    let lastError = 'Unknown error';

    for (let attempt = 0; attempt <= this.claimContextMaxRetries; attempt += 1) {
      try {
        const params = new URLSearchParams({ requesterDiscordId: requester.requesterDiscordId });
        if (requester.requesterDiscordName) {
          params.set('requesterDiscordName', requester.requesterDiscordName);
        }
        if (requester.testMode) {
          params.set('testMode', 'true');
        }
        if (requester.testAsDiscordId) {
          params.set('testAsDiscordId', requester.testAsDiscordId);
        }
        const resp = await this.fetchWithTimeout(`${this.baseUrl}/api/meta/claim-context?${params.toString()}`, {
          headers: this.readAuthHeaders(),
        });

        if (!resp.ok) {
          const statusError = `Claim context API failed (${resp.status})`;
          if (resp.status >= 500 && attempt < this.claimContextMaxRetries) {
            retries += 1;
            lastError = statusError;
            logEvent('warn', 'claim_context_retry', {
              attempt: attempt + 1,
              status: resp.status,
              waitMs: this.claimContextRetryBaseMs * 2 ** attempt,
            });
            await sleep(this.claimContextRetryBaseMs * 2 ** attempt);
            continue;
          }
          throw new Error(statusError);
        }

        const raw = await resp.json();
        const parsed = claimContextSchema.parse(raw);
        return {
          context: parsed,
          source: 'network',
          retries,
          latencyMs: Date.now() - startedAt,
          cacheAgeMs: 0,
        };
      } catch (error) {
        lastError = errorToMessage(error);
        if (attempt >= this.claimContextMaxRetries) {
          break;
        }
        retries += 1;
        logEvent('warn', 'claim_context_retry', {
          attempt: attempt + 1,
          error: lastError,
          waitMs: this.claimContextRetryBaseMs * 2 ** attempt,
        });
        await sleep(this.claimContextRetryBaseMs * 2 ** attempt);
      }
    }

    throw new Error(lastError || 'Unable to reach web app API.');
  }

  private readAuthHeaders(): Record<string, string> {
    const token = this.readToken ?? this.legacyToken ?? this.writeToken;
    return token ? { Authorization: `Bearer ${token}` } : {};
  }

  private writeAuthHeaders(): Record<string, string> {
    const token = this.writeToken ?? this.legacyToken;
    return token ? { Authorization: `Bearer ${token}` } : {};
  }

  async syncStaff(
    operations: Array<{ action: 'upsert' | 'remove'; discord_id: string; display_name: string; role: string }>,
    fullSync = false,
  ): Promise<{ ok: boolean; processed: number }> {
    const res = await this.fetchWithTimeout(`${this.baseUrl}/api/staff/sync`, {
      method: 'POST',
      headers: { ...this.writeAuthHeaders(), 'Content-Type': 'application/json' },
      body: JSON.stringify({ operations, full_sync: fullSync }),
    });
    if (!res.ok) throw new Error(`staff/sync POST failed: ${res.status}`);
    return res.json() as Promise<{ ok: boolean; processed: number }>;
  }

  async activateCoterie(name: string, discordChannelId: string) {
    const res = await this.fetchWithTimeout(`${this.baseUrl}/api/coteries/activate`, {
      method: 'POST',
      headers: { ...this.writeAuthHeaders(), 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, discord_channel_id: discordChannelId }),
    });
    if (!res.ok) {
      const body = await res.json().catch(() => ({})) as Record<string, unknown>;
      throw new Error((body.error as string | undefined) ?? `coteries/activate POST failed: ${res.status}`);
    }
    return res.json() as ReturnType<TrackerAdapter['activateCoterie']>;
  }

  async listCoteries() {
    const res = await this.fetchWithTimeout(`${this.baseUrl}/api/coteries`, {
      method: 'GET',
      headers: this.readAuthHeaders(),
    });
    if (!res.ok) throw new Error(`coteries GET failed: ${res.status}`);
    const data = await res.json() as { coteries: ReturnType<TrackerAdapter['listCoteries']> extends Promise<infer T> ? T : never };
    return data.coteries;
  }

  async getCoterieForCharacter(discordId: string, characterName?: string) {
    const qs = characterName ? `?character_name=${encodeURIComponent(characterName)}` : '';
    const res = await this.fetchWithTimeout(
      `${this.baseUrl}/api/coteries/by-character/${encodeURIComponent(discordId)}${qs}`,
      { method: 'GET', headers: this.readAuthHeaders() },
    );
    if (res.status === 404) return null;
    if (!res.ok) throw new Error(`coteries/by-character GET failed: ${res.status}`);
    return res.json() as Promise<ReturnType<TrackerAdapter['getCoterieForCharacter']> extends Promise<infer T> ? T : never>;
  }

  private async errorMessageFrom(resp: Response, fallback: string): Promise<string> {
    const body = await resp.json().catch(() => ({})) as Record<string, unknown>;
    return (body.error as string | undefined) ?? fallback;
  }

  async createBoon(
    requester: RequesterContext,
    payload: { creditorCharacterName: string; debtorCharacterName: string; tier: BoonTier; reason: string },
  ): Promise<{ ok: boolean; message: string; boon?: BoonDetails }> {
    const requestTimestamp = Math.floor(Date.now() / 1000).toString();
    const requestNonce = randomUUID();
    const resp = await this.fetchWithTimeout(`${this.baseUrl}/api/boons`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Request-Timestamp': requestTimestamp,
        'X-Request-Nonce': requestNonce,
        ...this.writeAuthHeaders(),
      },
      body: JSON.stringify({
        requesterDiscordId: requester.requesterDiscordId,
        requesterDiscordName: requester.requesterDiscordName,
        creditorCharacterName: payload.creditorCharacterName,
        debtorCharacterName: payload.debtorCharacterName,
        tier: payload.tier,
        reason: payload.reason,
      }),
    }).catch(() => null);

    if (!resp) return { ok: false, message: 'Unable to reach web app API.' };
    if (!resp.ok) return { ok: false, message: await this.errorMessageFrom(resp, `Request failed (${resp.status}).`) };
    const data = await resp.json() as { ok: boolean; boon: BoonDetails };
    return { ok: data.ok, message: 'Boon recorded.', boon: data.boon };
  }

  async getBoonsForCharacter(discordId: string, characterName?: string, status?: string) {
    const params = new URLSearchParams();
    if (characterName) params.set('character_name', characterName);
    if (status) params.set('status', status);
    const qs = params.toString() ? `?${params.toString()}` : '';
    const res = await this.fetchWithTimeout(
      `${this.baseUrl}/api/boons/by-character/${encodeURIComponent(discordId)}${qs}`,
      { method: 'GET', headers: this.readAuthHeaders() },
    );
    if (res.status === 404) return null;
    if (!res.ok) throw new Error(`boons/by-character GET failed: ${res.status}`);
    return res.json() as Promise<{ character_name: string; boons: BoonSummary[] }>;
  }

  async actOnBoonRepay(
    boonId: number,
    requester: RequesterContext,
  ): Promise<{ ok: boolean; message: string; boon?: BoonDetails }> {
    const requestTimestamp = Math.floor(Date.now() / 1000).toString();
    const requestNonce = randomUUID();
    const resp = await this.fetchWithTimeout(`${this.baseUrl}/api/boons/${boonId}/repay-action`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Request-Timestamp': requestTimestamp,
        'X-Request-Nonce': requestNonce,
        ...this.writeAuthHeaders(),
      },
      body: JSON.stringify({
        requesterDiscordId: requester.requesterDiscordId,
        requesterDiscordName: requester.requesterDiscordName,
      }),
    }).catch(() => null);

    if (!resp) return { ok: false, message: 'Unable to reach web app API.' };
    if (!resp.ok) return { ok: false, message: await this.errorMessageFrom(resp, `Request failed (${resp.status}).`) };
    const data = await resp.json() as { ok: boolean; boon: BoonDetails };
    return { ok: data.ok, message: 'Boon updated.', boon: data.boon };
  }

  async createContactThread(
    requester: RequesterContext,
    payload: { senderCharacterName: string; recipientCharacterNames: string[]; body: string },
  ): Promise<{ ok: boolean; message: string; threadId?: number; participants?: ContactParticipant[] }> {
    const requestTimestamp = Math.floor(Date.now() / 1000).toString();
    const requestNonce = randomUUID();
    const resp = await this.fetchWithTimeout(`${this.baseUrl}/api/contact-threads`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Request-Timestamp': requestTimestamp,
        'X-Request-Nonce': requestNonce,
        ...this.writeAuthHeaders(),
      },
      body: JSON.stringify({
        requesterDiscordId: requester.requesterDiscordId,
        requesterDiscordName: requester.requesterDiscordName,
        senderCharacterName: payload.senderCharacterName,
        recipientCharacterNames: payload.recipientCharacterNames,
        body: payload.body,
      }),
    }).catch(() => null);

    if (!resp) return { ok: false, message: 'Unable to reach web app API.' };
    if (!resp.ok) return { ok: false, message: await this.errorMessageFrom(resp, `Request failed (${resp.status}).`) };
    const data = await resp.json() as { ok: boolean; thread_id: number; participants: ContactParticipant[] };
    return { ok: data.ok, message: 'Message sent.', threadId: data.thread_id, participants: data.participants };
  }

  async getContactThreadsForCharacter(discordId: string, characterName?: string) {
    const qs = characterName ? `?character_name=${encodeURIComponent(characterName)}` : '';
    const res = await this.fetchWithTimeout(
      `${this.baseUrl}/api/contact-threads/by-character/${encodeURIComponent(discordId)}${qs}`,
      { method: 'GET', headers: this.readAuthHeaders() },
    );
    if (res.status === 404) return null;
    if (!res.ok) throw new Error(`contact-threads/by-character GET failed: ${res.status}`);
    return res.json() as Promise<{ character_name: string; threads: ContactThreadSummary[] }>;
  }

  async replyToContactThread(
    threadId: number,
    requester: RequesterContext,
    payload: { senderCharacterName: string; body: string },
  ): Promise<{ ok: boolean; message: string; otherParticipants?: ContactParticipant[] }> {
    const requestTimestamp = Math.floor(Date.now() / 1000).toString();
    const requestNonce = randomUUID();
    const resp = await this.fetchWithTimeout(`${this.baseUrl}/api/contact-threads/${threadId}/messages`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Request-Timestamp': requestTimestamp,
        'X-Request-Nonce': requestNonce,
        ...this.writeAuthHeaders(),
      },
      body: JSON.stringify({
        requesterDiscordId: requester.requesterDiscordId,
        requesterDiscordName: requester.requesterDiscordName,
        senderCharacterName: payload.senderCharacterName,
        body: payload.body,
      }),
    }).catch(() => null);

    if (!resp) return { ok: false, message: 'Unable to reach web app API.' };
    if (!resp.ok) return { ok: false, message: await this.errorMessageFrom(resp, `Request failed (${resp.status}).`) };
    const data = await resp.json() as { ok: boolean; other_participants: ContactParticipant[] };
    return { ok: data.ok, message: 'Reply sent.', otherParticipants: data.other_participants };
  }

  async createSceneRequest(
    requester: RequesterContext,
    payload: { characterName: string; spcName: string; playPeriod: string; justification: string },
  ): Promise<{ ok: boolean; message: string; request?: SceneRequestDetails }> {
    const requestTimestamp = Math.floor(Date.now() / 1000).toString();
    const requestNonce = randomUUID();
    const resp = await this.fetchWithTimeout(`${this.baseUrl}/api/scene-requests`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Request-Timestamp': requestTimestamp,
        'X-Request-Nonce': requestNonce,
        ...this.writeAuthHeaders(),
      },
      body: JSON.stringify({
        requesterDiscordId: requester.requesterDiscordId,
        requesterDiscordName: requester.requesterDiscordName,
        characterName: payload.characterName,
        spcName: payload.spcName,
        playPeriod: payload.playPeriod,
        justification: payload.justification,
      }),
    }).catch(() => null);

    if (!resp) return { ok: false, message: 'Unable to reach web app API.' };
    if (!resp.ok) return { ok: false, message: await this.errorMessageFrom(resp, `Request failed (${resp.status}).`) };
    const data = await resp.json() as { ok: boolean; request: SceneRequestDetails };
    return { ok: data.ok, message: 'Scene request queued.', request: data.request };
  }

  async setSceneRequestQueueMessage(requestId: number, channelId: string, messageId: string): Promise<void> {
    const requestTimestamp = Math.floor(Date.now() / 1000).toString();
    const requestNonce = randomUUID();
    await this.fetchWithTimeout(`${this.baseUrl}/api/scene-requests/${requestId}/queue-message`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Request-Timestamp': requestTimestamp,
        'X-Request-Nonce': requestNonce,
        ...this.writeAuthHeaders(),
      },
      body: JSON.stringify({ channelId, messageId }),
    }).catch(() => null);
    // Best-effort — losing this mapping only means the embed can't be edited later, not fatal.
  }

  async claimSceneRequest(
    requestId: number,
    requester: RequesterContext,
  ): Promise<{ ok: boolean; message: string; request?: SceneRequestDetails; alreadyResolved?: boolean }> {
    return this.sceneRequestAction(`${requestId}/claim-action`, requester, {}, 'Scene request claimed.');
  }

  async rejectSceneRequest(
    requestId: number,
    requester: RequesterContext,
    reason: string,
  ): Promise<{ ok: boolean; message: string; request?: SceneRequestDetails; alreadyResolved?: boolean }> {
    return this.sceneRequestAction(`${requestId}/reject-action`, requester, { reason }, 'Scene request rejected.');
  }

  private async sceneRequestAction(
    pathSuffix: string,
    requester: RequesterContext,
    extraBody: Record<string, unknown>,
    successMessage: string,
  ): Promise<{ ok: boolean; message: string; request?: SceneRequestDetails; alreadyResolved?: boolean }> {
    const requestTimestamp = Math.floor(Date.now() / 1000).toString();
    const requestNonce = randomUUID();
    const resp = await this.fetchWithTimeout(`${this.baseUrl}/api/scene-requests/${pathSuffix}`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Request-Timestamp': requestTimestamp,
        'X-Request-Nonce': requestNonce,
        ...this.writeAuthHeaders(),
      },
      body: JSON.stringify({
        requesterDiscordId: requester.requesterDiscordId,
        requesterDiscordName: requester.requesterDiscordName,
        ...extraBody,
      }),
    }).catch(() => null);

    if (!resp) return { ok: false, message: 'Unable to reach web app API.' };
    if (resp.status === 409) {
      const body = await resp.json().catch(() => ({})) as { error?: string; request?: SceneRequestDetails };
      return {
        ok: false,
        message: body.error ?? 'Scene request already resolved.',
        request: body.request,
        alreadyResolved: true,
      };
    }
    if (!resp.ok) return { ok: false, message: await this.errorMessageFrom(resp, `Request failed (${resp.status}).`) };
    const data = await resp.json() as { ok: boolean; request: SceneRequestDetails };
    return { ok: data.ok, message: successMessage, request: data.request };
  }

  private async plotWrite(path: string, requester: RequesterContext, body: Record<string, unknown>): Promise<Response | null> {
    return this.fetchWithTimeout(`${this.baseUrl}${path}`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Request-Timestamp': Math.floor(Date.now() / 1000).toString(),
        'X-Request-Nonce': randomUUID(),
        ...this.writeAuthHeaders(),
      },
      body: JSON.stringify({
        requesterDiscordId: requester.requesterDiscordId,
        requesterDiscordName: requester.requesterDiscordName,
        ...body,
      }),
    }).catch(() => null);
  }

  async startPlotScene(
    requester: RequesterContext,
    payload: { guildId: string; channelId: string; startMessageId: string; plots: Array<{ roleId: string; name: string }> },
  ): Promise<{ ok: boolean; message: string; created?: boolean; addedPlots?: string[]; scene?: PlotSceneDetails }> {
    const resp = await this.plotWrite('/api/plot-scenes/start', requester, payload);
    if (!resp) return { ok: false, message: 'Unable to reach web app API.' };
    if (!resp.ok) return { ok: false, message: await this.errorMessageFrom(resp, `Request failed (${resp.status}).`) };
    const data = await resp.json() as { created: boolean; added_plots: string[]; scene: PlotSceneDetails };
    return {
      ok: true,
      message: data.created ? 'Scene opened.' : 'Scene already open.',
      created: data.created,
      addedPlots: data.added_plots ?? [],
      scene: data.scene,
    };
  }

  async getOpenPlotScene(channelId: string): Promise<PlotSceneDetails | null> {
    const res = await this.fetchWithTimeout(
      `${this.baseUrl}/api/plot-scenes/open?channelId=${encodeURIComponent(channelId)}`,
      { headers: this.readAuthHeaders() },
    );
    if (!res.ok) throw new Error(`plot-scenes/open GET failed: ${res.status}`);
    const data = await res.json() as { scene: PlotSceneDetails | null };
    return data.scene ?? null;
  }

  async endPlotScene(
    requester: RequesterContext,
    payload: {
      sceneId: number;
      channelId: string;
      endMessageId: string;
      truncated: boolean;
      participants: PlotSceneParticipantInput[];
    },
  ): Promise<{ ok: boolean; message: string; scene?: PlotSceneDetails; notOpen?: boolean; stale?: boolean }> {
    const resp = await this.plotWrite('/api/plot-scenes/end', requester, payload);
    if (!resp) return { ok: false, message: 'Unable to reach web app API.' };
    if (resp.status === 404) return { ok: false, message: 'No scene is open in this channel.', notOpen: true };
    // The scene this command read history for has closed and another is open
    // in the channel now; the web app refuses to close the successor.
    if (resp.status === 409) return { ok: false, message: 'That scene has already closed.', stale: true };
    if (!resp.ok) return { ok: false, message: await this.errorMessageFrom(resp, `Request failed (${resp.status}).`) };
    const data = await resp.json() as { scene: PlotSceneDetails };
    return { ok: true, message: 'Scene closed.', scene: data.scene };
  }

  async listPlots(): Promise<PlotSummary[]> {
    const res = await this.fetchWithTimeout(`${this.baseUrl}/api/plots`, { headers: this.readAuthHeaders() });
    if (!res.ok) throw new Error(`plots GET failed: ${res.status}`);
    const data = await res.json() as { plots: PlotSummary[] };
    return data.plots ?? [];
  }

  async getPlotScenes(roleId: string): Promise<{ plot: PlotDetails | null; scenes: PlotSceneDetails[] }> {
    const res = await this.fetchWithTimeout(`${this.baseUrl}/api/plots/${encodeURIComponent(roleId)}/scenes`, {
      headers: this.readAuthHeaders(),
    });
    if (!res.ok) throw new Error(`plots/scenes GET failed: ${res.status}`);
    const data = await res.json() as { plot: PlotDetails | null; scenes: PlotSceneDetails[] };
    return { plot: data.plot ?? null, scenes: data.scenes ?? [] };
  }

  async exportPlot(
    roleId: string,
    requester: RequesterContext,
    payload: { title: string; bodyMarkdown: string },
  ): Promise<{ ok: boolean; message: string; status?: 'created' | 'updated'; slug?: string; pageStatus?: string; locked?: boolean }> {
    const resp = await this.plotWrite(`/api/plots/${encodeURIComponent(roleId)}/export`, requester, payload);
    if (!resp) return { ok: false, message: 'Unable to reach web app API.' };
    if (resp.status === 423) {
      const body = await resp.json().catch(() => ({})) as { slug?: string };
      return { ok: false, message: 'The wiki page is locked.', slug: body.slug, locked: true };
    }
    if (!resp.ok) return { ok: false, message: await this.errorMessageFrom(resp, `Request failed (${resp.status}).`) };
    const data = await resp.json() as { status: 'created' | 'updated'; slug: string; page_status: string };
    return { ok: true, message: 'Exported.', status: data.status, slug: data.slug, pageStatus: data.page_status };
  }

  async createRumor(
    requester: RequesterContext,
    payload: {
      discovery: string;
      rumorText: string;
      location: string;
      pointOfContact: string;
      roll: string;
      kind: 'permanent' | 'ephemeral';
      icNightKey: string;
      requesterCharacterName: string;
    },
  ): Promise<{ ok: boolean; message: string; rumor?: RumorDetails }> {
    const requestTimestamp = Math.floor(Date.now() / 1000).toString();
    const requestNonce = randomUUID();
    const resp = await this.fetchWithTimeout(`${this.baseUrl}/api/rumors`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Request-Timestamp': requestTimestamp,
        'X-Request-Nonce': requestNonce,
        ...this.writeAuthHeaders(),
      },
      body: JSON.stringify({
        requesterDiscordId: requester.requesterDiscordId,
        requesterDiscordName: requester.requesterDiscordName,
        discovery: payload.discovery,
        rumorText: payload.rumorText,
        location: payload.location,
        pointOfContact: payload.pointOfContact,
        roll: payload.roll,
        kind: payload.kind,
        icNightKey: payload.icNightKey,
        requesterCharacterName: payload.requesterCharacterName,
      }),
    }).catch(() => null);

    if (!resp) return { ok: false, message: 'Unable to reach web app API.' };
    if (!resp.ok) return { ok: false, message: await this.errorMessageFrom(resp, `Request failed (${resp.status}).`) };
    const data = await resp.json() as { ok: boolean; rumor: RumorDetails };
    return { ok: data.ok, message: 'Rumor queued.', rumor: data.rumor };
  }

  async setRumorCubbyMessage(rumorId: number, channelId: string, messageId: string): Promise<void> {
    const requestTimestamp = Math.floor(Date.now() / 1000).toString();
    const requestNonce = randomUUID();
    await this.fetchWithTimeout(`${this.baseUrl}/api/rumors/${rumorId}/cubby-message`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Request-Timestamp': requestTimestamp,
        'X-Request-Nonce': requestNonce,
        ...this.writeAuthHeaders(),
      },
      body: JSON.stringify({ channelId, messageId }),
    }).catch(() => null);
    // Best-effort — losing this mapping only means the approval message can't be edited later, not fatal.
  }

  async setRumorPostedMessage(rumorId: number, channelId: string, messageId: string): Promise<boolean> {
    // Unlike setRumorCubbyMessage, this mapping isn't just cosmetic: losing it
    // for an ephemeral rumor means RumorExpiryWorker has no message to delete,
    // silently breaking the "this night only" guarantee. Reported back to the
    // caller (rather than swallowed) so it can warn the approving ST instead
    // of claiming the rumor posted cleanly.
    const requestTimestamp = Math.floor(Date.now() / 1000).toString();
    const requestNonce = randomUUID();
    const resp = await this.fetchWithTimeout(`${this.baseUrl}/api/rumors/${rumorId}/posted-message`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Request-Timestamp': requestTimestamp,
        'X-Request-Nonce': requestNonce,
        ...this.writeAuthHeaders(),
      },
      body: JSON.stringify({ channelId, messageId }),
    }).catch(() => null);
    return !!resp?.ok;
  }

  async approveRumor(
    rumorId: number,
    requester: RequesterContext,
  ): Promise<{ ok: boolean; message: string; rumor?: RumorDetails; alreadyResolved?: boolean }> {
    return this.rumorAction(`${rumorId}/approve-action`, requester, {}, 'Rumor approved.');
  }

  async rejectRumor(
    rumorId: number,
    requester: RequesterContext,
    reason: string,
  ): Promise<{ ok: boolean; message: string; rumor?: RumorDetails; alreadyResolved?: boolean }> {
    return this.rumorAction(`${rumorId}/reject-action`, requester, { reason }, 'Rumor rejected.');
  }

  async expireRumor(
    rumorId: number,
    requester: RequesterContext,
  ): Promise<{ ok: boolean; message: string; rumor?: RumorDetails; alreadyResolved?: boolean }> {
    return this.rumorAction(`${rumorId}/expire-action`, requester, {}, 'Rumor expired.');
  }

  async listActiveEphemeralRumors(): Promise<RumorDetails[]> {
    const resp = await this.fetchWithTimeout(`${this.baseUrl}/api/rumors/ephemeral-active`, {
      method: 'GET',
      headers: this.readAuthHeaders(),
    }).catch(() => null);
    if (!resp || !resp.ok) return [];
    const data = await resp.json().catch(() => null) as { rumors: RumorDetails[] } | null;
    return data?.rumors ?? [];
  }

  private async rumorAction(
    pathSuffix: string,
    requester: RequesterContext,
    extraBody: Record<string, unknown>,
    successMessage: string,
  ): Promise<{ ok: boolean; message: string; rumor?: RumorDetails; alreadyResolved?: boolean }> {
    const requestTimestamp = Math.floor(Date.now() / 1000).toString();
    const requestNonce = randomUUID();
    const resp = await this.fetchWithTimeout(`${this.baseUrl}/api/rumors/${pathSuffix}`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Request-Timestamp': requestTimestamp,
        'X-Request-Nonce': requestNonce,
        ...this.writeAuthHeaders(),
      },
      body: JSON.stringify({
        requesterDiscordId: requester.requesterDiscordId,
        requesterDiscordName: requester.requesterDiscordName,
        ...extraBody,
      }),
    }).catch(() => null);

    if (!resp) return { ok: false, message: 'Unable to reach web app API.' };
    if (resp.status === 409) {
      const body = await resp.json().catch(() => ({})) as { error?: string; rumor?: RumorDetails };
      return {
        ok: false,
        message: body.error ?? 'Rumor already resolved.',
        rumor: body.rumor,
        alreadyResolved: true,
      };
    }
    if (!resp.ok) return { ok: false, message: await this.errorMessageFrom(resp, `Request failed (${resp.status}).`) };
    const data = await resp.json() as { ok: boolean; rumor: RumorDetails };
    return { ok: data.ok, message: successMessage, rumor: data.rumor };
  }

  private async fetchWithTimeout(url: string, init: RequestInit): Promise<Response> {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), this.requestTimeoutMs);
    try {
      return await fetch(url, {
        ...init,
        signal: controller.signal,
      });
    } finally {
      clearTimeout(timer);
    }
  }
}

function sleep(ms: number) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

export interface ResourceState {
  initialized: boolean;
  revision: number;
  hunger: number;
  superficial: number;
  aggravated: number;
  stains: number;
  humanity: number;
  willpower: number;
}
export interface ResourceOperationResult {
  resources: ResourceState;
  outcome: {
    bloodPotency?: number;
    dice: number[]; passed: boolean;
    blackDice: number[]; hungerDice: number[]; rerolled: string[] | null;
    surge?: { die: number; passed: boolean };
    rouse?: { dice: number[]; passed: boolean };
  };
}
