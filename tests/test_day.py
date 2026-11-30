from demo import part_pair
from tests.test_preparation import ApiCase


class DayTests(ApiCase):
    def test_http_day_survives_reopening_at_play_and_review(self):
        revision = self.freeze()
        release_id = self.issue(revision)
        claim_a, claim_b = self.claim_both(release_id)
        self.assertEqual(claim_a['part']['revision_id'], revision['revision_id'])
        self.assertEqual(claim_b['part']['revision_id'], revision['revision_id'])
        opening = self.api.post('/open', parts=part_pair(release_id))
        round_id = opening['round_id']
        first = self.key(round_id, 'A', 'a', 60, 'down')
        self.assertEqual(self.pedal(round_id, 'down')['sequence'], 2)
        second = self.key(round_id, 'B', 'b', 60, 'down')
        self.assertEqual(second['sequence'], 3)
        released = self.key(round_id, 'A', 'a', 60, 'up')
        self.assertEqual(released['sequence'], 4)

        self.restart()
        self.assertEqual(self.api.sounding(round_id), [60])
        self.assertEqual(self.key(round_id, 'A', 'a', 60, 'down'), first)
        self.assertEqual(self.key(round_id, 'A', 'a', 60, 'up'), released)
        self.assertEqual(self.key(round_id, 'B', 'b', 60, 'down'), second)
        self.assertEqual(self.key(round_id, 'A', 'd', 62, 'down')['sequence'], 5)
        self.assertEqual(self.api.sounding(round_id), [60, 62])
        self.assertEqual(self.key(round_id, 'A', 'd', 62, 'up')['sequence'], 6)
        self.assertEqual(self.api.sounding(round_id), [60])
        lift = self.pedal(round_id, 'up')
        self.assertEqual(lift['sequence'], 7)
        self.assertEqual(lift['edges'], [])
        self.assertEqual(self.api.sounding(round_id), [60])
        self.assertEqual(self.key(round_id, 'B', 'b', 60, 'up')['sequence'], 8)
        sealed = self.finish(round_id)
        self.assert_edges(sealed, [(1, 1, 60, 'start'), (5, 1, 62, 'start'), (6, 1, 62, 'stop'), (8, 1, 60, 'stop')])

        self.restart()
        self.assertEqual(self.api.sounding(round_id), [])
        self.assertEqual(self.api.post('/replay', round_id=round_id, replay_id=sealed['replay_id']), sealed)
        self.assertEqual(self.api.post('/claim', release_id=release_id, seat='A'), claim_a)
        self.assertEqual(self.api.post('/claim', release_id=release_id, seat='B'), claim_b)
        self.assertEqual(self.counts('rounds', 'live_edges', 'replays', 'replay_claims'), (1, 4, 1, 1))
