"""Haven pins on the atlas (#497): who may see one, who may write one, and what is stored.

A pin is a private note on the map: one per character, a point with a label and a
short description. It grants no Haven dots, territory or any other game effect.

The rules, from the owner's answers on #497 (30 Dec 2026) and docs/design/ATLAS.md:

* Visible to the character's owner and to staff, and to nobody else, in any response.
* Not visible to anyone, staff included, while the character is not active. The row is
  kept and returns when the character is made active again.
* The owner may place, move and remove a pin for an active character they own. Staff
  may place, move and remove one for any active character, and may remove (never place
  or move) a pin of an inactive character, from the staff character page.
* Staff previewing as a player (``view_as``) are not staff (``is_staff()`` is false) and
  see only that player's pins; previewing is read-only here, so they write nothing.
* Placed immediately, no approval queue. The pin row and its audit row are one commit.
* The audit row says who and when, with a fixed word as ``details``: never coordinates,
  label or description. Pins are not mirrored to Google Sheets (but audit rows are, by
  the Sheets reconcile, which is why that rule exists).

Ownership is decided here from the session and the roster row, never from anything the
request says about who the character belongs to.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from datetime import datetime

from flask import session
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.auth import get_player_discord_id, get_view_as, is_staff
from app.cc_normalize import unencodable_text_problem
from app.db import DbCharacter, DbHavenPin, db
from app.db_errors import commit_may_have_applied

logger = logging.getLogger(__name__)

LABEL_MAX = 80
DESCRIPTION_MAX = 300
# How far outside the atlas's own extent a pin may sit, in degrees (about 11 km).
BOUNDS_MARGIN = 0.1
# A request is a few hundred bytes; refuse anything absurd before parsing it.
MAX_BODY_BYTES = 4096

AUDIT_PLACED = 'haven_placed'
AUDIT_MOVED = 'haven_moved'
AUDIT_REMOVED = 'haven_removed'
AUDIT_ACTIONS = (AUDIT_PLACED, AUDIT_MOVED, AUDIT_REMOVED)


class PinError(Exception):
    """A request the server refuses. ``message`` is safe to show: it never carries
    pin data, not even the existing pin's coordinates or label."""

    def __init__(self, message: str, status: int, *, reload: bool = False):
        super().__init__(message)
        self.message = message
        self.status = status
        # True when the write may have reached the database: the page must be reloaded
        # before another write, so a retry cannot overwrite what is really stored.
        self.reload = reload


@dataclass(frozen=True)
class Viewer:
    staff: bool          # is_staff(): false while previewing as a player
    discord_id: str      # the effective player id (the previewed player's, in preview)
    previewing: bool


def current_viewer() -> Viewer:
    return Viewer(staff=is_staff(), discord_id=str(get_player_discord_id() or ''),
                  previewing=bool(get_view_as()))


# ── Active characters ───────────────────────────────────────────────────────

def character_is_active(row: DbCharacter) -> bool:
    """Active in the roster's own sense: the flag is set and the status is 'active'
    (retired and deceased characters are both inactive)."""
    return bool(row.active) and (row.status or 'active') == 'active'


def _active_clause():
    return (DbCharacter.active == True) & or_(  # noqa: E712
        DbCharacter.status.is_(None), DbCharacter.status == 'active')


def _owned_by(viewer: Viewer, row: DbCharacter) -> bool:
    # An unlinked character has player_discord '': that must never match anybody.
    return bool(viewer.discord_id) and (row.player_discord or '') == viewer.discord_id


# ── Bounds and field validation ─────────────────────────────────────────────

def bounds_from_geojson(source: dict) -> dict:
    """The atlas's own extent plus a margin: where a pin may be placed."""
    west = south = math.inf
    east = north = -math.inf

    def walk(c):
        nonlocal west, south, east, north
        if isinstance(c[0], (int, float)):
            west, east = min(west, c[0]), max(east, c[0])
            south, north = min(south, c[1]), max(north, c[1])
        else:
            for item in c:
                walk(item)

    for feature in source['features']:
        walk(feature['geometry']['coordinates'])
    return {'west': round(west - BOUNDS_MARGIN, 4), 'south': round(south - BOUNDS_MARGIN, 4),
            'east': round(east + BOUNDS_MARGIN, 4), 'north': round(north + BOUNDS_MARGIN, 4)}


def _coordinate(value, name: str) -> float:
    # bool is an int in Python; a string is not a number here, whatever it holds.
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise PinError(f'The {name} must be a number.', 400)
    try:
        value = float(value)
    except OverflowError:
        # A JSON integer past the float range (10**400): not a number we can place.
        raise PinError(f'The {name} must be a finite number.', 400)
    if not math.isfinite(value):
        raise PinError(f'The {name} must be a finite number.', 400)
    return value


