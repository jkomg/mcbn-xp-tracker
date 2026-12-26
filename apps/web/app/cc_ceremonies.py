"""Oblivion Ceremony prerequisites, enforced on the server (#545 item 2).

A Ceremony names the Oblivion powers that open it. As the creator reads the list
(``characterHasCeremonyPrerequisite``, shown as "Needs X or Y"), any one of them is
enough, and an empty list is no prerequisite. Until now only the creator and the
sheet's Ceremony picker checked it; a hand-edited draft could submit a Ceremony
nobody qualified for. This module is the server's check, modelled on
cc_loresheet_bans (#540):

* a player's submit is refused, and so is a player's save to a draft in review
  (submitted or revision requested), while a Ceremony on the sheet has no
  prerequisite power known (``ceremony_prerequisite_missing``, 422), whoever is
  submitting, staff included;
* staff *saves* (the staff draft editor) and staff approval are not held to it, and
  the staff review page lists what a player's submit would be refused for, as a
  warning that never blocks;
* characters already approved are left alone: nothing here runs on the roster.

A power counts as known when the draft holds it as an Oblivion power in
``disciplines``, or Mystic of the Void names it (cc_mystic_of_the_void, which
mirrors mysticKnownPowers). Names are compared trimmed and case-insensitively.

A draft stores a Ceremony in three places, and all are checked: the sheet's
``ceremonies`` list (the free Level 1 pick, Starting XP purchases replayed onto it,
In Memoriam era spends, custom ceremonies), ``cc_xp_purchases`` entries of kind
``ceremony``, and ``in_memoriam.era_xp_spends`` entries of category ``ceremony``.

Only Ceremonies in CEREMONY_PREREQUISITES are checked, and by their name: the list
the draft carries (and its ``isCustom`` flag) is client-authored and ignored. A
custom Ceremony (CustomCeremonyModal) whose name is not in the table is skipped: its
prerequisite is free text the player wrote, which the server cannot judge, and
refusing it would strand legitimate Storyteller homebrew.

The table is copied from apps/character-app/src/data/Ceremonies.ts
(``prerequisitePowers``); a test in each app keeps the two equal, so a change there
fails until it is made here. Keep one entry per line.
"""
from __future__ import annotations

from typing import Any

from .cc_mystic_of_the_void import mystic_known_powers

CODE = 'ceremony_prerequisite_missing'

CEREMONY_PREREQUISITES: dict[str, tuple[str, ...]] = {
    'The Gift of False Life': ('Ashes to Ashes',),
    'Summon Spirit': ('The Binding Fetter',),
    'Knowing Stone': ('Ashes to Ashes', 'The Binding Fetter'),
    "Traveler's Call": ("Oblivion's Sight",),
    'Awaken the Homuncular Servant': ('Where the Shroud Thins',),
    'Blinding the Alloy Eye': ('Shadow Cast',),
    'Compel Spirit': ('Where the Shroud Thins',),
    'Ashen Relic': ('Ashes to Ashes', "Oblivion's Sight"),
    'Maw of Ahriman': (),
    'Host Spirit': ('Aura of Decay',),
    'Shambling Hordes': ('Aura of Decay',),
    'Name of the Father': ('Shadow Perspective',),
    'Harrowhaunt': ('Aura of Decay',),
    'Fortezza Sindonica': ('Where the Shroud Thins',),
    'Knit the Veil': ('Where the Shroud Thins',),
    'Craft Flesh Golem': ('Aura of Decay', 'Necrotic Plague'),
    'Create Corpse Suit': ('Shadow Perspective', 'Touch of Oblivion'),
    'Shallow Slumber': ('Passion Feast', 'Touch of Oblivion'),
    'Wisdom of the Dead': ('Where the Shroud Thins', "Oblivion's Sight"),
    'Bind the Spirit': ('Necrotic Plague',),
    'Split the Veil': ('Necrotic Plague',),
    'Befoul Vessel': ('Necrotic Plague',),
    'Death Rattle': ('Fatal Precognition',),
    'Bind to Mortal Form': ('Necrotic Plague', 'Skuld Fulfilled'),
    'Ex Nihilo': ('Withering Spirit',),
    'Lazarene Blessing': ('Skuld Fulfilled',),
    'Pit of Contemplation': ('Tenebrous Avatar',),
    'Gift of True Life': ('Necrotic Plague', 'Passion Feast'),
}

