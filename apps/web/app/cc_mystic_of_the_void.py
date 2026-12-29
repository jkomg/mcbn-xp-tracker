"""Mystic of the Void (#481): the Oblivion powers the merit counts as known.

Book text (owner-supplied):

    • or •• Mystic of the Void: Choose one Oblivion Power you do not know with a
    level equal to or less than your current dots in Oblivion. You count as
    knowing that Power for the purpose of prerequisites to learning Oblivion
    Ceremonies. If you later learn a Power chosen for this Merit, you may select
    a new Power to replace it from among those you do not know. Hecata and
    Lasombra characters may select this merit at the two-dot level and choose
    three Oblivion Powers in lieu of one.

The creator stores the chosen powers by name in a ``powers`` list on the merit's
entry in the sheet's ``merits`` (apps/character-app/src/data/MysticOfTheVoid.ts is
its twin). The draft JSON is client-authored, so nothing here trusts its shape.

A player's submit, and a player's later save to a draft in review, are refused
while the merit is wrong: a rating the clan may not take, the wrong number of powers, or a power that is unknown, already known,
too high a level or chosen twice. Owner rulings: the merit may be taken with no
Oblivion dots (nothing can be chosen, staff are flagged), a power with amalgam
prerequisites may be chosen (the merit only counts toward Ceremony prerequisites),
and Umbrous Clutch may be chosen (Sabbat-restricted, staff are flagged). A power a player learns after choosing it
(Starting XP, say) makes the pick invalid, and the merit has to be chosen again.
Staff saving a sheet are not held to it, and approval never blocks on it; the
review page shows the powers and flags any that no longer qualify. Replacing a
power after approval is a Storyteller edit of the sheet.

The chosen powers are shown on the sheets, the wiki stats block and the PDF
(#545). The sheets and the wiki use mystic_powers_display; the PDF is built in the
creator, which has its own twin (mysticPickLabels in MysticOfTheVoid.ts, names only, no
levels) and skips a non-string pick where mystic_powers_display shows it as
'(not a power name)'. They also count as known for Ceremony
prerequisites, which the server checks at submit (#545 item 2, cc_ceremonies):
mystic_known_powers is what that check uses.

The Oblivion powers and their levels are not kept here: they are read from
discipline-power-catalog.json, which the creator's build writes from Disciplines.ts
(#545 item 4; ``npm run catalog``). Without that file a power chosen for the merit
is refused as unverifiable (CATALOG_MISSING).
"""
from __future__ import annotations

import os
from collections.abc import Iterator, Mapping
from functools import lru_cache
from typing import Any

from .cc_ingrained_powers import read_power_catalog
from .cc_merit_detail import clean_text_detail
from .cc_normalize import scrub_unencodable_text

MYSTIC_OF_THE_VOID = 'Mystic of the Void'
TWO_DOT_CLANS = frozenset({'hecata', 'lasombra'})
# Allowed, but staff are told (owner ruling): a power under a Sabbat restriction.
STAFF_CHECK_POWERS = {'Umbrous Clutch': 'Sabbat-restricted'}
POWERS_ONE_DOT = 1
POWERS_TWO_DOTS = 3

OBLIVION = 'oblivion'
_CATALOG_JSON = os.path.normpath(
    os.path.join(os.path.dirname(__file__), 'static', 'character-app', 'discipline-power-catalog.json')
)
CATALOG_UNAVAILABLE = ('The Discipline power catalogue is missing from this deploy, so the powers '
                       f'chosen for {MYSTIC_OF_THE_VOID} cannot be checked.')


@lru_cache(maxsize=1)
def _cached_table() -> dict[str, int]:
    entries, problem = read_power_catalog(_CATALOG_JSON)
    if problem:
        return {}
    return {e['name']: e['level'] for e in entries if e['discipline'] == OBLIVION}


