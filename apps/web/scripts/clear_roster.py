#!/usr/bin/env python3
"""One-off for go-live (#623): clear every character from the roster, with the
rows that belong to them, after saving a verified zip of everything deleted.

The new game starts on Monday 2027-01-04 with an empty roster. The app has no
way to do this: `DbService.delete_character` removes only the `characters` row,
and claims, spends, ledger entries, backgrounds and the wish list are keyed by
NAME, so a new character that reuses a name would inherit them. Retiring
characters is not a step here: retiring queues Discord channel moves, and this
script never touches Discord, the bot, the Sheets mirror or any queue.

What it deletes (in this order, children first, so foreign keys hold):
    character_background_blanks, spend_requests, character_backgrounds,
    wish_list_items, ledger_entries, xp_claims, coterie_members,
    coterie_invitations, coterie_advantages, coteries, boons, scene_requests,
    contact_messages, contact_participants, contact_threads, character_drafts
    (only those approved, or linked to a roster character), characters.
The name-keyed tables are emptied whole. Every character goes, so every row in
them is either a roster character's or an ORPHAN: its name matches no character
now (left behind by a character deleted earlier). The dry run lists the two
separately. The same goes for coteries, boons, scene requests and contact
threads, which only exist for the old roster.

What it keeps, by the owner's ruling (#623): play periods, settings, creation
restrictions, the audit log, wiki pages, plots and scenes, Discord stats, and
every draft that is not approved and not linked to a roster character (draft,
submitted, revision_requested, and any denied or superseded one). A draft that
is not approved but IS linked to a roster character (a sheet import waiting for
review, say) cannot outlive that character and goes with it; the dry run lists
those. Every other table (rumors, retirement jobs, sync and log tables) is on
neither list: it is left alone, its row count is shown, and the zip's manifest
records it as untouched. Nothing is changed in any of them.

The order of events with --apply:
    1. the character count must equal --expect-characters, or nothing happens;
    2. every row to be deleted is written to a zip, and the zip is read back and
       compared with the rows (a bad zip stops here, nothing deleted);
    3. a transaction takes the database's write lock FIRST (a write that matches
       no row: BEGIN IMMEDIATE on Turso, SQLite's write lock otherwise);
    4. still under the lock, the live rows are read again and must equal the zip
       exactly, and the character count must still match; any difference rolls
       back and deletes nothing, so an edit between dry run and apply is refused;
    5. the rows are deleted by id, a row count checked per table, and committed
       once. Any failure rolls back everything.
Running it again on an already-cleared roster deletes nothing.

It does not start the web app (create_app builds and migrates the schema, and starts
the Sheets client): it opens only the database, from DATABASE_URL and TURSO_AUTH_TOKEN
as config.py reads them. SQLite is opened read-only for the dry run and never created
if missing. The schema must already be the one this code expects (every table and
column present, Alembic at head); if not, it says so and stops. Run it after the web
deploy has applied migrations.

Run from apps/web/ with the target database's env (DATABASE_URL and, for
Turso, TURSO_AUTH_TOKEN). The owner runs it; see docs/RELEASE_2027-01-04_SERVER_TIME.md:
    python scripts/clear_roster.py                                  # dry run: lists, changes nothing, writes nothing
    python scripts/clear_roster.py --apply --expect-characters N    # zip, verify, delete
    ... --out ~/somewhere                                           # where the zip goes (default: here)

Keep the zip outside the repository (e.g. the staff drive). Before --apply,
check last night's Turso dump exists (docs/RUN_LOCAL_FROM_BACKUP.md): it and
the zip are the only copies. There is no restore script; see the zip's README.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import zipfile
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import Flask  # noqa: E402
from sqlalchemy import delete, func, inspect, or_, select  # noqa: E402
from sqlalchemy.pool import NullPool  # noqa: E402

from app.date_utils import parse_date_added  # noqa: E402
from app.db import (  # noqa: E402
    Coterie, CoterieAdvantage, CoterieInvitation, CoterieMember, CharacterDraft, DbBoon,
    DbCharacter, DbCharacterBackground, DbCharacterBackgroundBlank, DbContactMessage,
    DbContactParticipant, DbContactThread, DbLedgerEntry, DbSpendRequest, DbWishListItem,
    DbXPClaim, SceneRequest, db,
)
from app.name_match import assign_names, name_key  # noqa: E402

# Children before parents: foreign keys point from each table to the ones after it.
#   spend_requests -> coteries, character_backgrounds
#   character_backgrounds -> coteries; blanks -> character_backgrounds
#   coterie_* -> coteries and characters; boons, scene_requests, contact_* -> characters
#   character_drafts -> characters
DELETE_ORDER = [
    DbCharacterBackgroundBlank,
    DbSpendRequest,
    DbCharacterBackground,
    DbWishListItem,
    DbLedgerEntry,
    DbXPClaim,
    CoterieMember,
    CoterieInvitation,
    CoterieAdvantage,
    Coterie,
    DbBoon,
    SceneRequest,
    DbContactMessage,
    DbContactParticipant,
    DbContactThread,
    CharacterDraft,
    DbCharacter,
]
DELETE_TABLES = [m.__tablename__ for m in DELETE_ORDER]

# Tables keyed by character NAME, not id: where orphans can exist.
NAME_KEYED = {
    'xp_claims': 'character_name',
    'spend_requests': 'character_name',
    'ledger_entries': 'character_name',
    'character_backgrounds': 'character_name',
    'wish_list_items': 'character_name',
}

# Kept by the owner's ruling (#623). character_drafts is split by row, see _draft_is_deleted.
KEPT_BY_RULING = [
    'play_periods', 'app_settings', 'cc_restrictions', 'audit_log', 'wiki_pages',
    'plots', 'plot_scenes', 'plot_scene_plots', 'plot_scene_participants',
    'discord_post_counts', 'discord_member_events', 'discord_display_names',
]

# On neither list: left alone and reported, each with what to ask the owner.
NOT_ON_EITHER_LIST = {
    'rumors': 'Rumors hold only the requester\'s character NAME as text (no foreign key), so '
              'nothing breaks. Pending ones would still post to #rumors if approved. '
              'Recommend: keep; staff reject any pending old-game rumors.',
    'retirement_automation_jobs': 'Queue rows the bot works from their own columns (name, cubby channel id), '
                                  'never from the characters table, so deleting characters does not break them. '
                                  'Recommend: keep, and finish or resolve pending ones before go-live. '
                                  'A new character reusing a retired name would pick up an unsynced job '
                                  'for that name (enqueue_retirement_job), so pending ones matter.',
    'notion_sync_events': 'Wiki sync history. Recommend: keep.',
    'sheets_sync_errors': 'Sheets mirror error log. Recommend: keep.',
    'app_log_entries': 'Bot and web warn/error log. Recommend: keep.',
    'reminder_preferences': 'Keyed by Discord id, not character. Recommend: keep.',
    'wiki_sync_blocks': 'Wiki slugs the sync must not recreate. Recommend: keep.',
}

NEW_CHARACTER_DAYS = 14
_CHUNK = 400


class Refused(Exception):
    """A check failed; nothing was deleted."""


class CommitUnknown(Exception):
    """The COMMIT itself failed. On Turso a reply can be lost after the write landed."""


# ── opening the database (and nothing else) ────────────────────────────────

def _database_settings(environ=None) -> tuple[str, str, str]:
    """(SQLAlchemy URI, Turso URL or '', Turso token), read the way config.py reads them."""
    environ = os.environ if environ is None else environ
    raw = environ.get('DATABASE_URL', 'sqlite:///data/db.sqlite')
    token = environ.get('TURSO_AUTH_TOKEN', '')
    if raw.startswith('libsql'):
        return 'sqlite+pysqlite:///:memory:', raw.replace('libsql+https://', 'https://').replace('libsql://', 'https://'), token
    if raw.startswith('sqlite:///') and not raw.startswith('sqlite:////'):
        raw = 'sqlite:///' + os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                          raw[len('sqlite:///'):])
    return raw, '', token


def migration_head() -> str | None:
    from alembic.config import Config as AlembicConfig
    from alembic.script import ScriptDirectory
    cfg = AlembicConfig()
    cfg.set_main_option('script_location', os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                                        'migrations'))
    return ScriptDirectory.from_config(cfg).get_current_head()


def check_schema() -> None:
    """Refuse unless the schema is the one this code expects. Never creates or changes anything."""
    from alembic.migration import MigrationContext
    problems = []
    with db.engine.connect() as conn:
        insp = inspect(conn)
        for table in db.metadata.sorted_tables:
            if not insp.has_table(table.name):
                problems.append(f'table {table.name} is missing')
                continue
            have = {c['name'] for c in insp.get_columns(table.name)}
            missing = sorted(c.name for c in table.columns if c.name not in have)
            if missing:
                problems.append(f'table {table.name} lacks column(s) {", ".join(missing)}')
        current = MigrationContext.configure(conn).get_current_revision()
    head = migration_head()
    if current != head:
        problems.append(f'the database is at migration {current or "(none)"}, this code expects {head}')
    if problems:
        raise Refused(
            'the database schema is not the one this script expects, and the script never creates or '
            'changes a schema: ' + '; '.join(problems) + '. Deploy the current web version first (it '
            'applies migrations when it starts), then run this again.')


def open_database(read_only: bool = True, environ=None) -> Flask:
    """A bare Flask app holding only the database. No create_all, no migrations, no Sheets.

    SQLite is opened with mode=ro (dry run) or mode=rw (apply), which never create a
    missing file. Turso is reached through the same HTTP adapter the app uses.
    """
    from sqlalchemy.engine import make_url
    uri, turso_url, token = _database_settings(environ)
    app = Flask('clear_roster')
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    app.config['TURSO_CONNECT_URL'] = turso_url
    if turso_url:
        from app.turso_http import connect as turso_connect
        app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {
            'creator': lambda: turso_connect(turso_url, auth_token=token), 'poolclass': NullPool}
    else:
        url = make_url(uri)
        if url.drivername.startswith('sqlite') and url.database not in (None, '', ':memory:'):
            if not os.path.isfile(url.database):
                raise Refused(f'there is no database file at {url.database}; this script never creates one. '
                              'Check DATABASE_URL.')
            from urllib.parse import quote
            uri = f'sqlite:///file:{quote(url.database)}?mode={"ro" if read_only else "rw"}&uri=true'
    app.config['SQLALCHEMY_DATABASE_URI'] = uri
    db.init_app(app)
    return app


# ── reading ────────────────────────────────────────────────────────────────

def _draft_is_deleted(table):
    return or_(table.c.status == 'approved', table.c.roster_character_id.isnot(None))


def _fetch(model, where=None) -> list[dict]:
    """Rows as dicts, straight from the database (Core, so no ORM cache can be stale)."""
    table = model.__table__
    stmt = select(table).order_by(*table.primary_key.columns)
    if where is not None:
        stmt = stmt.where(where)
    return [dict(r._mapping) for r in db.session.execute(stmt)]


def _count(table, where=None) -> int:
    stmt = select(func.count()).select_from(table)
    if where is not None:
        stmt = stmt.where(where)
    return db.session.execute(stmt).scalar_one()


def _canon(rows) -> str:
    """One comparable text for a list of rows, whichever side (live or zip) it came from."""
    return json.dumps(json.loads(json.dumps(rows, default=str)), sort_keys=True)


def build_plan() -> dict:
    """Read everything the script reports on and everything it would delete."""
    rows = {}
    for model in DELETE_ORDER:
        where = _draft_is_deleted(model.__table__) if model is CharacterDraft else None
        rows[model.__tablename__] = _fetch(model, where)
    roster = rows['characters']
    roster_names = [c['character_name'] for c in roster]
    keys = {name_key(n) for n in roster_names}

    def classify(stored: str) -> str:
        if name_key(stored) not in keys:
            return 'orphan'
        return 'roster' if stored in owned else 'ambiguous'

    split = {}
    verdict = {}
    for table, column in NAME_KEYED.items():
        stored_names = {r[column] for r in rows[table]}
        # The application's own rule (name_match.assign_names): a spelling belongs to a character
        # only if that character is the one with its folded key, or is exactly that spelling. A
        # folded key shared by two characters ('Éva', 'éva') leaves any other spelling ('ÉVA')
        # belonging to neither: ambiguous.
        owned = {s for names in assign_names(roster_names, stored_names).values() for s in names}
        verdict[table] = {n: classify(n) for n in stored_names}
        counts = {'roster': 0, 'ambiguous': 0, 'orphan': 0}
        for r in rows[table]:
            counts[verdict[table][r[column]]] += 1
        split[table] = {**counts,
                        'orphan_names': sorted(n for n, v in verdict[table].items() if v == 'orphan'),
                        'ambiguous_names': sorted(n for n, v in verdict[table].items() if v == 'ambiguous')}
    bg_name = {b['id']: b['character_name'] for b in rows['character_backgrounds']}
    blank_counts = {'roster': 0, 'ambiguous': 0, 'orphan': 0}
    for b in rows['character_background_blanks']:
        name = bg_name.get(b['character_background_id'])
        blank_counts['orphan' if name is None else verdict['character_backgrounds'][name]] += 1
    split['character_background_blanks'] = {**blank_counts, 'orphan_names': [], 'ambiguous_names': []}

    draft_table = CharacterDraft.__table__
    left_alone = {}
    for table in db.metadata.sorted_tables:
        if table.name in DELETE_TABLES and table.name != 'character_drafts':
            continue
        if table.name == 'character_drafts':
            left_alone[table.name] = _count(table, ~_draft_is_deleted(draft_table))
        else:
            left_alone[table.name] = _count(table)

    pending_jobs = 0
    if 'retirement_automation_jobs' in db.metadata.tables:
        jobs = db.metadata.tables['retirement_automation_jobs']
        pending_jobs = _count(jobs, or_(jobs.c.discord_completed_at.is_(None), jobs.c.wiki_synced_at.is_(None)))

    linked_unapproved = [d for d in rows['character_drafts'] if d['status'] != 'approved']
    spc_ids = {d['roster_character_id'] for d in rows['character_drafts'] if d['is_spc']}
    return {
        'rows': rows,
        'split': split,
        'left_alone': left_alone,
        'pending_retirement_jobs': pending_jobs,
        'linked_unapproved_drafts': linked_unapproved,
        'spc_ids': spc_ids,
        'characters': len(roster),
    }


def _same(a: dict, b: dict) -> list[str]:
    """Names of the tables whose rows differ between two row maps."""
    return [t for t in DELETE_TABLES if _canon(a.get(t, [])) != _canon(b.get(t, []))]


# ── reporting ──────────────────────────────────────────────────────────────

def _target(app) -> str:
    turso = app.config.get('TURSO_CONNECT_URL', '')
    if turso:
        return f'Turso {urlparse(turso).hostname or "(unparsed host)"}'
    uri = str(app.config.get('SQLALCHEMY_DATABASE_URI', ''))
    return 'SQLite ' + (uri.split('///', 1)[1] if uri.startswith('sqlite:///') else '(in memory or other)')


def _flags(char: dict, spc_ids: set, today: date) -> list[str]:
    flags = []
    if char['id'] in spc_ids:
        flags.append('SPC')
    elif not (char.get('player_discord') or '').strip():
        flags.append('SPC? (no player linked)')
    added = parse_date_added(char.get('date_added') or '')
    if added is None:
        flags.append('no date')
    elif today - added <= timedelta(days=NEW_CHARACTER_DAYS):
        flags.append(f'NEW (added {char["date_added"]})')
    return flags


def report(plan: dict, app, today: date | None = None) -> None:
    today = today or datetime.now(timezone.utc).date()
    roster = sorted(plan['rows']['characters'], key=lambda c: name_key(c['character_name']))
    print(f'Target database: {_target(app)}')
    print()
    print(f'CHARACTERS TO DELETE: {len(roster)} (every status)')
    print(f'  {"name":<34} {"status":<10} {"active":<7} {"type":<5} {"created":<20} flags')
    for c in roster:
        kind = 'SPC' if c['id'] in plan['spc_ids'] else 'PC'
        flags = _flags(c, plan['spc_ids'], today)
        print(f'  {c["character_name"][:34]:<34} {(c["status"] or ""):<10} {str(bool(c["active"])):<7} '
              f'{kind:<5} {(c["date_added"] or "")[:20]:<20} {"; ".join(flags)}')
    by_status = {}
    for c in roster:
        by_status[c['status'] or '(blank)'] = by_status.get(c['status'] or '(blank)', 0) + 1
    print('  by status: ' + (', '.join(f'{k} {v}' for k, v in sorted(by_status.items())) or 'none'))
    flagged = [c['character_name'] for c in roster if _flags(c, plan['spc_ids'], today)]
    if flagged:
        print(f'  FLAGGED ({len(flagged)}): look at the SPC and NEW ones before applying: ' + ', '.join(flagged))
    print()
    print('ROWS TO DELETE (all are written to the zip first):')
    print(f'  {"table":<32} {"rows":>6}   a character\'s / AMBIGUOUS / ORPHANED')
    for table in DELETE_TABLES:
        n = len(plan['rows'][table])
        s = plan['split'].get(table)
        extra = f'{s["roster"]} / {s["ambiguous"]} / {s["orphan"]}' if s else ''
        print(f'  {table:<32} {n:>6}   {extra}')
        for label, key in (('orphan', 'orphan_names'), ('ambiguous', 'ambiguous_names')):
            if s and s[key]:
                shown = ', '.join(s[key][:8]) + (' ...' if len(s[key]) > 8 else '')
                print(f'  {"":<32} {"":>6}   {label} names: {shown}')
    print('  ORPHANED: the name matches no character (left by one deleted earlier). AMBIGUOUS: the name matches '
          'several characters that differ only by capitals, so by the app\'s rule it is nobody\'s. Both are deleted '
          'too, since every character is.')
    if plan['linked_unapproved_drafts']:
        print()
        print(f'  DEVIATION FROM "KEEP EVERY UNAPPROVED DRAFT": {len(plan["linked_unapproved_drafts"])} unapproved '
              'draft(s) linked to a roster character will be deleted because they cannot outlive it '
              '(the link is a foreign key to the character):')
        for d in plan['linked_unapproved_drafts'][:20]:
            print(f'    {d["id"]}  {d["status"]:<18} {d["character_name"] or ""}')
    print()
    print('KEPT BY THE OWNER\'S RULING (not touched):')
    for table in KEPT_BY_RULING + ['character_drafts']:
        if table in plan['left_alone']:
            note = '  (every draft not approved and not linked to a roster character)' if table == 'character_drafts' else ''
            print(f'  {table:<32} {plan["left_alone"][table]:>6}{note}')
    print()
    print('ON NEITHER LIST (left alone; the owner is to decide):')
    for table, count in sorted(plan['left_alone'].items()):
        if table in KEPT_BY_RULING or table == 'character_drafts':
            continue
        note = NOT_ON_EITHER_LIST.get(table, 'New table, not classified in this script. Left alone.')
        print(f'  {table:<32} {count:>6}   {note}')
    if plan['pending_retirement_jobs']:
        print()
        print(f'  NOTE: {plan["pending_retirement_jobs"]} retirement job(s) are still pending (Discord or wiki '
              'step not done). They are kept and still run.')


# ── the zip ────────────────────────────────────────────────────────────────

def write_zip(plan: dict, out_dir: str, stamp: str, dialect: str) -> str:
    path = os.path.abspath(os.path.join(out_dir, f'clear-roster-{stamp}.zip'))
    manifest = {
        'archived_at': stamp,
        'issue': 623,
        'database': dialect,
        'characters': plan['characters'],
        'deleted': {t: len(plan['rows'][t]) for t in DELETE_TABLES},
        'orphans': {t: s['orphan'] for t, s in plan['split'].items()},
        'untouched': dict(sorted(plan['left_alone'].items())),
    }
    readme = (
        f'Archived {stamp} before clearing the roster for go-live (#623).\n'
        f'{plan["characters"]} characters and the rows listed in manifest.json "deleted" were removed.\n'
        'Each <table>.json is a list of that table\'s deleted rows, every column. "untouched" in the\n'
        'manifest is the row count of every table the script did not change.\n\n'
        'To restore: the last night\'s Turso dump (docs/RUN_LOCAL_FROM_BACKUP.md) is the whole database; this\n'
        'zip is the exact rows removed. There is no restore script: re-insert the JSON rows by hand, parents\n'
        'before children (characters, coteries, character_backgrounds first). Dates and times are text.\n'
    )
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as zf:
        zf.writestr('manifest.json', json.dumps(manifest, indent=2, default=str))
        zf.writestr('README.txt', readme)
        for table in DELETE_TABLES:
            zf.writestr(f'{table}.json', json.dumps(plan['rows'][table], indent=2, default=str))
    return path


def verify_zip(path: str, plan: dict) -> dict:
    """Read the zip back from disk and compare it with the rows. Returns what the zip holds."""
    held = {}
    try:
        with zipfile.ZipFile(path) as zf:
            bad = zf.testzip()
            if bad:
                raise Refused(f'zip check failed on {bad}')
            names = set(zf.namelist())
            for needed in ['manifest.json', 'README.txt'] + [f'{t}.json' for t in DELETE_TABLES]:
                if needed not in names:
                    raise Refused(f'zip is missing {needed}')
            manifest = json.loads(zf.read('manifest.json'))
            for table in DELETE_TABLES:
                held[table] = json.loads(zf.read(f'{table}.json'))
                if len(held[table]) != manifest['deleted'].get(table):
                    raise Refused(f'zip manifest count for {table} disagrees with its rows')
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as exc:
        raise Refused(f'zip could not be read back: {exc}') from exc
    differ = _same(plan['rows'], held)
    if differ:
        raise Refused('zip does not match the rows it was made from: ' + ', '.join(differ))
    return held


# ── deleting ───────────────────────────────────────────────────────────────

def _take_write_lock() -> None:
    """A write that matches nothing, first, so the lock is held before anything is read for real.

    On Turso the adapter opens BEGIN IMMEDIATE with the first write; on SQLite
    the first DML takes the write lock. Another writer waits or fails; none can
    slip in between the comparison below and the commit.
    """
    table = DbCharacter.__table__
    db.session.execute(delete(table).where(table.c.id.is_(None)))


def _delete_ids(model, ids: list) -> int:
    table = model.__table__
    done = 0
    for i in range(0, len(ids), _CHUNK):
        done += db.session.execute(delete(table).where(table.c.id.in_(ids[i:i + _CHUNK]))).rowcount
    return done


def _rollback_quietly() -> None:
    """Best-effort rollback: a failure here must never replace the error being reported."""
    try:
        db.session.rollback()
    except Exception:  # noqa: BLE001
        pass


def apply_deletes(held: dict, expect: int) -> dict:
    """Under the write lock: re-read, require an exact match with the zip, delete, commit once."""
    _rollback_quietly()
    try:
        _take_write_lock()
        live = build_plan()
        if live['characters'] != expect:
            raise Refused(f'the roster has {live["characters"]} characters now, not {expect}. Nothing deleted.')
        differ = _same(live['rows'], held)
        if differ:
            raise Refused('rows changed since the zip was written (' + ', '.join(differ) +
                          '). Nothing deleted; run it again.')
        before = dict(live['left_alone'])
        deleted = {}
        for model in DELETE_ORDER:
            table = model.__tablename__
            ids = [r['id'] for r in held[table]]
            n = _delete_ids(model, ids)
            if n != len(ids):
                raise Refused(f'{table}: deleted {n} rows, expected {len(ids)}. Rolled back.')
            deleted[table] = n
        for model in DELETE_ORDER:
            left = _fetch(model, _draft_is_deleted(model.__table__) if model is CharacterDraft else None)
            if left:
                raise Refused(f'{model.__tablename__} still has {len(left)} rows to delete. Rolled back.')
        after = build_plan()['left_alone']
        if after != before:
            raise Refused('a table that should be left alone changed. Rolled back.')
    except BaseException:
        _rollback_quietly()
        raise
    try:
        db.session.commit()
    except Exception as exc:  # noqa: BLE001
        # The COMMIT may have landed (a lost Turso reply). Whatever the clean-up does, the result is UNKNOWN.
        _rollback_quietly()
        raise CommitUnknown(f'{type(exc).__name__}: {exc}') from exc
    return deleted


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='Clear every character from the roster (#623).')
    parser.add_argument('--apply', action='store_true', help='write the zip, then delete (default: dry run)')
    parser.add_argument('--expect-characters', type=int, metavar='N',
                        help='the character count the dry run showed; --apply refuses if it differs')
    parser.add_argument('--out', default='.', help='directory for the zip (default: here)')
    args = parser.parse_args(argv)
    if args.apply and args.expect_characters is None:
        parser.error('--apply needs --expect-characters N (the count the dry run showed)')

    try:
        app = open_database(read_only=not args.apply)
        with app.app_context():
            check_schema()
    except Refused as exc:
        print(f'REFUSED: {exc} Nothing was changed.')
        return 1
    with app.app_context():
        plan = build_plan()
        report(plan, app)
        total = sum(len(v) for v in plan['rows'].values())
        if not args.apply:
            print()
            if args.expect_characters is not None and args.expect_characters != plan['characters']:
                print(f'--expect-characters {args.expect_characters} does not match the {plan["characters"]} '
                      'characters above: --apply would refuse.')
            print('Dry run: nothing deleted, no file written. To delete: re-run with '
                  f'--apply --expect-characters {plan["characters"]}')
            return 0
        print()
        if plan['characters'] != args.expect_characters:
            print(f'REFUSED: the roster has {plan["characters"]} characters, not {args.expect_characters}. '
                  'Nothing deleted, no file written.')
            return 1
        if total == 0:
            print('Nothing to delete: the roster and its rows are already clear.')
            return 0
        stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
        try:
            path = write_zip(plan, args.out, stamp, db.engine.dialect.name)
            print(f'Wrote {path}')
            held = verify_zip(path, plan)
            print('Read the zip back: every row matches. Deleting...')
            deleted = apply_deletes(held, args.expect_characters)
        except Refused as exc:
            print(f'REFUSED: {exc}')
            return 1
        except CommitUnknown as exc:
            print(f'The final COMMIT failed ({exc}). The result is UNKNOWN: it may or may not have been saved. '
                  f'Run the dry run again to see what is left. The zip is {path}.')
            return 1
        except Exception as exc:  # noqa: BLE001 - any failure: apply_deletes rolled back
            print(f'FAILED, nothing deleted (rolled back): {type(exc).__name__}: {exc}')
            return 1
        print('Deleted (all in one transaction):')
        for table in DELETE_TABLES:
            print(f'  {table:<32} {deleted[table]:>6}')
        print(f'Keep the zip: {path}')
        return 0


if __name__ == '__main__':
    from dotenv import load_dotenv
    load_dotenv()   # the same .env the app reads (DATABASE_URL, TURSO_AUTH_TOKEN)
    sys.exit(main())
