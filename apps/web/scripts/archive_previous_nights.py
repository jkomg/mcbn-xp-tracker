#!/usr/bin/env python3
"""One-off for the Server Time restart (#501): archive the previous game's
nights, then clear them so the new game can number from Night 1.

The new schedule starts again at Night 1 on Monday 2027-01-04. Play periods
for the old Nights 1-77 would collide with the new ones: the app finds the
latest period, creates the next one, and imports periods by night number. So
before go-live they are saved to a zip and deleted. Outstanding background
blanks belong to the old roster and are archived and deleted with them.

Nothing else is touched: XP claims and spends keep their period labels as
history. Only rows in the zip are deleted; if periods or blanks change while it
runs, it deletes nothing. Run it with automatic period creation idle (not on
the day a period ends), and keep the zip: it is the only copy besides the
nightly database backup.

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

from sqlalchemy import or_  # noqa: E402

from app import create_app  # noqa: E402
from app.db import (  # noqa: E402
    DbCharacter, DbCharacterBackground, DbCharacterBackgroundBlank, DbPlayPeriod, db,
)


def _rows(model) -> list[dict]:
    columns = [c.name for c in model.__table__.columns]
    return [{name: getattr(row, name) for name in columns}
            for row in model.query.order_by(model.id).all()]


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
            print('Retire those characters (or release the blanks) and run again to clear them too.')

        if not apply_changes:
            print('Dry run: nothing deleted. Re-run with --apply to delete.')
            return 0

        # Delete only what the zip holds, and only if nothing changed since it
        # was written: a period or blank added or edited in between would
        # otherwise be lost without a copy.
        db.session.expire_all()
        if _rows(DbPlayPeriod) != periods or _rows(DbCharacterBackgroundBlank) != blanks:
            print('Play periods or blanks changed while archiving. Nothing deleted; run it again.')
            return 1
        doomed = [lot['id'] for lot in outstanding if lot['id'] not in held]
        if doomed:
            DbCharacterBackgroundBlank.query.filter(
                DbCharacterBackgroundBlank.id.in_(doomed),
            ).delete(synchronize_session=False)
        period_ids = [p['id'] for p in periods]
        if period_ids:
            DbPlayPeriod.query.filter(
                DbPlayPeriod.id.in_(period_ids),
            ).delete(synchronize_session=False)
        db.session.commit()
        left = DbPlayPeriod.query.count()
        print(f'Deleted {len(period_ids)} play periods and {len(doomed)} outstanding blanks.')
        if left:
            print(f'{left} play period(s) were added during the run and kept; they are not in the zip.')
        return 0


if __name__ == '__main__':
    sys.exit(main())
