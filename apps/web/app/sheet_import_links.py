"""Nicknames, links and other answers a re-imported sheet would lose.

A Realm of Darkness export has names and ratings only. What the living sheet records beside
them (background_owners: nicknames, what belongs to what, coterie assets, contingent
advantages; and Mystic of the Void's powers) is copied onto the import's entries when it is
certain which entry is which. Where it is not, nothing is guessed: staff are told, and set it
on Edit Sheet.
"""
from __future__ import annotations

import copy
import json
import logging
from typing import Any

from .background_owners import (ATTACHED, DISASSOCIATED, LOST, _int, _named, key, link_of,
                                owner_note, settle)

logger = logging.getLogger(__name__)

_ON_ENTRY = ('nickname', 'uid', 'belongs_to', 'coterie', 'powers', 'powers_before')
_ON_SHEET = ('background_nicknames', 'background_owners', 'coterie_assets', ATTACHED, LOST)
# An export may list a background among the merits or the other way round; never a flaw.
_GROUPS = (('backgrounds', 'merits'), ('flaws',))


def _pairs(old: dict, new: dict) -> tuple[list[tuple[dict, dict]], list[dict]]:
    """``([(living entry, imported entry)], living entries with no certain counterpart)``."""
    pairs, left = [], []
    for fields in _GROUPS:
        def named(data, wanted, fields=fields):
            return [i for f in fields for i in _named(data.get(f)) if key(i['name']) == wanted]
        for name in dict.fromkeys(key(i['name']) for f in fields for i in _named(old.get(f))):
            before, after = named(old, name), named(new, name)
            # The same rating tells two of one name apart; then the last one of each is left.
            for item in list(before):
                same = [i for i in after if _int(i.get('level')) == _int(item.get('level'))]
                if len(same) == 1 and sum(_int(i.get('level')) == _int(item.get('level')) for i in before) == 1:
                    pairs.append((item, same[0]))
                    before.remove(item)
                    after.remove(same[0])
            if len(before) == len(after) == 1:
                pairs.append((before[0], after[0]))
                before = []
            left += before
    return pairs, left


def _said(item: dict, data: dict) -> str:
    note = owner_note(item, data)
    return f'{item["name"]} {_int(item.get("level"))}{" " if note.startswith("(") else ", "}{note}'


def _carry(old: dict, new: dict) -> list[str]:
    settle(old)
    for field in _ON_SHEET:
        if old.get(field) and not new.get(field):
            new[field] = copy.deepcopy(old[field])
    pairs, left = _pairs(old, new)
    for was, now in pairs:
        for field in _ON_ENTRY:
            now.pop(field, None)
            if field in was:
                now[field] = copy.deepcopy(was[field])
    lost = [_said(item, old) for item in left if any(f in item for f in _ON_ENTRY) and owner_note(item, old)]
    for was, now in [*pairs, *((i, i) for i in _named(new.get(ATTACHED)))]:
        if now.get('belongs_to') in (None, '', DISASSOCIATED) or link_of(now, new).owner:
            continue
        # What it belonged to is not on the import under its id. Something its predator type
        # gave has no entry of its own to carry one, so that is worked out again. Anything else
        # keeps the record, which the sheet shows as lost, rather than pass to another.
        owner = link_of(was, old).owner
        if owner and not owner.items:
            del now['belongs_to']
        if not link_of(now, new).owner:
            lost.append(_said(was, old))
    return lost


def carry_links(living: Any, imported: Any) -> list[str]:
    """Copy onto ``imported``, in place, what ``living`` (a sheet or its JSON) records beside
    its entries. Returns what could not be carried over, in words for staff.

    Repeating it with a later living sheet brings the import up to date with that one. Damage
    in either sheet changes nothing: an import is never refused over this.
    """
    try:
        old = json.loads(living) if isinstance(living, str) else copy.deepcopy(living)
        if not isinstance(old, dict) or not isinstance(imported, dict):
            return []
        new = copy.deepcopy(imported)
        lost = _carry(old, new)
    except Exception:
        logger.warning('links not carried over to an imported sheet', exc_info=True)
        return ['Nicknames and links could not be read, so none were carried over.'] if living else []
    imported.clear()
    imported.update(new)
    return lost


def links_not_carried(living: Any, imported: Any) -> list[str]:
    """The same answer for a page, changing nothing."""
    return carry_links(living, copy.deepcopy(imported))
