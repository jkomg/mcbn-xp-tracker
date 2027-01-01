"""Character Creator admin routes.

Provides:
  GET  /api/cc/restrictions               — public; used by SPA to filter banned loresheets and limit merits/flaws
  GET  /cc-admin/drafts                   — staff UI: list submitted drafts
  GET  /cc-admin/drafts/<id>              — staff UI: review a single draft
  POST /cc-admin/drafts/<id>/approve      — staff: approve a draft
  POST /cc-admin/drafts/<id>/request-revision — staff: send draft back for revision
  GET  /cc-admin/sheet-imports            — staff UI: list pending RoD sheet imports
  GET  /cc-admin/sheet-imports/<id>       — staff UI: review a sheet import vs. current sheet
  POST /cc-admin/sheet-imports/<id>/detail — staff: set merit/flaw details on an import (#532)
  POST /cc-admin/sheet-imports/<id>/approve — staff: approve a sheet import
  POST /cc-admin/sheet-imports/<id>/deny  — staff: deny a sheet import
  GET  /cc-admin/merit-restrictions       — staff UI: merit/flaw bans, caps and flags (#485)
  POST /cc-admin/merit-restrictions/set   — staff: set an item's restriction
  POST /cc-admin/merit-restrictions/reset — staff: drop an item's staff rows (a default returns)
  GET  /cc-admin/loresheets               — staff UI: view/manage loresheet bans
  POST /cc-admin/loresheets/<id>/ban      — staff: ban a loresheet (audited: cc_loresheet_restriction_set)
  POST /cc-admin/loresheets/<id>/unban    — staff: lift a loresheet ban (audited: cc_loresheet_restriction_removed)
"""

import hashlib
import json
import os
from datetime import datetime, timedelta, timezone
from functools import lru_cache

from flask import Blueprint, abort, flash, get_template_attribute, jsonify, redirect, render_template, request, session, url_for
from jinja2 import TemplateError, TemplateRuntimeError
from sqlalchemy import update
from sqlalchemy.exc import OperationalError, SQLAlchemyError

import logging

from app.auth import require_staff
from app.cc_merit_detail import (
    DETAIL_MAX_LENGTH,
    DISCIPLINE_OPTIONS,
    apply_import_details,
    detail_review_flags,
    import_detail_slots,
    ingrained_consent_discipline,
    ingrained_review_flags,
    predator_pick_items,
    with_detail,
)
from app.cc_mystic_of_the_void import mystic_powers_display, mystic_review
from app.cc_schema import (
    CURRENT_SCHEMA_VERSION,
    draft_schema_version,
    is_outdated,
    schema_changes_since,
)
from app.background_owners import attached_backgrounds, nickname_problems, owner_note
from app.cc_background_stories import (
    LORESHEET_CATALOG_UNAVAILABLE,
    background_overflow,
    backgrounds_problem,
    loresheet_catalog_unavailable,
    loresheet_grants,
    loresheet_open_choices,
    predator_type_grants,
    review_rows as background_story_rows,
    roster_backgrounds,
    roster_story_records,
)
from app import cc_merit_restrictions as merit_rules
from app import restriction_check
from app.sheet_import_links import carry_links, links_not_carried
from app.cc_ceremonies import ceremony_prerequisite_problems
from app.cc_discipline_powers import discipline_power_heading, discipline_power_report
from app.cc_ingrained_powers import ingrained_orphan_flags, missing_bought_flags, reconcile_imported_sheet
from app.cc_loresheet_bans import ban_problems
from app.cc_loresheet_powers import required_power_problems, staff_power_notes
from app import cc_coterie_plan
from app import cc_sect as sect_rules
from app.cc_loresheets import loresheet_clan_check, loresheet_ruling_check, read_catalog
from app.cc_normalize import (  # noqa: F401  (normalize_* re-exported)
    UNENCODABLE_TEXT_MESSAGE,
    normalize_cc_age_category,
    normalize_cc_clan,
    scrub_unencodable_text,
    unencodable_text_problem,
)
from app.changelog import lock_sheet, stage_sheet_change
from app.cc_xp import compute_banked_xp, compute_budget, compute_spent, purchase_rows, trade_among_equals_pick
from app.db import CharacterDraft, CcRestriction, DbCharacter, DbCharacterBackground, db
from app.name_match import ambiguous_character_names, find_character
from app import db_service, sheets_sync
from app.db_service import _background_key as background_key
from app.models import Character
from app.sheet_diff import describe_sheet_change, sheet_changes

logger = logging.getLogger(__name__)


def _safe_char_data(draft) -> dict:
    """Parse a draft's character_data, degrading to {} rather than raising.

    character_data is a client-authored JSON blob and can be partial or
    corrupt (an interrupted autosave, or a hand-edit via roster.edit_sheet).
    Several call sites used a bare json.loads, so ONE bad row would 500 the
    whole staff drafts list instead of just that row. Always return a dict so
    callers can use .get() chains unconditionally.
    """
    raw = getattr(draft, 'character_data', None)
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except (json.JSONDecodeError, TypeError, ValueError):
        logger.warning(
            'CC: unparseable character_data on draft %s (%s)',
            getattr(draft, 'id', '?'), getattr(draft, 'character_name', '?'),
        )
        return {}
    # A lone surrogate stored before saves refused them (#555) would 500 every
    # page that renders it. Pages see a replacement character; approve checks the
    # stored text itself (_stored_text_problem) and refuses, so this copy is never
    # written back.
    return scrub_unencodable_text(parsed) if isinstance(parsed, dict) else {}


def _stored_text_problem(draft) -> str:
    """Where a draft holds text that cannot be encoded as UTF-8 (#555), or ''."""
    raw = getattr(draft, 'character_data', None)
    try:
        parsed = json.loads(raw) if raw else None
    except (json.JSONDecodeError, TypeError, ValueError):
        parsed = None
    return unencodable_text_problem({'character_name': draft.character_name, 'character_data': parsed})

# The creator and the roster spell two clans differently: the SPA's
# clanNameSchema has "Ministry" and "Thin-blood", while models.CLANS has
# "The Ministry" and "Thin-Blood". Approval used to copy the creator's
# spelling straight through, so those characters landed on the roster with a
# clan that matched nothing in CLANS — invisible to clan filters and rejected
# by the bot's own roster endpoint, which does validate against CLANS.
# The clan -> sect fallback lives in cc_sect (#483); approval saves the player's choice.
_CLAN_SECT = sect_rules.CLAN_SECT

# loresheet-catalog.json is generated by the Vite build (loresheetCatalogPlugin)
# and copied into Flask's static directory by the Dockerfile.
_CATALOG_JSON = os.path.normpath(
    os.path.join(os.path.dirname(__file__), '..', 'static', 'character-app', 'loresheet-catalog.json')
)

_SOURCE_LABELS = {
    'core': 'V5 Core',
    'camarilla': 'Camarilla',
    'anarch': 'Anarch',
    'chicago': 'Chicago by Night',
    'players-guide': "Player's Guide",
    'gehenna-war': 'Gehenna War',
    'in-memoriam': 'In Memoriam',
    'tattered-facade': 'Tattered Facade',
    'blood-sigils': 'Blood Sigils',
    'cults-of-the-blood-gods': 'Cults of the Blood Gods',
    'chicago-folios': 'Chicago Folios',
    'children-of-the-blood': 'Children of the Blood',
    'book-of-nod-apocrypha': 'Book of Nod Apocrypha',
    'let-the-streets-run-red': 'Let the Streets Run Red',
    'fall-of-london': 'The Fall of London',
    'forbidden-religions': 'Forbidden Religions',
    'trails-of-ash-and-bone': 'Trails of Ash and Bone',
    'live-from-the-succubus-club': 'Live From the Succubus Club',
    'succubus-club': 'Live From the Succubus Club',
    'courts-of-the-damned': 'Courts of the Damned',
    'download': 'Download / Choice of Games',
    'winters-teeth': "Winter's Teeth",
    'custom': 'Nashville (Custom)',
}


@lru_cache(maxsize=1)
def _read_loresheet_catalog():
    """loresheet-catalog.json as ``(entries, problem)``; see cc_loresheets.read_catalog.

    Cached for the life of the process: the file only changes with a deploy.
    """
    return read_catalog(_CATALOG_JSON)


