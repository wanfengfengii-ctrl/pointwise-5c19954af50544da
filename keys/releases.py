import sqlite3
from dataclasses import replace

from keys.presses import Press, read_press
from score.notes import BusinessError


def release_press(db: sqlite3.Connection, round_id: int, seat: str, press_id: str, pitch: int) -> Press:
    press = read_press(db, round_id, seat, press_id)
    if press is None or not press.pressed:
        raise BusinessError('unmatched_release', 'no matching held press for this seat', 409)
    if pitch != press.pitch:
        raise BusinessError('press_conflict', 'release pitch differs from the original press', 409)
    db.execute(
        'UPDATE presses SET pressed = 0 WHERE round_id = ? AND seat = ? AND press_id = ?',
        (round_id, seat, press_id),
    )
    return replace(press, pressed=False)
