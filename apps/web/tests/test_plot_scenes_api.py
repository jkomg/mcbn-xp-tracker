import time

import pytest
from flask import Flask
from sqlalchemy.exc import IntegrityError

import app as app_module
from app.blueprints.api import bp as api_bp
import app.blueprints.api as api_module
from app.db import AppSetting, DbAuditLog, Plot, PlotScene, WikiPage, db
from app.db_service import DBService

GUILD = '100000000000000001'
CHANNEL = '200000000000000001'
OTHER_CHANNEL = '200000000000000002'
ROLE_A = '300000000000000001'
ROLE_B = '300000000000000002'
STAFF = '999999999999999999'


@pytest.fixture()
def app_ctx():
    app = Flask(__name__)
    app.config['TESTING'] = True
    app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    app.config['WEB_APP_API_TOKEN'] = 'legacy-token'
    app.config['WEB_APP_API_READ_TOKEN'] = 'read-token'
    app.config['WEB_APP_API_WRITE_TOKEN'] = 'write-token'
    app.config['BOT_API_REPLAY_PROTECTION_ENABLED'] = True
    app.config['BOT_API_REPLAY_WINDOW_SECONDS'] = 300
    app.config['BOT_API_NONCE_TTL_SECONDS'] = 600
    app.config['BOT_API_NONCE_CACHE_SIZE'] = 1000
    app.config['ALLOWED_DISCORD_IDS'] = {STAFF}
    db.init_app(app)
    app.register_blueprint(api_bp, url_prefix='/api')
    with app.app_context():
        db.create_all()
        app_module.db_service = DBService()
        api_module.db_service = app_module.db_service
        yield app


_nonce = iter(range(1, 10_000))


def _write_headers():
    return {
        'Authorization': 'Bearer write-token',
        'X-Request-Timestamp': str(int(time.time())),
        'X-Request-Nonce': f'plot-scene-{next(_nonce)}',
    }


def _read_headers():
    return {'Authorization': 'Bearer read-token'}


def _requester():
    return {'requesterDiscordId': STAFF, 'requesterDiscordName': 'storyteller'}


def _start(client, *, channel=CHANNEL, message='400000000000000001', plots=((ROLE_A, 'Plot: Drowned-Court'),)):
    return client.post(
        '/api/plot-scenes/start',
        headers=_write_headers(),
        json={
            'guildId': GUILD,
            'channelId': channel,
            'startMessageId': message,
            'plots': [{'roleId': role_id, 'name': name} for role_id, name in plots],
            **_requester(),
        },
    )


def _end(client, *, channel=CHANNEL, message='400000000000000099', participants=(), truncated=False):
    return client.post(
        '/api/plot-scenes/end',
        headers=_write_headers(),
        json={
            'channelId': channel,
            'endMessageId': message,
            'truncated': truncated,
            'participants': [
                {'discordId': discord_id, 'displayName': name, 'messageCount': count}
                for discord_id, name, count in participants
            ],
            **_requester(),
        },
    )


def _export(client, role_id=ROLE_A, *, title='Drowned-Court', body='## Scene 1\n\ntext'):
    return client.post(
        f'/api/plots/{role_id}/export',
        headers=_write_headers(),
        json={'title': title, 'bodyMarkdown': body, **_requester()},
    )


# --- schema ---

def test_one_open_scene_per_channel_is_enforced_by_the_database(app_ctx):
    db.session.add(PlotScene(guild_id=GUILD, channel_id=CHANNEL, start_message_id='1'))
    db.session.commit()
    db.session.add(PlotScene(guild_id=GUILD, channel_id=CHANNEL, start_message_id='2'))
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()


def test_a_closed_scene_does_not_block_a_new_open_one(app_ctx):
    db.session.add(PlotScene(guild_id=GUILD, channel_id=CHANNEL, start_message_id='1', status='closed'))
    db.session.add(PlotScene(guild_id=GUILD, channel_id=CHANNEL, start_message_id='2'))
    db.session.commit()
    assert PlotScene.query.filter_by(channel_id=CHANNEL).count() == 2


