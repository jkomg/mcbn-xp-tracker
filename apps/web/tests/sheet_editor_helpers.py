"""Shared helpers for tests that post to the staff sheet editor's forms (#643, #644).

Every form on /roster/<name>/edit-sheet carries the sheet it was drawn from: the
draft id and a fingerprint of the stored JSON. ``sheet_fields`` reads the pair for
the sheet as stored now, which is what a form drawn right now would carry.
"""
import html
import re

from app.blueprints.cc_admin import review_fingerprint
from app.db import CharacterDraft
from app.name_match import find_character

NO_SHEET_FINGERPRINT = 'no-sheet'


def sheet_fields(app, name):
    """The hidden fields the editor's forms carry for ``name``'s sheet as stored now."""
    with app.app_context():
        row = find_character(name)
        draft = row and CharacterDraft.query.filter_by(roster_character_id=row.id, status='approved').first()
        if not draft:
            return {'draft_id': '', 'reviewed_fingerprint': NO_SHEET_FINGERPRINT}
        return {'draft_id': draft.id, 'reviewed_fingerprint': review_fingerprint(draft)}


def edit_sheet_post(client, name, data):
    """Post the editor's save (or delete) form as drawn from the sheet stored now."""
    return client.post(f'/roster/{name}/edit-sheet',
                       data={**sheet_fields(client.application, name), **data})


def page_fields(page_html, form_marker=None):
    """The ``draft_id`` and ``reviewed_fingerprint`` values in the first form of ``page_html``
    (or the first after ``form_marker``), read from the page as a browser would."""
    start = page_html.index(form_marker) if form_marker else 0
    tail = page_html[start:]
    fields = {}
    for key in ('draft_id', 'reviewed_fingerprint'):
        match = re.search(rf'<input type="hidden" name="{key}" value="([^"]*)"', tail)
        assert match, f'no {key} field in the page after {form_marker!r}'
        fields[key] = html.unescape(match.group(1))
    return fields


def textarea_text(page_html):
    """The sheet JSON the editor's textarea holds."""
    match = re.search(r'<textarea[^>]*name="sheet_json"[^>]*>(.*?)</textarea>', page_html, re.S)
    assert match, 'no sheet_json textarea'
    return html.unescape(match.group(1))
