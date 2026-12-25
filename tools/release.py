"""Everything about a release that is not building it.

`set` writes a new version number into every file that repeats it, and `check` says whether a version is ready. The GitHub job in
`.github/workflows/release.yml` also uses the other two: `try` starts the finished exe like on a new PC, and `describe` writes the release's text and
the file in which running copies look for updates.
Run: python -m tools.release set 1.1.0
"""

import argparse
import base64
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHANGELOG = ROOT / "CHANGELOG.md"
CONFIG = ROOT / "src-tauri" / "tauri.conf.json"
DOWNLOADS = "https://github.com/steve1316/FissureLens/releases/download"

# Every place that repeats the version. The part before and after it stays.
PLACES = {
    "api/version.py": r'(?m)^(VERSION = ")(.+?)(")',
    "package.json": r'(?m)^(    "version": ")(.+?)(")',
    "pyproject.toml": r'(?m)^(version = ")(.+?)(")',
    "src-tauri/Cargo.toml": r'(?m)^(version = ")(.+?)(")',
    "src-tauri/Cargo.lock": r'(?m)^(name = "fissurelens"\nversion = ")(.+?)(")',
}
VERSION = re.compile(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)", re.ASCII)
# The newest version in the changelog, such as `## 1.1.0 - 2027-02-01`, and everything up to the next one.
ENTRY = re.compile(r"(?ms)^## (\S+) - \d{4}-\d{2}-\d{2}\n(.*?)(?=^## |\Z)")

# How long the exe may take to unpack itself and start, and how long it then has to keep running.
START_SECONDS = 90
STAY_SECONDS = 15
SIDECAR = "fissurelens-api.exe"


def read_version(text: str) -> tuple[int, ...]:
    """Take a version number apart, so that 1.10.0 comes after 1.9.0. Stop when it is not one.

    Args:
        text: The version from the command line or from a tag, such as `1.1.0`.

    Returns:
        Its three numbers.
    """
    match = VERSION.fullmatch(text)
    if not match:
        sys.exit(f"{text!r} is not a version like 1.1.0")
    return tuple(int(part) for part in match.groups())


def set_version(version: str) -> None:
    """Write a version into every file that repeats it.

    Args:
        version: The new version from the command line.
    """
    for name, pattern in PLACES.items():
        path = ROOT / name
        text, count = re.subn(pattern, rf"\g<1>{version}\g<3>", path.read_text(encoding="utf-8"), count=1)
        if not count:
            sys.exit(f"{name} has no version")
        path.write_text(text, encoding="utf-8", newline="\n")


def read_news(version: str) -> str:
    """Get what is new in a version, which has to be the newest one in the changelog.

    Args:
        version: The version from the command line.

    Returns:
        Its part of the changelog without the heading, or nothing when the changelog does not start with it.
    """
    entry = ENTRY.search(CHANGELOG.read_text(encoding="utf-8"))
    return entry[2].strip() if entry and entry[1] == version else ""


def read_public_key() -> str:
    """Read the key that running copies check an update with.

    Returns:
        The content of the `.pub` file, or nothing when there is no key yet.
    """
    return json.loads(CONFIG.read_text(encoding="utf-8"))["plugins"]["updater"]["pubkey"]


def find_problems(version: str, tags: list[str]) -> list[str]:
    """Find out what keeps a version from being released.

    Args:
        version: The version from the command line.
        tags: The names of all releases so far, such as `v1.0.0`.

    Returns:
        One line for each problem.
    """
    problems = []
    for name, pattern in PLACES.items():
        match = re.search(pattern, (ROOT / name).read_text(encoding="utf-8"))
        found = match[2] if match else "nothing"
        if found != version:
            problems.append(f"{name} says {found}")
    if not read_news(version):
        problems.append(f"CHANGELOG.md does not start with {version}, a date and what is new")
    problems += [f"{tag} is out already" for tag in tags if read_version(tag.removeprefix("v")) >= read_version(version)]
    if not read_public_key():
        problems.append("tauri.conf.json has no public key, so no copy could ever update")
    return problems


