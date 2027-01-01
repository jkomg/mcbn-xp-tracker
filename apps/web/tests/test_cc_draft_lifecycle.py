"""Tests for the character-creation draft lifecycle: submit -> review -> roster.

This path had no automated coverage at all, despite being how every player
character enters the roster. The adjacent RoD sheet-import lifecycle (which
shares the CharacterDraft table but is a separate flow) is well covered by
test_sheet_import_approval.py — these tests give the creation flow the same
treatment, following that file's conventions.

"""

import json
import sqlite3
from datetime import datetime, timezone
from unittest.mock import patch

import pytest
from flask import Blueprint, Flask, get_flashed_messages
from sqlalchemy.exc import OperationalError

import app.blueprints.cc_admin as cc_admin_module
from app.blueprints.cc_admin import bp as cc_admin_bp
from app.blueprints.character_creator import bp as character_creator_bp
from app.db import CharacterDraft, DbAuditLog, DbCharacter, DbCharacterBackground, db
from app.db_errors import db_unavailable_response
from app.models import AGE_CATEGORIES, CLANS
from app.db_service import DBService
from app.turso_http import TursoUnavailableError
from tests.approve_helpers import approve_post

# require_staff redirects unauthenticated requests to 'dashboard.login'; the
# real dashboard blueprint applies limiter.limit(...) at import time, so a
# minimal stand-in registers just the endpoint name url_for needs. Same
# approach as test_sheet_import_approval.py.
_fake_dashboard_bp = Blueprint('dashboard', __name__)


@_fake_dashboard_bp.route('/login')
def login():
    return 'login', 200


def _app():
    app = Flask(__name__)
    app.config['TESTING'] = True
    app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    app.config['SECRET_KEY'] = 'test'
    # These cover the draft lifecycle, not the rollout gate, so open the
    # creator; the gate itself is covered in test_character_creation_gate.py.
    app.config['CHARACTER_CREATION_MODE'] = 'everyone'
    db.init_app(app)
    app.register_blueprint(cc_admin_bp)
    app.register_blueprint(character_creator_bp)
    app.register_blueprint(_fake_dashboard_bp)
    with app.app_context():
        db.create_all()
        # cc_admin does `from app import db_service` at import time, binding the
        # then-None singleton into its own namespace — so setting app.db_service
        # here would not reach it. Patch the blueprint module's attribute.
        cc_admin_module.db_service = DBService()
    return app


def _staff_client(app):
    client = app.test_client()
    with client.session_transaction() as sess:
        sess['authenticated'] = True
        sess['discord_name'] = 'teststaff'
    return client


def _player_client(app, discord_id='111'):
    client = app.test_client()
    with client.session_transaction() as sess:
        sess['authenticated'] = True
        sess['discord_id'] = discord_id
        sess['discord_name'] = 'testplayer'
    return client


_DEFAULT_DATA = {
    'sect': 'Camarilla',
    'clan': 'Toreador',
    'age_category': 'neonate',
    'cc_xp_budget': 60,
}


def _seed_draft(app, status='submitted', character_data=None, name='Fiona Vale',
                discord_id='111', roster_character_id=None):
    if character_data is None:
        character_data = json.dumps(_DEFAULT_DATA)
    with app.app_context():
        draft = CharacterDraft(
            player_discord_id=discord_id,
            character_name=name,
            status=status,
            roster_character_id=roster_character_id,
            character_data=character_data,
            submitted_at=datetime.now(timezone.utc) if status == 'submitted' else None,
        )
        db.session.add(draft)
        db.session.commit()
        return draft.id


# ── Player side: submit / resubmit ──────────────────────────────────────────

def test_submit_moves_draft_to_submitted():
    app = _app()
    draft_id = _seed_draft(app, status='draft')
    client = _player_client(app)
    res = client.post(f'/api/cc/characters/{draft_id}/submit')
    assert res.status_code == 200
    assert res.get_json()['status'] == 'submitted'
    with app.app_context():
        assert db.session.get(CharacterDraft, draft_id).submitted_at is not None


_IN_MEMORIAM = {'age_category': 'ancilla', 'in_memoriam': {'use_standard': False}, 'sect': 'Camarilla'}


def test_submit_refuses_in_memoriam():
    app = _app()
    draft_id = _seed_draft(app, status='draft', character_data=json.dumps(_IN_MEMORIAM))
    res = _player_client(app).post(f'/api/cc/characters/{draft_id}/submit')
    assert res.status_code == 422
    assert res.get_json()['code'] == 'creation_path_closed'
    with app.app_context():
        assert db.session.get(CharacterDraft, draft_id).status == 'draft'


@pytest.mark.parametrize('data', [
    {'age_category': 'mortal'},
    {'age_category': 'fledgling', 'sect': 'Anarch'},
    {'age_category': 'ghoul', 'sect': 'Camarilla'},
    {'age_category': 'neonate', 'sect': 'Camarilla'},
    {'age_category': 'ancilla', 'in_memoriam': {'use_standard': True}, 'sect': 'Camarilla'},
])
def test_submit_accepts_every_open_creation_path(data):
    app = _app()
    draft_id = _seed_draft(app, status='draft', character_data=json.dumps(data))
    res = _player_client(app).post(f'/api/cc/characters/{draft_id}/submit')
    assert res.status_code == 200


@pytest.mark.parametrize('status', ['draft', 'revision_requested'])
def test_submit_refuses_a_draft_over_its_starting_xp(status):
    """Potence 1-2 cost a Brujah 15 XP, but 21 after switching to Toreador."""
    powers = [{'kind': 'discipline', 'discipline': 'potence', 'name': n} for n in ('P1', 'P2')]
    data = {'age_category': 'neonate', 'clan': 'Brujah', 'cc_xp_budget': 500, 'sect': 'Anarch',
            'backgrounds': [{'name': 'Mawla', 'level': 1}], 'background_nicknames': {'Mawla': 'Ines'},
            # Mawla needs its story (#494) and a nickname, or that refusal would mask this one.
            'background_stories': {'Mawla': {'text': 'An old Brujah who owes my sire.'}},
            'disciplines': powers, 'cc_xp_purchases': powers}
    app = _app()
    client = _player_client(app)
    ok = _seed_draft(app, status=status, character_data=json.dumps(data))
    assert client.post(f'/api/cc/characters/{ok}/submit').status_code == 200

    over = _seed_draft(app, status=status, character_data=json.dumps({**data, 'clan': 'Toreador'}))
    res = client.post(f'/api/cc/characters/{over}/submit')
    assert res.status_code == 422
    assert res.get_json()['code'] == 'over_xp_budget'
    assert '6 XP over' in res.get_json()['error']
    with app.app_context():
        assert db.session.get(CharacterDraft, over).status == status


def test_closing_a_path_does_not_strand_a_draft_already_in_revision():
    app = _app()
    draft_id = _seed_draft(app, status='revision_requested',
                           character_data=json.dumps(_IN_MEMORIAM))
    res = _player_client(app).post(f'/api/cc/characters/{draft_id}/submit')
    assert res.status_code == 200


def _non_staff_client(app, discord_id='111'):
    """A real player session; _player_client's 'authenticated' flag means staff."""
    app.config['ALLOWED_DISCORD_IDS'] = set()
    client = app.test_client()
    with client.session_transaction() as sess:
        sess['discord_id'] = discord_id
    return client


@pytest.mark.parametrize('status', ['submitted', 'revision_requested'])
def test_player_cannot_move_a_draft_in_review_onto_a_closed_path(status):
    app = _app()
    standard = {'age_category': 'ancilla', 'in_memoriam': {'use_standard': True}}
    draft_id = _seed_draft(app, status=status, character_data=json.dumps(standard))
    res = _non_staff_client(app).put(f'/api/cc/characters/{draft_id}',
                                     json={'character_name': 'Changed',
                                           'character_data': _IN_MEMORIAM})
    assert res.status_code == 422
    assert res.get_json()['code'] == 'creation_path_closed'
    with app.app_context():
        draft = db.session.get(CharacterDraft, draft_id)
        assert json.loads(draft.character_data) == standard
        assert draft.character_name == 'Fiona Vale'


def test_player_can_still_edit_a_draft_accepted_before_the_path_closed():
    app = _app()
    draft_id = _seed_draft(app, status='revision_requested',
                           character_data=json.dumps(_IN_MEMORIAM))
    edited = {**_IN_MEMORIAM, 'clan': 'Nosferatu'}
    client = _non_staff_client(app)
    res = client.put(f'/api/cc/characters/{draft_id}', json={'character_data': edited})
    assert res.status_code == 200
    assert client.post(f'/api/cc/characters/{draft_id}/submit').status_code == 200


def test_submit_rejects_another_players_draft():
    """Ownership is enforced server-side, not just hidden in the UI."""
    app = _app()
    draft_id = _seed_draft(app, status='draft', discord_id='111')
    client = _player_client(app, discord_id='222')
    res = client.post(f'/api/cc/characters/{draft_id}/submit')
    assert res.status_code == 403
    with app.app_context():
        assert db.session.get(CharacterDraft, draft_id).status == 'draft'


