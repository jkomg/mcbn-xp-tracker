"""What the dot a Loresheet spend buys gives, for staff to add by hand (#648).

A Loresheet dot bought with XP after creation is stored as ``{loresheet_id, dot}``
with the loresheet as the player typed it ("Theo Bell"), not by catalogue id
("theo-bell"), so held_dots() (exact ids only) finds nothing and the grants code gives
the character nothing. Nothing is written for it either: approval charges the XP and
records the dot, and nobody is asked for a split, pick or unnamed specialty.

This module is DISPLAY ONLY. It looks up what the dot would give and says so to staff,
plainly, wherever a spend can be approved and again after approval. It writes nothing.

It does NOT widen held_dots() or loresheet_grants(). Those feed approval and submission:
roster_backgrounds() (what approval puts on the Backgrounds tracker), the background
write-ups a submit requires, loresheet bans, Discipline prices (cc_xp), flaw links, merit
restrictions, required powers and the draft review page. Recognising typed names there
would add backgrounds to the tracker on a re-approval, reprice Disciplines and start
refusing characters who hold a typed-name dot, so none of them is changed (the same
choice cc_xp makes with ``loose``, #582). The wider matching lives here only, and
reuses the repeat-purchase guard's matcher (character_sheet._identify_loresheet and
loresheet_purchase_matches, #590), so there is still ONE way to tell which loresheet a
typed name means.

Every effect is rendered from the catalogue's own fields (``_render``), never relayed from
loresheet_effects() or its open-choice text: that function answers what the SITE would add
for a draft, so it shortens a required split to "place 5 dots among ...", counts an optional
one nobody filled in as complete and ignores a Discipline's ``noTeacher`` and an amalgam
substitute. Each kind's fields are listed in ``EFFECT_FIELDS``; an effect carrying a field,
kind or shape this module does not know is reported as "could not be looked up" and never
shown without it (#648: three rounds of review each found one more field left out).

Anything the catalogue cannot answer (missing or unreadable, a name it does not know, a
dot it lacks, an effect this module cannot show) is reported as "could not be looked
up", never as "gives nothing". Only a dot whose effects are all play notes, or that has
none, is reported as giving nothing mechanical.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from .cc_loresheet_effects import entry_dots, held_dots

logger = logging.getLogger(__name__)

CATEGORY = 'Loresheet'

# The same words everywhere the result is shown, so no page can say less than another.
ADD_BY_HAND = ('The site does not add this: approving only charges the XP and records the dot. '
               'Add it to the character by hand.')
NOTHING_TO_ADD = ('Nothing to add: the dot has no background, merit, flaw or specialty '
                  '(play notes only), so approving it is all there is to do.')
LOOKUP_FAILED = ('The site could not look up what this dot gives, so do NOT assume it gives '
                 'nothing: check the loresheet and add anything it grants by hand.')

# How deep a catalogue pick may nest before this page gives up and says it cannot show it.
_MAX_DEPTH = 6


class _CannotShow(Exception):
    """An effect or option this page cannot show: the lookup reports it as unknown."""


@dataclass(frozen=True)
class Option:
    """One option of a pick: its label as the player sees it, what it adds, and what it asks next."""
    label: str
    gives: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()
    choices: tuple['Choice', ...] = ()


@dataclass(frozen=True)
class Choice:
    """A choice nobody has made: ``text`` and, for a pick, every option, nested as the catalogue has them."""
    text: str
    options: tuple[Option, ...] = ()

    @property
    def has_nested(self) -> bool:
        return any(o.choices for o in self.options)

    def flat(self) -> str:
        """One line for a flash message: the options one level deep (the page shows the rest)."""
        if not self.options:
            return self.text
        shown = ' | '.join(o.label + (f' → {", ".join(o.gives)}' if o.gives else '') for o in self.options)
        more = ' Each option then has further choices: see the review page.' if self.has_nested else ''
        return f'{self.text}: {shown}.{more}'


@dataclass(frozen=True)
class DotGives:
    """The lookup's answer. ``state`` is one of:

    ``gives``    something to add and/or a choice the player has not made;
    ``nothing``  play notes only, or no effects: nothing to add;
    ``banned``   the catalogue lists the loresheet or dot as banned: it gives nothing;
    ``unknown``  could not be looked up (``reason`` says why).
    """
    state: str
    typed: str
    dot: int | None
    loresheet: str = ''
    dot_name: str = ''
    gives: tuple[str, ...] = ()
    choices: tuple[str, ...] = ()
    option_choices: tuple[Choice, ...] = ()
    notes: tuple[str, ...] = ()
    reason: str = ''

    @property
    def title(self) -> str:
        """``Theo Bell • Bell's Circle (dot 4)``, or what was typed when it is not known."""
        who = self.loresheet or self.typed or 'a loresheet'
        dot = f'dot {self.dot}' if self.dot is not None else 'a dot'
        return f'{who} • {self.dot_name} ({dot})' if self.dot_name else f'{who} ({dot})'

    @property
    def needs_hand_work(self) -> bool:
        """Whether staff may have something to add: it gives, or could not be looked up."""
        return self.state in ('gives', 'unknown')

    @property
    def instruction(self) -> str:
        return {'gives': ADD_BY_HAND, 'unknown': LOOKUP_FAILED, 'nothing': NOTHING_TO_ADD,
                'banned': 'The catalogue lists this as banned, so it gives nothing here; check '
                          'whether the request should be approved at all.'}[self.state]

    def summary(self) -> str:
        """One plain-text paragraph for a flash message (the template escapes it)."""
        parts = [f'Loresheet dot {self.title}.']
        if self.state == 'unknown':
            parts.append(f'What it gives could not be looked up ({self.reason}).')
        if self.gives:
            parts.append('It gives: ' + '; '.join(self.gives) + '.')
        if self.choices or self.option_choices:
            said = '; '.join([*self.choices, *(c.flat() for c in self.option_choices)])
            parts.append(f'Choices nobody has made yet: {said}' + ('' if said.endswith('.') else '.'))
        parts.append(self.instruction)
        return ' '.join(parts)


