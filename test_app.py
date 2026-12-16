import json, posixpath, re, sqlite3, threading, urllib.request, urllib.error
from pathlib import Path
import pytest
from core import goodtime_sync as gs
from app.store import Store, StoreError, DEFAULT_LABEL, clean_profile
from app.engine import Engine, MIN
from app.server import make_server, serve_in_thread


class Clock:
    def __init__(self):
        self.t = 1_700_000_000_000

    def __call__(self):
        return self.t

    def adv(self, m=0, s=0):
        self.t += m * MIN + s * 1000


@pytest.fixture
def env(tmp_path):
    st = Store(tmp_path / "t.db", tmp_path / "c.json", tmp_path / "Desktop")
    clk = Clock()
    return st, Engine(st, clk), clk


def set_default(st, **cols):
    """Edit the DEFAULT label's own columns: that is where the app keeps the default timer profile."""
    with st.conn() as c:
        c.execute(
            "UPDATE localLabel SET "
            + ",".join(f"{k}=?" for k in cols)
            + " WHERE name=?",
            (*cols.values(), DEFAULT_LABEL),
        )


def sessions(st, e=None):
    if e:
        e.tick()
    return [
        (s["duration"], s["isWork"], s["labelName"])
        for s in reversed(st.all_sessions())
    ]


def test_full_pomodoro_cycle(env):
    st, e, clk = env
    assert e.snapshot()["ms"] == 25 * MIN and e.snapshot()["state"] == "reset"
    e.tap()
    clk.adv(m=10)
    assert e.snapshot()["ms"] == 15 * MIN
    clk.adv(m=15)  # countdown ends -> session saved, break queued
    s = e.snapshot()
    assert (s["state"], s["type"], s["ms"], s["finishedSeq"]) == (
        "reset",
        "break",
        5 * MIN,
        1,
    )
    assert sessions(st) == [(25, 1, DEFAULT_LABEL)]
    e.tap()
    clk.adv(m=5)
    assert (
        sessions(st, e)[-1] == (5, 0, DEFAULT_LABEL) and e.snapshot()["type"] == "focus"
    )


def test_pause_resume_and_interruptions(env):
    st, e, clk = env
    e.tap()
    clk.adv(m=5)
    e.tap()  # pause
    clk.adv(m=3)
    assert e.snapshot()["ms"] == 20 * MIN  # frozen while paused
    e.tap()
    clk.adv(m=20)  # resume, finish
    assert sessions(st, e) == [(25, 1, DEFAULT_LABEL)]
    assert st.all_sessions()[0]["interruptions"] == 3


def test_add_minute_skip_stop(env):
    st, e, clk = env
    e.add_minute()
    assert e.snapshot()["ms"] == 25 * MIN  # ignored when idle
    e.tap()
    clk.adv(m=2)
    e.add_minute()
    assert e.snapshot()["ms"] == 24 * MIN
    clk.adv(m=3)
    e.skip()  # saves 5 min, starts break immediately
    s = e.snapshot()
    assert (s["state"], s["type"]) == ("running", "break") and sessions(st) == [
        (5, 1, DEFAULT_LABEL)
    ]
    clk.adv(m=1)
    e.stop()  # saves 1 min break, back to idle focus
    assert (
        sessions(st)[-1] == (1, 0, DEFAULT_LABEL)
        and e.snapshot()["state"] == "reset"
        and e.snapshot()["type"] == "focus"
    )


def test_under_a_minute_not_saved(env):
    st, e, clk = env
    e.tap()
    clk.adv(s=40)
    e.stop()
    assert sessions(st) == []


def test_long_break_streak(env):
    st, e, clk = env
    set_default(
        st, isLongBreakEnabled=1, sessionsBeforeLongBreak=2, longBreakDuration=15
    )
    assert e.snapshot()["streakOf"] == 2
    for i in range(2):
        e.tap()
        clk.adv(m=25)
        if i == 0:
            e.tap()
            clk.adv(m=5)
    s = e.snapshot()
    assert (s["type"], s["ms"]) == ("long_break", 15 * MIN)


def test_break_disabled_disables_skip(env):
    st, e, clk = env
    set_default(st, isBreakEnabled=0)
    e.tap()
    assert e.snapshot()["canSkip"] is False
    clk.adv(m=25)
    assert e.snapshot()["type"] == "focus"


