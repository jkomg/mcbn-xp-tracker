"""Character-creation XP budget maths, server side.

Mirrors apps/character-app/src/generator/ccXp.ts. Both read the budgets and
the banking cap from packages/rules/cc_xp.json, and both price trait raises
from packages/rules/xp_costs.json — the same table post-creation spends use —
so the creator, the roster grant, and the spend engine cannot drift apart.

The server recomputes rather than trusting a submitted total: the creator is a
browser app and the draft JSON is client-authored.
"""
from .cc_loresheet_effects import pick_index
from .cc_normalize import known_cc_age_category
from .looks import BEAUTIFUL, holds_stunning
from .shared_contract import load_json
from .xp_rules import XP_COSTS

_CC_XP = load_json('packages/rules/cc_xp.json')
_CLAN_RULES = load_json('packages/rules/clan_disciplines.json')
_CLAN_DISCIPLINES = {clan.lower(): set(names) for clan, names in _CLAN_RULES['clans'].items()}
_LOW_CLAN_DISCIPLINES = {
    name for clan in _CLAN_RULES['low_clans'] for name in _CLAN_RULES['clans'][clan]
}

CC_XP_BUDGETS: dict[str, int] = _CC_XP['budgets']
MAX_BANKED_XP: int = _CC_XP['max_banked_xp']

_ATTRIBUTE_MULTIPLIER = XP_COSTS['Attribute']['multiplier']
_SKILL_MULTIPLIER = XP_COSTS['Skill']['multiplier']
_LORESHEET_MULTIPLIER = XP_COSTS['Loresheet']['level_multiplier']
_SPECIALTY_COST = XP_COSTS['Skill Specialty']['flat_cost']
_ADVANTAGE_PER_DOT = XP_COSTS['Advantage (Merit/Background)']['flat_per_dot']
# Ceremonies cost the same as rituals; the table has one row for both.
_RITUAL_MULTIPLIER = XP_COSTS['Blood Sorcery Ritual']['level_multiplier']


def _as_int(value, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):  # OverflowError: inf
        return default


def _cumulative_cost(from_rating: int, to_rating: int, multiplier: int) -> int:
    """Cost of raising a trait step by step, e.g. 2->4 attributes = 3x5 + 4x5."""
    if to_rating <= from_rating:
        return 0
    return sum(level * multiplier for level in range(from_rating + 1, to_rating + 1))


def _spent_on_traits(base: dict | None, current: dict | None, multiplier: int) -> int:
    if not isinstance(base, dict) or not isinstance(current, dict):
        return 0
    return sum(
        _cumulative_cost(_as_int(base.get(key)), _as_int(current.get(key)), multiplier)
        for key in base
    )


def loresheet_spent(character_data: dict) -> int:
    purchases = character_data.get('loresheet_purchases')
    if not isinstance(purchases, list):
        return 0
    return sum(
        _as_int(p.get('dot')) * _LORESHEET_MULTIPLIER
        for p in purchases
        if isinstance(p, dict)
    )


def _dicts(value) -> list[dict]:
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def _text(value) -> str:
    return value.strip() if isinstance(value, str) else ''


def _has_mawla(character_data: dict) -> bool:
    """A Mawla bought as a background, or granted by a loresheet dot (#479).

    Grants are worked out from the catalogue, never read from the draft; with
    no readable catalogue there are none, and staff review says so.
    """
    if any(_text(b.get('name')) == 'Mawla' for b in _dicts(character_data.get('backgrounds'))):
        return True
    from .cc_background_stories import loresheet_grants  # avoid an import cycle at load
    return any(
        g.get('kind') == 'background' and g.get('name') == 'Mawla' and (_as_int(g.get('level')) or 0) > 0
        for g in loresheet_grants(character_data)
    )


def _loresheet_disciplines(character_data: dict) -> dict[str, tuple[str, bool]]:
    """Disciplines a held loresheet dot lets the character learn (#478), as
    ``{discipline: (loresheet name, at the in-clan price)}``.

    Worked out from the catalogue, never read from the draft's own
    ``loresheet_grants``. Where two dots name one Discipline, in-clan wins.
    """
    from .cc_background_stories import loresheet_grants  # avoid an import cycle at load
    opened: dict[str, tuple[str, bool]] = {}
    for g in loresheet_grants(character_data):
        if g.get('kind') != 'discipline':
            continue
        name = _text(g.get('name')).lower()
        in_clan = g.get('price') == 'in-clan'
        if name and (name not in opened or (in_clan and not opened[name][1])):
            opened[name] = (_text(g.get('loresheet')), in_clan)
    return opened