def read_key_id(text: str) -> bytes:
    """Get the number that a signature and its key share.

    Args:
        text: The content of a `.pub` or `.sig` file.

    Returns:
        The number.
    """
    # Both are a text file in base64. Its second line is base64 again, with two bytes for the method in front.
    return base64.b64decode(base64.b64decode(text).decode().splitlines()[1])[2:10]


def make_manifest(version: str, signature: str) -> dict:
    """Describe a release for the updater.

    Args:
        version: The version from the command line.
        signature: The content of the exe's `.sig` file.

    Returns:
        What goes into `latest.json`.
    """
    if read_key_id(signature) != read_key_id(read_public_key()):
        sys.exit("The exe was signed with another key than the one in tauri.conf.json, so no copy could update")
    # The whole changelog, because the app shows everything since its own version.
    notes = CHANGELOG.read_text(encoding="utf-8")
    return {"version": version, "notes": notes, "platforms": {"windows-x86_64": {"url": f"{DOWNLOADS}/v{version}/FissureLens.exe", "signature": signature}}}


def is_running(name: str) -> bool:
    """Look for a program.

    Args:
        name: The name of its exe.

    Returns:
        Whether it runs.
    """
    return name in subprocess.run(["tasklist", "/fi", f"imagename eq {name}"], capture_output=True, text=True, check=True).stdout


def try_exe(exe: Path, version: str) -> None:
    """Start the exe alone in a new folder and without any data. It has to unpack itself, start its sidecar and keep running.

    Args:
        exe: The exe from the command line.
        version: The version that it has to be.
    """
    if is_running(SIDECAR):
        sys.exit("FissureLens is running already, so this would only bring up its window")
    # The browser part lets go of its files a moment later, so a few may stay behind in the PC's folder for temporary files.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        home, copy = Path(folder) / "home", Path(folder) / "FissureLens.exe"
        home.mkdir()
        shutil.copyfile(exe, copy)
        app = subprocess.Popen([copy], cwd=folder, env={**os.environ, "LOCALAPPDATA": str(home)})
        try:
            log, line = home / "FissureLens" / "logs" / "fissurelens.log", f"Version {version} started"
            end = time.monotonic() + START_SECONDS
            while not (log.exists() and line in log.read_text(encoding="utf-8")):
                if app.poll() is not None or time.monotonic() > end:
                    sys.exit(f"The exe did not start, its code is {app.poll()}")
                time.sleep(0.5)
            time.sleep(STAY_SECONDS)
            if app.poll() is not None or not is_running(SIDECAR):
                sys.exit("The exe started, but did not keep running")
        finally:
            subprocess.run(["taskkill", "/f", "/t", "/pid", str(app.pid)], capture_output=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("step", choices=["set", "check", "try", "describe"], help="what to do")
    parser.add_argument("version", help="the version, such as 1.1.0")
    parser.add_argument("file", type=Path, nargs="?", help="the exe for `try`, or its signature for `describe`")
    args = parser.parse_args()
    read_version(args.version)
    if args.step in ("try", "describe") and not args.file:
        parser.error(f"{args.step} needs a file")
    if args.step == "set":
        set_version(args.version)
        print(f"Version {args.version} is set. Now add it to CHANGELOG.md.")
    elif args.step == "check":
        tags = subprocess.run(["git", "tag", "--list", "v*"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
        if problems := find_problems(args.version, tags):
            sys.exit("\n".join(problems))
        print(f"Version {args.version} is ready")
    elif args.step == "try":
        try_exe(args.file, args.version)
        print(f"Version {args.version} starts and keeps running")
    else:
        manifest = make_manifest(args.version, args.file.read_text(encoding="utf-8").strip())
        args.file.with_name("latest.json").write_text(json.dumps(manifest, indent=4) + "\n", encoding="utf-8", newline="\n")
        args.file.with_name("notes.md").write_text(read_news(args.version) + "\n", encoding="utf-8", newline="\n")
