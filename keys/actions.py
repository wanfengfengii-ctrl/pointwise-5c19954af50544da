import sqlite3

from keys.presses import register_press
from keys.receipts import ActionReceipt, read_action_receipt, record_action_receipt
from keys.releases import release_press
from keys.seats import require_seat
from review.rounds import read_round, require_open_round
from score.notes import BusinessError, is_pitch, require_token
from sound.intake import KeyChange, accept_key


def key(db: sqlite3.Connection, round_id, seat, press_id, pitch, action) -> ActionReceipt:
    rehearsal = read_round(db, round_id)
    session = require_seat(db, rehearsal.round_id, seat)
    require_token(press_id, 'press_id')
    if action not in ('down', 'up') or not is_pitch(pitch):
        raise BusinessError('invalid_request', 'key requires down or up and an integer pitch', 400)

    prior = read_action_receipt(db, round_id, seat, press_id, action)
    if prior is not None:
        if prior.pitch != pitch:
            raise BusinessError('press_conflict', 'action pitch differs from the original request', 409)
        return prior

    require_open_round(rehearsal)
    if action == 'down':
        if not session.low <= pitch <= session.high:
            raise BusinessError('pitch_out_of_range', 'pitch is outside this seat range', 422)
        press = register_press(db, round_id, seat, press_id, pitch)
    else:
        press = release_press(db, round_id, seat, press_id, pitch)

    change = KeyChange(press.round_id, press.seat, press.press_id, press.pitch, action)
    effect = accept_key(db, change)
    receipt = ActionReceipt(round_id, seat, press_id, pitch, action, **effect)
    record_action_receipt(db, receipt)
    return receipt
