"""Which Chronicle Wiki page is a character's page, for the screens that list characters.

A character's page is the page in the ``characters`` wiki category whose title is the
character's name. The wiki itself joins the two the same way (``wiki._character_page_statuses``
reads a page's roster status from its title); this module is the other direction, used by
the roster, My Characters and the character pages to link to the page and to say whether
it has a portrait.

* Names are compared with ``name_key`` (NFKC + casefold + strip), never SQL ``lower()`` or
  Python ``.lower()`` equality: ``lower('Éva')`` is ``Éva`` in SQLite and libsql (#602).
  ``name_matches`` answers one name per query; these screens look up a whole roster, so
  the category is read once and matched in memory with the same key.
* A name that matches no page, or more than one page, has no page here. Ambiguous means
  none: a link to the wrong character's page is worse than no link.
* Two characters can share a key (``Éva`` and ``éva``). Then only a page spelt exactly like
  the character's own name is theirs, the rule ``name_match.assign_names`` applies to the
  aggregate readers.
* Players are only linked to pages they can open (``active`` or ``upcoming``). Staff can
  open every status, so a staff viewer is linked to a draft or archived page too.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from typing import Iterable, NamedTuple

from flask import url_for
from sqlalchemy import func

from app.db import WikiPage, db
from app.name_match import name_key, roster_names

CHARACTERS_CATEGORY = 'characters'

# Mirrors wiki.WIKI_PUBLIC_STATUSES (what a player can open). Kept in step by a test
# rather than imported, so this module does not pull the wiki blueprint in.
PLAYER_VISIBLE_STATUSES = ('active', 'upcoming')


class CharacterWikiPage(NamedTuple):
    slug: str
    title: str
    status: str
    has_cover: bool


class CharacterWikiPages:
    """The ``characters`` wiki pages a viewer can see, read once and matched by name.

    ``is_staff=False`` keeps only the pages a player can open. ``roster`` is the list of
    roster names the caller already holds; without it the names are read on first use.
    """

    def __init__(self, *, is_staff: bool, roster: Iterable[str] | None = None):
        query = db.session.query(
            WikiPage.slug,
            WikiPage.title,
            WikiPage.status,
            func.coalesce(func.length(WikiPage.cover_image_url), 0).label('cover_len'),
        ).filter(WikiPage.category == CHARACTERS_CATEGORY)
        if not is_staff:
            query = query.filter(WikiPage.status.in_(PLAYER_VISIBLE_STATUSES))
        self._by_key: dict[str, list[CharacterWikiPage]] = defaultdict(list)
        for slug, title, status, cover_len in query.all():
            if isinstance(title, str):
                self._by_key[name_key(title)].append(
                    CharacterWikiPage(slug, title, status or '', bool(cover_len)))
        self._roster = None if roster is None else list(roster)
        self._roster_keys: Counter[str] | None = None

    def _shares_key(self, key: str) -> bool:
        if self._roster_keys is None:
            if self._roster is None:
                self._roster = roster_names()
            self._roster_keys = Counter(name_key(n) for n in self._roster)
        return self._roster_keys[key] > 1

    def page_for(self, name: str) -> CharacterWikiPage | None:
        """The one page that is `name`'s, or None for no page and for an ambiguous one."""
        key = name_key(name)
        pages = self._by_key.get(key) if key else None
        if not pages:
            return None
        if self._shares_key(key):
            pages = [p for p in pages if p.title == name]
        return pages[0] if len(pages) == 1 else None

    def url_for(self, name: str) -> str | None:
        """The wiki page's address (``wiki.page``), or None. Needs a request context."""
        page = self.page_for(name)
        return url_for('wiki.page', slug=page.slug) if page else None

    def portrait_status(self, name: str) -> str:
        """'yes' (page with a cover image), 'no' (page without one), 'none' (no page)."""
        page = self.page_for(name)
        if page is None:
            return 'none'
        return 'yes' if page.has_cover else 'no'
