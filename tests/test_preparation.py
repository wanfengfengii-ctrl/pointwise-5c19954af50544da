import json
import unittest
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError

from demo import key_body, part_pair, running_server
from review.http import transaction
from seed import sample_score, seed


class ApiCase(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.database = Path(directory) / 'rehearsal.sqlite3'
        self.server = self.enterContext(ExitStack())
        self.restart()

    def restart(self):
        self.server.close()
        self.api = self.server.enter_context(running_server(self.database))

    def rejected(self, status, code, path, **body):
        with self.assertRaises(HTTPError) as caught:
            self.api.post(path, **body)
        with caught.exception as error:
            self.assertEqual(error.code, status)
            self.assertEqual(json.load(error)['error']['code'], code)

    def counts(self, *tables):
        with transaction(self.database) as db:
            return tuple(db.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0] for table in tables)

    def freeze(self, score=None):
        return self.api.post('/freeze', **(sample_score() if score is None else score))

    def issue(self, revision=None):
        if revision is None:
            revision = self.freeze()
        return self.api.post('/issue', revision_id=revision['revision_id'])['release_id']

    def claim_both(self, release_id):
        return [self.api.post('/claim', **reference) for reference in part_pair(release_id)]

    def open_round(self, release_id=None):
        if release_id is None:
            release_id = self.issue()
        self.claim_both(release_id)
        opening = self.api.post('/open', parts=part_pair(release_id))
        self.assertEqual(opening['phase'], 'open')
        self.assertEqual(opening['release_id'], release_id)
        return opening['round_id']

    def key(self, round_id, seat, press_id, pitch, action):
        return self.api.post('/key', round_id=round_id, **key_body(seat, press_id, pitch, action))

    def pedal(self, round_id, action):
        return self.api.post('/pedal', round_id=round_id, action=action)

    def finish(self, round_id):
        closing = self.api.post('/close', round_id=round_id)
        self.assertEqual(closing['round_id'], round_id)
        return self.api.post('/replay', **closing)

    def assert_edges(self, replay, expected):
        edges = [(edge['sequence'], edge['ordinal'], edge['pitch'], edge['kind']) for edge in replay['edges']]
        self.assertEqual(edges, expected)


