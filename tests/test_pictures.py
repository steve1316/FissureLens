"""Check the download of the preview's pictures against a made-up server."""

from pathlib import Path

import httpx

from api.client import create_client
from api.pictures import PICTURES
from api.pictures import PNG_START
from api.pictures import fetch_pictures
from api.pictures import find_picture


def test_only_missing_pictures_are_downloaded(tmp_path: Path) -> None:
    """Good pictures are kept for good, and an error page is never saved as one.

    Args:
        tmp_path: A new folder from pytest.
    """
    asked, content = [], b"<html>"

    def answer(request: httpx.Request) -> httpx.Response:
        """Note the request and answer it.

        Args:
            request: The request.

        Returns:
            Whatever `content` is now.
        """
        asked.append(request.url.path)
        return httpx.Response(200, content=content)

    with create_client(httpx.MockTransport(answer), sleep=lambda _: None) as client:
        fetch_pictures(tmp_path, client)
        assert (len(asked), find_picture(tmp_path, "barrel")) == (1, None)
        content = PNG_START
        fetch_pictures(tmp_path, client)
        assert all(find_picture(tmp_path, name) for name in PICTURES)
        asked.clear()
        fetch_pictures(tmp_path, client)
    assert asked == []


def test_only_known_names_are_found(tmp_path: Path) -> None:
    """The name comes from a request, so it must not reach other files.

    Args:
        tmp_path: A new folder from pytest.
    """
    (tmp_path / "secret.png").touch()
    assert find_picture(tmp_path, "secret") is None
