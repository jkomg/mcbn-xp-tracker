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

An OPTIONAL split (Nictuku dot 4: up to four dots of haven security) is listed with its
options and their limits: loresheet_effects() treats one nobody filled in as complete and
returns nothing for it, so it is read from the catalogue here, never from that function.

Anything the catalogue cannot answer (missing or unreadable, a name it does not know, a
dot it lacks, an effect this module cannot show) is reported as "could not be looked
up", never as "gives nothing". Only a dot whose effects are all play notes, or that has
none, is reported as giving nothing mechanical.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from .cc_loresheet_effects import entry_dots, held_dots, loresheet_effects

logger = logging.getLogger(__name__)

CATEGORY = 'Loresheet'

# The same words everywhere the result is shown, so no page can say less than another.
ADD_BY_HAND = ('The site does not add this: approving only charges the XP and records the dot. '
               'Add it to the character by hand.')
NOTHING_TO_ADD = ('Nothing to add: the dot has no background, merit, flaw or specialty '
                  '(play notes only), so approving it is all there is to do.')
LOOKUP_FAILED = ('The site could not look up what this dot gives, so do NOT assume it gives '
                 'nothing: check the loresheet and add anything it grants by hand.')

# Effect kinds the grants code reads (cc_loresheet_effects.loresheet_effects) and the three
# the creator keeps for staff and powers (cc_loresheet_powers). Any other kind is one this
# page cannot show, and the lookup says so rather than leaving it out.
_GRANT_KINDS = frozenset({'background', 'merit', 'flaw', 'bonus', 'discipline', 'specialty', 'split', 'pick'})
_STAFF_KINDS = frozenset({'staffPowerCheck', 'requiresPower', 'amalgamSubstitute'})

_KIND_LABEL = {'background': 'Background', 'merit': 'Merit', 'flaw': 'Flaw'}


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
            parts.append('Choices nobody has made yet: '
                         + '; '.join([*self.choices, *(c.flat() for c in self.option_choices)]) + '.')
        parts.append(self.instruction)
        return ' '.join(parts)


def _title(text: str) -> str:
    return ' '.join(w[:1].upper() + w[1:] for w in text.split(' '))


def _dots(level: int) -> str:
    return f'{level} dot{"" if level == 1 else "s"}'


def effect_line(effect: dict) -> str | None:
    """One line for an effect or grant that adds something to the sheet, else None.

    Takes a catalogue effect or a grant from loresheet_effects(): both carry
    ``kind``, ``name``, ``level`` and ``note``; a specialty has a ``skill``.
    """
    kind, name = effect.get('kind'), effect.get('name')
    note = f' ({effect["note"]})' if isinstance(effect.get('note'), str) and effect['note'] else ''
    level = effect.get('level') if isinstance(effect.get('level'), int) else 0
    if kind in _KIND_LABEL and isinstance(name, str) and level > 0:
        return f'{_KIND_LABEL[kind]}: {name}, {_dots(level)}{note}'
    if kind == 'specialty':
        skill = effect.get('skill') if isinstance(effect.get('skill'), str) else ''
        return f'Specialty: {name} in {_title(skill)}' if isinstance(name, str) and name else None
    if kind == 'discipline' and isinstance(name, str) and name:
        price = effect.get('price') if isinstance(effect.get('price'), str) else 'in-clan'
        return f'Discipline: {_title(name)} is bought at the {price} price{note}'
    return None


