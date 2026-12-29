"""Mystic of the Void without its catalogue (#545 item 4).

The Oblivion powers come from discipline-power-catalog.json (the creator's build,
``npm run catalog``). Where it is missing or unreadable the module does not guess:
a power chosen for the merit is refused as unverifiable, as an Ingrained
Discipline power is (test_ingrained_powers.test_refused_without_the_catalogue).
CI builds the catalogue and requires it (REQUIRE_LORESHEET_CATALOG); the cases
here use stand-in files, so they run on every machine.
"""

import json

import pytest

import app.cc_mystic_of_the_void as mystic
from app.cc_mystic_of_the_void import (
    CATALOG_MISSING,
    CATALOG_UNAVAILABLE,
    OBLIVION_POWERS,
    mystic_known_powers,
    mystic_problems,
    mystic_review,
    mystic_submit_problem,
)


def _sheet(picks, level=1):
    return {
        'clan': 'Hecata',
        'disciplines': [{'name': 'Shadow Cloak', 'level': 1, 'discipline': 'oblivion'}],
        'merits': [{'name': 'Mystic of the Void', 'level': level, 'powers': picks}],
    }


def _point_at(monkeypatch, path):
    monkeypatch.setattr(mystic, '_CATALOG_JSON', str(path))
    mystic._cached_table.cache_clear()


@pytest.fixture(autouse=True)
def _clear_cache():
    yield
    mystic._cached_table.cache_clear()


def _unavailable(monkeypatch, tmp_path, how):
    path = tmp_path / 'discipline-power-catalog.json'
    if how == 'garbled':
        path.write_text('{not json', encoding='utf-8')
    elif how == 'not a list':
        path.write_text('{}', encoding='utf-8')
    elif how == 'no oblivion':
        path.write_text(json.dumps([{'discipline': 'dominate', 'name': 'Compel', 'level': 1}]), encoding='utf-8')
    _point_at(monkeypatch, path)   # 'missing': nothing written


@pytest.fixture(params=['missing', 'garbled', 'not a list', 'no oblivion'])
def no_catalogue(request, monkeypatch, tmp_path):
    _unavailable(monkeypatch, tmp_path, request.param)


def test_the_table_is_empty_without_the_catalogue(no_catalogue):
    assert len(OBLIVION_POWERS) == 0 and 'Ashes to Ashes' not in OBLIVION_POWERS
    assert OBLIVION_POWERS.get('Ashes to Ashes') is None


def test_a_chosen_power_is_refused_as_unverifiable_once(no_catalogue):
    sheet = _sheet(['Ashes to Ashes'], level=2)
    sheet['merits'][0]['powers'] = ['Ashes to Ashes', 'The Binding Fetter', 'Fatal Prediction']
    codes = [code for code, _ in mystic_problems(sheet)]
    assert codes.count(CATALOG_MISSING) == 1
    assert 'mystic_unknown_power' not in codes
    code, message, lines = mystic_submit_problem(sheet)
    assert code == CATALOG_MISSING and CATALOG_UNAVAILABLE in message and lines == [CATALOG_UNAVAILABLE]


def test_a_merit_that_names_nothing_is_not_refused_over_the_catalogue(no_catalogue):
    # No powers chosen (no Oblivion dots, or none yet): there is nothing to check.
    sheet = _sheet([])
    sheet['disciplines'] = []
    assert mystic_problems(sheet) == []


def test_nothing_counts_as_known_without_the_catalogue(no_catalogue):
    assert mystic_known_powers(_sheet(['Ashes to Ashes'])) == []


def test_the_review_page_says_why_and_shows_no_level(no_catalogue):
    review = mystic_review(_sheet(['Ashes to Ashes']))
    assert review['picks'] == [{'name': 'Ashes to Ashes', 'level': None, 'problem': CATALOG_UNAVAILABLE}]
    assert review['flags'] == [CATALOG_UNAVAILABLE]


def test_a_merit_not_taken_is_unaffected(no_catalogue):
    assert mystic_problems({'merits': [], 'disciplines': []}) == []
    assert mystic_review({'merits': []}) is None


def test_the_table_is_read_once_and_kept(monkeypatch, tmp_path):
    path = tmp_path / 'discipline-power-catalog.json'
    path.write_text(json.dumps([{'discipline': 'oblivion', 'name': 'Shadow Cloak', 'level': 1}]), encoding='utf-8')
    _point_at(monkeypatch, path)
    assert dict(OBLIVION_POWERS) == {'Shadow Cloak': 1}
    path.write_text('[]', encoding='utf-8')   # the catalogue only changes with a deploy
    assert dict(OBLIVION_POWERS) == {'Shadow Cloak': 1}
