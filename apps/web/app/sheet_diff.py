"""What changed between two versions of a character sheet, in lines a person can read.

Used for the audit entry of every sheet write that replaces the whole JSON (the staff
editor, an approved import), so the changelog says what was changed and not only that
something was. Pure functions: nothing here reads or writes the database.

Every changed value yields a line. Two lists count as equal when they hold the same
items in another order, and a missing value as equal to an empty one; a save that only
differs in those ways is reported as such by ``describe_sheet_change``, never as nothing.
"""

from __future__ import annotations

import json
import re

from .cc_normalize import scrub_unencodable_text

# What names an entry of a sheet list (a merit, a power, a loresheet dot).
_NAME_KEYS = ('name', 'loresheet_id', 'id')
# A value longer than this is shown shortened, with an ellipsis; every change still has a line.
_VALUE_MAX = 500
_LINE_MAX = 3000


def _canon(value) -> str:
    """Compare as JSON, so 1, true and "1" are three different values."""
    return json.dumps(value, sort_keys=True)


def _is_blank(value) -> bool:
    return value is None or value == '' or value == [] or value == {}


def _clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit - 1] + '…'


def _label(key) -> str:
    """'bloodPotency' -> 'Blood potency', 'animal_ken' -> 'Animal ken'."""
    words = ' '.join(re.sub(r'(?<=[a-z0-9])(?=[A-Z])', ' ', str(key)).replace('_', ' ').split())
    return _clip(words[:1].upper() + words[1:].lower(), 60) if words else '(blank)'


def _show(value) -> str:
    """As JSON: spaces and line breaks stay tell-apart, and the text is always one line."""
    return _clip(json.dumps(value, ensure_ascii=False), _VALUE_MAX)


def _show_pair(old, new) -> tuple[str, str]:
    """Both values, for long text starting just before the first difference, so two
    long texts that differ only near the end do not print the same."""
    if isinstance(old, str) and isinstance(new, str) and max(len(old), len(new)) > _VALUE_MAX - 2:
        same = next((i for i, (a, b) in enumerate(zip(old, new)) if a != b), min(len(old), len(new)))
        start = max(0, same - 30)
        if start:
            old, new = '…' + old[start:], '…' + new[start:]
    return _show(old), _show(new)


def _name_key(item) -> str | None:
    """Which key names this list entry, or None."""
    if not isinstance(item, dict):
        return None
    return next((k for k in _NAME_KEYS if isinstance(item.get(k), str) and item[k].strip()), None)


def _item_name(item) -> str | None:
    key = _name_key(item)
    return ' '.join(item[key].split()) if key else None


def _show_item(item) -> str:
    """A list entry as 'Haven (level 2)'."""
    named_by = _name_key(item)
    if named_by is None:
        return _show(item)
    rest = [f'{_label(k).lower()} {_show(v)}' for k, v in item.items() if k != named_by and not _is_blank(v)]
    return _clip(_item_name(item), 80) + (f' ({", ".join(rest)})' if rest else '')


def _diff_lists(old: list, new: list, path: tuple) -> list[str]:
    """Entries matched by name, whatever order they are in."""
    gone, added = list(old), []
    canon_gone = [_canon(i) for i in gone]
    for item in new:
        key = _canon(item)
        if key in canon_gone:
            at = canon_gone.index(key)
            del gone[at], canon_gone[at]
        else:
            added.append(item)

    lines = []
    for item in list(gone):
        name = _item_name(item)
        match = next((i for i, a in enumerate(added)
                      if name is not None and (_item_name(a) or '').lower() == name.lower()), None)
        if match is not None:
            lines += _diff(item, added.pop(match), path + (_clip(name, 80),))
            gone.remove(item)
    where = ' › '.join(path)
    lines += [f'{where}: removed {_show_item(i)}' for i in gone if not _is_blank(i)]
    lines += [f'{where}: added {_show_item(i)}' for i in added if not _is_blank(i)]
    return lines


def _diff(old, new, path: tuple) -> list[str]:
    if _canon(old) == _canon(new) or (_is_blank(old) and _is_blank(new)):
        return []
    if isinstance(old, dict) and (isinstance(new, dict) or _is_blank(new)) or (
            isinstance(new, dict) and _is_blank(old)):
        old, new = old or {}, new or {}
        lines = []
        for key in [*old, *(k for k in new if k not in old)]:
            lines += _diff(old.get(key), new.get(key), path + (_label(key),))
        return lines
    if isinstance(old, list) and (isinstance(new, list) or _is_blank(new)) or (
            isinstance(new, list) and _is_blank(old)):
        return _diff_lists(old or [], new or [], path)
    where = ' › '.join(path) or 'Whole sheet'
    if _is_blank(old):
        return [f'{where}: added {_show(new)}']
    if _is_blank(new):
        return [f'{where}: removed (was {_show(old)})']
    before, after = _show_pair(old, new)
    return [f'{where}: {before} → {after}']


def sheet_changes(old, new) -> list[str]:
    """One line per changed value between two parsed sheets."""
    return [_clip(line, _LINE_MAX)
            for line in _diff(scrub_unencodable_text(old), scrub_unencodable_text(new), ())]


def describe_sheet_change(old_json: str | None, new_json: str | None) -> list[str]:
    """``sheet_changes`` for two stored sheets; never empty.

    ``None`` or empty text is "no sheet". A stored sheet that is not JSON cannot be
    compared, and the line says so."""
    try:
        old = json.loads(old_json) if old_json else None
    except (TypeError, ValueError):
        return ['The sheet that was replaced could not be read, so the changes cannot be listed.']
    new = json.loads(new_json) if new_json else None
    lines = sheet_changes(old, new)
    if lines:
        return lines
    if _canon(old) == _canon(new):
        return ['Saved with nothing changed.']
    return ['No values changed; only the order or layout of the sheet differs.']
