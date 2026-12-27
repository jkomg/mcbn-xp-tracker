"""The staff review page, rendered from the real template.

Other draft tests patch render_template, because base.html needs blueprints a
minimal app does not register. That hid a template bug: the budget/spent/banked
row sat inside the In-Memoriam era-spends card, so staff reviewing an ordinary
character never saw it. base.html is stubbed here so the page itself renders.
"""

import json
import os
import re
from datetime import datetime, timezone

import pytest
from flask import Blueprint, Flask
from jinja2 import ChoiceLoader, DictLoader, FileSystemLoader

import app.blueprints.cc_admin as cc_admin_module
from app.blueprints.cc_admin import bp as cc_admin_bp
from app.blueprints.character_creator import bp as character_creator_bp
from app.db import CharacterDraft, db

_TEMPLATES_DIR = os.path.join(os.path.dirname(__file__), '..', 'app', 'templates')

_fake_dashboard_bp = Blueprint('dashboard', __name__)


@_fake_dashboard_bp.route('/login')
def login():
    return 'login', 200


@pytest.fixture
def app():
    app = Flask(__name__)
    app.config['TESTING'] = True
    app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    app.config['SECRET_KEY'] = 'test'
    app.jinja_loader = ChoiceLoader([
        DictLoader({'base.html': '{% block content %}{% endblock %}'}),
        FileSystemLoader(_TEMPLATES_DIR),
    ])
    app.jinja_env.globals['csrf_token'] = lambda: 'token'
    db.init_app(app)
    app.register_blueprint(cc_admin_bp)
    app.register_blueprint(character_creator_bp)
    app.register_blueprint(_fake_dashboard_bp)
    with app.app_context():
        db.create_all()
    return app


def _review_page(app, character_data, status='submitted'):
    with app.app_context():
        draft = CharacterDraft(
            player_discord_id='111',
            character_name='Fiona Vale',
            status=status,
            character_data=json.dumps(character_data),
            submitted_at=datetime.now(timezone.utc),
        )
        db.session.add(draft)
        db.session.commit()
        draft_id = draft.id
    client = app.test_client()
    with client.session_transaction() as sess:
        sess['authenticated'] = True
        sess['discord_name'] = 'teststaff'
    res = client.get(f'/cc-admin/drafts/{draft_id}')
    assert res.status_code == 200
    return res.get_data(as_text=True)


def test_figures_show_for_a_draft_without_era_spends(app):
    body = _review_page(app, {'clan': 'Toreador', 'age_category': 'neonate'})
    assert 'Creation XP budget:' in body
    assert 'Banks into play:' in body
    assert 'the rest is forfeit' in body
    assert 'Era XP Spends' not in body


def test_era_spends_still_render_for_in_memoriam(app):
    body = _review_page(app, {
        'clan': 'Toreador',
        'age_category': 'ancilla',
        'in_memoriam': {
            'use_standard': False,
            'total_xp': 20,
            'era_xp_spends': [{'pool': 'free', 'category': 'skill', 'name': 'Brawl', 'cost': 3}],
        },
    })
    assert 'Era XP Spends' in body
    assert 'Banks into play:' in body


def test_page_shows_the_servers_budget_not_the_drafts(app):
    """character_data is client-authored and approval ignores these fields, so
    showing them told staff a number approval never used."""
    body = _review_page(app, {
        'clan': 'Toreador',
        'age_category': 'neonate',
        'cc_xp_budget': 500,
        'inherited_xp': 20,
    })
    # Not a bare '500' substring: a generated id can contain those digits.
    assert not re.search(r'(?<![0-9A-Za-z-])500(?![0-9A-Za-z-])', body)
    assert 'inherited' not in body
    assert '15 XP' in body


def test_out_of_clan_discipline_is_flagged_for_review(app):
    draft = {
        'clan': 'Toreador',
        'age_category': 'neonate',
        'disciplines': [{'name': 'Prowess', 'discipline': 'potence', 'level': 1}],
        'cc_xp_purchases': [{'kind': 'discipline', 'name': 'Prowess', 'discipline': 'potence'}],
    }
    body = _review_page(app, draft)
    assert 'ST Review Required: out-of-clan Discipline' in body
    assert 'with no Mawla' in body


