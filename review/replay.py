import json
import sqlite3
from dataclasses import asdict, dataclass

from score.notes import BusinessError, require_id
from sound.edges import Edge


@dataclass(frozen=True)
class ReplayRecord:
    round_id: int
    replay_id: int
    claim_id: int
    edges: list[Edge]


def seal_replay(db: sqlite3.Connection, round_id: int, edges: list[Edge]) -> int:
    cursor = db.execute(
        'INSERT INTO replays(round_id, edges) VALUES (?, ?)',
        (round_id, json.dumps([asdict(edge) for edge in edges])),
    )
    return cursor.lastrowid


def replay(db: sqlite3.Connection, round_id, replay_id) -> ReplayRecord:
    require_id(round_id, 'round_id')
    require_id(replay_id, 'replay_id')
    row = db.execute('SELECT edges FROM replays WHERE id = ? AND round_id = ?', (replay_id, round_id)).fetchone()
    if row is None:
        raise BusinessError('unknown_replay', 'replay does not belong to the requested round', 404)
    edges = [Edge(**edge) for edge in json.loads(row['edges'])]
    claim = db.execute('SELECT id FROM replay_claims WHERE replay_id = ?', (replay_id,)).fetchone()
    if claim is None:
        cursor = db.execute('INSERT INTO replay_claims(replay_id) VALUES (?)', (replay_id,))
        claim_id = cursor.lastrowid
    else:
        claim_id = claim['id']
    return ReplayRecord(round_id, replay_id, claim_id, edges)
