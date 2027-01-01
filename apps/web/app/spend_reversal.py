"""What reversing an approved spend would break or take with it, for staff to agree to (#600).

The rules (project decision, 2026-12-31): only what an approved spend bought can be reversed,
and only the XP that spend charged comes back. Within a trait the newest purchase should go
first, and nothing should be left standing on what was reversed; staff may still go ahead
once they have seen everything affected and accepted it, and the log keeps what they saw.

``plan_reversal`` works all of it out from the sheet as it is and as it would be. It writes
nothing. ``DBService.reverse_spend`` calls it under the write lock and refuses to act
(ReversalNeedsDecision) until ``decision_problem`` is satisfied; the route then shows the
plan. ``ReversalPlan.fingerprint`` ties the answer to the list that was on the page.

What needs what is read from the app's own data: power levels and amalgams from the
Discipline catalogue, Ceremonies from cc_ceremonies, the tables below from the creator's
data (tests compare them). It is a list for a person to judge, not a legality check of the
whole sheet, so only what this reversal changes is listed.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
from collections import Counter
from typing import Any, NamedTuple

from sqlalchemy import func

from app.background_owners import (
    BACKGROUND_EXTRAS, FIELDS, KINDS, Owner, entries, is_a, known_loresheets, link_of, owner_note, owners,
    ATTACHED, LOST, made_by_a_named_request, loresheet_ids, same_spend_owner, set_owner, spend_entries, spend_note, spend_owner_text, sources, split_name,
)
from app.character_sheet import (
    INGRAINED_CATEGORY, INGRAINED_SOURCE, _DISCIPLINE_CATEGORIES, _RITUAL_KINDS, _SKILL_CATEGORIES,
    SheetReversalRefused, _effective_advantage_name, _identify_loresheet, _list,
    loresheet_purchase_matches,
    _normalize_skill_key, _reversible_advantages, plan_sheet_reversal, set_entry_level,
)
from app.cc_normalize import scrub_unencodable_text
from app.db import Coterie, DbCharacterBackground, DbSpendRequest, db
from app.name_match import name_key, name_matches

ACKNOWLEDGEMENT = (
    'I have reviewed the items above. I understand this reversal may leave the sheet breaking '
    'the rules, and I am responsible for correcting it or approving the exception.')

RESTART = 'restart'     # ReversalDecision.fingerprint: show the page afresh, never act
LOWER = 'lower'     # ReversalDecision.entry: take this purchase's dots off what is left

ADVANTAGE = 'Advantage (Merit/Background)'
# Categories that raise the same rating. Skill and New Skill share one, and so do the
# Discipline categories; every other category has its own.
_SAME_LINE = (tuple(sorted(_SKILL_CATEGORIES)), tuple(sorted(_DISCIPLINE_CATEGORIES)))

# Powers whose text in the creator's Discipline data says they need another power (any one
# of those listed). Copied from apps/character-app/src/data/Disciplines.ts; a test keeps
# the two in step.
POWER_PREREQUISITES: dict[str, tuple[str, ...]] = {
    'Spirit Walk': ('Subsume the Spirit',),
    'Weaving': ('Rapid Reflexes',),
    'Submerged Directive': ('Mesmerize',),
    "Lethe's Call": ('Cloud Memory', 'The Forgetful Mind'),
    'Cache': ('Ensconce',),
    'Mask of Isolation': ('Mask of a Thousand Faces',),
    'Wrecker': ('Prowess',),
    'Master of Forms': ('Shapechange',),
}


class ReversalPlan(NamedTuple):
    spend: Any
    sheet: Any                  # character_sheet.SheetReversal
    affects: list[str]          # what the reversal leaves without something it needs
    linked: list[str]           # what came with the purchase, as exact sheet changes
    linked_kind: str            # 'Loresheet', 'Background' or 'Merit', for the prompt
    access: list[str]           # purchases that may have used a teacher this takes away
    notes: list[str]            # to check by hand; nothing to agree to
    earlier: list[str]          # log entries of reversals of a trait not found as bought. Shown as
                                # they are: a name alone does not say which dots they took off
    renamed: list[tuple[str, str]]  # purchase not found: (key, label) of entries it may be now
    entry: str = ''             # the one of those staff picked, which `sheet` then undoes
    maybe: list[tuple[str, str]] = []   # (key, label) of additions to a Haven, Mask or Fame
                                # that may belong to this one or to another the sheet keeps
    kept: tuple[str, ...] = ()  # which of the three those are
    granted: list[tuple[str, str]] = []     # (key, label) of entries named like something this
                                # loresheet dot gives, which may also be there for another reason
    linked_takes: dict[str, int | None] = {}    # what `linked` takes off: {entry key: dots, or
                                # None for all of it}, by the keys of `_entries(sheet.after)`
    takes: dict[str, int | None] = {}       # the same for what staff may tick: maybe + granted
    destroyed: list[str] = []   # log entries of it being Destroyed, when it is not found

    @property
    def item(self) -> str:
        """The purchase as staff know it: "Compel (Dominate)", "Status (Tremere)", "Firearms"."""
        if self.spend.spend_category == ADVANTAGE or not self.spend.power_name:
            return _trait(self.spend)
        return f'{self.spend.power_name} ({self.spend.trait_name})'

    @property
    def kept_name(self) -> str:
        return ' or '.join(self.kept)

    @property
    def missing(self) -> bool:
        return self.sheet.after is None

    @property
    def needs_decision(self) -> bool:
        return bool(self.missing or self.affects or self.linked or self.access or self.maybe
                    or self.granted or self.entry)

    @property
    def fingerprint(self) -> str:
        """Changes when anything the log says staff were shown or asked does."""
        shown = [self.spend.verified_cost, self.sheet.change, self.missing, self.sheet.held,
                 self.affects, self.linked, self.access, self.entry,
                 self.notes, self.renamed, self.maybe, self.granted]
        return hashlib.sha256(json.dumps(shown).encode()).hexdigest()[:20]


class ReversalDecision(NamedTuple):
    """What staff answered on the confirm page, as posted."""
    fingerprint: str = ''
    acknowledged: bool = False
    linked: str = ''            # 'remove' or 'keep'
    also: tuple[str, ...] = ()  # keys from ReversalPlan.takes to take off as well
    missing: str = ''           # 'refund'
    entry: str = ''             # what staff say a purchase not found is now: a key from
                                # ReversalPlan.renamed, or LOWER


class ReversalNeedsDecision(Exception):
    """The reversal has consequences staff have not (validly) agreed to. Nothing was written."""

    def __init__(self, plan: ReversalPlan, problem: str = ''):
        super().__init__(problem or 'staff must confirm this reversal')
        self.plan, self.problem = plan, problem


def decision_problem(plan: ReversalPlan, decision: ReversalDecision) -> str | None:
    """Why `decision` does not settle `plan`: None when it does, '' when none was given."""
    if decision.fingerprint == RESTART:
        return ''
    if decision.fingerprint and decision.fingerprint != plan.fingerprint:
        return ('The sheet or the spends changed since this page was opened, so nothing was '
                'done. Please check the details below again.')
    if not plan.needs_decision:
        return None
    if not decision.fingerprint:
        return ''
    if plan.missing and decision.missing != 'refund':
        return 'Choose what to do. Nothing has changed yet.'
    if plan.affects and not decision.acknowledged:
        return 'Tick the box to say you have reviewed the items. Nothing has changed yet.'
    if plan.linked and decision.linked not in ('remove', 'keep'):
        return 'Choose what happens to the linked items. Nothing has changed yet.'
    if not set(decision.also) <= set(plan.takes):
        return 'Tick the items to remove again. Nothing has changed yet.'
    return None


def decided_sheet(plan: ReversalPlan, decision: ReversalDecision) -> dict | None:
    """The sheet to save, or None to leave it alone."""
    if plan.missing:
        return None
    takes = {key: plan.takes[key] for key in decision.also}
    if plan.linked and decision.linked == 'remove':
        takes.update(plan.linked_takes)
    data = _taken(plan.sheet.after, takes)
    for _place, _field, item, _owner in list(_orphans(plan.sheet.before, data)):
        set_owner(item, None)       # kept, though what it belonged to is gone
    return data


def decision_record(plan: ReversalPlan, decision: ReversalDecision) -> str:
    """What the log keeps: the sheet change, everything staff were shown, and their answer.
    One line per item, worded so the character's player can be shown it too."""
    def listed(heading: str, lines: list[str]) -> str:
        return '\n'.join([heading, *(f'- {line}' for line in lines)])

    if plan.entry == LOWER:
        parts = [f'This purchase was not found on the sheet as bought; staff chose to lower the '
                 f'sheet. Sheet: {plan.sheet.change}.']
    elif plan.entry:
        parts = [f'This purchase was not found under its own name; staff picked the entry it is '
                 f'now. Sheet: {plan.sheet.change}.']
    elif not plan.missing:
        parts = [f'Sheet: {plan.sheet.change}.']
    else:
        parts = ['This purchase was not found on the sheet, which was not changed. Staff were '
                 'told and chose to refund it.']
        if plan.renamed:
            parts.append(listed('Staff said it was none of these custom entries:',
                                [label for _key_, label in plan.renamed]))
    if plan.affects:
        parts.append(listed('Staff were warned that this reversal affects:', plan.affects))
        parts.append(f'Staff ticked: "{ACKNOWLEDGEMENT}"')
    if plan.linked:
        parts.append(listed(
            'Staff chose to remove these linked items too:' if decision.linked == 'remove' else
            'Staff chose to reverse only this purchase. These linked changes were offered and not '
            'made:', plan.linked))
    for offered, removed, left in (
            (plan.granted, 'This loresheet dot gives entries of these names. Staff chose to take off:',
             'This loresheet dot gives entries of these names. Staff left them as they are:'),
            (plan.maybe, f'The sheet does not say which {plan.kept_name} these additions belong to. '
                         f'Staff chose to remove:',
             f'The sheet does not say which {plan.kept_name} these additions belong to. '
             f'Staff left them on the sheet:')):
        for heading, ticked in ((removed, True), (left, False)):
            labels = [label for key, label in offered if (key in decision.also) is ticked]
            if labels:
                parts.append(listed(heading, labels))
    if plan.access:
        parts.append(listed('Staff were told this can take away access these may have used. What was '
                            'learned stays:', plan.access))
    if plan.notes:
        parts.append(listed('Staff were asked to check by hand:', plan.notes))
    return '\n'.join(parts)


