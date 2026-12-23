"""Build `release/FissureLens.exe`, the one file that players download.

PyInstaller packs the sidecar into a folder. The folder is started once to see that it works, goes into a zip file, and the shell carries that file
inside. Only a finished build replaces the exe.
Run: yarn release
"""

import ast
import hashlib
import importlib.metadata
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import time
import tomllib
import zipfile
from collections import defaultdict
from pathlib import Path

import httpx
import pefile
from packaging.requirements import Requirement
from websockets.sync.client import connect

from api.version import VERSION

ROOT = Path(__file__).resolve().parent.parent
RELEASE = ROOT / "release"
# Everything on the way to the exe.
WORK = RELEASE / "work"
SIDECAR = WORK / "dist" / "sidecar"
PACK = WORK / "sidecar.zip"
BUILT = ROOT / "src-tauri" / "target" / "release" / "fissurelens.exe"

# OpenCV and onnxruntime crash with an older C++ runtime, and other programs on the PATH bring one along.
RUNTIME = "msvcp140.dll"
OLDEST_RUNTIME = (14, 40)
# A PATH with nothing but Windows itself starts from here.
WINDOWS = os.environ["SystemRoot"]

# How long the packed sidecar may take until it answers, and until it has loaded the models and tried a read.
ANSWER_SECONDS = 20
READ_SECONDS = 30
# Nothing listens here, so the trial run cannot ask anybody for prices.
NO_PROXY_HERE = "http://127.0.0.1:9"
# Two Windows flags. The first hides the console, the second leaves the PC usable during the build.
CREATE_NO_WINDOW = 0x08000000
BELOW_NORMAL = 0x00004000

# The names that license files start with. The third-party ones cover code that is compiled into a package.
LICENSE_NAME = re.compile(r"(licen[cs]e|copying|notice|copyright|third.?party)", re.IGNORECASE)


def run(name: str, command: list[str | Path], **changes: str) -> None:
    """Run a program and keep its output in a log. Stop the build when it fails.

    Args:
        name: What the step is called.
        command: The program and its arguments.
        **changes: Environment variables to change.
    """
    print(f"{name}...", flush=True)
    start, path = time.monotonic(), WORK / f"{name}.log"
    with path.open("w", encoding="utf-8") as log:
        code = subprocess.run(command, cwd=ROOT, env={**os.environ, **changes}, stdout=log, stderr=subprocess.STDOUT, creationflags=BELOW_NORMAL).returncode
    if code:
        sys.exit(f"{name} failed with code {code}, see {path}")
    print(f"  {time.monotonic() - start:.0f} s")


