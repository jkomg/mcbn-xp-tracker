"""Google Cloud Storage helpers for wiki image mirroring."""

from __future__ import annotations

import logging
import os
import re
import threading
from urllib.parse import urlparse

logger = logging.getLogger(__name__)

# Discord CDN hostnames whose URLs expire
_DISCORD_CDN_HOSTS = {'cdn.discordapp.com', 'media.discordapp.net'}

_GCS_PUBLIC_BASE = 'https://storage.googleapis.com'


def is_discord_cdn_url(url: str) -> bool:
    if not url:
        return False
    try:
        return urlparse(url).hostname in _DISCORD_CDN_HOSTS
    except Exception:
        return False


def is_gcs_url(url: str, bucket: str) -> bool:
    if not url:
        return False
    return url.startswith(f'{_GCS_PUBLIC_BASE}/{bucket}/')


def _ext_from_url(url: str) -> str:
    path = urlparse(url).path
    _, ext = os.path.splitext(path)
    ext = ext.split('?')[0].lower()
    return ext if ext in ('.jpg', '.jpeg', '.png', '.gif', '.webp') else '.jpg'


_client_lock = threading.Lock()
_clients: dict[tuple[str, str], object] = {}


def _storage_client(credentials_json: str = '', credentials_file: str = ''):
    """One storage.Client per credential set, per process.

    A wiki sync posts a few hundred pages in a row, and building a fresh client
    (and its HTTP session and connection pool) for every image is what pushed
    prod over 512 MiB every morning: Cloud Run OOM-killed it daily ~09:00 UTC
    from 2026-10-22 on, mid-sync.
    """
    key = (credentials_json, credentials_file)
    with _client_lock:
        client = _clients.get(key)
        if client is None:
            client = _clients[key] = _new_client(credentials_json, credentials_file)
        return client


def _new_client(credentials_json: str, credentials_file: str):
    from google.cloud import storage as _gcs
    from google.oauth2 import service_account as _sa
    import json as _json

    scopes = ['https://www.googleapis.com/auth/devstorage.read_write']
    if credentials_json:
        info = _json.loads(credentials_json)
        creds = _sa.Credentials.from_service_account_info(info, scopes=scopes)
    elif credentials_file and os.path.exists(credentials_file):
        creds = _sa.Credentials.from_service_account_file(credentials_file, scopes=scopes)
    else:
        # Fall back to application default credentials (works on Cloud Run)
        creds = None
    return _gcs.Client(credentials=creds)


def mirror_to_gcs(
    url: str,
    slug: str,
    bucket_name: str,
    credentials_json: str = '',
    credentials_file: str = '',
    object_prefix: str = 'wiki-covers',
    skip_if_exists: bool = False,
) -> str:
    """Download *url* from Discord CDN and upload to GCS. Returns the public GCS URL.

    With *skip_if_exists*, an object already at the target name is taken as this
    image and nothing is downloaded. Only safe when the object name is derived
    from the image itself (see _stable_image_key), not from the page.

    Falls back to the original *url* on any error so the caller can still save.
    """
    if not url or not is_discord_cdn_url(url):
        return url

    try:
        import requests as _requests

        client = _storage_client(credentials_json, credentials_file)
        bucket = client.bucket(bucket_name)

        ext = _ext_from_url(url)
        # Sanitize slug for use as an object name
        safe_slug = re.sub(r'[^a-z0-9\-_]', '-', slug.lower())
        object_name = f'{object_prefix}/{safe_slug}{ext}'
        gcs_url = f'{_GCS_PUBLIC_BASE}/{bucket_name}/{object_name}'
        blob = bucket.blob(object_name)

        if skip_if_exists:
            try:
                if blob.exists():
                    return gcs_url
            except Exception as exc:
                # Can't tell; upload as before rather than keep a dying CDN link.
                logger.warning('GCS exists check failed for %s: %s', object_name, exc)

        with _requests.get(url, timeout=30) as resp:
            resp.raise_for_status()
            content_type = resp.headers.get('Content-Type', 'image/jpeg').split(';')[0].strip()
            blob.upload_from_string(resp.content, content_type=content_type)

        logger.info('Mirrored %s → %s', url, gcs_url)
        return gcs_url

    except Exception as exc:
        logger.warning('GCS mirror failed for slug=%s: %s', slug, exc)
        return url