def plan_reversal(spend, entry: str = '') -> ReversalPlan:
    """Everything reversing `spend` would do. Reads only; raises SheetReversalRefused when the
    site cannot tell what to undo.

    `entry` is what staff say a purchase not found is now: a key from ``renamed``, or LOWER
    for the dots the trait still has. The plan is then that of any other reversal."""
    sheet = plan_sheet_reversal(spend)
    renamed = []
    if sheet.after is None and sheet.before is not None and sheet.held is None:
        data = copy.deepcopy(sheet.before)
        entries = _custom_entries(data, spend)
        renamed = [(e.key, e.label) for e in entries]
        picked = next((e for e in entries if e.key == entry), None)
        if picked:
            sheet = sheet._replace(after=data, change=picked.take())
    elif entry == LOWER and sheet.lowered is not None:
        sheet = sheet._replace(after=sheet.lowered, lowered=None, moved=True)
        renamed = [(LOWER, sheet.change)]
    if entry and not (renamed and sheet.after is not None):
        raise SheetReversalRefused(
            'The sheet changed since you picked that entry. Nothing was changed. Reverse the '
            'spend again to see the sheet as it is now.')
    came = _CameWith()
    kind = 'Loresheet' if spend.spend_category == 'Loresheet' else 'Benefit'
    if sheet.after is not None:
        if spend.spend_category == ADVANTAGE:
            kind = _advantage_kind(sheet.before, spend)
        came = _came_with(sheet.before, sheet.after, spend)
    notes = [*came.notes]

    lines: dict[Any, str] = {}
    if sheet.twins:
        whose = next((owner_note(i, sheet.before) for _field, i in _reversible_advantages(
            sheet.before, spend.trait_name, (spend.power_name or '').strip())
            if i.get('level') == sheet.held), '') if spend.spend_category == ADVANTAGE else ''
        lines['twins'] = (f'The sheet has more than one {_trait(spend)}. The one at '
                          f'{sheet.held}{f" ({whose})" if whose else ""} would be changed.')
    if entry == LOWER:
        # `lowered` is only offered at or under where this purchase started, so it always
        # goes below that. Right after an out-of-order reversal; otherwise it can take a dot
        # the character was created with, which no XP was charged for.
        lines['moved'] = (
            f'{spend.character_name}\'s sheet shows {_trait(spend)} {sheet.held}, not '
            f'{spend.new_dots} as this purchase left it. Lowering it to {sheet.left} goes below '
            f'the {spend.current_dots} it was at before this purchase, which can take off a dot '
            f'from character creation. That is only right if an earlier purchase of it was '
            f'reversed first, so check the log.')
    elif sheet.moved:
        lines['moved'] = (
            f'{spend.character_name}\'s sheet spells this entry differently from the purchase. '
            f'Check it is the same one: {sheet.change}.' if sheet.held == spend.new_dots else
            f'{spend.character_name}\'s sheet shows {_trait(spend)} {sheet.held}, not '
            f'{spend.new_dots} as this purchase left it. Reversing takes off only the '
            f'{_dots(spend.new_dots - spend.current_dots)} bought here: {sheet.change}.')
    if sheet.after is not None:
        # Linked items are backgrounds, merits and flaws, which nothing listed here needs.
        lines.update(_newly_unmet(sheet.before, sheet.after))
    if spend.spend_category == 'Loresheet' and sheet.after is not None:
        typed = _identify_loresheet(spend.trait_name)
        for held in _list(sheet.after.get('loresheet_purchases')):
            dot = _int(held.get('dot')) if isinstance(held, dict) else None
            if dot and dot > spend.new_dots and loresheet_purchase_matches(held, spend.trait_name, dot, typed):
                lines['power', _key(spend.trait_name), dot] = (
                    f'{spend.trait_name} dot {dot} is on the sheet, a higher dot of the same loresheet.')
    for key, line in _spends_built_on(spend, sheet.after or sheet.before or {}).items():
        lines.setdefault(key, line)
    if sheet.after is not None:
        lines.update(_donated(spend, came.gave))
        notes += _tracker_notes(spend, came.gave)
    if spend.coterie_id and not spend.purchased_background_id:
        lines['coterie'] = (f'This was a coterie XP donation to {spend.coterie_name or "a coterie"}. '
                            f'Reversing it does not undo the donation.')
    if spend.purchased_background_id:
        lines['coterie'] = (f'This bought {spend.trait_name} from {spend.coterie_name or "a coterie"}. '
                            f'Reversing it does not hand the background back.')
    access: list[str] = []
    if sheet.after is not None:
        access = _access_lost(sheet.before, sheet.after, spend)
        # A Mawla can also go because staff tick it on the page.
        ticked = _taken(sheet.after, {**came.linked_takes, **came.takes})
        access += [f'If the Mawla is taken off too: {line}'
                   for line in _access_lost(sheet.before, ticked, spend) if line not in access]
    # Sheet text is client-authored: what could not be shown or saved is replaced first.
    clean = scrub_unencodable_text
    return ReversalPlan(
        spend, sheet._replace(change=clean(sheet.change)), clean(list(lines.values())),
        clean(came.linked), kind, clean(access), clean(notes),
        clean(_earlier_reversals(spend)) if sheet.after is None or entry == LOWER else [],
        [(key, clean(label)) for key, label in renamed], entry,
        [(key, clean(label)) for key, label in came.maybe], came.kept,
        [(key, clean(label)) for key, label in came.granted], came.linked_takes, came.takes,
        clean(_destroyed(spend)) if sheet.after is None else [])


