"""Bettertime desktop sync core.

Goodtime's own backup file IS the Room/SQLite database (schema v9), named
Goodtime-YYYYMMDD-HHMM.db. Restoring it on Android replaces the whole DB.
So sync = merge desktop data into the newest backup in a shared folder and
write a new Goodtime-*.db that the unmodified Android app can restore.

Merge keys (no UUIDs exist in the schema):
  localLabel        -> name
  localTimerProfile -> name
  localSession      -> (timestamp, duration, isWork); base copy wins on conflict
Limitation: deletions don't propagate (no tombstones in the schema).
"""

import json, re, shutil, sqlite3, time
from pathlib import Path

SCHEMA = json.loads((Path(__file__).parent / "schema_v9.json").read_text())["database"]
PREFIX, EXT, KEEP = "Goodtime-", ".db", 10
NAME_RE = re.compile(r"^Goodtime-(\d{8}-\d{4})\.db$")


def create_empty_db(path):
    """Fresh v9 DB incl. Room bookkeeping so Android accepts it."""
    path = Path(path)
    if path.exists():
        path.unlink()
    con = sqlite3.connect(path)
    for e in SCHEMA["entities"]:
        con.execute(e["createSql"].replace("${TABLE_NAME}", e["tableName"]))
        for i in e.get("indices", []):
            con.execute(i["createSql"].replace("${TABLE_NAME}", e["tableName"]))
    for q in SCHEMA["setupQueries"]:
        con.execute(q.replace("${TABLE_NAME}", "room_master_table"))
    con.execute(f"PRAGMA user_version={SCHEMA['version']}")
    # the app's seeded presets; the default label's own columns are the default profile, so it points at none
    con.executemany(
        "INSERT INTO localTimerProfile VALUES(?,?,?,?,?,?,?,?,?)",
        [
            ("25/5", 1, 25, 1, 5, 0, 15, 4, 3),
            ("50/10", 1, 50, 1, 10, 0, 15, 4, 3),
            ("Pomodoro", 1, 25, 1, 5, 1, 15, 4, 3),
            ("Third Time", 0, 25, 1, 5, 0, 15, 4, 3),
        ],
    )
    con.execute(
        "INSERT INTO localLabel(name,orderIndex,timerProfileName) VALUES('PRODUCTIVITY_DEFAULT_LABEL',0,NULL)"
    )
    con.commit()
    con.close()


def check_db(path):
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        v = con.execute("PRAGMA user_version").fetchone()[0]
        h = con.execute("SELECT identity_hash FROM room_master_table").fetchone()
    except sqlite3.OperationalError:
        v, h = None, None
    finally:
        con.close()
    if v != SCHEMA["version"] or not h or h[0] != SCHEMA["identityHash"]:
        raise ValueError(
            f"{path}: not a Goodtime v{SCHEMA['version']} backup (user_version={v})"
        )


def _cols(con, table):
    return [r[1] for r in con.execute(f"PRAGMA table_info({table})")]


def merge_into(base_path, other_path):
    """Merge other -> base in place. Returns counts of rows added."""
    check_db(base_path)
    check_db(other_path)
    con = sqlite3.connect(base_path)
    con.execute("PRAGMA foreign_keys=OFF")
    con.execute("ATTACH DATABASE ? AS o", (str(other_path),))
    added = {}
    for table, key in (("localTimerProfile", "name"), ("localLabel", "name")):
        cols = ", ".join(_cols(con, table))
        before = con.total_changes
        con.execute(
            f"INSERT OR IGNORE INTO main.{table}({cols}) SELECT {cols} FROM o.{table}"
        )
        added[table] = con.total_changes - before
    cols = [c for c in _cols(con, "localSession") if c != "id"]
    cl = ", ".join([c for c in cols if c != "isArchived"] + ["isArchived"])
    before = con.total_changes
    con.execute(
        f"""INSERT INTO main.localSession({cl})
        SELECT {', '.join('s.'+c for c in cols if c != 'isArchived')}, l.isArchived FROM o.localSession s JOIN main.localLabel l ON l.name=s.labelName
        WHERE NOT EXISTS (SELECT 1 FROM main.localSession m
          WHERE m.timestamp=s.timestamp AND m.duration=s.duration AND m.isWork=s.isWork)"""
    )
    added["localSession"] = con.total_changes - before
    con.commit()
    bad = con.execute("PRAGMA foreign_key_check").fetchall()
    con.execute("DETACH DATABASE o")
    con.close()
    if bad:
        raise RuntimeError(f"foreign key violations after merge: {bad[:3]}")
    return added


def latest_backup(folder):
    files = [p for p in Path(folder).iterdir() if NAME_RE.match(p.name)]
    return max(files, key=lambda p: p.name, default=None)  # name sorts chronologically


def _copy_db(src, dst):
    s = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
    d = sqlite3.connect(dst)
    s.backup(d)
    d.close()
    s.close()


def sync(folder, local_db):
    """Merge newest shared backup + local desktop DB; write both sides back."""
    folder = Path(folder).expanduser()
    folder.mkdir(parents=True, exist_ok=True)
    local_db = Path(local_db)
    if not local_db.exists():
        create_empty_db(local_db)
    newest = latest_backup(folder)
    stamp = time.strftime("%Y%m%d-%H%M")
    out = folder / f"{PREFIX}{stamp}{EXT}"
    tmp = folder / f".{out.name}.tmp"
    if newest:
        _copy_db(newest, tmp)  # keep Android's Room bookkeeping
    else:
        shutil.copy(local_db, tmp)
    report = merge_into(tmp, local_db) if newest else {}
    # pull remote-only rows into local too
    back = merge_into(local_db, tmp)
    tmp.replace(out)
    old = sorted(
        (p for p in folder.iterdir() if NAME_RE.match(p.name)),
        key=lambda p: p.name,
        reverse=True,
    )[KEEP:]
    for p in old:
        p.unlink()
    return {"written": out.name, "pushed": report, "pulled": back}


if __name__ == "__main__":
    import sys

    print(json.dumps(sync(sys.argv[1], sys.argv[2]), indent=2))
