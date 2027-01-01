"""DBService — SQLAlchemy-backed drop-in replacement for SheetsClient.

All method signatures match SheetsClient. Returns the same dataclasses
from app.models so blueprints need minimal changes.

Phase 1: Primary reads/writes go to DB. Google Sheets is a write-through
mirror for new inserts only (handled by SheetsSyncWorker in the caller).
Status updates (approve/deny) are NOT mirrored to Sheets in this phase.
"""

from __future__ import annotations

import json
import re
from datetime import date as _date_type, datetime, timedelta
from typing import Optional

import logging
import uuid

from sqlalchemy import exists, false, func, insert, literal, or_, select, union_all
from sqlalchemy.exc import IntegrityError, OperationalError

from app.db import (
    db,
    DbCharacter,
    DbPlayPeriod,
    DbXPClaim,
    DbSpendRequest,
    DbLedgerEntry,
    DbAuditLog,
    DbReminderPreference,
    DbSheetsSyncError,
    DbCharacterBackground,
    DbCharacterBackgroundBlank,
    DbBoon,
    DbWishListItem,
)
from app.cc_ingrained_powers import (
    CATEGORY as INGRAINED_CATEGORY, MAX_TOTAL_LEVELS as INGRAINED_MAX_LEVELS, canonical_discipline_name, canonical_power_name, ingrained_power_problem,
)
from app.changelog import CHANGELOG_ACTIONS
from app.coterie_donations import orphan_donated_backgrounds, reclaim_donated_backgrounds
from app.name_match import (
    assign_names, find_character, name_candidates, name_is_taken, name_key, name_matches,
    stored_spellings, _character_spellings, _read_values,
)
from app.models import Character, PlayPeriod, XPClaim, SpendRequest, LedgerEntry, AuditEntry
from app import game_calendar
from app.game_calendar import night_has_started, night_start_date


logger = logging.getLogger(__name__)


def _now_str() -> str:
    """Return current UTC timestamp in YYYYMMDD HH:MM:SS format."""
    return datetime.utcnow().strftime('%Y%m%d %H:%M:%S')


def _parse_ledger_date(date_str: str) -> _date_type:
    """Parse a ledger date string into a date for sorting.

    Handles the inconsistent formats that exist in migrated data:
      YYYYMMDD        → 20260324
      M/D or MM/DD    → 9/7, 11/30  (no year; infer most recent past occurrence)
      M-D-YY          → 2-22-26, 12-30-25
      M-D-YYYY        → 2-22-2026
    Falls back to 1970-01-01 for anything unparseable.
    """
    s = (date_str or '').strip()

    # YYYYMMDD
    if re.fullmatch(r'\d{8}', s):
        try:
            return _date_type(int(s[:4]), int(s[4:6]), int(s[6:8]))
        except ValueError:
            pass

    # M-D-YYYY or MM-DD-YYYY (4-digit year, dash separator)
    m = re.fullmatch(r'(\d{1,2})-(\d{1,2})-(\d{4})', s)
    if m:
        try:
            return _date_type(int(m.group(3)), int(m.group(1)), int(m.group(2)))
        except ValueError:
            pass

    # M-D-YY or MM-DD-YY (2-digit year, dash separator)
    m = re.fullmatch(r'(\d{1,2})-(\d{1,2})-(\d{2})', s)
    if m:
        try:
            return _date_type(2000 + int(m.group(3)), int(m.group(1)), int(m.group(2)))
        except ValueError:
            pass

    # M/D or MM/DD (no year — pick most recent past occurrence)
    m = re.fullmatch(r'(\d{1,2})/(\d{1,2})', s)
    if m:
        month, day = int(m.group(1)), int(m.group(2))
        today = _date_type.today()
        for year in (today.year, today.year - 1, today.year - 2):
            try:
                d = _date_type(year, month, day)
                if d <= today:
                    return d
            except ValueError:
                continue

    return _date_type(1970, 1, 1)


def _parse_yyyymmdd(value: str) -> Optional[datetime]:
    raw = str(value or '').strip()
    if not raw:
        return None
    try:
        return datetime.strptime(raw, '%Y%m%d')
    except ValueError:
        return None


def _short_md(value: datetime) -> str:
    return f'{value.month}/{value.day}'


def _background_key(value: str) -> str:
    normalized = re.sub(r'[^a-z0-9]+', '-', str(value or '').strip().lower())
    normalized = normalized.strip('-')
    return normalized[:120]


def _row_to_character(row: DbCharacter) -> Character:
    return Character(
        character_name=row.character_name,
        player_discord=row.player_discord or '',
        player_discord_name=row.player_discord_name or '',
        clan=row.clan or '',
        age_category=row.age_category or '',
        sect=row.sect or '',
        active=bool(row.active),
        status=row.status or 'active',
        creation_xp=row.creation_xp or 0,
        enemy=row.enemy or '',
        date_added=row.date_added or '',
        notes=row.notes or '',
        ticket_channel_id=row.ticket_channel_id or None,
        consent_level=row.consent_level or '',
        background_stories=_load_background_stories(row.background_stories),
    )


def _load_background_stories(raw) -> list:
    """The stored write-ups, or [] when absent or unreadable."""
    if not raw:
        return []
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        return []
    return [s for s in value if isinstance(s, dict)] if isinstance(value, list) else []


def _row_to_period(row: DbPlayPeriod) -> PlayPeriod:
    return PlayPeriod(
        period_label=row.period_label,
        night_number=row.night_number or 0,
        start_date=row.start_date or '',
        end_date=row.end_date or '',
        session_number=row.session_number or 0,
        submissions_open=bool(row.submissions_open),
        active=bool(row.active),
    )


def _row_to_claim(row: DbXPClaim) -> XPClaim:
    return XPClaim(
        row_index=row.id,
        timestamp=row.timestamp or '',
        character_name=row.character_name or '',
        play_period=row.play_period or '',
        posted_once=bool(row.posted_once),
        posted_once_link=row.posted_once_link or '',
        hunting_awakening=bool(row.hunting_awakening),
        hunting_awakening_link=row.hunting_awakening_link or '',
        scene_with_another=bool(row.scene_with_another),
        scene_with_another_link=row.scene_with_another_link or '',
        conflict=bool(row.conflict),
        conflict_link=row.conflict_link or '',
        combat=bool(row.combat),
        combat_link=row.combat_link or '',
        unmitigated_stain=bool(row.unmitigated_stain),
        unmitigated_stain_link=row.unmitigated_stain_link or '',
        wildcard=bool(row.wildcard),
        wildcard_link=row.wildcard_link or '',
        wildcard_reason=row.wildcard_reason or '',
        wildcard_amount=row.wildcard_amount or 0,
        xp_claimed=row.xp_claimed or 0,
        status=row.status or 'Pending',
        approved_xp=row.approved_xp or 0,
        reviewed_by=row.reviewed_by or '',
        review_date=row.review_date or '',
        st_notes=row.st_notes or '',
    )


def _row_to_spend(row: DbSpendRequest) -> SpendRequest:
    return SpendRequest(
        row_index=row.id,
        timestamp=row.timestamp or '',
        character_name=row.character_name or '',
        spend_category=row.spend_category or '',
        trait_name=row.trait_name or '',
        power_name=row.power_name or '',
        current_dots=row.current_dots or 0,
        new_dots=row.new_dots or 0,
        xp_cost=row.xp_cost or 0,
        is_in_clan=bool(row.is_in_clan),
        justification=row.justification or '',
        status=row.status or 'Pending',
        verified_cost=row.verified_cost or 0,
        reviewed_by=row.reviewed_by or '',
        review_date=row.review_date or '',
        st_notes=row.st_notes or '',
        depends_on=row.depends_on or 0,
        coterie_id=row.coterie_id or 0,
        coterie_name=row.coterie.name if row.coterie_id and row.coterie else '',
        purchased_background_id=row.purchased_background_id or 0,
    )


def _row_to_ledger(row: DbLedgerEntry) -> LedgerEntry:
    return LedgerEntry(
        row_index=row.id,
        character_name=row.character_name or '',
        date=row.date or '',
        awarded=row.awarded or 0,
        spent=row.spent or 0,
        reason=row.reason or '',
        entered_by=row.entered_by or '',
        timestamp=row.timestamp or '',
    )


class DenyRefused(ValueError):
    """A Deny refused because the spend is not Pending (#650).

    Raised after the session has been rolled back: nothing was written. The message is
    meant for staff. Only a pending spend can be denied; an approved one has to be
    reversed, because Reverse is what takes its dot off the sheet.
    """


class ApprovalRefused(ValueError):
    """An approval that must not go ahead, found under the write lock (#577).

    Raised after the session has been rolled back: nothing was written, no XP is
    charged, and the message is meant for staff. `problem` is the approval precheck's own
    record of the refusal (the bulk list words it differently), when it came from there.
    """

    def __init__(self, message, problem=None):
        super().__init__(message)
        self.problem = problem