# The path of the built catalogue, before conftest points each test at a stand-in.
_BUILT_CATALOG = cc_admin_module._CATALOG_JSON


@pytest.mark.skipif(not os.path.exists(_BUILT_CATALOG) and os.environ.get('REQUIRE_LORESHEET_CATALOG') != '1',
                    reason='needs the catalogue (npm run catalog in apps/character-app)')
def test_a_loresheet_discipline_is_flagged_for_review_and_names_the_loresheet(app, monkeypatch):
    """Tegyrius the Vizier 4 opens Auspex at the in-clan price with no Mawla (#478):
    the purchase still goes to a Storyteller, who is told what allowed it."""
    assert os.path.exists(_BUILT_CATALOG), 'run npm run catalog in apps/character-app'
    monkeypatch.setattr(cc_admin_module, '_CATALOG_JSON', _BUILT_CATALOG)
    cc_admin_module._read_loresheet_catalog.cache_clear()
    draft = {
        'clan': 'Brujah',
        'age_category': 'neonate',
        'disciplines': [{'name': 'Heightened Senses', 'discipline': 'auspex', 'level': 1}],
        'cc_xp_purchases': [{'kind': 'discipline', 'name': 'Heightened Senses', 'discipline': 'auspex'}],
        'loresheet_purchases': [{'loresheet_id': 'tegyrius-the-vizier', 'dot': 4}],
    }
    body = _review_page(app, draft)
    assert 'ST Review Required: out-of-clan Discipline' in body
    # Priced in-clan (5 XP below), so the note says so rather than "Out-of-clan" (#478).
    assert 'Charged the in-clan price, allowed by Tegyrius the Vizier' in body
    assert 'Out-of-clan, allowed by' not in body
    assert 'with no Mawla' not in body
    assert 'Auspex 1: Heightened Senses' in body
    assert '(5 XP)' in body
    # Tegyrius's text only prices it; the "no teacher" wording is for dots whose text drops one.
    assert 'Learn Auspex at the in-clan price' in body
    assert 'in-clan price, no teacher' not in body


@pytest.mark.skipif(not os.path.exists(_BUILT_CATALOG) and os.environ.get('REQUIRE_LORESHEET_CATALOG') != '1',
                    reason='needs the catalogue (npm run catalog in apps/character-app)')
@pytest.mark.parametrize('loresheet_id, dot, discipline, power, cost, note', [
    # Kerwiya 1 keeps the out-of-clan price (7 XP), so "Out-of-clan" is the true word.
    ('descendant-of-kerwiya', 1, 'obfuscate', 'Cloak of Shadows', 7,
     'Out-of-clan, allowed by Descendant of Kerwiya'),
    # Vollgirre 2 and Tegyrius 4 are charged the in-clan price (5 XP).
    ('descendant-of-baron-vollgirre', 2, 'protean', 'Eyes of the Beast', 5,
     'Charged the in-clan price, allowed by Descendant of Baron Vollgirre'),
    ('tegyrius-the-vizier', 4, 'auspex', 'Heightened Senses', 5,
     'Charged the in-clan price, allowed by Tegyrius the Vizier'),
])
def test_the_price_note_follows_the_price_charged(app, monkeypatch, loresheet_id, dot, discipline, power, cost, note):
    """#478 P3: a flagged loresheet purchase is worded by what it was charged, not by the clan."""
    assert os.path.exists(_BUILT_CATALOG), 'run npm run catalog in apps/character-app'
    monkeypatch.setattr(cc_admin_module, '_CATALOG_JSON', _BUILT_CATALOG)
    cc_admin_module._read_loresheet_catalog.cache_clear()
    bought = {'kind': 'discipline', 'name': power, 'discipline': discipline}
    body = _review_page(app, {
        'clan': 'Brujah', 'age_category': 'neonate', 'disciplines': [bought], 'cc_xp_purchases': [bought],
        'loresheet_purchases': [{'loresheet_id': loresheet_id, 'dot': dot}],
    })
    assert f'<span class="text-muted small">({cost} XP)</span>' in body
    assert note in body
    other = 'Out-of-clan, allowed by' if 'in-clan price' in note else 'Charged the in-clan price'
    assert other not in body