def _title(text: str) -> str:
    return ' '.join(w[:1].upper() + w[1:] for w in text.split(' '))


def _dots(level: int) -> str:
    return f'{level} dot{"" if level == 1 else "s"}'


# Every field each effect kind may carry in the catalogue (loresheetEffects.ts). An effect with
# a field not listed here is one this page does not know how to read, so it is reported as one
# the lookup could not show, never shown without it. Add a field here only together with the
# line in _render() that says what it means, and the case in the exhaustive catalogue test.
EFFECT_FIELDS: dict[str, frozenset[str]] = {
    'background': frozenset({'kind', 'name', 'level', 'note', 'scoped'}),
    'merit': frozenset({'kind', 'name', 'level', 'note'}),
    'flaw': frozenset({'kind', 'name', 'level', 'note'}),
    'bonus': frozenset({'kind', 'text'}),
    'split': frozenset({'kind', 'total', 'options', 'optional', 'note', 'scoped', 'min', 'max'}),
    'pick': frozenset({'kind', 'prompt', 'options'}),
    'specialty': frozenset({'kind', 'skill', 'name', 'outsideLimit'}),
    'discipline': frozenset({'kind', 'disciplines', 'price', 'note', 'noTeacher'}),
    'requiresPower': frozenset({'kind', 'discipline', 'atRating', 'power', 'note'}),
    'staffPowerCheck': frozenset({'kind', 'discipline', 'text'}),
    'amalgamSubstitute': frozenset({'kind', 'discipline', 'use', 'instead'}),
}
OPTION_FIELDS = frozenset({'label', 'effects'})

# Kinds that only make sense on the dot itself, never inside the option of a pick.
_STAFF_ONLY = frozenset({'staffPowerCheck', 'requiresPower', 'amalgamSubstitute'})
# What the catalogue's once-per-sheet effects (anyDotEffects) may be: the creator types them so.
_ANY_DOT_KINDS = frozenset({'bonus', 'background', 'merit', 'flaw'})

SCOPED = '[scoped: only counts in one place or faction]'
OUTSIDE_LIMIT = "(does not count toward the skill's one-per-dot specialty limit)"
NO_TEACHER = ', no teacher needed'


def _str(effect: dict, key: str, *, required: bool = True) -> str:
    """A text field, ``''`` when it is absent and not required; anything else that is not text
    (or an empty required text) is an effect this page cannot show."""
    value = effect.get(key)
    if value is None and not required:
        return ''
    if not isinstance(value, str) or (required and not value.strip()):
        raise _CannotShow
    return value


