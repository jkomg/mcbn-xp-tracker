import {
  ActionRowBuilder,
  EmbedBuilder,
  StringSelectMenuBuilder,
  type ButtonInteraction,
  type ChatInputCommandInteraction,
} from 'discord.js';
import type { RemorseResult } from './remorse';
import {
  MAX_WILLPOWER_REROLL_DICE,
  SUCCESS_THRESHOLD,
  V5Outcome,
  type RouseResult,
  type V5RollResult,
} from './v5RollResult';

/** Discord allows 25 options in one select menu. */
const MAX_MENU_OPTIONS = 25;

export const REROLL_SELECT_ID = 'v5roll:reroll';

// ── Dice display (text fallback — no custom emoji required) ────

function dieLabel(value: number, isHunger: boolean): string {
  if (isHunger) {
    if (value === 1) return '**☠1**';
    if (value === 10) return '**🩸10**';
    if (value >= SUCCESS_THRESHOLD) return `~~${value}~~`;
    return `${value}`;
  }
  if (value === 10) return '**✦10**';
  if (value >= SUCCESS_THRESHOLD) return `~~${value}~~`;
  return `${value}`;
}

export function formatDice(dice: number[], isHunger: boolean): string {
  return dice.map((d) => dieLabel(d, isHunger)).join('  ');
}

const OUTCOME_LABEL: Record<V5Outcome, string> = {
  [V5Outcome.TotalFailure]: '✖ Failed',
  [V5Outcome.BestialFailure]: '🟥 Bestial Failure',
  [V5Outcome.Failure]: '✖ Failed',
  [V5Outcome.Success]: '✔ Success',
  [V5Outcome.MessyCritical]: '🩸 Messy Critical',
  [V5Outcome.Critical]: '⚡ Critical',
};

export function outcomeLabel(outcome: V5Outcome): string {
  return OUTCOME_LABEL[outcome];
}

type Author = { name: string; iconURL?: string };

export function embedAuthor(interaction: ChatInputCommandInteraction | ButtonInteraction): Author {
  const member = 'member' in interaction ? interaction.member : null;
  return {
    name:
      (member as { displayName?: string } | null)?.displayName ??
      interaction.user.displayName ??
      interaction.user.username,
    iconURL: interaction.user.displayAvatarURL(),
  };
}

// ── /roll embed ────────────────────────────────────────────────

export interface RollEmbedOpts {
  resourcesSaved?: boolean;
  hunger?: number;
  specialty?: string;
  notes?: string;
  character?: string;
  bloodPotency?: number;
}

export function buildRollEmbed(author: Author, result: V5RollResult, opts: RollEmbedOpts): EmbedBuilder {
  const embed = new EmbedBuilder();

  const parts: string[] = [`Pool ${result.totalPool}`];
  if (opts.hunger != null) parts.push(`Hunger ${opts.hunger}`);
  if (result.difficultyInput != null) parts.push(`Difficulty ${result.difficultyInput}`);
  if (opts.bloodPotency != null) parts.push('Surged');
  if (opts.specialty) parts.push('Spec');
  embed.setTitle(parts.join(' | '));
  embed.setColor(result.outcomeInfo.color);
  embed.setAuthor(author);

  if (opts.character) embed.addFields({ name: 'Character', value: opts.character });

  if (result.rerolled) {
    embed.addFields({
      name: `Willpower reroll: ${result.rerolled.length} ${result.rerolled.length === 1 ? 'die' : 'dice'}`,
      value: `${result.rerolled.join(', ')}\n${opts.resourcesSaved ? '1 superficial Willpower damage saved on your sheet.' : 'Spend 1 Willpower (superficial) on your sheet; the bot does not track it.'}`,
    });
  }

  if (result.blackDice.length) {
    embed.addFields({ name: 'Dice', value: formatDice(result.blackDice, false), inline: true });
  }
  if (result.hungerDice.length) {
    embed.addFields({ name: 'Hunger', value: formatDice(result.hungerDice, true), inline: true });
  }

  if (opts.specialty) embed.addFields({ name: 'Specialty', value: opts.specialty });
  if (opts.notes) embed.addFields({ name: 'Notes', value: opts.notes });

  const totalText = `${result.total} ${result.total === 1 ? 'success' : 'successes'}`;
  let resultText = result.difficultyInput != null
    ? `${totalText} vs difficulty ${result.difficultyInput}`
    : totalText;
  if (result.difficultyInput != null) {
    resultText += result.margin >= 0
      ? `\nMargin of ${result.margin}`
      : `\nMissing ${Math.abs(result.margin)}`;
  }
  resultText += `\n${OUTCOME_LABEL[result.outcome]}`;
  embed.addFields({ name: 'Result', value: resultText });

  if (result.surge) {
    embed.addFields({
      name: `Blood Surge Rouse [${result.surge.die}]`,
      value: result.surge.passed ? 'Hunger unchanged' : '⚠ Hunger increased',
    });
  }
  if (result.rouse) {
    embed.addFields({
      name: `Rouse Check [${result.rouse.dice.join(', ')}]`,
      value: result.rouse.passed ? 'Hunger unchanged' : '⚠ Hunger increased',
    });
  }

  return embed;
}

