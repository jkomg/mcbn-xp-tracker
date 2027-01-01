"""Character sheet patching: apply approved spends to CharacterDraft.character_data.

Called after spend approval to keep the living character sheet up to date.
Also updates the character's wiki page body with a regenerated stats section.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import unicodedata
from datetime import datetime, timezone
from typing import Any, NamedTuple

from .background_owners import (entries, less_lost_grants, made_by_a_named_request, named_dots, new_entry_fields,
                                own_id, raised_grant, remove_entry, required_kind, settle, spend_entries,
                                spend_owner_choice, spend_owner_label, spend_owner_problem, spend_owner_text,
                                split_name)
from .cc_background_stories import predator_type_grants
from .cc_merit_detail import clean_detail
from .cc_mystic_of_the_void import MYSTIC_OF_THE_VOID, mystic_powers_display
from .cc_normalize import scrub_unencodable_text, unencodable_text_problem
from .looks import became, entry_fields, left_of, level_down, look, request_problem, upgraded_entries
from .mystic_spend import (chosen_powers, is_merit, is_mystic_spend, mystic_spend_notes, mystic_spend_problem, record_powers,
                           restore_powers)

logger = logging.getLogger(__name__)


def _normalize_skill_key(name: str) -> str:
    """Canonical skill-dict key: lowercase, spaces collapsed to underscores.

    Matches the fixed key lists player/sheet.html iterates (e.g. 'animal_ken')
    and the client-side lookup in character.html's JS — a plain .lower() with
    no space handling fails every multiword skill.
    """
    return re.sub(r'\s+', '_', (name or '').strip().lower())


def _skill_key(skills: Any, name: str) -> str:
    """The key of the sheet's ``skills`` dict that holds the skill ``name`` (#591).

    ONE lookup for every read and write of a skill's rating (the stale-rating guard, the
    patch, the reverse patch, the rating read), so they cannot disagree about which entry
    is meant. A multi-word skill is "animal ken" in the creator's sheet and "animal_ken" in
    others (what the sheet template and specialties use); names compare by
    ``_normalize_skill_key`` (case, whitespace, underscores), and the key the sheet already
    has wins, the underscore one first if a sheet somehow has both. A skill the sheet does
    not hold yet is stored under the normalised, underscore key.
    """
    wanted = _normalize_skill_key(name)
    held = [k for k in skills if isinstance(k, str)] if isinstance(skills, dict) else []
    if wanted in held:
        return wanted
    return next((k for k in held if _normalize_skill_key(k) == wanted), wanted)


def _merge_cc_specialties(data: dict) -> None:
    """Merge CC-format skillSpecialties (list of {skill, name}) into the
    skill_specialties dict in-place, if skill_specialties isn't already set.

    Mirrors the specialty-merge half of player.py's _normalize_sheet_data
    (that function delegates here) so validation/patch logic sees the same
    specialties a rendered sheet would — otherwise a specialty recorded only
    in CC's list format looks unrated/absent to character_skill_rating and
    character_has_specialty, and once a Skill Specialty patch creates
    skill_specialties from scratch, _normalize_sheet_data's own
    'if not already present' guard permanently stops deriving from the CC
    list, silently orphaning any specialties that were only ever there.
    """
    if 'skill_specialties' in data:
        return
    cc_specs = list(data.get('skillSpecialties') or [])
    predator = data.get('predatorType')
    if isinstance(predator, dict):
        cc_specs = cc_specs + list(predator.get('pickedSpecialties') or [])
    merged: dict[str, list[str]] = {}
    for item in cc_specs:
        if isinstance(item, dict):
            skill = _normalize_skill_key(item.get('skill', ''))
            name = item.get('name', '').strip()
            if skill and name:
                merged.setdefault(skill, []).append(name)
    if merged:
        data['skill_specialties'] = merged

_DISCIPLINE_CATEGORIES = frozenset({
    'Discipline (In-Clan)',
    'Discipline (Out-of-Clan)',
    'Caitiff Discipline',
    'Ghoul Discipline',
})

# Powers bought through the Ingrained Discipline flaw (#530); kept out of
# _DISCIPLINE_CATEGORIES because they never change the Discipline's rating.
INGRAINED_CATEGORY = 'Ingrained Discipline power'
INGRAINED_SOURCE = 'ingrained'

_SKILL_CATEGORIES = frozenset({'Skill', 'New Skill'})

# Fixed-trait "vital" categories: the category itself names the trait, and the
# sheet stores it as a plain scalar rather than an entry in a named collection.
# Maps spend category -> character_data field. Mirrored client-side by
# FIXED_TRAIT_CATEGORIES in player/character.html.
_VITAL_SHEET_FIELDS = {
    'Humanity': 'humanity',
    'Blood Potency': 'bloodPotency',
}

# Advantages (Merits/Backgrounds) that track a required sub-category/faction
# via a parenthetical suffix on the plain sheet name — e.g. "Status (Tremere)"
# is the existing informal convention already present in sheet data, not a
# new field. Maps lowercased trait_name -> player-facing label for that
# sub-category (used by later PRs' form UI/staff-review display). Adding a
# future trigger trait is a one-line change here; deliberately scoped to
# Status only for now — Contacts/Mentor/Allies/Retainer are out of scope.
_SUBCATEGORY_ADVANTAGES = {
    'status': 'Faction / Group',
}


def subcategory_label_for_trait(trait_name: str, spend_category: str | None = None,
                                power_name: str = '') -> str | None:
    """Return the sub-category label (e.g. 'Faction / Group') for a trigger

    trait like 'Status', or None if trait_name isn't one of
    _SUBCATEGORY_ADVANTAGES, or spend_category isn't
    'Advantage (Merit/Background)'. Used by staff-facing templates to
    distinguish a Discipline power_name (e.g. "Auspex 3") from a structured
    Advantage sub-category value (e.g. "Tremere") stored in the same
    power_name field.

    The category gate matters because trait_name is free text: a Discipline
    spend whose trait_name happens to be typed as "Status" (a power name,
    not the Status advantage) must not be mislabeled as a Faction/Group.

    Skill Specialty uses the same power_name field for the specialty name.
    Unlike Advantage sub-categories, the trigger here is the category alone
    (spend_category == 'Skill Specialty') — the skill name in trait_name
    varies freely, so there's no fixed trait-name set to key off, and the
    category itself is already unambiguous.
    """
    if spend_category == 'Skill Specialty':
        return 'Specialty'
    if spend_category != 'Advantage (Merit/Background)':
        return None
    if is_mystic_spend(spend_category, trait_name):
        return 'Powers chosen' if power_name else None
    label = _SUBCATEGORY_ADVANTAGES.get((trait_name or '').strip().lower())
    # Any other advantage may say there which background it belongs to (background_owners.py).
    return label or spend_owner_label(trait_name, power_name) or None


def _spend_advantages(data: dict, trait_name: str, power_name: str) -> list[dict]:
    """The backgrounds and merits an advantage spend may mean, the sheet's order kept.

    THE one lookup for the stale-rating guard, the name correction and the patch, so they
    cannot disagree. Entries of the effective name; where a character has the same item for
    two owners (a Library in each Haven), only those of the owner the spend names.
    """
    return _named_advantages(data, trait_name, power_name) or upgraded_entries(data, trait_name)


def _named_advantages(data: dict, trait_name: str, power_name: str) -> list[dict]:
    """Those of its own name: a Stunning that is still Beautiful is not one."""
    return spend_entries(data, trait_name, power_name, _effective_advantage_name(trait_name, power_name))


_SHEET_MARKER_START = '<!-- CHARACTER_SHEET -->'
_SHEET_MARKER_END = '<!-- /CHARACTER_SHEET -->'

_DOT = '\u25cf'
_EMPTY = '\u25cb'


def stage_character_patch(spend) -> bool:
    """Stage an approved spend's patch on the session — NO commit, errors raise.

    For the approval routes (#577): the status change, this patch, a coterie
    background transfer and the audit row have to land in one commit, so the
    caller owns the commit and rolls everything back if this raises. Returns
    True if the draft was found and changed, False if there was nothing to
    change (no draft, unparsable data, unencodable text, no matching entry) —
    the approval stands in that case and staff are warned.
    """
    return _do_patch(spend)


def patch_character_draft(spend) -> bool:
    """Apply an approved spend's patch and commit it on its own.

    Errors are logged but never raised. NOT for approving a spend: that has to
    use stage_character_patch inside the approval's one commit (#577), because
    this commits separately and swallows a failure.
    """
    try:
        patched = _do_patch(spend)
        from app.db import db
        db.session.commit()
        return patched
    except Exception as exc:
        logger.warning('character_sheet patch failed for %s: %s', spend.character_name, exc)
        return False


def _find_character_wiki_page(character_name: str):
    """The character's wiki page: the one 'characters' page titled with the name, in
    any capital; two pages that differ only by capitals and none exactly the name's
    gives None (#602) rather than a guess."""
    from app.db import WikiPage
    from app.name_match import name_matches, pick_by_name

    pages = WikiPage.query.filter(
        WikiPage.category == 'characters',
        name_matches(WikiPage.title, character_name),
    ).order_by(WikiPage.slug).all()
    return pick_by_name(pages, character_name, lambda p: p.title)


def _find_approved_draft(character_name: str):
    """Return the roster character's approved CharacterDraft row, or None."""
    from app.db import CharacterDraft
    from app.name_match import find_character

    char_row = find_character(character_name)
    if not char_row:
        return None

    return CharacterDraft.query.filter_by(
        roster_character_id=char_row.id,
        status='approved',
    ).first()


def _load_approved_sheet_data(character_name: str) -> dict | None:
    """Load the character_data JSON off the roster character's approved draft.

    Returns None if there's no roster character, no approved draft, or the
    stored JSON doesn't parse — any of which just means there's nothing to
    check/patch against.
    """
    draft = _find_approved_draft(character_name)
    if not draft or not draft.character_data:
        return None

    try:
        data = json.loads(draft.character_data)
    except (json.JSONDecodeError, TypeError):
        return None
    _merge_cc_specialties(data)
    return data


def _effective_advantage_name(trait_name: str, power_name: str) -> str:
    """Compute the sheet-storage/match name for an Advantage (Merit/Background) spend.

    Some Advantages (see _SUBCATEGORY_ADVANTAGES) track a required
    sub-category/faction via a parenthetical suffix on the plain name, e.g.
    "Status (Tremere)" — this is the existing informal convention already
    present in sheet data, not a new field. When the trait is one of these
    and a sub-category is given via power_name (dual-purpose: discipline
    power name OR advantage sub-category), fold it into the name. Otherwise
    (legacy calls with no power_name, or non-triggering traits) the plain
    trait_name is used unchanged.
    """
    trait_name = (trait_name or '').strip()
    power_name = (power_name or '').strip()
    if power_name and trait_name.lower() in _SUBCATEGORY_ADVANTAGES:
        return f'{trait_name} ({power_name})'
    return trait_name


def character_skill_rating(character_name: str, skill_name: str) -> int:
    """Return the character's current dot rating for a skill (0 if unrated/unknown).

    Reads the approved sheet's `skills` dict, keyed the same way `_apply_patch`
    stores it (lowercased skill name) — the source of truth for the
    "skill must be rated >= 1" gate on Skill Specialty purchases, not a
    client-supplied value.
    """
    data = _load_approved_sheet_data(character_name)
    if data is None:
        return 0
    try:
        skills = data.get('skills')
        return int(skills.get(_skill_key(skills, skill_name), 0)) if isinstance(skills, dict) else 0
    except (TypeError, ValueError):
        return 0


def character_vital_rating(character_name: str, category: str) -> int | None:
    """Return the sheet's current rating for a fixed-trait vital, or None.

    Covers the categories in _VITAL_SHEET_FIELDS (Humanity, Blood Potency) —
    the ones whose trait is fixed by the category itself and stored as a plain
    scalar on the sheet, so the current rating is unambiguous with no name
    matching involved.

    None means "cannot be determined" — a different category, no roster
    character, no approved draft, unparseable JSON, or the field simply absent
    from the sheet. Callers must treat None as "skip the check" rather than
    zero: a character with no imported sheet must still be able to submit
    spends, and `data.get(field)` returning None is not the same as a sheet
    that genuinely records 0.
    """
    field = _VITAL_SHEET_FIELDS.get(category)
    if field is None:
        return None
    data = _load_approved_sheet_data(character_name)
    if data is None:
        return None
    raw = data.get(field)
    if raw is None:
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


_TRADE_PRICED_CATEGORIES = frozenset({'Discipline (Out-of-Clan)', 'Caitiff Discipline'})


def trade_among_equals_discipline(character_name: str) -> str | None:
    """The Discipline this character's Trade Among Equals prices in-clan (#480),
    lowercase, read off the approved sheet; None when there is none to read."""
    data = _load_approved_sheet_data(character_name)
    if not isinstance(data, dict):
        return None
    from app.cc_xp import trade_among_equals_spend_discipline
    return trade_among_equals_spend_discipline(data)


def priced_spend_category(character_name: str, category: str, trait_name: str) -> str:
    """The category a spend is priced under.

    Trade Among Equals buys its one Low Clan Discipline "as if it was in-clan"
    (#480), so an out-of-clan or Caitiff purchase of that Discipline costs the
    in-clan price, as it does at creation. Every other spend is priced as filed.
    The stored category and the mirrored row stay as the player filed them.
    """
    if category not in _TRADE_PRICED_CATEGORIES:
        return category
    picked = trade_among_equals_discipline(character_name)
    if picked and (trait_name or '').strip().lower() == picked:
        return 'Discipline (In-Clan)'
    return category


def character_has_specialty(character_name: str, skill_name: str, specialty_name: str) -> bool:
    """Return True if the character's approved sheet already has this specialty on this skill."""
    data = _load_approved_sheet_data(character_name)
    if data is None:
        return False
    skill_key = _normalize_skill_key(skill_name)
    specialty_key = (specialty_name or '').strip().lower()
    existing = data.get('skill_specialties', {}).get(skill_key, [])
    if not isinstance(existing, list):
        return False
    return any((s or '').strip().lower() == specialty_key for s in existing)


def advantage_sheet_level(character_name: str, trait_name: str, power_name: str = '') -> int | None:
    """Return the current dot level of an existing Advantage (Merit/Background)
    entry matching trait_name/power_name, or None if there's no such entry.

    Mirrors _apply_patch's own lookup exactly (same effective_name folding,
    same case-insensitive match against both the backgrounds and merits
    arrays) so a caller validating a name *before* patching sees precisely
    the entry the patch would find and overwrite — a prefix-filtered check
    like find_trait_sheet_match's close_matches can miss a casing variant or
    an existing entry outside the submitted name's prefix.
    """
    data = _load_approved_sheet_data(character_name)
    if data is None:
        return None
    return next((item.get('level') for item in _spend_advantages(data, trait_name, power_name)), None)


def _existing_rating(data: dict, category: str, trait_name: str, power_name: str) -> int | None:
    """The rating the sheet already holds for the trait a spend raises, or None.

    ONE lookup for the guard (spend_staleness_problem) and the patch (_apply_patch),
    so they cannot disagree about which entry is meant: the same keys the patch
    writes (lowercased trait name for attributes and skills, the effective
    "Status (Tremere)" name across backgrounds and merits, the fixed vital fields).
    None means the sheet holds no such rating: a first purchase, or a category whose
    spend has no sheet rating (Disciplines and powers, rituals, loresheets,
    specialties, Ingrained powers), which is never stale on this test.
    """
    trait = (trait_name or '').strip()
    if not trait:
        return None
    raw = None
    if category == 'Attribute':
        attrs = data.get('attributes')
        raw = attrs.get(trait.lower()) if isinstance(attrs, dict) else None
    elif category in _SKILL_CATEGORIES:
        skills = data.get('skills')
        raw = skills.get(_skill_key(skills, trait)) if isinstance(skills, dict) else None
    elif category == 'Advantage (Merit/Background)':
        raw = next((item['level'] for item in _spend_advantages(data, trait, power_name)
                    if item.get('level') is not None), None)
    elif category in _VITAL_SHEET_FIELDS:
        raw = data.get(_VITAL_SHEET_FIELDS[category])
    if raw is None or isinstance(raw, bool):
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def spend_staleness_problem(spend) -> str | None:
    """Why this request is out of date against the sheet, or None (#577).

    A request is priced and patched from its `current_dots`, the rating the player
    saw. If the sheet already holds the trait at another rating, an approval would
    charge for the wrong step and overwrite the sheet's progress: two requests for the
    same trait, the later one approved first, then the earlier one. Only categories
    that patch a rating are checked (see _existing_rating); a trait the sheet does not
    hold yet, a sheet that cannot be read, and every other category return None.
    """
    data = _load_approved_sheet_data(spend.character_name)
    if data is None:
        return None
    power_name = (getattr(spend, 'power_name', '') or '').strip()
    held = _existing_rating(data, spend.spend_category, spend.trait_name, power_name)
    if spend.spend_category == 'Advantage (Merit/Background)':
        problem = spend_owner_problem(data, spend.trait_name, power_name)
        if problem:
            return f'{problem}: it is out of date. Deny it and ask the player to submit a new one'
        found = _spend_advantages(data, spend.trait_name, power_name)
        if not spend_owner_text(power_name) and len(found) > 1 and (
                required_kind(spend.trait_name) or split_name(spend.trait_name)[0]):
            # The API does not ask whose, and it may have been clear when this was asked for.
            return (f'{spend.character_name} has more than one {spend.trait_name}, and this request '
                    f'does not say which. Deny it and ask the player to submit a new one from the '
                    f'spend form, which asks')
        if held is None:
            held = named_dots(data, spend.trait_name, power_name)
        if held is None and spend.current_dots and any(
                _name_key(item.get('name')) == _name_key(
                    _effective_advantage_name(spend.trait_name, power_name))
                for field in ('backgrounds', 'merits') for item in _list(data.get(field))
                if isinstance(item, dict)):
            # Approving it would add a second one at new_dots for the price of the raise.
            return (f'{spend.trait_name} on {spend.character_name}\'s sheet belongs to something '
                    f'else than this request says, or does not say what it belongs to. If it is the '
                    f'one meant, set that on Edit Sheet under What Belongs to What. Otherwise '
                    f'deny this and ask the player to submit a new one')
    if held is None or held == spend.current_dots:
        return None
    return (
        f'{spend.trait_name} is already at {held} dot{"s" if held != 1 else ""} on '
        f'{spend.character_name}\'s sheet, but this request was made from '
        f'{spend.current_dots}: it is out of date. Deny it and ask the player to '
        f'submit a new one'
    )


_RITUAL_KINDS = {'Blood Sorcery Ritual': 'ritual', 'Thin-Blood Alchemy Formula': 'formula'}


def _name_key(value) -> str:
    """How sheet names are compared here: trimmed, case-insensitive, any type (a sheet is client-authored)."""
    return str(value or '').strip().lower()


def _list(value) -> list:
    """``value`` if it is a list, else an empty one: a sheet's lists are client-authored."""
    return value if isinstance(value, list) else []


def _level_suffix(level) -> str:
    return f' (level {level})' if isinstance(level, int) and not isinstance(level, bool) else ''


def _living_sheet(character_name: str) -> dict | None:
    """The approved sheet as stored, or None when there is none that can be read."""
    draft = _find_approved_draft(character_name)
    try:
        data = json.loads(draft.character_data) if draft and draft.character_data else None
    except (json.JSONDecodeError, TypeError):
        return None
    return data if isinstance(data, dict) else None


def mystic_request(character_name: str, category: str, trait_name: str, power_name: str,
                   current_dots: int, new_dots: int, approving: bool = False) -> tuple[str, str, str]:
    """``(trait name, powers, problem)`` for a Mystic of the Void request, as it should be
    stored; any other request is returned as it is."""
    if not is_mystic_spend(category, trait_name):
        return trait_name, power_name, ''
    problem = mystic_spend_problem(_living_sheet(character_name), trait_name, power_name, current_dots, new_dots,
                                   approving)
    return MYSTIC_OF_THE_VOID, ', '.join(chosen_powers(power_name)), problem


def looks_request_problem(character_name: str, category: str, trait_name: str, current_dots: int, new_dots: int) -> str:
    """Why a request for Beautiful or Stunning cannot stand, or ''."""
    if category != 'Advantage (Merit/Background)' or not look(trait_name):
        return ''
    return request_problem(_load_approved_sheet_data(character_name), trait_name, current_dots, new_dots)


def held_loresheet_dot(character_name: str, trait_name: str, dot: int) -> str | None:
    """The loresheet dot a request asks for, in words, when the sheet already holds it."""
    data = _load_approved_sheet_data(character_name)
    return _held_loresheet_dot(data, trait_name, dot) if data is not None else None


def mystic_notes(spend) -> list[str]:
    """What staff reviewing a Mystic of the Void request are asked to look at."""
    return mystic_spend_notes(_living_sheet(spend.character_name), spend.power_name, spend.new_dots) \
        if is_mystic_spend(spend.spend_category, spend.trait_name) else []


def already_held_purchase(spend) -> str | None:
    """What the sheet already holds that this spend would buy a second time, or None (#590).

    The owner ruled (#528, Q23) that a repeat purchase of a Discipline power, a
    ritual or formula, or a loresheet dot is refused at approval, so the player is
    never charged twice for something the sheet holds. Skills, attributes and the
    like are not here: buying them again is the normal way to raise them, and a
    request made from a stale rating is refused by spend_staleness_problem. An
    Ingrained Discipline power has its own check (ingrained_power_problem).

    Returns the held thing in words, for the refusal ("the Dominate power "Compel"
    (level 1)"). Matching is deliberately the patch's own (and, for a loresheet,
    wider), so the refusal covers at least the cases where _apply_patch would
    re-level or silently skip the entry while the XP was charged: a power is the same power by name alone (the patch finds
    it by name), a ritual or formula by name alone, a loresheet dot by the
    loresheet and its dot number. The level of a held power or ritual does not
    matter: a repeat at another level is a repeat. Nothing found, no approved sheet
    or an unreadable one: None, as every other sheet guard.
    """
    data = _load_approved_sheet_data(spend.character_name)
    if data is None:
        return None
    return _held_purchase(data, spend)


def _held_purchase(data: dict, spend) -> str | None:
    """already_held_purchase on a sheet already read."""
    category = spend.spend_category
    trait = (spend.trait_name or '').strip()
    power = (getattr(spend, 'power_name', '') or '').strip()

    if category in _DISCIPLINE_CATEGORIES:
        wanted = _name_key(power)
        for p in _list(data.get('disciplines')):
            if isinstance(p, dict) and wanted and _name_key(p.get('name')) == wanted:
                discipline = str(p.get('discipline') or trait).strip().title()
                return f'the {discipline} power "{str(p.get("name")).strip()}"{_level_suffix(p.get("level"))}'
        return None

    if category in _RITUAL_KINDS:
        wanted = _name_key(trait)
        for r in _list(data.get('rituals')):
            if isinstance(r, dict) and wanted and _name_key(r.get('name')) == wanted:
                return f'the {_RITUAL_KINDS[category]} "{str(r.get("name")).strip()}"{_level_suffix(r.get("level"))}'
        return None

    if category == 'Loresheet':
        return _held_loresheet_dot(data, trait, spend.new_dots)
    return None


# Letters that are apostrophes in all but category: they are word characters to ``\w``, so
# they have to be deleted by name or "Devil\u02bcs" would not fold to "Devils".
_APOSTROPHE_LETTERS = re.compile('[\u02b9\u02bb\u02bc\u02bd\u02c8\u02ca\u02cb]')


def loresheet_key(value) -> str:
    """THE normalised form of a loresheet's name, for every comparison of one (#590).

    Unicode is folded first (NFKD: full-width letters become ordinary ones and an accent
    is split off its letter, then dropped, so a name pasted in either form agrees);
    case-insensitive; apostrophe-like letters (U+02BC and kin) are deleted; every run of
    other punctuation (hyphens, underscores, apostrophes, full stops, ...) becomes a
    space; a leading "the" word is dropped; then ALL spaces are removed, so the key has
    no word breaks to disagree about. "The Circulatory System", "Circulatory System"
    and the catalogue id ``circulatory-system`` are one key (``circulatorysystem``), and
    so are "Devil's", "Devils" and "Devil\u02bcs", "Blacksite 24" and "Blacksite24", "St.
    Paul" and "St.Paul". The leading "the" has to go BEFORE the spaces do, or "Theo Bell"
    would lose its "the" and become ``obell``; a "The" glued to the name ("TheBahari")
    cannot be told from "Theodore" by the key alone, so _identify_loresheet lets the
    catalogue decide. Used on what the player typed, on a stored purchase's
    ``loresheet_id`` and ``name``, and on the catalogue's ids and printed names; nothing
    else compares loresheet names. It folds spelling only: a name with a word added or
    dropped is another key.
    """
    text = unicodedata.normalize('NFKD', str(value or '')).casefold()
    text = ''.join(c for c in text if unicodedata.category(c) != 'Mn')
    key = re.sub(r'[\W_]+', ' ', _APOSTROPHE_LETTERS.sub('', text)).strip()
    if key.startswith('the '):
        key = key[4:]
    return key.replace(' ', '')


class _Loresheet(NamedTuple):
    typed: str                  # loresheet_key of what was typed
    spellings: frozenset        # every key that is this loresheet (empty when unidentified)
    entries: tuple              # the catalogue entries that are it (usually one)


def _identify_loresheet(trait_name: str) -> _Loresheet:
    """What the catalogue says the typed loresheet is.

    A loresheet is identified by its printed name: what was typed identifies it when its key
    is the key of an entry's id or printed name, and then every entry with that printed name
    is the same loresheet (the catalogue lists "The Book of Nod" twice, as ``the-book-of-nod``
    and ``book-of-nod``). Its spellings are the keys of all their ids and names, each also
    with "the" glued on the front ("TheBahari"). A typed name that is not identified is tried
    once more without a leading "the" glued to it, and only that catalogue match counts, so
    "TheBahari" is "The Bahari" while "Theatre" never becomes ``atre``. Not identified (no
    readable catalogue, or a name it lacks): no spellings, no entries.
    """
    from app.cc_background_stories import _read_catalog

    typed = loresheet_key(trait_name)
    entries = [e for e in _read_catalog()[0] if isinstance(e, dict)]
    keys = [(e, loresheet_key(e.get('id')), loresheet_key(e.get('name'))) for e in entries]

    def printed_names(wanted: str) -> set[str]:
        return {name for _e, ident, name in keys if wanted and wanted in (ident, name)}

    printed = printed_names(typed)
    if not printed and len(typed) > 3 and typed.startswith('the'):
        printed = printed_names(typed[3:])
    same = tuple(e for e, _ident, name in keys if name in printed)
    spellings = {k for e, ident, name in keys if name in printed for k in (ident, name)}
    return _Loresheet(typed, frozenset(spellings | {'the' + k for k in spellings}), same)


def loresheet_purchase_matches(lp, trait_name: str, dot, identified=None) -> bool:
    """Whether a ``loresheet_purchases`` entry is dot ``dot`` of the loresheet ``trait_name`` names.

    THE one comparison, used by the repeat-purchase guard and by the spend patch's own
    same-dot test (#590), so they cannot disagree about which purchase is meant. A spend
    stores the loresheet as typed and an import as printed, so one loresheet is on sheets
    under many spellings: the entry matches when its ``loresheet_id`` or ``name`` has the
    key of any spelling of the loresheet (see _identify_loresheet). Only when the
    catalogue cannot identify what was typed does the loose test apply (a stored id whose
    key starts with the typed key), as the patch has always skipped a loresheet it could
    not tell apart. It is never applied to an identified loresheet, so "Bahari" does not
    match a different loresheet whose name merely starts with it.
    """
    if not isinstance(lp, dict) or lp.get('dot') != dot:
        return False
    found = identified or _identify_loresheet(trait_name)
    if not found.typed:
        return False
    stored = [k for k in (loresheet_key(lp.get('loresheet_id')), loresheet_key(lp.get('name'))) if k]
    if found.entries:
        return any(k in found.spellings for k in stored)
    return any(k == found.typed for k in stored) or \
        (bool(stored) and loresheet_key(lp.get('loresheet_id')).startswith(found.typed))


def _held_loresheet_dot(data: dict, trait: str, dot) -> str | None:
    """The loresheet dot the sheet holds that a purchase of ``dot`` of ``trait`` repeats, or None.

    Found among the sheet's own ``loresheet_purchases`` by loresheet_purchase_matches (the
    patch's matcher), and, when the catalogue identifies the loresheet, among the dots
    catalogue held_dots() finds (Freebies merits, Starting XP purchases by exact id) under
    any entry that is this loresheet. The message names what the sheet holds: the
    catalogue's printed name, else the stored purchase's own name.
    """
    if isinstance(dot, bool) or not isinstance(dot, int):
        return None
    found = _identify_loresheet(trait)
    for lp in _list(data.get('loresheet_purchases')):
        if loresheet_purchase_matches(lp, trait, dot, found):
            held = found.entries[0]['name'] if found.entries else \
                str(lp.get('loresheet_id') or lp.get('name') or trait).strip()
            return f'dot {dot} of the loresheet "{held}"'
    if found.entries:
        from app.cc_background_stories import _read_catalog
        from app.cc_loresheet_effects import held_dots
        ids = {e['id'] for e in found.entries}
        entries = [e for e in _read_catalog()[0] if isinstance(e, dict)]
        for held_entry, held_dot in held_dots(data, entries):
            if held_entry['id'] in ids and held_dot.get('dot') == dot:
                return f'dot {dot} of the loresheet "{found.entries[0]["name"]}"'
    return None


def spend_advantage_sheet_level(spend) -> int | None:
    """The sheet's current level of the Advantage entry this spend's patch would overwrite.

    Takes the spend itself and builds the name exactly as _do_patch does (stripped
    power_name folded in as the sub-category, "Status (Tremere)"), so a guard that
    calls this and the patch cannot look at different entries.
    """
    power_name = (getattr(spend, 'power_name', '') or '').strip()
    return advantage_sheet_level(spend.character_name, spend.trait_name, power_name)


def find_trait_sheet_match(
    character_name: str, category: str, trait_name: str, power_name: str = '',
) -> dict | None:
    """Check a pending spend's trait name against the character's current sheet.

    Only meaningful for 'Advantage (Merit/Background)': these are the traits
    that can carry a parenthetical source (e.g. "Status (Tremere)"), so a
    spend submitted as plain "Status" can silently miss an existing entry and
    create a stray duplicate instead of raising it — the bug that hit Marcus.

    power_name carries the sub-category/faction for triggering traits (see
    _SUBCATEGORY_ADVANTAGES), e.g. trait_name="Status", power_name="Tremere"
    matches/folds to "Status (Tremere)", the same convention _apply_patch uses.

    Returns None if there's nothing to check (wrong category, no sheet, blank
    trait name). Otherwise returns {'exact': bool, 'close_matches': [...]} —
    close_matches lists existing entries whose name starts with trait_name
    but isn't an exact match, e.g. trait_name="Status" (no power_name)
    surfaces an existing "Status (Tremere)" entry as a likely-intended match.

    When the current spend already specifies a structured sub-category (e.g.
    "Status"/"Tremere"), other existing entries that are themselves distinct
    structured sub-categories of the same trait (e.g. "Status (Anarch
    Movement)") are NOT surfaced as close matches — two different factions
    of Status are independent, unambiguous entries, not a warning-worthy
    near-miss of each other.
    """
    if category != 'Advantage (Merit/Background)':
        return None
    trait_name = (trait_name or '').strip()
    if not trait_name:
        return None
    power_name = (power_name or '').strip()

    data = _load_approved_sheet_data(character_name)
    if data is None:
        return None

    base_key = trait_name.lower()
    effective_name = _effective_advantage_name(trait_name, power_name)
    key = effective_name.lower()
    has_subcategory = bool(power_name) and base_key in _SUBCATEGORY_ADVANTAGES
    structured_prefix = f'{base_key} ('

    entries = list(data.get('backgrounds') or []) + list(data.get('merits') or [])
    exact = any((e.get('name') or '').lower() == key for e in entries)

    close_matches = []
    for e in entries:
        name_lower = (e.get('name') or '').lower()
        if name_lower == key or not name_lower.startswith(base_key):
            continue
        if has_subcategory and name_lower.startswith(structured_prefix) and name_lower.endswith(')'):
            # Independent structured sub-category (different faction) — not
            # an ambiguous close match against the current spend's faction.
            continue
        close_matches.append({'name': e.get('name', ''), 'level': e.get('level', 0)})

    return {'exact': exact, 'close_matches': close_matches}


def _spend_text_unencodable(spend, power_name: str) -> bool:
    """True when the spend's trait or power name holds a lone surrogate.

    The API refuses such text at ingress and form decoding cannot produce it, so
    this is a backstop: writing it would put an unencodable string into the
    living sheet (#557). Skipping the patch is the same outcome as no match.
    """
    problem = unencodable_text_problem([spend.trait_name, power_name])
    if problem:
        logger.warning('character_sheet patch skipped for %s: unencodable spend text', spend.character_name)
    return bool(problem)


def _do_patch(spend) -> bool:
    draft = _find_approved_draft(spend.character_name)
    if not draft or not draft.character_data:
        return False

    try:
        data = json.loads(draft.character_data)
    except (json.JSONDecodeError, TypeError):
        return False
    # Merge CC-format specialties before patching so a Skill Specialty write
    # doesn't create skill_specialties from scratch and silently orphan
    # specialties that only ever existed in the CC skillSpecialties list.
    _merge_cc_specialties(data)

    power_name = (getattr(spend, 'power_name', '') or '').strip()
    if _spend_text_unencodable(spend, power_name):
        return False
    patched = _apply_patch(
        data, spend.spend_category, spend.trait_name, power_name, spend.new_dots,
        known_background=bool(getattr(spend, 'purchased_background_id', 0)),
    )
    if not patched:
        return False

    draft.character_data = json.dumps(data)
    draft.updated_at = datetime.now(timezone.utc)

    # Update wiki page stats section if one exists
    wiki_page = _find_character_wiki_page(spend.character_name)
    if wiki_page:
        _update_wiki_stats_section(wiki_page, data)

    return True


def _apply_patch(data: dict, category: str, trait_name: str, power_name: str, new_dots: int,
                 known_background: bool = False) -> bool:
    """Mutate data in-place. Returns True if a change was applied.

    `known_background` resolves the Advantage case below, where a genuinely new
    entry cannot be told apart from a Merit by trait name alone. A purchase of a
    coterie's donated background is known to be a Background, because it came
    from a `character_backgrounds` row.
    """
    trait_name = (trait_name or '').strip()
    if not trait_name:
        return False

    # Never lower or rewrite a rating the sheet already holds at or above this one:
    # the request is out of date (the approval routes refuse it first, under the
    # write lock; this is the patch's own backstop).
    held = _existing_rating(data, category, trait_name, power_name)
    if held is not None and held >= new_dots:
        return False

    if category == 'Attribute':
        key = trait_name.lower()
        attrs = data.get('attributes', {})
        if key in attrs:
            attrs[key] = new_dots
            return True
        return False

    if category in _SKILL_CATEGORIES:
        skills = data.setdefault('skills', {})
        skills[_skill_key(skills, trait_name)] = new_dots
        return True

    if category == INGRAINED_CATEGORY:
        # A power bought through the Ingrained Discipline flaw (#530). It is
        # marked so it is told from a power counted in the rating, which it must
        # not change (see rating_power_count). Never overwrites a held power.
        if not power_name:
            return False
        from app.cc_ingrained_powers import canonical_power_name, power_catalog
        discipline = trait_name.lower()
        disciplines = data.setdefault('disciplines', [])
        if any(isinstance(p, dict) and (p.get('name') or '').lower() == power_name.lower()
               and (p.get('discipline') or '').lower() == discipline for p in disciplines):
            return False
        info = next((e for e in power_catalog()[0] if e['discipline'].lower() == discipline
                     and e['name'].lower() == power_name.lower()), {})
        disciplines.append({
            'name': canonical_power_name(trait_name, power_name),
            'discipline': discipline,
            'level': new_dots,
            'summary': info.get('summary', ''),
            'description': '',
            'dicePool': info.get('dicePool', ''),
            'amalgamPrerequisites': info.get('amalgamPrerequisites', []),
            'rouseChecks': info.get('rouseChecks', 1),
            'source': INGRAINED_SOURCE,
        })
        return True

    if category in _DISCIPLINE_CATEGORIES:
        if not power_name:
            return False  # can't patch sheet without knowing which specific power
        discipline = trait_name.lower()
        disciplines = data.setdefault('disciplines', [])
        for power in disciplines:
            if power.get('name', '').lower() == power_name.lower():
                power['level'] = new_dots
                return True
        disciplines.append({
            'name': power_name,
            'discipline': discipline,
            'level': new_dots,
            'summary': '',
            'description': '',
            'dicePool': '',
            'amalgamPrerequisites': '',
            'rouseChecks': 1,
        })
        return True

    if category == 'Blood Sorcery Ritual':
        rituals = data.setdefault('rituals', [])
        if not any(r.get('name', '').lower() == trait_name.lower() for r in rituals):
            rituals.append({
                'name': trait_name,
                'level': new_dots,
                'discipline': 'blood sorcery',
                'summary': '',
                'rouseChecks': 1,
                'requiredTime': '',
                'dicePool': 'Intelligence + Blood Sorcery',
                'ingredients': '',
            })
        return True

    if category == 'Thin-Blood Alchemy Formula':
        rituals = data.setdefault('rituals', [])
        if not any(r.get('name', '').lower() == trait_name.lower() for r in rituals):
            rituals.append({
                'name': trait_name,
                'level': new_dots,
                'discipline': 'thin-blood alchemy',
                'summary': '',
                'rouseChecks': 1,
                'requiredTime': '',
                # Named as the sheet keys the Discipline, so its tooltip and the
                # Foundry export count it ("Alchemy" alone reads as 0).
                'dicePool': 'Intelligence + Thin-blood Alchemy',
                'ingredients': '',
            })
        return True

    if category == 'Advantage (Merit/Background)':
        # power_name is dual-purpose: specific power/ritual name for
        # discipline spends (above), or the required sub-category/faction
        # for triggering Advantages like Status (see _SUBCATEGORY_ADVANTAGES)
        # — folded into the stored name as "Status (Tremere)", matching the
        # existing informal convention already present in sheet data.
        effective_name = _effective_advantage_name(trait_name, power_name)
        # Whatever was worked out from there being one Haven is written down before a
        # second one can arrive.
        settle(data)
        # Schema v7+ splits Backgrounds (Status, Resources, Contacts, Haven,
        # etc.) into their own array, separate from Merits — but both use the
        # same entry shape (`type` is always 'merit', it's just stored under
        # a different top-level key). Check both arrays for an existing entry
        # before appending a new one, so raising an existing background
        # doesn't create a stray duplicate in the wrong array.
        for item in _spend_advantages(data, trait_name, power_name):
            own_id(data, item)
            item['level'] = new_dots
            item.update(entry_fields(trait_name))      # Beautiful, raised, is Stunning
            if is_mystic_spend(category, trait_name):
                record_powers(item, power_name)
            return True
        # No existing entry in either array — this is a genuinely new
        # purchase. We can't reliably tell "new Background" from "new Merit"
        # from the trait name alone without duplicating the character-app's
        # full background-name catalog here (a maintenance/drift risk), so
        # default to merits, matching this function's original behavior —
        # unless the caller knows, which it does for a donated-background
        # purchase.
        array_name = 'backgrounds' if known_background else 'merits'
        entry = {
            'name': effective_name,
            'level': new_dots,
            'summary': '',
            'excludes': [],
            'type': 'merit',
        }
        entry.update(new_entry_fields(data, trait_name, power_name))
        entry.update(entry_fields(trait_name))
        if is_mystic_spend(category, trait_name):
            record_powers(entry, power_name)
        data.setdefault(array_name, []).append(entry)
        return True

    if category == 'Loresheet':
        settle(data)      # a dot can grant a second Haven
        purchases = data.setdefault('loresheet_purchases', [])
        # Avoid adding the same loresheet+dot twice (the same matcher as the approval's
        # repeat-purchase guard, #590)
        found = _identify_loresheet(trait_name)
        if any(loresheet_purchase_matches(lp, trait_name, new_dots, found) for lp in purchases):
            return True
        purchases.append({'loresheet_id': trait_name, 'dot': new_dots})
        return True

    if category == 'Skill Specialty':
        # power_name carries the specialty name here (dual-purpose field, same
        # as Discipline power name / Advantage sub-category above).
        if not power_name:
            return False
        skill_key = _normalize_skill_key(trait_name)
        specialties = data.setdefault('skill_specialties', {}).setdefault(skill_key, [])
        if any((s or '').lower() == power_name.lower() for s in specialties):
            return False  # already present — submit_spend should have caught this
        specialties.append(power_name)
        return True

    if category in _VITAL_SHEET_FIELDS:
        data[_VITAL_SHEET_FIELDS[category]] = new_dots
        return True

    return False


class SheetReversalRefused(ValueError):
    """The purchase cannot be taken off the sheet, so its XP must not be refunded.
    The message is for staff."""


class SheetReversal(NamedTuple):
    """What undoing a spend would do to the sheet. Nothing here has been saved."""
    draft: Any              # the CharacterDraft to write, None when there is no approved sheet
    before: dict | None     # the sheet as it is
    after: dict | None      # the sheet undone; None when the purchase was not found
    change: str             # that change in words ("Firearms 2 to 1")
    held: int | None        # the rating the sheet shows, for a rated trait
    lowered: dict | None    # purchase not found, but the trait still has dots: the sheet with
                            # this purchase's dots taken off, for staff to choose
    left: int | None        # the rating `lowered` or a `moved` undo leaves
    moved: bool = False     # the rating was not the one this purchase left
    twins: bool = False     # another entry of the same name is on the sheet


def plan_sheet_reversal(spend) -> SheetReversal:
    """What reversing an approved spend does to the sheet, without staging anything.

    - The sheet holds exactly what this spend set: the undo puts back what was there.
    - A rated trait stands at another rating above where this spend started (a later
      purchase raised it, or it was edited): the undo takes off the dots this spend
      bought, never going below where it started. The caller warns staff first.
    - The purchase is not found (taken off by hand, never written, or there is no
      approved sheet): ``after`` is None and staff decide. An entry renamed by hand
      ("Status" made "Status (Tremere)"), or an Ingrained power that lost its mark, is not
      recognised and counts as not found, so callers must say "not found", never "gone".
      A trait that still has dots is offered ``lowered``: reversing an earlier purchase of
      it out of order leaves the later one looking like this, with its dot still there.

    Raises SheetReversalRefused where the site cannot tell what to undo: a named item
    (power, ritual, loresheet dot, specialty) held in another form, a trait listed more than
    once above where this spend started with none at the rating it left, or a misshapen part
    of the sheet.
    """
    from app.name_match import ambiguous_character_names

    name = spend.character_name
    nothing = SheetReversal(None, None, None, '', None, None, None)
    draft = _find_approved_draft(name)
    if not draft or not draft.character_data:
        if ambiguous_character_names(name):
            raise SheetReversalRefused(
                f'Cannot reverse: "{name}" matches more than one character, so the site cannot '
                f'tell whose sheet to change. Nothing was changed. Tell the developers.')
        return nothing

    power_name = (getattr(spend, 'power_name', '') or '').strip()
    try:
        before = json.loads(draft.character_data)
        if not isinstance(before, dict):
            raise ValueError('the sheet is not an object')
    except (ValueError, TypeError) as exc:
        logger.warning('sheet reversal could not read the sheet of %s', name, exc_info=True)
        raise SheetReversalRefused(
            f'Cannot reverse: {name}\'s saved sheet cannot be read at all. Nothing was '
            f'changed. Tell the developers.') from exc
    found = nothing._replace(draft=draft, before=before)
    if _spend_text_unencodable(spend, power_name):
        return found

    rated = spend.spend_category in _RATED_CATEGORIES
    label = _effective_advantage_name(spend.trait_name, power_name) if rated else (
        f'{power_name} ({spend.trait_name})' if power_name else spend.trait_name)
    if look(label):     # named as the sheet has it: the other of the two, if the purchase became that
        names = [n for n in (look(i.get('name')) for _field, i in entries(before)) if n]
        label = next(iter(names), label) if look(label) not in names else label
    remains = False
    try:
        try:
            _merge_cc_specialties(before)
        except Exception:
            # Only a specialty needs that list; damage in it is no reason to refuse others.
            if spend.spend_category == 'Skill Specialty':
                raise
        after = json.loads(json.dumps(before))
        if _apply_reverse_patch(after, spend.spend_category, spend.trait_name, power_name,
                                spend.current_dots, spend.new_dots):
            if rated:
                named = _reversible_advantages(before, spend.trait_name, power_name)
                return found._replace(after=after, held=spend.new_dots,
                                      twins=spend.spend_category not in _SKILL_CATEGORIES and len(named) > 1,
                                      change=f'{label} {spend.new_dots} to {spend.current_dots}')
            dot = f' dot {spend.new_dots}' if spend.spend_category == 'Loresheet' else ''
            return found._replace(after=after, change=f'{label}{dot} removed')
        if rated:
            slots = _rating_slots(after, spend, power_name)
            raised = [slot for slot in slots if slot.rating > spend.current_dots]
            bought = spend.new_dots - spend.current_dots
            if len(raised) == 1:
                target = max(spend.current_dots, raised[0].rating - bought)
                raised[0].put(target)
                return found._replace(after=after, held=raised[0].rating, moved=True, left=target,
                                      change=f'{label} {raised[0].rating} to {target}')
            remains = bool(raised)
            if len(slots) > 1 and not raised:
                return found._replace(held=max(slot.rating for slot in slots))
            if len(slots) == 1:
                held = slots[0].rating
                target = max(1 if spend.spend_category == 'Attribute' else 0, held - bought)
                if target < held:
                    slots[0].put(target)
                    return found._replace(held=held, lowered=after, left=target,
                                          change=f'{label} {held} to {target}')
                return found._replace(held=held)
        else:
            remains = _purchase_still_on_sheet(after, spend, power_name)
    except Exception as exc:
        logger.warning('sheet reversal could not read %s on the sheet of %s',
                       spend.trait_name, name, exc_info=True)
        raise SheetReversalRefused(
            f'Cannot reverse: the part of {name}\'s sheet that holds {spend.trait_name} '
            f'({spend.spend_category}) is damaged. Nothing was changed. Repair it on the '
            f'Edit Sheet page, then reverse again.') from exc
    if remains:
        raise SheetReversalRefused(
            f'Cannot reverse: {name}\'s sheet still shows {spend.trait_name}'
            f'{f" ({power_name})" if power_name else ""}, but not as this approval left it. '
            f'Nothing was changed. Take this purchase off the sheet by hand, reverse again, '
            f'and put back anything the character also holds for another reason.')
    return found


def stage_reversed_sheet(draft, data: dict, name: str) -> None:
    """Stage a sheet plan_sheet_reversal worked out, and its wiki stats section: no commit."""
    draft.character_data = json.dumps(data)
    draft.updated_at = datetime.now(timezone.utc)
    _stage_wiki_stats(name, data)


def _stage_wiki_stats(name: str, data: dict) -> None:
    wiki_page = _find_character_wiki_page(name)
    if wiki_page:
        try:
            _update_wiki_stats_section(wiki_page, data)
        except Exception:
            # Damage elsewhere on the sheet: the page keeps its old stats block (it is
            # assigned last), which must not block the refund. No database call in there.
            logger.warning('wiki stats not regenerated for %s', name, exc_info=True)


_RATED_CATEGORIES = frozenset({'Attribute', 'Advantage (Merit/Background)', *_SKILL_CATEGORIES,
                               *_VITAL_SHEET_FIELDS})


def _sheet_part(holder: dict, field: str, kind: type):
    """``holder[field]``, empty when absent. ValueError when it is another type."""
    value = holder.get(field)
    if value is not None and not isinstance(value, kind):
        raise ValueError(f'{field} is not a {kind.__name__}')
    return value or kind()


def _sheet_entries(holder: dict, field: str, *texts: str) -> list:
    """The list of objects in ``field``. ValueError when an entry is not an object or lacks
    a text field named in ``texts``."""
    value = _sheet_part(holder, field, list)
    for entry in value:
        if not isinstance(entry, dict) or not all(_is_text(entry.get(t)) for t in texts):
            raise ValueError(f'{field} holds a damaged entry')
    return value


class _RatingSlot(NamedTuple):
    rating: int
    put: Any        # put(new) stores a new rating; an advantage at 0 leaves the sheet


def _reversible_advantages(data: dict, trait_name: str, power_name: str) -> list[tuple[str, dict]]:
    """``(field, entry)`` for what an advantage spend being reversed may have bought.

    Exactly what the patch would find (spend_entries). When that is nothing, the purchase is
    not found, and staff choose: _custom_entries in spend_reversal.py offers the entries of
    its name, and the page a refund alone. Nothing is guessed here.
    """
    meant = _named_advantages(data, trait_name, power_name) or became(data, trait_name)
    if split_name(trait_name)[0] and not spend_owner_text(power_name):
        # Bought before nicknames, or through the bot: never one a later request created.
        meant = [m for m in meant if not made_by_a_named_request(m)]
    return [(field, item) for field, item in entries(data)
            if field in ('backgrounds', 'merits', 'picks') and any(item is m for m in meant)]


def spend_owner_for(character_name: str, trait_name: str, chosen: str, seen: str = '',
                    nickname: str = '', raising: bool = False) -> tuple[str, str]:
    """``(power_name, problem)`` for the owner picked, or the nickname given, on the spend form.

    The owner may need an id to be known by later. That is saved to the sheet here, in one
    UPDATE that also names the sheet that was read, so a save landing meanwhile is kept.
    """
    from sqlalchemy import update
    from app.db import CharacterDraft, DbSpendRequest, db
    from app.name_match import name_matches

    draft = _find_approved_draft(character_name)
    if not draft or not draft.character_data:
        return '', ''
    loaded = draft.character_data
    pending = [(row.trait_name, row.power_name) for row in DbSpendRequest.query.filter(
        name_matches(DbSpendRequest.character_name, character_name), DbSpendRequest.status == 'Pending',
        DbSpendRequest.spend_category == 'Advantage (Merit/Background)')]
    try:
        data = json.loads(loaded)
    except (json.JSONDecodeError, TypeError):
        return '', ''
    before = json.dumps(data)
    power_name, problem = spend_owner_choice(data, trait_name, chosen, seen, nickname, pending, raising)
    after = json.dumps(data)
    if problem or after == before:
        return power_name, problem
    saved = db.session.execute(
        update(CharacterDraft)
        .where(CharacterDraft.id == draft.id, CharacterDraft.status == 'approved',
               CharacterDraft.character_data == loaded)
        .values(character_data=after))
    if saved.rowcount != 1:
        db.session.rollback()
        return '', 'Your sheet changed meanwhile. Try again; nothing was submitted.'
    db.session.commit()
    return power_name, ''


def sheet_mark(draft) -> str:
    """Tells the sheet a page was drawn from from a later one: its forms count places on it."""
    return hashlib.sha256((draft.character_data or '').encode()).hexdigest() if draft else ''


def change_sheet(draft, seen: str, change, *, says: str, **audit) -> tuple[str, str]:
    """``(message, flash category)`` after ``change(data)``, which edits a living sheet in
    place and returns ``(problem, lines)``, is saved with its audit row.

    One UPDATE that also names the sheet that was read, so a save landing meanwhile is not
    overwritten; the audit row is in the same transaction. Log-only: the Sheets mirror
    carries no sheet JSON. ``seen`` is the page's sheet_mark.
    """
    from sqlalchemy import update
    from app import db_service
    from app.db import CharacterDraft, db
    from app.db_errors import commit_may_have_applied

    if not draft or not draft.character_data:
        return 'No living sheet exists for this character yet.', 'danger'
    changed_meanwhile = ('The sheet changed while you were editing; nothing was saved. '
                         'Check the choices below and save again.')
    loaded = draft.character_data
    if seen != sheet_mark(draft):
        return changed_meanwhile, 'danger'
    try:
        data = json.loads(loaded)
    except (json.JSONDecodeError, TypeError, ValueError):
        data = None
    if not isinstance(data, dict):
        return 'Living sheet JSON is invalid; fix it in the editor first.', 'danger'
    problem, lines = change(data)
    if problem:
        return f'{problem} Nothing was saved.', 'danger'
    if not lines:
        return 'Nothing was changed.', 'info'
    details = f'{says}: ' + '; '.join(lines)
    try:
        result = db.session.execute(
            update(CharacterDraft)
            .where(CharacterDraft.id == draft.id, CharacterDraft.status == 'approved',
                   CharacterDraft.character_data == loaded)
            .values(character_data=json.dumps(data), updated_at=datetime.now(timezone.utc)))
        if result.rowcount != 1:
            db.session.rollback()
            return changed_meanwhile, 'danger'
        _stage_wiki_stats(audit['target'], data)
        db_service.stage_audit_row(details=details, **audit)
        db.session.commit()
    except Exception as exc:
        try:
            db.session.rollback()
        except Exception:
            pass
        if commit_may_have_applied(exc):
            logger.error('%s: commit outcome unknown', audit['action_type'], exc_info=True)
            return ('Could not confirm the change was saved: the database did not answer. Check the '
                    'sheet before trying again.', 'warning')
        logger.exception('%s failed', audit['action_type'])
        return 'Could not save the change; nothing was changed. Try again.', 'danger'
    return f'{details}.', 'success'


def _rating_slots(data: dict, spend, power_name: str) -> list[_RatingSlot]:
    """Every place the sheet rates the trait this spend raised, however it is spelled.

    ValueError when the part it looks in is misshapen or a rating is not a whole number,
    so a damaged entry does not pass for a missing one.
    """
    category, trait = spend.spend_category, spend.trait_name

    def whole(rating) -> int:
        if isinstance(rating, bool) or float(rating) != int(float(rating)):
            raise ValueError('a rating is not a whole number')
        return int(float(rating))                 # raises for None, 'two', ...

    def keyed(holder, key):
        return _RatingSlot(whole(holder[key]), lambda new: holder.__setitem__(key, new))

    if category in _VITAL_SHEET_FIELDS:
        field = _VITAL_SHEET_FIELDS[category]
        return [keyed(data, field)] if data.get(field) is not None else []
    if category == 'Advantage (Merit/Background)':
        for field in ('backgrounds', 'merits'):
            _sheet_entries(data, field, 'name')     # raises for a damaged one
        found = _reversible_advantages(data, trait, power_name) or [
            (field, item) for field, item in entries(data) if any(item is i for i in left_of(data, trait, spend.current_dots))]
        return [_RatingSlot(whole(item.get('level')),
                            lambda new, item=item, field=field: set_entry_level(data, field, item, new))
                for field, item in found]
    key_of = _normalize_skill_key if category in _SKILL_CATEGORIES else _name_key
    ratings = _sheet_part(data, 'skills' if category in _SKILL_CATEGORIES else 'attributes', dict)
    return [keyed(ratings, key) for key in ratings if key_of(key) == key_of(trait)]


def set_entry_level(data: dict, field: str, item: dict, level: int) -> None:
    """Give an entry of ``data[field]`` a new level; at 0 it leaves the sheet."""
    level = level_down(data, item, level)
    if level > 0:
        item['level'] = level
        if level == 1 and is_merit(item):
            restore_powers(item)
    else:
        remove_entry(data, field, item)


def _purchase_still_on_sheet(data: dict, spend, power_name: str) -> bool:
    """Whether the sheet still holds the named item this spend bought (a power, ritual,
    loresheet dot or specialty), once the exact undo has found nothing to do.

    Raises ValueError if the part it looks in is misshapen, so a damaged entry does not
    pass for a missing one.
    """
    category, trait = spend.spend_category, spend.trait_name

    if category == 'Skill Specialty':
        # The creator's two lists are merged into skill_specialties where they are sound.
        # A name may be blank (a specialty added but not named yet). An imported sheet
        # has the predator type as plain text, which can hold no specialty.
        def is_named(entry):
            return (isinstance(entry, dict) and isinstance(entry.get('skill'), str)
                    and isinstance(entry.get('name'), str))
        predator = data.get('predatorType')
        picks = _sheet_part(predator, 'pickedSpecialties', list) if isinstance(predator, dict) else []
        if not all(is_named(entry) for entry in _sheet_part(data, 'skillSpecialties', list) + picks):
            raise ValueError('a creator specialty is damaged')
        held = _sheet_part(data, 'skill_specialties', dict)
        if not all(isinstance(names, list) and all(isinstance(n, str) for n in names)
                   for names in held.values()):
            raise ValueError('skill_specialties holds a damaged entry')
        return any(_name_key(n) == _name_key(power_name) for key, names in held.items()
                   if _normalize_skill_key(key) == _normalize_skill_key(trait) for n in names)
    if category == INGRAINED_CATEGORY:
        bought = [p for p in _sheet_entries(data, 'disciplines', 'name')
                  if p.get('source') == INGRAINED_SOURCE]
        if not all(_is_text(p.get('discipline')) for p in bought):
            raise ValueError('an Ingrained power names no Discipline')
        return any(_name_key(p['name']) == _name_key(power_name)
                   and _name_key(p['discipline']) == _name_key(trait) for p in bought)
    if category in _DISCIPLINE_CATEGORIES:
        _sheet_entries(data, 'disciplines', 'name')
    elif category in _RITUAL_KINDS:
        _sheet_entries(data, 'rituals', 'name')
    elif category == 'Loresheet':
        found = _identify_loresheet(trait)
        for lp in _sheet_entries(data, 'loresheet_purchases'):
            if not (_is_text(lp.get('loresheet_id')) or _is_text(lp.get('name'))):
                raise ValueError('a loresheet entry has no name')
            dot = lp.get('dot')
            if type(dot) is not int and loresheet_purchase_matches(lp, trait, dot, found):
                raise ValueError('a loresheet dot is not a number')
    return _held_purchase(data, spend) is not None


def _is_text(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _apply_reverse_patch(data: dict, category: str, trait_name: str, power_name: str,
                          current_dots: int, new_dots: int) -> bool:
    """Mutate data in-place to undo a prior _apply_patch call. Returns True if reverted."""
    trait_name = (trait_name or '').strip()
    if not trait_name:
        return False

    if category == 'Attribute':
        key = trait_name.lower()
        attrs = data.get('attributes', {})
        if attrs.get(key) == new_dots:
            attrs[key] = current_dots
            return True
        return False

    if category in _SKILL_CATEGORIES:
        skills = data.get('skills', {})
        key = _skill_key(skills, trait_name)
        if skills.get(key) == new_dots:
            skills[key] = current_dots
            return True
        return False

    if category == INGRAINED_CATEGORY:
        # Removes only the power this spend added (marked ingrained, same
        # Discipline and level); the Discipline's rating was never changed.
        if not power_name:
            return False
        disciplines = data.get('disciplines', [])
        for power in disciplines:
            if (isinstance(power, dict) and power.get('source') == INGRAINED_SOURCE
                    and (power.get('name') or '').lower() == power_name.lower()
                    and (power.get('discipline') or '').lower() == trait_name.lower()
                    and power.get('level') == new_dots):
                disciplines.remove(power)
                return True
        return False

    if category in _DISCIPLINE_CATEGORIES:
        if not power_name:
            return False
        # Unlike a background/merit rating, a named discipline power is a
        # discrete, one-time purchase — it isn't "leveled up" again later
        # under the same name. So undoing one always removes the entry,
        # regardless of current_dots (the discipline's overall rating
        # before this purchase), rather than reducing its level in place.
        disciplines = data.get('disciplines', [])
        for power in disciplines:
            if power.get('name', '').lower() == power_name.lower() and power.get('level') == new_dots:
                disciplines.remove(power)
                return True
        return False

    if category in ('Blood Sorcery Ritual', 'Thin-Blood Alchemy Formula'):
        rituals = data.get('rituals', [])
        for r in rituals:
            if r.get('name', '').lower() == trait_name.lower() and r.get('level') == new_dots:
                rituals.remove(r)
                return True
        return False

    if category == 'Advantage (Merit/Background)':
        for field, item in _reversible_advantages(data, trait_name, power_name):
            if item.get('level') == new_dots:
                set_entry_level(data, field, item, current_dots)
                return True
        return False

    if category == 'Loresheet':
        purchases = data.get('loresheet_purchases', [])
        for lp in purchases:
            if lp.get('dot') == new_dots and (lp.get('loresheet_id') or '').lower() == trait_name.lower():
                purchases.remove(lp)
                return True
        return False

    if category == 'Skill Specialty':
        if not power_name:
            return False
        skill_key = _normalize_skill_key(trait_name)
        specialties = data.get('skill_specialties', {}).get(skill_key, [])
        for s in specialties:
            if (s or '').lower() == power_name.lower():
                specialties.remove(s)
                return True
        return False

    if category in _VITAL_SHEET_FIELDS:
        field = _VITAL_SHEET_FIELDS[category]
        if data.get(field) == new_dots:
            data[field] = current_dots
            return True
        return False

    return False


# Humanity and Blood Potency are rated 0-10; every other dotted trait is 0-5.
_VITALS_MAX_DOTS = 10


def _detail_str(item: dict) -> str:
    """' (Auspex)' for a merit or flaw saved with a detail, else ''.

    The detail is a known Discipline name (#475) or, for the merits and flaws in
    merit_flaw_details.json, free text with markdown, mention and marker
    characters removed (#482), so a client-authored detail cannot inject either
    markdown or the sheet's section markers.
    """
    detail = clean_detail(item)
    return f' ({detail})' if detail else ''


def _dots_str(n: int, max_dots: int = 5) -> str:
    n = max(0, min(n, max_dots))
    return _DOT * n + _EMPTY * (max_dots - n)


def _with_predator_entries(data: dict, merits: list, flaws: list) -> tuple[list, list]:
    """The sheet's merits and flaws with the predator type's folded in (#538).

    The creator keeps a predator type's grants (``predator_type_grants``: Sandman's
    Resources, say) and the merits and flaws the player picked there
    (``predatorType.pickedMeritsAndFlaws``, with their detail) out of the sheet's own
    lists, so the stats block never showed them. As on the playable sheet, an entry
    the sheet also holds under its name is not listed twice: the sheet's is kept,
    at the higher rating. Malformed entries are skipped.
    """
    merits, flaws = list(merits), list(flaws)
    predator = data.get('predatorType')
    picks = predator.get('pickedMeritsAndFlaws') if isinstance(predator, dict) else None
    extra = [dict(g) for g in predator_type_grants(less_lost_grants(data)) if not raised_grant(data, g)]
    extra += [p for p in picks if isinstance(p, dict) and isinstance(p.get('name'), str)] \
        if isinstance(picks, list) else []
    for item in extra:
        target = flaws if item.get('type') == 'flaw' else merits
        level = item.get('level') if type(item.get('level')) is int else 0
        held = next((i for i, m in enumerate(target) if isinstance(m, dict) and m.get('name') == item['name']
                     and not made_by_a_named_request(m)), None)
        if held is None:
            target.append({**item, 'level': level})
        elif (target[held].get('level') if type(target[held].get('level')) is int else 0) < level:
            target[held] = {**target[held], 'level': level}
    return merits, flaws


def _generate_stats_markdown(data: dict) -> str:
    # Display output only: a sheet stored before surrogates were refused (#555)
    # must not poison the wiki body. The sheet itself is never rewritten.
    data = scrub_unencodable_text(data)
    lines: list[str] = []

    bp = data.get('bloodPotency', 0)
    humanity = data.get('humanity', 0)
    if bp or humanity:
        parts = []
        # Both tracks run 0-10, unlike the 0-5 traits below — render the full
        # ten-dot track so a rating above 5 isn't silently clamped to 5.
        if bp:
            parts.append(f'Blood Potency {_dots_str(bp, _VITALS_MAX_DOTS)}')
        if humanity:
            parts.append(f'Humanity {_dots_str(humanity, _VITALS_MAX_DOTS)}')
        lines.append('  '.join(parts))
        lines.append('')

    # Attributes
    attrs = data.get('attributes', {})
    if attrs:
        lines.append('**Attributes**')
        groups = [
            ('Physical', ['strength', 'dexterity', 'stamina']),
            ('Social', ['charisma', 'manipulation', 'composure']),
            ('Mental', ['intelligence', 'wits', 'resolve']),
        ]
        for group_name, keys in groups:
            row = '  '.join(f'{k.title()} {_dots_str(attrs.get(k, 0))}' for k in keys)
            lines.append(f'*{group_name}:* {row}')
        lines.append('')

    # Notable skills (2+)
    skills = data.get('skills', {})
    notable = {k: v for k, v in skills.items() if v >= 2}
    if notable:
        lines.append('**Skills** *(2+ shown)*')
        lines.append('  '.join(f'{k.title()} {_dots_str(v)}' for k, v in sorted(notable.items(), key=lambda x: -x[1])))
        lines.append('')

    # Disciplines grouped by discipline name
    disciplines = data.get('disciplines', [])
    if disciplines:
        lines.append('**Disciplines**')
        by_disc: dict[str, list[tuple[int, str]]] = {}
        for p in disciplines:
            disc = (p.get('discipline') or '').title() or 'Unknown'
            name = p.get('name', '?')
            if p.get('source') == INGRAINED_SOURCE:
                name = f'{name} [Ingrained]'  # bought through the flaw; adds no rating (#530)
            by_disc.setdefault(disc, []).append((p.get('level', 0), name))
        for disc in sorted(by_disc):
            powers = sorted(by_disc[disc])
            lines.append(f'*{disc}:* ' + ', '.join(f'{name} (L{lvl})' for lvl, name in powers))
        lines.append('')

    # Rituals and alchemy
    rituals = data.get('rituals', [])
    bs_rituals = [r for r in rituals if r.get('discipline', '').lower() == 'blood sorcery']
    alchemy = [r for r in rituals if r.get('discipline', '').lower() == 'thin-blood alchemy']
    other_rituals = [r for r in rituals if r not in bs_rituals and r not in alchemy]

    if bs_rituals:
        lines.append('**Blood Sorcery Rituals**')
        lines.append(', '.join(f'{r["name"]} (L{r.get("level", "?")})' for r in sorted(bs_rituals, key=lambda r: r.get('level', 0))))
        lines.append('')
    if alchemy:
        lines.append('**Thin-Blood Alchemy**')
        lines.append(', '.join(f'{r["name"]} (L{r.get("level", "?")})' for r in sorted(alchemy, key=lambda r: r.get('level', 0))))
        lines.append('')
    if other_rituals:
        lines.append('**Ceremonies**')
        lines.append(', '.join(f'{r["name"]} (L{r.get("level", "?")})' for r in sorted(other_rituals, key=lambda r: r.get('level', 0))))
        lines.append('')

    # Merits & Flaws (schema v7+ keeps Backgrounds in a separate array)
    merits = data.get('merits', []) + data.get('backgrounds', [])
    flaws = data.get('flaws', [])
    # What the predator type gave or let the player pick is not in those lists (#538).
    merits, flaws = _with_predator_entries(data, merits, flaws)
    if merits:
        lines.append('**Merits & Backgrounds:** ' + ', '.join(f'{m["name"]}{_detail_str(m)} {_dots_str(m.get("level", 0))}'.rstrip() for m in merits))
    mystic = mystic_powers_display(data)
    if mystic:
        # The Oblivion powers the merit counts as known for Ceremony prerequisites (#545).
        lines.append('**Mystic of the Void:** ' + ', '.join(mystic))
    if flaws:
        lines.append('**Flaws:** ' + ', '.join(f'{f["name"]}{_detail_str(f)} {_dots_str(f.get("level", 0))}'.rstrip() for f in flaws))
    if merits or flaws or mystic:
        lines.append('')

    return '\n'.join(lines).rstrip()


def _update_wiki_stats_section(page, data: dict) -> None:
    stats_md = _generate_stats_markdown(data)
    new_section = f'{_SHEET_MARKER_START}\n{stats_md}\n{_SHEET_MARKER_END}'

    body = page.body_markdown or ''
    if _SHEET_MARKER_START in body and _SHEET_MARKER_END in body:
        start = body.index(_SHEET_MARKER_START)
        end = body.index(_SHEET_MARKER_END) + len(_SHEET_MARKER_END)
        page.body_markdown = body[:start] + new_section + body[end:]
    else:
        page.body_markdown = (body.rstrip() + '\n\n' + new_section) if body.strip() else new_section
