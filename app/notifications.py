"""small cross-platform native notification helper."""

import json
import shutil
import subprocess
import sys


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
    # powershell is present on supported Windows installs.
    xml = (
        '<toast><visual><binding template="ToastGeneric"><text>'
        f"{_xml(title)}</text><text>{_xml(message)}</text>"
        "</binding></visual></toast>"
    )
    xml = xml.replace("'", "''")
    command = (
        "$xml=New-Object Windows.Data.Xml.Dom.XmlDocument;"
        f"$xml.LoadXml('{xml}');"
        "$toast=[Windows.UI.Notifications.ToastNotification]::new($xml);"
        "[Windows.UI.Notifications.ToastNotificationManager]::"
        "CreateToastNotifier('Bettertime').Show($toast)"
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


def _xml(value):
    return str(value).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