# --- start ---

def test_start_opens_a_scene(app_ctx):
    with app_ctx.test_client() as client:
        res = _start(client)
    assert res.status_code == 201
    body = res.get_json()
    assert body['created'] is True
    assert body['added_plots'] == ['Plot: Drowned-Court']
    scene = body['scene']
    assert scene['status'] == 'open'
    assert scene['opened_by_discord_id'] == STAFF
    assert scene['start_url'] == f'https://discord.com/channels/{GUILD}/{CHANNEL}/400000000000000001'
    assert scene['end_url'] is None
    assert [p['role_id'] for p in scene['plots']] == [ROLE_A]


def test_start_under_several_plots_opens_one_scene(app_ctx):
    with app_ctx.test_client() as client:
        res = _start(client, plots=((ROLE_A, 'Plot: A'), (ROLE_B, 'Plot: B')))
    assert res.status_code == 201
    assert PlotScene.query.count() == 1
    assert sorted(p['role_id'] for p in res.get_json()['scene']['plots']) == [ROLE_A, ROLE_B]


def test_second_start_with_a_new_plot_adds_it_and_keeps_the_start(app_ctx):
    with app_ctx.test_client() as client:
        _start(client)
        res = _start(client, message='400000000000000050', plots=((ROLE_B, 'Plot: B'),))
    assert res.status_code == 200
    body = res.get_json()
    assert body['created'] is False
    assert body['added_plots'] == ['Plot: B']
    assert body['scene']['start_message_id'] == '400000000000000001'
    assert PlotScene.query.count() == 1


def test_second_start_with_the_same_plot_changes_nothing(app_ctx):
    with app_ctx.test_client() as client:
        _start(client)
        res = _start(client, message='400000000000000050')
    assert res.status_code == 200
    body = res.get_json()
    assert body['created'] is False
    assert body['added_plots'] == []
    assert len(body['scene']['plots']) == 1


def test_a_start_that_loses_the_race_merges_into_the_winner(app_ctx, monkeypatch):
    real_commit = db.session.commit
    state = {'raced': False}

    def racing_commit():
        if not state['raced']:
            state['raced'] = True
            # Another request opened a scene here between our read and our write.
            db.session.rollback()
            winner = PlotScene(guild_id=GUILD, channel_id=CHANNEL, start_message_id='400000000000000007')
            winner.plots.append(Plot(role_id=ROLE_B, name='Plot: B'))
            db.session.add(winner)
            real_commit()
            raise IntegrityError('insert', {}, Exception('UNIQUE constraint failed'))
        real_commit()

    monkeypatch.setattr(db.session, 'commit', racing_commit)
    with app_ctx.test_client() as client:
        res = _start(client)

    assert res.status_code == 200
    body = res.get_json()
    assert body['created'] is False
    assert body['scene']['start_message_id'] == '400000000000000007'
    assert sorted(p['role_id'] for p in body['scene']['plots']) == [ROLE_A, ROLE_B]
    assert PlotScene.query.filter_by(channel_id=CHANNEL, status='open').count() == 1


def test_a_renamed_role_keeps_its_scenes(app_ctx):
    with app_ctx.test_client() as client:
        _start(client)
        _end(client)
        _start(client, plots=((ROLE_A, 'Plot: Sunken-Court'),))
        res = client.get(f'/api/plots/{ROLE_A}/scenes', headers=_read_headers())
    body = res.get_json()
    assert body['plot']['name'] == 'Plot: Sunken-Court'
    assert len(body['scenes']) == 2
    assert Plot.query.count() == 1


@pytest.mark.parametrize('patch', [
    {'guildId': 'nope'},
    {'channelId': ''},
    {'startMessageId': '12'},
    {'plots': []},
    {'plots': [{'roleId': 'x', 'name': 'Plot: A'}]},
    {'plots': [{'roleId': ROLE_A, 'name': ''}]},
    {'plots': [{'roleId': str(300000000000000010 + i), 'name': f'Plot: {i}'} for i in range(6)]},
])
def test_start_rejects_bad_input(app_ctx, patch):
    payload = {
        'guildId': GUILD,
        'channelId': CHANNEL,
        'startMessageId': '400000000000000001',
        'plots': [{'roleId': ROLE_A, 'name': 'Plot: A'}],
        **_requester(),
        **patch,
    }
    with app_ctx.test_client() as client:
        res = client.post('/api/plot-scenes/start', headers=_write_headers(), json=payload)
    assert res.status_code == 400
    assert PlotScene.query.count() == 0


