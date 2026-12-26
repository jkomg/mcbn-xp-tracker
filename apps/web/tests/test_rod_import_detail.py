"""Merit and flaw details on a Realm of Darkness import (#532).

The importer reads only ``name``, ``rating``, ``description`` and ``notes`` of
each merit and flaw (_map_rod_to_cc._map_adv), so an imported Ingrained
Discipline or Folkloric Bane arrives with no detail. Staff set it on the import
review page before approving. These tests go through the real routes: the
player's import, the review page, the staff form and the approval.
"""
import json
import re

from app.blueprints.cc_admin import review_fingerprint
from app.db import CharacterDraft, DbAuditLog, db
from tests.approve_helpers import approve_post
from tests.test_ingrained_powers import NAME, _app, _player, _seed, _staff

_ROD = {
    'attributes': {'strength': 2},
    'flaws': [{'name': 'Ingrained Discipline', 'rating': 0}],
    'merits': [{'name': 'Linguistics', 'rating': 1}],
    'backgrounds': [{'name': 'Folkloric Bane', 'rating': 1, 'notes': 'x'}],
}


def _import(app, rod=None):
    resp = _player(app).post(f'/player/{NAME}/import-sheet',
                             data={'sheet_json': json.dumps(rod or _ROD)})
    assert resp.status_code in (200, 302)
    with app.app_context():
        return CharacterDraft.query.filter_by(character_name=NAME, status='sheet_review') \
            .order_by(CharacterDraft.submitted_at.desc()).first().id


def _stored(app, draft_id):
    with app.app_context():
        return json.loads(db.session.get(CharacterDraft, draft_id).character_data)


def _page(app, draft_id):
    return _staff(app).get(f'/cc-admin/sheet-imports/{draft_id}').data.decode()


def _fields(page):
    """The detail fields the form offers, by the entry they belong to."""
    return re.findall(r'name="(detail_[a-z]+_\d+)"', page)


def _audit(app):
    with app.app_context():
        return [r.details for r in DbAuditLog.query.filter_by(action_type='sheet_import_detail_set')]


def _fingerprint(page):
    return re.search(r'name="reviewed_fingerprint" value="([0-9a-f]+)"', page).group(1)


def _set(app, draft_id, data, fingerprint=None):
    """Post the detail form as the page for the sheet stored now would."""
    data = dict(data)
    if fingerprint is None:
        with app.app_context():
            fingerprint = review_fingerprint(db.session.get(CharacterDraft, draft_id))
    data['reviewed_fingerprint'] = fingerprint
    return _staff(app).post(f'/cc-admin/sheet-imports/{draft_id}/detail', data=data)


def test_the_export_carries_no_detail_so_an_import_has_none():
    app = _app()
    _seed(app)
    stored = _stored(app, _import(app))
    assert all('detail' not in e for key in ('flaws', 'merits', 'backgrounds') for e in stored[key])


def test_the_review_page_offers_a_field_for_each_entry_that_needs_a_detail():
    app = _app()
    _seed(app)
    page = _page(app, _import(app))
    assert 'data-testid="import-detail-card"' in page
    assert sorted(_fields(page)) == ['detail_backgrounds_0', 'detail_flaws_0', 'detail_merits_0']
    assert '<option value="Auspex">' in page          # the Discipline picker
    # The consent label has no Discipline to name yet.
    assert 'Storyteller consents to Ingrained Discipline\n' in page.replace('  ', '')


def test_a_sheet_with_nothing_to_set_shows_no_form():
    app = _app()
    _seed(app)
    page = _page(app, _import(app, {'attributes': {}, 'merits': [{'name': 'Resources', 'rating': 2}]}))
    assert 'import-detail-card' not in page


def test_staff_set_the_details_and_the_label_the_page_and_the_sheet_show_them():
    app = _app()
    _seed(app)
    draft_id = _import(app)
    resp = _set(app, draft_id, {'detail_flaws_0': 'Auspex', 'detail_backgrounds_0': ' **Silver**   bullets ',
                                'detail_merits_0': 'French'})
    assert resp.status_code == 302
    stored = _stored(app, draft_id)
    assert stored['flaws'][0]['detail'] == 'Auspex'
    assert stored['backgrounds'][0]['detail'] == 'Silver bullets'    # markup characters cleaned
    page = _page(app, draft_id)
    assert 'Storyteller consents to Ingrained Discipline (Auspex)' in page.replace('\n', ' ').replace('  ', '')
    assert 'Ingrained Discipline (Auspex)' in page
    assert 'Folkloric Bane (Silver bullets)' in page
    assert approve_post(_staff(app), f'/cc-admin/sheet-imports/{draft_id}/approve',
                        data={'ingrained_consent': '1'}).status_code == 302
    sheet = _player(app).get(f'/player/{NAME}/sheet').data.decode()
    assert 'Ingrained Discipline (Auspex)' in sheet
    assert 'Linguistics (French)' in sheet


