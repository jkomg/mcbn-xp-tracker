"""Canonical clan and age-category names for creator drafts.

``character_data`` is client-authored JSON, so these take any value: anything
that is not a string reads as blank. They live here, not in the cc_admin
blueprint, because cc_xp prices drafts with the same age rule and cc_admin
already imports cc_xp.
"""
import re

from app.models import AGE_CATEGORIES, CLANS

_SURROGATES = re.compile('[\ud800-\udfff]')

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


def _has_lone_surrogate(text: str) -> bool:
    try:
        text.encode('utf-8')
    except UnicodeEncodeError:
        return True
    return False


def unencodable_text_problem(value: object) -> str:
    """Name the first string in ``value`` that cannot be encoded as UTF-8, or ''.

    ``json.loads`` accepts a lone UTF-16 surrogate (``"Allies\\ud800"``), but the
    string cannot be written to a response, so a page that renders it 500s (#555).
    Checks every string value and every dict key, recursively. The returned text
    says where, for an error message.
    """
    stack: list[tuple[object, str]] = [(value, '')]
    while stack:
        item, path = stack.pop()
        if isinstance(item, str):
            if _has_lone_surrogate(item):
                return path or 'value'
        elif isinstance(item, dict):
            for key, child in item.items():
                where = f'{path}.{key}' if path else str(key)
                if isinstance(key, str) and _has_lone_surrogate(key):
                    return f'{path or "value"} (a field name)'
                stack.append((child, where))
        elif isinstance(item, (list, tuple)):
            stack.extend((child, f'{path}[{i}]') for i, child in enumerate(item))
    return ''


UNENCODABLE_TEXT_MESSAGE = (
    'The sheet contains text that cannot be saved (an unpaired surrogate '
    'character, often from a bad paste) at: {where}. Remove or retype it.'
)


def scrub_unencodable_text(value):
    """Copy of ``value`` with lone surrogates in strings and keys replaced by U+FFFD.

    For display only: it lets pages render a draft stored before the save
    boundary refused them. Never write the result back.
    """
    if isinstance(value, str):
        return _SURROGATES.sub('\ufffd', value)
    if isinstance(value, dict):
        return {scrub_unencodable_text(k): scrub_unencodable_text(v) for k, v in value.items()}
    if isinstance(value, list):
        return [scrub_unencodable_text(v) for v in value]
    return value
