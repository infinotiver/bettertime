"""Timer state machine mirroring Goodtime's TimerManager rules.

Gestures: tap=start/pause/resume, up=+1 min, left/right=skip (saves session, starts next), down=stop (saves session).
Sessions under 1 minute are not saved; duration = whole minutes (+10 s wiggle), focus excludes paused time.
"""

import threading, time

FOCUS, BREAK, LONG = "focus", "break", "long_break"
RESET, RUNNING, PAUSED = "reset", "running", "paused"
WIGGLE = 10_000
MIN = 60_000


class Engine:
    def __init__(self, store, clock=lambda: int(time.time() * 1000)):
        self.store, self.now, self.lock = store, clock, threading.RLock()
        self.streak = 0
        self.budget = 0  # count-up break budget (ms)
        self.finished_seq = 0  # increments when a countdown ends naturally (UI beeps)
        self._idle(FOCUS)

    # --- helpers -------------------------------------------------------
    def _idle(self, type_):
        self.type, self.state = type_, RESET
        self.start = self.end = self.paused_at = None
        self.paused_total = 0
        self.session_label = None
        self.began_countdown = None

    @property
    def profile(self):
        return self.store.profile_for(
            self.session_label or self.store.active_label_name()
        )

    def _planned(self, type_, p):
        return {
            FOCUS: p["workDuration"],
            BREAK: p["breakDuration"],
            LONG: p["longBreakDuration"],
        }[type_] * MIN

    def _count_up(self, p=None):
        return self.type == FOCUS and not (p or self.profile)["isCountdown"]

    def _elapsed(self, now):
        ref = self.paused_at if self.state == PAUSED else now
        if ref is None or self.start is None:
            return 0
        return (
            max(0, ref - self.start - (self.paused_total if self.type == FOCUS else 0))
            if self.type == FOCUS
            else max(0, ref - self.start)
        )

    def _live_budget(self, now, p):
        if self.type == FOCUS and self.state == RUNNING and not p["isCountdown"]:
            if self.start is None:
                return self.budget
            return (
                self.budget
                + (now - self.start - self.paused_total) / p["workBreakRatio"]
            )
        return self.budget

    def tick(self):
        """Record a countdown that has run out (called by every API request)."""
        with self.lock:
            self._tick(self.now())

    # --- queries -------------------------------------------------------
    def snapshot(self):
        with self.lock:
            now = self.now()
            self._tick(now)
            lab = self.store.active_label()
            if lab is None:
                raise RuntimeError("Default label missing")
            p = self.profile
            active = self.state != RESET
            count_up = self._count_up(p)
            if self.state == RESET:
                ms = 0 if count_up else self._planned(self.type, p)
            elif count_up:
                ms = self._elapsed(now)
            else:
                ref = self.paused_at if self.state == PAUSED else now
                ms = 0 if self.end is None or ref is None else max(0, self.end - ref)
            budget = self._live_budget(now, p)
            can_skip = p["isBreakEnabled"] and not (
                self.type == FOCUS and not p["isCountdown"] and budget < MIN
            )
            return {
                "state": self.state,
                "type": self.type,
                "ms": int(ms),
                "countUp": count_up,
                "canAddMinute": bool(p["isCountdown"]),
                "canSkip": bool(can_skip) and active,
                "canPause": bool(p["isCountdown"] or self.type == FOCUS),
                "countdown": bool(p["isCountdown"]),
                "streak": self.streak,
                "streakOf": (
                    p["sessionsBeforeLongBreak"] if p["isLongBreakEnabled"] else 0
                ),
                "label": {
                    "name": (self.session_label or lab["name"]),
                    "color": lab["colorIndex"],
                },
                "today": self.store.sessions_today(now / 1000),
                "finishedSeq": self.finished_seq,
                "budgetMs": int(budget) if not p["isCountdown"] else 0,
            }

    # --- transitions ---------------------------------------------------
    def _tick(self, now):
        if (
            self.state != RESET
            and self.began_countdown is not None
            and bool(self.profile["isCountdown"]) != self.began_countdown
        ):
            self._save(now)
            self._idle(FOCUS)
            return  # profile type changed: stop, as the app does
        if (
            self.state == RUNNING
            and self.end is not None
            and not self._count_up()
            and now >= self.end
        ):
            self._finish(self.end)

    def tap(self):
        with self.lock:
            now = self.now()
            self._tick(now)
            if self.state == RESET:
                self._begin(self.type, now)
            elif self.state == RUNNING:
                if self.profile["isCountdown"] or self.type == FOCUS:
                    self.state, self.paused_at = PAUSED, now
            else:
                if self.paused_at is None:
                    return
                gap = now - self.paused_at
                self.paused_total += gap
                if self.end is not None:
                    self.end += gap
                self.state, self.paused_at = RUNNING, None

    def add_minute(self):
        with self.lock:
            if (
                self.state == RESET
                or not self.profile["isCountdown"]
                or self.end is None
            ):
                return
            self.end += MIN

    def skip(self):
        with self.lock:
            now = self.now()
            self._tick(now)
            if not self.snapshot()["canSkip"]:
                return
            self._save(now)
            self._advance(now)

    def stop(self):
        with self.lock:
            now = self.now()
            self._tick(now)
            if self.state == RESET:
                return
            self._save(now)
            self._return_unused_budget(now)
            self._idle(FOCUS)

    # --- internals -----------------------------------------------------
    def _begin(self, type_, now):
        name = self.store.active_label_name()
        p = self.store.profile_for(name)
        self.session_label = name
        self.type, self.state, self.start, self.paused_at, self.paused_total = (
            type_,
            RUNNING,
            now,
            None,
            0,
        )
        self.began_countdown = bool(p["isCountdown"])
        if type_ == FOCUS and not p["isCountdown"]:
            self.end = None
        elif (
            type_ != FOCUS and not p["isCountdown"]
        ):  # count-up profile: break length = earned budget
            self.end, self.budget = now + int(self.budget), 0
        else:
            self.end = now + self._planned(type_, p)

    def _duration_min(self, end):
        ref = self.paused_at if self.state == PAUSED else end
        if ref is None or self.start is None:
            return 0
        total = ref - self.start - (self.paused_total if self.type == FOCUS else 0)
        return (total + WIGGLE) // MIN

    def _save(self, end):
        if self.state == PAUSED:
            end = self.paused_at
        mins = self._duration_min(end)
        if mins < 1:
            return
        interruptions = (self.paused_total // MIN) if self.type == FOCUS else 0
        self.store.add_session(
            end, mins, self.type == FOCUS, self.session_label, interruptions
        )

    def _accrue_budget(self, end, p):
        if self.type == FOCUS and not p["isCountdown"]:
            if self.start is not None:
                self.budget += (end - self.start - self.paused_total) / p[
                    "workBreakRatio"
                ]

    def _return_unused_budget(self, now):
        if (
            self.type != FOCUS
            and self.end is not None
            and not self.profile["isCountdown"]
        ):
            self.budget += max(0, self.end - now)

    def _next_type(self, p):
        if self.type != FOCUS or not p["isBreakEnabled"]:
            return FOCUS
        if not p["isCountdown"]:
            return BREAK
        if p["isLongBreakEnabled"] and self.streak >= p["sessionsBeforeLongBreak"]:
            return LONG
        return BREAK

    def _advance(self, now):
        p = self.profile
        was_focus = self.type == FOCUS
        self._accrue_budget(now, p)
        self._return_unused_budget(now)
        if was_focus and p["isCountdown"] and p["isLongBreakEnabled"]:
            self.streak += 1
        nxt = self._next_type(p)
        if nxt == LONG:
            self.streak = 0
        label = self.session_label
        self._idle(nxt)
        self.session_label = label
        self._begin(nxt, now)

    def _finish(self, end):
        """Countdown reached zero: save, queue the next phase (user taps to start it)."""
        p = self.profile
        self._save(end)
        if self.type == FOCUS and p["isLongBreakEnabled"]:
            self.streak += 1
        nxt = self._next_type(p)
        if nxt == LONG:
            self.streak = 0
        self._idle(nxt)
        self.finished_seq += 1
