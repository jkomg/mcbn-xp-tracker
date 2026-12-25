"""Canonical clan and age-category names for creator drafts.

``character_data`` is client-authored JSON, so these take any value: anything
that is not a string reads as blank. They live here, not in the cc_admin
blueprint, because cc_xp prices drafts with the same age rule and cc_admin
already imports cc_xp.
"""
from app.models import AGE_CATEGORIES, CLANS

_CC_CLAN_ALIASES: dict[str, str] = {
    'ministry': 'The Ministry',
    'thin-blood': 'Thin-Blood',
}

_CLANS_BY_LOWER = {c.lower(): c for c in CLANS}
_AGE_CATEGORIES_BY_LOWER = {a.lower(): a for a in AGE_CATEGORIES}


def normalize_cc_clan(raw: str) -> str:
    """Map a creator clan name to its canonical models.CLANS spelling.

    Returns '' for blank or unrecognised input rather than guessing — an
    unknown clan is better stored empty (and visibly wrong to staff) than
    stored as a value no filter or validator will ever match.
    """
    value = raw.strip() if isinstance(raw, str) else ''
    if not value:
        return ''
    lowered = value.lower()
    if lowered in _CC_CLAN_ALIASES:
        return _CC_CLAN_ALIASES[lowered]
    return _CLANS_BY_LOWER.get(lowered, '')


def known_cc_age_category(raw: object) -> str:
    """The canonical AGE_CATEGORIES name for ``raw``, or '' if it names none.

    Unlike normalize_cc_age_category this does not default: pricing must give
    a blank or unrecognised age no budget, not a Neonate's.
    """
    value = raw.strip() if isinstance(raw, str) else ''
    return _AGE_CATEGORIES_BY_LOWER.get(value.lower(), '')


def normalize_cc_age_category(raw: str) -> str:
    """Map a creator age_category to its canonical models.AGE_CATEGORIES form.

    The creator emits lowercase ('neonate', 'ghoul'); the roster stores title
    case. This used to be a bare .capitalize(), which silently produced values
    outside AGE_CATEGORIES for anything the two lists disagreed on. Falls back
    to 'Neonate', matching the previous default for a missing value.
    """
    return known_cc_age_category(raw) or 'Neonate'
