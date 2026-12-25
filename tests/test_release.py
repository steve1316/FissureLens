"""Tests for the release tool. They work on a small copy of the files, so the real ones never change."""

import base64
import json
from pathlib import Path

import pytest

from tools import release

LOCK = '[[package]]\nname = "other"\nversion = "1.0.0"\n\n[[package]]\nname = "fissurelens"\nversion = "1.0.0"\n'
CHANGELOG = "# Changelog\n\n## 1.1.0 - 2027-02-01\n\n### New\n\n- A thing.\n\n## 1.0.0 - 2026-12-22\n\n- The first version.\n"


def make_key(number: bytes) -> str:
    """Make a text that has the shape of a public key or a signature.

    Args:
        number: The eight bytes that a key and its signatures share.

    Returns:
        The content of a `.pub` or `.sig` file.
    """
    line = base64.b64encode(b"Ed" + number + bytes(32)).decode()
    return base64.b64encode(f"untrusted comment: a test\n{line}\n".encode()).decode()


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Make a project at version 1.0.0 whose changelog already starts with 1.1.0.

    Args:
        tmp_path: The test's own folder.
        monkeypatch: Points the tool at that folder.

    Returns:
        The folder.
    """
    files = {
        "api/version.py": 'VERSION = "1.0.0"\n',
        "package.json": '{\n    "version": "1.0.0",\n    "dependencies": { "react": "19.3.1" }\n}\n',
        "pyproject.toml": '[project]\nversion = "1.0.0"\nrequires-python = ">=3.12"\n',
        "src-tauri/Cargo.toml": '[package]\nversion = "1.0.0"\n\n[dependencies]\ntauri = { version = "2.13.1" }\n',
        "src-tauri/Cargo.lock": LOCK,
        "src-tauri/tauri.conf.json": json.dumps({"plugins": {"updater": {"pubkey": make_key(b"owner's!")}}}),
        "CHANGELOG.md": CHANGELOG,
    }
    for name, text in files.items():
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text(text, encoding="utf-8")
    monkeypatch.setattr(release, "ROOT", tmp_path)
    monkeypatch.setattr(release, "CHANGELOG", tmp_path / "CHANGELOG.md")
    monkeypatch.setattr(release, "CONFIG", tmp_path / "src-tauri" / "tauri.conf.json")
    return tmp_path


def test_setting_a_version_makes_it_ready(root: Path) -> None:
    """Every file gets the new version, and the versions of other packages stay.

    Args:
        root: The small project from the fixture.
    """
    assert len(release.find_problems("1.1.0", ["v1.0.0"])) == len(release.PLACES)
    release.set_version("1.1.0")
    assert release.find_problems("1.1.0", ["v1.0.0"]) == []
    assert 'name = "other"\nversion = "1.0.0"' in (root / "src-tauri/Cargo.lock").read_text(encoding="utf-8")
    assert 'tauri = { version = "2.13.1" }' in (root / "src-tauri/Cargo.toml").read_text(encoding="utf-8")


@pytest.mark.parametrize(("tag", "is_out"), [("v1.0.9", False), ("v1.1.0", True), ("v1.10.0", True)])
def test_a_version_has_to_be_newer_than_every_release(root: Path, tag: str, is_out: bool) -> None:
    """Versions are compared as numbers, so 1.10.0 comes after 1.1.0.

    Args:
        root: The small project from the fixture.
        tag: A release that is out already.
        is_out: Whether it is as new as 1.1.0 or newer.
    """
    release.set_version("1.1.0")
    assert release.find_problems("1.1.0", ["v1.0.0", tag]) == ([f"{tag} is out already"] if is_out else [])


@pytest.mark.parametrize("changelog", ["# Changelog\n", CHANGELOG.replace(" - 2027-02-01", ""), CHANGELOG.replace("### New\n\n- A thing.\n", ""), CHANGELOG.replace("1.1.0", "1.2.0")])
def test_a_version_needs_its_news(root: Path, changelog: str) -> None:
    """The changelog has to start with the version, a date and some text.

    Args:
        root: The small project from the fixture.
        changelog: A changelog with something missing.
    """
    release.set_version("1.1.0")
    (root / "CHANGELOG.md").write_text(changelog, encoding="utf-8")
    assert release.find_problems("1.1.0", []) == ["CHANGELOG.md does not start with 1.1.0, a date and what is new"]


def test_a_release_needs_a_public_key(root: Path) -> None:
    """Without a key in the app, no copy could ever update.

    Args:
        root: The small project from the fixture.
    """
    release.set_version("1.1.0")
    (root / "src-tauri/tauri.conf.json").write_text('{"plugins": {"updater": {"pubkey": ""}}}', encoding="utf-8")
    assert release.find_problems("1.1.0", []) == ["tauri.conf.json has no public key, so no copy could ever update"]


@pytest.mark.parametrize("text", ["1.1", "v1.1.0", "1.01.0", "1.1.0-beta", "1.1.0\n", ""])
def test_other_versions_are_refused(text: str) -> None:
    """The updater and the changelog only know three plain numbers.

    Args:
        text: What somebody could type as a version.
    """
    with pytest.raises(SystemExit):
        release.read_version(text)


def test_the_update_file_has_what_the_app_reads(root: Path) -> None:
    """It holds the whole changelog, because the app also shows the versions that a player skipped.

    Args:
        root: The small project from the fixture.
    """
    signature = make_key(b"owner's!")
    manifest = release.make_manifest("1.1.0", signature)
    assert manifest["version"] == "1.1.0" and manifest["notes"] == CHANGELOG
    assert manifest["platforms"]["windows-x86_64"] == {"url": f"{release.DOWNLOADS}/v1.1.0/FissureLens.exe", "signature": signature}
    assert release.read_news("1.1.0") == "### New\n\n- A thing."


def test_a_signature_from_another_key_is_refused(root: Path) -> None:
    """Every running copy would refuse such an update.

    Args:
        root: The small project from the fixture.
    """
    with pytest.raises(SystemExit, match="another key"):
        release.make_manifest("1.1.0", make_key(b"another!"))
