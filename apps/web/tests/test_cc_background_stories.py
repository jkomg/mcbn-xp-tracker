"""Background and flaw write-ups (#494): required to submit, shown to staff.

The submit refusal is exercised through the real player route, and the staff
section through the real review template (base.html stubbed, as in
test_cc_draft_review_page.py).
"""

import json
from pathlib import Path

import pytest

from flask_migrate import Migrate, downgrade, stamp, upgrade
from sqlalchemy import text

from app.cc_background_stories import (
    GROUPS,
    SPHERES,
    missing_stories,
    required_groups,
    review_rows,
    roster_backgrounds,
)
from app.db import CharacterDraft, DbCharacter, DbCharacterBackground, db
from tests.test_cc_draft_lifecycle import _app, _player_client, _seed_draft, _staff_client
from tests.test_roster_blanks_view import _staff
from tests.test_roster_blanks_view import app as roster_page_app  # noqa: F401  (pytest fixture)
from tests.test_cc_draft_review_page import _review_page
from tests.test_cc_draft_review_page import app as review_app  # noqa: F401  (pytest fixture)
from tests.approve_helpers import approve_post


def _pick(name, level=1, kind='merit'):
    return {'name': name, 'level': level, 'summary': '', 'excludes': [], 'type': kind}


# ── Rules ────────────────────────────────────────────────────────────────────

def test_rules_files_load_with_unique_group_keys_and_names():
    keys = [g['key'] for g in GROUPS]
    names = [n for g in GROUPS for n in g['names']]
    assert len(keys) == len(set(keys))
    assert len(names) == len(set(names))
    assert len(SPHERES) == 15
    assert all(len(levels) == 5 for levels in SPHERES.values())
    assert {g['key'] for g in GROUPS if g.get('sphere')} == {'Allies', 'Contacts', 'Influence'}


def test_required_groups_reads_every_pick_list_and_merges_allies():
    data = {
        'backgrounds': [_pick('Allies: Effectiveness', 3), _pick('Allies: Reliability', 1)],
        'merits': [_pick('Linguistics')],
        'flaws': [_pick('Shunned', 1, 'flaw')],
        'predatorType': {'pickedMeritsAndFlaws': [_pick('Herd', 2)]},
    }
    required = required_groups(data)
    assert [r['group']['key'] for r in required] == ['Allies', 'Herd', 'Shunned']
    assert required[0]['level'] == 3
    assert [p['name'] for p in required[0]['picks']] == ['Allies: Effectiveness', 'Allies: Reliability']


@pytest.mark.parametrize('data', [None, 'nonsense', {}, {'backgrounds': 'x', 'flaws': [None, 3]}])
def test_malformed_drafts_need_nothing_and_do_not_crash(data):
    assert missing_stories(data) == []


def test_missing_stories_needs_text_and_a_known_sphere():
    base = {'backgrounds': [_pick('Influence', 2), _pick('Resources', 1)]}
    assert missing_stories(base) == ['Influence', 'Resources']
    assert missing_stories({**base, 'background_stories': {
        'Influence': {'text': 'City council aide.', 'sphere': 'Astrology'},
        'Resources': {'text': '  '},
    }}) == ['Influence', 'Resources']
    assert missing_stories({**base, 'background_stories': {
        'Influence': {'text': 'City council aide.', 'sphere': 'Political'},
        'Resources': {'text': 'Bartending.'},
    }}) == []


def test_review_rows_show_sphere_abilities_up_to_the_rating_and_level_questions():
    rows = review_rows({
        'backgrounds': [_pick('Contacts', 2)],
        'flaws': [_pick('Dark Secret', 1, 'flaw')],
        'background_stories': {'Contacts': {'text': 'A desk sergeant.', 'sphere': 'Police'}},
    })
    contacts, secret = rows
    assert contacts['sphere_abilities'] == SPHERES['Police'][:2]
    assert contacts['missing'] == ''
    assert 'debt' in ' '.join(secret['questions'])
    assert secret['missing'] == 'write-up'


# ── Submit route ─────────────────────────────────────────────────────────────

_NEEDS_STORIES = {
    'sect': 'Camarilla',
    'age_category': 'neonate',
    'clan': 'Toreador',
    'cc_xp_budget': 15,
    'backgrounds': [_pick('Contacts', 1)],
    'flaws': [_pick('Adversary', 1, 'flaw')],
}


