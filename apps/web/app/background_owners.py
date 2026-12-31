"""Which specific background a merit, flaw or background on a sheet belongs to.

Two kinds of thing have an owner:

- what only exists as part of another background: a Haven's, Mask's or Fame's own merits
  and flaws (BACKGROUND_EXTRAS), and an ally group's Reliability, which goes with its
  Effectiveness. While the sheet holds one possible owner the link needs no record: it is
  worked out. With more than one it has to be recorded.
- anything that came with a Mawla, a Retainer or Allies. That is never assumed, only
  recorded.

A link is ``belongs_to`` on the entry: the owner's ``uid`` (a short id put on the owner the
first time something is linked to it, so two Havens of one name are told apart and a rename
keeps the link), a grant's id, or, from the creator, the owner's name. The creator holds each
background once by name and rebuilds entries as the player goes back, so it keeps its links
apart, in ``background_owners`` ({entry name: owner name}); an entry's own ``belongs_to``
wins. ``belongs_to: ''`` means "of the character's own", said on purpose.

Sheets are client-authored: a link counts only while it names one possible owner the sheet
still holds. This module reads and changes sheet dicts only; it saves nothing.
"""
from __future__ import annotations

import copy
import hashlib
import re
import uuid
from typing import Any, Iterator, NamedTuple

from .cc_background_stories import loresheet_grants, predator_type_grants
from .cc_merit_detail import with_detail
from .cc_normalize import scrub_unencodable_text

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
ALLIES = 'Allies'
RELIABILITY = 'Allies: Reliability'
# Entries that only exist with one of the people below: the other half of an ally group, and
# the flaw whose text says "requires Mawla 1+".
_PARTS = {RELIABILITY: ALLIES, 'Secret Master': 'Mawla'}
# People who can come with backgrounds of their own. The creator has "Retainer" and a
# predator type grants "Retainers"; both are one kind here.
PEOPLE = ('Mawla', 'Retainer', ALLIES)

FIELDS = ('backgrounds', 'merits', 'flaws')

# How an advantage spend says whose item it buys, in power_name (which no advantage but
# Status uses): "For: Haven #2 [1a2b3c4d]". The name is for people; the brackets hold a
# digest of the owner's id, which is what counts, because "#2" is only a place on today's
# sheet. None means the character's own.
SPEND_PREFIX = 'For: '


class Owner(NamedTuple):
    id: str             # '' until something is linked to it (see _with_id)
    name: str           # how it is told from the others: "Haven", "Haven #2", "Retainer (Bob)"
    level: int
    kind: str           # 'Haven', 'Mask', 'Fame', 'Mawla', 'Retainer' or 'Allies'
    item: dict | None   # its entry on the sheet; None for a predator type or loresheet grant

    @property
    def label(self) -> str:
        return f'{self.name} ({self.level} dot{"" if self.level == 1 else "s"})'

    def is_(self, other: 'Owner | None') -> bool:
        return other is not None and (self.item is other.item if self.item is not None
                                      else other.item is None and self.id == other.id)


class Link(NamedTuple):
    state: str          # 'linked' (recorded), 'only' (the one possible owner), 'several' (not
                        # recorded, and more than one is possible), 'lost' (recorded, but that
                        # owner is not on the sheet now) or '' (none)
    owner: Owner | None = None


def key(value: Any) -> str:
    return ' '.join(value.split()).casefold() if isinstance(value, str) else ''


def is_a(name: Any, parent: str) -> bool:
    """Whether an entry is that background, also with its own label: "Haven (Loft)", "Haven: Loft"."""
    return re.match(rf'{re.escape(key(parent))}\s*($|[(:,#\d\u2013-])', key(name)) is not None


def _list(value: Any) -> list:
    return value if isinstance(value, list) else []


def _int(value: Any) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def _named(items: Any) -> list[dict]:
    return [i for i in _list(items) if isinstance(i, dict) and key(i.get('name'))]


def _picks(data: dict) -> list[dict]:
    predator = data.get('predatorType')
    return _named(predator.get('pickedMeritsAndFlaws')) if isinstance(predator, dict) else []


def entries(data: dict) -> Iterator[tuple[str, dict]]:
    """``(field, entry)`` for everything on the sheet that can belong to something. ``field``
    is 'picks' for what the player picked at the predator type."""
    for field in FIELDS:
        for item in _named(data.get(field)):
            yield field, item
    for item in _picks(data):
        yield 'picks', item


# ── Owners ───────────────────────────────────────────────────────────────────