# --- end ---

def test_end_closes_the_scene_and_records_participants(app_ctx):
    with app_ctx.test_client() as client:
        _start(client)
        res = _end(client, participants=(
            ('500000000000000001', 'Alice', 12),
            ('500000000000000002', 'Bob', 3),
        ))
    assert res.status_code == 200
    scene = res.get_json()['scene']
    assert scene['status'] == 'closed'
    assert scene['end_message_id'] == '400000000000000099'
    assert scene['end_url'].endswith('/400000000000000099')
    assert scene['closed_by_discord_id'] == STAFF
    assert scene['closed_at']
    assert scene['participants_truncated'] is False
    assert scene['participants'] == [
        {'discord_id': '500000000000000001', 'display_name': 'Alice', 'message_count': 12},
        {'discord_id': '500000000000000002', 'display_name': 'Bob', 'message_count': 3},
    ]


def test_end_records_a_truncated_read(app_ctx):
    with app_ctx.test_client() as client:
        _start(client)
        res = _end(client, truncated=True)
    assert res.get_json()['scene']['participants_truncated'] is True


def test_end_bound_to_a_scene_id_refuses_to_close_its_successor(app_ctx):
    with app_ctx.test_client() as client:
        first = _start(client).get_json()['scene']['id']
        _end(client)
        _start(client, message='400000000000000200')
        res = client.post('/api/plot-scenes/end', headers=_write_headers(), json={
            'channelId': CHANNEL, 'endMessageId': '400000000000000300', 'participants': [],
            'sceneId': first, **_requester(),
        })
    assert res.status_code == 409
    assert PlotScene.query.filter_by(channel_id=CHANNEL, status='open').count() == 1


def test_end_bound_to_the_open_scene_id_closes_it(app_ctx):
    with app_ctx.test_client() as client:
        scene_id = _start(client).get_json()['scene']['id']
        res = client.post('/api/plot-scenes/end', headers=_write_headers(), json={
            'channelId': CHANNEL, 'endMessageId': '400000000000000300', 'participants': [],
            'sceneId': scene_id, **_requester(),
        })
    assert res.status_code == 200
    assert res.get_json()['scene']['status'] == 'closed'


@pytest.mark.parametrize('bound', [True, False])
def test_end_refuses_a_marker_older_than_the_scene_start(app_ctx, bound):
    with app_ctx.test_client() as client:
        scene_id = _start(client, message='400000000000000200').get_json()['scene']['id']
        res = client.post('/api/plot-scenes/end', headers=_write_headers(), json={
            'channelId': CHANNEL, 'endMessageId': '400000000000000199', 'participants': [],
            **({'sceneId': scene_id} if bound else {}), **_requester(),
        })
    assert res.status_code == 400
    scene = PlotScene.query.one()
    assert (scene.status, scene.end_message_id) == ('open', None)
    assert _audit('plot_scene_end') == []


def test_end_accepts_a_marker_equal_to_the_scene_start(app_ctx):
    with app_ctx.test_client() as client:
        _start(client, message='400000000000000200')
        res = _end(client, message='400000000000000200')
    assert res.status_code == 200


def test_end_compares_snowflakes_as_numbers_not_text(app_ctx):
    with app_ctx.test_client() as client:
        # A 17-digit ID is older than an 18-digit one, though it sorts after it as text.
        _start(client, message='400000000000000200')
        res = _end(client, message='90000000000000000')
    assert res.status_code == 400


def test_end_with_no_open_scene_is_404(app_ctx):
    with app_ctx.test_client() as client:
        res = _end(client)
    assert res.status_code == 404