def _effects_of(effects: Any, depth: int) -> tuple[tuple[str, ...], tuple[str, ...], tuple[Choice, ...]]:
    """``(gives, notes, choices)`` for the effects inside one option of a pick.

    A nested pick, a split and a specialty the player has not named are choices, shown
    with their own options; anything else that adds to the sheet is a line. An effect this
    page does not know raises _CannotShow rather than being left out.
    """
    if depth > _MAX_DEPTH or not isinstance(effects, list):
        raise _CannotShow
    gives: list[str] = []
    notes: list[str] = []
    choices: list[Choice] = []
    for effect in effects:
        if not isinstance(effect, dict):
            raise _CannotShow
        kind = effect.get('kind')
        if kind == 'pick':
            choices.append(_pick_choice(effect, depth + 1))
        elif kind == 'split':
            line = _split_choice(effect)
            if line is None:
                raise _CannotShow
            choices.append(Choice(line))
        elif kind == 'specialty' and not (isinstance(effect.get('name'), str) and effect['name']):
            skill = effect.get('skill') if isinstance(effect.get('skill'), str) else ''
            choices.append(Choice(f'name your {_title(skill)} specialty'))
        elif kind == 'bonus':
            if not isinstance(effect.get('text'), str):
                raise _CannotShow
            notes.append(effect['text'])
        elif kind == 'discipline':
            names = effect.get('disciplines')
            if not _readable(effect):
                raise _CannotShow
            for name in names:
                line = effect_line({**effect, 'name': name})
                if line:
                    gives.append(line)
        elif kind in ('background', 'merit', 'flaw', 'specialty'):
            line = effect_line(effect)
            if not line:
                raise _CannotShow
            gives.append(line)
        else:
            raise _CannotShow
    return tuple(gives), tuple(notes), tuple(choices)


def _pick_choice(effect: dict, depth: int = 0) -> Choice:
    """An open ``pick`` with every option's label, what it gives and the choices inside it."""
    options = effect.get('options')
    if not isinstance(options, list):
        raise _CannotShow
    prompt = effect.get('prompt') if isinstance(effect.get('prompt'), str) else 'the options'
    out = []
    for option in options:
        if not isinstance(option, dict) or not isinstance(option.get('label'), str):
            raise _CannotShow
        gives, notes, choices = _effects_of(option.get('effects') or [], depth)
        out.append(Option(option['label'], gives, notes, choices))
    return Choice(f'Options for "{prompt}"', tuple(out))


def _int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _limit(effect: dict, option: str) -> str:
    """``up to 3 dots`` / ``exactly 1 dot`` / ``2 to 3 dots`` for one option of a split, from the
    catalogue's ``min`` and ``max`` for it (a split with neither says nothing about it)."""
    mins = effect.get('min') if isinstance(effect.get('min'), dict) else {}
    maxes = effect.get('max') if isinstance(effect.get('max'), dict) else {}
    low, high = _int(mins.get(option)), _int(maxes.get(option))
    if high is None or high < 1:
        return ''
    if low is not None and low == high:
        return f' (exactly {_dots(high)})'
    if low is not None and low > 1:
        return f' ({low} to {_dots(high)})'
    return f' (up to {_dots(high)})'


def _split_choice(effect: dict) -> str | None:
    """A split nobody has placed, in the words loresheet_effects uses for a required one
    (``place 3 dots among Allies, Contacts``) and, for an OPTIONAL one (the player may place up
    to ``total`` dots, or none), ``optionally place up to 4 dots among Postern (up to 3 dots), ...``
    with each option's own limits and the note, so staff see what could be added. Neither is
    ever added by the site. None when the catalogue's split cannot be read."""
    options = [o for o in effect.get('options') or [] if isinstance(o, str)]
    total = _int(effect.get('total')) or 0
    if not options or total < 1:
        return None
    if effect.get('optional') is not True:
        return f'place {_dots(total)} among {", ".join(options)}'
    note = f' ({effect["note"]})' if isinstance(effect.get('note'), str) and effect['note'] else ''
    listed = ', '.join(f'{o}{_limit(effect, o)}' for o in options)
    return f'optionally place up to {_dots(total)} among {listed}{note}'


def _without(entry: dict, *, any_dot: bool, dot_effects: bool) -> dict:
    """The entry with only the effects asked for, so one loresheet_effects() call can be
    told apart: the dot's own effects, or the once-per-sheet any-dot ones."""
    out = dict(entry)
    if not any_dot:
        out['anyDotEffects'] = []
    if not dot_effects:
        out['dots'] = [{**d, 'effects': []} for d in entry_dots(entry)]
    return out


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