def _oblivion_table() -> dict[str, int]:
    """Oblivion power name -> level, from discipline-power-catalog.json; {} when it is unavailable.

    The catalogue is written by the creator's build from Disciplines.ts (``npm run
    catalog``) and read as cc_ingrained_powers reads it. Nothing here keeps a copy of
    the powers: a power added to Disciplines.ts is known here once the catalogue is
    rebuilt. Without the catalogue (a checkout that has not run ``npm run catalog``;
    CI requires it, see tests/conftest.py) the table is empty, and a pick is refused
    as unverifiable (``CATALOG_MISSING``) rather than trusted or called unknown. Cached,
    as the catalogue only changes with a deploy.
    """
    return _cached_table()


class _OblivionPowers(Mapping):
    """The read-only ``OBLIVION_POWERS`` table, read from the catalogue on use."""

    def __getitem__(self, name: str) -> int:
        return _oblivion_table()[name]

    def __iter__(self) -> Iterator[str]:
        return iter(_oblivion_table())

    def __len__(self) -> int:
        return len(_oblivion_table())


# Every Oblivion power the creator offers, with its level (Disciplines.ts, through the catalogue).
OBLIVION_POWERS: Mapping[str, int] = _OblivionPowers()

# Problem codes, in the order a player is told about them.
MULTIPLE = 'mystic_multiple'
BAD_LEVEL = 'mystic_bad_level'
CLAN_LIMIT = 'mystic_clan_limit'
WRONG_COUNT = 'mystic_wrong_count'
UNKNOWN_POWER = 'mystic_unknown_power'
DUPLICATE_POWER = 'mystic_duplicate_power'
KNOWN_POWER = 'mystic_known_power'
POWER_TOO_HIGH = 'mystic_power_too_high'
PURCHASE_MISMATCH = 'mystic_purchase_mismatch'
CATALOG_MISSING = 'mystic_catalog_missing'

Problem = tuple[str, str]


def _entries(char_data: Any) -> list[dict]:
    merits = char_data.get('merits') if isinstance(char_data, dict) else None
    return [m for m in merits if isinstance(m, dict) and m.get('name') == MYSTIC_OF_THE_VOID] \
        if isinstance(merits, list) else []


def _purchases(char_data: Any) -> list[dict]:
    """Every Starting XP purchase named for the merit, whatever its kind."""
    purchases = char_data.get('cc_xp_purchases') if isinstance(char_data, dict) else None
    return [p for p in purchases if isinstance(p, dict) and p.get('name') == MYSTIC_OF_THE_VOID] \
        if isinstance(purchases, list) else []


def _picks(entry: dict) -> list[Any]:
    powers = entry.get('powers')
    return powers if isinstance(powers, list) else []


def _oblivion_known(char_data: dict) -> tuple[int, set[str]]:
    """``(dots, names)``: Oblivion dots are the Oblivion powers held, as the creator counts them."""
    held = char_data.get('disciplines')
    powers = [p for p in held if isinstance(p, dict) and p.get('discipline') == 'oblivion'] \
        if isinstance(held, list) else []
    # Powers bought through Ingrained Discipline are known but add no dot (#530).
    dots = sum(1 for p in powers if p.get('source') != 'ingrained')
    return dots, {p['name'] for p in powers if isinstance(p.get('name'), str)}


def _clan_may_take_two(char_data: dict) -> bool:
    return str(char_data.get('clan') or '').strip().lower() in TWO_DOT_CLANS


def _level(entry: dict) -> int | None:
    level = entry.get('level')
    return level if isinstance(level, int) and not isinstance(level, bool) and level in (1, 2) else None


def powers_needed(char_data: Any, entry: dict) -> int:
    """How many powers the entry must name: 0 for a rating that is not allowed."""
    level = _level(entry)
    if level == 1:
        return POWERS_ONE_DOT
    if level == 2 and isinstance(char_data, dict) and _clan_may_take_two(char_data):
        return POWERS_TWO_DOTS
    return 0


