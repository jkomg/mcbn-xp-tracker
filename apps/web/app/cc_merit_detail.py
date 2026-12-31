"""The ``detail`` a merit or flaw carries on a creator sheet (#475, #482).

Two kinds. Ingrained Discipline carries a Discipline (#475); the draft JSON is
client-authored, so that detail is only shown when it is one of the known
Discipline names (packages/rules/discipline_names.json, which a character-app
test keeps equal to the creator's list).

The merits and flaws in packages/rules/merit_flaw_details.json (Folkloric Bane,
Grief Phobia, ...) mean nothing without a short player-written subject, and a
player's submit is refused while one is missing (#482). That text is free, so it
is cleaned wherever it is shown or exported: control characters and the
``strip_characters`` in that file are removed (markdown, Discord mentions and
the wiki sheet's ``<!-- -->`` markers all need one of them) and it is capped at
``max_length``. Templates escape it as HTML on top of that.
"""
from __future__ import annotations

import re
from typing import Any

from .cc_normalize import scrub_unencodable_text
from .shared_contract import load_json

_DISCIPLINE_NAMES: frozenset[str] = frozenset(load_json('packages/rules/discipline_names.json')['names'])
# In the file's own order, for a picker.
DISCIPLINE_OPTIONS: tuple[str, ...] = tuple(load_json('packages/rules/discipline_names.json')['names'])

_DETAIL_RULES = load_json('packages/rules/merit_flaw_details.json')
DETAIL_MAX_LENGTH: int = _DETAIL_RULES['max_length']
_STRIP_TABLE = {ord(c): ' ' for c in _DETAIL_RULES['strip_characters']}
# Names needing a text detail, with the prompt the creator shows for each. Most are typed
# freely; four (Inherited Bane, Baneful Blood, Clan Curse, Discipline Affinity) are picked
# from a list in the creator but stored and shown as the same cleaned text.
DETAIL_PROMPTS: dict[str, str] = {i['name']: i['prompt'] for i in _DETAIL_RULES['items']}
# Those the creator keeps under the sheet's ``backgrounds`` rather than ``merits``.
_BACKGROUND_NAMES: frozenset[str] = frozenset(i['name'] for i in _DETAIL_RULES['items'] if i.get('background'))

_CONTROL_OR_SPACE = re.compile(r'[\s\x00-\x1f\x7f-\x9f\u2028\u2029\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]+')


def needs_text_detail(name: Any) -> bool:
    return isinstance(name, str) and name in DETAIL_PROMPTS


def clean_text_detail(raw: Any) -> str:
    """A text detail (typed, or a list pick stored as text) as it is shown: markup
    characters and control/line characters become spaces, runs of whitespace one
    space, ends trimmed, capped at DETAIL_MAX_LENGTH. '' for anything that is not a
    string.
    """
    if not isinstance(raw, str):
        return ''
    text = _CONTROL_OR_SPACE.sub(' ', raw.translate(_STRIP_TABLE)).strip()
    return text[:DETAIL_MAX_LENGTH].rstrip()


def clean_detail(item: Any) -> str:
    """The detail of a merit/flaw dict that may be shown: cleaned free text for a
    name in the detail list, or a known Discipline name (Ingrained Discipline);
    else ''."""
    if not isinstance(item, dict):
        return ''
    detail = item.get('detail')
    if needs_text_detail(item.get('name')):
        return clean_text_detail(detail)
    return detail if isinstance(detail, str) and detail in _DISCIPLINE_NAMES else ''


def with_detail(item: Any) -> str:
    """'Name (Detail)' for display, or just the name; the name is returned as saved.

    Lone surrogates (a sheet stored before they were refused, #555) become U+FFFD,
    so a page that shows the row still encodes. For display only.
    """
    name = item.get('name', '?') if isinstance(item, dict) else '?'
    detail = clean_detail(item)
    return scrub_unencodable_text(f'{name} ({detail})' if detail else str(name))


# ── Details a submission needs (#482) ────────────────────────────────────────

def _detail_items(char_data: Any) -> list[dict]:
    """Every entry on the sheet that is on the detail list, wherever it sits: the
    sheet's merits, flaws and backgrounds and what the predator type let the
    player pick (a Folkloric Bane from Osiris, say). What a predator type
    grants outright (predator_type_grants) names its own subject and is not here."""
    if not isinstance(char_data, dict):
        return []
    lists: list[Any] = [char_data.get(key) for key in ('backgrounds', 'merits', 'flaws')]
    predator = char_data.get('predatorType')
    if isinstance(predator, dict):
        lists.append(predator.get('pickedMeritsAndFlaws'))
    return [item for lst in lists if isinstance(lst, list)
            for item in lst if isinstance(item, dict) and needs_text_detail(item.get('name'))]


