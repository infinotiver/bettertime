"""
Bettertime Desktop launcher.
"""

import argparse
import os, shutil, subprocess, sys, webbrowser
from pathlib import Path

from app.server import make_server, serve_in_thread
from app.store import HOME, Store


def open_window(url):
    try:
        import webview

        webview.create_window(
            "Bettertime", url, width=420, height=760, background_color="#000000"
        )
        icon = (
            Path(__file__).resolve().parent
            / "assets"
            / ("bettertime.dial-icon" if sys.platform == "win32" else "bettertime_r.png")
        )
        webview.start(icon=str(icon) if icon.is_file() else None)
        return True
    except ImportError:
        pass
    for exe in (
        "google-chrome",
        "chromium",
        "chromium-browser",
        "microsoft-edge",
        "msedge",
        "chrome",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    ):
        path = shutil.which(exe) or (exe if os.path.exists(exe) else None)
        if path:
            # a separate profile keeps the server alive.
            subprocess.call(
                [
                    path,
                    f"--app={url}",
                    "--window-size=420,760",
                    f"--user-data-dir={HOME / 'chrome'}",
                    "--no-first-run",
                ]
            )
            return True
    return False


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--native-notifications", action="store_true", help="enable OS notifications"
    )
    args = parser.parse_args()
    store = Store()
    if args.native_notifications:
        store.set_native_notifications(True)
    srv = make_server(store, port=int(os.environ.get("GOODTIME_PORT", 0)))
    serve_in_thread(srv)
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    print("Bettertime running at", url)
    if not open_window(url):
        webbrowser.open(url)
        try:
            input("Press Enter to quit\n")
        except KeyboardInterrupt:
            pass
    srv.shutdown()