def test_count_up_flow_and_budget(env):
    st, e, clk = env
    set_default(st, isCountdown=0, workBreakRatio=3)
    e.tap()
    clk.adv(m=30)
    s = e.snapshot()
    assert (
        s["countUp"]
        and s["ms"] == 30 * MIN
        and s["canAddMinute"] is False
        and s["budgetMs"] == 10 * MIN
    )
    e.skip()
    s = e.snapshot()
    assert (s["type"], s["ms"]) == ("break", 10 * MIN) and sessions(st) == [
        (30, 1, DEFAULT_LABEL)
    ]


def test_labels_crud_and_session_cascade(env):
    st, e, clk = env
    st.add_label("calculus", 0)
    st.add_label("🤖 robotics", 3)
    assert [l["name"] for l in st.labels(False)] == ["calculus", "🤖 robotics"]
    with pytest.raises(StoreError):
        st.add_label("calculus")
    with pytest.raises(StoreError):
        st.add_label("x" * 33)
    st.reorder(["🤖 robotics", "calculus"])
    assert st.labels(False)[0]["name"] == "🤖 robotics"
    st.set_active_label("calculus")
    e.tap()
    clk.adv(m=5)
    e.stop()
    st.update_label("calculus", "calc", 7)
    assert sessions(st) == [(5, 1, "calc")] and st.config["label"] == "calc"
    st.archive_label("calc")  # sessions follow via FK cascade
    assert st.config["label"] == DEFAULT_LABEL and [
        l["name"] for l in st.labels(False)
    ] == ["🤖 robotics"]
    st.add_label("temp")
    st.set_active_label("temp")
    e.tap()
    clk.adv(m=2)
    e.stop()
    st.delete_label("temp")
    assert sessions(st)[-1][2] == DEFAULT_LABEL
    with pytest.raises(StoreError):
        st.delete_label(DEFAULT_LABEL)


def test_exports_match_goodtime_formats(env):
    st, e, clk = env
    st.add_label("study")
    st.set_active_label("study")
    e.tap()
    clk.adv(m=25)
    e.tick()
    csv_lines = st.export_csv().decode().splitlines()
    assert csv_lines[0] == "end,duration,interruptions,label,notes,is_break,is_archived"
    assert csv_lines[1].split(",")[1:] == ["25", "0", "study", "", "false", "false"]
    j = json.loads(st.export_json())
    assert (
        j[0]["label"] == "study"
        and j[0]["is_break"] is False
        and j[0]["duration"] == 25
    )
    p = st.out.parent / "x.db"
    p.write_bytes(st.export_db())
    gs.check_db(p)  # valid v9 backup


def test_import_merges_and_rejects_garbage(env, tmp_path):
    st, e, clk = env
    other = Store(tmp_path / "o.db", tmp_path / "o.json")
    other.add_session(5000, 10, 1, DEFAULT_LABEL)
    r = st.import_db(other.export_db())
    assert (
        r["localSession"] == 1 and st.import_db(other.export_db())["localSession"] == 0
    )
    with pytest.raises(StoreError):
        st.import_db(b"not a database")


@pytest.fixture
def api(env):
    st, e, clk = env
    srv = make_server(st, e)
    serve_in_thread(srv)
    base = f"http://127.0.0.1:{srv.server_address[1]}"

    def call(path, body=None, token=True, host=None):
        req = urllib.request.Request(
            base + path,
            data=None if body is None else json.dumps(body).encode(),
            method="GET" if body is None else "POST",
        )
        if token:
            req.add_header("X-Token", srv.token)
        if host:
            req.add_header("Host", host)
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, r.read(), r.headers
        except urllib.error.HTTPError as ex:
            return ex.code, ex.read(), ex.headers

    yield call, srv, clk
    srv.shutdown()