def _flag(effect: dict, key: str) -> bool:
    value = effect.get(key)
    if value is None:
        return False
    if not isinstance(value, bool):
        raise _CannotShow
    return value


def _note(effect: dict) -> str:
    text = _str(effect, 'note', required=False)
    return f' ({text})' if text else ''


def _level(effect: dict) -> int:
    level = _int(effect.get('level'))
    if level is None or level < 1:
        raise _CannotShow
    return level


def _int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _limit(total: int, low: int | None, high: int | None) -> str:
    """What the catalogue allows one option of a split to take, when that is less than anything:
    ``(up to 3 dots)``, ``(exactly 1 dot)``, ``(2 to 3 dots)``. An option that may take 1 dot up
    to the whole total has no limit worth saying."""
    cap = total if high is None else min(high, total)
    floor = 1 if low is None else low
    if floor <= 1 and cap >= total:
        return ''
    if floor == cap:
        return f' (exactly {_dots(cap)})'
    if floor > 1:
        return f' ({floor} to {_dots(cap)})'
    return f' (up to {_dots(cap)})'


def _limits(effect: dict, key: str, options: list[str]) -> dict[str, int]:
    """The split's ``min`` or ``max`` per option: absent is no limit, anything else must be a
    whole number for each of the split's own options and for no other."""
    raw = effect.get(key)
    if raw is None:
        return {}
    if not isinstance(raw, dict) or set(raw) - set(options):
        raise _CannotShow
    out = {}
    for option, value in raw.items():
        number = _int(value)
        if number is None or number < 0:
            raise _CannotShow
        out[option] = number
    return out


def _split_choice(effect: dict) -> str:
    """A split nobody has placed, from the catalogue's own fields: how many dots, every option
    with its own minimum and maximum, the note and whether it is scoped. The player may place
    ``total`` dots, or with ``optional`` up to that many or none. The site adds neither."""
    options = effect.get('options')
    if not isinstance(options, list) or not options or not all(isinstance(o, str) and o for o in options):
        raise _CannotShow
    total = _int(effect.get('total'))
    if total is None or total < 1:
        raise _CannotShow
    optional = _flag(effect, 'optional')
    lows, highs = _limits(effect, 'min', options), _limits(effect, 'max', options)
    listed = ', '.join(f'{o}{_limit(total, lows.get(o), highs.get(o))}' for o in options)
    verb = f'optionally place up to {_dots(total)}' if optional else f'place {_dots(total)}'
    return f'{verb} among {listed}{_note(effect)}' + (f' {SCOPED}' if _flag(effect, 'scoped') else '')


def _discipline_lines(effect: dict) -> list[str]:
    names = effect.get('disciplines')
    price = effect.get('price')
    if price not in ('in-clan', 'out-of-clan') or not isinstance(names, list) or not names \
            or not all(isinstance(n, str) and n.strip() for n in names):
        raise _CannotShow
    teacher = NO_TEACHER if _flag(effect, 'noTeacher') else ''
    return [f'Discipline: {_title(n)} is bought at the {price} price{teacher}{_note(effect)}' for n in names]