# ── What needs what ──────────────────────────────────────────────────────────

def _key(value: Any) -> str:
    return ' '.join(value.split()).casefold() if isinstance(value, str) else ''


def _title(text: str) -> str:
    return ' '.join(w[:1].upper() + w[1:] for w in str(text).replace('_', ' ').split())


def _dots(n: int) -> str:
    return f'{n} dot{"" if n == 1 else "s"}'


def _int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _named(items: Any) -> list[dict]:
    return [i for i in _list(items) if isinstance(i, dict) and _key(i.get('name'))]


def _sheet_name(spend) -> str:
    """The name the sheet has the purchase under."""
    return _effective_advantage_name(spend.trait_name, spend.power_name) \
        if spend.spend_category == ADVANTAGE else spend.trait_name


def _trait(spend) -> str:
    """That name, and what the request said it belongs to: "Library (for Haven (Loft))"."""
    return _sheet_name(spend) + (spend_note(spend.trait_name, spend.power_name)
                                 if spend.spend_category == ADVANTAGE else '')


class _Need(NamedTuple):
    item: str       # "Possession (Auspex 5)"
    verb: str       # "needs" or "need"
    trait: str      # "Dominate"
    dots: int
    have: int


def _discipline_ratings(data: dict) -> Counter:
    """{discipline: dots}: its powers, less those from the Ingrained Discipline flaw."""
    held = {(_key(p.get('discipline')), _key(p['name'])) for p in _named(data.get('disciplines'))
            if p.get('source') != INGRAINED_SOURCE}
    return Counter(discipline for discipline, _name in held if discipline)


