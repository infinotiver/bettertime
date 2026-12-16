"""small cross-platform native notification helper."""

import json
import shutil
import subprocess
import sys
from pathlib import Path


def notify(title, message):
    """Ask the host OS to show a notification without blocking the timer."""
    try:
        if sys.platform == "win32":
            _windows(title, message)
        elif sys.platform == "darwin":
            _run(["osascript", "-e", _apple_script(title, message)])
        elif shutil.which("notify-send"):
            _run(["notify-send", title, message])
    except OSError:
        pass


def _windows(title, message):
    title = _ps_string(title)
    message = _ps_string(message)
    icon_path = _ps_string(
        Path(__file__).resolve().parent.parent / "assets" / "bettertime.dial-icon"
    )
    command = (
        "Add-Type -AssemblyName System.Windows.Forms;"
        "Add-Type -AssemblyName System.Drawing;"
        "$notice=New-Object System.Windows.Forms.NotifyIcon;"
        f"if(Test-Path {icon_path}){{$notice.Icon=[System.Drawing.Icon]::new({icon_path})}}"
        "else{$notice.Icon=[System.Drawing.SystemIcons]::Information};"
        f"$notice.BalloonTipTitle={title};"
        f"$notice.BalloonTipText={message};"
        "$notice.Visible=$true;"
        "$notice.ShowBalloonTip(5000);"
        "Start-Sleep -Seconds 6;"
        "$notice.Dispose()"
    )
    _run(["powershell", "-NoProfile", "-Command", command])


def _run(command):
    subprocess.Popen(
        command,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def _apple_script(title, message):
    return f"display notification {json.dumps(message)} with title {json.dumps(title)}"


def _ps_string(value):
    return "'" + str(value).replace("'", "''") + "'"
