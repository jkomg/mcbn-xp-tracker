# ruff: noqa: F811  (fixtures are imported, then named as arguments)
"""The Loresheet-spend display says everything the catalogue says about an effect (#648, round 3).

Rounds 1 and 2 each found one more thing the staff list left out because it relayed text from
loresheet_effects() (a required split's per-option limits, a scoped note, a Discipline's
``noTeacher``, an amalgam substitute's ``use``). The fix is the class, not the instances: every
effect is rendered from its own catalogue fields (``EFFECT_FIELDS``), and an effect with a
field the display does not know is reported as "could not be looked up".

Here: the real cases through the real review routes, an exhaustive walk of EVERY loresheet and
dot in the built catalogue that checks every field a character can receive or that restricts
it appears in the rendered text, and stand-in effects with a field nobody taught the display.
The independent fragments below are written out by hand, not taken from the module.
"""
import html
import json

import pytest

from app.cc_loresheet_spend_gives import EFFECT_FIELDS, dot_gives
from tests.test_duplicate_purchase_refusal import _bulk
from tests.test_loresheet_spend_gives_648 import (  # noqa: F401  (fixtures and helpers)
    BUILT, _approve, _pending, _point_at, _ready, _review, _seed, _shown, _submit, _text, _staff, _app,
    _SHEET, _state, built, mirror,
)


# ── The three reported cases, through the real routes ─────────────────────────

def test_a_required_split_shows_every_options_limits(built, mirror):
    """Theo Bell dot 5 said 'place 5 dots among Contacts, Haven, Mawla, Retainer': three of the
    four may take only 3 dots, and the catalogue's own note was gone."""
    app = _ready('Theo Bell', 5)
    line = ('place 5 dots among Contacts (up to 3 dots), Haven (up to 3 dots), Mawla, '
            'Retainer (up to 3 dots) (a small loyal Brujah following, until they rebel; '
            'Haven means safe houses)')
    for page in (_pending(app), _review(app)):
        assert line in page
    assert line in _text(_approve(app, row_id=1, cost=15))


def test_a_required_split_shows_exact_ratings_and_minimums(built, mirror):
    """Circulatory System dot 5: Business Establishment starts at 2, six options are exactly 1."""
    app = _ready('Circulatory System', 5)
    page = _review(app)
    for fragment in ('Business Establishment (2 to 3 dots)', 'Hidden Armory (exactly 1 dot)',
                     'Spare Plates (exactly 2 dots)', 'Smugglers Stash (up to 2 dots)',
                     'Holy Ground (exactly 1 dot)', 'Contacts, Allies: Effectiveness'):
        assert fragment in page, fragment


def test_a_scoped_split_keeps_its_restriction(built, mirror):
    """Mithras dot 4: the dots count only in domains where the cult is present."""
    app = _ready('Cult of Mithras', 4)
    for page in (_review(app), _text(_approve(app, row_id=1, cost=12))):
        assert 'only in domains where the cult is present' in page
        assert 'scoped' in page


def test_an_amalgam_substitute_names_what_is_used_and_where(built, mirror):
    """Vollgirre dot 2: Presence stands in for Dominate or Blood Sorcery, in PROTEAN amalgams."""
    app = _ready('Descendant of Baron Vollgirre', 2)
    page = _review(app)
    assert 'Presence substitutes for Dominate or Blood Sorcery in Protean amalgams' in page
    assert 'stands in' not in page
    page = _review(app)
    assert 'Requires: Vicissitude among the first 2 Protean powers (your second Protean dot)' in page
    assert 'Staff check (Protean): At Protean 4 the dot says to take a power' in page


# ── The reminder after a single approval says what the review page says (round 6) ──

