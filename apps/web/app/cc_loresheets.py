"""Loresheet clan checks for the staff draft review page (#476).

Changing clan in the character creator removes loresheet dots the new clan
cannot take. A draft saved before that, or edited some other way, can still
hold them, in either of the two places a loresheet dot lives:

- ``merits``: bought with Freebies, named ``"<Loresheet>: <Dot>"`` (older
  drafts: the bare dot name, which the catalogue's ``legacyMeritNames`` maps);
- ``loresheet_purchases``: bought with Starting XP, ``{loresheet_id, dot}``.

Staff review flags those as a read-only warning. Nothing here blocks submission
or approval, and nothing rewrites the draft.

The restrictions come from loresheet-catalog.json, which the creator's Vite
build writes from its canonical ``LORESHEETS`` (src/vite/
loresheetCatalogPlugin.ts); this module holds no game data of its own. The
clan is compared exactly as the creator compares it: no case folding or
aliases, so a restriction spelled differently from the clan name ("Thin-Blood"
where the clan is "Thin-blood", as two sheets had until the creator fixed them)
is flagged, as the creator would refuse it.

A pick that cannot be checked is reported as unchecked, never as valid: the
catalogue missing or unreadable, built before restrictions were included, or
not naming that loresheet or dot.
"""

import json

from .cc_loresheet_effects import dot_merit_names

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


def _legacy_dots(entries, valid):
    """Bare dot names from the older loresheet list: ``{name: (ls_id, dot)}``.

    Older drafts saved "Sway the Low", not "High Clan: Sway the Low"; the
    catalogue's ``legacyMeritNames`` maps each to its dot. A name two sheets
    claim is left out, and a catalogue without the map gives none, as before.
    ``valid(ls_id, dot)`` says whether a pairing can be used.
    """
    found, claims = {}, {}
    for entry in entries:
        names = entry.get('legacyMeritNames')
        if not isinstance(names, dict):
            continue
        for name, number in names.items():
            if isinstance(number, int) and not isinstance(number, bool) and valid(entry['id'], number):
                claims[name] = claims.get(name, 0) + 1
                found[name] = (entry['id'], number)
    return {name: v for name, v in found.items() if claims[name] == 1}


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
        for dot in by_id[ls_id]['dots']:
            if dot['dot'] in restrictions['dots']:
                # Includes names from before a rename (``formerNames``).
                for name in dot_merit_names(by_id[ls_id], dot):
                    dot_by_merit[name] = (ls_id, dot['dot'])
    prefixes = {f'{e["name"]}: ': e['id'] for e in entries}
    legacy = _legacy_dots(entries, lambda ls_id, number: ls_id in checkable and number in checkable[ls_id]['dots'])

    for index, m in enumerate(_items(char_data, 'merits')):
        name = m.get('name') if isinstance(m, dict) else None
        if not isinstance(name, str):
            continue
        flags = result['merit_flags']
        # A Freebies dot naming its sheet and dot (#479) is checked by them,
        # so a sheet renamed since the pick is still checked.
        if isinstance(m.get('loresheet_id'), str):
            ls_id, number = m['loresheet_id'], m.get('loresheet_dot')
            if problem:
                flag('unchecked', flags, index, FREEBIES, name, 'loresheet catalogue unavailable')
            elif isinstance(number, bool) or not isinstance(number, int):
                flag('unchecked', flags, index, FREEBIES, name, 'no valid dot number')
            elif ls_id not in by_id:
                flag('unchecked', flags, index, FREEBIES, name, f'"{ls_id}" is not in the loresheet catalogue')
            elif ls_id not in checkable:
                flag('unchecked', flags, index, FREEBIES, name,
                     'the catalogue has no clan-restriction data for this loresheet')
            elif number not in checkable[ls_id]['dots']:
                flag('unchecked', flags, index, FREEBIES, name,
                     f'dot {number} is not in the catalogue for this loresheet')
            else:
                reason = _closed_reason(clan, by_id[ls_id], checkable[ls_id], number)
                if reason:
                    flag('incompatible', flags, index, FREEBIES, name, reason)
            continue
        if problem:
            # Without the catalogue there is no telling a loresheet dot from a
            # merit such as "Allies: Effectiveness"; list what it might be.
            if ': ' in name:
                flag('unchecked', flags, index, FREEBIES, name,
                     'named like a loresheet dot; loresheet catalogue unavailable')
            continue
        if name in dot_by_merit or name in legacy:
            ls_id, number = dot_by_merit[name] if name in dot_by_merit else legacy[name]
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


