/**
 * /remorse — a Remorse roll, ported from Saulot with #528 Q19: the pool is the
 * unmarked Humanity boxes (10 - Humanity - marked Stains, minimum 1); any
 * success passes; a failure costs 1 Humanity; Stains clear either way. With no
 * Stains marked there is nothing to roll for, as on the character sheet. The
 * result is only reported: nothing is saved (Q18 is after go-live).
 *
 * Registered only when DICE_COMMANDS_ENABLED=true (see config.ts).
 */
import { ChatInputCommandInteraction, SlashCommandBuilder } from 'discord.js';
import type { CommandContext } from '../discord';
import { config } from '../config';
import { buildRemorseEmbed, embedAuthor, remorseRoll } from '../dice';
import { logEvent } from '../logger';

export const name = 'remorse';

export const enabled = (): boolean => config.diceCommandsEnabled;

export const data = new SlashCommandBuilder()
  .setName('remorse')
  .setDescription('Remorse roll: dice are your unmarked Humanity boxes, one success passes')
  .addIntegerOption((o) =>
    o
      .setName('humanity')
      .setDescription('Current Humanity (filled dots)')
      .setRequired(true)
      .setMinValue(0)
      .setMaxValue(10),
  )
  .addIntegerOption((o) =>
    o
      .setName('stains')
      .setDescription('Stains currently marked on your Humanity track')
      .setRequired(true)
      .setMinValue(0)
      .setMaxValue(10),
  )
  .addStringOption((o) =>
    o.setName('character').setDescription('Character name (for display)').setMaxLength(100),
  )
  .addStringOption((o) => o.setName('notes').setDescription('Freeform notes').setMaxLength(500));

export async function execute(interaction: ChatInputCommandInteraction, _ctx: CommandContext): Promise<void> {
  const humanity = interaction.options.getInteger('humanity', true);
  const stains = interaction.options.getInteger('stains', true);
  const character = interaction.options.getString('character') ?? undefined;
  const notes = interaction.options.getString('notes') ?? undefined;

  if (stains === 0) {
    await interaction.reply({
      content: 'No Stains are marked, so there is no Remorse roll to make.',
      ephemeral: true,
    });
    return;
  }

  const result = remorseRoll(humanity, stains);
  await interaction.reply({
    embeds: [buildRemorseEmbed(embedAuthor(interaction), { humanity, stains }, result, { character, notes })],
  });

  logEvent('info', 'remorse_roll', {
    userId: interaction.user.id,
    humanity,
    stains,
    pool: result.pool,
    successes: result.successes,
    passed: result.passed,
  });
}
