"""The JADE window (v2.2): the local service plus one page, opened as its own window.

    python cli.py window            start JADE and open the window
    python cli.py window --no-open  start the service only and print the address

No new dependency: the page is served by JADE's own loopback API, and the
window is the browser already on the machine, opened in app mode (its own
window, no address bar or tabs). Everything stays on this machine.
"""

import json
import os
import platform
import shutil
import subprocess
import sys
import urllib.request
import webbrowser

import jai

EDGE_PATHS = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
)
APP_BROWSERS = ("msedge", "microsoft-edge", "google-chrome", "chromium", "chromium-browser", "chrome")
WINDOW_SIZE = "1200,820"


def in_wsl():
    return "microsoft" in platform.uname().release.lower()


def _wsl_path(windows_path):
    drive, rest = windows_path[0].lower(), windows_path[2:].replace("\\", "/")
    return f"/mnt/{drive}{rest}"


def find_app_browser():
    """A browser that can open a page as its own window, or None."""
    candidates = [_wsl_path(p) for p in EDGE_PATHS] if in_wsl() else list(EDGE_PATHS)
    for path in candidates:
        if os.path.exists(path):
            return path
    for name in APP_BROWSERS:
        found = shutil.which(name)
        if found:
            return found
    return None


def launch_window(url):
    """Open the page in its own window. Returns a short description of what was used."""
    browser = find_app_browser()
    if browser:
        subprocess.Popen([browser, f"--app={url}", f"--window-size={WINDOW_SIZE}"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return "app window"
    webbrowser.open(url)
    return "browser tab"


def jade_is_at(url):
    try:
        with urllib.request.urlopen(url + "/health", timeout=2) as r:
            return json.loads(r.read()).get("name") == "JADE"
    except Exception:
        return False


def run(port=None, open_window=True):
    from dotenv import load_dotenv
    load_dotenv()
    from jai.api.server import LOCAL_HOSTS, make_server
    from src.core.provider_factory import get_provider

    host = os.getenv("JAI_API_HOST", "127.0.0.1")
    port = port or int(os.getenv("JAI_API_PORT", "8765"))
    url = f"http://{'127.0.0.1' if host in LOCAL_HOSTS else host}:{port}"

    try:
        server = make_server(get_provider(role="judge"), host, port)
    except OSError:
        if jade_is_at(url):  # JADE is already running: just open another window on it
            print(f"JADE is already running at {url}")
            if open_window:
                launch_window(url)
            return 0
        print(f"Port {port} is in use by another program. Try: python cli.py window --port {port + 1}", file=sys.stderr)
        return 2

    print(f"JADE {jai.__version__} is running at {url}")
    if open_window:
        print(f"Opened in: {launch_window(url)}")
    print("Keep this terminal open while you use JADE. Press Ctrl-C here to stop it.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nJADE stopped.")
    finally:
        server.server_close()
    return 0
