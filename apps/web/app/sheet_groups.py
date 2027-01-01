"""The advantages of a sheet in the order its pages show them: what belongs together stays
together, under what it belongs to or came from (issue #264).

``advantage_groups`` returns sections, each ``{'title', 'rows'}``; a row is ``{'label', 'note',
'dots', 'depth', 'flaw', 'kind'}``, and its ``depth`` says how far under the row above it goes.
For display only: nothing here is saved, and nothing is decided about what belongs to what
(background_owners.py does that).
"""
from __future__ import annotations

from typing import Any

from .background_owners import (
    ALLIES, ATTACHED, KINDS, Owner, entries, key, known_loresheets, link_of, loresheet_ids, merit_loresheet,
    owner_note, owners, sources, split_name, _grants, _int, _list, _uid,
)
from .cc_background_stories import loresheet_grants
from .cc_merit_detail import with_detail

_KIND_ORDER = {kind: n for n, kind in enumerate(KINDS)}


def _row(label: str, dots: int, *, note: str = '', depth: int = 0, flaw: bool = False, kind: str = '') -> dict:
    return {'label': label, 'note': note, 'dots': max(0, dots), 'depth': depth, 'flaw': flaw, 'kind': kind}


def advantage_groups(data: Any, coterie: Any = None) -> list[dict]:
    """``data`` is the sheet as a page shows it; ``coterie`` the character's active Coterie."""
    if not isinstance(data, dict):
        return []
    held, others = owners(data), sources(data)
    everyone = [*held, *others]
    items = list(entries(data))

    links = {id(item): link_of(item, data, everyone).owner for _field, item in items}
    shown: set[int] = set()

    def entry_row(field: str, item: dict, depth: int) -> dict:
        shown.add(id(item))
        return _row(with_detail(item), _int(item.get('level')), depth=depth,
                    note=owner_note(item, data, nested=bool(links.get(id(item))) and depth > 0),
                    flaw=field == 'flaws' or item.get('type') == 'flaw',
                    kind='pick' if field == 'picks' else 'attached' if field == ATTACHED else 'entry')

    def under(owner: Owner, depth: int) -> list[dict]:
        """What belongs to it: merits and backgrounds first, then flaws."""
        rows = [entry_row(field, item, depth) for field, item in items
                if id(item) not in shown and owner.is_(links[id(item)])]
        return sorted(rows, key=lambda row: row['flaw'])

    def main_rows(owner: Owner, depth: int = 0) -> list[dict]:
        parts = [(field, item) for field, item in items if owner.holds(item)]
        if parts and all(id(item) in shown for _field, item in parts):
            return []
        if owner.kind == ALLIES and not (len(parts) == 1 and split_name(parts[0][1]['name'])[1] == ALLIES):
            # Its two halves, under the Ally they make up.
            rows = [_row(owner.name, 0, depth=depth, kind='heading')]
            rows += [entry_row(field, item, depth + 1) for field, item in parts]
            if not parts:
                rows = [_row(owner.name, _first_number(owner.dots), depth=depth, kind='granted')]
        elif parts:
            rows = [entry_row(field, item, depth) for field, item in parts]
        else:
            rows = [_row(owner.name, _first_number(owner.dots), depth=depth, kind='granted',
                         note='from the predator type' if owner.id.startswith('predator:') else '')]
        return rows + under(owner, depth + 1)

    sections = []
    loresheets, placed = _loresheet_rows(data, held, others, items, links, shown, main_rows, entry_row, under)
    mains: list[dict] = []
    for owner in sorted(held, key=lambda o: _KIND_ORDER[o.kind]):
        if not any(owner.is_(o) for o in placed):
            mains += main_rows(owner)
    for owner in others:
        if owner.items and any(owner.is_(o) for o in links.values()):
            item = owner.items[0]
            if id(item) not in shown:
                field = next(f for f, i in items if i is item)
                mains += [entry_row(field, item, 0), *under(owner, 1)]
    rest = {name: [entry_row(field, item, 0) for field, item in items
                   if id(item) not in shown and field in fields]
            for name, fields in (('merits', ('backgrounds', 'merits')), ('flaws', ('flaws',)),
                                 ('picks', ('picks',)), ('attached', (ATTACHED,)))}
    sections.append({'title': 'Merits & Backgrounds', 'rows': mains + rest['merits']})
    sections.append({'title': 'Loresheets', 'rows': loresheets})
    sections.append({'title': 'Flaws', 'rows': rest['flaws']})
    sections.append({'title': 'Predator Type Picks', 'rows': rest['picks']})
    sections.append({'title': 'Contingent, source not recorded', 'rows': rest['attached']})
    if coterie is not None:
        sections.append({'title': f'Coterie: {coterie.name}', 'rows': _coterie_rows(coterie)})
    return [s for s in sections if s['rows']]


