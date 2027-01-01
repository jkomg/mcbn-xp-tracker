"""Staff restrictions on merits and flaws at character creation (#485).

Three kinds, set per merit or flaw by name:

``ban``   not selectable at creation; a player's submission holding it is refused.
``cap``   at most N dots chosen at creation; a submission over it is refused.
``flag``  allowed, but shown to staff, who tick that they checked it before approving
          (restriction_check.py).

plus ``allow``, which exists only to lift a default (see below).

**Storage, with no migration.** Rows live in ``cc_restrictions`` (the table the
loresheet bans use), ``component_id`` being the merit or flaw's name exactly as the
creator's catalogue spells it. The kind is the row's ``component_type``:

    merit_ban   merit_flag   merit_allow   merit_cap:<n>

The cap is part of the type (``merit_cap:2``) rather than of ``component_id``
because ``component_id`` then stays the item's name for every kind, so a lookup by
name never has to split a string and the unique (type, id) constraint still means
one rule of a kind per item. The number is read back with a strict pattern: a row
whose type does not match (``merit_cap:``, ``merit_cap:0``, ``merit_cap:abc``) is
ignored, not guessed at, and the staff page lists it as unreadable so it can be
removed. The staff form only ever writes a cap from 1 to the item's own maximum.

**Defaults.** packages/rules/merit_restrictions.json holds the restrictions that
apply when staff have set nothing: Object of Power capped at 2, every Cult item
flagged. They are code, not rows, so nothing is written to any database to turn
them on and a new deploy can add one. Any row for an item replaces that item's
default entirely, and ``merit_allow`` lifts it. If an item somehow has several
rows, the strictest wins (ban, then the lowest cap, then flag, then allow).

**What a ban and a cap bound.** What the player *chooses*: the sheet's
backgrounds, merits and flaws (Freebies and Starting XP purchases both end up
there), the predator type's picks, and Starting XP purchases themselves. What a
predator type or a loresheet dot grants outright is the rules' doing, not a
choice, so it is exempt; a flag still shows for it. Loresheet grants are worked out
by the server from the dots held (cc_background_stories.loresheet_grants), never
read from the draft's own ``loresheet_grants``. Nothing is exempted by a grants
list in any case: ban and cap look only at what the player chose, so a forged
list cannot lift either. (The predator type's grants are still the creator's own
list, as everywhere else; they only decide whether a flag shows.) A player's
submit is held to all of it, staff or not; staff *saves* (the staff draft editor)
and staff approval are exempt.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any

from .shared_contract import load_json

logger = logging.getLogger(__name__)

KIND_BAN = 'ban'
KIND_CAP = 'cap'
KIND_FLAG = 'flag'
KIND_ALLOW = 'allow'
KINDS = (KIND_BAN, KIND_CAP, KIND_FLAG, KIND_ALLOW)

TYPE_BAN = 'merit_ban'
TYPE_FLAG = 'merit_flag'
TYPE_ALLOW = 'merit_allow'
CAP_PREFIX = 'merit_cap:'
# Every type this feature owns; loresheet bans use 'loresheet'.
TYPE_LIKE = 'merit\\_%'

_CAP_TYPE = re.compile(r'^merit_cap:([1-9][0-9]?)$')
# What a ban says when staff gave no reason.
DEFAULT_BAN_REASON = 'Staff do not allow this at character creation.'

# Stricter first, for an item with more than one row.
_STRICTNESS = {KIND_BAN: 0, KIND_CAP: 1, KIND_FLAG: 2, KIND_ALLOW: 3}


def key(name: Any) -> str:
    """How names are compared: trimmed, whitespace collapsed, case-insensitive.

    A sheet is client-authored, so "Object of Power " must not slip past a rule
    for "Object of Power".
    """
    return ' '.join(name.split()).casefold() if isinstance(name, str) else ''


def component_type(kind: str, cap: int | None = None) -> str:
    """The ``component_type`` that stores a kind (and cap)."""
    if kind == KIND_BAN:
        return TYPE_BAN
    if kind == KIND_FLAG:
        return TYPE_FLAG
    if kind == KIND_ALLOW:
        return TYPE_ALLOW
    if kind == KIND_CAP:
        if not isinstance(cap, int) or isinstance(cap, bool) or not 1 <= cap <= 99:
            raise ValueError(f'a cap must be an integer from 1 to 99, not {cap!r}')
        return f'{CAP_PREFIX}{cap}'
    raise ValueError(f'unknown restriction kind {kind!r}')


def parse_component_type(value: Any) -> tuple[str, int | None] | None:
    """``(kind, cap)`` for a type this feature writes, or None if it is not one
    (or is a malformed cap)."""
    if value == TYPE_BAN:
        return KIND_BAN, None
    if value == TYPE_FLAG:
        return KIND_FLAG, None
    if value == TYPE_ALLOW:
        return KIND_ALLOW, None
    match = _CAP_TYPE.match(value) if isinstance(value, str) else None
    return (KIND_CAP, int(match.group(1))) if match else None


# ── Defaults ─────────────────────────────────────────────────────────────────

def _load_defaults() -> dict[str, dict]:
    rules: dict[str, dict] = {}
    for group in load_json('packages/rules/merit_restrictions.json')['defaults']:
        for name in group['names']:
            rules[key(name)] = {'name': name, 'kind': group['kind'], 'cap': group.get('cap'),
                                'reason': group.get('reason', ''), 'source': 'default'}
    return rules


DEFAULTS: dict[str, dict] = _load_defaults()


# ── Rules in force ───────────────────────────────────────────────────────────

def staff_rows() -> list:
    """Every cc_restrictions row this feature owns, valid or not."""
    from app.db import CcRestriction
    return CcRestriction.query.filter(
        CcRestriction.component_type.like(TYPE_LIKE, escape='\\')
    ).order_by(CcRestriction.component_id, CcRestriction.id).all()


def parse_rows(rows) -> tuple[dict[str, dict], list]:
    """``(rules by name key, unreadable rows)`` from staff rows; an 'allow' rule is kept
    (it shadows a default) and is dropped later from what is enforced."""
    rules: dict[str, dict] = {}
    unreadable = []
    for row in rows:
        parsed = parse_component_type(row.component_type)
        if parsed is None or not key(row.component_id):
            unreadable.append(row)
            continue
        kind, cap = parsed
        rule = {'name': row.component_id, 'kind': kind, 'cap': cap, 'reason': row.reason or '',
                'source': 'staff', 'row': row}
        held = rules.get(key(row.component_id))
        if held is None or _stricter(rule, held):
            rules[key(row.component_id)] = rule
    return rules, unreadable


def _stricter(a: dict, b: dict) -> bool:
    if _STRICTNESS[a['kind']] != _STRICTNESS[b['kind']]:
        return _STRICTNESS[a['kind']] < _STRICTNESS[b['kind']]
    return a['kind'] == KIND_CAP and a['cap'] < b['cap']


def effective_rules(rows=None) -> dict[str, dict]:
    """The restrictions in force, by name key: staff rows over the defaults, with
    lifted ('allow') items left out."""
    staff, _unreadable = parse_rows(staff_rows() if rows is None else rows)
    merged = {**DEFAULTS, **staff}
    return {k: r for k, r in merged.items() if r['kind'] != KIND_ALLOW}


def public_payload(rules: dict[str, dict] | None = None) -> dict[str, dict]:
    """What the creator is sent: ``{name: {kind, cap?, reason}}`` of the rules in force."""
    out = {}
    for rule in (effective_rules() if rules is None else rules).values():
        entry: dict[str, Any] = {'kind': rule['kind'], 'reason': rule['reason']}
        if rule['kind'] == KIND_CAP:
            entry['cap'] = rule['cap']
        out[rule['name']] = entry
    return out


# ── What a sheet holds ───────────────────────────────────────────────────────

_WHOLE = re.compile(r'[0-9]{1,6}')


def _level(value: Any) -> int | None:
    """A rating as a whole number, or None if it is not one."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str) and _WHOLE.match(value.strip()):
        try:
            return int(value.strip())
        except ValueError:  # pragma: no cover - the pattern admits only ASCII digits
            return None
    return None