# The table by name key, for lookup.
_PREREQUISITES_BY_KEY: dict[str, tuple[str, tuple[str, ...]]] = {}


def _key(value: Any) -> str:
    """How names are compared: trimmed and case-insensitive; a sheet is client-authored."""
    return value.strip().casefold() if isinstance(value, str) else ''


_PREREQUISITES_BY_KEY.update({_key(n): (n, p) for n, p in CEREMONY_PREREQUISITES.items()})


def _list(value: Any) -> list:
    return value if isinstance(value, list) else []


def known_oblivion_powers(char_data: Any) -> set[str]:
    """Keys of every Oblivion power the draft counts as known for a Ceremony."""
    if not isinstance(char_data, dict):
        return set()
    known = set()
    for power in _list(char_data.get('disciplines')):
        if isinstance(power, dict) and _key(power.get('discipline')) == 'oblivion':
            known.add(_key(power.get('name')))
    known.update(_key(p) for p in mystic_known_powers(char_data))
    known.discard('')
    return known


def held_ceremony_names(char_data: Any) -> list[str]:
    """Every Ceremony name the draft stores, in the order found, whatever the place."""
    if not isinstance(char_data, dict):
        return []
    names: list[Any] = []
    for item in _list(char_data.get('ceremonies')):
        names.append(item.get('name') if isinstance(item, dict) else item)
    for item in _list(char_data.get('cc_xp_purchases')):
        if isinstance(item, dict) and _key(item.get('kind')) == 'ceremony':
            names.append(item.get('name'))
    memoriam = char_data.get('in_memoriam')
    for item in _list(memoriam.get('era_xp_spends') if isinstance(memoriam, dict) else None):
        if isinstance(item, dict) and _key(item.get('category')) == 'ceremony':
            names.append(item.get('ceremony_name'))
    return [n for n in names if isinstance(n, str) and n.strip()]


def ceremony_prerequisite_problems(char_data: Any) -> list[str]:
    """One line per Ceremony whose prerequisite is not met; ``[]`` when none."""
    known = known_oblivion_powers(char_data)
    lines: list[str] = []
    seen: set[str] = set()
    for name in held_ceremony_names(char_data):
        key = _key(name)
        entry = _PREREQUISITES_BY_KEY.get(key)
        if entry is None or key in seen:
            continue
        seen.add(key)
        canonical, needs = entry
        if needs and not any(_key(p) in known for p in needs):
            lines.append(f'{canonical} needs {" or ".join(needs)}.')
    return lines


def holds_ceremony_prerequisite_problem(char_data: Any) -> bool:
    """Whether a save carries a Ceremony it does not qualify for; a save that does is
    bound to the status it was checked against (character_creator.cc_update_draft)."""
    return bool(ceremony_prerequisite_problems(char_data))


def ceremony_prerequisite_submit_problem(char_data: Any) -> tuple[str, str, list[str]] | None:
    """The reason a player's submission is refused over Ceremony prerequisites, or None.

    ``(code, message, problems)`` with the code ``ceremony_prerequisite_missing``; the
    same shape as cc_loresheet_bans.loresheet_ban_submit_problem so one 422 response
    serves both.
    """
    problems = ceremony_prerequisite_problems(char_data)
    if not problems:
        return None
    return (CODE,
            'Some Ceremonies need an Oblivion power you do not know: '
            f'{" ".join(problems)} Learn the power, or take the Ceremony off, '
            'then submit again.',
            problems)
