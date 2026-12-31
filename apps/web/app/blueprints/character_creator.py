"""Character Creator — SPA serving routes, session auth, and draft CRUD API.

Serves the React character creator SPA at /player/new and /player/<name>/sheet.
Exposes /api/auth/me for session auth and /api/cc/* for draft management.
"""

import json
import logging
import os
from datetime import datetime, timedelta, timezone

from flask import Blueprint, jsonify, request, send_from_directory, session
from sqlalchemy import select, update

from app.auth import is_staff, require_login, require_character_owner, require_staff
from app.background_owners import nickname_problems
from app.cc_access import (
    closed_creation_path,
    require_character_creation,
    require_character_creation_or_staff,
    require_character_creation_page,
)
from app.cc_merit_detail import (
    detail_changes,
    detail_submit_problem,
    holds_detail_items,
    ingrained_consent_discipline,
    ingrained_submit_problem,
)
from app.cc_ceremonies import ceremony_prerequisite_submit_problem, holds_ceremony_prerequisite_problem
from app.cc_loresheet_bans import holds_banned_loresheet, loresheet_ban_submit_problem
from app.cc_loresheet_powers import holds_required_power_problem, required_power_submit_problem
from app.cc_merit_restrictions import holds_restriction_problems, restriction_submit_problem
from app.cc_mystic_of_the_void import holds_mystic_problem, mystic_submit_problem
from app.cc_coterie_plan import sanitise_character_data as sanitise_coterie_plan
from app.cc_sect import holds_sect_problem, sect_save_problem, sect_submit_problem
from app.cc_background_stories import (
    LORESHEET_CATALOG_UNAVAILABLE,
    loresheet_catalog_unavailable,
    loresheet_open_choices,
    missing_stories,
)
from app.cc_normalize import UNENCODABLE_TEXT_MESSAGE, scrub_unencodable_text, unencodable_text_problem
from app.cc_xp import compute_budget, compute_spent
from app.date_utils import parse_date_added
from app.db import CharacterDraft, DbCharacter, db
from app.db_service import DBService

logger = logging.getLogger(__name__)

bp = Blueprint('character_creator', __name__)

_STATIC_DIR = os.path.join(os.path.dirname(__file__), '..', 'static', 'character-app')

# CharacterDraft statuses used by the RoD sheet-import approval gate
# (player.import_sheet / cc_admin sheet-import review, Issue #292) — not
# character-creation drafts. Keep them out of this API entirely: they
# shouldn't show up in the player's draft switcher, and must not be
# deletable here or a player could silently remove their own pending
# review row and bypass the approval gate.
_SHEET_IMPORT_STATUSES = ('sheet_review', 'denied', 'superseded')

# The statuses a PUT may name in its optional `expected_status` condition: the
# creation-flow statuses only. Sheet-import rows never reach the editable check.
_DRAFT_STATUSES = ('draft', 'submitted', 'revision_requested', 'approved')

# Stable audit action type for a successful draft save (see cc_update_draft).
_DRAFT_SAVE_AUDIT = 'cc_draft_save'
_DRAFT_CREATE_AUDIT = 'cc_draft_create'
# A successful submit or resubmit (see cc_submit_draft).
_DRAFT_SUBMIT_AUDIT = 'cc_draft_submitted'


def _discord_id():
    return session.get('discord_id', '')


def _closed_path_response(path):
    return jsonify({
        'error': f'{path} character creation is not available right now. '
                 'Go back to Creation Path and choose Standard Ancilla.',
        'code': 'creation_path_closed',
    }), 422


def _unencodable_text_response(body):
    """A 400 when the request body holds text that cannot be stored (#555), else None.

    Refused rather than scrubbed: silently rewriting what a player typed would
    change the sheet behind their back. Covers every string and dict key in
    ``character_data`` and the name, before anything is written.
    """
    if not isinstance(body, dict):
        return None
    for field in ('character_name', 'character_data'):
        where = unencodable_text_problem(body.get(field))
        if where:
            where = field if where == 'value' else f'{field}: {where}'
            return jsonify({
                'error': UNENCODABLE_TEXT_MESSAGE.format(where=where),
                'code': 'unencodable_text',
            }), 400
    return None


