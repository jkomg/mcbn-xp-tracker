"""Character roster management routes."""

import csv
import io
import json
import logging
from datetime import date, datetime, timezone

from sqlalchemy import delete as sa_delete, update
from flask import (
    Blueprint, render_template, request, redirect, url_for, flash, abort,
    Response,
)
from app import db_service, sheets_sync
from app.auth import require_staff, get_staff_user
from app.background_owners import NICKNAME_MAX, apply_owner_form, owner_form
from app.character_sheet import _merge_cc_specialties, _skill_key, change_sheet, sheet_mark
from app.cc_normalize import UNENCODABLE_TEXT_MESSAGE, scrub_unencodable_text, unencodable_text_problem
from app.models import (
    Character, CLANS, AGE_CATEGORIES, SECTS, CONSENT_BASELINE, CONSENT_LEVELS, CONSENT_LEVEL_DESCRIPTIONS,
)
from app.changelog import (
    DETAILS_ACTION, NOTE_MAX, PUBLIC_BLANK_NOTE, add_note, detail_changes, get_changelog,
    stage_sheet_change,
)
from app.cc_xp import trade_among_equals_pick, trade_among_equals_pick_options
from app.blueprints.cc_admin import review_fingerprint
from app.db import CharacterDraft, DbCharacter, db
from app.db_errors import commit_may_have_applied
from app.name_match import find_character, name_is_taken, name_key
from app.retirement_automation import enqueue_retirement_job
from app.sheet_diff import describe_sheet_change
from app.spend_reversal import purchase_name
from app.wiki_links import CharacterWikiPages

logger = logging.getLogger(__name__)

bp = Blueprint('roster', __name__)

_CSV_INJECTION_PREFIXES = ('=', '+', '-', '@', '\t', '\r')


def _csv_safe(value: str) -> str:
    """Prefix formula-injection characters so Excel/Sheets won't execute them."""
    s = str(value)
    if s and s[0] in _CSV_INJECTION_PREFIXES:
        return "'" + s
    return s


def _parse_creation_xp(raw_value: str | None) -> int:
    """Parse Creation/Audit XP from forms; blank means reset to 0."""
    value = (raw_value or '').strip()
    if not value:
        return 0
    return int(value)


def _filtered_roster(show: str, clan_filter: str, sect_filter: str, portrait_filter: str) -> list[dict]:
    """Shared filtering behind the roster list page and its Excel export, so
    exporting always matches exactly what staff currently see on-screen.

    Returns dicts with keys: char, dashboard (full get_dashboard_data() row),
    portrait ('yes' | 'no' | 'none'), wiki_url (the character's Chronicle Wiki page, or None).
    """
    characters = db_service.get_all_characters()
    dashboard_by_name = {
        row['character_name'].lower(): row
        for row in db_service.get_dashboard_data()
    }

    # One read of the characters wiki category for the whole page. Staff, so every
    # status counts: a draft page still means the character has a page.
    wiki = CharacterWikiPages(is_staff=True, roster=[c.character_name for c in characters])
    _portrait_status = wiki.portrait_status

    if show == 'active':
        characters = [c for c in characters if c.active]
    elif show == 'inactive':
        characters = [c for c in characters if not c.active]

    if clan_filter:
        characters = [c for c in characters
                      if c.clan.lower() == clan_filter.lower()]
    if sect_filter:
        characters = [c for c in characters
                      if c.sect.lower() == sect_filter.lower()]
    if portrait_filter == 'missing':
        characters = [c for c in characters
                      if _portrait_status(c.character_name) != 'yes']

    return [
        {
            'char': c,
            'dashboard': dashboard_by_name.get(c.character_name.lower(), {}),
            'portrait': _portrait_status(c.character_name),
            'wiki_url': wiki.url_for(c.character_name),
        }
        for c in characters
    ]


@bp.route('/')
@require_staff
def list_characters():
    """List all characters with filtering."""
    show = request.args.get('show', 'active')  # active, inactive, all
    clan_filter = request.args.get('clan', request.args.get('clan_filter', ''))
    sect_filter = request.args.get('sect', request.args.get('sect_filter', ''))
    portrait_filter = request.args.get('portrait', '')  # '' | 'missing'

    rows = _filtered_roster(show, clan_filter, sect_filter, portrait_filter)
    char_data = [
        {
            'char': row['char'],
            'available_xp': row['dashboard'].get('available_xp', 0),
            'portrait': row['portrait'],
            'wiki_url': row['wiki_url'],
        }
        for row in rows
    ]

    return render_template(
        'roster/list.html',
        char_data=char_data,
        show=show,
        clan_filter=clan_filter,
        sect_filter=sect_filter,
        portrait_filter=portrait_filter,
        clans=CLANS,
        sects=SECTS,
    )


# Why staff are blanking a background by hand (#431). The label is what the
# audit entry and the dashboard show; the key is what the form posts.
BLANK_REASONS = {
    'messy_critical': 'Messy critical',
    'bestial_failure': 'Bestial failure',
    'other': 'Other',
}
BLANK_NOTE_MAX = 200
_BLANK_AUDIT_ACTION = 'staff_background_blank'


def _staff_blank_log(limit: int = 10) -> list[dict]:
    """Recent staff-triggered blanks, read back from the audit log.

    The reason lives only in the audit entry's details: a lot has no column
    for it and adding one is a schema change. Parsed for display, not trusted.
    """
    return [
        {'when': e.timestamp, 'staff': e.staff_user, 'target': e.target_character, 'details': e.details}
        for e in db_service.get_recent_audit_entries(_BLANK_AUDIT_ACTION, limit)
    ]


def _render_blanks():
    rows = db_service.get_outstanding_background_blanks()
    return render_template(
        'roster/blanks.html',
        rows=rows,
        due_count=sum(1 for r in rows if r['state'] == 'due'),
        unknown_count=sum(1 for r in rows if r['state'] == 'unknown'),
        blankable=db_service.get_blankable_backgrounds(),
        reasons=BLANK_REASONS,
        note_max=BLANK_NOTE_MAX,
        staff_log=_staff_blank_log(),
    )


@bp.route('/blanks')
@require_staff
def blanks():
    """Every outstanding background blank across the roster, plus the staff
    form for blanking one by hand (messy criticals, bestial failures).

    Releasing stays automatic: a manual release button would be a second
    release path with its own timing, which is the class of bug this view
    exists to make visible.
    """
    return _render_blanks()


@bp.route('/blanks/blank', methods=['POST'])
@require_staff
def blank_background():
    """Staff blank dots of a character's background; they return on the first night after the next downtime.

    Goes through the same db_service call as the player and bot routes, so the
    lot, its release night and the rating bound come from one place.
    """
    reason = request.form.get('reason', '')
    note = ' '.join((request.form.get('note') or '').split())
    try:
        background_id = int(request.form.get('background_id', ''))
        dots = int(request.form.get('dots', ''))
    except ValueError:
        flash('Pick a background and a number of dots.', 'danger')
        return redirect(url_for('roster.blanks'))
    if reason not in BLANK_REASONS:
        flash('Pick a reason.', 'danger')
        return redirect(url_for('roster.blanks'))
    if len(note) > BLANK_NOTE_MAX:
        flash(f'The note is limited to {BLANK_NOTE_MAX} characters.', 'danger')
        return redirect(url_for('roster.blanks'))

    from app.db import DbCharacterBackground
    bg = db.session.get(DbCharacterBackground, background_id)
    if bg is None:
        flash('That background is no longer tracked.', 'danger')
        return redirect(url_for('roster.blanks'))
    if bg.donated_coterie_id:
        flash('This background is donated to a coterie: blank it from the coterie page.', 'warning')
        return redirect(url_for('roster.blanks'))

    open_periods = [p for p in db_service.get_all_periods() if p.submissions_open and p.active]
    if not open_periods:
        flash('Cannot blank backgrounds without an active night.', 'danger')
        return redirect(url_for('roster.blanks'))
    current_night = max(open_periods, key=lambda p: p.night_number)

    actor = f'staff:{get_staff_user()}'
    character_name, background_name = bg.character_name, bg.background_name
    try:
        result = db_service.blank_character_background(
            character_name, background_name, dots, current_night.night_number, actor,
        )
    except ValueError as exc:
        flash(str(exc), 'danger')
        return redirect(url_for('roster.blanks'))

    # Log-only, like the player and coterie blank routes: the audit table is
    # reconciled to the Sheets mirror in bulk, so no per-write sync is needed.
    db_service.log_action(
        staff_user=get_staff_user(),
        action_type=_BLANK_AUDIT_ACTION,
        target=character_name,
        details=(
            f'{result["background_name"]}: blanked {result["dots_blanked_now"]} dot(s), '
            f'reason: {BLANK_REASONS[reason]}, release night {result["release_night_number"]}'
            + (f'{PUBLIC_BLANK_NOTE}{note}' if note else '')
        ),
    )
    flash(
        f'Blanked {result["dots_blanked_now"]} dot(s) of {result["background_name"]} for '
        f'{character_name}; they return on Night {result["release_night_number"]}.',
        'success',
    )
    return redirect(url_for('roster.blanks'))


