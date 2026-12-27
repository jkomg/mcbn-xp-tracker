"""Held Discipline powers against the dots behind them: a staff warning (#571).

The server accepts whatever Discipline power entries a draft holds
(``disciplines``). Issue #571 asked whether a player's submit should check them
against the Discipline's dots. Decision: **no refusal and no change to what the
server accepts**; this module only gives the staff review pages a warning.

Why a warning (RULES.md, "Unclear cases follow the owner's past choices: allow
and flag for staff rather than block"; and a V5 rules question needs book text
in the repo, which none of the cases below has): loresheets, merits such as
Ingrained Discipline and Mystic of the Void, free or blanked powers and rituals
can all put a power on a sheet outside the plain "one power per dot" count, and
nothing in the repo says how many powers each dot gives.

What is warned about, and nothing else: a held power whose level is greater than
the dots in its Discipline. There is no separate dots field on a sheet: as the
creator counts it (ccPurchases ``disciplineRating``, mirrored by
``cc_merit_detail.rating_power_count``) a Discipline's dots are the powers held
in it that count toward the rating. The creator itself refuses a power above
``rating + 1`` before it is added (``needs Discipline N``), so a sheet it built
never trips this. A sheet whose only power in a Discipline is level 4 has one dot
and trips it: the example in #571 (``oblivion`` / Necrotic Plague / 4), which the
Ceremony prerequisite check (#545 item 2, cc_ceremonies) still accepts.

Not warned about, so no false warnings:

* powers marked ``source: "ingrained"`` (bought through Ingrained Discipline, #530):
  they add no dot by design and may sit at any level in the flaw's Discipline.
  Ingrained flags (``ingrained_review_flags`` / ``ingrained_orphan_flags``) already
  tell staff when the flaw is missing or the Discipline has too few dots. This also
  means a Discipline whose only held powers are ingrained-marked ("powers but zero
  dots") is left to those flags rather than warned about twice;
* Mystic of the Void picks: they are stored on the merit, not in ``disciplines``,
  so they are never seen here;
* loresheet dots, predator-type picks, Ghoul / Thin-blood / Caitiff powers and In
  Memoriam era XP: each lands in ``disciplines`` as an ordinary power that counts
  as a dot, so the plain count already covers it. Nothing here treats them
  differently.

Not checked, deliberately: the *number* of powers against the dots (a power count
is the dots in this data model, so there is nothing to compare), and amalgam
prerequisites (no book text in the repo; Descendant of Baron Vollgirre's
substitution rule makes them a judgement call).

Read-only: nothing is saved or refused, and the draft is never changed. Names are
compared trimmed and case-insensitively, and the sheet is client-authored, so
nothing here trusts its shape.
"""
from __future__ import annotations

from typing import Any

INGRAINED_SOURCE = 'ingrained'


def _key(value: Any) -> str:
    return value.strip().casefold() if isinstance(value, str) else ''


def _level(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def discipline_power_problems(char_data: Any) -> list[str]:
    """One line per held power whose level is above its Discipline's dots; ``[]`` when none."""
    held = char_data.get('disciplines') if isinstance(char_data, dict) else None
    if not isinstance(held, list):
        return []
    # Grouped by Discipline, in the order each first appears. Ingrained-marked
    # powers neither add a dot nor are judged.
    groups: dict[str, list[dict]] = {}
    for power in held:
        if (isinstance(power, dict) and _key(power.get('discipline'))
                and power.get('source') != INGRAINED_SOURCE):
            groups.setdefault(_key(power['discipline']), []).append(power)
    lines: list[str] = []
    for key, powers in groups.items():
        dots = len(powers)
        title = ' '.join(w[:1].upper() + w[1:] for w in key.split(' '))
        for power in powers:
            level = _level(power.get('level'))
            if level is None or level <= dots:
                continue
            name = power['name'].strip() if isinstance(power.get('name'), str) and power['name'].strip() else 'A power'
            lines.append(f'{title}: {name} is a level {level} power, but the sheet holds only '
                         f'{dots} {title} power{"" if dots == 1 else "s"} ({dots} dot{"" if dots == 1 else "s"}).')
    return lines
