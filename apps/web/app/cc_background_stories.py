"""Background write-ups the character creator requires before submission (#494).

The groups, their prompts and which need an influence sphere live in
packages/rules/background_stories.json; the spheres in influence_spheres.json.
The creator reads the same files, so the wizard and this submit check agree on
what is required. A draft stores answers in ``character_data['background_stories']``
as ``{group_key: {'text': str, 'sphere': str}}``.
"""

from __future__ import annotations

from typing import Any

from .cc_loresheet_effects import effects_unavailable, loresheet_effects
from .db_service import _background_key
from .shared_contract import load_json

_STORIES = load_json('packages/rules/background_stories.json')
_SPHERES = load_json('packages/rules/influence_spheres.json')

GROUPS: list[dict[str, Any]] = _STORIES['groups']
SPHERES: dict[str, list[str]] = {s['name']: s['levels'] for s in _SPHERES['spheres']}

_GROUP_BY_NAME: dict[str, dict[str, Any]] = {
    name: group for group in GROUPS for name in group['names']
}

# Where picked merits, backgrounds and flaws can sit on a creator sheet.
_PICK_LISTS = ('backgrounds', 'merits', 'flaws')


def _pick_levels(char_data: dict) -> dict[str, int]:
    """Every pick's name with the rating approval gives it, in sheet order.

    Sheet and predator picks of one name take the highest rating; loresheet
    backgrounds add to that, up to five, as roster_backgrounds() does.
    Backgrounds staff place by hand (scoped ones, Status, Domain) aren't added
    to the roster, so the write-up takes the higher of that total and the
    highest by-hand rating, whatever order the dots were taken in.
    backgroundStories.ts does the same.
    """
    base: dict[str, int] = {}
    added: dict[str, int] = {}
    by_hand: dict[str, int] = {}

    def take(pick: dict) -> None:
        name = pick.get('name')
        if isinstance(name, str):
            level = pick.get('level') if isinstance(pick.get('level'), int) else 0
            base[name] = max(base.get(name, 0), level)

    for key in _PICK_LISTS:
        value = char_data.get(key)
        if isinstance(value, list):
            for p in value:
                if isinstance(p, dict):
                    take(p)
    predator = char_data.get('predatorType')
    if isinstance(predator, dict) and isinstance(predator.get('pickedMeritsAndFlaws'), list):
        for p in predator['pickedMeritsAndFlaws']:
            if isinstance(p, dict):
                take(p)
    for p in predator_type_grants(char_data):
        take(p)
    # Backgrounds and flaws loresheet dots grant need a story too (#479).
    for g in loresheet_grants(char_data):
        if g['kind'] == 'background':
            base.setdefault(g['name'], 0)
            if g.get('by_hand'):
                by_hand[g['name']] = max(by_hand.get(g['name'], 0), g['level'])
            else:
                added[g['name']] = added.get(g['name'], 0) + g['level']
        elif g['kind'] == 'flaw':
            take(g)
    return {
        name: max(min(MAX_BACKGROUND_DOTS, level + added[name]) if name in added else level,
                  by_hand.get(name, 0))
        for name, level in base.items()
    }


def predator_type_grants(char_data: Any) -> list[dict]:
    """What the predator type grants outright (Sandman's Resources, say).

    The creator never puts these in backgrounds/merits/flaws; it sends them on
    every save as ``predator_type_grants`` (see predatorTypeGrants.ts). Drafts
    saved before that have none until the player's next save.
    """
    if not isinstance(char_data, dict):
        return []
    grants = char_data.get('predator_type_grants')
    if not isinstance(grants, list):
        return []
    return [
        g for g in grants
        if isinstance(g, dict) and isinstance(g.get('name'), str) and isinstance(g.get('level'), int)
    ]


# A background on the roster never goes above this, however many sources add to it.
MAX_BACKGROUND_DOTS = 5


