from dataclasses import dataclass

from score.notes import BusinessError, Note, SEATS, is_pitch


@dataclass(frozen=True)
class SeatRange:
    low: int
    high: int

    def contains(self, pitch: int) -> bool:
        return self.low <= pitch <= self.high


def validate_ranges(raw: dict) -> dict[str, SeatRange]:
    if set(raw) != set(SEATS):
        raise BusinessError('invalid_score', 'ranges must describe seats A and B', 422)
    ranges = {}
    for seat in SEATS:
        limits = raw[seat]
        if not isinstance(limits, list) or len(limits) != 2:
            raise BusinessError('invalid_score', f'seat {seat} needs two range endpoints', 422)
        low, high = limits
        if not is_pitch(low) or not is_pitch(high) or low > high:
            raise BusinessError('invalid_score', f'seat {seat} has an invalid pitch range', 422)
        ranges[seat] = SeatRange(low, high)
    return ranges


def check_playable(notes: list[Note], ranges: dict[str, SeatRange]) -> None:
    for note in notes:
        seat_range = ranges[note.seat]
        if not seat_range.contains(note.pitch):
            raise BusinessError(
                'invalid_score',
                f'note {note.position} pitch {note.pitch} is outside seat {note.seat} range '
                f'[{seat_range.low}, {seat_range.high}]',
                422,
            )
