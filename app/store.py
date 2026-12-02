"""Local Goodtime-compatible SQLite store."""

import csv, io, json, os, re, sqlite3, tempfile, time
from pathlib import Path
from core import goodtime_sync as gs

HOME = Path(os.environ.get("GOODTIME_HOME", Path.home() / ".goodtime-desktop"))
LOCATION_FILE = HOME / "storage.json"
DEFAULT_LABEL = "PRODUCTIVITY_DEFAULT_LABEL"
OTHERS_LABEL = "PRODUCTIVITY_OTHERS_LABEL"
DEFAULT_COLOR, BREAK_COLOR, NAME_MAX, MAX_ORDER = 24, 23, 32, 2**63 - 1
PALETTE = [
    "#dd583d",
    "#e26b44",
    "#db793a",
    "#de9642",
    "#e6ba57",
    "#d8bd63",
    "#bdc15b",
    "#87ad5c",
    "#4e9364",
    "#479a8f",
    "#5aaf81",
    "#5399d0",
    "#6b8bdd",
    "#7577c4",
    "#848bc0",
    "#ae9dcc",
    "#a47cb0",
    "#aa61bb",
    "#c35c7c",
    "#d85c79",
    "#d4847b",
    "#99786c",
    "#a5998c",
    "#808080",
    "#353535",
]
PROFILE_COLS = (
    "isCountdown",
    "workDuration",
    "isBreakEnabled",
    "breakDuration",
    "isLongBreakEnabled",
    "longBreakDuration",
    "sessionsBeforeLongBreak",
    "workBreakRatio",
)
BOOLS = {"isCountdown", "isBreakEnabled", "isLongBreakEnabled"}
LIMITS = {
    "workDuration": (1, 900),
    "breakDuration": (1, 900),
    "longBreakDuration": (1, 900),
    "sessionsBeforeLongBreak": (2, 8),
    "workBreakRatio": (2, 6),
}
PROFILE_DEFAULT = {
    "name": None,
    "isCountdown": True,
    "workDuration": 25,
    "isBreakEnabled": True,
    "breakDuration": 5,
    "isLongBreakEnabled": False,
    "longBreakDuration": 15,
    "sessionsBeforeLongBreak": 4,
    "workBreakRatio": 3,
}


class StoreError(ValueError):
    pass


def _storage_home():
    if LOCATION_FILE.exists():
        try:
            root = Path(json.loads(LOCATION_FILE.read_text())["path"]).expanduser()
            if root.is_absolute():
                return root
        except (KeyError, OSError, ValueError, TypeError):
            pass
    return HOME


def _profile(row, name=None):
    return {
        "name": name,
        **{k: (bool(row[k]) if k in BOOLS else row[k]) for k in PROFILE_COLS},
    }


def clean_profile(p):
    """Validate/clamp a profile coming from the UI (same limits and coupling rules as the app)."""
    p = {**PROFILE_DEFAULT, **(p or {})}
    out = {"name": p.get("name") or None}
    for k in PROFILE_COLS:
        if k in BOOLS:
            out[k] = bool(p[k])
        else:
            lo, hi = LIMITS[k]
            out[k] = min(max(int(p[k]), lo), hi)
    if not out["isBreakEnabled"]:
        out["isLongBreakEnabled"] = False
    return out