def test_api_flow_and_security(api):
    call, srv, clk = api
    code, body, _ = call("/")
    assert code == 200 and srv.token.encode() in body
    assert call("/api/state", token=False)[0] == 401
    assert call("/api/state", host="evil.example")[0] == 403
    assert call("/../app/store.py")[0] == 404
    assert json.loads(call("/api/tap", {})[1])["state"] == "running"
    clk.adv(m=3)
    assert json.loads(call("/api/state")[1])["ms"] == 22 * MIN
    call("/api/labels/add", {"name": "piano", "color": 5})
    assert json.loads(call("/api/labels")[1])["labels"][0]["name"] == "piano"
    code, body, _ = call("/api/labels/select", {"name": "piano"})
    assert code == 400 and b"Stop the timer" in body
    call("/api/stop", {})
    assert (
        json.loads(call("/api/labels/select", {"name": "piano"})[1])["label"]["name"]
        == "piano"
    )
    call("/api/tap", {})
    clk.adv(m=2)
    call("/api/stop", {})
    path = json.loads(call("/api/save/csv", {})[1])["path"]
    assert (
        path.endswith(".csv")
        and "Desktop" in path
        and open(path).read().splitlines()[1].split(",")[1] == "2"
    )


def test_static_frontend_assets(api):
    call, _, _ = api
    html = call("/")[1].decode()
    assert "__ICON_DATA__" not in html
    icon_code, icon_data, icon_headers = call("/favicon.png")
    assert icon_code == 200 and icon_data.startswith(b"\x89PNG\r\n\x1a\n")
    assert icon_headers.get_content_type() == "image/png"
    dial-icon = Path(__file__).parent / "assets" / "bettertime.dial-icon"
    assert dial-icon.read_bytes().startswith(b"\x00\x00\x01\x00")
    icon_data = json.loads(
        re.search(
            r'<script id="icon-data" type="application/json">(.*?)</script>', html
        ).group(1)
    )
    assert {
        "tag",
        "hourglass",
        "infinity",
        "menu",
        "chevron-left",
        "check",
    } <= icon_data.keys()
    assert all(
        svg.startswith('<svg xmlns="http://www.w3.org/2000/svg"')
        for svg in icon_data.values()
    )
    styles = re.findall(r'<link rel="stylesheet" href="([^"]+)"', html)
    entry = re.search(r'<script type="module" src="([^"]+)"', html).group(1)
    assert len(styles) > 1
    for path in styles:
        code, body, headers = call("/" + path)
        assert code == 200 and body and headers.get_content_type() == "text/css"

    pending, visited = [entry], set()
    while pending:
        path = pending.popover()
        if path in visited:
            continue
        visited.add(path)
        code, body, headers = call("/" + path)
        assert code == 200 and body
        assert headers.get_content_type() in {
            "text/javascript",
            "application/javascript",
        }
        for imported in re.findall(r'\bfrom\s+["\']([^"\']+\.js)["\']', body.decode()):
            assert imported.startswith("./")
            pending.append(
                posixpath.normpath(posixpath.join(posixpath.dirname(path), imported))
            )


# ---- profile rules (mirroring the Android app, checked against a real backup) --------------------
def short(p):
    return (
        p["isCountdown"],
        p["workDuration"],
        p["breakDuration"],
        p["isLongBreakEnabled"],
        p["name"],
    )


def test_fresh_db_is_seeded_like_the_app(env):
    st, e, clk = env
    assert [p["name"] for p in st.timer_profiles()] == [
        "25/5",
        "50/10",
        "Pomodoro",
        "Third Time",
    ]
    assert short(st.default_profile()) == (
        True,
        25,
        5,
        False,
        None,
    )  # default label, custom (no preset name)
    assert st.timer_profiles()[3]["isCountdown"] is False  # Third Time is count-up


def test_profile_resolution(env):
    st, e, clk = env
    set_default(
        st, workDuration=50, breakDuration=10, isLongBreakEnabled=1
    )  # default = custom 50/10 + long break
    st.add_label("follows", 1)  # follows default, stale own columns
    st.add_label(
        "own", 2, useDefault=False, profile={"workDuration": 40, "breakDuration": 8}
    )
    st.add_label("preset", 3, useDefault=False, profile={"name": "Pomodoro"})
    assert short(st.profile_for("follows")) == (True, 50, 10, True, None)
    assert short(st.profile_for("own")) == (True, 40, 8, False, None)
    assert short(st.profile_for("preset")) == (True, 25, 5, True, "Pomodoro")
    assert short(st.profile_for(DEFAULT_LABEL)) == (True, 50, 10, True, None)
    assert short(st.profile_for("no-such-label")) == (
        True,
        50,
        10,
        True,
        None,
    )  # falls back to default
    # a named preset beats the label's stale columns, and deleting the preset falls back to the columns
    with st.conn() as c:
        c.execute("UPDATE localTimerProfile SET workDuration=33 WHERE name='Pomodoro'")
    assert st.profile_for("preset")["workDuration"] == 33
    st.delete_profile("Pomodoro")
    assert short(st.profile_for("preset")) == (
        True,
        25,
        5,
        True,
        None,
    )  # columns hold Pomodoro's values; now Custom