def test_end_only_closes_the_scene_in_that_channel(app_ctx):
    with app_ctx.test_client() as client:
        _start(client)
        _start(client, channel=OTHER_CHANNEL)
        _end(client)
    assert PlotScene.query.filter_by(channel_id=OTHER_CHANNEL).one().status == 'open'


def test_a_channel_can_start_again_after_its_scene_closes(app_ctx):
    with app_ctx.test_client() as client:
        _start(client)
        _end(client)
        res = _start(client, message='400000000000000200')
    assert res.status_code == 201
    assert PlotScene.query.filter_by(channel_id=CHANNEL).count() == 2


# --- authorization and audit ---

def _audit(action_type):
    return [(row.staff_user, row.target_character, row.details) for row in DbAuditLog.query.filter_by(action_type=action_type)]


@pytest.mark.parametrize('path, body', [
    ('/api/plot-scenes/start', {'guildId': GUILD, 'channelId': CHANNEL, 'startMessageId': '400000000000000001',
                                'plots': [{'roleId': ROLE_A, 'name': 'Plot: Drowned-Court'}]}),
    ('/api/plot-scenes/end', {'channelId': CHANNEL, 'endMessageId': '400000000000000099', 'participants': []}),
    (f'/api/plots/{ROLE_A}/export', {'title': 'Drowned Court', 'bodyMarkdown': '# x'}),
])
def test_write_endpoints_refuse_a_non_staff_requester_even_with_the_write_token(app_ctx, path, body):
    with app_ctx.test_client() as client:
        _start(client)
        res = client.post(path, headers=_write_headers(), json={
            **body, 'requesterDiscordId': '500000000000000001', 'requesterDiscordName': 'player',
        })
    assert res.status_code == 403
    assert PlotScene.query.filter_by(status='open').count() == 1
    assert WikiPage.query.count() == 0


def test_test_mode_cannot_stand_in_a_non_staff_actor_for_plot_writes(app_ctx):
    with app_ctx.test_client() as client:
        res = client.post('/api/plot-scenes/start', headers=_write_headers(), json={
            'guildId': GUILD, 'channelId': CHANNEL, 'startMessageId': '400000000000000001',
            'plots': [{'roleId': ROLE_A, 'name': 'Plot: Drowned-Court'}],
            'requesterDiscordId': '500000000000000001', 'testMode': '1', 'testAsDiscordId': STAFF,
        })
    assert res.status_code == 403


def test_every_plot_mutation_writes_an_audit_entry(app_ctx):
    with app_ctx.test_client() as client:
        _start(client)
        _start(client, plots=((ROLE_A, 'Plot: Drowned-Court'), (ROLE_B, 'Plot: Maelstrom')))
        _start(client, plots=((ROLE_A, 'Plot: Drowned-Court'),))  # nothing new: no entry
        _end(client, participants=(('500000000000000001', 'Alice', 12),))
        _export(client)
        _export(client)
    scene_id = PlotScene.query.one().id
    assert _audit('plot_scene_start') == [
        ('storyteller', f'plot-scene:{scene_id}', f'Opened scene in channel {CHANNEL}: Plot: Drowned-Court'),
    ]
    assert _audit('plot_scene_add_plots') == [
        ('storyteller', f'plot-scene:{scene_id}', f'Added plots to open scene in channel {CHANNEL}: Plot: Maelstrom'),
    ]
    assert _audit('plot_scene_end') == [
        ('storyteller', f'plot-scene:{scene_id}',
         f'Closed scene in channel {CHANNEL} (Plot: Drowned-Court, Plot: Maelstrom): 1 participant(s)'),
    ]
    slug = WikiPage.query.one().slug
    assert _audit('plot_export_create') == [
        ('storyteller', 'plot:Plot: Drowned-Court', f'Exported plot scenes to new draft wiki page {slug}'),
    ]
    assert _audit('plot_export_update') == [
        ('storyteller', 'plot:Plot: Drowned-Court', f'Re-exported plot scenes to wiki page {slug} (status draft)'),
    ]


# --- reads ---

