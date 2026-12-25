"""Background flaws on a creator sheet, and the background each modifies (#264).

The creator stamps ``background`` on a flaw when the draft is saved (see
apps/character-app/src/data/backgroundFlawLinks.ts), e.g. Creepy -> Haven. The
draft JSON is client-authored, so the link is only used while it is a string
that, once cleaned, names a background the sheet still holds. Anything else is
treated as unlinked: legacy sheets, Realm of Darkness imports (which carry no
links) and flaws taken without the background all fall back to the staff
member's flaw notes at donation approval.

A donation does not move a flaw: the character keeps it, and the coterie's
flaw entry only records it.
"""
from __future__ import annotations

from typing import Any

from .cc_background_stories import loresheet_grants, roster_backgrounds
from .cc_merit_detail import clean_text_detail, with_detail
from .db_service import _background_key


# The backgrounds the creator links flaws to (backgroundFlawLinks.ts keeps this
# list in step; a test there compares them).
LINK_PARENTS = ('Fame', 'Haven', 'Mask')
_LINK_PARENT_BY_KEY = {_background_key(name): name for name in LINK_PARENTS}


def _held_backgrounds(char_data: dict) -> dict[str, str]:
    """``{background_key: name}`` for every background the sheet holds."""
    try:
        held = roster_backgrounds(char_data)
    except (TypeError, ValueError, AttributeError):
        # An unreadable rating on the sheet: no link can be trusted.
        return {}
    out = {_background_key(name): name for name, _dots in held if _background_key(name)}
    # The creator keeps Mask under ``merits``, which roster_backgrounds() does not
    # read. A parent named in LINK_PARENTS counts wherever the sheet stores it;
    # no other merit does.
    merits = char_data.get('merits')
    for merit in merits if isinstance(merits, list) else []:
        if not _named(merit):
            continue
        parent = _LINK_PARENT_BY_KEY.get(_background_key(merit['name']))
        level = merit.get('level')
        if parent and isinstance(level, int) and not isinstance(level, bool) and level > 0:
            out.setdefault(_background_key(parent), parent)
    # Loresheet dots grant some of these (Bankers of Dunsirn's Mask), as grants
    # staff place by hand, so roster_backgrounds() leaves them out. They are held
    # all the same, scoped or not, as the creator counts them. Status and Domain
    # are by-hand grants too but are not in LINK_PARENTS, so they never count.
    try:
        grants = loresheet_grants(char_data)
    except (TypeError, ValueError, AttributeError):
        grants = []
    for grant in grants:
        parent = _LINK_PARENT_BY_KEY.get(_background_key(grant.get('name', '')))
        level = grant.get('level')
        if (grant.get('kind') == 'background' and parent and isinstance(level, int)
                and not isinstance(level, bool) and level > 0):
            out.setdefault(_background_key(parent), parent)
    return out


def _name_key(name: str) -> str:
    """A flaw name as compared for duplicates: case and runs of whitespace ignored."""
    return ' '.join(name.casefold().split())


def _named(item: Any) -> bool:
    """A dict with a non-empty text name; anything else on a sheet is skipped."""
    return isinstance(item, dict) and isinstance(item.get('name'), str) and bool(item['name'].strip())


def _sheet_flaws(char_data: dict) -> list[dict]:
    """The sheet's flaws, then the flaws picked at the predator type (a Trapdoor's
    Creepy), which the creator keeps under ``predatorType``. A pick the sheet
    also holds under its own name is listed once, the sheet's entry kept, as the
    sheet pages do. The draft is client-authored, so entries without a text name
    are skipped before any name is compared."""
    flaws = char_data.get('flaws')
    out = [f for f in flaws if _named(f)] if isinstance(flaws, list) else []
    seen = {_name_key(f['name']) for f in out}
    predator = char_data.get('predatorType')
    picks = predator.get('pickedMeritsAndFlaws') if isinstance(predator, dict) else None
    for pick in picks if isinstance(picks, list) else []:
        if _named(pick) and pick.get('type') == 'flaw' and _name_key(pick['name']) not in seen:
            out.append(pick)
            seen.add(_name_key(pick['name']))
    return out


def linked_flaws(char_data: Any) -> dict[str, list[dict]]:
    """Flaws linked to a held background, grouped by the background's key.

    Each is ``{'name', 'level', 'label'}``; ``label`` is the name with its
    cleaned detail, as sheets show it.
    """
    if not isinstance(char_data, dict):
        return {}
    held = _held_backgrounds(char_data)
    out: dict[str, list[dict]] = {}
    for flaw in _sheet_flaws(char_data):
        if not isinstance(flaw, dict) or not isinstance(flaw.get('name'), str):
            continue
        key = _background_key(clean_text_detail(flaw.get('background')))
        if key not in held:
            continue
        level = flaw.get('level')
        out.setdefault(key, []).append({
            'name': flaw['name'],
            'level': level if isinstance(level, int) and not isinstance(level, bool) else 0,
            'label': with_detail(flaw),
        })
    return out


def flaw_parent(flaw: Any, char_data: Any) -> str:
    """The held background a flaw is linked to, as the sheet names it, or ''."""
    if not isinstance(flaw, dict) or not isinstance(char_data, dict):
        return ''
    held = _held_backgrounds(char_data)
    return held.get(_background_key(clean_text_detail(flaw.get('background'))), '')


def donation_flaw_notes(backgrounds: list) -> dict[int, str]:
    """``{background row id: flaw note}`` for the rows that have one.

    Loads each character's sheet once.
    """
    from .character_sheet import _load_approved_sheet_data

    sheets: dict[str, Any] = {}
    notes: dict[int, str] = {}
    for bg in backgrounds:
        name = bg.character_name.lower()
        if name not in sheets:
            sheets[name] = linked_flaws(_load_approved_sheet_data(bg.character_name))
        flaws = sheets[name].get(_background_key(bg.background_name), [])
        if flaws:
            notes[bg.id] = ', '.join(f"{f['label']} ({f['level']})" for f in flaws)
    return notes
