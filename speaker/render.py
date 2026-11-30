"""Speaker-side actual playback of fixed planned groups.

The speaker is addressed by ``(round_id, sequence)`` only.  It stores a group
the first time ``apply`` (or ``send``) reaches it, decides eligibility against
the published shared-pitch acceptance-order rule, and, once eligible, plays the
whole group in one step.  Every successful play leaves an immutable receipt.
"""

import json
import sqlite3
from dataclasses import dataclass

from score.notes import BusinessError
from speaker.pending import Pending
from speaker.plan import (
    check_group_content,
    is_render_round,
    read_planned_groups,
    read_speaker_group,
    require_planned_group,
    store_speaker_group,
)


@dataclass(frozen=True)
class PlayReceipt:
    round_id: int
    sequence: int
    play_sequence: int
    edges: list

    def as_body(self) -> dict:
        return {
            'round_id': self.round_id,
            'sequence': self.sequence,
            'play_sequence': self.play_sequence,
            'edges': self.edges,
        }


def _receipt(row) -> PlayReceipt:
    return PlayReceipt(row['round_id'], row['sequence'], row['play_sequence'], json.loads(row['edges']))


def read_play_receipt(db: sqlite3.Connection, round_id: int, sequence: int) -> PlayReceipt | None:
    row = db.execute(
        'SELECT round_id, sequence, play_sequence, edges FROM speaker_receipts '
        'WHERE round_id = ? AND sequence = ?',
        (round_id, sequence),
    ).fetchone()
    return None if row is None else _receipt(row)


def read_play_receipts(db: sqlite3.Connection, round_id: int) -> list[PlayReceipt]:
    rows = db.execute(
        'SELECT round_id, sequence, play_sequence, edges FROM speaker_receipts '
        'WHERE round_id = ? ORDER BY play_sequence',
        (round_id,),
    )
    return [_receipt(row) for row in rows]


def _next_play_sequence(db: sqlite3.Connection, round_id: int) -> int:
    row = db.execute(
        'SELECT COALESCE(MAX(play_sequence), 0) + 1 AS next FROM speaker_receipts WHERE round_id = ?',
        (round_id,),
    ).fetchone()
    return row['next']


def _require_render_round(db: sqlite3.Connection, round_id) -> None:
    from review.rounds import read_round

    read_round(db, round_id)
    if not is_render_round(db, round_id):
        raise BusinessError('unknown_round', 'there is no independent speaker round with this id', 404)


def _play_group(db: sqlite3.Connection, group) -> PlayReceipt:
    play_sequence = _next_play_sequence(db, group.round_id)
    edges = group.to_edges()
    db.execute(
        'INSERT INTO speaker_receipts(round_id, sequence, play_sequence, edges) VALUES (?, ?, ?, ?)',
        (group.round_id, group.sequence, play_sequence, json.dumps(edges)),
    )
    _apply_edges(db, group.round_id, edges)
    return PlayReceipt(group.round_id, group.sequence, play_sequence, edges)


def _apply_edges(db: sqlite3.Connection, round_id: int, edges) -> None:
    for edge in edges:
        if edge['kind'] == 'start':
            db.execute(
                'INSERT INTO speaker_sounding(round_id, pitch) VALUES (?, ?) '
                'ON CONFLICT(round_id, pitch) DO NOTHING',
                (round_id, edge['pitch']),
            )
        else:
            db.execute(
                'DELETE FROM speaker_sounding WHERE round_id = ? AND pitch = ?',
                (round_id, edge['pitch']),
            )


def read_actual_sounding(db: sqlite3.Connection, round_id: int) -> list[int]:
    rows = db.execute(
        'SELECT pitch FROM speaker_sounding WHERE round_id = ? ORDER BY pitch', (round_id,),
    )
    return [row['pitch'] for row in rows]


def _played_sequences(db: sqlite3.Connection, round_id: int) -> set[int]:
    rows = db.execute('SELECT sequence FROM speaker_receipts WHERE round_id = ?', (round_id,))
    return {row['sequence'] for row in rows}