def pick_problems(char_data: dict, picks: list[Any]) -> list[Problem | None]:
    """One entry per pick: the (code, message) it fails with, or None when it stands."""
    dots, known = _oblivion_known(char_data)
    table = _oblivion_table()
    if not table and picks:
        return [(CATALOG_MISSING, CATALOG_UNAVAILABLE)] * len(picks)
    out: list[Problem | None] = []
    for i, pick in enumerate(picks):
        if not isinstance(pick, str) or pick not in table:
            shown = clean_text_detail(pick) if isinstance(pick, str) else ''
            out.append((UNKNOWN_POWER, f'{shown or "A chosen power"} is not an Oblivion power.'))
        elif pick in picks[:i]:
            out.append((DUPLICATE_POWER, f'{pick} is chosen more than once.'))
        elif pick in known:
            out.append((KNOWN_POWER, f'You already know {pick}, so it cannot also be chosen. Choose another.'))
        elif table[pick] > dots:
            out.append((POWER_TOO_HIGH,
                        f'{pick} is level {table[pick]}, and you have {dots} '
                        f'dot{"" if dots == 1 else "s"} of Oblivion.'))
        else:
            out.append(None)
    return out


def mystic_problems(char_data: Any) -> list[Problem]:
    """Everything wrong with the merit on this sheet, as ``(code, message)``; [] when fine or not taken."""
    entries = _entries(char_data)
    if not entries:
        # A purchase with no merit entry is not "not taken": the creator rebuilds the merit
        # from the purchase on replay, so it is judged on its own.
        if _purchases(char_data):
            return [(PURCHASE_MISMATCH,
                     f'{MYSTIC_OF_THE_VOID} was bought with Starting XP but is not on the sheet as a merit. '
                     'Choose it again on the Starting XP step.')]
        return []
    problems: list[Problem] = []
    if len(entries) > 1:
        problems.append((MULTIPLE, f'{MYSTIC_OF_THE_VOID} can be taken only once.'))
    entry = entries[0]
    level = _level(entry)
    if level is None:
        problems.append((BAD_LEVEL, f'{MYSTIC_OF_THE_VOID} is a one or two dot merit.'))
    elif level == 2 and not _clan_may_take_two(char_data):
        problems.append((CLAN_LIMIT, f'{MYSTIC_OF_THE_VOID} at two dots is for Hecata and Lasombra only.'))
    # With no Oblivion dots nothing can be chosen and the merit is allowed (staff are
    # flagged, see mystic_review); the count rule applies once there is a dot to choose from.
    picks = _picks(entry)
    need = powers_needed(char_data, entry) if _oblivion_known(char_data)[0] > 0 else 0
    if need and len(picks) != need:
        problems.append((WRONG_COUNT,
                         f'{MYSTIC_OF_THE_VOID} at {level} dot{"" if level == 1 else "s"} needs exactly '
                         f'{need} Oblivion power{"" if need == 1 else "s"} chosen (you have {len(picks)}).'))
    for problem in pick_problems(char_data, picks):
        # With no catalogue every pick fails the same way: say so once.
        if problem is not None and not (problem[0] == CATALOG_MISSING and problem in problems):
            problems.append(problem)
    return problems + _purchase_problems(char_data, entry)


def _purchase_problems(char_data: dict, entry: dict) -> list[Problem]:
    """A Starting XP purchase of the merit must carry the powers the entry names.

    The creator rebuilds a bought merit from its purchase every time it replays the
    list, so a purchase that disagrees with the sheet would change the choice the
    next time the draft is opened (the same reason purchases carry a ``detail``).
    """
    sheet = _picks(entry)
    for purchase in _purchases(char_data):
        raw = purchase.get('powers')
        bought = raw if isinstance(raw, list) else []
        if purchase.get('kind') != 'merit':
            return [(PURCHASE_MISMATCH,
                     f'{MYSTIC_OF_THE_VOID} was bought with Starting XP under the wrong kind (merit expected). '
                     'Choose it again on the Starting XP step.')]
        if len(bought) != len(sheet) or sorted(map(repr, bought)) != sorted(map(repr, sheet)):
            return [(PURCHASE_MISMATCH,
                     f'{MYSTIC_OF_THE_VOID} was bought with Starting XP with different powers than the sheet '
                     'names. Choose them again on the Starting XP step.')]
    return []