def _detail_purchases(char_data: Any) -> list[dict]:
    """Starting XP purchases of a merit that needs a detail (cc_xp_purchases)."""
    purchases = char_data.get('cc_xp_purchases') if isinstance(char_data, dict) else None
    return [p for p in purchases if isinstance(p, dict) and p.get('kind') in ('merit', 'background')
            and needs_text_detail(p.get('name'))] if isinstance(purchases, list) else []


def _sheet_list(name: str) -> str:
    """The sheet list the creator keeps this item in (ccPurchases.ts buyOne:
    ``isBackground(name) ? "backgrounds" : "merits"``, whatever the purchase's kind)."""
    return 'backgrounds' if name in _BACKGROUND_NAMES else 'merits'


def _sheet_entry(char_data: dict, name: str) -> dict | None:
    """The entry in the list a replay of a purchase of ``name`` works on."""
    entries = char_data.get(_sheet_list(name))
    for item in entries if isinstance(entries, list) else []:
        if isinstance(item, dict) and item.get('name') == name:
            return item
    return None


def holds_detail_items(char_data: Any) -> bool:
    """Whether the sheet holds anything the detail check applies to, a Starting
    XP purchase of one included."""
    return bool(_detail_items(char_data)) or bool(_detail_purchases(char_data))


def detail_problems(char_data: Any) -> list[str]:
    """What is wrong with the details on a sheet, one line per entry; [] when fine.

    A detail is wrong when it is not a string, is blank (or nothing but
    characters that are removed), or is longer than DETAIL_MAX_LENGTH.
    """
    problems: list[str] = []

    def add(problem: str) -> None:
        if problem not in problems:
            problems.append(problem)

    def check(name: str, raw: Any) -> bool:
        if not isinstance(raw, str) or not clean_text_detail(raw):
            add(f'{name} needs an answer to "{DETAIL_PROMPTS[name]}"')
        elif len(raw.strip()) > DETAIL_MAX_LENGTH:
            add(f'{name} has a detail over {DETAIL_MAX_LENGTH} characters')
        else:
            return True
        return False

    for item in _detail_items(char_data):
        check(item['name'], item.get('detail'))

    # What the creator replays (ccPurchases.ts): withoutCcPurchases unwinds the
    # purchases in the list named by their kind and buyOne rebuilds each in the
    # list for its name (_sheet_list), from whichever detail is to hand, in an
    # order the server cannot rely on. So every purchase of one of these, a raise
    # of an item already held included (the creator copies the held detail onto
    # it), must be recorded under the kind that matches its list, have an entry
    # there, and carry a valid detail equal to the entry's once cleaned. Then
    # every replay path ends with the same valid detail.
    for purchase in _detail_purchases(char_data):
        name = purchase['name']
        kind = 'background' if _sheet_list(name) == 'backgrounds' else 'merit'
        entry = _sheet_entry(char_data, name)
        if purchase.get('kind') != kind:
            add(f'{name} was bought with Starting XP under the wrong kind ({kind} expected)')
        elif entry is None:
            add(f'{name} was bought with Starting XP but is not on the sheet')
        elif check(name, purchase.get('detail')) \
                and clean_text_detail(purchase.get('detail')) != clean_text_detail(entry.get('detail')):
            add(f'{name} has a different detail on the sheet and in its Starting XP purchase')
    return problems


def detail_submit_problem(char_data: Any) -> tuple[str, str, list[str]] | None:
    """The reason a player's submission is refused over missing details, or None.

    Returns ``(code, message, problems)``. Like the Ingrained Discipline check it
    binds a player's submit and their later saves to a draft in review; staff
    editing a sheet are not held to it.
    """
    problems = detail_problems(char_data)
    if not problems:
        return None
    return ('missing_merit_detail',
            'Some merits and flaws need a detail before they can be submitted: '
            f'{"; ".join(problems)}. Fill them in on the Freebies step '
            '(or the Predator Type step for ones it gave you), then submit again.',
            problems)


