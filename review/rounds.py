import sqlite3
from dataclasses import dataclass

from keys.seats import open_seats
from parts.eligibility import resolve_opening_pair
from score.notes import BusinessError, require_id
from sound.sequence import start_sequence
from speaker.plan import set_round_render
from speaker.policy import POLICY


@dataclass(frozen=True)
class Rehearsal:
    round_id: int
    release_id: int
    phase: str


def open(db: sqlite3.Connection, parts, render: bool = False) -> dict:
    pair = resolve_opening_pair(db, parts)
    cursor = db.execute("INSERT INTO rounds(release_id, phase) VALUES (?, 'open')", (pair.release_id,))
    round_id = cursor.lastrowid
    open_seats(db, round_id, pair)
    start_sequence(db, round_id)
    set_round_render(db, round_id, render)
    result = {'round_id': round_id, 'release_id': pair.release_id, 'phase': 'open'}
    if render:
        result['policy'] = POLICY
    return result


def read_round(db: sqlite3.Connection, round_id) -> Rehearsal:
    require_id(round_id, 'round_id')
    row = db.execute('SELECT release_id, phase FROM rounds WHERE id = ?', (round_id,)).fetchone()
    if row is None:
        raise BusinessError('unknown_round', 'round does not exist', 404)
    return Rehearsal(round_id, row['release_id'], row['phase'])


def require_open_round(rehearsal: Rehearsal) -> None:
    if rehearsal.phase != 'open':
        raise BusinessError('round_closed', 'round is already closed', 409)


def mark_closed(db: sqlite3.Connection, rehearsal: Rehearsal) -> None:
    db.execute("UPDATE rounds SET phase = 'closed' WHERE id = ?", (rehearsal.round_id,))