@pytest.mark.parametrize('status', ['draft', 'revision_requested'])
def test_submit_refuses_a_draft_with_missing_stories(status):
    app = _app()
    draft_id = _seed_draft(app, status=status, character_data=json.dumps(_NEEDS_STORIES))
    res = _player_client(app).post(f'/api/cc/characters/{draft_id}/submit')
    assert res.status_code == 422
    body = res.get_json()
    assert body['code'] == 'missing_background_stories'
    assert body['missing'] == ['Contacts', 'Adversary']
    assert 'Background Stories' in body['error']


def test_submit_accepts_the_draft_once_every_story_is_written():
    data = {**_NEEDS_STORIES, 'background_stories': {
        'Contacts': {'text': 'My old cellmate, now a bail bondsman.', 'sphere': 'Legal'},
        'Adversary': {'text': 'The Toreador whose gallery I burned.'},
    }, 'background_nicknames': {'Contacts': 'Rico'}}
    app = _app()
    draft_id = _seed_draft(app, status='draft', character_data=json.dumps(data))
    res = _player_client(app).post(f'/api/cc/characters/{draft_id}/submit')
    assert res.status_code == 200
    assert res.get_json()['status'] == 'submitted'


# ── Staff review page ────────────────────────────────────────────────────────

def test_review_page_shows_stories_spheres_and_what_is_missing(review_app):  # noqa: F811
    body = _review_page(review_app, {
        'clan': 'Toreador',
        'age_category': 'neonate',
        'backgrounds': [_pick('Influence', 2)],
        'flaws': [_pick('Enemy', 1, 'flaw')],
        'background_stories': {'Influence': {'text': 'Fixer for the <b>mayor</b>.', 'sphere': 'Political'}},
    })
    assert 'data-testid="background-stories"' in body
    assert 'Background Stories' in body
    assert 'Fixer for the &lt;b&gt;mayor&lt;/b&gt;.' in body  # escaped, not rendered
    assert 'Sphere: <strong>Political</strong>' in body
    assert SPHERES['Political'][1].replace("'", '&#39;') in body
    assert SPHERES['Political'][2].replace("'", '&#39;') not in body
    assert 'Missing write-up' in body  # Enemies
    assert 'data-testid="background-stories-missing">1 missing' in body


def test_review_page_has_no_story_section_when_none_are_needed(review_app):  # noqa: F811
    body = _review_page(review_app, {'clan': 'Toreador', 'age_category': 'neonate'})
    assert 'data-testid="background-stories"' not in body


# ── Predator-type grants (Sandman's Resources) ───────────────────────────────

_SANDMAN_GRANT = {'name': 'Resources', 'level': 1, 'type': 'merit', 'background': True}


def test_predator_type_grants_need_a_story():
    data = {'predatorType': {'name': 'Sandman', 'pickedMeritsAndFlaws': []},
            'predator_type_grants': [_SANDMAN_GRANT]}
    assert missing_stories(data) == ['Resources']


def test_roster_backgrounds_add_granted_backgrounds_at_the_higher_rating():
    assert roster_backgrounds({'predator_type_grants': [_SANDMAN_GRANT]}) == [('Resources', 1)]
    # Raised in Freebies: the sheet's rating wins.
    assert roster_backgrounds({
        'backgrounds': [_pick('Resources', 3)],
        'predator_type_grants': [_SANDMAN_GRANT],
    }) == [('Resources', 3)]
    # Granted merits that are not backgrounds, and junk, stay off the roster.
    assert roster_backgrounds({'predator_type_grants': [
        {'name': 'Bloodhound', 'level': 1, 'type': 'merit', 'background': False},
        {'name': 'Herd', 'level': 'two', 'background': True},
        'nonsense',
    ]}) == []


def test_review_page_lists_predator_type_grants(review_app):  # noqa: F811
    body = _review_page(review_app, {'clan': 'Toreador', 'age_category': 'neonate',
                                     'predator_type_grants': [_SANDMAN_GRANT]})
    assert 'data-testid="predator-type-grant"' in body
    assert 'From predator type' in body


# ── Approval: stories and granted backgrounds reach the roster ───────────────

