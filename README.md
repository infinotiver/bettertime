# Bettertime Desktop

<p align="center"><img src="assets/bettertime.png" alt="Bettertime icon" width="128"></p>

[![Python](https://img.shields.io/badge/Python-3.x-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Platforms](https://img.shields.io/badge/Build-Windows%20%7C%20Linux-555)](#build)

A lightweight unofficial desktop client for [Goodtime](https://goodtime.tools/) that can import, export, and sync Goodtime Android backups.

<details>
	<summary>Table of contents</summary>

- [Features](#features)
- [Installation and Running](#installation-and-running)
- [Backups and data](#backups-and-data)
  - [Export](#export)
  - [Import backup](#import-backup)
  - [Sync folder](#sync-folder)
  - [Data storage](#data-storage)
- [Tests](#tests)
- [Build](#build)
- [Contributing](#contributing)
- [Acknowledgments](#acknowledgments)
</details>

## Features

- Countdown and count-up focus sessions, breaks, and long breaks
- Per-label timer profiles, session history, and archived labels
- Goodtime database, CSV, and JSON exports
- Import and merge Goodtime `.db` backups
- Manual two-way merge with a shared folder, such as a Syncthing or cloud-drive folder
- (optional) Native operating-system notifications

## Installation and Running

Install Python 3 and then install the application dependency:

```powershell
python -m pip install -r requirements.txt
python main.py
```

The app starts a local server and opens it in a desktop webview when available, otherwise in a supported browser. The server binds to `127.0.0.1` and uses a per-run token for API requests.

To enable native notifications at launch:

```powershell
python main.py --native-notifications
```

Notifications can also be toggled in **Backup & export > Notifications**. The timer’s in-app completion sound is separate.

## Backups and data

### Export

Use **Backup & export > Save to Desktop** to write a Goodtime `.db`, CSV, or JSON file to your Desktop folder. The `.db` export is suitable for restoring in Goodtime.

### Import backup

Choose **Import backup (.db)** to merge a Goodtime database backup into the current local database. This does not modify the selected backup or any sync folder. Existing matching records are retained; new records are added.

### Sync folder

Set a folder that contains Goodtime `Goodtime-*.db` backups, then select **Sync now** when you want to synchronize. This is a manual merge, not continuous syncing: Bettertime combines its local data with the newest backup in that folder, writes a new Goodtime backup there, and pulls records from that backup into the local database. A separate service such as Syncthing or a cloud-drive client can synchronize the folder between devices.

Sync merges additions; deletions do not propagate. Keep independent backups before syncing if you need to preserve data across devices.

### Data storage

By default, the local database and settings are stored in `~/.goodtime-desktop` (the current user’s home folder). **Backup & export > Data storage** copies the database and settings to a new folder; the old folder is left in place. This setting is different from the sync folder.

## Tests

Run the test suite with:

```powershell
python -m pip install pytest
python -m pytest
```

## Build

For a local build, install the packaging dependency and run the build script on Windows or Linux. PyInstaller does not cross-compile, so build on the operating system you want to target.

```powershell
python -m pip install -r requirements.txt -r requirements-build.txt
python build.py
```

The executable is written to `dist/`. Third-party dependency notices are included in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

### GitHub Releases

Publishing a GitHub Release in [infinotiver/bettertime](https://github.com/infinotiver/bettertime/releases) automatically runs tests and builds native Windows x64 and Linux x64 downloads on GitHub-hosted runners. The workflow attaches `Bettertime-windows-x64.zip` and `Bettertime-linux-x64.zip` to the release. Each archive contains the executable and third-party notices. This workflow runs on release publication only; it does not run on regular pushes or change local build outputs. The workflow file must be present on the repository's default branch for GitHub to trigger it.

## Contributing

Bug reports, documentation improvements, and code contributions are welcome. Before submitting a change, run the test suite and describe any manual testing performed.

## Acknowledgments

- [Goodtime](https://github.com/adrcotfas/goodtime/) for the Android timer and backup format this app aims to interoperate with.
- [python-lucide](https://github.com/mmacpherson/python-lucide) for the interface icons.