def _draft_character_data(draft):
    """Parse character_data for the API, returning None rather than raising.

    A bare json.loads here meant one corrupt blob 500'd the player's own draft
    list, locking them out of every draft instead of just the broken one. The
    SPA already handles a null character_data (it treats the draft as empty and
    the player can start over), so degrading is strictly better than a 500.
    """
    if not draft.character_data:
        return None
    try:
        return json.loads(draft.character_data)
    except (json.JSONDecodeError, TypeError, ValueError):
        logger.warning(
            'CC: unparseable character_data on draft %s (%s)',
            draft.id, draft.character_name,
        )
        return None


def _draft_to_dict(draft):
    return {
        'id': draft.id,
        'player_discord_id': draft.player_discord_id,
        'character_name': draft.character_name,
        'name': draft.character_name,  # alias for Progeny sidebar compatibility
        'status': draft.status,
        'is_spc': draft.is_spc,
        'ticket_channel_id': draft.ticket_channel_id,
        'character_data': _draft_character_data(draft),
        'created_at': draft.created_at.isoformat() if draft.created_at else None,
        'updated_at': draft.updated_at.isoformat() if draft.updated_at else None,
        'submitted_at': draft.submitted_at.isoformat() if draft.submitted_at else None,
        'approved_at': draft.approved_at.isoformat() if draft.approved_at else None,
        'revision_notes': draft.revision_notes or '',
    }


# ---------------------------------------------------------------------------
# Auth endpoint
# ---------------------------------------------------------------------------

@bp.route('/api/auth/me')
def auth_me():
    """Return the current Discord session user for the character creator SPA."""
    discord_id = _discord_id()
    if not discord_id:
        return jsonify({'error': 'Unauthorized'}), 401
    discord_name = session.get('discord_name', '')
    return jsonify({
        'id': discord_id,
        'username': discord_name,
        'display_name': discord_name,
        'is_staff': is_staff(),
    })


# ---------------------------------------------------------------------------
# SPA routes
# ---------------------------------------------------------------------------

@bp.route('/player/new')
@require_login
@require_character_creation_page
def character_creator_new():
    """New character wizard — serves the React SPA."""
    return send_from_directory(_STATIC_DIR, 'index.html')


@bp.route('/player/<name>/sheet')
@require_character_owner
def character_creator_sheet(name):  # noqa: ARG001
    """Character sheet view/edit — serves the React SPA."""
    return send_from_directory(_STATIC_DIR, 'index.html')


@bp.route('/st/draft/<draft_id>')
@require_staff
def st_draft_edit(draft_id):  # noqa: ARG001
    """ST character editor — serves the React SPA at the /st/draft/:draftId route."""
    return send_from_directory(_STATIC_DIR, 'index.html')


# ---------------------------------------------------------------------------
# CC draft CRUD API
# ---------------------------------------------------------------------------

@bp.route('/api/cc/characters')
@require_login
def cc_list_drafts():
    """List the current player's character drafts."""
    drafts = (
        CharacterDraft.query
        .filter_by(player_discord_id=_discord_id())
        .filter(CharacterDraft.status.notin_(_SHEET_IMPORT_STATUSES))
        .order_by(CharacterDraft.created_at.desc())
        .all()
    )
    return jsonify([_draft_to_dict(d) for d in drafts])


@bp.route('/api/cc/characters', methods=['POST'])
@require_login
@require_character_creation
def cc_create_draft():
    """Create a new character draft."""
    discord_id = _discord_id()
    body = request.get_json() or {}
    refused = _unencodable_text_response(body)
    if refused:
        return refused
    # The SPA's first autosave is this POST, so the coterie pick (#429) is cleaned
    # here as on every later save.
    char_data = sanitise_coterie_plan(body.get('character_data'))
    draft = CharacterDraft(
        player_discord_id=discord_id,
        character_name=body.get('character_name') or '',
        character_data=json.dumps(char_data) if char_data is not None else None,
        is_spc=bool(body.get('is_spc', False)),
        ticket_channel_id=body.get('ticket_channel_id') or None,
    )
    db.session.add(draft)
    db.session.commit()
    _log_draft_create(draft)
    return jsonify(_draft_to_dict(draft)), 201