def _has_trade_among_equals(character_data: dict, loose: bool = False) -> bool:
    """The four-dot Low Clan loresheet, bought with freebies (a merit) or XP.

    ``loose`` (#582) also takes a ``loresheet_purchases`` entry that names Low Clan
    the way a purchase after approval does, as typed ("Low Clan"), matched like
    every other loresheet comparison (#590). Only the staff pick and the pricing of
    a RECORDED pick ask for it; creation pricing, the review and the open-choice
    check never do, so a draft's price is what it was before #582.
    """
    from .character_sheet import loresheet_purchase_matches  # avoid an import cycle at load
    return any(
        # Low Clan dot 4: by its sheet and dot when the Freebies merit names
        # them (#479), so a renamed sheet still counts; else by name.
        (m.get('loresheet_id') == 'low-clan' and type(m.get('loresheet_dot')) is int and m['loresheet_dot'] == 4)
        if isinstance(m.get('loresheet_id'), str)
        else _text(m.get('name')) == 'Low Clan: Trade Among Equals'
        for m in _dicts(character_data.get('merits'))
    ) or any(
        (p.get('loresheet_id') == 'low-clan' and _as_int(p.get('dot')) == 4)
        or (loose and loresheet_purchase_matches(p, 'low-clan', 4))
        for p in _dicts(character_data.get('loresheet_purchases'))
    )


def _trade_pick_effect() -> tuple[str | None, list]:
    """Where the Trade Among Equals pick is saved, from the catalogue: the
    ``loresheet_choices`` key (``low-clan:4:<effect index>``) and the pick's
    options, in order. ``(None, [])`` when there is no readable catalogue."""
    from .cc_background_stories import _catalog_entries  # avoid an import cycle at load
    entry = next((e for e in _catalog_entries() if e.get('id') == 'low-clan'), None)
    dot = next((d for d in _dicts(entry.get('dots')) if d.get('dot') == 4), None) if entry else None
    effects = dot.get('effects') if dot and isinstance(dot.get('effects'), list) else []
    index = next((i for i, e in enumerate(effects) if isinstance(e, dict) and e.get('kind') == 'pick'), None)
    if index is None:
        return None, []
    options = effects[index].get('options')
    return f'low-clan:4:{index}', options if isinstance(options, list) else []


def _trade_choice(character_data: dict) -> tuple[bool, str | None]:
    """The Trade Among Equals pick (#480) as ``(recorded, discipline)``.

    It is the option picked on Low Clan dot 4, in ``loresheet_choices``, read
    against the catalogue's options (never trusted from the draft's own
    ``loresheet_grants``). ``recorded`` is whether the draft has an entry for the
    pick at all; ``discipline`` is the option it names, or None when the entry
    is malformed or out of range. Not recorded means a draft saved before the
    choice existed (or no readable catalogue). Mirrors ``savedTradeChoice`` in
    ccPurchases.ts; eligibility is checked by the caller.
    """
    key, options = _trade_pick_effect()
    choices = character_data.get('loresheet_choices')
    if key is None or not isinstance(choices, dict) or key not in choices:
        return False, None
    choice = choices[key]
    picked = pick_index(choice.get('pick') if isinstance(choice, dict) else None)
    if picked is None or not 0 <= picked < len(options):
        return True, None
    option = options[picked]
    return True, (_text(option.get('label')).lower() if isinstance(option, dict) else None) or None


def _trade_eligible(discipline: str, clan: str, in_clan: set[str],
                    opened: dict[str, tuple[str, bool]]) -> bool:
    """Whether Trade Among Equals can price ``discipline`` (lowercase) in-clan: a
    Low Clan Discipline that is not the clan's own (Caitiff have none) and that no
    loresheet dot already prices in-clan."""
    return (discipline in _LOW_CLAN_DISCIPLINES and (clan == 'caitiff' or discipline not in in_clan)
            and not opened.get(discipline, ('', False))[1])