def owner_kind(name: Any) -> str:
    """The kind of owner an entry of this name is, or ''."""
    if is_a(name, RELIABILITY):
        return ''
    if is_a(name, 'Retainers'):
        return 'Retainer'
    return next((kind for kind in (*BACKGROUND_EXTRAS, *PEOPLE) if is_a(name, kind)), '')


def known_loresheets(data: dict) -> dict:
    """The sheet with each loresheet a spend bought (stored as typed) under its catalogue id,
    so the creator's own code can say what it grants. For reading only."""
    from .cc_background_stories import _read_catalog
    from .character_sheet import _identify_loresheet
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


def _grants(data: dict) -> tuple[list[tuple[str, str, int]], dict[int, str]]:
    """``(id, name, level)`` of the backgrounds the sheet holds without an entry for them,
    and, by the ``id()`` of an entry that is itself a loresheet's grant, that grant's id."""
    held = [i for field in ('backgrounds', 'merits') for i in _named(data.get(field))]
    names = {key(i['name']) for i in [*held, *_picks(data)]}
    apart: list[tuple[str, str, int]] = []
    listed: dict[int, str] = {}
    for grant in predator_type_grants(data):
        # The sheet's own entry already includes what the predator type gave.
        if grant.get('type') != 'flaw' and key(grant['name']) not in names:
            apart.append((f'predator:{key(grant["name"])}', grant['name'].strip(), grant['level']))
    try:
        grants = loresheet_grants(known_loresheets(data))
    except (TypeError, ValueError, AttributeError, KeyError):
        grants = []
    for grant in grants:
        # Extra dots, on top of what was bought. An imported sheet lists them as an entry,
        # though: the same name at the same rating is taken to be that entry, until it is
        # given an id. Raising it gives it the grant's (own_id), so it stays the same one.
        if grant.get('kind') != 'background' or not key(grant.get('name')):
            continue
        ident = f'loresheet:{grant.get("loresheet_id")}:{grant.get("dot")}:{key(grant["name"])}'
        itself = next((i for i in held if _uid(i) == ident), None) or next(
            (i for i in held if not _uid(i) and id(i) not in listed and key(i['name']) == key(grant['name'])
             and _int(i.get('level')) == _int(grant.get('level'))), None)
        if itself:
            listed[id(itself)] = ident
        else:
            apart.append((ident, grant['name'].strip(), _int(grant.get('level'))))
    return apart, listed


def owners(data: Any) -> list[Owner]:
    """Everything on the sheet that something can belong to, in sheet order. Those that would
    read the same are numbered: "Haven #1", "Haven #2"."""
    if not isinstance(data, dict):
        return []
    found: list[Owner] = []
    held = [i for field in ('backgrounds', 'merits') for i in _named(data.get(field))]
    names = {key(i['name']) for i in held}
    apart, listed = _grants(data)
    held += [i for i in _picks(data) if i.get('type') != 'flaw' and key(i['name']) not in names]
    for item in held:
        kind = owner_kind(item['name'])
        # The sheet pages list backgrounds under merits too, so one entry can be seen twice.
        if kind and _int(item.get('level')) > 0 and not any(o.item is item for o in found):
            found.append(Owner(_uid(item) or listed.get(id(item), ''), with_detail(item).strip(),
                               item['level'], kind, item))
    for ident, name, level in apart:
        kind = owner_kind(name)
        if kind and level > 0:
            found.append(Owner(ident, name, level, kind, None))
    # Two entries with one id (a copied entry): neither can be told by it.
    ids = [o.id for o in found]
    found = [o._replace(id='') if o.item is not None and ids.count(o.id) > 1 else o for o in found]
    names_ = [key(o.name) for o in found]
    return [o._replace(name=f'{o.name} #{names_[:i + 1].count(names_[i])}')
            if names_.count(names_[i]) > 1 else o for i, o in enumerate(found)]


def required_kind(item: Any) -> str:
    """The kind of background this only exists as part of ('Haven' for a Library), or ''."""
    name = item.get('name') if isinstance(item, dict) else item
    part = next((kind for part, kind in _PARTS.items() if is_a(name, part)), '')
    if part:
        return part
    base = key(name).split(' (')[0]
    if not base or owner_kind(name):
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
    kind = required_kind(item)
    return [o for o in held if (o.kind == kind if kind else o.kind in PEOPLE) and o.item is not item]


# ── Links ────────────────────────────────────────────────────────────────────

