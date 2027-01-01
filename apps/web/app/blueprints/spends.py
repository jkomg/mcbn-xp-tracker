"""XP spend request review and approval routes."""

import logging
from typing import NamedTuple
from datetime import datetime, timezone

from flask import (
    Blueprint, render_template, request, redirect, url_for, flash, abort
)
from app import db_service, restriction_check, sheets_sync
from app.auth import require_staff, get_staff_user
from app.cc_ingrained_powers import CATEGORY as INGRAINED_CATEGORY, ingrained_power_problem
from app.background_owners import spend_note, spend_owner_text
from app.cc_loresheet_spend_gives import spend_dot_gives
from app.cc_merit_restrictions import effective_rules as merit_rules
from app.coterie_donations import approval_blocker, claim_purchased_background
from app.db import db
from app.db_errors import commit_may_have_applied as _commit_may_have_applied
from app.db_service import ApprovalRefused, DenyRefused
from app.mystic_spend import is_mystic_spend
from app.spend_reversal import ACKNOWLEDGEMENT, ReversalDecision, ReversalNeedsDecision
from app.xp_rules import validate_spend_request
from app.character_sheet import (
    stage_character_patch, find_trait_sheet_match, subcategory_label_for_trait,
    character_has_specialty, spend_advantage_sheet_level, spend_staleness_problem, priced_spend_category,
    already_held_purchase, looks_request_problem,
    mystic_notes,
    mystic_request,
)

bp = Blueprint('spends', __name__)
bp.add_app_template_filter(spend_owner_text, 'spend_owner')
logger = logging.getLogger(__name__)

_APPROVAL_FAILED_MESSAGE = (
    'Not approved — something went wrong while saving, so nothing was changed and '
    'no XP was charged. The request is still pending; try again, and tell the '
    'developers if it keeps happening.'
)


def _validate(spend) -> dict:
    """Cost-validate a spend under the category it is priced in (#480): Trade
    Among Equals prices its one Discipline in-clan, so a request filed
    out-of-clan before the quote knew that is still checked at the in-clan price."""
    return validate_spend_request(
        category=priced_spend_category(spend.character_name, spend.spend_category, spend.trait_name),
        current_dots=spend.current_dots,
        new_dots=spend.new_dots,
        player_cost=spend.xp_cost,
    )


def _ingrained_blocker(spend) -> str | None:
    """Why an Ingrained Discipline power can't be approved now, or None.

    The submit checks are repeated, live, before XP is charged (#530): the flaw may
    have gone, or another request may have used the levels, while this one waited.
    This spend is left out of the running total so it does not count against itself.
    """
    if spend.spend_category != INGRAINED_CATEGORY:
        return None
    return ingrained_power_problem(
        spend.character_name, spend.trait_name, spend.power_name, spend.new_dots,
        exclude_row=spend.row_index, at_approval=True,
    )


def _power_note(spend) -> str:
    """`` [power]`` for an Ingrained Discipline spend, so the audit entry names the power, or
    `` (for Haven (Loft))`` for an advantage that says what it belongs to.

    Used in every audit text, the database entry and its Sheets mirror alike, so the
    two carry the same words (#530).
    """
    if spend.spend_category == INGRAINED_CATEGORY and spend.power_name:
        return f' [{spend.power_name[:100]}]'
    if spend.power_name and is_mystic_spend(spend.spend_category, spend.trait_name):
        return f' [{spend.power_name[:100]}]'
    return spend_note(spend.trait_name, spend.power_name) \
        if spend.spend_category == 'Advantage (Merit/Background)' else ''


def _days_waiting(timestamp: str) -> int:
    """Days since a spend was submitted, from the 'YYYYMMDD HH:MM:SS' UTC timestamp
    written by db_service._now_str()."""
    try:
        submitted = datetime.strptime(timestamp, '%Y%m%d %H:%M:%S').replace(tzinfo=timezone.utc)
    except (ValueError, TypeError):
        return 0
    return max(0, (datetime.now(timezone.utc) - submitted).days)