def predator_pick_items(char_data: Any) -> list[dict]:
    """What the player picked at the predator type, for staff and sheet pages:
    ``{'name', 'level', 'type', 'label'}`` each, ``label`` being 'Name (detail)'."""
    predator = char_data.get('predatorType') if isinstance(char_data, dict) else None
    picks = predator.get('pickedMeritsAndFlaws') if isinstance(predator, dict) else None
    out = []
    for item in picks if isinstance(picks, list) else []:
        if isinstance(item, dict) and isinstance(item.get('name'), str):
            entry = {'name': item['name'], 'level': item.get('level'),
                     'type': 'flaw' if item.get('type') == 'flaw' else 'merit',
                     'label': with_detail(item)}
            # The creator's link to the background a flaw modifies (#264); the
            # sheet pages check it (background_owners.py) before showing it.
            if isinstance(item.get('background'), str):
                entry['background'] = item['background']
            if 'belongs_to' in item:        # background_owners.py
                entry['belongs_to'] = item['belongs_to']
            out.append(entry)
    return out


def detail_review_flags(char_data: Any) -> list[str]:
    """Warnings for staff: an entry that needs a detail has none (drafts submitted
    before the check existed, or edited in the staff draft editor)."""
    return [f'{p}.' for p in detail_problems(char_data)]


# ── Ingrained Discipline (#475) ──────────────────────────────────────────────
# Book: needs three or more levels in the Discipline and the Storyteller's
# consent; typically limited to clan Disciplines (Caitiff are not), which a
# Storyteller may waive; only one may be taken. A player's submit enforces all
# but the consent (ingrained_submit_problem); consent and the waiver belong to
# staff, who can set any Discipline by editing the approved sheet.

INGRAINED_DISCIPLINE = 'Ingrained Discipline'
INGRAINED_MIN_DOTS = 3
# A Thin-blood has no clan Disciplines. With the Thin-blood merit Discipline
# Affinity they may name a Discipline they hold at 3+ (owner ruling); the sheet
# does not record which Discipline the merit opens, so any but Thin-Blood
# Alchemy counts.
THIN_BLOOD_AFFINITY_MERIT = 'Discipline Affinity'
_THIN_BLOOD_ALCHEMY = 'thin-blood alchemy'

_CLAN_DISCIPLINES: dict[str, set[str]] = {
    clan.lower(): set(names)
    for clan, names in load_json('packages/rules/clan_disciplines.json')['clans'].items()
}


def _ingrained_flaws(char_data: Any) -> list[dict]:
    flaws = char_data.get('flaws') if isinstance(char_data, dict) else None
    return [f for f in flaws or [] if isinstance(f, dict) and f.get('name') == INGRAINED_DISCIPLINE]


def rating_power_count(char_data: Any, discipline_key: str) -> int:
    """Powers that count toward a Discipline's rating, as the creator counts it
    (ccPurchases.disciplineRating): those held in it, less any bought through
    Ingrained Discipline (``source: "ingrained"``), which do not change the rating (#530)."""
    held = char_data.get('disciplines') if isinstance(char_data, dict) else None
    return sum(1 for p in held if isinstance(p, dict) and p.get('discipline') == discipline_key
               and p.get('source') != 'ingrained') if isinstance(held, list) else 0


def _held_dots(char_data: dict, discipline_key: str) -> int:
    """Powers held in a Discipline: its rating, as the creator counts it."""
    return rating_power_count(char_data, discipline_key)


def _is_thin_blood(char_data: dict) -> bool:
    return str(char_data.get('clan') or '').lower() == 'thin-blood'


def _has_affinity(char_data: dict) -> bool:
    merits = char_data.get('merits')
    return any(isinstance(m, dict) and m.get('name') == THIN_BLOOD_AFFINITY_MERIT
               for m in merits) if isinstance(merits, list) else False


def _is_clan_discipline(char_data: dict, discipline_key: str) -> bool:
    """Open to Ingrained Discipline by clan (or, for a Thin-blood, by Discipline Affinity).

    Caitiff "experience no such limitation": their entry in clan_disciplines.json
    already lists every Discipline open to them (not Thin-Blood Alchemy), so the
    same lookup covers them and matches the creator's picker. A Thin-blood needs
    Discipline Affinity, and never qualifies in Thin-Blood Alchemy.
    """
    if _is_thin_blood(char_data):
        return _has_affinity(char_data) and discipline_key != _THIN_BLOOD_ALCHEMY
    clan = str(char_data.get('clan') or '').lower()
    return discipline_key in _CLAN_DISCIPLINES.get(clan, set())


