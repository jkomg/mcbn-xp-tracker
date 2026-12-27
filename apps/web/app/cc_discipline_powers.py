"""Held Discipline powers against the dots behind them: a staff warning (#571).

The server accepts whatever Discipline power entries a draft holds
(``disciplines``). Issue #571 asked whether a player's submit should check them
against the Discipline's dots. Decision: **no refusal and no change to what the
server accepts**; this module only gives the staff review pages a warning.

Why a warning (RULES.md, "Unclear cases follow the owner's past choices: allow
and flag for staff rather than block"; and a V5 rules question needs book text
in the repo, which none of the cases below has): loresheets, merits such as
Ingrained Discipline and Mystic of the Void, free or blanked powers and rituals
can all put a power on a sheet outside the plain "one power per dot" count, and
nothing in the repo says how many powers each dot gives.

What is warned about, and nothing else: a held power whose level is greater than
the dots in its Discipline. There is no separate dots field on a sheet: as the
creator counts it (ccPurchases ``disciplineRating``, mirrored by
``cc_merit_detail.rating_power_count``) a Discipline's dots are the powers held
in it that count toward the rating. The creator itself refuses a power above
``rating + 1`` before it is added (``needs Discipline N``), so the main picker does
not trip this. Two creator paths can: the staff draft editor's custom-power form
(any level from 1) and the In Memoriam picker's undo of a clan power (it does not
remove the powers that depended on it). Those are what the warning is for, with
hand-edited drafts and imports. A sheet whose only power in a Discipline is level 4 has one dot
and trips it: the example in #571 (``oblivion`` / Necrotic Plague / 4), which the
Ceremony prerequisite check (#545 item 2, cc_ceremonies) still accepts.

Which powers are Ingrained is not taken from a draft's own word. A creation draft
can never legitimately carry ``source: "ingrained"`` (the creator never writes it;
only approving a post-approval spend and importing a sheet do), and honouring a
client-authored marker would let a player tag a power and make the warning vanish.
So, as cc_loresheet_powers does, the draft review page counts and judges every
power whatever its marker (``honour_ingrained_marker=False``). A sheet import is
different: the importer builds each power from the export's name, level and
summary only and then re-marks, from the server's own approved Ingrained spends
(``reconcile_imported_sheet``), the powers a spend bought, so the marker on an
import is server-derived and is honoured (``honour_ingrained_marker=True``). Those
powers add no dot and may sit at any level (#530); the existing ingrained flags
cover a missing flaw or too few dots, so they are not warned about twice.

A power is judged at the higher of the level the sheet claims and the level the
server's own Discipline catalogue gives it (``power_catalog``, by Discipline and
name), because the Ceremony prerequisite matches by name only and a player could
otherwise write the wrong level, a string, a float or none to hide the issue's
example. A claimed level is read from an int, a whole float or a digit string; one
that cannot be read counts as none. A power not in the catalogue (a custom one) or
no catalogue at all falls back to the claimed level.

Duplicate entries are one power: entries are deduplicated by Discipline and name
(trimmed, case-insensitive) before dots are counted, keeping the highest level, so
listing a power again does not raise the dots. Unnamed entries are not merged:
each counts as its own power, as the creator and ``rating_power_count`` count them.

Not warned about, so no false warnings: Mystic of the Void picks (stored on the
merit, never in ``disciplines``; tested by a submit through the real route). Ghoul,
Caitiff, Thin-blood and predator-type sheets with ordinary powers are tested the
same way. Powers from loresheet dots and In Memoriam era XP are not tested through
a real route; from the code they land in ``disciplines`` as ordinary powers that
count as dots (loresheet effects only open Disciplines or set prices), so no
special case is made for them. If one turns out to put a power above the dots, the
warning will show and staff will judge it.

Not checked, deliberately: the *number* of powers against the dots (a power count
is the dots in this data model, so there is nothing to compare), and amalgam
prerequisites (no book text in the repo; Descendant of Baron Vollgirre's
substitution rule makes them a judgement call).

Every entry is examined (the work is linear) and the dot counts are exact. Only the
number of warning lines is capped: at most ``MAX_LINES`` are listed, the largest gap
between level and dots first (then the highest level), then one line "and N more.".
Padding a sheet with harmless entries therefore cannot push a power's line out of view.

Read-only: nothing is saved or refused, and the draft is never changed. Names are
compared trimmed and case-insensitively, and the sheet is client-authored, so
nothing here trusts its shape.
"""
from __future__ import annotations