@bp.route('/')
@require_staff
def pending():
    """List all pending spend requests, enriched for the expandable-queue view."""
    spends = db_service.get_pending_spends()
    dashboard_data = {c['character_name'].lower(): c for c in db_service.get_dashboard_data()}
    by_row = {s.row_index: s for s in spends}
    rules = merit_rules()

    rows = []
    for spend in spends:
        validation = _validate(spend)
        char_data = dashboard_data.get(spend.character_name.lower())
        depends_on_spend = by_row.get(spend.depends_on) if spend.depends_on else None
        sheet_match = find_trait_sheet_match(
            spend.character_name, spend.spend_category, spend.trait_name, spend.power_name,
        )
        days = _days_waiting(spend.timestamp)
        rows.append({
            'spend': spend,
            'validation': validation,
            'available_xp': char_data['available_xp'] if char_data else 0,
            'depends_on_spend': depends_on_spend,
            'sheet_match': sheet_match,
            'days': days,
            # Distinguishes a Discipline power_name (e.g. "Auspex 3") from a
            # structured Advantage sub-category value (e.g. "Tremere") stored
            # in the same power_name field — see _SUBCATEGORY_ADVANTAGES.
            'power_name_label': subcategory_label_for_trait(
                spend.trait_name, spend.spend_category, spend.power_name),
            # What a Loresheet dot gives, for staff to add by hand (#648); None for any other spend.
            'loresheet_gives': spend_dot_gives(spend),
            'restriction_checks': restriction_check.spend_checks(
                spend.spend_category, spend.trait_name, *_close_names(sheet_match), rules=rules),
        })

    # Oldest-first, matching the design's "sorted oldest-first" note.
    rows.sort(key=lambda r: r['days'], reverse=True)
    return render_template('spends/pending.html', rows=rows, pending_count=len(rows))


@bp.route('/<int:row_id>')
@require_staff
def review(row_id):
    """Review a single spend request with cost validation."""
    spend = db_service.get_spend_by_row(row_id)
    if not spend:
        abort(404)

    # Validate the spend against V5 XP rules
    validation = _validate(spend)

    # Get character's available XP for context
    dashboard_data = db_service.get_dashboard_data()
    char_data = next(
        (c for c in dashboard_data
         if c['character_name'].lower() == spend.character_name.lower()),
        None,
    )
    available_xp = char_data['available_xp'] if char_data else 0

    # Dependency chain context
    depends_on_spend = db_service.get_spend_by_row(spend.depends_on) if spend.depends_on else None
    dependents = db_service.get_spend_dependents(spend.row_index)

    # Warn staff if the trait name doesn't exactly match an existing sheet
    # entry — e.g. "Status" submitted when the sheet has "Status (Tremere)" —
    # since approving as-is creates a stray duplicate instead of raising it.
    sheet_match = find_trait_sheet_match(
        spend.character_name, spend.spend_category, spend.trait_name, spend.power_name,
    )

    # Distinguishes a Discipline power_name (e.g. "Auspex 3") from a
    # structured Advantage sub-category value (e.g. "Tremere") stored in the
    # same power_name field — see _SUBCATEGORY_ADVANTAGES.
    power_name_label = subcategory_label_for_trait(
        spend.trait_name, spend.spend_category, spend.power_name)

    return render_template(
        'spends/review.html',
        spend=spend,
        validation=validation,
        available_xp=available_xp,
        depends_on_spend=depends_on_spend,
        dependents=dependents,
        sheet_match=sheet_match,
        power_name_label=power_name_label,
        loresheet_gives=spend_dot_gives(spend),
        mystic_notes=mystic_notes(spend),
        restriction_checks=restriction_check.spend_checks(
            spend.spend_category, spend.trait_name, *_close_names(sheet_match)),
    )


def _close_names(sheet_match) -> list[str]:
    """The names staff are offered in place of the one typed."""
    return [m['name'] for m in sheet_match['close_matches']] if sheet_match and not sheet_match['exact'] else []


class SpendApprovalFailed(Exception):
    """An approval aborted by an unexpected error; everything was rolled back."""


class SpendReversalFailed(Exception):
    """A reversal aborted by an unexpected error; everything was rolled back."""


_APPROVAL_UNKNOWN_MESSAGE = (
    'The approval may have been saved: the database did not confirm it. Reload the '
    'pending queue and the history before trying again.'
)

_REVERSAL_FAILED_MESSAGE = (
    'Not reversed — something went wrong while saving, so nothing was changed: the spend '
    'is still approved and no XP was restored. Try again, and tell the developers if it '
    'keeps happening.'
)

_REVERSAL_UNKNOWN_MESSAGE = (
    'The reversal may have been saved: the database did not confirm it. Reload the '
    'pending queue and the history before trying again.'
)


class _Problem(NamedTuple):
    """Why a spend cannot be approved: the wording for the single route and the bulk list."""
    single: str
    bulk: str


