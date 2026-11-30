from dataclasses import dataclass

from score.notes import Note, SEATS
from score.ranges import SeatRange
from score.revisions import ScoreRevision


@dataclass(frozen=True)
class PartContents:
    revision_id: int
    seat: str
    range: SeatRange
    notes: list[Note]

    @classmethod
    def from_dict(cls, contents: dict) -> 'PartContents':
        return cls(
            contents['revision_id'], contents['seat'], SeatRange(**contents['range']),
            [Note(**note) for note in contents['notes']],
        )


def extract_parts(revision: ScoreRevision) -> list[PartContents]:
    by_seat: dict[str, list[Note]] = {seat: [] for seat in SEATS}
    for note in revision.notes:
        by_seat[note.seat].append(note)
    return [
        PartContents(revision.revision_id, seat, revision.ranges[seat], by_seat[seat])
        for seat in SEATS
    ]
