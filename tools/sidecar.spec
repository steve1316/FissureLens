# The PyInstaller recipe for the sidecar. `tools/build.py` runs it, because it needs a clean PATH.

from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

ROOT = Path(SPECPATH).parent

# RapidOCR ships its own models, and we use ours.
datas = [entry for entry in collect_data_files("rapidocr") if not entry[0].endswith(".onnx")]
datas += [(ROOT / "api/models", "api/models"), (ROOT / "api/catalog/bundled.json", "api/catalog")]

analysis = Analysis(
    [ROOT / "api/main.py"],
    pathex=[ROOT],
    datas=datas,
    # Uvicorn finds these by name while it runs.
    hiddenimports=["uvicorn.lifespan.on", "uvicorn.loops.auto", "uvicorn.protocols.http.auto", "uvicorn.protocols.websockets.auto"],
    excludes=["tkinter", "pytest", "_pytest", "pygments", "ruff", "setuptools", "IPython", "matplotlib"],
)
# OpenCV loads this part for videos only.
analysis.binaries = [entry for entry in analysis.binaries if "opencv_videoio_ffmpeg" not in entry[0]]

# The shell starts it without a console window. Without `console` here, a crash would open a dialog and the sidecar would never end.
program = EXE(PYZ(analysis.pure), analysis.scripts, [], exclude_binaries=True, name="fissurelens-api", console=True, upx=False)
COLLECT(program, analysis.binaries, analysis.datas, name="sidecar", upx=False)
