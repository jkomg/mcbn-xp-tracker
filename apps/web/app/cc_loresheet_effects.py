"""What a draft's loresheet dots grant, worked out on the server (#479).

The creator shows players what each dot gives (loresheetEffects.ts) and sends
its own list with every save, but character data is written by the browser,
so nothing here reads that list. The grants are worked out again from the
dots the draft holds, the player's ``loresheet_choices`` and the effects in
loresheet-catalog.json, which the creator's build writes from the same rules
(loresheetCatalog.ts). Keep this in step with ``loresheetEffects()``.

A dot is held as a Freebies merit named ``"<Loresheet>: <Dot>"`` or a Starting
XP purchase ``{loresheet_id, dot}``. Banned dots grant nothing. A choice is
keyed ``"<loresheet id>:<dot>:<path>"``, where the path is the effect's index,
nested through picks as ``"2/1/0"`` (effect 2, option 1, effect 0).
"""

from __future__ import annotations

from typing import Any

# The most dots a split option may take when the catalogue doesn't say.
DEFAULT_MAX_RATING = 5

# Backgrounds the roster never takes from a loresheet automatically: Status is
# held per faction, and the roster has no Domain or Mask (a Mask is a whole
# cover identity, not a rating). Staff place them by hand, as
# they do backgrounds an effect marks ``scoped`` (only in one place or faction).
BY_HAND_BACKGROUNDS = frozenset({'Status', 'Domain', 'Mask'})


def _by_hand(name: str, effect: dict) -> bool | None:
    return True if effect.get('scoped') is True or name in BY_HAND_BACKGROUNDS else None


def _int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def pick_index(value: Any) -> int | None:
    """A saved ``pick`` as an option index, or None when it is not one.

    A whole number that is not negative or a boolean. A JSON ``1.0`` parses to
    a float here but to ``1`` in the browser, so an integral float counts too
    (#480); 1.5, "1", True and the like do not. Mirrors ``savedPickIndex`` in
    loresheetEffects.ts.
    """
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    index = _int(value)
    return index if index is not None and index >= 0 else None


def entry_dots(entry: Any) -> list[dict]:
    """A catalogue entry's dots that are dot objects, or none if ``dots`` is not a list (#595).

    The catalogue is built from reviewed source, but a bad edit can leave an entry's
    ``dots`` as a number, a string or an object. That entry then has no dots, as an
    unreadable catalogue already means none, rather than raising out of every approval
    that reads the catalogue. ONE reader of ``dots`` for every consumer of the catalogue.
    """
    dots = entry.get('dots') if isinstance(entry, dict) else None
    return [d for d in dots if isinstance(d, dict)] if isinstance(dots, list) else []


def _merits(char_data: dict) -> list[dict]:
    merits = char_data.get('merits')
    return [m for m in merits if isinstance(m, dict)] if isinstance(merits, list) else []


def dot_merit_names(entry: dict, dot: dict) -> list[str]:
    """Every Freebies merit name that stands for this dot: ``"<Loresheet>: <Dot>"``,
    then the same with each of the dot's ``formerNames`` (a dot renamed after a
    correction keeps matching drafts saved under its old name)."""
    former = dot.get('formerNames')
    names = [dot.get('name'), *(n for n in (former if isinstance(former, list) else []) if isinstance(n, str))]
    return [f'{entry["name"]}: {n}' for n in names]


