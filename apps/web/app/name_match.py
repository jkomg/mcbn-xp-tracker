"""The one way the app matches a character name (#602).

SQLite's and libsql's lower() fold ASCII letters only, so `lower('Éva')` is still 'Éva'
while Python's `'Éva'.lower()` is 'éva'. A query written `func.lower(col) == name.lower()`
therefore missed any row whose stored name has a non-ASCII capital: the XP totals read 0
for it, a sheet patch found no draft, a rename left its ledger behind. SQL cannot do
this comparison (no Unicode lower() on either backend, and Turso is reached over HTTP
so no function can be registered), so the comparison is made here, in Python, and the
database is only asked for exact values:

1. read the candidate stored values of the column, in one statement with the roster
   candidates: the values SQL can already say may be the name (`name_candidates`: for a
   plain-ASCII name, `lower(trim(col))` equals its key, plus every value holding a
   character outside printable ASCII, which SQL cannot judge);
2. keep those whose `name_key` equals the wanted name's key (this decides, in Python);
3. query `column IN (those exact values)`.

The result cannot miss a row, whatever the capital or the Unicode form (NFC/NFD):
every value is either printable ASCII, whose key SQL computes exactly, or caught by the
non-ASCII test and judged here.

Two characters can share a key ('Éva' and 'éva' are different rows to the database's
binary-unique index, as are 'Eva' and 'Eva\t'). Then a spelling that is not exactly
one of theirs, byte for byte, does not say which is meant: it matches nothing (and a
warning is logged), while the exact spelling of one of them finds that one, and only
the rows spelt exactly that way. A lookup never picks one of two characters on its
own, and a creation or rename treats such a name as taken (`name_is_taken`): None from
`find_character` must never be read as "free".
"""
from __future__ import annotations

import logging
import unicodedata

from sqlalchemy import false, func, literal, or_, select, true, union_all

from app.db import DbCharacter, db

logger = logging.getLogger(__name__)


def name_key(value) -> str:
    """NFKC, casefolded, stripped: the key two spellings of a name are compared by.

    Not SQL lower() (ASCII only), and not str.lower() (which leaves 'ß' and 'ς' apart
    from 'ss' and 'σ'); casefold() is Python's caseless-matching fold.
    """
    return unicodedata.normalize('NFKC', str(value or '')).casefold().strip()


# SQLite/libsql: a value holding any character outside printable ASCII.
_NON_PRINTABLE_ASCII = '*[^ -~]*'


def name_candidates(column, name):
    """A SQL clause true for every row of `column` that could be `name` by `name_key`.

    A superset, never a miss, and the reason the scans below stay small. For a name
    whose key is printable ASCII, a stored value is `name` either because it is itself
    printable ASCII (then its key is `lower(trim(value))`, which SQL computes exactly)
    or because it holds a character outside printable ASCII (a capital 'É', the Kelvin
    sign, a decomposed accent, a tab; the GLOB catches every such value, and Python
    then decides). A name whose key is not plain ASCII gets every row.
    """
    key = name_key(name)
    if key.isascii() and key.isprintable():
        return or_(func.lower(func.trim(column)) == key, column.op('GLOB')(_NON_PRINTABLE_ASCII))
    return true()


def _read_values(column, name, with_roster: bool):
    """(distinct candidate values of `column`, candidate roster names) in one statement."""
    is_roster = column is DbCharacter.character_name
    if is_roster:
        stmt = select(literal('r').label('k'), DbCharacter.character_name.label('n')).where(
            name_candidates(DbCharacter.character_name, name)).distinct()
    else:
        stmt = select(literal('c').label('k'), column.label('n')).where(
            name_candidates(column, name)).distinct()
        if with_roster:
            stmt = union_all(
                select(literal('r').label('k'), DbCharacter.character_name.label('n')).where(
                    name_candidates(DbCharacter.character_name, name)).distinct(),
                stmt)
    rows = [(k, n) for k, n in db.session.execute(stmt).all() if isinstance(n, str)]
    roster = [n for k, n in rows if k == 'r']
    return ([n for k, n in rows if k == 'c'] if not is_roster else roster), roster