def _chosen(char_data: Any) -> list[tuple[str, int | None]]:
    """``(name, rating)`` of everything the player chose: the sheet's lists, the
    predator type's picks and Starting XP purchases of a merit or background."""
    if not isinstance(char_data, dict):
        return []
    lists: list[Any] = [char_data.get(k) for k in ('backgrounds', 'merits', 'flaws')]
    predator = char_data.get('predatorType')
    if isinstance(predator, dict):
        lists.append(predator.get('pickedMeritsAndFlaws'))
    out = [(item['name'], _level(item.get('level'))) for lst in lists if isinstance(lst, list)
           for item in lst if isinstance(item, dict) and isinstance(item.get('name'), str)]
    purchases = char_data.get('cc_xp_purchases')
    for p in purchases if isinstance(purchases, list) else []:
        if isinstance(p, dict) and p.get('kind') in ('merit', 'background') and isinstance(p.get('name'), str):
            dots, held = _level(p.get('dots')), _level(p.get('from') or 0)
            out.append((p['name'], dots + held if dots is not None and held is not None else None))
    return out


def _granted(char_data: Any) -> list[tuple[str, int | None]]:
    """``(name, rating)`` of what a predator type or loresheet dot grants outright."""
    if not isinstance(char_data, dict):
        return []
    out = []
    grants = char_data.get('predator_type_grants')
    for g in grants if isinstance(grants, list) else []:
        if isinstance(g, dict) and isinstance(g.get('name'), str):
            out.append((g['name'], _level(g.get('level'))))
    # Worked out here from the dots held, never read from the draft: the browser
    # writes its own ``loresheet_grants`` and a forged one must change nothing.
    from .cc_background_stories import loresheet_grants
    for g in loresheet_grants(char_data):
        if g.get('kind') in ('background', 'merit', 'flaw') and isinstance(g.get('name'), str):
            out.append((g['name'], _level(g.get('level'))))
    return out