_MERIT_CATALOG_JSON = os.path.normpath(
    os.path.join(os.path.dirname(__file__), '..', 'static', 'character-app', 'merit-flaw-catalog.json')
)


@lru_cache(maxsize=1)
def _read_merit_catalog():
    """merit-flaw-catalog.json as ``(entries, problem)``; cached like the loresheet one."""
    return merit_rules.read_merit_catalog(_MERIT_CATALOG_JSON)


def _merit_catalog():
    """``(entries, problem)`` of the creator's merits and flaws, for the restriction form."""
    return _read_merit_catalog()


def _load_loresheet_catalog():
    """Catalogue entries (generated at SPA build time) with a source label.

    Empty when the file is missing or unreadable. That used to raise on invalid
    JSON, taking the loresheet list and draft review pages down with it.
    """
    entries, _problem = _read_loresheet_catalog()
    return [
        {**e, 'source_label': _SOURCE_LABELS.get(e['source'], e['source'])}
        for e in entries
    ]

# The blueprint carries the app's templates folder so the sheet-summary partial the import review
# and Approve both draw (#592) is found by any app that registers it, not only one configured
# with the real templates; otherwise a missing template would read as damaged data.
bp = Blueprint('cc_admin', __name__, template_folder='../templates')

def review_fingerprint(draft) -> str:
    """A hash of what a reviewer was shown: the draft's stored name and character data.

    Computed from the stored text itself (not re-serialised), so it is stable. The
    review pages post it back and both approve routes refuse, before writing
    anything, if it is missing or no longer matches what is stored. That catches a
    change made between opening the review and pressing Approve; a change landing
    in the moment between that check and the route's final commit is not caught
    (#475).
    """
    raw = f'{draft.character_name or ""}\x00{draft.character_data or ""}'
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


_STALE_REVIEW = ('This draft changed since you opened the review; review it again. '
                 'Approval aborted.')


def _review_is_stale(draft) -> bool:
    """True unless the posted fingerprint matches the draft as it is stored now."""
    return request.form.get('reviewed_fingerprint') != review_fingerprint(draft)


def _ingrained_consent_check(char_data):
    """Ingrained Discipline consent for an approval, shared by draft and sheet-import approval.

    Returns ``(consent_to, refusal)``. ``consent_to`` is None without the flaw, else
    the chosen Discipline(s) ('' if none). ``refusal`` is a message when the box was
    not ticked, else None. Only the checkbox's own value ('1') counts: 'false', '0',
    'no' and '' are not consent. That the sheet is the one reviewed is the
    fingerprint's job (review_fingerprint), checked first (#475).
    """
    consent_to = ingrained_consent_discipline(char_data)
    if consent_to is None or request.form.get('ingrained_consent') == '1':
        return consent_to, None
    return consent_to, ('This character has Ingrained Discipline'
                        f'{f" ({consent_to})" if consent_to else ""}. Tick the box to confirm the '
                        "Storyteller's consent, then approve again. Approval aborted.")


def _ingrained_consent_note(consent_to):
    """The audit-log wording for a recorded consent."""
    return ('Storyteller consented to Ingrained Discipline'
            f'{f" ({consent_to})" if consent_to else ""}')


# Statuses a draft's review page offers Approve / Request revision for. The
# Ingrained Discipline warnings show for exactly these, so they cannot drift.
_DECIDABLE_STATUSES = ('submitted', 'revision_requested')
bp.add_app_template_filter(attached_backgrounds, 'attached_backgrounds')
bp.add_app_template_filter(owner_note, 'owner_note')  # which background an entry belongs to
bp.add_app_template_filter(with_detail, 'with_detail')  # merit/flaw detail in sheet templates (#475)
bp.add_app_template_filter(mystic_powers_display, 'mystic_powers')  # Mystic of the Void picks on the sheets (#545)

COMPONENT_TYPE_LORESHEET = 'loresheet'


# ---------------------------------------------------------------------------
# Public API — consumed by the character creator SPA
# ---------------------------------------------------------------------------

@bp.route('/api/cc/restrictions')
def cc_restrictions():
    """Return all active component bans, grouped by type.

    Response shape:
      { "loresheets": ["minneapolis", "the-nictuku", ...],
        "merits": { "Object of Power": {"kind": "cap", "cap": 2, "reason": "..."},
                    "Gardener": {"kind": "flag", "reason": "..."}, ... } }

    ``merits`` is what is in force for merits and flaws: the defaults in
    packages/rules/merit_restrictions.json with staff's rows over them (#485).
    """
    rows = CcRestriction.query.filter_by(component_type=COMPONENT_TYPE_LORESHEET).all()
    return jsonify({'loresheets': [r.component_id for r in rows],
                    'merits': merit_rules.public_payload()})


# ---------------------------------------------------------------------------
# Staff admin UI — merit and flaw restrictions (#485)
# ---------------------------------------------------------------------------

def _merit_restriction_actor():
    return session.get('staff_user') or session.get('discord_name') or 'unknown'


@bp.route('/cc-admin/merit-restrictions')
@require_staff
def merit_restriction_list():
    """Staff view: every merit and flaw with the restriction in force, and the form to change one."""
    catalog, catalog_problem = _merit_catalog()
    staff, unreadable = merit_rules.parse_rows(merit_rules.staff_rows())
    effective = {**merit_rules.DEFAULTS, **staff}

    rows = []
    for k, rule in sorted(effective.items(), key=lambda kv: kv[1]['name'].casefold()):
        default = merit_rules.DEFAULTS.get(k)
        rows.append({
            **rule,
            'lifted': rule['kind'] == merit_rules.KIND_ALLOW,
            'overrides_default': rule['source'] == 'staff' and default is not None,
            'default': default,
        })

    groups: dict[str, list] = {}
    for entry in catalog:
        groups.setdefault(entry.get('category') or 'Other', []).append(entry)

    return render_template(
        'cc_admin/merit_restrictions.html',
        rows=rows,
        groups=groups,
        catalog_problem=catalog_problem,
        unreadable=unreadable,
        kinds=merit_rules.KINDS,
        in_force=sum(1 for r in rows if not r['lifted']),
    )


def _audit_merit_restriction(action, name, details):
    db_service.log_action(
        staff_user=_merit_restriction_actor(),
        action_type=action,
        target=name,
        details=details,
    )


def _describe_rule(kind, cap):
    return f'cap {cap}' if kind == merit_rules.KIND_CAP else kind


@bp.route('/cc-admin/merit-restrictions/set', methods=['POST'])
@require_staff
def merit_restriction_set():
    """Set a merit or flaw's restriction: ban, cap (with dots), flag, or allow (lifts a default).

    One kind per item: the item's other staff rows are replaced, so a name never
    holds two rules at once.
    """
    catalog, catalog_problem = _merit_catalog()
    if catalog_problem:
        flash(f'{catalog_problem} Nothing was changed.', 'danger')
        return redirect(url_for('cc_admin.merit_restriction_list'))
    clean, error = merit_rules.validate_rule_form(
        request.form.get('name'), request.form.get('kind'), request.form.get('cap'), catalog)
    if error:
        flash(f'{error} Nothing was changed.', 'danger')
        return redirect(url_for('cc_admin.merit_restriction_list'))

    reason = (request.form.get('reason') or '').strip()[:500]
    name, kind, cap = clean['name'], clean['kind'], clean['cap']
    key = merit_rules.key(name)
    previous = [r for r in merit_rules.staff_rows() if merit_rules.key(r.component_id) == key]
    # Rewrite in place when a row exists (its type carries the kind), else add one.
    row = previous[0] if previous else None
    for extra in previous[1:]:
        db.session.delete(extra)
    new_type = merit_rules.component_type(kind, cap)
    if row is None:
        row = CcRestriction(component_id=name)
        db.session.add(row)
    row.component_type = new_type
    row.component_id = name
    row.reason = reason
    row.updated_by = _merit_restriction_actor()
    row.updated_at = datetime.now(timezone.utc)
    db.session.commit()

    _audit_merit_restriction(
        'cc_merit_restriction_set', name,
        f'Merit/flaw restriction set: {_describe_rule(kind, cap)}' + (f'; reason: {reason}' if reason else ''))
    flash(f'{name}: {_describe_rule(kind, cap)} saved.', 'success')
    return redirect(url_for('cc_admin.merit_restriction_list'))


