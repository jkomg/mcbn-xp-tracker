"""Nicknamed main advantages, and what belongs to each of them.

A main advantage (Haven, Mask, Fame, Mawla, Retainer, Allies, Resources, Contacts...: KINDS)
has a nickname the player gives it; an Influence is named by its sphere (SPHERED). An Ally is one of these: its Effectiveness and its Reliability are two
entries of one Ally, tied to it and not to each other, and either may be missing (0 dots).

Two kinds of thing belong to one:

- its additions: a Haven's, Mask's or Fame's own merits and flaws (BACKGROUND_EXTRAS), and a
  Mawla's Secret Master. With one possible owner the link needs no record; with more it has to
  be recorded. ``disassociated`` says an addition was cut loose from its owner and is kept.
- contingent advantages: what an Ally, Retainer or Mawla provides, or what the character has
  only through another advantage or a loresheet (a Side Hustler's Contacts: ``sources``). They
  are not the character's own and cost no XP, so they are a list apart: ``attached_backgrounds``.

On the sheet: an entry's ``nickname``; its ``belongs_to``, the owner's ``uid`` (a short id put
on the owner's entries when something is first linked to it, so a new nickname keeps the
link), a grant's id, or DISASSOCIATED; and ``coterie``, 'donated' or 'purchased'. The creator
holds each background once by name and rebuilds entries as the player goes back, so it keeps
its answers apart, by name: ``background_nicknames``, ``background_owners`` and
``coterie_assets``. What an entry itself says wins (settle writes the creator's answers there).

Sheets are client-authored: a link counts only while it names one possible owner the sheet
still holds. This module reads and changes sheet dicts only; it saves nothing.
"""
from __future__ import annotations

import copy
import hashlib
import re
import uuid
from typing import Any, Iterator, NamedTuple

from .cc_background_stories import SPHERES, loresheet_grants, predator_type_grants
from .cc_merit_detail import clean_text_detail, with_detail
from .cc_normalize import scrub_unencodable_text
from .shared_contract import load_json
from .xp_rules import calculate_xp_cost

_RULES = load_json('packages/rules/background_nicknames.json')
NICKNAME_MAX: int = _RULES['max_length']
DISASSOCIATED: str = _RULES['disassociated']
PEOPLE: tuple[str, ...] = tuple(_RULES['people'])
KINDS: dict[str, tuple[str, ...]] = {k['kind']: tuple(k['names']) for k in _RULES['kinds']}
# Named by an influence sphere. The creator keeps that with its write-up (background_stories),
# until 'background_nicknames' says otherwise.
SPHERED = frozenset(k['kind'] for k in _RULES['kinds'] if k.get('spheres'))
ALLIES = 'Allies'
SOURCE = 'source'       # Owner.kind of any other advantage or loresheet that gives contingent ones
_PLURAL = ('Contacts', 'Resources')      # for how messages read
# Longest first, so "Allies: Reliability" is not an Ally called Reliability.
_NAMES = sorted(((name, kind) for kind, names in KINDS.items() for name in names), key=lambda n: -len(n[0]))

# What the creator lists under each of these backgrounds, less the background itself and
# the flaws that stand for having none (MeritsAndFlaws*.ts; a test keeps them in step).
BACKGROUND_EXTRAS: dict[str, tuple[str, ...]] = {
    'Haven': (
        'Hidden Armory', 'Cell', 'Watchmen', 'Luxury', 'Business Establishment', 'Furcus',
        'Laboratory', 'Library', 'Location', 'Machine Shop', 'Postern', 'Security System',
        'Surgery', 'Warding', 'Mobile', 'Armored', 'Smugglers Stash', 'Spare Plates',
        'Holy Ground', 'Shrine', 'Haunted', 'Creepy', 'Compromised', 'Shared', 'On the Rails',
        'Temperamental'),
    'Mask': ('Zeroed', 'Cobbler', 'Known Corpse', 'Known Blankbody'),
    'Fame': ('Influencer', 'Enduring Fame', 'Streamer', 'Banned From...'),
}
# The flaw whose text says "requires Mawla 1+".
_PARTS = {'Secret Master': 'Mawla'}

FIELDS = ('backgrounds', 'merits', 'flaws')
ATTACHED = 'attached_backgrounds'
# Ids of what a predator type or loresheet gave that was lost in play (_lose). The grant itself
# is worked out afresh each time, so its loss has to be recorded.
LOST = 'lost_grants'
COTERIE = ('donated', 'purchased')
XP_PER_DOT = calculate_xp_cost('Advantage (Merit/Background)', 0, 1)      # what a Destroyed advantage's dots cost
WHY_MAX = 300

# How an advantage spend says whose item it buys, or which main advantage it raises or
# creates, in power_name (which no other advantage but Status uses): "For: Haven (Loft)
# [1a2b3c4d]", "New: Loft [1a2b3c4d]", "For: disassociated". The name is for people; the
# brackets hold what finds the owner again after it is renamed.
SPEND_PREFIX, NEW_PREFIX = 'For: ', 'New: '
_NEW_ID = re.compile('[0-9a-f]{8}')     # the id of one a request created: its tag


class Owner(NamedTuple):
    id: str                 # '' until something is linked to it (see _with_id)
    name: str               # "Haven (Loft)"; "Haven #2" for one of two without a nickname
    dots: str               # "2 dots", "Effectiveness 3, Reliability 0"
    kind: str               # one of KINDS
    items: tuple            # its entries on the sheet; none for a predator type or loresheet grant
    key: str                # what the creator's answers call it: 'Haven', 'Allies' or a grant's id
    nickname: str

    @property
    def label(self) -> str:
        return f'{self.name}, {self.dots}'

    def holds(self, item: Any) -> bool:
        return any(i is item for i in self.items)

    def is_(self, other: 'Owner | None') -> bool:
        return other is not None and (other.holds(self.items[0]) if self.items
                                      else not other.items and self.id == other.id)


class Link(NamedTuple):
    state: str          # 'linked' (recorded), 'only' (the one possible owner), 'several' (not
                        # recorded, and more than one is possible), 'lost' (recorded, but that
                        # owner is not on the sheet now), 'loose' (disassociated) or '' (none)
    owner: Owner | None = None


def key(value: Any) -> str:
    return ' '.join(value.split()).casefold() if isinstance(value, str) else ''


def is_a(name: Any, parent: str) -> bool:
    """Whether an entry is that background, also with its own label: "Haven (Loft)", "Haven: Loft"."""
    return re.match(rf'{re.escape(key(parent))}\s*($|[(:,#\d\u2013-])', key(name)) is not None


def split_name(name: Any) -> tuple[str, str, str]:
    """``(kind, catalogue name, label)`` of a main advantage: "Haven (Loft)" is ('Haven',
    'Haven', 'Loft'). Three '' for anything else."""
    text = ' '.join(name.split()) if isinstance(name, str) else ''
    for base, kind in _NAMES:
        if is_a(text, base):
            return kind, base, clean_nickname(re.sub(r'^[\s(:,#\u2013-]+|[\s)]+$', '', text[len(base):]))
    return '', '', ''


