# Bettertime Desktop

A small desktop timer compatible with Goodtime Android backups.

## Run

```powershell
python -m pip install -r requirements.txt
python main.py
```

Data is stored in `~/.goodtime-desktop`. Exports are saved to the Desktop folder.

Use **Backup & export → Data storage** to choose another folder. You can also change the file save locationt through config or in-app and it doesn't affect previously exported files.

## Native notifications

Native notifications can be enabled with the `--native-notifications` flag. By default, only a beep plays

```powershell
python main.py --native-notifications
```

The choice persists in `~/.goodtime-desktop/config.json` as `native_notifications`. The local API also exposes `GET /api/settings` and `POST /api/settings/notifications` for a future settings screen.

Windows uses a PowerShell toast, macOS uses Notification Center, and Linux uses `notify-send` when available.

## Test and build

```powershell
python -m pytest
python -m pip install -r requirements-build.txt
python build.py
```

Build on each target OS; PyInstaller does not cross-compile.
