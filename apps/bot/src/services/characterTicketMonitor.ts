import { ChannelType, EmbedBuilder, type Client, type NonThreadGuildBasedChannel } from 'discord.js';
import { errorToMessage, logEvent } from '../logger';
import { liveConfig } from '../liveConfig';

const TICKET_CATEGORY_KEYWORD = 'character tickets';

/**
 * Channels already welcomed (or being welcomed) by this process. Discord can
 * deliver channelCreate more than once (gateway resume/replay), and each
 * delivery would otherwise post another welcome. Claimed synchronously before
 * the first await, so two concurrent deliveries can't both pass the check.
 * Bounded so a long-running bot doesn't grow it forever; tickets are welcomed
 * within seconds of creation, so only recent IDs matter.
 */
const MAX_REMEMBERED_TICKETS = 1_000;
const welcomedTicketChannels = new Set<string>();

function claimTicketChannel(channelId: string): boolean {
    if (welcomedTicketChannels.has(channelId)) return false;
    welcomedTicketChannels.add(channelId);
    if (welcomedTicketChannels.size > MAX_REMEMBERED_TICKETS) {
        const oldest = welcomedTicketChannels.values().next().value;
        if (oldest !== undefined) welcomedTicketChannels.delete(oldest);
    }
    return true;
}

/** Deterministic per channel and <= 25 chars, as Discord requires of a nonce. */
export function ticketWelcomeNonce(channelId: string): string {
    return `w${channelId}`.slice(0, 25);
}

/** Test hook: forget every claimed channel. */
export function resetWelcomedTicketChannelsForTests(): void {
    welcomedTicketChannels.clear();
}

interface CharacterTicketMonitorOptions {
    /** Web app base URL, e.g. https://mcbn.jkomg.us (no trailing slash) */
    webBaseUrl: string;
    /** Optional Discord channel URL for creation rules. */
    creationRulesUrl?: string;
}

/**
 * Listens for channelCreate events. When a new channel appears under a category
 * whose name contains "character tickets" (case-insensitive), posts a welcome
 * message linking the player to the character creator with the ticket channel ID
 * pre-embedded in the URL so the draft is automatically associated with the ticket.
 */
export function startCharacterTicketMonitor(
    client: Client,
    options: CharacterTicketMonitorOptions,
): void {
    client.on('channelCreate', async (channel: NonThreadGuildBasedChannel) => {
        if (!liveConfig.ccTicketMonitorEnabled) return;
        if (channel.type !== ChannelType.GuildText) return;

        const parent = channel.parent;
        if (!parent) return;

        const matchesCategory = liveConfig.ccTicketCategoryIds.size > 0
            ? liveConfig.ccTicketCategoryIds.has(parent.id)
            : parent.name.toLowerCase().includes(TICKET_CATEGORY_KEYWORD);
        if (!matchesCategory) return;

        if (!claimTicketChannel(channel.id)) {
            logEvent('info', 'character_ticket_welcome_duplicate_skipped', {
                guildId: channel.guild.id,
                channelId: channel.id,
            });
            return;
        }

        const creatorUrl = `${options.webBaseUrl.replace(/\/$/, '')}/player/new?ticket=${channel.id}`;

        const embed = new EmbedBuilder()
            .setColor(0x8b0000)
            .setTitle('Welcome to Character Creation')
            .setDescription(
                [
                    'When you\'re ready to build your character, use the link below to get started on the character creator. ' +
                    'Your work is saved automatically and linked to this ticket.',
                    '',
                    options.creationRulesUrl
                        ? `📖 **Creation rules:** ${options.creationRulesUrl} — and see the rest of the Guidelines category for options and house rules.`
                        : '📖 Check the **Guidelines** category in Discord for creation rules and options.',
                    '',
                    `🧛 **[Start building your character](${creatorUrl})**`,
                    '',
                    'Once your character is ready, let the Storytellers know here and they\'ll review it. ' +
                    'Staff may request revisions — you can update your character at any time before approval.',
                ].join('\n'),
            );

        try {
            // Discord also dedupes on an enforced nonce for a few minutes, which
            // covers a second bot process or a restart between deliveries.
            await channel.send({ embeds: [embed], nonce: ticketWelcomeNonce(channel.id), enforceNonce: true });
            logEvent('info', 'character_ticket_welcome_sent', {
                guildId: channel.guild.id,
                channelId: channel.id,
                channelName: channel.name,
                categoryName: parent.name,
            });
        } catch (error) {
            // The claim is kept: if the request failed after Discord created
            // the message, a retry would post a second welcome. A missed
            // welcome is the lesser harm (staff can link the creator by hand).
            logEvent('warn', 'character_ticket_welcome_failed', {
                guildId: channel.guild.id,
                channelId: channel.id,
                error: errorToMessage(error),
            });
        }
    });
}