def clean_nickname(raw: Any) -> str:
    return clean_text_detail(raw)[:NICKNAME_MAX].rstrip()


def _list(value: Any) -> list:
    return value if isinstance(value, list) else []


def _int(value: Any) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def _dots(level: int) -> str:
    return f'{level} dot{"" if level == 1 else "s"}'


def _named(items: Any) -> list[dict]:
    return [i for i in _list(items) if isinstance(i, dict) and key(i.get('name'))]


def _picks(data: dict) -> list[dict]:
    predator = data.get('predatorType')
    return _named(predator.get('pickedMeritsAndFlaws')) if isinstance(predator, dict) else []


def _answer(data: dict, field: str, name: str) -> str:
    """The creator's answer under a name, or ''."""
    answers = data.get(field)
    value = answers.get(name) if isinstance(answers, dict) else None
    return value if isinstance(value, str) else ''


def _nickname_answer(data: dict, name: str) -> str:
    answers, stories = data.get('background_nicknames'), data.get('background_stories')
    if name in SPHERED and not (isinstance(answers, dict) and name in answers):
        story = stories.get(name) if isinstance(stories, dict) else None
        sphere = story.get('sphere') if isinstance(story, dict) else None
        return sphere if isinstance(sphere, str) and sphere in SPHERES else ''
    return clean_nickname(_answer(data, 'background_nicknames', name))


def _forget_nicknames(data: dict, names: set[str]) -> None:
    """The creator's nicknames under these names are used up: not for the next one of a kind."""
    answers = data.get('background_nicknames')
    answers = answers if isinstance(answers, dict) else {}
    left = {k: v for k, v in answers.items() if k not in names} | dict.fromkeys(names & SPHERED, '')
    if left != answers:
        data['background_nicknames'] = left


def _right_nickname(kind: str, nickname: str) -> str:
    """The nickname as it is kept, or '' where only a sphere will do and it is not one."""
    if kind not in SPHERED:
        return nickname
    return next((s for s in SPHERES if key(s) == key(nickname)), '')


def entries(data: dict) -> Iterator[tuple[str, dict]]:
    """``(field, entry)`` for everything on the sheet that can belong to something. ``field``
    is 'picks' for what the player picked at the predator type."""
    for field in FIELDS:
        for item in _named(data.get(field)):
            yield field, item
    for item in _picks(data):
        yield 'picks', item
    for item in _named(data.get(ATTACHED)):
        yield ATTACHED, item


def _is_attached(item: Any, data: dict) -> bool:
    return any(i is item for i in _list(data.get(ATTACHED)))


# ── Main advantages ──────────────────────────────────────────────────────────

def known_loresheets(data: dict) -> dict:
    """The sheet with each loresheet a spend bought (stored as typed) under its catalogue id,
    so the creator's own code can say what it grants. For reading only."""
    from .cc_background_stories import _read_catalog
    from .character_sheet import _identify_loresheet
    data = less_lost_grants(data)
    ids = {e.get('id') for e in _read_catalog()[0] if isinstance(e, dict)}
    data = {**data, 'loresheet_purchases': copy.deepcopy(_list(data.get('loresheet_purchases')))}
    for held in data['loresheet_purchases']:
        if isinstance(held, dict) and not (
                isinstance(held.get('loresheet_id'), str) and held['loresheet_id'] in ids):
            found = _identify_loresheet(str(held.get('loresheet_id') or held.get('name') or ''))
            if found.entries:
                held['loresheet_id'] = found.entries[0]['id']
    return data


def _uid(item: dict) -> str:
    return item['uid'] if isinstance(item.get('uid'), str) else ''


def _lost(data: dict) -> set[str]:
    return {i for i in _list(data.get(LOST)) if isinstance(i, str)}


def _predator_id(grant: dict) -> str:
    return f'predator:{key(grant["name"])}'


def less_lost_grants(data: dict) -> dict:
    """The sheet without what its predator type gave and it lost in play. For reading only."""
    lost = _lost(data)
    return {**data, 'predator_type_grants': [
        g for g in predator_type_grants(data) if _predator_id(g) not in lost]} if lost else data


def raised_grant(data: dict, grant: dict) -> bool:
    """Whether the sheet holds what a predator type gave under its other name: Retainers,
    raised as Retainer. (Under its own name every page already lists it once.)"""
    return split_name(grant['name'])[0] not in ('', ALLIES) and any(
        _uid(i) == _predator_id(grant) for f in ('backgrounds', 'merits') for i in _named(data.get(f)))


def _first(items: list[dict]) -> list[dict]:
    """Those that include what the predator type gave under their name. One bought later under
    a nickname of its own is another."""
    return [i for i in items if not made_by_a_named_request(i) and _int(i.get('level')) > 0]


def _has_nickname(data: dict, item: dict) -> bool:
    kind, base, label = split_name(item['name'])
    return bool(clean_nickname(item.get('nickname')) or label
                or kind and _nickname_answer(data, _creator_key(base, kind)))


def _grants(data: dict) -> tuple[list[tuple[str, str, int, str]], dict[int, str]]:
    """``(id, name, level, loresheet)`` of the backgrounds the sheet holds without an entry for
    them, and, by the ``id()`` of an entry that is itself a loresheet's grant, that grant's id."""
    held = [i for field in ('backgrounds', 'merits') for i in _named(data.get(field))]
    first = _first([*held, *_picks(data)])
    names, uids, lost = {key(i['name']) for i in first}, {_uid(i) for i in held}, _lost(data)
    # Either half of an Ally the player rated is the same Ally.
    ally = any(split_name(i['name'])[0] == ALLIES for i in first)
    apart: list[tuple[str, str, int, str]] = []
    listed: dict[int, str] = {}
    for grant in predator_type_grants(data):
        # The sheet's own entry already includes what the predator type gave.
        ident = _predator_id(grant)
        if grant.get('type') != 'flaw' and key(grant['name']) not in names and ident not in uids | lost and not (
                ally and split_name(grant['name'])[0] == ALLIES):
            apart.append((ident, grant['name'].strip(), _int(grant['level']), ''))
    try:
        grants = loresheet_ids(loresheet_grants(known_loresheets(data)))
    except (TypeError, ValueError, AttributeError, KeyError):
        grants = []
    for ident, grant in grants:
        # Extra dots, on top of what was bought. An imported sheet lists them as an entry,
        # though: the same name at the same rating is taken to be that entry, while neither has
        # a nickname (the creator keeps them apart and names each). Raising or naming it gives
        # it the grant's id, so it stays the same one.
        if grant.get('kind') != 'background' or not key(grant.get('name')):
            continue
        if ident in lost:
            continue
        itself = next((i for i in held if _uid(i) == ident), None) or next(
            (i for i in held if not _uid(i) and id(i) not in listed and key(i['name']) == key(grant['name'])
             and _int(i.get('level')) == _int(grant.get('level'))
             and not _has_nickname(data, i) and not _nickname_answer(data, ident)), None)
        if itself:
            listed[id(itself)] = ident
        else:
            apart.append((ident, grant['name'].strip(), _int(grant.get('level')), str(grant.get('loresheet') or '')))
    return apart, listed


