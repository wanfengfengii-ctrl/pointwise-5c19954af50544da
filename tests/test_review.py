from tests.test_preparation import ApiCase


class ReviewTests(ApiCase):
    def test_close_pending(self):
        round_id = self.open_round()
        self.key(round_id, 'A', 'a', 60, 'down')
        self.pedal(round_id, 'down')
        self.key(round_id, 'A', 'a', 60, 'up')
        self.assertEqual(self.api.sounding(round_id), [60])
        self.rejected(409, 'round_pending', '/close', round_id=round_id)
        self.assertEqual(self.counts('replays', 'replay_claims'), (0, 0))
        with self.subTest('unfinished round remains open'):
            self.assertEqual(self.pedal(round_id, 'up')['sequence'], 4)
            self.assertEqual(self.api.sounding(round_id), [])
        record = self.finish(round_id)
        self.assert_edges(record, [(1, 1, 60, 'start'), (4, 1, 60, 'stop')])
        self.assertEqual(self.api.post('/replay', round_id=round_id, replay_id=record['replay_id']), record)

    def test_close_pending_physical_press(self):
        round_id = self.open_round()
        self.key(round_id, 'A', 'a', 60, 'down')
        self.rejected(409, 'round_pending', '/close', round_id=round_id)
        self.assertEqual(self.counts('replays'), (0,))
        self.assertEqual(self.key(round_id, 'A', 'a', 60, 'up')['sequence'], 2)
        self.assert_edges(self.finish(round_id), [(1, 1, 60, 'start'), (2, 1, 60, 'stop')])

    def test_close_pending_edge_order(self):
        round_id = self.open_round()
        self.key(round_id, 'A', 'd', 62, 'down')
        self.key(round_id, 'A', 'd', 62, 'up')
        self.key(round_id, 'A', 'a', 60, 'down')
        self.pedal(round_id, 'down')
        self.key(round_id, 'A', 'a', 60, 'up')
        self.rejected(409, 'round_pending', '/close', round_id=round_id)
        self.assertEqual(self.counts('replays'), (0,))
        self.assertEqual(self.pedal(round_id, 'up')['sequence'], 6)
        record = self.finish(round_id)
        self.assert_edges(record, [(1, 1, 62, 'start'), (2, 1, 62, 'stop'), (3, 1, 60, 'start'), (6, 1, 60, 'stop')])
        self.assertEqual(self.api.post('/replay', round_id=round_id, replay_id=record['replay_id']), record)
        self.assertEqual(self.counts('replays', 'replay_claims'), (1, 1))

    def test_close_empty(self):
        round_id = self.open_round()
        self.assertEqual(self.api.sounding(round_id), [])
        record = self.finish(round_id)
        self.assert_edges(record, [])
        self.assertEqual(self.api.post('/replay', round_id=round_id, replay_id=record['replay_id']), record)
        self.rejected(409, 'round_closed', '/close', round_id=round_id)
        self.rejected(409, 'round_closed', '/pedal', round_id=round_id, action='down')
        self.assertEqual(self.counts('replays', 'replay_claims'), (1, 1))

    def test_close_empty_cross_round(self):
        release_id = self.issue()
        first = self.open_round(release_id)
        second = self.open_round(release_id)
        first_close = self.api.post('/close', round_id=first)
        second_close = self.api.post('/close', round_id=second)
        self.rejected(404, 'unknown_replay', '/replay', round_id=first, replay_id=second_close['replay_id'])
        self.rejected(404, 'unknown_replay', '/replay', round_id=second, replay_id=first_close['replay_id'])
        self.assertEqual(self.counts('replay_claims'), (0,))
        self.assert_edges(self.api.post('/replay', **first_close), [])
        self.assert_edges(self.api.post('/replay', **second_close), [])
        self.assertEqual(self.counts('replays', 'replay_claims'), (2, 2))
