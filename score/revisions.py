import json
import sqlite3
from dataclasses import asdict, dataclass

from score.drafts import read_draft
from score.notes import BusinessError, Note, order_notes, require_id, validate_notes
from score.ranges import SeatRange, check_playable, validate_ranges


@dataclass(frozen=True)
class ScoreRevision:
    revision_id: int
    draft_id: str
    ranges: dict[str, SeatRange]
    notes: list[Note]


def freeze(db: sqlite3.Connection, draft_id) -> ScoreRevision:
    draft = read_draft(db, draft_id)
    ranges = validate_ranges(draft.ranges)
    notes = validate_notes(draft.notes)
    check_playable(notes, ranges)
    ordered_notes = order_notes(notes)
    cursor = db.execute(
        'INSERT INTO revisions(draft_id, ranges, notes) VALUES (?, ?, ?)',
        (draft_id, json.dumps({seat: asdict(bounds) for seat, bounds in ranges.items()}),
         json.dumps([asdict(note) for note in ordered_notes])),
    )
    return ScoreRevision(cursor.lastrowid, draft_id, ranges, ordered_notes)


def read_revision(db: sqlite3.Connection, revision_id) -> ScoreRevision:
    require_id(revision_id, 'revision_id')
    row = db.execute('SELECT draft_id, ranges, notes FROM revisions WHERE id = ?', (revision_id,)).fetchone()
    if row is None:
        raise BusinessError('unknown_revision', 'frozen revision does not exist', 404)
    ranges = {seat: SeatRange(**bounds) for seat, bounds in json.loads(row['ranges']).items()}
    notes = [Note(**note) for note in json.loads(row['notes'])]
    return ScoreRevision(revision_id, row['draft_id'], ranges, notes)
