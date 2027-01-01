"""Coterie management routes — creation, setup, public view, and blanking."""

import logging
import re
from datetime import datetime, timezone

from flask import (
    Blueprint, render_template, request, redirect, url_for, flash, abort,
    session,
)

from app.auth import require_staff, require_login, get_player_discord_id, is_staff
from app.cc_flaw_links import donation_flaw_notes
from app.coterie_donations import (PURCHASE_CATEGORY, blocking_reason,
                                   orphaned_backgrounds, purchase_price)
from app.db import (
    db, Coterie, CoterieMember, CoterieAdvantage, CoterieInvitation,
    DbCharacter, DbCharacterBackground, DbSpendRequest,
)
from app.db_errors import commit_may_have_applied
from app.db_service import DBService

# Creation-phase limits (V5 house rules)
_CREATION_DOMAIN_MAX = 3   # max dots in any single domain rating at creation
_CREATION_FLAW_MAX = 4     # max flaw dots (each grants +1 Advantage/Background dot)
_CREATION_DOTS_PER_MEMBER = 2  # free dots each member contributes at formation

# Internal tag on the advantages, flaws and allocations made through the formation
# routes. Sign-off counts only rows carrying it as the creation pool, and the
# formation routes (which hold the formation lock and enforce the dot limits) are
# the ONLY writers allowed to produce it: no free-text field may carry it.
_CREATION_MARKER = '__creation__'

logger = logging.getLogger(__name__)

bp = Blueprint('coteries', __name__)
db_service = DBService()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _other_lots_note(result: dict) -> str:
    """Flash suffix when a blank joins others still out on the same background."""
    if result.get('outstanding_lots', 1) <= 1:
        return ''
    return (
        f' {result["dots_blanked_total"]} dot(s) are now blanked in all; the next '
        f'return is Night {result["next_release_night_number"]}.'
    )


def _slugify(name: str) -> str:
    slug = name.lower().strip()
    slug = re.sub(r'[^\w\s-]', '', slug)
    slug = re.sub(r'[\s_]+', '-', slug)
    slug = re.sub(r'-+', '-', slug).strip('-')
    return slug or 'coterie'


def _staff_name() -> str:
    return session.get('staff_user') or session.get('discord_name') or 'staff'


def _claim(model, row_id: int, expected: dict, **values) -> bool:
    """The FIRST write of a state change: a conditional UPDATE, then True if it matched.

    `UPDATE ... WHERE id = :id AND <column> = <expected>` takes the write lock (on
    Turso it opens the transaction with BEGIN IMMEDIATE, on SQLite it takes the write
    lock), and it matches only while the row is still in the state the route checked
    on an unlocked read. A second staff member who got there first leaves it matching
    no row: this returns False after rolling back, and the route refuses without
    writing anything or an audit row. The same shape as the status-checked UPDATE in
    DBService.approve_spend (#577). `expected` maps column name -> required value
    (None means IS NULL); pass {} to take the lock on a row that must merely still
    exist, with `values` writing a column to itself.
    """
    table = model.__table__
    conditions = [table.c.id == row_id]
    for column, wanted in expected.items():
        conditions.append(table.c[column].is_(None) if wanted is None
                          else table.c[column] == wanted)
    result = db.session.execute(table.update().where(*conditions).values(**values))
    if result.rowcount != 1:
        db.session.rollback()
        return False
    return True


def _delete_advantage(adv_id: int, coterie_id: int) -> bool:
    """Delete one advantage row with a conditional DELETE; True only if it matched one.

    The write lock is already held by the caller (`_lock_pool`), so the row it just
    re-read cannot vanish before this runs. The rowcount is still checked, because
    an audit row must never be committed for a delete that matched nothing: ORM
    `session.delete()` on a row someone else already removed only warns and still
    lets the commit through. False rolls back, undoing any pool credit or take-back
    already staged, so nothing is written, refunded twice or audited.
    """
    table = CoterieAdvantage.__table__
    result = db.session.execute(
        table.delete().where(table.c.id == adv_id, table.c.coterie_id == coterie_id))
    if result.rowcount != 1:
        db.session.rollback()
        return False
    return True


_ALREADY_REMOVED = ('That advantage was already removed. Reload to see '
                    'the current sheet.')


def _lock_forming(coterie: Coterie) -> bool:
    """Take the write lock and confirm the coterie is still in formation.

    Every route that changes what sign-off reviews (the creation dots, flaws and
    allocations, the member list that sizes the pool, the free-dot pool itself)
    calls this BEFORE it reads the pool or validates anything, and submission
    does the same before it validates. The conditional UPDATE is the first write,
    so it holds the write lock until the route commits or rolls back; a request
    that checked 'forming' on an unlocked read and then lost the race to a
    submission or an approval matches no row and is refused, changing nothing.
    Everything the session loaded before the lock is stale (another request may
    have changed the pool in between), so it is expired and re-read under the lock.
    A caller that then refuses must roll back (`_refuse`) to release the lock.
    """
    if not _claim(Coterie, coterie.id, {'creation_state': 'forming'},
                  updated_at=datetime.now(timezone.utc)):
        return False
    db.session.expire_all()
    return True


def _lock_pool(coterie: Coterie) -> bool:
    """Take the write lock on a coterie of any state and re-read it.

    For a route that spends or edits the free-dot pool but is also legitimate
    after formation (a member adding a pool advantage): it only has to be
    serialised against submission, which holds the same lock while it validates.
    """
    if not _claim(Coterie, coterie.id, {}, status=Coterie.__table__.c.status):
        return False          # the coterie was deleted in the meantime
    db.session.expire_all()
    return True


def _carries_creation_marker(*texts: str) -> bool:
    """Whether any user-supplied text contains the reserved formation marker."""
    return any(_CREATION_MARKER in (t or '') for t in texts)


def _member_under_lock(coterie: Coterie, member_id: int) -> CoterieMember | None:
    """The acting member, re-read after the lock expired the session.

    Staff may remove a member between the unlocked check and the lock; the object
    loaded before is then gone and touching it would raise.
    """
    member = db.session.get(CoterieMember, member_id)
    if member is None or member.coterie_id != coterie.id:
        return None
    return member


_NOT_A_MEMBER = 'You are no longer a member of this coterie.'
_NOT_ACTING = ('That character is no longer active or no longer yours, so it cannot '
               'act in this coterie.')


def _acting_problem(member: CoterieMember, discord_id: str) -> str | None:
    """Whether the character acting is still one this player may act as.

    Checked on the member as re-read under the write lock: the unlocked check at
    the top of a route can pass for a character that was retired, or handed to
    another player, a moment before the lock was taken. Read fresh, the character
    is no longer active or no longer carries this Discord id.
    """
    character = member.character
    if character is None or not character.active or character.player_discord != discord_id:
        return _NOT_ACTING
    return None

# A pool advantage's rating is 1 to 5 dots (the V5 background and merit range); the
# cap also keeps an absurd number from reaching the database (an integer too large
# for it is an unhandled error).
_MAX_ADVANTAGE_DOTS = 5


def _parse_dots(raw: str | None, default: int = 1) -> int | None:
    """A whole number of dots from a form field, or None if it is not one.

    Missing means `default`. Anything else must be plain ASCII digits: a sign, a
    decimal, text, or digits that int() reads but nobody typed (superscripts) are
    refused, not silently turned into the default.
    """
    if raw is None:
        return default
    raw = raw.strip()
    # Longer than any rating could be: int() refuses more than 4300 digits with an
    # unhandled ValueError, and a number that big is not a rating anyway.
    if not (raw.isascii() and raw.isdigit()) or len(raw) > 18:
        return None
    return int(raw)


def _refuse(slug: str, message: str, category: str = 'danger'):
    """Refuse after the write lock was taken: release it, then explain."""
    db.session.rollback()
    flash(message, category)
    return redirect(url_for('coteries.view', slug=slug))


def _commit_audited(actor: str, action_type: str, target: str,
                    details: str, what: str,
                    also: tuple[tuple[str, str, str], ...] = ()) -> bool:
    """Commit the pending change and its audit row as one transaction.

    `also` holds further rows for the same commit, as (action type, target, details):
    entries that belong under a character's name as well as the coterie's.

    The audit row is staged on the session, so it lands in the same commit as
    the change it records: both persist or neither does (a failed audit write
    must not leave an unaudited approval). Log-only, like the other coterie
    audit entries: no Sheets mirror call is made here (the nightly reconcile
    backfills audit rows to the sheet like any other action). `what` completes
    "Could not ...", e.g. "approve The Accord".

    Returns True when committed. Otherwise flashes why and returns False, and the
    caller redirects. Two different failures, as in the spend approval:
      * the commit failed: the session is rolled back, so nothing was changed, and
        the user is told to try again;
      * the adapter says the commit MAY have reached Turso (COMMIT was sent, the
        answer was lost): the change and its audit row may both be saved, so the
        user is told to check before retrying, never that nothing changed.
    """
    try:
        for row_type, row_target, row_details in also:
            db_service.stage_audit_row(actor, row_type, row_target, row_details)
        db_service.stage_audit_row(
            staff_user=actor, action_type=action_type, target=target,
            details=details)
        db.session.commit()
    except Exception as exc:
        try:
            db.session.rollback()
        except Exception:
            pass
        if commit_may_have_applied(exc):
            logger.error('%s: commit outcome unknown', action_type, exc_info=True)
            flash(f'Could not confirm that the request to {what} succeeded: the '
                  'database did not answer. It may have been saved; check the '
                  'audit log and the coterie page before trying again.', 'warning')
        else:
            logger.exception('%s failed', action_type)
            flash(f'Could not {what}; nothing was changed. Try again.', 'danger')
        return False
    return True


def _get_coterie_or_404(slug: str) -> Coterie:
    coterie = Coterie.query.filter_by(slug=slug).first()
    if not coterie:
        abort(404)
    return coterie


def _get_player_characters(discord_id: str) -> list[DbCharacter]:
    """All active characters belonging to this Discord user."""
    if not discord_id:
        return []
    return (
        DbCharacter.query
        .filter_by(player_discord=discord_id, active=True)
        .order_by(DbCharacter.character_name)
        .all()
    )


def _get_acting_member(coterie: Coterie, discord_id: str) -> CoterieMember | None:
    """Resolve which of this player's characters acts in this coterie.

    Players routinely have more than one active character, so the acting
    character is the one actually in *this* coterie rather than an arbitrary
    pick from the roster.

    Retirement and death set `active=False` but leave the membership row in
    place, so activity is checked here rather than assumed: without it a
    retired character keeps reading the private sheet and spending the pool.
    """
    if not discord_id:
        return None
    return (
        CoterieMember.query
        .join(DbCharacter, CoterieMember.roster_character_id == DbCharacter.id)
        .filter(
            CoterieMember.coterie_id == coterie.id,
            DbCharacter.player_discord == discord_id,
            DbCharacter.active,
        )
        .order_by(CoterieMember.joined_at.asc())
        .first()
    )