def _recorded(item: dict, data: dict) -> Any:
    if 'belongs_to' in item:
        return item['belongs_to']
    creator = data.get('background_owners')
    return creator.get(item['name']) if isinstance(creator, dict) else None


def link_of(item: Any, data: Any, held: list[Owner] | None = None) -> Link:
    """What an entry of the sheet belongs to."""
    if not isinstance(item, dict) or not isinstance(data, dict) or not key(item.get('name')):
        return Link('')
    recorded = _recorded(item, data)
    if recorded == '':
        return Link('')
    needs = required_kind(item)
    if not needs and not isinstance(recorded, str):
        return Link('')
    possible = possible_owners(item, data, held)
    if isinstance(recorded, str):
        for match in ([o for o in possible if o.id == recorded],
                      [o for o in possible if key(o.name) == key(recorded)],
                      # The creator's name for one that has since been numbered or renamed.
                      [o for o in possible if is_a(o.name, recorded)]):
            if len(match) == 1:
                return Link('linked', match[0])
            if match:
                return Link('several')
        if 'belongs_to' in item:
            return Link('lost')
        # The creator keeps a player's answer after the owner is dropped again: no link.
        if not needs:
            return Link('')
    if len(possible) == 1:
        return Link('only', possible[0])
    return Link('several' if possible else '')


def owner_note(item: Any, data: Any) -> str:
    """What a sheet page says after an entry: "on Haven #2", "with Retainer (Bob)", or ''.
    A background numbered to tell it from another says its own number first: "#2"."""
    held = owners(data)
    link = link_of(item, data, held)
    itself = next((o for o in held if o.item is item), None)
    number = re.search(r'#\d+$', itself.name) if itself and itself.name != with_detail(item).strip() else None
    if link.owner:
        note = f'{"on" if link.owner.kind in BACKGROUND_EXTRAS else "with"} {link.owner.name}'
    else:
        note = {'several': f'which {required_kind(item) or "background"}? not recorded',
                'lost': 'what this belonged to is no longer on the sheet'}.get(link.state, '')
    return ', '.join(part for part in (number and number[0], note) if part)


def merits_and_backgrounds(data: dict) -> list:
    """What the sheet pages list together: the creator keeps backgrounds apart from merits."""
    both = [i for field in ('merits', 'backgrounds') for i in _list(data.get(field)) if isinstance(i, dict)]
    # A sheet is client-authored: a level that is no number shows as no dots.
    return [i if _int(i.get('level')) == i.get('level') else {**i, 'level': 0} for i in both]


def _with_id(owner: Owner) -> str:
    """The owner's id, given to its entry now if it has none."""
    if owner.item is None:
        return owner.id
    if not owner.id or _uid(owner.item) != owner.id:
        owner.item['uid'] = owner.id or uuid.uuid4().hex[:12]
    return owner.item['uid']


def own_id(data: dict, item: dict) -> None:
    """Before its rating changes, give an entry the id of the grant it is told from by it."""
    itself = next((o for o in owners(data) if o.item is item), None)
    if itself and itself.id:
        _with_id(itself)


def id_for_new(data: dict, name: str) -> str:
    """The id an entry about to be added needs, or ''. It takes the place of a background of
    its name that the predator type gave, so it takes over that one's id, and with it what is
    linked to it. A loresheet's stays apart, so the new one gets an id of its own."""
    granted = [o.id for o in owners(data) if o.item is None and o.id.endswith(f':{key(name)}')]
    if not granted:
        return ''
    return next((i for i in granted if i.startswith('predator:')), uuid.uuid4().hex[:12])


def creator_says_whose(data: dict, name: str) -> bool:
    """Whether the creator holds an answer under this name, for an entry already there."""
    creator = data.get('background_owners')
    return isinstance(creator, dict) and bool(creator.get(name))


def set_owner(item: dict, owner: Owner | None) -> None:
    """Record what an entry belongs to; None says the character's own."""
    item['belongs_to'] = _with_id(owner) if owner else ''


def record_links(data: dict) -> None:
    """Write down every link that was worked out or held by name, before another possible
    owner joins the sheet and makes it ambiguous."""
    held = owners(data)
    found = [(item, link_of(item, data, held).owner) for _field, item in entries(data)]
    link_all([(item, owner) for item, owner in found if owner])


def link_all(links: list[tuple[dict, Owner | None]]) -> None:
    """set_owner for several entries, whose owners were read before any was linked."""
    given: dict[int, str] = {}
    for item, owner in links:
        if owner and owner.item is not None:
            if id(owner.item) not in given:
                given[id(owner.item)] = _with_id(owner)
            owner = owner._replace(id=given[id(owner.item)])
        set_owner(item, owner)