def _rating_needs(data: dict) -> dict[Any, _Need]:
    """Everything on the sheet that needs dots in a trait, and the dots it has."""
    from app.cc_ceremonies import CEREMONY_PREREQUISITES
    from app.cc_discipline_powers import _catalogue_levels, _catalogue_prerequisites, _substitutes

    ratings = _discipline_ratings(data)
    ceremonies = {_key(name) for name in CEREMONY_PREREQUISITES}
    levels, amalgams = _catalogue_levels(), _catalogue_prerequisites()
    known = known_loresheets(data)
    needs: dict[Any, _Need] = {}
    for power in _named(data.get('disciplines')):
        discipline, name = _key(power.get('discipline')), _key(power['name'])
        # The catalogue's level: approval stores the rating bought, which can be higher.
        level = levels.get((discipline, name), _int(power.get('level')))
        item = f'{power["name"].strip()} ({_title(discipline)}{f" {level}" if level else ""})'
        if level and power.get('source') != INGRAINED_SOURCE:
            needs['power', discipline, name] = _Need(
                item, 'needs', _title(discipline), level, ratings[discipline])
        amalgam = amalgams.get((discipline, name)) or []
        swaps = (_substitutes(known, discipline) or []) if amalgam else []
        for other, dots in amalgam:
            have = max([ratings[other]] + [ratings[use] for use, instead in swaps if other in instead])
            needs['amalgam', discipline, name, other] = _Need(item, 'needs', _title(other), dots, have)
    for field, default in (('rituals', 'blood sorcery'), ('ceremonies', 'oblivion')):
        for item in _named(data.get(field)):
            discipline, level = _key(item.get('discipline')) or default, _int(item.get('level'))
            if _key(item['name']) in ceremonies:
                discipline = 'oblivion'     # a Ceremony bought with XP is filed as a ritual
            if level:
                what = {'blood sorcery': 'ritual', 'oblivion': 'ceremony'}.get(discipline, 'formula')
                needs[field, discipline, _key(item['name'])] = _Need(
                    f'{item["name"].strip()} (level {level} {what})', 'needs',
                    _title(discipline), level, ratings[discipline])
    skills = data.get('skills') if isinstance(data.get('skills'), dict) else {}
    dots = {_normalize_skill_key(k): _int(v) or 0 for k, v in skills.items() if isinstance(k, str)}
    specialties = data.get('skill_specialties')
    for skill, names in (specialties.items() if isinstance(specialties, dict) else ()):
        names = [n.strip() for n in _list(names) if _key(n)]
        if names and isinstance(skill, str):
            key = _normalize_skill_key(skill)
            many = len(names) != 1
            needs['specialty', key] = _Need(
                f'{_title(key)} {"specialties" if many else "specialty"} {", ".join(names)}',
                'need' if many else 'needs', _title(key), len(names), dots.get(key, 0))
    return needs


def _known_powers(data: dict) -> set[str]:
    from app.cc_ceremonies import known_oblivion_powers
    return {_key(p['name']) for p in _named(data.get('disciplines'))} | \
        {_key(p) for p in known_oblivion_powers(data)}


def _power_needs(data: dict) -> dict[Any, tuple[str, tuple[str, ...]]]:
    """{key: (item, powers any one of which it needs)}."""
    from app.cc_ceremonies import CEREMONY_PREREQUISITES, held_ceremony_names
    by_name = {_key(n): needs for n, needs in POWER_PREREQUISITES.items()}
    out = {('needs power', _key(p['name'])): (p['name'].strip(), by_name[_key(p['name'])])
           for p in _named(data.get('disciplines')) if _key(p['name']) in by_name}
    ceremonies = {_key(n): needs for n, needs in CEREMONY_PREREQUISITES.items() if needs}
    for name in [*held_ceremony_names(data), *(r['name'] for r in _named(data.get('rituals')))]:
        if _key(name) in ceremonies:
            out['needs power', _key(name)] = (name.strip(), ceremonies[_key(name)])
    return out


def _newly_unmet(before: dict, after: dict) -> dict[Any, str]:
    """A line for everything still on `after` whose need it does not meet, where this
    reversal took away some of what it needs."""
    lines = {}
    had = _rating_needs(before)
    for key, need in _rating_needs(after).items():
        if need.have < need.dots and key in had and need.have < had[key].have:
            lines[key] = (f'{need.item} {need.verb} {need.trait} {need.dots}. '
                          f'They would have {need.trait} {need.have}.')
    knew, knows = _known_powers(before), _known_powers(after)
    for key, (item, powers) in _power_needs(after).items():
        wanted = {_key(p) for p in powers}
        if wanted & knew and not wanted & knows:
            lines[key] = f'{item} needs {" or ".join(powers)}. They would no longer have it.'
    return lines


# ── Other approved spends ────────────────────────────────────────────────────

def _approved(spend):
    return DbSpendRequest.query.filter(
        DbSpendRequest.id != spend.row_index,
        func.lower(DbSpendRequest.status) == 'approved',
    ).order_by(DbSpendRequest.id)


def _bought(row) -> str:
    what = _trait(row) if row.spend_category == ADVANTAGE or not row.power_name else \
        f'{row.power_name} ({row.trait_name})'
    return f'{what} {row.current_dots} to {row.new_dots}'