@bp.route('/export.xlsx')
@require_staff
def export_roster_xlsx():
    """Download the (optionally filtered) roster as an Excel workbook.

    Honors the same show/clan/sect/portrait query params as the list page,
    so exporting from a filtered view exports exactly what's on screen.
    """
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter

    show = request.args.get('show', 'active')
    clan_filter = request.args.get('clan', '')
    sect_filter = request.args.get('sect', '')
    portrait_filter = request.args.get('portrait', '')

    rows = _filtered_roster(show, clan_filter, sect_filter, portrait_filter)
    rows.sort(key=lambda r: r['char'].character_name.lower())

    headers = [
        'Character Name', 'Player', 'Clan', 'Age Category', 'Sect', 'Status',
        'Creation XP', 'Earned XP', 'Approved Spends', 'Available XP',
        'Portrait', 'Enemy', 'Date Added', 'Notes',
    ]

    wb = Workbook()
    ws = wb.active
    ws.title = 'Roster'
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True)
    ws.freeze_panes = 'A2'

    for row in rows:
        c = row['char']
        d = row['dashboard']
        if c.status == 'deceased':
            status = 'Deceased'
        elif c.status == 'retired' or not c.active:
            status = 'Retired'
        else:
            status = 'Active'
        ws.append([
            c.character_name,
            c.player_discord_name or '',
            c.clan or '',
            c.age_category or '',
            c.sect or '',
            status,
            d.get('creation_xp', c.creation_xp or 0),
            d.get('earned_xp', 0),
            d.get('approved_spends', 0),
            d.get('available_xp', 0),
            {'yes': 'Yes', 'no': 'No', 'none': 'No wiki page'}[row['portrait']],
            c.enemy or '',
            c.date_added or '',
            c.notes or '',
        ])
        # openpyxl auto-flags any string cell starting with "=" as a formula
        # (see Cell._bind_value) — character_name, player, enemy, and notes
        # are all free text a player or staff can set to anything, so force
        # every text cell in this row back to plain string type rather than
        # letting Excel evaluate attacker-controlled spreadsheet formulas.
        for cell in ws[ws.max_row]:
            if cell.data_type == 'f':
                cell.data_type = 's'

    widths = [24, 18, 14, 12, 12, 10, 11, 11, 15, 13, 14, 16, 12, 40]
    for i, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = width

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)

    date_str = datetime.now(timezone.utc).strftime('%Y%m%d')
    return Response(
        buf.getvalue(),
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        headers={'Content-Disposition': f'attachment; filename="roster_{show}_{date_str}.xlsx"'},
    )


@bp.route('/add', methods=['GET'])
@require_staff
def add_form():
    """Show form to add a new character."""
    return render_template(
        'roster/add.html',
        clans=CLANS,
        age_categories=AGE_CATEGORIES,
        sects=SECTS,
        consent_levels=CONSENT_LEVELS,
    )


@bp.route('/add', methods=['POST'])
@require_staff
def add():
    """Add a new character to the roster."""
    name = request.form.get('character_name', '').strip()
    if not name:
        flash('Character name is required.', 'danger')
        return redirect(url_for('roster.add_form'))

    # Check for duplicates
    # name_is_taken, not get_character: an ambiguous name (two characters whose names
    # differ only by capitals) finds no one, and must not read as free (#602).
    if name_is_taken(name):
        flash(f'Character "{name}" already exists.', 'danger')
        return redirect(url_for('roster.add_form'))

    try:
        creation_xp = _parse_creation_xp(request.form.get('creation_xp'))
    except ValueError:
        flash('Creation / Audit XP must be a whole number.', 'danger')
        return redirect(url_for('roster.add_form'))

    consent_level = request.form.get('consent_level', '').strip()
    if consent_level and consent_level not in CONSENT_LEVELS:
        flash(f'Unknown consent level: {consent_level}', 'danger')
        return redirect(url_for('roster.add_form'))

    char = Character(
        character_name=name,
        player_discord=request.form.get('player_discord', '').strip(),
        player_discord_name=request.form.get('player_discord_name', '').strip(),
        clan=request.form.get('clan', ''),
        age_category=request.form.get('age_category', ''),
        sect=request.form.get('sect', ''),
        consent_level=consent_level,
        active=True,
        creation_xp=creation_xp,
        enemy=request.form.get('enemy', '').strip(),
        notes=request.form.get('notes', '').strip(),
    )

    db_service.add_character(char)
    if sheets_sync:
        sheets_sync.sync_add_character(char)

    staff = get_staff_user()
    db_service.log_action(
        staff_user=staff,
        action_type='add_character',
        target=name,
        details=f'Added character: {name} ({char.clan}, {char.sect})',
    )
    if sheets_sync:
        sheets_sync.sync_log_action(
            staff_user=staff,
            action_type='add_character',
            target=name,
            details=f'Added character: {name} ({char.clan}, {char.sect})',
        )

    flash(f'Added {name} to the roster.', 'success')
    return redirect(url_for('roster.detail', name=name))


@bp.route('/<name>/xp-audit')
@require_staff
def xp_audit(name):
    """Unified XP audit trail — combined chronological timeline for a character."""
    timeline = db_service.get_xp_timeline(name)
    if not timeline:
        abort(404)
    # Rename pending_claims/pending_spends to avoid colliding with the integer
    # navbar context variables of the same name in base.html.
    timeline['pending_claim_list'] = timeline.pop('pending_claims')
    timeline['pending_spend_list'] = timeline.pop('pending_spends')
    return render_template('roster/xp_audit.html', **timeline)


@bp.route('/<name>')
@require_staff
def detail(name):
    """Character detail page with full XP history."""
    char = db_service.get_character(name)
    if not char:
        abort(404)

    claims = db_service.get_claims_for_character(name)
    spends = db_service.get_spends_for_character(name)
    ledger = db_service.get_ledger_for_character(name)

    # Compute XP totals (includes ledger)
    xp = db_service.get_xp_totals(name)

    pending_claims_count = sum(1 for c in claims if c.status.lower() == 'pending')
    pending_spends_count = sum(1 for s in spends if s.status.lower() == 'pending')

    return render_template(
        'roster/detail.html',
        char=char,
        wiki_url=CharacterWikiPages(is_staff=True).url_for(char.character_name),
        spends=spends,
        pending_claims_count=pending_claims_count,
        pending_spends_count=pending_spends_count,
        earned_xp=xp['earned_xp'],
        total_xp=xp['total_xp'],
        total_spends=xp['total_spends'] + xp['ledger_spent'],
        available_xp=xp['available_xp'],
        ledger=ledger,
        consent_descriptions=CONSENT_LEVEL_DESCRIPTIONS,
        consent_baseline=CONSENT_BASELINE,
        changelog_note_max=NOTE_MAX,
    )


