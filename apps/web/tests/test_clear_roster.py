"""scripts/clear_roster.py (#623): clear the roster for go-live, zip first, one transaction.

Every test runs on scratch databases only: a SQLite file, and the fake Turso HTTP
server (tests/fake_turso.py) behind the real Turso adapter. Foreign keys are ON in
both (production SQLite leaves the pragma off, so the delete order is what keeps
the real run safe; here the database enforces it).
"""

import importlib.util
import json
import sqlite3
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import pytest
from flask import Flask
from sqlalchemy import event, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DatabaseError
from sqlalchemy.pool import NullPool

from app.db import (
    AppLogEntry, AppSetting, CcRestriction, CharacterDraft, Coterie, CoterieAdvantage,
    CoterieInvitation, CoterieMember, DbAuditLog, DbBoon, DbCharacter, DbCharacterBackground,
    DbCharacterBackgroundBlank, DbContactMessage, DbContactParticipant, DbContactThread,
    DbHavenPin, DbLedgerEntry, DbPlayPeriod, DbReminderPreference, DbSheetsSyncError, DbSpendRequest,
    DbWishListItem, DbXPClaim, DiscordDisplayName, DiscordMemberEvent, DiscordPostCount, Plot,
    PlotScene, PlotScenePlot, PlotSceneParticipant, RetirementAutomationJob, Rumor, SceneRequest,
    WikiPage, WikiSyncBlock, WikiSyncEvent, db,
)
from tests.fake_turso import FakeTurso

_SCRIPT = Path(__file__).resolve().parents[1] / 'scripts' / 'clear_roster.py'


