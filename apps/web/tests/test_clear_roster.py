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
from sqlalchemy import event, select
from sqlalchemy.exc import DatabaseError
from sqlalchemy.pool import NullPool

from app.db import (
    AppLogEntry, AppSetting, CcRestriction, CharacterDraft, Coterie, CoterieAdvantage,
    CoterieInvitation, CoterieMember, DbAuditLog, DbBoon, DbCharacter, DbCharacterBackground,
    DbCharacterBackgroundBlank, DbContactMessage, DbContactParticipant, DbContactThread,
    DbLedgerEntry, DbPlayPeriod, DbReminderPreference, DbSheetsSyncError, DbSpendRequest,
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
    # Drafts: five that stay, four that go (approved, or linked to a roster character).
    drafts = [
        ('draft', None, False), ('submitted', None, False), ('revision_requested', None, False),
        ('denied', None, False), ('superseded', None, False),
        ('approved', alpha.id, False), ('approved', gamma.id, True), ('approved', None, False),
        ('sheet_review', alpha.id, False),
    ]
    for status, roster_id, is_spc in drafts:
        db.session.add(CharacterDraft(player_discord_id='111', character_name=f'D-{status}', status=status,
                                      roster_character_id=roster_id, is_spc=is_spc))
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

    def run(self, *argv):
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
    script = _load()
    app = Flask(__name__)
    fake = None
    if request.param == 'turso':
        fake = FakeTurso(tmp_path / 'turso.sqlite')
        fake.foreign_keys = True
        fake.install(monkeypatch)
        db_path = fake.path
        app.config.update(SQLALCHEMY_DATABASE_URI='sqlite+pysqlite:///:memory:',
                          SQLALCHEMY_ENGINE_OPTIONS={'creator': fake.connect, 'poolclass': NullPool})
    else:
        db_path = tmp_path / 't.db'
        app.config.update(SQLALCHEMY_DATABASE_URI=f'sqlite:///{db_path}')
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    db.init_app(app)
    with app.app_context():
        if fake is None:
            event.listen(db.engine, 'connect', lambda conn, _r: conn.execute('PRAGMA foreign_keys=ON'))
        db.create_all()
        _seed()
        db.session.remove()
    if fake is not None:
        fake.calls.clear()   # only what the script sends is of interest
    monkeypatch.setattr(script, 'create_app', lambda: app)
    return World(script, app, db_path, tmp_path, fake)


CLEARED = [
    'character_background_blanks', 'spend_requests', 'character_backgrounds', 'wish_list_items',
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
    assert claims.split()[1] == '5' and claims.split()[-3:] == ['4', '/', '1'], claims   # ÉVA matches Éva
    assert 'orphan names: Ghost' in out
    with world.app.app_context():
        split = world.script.build_plan()['split']
    assert split['xp_claims'] == {'roster': 4, 'orphan': 1, 'orphan_names': ['Ghost']}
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
    assert '3 draft(s) deleted are NOT approved' not in out
    assert '1 draft(s) deleted are NOT approved but are linked' in out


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
        assert len(json.loads(zf.read('character_drafts.json'))) == 4 == manifest['deleted']['character_drafts']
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