@bp.route('/<name>/changelog')
@require_staff
def changelog(name):
    """The changelog with the text of hidden notes, for the roster page's panel."""
    char_row = find_character(name)
    if not char_row:
        abort(404)
    entries, namesake_hidden = get_changelog(char_row, for_staff=True)
    template = 'changelog/_entries.html' if request.args.get('fragment') else 'roster/changelog.html'
    return render_template(template, char=char_row, entries=entries, namesake_hidden=namesake_hidden)


@bp.route('/<name>/changelog/note', methods=['POST'])
@require_staff
def add_changelog_note(name):
    """Add a storyteller's note to the character's changelog. The player can read it
    unless it is marked hidden, and no route edits or deletes one. Log-only: the note is itself an audit entry."""
    char_row = find_character(name)
    if not char_row:
        abort(404)
    text = request.form.get('note', '').replace('\r\n', '\n').strip()
    if not text:
        flash('Write a note first.', 'danger')
    elif len(text) > NOTE_MAX:
        flash(f'A note is limited to {NOTE_MAX} characters; yours has {len(text)}. It was not saved.', 'danger')
    else:
        hidden = request.form.get('hidden') == '1'
        add_note(get_staff_user(), char_row.character_name, text, hidden=hidden)
        flash('Note added to the changelog. ' + (
            'The player sees that a hidden note was added, not what it says.' if hidden
            else 'The player can read it.'), 'success')
    return redirect(url_for('roster.detail', name=char_row.character_name, _anchor='changelog'))


def _ledger_amounts(awarded: int, spent: int) -> str:
    """'+5/-0 XP'. Either may be stored negative (an award taken back), which reads '-5/-0 XP'."""
    return f'{awarded:+d}/{"+" if spent < 0 else "-"}{abs(spent)} XP'


@bp.route('/<name>/ledger/add', methods=['POST'])
@require_staff
def add_ledger_entry(name):
    """Add a new XP ledger entry for a character."""
    char = db_service.get_character(name)
    if not char:
        abort(404)

    date_raw = request.form.get('date', '').strip()
    awarded = int(request.form.get('awarded', 0) or 0)
    spent = int(request.form.get('spent', 0) or 0)
    reason = request.form.get('reason', '').strip()[:500]

    if not date_raw or not reason:
        flash('Date and reason are required.', 'danger')
        return redirect(url_for('roster.detail', name=name))

    if awarded == 0 and spent == 0:
        flash('Enter either an awarded or spent amount.', 'danger')
        return redirect(url_for('roster.detail', name=name))

    # Convert browser date (YYYY-MM-DD) to YYYYMMDD
    date = date_raw.replace('-', '')
    staff = get_staff_user()
    db_service.add_ledger_entry(name, date, awarded, spent, reason, staff)
    if sheets_sync:
        sheets_sync.sync_add_ledger_entry(
            character_name=name,
            date=date,
            awarded=awarded,
            spent=spent,
            reason=reason,
            staff_user=staff,
        )
    db_service.log_action(
        staff_user=staff,
        action_type='ledger_entry',
        target=name,
        details=f'Ledger: {_ledger_amounts(awarded, spent)} on {date}: {reason}',
    )
    if sheets_sync:
        sheets_sync.sync_log_action(
            staff_user=staff,
            action_type='ledger_entry',
            target=name,
            details=f'Ledger: {_ledger_amounts(awarded, spent)} on {date}: {reason}',
        )
    flash(f'Ledger entry added for {name}.', 'success')
    return redirect(url_for('roster.detail', name=name))


@bp.route('/<name>/ledger/<int:row_index>/delete', methods=['POST'])
@require_staff
def delete_ledger_entry(name, row_index):
    """Delete an XP ledger entry."""
    char = db_service.get_character(name)
    if not char:
        abort(404)

    # What is deleted goes into the entry: afterwards the row number says nothing.
    entry = next((e for e in db_service.get_ledger_for_character(name) if e.row_index == row_index), None)
    if entry is None:
        flash('That ledger entry is not on this character; it may already be deleted.', 'danger')
        return redirect(url_for('roster.detail', name=name))
    details = (f'Deleted ledger entry row {row_index}: {_ledger_amounts(entry.awarded or 0, entry.spent or 0)} '
               f'on {entry.date}: {entry.reason}')

    staff = get_staff_user()
    db_service.delete_ledger_entry(row_index)
    db_service.log_action(
        staff_user=staff,
        action_type='delete_ledger_entry',
        target=name,
        details=details,
    )
    if sheets_sync:
        sheets_sync.sync_log_action(
            staff_user=staff,
            action_type='delete_ledger_entry',
            target=name,
            details=details,
        )
    flash('Ledger entry deleted.', 'warning')
    return redirect(url_for('roster.detail', name=name))


@bp.route('/<name>/ledger/import', methods=['GET', 'POST'])
@require_staff
def import_ledger(name):
    """Import XP ledger entries from an external Google Sheet."""
    char = db_service.get_character(name)
    if not char:
        abort(404)

    if request.method == 'GET':
        return render_template(
            'roster/import_ledger.html',
            char=char,
            entries=None,
            sheet_url='',
        )

    # ── POST: either preview or confirm ──────────────────────────────
    action = request.form.get('action', 'preview')
    sheet_url = request.form.get('sheet_url', '').strip()

    if action == 'preview':
        if not sheet_url:
            flash('Please paste a Google Sheet URL.', 'danger')
            return redirect(url_for('roster.import_ledger', name=name))
        try:
            entries = db_service.preview_ledger_import(sheet_url)
        except Exception as e:
            flash(f'Error reading spreadsheet: {e}', 'danger')
            return redirect(url_for('roster.import_ledger', name=name))

        if not entries:
            flash('No importable rows found. Make sure the sheet has '
                  'Date, Awarded, Spent, and Reason columns.', 'warning')
            return redirect(url_for('roster.import_ledger', name=name))

        return render_template(
            'roster/import_ledger.html',
            char=char,
            entries=entries,
            sheet_url=sheet_url,
        )

    elif action == 'confirm':
        # Re-parse and import
        if not sheet_url:
            flash('Missing spreadsheet URL.', 'danger')
            return redirect(url_for('roster.import_ledger', name=name))

        try:
            entries = db_service.preview_ledger_import(sheet_url)
            staff = get_staff_user()
            count = db_service.bulk_add_ledger_entries(name, entries, staff)
            db_service.log_action(
                staff_user=staff,
                action_type='ledger_import',
                target=name,
                details=f'Imported {count} ledger entries from external sheet',
            )
            if sheets_sync:
                sheets_sync.sync_log_action(
                    staff_user=staff, action_type='ledger_import',
                    target=name, details=f'Imported {count} ledger entries from external sheet',
                )
            flash(f'Successfully imported {count} ledger entries for {name}.', 'success')
        except Exception as e:
            flash(f'Import failed: {e}', 'danger')

        return redirect(url_for('roster.detail', name=name))

    return redirect(url_for('roster.import_ledger', name=name))


@bp.route('/<name>/edit', methods=['GET'])
@require_staff
def edit_form(name):
    """Show edit form for a character."""
    char = db_service.get_character(name)
    if not char:
        abort(404)

    return render_template(
        'roster/edit.html',
        char=char,
        clans=CLANS,
        age_categories=AGE_CATEGORIES,
        sects=SECTS,
        consent_levels=CONSENT_LEVELS,
    )


