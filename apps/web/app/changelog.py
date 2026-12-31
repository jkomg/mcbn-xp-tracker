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

from .date_utils import parse_date_added
from .db import DbAuditLog, DbCharacter, db
from .name_match import name_matches

NOTE_ACTION = 'changelog_note'
DETAILS_ACTION = 'character_details_changed'
NOTE_MAX = 2000
# In front of a stored note, so its text can never start a spreadsheet formula in the mirror.
_NOTE_PREFIX = 'Note: '

# action type -> (what the reader sees, kind). Every one targets a character's name, and
# db_service.rename_character moves them all to the new name.
CHANGELOG_ACTIONS = {
    'cc_draft_approve': ('New character approved', 'sheet'),
    'sheet_import_approve': ('Imported sheet approved', 'sheet'),
    'staff_sheet_edit': ('Sheet edited by staff', 'sheet'),
    'staff_sheet_delete': ('Sheet deleted by staff', 'sheet'),
    'staff_skill_specialty_edit': ('Specialty changed by staff', 'sheet'),
    'staff_trade_among_equals_pick': ('Loresheet pick changed by staff', 'sheet'),
    DETAILS_ACTION: ('Character details changed', 'sheet'),
    'rename_character': ('Character renamed', 'sheet'),
    'approve_spend': ('Spend approved', 'spend'),
    'deny_spend': ('Spend denied', 'spend'),
    'reverse_spend': ('Spend reversed', 'refund'),
    'spend_warning_acknowledged': ('Warning acknowledged', 'warning'),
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
    'coterie_donation_approved': ('Background donation approved', 'background'),
    NOTE_ACTION: ('Storyteller note', 'note'),
}

# Roster fields the player can already see. The others (staff notes, enemy, channel and
# Discord ids) are never written to an entry a player reads.
_PLAYER_VISIBLE_FIELDS = {
    'clan': 'Clan', 'age_category': 'Age category', 'sect': 'Sect',
    'consent_level': 'PvP consent', 'creation_xp': 'Creation XP',
}

# One audit row stays far below the 50,000 characters a cell of the Sheets mirror holds.
_ROW_MAX = 8000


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


def add_note(staff_user: str, character_name: str, text: str) -> None:
    """Save a storyteller's note. There is deliberately no way to edit or delete one."""
    db.session.add(DbAuditLog(
        timestamp=datetime.utcnow().strftime('%Y%m%d %H:%M:%S'), staff_user=staff_user,
        action_type=NOTE_ACTION, target_character=character_name, details=_NOTE_PREFIX + text))
    db.session.commit()


def _when(raw: str) -> str:
    try:
        return datetime.strptime(raw or '', '%Y%m%d %H:%M:%S').strftime('%Y-%m-%d %H:%M UTC')
    except ValueError:
        return raw or '—'


def get_changelog(character: DbCharacter) -> tuple[list[dict], bool]:
    """(entries newest first, whether an earlier namesake's entries were left out).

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

    added = parse_date_added(character.date_added or '')
    first_day = added.strftime('%Y%m%d') if added else ''
    kept = [r for r in rows if r.id > deleted_at and (r.timestamp or '')[:8] >= first_day]

    entries = []
    for row in kept:
        label, kind = CHANGELOG_ACTIONS[row.action_type]
        details = row.details or ''
        if row.action_type == NOTE_ACTION:
            details = details.removeprefix(_NOTE_PREFIX)
            summary, changes = details, []
        else:
            summary, *changes = details.split('\n• ')
        entries.append({'when': _when(row.timestamp), 'who': row.staff_user or 'Unknown',
                        'label': label, 'kind': kind, 'summary': summary, 'changes': changes})
    return entries, len(kept) < len(rows)