def _spends_built_on(spend, data: dict) -> dict[Any, str]:
    """Approved spends made on top of this one: later in the same line, filed as depending
    on it, or a specialty in a skill it opened that `data`, the sheet afterwards, has no dot in."""
    lines: dict[Any, str] = {}
    loresheet = _identify_loresheet(spend.trait_name) if spend.spend_category == 'Loresheet' else None
    line = next((group for group in _SAME_LINE if spend.spend_category in group),
                (spend.spend_category,))
    mine = _approved(spend).filter(name_matches(DbSpendRequest.character_name, spend.character_name))
    fold = _normalize_skill_key if spend.spend_category in _SKILL_CATEGORIES else _key
    for row in mine.filter(DbSpendRequest.spend_category.in_(line),
                           DbSpendRequest.current_dots >= spend.new_dots):
        # By the sheet's name: Status (Tremere) and Status (Anarch) are two lines.
        same = fold(_sheet_name(row)) == fold(_sheet_name(spend)) and (
            spend.spend_category != ADVANTAGE
            or same_spend_owner(spend.trait_name, row.power_name, spend.power_name))
        if not same and not (
                loresheet and loresheet_purchase_matches(
                    {'name': row.trait_name, 'dot': 0}, spend.trait_name, 0, loresheet)):
            continue
        # A power listed for its level, or a loresheet dot on the sheet, is not listed again.
        lines['power', _key(spend.trait_name), _key(row.power_name)
              if row.spend_category in _DISCIPLINE_CATEGORIES else
              row.new_dots if loresheet else row.id] = (
            f'{_bought(row)} was bought later with XP, on top of this purchase.')
    if spend.spend_category in _SKILL_CATEGORIES and spend.current_dots == 0:
        skill = _normalize_skill_key(spend.trait_name)
        skills = data.get('skills') if isinstance(data.get('skills'), dict) else {}
        still = any((_int(dots) or 0) > 0 for name, dots in skills.items()
                    if isinstance(name, str) and _normalize_skill_key(name) == skill)
        bought = [] if still else [row.power_name for row in mine.filter(
            DbSpendRequest.spend_category == 'Skill Specialty')
            if _normalize_skill_key(row.trait_name) == skill]
        if bought:
            lines['specialty', skill] = (
                f'{_title(skill)} specialty {", ".join(bought)} was bought with XP and needs this skill.')
    for row in _approved(spend).filter(DbSpendRequest.depends_on == spend.row_index):
        # depends_on is what a player's form sent. Another character's purchase is given by its
        # number only: the reversed character's player reads this list in the changelog.
        what = f'{_bought(row)} ({row.character_name})' if name_key(row.character_name) == name_key(spend.character_name) else (
            f"Another character's spend (number {row.id})")
        lines['filed', row.id] = f'{what} was filed as depending on this purchase.'
    return lines


# ── An entry renamed by hand ─────────────────────────────────────────────────

class _Entry(NamedTuple):
    key: str
    label: str
    take: Any       # take() undoes the spend on it, and returns the change in words


def _custom_entries(data: dict, spend) -> list[_Entry]:
    """Entries of the kind this spend bought whose names are not standard, one of which may be
    the purchase renamed by hand. Taking one changes `data`.

    Standard names (from the creator's catalogues) are left out, and so is anything another
    approved spend bought under that name. An advantage of the purchase's own name is offered
    too, with whose it is: it was found not to be the one the request named, but the sheet may
    have been imported again or staff may have moved it. Ritual names have no catalogue here, so none
    is known to be standard. Named items are offered only at the level this spend bought. Skills, attributes, Humanity and Blood Potency have fixed names: none.
    """
    category, power = spend.spend_category, _key(spend.power_name)
    others = [row for row in _approved(spend).filter(
        name_matches(DbSpendRequest.character_name, spend.character_name))]
    entries: list[_Entry] = []

    def offer(field, item, name, label, take):
        key = json.dumps([field, name, item.get('level') if isinstance(item, dict) else None])
        if key not in {e.key for e in entries}:
            entries.append(_Entry(key, label, take))

    if category == ADVANTAGE:
        from app.blueprints.cc_admin import _read_merit_catalog
        known = {_key(e.get('name')) for e in _read_merit_catalog()[0]} | {
            _key(_sheet_name(row)) for row in others if row.spend_category == ADVANTAGE}
        bought = spend.new_dots - spend.current_dots
        for field in ('backgrounds', 'merits'):
            for item in _named(data.get(field)):
                level = _int(item.get('level'))
                same = _key(item['name']) == _key(_sheet_name(spend))
                if (_key(item['name']) in known and not same) or not level or level <= spend.current_dots:
                    continue
                if same and any(spend_owner_text(row.power_name) and _key(_sheet_name(row)) == _key(item['name'])
                                and any(i is item for i in spend_entries(
                                    data, row.trait_name, row.power_name, _sheet_name(row)))
                                for row in others if row.spend_category == ADVANTAGE) and not (
                        # A raise that did not say which may have raised this one.
                        split_name(spend.trait_name)[0] and spend.current_dots and not spend_owner_text(spend.power_name)):
                    continue        # another purchase's
                name, left = item['name'].strip(), max(0, level - bought)

                def lower(field=field, item=item, name=name, level=level, left=left):
                    set_entry_level(data, field, item, left)
                    return f'{name} {level} to {left}' if left else f'{name} {level} removed'
                note = owner_note(item, data) if same else ''
                place = next(i for i, held in enumerate(data[field]) if held is item)
                offer(field, item, f'{item["name"]} {place} {note}' if same else item['name'],
                      f'{name} {level}' + (f' ({note})' if note else ''), lower)
        return entries

    if category == 'Skill Specialty':
        known = {_key(row.power_name) for row in others if row.spend_category == category
                 and _normalize_skill_key(row.trait_name) == _normalize_skill_key(spend.trait_name)}
        for skill, names in (data.get('skill_specialties') or {}).items():
            if _normalize_skill_key(skill) != _normalize_skill_key(spend.trait_name):
                continue
            for name in names:
                if not _key(name) or _key(name) in known:
                    continue

                def drop(names=names, name=name):
                    names.remove(name)
                    return f'{_title(skill)} specialty {name} removed'
                offer(skill, name, name, f'{name} ({_title(skill)} specialty)', drop)
        return entries

    if category in _DISCIPLINE_CATEGORIES or category == INGRAINED_CATEGORY:
        from app.cc_discipline_powers import _catalogue_levels
        field, discipline = 'disciplines', _key(spend.trait_name)
        known = {name for d, name in _catalogue_levels() if d == discipline} | {
            _key(row.power_name) for row in others}
        # An Ingrained power that lost its mark is found by its own name; it is not renamed.
        ingrained = category == INGRAINED_CATEGORY
        held = [i for i in _named(data.get(field)) if _key(i.get('discipline')) == discipline
                and (_key(i['name']) not in known or (ingrained and _key(i['name']) == power))
                and (ingrained or i.get('source') != INGRAINED_SOURCE)]
    elif category in _RITUAL_KINDS:
        field, known = 'rituals', {_key(row.trait_name) for row in others}
        formula = _RITUAL_KINDS[category] == 'formula'
        held = [i for i in _named(data.get(field)) if _key(i['name']) not in known
                and (_key(i.get('discipline')) == 'thin-blood alchemy') == formula]
    elif category == 'Loresheet':
        field = 'loresheet_purchases'
        held = [i for i in _list(data.get(field)) if isinstance(i, dict) and not _identify_loresheet(
            str(i.get('loresheet_id') or i.get('name') or '')).entries]
    else:
        return []
    for item in held:
        if item.get('dot' if field == 'loresheet_purchases' else 'level') != spend.new_dots:
            continue        # not what this spend put there
        name = str(item.get('name') or item.get('loresheet_id')).strip()
        if field == 'loresheet_purchases':
            label = f'{name} dot {item.get("dot")}'
        else:
            label = f'{name}{f" (level {item["level"]})" if _int(item.get("level")) else ""}'

        def remove(item=item, label=label):
            data[field] = [i for i in data[field] if i is not item]
            return f'{label} removed'
        offer(field, {'level': item.get('level', item.get('dot'))}, name, label, remove)
    return entries