from typing import Any

INGRAINED_SOURCE = 'ingrained'
# The most warning lines one sheet lists, so a draft of thousands of bad powers cannot flood the page.
MAX_LINES = 25


def _key(value: Any) -> str:
    return value.strip().casefold() if isinstance(value, str) else ''


def _level(value: Any) -> int | None:
    """The level a sheet claims, read from an int, a whole float or a digit string."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value) if value.is_integer() and abs(value) < 1e6 else None
    if isinstance(value, str) and value.strip().isascii() and value.strip().isdigit() and len(value.strip()) < 7:
        return int(value.strip())
    return None


def _catalogue_levels() -> dict[tuple[str, str], int]:
    from .cc_ingrained_powers import power_catalog  # the server's own Discipline data
    entries, _problem = power_catalog()
    return {(_key(e['discipline']), _key(e['name'])): e['level'] for e in entries}


def _effective_level(power: dict, discipline_key: str, catalogue: dict[tuple[str, str], int]) -> int | None:
    levels = [lv for lv in (_level(power.get('level')), catalogue.get((discipline_key, _key(power.get('name')))))
              if lv is not None]
    return max(levels) if levels else None


def discipline_power_problems(char_data: Any, honour_ingrained_marker: bool = False) -> list[str]:
    """One line per held power whose level is above its Discipline's dots; ``[]`` when none.

    ``honour_ingrained_marker`` is for sheets whose marker the server wrote (a sheet
    import); a draft's marker is client-authored and is ignored. See the module docstring.
    """
    held = char_data.get('disciplines') if isinstance(char_data, dict) else None
    if not isinstance(held, list):
        return []
    catalogue = _catalogue_levels()
    # Grouped by Discipline, in the order each first appears, one entry per named
    # power (every unnamed entry is its own), each at its effective level. Linear:
    # a dict keyed by name, and unnamed entries get a key no name can have.
    groups: dict[str, dict[Any, tuple[dict, int | None]]] = {}
    for index, power in enumerate(held):
        if not (isinstance(power, dict) and _key(power.get('discipline'))):
            continue
        if honour_ingrained_marker and power.get('source') == INGRAINED_SOURCE:
            continue
        key = _key(power['discipline'])
        level = _effective_level(power, key, catalogue)
        rows = groups.setdefault(key, {})
        name_key: Any = _key(power.get('name')) or ('unnamed', index)
        kept = rows.get(name_key)
        if kept is None or (level or 0) > (kept[1] or 0):
            rows[name_key] = (power, level)
    found: list[tuple[int, int, str]] = []  # (gap, level, line), in sheet order
    for key, rows in groups.items():
        dots = len(rows)
        title = ' '.join(w[:1].upper() + w[1:] for w in key.split(' '))
        for power, level in rows.values():
            if level is None or level <= dots:
                continue
            name = power['name'].strip() if isinstance(power.get('name'), str) and power['name'].strip() else 'A power'
            found.append((level - dots, level,
                          f'{title}: {name} is a level {level} power, but the sheet holds only '
                          f'{dots} {title} power{"" if dots == 1 else "s"} ({dots} dot{"" if dots == 1 else "s"}).'))
    found.sort(key=lambda f: (-f[0], -f[1]))  # stable: sheet order breaks ties
    lines = [line for _gap, _level, line in found[:MAX_LINES]]
    if len(found) > MAX_LINES:
        lines.append(f'and {len(found) - MAX_LINES} more.')
    return lines
