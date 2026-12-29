import { Collection, REST, Routes } from 'discord.js';
import 'dotenv/config';
import fs from 'node:fs';
import path from 'node:path';
import type { BotClient, BotCommand } from './discord';
import { logEvent } from './logger';
import { config } from './config';
import { isCommandFeatureEnabled } from './services/commandGating';

function asBotCommand(candidate: unknown): BotCommand | null {
  if (!candidate || typeof candidate !== 'object') {
    return null;
  }
  const record = candidate as Partial<BotCommand>;
  if (!record.name || !record.data || !record.execute) {
    return null;
  }
  return record as BotCommand;
}

/**
 * Load every command module in `commandsPath`, leaving out any whose feature
 * flag (`enabled`) is off. Exported so the gating is testable without Discord.
 */
export function loadCommands(commandsPath: string): { loaded: BotCommand[]; skipped: string[] } {
  const loaded: BotCommand[] = [];
  const skipped: string[] = [];

  for (const file of fs.readdirSync(commandsPath)) {
    if (!file.endsWith('.js') && !file.endsWith('.ts')) {
      continue;
    }

    // eslint-disable-next-line @typescript-eslint/no-require-imports
    const mod = require(path.join(commandsPath, file));
    const command = asBotCommand(mod);
    if (!command) {
      continue;
    }

    if (!isCommandFeatureEnabled(command)) {
      skipped.push(command.name);
      continue;
    }

    loaded.push(command);
  }

  return { loaded, skipped };
}

export async function registerCommands(client: BotClient) {
  const commands: unknown[] = [];
  const { loaded, skipped } = loadCommands(path.join(__dirname, 'commands'));

  for (const command of loaded) {
    commands.push(command.data.toJSON());
    client.commands.set(command.name, command);
  }
  if (skipped.length) {
    logEvent('info', 'command_registration_feature_disabled', { commands: skipped });
  }

  const token = config.botToken;
  const clientId = config.clientId;
  const guildId = config.testGuildId ?? config.discordGuildId;

  if (!token || !clientId) {
    logEvent('warn', 'command_registration_skipped_missing_env', {
      hasBotToken: Boolean(token),
      hasClientId: Boolean(clientId),
    });
    return;
  }

  const rest = new REST({ version: '10' }).setToken(token);

  if (guildId) {
    await rest.put(Routes.applicationGuildCommands(clientId, guildId), { body: commands });
    logEvent('info', 'command_registration_guild', { count: commands.length, guildId });
    return;
  }

  await rest.put(Routes.applicationCommands(clientId), { body: commands });
  logEvent('info', 'command_registration_global', { count: commands.length });
}

export function initClientCommandCollection(client: BotClient) {
  client.commands = new Collection<string, BotCommand>();
}
