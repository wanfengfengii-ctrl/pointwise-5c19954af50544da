import json
import sqlite3
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class ActionReceipt:
    round_id: int
    seat: str
    press_id: str
    pitch: int
    action: str
    sequence: int
    sounding: list[int]
    edges: list[dict]


def read_action_receipt(
    db: sqlite3.Connection, round_id: int, seat: str, press_id: str, action: str,
) -> ActionReceipt | None:
    row = db.execute(
        'SELECT payload FROM action_receipts WHERE round_id = ? AND seat = ? AND press_id = ? AND action = ?',
        (round_id, seat, press_id, action),
    ).fetchone()
    if row is None:
        return None
    return ActionReceipt(**json.loads(row['payload']))


def record_action_receipt(db: sqlite3.Connection, receipt: ActionReceipt) -> None:
    db.execute(
        'INSERT INTO action_receipts(round_id, seat, press_id, action, payload) VALUES (?, ?, ?, ?, ?)',
        (receipt.round_id, receipt.seat, receipt.press_id, receipt.action, json.dumps(asdict(receipt))),
    )