@pytest.mark.skipif(not os.path.exists(_BUILT_CATALOG) and os.environ.get('REQUIRE_LORESHEET_CATALOG') != '1',
                    reason='needs the catalogue (npm run catalog in apps/character-app)')
def test_a_caitiffs_loresheet_purchase_says_the_caitiff_price(app, monkeypatch):
    """Kerwiya 1 drops the teacher but not the price: a Caitiff is charged x6, which is
    neither the in-clan nor the out-of-clan rate."""
    assert os.path.exists(_BUILT_CATALOG), 'run npm run catalog in apps/character-app'
    monkeypatch.setattr(cc_admin_module, '_CATALOG_JSON', _BUILT_CATALOG)
    cc_admin_module._read_loresheet_catalog.cache_clear()
    bought = {'kind': 'discipline', 'name': 'Cloak of Shadows', 'discipline': 'obfuscate'}
    body = _review_page(app, {
        'clan': 'Caitiff', 'age_category': 'neonate', 'disciplines': [bought], 'cc_xp_purchases': [bought],
        'loresheet_purchases': [{'loresheet_id': 'descendant-of-kerwiya', 'dot': 1}],
    })
    assert '(6 XP)' in body
    assert 'Charged the Caitiff price, allowed by Descendant of Kerwiya' in body
    assert 'Out-of-clan, allowed by' not in body


def test_an_out_of_clan_purchase_with_a_mawla_still_says_out_of_clan(app):
    bought = {'kind': 'discipline', 'name': 'Prowess', 'discipline': 'potence'}
    body = _review_page(app, {
        'clan': 'Toreador', 'age_category': 'neonate', 'disciplines': [bought], 'cc_xp_purchases': [bought],
        'backgrounds': [{'name': 'Mawla', 'level': 1}],
    })
    assert '(7 XP)' in body
    assert 'Out-of-clan, allowed by Mawla' in body


def _trade_draft(clan='Brujah', **extra):
    power = {'kind': 'discipline', 'name': 'Heightened Senses', 'discipline': 'auspex'}
    animal = {'kind': 'discipline', 'name': 'Bond Famulus', 'discipline': 'animalism'}
    return {
        'clan': clan,
        'age_category': 'neonate',
        'disciplines': [power, animal],
        'cc_xp_purchases': [power, animal],
        'loresheet_purchases': [{'loresheet_id': 'low-clan', 'dot': 4}],
        **extra,
    }


@pytest.mark.skipif(not os.path.exists(_BUILT_CATALOG) and os.environ.get('REQUIRE_LORESHEET_CATALOG') != '1',
                    reason='needs the catalogue (npm run catalog in apps/character-app)')
def test_staff_see_the_discipline_the_player_chose_for_trade_among_equals(app, monkeypatch):
    """#480: the review page names the chosen Discipline, and prices it in-clan."""
    assert os.path.exists(_BUILT_CATALOG), 'run npm run catalog in apps/character-app'
    monkeypatch.setattr(cc_admin_module, '_CATALOG_JSON', _BUILT_CATALOG)
    cc_admin_module._read_loresheet_catalog.cache_clear()
    # Animalism is option 0 of Low Clan 4's pick (effect 1); the first bought would have been Auspex.
    body = _review_page(app, _trade_draft(loresheet_choices={'low-clan:4:1': {'pick': 0}}))
    assert 'data-testid="trade-among-equals-pick"' in body
    assert 'the player chose <strong>Animalism</strong>' in body
    assert 'Auspex 1: Heightened Senses <span class="text-muted small">(7 XP)' in body
    assert 'Animalism 1: Bond Famulus <span class="text-muted small">(5 XP)' in body
    assert 'Charged the in-clan price, allowed by Trade Among Equals' in body
    # The loresheet grant list shows it too.
    assert 'Trade Among Equals applies to: Animalism' in body