@bp.route('/api/cc/characters/<draft_id>')
@require_login
def cc_get_draft(draft_id):
    """Get a single draft. Staff can read any draft; players can only read their own."""
    draft = db.session.get(CharacterDraft, draft_id)
    if draft is None:
        return jsonify({'error': 'Not found'}), 404
    if draft.player_discord_id != _discord_id() and not is_staff():
        return jsonify({'error': 'Forbidden'}), 403
    return jsonify(_draft_to_dict(draft))


_EDITABLE_STATUSES = ('draft', 'submitted', 'revision_requested')


@bp.route('/api/cc/characters/<draft_id>', methods=['PUT'])
@require_login
@require_character_creation_or_staff
def cc_update_draft(draft_id):
    """Save (auto-save) a draft. Editable while awaiting or under ST review; locked once approved."""
    draft = db.session.get(CharacterDraft, draft_id)
    if draft is None:
        return jsonify({'error': 'Not found'}), 404
    if draft.player_discord_id != _discord_id() and not is_staff():
        return jsonify({'error': 'Forbidden'}), 403
    if draft.status not in _EDITABLE_STATUSES:
        return jsonify({'error': f'Cannot edit a draft with status: {draft.status}'}), 422

    body = request.get_json() or {}
    refused = _unencodable_text_response(body)
    if refused:
        return refused
    # The optional coterie pick (#429) never blocks a save: a malformed one is
    # normalised or dropped here, so the stored sheet only ever holds a clean one.
    if isinstance(body, dict) and 'character_data' in body:
        body['character_data'] = sanitise_coterie_plan(body['character_data'])

    # Optional precondition from the landing page's "Save and start new": write
    # only if the draft is still in the status the client just read. Absent, the
    # save is unconditioned exactly as before (autosave, and staff editing a
    # draft under review). Validated before anything is written.
    conditional = isinstance(body, dict) and 'expected_status' in body
    expected_status = body['expected_status'] if conditional else None
    if conditional and (not isinstance(expected_status, str)
                        or expected_status not in _DRAFT_STATUSES):
        return jsonify({
            'error': 'expected_status must be one of: ' + ', '.join(_DRAFT_STATUSES),
            'code': 'invalid_expected_status',
        }), 400

    # State-dependent rules below must describe the same state required by the
    # UPDATE. A future expectation must not make an unchecked later state
    # eligible (for example, an approval landing immediately before the write).
    # The SQL predicate still catches transitions after this initial check.
    if conditional and expected_status != draft.status:
        return _draft_status_conflict(draft.status)

    # Submit only checks a first submission, so a player must not be able to move
    # a draft onto a closed path once it is in review. One already on that path
    # was accepted before it closed and stays editable.
    if ('character_data' in body and draft.status != 'draft' and not is_staff()
            and not closed_creation_path(_draft_character_data(draft))):
        closed_path = closed_creation_path(body['character_data'])
        if closed_path:
            return _closed_path_response(closed_path)

    # Likewise Ingrained Discipline (#475): the submit check cannot cover a later
    # save, so a player's save to a draft in review must still qualify. Staff
    # (the staff draft editor) are not held to it; they may waive the limit.
    if 'character_data' in body and draft.status != 'draft' and not is_staff():
        ingrained = ingrained_submit_problem(body['character_data'])
        if ingrained:
            code, message = ingrained
            return jsonify({'error': message, 'code': code}), 422
        # Merits and flaws that need a detail (#482): a later save must not blank one.
        detail = detail_submit_problem(body['character_data'])
        if detail:
            return _missing_detail_response(detail)
        # Merits and flaws staff ban, or cap below what is on the sheet (#485): a
        # later save must not add one. Same check and message as submit.
        restricted = restriction_submit_problem(body['character_data'])
        if restricted:
            return _restricted_response(restricted)
        # Loresheets staff ban (#540): a later save must not add one, or keep one
        # held after the ban. Same check and message as submit.
        banned = loresheet_ban_submit_problem(body['character_data'])
        if banned:
            return _restricted_response(banned)
        # Mystic of the Void (#481): a later save must not leave its powers wrong
        # (a power since learned, the wrong number, a clan that may not take two dots).
        # Same check and message as submit.
        mystic = mystic_submit_problem(body['character_data'])
        if mystic:
            return _mystic_response(mystic)
        # Oblivion Ceremony prerequisites (#545): a later save must not add a
        # Ceremony no known power opens. Same check and message as submit.
        ceremony = ceremony_prerequisite_submit_problem(body['character_data'])
        if ceremony:
            return _restricted_response(ceremony)
        # A power a held loresheet dot requires (#478): a later save must not drop
        # it. Same check and message as submit.
        required_power = required_power_submit_problem(body['character_data'])
        if required_power:
            return _restricted_response(required_power)
        # The sect (#483): a later save must not clear it or put an unrecognised one
        # there. A draft that never had one (submitted before the creator asked) is
        # not locked out. Same message as submit.
        sect_problem = sect_save_problem(body['character_data'], _draft_character_data(draft))
        if sect_problem:
            return _sect_response(sect_problem)
        # Open loresheet choices (a pick that is missing, malformed, or no longer
        # qualifies, such as Trade Among Equals) are refused at submit; a later
        # save must not reopen them, or the draft is priced on a Discipline
        # nobody chose (#480). Same check and message as submit.
        incoming = body['character_data']
        open_choices = loresheet_open_choices(incoming) if isinstance(incoming, dict) else []
        if open_choices:
            return _open_choices_response(open_choices)

    # The write only lands if the status is still the one validated above (the
    # existing 409 otherwise). A save holding Ingrained Discipline, a merit or
    # flaw that needs a detail (#482), one that staff ban or cap (#485), a
    # loresheet staff ban (#540), Mystic of the Void with its powers wrong
    # (#481), a Ceremony whose prerequisite power is not known (#545), a power
    # a loresheet dot requires and the sheet lacks (#478), or no
    # recognised sect (#483), must be bound to it: the player
    # check above ran for that status, and a submit landing in between must
    # not leave an unchecked sheet submitted (#475). The same holds for a
    # save with an open loresheet choice (#480): a plain-draft autosave
    # skips that check, so a submit landing first must not leave it
    # submitted. Any other unconditioned save keeps tolerating a move
    # between the editable statuses (autosave racing a submit still lands,
    # as before); an approval is a conflict.
    incoming = body.get('character_data') if isinstance(body, dict) else None
    bind_to_loaded = (
        ingrained_consent_discipline(incoming) is not None
        or holds_detail_items(incoming)
        or holds_restriction_problems(incoming)
        or holds_banned_loresheet(incoming)
        or holds_mystic_problem(incoming)
        or holds_ceremony_prerequisite_problem(incoming)
        or holds_required_power_problem(incoming)
        or (isinstance(body, dict) and 'character_data' in body and holds_sect_problem(incoming))
        or (isinstance(incoming, dict) and bool(loresheet_open_choices(incoming))))
    # What a staff save changes in a detail (#531), read before the write.
    detail_diff = (detail_changes(_draft_character_data(draft), incoming)
                   if is_staff() and isinstance(body, dict) and 'character_data' in body else [])
    conflict = _save_draft_if_status(
        draft_id,
        expected_status if conditional else (draft.status if bind_to_loaded else _EDITABLE_STATUSES),
        body,
        audit=lambda status: _draft_save_audit(
            draft, status, body, conditional, expected_status, detail_diff))
    if conflict is not None:
        return conflict
    # The UPDATE bypassed the loaded object; re-read what was committed.
    db.session.refresh(draft)

    return jsonify(_draft_to_dict(draft))