def held_dots(char_data: dict, entries: list[dict]) -> list[tuple[dict, dict]]:
    """``(entry, dot)`` for each loresheet dot the draft holds, once each."""
    held: list[tuple[dict, dict]] = []
    seen: set[tuple[str, int]] = set()

    def add(entry: dict, dot: dict) -> None:
        key = (entry['id'], dot.get('dot'))
        if key not in seen:
            seen.add(key)
            held.append((entry, dot))

    by_id = {e['id']: e for e in entries}
    # Freebies merits name their sheet and dot (``loresheet_id`` /
    # ``loresheet_dot``); ones saved before that only by "<Loresheet>: <Dot>".
    merit_names = set()
    for m in _merits(char_data):
        if isinstance(m.get('loresheet_id'), str):
            entry = by_id.get(m['loresheet_id'])
            dot = _dot(entry, _int(m.get('loresheet_dot'))) if entry else None
            if entry is not None and dot is not None:
                add(entry, dot)
        elif isinstance(m.get('name'), str):
            merit_names.add(m['name'])
    for entry in entries:
        for dot in entry_dots(entry):
            if any(n in merit_names for n in dot_merit_names(entry, dot)):
                add(entry, dot)

    purchases = char_data.get('loresheet_purchases')
    for p in purchases if isinstance(purchases, list) else []:
        if not isinstance(p, dict) or not isinstance(p.get('loresheet_id'), str):
            continue
        entry, number = by_id.get(p['loresheet_id']), _int(p.get('dot'))
        if entry is None or number is None:
            continue
        dot = next((d for d in entry_dots(entry) if d.get('dot') == number), None)
        if dot is not None:
            add(entry, dot)
    return held


def purchase_label(purchase: Any) -> str:
    """The name a sheet page shows for a ``loresheet_purchases`` entry (#625).

    A Starting XP purchase from the creator is ``{loresheet_id, dot}`` with no name,
    so it reads ``"<Loresheet>: <Dot>"`` from the catalogue, the way a Freebies merit
    of the same dot is named. An entry that carries a ``name`` (a sheet import) keeps
    it. When the catalogue cannot name the dot, the loresheet's name, else the stored
    id, else ``?``.
    """
    if not isinstance(purchase, dict):
        return '?'
    name = purchase.get('name')
    if isinstance(name, str) and name.strip():
        return name.strip()
    ls_id = purchase.get('loresheet_id')
    if not isinstance(ls_id, str) or not ls_id.strip():
        return '?'
    # Imported here: the blueprint owns the catalogue's path and cache.
    from .cc_background_stories import _read_catalog
    entry = next((e for e in _read_catalog()[0] if isinstance(e, dict) and e.get('id') == ls_id), None)
    if entry is None or not isinstance(entry.get('name'), str):
        return ls_id
    dot = _dot(entry, _int(purchase.get('dot')))
    dot_name = dot.get('name') if dot else None
    return f'{entry["name"]}: {dot_name}' if isinstance(dot_name, str) and dot_name else entry['name']


def holds_loresheet_dots(char_data: Any) -> bool:
    """Whether the draft might hold a loresheet dot, without a catalogue to check:
    any Starting XP purchase, or any merit named like ``"<Loresheet>: <Dot>"``."""
    if not isinstance(char_data, dict):
        return False
    purchases = char_data.get('loresheet_purchases')
    if isinstance(purchases, list) and purchases:
        return True
    merits = char_data.get('merits')
    return any(
        isinstance(m, dict) and isinstance(m.get('name'), str) and ': ' in m['name']
        for m in (merits if isinstance(merits, list) else [])
    )


def _dot(entry: dict, number: Any) -> dict | None:
    return next((d for d in entry_dots(entry) if d.get('dot') == number), None)


def unresolved_picks(char_data: Any, entries: list[dict]) -> list[str]:
    """Loresheet picks in the draft the catalogue can't account for.

    A Starting XP purchase naming a loresheet or dot the catalogue lacks, and
    a Freebies merit named ``"<a catalogue loresheet>: <a dot it lacks>"``.
    Merits named after no catalogue loresheet are ordinary merits.
    """
    if not isinstance(char_data, dict):
        return []
    by_id = {e['id']: e for e in entries}
    missing: list[str] = []
    purchases = char_data.get('loresheet_purchases')
    for p in purchases if isinstance(purchases, list) else []:
        ls_id = p.get('loresheet_id') if isinstance(p, dict) else None
        number = _int(p.get('dot')) if isinstance(p, dict) else None
        entry = by_id.get(ls_id) if isinstance(ls_id, str) else None
        if entry is None or number is None or _dot(entry, number) is None:
            missing.append(f'{ls_id or "?"} • dot {p.get("dot") if isinstance(p, dict) else "?"}')
    # A Freebies merit naming its sheet and dot must be found by them. An
    # older one, known only by name, must match some sheet's "<Name>: <Dot>"
    # exactly if it starts like one; two sheets can share a name (The Book of
    # Nod), so every sheet is checked, not just one per name.
    exact = {
        name
        for e in entries for d in entry_dots(e)
        for name in dot_merit_names(e, d)
    }
    prefixes = {f'{e["name"]}: ' for e in entries}
    for m in _merits(char_data):
        name = m.get('name') if isinstance(m.get('name'), str) else '?'
        if isinstance(m.get('loresheet_id'), str):
            entry = by_id.get(m['loresheet_id'])
            if entry is None or _dot(entry, _int(m.get('loresheet_dot'))) is None:
                missing.append(name)
        elif name not in exact and any(name.startswith(p) for p in prefixes):
            missing.append(name)
    return missing