@pytest.mark.skipif(not os.path.exists(_BUILT_CATALOG) and os.environ.get('REQUIRE_LORESHEET_CATALOG') != '1',
                    reason='needs the catalogue (npm run catalog in apps/character-app)')
def test_staff_are_told_when_trade_among_equals_names_nothing(app, monkeypatch):
    monkeypatch.setattr(cc_admin_module, '_CATALOG_JSON', _BUILT_CATALOG)
    cc_admin_module._read_loresheet_catalog.cache_clear()
    body = _review_page(app, _trade_draft())
    assert 'no choice was recorded (an older draft)' in body
    assert '<strong>Auspex</strong>, is priced in-clan' in body
    assert 'Auspex 1: Heightened Senses <span class="text-muted small">(5 XP)' in body


def test_thin_blood_discipline_is_not_shown_as_allowed_by_a_mawla(app):
    power = {'kind': 'discipline', 'name': 'Prowess', 'discipline': 'potence'}
    body = _review_page(app, {
        'clan': 'Thin-blood',
        'age_category': 'neonate',
        'backgrounds': [{'name': 'Mawla', 'level': 1}],
        'disciplines': [power],
        'cc_xp_purchases': [power],
    })
    assert 'Not available to this clan' in body
    assert 'allowed by Mawla' not in body


def test_a_purchase_that_does_not_match_the_sheet_is_flagged(app):
    body = _review_page(app, {
        'clan': 'Toreador',
        'age_category': 'neonate',
        'backgrounds': [{'name': 'Mawla', 'level': 5}],
        'cc_xp_purchases': [{'kind': 'background', 'name': 'Mawla', 'dots': 1, 'from': 0}],
    })
    assert 'Does not match the sheet' in body
    assert 'The sheet has 5 dots' in body


def test_in_clan_purchases_are_listed_without_a_flag(app):
    body = _review_page(app, {
        'clan': 'Toreador',
        'age_category': 'neonate',
        'disciplines': [{'name': "Cat's Grace", 'discipline': 'celerity', 'level': 1}],
        'cc_xp_purchases': [{'kind': 'discipline', 'name': "Cat's Grace", 'discipline': 'celerity'}],
    })
    assert 'Bought with Starting XP' in body
    assert 'ST Review Required' not in body
    assert 'Does not match the sheet' not in body


def _flaw(detail):
    return {'name': 'Ingrained Discipline', 'level': 0, 'summary': 's', 'excludes': [],
            'type': 'flaw', 'detail': detail}


def test_review_page_shows_the_discipline_of_an_ingrained_discipline_flaw(app):
    body = _review_page(app, {'clan': 'Toreador', 'flaws': [_flaw('Auspex')]})
    assert 'Ingrained Discipline (Auspex)' in body


def test_review_page_drops_a_detail_that_is_not_a_known_discipline(app):
    body = _review_page(app, {'clan': 'Toreador', 'flaws': [_flaw('<script>alert(1)</script>')]})
    assert '<script>alert(1)</script>' not in body
    assert 'alert(1)' not in body
    assert '<li>Ingrained Discipline (•0)</li>' in body


def _power(discipline):
    return {'name': f'{discipline} power', 'discipline': discipline, 'level': 1}


def test_review_page_flags_an_ingrained_discipline_that_is_short_or_out_of_clan(app):
    # Toreador: auspex, celerity, presence. Two dots of Auspex, and Potence is not clan.
    body = _review_page(app, {
        'clan': 'Toreador',
        'disciplines': [_power('auspex')] * 2 + [_power('potence')] * 3,
        'flaws': [_flaw('Auspex'), _flaw('Potence')],
    })
    assert 'data-testid="ingrained-discipline-warning"' in body
    assert 'Auspex, which has 2 dots (needs 3+)' in body
    assert 'Potence, which is not a clan Discipline for Toreador' in body
    assert 'More than one Ingrained Discipline flaw' in body