class Store:
    def __init__(self, db=None, cfg=None, out=None):
        root = _storage_home() if db is None and cfg is None else None
        self.location_file = LOCATION_FILE if root else None
        self.db = Path(db or (root or HOME) / "goodtime.db")
        self.cfg = Path(cfg or (root or HOME) / "config.json")
        self.out = Path(out or Path.home() / "Desktop")
        self.db.parent.mkdir(parents=True, exist_ok=True)
        if not self.db.exists():
            gs.create_empty_db(self.db)
        self.config = json.loads(self.cfg.read_text()) if self.cfg.exists() else {}

    def conn(self):
        c = sqlite3.connect(self.db)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        return _Ctx(c)

    def save_config(self, **kw):
        self.config.update(kw)
        self.cfg.write_text(json.dumps(self.config))

    def native_notifications_enabled(self):
        return self.config.get("native_notifications") is True

    def set_native_notifications(self, enabled):
        if not isinstance(enabled, bool):
            raise StoreError("enabled must be true or false")
        self.save_config(native_notifications=enabled)

    def storage_path(self):
        return str(self.db.parent)

    def relocate_storage(self, path):
        if not self.location_file:
            raise StoreError("Storage location is unavailable in this app instance")
        if not isinstance(path, str) or not path.strip():
            raise StoreError("Choose a storage folder")
        root = Path(path.strip()).expanduser().resolve()
        if root == self.db.parent.resolve():
            return self.storage_path()
        db, cfg = root / "goodtime.db", root / "config.json"
        if db.exists() or cfg.exists():
            raise StoreError("That folder already contains Bettertime data")
        root.mkdir(parents=True, exist_ok=True)
        try:
            db.write_bytes(self.export_db())
            cfg.write_text(json.dumps(self.config))
            self.location_file.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.location_file.with_suffix(".tmp")
            tmp.write_text(json.dumps({"path": str(root)}))
            tmp.replace(self.location_file)
        except OSError as e:
            raise StoreError(f"Could not use that folder: {e}")
        self.db, self.cfg = db, cfg
        return self.storage_path()

    # ---- timer profiles -----------------------------------------------
    def _own_profile(self, c, row):
        """Profile stored on a label row: the named preset if it exists, else the row's own columns."""
        if row["timerProfileName"]:
            pr = c.execute(
                "SELECT * FROM localTimerProfile WHERE name=?",
                (row["timerProfileName"],),
            ).fetchone()
            if pr:
                return _profile(pr, pr["name"])
        return _profile(row)

    def profile_for(self, label_name):
        """Effective profile used by the timer for a label."""
        with self.conn() as c:
            default = c.execute(
                "SELECT * FROM localLabel WHERE name=?", (DEFAULT_LABEL,)
            ).fetchone()
            row = c.execute(
                "SELECT * FROM localLabel WHERE name=?", (label_name,)
            ).fetchone()
            use_default = (
                label_name == DEFAULT_LABEL
                or row is None
                or row["useDefaultTimeProfile"]
            )
            return self._own_profile(c, default if use_default else row)

    def default_profile(self):
        with self.conn() as c:
            return self._own_profile(
                c,
                c.execute(
                    "SELECT * FROM localLabel WHERE name=?", (DEFAULT_LABEL,)
                ).fetchone(),
            )

    def timer_profiles(self):
        with self.conn() as c:
            return [
                _profile(r, r["name"])
                for r in c.execute("SELECT * FROM localTimerProfile ORDER BY rowid")
            ]

    def _write_label_profile(self, c, name, profile):
        p = clean_profile(profile)
        if p["name"]:
            preset = c.execute(
                "SELECT * FROM localTimerProfile WHERE name=?", (p["name"],)
            ).fetchone()
            p = (
                _profile(preset, preset["name"]) if preset else {**p, "name": None}
            )  # a preset's values are authoritative
        sets = ",".join(f"{k}=?" for k in PROFILE_COLS)
        c.execute(
            f"UPDATE localLabel SET timerProfileName=?,{sets} WHERE name=?",
            (p["name"], *[int(p[k]) for k in PROFILE_COLS], name),
        )

    def save_default_profile(self, profile):
        with self.conn() as c:
            self._write_label_profile(c, DEFAULT_LABEL, profile)

    def create_profile(self, name, profile):
        name = (name or "").strip()
        if not name:
            raise StoreError("Profile name can't be empty")
        p = clean_profile({**(profile or {}), "name": name})
        with self.conn() as c:
            if c.execute(
                "SELECT 1 FROM localTimerProfile WHERE name=?", (name,)
            ).fetchone():
                raise StoreError("A profile with this name already exists")
            c.execute(
                f"INSERT INTO localTimerProfile(name,{','.join(PROFILE_COLS)}) VALUES(?,{','.join('?' * len(PROFILE_COLS))})",
                (name, *[int(p[k]) for k in PROFILE_COLS]),
            )
            self._write_label_profile(
                c, DEFAULT_LABEL, p
            )  # app: insertTimerProfileAndSetDefault
        return name

    def delete_profile(self, name):
        with self.conn() as c:  # labels pointing at it get timerProfileName NULL (FK ON DELETE SET NULL)
            c.execute("DELETE FROM localTimerProfile WHERE name=?", (name,))

    # ---- labels -------------------------------------------------------
    def labels(self, include_default=True, archived=False):
        q = "SELECT name,colorIndex,orderIndex FROM localLabel WHERE isArchived=?"
        if not include_default:
            q += f" AND name!='{DEFAULT_LABEL}'"
        with self.conn() as c:
            return [
                dict(r)
                for r in c.execute(q + " ORDER BY orderIndex,rowid", (int(archived),))
            ]

    def label(self, name):
        with self.conn() as c:
            r = c.execute(
                "SELECT * FROM localLabel WHERE name=? AND isArchived=0", (name,)
            ).fetchone()
        return dict(r) if r else None

    def label_detail(self, name):
        """What the add/edit screen needs: the label's OWN profile plus the follow-default switch."""
        with self.conn() as c:
            r = c.execute(
                "SELECT * FROM localLabel WHERE name=? AND isArchived=0", (name,)
            ).fetchone()
            if not r:
                raise StoreError("Unknown label")
            return {
                "name": r["name"],
                "colorIndex": r["colorIndex"],
                "useDefault": bool(r["useDefaultTimeProfile"]),
                "profile": self._own_profile(c, r),
            }

    def _check_name(self, name, existing=None):
        name = (name or "").strip()
        if not name:
            raise StoreError("Name can't be empty")
        if len(name) > NAME_MAX:
            raise StoreError(f"Max {NAME_MAX} characters")
        if name in (DEFAULT_LABEL, OTHERS_LABEL):
            raise StoreError("Reserved name")
        with self.conn() as c:
            if (
                name != existing
                and c.execute(
                    "SELECT 1 FROM localLabel WHERE name=?", (name,)
                ).fetchone()
            ):
                raise StoreError("Label name already exists")
        return name

    def add_label(self, name, color=None, useDefault=True, profile=None):
        name = self._check_name(name)
        color = (DEFAULT_COLOR - 1 if color is None else int(color)) % 24
        with self.conn() as c:
            c.execute(
                "INSERT INTO localLabel(name,colorIndex,orderIndex,useDefaultTimeProfile) VALUES(?,?,?,?)",
                (name, color, MAX_ORDER, int(bool(useDefault))),
            )
            self._write_label_profile(c, name, profile)
        return name

    def update_label(
        self, name, new_name=None, color=None, useDefault=None, profile=None
    ):
        if name == DEFAULT_LABEL:
            raise StoreError("The default label can't be edited")
        new = (
            self._check_name(new_name, existing=name) if new_name is not None else name
        )
        with self.conn() as c:
            c.execute(
                "UPDATE localLabel SET name=?, colorIndex=COALESCE(?,colorIndex), useDefaultTimeProfile=COALESCE(?,useDefaultTimeProfile) "
                "WHERE name=? AND isArchived=0",
                (
                    new,
                    None if color is None else int(color) % 24,
                    None if useDefault is None else int(bool(useDefault)),
                    name,
                ),
            )
            if profile is not None:
                self._write_label_profile(c, new, profile)
        if self.config.get("label") == name:
            self.save_config(label=new)
        return new

    def duplicate_label(self, name):
        """'calculus' -> 'calculus2' -> 'calculus3' (the app's numeric-suffix rule), placed right after the original."""
        if name == DEFAULT_LABEL:
            raise StoreError("The default label can't be duplicated")
        with self.conn() as c:
            existing = {r[0] for r in c.execute("SELECT name FROM localLabel")}
            src = c.execute(
                "SELECT * FROM localLabel WHERE name=? AND isArchived=0", (name,)
            ).fetchone()
            if not src:
                raise StoreError("Unknown label")
            new, m = name, None
            while True:
                m = re.search(r"\d+$", new)
                new = (new[: m.start()] + str(int(m.group()) + 1)) if m else new + "2"
                if new not in existing:
                    break
            cols = [k for k in src.keys() if k not in ("name", "orderIndex")]
            c.execute(
                f"INSERT INTO localLabel(name,orderIndex,{','.join(cols)}) VALUES(?,?,{','.join('?' * len(cols))})",
                (new, MAX_ORDER, *[src[k] for k in cols]),
            )
            order = [
                r[0]
                for r in c.execute(
                    "SELECT name FROM localLabel WHERE isArchived=0 AND name!=? ORDER BY orderIndex,rowid",
                    (DEFAULT_LABEL,),
                )
            ]
            order.remove(new)
            order.insert(order.index(name) + 1, new)
            for i, n in enumerate(order, 1):
                c.execute("UPDATE localLabel SET orderIndex=? WHERE name=?", (i, n))
        return new

    def reorder(self, names):
        with self.conn() as c:
            for i, n in enumerate(names, 1):
                c.execute(
                    "UPDATE localLabel SET orderIndex=? WHERE name=? AND name!=?",
                    (i, n, DEFAULT_LABEL),
                )

    def archive_label(self, name):
        if name == DEFAULT_LABEL:
            raise StoreError("The default label can't be archived")
        with self.conn() as c:  # FK ON UPDATE CASCADE carries isArchived to the label's sessions
            c.execute(
                "UPDATE localLabel SET isArchived=1 WHERE name=? AND isArchived=0",
                (name,),
            )
        if self.config.get("label") == name:
            self.save_config(label=DEFAULT_LABEL)

    def unarchive_label(self, name):
        with self.conn() as c:
            c.execute(
                "UPDATE localLabel SET isArchived=0 WHERE name=? AND isArchived=1",
                (name,),
            )

    def delete_label(self, name):
        if name == DEFAULT_LABEL:
            raise StoreError("The default label can't be deleted")
        with self.conn() as c:  # sessions fall back to the default label (ON DELETE SET DEFAULT)
            c.execute("DELETE FROM localLabel WHERE name=?", (name,))
        if self.config.get("label") == name:
            self.save_config(label=DEFAULT_LABEL)

    def active_label(self):
        return self.label(self.config.get("label", DEFAULT_LABEL)) or self.label(
            DEFAULT_LABEL
        )

    def active_label_name(self):
        label = self.active_label()
        if label is None:
            raise StoreError("Default label missing")
        return label["name"]

    def set_active_label(self, name):
        if not self.label(name):
            raise StoreError("Unknown label")
        self.save_config(label=name)

    # ---- sessions -----------------------------------------------------
    def add_session(self, timestamp_ms, minutes, is_work, label, interruptions=0):
        lab = self.label(label) or self.label(DEFAULT_LABEL)
        with self.conn() as c:
            c.execute(
                "INSERT INTO localSession(timestamp,duration,interruptions,labelName,isWork) VALUES(?,?,?,?,?)",
                (
                    int(timestamp_ms),
                    int(minutes),
                    int(interruptions),
                    lab["name"],
                    int(is_work),
                ),
            )

    def sessions_today(self, now=None):
        t = time.localtime(now or time.time())
        start = int(
            time.mktime((t.tm_year, t.tm_mon, t.tm_mday, 0, 0, 0, 0, 0, -1)) * 1000
        )
        with self.conn() as c:
            return c.execute(
                "SELECT COUNT(*) FROM localSession WHERE isWork=1 AND timestamp>=?",
                (start,),
            ).fetchone()[0]

    def all_sessions(self):
        with self.conn() as c:
            return [
                dict(r)
                for r in c.execute("SELECT * FROM localSession ORDER BY timestamp DESC")
            ]

    # ---- export / import / sync --------------------------------------
    @staticmethod
    def _iso(ms):
        return time.strftime("%Y-%m-%dT%H:%M", time.localtime(ms / 1000))

    def backup_name(self):
        return f"{gs.PREFIX}{time.strftime('%Y%m%d-%H%M')}{gs.EXT}"

    def export_db(self):
        """Bytes of a standalone, checkpointed copy: the exact format Goodtime restores."""
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "b.db"
            s = sqlite3.connect(self.db)
            t = sqlite3.connect(out)
            s.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            s.backup(t)
            t.close()
            s.close()
            return out.read_bytes()

    def save_export(self, kind):
        """Write an export straight to the desktop folder: browser downloads don't work in every app window."""
        data = {"db": self.export_db, "csv": self.export_csv, "json": self.export_json}[
            kind
        ]()
        self.out.mkdir(parents=True, exist_ok=True)
        path = self.out / (self.backup_name()[:-3] + "." + kind)
        path.write_bytes(data)
        return str(path)

    def _rows(self):
        for s in self.all_sessions():
            yield [
                self._iso(s["timestamp"]),
                s["duration"],
                s["interruptions"],
                "" if s["labelName"] == DEFAULT_LABEL else s["labelName"],
                s["notes"],
                str(not s["isWork"]).lower(),
                str(bool(s["isArchived"])).lower(),
            ]

    def export_csv(self):
        buf = io.StringIO(newline="")
        w = csv.writer(buf, lineterminator="\n")
        w.writerow(
            [
                "end",
                "duration",
                "interruptions",
                "label",
                "notes",
                "is_break",
                "is_archived",
            ]
        )
        w.writerows(self._rows())
        return buf.getvalue().encode()

    def export_json(self):
        keys = [
            "end",
            "duration",
            "interruptions",
            "label",
            "notes",
            "is_break",
            "archived",
        ]
        out = [
            dict(
                zip(
                    keys, [r[0], r[1], r[2], r[3], r[4], r[5] == "true", r[6] == "true"]
                )
            )
            for r in self._rows()
        ]
        return json.dumps(out).encode()

    def import_db(self, data: bytes):
        """Merge a Goodtime backup (content-checked, so the file extension doesn't matter)."""
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "in.db"
            p.write_bytes(data)
            try:
                return gs.merge_into(self.db, p)
            except sqlite3.DatabaseError as e:
                raise StoreError(f"Not a Goodtime backup: {e}")
            except ValueError as e:
                raise StoreError(str(e))

    def sync(self):
        folder = self.config.get("sync_folder")
        if not folder:
            raise StoreError("Choose a sync folder first")
        return gs.sync(folder, self.db)


class _Ctx:
    """sqlite3 connection that commits on success and always closes."""

    def __init__(self, c):
        self.c = c

    def __enter__(self):
        return self.c

    def __exit__(self, et, ev, tb):
        (self.c.commit if et is None else self.c.rollback)()
        self.c.close()
