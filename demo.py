import json
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from review.http import make_server
from seed import sample_score, seed


class Api:
    def __init__(self, base_url):
        self.base_url = base_url

    def post(self, path, **body):
        request = Request(
            self.base_url + path, data=json.dumps(body).encode('utf-8'),
            headers={'Content-Type': 'application/json'}, method='POST',
        )
        with urlopen(request, timeout=5) as response:
            return json.load(response)

    def raw(self, path, **body):
        """POST and return (status, decoded body) without raising on non-2xx."""
        request = Request(
            self.base_url + path, data=json.dumps(body).encode('utf-8'),
            headers={'Content-Type': 'application/json'}, method='POST',
        )
        try:
            with urlopen(request, timeout=5) as response:
                return response.status, json.load(response)
        except HTTPError as error:
            with error:
                return error.code, json.load(error)

    def get(self, path):
        with urlopen(self.base_url + path, timeout=5) as response:
            return json.load(response)

    def sounding(self, round_id):
        query = urlencode({'round_id': round_id})
        with urlopen(f'{self.base_url}/monitor?{query}', timeout=5) as response:
            return json.load(response)['sounding']


@contextmanager
def running_server(database):
    with make_server(database) as server:
        worker = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True)
        worker.start()
        try:
            host, port = server.server_address
            yield Api(f'http://{host}:{port}')
        finally:
            server.shutdown()
            worker.join()


def part_pair(release_id):
    return [{'release_id': release_id, 'seat': seat} for seat in ('A', 'B')]


def key_body(seat, press_id, pitch, action):
    return {'seat': seat, 'press_id': press_id, 'pitch': pitch, 'action': action}


def edge_positions(edges):
    return [[edge['sequence'], edge['pitch'], edge['kind']] for edge in edges]


def play_sample(api, release_id):
    references = part_pair(release_id)
    claims = [api.post('/claim', **reference) for reference in references]
    opening = api.post('/open', parts=references)
    round_id = opening['round_id']
    actions = [
        ('/key', key_body('A', 'a', 60, 'down')),
        ('/pedal', {'action': 'down'}),
        ('/key', key_body('B', 'b', 60, 'down')),
        ('/key', key_body('A', 'a', 60, 'up')),
        ('/key', key_body('A', 'd', 62, 'down')),
        ('/key', key_body('A', 'd', 62, 'up')),
        ('/pedal', {'action': 'up'}),
        ('/key', key_body('B', 'b', 60, 'up')),
    ]
    receipts = []
    sounding = []
    for path, body in actions:
        receipts.append(api.post(path, round_id=round_id, **body))
        sounding.append(api.sounding(round_id))
    closing = api.post('/close', round_id=round_id)
    replay = api.post('/replay', **closing)
    return {'claims': claims, 'opening': opening, 'actions': actions, 'receipts': receipts,
            'sounding': sounding, 'replay': replay}


def _scenario(case_id, input_data, expected, actual, downstream_expected, downstream_actual, code_paths, oracle):
    if actual != expected or downstream_actual != downstream_expected:
        raise AssertionError(f'{case_id}: {actual!r}, downstream {downstream_actual!r}')
    print('POINTWISE_SCENARIO ' + json.dumps({
        'case_id': case_id, 'input': input_data, 'expected': expected, 'actual': actual,
        'downstream_expected': downstream_expected, 'downstream_actual': downstream_actual,
        'code_paths': code_paths, 'oracle': oracle,
    }, sort_keys=True))


def main():
    with TemporaryDirectory() as directory:
        database = Path(directory) / 'rehearsal.sqlite3'
        prepared = seed(database)
        with running_server(database) as api:
            result = play_sample(api, prepared['release_id'])
            reclaimed = api.post('/claim', **part_pair(prepared['release_id'])[0])
            if reclaimed != result['claims'][0]:
                raise AssertionError('the first claim changed after the rehearsal')
        fixed_parts = {
            claim['seat']: {
                'revision_id': claim['part']['revision_id'],
                'notes': [[note['beat'], note['pitch'], note['position']] for note in claim['part']['notes']],
            }
            for claim in result['claims']
        }
        _scenario('prepare_ok', sample_score(),
                  {'A': {'revision_id': prepared['revision_id'], 'notes': [[0, 60, 2], [0, 64, 3], [2, 62, 0]]},
                   'B': {'revision_id': prepared['revision_id'], 'notes': [[0, 60, 1], [2, 58, 4]]}},
                  fixed_parts, {'release_id': prepared['release_id'], 'phase': 'open'},
                  {field: result['opening'][field] for field in ('release_id', 'phase')},
                  ['score/revisions.py', 'parts/extraction.py', 'parts/claims.py', 'review/rounds.py'],
                  'Read the five input notes by beat and use their input positions to break ties within each seat.')
        sequences = [receipt['sequence'] for receipt in result['receipts']]
        if sequences != list(range(1, 9)):
            raise AssertionError(f'unexpected acceptance order: {sequences}')
        expected_sounding = [[60], [60], [60], [60], [60, 62], [60], [60], []]
        if [receipt['sounding'] for receipt in result['receipts']] != expected_sounding:
            raise AssertionError('action receipts and expected sounding disagree')
        _scenario('pedal_overlap', result['actions'], expected_sounding, result['sounding'],
                  [[1, 60, 'start'], [5, 62, 'start'], [6, 62, 'stop'], [8, 60, 'stop']],
                  edge_positions(result['replay']['edges']),
                  ['keys/actions.py', 'sound/intake.py', 'sound/pedal.py', 'sound/voices.py', 'sound/edges.py', 'review/replay.py'],
                  'Only A:a is held by the pedal. B:b keeps C alive until step 8, and D ends at its own release.')


if __name__ == '__main__':
    main()