def _trade_pick(character_data: dict, purchases: list[dict], clan: str, in_clan: set[str],
                opened: dict[str, tuple[str, bool]],
                loose: bool = False) -> tuple[str | None, bool, str | None]:
    """The one Discipline Trade Among Equals prices in-clan, as ``(discipline,
    named by the player, stale pick)``; ``(None, False, None)`` when none applies yet.

    Eligible: a Low Clan Discipline that is not the clan's own (Caitiff have
    none) and that no loresheet dot already prices in-clan, so the pick is kept
    for another. The player's named Discipline wins when it is eligible. A named
    one that no longer is (clan change, another dot prices it in-clan) is stale:
    nothing gets the discount and the choice counts as open until they pick
    again (#480); so is an entry that is malformed or out of range. Only a draft
    with no entry for the choice at all (saved before it existed) takes the first
    eligible Discipline bought.

    ``loose`` (#582): a sheet that holds Low Clan dot 4 only as typed after approval
    ("Low Clan") counts for a RECORDED pick and nothing else. It never takes the
    first-bought fallback, so a sheet nobody has touched prices as it always did.
    """
    exact = _has_trade_among_equals(character_data)
    if clan == 'thin-blood' or not (exact or (loose and _has_trade_among_equals(character_data, loose=True))):
        return None, False, None

    def eligible(d: str) -> bool:
        return _trade_eligible(d, clan, in_clan, opened)

    recorded, named = _trade_choice(character_data)
    if recorded:
        # '' stands for a malformed or out-of-range entry: also stale, never the fallback.
        return (named, True, None) if named and eligible(named) else (None, False, named or '')
    if not exact:
        return None, False, None
    bought = (_text(p.get('discipline')).lower() for p in purchases if p.get('kind') == 'discipline')
    return next((d for d in bought if eligible(d)), None), False, None


def trade_pick_open_choice(character_data: dict) -> str | None:
    """A message when the saved Trade Among Equals pick no longer qualifies, so
    the choice is open again; None otherwise. Used with the catalogue's own
    open-choice check, which only sees that an option was picked."""
    clan = _text(character_data.get('clan')).lower()
    stale = _trade_pick(
        character_data, _dicts(character_data.get('cc_xp_purchases')), clan,
        _CLAN_DISCIPLINES.get(clan, set()), _loresheet_disciplines(character_data))[2]
    if stale is None:
        return None
    why = f'{stale.title()} no longer qualifies' if stale else 'the saved choice is not valid'
    return f'Low Clan • Trade Among Equals: choose another Discipline for Trade Among Equals ({why})'


def trade_among_equals_pick(character_data: dict, loose: bool = False) -> dict | None:
    """What staff see for Trade Among Equals: ``{discipline, named, stale}`` or
    None when the draft doesn't hold it. ``discipline`` is None while nothing is
    picked or bought; ``named`` is False for the older first-bought rule;
    ``stale`` is a saved pick that no longer qualifies ('' when it is malformed), else None.
    ``loose``: see ``_trade_pick`` (the staff pick on an approved sheet, #582)."""
    if not _has_trade_among_equals(character_data, loose=loose):
        return None
    clan = _text(character_data.get('clan')).lower()
    discipline, named, stale = _trade_pick(
        character_data, _dicts(character_data.get('cc_xp_purchases')), clan,
        _CLAN_DISCIPLINES.get(clan, set()), _loresheet_disciplines(character_data), loose)
    return {'discipline': discipline, 'named': named, 'stale': stale}


def trade_among_equals_pick_options(character_data: dict) -> tuple[str | None, list[tuple[int, str]]]:
    """What staff may record as the Trade Among Equals pick (#582): the
    ``loresheet_choices`` key it is saved under, and ``(option index, Discipline)``
    for each of the catalogue's options the sheet is eligible to pick (same test as
    pricing, so a recorded pick is never stale on arrival). No options for a
    sheet without the loresheet, a Thin-blood, or no readable catalogue."""
    key, options = _trade_pick_effect()
    clan = _text(character_data.get('clan')).lower()
    if key is None or clan == 'thin-blood' or not _has_trade_among_equals(character_data, loose=True):
        return key, []
    in_clan = _CLAN_DISCIPLINES.get(clan, set())
    opened = _loresheet_disciplines(character_data)
    return key, [
        (i, name) for i, option in enumerate(options)
        if isinstance(option, dict) and (name := _text(option.get('label')).lower())
        and _trade_eligible(name, clan, in_clan, opened)
    ]


