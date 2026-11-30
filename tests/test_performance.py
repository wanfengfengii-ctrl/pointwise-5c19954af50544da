from tests.test_preparation import ApiCase


class PerformanceTests(ApiCase):
    def test_keys_single(self):
        round_id = self.open_round()
        down = self.key(round_id, 'A', 'a', 60, 'down')
        self.assertEqual(down['sequence'], 1)
        self.assert_edges(down, [(1, 1, 60, 'start')])
        self.assertEqual(self.api.sounding(round_id), [60])
        self.assertEqual(self.key(round_id, 'A', 'a', 60, 'down'), down)
        up = self.key(round_id, 'A', 'a', 60, 'up')
        self.assertEqual(up['sequence'], 2)
        self.assert_edges(up, [(2, 1, 60, 'stop')])
        self.assertEqual(self.key(round_id, 'A', 'a', 60, 'up'), up)
        self.assertEqual(self.api.sounding(round_id), [])
        self.assert_edges(self.finish(round_id), [(1, 1, 60, 'start'), (2, 1, 60, 'stop')])

    def test_keys_single_late_retry(self):
        round_id = self.open_round()
        down = self.key(round_id, 'A', 'a', 60, 'down')
        up = self.key(round_id, 'A', 'a', 60, 'up')
        self.assertEqual(self.key(round_id, 'A', 'a', 60, 'down'), down)
        self.assertEqual(self.key(round_id, 'A', 'a', 60, 'up'), up)
        self.assertEqual(self.api.sounding(round_id), [])
        self.assert_edges(self.finish(round_id), [(1, 1, 60, 'start'), (2, 1, 60, 'stop')])
        self.assertEqual(self.key(round_id, 'A', 'a', 60, 'down'), down)
        self.assertEqual(self.key(round_id, 'A', 'a', 60, 'up'), up)
        self.rejected(409, 'round_closed', '/key', round_id=round_id, seat='A', press_id='new', pitch=60, action='down')

    def test_keys_wrong(self):
        round_id = self.open_round()
        down = self.key(round_id, 'A', 'a', 60, 'down')
        tables = ('presses', 'action_receipts', 'accepted_presses', 'live_edges')
        before = self.counts(*tables)
        self.rejected(409, 'unmatched_release', '/key', round_id=round_id, seat='B', press_id='a', pitch=60, action='up')
        self.rejected(409, 'press_conflict', '/key', round_id=round_id, seat='A', press_id='a', pitch=62, action='down')
        self.rejected(409, 'press_conflict', '/key', round_id=round_id, seat='A', press_id='a', pitch=62, action='up')
        self.assertEqual(self.api.sounding(round_id), [60])
        self.assertEqual(self.counts(*tables), before)
        self.assertEqual(self.key(round_id, 'A', 'a', 60, 'down'), down)
        self.assertEqual(self.key(round_id, 'A', 'a', 60, 'up')['sequence'], 2)
        self.assert_edges(self.finish(round_id), [(1, 1, 60, 'start'), (2, 1, 60, 'stop')])

    def test_keys_wrong_unmatched_release(self):
        round_id = self.open_round()
        self.key(round_id, 'A', 'a', 60, 'down')
        self.rejected(409, 'unmatched_release', '/key', round_id=round_id, seat='A', press_id='absent', pitch=60, action='up')
        self.rejected(422, 'pitch_out_of_range', '/key', round_id=round_id, seat='B', press_id='b', pitch=68, action='down')
        self.assertEqual(self.api.sounding(round_id), [60])
        self.assertEqual(self.key(round_id, 'A', 'a', 60, 'up')['sequence'], 2)
        self.assert_edges(self.finish(round_id), [(1, 1, 60, 'start'), (2, 1, 60, 'stop')])

    def assert_play(self, round_id, actions, expected):
        for position, (action, sounding, edges) in enumerate(zip(actions, *zip(*expected, strict=True), strict=True), start=1):
            with self.subTest(position=position, action=action):
                if len(action) == 1:
                    receipt = self.pedal(round_id, action[0])
                else:
                    receipt = self.key(round_id, *action)
                self.assertEqual(receipt['sequence'], position)
                self.assertEqual(receipt['sounding'], sounding)
                self.assertEqual(self.api.sounding(round_id), sounding)
                self.assert_edges(receipt, edges)

    def test_pedal_overlap(self):
        round_id = self.open_round()
        actions = [
            ('A', 'a', 60, 'down'), ('down',), ('B', 'b', 60, 'down'), ('A', 'a', 60, 'up'),
            ('A', 'd', 62, 'down'), ('A', 'd', 62, 'up'), ('up',), ('B', 'b', 60, 'up'),
        ]
        expected = [
            ([60], [(1, 1, 60, 'start')]), ([60], []), ([60], []), ([60], []),
            ([60, 62], [(5, 1, 62, 'start')]), ([60], [(6, 1, 62, 'stop')]),
            ([60], []), ([], [(8, 1, 60, 'stop')]),
        ]
        self.assert_play(round_id, actions, expected)
        self.assert_edges(self.finish(round_id), [
            (1, 1, 60, 'start'), (5, 1, 62, 'start'), (6, 1, 62, 'stop'), (8, 1, 60, 'stop'),
        ])

    def test_pedal_overlap_no_pedal_overlap(self):
        round_id = self.open_round()
        self.assert_play(round_id, [
            ('A', 'same', 60, 'down'), ('B', 'same', 60, 'down'),
            ('A', 'same', 60, 'up'), ('B', 'same', 60, 'up'),
        ], [([60], [(1, 1, 60, 'start')]), ([60], []), ([60], []), ([], [(4, 1, 60, 'stop')])])
        self.assert_edges(self.finish(round_id), [(1, 1, 60, 'start'), (4, 1, 60, 'stop')])

    def test_pedal_overlap_after_release_join(self):
        round_id = self.open_round()
        self.assert_play(round_id, [
            ('A', 'a', 60, 'down'), ('down',), ('A', 'a', 60, 'up'),
            ('B', 'b', 60, 'down'), ('up',), ('B', 'b', 60, 'up'),
        ], [([60], [(1, 1, 60, 'start')]), ([60], []), ([60], []), ([60], []), ([60], []), ([], [(6, 1, 60, 'stop')])])
        self.assert_edges(self.finish(round_id), [(1, 1, 60, 'start'), (6, 1, 60, 'stop')])

    def test_pedal_overlap_monitor_order(self):
        round_id = self.open_round()
        self.key(round_id, 'A', 'd', 62, 'down')
        self.key(round_id, 'A', 'a', 60, 'down')
        self.assertEqual(self.api.sounding(round_id), [60, 62])
        self.key(round_id, 'A', 'd', 62, 'up')
        self.key(round_id, 'A', 'a', 60, 'up')
        self.assert_edges(self.finish(round_id), [
            (1, 1, 62, 'start'), (2, 1, 60, 'start'), (3, 1, 62, 'stop'), (4, 1, 60, 'stop'),
        ])

    def test_pedal_pair(self):
        release_id = self.issue()
        selected = self.open_round(release_id)
        self.assert_play(selected, [('A', 'a', 60, 'down'), ('down',), ('A', 'a', 60, 'up'), ('up',)],
                         [([60], [(1, 1, 60, 'start')]), ([60], []), ([60], []), ([], [(4, 1, 60, 'stop')])])
        self.assert_edges(self.finish(selected), [(1, 1, 60, 'start'), (4, 1, 60, 'stop')])
        later = self.open_round(release_id)
        self.assert_play(later, [('down',), ('A', 'a', 60, 'down'), ('A', 'a', 60, 'up'), ('up',)],
                         [([], []), ([60], [(2, 1, 60, 'start')]), ([], [(3, 1, 60, 'stop')]), ([], [])])
        self.assert_edges(self.finish(later), [(2, 1, 60, 'start'), (3, 1, 60, 'stop')])

    def test_repeated_down_and_same_action_edge_order(self):
        round_id = self.open_round()
        self.key(round_id, 'A', 'd', 62, 'down')
        self.key(round_id, 'A', 'c', 60, 'down')
        self.pedal(round_id, 'down')
        self.key(round_id, 'A', 'e', 64, 'down')
        self.assertEqual(self.pedal(round_id, 'down')['sequence'], 5)
        self.assertEqual(self.key(round_id, 'A', 'e', 64, 'up')['sounding'], [60, 62])
        self.key(round_id, 'A', 'd', 62, 'up')
        self.key(round_id, 'A', 'c', 60, 'up')
        self.assertEqual(self.api.sounding(round_id), [60, 62])
        lift = self.pedal(round_id, 'up')
        self.assertFalse(lift['down'])
        self.assert_edges(lift, [(9, 1, 60, 'stop'), (9, 2, 62, 'stop')])
        self.assert_edges(self.finish(round_id), [
            (1, 1, 62, 'start'), (2, 1, 60, 'start'), (4, 1, 64, 'start'),
            (6, 1, 64, 'stop'), (9, 1, 60, 'stop'), (9, 2, 62, 'stop'),
        ])