def _pending_invites(coterie: Coterie) -> list[CoterieInvitation]:
    return [i for i in coterie.invitations if i.status == 'pending']


def _get_pending_invite(coterie: Coterie, discord_id: str,
                        invite_id: int | None = None) -> CoterieInvitation | None:
    """A pending invitation held by one of this player's characters.

    `invite_id` binds the lookup to one specific invitation. A player can hold
    more than one invitation to the same coterie — two of their characters can
    both be invited — so accept/decline must name the invitation they mean
    rather than take whichever is oldest. Callers that only ask "does this
    player have any invitation here" (read access, the view banner) omit it.
    """
    if not discord_id:
        return None
    query = (
        CoterieInvitation.query
        .join(DbCharacter, CoterieInvitation.roster_character_id == DbCharacter.id)
        .filter(
            CoterieInvitation.coterie_id == coterie.id,
            CoterieInvitation.status == 'pending',
            DbCharacter.player_discord == discord_id,
            # Same reason _get_acting_member checks it: retirement and death
            # leave the invitation row in place, and an invitation grants read
            # access to a private sheet.
            DbCharacter.active,
        )
    )
    if invite_id is not None:
        query = query.filter(CoterieInvitation.id == invite_id)
    return query.order_by(CoterieInvitation.created_at.asc()).first()


def _can_view(coterie: Coterie) -> bool:
    """Coterie sheets are private to members, pending invitees, and staff.

    An invitee needs to read the sheet to decide whether to accept, so they get
    read access while their invitation stands — but no membership rights.
    """
    if is_staff():
        return True
    discord_id = get_player_discord_id()
    if _get_acting_member(coterie, discord_id) is not None:
        return True
    return _get_pending_invite(coterie, discord_id) is not None


def _member_by_character_name(coterie: Coterie, name: str) -> CoterieMember | None:
    if not name:
        return None
    for m in coterie.members:
        if m.character and m.character.character_name == name:
            return m
    return None


def _pool_available(coterie: Coterie) -> int:
    return sum(m.free_dots_remaining for m in coterie.members)


def _unique_active_member(coterie: Coterie, name: str) -> CoterieMember | None:
    """The one active member whose character is named exactly `name`, else None.

    A row records its owner only as a character name, so the name is all there is to
    go on. None for a name that no member holds (the owner left or was renamed), that
    belongs to a retired or dead character, or that two members hold (a stale name a
    newer character reused): handing dots to a guess is how a pool grows.
    """
    if not name:
        return None
    found = [m for m in coterie.members
             if m.character and m.character.character_name == name]
    if len(found) != 1 or not found[0].character.active:
        return None
    return found[0]


def _refundable_creation_dots(coterie: Coterie, adv: CoterieAdvantage,
                              owner_name: str) -> tuple[int, str]:
    """How many of a removed creation merit/background's dots can go back, and why not.

    Removing a row (by staff or by a member) may only ever move dots from "spent on this
    row" back to "free", never create one, so the answer is the smaller of:

    * the row's dots, and zero unless its owner is still a single, active member of the
      coterie (`_unique_active_member`). Dots a departed member spent stay spent;
    * the dots the pool leaves unaccounted for: the budget (`total`: 2 per current member
      plus flaw bonus) less what is free, less every *other* non-flaw row, less the
      Chasse/Lien/Portillon ratings. Allocating to a rating writes no row, so the ratings
      are the only record of that spend. It errs low: a rating staff raised by hand makes
      the answer smaller, never larger.

    Without the second bound the first one is not enough: a member who left takes their
    own 2 dots out of the total while whatever they spent stays on the sheet, so the
    members left would be refunded dots that other spends already used.

    Returns `(dots, reason)`; the reason says what held a shortfall back.
    """
    dots = adv.dots
    if _unique_active_member(coterie, owner_name) is None:
        return 0, f'{owner_name} is no longer an active member of the coterie'
    others = sum(a.dots for a in coterie.advantages
                 if a.advantage_type != 'flaw' and a.id != adv.id)
    ratings = coterie.chasse + coterie.lien + coterie.portillon
    headroom = _creation_budget(coterie)['total'] - _pool_available(coterie) \
        - others - ratings
    refund = max(0, min(dots, headroom))
    if refund < dots:
        return refund, ('the rest is already spent elsewhere on the sheet, so returning '
                        'it would give the coterie more dots than its members were given')
    return refund, ''


def _return_creation_dots(coterie: Coterie, adv: CoterieAdvantage) -> tuple[str, str]:
    """Put a removed creation merit/background's refundable dots back in the pool.

    One rule for the staff removal (#656) and the member's own undo (#658): see
    `_refundable_creation_dots`. Returns what happened, as (audit wording, flash wording).
    """
    dots, added_by = adv.dots, adv.added_by
    returned, why = _refundable_creation_dots(coterie, adv, added_by)
    if returned:
        _credit_pool(coterie, returned, prefer=_unique_active_member(coterie, added_by))
    if returned == dots:
        return (f'{returned} dot(s) returned to {added_by}',
                f'{returned} creation dot(s) returned')
    return (f'{returned} dot(s) returned, {dots - returned} not returned: {why}',
            f'{returned} creation dot(s) returned, {dots - returned} not returned ({why})')


def _drain_pool(coterie: Coterie, dots: int,
                prefer: CoterieMember | None = None) -> bool:
    """Take `dots` out of the shared free-dot pool.

    Returns False (changing nothing) when the pool is short. Creation dots are
    spent collectively, so the check is on the pool total — checking a single
    member's balance lets another member's click bypass it.
    """
    if _pool_available(coterie) < dots:
        return False
    order = list(coterie.members)
    if prefer is not None:
        order.sort(key=lambda m: m.id != prefer.id)
    remaining = dots
    for m in order:
        take = min(m.free_dots_remaining, remaining)
        m.free_dots_remaining -= take
        remaining -= take
        if remaining <= 0:
            break
    return True


def _credit_pool(coterie: Coterie, dots: int,
                 prefer: CoterieMember | None = None) -> None:
    """Return `dots` to the pool, preferring whoever originally put them in."""
    target = prefer if prefer is not None else (coterie.members[0] if coterie.members else None)
    if target is not None:
        target.free_dots_remaining += dots


# ---------------------------------------------------------------------------
# Members + staff: coterie index
# ---------------------------------------------------------------------------

@bp.route('/')
@require_login
def index():
    """Staff see every coterie; players see only the ones they belong to.

    Pending invitations are listed separately so an invited player can find
    the ask without being a member yet.
    """
    discord_id = get_player_discord_id()
    my_invites = []
    query = Coterie.query.filter(Coterie.status.in_(['active', 'pending']))
    if not is_staff():
        my_invites = (
            CoterieInvitation.query
            .join(DbCharacter, CoterieInvitation.roster_character_id == DbCharacter.id)
            .filter(
                CoterieInvitation.status == 'pending',
                DbCharacter.player_discord == discord_id,
                DbCharacter.active,
            )
            .all()
        )
        # These duplicate _get_acting_member/_get_pending_invite inline, so they
        # need the same activity filter. Without it a retired character's coterie
        # still appears here — name, description, status, member count — even
        # though view() denies access to the sheet itself.
        my_ids = [
            row.coterie_id for row in (
                CoterieMember.query
                .join(DbCharacter, CoterieMember.roster_character_id == DbCharacter.id)
                .filter(DbCharacter.player_discord == discord_id, DbCharacter.active)
                .all()
            )
        ]
        if not my_ids:
            return render_template('coteries/index.html', coteries=[],
                                   my_invites=my_invites)
        query = query.filter(Coterie.id.in_(my_ids))
    coteries = query.order_by(Coterie.name).all()
    return render_template('coteries/index.html', coteries=coteries,
                           my_invites=my_invites)


# ---------------------------------------------------------------------------
# Members + staff: coterie page
#
# A coterie sheet carries staff sign-off notes, the creation pool and donation
# state, so it is private to its own members and staff. The public, in-character
# view of a coterie is its Chronicle Wiki page, which the sync builds from
# active coteries only.
# ---------------------------------------------------------------------------

@bp.route('/<slug>')
@require_login
def view(slug: str):
    coterie = _get_coterie_or_404(slug)
    if not _can_view(coterie):
        abort(404)

    # Donated backgrounds: from member PCs, grouped by character
    donated_bgs = DbCharacterBackground.query.filter_by(
        donated_coterie_id=coterie.id
    ).all()
    # Backgrounds the coterie kept when their donor left play. They stay in the
    # pool and stay usable; a remaining member may buy one at standard price to
    # take ownership.
    orphaned_bgs = orphaned_backgrounds(coterie.id)

    # Determine if the current player is a member (for blanking controls)
    player_char = None
    my_backgrounds = []
    my_pending = []
    orphan_offers = {}
    acting_member = _get_acting_member(coterie, get_player_discord_id())
    is_member = acting_member is not None
    if acting_member is not None:
        player_char = acting_member.character
        # Backgrounds the player can donate (not already donated or pending anywhere)
        my_backgrounds = DbCharacterBackground.query.filter_by(
            character_name=player_char.character_name,
            donated_coterie_id=None,
            donation_pending_coterie_id=None,
        ).filter(DbCharacterBackground.dots_total > 0).all()
        # Backgrounds this player has pending for this coterie
        my_pending = DbCharacterBackground.query.filter_by(
            character_name=player_char.character_name,
            donation_pending_coterie_id=coterie.id,
        ).all()
        # Price and eligibility per orphaned background, resolved server-side —
        # the template must not decide who may buy what.
        orphan_offers = {
            bg.id: {
                'price': purchase_price(bg),
                'blocked': blocking_reason(bg, player_char.character_name),
            }
            for bg in orphaned_bgs
        }

    # Pool items: hide creation-tagged entries from the pool only while forming
    # (they appear in the formation panel instead); once submitted/active they join the pool
    forming = _is_forming(coterie)
    public_advantages = [
        a for a in coterie.advantages
        if not (forming and a.notes == _CREATION_MARKER)
    ]
    pool_backgrounds = [a for a in public_advantages if a.advantage_type == 'background']
    pool_merits = [a for a in public_advantages if a.advantage_type == 'merit']
    pool_flaws = [a for a in public_advantages if a.advantage_type == 'flaw']

    # XP donations: approved spends flagged for this coterie
    from sqlalchemy import func as _func
    # purchased_background_id distinguishes a member buying an orphaned
    # background from a donation of XP to the coterie. Both carry coterie_id, so
    # without this exclusion a purchase shows up in the donations table and its
    # cost inflates the total the coterie appears to have been given.
    xp_donations = DbSpendRequest.query.filter(
        DbSpendRequest.coterie_id == coterie.id,
        DbSpendRequest.purchased_background_id.is_(None),
        _func.lower(DbSpendRequest.status) == 'approved',
    ).order_by(DbSpendRequest.review_date.desc()).all()
    xp_donations_total = sum(s.verified_cost or 0 for s in xp_donations)

    # Pending XP donations (submitted but not yet approved)
    pending_xp_donations = DbSpendRequest.query.filter(
        DbSpendRequest.coterie_id == coterie.id,
        DbSpendRequest.purchased_background_id.is_(None),
        _func.lower(DbSpendRequest.status) == 'pending',
    ).order_by(DbSpendRequest.timestamp.desc()).all()

    return render_template(
        'coteries/view.html',
        coterie=coterie,
        donated_bgs=donated_bgs,
        pool_backgrounds=pool_backgrounds,
        pool_merits=pool_merits,
        pool_flaws=pool_flaws,
        is_member=is_member,
        player_char=player_char,
        my_backgrounds=my_backgrounds,
        my_pending=my_pending,
        pending_donation_flaws=donation_flaw_notes(my_pending),
        is_staff_user=is_staff(),
        is_forming=forming,
        budget=_creation_budget(coterie),
        pool_available=_pool_available(coterie),
        orphaned_bgs=orphaned_bgs,
        orphan_offers=orphan_offers,

        pending_invites=_pending_invites(coterie),
        my_invite=_get_pending_invite(coterie, get_player_discord_id()),
        xp_donations=xp_donations,
        xp_donations_total=xp_donations_total,
        pending_xp_donations=pending_xp_donations,
    )