def loresheet_ids(grants: list[dict]) -> list[tuple[str, dict]]:
    """Each grant with its id. A dot that gives two of one name ends the second's in ":2"."""
    found, seen = [], {}
    for grant in grants:
        ident = f'loresheet:{grant.get("loresheet_id")}:{grant.get("dot")}:{key(grant.get("name"))}'
        seen[ident] = seen.get(ident, 0) + 1
        found.append((ident if seen[ident] == 1 else f'{ident}:{seen[ident]}', grant))
    return found


def _creator_key(base: str, kind: str) -> str:
    return ALLIES if kind == ALLIES else base


def owners(data: Any) -> list[Owner]:
    """The sheet's main advantages, in sheet order. Those that would read the same, for want
    of a nickname, are numbered: "Haven #1", "Haven #2"."""
    if not isinstance(data, dict):
        return []
    held = [i for field in ('backgrounds', 'merits') for i in _named(data.get(field))]
    names = {key(i['name']) for i in _first(held)}
    apart, listed = _grants(data)
    held += [i for i in _picks(data) if i.get('type') != 'flaw' and key(i['name']) not in names]
    groups: list[dict] = []
    answered: set[str] = set()      # the creator's nickname goes to one entry of a name
    for item in held:
        kind, base, label = split_name(item['name'])
        # The sheet pages list backgrounds under merits too, so one entry can be seen twice.
        # An Ally's half may be on the sheet at 0; a whole one at 0 is not there.
        if not kind or _int(item.get('level')) <= 0 and kind != ALLIES or any(i is item for g in groups for i in g['parts'].values()):
            continue
        nickname, creator = clean_nickname(item.get('nickname')) or label, ''
        if not nickname and base not in answered:
            creator = _creator_key(base, kind)
            nickname = _nickname_answer(data, creator)
            answered.add(base)
        uid = _uid(item) or listed.get(id(item), '')
        same = next((g for g in groups if kind == ALLIES == g['kind'] and base not in g['parts'] and (
            uid == g['uid'] if uid and g['uid'] else key(nickname) == key(g['nickname']))), None)
        if same:
            same['parts'][base] = item
            same['uid'] = same['uid'] or uid
            continue
        groups.append({'kind': kind, 'nickname': nickname, 'uid': uid, 'key': creator,
                       'parts': {base: item}, 'text': with_detail(item).strip() if kind != ALLIES else ALLIES})
    groups = [g for g in groups if any(_int(i.get('level')) > 0 for i in g['parts'].values())]
    found: list[Owner] = []
    # Two with one id (a copied entry): neither can be told by it.
    ids = [g['uid'] for g in groups]
    for g in groups:
        parts = g['parts']
        if g['kind'] == ALLIES and ALLIES not in parts:
            dots = ', '.join(f'{half} {_int(parts.get(f"{ALLIES}: {half}", {}).get("level"))}'
                             for half in ('Effectiveness', 'Reliability'))
        else:
            dots = _dots(max(_int(i.get('level')) for i in parts.values()))
        name = f'{_creator_key(next(iter(parts)), g["kind"])} ({g["nickname"]})' if g['nickname'] else g['text']
        found.append(Owner(g['uid'] if ids.count(g['uid']) == 1 else '', name, dots, g['kind'],
                           tuple(parts.values()), g['key'], g['nickname']))
    for ident, text, level, loresheet in apart:
        kind, base, label = split_name(text)
        if not kind or level <= 0:
            continue
        creator = ident if loresheet else _creator_key(base, kind)
        nickname = _nickname_answer(data, creator) or label
        if not nickname and kind in SPHERED:
            # The write-up's sphere is about this one if the character has no other.
            nickname = '' if any(o.kind == kind for o in found) else _nickname_answer(data, base)
        nickname = nickname or ('' if kind in SPHERED else clean_nickname(loresheet))
        found.append(Owner(ident, f'{_creator_key(base, kind)} ({nickname})' if nickname else text,
                           _dots(level), kind, (), creator, nickname))
    texts = [key(o.name) for o in found]
    return [o._replace(name=f'{o.name} #{texts[:i + 1].count(texts[i])}')
            if texts.count(texts[i]) > 1 else o for i, o in enumerate(found)]


def sources(data: Any) -> list[Owner]:
    """What else can give contingent advantages: each other advantage, and each loresheet."""
    if not isinstance(data, dict):
        return []
    found: list[Owner] = []
    sheets: dict[str, tuple[str, int]] = {}

    def held_sheet(ident: str, dot: int) -> None:
        sheets[ident] = (loresheet_name(ident), max(dot, sheets.get(ident, ('', 0))[1]))

    for item in (i for field in ('backgrounds', 'merits') for i in _named(data.get(field))):
        loresheet = merit_loresheet(item)
        if loresheet:
            held_sheet(*loresheet)
        elif _int(item.get('level')) > 0 and not split_name(item['name'])[0] and not required_kind(item):
            found.append(Owner(_uid(item), with_detail(item), _dots(_int(item.get('level'))), SOURCE, (item,), '', ''))
    for held in _list(known_loresheets(data).get('loresheet_purchases')):
        ident = held.get('loresheet_id') if isinstance(held, dict) else None
        if isinstance(ident, str) and ident:
            held_sheet(ident, _int(held.get('dot')))
    found += [Owner(f'loresheet:{ident}', name, f'dot {dot}', SOURCE, (), '', '') for ident, (name, dot) in sheets.items()]
    texts = [key(o.name) for o in found]
    return [o._replace(name=f'{o.name} #{texts[:i + 1].count(texts[i])}')
            if texts.count(texts[i]) > 1 else o for i, o in enumerate(found)]


def merit_loresheet(item: dict) -> tuple[str, int] | None:
    """``(loresheet id, dot)`` of a merit that is a loresheet dot bought with Freebies."""
    from .cc_background_stories import _read_catalog
    from .cc_loresheet_effects import dot_merit_names, entry_dots
    if isinstance(item.get('loresheet_id'), str):
        return item['loresheet_id'], _int(item.get('loresheet_dot'))
    if ': ' not in item['name']:
        return None
    found = [(e['id'], _int(d.get('dot'))) for e in _read_catalog()[0] for d in entry_dots(e)
             if item['name'] in dot_merit_names(e, d)]
    return found[0] if len(found) == 1 else None     # two sheets can share a name


def loresheet_name(ident: str) -> str:
    from .cc_background_stories import _read_catalog
    return next((e['name'] for e in _read_catalog()[0] if isinstance(e, dict) and e.get('id') == ident
                 and isinstance(e.get('name'), str)), ident)