_MARKDOWN_IMAGE_RE = re.compile(r'!\[([^\]]*)\]\((https?://[^)\s]+)\)')


def _stable_image_key(url: str) -> str:
    """Hash the URL path (stable) rather than the full URL (its signature
    query params rotate on every re-fetch), so re-syncing the same Discord
    attachment reuses the same GCS object instead of re-uploading it."""
    import hashlib

    path = urlparse(url).path
    # A dedup key, not a security use of SHA-1. The digest must stay SHA-1: it
    # names objects already in the bucket, and any other hash would orphan them
    # and re-upload every mirrored image (#493).
    return hashlib.sha1(path.encode(), usedforsecurity=False).hexdigest()[:16]


def mirror_markdown_images(markdown: str, slug: str, config) -> str:
    """Mirror any Discord CDN image links embedded in markdown image syntax
    (`![](url)`) to permanent GCS storage, rewriting the markdown in place.

    Synced wiki pages embed Discord message attachments this way (see
    apps/bot/src/scripts/notionSync/wikiSyncHelpers.ts), and those signed
    CDN URLs expire in ~24-48h just like cover images — this covers the
    same failure mode for inline body images.
    """
    if not markdown or not _MARKDOWN_IMAGE_RE.search(markdown):
        return markdown

    bucket_name = config.get('GCS_BUCKET_NAME', 'mcbn-wiki-images')
    credentials_json = config.get('GOOGLE_CREDENTIALS_JSON', '')
    credentials_file = config.get('GOOGLE_CREDENTIALS_FILE', '')

    def _replace(match: 're.Match[str]') -> str:
        alt, url = match.group(1), match.group(2)
        if not is_discord_cdn_url(url):
            return match.group(0)
        mirrored = mirror_to_gcs(
            url=url,
            slug=_stable_image_key(url),
            bucket_name=bucket_name,
            credentials_json=credentials_json,
            credentials_file=credentials_file,
            object_prefix=f'wiki-body/{re.sub(r"[^a-z0-9\-_]", "-", slug.lower())}',
            skip_if_exists=True,
        )
        return f'![{alt}]({mirrored})'

    return _MARKDOWN_IMAGE_RE.sub(_replace, markdown)


def resolve_cover_url(url: str, slug: str, config) -> str:
    """Resolve a wiki page's cover image URL for permanent storage.

    Discord CDN URLs are signed and expire (~24-48h), so any cover image
    left pointing at cdn.discordapp.com/media.discordapp.net will go dead.
    This mirrors those to GCS; non-Discord URLs pass through unchanged.

    *config* is a Flask app config (or any object with .get()) providing
    GCS_BUCKET_NAME, GOOGLE_CREDENTIALS_JSON, GOOGLE_CREDENTIALS_FILE.
    """
    if not url or not is_discord_cdn_url(url):
        return url
    # Keyed by page and image, so a re-sync of an unchanged cover is one exists
    # check instead of a download and upload, and a changed cover gets a new
    # object rather than overwriting one a cached page may still show.
    return mirror_to_gcs(
        url=url,
        slug=f'{slug}-{_stable_image_key(url)}',
        bucket_name=config.get('GCS_BUCKET_NAME', 'mcbn-wiki-images'),
        credentials_json=config.get('GOOGLE_CREDENTIALS_JSON', ''),
        credentials_file=config.get('GOOGLE_CREDENTIALS_FILE', ''),
        skip_if_exists=True,
    )
