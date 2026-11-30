from dataclasses import dataclass

SEATS = ('A', 'B')
SQLITE_MIN = -(2**63)
SQLITE_MAX = 2**63 - 1


class BusinessError(ValueError):
    def __init__(self, code: str, message: str, status: int):
        super().__init__(message)
        self.code = code
        self.status = status


def require_id(value, field: str) -> int:
    if type(value) is not int or not 1 <= value <= SQLITE_MAX:
        raise BusinessError('invalid_request', f'{field} must be a positive integer', 400)
    return value


def require_token(value, field: str) -> str:
    if not isinstance(value, str) or not 1 <= len(value) <= 128 or not value.strip():
        raise BusinessError('invalid_request', f'{field} must be a nonempty string of at most 128 characters', 400)
    if any(ord(character) < 32 or 0xD800 <= ord(character) <= 0xDFFF for character in value):
        raise BusinessError('invalid_request', f'{field} contains an invalid character', 400)
    return value


def require_seat_name(value) -> str:
    if value not in SEATS:
        raise BusinessError('invalid_seat', 'seat must be A or B', 422)
    return value


def is_pitch(value) -> bool:
    return type(value) is int and SQLITE_MIN <= value <= SQLITE_MAX


@dataclass(frozen=True)
class Note:
    seat: str
    beat: int
    pitch: int
    position: int


def validate_notes(raw: list) -> list[Note]:
    notes = []
    for position, entry in enumerate(raw):
        if not isinstance(entry, dict) or set(entry) != {'seat', 'beat', 'pitch'}:
            raise BusinessError('invalid_score', f'note {position} needs seat, beat and pitch', 422)
        seat, beat, pitch = entry['seat'], entry['beat'], entry['pitch']
        if seat not in SEATS:
            raise BusinessError('invalid_score', f'note {position} has an unknown seat', 422)
        if type(beat) is not int or beat < 0:
            raise BusinessError('invalid_score', f'note {position} needs a nonnegative integer beat', 422)
        if not is_pitch(pitch):
            raise BusinessError('invalid_score', f'note {position} needs an integer pitch', 422)
        notes.append(Note(seat, beat, pitch, position))
    return notes


def order_notes(notes: list[Note]) -> list[Note]:
    return sorted(notes, key=lambda note: (note.beat, note.position))