def ingrained_submit_problem(char_data: Any) -> tuple[str, str] | None:
    """The first reason a player's submission is refused over Ingrained Discipline, or None.

    Returns ``(code, message)``. Checked on the player's submit only: staff
    editing a sheet, and the review warnings below, are not bound by it (the
    Storyteller may waive the clan limit).
    """
    flaws = _ingrained_flaws(char_data)
    if not flaws:
        return None
    if any(not clean_detail(f) for f in flaws):
        return ('missing_ingrained_discipline',
                'Ingrained Discipline needs a Discipline chosen. Pick one on the '
                'Freebies step, then submit again.')
    if len(flaws) > 1:
        return ('multiple_ingrained_disciplines',
                'You can only take one Ingrained Discipline flaw. Remove the extra '
                'one on the Freebies step, then submit again.')
    detail = clean_detail(flaws[0])
    key = detail.lower()
    dots = _held_dots(char_data, key)
    if dots < INGRAINED_MIN_DOTS:
        return ('ingrained_discipline_too_low',
                f'Ingrained Discipline names {detail}, but you have {dots} dot'
                f'{"" if dots == 1 else "s"} in it and need {INGRAINED_MIN_DOTS} or more. '
                'Choose another Discipline or remove the flaw on the Freebies step, '
                'then submit again.')
    if not _is_clan_discipline(char_data, key):
        if _is_thin_blood(char_data):
            return ('ingrained_discipline_thin_blood',
                    f'Ingrained Discipline names {detail}, but a Thin-blood needs the Discipline '
                    'Affinity merit to take it, and cannot name Thin-Blood Alchemy. Take the merit '
                    'or choose another Discipline, or remove the flaw on the Freebies step, then '
                    'submit again. A Storyteller can waive this after approval.')
        return ('ingrained_discipline_not_clan',
                f'Ingrained Discipline names {detail}, which is not a clan Discipline '
                'for your clan. Choose a clan Discipline or remove the flaw on the '
                'Freebies step, then submit again. A Storyteller can waive this after '
                'approval.')
    return None


def ingrained_consent_discipline(char_data: Any) -> str | None:
    """What staff are asked to consent to: every Ingrained Discipline entry's Discipline.

    None without the flaw; otherwise the chosen Disciplines joined by ', ' (so two
    entries show both), or '' if none is chosen. A draft holding the flaw is not
    approved until a Storyteller ticks the consent box on the review page.
    """
    flaws = _ingrained_flaws(char_data)
    if not flaws:
        return None
    return ', '.join(d for d in (clean_detail(f) for f in flaws) if d)


def ingrained_review_flags(char_data: Any) -> list[str]:
    """Warnings for staff: the Discipline has under 3 dots, is not a clan Discipline, or there are several.

    For drafts submitted before the submit check existed, and drafts changed in the
    staff draft editor (/st/draft/<id>), which is not held to it. A player's later
    save of a draft in review is checked too (cc_update_draft).

    Read-only; neither blocks approval, since the Storyteller may waive the clan limit.
    """
    flaws = _ingrained_flaws(char_data)
    flags: list[str] = []
    if len(flaws) > 1:
        flags.append('More than one Ingrained Discipline flaw; only one is allowed.')
    for flaw in flaws:
        detail = clean_detail(flaw)
        if not detail:
            flags.append('Ingrained Discipline has no Discipline chosen.')
            continue
        key = detail.lower()
        dots = _held_dots(char_data, key)
        if dots < INGRAINED_MIN_DOTS:
            flags.append(f'Ingrained Discipline names {detail}, which has {dots} dot'
                         f'{"" if dots == 1 else "s"} (needs {INGRAINED_MIN_DOTS}+).')
        if not _is_clan_discipline(char_data, key):
            if _is_thin_blood(char_data):
                flags.append(f'Ingrained Discipline names {detail}; a Thin-blood needs Discipline '
                             'Affinity for it, and not in Thin-Blood Alchemy. '
                             'Approve only if you waive the limit.')
            else:
                flags.append(f'Ingrained Discipline names {detail}, which is not a clan Discipline '
                             f'for {char_data.get("clan") or "a character with no clan"}. '
                             'Approve only if you waive the limit.')
    return flags


# ── Audit of detail changes (#531) ───────────────────────────────────────────

def _details_by_name(char_data: Any) -> dict[str, list[str]]:
    """Name -> the cleaned details held under it, sorted, for every merit, flaw
    and background that carries one (a Discipline or free text) and every
    predator-type pick. Only what is shown, so unknown values read as nothing."""
    out: dict[str, list[str]] = {}
    if not isinstance(char_data, dict):
        return out
    lists: list[Any] = [char_data.get(key) for key in ('backgrounds', 'merits', 'flaws')]
    predator = char_data.get('predatorType')
    if isinstance(predator, dict):
        lists.append(predator.get('pickedMeritsAndFlaws'))
    for lst in lists:
        for item in lst if isinstance(lst, list) else []:
            if not isinstance(item, dict) or not isinstance(item.get('name'), str):
                continue
            if needs_text_detail(item['name']) or item['name'] == INGRAINED_DISCIPLINE:
                out.setdefault(item['name'], []).append(clean_detail(item))
    return {name: sorted(details) for name, details in out.items()}


