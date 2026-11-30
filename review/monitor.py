import sqlite3

from review.rounds import read_round
from sound.voices import read_sounding


def monitor(db: sqlite3.Connection, round_id) -> dict:
    rehearsal = read_round(db, round_id)
    return {'round_id': rehearsal.round_id, 'sounding': read_sounding(db, rehearsal.round_id)}