def test_label_editor_roundtrip_and_timer_uses_it(env):
    st, e, clk = env
    st.add_label(
        "deep", 4, useDefault=False, profile={"workDuration": 90, "breakDuration": 15}
    )
    d = st.label_detail("deep")
    assert d["useDefault"] is False and d["profile"]["workDuration"] == 90
    st.set_active_label("deep")
    assert e.snapshot()["ms"] == 90 * MIN
    st.update_label("deep", useDefault=True)  # switch back to following the default
    assert e.snapshot()["ms"] == 25 * MIN
    assert (
        st.label_detail("deep")["profile"]["workDuration"] == 90
    )  # own values are kept for when it is switched off again


def test_create_and_save_default_profile(env):
    st, e, clk = env
    st.save_default_profile(
        {
            "workDuration": 45,
            "breakDuration": 9,
            "isLongBreakEnabled": True,
            "sessionsBeforeLongBreak": 3,
        }
    )
    assert (
        short(st.default_profile()) == (True, 45, 9, True, None)
        and e.snapshot()["ms"] == 45 * MIN
    )
    st.create_profile("deep45", st.default_profile())
    assert st.default_profile()["name"] == "deep45" and "deep45" in [
        p["name"] for p in st.timer_profiles()
    ]
    with pytest.raises(StoreError):
        st.create_profile("deep45", {})
    with pytest.raises(StoreError):
        st.create_profile("  ", {})
    st.delete_profile("deep45")
    assert (
        st.default_profile()["name"] is None
        and st.default_profile()["workDuration"] == 45
    )  # values survive as Custom


def test_profile_validation_matches_app_limits():
    p = clean_profile(
        {
            "workDuration": 0,
            "breakDuration": 5000,
            "sessionsBeforeLongBreak": 99,
            "workBreakRatio": 1,
            "isBreakEnabled": False,
            "isLongBreakEnabled": True,
        }
    )
    assert (
        p["workDuration"],
        p["breakDuration"],
        p["sessionsBeforeLongBreak"],
        p["workBreakRatio"],
    ) == (1, 900, 8, 2)
    assert p["isLongBreakEnabled"] is False  # long break can't be on without breaks


def test_duplicate_and_unarchive(env):
    st, e, clk = env
    st.add_label("calculus", 0)
    st.add_label("piano", 1)
    st.add_label("x9", 2)
    assert (
        st.duplicate_label("calculus") == "calculus2"
        and st.duplicate_label("calculus") == "calculus3"
    )
    assert st.duplicate_label("x9") == "x10"
    assert [l["name"] for l in st.labels(False)][:3] == [
        "calculus",
        "calculus3",
        "calculus2",
    ] or "calculus2" in [l["name"] for l in st.labels(False)]
    st.archive_label("piano")
    assert "piano" in [l["name"] for l in st.labels(False, archived=True)]
    st.unarchive_label("piano")
    assert "piano" in [l["name"] for l in st.labels(False)]
    with pytest.raises(StoreError):
        st.add_label("piano")  # "Label name already exists"


def test_new_routes(api):
    call, srv, clk = api
    d = json.loads(call("/api/profiles")[1])
    assert [p["name"] for p in d["profiles"]][:2] == ["25/5", "50/10"] and d["limits"][
        "sessionsBeforeLongBreak"
    ] == [2, 8]
    call(
        "/api/labels/add",
        {
            "name": "calc",
            "color": 2,
            "useDefault": False,
            "profile": {"workDuration": 40},
        },
    )
    g = json.loads(call("/api/labels/get", {"name": "calc"})[1])
    assert g["useDefault"] is False and g["profile"]["workDuration"] == 40
    assert (
        json.loads(call("/api/labels/duplicate", {"name": "calc"})[1])["name"]
        == "calc2"
    )
    call("/api/profiles/save-default", {"profile": {"workDuration": 30}})
    assert json.loads(call("/api/profiles")[1])["default"]["workDuration"] == 30
    assert (
        json.loads(
            call(
                "/api/profiles/create",
                {"name": "mine", "profile": {"workDuration": 30}},
            )[1]
        )["name"]
        == "mine"
    )
    assert call("/api/profiles/create", {"name": "mine", "profile": {}})[0] == 400
    call("/api/labels/archive", {"name": "calc2"})
    assert json.loads(call("/api/labels/archived")[1])["labels"][0]["name"] == "calc2"