def test_setting_a_detail_is_audited_without_the_sheet():
    app = _app()
    _seed(app)
    draft_id = _import(app)
    _set(app, draft_id, {'detail_flaws_0': 'Potence'})
    entries = _audit(app)
    assert len(entries) == 1
    assert entries[0] == (f'Sheet import {draft_id}: '
                          'flaws[0] Ingrained Discipline (rating 0): none -> Potence')
    with app.app_context():
        assert DbAuditLog.query.filter_by(action_type='sheet_import_detail_set').one().target_character == NAME


def test_a_discipline_that_is_not_known_is_refused_and_nothing_is_written():
    app = _app()
    _seed(app)
    draft_id = _import(app)
    before = _stored(app, draft_id)
    resp = _set(app, draft_id, {'detail_flaws_0': 'Bogus', 'detail_backgrounds_0': 'Silver'})
    assert resp.status_code == 302
    assert _stored(app, draft_id) == before      # the valid field is not applied alone
    assert _audit(app) == []


def test_blank_fields_change_nothing_and_a_text_detail_over_the_cap_is_refused():
    app = _app()
    _seed(app)
    draft_id = _import(app)
    before = _stored(app, draft_id)
    _set(app, draft_id, {'detail_flaws_0': '', 'detail_backgrounds_0': '  '})
    _set(app, draft_id, {'detail_backgrounds_0': 'x' * 500})
    assert _stored(app, draft_id) == before
    assert _audit(app) == []


def test_a_review_page_opened_before_the_detail_was_set_can_no_longer_approve():
    app = _app()
    _seed(app)
    draft_id = _import(app)
    stale = re.search(r'name="reviewed_fingerprint" value="([0-9a-f]+)"', _page(app, draft_id)).group(1)
    _set(app, draft_id, {'detail_flaws_0': 'Auspex'})
    resp = _staff(app).post(f'/cc-admin/sheet-imports/{draft_id}/approve',
                            data={'reviewed_fingerprint': stale, 'ingrained_consent': '1'})
    assert resp.status_code == 302
    with app.app_context():
        assert db.session.get(CharacterDraft, draft_id).status == 'sheet_review'


def test_only_staff_can_set_a_detail_and_only_on_a_pending_import():
    app = _app()
    _seed(app)
    draft_id = _import(app)
    resp = _player(app).post(f'/cc-admin/sheet-imports/{draft_id}/detail', data={'detail_flaws_0': 'Auspex'})
    assert resp.status_code == 302                  # sent to the login page, as for any staff route
    assert 'detail' not in _stored(app, draft_id)['flaws'][0]
    assert approve_post(_staff(app), f'/cc-admin/sheet-imports/{draft_id}/approve',
                        data={'ingrained_consent': '1'}).status_code == 302
    assert _set(app, draft_id, {'detail_flaws_0': 'Auspex'}).status_code == 404


_TWO_LINGUISTICS = {
    'attributes': {},
    'merits': [{'name': 'Linguistics', 'rating': 1}, {'name': 'Resources', 'rating': 2},
               {'name': 'Linguistics', 'rating': 3}],
}


def test_swapping_the_details_of_two_entries_of_one_name_is_saved_and_audited():
    app = _app()
    _seed(app)
    draft_id = _import(app, _TWO_LINGUISTICS)
    _set(app, draft_id, {'detail_merits_0': 'French', 'detail_merits_2': 'German'})
    _set(app, draft_id, {'detail_merits_0': 'German', 'detail_merits_2': 'French'})   # the swap
    merits = _stored(app, draft_id)['merits']
    assert (merits[0]['detail'], merits[2]['detail']) == ('German', 'French')
    assert _audit(app)[-1] == (f'Sheet import {draft_id}: merits[0] Linguistics (rating 1): French -> German; '
                               'merits[2] Linguistics (rating 3): German -> French')