def test_submit_rejects_already_approved_draft():
    app = _app()
    draft_id = _seed_draft(app, status='approved')
    client = _player_client(app)
    res = client.post(f'/api/cc/characters/{draft_id}/submit')
    assert res.status_code == 422


def test_revision_requested_draft_can_be_resubmitted():
    """The only 'send back' state is revision_requested, and it must be
    resubmittable — there is no terminal reject for creation drafts."""
    app = _app()
    draft_id = _seed_draft(app, status='revision_requested')
    client = _player_client(app)
    res = client.post(f'/api/cc/characters/{draft_id}/submit')
    assert res.status_code == 200
    assert res.get_json()['status'] == 'submitted'


# ── Staff side: request revision ────────────────────────────────────────────

def test_request_revision_sets_status_and_notes():
    app = _app()
    draft_id = _seed_draft(app)
    client = _staff_client(app)
    res = client.post(
        f'/cc-admin/drafts/{draft_id}/request-revision',
        data={'revision_notes': 'Clan does not match your background.'},
    )
    assert res.status_code in (200, 302)
    with app.app_context():
        draft = db.session.get(CharacterDraft, draft_id)
        assert draft.status == 'revision_requested'
        assert 'Clan does not match' in draft.revision_notes


def test_revision_notes_survive_resubmission():
    """Notes intentionally persist after the player resubmits, so the ST keeps
    the context of what they asked for."""
    app = _app()
    draft_id = _seed_draft(app)
    staff = _staff_client(app)
    staff.post(f'/cc-admin/drafts/{draft_id}/request-revision',
               data={'revision_notes': 'Please pick a different predator type.'})
    player = _player_client(app)
    player.post(f'/api/cc/characters/{draft_id}/submit')
    with app.app_context():
        draft = db.session.get(CharacterDraft, draft_id)
        assert draft.status == 'submitted'
        assert 'predator type' in draft.revision_notes


def test_request_revision_requires_staff():
    app = _app()
    draft_id = _seed_draft(app)
    res = app.test_client().post(f'/cc-admin/drafts/{draft_id}/request-revision',
                                 data={'revision_notes': 'nope'})
    assert res.status_code == 302  # redirected to login


# ── Staff side: approve -> roster ───────────────────────────────────────────

def test_approve_creates_roster_character():
    app = _app()
    draft_id = _seed_draft(app, name='Fiona Vale')
    client = _staff_client(app)
    res = approve_post(client, f'/cc-admin/drafts/{draft_id}/approve')
    assert res.status_code in (200, 302)
    with app.app_context():
        draft = db.session.get(CharacterDraft, draft_id)
        assert draft.status == 'approved'
        assert draft.approved_at is not None
        assert draft.approved_by
        row = DbCharacter.query.filter(
            DbCharacter.character_name.ilike('Fiona Vale')
        ).first()
        assert row is not None
        assert row.active is True
        assert draft.roster_character_id == row.id


def _ingrained(detail='Auspex'):
    flaw = {'name': 'Ingrained Discipline', 'level': 0, 'summary': 's', 'excludes': [], 'type': 'flaw'}
    if detail is not None:
        flaw['detail'] = detail
    return flaw


def _powers(discipline, n):
    return [{'name': f'{discipline} {i}', 'discipline': discipline, 'level': i} for i in range(1, n + 1)]


def _submit_with(flaws, disciplines, clan='Toreador'):
    """Submit a draft holding these flaws and Disciplines; return (response, app, draft_id)."""
    app = _app()
    data = {**_DEFAULT_DATA, 'clan': clan, 'flaws': flaws, 'disciplines': disciplines}
    draft_id = _seed_draft(app, status='draft', character_data=json.dumps(data))
    return _player_client(app).post(f'/api/cc/characters/{draft_id}/submit'), app, draft_id


def _assert_ingrained_refused(result, code):
    res, app, draft_id = result
    assert res.status_code == 422
    body = res.get_json()
    assert body['code'] == code
    assert body['error']
    with app.app_context():
        assert db.session.get(CharacterDraft, draft_id).status == 'draft'


@pytest.mark.parametrize('detail', [None, '', 'Sorcery'])
def test_submit_refuses_an_ingrained_discipline_with_no_known_discipline(detail):
    # #475: the Discipline choice is required.
    _assert_ingrained_refused(_submit_with([_ingrained(detail)], _powers('auspex', 3)), 'missing_ingrained_discipline')


def test_submit_refuses_an_ingrained_discipline_under_three_dots():
    _assert_ingrained_refused(_submit_with([_ingrained('Auspex')], _powers('auspex', 2)), 'ingrained_discipline_too_low')


def test_submit_refuses_an_ingrained_discipline_outside_the_clan():
    # Toreador: auspex, celerity, presence.
    _assert_ingrained_refused(_submit_with([_ingrained('Potence')], _powers('potence', 4)), 'ingrained_discipline_not_clan')


def test_submit_refuses_a_second_ingrained_discipline():
    held = _powers('auspex', 3) + _powers('celerity', 3)
    _assert_ingrained_refused(_submit_with([_ingrained('Auspex'), _ingrained('Celerity')], held), 'multiple_ingrained_disciplines')


# Discipline Affinity needs a detail since #538: the Discipline it opens.
_AFFINITY = {'name': 'Discipline Affinity', 'level': 1, 'summary': '', 'excludes': [], 'type': 'merit',
             'detail': 'Auspex'}


def _submit_thin_blood(flaw_detail, disciplines, merits):
    app = _app()
    data = {**_DEFAULT_DATA, 'clan': 'Thin-blood', 'flaws': [_ingrained(flaw_detail)],
            'disciplines': disciplines, 'merits': merits}
    draft_id = _seed_draft(app, status='draft', character_data=json.dumps(data))
    return _player_client(app).post(f'/api/cc/characters/{draft_id}/submit'), app, draft_id


def test_submit_refuses_a_thin_blood_without_discipline_affinity():
    _assert_ingrained_refused(_submit_thin_blood('Auspex', _powers('auspex', 3), []),
                              'ingrained_discipline_thin_blood')


def test_submit_refuses_a_thin_bloods_thin_blood_alchemy_even_with_affinity():
    _assert_ingrained_refused(
        _submit_thin_blood('Thin-Blood Alchemy', _powers('thin-blood alchemy', 3), [_AFFINITY]),
        'ingrained_discipline_thin_blood')


def test_submit_accepts_a_thin_blood_with_affinity_and_three_dots():
    res, _app_, _id = _submit_thin_blood('Auspex', _powers('auspex', 3), [_AFFINITY])
    assert res.status_code == 200


def test_submit_accepts_a_qualifying_ingrained_discipline():
    res, app, draft_id = _submit_with([_ingrained('Auspex')], _powers('auspex', 3))
    assert res.status_code == 200
    with app.app_context():
        assert db.session.get(CharacterDraft, draft_id).status == 'submitted'


def test_submit_accepts_any_held_discipline_for_a_caitiff():
    res, _app_, _id = _submit_with([_ingrained('Potence')], _powers('potence', 3), clan='Caitiff')
    assert res.status_code == 200


def test_submit_refuses_thin_blood_alchemy_for_a_caitiff():
    # Caitiff skip the clan limit, but their list (like the creator's picker) has no Alchemy.
    _assert_ingrained_refused(
        _submit_with([_ingrained('Thin-Blood Alchemy')], _powers('thin-blood alchemy', 3), clan='Caitiff'),
        'ingrained_discipline_not_clan',
    )


def test_submit_is_unchanged_for_a_draft_without_the_flaw():
    res, _app_, _id = _submit_with([], [])
    assert res.status_code == 200


def test_flaw_detail_survives_submit_and_staff_approval():
    # #475: the Discipline an Ingrained Discipline flaw applies to stays on the
    # stored sheet through submit and approval, for later purchases.
    app = _app()
    flaw = _ingrained('Auspex')
    data = {**_DEFAULT_DATA, 'flaws': [flaw], 'disciplines': _powers('auspex', 3)}
    draft_id = _seed_draft(app, status='draft', character_data=json.dumps(data))
    res = _player_client(app).post(f'/api/cc/characters/{draft_id}/submit')
    assert res.status_code == 200
    res = approve_post(_staff_client(app), f'/cc-admin/drafts/{draft_id}/approve',
                                  data={'ingrained_consent': '1'})
    assert res.status_code in (200, 302)
    with app.app_context():
        draft = db.session.get(CharacterDraft, draft_id)
        assert draft.status == 'approved'
        assert json.loads(draft.character_data)['flaws'] == [flaw]


def test_approve_copies_clan_and_derives_sect():
    app = _app()
    draft_id = _seed_draft(app, character_data=json.dumps(
        {'clan': 'Toreador', 'age_category': 'neonate'}))
    approve_post(_staff_client(app), f'/cc-admin/drafts/{draft_id}/approve')
    with app.app_context():
        row = DbCharacter.query.filter(
            DbCharacter.character_name.ilike('Fiona Vale')
        ).first()
        assert row.clan == 'Toreador'
        assert row.age_category == 'Neonate'  # normalized from 'neonate'
        assert row.sect == 'Camarilla'         # derived from the clan->sect map