def _read_catalog() -> tuple[list[dict], str | None]:
    """loresheet-catalog.json as ``(entries, problem)``, as staff review reads it
    (cached per process)."""
    # Imported here: the blueprint owns the catalogue's path and cache, and
    # imports this module.
    from .blueprints.cc_admin import _read_loresheet_catalog
    return _read_loresheet_catalog()


def _catalog_entries() -> list[dict]:
    return _read_catalog()[0]


LORESHEET_CATALOG_UNAVAILABLE = (
    "This character's loresheet dots can't be checked: the loresheet catalogue on this "
    "deploy is missing, out of date or doesn't list one of them, so what they grant is unknown."
)


def loresheet_catalog_unavailable(char_data: Any) -> bool:
    """Whether submission and approval must wait for a usable catalogue.

    The roster's loresheet backgrounds and the submit check for open choices
    both come from the catalogue, so a draft that holds loresheet dots can't
    be finalised without one. Saving is unaffected.
    """
    entries, problem = _read_catalog()
    return effects_unavailable(char_data, entries, problem)


def loresheet_grants(char_data: Any) -> list[dict]:
    """What the character's loresheet dots grant (#479).

    Worked out here from the dots held, the player's choices and the
    catalogue's effects (cc_loresheet_effects.py). The ``loresheet_grants``
    the creator sends with each save is never read: the browser writes it.
    Each is ``{loresheet_id, loresheet, dot, dot_name, kind, name, level, ...}``.
    Without a readable catalogue there are none, and staff review says the
    catalogue is missing.
    """
    return loresheet_effects(char_data, _catalog_entries())[0]


def loresheet_open_choices(char_data: Any) -> list[str]:
    """Loresheet choices the player hasn't made yet, worked out as grants are."""
    from .cc_xp import trade_pick_open_choice  # avoid an import cycle at load
    open_choices = list(loresheet_effects(char_data, _catalog_entries())[1])
    # A saved Trade Among Equals pick that no longer qualifies is open again (#480).
    stale = trade_pick_open_choice(char_data) if isinstance(char_data, dict) else None
    return [*open_choices, stale] if stale else open_choices


def _clean_name(raw: Any) -> str:
    """A draft's background name, '' when it is not a string."""
    return raw.strip() if isinstance(raw, str) else ''


_MAX_ENTRY_LEVEL = 100  # far past the five a background can hold; just a sanity bound


def _entry_level(bg: dict) -> int:
    """A background entry's rating as an int; 0 when absent, null or ''.

    Raises ValueError for anything unreadable: a bool, list or object, any
    float, a non-numeric string ('3.0', '1e2'), or a number absurdly out of range
    (which would otherwise raise OverflowError or build a huge int).
    """
    raw = bg.get('level')
    if raw is None or raw == '':
        return 0
    if isinstance(raw, bool) or not isinstance(raw, (int, float, str)):
        raise ValueError('level is not a number')
    if isinstance(raw, str) and len(raw) > 20:
        raise ValueError('level is out of range')
    if isinstance(raw, float):
        # No float is accepted, whole or not: truncating 0.5 or 2.5 would lose
        # dots, and the creator only ever writes integers. A whole float such
        # as 2.0 is refused too because _pick_levels() reads only true ints, so
        # not every path would treat it as 2.
        raise ValueError('level is not a whole number')
    try:
        level = int(raw)  # int, or a string such as ' 3 '; '3.0' and '1e2' fail
    except ValueError as exc:
        raise ValueError('level is not a number') from exc
    if abs(level) > _MAX_ENTRY_LEVEL:
        raise ValueError('level is out of range')
    return level


def sheet_backgrounds(char_data: Any) -> list[dict]:
    """The draft's background entries that are objects; anything else is dropped.

    For display and read-only checks that must survive a hand-edited draft
    (#552). Approval does not use this: it refuses via backgrounds_problem().
    """
    raw = char_data.get('backgrounds') if isinstance(char_data, dict) else None
    return [bg for bg in raw if isinstance(bg, dict)] if isinstance(raw, list) else []


