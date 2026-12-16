"""Local HTTP server: JSON API + static UI. Bound to 127.0.0.1, token + Host checked."""

import json, mimetypes, secrets, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse
from lucide import lucide_icon
from .engine import Engine
from .notifications import notify
from .store import Store, StoreError, PALETTE, DEFAULT_LABEL, LIMITS

STATIC = Path(__file__).parent / "static"
APP_ICON = Path(__file__).parent.parent / "assets" / "bettertime_r.png"
ICON_NAMES = (
    "menu",
    "chevron-left",
    "hourglass",
    "infinity",
    "grip",
    "ellipsis-vertical",
    "check",
    "chevron-down",
    "info",
    "pencil",
    "trash",
    "navigation",
    "plus",
    "x",
    "chevron-right",
    "tag",
)
ICONS = {name: lucide_icon(name, stroke="currentColor") for name in ICON_NAMES}


class AppServer(ThreadingHTTPServer):
    token: str
    store: Store
    engine: Engine


def make_server(store=None, engine=None, port=0):
    store = store or Store()
    engine = engine or Engine(store, on_finish=lambda kind: _notify(store, kind))
    token = secrets.token_urlsafe(16)

    class H(BaseHTTPRequestHandler):
        server_version = "BettertimeDesktop"

        def log_message(self, format, *args):
            pass

        def _ok_host(self):
            host = self.headers.get("Host", "")
            return host.split(":")[0] in ("127.0.0.1", "localhost")

        def _send(self, code, body=b"", ctype="application/json"):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code=200):
            self._send(code, json.dumps(obj).encode())

        def _guard(self):
            if not self._ok_host():
                self._send(403, b'{"error":"bad host"}')
                return False
            return True

        def do_GET(self):
            if not self._guard():
                return
            u = urlparse(self.path)
            if not u.path.startswith("/api/"):
                if u.path == "/favicon.png":
                    f = APP_ICON
                else:
                    name = "index.html" if u.path in ("/", "") else u.path.lstrip("/")
                    f = (STATIC / name).resolve()
                    if STATIC.resolve() not in f.parents:
                        return self._send(404, b"not found", "text/plain")
                if not f.is_file():
                    return self._send(404, b"not found", "text/plain")
                name = f.name
                data = f.read_bytes()
                if name == "index.html":
                    icon_data = json.dumps(ICONS).replace("<", "\\u003c").encode()
                    data = data.replace(b"__TOKEN__", token.encode()).replace(
                        b"__ICON_DATA__", icon_data
                    )
                return self._send(
                    200,
                    data,
                    mimetypes.guess_type(f.name)[0] or "application/octet-stream",
                )
            if self.headers.get("X-Token") != token:
                return self._json({"error": "unauthorized"}, 401)
            self._route("GET", u.path, b"")

        def do_POST(self):
            if not self._guard():
                return
            if self.headers.get("X-Token") != token:
                return self._json({"error": "unauthorized"}, 401)
            n = int(self.headers.get("Content-Length") or 0)
            if n > 64 * 1024 * 1024:
                return self._json({"error": "too large"}, 413)
            self._route("POST", urlparse(self.path).path, self.rfile.read(n))

        def _route(self, method, path, body):
            try:
                with engine.lock:
                    engine.tick()
                    self._dispatch(method, path, body)
            except StoreError as e:
                self._json({"error": str(e)}, 400)
            except Exception as e:  # keep the UI alive; surface message
                self._json({"error": f"{type(e).__name__}: {e}"}, 500)

        def _dispatch(self, m, p, body):
            arg = lambda: json.loads(body or b"{}")
            if m == "GET":
                if p == "/api/state":
                    return self._json(engine.snapshot())
                if p == "/api/labels":
                    active = store.active_label()
                    if active is None:
                        raise StoreError("Default label missing")
                    return self._json(
                        {
                            "labels": store.labels(include_default=False),
                            "default": DEFAULT_LABEL,
                            "active": active["name"],
                            "palette": PALETTE,
                        }
                    )
                if p == "/api/labels/archived":
                    return self._json(
                        {"labels": store.labels(include_default=False, archived=True)}
                    )
                if p == "/api/profiles":
                    return self._json(
                        {
                            "profiles": store.timer_profiles(),
                            "default": store.default_profile(),
                            "limits": LIMITS,
                        }
                    )
                if p == "/api/sync":
                    return self._json({"folder": store.config.get("sync_folder", "")})
                if p == "/api/settings":
                    return self._json(
                        {
                            "nativeNotifications": store.native_notifications_enabled(),
                            "storage": store.storage_path(),
                        }
                    )
                return self._json({"error": "not found"}, 404)
            if p.startswith("/api/save/"):
                return self._json({"path": store.save_export(p.rsplit("/", 1)[1])})
            if p == "/api/tap":
                engine.tap()
                return self._json(engine.snapshot())
            if p == "/api/add":
                engine.add_minute()
                return self._json(engine.snapshot())
            if p == "/api/skip":
                engine.skip()
                return self._json(engine.snapshot())
            if p == "/api/stop":
                engine.stop()
                return self._json(engine.snapshot())
            if p == "/api/labels/get":
                return self._json(store.label_detail(arg()["name"]))
            if p == "/api/labels/duplicate":
                return self._json({"name": store.duplicate_label(arg()["name"])})
            if p == "/api/labels/unarchive":
                store.unarchive_label(arg()["name"])
                return self._json({})
            if p == "/api/profiles/create":
                return self._json({"name": store.create_profile(**arg())})
            if p == "/api/profiles/delete":
                store.delete_profile(arg()["name"])
                return self._json({})
            if p == "/api/profiles/save-default":
                store.save_default_profile(arg()["profile"])
                return self._json({})
            if p == "/api/labels/add":
                return self._json({"name": store.add_label(**arg())})
            if p == "/api/labels/update":
                return self._json({"name": store.update_label(**arg())})
            if p == "/api/labels/reorder":
                store.reorder(arg()["names"])
                return self._json({})
            if p == "/api/labels/archive":
                store.archive_label(arg()["name"])
                return self._json({})
            if p == "/api/labels/delete":
                store.delete_label(arg()["name"])
                return self._json({})
            if p == "/api/labels/select":
                if engine.state != "reset":
                    raise StoreError("Stop the timer to change the label")
                store.set_active_label(arg()["name"])
                return self._json(engine.snapshot())
            if p == "/api/import":
                return self._json({"added": store.import_db(body)})
            if p == "/api/sync/folder":
                store.save_config(sync_folder=arg()["folder"].strip())
                return self._json({})
            if p == "/api/settings/notifications":
                store.set_native_notifications(arg()["enabled"])
                return self._json(
                    {"nativeNotifications": store.native_notifications_enabled()}
                )
            if p == "/api/settings/storage":
                if engine.state != "reset":
                    raise StoreError("Stop the timer before changing storage")
                return self._json({"storage": store.relocate_storage(arg()["path"])})
            if p == "/api/sync":
                return self._json(store.sync())
            return self._json({"error": "not found"}, 404)

    srv = AppServer(("127.0.0.1", port), H)
    srv.token, srv.store, srv.engine = token, store, engine
    return srv


def _notify(store, kind):
    if store.native_notifications_enabled():
        notify(
            "Bettertime",
            "Focus session finished" if kind == "focus" else "Break finished",
        )


def serve_in_thread(srv):
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return t
