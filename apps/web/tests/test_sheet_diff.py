"""The lines a sheet change is described with."""

import json

import pytest

from app.sheet_diff import describe_sheet_change, sheet_changes


@pytest.mark.parametrize('old, new, lines', [
    ({'attributes': {'strength': 2}}, {'attributes': {'strength': 3}}, ['Attributes › Strength: 2 → 3']),
    ({'ambition': 'A'}, {}, ['Ambition: removed (was "A")']),
    ({}, {'skills': {'animal_ken': 1}}, ['Skills › Animal ken: added 1']),
    # The type is part of the value.
    ({'humanity': 1}, {'humanity': True}, ['Humanity: 1 → true']),
    ({'humanity': 7}, {'humanity': '7'}, ['Humanity: 7 → "7"']),
    ({'humanity': 1}, {'humanity': 0}, ['Humanity: 1 → 0']),
    # Lists: by name, whatever the order.
    ({'merits': [{'name': 'Haven', 'level': 1}, {'name': 'Fame', 'level': 2}]},
     {'merits': [{'name': 'fame', 'level': 2}, {'name': 'Haven', 'level': 3}]},
     ['Merits › Haven › Level: 1 → 3', 'Merits › Fame › Name: "Fame" → "fame"']),
    ({'convictions': ['a', 'b', 'b']}, {'convictions': ['b', 'c']},
     ['Convictions: removed "a"', 'Convictions: removed "b"', 'Convictions: added "c"']),
    ({'loresheet_purchases': [{'loresheet_id': 'jocalo', 'dot': 1}]},
     {'loresheet_purchases': [{'loresheet_id': 'jocalo', 'dot': 1}, {'loresheet_id': 'jocalo', 'dot': 2}]},
     ['Loresheet purchases: added jocalo (dot 2)']),
    # A shape that changed.
    ({'merits': [1]}, {'merits': 'none'}, ['Merits: [1] → "none"']),
    ({'a': 1}, [1], ['Whole sheet: {"a": 1} → [1]']),
])
def test_changes(old, new, lines):
    assert sheet_changes(old, new) == lines


def test_long_texts_that_differ_at_the_end_do_not_read_the_same():
    [line] = sheet_changes({'history': 'x' * 500 + 'old'}, {'history': 'x' * 500 + 'new'})
    assert 'old"' in line and 'new"' in line and len(line) < 400


def test_a_line_never_contains_a_line_break():
    assert all('\n' not in line for line in sheet_changes(
        {}, {'a\n• b': 1, 'merits': [{'name': 'x\n• y', 'level': 1}]}))


def test_a_change_of_spacing_shows():
    assert sheet_changes({'ambition': 'a  b'}, {'ambition': 'a\nb'}) == ['Ambition: "a  b" → "a\\nb"']


def test_a_lone_surrogate_does_not_reach_the_text():
    [line] = sheet_changes({'ambition': '\ud800'}, {'ambition': 'x'})
    line.encode()


def test_describe_is_never_empty():
    sheet = {'merits': [{'name': 'A'}, {'name': 'B'}]}
    text = json.dumps(sheet)
    assert describe_sheet_change(text, text) == ['Saved with nothing changed.']
    assert 'order or layout' in describe_sheet_change(text, json.dumps({'merits': sheet['merits'][::-1]}))[0]
    assert describe_sheet_change('{bad', text)[0].startswith('The sheet that was replaced could not be read')
    assert describe_sheet_change(None, '{"humanity": 7}') == ['Humanity: added 7']