def test_review_page_has_no_ingrained_warning_for_a_qualifying_choice(app):
    body = _review_page(app, {
        'clan': 'Toreador',
        'disciplines': [_power('auspex')] * 3,
        'flaws': [_flaw('Auspex')],
    })
    assert 'ingrained-discipline-warning' not in body


def test_review_page_accepts_any_discipline_for_a_caitiff(app):
    body = _review_page(app, {
        'clan': 'Caitiff',
        'disciplines': [_power('potence')] * 3,
        'flaws': [_flaw('Potence')],
    })
    assert 'ingrained-discipline-warning' not in body


def test_review_page_warns_when_a_legacy_draft_has_no_discipline_chosen(app):
    body = _review_page(app, {'clan': 'Toreador', 'flaws': [_flaw(None)]})
    assert 'Ingrained Discipline has no Discipline chosen.' in body


def test_review_page_flags_a_thin_blood_without_affinity_but_not_with_it(app):
    held = {'clan': 'Thin-blood', 'disciplines': [_power('auspex')] * 3, 'flaws': [_flaw('Auspex')]}
    assert 'needs Discipline Affinity' in _review_page(app, held)
    affinity = {'name': 'Discipline Affinity', 'level': 1}
    assert 'ingrained-discipline-warning' not in _review_page(app, {**held, 'merits': [affinity]})


def test_review_page_hides_the_warnings_once_the_draft_is_approved(app):
    # A limit staff waived after approval is not news on the approved draft.
    body = _review_page(app, {'clan': 'Toreador', 'flaws': [_flaw('Potence')]}, status='approved')
    assert 'ingrained-discipline-warning' not in body
    assert 'Approve only if you waive the limit' not in body


def _bought(discipline, name='Compel'):
    return {'name': name, 'discipline': discipline, 'level': 1, 'summary': '', 'source': 'ingrained'}


def test_review_page_warns_about_ingrained_powers_whose_flaw_is_gone_at_any_status(app):
    # Unlike the limit warnings, this is news on an approved draft too (#530): the
    # powers stay when the flaw goes, and staff are told.
    for status in ('approved', 'submitted'):
        body = _review_page(app, {'clan': 'Ventrue', 'flaws': [], 'disciplines': [_bought('dominate')]},
                            status=status)
        assert 'data-testid="ingrained-power-warning"' in body
        assert 'no longer has that flaw' in body
        assert 'Compel</li>' in body or 'Compel <span' in body
        assert '>Ingrained</span>' in body


def test_review_page_has_no_ingrained_power_warning_while_the_flaw_names_the_discipline(app):
    body = _review_page(app, {'clan': 'Ventrue', 'flaws': [_flaw('Dominate')],
                              'disciplines': [_bought('dominate')]}, status='approved')
    assert 'ingrained-power-warning' not in body


def test_review_page_asks_for_consent_only_when_the_flaw_is_held(app):
    held = _review_page(app, {'clan': 'Toreador', 'flaws': [_flaw('Auspex')]})
    assert 'Storyteller consents to Ingrained Discipline (Auspex)' in held
    assert 'name="ingrained_consent"' in held
    assert 'ingrained_consent' not in _review_page(app, {'clan': 'Toreador'})


def test_review_page_shows_flags_and_consent_for_every_status_it_offers_approve_for(app):
    # Approve is also offered on a revision_requested draft, so the warnings and
    # the consent box must be too.
    body = _review_page(app, {'clan': 'Toreador', 'flaws': [_flaw('Potence')]}, status='revision_requested')
    assert 'ingrained-discipline-warning' in body
    assert 'name="ingrained_consent"' in body
    assert 'value="1"' in body.split('name="ingrained_consent"')[1].split('>')[0]


def _import_review_page(app, character_data):
    with app.app_context():
        draft = CharacterDraft(
            player_discord_id='111', character_name='Imp Port', status='sheet_review',
            character_data=json.dumps(character_data), submitted_at=datetime.now(timezone.utc),
        )
        db.session.add(draft)
        db.session.commit()
        draft_id = draft.id
    client = app.test_client()
    with client.session_transaction() as sess:
        sess['authenticated'] = True
        sess['discord_name'] = 'teststaff'
    res = client.get(f'/cc-admin/sheet-imports/{draft_id}')
    assert res.status_code == 200
    return res.get_data(as_text=True)


