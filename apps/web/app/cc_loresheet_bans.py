"""Staff loresheet bans, enforced on the server (#540).

A ban is a ``cc_restrictions`` row of type ``loresheet`` whose ``component_id`` is
the loresheet's catalogue id (managed at /cc-admin/loresheets). It bans the whole
loresheet, not one dot. Until #540 only the creator acted on it, by hiding the
loresheet; a hand-edited draft could still submit a banned dot.

Since #568 a loresheet (or dot) the catalogue itself bans (``status: "banned"``) counts
the same: the creator already refuses to pick it, so a submission holding one was edited.
Sheet imports in ``sheet_review`` are only warned about (cc_admin.sheet_import_review).

This module is the server's check, modelled on cc_merit_restrictions (#485):

* a player's submit is refused, and so is a player's save to a draft in review
  (submitted or revision requested), while the sheet holds a banned loresheet's dot
  (``loresheet_banned``, 422), whoever is submitting, staff included;
* staff *saves* (the staff draft editor) and staff approval are not held to it, and
  the staff review page lists what a player's submit would be refused for, as a
  warning that never blocks;
* a ban set after a dot was picked therefore holds that draft's next player save and
  its submit until the dot is taken off, exactly as a merit ban does.

Dots are found as held_dots() finds them (Freebies merits and Starting XP
purchases), plus any pick that names a loresheet id directly, so a ban still bites
when the catalogue is unreadable or no longer lists the dot.
"""
from __future__ import annotations

from typing import Any

COMPONENT_TYPE = 'loresheet'
DEFAULT_REASON = 'Staff do not allow this loresheet at character creation.'


def _key(value: Any) -> str:
    """How ids are compared: trimmed and case-insensitive; a sheet is client-authored."""
    return value.strip().casefold() if isinstance(value, str) else ''


def banned_rows() -> dict[str, Any]:
    """The ban rows in force, by id key."""
    from app.db import CcRestriction
    return {_key(r.component_id): r
            for r in CcRestriction.query.filter_by(component_type=COMPONENT_TYPE).all()
            if _key(r.component_id)}


def _predator_grants(char_data: Any) -> list[dict]:
    """The sheet's ``predator_type_grants`` entries that are objects.

    The browser writes this list and the server stores it as sent (nothing recomputes
    it), so for a ban it counts as held: a forged entry must not carry a banned
    loresheet's dot past the check. ``loresheet_grants`` is not scanned: the server
    ignores the stored copy and works the grants out from the dots held.
    """
    grants = char_data.get('predator_type_grants') if isinstance(char_data, dict) else None
    return [g for g in grants if isinstance(g, dict)] if isinstance(grants, list) else []


def _mentioned(char_data: Any) -> list[str]:
    """Loresheet ids a sheet names directly: Starting XP purchases, Freebies merits and
    predator-type grants."""
    if not isinstance(char_data, dict):
        return []
    purchases = char_data.get('loresheet_purchases')
    merits = char_data.get('merits')
    out = []
    for item in [*(purchases if isinstance(purchases, list) else []),
                 *(merits if isinstance(merits, list) else []),
                 *_predator_grants(char_data)]:
        if isinstance(item, dict) and isinstance(item.get('loresheet_id'), str):
            out.append(item['loresheet_id'])
    return out


def _name_owners(entries: list[dict]) -> dict[str, dict[str, dict]]:
    """``{merit name: {id key: entry}}`` for every loresheet a dot name belongs to:
    ``"<Loresheet>: <Dot>"`` (former names included) and the catalogue's bare
    ``legacyMeritNames``. A name two loresheets share maps to both."""
    from app.cc_loresheet_effects import dot_merit_names

    owners: dict[str, dict[str, dict]] = {}
    for entry in entries:
        names = [n for d in entry.get('dots') or [] if isinstance(d, dict)
                 for n in dot_merit_names(entry, d)]
        legacy = entry.get('legacyMeritNames')
        names += list(legacy) if isinstance(legacy, dict) else []
        for n in names:
            if isinstance(n, str):
                owners.setdefault(n, {})[_key(entry['id'])] = entry
    return owners


