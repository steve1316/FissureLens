"""Check that only our own windows can use the local server."""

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
        snapshot=lambda: [STATUS],
    )
    requests = [("/read", None), ("/shown", {"screen": 7}), ("/settings", {"best_rule": "ducats", "overlay": {"any": 1}}), ("/refresh", None)]
    with TestClient(create_app(service, Hub(), TOKEN)) as client:
        for headers, code in (({}, 401), ({"Authorization": "Bearer wrong"}, 401), ({"Authorization": f"Bearer {TOKEN}"}, 200)):
            assert calls == []
            assert [client.post(path, headers=headers, json=body).status_code for path, body in requests] == [code] * len(requests)
        assert calls == ["read", 7, Settings("ducats", {"any": 1}), "refresh"]

        for address in ("/ws", "/ws?token=wrong"):
            with pytest.raises(WebSocketDisconnect) as refused, client.websocket_connect(address):
                pass
            assert refused.value.code == POLICY_VIOLATION
        with client.websocket_connect(f"/ws?token={TOKEN}") as socket:
            assert socket.receive_json() == STATUS


def test_wrong_settings_are_refused() -> None:
    """A rule that the service does not know never reaches it."""
    client = TestClient(create_app(SimpleNamespace(), Hub(), TOKEN))
    assert client.post("/settings", headers={"Authorization": f"Bearer {TOKEN}"}, json={"best_rule": "luck", "overlay": {}}).status_code == 422
