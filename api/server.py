"""The local web server that the two windows talk to.

It listens on this PC only, and every request needs the token that the shell made up at launch. Events go out over one WebSocket per window.
"""

import asyncio
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated
from typing import Literal

from fastapi import Depends
from fastapi import FastAPI
from fastapi import Header
from fastapi import HTTPException
from fastapi import WebSocket
from fastapi import WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel
from pydantic import Field

from api.layout.fit import MAX_REWARDS
from api.service import Service
from api.store.settings import Settings

# Where the windows load their pages from: the development server, and the built app.
PAGE_ORIGINS = ("http://localhost:1420", "http://tauri.localhost")
# The WebSocket close code for "not allowed".
POLICY_VIOLATION = 1008


class Shown(BaseModel):
    """What the overlay sends once prices are visible."""

    # The screen's number, from its `rewards_read` event.
    screen: int


class NewSettings(BaseModel):
    """What the editor sends after a change."""

    # What makes a reward the best one.
    best_rule: Literal["platinum", "ducats"]
    # The overlay's look, which only `src/overlay/look.ts` understands.
    overlay: dict


class Sample(BaseModel):
    """What the editor sends to try a look on the game."""

    # How many rewards to pretend.
    count: int = Field(ge=1, le=MAX_REWARDS)


class Hub:
    """Passes events from the service's threads to every open WebSocket."""

    def __init__(self) -> None:
        """Start with no windows."""
        self._loop: asyncio.AbstractEventLoop | None = None
        self._queues: set[asyncio.Queue[dict]] = set()

    def attach(self) -> None:
        """Remember the server's event loop. Call it from inside the loop."""
        self._loop = asyncio.get_running_loop()

    def send(self, event: dict) -> None:
        """Send an event to every window. Safe to call from any thread.

        Args:
            event: The event.
        """
        if self._loop:
            self._loop.call_soon_threadsafe(self._deliver, event)

    def join(self) -> asyncio.Queue[dict]:
        """Add a window.

        Returns:
            The queue that its events arrive in.
        """
        queue = asyncio.Queue()
        self._queues.add(queue)
        return queue

    def leave(self, queue: asyncio.Queue[dict]) -> None:
        """Remove a window.

        Args:
            queue: What `join` returned.
        """
        self._queues.discard(queue)

    def _deliver(self, event: dict) -> None:
        """Put an event in every queue.

        Args:
            event: The event.
        """
        for queue in self._queues:
            queue.put_nowait(event)


def create_app(service: Service, hub: Hub, token: str) -> FastAPI:
    """Build the web server.

    Args:
        service: Does the work. It starts and stops with the server.
        hub: Carries the service's events.
        token: The secret that every caller has to know.

    Returns:
        The app, ready for uvicorn.
    """

    def is_allowed(given: str) -> bool:
        """Compare a token without leaking how much of it was right.

        Args:
            given: What the caller sent.

        Returns:
            Whether it is our token.
        """
        return secrets.compare_digest(given.encode(), token.encode())

    def check_token(authorization: Annotated[str, Header()] = "") -> None:
        """Turn away a request without the right token.

        Args:
            authorization: The request's `Authorization` header.

        Raises:
            HTTPException: If the token is missing or wrong.
        """
        if not is_allowed(authorization.removeprefix("Bearer ")):
            raise HTTPException(401)

    @asynccontextmanager
    async def run_service(_: FastAPI) -> AsyncIterator[None]:
        """Run the service for as long as the server runs.

        Yields:
            Once, while the server is up.
        """
        hub.attach()
        service.start()
        yield
        service.stop()

    app = FastAPI(lifespan=run_service, docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(CORSMiddleware, allow_origins=PAGE_ORIGINS, allow_methods=["POST"], allow_headers=["Authorization", "Content-Type"])

    @app.post("/read", dependencies=[Depends(check_token)])
    def read() -> None:
        """Read the screen now, because the player pressed the hotkey."""
        service.read_now()

    @app.post("/shown", dependencies=[Depends(check_token)])
    def shown(body: Shown) -> None:
        """Note that prices are visible.

        Args:
            body: Which screen.
        """
        service.note_shown(body.screen)

    @app.post("/settings", dependencies=[Depends(check_token)])
    def save_settings(body: NewSettings) -> None:
        """Save what the player chose.

        Args:
            body: All settings, because they replace the old ones.
        """
        service.save_settings(Settings(**body.model_dump()))

    @app.post("/refresh", dependencies=[Depends(check_token)])
    def refresh() -> None:
        """Download every price again."""
        service.refresh_prices()

    @app.post("/sample", dependencies=[Depends(check_token)])
    def show_sample(body: Sample) -> bool:
        """Put sample prices on the game.

        Args:
            body: How many rewards to pretend.

        Returns:
            Whether the prices are on the game.
        """
        return service.show_sample(body.count)

    @app.get("/pictures/{name}")
    def picture(name: str, token: str = "") -> FileResponse:
        """Send one of the preview's pictures. The token is in the address, because an `<img>` cannot set headers.

        Args:
            name: Which picture.
            token: What the caller sent.

        Returns:
            The picture.

        Raises:
            HTTPException: If the token is wrong, or there is no such picture.
        """
        if not is_allowed(token):
            raise HTTPException(401)
        path = service.find_picture(name)
        if not path:
            raise HTTPException(404)
        return FileResponse(path)

    @app.websocket("/ws")
    async def events(socket: WebSocket, token: str = "") -> None:
        """Send events until the window goes away. The token is in the address, because browsers cannot set headers here.

        Args:
            socket: The connection.
            token: What the caller sent.
        """
        if not is_allowed(token):
            await socket.close(POLICY_VIOLATION)
            return
        await socket.accept()
        # Join before the snapshot, so nothing falls in between.
        queue = hub.join()
        try:
            for event in service.snapshot():
                await socket.send_json(event)
            while True:
                await socket.send_json(await queue.get())
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            hub.leave(queue)

    return app