def _a(kind: str) -> str:
    return ('an ' if kind[0] in 'AI' else 'a ') + kind if kind not in _PLURAL else kind


def nickname_problems(data: Any) -> list[str]:
    """What a submission still needs, a line each: a nickname on every main advantage (one a
    loresheet gives is named for it), no two of a kind alike, and whose each addition and
    attached background is. The creator checks the same (backgroundOwners.ts)."""
    if not isinstance(data, dict):
        return []
    # Nothing is lost before play: a new sheet that says so is not believed.
    data = {k: v for k, v in data.items() if k != LOST}
    held, problems = owners(data), []
    for owner in held:
        if not owner.nickname or owner.kind in SPHERED and owner.nickname not in SPHERES:
            problems.append(f'{owner.name} needs a {"sphere" if owner.kind in SPHERED else "nickname"}')
        elif sum(o.kind == owner.kind and key(o.nickname) == key(owner.nickname) for o in held) > 1:
            problems.append(f'Two {owner.kind} entries are both called {owner.nickname}')
    for item in _named(data.get(ATTACHED)):
        if link_of(item, data, held).state not in ('linked', 'loose'):
            problems.append(f'Say who provides {" ".join(item["name"].split())}')
    for field, item in entries(data):
        if field != ATTACHED and link_of(item, data, held).state in ('several', 'lost'):
            problems.append(f'Say which {required_kind(item)} {" ".join(item["name"].split())} belongs to')
    return list(dict.fromkeys(problems))


def nickname_taken(data: dict, kind: str, nickname: str, less: Owner | None = None) -> bool:
    return any(o.kind == kind and key(o.nickname) == key(nickname) and not (less and o.is_(less))
               for o in owners(data))


def required_kind(item: Any) -> str:
    """The kind of main advantage this is an addition to ('Haven' for a Library), or ''."""
    name = item.get('name') if isinstance(item, dict) else item
    part = next((kind for part, kind in _PARTS.items() if is_a(name, part)), '')
    if part:
        return part
    base = key(name).split(' (')[0]
    if not base or split_name(name)[0]:
        return ''
    for parent, extras in BACKGROUND_EXTRAS.items():
        if base in {key(extra) for extra in extras}:
            return parent
    if isinstance(item, dict):
        # The link the creator stamps on a flaw (backgroundFlawLinks.ts).
        return next((p for p in BACKGROUND_EXTRAS if key(item.get('background')) == key(p)), '')
    return ''


def possible_owners(item: Any, data: dict, held: list[Owner] | None = None) -> list[Owner]:
    """What this entry (or an item of this name) could belong to."""
    held = owners(data) if held is None else held
    if isinstance(item, dict) and _is_attached(item, data):
        others = [] if any(o.kind == SOURCE for o in held) else sources(data)
        return [o for o in [*held, *others] if o.kind in (*PEOPLE, SOURCE)]
    kind = required_kind(item)
    return [o for o in held if kind and o.kind == kind]


# ── Links ────────────────────────────────────────────────────────────────────

def link_of(item: Any, data: Any, held: list[Owner] | None = None) -> Link:
    """What an entry of the sheet belongs to."""
    if not isinstance(item, dict) or not isinstance(data, dict) or not key(item.get('name')):
        return Link('')
    attached = _is_attached(item, data)
    needs = '' if attached else required_kind(item)
    if not attached and not needs:
        return Link('')
    own = 'belongs_to' in item
    recorded = item['belongs_to'] if own else _answer(data, 'background_owners', item['name'])
    if recorded == DISASSOCIATED:
        return Link('loose')
    if own and recorded == '':
        return Link('')
    possible = possible_owners(item, data, held)
    if isinstance(recorded, str) and recorded:
        for match in ([o for o in possible if o.id == recorded],
                      [o for o in possible if o.key == recorded],
                      [o for o in possible if key(o.name) == key(recorded)]):
            if match:
                return Link('linked', match[0]) if len(match) == 1 else Link('several')
        if own:
            return Link('lost')
        # The creator keeps a player's answer after the owner is dropped again: no link.
    if attached:
        return Link('several')
    if len(possible) == 1:
        return Link('only', possible[0])
    return Link('several' if possible else '')


def coterie_note(item: dict, data: dict) -> str:
    """'donated' or 'purchased' for what the player recorded as a coterie asset, or ''."""
    said = item['coterie'] if 'coterie' in item else _answer(data, 'coterie_assets', item['name'])
    return said if said in COTERIE else ''


def owner_note(item: Any, data: Any, nested: bool = False) -> str:
    """What a sheet page says after an entry: its nickname, "on Haven (Loft)", "from Retainer
    (Bob)", "disassociated", "coterie asset, donated"; or ''. ``nested`` leaves out the owner,
    for an entry listed under it."""
    if not isinstance(item, dict) or not isinstance(data, dict) or not key(item.get('name')):
        return ''
    held = owners(data)
    link = link_of(item, data, held)
    itself = next((o for o in held if o.holds(item)), None)
    notes = []
    if itself and itself.nickname and not split_name(item['name'])[2]:
        notes.append(f'({itself.nickname})')
    number = re.search(r'#\d+$', itself.name) if itself else None
    if number:
        notes.append(number[0])
    if link.owner and nested:
        notes.append('contingent' if _is_attached(item, data) else '')
    elif link.owner:
        notes.append(f'{"on" if link.owner.kind in BACKGROUND_EXTRAS else "from"} {link.owner.name}')
    else:
        notes.append({'several': f'{"which " + required_kind(item) if required_kind(item) else "from whom"}? not recorded',
                      'lost': 'what this belonged to is no longer on the sheet',
                      'loose': DISASSOCIATED}.get(link.state, ''))
    coterie = coterie_note(item, data)
    notes.append(f'coterie asset, {coterie}' if coterie else '')
    return ', '.join(n for n in notes if n)


def _shown(items: list) -> list:
    # A sheet is client-authored: a level that is no number shows as no dots.
    return [i if _int(i.get('level')) == i.get('level') else {**i, 'level': 0}
            for i in items if isinstance(i, dict)]


def merits_and_backgrounds(data: dict) -> list:
    """What the sheet pages list together: the creator keeps backgrounds apart from merits."""
    return _shown([*_list(data.get('merits')), *_list(data.get('backgrounds'))])


def attached_backgrounds(data: Any) -> list:
    """Contingent advantages: what others provide, not the character's own."""
    return [i for i in _shown(_named(data.get(ATTACHED)))] if isinstance(data, dict) else []


def _with_id(owner: Owner) -> str:
    """The owner's id, given to its entries now if they have none."""
    if not owner.items:
        return owner.id
    ident = owner.id or uuid.uuid4().hex[:12]
    for item in owner.items:
        item['uid'] = ident
    return ident


def own_id(data: dict, item: dict) -> None:
    """Before its rating changes, give an entry the id of the grant it is told from by it."""
    itself = next((o for o in owners(data) if o.holds(item)), None)
    if itself and itself.id:
        _with_id(itself)