def _approval_problem(spend, verified_cost, *, bulk=False, corrected=False,
                      locked=False) -> tuple[_Problem | None, int | None]:
    """Every precondition for approving `spend`, from fresh reads: (problem or None, cost).

    ONE function, run twice (#577): before anything is written, for a friendly early
    refusal, and again inside the approval's transaction once its first write (the
    status-checked UPDATE) holds the write lock, so no check can pass on a read that
    another approval has since invalidated. A guard added to the approval flow goes
    here and nowhere else. `locked` is that second run: the row is then already
    Approved, so its cost is already counted in the XP read. Bulk passes verified_cost=None to
    derive the price (the validated cost); the locked run passes the price it used and
    refuses if the cost has changed since.
    """
    name = spend.character_name
    if corrected and spend.spend_category == 'Advantage (Merit/Background)':
        # The corrected name must refer to a trait currently at spend.current_dots —
        # otherwise this spend's submitted dot range (and the XP cost derived from it)
        # no longer describes the entry being patched (a level-3 "Retainer (Bob)" chosen
        # for a 1→2 spend would be silently lowered). Looked up the way _apply_patch
        # resolves the name (case-insensitive, backgrounds and merits).
        matched_level = spend_advantage_sheet_level(spend)
        if matched_level is not None and matched_level != spend.current_dots:
            msg = (
                f'Cannot approve — "{spend.trait_name}" is currently at '
                f'{matched_level} dots on the sheet, not '
                f'{spend.current_dots}. Correct the submitted dot range or '
                'choose the right match.'
            )
            return _Problem(msg, 'sheet level changed'), verified_cost

    if spend.depends_on:
        parent = db_service.get_spend_by_row(spend.depends_on)
        if not parent or parent.status.lower() != 'approved':
            return _Problem(
                f'{name} / {spend.trait_name} depends on another '
                'spend request that has not been approved yet.',
                'dependency not yet approved',
            ), verified_cost

    looks = looks_request_problem(name, spend.spend_category, spend.trait_name, spend.current_dots, spend.new_dots)
    if looks:
        return _Problem(f'Cannot approve — {looks}. Deny it and ask the player to submit a new one.', looks), verified_cost

    # A request made from a rating the sheet no longer holds would overwrite later
    # progress and charge for the wrong step (the same trait approved in between).
    stale = spend_staleness_problem(spend)
    if stale:
        return _Problem(f'Cannot approve — {stale}.', 'out of date: ' + stale.split(': ', 1)[0]), verified_cost

    validation = _validate(spend)
    if not validation.get('valid', False):
        return _Problem(
            f'Cannot approve — {validation.get("message") or "this spend failed cost validation"}.',
            '',
        ), verified_cost
    if bulk:
        if verified_cost is None:
            verified_cost = validation['correct_cost']
        elif verified_cost != validation['correct_cost']:
            return _Problem(
                'Cannot approve — its price changed while it was being approved.',
                'price changed',
            ), verified_cost

    # The clan, the number of powers and whether each can still be chosen, as at creation:
    # the sheet may have changed since the request was made.
    _trait, _powers, mystic = mystic_request(name, spend.spend_category, spend.trait_name, spend.power_name,
                                             spend.current_dots, spend.new_dots, approving=True)
    if mystic:
        return _Problem(f'Cannot approve — {mystic}. If it cannot go ahead, deny it so the player can choose again.',
                        mystic), verified_cost

    # A Discipline power, ritual or formula, or loresheet dot the sheet already holds is
    # never bought twice (#590, owner ruling on #528 Q23). Read live, like the specialty
    # check below: two pending requests for one item both pass submit, so the second
    # approval is refused once the first has patched the sheet, here and again under the
    # lock. Placed before the XP check so staff see "deny it", not "wait for more XP".
    held = already_held_purchase(spend)
    if held:
        return _Problem(
            f'Cannot approve — {name} already has {held} on the sheet. Buying it again '
            f'would charge XP for something already held, so deny this request instead.',
            f'repeat purchase — the sheet already has {held}',
        ), verified_cost

    # Not skipped under the lock: the approving row is then already counted, so the same
    # fresh read answers whether the XP still covers it (available stays >= 0).
    available_xp = db_service.get_xp_totals(name)['available_xp']
    before_this = available_xp + verified_cost if locked else available_xp
    if verified_cost > before_this:
        return _Problem(
            f'Cannot approve — insufficient XP. {name} has '
            f'{before_this} XP available, this costs {verified_cost} XP.',
            f'insufficient XP: has {before_this}, needs {verified_cost}',
        ), verified_cost

    # Two identical Skill Specialty requests can both pass submit_spend's duplicate
    # check before either is approved (neither sheet has the specialty yet), so this is
    # re-read live; the patch would otherwise no-op while the XP is charged.
    if (
        spend.spend_category == 'Skill Specialty'
        and character_has_specialty(name, spend.trait_name, spend.power_name)
    ):
        return _Problem(
            f'Cannot approve — {name} already has a '
            f'"{spend.power_name}" specialty in {spend.trait_name}. '
            'This looks like a duplicate of an already-approved request.',
            f'duplicate "{spend.power_name}" specialty — already approved elsewhere',
        ), verified_cost

    # A purchase of an orphaned coterie background has to be able to complete at the
    # price it was offered at, and an Ingrained Discipline power has to fit its limits.
    blocked = approval_blocker(spend) or _ingrained_blocker(spend)
    if blocked:
        return _Problem(f'Cannot approve — {blocked.rstrip(".")}.', blocked), verified_cost
    return None, verified_cost