def test_approve_normalizes_clan_spellings_the_creator_and_roster_disagree_on():
    """The SPA emits "Ministry"/"Thin-blood"; models.CLANS has "The Ministry"/
    "Thin-Blood". Approval used to copy the creator's spelling verbatim, so
    those characters were invisible to clan filters and would be rejected by
    the bot's own roster endpoint, which validates against CLANS."""
    app = _app()
    draft_id = _seed_draft(app, name='Serpent Sam', character_data=json.dumps(
        {'clan': 'Ministry', 'age_category': 'neonate'}))
    approve_post(_staff_client(app), f'/cc-admin/drafts/{draft_id}/approve')
    with app.app_context():
        row = DbCharacter.query.filter(
            DbCharacter.character_name.ilike('Serpent Sam')
        ).first()
        assert row.clan == 'The Ministry'
        assert row.clan in CLANS
        assert row.sect == 'Anarch'  # sect lookup still resolves after renaming


def test_approve_stores_ghoul_as_a_real_age_category():
    """'Ghoul' is offered by the creator and now present in AGE_CATEGORIES.
    It previously capitalized to a value the roster's own list did not contain,
    so player.py had to special-case it to stop ghouls reading as ancilla."""
    app = _app()
    draft_id = _seed_draft(app, name='Renfield Ray', character_data=json.dumps(
        {'clan': 'Ventrue', 'age_category': 'ghoul'}))
    approve_post(_staff_client(app), f'/cc-admin/drafts/{draft_id}/approve')
    with app.app_context():
        row = DbCharacter.query.filter(
            DbCharacter.character_name.ilike('Renfield Ray')
        ).first()
        assert row.age_category == 'Ghoul'
        assert row.age_category in AGE_CATEGORIES


def test_approve_files_a_mortal_under_the_mortal_clan():
    """Mortals are not asked for a clan, so the draft has none."""
    app = _app()
    draft_id = _seed_draft(app, name='Jane Doe', character_data=json.dumps(
        {'clan': '', 'age_category': 'mortal'}))
    approve_post(_staff_client(app), f'/cc-admin/drafts/{draft_id}/approve')
    with app.app_context():
        row = DbCharacter.query.filter_by(character_name='Jane Doe').first()
        assert (row.clan, row.age_category) == ('Mortal', 'Mortal')


def test_approve_stores_blank_clan_rather_than_an_unmatchable_one():
    """An unrecognised clan is stored empty — visibly wrong to staff — instead
    of a value no filter or validator will ever match."""
    app = _app()
    draft_id = _seed_draft(app, name='Mystery Mel', character_data=json.dumps(
        {'clan': 'Definitely Not A Clan', 'age_category': 'neonate'}))
    approve_post(_staff_client(app), f'/cc-admin/drafts/{draft_id}/approve')
    with app.app_context():
        row = DbCharacter.query.filter(
            DbCharacter.character_name.ilike('Mystery Mel')
        ).first()
        assert row.clan == ''


def test_approve_falls_back_to_neonate_for_an_unknown_age_category():
    app = _app()
    draft_id = _seed_draft(app, name='Odd Olive', character_data=json.dumps(
        {'clan': 'Brujah', 'age_category': 'methuselah'}))
    approve_post(_staff_client(app), f'/cc-admin/drafts/{draft_id}/approve')
    with app.app_context():
        row = DbCharacter.query.filter(
            DbCharacter.character_name.ilike('Odd Olive')
        ).first()
        assert row.age_category == 'Neonate'


def test_every_clan_the_creator_offers_normalizes_into_CLANS():
    """Guards against the two lists drifting apart again: every clan the SPA's
    clanNameSchema can emit must map onto a canonical roster clan."""
    from app.blueprints.cc_admin import normalize_cc_clan
    creator_clans = [
        'Brujah', 'Gangrel', 'Nosferatu', 'Malkavian', 'Tremere', 'Ventrue',
        'Toreador', 'Lasombra', 'Banu Haqim', 'Ministry', 'Ravnos', 'Tzimisce',
        'Hecata', 'Salubri', 'Caitiff', 'Thin-blood',
    ]
    for clan in creator_clans:
        normalized = normalize_cc_clan(clan)
        assert normalized in CLANS, f'{clan!r} normalized to {normalized!r}'


def test_every_clan_the_creator_offers_has_a_sect():
    from app.blueprints.cc_admin import _CLAN_SECT, normalize_cc_clan
    from app.models import SECTS
    creator_clans = [
        'Brujah', 'Gangrel', 'Nosferatu', 'Malkavian', 'Tremere', 'Ventrue',
        'Toreador', 'Lasombra', 'Banu Haqim', 'Ministry', 'Ravnos', 'Tzimisce',
        'Hecata', 'Salubri', 'Caitiff', 'Thin-blood',
    ]
    for clan in creator_clans:
        sect = _CLAN_SECT.get(normalize_cc_clan(clan).lower(), '')
        assert sect in SECTS, f'{clan!r} produced sect {sect!r}'


def test_approve_banks_unspent_starting_xp():
    """A neonate has a 15 XP budget; 9 spent on loresheets leaves 6 unspent,
    which the 5 XP cap trims to 5. That reaches the roster as creation_xp,
    which feeds total_xp directly in db_service._xp_totals."""
    app = _app()
    draft_id = _seed_draft(app, character_data=json.dumps({
        'clan': 'Toreador',
        'age_category': 'neonate',
        'cc_xp_budget': 15,
        'loresheet_purchases': [{'loresheet_id': 'descendant-of', 'dot': 1},
                                {'loresheet_id': 'descendant-of', 'dot': 2}],
    }))
    approve_post(_staff_client(app), f'/cc-admin/drafts/{draft_id}/approve')
    with app.app_context():
        row = DbCharacter.query.filter(
            DbCharacter.character_name.ilike('Fiona Vale')
        ).first()
        assert (row.creation_xp or 0) == 5


def test_approve_banks_only_the_unspent_remainder_under_the_cap():
    """Spending nearly the whole budget banks only what is left, not the cap."""
    app = _app()
    draft_id = _seed_draft(app, character_data=json.dumps({
        'clan': 'Toreador',
        'age_category': 'neonate',
        'cc_xp_budget': 15,
        # 4 + 1 dots = 12 + 3 = 15 spent... leave 2 unspent instead:
        'loresheet_purchases': [{'loresheet_id': 'a', 'dot': 4},
                                {'loresheet_id': 'b', 'dot': 1}],
        'cc_base_attributes': {'strength': 2},
        'attributes': {'strength': 2},
    }))
    approve_post(_staff_client(app), f'/cc-admin/drafts/{draft_id}/approve')
    with app.app_context():
        row = DbCharacter.query.filter(
            DbCharacter.character_name.ilike('Fiona Vale')
        ).first()
        assert (row.creation_xp or 0) == 0  # 12 + 3 = 15 spent, nothing left


def test_approve_counts_attribute_raises_against_the_budget():
    """Trait raises measured against the persisted v8 baseline count as spend,
    so they reduce what can be banked."""
    app = _app()
    draft_id = _seed_draft(app, character_data=json.dumps({
        'clan': 'Toreador',
        'age_category': 'ancilla',
        'cc_xp_budget': 35,
        'cc_base_attributes': {'strength': 2},
        'attributes': {'strength': 4},  # (3x5) + (4x5) = 35 spent
    }))
    approve_post(_staff_client(app), f'/cc-admin/drafts/{draft_id}/approve')
    with app.app_context():
        row = DbCharacter.query.filter(
            DbCharacter.character_name.ilike('Fiona Vale')
        ).first()
        assert (row.creation_xp or 0) == 0


def test_approve_caps_banked_xp_for_in_memoriam_ancilla():
    """The 5 XP cap applies on the era-derived In-Memoriam path too."""
    app = _app()
    draft_id = _seed_draft(app, character_data=json.dumps({
        'clan': 'Nosferatu',
        'age_category': 'ancilla',
        'cc_xp_budget': 0,
        'in_memoriam': {'use_standard': False, 'total_xp': 60, 'eras': []},
    }))
    approve_post(_staff_client(app), f'/cc-admin/drafts/{draft_id}/approve')
    with app.app_context():
        row = DbCharacter.query.filter(
            DbCharacter.character_name.ilike('Fiona Vale')
        ).first()
        assert (row.creation_xp or 0) == 5


def test_approve_grants_no_xp_to_zero_budget_ages():
    """Ghoul/Mortal/Fledgling get a 0 XP budget, so 0 is correct for them —
    this half of the rule already holds today."""
    app = _app()
    draft_id = _seed_draft(app, character_data=json.dumps(
        {'clan': 'Caitiff', 'age_category': 'fledgling', 'cc_xp_budget': 0}))
    approve_post(_staff_client(app), f'/cc-admin/drafts/{draft_id}/approve')
    with app.app_context():
        row = DbCharacter.query.filter(
            DbCharacter.character_name.ilike('Fiona Vale')
        ).first()
        assert (row.creation_xp or 0) == 0


