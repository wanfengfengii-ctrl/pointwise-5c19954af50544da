import sqlite3
from dataclasses import dataclass
from collections.abc import Iterable


@dataclass(frozen=True)
class PedalState:
    round_id: int
    down: bool


def read_pedal(db: sqlite3.Connection, round_id: int) -> PedalState:
    row = db.execute('SELECT down FROM pedals WHERE round_id = ?', (round_id,)).fetchone()
    return PedalState(round_id, row is not None and bool(row['down']))


def apply_pedal(
    db: sqlite3.Connection, current: PedalState, down: bool,
    accepted: Iterable[tuple[str, str, int]],
) -> PedalState:
    if current.down == down:
        return current
    round_id = current.round_id
    if down:
        db.executemany(
            'INSERT INTO pedal_holds(round_id, seat, press_id, pitch) VALUES (?, ?, ?, ?)',
            ((round_id, seat, press_id, pitch) for seat, press_id, pitch in accepted),
        )
    else:
        db.execute('DELETE FROM pedal_holds WHERE round_id = ?', (round_id,))
    db.execute(
        'INSERT INTO pedals(round_id, down) VALUES (?, ?) ON CONFLICT(round_id) DO UPDATE SET down = excluded.down',
        (round_id, down),
    )
    return PedalState(round_id, down)


def read_held_pitches(db: sqlite3.Connection, round_id: int) -> set[int]:
    rows = db.execute('SELECT DISTINCT pitch FROM pedal_holds WHERE round_id = ?', (round_id,))
    return {row['pitch'] for row in rows}