def in_a_circle(data: dict) -> bool:
    """Whether something belongs, through others, to itself."""
    held = owners(data)
    for start in held:
        seen, item = [], start.item
        while item is not None:
            if any(item is s for s in seen):
                return True
            seen.append(item)
            owner = link_of(item, data, held).owner
            item = owner.item if owner else None
    return False


# ── Spends ───────────────────────────────────────────────────────────────────

def spend_owner_text(power_name: Any) -> str:
    """What an advantage spend's power_name says it is for ("Haven #2"), or ''."""
    return _spend_owner_parts(power_name)[0]


def _spend_owner_parts(power_name: Any) -> tuple[str, str]:
    """``(name, tag)`` from a spend's power_name; the tag is '' where it carries none."""
    text = power_name.strip() if isinstance(power_name, str) else ''
    if not text.startswith(SPEND_PREFIX):
        return '', ''
    text = text[len(SPEND_PREFIX):].strip()
    tagged = re.fullmatch(r'(.+) \[([0-9a-f]{8})\]', text)
    return (tagged[1], tagged[2]) if tagged else (text, '')


def _tag(ident: str) -> str:
    return hashlib.sha256(ident.encode('utf-8', 'replace')).hexdigest()[:8]


def same_spend_owner(trait_name: str, one: Any, other: Any) -> bool:
    """Whether two advantage spends for one trait may be for the same owner's."""
    (name, tag), (name2, tag2) = _spend_owner_parts(one), _spend_owner_parts(other)
    if tag and tag2:
        return tag == tag2
    if name and name2:
        return key(name) == key(name2)
    # One does not say. A Library is always some Haven's; other things are the character's own.
    return name == name2 or bool(required_kind(trait_name))


def spend_owner(data: dict, trait_name: str, power_name: Any) -> Owner | None:
    """The owner an advantage spend names, if it is on the sheet and can own the item."""
    name, tag = _spend_owner_parts(power_name)
    match = [o for o in possible_owners(trait_name, data)
             if (o.id and _tag(o.id) == tag if tag else key(o.name) == key(name))] if name else []
    return match[0] if len(match) == 1 else None


def spend_owner_problem(data: dict, trait_name: str, power_name: Any) -> str:
    """Why an advantage spend's owner cannot be used, or ''."""
    wanted = spend_owner_text(power_name)
    if not wanted or spend_owner(data, trait_name, power_name):
        return ''
    return f'{trait_name} was to belong to {wanted}, which is not on the sheet now, or was imported again since'


def owners_mark(held: list[Owner]) -> str:
    """Changes when the choices a page offered do."""
    return _tag('|'.join(o.label for o in held))


def spend_owner_choice(data: Any, trait_name: str, chosen: str, seen: str = '') -> tuple[str, str]:
    """``(power_name, problem)`` for the owner a player picked on the spend form ('' for none).
    ``seen`` is the page's owners_mark. May give the owner its ``uid`` in `data`."""
    if not isinstance(data, dict):
        return '', ''
    chosen = ' '.join((chosen or '').split())
    if chosen and seen and seen != owners_mark(owners(data)):
        return '', 'Your sheet changed since you opened the page. Pick again; nothing was submitted.'
    if chosen:
        problem = spend_owner_problem(data, trait_name, SPEND_PREFIX + chosen)
        if problem:
            return '', f'{problem}. Pick again; nothing was submitted.'
        owner = spend_owner(data, trait_name, SPEND_PREFIX + chosen)
    else:
        possible = possible_owners(trait_name, data) if required_kind(trait_name) else []
        if len(possible) > 1:
            return '', f'Choose which {required_kind(trait_name)} this {trait_name} belongs to.'
        # The one it can be: said now, in case there are two by the time it is approved.
        owner = possible[0] if possible else None
    if not owner:
        return '', ''
    # Cut to the column's 100 characters: the tag is what finds it.
    return f'{SPEND_PREFIX}{owner.name[:80].strip()} [{_tag(_with_id(owner))}]', ''