@bp.route('/<name>/edit', methods=['POST'])
@require_staff
def edit(name):
    """Update character details."""
    char = db_service.get_character(name)
    if not char:
        abort(404)

    updates = {}
    for field in ['player_discord', 'player_discord_name', 'clan',
                  'age_category', 'sect', 'consent_level', 'enemy', 'notes', 'ticket_channel_id']:
        val = request.form.get(field, '').strip()
        # Nullable fields: compare and store as None rather than empty string
        if field == 'ticket_channel_id':
            val = val or None
            current = getattr(char, field, None) or None
        else:
            current = getattr(char, field, '') or ''
        if val != current:
            updates[field] = val

    if updates.get('consent_level') and updates['consent_level'] not in CONSENT_LEVELS:
        flash(f'Unknown consent level: {updates["consent_level"]}', 'danger')
        return redirect(url_for('roster.edit_form', name=name))

    try:
        creation_xp = _parse_creation_xp(request.form.get('creation_xp'))
    except ValueError:
        flash('Creation / Audit XP must be a whole number.', 'danger')
        return redirect(url_for('roster.edit_form', name=name))

    if creation_xp != char.creation_xp:
        updates['creation_xp'] = creation_xp

    if updates:
        staff = get_staff_user()
        # The entry below names the fields only, staff-only ones included. The changelog
        # the player reads gets its own, with old and new values. Staged first, so
        # update_character's commit saves the change and this entry together.
        changed = detail_changes(char, updates)
        if changed:
            db_service.stage_audit_row(staff, DETAILS_ACTION, name, changed)
        db_service.update_character(name, updates)
        db_service.log_action(
            staff_user=staff,
            action_type='edit_character',
            target=name,
            details=f'Updated fields: {", ".join(updates.keys())}',
        )
        if sheets_sync:
            sheets_sync.sync_log_action(
                staff_user=staff,
                action_type='edit_character',
                target=name,
                details=f'Updated fields: {", ".join(updates.keys())}',
            )
        flash(f'Updated {name}.', 'success')
    else:
        flash('No changes detected.', 'info')

    return redirect(url_for('roster.detail', name=name))


@bp.route('/<name>/adjust-xp', methods=['GET'])
@require_staff
def adjust_xp_form(name):
    """Show XP adjustment form."""
    char = db_service.get_character(name)
    if not char:
        abort(404)

    # Compute current XP totals for context (includes ledger)
    xp = db_service.get_xp_totals(name)

    return render_template(
        'roster/adjust_xp.html',
        char=char,
        earned_xp=xp['earned_xp'],
        total_xp=xp['total_xp'],
        total_spends=xp['total_spends'] + xp['ledger_spent'],
        available_xp=xp['available_xp'],
    )


@bp.route('/<name>/adjust-xp', methods=['POST'])
@require_staff
def adjust_xp(name):
    """Apply a manual XP adjustment."""
    char = db_service.get_character(name)
    if not char:
        abort(404)

    adjustment_type = request.form.get('adjustment_type', '')
    xp_amount = int(request.form.get('xp_amount', 0))
    reason = request.form.get('reason', '').strip()[:500]

    if not reason:
        flash('A reason is required for all XP adjustments.', 'danger')
        return redirect(url_for('roster.adjust_xp_form', name=name))

    if xp_amount == 0:
        flash('XP amount cannot be zero.', 'danger')
        return redirect(url_for('roster.adjust_xp_form', name=name))

    staff = get_staff_user()
    today = date.today().strftime('%Y%m%d')

    if adjustment_type == 'grant_xp':
        # Add earned XP as a ledger award
        db_service.add_ledger_entry(
            name, today, abs(xp_amount), 0,
            f'Staff Adjustment: {reason}', staff
        )
        if sheets_sync:
            sheets_sync.sync_add_ledger_entry(
                character_name=name, date=today, awarded=abs(xp_amount), spent=0,
                reason=f'Staff Adjustment: {reason}', staff_user=staff,
            )
        db_service.log_action(
            staff_user=staff,
            action_type='xp_adjustment',
            target=name,
            details=f'Granted {abs(xp_amount)} XP: {reason}',
        )
        if sheets_sync:
            sheets_sync.sync_log_action(staff_user=staff, action_type='xp_adjustment',
                                        target=name, details=f'Granted {abs(xp_amount)} XP: {reason}')
        flash(f'Granted {abs(xp_amount)} XP to {name}.', 'success')

    elif adjustment_type == 'remove_xp':
        # Remove earned XP as a negative ledger award
        db_service.add_ledger_entry(
            name, today, -abs(xp_amount), 0,
            f'Staff Adjustment (removal): {reason}', staff
        )
        if sheets_sync:
            sheets_sync.sync_add_ledger_entry(
                character_name=name, date=today, awarded=-abs(xp_amount), spent=0,
                reason=f'Staff Adjustment (removal): {reason}', staff_user=staff,
            )
        db_service.log_action(
            staff_user=staff,
            action_type='xp_adjustment',
            target=name,
            details=f'Removed {abs(xp_amount)} XP: {reason}',
        )
        if sheets_sync:
            sheets_sync.sync_log_action(staff_user=staff, action_type='xp_adjustment',
                                        target=name, details=f'Removed {abs(xp_amount)} XP: {reason}')
        flash(f'Removed {abs(xp_amount)} XP from {name}.', 'warning')

    elif adjustment_type == 'refund_spend':
        # Refund a spend as a negative ledger spend
        db_service.add_ledger_entry(
            name, today, 0, -abs(xp_amount),
            f'Staff Refund: {reason}', staff
        )
        if sheets_sync:
            sheets_sync.sync_add_ledger_entry(
                character_name=name, date=today, awarded=0, spent=-abs(xp_amount),
                reason=f'Staff Refund: {reason}', staff_user=staff,
            )
        db_service.log_action(
            staff_user=staff,
            action_type='spend_adjustment',
            target=name,
            details=f'Refunded {abs(xp_amount)} XP spend: {reason}',
        )
        if sheets_sync:
            sheets_sync.sync_log_action(staff_user=staff, action_type='spend_adjustment',
                                        target=name, details=f'Refunded {abs(xp_amount)} XP spend: {reason}')
        flash(f'Refunded {abs(xp_amount)} XP of spends for {name}.', 'success')

    elif adjustment_type == 'add_spend':
        # Record a spend retroactively as a ledger spend
        db_service.add_ledger_entry(
            name, today, 0, abs(xp_amount),
            f'Staff Adjustment: {reason}', staff
        )
        if sheets_sync:
            sheets_sync.sync_add_ledger_entry(
                character_name=name, date=today, awarded=0, spent=abs(xp_amount),
                reason=f'Staff Adjustment: {reason}', staff_user=staff,
            )
        db_service.log_action(
            staff_user=staff,
            action_type='spend_adjustment',
            target=name,
            details=f'Added {abs(xp_amount)} XP spend: {reason}',
        )
        if sheets_sync:
            sheets_sync.sync_log_action(staff_user=staff, action_type='spend_adjustment',
                                        target=name, details=f'Added {abs(xp_amount)} XP spend: {reason}')
        flash(f'Added {abs(xp_amount)} XP spend for {name}.', 'info')

    else:
        flash('Invalid adjustment type.', 'danger')
        return redirect(url_for('roster.adjust_xp_form', name=name))

    return redirect(url_for('roster.detail', name=name))


@bp.route('/<name>/deactivate', methods=['POST'])
@require_staff
def deactivate(name):
    """Deactivate a character."""
    char = db_service.get_character(name)
    if not char:
        abort(404)

    db_service.deactivate_character(name)

    staff = get_staff_user()
    db_service.log_action(
        staff_user=staff,
        action_type='deactivate_character',
        target=name,
        details=f'Deactivated {name}',
    )
    if sheets_sync:
        sheets_sync.sync_log_action(
            staff_user=staff, action_type='deactivate_character',
            target=name, details=f'Deactivated {name}',
        )

    flash(f'{name} has been deactivated.', 'warning')
    return redirect(url_for('roster.list_characters'))


@bp.route('/<name>/activate', methods=['POST'])
@require_staff
def activate(name):
    """Re-activate a character."""
    char = db_service.get_character(name)
    if not char:
        abort(404)

    db_service.set_character_status(name, 'active')

    staff = get_staff_user()
    db_service.log_action(
        staff_user=staff,
        action_type='activate_character',
        target=name,
        details=f'Re-activated {name}',
    )
    if sheets_sync:
        sheets_sync.sync_log_action(
            staff_user=staff, action_type='activate_character',
            target=name, details=f'Re-activated {name}',
        )