# ---------------------------------------------------------------------------
# Staff: create coterie
# ---------------------------------------------------------------------------

@bp.route('/new', methods=['GET', 'POST'])
@require_staff
def new():
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        description = request.form.get('description', '').strip()
        channel_id = request.form.get('discord_channel_id', '').strip() or None

        if not name:
            flash('Coterie name is required.', 'danger')
            return render_template('coteries/new.html')

        slug = _slugify(name)
        # Ensure slug uniqueness
        base_slug = slug
        counter = 1
        while Coterie.query.filter_by(slug=slug).first():
            slug = f'{base_slug}-{counter}'
            counter += 1

        if Coterie.query.filter_by(name=name).first():
            flash(f'A coterie named "{name}" already exists.', 'danger')
            return render_template('coteries/new.html')

        now = datetime.now(timezone.utc)
        coterie = Coterie(
            name=name,
            slug=slug,
            description=description,
            discord_channel_id=channel_id,
            status='pending',
            created_at=now,
            updated_at=now,
        )
        db.session.add(coterie)
        if not _commit_audited(_staff_name(), 'coterie_created', name,
                               'Created by staff (pending).', f'create "{name}"'):
            return render_template('coteries/new.html')
        flash(f'Coterie "{name}" created.', 'success')
        return redirect(url_for('coteries.manage', slug=coterie.slug))

    return render_template('coteries/new.html')


# ---------------------------------------------------------------------------
# Staff: manage coterie (members + advantages)
# ---------------------------------------------------------------------------

@bp.route('/<slug>/manage')
@require_staff
def manage(slug: str):
    coterie = _get_coterie_or_404(slug)
    existing_ids = [m.roster_character_id for m in coterie.members]
    available_chars = DbCharacter.query.filter(
        DbCharacter.active,
        ~DbCharacter.id.in_(existing_ids) if existing_ids else True,
    ).order_by(DbCharacter.character_name).all()

    pending_donations = DbCharacterBackground.query.filter_by(
        donation_pending_coterie_id=coterie.id,
    ).order_by(DbCharacterBackground.character_name, DbCharacterBackground.background_name).all()

    return render_template(
        'coteries/manage.html',
        coterie=coterie,
        available_chars=available_chars,
        pending_donations=pending_donations,
        # Flaws linked to each background on the character's sheet (#264),
        # pre-filling the flaw notes staff approve with.
        donation_flaws=donation_flaw_notes(pending_donations),
    )


@bp.route('/<slug>/members', methods=['POST'])
@require_staff
def add_member(slug: str):
    coterie = _get_coterie_or_404(slug)
    char_id = request.form.get('character_id', type=int)
    char = DbCharacter.query.get(char_id)
    if not char:
        flash('Character not found.', 'danger')
        return redirect(url_for('coteries.manage', slug=slug))

    # One character per coterie per player enforced by DB unique constraint
    if CoterieMember.query.filter_by(coterie_id=coterie.id, roster_character_id=char.id).first():
        flash(f'{char.character_name} is already a member.', 'warning')
        return redirect(url_for('coteries.manage', slug=slug))

    member = CoterieMember(
        coterie_id=coterie.id,
        roster_character_id=char.id,
        free_dots_remaining=2,
        setup_complete=False,
        joined_at=datetime.now(timezone.utc),
    )
    db.session.add(member)
    db.session.commit()
    flash(f'{char.character_name} added to {coterie.name}.', 'success')
    return redirect(url_for('coteries.manage', slug=slug))


@bp.route('/<slug>/members/<int:member_id>/remove', methods=['POST'])
@require_staff
def remove_member(slug: str, member_id: int):
    coterie = _get_coterie_or_404(slug)
    member = CoterieMember.query.filter_by(id=member_id, coterie_id=coterie.id).first_or_404()
    char_name = member.character.character_name

    # Un-donate any backgrounds donated by this character to this coterie. The
    # coterie's outstanding blanks on them are cancelled, so each goes back to
    # its owner at full rating.
    staff = session.get('staff_user') or session.get('discord_name') or 'staff'
    returned = DbCharacterBackground.query.filter_by(
        character_name=char_name,
        donated_coterie_id=coterie.id,
    ).all()
    returned_names = []
    for bg in returned:
        bg.donated_coterie_id = None
        dots = db_service.discard_outstanding_blanks(bg)
        returned_names.append(
            f'{bg.background_name} ({dots} blanked dot(s) cancelled)' if dots
            else bg.background_name
        )
    # Cancel any pending donation requests too
    withdrawn = DbCharacterBackground.query.filter_by(
        character_name=char_name,
        donation_pending_coterie_id=coterie.id,
    ).update({'donation_pending_coterie_id': None})

    db.session.delete(member)
    db.session.commit()
    # Always, not only when blanks were cancelled: the removal is a write in
    # its own right. After the commit, because log_action commits on its own
    # and must not land the un-donation without the member removal.
    details = f'Removed from {coterie.name}.'
    if returned_names:
        details += f' Donations returned: {", ".join(returned_names)}.'
    if withdrawn:
        details += f' Pending donation requests withdrawn: {withdrawn}.'
    db_service.log_action(
        staff_user=staff,
        action_type='coterie_member_removed',
        target=char_name,
        details=details,
    )
    flash(f'{char_name} removed from {coterie.name}.', 'success')
    return redirect(url_for('coteries.manage', slug=slug))


@bp.route('/<slug>/activate', methods=['POST'])
@require_staff
def activate(slug: str):
    coterie = _get_coterie_or_404(slug)
    if coterie.creation_state in ('forming', 'submitted'):
        flash(
            f'{coterie.name} has not been signed off: approve its '
            'formation first.',
            'warning',
        )
        return redirect(url_for('coteries.manage', slug=slug))
    coterie_name = coterie.name
    coterie.status = 'active'
    coterie.updated_at = datetime.now(timezone.utc)
    # One commit for the change and its audit row (log-only, no mirror).
    try:
        db_service.stage_audit_row(
            staff_user=session.get('staff_user') or session.get('discord_name') or 'staff',
            action_type='coterie_activated',
            target=coterie.name,
            details='Activated from the manage page.',
        )
        db.session.commit()
    except Exception:
        db.session.rollback()
        logger.exception('coterie activation failed')
        flash(f'Could not activate {coterie_name}; nothing was changed. '
              'Try again.', 'danger')
        return redirect(url_for('coteries.manage', slug=slug))
    flash(f'{coterie.name} is now active.', 'success')
    return redirect(url_for('coteries.manage', slug=slug))


@bp.route('/<slug>/edit', methods=['POST'])
@require_staff
def edit(slug: str):
    coterie = _get_coterie_or_404(slug)
    coterie.description = request.form.get('description', '').strip()
    channel_id = request.form.get('discord_channel_id', '').strip()
    if channel_id:
        coterie.discord_channel_id = channel_id
    coterie.updated_at = datetime.now(timezone.utc)
    db.session.commit()
    flash('Coterie updated.', 'success')
    return redirect(url_for('coteries.manage', slug=slug))


@bp.route('/<slug>/domain', methods=['POST'])
@require_staff
def update_domain(slug: str):
    """Staff: set Chasse / Lien / Portillon ratings."""
    coterie = _get_coterie_or_404(slug)
    coterie.chasse = max(0, min(5, request.form.get('chasse', 0, type=int)))
    coterie.lien = max(0, min(5, request.form.get('lien', 0, type=int)))
    coterie.portillon = max(0, min(5, request.form.get('portillon', 0, type=int)))
    coterie.updated_at = datetime.now(timezone.utc)
    db.session.commit()
    flash('Domain ratings updated.', 'success')
    return redirect(url_for('coteries.manage', slug=slug))


# ---------------------------------------------------------------------------
# Staff/member: add pool advantage
# ---------------------------------------------------------------------------

