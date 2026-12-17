"""The HTTP client that every download goes through.

It sends our User-Agent and keeps all warframe.market requests at least `REQUEST_GAP_S` apart, no matter which part of the app makes them. The
official limit is 3 per second. It also holds every request back while a reward screen is open. Never call it on the reward path.
"""

import time
from collections.abc import Callable

import httpx

from api.version import USER_AGENT

# Build every warframe.market address from this, or its requests are not kept apart.
MARKET_URL = "https://api.warframe.market"
# 2.5 requests per second.
REQUEST_GAP_S = 0.4
TIMEOUT_S = 15
# How often to check whether the reward screen has closed.
PAUSE_STEP_S = 0.5
# What a failed download, an error page or a changed format raises.
REPLY_ERRORS = (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError)


def create_client(
    transport: httpx.BaseTransport | None = None,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
    should_pause: Callable[[], bool] = lambda: False,
) -> httpx.Client:
    """Create the client. Use one for the whole app, from one thread at a time, or the spacing does not hold.

    Args:
        transport: Replaces the real network in tests.
        clock: Gives the current time in seconds.
        sleep: Waits for a number of seconds.
        should_pause: Says whether a reward screen is open. No request starts while it is.

    Returns:
        The client. Close it when done.
    """
    market_host = httpx.URL(MARKET_URL).host
    next_start = float("-inf")

    def wait_for_turn(request: httpx.Request) -> None:
        """Hold a request back until it may start.

        Args:
            request: The request about to be sent.
        """
        nonlocal next_start
        is_market = request.url.host == market_host
        wait = next_start - clock()
        if is_market and wait > 0:
            sleep(wait)
        # This comes last, because a screen can open during the wait above.
        while should_pause():
            sleep(PAUSE_STEP_S)
        if is_market:
            next_start = clock() + REQUEST_GAP_S

    return httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=TIMEOUT_S, follow_redirects=True, transport=transport, event_hooks={"request": [wait_for_turn]})


def get_json(client: httpx.Client, url: str) -> dict:
    """Download one JSON document.

    Args:
        client: The app's HTTP client.
        url: The address.

    Returns:
        The parsed content.

    Raises:
        httpx.HTTPError: If the server cannot be reached or reports an error.
        ValueError: If the answer is not JSON.
    """
    return client.get(url).raise_for_status().json()
