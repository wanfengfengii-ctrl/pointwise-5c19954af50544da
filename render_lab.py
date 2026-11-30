"""Run the original rehearsal with the speaker exercise inputs over loopback HTTP."""

import argparse
import json
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from demo import key_body, part_pair
from parts.claims import claim
from review.http import make_server, serve, transaction
from review.rounds import open as open_round
from seed import seed


STEPS = (
    ("/key", key_body("A", "c", 60, "down")),
    ("/key", key_body("B", "d", 62, "down")),
    ("/pedal", {"action": "down"}),
    ("/key", key_body("A", "c", 60, "up")),
    ("/key", key_body("B", "d", 62, "up")),
    ("/pedal", {"action": "up"}),
    ("/key", key_body("A", "c2", 60, "down")),
    ("/key", key_body("B", "e", 65, "down")),
    ("/key", key_body("A", "c2", 60, "up")),
    ("/key", key_body("B", "e", 65, "up")),
)


@contextmanager
def running_endpoint(server):
    """Serve one bound loopback server until the caller leaves the context."""
    with server:
        worker = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        worker.start()
        try:
            host, port = server.server_address[:2]
            yield f"http://{host}:{port}"
        finally:
            server.shutdown()
            worker.join()


def request(base_url, path, body=None, *, discard_reply=False):
    """Make a real request. Optionally leave the server reply body unread."""
    data = None if body is None else json.dumps(body).encode("utf-8")
    headers = {} if data is None else {"Content-Type": "application/json"}
    outgoing = Request(base_url + path, data=data, headers=headers)
    try:
        response = urlopen(outgoing, timeout=5)
    except HTTPError as error:
        response = error
    with response:
        return response.status, None if discard_reply else json.load(response)


def prepare_preview(database):
    release = seed(database)["release_id"]
    references = part_pair(release)
    with transaction(database, write=True) as db:
        for reference in references:
            claim(db, **reference)
        return open_round(db, references)['round_id']


def play_step(base_url, round_id, index, *, discard_reply=False):
    path, fields = STEPS[index - 1]
    return request(base_url, path, {**fields, "round_id": round_id}, discard_reply=discard_reply)


def check_fixture():
    with TemporaryDirectory() as directory:
        main_db = Path(directory) / "rehearsal.sqlite3"
        peer_db = Path(directory) / "peer.sqlite3"
        round_id = prepare_preview(main_db)
        peer_round = prepare_preview(peer_db)
        monitor = f"/monitor?round_id={round_id}"
        peer_monitor = f"/monitor?round_id={peer_round}"
        silent = {"round_id": round_id, "sounding": []}
        with running_endpoint(make_server(peer_db)) as peer:
            with running_endpoint(make_server(main_db)) as main:
                for index in range(1, 6):
                    status, receipt = play_step(main, round_id, index)
                    assert status == 200 and receipt["sequence"] == index, (status, receipt)
                assert request(main, monitor) == (200, {"round_id": round_id, "sounding": [60, 62]})
                assert request(peer, peer_monitor) == (200, {"round_id": peer_round, "sounding": []})
                assert play_step(main, round_id, 6, discard_reply=True) == (200, None)
            assert request(peer, peer_monitor) == (200, {"round_id": peer_round, "sounding": []})
        with running_endpoint(make_server(main_db)) as main:
            assert request(main, monitor) == (200, silent)
            statuses = []
            for index in range(7, 11):
                status, receipt = play_step(main, round_id, index)
                assert status == 200 and receipt["sequence"] == index, (status, receipt)
                statuses.append(receipt["sounding"])
            assert statuses == [[60], [60, 65], [65], []], statuses
            status, closing = request(main, "/close", {"round_id": round_id})
            assert status == 200, closing
            status, replay = request(main, "/replay", closing)
            assert status == 200, replay
            edges = [(edge["sequence"], edge["pitch"], edge["kind"]) for edge in replay["edges"]]
            assert edges == [(1, 60, "start"), (2, 62, "start"), (6, 60, "stop"), (6, 62, "stop"),
                             (7, 60, "start"), (8, 65, "start"), (9, 60, "stop"), (10, 65, "stop")], edges
            print(json.dumps({"round_id": round_id, "sounding_after_reopen": silent["sounding"],
                              "sounding_after_steps_7_to_10": statuses, "ordinary_replay_edges": edges}))


