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

What is warned about, and nothing else: (1) a held power whose level is greater than
the dots in its Discipline, and (2) a held power whose amalgam prerequisite is not met
(see "Amalgam prerequisites" below). There is no separate dots field on a sheet: as the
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

Amalgam prerequisites (#571, second step, still a warning only). A held power whose
catalogue entry names amalgam prerequisites (``amalgamPrerequisites``: another
Discipline at a level) is warned about when the sheet's rating in that Discipline,
counted as above, is below the level. The prerequisites are read from the server's
own catalogue by Discipline and name, never from the sheet. A held loresheet dot's
``amalgamSubstitute`` effect (Descendant of Baron Vollgirre 2, #478) is honoured the
way the creator honours it (``ccPurchases.powerProblem``): the substitute Discipline's
rating stands in for the named one. If the loresheet catalogue cannot say what the
sheet's dots grant, the amalgam check is skipped rather than guessed. Skipped, never
warned about: a power not in the catalogue (a custom one), a catalogue entry with no
usable prerequisite data, and an unnamed entry. Ingrained powers are checked too
(their amalgam prerequisites are not waived, cc_ingrained_powers), against ordinary
powers only. Amalgam lines follow the level lines.

Not checked, deliberately: the *number* of powers against the dots. In this data
model a Discipline's dots *are* the powers held in it (there is no separate dots
field, and the creator's ``disciplineRating`` is that count), so the two cannot
differ and there is nothing to compare. What a character is entitled to in total
(clan Disciplines at creation, XP, loresheets, merits) is not stated per Discipline
anywhere in the repo, so no entitlement is guessed.

Every entry is examined (the work is linear) and the dot counts are exact. Only the
number of warning lines is capped: at most ``MAX_LINES`` are listed, the largest gap
between level and dots first (then the highest level; ties keep the order each Discipline
first appears in the sheet, and the sheet's order within a Discipline), then one line
"and N more.".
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


def _title(key: str) -> str:
    return ' '.join(w[:1].upper() + w[1:] for w in key.split(' '))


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


def _catalogue_prerequisites() -> dict[tuple[str, str], list[tuple[str, int]]]:
    """(Discipline, power) -> its usable amalgam prerequisites, from the server's catalogue."""
    from .cc_ingrained_powers import power_catalog
    entries, _problem = power_catalog()
    out: dict[tuple[str, str], list[tuple[str, int]]] = {}
    for e in entries:
        needs = e.get('amalgamPrerequisites')
        if not isinstance(needs, list):
            continue
        usable = [(_key(n['discipline']), n['level']) for n in needs
                  if isinstance(n, dict) and _key(n.get('discipline'))
                  and isinstance(n.get('level'), int) and not isinstance(n.get('level'), bool)]
        if usable:
            out[(_key(e['discipline']), _key(e['name']))] = usable
    return out


def _substitutes(char_data: dict, discipline_key: str) -> list[tuple[str, set[str]]] | None:
    """``(use, instead)`` for each held amalgamSubstitute of a Discipline; None when the
    loresheet catalogue cannot say what the sheet's dots grant."""
    try:
        from .cc_background_stories import _read_catalog
        from .cc_loresheet_effects import effects_unavailable
        from .cc_loresheet_powers import _effects
        entries, problem = _read_catalog()
        if effects_unavailable(char_data, entries, problem):
            return None
        out = []
        for _entry, _dot, effect in _effects(char_data, 'amalgamSubstitute'):
            instead = effect.get('instead')
            if _key(effect.get('discipline')) == discipline_key and _key(effect.get('use')) \
                    and isinstance(instead, list):
                out.append((_key(effect['use']), {_key(i) for i in instead if _key(i)}))
        return out
    except Exception:  # a damaged sheet or catalogue must never break the review page
        return None


def _amalgam_lines(char_data: dict, held: list, ratings: dict[str, int]) -> list[str]:
    """One line per held power whose catalogue amalgam prerequisites the sheet's ratings do not meet."""
    prerequisites = _catalogue_prerequisites()
    if not prerequisites:
        return []
    lines: list[str] = []
    seen: set[tuple[str, str]] = set()
    for power in held:
        if not isinstance(power, dict):
            continue
        discipline, name = _key(power.get('discipline')), _key(power.get('name'))
        needs = prerequisites.get((discipline, name))
        if not needs or (discipline, name) in seen:
            continue
        seen.add((discipline, name))
        substitutes = _substitutes(char_data, discipline)
        if substitutes is None:
            return []  # loresheet effects unknown: skip the check rather than guess
        missing = []
        for need, level in needs:
            have = max([ratings.get(need, 0)] + [ratings.get(use, 0) for use, instead in substitutes if need in instead])
            if have < level:
                missing.append(f'{_title(need)} {level} (the sheet holds {have})')
        if missing:
            shown = power['name'].strip()
            lines.append(f'{_title(discipline)}: {shown} needs {" and ".join(missing)} for its amalgam prerequisite'
                         f'{"" if len(missing) == 1 else "s"}.')
    return lines


def _effective_level(power: dict, discipline_key: str, catalogue: dict[tuple[str, str], int]) -> int | None:
    levels = [lv for lv in (_level(power.get('level')), catalogue.get((discipline_key, _key(power.get('name')))))
              if lv is not None]
    return max(levels) if levels else None


def discipline_power_problems(char_data: Any, honour_ingrained_marker: bool = False) -> list[str]:
    """The warning lines alone; see ``discipline_power_report``."""
    return discipline_power_report(char_data, honour_ingrained_marker)[0]


def discipline_power_report(char_data: Any, honour_ingrained_marker: bool = False) -> tuple[list[str], list[str]]:
    """``(lines, kinds)``: the warning lines and which kinds are present before the line cap
    (``'level'`` and/or ``'amalgam'``), so a page can head its box accurately.

    One line per held power whose level is above its Discipline's dots; ``[]`` when none.

    ``honour_ingrained_marker`` is for sheets whose marker the server wrote (a sheet
    import); a draft's marker is client-authored and is ignored. See the module docstring.
    """
    held = char_data.get('disciplines') if isinstance(char_data, dict) else None
    if not isinstance(held, list):
        return [], []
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
    found: list[tuple[int, int, str]] = []  # (gap, level, line), by Discipline in first-appearance order
    for key, rows in groups.items():
        dots = len(rows)
        title = _title(key)
        for power, level in rows.values():
            if level is None or level <= dots:
                continue
            name = power['name'].strip() if isinstance(power.get('name'), str) and power['name'].strip() else 'A power'
            found.append((level - dots, level,
                          f'{title}: {name} is a level {level} power, but the sheet holds only '
                          f'{dots} {title} power{"" if dots == 1 else "s"} ({dots} dot{"" if dots == 1 else "s"}).'))
    found.sort(key=lambda f: (-f[0], -f[1]))  # stable: ties stay in the order above, not sheet order
    # Ratings are the dots counted above; an Ingrained power is checked for its own amalgam
    # prerequisites but never counts toward a rating (honoured only where the server wrote the marker).
    ratings = {key: len(rows) for key, rows in groups.items()}
    amalgam = _amalgam_lines(char_data, held, ratings)
    everything = [f[2] for f in found] + amalgam
    lines = everything[:MAX_LINES]
    if len(everything) > MAX_LINES:
        lines.append(f'and {len(everything) - MAX_LINES} more.')
    return lines, [k for k, present in (('level', found), ('amalgam', amalgam)) if present]


def discipline_power_heading(kinds: Any, subject: str) -> str:
    """The warning box's heading for what is present; ``subject`` is "draft" or "import"."""
    kinds = set(kinds or ())
    if kinds == {'level'}:
        what = 'Discipline powers above the dots behind them'
    elif kinds == {'amalgam'}:
        what = 'Discipline powers whose amalgam prerequisite is not met'
    else:
        what = 'Discipline power problems'
    return f'This {subject} holds {what}.'