# Added to the audit entry, which the player reads in the changelog.
NOT_PATCHED_NOTE = '\nThe sheet was not changed by this approval.'


def _approve_in_one_commit(row_id, verified_cost, staff, notes, trait_name, audit_details_for,
                           *, bulk=False):
    """Approve a spend, patch the sheet and write the audit row in ONE commit (#577).

    Order: (1) the status-checked UPDATE takes the write lock (on Turso it opens
    BEGIN IMMEDIATE) and, still under it, available XP is re-read; (2) the spend is
    re-loaded and EVERY precondition is re-run against fresh reads (_approval_problem,
    locked=True), so nothing decided before the lock can be stale; (3) the sheet patch
    (CharacterDraft.character_data is this app's own database; Google Sheets is only a
    mirror queued after the commit), a coterie background transfer and the audit entry
    are staged; (4) one commit. XP is derived from approved spend rows, so any refusal
    or failure before the commit leaves the request Pending and charges nothing.

    Returns (spend as re-read under the lock, whether the sheet was patched; False means
    nothing to change and the approval stands). Raises ApprovalRefused (a ValueError,
    message for staff) when a precondition fails, SpendApprovalFailed for any other
    error: both after rolling back. If the COMMIT itself fails in a way that may have
    reached the database (a lost Turso reply) the outcome is unknown: this flashes a
    warning, does NOT claim nothing was charged, and re-raises so the app's error
    handler logs and alerts. The session is rolled back in every case.
    """
    name = None
    try:
        db_service.approve_spend(row_id, verified_cost, staff, notes, trait_name=trait_name,
                                 commit=False)
    except ValueError:
        db.session.rollback()
        raise
    except Exception as exc:
        db.session.rollback()
        logger.exception('spend approval aborted for row %s', row_id)
        raise SpendApprovalFailed(str(exc)) from exc
    try:
        spend = db_service.get_spend_by_row(row_id)
        name = f'{spend.character_name} / {spend.trait_name}'
        problem, _cost = _approval_problem(
            spend, verified_cost, bulk=bulk, corrected=trait_name is not None, locked=True)
        if problem:
            raise ApprovalRefused(problem.single, problem)
        sheet_patched = stage_character_patch(spend)
        # claim_purchased_background returns None without a failure ONLY for a spend with
        # no purchased_background_id; for a purchase it means the transfer is impossible.
        claimed = claim_purchased_background(spend)
        if spend.purchased_background_id and claimed is None:
            raise ApprovalRefused(
                f'Cannot approve — {spend.trait_name} can no longer be handed to '
                f'{spend.character_name} (its donor may be back in play, or the character '
                f'already has it). Nothing was charged.'
            )
        db_service.stage_audit_row(
            staff_user=staff, action_type='approve_spend',
            target=spend.character_name,
            details=audit_details_for(spend) + ('' if sheet_patched else NOT_PATCHED_NOTE),
        )
    except ApprovalRefused:
        db.session.rollback()
        raise
    except Exception as exc:
        db.session.rollback()
        logger.exception('spend approval aborted for %s', name or row_id)
        raise SpendApprovalFailed(str(exc)) from exc
    _commit_staged('approval', name, _APPROVAL_UNKNOWN_MESSAGE, SpendApprovalFailed)
    return spend, sheet_patched


def _commit_staged(what, name, unknown_message, failed):
    """The one commit of an approval or a reversal.

    A commit that failed cleanly raises `failed`. One that may have reached the
    database (a lost Turso reply) has an unknown outcome: flash `unknown_message` and
    re-raise, so the app's error handler logs and alerts. Rolls back either way.
    """
    try:
        db.session.commit()
    except Exception as exc:
        try:
            db.session.rollback()
        except Exception:
            pass
        if _commit_may_have_applied(exc):
            logger.error('spend %s for %s: commit outcome unknown', what, name, exc_info=True)
            flash(unknown_message, 'warning')
            raise
        logger.exception('spend %s aborted for %s', what, name)
        raise failed(str(exc)) from exc