def test_the_page_after_approving_keeps_the_rules_the_review_page_showed(built, mirror):
    """Vollgirre dot 2 for a Toreador: the review page lists the amalgam substitute and the
    required Vicissitude power; the flash after approving listed only the pricing and the
    Dark Secret, so the rules were gone once the request left the queue. (Round 7: the page after
    approving is now the bulk results page itself, so this holds by construction.)"""
    app = _ready('Descendant of Baron Vollgirre', 2, {'clan': 'Toreador'})
    review = _review(app)
    rules = ('Presence substitutes for Dominate or Blood Sorcery in Protean amalgams',
             'Requires: Vicissitude among the first 2 Protean powers (your second Protean dot)',
             'Staff check (Protean): At Protean 4 the dot says to take a power')
    for line in rules:
        assert line in review, line
    flashed = _text(_approve(app, row_id=1, cost=6))
    assert _state(app)['statuses'] == ['Approved']
    for line in rules:
        assert line in flashed, line
    assert 'Play notes (nothing to add to the sheet)' in flashed


def test_the_reminder_keeps_play_notes_on_a_dot_that_adds_nothing(built, mirror):
    app = _ready('The Bahari', 5)
    found = dot_gives('', 'The Bahari', 5)
    assert found.state == 'nothing' and found.notes
    flashed = _text(_approve(app, row_id=1, cost=15))
    for note in found.notes:
        assert note in flashed, note


def test_a_dot_without_notes_gets_no_notes_block_after_approving(built, mirror):
    found = dot_gives('', 'Theo Bell', 4)
    assert found.state == 'gives' and not found.notes
    app = _ready('Theo Bell', 4)
    assert 'Play notes' not in _text(_approve(app, row_id=1, cost=12))


def _every_note(found):
    """Every rule and play note a dot carries: its own, and those inside the options of its picks."""
    def walk(choice):
        for option in choice.options:
            yield from option.notes
            for inner in option.choices:
                yield from walk(inner)
    yield from found.notes
    for choice in found.option_choices:
        yield from walk(choice)


def test_the_page_after_approving_carries_every_note_of_every_real_dot(built, mirror):
    """The partial both the bulk page and the single-approval page render shows the notes inside
    pick options too (Pure Ventrue Lineage, Mithras: "-2 dice to resist Dominate ...")."""
    from flask import render_template
    cat = json.load(open(BUILT, encoding='utf-8'))
    app = _app()
    checked = option_notes = 0
    with app.test_request_context():
        for entry in cat:
            for dot in entry['dots']:
                found = dot_gives('', entry['name'], dot['dot'])
                page = html.unescape(render_template('spends/_loresheet_gives.html', gives=found))
                for note in _every_note(found):
                    assert note in page, (entry['name'], dot['dot'], note)
                    checked += 1
                option_notes += sum(1 for _ in _every_note(found)) - len(found.notes)
    assert checked > 100, checked
    assert option_notes > 0, 'the catalogue has notes inside pick options: the case this guards'


@pytest.mark.parametrize('name, dot, discipline, price', [
    ('Descendant of the Ankou', 2, 'Oblivion', 'in-clan'),
    ('Descendant of Baron Vollgirre', 2, 'Protean', 'in-clan'),
    ('Descendant of Kerwiya', 1, 'Obfuscate', 'out-of-clan'),
])
def test_a_discipline_that_needs_no_teacher_says_so(built, mirror, name, dot, discipline, price):
    app = _ready(name, dot)
    line = f'Discipline: {discipline} is bought at the {price} price, no teacher needed'
    assert line in _review(app) and line in _pending(app)
    assert line in _text(_approve(app, row_id=1, cost=9))


def test_a_discipline_that_needs_a_teacher_does_not_say_otherwise(built):
    (line,) = dot_gives('', 'Tegyrius the Vizier', 4).gives
    assert 'teacher' not in line


def test_the_bulk_results_page_shows_the_same_limits(built, mirror):
    app = _app()
    _seed(app, _SHEET)
    _submit(app, 'Loresheet', 'Theo Bell', '', 5)
    page = _text(_bulk(app, 1))
    assert 'Contacts (up to 3 dots), Haven (up to 3 dots), Mawla, Retainer (up to 3 dots)' in page


# ── Every field of every effect of every real dot ─────────────────────────────

