import argparse
import json
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import asdict, is_dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from keys.actions import key
from parts.claims import claim
from parts.release import issue
from review.close import close
from review.monitor import monitor
from review.replay import replay
from review.rounds import open as open_round
from score.drafts import save_draft
from score.notes import BusinessError
from score.revisions import freeze
from sound.intake import pedal
from speaker import render, service

SCHEMA = '''
CREATE TABLE IF NOT EXISTS drafts (
    id TEXT PRIMARY KEY, ranges TEXT NOT NULL, notes TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS revisions (
    id INTEGER PRIMARY KEY, draft_id TEXT NOT NULL REFERENCES drafts(id),
    ranges TEXT NOT NULL, notes TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS releases (
    id INTEGER PRIMARY KEY, revision_id INTEGER NOT NULL REFERENCES revisions(id)
);
CREATE TABLE IF NOT EXISTS issued_parts (
    release_id INTEGER NOT NULL REFERENCES releases(id), seat TEXT NOT NULL CHECK (seat IN ('A', 'B')),
    contents TEXT NOT NULL, PRIMARY KEY (release_id, seat)
);
CREATE TABLE IF NOT EXISTS part_claims (
    id INTEGER PRIMARY KEY, release_id INTEGER NOT NULL, seat TEXT NOT NULL,
    UNIQUE (release_id, seat), FOREIGN KEY (release_id, seat) REFERENCES issued_parts(release_id, seat)
);
CREATE TABLE IF NOT EXISTS rounds (
    id INTEGER PRIMARY KEY, release_id INTEGER NOT NULL REFERENCES releases(id),
    phase TEXT NOT NULL CHECK (phase IN ('open', 'closed'))
);
CREATE TABLE IF NOT EXISTS seat_sessions (
    round_id INTEGER NOT NULL REFERENCES rounds(id), seat TEXT NOT NULL, claim_id INTEGER NOT NULL REFERENCES part_claims(id),
    low INTEGER NOT NULL, high INTEGER NOT NULL, PRIMARY KEY (round_id, seat), CHECK (low <= high)
);
CREATE TABLE IF NOT EXISTS presses (
    round_id INTEGER NOT NULL, seat TEXT NOT NULL, press_id TEXT NOT NULL,
    pitch INTEGER NOT NULL, pressed INTEGER NOT NULL CHECK (pressed IN (0, 1)),
    PRIMARY KEY (round_id, seat, press_id),
    FOREIGN KEY (round_id, seat) REFERENCES seat_sessions(round_id, seat)
);
CREATE TABLE IF NOT EXISTS action_receipts (
    round_id INTEGER NOT NULL, seat TEXT NOT NULL, press_id TEXT NOT NULL,
    action TEXT NOT NULL CHECK (action IN ('down', 'up')), payload TEXT NOT NULL,
    PRIMARY KEY (round_id, seat, press_id, action),
    FOREIGN KEY (round_id, seat, press_id) REFERENCES presses(round_id, seat, press_id)
);
CREATE TABLE IF NOT EXISTS sequences (
    round_id INTEGER PRIMARY KEY REFERENCES rounds(id), last_sequence INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS accepted_presses (
    round_id INTEGER NOT NULL REFERENCES rounds(id), seat TEXT NOT NULL,
    press_id TEXT NOT NULL, pitch INTEGER NOT NULL, PRIMARY KEY (round_id, seat, press_id)
);
CREATE TABLE IF NOT EXISTS pedals (
    round_id INTEGER PRIMARY KEY REFERENCES rounds(id), down INTEGER NOT NULL CHECK (down IN (0, 1))
);
CREATE TABLE IF NOT EXISTS pedal_holds (
    round_id INTEGER NOT NULL REFERENCES rounds(id), seat TEXT NOT NULL,
    press_id TEXT NOT NULL, pitch INTEGER NOT NULL, PRIMARY KEY (round_id, seat, press_id)
);
CREATE TABLE IF NOT EXISTS sounding (
    round_id INTEGER NOT NULL REFERENCES rounds(id), pitch INTEGER NOT NULL, PRIMARY KEY (round_id, pitch)
);
CREATE TABLE IF NOT EXISTS live_edges (
    round_id INTEGER NOT NULL REFERENCES rounds(id), sequence INTEGER NOT NULL, ordinal INTEGER NOT NULL,
    pitch INTEGER NOT NULL, kind TEXT NOT NULL CHECK (kind IN ('start', 'stop')),
    PRIMARY KEY (round_id, sequence, ordinal)
);
CREATE TABLE IF NOT EXISTS replays (
    id INTEGER PRIMARY KEY, round_id INTEGER NOT NULL UNIQUE REFERENCES rounds(id), edges TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS replay_claims (
    id INTEGER PRIMARY KEY, replay_id INTEGER NOT NULL UNIQUE REFERENCES replays(id)
);
CREATE TABLE IF NOT EXISTS round_render (
    round_id INTEGER PRIMARY KEY REFERENCES rounds(id), render INTEGER NOT NULL CHECK (render IN (0, 1))
);
CREATE TABLE IF NOT EXISTS render_plan_groups (
    round_id INTEGER NOT NULL REFERENCES rounds(id), sequence INTEGER NOT NULL,
    edges TEXT NOT NULL, PRIMARY KEY (round_id, sequence)
);
CREATE TABLE IF NOT EXISTS speaker_groups (
    round_id INTEGER NOT NULL REFERENCES rounds(id), sequence INTEGER NOT NULL,
    edges TEXT NOT NULL, PRIMARY KEY (round_id, sequence)
);
CREATE TABLE IF NOT EXISTS render_sent (
    round_id INTEGER NOT NULL, sequence INTEGER NOT NULL, PRIMARY KEY (round_id, sequence)
);
CREATE TABLE IF NOT EXISTS speaker_receipts (
    round_id INTEGER NOT NULL REFERENCES rounds(id), sequence INTEGER NOT NULL,
    play_sequence INTEGER NOT NULL, edges TEXT NOT NULL,
    PRIMARY KEY (round_id, sequence), UNIQUE (round_id, play_sequence)
);
CREATE TABLE IF NOT EXISTS render_collected (
    round_id INTEGER NOT NULL, sequence INTEGER NOT NULL, PRIMARY KEY (round_id, sequence)
);
CREATE TABLE IF NOT EXISTS speaker_sounding (
    round_id INTEGER NOT NULL REFERENCES rounds(id), pitch INTEGER NOT NULL,
    PRIMARY KEY (round_id, pitch)
);
CREATE TABLE IF NOT EXISTS render_replay_groups (
    replay_id INTEGER NOT NULL REFERENCES replays(id), play_sequence INTEGER NOT NULL,
    sequence INTEGER NOT NULL, edges TEXT NOT NULL, PRIMARY KEY (replay_id, play_sequence)
);
'''


