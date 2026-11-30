import sqlite3


def apply_press_change(
    db: sqlite3.Connection, round_id: int, seat: str, press_id: str, pitch: int, action: str,
) -> None:
    if action == 'down':
        db.execute(
            'INSERT INTO accepted_presses(round_id, seat, press_id, pitch) VALUES (?, ?, ?, ?)',
            (round_id, seat, press_id, pitch),
        )
    elif action == 'up':
        db.execute(
            'DELETE FROM accepted_presses WHERE round_id = ? AND seat = ? AND press_id = ? AND pitch = ?',
            (round_id, seat, press_id, pitch),
        )
    else:
        raise ValueError(f'unknown accepted key action: {action}')


def read_accepted_presses(db: sqlite3.Connection, round_id: int) -> list[tuple[str, str, int]]:
    rows = db.execute(
        'SELECT seat, press_id, pitch FROM accepted_presses WHERE round_id = ? ORDER BY seat, press_id',
        (round_id,),
    )
    return [(row['seat'], row['press_id'], row['pitch']) for row in rows]


def read_sounding(db: sqlite3.Connection, round_id: int) -> list[int]:
    rows = db.execute('SELECT pitch FROM sounding WHERE round_id = ? ORDER BY pitch', (round_id,))
    return [row['pitch'] for row in rows]


def sync_sounding(db: sqlite3.Connection, round_id: int, held_pitches: set[int]) -> tuple[set[int], set[int]]:
    before = set(read_sounding(db, round_id))
    rows = db.execute('SELECT DISTINCT pitch FROM accepted_presses WHERE round_id = ?', (round_id,))
    after = held_pitches | {row['pitch'] for row in rows}
    db.executemany(
        'DELETE FROM sounding WHERE round_id = ? AND pitch = ?',
        ((round_id, pitch) for pitch in sorted(before - after)),
    )
    db.executemany(
        'INSERT INTO sounding(round_id, pitch) VALUES (?, ?)',
        ((round_id, pitch) for pitch in sorted(after - before)),
    )
    return before, after
