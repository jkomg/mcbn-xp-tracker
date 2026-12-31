"""A stand-in for the browser's living-sheet editor form.

The editor renders a `loaded_sheet` token of the sheet it shows, and a save or delete
without a matching one is refused. `edit_sheet_post` posts like that form, with the token of
the sheet as stored right now.
"""


def editor_token(client, name):
    from app.blueprints.roster import _sheet_token
    from app.db import CharacterDraft
    from app.name_match import find_character

    with client.application.app_context():
        return _sheet_token(CharacterDraft.query.filter_by(
            roster_character_id=find_character(name).id, status='approved').first())


def edit_sheet_post(client, name, data):
    return client.post(f'/roster/{name}/edit-sheet',
                       data={'loaded_sheet': editor_token(client, name), **data})
