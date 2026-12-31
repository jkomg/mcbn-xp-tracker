# ruff: noqa: F811  (fixtures are imported, then named as arguments)
"""Approving ONE Loresheet spend shows the full page bulk approval shows (#648, round 7).

Round 6 kept a one-line flash message after a single approval and extended it each time a review
found a rule it left out (a pick option's notes were the last). The owner's ruling: no shortened
version at all. The single route renders ``spends/bulk_results.html`` with the same
``_loresheet_gives.html`` partial, so there is one full rendering everywhere and nothing a
summary could omit.

All through the real route. The dots come from the built catalogue (REQUIRE_LORESHEET_CATALOG=1
makes a missing one a failure, as in CI).
"""
import app.blueprints.spends as spends_module
from app.cc_loresheet_spend_gives import dot_gives
from tests.test_loresheet_spend_gives_648 import (  # noqa: F401  (fixtures and helpers)
    DUCHESKI, RETAINER, _app, _approve, _ready, _seed, _SHEET, _staff, _state, _submit, _text, built, mirror,
)

# Pure Ventrue Lineage dot 4: three legendary lineages, each option carrying a rule of its own.
_OPTION_RULES = (
    '+2 dice to Persuasion and Performance in a crowd. If interrupted mid-speech, fury frenzy check (Difficulty 3).',
    "+2 dice to Academics and Leadership when planning or building a domain's defense. "
    'If disrupted mid-plan, fury frenzy check (Difficulty 3).',
    '\u22122 Difficulty to resist fear frenzy from fire. \u22122 dice to resist Dominate from older vampires of '
    "Mithras' line.",
)


def test_a_real_dot_with_rules_inside_its_options_shows_them_after_a_single_approval(built, mirror):
    """The case the one-line message lost: the Mithras option's -2 dice to resist Dominate."""
    found = dot_gives('', 'Pure Ventrue Lineage', 4)
    shown = {line for choice in found.option_choices for option in choice.options
             for line in (*option.gives, *option.notes)}
    assert all(rule in shown for rule in _OPTION_RULES), 'the lookup holds each option rule'

    app = _ready('Pure Ventrue Lineage', 4)
    review = _text(_staff(app).get('/spends/1'))
    resp = _staff(app).post('/spends/1/approve', data={'verified_cost': '12'})

    assert resp.status_code == 200, 'the page itself, as bulk approval does, not a redirect'
    page = _text(resp)
    for rule in _OPTION_RULES:
        assert rule in review, f'the review page: {rule}'
        assert rule in page, f'the page after approving: {rule}'
    assert 'Approved: Loresheet dot' in page
    assert 'Loresheet dot: Pure Ventrue Lineage' in page
    assert 'Approved Pure Ventrue Lineage spend for' in page, 'the success message is still there'
    assert 'class="loresheet-gives"' in page and page.count('class="loresheet-gives"') == 1
    assert _state(app)['statuses'] == ['Approved']
    assert not [m for m in _flashes(resp)], 'no message is left in the cookie for a later page'


def _flashes(resp):
    """Messages that would be carried to a later request: none, as this render consumed them."""
    return [c for c in resp.headers.getlist('Set-Cookie') if '_flashes' in c]


def test_a_non_loresheet_approval_still_redirects_to_the_pending_list(built, mirror):
    app = _app()
    _seed(app, _SHEET)
    _submit(app, 'New Skill', 'Firearms', '', 1)
    client = _staff(app)

    resp = client.post('/spends/1/approve', data={'verified_cost': '3'})

    assert resp.status_code == 302
    assert resp.headers['Location'].endswith('/spends/')
    page = _text(client.get('/spends/'))
    assert 'Approved Firearms spend for' in page
    assert 'Loresheet' not in page
    assert _state(app)['statuses'] == ['Approved']


def test_refreshing_the_page_after_a_single_approval_is_refused_and_changes_nothing(built, mirror):
    app = _ready('Pure Ventrue Lineage', 4)
    client = _staff(app)
    first = client.post('/spends/1/approve', data={'verified_cost': '12'})
    assert first.status_code == 200
    after_first = _state(app)
    assert after_first['statuses'] == ['Approved']

    again = client.post('/spends/1/approve', data={'verified_cost': '12'}, follow_redirects=True)

    assert 'This spend request has already been approved.' in _text(again)
    assert 'Approved Pure Ventrue Lineage spend for' not in _text(again), 'not approved a second time'
    assert _state(app) == after_first, 'nothing charged, patched or audited a second time'
    assert after_first['audits'] == 1


def test_the_sheet_not_updated_warning_is_still_on_the_page(built, mirror, monkeypatch):
    monkeypatch.setattr(spends_module, 'stage_character_patch', lambda _spend: False)
    app = _ready('Pure Ventrue Lineage', 4)
    page = _text(_staff(app).post('/spends/1/approve', data={'verified_cost': '12'}))
    assert 'Approved Pure Ventrue Lineage spend for' in page
    assert 'the character sheet was not updated' in page
    for rule in _OPTION_RULES:
        assert rule in page
    assert _state(app)['statuses'] == ['Approved']


def test_a_once_per_loresheet_grant_is_shown_once_across_single_approvals(built, mirror):
    """Read at the commit, as bulk does: dot 1 approved while dot 2 waits shows the Retainer; dot 2
    approved after it does not, because the loresheet's grant is already on the sheet."""
    app = _app()
    _seed(app, dict(_SHEET, loresheet_purchases=[]))
    _submit(app, 'Loresheet', DUCHESKI, '', 1)
    _submit(app, 'Loresheet', DUCHESKI, '', 2)

    first = _text(_staff(app).post('/spends/1/approve', data={'verified_cost': '3'}))
    second = _text(_staff(app).post('/spends/2/approve', data={'verified_cost': '6'}))

    assert RETAINER in first, 'the dot approved first brings the grant'
    assert RETAINER not in second, 'it is not shown again for the next dot of the same loresheet'
    assert 'Revenant Family: Ducheski' in second
    assert _state(app)['statuses'] == ['Approved', 'Approved']


def test_the_approved_page_for_a_dot_that_gives_nothing_still_says_so(built, mirror):
    app = _ready('The Bahari', 1)
    page = _text(_approve(app, row_id=1, cost=3))
    assert 'Loresheet dot: The Bahari' in page
    assert 'Approving it is all there is to do' in page
