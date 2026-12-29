"""Check that only our own windows can use the local server."""

import time
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from api.history import store
from api.history.history import History
from api.server import POLICY_VIOLATION
from api.server import Hub
from api.server import create_app
from api.store.db import open_db

TOKEN = "right"
STATUS = {"type": "status"}


def test_token_required() -> None:
    """Nothing works without the token, and everything works with it."""
    calls = []
    service = SimpleNamespace(
        start=lambda: None,
        stop=lambda: None,
        read_now=lambda: calls.append("read"),
        note_shown=lambda screen, covers_pick: calls.append((screen, covers_pick)),
        save_settings=calls.append,
        refresh_prices=lambda: calls.append("refresh"),
        show_sample=lambda count: calls.append(count) or True,
        snapshot=lambda: [STATUS],
    )
    requests = [
        ("/read", None),
        ("/shown", {"screen": 7, "covers_pick": True}),
        ("/settings", {"best_rule": "ducats", "overlay": {"any": 1}}),
        ("/choices", {"setup_done": True}),
        ("/choices", {"minimize_to": "tray"}),
        ("/choices", {"kiosk_limits": {"45": 30}}),
        ("/refresh", None),
        ("/sample", {"count": 4}),
    ]
    with TestClient(create_app(service, Hub(), TOKEN)) as client:
        for headers, code in (({}, 401), ({"Authorization": "Bearer wrong"}, 401), ({"Authorization": f"Bearer {TOKEN}"}, 200)):
            assert calls == []
            assert [client.post(path, headers=headers, json=body).status_code for path, body in requests] == [code] * len(requests)
        assert calls == ["read", (7, True), {"best_rule": "ducats", "overlay": {"any": 1}}, {"setup_done": True}, {"minimize_to": "tray"}, {"kiosk_limits": {45: 30}}, "refresh", 4]

        for address in ("/ws", "/ws?token=wrong"):
            with pytest.raises(WebSocketDisconnect) as refused, client.websocket_connect(address):
                pass
            assert refused.value.code == POLICY_VIOLATION
        with client.websocket_connect(f"/ws?token={TOKEN}") as socket:
            assert socket.receive_json() == STATUS


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/settings", {"best_rule": "luck", "overlay": {}}),
        ("/sample", {"count": 0}),
        ("/sample", {"count": 5}),
        ("/choices", {"hotkey": ""}),
        ("/choices", {"hotkey": "F" * 41}),
        ("/choices", {"minimize_to": "dock"}),
        ("/choices", {"kiosk_limits": {"45": 0}}),
        ("/choices", {"kiosk_limits": {"45": 1000}}),
        ("/choices", {"kiosk_limits": {"44": 10}}),
    ],
)
def test_wrong_values_are_refused(path: str, body: dict) -> None:
    """A value that the service cannot use never reaches it.

    Args:
        path: The endpoint.
        body: What is sent.
    """
    client = TestClient(create_app(SimpleNamespace(), Hub(), TOKEN))
    assert client.post(path, headers={"Authorization": f"Bearer {TOKEN}"}, json=body).status_code == 422


def test_pictures_need_the_token(tmp_path: Path) -> None:
    """A picture is sent only with the token, and an unknown one is not found.

    Args:
        tmp_path: A new folder from pytest.
    """
    file = tmp_path / "barrel.png"
    file.write_bytes(b"picture")
    client = TestClient(create_app(SimpleNamespace(find_picture={"barrel": file}.get), Hub(), TOKEN))
    assert [client.get(f"/pictures/{address}").status_code for address in ("barrel", "barrel?token=wrong", f"other?token={TOKEN}")] == [401, 401, 404]
    assert client.get(f"/pictures/barrel?token={TOKEN}").content == b"picture"


def test_history_endpoints(tmp_path: Path) -> None:
    """The history needs the token, answers 404 for what is not there, and only writes to a full path of a CSV file.

    Args:
        tmp_path: A new folder from pytest.
    """
    path, reloads = tmp_path / "history.db", []
    with closing(open_db(path)) as db:
        run = store.start_run(db, 1, time.time(), time.time())
        screen = store.save_screen(db, run, time.time(), 60, [store.Offer(0, "Lex Prime Barrel", 4.5, "sold", None, 15, 30), store.Offer(1, None, None, None, "unsure", None, None)], 0)
    service = SimpleNamespace(history=History(path, SimpleNamespace(reload=lambda: reloads.append(1))))
    client = TestClient(create_app(service, Hub(), TOKEN))
    requests = [("GET", "/history"), ("GET", f"/history/runs/{run}"), ("POST", "/history/pick"), ("DELETE", f"/history/runs/{run}"), ("POST", "/history/export")]
    assert [client.request(method, address).status_code for method, address in requests] == [401] * len(requests)

    client.headers["Authorization"] = f"Bearer {TOKEN}"
    overview = client.get("/history").json()
    assert [entry["id"] for entry in overview["runs"]] == [run]
    assert overview["today"] == overview["week"] == overview["all"] == {"platinum": 5, "assumed": 5, "ducats": 15}
    assert client.get("/history", params={"without": run}).json()["runs"] == []

    assert client.post("/history/pick", json={"screen": screen, "position": 1}).status_code == 204
    [saved] = client.get(f"/history/runs/{run}").json()["screens"]
    assert (saved["pick"], saved["pick_source"], len(saved["offers"])) == (1, "player", 2)
    assert [client.post("/history/pick", json={"screen": screen, "position": position}).status_code for position in (2, 4, -1)] == [404, 422, 422]

    for target, code in (("history.csv", 422), (str(tmp_path / "history.txt"), 422), (str(tmp_path / "missing" / "history.csv"), 500), (str(tmp_path / "history.csv"), 204)):
        assert client.post("/history/export", json={"path": target}).status_code == code
    assert (tmp_path / "history.csv").exists()

    assert client.delete(f"/history/runs/{run}").status_code == 422
    assert [client.delete(f"/history/runs/{run}", params={"clicked_at": time.time()}).status_code for _ in range(2)] == [204, 404]
    assert client.get(f"/history/runs/{run}").status_code == 404
    assert len(reloads) == 2