def _reverse_in_one_commit(row_id, staff, notes, decision=None):
    """Reverse a spend, undo its sheet patch and write the audit row in ONE commit (#589).

    Returns DBService.reverse_spend's result. Raises ReversalNeedsDecision when staff have
    to agree to what it affects first, ValueError (message for staff)
    when the reversal is refused and SpendReversalFailed for any other error, both
    after rolling back: the spend is then still Approved, its XP still charged and the
    sheet untouched. See _commit_staged for a commit whose outcome is unknown.
    """
    def audit_details_for(spend):
        return (
            f'Reversed spend: {spend.trait_name}{_power_note(spend)} '
            f'({spend.current_dots}→{spend.new_dots}), restoring {spend.verified_cost} XP. '
            f'Originally approved by {spend.reviewed_by or "unknown"}. {notes}'
        ).strip()

    try:
        result = db_service.reverse_spend(row_id, staff, audit_details_for, notes, decision)
    except (ValueError, ReversalNeedsDecision):
        db.session.rollback()
        raise
    except Exception as exc:
        db.session.rollback()
        logger.exception('spend reversal aborted for row %s', row_id)
        raise SpendReversalFailed(str(exc)) from exc
    _commit_staged('reversal', f'row {row_id}', _REVERSAL_UNKNOWN_MESSAGE, SpendReversalFailed)
    return result


@bp.route('/<int:row_id>/approve', methods=['POST'])
@require_staff
def approve(row_id):
    """Approve a spend request."""
    spend = db_service.get_spend_by_row(row_id)
    if not spend:
        abort(404)

    if spend.status.lower() == 'approved':
        flash('This spend request has already been approved.', 'warning')
        return redirect(url_for('spends.pending'))

    # Staff can correct the trait name at approval time — e.g. resolving a
    # "close match" warning (submitted as "Retainer" when the sheet already
    # has "Retainer (Mortal Steve)") without needing to hand-edit the
    # character's JSON afterward. Applied immediately so every downstream
    # check/log/sync below (duplicate-specialty check, patch, audit log,
    # Sheets mirror, flash message) sees the corrected name consistently.
    original_trait_name = spend.trait_name
    corrected_trait_name = request.form.get('trait_name', '').strip()[:100]
    if corrected_trait_name and corrected_trait_name != spend.trait_name:
        spend.trait_name = corrected_trait_name
    else:
        corrected_trait_name = None  # signal to approve_spend: no rename needed

    try:
        verified_cost = int(request.form.get('verified_cost', 0))
    except (TypeError, ValueError):
        flash('Verified cost must be a whole number.', 'danger')
        return redirect(url_for('spends.review', row_id=row_id))
    if verified_cost < 0 or verified_cost > 200:
        flash('Verified cost must be between 0 and 200.', 'danger')
        return redirect(url_for('spends.review', row_id=row_id))

    # Every precondition (corrected name's level, dependency queue order, cost validity,
    # XP, duplicate specialty, repeat purchase, coterie purchase and Ingrained limits) is one function,
    # run here for a friendly early refusal and AGAIN inside the approval's transaction
    # once it holds the write lock, so none can pass on a read gone stale (#577).
    problem, _cost = _approval_problem(spend, verified_cost, corrected=corrected_trait_name is not None)
    if problem:
        flash(problem.single, 'danger')
        return redirect(url_for('spends.review', row_id=row_id))

    checks = restriction_check.spend_checks(spend.spend_category, spend.trait_name)
    unchecked = restriction_check.refusal(checks, request.form)
    if unchecked:
        flash(unchecked, 'danger')
        return redirect(url_for('spends.review', row_id=row_id))
    if not checks and request.form.get(restriction_check.FIELD) == '1':
        # Ticked for a name that was offered and not chosen: the tick is still on record.
        checks = [{'name': spend.trait_name}]
    checked = f'{restriction_check.note(checks)}. ' if checks else ''

    notes = request.form.get('notes', '')[:1000]
    staff = get_staff_user()

    rename_note = f' (renamed from "{original_trait_name}" to resolve a close-match warning)' if corrected_trait_name else ''
    try:
        spend, sheet_patched = _approve_in_one_commit(
            row_id, verified_cost, staff, notes, corrected_trait_name,
            lambda locked: (
                f'Approved spend: {locked.trait_name}{rename_note}{_power_note(locked)} '
                f'({locked.current_dots}→{locked.new_dots}) '
                f'for {verified_cost} XP. {checked}{notes}'
            ).strip(),
        )
    except ValueError as exc:
        # Refused under the write lock (another approval got there first, the XP is
        # gone, a guard no longer holds) or an Ingrained Discipline limit (#530).
        # Nothing was written, so no XP is charged and the sheet is untouched.
        flash(str(exc), 'danger')
        return redirect(url_for('spends.review', row_id=row_id))
    except SpendApprovalFailed:
        flash(_APPROVAL_FAILED_MESSAGE, 'danger')
        return redirect(url_for('spends.review', row_id=row_id))
    # What a Loresheet dot gives is read now, straight after the commit, as bulk_approve does:
    # the sheet holds this dot and no later one, so a once-per-loresheet grant is not shown as
    # already held (#648).
    gives = spend_dot_gives(spend)
    # Committed: only now is the Sheets mirror queued.
    if sheets_sync:
        sheets_sync.sync_approve_spend(
            character_name=spend.character_name,
            trait_name=spend.trait_name,
            spend_category=spend.spend_category,
            current_dots=spend.current_dots,
            new_dots=spend.new_dots,
            verified_cost=verified_cost,
            reviewer=staff,
            notes=notes,
            original_trait_name=original_trait_name,
        )
        sheets_sync.sync_log_action(
            staff_user=staff,
            action_type='approve_spend',
            target=spend.character_name,
            details=(
                f'Approved spend: {spend.trait_name}{_power_note(spend)} '
                f'({spend.current_dots}→{spend.new_dots}) '
                f'for {verified_cost} XP. {checked}{notes}'
            ).strip() + ('' if sheet_patched else NOT_PATCHED_NOTE),
        )

    flash(
        f'Approved {spend.trait_name} spend for {spend.character_name} '
        f'({verified_cost} XP).',
        'success',
    )
    if not sheet_patched:
        # The approval stands (XP is charged); only the sheet write found nothing
        # to change, so staff have to look.
        flash(_sheet_not_patched_warning(spend), 'warning')
    if gives is not None:
        # The page bulk approval shows, not a flash message: one full rendering of what the
        # dot gives everywhere, so no shortened version can leave a rule out (#648). It is the
        # response to the POST, so the flashes above are shown by this render. A browser
        # refresh re-posts the approval and is refused at the top as already approved.
        return render_template(
            'spends/bulk_results.html', single=True,
            reports=[{'character_name': spend.character_name, 'row_id': spend.row_index,
                      'gives': gives}],
        )
    return redirect(url_for('spends.pending'))