def _render(effect: Any, depth: int, *, top: bool) -> tuple[list[str], list[str], list[Choice]]:
    """``(gives, notes, choices)`` for ONE catalogue effect, read from its own fields.

    Nothing is relayed from another helper's text: every field the catalogue defines for the
    kind is read here and said, and an effect with a field, kind or shape this page does not
    know raises _CannotShow so the lookup reports it as unknown rather than leaving it out.
    ``top`` is whether it sits on the dot itself (the staff-only kinds may only do so).
    """
    if depth > _MAX_DEPTH or not isinstance(effect, dict):
        raise _CannotShow
    kind = effect.get('kind')
    allowed = EFFECT_FIELDS.get(kind) if isinstance(kind, str) else None
    if allowed is None or set(effect) - allowed or (kind in _STAFF_ONLY and not top):
        raise _CannotShow
    gives: list[str] = []
    notes: list[str] = []
    choices: list[Choice] = []
    if kind in ('background', 'merit', 'flaw'):
        scoped = f' {SCOPED}' if _flag(effect, 'scoped') else ''
        gives.append(f'{kind.title()}: {_str(effect, "name")}, {_dots(_level(effect))}{_note(effect)}{scoped}')
    elif kind == 'bonus':
        notes.append(_str(effect, 'text'))
    elif kind == 'split':
        choices.append(Choice(_split_choice(effect)))
    elif kind == 'pick':
        choices.append(_pick_choice(effect, depth + 1))
    elif kind == 'specialty':
        skill = _title(_str(effect, 'skill'))
        outside = f' {OUTSIDE_LIMIT}' if _flag(effect, 'outsideLimit') else ''
        name = _str(effect, 'name', required=False).strip()
        if name:
            gives.append(f'Specialty: {name} in {skill}{outside}')
        else:
            choices.append(Choice(f'name your {skill} specialty{outside}'))
    elif kind == 'discipline':
        gives.extend(_discipline_lines(effect))
    elif kind == 'requiresPower':
        rating = _int(effect.get('atRating'))
        if rating is None or rating < 1:
            raise _CannotShow
        notes.append(f'Requires: {_str(effect, "power")} among the first {rating} '
                     f'{_title(_str(effect, "discipline"))} powers{_note(effect)}')
    elif kind == 'staffPowerCheck':
        notes.append(f'Staff check ({_title(_str(effect, "discipline"))}): {_str(effect, "text")}')
    else:  # amalgamSubstitute: ``use`` takes the place of any of ``instead`` in ``discipline`` amalgams
        instead = effect.get('instead')
        if not isinstance(instead, list) or not instead or not all(isinstance(i, str) and i.strip() for i in instead):
            raise _CannotShow
        notes.append(f'{_title(_str(effect, "use"))} substitutes for '
                     f'{" or ".join(_title(i) for i in instead)} in {_title(_str(effect, "discipline"))} amalgams')
    return gives, notes, choices


def _effects_of(effects: Any, depth: int, *, top: bool = False) -> tuple[tuple[str, ...], tuple[str, ...], tuple[Choice, ...]]:
    """``(gives, notes, choices)`` for a list of effects (the dot's, or one option of a pick's)."""
    if depth > _MAX_DEPTH or not isinstance(effects, list):
        raise _CannotShow
    gives: list[str] = []
    notes: list[str] = []
    choices: list[Choice] = []
    for effect in effects:
        g, n, c = _render(effect, depth, top=top)
        gives += g
        notes += n
        choices += c
    return tuple(gives), tuple(notes), tuple(choices)


def _pick_choice(effect: dict, depth: int = 0) -> Choice:
    """An open ``pick`` with every option's label, what it gives and the choices inside it."""
    options = effect.get('options')
    if not isinstance(options, list) or not options:
        raise _CannotShow
    prompt = _str(effect, 'prompt')
    out = []
    for option in options:
        if not isinstance(option, dict) or set(option) - OPTION_FIELDS or not isinstance(option.get('label'), str):
            raise _CannotShow
        gives, notes, choices = _effects_of(option.get('effects') or [], depth)
        out.append(Option(option['label'], gives, notes, choices))
    return Choice(f'Options for "{prompt}"', tuple(out))


def _held_numbers(data: dict | None, entry_ids: set[str], entries: list[dict], found: Any, typed: str) -> set[int]:
    """The dot numbers of this loresheet the sheet already holds, under any spelling:
    purchases the repeat-purchase guard's matcher recognises (a typed name, a printed
    name, a catalogue id) and the dots held_dots() finds (Freebies merits)."""
    from .character_sheet import loresheet_purchase_matches
    if not isinstance(data, dict):
        return set()
    held: set[int] = set()
    purchases = data.get('loresheet_purchases')
    for lp in purchases if isinstance(purchases, list) else []:
        number = lp.get('dot') if isinstance(lp, dict) else None
        if isinstance(number, int) and not isinstance(number, bool) \
                and loresheet_purchase_matches(lp, typed, number, found):
            held.add(number)
    for entry, dot in held_dots(data, entries):
        if entry['id'] in entry_ids and isinstance(dot.get('dot'), int):
            held.add(dot['dot'])
    return held