def set_owner(item: dict, owner: Owner | None) -> None:
    """Record what an entry belongs to; None says it is disassociated."""
    item['belongs_to'] = _with_id(owner) if owner else DISASSOCIATED


def link_all(links: list[tuple[dict, Owner | None]]) -> None:
    """set_owner for several entries, whose owners were read before any was linked."""
    given: dict[int, str] = {}
    for item, owner in links:
        if owner and owner.items:
            first = id(owner.items[0])
            if first not in given:
                given[first] = _with_id(owner)
            owner = owner._replace(id=given[first])
        set_owner(item, owner)


def settle(data: dict) -> None:
    """Write what was worked out, or answered by name in the creator, onto the entries
    themselves, before another of the same name joins the sheet and makes it ambiguous."""
    held = owners(data)
    for owner in held:
        if owner.nickname and owner.key and owner.items:
            for item in owner.items:
                item['nickname'] = owner.nickname
    links = [(item, link_of(item, data, held)) for _field, item in entries(data)]
    link_all([(item, link.owner) for item, link in links if link.owner or link.state == 'loose'])
    for _field, item in entries(data):
        said = coterie_note(item, data)
        if said:
            item['coterie'] = said
    # Used up: a later entry of the same name is not what they were about.
    # An Influence without an entry: its sphere is kept under its own key, and the write-up's
    # must not pass to the next one.
    apart = {o.key: o.nickname for o in held if o.nickname and o.kind in SPHERED and not o.items}
    _forget_nicknames(data, {o.key for o in held if o.items and o.key} | ({*SPHERED} if apart else set()))
    if apart:
        data['background_nicknames'].update(apart)
    for field in ('background_owners', 'coterie_assets'):
        answers = data.get(field)
        if isinstance(answers, dict):
            done = {i['name'] for _f, i in entries(data)}
            data[field] = {k: v for k, v in answers.items() if k not in done}


# ── Spends ───────────────────────────────────────────────────────────────────

def _spend_parts(power_name: Any) -> tuple[str, str, str]:
    """``(prefix, name, tag)`` from a spend's power_name; '' for what it does not carry."""
    text = power_name.strip() if isinstance(power_name, str) else ''
    prefix = next((p for p in (SPEND_PREFIX, NEW_PREFIX) if text.startswith(p)), '')
    if not prefix:
        return '', '', ''
    text = text[len(prefix):].strip()
    tagged = re.fullmatch(r'(.+) \[([0-9a-f]{8})\]', text)
    return (prefix, tagged[1], tagged[2]) if tagged else (prefix, text, '')


def spend_owner_text(power_name: Any) -> str:
    """The owner or nickname an advantage spend carries ("Haven (Loft)", "Loft"), or ''."""
    return _spend_parts(power_name)[1]


def spend_owner_label(trait_name: Any, power_name: Any) -> str:
    """What to call that on a page, or '' for a spend that carries none."""
    prefix, _name, _tag_ = _spend_parts(power_name)
    if not prefix:
        return ''
    return 'New, nicknamed' if prefix == NEW_PREFIX else \
        'Which one' if split_name(trait_name)[0] else 'Belongs to'


def spend_note(trait_name: Any, power_name: Any) -> str:
    """The same, to put after the trait's name: " (Loft)", " (for Haven (Loft))", or ''."""
    prefix, name, _tag_ = _spend_parts(power_name)
    if not prefix:
        return ''
    if prefix == NEW_PREFIX:
        return f' ({name})'
    if split_name(trait_name)[0]:
        return f' ({split_name(name)[2] or name})'
    return f' ({DISASSOCIATED})' if name == DISASSOCIATED else f' (for {name})'


def _tag(ident: str) -> str:
    return ident if _NEW_ID.fullmatch(ident) else \
        hashlib.sha256(ident.encode('utf-8', 'replace')).hexdigest()[:8]


def same_spend_owner(trait_name: str, one: Any, other: Any) -> bool:
    """Whether two advantage spends for one trait may be for the same owner's."""
    (_p, name, tag), (_p2, name2, tag2) = _spend_parts(one), _spend_parts(other)
    if tag and tag2:
        return tag == tag2
    # One does not say: it may be.
    return not name or not name2 or key(name) == key(name2)


def spend_owner(data: dict, trait_name: str, power_name: Any) -> Owner | None:
    """The main advantage a spend names, if it is on the sheet and can be meant."""
    _prefix, name, tag = _spend_parts(power_name)
    if not name:
        return None
    kind = split_name(trait_name)[0]
    possible = [o for o in owners(data) if o.kind == kind] if kind else possible_owners(trait_name, data)
    match = [o for o in possible if (o.id and _tag(o.id) == tag if tag else key(o.name) == key(name))]
    return match[0] if len(match) == 1 else None


def spend_owner_problem(data: dict, trait_name: str, power_name: Any) -> str:
    """Why what an advantage spend names cannot be used, or ''."""
    prefix, name, _tag_ = _spend_parts(power_name)
    kind = split_name(trait_name)[0]
    if prefix == NEW_PREFIX:
        return f'There is already {_a(kind)} called {name}' if nickname_taken(
            data, kind, name, spend_owner(data, trait_name, power_name)) else ''
    if not name or name == DISASSOCIATED or spend_owner(data, trait_name, power_name):
        return ''
    return f'{trait_name} was for {name}, which is not on the sheet now, or was imported again since'


def owners_mark(held: list[Owner]) -> str:
    """Changes when the choices a page offered do."""
    return _tag('|'.join(['owners', *(o.label for o in held)]))