@bp.route('/cc-admin/merit-restrictions/reset', methods=['POST'])
@require_staff
def merit_restriction_reset():
    """Drop an item's staff rows. A default for it applies again; with none, it is unrestricted.

    Works on a name that is no longer in the catalogue, so a stale row can always go.
    """
    name = (request.form.get('name') or '').strip()
    key = merit_rules.key(name)
    rows = [r for r in merit_rules.staff_rows() if key and merit_rules.key(r.component_id) == key]
    if not rows:
        flash('There is no staff restriction to remove for that item.', 'warning')
        return redirect(url_for('cc_admin.merit_restriction_list'))
    removed = ', '.join(r.component_type for r in rows)
    for row in rows:
        db.session.delete(row)
    db.session.commit()
    _audit_merit_restriction('cc_merit_restriction_removed', rows[0].component_id,
                             f'Merit/flaw restriction removed ({removed})')
    flash(f'{rows[0].component_id}: staff restriction removed.', 'success')
    return redirect(url_for('cc_admin.merit_restriction_list'))


@bp.route('/cc-admin/merit-restrictions/unreadable/<int:row_id>/delete', methods=['POST'])
@require_staff
def merit_restriction_delete_unreadable(row_id):
    """Remove a merit-restriction row whose type this app cannot read (a malformed cap)."""
    row = db.session.get(CcRestriction, row_id)
    if row is None or not (row.component_type or '').startswith('merit_') \
            or merit_rules.parse_component_type(row.component_type) is not None:
        flash('That row is not an unreadable merit restriction.', 'warning')
        return redirect(url_for('cc_admin.merit_restriction_list'))
    detail = f'{row.component_type} on {row.component_id}'
    db.session.delete(row)
    db.session.commit()
    _audit_merit_restriction('cc_merit_restriction_removed', row.component_id,
                             f'Unreadable merit/flaw restriction row removed ({detail})')
    flash('Unreadable row removed.', 'success')
    return redirect(url_for('cc_admin.merit_restriction_list'))


# ---------------------------------------------------------------------------
# Staff admin UI — loresheet management
# ---------------------------------------------------------------------------

@bp.route('/cc-admin/loresheets')
@require_staff
def loresheet_list():
    """Staff view: all loresheets with ban status, grouped by sourcebook."""
    banned_rows = {
        r.component_id: r
        for r in CcRestriction.query.filter_by(component_type=COMPONENT_TYPE_LORESHEET).all()
    }
    catalog = _load_loresheet_catalog()

    groups_by_source = {}
    group_order = []
    for ls in catalog:
        source = ls.get('source', '')
        if source not in groups_by_source:
            groups_by_source[source] = []
            group_order.append(source)
        groups_by_source[source].append(ls)
    groups = [
        {
            'source': source,
            'source_label': _SOURCE_LABELS.get(source, source),
            'entries': groups_by_source[source],
            'banned_count': sum(1 for ls in groups_by_source[source] if ls['id'] in banned_rows),
        }
        for source in group_order
    ]

    return render_template(
        'cc_admin/loresheets.html',
        groups=groups,
        banned=banned_rows,
        total_count=len(catalog),
        banned_total=len(banned_rows),
    )


@bp.route('/cc-admin/loresheets/<loresheet_id>/ban', methods=['POST'])
@require_staff
def loresheet_ban(loresheet_id):
    """Ban a loresheet."""
    reason = (request.form.get('reason') or '').strip()
    actor = session.get('staff_user') or session.get('discord_name') or 'unknown'

    existing = CcRestriction.query.filter_by(
        component_type=COMPONENT_TYPE_LORESHEET,
        component_id=loresheet_id,
    ).first()

    if existing:
        existing.reason = reason
        existing.updated_by = actor
        existing.updated_at = datetime.now(timezone.utc)
    else:
        db.session.add(CcRestriction(
            component_type=COMPONENT_TYPE_LORESHEET,
            component_id=loresheet_id,
            reason=reason,
            updated_by=actor,
            updated_at=datetime.now(timezone.utc),
        ))

    # Audited in the same commit as the ban (#540). Log-only: the Sheets mirror has
    # no loresheet-ban table, and merit/flaw restriction changes are log-only too.
    db_service.stage_audit_row(
        staff_user=actor,
        action_type='cc_loresheet_restriction_set',
        target=loresheet_id,
        details='Loresheet banned' + (f'; reason: {reason}' if reason else ''),
    )
    db.session.commit()
    flash(f'Loresheet "{loresheet_id}" banned.', 'success')
    return redirect(url_for('cc_admin.loresheet_list'))


@bp.route('/cc-admin/drafts')
@require_staff
def draft_list():
    """Staff view: all submitted, revision-requested, and approved character drafts."""
    status_filter = request.args.get('status', 'submitted')
    valid_statuses = ('submitted', 'revision_requested', 'approved', 'all')
    if status_filter not in valid_statuses:
        status_filter = 'submitted'

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    thirty_days_ago = now - timedelta(days=30)

    q = CharacterDraft.query
    if status_filter == 'all':
        q = q.filter(CharacterDraft.status.in_(['submitted', 'revision_requested', 'approved']))
    elif status_filter == 'approved':
        # The "Approved" stat card/filter is scoped to the last 30 days so the
        # count shown on the card always matches the list it filters to.
        q = q.filter(CharacterDraft.status == 'approved', CharacterDraft.approved_at >= thirty_days_ago)
    else:
        q = q.filter_by(status=status_filter)
    drafts = q.order_by(CharacterDraft.submitted_at.asc()).all()

    counts = {
        'submitted': CharacterDraft.query.filter_by(status='submitted').count(),
        'revision_requested': CharacterDraft.query.filter_by(status='revision_requested').count(),
        'approved': CharacterDraft.query.filter(
            CharacterDraft.status == 'approved', CharacterDraft.approved_at >= thirty_days_ago
        ).count(),
    }
    counts['all'] = CharacterDraft.query.filter(
        CharacterDraft.status.in_(['submitted', 'revision_requested', 'approved'])
    ).count()

    oldest_waiting_days = None
    oldest_submitted = (
        CharacterDraft.query.filter_by(status='submitted')
        .order_by(CharacterDraft.submitted_at.asc())
        .first()
    )
    if oldest_submitted and oldest_submitted.submitted_at:
        oldest_waiting_days = (now - oldest_submitted.submitted_at).days

    rows = []
    for d in drafts:
        char_data = _safe_char_data(d)
        days_waiting = (now - d.submitted_at).days if d.submitted_at else 0
        urgent = d.status == 'submitted' and days_waiting >= 5
        warn = d.status == 'submitted' and days_waiting >= 3
        in_memoriam = char_data.get('in_memoriam')
        is_im_ancilla = (
            char_data.get('age_category') == 'ancilla'
            and isinstance(in_memoriam, dict)
            and bool(in_memoriam)
            and not in_memoriam.get('use_standard', True)
        )
        rows.append({
            'draft': d,
            'clan': char_data.get('clan') or '—',
            'age_category': char_data.get('age_category', '—'),
            'days_waiting': days_waiting,
            'urgency': 'high' if urgent else 'medium' if warn else 'none',
            'wait_label': '—' if d.status == 'approved' else ('today' if days_waiting == 0 else f'waiting {days_waiting}d'),
            'flagged': bool(is_im_ancilla),
        })

    return render_template(
        'cc_admin/drafts.html',
        rows=rows,
        status_filter=status_filter,
        counts=counts,
        oldest_waiting_days=oldest_waiting_days,
    )


