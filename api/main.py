"""The sidecar: everything except the windows.

The shell starts it with a port, a token and its own process id in the environment, and it exits when the shell does.
Run by hand: FISSURELENS_PORT=8123 FISSURELENS_TOKEN=test python -m api.main
"""

import logging
import os
import sys
from contextlib import closing

import uvicorn

from api.capture.window import use_physical_pixels
from api.catalog.catalog import load_bundled
from api.catalog.catalog import load_cached
from api.keyboard import default_hotkey
from api.log import start_log
from api.prices.book import PriceBook
from api.prices.worker import CACHE_FOLDER
from api.server import Hub
from api.server import create_app
from api.service import Service
from api.shutdown import watch_parent
from api.store.db import DB_NAME
from api.store.db import default_data_dir
from api.store.db import open_db
from api.store.settings import load_settings
from api.version import VERSION

# This PC only.
HOST = "127.0.0.1"
# Only the rehearsal sets this. It names the window to use in place of the game's.
TITLE_ENV = "FISSURELENS_GAME_TITLE"

log = logging.getLogger("fissurelens")

if __name__ == "__main__":
    port, token = os.environ.get("FISSURELENS_PORT", ""), os.environ.get("FISSURELENS_TOKEN", "")
    if not port.isdecimal() or not token:
        sys.exit("Set FISSURELENS_PORT and FISSURELENS_TOKEN first. The app does this by itself.")
    watched = watch_parent()
    use_physical_pixels()
    data_dir = default_data_dir()
    start_log(data_dir)
    log.info("Version %s started, watching the shell: %s", VERSION, watched)
    with closing(open_db(data_dir / DB_NAME)) as db:
        book, settings = PriceBook.load(db), load_settings(db, default_hotkey())
    cached = load_cached(data_dir / CACHE_FOLDER)
    items = cached.items if cached else load_bundled()
    # The downloads behind the list are large, and this block never ends.
    del cached
    hub = Hub()
    service = Service(data_dir, items, book, settings, hub.send, os.environ.get(TITLE_ENV))
    # No log setup and no access log, because addresses can hold the token.
    uvicorn.run(create_app(service, hub, token), host=HOST, port=int(port), log_config=None, log_level="warning", access_log=False)
