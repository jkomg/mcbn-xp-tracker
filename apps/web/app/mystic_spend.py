"""Mystic of the Void bought with XP: the creator's rules, applied to a spend request.

The merit's rules live in cc_mystic_of_the_void and are not repeated here: a request is
judged by putting the merit on a copy of the living sheet at the rating asked for, with the
powers asked for, and asking that module what is wrong with it.

One dot (any clan, one power) and two dots (Hecata and Lasombra, three powers) are two
advantages by storyteller ruling, and a character holds one or the other. On the sheet that
is one entry whose rating says which, so two dots replaces one and pays for the dot between.

The powers travel in the spend's ``power_name``, comma separated (no Oblivion power has a
comma in its name). ``powers_before`` on the merit keeps the choice that two dots replaced,
so a reversal can put it back.
"""
from __future__ import annotations

import copy
import re
from typing import Any

from .background_owners import _int
from .cc_mystic_of_the_void import (MYSTIC_OF_THE_VOID, OBLIVION_POWERS, POWERS_ONE_DOT,
                                    POWERS_TWO_DOTS, mystic_problems, mystic_staff_notes,
                                    pick_problems, powers_needed)

ADVANTAGE = 'Advantage (Merit/Background)'
_TYPED = re.compile(r'mystic\s+of\s+the\s+void(?:\s*[(:-]?\s*([12]|•{1,2})(?:\s*dots?)?\s*\)?)?', re.IGNORECASE)


def typed_rating(trait_name: Any) -> tuple[bool, int | None]:
    """``(is it the merit, the rating written after its name)``: "Mystic of the Void 2"."""
    match = _TYPED.fullmatch(trait_name.strip()) if isinstance(trait_name, str) else None
    if not match:
        return False, None
    said = match.group(1)
    return True, None if not said else int(said) if said.isdigit() else len(said)


def is_mystic_spend(category: Any, trait_name: Any) -> bool:
    return category == ADVANTAGE and typed_rating(trait_name)[0]


def chosen_powers(power_name: Any) -> list[str]:
    """The powers a request names, each spelled as the catalogue spells it."""
    spelled = {name.casefold(): name for name in OBLIVION_POWERS}
    parts = [' '.join(p.split()) for p in power_name.split(',')] if isinstance(power_name, str) else []
    return [spelled.get(p.casefold(), p) for p in parts if p]


def is_merit(item: Any) -> bool:
    """Whether a sheet entry is the merit, however it is capitalised."""
    return isinstance(item, dict) and isinstance(item.get('name'), str) and \
        item['name'].strip().casefold() == MYSTIC_OF_THE_VOID.casefold()


def _entry(data: Any) -> dict | None:
    merits = data.get('merits') if isinstance(data, dict) else None
    return next((m for m in merits if is_merit(m)), None) \
        if isinstance(merits, list) else None


def _with_merit(data: dict, dots: int, powers: list[str]) -> dict:
    """A copy of the sheet holding the merit as the request would leave it."""
    sheet = copy.deepcopy(data)
    held = _entry(sheet)
    merits = sheet.get('merits') if isinstance(sheet.get('merits'), list) else []
    sheet['merits'] = [m for m in merits if m is not held] + [
        {'name': MYSTIC_OF_THE_VOID, 'level': dots, 'powers': powers}]
    # What creation paid for is settled, and was for another rating.
    sheet.pop('cc_xp_purchases', None)
    return sheet


def mystic_spend_problem(data: Any, trait_name: str, power_name: Any, current_dots: int, new_dots: int,
                         approving: bool = False) -> str:
    """Why the request cannot stand, or ''. ``data`` is the living sheet, None without one:
    the clan and Discipline cannot be checked then, and approval changes no sheet."""
    _is, said = typed_rating(trait_name)
    if said is not None and said != new_dots:
        return f'{MYSTIC_OF_THE_VOID} {said} is {said} dot{"" if said == 1 else "s"}, but this request asks for {new_dots}'
    if new_dots not in (1, 2):
        return f'{MYSTIC_OF_THE_VOID} is a one or two dot merit'
    powers = chosen_powers(power_name)
    if not isinstance(data, dict):
        need = POWERS_ONE_DOT if new_dots == 1 else POWERS_TWO_DOTS
        return '' if len(powers) == need else _count_message(new_dots, need, len(powers))
    held = _int((_entry(data) or {}).get('level'))
    # When asked for, fewer dots held than it starts from is a request queued behind another.
    # By approval they have to be there, or the dot below would never be paid for.
    if held > current_dots or approving and held != current_dots:
        text = f'{MYSTIC_OF_THE_VOID} is {held} on the character sheet, but this request says {current_dots}'
        return text if held > current_dots else f'{text}. If the request for the dot before it is waiting, approve that one first'
    return ' '.join(message for _code, message in mystic_problems(_with_merit(data, new_dots, powers))).rstrip('.')


def _count_message(dots: int, need: int, have: int) -> str:
    return (f'{MYSTIC_OF_THE_VOID} at {dots} dot{"" if dots == 1 else "s"} needs exactly {need} '
            f'Oblivion power{"" if need == 1 else "s"} chosen (you have {have})')


def mystic_spend_notes(data: Any, power_name: Any, new_dots: int) -> list[str]:
    """What staff should look at although the request may stand (no Oblivion dots, a
    Sabbat-restricted power)."""
    return mystic_staff_notes(_with_merit(data, new_dots, chosen_powers(power_name))) \
        if isinstance(data, dict) else []


def record_powers(item: dict, power_name: Any) -> None:
    """Put an approved request's powers on the merit, keeping the choice they replace."""
    if isinstance(item.get('powers'), list):
        item['powers_before'] = item['powers']
    item['powers'] = chosen_powers(power_name)


def restore_powers(item: dict) -> None:
    """After a reversal from two dots to one: the one-dot choice back. Without a record of it
    (an older sheet) the powers stay for a storyteller to trim, since a guess could be wrong."""
    before = item.pop('powers_before', None)
    if isinstance(before, list):
        item['powers'] = before


def mystic_form_data(data: Any) -> dict:
    """What the spend form's script needs to offer the powers."""
    if not isinstance(data, dict):
        return {'sheet': False, 'two': True, 'none_left': False, 'powers': [[n, lv] for n, lv in _by_level(OBLIVION_POWERS)]}
    powers = [[name, level] for name, level in _by_level(OBLIVION_POWERS)
              if pick_problems(data, [name])[0] is None]
    # With no Oblivion dots it may be taken with no power chosen, and staff are told.
    return {'sheet': True, 'two': powers_needed(data, {'level': 2}) > 0, 'powers': powers,
            'none_left': not powers and not mystic_staff_notes(_with_merit(data, 1, []))}


def _by_level(table) -> list[tuple[str, int]]:
    return sorted(table.items(), key=lambda p: (p[1], p[0]))
