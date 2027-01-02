import { buildRouseEmbed, embedAuthor, rouseCheck } from '../dice';
import { logEvent } from '../logger';
/**
 * /rouse — a Rouse check, ported from Saulot. The reroll is the player's
 * choice here: Saulot's reroll has no Blood Potency link, and the repo's only
 * table (`discRouse` in the character app's BloodPotency.ts) is about Discipline
 * power levels, which this command does not know (see docs/BOT.md,
 * the owner ruling). Character-backed checks save their resource effects.
 *
 * Registered only when DICE_COMMANDS_ENABLED=true (see config.ts).
 */
import { ChatInputCommandInteraction, SlashCommandBuilder } from 'discord.js';
import type { CommandContext } from '../discord';
import { config } from '../config';

export const name = 'rouse';

export const enabled = (): boolean => config.diceCommandsEnabled;

export const data = new SlashCommandBuilder()
  .setName('rouse')
  .setDescription('Rouse check: test if Hunger increases')
  .addBooleanOption((o) =>
    o.setName('reroll').setDescription('Roll 2d10 and take the best (when you may reroll the Rouse check)'),
  )
  .addStringOption((o) =>
    o.setName('character').setDescription('Roster character (uses saved resources)').setMaxLength(100),
  )
  .addStringOption((o) => o.setName('notes').setDescription('Freeform notes').setMaxLength(500));

async function executeSaved(interaction: ChatInputCommandInteraction, ctx: CommandContext): Promise<void> {
  const character = interaction.options.getString('character');
  if (!character) {
    await interaction.reply({ content: 'Choose your roster character to use saved resources.', ephemeral: true });
    return;
  }
  await interaction.deferReply();
  try {
    const before = await ctx.adapter.getResources(character, interaction.user.id);
    const saved = await ctx.adapter.resourceOperation(character, {
      operationId: interaction.id, revision: before.revision,
      requesterDiscordId: interaction.user.id,
      kind: 'rouse', reroll: interaction.options.getBoolean('reroll') ?? false,
    });
    await interaction.editReply({ allowedMentions: { parse: [] }, content: `CHARACTER resources saved: Hunger ${saved.resources.hunger}, Humanity ${saved.resources.humanity}, Stains ${saved.resources.stains}. Dice: ${saved.outcome.dice.join(', ')} — ${saved.outcome.passed ? 'Passed' : 'Failed'}.` .replace('CHARACTER', character) });
  } catch (error) {
    await interaction.editReply({ content: error instanceof Error ? error.message : 'Resource operation failed.' });
  }
}

async function executeUnbound(interaction: ChatInputCommandInteraction, _ctx: CommandContext): Promise<void> {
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


/** Character-backed rolls persist; anonymous rolls remain standalone dice tools. */
export async function execute(interaction: ChatInputCommandInteraction, ctx: CommandContext): Promise<void> {
  if (interaction.options.getString('character')) {
    return executeSaved(interaction, ctx);
  }
  return executeUnbound(interaction, ctx);
}
