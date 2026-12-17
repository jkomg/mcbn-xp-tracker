#!/usr/bin/env python3
"""One-off for the Server Time restart (#501): archive the previous game's
nights, then clear them so the new game can number from Night 1.

The new schedule starts again at Night 1 on Monday 2027-01-04. Play periods
for the old Nights 1-77 would collide with the new ones: the app finds the
latest period, creates the next one, and imports periods by night number. So
before go-live they are saved to a zip and deleted. Outstanding background
blanks belong to the old roster and are archived and deleted with them. If any
belong to a character still active, the script lists them and --apply deletes
nothing: every character was meant to be off the roster, so ask the owner.

Nothing else is touched: XP claims and spends keep their period labels as
history. A row is deleted only if it still matches the zip exactly: each
delete names every column's archived value, so an edit that lands at any point
before it keeps the row. If periods or blanks changed while the zip was
written, nothing is deleted; a row edited after that check is kept and
reported, and the script exits 1. Run it again to archive what was kept. Run
it with automatic period creation idle (not on the day a period ends), and
keep the zip: it is the only copy besides the nightly database backup.

Run from apps/web/ with the target database's env (DATABASE_URL and, for
Turso, TURSO_AUTH_TOKEN):
    python scripts/archive_previous_nights.py            # dry run: writes the zip, deletes nothing
    python scripts/archive_previous_nights.py --apply    # writes the zip, then deletes
    ... --out ~/somewhere                                # where the zip goes (default: here)

Keep the zip outside the repository (e.g. the staff drive). Before --apply,
check last night's Turso dump exists (docs/RUN_LOCAL_FROM_BACKUP.md): it and
the zip are the only copies. There is no restore script; the zip's JSON rows
can be re-inserted by hand if ever needed.
"""

import json
import os
import sys
import zipfile
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import and_, delete, or_  # noqa: E402

from app import create_app  # noqa: E402
from app.db import (  # noqa: E402
    DbCharacter, DbCharacterBackground, DbCharacterBackgroundBlank, DbPlayPeriod, db,
)


def _rows(model) -> list[dict]:
    columns = [c.name for c in model.__table__.columns]
    return [{name: getattr(row, name) for name in columns}
            for row in model.query.order_by(model.id).all()]


def _delete_if_unchanged(model, row: dict) -> bool:
    """Delete one row only if every column still holds its archived value.

    A single statement, so it is atomic even where each statement commits on
    its own (Turso): a concurrent edit either lands first and the row is kept,
    or lands after and finds the row gone.
    """
    table = model.__table__
    match = and_(*(
        table.c[name].is_(None) if value is None else table.c[name] == value
        for name, value in row.items()
    ))
    return db.session.execute(delete(table).where(match)).rowcount == 1


def main() -> int:
    apply_changes = '--apply' in sys.argv
    app = create_app()
    with app.app_context():
        periods = _rows(DbPlayPeriod)
        blanks = _rows(DbCharacterBackgroundBlank)
        outstanding = [b for b in blanks if b['released_at'] is None]

        stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
        out_dir = sys.argv[sys.argv.index('--out') + 1] if '--out' in sys.argv else '.'
        path = os.path.abspath(os.path.join(out_dir, f'previous-nights-{stamp}.zip'))
        with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as zf:
            zf.writestr('play_periods.json', json.dumps(periods, indent=2, default=str))
            zf.writestr('character_background_blanks.json', json.dumps(blanks, indent=2, default=str))
            zf.writestr('README.txt', (
                f'Archived {stamp} before the Server Time restart (#501).\n'
                f'{len(periods)} play periods; {len(blanks)} background blanks, '
                f'{len(outstanding)} of them outstanding.\n'
            ))
        print(f'Wrote {path}')
        print(f'{len(periods)} play periods; {len(outstanding)} outstanding background blanks.')

        # Outstanding blanks on a character still active would hand that
        # character its dots back when deleted. Report them; don't delete.
        # The app treats `active` as the flag; status is checked too, so a
        # character either calls active keeps its blanks.
        active = {
            c.character_name.lower()
            for c in DbCharacter.query.filter(or_(DbCharacter.active.is_(True), DbCharacter.status == 'active'))
        }
        held = {}
        for lot in outstanding:
            bg = db.session.get(DbCharacterBackground, lot['character_background_id'])
            if bg is not None and bg.character_name.lower() in active:
                held[lot['id']] = (bg.character_name, bg.background_name, lot['dots'])
        for name, background, dots in held.values():
            print(f'  NOT deleting: {name} / {background} ({dots}) -- character is still active')
        if held:
            print('Every character was meant to be off the roster, so stop here and ask the owner. '
                  "Don't retire characters or release blanks to get past this: retiring moves their "
                  'Discord channels, and releasing gives the dots back. --apply deletes nothing while '
                  'any are listed.')

        if not apply_changes:
            print('Dry run: nothing deleted. Re-run with --apply to delete.')
            return 0
        if held:
            print('Nothing deleted: outstanding blanks belong to active characters (above).')
            return 1

        # Delete only what the zip holds, and only as the zip holds it: a
        # period or blank added or edited in between would otherwise be lost
        # without a copy. The snapshot check catches most changes up front;
        # the per-row match catches one that lands after it.
        db.session.expire_all()
        if _rows(DbPlayPeriod) != periods or _rows(DbCharacterBackgroundBlank) != blanks:
            print('Play periods or blanks changed while archiving. Nothing deleted; run it again.')
            return 1
        changed = []
        deleted_blanks = deleted_periods = 0
        for lot in outstanding:
            if _delete_if_unchanged(DbCharacterBackgroundBlank, lot):
                deleted_blanks += 1
            else:
                changed.append(f"blank {lot['id']}")
        for period in periods:
            if _delete_if_unchanged(DbPlayPeriod, period):
                deleted_periods += 1
            else:
                changed.append(f"period {period['period_label']}")
        db.session.commit()
        print(f'Deleted {deleted_periods} play periods and {deleted_blanks} outstanding blanks.')
        left = DbPlayPeriod.query.filter(DbPlayPeriod.id.notin_([p['id'] for p in periods])).count()
        if left:
            print(f'{left} play period(s) were added during the run and kept; they are not in the zip.')
        new_blanks = DbCharacterBackgroundBlank.query.filter(
            DbCharacterBackgroundBlank.id.notin_([b['id'] for b in blanks]),
            DbCharacterBackgroundBlank.released_at.is_(None),
        ).count()
        if new_blanks:
            print(f'{new_blanks} outstanding blank(s) were added during the run and kept; they are not in the zip.')
        if changed:
            print('Changed while deleting, so kept (the zip has the old version): ' + ', '.join(changed))
            print('Run it again to archive them.')
            return 1
        return 0


if __name__ == '__main__':
    sys.exit(main())