# What the test expects to see in the text for each field, written out here independently.
_HANDLED = {
    'background': {'kind', 'name', 'level', 'note', 'scoped'},
    'merit': {'kind', 'name', 'level', 'note'},
    'flaw': {'kind', 'name', 'level', 'note'},
    'bonus': {'kind', 'text'},
    'split': {'kind', 'total', 'options', 'optional', 'note', 'scoped', 'min', 'max'},
    'pick': {'kind', 'prompt', 'options'},
    'specialty': {'kind', 'skill', 'name', 'outsideLimit'},
    'discipline': {'kind', 'disciplines', 'price', 'note', 'noTeacher'},
    'requiresPower': {'kind', 'discipline', 'atRating', 'power', 'note'},
    'staffPowerCheck': {'kind', 'discipline', 'text'},
    'amalgamSubstitute': {'kind', 'discipline', 'use', 'instead'},
}


def _dots_word(n):
    return f'{n} dot{"" if n == 1 else "s"}'


def _title(text):
    return ' '.join(w[:1].upper() + w[1:] for w in text.split(' '))


def _fragments(effect):
    """Text the display MUST contain for this one effect: one fragment per field it carries."""
    kind = effect['kind']
    out = []
    if kind in ('background', 'merit', 'flaw'):
        out += [effect['name'], _dots_word(effect['level'])]
        out += [f'({effect["note"]})'] if effect.get('note') else []
        out += ['scoped'] if effect.get('scoped') else []
    elif kind == 'bonus':
        out.append(effect['text'])
    elif kind == 'split':
        total = effect['total']
        out.append(('optionally place up to ' if effect.get('optional') else 'place ') + _dots_word(total))
        for option in effect['options']:
            cap = min(effect['max'][option], total) if option in effect.get('max', {}) else total
            floor = effect.get('min', {}).get(option, 1)
            if floor <= 1 and cap >= total:
                out.append(option)
            elif floor == cap:
                out.append(f'{option} (exactly {_dots_word(cap)})')
            elif floor > 1:
                out.append(f'{option} ({floor} to {_dots_word(cap)})')
            else:
                out.append(f'{option} (up to {_dots_word(cap)})')
        out += [f'({effect["note"]})'] if effect.get('note') else []
        out += ['scoped'] if effect.get('scoped') else []
    elif kind == 'pick':
        out += [effect['prompt'], *(o['label'] for o in effect['options'])]
    elif kind == 'specialty':
        out.append(_title(effect['skill']))
        out += [effect['name']] if effect.get('name') else ['name your']
        out += ['one-per-dot'] if effect.get('outsideLimit') else []
    elif kind == 'discipline':
        out += [f'Discipline: {_title(d)} is bought at the {effect["price"]} price' for d in effect['disciplines']]
        out += ['no teacher needed'] if effect.get('noTeacher') else []
        out += [f'({effect["note"]})'] if effect.get('note') else []
    elif kind == 'requiresPower':
        out += [f'Requires: {effect["power"]} among the first {effect["atRating"]} {_title(effect["discipline"])} powers']
        out += [f'({effect["note"]})'] if effect.get('note') else []
    elif kind == 'staffPowerCheck':
        out += [_title(effect['discipline']), effect['text']]
    elif kind == 'amalgamSubstitute':
        out.append(f'{_title(effect["use"])} substitutes for '
                   + ' or '.join(_title(i) for i in effect['instead'])
                   + f' in {_title(effect["discipline"])} amalgams')
    else:
        raise AssertionError(f'a kind this test does not know: {kind}')
    return out


def _all_effects(entry, dot):
    def walk(effects):
        for effect in effects:
            yield effect
            if effect['kind'] == 'pick':
                for option in effect['options']:
                    yield from walk(option['effects'])
    yield from walk(dot['effects'])
    yield from walk(entry.get('anyDotEffects') or [])


def _catalogue():
    return json.load(open(BUILT, encoding='utf-8'))


def test_the_fields_the_module_knows_are_the_fields_this_test_checks():
    assert {k: set(v) for k, v in EFFECT_FIELDS.items()} == _HANDLED


