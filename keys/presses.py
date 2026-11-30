import sqlite3
from dataclasses import dataclass

from score.notes import BusinessError


@dataclass(frozen=True)
class Press:
    round_id: int
    seat: str
    press_id: str
    pitch: int
    pressed: bool


def read_press(db: sqlite3.Connection, round_id: int, seat: str, press_id: str) -> Press | None:
    row = db.execute(
        'SELECT pitch, pressed FROM presses WHERE round_id = ? AND seat = ? AND press_id = ?',
        (round_id, seat, press_id),
    ).fetchone()
    if row is None:
        return None
    return Press(round_id, seat, press_id, row['pitch'], bool(row['pressed']))


def register_press(db: sqlite3.Connection, round_id: int, seat: str, press_id: str, pitch: int) -> Press:
    cursor = db.execute(
        'INSERT INTO presses(round_id, seat, press_id, pitch, pressed) VALUES (?, ?, ?, ?, 1) '
        'ON CONFLICT(round_id, seat, press_id) DO NOTHING',
        (round_id, seat, press_id, pitch),
    )
    if cursor.rowcount != 1:
        raise BusinessError('press_conflict', 'press id already has a down action', 409)
    return Press(round_id, seat, press_id, pitch, True)


def has_open_presses(db: sqlite3.Connection, round_id: int) -> bool:
    row = db.execute('SELECT 1 FROM presses WHERE round_id = ? AND pressed = 1 LIMIT 1', (round_id,)).fetchone()
    return row is not None