# ── Access a teacher gave ────────────────────────────────────────────────────

def _teachers(data: dict) -> dict[str, set[str] | None]:
    """{who gives access: the Disciplines it opened}, None for a Mawla, who can teach any."""
    from app.cc_xp import _has_mawla, _loresheet_disciplines
    out: dict[str, set[str] | None] = {}
    # A Mawla bought with XP is stored under merits, where _has_mawla does not look.
    if _has_mawla(data) or any(_key(m['name']).split(' (')[0] == 'mawla'
                               for m in _named(data.get('merits')) + _named(data.get('backgrounds'))):
        out['Mawla'] = None
    for discipline, (loresheet, _in_clan) in _loresheet_disciplines(data).items():
        out[loresheet] = (out.get(loresheet) or set()) | {discipline}
    return out


def _access_lost(before: dict, after: dict, spend) -> list[str]:
    """Purchases that may have used a Mawla, or a loresheet that opens a Discipline, which
    this reversal takes away.

    Losing a teacher does not take back what was learned (project ruling, 2026-12-31), so
    this is a heads-up and never a missing prerequisite. The site does not record what a
    Mawla was used for, so each line carries the player's reason from the request.
    """
    from app.cc_merit_detail import _CLAN_DISCIPLINES
    had, has = _teachers(known_loresheets(before)), _teachers(known_loresheets(after))
    if spend.spend_category == ADVANTAGE and _key(spend.trait_name) == 'mawla' and not spend.current_dots:
        had['Mawla'] = None         # also when the entry had been renamed
    lost = {name: opened for name, opened in had.items() if name not in has}
    if not lost:
        return []
    in_clan = _CLAN_DISCIPLINES.get(_key(after.get('clan')))
    spends = [row for row in _approved(spend).filter(
        name_matches(DbSpendRequest.character_name, spend.character_name))
        if row.spend_category != ADVANTAGE]
    lines = []
    for name, opened in lost.items():
        outside = [d for d in _discipline_ratings(after)
                   if (d in opened if opened is not None else in_clan is not None and d not in in_clan)]
        lines += [f'{_title(d)}: opened by {name}.' if opened is not None else
                  f'{_title(d)}: outside their clan, so a Mawla may have taught it.' for d in outside]
        for row in spends:
            if _key(row.trait_name) in outside or _key(name) in _key(row.justification):
                reason = ' '.join((row.justification or '').split())[:300]
                lines.append(f'{_bought(row)}, bought with XP. '
                             + (f'Reason given: "{reason}"' if reason else 'No reason was given.'))
    return lines


# ── Linked items ─────────────────────────────────────────────────────────────

def _advantage_kind(data: dict, spend) -> str:
    wanted = _key(_sheet_name(spend))
    backgrounds = {_key(b['name']) for b in _named(data.get('backgrounds'))}
    return 'Background' if wanted in backgrounds or _sheet_name(spend) in BACKGROUND_EXTRAS else 'Merit'


def _lost_grants(before: dict, after: dict) -> tuple[list[dict], list[str], bool]:
    """``(grants, open choices, catalogue missing)``: what `before`'s loresheet dots give that
    `after`'s do not."""
    from app.cc_background_stories import _read_catalog
    from app.cc_loresheet_effects import loresheet_effects
    entries, problem = _read_catalog()
    if problem or not entries:
        return [], [], True
    (had, had_open), (have, have_open) = (
        loresheet_effects(known_loresheets(d), entries) for d in (before, after))

    def ident(grant):
        return grant['loresheet_id'], grant['kind'], _key(grant['name']), grant['level']
    kept = Counter(map(ident, have))
    lost = []
    for grant in had:
        if kept[ident(grant)] > 0:
            kept[ident(grant)] -= 1
        else:
            lost.append(grant)
    return lost, [c for c in had_open if c not in have_open], False


def _count(data: dict, parent: str) -> int:
    return sum(is_a(item['name'], parent) for field in ('backgrounds', 'merits')
               for item in _named(data.get(field)))


def _entries(data: dict):
    """``(field, item, key)`` for each background, merit and flaw, and each background someone
    provides. The key names an entry by its place among equal ones."""
    seen: Counter = Counter()
    for field in (*FIELDS, ATTACHED):
        for item in _named(data.get(field)):
            same = (field, _key(item['name']), _int(item.get('level')))
            seen[same] += 1
            yield field, item, json.dumps([*same, seen[same]])


def _taken(data: dict, takes: dict[str, int | None]) -> dict:
    """A copy of `data` with these dots off the entries named by key (None: the whole entry)."""
    data = copy.deepcopy(data)
    for field, item, key in list(_entries(data)):
        if key in takes:
            set_entry_level(data, field, item, _left(item, takes[key]))
    return data


def _left(item: dict, dots: int | None) -> int:
    level = _int(item.get('level'))
    return 0 if dots is None or level is None else max(0, level - dots)