// ── Willpower reroll menu ──────────────────────────────────────

/**
 * A select menu of the regular (non-Hunger) dice, so the player picks up to 3
 * to reroll. Values are positions in `blackDice`. If there are more than 25
 * regular dice the menu lists failed dice first, then the rest, 25 in all.
 */
export function buildRerollComponents(result: V5RollResult): ActionRowBuilder<StringSelectMenuBuilder>[] {
  if (!result.canReroll) return [];

  const entries = result.blackDice.map((value, index) => ({ value, index }));
  const ordered = [
    ...entries.filter((e) => e.value < SUCCESS_THRESHOLD),
    ...entries.filter((e) => e.value >= SUCCESS_THRESHOLD),
  ].slice(0, MAX_MENU_OPTIONS);

  const menu = new StringSelectMenuBuilder()
    .setCustomId(REROLL_SELECT_ID)
    .setPlaceholder(`Willpower reroll: pick up to ${MAX_WILLPOWER_REROLL_DICE} dice (costs 1 Willpower)`)
    .setMinValues(1)
    .setMaxValues(Math.min(MAX_WILLPOWER_REROLL_DICE, ordered.length))
    .addOptions(
      ordered.map((e) => ({
        label: `Die ${e.index + 1}: ${e.value}`,
        description: e.value >= SUCCESS_THRESHOLD ? 'Already a success' : 'Failed',
        value: String(e.index),
      })),
    );

  return [new ActionRowBuilder<StringSelectMenuBuilder>().addComponents(menu)];
}

// ── /rouse embed ───────────────────────────────────────────────

export function buildRouseEmbed(
  author: Author,
  rouse: RouseResult,
  opts: { character?: string; notes?: string },
): EmbedBuilder {
  const embed = new EmbedBuilder()
    .setTitle('Rouse Check')
    .setColor(rouse.passed ? 0x1c1616 : 0x8c0f28)
    .setAuthor(author);
  if (opts.character) embed.addFields({ name: 'Character', value: opts.character });
  embed.addFields({ name: 'Rouse Dice', value: rouse.dice.join('  ') });
  if (opts.notes) embed.addFields({ name: 'Notes', value: opts.notes });
  embed.addFields({ name: 'Result', value: rouse.passed ? 'Hunger unchanged' : '⚠ Hunger increased' });
  return embed;
}

// ── /remorse embed ─────────────────────────────────────────────

export function buildRemorseEmbed(
  author: Author,
  input: { humanity: number; stains: number },
  result: RemorseResult,
  opts: { character?: string; notes?: string },
): EmbedBuilder {
  const embed = new EmbedBuilder()
    .setTitle('Remorse Roll')
    .setColor(result.passed ? 0x66ffcc : 0xa80c26)
    .setAuthor(author);
  if (opts.character) embed.addFields({ name: 'Character', value: opts.character });

  const boxes = 10 - input.humanity - input.stains;
  const poolNote = boxes < 1
    ? `${result.pool} (minimum 1)`
    : `${result.pool}`;
  embed.addFields({
    name: `Dice (unmarked boxes: 10 - ${input.humanity} Humanity - ${input.stains} Stains = ${poolNote})`,
    value: result.dice.map((d) => (d >= SUCCESS_THRESHOLD ? `~~${d}~~` : `${d}`)).join('  '),
  });
  if (opts.notes) embed.addFields({ name: 'Notes', value: opts.notes });

  embed.addFields({
    name: 'Result',
    value: result.passed
      ? `✔ ${result.successes} ${result.successes === 1 ? 'success' : 'successes'}: you feel remorse. Humanity stays ${result.newHumanity}; Stains clear.`
      : `🟥 No success: Humanity falls to ${result.newHumanity}; Stains clear.`,
  });
  embed.setFooter({ text: 'Update Humanity and Stains on your sheet; the bot does not save them.' });
  return embed;
}
