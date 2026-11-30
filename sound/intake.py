import sqlite3
from dataclasses import asdict, dataclass

from review.rounds import read_round, require_open_round
from score.notes import BusinessError
from sound.edges import append_edges
from sound.pedal import apply_pedal, read_held_pitches, read_pedal
from sound.sequence import allocate_sequence
from sound.voices import apply_press_change, read_accepted_presses, sync_sounding
from speaker.plan import is_render_round, record_planned_group


@dataclass(frozen=True)
class KeyChange:
    round_id: int
    seat: str
    press_id: str
    pitch: int
    action: str


def _record_effect(db: sqlite3.Connection, round_id: int, sequence: int) -> dict:
    before, after = sync_sounding(db, round_id, read_held_pitches(db, round_id))
    edges = append_edges(db, round_id, sequence, before, after)
    if is_render_round(db, round_id):
        record_planned_group(db, round_id, sequence, edges)
    return {'sequence': sequence, 'sounding': sorted(after), 'edges': [asdict(edge) for edge in edges]}


def accept_key(db: sqlite3.Connection, change: KeyChange) -> dict:
    sequence = allocate_sequence(db, change.round_id)
    apply_press_change(db, change.round_id, change.seat, change.press_id, change.pitch, change.action)
    return _record_effect(db, change.round_id, sequence)


def pedal(db: sqlite3.Connection, round_id, action) -> dict:
    rehearsal = read_round(db, round_id)
    require_open_round(rehearsal)
    if action not in ('down', 'up'):
        raise BusinessError('invalid_request', 'pedal action must be down or up', 400)
    sequence = allocate_sequence(db, round_id)
    current = read_pedal(db, round_id)
    down = action == 'down'
    accepted = read_accepted_presses(db, round_id) if down and not current.down else ()
    state = apply_pedal(db, current, down, accepted)
    return {**asdict(state), **_record_effect(db, round_id, sequence)}
