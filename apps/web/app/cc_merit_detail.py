"""The ``detail`` a merit or flaw carries on a creator sheet (#475).

Today that is the Discipline an Ingrained Discipline flaw applies to. The draft
JSON is client-authored, so a detail is only shown when it is one of the known
Discipline names (packages/rules/discipline_names.json, which a character-app
test keeps equal to the creator's list); anything else is dropped rather than
escaped into the sheet, the stats markdown or the staff review.
"""
from __future__ import annotations

from typing import Any

from .shared_contract import load_json

_DISCIPLINE_NAMES: frozenset[str] = frozenset(load_json('packages/rules/discipline_names.json')['names'])


def clean_detail(item: Any) -> str:
    """The saved detail of a merit/flaw dict if it is a known Discipline, else ''."""
    if not isinstance(item, dict):
        return ''
    detail = item.get('detail')
    return detail if isinstance(detail, str) and detail in _DISCIPLINE_NAMES else ''


def with_detail(item: Any) -> str:
    """'Name (Detail)' for display, or just the name; the name is returned as saved."""
    name = item.get('name', '?') if isinstance(item, dict) else '?'
    detail = clean_detail(item)
    return f'{name} ({detail})' if detail else str(name)