def _dots(n: int) -> str:
    return f'{n} dot{"" if n == 1 else "s"}'


def _reason(rule: dict) -> str:
    return f' ({rule["reason"]})' if rule['reason'] else ''


def restriction_problems(char_data: Any, rules: dict[str, dict] | None = None) -> tuple[list[str], list[str]]:
    """``(bans, over_caps)``: one line per chosen item that breaks a rule in force.

    Granted items are not looked at (see the module docstring).
    """
    rules = effective_rules() if rules is None else rules
    bans: list[str] = []
    over: list[str] = []
    for name, level in _chosen(char_data):
        rule = rules.get(key(name))
        if rule is None:
            continue
        if rule['kind'] == KIND_BAN:
            line = f'{name} is not allowed at character creation. {rule["reason"] or DEFAULT_BAN_REASON}'
            if line not in bans:
                bans.append(line)
        elif rule['kind'] == KIND_CAP:
            if level is None:
                line = f'{name} has a rating that cannot be read; it is limited to {_dots(rule["cap"])}{_reason(rule)}'
            elif level > rule['cap']:
                line = (f'{name} is limited to {_dots(rule["cap"])} at character creation, '
                        f'and you have {level}{_reason(rule)}')
            else:
                continue
            if line not in over:
                over.append(line)
    return bans, over


def holds_restriction_problems(char_data: Any) -> bool:
    """Whether a sheet breaks a rule in force; a save that does is bound to the
    status it was checked against (character_creator.cc_update_draft)."""
    bans, over = restriction_problems(char_data)
    return bool(bans or over)


