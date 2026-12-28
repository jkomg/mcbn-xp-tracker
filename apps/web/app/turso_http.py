"""Minimal DBAPI-2 adapter for Turso's HTTP pipeline API (v2).

Replaces libsql-experimental to avoid Hrana stream expiry issues on Cloud Run.
Stateless by default — each auto-commit execute is a self-contained HTTP POST.
Transactions use Turso's baton mechanism: BEGIN returns a baton that threads
subsequent requests through the same server-side transaction until COMMIT/ROLLBACK
closes it.
"""
import http.client
import json
import re
import sqlite3
import urllib.error
import urllib.request
from typing import Any, Optional

apilevel = '2.0'
threadsafety = 1
paramstyle = 'qmark'

# Gateway errors Turso's edge returns while a region is degraded. Anything else
# 4xx/5xx is a request Turso understood and refused, which a retry won't fix.
_UNAVAILABLE_HTTP_STATUSES = frozenset({502, 503, 504})


class TursoUnavailableError(sqlite3.OperationalError):
    """Turso could not be reached or did not answer, as opposed to rejecting the SQL.

    Subclasses OperationalError so existing handlers keep catching it;
    app/db_errors.py turns it into a 503 instead of an unhandled 500, unless
    may_have_applied is set.

    may_have_applied: the request reached Turso and could have committed a
    write before the answer was lost, so a caller that retries may apply it
    twice. Defaults to True so an unclassified failure is treated as unsafe.
    """

    may_have_applied = True


def _is_dropped_connection(exc: BaseException) -> bool:
    """The server closed the connection without answering (not a timeout)."""
    if isinstance(exc, urllib.error.URLError) and isinstance(exc.reason, BaseException):
        exc = exc.reason
    return isinstance(exc, ConnectionResetError)


class TursoTransactionLostError(sqlite3.OperationalError):
    """The open transaction is gone: Turso expired its baton before the next request.

    A baton lives only while requests keep arriving (about 10 s idle). A route
    that writes and then waits longer than that, such as on a slow Sheets call,
    loses everything it wrote since the first write. Nothing from the
    transaction was saved, so this is not a may-have-applied outage: it is a
    plain OperationalError, which the app answers as an ordinary unhandled 500
    (logged; Discord is told from the fifth repeat on a route) so the slow route
    gets noticed. Never a silent success.
    """


_LEADING_NOISE = re.compile(r'(?:\s+|--[^\n]*(?:\n|\Z)|/\*.*?(?:\*/|\Z))+', re.DOTALL)
_WORD = re.compile(r'[A-Za-z]+')

# Statements that are not writes and keep their autocommit, single-request form:
# reads, DDL, maintenance and transaction control. Anything else (INSERT, UPDATE,
# DELETE, REPLACE, and every statement this list does not know) is treated as a
# write: it opens a transaction and is never retried. That includes `WITH ...`,
# whether it prefixes a read or a write. Telling the two apart means parsing the
# CTE list, and a parser that guesses wrong sends a write down the retryable
# read path, where a lost answer applies it twice. A CTE-prefixed read therefore
# costs a transaction (one extra round trip, at commit); deliberate, and safe.
_NOT_WRITES = frozenset({
    'SELECT', 'PRAGMA', 'EXPLAIN',
    'CREATE', 'DROP', 'ALTER', 'VACUUM', 'REINDEX', 'ANALYZE', 'ATTACH', 'DETACH',
    'BEGIN', 'COMMIT', 'END', 'ROLLBACK', 'SAVEPOINT', 'RELEASE',
})


def _statement_word(sql: str) -> str:
    """The upper-cased first keyword of a statement, after leading comments.

    Empty when the statement does not start with a word (a parenthesis, a quoted
    identifier, an unterminated comment).
    """
    m = _LEADING_NOISE.match(sql)
    word = _WORD.match(sql, m.end() if m else 0)
    return word.group().upper() if word else ''


_TRANSACTION_ENDS = frozenset({
    'COMMIT', 'END', 'ROLLBACK',
    'COMMIT TRANSACTION', 'END TRANSACTION', 'ROLLBACK TRANSACTION',
})