def detail_changes(before: Any, after: Any) -> list[str]:
    """One line per merit or flaw whose detail differs between two sheets, e.g.
    ``Ingrained Discipline: Auspex -> Potence``, for the audit entry of a staff
    save (#531). The details are the cleaned, length-capped ones the sheet shows,
    never the sheet itself. [] when none changed."""
    old, new = _details_by_name(before), _details_by_name(after)
    changes = []
    for name in sorted(set(old) | set(new)):
        if old.get(name, []) != new.get(name, []):
            was = ', '.join(old.get(name, [])) or 'none'
            now = ', '.join(new.get(name, [])) or 'none'
            changes.append(f'{name}: {was} -> {now}')
    return changes


# ── Details staff set on a Realm of Darkness import (#532) ──────────────────
# The RoD export has no field for a merit or flaw's detail (the importer reads
# only name, rating, description and notes), so an imported Ingrained Discipline
# or Folkloric Bane arrives with none. Staff set it on the import review page,
# before approving.

_IMPORT_DETAIL_LISTS = ('backgrounds', 'merits', 'flaws')


def import_detail_slots(char_data: Any) -> list[dict]:
    """The entries of a sheet that take a detail, for the import review form.

    One dict per entry: ``field`` (the form field, ``detail_<list>_<index>``),
    ``list``, ``index``, ``name``, ``current`` (the detail shown now, '' if none),
    ``discipline`` (True when it is picked from the Disciplines, i.e. Ingrained
    Discipline) and ``prompt`` (what a free-text detail answers).
    """
    slots: list[dict] = []
    if not isinstance(char_data, dict):
        return slots
    for key in _IMPORT_DETAIL_LISTS:
        entries = char_data.get(key)
        for index, item in enumerate(entries if isinstance(entries, list) else []):
            if not isinstance(item, dict):
                continue
            name = item.get('name')
            discipline = name == INGRAINED_DISCIPLINE
            if not discipline and not needs_text_detail(name):
                continue
            slots.append({'field': f'detail_{key}_{index}', 'list': key, 'index': index,
                          'name': name, 'current': clean_detail(item), 'discipline': discipline,
                          'prompt': '' if discipline else DETAIL_PROMPTS[name]})
    return slots


def apply_import_details(char_data: Any, form: Any) -> tuple[list[str], list[str]]:
    """Set the details a staff member posted on an import's sheet, in place.

    ``form`` maps field names (see import_detail_slots) to text. A field that is
    absent or blank leaves its entry alone, and so does a field naming no entry.
    Ingrained Discipline takes only a known Discipline name; any other takes free
    text of at most DETAIL_MAX_LENGTH characters that is not empty once cleaned
    (clean_text_detail).

    Returns ``(errors, changes)``: one line per refused value, and one per entry
    whose detail differs, naming the entry (``merits[2] Linguistics (rating 1):
    French -> German``) so two entries of one name are told apart. When ``errors``
    is not empty nothing has been changed.
    """
    errors: list[str] = []
    pending: list[tuple[dict, str, str]] = []
    for slot in import_detail_slots(char_data):
        raw = form.get(slot['field'])
        if not isinstance(raw, str) or not raw.strip():
            continue
        raw = raw.strip()
        if slot['discipline']:
            if raw not in _DISCIPLINE_NAMES:
                errors.append(f'{slot["name"]}: "{clean_text_detail(raw)}" is not a known Discipline')
                continue
            value = raw
        else:
            value = clean_text_detail(raw)
            if not value:
                errors.append(f'{slot["name"]} needs an answer to "{slot["prompt"]}"')
                continue
            if len(raw) > DETAIL_MAX_LENGTH:
                errors.append(f'{slot["name"]} has a detail over {DETAIL_MAX_LENGTH} characters')
                continue
        if value == slot['current']:
            continue
        item = char_data[slot['list']][slot['index']]
        label = f'{slot["list"]}[{slot["index"]}] {slot["name"]} (rating {item.get("level", 0)})'
        pending.append((item, value, f'{label}: {slot["current"] or "none"} -> {value}'))
    if errors:
        return errors, []
    for item, value, _ in pending:
        item['detail'] = value
    return [], [line for _, _, line in pending]