@bp.route('/<slug>/advantages', methods=['POST'])
@require_login
def add_advantage(slug: str):
    coterie = _get_coterie_or_404(slug)

    discord_id = get_player_discord_id()
    member = _get_acting_member(coterie, discord_id)
    player_char = member.character if member else None
    # Scalars first: the write lock below expires the session, and an expired
    # instance of a member staff removed in the meantime raises when touched.
    member_id = member.id if member else None

    # Must be a member or staff
    is_member_flag = member is not None
    if not is_member_flag and not is_staff():
        abort(403)

    name = request.form.get('name', '').strip()
    dots = _parse_dots(request.form.get('dots'))
    advantage_type = request.form.get('advantage_type', 'background')
    notes = request.form.get('notes', '').strip()

    if not name:
        flash('Advantage name is required.', 'danger')
        return redirect(url_for('coteries.view', slug=slug))

    if dots is None or not 1 <= dots <= _MAX_ADVANTAGE_DOTS:
        flash(f'Dots must be a whole number from 1 to {_MAX_ADVANTAGE_DOTS}.', 'danger')
        return redirect(url_for('coteries.view', slug=slug))

    if advantage_type not in ('background', 'merit', 'flaw'):
        advantage_type = 'background'

    # The marker is internal: only the formation routes may write it, so that
    # sign-off's count of creation dots and flaws cannot be forged from here.
    if _carries_creation_marker(name, notes):
        flash('That text is reserved and cannot be used in a name or notes.', 'danger')
        return redirect(url_for('coteries.view', slug=slug))

    added_by = player_char.character_name if player_char else 'staff'

    # Spending from the shared free dot pool (flaws add dots, don't spend them).
    # The pool is read under the write lock, so this cannot spend dots that a
    # submission, which holds the same lock while it validates, has just counted.
    if advantage_type != 'flaw' and is_member_flag and not is_staff():
        if not _lock_pool(coterie):
            abort(404)
        member = _member_under_lock(coterie, member_id)
        if member is None:
            return _refuse(slug, _NOT_A_MEMBER)
        problem = _acting_problem(member, discord_id)
        if problem:
            return _refuse(slug, problem)
        if not _drain_pool(coterie, dots, prefer=member):
            return _refuse(
                slug,
                f'Only {_pool_available(coterie)} free dot(s) remaining in the pool.',
            )

    adv = CoterieAdvantage(
        coterie_id=coterie.id,
        name=name,
        dots=dots,
        advantage_type=advantage_type,
        notes=notes,
        added_by=added_by,
        created_at=datetime.now(timezone.utc),
    )
    db.session.add(adv)
    coterie.updated_at = datetime.now(timezone.utc)
    db.session.commit()
    flash(f'Added {name} ({dots} dot{"s" if dots != 1 else ""}) to {coterie.name}.', 'success')
    return redirect(url_for('coteries.view', slug=slug))


@bp.route('/<slug>/advantages/<int:adv_id>/remove', methods=['POST'])
@require_staff
def remove_advantage(slug: str, adv_id: int):
    """Staff delete an advantage row.

    A row made by the formation routes (it carries the creation marker) is part of
    the creation-dot economy: a flaw credited bonus dots to the pool, a merit or
    background spent dots from it. While the coterie is forming, deleting one must
    settle the pool the way the member's own undo does (`creation_remove`), or the
    sheet drifts from its dots (#656): a removed flaw kept its bonus dots, a removed
    merit lost the dots spent on it. While the coterie is submitted (awaiting sign-off)
    it is refused: send it back to formation first. Any other row, and an active
    coterie, is just deleted, the pool untouched; every such deletion commits one
    audit row with it (`coterie_advantage_removed`, or
    `coterie_creation_advantage_removed` for a marked row), both or neither.
    """
    coterie = _get_coterie_or_404(slug)
    adv = CoterieAdvantage.query.filter_by(id=adv_id, coterie_id=coterie.id).first_or_404()
    if adv.notes == _CREATION_MARKER:
        # The marker is only ever written with the row and no route edits it, so the
        # unlocked read is enough to choose the path; everything else is re-read
        # under the lock below.
        return _staff_remove_creation_row(coterie, adv_id)
    # Two staff can both load this row before either writes. The lock is taken first
    # and the row re-read under it, so the second finds it gone and is refused: no
    # success flash, no second audit row (and the delete itself is checked too).
    if not _lock_pool(coterie):
        abort(404)               # the coterie was deleted in the meantime
    adv = CoterieAdvantage.query.filter_by(id=adv_id, coterie_id=coterie.id).first()
    if adv is None:
        return _refuse(slug, _ALREADY_REMOVED, 'warning')
    name, dots, adv_type, added_by = adv.name, adv.dots, adv.advantage_type, adv.added_by
    if not _delete_advantage(adv_id, coterie.id):
        return _refuse(slug, _ALREADY_REMOVED, 'warning')
    coterie.updated_at = datetime.now(timezone.utc)
    # Audited with the deletion in one commit. The details carry the kind, the dots
    # and who added it, never the free-text name or notes.
    if not _commit_audited(
            _staff_name(), 'coterie_advantage_removed', coterie.name,
            f'Removed a {adv_type} ({dots} dot(s)) added by {added_by}: '
            'pool unchanged.',
            f'remove "{name}"'):
        return redirect(url_for('coteries.view', slug=slug))
    flash(f'Removed {name} from pool.', 'success')
    return redirect(url_for('coteries.view', slug=slug))


def _staff_remove_creation_row(coterie: Coterie, adv_id: int):
    """Staff delete a row made by the formation routes, keeping the pool honest (#656).

    Same write lock and pool rules as `creation_remove`, run as staff:

    * the lock is taken first, and the row, the coterie's state and the pool are all
      read under it, so a submission, a member spending the pool, or another staff
      member removing the same row cannot slip between the check and the write;
    * forming + flaw: its bonus dots are taken back from the pool (the owner's first),
      or the removal is refused, changing nothing, while those dots are spent;
    * forming + merit or background: the dots spent on it go back to the member who
      spent them, and only while that member is still an active member of the coterie
      (see `_refundable_creation_dots`). A row whose owner has left, retired, been
      renamed or is ambiguous refunds nothing: the dots stay spent, as they did before
      this route settled the pool, because they cannot be given to anyone without
      risking a dot the pool never had. The refund is also capped by what the pool,
      the other rows and the domain ratings leave unaccounted for;
    * a submitted coterie (awaiting sign-off) refuses the removal, changing nothing:
      staff send it back to formation first, then remove the row. The state is read
      under the lock, so a removal that raced a submission is refused too;
    * an active coterie is not touched: the row is deleted and the pool left alone,
      as before, with an audit row saying the pool was unchanged.

    The change and its one audit row are a single commit (`_commit_audited`); a
    refusal rolls back and writes none.
    """
    slug = coterie.slug
    if not _lock_pool(coterie):
        abort(404)               # the coterie was deleted in the meantime
    adv = CoterieAdvantage.query.filter_by(
        id=adv_id, coterie_id=coterie.id, notes=_CREATION_MARKER).first()
    if adv is None:
        return _refuse(slug, _ALREADY_REMOVED, 'warning')
    name, dots, adv_type = adv.name, adv.dots, adv.advantage_type
    added_by = adv.added_by

    if coterie.creation_state == 'submitted':
        # Read under the lock, so a removal that raced a submission is refused too.
        # A submitted sheet's dots were validated and frozen against its rows; taking
        # a flaw out now would leave them spent with nothing paying for them, and
        # nothing re-checks the budget at sign-off.
        return _refuse(
            slug,
            f'Cannot remove "{name}" while {coterie.name} is awaiting sign-off. '
            'Send it back to formation first, then remove it.',
        )

    if not _is_forming(coterie):
        # Not forming (an active coterie): the pool is left as it was, but the
        # deletion is audited with its own commit like every other creation removal.
        if not _delete_advantage(adv_id, coterie.id):
            return _refuse(slug, _ALREADY_REMOVED, 'warning')
        coterie.updated_at = datetime.now(timezone.utc)
        if not _commit_audited(
                _staff_name(), 'coterie_creation_advantage_removed', coterie.name,
                f'Removed a creation {adv_type} ({dots} dot(s)) added by '
                f'{added_by}: pool unchanged.',
                f'remove "{name}"'):
            return redirect(url_for('coteries.view', slug=slug))
        flash(f'Removed {name} from pool.', 'success')
        return redirect(url_for('coteries.view', slug=slug))

    # Whoever took the flaw / spent the dots owns them, as in creation_remove. None
    # when that member has since left the coterie.
    owner = _member_by_character_name(coterie, added_by)
    if adv_type == 'flaw':
        # Judged on the pool total, not one member's balance: another member's
        # unspent dots can repay the bonus (see creation_remove).
        if not _drain_pool(coterie, dots, prefer=owner):
            return _refuse(
                slug,
                f'Cannot remove "{name}" — its bonus dot(s) have already been spent. '
                'Remove an allocation first.',
            )
        outcome = f'{dots} bonus dot(s) taken back from the pool'
        shown = outcome
    else:
        outcome, shown = _return_creation_dots(coterie, adv)
    # Checked before the audit row is staged; a miss rolls back the pool change above.
    if not _delete_advantage(adv_id, coterie.id):
        return _refuse(slug, _ALREADY_REMOVED, 'warning')
    coterie.updated_at = datetime.now(timezone.utc)
    if not _commit_audited(
            _staff_name(), 'coterie_creation_advantage_removed', coterie.name,
            f'Removed a creation {adv_type} ({dots} dot(s)) added by '
            f'{added_by}: {outcome}.',
            f'remove "{name}"'):
        return redirect(url_for('coteries.view', slug=slug))
    flash(f'Removed "{name}" — {shown}.', 'success')
    return redirect(url_for('coteries.view', slug=slug))


# ---------------------------------------------------------------------------
# Member: donate / un-donate background
# ---------------------------------------------------------------------------

@bp.route('/<slug>/donate/<int:bg_id>', methods=['POST'])
@require_login
def donate_background(slug: str, bg_id: int):
    """Player submits a background donation request — pending staff approval."""
    coterie = _get_coterie_or_404(slug)
    discord_id = get_player_discord_id()
    member = _get_acting_member(coterie, discord_id)
    if member is None:
        abort(403)
    player_char = member.character

    bg = DbCharacterBackground.query.filter_by(
        id=bg_id,
        character_name=player_char.character_name,
    ).first_or_404()

    if bg.donated_coterie_id:
        flash(f'{bg.background_name} is already donated to a coterie.', 'warning')
        return redirect(url_for('coteries.view', slug=slug))

    if bg.donation_pending_coterie_id:
        flash(f'{bg.background_name} already has a pending donation request.', 'warning')
        return redirect(url_for('coteries.view', slug=slug))

    bg.donation_pending_coterie_id = coterie.id
    coterie.updated_at = datetime.now(timezone.utc)
    db.session.commit()
    flash(
        f'Donation request for {bg.background_name} submitted — awaiting staff approval.',
        'success',
    )
    return redirect(url_for('coteries.view', slug=slug))


@bp.route('/<slug>/donate/<int:bg_id>/cancel', methods=['POST'])
@require_login
def cancel_donation(slug: str, bg_id: int):
    """Player cancels their own pending donation request."""
    coterie = _get_coterie_or_404(slug)
    discord_id = get_player_discord_id()
    member = _get_acting_member(coterie, discord_id)
    if member is None:
        abort(403)
    player_char = member.character

    bg = DbCharacterBackground.query.filter_by(
        id=bg_id,
        character_name=player_char.character_name,
        donation_pending_coterie_id=coterie.id,
    ).first_or_404()

    bg.donation_pending_coterie_id = None
    db.session.commit()
    flash(f'Donation request for {bg.background_name} cancelled.', 'info')
    return redirect(url_for('coteries.view', slug=slug))


