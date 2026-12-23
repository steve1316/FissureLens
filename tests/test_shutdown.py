"""Tests for ending together with the app."""

import pytest

from api.shutdown import PARENT_PID_ENV
from api.shutdown import watch_parent


def test_a_parent_that_is_already_gone_ends_us(monkeypatch: pytest.MonkeyPatch) -> None:
    """The app can be closed while the sidecar still loads. No process ever has this id."""
    monkeypatch.setenv(PARENT_PID_ENV, str(0xFFFFFFF0))
    with pytest.raises(SystemExit):
        watch_parent()


def test_a_run_by_hand_has_nobody_to_watch(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without a parent the sidecar goes on."""
    monkeypatch.delenv(PARENT_PID_ENV, raising=False)
    assert not watch_parent()