def pack_sidecar() -> None:
    """Make the sidecar's folder, and check that it has a C++ runtime that works."""
    folders = ["--distpath", WORK / "dist", "--workpath", WORK / "pyinstaller"]
    run("pyinstaller", [sys.executable, "-m", "PyInstaller", "--noconfirm", *folders, ROOT / "tools" / "sidecar.spec"], PATH=rf"{WINDOWS}\System32;{WINDOWS}")
    with pefile.PE(SIDECAR / "_internal" / RUNTIME, fast_load=True) as library:
        library.parse_data_directories([pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_RESOURCE"]])
        packed = library.VS_FIXEDFILEINFO[0].FileVersionMS
    version = (packed >> 16, packed & 0xFFFF)
    if version < OLDEST_RUNTIME:
        sys.exit(f"{RUNTIME} is {version[0]}.{version[1]}, which crashes. Something on the PATH brought it along.")


def try_sidecar() -> None:
    """Start the packed sidecar like on a new PC, with an empty data folder, no network and no Python. It has to answer and load its models."""
    home, token = WORK / "home", secrets.token_hex(16)
    shutil.rmtree(home, ignore_errors=True)
    home.mkdir()
    with socket.create_server(("127.0.0.1", 0)) as free:
        port = free.getsockname()[1]
    address = f"127.0.0.1:{port}"
    env = {
        "SystemRoot": WINDOWS,
        "PATH": rf"{WINDOWS}\System32",
        "TEMP": os.environ["TEMP"],
        "LOCALAPPDATA": str(home),
        "HTTP_PROXY": NO_PROXY_HERE,
        "HTTPS_PROXY": NO_PROXY_HERE,
        "NO_PROXY": "127.0.0.1",
        "FISSURELENS_PORT": str(port),
        "FISSURELENS_TOKEN": token,
        "FISSURELENS_PARENT_PID": str(os.getpid()),
        # No window has this title, so a running game is left alone.
        "FISSURELENS_GAME_TITLE": "FissureLens build",
    }
    print("trying the sidecar...", flush=True)
    start = time.monotonic()
    with subprocess.Popen([SIDECAR / "fissurelens-api.exe"], env=env, creationflags=CREATE_NO_WINDOW) as sidecar, httpx.Client(headers={"Authorization": f"Bearer {token}"}, trust_env=False) as client:
        try:
            while True:
                try:
                    client.get(f"http://{address}/history").raise_for_status()
                    break
                except httpx.TransportError:
                    if sidecar.poll() is not None or time.monotonic() - start > ANSWER_SECONDS:
                        sys.exit(f"The packed sidecar did not answer. Exit code: {sidecar.poll()}, log: {home}")
                    time.sleep(0.1)
            print(f"  answers after {time.monotonic() - start:.1f} s")
            with connect(f"ws://{address}/ws?token={token}", proxy=None) as events:
                client.post(f"http://{address}/read").raise_for_status()
                reason, end = None, time.monotonic() + READ_SECONDS
                while reason is None:
                    event = json.loads(events.recv(timeout=max(0.0, end - time.monotonic())))
                    reason = event["reason"] if event["type"] == "read_failed" else None
            # The read waits for the models. It can only miss the game, because no window has that title.
            if reason != "no_game":
                sys.exit(f"The packed sidecar could not load its models: {reason}, log: {home}")
            print(f"  models loaded after {time.monotonic() - start:.1f} s")
        finally:
            sidecar.kill()


def read_license_files(folder: Path, names: list[Path] | None = None) -> list[str]:
    """Read those of a package's files that are licenses.

    Args:
        folder: Where the files are.
        names: The files, relative to the folder. Without them it is everything right inside the folder.

    Returns:
        Their texts.
    """
    if names is None:
        names = [Path(file.name) for file in folder.iterdir()]
    return [(folder / name).read_text(encoding="utf-8", errors="replace").strip() for name in names if LICENSE_NAME.match(name.name) and name.suffix != ".py" and (folder / name).is_file()]


def find_python_licenses() -> dict[str, list[str]]:
    """Find the licenses of the Python packages that the sidecar needs, and of the packages that those need.

    Returns:
        The texts by package.
    """
    found: dict[str, list[str]] = {}
    left = [Requirement(line).name for line in tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["dependencies"]]
    while left:
        package = importlib.metadata.distribution(left.pop())
        label = f"{package.name} {package.version} ({package.metadata.get('License-Expression') or package.metadata.get('License') or 'see its text'})".replace("\n", " ")[:120]
        if label in found:
            continue
        found[label] = read_license_files(Path(package.locate_file("")), [Path(str(file)) for file in package.files or []])
        needs = [Requirement(line) for line in package.requires or []]
        left += [need.name for need in needs if need.marker is None or need.marker.evaluate({"extra": ""})]
    return found


def find_page_licenses() -> dict[str, list[str]]:
    """Find the licenses of the JavaScript packages in the pages.

    Returns:
        The texts by package.
    """
    found: dict[str, list[str]] = {}
    left = list(json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["dependencies"])
    while left:
        folder = ROOT / "node_modules" / left.pop()
        package = json.loads((folder / "package.json").read_text(encoding="utf-8"))
        found[f"{package['name']} {package['version']} ({package['license']})"] = read_license_files(folder)
        left += package.get("dependencies", {})
    return found


def find_shell_licenses() -> dict[str, list[str]]:
    """Find the licenses of the Rust packages in the shell.

    Returns:
        The texts by package.
    """
    command = ["cargo", "metadata", "--format-version", "1", "--features", "packed", "--filter-platform", "x86_64-pc-windows-msvc", "--locked"]
    data = json.loads(subprocess.run(command, cwd=ROOT / "src-tauri", capture_output=True, check=True).stdout)
    used = {node["id"] for node in data["resolve"]["nodes"]}
    found = {}
    for package in data["packages"]:
        if package["id"] in used and package["source"]:
            folder = Path(package["manifest_path"]).parent
            found[f"{package['name']} {package['version']} ({package['license']})"] = read_license_files(folder)
    return found


def write_licenses(path: Path) -> None:
    """Write down the license of everything that is inside the exe. Each text is there once, below the names of all packages that use it.

    Args:
        path: Where to.
    """
    own = {
        "FissureLens": [(ROOT / "LICENSE").read_text(encoding="utf-8").strip()],
        "hub-czn-updated (parts)": [ast.get_docstring(ast.parse((ROOT / "api" / "shutdown.py").read_text(encoding="utf-8")))],
        "The text recognition models": [(ROOT / "api" / "models" / "LICENSE").read_text(encoding="utf-8").strip()],
        f"Python {sys.version.split()[0]}": [(Path(sys.base_prefix) / "LICENSE.txt").read_text(encoding="utf-8").strip()],
    }
    users, without = defaultdict(list), []
    for label, texts in {**own, **find_python_licenses(), **find_page_licenses(), **find_shell_licenses()}.items():
        for text in dict.fromkeys(texts):
            users[text].append(label)
        if not texts:
            without.append(label)
    line = "=" * 100
    parts = [f"{line}\n{'\n'.join(labels)}\n{line}\n\n{text}" for text, labels in users.items()]
    if without:
        parts.append(f"{line}\nThese packages name their license, but come without its text\n{line}\n\n{'\n'.join(without)}")
    path.write_text("\n\n\n".join(parts) + "\n", encoding="utf-8")
    print(f"licenses: {len(users)} texts, {len(without)} packages without one")


def pack_folder() -> str:
    """Put the sidecar's folder into one zip file.

    Returns:
        A name that is different for every build. The unpacked folder gets it.
    """
    print("zip...", flush=True)
    PACK.unlink(missing_ok=True)
    with zipfile.ZipFile(PACK, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as pack:
        for file in sorted(SIDECAR.rglob("*")):
            if file.is_file():
                pack.write(file, file.relative_to(SIDECAR))
    with PACK.open("rb") as pack:
        digest = hashlib.file_digest(pack, "sha256").hexdigest()
    print(f"  {PACK.stat().st_size / 1e6:.0f} MB")
    return f"{VERSION}-{digest[:8]}"


if __name__ == "__main__":
    WORK.mkdir(parents=True, exist_ok=True)
    pack_sidecar()
    try_sidecar()
    write_licenses(SIDECAR / "licenses.txt")
    pack_id = pack_folder()
    # An older exe must never pass for this build.
    BUILT.unlink(missing_ok=True)
    tauri = ROOT / "node_modules" / ".bin" / "tauri.cmd"
    run("tauri", [tauri, "build", "--no-bundle", "--features", "packed"], FISSURELENS_PACK=str(PACK), FISSURELENS_PACK_ID=pack_id)
    exe = RELEASE / "FissureLens.exe"
    # Two steps, so a copy that is cut off never leaves half an exe behind.
    finished = shutil.copyfile(BUILT, WORK / exe.name)
    try:
        os.replace(finished, exe)
    except PermissionError:
        sys.exit(f"{exe} is running. Quit FissureLens and copy {finished} over it.")
    print(f"{exe}: {exe.stat().st_size / 1e6:.0f} MB, {pack_id}")
