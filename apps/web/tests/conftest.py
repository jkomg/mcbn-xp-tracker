import pytest

from app import game_calendar
from app.game_calendar import ServerCalendar, parse_rules
from app.shared_contract import load_json


def _calendar(cutover):
    raw = dict(load_json('packages/rules/server_calendar.json'))
    raw['cutover'] = cutover
    return ServerCalendar(parse_rules(raw))


@pytest.fixture(autouse=True)
def _hand_written_calendar(monkeypatch):
    """Every test sees the hand-written calendar alone (Nights 1-77, no cutover)
    unless it asks for another, so the suite doesn't change meaning when the
    shipped cutover does (#501). Tests about the shipped rules use
    `shipped_calendar`; test_server_calendar builds its own."""
    cal = _calendar(None)
    monkeypatch.setattr(game_calendar, 'server_calendar', lambda: cal)
    return cal


@pytest.fixture()
def shipped_calendar(monkeypatch):
    """The calendar exactly as packages/rules/server_calendar.json ships it."""
    cal = ServerCalendar(parse_rules(load_json('packages/rules/server_calendar.json')))
    monkeypatch.setattr(game_calendar, 'server_calendar', lambda: cal)
    return cal


# Loresheet effects come from loresheet-catalog.json, which the creator's build
# writes into app/static (gitignored: present on some machines, absent in CI).
# Every test gets this stand-in instead, so results never depend on the
# machine. It lists the loresheet picks other tests' drafts hold (XP tests use
# made-up ids such as "a"); submission and approval refuse a pick the
# catalogue doesn't list. Tests about effects point cc_admin._CATALOG_JSON at
# their own catalogue.
def _stand_in(ls_id, *dots):
    return {
        'id': ls_id, 'name': f'Stand-in {ls_id}', 'source': 'core', 'clanRestriction': None,
        'status': None, 'bloodline': False,
        'dots': [{'dot': n, 'name': f'Dot {n}', 'clanRestriction': None, 'status': None, 'effects': []}
                 for n in dots],
    }


_STAND_IN_CATALOG = [
    _stand_in('a', 1, 2, 3, 4, 5),
    _stand_in('b', 1, 2, 3, 4, 5),
    _stand_in('descendant-of', 1, 2, 3, 4, 5),
]


@pytest.fixture(autouse=True)
def _stand_in_loresheet_catalog(tmp_path, monkeypatch):
    import json

    import app.blueprints.cc_admin as cc_admin

    path = tmp_path / 'stand-in-loresheet-catalog.json'
    path.write_text(json.dumps(_STAND_IN_CATALOG), encoding='utf-8')
    monkeypatch.setattr(cc_admin, '_CATALOG_JSON', str(path))
    cc_admin._read_loresheet_catalog.cache_clear()
    yield
    cc_admin._read_loresheet_catalog.cache_clear()


# A browser's approve form posts the fingerprint of the page it was rendered from
# (#475). Tests that just approve a draft stand in for that browser: when a test
# posts to an approve route without `reviewed_fingerprint`, the fingerprint of the
# draft as it is stored right now is added. Tests about stale reviews pass their
# own value, which is never overridden.
@pytest.fixture(autouse=True)
def _approve_posts_carry_a_fingerprint(monkeypatch):
    import re

    from flask.testing import FlaskClient

    route = re.compile(r'/cc-admin/(?:drafts|sheet-imports)/([^/]+)/approve$')

    def post(self, *args, **kwargs):
        target = args[0] if args and isinstance(args[0], str) else ''
        found = route.search(target)
        if found:
            data = dict(kwargs.get('data') or {})
            if 'reviewed_fingerprint' not in data:
                from app.blueprints.cc_admin import review_fingerprint
                from app.db import CharacterDraft, db
                with self.application.app_context():
                    draft = db.session.get(CharacterDraft, found.group(1))
                    if draft is not None:
                        data['reviewed_fingerprint'] = review_fingerprint(draft)
                kwargs['data'] = data
        return original_post(self, *args, **kwargs)

    original_post = FlaskClient.post
    monkeypatch.setattr(FlaskClient, 'post', post)
