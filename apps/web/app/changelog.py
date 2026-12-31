"""The changelog of one character's sheet, read from the audit log.

There is no changelog table: ``audit_log`` already records who did what to which
character, and nothing in the app edits or deletes its rows (a rename moves them to the
new name). The changelog is the part of it that concerns the sheet, shown to the
character's player and to staff.

``CHANGELOG_ACTIONS`` is an ALLOWLIST, because players read this. The audit log also
holds things a player must not learn from it (rumours, scene requests, staff notes on the
roster), so a new action type stays hidden until it is added here on purpose.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import update

from .date_utils import parse_date_added
from .db import CharacterDraft, DbAuditLog, DbCharacter, db
from .name_match import name_matches

NOTE_ACTION = 'changelog_note'
HIDDEN_NOTE_ACTION = 'changelog_note_hidden'  # its text is for staff only: see get_changelog
HIDDEN_FROM_PLAYER = "(This note is hidden from player's view)"
DETAILS_ACTION = 'character_details_changed'
NOTE_MAX = 2000
# In front of a stored note, so its text can never start a spreadsheet formula in the mirror.
_NOTE_PREFIX = 'Note: '

# action type -> (what the reader sees, kind). Every one targets a character's name, and
# db_service.rename_character moves them all to the new name.
CHANGELOG_ACTIONS = {
    'cc_draft_approve': ('Character approved', 'sheet'),
    'sheet_import_approve': ('Imported sheet approved', 'sheet'),
    'staff_sheet_edit': ('Sheet edited by staff', 'sheet'),
    'staff_sheet_delete': ('Sheet deleted by staff', 'sheet'),
    'staff_skill_specialty_edit': ('Specialty changed by staff', 'sheet'),
    'staff_trade_among_equals_pick': ('Loresheet pick changed by staff', 'sheet'),
    DETAILS_ACTION: ('Character details changed', 'sheet'),
    'rename_character': ('Character renamed', 'sheet'),
    'set_character_status': ('Status changed', 'sheet'),
    'activate_character': ('Character activated', 'sheet'),
    'deactivate_character': ('Character deactivated', 'sheet'),
    'bot_character_status': ('Status changed', 'sheet'),
    'approve_spend': ('Spend approved', 'spend'),
    'deny_spend': ('Spend denied', 'spend'),
    'reverse_spend': ('Spend reversed', 'refund'),
    'approve_claim': ('XP claim approved', 'xp'),
    'spend_adjustment': ('XP spend adjusted', 'refund'),
    'xp_adjustment': ('XP adjusted', 'xp'),
    'ledger_entry': ('XP ledger entry added', 'xp'),
    'delete_ledger_entry': ('XP ledger entry deleted', 'xp'),
    'ledger_import': ('XP ledger imported', 'xp'),
    'player_background_set': ('Background set', 'background'),
    'player_background_blank': ('Background blanked', 'background'),
    'bot_background_blank': ('Background blanked', 'background'),
    'staff_background_blank': ('Background blanked by staff', 'background'),
    'background_blank_release': ('Blanked background returned', 'background'),
    'coterie_background_blank': ('Donated background blanked', 'background'),
    'coterie_background_undonated': ('Donated background returned', 'background'),
    'coterie_member_removed': ('Removed from coterie', 'background'),
    'coterie_donation_approved': ('Background donation approved', 'background'),
    NOTE_ACTION: ('Storyteller note', 'note'),
    HIDDEN_NOTE_ACTION: ('Storyteller note', 'note'),
}

# Roster fields about the character itself. The others (staff notes, enemy, channel and
# Discord ids) are for staff and are never written to an entry a player reads.
_PLAYER_VISIBLE_FIELDS = {
    'clan': 'Clan', 'age_category': 'Age category', 'sect': 'Sect',
    'consent_level': 'PvP consent', 'creation_xp': 'Creation XP',
}

# A blanking note used to be typed on a form that did not say the player would read it.
# Those are left out; one typed since is stored under the second marker and shown.
_PRIVATE_BLANK_NOTE = ', note: '
PUBLIC_BLANK_NOTE = ', note for the changelog: '

# One audit row stays far below the 50,000 characters a cell of the Sheets mirror holds.
_ROW_MAX = 8000


def lock_sheet(draft: CharacterDraft) -> bool:
    """Take the write lock and re-read the living sheet, so the changes listed are against
    the sheet being replaced and not one a spend approval has just moved on from. False:
    it is no longer the living sheet (replaced or deleted meanwhile); write nothing."""
    locked = db.session.execute(
        update(CharacterDraft)
        .where(CharacterDraft.id == draft.id, CharacterDraft.status == 'approved')
        .values(status='approved', updated_at=CharacterDraft.updated_at))
    if locked.rowcount != 1:
        db.session.rollback()
        return False
    db.session.refresh(draft)
    return True


def lock_sheetless(character_id: int) -> bool:
    """Take the write lock before giving a character a first living sheet. False: they have
    one after all (someone else just created or approved it); write nothing."""
    db.session.execute(update(DbCharacter).where(DbCharacter.id == character_id)
                       .values(character_name=DbCharacter.character_name))
    if CharacterDraft.query.filter_by(roster_character_id=character_id, status='approved').count():
        db.session.rollback()
        return False
    return True


def stage_sheet_change(staff_user: str, action_type: str, target: str,
                       summary: str, changes: list[str]) -> None:
    """Add the audit entry for a sheet write to the session, listing every change.

    Nothing is committed: the caller commits it with the sheet. A list too long for one
    row is split over several, never cut short."""
    parts, size = [[]], 0
    for line in (f'• {c}' for c in changes):
        if parts[-1] and size + len(line) > _ROW_MAX:
            parts.append([])
            size = 0
        parts[-1].append(line)
        size += len(line) + 1
    rows = []
    for number, lines in enumerate(parts, 1):
        part = f' (part {number} of {len(parts)})' if len(parts) > 1 else ''
        rows.append('\n'.join([f'{summary}{part}', *lines]))
    # Last part first: the changelog is newest first, so part 1 is read first. Flushed one
    # by one so the ids follow this order.
    for details in reversed(rows):
        db.session.add(DbAuditLog(
            timestamp=datetime.utcnow().strftime('%Y%m%d %H:%M:%S'), staff_user=staff_user,
            action_type=action_type, target_character=target, details=details))
        db.session.flush()


def detail_changes(before, updates: dict) -> str:
    """'Clan: "Brujah" → "Gangrel"' for the player-visible fields in ``updates``, or ''."""
    return '; '.join(
        f'{label}: "{getattr(before, field, "") or ""}" → "{updates[field] or ""}"'
        if field != 'creation_xp' else
        f'{label}: {getattr(before, field, 0) or 0} → {updates[field] or 0}'
        for field, label in _PLAYER_VISIBLE_FIELDS.items()
        if field in updates and (updates[field] or '') != (getattr(before, field, '') or ''))


def add_note(staff_user: str, character_name: str, text: str, hidden: bool = False) -> None:
    """Save a storyteller's note. There is deliberately no way to edit, delete or later
    hide or reveal one."""
    db.session.add(DbAuditLog(
        timestamp=datetime.utcnow().strftime('%Y%m%d %H:%M:%S'), staff_user=staff_user,
        action_type=HIDDEN_NOTE_ACTION if hidden else NOTE_ACTION, target_character=character_name, details=_NOTE_PREFIX + text))
    db.session.commit()


def _when(raw: str) -> str:
    try:
        return datetime.strptime(raw or '', '%Y%m%d %H:%M:%S').strftime('%Y-%m-%d %H:%M UTC')
    except ValueError:
        return raw or '—'


def get_changelog(character: DbCharacter, for_staff: bool = False) -> tuple[list[dict], bool]:
    """(entries newest first, whether an earlier namesake's entries were left out).

    A note hidden from the player keeps its place, date and author for everyone, so the
    player knows one was added; its text is returned only with ``for_staff``.

    The audit log knows characters by name only and outlives them, so a new character may
    have a deleted one's name (the whole roster is cleared for a new game, #623). Entries
    from before this character was added, or before the last deletion under this name, are
    another character's and may be another player's: they are left out here and stay in the
    staff audit log. A character renamed to a deleted one's name loses its own entries from
    before that deletion too; the two cannot be told apart."""
    mine = name_matches(DbAuditLog.target_character, character.character_name)
    deleted_at = db.session.query(db.func.max(DbAuditLog.id)).filter(
        mine, DbAuditLog.action_type == 'delete_character').scalar() or 0
    rows = DbAuditLog.query.filter(
        mine, DbAuditLog.action_type.in_(list(CHANGELOG_ACTIONS)),
    ).order_by(DbAuditLog.id.desc()).all()

    # To the second where date_added has a time: neither the go-live roster clear nor a
    # draft deleted with its character leaves a 'delete_character' entry, and the name may
    # be reused the same day. Both columns are UTC in the same format.
    raw = (character.date_added or '').strip()
    added = parse_date_added(raw)
    since = raw if added and ':' in raw else added.strftime('%Y%m%d') if added else ''
    kept = [r for r in rows if r.id > deleted_at and (r.timestamp or '') >= since]

    entries = []
    for row in kept:
        label, kind = CHANGELOG_ACTIONS[row.action_type]
        details = row.details or ''
        if row.action_type in (NOTE_ACTION, HIDDEN_NOTE_ACTION):
            details = details.removeprefix(_NOTE_PREFIX)
            if row.action_type == HIDDEN_NOTE_ACTION:
                details = f'(hidden from player) {details}' if for_staff else HIDDEN_FROM_PLAYER
            summary, changes = details, []
        else:
            if row.action_type == 'staff_background_blank' and PUBLIC_BLANK_NOTE not in details:
                details = details.split(_PRIVATE_BLANK_NOTE)[0]
            summary, *changes = details.split('\n• ')
        entries.append({'when': _when(row.timestamp), 'who': row.staff_user or 'Unknown',
                        'label': label, 'kind': kind, 'summary': summary, 'changes': changes})
    return entries, len(kept) < len(rows)