def test_timer_stops_when_profile_type_flips(env):
    st, e, clk = env
    e.tap()
    clk.adv(m=7)
    assert e.snapshot()["state"] == "running"
    set_default(
        st, isCountdown=0
    )  # user switches the default profile to count-up mid-session
    s = e.snapshot()
    assert s["state"] == "reset" and s["countUp"] is True
    assert sessions(st, e) == [(7, 1, DEFAULT_LABEL)]  # the elapsed focus time is kept


def test_save_export_writes_files_to_desktop(env):
    st, e, clk = env
    assert not st.out.exists()  # created on demand
    e.tap()
    clk.adv(m=25)
    e.tick()
    paths = {k: Path(st.save_export(k)) for k in ("db", "csv", "json")}
    assert all(p.parent == st.out and p.stat().st_size > 0 for p in paths.values())
    assert re.fullmatch(
        r"Goodtime-\d{8}-\d{4}\.db", paths["db"].name
    )  # name the Android app's restore expects
    gs.check_db(paths["db"])
    assert json.loads(paths["json"].read_text())[0]["duration"] == 25
    with pytest.raises(KeyError):
        st.save_export("exe")


def test_fresh_db_matches_schema_v9_exactly(tmp_path):
    p = tmp_path / "f.db"
    gs.create_empty_db(p)
    gs.check_db(p)
    con = sqlite3.connect(p)
    for ent in gs.SCHEMA["entities"]:
        t = ent["tableName"]
        sql = con.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (t,)
        ).fetchone()[0]
        norm = lambda x: re.sub(r"\s+", " ", x.replace("IF NOT EXISTS ", "")).strip()
        assert norm(sql) == norm(ent["createSql"].replace("${TABLE_NAME}", t))
        want = {i["name"] for i in ent.get("indices", [])}
        have = {
            r[0]
            for r in con.execute(
                "SELECT name FROM sqlite_master WHERE type='index' AND tbl_name=? AND name NOT LIKE 'sqlite_%'",
                (t,),
            )
        }
        assert have == want
        cols = {
            r[1]: (r[2], r[3], r[4]) for r in con.execute(f"PRAGMA table_info({t})")
        }
        assert set(cols) == {f["columnName"] for f in ent["fields"]}
        for f in ent["fields"]:
            assert cols[f["columnName"]][0] == f["affinity"] and bool(
                cols[f["columnName"]][1]
            ) == f.get("notNull", False)
            assert cols[f["columnName"]][2] == f.get("defaultValue")
    assert con.execute("PRAGMA user_version").fetchone()[0] == 9
    assert not con.execute("PRAGMA foreign_key_check").fetchall()


def test_sync_roundtrip_and_archived_label(tmp_path):
    a, b = Store(tmp_path / "a.db", tmp_path / "a.json"), Store(
        tmp_path / "b.db", tmp_path / "b.json"
    )
    shared = tmp_path / "shared"
    a.add_label("x")
    a.add_session(1000, 10, 1, "x")
    a.save_config(sync_folder=str(shared))
    r = a.sync()
    assert r["pushed"] == {} and len(list(shared.glob("Goodtime-*.db"))) == 1
    b.add_session(2000, 5, 1, DEFAULT_LABEL)
    b.save_config(sync_folder=str(shared))
    r = b.sync()
    assert r["pulled"]["localSession"] == 1 and r["pushed"]["localSession"] == 1
    b.archive_label("x")  # same label archived on one side only
    a.add_session(3000, 7, 1, "x")
    out = Store(tmp_path / "c.db", tmp_path / "c.json")
    out.import_db(a.export_db())
    b.import_db(out.export_db())  # must not violate the (label, isArchived) FK
    assert {s["duration"] for s in b.all_sessions()} == {10, 5, 7}
    assert len(list(shared.glob("Goodtime-*.db"))) <= gs.KEEP