@bp.route('/<name>/set-status', methods=['POST'])
@require_staff
def set_status(name):
    """Set a character's status to deceased or retired."""
    char = db_service.get_character(name)
    if not char:
        abort(404)
    previous_status = char.status or ('active' if char.active else 'retired')
    new_status = request.form.get('status', '').strip()
    if new_status not in ('active', 'deceased', 'retired'):
        flash('Invalid status.', 'danger')
        return redirect(url_for('roster.detail', name=name))

    db_service.set_character_status(name, new_status)

    staff = get_staff_user()
    db_service.log_action(
        staff_user=staff,
        action_type='set_character_status',
        target=name,
        details=f'Set status to {new_status}',
    )
    if previous_status != 'retired' and new_status == 'retired':
        enqueue_retirement_job(name, staff)
        db.session.commit()

    labels = {'active': 'reactivated', 'deceased': 'marked as deceased', 'retired': 'marked as retired'}
    flash(f'{name} has been {labels[new_status]}.', 'warning' if new_status != 'active' else 'success')
    return redirect(url_for('roster.detail', name=name))

    flash(f'{name} has been re-activated.', 'success')
    return redirect(url_for('roster.detail', name=name))


@bp.route('/<name>/delete', methods=['POST'])
@require_staff
def delete(name):
    """Permanently delete a character from the roster."""
    char = db_service.get_character(name)
    if not char:
        abort(404)

    # Guard: only inactive characters may be deleted
    if char.active:
        flash('Deactivate the character before deleting.', 'danger')
        return redirect(url_for('roster.detail', name=name))

    # A membership points at the character, so the database refuses the delete. Leaving is a
    # step of its own: it returns donated backgrounds (coteries.remove_member).
    coteries = db_service.coteries_of(name)
    if coteries:
        flash(f'{name} is still in {" and ".join(coteries)}, so they were NOT deleted. Remove them '
              f'from the coterie first, on its Manage page under Coteries, then delete.', 'danger')
        return redirect(url_for('roster.detail', name=name))

    # Require the user to confirm by typing the character name
    confirm = request.form.get('confirm_name', '').strip()
    if confirm.lower() != name.lower():
        flash('Confirmation name did not match. Character was NOT deleted.', 'danger')
        return redirect(url_for('roster.detail', name=name))

    staff = get_staff_user()
    db_service.delete_character(name)
    db_service.log_action(
        staff_user=staff,
        action_type='delete_character',
        target=name,
        details=f'Permanently deleted character {name}',
    )
    if sheets_sync:
        sheets_sync.sync_log_action(
            staff_user=staff, action_type='delete_character',
            target=name, details=f'Permanently deleted character {name}',
        )

    flash(f'{name} has been permanently deleted.', 'danger')
    return redirect(url_for('roster.list_characters'))


@bp.route('/<name>/rename', methods=['POST'])
@require_staff
def rename(name):
    """Rename a character and migrate all related records."""
    char = db_service.get_character(name)
    if not char:
        abort(404)

    new_name = request.form.get('new_name', '').strip()
    if not new_name:
        flash('New name is required.', 'danger')
        return redirect(url_for('roster.detail', name=name))

    if new_name.lower() == name.lower():
        flash('New name is the same as the current name.', 'warning')
        return redirect(url_for('roster.detail', name=name))

    staff = get_staff_user()
    try:
        db_service.rename_character(name, new_name)
    except ValueError as e:
        flash(str(e), 'danger')
        return redirect(url_for('roster.detail', name=name))

    db_service.log_action(
        staff_user=staff,
        action_type='rename_character',
        target=new_name,
        details=f'Renamed character: "{name}" → "{new_name}"',
    )
    if sheets_sync:
        sheets_sync.sync_log_action(
            staff_user=staff,
            action_type='rename_character',
            target=new_name,
            details=f'Renamed character: "{name}" → "{new_name}"',
        )

    flash(f'Character renamed from "{name}" to "{new_name}". All XP records updated.', 'success')
    return redirect(url_for('roster.detail', name=new_name))


@bp.route('/import-csv', methods=['GET', 'POST'])
@require_staff
def import_csv():
    """Bulk-import characters from a CSV file."""
    if request.method == 'GET':
        return render_template('roster/import_csv.html')

    file = request.files.get('csv_file')
    if not file or not file.filename:
        flash('Please select a CSV file.', 'danger')
        return redirect(url_for('roster.import_csv'))

    try:
        content = file.read().decode('utf-8-sig')
    except UnicodeDecodeError:
        flash('Could not read file — please use UTF-8 encoding.', 'danger')
        return redirect(url_for('roster.import_csv'))

    reader = csv.DictReader(io.StringIO(content))
    if 'character_name' not in (reader.fieldnames or []):
        flash('CSV must have a "character_name" column.', 'danger')
        return redirect(url_for('roster.import_csv'))

    existing = {name_key(c.character_name) for c in db_service.get_all_characters()}
    staff = get_staff_user()
    created = 0
    skipped = 0

    for row in reader:
        name = (row.get('character_name') or '').strip()
        if not name:
            continue
        if name_key(name) in existing:
            skipped += 1
            continue
        existing.add(name_key(name))

        try:
            creation_xp = int(row.get('creation_xp') or 0)
        except (ValueError, TypeError):
            creation_xp = 0

        char = Character(
            character_name=name,
            clan=(row.get('clan') or '').strip(),
            age_category=(row.get('age_category') or '').strip(),
            sect=(row.get('sect') or '').strip(),
            creation_xp=creation_xp,
            player_discord=(row.get('player_discord') or '').strip(),
            notes=(row.get('notes') or '').strip(),
        )
        db_service.add_character(char)
        if sheets_sync:
            sheets_sync.sync_add_character(char)
        db_service.log_action(
            staff_user=staff,
            action_type='add_character',
            target=name,
            details='Imported via CSV',
        )
        created += 1

    parts = []
    if created:
        parts.append(f'Imported {created} character{"s" if created != 1 else ""}.')
    if skipped:
        parts.append(f'Skipped {skipped} already existing.')
    flash(
        ' '.join(parts) or 'No new characters found in CSV.',
        'success' if created else 'warning',
    )
    return redirect(url_for('roster.list_characters'))


@bp.route('/<name>/export.csv')
@require_staff
def export_xp_csv(name):
    """Download full XP transaction history as CSV (staff view — all statuses)."""
    char = db_service.get_character(name)
    if not char:
        abort(404)

    claims = db_service.get_claims_for_character(name)
    spends = db_service.get_spends_for_character(name)
    ledger = db_service.get_ledger_for_character(name)

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(['Type', 'Date', 'Description', 'XP Change', 'Status', 'Staff', 'Notes'])

    for c in sorted(claims, key=lambda x: x.timestamp or ''):
        if c.status.lower() == 'approved':
            writer.writerow([
                'Claim', c.review_date or c.timestamp,
                _csv_safe(f'XP Claim: {c.play_period}'),
                f'+{c.approved_xp}', 'Approved',
                _csv_safe(c.reviewed_by or ''), _csv_safe(c.st_notes or ''),
            ])
        elif c.status.lower() == 'denied':
            writer.writerow([
                'Claim', c.review_date or c.timestamp,
                _csv_safe(f'XP Claim: {c.play_period}'),
                '0', 'Denied',
                _csv_safe(c.reviewed_by or ''), _csv_safe(c.st_notes or ''),
            ])
        else:
            writer.writerow([
                'Claim', c.timestamp,
                _csv_safe(f'XP Claim: {c.play_period}'),
                '?', c.status, '', '',
            ])

    for s in sorted(spends, key=lambda x: x.timestamp or ''):
        if s.status.lower() == 'approved':
            writer.writerow([
                'Spend', s.review_date or s.timestamp,
                _csv_safe(f'{s.spend_category}: {s.trait_name} ({s.current_dots}→{s.new_dots})'),
                f'-{s.verified_cost}', 'Approved',
                _csv_safe(s.reviewed_by or ''), _csv_safe(s.st_notes or ''),
            ])
        elif s.status.lower() == 'denied':
            writer.writerow([
                'Spend', s.review_date or s.timestamp,
                _csv_safe(f'{s.spend_category}: {s.trait_name} ({s.current_dots}→{s.new_dots})'),
                '0', 'Denied',
                _csv_safe(s.reviewed_by or ''), _csv_safe(s.st_notes or ''),
            ])
        else:
            writer.writerow([
                'Spend', s.timestamp,
                _csv_safe(f'{s.spend_category}: {s.trait_name} ({s.current_dots}→{s.new_dots})'),
                f'-{s.xp_cost} (pending)', s.status, '', '',
            ])

    for e in sorted(ledger, key=lambda x: x.date or ''):
        if e.awarded != 0:
            sign = '+' if e.awarded > 0 else ''
            writer.writerow([
                'Ledger', e.date, _csv_safe(e.reason or 'Manual award'),
                f'{sign}{e.awarded}', 'Applied', _csv_safe(e.entered_by or ''), '',
            ])
        if e.spent != 0:
            sign = '-' if e.spent > 0 else '+'
            writer.writerow([
                'Ledger', e.date, _csv_safe(e.reason or 'Manual spend'),
                f'{sign}{abs(e.spent)}', 'Applied', _csv_safe(e.entered_by or ''), '',
            ])

    safe_name = ''.join(c for c in name if c.isalnum() or c in ' _-').strip().replace(' ', '_')
    return Response(
        buf.getvalue(),
        mimetype='text/csv',
        headers={'Content-Disposition': f'attachment; filename="{safe_name}_xp_history.csv"'},
    )