def trade_among_equals_spend_discipline(character_data: dict) -> str | None:
    """The Discipline a character's Trade Among Equals prices in-clan when they
    buy it with XP after approval (#480), lowercase, or None.

    The same pick the creator prices (``_trade_pick``), read off the approved
    sheet, including its saved Starting XP purchases: a sheet with no recorded
    pick keeps the creation rule, the first eligible Discipline bought (#480). A
    sheet with neither gets no discount. A sheet that holds Low Clan dot 4 only as
    typed after approval ("Low Clan") gets the discount for a pick staff recorded
    on it (#582), and for nothing else.
    """
    clan = _text(character_data.get('clan')).lower()
    return _trade_pick(
        character_data, _dicts(character_data.get('cc_xp_purchases')), clan,
        _CLAN_DISCIPLINES.get(clan, set()), _loresheet_disciplines(character_data), loose=True)[0]


def _sheet_item(character_data: dict, key: str, name: str) -> dict | None:
    return next(
        (i for i in _dicts(character_data.get(key)) if _text(i.get('name')) == name), None
    )


def purchase_rows(character_data: dict) -> list[dict]:
    """Starting XP purchases as {label, cost, out_of_clan, teacher, price,
    forbidden, mismatch}.

    Covers cc_xp_purchases (schema v9): Disciplines, specialties, merits,
    backgrounds, rituals and ceremonies. Mirrors ccPurchases.ts. The draft
    stores no costs; a Discipline's is its new rating times the multiplier for
    this clan, where the starting rating is the powers on the sheet that were
    not themselves bought.

    Trade Among Equals makes one Low Clan Discipline cost the in-clan price: the
    one the player named on the loresheet (#480) if it is eligible; a named one
    that no longer is gets nobody the discount; a draft with no choice at all
    takes the first eligible one bought.

    A loresheet dot can open a Discipline (#478): the in-clan price or the
    out-of-clan one as its text says, and no Mawla needed. It is always flagged
    for review and named as the teacher, except for a Discipline natively in the
    character's own clan (no Trade Among Equals pick), which is in-clan anyway.

    out_of_clan marks a Discipline that needs a Storyteller to check it: not in
    clan, and not the one the predator type grants. teacher is what allows it: a
    Mawla, Trade Among Equals for its one Discipline, or the loresheet that
    opens it.

    price is the rate a Discipline was charged at, the one the cost above used:
    ``in-clan``, ``caitiff`` or ``out-of-clan`` (None for anything but a
    Discipline). The review page words its note from it, not from out_of_clan,
    which says only that a Storyteller should look: Tegyrius the Vizier 4 and
    Trade Among Equals are flagged yet charged the in-clan price (#478).

    forbidden marks one nothing can allow: Thin-bloods buy only Thin-Blood
    Alchemy, and nobody else can buy it.

    mismatch says how the sheet disagrees with the purchase, or is None. The
    browser writes both, so a small purchase could sit beside a larger item.
    Free picks are not checked here: staff review those on the sheet itself.
    """
    purchases = _dicts(character_data.get('cc_xp_purchases'))
    if not purchases:
        return []

    clan = _text(character_data.get('clan')).lower()
    in_clan = _CLAN_DISCIPLINES.get(clan, set())
    predator = character_data.get('predatorType')
    predator_discipline = (
        _text(predator.get('pickedDiscipline')).lower() if isinstance(predator, dict) else ''
    )
    has_mawla = _has_mawla(character_data)
    opened = _loresheet_disciplines(character_data)
    trade_pick = _trade_pick(character_data, purchases, clan, in_clan, opened)[0]
    bought_powers = {_text(p.get('name')) for p in purchases if p.get('kind') == 'discipline'}
    ratings: dict[str, int] = {}
    for power in _dicts(character_data.get('disciplines')):
        # Ingrained Discipline powers add no dot to the rating (#530).
        if _text(power.get('name')) not in bought_powers and power.get('source') != 'ingrained':
            name = _text(power.get('discipline')).lower()
            ratings[name] = ratings.get(name, 0) + 1

    # The rating each bought merit/background should have reached.
    paid_up_to: dict[str, int] = {}
    for p in purchases:
        if p.get('kind') in ('merit', 'background'):
            reached = max(_as_int(p.get('from')), 0) + max(_as_int(p.get('dots')), 1)
            name = _text(p.get('name'))
            paid_up_to[name] = max(paid_up_to.get(name, 0), reached)

    rows = []
    for p in purchases:
        kind, name = p.get('kind'), _text(p.get('name')) or '?'
        out_of_clan, forbidden, teacher, mismatch, price = False, False, None, None, None
        if kind == 'discipline':
            discipline = _text(p.get('discipline')).lower()
            rating = ratings[discipline] = ratings.get(discipline, 0) + 1
            if discipline == trade_pick or opened.get(discipline, ('', False))[1]:
                multiplier, price = XP_COSTS['Discipline (In-Clan)']['multiplier'], 'in-clan'
            elif clan == 'caitiff':
                multiplier, price = XP_COSTS['Caitiff Discipline']['multiplier'], 'caitiff'
            elif discipline in in_clan:
                multiplier, price = XP_COSTS['Discipline (In-Clan)']['multiplier'], 'in-clan'
            else:
                multiplier, price = XP_COSTS['Discipline (Out-of-Clan)']['multiplier'], 'out-of-clan'
            cost = rating * multiplier
            forbidden = (clan == 'thin-blood') != (discipline == 'thin-blood alchemy')
            out_of_clan = forbidden or (
                discipline not in in_clan and discipline != predator_discipline
            )
            # Any held dot that grants the Discipline is named to the Storyteller,
            # whatever it does to the price, unless the Discipline is natively in
            # the character's own clan with no Trade Among Equals pick involved
            # (Caitiff have every Discipline open, but none is natively theirs).
            via = None
            if discipline in opened and not forbidden:
                native = clan != 'caitiff' and discipline in in_clan and discipline != trade_pick
                via = None if native else opened[discipline][0]
            if via:
                out_of_clan = True
            if forbidden:
                teacher = None
            elif via:
                # A loresheet dot that opens the Discipline needs no Mawla (#478).
                teacher = via
            elif out_of_clan and discipline == trade_pick:
                teacher = 'Trade Among Equals'
            elif out_of_clan and has_mawla:
                teacher = 'Mawla'
            label = f'{discipline.title() or "?"} {rating}: {name}'
            power = _sheet_item(character_data, 'disciplines', name)
            if power is None:
                mismatch = 'Not on the sheet.'
            elif _text(power.get('discipline')).lower() != discipline:
                mismatch = 'The sheet lists this power under a different Discipline.'
        elif kind == 'specialty':
            cost = _SPECIALTY_COST
            label = f'Specialty: {_text(p.get("skill")).title()} ({name})'
            if not any(_text(s.get('name')) == name and s.get('skill') == p.get('skill')
                       for s in _dicts(character_data.get('skillSpecialties'))):
                mismatch = 'Not on the sheet.'
        elif kind in ('merit', 'background'):
            dots = max(_as_int(p.get('dots')), 1)
            cost = dots * _ADVANTAGE_PER_DOT
            start = max(_as_int(p.get('from')), 0)
            label = f'{kind.title()}: {name} +{dots}' + (f' (from {start})' if start else '')
            item = _sheet_item(character_data, f'{kind}s', name)
            level = _as_int(item.get('level')) if item else 0
            if item is None:
                # A Beautiful bought here and then raised is on the sheet as Stunning.
                raised = name == BEAUTIFUL and holds_stunning(character_data)
                mismatch = None if raised else 'Not on the sheet.'
            elif level > paid_up_to.get(name, 0):
                mismatch = (f'The sheet has {level} dots, but this accounts for '
                            f'{paid_up_to.get(name, 0)}. Check the rest comes from the predator type.')
        elif kind in ('ritual', 'ceremony'):
            item = _sheet_item(character_data, 'rituals' if kind == 'ritual' else 'ceremonies', name)
            if item is None:
                mismatch = 'Not on the sheet.'
            # The sheet's level wins if higher, so a small purchase can't buy a big one.
            level = max(_as_int(p.get('level')), _as_int(item.get('level')) if item else 0, 1)
            cost = level * _RITUAL_MULTIPLIER
            label = f'{kind.title()}: {name} (level {level})'
        else:
            continue
        rows.append({
            'label': label,
            'cost': cost,
            'out_of_clan': out_of_clan,
            'teacher': teacher,
            'price': price,
            'forbidden': forbidden,
            'mismatch': mismatch,
        })
    return rows