@bp.route('/<int:row_id>/deny', methods=['POST'])
@require_staff
def deny(row_id):
    """Deny a spend request."""
    spend = db_service.get_spend_by_row(row_id)
    if not spend:
        abort(404)

    notes = request.form.get('notes', '')[:1000]
    staff = get_staff_user()

    try:
        # Refused unless the spend is still Pending, decided by the write itself (#650):
        # nothing is changed, logged or mirrored for a refused Deny.
        db_service.deny_spend(row_id, staff, notes)
    except DenyRefused as exc:
        flash(str(exc), 'warning')
        return redirect(url_for('spends.review', row_id=row_id))
    except ValueError:
        abort(404)      # the spend was deleted since it was read
    db_service.log_action(
        staff_user=staff,
        action_type='deny_spend',
        target=spend.character_name,
        details=(
            f'Denied spend: {spend.trait_name}{_power_note(spend)} '
            f'({spend.current_dots}→{spend.new_dots}). {notes}'
        ).strip(),
    )
    if sheets_sync:
        sheets_sync.sync_deny_spend(
            character_name=spend.character_name,
            trait_name=spend.trait_name,
            spend_category=spend.spend_category,
            current_dots=spend.current_dots,
            new_dots=spend.new_dots,
            reviewer=staff,
            notes=notes,
        )
        sheets_sync.sync_log_action(
            staff_user=staff,
            action_type='deny_spend',
            target=spend.character_name,
            details=(
                f'Denied spend: {spend.trait_name}{_power_note(spend)} '
                f'({spend.current_dots}→{spend.new_dots}). {notes}'
            ).strip(),
        )

    flash(f'Denied spend for {spend.character_name}.', 'warning')
    return redirect(url_for('spends.pending'))


def _sheet_not_patched_warning(spend) -> str:
    return (
        f'Approved {spend.trait_name} spend for {spend.character_name}, but the character '
        f'sheet was not updated (no matching sheet entry, or the sheet could not be '
        f'patched). Please check {spend.character_name}\'s sheet manually.'
    )


# Where a reversal was started: what its form posts as `back`, and the page that is.
_BACK_TO = {'sheet': ('roster.edit_sheet', 'Edit Sheet'), 'audit': ('roster.xp_audit', 'XP Audit')}