def _missing_detail_response(problem):
    """The 422 for merits and flaws still lacking their detail, shared by submit and by saves to a draft in review."""
    code, message, problems = problem
    return jsonify({'error': message, 'code': code, 'missing': problems}), 422


def _restricted_response(problem):
    """The 422 for banned or over-cap merits and flaws (#485) and banned
    loresheets (#540) and Ceremonies missing a prerequisite (#545), shared by
    submit and by saves to a draft in review."""
    code, message, problems = problem
    return jsonify({'error': message, 'code': code, 'problems': problems}), 422


def _mystic_response(problem):
    """The 422 for Mystic of the Void with its powers wrong, shared by submit and by saves to a draft in review (#481)."""
    code, message, problems = problem
    return jsonify({'error': message, 'code': code, 'problems': problems}), 422


def _sect_response(problem):
    """The 422 for a missing or unrecognised sect, shared by submit and by saves to a draft in review (#483)."""
    code, message = problem
    return jsonify({'error': message, 'code': code}), 422


def _open_choices_response(open_choices):
    """The 422 for loresheet choices still to make, shared by submit and by saves to a draft in review."""
    return jsonify({
        'error': 'Some loresheet choices still need making: '
                 f'{"; ".join(open_choices)}. Make them where you took the loresheet, '
                 'then submit again.',
        'code': 'missing_loresheet_choices',
        'missing': open_choices,
    }), 422