class PreparationTests(ApiCase):
    def test_prepare_ok(self):
        score = sample_score()
        self.assertEqual(self.api.post('/drafts', **score), score)
        revision = self.api.post('/freeze', draft_id=score['draft_id'])
        self.assertEqual(revision['draft_id'], score['draft_id'])
        self.assertEqual(revision['ranges'], {'A': {'low': 60, 'high': 72}, 'B': {'low': 55, 'high': 67}})
        self.assertEqual([note['position'] for note in revision['notes']], [1, 2, 3, 0, 4])
        release_id = self.issue(revision)
        first, second = self.claim_both(release_id)
        self.assertEqual((first['seat'], second['seat']), ('A', 'B'))
        self.assertNotEqual(first['claim_id'], second['claim_id'])
        for claim, expected in ((first, [(0, 60), (0, 64), (2, 62)]), (second, [(0, 60), (2, 58)])):
            part = claim['part']
            self.assertEqual(part['seat'], claim['seat'])
            self.assertEqual(part['revision_id'], revision['revision_id'])
            self.assertEqual([(note['beat'], note['pitch']) for note in part['notes']], expected)
        self.assertEqual(self.api.post('/claim', release_id=release_id, seat='A'), first)
        self.rejected(422, 'invalid_seat', '/claim', release_id=release_id, seat='C')
        self.assertEqual(self.counts('part_claims'), (2,))

    def test_prepare_ok_frozen_source(self):
        score = sample_score()
        old_revision = self.freeze(score)
        old_release = self.issue(old_revision)
        old_parts = self.claim_both(old_release)
        score['notes'][0]['pitch'] = 65
        score['ranges']['A'] = [59, 73]
        self.api.post('/drafts', **score)
        later_release = self.issue(old_revision)
        later_parts = self.claim_both(later_release)
        self.assertNotEqual(old_release, later_release)
        self.assertEqual([claim['part'] for claim in later_parts], [claim['part'] for claim in old_parts])
        new_revision = self.api.post('/freeze', draft_id=score['draft_id'])
        self.assertNotEqual(new_revision['revision_id'], old_revision['revision_id'])
        new_parts = self.claim_both(self.issue(new_revision))
        self.assertEqual(new_parts[0]['part']['range'], {'low': 59, 'high': 73})
        self.assertEqual([note['pitch'] for note in new_parts[0]['part']['notes']], [60, 64, 65])

    def test_prepare_ok_claim_receipt(self):
        release_id = self.issue()
        first = self.api.post('/claim', release_id=release_id, seat='A')
        second = self.api.post('/claim', release_id=release_id, seat='B')
        self.restart()
        self.assertEqual(self.api.post('/claim', release_id=release_id, seat='A'), first)
        with transaction(self.database) as db:
            rows = db.execute('SELECT id, seat FROM part_claims ORDER BY id').fetchall()
        self.assertEqual([tuple(row) for row in rows], [(first['claim_id'], 'A'), (second['claim_id'], 'B')])

    def test_prepare_ok_seed_repeat(self):
        initial = seed(self.database)
        first, _ = self.claim_both(initial['release_id'])
        round_id = self.open_round(initial['release_id'])
        recorded = self.finish(round_id)
        edited = sample_score()
        edited['notes'][0]['pitch'] = 63
        self.api.post('/drafts', **edited)
        tables = ('drafts', 'revisions', 'releases', 'part_claims', 'rounds', 'replays', 'replay_claims')
        before = self.counts(*tables)
        self.assertEqual(seed(self.database), initial)
        self.restart()
        self.assertEqual(seed(self.database), initial)
        self.assertEqual(self.counts(*tables), before)
        self.assertEqual(self.api.post('/claim', release_id=initial['release_id'], seat='A'), first)
        self.assertEqual(self.api.post('/replay', round_id=round_id, replay_id=recorded['replay_id']), recorded)
        current = self.api.post('/freeze', draft_id=initial['draft_id'])
        self.assertEqual([note['pitch'] for note in current['notes'] if note['position'] == 0], [63])

    def assert_rejected_score_leaves_old_release(self, invalid_score):
        old_revision = self.freeze()
        release_id = self.issue(old_revision)
        first, _ = self.claim_both(release_id)
        tables = ('drafts', 'revisions', 'releases', 'issued_parts', 'part_claims')
        before = self.counts(*tables)
        self.rejected(422, 'invalid_score', '/freeze', **invalid_score)
        self.rejected(404, 'unknown_revision', '/issue', revision_id=old_revision['revision_id'] + 1)
        self.assertEqual(self.counts(*tables), before)
        self.assertEqual(self.api.post('/claim', release_id=release_id, seat='A'), first)
        restored = self.api.post('/freeze', draft_id=old_revision['draft_id'])
        self.assertEqual(restored['notes'], old_revision['notes'])
        self.assertEqual(restored['ranges'], old_revision['ranges'])

    def test_score_invalid(self):
        invalid = sample_score()
        invalid['notes'][1]['pitch'] = 68
        self.assert_rejected_score_leaves_old_release(invalid)

    def test_score_invalid_negative_beat(self):
        invalid = sample_score()
        invalid['notes'][0]['beat'] = -1
        self.assert_rejected_score_leaves_old_release(invalid)

    def test_score_invalid_noninteger_beat_and_pitch(self):
        score = sample_score()
        for field, value in (('beat', True), ('beat', None), ('pitch', '60'), ('pitch', 60.5)):
            with self.subTest(field=field, value=value):
                edited = {**score, 'notes': [{**score['notes'][0], field: value}]}
                self.rejected(422, 'invalid_score', '/freeze', **edited)
        self.assertEqual(self.counts('revisions', 'releases'), (0, 0))

    def assert_rejected_mixed_pair(self, first, second):
        self.claim_both(first)
        self.claim_both(second)
        self.rejected(409, 'mixed_releases', '/open', parts=[
            {'release_id': first, 'seat': 'A'}, {'release_id': second, 'seat': 'B'},
        ])
        self.assertEqual(self.counts('rounds', 'seat_sessions', 'sequences'), (0, 0, 0))
        self.open_round(first)
        self.assertEqual(self.counts('rounds', 'seat_sessions', 'sequences'), (1, 2, 1))

    def test_parts_mixed(self):
        self.assert_rejected_mixed_pair(self.issue(), self.issue())

    def test_parts_mixed_same_revision(self):
        revision = self.freeze()
        self.assert_rejected_mixed_pair(self.issue(revision), self.issue(revision))

    def test_parts_mixed_claim_pair(self):
        release_id = self.issue()
        references = part_pair(release_id)
        self.api.post('/claim', **references[0])
        self.rejected(409, 'part_unclaimed', '/open', parts=references)
        self.rejected(422, 'invalid_pair', '/open', parts=[references[0], references[0]])
        self.assertEqual(self.counts('rounds', 'seat_sessions', 'sequences'), (0, 0, 0))
        self.api.post('/claim', **references[1])
        opening = self.api.post('/open', parts=list(reversed(references)))
        self.assertEqual(self.key(opening['round_id'], 'B', 'b', 60, 'down')['sequence'], 1)
        self.assertEqual(self.api.sounding(opening['round_id']), [60])
