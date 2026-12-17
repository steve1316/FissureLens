"""Check that only our own windows can use the local server."""

from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from api.server import POLICY_VIOLATION
from api.server import Hub
from api.server import create_app
from api.store.settings import Settings

TOKEN = "right"
STATUS = {"type": "status"}


def test_token_required() -> None:
    """Nothing works without the token, and everything works with it."""
    calls = []
    service = SimpleNamespace(
        start=lambda: None,
        stop=lambda: None,
        read_now=lambda: calls.append("read"),
        note_shown=calls.append,
        save_settings=calls.append,
        refresh_prices=lambda: calls.append("refresh"),
        show_sample=lambda count: calls.append(count) or True,
        snapshot=lambda: [STATUS],
    )
    requests = [("/read", None), ("/shown", {"screen": 7}), ("/settings", {"best_rule": "ducats", "overlay": {"any": 1}}), ("/refresh", None), ("/sample", {"count": 4})]
    with TestClient(create_app(service, Hub(), TOKEN)) as client:
        for headers, code in (({}, 401), ({"Authorization": "Bearer wrong"}, 401), ({"Authorization": f"Bearer {TOKEN}"}, 200)):
            assert calls == []
            assert [client.post(path, headers=headers, json=body).status_code for path, body in requests] == [code] * len(requests)
        assert calls == ["read", 7, Settings("ducats", {"any": 1}), "refresh", 4]

        for address in ("/ws", "/ws?token=wrong"):
            with pytest.raises(WebSocketDisconnect) as refused, client.websocket_connect(address):
                pass
            assert refused.value.code == POLICY_VIOLATION
        with client.websocket_connect(f"/ws?token={TOKEN}") as socket:
            assert socket.receive_json() == STATUS


@pytest.mark.parametrize(("path", "body"), [("/settings", {"best_rule": "luck", "overlay": {}}), ("/sample", {"count": 0}), ("/sample", {"count": 5})])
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