def _save_draft_if_status(draft_id, expected_status, body, audit=None):
    """Apply a save only if the row still has `expected_status`; else a 409.

    One UPDATE whose WHERE clause carries the status, so the database decides
    and a submission landing after the caller's checks cannot be overwritten.
    The loaded ORM object is deliberately not touched first: a dirty object
    would flush a second, unconditional UPDATE. Returns None once the save is
    committed, or the 409 response (after rolling back) when no row matched.
    """
    values = {'updated_at': datetime.now(timezone.utc)}
    if 'character_name' in body:
        values['character_name'] = body['character_name'] or ''
    if 'character_data' in body:
        char_data = body['character_data']
        values['character_data'] = json.dumps(char_data) if char_data is not None else None

    result = db.session.execute(
        update(CharacterDraft)
        .where(
            CharacterDraft.id == draft_id,
            CharacterDraft.status.in_(expected_status)
            if isinstance(expected_status, (tuple, list, set, frozenset))
            else CharacterDraft.status == expected_status,
        )
        .values(**values)
        .execution_options(synchronize_session=False)
    )
    if result.rowcount == 1:
        # The audit row is staged in the same commit as the save, so both land
        # or neither does: a failing audit can no longer leave a committed save
        # behind an error response (#531, as the submit route does).
        try:
            if audit is not None:
                # `audit` is called with the status the row holds after our
                # UPDATE, read in this same transaction: an unconditioned save
                # may land after a draft -> submitted move, and the row must
                # say what was stored.
                stored = db.session.execute(
                    select(CharacterDraft.status).where(CharacterDraft.id == draft_id)
                ).scalar_one()
                DBService().stage_audit_row(**audit(stored))
            db.session.commit()
        except Exception:
            db.session.rollback()
            raise
        return None

    db.session.rollback()
    current = db.session.execute(
        select(CharacterDraft.status).where(CharacterDraft.id == draft_id)
    ).scalar_one_or_none()
    if current is None:
        return jsonify({'error': 'Not found'}), 404
    return _draft_status_conflict(current)


def _draft_status_conflict(current):
    """A rejected conditional save, with no write or audit entry."""
    return jsonify({
        'error': 'This draft changed status since it was loaded, so your save was '
                 'not applied; reload it.',
        'code': 'draft_status_conflict',
        'status': current,
    }), 409