def test_approve_links_existing_roster_row_instead_of_duplicating():
    app = _app()
    with app.app_context():
        existing = DbCharacter(character_name='Fiona Vale', age_category='Neonate',
                               active=True, player_discord='111')
        db.session.add(existing)
        db.session.commit()
        existing_id = existing.id
    draft_id = _seed_draft(app, name='Fiona Vale')
    approve_post(_staff_client(app), f'/cc-admin/drafts/{draft_id}/approve')
    with app.app_context():
        rows = DbCharacter.query.filter(
            DbCharacter.character_name.ilike('Fiona Vale')
        ).all()
        assert len(rows) == 1
        assert rows[0].id == existing_id
        assert db.session.get(CharacterDraft, draft_id).status == 'approved'


# ── Approval must not touch a roster row the player doesn't own ─────────────

def _roster_row(app, name='Fiona Vale', owner='222', mawla=4):
    """A roster character with a background worth protecting."""
    with app.app_context():
        row = DbCharacter(character_name=name, age_category='Neonate', active=True,
                          player_discord=owner)
        db.session.add(row)
        db.session.add(DbCharacterBackground(
            character_name=name, background_key='mawla', background_name='Mawla',
            dots_total=mawla, updated_by='test',
        ))
        db.session.commit()
        return row.id


def _draft_with_mawla(level=1):
    return json.dumps({**_DEFAULT_DATA, 'backgrounds': [{'name': 'Mawla', 'level': level}]})


def _approve(app, draft_id, data=None):
    """Post an approval; return (response, flashed messages)."""
    client = _staff_client(app)
    with client:
        res = approve_post(client, f'/cc-admin/drafts/{draft_id}/approve', data=data)
        return res, get_flashed_messages(with_categories=True)


def _assert_refused(app, res, messages, draft_id, *, mentions=None):
    assert res.status_code == 302
    assert res.headers['Location'].endswith(f'/cc-admin/drafts/{draft_id}')
    assert [category for category, _ in messages] == ['danger']
    if mentions:
        assert mentions in messages[0][1]
    with app.app_context():
        draft = db.session.get(CharacterDraft, draft_id)
        assert draft.status == 'submitted'
        assert draft.approved_at is None
        assert draft.approved_by in (None, '')


def _mawla_dots(app, name='Fiona Vale'):
    with app.app_context():
        return DbCharacterBackground.query.filter_by(
            character_name=name, background_key='mawla').one().dots_total


@pytest.mark.parametrize('draft_name', ['Fiona Vale', 'fiona vale'])
def test_approve_refuses_a_name_belonging_to_another_player(draft_name):
    app = _app()
    _roster_row(app, owner='222', mawla=4)
    draft_id = _seed_draft(app, name=draft_name, discord_id='111',
                           character_data=_draft_with_mawla(1))

    res, messages = _approve(app, draft_id)

    _assert_refused(app, res, messages, draft_id, mentions='another player')
    assert _mawla_dots(app) == 4
    with app.app_context():
        assert db.session.get(CharacterDraft, draft_id).roster_character_id is None


def test_approve_refuses_a_name_on_an_unclaimed_roster_row():
    """A blank owner isn't "nobody's": it can be a real character whose player
    never linked. The player can self-link it, after which approval goes through."""
    app = _app()
    _roster_row(app, owner='', mawla=4)
    draft_id = _seed_draft(app, discord_id='111', character_data=_draft_with_mawla(1))

    res, messages = _approve(app, draft_id)

    _assert_refused(app, res, messages, draft_id, mentions='not linked')
    assert _mawla_dots(app) == 4


def test_approve_refuses_a_draft_already_pointing_at_another_players_row():
    app = _app()
    row_id = _roster_row(app, name='Other Name', owner='222', mawla=4)
    draft_id = _seed_draft(app, name='Fiona Vale', discord_id='111',
                           roster_character_id=row_id,
                           character_data=_draft_with_mawla(1))

    res, messages = _approve(app, draft_id)

    _assert_refused(app, res, messages, draft_id, mentions='another player')
    assert _mawla_dots(app, 'Other Name') == 4


@pytest.mark.parametrize('draft_name', ['Fiona_Vale', 'Fiona%', '%'])
def test_approve_treats_like_wildcards_in_a_name_literally(draft_name):
    app = _app()
    existing_id = _roster_row(app, owner='222', mawla=4)
    draft_id = _seed_draft(app, name=draft_name, discord_id='111',
                           character_data=_draft_with_mawla(1))

    res, _ = _approve(app, draft_id)

    assert res.status_code == 302
    assert _mawla_dots(app) == 4
    with app.app_context():
        draft = db.session.get(CharacterDraft, draft_id)
        assert draft.status == 'approved'
        assert draft.roster_character_id != existing_id
        row = db.session.get(DbCharacter, draft.roster_character_id)
        assert row.character_name == draft_name
        assert row.player_discord == '111'


def test_approve_updates_the_players_own_row_under_its_roster_spelling():
    """Backgrounds are keyed by name, so writing them under the draft's casing
    would strand them on a character that doesn't exist."""
    app = _app()
    row_id = _roster_row(app, owner='111', mawla=4)
    draft_id = _seed_draft(app, name='fiona vale', discord_id='111',
                           character_data=_draft_with_mawla(2))

    res, _ = _approve(app, draft_id)

    assert res.status_code == 302
    assert _mawla_dots(app) == 2
    with app.app_context():
        draft = db.session.get(CharacterDraft, draft_id)
        assert draft.status == 'approved'
        assert draft.roster_character_id == row_id
        assert DbCharacterBackground.query.count() == 1


def test_approve_matches_non_ascii_names_the_way_the_database_compares_them():
    """SQLite's lower() is ASCII-only, so comparing it with Python's lower()
    would miss this row and then hit the unique constraint on insert."""
    app = _app()
    row_id = _roster_row(app, name='Élise', owner='111', mawla=4)
    draft_id = _seed_draft(app, name='Élise', discord_id='111')

    _approve(app, draft_id)

    with app.app_context():
        draft = db.session.get(CharacterDraft, draft_id)
        assert draft.status == 'approved'
        assert draft.roster_character_id == row_id


# ── Approved means the roster has it ────────────────────────────────────────

def test_approve_refuses_a_draft_with_no_name():
    app = _app()
    draft_id = _seed_draft(app, name='   ')

    res, messages = _approve(app, draft_id)

    _assert_refused(app, res, messages, draft_id, mentions='name')
    with app.app_context():
        assert DbCharacter.query.count() == 0


def test_failed_roster_creation_leaves_the_draft_unapproved(monkeypatch):
    app = _app()
    draft_id = _seed_draft(app, character_data=_draft_with_mawla(2))

    def boom(*_args, **_kwargs):
        raise RuntimeError('turso is having a moment')

    monkeypatch.setattr(cc_admin_module.db_service, 'add_character', boom)
    res, messages = _approve(app, draft_id)

    _assert_refused(app, res, messages, draft_id)
    with app.app_context():
        assert db.session.get(CharacterDraft, draft_id).roster_character_id is None
        assert DbCharacterBackground.query.count() == 0


def test_failure_after_roster_creation_rolls_the_roster_row_back():
    """add_character used to commit, saving the approval and the new character
    before backgrounds were looked at. A bad level then left it half-approved."""
    app = _app()
    draft_id = _seed_draft(app, character_data=json.dumps({
        **_DEFAULT_DATA, 'backgrounds': [{'name': 'Mawla', 'level': 'lots'}],
    }))

    res, messages = _approve(app, draft_id)

    _assert_refused(app, res, messages, draft_id)
    with app.app_context():
        assert DbCharacter.query.count() == 0
        assert DbCharacterBackground.query.count() == 0


def test_a_failed_approval_can_be_retried(monkeypatch):
    app = _app()
    draft_id = _seed_draft(app, character_data=_draft_with_mawla(2))

    def boom(*_args, **_kwargs):
        raise RuntimeError('turso is having a moment')

    with monkeypatch.context() as patched:
        patched.setattr(cc_admin_module.db_service, 'add_character', boom)
        _approve(app, draft_id)

    res, messages = _approve(app, draft_id)

    assert res.status_code == 302
    assert [category for category, _ in messages] == ['success']
    assert _mawla_dots(app) == 2
    with app.app_context():
        assert db.session.get(CharacterDraft, draft_id).status == 'approved'


def _app_with_outage_handling():
    """The part of app/__init__.py's handler that decides how an outage is answered."""
    app = _app()

    def handle(exc):
        response = db_unavailable_response(exc)
        if response is None:
            raise exc
        return response

    app.register_error_handler(OperationalError, handle)
    return app


def _commit_failing_with(monkeypatch, orig):
    def boom():
        raise OperationalError('COMMIT', {}, orig)

    monkeypatch.setattr(db.session, 'commit', boom)


