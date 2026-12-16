"""Build a one-file Bettertime executable for the current Windows or Linux host."""

import importlib.util
import os
import subprocess
import sys
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parent


def main():
    if sys.platform not in {"win32", "linux"}:
        raise SystemExit(
            "Build on Windows or Linux; cross-platform builds are not supported."
        )
    if importlib.util.find_spec("PyInstaller") is None:
        raise SystemExit(
            "Install build dependencies first: python -m pip install -r requirements-build.txt"
        )

    static = ROOT / "app" / "static"
    data_args = []
    for source in sorted(static.rglob("*")):
        relative = source.relative_to(static)
        if not source.is_file() or source.suffix.lower() not in {
            ".html",
            ".css",
            ".js",
        }:
            continue
        if any(
            part.startswith(".")
            or part in {"__pycache__", "node_modules", ".pytest_cache"}
            for part in relative.parts
        ):
            continue
        destination = PurePosixPath("app/static") / PurePosixPath(
            relative.parent.as_posix()
        )
        data_args.extend(("--add-data", f"{source}{os.pathsep}{destination}"))

    schema = ROOT / "core" / "schema_v9.json"
    data_args.extend(("--add-data", f"{schema}{os.pathsep}core"))
    app_icon = ROOT / "assets" / "bettertime_r.png"
    data_args.extend(("--add-data", f"{app_icon}{os.pathsep}assets"))
    icon_args = []
    if sys.platform == "win32":
        windows_icon = ROOT / "assets" / "bettertime.dial-icon"
        data_args.extend(("--add-data", f"{windows_icon}{os.pathsep}assets"))
        icon_args = ["--icon", str(windows_icon)]
    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--name",
        "Bettertime",
        *icon_args,
        "--distpath",
        str(ROOT / "dist"),
        "--workpath",
        str(ROOT / "build" / f"work-{os.getpid()}"),
        "--specpath",
        str(ROOT / "build"),
        "--collect-data",
        "lucide",
        *data_args,
        "--add-data",
        f"{ROOT / 'THIRD_PARTY_NOTICES.md'}{os.pathsep}.",
        str(ROOT / "main.py"),
    ]
    subprocess.run(command, cwd=ROOT, check=True)


if __name__ == "__main__":
    main()