def test_sheet_import_review_page_shows_the_consent_box_only_with_the_flaw(app):
    body = _import_review_page(app, {'clan': 'Toreador', 'flaws': [_flaw('Auspex')]})
    assert 'Storyteller consents to Ingrained Discipline (Auspex)' in body
    assert 'name="ingrained_consent" id="ingrained_consent" value="1"' in body
    assert 'ingrained_consent' not in _import_review_page(app, {'clan': 'Toreador'})


def test_sheet_import_review_page_shows_a_background_detail(app):
    # #538: the background row read "Banned From..." with the city dropped.
    body = _import_review_page(app, {'clan': 'Toreador', 'backgrounds': [
        {'name': 'Banned From...', 'level': 1, 'detail': 'Prague'},
        {'name': 'Banned From...', 'level': 1, 'detail': ['odd']}, 'junk']})
    assert 'Banned From... (Prague)' in body
    assert body.count('Banned From...') >= 2


def test_both_review_pages_carry_the_fingerprint_of_what_they_show(app):
    from app.blueprints.cc_admin import review_fingerprint
    body = _review_page(app, {'clan': 'Toreador'})
    with app.app_context():
        expected = review_fingerprint(CharacterDraft.query.first())
    assert f'name="reviewed_fingerprint" value="{expected}"' in body
    assert 'name="reviewed_fingerprint"' in _import_review_page(app, {'clan': 'Toreador'})


@pytest.mark.skipif(not os.path.exists(_BUILT_CATALOG) and os.environ.get('REQUIRE_LORESHEET_CATALOG') != '1',
                    reason='needs the catalogue (npm run catalog in apps/character-app)')
def test_staff_are_told_when_the_saved_trade_pick_no_longer_qualifies(app, monkeypatch):
    monkeypatch.setattr(cc_admin_module, '_CATALOG_JSON', _BUILT_CATALOG)
    cc_admin_module._read_loresheet_catalog.cache_clear()
    # Animalism (option 0) was picked as a Brujah; as a Gangrel it is the clan's own.
    body = _review_page(app, _trade_draft(clan='Gangrel', loresheet_choices={'low-clan:4:1': {'pick': 0}}))
    assert 'no longer qualifies' in body
    assert 'until the player picks again' in body
    assert 'Animalism no longer qualifies' in body  # also listed as an open loresheet choice


def test_a_choice_staff_waived_in_the_draft_editor_still_warns_and_asks_for_consent(app):
    """#531: staff set an ineligible Discipline through the real save route; the
    review page keeps its warning and the consent box."""
    held = {'clan': 'Toreador', 'sect': 'Camarilla', 'age_category': 'neonate',
            'disciplines': [_power('auspex')] * 3, 'flaws': [_flaw('Auspex')]}
    with app.app_context():
        draft = CharacterDraft(player_discord_id='111', character_name='Fiona Vale', status='submitted',
                               character_data=json.dumps(held), submitted_at=datetime.now(timezone.utc))
        db.session.add(draft)
        db.session.commit()
        draft_id = draft.id
    staff = app.test_client()
    with staff.session_transaction() as sess:
        sess['authenticated'] = True
        sess['discord_name'] = 'teststaff'
    waived = {**held, 'disciplines': [_power('potence')] * 3, 'flaws': [_flaw('Potence')]}
    res = staff.put(f'/api/cc/characters/{draft_id}', json={'character_data': waived})
    assert res.status_code == 200
    body = staff.get(f'/cc-admin/drafts/{draft_id}').get_data(as_text=True)
    assert 'data-testid="ingrained-discipline-warning"' in body
    assert 'Potence, which is not a clan Discipline' in body
    assert 'name="ingrained_consent"' in body
    assert 'Storyteller consents to Ingrained Discipline (Potence)' in body
