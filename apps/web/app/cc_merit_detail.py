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
# Storyteller may waive; only one may be taken. A player's submit enforces all
# but the consent (ingrained_submit_problem); consent and the waiver belong to
# staff, who can set any Discipline by editing the approved sheet.

INGRAINED_DISCIPLINE = 'Ingrained Discipline'
INGRAINED_MIN_DOTS = 3

_CLAN_DISCIPLINES: dict[str, set[str]] = {
    clan.lower(): set(names)
    for clan, names in load_json('packages/rules/clan_disciplines.json')['clans'].items()
}


def _ingrained_flaws(char_data: Any) -> list[dict]:
    flaws = char_data.get('flaws') if isinstance(char_data, dict) else None
    return [f for f in flaws or [] if isinstance(f, dict) and f.get('name') == INGRAINED_DISCIPLINE]


def _held_dots(char_data: dict, discipline_key: str) -> int:
    """Powers held in a Discipline: its rating, as the creator counts it (ccPurchases.disciplineRating)."""
    held = char_data.get('disciplines')
    return sum(1 for p in held if isinstance(p, dict) and p.get('discipline') == discipline_key) \
        if isinstance(held, list) else 0


def _is_clan_discipline(char_data: dict, discipline_key: str) -> bool:
    """A clan Discipline for the sheet's clan.

    Caitiff "experience no such limitation": their entry in clan_disciplines.json
    already lists every Discipline open to them (not Thin-Blood Alchemy), so the
    same lookup covers them and matches the creator's picker.
    """
    clan = str(char_data.get('clan') or '').lower()
    return discipline_key in _CLAN_DISCIPLINES.get(clan, set())


def ingrained_submit_problem(char_data: Any) -> tuple[str, str] | None:
    """The first reason a player's submission is refused over Ingrained Discipline, or None.

    Returns ``(code, message)``. Checked on the player's submit only: staff
    editing a sheet, and the review warnings below, are not bound by it (the
    Storyteller may waive the clan limit).
    """
    flaws = _ingrained_flaws(char_data)
    if not flaws:
        return None
    if any(not clean_detail(f) for f in flaws):
        return ('missing_ingrained_discipline',
                'Ingrained Discipline needs a Discipline chosen. Pick one on the '
                'Freebies step, then submit again.')
    if len(flaws) > 1:
        return ('multiple_ingrained_disciplines',
                'You can only take one Ingrained Discipline flaw. Remove the extra '
                'one on the Freebies step, then submit again.')
    detail = clean_detail(flaws[0])
    key = detail.lower()
    dots = _held_dots(char_data, key)
    if dots < INGRAINED_MIN_DOTS:
        return ('ingrained_discipline_too_low',
                f'Ingrained Discipline names {detail}, but you have {dots} dot'
                f'{"" if dots == 1 else "s"} in it and need {INGRAINED_MIN_DOTS} or more. '
                'Choose another Discipline or remove the flaw on the Freebies step, '
                'then submit again.')
    if not _is_clan_discipline(char_data, key):
        return ('ingrained_discipline_not_clan',
                f'Ingrained Discipline names {detail}, which is not a clan Discipline '
                'for your clan. Choose a clan Discipline or remove the flaw on the '
                'Freebies step, then submit again. A Storyteller can waive this after '
                'approval.')
    return None


def ingrained_review_flags(char_data: Any) -> list[str]:
    """Warnings for staff: the Discipline has under 3 dots, is not a clan Discipline, or there are several.

    Still shown for drafts submitted before the submit check, or edited since.

    Read-only; neither blocks approval, since the Storyteller may waive the clan limit.
    """
    flaws = _ingrained_flaws(char_data)
    flags: list[str] = []
    if len(flaws) > 1:
        flags.append('More than one Ingrained Discipline flaw; only one is allowed.')
    for flaw in flaws:
        detail = clean_detail(flaw)
        if not detail:
            continue
        key = detail.lower()
        dots = _held_dots(char_data, key)
        if dots < INGRAINED_MIN_DOTS:
            flags.append(f'Ingrained Discipline names {detail}, which has {dots} dot'
                         f'{"" if dots == 1 else "s"} (needs {INGRAINED_MIN_DOTS}+).')
        if not _is_clan_discipline(char_data, key):
            flags.append(f'Ingrained Discipline names {detail}, which is not a clan Discipline '
                         f'for {char_data.get("clan") or "a character with no clan"}. '
                         'Approve only if you waive the limit.')
    return flags
