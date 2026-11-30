"""Fixed planned groups for an independent speaker round.

A group is identified by ``(round_id, sequence)`` and its content is the set of
planned edges recorded when the acceptance first happened.  Groups are stored
once and never rewritten, so a later key or pedal action can neither revoke nor
overwrite them.
"""

import json
import sqlite3
from dataclasses import asdict, dataclass, field

from score.notes import BusinessError, require_id

# Content groups are kept both in the fixed plan and, only after the speaker has
# stored them for the first time, in the speaker-side table.
PLAN_TABLE = 'render_plan_groups'
SPEAKER_TABLE = 'speaker_groups'


def _serialize_edges(edges) -> str:
    return json.dumps([
        asdict(edge) if hasattr(edge, '__dataclass_fields__') else dict(edge) for edge in edges
    ])


@dataclass(frozen=True)
class PlannedGroup:
    round_id: int
    sequence: int
    edges: list = field(default_factory=list)

    @property
    def pitches(self) -> set[int]:
        return {edge['pitch'] for edge in self.edges}

    def to_edges(self) -> list[dict]:
        return [dict(edge) for edge in sorted(self.edges, key=lambda e: e['ordinal'])]

    def signature(self) -> list[tuple]:
        return [(edge['ordinal'], edge['pitch'], edge['kind']) for edge in self.to_edges()]


def _row_group(row) -> PlannedGroup:
    return PlannedGroup(row['round_id'], row['sequence'], json.loads(row['edges']))


def set_round_render(db: sqlite3.Connection, round_id: int, render: bool) -> None:
    db.execute(
        'INSERT INTO round_render(round_id, render) VALUES (?, ?) '
        'ON CONFLICT(round_id) DO UPDATE SET render = excluded.render',
        (round_id, 1 if render else 0),
    )


def is_render_round(db: sqlite3.Connection, round_id: int) -> bool:
    row = db.execute('SELECT render FROM round_render WHERE round_id = ?', (round_id,)).fetchone()
    return bool(row['render']) if row is not None else False


def read_planned_group(db: sqlite3.Connection, round_id: int, sequence: int) -> PlannedGroup | None:
    row = db.execute(
        f'SELECT round_id, sequence, edges FROM {PLAN_TABLE} WHERE round_id = ? AND sequence = ?',
        (round_id, sequence),
    ).fetchone()
    return None if row is None else _row_group(row)


def require_planned_group(db: sqlite3.Connection, round_id, sequence) -> PlannedGroup:
    require_id(round_id, 'round_id')
    require_id(sequence, 'sequence')
    group = read_planned_group(db, round_id, sequence)
    if group is None:
        raise BusinessError('unknown_group', 'this acceptance has no planned group', 404)
    return group


def record_planned_group(db: sqlite3.Connection, round_id: int, sequence: int, edges) -> None:
    if not edges:
        return
    db.execute(
        f'INSERT INTO {PLAN_TABLE}(round_id, sequence, edges) VALUES (?, ?, ?)',
        (round_id, sequence, _serialize_edges(edges)),
    )


def read_planned_groups(db: sqlite3.Connection, round_id: int) -> list[PlannedGroup]:
    rows = db.execute(
        f'SELECT round_id, sequence, edges FROM {PLAN_TABLE} WHERE round_id = ? ORDER BY sequence',
        (round_id,),
    )
    return [_row_group(row) for row in rows]


def store_speaker_group(db: sqlite3.Connection, group: PlannedGroup) -> None:
    db.execute(
        f'INSERT INTO {SPEAKER_TABLE}(round_id, sequence, edges) VALUES (?, ?, ?) '
        'ON CONFLICT(round_id, sequence) DO NOTHING',
        (group.round_id, group.sequence, json.dumps(group.to_edges())),
    )


def read_speaker_group(db: sqlite3.Connection, round_id: int, sequence: int) -> PlannedGroup | None:
    row = db.execute(
        f'SELECT round_id, sequence, edges FROM {SPEAKER_TABLE} WHERE round_id = ? AND sequence = ?',
        (round_id, sequence),
    ).fetchone()
    return None if row is None else _row_group(row)


def read_speaker_groups(db: sqlite3.Connection, round_id: int) -> list[PlannedGroup]:
    rows = db.execute(
        f'SELECT round_id, sequence, edges FROM {SPEAKER_TABLE} WHERE round_id = ? ORDER BY sequence',
        (round_id,),
    )
    return [_row_group(row) for row in rows]


def check_group_content(group: PlannedGroup, edges) -> None:
    supplied = [(edge.get('ordinal'), edge.get('pitch'), edge.get('kind')) for edge in edges]
    if group.signature() != supplied:
        raise BusinessError('group_conflict', 'group content differs from the fixed plan', 409)