def _ends_transaction(sql: str) -> bool:
    """Whether a statement is, in its entirety, one of the plain ways to end a transaction.

    Deliberately not a parser. The statement, trimmed of whitespace and one
    trailing `;`, must be exactly COMMIT, END, ROLLBACK or one of those with
    TRANSACTION (any case, single spaces). Anything else, including `ROLLBACK TO
    ...` in any spelling and any statement with comments or odd whitespace in it,
    runs as an ordinary statement inside the transaction, with no close.
    Guessing wrong the other way would close the stream on a `ROLLBACK TO
    SAVEPOINT` and silently discard the outer writes; failing to recognise a
    plain ROLLBACK that was written with comments leaves the stream open, and the
    next request or the commit then fails loudly on a stale baton. SQLAlchemy and
    alembic end transactions through commit() and rollback(), which send the
    exact statements and close.
    """
    text = sql.strip()
    if text.endswith(';'):
        text = text[:-1].rstrip()
    return text.upper() in _TRANSACTION_ENDS


class TursoCursor:
    def __init__(self, conn: 'TursoConnection'):
        self._conn = conn
        self.description: Optional[list] = None
        self.rowcount: int = -1
        self.lastrowid: Optional[int] = None
        self._rows: list = []
        self._pos: int = 0

    def _to_turso_arg(self, v: Any) -> dict:
        if v is None:
            return {'type': 'null', 'value': None}
        if isinstance(v, bool):
            return {'type': 'integer', 'value': str(int(v))}
        if isinstance(v, int):
            return {'type': 'integer', 'value': str(v)}
        if isinstance(v, float):
            return {'type': 'real', 'value': str(v)}
        if isinstance(v, bytes):
            import base64
            return {'type': 'blob', 'value': base64.b64encode(v).decode()}
        return {'type': 'text', 'value': str(v)}

    def _from_turso_value(self, v: dict) -> Any:
        if v is None or v.get('type') == 'null':
            return None
        t = v.get('type', '')
        val = v.get('value', '')
        if t == 'integer':
            return int(val)
        if t == 'real':
            return float(val)
        if t == 'blob':
            import base64
            return base64.b64decode(val)
        return val  # text

    def _build_stmt(self, sql: str, parameters) -> dict:
        if parameters:
            if isinstance(parameters, dict):
                named_args = [{'name': k, 'value': self._to_turso_arg(v)} for k, v in parameters.items()]
                return {'sql': sql, 'named_args': named_args}
            return {'sql': sql, 'args': [self._to_turso_arg(v) for v in parameters]}
        return {'sql': sql}

    def execute(self, sql: str, parameters=None):
        stmt = self._build_stmt(sql, parameters)
        first_word = _statement_word(sql)
        in_tx = self._conn._baton is not None

        # The first write outside a transaction opens one, as stdlib sqlite3 does
        # before INSERT/UPDATE/DELETE/REPLACE. SQLAlchemy's pysqlite dialect never
        # sends BEGIN, so without this each write autocommits as it runs and a
        # route that fails partway leaves the earlier writes saved (#533). Reads
        # and DDL outside a transaction stay autocommit.
        opens_tx = not in_tx and first_word not in _NOT_WRITES

        if first_word == 'BEGIN':
            # Start a transaction — omit close so Turso returns a baton.
            requests = [{'type': 'execute', 'stmt': stmt}]
        elif opens_tx:
            # BEGIN IMMEDIATE and the write in one request: no extra round trip,
            # and no close, so Turso returns the baton that carries the
            # transaction until commit() or rollback(). A Hrana batch, not two
            # pipeline requests: the write's step is conditioned on BEGIN's, so
            # it never runs outside a transaction when BEGIN fails.
            requests = [{'type': 'batch', 'batch': {'steps': [
                {'stmt': {'sql': 'BEGIN IMMEDIATE'}},
                {'stmt': stmt, 'condition': {'type': 'ok', 'step': 0}},
            ]}}]
        elif in_tx and _ends_transaction(sql):
            # End the transaction — include close to release the baton.
            requests = [{'type': 'execute', 'stmt': stmt}, {'type': 'close'}]
        elif in_tx:
            # Mid-transaction statement — omit close to keep the baton alive.
            requests = [{'type': 'execute', 'stmt': stmt}]
        else:
            # Auto-commit mode — include close for a clean single-shot request.
            requests = [{'type': 'execute', 'stmt': stmt}, {'type': 'close'}]

        # Only an auto-commit read is safe to send twice: a write may have landed
        # before the connection dropped, and a mid-transaction statement belongs
        # to a baton the failed request may have already consumed.
        retry_on_drop = not in_tx and first_word == 'SELECT'
        # What a lost response could leave committed: an auto-commit write, or
        # a COMMIT. Statements inside a transaction aren't durable until then.
        may_write = first_word in ('COMMIT', 'END') or (
            not in_tx and first_word not in ('SELECT', 'BEGIN', 'ROLLBACK')
        )
        results = self._conn._post(requests, retry_on_drop=retry_on_drop, may_write=may_write)
        if opens_tx:
            result = self._unpack_batch(results[0])
        else:
            result = results[0]
        if result['type'] == 'error':
            msg = result.get('error', {}).get('message', 'unknown error')
            raise sqlite3.OperationalError(f'Turso: {msg}')

        data = result['response']['result']
        cols = data.get('cols', [])
        rows = data.get('rows', [])
        self.description = (
            [(col['name'], None, None, None, None, None, None) for col in cols]
            if cols else None
        )
        self.rowcount = data.get('affected_row_count', -1)
        last = data.get('last_insert_rowid')
        self.lastrowid = int(last) if last is not None else None
        self._rows = [tuple(self._from_turso_value(cell) for cell in row) for row in rows]
        self._pos = 0
        return self

    def _unpack_batch(self, batch_result: dict) -> dict:
        """The write's result from a BEGIN-plus-write batch, shaped like an execute result.

        Hrana answers a batch with step_results and step_errors, one entry per
        step; a step that did not run has null in both.
        """
        if batch_result['type'] == 'error':
            msg = batch_result.get('error', {}).get('message', 'unknown error')
            raise sqlite3.OperationalError(f'Turso: {msg}')
        outcome = batch_result['response']['result']
        step_results, step_errors = outcome['step_results'], outcome['step_errors']
        if step_errors[0] is not None:
            # BEGIN failed, so the write did not run and no transaction is open.
            # The stream is still open on the server: close it with the baton it
            # returned, then forget the baton so the next statement does not
            # believe it is inside a transaction. A failing cleanup must not
            # replace the BEGIN error.
            msg = step_errors[0].get('message', 'unknown error')
            self._conn._close_stream()
            raise sqlite3.OperationalError(f'Turso: BEGIN failed: {msg}')
        if step_errors[1] is not None:
            return {'type': 'error', 'error': step_errors[1]}
        return {'type': 'ok', 'response': {'result': step_results[1]}}

    def executemany(self, sql: str, seq_of_parameters):
        for params in seq_of_parameters:
            self.execute(sql, params)

    def fetchone(self):
        if self._pos >= len(self._rows):
            return None
        row = self._rows[self._pos]
        self._pos += 1
        return row

    def fetchall(self):
        rows = self._rows[self._pos:]
        self._pos = len(self._rows)
        return rows

    def fetchmany(self, size: int = 1):
        rows = self._rows[self._pos:self._pos + size]
        self._pos += len(rows)
        return rows

    def close(self):
        pass

    def __iter__(self):
        return iter(self.fetchall())