def _specialty_rows(skill_specialties):
    """(skill, specialty, removable) rows for the editor's specialty list.

    Text is scrubbed for display. ``removable`` is False when the stored skill or
    specialty cannot be encoded: a Remove form would carry the scrubbed text.
    """
    rows = []
    for skill, specs in (skill_specialties.items() if isinstance(skill_specialties, dict) else ()):
        for spec in (specs if isinstance(specs, list) else ()):
            rows.append((
                scrub_unencodable_text(skill), scrub_unencodable_text(spec),
                not unencodable_text_problem([skill, spec]),
            ))
    return rows


def _trade_pick_panel(sheet_data) -> dict | None:
    """What the edit page shows for Trade Among Equals (#582), or None when the
    sheet does not hold Low Clan dot 4: ``current`` is what pricing reads now (see
    ``trade_among_equals_pick``), ``options`` the Disciplines staff may record."""
    if not isinstance(sheet_data, dict):
        return None
    current = trade_among_equals_pick(sheet_data, loose=True)
    if current is None:
        return None
    key, options = trade_among_equals_pick_options(sheet_data)
    choices = sheet_data.get('loresheet_choices')
    # ``recorded``: an entry is saved, whether or not pricing can use it (a Thin-blood's
    # cannot), so staff can always clear it.
    return {'current': current, 'options': [name for _i, name in options],
            'recorded': key is not None and isinstance(choices, dict) and key in choices}


# The sheet a staff form was drawn from: the draft's id and a fingerprint of its stored
# JSON (the helper the approval pages use), or '' and a fixed marker when the character had
# no sheet. Every form on the editor page carries the pair; a POST for any other sheet is
# refused, before anything is written, with a 409 (#644).
_NO_SHEET_FINGERPRINT = 'no-sheet'
_STALE_SHEET = ('The sheet changed since you opened the editor (it was saved, deleted or '
                'replaced by someone else). Nothing was saved.')
_STALE_SAVE_ADVICE = (' Your text is kept below, with the sheet as it is stored now under it: '
                      'copy what you need, reload the editor, and make the change on the current sheet.')


def _sheet_state(draft) -> dict:
    """The hidden-field values for the sheet as it is stored now (see above)."""
    if draft is None:
        return {'draft_id': '', 'reviewed_fingerprint': _NO_SHEET_FINGERPRINT}
    return {'draft_id': draft.id, 'reviewed_fingerprint': review_fingerprint(draft)}


_SHEET_FIELDS = ('draft_id', 'reviewed_fingerprint')


def _posted_sheet_state() -> dict:
    return {key: request.form.get(key, '') for key in _SHEET_FIELDS}


def _sheet_is_stale(draft) -> bool:
    """True unless the form was drawn from exactly the sheet stored now: the same draft id
    and the same fingerprint. A field that is absent from the POST never matches, whatever
    its value would have defaulted to: an empty ``draft_id`` is what a no-sheet page posts,
    so a request that leaves the field out must not pass for one. This is the one place
    every sheet-editor form (save, delete, specialties, Trade Among Equals) is checked."""
    if any(key not in request.form for key in _SHEET_FIELDS):
        return True
    return _posted_sheet_state() != _sheet_state(draft)


def _approved_sheet(char_row):
    return CharacterDraft.query.filter_by(roster_character_id=char_row.id, status='approved').first()


def _reversible(name) -> list[tuple]:
    """The character's approved purchases, newest first, each with its name for a page."""
    return [(s, scrub_unencodable_text(purchase_name(s))) for s in reversed(db_service.get_spends_for_character(name))
            if s.status.strip().lower() == 'approved']


def _render_editor(char, draft, *, sheet_json=None, state=None, status=200, typed=None, current=False):
    """The edit page. ``sheet_json`` is the textarea's text (the stored JSON unless a refused
    or invalid save is being shown back), ``state`` the sheet the forms claim to be drawn from
    (the stored one unless a refused save keeps its own), ``typed`` the specialty fields to
    keep, and ``current`` shows the sheet as stored now beside a refused save."""
    # The textarea holds the stored JSON as it is: json.dumps escapes a lone
    # surrogate as a literal \ud800, which encodes fine, so an unedited save hits
    # the POST refusal instead of silently storing U+FFFD (#555). Only the
    # display-only specialties list is scrubbed, and an entry whose stored text
    # is unencodable gets no Remove form: its hidden inputs would post the
    # scrubbed text, which could match a different entry.
    if sheet_json is None:
        sheet_data = json.loads(draft.character_data) if draft else {}
        sheet_json = json.dumps(sheet_data, indent=2) if draft else ''
    else:
        try:
            sheet_data = json.loads(draft.character_data) if draft else {}
        except (json.JSONDecodeError, TypeError, ValueError):
            sheet_data = {}
    if not isinstance(sheet_data, dict):
        sheet_data = {}
    # A sheet from the creator keeps its specialties in lists of its own until one is changed.
    with_specialties = dict(sheet_data)
    try:
        _merge_cc_specialties(with_specialties)
    except (AttributeError, TypeError):
        pass    # a damaged list: staff open this page to mend it
    body = render_template(
        'roster/edit_sheet.html',
        char=char,
        draft=draft,
        sheet_json=sheet_json,
        sheet_state=state if state is not None else _sheet_state(draft),
        current_json=json.dumps(sheet_data, indent=2) if current and draft else None,
        typed=typed or {},
        reversible=_reversible(char.character_name),
        specialty_rows=_specialty_rows(with_specialties.get('skill_specialties')),
        trade_pick=_trade_pick_panel(sheet_data),
        owner_form=owner_form(sheet_data), nickname_max=NICKNAME_MAX, sheet_mark=sheet_mark(draft),
    )
    return (body, status) if status != 200 else body


def _refuse_stale_sheet(char, char_row, *, sheet_json=None, typed=None):
    """409: the form was drawn from a sheet that is not the one stored now. Nothing was written.

    A refused save shows the staff member's text back with its form still tied to the sheet it
    came from, so pressing Save again is refused again until the editor is reloaded. Every
    other form is drawn again from the sheet as it is stored now. Rolling back first releases
    any write lock and makes the re-read see what is committed."""
    db.session.rollback()
    keep_text = sheet_json is not None
    flash(_STALE_SHEET + (_STALE_SAVE_ADVICE if keep_text else ''), 'danger')
    return _render_editor(char, _approved_sheet(char_row), sheet_json=sheet_json, typed=typed,
                          status=409, state=_posted_sheet_state() if keep_text else None,
                          current=keep_text)


