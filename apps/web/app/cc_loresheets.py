"""Loresheet clan checks for the staff draft review page (#476).

Changing clan in the character creator removes loresheet dots the new clan
cannot take. A draft saved before that, or edited some other way, can still
hold them, in either of the two places a loresheet dot lives:

- ``merits``: bought with Freebies, named ``"<Loresheet>: <Dot>"``;
- ``loresheet_purchases``: bought with Starting XP, ``{loresheet_id, dot}``.

Staff review flags those as a read-only warning. Nothing here blocks submission
or approval, and nothing rewrites the draft.

The restrictions come from loresheet-catalog.json, which the creator's Vite
build writes from its canonical ``LORESHEETS`` (src/vite/
loresheetCatalogPlugin.ts); this module holds no game data of its own. The
clan is compared exactly as the creator compares it: no case folding or
aliases, so a restriction spelled differently from the clan name (the source
has "Thin-Blood" where the clan is "Thin-blood") is flagged, as the creator
would refuse it.

A pick that cannot be checked is reported as unchecked, never as valid: the
catalogue missing or unreadable, built before restrictions were included, or
not naming that loresheet or dot.
"""

import json

CATALOG_MISSING = 'missing'
CATALOG_MALFORMED = 'malformed'

CATALOG_PROBLEM_MESSAGES = {
    CATALOG_MISSING: ('The loresheet catalogue (loresheet-catalog.json) is missing from this '
                      'deploy, so loresheet picks could not be checked against the clan.'),
    CATALOG_MALFORMED: ('The loresheet catalogue (loresheet-catalog.json) could not be read completely, '
                        'so loresheet picks could not be checked against the clan.'),
}

FREEBIES = 'Freebies merit'
STARTING_XP = 'Starting XP'


def read_catalog(path):
    """Read the catalogue: ``(entries, problem)``.

    ``entries`` keeps every entry with a string id, name and source, which is
    all the admin loresheet list needs; restriction data is checked separately, per
    entry, by :func:`_restrictions`. ``problem`` is None, CATALOG_MISSING or
    CATALOG_MALFORMED. A list with discarded records, or no usable records, is
    malformed even though its usable entries remain available to the list page.
    """
    try:
        with open(path, encoding='utf-8') as f:
            raw = json.load(f)
    except OSError:
        return [], CATALOG_MISSING
    except ValueError:  # JSONDecodeError and UnicodeDecodeError
        return [], CATALOG_MALFORMED
    if not isinstance(raw, list):
        return [], CATALOG_MALFORMED
    entries = [
        e for e in raw
        if isinstance(e, dict) and all(isinstance(e.get(k), str) for k in ('id', 'name', 'source'))
    ]
    problem = CATALOG_MALFORMED if not entries or len(entries) != len(raw) else None
    return entries, problem


def _restriction(value):
    """``(ok, clans)``: clans is None when unrestricted."""
    if value is None or value == []:
        return True, None
    if isinstance(value, list) and all(isinstance(v, str) for v in value):
        return True, list(value)
    return False, None


def _restrictions(entry):
    """The entry's sheet restriction and dots, or None if it has no usable data.

    A catalogue built before #476 has only id/name/source. An entry missing
    either key, or with a value of the wrong shape, cannot be checked.
    """
    if 'clanRestriction' not in entry or not isinstance(entry.get('dots'), list):
        return None
    ok, sheet = _restriction(entry['clanRestriction'])
    if not ok:
        return None
    dots = {}
    for dot in entry['dots']:
        if not isinstance(dot, dict) or 'clanRestriction' not in dot:
            return None
        number, name = dot.get('dot'), dot.get('name')
        if isinstance(number, bool) or not isinstance(number, int) or not isinstance(name, str):
            return None
        ok, clans = _restriction(dot['clanRestriction'])
        if not ok:
            return None
        dots[number] = {'name': name, 'clans': clans}
    return {'clans': sheet, 'dots': dots}


def _closed_reason(clan, entry, restrictions, number):
    """Why ``clan`` may not take this dot, or None if it may."""
    sheet = restrictions['clans']
    if sheet and clan not in sheet:
        return f'{entry["name"]} is {" / ".join(sheet)} only'
    dot = restrictions['dots'][number]
    if dot['clans'] and clan not in dot['clans']:
        return f'dot {number} ({dot["name"]}) is {" / ".join(dot["clans"])} only'
    return None


def _items(char_data, key):
    value = char_data.get(key)
    return value if isinstance(value, list) else []


