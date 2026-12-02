"""
Bettertime Desktop launcher.
"""

import os, shutil, subprocess, webbrowser

from app.server import make_server, serve_in_thread
from app.store import HOME


def open_window(url):
    try:  # 1) native window if pywebview is installed
        import webview

        webview.create_window(
            "Bettertime", url, width=420, height=760, background_color="#000000"
        )
        webview.start()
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
        if path:  # 2) chromeless app window
            # own profile dir, else Chrome hands off to a running instance and returns at once (killing the server)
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
    srv = make_server(port=int(os.environ.get("GOODTIME_PORT", 0)))
    serve_in_thread(srv)
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    print("Bettertime running at", url)
    if not open_window(url):  # 3) default browser; Ctrl+C to quit
        webbrowser.open(url)
        try:
            input("Press Enter to quit\n")
        except KeyboardInterrupt:
            pass
    srv.shutdown()
