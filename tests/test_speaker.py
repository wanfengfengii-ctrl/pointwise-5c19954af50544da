from review.http import transaction
from speaker.plan import read_planned_groups
from tests.test_preparation import ApiCase


class RenderCase(ApiCase):
    def open_render(self, release_id=None, render=True):
        if release_id is None:
            release_id = self.issue()
        self.claim_both(release_id)
        opening = self.api.post('/open', parts=[
            {'release_id': release_id, 'seat': seat} for seat in ('A', 'B')
        ], render=render)
        self.assertEqual(opening['phase'], 'open')
        self.last_release = release_id
        return opening

    def send(self, round_id, sequence):
        return self.api.raw('/render/send', round_id=round_id, sequence=sequence)

    def apply(self, round_id, sequence):
        return self.api.raw('/render/apply', round_id=round_id, sequence=sequence)

    def collect(self, round_id, sequence):
        return self.api.raw('/render/collect', round_id=round_id, sequence=sequence)

    def render_state(self, round_id):
        return self.api.get(f'/render/state?round_id={round_id}')

    def planned_sequences(self, round_id):
        with transaction(self.database) as db:
            return [group.sequence for group in read_planned_groups(db, round_id)]

    def near_east_scene(self):
        """Play the SPEAKER.md exercise and return the settled round id.

        Groups 1 and 2 are played first (A:60 start, B:62 start).  Pedal down at
        group 3 snapshots 60 and 62; releasing either key (groups 4, 5) leaves
        them sounding through the pedal, so those acceptances have no edges.
        Pedal up is group 6 (stops 60 and 62).  A re-presses 60 as group 7 and B
        presses 65 as group 8.  Only groups 1, 2, 6, 7, 8 exist.
        """
        round_id = self.open_render()['round_id']
        self.key(round_id, 'A', 'a', 60, 'down')
        self.key(round_id, 'B', 'b', 62, 'down')
        first = self.apply(round_id, 1)
        second = self.apply(round_id, 2)
        assert first[0] == 200 and second[0] == 200, (first, second)
        self.pedal(round_id, 'down')
        self.key(round_id, 'A', 'a', 60, 'up')
        self.key(round_id, 'B', 'b', 62, 'up')
        self.pedal(round_id, 'up')
        self.key(round_id, 'A', 'c', 60, 'down')
        self.key(round_id, 'B', 'e', 65, 'down')
        return round_id


class RenderPolicyTests(RenderCase):
    def test_policy_present_only_for_render_rounds(self):
        opening = self.open_render()
        self.assertIsInstance(opening['policy'], str)
        self.assertIn('shared', opening['policy'].lower())
        release_id = self.last_release
        ordinary = self.api.post('/open', parts=[
            {'release_id': release_id, 'seat': 'A'}, {'release_id': release_id, 'seat': 'B'},
        ])
        self.assertNotIn('policy', ordinary)

    def test_render_flag_validation(self):
        release_id = self.issue()
        self.claim_both(release_id)
        parts = [{'release_id': release_id, 'seat': 'A'}, {'release_id': release_id, 'seat': 'B'}]
        self.rejected(400, 'invalid_request', '/open', parts=parts, render='yes')
        self.rejected(400, 'invalid_request', '/open', parts=parts, render=1)

    def test_default_render_is_ordinary(self):
        release_id = self.issue()
        self.claim_both(release_id)
        opening = self.api.post('/open', parts=[
            {'release_id': release_id, 'seat': 'A'}, {'release_id': release_id, 'seat': 'B'},
        ])
        self.assertNotIn('policy', opening)
        self.rejected(404, 'unknown_round', '/render/apply', round_id=opening['round_id'], sequence=1)

    def test_unknown_round(self):
        self.rejected(404, 'unknown_round', '/render/apply', round_id=999, sequence=1)
        self.rejected(404, 'unknown_round', '/render/send', round_id=999, sequence=1)


