"""A stand-in for the browser's approve form (#475).

The review pages render a `reviewed_fingerprint` of the draft they show and the
approve routes refuse a post without a matching one. `approve_post` posts like
that form: it adds the fingerprint of the draft as stored right now, unless the
test passes its own (a stale or wrong one). A test about a *missing* fingerprint
uses a plain `client.post`.
"""
import re

_APPROVE = re.compile(r'/cc-admin/(?:drafts|sheet-imports)/([^/]+)/approve$')


def approve_post(client, url, data=None, **kwargs):
    from app.blueprints.cc_admin import review_fingerprint
    from app.db import CharacterDraft, db

    data = dict(data or {})
    if 'reviewed_fingerprint' not in data:
        with client.application.app_context():
            draft = db.session.get(CharacterDraft, _APPROVE.search(url).group(1))
            if draft is not None:
                data['reviewed_fingerprint'] = review_fingerprint(draft)
    return client.post(url, data=data, **kwargs)