def _render_draft_review(draft, char_data, catalog, catalog_problem, template):
    """The staff review page for one draft, as HTML, built from ``char_data`` (#598).

    Everything the page shows is computed here, so a draft the page cannot draw fails in one
    place: ``_draft_review_page`` decides whether that failure is the data's.
    """
    catalog_by_id = {e['id']: e for e in catalog}
    # Read-only: flags loresheet dots the clan cannot take. Approval is not
    # blocked on it, and the draft is not changed.
    loresheet_check = loresheet_clan_check(char_data, catalog, catalog_problem)
    # Computed server-side with the same maths approval uses, so the figure
    # staff sign off on is the figure that lands on the roster.
    cc_xp_budget = compute_budget(char_data)
    cc_xp_spent = compute_spent(char_data)
    _power_lines, _power_kinds = (discipline_power_report(char_data) if draft.status in _DECIDABLE_STATUSES
                                  else ([], []))
    # The Archaic Specialties the page lists (and the Approve form lets staff edit).
    in_memoriam = char_data.get('in_memoriam')
    return render_template(
        template,
        draft=draft,
        char_data=char_data,
        specialties=char_data.get('skillSpecialties', []),
        is_im_ancilla=(char_data.get('age_category') == 'ancilla' and isinstance(in_memoriam, dict)
                       and bool(in_memoriam) and not in_memoriam.get('use_standard', True)),
        catalog_by_id=catalog_by_id,
        loresheet_check=loresheet_check,
        background_stories=background_story_rows(char_data),
        predator_type_grants=predator_type_grants(char_data),
        loresheet_grants=loresheet_grants(char_data),
        loresheet_open_choices=loresheet_open_choices(char_data),
        loresheet_catalog_unavailable=loresheet_catalog_unavailable(char_data),
        loresheet_rulings=loresheet_ruling_check(char_data, catalog, catalog_problem),
        background_overflow=background_overflow(char_data),
        backgrounds_problem=backgrounds_problem(char_data),
        nickname_problems=nickname_problems(char_data),
        sect_note=sect_rules.review_note(char_data, _review_clan(char_data)),
        coterie_plan=cc_coterie_plan.review_pick(char_data),
        # Approval only files a sect for a new roster entry; a linked one keeps its own.
        sect_roster_kept=_find_roster_row(draft, draft.character_name or '') is not None,
        # Only while it awaits a decision: once approved, a waived limit is not news.
        # Exactly the statuses the Approve form shows for.
        ingrained_flags=ingrained_review_flags(char_data) if draft.status in _DECIDABLE_STATUSES else [],
        detail_flags=detail_review_flags(char_data) if draft.status in _DECIDABLE_STATUSES else [],
        # Powers bought through a flaw the sheet no longer has stay, so staff are told, at any status (#530).
        ingrained_power_flags=ingrained_orphan_flags(char_data),
        # Flagged and rule-breaking merits and flaws (#485). Flags are news only while
        # the draft awaits a decision, like the warnings above.
        merit_notes=(merit_rules.review_notes(char_data) if draft.status in _DECIDABLE_STATUSES
                     else {'flags': [], 'violations': []}),
        # Banned loresheets the sheet holds (#540): a warning only, like the merit one.
        loresheet_ban_violations=(ban_problems(char_data) if draft.status in _DECIDABLE_STATUSES else []),
        # Ceremonies with no prerequisite power known (#545): a warning only.
        ceremony_prerequisite_problems=(ceremony_prerequisite_problems(char_data)
                                        if draft.status in _DECIDABLE_STATUSES else []),
        # Held powers above the dots behind them (#571): a warning only, never a refusal.
        discipline_power_warnings=_power_lines,
        discipline_power_heading=discipline_power_heading(_power_kinds, 'draft'),
        # A power a held loresheet dot requires and the sheet lacks (#478): a warning only.
        loresheet_power_problems=(required_power_problems(char_data) if draft.status in _DECIDABLE_STATUSES else []),
        # Power rules no repo data can check (Ankou 2's information powers): staff judge them.
        loresheet_power_notes=(staff_power_notes(char_data) if draft.status in _DECIDABLE_STATUSES else []),
        predator_picks=predator_pick_items(char_data),
        # The powers Mystic of the Void names (#481); the warning is news only while the draft awaits a decision.
        mystic_note=mystic_review(char_data),
        mystic_decidable=draft.status in _DECIDABLE_STATUSES,
        decidable_statuses=_DECIDABLE_STATUSES,
        ingrained_consent=ingrained_consent_discipline(char_data),
        restriction_checks=(restriction_check.sheet_checks(char_data) if draft.status in _DECIDABLE_STATUSES else []),
        reviewed_fingerprint=review_fingerprint(draft),
        cc_xp_budget=cc_xp_budget,
        cc_xp_spent=cc_xp_spent,
        xp_purchases=purchase_rows(char_data),
        trade_pick=trade_among_equals_pick(char_data),
        cc_xp_remaining=cc_xp_budget - cc_xp_spent,
        cc_xp_banked=compute_banked_xp(char_data),
        schema_outdated=is_outdated(char_data),
        schema_version=draft_schema_version(char_data),
        schema_current_version=CURRENT_SCHEMA_VERSION,
        schema_changes=schema_changes_since(char_data),
    )


def _draft_review_page(draft, template='cc_admin/draft_review.html'):
    """The review page's HTML for a draft, or None when its saved data is damaged (#598).

    **A draft is damaged if and only if building its review page raises a data-shaped error**
    (``_is_data_damage``): the page is attempted, so there is no second description of what it
    can draw to drift from it (the lesson of #603, where two hand-written checkers each refused
    sheets the page drew). The review route and Approve both call this, so whatever the page
    draws can be approved and whatever it cannot is refused.

    Two things keep the verdict about the data and nothing else:

    * An error that is not data-shaped, such as the database failing under a warning check or a
      template that cannot be loaded, is re-raised, so an outage stays an ordinary retryable
      error and never tells staff to send a good draft back. The catalogue is read first, outside
      the try.
    * A data-shaped error only counts if the page then builds from an empty draft. If it does
      not, the page itself is broken (a bug, not the player's data), and the original error is
      raised so it is loud.

    ``template`` is what is built. The route builds the page; Approve builds the probe, which is
    the page's data-dependent parts (the sheet, and the Archaic Specialties fields of the Approve
    form) without the site around it, the header, or the forms' URLs and CSRF tokens, none of
    which read the draft's data. So judging a draft draws no navigation and takes no flashed
    messages waiting for the next page. Nothing here writes. Unreadable text and JSON that is
    not an object are not damage: they read as an empty draft (``_safe_char_data``), as they
    always did.
    """
    catalog = _load_loresheet_catalog()
    catalog_problem = _read_loresheet_catalog()[1]
    try:
        return _render_draft_review(draft, _safe_char_data(draft), catalog, catalog_problem, template)
    except Exception as exc:
        if not _is_data_damage(exc):
            raise
        damage = exc
    try:
        _render_draft_review(draft, {}, catalog, catalog_problem, template)
    except Exception:
        raise damage
    logger.error('Draft %s: the review page cannot be built from its saved data', draft.id, exc_info=damage)
    return None


def _draft_is_damaged(draft) -> bool:
    """True when ``_draft_review_page`` finds the draft's saved data damaged, for Approve (#598)."""
    return _draft_review_page(draft, 'cc_admin/_draft_review_probe.html') is None


@bp.route('/cc-admin/drafts/<draft_id>')
@require_staff
def draft_review(draft_id):
    """Staff view: review a single character draft."""
    draft = db.session.get(CharacterDraft, draft_id)
    if draft is None:
        abort(404)
    html = _draft_review_page(draft)
    if html is None:
        # Nothing here writes: staff are told, and can still send the draft back or delete it.
        return render_template('cc_admin/draft_review_damaged.html', draft=draft)
    return html


def _review_clan(char_data):
    """The roster clan approval would file this sheet under, for the sect fallback shown to staff."""
    if normalize_cc_age_category(char_data.get('age_category')) == 'Mortal':
        return 'Mortal'
    return normalize_cc_clan(char_data.get('clan'))


def _find_roster_row(draft, char_name):
    """The roster row this draft would update, or None if it needs a new one."""
    if draft.roster_character_id:
        row = db.session.get(DbCharacter, draft.roster_character_id)
        if row:
            return row
    # Exact and case-insensitive. ilike() would read % and _ in a player-chosen
    # name as wildcards, and SQL lower() folds ASCII only (#602): the match is made
    # in Python (name_match), which also refuses to pick between two roster
    # characters whose names differ only by capitals.
    return find_character(char_name)


def _roster_conflict(row, draft):
    """Why this draft may not update this roster row, or None if it may.

    Approval overwrites the row's backgrounds, so only the owner's own draft
    qualifies. A blank owner doesn't count as free: it can be a real character
    whose player never linked, and that player can still self-link it.
    """
    owner = row.player_discord or ''
    if owner and owner == draft.player_discord_id:
        return None
    if owner:
        return (f'"{row.character_name}" is already on the roster and belongs to another '
                'player. Send this draft back so the player can choose another name.')
    return (f'"{row.character_name}" is already on the roster but not linked to a player. '
            'If it is theirs, have them link it and approve again. Otherwise, send this '
            'draft back so they can choose another name.')