def _draft_save_audit(draft, status, body, conditional, expected_status, detail_diff=()):
    """The audit row for one save, as ``stage_audit_row`` arguments. Never the
    character itself. Drafts have no Sheets representation, so there is no
    explicit mirror call; Sheets reconciliation copies audit rows from the
    database regardless. Text is scrubbed of lone surrogates (a legacy detail
    stored before they were refused, #555) so the insert cannot fail on it.
    """
    actor = session.get('discord_name') or _discord_id() or 'unknown'
    details = f'Saved character creation draft {draft.id}; status={status}'
    if conditional:
        details += f'; expected_status={expected_status}'
    if detail_diff:
        # A staff change to a merit or flaw's detail (a waived Ingrained
        # Discipline, #531): the details only, capped, never the sheet.
        details += '; detail changes: ' + '; '.join(detail_diff)[:500]
    name = (body.get('character_name') or '') if 'character_name' in body else draft.character_name
    return {
        'staff_user': scrub_unencodable_text(actor),
        'action_type': _DRAFT_SAVE_AUDIT,
        'target': scrub_unencodable_text(name or draft.id),
        'details': scrub_unencodable_text(details),
    }


def _log_draft_create(draft):
    """Audit a new draft, after its commit. Never the character itself.

    The create route had no audit entry (AGENTS.md: a touched write path gets
    one). Unlike a save (staged in the save's own commit) this is still a
    separate, log-only commit: drafts have no Sheets representation, and
    reconciliation copies audit rows regardless.
    """
    actor = session.get('discord_name') or _discord_id() or 'unknown'
    DBService().log_action(
        staff_user=actor,
        action_type=_DRAFT_CREATE_AUDIT,
        target=draft.character_name or draft.id,
        details=f'Created character creation draft {draft.id}; status={draft.status}',
    )


@bp.route('/api/cc/characters/<draft_id>', methods=['DELETE'])
@require_login
def cc_delete_draft(draft_id):
    """Player deletes their own draft. Only draft/revision_requested may be deleted."""
    draft = db.session.get(CharacterDraft, draft_id)
    if draft is None:
        return jsonify({'error': 'Not found'}), 404
    if draft.player_discord_id != _discord_id() and not is_staff():
        return jsonify({'error': 'Forbidden'}), 403
    if draft.status in ('submitted', 'approved', *_SHEET_IMPORT_STATUSES):
        return jsonify({'error': f'Cannot delete a draft with status: {draft.status}'}), 422
    db.session.delete(draft)
    db.session.commit()
    return '', 204