def _turso_failure(may_have_applied):
    orig = TursoUnavailableError('Turso connection error: x')
    orig.may_have_applied = may_have_applied
    return orig


def test_turso_outage_before_anything_applied_answers_503(monkeypatch):
    app = _app_with_outage_handling()
    draft_id = _seed_draft(app)

    with monkeypatch.context() as patched:
        _commit_failing_with(patched, _turso_failure(may_have_applied=False))
        res, messages = _approve(app, draft_id)

    assert res.status_code == 503
    assert messages == []
    with app.app_context():
        assert db.session.get(CharacterDraft, draft_id).status == 'submitted'
        assert DbCharacter.query.count() == 0


def test_lost_commit_answer_is_not_reported_as_nothing_changed(monkeypatch):
    """The commit may have landed, so "the roster was not changed" could be false.
    It has to reach the generic handler, which records and alerts on it."""
    app = _app_with_outage_handling()
    draft_id = _seed_draft(app)

    with monkeypatch.context() as patched:
        _commit_failing_with(patched, _turso_failure(may_have_applied=True))
        with pytest.raises(OperationalError):
            _approve(app, draft_id)


def test_operational_error_turso_refused_reaches_the_generic_handler(monkeypatch):
    app = _app_with_outage_handling()
    draft_id = _seed_draft(app)

    with monkeypatch.context() as patched:
        _commit_failing_with(patched, sqlite3.OperationalError('Turso: no such table: t'))
        with pytest.raises(OperationalError):
            _approve(app, draft_id)


def test_outage_handling_survives_a_failing_rollback(monkeypatch):
    """Rollback fails too during an outage, and must not replace the commit's
    error: a rollback failure doesn't carry may_have_applied."""
    app = _app_with_outage_handling()
    draft_id = _seed_draft(app)

    def rollback_boom():
        raise OperationalError('ROLLBACK', {}, _turso_failure(may_have_applied=False))

    with monkeypatch.context() as patched:
        _commit_failing_with(patched, _turso_failure(may_have_applied=True))
        patched.setattr(db.session, 'rollback', rollback_boom)
        with pytest.raises(OperationalError) as info:
            _approve(app, draft_id)

    assert info.value.orig.may_have_applied is True


def test_retrying_an_approval_that_already_landed_adds_nothing():
    """What staff will do after a lost commit answer."""
    app = _app()
    draft_id = _seed_draft(app, character_data=_draft_with_mawla(2))

    _approve(app, draft_id)
    _, messages = _approve(app, draft_id)

    assert [category for category, _ in messages] == ['success']
    assert _mawla_dots(app) == 2
    with app.app_context():
        assert DbCharacter.query.count() == 1


def test_sheets_mirror_failure_does_not_undo_an_approval(monkeypatch):
    """Sheets is a best-effort mirror, and is only told once the row is committed."""
    app = _app()
    draft_id = _seed_draft(app)
    seen = []

    class BrokenSheets:
        def sync_add_character(self, char):
            with app.app_context():
                seen.append(DbCharacter.query.filter_by(
                    character_name=char.character_name).count())
            raise RuntimeError('sheets is down')

    monkeypatch.setattr(cc_admin_module, 'sheets_sync', BrokenSheets())
    res, messages = _approve(app, draft_id)

    assert res.status_code == 302
    assert [category for category, _ in messages] == ['success']
    assert seen == [1]
    with app.app_context():
        assert db.session.get(CharacterDraft, draft_id).status == 'approved'


def test_approve_requires_staff():
    app = _app()
    draft_id = _seed_draft(app)
    res = approve_post(app.test_client(), f'/cc-admin/drafts/{draft_id}/approve')
    assert res.status_code == 302
    with app.app_context():
        assert db.session.get(CharacterDraft, draft_id).status == 'submitted'


def test_approve_survives_malformed_character_data():
    """draft_approve guards its json.loads and falls back to {} — approval must
    not be blocked by a corrupt blob (contrast draft_list below)."""
    app = _app()
    draft_id = _seed_draft(app, character_data='{not valid json')
    res = approve_post(_staff_client(app), f'/cc-admin/drafts/{draft_id}/approve')
    assert res.status_code in (200, 302)
    with app.app_context():
        assert db.session.get(CharacterDraft, draft_id).status == 'approved'


# ── Pre-v7 schema drift ─────────────────────────────────────────────────────

def test_approve_of_pre_v7_draft_without_backgrounds_key():
    """Pre-v7 drafts keep everything in `merits` and have no `backgrounds` key.
    Approval must still succeed; background sync is simply a no-op. There is no
    schema_version gate on the Flask side, so this tolerance is load-bearing."""
    app = _app()
    draft_id = _seed_draft(app, character_data=json.dumps({
        'clan': 'Nosferatu',
        'age_category': 'neonate',
        'merits': [{'name': 'Status', 'level': 2}],
    }))
    res = approve_post(_staff_client(app), f'/cc-admin/drafts/{draft_id}/approve')
    assert res.status_code in (200, 302)
    with app.app_context():
        assert db.session.get(CharacterDraft, draft_id).status == 'approved'


# ── Known gap: unguarded json.loads in the staff drafts list ────────────────

def test_player_draft_list_tolerates_one_corrupt_draft():
    """Same guard on the player-facing API: a corrupt blob must degrade that
    draft to character_data=null, not lock the player out of every draft."""
    app = _app()
    _seed_draft(app, status='draft', name='Good Draft')
    _seed_draft(app, status='draft', name='Corrupt Draft',
                character_data='{not valid json')
    res = _player_client(app).get('/api/cc/characters')
    assert res.status_code == 200
    payload = res.get_json()
    assert len(payload) == 2
    by_name = {d['character_name']: d for d in payload}
    assert by_name['Corrupt Draft']['character_data'] is None
    assert by_name['Good Draft']['character_data']['clan'] == 'Toreador'


def test_draft_list_tolerates_one_corrupt_draft():
    """One corrupt character_data used to 500 the entire staff drafts list via
    a bare json.loads; _safe_char_data degrades that row to {} instead."""
    app = _app()
    _seed_draft(app, name='Good Draft')
    _seed_draft(app, name='Corrupt Draft', character_data='{not valid json')
    client = _staff_client(app)
    with patch('app.blueprints.cc_admin.render_template', return_value=''):
        res = client.get('/cc-admin/drafts')
    assert res.status_code == 200


# ── Storyteller consent to Ingrained Discipline at approval (#475) ──────────

def _submitted_with_ingrained(app, detail='Auspex', clan='Toreador'):
    data = {**_DEFAULT_DATA, 'clan': clan, 'flaws': [_ingrained(detail)],
            'disciplines': _powers('auspex', 3)}
    return _seed_draft(app, character_data=json.dumps(data))


def test_approve_refuses_ingrained_discipline_without_the_consent_box():
    app = _app()
    draft_id = _submitted_with_ingrained(app)
    res, messages = _approve(app, draft_id, None)
    _assert_refused(app, res, messages, draft_id, mentions="Storyteller's consent")
    assert 'Auspex' in messages[0][1]
    with app.app_context():
        assert DbCharacter.query.count() == 0


def test_approve_with_the_consent_box_records_it_in_the_audit_log():
    app = _app()
    draft_id = _submitted_with_ingrained(app)
    client = _staff_client(app)
    res = approve_post(client, f'/cc-admin/drafts/{draft_id}/approve',
                      data={'ingrained_consent': '1'})
    assert res.status_code == 302
    with app.app_context():
        draft = db.session.get(CharacterDraft, draft_id)
        assert draft.status == 'approved'
        assert json.loads(draft.character_data)['flaws'][0]['detail'] == 'Auspex'
        details = [r.details for r in DbAuditLog.query.filter_by(action_type='cc_draft_approve')]
        assert any('Storyteller consented to Ingrained Discipline (Auspex)' in d for d in details)


def test_approve_still_needs_consent_for_a_legacy_draft_with_no_discipline_chosen():
    app = _app()
    draft_id = _submitted_with_ingrained(app, detail=None)
    res, messages = _approve(app, draft_id, None)
    _assert_refused(app, res, messages, draft_id, mentions="Storyteller's consent")


def test_approve_without_the_flaw_needs_no_consent_and_logs_none():
    app = _app()
    draft_id = _seed_draft(app)
    res, _messages = _approve(app, draft_id)
    assert res.status_code == 302
    with app.app_context():
        assert db.session.get(CharacterDraft, draft_id).status == 'approved'
        details = [r.details for r in DbAuditLog.query.filter_by(action_type='cc_draft_approve')]
        assert details and not any('Ingrained' in d for d in details)


@pytest.mark.parametrize('value', ['false', '0', 'no', '', 'on', 'true', ' 1', 'yes'])
def test_approve_refuses_anything_but_the_checkboxs_own_value_as_consent(value):
    app = _app()
    draft_id = _submitted_with_ingrained(app)
    with app.test_client() as client:
        with client.session_transaction() as sess:
            sess['authenticated'] = True
            sess['discord_name'] = 'teststaff'
        res = approve_post(client, f'/cc-admin/drafts/{draft_id}/approve',
                          data={'ingrained_consent': value})
        messages = get_flashed_messages(with_categories=True)
    _assert_refused(app, res, messages, draft_id, mentions="Storyteller's consent")
    with app.app_context():
        assert DbCharacter.query.count() == 0
        assert not [r for r in DbAuditLog.query.filter_by(action_type='cc_draft_approve')]


