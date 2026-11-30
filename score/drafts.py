import json
import sqlite3
from dataclasses import dataclass

from score.notes import BusinessError, require_token


@dataclass(frozen=True)
class Draft:
    draft_id: str
    ranges: dict
    notes: list


def save_draft(db: sqlite3.Connection, draft_id, ranges, notes, *, replace: bool = True) -> Draft:
    require_token(draft_id, 'draft_id')
    if not isinstance(ranges, dict) or not isinstance(notes, list):
        raise BusinessError('invalid_score', 'ranges must be an object and notes an array', 422)
    data = (draft_id, json.dumps(ranges), json.dumps(notes))
    if replace:
        db.execute(
            'INSERT INTO drafts VALUES (?, ?, ?) '
            'ON CONFLICT(id) DO UPDATE SET ranges = excluded.ranges, notes = excluded.notes',
            data,
        )
    else:
        cursor = db.execute('INSERT INTO drafts VALUES (?, ?, ?) ON CONFLICT(id) DO NOTHING', data)
        if cursor.rowcount != 1:
            raise BusinessError('draft_exists', 'the sample draft name is already in use', 409)
    return Draft(draft_id, ranges, notes)


def read_draft(db: sqlite3.Connection, draft_id) -> Draft:
    require_token(draft_id, 'draft_id')
    row = db.execute('SELECT ranges, notes FROM drafts WHERE id = ?', (draft_id,)).fetchone()
    if row is None:
        raise BusinessError('unknown_draft', 'draft does not exist', 404)
    return Draft(draft_id, json.loads(row['ranges']), json.loads(row['notes']))
