"""Check that only our own windows can use the local server."""

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from api.server import POLICY_VIOLATION
from api.server import Hub
from api.server import create_app

TOKEN = "right"
STATUS = {"type": "status"}


def test_token_required() -> None:
    """Nothing works without the token, and everything works with it."""
    calls = []
    service = SimpleNamespace(start=lambda: None, stop=lambda: None, read_now=lambda: calls.append("read"), note_shown=calls.append, snapshot=lambda: [STATUS])
    with TestClient(create_app(service, Hub(), TOKEN)) as client:
        for headers, code in (({}, 401), ({"Authorization": "Bearer wrong"}, 401), ({"Authorization": f"Bearer {TOKEN}"}, 200)):
            assert calls == []
            assert [client.post("/read", headers=headers).status_code, client.post("/shown", headers=headers, json={"screen": 7}).status_code] == [code, code]
        assert calls == ["read", 7]

        for address in ("/ws", "/ws?token=wrong"):
            with pytest.raises(WebSocketDisconnect) as refused, client.websocket_connect(address):
                pass
            assert refused.value.code == POLICY_VIOLATION
        with client.websocket_connect(f"/ws?token={TOKEN}") as socket:
            assert socket.receive_json() == STATUS
