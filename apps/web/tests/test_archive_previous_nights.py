"""scripts/archive_previous_nights.py (#501): zip the old game's play periods
and blanks, then delete only what the zip holds."""

import importlib.util
import json
import zipfile
from pathlib import Path

import pytest
import sqlalchemy
from flask import Flask

from app.db import DbCharacter, DbCharacterBackgroundBlank, DbPlayPeriod, db
from app.db_service import DBService

_SCRIPT = Path(__file__).resolve().parents[1] / 'scripts' / 'archive_previous_nights.py'


@pytest.fixture()
def script(monkeypatch, tmp_path):
    spec = importlib.util.spec_from_file_location('archive_previous_nights', _SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    app = Flask(__name__)
    app.config.update(SQLALCHEMY_DATABASE_URI=f'sqlite:///{tmp_path / "t.db"}',
                      SQLALCHEMY_TRACK_MODIFICATIONS=False)
    db.init_app(app)
    with app.app_context():
        db.create_all()
        for n in (76, 77):
            db.session.add(DbPlayPeriod(period_label=f'Night {n}', night_number=n,
                                        start_date='20261229', end_date='20270110'))
        db.session.add(DbCharacter(character_name='Gone', status='retired'))
        db.session.add(DbCharacter(character_name='Here', status='active'))
        db.session.add(DbCharacter(character_name='Flagged', active=True, status=''))
        db.session.commit()
        svc = DBService()
        db.session.query(DbCharacter).filter_by(character_name='Gone').update({'active': False})
        db.session.commit()
        for name in ('Gone', 'Here', 'Flagged'):
            svc.set_character_background(name, 'Mawla', 3, 't')
            svc.blank_character_background(name, 'Mawla', 1, 77, 't')
    monkeypatch.setattr(module, 'create_app', lambda: app)
    monkeypatch.chdir(tmp_path)
    module.app = app
    return module


def _zip(tmp_path):
    [path] = tmp_path.glob('previous-nights-*.zip')
    with zipfile.ZipFile(path) as zf:
        return {name: zf.read(name) for name in zf.namelist()}


def test_a_dry_run_writes_the_zip_and_deletes_nothing(script, monkeypatch, tmp_path):
    monkeypatch.setattr('sys.argv', ['x'])
    assert script.main() == 0
    files = _zip(tmp_path)
    assert [p['period_label'] for p in json.loads(files['play_periods.json'])] == ['Night 76', 'Night 77']
    assert len(json.loads(files['character_background_blanks.json'])) == 3
    with script.app.app_context():
        assert DbPlayPeriod.query.count() == 2
        assert DbCharacterBackgroundBlank.query.count() == 3


def _retire(app, *names):
    with app.app_context():
        db.session.query(DbCharacter).filter(DbCharacter.character_name.in_(names)).update(
            {'active': False, 'status': 'retired'}, synchronize_session=False)
        db.session.commit()


def test_apply_deletes_every_period_and_old_blank(script, monkeypatch):
    _retire(script.app, 'Here', 'Flagged')
    monkeypatch.setattr('sys.argv', ['x', '--apply'])
    assert script.main() == 0
    with script.app.app_context():
        assert DbPlayPeriod.query.count() == 0
        assert DbCharacterBackgroundBlank.query.count() == 0


def test_an_active_characters_blank_stops_apply_and_says_to_ask(script, monkeypatch, capsys):
    """Active by flag or by status: either one holds the run."""
    _retire(script.app, 'Flagged')
    monkeypatch.setattr('sys.argv', ['x', '--apply'])
    assert script.main() == 1
    out = capsys.readouterr().out
    assert 'NOT deleting: Here' in out and 'ask the owner' in out
    _retire(script.app, 'Here')
    with script.app.app_context():
        db.session.query(DbCharacter).filter_by(character_name='Flagged').update({'active': True})
        db.session.commit()
    assert script.main() == 1
    assert 'NOT deleting: Flagged' in capsys.readouterr().out
    with script.app.app_context():
        assert DbPlayPeriod.query.count() == 2
        assert DbCharacterBackgroundBlank.query.count() == 3


def test_a_period_added_mid_run_stops_the_delete(script, monkeypatch):
    _retire(script.app, 'Here', 'Flagged')
    """Added between the snapshot and the delete, it would be lost uncopied."""
    monkeypatch.setattr('sys.argv', ['x', '--apply'])
    real_print = print

    def print_and_meanwhile_add_a_period(*args, **kwargs):
        if args and str(args[0]).startswith('Wrote '):
            db.session.add(DbPlayPeriod(period_label='Night 78', night_number=78))
            db.session.commit()
        real_print(*args, **kwargs)

    monkeypatch.setattr(script, 'print', print_and_meanwhile_add_a_period, raising=False)
    assert script.main() == 1
    with script.app.app_context():
        assert DbPlayPeriod.query.count() == 3
        assert DbCharacterBackgroundBlank.query.count() == 3


def test_out_puts_the_zip_where_asked(script, monkeypatch, tmp_path):
    target = tmp_path / 'keep'
    target.mkdir()
    monkeypatch.setattr('sys.argv', ['x', '--out', str(target)])
    assert script.main() == 0
    assert len(list(target.glob('previous-nights-*.zip'))) == 1


def test_a_row_edited_from_another_connection_just_before_its_delete_is_kept(script, monkeypatch, capsys):
    """After the snapshot check, another writer changes Night 77. The zip has
    the old label, so the edited row must survive."""
    _retire(script.app, 'Here', 'Flagged')
    monkeypatch.setattr('sys.argv', ['x', '--apply'])
    with script.app.app_context():
        other = sqlalchemy.create_engine(db.engine.url)
        real = script._delete_if_unchanged

        def edit_then_delete(model, row):
            if row.get('period_label') == 'Night 77':
                db.session.commit()  # release SQLite's write lock so the other writer can go first
                with other.begin() as conn:
                    conn.execute(sqlalchemy.text(
                        "UPDATE play_periods SET period_label='CONCURRENT EDIT' WHERE night_number=77"))
            return real(model, row)

        monkeypatch.setattr(script, '_delete_if_unchanged', edit_then_delete)
    assert script.main() == 1
    assert 'kept (the zip has the old version): period Night 77' in capsys.readouterr().out
    with script.app.app_context():
        assert [p.period_label for p in DbPlayPeriod.query.all()] == ['CONCURRENT EDIT']
        assert DbCharacterBackgroundBlank.query.count() == 0
    other.dispose()
