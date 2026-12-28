"""Powers bought with XP through the Ingrained Discipline flaw (#530).

Book: the flaw opens "three ranks' worth of new powers in that Discipline" to
buy with XP, each at the cost of a new level bought for the first time (level
x 5); they "do not affect the overall Discipline rating". So:

- the spend category is ``Ingrained Discipline power`` (packages/api-contract),
  costed by packages/rules/xp_costs.json;
- it is offered only while the sheet holds exactly one Ingrained Discipline flaw
  naming a Discipline, and only in that Discipline;
- the levels bought (pending plus approved) add up to 3 or less, so three level
  1 powers, a 1 and a 2, or one level 3;
- an approved power is written to the sheet's ``disciplines`` list marked
  ``source: "ingrained"``, and every place that counts powers as the Discipline's
  rating skips those (``rating_power_count``);
- if the flaw is later bought off or removed the powers stay and staff are
  warned (``ingrained_orphan_flags``): the owner's ruling.

Whether a power exists, and at what level, comes from
discipline-power-catalog.json, which the creator's build writes from its own
Discipline data (src/data/disciplinePowerCatalog.ts) beside the loresheet
catalogue. Without it the spend is refused rather than trusted.
"""
from __future__ import annotations

import json
import logging
import os
from functools import lru_cache
from typing import Any

from .cc_merit_detail import INGRAINED_DISCIPLINE, clean_detail, rating_power_count  # noqa: F401

logger = logging.getLogger(__name__)

CATEGORY = 'Ingrained Discipline power'
SOURCE = 'ingrained'
MAX_TOTAL_LEVELS = 3

_CATALOG_JSON = os.path.normpath(
    os.path.join(os.path.dirname(__file__), 'static', 'character-app', 'discipline-power-catalog.json')
)
CATALOG_UNAVAILABLE = ('The Discipline power catalogue is missing from this deploy, so the power '
                       'cannot be checked.')


def is_ingrained_power(power: Any) -> bool:
    return isinstance(power, dict) and power.get('source') == SOURCE


def read_power_catalog(path: str) -> tuple[list[dict], str | None]:
    """``(entries, problem)`` from discipline-power-catalog.json; entries are
    ``{discipline, name, level}``."""
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
    except FileNotFoundError:
        return [], CATALOG_UNAVAILABLE
    except (OSError, ValueError) as exc:
        logger.warning('discipline-power-catalog.json unreadable: %s', exc)
        return [], CATALOG_UNAVAILABLE
    if not isinstance(data, list):
        return [], CATALOG_UNAVAILABLE
    entries = [e for e in data if isinstance(e, dict) and isinstance(e.get('discipline'), str)
               and isinstance(e.get('name'), str) and isinstance(e.get('level'), int)
               and not isinstance(e.get('level'), bool)]
    return entries, (None if entries else CATALOG_UNAVAILABLE)


@lru_cache(maxsize=1)
def _cached_catalog() -> tuple[list[dict], str | None]:
    return read_power_catalog(_CATALOG_JSON)


def power_catalog() -> tuple[list[dict], str | None]:
    """The catalogue as ``(entries, problem)``; cached, as it only changes with a deploy."""
    return _cached_catalog()


def ingrained_discipline(char_data: Any) -> str | None:
    """The Discipline the character's one Ingrained Discipline flaw names, or None.

    None unless there is exactly one such flaw with a known Discipline chosen: with
    two (against the book) or none chosen, no power is on offer.
    """
    flaws = char_data.get('flaws') if isinstance(char_data, dict) else None
    mine = [f for f in flaws or [] if isinstance(f, dict) and f.get('name') == INGRAINED_DISCIPLINE]
    if len(mine) != 1:
        return None
    return clean_detail(mine[0]) or None


def sheet_ingrained_powers(char_data: Any) -> list[dict]:
    held = char_data.get('disciplines') if isinstance(char_data, dict) else None
    return [p for p in held or [] if is_ingrained_power(p)]