def effects_unavailable(char_data: Any, entries: list[dict], problem: str | None) -> bool:
    """True when the catalogue can't say what this draft's loresheet dots grant.

    That is: it is missing or unreadable and the draft may hold a loresheet
    dot; a pick names a loresheet or dot the catalogue doesn't list (renamed
    between deploys, or a damaged draft); or a dot the draft holds has no
    ``effects`` list (a catalogue built before effects were included).
    Submission and approval are refused then, rather than going ahead with
    the grants left off.
    """
    if not isinstance(char_data, dict):
        return False
    if problem or not entries:
        return holds_loresheet_dots(char_data)
    if unresolved_picks(char_data, entries):
        return True
    return any(not isinstance(dot.get('effects'), list) for _entry, dot in held_dots(char_data, entries))


def _split_complete(effect: dict, choice: dict) -> bool:
    split = choice.get('split') if isinstance(choice.get('split'), dict) else {}
    maxes = effect.get('max') if isinstance(effect.get('max'), dict) else {}
    # An older catalogue has no ``min``: any option may then take one dot.
    mins = effect.get('min') if isinstance(effect.get('min'), dict) else {}
    total = _int(effect.get('total')) or 0
    used = 0
    for option in effect.get('options') or []:
        value = split.get(option, 0)
        if _int(value) is None or value < 0:
            return False
        cap = _int(maxes.get(option))
        if value > min(total, cap if cap is not None else DEFAULT_MAX_RATING):
            return False
        floor = _int(mins.get(option))
        if 0 < value < (floor if floor is not None else 1):
            return False
        used += value
    return used <= total if effect.get('optional') else used == total


def _title(text: str) -> str:
    return ' '.join(w[:1].upper() + w[1:] for w in text.split(' '))