def _orphans(before: dict, data: dict):
    """``(place, field, item, owner)`` for each entry of `data` that belonged to something
    `before` held and `data` does not."""
    def gone(owner: Owner, now: list[Owner]) -> bool:
        if owner.id and (not owner.items or any(i.get('uid') for i in owner.items)):
            return owner.id not in {o.id for o in now}
        # Nothing has been linked to it by id, so its name was enough to tell it. An entry read
        # as a loresheet's own (background_owners._grants) has its id only while the dot is held.
        def plain(o: Owner) -> str:
            return re.sub(r' #\d+$', '', o.name)
        return plain(owner) not in {plain(o) for o in now}

    held = owners(before)
    # Matched by place among equal entries: `data` is a copy of `before` with some taken off.
    def places(sheet: dict):
        seen: Counter = Counter()
        for field, item in entries(sheet):
            same = json.dumps([field, {k: v for k, v in item.items() if k != 'level'}], sort_keys=True)
            seen[same] += 1
            yield (same, seen[same]), field, item

    def owner_then(item: dict) -> Owner | None:
        link = link_of(item, before, held)
        # Filed under another background than its name suggests: nothing says it was this one's.
        return None if link.state == 'only' and _key(item.get('background')) in (
            {_key(p) for p in BACKGROUND_EXTRAS} - {_key(link.owner.kind)}) else link.owner

    owner_of = {place: owner_then(item) for place, _field, item in places(before)}
    now = [*owners(data), *sources(data)]
    for place, field, item in places(data):
        owner = owner_of.get(place)
        if owner and gone(owner, now):
            yield place, field, item, owner


class _CameWith(NamedTuple):
    """What came, or may have come, with a purchase: see ReversalPlan for the fields."""
    linked: list[str] = []
    notes: list[str] = []
    maybe: list[tuple[str, str]] = []
    kept: tuple[str, ...] = ()
    granted: list[tuple[str, str]] = []
    linked_takes: dict[str, int | None] = {}
    takes: dict[str, int | None] = {}
    gave: frozenset[str] = frozenset()  # keys of the backgrounds and merits a loresheet dot gives


def _came_with(before: dict, after: dict, spend) -> _CameWith:
    """What to offer staff to take off `after` along with the purchase.

    - What is recorded as belonging to something that is gone goes with it, and a Haven, Mask
      or Fame that is gone altogether takes its own merits and flaws (``linked``, one choice
      for all). Where the sheet still has one and does not say whose they are, they are
      ``maybe``, for staff to tick.
    - What a loresheet dot gives is never written to the sheet by the site. An entry of that
      name was put there by hand, for this dot or for another reason (character creation, XP),
      so it is only ever ``granted``, for staff to tick, by the dots given; what belongs to it
      is then ``maybe``.
    - What the dot gives that the sheet does not list becomes a note.
    """
    from app.cc_flaw_links import LINK_PARENTS, _held_backgrounds
    linked, notes, maybe, granted = [], [], [], []
    linked_takes: dict[str, int | None] = {}
    takes: dict[str, int | None] = {}
    kept: tuple[str, ...] = ()
    listed, held = list(_entries(after)), owners(after)
    bought = {_key(_sheet_name(row)) for row in _approved(spend).filter(
        name_matches(DbSpendRequest.character_name, spend.character_name),
        DbSpendRequest.spend_category == ADVANTAGE)}

    def shown(item: dict) -> str:
        level = _int(item.get('level'))
        return f'{item["name"].strip()}{f" {level}" if level else ""}'

    def told(item: dict) -> str:
        """With its nickname, or what the sheet records it as belonging to."""
        link, itself = link_of(item, after, held), next((o for o in held if o.holds(item)), None)
        return shown(item) + (
            f' ({itself.nickname})' if itself and itself.nickname and not split_name(item['name'])[2] else
            f' (on {link.owner.name})' if link.state == 'linked' else '')

    def paid(field: str, item: dict) -> list[str]:
        return ['bought with its own XP, which is not refunded here'] \
            if field not in ('flaws', ATTACHED) and _key(item['name']) in bought else []

    def take_linked(field: str, item: dict, key: str, whose: str) -> None:
        linked_takes[key] = None
        linked.append(f'{shown(item)} removed ({"; ".join([f"belongs to {whose}", *paid(field, item)])})')

    # What the dot gives, by name: {(kind, name): [name as given, dots]}.
    gave: dict[tuple[str, str], list] = {}
    if spend.spend_category == 'Loresheet':
        grants, choices, no_catalogue = _lost_grants(before, after)
        if no_catalogue:
            notes.append('The loresheet catalogue is missing on this site, so what this dot gave '
                         'cannot be listed. Check the sheet by hand.')
        for ident, grant in loresheet_ids(grants):
            if grant['kind'] == 'background' and ident in _list(before.get(LOST)):
                continue        # Destroyed already
            if grant['kind'] in ('background', 'merit', 'flaw', 'specialty'):
                kind = 'merit' if grant['kind'] == 'background' else grant['kind']
                gave.setdefault((kind, _key(grant['name'])), [_title(grant['name']), 0])[1] += grant['level'] or 0
        notes += [f'This dot came with a choice the site has no record of ({c}). Check by hand '
                  f'whether anything on the sheet came from it.' for c in choices]

    def gives(field: str, item: dict, kind: str, wanted: str) -> bool:
        # One that came from a request for a new, nicknamed one is the player's own.
        return field in {'flaw': ('flaws',), 'merit': ('backgrounds', 'merits')}.get(kind, ()) \
            and is_a(item['name'], wanted) and not made_by_a_named_request(item)

    key_of = {id(item): key for _field, item, key in listed}
    for _place, field, item, owner in _orphans(before, after):
        if field == 'picks':
            notes.append(f'{item["name"].strip()} was picked with the predator type and belonged '
                         f'to {owner.name}. It is left on the sheet: check it by hand.')
        else:
            take_linked(field, item, key_of[id(item)], owner.name)

    given = [item for field, item, _k in listed if any(gives(field, item, *g) for g in gave)]

    def may_go(link) -> bool:
        """Whether an addition not taken yet may belong to what goes: nothing says it is
        another's, or it belongs to one the dot may have given."""
        return link.state != 'loose' and (
            link.state != 'linked' or any(link.owner.holds(item) for item in given))

    has = {_key(n) for n in _held_backgrounds(known_loresheets(after)).values()}
    for parent in LINK_PARENTS:
        lost = (_count(before, parent) > _count(after, parent)
                or ('merit', _key(parent)) in gave
                # The entry this spend bought had been renamed and is gone.
                or (spend.spend_category == ADVANTAGE and is_a(spend.trait_name, parent)
                    and sum(len(_list(after.get(f))) for f in ('backgrounds', 'merits'))
                    < sum(len(_list(before.get(f))) for f in ('backgrounds', 'merits'))))
        if not lost:
            continue
        extras = {_key(n) for n in BACKGROUND_EXTRAS[parent]}
        # The background a flaw is filed under says more than its name does.
        additions = [(field, item, key) for field, item, key in listed
                     if field != ATTACHED and key not in linked_takes
                     and not is_a(item['name'], parent) and (
                         _key(item.get('background')) == _key(parent)
                         if _key(item.get('background')) in map(_key, LINK_PARENTS)
                         else _key(item['name']).split(' (')[0] in extras)
                     and may_go(link_of(item, after, held))]
        if _count(after, parent) or _key(parent) in has:
            # What the dot itself gives is offered below, by the dots given.
            additions = [a for a in additions if not any(gives(a[0], a[1], *g) for g in gave)]
            kept += (parent,) if additions else ()
            for field, item, key in additions:
                takes[key] = None
                maybe.append((key, told(item) + ''.join(f' ({w})' for w in paid(field, item))))
        else:
            for field, item, key in additions:
                take_linked(field, item, key, parent)

    for (kind, wanted), (name, dots) in gave.items():
        gift = f'{name}{f" {dots}" if dots else ""}'
        found = [(field, item, key) for field, item, key in listed if gives(field, item, kind, wanted)]
        if kind == 'specialty':
            notes.append(f'{spend.trait_name} also gave the specialty {gift}. Specialties are not '
                         f'changed here: check it by hand.')
        elif not found:
            notes.append(f'{spend.trait_name} also gave {gift}. The site did not find it on the '
                         f'sheet, so there is nothing to take off: check it by hand.')
        for field, item, key in found:
            if key in linked_takes:
                continue        # already offered whole, with its Haven, Mask or Fame
            takes[key] = dots or None
            left = _left(item, takes[key])
            why = '; '.join([f'the dot gives {gift}', *paid(field, item)])
            granted.append((key, f'{told(item)} {f"to {left}" if left else "removed"} ({why})'))
    return _CameWith(linked, notes, maybe, kept, granted, linked_takes, takes,
                     frozenset(name for kind, name in gave if kind == 'merit'))