class RenderPlayTests(RenderCase):
    def test_held_group_blocks_shared_pitch_and_unrelated_plays(self):
        round_id = self.near_east_scene()
        self.assertEqual(self.render_state(round_id)['sounding'], [60, 62])
        # Group 6 stops both 60 and 62.  Hold it, play 7 and 8 first.
        self.assertEqual(self.apply(round_id, 7)[0], 202)  # shares 60 with held 6
        status, receipt = self.apply(round_id, 8)
        self.assertEqual(status, 200)
        self.assertEqual(receipt['sequence'], 8)
        self.assertEqual(receipt['play_sequence'], 3)
        self.assertEqual(self.render_state(round_id)['sounding'], [60, 62, 65])
        # Group 6 shares 60/62 with played groups 1 and 2, so it may play now.
        status, receipt = self.apply(round_id, 6)
        self.assertEqual(status, 200)
        self.assertEqual(receipt['sequence'], 6)
        self.assertEqual(receipt['play_sequence'], 4)
        self.assertEqual([(e['pitch'], e['kind']) for e in receipt['edges']],
                         [(60, 'stop'), (62, 'stop')])
        self.assertEqual(self.render_state(round_id)['sounding'], [65])
        # Now group 7 (60 start) can play; 6 has played.
        status, receipt = self.apply(round_id, 7)
        self.assertEqual(status, 200)
        self.assertEqual(receipt['play_sequence'], 5)
        self.assertEqual(self.render_state(round_id)['sounding'], [60, 65])

    def test_send_does_not_play(self):
        round_id = self.near_east_scene()
        status, body = self.send(round_id, 6)
        self.assertEqual(status, 200)
        self.assertEqual(body, {'round_id': round_id, 'sequence': 6})
        self.assertEqual(self.render_state(round_id)['sounding'], [60, 62])
        self.assertEqual(self.send(round_id, 6), (200, {'round_id': round_id, 'sequence': 6}))

    def test_apply_twice_returns_same_receipt(self):
        round_id = self.near_east_scene()
        first = self.apply(round_id, 8)
        self.assertEqual(first[0], 200)
        self.assertEqual(self.apply(round_id, 8), first)
        self.assertEqual(self.render_state(round_id)['sounding'], [60, 62, 65])

    def test_unknown_and_empty_difference_groups(self):
        round_id = self.near_east_scene()
        self.rejected(404, 'unknown_group', '/render/apply', round_id=round_id, sequence=3)
        self.rejected(404, 'unknown_group', '/render/apply', round_id=round_id, sequence=99)
        self.rejected(404, 'unknown_group', '/render/send', round_id=round_id, sequence=3)

    def test_collect_requires_played(self):
        round_id = self.near_east_scene()
        # A fixed group with no receipt yet stays open (202); unknown ids are 404.
        self.assertEqual(self.collect(round_id, 8)[0], 202)
        self.rejected(404, 'unknown_group', '/render/collect', round_id=round_id, sequence=3)
        self.assertEqual(self.apply(round_id, 8)[0], 200)
        status, body = self.collect(round_id, 8)
        self.assertEqual(status, 200)
        self.assertEqual(body['play_sequence'], 3)
        self.assertEqual(self.collect(round_id, 8), (status, body))

    def test_stored_group_plays_after_desk_stops(self):
        round_id = self.near_east_scene()
        self.assertEqual(self.apply(round_id, 1)[0], 200)
        self.assertEqual(self.apply(round_id, 2)[0], 200)
        self.assertEqual(self.render_state(round_id)['sounding'], [60, 62])
        # Store group 6 at the speaker (the desk has already settled its plan).
        self.assertEqual(self.send(round_id, 6)[0], 200)
        # The desk stops; bring the shared database back up and play by group id.
        self.restart()
        status, receipt = self.apply(round_id, 6)
        self.assertEqual(status, 200)
        self.assertEqual(receipt['sequence'], 6)
        self.assertEqual(receipt['play_sequence'], 3)
        self.assertEqual([(e['pitch'], e['kind']) for e in receipt['edges']],
                         [(60, 'stop'), (62, 'stop')])
        self.assertEqual(self.render_state(round_id)['sounding'], [])

    def test_group_content_conflict(self):
        round_id = self.near_east_scene()
        from review.http import transaction
        from speaker.plan import read_planned_groups, store_speaker_group

        played = self.apply(round_id, 8)
        self.assertEqual(played[0], 200)
        with transaction(self.database, write=True) as db:
            group = next(g for g in read_planned_groups(db, round_id) if g.sequence == 6)
            tampered = type(group)(group.round_id, group.sequence,
                                   [{'sequence': 6, 'ordinal': 1, 'pitch': 99, 'kind': 'start'}])
            store_speaker_group(db, tampered)
        self.rejected(409, 'group_conflict', '/render/apply', round_id=round_id, sequence=6)

    def test_played_but_uncollected_predecessor_counts(self):
        round_id = self.near_east_scene()
        # Groups 1 (A:60 start) and 2 (B:62 start) have played but no receipts
        # were collected.  Group 7 shares 60 with 1; it is eligible only once its
        # share-pitch predecessor 6 also plays, regardless of any collection.
        self.assertEqual(self.apply(round_id, 7)[0], 202)
        self.assertEqual(self.apply(round_id, 6)[0], 200)
        status, receipt = self.apply(round_id, 7)
        self.assertEqual(status, 200)
        self.assertEqual(receipt['play_sequence'], 4)

    def test_policy_matches_module(self):
        from speaker.policy import POLICY

        opening = self.open_render()
        self.assertEqual(opening['policy'], POLICY)

    def test_dropped_reply_replay_after_restart(self):
        round_id = self.near_east_scene()
        self.assertEqual(self.apply(round_id, 8)[0], 200)
        played = self.apply(round_id, 6)
        self.assertEqual(played[0], 200)
        self.assertEqual(played[1]['play_sequence'], 4)
        self.assertEqual(self.render_state(round_id)['sounding'], [65])
        # Simulate a dropped reply: the desk restarts before collecting group 6.
        self.restart()
        receipt = self.apply(round_id, 6)
        self.assertEqual(receipt[0], 200)
        self.assertEqual(receipt[1]['play_sequence'], 4)  # first result preserved
        self.assertEqual(self.render_state(round_id)['sounding'], [65])


