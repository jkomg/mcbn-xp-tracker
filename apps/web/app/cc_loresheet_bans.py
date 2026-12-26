"""Staff loresheet bans, enforced on the server (#540).

A ban is a ``cc_restrictions`` row of type ``loresheet`` whose ``component_id`` is
the loresheet's catalogue id (managed at /cc-admin/loresheets). It bans the whole
loresheet, not one dot. Until #540 only the creator acted on it, by hiding the
loresheet; a hand-edited draft could still submit a banned dot.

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


def held_loresheets(char_data: Any) -> dict[str, str]:
    """``{id key: display name}`` of each loresheet the sheet holds a dot of.

    Found by id (Starting XP purchases and Freebies merits that name their sheet), by
    the catalogue's held_dots() (merits named ``"<Loresheet>: <Dot>"``, former names
    included) and by the catalogue's ``legacyMeritNames`` (older drafts' bare dot
    names such as "Peacock"), resolved as cc_loresheets.loresheet_clan_check does.
    """
    from app.cc_background_stories import _read_catalog
    from app.cc_loresheet_effects import dot_merit_names, held_dots
    from app.cc_loresheets import _legacy_dots

    entries, _problem = _read_catalog()
    names = {_key(e['id']): e.get('name') or e['id'] for e in entries}
    held = {_key(i): (names.get(_key(i)) or i.strip()) for i in _mentioned(char_data) if _key(i)}
    if isinstance(char_data, dict) and entries:
        for entry, _dot in held_dots(char_data, entries):
            held.setdefault(_key(entry['id']), entry.get('name') or entry['id'])
        merits = char_data.get('merits')
        legacy = _legacy_dots(entries, lambda _ls_id, _number: True)
        by_name = {n: e for e in entries for d in e.get('dots') or [] if isinstance(d, dict)
                   for n in dot_merit_names(e, d) if isinstance(n, str)}
        # Predator-type grants name a dot as "<Loresheet>: <Dot>" (or a legacy bare name).
        for g in _predator_grants(char_data):
            name = g.get('name')
            if isinstance(name, str) and name in by_name and not isinstance(g.get('loresheet_id'), str):
                entry = by_name[name]
                held.setdefault(_key(entry['id']), entry.get('name') or entry['id'])
        for m in [*(merits if isinstance(merits, list) else []), *_predator_grants(char_data)]:
            name = m.get('name') if isinstance(m, dict) else None
            # A merit naming its sheet is resolved by that id above, not by its name.
            if isinstance(name, str) and name in legacy and not isinstance(m.get('loresheet_id'), str):
                ls_id = legacy[name][0]
                held.setdefault(_key(ls_id), names.get(_key(ls_id)) or ls_id)
    return held


def ban_problems(char_data: Any) -> list[str]:
    """One line per banned loresheet the sheet holds a dot of; ``[]`` when none."""
    held = held_loresheets(char_data)
    if not held:
        return []
    bans = banned_rows()
    lines = []
    for key, name in held.items():
        row = bans.get(key)
        if row is not None:
            lines.append(f'{name} is banned and not allowed at character creation. '
                         f'{(row.reason or "").strip() or DEFAULT_REASON}')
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
