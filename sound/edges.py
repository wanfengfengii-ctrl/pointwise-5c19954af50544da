import sqlite3
from dataclasses import dataclass


@dataclass(frozen=True)
class Edge:
    sequence: int
    ordinal: int
    pitch: int
    kind: str


def append_edges(
    db: sqlite3.Connection, round_id: int, sequence: int, before: set[int], after: set[int],
) -> list[Edge]:
    edges = [
        Edge(sequence, ordinal, pitch, 'start' if pitch in after else 'stop')
        for ordinal, pitch in enumerate(sorted(before ^ after), start=1)
    ]
    db.executemany(
        'INSERT INTO live_edges(round_id, sequence, ordinal, pitch, kind) VALUES (?, ?, ?, ?, ?)',
        [(round_id, edge.sequence, edge.ordinal, edge.pitch, edge.kind) for edge in edges],
    )
    return edges


def read_edges(db: sqlite3.Connection, round_id: int) -> list[Edge]:
    rows = db.execute(
        'SELECT sequence, ordinal, pitch, kind FROM live_edges WHERE round_id = ? ORDER BY sequence, ordinal',
        (round_id,),
    )
    return [Edge(row['sequence'], row['ordinal'], row['pitch'], row['kind']) for row in rows]