def _first_number(text: str) -> int:
    return next((int(word) for word in text.split() if word.isdigit()), 0)


def _loresheet_rows(data, held, others, items, links, shown, main_rows, entry_row, under) -> tuple[list[dict], list[Owner]]:
    """Each loresheet's dots with what they gave beneath, and the main advantages put there."""
    from .cc_loresheet_effects import purchase_label
    # Each dot held: (loresheet id, dot, what shows it). A Freebies dot is kept as a merit.
    dots = [(str(k.get('loresheet_id') or ''), k.get('dot'), p) for p, k in zip(
        _list(data.get('loresheet_purchases')), _list(known_loresheets(data).get('loresheet_purchases')))
        if isinstance(p, dict) and isinstance(k, dict)]
    merits = {id(i): merit_loresheet(i) for f, i in items if f in ('backgrounds', 'merits')}
    dots += [(*merits[id(i)], (f, i)) for f, i in items if merits.get(id(i))]
    # A dot stored twice is held once: a merit keeps its row, a purchase gives way to it.
    kept = [d[:2] for d in dots if isinstance(d[2], tuple)]
    dots = [d for n, d in enumerate(dots)
            if isinstance(d[2], tuple) or d[:2] not in kept + [e[:2] for e in dots[:n]]]
    try:
        grants = loresheet_ids(loresheet_grants(known_loresheets(data)))
    except (TypeError, ValueError, AttributeError, KeyError):
        grants = []
    listed = _grants(data)[1]
    rows, placed, told = [], [], set()
    for name in dict.fromkeys(ident for ident, _d, _h in dots):
        for _ident, dot, holder in sorted((d for d in dots if d[0] == name), key=lambda d: _int(d[1])):
            rows.append(entry_row(*holder, 0) if isinstance(holder, tuple) else
                        _row(purchase_label(holder), _int(dot), kind='loresheet'))
            for ident, grant in grants:
                if grant['kind'] not in ('background', 'merit', 'flaw') or (
                        grant.get('loresheet_id'), grant.get('dot')) != (name, dot):
                    continue
                if ident in _list(data.get('lost_grants')):
                    continue
                owner = next((o for o in held if o.id == ident), None)
                if owner:
                    placed.append(owner)
                    rows += main_rows(owner, 1)
                    continue
                # Staff add what a bought dot gives by hand: that entry is this one.
                fields = ('flaws',) if grant['kind'] == 'flaw' else ('backgrounds', 'merits')
                same = [(f, i) for f, i in items if f in fields and key(i['name']) == key(grant['name'])
                        and _int(i.get('level')) == _int(grant.get('level'))
                        and (not _uid(i) or listed.get(id(i)) == ident)]
                entry = next(((f, i) for f, i in same if id(i) not in shown and not links[id(i)]), None)
                # Listed already, under the Mask (say) this loresheet gave with it.
                under_it = next((i for _f, i in same if id(i) in shown and id(i) not in told and links[id(i)]
                                 and any(links[id(i)].is_(o) for o in placed)), None)
                if not entry and under_it:
                    told.add(id(under_it))
                    continue
                rows.append(entry_row(*entry, 1) if entry else _row(
                    grant['name'], _int(grant.get('level')), depth=1, flaw=grant['kind'] == 'flaw', kind='granted'))
        source = next((o for o in others if o.id == f'loresheet:{name}'), None)
        if source:
            rows += under(source, 1)
    return rows, placed


def _coterie_rows(coterie: Any) -> list[dict]:
    """The coterie's own: its domain, then its merits and backgrounds, then its flaws."""
    rows = [_row(name, int(getattr(coterie, field) or 0), kind='coterie')
            for name, field in (('Chasse', 'chasse'), ('Lien', 'lien'), ('Portillon', 'portillon'))]
    for advantage in sorted(coterie.advantages, key=lambda a: (a.advantage_type == 'flaw', a.id)):
        rows.append(_row(advantage.name, advantage.dots or 0, flaw=advantage.advantage_type == 'flaw', kind='coterie'))
    return rows
