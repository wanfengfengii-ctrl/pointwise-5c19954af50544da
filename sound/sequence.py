import sqlite3


def start_sequence(db: sqlite3.Connection, round_id: int) -> None:
    db.execute('INSERT INTO sequences(round_id, last_sequence) VALUES (?, 0)', (round_id,))


def allocate_sequence(db: sqlite3.Connection, round_id: int) -> int:
    row = db.execute('SELECT last_sequence FROM sequences WHERE round_id = ?', (round_id,)).fetchone()
    sequence = row['last_sequence'] + 1
    db.execute('UPDATE sequences SET last_sequence = ? WHERE round_id = ?', (sequence, round_id))
    return sequence