def _load():
    spec = importlib.util.spec_from_file_location('clear_roster', _SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _seed():
    """A roster of five, with one of everything in scope, orphans, and one of everything kept."""
    today = datetime.now(timezone.utc).strftime('%Y-%m-%d')
    alpha = DbCharacter(character_name='Alpha', status='active', active=True, player_discord='111',
                        date_added='20200101 12:00:00')
    beta = DbCharacter(character_name='Beta', status='retired', active=False, player_discord='222',
                       date_added='20200102 12:00:00')
    gamma = DbCharacter(character_name='Gamma', status='active', active=True, player_discord='',
                        date_added='20200103 12:00:00')
    eva = DbCharacter(character_name='Éva', status='active', active=True, player_discord='333',
                      date_added='20200104 12:00:00')
    newbie = DbCharacter(character_name='Newbie', status='active', active=True, player_discord='444',
                         date_added=today)
    db.session.add_all([alpha, beta, gamma, eva, newbie])
    db.session.commit()
    # Private atlas pins (#497): one on an active character, one kept on a retired one. Rows
    # are inserted straight in because only the clearing is under test here.
    db.session.add_all([
        DbHavenPin(character_id=alpha.id, lat=36.16, lng=-86.78, label='Alpha haven'),
        DbHavenPin(character_id=beta.id, lat=36.17, lng=-86.77, label='Beta haven'),
    ])
    db.session.commit()

    cot = Coterie(name='The Accord', slug='the-accord')
    empty_cot = Coterie(name='Nobody', slug='nobody')
    db.session.add_all([cot, empty_cot])
    db.session.commit()
    bg = DbCharacterBackground(character_name='Alpha', background_key='mawla', background_name='Mawla',
                               dots_total=3, donated_coterie_id=cot.id)
    ghost_bg = DbCharacterBackground(character_name='Ghost', background_key='herd', background_name='Herd',
                                     dots_total=2)
    db.session.add_all([bg, ghost_bg])
    db.session.commit()
    db.session.add_all([
        DbCharacterBackgroundBlank(character_background_id=bg.id, dots=1, release_night_number=5),
        DbCharacterBackgroundBlank(character_background_id=ghost_bg.id, dots=1, release_night_number=5),
        DbXPClaim(character_name='Alpha', play_period='Night 1', xp_claimed=2, status='Approved'),
        DbXPClaim(character_name='Alpha', play_period='Night 2', xp_claimed=2, status='Pending'),
        DbXPClaim(character_name='Beta', play_period='Night 1', xp_claimed=2, status='Approved'),
        DbXPClaim(character_name='ÉVA', play_period='Night 1', xp_claimed=2, status='Approved'),
        DbXPClaim(character_name='Ghost', play_period='Night 1', xp_claimed=2, status='Approved'),
        DbSpendRequest(character_name='Alpha', spend_category='Skill', trait_name='Brawl', status='Approved',
                       xp_cost=3, coterie_id=cot.id, purchased_background_id=bg.id),
        DbSpendRequest(character_name='Ghost', spend_category='Skill', trait_name='Melee', status='Pending',
                       xp_cost=3),
        DbLedgerEntry(character_name='Alpha', awarded=5),
        DbLedgerEntry(character_name='Ghost', awarded=5),
        DbWishListItem(character_name='Alpha', spend_category='Skill', trait_name='Brawl'),
        DbWishListItem(character_name='Ghost', spend_category='Skill', trait_name='Melee'),
        CoterieMember(coterie_id=cot.id, roster_character_id=alpha.id),
        CoterieMember(coterie_id=cot.id, roster_character_id=beta.id),
        CoterieInvitation(coterie_id=cot.id, roster_character_id=gamma.id),
        CoterieAdvantage(coterie_id=cot.id, name='Haven'),
        DbBoon(creditor_character_id=alpha.id, debtor_character_id=beta.id, tier='minor'),
        SceneRequest(requester_character_id=alpha.id, spc_name='Prince'),
    ])
    thread = DbContactThread()
    db.session.add(thread)
    db.session.commit()
    db.session.add_all([
        DbContactParticipant(thread_id=thread.id, character_id=alpha.id),
        DbContactParticipant(thread_id=thread.id, character_id=beta.id),
        DbContactMessage(thread_id=thread.id, sender_character_id=alpha.id, body='hi'),
        DbContactMessage(thread_id=thread.id, sender_character_id=beta.id, body='hello'),
    ])
    # Drafts: five that stay; eight that go (approved, or linked: three keep-list ones need the operator's choice).
    drafts = [
        ('draft', None, False), ('submitted', None, False), ('revision_requested', None, False),
        ('denied', None, False), ('superseded', None, False),
        ('approved', alpha.id, False), ('approved', gamma.id, True), ('approved', None, False),
        ('sheet_review', alpha.id, False), ('draft', beta.id, False), ('submitted', gamma.id, False),
    ]
    for status, roster_id, is_spc in drafts:
        db.session.add(CharacterDraft(player_discord_id='111', character_name=f'D-{status}', status=status,
                                      roster_character_id=roster_id, is_spc=is_spc))
    # Not on the keep list, linked to a roster character: deleted under either choice, no choice needed.
    for status, roster_id in (('denied', gamma.id), ('superseded', beta.id)):
        db.session.add(CharacterDraft(player_discord_id='111', character_name=f'D-{status}-linked', status=status,
                                      roster_character_id=roster_id))
    # Kept by the owner's ruling.
    scene = PlotScene(channel_id='c1')
    plot = Plot(role_id='r1', name='P')
    db.session.add_all([scene, plot])
    db.session.commit()
    db.session.add_all([
        DbPlayPeriod(period_label='Night 1', night_number=1),
        DbPlayPeriod(period_label='Night 2', night_number=2),
        AppSetting(key='K', value='v'),
        CcRestriction(component_type='loresheet', component_id='x'),
        DbAuditLog(timestamp='20261229', staff_user='s', action_type='add_character', target_character='Alpha'),
        WikiPage(slug='alpha', title='Alpha'),
        PlotScenePlot(scene_id=scene.id, plot_id=plot.id),
        PlotSceneParticipant(scene_id=scene.id, discord_id='111'),
        DiscordPostCount(discord_id='111', date='2026-12-01', category='ic', count=4),
        DiscordMemberEvent(discord_id='111', event_type='join', date='2026-12-01'),
        DiscordDisplayName(discord_id='111', display_name='A'),
        # On neither list.
        Rumor(discovery='Streets', rumor_text='x', requester_character_name='Alpha', status='pending'),
        RetirementAutomationJob(character_name='Beta'),
        WikiSyncEvent(ts='t', source='manual', status='success'),
        DbSheetsSyncError(operation='x'),
        AppLogEntry(ts='t', source='web', level='warn'),
        DbReminderPreference(discord_id='111'),
        WikiSyncBlock(slug='gone'),
    ])
    db.session.commit()


class World:
    def __init__(self, script, app, db_path, tmp_path, fake=None):
        self.script, self.app, self.db_path, self.tmp_path, self.fake = script, app, str(db_path), tmp_path, fake

    def run(self, *argv, linked='delete'):
        """main() with the zip in tmp_path. For --apply the choice about linked keep-list drafts
        is 'delete' unless a test says otherwise (linked=None: not given)."""
        if '--apply' in argv and linked and '--linked-drafts' not in argv:
            argv = (*argv, '--linked-drafts', linked)
        return self.script.main(['--out', str(self.tmp_path), *argv])

    def zips(self):
        return sorted(self.tmp_path.glob('clear-roster-*.zip'))

    def raw(self, sql, params=()):
        """Another writer, on a connection of its own, committed at once."""
        conn = sqlite3.connect(self.db_path, isolation_level=None, timeout=5)
        try:
            conn.execute('PRAGMA foreign_keys=ON')
            conn.execute(sql, params)
        finally:
            conn.close()

    def foreign_keys(self, on: bool):
        """Turn foreign-key enforcement on or off for the script's next connections (production has it off)."""
        if self.fake:
            self.fake.foreign_keys = on
        elif not on and event.contains(Engine, 'connect', self.fk_listener):
            event.remove(Engine, 'connect', self.fk_listener)

    def state(self):
        """Every table's rows, exactly, for before/after comparison."""
        with self.app.app_context():
            return {t.name: self.script._canon([dict(r._mapping) for r in db.session.execute(select(t))])
                    for t in db.metadata.sorted_tables}

    def count(self, table):
        with self.app.app_context():
            return len(json.loads(self.state()[table]))


@pytest.fixture(params=['sqlite', 'turso'])
def world(request, tmp_path, monkeypatch):
    """A seeded scratch database, reached the way the script reaches it: through DATABASE_URL.

    The script opens its own connection (open_database); nothing here replaces it. The test's
    own Flask app only seeds and inspects the same database.
    """
    script = _load()
    app = Flask(__name__)
    fake = None
    fk_listener = None
    if request.param == 'turso':
        fake = FakeTurso(tmp_path / 'turso.sqlite')
        fake.foreign_keys = True
        fake.install(monkeypatch)
        db_path = fake.path
        monkeypatch.setenv('DATABASE_URL', 'libsql+https://fake.turso')
        monkeypatch.setenv('TURSO_AUTH_TOKEN', 't')
        app.config.update(SQLALCHEMY_DATABASE_URI='sqlite+pysqlite:///:memory:',
                          SQLALCHEMY_ENGINE_OPTIONS={'creator': fake.connect, 'poolclass': NullPool})
    else:
        db_path = tmp_path / 't.db'
        monkeypatch.setenv('DATABASE_URL', f'sqlite:///{db_path}')
        app.config.update(SQLALCHEMY_DATABASE_URI=f'sqlite:///{db_path}')

        def foreign_keys_on(conn, _record):
            if isinstance(conn, sqlite3.Connection):
                conn.execute('PRAGMA foreign_keys=ON')

        event.listen(Engine, 'connect', foreign_keys_on)
        request.addfinalizer(lambda: event.contains(Engine, 'connect', foreign_keys_on)
                             and event.remove(Engine, 'connect', foreign_keys_on))
        fk_listener = foreign_keys_on
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    db.init_app(app)
    with app.app_context():
        db.create_all()
        _seed()
        _stamp_head(script)
        db.session.remove()
    if fake is not None:
        fake.calls.clear()   # only what the script sends is of interest
    w = World(script, app, db_path, tmp_path, fake)
    w.fk_listener = fk_listener
    return w


def _stamp_head(script):
    """What the web app's startup does to a database: record the migration it is at."""
    db.session.execute(text('CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL PRIMARY KEY)'))
    db.session.execute(text('INSERT INTO alembic_version VALUES (:v)'), {'v': script.migration_head()})
    db.session.commit()


CLEARED = [
    'haven_pins', 'character_background_blanks', 'spend_requests', 'character_backgrounds', 'wish_list_items',
    'ledger_entries', 'xp_claims', 'coterie_members', 'coterie_invitations', 'coterie_advantages',
    'coteries', 'boons', 'scene_requests', 'contact_messages', 'contact_participants',
    'contact_threads', 'characters',
]
KEPT_DRAFT_STATUSES = ['denied', 'draft', 'revision_requested', 'submitted', 'superseded']


def _drafts(world):
    with world.app.app_context():
        return sorted(d.status for d in CharacterDraft.query.all())


# ── the dry run ──────────────────────────────────────────────────────────────

def test_the_dry_run_lists_everything_and_changes_nothing(world, capsys):
    before = world.state()
    assert world.run() == 0
    out = capsys.readouterr().out
    assert world.state() == before
    assert world.zips() == [], 'a dry run writes no file'
    if world.fake:
        assert all(q.lstrip().upper().startswith(('SELECT', 'PRAGMA')) for q in world.fake.sql_sent())
    assert 'CHARACTERS TO DELETE: 5' in out
    for name in ('Alpha', 'Beta', 'Gamma', 'Éva', 'Newbie'):
        assert name in out
    assert 'SPC' in out and 'NEW (added' in out
    assert 'FLAGGED' in out
    assert 'by status: active 4, retired 1' in out
    assert '--apply --expect-characters 5' in out


def test_the_dry_run_separates_orphans_from_roster_rows(world, capsys):
    world.run()
    out = capsys.readouterr().out
    claims = next(line for line in out.splitlines() if line.strip().startswith('xp_claims'))
    assert claims.split()[1] == '5' and claims.split()[-5:] == ['4', '/', '0', '/', '1'], claims   # ÉVA matches Éva
    assert 'orphan names: Ghost' in out
    with world.app.app_context():
        split = world.script.build_plan()['split']
    assert split['xp_claims'] == {'roster': 4, 'ambiguous': 0, 'orphan': 1, 'orphan_names': ['Ghost'],
                                  'ambiguous_names': []}
    assert split['character_background_blanks']['orphan'] == 1


def test_the_dry_run_reports_what_is_kept_and_what_is_on_neither_list(world, capsys):
    world.run()
    out = capsys.readouterr().out
    kept = out.split('KEPT BY THE OWNER')[1].split('ON NEITHER LIST')[0]
    for table in ('play_periods', 'audit_log', 'wiki_pages', 'plots', 'discord_post_counts', 'character_drafts'):
        assert table in kept
    neither = out.split('ON NEITHER LIST')[1]
    for table in ('rumors', 'retirement_automation_jobs', 'sheets_sync_errors', 'app_log_entries'):
        assert table in neither
    assert '1 retirement job(s) are still pending' in neither
    assert 'DECISION NEEDED: 3 draft(s) on the owner\'s keep list' in out
    assert '--linked-drafts delete   delete these drafts with the roster' in out
    assert '--linked-drafts detach   keep these drafts and clear their roster link' in out
    assert 'run ONE of these' in out
    assert f'python scripts/clear_roster.py --out {world.tmp_path} --apply --expect-characters 5 --linked-drafts delete' in out
    assert f'python scripts/clear_roster.py --out {world.tmp_path} --apply --expect-characters 5 --linked-drafts detach' in out
    assert '<' not in out.split('run ONE of these')[1] and '|' not in out.split('run ONE of these')[1]
    for status in ('sheet_review', 'draft', 'submitted'):
        assert f'D-{status}' in out


def test_a_wrong_count_on_a_dry_run_says_apply_would_refuse(world, capsys):
    assert world.run('--expect-characters', '9') == 0
    assert 'would refuse' in capsys.readouterr().out


# ── --apply ──────────────────────────────────────────────────────────────────

def test_apply_needs_the_expected_count(world, capsys):
    before = world.state()
    with pytest.raises(SystemExit) as exc:
        world.run('--apply')
    assert exc.value.code == 2
    assert world.state() == before and world.zips() == []


def test_a_wrong_count_is_refused_with_nothing_deleted_and_no_zip(world, capsys):
    before = world.state()
    assert world.run('--apply', '--expect-characters', '4') == 1
    assert 'REFUSED: the roster has 5 characters, not 4' in capsys.readouterr().out
    assert world.state() == before and world.zips() == []


def test_apply_deletes_every_table_in_scope_and_touches_no_other(world):
    before = world.state()
    assert world.run('--apply', '--expect-characters', '5') == 0
    after = world.state()
    for table in CLEARED:
        assert json.loads(after[table]) == [], table
    changed = {t for t in before if before[t] != after[t]}
    assert changed == set(CLEARED) | {'character_drafts'}
    assert _drafts(world) == KEPT_DRAFT_STATUSES
    if world.fake:
        sql = world.fake.sql_sent()
        assert sql.count('BEGIN IMMEDIATE') == 1 and sql.count('COMMIT') == 1, 'one transaction'
        lock = sql[sql.index('BEGIN IMMEDIATE') + 1]
        assert lock.startswith('DELETE FROM characters') and 'IS NULL' in lock, 'the lock is the first write'
        deletes = [q for q in sql[sql.index('BEGIN IMMEDIATE'):] if q.startswith('DELETE')]
        assert deletes[0] == lock and len(deletes) > 10


def test_unapproved_drafts_stay_and_approved_or_linked_ones_go(world):
    world.run('--apply', '--expect-characters', '5')
    assert _drafts(world) == KEPT_DRAFT_STATUSES
    with world.app.app_context():
        # the five that stayed are not linked to anything
        assert all(d.roster_character_id is None for d in CharacterDraft.query.all())


def test_the_zip_holds_every_deleted_row_and_lists_what_was_left_alone(world):
    with world.app.app_context():
        expected = {m.__tablename__: len(m.query.all()) for m in world.script.DELETE_ORDER
                    if m is not CharacterDraft}
    before = world.state()
    world.run('--apply', '--expect-characters', '5')
    [path] = world.zips()
    with zipfile.ZipFile(path) as zf:
        assert zf.testzip() is None
        manifest = json.loads(zf.read('manifest.json'))
        for table, n in expected.items():
            assert len(json.loads(zf.read(f'{table}.json'))) == n == manifest['deleted'][table]
        assert len(json.loads(zf.read('character_drafts.json'))) == 8 == manifest['deleted']['character_drafts']
        assert 'README.txt' in zf.namelist()
        # a row, whole: every column
        claim = next(r for r in json.loads(zf.read('xp_claims.json')) if r['character_name'] == 'Ghost')
        assert claim['xp_claimed'] == 2 and claim['status'] == 'Approved' and 'st_notes' in claim
    assert manifest['characters'] == 5
    untouched = manifest['untouched']
    assert untouched['rumors'] == 1 and untouched['retirement_automation_jobs'] == 1
    assert untouched['play_periods'] == 2 and untouched['character_drafts'] == 5
    assert 'xp_claims' not in untouched
    assert manifest['orphans']['xp_claims'] == 1
    # the manifest's untouched counts are what the database still holds afterwards
    after = world.state()
    for table, n in untouched.items():
        assert len(json.loads(after[table])) == n, table
        if table != 'character_drafts':
            assert after[table] == before[table], table


def test_a_new_character_with_a_deleted_name_starts_clean(world):
    world.run('--apply', '--expect-characters', '5')
    with world.app.app_context():
        for name in ('Alpha', 'Ghost', 'ÉVA'):
            db.session.add(DbCharacter(character_name=name, status='active', active=True))
        db.session.commit()
        from app.db_service import DBService
        from app.name_match import name_matches
        svc = DBService()
        for name in ('Alpha', 'Beta', 'Ghost', 'Éva'):
            for model in (DbXPClaim, DbSpendRequest, DbLedgerEntry, DbCharacterBackground, DbWishListItem):
                assert model.query.filter(name_matches(model.character_name, name)).count() == 0, (model, name)
        assert svc.get_character('Alpha') is not None
        assert DbCharacterBackgroundBlank.query.count() == 0


def test_running_it_twice_is_safe(world, capsys):
    world.run('--apply', '--expect-characters', '5')
    after_first = world.state()
    capsys.readouterr()
    assert world.run('--apply', '--expect-characters', '0') == 0
    assert 'Nothing to delete' in capsys.readouterr().out
    assert world.state() == after_first
    assert len(world.zips()) == 1, 'the second run writes no zip'
    assert world.run('--apply', '--expect-characters', '5') == 1, 'the old count is now wrong'
    assert world.state() == after_first


def test_only_orphans_left_are_deleted_by_a_run_with_zero_characters(world):
    """A roster already cleared by hand, orphans still behind: they go, and nothing else."""
    world.run('--apply', '--expect-characters', '5')
    with world.app.app_context():
        db.session.add(DbXPClaim(character_name='Ghost', xp_claimed=1))
        db.session.add(DbLedgerEntry(character_name='Ghost', awarded=1))
        db.session.commit()
    kept = {t: v for t, v in world.state().items() if t not in ('xp_claims', 'ledger_entries')}
    assert world.run('--apply', '--expect-characters', '0') == 0
    assert world.count('xp_claims') == 0 and world.count('ledger_entries') == 0
    assert {t: v for t, v in world.state().items() if t not in ('xp_claims', 'ledger_entries')} == kept


# ── the database really enforces order ───────────────────────────────────────

def test_foreign_keys_are_on_so_the_delete_order_is_what_makes_it_pass(world):
    with world.app.app_context():
        with pytest.raises(DatabaseError, match="FOREIGN KEY"):
            db.session.execute(DbCharacter.__table__.delete())
        db.session.rollback()
    assert world.count('characters') == 5


# ── refusals: the zip ────────────────────────────────────────────────────────

def _tamper(world, how):
    real = world.script.write_zip

    def write_and_damage(plan, out_dir, stamp, dialect):
        path = real(plan, out_dir, stamp, dialect)
        with zipfile.ZipFile(path) as zf:
            data = {n: zf.read(n) for n in zf.namelist()}
        if how == 'row dropped':
            rows = json.loads(data['xp_claims.json'])
            rows.pop()
            data['xp_claims.json'] = json.dumps(rows).encode()
        elif how == 'row dropped, manifest fixed':
            rows = json.loads(data['xp_claims.json'])
            rows.pop()
            data['xp_claims.json'] = json.dumps(rows).encode()
            manifest = json.loads(data['manifest.json'])
            manifest['deleted']['xp_claims'] -= 1
            data['manifest.json'] = json.dumps(manifest).encode()
        elif how == 'value changed':
            rows = json.loads(data['ledger_entries.json'])
            rows[0]['awarded'] = 999
            data['ledger_entries.json'] = json.dumps(rows).encode()
        elif how == 'table missing':
            del data['boons.json']
        if how == 'truncated':
            Path(path).write_bytes(Path(path).read_bytes()[:60])
        else:
            with zipfile.ZipFile(path, 'w') as zf:
                for name, blob in data.items():
                    zf.writestr(name, blob)
        return path

    world.script.write_zip = write_and_damage


@pytest.mark.parametrize('how', ['row dropped', 'row dropped, manifest fixed', 'value changed',
                                 'table missing', 'truncated'])
def test_a_zip_that_does_not_verify_refuses_and_deletes_nothing(world, capsys, how):
    _tamper(world, how)
    before = world.state()
    assert world.run('--apply', '--expect-characters', '5') == 1
    assert 'REFUSED' in capsys.readouterr().out
    assert world.state() == before


def test_a_zip_that_cannot_be_written_deletes_nothing(world, capsys, monkeypatch):
    monkeypatch.setattr(world.script, 'write_zip', lambda *a, **k: (_ for _ in ()).throw(OSError('disk full')))
    before = world.state()
    assert world.run('--apply', '--expect-characters', '5') == 1
    assert 'FAILED, nothing deleted' in capsys.readouterr().out
    assert world.state() == before


# ── refusals: a concurrent edit ──────────────────────────────────────────────

@pytest.mark.parametrize('sql', [
    "INSERT INTO characters (character_name, status, active) VALUES ('Late', 'active', 1)",
    "INSERT INTO xp_claims (character_name, xp_claimed) VALUES ('Alpha', 3)",
    "INSERT INTO xp_claims (character_name, xp_claimed) VALUES ('Nobody At All', 3)",
    "UPDATE xp_claims SET xp_claimed = 99 WHERE id = 1",
    "UPDATE characters SET notes = 'edited' WHERE character_name = 'Beta'",
    "DELETE FROM wish_list_items WHERE character_name = 'Ghost'",
    "UPDATE character_drafts SET status = 'approved' WHERE character_name = 'D-draft'",
], ids=['character added', 'claim added', 'orphan claim added', 'claim edited', 'character edited',
        'row removed', 'draft approved'])
def test_a_concurrent_edit_after_the_zip_is_refused_and_nothing_is_deleted(world, capsys, sql):
    real = world.script.verify_zip
    after_edit = {}

    def verify_then_someone_edits(path, plan):
        held = real(path, plan)
        world.raw(sql)
        after_edit.update(world.state())
        return held

    world.script.verify_zip = verify_then_someone_edits
    assert world.run('--apply', '--expect-characters', '5') == 1
    out = capsys.readouterr().out
    assert 'REFUSED' in out and 'Nothing deleted' in out
    assert len(world.zips()) == 1, 'the zip was written; it is just not acted on'
    assert after_edit, 'the edit happened'
    assert world.state() == after_edit, 'the script removed nothing'


def test_a_character_added_before_apply_changes_the_count_and_is_refused(world, capsys):
    """The dry run said 5; someone added a sixth before --apply was typed."""
    world.raw("INSERT INTO characters (character_name, status, active) VALUES ('Late', 'active', 1)")
    before = world.state()
    assert world.run('--apply', '--expect-characters', '5') == 1
    assert 'the roster has 6 characters, not 5' in capsys.readouterr().out
    assert world.state() == before and world.zips() == []


def test_the_write_lock_is_held_before_the_live_rows_are_compared(world, monkeypatch):
    """After the lock, another writer is refused until the script commits or rolls back."""
    seen = []
    real_lock = world.script._take_write_lock

    def lock_then_probe():
        real_lock()
        other = sqlite3.connect(world.db_path, isolation_level=None, timeout=0)
        try:
            other.execute('INSERT INTO xp_claims (character_name, xp_claimed) VALUES (?, 1)', ('Sneaky',))
            seen.append('got in')
        except sqlite3.OperationalError as exc:
            seen.append(str(exc))
        finally:
            other.close()

    monkeypatch.setattr(world.script, '_take_write_lock', lock_then_probe)
    assert world.run('--apply', '--expect-characters', '5') == 0
    assert seen and 'locked' in seen[0], seen
    assert world.count('xp_claims') == 0


# ── a failure part-way ───────────────────────────────────────────────────────

@pytest.mark.parametrize('table', ['xp_claims', 'coteries', 'contact_threads', 'characters'])
def test_a_failure_mid_delete_rolls_everything_back(world, capsys, table):
    world.raw(f"CREATE TRIGGER boom BEFORE DELETE ON {table} BEGIN SELECT RAISE(ABORT, 'boom'); END")
    before = world.state()
    assert world.run('--apply', '--expect-characters', '5') == 1
    out = capsys.readouterr().out
    assert 'FAILED, nothing deleted (rolled back)' in out and 'boom' in out
    assert world.state() == before
    assert len(world.zips()) == 1


def test_a_row_count_that_differs_rolls_back(world, capsys, monkeypatch):
    real = world.script._delete_ids

    def short(model, ids):
        n = real(model, ids)
        return n - 1 if model.__tablename__ == 'boons' else n

    monkeypatch.setattr(world.script, '_delete_ids', short)
    before = world.state()
    assert world.run('--apply', '--expect-characters', '5') == 1
    assert 'boons: deleted 0 rows, expected 1. Rolled back.' in capsys.readouterr().out
    assert world.state() == before


def test_a_failed_commit_says_the_outcome_is_unknown(world, capsys, monkeypatch):
    real = db.session.commit

    def lost_reply():
        real()
        raise RuntimeError('reply lost')

    monkeypatch.setattr(db.session, 'commit', lost_reply)
    assert world.run('--apply', '--expect-characters', '5') == 1
    out = capsys.readouterr().out
    assert 'UNKNOWN' in out and 'Run the dry run again' in out
    monkeypatch.undo()


# ── a failing rollback never changes what is reported ───────────────────────

def test_a_failed_commit_followed_by_a_failed_rollback_still_says_unknown(world, capsys, monkeypatch):
    """The COMMIT lands, its reply is lost, and the clean-up rollback fails too."""
    real_commit = db.session.commit
    with monkeypatch.context() as m:
        def commit_lands_reply_lost_and_rollback_fails():
            real_commit()

            def boom():
                raise RuntimeError('rollback failed too')
            m.setattr(db.session, 'rollback', boom)
            raise RuntimeError('reply lost')

        m.setattr(db.session, 'commit', commit_lands_reply_lost_and_rollback_fails)
        assert world.run('--apply', '--expect-characters', '5') == 1
    out = capsys.readouterr().out
    assert 'UNKNOWN' in out and 'Run the dry run again' in out
    assert 'nothing deleted' not in out.lower()
    assert world.count('characters') == 0, 'it really was saved: UNKNOWN was the honest report'


def test_a_failing_rollback_before_the_commit_does_not_hide_the_refusal(world, capsys, monkeypatch):
    real_verify = world.script.verify_zip
    with monkeypatch.context() as m:
        def verify_then_a_claim_appears_and_rollback_breaks(path, plan):
            held = real_verify(path, plan)
            world.raw("INSERT INTO xp_claims (character_name, xp_claimed) VALUES ('Alpha', 3)")

            def boom():
                raise RuntimeError('rollback failed')
            m.setattr(db.session, 'rollback', boom)
            return held

        m.setattr(world.script, 'verify_zip', verify_then_a_claim_appears_and_rollback_breaks)
        assert world.run('--apply', '--expect-characters', '5') == 1
    out = capsys.readouterr().out
    assert 'REFUSED' in out and 'rows changed since the zip was written' in out
    assert world.count('characters') == 5


# ── the script opens the database and nothing else (no create_all, no migrations) ──

def _bytes(path):
    return Path(path).read_bytes()


def test_a_dry_run_leaves_the_database_file_byte_for_byte_the_same(world):
    before = _bytes(world.db_path)
    listing = sorted(p.name for p in Path(world.db_path).parent.iterdir())
    assert world.run() == 0
    assert _bytes(world.db_path) == before
    assert sorted(p.name for p in Path(world.db_path).parent.iterdir()) == listing, 'no journal, wal or other file'
    if world.fake:
        sent = world.fake.sql_sent()
        assert sent and all(q.lstrip().upper().startswith(('SELECT', 'PRAGMA')) for q in sent), 'no DDL, no write'
        assert not any(q.lstrip().upper().startswith(('CREATE', 'ALTER', 'DROP', 'INSERT', 'UPDATE', 'DELETE', 'BEGIN'))
                       for q in sent)


def test_a_refused_apply_also_leaves_the_file_untouched(world):
    before = _bytes(world.db_path)
    assert world.run('--apply', '--expect-characters', '99') == 1
    assert _bytes(world.db_path) == before


def test_a_missing_database_file_is_refused_and_not_created(tmp_path, monkeypatch, capsys):
    script = _load()
    target = tmp_path / 'sub' / 'nope.db'
    monkeypatch.setenv('DATABASE_URL', f'sqlite:///{target}')
    for argv in ([], ['--apply', '--expect-characters', '0']):
        assert script.main(['--out', str(tmp_path), *argv]) == 1
        assert 'there is no database file' in capsys.readouterr().out
    assert not target.exists() and not target.parent.exists() and [p for p in tmp_path.iterdir() if not p.name.startswith('stand-in')] == []


def test_a_relative_sqlite_url_is_read_the_way_config_reads_it(monkeypatch):
    import importlib

    import config
    script = _load()
    for url in ('sqlite:///data/db.sqlite', 'sqlite:////abs/x.db', 'libsql+https://x.turso.io',
                'libsql://y.turso.io'):
        monkeypatch.setenv('DATABASE_URL', url)
        monkeypatch.setenv('TURSO_AUTH_TOKEN', 'tok')
        fresh = importlib.reload(config).Config
        assert script._database_settings() == (
            fresh.SQLALCHEMY_DATABASE_URI, fresh.TURSO_CONNECT_URL, fresh.TURSO_AUTH_TOKEN), url
    monkeypatch.undo()
    importlib.reload(config)


def test_the_dry_run_opens_sqlite_read_only(world):
    if world.fake:
        pytest.skip('SQLite only')
    app = world.script.open_database(read_only=True)
    with app.app_context():
        with pytest.raises(DatabaseError, match='readonly'):
            db.session.execute(DbCharacter.__table__.delete())
        db.session.rollback()
    assert world.count('characters') == 5


def test_main_opens_read_only_for_a_dry_run_and_read_write_only_for_apply(world, monkeypatch):
    modes = []
    real = world.script.open_database

    def spy(read_only=True, environ=None):
        modes.append(read_only)
        return real(read_only=read_only, environ=environ)

    monkeypatch.setattr(world.script, 'open_database', spy)
    world.run()
    world.run('--apply', '--expect-characters', '99')
    assert modes == [True, False]


@pytest.mark.parametrize('damage', [
    'DROP TABLE alembic_version',
    "UPDATE alembic_version SET version_num = 'old000000000'",
    'DROP TABLE boons',
    'ALTER TABLE xp_claims DROP COLUMN st_notes',
], ids=['not stamped', 'migration behind', 'table missing', 'column missing'])
@pytest.mark.parametrize('argv', [[], ['--apply', '--expect-characters', '5']], ids=['dry run', 'apply'])
def test_a_schema_that_is_not_current_is_refused_and_never_fixed(world, capsys, damage, argv):
    world.raw(damage)
    before = _bytes(world.db_path)
    assert world.run(*argv) == 1
    out = capsys.readouterr().out
    assert 'REFUSED' in out and 'never creates or changes a schema' in out and 'Deploy the current web version' in out
    assert _bytes(world.db_path) == before, 'not created, not stamped, not migrated'
    assert world.zips() == []


# ── pending jobs and other kept rows are really untouched ───────────────────

def test_a_pending_retirement_job_and_a_rumor_survive_a_clear(world):
    from app.retirement_automation import is_retirement_job_ready
    with world.app.app_context():
        job_before = [dict(r._mapping) for r in db.session.execute(select(RetirementAutomationJob.__table__))]
    assert len(job_before) == 1 and job_before[0]['discord_completed_at'] is None
    world.run('--apply', '--expect-characters', '5')
    with world.app.app_context():
        job_after = [dict(r._mapping) for r in db.session.execute(select(RetirementAutomationJob.__table__))]
        assert job_after == job_before, 'the pending job is exactly as it was'
        assert is_retirement_job_ready(db.session.get(RetirementAutomationJob, job_after[0]['id']))
        assert Rumor.query.count() == 1


# ── the runbook order: clear the roster, then archive the nights ─────────────

def test_archiving_the_nights_refuses_before_the_clear_and_passes_after_it(world, monkeypatch, capsys):
    spec = importlib.util.spec_from_file_location(
        'archive_previous_nights', _SCRIPT.parent / 'archive_previous_nights.py')
    archive = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(archive)
    monkeypatch.setattr(archive, 'create_app', lambda: world.app)
    monkeypatch.chdir(world.tmp_path)
    monkeypatch.setattr('sys.argv', ['x', '--apply'])
    assert archive.main() == 1, 'an active character holds an outstanding blank: the archive refuses'
    assert 'NOT deleting: Alpha' in capsys.readouterr().out
    assert world.run('--apply', '--expect-characters', '5') == 0
    assert archive.main() == 0
    assert world.count('play_periods') == 0


# ── keep-list drafts linked to a roster character: the operator chooses ─────

LINKED = ['draft', 'sheet_review', 'submitted']   # the three the seed links to roster characters


def _linked_rows(world):
    with world.app.app_context():
        return {r['id']: r for r in world.script._fetch(
            world.script.CharacterDraft, world.script._draft_is_linked_protected(CharacterDraft.__table__))}


def test_apply_refuses_without_the_choice_and_writes_nothing(world, capsys):
    before = world.state()
    assert world.run('--apply', '--expect-characters', '5', linked=None) == 1
    out = capsys.readouterr().out
    assert 'REFUSED: 3 keep-list draft(s) are linked to a roster character and the choice has not been made' in out
    assert '--linked-drafts delete' in out and '--linked-drafts detach' in out
    assert world.state() == before and world.zips() == []


def test_a_wrong_choice_is_a_usage_error(world):
    before = world.state()
    with pytest.raises(SystemExit) as exc:
        world.run('--apply', '--expect-characters', '5', '--linked-drafts', 'keep')
    assert exc.value.code == 2 and world.state() == before and world.zips() == []


def test_the_choice_is_not_needed_when_no_keep_list_draft_is_linked(world):
    world.raw("DELETE FROM character_drafts WHERE roster_character_id IS NOT NULL AND status IN "
              "('draft', 'submitted', 'sheet_review')")
    assert world.run('--apply', '--expect-characters', '5', linked=None) == 0
    assert world.count('characters') == 0


def test_delete_removes_the_linked_drafts_with_the_roster(world, capsys):
    assert world.run('--apply', '--expect-characters', '5', '--linked-drafts', 'delete') == 0
    assert _drafts(world) == KEPT_DRAFT_STATUSES
    [path] = world.zips()
    with zipfile.ZipFile(path) as zf:
        drafts = json.loads(zf.read('character_drafts.json'))
        assert {d['character_name'] for d in drafts} >= {f'D-{s}' for s in LINKED}
        assert json.loads(zf.read('character_drafts_detached.json')) == []
        assert json.loads(zf.read('manifest.json'))['linked_drafts_option'] == 'delete'


def test_detach_keeps_the_drafts_with_only_their_link_cleared(world, capsys):
    world.raw("UPDATE character_drafts SET updated_at = '2026-12-01 00:00:00.000000' WHERE character_name = 'D-draft'")
    linked_before = _linked_rows(world)
    assert len(linked_before) == 3 and all(r['roster_character_id'] for r in linked_before.values())
    before = world.state()
    assert world.run('--apply', '--expect-characters', '5', '--linked-drafts', 'detach') == 0
    assert 'character_drafts (detached, kept)' in capsys.readouterr().out
    with world.app.app_context():
        rows = {r['id']: r for r in world.script._fetch(CharacterDraft)}
    assert len(rows) == 8 and world.count('characters') == 0   # 5 kept + 3 detached
    for did, old in linked_before.items():
        assert rows[did] == {**old, 'roster_character_id': None}, 'only the link changed (updated_at too stays)'
    assert sorted(r['status'] for r in rows.values()) == sorted(KEPT_DRAFT_STATUSES + LINKED)
    assert all(r['roster_character_id'] is None for r in rows.values())
    after = world.state()
    assert {t for t in before if before[t] != after[t]} == set(CLEARED) | {'character_drafts'}
    [path] = world.zips()
    with zipfile.ZipFile(path) as zf:
        manifest = json.loads(zf.read('manifest.json'))
        saved = json.loads(zf.read('character_drafts_detached.json'))
        assert manifest['detached_drafts'] == 3 and manifest['linked_drafts_option'] == 'detach'
        assert manifest['deleted']['character_drafts'] == 5
        assert {d['id']: d['roster_character_id'] for d in saved} == {i: r['roster_character_id']
                                                                       for i, r in linked_before.items()}
        assert manifest['untouched']['character_drafts'] == 8


def test_the_dry_run_says_what_each_choice_does(world, capsys):
    before = world.state()
    assert world.run('--linked-drafts', 'detach') == 0
    out = capsys.readouterr().out
    assert 'these drafts STAY, their roster link cleared (detached)' in out
    assert "only marks it approved (no character is created or linked" in out
    assert 'creator draft makes or finds a roster character by name' in out
    assert 'character_drafts: 3 detached (link cleared, kept), 5 deleted.' in out
    assert world.run('--linked-drafts', 'delete') == 0
    assert 'these drafts WILL BE DELETED with the roster' in capsys.readouterr().out
    assert world.state() == before and world.zips() == []


@pytest.mark.parametrize('mode', ['delete', 'detach'])
@pytest.mark.parametrize('sql', [
    "UPDATE character_drafts SET status = 'revision_requested' WHERE character_name = 'D-draft'",
    "UPDATE character_drafts SET roster_character_id = 1 WHERE character_name = 'D-revision_requested'",
    "UPDATE character_drafts SET revision_notes = 'edited' WHERE character_name = 'D-submitted'",
], ids=['status changed', 'another draft linked', 'linked draft edited'])
def test_a_concurrent_change_to_the_linked_drafts_is_refused(world, capsys, mode, sql):
    real = world.script.verify_zip
    after_edit = {}

    def verify_then_edit(path, plan):
        held = real(path, plan)
        world.raw(sql)
        after_edit.update(world.state())
        return held

    world.script.verify_zip = verify_then_edit
    rc = world.run('--apply', '--expect-characters', '5', '--linked-drafts', mode)
    assert rc == 1 and 'REFUSED' in capsys.readouterr().out
    assert world.state() == after_edit


@pytest.mark.parametrize('trigger', [
    'BEFORE UPDATE ON character_drafts',
    'BEFORE DELETE ON characters',
    'BEFORE DELETE ON coteries',
], ids=['at the detach', 'at the last delete', 'mid delete'])
def test_a_failure_during_a_detach_run_rolls_back_the_detach_too(world, capsys, trigger):
    world.raw(f"CREATE TRIGGER boom {trigger} BEGIN SELECT RAISE(ABORT, 'boom'); END")
    before = world.state()
    linked = _linked_rows(world)
    assert world.run('--apply', '--expect-characters', '5', '--linked-drafts', 'detach') == 1
    assert 'FAILED, nothing deleted (rolled back)' in capsys.readouterr().out
    assert world.state() == before
    assert _linked_rows(world) == linked, 'the links are still there'


def test_a_wrong_detach_count_rolls_back(world, capsys, monkeypatch):
    real_execute = db.session.execute

    def lying(stmt, *a, **k):
        res = real_execute(stmt, *a, **k)
        if getattr(stmt, 'is_update', False) and 'character_drafts' in str(stmt):
            class Short:
                rowcount = res.rowcount - 1
            return Short()
        return res

    before = world.state()
    with monkeypatch.context() as m:
        m.setattr(db.session, 'execute', lying)
        assert world.run('--apply', '--expect-characters', '5', '--linked-drafts', 'detach') == 1
    assert 'detached 2 drafts, expected 3. Rolled back.' in capsys.readouterr().out
    assert world.state() == before


def _unlink_keep_list_drafts(world):
    world.raw("UPDATE character_drafts SET roster_character_id = NULL WHERE roster_character_id IS NOT NULL "
              "AND status IN ('draft', 'submitted', 'revision_requested', 'sheet_review')")


@pytest.mark.parametrize('fk', [True, False], ids=['fk on', 'fk off'])
@pytest.mark.parametrize('mode', [None, 'delete', 'detach'], ids=['no choice', 'delete', 'detach'])
def test_a_keep_list_draft_linked_after_the_zip_is_refused_under_the_lock(world, capsys, mode, fk):
    """Nothing was linked at the start, so no choice was needed; then a draft is linked before the lock."""
    _unlink_keep_list_drafts(world)
    world.foreign_keys(fk)
    real = world.script.verify_zip
    after_edit = {}

    def verify_then_a_draft_is_linked(path, plan):
        held = real(path, plan)
        world.raw("UPDATE character_drafts SET roster_character_id = 1 WHERE character_name = 'D-submitted'")
        after_edit.update(world.state())
        return held

    world.script.verify_zip = verify_then_a_draft_is_linked
    argv = ['--apply', '--expect-characters', '5'] + (['--linked-drafts', mode] if mode else [])
    assert world.run(*argv, linked=None) == 1
    out = capsys.readouterr().out
    assert 'REFUSED' in out and 'Nothing deleted' in out
    if mode is None:
        assert 'linked to a roster character now and no --linked-drafts choice was given' in out
    assert world.state() == after_edit, 'nothing deleted, nothing detached'
    assert world.count('characters') == 5


def test_denied_and_superseded_drafts_linked_to_a_character_need_no_choice(world, capsys):
    _unlink_keep_list_drafts(world)
    assert world.run() == 0
    out = capsys.readouterr().out
    assert 'DECISION NEEDED' not in out
    assert '2 denied/superseded draft(s) linked to a roster character (not on the keep list) are deleted with it' in out
    assert 'D-denied-linked' in out and 'D-superseded-linked' in out
    assert 'To delete, run:\n  python scripts/clear_roster.py' in out and 'linked-drafts' not in out.split('To delete, run:')[1]
    assert world.run('--apply', '--expect-characters', '5', linked=None) == 0
    with world.app.app_context():
        names = {d.character_name for d in CharacterDraft.query.all()}
    assert not names & {'D-denied-linked', 'D-superseded-linked'}
    assert {'D-denied', 'D-superseded', 'D-draft', 'D-submitted', 'D-sheet_review', 'D-revision_requested'} <= names


def test_a_detached_sheet_import_approves_with_no_character_and_no_link(world):
    """Pins what detach leaves behind (the claim in the runbook): the real staff approve route."""
    if world.fake:
        pytest.skip('the route runs on the SQLite world; the data is identical on both backends')
    from flask import Blueprint

    import app.blueprints.cc_admin as cc_admin_module
    from app.blueprints.cc_admin import bp as cc_admin_bp
    from app.db_service import DBService
    from tests.approve_helpers import approve_post

    world.raw("UPDATE character_drafts SET character_data = '{\"clan\": \"Toreador\"}' "
              "WHERE character_name = 'D-sheet_review'")
    assert world.run('--apply', '--expect-characters', '5', '--linked-drafts', 'detach') == 0
    fake_dashboard = Blueprint('dashboard', __name__)
    fake_dashboard.add_url_rule('/login', 'login', lambda: 'login')
    routes = Flask('routes')
    routes.config.update(TESTING=True, SECRET_KEY='t', SQLALCHEMY_TRACK_MODIFICATIONS=False,
                         SQLALCHEMY_DATABASE_URI=f'sqlite:///{world.db_path}')
    db.init_app(routes)
    routes.register_blueprint(cc_admin_bp)
    routes.register_blueprint(fake_dashboard)
    cc_admin_module.db_service = DBService()
    client = routes.test_client()
    with client.session_transaction() as sess:
        sess['authenticated'] = True
        sess['discord_name'] = 'teststaff'
    with routes.app_context():
        draft = CharacterDraft.query.filter_by(character_name='D-sheet_review').one()
        assert draft.status == 'sheet_review' and draft.roster_character_id is None
        draft_id = draft.id
    resp = approve_post(client, f'/cc-admin/sheet-imports/{draft_id}/approve')
    assert resp.status_code == 302
    with routes.app_context():
        draft = db.session.get(CharacterDraft, draft_id)
        assert draft.status == 'approved' and draft.roster_character_id is None
        assert DbCharacter.query.count() == 0, 'approving it created no character'


# ── the zip is never overwritten, and its directory is made by --apply ──────

class _Frozen:
    """datetime stand-in whose now() is always the same second."""
    @staticmethod
    def now(tz=None):
        return datetime(2026, 12, 29, 12, 0, 0, tzinfo=tz)


def test_two_applies_in_the_same_second_keep_both_archives(world, monkeypatch):
    monkeypatch.setattr(world.script, 'datetime', _Frozen)
    assert world.run('--apply', '--expect-characters', '5') == 0
    [first] = world.zips()
    first_bytes = first.read_bytes()
    world.raw("INSERT INTO characters (character_name, status, active) VALUES ('Fresh', 'active', 1)")
    assert world.run('--apply', '--expect-characters', '1') == 0
    names = sorted(p.name for p in world.zips())
    assert names == ['clear-roster-20261229T120000Z-2.zip', 'clear-roster-20261229T120000Z.zip']
    assert first.read_bytes() == first_bytes, 'the first archive was not touched'
    with zipfile.ZipFile(first) as zf:
        assert len(json.loads(zf.read('characters.json'))) == 5


def test_an_archive_already_at_the_name_is_never_opened_for_writing(world, monkeypatch):
    monkeypatch.setattr(world.script, 'datetime', _Frozen)
    existing = world.tmp_path / 'clear-roster-20261229T120000Z.zip'
    existing.write_bytes(b'someone else\'s archive')
    assert world.run('--apply', '--expect-characters', '5') == 0
    assert existing.read_bytes() == b'someone else\'s archive'
    assert (world.tmp_path / 'clear-roster-20261229T120000Z-2.zip').exists()


def test_the_zip_is_opened_exclusively(world, monkeypatch):
    modes = []
    real = zipfile.ZipFile

    def spy(path, mode='r', *a, **k):
        modes.append(mode)
        return real(path, mode, *a, **k)

    monkeypatch.setattr(world.script.zipfile, 'ZipFile', spy)
    world.run('--apply', '--expect-characters', '5')
    assert modes.count('x') == 1 and 'w' not in modes


def test_apply_creates_a_missing_output_directory_and_the_dry_run_does_not(world, tmp_path):
    out = tmp_path / 'new' / 'archive'
    assert world.script.main(['--out', str(out)]) == 0
    assert not out.exists(), 'a dry run writes nothing, not even the directory'
    assert world.script.main(['--out', str(out), '--apply', '--expect-characters', '5',
                              '--linked-drafts', 'delete']) == 0
    assert len(list(out.glob('clear-roster-*.zip'))) == 1 and world.count('characters') == 0


def test_an_output_directory_that_cannot_be_made_refuses_before_any_deletion(world, tmp_path, capsys):
    blocker = tmp_path / 'a-file'
    blocker.write_text('x')
    before = world.state()
    assert world.script.main(['--out', str(blocker / 'sub'), '--apply', '--expect-characters', '5',
                              '--linked-drafts', 'delete']) == 1
    assert 'REFUSED: cannot use' in capsys.readouterr().out
    assert world.state() == before


# ── names that differ only by capitals ──────────────────────────────────────

def test_a_name_two_characters_share_a_key_for_is_ambiguous_not_the_rosters(world, capsys):
    """'Éva' and 'éva' both on the roster: a claim under 'ÉVA' is neither's by the app's rule."""
    world.raw("INSERT INTO characters (character_name, status, active) VALUES ('éva', 'active', 1)")
    world.raw("INSERT INTO xp_claims (character_name, xp_claimed) VALUES ('éva', 1)")
    with world.app.app_context():
        split = world.script.build_plan()['split']['xp_claims']
    assert split['roster'] == 4        # Alpha x2, Beta, and the exact 'éva' row; not 'ÉVA'
    assert split['ambiguous'] == 1 and split['ambiguous_names'] == ['ÉVA']
    assert split['orphan'] == 1 and split['orphan_names'] == ['Ghost']
    assert world.run() == 0
    out = capsys.readouterr().out
    assert 'ambiguous names: ÉVA' in out and 'AMBIGUOUS' in out
    # ambiguous rows are still deleted: every character goes
    assert world.run('--apply', '--expect-characters', '6') == 0
    assert world.count('xp_claims') == 0


# ── guardrails on the script itself ──────────────────────────────────────────

def test_every_table_in_the_schema_is_classified():
    """A table added later must be put on a list (or its absence argued) before this passes."""
    script = _load()
    known = (set(script.DELETE_TABLES) | set(script.KEPT_BY_RULING) | set(script.NOT_ON_EITHER_LIST))
    assert {t.name for t in db.metadata.sorted_tables} == known


def test_the_delete_order_has_children_before_parents():
    script = _load()
    order = script.DELETE_TABLES
    for table in db.metadata.sorted_tables:
        if table.name not in order:
            continue
        for fk in table.foreign_keys:
            parent = fk.column.table.name
            if parent in order and parent != table.name:
                assert order.index(table.name) < order.index(parent), f'{table.name} must go before {parent}'


def test_the_script_imports_nothing_that_queues_discord_or_sheets_work():
    import ast
    tree = ast.parse(_SCRIPT.read_text())
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            imported.add(node.module or '')
        elif isinstance(node, ast.Import):
            imported.update(a.name for a in node.names)
    assert imported & {'app.retirement_automation', 'app.sheets_sync', 'app.sheets', 'app.discord_alert',
                       'requests', 'app.db_service'} == set()
    names = {a.name for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) for a in node.names}
    assert 'create_app' not in names, 'the factory runs create_all, migrations and the Sheets client'
    assert 'create_all' not in _SCRIPT.read_text().replace('create_all, ', '')
