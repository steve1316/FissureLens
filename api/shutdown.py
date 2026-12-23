"""Exit when the app's window process goes away, so no sidecar is ever left behind.

`watch_parent` comes from hub-czn-updated, which has this license:

MIT License

Copyright (c) 2025 Vorbroker

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""

import ctypes
import os
import sys
import threading
from ctypes import wintypes

PARENT_PID_ENV = "FISSURELENS_PARENT_PID"

SYNCHRONIZE = 0x00100000
INFINITE = 0xFFFFFFFF
# Windows says this about a process id that nobody has.
ERROR_INVALID_PARAMETER = 87

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]


def wait_and_exit(parent: int) -> None:
    """Wait for the parent to exit, then exit too. Prices are saved one by one, so there is nothing to clean up.

    Args:
        parent: An open handle to the parent process.
    """
    kernel32.WaitForSingleObject(parent, INFINITE)
    os._exit(0)


def watch_parent() -> bool:
    """Start watching the process that started us.

    The handle is opened here and not in the thread. A parent that is already gone ends us here, because the app can be closed while we load. When
    opening fails for another reason we do not watch, which is safer than taking a bad handle for a dead parent.

    Returns:
        Whether a watcher was started. It is `False` when run by hand, because there is no parent then.
    """
    pid = os.environ.get(PARENT_PID_ENV, "")
    parent = kernel32.OpenProcess(SYNCHRONIZE, False, int(pid)) if pid.isdecimal() else None
    if not parent:
        if pid.isdecimal() and ctypes.get_last_error() == ERROR_INVALID_PARAMETER:
            sys.exit("The app was closed before the sidecar was ready.")
        return False
    threading.Thread(target=wait_and_exit, args=(parent,), name="parent-watch", daemon=True).start()
    return True