def _reversal_origin(spend) -> tuple[str, str, str]:
    """(`back`, its address, its name) of the page to return to; Spend History unless another
    was named."""
    back = request.form.get('back', '')
    if back in _BACK_TO:
        endpoint, label = _BACK_TO[back]
        return back, url_for(endpoint, name=spend.character_name), label
    return '', url_for('spends.history'), 'Spend History'


@bp.route('/<int:row_id>/reverse', methods=['POST'])
@require_staff
def reverse(row_id):
    """Reverse an approved spend request back to Pending, restoring its XP.

    Where that affects anything else, the first POST changes nothing and shows the confirm
    page (spends/reverse_confirm.html), whose form posts the answers back here.
    """
    spend = db_service.get_spend_by_row(row_id)
    if not spend:
        abort(404)

    form = request.form
    back, back_url, back_label = _reversal_origin(spend)
    notes = form.get('notes', '')[:1000]
    staff = get_staff_user()
    decision = ReversalDecision(
        fingerprint=form.get('fingerprint', ''), acknowledged=form.get('acknowledge') == 'yes',
        linked=form.get('linked', ''), also=tuple(form.getlist('also')), missing=form.get('missing', ''),
        entry=form.get('entry', ''))

    try:
        result = _reverse_in_one_commit(row_id, staff, notes, decision)
    except ReversalNeedsDecision as needed:
        return render_template(
            'spends/reverse_confirm.html', plan=needed.plan, spend=needed.plan.spend,
            problem=needed.problem, notes=notes, decision=decision, acknowledgement=ACKNOWLEDGEMENT,
            back=back, back_url=back_url, back_label=back_label)
    except ValueError as e:
        flash(str(e), 'danger')
        return redirect(back_url)
    except SpendReversalFailed:
        flash(_REVERSAL_FAILED_MESSAGE, 'danger')
        return redirect(back_url)

    # Committed: only now is the Sheets mirror queued.
    spend = result['spend']
    if sheets_sync:
        sheets_sync.sync_reverse_spend(
            character_name=spend.character_name,
            trait_name=spend.trait_name,
            spend_category=spend.spend_category,
            current_dots=spend.current_dots,
            new_dots=spend.new_dots,
            notes=notes,
        )
        sheets_sync.sync_log_action(
            staff_user=staff,
            action_type='reverse_spend',
            target=spend.character_name,
            details=result['audit_details'],
        )

    plan = result['plan']
    if result['sheet_reverted']:
        flash(
            f'Reversed {spend.trait_name} spend for {spend.character_name} — '
            f'XP restored, character sheet rolled back, and it is back in the pending queue.',
            'success',
        )
        if plan.sheet.moved and plan.sheet.left != spend.current_dots:
            flash(
                f'The sheet now has {plan.sheet.change}, so the request back in the queue is out '
                f'of date. Deny it, and have the player send a new one if they still want the dot.',
                'warning',
            )
    else:
        flash(
            f'Refunded {spend.trait_name} for {spend.character_name} — XP restored and it is '
            f'back in the pending queue. The character sheet was not changed.',
            'warning',
        )
    if plan.notes:
        flash('Check by hand: ' + ' '.join(plan.notes), 'warning')
    if spend.purchased_background_id:
        flash(
            f'This spend bought {spend.trait_name} from '
            f'{spend.coterie_name or "a coterie"} after its donor left play. '
            f'Reversing it restores the XP but leaves the background with '
            f'{spend.character_name} — hand it back to the coterie manually if '
            f'it should go back on offer.',
            'warning',
        )
    elif spend.coterie_id:
        flash(
            f'This spend was a coterie XP donation to {spend.coterie_name or "a coterie"} — '
            f'reversing it does not undo the coterie donation. Please check the coterie\'s '
            f'domain/pool state manually.',
            'warning',
        )
    return redirect(back_url)


