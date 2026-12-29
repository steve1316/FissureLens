"""The local web server that the two windows talk to.

It listens on this PC only, and every request needs the token that the shell made up at launch. Events go out over one WebSocket per window.
"""

import asyncio
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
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
from pydantic import field_validator

from api.layout.fit import MAX_REWARDS
from api.service import Service
from api.store.settings import KIOSK_LIMITS
from api.store.settings import MAX_HOTKEY
from api.store.settings import MAX_KIOSK_LIMIT
from api.store.settings import MAX_VERSION

# Where the windows load their pages from: the development server, and the built app.
PAGE_ORIGINS = ("http://localhost:1420", "http://tauri.localhost")
# The WebSocket close code for "not allowed".
POLICY_VIOLATION = 1008


class Shown(BaseModel):
    """What the overlay sends once prices are visible."""

    # The screen's number, from its `rewards_read` event.
    screen: int
    # Whether they lie over the corners that mark the pick.
    covers_pick: bool


class NewSettings(BaseModel):
    """What the editor sends after a change."""

    # What makes a reward the best one.
    best_rule: Literal["platinum", "ducats"]
    # The overlay's look, which only `src/overlay/look.ts` understands.
    overlay: dict


class NewChoices(BaseModel):
    """What the setup, the main window and the Settings window send. Only the values that change are in it."""

    # The key that reads the screen.
    hotkey: str | None = Field(None, min_length=1, max_length=MAX_HOTKEY)
    # Whether the player has been through the setup.
    setup_done: bool | None = None
    # The version whose news the player has seen.
    seen_version: str | None = Field(None, max_length=MAX_VERSION)
    # Where the main window goes when the player minimizes it.
    minimize_to: Literal["taskbar", "tray"] | None = None
    # Whether prices show at the Ducat Kiosk.
    kiosk_on: bool | None = None
    # From how many platinum on a part is marked there, by its ducats. Only the ones that change.
    kiosk_limits: dict[int, Annotated[int, Field(ge=1, le=MAX_KIOSK_LIMIT)]] | None = None

    @field_validator("kiosk_limits")
    @classmethod
    def check_ducats(cls, limits: dict[int, int] | None) -> dict[int, int] | None:
        """Refuse a ducat value that the kiosk never pays.

        Args:
            limits: What was sent.

        Returns:
            The same.

        Raises:
            ValueError: If one is unknown.
        """
        if limits and not limits.keys() <= KIOSK_LIMITS.keys():
            raise ValueError("The kiosk does not pay that many ducats")
        return limits


class Sample(BaseModel):
    """What the editor sends to try a look on the game."""

    # How many rewards to pretend.
    count: int = Field(ge=1, le=MAX_REWARDS)


class Pick(BaseModel):
    """What the History window sends when the player corrects a pick."""

    # The screen's id, from `GET /history/runs/{id}`.
    screen: int
    # The reward's place from the left, starting at 0.
    position: int = Field(ge=0, lt=MAX_REWARDS)


class Export(BaseModel):
    """What the History window sends to save the history as a file."""

    # Where to, from the Save dialog. Only a full path to a CSV file is allowed.
    path: Path
    # A run to leave out.
    without: int | None = None

    @field_validator("path")
    @classmethod
    def check_path(cls, path: Path) -> Path:
        """Refuse anything that is not a CSV file.

        Args:
            path: What was sent.

        Returns:
            The same path.

        Raises:
            ValueError: If it has another ending, or does not say which folder.
        """
        if path.suffix.lower() != ".csv" or not path.is_absolute():
            raise ValueError("not a full path to a .csv file")
        return path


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
    app.add_middleware(CORSMiddleware, allow_origins=PAGE_ORIGINS, allow_methods=["GET", "POST", "DELETE"], allow_headers=["Authorization", "Content-Type"])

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
        service.note_shown(body.screen, body.covers_pick)

    @app.post("/settings", dependencies=[Depends(check_token)])
    def save_settings(body: NewSettings) -> None:
        """Save what the player chose in the editor.

        Args:
            body: The editor's settings.
        """
        service.save_settings(body.model_dump())

    @app.post("/choices", dependencies=[Depends(check_token)])
    def save_choices(body: NewChoices) -> None:
        """Save what the player chose outside the editor.

        Args:
            body: The values that change.
        """
        service.save_settings(body.model_dump(exclude_none=True))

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

    @app.get("/history", dependencies=[Depends(check_token)])
    def history(without: int | None = None) -> dict:
        """Send every run and the totals.

        Args:
            without: A run to leave out.

        Returns:
            The runs without their screens, and the totals for today, this week and all time.
        """
        return service.history.overview(without)

    @app.get("/history/runs/{run_id}", dependencies=[Depends(check_token)])
    def history_run(run_id: int) -> dict:
        """Send one run's reward screens.

        Args:
            run_id: The run.

        Returns:
            Its `screens`, newest first.

        Raises:
            HTTPException: If there is no such run.
        """
        screens = service.history.screens(run_id)
        if screens is None:
            raise HTTPException(404)
        return {"screens": screens}

    @app.post("/history/pick", dependencies=[Depends(check_token)], status_code=204)
    def set_pick(body: Pick) -> None:
        """Save which reward the player says they picked.

        Args:
            body: The screen and the reward.

        Raises:
            HTTPException: If there is no such reward.
        """
        if not service.history.set_pick(body.screen, body.position):
            raise HTTPException(404)

    @app.delete("/history/runs/{run_id}", dependencies=[Depends(check_token)], status_code=204)
    def delete_run(run_id: int, clicked_at: float) -> None:
        """Delete a run for good.

        Args:
            run_id: The run.
            clicked_at: When the player clicked on delete, as a Unix time. Later screens stay.

        Raises:
            HTTPException: If there is no such run.
        """
        if not service.history.delete_run(run_id, clicked_at):
            raise HTTPException(404)

    @app.post("/history/export", dependencies=[Depends(check_token)], status_code=204)
    def export_history(body: Export) -> None:
        """Save the whole history as a CSV file.

        Args:
            body: Where to.

        Raises:
            HTTPException: If the file cannot be written.
        """
        try:
            service.history.export(body.path, body.without)
        except OSError as error:
            raise HTTPException(500, error.strerror) from error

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