def mystic_known_powers(char_data: Any) -> list[str]:
    """The Oblivion powers the merit counts as known for Ceremony prerequisites.

    Mirrors mysticKnownPowers in MysticOfTheVoid.ts: the distinct picks that
    stand (see pick_problems), up to the number the rating and clan allow. A
    power already known counts through the Discipline itself, so it is left out
    here. Any shape of sheet is safe to pass.
    """
    entries = _entries(char_data)
    if not entries:
        return []
    room = powers_needed(char_data, entries[0])
    out: list[str] = []
    for pick in _picks(entries[0]):
        if len(out) >= room:
            break
        if isinstance(pick, str) and pick not in out and pick_problems(char_data, [pick])[0] is None:
            out.append(pick)
    return out


def holds_mystic_problem(char_data: Any) -> bool:
    """Whether a save carries the merit wrongly (binds it to the status it was checked against)."""
    return bool(mystic_problems(char_data))


def mystic_submit_problem(char_data: Any) -> tuple[str, str, list[str]] | None:
    """The reason a player's submission is refused over Mystic of the Void, or None.

    Returns ``(code, message, problems)``: the first problem's code, a message that
    lists every problem, and the problems one per line. Binds a player's submit and
    their later saves to a draft in review; staff editing a sheet are not held to it.
    """
    problems = mystic_problems(char_data)
    if not problems:
        return None
    lines = [message for _, message in problems]
    return (problems[0][0],
            f'{MYSTIC_OF_THE_VOID} needs fixing before this can be submitted: {" ".join(lines)} '
            'Choose the powers again on the Freebies or Starting XP step, then submit again.',
            lines)


def mystic_staff_notes(char_data: Any) -> list[str]:
    """What staff are told to check although the player's submission is not refused for it.

    The merit taken with no Oblivion dots, and a chosen power under a Sabbat restriction
    (owner rulings). Read-only; neither blocks approval.
    """
    entries = _entries(char_data)
    if not entries:
        return []
    notes = []
    if _oblivion_known(char_data)[0] == 0:
        notes.append(f'{MYSTIC_OF_THE_VOID} taken with no Oblivion dots \u2014 check with staff.')
    for power, why in STAFF_CHECK_POWERS.items():
        if power in _picks(entries[0]):
            notes.append(f'{MYSTIC_OF_THE_VOID} names {power} ({why}) \u2014 check with staff.')
    return notes


def mystic_review(char_data: Any) -> dict | None:
    """What the staff review page shows, or None when the merit is not on the sheet.

    ``picks`` lists every saved entry cleaned for display with the reason it does not
    qualify (or ''), ``need`` is how many the rating asks for (0 with no Oblivion dots),
    ``flags`` the warnings for a sheet a player's submit would refuse, ``notes`` what staff
    are asked to check on one it would not.
    """
    entries = _entries(char_data)
    if not entries:
        return None
    entry = entries[0]
    picks = _picks(entry)
    judged = pick_problems(char_data, picks)
    table = _oblivion_table()
    rows = []
    for i, pick in enumerate(picks):
        if isinstance(pick, str):
            # Display only: a lone surrogate (a draft stored before they were refused) cannot be encoded.
            shown = scrub_unencodable_text(clean_text_detail(pick)) or '(blank)'
        else:
            shown = '(not a power name)'
        problem = judged[i]
        rows.append({
            'name': shown,
            'level': table.get(pick) if isinstance(pick, str) else None,
            'problem': problem[1] if problem else '',
        })
    return {
        'picks': rows,
        'need': powers_needed(char_data, entry) if _oblivion_known(char_data)[0] > 0 else 0,
        'flags': [message for _, message in mystic_problems(char_data)],
        'notes': mystic_staff_notes(char_data),
    }


def mystic_powers_display(char_data: Any) -> list[str]:
    """The chosen powers as the sheets and the wiki stats list them (#545).
    (The PDF is built in the creator, from mysticPickLabels, and lists names only.)

    ``['Shadow Cast (L2)', ...]``: each pick cleaned like the review page's, with the level
    when it is a known Oblivion power. [] when the merit is not on the sheet or names nothing
    (nothing is invented for a sheet that has none). Any shape of sheet is safe to pass.
    """
    review = mystic_review(char_data)
    if not review:
        return []
    return [f'{p["name"]} (L{p["level"]})' if p['level'] else p['name'] for p in review['picks']]