def backgrounds_problem(char_data: Any) -> str:
    """Why the draft's ``backgrounds`` can't be put on the roster, or ''.

    ``character_data`` is client-authored JSON. A missing or null list is fine
    (no backgrounds); anything else must be a list of objects whose name is
    text and whose level is a whole number. Approval refuses a damaged draft
    rather than approve it with backgrounds quietly dropped (#552).
    """
    if not isinstance(char_data, dict):
        return ''
    raw = char_data.get('backgrounds')
    if raw is None:
        return ''
    if not isinstance(raw, list):
        return 'its backgrounds are not a list'
    for i, bg in enumerate(raw, start=1):
        if not isinstance(bg, dict):
            return f'background entry {i} is not an object'
        if 'name' in bg and not isinstance(bg['name'], str):
            return f'background entry {i} has a name that is not text'
        try:
            level = _entry_level(bg)
        except ValueError:
            return f'background entry {i} has a rating that is not a sensible whole number'
        # An entry that would put dots on the roster must name its background.
        # One at 0 dots (or with no rating) writes nothing and is ignored.
        if level > 0 and not _background_key(_clean_name(bg.get('name'))):
            return f'background entry {i} has a rating but no usable name'
    return ''


def roster_backgrounds(char_data: Any) -> list[tuple[str, int]]:
    """(name, dots) for every background approval should put on the roster:
    the sheet's backgrounds plus backgrounds the predator type grants, at the
    higher rating when both name one, plus backgrounds loresheet dots grant,
    added on top (never above five).

    A sheet background with an unreadable rating raises, as approval always
    has, so a damaged draft is refused rather than approved without it.
    Malformed grants are skipped: predator_type_grants() already filters them.
    """
    if not isinstance(char_data, dict):
        return []
    problem = backgrounds_problem(char_data)
    if problem:
        raise ValueError(problem)
    held = _held_by_key(char_data)
    # Loresheet backgrounds are extra dots (the Wolves are not the Allies you
    # bought), so they add to the rating, up to the maximum.
    return [(name, min(MAX_BACKGROUND_DOTS, total))
            for name, total in _with_loresheet_backgrounds(held, char_data).values()]


def _held_by_key(char_data: dict) -> dict[str, tuple[str, int]]:
    """``{background_key: (name, dots)}`` from the sheet's backgrounds and the
    backgrounds the predator type grants, before loresheet dots.

    Names are combined by the same key the roster stores them under
    (db_service._background_key), so 'Allies' 3 and ' allies ' 1 are one
    background at 3, shown under the spelling that held the higher rating (the
    first on a tie). Entries are assumed valid (backgrounds_problem() is '');
    unreadable ones are skipped.
    """
    held: dict[str, tuple[str, int]] = {}

    def add(name: str, level: int) -> None:
        key = _background_key(name)
        if key and level > 0 and level > held.get(key, ('', 0))[1]:
            held[key] = (name, level)

    for bg in sheet_backgrounds(char_data):
        try:
            level = _entry_level(bg)
        except ValueError:
            continue
        add(_clean_name(bg.get('name')), level)
    for grant in predator_type_grants(char_data):
        if grant.get('background') is True:
            add(grant['name'].strip(), grant['level'])
    return held


def _with_loresheet_backgrounds(
    held: dict[str, tuple[str, int]], char_data: Any,
) -> dict[str, tuple[str, int]]:
    """``held`` plus loresheet background grants, uncapped, by background key."""
    totals = dict(held)
    for grant in loresheet_grants(char_data):
        # Scoped backgrounds, Status and Domain are placed by hand: the review
        # page marks them (cc_loresheet_effects.BY_HAND_BACKGROUNDS).
        if grant['kind'] == 'background' and not grant.get('by_hand'):
            name = grant['name'].strip()
            key = _background_key(name)
            if key:
                held_name, dots = totals.get(key, (name, 0))
                totals[key] = (held_name, dots + grant['level'])
    return totals