def compute_spent(character_data: dict) -> int:
    """Creation XP spent: trait raises + loresheet dots + cc_xp_purchases.

    Attribute/skill spend is measured against cc_base_attributes /
    cc_base_skills, the baseline the creator persists when the XP step is first
    entered (schema v8). Drafts created before v8 have no baseline, so their
    trait raises are not reconstructable and only loresheet spend counts —
    matching what those drafts were shown at the time.
    """
    return (
        loresheet_spent(character_data)
        + sum(row['cost'] for row in purchase_rows(character_data))
        + _spent_on_traits(
            character_data.get('cc_base_attributes'),
            character_data.get('attributes'),
            _ATTRIBUTE_MULTIPLIER,
        )
        + _spent_on_traits(
            character_data.get('cc_base_skills'),
            character_data.get('skills'),
            _SKILL_MULTIPLIER,
        )
    )


def era_xp_spent(character_data: dict) -> int:
    """XP an In-Memoriam ancilla spent during the era step.

    EraXpPicker applies these purchases straight onto the sheet (attributes,
    skills, disciplines, rituals, ceremonies) and records them in
    in_memoriam.era_xp_spends. They happen BEFORE the XP step captures its
    baseline, so compute_spent() cannot see them — they have to be subtracted
    from the era budget here instead.
    """
    in_memoriam = character_data.get('in_memoriam')
    if not isinstance(in_memoriam, dict):
        return 0
    spends = in_memoriam.get('era_xp_spends')
    if not isinstance(spends, list):
        return 0
    return sum(
        _as_int(s.get('xp_cost')) for s in spends if isinstance(s, dict)
    )