class RenderCloseTests(RenderCase):
    def test_ordinary_replay_has_no_groups(self):
        round_id = self.open_round()
        self.key(round_id, 'A', 'a', 60, 'down')
        self.key(round_id, 'A', 'a', 60, 'up')
        record = self.finish(round_id)
        self.assertNotIn('groups', record)
        self.assert_edges(record, [(1, 1, 60, 'start'), (2, 1, 60, 'stop')])

    def test_render_empty_replay_has_empty_groups(self):
        round_id = self.open_render()['round_id']
        status, closing = self.api.raw('/close', round_id=round_id)
        self.assertEqual(status, 200)
        replay = self.api.post('/replay', **closing)
        self.assertEqual(replay['groups'], [])
        self.assertEqual(replay['edges'], [])

    def play_and_collect_all(self, round_id):
        for sequence in self.planned_sequences(round_id):
            status, body = self.apply(round_id, sequence)
            self.assertIn(status, (200, 202))
        for sequence in self.planned_sequences(round_id):
            status, body = self.apply(round_id, sequence)
            self.assertEqual(status, 200, body)
            self.assertEqual(self.collect(round_id, sequence)[0], 200)

    def test_close_pending_until_all_played_and_collected(self):
        round_id = self.near_east_scene()
        self.key(round_id, 'A', 'c', 60, 'up')
        self.key(round_id, 'B', 'e', 65, 'up')
        self.assertEqual(self.api.sounding(round_id), [])
        status, body = self.api.raw('/close', round_id=round_id)
        self.assertEqual(status, 202)
        self.assertIn('outstanding_groups', body)
        # Playing everything is not enough; collection is required.
        for sequence in self.planned_sequences(round_id):
            self.apply(round_id, sequence)
        self.assertEqual(self.api.raw('/close', round_id=round_id)[0], 202)
        for sequence in self.planned_sequences(round_id):
            self.assertEqual(self.collect(round_id, sequence)[0], 200)
        status, closing = self.api.raw('/close', round_id=round_id)
        self.assertEqual(status, 200)
        status, replay = self.api.raw('/replay', **closing)
        self.assertEqual(status, 200)
        groups = replay['groups']
        self.assertEqual([g['sequence'] for g in groups], [1, 2, 6, 7, 8, 9, 10])
        self.assertEqual([g['play_sequence'] for g in groups], list(range(1, 8)))

    def test_replay_group_order_is_play_order(self):
        round_id = self.near_east_scene()
        self.key(round_id, 'A', 'c', 60, 'up')
        self.key(round_id, 'B', 'e', 65, 'up')
        # 1, 2 already played; hold group 6 and play 8, then 6, then 7.
        self.apply(round_id, 8)
        self.apply(round_id, 6)
        self.apply(round_id, 7)
        self.play_and_collect_all(round_id)
        status, closing = self.api.raw('/close', round_id=round_id)
        self.assertEqual(status, 200)
        replay = self.api.post('/replay', **closing)
        sequences = [g['sequence'] for g in replay['groups']]
        play_order = [g['play_sequence'] for g in replay['groups']]
        self.assertEqual(sequences[:5], [1, 2, 8, 6, 7])
        self.assertEqual(play_order, sorted(play_order))
        self.assertEqual(play_order, list(range(1, len(sequences) + 1)))

    def test_render_replay_is_reclaimable_and_stable(self):
        round_id = self.near_east_scene()
        self.key(round_id, 'A', 'c', 60, 'up')
        self.key(round_id, 'B', 'e', 65, 'up')
        self.play_and_collect_all(round_id)
        status, closing = self.api.raw('/close', round_id=round_id)
        self.assertEqual(status, 200)
        first = self.api.post('/replay', **closing)
        self.restart()
        self.assertEqual(self.api.post('/replay', **closing), first)