def roster_names() -> list[str]:
    """Every roster character name, one query."""
    return [n for (n,) in db.session.query(DbCharacter.character_name).all() if isinstance(n, str)]


def _character_spellings(key: str, wanted: str, roster: list[str]) -> list[str] | None:
    """The roster spellings of `key`, narrowed to the exact one when two roster
    characters share the key. None means no restriction applies (zero or one
    character has the key), [] means the name is ambiguous."""
    same = sorted(n for n in roster if name_key(n) == key)
    if len(same) < 2:
        return None
    exact = [n for n in same if n == wanted]  # byte for byte first, then tolerance
    if not exact:
        logger.warning('Ambiguous character name %r: %d roster characters share it (%s); '
                       'matching none', wanted, len(same), ', '.join(repr(n) for n in same))
    return exact


def stored_spellings(column, name, *, characters: bool = True, roster: list[str] | None = None) -> list[str]:
    """Every distinct value of `column` that is `name` by `name_key`, sorted.

    One query (the roster candidates ride along in the same statement). `characters=True`
    applies the ambiguity rule for character names (module docstring); pass False for a
    column that holds something else (a coterie name). `roster` is a list of roster
    names the caller already has (candidates for this name are enough).
    """
    key = name_key(name)
    if not key:
        return []
    need_roster = characters and roster is None
    column_values, found_roster = _read_values(column, name, need_roster)
    if roster is None:
        roster = found_roster
    values = sorted({v for v in column_values if name_key(v) == key})
    if not values or not characters:
        return values
    allowed = _character_spellings(key, name, roster)
    if allowed is None:
        return values
    return [v for v in values if v in allowed]


def name_matches(column, name, *, characters: bool = True, roster: list[str] | None = None):
    """A SQL clause: `column` holds `name`, however it is capitalised.

    Drop-in for `func.lower(column) == name.lower()`. It reads the column's candidate
    values first (one extra query), so call it where a session is open.
    """
    spellings = stored_spellings(column, name, characters=characters, roster=roster)
    return column.in_(spellings) if spellings else false()


def find_character(name):
    """The roster row named `name` in any capital, in one query, or None.

    None when no one has the name or when two characters share its key and none is
    spelt exactly like it (never a guess)."""
    key = name_key(name)
    if not key:
        return None
    rows = DbCharacter.query.filter(name_candidates(DbCharacter.character_name, name)).all()
    return pick_by_name(rows, name, lambda r: r.character_name)


def ambiguous_character_names(name) -> list[str]:
    """The roster names that share `name`'s key when no one of them is spelt exactly
    like `name`: the case in which a lookup matched none of them and a caller about to
    create or link a character must refuse instead of treating the name as new."""
    key = name_key(name)
    if not key:
        return []
    same = sorted(n for n in _read_values(DbCharacter.character_name, name, False)[0] if name_key(n) == key)
    if len(same) < 2 or name in same:
        return []
    return same


def name_is_taken(name) -> bool:
    """True when any roster character has `name` by `name_key`, however many (one, or
    several that make it ambiguous). The test for "may I create or rename to this":
    find_character returning None means not found OR ambiguous, so it cannot be used."""
    key = name_key(name)
    if not key:
        return False
    return any(name_key(n) == key for n in _read_values(DbCharacter.character_name, name, False)[0])


def pick_by_name(rows, name, get) -> object | None:
    """The one row of `rows` whose `get(row)` is `name`, or None.

    The row spelt exactly like `name` wins; otherwise a lone key match; two or more
    key matches and no exact one is ambiguous and gives None.
    """
    key = name_key(name)
    if not key:
        return None
    found = [r for r in rows if name_key(get(r)) == key]
    exact = [r for r in found if get(r) == name]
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