def test_open_scene_lookup_finds_only_an_open_scene_in_that_channel(app_ctx):
    with app_ctx.test_client() as client:
        before = client.get(f'/api/plot-scenes/open?channelId={CHANNEL}', headers=_read_headers())
        _start(client)
        during = client.get(f'/api/plot-scenes/open?channelId={CHANNEL}', headers=_read_headers())
        elsewhere = client.get(f'/api/plot-scenes/open?channelId={OTHER_CHANNEL}', headers=_read_headers())
        _end(client)
        after = client.get(f'/api/plot-scenes/open?channelId={CHANNEL}', headers=_read_headers())
        bad = client.get('/api/plot-scenes/open?channelId=nope', headers=_read_headers())
    assert before.get_json() == {'scene': None}
    assert during.get_json()['scene']['start_message_id'] == '400000000000000001'
    assert elsewhere.get_json() == {'scene': None}
    assert after.get_json() == {'scene': None}
    assert bad.status_code == 400


def test_plot_list_counts_a_scene_under_each_of_its_plots(app_ctx):
    with app_ctx.test_client() as client:
        _start(client, plots=((ROLE_A, 'Plot: A'), (ROLE_B, 'Plot: B')))
        _end(client)
        _start(client, channel=OTHER_CHANNEL, plots=((ROLE_A, 'Plot: A'),))
        res = client.get('/api/plots', headers=_read_headers())
    assert res.status_code == 200
    plots = {p['role_id']: p for p in res.get_json()['plots']}
    assert (plots[ROLE_A]['scene_count'], plots[ROLE_A]['open_scene_count']) == (2, 1)
    assert (plots[ROLE_B]['scene_count'], plots[ROLE_B]['open_scene_count']) == (1, 0)


def test_timeline_is_oldest_first_with_participants(app_ctx):
    with app_ctx.test_client() as client:
        _start(client, message='400000000000000001')
        _end(client, participants=(('500000000000000001', 'Alice', 4),))
        _start(client, channel=OTHER_CHANNEL, message='400000000000000300')
        res = client.get(f'/api/plots/{ROLE_A}/scenes', headers=_read_headers())
    scenes = res.get_json()['scenes']
    assert [s['start_message_id'] for s in scenes] == ['400000000000000001', '400000000000000300']
    assert [s['status'] for s in scenes] == ['closed', 'open']
    assert scenes[0]['participants'][0]['display_name'] == 'Alice'


def test_timeline_for_an_unknown_plot_is_empty_not_404(app_ctx):
    with app_ctx.test_client() as client:
        res = client.get(f'/api/plots/{ROLE_A}/scenes', headers=_read_headers())
    assert res.status_code == 200
    assert res.get_json() == {'plot': None, 'scenes': []}


# --- export ---

def test_first_export_creates_a_draft_page(app_ctx):
    with app_ctx.test_client() as client:
        _start(client)
        res = _export(client)
    assert res.status_code == 201
    body = res.get_json()
    assert body == {'status': 'created', 'slug': 'plot-scenes-drowned-court', 'page_status': 'draft'}
    page = WikiPage.query.filter_by(slug='plot-scenes-drowned-court').one()
    assert (page.status, page.category, page.source) == ('draft', 'plotlines', 'plot-export')
    assert page.body_markdown == '## Scene 1\n\ntext'
    assert Plot.query.one().wiki_slug == 'plot-scenes-drowned-court'


def test_re_export_replaces_the_body_and_keeps_a_published_status(app_ctx):
    with app_ctx.test_client() as client:
        _start(client)
        _export(client)
        page = WikiPage.query.one()
        page.status = 'active'
        db.session.commit()
        res = _export(client, body='new body')
    assert res.status_code == 200
    assert res.get_json() == {'status': 'updated', 'slug': 'plot-scenes-drowned-court', 'page_status': 'active'}
    page = WikiPage.query.one()
    assert (page.status, page.body_markdown) == ('active', 'new body')


