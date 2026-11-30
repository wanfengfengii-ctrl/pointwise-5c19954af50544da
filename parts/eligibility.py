import sqlite3
from dataclasses import dataclass

from parts.claims import ClaimRecord
from parts.lookup import read_claimed_part
from score.notes import BusinessError, SEATS, require_id, require_seat_name


@dataclass(frozen=True)
class OpeningPair:
    release_id: int
    claims: tuple[ClaimRecord, ClaimRecord]


def resolve_opening_pair(db: sqlite3.Connection, parts) -> OpeningPair:
    if not isinstance(parts, list) or len(parts) != 2:
        raise BusinessError('invalid_pair', 'opening requires two part references', 422)
    references = {}
    for reference in parts:
        if not isinstance(reference, dict) or set(reference) != {'release_id', 'seat'}:
            raise BusinessError('invalid_pair', 'each part reference needs release_id and seat', 422)
        seat = require_seat_name(reference['seat'])
        release_id = require_id(reference['release_id'], 'release_id')
        if seat in references:
            raise BusinessError('invalid_pair', 'opening requires one part from each seat', 422)
        references[seat] = release_id
    lead_seat, other_seat = SEATS
    release_id = references[lead_seat]
    if release_id != references[other_seat]:
        raise BusinessError('mixed_releases', 'both parts must come from the same release', 409)
    return OpeningPair(release_id, (
        read_claimed_part(db, release_id, lead_seat),
        read_claimed_part(db, release_id, other_seat),
    ))
