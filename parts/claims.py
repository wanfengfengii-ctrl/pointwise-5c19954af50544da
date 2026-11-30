import sqlite3
from dataclasses import dataclass

from parts.extraction import PartContents
from parts.release import read_part


@dataclass(frozen=True)
class ClaimRecord:
    claim_id: int
    release_id: int
    seat: str
    part: PartContents


def read_claim_record(db: sqlite3.Connection, release_id: int, part: PartContents) -> ClaimRecord | None:
    row = db.execute(
        'SELECT id FROM part_claims WHERE release_id = ? AND seat = ?', (release_id, part.seat),
    ).fetchone()
    if row is None:
        return None
    return ClaimRecord(row['id'], release_id, part.seat, part)


def claim(db: sqlite3.Connection, release_id, seat) -> ClaimRecord:
    part = read_part(db, release_id, seat)
    prior = read_claim_record(db, release_id, part)
    if prior is not None:
        return prior
    cursor = db.execute('INSERT INTO part_claims(release_id, seat) VALUES (?, ?)', (release_id, seat))
    return ClaimRecord(cursor.lastrowid, release_id, seat, part)