def test_a_save_landing_after_the_import_was_approved_changes_nothing(monkeypatch):
    import app.blueprints.cc_admin as cc_admin
    app = _app()
    _seed(app)
    draft_id = _import(app)
    real = cc_admin.apply_import_details

    def approved_in_between(char_data, form):
        # Another staff member approves after this request loaded the import.
        db.session.execute(db.update(CharacterDraft).where(CharacterDraft.id == draft_id)
                           .values(status='approved'))
        db.session.commit()
        return real(char_data, form)

    monkeypatch.setattr(cc_admin, 'apply_import_details', approved_in_between)
    before = _stored(app, draft_id)
    resp = _set(app, draft_id, {'detail_flaws_0': 'Auspex'})
    assert resp.status_code == 302
    with app.app_context():
        assert db.session.get(CharacterDraft, draft_id).status == 'approved'
    assert _stored(app, draft_id) == before
    assert _audit(app) == []


def test_a_save_landing_after_the_sheet_was_changed_changes_nothing(monkeypatch):
    import app.blueprints.cc_admin as cc_admin
    app = _app()
    _seed(app)
    draft_id = _import(app)
    real = cc_admin.apply_import_details

    def saved_in_between(char_data, form):
        other = _stored(app, draft_id)
        other['flaws'][0]['detail'] = 'Celerity'
        db.session.execute(db.update(CharacterDraft).where(CharacterDraft.id == draft_id)
                           .values(character_data=json.dumps(other)))
        db.session.commit()
        return real(char_data, form)

    monkeypatch.setattr(cc_admin, 'apply_import_details', saved_in_between)
    _set(app, draft_id, {'detail_flaws_0': 'Auspex'})
    assert _stored(app, draft_id)['flaws'][0]['detail'] == 'Celerity'
    assert _audit(app) == []


def test_markup_only_text_is_refused():
    app = _app()
    _seed(app)
    draft_id = _import(app)
    before = _stored(app, draft_id)
    _set(app, draft_id, {'detail_backgrounds_0': '**'})
    assert _stored(app, draft_id) == before
    assert _audit(app) == []


def test_a_field_for_an_entry_with_no_slot_is_ignored():
    app = _app()
    _seed(app)
    draft_id = _import(app)
    before = _stored(app, draft_id)
    _set(app, draft_id, {'detail_merits_9': 'French', 'detail_flaws_5': 'Auspex', 'detail_nonsense': 'x'})
    assert _stored(app, draft_id) == before
    assert _audit(app) == []


def test_a_post_without_a_csrf_token_is_refused_when_csrf_is_on():
    app = _app()
    _seed(app)
    draft_id = _import(app)           # the import post carries no token; turn CSRF on after it
    app.config['WTF_CSRF_ENABLED'] = True
    resp = _set(app, draft_id, {'detail_flaws_0': 'Auspex'})
    assert resp.status_code == 400
    assert 'detail' not in _stored(app, draft_id)['flaws'][0]


def test_a_form_from_a_page_opened_before_another_save_is_refused():
    app = _app()
    _seed(app)
    draft_id = _import(app)
    first, second = _fingerprint(_page(app, draft_id)), _fingerprint(_page(app, draft_id))
    assert first == second
    assert _set(app, draft_id, {'detail_flaws_0': 'Auspex'}, fingerprint=first).status_code == 302
    assert _stored(app, draft_id)['flaws'][0]['detail'] == 'Auspex'
    _set(app, draft_id, {'detail_flaws_0': 'Potence'}, fingerprint=second)    # the stale page
    assert _stored(app, draft_id)['flaws'][0]['detail'] == 'Auspex'
    assert len(_audit(app)) == 1


def test_a_post_without_the_fingerprint_is_refused():
    app = _app()
    _seed(app)
    draft_id = _import(app)
    resp = _staff(app).post(f'/cc-admin/sheet-imports/{draft_id}/detail', data={'detail_flaws_0': 'Auspex'})
    assert resp.status_code == 302
    assert 'detail' not in _stored(app, draft_id)['flaws'][0]
    assert _audit(app) == []


def test_the_detail_form_carries_the_fingerprint_of_the_sheet_shown():
    app = _app()
    _seed(app)
    draft_id = _import(app)
    page = _page(app, draft_id)
    start = page.index('/detail"')
    form = page[start:page.index('</form>', start)]       # the detail form alone
    assert f'name="reviewed_fingerprint" value="{_fingerprint(page)}"' in form