@bp.route('/<slug>/donate/<int:bg_id>/approve', methods=['POST'])
@require_staff
def approve_donation(slug: str, bg_id: int):
    """Staff approves a pending background donation."""
    coterie = _get_coterie_or_404(slug)

    bg = DbCharacterBackground.query.filter_by(
        id=bg_id,
        donation_pending_coterie_id=coterie.id,
    ).first_or_404()

    # The marker is reserved for the formation routes (see _CREATION_MARKER).
    notes = request.form.get('flaw_notes', '').strip()
    if _carries_creation_marker(notes):
        flash('That text is reserved and cannot be used in flaw notes.', 'danger')
        return redirect(url_for('coteries.manage', slug=slug))

    # Claimed first, under the write lock: a request another staff member has just
    # approved or denied (or the player cancelled) matches no row, so nothing is
    # written twice and no second audit row is made.
    if not _claim(DbCharacterBackground, bg.id,
                  {'donation_pending_coterie_id': coterie.id},
                  donated_coterie_id=coterie.id, donation_pending_coterie_id=None):
        flash('This donation request is no longer pending (it was just approved, '
              'denied or withdrawn). Reload to see its current state.', 'warning')
        return redirect(url_for('coteries.manage', slug=slug))
    # Deliberately does NOT blank the dots. Donating hands the background to the
    # coterie as an asset its members spend over time through
    # blank_donated_background; it does not withhold the dots from everyone.
    # Setting dots_blanked = dots_total here drove dots_available to 0, which
    # both hid the coterie's Blank control (gated on dots_available > 0) and made
    # blank_character_background refuse with "only 0 available" — so the whole
    # donated-blanking mechanic was unreachable for a properly donated
    # background. undonate_background and remove_member discard the
    # coterie's outstanding blanks when the donation ends, returning the
    # background to its owner intact.

    if notes:
        flaw_adv = CoterieAdvantage(
            coterie_id=coterie.id,
            name=f'{bg.background_name} flaw(s)',
            dots=0,
            advantage_type='flaw',
            notes=notes,
            added_by='staff',
            created_at=datetime.now(timezone.utc),
        )
        db.session.add(flaw_adv)

    coterie.updated_at = datetime.now(timezone.utc)
    background_name, owner_name = bg.background_name, bg.character_name
    details = f'{background_name} donated to {coterie.name}.'
    if notes:
        details += ' Flaw notes recorded on the coterie.'
    if not _commit_audited(_staff_name(), 'coterie_donation_approved',
                           owner_name, details,
                           f'approve {background_name} ({owner_name})'):
        return redirect(url_for('coteries.manage', slug=slug))
    flash(f'{background_name} ({owner_name}) approved and added to {coterie.name}.', 'success')
    return redirect(url_for('coteries.manage', slug=slug))


@bp.route('/<slug>/donate/<int:bg_id>/deny', methods=['POST'])
@require_staff
def deny_donation(slug: str, bg_id: int):
    """Staff denies a pending background donation."""
    coterie = _get_coterie_or_404(slug)

    bg = DbCharacterBackground.query.filter_by(
        id=bg_id,
        donation_pending_coterie_id=coterie.id,
    ).first_or_404()

    background_name, owner_name = bg.background_name, bg.character_name
    if not _claim(DbCharacterBackground, bg.id,
                  {'donation_pending_coterie_id': coterie.id},
                  donation_pending_coterie_id=None):
        flash('This donation request is no longer pending (it was just approved, '
              'denied or withdrawn). Reload to see its current state.', 'warning')
        return redirect(url_for('coteries.manage', slug=slug))
    if not _commit_audited(
            _staff_name(), 'coterie_donation_denied', owner_name,
            f'{background_name} donation to {coterie.name} denied.',
            f'deny the donation request for {background_name} ({owner_name})'):
        return redirect(url_for('coteries.manage', slug=slug))
    flash(f'Donation request for {background_name} ({owner_name}) denied.', 'info')
    return redirect(url_for('coteries.manage', slug=slug))


@bp.route('/<slug>/undonate/<int:bg_id>', methods=['POST'])
@require_login
def undonate_background(slug: str, bg_id: int):
    coterie = _get_coterie_or_404(slug)
    discord_id = get_player_discord_id()
    member = _get_acting_member(coterie, discord_id)
    if member is None:
        abort(403)
    player_char = member.character

    bg = DbCharacterBackground.query.filter_by(
        id=bg_id,
        character_name=player_char.character_name,
        donated_coterie_id=coterie.id,
    ).first_or_404()

    bg.donated_coterie_id = None
    discarded = db_service.discard_outstanding_blanks(bg)
    coterie.updated_at = datetime.now(timezone.utc)
    db.session.commit()
    details = f'{bg.background_name} withdrawn from {coterie.name}'
    if discarded:
        details += f'; {discarded} blanked dot(s) cancelled'
    db_service.log_action(
        staff_user=f'player:{player_char.character_name}',
        action_type='coterie_background_undonated',
        target=player_char.character_name,
        details=details,
    )
    flash(f'{bg.background_name} removed from coterie pool.', 'success')
    return redirect(url_for('coteries.view', slug=slug))


@bp.route('/<slug>/orphaned/<int:bg_id>/buy', methods=['POST'])
@require_login
def buy_orphaned_background(slug: str, bg_id: int):
    """Offer to buy a background whose donor left play, at standard price.

    Raises a normal spend request rather than charging here: XP is the spend
    queue's authority, and staff approve this the way they approve any other
    advantage purchase. The transfer happens on approval.
    """
    coterie = _get_coterie_or_404(slug)
    member = _get_acting_member(coterie, get_player_discord_id())
    if member is None:
        abort(403)
    buyer = member.character

    bg = DbCharacterBackground.query.filter_by(
        id=bg_id, donated_coterie_id=coterie.id,
    ).first_or_404()

    blocked = blocking_reason(bg, buyer.character_name)
    if blocked:
        flash(blocked, 'warning')
        return redirect(url_for('coteries.view', slug=slug))

    price = purchase_price(bg)
    available_xp = db_service.get_xp_totals(buyer.character_name)['available_xp']
    if price > available_xp:
        flash(
            f'{buyer.character_name} has {available_xp} XP available; '
            f'{bg.background_name} costs {price} XP.',
            'danger',
        )
        return redirect(url_for('coteries.view', slug=slug))

    spend = DbSpendRequest(
        timestamp=datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S'),
        character_name=buyer.character_name,
        spend_category=PURCHASE_CATEGORY,
        trait_name=bg.background_name,
        current_dots=0,
        new_dots=bg.dots_total,
        xp_cost=price,
        status='Pending',
        coterie_id=coterie.id,
        purchased_background_id=bg.id,
        justification=(
            f'Buying {bg.background_name} ({bg.dots_total} dot(s)) from '
            f'{coterie.name}. Donated by {bg.orphaned_from}, who has left play.'
        ),
    )
    db.session.add(spend)
    db.session.commit()

    db_service.log_action(
        staff_user=f'player:{buyer.character_name}',
        action_type='player_spend_submitted',
        target=buyer.character_name,
        details=(
            f'Requested purchase of orphaned coterie background '
            f'{bg.background_name} ({bg.dots_total} dots) from '
            f'{coterie.name} for {price} XP.'
        ),
    )
    flash(
        f'Purchase of {bg.background_name} submitted for staff review '
        f'({price} XP).',
        'success',
    )
    return redirect(url_for('coteries.view', slug=slug))


# ---------------------------------------------------------------------------
# Member: blank a donated background
# ---------------------------------------------------------------------------

@bp.route('/<slug>/blank/<int:bg_id>', methods=['POST'])
@require_login
def blank_donated_background(slug: str, bg_id: int):
    coterie = _get_coterie_or_404(slug)
    discord_id = get_player_discord_id()
    member = _get_acting_member(coterie, discord_id)
    if member is None:
        abort(403)
    player_char = member.character

    bg = DbCharacterBackground.query.filter_by(
        id=bg_id,
        donated_coterie_id=coterie.id,
    ).first_or_404()

    dots = request.form.get('dots', 1, type=int)

    # Find current night
    from app.db import DbPlayPeriod
    open_periods = DbPlayPeriod.query.filter_by(submissions_open=True, active=True).all()
    open_periods.sort(key=lambda p: p.night_number, reverse=True)
    current_night = open_periods[0] if open_periods else None

    if not current_night:
        flash('Cannot blank without an active night.', 'danger')
        return redirect(url_for('coteries.view', slug=slug))

    try:
        result = db_service.blank_character_background(
            bg.character_name,
            bg.background_name,
            dots,
            current_night.night_number,
            updated_by=player_char.character_name,
        )
        flash(
            f'Blanked {result["dots_blanked_now"]} dot(s) of {result["background_name"]} '
            f'(owned by {bg.character_name}); they return on Night '
            f'{result["release_night_number"]}.' + _other_lots_note(result),
            'success',
        )
        # This route had no audit entry. The lot it creates is authoritative
        # blank state, so it gets one; log-only, matching player.blank_background.
        db_service.log_action(
            staff_user=f'player:{player_char.character_name}',
            action_type='coterie_background_blank',
            target=bg.character_name,
            details=(
                f'{result["background_name"]}: blanked {result["dots_blanked_now"]} dot(s) '
                f'for {coterie.name}, release night {result["release_night_number"]}'
            ),
        )
    except ValueError as exc:
        flash(str(exc), 'danger')

    return redirect(url_for('coteries.view', slug=slug))

# ---------------------------------------------------------------------------
# Player: propose a new coterie
# ---------------------------------------------------------------------------