@bp.route('/cc-admin/drafts/<draft_id>/approve', methods=['POST'])
@require_staff
def draft_approve(draft_id):
    """Approve a character draft and create the roster entry if needed.

    All or nothing: a draft shown as approved always has its roster row and
    backgrounds. Anything that goes wrong leaves the draft as it was, except a
    lost commit answer, which goes to the app's handler as an alerting 500.
    Approving again after one is safe: it finds the row it created and links it.
    """
    draft = db.session.get(CharacterDraft, draft_id)
    if draft is None:
        abort(404)
    actor = session.get('staff_user') or session.get('discord_name') or 'unknown'

    # Approve only what the reviewer was shown (#475). Checked before anything is
    # written; everything below is built from the data this fingerprint matched.
    if _review_is_stale(draft):
        flash(_STALE_REVIEW, 'danger')
        return redirect(url_for('cc_admin.draft_review', draft_id=draft_id))

    char_name = (draft.character_name or '').strip()
    if not char_name:
        flash('This draft has no character name, so it can\'t go on the roster — '
              'approval aborted.', 'danger')
        return redirect(url_for('cc_admin.draft_review', draft_id=draft_id))

    # Text that cannot be encoded would reach the roster and 500 its pages. Refused
    # before anything is staged; the draft stays as it was (#555).
    text_problem = _stored_text_problem(draft)
    if text_problem:
        flash('Approval aborted: ' + UNENCODABLE_TEXT_MESSAGE.format(where=text_problem)
              + ' Send the draft back so the player can fix it.', 'danger')
        return redirect(url_for('cc_admin.draft_review', draft_id=draft_id))

    # A draft whose review page cannot be built is damaged (#598): approving it would put
    # data nobody saw on the roster. The page shows no Approve form for one; this holds
    # against a stale or hand-built request, and is the page's own build, so whatever the page
    # can draw can be approved. The draft stays as it was, for staff to send back.
    if _draft_is_damaged(draft):
        flash('Approval aborted: this draft\'s saved data is damaged. '
              'Send the draft back so the player can fix it.', 'danger')
        return redirect(url_for('cc_admin.draft_review', draft_id=draft_id))

    # Loresheet backgrounds on the roster come from the catalogue (#479).
    if loresheet_catalog_unavailable(_safe_char_data(draft)):
        flash(f'{LORESHEET_CATALOG_UNAVAILABLE} Approval aborted; redeploy so the '
              'catalogue is rebuilt, then approve again.', 'danger')
        return redirect(url_for('cc_admin.draft_review', draft_id=draft_id))

    # A damaged backgrounds list is refused up front, before anything is staged:
    # approving it would drop backgrounds (#552).
    bg_problem = backgrounds_problem(_safe_char_data(draft))
    if bg_problem:
        flash(f'Approval aborted: {bg_problem}. Send the draft back so the player can fix it.',
              'danger')
        return redirect(url_for('cc_admin.draft_review', draft_id=draft_id))

    # Ingrained Discipline needs the Storyteller's explicit consent (#475).
    consent_to, refusal = _ingrained_consent_check(_safe_char_data(draft))
    if refusal:
        flash(refusal, 'danger')
        return redirect(url_for('cc_admin.draft_review', draft_id=draft_id))
    checks = restriction_check.sheet_checks(_safe_char_data(draft))
    unchecked, checked = restriction_check.refusal(checks, request.form), restriction_check.note(checks)
    if unchecked:
        flash(unchecked, 'danger')
        return redirect(url_for('cc_admin.draft_review', draft_id=draft_id))

    roster_row = _find_roster_row(draft, char_name)
    if roster_row is None and ambiguous_character_names(char_name):
        flash('Two roster characters have this name apart from capitals '
              f'({", ".join(ambiguous_character_names(char_name))}); approval would have to guess '
              'which one it updates. Approval aborted.', 'danger')
        return redirect(url_for('cc_admin.draft_review', draft_id=draft_id))
    if roster_row:
        conflict = _roster_conflict(roster_row, draft)
        if conflict:
            flash(f'{conflict} Approval aborted.', 'danger')
            return redirect(url_for('cc_admin.draft_review', draft_id=draft_id))

    # Apply any ST-edited specialty overrides (IM ancilla archaic specialties)
    char_data = _safe_char_data(draft)
    specialty_overrides = []
    i = 0
    while True:
        skill = request.form.get(f'specialty_{i}_skill')
        name = (request.form.get(f'specialty_{i}_name') or '').strip()
        if skill is None:
            break
        if skill and not name:
            flash(f'Specialty name for "{skill}" cannot be blank — approval aborted.', 'danger')
            db.session.rollback()
            return redirect(url_for('cc_admin.draft_review', draft_id=draft_id))
        if skill and name:
            specialty_overrides.append({'skill': skill, 'name': name.lower()})
        i += 1
    specialty_changes: list[str] = []
    if specialty_overrides:
        # The stored names cleaned up as the posted ones were, so only what staff changed is listed.
        stored = char_data.get('skillSpecialties')
        if isinstance(stored, list):
            stored = [{**s, 'name': s['name'].strip().lower()}
                      if isinstance(s, dict) and isinstance(s.get('name'), str) else s for s in stored]
        specialty_changes = sheet_changes({'skillSpecialties': stored},
                                          {'skillSpecialties': specialty_overrides})
        char_data['skillSpecialties'] = specialty_overrides
        draft.character_data = json.dumps(char_data)

    new_char = None
    # Blanked dots a lowered rating discarded, for the audit entry below.
    unblanked: list[str] = []
    # Backgrounds of a character already on the roster whose rating this changes.
    rerated: list[str] = []
    try:
        # Create or link roster entry (DbCharacter)
        if roster_row is None:
            age_category = normalize_cc_age_category(char_data.get('age_category'))
            # Mortals are not asked for a clan; the roster files them under 'Mortal'.
            clan = 'Mortal' if age_category == 'Mortal' else normalize_cc_clan(char_data.get('clan'))
            # The player's choice (#483); a draft with none falls back to the clan map.
            approved_sect, sect_source = sect_rules.resolve_sect(char_data, clan)
            # Unspent creation XP the character carries into play, capped
            # at MAX_BANKED_XP. Recomputed here rather than read off the
            # draft: character_data is authored by the browser app.
            new_char = Character(
                character_name=char_name,
                player_discord=draft.player_discord_id or '',
                clan=clan,
                age_category=age_category,
                sect=approved_sect,
                creation_xp=compute_banked_xp(char_data),
                active=True,
                status='active',
            )
            roster_row = db_service.add_character(new_char, commit=False)
        draft.roster_character_id = roster_row.id

        # Sync backgrounds from char_data into DbCharacterBackground (upsert by key).
        # Under the roster's spelling, which the draft's may differ from in case.
        # Includes backgrounds the predator type grants (Sandman's Resources),
        # which the creator keeps out of the sheet's own list.
        approval_actor = f'cc_approval:{actor}'
        for name, dots in roster_backgrounds(char_data):
            # A module-level helper, not a DBService method: this called it on
            # the instance from 2026-06-18, so any draft with backgrounds
            # failed here after the roster entry was already committed.
            bg_key = background_key(name)
            existing = DbCharacterBackground.query.filter_by(
                character_name=roster_row.character_name,
                background_key=bg_key,
            ).first()
            if existing:
                if new_char is None and existing.dots_total != dots:
                    rerated.append(f'{existing.background_name} {existing.dots_total} → {dots}')
                existing.dots_total = dots
                # A lower rating can no longer hold every outstanding lot. Same
                # rule as set_character_background, from the same helper.
                trimmed = db_service.trim_blanks_to_rating(existing, dots)
                if trimmed:
                    unblanked.append(f'{existing.background_name} -{trimmed}')
                existing.updated_by = approval_actor
                existing.updated_at = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S')
            else:
                if new_char is None:
                    rerated.append(f'{name} added at {dots}')
                db.session.add(DbCharacterBackground(
                    character_name=roster_row.character_name,
                    background_key=bg_key,
                    background_name=name,
                    dots_total=dots,
                    updated_by=approval_actor,
                    updated_at=datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S'),
                ))

        # The background/flaw write-ups go with the character (#494).
        roster_row.background_stories = json.dumps(roster_story_records(char_data))

        draft.status = 'approved'
        draft.approved_by = actor
        draft.approved_at = datetime.now(timezone.utc)
        db.session.commit()
    except OperationalError:
        # Not ours to answer. If the commit's answer was lost it may have applied,
        # so "nothing changed" could be false; db_errors.py and the app's handler
        # decide between a 503 and an alerting 500. Rollback tends to fail in the
        # same outage, and must not replace the error that decides that.
        try:
            db.session.rollback()
        except Exception:
            logger.warning('CC approval: rollback failed for draft %s', draft_id)
        raise
    except Exception:
        db.session.rollback()
        logger.exception('CC approval: failed for draft %s (%s)', draft_id, char_name)
        flash(f'Could not approve "{char_name}": the roster was not changed and the draft '
              'is still awaiting approval. Try again, or send it back if its data looks wrong.',
              'danger')
        return redirect(url_for('cc_admin.draft_review', draft_id=draft_id))

    if new_char:
        logger.info('CC approval: created roster entry for %s', char_name)
        # Best-effort mirror, told only once the row really exists.
        if sheets_sync:
            try:
                sheets_sync.sync_add_character(new_char)
            except Exception as sync_exc:
                logger.warning('CC approval: sheets sync failed for %s: %s', char_name, sync_exc)

    # This route committed without any audit entry. An approval can now also
    # discard blanked dots, which must leave a trace.
    details = f'Approved character creation draft {draft.id}'
    if new_char:
        details += f'; sect {new_char.sect or "none"} ({sect_source})'
    if consent_to is not None:
        details += f'; {_ingrained_consent_note(consent_to)}'
    if checked:
        details += f'; {checked}'
    if unblanked:
        details += f'; rating reduced blanked dots: {", ".join(unblanked)}'
    if rerated:
        details += f'; backgrounds changed: {", ".join(rerated)}'
    if specialty_changes:
        details += f'; staff changed on approval: {"; ".join(specialty_changes)}'
    db_service.log_action(
        staff_user=actor,
        action_type='cc_draft_approve',
        target=draft.character_name or '',
        details=details,
    )
    flash(f'Character "{draft.character_name or draft.id}" approved.', 'success')
    return redirect(url_for('cc_admin.draft_list'))