def _live_spends(character_name: str, exclude_row: int | None, include_pending: bool = True) -> list:
    """Ingrained spends for the character: approved, and pending too unless told not (a reversed
    spend is Pending)."""
    from sqlalchemy import func
    from app.db import DbSpendRequest
    from app.name_match import name_matches
    q = DbSpendRequest.query.filter(
        name_matches(DbSpendRequest.character_name, character_name),
        DbSpendRequest.spend_category == CATEGORY,
        func.lower(DbSpendRequest.status).in_(('pending', 'approved') if include_pending else ('approved',)),
    )
    if exclude_row:
        q = q.filter(DbSpendRequest.id != exclude_row)
    return q.all()


def levels_in_use(character_name: str, char_data: Any, exclude_row: int | None = None,
                  include_pending: bool = True) -> dict[str, int]:
    """Power name (lower case) -> level, for every Ingrained power already on the sheet
    or in a pending or approved spend. One power is counted once."""
    used: dict[str, int] = {}
    for p in sheet_ingrained_powers(char_data):
        level = p.get('level')
        used[str(p.get('name') or '').lower()] = level if isinstance(level, int) else 0
    for row in _live_spends(character_name, exclude_row, include_pending):
        used[(row.power_name or '').lower()] = row.new_dots
    return used


def ingrained_power_problem(character_name: str, trait_name: str, power_name: str, level: int,
                            exclude_row: int | None = None, at_approval: bool = False) -> str | None:
    """Why an Ingrained Discipline power cannot be bought, or None if it can.

    Checked on the character's approved sheet, never on what the client says. Run
    at submit (player form, bot API, wish-list) and again at approval, where
    ``exclude_row`` leaves the spend being approved out of the running total.

    At submit the total counts pending and approved powers, so a player cannot ask
    for more than three levels. At approval only approved ones count: requests
    that raced past the submit check (two submits at once) are then approved in
    the order staff process them, the first that fits and not the ones after it,
    rather than each blocking the other.
    """
    from app.character_sheet import _load_approved_sheet_data
    data = _load_approved_sheet_data(character_name)
    if data is None:
        return 'Ingrained Discipline powers need an approved character sheet.'
    chosen = ingrained_discipline(data)
    if chosen is None:
        return 'Only a character with exactly one Ingrained Discipline flaw, naming a Discipline, can buy these powers.'
    if (trait_name or '').strip().lower() != chosen.lower():
        return f'Ingrained Discipline powers can only be bought in {chosen}, the Discipline the flaw names.'
    name = (power_name or '').strip()
    if not name:
        return 'A power name is required.'
    if not isinstance(level, int) or isinstance(level, bool) or not 1 <= level <= MAX_TOTAL_LEVELS:
        return f'An Ingrained Discipline power must be level 1 to {MAX_TOTAL_LEVELS}.'

    entries, problem = power_catalog()
    if problem:
        return problem
    match = next((e for e in entries if e['discipline'].lower() == chosen.lower()
                  and e['name'].lower() == name.lower()), None)
    if match is None:
        return f'"{name[:60]}" is not a {chosen} power.'
    if match['level'] != level:
        return f'{match["name"]} is a level {match["level"]} power, not level {level}.'

    held = data.get('disciplines')
    if any(isinstance(p, dict) and str(p.get('name') or '').lower() == match['name'].lower()
           and str(p.get('discipline') or '').lower() == chosen.lower() for p in held or []):
        return f'The character already has {match["name"]}.'

    # The power's amalgam prerequisites (another Discipline's rating) are not waived
    # by the flaw. They are met by ordinary powers only, never by Ingrained ones.
    for need in match.get('amalgamPrerequisites') or []:
        if not isinstance(need, dict) or not isinstance(need.get('level'), int):
            continue
        key = str(need.get('discipline') or '').lower()
        if rating_power_count(data, key) < need['level']:
            return (f'{match["name"]} needs {key.title()} {need["level"]} (an amalgam prerequisite), '
                    f'and the character has {rating_power_count(data, key)}.')

    used = levels_in_use(character_name, data, exclude_row, include_pending=not at_approval)
    if match['name'].lower() in used:
        return f'{match["name"]} is already bought, or waiting for approval, through Ingrained Discipline.'
    total = sum(used.values()) + level
    if total > MAX_TOTAL_LEVELS:
        return (f'Ingrained Discipline allows {MAX_TOTAL_LEVELS} levels of extra powers in all; '
                f'{sum(used.values())} are already bought or pending, so a level {level} power '
                f'would make {total}.')
    return None