def test_approve_with_the_box_ticked_records_consent_for_a_revision_requested_draft():
    app = _app()
    data = {**_DEFAULT_DATA, 'flaws': [_ingrained('Auspex')], 'disciplines': _powers('auspex', 3)}
    draft_id = _seed_draft(app, status='revision_requested', character_data=json.dumps(data))
    res = approve_post(_staff_client(app), f'/cc-admin/drafts/{draft_id}/approve',
                                  data={'ingrained_consent': '1'})
    assert res.status_code == 302
    with app.app_context():
        assert db.session.get(CharacterDraft, draft_id).status == 'approved'


# ── A player's later save of a draft in review (#475) ───────────────────────

def _real_player(app, discord_id='111'):
    """A player who is not staff. _player_client sets `authenticated`, which is_staff() reads as staff."""
    app.config['ALLOWED_DISCORD_IDS'] = []
    client = app.test_client()
    with client.session_transaction() as sess:
        sess['discord_id'] = discord_id
        sess['discord_name'] = 'testplayer'
    return client


def _put(client, draft_id, data):
    return client.put(f'/api/cc/characters/{draft_id}', json={'character_data': data})


def _sheet(flaws, disciplines, clan='Toreador', merits=None):
    return {**_DEFAULT_DATA, 'clan': clan, 'flaws': flaws, 'disciplines': disciplines,
            **({'merits': merits} if merits is not None else {})}


_QUALIFYING = _sheet([_ingrained('Auspex')], _powers('auspex', 3) + _powers('celerity', 3))


@pytest.mark.parametrize('status', ['submitted', 'revision_requested'])
@pytest.mark.parametrize('sheet,code', [
    (_sheet([_ingrained(None)], _powers('auspex', 3)), 'missing_ingrained_discipline'),
    (_sheet([_ingrained('Auspex'), _ingrained('Celerity')], _powers('auspex', 3) + _powers('celerity', 3)),
     'multiple_ingrained_disciplines'),
    (_sheet([_ingrained('Potence')], _powers('potence', 0)), 'ingrained_discipline_too_low'),
    (_sheet([_ingrained('Potence')], _powers('potence', 3)), 'ingrained_discipline_not_clan'),
    (_sheet([_ingrained('Auspex')], _powers('auspex', 3), clan='Thin-blood', merits=[]),
     'ingrained_discipline_thin_blood'),
])
def test_player_put_to_a_draft_in_review_refuses_each_ingrained_problem(status, sheet, code):
    app = _app()
    draft_id = _seed_draft(app, status=status, character_data=json.dumps(_QUALIFYING))
    res = _put(_real_player(app), draft_id, sheet)
    assert res.status_code == 422
    assert res.get_json()['code'] == code and res.get_json()['error']
    with app.app_context():
        stored = json.loads(db.session.get(CharacterDraft, draft_id).character_data)
        assert stored['flaws'][0]['detail'] == 'Auspex'


def test_player_put_to_a_draft_in_review_passes_when_it_still_qualifies():
    app = _app()
    draft_id = _seed_draft(app, character_data=json.dumps(_QUALIFYING))
    changed = _sheet([_ingrained('Celerity')], _powers('auspex', 3) + _powers('celerity', 3))
    assert _put(_real_player(app), draft_id, changed).status_code == 200
    with app.app_context():
        assert json.loads(db.session.get(CharacterDraft, draft_id).character_data)['flaws'][0]['detail'] == 'Celerity'


def test_player_put_to_a_draft_in_review_without_the_flaw_is_unchanged():
    app = _app()
    draft_id = _seed_draft(app, character_data=json.dumps(_QUALIFYING))
    assert _put(_real_player(app), draft_id, _sheet([], [])).status_code == 200


def test_autosave_of_a_plain_draft_is_not_held_to_the_check():
    # Mid-creation saves are often incomplete; only a draft in review is checked.
    app = _app()
    draft_id = _seed_draft(app, status='draft', character_data=json.dumps(_QUALIFYING))
    bad = _sheet([_ingrained(None)], [])
    assert _put(_real_player(app), draft_id, bad).status_code == 200


def test_staff_save_of_a_draft_in_review_is_not_held_to_the_check():
    app = _app()
    draft_id = _seed_draft(app, character_data=json.dumps(_QUALIFYING))
    waived = _sheet([_ingrained('Potence')], [])
    assert _put(_staff_client(app), draft_id, waived).status_code == 200


# ── The staff draft editor sets a detail (#531) ─────────────────────────────

_WAIVED = _sheet([_ingrained('Potence')], _powers('potence', 3))  # Toreador: not a clan Discipline
_FOLKLORIC = {'name': 'Folkloric Bane', 'level': 1, 'summary': 's', 'excludes': [],
              'type': 'flaw', 'detail': 'Silver'}


def _stored(app, draft_id):
    with app.app_context():
        return json.loads(db.session.get(CharacterDraft, draft_id).character_data)


def _saves(app):
    with app.app_context():
        return [r.details for r in DbAuditLog.query.filter_by(action_type='cc_draft_save')]


@pytest.mark.parametrize('status', ['draft', 'submitted', 'revision_requested'])
def test_staff_may_save_a_waived_ingrained_discipline_the_player_may_not(status):
    app = _app()
    draft_id = _seed_draft(app, status=status, character_data=json.dumps(_QUALIFYING))
    assert _put(_staff_client(app), draft_id, _WAIVED).status_code == 200
    assert _stored(app, draft_id)['flaws'][0]['detail'] == 'Potence'
    if status != 'draft':
        # The same sheet from the player is still refused, and changes nothing.
        other = _seed_draft(app, status=status, character_data=json.dumps(_QUALIFYING))
        res = _put(_real_player(app), other, _WAIVED)
        assert res.status_code == 422
        assert res.get_json()['code'] == 'ingrained_discipline_not_clan'
        assert _stored(app, other)['flaws'][0]['detail'] == 'Auspex'


def test_staff_may_save_a_discipline_held_under_three_dots():
    app = _app()
    draft_id = _seed_draft(app, character_data=json.dumps(_QUALIFYING))
    low = _sheet([_ingrained('Celerity')], _powers('celerity', 1))
    assert _put(_staff_client(app), draft_id, low).status_code == 200
    assert _stored(app, draft_id)['flaws'][0]['detail'] == 'Celerity'


def test_a_staff_set_detail_on_another_merit_is_kept_and_a_players_blank_is_refused():
    app = _app()
    first = _sheet([_FOLKLORIC], [])
    draft_id = _seed_draft(app, character_data=json.dumps(first))
    changed = _sheet([{**_FOLKLORIC, 'detail': 'Running water'}], [])
    assert _put(_staff_client(app), draft_id, changed).status_code == 200
    assert _stored(app, draft_id)['flaws'][0]['detail'] == 'Running water'
    blank = _sheet([{**_FOLKLORIC, 'detail': ''}], [])
    res = _put(_real_player(app), draft_id, blank)
    assert res.status_code == 422 and res.get_json()['code'] == 'missing_merit_detail'


def test_a_staff_detail_change_lands_in_the_save_audit_and_a_plain_save_does_not():
    app = _app()
    draft_id = _seed_draft(app, character_data=json.dumps(_QUALIFYING))
    staff = _staff_client(app)
    assert _put(staff, draft_id, _WAIVED).status_code == 200
    assert _put(staff, draft_id, _WAIVED).status_code == 200  # nothing changed this time
    saves = _saves(app)
    assert len(saves) == 2
    assert 'detail changes: Ingrained Discipline: Auspex -> Potence' in saves[0]
    assert 'detail changes' not in saves[1]
    # The audit names details, never the sheet.
    assert 'character_data' not in saves[0] and 'disciplines' not in saves[0]


def test_a_legacy_surrogate_in_the_old_detail_does_not_break_the_save_or_audit():
    app = _app()
    old = {**_FOLKLORIC, 'detail': 'Sil\ud800ver'}
    with app.app_context():
        draft = CharacterDraft(player_discord_id='111', character_name='Fiona Vale', status='submitted',
                               character_data=json.dumps(_sheet([old], []), ensure_ascii=True),
                               submitted_at=datetime.now(timezone.utc))
        db.session.add(draft)
        db.session.commit()
        draft_id = draft.id
    changed = _sheet([{**_FOLKLORIC, 'detail': 'Silver'}], [])
    assert _put(_staff_client(app), draft_id, changed).status_code == 200
    assert _stored(app, draft_id)['flaws'][0]['detail'] == 'Silver'
    saves = _saves(app)
    assert len(saves) == 1 and 'Folkloric Bane:' in saves[0] and '-> Silver' in saves[0]