def _is_in_memoriam_ancilla(character_data: dict) -> bool:
    in_memoriam = character_data.get('in_memoriam')
    return (
        known_cc_age_category(character_data.get('age_category')) == 'Ancilla'
        and isinstance(in_memoriam, dict)
        and not in_memoriam.get('use_standard')
    )


def compute_budget(character_data: dict) -> int:
    """Creation budget the server is willing to grant against.

    Derived from the age category via CC_XP_BUDGETS, NOT read from the draft's
    cc_xp_budget: character_data is client-authored, so trusting that field let
    a mortal/fledgling/ghoul submit a nonzero budget and collect roster XP they
    never had.

    In-Memoriam ancilla budgets are era-derived and cannot be recomputed here
    without reimplementing the era rules, so in_memoriam.total_xp is still
    taken from the draft — but era spends are subtracted, and the banked result
    is capped at MAX_BANKED_XP regardless, which bounds the exposure from an
    inflated total to at most the cap. Staff also see budget/spent/banked on
    the review screen before approving.

    inherited_xp is deliberately ignored: nothing in the creator ever writes
    it (it is read in two display spots and always defaults to 0), so there is
    no legitimate non-zero source for it today. If banked inherited XP becomes
    a real mechanic it needs a server-side origin, not a client-supplied number.
    """
    if _is_in_memoriam_ancilla(character_data):
        in_memoriam = character_data.get('in_memoriam') or {}
        era_remainder = _as_int(in_memoriam.get('total_xp')) - era_xp_spent(character_data)
        # The cap applies to what survives the ERA step, before any Starting-XP
        # spending — EraXpPicker shows the player exactly this (banked, with the
        # rest marked wasted) and writes it into cc_xp_budget. Clamping only at
        # the end instead would refund era XP the player already forfeited: a
        # 60 XP pool with 40 spent leaves 20, of which 5 banks and 15 is lost,
        # so spending 3 more here must leave 2 — not 5.
        base = min(max(0, era_remainder), MAX_BANKED_XP)
    else:
        age = known_cc_age_category(character_data.get('age_category')).lower()
        base = CC_XP_BUDGETS.get(age, 0)
    return max(0, base)


def compute_banked_xp(character_data: dict) -> int:
    """XP carried into play, which becomes the roster character's creation_xp.

    Clamped to 0..MAX_BANKED_XP: an over-budget draft banks nothing, and
    anything above the cap is forfeit. The cap applies to every path including
    In-Memoriam ancilla — the intent is that players spend as much as possible
    at creation and bank only what they must.

    Note this is the *unspent* remainder, not the whole budget. Creation
    purchases never generate spend requests, so granting the full budget would
    hand out XP for traits the character already has on the sheet.

    The cap is also the backstop on the one input still taken from the draft
    (an In-Memoriam ancilla's era total): however inflated it is, at most
    MAX_BANKED_XP can reach the roster.
    """
    if not isinstance(character_data, dict):
        return 0
    remaining = compute_budget(character_data) - compute_spent(character_data)
    return max(0, min(remaining, MAX_BANKED_XP))
