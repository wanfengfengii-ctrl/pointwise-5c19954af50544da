import sqlite3

from keys.presses import has_open_presses
from review.replay import seal_replay
from review.rounds import mark_closed, read_round, require_open_round
from score.notes import BusinessError
from sound.edges import read_edges
from sound.voices import read_sounding


def close(db: sqlite3.Connection, round_id) -> dict:
    rehearsal = read_round(db, round_id)
    require_open_round(rehearsal)
    if has_open_presses(db, round_id) or read_sounding(db, round_id):
        raise BusinessError('round_pending', 'release held keys and let all sounding pitches end before closing', 409)
    replay_id = seal_replay(db, round_id, read_edges(db, round_id))
    mark_closed(db, rehearsal)
    return {'round_id': round_id, 'replay_id': replay_id}