def _text(value, name: str, limit: int, *, required: bool, multiline: bool) -> str:
    if value is None and not required:
        return ''
    if not isinstance(value, str):
        raise PinError(f'The {name} must be text.', 400)
    if unencodable_text_problem(value):
        # json.loads accepts a lone surrogate; it cannot be written to the database.
        # Refused, never echoed or rewritten (#555).
        raise PinError(f'The {name} contains a character that cannot be saved (an unpaired '
                       'surrogate, often from a bad paste). Remove or retype it.', 400)
    value = value.replace('\r\n', '\n').replace('\r', '\n').strip()
    if required and not value:
        raise PinError(f'The {name} cannot be empty.', 400)
    if len(value) > limit:
        raise PinError(f'The {name} can be at most {limit} characters.', 400)
    allowed = {'\n'} if multiline else set()
    if any((ord(ch) < 32 and ch not in allowed) or ord(ch) == 127 for ch in value):
        raise PinError(f'The {name} cannot contain control characters.', 400)
    return value


def clean_fields(data, bounds: dict) -> dict:
    """The validated lat, lng, label and description from a request body, or PinError.

    Nothing else in the body is read: not a character id, name, owner or timestamp."""
    if not isinstance(data, dict):
        raise PinError('The request must be a JSON object.', 400)
    lat = _coordinate(data.get('lat'), 'latitude')
    lng = _coordinate(data.get('lng'), 'longitude')
    if not (bounds['south'] <= lat <= bounds['north'] and bounds['west'] <= lng <= bounds['east']):
        raise PinError('That spot is outside the area the atlas covers.', 400)
    return {
        'lat': lat, 'lng': lng,
        'label': _text(data.get('label'), 'label', LABEL_MAX, required=True, multiline=False),
        'description': _text(data.get('description'), 'description', DESCRIPTION_MAX,
                             required=False, multiline=True),
    }


# ── Reading ─────────────────────────────────────────────────────────────────

def pin_json(pin: DbHavenPin, row: DbCharacter, viewer: Viewer) -> dict:
    return {
        'id': pin.id,
        'character_id': row.id,
        'character': row.character_name,
        'label': pin.label,
        'description': pin.description or '',
        'lat': pin.lat,
        'lng': pin.lng,
        'mine': _owned_by(viewer, row),
    }


def visible_pins(viewer: Viewer) -> list[dict]:
    """The pins this viewer may see: their own characters' (staff: everyone's), active
    characters only. The one place a pin's coordinates, label or description leave the
    database for a response; every viewer-facing list is built from it."""
    query = (db.session.query(DbHavenPin, DbCharacter)
             .join(DbCharacter, DbCharacter.id == DbHavenPin.character_id)
             .filter(_active_clause())
             .order_by(DbCharacter.character_name, DbHavenPin.id))
    if not viewer.staff:
        if not viewer.discord_id:
            return []
        query = query.filter(DbCharacter.player_discord == viewer.discord_id)
    return [pin_json(pin, row, viewer) for pin, row in query.all()]


def placeable_characters(viewer: Viewer, pins: list[dict]) -> list[dict]:
    """The characters this viewer may place or move a pin for: their own active ones
    (staff: every active one), each with whether it already has a pin."""
    query = DbCharacter.query.filter(_active_clause()).order_by(DbCharacter.character_name)
    if not viewer.staff:
        if not viewer.discord_id:
            return []
        query = query.filter(DbCharacter.player_discord == viewer.discord_id)
    pinned = {p['character_id'] for p in pins}
    return [{'id': r.id, 'name': r.character_name, 'has_pin': r.id in pinned} for r in query.all()]


def havens_payload(viewer: Viewer, bounds: dict) -> dict:
    pins = visible_pins(viewer)
    return {
        'pins': pins,
        'places': placeable_characters(viewer, pins),
        'bounds': bounds,
        # A viewer in player preview reads; they do not write.
        'can_write': not viewer.previewing,
        'staff': viewer.staff,
        'limits': {'label': LABEL_MAX, 'description': DESCRIPTION_MAX},
    }


def pin_of(character_id: int) -> DbHavenPin | None:
    return DbHavenPin.query.filter_by(character_id=character_id).first()


def hidden_pin_for_staff_page(character_name: str) -> dict | None:
    """What the staff character page shows for an INACTIVE character that still has a
    pin: its id (for the remove button) and label. Nothing for an active character
    (the atlas handles those), for staff in player preview, or when there is no pin.
    Never coordinates or description: staff only need to know it is there."""
    from app.name_match import find_character
    if not is_staff():
        return None
    row = find_character(character_name)
    if row is None or character_is_active(row):
        return None
    pin = pin_of(row.id)
    if pin is None:
        return None
    return {'character_id': row.id, 'label': pin.label}


# ── Writing ─────────────────────────────────────────────────────────────────