class DBService:
    """SQLAlchemy-backed data service with the same API as SheetsClient."""

    def __init__(self, sheets_client=None):
        # Held for delegating preview_* methods which require Sheets access.
        self._sheets = sheets_client

    # ── Roster ───────────────────────────────────────────────────────────────

    def get_all_characters(self) -> list[Character]:
        rows = DbCharacter.query.all()
        return [_row_to_character(r) for r in rows]

    def get_active_characters(self) -> list[Character]:
        rows = DbCharacter.query.filter_by(active=True).all()
        return [_row_to_character(r) for r in rows]

    def get_character(self, name: str) -> Optional[Character]:
        row = find_character(name)
        return _row_to_character(row) if row else None

    def add_character(self, char: Character, commit: bool = True) -> DbCharacter:
        """Insert a roster row. With commit=False it is only flushed, so the caller
        can make it part of a larger transaction.

        Refuses a name that is already a roster character's in any capital (#602): the
        roster's unique index is byte-exact, so it would let 'ÉVA' in beside 'Éva'.
        """
        if name_is_taken(char.character_name):
            raise ValueError(f'A character named "{char.character_name}" already exists.')
        row = DbCharacter(
            character_name=char.character_name,
            player_discord=char.player_discord or '',
            player_discord_name=char.player_discord_name or '',
            clan=char.clan or '',
            age_category=char.age_category or '',
            sect=char.sect or '',
            active=char.active,
            creation_xp=char.creation_xp or 0,
            enemy=char.enemy or '',
            date_added=char.date_added or _now_str(),
            notes=char.notes or '',
            consent_level=char.consent_level or '',
        )
        db.session.add(row)
        if commit:
            db.session.commit()
        else:
            db.session.flush()
        return row

    def update_character(self, name: str, updates: dict) -> None:
        row = find_character(name)
        if not row:
            raise ValueError(f'Character not found: {name}')

        bool_fields = {'active'}
        for key, value in updates.items():
            if not hasattr(row, key):
                continue
            if key in bool_fields:
                # Accept 'TRUE'/'FALSE' strings (from sheets.py callers) or booleans
                if isinstance(value, str):
                    setattr(row, key, value.strip().upper() in ('TRUE', 'YES', '1'))
                else:
                    setattr(row, key, bool(value))
            elif key == 'creation_xp':
                try:
                    setattr(row, key, int(value))
                except (TypeError, ValueError):
                    setattr(row, key, 0)
            else:
                setattr(row, key, str(value) if value is not None else '')

        db.session.commit()

    def get_characters_by_discord_id(self, discord_id: str) -> list[Character]:
        rows = DbCharacter.query.filter_by(player_discord=str(discord_id)).all()
        return [_row_to_character(r) for r in rows]

    def get_unlinked_characters(self) -> list[Character]:
        rows = DbCharacter.query.filter(
            DbCharacter.active == True,  # noqa: E712
            (DbCharacter.player_discord == None) | (DbCharacter.player_discord == ''),  # noqa: E711
        ).all()
        return [_row_to_character(r) for r in rows]

    def link_character_to_discord(self, character_name: str, discord_id: str,
                                  discord_name: str) -> None:
        self.update_character(character_name, {
            'player_discord': discord_id,
            'player_discord_name': discord_name,
        })

    def set_character_status(self, name: str, status: str) -> None:
        """Set character status (active/deceased/retired) and sync active flag."""
        if status not in ('active', 'deceased', 'retired'):
            raise ValueError(f'Invalid status: {status}')
        self.update_character(name, {
            'status': status,
            'active': 'TRUE' if status == 'active' else 'FALSE',
        })
        if status != 'active':
            orphan_donated_backgrounds(name)
        else:
            # A status corrected back to active takes the character's donations
            # back off offer; leaving orphaned_from set would keep them buyable.
            reclaim_donated_backgrounds(name)
        db.session.commit()

    def deactivate_character(self, name: str) -> None:
        self.update_character(name, {'active': 'FALSE', 'status': 'retired'})
        orphan_donated_backgrounds(name)
        db.session.commit()

    def delete_character(self, name: str) -> None:
        row = find_character(name)
        if not row:
            raise ValueError(f'Character not found: {name}')
        self.stage_character_delete(row)
        db.session.commit()

    def stage_character_delete(self, row) -> None:
        """Delete a character's row, and any coterie invitations to them, without committing.

        Ask ``delete_refusal`` first: the database refuses to delete a coterie's member.
        """
        for invitation in list(row.coterie_invitations):    # answered or not, they mean nothing now
            db.session.delete(invitation)
        db.session.delete(row)

    def delete_refusal(self, row) -> str | None:
        """Why this character can't be deleted yet: they are in a coterie. None when they can.

        Kept short: the bot shows staff only the start of a refusal.
        """
        coteries = ' and '.join(sorted(m.coterie.name for m in row.coterie_memberships))
        return coteries and (
            f'{row.character_name} is still in {coteries}, so they were NOT deleted. Remove them on the '
            'coterie\'s Manage page first; backgrounds they donated leave with them.') or None

    def rename_character(self, old_name: str, new_name: str) -> None:
        """Rename a character and update all related records atomically."""
        char_row = find_character(old_name)
        if not char_row:
            raise ValueError(f'Character not found: {old_name}')
        # Another character under the new name, in any capital: the character being
        # renamed is not a clash with itself, so a change of capitals alone is allowed.
        # characters=False: two existing characters already sharing the new name's key
        # must still count as a clash, not hide each other.
        if DbCharacter.query.filter(
            name_matches(DbCharacter.character_name, new_name, characters=False),
            DbCharacter.id != char_row.id,
        ).first():
            raise ValueError(f'A character named "{new_name}" already exists.')

        # Whether another roster character shares this one's key decides which related
        # rows are this character's. It is read before the roster row changes (after, the
        # old name is gone), and it concerns the roster only; the related rows are NOT
        # resolved here.
        old_exact = char_row.character_name
        shares_key = any(
            n != old_exact and name_key(n) == name_key(old_exact)
            for n in _read_values(DbCharacter.character_name, old_exact, False)[0])

        # The roster UPDATE goes first and is flushed: as on main, that first write is what
        # takes the write lock (BEGIN IMMEDIATE on Turso, the SQLite write lock), and the
        # related rows are resolved only after it. Resolved earlier, a ledger entry or
        # spend written under another spelling between the read and the lock would be left
        # behind under the old name.
        char_row.character_name = new_name
        db.session.flush()

        def _rows_of(column):
            spellings = stored_spellings(column, old_name, characters=False)
            if shares_key:
                spellings = [v for v in spellings if v == old_exact]
            return column.in_(spellings) if spellings else false()

        for model in (DbXPClaim, DbSpendRequest, DbLedgerEntry, DbWishListItem,
                      DbCharacterBackground):
            model.query.filter(_rows_of(model.character_name)).update(
                {'character_name': new_name}, synchronize_session=False)
        # Donated backgrounds record the departed donor by name too, so a
        # rename has to follow them there or the coterie's copy credits a
        # character who no longer exists under that name.
        DbCharacterBackground.query.filter(_rows_of(DbCharacterBackground.orphaned_from)).update(
            {'orphaned_from': new_name}, synchronize_session=False)
        _character_action_types = {
            'add_character', 'edit_character', 'activate_character',
            'deactivate_character', 'delete_character', 'rename_character',
            'approve_claim', 'deny_claim', 'reopen_claim',
            'approve_spend', 'deny_spend',
            'xp_adjustment', 'spend_adjustment',
            'ledger_entry', 'delete_ledger_entry',
            'bot_claim_submitted', 'bot_spend_submitted',
            'player_claim_submitted', 'player_claim_amended',
            'player_spend_submitted', 'player_link_character',
            'coterie_background_blank', 'coterie_background_undonated',
            'coterie_member_removed', 'cc_draft_approve', 'sheet_import_approve',
            # Donation decisions target the donating character. The other coterie
            # entries (coterie_activated, coterie_created, coterie_proposed,
            # coterie_formation_*, coterie_deleted) target a coterie name, which a
            # character rename must not touch, so they are deliberately absent.
            'coterie_donation_approved', 'coterie_donation_denied',
            # Bot entries that target a character (not bot_staff_sync or the wiki
            # page entries, which target a roster or a slug).
            'bot_character_status', 'bot_boon_create', 'bot_boon_repay',
            'bot_scene_request_create', 'bot_scene_request_claimed',
            'bot_scene_request_rejected', 'bot_rumor_create',
            'bot_rumor_approved', 'bot_rumor_rejected',
            'bot_contact_thread_create', 'bot_contact_reply',
        } | set(CHANGELOG_ACTIONS)  # the character's changelog follows the name
        DbAuditLog.query.filter(
            _rows_of(DbAuditLog.target_character),
            DbAuditLog.action_type.in_(_character_action_types),
        ).update({'target_character': new_name}, synchronize_session=False)
        db.session.commit()

    # ── Play Periods ─────────────────────────────────────────────────────────

    def get_all_periods(self) -> list[PlayPeriod]:
        rows = DbPlayPeriod.query.all()
        return [_row_to_period(r) for r in rows]

    def get_active_periods(self) -> list[PlayPeriod]:
        rows = DbPlayPeriod.query.filter_by(active=True).all()
        return [_row_to_period(r) for r in rows]

    def create_period(self, period: PlayPeriod) -> None:
        row = DbPlayPeriod(
            period_label=period.period_label,
            night_number=period.night_number,
            start_date=period.start_date or '',
            end_date=period.end_date or '',
            session_number=period.session_number,
            submissions_open=period.submissions_open,
            active=period.active,
        )
        db.session.add(row)
        db.session.commit()

    def update_period(self, label: str, updates: dict) -> None:
        row = DbPlayPeriod.query.filter_by(period_label=label).first()
        if not row:
            raise ValueError(f'Period not found: {label}')

        bool_fields = {'submissions_open', 'active'}
        for key, value in updates.items():
            if not hasattr(row, key):
                continue
            if key in bool_fields:
                if isinstance(value, str):
                    setattr(row, key, value.strip().upper() in ('TRUE', 'YES', '1'))
                else:
                    setattr(row, key, bool(value))
            elif key in ('night_number', 'session_number'):
                try:
                    setattr(row, key, int(value))
                except (TypeError, ValueError):
                    setattr(row, key, 0)
            else:
                setattr(row, key, str(value) if value is not None else '')

        db.session.commit()

    def get_next_night_number(self) -> int:
        periods = self.get_all_periods()
        if not periods:
            return 1
        return max(p.night_number for p in periods) + 1

    def auto_create_next_period_if_due(
        self,
        *,
        open_lead_days: int = 1,
        default_length_days: int = 14,
        default_gap_days: int = 0,
        now: Optional[datetime] = None,
    ) -> dict:
        """Create the next play period when the latest period is near end-date.

        Returns a dict:
            {
              'created': bool,
              'reason': str,
              'period': PlayPeriod | None,
            }
        """
        periods = self.get_all_periods()
        if game_calendar.server_calendar().rules.cutover is not None:
            return self._auto_create_from_calendar(periods, open_lead_days=open_lead_days, now=now)
        if not periods:
            return {'created': False, 'reason': 'no_periods', 'period': None}

        periods.sort(key=lambda p: p.night_number)
        latest = periods[-1]
        next_night = latest.night_number + 1
        if any(p.night_number == next_night for p in periods):
            return {'created': False, 'reason': 'next_already_exists', 'period': None}

        latest_start = _parse_yyyymmdd(latest.start_date)
        latest_end = _parse_yyyymmdd(latest.end_date)
        if not latest_start or not latest_end:
            return {'created': False, 'reason': 'invalid_latest_dates', 'period': None}

        now_dt = now or datetime.now()
        trigger_dt = latest_end - timedelta(days=max(0, int(open_lead_days)))
        if now_dt < trigger_dt:
            return {'created': False, 'reason': 'not_due_yet', 'period': None}

        length_days = max(1, int(default_length_days))
        gap_days = max(0, int(default_gap_days))
        if len(periods) >= 2:
            prev = periods[-2]
            prev_end = _parse_yyyymmdd(prev.end_date)
            inferred_len = (latest_end - latest_start).days
            if inferred_len > 0:
                length_days = inferred_len
            if prev_end:
                inferred_gap = (latest_start - prev_end).days
                if inferred_gap >= 0:
                    gap_days = inferred_gap

        next_start = latest_end + timedelta(days=gap_days)
        next_end = next_start + timedelta(days=length_days)
        next_period = PlayPeriod(
            period_label=f'Night {next_night} - {_short_md(next_start)} - {_short_md(next_end)}',
            night_number=next_night,
            start_date=next_start.strftime('%Y%m%d'),
            end_date=next_end.strftime('%Y%m%d'),
            session_number=next_night,
            submissions_open=True,
            active=True,
        )
        self.create_period(next_period)
        return {'created': True, 'reason': 'created', 'period': next_period}

    def _auto_create_from_calendar(self, periods, *, open_lead_days: int, now: Optional[datetime]) -> dict:
        """With Server Time on, the calendar decides each period's night and dates.

        A period runs from its night's start date to the date the next entry
        begins (the next night, or the downtime after a story's last night),
        so story boundaries come out right: Night 6 Mar 15-29, Night 7 Apr 5-19.
        Periods that start before the cutover belong to the hand-written (old)
        calendar and are ignored, so the first one after it is
        `cutover.first_night` whatever the old periods were numbered.
        """
        cal = game_calendar.server_calendar()
        cut = cal.rules.cutover
        current = [p for p in periods
                   if (d := _parse_yyyymmdd(p.start_date)) and d.date() >= cut.start]
        next_night = max((p.night_number for p in current), default=cut.first_night - 1) + 1
        if any(p.night_number == next_night for p in current):
            return {'created': False, 'reason': 'next_already_exists', 'period': None}
        entry = cal.night(next_night)
        if entry is None:
            return {'created': False, 'reason': 'night_not_in_calendar', 'period': None}

        start, end = entry.start.date(), entry.until.date()
        # The calendar's dates are Central; so is "today", whatever the
        # server's clock zone (Cloud Run runs in UTC). Naive times are read as
        # Central, as everywhere in game_calendar.
        today = game_calendar._as_instant(now).astimezone(cal.rules.tz).date()
        if today < start - timedelta(days=max(0, int(open_lead_days))):
            return {'created': False, 'reason': 'not_due_yet', 'period': None}

        label = f'Night {next_night} - {_short_md(start)} - {_short_md(end)}'
        if any(p.period_label == label for p in periods):
            # An old game's period with the same night and month/day (labels
            # carry no year). Labels are unique, so this needs the archive
            # (scripts/archive_previous_nights.py) before it can go ahead.
            return {'created': False, 'reason': 'label_taken_run_archive', 'period': None}

        next_period = PlayPeriod(
            period_label=label,
            night_number=next_night,
            start_date=start.strftime('%Y%m%d'),
            end_date=end.strftime('%Y%m%d'),
            session_number=next_night,
            submissions_open=True,
            active=True,
        )
        self.create_period(next_period)
        return {'created': True, 'reason': 'created', 'period': next_period}

    def auto_close_period_if_due(self, *, now: Optional[datetime] = None) -> dict:
        """Close submissions for an open period whose end_date has passed.

        With a Server Time cutover: the oldest expired new-game period. Without
        one: the latest open period, as before.

        Returns:
            {
              'closed': bool,
              'reason': str,
              'period': PlayPeriod | None,
              'reminder_targets': list[dict]   # [{discordId, characterName}] of unclaimed players
            }
        """
        periods = self.get_all_periods()
        open_periods = [
            p for p in periods
            if p.submissions_open and p.active and p.end_date
        ]
        if not open_periods:
            return {'closed': False, 'reason': 'no_open_period', 'period': None, 'reminder_targets': []}

        cut = game_calendar.server_calendar().rules.cutover
        if cut is None:
            # No Server Time cutover: the original rule, the latest open period only.
            open_periods.sort(key=lambda p: p.night_number)
            candidates = open_periods[-1:]
            now_dt = now or datetime.now()
            today = now_dt.date()
        else:
            # Server Time: only the new game's periods (those starting on or
            # after the cutover), so the old game's stale open periods are never
            # closed here and nobody is reminded about them. The oldest expired
            # one goes first, one per call: the next period opens a day before
            # this one ends, so the latest open period is never the one that
            # has ended. Dates are Central, like the calendar's.
            candidates = [p for p in open_periods
                          if (d := _parse_yyyymmdd(p.start_date)) and d.date() >= cut.start]
            if not candidates:
                return {'closed': False, 'reason': 'no_open_period', 'period': None, 'reminder_targets': []}
            today = game_calendar._as_instant(now).astimezone(game_calendar.server_calendar().rules.tz).date()
        # Close once end_date day has passed (i.e. today is strictly after end_date day).
        if all(_parse_yyyymmdd(p.end_date) is None for p in candidates):
            return {'closed': False, 'reason': 'invalid_end_date', 'period': None, 'reminder_targets': []}
        expired = [
            p for p in candidates
            if (end_dt := _parse_yyyymmdd(p.end_date)) and today > end_dt.date()
        ]
        if not expired:
            return {'closed': False, 'reason': 'not_due_yet', 'period': None, 'reminder_targets': []}
        expired.sort(key=lambda p: p.night_number)
        target = expired[0]

        # Collect reminder targets before closing
        active_chars = self.get_active_characters()
        all_claims = self.get_all_claims()
        submitted = {
            str(c.character_name).strip().lower()
            for c in all_claims
            if str(c.play_period).strip() == target.period_label
            and str(c.status).strip().lower() != 'denied'
        }
        reminder_targets = [
            {'discordId': str(c.player_discord or '').strip(), 'characterName': c.character_name}
            for c in active_chars
            if c.player_discord
            and c.character_name.strip().lower() not in submitted
        ]

        self.update_period(target.period_label, {'submissions_open': 'FALSE'})
        return {
            'closed': True,
            'reason': 'closed',
            'period': target,
            'reminder_targets': reminder_targets,
        }

    # ── XP Claims ────────────────────────────────────────────────────────────

    def get_all_claims(self) -> list[XPClaim]:
        rows = DbXPClaim.query.order_by(DbXPClaim.id.asc()).all()
        return [_row_to_claim(r) for r in rows]

    def get_reviewed_claims_since(self, since_date_str: str) -> list[XPClaim]:
        """Return approved/denied claims with review_date >= since_date_str ('YYYYMMDD HH:MM:SS')."""
        rows = DbXPClaim.query.filter(
            func.lower(DbXPClaim.status).in_(['approved', 'denied']),
            DbXPClaim.review_date >= since_date_str,
        ).order_by(DbXPClaim.id.asc()).all()
        return [_row_to_claim(r) for r in rows]

    def get_pending_claims(self) -> list[XPClaim]:
        rows = DbXPClaim.query.filter(
            func.lower(DbXPClaim.status) == 'pending'
        ).order_by(DbXPClaim.id.asc()).all()
        return [_row_to_claim(r) for r in rows]

    def get_pending_claims_since(self, since_date_str: str) -> list[XPClaim]:
        """Return pending claims submitted at or after since_date_str ('YYYYMMDD HH:MM:SS')."""
        q = DbXPClaim.query.filter(func.lower(DbXPClaim.status) == 'pending')
        if since_date_str:
            q = q.filter(DbXPClaim.timestamp >= since_date_str)
        return [_row_to_claim(r) for r in q.order_by(DbXPClaim.id.asc()).all()]

    def get_claims_for_character(self, name: str) -> list[XPClaim]:
        rows = DbXPClaim.query.filter(
            name_matches(DbXPClaim.character_name, name)
        ).order_by(DbXPClaim.id.asc()).all()
        return [_row_to_claim(r) for r in rows]

    def get_claim_by_row(self, row_index: int) -> Optional[XPClaim]:
        row = db.session.get(DbXPClaim, row_index)
        return _row_to_claim(row) if row else None

    def approve_claim(self, row_index: int, approved_xp: int,
                      reviewer: str, notes: str = '') -> None:
        row = db.session.get(DbXPClaim, row_index)
        if not row:
            raise ValueError(f'Claim not found: {row_index}')
        row.status = 'Approved'
        row.approved_xp = approved_xp
        row.reviewed_by = reviewer
        row.review_date = _now_str()
        row.st_notes = notes
        db.session.commit()

    def deny_claim(self, row_index: int, reviewer: str,
                   notes: str = '') -> None:
        row = db.session.get(DbXPClaim, row_index)
        if not row:
            raise ValueError(f'Claim not found: {row_index}')
        row.status = 'Denied'
        row.approved_xp = 0
        row.reviewed_by = reviewer
        row.review_date = _now_str()
        row.st_notes = notes
        db.session.commit()

    def reopen_claim_for_amendment(self, row_index: int, reviewer: str,
                                   notes: str = '') -> None:
        """Set a denied claim to 'Amend' so the player can edit and resubmit."""
        row = db.session.get(DbXPClaim, row_index)
        if not row:
            raise ValueError(f'Claim not found: {row_index}')
        row.status = 'Amend'
        row.reviewed_by = reviewer
        row.review_date = _now_str()
        row.st_notes = notes
        db.session.commit()

    def amend_claim(self, row_index: int, categories: dict) -> None:
        """Update claim evidence fields in-place and return it to Pending."""
        row = db.session.get(DbXPClaim, row_index)
        if not row:
            raise ValueError(f'Claim not found: {row_index}')
        cat_keys = [
            'posted_once', 'hunting_awakening', 'scene_with_another',
            'conflict', 'combat', 'unmitigated_stain', 'wildcard',
        ]
        try:
            wildcard_amount = int(categories.get('wildcard_amount', 1))
        except (TypeError, ValueError):
            wildcard_amount = 1
        xp_claimed = sum(1 for k in cat_keys if k in categories and k != 'wildcard')
        if 'wildcard' in categories:
            xp_claimed += wildcard_amount
        row.posted_once = 'posted_once' in categories
        row.posted_once_link = categories.get('posted_once', '')
        row.hunting_awakening = 'hunting_awakening' in categories
        row.hunting_awakening_link = categories.get('hunting_awakening', '')
        row.scene_with_another = 'scene_with_another' in categories
        row.scene_with_another_link = categories.get('scene_with_another', '')
        row.conflict = 'conflict' in categories
        row.conflict_link = categories.get('conflict', '')
        row.combat = 'combat' in categories
        row.combat_link = categories.get('combat', '')
        row.unmitigated_stain = 'unmitigated_stain' in categories
        row.unmitigated_stain_link = categories.get('unmitigated_stain', '')
        row.wildcard = 'wildcard' in categories
        row.wildcard_link = categories.get('wildcard', '')
        row.wildcard_reason = categories.get('wildcard_reason', '')
        row.wildcard_amount = wildcard_amount if 'wildcard' in categories else 0
        row.xp_claimed = xp_claimed
        row.status = 'Pending'
        row.timestamp = _now_str()
        row.approved_xp = 0
        row.reviewed_by = ''
        row.review_date = ''
        row.st_notes = ''
        db.session.commit()

    def submit_xp_claim(self, character_name: str, play_period: str,
                        categories: dict) -> None:
        """Submit a new XP claim.

        Raises ValueError if a non-denied claim already exists for this
        character + period.
        """
        # Duplicate check (case-insensitive)
        existing = DbXPClaim.query.filter(
            name_matches(DbXPClaim.character_name, character_name),
            func.lower(DbXPClaim.play_period) == play_period.lower(),
        ).all()
        for c in existing:
            if (c.status or '').lower() not in ('denied',):
                raise ValueError(
                    f'An XP claim for {character_name} in "{play_period}" '
                    f'already exists (status: {c.status}).'
                )

        cat_keys = [
            'posted_once', 'hunting_awakening', 'scene_with_another',
            'conflict', 'combat', 'unmitigated_stain', 'wildcard',
        ]
        try:
            wildcard_amount = int(categories.get('wildcard_amount', 1))
        except (TypeError, ValueError):
            wildcard_amount = 1
        xp_claimed = sum(1 for k in cat_keys if k in categories and k != 'wildcard')
        if 'wildcard' in categories:
            xp_claimed += wildcard_amount

        row = DbXPClaim(
            timestamp=_now_str(),
            character_name=character_name,
            play_period=play_period,
            posted_once='posted_once' in categories,
            posted_once_link=categories.get('posted_once', ''),
            hunting_awakening='hunting_awakening' in categories,
            hunting_awakening_link=categories.get('hunting_awakening', ''),
            scene_with_another='scene_with_another' in categories,
            scene_with_another_link=categories.get('scene_with_another', ''),
            conflict='conflict' in categories,
            conflict_link=categories.get('conflict', ''),
            combat='combat' in categories,
            combat_link=categories.get('combat', ''),
            unmitigated_stain='unmitigated_stain' in categories,
            unmitigated_stain_link=categories.get('unmitigated_stain', ''),
            wildcard='wildcard' in categories,
            wildcard_link=categories.get('wildcard', ''),
            wildcard_reason=categories.get('wildcard_reason', ''),
            wildcard_amount=wildcard_amount if 'wildcard' in categories else 0,
            xp_claimed=xp_claimed,
            status='Pending',
            approved_xp=0,
            reviewed_by='',
            review_date='',
            st_notes='',
        )
        db.session.add(row)
        db.session.commit()

    # ── Spend Requests ───────────────────────────────────────────────────────

    def get_all_spends(self) -> list[SpendRequest]:
        rows = DbSpendRequest.query.order_by(DbSpendRequest.id.asc()).all()
        return [_row_to_spend(r) for r in rows]

    def get_reviewed_spends_since(self, since_date_str: str) -> list[SpendRequest]:
        """Return approved/denied spends with review_date >= since_date_str ('YYYYMMDD HH:MM:SS')."""
        rows = DbSpendRequest.query.filter(
            func.lower(DbSpendRequest.status).in_(['approved', 'denied']),
            DbSpendRequest.review_date >= since_date_str,
        ).order_by(DbSpendRequest.id.asc()).all()
        return [_row_to_spend(r) for r in rows]

    def get_pending_spends(self) -> list[SpendRequest]:
        rows = DbSpendRequest.query.filter(
            func.lower(DbSpendRequest.status) == 'pending'
        ).order_by(DbSpendRequest.id.asc()).all()
        return [_row_to_spend(r) for r in rows]

    def get_pending_spends_since(self, since_date_str: str) -> list[SpendRequest]:
        """Return pending spends submitted at or after since_date_str ('YYYYMMDD HH:MM:SS')."""
        q = DbSpendRequest.query.filter(func.lower(DbSpendRequest.status) == 'pending')
        if since_date_str:
            q = q.filter(DbSpendRequest.timestamp >= since_date_str)
        return [_row_to_spend(r) for r in q.order_by(DbSpendRequest.id.asc()).all()]

    def get_spends_for_character(self, name: str) -> list[SpendRequest]:
        rows = DbSpendRequest.query.filter(
            name_matches(DbSpendRequest.character_name, name)
        ).order_by(DbSpendRequest.id.asc()).all()
        return [_row_to_spend(r) for r in rows]

    def get_spend_by_row(self, row_index: int) -> Optional[SpendRequest]:
        row = db.session.get(DbSpendRequest, row_index)
        return _row_to_spend(row) if row else None

    def approve_spend(self, row_index: int, verified_cost: int,
                      reviewer: str, notes: str = '', trait_name: str | None = None,
                      commit: bool = True) -> None:
        """Approve a spend request.

        commit=False stages the approval on the session without committing, for
        the approval routes (#577): they add the sheet patch and the audit row
        and commit once, so a failure partway leaves the request Pending. The
        caller must then commit or roll back.

        trait_name, when provided, corrects the stored trait name before the
        sheet patch is applied — lets staff resolve a "close match" warning
        (e.g. submitted as "Retainer" when the sheet already has "Retainer
        (Mortal Steve)") by fixing the name at approval time instead of
        needing to hand-edit the character's JSON afterward.
        """
        row = db.session.get(DbSpendRequest, row_index)
        if not row:
            raise ValueError(f'Spend request not found: {row_index}')
        if row.spend_category == INGRAINED_CATEGORY:
            self._approve_ingrained_spend(row, verified_cost, reviewer, notes, trait_name, commit)
            return
        # The FIRST write is a status-checked UPDATE (#577): on Turso it opens the
        # transaction (BEGIN IMMEDIATE, the write lock), on SQLite it takes the write
        # lock, so what is read next is read under that lock. A request someone else
        # has already approved or denied matches no row and nothing else happens.
        table = DbSpendRequest.__table__
        values = {
            'status': 'Approved', 'verified_cost': verified_cost, 'reviewed_by': reviewer,
            'review_date': _now_str(), 'st_notes': notes,
        }
        if trait_name is not None:
            values['trait_name'] = trait_name.strip()[:100]
        result = db.session.execute(
            table.update().where(table.c.id == row.id, func.lower(table.c.status) == 'pending')
            .values(**values)
        )
        if result.rowcount != 1:
            db.session.rollback()
            raise ApprovalRefused(
                'Cannot approve: this request is no longer pending (another staff member has '
                'just approved or denied it). Reload to see its current state.'
            )
        self._refuse_if_unaffordable(row, verified_cost, commit)

    def _refuse_if_unaffordable(self, row: DbSpendRequest, verified_cost: int, commit: bool) -> None:
        """Re-read the character's XP under the write lock, with this approval counted.

        The route checked affordability before writing, on a read nothing locked, so
        another approval can have spent the XP since. The approved row is already in
        the transaction, so available XP below zero means this cost no longer fits:
        roll back, charge nothing. Else commit, unless the caller commits (commit=False).
        """
        # Everything this session loaded before the write lock is stale: a rename,
        # for one, can have committed since, and the character's XP is keyed by name.
        # Expire it all and read the row again, so what follows sees only fresh values.
        db.session.expire_all()
        name = db.session.get(DbSpendRequest, row.id).character_name
        available = self.get_xp_totals(name)['available_xp']
        if available < 0:
            db.session.rollback()
            raise ApprovalRefused(
                f'Cannot approve — {name} no longer has enough XP '
                f'(this costs {verified_cost} XP and another approval has used it). '
                f'Nothing was charged.'
            )
        if commit:
            db.session.commit()
        db.session.refresh(row)

    def _approve_ingrained_spend(self, row: DbSpendRequest, verified_cost: int, reviewer: str,
                                 notes: str, trait_name: str | None, commit: bool = True) -> None:
        """Approve an Ingrained Discipline power, only if the levels stay within the limit
        and the character does not already have this power approved.

        The route's check (ingrained_power_problem) reads the other approved levels, and
        another approval can land between that read and this write, so the check is
        repeated here as part of the write itself: one UPDATE that sets the status only
        where the request is still Pending, the character's other approved Ingrained
        levels, counted by the same statement, plus this one total three or less, and
        the same statement finds no other approved request for the same Discipline and
        power name (1 + 1 is within the level limit, so two racing requests for one
        power would otherwise both pass). A single statement is atomic on SQLite and on
        Turso (the first write takes the write lock, and writers are serialised until
        the request commits), so two approvals cannot both pass, and none of this needs
        a transaction that spans requests. XP is spent only by an approved row, so a
        refused approval charges nothing. Raises ApprovalRefused (a ValueError) when it
        does not apply, for any of those reasons.
        """
        table = DbSpendRequest.__table__
        other = table.alias('other_ingrained')
        # The write lock is taken FIRST, by a no-op write to this very row (on Turso the
        # transaction begins at the first write; on SQLite it is the write lock), and only
        # then is the character's current name read: anything this session loaded before the
        # lock is stale, and a rename can have landed since (Eva became Evelyn, and a new
        # character took the name Eva). Resolving the other spellings from the stale name
        # would count the wrong character's powers (#602). Under the lock nothing can change.
        locked = db.session.execute(
            table.update().where(table.c.id == row.id).values(status=table.c.status))
        if locked.rowcount != 1:
            db.session.rollback()
            raise ApprovalRefused(
                'Cannot approve: this request no longer exists or is no longer pending.')
        db.session.expire_all()
        current_name = db.session.get(DbSpendRequest, row.id).character_name
        # Same character, however its non-ASCII capitals are typed (#602). The database's
        # lower() cannot tell 'Éva' from 'éva', so the other spellings of the CURRENT name,
        # found in Python, are added to the comparison the database makes itself: an OR,
        # so the correlated by-name test still stands as on main, and this only counts more
        # of the same character's rows (the roster-ambiguity rule keeps it off another's).
        same_character = or_(
            func.lower(other.c.character_name) == func.lower(table.c.character_name),
            other.c.character_name.in_(stored_spellings(DbSpendRequest.character_name,
                                                        current_name)),
        )
        approved_elsewhere = (
            select(func.coalesce(func.sum(other.c.new_dots), 0))
            .where(
                # The target row's own current name, read by the database, not the one this
                # process loaded: a rename can land between the load and this write, and a
                # bound Python value would then count a name no spend row carries.
                same_character,
                other.c.spend_category == INGRAINED_CATEGORY,
                func.lower(other.c.status) == 'approved',
                other.c.id != table.c.id,
            )
            .correlate(table)
            .scalar_subquery()
        )
        # The same power, bought twice: two requests for it can both pass the route's
        # duplicate check, and 1 + 1 is within the level limit, so the statement must also
        # find no other approved request for this character, Discipline and power name.
        trait_now = (func.lower(func.trim(table.c.trait_name)) if trait_name is None
                     else trait_name.strip()[:100].lower())
        same_power_elsewhere = (
            select(func.count())
            .select_from(other)
            .where(
                same_character,
                other.c.spend_category == INGRAINED_CATEGORY,
                func.lower(other.c.status) == 'approved',
                other.c.id != table.c.id,
                func.lower(func.trim(other.c.trait_name)) == trait_now,
                func.lower(func.trim(other.c.power_name)) == func.lower(func.trim(table.c.power_name)),
            )
            .correlate(table)
            .scalar_subquery()
        )
        values = {
            'status': 'Approved', 'verified_cost': verified_cost, 'reviewed_by': reviewer,
            'review_date': _now_str(), 'st_notes': notes,
        }
        if trait_name is not None:
            values['trait_name'] = trait_name.strip()[:100]
        stmt = (
            table.update()
            .where(
                table.c.id == row.id,
                func.lower(table.c.status) == 'pending',
                approved_elsewhere + table.c.new_dots <= INGRAINED_MAX_LEVELS,
                same_power_elsewhere == 0,
            )
            .values(**values)
        )
        result = db.session.execute(stmt)
        if result.rowcount != 1:
            db.session.rollback()
            raise ApprovalRefused(
                f'Cannot approve: the request is no longer pending, approving it would take '
                f'the character past {INGRAINED_MAX_LEVELS} levels of Ingrained Discipline powers, '
                f'or the character already has this power approved.'
            )
        self._refuse_if_unaffordable(row, verified_cost, commit)

    def deny_spend(self, row_index: int, reviewer: str,
                   notes: str = '') -> None:
        """Deny a Pending spend request; raises DenyRefused (a ValueError) for any other status.

        The status is checked in the same statement that sets it (one UPDATE ... WHERE
        status = 'pending'), so an approval that lands after the caller read the spend
        cannot be denied: that would give the XP back (it is derived from approved rows)
        and leave the dot on the sheet (#650). A refused Deny writes nothing.
        """
        table = DbSpendRequest.__table__
        result = db.session.execute(
            table.update().where(table.c.id == row_index, func.lower(table.c.status) == 'pending')
            .values(status='Denied', verified_cost=0, reviewed_by=reviewer,
                    review_date=_now_str(), st_notes=notes)
        )
        if result.rowcount != 1:
            db.session.rollback()
            # Read again for the wording only; nothing here can change the outcome.
            row = db.session.get(DbSpendRequest, row_index)
            if row is None:
                raise ValueError(f'Spend request not found: {row_index}')
            db.session.refresh(row)
            status = (row.status or '').strip().lower()
            if status == 'denied':
                raise DenyRefused('This spend request has already been denied.')
            if status == 'approved':
                raise DenyRefused(
                    'This spend request has already been approved, so it cannot be denied. '
                    'To take it back, use Reverse on the Spend History page: that restores '
                    'the XP and takes the dot off the sheet.'
                )
            raise DenyRefused(
                f'Only a pending spend request can be denied (this one is '
                f'{row.status or "of no known status"}).'
            )
        db.session.commit()

    def reverse_spend(self, row_index: int, staff: str, audit_details_for,
                      notes: str = '', decision=None) -> dict:
        """Stage the reversal of an approved spend: back to Pending, sheet undone, audited.

        Everything is staged on the session and NOTHING is committed (#589): the
        caller commits once, or rolls back, so the refund (XP is derived from approved
        rows), the sheet undo and the audit row land together or not at all.

        The first write takes the write lock and every check reads under it, as in
        _approve_ingrained_spend. Raises ValueError, with a message for staff, if the
        spend isn't found, isn't Approved any more, or is on the sheet in a form this
        cannot undo (#600); the caller rolls back.

        `decision` (spend_reversal.ReversalDecision) is what staff answered on the confirm
        page. When the reversal has consequences it does not settle, nothing is staged and
        ReversalNeedsDecision is raised with the plan to show; the caller rolls back.

        audit_details_for(spend) words the audit entry; what was shown and answered is
        added to it. Returns {'spend': the SpendRequest as it was approved, 'plan': the
        ReversalPlan, 'sheet_reverted': bool, 'audit_details': the text saved}.
        """
        from app.character_sheet import stage_reversed_sheet
        from app.spend_reversal import (
            ReversalDecision, ReversalNeedsDecision, decided_sheet, decision_problem,
            decision_record, plan_reversal)

        table = DbSpendRequest.__table__
        locked = db.session.execute(
            table.update()
            .where(table.c.id == row_index, func.lower(table.c.status) == 'approved')
            .values(status=table.c.status))
        # What the session read before the lock may be stale (a rename, another reversal).
        db.session.expire_all()
        row = db.session.get(DbSpendRequest, row_index)
        if not row:
            raise ValueError(f'Spend request not found: {row_index}')
        if locked.rowcount != 1:
            raise ValueError('Only an approved spend request can be reversed.')

        spend = _row_to_spend(row)
        decision = decision or ReversalDecision()
        plan = plan_reversal(spend, decision.entry)
        problem = decision_problem(plan, decision)
        if problem is not None:
            raise ReversalNeedsDecision(plan, problem)

        sheet = decided_sheet(plan, decision)
        if sheet is not None:
            stage_reversed_sheet(plan.sheet.draft, sheet, spend.character_name)
        details = f'{audit_details_for(spend)}\n{decision_record(plan, decision)}'

        row.status = 'Pending'
        row.verified_cost = 0
        row.reviewed_by = ''
        row.review_date = ''
        row.st_notes = notes
        self.stage_audit_row(staff_user=staff, action_type='reverse_spend',
                             target=spend.character_name, details=details)

        return {'spend': spend, 'plan': plan, 'sheet_reverted': sheet is not None,
                'audit_details': details}

    def get_spend_dependents(self, row_index: int) -> list[SpendRequest]:
        """Return pending spends that declare they depend on row_index."""
        rows = DbSpendRequest.query.filter(
            DbSpendRequest.depends_on == row_index,
            func.lower(DbSpendRequest.status) == 'pending',
        ).order_by(DbSpendRequest.id.asc()).all()
        return [_row_to_spend(r) for r in rows]

    def submit_spend_request(self, character_name: str, spend_category: str,
                             trait_name: str, current_dots: int,
                             new_dots: int, is_in_clan: bool,
                             justification: str, depends_on: int = 0,
                             power_name: str = '',
                             coterie_id: int | None = None) -> int:
        """Submit a new spend request. Returns the calculated XP cost.

        Raises ValueError if the cost calculation fails, or if a fixed-trait
        vital's current_dots contradicts the character sheet.
        """
        from app.character_sheet import (
            character_vital_rating, held_loresheet_dot, looks_request_problem, mystic_request, priced_spend_category,
        )
        from app.xp_rules import calculate_xp_cost

        # Fixed-trait vitals (Humanity, Blood Potency) are stored on the sheet
        # as unambiguous scalars, so a client-supplied current_dots can and
        # must be checked against them rather than trusted. This is the shared
        # chokepoint: both player.submit_spend and player.convert_wish_list_item
        # land here, and the latter bypasses the route-level validation
        # entirely — a wish-list item left at the default 0->1 would otherwise
        # charge 10 XP to "raise" a Blood Potency 4 character and downgrade the
        # sheet to 1 on approval. A None rating means unknown (no imported
        # sheet, or the field is absent), so there is nothing to check against
        # and the spend proceeds as before.
        sheet_rating = character_vital_rating(character_name, spend_category)
        if sheet_rating is not None and sheet_rating != current_dots:
            raise ValueError(
                f'{spend_category} is {sheet_rating} on the character sheet, '
                f'but this request says {current_dots}. Re-submit with the '
                f'correct current rating.'
            )

        if spend_category == INGRAINED_CATEGORY:
            # Checked against the approved sheet, not the client (#530). A power
            # bought through the flaw is a first purchase, so it starts at 0 (a
            # stray current_dots would also read as a dependency in reverse_spend).
            problem = ingrained_power_problem(character_name, trait_name, power_name, new_dots)
            if problem:
                raise ValueError(problem)
            current_dots = 0
            trait_name = canonical_discipline_name(trait_name)
            power_name = canonical_power_name(trait_name, power_name)

        # The form, the wish list and the bot all come through here, so the clan and the
        # powers are checked once for the three.
        trait_name, power_name, problem = mystic_request(
            character_name, spend_category, trait_name, power_name, current_dots, new_dots)
        if problem:
            raise ValueError(f'{problem}. Its powers are chosen on the spend request form, on the character page')

        problem = looks_request_problem(character_name, spend_category, trait_name, current_dots, new_dots)
        if problem:
            raise ValueError(problem)
        # Approval refuses it too (#590); saying so here saves the player the wait.
        held = held_loresheet_dot(character_name, trait_name, new_dots) if spend_category == 'Loresheet' else None
        if held:
            raise ValueError(f'{character_name} already has {held} on the sheet')

        # Trade Among Equals prices its one Discipline in-clan (#480).
        xp_cost = calculate_xp_cost(
            priced_spend_category(character_name, spend_category, trait_name), current_dots, new_dots)

        row = DbSpendRequest(
            timestamp=_now_str(),
            character_name=character_name,
            spend_category=spend_category,
            trait_name=trait_name,
            power_name=power_name or '',
            current_dots=current_dots,
            new_dots=new_dots,
            xp_cost=xp_cost,
            is_in_clan=bool(is_in_clan),
            justification=justification,
            status='Pending',
            verified_cost=0,
            reviewed_by='',
            review_date='',
            st_notes='',
            depends_on=depends_on if depends_on else None,
            coterie_id=coterie_id or None,
        )
        db.session.add(row)
        db.session.commit()
        return xp_cost

    # ── Wish List ─────────────────────────────────────────────────────────────

    def get_wish_list_items(self, character_name: str) -> list[dict]:
        rows = DbWishListItem.query.filter(
            name_matches(DbWishListItem.character_name, character_name),
        ).order_by(DbWishListItem.id.asc()).all()
        return [{
            'id': row.id,
            'spend_category': row.spend_category,
            'trait_name': row.trait_name,
            'power_name': row.power_name or '',
            'current_dots': row.current_dots,
            'new_dots': row.new_dots,
            'is_in_clan': bool(row.is_in_clan),
            'xp_cost': row.xp_cost,
            'justification': row.justification or '',
            'created_at': row.created_at or '',
        } for row in rows]

    def add_wish_list_item(self, character_name: str, spend_category: str,
                            trait_name: str, current_dots: int, new_dots: int,
                            is_in_clan: bool = False, power_name: str = '',
                            justification: str = '') -> dict:
        """Add a wish list item. Returns {'xp_cost': int, 'created_at': str}.

        Raises ValueError if the cost calculation fails.
        """
        from app.character_sheet import priced_spend_category
        from app.xp_rules import calculate_xp_cost
        if spend_category == INGRAINED_CATEGORY:
            problem = ingrained_power_problem(character_name, trait_name, power_name, new_dots)
            if problem:
                raise ValueError(problem)
            current_dots = 0
        xp_cost = calculate_xp_cost(
            priced_spend_category(character_name, spend_category, trait_name), current_dots, new_dots)
        created_at = _now_str()

        row = DbWishListItem(
            character_name=character_name,
            spend_category=spend_category,
            trait_name=trait_name,
            power_name=power_name or '',
            current_dots=current_dots,
            new_dots=new_dots,
            is_in_clan=bool(is_in_clan),
            xp_cost=xp_cost,
            justification=justification,
            created_at=created_at,
        )
        db.session.add(row)
        db.session.commit()
        return {'xp_cost': xp_cost, 'created_at': created_at}

    def get_wish_list_item(self, item_id: int, character_name: str) -> Optional[DbWishListItem]:
        return DbWishListItem.query.filter(
            DbWishListItem.id == item_id,
            name_matches(DbWishListItem.character_name, character_name),
        ).first()

    def delete_wish_list_item(self, item_id: int, character_name: str) -> bool:
        row = self.get_wish_list_item(item_id, character_name)
        if not row:
            return False
        db.session.delete(row)
        db.session.commit()
        return True

    # ── XP Totals (computed) ─────────────────────────────────────────────────

    def _xp_components(self, name: str) -> tuple[int, int, int, int]:
        """(creation_xp, approved spends, ledger awarded, ledger spent) for `name`, in ONE
        statement: the roster row, the ledger sums and the approved-spend sums of every
        row that could be this name (name_candidates, a superset), grouped by exact
        stored name. Python then keeps the spellings that are the name and applies the
        two-characters-one-key rule (#602), so no row is missed and a Turso round trip
        is saved rather than added (it was three queries before)."""
        key = name_key(name)
        if not key:
            return 0, 0, 0, 0
        zero = literal(0)
        stmt = union_all(
            select(literal('r').label('k'), DbCharacter.character_name.label('n'),
                   func.coalesce(DbCharacter.creation_xp, 0).label('a'), zero.label('b'))
            .where(name_candidates(DbCharacter.character_name, name)),
            select(literal('l'), DbLedgerEntry.character_name,
                   func.coalesce(func.sum(DbLedgerEntry.awarded), 0),
                   func.coalesce(func.sum(DbLedgerEntry.spent), 0))
            .where(name_candidates(DbLedgerEntry.character_name, name))
            .group_by(DbLedgerEntry.character_name),
            select(literal('s'), DbSpendRequest.character_name,
                   func.coalesce(func.sum(DbSpendRequest.verified_cost), 0), zero)
            .where(name_candidates(DbSpendRequest.character_name, name),
                   func.lower(DbSpendRequest.status) == 'approved')
            .group_by(DbSpendRequest.character_name),
        )
        rows = [r for r in db.session.execute(stmt).all()
                if isinstance(r.n, str) and name_key(r.n) == key]
        roster = {r.n: int(r.a or 0) for r in rows if r.k == 'r'}
        allowed = _character_spellings(key, str(name), list(roster))
        if allowed is not None:
            rows = [r for r in rows if r.n in allowed]
        creation_xp = next((int(r.a or 0) for r in rows if r.k == 'r'), 0)
        total_spends = sum(int(r.a or 0) for r in rows if r.k == 's')
        awarded = sum(int(r.a or 0) for r in rows if r.k == 'l')
        spent = sum(int(r.b or 0) for r in rows if r.k == 'l')
        return creation_xp, total_spends, awarded, spent

    def get_xp_totals(self, name: str) -> dict:
        """Compute XP totals for a character using SQL aggregates.

        Returns dict with: earned_xp, total_spends, ledger_awarded,
        ledger_spent, total_xp, available_xp, creation_xp

        Names are matched with name_match (#602): the rows counted are the ones
        spelt like `name` in any capital, found in Python and then summed by exact
        value, so a non-ASCII capital cannot hide a row from the total.
        """
        creation_xp, total_spends, ledger_awarded, ledger_spent = self._xp_components(name)

        total_xp = creation_xp + ledger_awarded
        available_xp = total_xp - total_spends - ledger_spent

        return {
            'creation_xp': creation_xp,
            'earned_xp': ledger_awarded,
            'total_spends': total_spends,
            'ledger_awarded': ledger_awarded,
            'ledger_spent': ledger_spent,
            'total_xp': total_xp,
            'available_xp': available_xp,
        }

    def get_dashboard_data(self) -> list[dict]:
        """Compute per-character XP summary using SQL aggregates.

        Returns a list of dicts with keys:
            character_name, player_discord, clan, active, creation_xp,
            earned_xp, total_xp, approved_spends, available_xp, last_submission
        """
        characters = DbCharacter.query.all()

        # Aggregated per exact stored name, then assigned to roster characters in Python
        # (name_match.assign_names): SQL lower() folds ASCII only, so grouping on it kept
        # 'Éva' and 'ÉVA' apart and matched neither to the roster (#602).
        ledger_agg = db.session.query(
            DbLedgerEntry.character_name.label('name'),
            func.coalesce(func.sum(DbLedgerEntry.awarded), 0).label('earned_xp'),
            func.coalesce(func.sum(DbLedgerEntry.spent), 0).label('ledger_spent'),
            func.max(DbLedgerEntry.timestamp).label('last_submission'),
        ).group_by(DbLedgerEntry.character_name).all()
        ledger_by_name = {row.name: row for row in ledger_agg}

        # Approved spend aggregates per exact stored name
        spend_agg = db.session.query(
            DbSpendRequest.character_name.label('name'),
            func.coalesce(func.sum(DbSpendRequest.verified_cost), 0).label('total_spends'),
        ).filter(
            func.lower(DbSpendRequest.status) == 'approved'
        ).group_by(DbSpendRequest.character_name).all()
        spend_by_name = {row.name: int(row.total_spends or 0) for row in spend_agg}

        roster = [c.character_name for c in characters]
        ledger_names = assign_names(roster, ledger_by_name)
        spend_names = assign_names(roster, spend_by_name)

        result = []
        for char in characters:
            rows = [ledger_by_name[n] for n in ledger_names[char.character_name]]
            earned_xp = sum(int(r.earned_xp or 0) for r in rows)
            ledger_spent = sum(int(r.ledger_spent or 0) for r in rows)
            last_submission = max((r.last_submission or '' for r in rows), default='')

            total_spends = sum(spend_by_name[n] for n in spend_names[char.character_name])
            creation_xp = char.creation_xp or 0
            total_xp = creation_xp + earned_xp
            available_xp = total_xp - total_spends - ledger_spent

            result.append({
                'character_name': char.character_name,
                'player_discord': char.player_discord or '',
                'clan': char.clan or '',
                'active': bool(char.active),
                'creation_xp': creation_xp,
                'earned_xp': earned_xp,
                'total_xp': total_xp,
                'approved_spends': total_spends + ledger_spent,
                'available_xp': available_xp,
                'last_submission': last_submission,
            })

        # Sort active first, then by name
        result.sort(key=lambda r: (not r['active'], r['character_name']))
        return result

    # ── XP Ledger ────────────────────────────────────────────────────────────

    def get_ledger_for_character(self, name: str) -> list[LedgerEntry]:
        rows = DbLedgerEntry.query.filter(
            name_matches(DbLedgerEntry.character_name, name)
        ).all()
        entries = [_row_to_ledger(r) for r in rows]
        entries.sort(key=lambda e: _parse_ledger_date(e.date), reverse=True)
        return entries

    def add_ledger_entry(self, character_name: str, date: str,
                         awarded: int, spent: int, reason: str,
                         staff_user: str) -> None:
        row = DbLedgerEntry(
            character_name=character_name,
            date=date,
            awarded=awarded,
            spent=spent,
            reason=reason,
            entered_by=staff_user,
            timestamp=_now_str(),
        )
        db.session.add(row)
        db.session.commit()

    def delete_ledger_entry(self, row_index: int) -> None:
        """Delete a ledger entry by its DB id (row_index == id)."""
        row = db.session.get(DbLedgerEntry, row_index)
        if not row:
            raise ValueError(f'Ledger entry not found: {row_index}')
        db.session.delete(row)
        db.session.commit()

    def bulk_add_ledger_entries(self, character_name: str,
                                entries: list[dict],
                                staff_user: str) -> int:
        """Bulk-import ledger entries for a character.

        entries: list of dicts with keys: date, awarded, spent, reason
        Returns the number of rows added.
        """
        now = _now_str()
        rows = []
        for e in entries:
            rows.append(DbLedgerEntry(
                character_name=character_name,
                date=e['date'],
                awarded=e.get('awarded', 0),
                spent=e.get('spent', 0),
                reason=e.get('reason', ''),
                entered_by=staff_user,
                timestamp=now,
            ))
        if rows:
            db.session.add_all(rows)
            db.session.commit()
        return len(rows)

    # ── Ledger Import (delegates to Sheets for reading external spreadsheets) ─

    def preview_ledger_import(self, spreadsheet_url: str) -> list[dict]:
        """Read an external XP ledger spreadsheet.

        Delegates to the Sheets client which has the Google API credentials.
        Raises RuntimeError if no Sheets client is configured.
        """
        if self._sheets is None:
            raise RuntimeError('Sheets client required for import preview')
        return self._sheets.preview_ledger_import(spreadsheet_url)

    # ── Play-Period Import (delegates to Sheets) ──────────────────────────────

    def preview_period_import(self, spreadsheet_url: str) -> list[dict]:
        """Read tab names from a master XP spreadsheet.

        Delegates to the Sheets client which has the Google API credentials.
        Raises RuntimeError if no Sheets client is configured.
        """
        if self._sheets is None:
            raise RuntimeError('Sheets client required for import preview')
        return self._sheets.preview_period_import(spreadsheet_url)

    def bulk_add_periods(self, periods: list[dict], staff_user: str) -> int:
        """Bulk-import play periods, skipping any that already exist by night_number.

        periods: list from preview_period_import()
        Returns count of newly added periods.
        """
        existing_nights = {p.night_number for p in self.get_all_periods()}
        added = 0
        for p in periods:
            if p['night'] in existing_nights:
                continue
            label = p.get('label', f"Night {p['night']}")
            # Build a proper period label if it's just "Night N"
            if ' - ' not in label and p.get('start') and p.get('end'):
                try:
                    from datetime import datetime as _dt
                    sd = _dt.strptime(p['start'], '%Y%m%d')
                    ed = _dt.strptime(p['end'], '%Y%m%d')
                    label = f"Night {p['night']} - {_short_md(sd)} - {_short_md(ed)}"
                except (ValueError, KeyError):
                    pass
            row = DbPlayPeriod(
                period_label=label,
                night_number=p['night'],
                start_date=p.get('start', ''),
                end_date=p.get('end', ''),
                session_number=p['night'],
                submissions_open=False,
                active=True,
            )
            db.session.add(row)
            existing_nights.add(p['night'])
            added += 1
        if added:
            db.session.commit()
        return added

    # ── Audit Log ────────────────────────────────────────────────────────────

    def stage_audit_row(self, staff_user: str, action_type: str,
                        target: str, details: str) -> None:
        """Add an audit row to the session without committing, so it lands in
        the same commit as the change it records (all or nothing)."""
        db.session.add(DbAuditLog(
            timestamp=_now_str(),
            staff_user=staff_user,
            action_type=action_type,
            target_character=target,
            details=details,
        ))

    def log_action(self, staff_user: str, action_type: str,
                   target: str, details: str) -> None:
        self.stage_audit_row(staff_user, action_type, target, details)
        db.session.commit()

    def get_all_audit_entries(self) -> list[AuditEntry]:
        """Every audit entry, oldest first — for Sheets reconciliation."""
        rows = DbAuditLog.query.order_by(DbAuditLog.id.asc()).all()
        return [
            AuditEntry(
                timestamp=r.timestamp or '',
                staff_user=r.staff_user or '',
                action_type=r.action_type or '',
                target_character=r.target_character or '',
                details=r.details or '',
            )
            for r in rows
        ]

    def get_audit_log(self, limit: int = 100) -> list[AuditEntry]:
        rows = DbAuditLog.query.order_by(DbAuditLog.id.desc()).limit(limit).all()
        return [
            AuditEntry(
                timestamp=r.timestamp or '',
                staff_user=r.staff_user or '',
                action_type=r.action_type or '',
                target_character=r.target_character or '',
                details=r.details or '',
            )
            for r in rows
        ]

    def get_xp_timeline(self, name: str) -> dict | None:
        """Return a character's full XP history as a unified, sorted timeline.

        Combines approved claims, approved spends, and ledger entries into a
        single chronological list with a running balance. Pending and denied
        items are returned separately for reference.

        Each event dict has:
          kind        – 'claim' | 'spend' | 'ledger'
          sort_key    – comparable string for chronological ordering
          date_display – human-readable date string
          delta       – signed XP change (positive = gain, negative = cost)
          description – short summary line
          detail      – secondary info (reviewer, period, etc.)
          row_id      – DB row id for linking
          status      – 'approved' | 'pending' | 'denied' | 'amend'
        """
        char = self.get_character(name)
        if not char:
            return None

        claims = self.get_claims_for_character(name)
        spends = self.get_spends_for_character(name)
        ledger = self.get_ledger_for_character(name)

        def _sort_key(raw: str) -> str:
            """Normalize YYYYMMDD[ HH:MM:SS] to a sortable string."""
            return (raw or '').strip().replace(' ', 'T') or '00000000'

        def _display_date(raw: str) -> str:
            """Convert YYYYMMDD[ HH:MM:SS] to YYYY-MM-DD."""
            s = (raw or '').strip()[:8]
            if len(s) == 8 and s.isdigit():
                return f'{s[:4]}-{s[4:6]}-{s[6:]}'
            return s or '—'

        approved_events: list[dict] = []
        pending_claims: list[XPClaim] = []
        pending_spends: list[SpendRequest] = []
        other_claims: list[XPClaim] = []
        other_spends: list[SpendRequest] = []

        for c in claims:
            st = c.status.strip().lower()
            if st == 'approved':
                approved_events.append({
                    'kind': 'claim',
                    'sort_key': _sort_key(c.review_date),
                    'date_display': _display_date(c.review_date),
                    'delta': c.approved_xp or c.xp_claimed or 0,
                    'description': f'XP Claim — {c.play_period}',
                    'detail': f'Approved by {c.reviewed_by}' if c.reviewed_by else '',
                    'row_id': c.row_index,
                    'status': 'approved',
                })
            elif st == 'pending':
                pending_claims.append(c)
            else:
                other_claims.append(c)

        for s in spends:
            st = s.status.strip().lower()
            if st == 'approved':
                cost = s.verified_cost or s.xp_cost or 0
                approved_events.append({
                    'kind': 'spend',
                    'sort_key': _sort_key(s.review_date),
                    'date_display': _display_date(s.review_date),
                    'delta': -cost,
                    'description': f'Spend — {s.trait_name} ({s.current_dots}→{s.new_dots})',
                    'detail': f'{s.spend_category} · Approved by {s.reviewed_by}' if s.reviewed_by else s.spend_category,
                    'row_id': s.row_index,
                    'status': 'approved',
                })
            elif st == 'pending':
                pending_spends.append(s)
            else:
                other_spends.append(s)

        for e in ledger:
            delta = (e.awarded or 0) - (e.spent or 0)
            approved_events.append({
                'kind': 'ledger',
                'sort_key': _sort_key(e.date),
                'date_display': _display_date(e.date),
                'delta': delta,
                'description': e.reason or '(no reason)',
                'detail': f'Entered by {e.entered_by}' if e.entered_by else '',
                'row_id': e.row_index,
                'status': 'approved',
            })

        approved_events.sort(key=lambda ev: ev['sort_key'])

        xp = self.get_xp_totals(name)
        return {
            'character': char,
            'creation_xp': char.creation_xp or 0,
            'events': approved_events,
            'pending_claims': pending_claims,
            'pending_spends': pending_spends,
            'other_claims': other_claims,
            'other_spends': other_spends,
            'summary': xp,
        }

    # ── Background Blanking ──────────────────────────────────────────────────

    def get_character_backgrounds(self, name: str) -> list[dict]:
        rows = DbCharacterBackground.query.filter(
            name_matches(DbCharacterBackground.character_name, name),
        ).order_by(DbCharacterBackground.background_name.asc()).all()
        result: list[dict] = []
        for row in rows:
            total = max(0, int(row.dots_total or 0))
            blanked = max(0, min(total, row.dots_blanked))
            available = max(0, total - blanked)
            result.append({
                'id': row.id,
                'background_name': row.background_name,
                'dots_total': total,
                'dots_blanked': blanked,
                'dots_available': available,
                'blanked': blanked > 0,
                # The earliest-releasing lot: "when do I next get dots back".
                'blanked_at_night_number': row.blanked_at_night_number,
                'release_night_number': row.release_night_number,
                # Every outstanding lot, earliest release first.
                'blanks': [
                    {
                        'dots': int(lot.dots),
                        'blanked_at_night_number': lot.blanked_at_night_number,
                        'release_night_number': lot.release_night_number,
                    }
                    for lot in row.outstanding_blanks
                ],
                'updated_at': row.updated_at or '',
                'updated_by': row.updated_by or '',
            })
        return result

    def get_boons_for_character(self, name: str) -> list[dict]:
        """Boons where this character is either creditor or debtor. Read-only —
        all mutations happen through the bot's /prestation command."""
        from sqlalchemy import or_ as _or

        char = find_character(name)
        if not char:
            return []

        rows = DbBoon.query.filter(
            _or(DbBoon.creditor_character_id == char.id, DbBoon.debtor_character_id == char.id)
        ).order_by(DbBoon.created_at.desc()).all()

        result: list[dict] = []
        for row in rows:
            direction = 'owed_to_me' if row.creditor_character_id == char.id else 'i_owe'
            counterparty = row.debtor if direction == 'owed_to_me' else row.creditor
            result.append({
                'id': row.id,
                'direction': direction,
                'counterparty_name': counterparty.character_name,
                'tier': row.tier,
                'reason': row.reason or '',
                'status': row.status,
                'created_at': row.created_at,
            })
        return result

    def set_character_background(self, character_name: str, background_name: str, dots_total: int, updated_by: str) -> dict:
        """Create, re-rate or remove a tracked background.

        Returns `dots_unblanked`: how many outstanding blanked dots the change
        discarded, so the caller's audit entry can say so.
        """
        bg_name = str(background_name or '').strip()[:120]
        if not bg_name:
            raise ValueError('Background name is required.')
        bg_key = _background_key(bg_name)
        if not bg_key:
            raise ValueError('Background name is required.')

        row = DbCharacterBackground.query.filter(
            name_matches(DbCharacterBackground.character_name, character_name),
            DbCharacterBackground.background_key == bg_key,
        ).first()
        total = max(0, int(dots_total))
        if not row:
            if total == 0:
                return {'deleted': False, 'background': bg_name, 'dots_unblanked': 0}
            # A new background has no lots, so there is no blank state to set.
            row = DbCharacterBackground(
                character_name=character_name,
                background_key=bg_key,
                background_name=bg_name,
                dots_total=total,
                updated_at=_now_str(),
                updated_by=updated_by[:100],
            )
            db.session.add(row)
            db.session.commit()
            return {'deleted': False, 'background': row.background_name, 'dots_unblanked': 0}

        if total == 0:
            unblanked = row.dots_blanked
            # The blanks relationship cascades, released lots included.
            db.session.delete(row)
            db.session.commit()
            return {'deleted': True, 'background': row.background_name, 'dots_unblanked': unblanked}

        row.background_name = bg_name
        row.dots_total = total
        unblanked = self.trim_blanks_to_rating(row, total)
        row.updated_at = _now_str()
        row.updated_by = updated_by[:100]
        db.session.commit()
        return {'deleted': False, 'background': row.background_name, 'dots_unblanked': unblanked}

    def trim_blanks_to_rating(self, row: DbCharacterBackground, dots_total: int) -> int:
        """Fit a background's outstanding lots inside a (lowered) rating.

        Takes dots from the most recently blanked lot first, so the earliest
        return a player was promised is the one that survives. Used by every
        path that can lower a rating -- set_character_background and staff
        approval of a creator draft -- so the rule lives once. Does not commit.
        Returns the number of blanked dots removed.
        """
        excess = row.dots_blanked - max(0, int(dots_total))
        if excess <= 0:
            return 0
        removed = 0
        for lot in sorted(row.outstanding_blanks, key=lambda lot: lot.id, reverse=True):
            if excess <= 0:
                break
            take = min(int(lot.dots), excess)
            lot.dots = int(lot.dots) - take
            excess -= take
            removed += take
            if lot.dots <= 0:
                db.session.delete(lot)
        db.session.expire(row, ['outstanding_blanks', 'blanks'])
        return removed

    def discard_outstanding_blanks(self, row: DbCharacterBackground) -> int:
        """Delete a background's outstanding lots; the dots are simply back.

        For a donation ending: the coterie's blanks are cancelled and the owner
        gets the background whole. Does not commit. Returns the dots discarded.
        """
        lots = list(row.outstanding_blanks)
        for lot in lots:
            db.session.delete(lot)
        db.session.expire(row, ['outstanding_blanks', 'blanks'])
        return sum(int(lot.dots) for lot in lots)

    def _reserve_blank(
        self,
        background_id: int,
        dots: int,
        night_number: int,
        release_night_number: int,
        actor: str,
    ) -> bool:
        """Insert a lot only if it fits under the rating. False means it did not.

        The bound is inside the INSERT rather than checked beforehand: two coterie
        members can blank the same donated background at once, and a read-then-
        write would let both pass before either landed, leaving more dots
        blanked than the background has. One statement leaves no window.

        The insert is also keyed to this request, so retrying it is safe. Turso
        can apply a write while its response is lost (the insert, or the commit
        that carries it); the error then says nothing about whether the row
        exists. So after any failure the key is checked first, and a retry
        repeats the same keyed insert, which skips itself if the first one
        landed. A failure that persists tells the player to try again rather
        than that no dots are available, which may not be true.
        """
        blanks = DbCharacterBackgroundBlank.__table__
        key = str(uuid.uuid4())
        outstanding = (
            select(func.coalesce(func.sum(blanks.c.dots), 0))
            .where(
                blanks.c.character_background_id == background_id,
                blanks.c.released_at.is_(None),
            )
            .scalar_subquery()
        )
        rating = (
            select(DbCharacterBackground.dots_total)
            .where(DbCharacterBackground.id == background_id)
            .scalar_subquery()
        )
        source = select(
            literal(background_id),
            literal(dots),
            literal(night_number),
            literal(release_night_number),
            literal(_now_str()),
            literal(actor[:100]),
            literal(key),
        ).where(
            outstanding + dots <= rating,
            ~exists().where(blanks.c.request_key == key),
        )
        stmt = insert(blanks).from_select(
            [
                'character_background_id', 'dots', 'blanked_at_night_number',
                'release_night_number', 'created_at', 'created_by', 'request_key',
            ],
            source,
        )
        for attempt in (1, 2):
            try:
                if db.session.execute(stmt).rowcount == 1:
                    return True
                # Nothing inserted: refused by the bound -- unless an earlier
                # attempt had already landed and this one skipped itself.
                return self._blank_recorded(key)
            except (OperationalError, IntegrityError) as exc:
                db.session.rollback()
                try:
                    landed = self._blank_recorded(key)
                except OperationalError:
                    landed = None   # cannot tell; the keyed retry is still safe
                if landed:
                    logger.warning('background_blank_reserve_landed_despite_error bg=%s: %s',
                                   background_id, exc)
                    return True
                if attempt == 2:
                    logger.warning('background_blank_reserve_failed bg=%s landed=%s: %s',
                                   background_id, landed, exc)
                    if landed is None:
                        raise ValueError(
                            'Could not confirm whether the blank was recorded. Check your '
                            'backgrounds before blanking again.',
                        ) from exc
                    raise ValueError(
                        'Could not record the blank just now. Nothing was blanked; please try again.',
                    ) from exc
                logger.warning('background_blank_reserve_retry bg=%s: %s', background_id, exc)
        return False

    @staticmethod
    def _blank_recorded(request_key: str) -> bool:
        blanks = DbCharacterBackgroundBlank.__table__
        return bool(db.session.execute(
            select(exists().where(blanks.c.request_key == request_key)),
        ).scalar())

    def blank_character_background(
        self,
        character_name: str,
        background_name: str,
        dots_to_blank: int,
        current_night_number: int,
        updated_by: str,
    ) -> dict:
        """Record one lot of blanked dots with its own releasing night.

        Never touches an outstanding lot and never releases one: release happens
        only in release_due_background_blanks. The per-background columns this
        replaced had to reconcile two blanks into one night, and every rule for
        that was wrong in one direction or the other.
        """
        bg_key = _background_key(background_name)
        if not bg_key:
            raise ValueError('Background name is required.')
        if current_night_number <= 0:
            raise ValueError('Current night number is required for blanking.')

        row = DbCharacterBackground.query.filter(
            name_matches(DbCharacterBackground.character_name, character_name),
            DbCharacterBackground.background_key == bg_key,
        ).first()
        if not row:
            raise ValueError(f'Background "{background_name}" is not tracked for {character_name}.')

        dots = int(dots_to_blank)
        if dots <= 0:
            raise ValueError('Dots to blank must be at least 1.')

        # The release comes from the calendar at this moment, not from the
        # period number the caller passed: that is a staff flag (opened early,
        # or left open) and, after a restart, may be the old game's number.
        when = game_calendar._as_instant(None)
        release_night = (
            game_calendar.release_night_at(when, current_night_number)
            or current_night_number + 1
        )
        calendar_night = game_calendar.server_calendar().latest_night(when)
        cut = game_calendar.server_calendar().rules.cutover
        before_restart = cut is not None and cut.restart and when < game_calendar.server_calendar().cutover_at
        if not before_restart and (calendar_night is None
                                   or calendar_night.night_number != current_night_number):
            logger.warning(
                'background_blank_night_mismatch bg=%s period_night=%s calendar_night=%s release=%s',
                background_name, current_night_number,
                calendar_night.night_number if calendar_night else None, release_night,
            )
        row_id = row.id
        if not self._reserve_blank(row_id, dots, current_night_number, release_night, updated_by):
            db.session.rollback()
            row = db.session.get(DbCharacterBackground, row_id)
            raise ValueError(
                f'Cannot blank {dots} dot(s) from {row.background_name}; '
                f'only {row.dots_available} available.',
            )

        row = db.session.get(DbCharacterBackground, row_id)
        row.updated_at = _now_str()
        row.updated_by = updated_by[:100]
        db.session.commit()
        return {
            'character_name': row.character_name,
            'background_name': row.background_name,
            'dots_blanked_now': dots,
            'dots_total': row.dots_total,
            'dots_blanked_total': row.dots_blanked,
            'dots_available': row.dots_available,
            # This lot's night. Other lots may return sooner or later.
            'release_night_number': release_night,
            # The earliest of every outstanding lot, this one included.
            'next_release_night_number': row.release_night_number,
            'outstanding_lots': len(row.outstanding_blanks),
        }

    def get_outstanding_background_blanks(self, today: _date_type | None = None) -> list[dict]:
        """Every outstanding blank across the roster, one row per lot, for staff.

        Read-only. `state` is judged by the calendar, the same gate the release
        worker applies: 'pending' before the releasing night starts, 'due' once
        it has (the worker should already have returned these, so a lingering
        'due' row means release is not running or the night's period is not
        open), and 'unknown' when the calendar has no entry for the night --
        the worker holds those indefinitely, so they have to be visible.
        """
        lots = db.session.query(DbCharacterBackgroundBlank, DbCharacterBackground).join(
            DbCharacterBackground,
            DbCharacterBackground.id == DbCharacterBackgroundBlank.character_background_id,
        ).filter(
            DbCharacterBackgroundBlank.released_at.is_(None),
        ).order_by(
            DbCharacterBackgroundBlank.release_night_number.asc(),
            func.lower(DbCharacterBackground.character_name).asc(),
            DbCharacterBackground.background_name.asc(),
            DbCharacterBackgroundBlank.id.asc(),
        ).all()
        result: list[dict] = []
        for lot, bg in lots:
            release_night = int(lot.release_night_number)
            started = night_has_started(release_night, today)
            if started is None:
                state = 'unknown'
            elif started:
                state = 'due'
            else:
                state = 'pending'
            result.append({
                'character_name': bg.character_name,
                'background_name': bg.background_name,
                'dots_blanked': int(lot.dots),
                'dots_total': int(bg.dots_total or 0),
                'blanked_at_night_number': lot.blanked_at_night_number,
                'release_night_number': release_night,
                'release_date': night_start_date(release_night),
                'state': state,
                'donated': bg.donated_coterie_id is not None,
            })
        return result

    def get_blankable_backgrounds(self) -> list[dict]:
        """Backgrounds staff may blank by hand: active characters, free dots left.

        A donated background is left out: its blanks go through the coterie
        route, which also trims the coterie's share. Read-only.
        """
        # Joined to the roster in Python (SQL lower() folds ASCII only, #602); a background
        # whose name is shared by two roster characters, and is exactly neither, is left
        # out rather than given to one of them.
        roster = db.session.query(DbCharacter.character_name, DbCharacter.active).all()
        everyone = [n for n, _active in roster]
        active = {n for n, is_active in roster if is_active is True or is_active == 1}
        backgrounds = DbCharacterBackground.query.filter(
            DbCharacterBackground.donated_coterie_id.is_(None),
        ).all()
        owners = assign_names(everyone, {bg.character_name for bg in backgrounds})
        owner_of = {spelling: name for name, spellings in owners.items() for spelling in spellings}
        rows = sorted(
            ((bg, owner_of[bg.character_name]) for bg in backgrounds
             if owner_of.get(bg.character_name) in active),
            key=lambda pair: (pair[0].character_name.casefold(), pair[0].background_name or '',
                              pair[0].id))
        return [
            {
                'id': bg.id,
                'character_name': bg.character_name,
                'background_name': bg.background_name,
                'dots_total': int(bg.dots_total or 0),
                'dots_available': bg.dots_available,
            }
            for bg, _owner in rows if bg.dots_available > 0
        ]

    def get_recent_audit_entries(self, action_type: str, limit: int = 10) -> list[AuditEntry]:
        """The newest audit entries of one type, newest first. Read-only."""
        rows = DbAuditLog.query.filter(
            DbAuditLog.action_type == action_type,
        ).order_by(DbAuditLog.id.desc()).limit(max(1, int(limit))).all()
        return [
            AuditEntry(
                timestamp=r.timestamp or '',
                staff_user=r.staff_user or '',
                action_type=r.action_type or '',
                target_character=r.target_character or '',
                details=r.details or '',
            )
            for r in rows
        ]

    def release_due_background_blanks(self, current_night_number: int) -> list[dict]:
        """Return every lot whose releasing night has begun.

        One entry per background, with the dots of all its lots released in this
        pass added together, so two lots coming back on the same night make one
        notification. That is the shape the bot's schema already expects.
        """
        if current_night_number <= 0:
            return []

        lots = DbCharacterBackgroundBlank.query.filter(
            DbCharacterBackgroundBlank.released_at.is_(None),
            DbCharacterBackgroundBlank.release_night_number <= current_night_number,
        ).order_by(
            DbCharacterBackgroundBlank.release_night_number.asc(),
            DbCharacterBackgroundBlank.id.asc(),
        ).all()
        if not lots:
            return []

        now = _now_str()
        released: dict[int, dict] = {}
        for lot in lots:
            # current_night_number comes from _current_open_night(), which is
            # resolved from submissions_open/active flags and never reads
            # start_date, so it runs ahead of the calendar whenever staff open a
            # period in advance. Gate each lot on its releasing night having
            # actually begun. Both conditions are kept, so this can only make a
            # release later, never earlier -- and a night the calendar does not
            # know (None) is held rather than released, the recoverable direction.
            if night_has_started(int(lot.release_night_number)) is not True:
                continue
            # Conditional, so two overlapping polls cannot both count one lot.
            claimed = DbCharacterBackgroundBlank.query.filter(
                DbCharacterBackgroundBlank.id == lot.id,
                DbCharacterBackgroundBlank.released_at.is_(None),
            ).update({'released_at': now}, synchronize_session=False)
            if claimed != 1:
                continue
            bg = lot.background
            entry = released.get(bg.id)
            if entry is None:
                char = DbCharacter.query.filter(
                    name_matches(DbCharacter.character_name, bg.character_name),
                ).first()
                entry = released[bg.id] = {
                    'character_name': bg.character_name,
                    'background_name': bg.background_name,
                    'dots_released': 0,
                    'player_discord': (char.player_discord if char else '') or '',
                }
            entry['dots_released'] += int(lot.dots)
            bg.updated_at = now
            bg.updated_by = 'system:release'
        db.session.commit()
        return list(released.values())

    # ── Reminder Preferences ──────────────────────────────────────────────────

    def get_all_reminder_prefs(self) -> dict:
        """Return all reminder preferences as a dict keyed by discord_id."""
        rows = DbReminderPreference.query.all()
        return {
            r.discord_id: {
                'optOut': r.opt_out,
                'snoozeUntilEpoch': r.snooze_until_epoch,
            }
            for r in rows
        }

    def set_reminder_pref(self, discord_id: str, opt_out: bool, snooze_until_epoch: int) -> None:
        """Upsert reminder preference for a Discord user."""
        row = DbReminderPreference.query.filter_by(discord_id=discord_id).first()
        if row:
            row.opt_out = opt_out
            row.snooze_until_epoch = snooze_until_epoch
            row.updated_at = _now_str()
        else:
            row = DbReminderPreference(
                discord_id=discord_id,
                opt_out=opt_out,
                snooze_until_epoch=snooze_until_epoch,
                updated_at=_now_str(),
            )
            db.session.add(row)
        db.session.commit()

    # ── Sheets sync error log ─────────────────────────────────────────────────

    def get_all_ledger_entries(self) -> list[LedgerEntry]:
        rows = DbLedgerEntry.query.order_by(DbLedgerEntry.id.asc()).all()
        return [_row_to_ledger(r) for r in rows]

    def log_sheets_sync_error(self, operation: str, error: str, details: str = '') -> None:
        from datetime import timezone as _tz
        row = DbSheetsSyncError(
            timestamp=datetime.now(_tz.utc).strftime('%Y-%m-%d %H:%M:%S UTC'),
            operation=operation,
            error=error,
            details=details,
        )
        db.session.add(row)
        db.session.commit()

    def get_recent_sync_errors(self, limit: int = 100, show_dismissed: bool = False) -> list[dict]:
        # The nightly reconcile logs its summary here on every run. A clean run
        # is a record, not an error, so it never belongs in this list.
        query = DbSheetsSyncError.query.filter(
            db.or_(DbSheetsSyncError.operation != 'reconcile', DbSheetsSyncError.error != 'ok')
        )
        if not show_dismissed:
            query = query.filter(DbSheetsSyncError.dismissed == False)  # noqa: E712
        rows = query.order_by(DbSheetsSyncError.id.desc()).limit(limit).all()
        return [
            {
                'id': r.id,
                'timestamp': r.timestamp,
                'operation': r.operation,
                'error': r.error,
                'details': r.details,
                'dismissed': r.dismissed,
            }
            for r in rows
        ]
