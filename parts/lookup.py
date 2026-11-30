import sqlite3

from parts.claims import ClaimRecord, read_claim_record
from parts.extraction import PartContents
from parts.release import read_part
from score.notes import BusinessError


def read_issued_part(db: sqlite3.Connection, release_id, seat) -> PartContents:
    return read_part(db, release_id, seat)


def read_claimed_part(db: sqlite3.Connection, release_id, seat) -> ClaimRecord:
    part = read_issued_part(db, release_id, seat)
    record = read_claim_record(db, release_id, part)
    if record is None:
        raise BusinessError('part_unclaimed', f'seat {seat} has not claimed its part', 409)
    return record