def test_the_real_catalogue_uses_no_field_nobody_has_taught_the_display(built):
    seen = {}
    for entry in _catalogue():
        for dot in entry['dots']:
            for effect in _all_effects(entry, dot):
                seen.setdefault(effect['kind'], set()).update(effect)
                if effect['kind'] == 'pick':
                    for option in effect['options']:
                        assert set(option) <= {'label', 'effects'}, option
    assert seen and all(fields <= _HANDLED[kind] for kind, fields in seen.items()), seen


def test_every_field_of_every_effect_of_every_real_dot_is_shown(built):
    entries = _catalogue()
    assert len(entries) >= 100, 'the catalogue the build wrote is incomplete'
    dots = effects = 0
    kinds = set()
    for entry in entries:
        for dot in entry['dots']:
            dots += 1
            found = dot_gives('', entry['name'], dot['dot'])
            where = (entry['name'], dot['dot'], found.reason)
            if entry.get('status') == 'banned' or dot.get('status') == 'banned':
                assert found.state == 'banned', where
                continue
            if found.state == 'unknown':
                # Only a printed name the catalogue lists twice, with copies that differ, may be unknown.
                assert 'more than once' in found.reason, where
                continue
            shown = _shown(found)
            assert found.state in ('gives', 'nothing'), where
            for effect in _all_effects(entry, dot):
                effects += 1
                kinds.add(effect['kind'])
                for fragment in _fragments(effect):
                    assert fragment in shown, (where, effect['kind'], fragment)
                # Everything that gives something is never reported as nothing to add.
                if effect['kind'] not in ('bonus', 'staffPowerCheck', 'requiresPower', 'amalgamSubstitute'):
                    assert found.state == 'gives', where
    assert dots == sum(len(e['dots']) for e in entries) >= 700 and effects >= 500, (dots, effects)
    assert kinds == set(_HANDLED), kinds ^ set(_HANDLED)


# ── A field the display was never taught is "could not be looked up" ──────────

_MINIMAL = {
    'background': {'kind': 'background', 'name': 'Herd', 'level': 1},
    'merit': {'kind': 'merit', 'name': 'Iron Will', 'level': 1},
    'flaw': {'kind': 'flaw', 'name': 'Enemy', 'level': 1},
    'bonus': {'kind': 'bonus', 'text': 'A note'},
    'split': {'kind': 'split', 'total': 2, 'options': ['Herd', 'Allies'], 'max': {'Herd': 2, 'Allies': 2},
              'min': {'Herd': 1, 'Allies': 1}},
    'pick': {'kind': 'pick', 'prompt': 'Choose', 'options': [{'label': 'A', 'effects': []}]},
    'specialty': {'kind': 'specialty', 'skill': 'occult'},
    'discipline': {'kind': 'discipline', 'disciplines': ['auspex'], 'price': 'in-clan'},
    'requiresPower': {'kind': 'requiresPower', 'discipline': 'protean', 'atRating': 2, 'power': 'Vicissitude'},
    'staffPowerCheck': {'kind': 'staffPowerCheck', 'discipline': 'oblivion', 'text': 'Check it'},
    'amalgamSubstitute': {'kind': 'amalgamSubstitute', 'discipline': 'protean', 'use': 'presence',
                          'instead': ['dominate']},
}


def _stand_in(tmp_path, monkeypatch, effects, any_dot=None):
    path = tmp_path / 'catalogue.json'
    path.write_text(json.dumps([{
        'id': 'odd', 'name': 'Odd Sheet', 'source': 'core', 'status': None, 'anyDotEffects': any_dot or [],
        'dots': [{'dot': 1, 'name': 'Odd', 'status': None, 'effects': effects}]}]), encoding='utf-8')
    _point_at(monkeypatch, path)
    return dot_gives('', 'Odd Sheet', 1)


def test_the_minimal_effect_of_every_kind_is_one_the_display_can_show(tmp_path, monkeypatch):
    assert set(_MINIMAL) == set(EFFECT_FIELDS)
    for kind, effect in _MINIMAL.items():
        assert _stand_in(tmp_path, monkeypatch, [effect]).state != 'unknown', kind


