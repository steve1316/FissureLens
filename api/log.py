"""Our own log file.

It holds our event names, counts and times. Nothing from the game's log and no names of any player may ever go in here.
"""

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

# Inside the folder for player data.
LOG_PATH = Path("logs/fissurelens.log")
MAX_BYTES = 1_000_000
KEEP_FILES = 3


def start_log(data_dir: Path) -> None:
    """Send our messages, and the web server's warnings, to the log file.

    Args:
        data_dir: The folder for player data. The log's own folder is created if needed.
    """
    path = data_dir / LOG_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(path, maxBytes=MAX_BYTES, backupCount=KEEP_FILES, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s.%(msecs)03d %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S"))
    # The server writes full addresses at the `INFO` level, and the WebSocket's address holds the token.
    for name, level in (("fissurelens", logging.INFO), ("uvicorn", logging.WARNING)):
        logger = logging.getLogger(name)
        logger.setLevel(level)
        logger.addHandler(handler)