def prepare_render(database):
    """Seed one release, claim both seats and open it with the independent speaker."""
    release = seed(database)["release_id"]
    references = part_pair(release)
    with transaction(database, write=True) as db:
        for reference in references:
            claim(db, **reference)
        return open_round(db, references, render=True)["round_id"]


def speaker_step(base_url, round_id, path, body, *, discard_reply=False):
    return request(base_url, path, {**body, "round_id": round_id}, discard_reply=discard_reply)


def check_speaker_fixture():
    with TemporaryDirectory() as directory:
        database = Path(directory) / "render.sqlite3"
        round_id = prepare_render(database)
        with running_endpoint(make_server(database)) as desk:
            # Acceptances 1..8: A:60 down, B:62 down, pedal down, A:60 up,
            # B:62 up, pedal up (group 6), A:60 down (group 7), B:65 down (group 8).
            for path, body in STEPS:
                speaker_step(desk, round_id, path, body)
            state = lambda: request(desk, f"/render/state?round_id={round_id}")
            assert state() == (200, {"round_id": round_id, "sounding": []}), state()
            status, first = speaker_step(desk, round_id, "/render/apply", {"sequence": 1})
            assert status == 200 and first["play_sequence"] == 1, first
            status, second = speaker_step(desk, round_id, "/render/apply", {"sequence": 2})
            assert status == 200 and second["play_sequence"] == 2, second
            assert state() == (200, {"round_id": round_id, "sounding": [60, 62]}), state()
            # Hold group 6 (never applied); group 7 shares 60 and must wait (202).
            status, pending = speaker_step(desk, round_id, "/render/apply", {"sequence": 7})
            assert status == 202, pending
            status, played8 = speaker_step(desk, round_id, "/render/apply", {"sequence": 8})
            assert status == 200 and played8["play_sequence"] == 3, played8
            assert state() == (200, {"round_id": round_id, "sounding": [60, 62, 65]}), state()
            # Play group 6 now that its share-pitch predecessors 1 and 2 played.
            status, played6 = speaker_step(desk, round_id, "/render/apply", {"sequence": 6})
            assert status == 200 and played6["play_sequence"] == 4, played6
            assert [e["kind"] for e in played6["edges"]] == ["stop", "stop"], played6
            assert state() == (200, {"round_id": round_id, "sounding": [65]}), state()
            # Group 7 now plays: 60 restarts.
            status, played7 = speaker_step(desk, round_id, "/render/apply", {"sequence": 7})
            assert status == 200 and played7["play_sequence"] == 5, played7
            assert state() == (200, {"round_id": round_id, "sounding": [60, 65]}), state()
            print(json.dumps({
                "round_id": round_id,
                "sounding": state()[1]["sounding"],
                "first_played": [1, 2, 8, 6, 7],
                "double_stop_group": played6["sequence"],
                "restart_group": played7["sequence"],
            }))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="command", required=True)
    subcommands.add_parser("check", help="exercise the ordinary fixture and the independent-speaker exercise")
    preview = subcommands.add_parser("serve", help="serve an ordinary sample round")
    preview.add_argument("--host", default="127.0.0.1", choices=["127.0.0.1"])
    preview.add_argument("--port", type=int, default=8000)
    options = parser.parse_args()
    if options.command == "check":
        check_fixture()
        check_speaker_fixture()
        return
    with TemporaryDirectory() as directory:
        database = Path(directory) / "preview.sqlite3"
        prepare_preview(database)
        serve(database, host=options.host, port=options.port)


if __name__ == "__main__":
    main()
