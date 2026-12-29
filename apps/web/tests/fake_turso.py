"""A fake Turso HTTP pipeline server for tests (#533). Nothing here touches a real database.

It answers `POST /v2/pipeline` the way Turso's does where the adapter depends on it:

* a request with no baton opens a stream (its own SQLite connection to one temp
  file, so another stream sees only what has been committed);
* an `execute` runs one statement; a failing statement answers an `error` result
  and the requests after it still run, as in Hrana pipelines;
* a `batch` request runs its steps in order and answers `step_results` and
  `step_errors`, one entry each per step; a step whose `condition` is false is
  not run and has null in both (conditions: ok, error, not, and, or);
* every response that leaves the stream open names a fresh baton, and, when
  `node_url` is set, a `base_url`; a request on that stream sent anywhere else
  is refused (HTTP 400), as a server that needs node affinity would;
* a request without `close` answers a baton that threads the next request into
  the same stream and transaction; `close` ends the stream, and a stream closed
  with a transaction open rolls it back;
* a request with a baton the server does not hold (expired or already closed)
  is refused with HTTP 400.

`expire_streams()` plays the ~10 s idle expiry. Every request is recorded in
`calls` so a test can assert how many round trips a route made.
"""
import io
import itertools
import json
import sqlite3
import urllib.error
import urllib.request

from app import turso_http


def _arg(a):
    t, v = a['type'], a.get('value')
    if t == 'null':
        return None
    if t == 'integer':
        return int(v)
    if t == 'real':
        return float(v)
    if t == 'blob':
        import base64
        return base64.b64decode(v)
    return v


def _cell(v):
    if v is None:
        return {'type': 'null', 'value': None}
    if isinstance(v, bool):
        v = int(v)
    if isinstance(v, int):
        return {'type': 'integer', 'value': str(v)}
    if isinstance(v, float):
        return {'type': 'real', 'value': str(v)}
    if isinstance(v, bytes):
        import base64
        return {'type': 'blob', 'value': base64.b64encode(v).decode()}
    return {'type': 'text', 'value': str(v)}


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeTurso:
    def __init__(self, path):
        self.path = str(path)
        self.streams: dict = {}
        self.calls: list = []          # every request body, in order
        self._ids = itertools.count(1)
        self.sql_ran: list = []        # statements actually executed (a skipped step is absent)
        self.urls: list = []           # the URL of every request, in order
        self.node_url = None           # set to make streams sticky to one node (base_url)
        self.fail_on = None            # optional callable(sql) -> error message or None
        self.foreign_keys = False      # True: every stream enforces foreign keys (PRAGMA foreign_keys=ON)

    # ── wiring ────────────────────────────────────────────────────────────
    def install(self, monkeypatch):
        monkeypatch.setattr(turso_http.urllib.request, 'urlopen', self._urlopen)

    def connect(self):
        return turso_http.connect('https://fake.turso', auth_token='t')

    def sqlite(self):
        """A direct view of what has been committed (autocommit, read-only use)."""
        return sqlite3.connect(self.path, isolation_level=None)

    def expire_streams(self):
        """Idle expiry: every open stream is dropped and its transaction rolled back."""
        for conn in self.streams.values():
            conn.close()
        self.streams.clear()

    @property
    def open_streams(self):
        return len(self.streams)

    def sql_sent(self):
        """The SQL of every statement sent (batch steps included), in order."""
        out = []
        for body in self.calls:
            for r in body['requests']:
                if r['type'] == 'execute':
                    out.append(r['stmt']['sql'])
                elif r['type'] == 'batch':
                    out.extend(st['stmt']['sql'] for st in r['batch']['steps'])
        return out

    # ── the server ────────────────────────────────────────────────────────
    def _urlopen(self, req, timeout=None):
        body = json.loads(req.data)
        self.calls.append(body)
        self.urls.append(req.full_url)
        baton = body.get('baton')
        if baton is not None:
            wrong_node = self.node_url is not None and not req.full_url.startswith(self.node_url)
            if baton not in self.streams or wrong_node:
                raise urllib.error.HTTPError(
                    req.full_url, 400, 'Bad Request', {},
                    io.BytesIO(b'{"error":"The stream has expired due to inactivity"}'))
            conn = self.streams[baton]
        else:
            baton = f'baton-{next(self._ids)}'
            conn = sqlite3.connect(self.path, isolation_level=None)
            # A throwaway file nobody needs to survive a power cut: skipping the
            # fsync on every commit is a measurable share of a Turso-backed test.
            conn.execute('PRAGMA synchronous=OFF')
            if self.foreign_keys:
                conn.execute('PRAGMA foreign_keys=ON')
            self.streams[baton] = conn
        results, closed = [], False
        for r in body['requests']:
            if r['type'] == 'close':
                closed = True
                results.append({'type': 'ok', 'response': {'type': 'close'}})
            elif r['type'] == 'batch':
                results.append(self._batch(conn, r['batch']))
            else:
                results.append(self._execute(conn, r['stmt']))
        if closed:
            conn.close()           # a transaction still open is rolled back
            del self.streams[baton]
            out_baton = None
        else:
            # Every response names a new baton for the stream (HTTP v2 spec).
            del self.streams[baton]
            out_baton = f'baton-{next(self._ids)}'
            self.streams[out_baton] = conn
        out = {'baton': out_baton, 'base_url': self.node_url if out_baton else None,
               'results': results}
        return _Resp(json.dumps(out).encode())

    def _batch(self, conn, batch):
        step_results, step_errors = [], []
        for step in batch['steps']:
            cond = step.get('condition')
            if cond is not None and not self._holds(cond, step_results, step_errors):
                step_results.append(None)
                step_errors.append(None)
                continue
            out = self._execute(conn, step['stmt'])
            if out['type'] == 'ok':
                step_results.append(out['response']['result'])
                step_errors.append(None)
            else:
                step_results.append(None)
                step_errors.append(out['error'])
        return {'type': 'ok', 'response': {'type': 'batch', 'result': {
            'step_results': step_results, 'step_errors': step_errors}}}

    def _holds(self, cond, step_results, step_errors):
        kind = cond['type']
        if kind == 'ok':
            i = cond['step']
            return step_results[i] is not None
        if kind == 'error':
            return step_errors[cond['step']] is not None
        if kind == 'not':
            return not self._holds(cond['cond'], step_results, step_errors)
        if kind == 'and':
            return all(self._holds(c, step_results, step_errors) for c in cond['conds'])
        if kind == 'or':
            return any(self._holds(c, step_results, step_errors) for c in cond['conds'])
        raise AssertionError(f'unsupported condition {kind}')

    def _execute(self, conn, stmt):
        sql = stmt['sql']
        self.sql_ran.append(sql)
        if self.fail_on is not None and (msg := self.fail_on(sql)):
            return {'type': 'error', 'error': {'message': msg}}
        if 'named_args' in stmt:
            params = {a['name'].lstrip(':@$'): _arg(a['value']) for a in stmt['named_args']}
        else:
            params = [_arg(a) for a in stmt.get('args', [])]
        try:
            cur = conn.execute(sql, params)
            rows = cur.fetchall()
        except sqlite3.Error as exc:
            return {'type': 'error', 'error': {'message': str(exc)}}
        cols = [{'name': d[0]} for d in (cur.description or [])]
        return {'type': 'ok', 'response': {'type': 'execute', 'result': {
            'cols': cols,
            'rows': [[_cell(c) for c in row] for row in rows],
            'affected_row_count': max(cur.rowcount, 0),
            'last_insert_rowid': str(cur.lastrowid) if cur.lastrowid else None,
        }}}