def _readable(effect: dict) -> bool:
    """Whether loresheet_effects() will see this top-level effect as the catalogue wrote it.

    That function skips an effect whose shape it does not accept (a Background with no level, a
    Discipline with no price, a bonus with no text). Left alone, the display would then list
    nothing for it, so such an effect is reported as one this page cannot show instead.
    """
    kind = effect.get('kind')
    if kind in ('background', 'merit', 'flaw'):
        return isinstance(effect.get('name'), str) and (_int(effect.get('level')) or 0) > 0
    if kind == 'bonus':
        return isinstance(effect.get('text'), str)
    if kind == 'discipline':
        names = effect.get('disciplines')
        return (effect.get('price') in ('in-clan', 'out-of-clan') and isinstance(names, list)
                and all(isinstance(n, str) for n in names))
    if kind == 'pick':
        return isinstance(effect.get('options'), list)
    if kind == 'staffPowerCheck':
        return isinstance(effect.get('text'), str)
    return True


def _any_dot_readable(entry: dict) -> bool:
    """The once-per-sheet effects (``anyDotEffects``): loresheet_effects() reads only a bonus,
    Background, Merit or Flaw there and drops anything else without a word, so any other kind
    (a split, a pick, a specialty, a Discipline) is one this page cannot show."""
    effects = entry.get('anyDotEffects')
    if effects in (None, []):
        return True
    return isinstance(effects, list) and all(
        isinstance(e, dict) and e.get('kind') in ('bonus', 'background', 'merit', 'flaw') and _readable(e)
        for e in effects)


def _read_one(entry: dict, dot: dict, number: int, any_dot_given: bool) -> tuple | None:
    """``(gives, choices, option_choices, notes)`` for one catalogue dot, or None when an
    effect on it is one this module cannot show."""
    effects = dot.get('effects')
    if not isinstance(effects, list):
        return None
    kinds = [e.get('kind') for e in effects if isinstance(e, dict)]
    if any(k not in _GRANT_KINDS | _STAFF_KINDS for k in kinds) or any(not isinstance(e, dict) for e in effects):
        return None
    if not all(_readable(e) for e in effects) or not _any_dot_readable(entry):
        return None
    data = {'loresheet_purchases': [{'loresheet_id': entry['id'], 'dot': number}]}
    own, open_choices = loresheet_effects(data, [_without(entry, any_dot=False, dot_effects=True)])
    # The once-per-sheet effects come with the first dot held, so a sheet that already
    # holds another dot of this loresheet got them then.
    extra = [] if any_dot_given else loresheet_effects(data, [_without(entry, any_dot=True, dot_effects=False)])[0]
    gives: list[str] = []
    notes: list[str] = []
    for grant in [*own, *extra]:
        if grant.get('kind') == 'bonus':
            if isinstance(grant.get('name'), str):
                notes.append(grant['name'])
            continue
        line = effect_line(grant)
        if line and line not in gives:
            gives.append(line)
    choices = list(open_choices)
    option_choices: list[Choice] = []
    for effect in effects:
        if effect.get('kind') == 'split' and effect.get('optional') is True:
            # loresheet_effects() counts an optional split nobody filled in as complete, so it
            # returns neither a grant nor an open choice for it: read it from the catalogue here,
            # or its options (Nictuku dot 4: haven security) would vanish from the instructions.
            line = _split_choice(effect)
            if line is None:
                return None
            choices.append(line)
        elif effect.get('kind') == 'pick':
            try:
                option_choices.append(_pick_choice(effect))
            except _CannotShow:
                return None
        elif effect.get('kind') == 'staffPowerCheck' and isinstance(effect.get('text'), str):
            notes.append(f'Staff check: {effect["text"]}')
        elif effect.get('kind') == 'requiresPower':
            notes.append(f'Requires: {effect.get("power")} among the first {effect.get("atRating")} '
                         f'{_title(str(effect.get("discipline")))} powers')
        elif effect.get('kind') == 'amalgamSubstitute':
            notes.append(f'{_title(str(effect.get("discipline")))} stands in for '
                         f'{" or ".join(_title(str(i)) for i in effect.get("instead") or [])} in an amalgam')
    return tuple(gives), tuple(choices), tuple(option_choices), tuple(dict.fromkeys(notes))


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
        read = _read_one(entry, dot, number, any_dot_given=bool(held))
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
