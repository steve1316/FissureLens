"""Tests for the parts of the release build that work without building anything."""

import zipfile
from pathlib import Path

import pytest

# Only the `release` packages bring this one along.
pytest.importorskip("pefile")

from tools import build


def test_only_license_files_are_read(tmp_path: Path) -> None:
    """Names decide what is a license, and code with such a name is not one."""
    for name in ("LICENSE", "license-MIT.txt", "NOTICE", "ThirdPartyNotices.txt", "README.md", "licenses.py"):
        (tmp_path / name).write_text(f" {name}\n", encoding="utf-8")
    names = [file.relative_to(tmp_path) for file in sorted(tmp_path.iterdir())]
    assert sorted(build.read_license_files(tmp_path, [*names, Path("LICENSE.missing")])) == ["LICENSE", "NOTICE", "ThirdPartyNotices.txt", "license-MIT.txt"]


def test_a_missing_license_text_is_named(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A shared text is there once below all its packages, and a package without a text is still listed."""
    monkeypatch.setattr(build, "find_python_licenses", lambda: {"one 1.0 (MIT)": ["Shared text"], "two 2.0 (MIT)": ["Shared text"]})
    monkeypatch.setattr(build, "find_page_licenses", lambda: {"three 3.0 (MIT)": []})
    monkeypatch.setattr(build, "find_shell_licenses", dict)
    build.write_licenses(tmp_path / "licenses.txt")
    text = (tmp_path / "licenses.txt").read_text(encoding="utf-8")
    assert text.count("Shared text") == 1
    assert "one 1.0 (MIT)\ntwo 2.0 (MIT)\n" in text
    assert "come without its text" in text and text.endswith("three 3.0 (MIT)\n")


def test_every_build_gets_its_own_name(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The unpacked folder is named after the contents, so a rebuild of the same version is unpacked again."""
    sidecar = tmp_path / "sidecar"
    (sidecar / "_internal").mkdir(parents=True)
    monkeypatch.setattr(build, "SIDECAR", sidecar)
    monkeypatch.setattr(build, "PACK", tmp_path / "sidecar.zip")
    names = []
    for content in ("old", "new"):
        (sidecar / "_internal" / "part.txt").write_text(content, encoding="utf-8")
        names.append(build.pack_folder())
    assert names[0] != names[1] and all(name.startswith(f"{build.VERSION}-") for name in names)
    with zipfile.ZipFile(tmp_path / "sidecar.zip") as pack:
        assert pack.namelist() == ["_internal/part.txt"] and pack.read("_internal/part.txt") == b"new"
