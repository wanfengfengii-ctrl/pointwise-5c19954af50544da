import sqlite3

from keys.presses import has_open_presses
from review.replay import seal_render_groups, seal_replay
from review.rounds import mark_closed, read_round, require_open_round
from score.notes import BusinessError
from sound.edges import read_edges
from sound.voices import read_sounding
from speaker.plan import is_render_round
from speaker.render import is_fully_collected, outstanding_groups, read_play_receipts


def close(db: sqlite3.Connection, round_id) -> tuple[dict, int]:
    rehearsal = read_round(db, round_id)
    require_open_round(rehearsal)
    if has_open_presses(db, round_id) or read_sounding(db, round_id):
        raise BusinessError('round_pending', 'release held keys and let all sounding pitches end before closing', 409)
    if is_render_round(db, round_id) and not is_fully_collected(db, round_id):
        return {
            'round_id': round_id,
            'status': 'pending',
            'outstanding_groups': outstanding_groups(db, round_id),
        }, 202
    replay_id = seal_replay(db, round_id, read_edges(db, round_id))
    if is_render_round(db, round_id):
        seal_render_groups(db, replay_id, read_play_receipts(db, round_id))
    mark_closed(db, rehearsal)
    return {'round_id': round_id, 'replay_id': replay_id}, 200