def held_loresheets(char_data: Any) -> dict[str, str]:
    """``{id key: display name}`` of each loresheet the sheet holds a dot of.

    Found by id (Starting XP purchases and Freebies merits that name their sheet), by
    the catalogue's held_dots() (merits named ``"<Loresheet>: <Dot>"``, former names
    included) and by the catalogue's ``legacyMeritNames`` (older drafts' bare dot
    names such as "Peacock"), resolved as cc_loresheets.loresheet_clan_check does.
    """
    from app.cc_background_stories import _read_catalog
    from app.cc_loresheet_effects import held_dots

    entries, _problem = _read_catalog()
    names = {_key(e['id']): e.get('name') or e['id'] for e in entries}
    held = {_key(i): (names.get(_key(i)) or i.strip()) for i in _mentioned(char_data) if _key(i)}
    if isinstance(char_data, dict) and entries:
        for entry, _dot in held_dots(char_data, entries):
            held.setdefault(_key(entry['id']), entry.get('name') or entry['id'])
        merits = char_data.get('merits')
        owners = _name_owners(entries)
        # A merit or predator-type grant is held under its id's loresheet (above). When
        # its name is also one of that loresheet's own dot names (qualified, former or
        # legacy) the id is trusted and nothing else is added, so a dot name two sheets
        # share does not catch the unbanned one. Otherwise (a blank, non-string, unknown
        # or conflicting id) the name stands on its own: held under every loresheet it
        # resolves to, and an id must not veto it.
        for item in [*(merits if isinstance(merits, list) else []), *_predator_grants(char_data)]:
            name = item.get('name') if isinstance(item, dict) else None
            if not isinstance(name, str):
                continue
            matches = owners.get(name, {})
            if _key(item.get('loresheet_id')) in matches:
                continue
            for key, entry in matches.items():
                held.setdefault(key, entry.get('name') or entry['id'])
    return held


CATALOGUE_REASON = 'banned on this server'


def _catalogue_bans(char_data: Any, held: dict[str, str]) -> dict[str, str]:
    """``{id key: display name}`` of held loresheets the catalogue itself bans (#568).

    A loresheet's ``status: "banned"`` (the server's banned-content list, owner
    ruling 2026-12-20) bans every dot of it; a dot's own ``status: "banned"`` bans
    that dot. The creator already refuses both, so a submission that holds one has
    been edited. The dot-level check reads held_dots(), so it covers Starting XP
    purchases and Freebies merits (tagged, qualified or former names), not the
    legacy bare names or predator-type grants a dot-level ban could also hide in.
    """
    from app.cc_background_stories import _read_catalog
    from app.cc_loresheet_effects import held_dots

    entries, _problem = _read_catalog()
    if not entries:
        return {}
    by_key = {_key(e['id']): e for e in entries}
    out = {k: held[k] for k in held if (by_key.get(k) or {}).get('status') == 'banned'}
    if isinstance(char_data, dict):
        for entry, dot in held_dots(char_data, entries):
            if dot.get('status') == 'banned':
                out.setdefault(_key(entry['id']), entry.get('name') or entry['id'])
    return out


def ban_problems(char_data: Any) -> list[str]:
    """One line per banned loresheet the sheet holds a dot of; ``[]`` when none.

    A ban is a staff ``CcRestriction`` row or, since #568, the catalogue's own
    ``status: "banned"``; a loresheet that is both is listed once, with the staff reason.
    """
    held = held_loresheets(char_data)
    if not held:
        return []
    bans = banned_rows()
    catalogue = _catalogue_bans(char_data, held)
    lines = []
    for key, name in held.items():
        row = bans.get(key)
        if row is not None:
            lines.append(f'{name} is banned and not allowed at character creation. '
                         f'{(row.reason or "").strip() or DEFAULT_REASON}')
        elif key in catalogue:
            lines.append(f'{name} is {CATALOGUE_REASON} and not allowed at character creation.')
    return lines


def holds_banned_loresheet(char_data: Any) -> bool:
    """Whether a sheet holds a banned loresheet; a save that does is bound to the status
    it was checked against (character_creator.cc_update_draft)."""
    return bool(ban_problems(char_data))


def loresheet_ban_submit_problem(char_data: Any) -> tuple[str, str, list[str]] | None:
    """The reason a player's submission is refused over banned loresheets, or None.

    ``(code, message, problems)`` with the code ``loresheet_banned``; the same shape as
    cc_merit_restrictions.restriction_submit_problem so one 422 response serves both.
    """
    problems = ban_problems(char_data)
    if not problems:
        return None
    return ('loresheet_banned',
            'Some loresheets are not allowed at character creation: '
            f'{" ".join(problems)} Take their dots off on the Freebies or Starting XP '
            'step, then submit again.',
            problems)