@bp.route('/propose', methods=['GET', 'POST'])
@require_login
def propose():
    discord_id = get_player_discord_id()
    my_characters = _get_player_characters(discord_id)

    if not my_characters:
        flash('You need an active character to propose a coterie.', 'danger')
        return redirect(url_for('coteries.index'))

    # A character can only be in one coterie at a time, so only the player's
    # unattached characters can propose one.
    eligible = [
        c for c in my_characters
        if not CoterieMember.query.filter_by(roster_character_id=c.id).first()
    ]
    if not eligible:
        existing = CoterieMember.query.filter_by(
            roster_character_id=my_characters[0].id
        ).first()
        flash('Your character is already in a coterie.', 'warning')
        return redirect(url_for('coteries.view', slug=existing.coterie.slug))

    # Which character is proposing. Players commonly have more than one, so the
    # choice is explicit and re-validated server-side rather than inferred.
    player_char = eligible[0]
    if request.method == 'POST' and len(eligible) > 1:
        chosen_id = request.form.get('proposer_id', type=int)
        chosen = next((c for c in eligible if c.id == chosen_id), None)
        if chosen is None:
            flash('Choose which of your characters is proposing this coterie.', 'danger')
            return render_template('coteries/propose.html', player_char=eligible[0],
                                   eligible=eligible, invitable=[])
        player_char = chosen

    # Characters eligible to invite (active, approved, not already in a coterie)
    already_in = db.session.query(CoterieMember.roster_character_id).subquery()
    invitable = DbCharacter.query.filter(
        DbCharacter.active,
        DbCharacter.id != player_char.id,
        ~DbCharacter.id.in_(already_in),
    ).order_by(DbCharacter.character_name).all()

    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        description = request.form.get('description', '').strip()
        invite_ids = request.form.getlist('invite_ids', type=int)

        if not name:
            flash('Coterie name is required.', 'danger')
            return render_template('coteries/propose.html', player_char=player_char,
                               eligible=eligible, invitable=invitable)

        if Coterie.query.filter_by(name=name).first():
            flash(f'A coterie named "{name}" already exists.', 'danger')
            return render_template('coteries/propose.html', player_char=player_char,
                               eligible=eligible, invitable=invitable)

        slug = _slugify(name)
        base_slug = slug
        counter = 1
        while Coterie.query.filter_by(slug=slug).first():
            slug = f'{base_slug}-{counter}'
            counter += 1

        now = datetime.now(timezone.utc)
        coterie = Coterie(
            name=name,
            slug=slug,
            description=description,
            status='pending',
            creation_state='forming',
            created_at=now,
            updated_at=now,
        )
        db.session.add(coterie)
        db.session.flush()  # get coterie.id; the INSERT takes the write lock

        # Everything above was read before the lock. A second proposal, or an
        # invitation answered, at the same moment can have put this character in a
        # coterie since, and the database only forbids the same coterie twice. So
        # eligibility is checked again here, on fresh reads under the lock.
        proposer_id = player_char.id
        db.session.refresh(player_char)
        if (not player_char.active
                or player_char.player_discord != discord_id
                or CoterieMember.query.filter_by(roster_character_id=proposer_id).first()):
            db.session.rollback()
            flash('Your character is already in a coterie, is no longer active, or is no '
                  'longer yours.', 'warning')
            return redirect(url_for('coteries.index'))

        # Add proposer as leader
        db.session.add(CoterieMember(
            coterie_id=coterie.id,
            roster_character_id=player_char.id,
            free_dots_remaining=_CREATION_DOTS_PER_MEMBER,
            role='leader',
            joined_at=now,
        ))

        # Invite the chosen characters. They are not members, and contribute
        # no creation dots, until they accept.
        invited_chars = DbCharacter.query.filter(
            DbCharacter.id.in_(invite_ids),
            DbCharacter.active,
        ).all()
        invited_count = 0
        for char in invited_chars:
            # Skip anyone already in a coterie
            if CoterieMember.query.filter_by(roster_character_id=char.id).first():
                continue
            db.session.add(CoterieInvitation(
                coterie_id=coterie.id,
                roster_character_id=char.id,
                status='pending',
                invited_by=player_char.character_name,
                created_at=now,
            ))
            invited_count += 1

        if not _commit_audited(
                f'player:{player_char.character_name}', 'coterie_proposed', name,
                f'Proposed by {player_char.character_name}; '
                f'{invited_count} invitation(s) sent.', f'propose "{name}"'):
            return render_template('coteries/propose.html', player_char=player_char,
                                   eligible=eligible, invitable=invitable)
        note = (f' {invited_count} invitation(s) sent — they join the coterie, and add '
                'their creation dots, once they accept.') if invited_count else ''
        flash(f'Coterie "{name}" proposed!{note}', 'success')
        return redirect(url_for('coteries.view', slug=coterie.slug))

    return render_template('coteries/propose.html', player_char=player_char,
                               eligible=eligible, invitable=invitable)


# ---------------------------------------------------------------------------
# Invited player: accept / decline; members: revoke
# ---------------------------------------------------------------------------

def _acceptance_problem(coterie: Coterie, invite: CoterieInvitation,
                        discord_id: str) -> str | None:
    """Why this invitation cannot be accepted right now, from fresh reads."""
    if invite.status != 'pending':
        return 'This invitation has already been answered or withdrawn.'
    # Re-check here, not just at invite time: the character may have joined
    # another coterie while this invitation was outstanding.
    if CoterieMember.query.filter_by(roster_character_id=invite.roster_character_id).first():
        return f'{invite.character.character_name} is already in a coterie.'
    # And the player must not already be acting in this coterie through another
    # character. propose() can invite two of one player's characters, and each
    # invitation is answered separately, so both could join and each commit two
    # creation dots — while _get_acting_member returns exactly one of them,
    # leaving the other a member who can never act but whose dots are spent.
    existing = _get_acting_member(coterie, discord_id)
    if existing is not None:
        return (f'{existing.character.character_name} is already your character in '
                f'{coterie.name}.')
    # Same reason, for retirement or death: accepting commits creation dots to
    # the formation budget, and an inactive character must not be in it.
    if not invite.character.active:
        return (f'{invite.character.character_name} is no longer active and cannot '
                f'join a coterie.')
    # And the answer must still come from the character's player: the character
    # can change hands between the unlocked lookup and the lock.
    if invite.character.player_discord != discord_id:
        return (f'{invite.character.character_name} is no longer your character and '
                f'cannot answer this invitation.')
    return None


@bp.route('/<slug>/invite/<int:invite_id>/accept', methods=['POST'])
@require_login
def accept_invitation(slug: str, invite_id: int):
    """Invited character joins, bringing their creation dots into the pool."""
    coterie = _get_coterie_or_404(slug)
    invite = _get_pending_invite(coterie, get_player_discord_id(), invite_id)
    if invite is None:
        abort(403)

    discord_id = get_player_discord_id()
    # Scalars first: a failed lock rolls the session back, which expires everything,
    # and a coterie staff deleted meanwhile cannot be read again.
    coterie_name = coterie.name
    # Eligibility is checked twice: here for a friendly early refusal, and again
    # after the write lock, because two simultaneous answers (two of one player's
    # characters, or one character invited to two coteries) both pass an unlocked
    # check. The lock is the database's single write lock, so the second answer to
    # reach it sees the first one's membership.
    problem = _acceptance_problem(coterie, invite, discord_id)
    if problem:
        flash(problem, 'warning')
        return redirect(url_for('coteries.index'))

    # Joining adds creation dots to the pool, so it is serialised against
    # submission like the other creation edits: an answer that arrives after the
    # coterie was submitted (the leader withdrew the invitation and submitted) would
    # add unspent dots to a pool sign-off has already counted.
    if not _lock_forming(coterie):
        flash(f'{coterie_name} is no longer in the formation phase (or no longer exists).',
              'warning')
        return redirect(url_for('coteries.index'))
    problem = _acceptance_problem(coterie, invite, discord_id)
    if problem:
        db.session.rollback()
        flash(problem, 'warning')
        return redirect(url_for('coteries.index'))

    now = datetime.now(timezone.utc)
    db.session.add(CoterieMember(
        coterie_id=coterie.id,
        roster_character_id=invite.roster_character_id,
        free_dots_remaining=_CREATION_DOTS_PER_MEMBER,
        role='member',
        joined_at=now,
    ))
    invite.status = 'accepted'
    invite.responded_at = now
    coterie.updated_at = now
    db.session.commit()
    flash(
        f'{invite.character.character_name} joined {coterie.name}, adding '
        f'{_CREATION_DOTS_PER_MEMBER} creation dots to the pool.',
        'success',
    )
    return redirect(url_for('coteries.view', slug=slug))


@bp.route('/<slug>/invite/<int:invite_id>/decline', methods=['POST'])
@require_login
def decline_invitation(slug: str, invite_id: int):
    coterie = _get_coterie_or_404(slug)
    discord_id = get_player_discord_id()
    invite = _get_pending_invite(coterie, discord_id, invite_id)
    if invite is None:
        abort(403)

    # Conditional on still being pending: an invitation accepted a moment ago must
    # not be overwritten with 'declined' while its character is a member.
    if not _claim(CoterieInvitation, invite.id, {'status': 'pending'},
                  status='declined', responded_at=datetime.now(timezone.utc)):
        flash('This invitation has already been answered or withdrawn.', 'warning')
        return redirect(url_for('coteries.index'))
    db.session.expire_all()
    invitee = db.session.get(CoterieInvitation, invite_id)
    if (invitee is None or not invitee.character.active
            or invitee.character.player_discord != discord_id):
        db.session.rollback()
        flash(_NOT_ACTING, 'warning')
        return redirect(url_for('coteries.index'))
    db.session.commit()
    flash(f'Invitation to {coterie.name} declined.', 'info')
    return redirect(url_for('coteries.index'))


@bp.route('/<slug>/invite/<int:invite_id>/revoke', methods=['POST'])
@require_login
def revoke_invitation(slug: str, invite_id: int):
    """A member (or staff) withdraws an invitation that has not been answered."""
    coterie = _get_coterie_or_404(slug)
    if _get_acting_member(coterie, get_player_discord_id()) is None and not is_staff():
        abort(403)

    invite = CoterieInvitation.query.filter_by(
        id=invite_id, coterie_id=coterie.id, status='pending'
    ).first_or_404()
    invitee = invite.character.character_name
    # Conditional on still being pending (see decline_invitation): withdrawing an
    # invitation that was just accepted must not relabel it 'revoked'.
    if not _claim(CoterieInvitation, invite.id, {'status': 'pending'},
                  status='revoked', responded_at=datetime.now(timezone.utc)):
        flash('This invitation has already been answered or withdrawn.', 'warning')
        return redirect(url_for('coteries.view', slug=slug))
    # The member who withdraws must still be one under the lock: a character
    # retired or handed over since the unlocked check above cannot act.
    db.session.expire_all()
    if not is_staff() and _get_acting_member(coterie, get_player_discord_id()) is None:
        return _refuse(slug, _NOT_ACTING)
    db.session.commit()
    flash(f'Invitation to {invitee} withdrawn.', 'info')
    return redirect(url_for('coteries.view', slug=slug))


# ---------------------------------------------------------------------------
# Member: allocate creation dots (forming phase only)
# ---------------------------------------------------------------------------

def _is_forming(coterie: Coterie) -> bool:
    return coterie.creation_state == 'forming'


def _creation_flaw_dots(coterie: Coterie) -> int:
    return sum(a.dots for a in coterie.advantages if a.advantage_type == 'flaw' and a.notes == _CREATION_MARKER)


def _creation_budget(coterie: Coterie) -> dict:
    base = len(coterie.members) * _CREATION_DOTS_PER_MEMBER
    bonus = _creation_flaw_dots(coterie)
    used_dots = max(0, base - sum(m.free_dots_remaining for m in coterie.members) + bonus)
    return {
        'base': base,
        'bonus': bonus,
        'total': base + bonus,
        'used': used_dots,
        'left': max(0, base + bonus - used_dots),
    }