def loresheet_effects(char_data: Any, entries: list[dict]) -> tuple[list[dict], list[str]]:
    """``(grants, open_choices)`` for the draft's loresheet dots.

    Each grant is ``{loresheet_id, loresheet, dot, dot_name, kind, name, level,
    note?, skill?, price?, no_teacher?}``, kind one of background, merit, flaw, specialty,
    bonus, discipline (``name`` is the Discipline, ``price`` in-clan or
    out-of-clan: see cc_xp.purchase_rows).
    ``open_choices`` labels each choice the player still has to make.
    """
    if not isinstance(char_data, dict) or not entries:
        return [], []
    raw_choices = char_data.get('loresheet_choices')
    choices = raw_choices if isinstance(raw_choices, dict) else {}
    grants: list[dict] = []
    open_choices: list[str] = []

    # The lowest held dot of each sheet, for its once-per-sheet effects.
    first_held: dict[str, tuple[dict, dict]] = {}

    for entry, dot in held_dots(char_data, entries):
        status = 'banned' if entry.get('status') == 'banned' else dot.get('status')
        if status == 'banned':
            continue
        held = first_held.get(entry['id'])
        if held is None or (_int(dot.get('dot')) or 0) < (_int(held[1].get('dot')) or 0):
            first_held[entry['id']] = (entry, dot)
        base = {'loresheet_id': entry['id'], 'loresheet': entry['name'],
                'dot': dot.get('dot'), 'dot_name': dot.get('name')}
        label = f'{entry["name"]} • {dot.get("name")}'

        def grant(kind: str, name: str, level: int, **extra: Any) -> None:
            grants.append({**base, 'kind': kind, 'name': name, 'level': level,
                           **{k: v for k, v in extra.items() if v is not None}})

        def walk(effects: Any, prefix: str) -> None:
            for index, effect in enumerate(effects if isinstance(effects, list) else []):
                if not isinstance(effect, dict):
                    continue
                path = f'{prefix}/{index}' if prefix else str(index)
                raw = choices.get(f'{entry["id"]}:{dot.get("dot")}:{path}')
                choice = raw if isinstance(raw, dict) else {}
                kind = effect.get('kind')
                if kind in ('background', 'merit', 'flaw'):
                    level = _int(effect.get('level'))
                    if isinstance(effect.get('name'), str) and level and level > 0:
                        by_hand = _by_hand(effect['name'], effect) if kind == 'background' else None
                        grant(kind, effect['name'], level, note=effect.get('note'), by_hand=by_hand)
                elif kind == 'bonus':
                    if isinstance(effect.get('text'), str):
                        grant('bonus', effect['text'], 0)
                elif kind == 'discipline':
                    price = effect.get('price') if effect.get('price') in ('in-clan', 'out-of-clan') else None
                    for name in effect.get('disciplines') if isinstance(effect.get('disciplines'), list) else []:
                        if isinstance(name, str) and price:
                            grant('discipline', name, 0, price=price, note=effect.get('note'),
                                  no_teacher=True if effect.get('noTeacher') is True else None)
                elif kind == 'specialty':
                    skill = effect.get('skill') if isinstance(effect.get('skill'), str) else ''
                    fixed = effect.get('name') if isinstance(effect.get('name'), str) else ''
                    given = choice.get('specialty') if isinstance(choice.get('specialty'), str) else ''
                    name = (fixed or given).strip()
                    if name:
                        grant('specialty', name.lower(), 0, skill=skill)
                    else:
                        open_choices.append(f'{label}: name your {_title(skill)} specialty')
                elif kind == 'split':
                    options = [o for o in effect.get('options') or [] if isinstance(o, str)]
                    total = _int(effect.get('total')) or 0
                    if not _split_complete(effect, choice):
                        open_choices.append(
                            f'{label}: place {total} dot{"" if total == 1 else "s"} among {", ".join(options)}')
                        continue
                    for option in options:
                        level = choice['split'].get(option, 0) if isinstance(choice.get('split'), dict) else 0
                        if level > 0:
                            grant('background', option, level, note=effect.get('note'),
                                  by_hand=_by_hand(option, effect))
                elif kind == 'pick':
                    options = effect.get('options') if isinstance(effect.get('options'), list) else []
                    picked = pick_index(choice.get('pick'))
                    prompt = effect.get('prompt') if isinstance(effect.get('prompt'), str) else 'an option'
                    if picked is None or not 0 <= picked < len(options) or not isinstance(options[picked], dict):
                        open_choices.append(f'{label}: choose {prompt.lower()}')
                        continue
                    option = options[picked]
                    grant('bonus', f'{prompt}: {option.get("label")}', 0)
                    walk(option.get('effects'), f'{path}/{picked}')

        walk(dot.get('effects'), '')

    for entry, dot in first_held.values():
        base = {'loresheet_id': entry['id'], 'loresheet': entry['name'],
                'dot': dot.get('dot'), 'dot_name': dot.get('name')}
        any_dot = entry.get('anyDotEffects')
        for effect in any_dot if isinstance(any_dot, list) else []:
            if not isinstance(effect, dict):
                continue
            kind = effect.get('kind')
            level = _int(effect.get('level'))
            if kind == 'bonus' and isinstance(effect.get('text'), str):
                grants.append({**base, 'kind': 'bonus', 'name': effect['text'], 'level': 0})
            elif kind in ('background', 'merit', 'flaw') and isinstance(effect.get('name'), str) and level and level > 0:
                extra = {'note': effect.get('note'),
                         'by_hand': _by_hand(effect['name'], effect) if kind == 'background' else None}
                grants.append({**base, 'kind': kind, 'name': effect['name'], 'level': level,
                               **{k: v for k, v in extra.items() if v is not None}})
    return grants, open_choices
