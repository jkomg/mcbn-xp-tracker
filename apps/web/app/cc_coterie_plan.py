"""The optional coterie pick a player makes at character creation (#395, #429).

A player may say which coterie they plan to join, say they plan to form a new one
(and what they would call it), or say nothing. The pick is a note for staff: it is
stored in the draft's character_data under ``coterie_plan`` and shown on the draft
review page. Nothing acts on it. Approval creates no CoterieMember row, moves no
dots and donates no background; staff link the membership themselves.

It never blocks a save or a submit, so a malformed value is normalised (or dropped)
rather than refused. Only ``mode``, ``name`` and ``note`` are ever kept: a coterie
id, or any other key a client sends, is discarded, because the name is free text
that staff match by eye and nothing here may be mistaken for a link.
"""
from __future__ import annotations

import unicodedata
from typing import Any

FIELD = 'coterie_plan'
MODES = ('join', 'form', 'none')
NAME_MAX = 80
NOTE_MAX = 300


def _clean(raw: Any, limit: int) -> str:
    """One line of text: control and format characters removed, whitespace tidied, capped."""
    if not isinstance(raw, str):
        return ''
    out = []
    for ch in raw:
        category = unicodedata.category(ch)
        if category[0] == 'Z' or ch in '\n\r\t':
            out.append(' ')
        elif category[0] != 'C':
            out.append(ch)
    return ' '.join(''.join(out).split())[:limit].strip()


def normalise_pick(raw: Any) -> dict[str, str] | None:
    """The pick as it should be stored, or None when there is nothing to keep.

    None for anything that is not a dict, a mode outside MODES, or a join/form pick
    with no name. 'none' keeps no name or note.
    """
    if not isinstance(raw, dict):
        return None
    mode = raw.get('mode')
    if not isinstance(mode, str) or mode not in MODES:
        return None
    if mode == 'none':
        return {'mode': 'none', 'name': '', 'note': ''}
    name = _clean(raw.get('name'), NAME_MAX)
    if not name:
        return None
    return {'mode': mode, 'name': name,
            'note': _clean(raw.get('note'), NOTE_MAX)}


def sanitise_character_data(char_data: Any) -> Any:
    """char_data with its coterie pick normalised (a copy when it changes anything).

    A missing pick is left missing; an unusable one is removed. Anything that is not
    a dict is returned as it came, since other checks own that.
    """
    if not isinstance(char_data, dict) or FIELD not in char_data:
        return char_data
    out = dict(char_data)
    pick = normalise_pick(char_data[FIELD])
    if pick is None:
        del out[FIELD]
    else:
        out[FIELD] = pick
    return out


def review_pick(char_data: Any) -> dict[str, str] | None:
    """What the staff review page shows, read defensively from the stored sheet."""
    if not isinstance(char_data, dict):
        return None
    return normalise_pick(char_data.get(FIELD))
