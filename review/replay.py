import json
import sqlite3
from dataclasses import asdict

from score.notes import BusinessError, require_id
from sound.edges import Edge
from speaker.plan import is_render_round


def seal_replay(db: sqlite3.Connection, round_id: int, edges: list[Edge]) -> int:
    cursor = db.execute(
        'INSERT INTO replays(round_id, edges) VALUES (?, ?)',
        (round_id, json.dumps([asdict(edge) for edge in edges])),
    )
    return cursor.lastrowid


def seal_render_groups(db: sqlite3.Connection, replay_id: int, receipts) -> None:
    """Freeze the actual-play groups, ordered by the speaker's play_sequence."""
    for receipt in receipts:
        db.execute(
            'INSERT INTO render_replay_groups(replay_id, play_sequence, sequence, edges) VALUES (?, ?, ?, ?)',
            (replay_id, receipt.play_sequence, receipt.sequence, json.dumps(receipt.edges)),
        )


def read_render_groups(db: sqlite3.Connection, replay_id: int, round_id: int) -> list[dict]:
    rows = db.execute(
        'SELECT sequence, play_sequence, edges FROM render_replay_groups '
        'WHERE replay_id = ? ORDER BY play_sequence',
        (replay_id,),
    ).fetchall()
    return [
        {'round_id': round_id, 'sequence': row['sequence'],
         'play_sequence': row['play_sequence'], 'edges': json.loads(row['edges'])}
        for row in rows
    ]


def replay(db: sqlite3.Connection, round_id, replay_id) -> dict:
    require_id(round_id, 'round_id')
    require_id(replay_id, 'replay_id')
    row = db.execute('SELECT edges FROM replays WHERE id = ? AND round_id = ?', (replay_id, round_id)).fetchone()
    if row is None:
        raise BusinessError('unknown_replay', 'replay does not belong to the requested round', 404)
    claim = db.execute('SELECT id FROM replay_claims WHERE replay_id = ?', (replay_id,)).fetchone()
    if claim is None:
        cursor = db.execute('INSERT INTO replay_claims(replay_id) VALUES (?)', (replay_id,))
        claim_id = cursor.lastrowid
    else:
        claim_id = claim['id']
    result = {
        'round_id': round_id,
        'replay_id': replay_id,
        'claim_id': claim_id,
        'edges': json.loads(row['edges']),
    }
    groups = read_render_groups(db, replay_id, round_id)
    if is_render_round(db, round_id):
        result['groups'] = groups
    return result
