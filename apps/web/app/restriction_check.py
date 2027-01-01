"""The storyteller's tick that they checked a flagged item's restrictions before approving.

Flagged are the merits and flaws whose rule is ``flag`` (cc_merit_restrictions: every cult one
unless staff lifted it) and the cult loresheets listed in packages/rules/merit_restrictions.json.
Storyteller ruling: lore can be stolen, so nothing here looks at a character's faction or
refuses an item. Approval only asks for the tick, and the audit entry records it.
"""
from __future__ import annotations

from typing import Any

from .cc_loresheet_bans import held_loresheets
from .cc_merit_restrictions import KIND_FLAG, effective_rules, key, review_notes
from .cc_mystic_of_the_void import MYSTIC_OF_THE_VOID
from .mystic_spend import is_mystic_spend
from .shared_contract import load_json

FIELD = 'restrictions_checked'
_CULT = load_json('packages/rules/merit_restrictions.json')['cult_loresheets']
CULT_LORESHEETS = frozenset(_CULT['ids'])


def _loresheet(name: str) -> dict:
    return {'name': name, 'reason': _CULT['reason'], 'loresheet': True}


def sheet_checks(char_data: Any) -> list[dict]:
    """``{name, reason}`` of each flagged item on a sheet awaiting approval."""
    flags = {key(f['name']): {'name': f['name'], 'reason': f['reason']} for f in review_notes(char_data)['flags']}
    return [*flags.values(), *(_loresheet(name) for ident, name in held_loresheets(char_data).items()
                               if ident in CULT_LORESHEETS)]


def spend_checks(category: str, *trait_names: str, rules: dict | None = None) -> list[dict]:
    """The same for a spend request, under any of the names it may be approved as. ``rules``
    is effective_rules(), for a page that asks about many."""
    if category == 'Loresheet':
        from .character_sheet import _identify_loresheet
        for trait in trait_names:
            entry = next((e for e in _identify_loresheet(trait).entries if e.get('id') in CULT_LORESHEETS), None)
            if entry:
                return [_loresheet(entry.get('name') or trait)]
        return []
    if category != 'Advantage (Merit/Background)':
        return []
    rules = effective_rules() if rules is None else rules
    # "Mystic of the Void 2", as it may have been typed.
    trait_names = tuple(MYSTIC_OF_THE_VOID if is_mystic_spend(category, t) else t for t in trait_names)
    found = {key(t): rules[key(t)] for t in trait_names if rules.get(key(t), {}).get('kind') == KIND_FLAG}
    return [{'name': r['name'], 'reason': r['reason']} for r in found.values()]


def names(checks: list[dict]) -> str:
    return ', '.join(c['name'] for c in checks)


def refusal(checks: list[dict], form: Any) -> str:
    """Why an approval cannot go on without the tick, or ''. Only the box's own value counts."""
    if not checks or form.get(FIELD) == '1':
        return ''
    return f'Tick the box to confirm you checked the restrictions on {names(checks)}, then approve again.'


def note(checks: list[dict]) -> str:
    """The audit wording for the tick."""
    return f'Checked the restrictions on {names(checks)}' if checks else ''
