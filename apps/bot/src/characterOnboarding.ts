/**
 * Shared choices for the staff character wizards (/lasombra approve and
 * /lasombra edit): character type, sect, clan and PvP consent level, and the
 * Discord role each choice grants at approval.
 *
 * Role names are a curated allowlist: the approve wizard only ever adds roles
 * that are named here, resolved by name in the guild at wizard start.
 */
import { CONSENT_LEVELS, type ConsentLevel } from './sharedContract';

export { CONSENT_LEVELS, type ConsentLevel };

export type CharacterTypeOption = {
  /** Select value (lowercase, stable). */
  value: string;
  label: string;
  /** Roster age_category (must be in the web's AGE_CATEGORIES). */
  ageCategory: string;
  /** Roster clan forced by the type, or null when staff pick a Kindred clan. */
  fixedClan: string | null;
  /** Discord role granted for the type. */
  roleName: string;
  /** Cubby category (lowercase substring) the ticket channel moves into. */
  cubbyCategory: string;
};

export const CHARACTER_TYPES: CharacterTypeOption[] = [
  {
    value: 'mortal',
    label: 'Mortal',
    ageCategory: 'Mortal',
    fixedClan: 'Mortal',
    roleName: 'Mortals',
    cubbyCategory: 'mortal character cubbies',
  },
  {
    value: 'ghoul',
    label: 'Ghoul',
    ageCategory: 'Ghoul',
    fixedClan: 'Ghoul',
    roleName: 'Ghouls',
    cubbyCategory: 'mortal character cubbies',
  },
  {
    value: 'fledgling',
    label: 'Kindred — Fledgling',
    ageCategory: 'Fledgling',
    fixedClan: null,
    roleName: 'Kindred',
    cubbyCategory: 'fledgeling character cubbies',
  },
  {
    value: 'neonate',
    label: 'Kindred — Neonate',
    ageCategory: 'Neonate',
    fixedClan: null,
    roleName: 'Kindred',
    cubbyCategory: 'neonate character cubbies',
  },
  {
    value: 'ancilla',
    label: 'Kindred — Ancilla',
    ageCategory: 'Ancilla',
    fixedClan: null,
    roleName: 'Kindred',
    cubbyCategory: 'ancilla character cubbies',
  },
];

export function findCharacterType(value: string | null | undefined): CharacterTypeOption | null {
  if (!value) return null;
  const v = value.toLowerCase();
  return CHARACTER_TYPES.find((t) => t.value === v) ?? null;
}

/** Cubby category for a roster age_category (e.g. "Ghoul" → mortal cubbies). */
export function cubbyCategoryForAge(ageCategory: string): string | null {
  return findCharacterType(ageCategory)?.cubbyCategory ?? null;
}

export type SectOption = { value: string; label: string; roleName: string | null };

export const SECTS: SectOption[] = [
  { value: 'Camarilla', label: 'Camarilla', roleName: 'Camarilla' },
  { value: 'Anarch', label: 'Anarch', roleName: 'Anarch' },
  { value: 'Hecata', label: 'Hecata', roleName: 'Family' },
  { value: 'Autarkis', label: 'Autarkis', roleName: 'Autarkis' },
  { value: 'NA', label: 'None (NA)', roleName: null },
];

/** Every clan the roster accepts, including the type-only Mortal and Ghoul. */
export const ALL_CLANS = [
  'Brujah', 'Gangrel', 'Hecata', 'Lasombra', 'Malkavian',
  'Nosferatu', 'Ravnos', 'Salubri', 'Toreador', 'Tremere',
  'Tzimisce', 'Ventrue', 'Banu Haqim', 'The Ministry',
  'Thin-Blood', 'Caitiff', 'Mortal', 'Ghoul',
];

/** Discord role for each Kindred clan. Mortal and Ghoul get no clan role. */
export const CLAN_ROLE_NAMES: Record<string, string> = {
  'Banu Haqim': 'Banu Haqim',
  Brujah: 'Brujah',
  Caitiff: 'Clanless',
  Gangrel: 'Gangrel',
  Hecata: 'Family',
  Lasombra: 'Lasombra',
  Malkavian: 'Malkavian',
  Nosferatu: 'Nosferatu',
  Ravnos: 'Ravnos',
  Salubri: 'Salubri',
  'The Ministry': 'Ministry',
  'Thin-Blood': 'Clanless',
  Toreador: 'Toreador',
  Tremere: 'Tremere',
  Tzimisce: 'Tzimisce',
  Ventrue: 'Ventrue',
};

export const KINDRED_CLANS = ALL_CLANS.filter((c) => c in CLAN_ROLE_NAMES);

export function findConsentLevel(value: string | null | undefined): ConsentLevel | null {
  if (!value) return null;
  return CONSENT_LEVELS.find((c) => c.value === value) ?? null;
}

export const CONSENT_LEVEL_2_RULE =
  'Characters with 3+ dots of Status, characters who have directly ended another ' +
  "character's play, and Shunned characters (against the sect or clan that shuns them) " +
  'cannot refuse Level 2.';

/**
 * Role names to grant for an approval, type then sect then clan, without
 * duplicates (a Hecata of the Hecata sect gets Family once).
 */
export function approvalRoleNames(selection: {
  type: string | null;
  sect: string | null;
  clan: string | null;
}): string[] {
  const names: string[] = [];
  const add = (name: string | null | undefined) => {
    if (name && !names.includes(name)) names.push(name);
  };
  add(findCharacterType(selection.type)?.roleName);
  add(SECTS.find((s) => s.value === selection.sect)?.roleName);
  if (selection.clan) add(CLAN_ROLE_NAMES[selection.clan]);
  return names;
}