@bp.route('/<slug>/creation/allocate', methods=['POST'])
@require_login
def creation_allocate(slug: str):
    """Member allocates a free creation dot toward domain or a named trait."""
    coterie = _get_coterie_or_404(slug)

    if not _is_forming(coterie):
        flash('This coterie is not in the formation phase.', 'danger')
        return redirect(url_for('coteries.view', slug=slug))

    discord_id = get_player_discord_id()
    member = _get_acting_member(coterie, discord_id)
    if member is None:
        abort(403)
    member_id = member.id

    target_kind = request.form.get('target_kind', '')
    target_name = request.form.get('target_name', '').strip()
    dots = _parse_dots(request.form.get('dots'))

    if dots is None or dots < 1:
        flash('Must allocate a whole number of dots, at least 1.', 'danger')
        return redirect(url_for('coteries.view', slug=slug))

    # Lock first, then read the pool: a submission or approval that got in between
    # the check above and this write leaves no row to claim, and the budget below is
    # read under the lock, so two members cannot both spend the same dots.
    if not _lock_forming(coterie):
        flash('This coterie is not in the formation phase.', 'danger')
        return redirect(url_for('coteries.view', slug=slug))
    member = _member_under_lock(coterie, member_id)
    if member is None:
        return _refuse(slug, _NOT_A_MEMBER)
    problem = _acting_problem(member, discord_id)
    if problem:
        return _refuse(slug, problem)
    player_char = member.character

    # Check pool budget
    budget = _creation_budget(coterie)
    if dots > budget['left']:
        return _refuse(slug, f'Only {budget["left"]} creation dot(s) remaining.')

    if target_kind in ('chasse', 'lien', 'portillon'):
        current = getattr(coterie, target_kind)
        if current + dots > _CREATION_DOMAIN_MAX:
            return _refuse(slug, f'{target_kind.title()} cannot exceed {_CREATION_DOMAIN_MAX} at creation.')
        setattr(coterie, target_kind, current + dots)

    elif target_kind in ('background', 'merit'):
        if not target_name:
            return _refuse(slug, 'Trait name is required.')
        adv = CoterieAdvantage(
            coterie_id=coterie.id,
            name=target_name,
            dots=dots,
            advantage_type=target_kind,
            notes=_CREATION_MARKER,
            added_by=player_char.character_name,
            created_at=datetime.now(timezone.utc),
        )
        db.session.add(adv)

    else:
        return _refuse(slug, 'Invalid target type.')

    # Creation dots are spent from the shared pool, drawing on the allocating
    # member's own dots first.
    _drain_pool(coterie, dots, prefer=member)

    coterie.updated_at = datetime.now(timezone.utc)
    db.session.commit()

    label = target_kind.title() if target_kind in ('chasse', 'lien', 'portillon') else target_name
    flash(f'Allocated {dots} dot(s) to {label}.', 'success')
    return redirect(url_for('coteries.view', slug=slug))


_DOMAIN_RATINGS = ('chasse', 'lien', 'portillon')


def _unexplained_pool_spend(coterie: Coterie) -> int:
    """Dots drained from the creation pool that no trait on the sheet accounts for.

    Allocating to Chasse, Lien or Portillon writes no row: the dots go straight onto
    the rating and out of the pool, and the schema records how many went into which
    rating nowhere. So the amount a take-back may return is derived, not stored: what
    the pool says has been spent (`_creation_budget()['used']`), less every dot an
    advantage row could explain.

    *Every* non-flaw advantage row is counted as explained, whoever wrote it and
    whatever its `added_by` says. A staff-added advantage (`add_advantage`, no pool
    drain) cannot be told apart from a member's by that string: it holds the member's
    character name, so a character literally named `staff` is indistinguishable from the
    staff marker, and trusting it let that member's pool advantage be mistaken for free.
    Nothing but the string separates the two and the schema may not change, so the
    ambiguous row is resolved the safe way: treated as paid for. The consequence is
    deliberate and one-sided: a staff-added advantage (or a donated background) reduces
    what members can take back, never the reverse, so the answer only ever errs low.

    The result is the most that creation can have put into the domain ratings, and it
    never exceeds what was spent, so returning it dot for dot cannot refill the pool
    past what the members were given. What it cannot know is which rating those dots
    went into: staff may have moved them (`update_domain`), so a take-back is bounded
    by this total and by the chosen rating being above 0, not by that rating's own
    history.
    """
    explained = sum(a.dots for a in coterie.advantages if a.advantage_type != 'flaw')
    return max(0, _creation_budget(coterie)['used'] - explained)


@bp.route('/<slug>/creation/take-back/<rating>', methods=['POST'])
@require_login
def creation_take_back(slug: str, rating: str):
    """Member takes one creation dot back out of Chasse, Lien or Portillon (#653).

    The undo for `creation_allocate` to a domain rating, which leaves no row for
    `creation_remove` to delete. One dot per request, under the same formation lock and
    member checks as `creation_remove`, and bounded by `_unexplained_pool_spend`.
    """
    if rating not in _DOMAIN_RATINGS:
        abort(404)
    coterie = _get_coterie_or_404(slug)

    if not _is_forming(coterie):
        flash('Cannot edit allocations after sign-off.', 'danger')
        return redirect(url_for('coteries.view', slug=slug))

    discord_id = get_player_discord_id()
    member = _get_acting_member(coterie, discord_id)
    if member is None:
        abort(403)
    member_id, actor_name = member.id, member.character.character_name

    # Lock first, then read the rating and the pool: the dot goes back to the pool, so
    # it must not land after a submission validated a spent pool, or after sign-off,
    # and a second request for the same dot must see the first one's write.
    if not _lock_forming(coterie):
        flash('Cannot edit allocations after sign-off.', 'danger')
        return redirect(url_for('coteries.view', slug=slug))
    member = _member_under_lock(coterie, member_id)
    if member is None:
        return _refuse(slug, _NOT_A_MEMBER)
    problem = _acting_problem(member, discord_id)
    if problem:
        return _refuse(slug, problem)

    label = rating.title()
    current = getattr(coterie, rating)
    if current < 1:
        return _refuse(slug, f'{label} is 0: there is nothing to take back.', 'warning')
    if _unexplained_pool_spend(coterie) < 1:
        return _refuse(
            slug,
            f'No creation dot was spent on a domain rating, so none can be returned '
            f'from {label}: its dots were set by staff, not paid from the pool.',
            'warning',
        )

    setattr(coterie, rating, current - 1)
    _credit_pool(coterie, 1, prefer=member)
    coterie.updated_at = datetime.now(timezone.utc)
    # The audit row is staged on the session and committed with the rating and pool
    # change: one transaction, written once, only on success (every refusal above
    # rolled back before this point).
    if not _commit_audited(
            f'player:{actor_name}', 'coterie_creation_dot_taken_back', coterie.name,
            f'{actor_name} took a creation dot back from {label}: {label} '
            f'{current} -> {current - 1}, pool {_creation_budget(coterie)["left"]} '
            'dot(s) unspent.',
            f'take a dot back from {label}'):
        return redirect(url_for('coteries.view', slug=slug))
    flash(f'Took a dot back from {label} — 1 creation dot returned to the pool.', 'info')
    return redirect(url_for('coteries.view', slug=slug))


@bp.route('/<slug>/creation/flaw', methods=['POST'])
@require_login
def creation_flaw(slug: str):
    """Member takes a coterie flaw during formation, granting bonus creation dots."""
    coterie = _get_coterie_or_404(slug)

    if not _is_forming(coterie):
        flash('This coterie is not in the formation phase.', 'danger')
        return redirect(url_for('coteries.view', slug=slug))

    discord_id = get_player_discord_id()
    member = _get_acting_member(coterie, discord_id)
    if member is None:
        abort(403)
    member_id = member.id

    flaw_name = request.form.get('flaw_name', '').strip()
    dots = _parse_dots(request.form.get('dots'))

    if not flaw_name:
        flash('Flaw name is required.', 'danger')
        return redirect(url_for('coteries.view', slug=slug))

    # A flaw's rating is 1 to the formation maximum: a zero or negative rating
    # would otherwise pass the upper-bound check below and take dots out of the pool.
    if dots is None or not 1 <= dots <= _CREATION_FLAW_MAX:
        flash(f'A flaw is 1 to {_CREATION_FLAW_MAX} dots.', 'danger')
        return redirect(url_for('coteries.view', slug=slug))

    # Lock first: a flaw credits the pool, so it must not land after a submission
    # or approval has frozen the pool (see _lock_forming).
    if not _lock_forming(coterie):
        flash('This coterie is not in the formation phase.', 'danger')
        return redirect(url_for('coteries.view', slug=slug))
    member = _member_under_lock(coterie, member_id)
    if member is None:
        return _refuse(slug, _NOT_A_MEMBER)
    problem = _acting_problem(member, discord_id)
    if problem:
        return _refuse(slug, problem)
    player_char = member.character

    current_flaw_dots = _creation_flaw_dots(coterie)
    if current_flaw_dots + dots > _CREATION_FLAW_MAX:
        return _refuse(slug, f'Maximum {_CREATION_FLAW_MAX} flaw dots allowed at creation.')

    # Create flaw entry (tagged __creation__ so we know it's from formation)
    flaw = CoterieAdvantage(
        coterie_id=coterie.id,
        name=flaw_name,
        dots=dots,
        advantage_type='flaw',
        notes=_CREATION_MARKER,
        added_by=player_char.character_name,
        created_at=datetime.now(timezone.utc),
    )
    db.session.add(flaw)

    # Grant bonus dots to the pool, credited to the member who took the flaw
    _credit_pool(coterie, dots, prefer=member)

    coterie.updated_at = datetime.now(timezone.utc)
    db.session.commit()
    flash(f'Took flaw "{flaw_name}" ({dots} dot(s)) — gained {dots} bonus creation dot(s).', 'success')
    return redirect(url_for('coteries.view', slug=slug))


