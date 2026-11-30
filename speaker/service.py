"""Independent-speaker HTTP-facing operations.

Thin wrappers that translate between the JSON wire format and the speaker
engine while the performance desk and the speaker share one database.
"""

from dataclasses import asdict

from speaker.pending import Pending
from speaker.render import apply as _apply, collect as _collect, send as _send


def _body(result):
    if isinstance(result, Pending):
        return result.body, result.status
    if hasattr(result, '__dataclass_fields__'):
        result = asdict(result)
    return result, 200


def send(db, round_id, sequence):
    return _body(_send(db, round_id, sequence))


def apply(db, round_id, sequence):
    return _body(_apply(db, round_id, sequence))


def collect(db, round_id, sequence):
    return _body(_collect(db, round_id, sequence))