@bp.route('/bulk-approve', methods=['POST'])
@require_staff
def bulk_approve():
    """Approve multiple spend requests at once using validated XP costs."""
    row_ids_raw = request.form.getlist('spend_ids')
    if not row_ids_raw:
        flash('No spend requests selected.', 'warning')
        return redirect(url_for('spends.pending'))

    row_ids = []
    for raw in row_ids_raw:
        try:
            row_ids.append(int(raw))
        except (ValueError, TypeError):
            pass
    # Oldest request first, whatever order the form posted them in: where Ingrained
    # Discipline requests together ask for more than three levels, the earlier one
    # is approved and the one that would exceed is the one refused (#530).
    row_ids.sort()

    staff = get_staff_user()
    approved_count = 0
    skipped = []
    unpatched = []
    failed = []
    loresheet_reports = []

    for row_id in row_ids:
        spend = db_service.get_spend_by_row(row_id)
        if not spend or spend.status.lower() != 'pending':
            continue

        label = f'{spend.character_name} / {spend.trait_name}'
        # The same preconditions as the single route, from the one function, run again
        # under the write lock inside _approve_in_one_commit (#577).
        problem, verified_cost = _approval_problem(spend, None, bulk=True)
        if problem:
            skipped.append(f'{label} ({problem.bulk})' if problem.bulk else label)
            continue

        # The tick is given on the request's own page, one request at a time.
        if restriction_check.spend_checks(spend.spend_category, spend.trait_name):
            skipped.append(f'{label} (needs its restrictions checked)')
            continue

        try:
            spend, sheet_patched = _approve_in_one_commit(
                row_id, verified_cost, staff, '', None,
                lambda locked: (
                    f'Bulk approved spend: {locked.trait_name}{_power_note(locked)} '
                    f'({locked.current_dots}→{locked.new_dots}) '
                    f'for {verified_cost} XP'
                ),
                bulk=True,
            )
        except ValueError as exc:
            reason = exc.problem.bulk if getattr(exc, 'problem', None) else str(exc)
            skipped.append(f'{label} ({reason})' if reason else label)
            continue
        except SpendApprovalFailed:
            failed.append(label)
            continue
        if not sheet_patched:
            unpatched.append(label)
        # What a Loresheet dot gives is read now, with only the dots approved so far on the
        # sheet: read after the whole batch, every dot would see the others as already held and
        # a once-per-loresheet grant would be shown for none of them (#648).
        gives = spend_dot_gives(spend)
        if gives is not None:
            loresheet_reports.append({'character_name': spend.character_name,
                                      'row_id': spend.row_index, 'gives': gives})
        if sheets_sync:
            sheets_sync.sync_approve_spend(
                character_name=spend.character_name,
                trait_name=spend.trait_name,
                spend_category=spend.spend_category,
                current_dots=spend.current_dots,
                new_dots=spend.new_dots,
                verified_cost=verified_cost,
                reviewer=staff,
                notes='',
            )
            sheets_sync.sync_log_action(
                staff_user=staff,
                action_type='approve_spend',
                target=spend.character_name,
                details=(
                    f'Bulk approved spend: {spend.trait_name}{_power_note(spend)} '
                    f'({spend.current_dots}→{spend.new_dots}) '
                    f'for {verified_cost} XP'
                ) + ('' if sheet_patched else NOT_PATCHED_NOTE),
            )
        approved_count += 1

    if approved_count:
        flash(f'Approved {approved_count} spend request{"s" if approved_count != 1 else ""}.', 'success')
    if loresheet_reports:
        flash(f'{len(loresheet_reports)} Loresheet dot{"s" if len(loresheet_reports) != 1 else ""} '
              f'approved: the site adds none of what they give, so add it by hand (listed below).',
              'warning')
    if unpatched:
        flash(
            f'Approved, but the character sheet was not updated for {len(unpatched)} '
            f'spend{"s" if len(unpatched) != 1 else ""} (no matching sheet entry, or the sheet '
            f'could not be patched). Please check the sheet manually: '
            + ', '.join(unpatched),
            'warning',
        )
    if failed:
        flash(
            f'{len(failed)} spend{"s were" if len(failed) != 1 else " was"} NOT approved because '
            f'something went wrong while saving; nothing was charged and '
            f'{"they are" if len(failed) != 1 else "it is"} still pending, so try again: '
            + ', '.join(failed),
            'danger',
        )
    if skipped:
        flash(
            f'Skipped {len(skipped)} spend{"s" if len(skipped) != 1 else ""} with '
            f'cost validation issues (review individually): '
            + ', '.join(skipped),
            'warning',
        )

    if loresheet_reports:
        # The response to the POST, not a redirect: the flashes above are shown by this very
        # render, so none reaches the session cookie, which cannot hold a reminder per row.
        # A browser refresh re-posts the same ids; every row is Approved by then, so it is
        # skipped above and nothing is approved or charged twice (it redirects, as no row is new).
        return render_template('spends/bulk_results.html', reports=loresheet_reports)
    return redirect(url_for('spends.pending'))


@bp.route('/history')
@require_staff
def history():
    """View reviewed spend requests (approved/denied), most recent first."""
    reviewed = [s for s in db_service.get_all_spends() if s.status.lower() != 'pending']
    reviewed.sort(key=lambda s: s.review_date, reverse=True)
    return render_template('spends/history.html', spends=reviewed)