def spend_owner_choice(data: Any, trait_name: str, chosen: str, seen: str = '', nickname: str = '',
                       pending: Any = (), raising: bool = False) -> tuple[str, str]:
    """``(power_name, problem)`` for what a player picked on the spend form ('' for none).
    ``seen`` is the page's owners_mark; ``pending`` the ``(trait_name, power_name)`` of the
    advantage requests still waiting, one of which this may be ``raising`` further. May give the owner its ``uid`` in `data`."""
    if not isinstance(data, dict):
        return '', ''
    chosen = ' '.join((chosen or '').split())
    if chosen and seen and seen != owners_mark(owners(data)):
        return '', 'Your sheet changed since you opened the page. Pick again; nothing was submitted.'
    kind, base, label = split_name(trait_name)
    needs = required_kind(trait_name)
    if chosen == DISASSOCIATED and needs:
        return SPEND_PREFIX + DISASSOCIATED, ''
    owner = None
    if chosen:
        problem = spend_owner_problem(data, trait_name, SPEND_PREFIX + chosen)
        if problem:
            return '', f'{problem}. Pick again; nothing was submitted.'
        owner = spend_owner(data, trait_name, SPEND_PREFIX + chosen)
    elif kind:
        nickname = label or clean_nickname(nickname)     # "Haven (Loft)" typed as the trait
        nickname = _right_nickname(kind, nickname)
        if not nickname and kind in SPHERED:
            return '', f'Pick which sphere this {kind} is in. Nothing was submitted.'
        if not nickname:
            return '', f'Give {"these" if kind in _PLURAL else "this"} {kind} a nickname, or pick the one you mean. Nothing was submitted.'
        tag = uuid.uuid4().hex[:8]
        for other_trait, other in pending:
            other_kind, other_base, _l = split_name(other_trait)
            prefix, name, other_tag = _spend_parts(other)
            if prefix == NEW_PREFIX and other_kind == kind and key(name) == key(nickname):
                if other_base == base and not raising or other_base != base and kind != ALLIES:
                    return '', f'You already asked for {_a(kind)} called {nickname}. Use another nickname.'
                tag = other_tag or tag      # its next dot, or the other half of the same Ally
        same = next((o for o in owners(data) if o.kind == kind and key(o.nickname) == key(nickname)), None)
        if not same:
            return f'{NEW_PREFIX}{nickname} [{tag}]', ''
        if not label and (kind != ALLIES or any(split_name(i['name'])[1] == base for i in same.items)):
            return '', f'You already have {_a(kind)} called {nickname}. Pick it, or use another nickname.'
        owner = same
    elif needs:
        possible = possible_owners(trait_name, data)
        if len(possible) > 1:
            return '', f'Choose which {needs} this {trait_name} belongs to.'
        # The one it can be: said now, in case there are two by the time it is approved.
        owner = possible[0] if possible else None
    if not owner:
        return '', ''
    # Cut to the column's 100 characters: the tag is what finds it.
    return f'{SPEND_PREFIX}{owner.name[:80].strip()} [{_tag(_with_id(owner))}]', ''


def spend_entries(data: dict, trait_name: str, power_name: Any, sheet_name: str) -> list[dict]:
    """The entries that are what an advantage spend buys; ``sheet_name`` is what the sheet
    calls it (a Status carries its faction).

    With an owner named, those that belong to it; one whose owner is not recorded is not
    taken to be, and one that belonged to an owner now gone still is that owner's.
    """
    held = owners(data)
    named = [i for field in ('backgrounds', 'merits') for i in _named(data.get(field))
             if key(i['name']) == key(sheet_name)]
    prefix, says, tag = _spend_parts(power_name)
    if not prefix:
        return named
    owner = spend_owner(data, trait_name, power_name)
    kind, base, _label = split_name(trait_name)
    if kind:
        # Any name of the kind means it ("Retainers" for a Retainer), but for an Ally's halves.
        return [i for i in owner.items if kind != ALLIES or split_name(i['name'])[1] == base] if owner else []
    links = [(i, link_of(i, data, held)) for i in named]
    if says == DISASSOCIATED:
        return [i for i, link in links if link.state == 'loose']
    if owner:
        return [i for i, link in links if owner.is_(link.owner)]
    return [i for i in named if tag and isinstance(i.get('belongs_to'), str) and _tag(i['belongs_to']) == tag]


def made_by_a_named_request(item: dict) -> bool:
    """Whether a request for a new, nicknamed main advantage put this entry on the sheet: one
    that names none did not."""
    return bool(_NEW_ID.fullmatch(_uid(item)))


def named_dots(data: dict, trait_name: str, power_name: Any) -> int | None:
    """The dots the main advantage a spend names has without an entry for them: what a predator
    type or loresheet gave, or 0 for an Ally's other half. None when it names none."""
    kind, base, _label = split_name(trait_name)
    owner = spend_owner(data, trait_name, power_name) if kind else None
    if not owner:
        return None
    if owner.items or kind == ALLIES and split_name(owner.name)[1] != base:
        return 0
    return int(owner.dots.split()[0])


def new_entry_fields(data: dict, trait_name: str, power_name: Any) -> dict:
    """What an entry an advantage spend adds says about itself: its nickname and id, or what
    it belongs to."""
    prefix, name, tag = _spend_parts(power_name)
    kind, base, _label = split_name(trait_name)
    owner = spend_owner(data, trait_name, power_name)
    if kind and prefix == NEW_PREFIX:
        return {'nickname': name, **({'uid': tag} if tag else {})}
    if kind and owner:      # an Ally's other half, or a raise of what a predator type gave
        return {'nickname': owner.nickname, 'uid': _with_id(owner)}
    if kind:
        # It takes the place of one its predator type gave, and what is linked to that. A
        # loresheet's stays apart, so this one gets an id of its own.
        granted = [o.id for o in owners(data) if not o.items and o.kind == kind and (
            o.id.endswith(f':{key(base)}') or kind == ALLIES)]
        return {'uid': next((i for i in granted if i.startswith('predator:')), uuid.uuid4().hex[:12])} if granted else {}
    if name == DISASSOCIATED:
        return {'belongs_to': DISASSOCIATED}
    return {'belongs_to': _with_id(owner)} if owner else {}


def spend_form_data(data: Any) -> dict:
    """What the spend form's script needs to ask which one, or whose, and prefill the dots."""
    data = data if isinstance(data, dict) else {}
    held = owners(data)
    parts = {key(extra): parent for parent, extras in BACKGROUND_EXTRAS.items() for extra in extras}
    parts.update({key(name): kind for name, kind in _PARTS.items()})
    listed = []
    for field in ('backgrounds', 'merits'):
        for item in _named(data.get(field)):
            itself = next((o for o in held if o.holds(item)), None)
            link = link_of(item, data, held)
            listed.append({'name': key(split_name(item['name'])[1] if itself else item['name']),
                           'level': _int(item.get('level')),
                           'owner': itself.name if itself else link.owner.name if link.owner
                           else DISASSOCIATED if link.state == 'loose' else ''})
    for owner in held:
        # Under any name of its kind: the server takes "Retainers" for a Retainer too.
        level = _int(owner.items[0].get('level')) if owner.items else int(owner.dots.split()[0])
        names = KINDS[owner.kind] if owner.kind != ALLIES else () if owner.items else (ALLIES,)
        listed += [{'name': key(name), 'owner': owner.name, 'level': level} for name in names
                   if not any(e['name'] == key(name) and e['owner'] == owner.name for e in listed)]
    return {'sheet': bool(data), 'mark': owners_mark(held), 'parts': parts, 'entries': listed,
            'mains': {key(name): kind for name, kind in _NAMES}, 'nickname_max': NICKNAME_MAX,
            'choices': {kind: list(SPHERES) for kind in SPHERED},
            'owners': [{'name': o.name, 'label': o.label, 'kind': o.kind} for o in held]}


# ── The staff form, and the player's coterie one ─────────────────────────────

_OPEN_VALUE, _REMOVE_VALUE = 'open', 'remove'


def _entry_label(field: str, item: dict) -> str:
    level = _int(item.get('level'))
    return with_detail(item) + (f' {level}' if level else '') + (
        ' (flaw)' if item.get('type') == 'flaw' or field == 'flaws' else '')