@bp.route('/cc-admin/drafts/<draft_id>/request-revision', methods=['POST'])
@require_staff
def draft_request_revision(draft_id):
    """Send a character draft back to the player with revision notes."""
    draft = db.session.get(CharacterDraft, draft_id)
    if draft is None:
        abort(404)
    notes = (request.form.get('revision_notes') or '').strip()
    actor = session.get('staff_user') or session.get('discord_name') or 'unknown'
    # One UPDATE that names the statuses a revision can be asked from, so an
    # approval (or another decision) landing since the page was opened is not
    # overwritten: the database decides, not a Python check made earlier (#533).
    # The loaded object is not touched, as its dirty state would flush a second,
    # unconditional UPDATE.
    result = db.session.execute(
        update(CharacterDraft)
        .where(CharacterDraft.id == draft_id,
               CharacterDraft.status.in_(_DECIDABLE_STATUSES))
        .values(status='revision_requested', revision_notes=notes)
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        db.session.rollback()
        flash('This draft changed since you opened the review (it may have been '
              'approved), so no revision was requested. Review it again.', 'danger')
        return redirect(url_for('cc_admin.draft_review', draft_id=draft_id))
    # Audited in the same commit as the status change (AGENTS.md). Log-only, like
    # cc_draft_approve: no Sheets-mirror row carries draft statuses.
    db_service.stage_audit_row(
        staff_user=actor,
        action_type='cc_draft_request_revision',
        target=draft.character_name or '',
        details=f'Requested revision of character creation draft {draft.id}',
    )
    db.session.commit()
    flash(f'Revision requested for "{draft.character_name or draft.id}".', 'info')
    return redirect(url_for('cc_admin.draft_list'))


# ── RoD sheet import review (Issue #292) ────────────────────────────────────
#
# Distinct from the character-creation draft flow above: a CharacterDraft
# with status='sheet_review' is a player re-uploading their Realm of Darkness
# export for an *already-approved* character. It never touches the roster
# (already exists) or backgrounds (handled separately) the way draft_approve
# does for brand-new characters — those don't apply here, hence a dedicated
# review path instead of reusing draft_approve/draft_request_revision.
#
# Lifecycle: sheet_review -> approved (supersedes the character's prior
# approved row) | denied (character's current approved row is untouched).

def _relative_time(dt):
    """Render a datetime as a short 'N units ago' string, or '—' if unset."""
    if not dt:
        return '—'
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    delta = now - dt
    seconds = max(int(delta.total_seconds()), 0)
    if seconds < 3600:
        return f'{max(seconds // 60, 1)} minutes ago'
    if seconds < 86400:
        return f'{seconds // 3600} hours ago'
    return f'{seconds // 86400} days ago'


@bp.route('/cc-admin/sheet-imports')
@require_staff
def sheet_import_list():
    """Staff view: RoD sheet imports awaiting approval."""
    drafts = (
        CharacterDraft.query
        .filter_by(status='sheet_review')
        .order_by(CharacterDraft.submitted_at.desc())
        .all()
    )
    prior_sheet_roster_ids = {
        row.roster_character_id
        for row in CharacterDraft.query.filter(
            CharacterDraft.status.in_(['approved', 'superseded']),
            CharacterDraft.roster_character_id.isnot(None),
        ).all()
    }
    rows = [
        {
            'draft': d,
            'submitted_label': _relative_time(d.submitted_at),
            'first_time': d.roster_character_id not in prior_sheet_roster_ids,
        }
        for d in drafts
    ]
    return render_template('cc_admin/sheet_imports.html', rows=rows)


_MISSING = object()


def _level_order(entry):
    """A sort key for a discipline entry that cannot raise, whatever its level is.

    Entries with no level first, then numbers, then text (case ignored, as Jinja's sort
    did), then anything else. For levels of one kind this is the order the template's own
    ``|sort(attribute='level')`` gave; it differs only where that sort raised (a missing
    level beside a present one, a number beside text).
    """
    level = entry.get('level', _MISSING)
    if level is _MISSING:
        return (0, 0)
    if isinstance(level, (int, float)):
        return (1, level)
    if isinstance(level, str):
        return (2, level.lower())
    return (3, 0)


def _by_level(entries):
    """A discipline list ordered by level, or the list as it is when it is not one the page can sort.

    Anything that is not a list of objects is left for the page to fail on, as it did.
    """
    if isinstance(entries, list) and all(isinstance(e, dict) for e in entries):
        return sorted(entries, key=_level_order)
    return entries


def _drawn_import_sheet(raw, summary):
    """The stored import sheet drawn by the review page's own summary: (HTML, the sheet) (#592).

    Draws what main drew: the sheet as stored, normalised as it always was, and nothing
    judged or rewritten (the only change is the discipline order, which cannot raise). Raises
    when the stored text is empty, is not a JSON object, normalising it fails, or the summary
    cannot draw it. (Main swallowed a normalising failure and drew an empty "No sheet data" card
    for a sheet that has data; that is no faithful display, so here it is damage.)
    """
    from app.blueprints.player import _normalize_sheet_data
    data = json.loads(raw) if raw else None
    if not isinstance(data, dict):
        raise ValueError('the stored sheet is not a JSON object')
    data = _normalize_sheet_data(data)
    if 'disciplines' in data:
        data['disciplines'] = _by_level(data['disciplines'])
    return summary(data), data


def _is_data_damage(exc: BaseException) -> bool:
    """True when an exception while building an import's review is the stored data's fault (#592).

    Data-shaped failures are the ones a malformed sheet causes: a wrong type, a missing key
    or attribute, a bad index or value, arithmetic on a number that is not one, or Jinja
    failing on a value (``UndefinedError`` is a ``TemplateRuntimeError``). Anything that
    reports the system, not the sheet, is never damage, however it was raised: the database
    (``SQLAlchemyError``, including ones that also subclass ``KeyError``), the template
    loader and compiler (``TemplateNotFound``, ``TemplateSyntaxError``, other ``TemplateError``
    that are not runtime errors), the filesystem, memory. Those, and anything not listed, are
    re-raised by the caller, so an outage is an ordinary retryable error and never "damaged".
    """
    if isinstance(exc, (SQLAlchemyError, OSError, MemoryError)):
        return False
    if isinstance(exc, TemplateError) and not isinstance(exc, TemplateRuntimeError):
        return False
    return isinstance(exc, (TypeError, ValueError, KeyError, AttributeError, IndexError, RecursionError,
                            ArithmeticError, TemplateRuntimeError))


def _import_review_context(draft):
    """What the review page shows for a pending import, or None when it cannot be built (#592).

    **A sheet import is damaged if and only if drawing its stored sheet raises a data-shaped
    error**: building the page for the stored sheet is attempted, so there is no second
    description of what the page can draw to drift from it. The review page and the Approve
    route both call this, so they cannot disagree: anything the page draws can be approved,
    and an import it cannot draw is refused approval, which would put it on the character's
    living sheet. The damage is logged with its traceback.

    What is not the data stays outside that verdict. The reads that need only the database or
    the template loader (the template, the current approved sheet) happen first, before the
    try, so a failure there is an ordinary error. Inside it, an exception that is not
    data-shaped (``_is_data_damage``), such as the database failing under a warning check,
    is re-raised, never reported as damage: a transient outage must not tell staff to deny
    a good import, nor refuse its approval. The final template render is left outside too,
    so a bug in the page shell stays a loud error. Nothing here writes.
    """
    summary = get_template_attribute('cc_admin/_sheet_summary.html', 'sheet_summary')
    current_draft = None
    if draft.roster_character_id:
        current_draft = CharacterDraft.query.filter_by(
            roster_character_id=draft.roster_character_id,
            status='approved',
        ).first()
    try:
        proposed_html, _ = _drawn_import_sheet(draft.character_data, summary)
        current_html, current_damaged, first_time = _drawn_current_sheet(draft, current_draft, summary)
        _power_lines, _power_kinds = discipline_power_report(
            _reconciled_import_copy(draft), honour_ingrained_marker=True)
        return dict(
            proposed_html=proposed_html,
            current_html=current_html,
            current_damaged=current_damaged,
            first_time=first_time,
            ingrained_consent=ingrained_consent_discipline(_safe_char_data(draft)),
            restriction_checks=restriction_check.sheet_checks(_safe_char_data(draft)),
            # The RoD export carries no merit/flaw detail; staff set it here (#532).
            detail_slots=import_detail_slots(_safe_char_data(draft)),
            detail_flags=detail_review_flags(_safe_char_data(draft)),
            discipline_options=DISCIPLINE_OPTIONS,
            detail_max_length=DETAIL_MAX_LENGTH,
            # Powers bought through Ingrained Discipline that this import does not list (#530).
            ingrained_missing_flags=missing_bought_flags(_safe_char_data(draft), draft.character_name or ''),
            # Nicknames and links of the living sheet that approval cannot carry over.
            lost_links=links_not_carried(current_draft.character_data if current_draft else None,
                                         _safe_char_data(draft)),
            # Banned loresheets the import holds (#568): the character was already approved
            # or imported, so a warning only, like the draft review's.
            loresheet_ban_violations=ban_problems(_safe_char_data(draft)),
            # Powers above the dots behind them (#571): a warning only.
            discipline_power_warnings=_power_lines,
            discipline_power_heading=discipline_power_heading(_power_kinds, 'import'),
            reviewed_fingerprint=review_fingerprint(draft),
        )
    except Exception as exc:
        if not _is_data_damage(exc):
            raise
        logger.exception('Sheet import %s: the review page cannot be built from its saved data', draft.id)
        return None


def import_would_be_damaged(draft) -> bool:
    """True when staff could not review this import: its review page cannot be built (#599).

    For the player's upload, so a sheet is refused when it is sent and not found damaged later.
    It is the review page's own build, so the two cannot disagree. ``draft`` need not be saved.
    """
    return _import_review_context(draft) is None


def _drawn_current_sheet(draft, current_draft, summary):
    """(html, damaged, first_time) for the "Currently Live" card of an import's review."""
    if not (current_draft and current_draft.character_data):
        return summary(None), False, True
    try:
        html, data = _drawn_import_sheet(current_draft.character_data, summary)
    except Exception as exc:
        if not _is_data_damage(exc):
            raise
        # One damaged live sheet does not stop the import beside it being reviewed.
        logger.exception('Sheet import %s: the current approved sheet cannot be drawn', draft.id)
        return '', True, False
    return html, False, not data  # an empty current sheet still reads as no prior sheet


@bp.route('/cc-admin/sheet-imports/<draft_id>')
@require_staff
def sheet_import_review(draft_id):
    """Staff view: review a pending sheet import against the character's current live sheet."""
    draft = db.session.get(CharacterDraft, draft_id)
    if draft is None or draft.status != 'sheet_review':
        abort(404)

    context = _import_review_context(draft)
    if context is None:
        # Nothing here writes: staff are told, and can still deny the import.
        return render_template('cc_admin/sheet_import_review.html', draft=draft, import_damaged=True)
    return render_template('cc_admin/sheet_import_review.html', draft=draft, **context)


def _reconciled_import_copy(draft) -> dict:
    """The import's sheet as approval would store it: a copy with the Ingrained marks
    recomputed from the spends approved now, so the page and the approved sheet agree."""
    probe = json.loads(json.dumps(_safe_char_data(draft)))
    if probe:
        roster_name = db.session.get(DbCharacter, draft.roster_character_id) if draft.roster_character_id else None
        reconcile_imported_sheet(probe, (roster_name.character_name if roster_name else draft.character_name) or '')
    return probe


@bp.route('/cc-admin/sheet-imports/<draft_id>/detail', methods=['POST'])
@require_staff
def sheet_import_set_details(draft_id):
    """Set the detail of imported merits and flaws (#532).

    A Realm of Darkness export has no field for one, so an imported Ingrained
    Discipline or Folkloric Bane has none until staff give it here. Changes the
    pending import only, and is audited; the fingerprint the review page posts
    changes with it, so an open Approve form for the old sheet is refused.
    """
    draft = db.session.get(CharacterDraft, draft_id)
    if draft is None or draft.status != 'sheet_review':
        abort(404)
    back = redirect(url_for('cc_admin.sheet_import_review', draft_id=draft_id))
    try:
        char_data = json.loads(draft.character_data or '')
    except (json.JSONDecodeError, TypeError, ValueError):
        char_data = None
    if not isinstance(char_data, dict):
        flash('This import has no readable sheet to add details to.', 'danger')
        return back
    # The form must be the one for the sheet as stored now: a page opened before
    # another save would otherwise overwrite that save without its author seeing
    # it. The conditional UPDATE below covers a change landing mid-request.
    if _review_is_stale(draft):
        flash(_STALE_REVIEW.replace('Approval aborted.', 'Details not saved.'), 'danger')
        return back
    loaded = draft.character_data
    errors, changes = apply_import_details(char_data, request.form)
    if errors:
        flash('Details not saved: ' + '; '.join(errors) + '.', 'danger')
        return back
    if not changes:
        flash('No detail was changed.', 'info')
        return back
    actor = session.get('staff_user') or session.get('discord_name') or 'unknown'
    roster_row = db.session.get(DbCharacter, draft.roster_character_id) if draft.roster_character_id else None
    target = (roster_row.character_name if roster_row else draft.character_name) or ''
    # One UPDATE that also names the status and the sheet that was loaded, so an
    # approval (or another save) landing since then is not overwritten: the
    # approved sheet must never gain a detail nobody reviewed. The audit row is
    # staged in the same transaction, so a refused save leaves none.
    # Log-only: the import is not live yet and the Sheets mirror carries no
    # draft rows.
    result = db.session.execute(
        update(CharacterDraft)
        .where(CharacterDraft.id == draft_id,
               CharacterDraft.status == 'sheet_review',
               CharacterDraft.character_data == loaded)
        .values(character_data=json.dumps(char_data)),
    )
    if result.rowcount != 1:
        db.session.rollback()
        flash('This import changed or was decided while you were editing; '
              'details not saved. Review it again.', 'danger')
        return back
    db_service.stage_audit_row(
        staff_user=actor,
        action_type='sheet_import_detail_set',
        target=target,
        details=f'Sheet import {draft_id}: ' + '; '.join(changes),
    )
    db.session.commit()
    flash('Details saved.', 'success')
    return back


@bp.route('/cc-admin/sheet-imports/<draft_id>/approve', methods=['POST'])
@require_staff
def sheet_import_approve(draft_id):
    """Approve a pending sheet import: supersede the prior approved sheet and make this one live."""
    draft = db.session.get(CharacterDraft, draft_id)
    if draft is None or draft.status != 'sheet_review':
        abort(404)
    actor = session.get('staff_user') or session.get('discord_name') or 'unknown'

    # Same checks as approving a creator draft (#475): the sheet must be the one
    # reviewed, and Ingrained Discipline needs the Storyteller's explicit consent.
    if _review_is_stale(draft):
        flash(_STALE_REVIEW, 'danger')
        return redirect(url_for('cc_admin.sheet_import_review', draft_id=draft_id))
    # Text that cannot be encoded would go live and 500 the living sheet (#555).
    # Refused before anything is written; the import stays pending.
    text_problem = _stored_text_problem(draft)
    if text_problem:
        flash('Approval aborted: ' + UNENCODABLE_TEXT_MESSAGE.format(where=text_problem)
              + ' Deny the import so the player can submit a corrected one.', 'danger')
        return redirect(url_for('cc_admin.sheet_import_review', draft_id=draft_id))
    # An import the review page cannot be built for is damaged (#592): approving it would
    # replace the living sheet with it. The page shows no Approve form for one; this holds
    # against a stale or hand-built request, and is the page's own build, so what the page can
    # draw can be approved. The import stays pending, for staff to deny.
    if _import_review_context(draft) is None:
        flash('Approval aborted: this import\'s saved review data is damaged. '
              'Deny it and ask the player for a re-import.', 'danger')
        return redirect(url_for('cc_admin.sheet_import_review', draft_id=draft_id))
    consent_to, refusal = _ingrained_consent_check(_safe_char_data(draft))
    if refusal:
        flash(refusal, 'danger')
        return redirect(url_for('cc_admin.sheet_import_review', draft_id=draft_id))
    checks = restriction_check.sheet_checks(_safe_char_data(draft))
    unchecked, checked = restriction_check.refusal(checks, request.form), restriction_check.note(checks)
    if unchecked:
        flash(unchecked, 'danger')
        return redirect(url_for('cc_admin.sheet_import_review', draft_id=draft_id))

    replaced = None
    if draft.roster_character_id:
        prior = CharacterDraft.query.filter(
            CharacterDraft.roster_character_id == draft.roster_character_id,
            CharacterDraft.status == 'approved',
            CharacterDraft.id != draft.id,
        )
        # A write that changes nothing comes first: it takes the write lock, so the sheet read
        # after it is the one this approval replaces.
        prior.update({'status': 'approved'})
        replaced = prior.with_entities(CharacterDraft.character_data).limit(1).scalar()
        prior.update({'status': 'superseded'})

    # Spends approved since the import was made may have bought Ingrained powers it
    # predates: mark those that it holds, so they stay out of the rating (#530).
    approved_data = _safe_char_data(draft)
    if isinstance(approved_data, dict) and approved_data:
        roster_name = db.session.get(DbCharacter, draft.roster_character_id) if draft.roster_character_id else None
        reconcile_imported_sheet(approved_data, (roster_name.character_name if roster_name else draft.character_name) or '')
        for line in carry_links(replaced, approved_data):
            flash(f'Not carried over from the sheet it replaces: {line}. Set it on Edit Sheet.', 'warning')
        draft.character_data = json.dumps(approved_data)

    draft.status = 'approved'
    draft.approved_by = actor
    draft.approved_at = datetime.now(timezone.utc)
    # Every approval is audited, in the same commit as the sheet (it wrote none before
    # #475; AGENTS.md: a touched write path without an audit entry gets one). Log-only, like cc_draft_approve:
    # no Sheets mirror, because this only changes draft statuses, not a roster,
    # XP or ledger row the mirror carries.
    details = f'Approved sheet import {draft.id}'
    if consent_to is not None:
        details += f'; {_ingrained_consent_note(consent_to)}'
    if checked:
        details += f'; {checked}'
    # Target the linked roster character's current name: a rename does not touch
    # the import draft's own character_name, and the entry must follow renames of
    # this character only.
    roster_row = db.session.get(DbCharacter, draft.roster_character_id) if draft.roster_character_id else None
    stage_sheet_change(
        actor, 'sheet_import_approve',
        (roster_row.character_name if roster_row else draft.character_name) or '',
        details + ('. Changed from the sheet it replaced:' if replaced else '. It held:'),
        describe_sheet_change(replaced, draft.character_data),
    )
    db.session.commit()
    flash(f'Sheet import for "{draft.character_name or draft.id}" approved.', 'success')
    return redirect(url_for('cc_admin.sheet_import_list'))


@bp.route('/cc-admin/sheet-imports/<draft_id>/deny', methods=['POST'])
@require_staff
def sheet_import_deny(draft_id):
    """Deny a pending sheet import. The character's current approved sheet is untouched."""
    draft = db.session.get(CharacterDraft, draft_id)
    if draft is None or draft.status != 'sheet_review':
        abort(404)
    notes = (request.form.get('deny_notes') or '').strip()
    draft.status = 'denied'
    draft.revision_notes = notes
    db.session.commit()
    flash(f'Sheet import for "{draft.character_name or draft.id}" denied.', 'info')
    return redirect(url_for('cc_admin.sheet_import_list'))


@bp.route('/cc-admin/drafts/<draft_id>/delete', methods=['POST'])
@require_staff
def draft_delete(draft_id):
    """Permanently delete a character draft and optionally its roster entry."""
    draft = db.session.get(CharacterDraft, draft_id)
    if draft is None:
        abort(404)

    char_name = draft.character_name or str(draft_id)
    also_delete_roster = request.form.get('delete_roster') == '1'

    if also_delete_roster and draft.roster_character_id:
        roster_row = db.session.get(DbCharacter, draft.roster_character_id)
        if roster_row:
            if roster_row.active:
                flash('Deactivate the character on the roster before deleting.', 'danger')
                return redirect(url_for('cc_admin.draft_review', draft_id=draft_id))
            confirm = request.form.get('confirm_name', '').strip()
            if confirm.lower() != (roster_row.character_name or '').lower():
                flash('Confirmation name did not match — roster entry was NOT deleted.', 'danger')
                return redirect(url_for('cc_admin.draft_review', draft_id=draft_id))
            refusal = db_service.delete_refusal(roster_row)
            if refusal:
                flash(refusal, 'danger')
                return redirect(url_for('cc_admin.draft_review', draft_id=draft_id))
            db_service.stage_character_delete(roster_row)

    # An approved draft is the character's living sheet: deleting it alone, with the
    # character staying, is a change to their sheet and goes into the changelog.
    if draft.status == 'approved' and draft.roster_character_id and not also_delete_roster:
        owner = db.session.get(DbCharacter, draft.roster_character_id)
        if owner and lock_sheet(draft):
            stage_sheet_change(
                session.get('staff_user') or session.get('discord_name') or 'staff',
                'staff_sheet_delete', owner.character_name,
                'Staff deleted living character sheet. It held:',
                describe_sheet_change(draft.character_data, None),
            )

    db.session.delete(draft)
    db.session.commit()

    actor = session.get('discord_name') or 'staff'
    db_service.log_action(
        staff_user=actor,
        action_type='draft_deleted',
        target=char_name,
        details=f'Draft {draft_id} deleted' + (' + roster entry' if also_delete_roster else ''),
    )
    flash(f'Draft for "{char_name}" deleted.', 'success')
    return redirect(url_for('cc_admin.draft_list'))


@bp.route('/cc-admin/loresheets/<loresheet_id>/unban', methods=['POST'])
@require_staff
def loresheet_unban(loresheet_id):
    """Lift a loresheet ban."""
    row = CcRestriction.query.filter_by(
        component_type=COMPONENT_TYPE_LORESHEET,
        component_id=loresheet_id,
    ).first()
    if row:
        actor = session.get('staff_user') or session.get('discord_name') or 'unknown'
        db.session.delete(row)
        # Same commit as the unban, log-only (see loresheet_ban). Nothing to log
        # when there was no ban: nothing was written.
        db_service.stage_audit_row(
            staff_user=actor,
            action_type='cc_loresheet_restriction_removed',
            target=loresheet_id,
            details='Loresheet ban lifted' + (f'; reason was: {row.reason}' if row.reason else ''),
        )
        db.session.commit()
        flash(f'Loresheet "{loresheet_id}" unbanned.', 'success')
    return redirect(url_for('cc_admin.loresheet_list'))