class TursoConnection:
    def __init__(self, base_url: str, auth_token: str):
        self._base_url = base_url
        self._headers = {
            'Authorization': f'Bearer {auth_token}',
            'Content-Type': 'application/json',
        }
        self._baton: Optional[str] = None
        # Where the open stream's requests go, when Turso named a node for it.
        self._stream_base: Optional[str] = None

    def _forget_stream(self) -> None:
        self._baton = None
        self._stream_base = None

    def _close_stream(self) -> None:
        """End the open stream on the server, best effort, then forget it."""
        try:
            if self._baton is not None:
                self._post([{'type': 'close'}], may_write=False)
        except Exception:  # noqa: BLE001 - cleanup only; the caller reports its own error
            pass
        finally:
            self._forget_stream()

    def _post(self, requests: list, retry_on_drop: bool = False, may_write: bool = True) -> list:
        try:
            return self._post_once(requests, may_write)
        except TursoUnavailableError as exc:
            if not (retry_on_drop and _is_dropped_connection(exc.__cause__)):
                raise
        return self._post_once(requests, may_write)

    def _post_once(self, requests: list, may_write: bool) -> list:
        body: dict = {'requests': requests}
        if self._baton:
            body['baton'] = self._baton
        payload = json.dumps(body).encode()
        # Requests on an open stream go where Turso said (HTTP v2 spec, `base_url`).
        base = self._stream_base if self._baton and self._stream_base else self._base_url
        req = urllib.request.Request(
            f'{base}/v2/pipeline',
            data=payload,
            headers=self._headers,
            method='POST',
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                resp_body = json.loads(resp.read())
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode(errors='replace')
            if self._baton and exc.code not in _UNAVAILABLE_HTTP_STATUSES:
                # Turso refused a request that carried our baton: the stream is
                # gone, and its uncommitted transaction went with it.
                self._forget_stream()
                raise TursoTransactionLostError(
                    f'Turso transaction lost: its connection expired before this request '
                    f'(Turso HTTP {exc.code}: {detail}). Nothing written since the '
                    'transaction began was saved.'
                ) from exc
            error_cls = (
                TursoUnavailableError if exc.code in _UNAVAILABLE_HTTP_STATUSES
                else sqlite3.OperationalError
            )
            err = error_cls(f'Turso HTTP {exc.code}: {detail}')
            # Turso's edge answered, so the request was delivered.
            err.may_have_applied = may_write
            raise err from exc
        except (urllib.error.URLError, http.client.HTTPException, OSError) as exc:
            err = TursoUnavailableError(f'Turso connection error: {exc}')
            # urllib wraps connect and send failures in URLError: the request was
            # never delivered. Anything else failed waiting for the answer.
            err.may_have_applied = may_write and not isinstance(exc, urllib.error.URLError)
            raise err from exc
        # Baton is present while a transaction is open; absent (or None) once closed.
        self._baton = resp_body.get('baton')
        if not self._baton:
            self._baton = None
            self._stream_base = None
        else:
            # Absent or null means: keep using the URL this request went to.
            named = resp_body.get('base_url')
            if isinstance(named, str) and named.startswith(('http://', 'https://')):
                self._stream_base = named.rstrip('/')
            elif self._stream_base is None:
                self._stream_base = base
        return resp_body['results']

    def cursor(self, *_a, **_kw) -> TursoCursor:
        return TursoCursor(self)

    def commit(self):
        if self._baton is None:
            return
        results = self._post([
            {'type': 'execute', 'stmt': {'sql': 'COMMIT'}},
            {'type': 'close'},
        ])
        if results[0]['type'] == 'error':
            # The server answered but did not commit. Never read as saved; the
            # transaction is still open, so the caller's rollback can end it.
            msg = results[0].get('error', {}).get('message', 'unknown error')
            raise sqlite3.OperationalError(f'Turso: COMMIT failed: {msg}')
        self._forget_stream()

    def rollback(self):
        if self._baton is None:
            return
        try:
            self._post([
                {'type': 'execute', 'stmt': {'sql': 'ROLLBACK'}},
                {'type': 'close'},
            ], may_write=False)
        except TursoTransactionLostError:
            # Already gone, which is what a rollback wants.
            pass
        self._forget_stream()

    def close(self):
        if self._baton is not None:
            self.rollback()

    def create_function(self, *_a, **_kw):
        pass


def connect(url: str, auth_token: str) -> TursoConnection:
    return TursoConnection(url, auth_token)
