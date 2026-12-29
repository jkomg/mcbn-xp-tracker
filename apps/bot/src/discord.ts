import type {
  AutocompleteInteraction,
  ChatInputCommandInteraction,
  Client,
  Collection,
} from 'discord.js';
import type { TrackerAdapter } from './services/adapter';

export type CommandContext = {
  client: BotClient;
  adapter: TrackerAdapter;
};

export type BotCommand = {
  name: string;
  /**
   * Feature flag read once, when commands are registered. When it returns false
   * the command is neither registered with Discord nor added to the bot's
   * command table, so a deploy does not expose it. Omit for always-on commands.
   */
  enabled?: () => boolean;
  data: { toJSON: () => unknown };
  execute: (interaction: ChatInputCommandInteraction, ctx: CommandContext) => Promise<void>;
  autocomplete?: (interaction: AutocompleteInteraction, ctx: CommandContext) => Promise<void>;
};

export type BotClient = Client & {
  commands: Collection<string, BotCommand>;
};
