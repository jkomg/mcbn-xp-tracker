"""The sect a player chooses at character creation (#483).

The creator used to ask for no sect; approval filled it in from the clan, and that
map disagreed with the creator's own clan headings (Brujah, Gangrel and Nosferatu
sat under "Camarilla" and were saved as Anarch; Lasombra sat under "Anarch" and was
saved as Camarilla). The player now chooses, and approval saves the choice.

The allowed values are ``models.SECTS``, the list the roster, the bot's approve and
edit wizards (``characterOnboarding.ts``) and the wiki sync's faction map already
use. Nothing new is invented here.

Autarkis may be chosen but is flagged for staff: it is an approval decision, so
submit is never blocked on it, and the review page says so.

A draft with no (or an unrecognised) sect, from before this existed or hand-edited,
falls back to the clan map that approval always used, and the review page says the
sect was derived. Mortals are not asked: they have no clan, and the roster files
them with no sect, as before.
"""
from __future__ import annotations

from typing import Any

from .models import SECTS

# Fallback only: canonical (models.CLANS) clan name, lowercased -> sect. This is what
# approval used for every character before the player could choose, and still is for
# a draft that carries no choice.
CLAN_SECT: dict[str, str] = {
    'brujah': 'Anarch', 'gangrel': 'Anarch', 'nosferatu': 'Anarch',
    'toreador': 'Camarilla', 'tremere': 'Camarilla', 'ventrue': 'Camarilla',
    'malkavian': 'Camarilla', 'caitiff': 'Anarch',
    'lasombra': 'Camarilla', 'the ministry': 'Anarch', 'ravnos': 'Autarkis',
    'salubri': 'Autarkis', 'tzimisce': 'Autarkis', 'hecata': 'Hecata',
    'banu haqim': 'Camarilla', 'giovanni': 'Hecata',
    'thin-blood': 'Autarkis',
}

# Sects a player may pick that staff must agree to.
NEEDS_STAFF_APPROVAL: frozenset[str] = frozenset({'Autarkis'})

# Allowed, but staff see it flagged on review: "None" (NA) leaves the character
# aligned with nobody, which is worth a word with the player.
UNALIGNED = 'NA'

SECT_MISSING = 'sect_missing'
SECT_INVALID = 'sect_invalid'


def _is_mortal(char_data: dict) -> bool:
    return str(char_data.get('age_category') or '').strip().lower() == 'mortal'


def chosen_sect(char_data: Any) -> str:
    """The sect on the sheet as stored, '' when absent or not a string."""
    if not isinstance(char_data, dict):
        return ''
    raw = char_data.get('sect')
    return raw.strip() if isinstance(raw, str) else ''


def sect_submit_problem(char_data: Any) -> tuple[str, str] | None:
    """(code, message) when a submission's sect is missing or not allowed, else None."""
    if isinstance(char_data, dict) and _is_mortal(char_data):
        return None
    chosen = chosen_sect(char_data)
    if not chosen:
        return (SECT_MISSING,
                'Choose your character\'s sect on the Clan step, then submit again.')
    if chosen not in SECTS:
        return (SECT_INVALID,
                f'"{chosen}" is not a sect we recognise. Choose one of '
                f'{", ".join(SECTS)} on the Clan step, then submit again.')
    return None


def holds_sect_problem(char_data: Any) -> bool:
    """Whether a save carries a sect the submit check would refuse (binds it to its status)."""
    return sect_submit_problem(char_data) is not None


def sect_save_problem(incoming: Any, stored: Any) -> tuple[str, str] | None:
    """The check for a non-staff save to a draft already in review.

    A sect that is present must stay a recognised one, and a draft that has one
    cannot lose it. A draft already in review that never had one (submitted before
    the creator asked) is not locked out of saving: submit is where a missing sect
    is refused, and approval falls back to the clan for it. "Never had one" is
    judged on the draft as stored, before this save, and a stored mortal does not
    count: one becoming non-mortal must carry a sect.
    """
    problem = sect_submit_problem(incoming)
    if problem is None:
        return None
    if problem[0] == SECT_MISSING and _never_had_a_sect(stored):
        return None
    return problem


def _never_had_a_sect(stored: Any) -> bool:
    """A draft as stored (before this save) that predates the sect choice.

    Only a non-mortal sheet with no sect counts. A stored mortal was never asked,
    so one becoming non-mortal must pick a sect; otherwise a sect could be dropped
    by a round trip through Mortal and the save after it would pass as legacy.
    """
    return isinstance(stored, dict) and not _is_mortal(stored) and not chosen_sect(stored)


def resolve_sect(char_data: Any, clan: str) -> tuple[str, str]:
    """(sect, source) approval saves. source is 'chosen', 'derived' or 'none'.

    'derived' is the clan map, for a draft with no usable choice; 'none' is a
    mortal, or a clan the map does not know.
    """
    data = char_data if isinstance(char_data, dict) else {}
    if _is_mortal(data):
        return '', 'none'
    chosen = chosen_sect(data)
    if chosen in SECTS:
        return chosen, 'chosen'
    derived = CLAN_SECT.get(clan.lower(), '') if isinstance(clan, str) else ''
    return derived, ('derived' if derived else 'none')


def review_note(char_data: Any, clan: str) -> dict[str, Any]:
    """What the staff review page shows about the sect."""
    sect, source = resolve_sect(char_data, clan)
    stored = chosen_sect(char_data)
    return {
        'sect': sect,
        'source': source,
        'stored_invalid': bool(stored) and stored not in SECTS,
        'stored': stored,
        'asked': not (isinstance(char_data, dict) and _is_mortal(char_data)),
        'needs_staff_approval': source == 'chosen' and sect in NEEDS_STAFF_APPROVAL,
        'unaligned': source == 'chosen' and sect == UNALIGNED,
    }