@bp.route('/<slug>/creation/remove/<int:adv_id>', methods=['POST'])
@require_login
def creation_remove(slug: str, adv_id: int):
    """Remove a creation-phase allocation (undo before sign-off).

    Any member may remove any row. A flaw's bonus dots are taken back from the pool, or
    the removal is refused while they are spent. A merit or background returns its dots
    to the member who spent them, never to whoever clicks, and only under the rule staff
    removal uses (`_refundable_creation_dots`): a departed owner's dots stay spent
    (#658). The change and its audit row are one commit.
    """
    coterie = _get_coterie_or_404(slug)

    if not _is_forming(coterie):
        flash('Cannot edit allocations after sign-off.', 'danger')
        return redirect(url_for('coteries.view', slug=slug))

    discord_id = get_player_discord_id()
    member = _get_acting_member(coterie, discord_id)
    if member is None:
        abort(403)
    member_id, actor_name = member.id, member.character.character_name

    # Lock first, then find the allocation: removing one returns dots to the pool,
    # so it must not land after a submission validated a spent pool, or after sign-off.
    if not _lock_forming(coterie):
        flash('Cannot edit allocations after sign-off.', 'danger')
        return redirect(url_for('coteries.view', slug=slug))
    member = _member_under_lock(coterie, member_id)
    if member is None:
        return _refuse(slug, _NOT_A_MEMBER)
    problem = _acting_problem(member, discord_id)
    if problem:
        return _refuse(slug, problem)

    adv = CoterieAdvantage.query.filter_by(
        id=adv_id, coterie_id=coterie.id, notes=_CREATION_MARKER
    ).first()
    if adv is None:
        db.session.rollback()
        abort(404)

    name, dots, adv_type, added_by = adv.name, adv.dots, adv.advantage_type, adv.added_by

    if adv_type == 'flaw':
        # Removing a flaw claws back the bonus dots it granted, from whoever took it
        # first. The check is on the pool total, not one member's balance: otherwise a
        # second member can remove a flaw whose bonus dots the coterie has already
        # spent and leave the sheet over-allocated.
        owner = _member_by_character_name(coterie, added_by) or member
        if not _drain_pool(coterie, dots, prefer=owner):
            return _refuse(
                slug,
                f'Cannot remove "{name}" — its bonus dot(s) have already been spent. '
                'Remove an allocation first.',
            )
        outcome = f'{dots} bonus dot(s) taken back from the pool'
        shown = f'{dots} creation dot(s) forfeited'
    else:
        outcome, shown = _return_creation_dots(coterie, adv)

    # Checked before the audit row is staged; a miss rolls back the pool change above.
    if not _delete_advantage(adv_id, coterie.id):
        return _refuse(slug, _ALREADY_REMOVED, 'warning')
    coterie.updated_at = datetime.now(timezone.utc)
    if not _commit_audited(
            f'player:{actor_name}', 'coterie_creation_advantage_removed', coterie.name,
            f'Removed a creation {adv_type} ({dots} dot(s)) added by '
            f'{added_by}: {outcome}.',
            f'remove "{name}"'):
        return redirect(url_for('coteries.view', slug=slug))
    flash(f'Removed "{name}" — {shown}.', 'info')
    return redirect(url_for('coteries.view', slug=slug))


# ---------------------------------------------------------------------------
# Member: submit coterie for staff sign-off
# ---------------------------------------------------------------------------

@bp.route('/<slug>/submit-for-review', methods=['POST'])
@require_login
def submit_for_review(slug: str):
    coterie = _get_coterie_or_404(slug)

    if not _is_forming(coterie):
        flash('This coterie is not in the formation phase.', 'warning')
        return redirect(url_for('coteries.view', slug=slug))

    discord_id = get_player_discord_id()
    member = _get_acting_member(coterie, discord_id)
    if member is None:
        abort(403)
    member_id, actor_name = member.id, member.character.character_name

    # Take the write lock and flip the state BEFORE validating, then validate on a
    # re-read under the lock. The conditional UPDATE matches only while the coterie
    # is still 'forming', so of two simultaneous submits only the first proceeds
    # (the other is refused and writes no second audit row), and every allocation,
    # flaw, removal and invitation answer is serialised against it: none can slip
    # between the validation below and the state change. A failed validation rolls
    # the flip back.
    if not _claim(Coterie, coterie.id, {'creation_state': 'forming'},
                  creation_state='submitted', updated_at=datetime.now(timezone.utc)):
        flash('This coterie is not in the formation phase.', 'warning')
        return redirect(url_for('coteries.view', slug=slug))
    db.session.expire_all()
    member = _member_under_lock(coterie, member_id)
    if member is None:
        return _refuse(slug, _NOT_A_MEMBER)
    problem = _acting_problem(member, discord_id)
    if problem:
        return _refuse(slug, problem)

    pending = _pending_invites(coterie)
    if pending:
        names = ', '.join(i.character.character_name for i in pending)
        return _refuse(
            slug,
            f'Still waiting on {names} to answer their invitation. Their creation '
            'dots join the pool on accept, so settle invitations before sign-off.',
        )

    # Allocation routes are gated on 'forming', so any dots left unspent at
    # sign-off are lost for good. Block rather than silently burn them.
    budget = _creation_budget(coterie)
    if budget['used'] == 0:
        return _refuse(slug, 'Allocate your creation dots before submitting for sign-off.')
    if budget['left'] > 0:
        return _refuse(
            slug,
            f'{budget["left"]} creation dot(s) still unspent — allocate them before '
            'submitting, as they cannot be spent after sign-off.',
        )

    if not _commit_audited(
            f'player:{actor_name}',
            'coterie_formation_submitted', coterie.name,
            f'Submitted for staff sign-off by {actor_name}.',
            'submit the coterie for sign-off'):
        return redirect(url_for('coteries.view', slug=slug))
    flash('Coterie submitted for staff sign-off. You\'ll hear back soon.', 'success')
    return redirect(url_for('coteries.view', slug=slug))


# ---------------------------------------------------------------------------
# Staff: approve or send back a submitted coterie
# ---------------------------------------------------------------------------

@bp.route('/<slug>/approve-formation', methods=['POST'])
@require_staff
def approve_formation(slug: str):
    coterie = _get_coterie_or_404(slug)

    if coterie.creation_state != 'submitted':
        flash(
            f'{coterie.name} has not been submitted for sign-off — nothing to approve.',
            'warning',
        )
        return redirect(url_for('coteries.manage', slug=slug))

    coterie_name = coterie.name
    # The state check above ran on an unlocked read. The conditional UPDATE is the
    # first write and takes the write lock, so of a simultaneous approve and
    # send-back (or two approvals) exactly one matches 'submitted'. The loser
    # writes nothing, including an audit row, so a signed-off coterie can never
    # be left 'forming' and open to player edits.
    if not _claim(Coterie, coterie.id, {'creation_state': 'submitted'},
                  creation_state='active', status='active', creation_notes=None,
                  updated_at=datetime.now(timezone.utc)):
        flash(f'{coterie_name} is no longer awaiting sign-off (another staff '
              'member has just handled it). Reload to see its current state.',
              'warning')
        return redirect(url_for('coteries.manage', slug=slug))
    # One commit for the sign-off and its audit row (log-only, no mirror).
    if not _commit_audited(_staff_name(), 'coterie_formation_approved',
                           coterie_name, 'Formation approved; coterie is active.',
                           f'approve {coterie_name}'):
        return redirect(url_for('coteries.manage', slug=slug))
    flash(f'{coterie_name} formation approved — coterie is now active.', 'success')
    return redirect(url_for('coteries.manage', slug=slug))


@bp.route('/<slug>/sendback-formation', methods=['POST'])
@require_staff
def sendback_formation(slug: str):
    coterie = _get_coterie_or_404(slug)

    # Guard against knocking an already-approved coterie back into formation,
    # which would reopen player editing of a signed-off sheet.
    if coterie.creation_state != 'submitted':
        flash(
            f'{coterie.name} has not been submitted for sign-off — nothing to send back.',
            'warning',
        )
        return redirect(url_for('coteries.manage', slug=slug))

    notes = request.form.get('notes', '').strip()
    coterie_name = coterie.name
    if not _claim(Coterie, coterie.id, {'creation_state': 'submitted'},
                  creation_state='forming', creation_notes=notes or None,
                  updated_at=datetime.now(timezone.utc)):
        flash(f'{coterie_name} is no longer awaiting sign-off (another staff '
              'member has just handled it). Reload to see its current state.',
              'warning')
        return redirect(url_for('coteries.manage', slug=slug))
    # The notes themselves are staff feedback to the players and stay on the
    # coterie; the audit row records only that they were given.
    if not _commit_audited(
            _staff_name(), 'coterie_formation_sent_back', coterie_name,
            'Sent back to formation' + (' with notes.' if notes else ' without notes.'),
            f'send {coterie_name} back'):
        return redirect(url_for('coteries.manage', slug=slug))
    flash(f'{coterie_name} sent back to formation with notes.', 'info')
    return redirect(url_for('coteries.manage', slug=slug))


# ---------------------------------------------------------------------------
# Staff: delete a draft/pending coterie
# ---------------------------------------------------------------------------

@bp.route('/<slug>/delete', methods=['POST'])
@require_staff
def delete(slug: str):
    coterie = _get_coterie_or_404(slug)

    name = coterie.name

    # Take the write lock on the row first: a coterie someone else has just deleted
    # matches nothing, so it is not deleted (or audited) twice. The details are then
    # read under the lock, so they describe what was actually removed.
    if not _claim(Coterie, coterie.id, {}, status=Coterie.__table__.c.status):
        flash(f'Coterie "{name}" no longer exists (it was just deleted).', 'warning')
        return redirect(url_for('coteries.index'))
    # Hand every donated background back, as undonate_background and remove_member
    # do: end the donation and cancel the coterie's outstanding blanks, so each goes
    # back to its owner at full rating. Clearing donated_coterie_id alone left the
    # dots blanked on a background nobody could spend from (#645). All of it is in
    # the delete's transaction (_commit_audited), so nothing is half-done.
    returned = DbCharacterBackground.query.filter_by(
        donated_coterie_id=coterie.id,
    ).order_by(DbCharacterBackground.id).all()
    returned_names = []
    donor_rows = []
    cancelled = 0
    for bg in returned:
        bg.donated_coterie_id = None
        dots = db_service.discard_outstanding_blanks(bg)
        cancelled += dots
        label = f'{bg.background_name} of {bg.character_name}'
        returned_names.append(
            f'{label} ({dots} blanked dot(s) cancelled)' if dots else label)
        # Also under the donor's own name, so it is in their changelog.
        donor_rows.append((
            'coterie_background_undonated', bg.character_name,
            f'{bg.background_name} returned: {name} was deleted by staff'
            + (f'; {dots} blanked dot(s) cancelled' if dots else '')))
    DbCharacterBackground.query.filter_by(donation_pending_coterie_id=coterie.id).update(
        {'donation_pending_coterie_id': None}
    )

    db.session.refresh(coterie)
    status, creation_state = coterie.status, coterie.creation_state
    member_count = len(coterie.members)
    db.session.delete(coterie)  # cascades members + advantages
    details = (f'Deleted (status {status}, creation state {creation_state or "none"}, '
               f'{member_count} member(s)).')
    if returned_names:
        details += f' Donations returned: {", ".join(returned_names)}.'
    if cancelled:
        details += f' {cancelled} blanked dot(s) cancelled in all.'
    if not _commit_audited(
            _staff_name(), 'coterie_deleted', name, details, f'delete "{name}"',
            also=tuple(donor_rows)):
        return redirect(url_for('coteries.manage', slug=slug))
    flash(f'Coterie "{name}" deleted.', 'success')
    return redirect(url_for('coteries.index'))