_APPROVED = {
    'clan': 'Toreador',
    'age_category': 'neonate',
    'cc_xp_budget': 15,
    'backgrounds': [_pick('Contacts', 2)],
    'flaws': [_pick('Adversary', 1, 'flaw')],
    'predator_type_grants': [_SANDMAN_GRANT],
    'background_stories': {
        'Contacts': {'text': 'My old cellmate, now a bail bondsman.', 'sphere': 'Legal'},
        'Adversary': {'text': 'The Toreador whose gallery I burned.'},
        'Resources': {'text': 'Night-shift pharmacy work.'},
    },
}


def test_approval_stores_stories_and_granted_backgrounds_on_the_roster():
    app = _app()
    draft_id = _seed_draft(app, name='Fiona Vale', character_data=json.dumps(_APPROVED))
    res = approve_post(_staff_client(app), f'/cc-admin/drafts/{draft_id}/approve')
    assert res.status_code in (200, 302)
    with app.app_context():
        assert db.session.get(CharacterDraft, draft_id).status == 'approved'
        row = DbCharacter.query.filter_by(character_name='Fiona Vale').one()
        stories = json.loads(row.background_stories)
        assert [s['key'] for s in stories] == ['Contacts', 'Resources', 'Adversary']
        contacts = stories[0]
        assert contacts['sphere'] == 'Legal'
        assert contacts['text'].startswith('My old cellmate')
        assert contacts['picks'] == [{'name': 'Contacts', 'level': 2}]
        assert stories[1]['sphere'] == ''  # Resources takes no sphere
        dots = {b.background_name: b.dots_total for b in DbCharacterBackground.query.all()}
        assert dots == {'Contacts': 2, 'Resources': 1}


def test_character_page_shows_the_stories(roster_page_app):  # noqa: F811
    db.session.add(DbCharacter(
        character_name='Fiona Vale', active=True, status='active',
        background_stories=json.dumps([
            {'key': 'Contacts', 'kind': 'background', 'picks': [{'name': 'Contacts', 'level': 2}],
             'sphere': 'Legal', 'text': 'My <i>old</i> cellmate.'},
            {'key': 'Adversary', 'kind': 'flaw', 'picks': [{'name': 'Adversary', 'level': 1}],
             'sphere': '', 'text': ''},
        ]),
    ))
    db.session.add(DbCharacter(character_name='Plain Jane', active=True, status='active',
                               background_stories='not json'))
    db.session.commit()
    client = roster_page_app.test_client()
    _staff(client)
    body = client.get('/roster/Fiona Vale').get_data(as_text=True)
    assert 'data-testid="roster-background-stories"' in body
    assert 'My &lt;i&gt;old&lt;/i&gt; cellmate.' in body
    assert 'Contacts ••' in body
    assert '>Legal</span>' in body
    assert 'No write-up.' in body
    plain = client.get('/roster/Plain Jane')
    assert plain.status_code == 200
    assert 'roster-background-stories' not in plain.get_data(as_text=True)


# ── Migration b7d3f9a2c5e1 ───────────────────────────────────────────────────

_MIGRATIONS = str(Path(__file__).resolve().parents[1] / 'migrations')


def _migration_app(tmp_path):
    from flask import Flask

    flask_app = Flask(__name__)
    flask_app.config.update(
        SQLALCHEMY_DATABASE_URI=f'sqlite:///{tmp_path / "stories.sqlite"}',
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
    )
    db.init_app(flask_app)
    Migrate(flask_app, db, directory=_MIGRATIONS)
    return flask_app


def _columns():
    with db.engine.connect() as conn:
        return {r[1] for r in conn.execute(text("PRAGMA table_info('characters')"))}


def test_migration_adds_and_removes_the_column(tmp_path):
    flask_app = _migration_app(tmp_path)
    with flask_app.app_context():
        db.create_all()
        with db.engine.begin() as conn:
            conn.execute(text('ALTER TABLE characters DROP COLUMN background_stories'))
        stamp(revision='5d7e9a1c3b42')
        upgrade(revision='b7d3f9a2c5e1')
        assert 'background_stories' in _columns()
        downgrade(revision='5d7e9a1c3b42')
        assert 'background_stories' not in _columns()


def test_migration_is_a_no_op_when_create_all_already_added_the_column(tmp_path):
    flask_app = _migration_app(tmp_path)
    with flask_app.app_context():
        db.create_all()
        stamp(revision='5d7e9a1c3b42')
        upgrade(revision='b7d3f9a2c5e1')
        assert 'background_stories' in _columns()