@bp.route('/api/cc/characters/<draft_id>/submit', methods=['POST'])
@require_login
@require_character_creation
def cc_submit_draft(draft_id):
    """Player submits a draft for ST review."""
    draft = db.session.get(CharacterDraft, draft_id)
    if draft is None:
        return jsonify({'error': 'Not found'}), 404
    if draft.player_discord_id != _discord_id():
        return jsonify({'error': 'Forbidden'}), 403
    if draft.status not in ('draft', 'revision_requested'):
        return jsonify({'error': f'Cannot submit a draft with status: {draft.status}'}), 422

    # The sheet every check below reads. The status change is bound to exactly
    # this text, so a save landing in between cannot leave a sheet nobody checked
    # submitted (#478: a concurrent save dropping Vicissitude).
    loaded_data = draft.character_data

    # First submissions only: a draft staff sent back for revision was accepted
    # into review on its path, so closing that path must not strand it.
    if draft.status == 'draft':
        closed_path = closed_creation_path(_draft_character_data(draft))
        if closed_path:
            return _closed_path_response(closed_path)

    # The wizard can jump straight to Submit past the Starting XP step, and going
    # back (a new clan, say) can raise the price of something already bought.
    char_data = _draft_character_data(draft)
    if isinstance(char_data, dict):
        over = compute_spent(char_data) - compute_budget(char_data)
        if over > 0:
            return jsonify({
                'error': f'You are {over} XP over your Starting XP budget. '
                         'Go back to Starting XP and undo something, then submit again.',
                'code': 'over_xp_budget',
            }), 422

    # Loresheets staff have banned (#540); the creator hides them, so this
    # catches an edited or stale draft. Held to it as above, a staff
    # member's own character included. Checked before the catalogue check
    # below, which refuses a pick the catalogue does not list: a banned id
    # spelled oddly is still a ban, and works without a readable catalogue.
    banned = loresheet_ban_submit_problem(char_data)
    if banned:
        return _restricted_response(banned)

    # What loresheet dots grant comes from the catalogue the build writes. If
    # this deploy's is missing or predates effects, the open-choice check below
    # would pass and approval would leave the grants off: refuse instead.
    if loresheet_catalog_unavailable(char_data):
        return jsonify({
            'error': f'{LORESHEET_CATALOG_UNAVAILABLE} Your draft is saved; ask staff, '
                     'and try submitting again later.',
            'code': 'loresheet_catalog_unavailable',
        }), 503

    # Loresheet dots that grant a choice ("three dots among Allies, Contacts
    # and Mentor") need it made, so staff and the roster know what was taken
    # (#479). The creator sends what is still open on every save.
    open_choices = loresheet_open_choices(char_data)
    if open_choices:
        return _open_choices_response(open_choices)

    # Backgrounds and flaws with a story prompt need a write-up (and Allies,
    # Contacts and Influence a sphere) before staff review them (#494).
    missing = missing_stories(char_data)
    if missing:
        return jsonify({
            'error': 'Some backgrounds and flaws still need their story: '
                     f'{", ".join(missing)}. Fill them in on the Background Stories step, '
                     'then submit again.',
            'code': 'missing_background_stories',
            'missing': missing,
        }), 422

    # A Haven, Mask, Ally and the like need a nickname, which what belongs to them names
    # (background_owners.py); the creator blocks the same.
    unnamed = nickname_problems(char_data)
    if unnamed:
        return jsonify({
            'error': f'{"; ".join(unnamed)}. Fill this in on the Background Stories step, '
                     'then submit again.',
            'code': 'missing_background_nicknames',
        }), 422

    # Ingrained Discipline needs a qualifying Discipline chosen (#475); the
    # creator checks the same, so this catches an edited or stale draft.
    ingrained = ingrained_submit_problem(char_data)
    if ingrained:
        code, message = ingrained
        return jsonify({'error': message, 'code': code}), 422

    # Merits and flaws that mean nothing without a detail (Folkloric Bane,
    # Grief Phobia, ...) need one (#482); the creator blocks the same.
    detail = detail_submit_problem(char_data)
    if detail:
        return _missing_detail_response(detail)

    # Merits and flaws staff have banned, or capped below what the sheet holds (#485);
    # the creator hides or limits the same, so this catches an edited or stale draft.
    # Anyone submitting is held to it, a staff member's own character included, like
    # the checks above; only staff *saves* (above) are exempt.
    restricted = restriction_submit_problem(char_data)
    if restricted:
        return _restricted_response(restricted)

    # Mystic of the Void needs its Oblivion powers chosen, and choosable (#481); the
    # creator blocks the same. Anyone submitting is held to it, staff included.
    mystic = mystic_submit_problem(char_data)
    if mystic:
        return _mystic_response(mystic)

    # Oblivion Ceremonies need a prerequisite power known, Mystic of the Void
    # picks included (#545); the creator blocks the same. Staff submitting are
    # held to it too.
    ceremony = ceremony_prerequisite_submit_problem(char_data)
    if ceremony:
        return _restricted_response(ceremony)

    # A power a held loresheet dot requires, Vicissitude for Descendant of Baron
    # Vollgirre 2 (#478); the creator blocks the same. Staff submitting are held
    # to it too. Which Oblivion powers Descendant of the Ankou 2 wants is not
    # checkable: the review page tells staff.
    required_power = required_power_submit_problem(char_data)
    if required_power:
        return _restricted_response(required_power)

    # The player's sect (#483). Autarkis is allowed here: staff decide at review.
    sect_problem = sect_submit_problem(char_data)
    if sect_problem:
        return _sect_response(sect_problem)

    # The submit had no audit entry (AGENTS.md: a touched write path gets one).
    # The row is staged in the same commit as the status change, so both land or
    # neither does; a refusal above returns before anything is staged. Log-only:
    # drafts have no Sheets representation, and reconciliation copies audit rows
    # from the database regardless.
    from_status = draft.status
    submitted_at = datetime.now(timezone.utc)
    try:
        # One UPDATE whose WHERE clause carries the status and the exact sheet that
        # was validated, so the database decides: a concurrent save that changed
        # either matches no row. The loaded object is not touched first (a dirty
        # object would flush a second, unconditional UPDATE).
        result = db.session.execute(
            update(CharacterDraft)
            .where(CharacterDraft.id == draft_id,
                   CharacterDraft.status == from_status,
                   CharacterDraft.character_data == loaded_data
                   if loaded_data is not None else CharacterDraft.character_data.is_(None))
            .values(status='submitted', submitted_at=submitted_at)
            .execution_options(synchronize_session=False)
        )
        if result.rowcount != 1:
            # Nothing is written and no audit row is staged.
            db.session.rollback()
            return jsonify({
                'error': 'This draft changed while it was being submitted, so it was not '
                         'submitted; reload it and submit again.',
                'code': 'draft_changed_during_submit',
            }), 409
        DBService().stage_audit_row(
            staff_user=session.get('discord_name') or _discord_id() or 'unknown',
            action_type=_DRAFT_SUBMIT_AUDIT,
            target=draft.character_name or draft.id,
            details=(f'Submitted character creation draft {draft.id}; '
                     f'status {from_status} -> submitted'),
        )
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise
    db.session.refresh(draft)
    return jsonify(_draft_to_dict(draft))