def _lock_character(char_row) -> bool:
    """Take the write lock on the character's row and re-read what was loaded before it.

    The first write of a create: with no sheet there is no row for a conditional UPDATE to
    match, so two creates (or a create and an import approval, which also writes the row
    first) are serialised on the character instead. Same shape as ``_claim`` in
    ``blueprints/coteries.py``. False when the character no longer exists."""
    result = db.session.execute(
        update(DbCharacter).where(DbCharacter.id == char_row.id)
        .values(character_name=DbCharacter.character_name))
    if result.rowcount != 1:
        db.session.rollback()
        return False
    db.session.expire_all()
    return True


@bp.route('/<name>/belongs-to', methods=['POST'])
@require_staff
def set_belongs_to(name):
    """Staff: nicknames, what each addition belongs to, what an Ally, Retainer or Mawla
    provides, and taking a main advantage off (background_owners.py)"""
    char_row = find_character(name)
    if not char_row:
        abort(404)
    draft = CharacterDraft.query.filter_by(roster_character_id=char_row.id, status='approved').first()
    flash(*change_sheet(draft, request.form.get('sheet', ''),
                        lambda data: apply_owner_form(data, request.form),
                        staff_user=get_staff_user(), action_type='staff_sheet_belongs_to',
                        target=char_row.character_name, says='Staff took an advantage off' if request.form.get('lose')
                        else 'Staff set what belongs to what'))
    return redirect(url_for('roster.edit_sheet', name=name))


@bp.route('/<name>/edit-sheet', methods=['GET', 'POST'])
@require_staff
def edit_sheet(name):
    """Staff: view and edit a character's living sheet JSON.

    Every form on the page names the sheet it was drawn from (``_sheet_state``). A POST is
    refused with a 409 unless that is still the stored sheet, so a save, a delete or a
    create never lands on a sheet the staff member did not see (#644). The write itself
    names the loaded text as well, and a create takes the character's write lock and
    looks again, so a change landing between the check and the write is caught too.
    """
    char = db_service.get_character(name)
    if not char:
        abort(404)

    char_row = find_character(name)
    if not char_row:
        abort(404)

    draft = _approved_sheet(char_row)

    if request.method == 'GET':
        return _render_editor(char, draft)

    loaded = draft.character_data if draft else None
    loaded_name = draft.character_name if draft else None
    action = request.form.get('action', 'save')
    json_text = request.form.get('sheet_json', '').strip()
    if _sheet_is_stale(draft):
        return _refuse_stale_sheet(char, char_row, sheet_json=json_text if action != 'delete' else None)

    if action == 'delete':
        if draft:
            # The first write: matches only the sheet the staff member was shown.
            result = db.session.execute(
                sa_delete(CharacterDraft).where(
                    CharacterDraft.id == draft.id,
                    CharacterDraft.status == 'approved',
                    CharacterDraft.character_name == loaded_name,
                    CharacterDraft.character_data == loaded))
            if result.rowcount != 1:
                return _refuse_stale_sheet(char, char_row)
            staff = get_staff_user()
            stage_sheet_change(
                staff, 'staff_sheet_delete', char_row.character_name,
                'Staff deleted living character sheet. It held:',
                describe_sheet_change(loaded, None),
            )
            db.session.commit()
            flash('Living sheet deleted. The player can re-import a new one.', 'success')
        else:
            flash('This character has no living sheet; it may already be deleted.', 'warning')
        return redirect(url_for('roster.detail', name=name))

    state = _posted_sheet_state()
    if not json_text:
        flash('Sheet JSON cannot be empty.', 'danger')
        return _render_editor(char, draft, sheet_json='', state=state)

    try:
        new_data = json.loads(json_text)
    except json.JSONDecodeError as exc:
        flash(f'Invalid JSON: {exc}', 'danger')
        return _render_editor(char, draft, sheet_json=json_text, state=state)

    bad_text = unencodable_text_problem(new_data)
    if bad_text:
        flash(UNENCODABLE_TEXT_MESSAGE.format(where=bad_text), 'danger')
        return _render_editor(char, draft, sheet_json=json_text, state=state)

    staff = get_staff_user()
    now = datetime.now(timezone.utc)

    if draft:
        # The first write: matches only the sheet the staff member was shown.
        result = db.session.execute(
            update(CharacterDraft)
            .where(CharacterDraft.id == draft.id,
                   CharacterDraft.status == 'approved',
                   CharacterDraft.character_name == loaded_name,
                   CharacterDraft.character_data == loaded)
            .values(character_data=json.dumps(new_data), updated_at=now,
                    approved_by=f'staff:{staff} (manual edit)'))
        if result.rowcount != 1:
            return _refuse_stale_sheet(char, char_row, sheet_json=json_text)
        action_details = 'Staff manually edited living character sheet'
    else:
        # No sheet to match: lock the character, then look again for one made meanwhile.
        if not _lock_character(char_row):
            abort(404)
        if _approved_sheet(char_row) is not None:
            return _refuse_stale_sheet(char, char_row, sheet_json=json_text)
        # player_discord_id is NOT NULL and a character may have no linked player (#643):
        # '' is what roster and API code already use for "no player".
        db.session.add(CharacterDraft(
            player_discord_id=char_row.player_discord or '',
            character_name=char_row.character_name,
            status='approved',
            roster_character_id=char_row.id,
            character_data=json.dumps(new_data),
            approved_at=now,
            approved_by=f'staff:{staff} (manual create)',
        ))
        action_details = 'Staff manually created living character sheet'

    # `loaded` is the text the conditional write above matched, so the changes listed are
    # against the sheet that was replaced.
    stage_sheet_change(staff, 'staff_sheet_edit', char_row.character_name, action_details,
                       describe_sheet_change(loaded, json.dumps(new_data)))
    db.session.commit()
    flash('Character sheet saved.', 'success')
    return redirect(url_for('roster.detail', name=name))


@bp.route('/<name>/skill-specialty', methods=['POST'])
@require_staff
def edit_skill_specialty(name):
    """Staff: directly add or remove a skill specialty on the living sheet.

    No XP is charged and no spend-request row is created — this is a direct
    administrative correction, the same trust tier as the raw sheet-JSON
    editor above, not a player-facing purchase shortcut.
    """
    char_row = find_character(name)
    if not char_row:
        abort(404)

    draft = _approved_sheet(char_row)
    loaded = draft.character_data if draft else None
    loaded_name = draft.character_name if draft else None
    action = request.form.get('action', '').strip()
    skill = request.form.get('skill', '').strip()
    raw_specialty = request.form.get('specialty', '')
    specialty = raw_specialty.strip()

    # The form must be drawn from the sheet as stored now (#644); what was typed in the
    # add form is shown back.
    if _sheet_is_stale(draft):
        return _refuse_stale_sheet(
            db_service.get_character(name), char_row,
            typed={'skill': skill, 'specialty': raw_specialty} if action == 'add' else None)
    if not draft or not draft.character_data:
        flash('No living sheet exists for this character yet.', 'danger')
        return redirect(url_for('roster.edit_sheet', name=name))

    if action not in ('add', 'remove') or not skill or not specialty:
        flash('Skill and specialty name are required.', 'danger')
        return redirect(url_for('roster.edit_sheet', name=name))

    try:
        data = json.loads(draft.character_data)
    except (json.JSONDecodeError, TypeError):
        flash('Living sheet JSON is invalid; fix it in the editor first.', 'danger')
        return redirect(url_for('roster.edit_sheet', name=name))

    try:
        _merge_cc_specialties(data)      # the creator's own, which the new dict would otherwise hide
    except (AttributeError, TypeError):
        flash("The sheet's specialties are damaged; fix skillSpecialties in the JSON box first.", 'danger')
        return redirect(url_for('roster.edit_sheet', name=name))
    # 'animal_ken', as the sheet looks it up; an entry under another spelling keeps its key to be removed.
    held = data.get('skill_specialties')
    skill_key = _skill_key({}, skill) if action == 'add' else (
        skill.lower() if isinstance(held, dict) and skill.lower() in held else _skill_key(held, skill))
    specialties = data.setdefault('skill_specialties', {}).setdefault(skill_key, [])
    staff = get_staff_user()

    if action == 'add':
        if any(isinstance(s, str) and s.strip().lower() == specialty.lower() for s in specialties):
            flash(f'{skill} already has a "{specialty}" specialty.', 'danger')
            return redirect(url_for('roster.edit_sheet', name=name))
        specialties.append(specialty)
        details = f'Staff added specialty "{specialty}" to {skill}'
    else:
        # Most specific first: the raw value as submitted, then the stripped
        # value against stripped entries, then a case-insensitive match only when
        # it is unambiguous (legacy data can hold "Jump" and "jump", or padded
        # copies). Exact duplicates still remove one occurrence.
        match = next((s for s in specialties if s == raw_specialty), None)
        if match is None:
            match = next((s for s in specialties if isinstance(s, str) and s.strip() == specialty), None)
        if match is None:
            loose = [s for s in specialties if isinstance(s, str) and s.strip().lower() == specialty.lower()]
            if len(loose) > 1:
                flash(
                    f'{skill} has several specialties matching "{specialty}" that differ only in case; '
                    'type the exact spelling to remove one.',
                    'danger',
                )
                return redirect(url_for('roster.edit_sheet', name=name))
            match = loose[0] if loose else None
        if match is None:
            flash(f'{skill} has no "{specialty}" specialty to remove.', 'danger')
            return redirect(url_for('roster.edit_sheet', name=name))
        specialties.remove(match)
        details = f'Staff removed specialty "{specialty}" from {skill}'

    # One UPDATE that also names the sheet that was read, so a save landing since then is not
    # overwritten (#644); the audit row is staged in the same transaction.
    result = db.session.execute(
        update(CharacterDraft)
        .where(CharacterDraft.id == draft.id,
               CharacterDraft.status == 'approved',
               CharacterDraft.character_name == loaded_name,
               CharacterDraft.character_data == loaded)
        .values(character_data=json.dumps(data), updated_at=datetime.now(timezone.utc)))
    if result.rowcount != 1:
        return _refuse_stale_sheet(
            db_service.get_character(name), char_row,
            typed={'skill': skill, 'specialty': raw_specialty} if action == 'add' else None)
    db_service.stage_audit_row(
        staff_user=staff,
        action_type='staff_skill_specialty_edit',
        target=name,
        details=details,
    )
    db.session.commit()
    flash(details + '.', 'success')
    return redirect(url_for('roster.edit_sheet', name=name))