def canonical_discipline_name(trait_name: str) -> str:
    """The Discipline as the creator spells it (``Blood Sorcery``), else as given."""
    from .cc_merit_detail import _DISCIPLINE_NAMES
    wanted = (trait_name or '').strip().lower()
    return next((n for n in _DISCIPLINE_NAMES if n.lower() == wanted), (trait_name or '').strip())


def canonical_power_name(trait_name: str, power_name: str) -> str:
    """The catalogue's spelling of a power, so the sheet gets one spelling; else as given."""
    entries, _problem = power_catalog()
    for e in entries:
        if e['discipline'].lower() == (trait_name or '').strip().lower() \
                and e['name'].lower() == (power_name or '').strip().lower():
            return e['name']
    return (power_name or '').strip()


def ingrained_offer(character_name: str) -> dict | None:
    """What the spend form shows: ``{'discipline', 'levels_left'}``, or None when the
    category is not on offer (no flaw, or no approved sheet)."""
    from app.character_sheet import _load_approved_sheet_data
    data = _load_approved_sheet_data(character_name)
    chosen = ingrained_discipline(data) if data else None
    if chosen is None:
        return None
    left = MAX_TOTAL_LEVELS - sum(levels_in_use(character_name, data).values())
    return {'discipline': chosen, 'levels_left': max(0, left)}


def ingrained_orphan_flags(char_data: Any) -> list[str]:
    """Warnings for staff: Ingrained-bought powers whose flaw is gone or names another Discipline.

    The powers stay on the sheet (owner ruling); this only tells staff. Read-only.
    """
    flags = []
    chosen = (ingrained_discipline(char_data) or '').lower()
    for p in sheet_ingrained_powers(char_data):
        disc = str(p.get('discipline') or '').lower()
        label = f'{p.get("name") or "A power"} ({disc.title() or "unknown"})'
        if not chosen:
            flags.append(f'{label} was bought through Ingrained Discipline, but the character no longer has '
                         'that flaw. The power stays on the sheet.')
        elif chosen != disc:
            flags.append(f'{label} was bought through Ingrained Discipline, but the flaw now names '
                         f'{chosen.title()}. The power stays on the sheet.')
    return flags


# ── Keeping the mark through a Realm of Darkness import (#530) ───────────────

def bought_powers(character_name: str) -> list[tuple[str, str]]:
    """``(discipline key, power name)`` for each Ingrained power an approved, unreversed
    spend bought for the character."""
    return [((row.trait_name or '').strip().lower(), (row.power_name or '').strip())
            for row in _live_spends(character_name, None, include_pending=False)]


def reconcile_imported_sheet(char_data: Any, character_name: str) -> list[str]:
    """Make the marks on a sheet that replaces the living one match the spends (a Realm of
    Darkness import knows nothing of the mark).

    Mutates ``char_data`` in place: a power an approved, unreversed Ingrained spend bought
    gets the mark, and a mark that no such spend backs is removed. Returns the bought
    powers the sheet does not hold at all, as ``'Name (Discipline)'``, for staff to see.
    """
    if not isinstance(char_data, dict):
        return []
    held = char_data.get('disciplines')
    held = held if isinstance(held, list) else []
    missing = []
    backed: list[dict] = []
    for discipline, name in bought_powers(character_name):
        entry = next((p for p in held if isinstance(p, dict)
                      and str(p.get('name') or '').lower() == name.lower()
                      and str(p.get('discipline') or '').lower() == discipline), None)
        if entry is None:
            missing.append(f'{name} ({discipline.title()})')
        else:
            entry['source'] = SOURCE
            backed.append(entry)
    # A mark nothing backs (the spend was reversed after the import was made, say) goes:
    # left on, the power would stay out of the rating with no spend to reverse it by.
    for p in held:
        if isinstance(p, dict) and p.get('source') == SOURCE and not any(p is b for b in backed):
            del p['source']
    return missing


def missing_bought_flags(char_data: Any, character_name: str) -> list[str]:
    """Staff warnings for an import that lacks Ingrained powers the character bought."""
    probe = json.loads(json.dumps(char_data)) if isinstance(char_data, dict) else char_data
    return [f'{item} was bought through Ingrained Discipline, but this sheet does not list it. '
            'Approving the import removes it from the living sheet.'
            for item in reconcile_imported_sheet(probe, character_name)]