def test_a_staff_text_detail_change_is_audited():
    app = _app()
    draft_id = _seed_draft(app, character_data=json.dumps(_sheet([_FOLKLORIC], [])))
    changed = _sheet([{**_FOLKLORIC, 'detail': 'Running water'}], [])
    assert _put(_staff_client(app), draft_id, changed).status_code == 200
    assert 'detail changes: Folkloric Bane: Silver -> Running water' in _saves(app)[0]


# ── Approval is of the data staff reviewed (#475) ───────────────────────────

def _fingerprint(app, draft_id):
    from app.blueprints.cc_admin import review_fingerprint
    with app.app_context():
        return review_fingerprint(db.session.get(CharacterDraft, draft_id))


def _approve_with(app, draft_id, fingerprint, consent=True):
    data = {'reviewed_fingerprint': fingerprint}
    if consent:
        data['ingrained_consent'] = '1'
    return _approve(app, draft_id, data)


def _assert_nothing_recorded(app, draft_id, res, messages, status='submitted'):
    assert res.status_code == 302
    assert [c for c, _ in messages] == ['danger']
    assert 'changed since you opened the review' in messages[0][1]
    with app.app_context():
        draft = db.session.get(CharacterDraft, draft_id)
        assert draft.status == status
        assert draft.approved_at is None and not draft.approved_by
        assert DbCharacter.query.count() == 0
        assert not DbAuditLog.query.filter_by(action_type='cc_draft_approve').all()


def test_a_players_change_after_the_review_opened_is_refused():
    # The reviewed Auspex draft; the player switches to Celerity (still valid).
    app = _app()
    draft_id = _seed_draft(app, character_data=json.dumps(_QUALIFYING))
    seen = _fingerprint(app, draft_id)
    changed = _sheet([_ingrained('Celerity')], _powers('auspex', 3) + _powers('celerity', 3))
    assert _put(_real_player(app), draft_id, changed).status_code == 200
    _assert_nothing_recorded(app, draft_id, *_approve_with(app, draft_id, seen))


def test_a_staff_editor_change_after_the_review_opened_is_refused():
    app = _app()
    draft_id = _seed_draft(app, character_data=json.dumps(_QUALIFYING))
    seen = _fingerprint(app, draft_id)
    assert _put(_staff_client(app), draft_id, _sheet([_ingrained('Potence')], [])).status_code == 200
    _assert_nothing_recorded(app, draft_id, *_approve_with(app, draft_id, seen))


def test_a_second_ingrained_entry_appended_after_the_review_opened_is_refused():
    app = _app()
    draft_id = _seed_draft(app, character_data=json.dumps(_QUALIFYING))
    seen = _fingerprint(app, draft_id)
    two = _sheet([_ingrained('Auspex'), _ingrained('Celerity')], _powers('auspex', 3) + _powers('celerity', 3))
    assert _put(_staff_client(app), draft_id, two).status_code == 200
    _assert_nothing_recorded(app, draft_id, *_approve_with(app, draft_id, seen))


def test_a_flaw_added_or_removed_after_the_review_opened_is_refused():
    app = _app()
    draft_id = _seed_draft(app, character_data=json.dumps(_sheet([], [])))
    seen = _fingerprint(app, draft_id)
    assert _put(_staff_client(app), draft_id, _QUALIFYING).status_code == 200
    _assert_nothing_recorded(app, draft_id, *_approve_with(app, draft_id, seen))

    app = _app()
    draft_id = _seed_draft(app, character_data=json.dumps(_QUALIFYING))
    seen = _fingerprint(app, draft_id)
    assert _put(_real_player(app), draft_id, _sheet([], [])).status_code == 200
    _assert_nothing_recorded(app, draft_id, *_approve_with(app, draft_id, seen))


def test_a_save_after_the_approval_is_refused_not_applied():
    app = _app()
    draft_id = _seed_draft(app, character_data=json.dumps(_QUALIFYING))
    res, _messages = _approve_with(app, draft_id, _fingerprint(app, draft_id))
    assert res.status_code == 302
    changed = _sheet([_ingrained('Celerity')], _powers('auspex', 3) + _powers('celerity', 3))
    assert _put(_real_player(app), draft_id, changed).status_code == 422  # approved: locked
    with app.app_context():
        assert json.loads(db.session.get(CharacterDraft, draft_id).character_data)['flaws'][0]['detail'] == 'Auspex'


def test_matching_fingerprint_approves_and_the_audit_names_the_reviewed_discipline():
    app = _app()
    draft_id = _seed_draft(app, character_data=json.dumps(_QUALIFYING))
    res, _messages = _approve_with(app, draft_id, _fingerprint(app, draft_id))
    assert res.status_code == 302
    with app.app_context():
        assert db.session.get(CharacterDraft, draft_id).status == 'approved'
        assert any('consented to Ingrained Discipline (Auspex)' in r.details
                   for r in DbAuditLog.query.filter_by(action_type='cc_draft_approve'))


def test_the_consent_audit_lists_every_ingrained_entry():
    app = _app()
    two = _sheet([_ingrained('Auspex'), _ingrained('Celerity')], _powers('auspex', 3) + _powers('celerity', 3))
    draft_id = _seed_draft(app, character_data=json.dumps(two))
    res, _messages = _approve_with(app, draft_id, _fingerprint(app, draft_id))
    assert res.status_code == 302
    with app.app_context():
        assert any('consented to Ingrained Discipline (Auspex, Celerity)' in r.details
                   for r in DbAuditLog.query.filter_by(action_type='cc_draft_approve'))


def test_a_draft_without_the_flaw_approves_with_its_fingerprint():
    app = _app()
    draft_id = _seed_draft(app)
    res, _messages = _approve_with(app, draft_id, _fingerprint(app, draft_id), consent=False)
    assert res.status_code == 302
    with app.app_context():
        assert db.session.get(CharacterDraft, draft_id).status == 'approved'


@pytest.mark.parametrize('value', ['', 'not-a-hash'])
def test_approval_refuses_a_wrong_or_wrong_fingerprint_even_without_the_flaw(value):
    app = _app()
    draft_id = _seed_draft(app)
    res, messages = _approve(app, draft_id, {'reviewed_fingerprint': value})
    _assert_nothing_recorded(app, draft_id, res, messages)


def test_approval_refuses_a_post_with_no_fingerprint_at_all():
    # A plain post, as a stale or hand-built form would send it.
    app = _app()
    draft_id = _seed_draft(app)
    with _staff_client(app) as client:
        res = client.post(f'/cc-admin/drafts/{draft_id}/approve', data={'ingrained_consent': '1'})
        messages = get_flashed_messages(with_categories=True)
    _assert_nothing_recorded(app, draft_id, res, messages)


# ── Trade Among Equals: a saved pick that stops qualifying (#480) ────────────

_REAL_CATALOG = cc_admin_module._CATALOG_JSON  # before the autouse stand-in replaces it
_TRADE_ANIMALISM = {'low-clan:4:1': {'pick': 0}}  # option 0 of the pick is Animalism


@pytest.fixture()
def real_catalog(monkeypatch):
    import os
    assert os.path.exists(_REAL_CATALOG) or os.environ.get('REQUIRE_LORESHEET_CATALOG') != '1', 'run npm run catalog'
    if not os.path.exists(_REAL_CATALOG):
        pytest.skip('needs the catalogue (npm run catalog in apps/character-app)')
    monkeypatch.setattr(cc_admin_module, '_CATALOG_JSON', _REAL_CATALOG)
    cc_admin_module._read_loresheet_catalog.cache_clear()
    yield
    cc_admin_module._read_loresheet_catalog.cache_clear()


def _trade_draft(clan='Brujah', purchases=('animalism',), choices=_TRADE_ANIMALISM):
    bought = [{'kind': 'discipline', 'discipline': d, 'name': f'{d} 1'} for d in purchases]
    return {
        'clan': clan, 'age_category': 'ancilla', 'sect': 'Anarch',
        'predatorType': {'name': 'Osiris', 'pickedDiscipline': 'presence'},
        'disciplines': [{'discipline': p['discipline'], 'name': p['name'], 'level': 1} for p in bought],
        'cc_xp_purchases': bought,
        'loresheet_purchases': [{'loresheet_id': 'low-clan', 'dot': 4}],
        'loresheet_choices': choices,
    }


