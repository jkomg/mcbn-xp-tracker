"""Beautiful and Stunning: one advantage at 2 dots and at 4 (ruling of 2027-01-01).

Stunning takes Beautiful's place, and Beautiful's 2 dots count toward it, so the upgrade is
2 dots, 6 XP. The creator does the same with Starting XP (GRANT_UPGRADES in
loresheetGrants.ts, ccPurchases.ts). The sheet never holds both as bought.
"""

from typing import Any

BEAUTIFUL, STUNNING = 'Beautiful', 'Stunning'
_DOTS = {BEAUTIFUL: 2, STUNNING: 4}
# As the creator writes them (MeritsAndFlawsEssentials.ts).
_ENTRY = {
    BEAUTIFUL: {'summary': '+1 die in Social rolls', 'excludes': ['Stunning', 'Ugly', 'Repulsive']},
    STUNNING: {'summary': '+2 dice in Social rolls', 'excludes': ['Beautiful', 'Ugly', 'Repulsive']},
}


def look(name: Any) -> str:
    """``Beautiful`` or ``Stunning`` if the name is one of them, else ''."""
    return next((n for n in _DOTS if isinstance(name, str) and name.strip().lower() == n.lower()), '')


def _entries(data: dict, name: str) -> list[dict]:
    return [i for field in ('backgrounds', 'merits') for i in (data.get(field) if isinstance(data.get(field), list) else [])
            if isinstance(i, dict) and look(i.get('name')) == name]


def _from_predator_type(data: dict) -> bool:
    """Whether the predator type gives Beautiful (a Siren's), which has no entry of its own."""
    grants, lost = data.get('predator_type_grants'), data.get('lost_grants')
    return any(isinstance(g, dict) and look(g.get('name')) == BEAUTIFUL
               for g in (grants if isinstance(grants, list) else [])) and \
        not (isinstance(lost, list) and 'predator:beautiful' in lost)


def holds_stunning(data: Any) -> bool:
    return isinstance(data, dict) and bool(_entries(data, STUNNING))


def upgraded_entries(data: dict, name: str) -> list[dict]:
    """The Beautiful a purchase of Stunning raises."""
    return _entries(data, BEAUTIFUL) if look(name) == STUNNING and not holds_stunning(data) else []


def became(data: dict, name: str) -> list[dict]:
    """The Stunning a bought Beautiful has since become, for undoing that purchase."""
    return _entries(data, STUNNING) if look(name) == BEAUTIFUL and not _entries(data, BEAUTIFUL) else []


def left_of(data: dict, name: str, current_dots: int) -> list[dict]:
    """The Beautiful left where a Stunning raised from it is no longer there, because the
    purchase of Beautiful was reversed first: those are the dots the raise bought."""
    return upgraded_entries(data, name) if current_dots == _DOTS[BEAUTIFUL] else []


def entry_fields(name: str) -> dict:
    """The name, summary and exclusions of an entry, {} for any other advantage."""
    name = look(name)
    return {'name': name, **_ENTRY[name], 'excludes': list(_ENTRY[name]['excludes'])} if name else {}


def level_down(data: dict, item: dict, level: int) -> int:
    """Make a Stunning that loses dots Beautiful again; returns the level its entry should have,
    0 where the sheet has a Beautiful already: a Siren's, or one an older approval left there."""
    if look(item.get('name')) == STUNNING and 0 < level < _DOTS[STUNNING]:
        if _from_predator_type(data) or _entries(data, BEAUTIFUL):
            return 0
        item.update(entry_fields(BEAUTIFUL))
    return level


def request_problem(data: Any, trait_name: str, current_dots: int, new_dots: int) -> str:
    """Why a request for Beautiful or Stunning cannot stand as it is, or ''."""
    name = look(trait_name)
    if not name:
        return ''
    dots = _DOTS[name]
    if new_dots != dots:
        more = ' For more, ask for Stunning, which is 4' if name == BEAUTIFUL and new_dots > dots else ''
        return f'{name} is {dots} dots, and this request says {new_dots}.{more}'.rstrip('.')
    if not isinstance(data, dict):
        return ''       # no sheet to compare with
    if holds_stunning(data):
        return 'the sheet already has Stunning' + (', which takes the place of Beautiful' if name == BEAUTIFUL else '')
    from .background_owners import known_loresheets
    from .cc_background_stories import loresheet_grants
    try:
        given = any(g.get('kind') == 'merit' and look(g.get('name')) == STUNNING
                    for g in loresheet_grants(known_loresheets(data)))
    except (TypeError, ValueError, AttributeError, KeyError):
        given = False
    if given:
        return 'a loresheet on the sheet already gives Stunning'
    beautiful = bool(_entries(data, BEAUTIFUL)) or _from_predator_type(data)
    if name == BEAUTIFUL:
        return ('the sheet already has Beautiful' if beautiful else
                f'the sheet has no Beautiful yet, so Current Dots is 0, not {current_dots}' if current_dots else '')
    held = _DOTS[BEAUTIFUL] if beautiful else 0
    if current_dots != held:
        return (f'the sheet has Beautiful, whose 2 dots count toward Stunning, so Current Dots is 2, not {current_dots}'
                if held else f'the sheet has no Beautiful to raise, so Current Dots is 0, not {current_dots}')
    return ''
