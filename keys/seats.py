import sqlite3
from dataclasses import dataclass

from parts.eligibility import OpeningPair
from score.notes import BusinessError, require_seat_name


@dataclass(frozen=True)
class SeatSession:
    round_id: int
    seat: str
    claim_id: int
    low: int
    high: int


def open_seats(db: sqlite3.Connection, round_id: int, pair: OpeningPair) -> None:
    db.executemany(
        'INSERT INTO seat_sessions(round_id, seat, claim_id, low, high) VALUES (?, ?, ?, ?, ?)',
        [(round_id, claim.seat, claim.claim_id, claim.part.range.low, claim.part.range.high)
         for claim in pair.claims],
    )


def require_seat(db: sqlite3.Connection, round_id: int, seat) -> SeatSession:
    require_seat_name(seat)
    row = db.execute(
        'SELECT claim_id, low, high FROM seat_sessions WHERE round_id = ? AND seat = ?',
        (round_id, seat),
    ).fetchone()
    if row is None:
        raise BusinessError('unknown_seat_session', 'seat session does not exist in this round', 404)
    return SeatSession(round_id, seat, row['claim_id'], row['low'], row['high'])