def test_a_saved_trade_pick_that_stops_qualifying_blocks_submission_and_gives_no_discount(real_catalog):
    from app.cc_xp import purchase_rows
    lifecycle_app = _app()
    draft_id = _seed_draft(lifecycle_app, status='draft', character_data=json.dumps(_trade_draft()))
    player = _player_client(lifecycle_app)

    # The pick is valid for a Brujah: Animalism is priced in-clan, and submitting works.
    with lifecycle_app.app_context():
        assert [r['cost'] for r in purchase_rows(_trade_draft())] == [5]

    # The reviewer's sequence: change clan to Gangrel (Animalism is now in clan), buy Obfuscate.
    changed = _trade_draft(clan='Gangrel', purchases=('animalism', 'obfuscate'))
    assert player.put(f'/api/cc/characters/{draft_id}', json={'character_data': changed}).status_code == 200
    with lifecycle_app.app_context():
        costs = {r['label'].split()[0]: r['cost'] for r in purchase_rows(changed)}
    assert costs['Obfuscate'] == 7  # not the in-clan ×5: the stale pick gives nobody the discount

    res = player.post(f'/api/cc/characters/{draft_id}/submit')
    assert res.status_code == 422
    body = res.get_json()
    assert body['code'] == 'missing_loresheet_choices'
    assert any('Animalism no longer qualifies' in m for m in body['missing'])
    with lifecycle_app.app_context():
        assert db.session.get(CharacterDraft, draft_id).status == 'draft'

    # Naming a valid Discipline again restores the discount and lets it submit.
    repicked = {**changed, 'loresheet_choices': {'low-clan:4:1': {'pick': 6}}}  # Obfuscate
    assert player.put(f'/api/cc/characters/{draft_id}', json={'character_data': repicked}).status_code == 200
    with lifecycle_app.app_context():
        assert {r['label'].split()[0]: r['cost'] for r in purchase_rows(repicked)}['Obfuscate'] == 5
    assert player.post(f'/api/cc/characters/{draft_id}/submit').status_code == 200


def test_a_valid_trade_pick_submits(real_catalog):
    lifecycle_app = _app()
    draft_id = _seed_draft(lifecycle_app, status='draft', character_data=json.dumps(_trade_draft()))
    assert _player_client(lifecycle_app).post(f'/api/cc/characters/{draft_id}/submit').status_code == 200


def test_a_legacy_draft_with_no_trade_choice_is_still_asked_to_pick(real_catalog):
    lifecycle_app = _app()
    draft_id = _seed_draft(lifecycle_app, status='draft', character_data=json.dumps(_trade_draft(choices={})))
    res = _player_client(lifecycle_app).post(f'/api/cc/characters/{draft_id}/submit')
    assert res.status_code == 422
    assert res.get_json()['code'] == 'missing_loresheet_choices'


# ── Saves to a draft in review can't reopen a loresheet choice (#480) ─────────

_MAWLA = [{'name': 'Mawla', 'level': 1}]


def _saved(app, draft_id):
    with app.app_context():
        return json.loads(db.session.get(CharacterDraft, draft_id).character_data)


def test_a_player_cannot_break_the_trade_pick_after_submitting(real_catalog):
    """The reviewer's sequence: submit with a Mawla and the pick, then PUT a malformed pick
    and drop the Mawla, which would price Obfuscate at x5 through the first-bought fallback."""
    from app.cc_xp import purchase_rows
    lifecycle_app = _app()
    submitted = {**_trade_draft(purchases=('obfuscate',)), 'backgrounds': _MAWLA, 'background_nicknames': {'Mawla': 'Ines'},
                 'background_stories': {'Mawla': {'text': 'A patient Nosferatu.'}}}
    draft_id = _seed_draft(lifecycle_app, status='draft', character_data=json.dumps(submitted))
    player = _real_player(lifecycle_app)
    res = player.post(f'/api/cc/characters/{draft_id}/submit')
    assert res.status_code == 200, res.get_json()
    with lifecycle_app.app_context():
        assert [(r['cost'], r['teacher']) for r in purchase_rows(submitted)] == [(7, 'Mawla')]

    broken = {**submitted, 'backgrounds': [], 'loresheet_choices': {'low-clan:4:1': {'pick': 99}}}
    res = _put(player, draft_id, broken)
    assert res.status_code == 422
    assert res.get_json()['code'] == 'missing_loresheet_choices'
    assert _saved(lifecycle_app, draft_id) == submitted
    with lifecycle_app.app_context():
        assert db.session.get(CharacterDraft, draft_id).status == 'submitted'
        # Nothing was stored, so the draft still prices as submitted.
        assert [(r['cost'], r['teacher']) for r in purchase_rows(_saved(lifecycle_app, draft_id))] == [(7, 'Mawla')]


@pytest.mark.parametrize('status', ['submitted', 'revision_requested'])
@pytest.mark.parametrize('choices', [
    {'low-clan:4:1': {'pick': 99}},        # out of range
    {'low-clan:4:1': {}},                  # entry with no pick
    {},                                    # no entry: still an open choice
    {'low-clan:4:1': {'pick': 0}},         # Animalism: stale once the clan is Gangrel (below)
])
def test_a_players_save_to_a_draft_in_review_refuses_an_open_trade_pick(real_catalog, status, choices):
    lifecycle_app = _app()
    stored = _trade_draft()
    draft_id = _seed_draft(lifecycle_app, status=status, character_data=json.dumps(stored))
    incoming = {**stored, 'loresheet_choices': choices}
    if choices == {'low-clan:4:1': {'pick': 0}}:
        incoming['clan'] = 'Gangrel'
    res = _put(_real_player(lifecycle_app), draft_id, incoming)
    assert res.status_code == 422
    assert res.get_json()['code'] == 'missing_loresheet_choices'
    assert _saved(lifecycle_app, draft_id) == stored


@pytest.mark.parametrize('status', ['submitted', 'revision_requested'])
def test_a_valid_save_to_a_draft_in_review_passes(real_catalog, status):
    lifecycle_app = _app()
    draft_id = _seed_draft(lifecycle_app, status=status, character_data=json.dumps(_trade_draft()))
    changed = _trade_draft(purchases=('animalism', 'obfuscate'), choices={'low-clan:4:1': {'pick': 6}})
    assert _put(_real_player(lifecycle_app), draft_id, changed).status_code == 200
    assert _saved(lifecycle_app, draft_id) == changed


def test_staff_and_plain_drafts_save_an_open_trade_pick(real_catalog):
    lifecycle_app = _app()
    broken = {**_trade_draft(), 'loresheet_choices': {'low-clan:4:1': {'pick': 99}}}
    in_review = _seed_draft(lifecycle_app, status='submitted', character_data=json.dumps(_trade_draft()))
    assert _put(_staff_client(lifecycle_app), in_review, broken).status_code == 200
    # An ordinary autosave on a plain draft is not held to it either.
    plain = _seed_draft(lifecycle_app, status='draft', character_data=json.dumps(_trade_draft()))
    assert _put(_real_player(lifecycle_app), plain, broken).status_code == 200
    assert _saved(lifecycle_app, plain) == broken


def test_an_autosave_with_an_open_trade_pick_cannot_race_a_submit(real_catalog):
    """A plain-draft autosave is not checked for open choices. If a submit lands
    between that check and the write, the open pick must not end up submitted:
    the save is bound to the status it was loaded with, so it conflicts."""
    from tests.test_cc_draft_atomic_save import _flip_status_before_the_update
    lifecycle_app = _app()
    stored = _trade_draft()
    draft_id = _seed_draft(lifecycle_app, status='draft', character_data=json.dumps(stored))
    broken = {**stored, 'loresheet_choices': {'low-clan:4:1': {'pick': 99}}}
    fired, remove = _flip_status_before_the_update(lifecycle_app, draft_id)
    try:
        res = _put(_real_player(lifecycle_app), draft_id, broken)
    finally:
        remove()
    assert fired
    assert res.status_code == 409
    assert res.get_json()['code'] == 'draft_status_conflict'
    assert _saved(lifecycle_app, draft_id) == stored


def test_an_autosave_with_valid_choices_still_lands_across_a_submit(real_catalog):
    from tests.test_cc_draft_atomic_save import _flip_status_before_the_update
    lifecycle_app = _app()
    draft_id = _seed_draft(lifecycle_app, status='draft', character_data=json.dumps(_trade_draft()))
    changed = _trade_draft(purchases=('animalism', 'obfuscate'))
    fired, remove = _flip_status_before_the_update(lifecycle_app, draft_id)
    try:
        res = _put(_real_player(lifecycle_app), draft_id, changed)
    finally:
        remove()
    assert fired
    assert res.status_code == 200
    assert _saved(lifecycle_app, draft_id) == changed


def test_approval_lists_only_the_specialties_staff_changed():
    """The names are stored in lower case on approval; that alone is not a staff change."""
    stored = [{'skill': 'firearms', 'name': 'Quick Draw '}, {'skill': 'occult', 'name': 'Rituals'}]
    for typed, listed in (('Rituals', None), ('Wards', 'wards')):
        app = _app()
        draft_id = _seed_draft(app, status='submitted', name='Fiona Vale', character_data=json.dumps(
            {**_DEFAULT_DATA, 'skillSpecialties': stored}))
        approve_post(_staff_client(app), f'/cc-admin/drafts/{draft_id}/approve', data={
            'specialty_0_skill': 'firearms', 'specialty_0_name': 'Quick Draw ',
            'specialty_1_skill': 'occult', 'specialty_1_name': typed})
        with app.app_context():
            details = DbAuditLog.query.filter_by(action_type='cc_draft_approve').one().details
        if listed is None:
            assert 'staff changed' not in details
        else:
            assert 'staff changed on approval' in details and listed in details and 'uick' not in details