def test_export_leaves_a_locked_page_alone(app_ctx):
    with app_ctx.test_client() as client:
        _start(client)
        _export(client)
        page = WikiPage.query.one()
        page.sync_locked = True
        db.session.commit()
        res = _export(client, body='new body')
    assert res.status_code == 423
    assert res.get_json()['slug'] == 'plot-scenes-drowned-court'
    assert WikiPage.query.one().body_markdown == '## Scene 1\n\ntext'


def test_a_renamed_plot_updates_the_same_page(app_ctx):
    with app_ctx.test_client() as client:
        _start(client)
        _export(client)
        res = _export(client, title='Sunken-Court')
    assert res.get_json()['slug'] == 'plot-scenes-drowned-court'
    assert WikiPage.query.count() == 1
    assert WikiPage.query.one().title == 'Sunken-Court'


def test_export_does_not_take_over_an_existing_page_with_the_same_slug(app_ctx):
    db.session.add(WikiPage(slug='plot-scenes-drowned-court', title='Hand-written', body_markdown='keep me'))
    db.session.commit()
    with app_ctx.test_client() as client:
        _start(client)
        res = _export(client)
    assert res.get_json()['slug'] == 'plot-scenes-drowned-court-2'
    assert WikiPage.query.filter_by(slug='plot-scenes-drowned-court').one().body_markdown == 'keep me'


def test_export_for_a_plot_with_no_scenes_is_404(app_ctx):
    with app_ctx.test_client() as client:
        res = _export(client)
    assert res.status_code == 404
    assert WikiPage.query.count() == 0


# --- auth and config ---

@pytest.mark.parametrize('method,path', [
    ('post', '/api/plot-scenes/start'),
    ('post', '/api/plot-scenes/end'),
    ('get', f'/api/plot-scenes/open?channelId={CHANNEL}'),
    ('get', '/api/plots'),
    ('get', f'/api/plots/{ROLE_A}/scenes'),
    ('post', f'/api/plots/{ROLE_A}/export'),
])
def test_endpoints_refuse_requests_without_a_token(app_ctx, method, path):
    with app_ctx.test_client() as client:
        res = getattr(client, method)(path, json={} if method == 'post' else None)
    assert res.status_code == 401


@pytest.mark.parametrize('path', [
    '/api/plot-scenes/start',
    '/api/plot-scenes/end',
    f'/api/plots/{ROLE_A}/export',
])
def test_write_endpoints_refuse_the_read_token(app_ctx, path):
    headers = {**_write_headers(), 'Authorization': 'Bearer read-token'}
    with app_ctx.test_client() as client:
        res = client.post(path, headers=headers, json={})
    assert res.status_code in (401, 403)


def test_bot_config_carries_the_plot_role_prefix(app_ctx):
    with app_ctx.test_client() as client:
        unset = client.get('/api/bot-config', headers=_read_headers()).get_json()
        db.session.add(AppSetting(key='BOT_PLOT_ROLE_PREFIX', value='Story: '))
        db.session.commit()
        overridden = client.get('/api/bot-config', headers=_read_headers()).get_json()
    # Unset is null: the bot falls back to its own default, "Plot:".
    assert unset['plotRolePrefix'] is None
    assert overridden['plotRolePrefix'] == 'Story:'


# --- Settings page ---

def test_plot_role_prefix_is_editable_and_saved_as_a_raw_string():
    from app.app_settings import EDITABLE_KEYS
    from tests.test_activity_category_settings import _set_session, _settings_app

    assert 'BOT_PLOT_ROLE_PREFIX' in EDITABLE_KEYS
    app = _settings_app()
    with app.test_client() as client:
        _set_session(client, '12345')
        res = client.post(
            '/settings/update',
            data={'key': 'BOT_PLOT_ROLE_PREFIX', 'value': 'Story:', 'action': 'update', 'section': 'bot-channels'},
        )
        assert res.status_code in (302, 303)
        page = client.get('/settings/?section=bot-channels')

    with app.app_context():
        assert db.session.get(AppSetting, 'BOT_PLOT_ROLE_PREFIX').value == 'Story:'
    assert page.status_code == 200
    assert 'Plot Scenes: plot role prefix' in page.get_data(as_text=True)