# Server rulings (#479). The catalogue carries a loresheet's ``status``
# ("banned" or null) and ``bloodline`` flag, and each dot's ``status``.
_STATUS_REASONS = {
    'banned': 'banned on this server',
    'restricted': 'needs ST approval (normally not at creation, or earned in play)',
    'pending': 'ruling pending ST review',
    'needs-review': 'under ST review',
}


def loresheet_ruling_check(char_data, entries, problem):
    """Loresheet dots this draft holds that the server's rulings flag.

    Returns ``{'banned': [...], 'needs_approval': [...], 'bloodlines': [...]}``.
    ``banned`` and ``needs_approval`` hold ``{where, pick, reason}``;
    ``bloodlines`` names the bloodline loresheets held when there is more than
    one (one per character). Read-only, like the clan check: nothing here
    blocks approval. Without a readable catalogue there is nothing to check
    against, and the clan check already reports that.
    """
    result = {'banned': [], 'needs_approval': [], 'bloodlines': []}
    if problem or not entries:
        return result
    by_id = {e['id']: e for e in entries}

    def dot_entry(entry, number):
        for dot in entry.get('dots') or []:
            if isinstance(dot, dict) and dot.get('dot') == number:
                return dot
        return None

    held = []  # (where, entry, dot)
    for p in _items(char_data, 'loresheet_purchases'):
        if not isinstance(p, dict):
            continue
        entry = by_id.get(p.get('loresheet_id')) if isinstance(p.get('loresheet_id'), str) else None
        number = p.get('dot')
        if entry is None or isinstance(number, bool) or not isinstance(number, int):
            continue
        dot = dot_entry(entry, number)
        if dot is not None:
            held.append((STARTING_XP, entry, dot))

    by_merit = {}
    for entry in entries:
        for dot in entry.get('dots') or []:
            if isinstance(dot, dict) and isinstance(dot.get('name'), str):
                by_merit[f'{entry["name"]}: {dot["name"]}'] = (entry, dot)
    legacy = _legacy_dots(entries, lambda ls_id, number: dot_entry(by_id[ls_id], number) is not None)
    for m in _items(char_data, 'merits'):
        if not isinstance(m, dict):
            continue
        # Tagged Freebies dots by sheet and dot (#479), older ones by name.
        if isinstance(m.get('loresheet_id'), str):
            entry = by_id.get(m['loresheet_id'])
            number = m.get('loresheet_dot')
            valid = isinstance(number, int) and not isinstance(number, bool)
            dot = dot_entry(entry, number) if entry is not None and valid else None
            if dot is not None:
                held.append((FREEBIES, entry, dot))
            continue
        name = m.get('name')
        if isinstance(name, str) and name in by_merit:
            entry, dot = by_merit[name]
            held.append((FREEBIES, entry, dot))
        elif isinstance(name, str) and name in legacy:
            ls_id, number = legacy[name]
            held.append((FREEBIES, by_id[ls_id], dot_entry(by_id[ls_id], number)))

    bloodlines = []
    for where, entry, dot in held:
        status = 'banned' if entry.get('status') == 'banned' else dot.get('status')
        pick = f'{entry["name"]} • {dot.get("dot")} ({dot.get("name")})'
        if status == 'banned':
            result['banned'].append({'where': where, 'pick': pick, 'reason': _STATUS_REASONS['banned']})
        elif status in _STATUS_REASONS:
            result['needs_approval'].append({'where': where, 'pick': pick, 'reason': _STATUS_REASONS[status]})
        if entry.get('bloodline') is True and entry['name'] not in bloodlines:
            bloodlines.append(entry['name'])
    if len(bloodlines) > 1:
        result['bloodlines'] = bloodlines
    return result
