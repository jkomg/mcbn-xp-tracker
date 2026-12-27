"""Powers a held loresheet dot says must be taken (#478, step 2 after #535).

Two effect kinds in the loresheet catalogue (apps/character-app/src/data/
loresheetEffects.ts) carry this; both are read from the catalogue the build
writes, so the server and the creator work from one source:

* ``requiresPower``: once the sheet knows ``atRating`` powers of a Discipline,
  the named power must be one of them. Descendant of Baron Vollgirre 2 is the
  only one today (Vicissitude by the second Protean dot). Only a power the
  creator's Discipline data names can be required.
* ``staffPowerCheck``: a rule the Discipline data cannot check, because it says
  nothing about which Oblivion powers "relate to perception or gaining
  information" (Descendant of the Ankou 2) or which Protean power has
  Vicissitude as a prerequisite (Descendant of Baron Vollgirre 2, fourth dot).
  Nothing is enforced; the staff review page prints the rule with the powers
  the sheet holds.

Enforcement follows cc_ceremonies (#573): a player's submit, and a player's
save to a draft in review, are refused with 422 ``loresheet_required_power_missing``
while a held dot's required power is missing, staff included when they submit;
staff saves and approval are not held to it, and the review page lists the
problems as a warning that never blocks. Approved characters are left alone.

Dots are found as held_dots() finds them and read from the catalogue; with no
usable catalogue nothing is held, and submit already refuses a draft that holds
loresheet dots then (loresheet_catalog_unavailable). Only a dot's own top-level
effects are read. A power counts as known by name, trimmed and case-insensitive,
wherever it came from, so an Ingrained Discipline Vicissitude satisfies the rule
(owner ruling). The rating counts every power held in the Discipline and ignores
``source: "ingrained"``, unlike rating_power_count: a creation draft can never
legitimately carry that marker (the creator never writes it; only approving a
post-approval spend and importing a sheet do), so honouring a client-authored one
would let a player tag a regular power and drop below the rating. The rule is for
creation only: nothing here runs on an approved character.

The problem lines are word for word what the creator prints
(loresheetPowers.ts ``loresheetPowerProblems``); a test in each app runs the
same cases. Keep the two in step.
"""
from __future__ import annotations

from typing import Any

from .cc_loresheet_effects import held_dots

CODE = 'loresheet_required_power_missing'


def _key(value: Any) -> str:
    """How names are compared: trimmed, case-insensitive (a sheet is client-authored)."""
    return value.strip().casefold() if isinstance(value, str) else ''


def _title(text: str) -> str:
    return ' '.join(w[:1].upper() + w[1:] for w in text.split(' '))


def _int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _entries() -> list[dict]:
    from .cc_background_stories import _catalog_entries  # avoid an import cycle at load
    return _catalog_entries()


def _powers(char_data: Any, discipline: str) -> list[dict]:
    held = char_data.get('disciplines') if isinstance(char_data, dict) else None
    return [p for p in held if isinstance(p, dict) and _key(p.get('discipline')) == _key(discipline)] \
        if isinstance(held, list) else []


def _effects(char_data: Any, kind: str) -> list[tuple[dict, dict, dict]]:
    """``(entry, dot, effect)`` for each top-level effect of ``kind`` on a held, unbanned dot."""
    if not isinstance(char_data, dict):
        return []
    out = []
    for entry, dot in held_dots(char_data, _entries()):
        if entry.get('status') == 'banned' or dot.get('status') == 'banned':
            continue
        effects = dot.get('effects')
        out.extend((entry, dot, e) for e in (effects if isinstance(effects, list) else [])
                   if isinstance(e, dict) and e.get('kind') == kind)
    return out


def required_power_problems(char_data: Any) -> list[str]:
    """One line per required power the sheet lacks; ``[]`` when none."""
    lines: list[str] = []
    for entry, dot, effect in _effects(char_data, 'requiresPower'):
        discipline, power = effect.get('discipline'), effect.get('power')
        at_rating = _int(effect.get('atRating'))
        if not isinstance(discipline, str) or not isinstance(power, str) or at_rating is None:
            continue
        held = _powers(char_data, discipline)
        # Every power counts, whatever its ``source`` marker (see the module docstring).
        if len(held) < at_rating:
            continue
        if any(_key(p.get('name')) == _key(power) for p in held):
            continue
        line = (f'{entry["name"]} • {dot.get("name")}: once you know {at_rating} '
                f'{_title(discipline)} powers, {power} must be one of them.')
        if line not in lines:
            lines.append(line)
    return lines


def holds_required_power_problem(char_data: Any) -> bool:
    """Whether a save lacks a required power; a save that does is bound to the
    status it was checked against (character_creator.cc_update_draft)."""
    return bool(required_power_problems(char_data))


def required_power_submit_problem(char_data: Any) -> tuple[str, str, list[str]] | None:
    """Why a player's submission is refused over required powers, or None.

    ``(code, message, problems)`` with the code ``loresheet_required_power_missing``;
    the same shape as cc_ceremonies.ceremony_prerequisite_submit_problem, so one
    422 response serves both.
    """
    problems = required_power_problems(char_data)
    if not problems:
        return None
    return (CODE,
            'A loresheet you hold requires a power you do not know: '
            f'{" ".join(problems)} Learn the power on the Starting XP step, or take the '
            'loresheet dot off, then submit again.',
            problems)


def staff_power_notes(char_data: Any) -> list[dict]:
    """Power rules staff must check by hand, one per held ``staffPowerCheck``.

    Each is ``{loresheet, dot, text, discipline, powers}``: the rule's text and the
    names of the powers the sheet holds in that Discipline, in sheet order.
    """
    notes: list[dict] = []
    for entry, dot, effect in _effects(char_data, 'staffPowerCheck'):
        text, discipline = effect.get('text'), effect.get('discipline')
        if not isinstance(text, str) or not isinstance(discipline, str):
            continue
        notes.append({
            'loresheet': entry.get('name') or entry.get('id'),
            'dot': dot.get('name'),
            'text': text,
            'discipline': _title(discipline),
            'powers': [p['name'].strip() for p in _powers(char_data, discipline)
                       if isinstance(p.get('name'), str) and p['name'].strip()],
        })
    return notes