def _linked_to(data: dict, owner: Owner, held: list[Owner]) -> list[tuple[int, str, dict]]:
    return [(place, field, item) for place, (field, item) in enumerate(entries(data))
            if owner.is_(link_of(item, data, held).owner)]


def _choices(owner: Owner) -> list[str]:
    """What its nickname is picked from, with what it is called now; empty when it is typed."""
    return list(dict.fromkeys([*filter(None, [owner.nickname]), *SPHERES])) if owner.kind in SPHERED else []


def _unsettled(data: dict, owner: Owner, held: list[Owner]) -> list[tuple[int, str, dict]]:
    """What may belong to this one or to another, with no record of which."""
    return [(place, field, item) for place, (field, item) in enumerate(entries(data))
            if link_of(item, data, held).state == 'several'
            and any(owner.is_(o) for o in possible_owners(item, data, held))]


def owner_form(data: Any) -> dict:
    """What Edit Sheet shows: ``mains`` (each main advantage: its place in owners(), nickname,
    what is linked to it and what may be) and ``rows`` (each addition and attached background, with the
    owners it could have; ``open`` says what is not settled)."""
    if not isinstance(data, dict):
        return {'mains': [], 'rows': [], 'people': []}
    data = scrub_unencodable_text(data)     # for display; places stay the same
    main_ones = owners(data)
    held = [*main_ones, *sources(data)]
    free = _free_dots(data)

    def xp(field: str, item: dict) -> int:
        return _worth(field, item, free)

    def own_xp(owner: Owner) -> int:
        return sum(xp(f, i) for f, i in entries(data) if owner.holds(i))

    def priced(found: list) -> list[tuple[int, str, int]]:
        return [(place, _entry_label(field, item), xp(field, item)) for place, field, item in found]

    mains = [{'place': i, 'label': o.label if o.nickname else f'{o.name}, {o.dots}', 'nickname': o.nickname,
              'choices': _choices(o),
              'own_xp': own_xp(o), 'xp': own_xp(o) + sum(xp(f, item) for _p, f, item in _linked_to(data, o, held)),
              'unsettled': priced(_unsettled(data, o, held)),
              'linked': priced(_linked_to(data, o, held))}
             for i, o in enumerate(main_ones)]
    rows = []
    for place, (field, item) in enumerate(entries(data)):
        link, possible = link_of(item, data, held), possible_owners(item, data, held)
        attached, needs = field == ATTACHED, required_kind(item)
        if 'loresheet_id' in item or not (attached or possible or link.state in ('lost', 'loose')):
            continue
        options = [(str(i), o.name) for i, o in enumerate(held) if any(o.is_(p) for p in possible)]
        value = next((v for v, _text in options if held[int(v)].is_(link.owner)), DISASSOCIATED)
        if link.state != 'loose' and not link.owner:
            value = _OPEN_VALUE
            options.insert(0, (_OPEN_VALUE, 'Not recorded'))
        options.append((DISASSOCIATED, 'Disassociated'))
        if attached:
            options.append((_REMOVE_VALUE, 'Remove from the sheet'))
        rows.append({
            'place': place, 'value': value, 'options': options, 'label': _entry_label(field, item),
            'attached': attached,
            'open': {'several': f'Which {needs}?' if needs and not attached else 'Who provides it?',
                     'lost': 'What it belonged to is no longer on the sheet.'}.get(link.state, '')})
    return {'mains': mains, 'rows': rows,
            'people': [(str(i), o.name) for i, o in enumerate(held) if o.kind in (*PEOPLE, SOURCE)]}


def remove_entry(data: dict, field: str, item: dict) -> None:
    holder = data['predatorType'] if field == 'picks' else data
    name = 'pickedMeritsAndFlaws' if field == 'picks' else field
    holder[name] = [i for i in holder[name] if i is not item]


def _rename(data: dict, owner: Owner, nickname: str) -> None:
    if owner.id:
        _with_id(owner)     # it may be a loresheet's, told by having no nickname (_grants)
    for item in owner.items:
        # "Haven (Loft)" as a name would go on saying Loft.
        if split_name(item['name'])[2]:
            item['name'] = split_name(item['name'])[1]
        item['nickname'] = nickname
    if not owner.items:
        answers = data.get('background_nicknames')
        data['background_nicknames'] = {**(answers if isinstance(answers, dict) else {}), owner.key: nickname}


def _free_dots(data: dict) -> dict[int, int]:
    """By the ``id()`` of an entry, its dots that cost no XP: a predator type or loresheet gave them."""
    _apart, listed = _grants(data)
    own = [i for field in ('backgrounds', 'merits') for i in _named(data.get(field))]
    free: dict[int, int] = {}

    def give(found: list[dict], level: int) -> None:
        for item in found:
            more = min(level, _int(item.get('level')) - free.get(id(item), 0))
            if more > 0:
                free[id(item)] = free.get(id(item), 0) + more
                level -= more

    def included(name: str) -> list[dict]:
        """The entries of that name that include what the predator type gave."""
        kind = split_name(name)[0]
        return [i for i in _first(own) if not _uid(i).startswith('loresheet:') and (
            key(i['name']) == key(name) or kind == ALLIES == split_name(i['name'])[0])]

    lost = _lost(data)
    for grant in predator_type_grants(data):
        ident = _predator_id(grant)
        if grant.get('type') != 'flaw' and ident not in lost:
            give([i for i in own if _uid(i) == ident] or included(grant['name']), _int(grant.get('level')))
    for pick in _picks(data):
        if pick.get('type') != 'flaw':
            give(included(pick['name']), _int(pick.get('level')))
    try:
        grants = loresheet_ids(loresheet_grants(known_loresheets(data)))
    except (TypeError, ValueError, AttributeError, KeyError):
        grants = []
    for ident, grant in grants:
        level = _int(grant.get('level'))
        if grant.get('kind') not in ('background', 'merit') or ident in lost:
            continue
        itself = [i for i in own if (_uid(i) or listed.get(id(i))) == ident]
        if not itself and grant['kind'] == 'merit':
            # Staff add these by hand, with nothing to say where they came from.
            itself = [i for i in own if key(i['name']) == key(grant.get('name')) and _int(i.get('level')) == level
                      and not free.get(id(i)) and not made_by_a_named_request(i)][:1]
        give(itself, level)
    return free


def _worth(field: str, item: dict, free: dict[int, int]) -> int:
    """The XP its dots cost, as far as the sheet says: none for a flaw, or for what something
    else gave or provides."""
    if field not in ('backgrounds', 'merits') or item.get('type') == 'flaw':
        return 0
    return XP_PER_DOT * max(0, _int(item.get('level')) - free.get(id(item), 0))


