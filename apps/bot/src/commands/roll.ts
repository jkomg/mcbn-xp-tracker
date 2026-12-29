/**
 * /roll — V5 dice pool, ported from Saulot (#430, #528 Q20-21).
 *
 * Optional Difficulty (cap 15); blank means the roll fails only on zero
 * successes. After the roll the player may pick up to 3 of their regular dice
 * for a Willpower reroll (a die that already succeeded may be picked). The
 * bot never writes Hunger or Willpower anywhere: Q18 is after go-live.
 *
 * Registered only when DICE_COMMANDS_ENABLED=true (see config.ts).
 */
import {
  ChatInputCommandInteraction,
  ComponentType,
  MessageFlags,
  SlashCommandBuilder,
} from 'discord.js';
import type { CommandContext } from '../discord';
import { config } from '../config';
import {
  MAX_DIFFICULTY,
  REROLL_SELECT_ID,
  V5RollResult,
  buildRerollComponents,
  buildRollEmbed,
  embedAuthor,
} from '../dice';
import { errorToMessage, logEvent } from '../logger';

export const name = 'roll';

/** Dice commands are registered only when the operator has switched them on. */
export const enabled = (): boolean => config.diceCommandsEnabled;

export const data = new SlashCommandBuilder()
  .setName('roll')
  .setDescription('V5 dice roll')
  .addIntegerOption((o) =>
    o.setName('pool').setDescription('Dice pool size').setRequired(true).setMinValue(1).setMaxValue(30),
  )
  .addIntegerOption((o) =>
    o.setName('hunger').setDescription('Current Hunger (0-5)').setMinValue(0).setMaxValue(5),
  )
  .addIntegerOption((o) =>
    o
      .setName('difficulty')
      .setDescription('Successes needed (optional; blank fails only on zero successes)')
      .setMinValue(1)
      .setMaxValue(MAX_DIFFICULTY),
  )
  .addIntegerOption((o) =>
    o
      .setName('blood-potency')
      .setDescription('Blood Potency: Blood Surge adds dice and costs a Rouse check')
      .setMinValue(0)
      .setMaxValue(10),
  )
  .addStringOption((o) =>
    o.setName('specialty').setDescription('Specialty name (adds +1 die)').setMaxLength(100),
  )
  .addStringOption((o) =>
    o
      .setName('rouse')
      .setDescription('Rouse check after the roll')
      .addChoices(
        { name: 'Standard', value: 'standard' },
        { name: 'Reroll (2d10 take best)', value: 'reroll' },
      ),
  )
  .addStringOption((o) =>
    o.setName('character').setDescription('Character name (for display)').setMaxLength(100),
  )
  .addStringOption((o) =>
    o.setName('notes').setDescription('Freeform notes shown on the roll').setMaxLength(500),
  ) as SlashCommandBuilder;

const REROLL_TIMEOUT_MS = 120_000;
const NOT_THE_ROLLER = 'Only the roller can reroll this.';

export async function execute(interaction: ChatInputCommandInteraction, _ctx: CommandContext): Promise<void> {
  const pool = interaction.options.getInteger('pool', true);
  const hunger = interaction.options.getInteger('hunger') ?? undefined;
  const difficulty = interaction.options.getInteger('difficulty') ?? undefined;
  const bloodPotency = interaction.options.getInteger('blood-potency') ?? undefined;
  const specialty = interaction.options.getString('specialty') ?? undefined;
  const rouse = interaction.options.getString('rouse') ?? undefined;
  const character = interaction.options.getString('character') ?? undefined;
  const notes = interaction.options.getString('notes') ?? undefined;

  const result = new V5RollResult({ pool, difficulty, bloodPotency, specialty: Boolean(specialty) });
  result.roll(hunger ?? 0);

  if (bloodPotency != null) result.applySurge();
  if (rouse) result.applyRouse(rouse === 'reroll');

  const author = embedAuthor(interaction);
  const embedOpts = { hunger, specialty, notes, character, bloodPotency };
  const components = buildRerollComponents(result);

  const response = await interaction.reply({
    embeds: [buildRollEmbed(author, result, embedOpts)],
    components,
    withResponse: true,
  });

  logEvent('info', 'v5_roll', {
    userId: interaction.user.id,
    pool: result.totalPool,
    hunger,
    difficulty,
    outcome: result.outcome,
    total: result.total,
  });

  if (!components.length) return;

  try {
    const reply = response.resource?.message ?? (await interaction.fetchReply());
    const press = await reply.awaitMessageComponent({
      componentType: ComponentType.StringSelect,
      filter: (i) => {
        if (i.customId !== REROLL_SELECT_ID) return false;
        if (i.user.id !== interaction.user.id) {
          // Left unanswered, the other player would see "This interaction failed".
          void i.reply({ content: NOT_THE_ROLLER, flags: MessageFlags.Ephemeral }).catch(() => {});
          return false;
        }
        return true;
      },
      time: REROLL_TIMEOUT_MS,
    });

    result.rerollDice(press.values.map((v) => Number.parseInt(v, 10)));

    await press.update({
      embeds: [buildRollEmbed(author, result, embedOpts)],
      components: [], // one reroll per roll
    });

    logEvent('info', 'v5_reroll', {
      userId: interaction.user.id,
      rerolled: result.rerolled,
      outcome: result.outcome,
      total: result.total,
    });
  } catch (error) {
    // Timeout (or a failed update): drop the menu so it cannot be used late. Send the
    // embed again too: if `press.update` threw after the dice were rerolled, the message
    // would otherwise keep showing the old result.
    logEvent('info', 'v5_reroll_ended', { userId: interaction.user.id, reason: errorToMessage(error) });
    await interaction
      .editReply({ embeds: [buildRollEmbed(author, result, embedOpts)], components: [] })
      .catch(() => {});
  }
}