def restriction_submit_problem(char_data: Any) -> tuple[str, str, list[str]] | None:
    """The reason a player's submission is refused over banned or over-cap items, or None.

    ``(code, message, problems)``; the code is ``merit_banned`` if anything is banned,
    else ``merit_over_cap``. Binds anyone submitting (a staff member submitting their own
    character included, as with the other submit checks) and a player's later saves to
    a draft in review; staff *saves* are not held to it.
    """
    bans, over = restriction_problems(char_data)
    if not bans and not over:
        return None
    problems = [*bans, *over]
    return ('merit_banned' if bans else 'merit_over_cap',
            'Some merits and flaws are not allowed at character creation: '
            f'{" ".join(problems)} Change them on the Freebies, Starting XP or Predator Type '
            'step, then submit again.',
            problems)


def review_notes(char_data: Any) -> dict[str, list]:
    """For the staff review page: ``flags`` (flagged items on the sheet, granted ones
    included) and ``violations`` (what a player's submit would be refused for, on
    drafts that predate the rule or were edited by staff)."""
    rules = effective_rules()
    flags: list[dict] = []
    seen: set[tuple[str, bool]] = set()
    for granted, entries in ((False, _chosen(char_data)), (True, _granted(char_data))):
        for name, level in entries:
            rule = rules.get(key(name))
            if rule is None or rule['kind'] != KIND_FLAG or (key(name), granted) in seen:
                continue
            seen.add((key(name), granted))
            flags.append({'name': name, 'level': level, 'reason': rule['reason'], 'granted': granted})
    bans, over = restriction_problems(char_data, rules)
    return {'flags': flags, 'violations': [*bans, *over]}


# ── The merit and flaw catalogue the staff form validates against ─────────────

def read_merit_catalog(path: str) -> tuple[list[dict], str | None]:
    """``(entries, problem)`` from merit-flaw-catalog.json (written by the creator's
    build); entries are ``{name, kind, category, max}``. ``problem`` says why it is
    empty when it is."""
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
    except FileNotFoundError:
        return [], 'The merit and flaw catalogue is missing from this build.'
    except (OSError, ValueError) as exc:
        logger.warning('merit-flaw-catalog.json unreadable: %s', exc)
        return [], 'The merit and flaw catalogue could not be read.'
    if not isinstance(data, list):
        return [], 'The merit and flaw catalogue could not be read.'
    entries = [e for e in data if isinstance(e, dict) and isinstance(e.get('name'), str)
               and isinstance(e.get('max'), int) and not isinstance(e.get('max'), bool) and e['max'] >= 1]
    return entries, (None if entries else 'The merit and flaw catalogue is empty.')


def validate_rule_form(name: Any, kind: Any, cap_raw: Any, catalog: list[dict]) -> tuple[dict | None, str | None]:
    """``(clean, None)`` or ``(None, error)`` for the staff form.

    The name must be in the catalogue (spelled as there); a cap must be a whole
    number from 1 to that item's maximum. Nothing is stored for a name the creator
    does not offer, so a typo cannot silently restrict nothing.
    """
    by_key = {key(e['name']): e for e in catalog}
    entry = by_key.get(key(name))
    if entry is None:
        return None, f'"{(name or "").strip()[:60]}" is not a merit or flaw in the creator.'
    if kind not in KINDS:
        return None, 'Choose ban, cap, flag or allow.'
    cap = None
    if kind == KIND_CAP:
        raw = (cap_raw or '').strip() if isinstance(cap_raw, str) else ''
        if not re.fullmatch(r'[0-9]{1,2}', raw) or not 1 <= int(raw) <= entry['max']:
            return None, f'A cap for {entry["name"]} must be a whole number from 1 to {entry["max"]}.'
        cap = int(raw)
    return {'name': entry['name'], 'kind': kind, 'cap': cap}, None