def _actor(viewer: Viewer) -> str:
    """Who the audit row names: the staff user, or ``player:<name>``."""
    if viewer.staff:
        return (session.get('staff_user') or session.get('discord_name') or 'staff')[:100]
    return f"player:{session.get('discord_name') or viewer.discord_id}"[:100]


def target_character(character_id: int, viewer: Viewer, *, removing: bool = False) -> DbCharacter:
    """The roster row this viewer may write a pin for, or PinError.

    Anyone who does not own the character (and is not staff) gets the same 404 as for
    an id that does not exist, so a submitted id says nothing about who owns what.
    """
    if viewer.previewing:
        raise PinError('Player preview is read-only: leave the preview to change a haven pin.', 403)
    # populate_existing: always the database's current owner and status, never a cached row.
    row = db.session.get(DbCharacter, character_id, populate_existing=True)
    if row is None or not (viewer.staff or _owned_by(viewer, row)):
        raise PinError('Character not found.', 404)
    if not character_is_active(row):
        # Staff may still remove an inactive character's pin; nobody may place or move it.
        if removing and viewer.staff:
            return row
        raise PinError('That character is not active, so its haven pin cannot be changed.'
                       if not removing else
                       'That character is not active. Staff can remove its haven pin.', 409)
    return row


def _stage_audit(viewer: Viewer, action: str, row: DbCharacter, word: str) -> None:
    from app.db_service import DBService
    # details is a fixed word. Never a coordinate, label, description or anything typed.
    DBService().stage_audit_row(_actor(viewer), action, row.character_name, word)


def _write_failed(exc: SQLAlchemyError, what: str) -> PinError:
    """The refusal for a database error on a pin write, and a log line that is safe to keep.

    The generic handler logs the exception with its traceback and its bound parameters,
    which here are the label, description and coordinates, and may page staff on Discord.
    A pin is private, so it logs only the exception's class names. A commit that may have
    reached the database (the Turso reply was lost) is not called a failure."""
    orig = getattr(exc, 'orig', None)
    logger.warning('haven pin %s failed: %s%s', what, type(exc).__name__,
                   f' ({type(orig).__name__})' if orig is not None else '')
    if commit_may_have_applied(exc):
        return PinError('The haven pin may have been saved. Reload the atlas to check.', 503, reload=True)
    if isinstance(exc, IntegrityError):
        return PinError('The haven pin could not be saved. Try again.', 409)
    return PinError('The haven pin could not be saved right now. Try again in a minute.', 503)


def _rollback() -> None:
    try:
        db.session.rollback()
    except SQLAlchemyError:   # pragma: no cover - the connection is gone; nothing more to do
        pass


def place_pin(row: DbCharacter, fields: dict, viewer: Viewer) -> tuple[str, DbHavenPin]:
    """Create the character's pin, or move the one it has (one pin per character).

    Returns ('placed' | 'moved', the pin). The pin and its audit row are one commit.

    Two first placements can race: both read "no pin", the unique key lets one in. The
    other's write fails, and the request is redone once from the top: the pin is looked up
    again (there is one now, so it is a move) and who owns the character and whether it is
    active are read again from the database, never from the session's copy. That
    failure is an IntegrityError on SQLite and an OperationalError through the Turso HTTP
    adapter, which reports every constraint failure as one, so any database error on a
    first placement is answered this way. Only a first placement is redone, and only once.
    """
    character_id = row.id
    failure = None
    for attempt in (1, 2):
        placing = False
        try:
            pin = pin_of(character_id)
            if attempt == 2:
                if pin is None:
                    raise failure        # no pin appeared, so it was no race
                # Who may write, read again from the database (not the session's copy) as
                # the last read before the write: the character may have changed hands or
                # retired since the first check.
                row = target_character(character_id, viewer)
            now = datetime.utcnow()
            placing = pin is None
            if placing:
                action, audit = 'placed', AUDIT_PLACED
                pin = DbHavenPin(character_id=character_id, created_at=now)
                db.session.add(pin)
            else:
                action, audit = 'moved', AUDIT_MOVED
            pin.lat, pin.lng = fields['lat'], fields['lng']
            pin.label, pin.description = fields['label'], fields['description']
            pin.updated_at = now
            _stage_audit(viewer, audit, row, action)
            db.session.commit()
            return action, pin
        except SQLAlchemyError as exc:
            _rollback()
            if attempt == 2 or not placing or commit_may_have_applied(exc):
                raise _write_failed(exc, 'write')
            failure = exc
    raise AssertionError('unreachable')  # pragma: no cover


def remove_pin(row: DbCharacter, viewer: Viewer) -> None:
    pin = pin_of(row.id)
    if pin is None:
        raise PinError('That character has no haven pin.', 404)
    db.session.delete(pin)
    _stage_audit(viewer, AUDIT_REMOVED, row, 'removed')
    try:
        db.session.commit()
    except SQLAlchemyError as exc:
        _rollback()
        raise _write_failed(exc, 'removal')