def destroy(data: dict, form: Any) -> tuple[str, list[str], int]:
    """A main advantage was Destroyed: take it off with what goes with it, in place.
    ``(problem, changes, the XP to return)``. The form suggests what the dots cost; staff may
    change it (the sheet doesn't say that a predator pick was raised with XP), but not past 3 XP
    for each dot that goes: what they keep is not paid back."""
    held = owners(data)
    place, amount = str(form.get('lose') or ''), str(form.get('xp') or '').strip()
    if place not in {str(i) for i in range(len(held))}:
        return 'That is not on the list.', [], 0
    if not (amount.isascii() and amount.isdigit() and len(amount) < 5):
        return 'Say how much XP to return: 0 or more.', [], 0
    owner, xp = held[int(place)], int(amount)
    settle(data)
    held = owners(data)
    owner = next((o for o in held if o.is_(owner)), None)
    if not owner:
        return 'The sheet has two entries with one id, so this one cannot be told apart. Fix it in the editor first.', [], 0
    items = list(entries(data))
    line = _lose(data, owner, held, form)
    left = {id(i) for _f, i in entries(data)}
    most = XP_PER_DOT * sum(max(0, _int(i.get('level'))) for f, i in items
                            if id(i) not in left and f not in ('flaws', ATTACHED) and i.get('type') != 'flaw')
    if xp > most:
        return f'At {XP_PER_DOT} XP a dot, at most {most} XP can be returned for what goes.', [], 0
    why = ' '.join(str(form.get('why') or '').split())[:WHY_MAX]
    return '', [line, f'{xp} XP returned' if xp else 'no XP returned', *([f'what happened: {why}'] if why else [])], xp


def _lose(data: dict, owner: Owner, held: list[Owner], form: Any) -> str:
    """Take a main advantage off the sheet with everything linked to it, less what staff
    ticked to keep, which becomes disassociated. What may belong to another goes if ticked."""
    gone, kept, stays = [], [], []
    # Both lists before anything goes: places are counted on the sheet the page showed.
    linked, unsettled = _linked_to(data, owner, held), _unsettled(data, owner, held)
    for place, field, item in unsettled:
        if form.get(f'take-{place}'):
            gone.append(_entry_label(field, item))
            remove_entry(data, field, item)
        else:
            stays.append(_entry_label(field, item))
    for place, field, item in linked:
        if form.get(f'keep-{place}'):
            kept.append(_entry_label(field, item))
            set_owner(item, None)
        else:
            gone.append(_entry_label(field, item))
            remove_entry(data, field, item)
    lost = [owner]
    for _round in range(len(held) + 5):     # each uncovers at most what the last one stood for
        for one in lost:
            for item in one.items:
                remove_entry(data, next(f for f, i in entries(data) if i is item), item)
            if not one.items:
                data[LOST] = [*_list(data.get(LOST)), one.id]
            _forget_nicknames(data, {one.key} if one.key else set())
        # What the entry stood for is lost with it: the predator type's dot it included, say.
        lost = [o for o in owners(data) if o.kind == owner.kind and not any(o.is_(h) for h in held)]
    return (f'{owner.label} lost' + (f'; with it {", ".join(gone)}' if gone else '')
            + (f'; now disassociated: {", ".join(kept)}' if kept else '')
            + (f'; not recorded as its, and left: {", ".join(stays)}' if stays else ''))


def apply_owner_form(data: dict, form: Any) -> tuple[str, list[str]]:
    """Make the changes staff posted, in place: ``(problem, changes)``, a line per change.
    With a problem, `data` must not be saved."""
    page = owner_form(data)
    held, items = [*owners(data), *sources(data)], list(entries(data))
    picked = {str(i): o for i, o in enumerate(held)}
    changes, links, removed, names = [], [], [], []
    for main in page['mains']:
        posted = form.get(f'nick-{main["place"]}')
        nickname = clean_nickname(posted)
        if posted is None or nickname == main['nickname']:
            continue
        if not nickname:
            return 'A nickname cannot be empty.', []
        if main['choices'] and nickname not in main['choices']:
            return 'That choice is not on the list.', []
        names.append((held[main['place']], nickname))
        changes.append(f'{main["label"]}: now called {nickname}')
    for row in page['rows']:
        posted, texts = form.get(f'owner-{row["place"]}', row['value']), dict(row['options'])
        if posted not in texts:
            return 'That choice is not on the list.', []
        if posted == row['value']:
            continue
        changes.append(f'{row["label"]}: {texts[row["value"]]} -> {texts[posted]}')
        if posted == _REMOVE_VALUE:
            removed.append(items[row['place']])
        else:
            links.append((items[row['place']][1], picked.get(posted)))
    added = clean_nickname(form.get('add-name'))
    if added:
        owner, dots = picked.get(form.get('add-owner', '')), form.get('add-dots', '')
        if not owner or owner.kind not in (*PEOPLE, SOURCE) or dots not in ('1', '2', '3', '4', '5'):
            return 'Pick who provides the background, and 1 to 5 dots.', []
        entry = {'name': added, 'level': int(dots), 'type': 'merit', 'summary': '', 'excludes': []}
        data[ATTACHED] = [*_list(data.get(ATTACHED)), entry]
        links.append((entry, owner))
        changes.append(f'{added} {dots} added, provided by {owner.name}')
    if changes:
        settle(data)
        for owner, nickname in names:
            _rename(data, owner, nickname)
        for owner, nickname in names:
            if nickname_taken(data, owner.kind, nickname, owner):
                return f'Two {owner.kind} entries would both be called {nickname}.', []
        now = [*owners(data), *sources(data)]
        link_all([(item, next((o for o in now if owner and o.is_(owner)), None)) for item, owner in links])
        for field, item in removed:
            remove_entry(data, field, item)
    return '', changes


def coterie_rows(data: Any) -> list[dict]:
    """What a player can record as a coterie asset: ``{place, label, value}``."""
    if not isinstance(data, dict):
        return []
    data = scrub_unencodable_text(data)
    held, rows = owners(data), []
    for place, (field, item) in enumerate(entries(data)):
        itself = next((o for o in held if o.holds(item)), None)
        # An Ally is one asset, not two halves.
        if field not in ('backgrounds', 'merits') or _int(item.get('level')) <= 0 or (
                itself and next(i for i in itself.items if _int(i.get('level')) > 0) is not item):
            continue
        owner = link_of(item, data, held).owner
        rows.append({'place': place, 'value': coterie_note(item, data),
                     'label': itself.label if itself else _entry_label(field, item) + (f', on {owner.name}' if owner else '')})
    return rows


def apply_coterie_form(data: dict, form: Any) -> list[str]:
    """Record the coterie assets a player ticked, in place; a line per change."""
    items, held = [item for _field, item in entries(data)], owners(data)
    changes = []
    for row in coterie_rows(data):
        posted = form.get(f'coterie-{row["place"]}', '') if form.get(f'is-coterie-{row["place"]}') else ''
        posted = posted if posted in COTERIE else 'donated' if form.get(f'is-coterie-{row["place"]}') else ''
        if posted != row['value']:
            changes.append(f'{row["label"]}: {posted or "not a coterie asset"}')
            item = items[row['place']]
            for part in next((o.items for o in held if o.holds(item)), (item,)):
                part['coterie'] = posted
    return changes
