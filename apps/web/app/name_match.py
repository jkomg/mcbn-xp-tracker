"""The one way the app matches a character name (#602).

SQLite's and libsql's lower() fold ASCII letters only, so `lower('Éva')` is still 'Éva'
while Python's `'Éva'.lower()` is 'éva'. A query written `func.lower(col) == name.lower()`
therefore missed any row whose stored name has a non-ASCII capital: the XP totals read 0
for it, a sheet patch found no draft, a rename left its ledger behind. SQL cannot do
this comparison (no Unicode lower() on either backend, and Turso is reached over HTTP
so no function can be registered), so the comparison is made here, in Python, and the
database is only asked for exact values:

1. read the distinct stored values of the column (a few hundred names at most);
2. keep those whose `name_key` equals the wanted name's key;
3. query `column IN (those exact values)`.

The result cannot miss a row, whatever the capital or the Unicode form (NFC/NFD).

Two characters can share a key ('Éva' and 'éva' are different rows to the database's
binary-unique index). Then a bare 'ÉVA' does not say which is meant: it matches
nothing (and a warning is logged), while the exact spelling of one of them still
finds that one, and only the rows spelt exactly that way. A lookup never picks one of
two characters on its own.
"""
from __future__ import annotations

import logging
import unicodedata

from sqlalchemy import false

from app.db import DbCharacter, db

logger = logging.getLogger(__name__)


def name_key(value) -> str:
    """NFKC, casefolded, stripped: the key two spellings of a name are compared by.

    Not SQL lower() (ASCII only), and not str.lower() (which leaves 'ß' and 'ς' apart
    from 'ss' and 'σ'); casefold() is Python's caseless-matching fold.
    """
    return unicodedata.normalize('NFKC', str(value or '')).casefold().strip()


def _distinct_values(column) -> list[str]:
    return [v for (v,) in db.session.query(column).distinct().all() if isinstance(v, str)]


def roster_names() -> list[str]:
    """Every roster character name, one query. Pass it to `name_matches(roster=...)` when
    several lookups of one name run together, so each does not read the roster again."""
    return _distinct_values(DbCharacter.character_name)


def _character_spellings(key: str, wanted: str, roster: list[str]) -> list[str] | None:
    """The roster spellings of `key`, narrowed to the exact one when two roster
    characters share the key. None means no restriction applies (zero or one
    character has the key), [] means the name is ambiguous."""
    same = sorted(n for n in roster if name_key(n) == key)
    if len(same) < 2:
        return None
    exact = [n for n in same if n == wanted.strip()]
    if not exact:
        logger.warning('Ambiguous character name %r: %d roster characters share it (%s); '
                       'matching none', wanted, len(same), ', '.join(repr(n) for n in same))
    return exact


def stored_spellings(column, name, *, characters: bool = True, roster: list[str] | None = None) -> list[str]:
    """Every distinct value of `column` that is `name` by `name_key`, sorted.

    `characters=True` applies the ambiguity rule for character names (module
    docstring); pass False for a column that holds something else (a coterie name).
    `roster` is `roster_names()` when the caller already has it.
    """
    key = name_key(name)
    if not key:
        return []
    if roster is None and (characters or column is DbCharacter.character_name):
        roster = roster_names()
    if column is DbCharacter.character_name:
        values = sorted({n for n in roster if name_key(n) == key})
    else:
        values = sorted(v for v in _distinct_values(column) if name_key(v) == key)
    if not values or not characters:
        return values
    allowed = _character_spellings(key, str(name), roster)
    if allowed is None:
        return values
    return [v for v in values if v in allowed]


def name_matches(column, name, *, characters: bool = True, roster: list[str] | None = None):
    """A SQL clause: `column` holds `name`, however it is capitalised.

    Drop-in for `func.lower(column) == name.lower()`. It reads the column's distinct
    values first (one extra query), so call it where a session is open.
    """
    spellings = stored_spellings(column, name, characters=characters, roster=roster)
    return column.in_(spellings) if spellings else false()


def ambiguous_character_names(name) -> list[str]:
    """The roster names that share `name`'s key when no one of them is spelt exactly
    like `name`: the case in which a lookup matched none of them and a caller about to
    create or link a character must refuse instead of treating the name as new."""
    key = name_key(name)
    if not key:
        return []
    same = sorted(n for n in roster_names() if name_key(n) == key)
    if len(same) < 2 or str(name).strip() in same:
        return []
    return same


def pick_by_name(rows, name, get) -> object | None:
    """The one row of `rows` whose `get(row)` is `name`, or None.

    The row spelt exactly like `name` wins; otherwise a lone key match; two or more
    key matches and no exact one is ambiguous and gives None.
    """
    key = name_key(name)
    if not key:
        return None
    found = [r for r in rows if name_key(get(r)) == key]
    exact = [r for r in found if get(r) == str(name).strip()]
    if len(exact) == 1:
        return exact[0]
    if len(found) == 1:
        return found[0]
    if found:
        logger.warning('Ambiguous name %r: %d rows match; matching none', name, len(found))
    return None


def assign_names(character_names, stored_names) -> dict[str, list[str]]:
    """For each roster name, the stored spellings that are that character.

    A character no other shares a key with owns every spelling with its key; one that
    shares a key with another owns only the spelling that is exactly its own. A stored
    name that belongs to no character is left out. Used by the aggregate readers
    (the dashboard), the same rule `stored_spellings` applies to one name.
    """
    characters = list(character_names)
    count: dict[str, int] = {}
    for n in characters:
        count[name_key(n)] = count.get(name_key(n), 0) + 1
    by_key: dict[str, list[str]] = {}
    for s in stored_names:
        by_key.setdefault(name_key(s), []).append(s)
    out: dict[str, list[str]] = {}
    for n in characters:
        k = name_key(n)
        if count[k] == 1:
            out[n] = sorted(by_key.get(k, []))
        else:
            out[n] = [s for s in by_key.get(k, []) if s == n]
    return out