@pytest.mark.parametrize('kind', sorted(_MINIMAL))
def test_an_effect_with_a_field_the_display_does_not_know_could_not_be_looked_up(tmp_path, monkeypatch, kind):
    found = _stand_in(tmp_path, monkeypatch, [{**_MINIMAL[kind], 'mysteryField': True}])
    assert found.state == 'unknown' and 'cannot show' in found.reason, kind
    assert found.gives == () and 'could not' in found.instruction


@pytest.mark.parametrize('kind', sorted(set(_MINIMAL) - {'requiresPower', 'staffPowerCheck', 'amalgamSubstitute'}))
def test_the_same_inside_a_pick_option(tmp_path, monkeypatch, kind):
    pick = {'kind': 'pick', 'prompt': 'Choose', 'options': [
        {'label': 'A', 'effects': [{**_MINIMAL[kind], 'mysteryField': 1}]}]}
    assert _stand_in(tmp_path, monkeypatch, [pick]).state == 'unknown', kind


def test_a_pick_option_with_a_field_the_display_does_not_know_could_not_be_looked_up(tmp_path, monkeypatch):
    pick = {'kind': 'pick', 'prompt': 'Choose', 'options': [{'label': 'A', 'effects': [], 'cost': 1}]}
    assert _stand_in(tmp_path, monkeypatch, [pick]).state == 'unknown'


def test_a_once_per_sheet_effect_with_an_unknown_field_could_not_be_looked_up(tmp_path, monkeypatch):
    found = _stand_in(tmp_path, monkeypatch, [], any_dot=[{'kind': 'bonus', 'text': 'x', 'mystery': 1}])
    assert found.state == 'unknown'


@pytest.mark.parametrize('effect', [
    {**_MINIMAL['split'], 'max': {'Herd': 'lots', 'Allies': 2}},
    {**_MINIMAL['split'], 'min': {'Nowhere': 1}},
    {**_MINIMAL['split'], 'optional': 'yes'},
    {**_MINIMAL['discipline'], 'noTeacher': 'yes'},
    {**_MINIMAL['specialty'], 'outsideLimit': 1},
    {**_MINIMAL['background'], 'scoped': 'yes'},
    {**_MINIMAL['requiresPower'], 'atRating': 0},
    {**_MINIMAL['amalgamSubstitute'], 'instead': []},
    {**_MINIMAL['amalgamSubstitute'], 'use': ''},
    {**_MINIMAL['staffPowerCheck'], 'text': 7},
    {**_MINIMAL['background'], 'note': 3},
])
def test_a_known_field_with_a_value_nobody_can_read_could_not_be_looked_up(tmp_path, monkeypatch, effect):
    assert _stand_in(tmp_path, monkeypatch, [effect]).state == 'unknown'


def test_a_stand_in_effect_with_every_field_set_shows_all_of_them(tmp_path, monkeypatch):
    effects = [
        {'kind': 'background', 'name': 'Domain', 'level': 2, 'note': 'north end', 'scoped': True},
        {'kind': 'split', 'total': 4, 'options': ['Herd', 'Allies', 'Mawla'], 'optional': True,
         'note': 'one only', 'scoped': True, 'max': {'Herd': 2, 'Allies': 4, 'Mawla': 1},
         'min': {'Herd': 2, 'Allies': 1, 'Mawla': 1}},
        {'kind': 'specialty', 'skill': 'animal ken', 'outsideLimit': True},
        {'kind': 'discipline', 'disciplines': ['protean'], 'price': 'out-of-clan', 'note': 'by night',
         'noTeacher': True},
        {'kind': 'requiresPower', 'discipline': 'protean', 'atRating': 3, 'power': 'Shapechange', 'note': 'soon'},
        {'kind': 'amalgamSubstitute', 'discipline': 'oblivion', 'use': 'auspex', 'instead': ['fortitude']},
    ]
    found = _stand_in(tmp_path, monkeypatch, effects)
    shown = _shown(found)
    for effect in effects:
        for fragment in _fragments(effect):
            assert fragment in shown, fragment
    assert 'Auspex substitutes for Fortitude in Oblivion amalgams' in shown