def _read_one(entry: dict, dot: dict, any_dot_given: bool) -> tuple | None:
    """``(gives, choices, option_choices, notes)`` for one catalogue dot, or None when an
    effect on it is one this module cannot show.

    Every effect is rendered from the catalogue itself (_render), not from what the grants
    code makes of it: that code answers a different question (what the SITE would add for a
    draft) and drops or shortens what it does not add, such as a required split's limits."""
    effects = dot.get('effects')
    any_dot = entry.get('anyDotEffects')
    if not isinstance(effects, list) or any_dot not in (None, []) and not (
            isinstance(any_dot, list)
            and all(isinstance(e, dict) and e.get('kind') in _ANY_DOT_KINDS for e in any_dot)):
        return None
    try:
        # The once-per-sheet effects come with the first dot held, so a sheet that already
        # holds another dot of this loresheet got them then. They are read either way, so one
        # this page cannot show is never left out of a lookup that would have shown it.
        own = _effects_of(effects, 0, top=True)
        extra = _effects_of(any_dot or [], 0, top=True)
    except _CannotShow:
        return None
    if not any_dot_given:
        own = (own[0] + extra[0], own[1] + extra[1], own[2] + extra[2])
    gives, notes, found = own
    choices = [c.text for c in found if not c.options]
    option_choices = [c for c in found if c.options]
    return (tuple(dict.fromkeys(gives)), tuple(choices), tuple(option_choices), tuple(dict.fromkeys(notes)))


def dot_gives(character_name: str, trait_name: str, dot: Any) -> DotGives:
    """What dot ``dot`` of the loresheet ``trait_name`` names gives (never raises).

    ``character_name`` is read only to see whether the sheet already holds another dot of
    the loresheet, whose once-per-sheet effects were given then.
    """
    typed = str(trait_name or '').strip()
    number = dot if isinstance(dot, int) and not isinstance(dot, bool) else None

    def unknown(reason: str, **fields: Any) -> DotGives:
        return DotGives('unknown', typed, number, reason=reason, **fields)

    try:
        return _dot_gives(character_name, typed, number, unknown)
    except Exception:  # a page that lists spends must never fail because of this lookup
        logger.exception('loresheet dot lookup failed for %s / %s', character_name, typed)
        return unknown('the lookup failed')


def _dot_gives(character_name: str, typed: str, number: int | None, unknown) -> DotGives:
    # Imported here: character_sheet and the blueprints import this module's neighbours.
    from .character_sheet import _identify_loresheet, _load_approved_sheet_data
    from .cc_background_stories import _read_catalog

    entries, problem = _read_catalog()
    if problem or not entries:
        return unknown('the loresheet catalogue is missing or unreadable on this deploy')
    found = _identify_loresheet(typed)
    if not found.entries:
        return unknown(f'"{typed}" is not a loresheet name the catalogue knows')
    printed = found.entries[0]['name']
    if number is None:
        return unknown('the request names no dot number', loresheet=printed)
    candidates = [(e, d) for e in found.entries for d in entry_dots(e) if d.get('dot') == number]
    if not candidates:
        return unknown(f'the catalogue has no dot {number} of {printed}', loresheet=printed)
    ids = {e['id'] for e in found.entries}
    try:
        sheet = _load_approved_sheet_data(character_name)
    except Exception:
        sheet = None
    held = _held_numbers(sheet, ids, entries, found, typed) - {number}

    results = []
    for entry, dot in candidates:
        if entry.get('status') == 'banned' or dot.get('status') == 'banned':
            return DotGives('banned', typed, number, loresheet=printed, dot_name=str(dot.get('name') or ''))
        read = _read_one(entry, dot, any_dot_given=bool(held))
        if read is None:
            return unknown('the catalogue lists an effect this page cannot show', loresheet=printed,
                           dot_name=str(dot.get('name') or ''))
        results.append((dot, read))
    # The catalogue lists some loresheets twice under one printed name (The Book of Nod).
    # If its copies disagree about this dot, which one is meant cannot be told.
    if any(r[1] != results[0][1] for r in results):
        return unknown(f'the catalogue lists {printed} more than once and the copies differ',
                       loresheet=printed)
    dot, (gives, choices, option_choices, notes) = results[0]
    name = str(dot.get('name') or '')
    state = 'gives' if gives or choices or option_choices else 'nothing'
    return DotGives(state, typed, number, loresheet=printed, dot_name=name, gives=gives,
                    choices=choices, option_choices=option_choices, notes=notes)


def spend_dot_gives(spend: Any) -> DotGives | None:
    """The lookup for a spend request, or None when it is not a Loresheet spend."""
    if getattr(spend, 'spend_category', None) != CATEGORY:
        return None
    return dot_gives(spend.character_name, spend.trait_name, spend.new_dots)