# ---------------------------------------------------------------------------
# Coteries a player may name at creation (#429)
# ---------------------------------------------------------------------------

@bp.route('/api/cc/coteries')
@require_login
def cc_known_coteries():
    """Names of the coteries any player could already know about, for the creator's
    optional "which coterie do you plan to join" pick.

    The same rule as the atlas (active, with a public Chronicle Wiki page), and
    names only: no ids, members, summaries or links. Anything else a player types
    is free text that staff match by eye.
    """
    from app.blueprints.atlas import _visible_coteries
    response = jsonify({'coteries': [c['name'] for c in _visible_coteries()]})
    response.headers['Cache-Control'] = 'private, no-store'
    response.headers['Vary'] = 'Cookie'
    return response


# ---------------------------------------------------------------------------
# Ancilla eligibility check
# ---------------------------------------------------------------------------

@bp.route('/api/cc/eligibility')
@require_login
def cc_eligibility():
    """Check if the player is eligible to create an Ancilla character.

    Eligibility requires at least one active roster character added to the game
    at least 60 days ago (2 months on-server requirement).  We use DbCharacter
    (the roster) rather than CharacterDraft because approval sets roster entries
    directly via the bot's /lasombra approve command.
    """
    discord_id = _discord_id()
    cutoff = (datetime.now(timezone.utc) - timedelta(days=60)).date()

    # date_added has two formats in the wild ('YYYYMMDD HH:MM:SS' from live
    # approvals, 'YYYY-MM-DD' from the one-time CSV migration) that don't
    # sort consistently against each other as raw strings — a prior version
    # of this check string-compared date_added directly against a
    # '%Y-%m-%d' cutoff, which silently failed for every live-approved
    # character regardless of actual age. See app/date_utils.py.
    candidates = [
        (c, parsed) for c in DbCharacter.query.filter_by(player_discord=discord_id, active=True).all()
        if (parsed := parse_date_added(c.date_added)) is not None and parsed <= cutoff
    ]
    oldest = min(candidates, key=lambda pair: pair[1], default=None)

    return jsonify({
        'eligible': oldest is not None,
        'earliest_approved_at': oldest[0].date_added if oldest else None,
    })