def _share_pitch_predecessors(db: sqlite3.Connection, group) -> list[int]:
    """Earlier-accepted groups sharing at least one pitch with this group.

    The plan is fixed at acceptance time, so a share-pitch predecessor blocks
    even before the speaker has ever stored it (for example a held group the
    desk has not sent yet).  Groups that share no pitch never block.
    """
    pitches = group.pitches
    return [
        other.sequence for other in read_planned_groups(db, group.round_id)
        if other.sequence < group.sequence and other.pitches & pitches
    ]


def _is_eligible(db: sqlite3.Connection, group) -> bool:
    played = _played_sequences(db, group.round_id)
    return all(sequence in played for sequence in _share_pitch_predecessors(db, group))


def apply(db: sqlite3.Connection, round_id, sequence):
    """First apply or re-claim of an actual-play receipt."""
    _require_render_round(db, round_id)
    planned = require_planned_group(db, round_id, sequence)
    existing = read_play_receipt(db, round_id, sequence)
    if existing is not None:
        return existing.as_body()

    stored = read_speaker_group(db, round_id, sequence)
    if stored is not None:
        check_group_content(planned, stored.to_edges())
    store_speaker_group(db, planned)

    if not _is_eligible(db, planned):
        return Pending({'round_id': round_id, 'sequence': sequence, 'status': 'pending'})
    return _play_group(db, planned).as_body()


def state(db: sqlite3.Connection, round_id) -> dict:
    _require_render_round(db, round_id)
    return {'round_id': round_id, 'sounding': read_actual_sounding(db, round_id)}


def collect(db: sqlite3.Connection, round_id, sequence):
    """Performance desk collects the speaker's receipt for a fixed planned group."""
    _require_render_round(db, round_id)
    planned = require_planned_group(db, round_id, sequence)
    receipt = read_play_receipt(db, round_id, sequence)
    if receipt is None:
        # The fixed group exists but has no actual-play receipt yet: keep it open
        # for a later retry rather than reporting it unknown.
        return Pending({'round_id': round_id, 'sequence': sequence, 'status': 'pending'})
    check_group_content(planned, receipt.edges)
    db.execute(
        'INSERT INTO render_collected(round_id, sequence) VALUES (?, ?) '
        'ON CONFLICT(round_id, sequence) DO NOTHING',
        (round_id, sequence),
    )
    return receipt.as_body()


def send(db: sqlite3.Connection, round_id, sequence) -> dict:
    """Performance desk hands a fixed group to the speaker without playing it."""
    _require_render_round(db, round_id)
    planned = require_planned_group(db, round_id, sequence)
    stored = read_speaker_group(db, round_id, sequence)
    if stored is not None:
        check_group_content(planned, stored.to_edges())
    store_speaker_group(db, planned)
    db.execute(
        'INSERT INTO render_sent(round_id, sequence) VALUES (?, ?) '
        'ON CONFLICT(round_id, sequence) DO NOTHING',
        (round_id, sequence),
    )
    return {'round_id': round_id, 'sequence': sequence}


def collected_sequences(db: sqlite3.Connection, round_id: int) -> set[int]:
    rows = db.execute('SELECT sequence FROM render_collected WHERE round_id = ?', (round_id,))
    return {row['sequence'] for row in rows}


def planned_sequences(db: sqlite3.Connection, round_id: int) -> set[int]:
    return {group.sequence for group in read_planned_groups(db, round_id)}


def outstanding_groups(db: sqlite3.Connection, round_id: int) -> list[int]:
    """Planned groups not yet played, plus played groups not yet collected."""
    planned = planned_sequences(db, round_id)
    played = _played_sequences(db, round_id)
    collected = collected_sequences(db, round_id)
    return sorted((planned - played) | (played - collected))


def is_fully_collected(db: sqlite3.Connection, round_id: int) -> bool:
    return not outstanding_groups(db, round_id)
