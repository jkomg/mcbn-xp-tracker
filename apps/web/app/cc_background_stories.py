"""Background write-ups the character creator requires before submission (#494).

The groups, their prompts and which need an influence sphere live in
packages/rules/background_stories.json; the spheres in influence_spheres.json.
The creator reads the same files, so the wizard and this submit check agree on
what is required. A draft stores answers in ``character_data['background_stories']``
as ``{group_key: {'text': str, 'sphere': str}}``.
"""

from __future__ import annotations

from typing import Any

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


def _picks(char_data: dict) -> list[dict]:
    picks: list[dict] = []
    for key in _PICK_LISTS:
        value = char_data.get(key)
        if isinstance(value, list):
            picks.extend(p for p in value if isinstance(p, dict))
    predator = char_data.get('predatorType')
    if isinstance(predator, dict) and isinstance(predator.get('pickedMeritsAndFlaws'), list):
        picks.extend(p for p in predator['pickedMeritsAndFlaws'] if isinstance(p, dict))
    picks.extend(predator_type_grants(char_data))
    return picks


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


def roster_backgrounds(char_data: Any) -> list[tuple[str, int]]:
    """(name, dots) for every background approval should put on the roster:
    the sheet's backgrounds plus backgrounds the predator type grants, at the
    higher rating when both name one.

    A sheet background with an unreadable rating raises, as approval always
    has, so a damaged draft is refused rather than approved without it.
    Malformed grants are skipped: predator_type_grants() already filters them.
    """
    if not isinstance(char_data, dict):
        return []
    dots: dict[str, int] = {}

    def add(name: str, level: int) -> None:
        if name and level > 0:
            dots[name] = max(dots.get(name, 0), level)

    for bg in char_data.get('backgrounds') or []:
        add((bg.get('name') or '').strip(), int(bg.get('level') or 0))
    for grant in predator_type_grants(char_data):
        if grant.get('background') is True:
            add(grant['name'].strip(), grant['level'])
    return list(dots.items())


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
    for pick in _picks(char_data):
        group = _GROUP_BY_NAME.get(pick.get('name'))
        if group is None:
            continue
        entry = found.setdefault(group['key'], {'group': group, 'picks': [], 'level': 0})
        level = pick.get('level') if isinstance(pick.get('level'), int) else 0
        if not any(p['name'] == pick['name'] for p in entry['picks']):
            entry['picks'].append({'name': pick['name'], 'level': level})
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
