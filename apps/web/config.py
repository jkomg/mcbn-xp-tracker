import os
import secrets
from datetime import timedelta
from dotenv import load_dotenv

load_dotenv()


class Config:
    DEBUG = os.environ.get('FLASK_DEBUG', 'false').lower() in ('true', '1', 'yes')
    # No literal fallback: this repo is public, so a hardcoded default would be a
    # published session-signing key, and a missing FLASK_SECRET_KEY in production
    # would silently let anyone forge a session for any Discord ID. A random
    # per-process key fails closed instead -- sessions simply do not survive a
    # restart, which is visible, rather than trusted cookies nobody can detect.
    SECRET_KEY = os.environ.get('FLASK_SECRET_KEY') or secrets.token_hex(32)
    # True when the key above was generated rather than configured. create_app()
    # refuses to serve in that state: gunicorn runs 2 workers without --preload and
    # Cloud Run runs up to 2 instances, so a generated key differs per worker and
    # per instance, and sessions would fail intermittently rather than simply not
    # persist. See test_secret_key_fallback.py.
    SECRET_KEY_IS_EPHEMERAL = not os.environ.get('FLASK_SECRET_KEY')
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = os.environ.get('SESSION_COOKIE_SAMESITE', 'Lax')
    SESSION_COOKIE_SECURE = os.environ.get(
        'SESSION_COOKIE_SECURE', 'false' if DEBUG else 'true'
    ).lower() in ('true', '1', 'yes')
    REMEMBER_COOKIE_SECURE = SESSION_COOKIE_SECURE
    PERMANENT_SESSION_LIFETIME = timedelta(
        seconds=int(os.environ.get('SESSION_LIFETIME_SECONDS', '43200'))
    )
    WTF_CSRF_TIME_LIMIT = None
    GOOGLE_CREDENTIALS_FILE = os.environ.get(
        'GOOGLE_CREDENTIALS_FILE', 'credentials/service-account.json'
    )
    # For Cloud Run: service-account JSON passed as env var instead of file
    GOOGLE_CREDENTIALS_JSON = os.environ.get('GOOGLE_CREDENTIALS_JSON', '')

    # GCS bucket for permanent wiki image storage
    GCS_BUCKET_NAME = os.environ.get('GCS_BUCKET_NAME', 'mcbn-wiki-images')
    SPREADSHEET_ID = os.environ.get('SPREADSHEET_ID', '')
    DISCORD_WEBHOOK_URL = os.environ.get('DISCORD_WEBHOOK_URL', '')

    # CARTO basemap key for the atlas (#497). Unset/empty: the atlas draws no
    # street map at all (keyless CARTO tiles only return a watermark).
    CARTO_BASEMAP_KEY = os.environ.get('CARTO_BASEMAP_KEY', '').strip()

    # GCP project the Cloud Run web service deploys to (see deploy.sh) — used
    # only to build "View in Cloud Logs" deep links from Error Alerts.
    GCP_PROJECT_ID = os.environ.get('GCP_PROJECT_ID', 'mcbn-xp-tracker')

    # Discord OAuth2
    DISCORD_CLIENT_ID = os.environ.get('DISCORD_CLIENT_ID', '')
    DISCORD_CLIENT_SECRET = os.environ.get('DISCORD_CLIENT_SECRET', '')
    DISCORD_REDIRECT_URI = os.environ.get(
        'DISCORD_REDIRECT_URI', 'http://127.0.0.1:5001/auth/callback'
    )
    # Comma-separated list of Discord user IDs allowed staff access
    _allowed_ids = os.environ.get('ALLOWED_DISCORD_IDS', '')
    ALLOWED_DISCORD_IDS = set(
        uid.strip() for uid in _allowed_ids.split(',') if uid.strip()
    )
    # Comma-separated list of Discord user IDs allowed to edit Settings
    _admin_ids = os.environ.get('SETTINGS_ADMIN_DISCORD_IDS', '')
    SETTINGS_ADMIN_DISCORD_IDS = set(
        uid.strip() for uid in _admin_ids.split(',') if uid.strip()
    )
    # Separate owner allowlist for the Cloud Spend pane. Keep this narrower
    # than Settings admins because it exposes personal billing-account data.
    _cloud_spend_admin_ids = os.environ.get('CLOUD_SPEND_ADMIN_DISCORD_IDS', '')
    CLOUD_SPEND_ADMIN_DISCORD_IDS = set(
        uid.strip() for uid in _cloud_spend_admin_ids.split(',') if uid.strip()
    )
    CLOUD_SPEND_BILLING_PROJECT_ID = os.environ.get(
        'CLOUD_SPEND_BILLING_PROJECT_ID', GCP_PROJECT_ID
    )
    # Fully-qualified BigQuery Billing Export table: project.dataset.table.
    CLOUD_SPEND_BILLING_TABLE = os.environ.get('CLOUD_SPEND_BILLING_TABLE', '')
    CLOUD_SPEND_CACHE_TTL_SECONDS = int(
        os.environ.get('CLOUD_SPEND_CACHE_TTL_SECONDS', '21600')
    )
    CLOUD_SPEND_MAX_BYTES_BILLED = int(
        os.environ.get('CLOUD_SPEND_MAX_BYTES_BILLED', '1000000000')
    )
    CLOUD_SPEND_HTTP_TIMEOUT_SECONDS = float(
        os.environ.get('CLOUD_SPEND_HTTP_TIMEOUT_SECONDS', '25')
    )

    # Cache TTL in seconds for Google Sheets reads
    SHEETS_CACHE_TTL = int(os.environ.get('SHEETS_CACHE_TTL', '30'))
    SHEETS_VALIDATE_HEADERS_ON_STARTUP = os.environ.get(
        'SHEETS_VALIDATE_HEADERS_ON_STARTUP', 'false'
    ).lower() in ('true', '1', 'yes')
    SHEETS_STARTUP_MAX_RETRIES = int(
        os.environ.get('SHEETS_STARTUP_MAX_RETRIES', '5')
    )
    SHEETS_STARTUP_RETRY_BASE_SECONDS = float(
        os.environ.get('SHEETS_STARTUP_RETRY_BASE_SECONDS', '1.5')
    )
    # Per-request timeout for the Google Sheets HTTP client. Without this, a
    # slow/degraded Google API response hangs indefinitely rather than
    # failing fast into the startup retry loop above.
    SHEETS_HTTP_TIMEOUT_SECONDS = float(
        os.environ.get('SHEETS_HTTP_TIMEOUT_SECONDS', '15')
    )

    # Shared bearer token for bot-facing API endpoints
    WEB_APP_API_TOKEN = os.environ.get('WEB_APP_API_TOKEN', '')
    WEB_APP_API_READ_TOKEN = os.environ.get('WEB_APP_API_READ_TOKEN', '')
    WEB_APP_API_WRITE_TOKEN = os.environ.get('WEB_APP_API_WRITE_TOKEN', '')

    # Optional replay protection for bot write endpoints (/api/claims, /api/spends)
    BOT_API_REPLAY_PROTECTION_ENABLED = os.environ.get(
        'BOT_API_REPLAY_PROTECTION_ENABLED', 'false'
    ).lower() in ('true', '1', 'yes')
    BOT_API_REPLAY_WINDOW_SECONDS = int(
        os.environ.get('BOT_API_REPLAY_WINDOW_SECONDS', '300')
    )
    BOT_API_NONCE_TTL_SECONDS = int(
        os.environ.get('BOT_API_NONCE_TTL_SECONDS', '600')
    )
    BOT_API_NONCE_CACHE_SIZE = int(
        os.environ.get('BOT_API_NONCE_CACHE_SIZE', '10000')
    )
    BOT_WIKI_SYNC_STALE_AFTER_SECONDS = int(
        os.environ.get('BOT_WIKI_SYNC_STALE_AFTER_SECONDS', '3600')
    )

    # Optional auto-generation of the next play period.
    AUTO_CREATE_PERIODS_ENABLED = os.environ.get(
        'AUTO_CREATE_PERIODS_ENABLED', 'false'
    ).lower() in ('true', '1', 'yes')
    AUTO_CREATE_PERIODS_OPEN_LEAD_DAYS = int(
        os.environ.get('AUTO_CREATE_PERIODS_OPEN_LEAD_DAYS', '1')
    )
    AUTO_CREATE_PERIODS_DEFAULT_LENGTH_DAYS = int(
        os.environ.get('AUTO_CREATE_PERIODS_DEFAULT_LENGTH_DAYS', '14')
    )
    AUTO_CREATE_PERIODS_DEFAULT_GAP_DAYS = int(
        os.environ.get('AUTO_CREATE_PERIODS_DEFAULT_GAP_DAYS', '0')
    )

    # Character-creation rollout gate. Defaults to off so the feature stays
    # dark on deploy; flip it in Settings (no redeploy) when ready.
    # off | staff | everyone — see app/cc_access.py.
    CHARACTER_CREATION_MODE = os.environ.get(
        'CHARACTER_CREATION_MODE', 'off'
    ).strip().lower()
    CHARACTER_CREATION_PILOT_DISCORD_IDS = os.environ.get(
        'CHARACTER_CREATION_PILOT_DISCORD_IDS', ''
    )

    # Database (SQLite for local dev, Turso/libSQL for production)
    # libsql-experimental is a DB-API driver, not a SQLAlchemy dialect.
    # When DATABASE_URL is a libsql URL, store the real URL in TURSO_CONNECT_URL
    # and point SQLAlchemy at pysqlite (same SQL dialect, real connection via creator).
    _raw_db_url = os.environ.get('DATABASE_URL', 'sqlite:///data/db.sqlite')
    TURSO_AUTH_TOKEN = os.environ.get('TURSO_AUTH_TOKEN', '')
    if _raw_db_url.startswith('libsql'):
        SQLALCHEMY_DATABASE_URI = 'sqlite+pysqlite:///:memory:'
        TURSO_CONNECT_URL = _raw_db_url.replace('libsql+https://', 'https://').replace('libsql://', 'https://')
    else:
        # Resolve relative sqlite paths to absolute so SQLite and mkdir agree on the location.
        if _raw_db_url.startswith('sqlite:///') and not _raw_db_url.startswith('sqlite:////'):
            _db_rel = _raw_db_url[len('sqlite:///'):]
            _db_abs = os.path.join(os.path.dirname(os.path.abspath(__file__)), _db_rel)
            SQLALCHEMY_DATABASE_URI = 'sqlite:///' + _db_abs
        else:
            SQLALCHEMY_DATABASE_URI = _raw_db_url
        TURSO_CONNECT_URL = ''
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    # Whether create_app() should build/migrate the schema itself.
    #
    # entrypoint.sh already runs `flask db upgrade` before starting gunicorn, and
    # then unsets this for the gunicorn exec: without that, every worker repeats
    # the whole thing against the same remote database on the startup path, for
    # no benefit. Left on by default so `flask run`, tests, and fresh installs
    # keep working unchanged -- a fresh database is still built by db.create_all()
    # in the entrypoint's own create_app() call.
    RUN_DB_MIGRATIONS_ON_STARTUP = os.environ.get(
        'RUN_DB_MIGRATIONS_ON_STARTUP', 'true'
    ).strip().lower() not in ('false', '0', 'no')

    # Local-only diagnostics page (launchd/logs/access tail).
    LOCAL_STATUS_ENABLED = os.environ.get(
        'LOCAL_STATUS_ENABLED', 'false'
    ).lower() in ('true', '1', 'yes')
    LOCAL_STATUS_ACCESS_LOG_FILE = os.environ.get(
        'LOCAL_STATUS_ACCESS_LOG_FILE', '.run/logs/access.log'
    )
    LOCAL_STATUS_LOG_LINES = int(
        os.environ.get('LOCAL_STATUS_LOG_LINES', '120')
    )
