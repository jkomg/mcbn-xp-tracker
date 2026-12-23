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


# ── Ingrained Discipline (#475) ──────────────────────────────────────────────
# Book: needs three or more levels in the Discipline and the Storyteller's
# consent; typically limited to clan Disciplines (Caitiff are not), which a
# Storyteller may waive; only one may be taken. Consent and the waiver belong to
# staff at review, so only the missing choice blocks a submission here.

INGRAINED_DISCIPLINE = 'Ingrained Discipline'
INGRAINED_MIN_DOTS = 3

_CLAN_DISCIPLINES: dict[str, set[str]] = {
    clan.lower(): set(names)
    for clan, names in load_json('packages/rules/clan_disciplines.json')['clans'].items()
}


def _ingrained_flaws(char_data: Any) -> list[dict]:
    flaws = char_data.get('flaws') if isinstance(char_data, dict) else None
    return [f for f in flaws or [] if isinstance(f, dict) and f.get('name') == INGRAINED_DISCIPLINE]


def ingrained_missing_detail(char_data: Any) -> bool:
    """True when an Ingrained Discipline flaw names no known Discipline. Submission is refused."""
    return any(not clean_detail(f) for f in _ingrained_flaws(char_data))


def ingrained_review_flags(char_data: Any) -> list[str]:
    """Warnings for staff: the Discipline has under 3 dots, is not a clan Discipline, or there are several.

    Read-only; neither blocks approval, since the Storyteller may waive the clan limit.
    """
    flaws = _ingrained_flaws(char_data)
    flags: list[str] = []
    if len(flaws) > 1:
        flags.append('More than one Ingrained Discipline flaw; only one is allowed.')
    clan = str(char_data.get('clan') or '').lower()
    held = char_data.get('disciplines')
    held = [p for p in held if isinstance(p, dict)] if isinstance(held, list) else []
    for flaw in flaws:
        detail = clean_detail(flaw)
        if not detail:
            continue
        key = detail.lower()
        dots = sum(1 for p in held if p.get('discipline') == key)
        if dots < INGRAINED_MIN_DOTS:
            flags.append(f'Ingrained Discipline names {detail}, which has {dots} dot'
                         f'{"" if dots == 1 else "s"} (needs {INGRAINED_MIN_DOTS}+).')
        if key not in _CLAN_DISCIPLINES.get(clan, set()):
            flags.append(f'Ingrained Discipline names {detail}, which is not a clan Discipline '
                         f'for {char_data.get("clan") or "a character with no clan"}. '
                         'Approve only if you waive the limit.')
    return flags