# One cap on what the Trade Among Equals form may carry: the longest Discipline
# name is far shorter, and nothing longer is looked up, echoed or logged.
_TRADE_PICK_MAX_INPUT = 64


@bp.route('/<name>/trade-among-equals-pick', methods=['POST'])
@require_staff
def set_trade_among_equals_pick(name):
    """Staff: record or clear the Trade Among Equals pick on the living sheet (#582).

    A character who buys Low Clan dot 4 with XP after approval has no pick on
    the sheet, so no in-clan price applies to the Discipline they meant (the
    owner's ruling on #528: staff record it). The pick is saved where the creator
    saves it (``loresheet_choices``), so every pricing path reads it. No XP is
    charged. Refused plainly, saving nothing, when the sheet is missing or
    unreadable, does not hold Low Clan dot 4, or the Discipline is not one Trade
    Among Equals can price in-clan for this sheet.

    The form names the sheet it was drawn from and a POST for any other is refused
    with a 409 (#644). The sheet is read, checked, and written by one UPDATE that also names the
    sheet that was read, so a save landing meanwhile is not overwritten; the audit
    row is staged in the same transaction. Log-only: the Sheets mirror carries no
    sheet JSON. Clearing returns the sheet to the older rule (the first eligible
    Discipline bought with Starting XP), which is what pricing did before a pick.
    """
    char_row = find_character(name)
    if not char_row:
        abort(404)
    back = redirect(url_for('roster.edit_sheet', name=name))

    draft = _approved_sheet(char_row)
    loaded = draft.character_data if draft else None
    loaded_name = draft.character_name if draft else None
    # The form must be drawn from the sheet as stored now (#644).
    if _sheet_is_stale(draft):
        return _refuse_stale_sheet(db_service.get_character(name), char_row)
    if not draft or not draft.character_data:
        flash('No living sheet exists for this character yet.', 'danger')
        return back
    try:
        data = json.loads(loaded)
    except (json.JSONDecodeError, TypeError, ValueError):
        data = None
    if not isinstance(data, dict):
        flash('Living sheet JSON is invalid; fix it in the editor first.', 'danger')
        return back

    action = request.form.get('action', '').strip()
    raw = request.form.get('discipline', '')
    if action not in ('set', 'clear') or len(raw) > _TRADE_PICK_MAX_INPUT:
        flash('Choose a Discipline to record, or clear the pick.', 'danger')
        return back
    discipline = ' '.join(raw.split()).lower()

    key, options = trade_among_equals_pick_options(data)
    if key is None:
        flash('The loresheet catalogue is unavailable on this deploy, so the pick cannot be '
              'checked. Nothing was saved.', 'danger')
        return back
    choices = data.get('loresheet_choices')
    if choices is not None and not isinstance(choices, dict):
        flash('The sheet\'s saved loresheet choices are not readable; fix them in the JSON editor '
              'first. Nothing was saved.', 'danger')
        return back
    choices = choices if isinstance(choices, dict) else {}
    held = trade_among_equals_pick(data, loose=True)
    if held is None:
        flash('This sheet does not hold Low Clan dot 4 (Trade Among Equals), so there is no pick '
              'to record. Nothing was saved.', 'danger')
        return back

    if action == 'clear':
        if key not in choices:
            flash('No Trade Among Equals pick is recorded on this sheet.', 'info')
            return back
        was = choices[key]
        del choices[key]
        details = f'Staff cleared the Trade Among Equals pick ({json.dumps(was)[:80]})'
    else:
        match = next(((i, n) for i, n in options if n == discipline), None)
        if match is None:
            if not options:
                flash('This character has no Discipline Trade Among Equals can price in-clan '
                      '(a Thin-blood, or every Low Clan Discipline is already in-clan). Nothing was saved.',
                      'danger')
            else:
                flash('Trade Among Equals can price only: ' + ', '.join(n.title() for _i, n in options)
                      + '. Nothing was saved.', 'danger')
            return back
        index, label = match
        if choices.get(key) == {'pick': index}:
            flash(f'{label.title()} is already the recorded Trade Among Equals pick.', 'info')
            return back
        was = json.dumps(choices[key])[:80] if key in choices else 'none recorded'
        choices[key] = {'pick': index}
        data['loresheet_choices'] = choices
        details = f'Staff recorded the Trade Among Equals pick as {label.title()} (was: {was})'

    if not choices and 'loresheet_choices' in data:
        del data['loresheet_choices']
    staff = get_staff_user()
    now = datetime.now(timezone.utc)
    # The first write takes the write lock; it matches only the sheet that was checked.
    try:
        result = db.session.execute(
            update(CharacterDraft)
            .where(CharacterDraft.id == draft.id,
                   CharacterDraft.status == 'approved',
                   CharacterDraft.character_name == loaded_name,
                   CharacterDraft.character_data == loaded)
            .values(character_data=json.dumps(data), updated_at=now)
        )
        if result.rowcount != 1:
            return _refuse_stale_sheet(db_service.get_character(name), char_row)
        db_service.stage_audit_row(
            staff_user=staff, action_type='staff_trade_among_equals_pick',
            target=char_row.character_name, details=details,
        )
        db.session.commit()
    except Exception as exc:
        try:
            db.session.rollback()
        except Exception:
            pass
        if commit_may_have_applied(exc):
            logger.error('staff_trade_among_equals_pick: commit outcome unknown', exc_info=True)
            flash('Could not confirm the pick was saved: the database did not answer. It may have '
                  'been saved; check the audit log and the sheet before trying again.', 'warning')
        else:
            logger.exception('staff_trade_among_equals_pick failed')
            flash('Could not save the pick; nothing was changed. Try again.', 'danger')
        return back
    flash(details + '.', 'success')
    return back