def _connect(database) -> sqlite3.Connection:
    db = sqlite3.connect(database, isolation_level=None, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys = ON')
    return db


def initialize(database) -> None:
    with closing(_connect(database)) as db:
        db.executescript('BEGIN IMMEDIATE;\n' + SCHEMA + '\nCOMMIT;')


@contextmanager
def transaction(database, *, write: bool = False):
    with closing(_connect(database)) as db:
        db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
        with db:
            yield db


def _freeze_request(db, body):
    if set(body) == {'draft_id', 'ranges', 'notes'}:
        save_draft(db, **body)
    elif set(body) != {'draft_id'}:
        raise BusinessError('invalid_request', 'freeze needs draft_id, optionally with ranges and notes', 400)
    return freeze(db, body['draft_id'])


def _open_request(db, body):
    fields = set(body)
    if fields not in ({'parts'}, {'parts', 'render'}):
        raise BusinessError('invalid_request', 'open needs parts and an optional render flag', 400)
    render = body.get('render', False)
    if type(render) is not bool:
        raise BusinessError('invalid_request', 'render must be a boolean', 400)
    return open_round(db, body['parts'], render=render)


POST_ROUTES = {
    '/drafts': (save_draft, {'draft_id', 'ranges', 'notes'}),
    '/issue': (issue, {'revision_id'}),
    '/claim': (claim, {'release_id', 'seat'}),
    '/key': (key, {'round_id', 'seat', 'press_id', 'pitch', 'action'}),
    '/pedal': (pedal, {'round_id', 'action'}),
    '/replay': (replay, {'round_id', 'replay_id'}),
}

# These return (body, status) so a 202 pending answer can be delivered as-is.
SERVICE_ROUTES = {
    '/close': (close, {'round_id'}),
    '/render/send': (service.send, {'round_id', 'sequence'}),
    '/render/apply': (service.apply, {'round_id', 'sequence'}),
    '/render/collect': (service.collect, {'round_id', 'sequence'}),
}

def _reject_json_constant(value):
    raise ValueError(f'{value} is not a JSON number')


def _decimal_query(query_string, label):
    try:
        query = parse_qs(query_string, keep_blank_values=True, strict_parsing=True)
        if set(query) != {'round_id'} or len(query['round_id']) != 1:
            raise ValueError('missing or duplicate round_id')
        value = query['round_id'][0]
        if not value.isascii() or not value.isdecimal():
            raise ValueError('nondecimal round_id')
        return int(value)
    except ValueError as error:
        raise BusinessError('invalid_request', f'{label} requires one decimal round_id', 400) from error


class RehearsalHandler(BaseHTTPRequestHandler):
    def _send_json(self, status, payload):
        if is_dataclass(payload):
            payload = asdict(payload)
        encoded = json.dumps(payload, separators=(',', ':')).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def _send_error(self, error: BusinessError):
        self._send_json(error.status, {'error': {'code': error.code, 'message': str(error)}})

    def _target(self):
        try:
            return urlsplit(self.path)
        except ValueError as error:
            raise BusinessError('invalid_request', 'invalid request target', 400) from error

    def _read_body(self):
        try:
            length = int(self.headers.get('Content-Length', '0'))
        except ValueError as error:
            raise BusinessError('invalid_request', 'invalid Content-Length', 400) from error
        if not 1 <= length <= 1024 * 1024:
            raise BusinessError('invalid_request', 'request needs a JSON body of at most 1 MiB', 400)
        try:
            body = json.loads(self.rfile.read(length).decode('utf-8'), parse_constant=_reject_json_constant)
        except (UnicodeError, ValueError, RecursionError) as error:
            raise BusinessError('invalid_request', 'malformed JSON body', 400) from error
        if not isinstance(body, dict):
            raise BusinessError('invalid_request', 'request body must be a JSON object', 400)
        return body

    def do_GET(self):
        try:
            target = self._target()
            if target.path not in ('/monitor', '/render/state'):
                raise BusinessError('unknown_route', 'unknown GET route', 404)
            round_id = _decimal_query(target.query, target.path.lstrip('/'))
            with transaction(self.server.database) as db:
                if target.path == '/render/state':
                    result = render.state(db, round_id)
                else:
                    result = monitor(db, round_id)
        except BusinessError as error:
            self._send_error(error)
            return
        self._send_json(200, result)

    def do_POST(self):
        try:
            target = self._target()
            route = POST_ROUTES.get(target.path)
            service_route = SERVICE_ROUTES.get(target.path)
            if route is None and service_route is None and target.path != '/open' and target.path != '/freeze':
                raise BusinessError('unknown_route', 'unknown POST route', 404)
            if target.query:
                raise BusinessError('invalid_request', 'POST parameters belong in the JSON body', 400)
            body = self._read_body()
            status = 200
            with transaction(self.server.database, write=True) as db:
                if service_route is not None:
                    handler, fields = service_route
                    if set(body) != fields:
                        raise BusinessError('invalid_request', f'expected fields: {", ".join(sorted(fields))}', 400)
                    result, status = handler(db, **body)
                elif target.path == '/freeze':
                    result = _freeze_request(db, body)
                elif target.path == '/open':
                    result = _open_request(db, body)
                else:
                    handler, fields = route
                    if set(body) != fields:
                        raise BusinessError('invalid_request', f'expected fields: {", ".join(sorted(fields))}', 400)
                    result = handler(db, **body)
        except BusinessError as error:
            self._send_error(error)
            return
        self._send_json(status, result)

    def log_message(self, format, *args):
        if self.server.log_requests:
            super().log_message(format, *args)


class _RehearsalServer(ThreadingHTTPServer):
    def __init__(self, address, database, log_requests):
        self.database = database
        self.log_requests = log_requests
        super().__init__(address, RehearsalHandler)


def make_server(database, host='127.0.0.1', port=0, *, log_requests=False):
    initialize(database)
    return _RehearsalServer((host, port), database, log_requests)


def serve(database, host='127.0.0.1', port=8000):
    with make_server(database, host, port, log_requests=True) as server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return


def main():
    parser = argparse.ArgumentParser(description='Serve the rehearsal JSON API')
    parser.add_argument('--db', required=True)
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8000)
    args = parser.parse_args()
    serve(args.db, args.host, args.port)


if __name__ == '__main__':
    main()
