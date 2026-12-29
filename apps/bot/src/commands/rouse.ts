/**
 * /rouse — a Rouse check, ported from Saulot. The reroll is the player's
 * choice here: nothing in the repo's rules text or Saulot's code ties it to
 * Blood Potency (see docs/BOT.md, owner question). Writes nothing anywhere.
 *
 * Registered only when DICE_COMMANDS_ENABLED=true (see config.ts).
 */
import { ChatInputCommandInteraction, SlashCommandBuilder } from 'discord.js';
import type { CommandContext } from '../discord';
import { config } from '../config';
import { buildRouseEmbed, embedAuthor, rouseCheck } from '../dice';
import { logEvent } from '../logger';

export const name = 'rouse';

export const enabled = (): boolean => config.diceCommandsEnabled;

export const data = new SlashCommandBuilder()
  .setName('rouse')
  .setDescription('Rouse check: test if Hunger increases')
  .addBooleanOption((o) =>
    o.setName('reroll').setDescription('Roll 2d10 and take the best (when you may reroll the Rouse check)'),
  )
  .addStringOption((o) =>
    o.setName('character').setDescription('Character name (for display)').setMaxLength(100),
  )
  .addStringOption((o) => o.setName('notes').setDescription('Freeform notes').setMaxLength(500));

export async function execute(interaction: ChatInputCommandInteraction, _ctx: CommandContext): Promise<void> {
  const reroll = interaction.options.getBoolean('reroll') ?? false;
  const character = interaction.options.getString('character') ?? undefined;
  const notes = interaction.options.getString('notes') ?? undefined;

  const rouse = rouseCheck(reroll);
  await interaction.reply({
    embeds: [buildRouseEmbed(embedAuthor(interaction), rouse, { character, notes })],
  });

  logEvent('info', 'rouse_check', {
    userId: interaction.user.id,
    dice: rouse.dice,
    passed: rouse.passed,
    reroll,
  });
}