def background_overflow(char_data: Any) -> list[tuple[str, int]]:
    """Backgrounds whose sheet, predator-type and loresheet dots add up past
    five, with the uncapped total. Approval puts five on the roster; staff
    review shows these so the extra dots can be placed elsewhere."""
    if not isinstance(char_data, dict):
        return []
    totals = _with_loresheet_backgrounds(_held_by_key(char_data), char_data)
    return [(name, total) for name, total in totals.values() if total > MAX_BACKGROUND_DOTS]


def roster_story_records(char_data: Any) -> list[dict[str, Any]]:
    """The write-ups as approval stores them on the roster entry."""
    return [
        {
            'key': row['key'],
            'kind': row['kind'],
            'picks': row['picks'],
            'sphere': row['sphere'] if row['needs_sphere'] else '',
            'text': row['text'],
        }
        for row in review_rows(char_data)
    ]


def required_groups(char_data: Any) -> list[dict[str, Any]]:
    """The groups this sheet needs a write-up for, in the order of the rules file.

    Each entry: ``{'group': <rules group>, 'picks': [{'name', 'level'}], 'level': max level}``.
    """
    if not isinstance(char_data, dict):
        return []
    found: dict[str, dict[str, Any]] = {}
    for name, level in _pick_levels(char_data).items():
        group = _GROUP_BY_NAME.get(name)
        if group is None:
            continue
        entry = found.setdefault(group['key'], {'group': group, 'picks': [], 'level': 0})
        entry['picks'].append({'name': name, 'level': level})
        entry['level'] = max(entry['level'], level)
    return [found[g['key']] for g in GROUPS if g['key'] in found]


def questions_for(group: dict[str, Any], level: int) -> list[str]:
    by_level = group.get('level_questions') or {}
    return by_level.get(str(level)) or group['questions']


def _answer(char_data: dict, key: str) -> dict:
    stories = char_data.get('background_stories')
    if not isinstance(stories, dict):
        return {}
    answer = stories.get(key)
    return answer if isinstance(answer, dict) else {}


def review_rows(char_data: Any) -> list[dict[str, Any]]:
    """Everything the staff review page shows for each required write-up."""
    rows = []
    for entry in required_groups(char_data):
        group = entry['group']
        answer = _answer(char_data, group['key']) if isinstance(char_data, dict) else {}
        text = answer.get('text') if isinstance(answer.get('text'), str) else ''
        sphere = answer.get('sphere') if isinstance(answer.get('sphere'), str) else ''
        sphere_levels = SPHERES.get(sphere, [])
        level = entry['level']
        rows.append({
            'key': group['key'],
            'kind': group.get('kind', 'background'),
            'picks': entry['picks'],
            'level': level,
            'questions': questions_for(group, level),
            'needs_sphere': bool(group.get('sphere')),
            'sphere': sphere,
            'sphere_known': sphere in SPHERES,
            # What the sphere allows up to the rating taken (capped at five).
            'sphere_abilities': sphere_levels[:max(0, min(level, len(sphere_levels)))],
            'text': text.strip(),
            'missing': missing_reason(group, text, sphere),
        })
    return rows


def missing_reason(group: dict[str, Any], text: str, sphere: str) -> str:
    """'' when complete, else what is missing."""
    gaps = []
    if not (text or '').strip():
        gaps.append('write-up')
    if group.get('sphere') and sphere not in SPHERES:
        gaps.append('sphere')
    return ' and '.join(gaps)


def missing_stories(char_data: Any) -> list[str]:
    """Group keys that still need a write-up (or sphere) before submission."""
    return [row['key'] for row in review_rows(char_data) if row['missing']]