# ── The Backgrounds tracker, and the log ─────────────────────────────────────

def _tracked(spend, gave: frozenset[str]):
    """Tracker rows named like the background bought, or like one a loresheet dot gave (staff
    add those by hand, #648)."""
    wanted = {_key(spend.trait_name), _key(_sheet_name(spend))} if spend.spend_category == ADVANTAGE else gave
    if not wanted:
        return []
    return [row for row in DbCharacterBackground.query.filter(
        name_matches(DbCharacterBackground.character_name, spend.character_name))
        if _key(row.background_name) in wanted or any(is_a(row.background_name, name) for name in gave)]


def _donated(spend, gave: frozenset[str]) -> dict[Any, str]:
    lines = {}
    for row in _tracked(spend, gave):
        if row.donated_coterie_id:
            coterie = db.session.get(Coterie, row.donated_coterie_id)
            lines['donated', row.id] = (
                f'{row.background_name} is donated to {coterie.name if coterie else "a coterie"}, '
                f'which would keep counting it.')
    return lines


def _tracker_notes(spend, gave: frozenset[str]) -> list[str]:
    return [f'The Backgrounds tracker lists {row.background_name} at {_dots(row.dots_total)}. '
            f'It is kept separately and is not changed here: correct it by hand if needed.'
            for row in _tracked(spend, gave)]


def _earlier_reversals(spend) -> list[str]:
    """Log entries of earlier reversals of this trait: a dot taken off out of order explains
    a purchase that is no longer found."""
    from app.db import DbAuditLog
    # The whole trait name, as spends._reverse_in_one_commit words it: "Haven" is not "Haven (Loft)".
    line = re.compile(rf'Reversed spend: {re.escape(spend.trait_name)}(?: \[[^\]]*\])? \(\d+→')
    rows = DbAuditLog.query.filter(
        DbAuditLog.action_type == 'reverse_spend',
        name_matches(DbAuditLog.target_character, spend.character_name),
    ).order_by(DbAuditLog.id.desc()).limit(50)
    return [f'{r.timestamp}, {r.staff_user}: {r.details[:300]}'
            for r in rows if line.match(r.details or '')][:5]


def _destroyed(spend) -> list[str]:
    """Log entries of this trait being Destroyed, which may have returned its XP already."""
    from app.changelog import DESTROYED_ACTION
    from app.db import DbAuditLog
    kind = split_name(spend.trait_name)[0]
    names = '|'.join(re.escape(n.strip()) for n in {*KINDS.get(kind, ()), kind or spend.trait_name, spend.trait_name})
    line = re.compile(rf'(?<!\w)(?:{names})(?!\w)', re.IGNORECASE)
    rows = DbAuditLog.query.filter(
        DbAuditLog.action_type == DESTROYED_ACTION,
        name_matches(DbAuditLog.target_character, spend.character_name),
    ).order_by(DbAuditLog.id.desc()).limit(50)
    return [f'{r.timestamp}, {r.staff_user}: {r.details[:500]}' for r in rows if line.search(r.details or '')][:5]