def spend_entries(data: dict, trait_name: str, power_name: Any, named: list[dict]) -> list[dict]:
    """Of the entries that have the spend's name, those that are the one it buys.

    With an owner named, those that belong to it; one whose owner is not recorded is not
    taken to be, and one that belonged to an owner now gone still is that owner's. Without one, what belongs to a Mawla, Retainer or Ally is not the
    character's own and is left out.
    """
    held = owners(data)
    owner, (says, tag) = spend_owner(data, trait_name, power_name), _spend_owner_parts(power_name)
    out = []
    for item in named:
        link = link_of(item, data, held)
        if owner:
            fits = owner.is_(link.owner)
        elif says:
            recorded = item.get('belongs_to')
            fits = isinstance(recorded, str) and bool(tag) and _tag(recorded) == tag
        else:
            fits = link.owner is None or link.owner.kind not in PEOPLE or bool(required_kind(item))
        if fits:
            out.append(item)
    return out


def spend_form_data(data: Any) -> dict:
    """What the spend form's script needs to offer "Belongs to" and prefill the dots."""
    if not isinstance(data, dict):
        return {'mark': '', 'owners': [], 'parts': {}, 'entries': []}
    held = owners(data)
    parts = {key(extra): parent for parent, extras in BACKGROUND_EXTRAS.items() for extra in extras}
    parts.update({key(name): kind for name, kind in _PARTS.items()})
    listed = []
    for field, item in entries(data):
        if field in ('backgrounds', 'merits'):
            owner = link_of(item, data, held).owner
            listed.append({'name': key(item['name']), 'level': _int(item.get('level')),
                           'owner': owner.name if owner else '',
                           'own': not owner or owner.kind not in PEOPLE or bool(required_kind(item))})
    return {'mark': owners_mark(held),
            'owners': [{'name': o.name, 'label': o.label, 'kind': o.kind, 'person': o.kind in PEOPLE}
                       for o in held], 'parts': parts, 'entries': listed}


# ── The staff form ───────────────────────────────────────────────────────────

_OWN_VALUE, _OPEN_VALUE = 'own', 'open'


def owner_rows(data: Any) -> list[dict]:
    """A row for every entry that belongs to something or could: ``{place, label, options,
    value, open}``. ``options`` are (value, text), an owner's value being its place in
    owners(); ``open`` says what is not settled."""
    if not isinstance(data, dict):
        return []
    data = scrub_unencodable_text(data)     # for display; places stay the same
    held = owners(data)
    rows = []
    for place, (field, item) in enumerate(entries(data)):
        link, possible = link_of(item, data, held), possible_owners(item, data, held)
        if 'loresheet_id' in item or not (possible or link.state == 'lost'):
            continue
        needs = required_kind(item)
        options = [(str(i), o.label) for i, o in enumerate(held) if any(o.is_(p) for p in possible)]
        value = next((v for v, _text in options if held[int(v)].is_(link.owner)), _OWN_VALUE)
        if link.state in ('several', 'lost'):
            value = _OPEN_VALUE
            options.insert(0, (_OPEN_VALUE, 'Not recorded'))
        options.append((_OWN_VALUE, f'No {needs}' if needs else 'The character'))
        level = _int(item.get('level'))
        itself = next((o.label for o in held if o.item is item), '')    # numbered as in the options
        rows.append({
            'place': place, 'value': value, 'options': options,
            'label': (itself or with_detail(item) + (f' ({level} dot{"" if level == 1 else "s"})' if level else ''))
                     + (' (flaw)' if item.get('type') == 'flaw' or field == 'flaws' else ''),
            'open': {'several': f'Which {needs or "one"}?',
                     'lost': 'What it belonged to is no longer on the sheet.'}.get(link.state, '')})
    return rows


def apply_owner_form(data: dict, form: Any) -> tuple[str, list[str]]:
    """Record the owners staff posted, in place: ``(problem, changes)``, a line per entry
    changed. With a problem, `data` must not be saved."""
    held, items = owners(data), [item for _field, item in entries(data)]
    links, changes = [], []
    for row in owner_rows(data):
        posted = form.get(f'owner-{row["place"]}', row['value'])
        texts = dict(row['options'])
        if posted not in texts:
            return 'That choice is not on the list.', []
        if posted == row['value']:
            continue
        links.append((items[row['place']], held[int(posted)] if posted.isdigit() else None))
        changes.append(f'{row["label"]}: {texts[row["value"]]} -> {texts[posted]}')
    if links:
        # So a worked-out link to an owner stays what the page showed.
        record_links(data)
        link_all([(item, next((o for o in owners(data) if owner and o.is_(owner)), None))
                  for item, owner in links])
        if in_a_circle(data):
            return 'Two of these would belong to each other.', []
    return '', changes