def loresheet_clan_check(char_data, entries, problem):
    """Loresheet dots in this draft the clan cannot take, and any not checked.

    Returns a dict with ``incompatible`` and ``unchecked`` lists of
    ``{where, pick, reason}``, ``merit_flags`` / ``purchase_flags`` mapping a
    list index to ``'incompatible'`` or ``'unchecked'``, ``dot_names`` mapping
    a purchase index to its catalogue dot name, and ``catalog_problem`` (a
    message, or None).
    """
    clan = char_data.get('clan') if isinstance(char_data.get('clan'), str) else ''
    result = {
        'clan': clan,
        'incompatible': [],
        'unchecked': [],
        'merit_flags': {},
        'purchase_flags': {},
        'dot_names': {},
        'catalog_problem': None,
    }

    def flag(kind, flags, index, where, pick, reason):
        result[kind].append({'where': where, 'pick': pick, 'reason': reason})
        flags[index] = kind

    by_id = {e['id']: e for e in entries}
    checkable = {}
    for entry in entries:
        restrictions = _restrictions(entry)
        if restrictions is not None:
            checkable[entry['id']] = restrictions

    # Starting XP: each purchase names its loresheet, so an unknown id is
    # reported rather than passed.
    for index, p in enumerate(_items(char_data, 'loresheet_purchases')):
        flags = result['purchase_flags']
        if not isinstance(p, dict):
            flag('unchecked', flags, index, STARTING_XP, repr(p), 'unreadable entry')
            continue
        ls_id, number = p.get('loresheet_id'), p.get('dot')
        entry = by_id.get(ls_id) if isinstance(ls_id, str) else None
        name = entry['name'] if entry else (ls_id or '?')
        pick = f'{name} • dot {number}'
        if problem:
            flag('unchecked', flags, index, STARTING_XP, pick, 'loresheet catalogue unavailable')
        elif isinstance(number, bool) or not isinstance(number, int):
            flag('unchecked', flags, index, STARTING_XP, pick, 'no valid dot number')
        elif entry is None:
            flag('unchecked', flags, index, STARTING_XP, pick,
                 f'"{ls_id}" is not in the loresheet catalogue')
        elif ls_id not in checkable:
            flag('unchecked', flags, index, STARTING_XP, pick,
                 'the catalogue has no clan-restriction data for this loresheet')
        elif number not in checkable[ls_id]['dots']:
            flag('unchecked', flags, index, STARTING_XP, pick,
                 f'dot {number} is not in the catalogue for this loresheet')
        else:
            dot_name = checkable[ls_id]['dots'][number]['name']
            result['dot_names'][index] = dot_name
            reason = _closed_reason(clan, entry, checkable[ls_id], number)
            if reason:
                flag('incompatible', flags, index, STARTING_XP,
                     f'{pick} — {dot_name}', reason)

    # Freebies: a merit is a loresheet dot only by its "<Loresheet>: <Dot>"
    # name, so a merit that matches nothing is an ordinary merit. One that
    # starts with a known loresheet's name but matches no dot is reported.
    dot_by_merit = {}
    for ls_id, restrictions in checkable.items():
        for number, dot in restrictions['dots'].items():
            dot_by_merit[f'{by_id[ls_id]["name"]}: {dot["name"]}'] = (ls_id, number)
    prefixes = {f'{e["name"]}: ': e['id'] for e in entries}

    for index, m in enumerate(_items(char_data, 'merits')):
        name = m.get('name') if isinstance(m, dict) else None
        if not isinstance(name, str):
            continue
        flags = result['merit_flags']
        if problem:
            # Without the catalogue there is no telling a loresheet dot from a
            # merit such as "Allies: Effectiveness"; list what it might be.
            if ': ' in name:
                flag('unchecked', flags, index, FREEBIES, name,
                     'named like a loresheet dot; loresheet catalogue unavailable')
            continue
        if name in dot_by_merit:
            ls_id, number = dot_by_merit[name]
            reason = _closed_reason(clan, by_id[ls_id], checkable[ls_id], number)
            if reason:
                flag('incompatible', flags, index, FREEBIES, name, reason)
            continue
        prefix = next((p for p in prefixes if name.startswith(p)), None)
        if prefix is None:
            continue
        if prefixes[prefix] in checkable:
            flag('unchecked', flags, index, FREEBIES, name,
                 'not a dot of that loresheet in the catalogue')
        else:
            flag('unchecked', flags, index, FREEBIES, name,
                 'the catalogue has no clan-restriction data for this loresheet')

    if problem and result['unchecked']:
        result['catalog_problem'] = CATALOG_PROBLEM_MESSAGES[problem]
    return result
