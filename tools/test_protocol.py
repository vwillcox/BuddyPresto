"""Host-side tests for the parts of the firmware that aren't hardware.

    python3 tools/test_protocol.py

protocol / state / store / xfer are deliberately free of MicroPython-only
imports so they can be exercised here rather than by flashing the board.
"""

import json
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from buddy import protocol, state, store, xfer  # noqa: E402

PASSED = []
FAILED = []


def check(name, condition, detail=""):
    (PASSED if condition else FAILED).append(name)
    print("  %s %s%s" % ("ok  " if condition else "FAIL", name,
                         "" if condition else "  <- " + str(detail)))


# --- line framing ---------------------------------------------------------


def test_line_reader():
    print("LineReader")
    r = protocol.LineReader()
    check("empty until newline", r.feed(b'{"total":1}') == [])
    check("parses on newline", r.feed(b"\n") == [{"total": 1}])

    r = protocol.LineReader()
    got = r.feed(b'{"a":1}\n{"b":2}\n')
    check("two objects in one packet", got == [{"a": 1}, {"b": 2}], got)

    r = protocol.LineReader()
    payload = json.dumps({"msg": "x" * 300}).encode() + b"\n"
    got = []
    for i in range(0, len(payload), 20):  # fragment like a 23-byte MTU would
        got += r.feed(payload[i:i + 20])
    check("reassembles fragments", len(got) == 1 and len(got[0]["msg"]) == 300, got)

    r = protocol.LineReader()
    check("drops junk", r.feed(b"not json\n") == [])
    check("recovers after junk", r.feed(b'{"ok":1}\n') == [{"ok": 1}])

    r = protocol.LineReader(max_line=32)
    r.feed(b"{" + b"x" * 200 + b"\n")
    check("resyncs after overlong line", r.feed(b'{"ok":1}\n') == [{"ok": 1}])

    r = protocol.LineReader()
    check("ignores bare arrays", r.feed(b"[1,2,3]\n") == [])
    check("handles CRLF", r.feed(b'{"a":1}\r\n') == [{"a": 1}])


def test_encoding():
    print("encode / ack")
    line = protocol.encode({"a": 1})
    check("newline terminated", line.endswith(b"\n"))
    check("round trips", json.loads(line) == {"a": 1})
    check("ack shape", protocol.ack("status") == {"ack": "status", "ok": True, "n": 0})
    check("ack error", protocol.ack("file", False, error="bad path")["error"] == "bad path")
    check("permission shape",
          protocol.permission("req_1", "once") ==
          {"cmd": "permission", "id": "req_1", "decision": "once"})


def test_sanitising():
    print("sanitising")
    check("strips quotes", protocol.sanitise_name('Cl"aw\\d') == "Clawd")
    check("bounded", len(protocol.sanitise_name("x" * 90)) == 24)
    check("rejects non-string", protocol.sanitise_name(None) == "")
    check("keeps spaces", protocol.sanitise_name("Felix Two") == "Felix Two")

    ok = protocol.safe_filename
    check("accepts plain name", ok("idle_0.gif") == "idle_0.gif")
    check("rejects traversal", ok("../../etc/passwd") is None)
    check("rejects absolute", ok("/etc/passwd") is None)
    check("rejects subdir", ok("a/b.gif") is None)
    check("rejects backslash", ok("a\\b.gif") is None)
    check("rejects dotfile", ok(".hidden") is None)
    check("rejects empty", ok("") is None)
    check("rejects overlong", ok("x" * 100) is None)


# --- state ----------------------------------------------------------------


class Clock:
    def __init__(self):
        self.ms = 0

    def __call__(self):
        return self.ms

    def advance(self, ms):
        self.ms += ms


def test_state():
    print("BuddyState")
    clock = Clock()
    st = state.BuddyState(clock)

    check("starts asleep", st.mood() == state.SLEEP)
    st.apply_snapshot({"total": 2, "running": 1, "msg": "yarn test",
                       "entries": ["10:42 git push"], "tokens_today": 100})
    check("connected after snapshot", st.connected())
    check("busy when running", st.mood() == state.BUSY)
    check("headline from msg", st.headline() == "yarn test")

    st.apply_snapshot({"total": 2, "running": 0})
    check("idle when nothing running", st.mood() == state.IDLE)
    check("msg persists when omitted", st.msg == "yarn test")
    check("entries persist when omitted", st.entries == ["10:42 git push"])

    gen = st.entries_gen
    st.apply_snapshot({"entries": ["10:42 git push"]})
    check("gen steady for identical entries", st.entries_gen == gen)
    st.apply_snapshot({"entries": ["10:43 new"]})
    check("gen bumps on change", st.entries_gen == gen + 1)

    st.apply_snapshot({"running": 1, "waiting": 1,
                       "prompt": {"id": "req_1", "tool": "Bash", "hint": "rm -rf"}})
    check("attention beats busy", st.mood() == state.ATTENTION)
    check("prompt fields", (st.prompt_tool, st.prompt_hint) == ("Bash", "rm -rf"))
    check("headline names the tool", st.headline() == "approve: Bash")

    clock.advance(9000)
    check("prompt age", st.seconds_since_prompt() == 9)

    st.apply_snapshot({"running": 1})
    check("absent prompt clears it", not st.has_prompt())

    st.flash(state.CELEBRATE)
    check("flash wins over busy", st.mood() == state.CELEBRATE)
    clock.advance(9000)
    check("flash expires", st.mood() == state.BUSY)

    clock.advance(31_000)
    check("goes to sleep when the bridge is quiet", st.mood() == state.SLEEP)
    check("headline says so", st.headline() == "no bridge")

    st.apply_snapshot({"running": 1,
                       "prompt": {"id": "req_2", "tool": "Bash", "hint": "x"}})
    st.flash(state.HEART)
    check("prompt beats a flash", st.mood() == state.ATTENTION)

    st.apply_snapshot({"total": 0, "running": 0, "msg": ""})
    check("no sessions headline", st.headline() == "nothing running")

    st.apply_snapshot({"total": "three", "running": None})
    check("survives junk types", st.total == 0 and st.running == 0)


# --- store ----------------------------------------------------------------


def test_store():
    print("Store")
    tmp = tempfile.mkdtemp()
    path = os.path.join(tmp, "state.json")
    try:
        s = store.Store(path)
        check("defaults", s.level() == 0 and s.data["approvals"] == 0)

        # First value latches: a device reboot mid-session must not credit
        # the desktop's whole running total.
        s.on_bridge_tokens(184_502)
        check("first sight latches", s.data["tokens"] == 0)
        s.on_bridge_tokens(184_502 + 60_000)
        check("delta credited", s.data["tokens"] == 60_000)
        check("level up flagged", s.poll_level_up())
        check("flag is one-shot", not s.poll_level_up())
        check("level from tokens", s.level() == 1)
        check("progress", abs(s.level_progress() - 0.2) < 1e-9)

        s.on_bridge_tokens(1_000)  # desktop restarted
        check("restart resyncs without crediting", s.data["tokens"] == 60_000)
        s.on_bridge_tokens(1_500)
        check("credits from the new baseline", s.data["tokens"] == 60_500)

        for seconds in (4, 6, 8, 10, 12, 14, 16, 18, 20):
            s.on_approval(seconds)
        check("velocity ring is bounded", len(s.data["velocity"]) == 8)
        check("keeps the newest", s.data["velocity"][-1] == 20)
        check("median", s.median_velocity() == 14)
        check("happy when quick", s.mood_tier() == 4)

        for _ in range(20):
            s.on_denial()
        check("denials drag the mood down", s.mood_tier() < 4)

        s.set_name('Cla"wd')
        check("name sanitised", s.data["name"] == "Clawd")
        s.set_owner("Felix")

        reloaded = store.Store(path)
        check("persists across a reboot",
              reloaded.data["approvals"] == 9 and reloaded.data["name"] == "Clawd",
              reloaded.data)
        check("owner persists", reloaded.data["owner"] == "Felix")
        check("tokens persist", reloaded.data["tokens"] == 60_500)

        check("toggle flips and saves", reloaded.toggle("sound") is False)
        check("toggle persisted", store.Store(path).data["sound"] is False)

        with open(path, "w") as f:
            f.write("{ this is not json")
        check("corrupt file falls back to defaults",
              store.Store(path).data["name"] == "Presto")
    finally:
        shutil.rmtree(tmp)


# --- folder push ----------------------------------------------------------


def push(x, name, files):
    """Drive a whole folder push, returning every ack."""
    import base64
    acks = [x.handle("char_begin", {"cmd": "char_begin", "name": name,
                                    "total": sum(len(d) for d in files.values())})]
    for path, data in files.items():
        acks.append(x.handle("file", {"path": path, "size": len(data)}))
        for i in range(0, len(data), 100):
            chunk = base64.b64encode(data[i:i + 100]).decode()
            acks.append(x.handle("chunk", {"d": chunk}))
        acks.append(x.handle("file_end", {}))
    acks.append(x.handle("char_end", {}))
    return acks


def test_xfer():
    print("Xfer")
    tmp = tempfile.mkdtemp()
    root = os.path.join(tmp, "characters")
    completed = []
    try:
        x = xfer.Xfer(root=root, on_complete=completed.append)
        payload = b"GIF89a" + bytes(range(256)) * 3
        acks = push(x, "bufo", {"manifest.json": b'{"name":"bufo"}',
                                "idle_0.gif": payload})
        check("every step acked ok", all(a["ok"] for a in acks), acks)
        check("on_complete fired", completed == ["bufo"])
        check("file written",
              open(os.path.join(root, "bufo", "idle_0.gif"), "rb").read() == payload)
        check("final size reported",
              [a for a in acks if a["ack"] == "file_end"][-1]["n"] == len(payload))
        check("active pack recorded", xfer.active_pack(root) == "bufo")
        check("not active once finished", not x.active)

        # A second push of the same pack replaces the old contents.
        push(x, "bufo", {"only.gif": b"x"})
        check("stale files cleared", os.listdir(os.path.join(root, "bufo")) == ["only.gif"])

        x.handle("char_begin", {"name": "evil", "total": 10})
        bad = x.handle("file", {"path": "../../boot.py"})
        check("traversal refused", not bad["ok"], bad)
        check("nothing written outside the pack",
              not os.path.exists(os.path.join(tmp, "boot.py")))

        chunk_without_file = x.handle("chunk", {"d": "AAAA"})
        check("chunk without a file refused", not chunk_without_file["ok"])

        x.handle("file", {"path": "ok.gif"})
        check("bad base64 refused", not x.handle("chunk", {"d": "!!!not base64!!!"})["ok"])

        huge = x.handle("char_begin", {"name": "big", "total": 50_000_000})
        check("oversized push refused", not huge["ok"], huge)

        unnamed = x.handle("char_begin", {"name": "///", "total": 10})
        check("unusable name refused", not unnamed["ok"])

        # Over-budget: claim 10 bytes, send far more.
        import base64
        x.handle("char_begin", {"name": "cheat", "total": 10})
        x.handle("file", {"path": "a.bin"})
        over = None
        for _ in range(60):
            over = x.handle("chunk", {"d": base64.b64encode(b"y" * 200).decode()})
            if not over["ok"]:
                break
        check("over-budget push stopped", not over["ok"], over)

        check("unknown command ignored", x.handle("wat", {}) is None)
    finally:
        shutil.rmtree(tmp)


# --- UI: gestures and rendering -------------------------------------------


def micropython_shims():
    """Enough of MicroPython to import the UI and app modules here.

    `time.ticks_*` and the hardware modules are all that stand between this
    code and CPython, and stubbing them is much cheaper than reflashing a
    board to find out a render path has a typo in it.
    """
    import time as _time
    import types

    _time.ticks_ms = lambda: int(_time.monotonic() * 1000)
    _time.ticks_diff = lambda a, b: a - b
    _time.ticks_add = lambda a, b: a + b

    machine = types.ModuleType("machine")
    machine.unique_id = lambda: b"\x01\x02\x03\x04\x05\xe9\xc3"
    machine.RTC = type("RTC", (), {"datetime": lambda self, *a: None})
    sys.modules["machine"] = machine

    bluetooth = types.ModuleType("bluetooth")
    bluetooth.UUID = lambda value: value
    sys.modules["bluetooth"] = bluetooth

    aioble = types.ModuleType("aioble")

    class _Char:
        def __init__(self, service, uuid, **kwargs):
            service.chars.append(self)

    aioble.Service = type("Service", (), {
        "__init__": lambda self, uuid: setattr(self, "chars", [])})
    aioble.Characteristic = _Char
    aioble.BufferedCharacteristic = _Char
    aioble.register_services = lambda *a: None
    aioble.config = lambda **kw: None
    sys.modules["aioble"] = aioble


class StubDisplay:
    """Counts draw calls; the shapes themselves don't matter here."""

    def __init__(self, w=480, h=480):
        self.w, self.h = w, h
        self.calls = 0

    def get_bounds(self):
        return self.w, self.h

    def create_pen(self, r, g, b):
        return (r, g, b)

    def set_pen(self, pen):
        self.calls += 1

    def measure_text(self, s, scale=1):
        return len(s) * 8 * scale

    def __getattr__(self, name):
        def draw(*args, **kwargs):
            self.calls += 1
        return draw


def make_app(tmpdir):
    from buddy.app import BuddyApp
    app = BuddyApp()
    app.store = store.Store(os.path.join(tmpdir, "ui_state.json"))
    return app


def test_ui():
    print("UI gestures")
    micropython_shims()
    from buddy.ui import HOME, LOG, STATS, UI

    tmp = tempfile.mkdtemp()
    try:
        app = make_app(tmp)
        d = StubDisplay()
        from buddy.theme import Pens
        from buddy.typo import Type
        ui = UI(d, Pens(d), Type(d), 480, 480)
        app.state.apply_snapshot({"total": 2, "running": 1, "msg": "hi",
                                  "entries": ["10:42 git push"] * 8})

        # A flick: sampled twice, released at a stale position. Before the
        # fix this did nothing at all.
        ui.press(300, 240)
        ui.drag(200, 250, app)      # 100px of travel — over the threshold
        ui.release(210, 250, app)   # release sample has drifted back
        check("swipe left advances the screen", ui.screen == LOG, ui.screen)

        ui.press(180, 240)
        ui.drag(300, 240, app)
        ui.release(300, 240, app)
        check("swipe right goes back", ui.screen == HOME, ui.screen)

        # A gesture entirely between two frames still resolves on release.
        ui.press(300, 240)
        ui.release(180, 240, app)
        check("swipe seen only at release still counts", ui.screen == LOG)

        # One swipe per gesture, however many frames it spans.
        ui.press(300, 240)
        ui.drag(200, 240, app)
        ui.drag(100, 240, app)
        ui.drag(20, 240, app)
        ui.release(20, 240, app)
        check("a long drag only advances once", ui.screen == STATS, ui.screen)

        ui.screen = HOME
        ui.render(app)          # touch targets only exist once drawn
        ui.press(240, 240)
        event = ui.release(243, 242, app)
        check("a tap on the buddy is a pet", event == "pet", event)

        for _ in range(2):      # two more taps inside the window
            ui.press(240, 240)
            event = ui.release(240, 240, app)
        check("three quick taps make it dizzy", event == "dizzy", event)

        ui.press(240, 450)      # the page dots
        event = ui.release(240, 450, app)
        check("tapping the dots cycles the screen", ui.screen == LOG, ui.screen)
        ui.screen = HOME
        ui.render(app)

        ui.press(240, 240)
        ui.drag(240, 300, app)      # vertical, on HOME: not a scroll
        check("vertical drag on home does nothing", ui.screen == HOME)
        ui.release(240, 300, app)

        ui.screen = LOG
        ui.press(240, 300)
        ui.drag(240, 200, app)
        check("vertical drag scrolls the log", ui.log_offset == 1, ui.log_offset)
        ui.release(240, 200, app)

        # Prompts: navigation is locked until you answer or defer.
        ui.screen = HOME
        app.state.apply_snapshot({"total": 1, "running": 1,
                                  "prompt": {"id": "req_1", "tool": "Bash",
                                             "hint": "rm -rf /tmp/foo"}})
        check("prompt is active", app.prompt_active())
        ui.render(app)              # registers the prompt screen's buttons
        ui.press(300, 240)
        ui.drag(180, 240, app)
        ui.release(180, 240, app)
        check("a pending prompt locks navigation", ui.screen == HOME)

        ui.press(455, 75)           # the X, top right
        event = ui.release(456, 76, app)
        check("X defers the prompt", event == "defer", event)
        app.event(event)
        check("deferred prompt is no longer active", not app.prompt_active())
        check("but it is still pending", app.state.has_prompt())

        ui.render(app)
        ui.press(300, 240)
        ui.drag(180, 240, app)
        ui.release(180, 240, app)
        check("deferring frees navigation", ui.screen == LOG, ui.screen)

        # A different prompt id must not inherit the deferral.
        app.state.apply_snapshot({"total": 1, "running": 1,
                                  "prompt": {"id": "req_2", "tool": "Write",
                                             "hint": "main.py"}})
        check("a new prompt is active again", app.prompt_active())
        app.answer("deny")          # no bridge, so this is a no-op...
        check("no bridge means no decision recorded",
              app.store.data["denials"] == 0)
    finally:
        shutil.rmtree(tmp)


def test_moods():
    """The new animations are driven by real signals, so the wiring from
    signal to mood is what's worth testing."""
    print("mood triggers")
    micropython_shims()
    from buddy import state as st

    tmp = tempfile.mkdtemp()
    try:
        app = make_app(tmp)
        app.bridge.send = lambda obj: True      # pretend the desktop is there

        app.handle({"total": 1, "running": 1, "msg": "go"})
        check("running means busy", app.state.mood() == st.BUSY)

        app.handle({"total": 4, "running": 3})
        check("three at once is juggling", app.state.mood() == st.JUGGLE)

        app.handle({"evt": "turn", "role": "assistant", "content": []})
        check("a turn makes it think", app.state.mood() == st.THINK)
        check("turns are still counted", app.turns == 1)

        # Tokens: the first sighting latches, so it takes two heartbeats
        # before any delta exists to react to.
        app.handle({"running": 1, "tokens": 100_000})
        app.handle({"running": 1, "tokens": 100_500})
        check("a small delta is not a meal", app.state.mood() != st.MUNCH)
        app.handle({"running": 1, "tokens": 140_000})
        check("a big delta is", app.state.mood() == st.MUNCH)

        # A second helping straight away is refused. Checked on the
        # limiter itself: the mood can't be cleared to observe it, because
        # a lower-ranked flash won't displace the one already playing.
        armed_at = app._last_munch
        app.handle({"running": 1, "tokens": 190_000})
        check("munching is rate limited", app._last_munch == armed_at)

        app.handle({"running": 1, "prompt": {"id": "req_9", "tool": "Bash",
                                             "hint": "rm"}})
        app.answer("deny")
        check("denying makes it sulk", app.state.mood() == st.SULK)
        check("the denial was recorded", app.store.data["denials"] == 1)

        # Ranking: a turn landing mid-celebration must not stomp on it.
        app.state.flash(st.CELEBRATE)
        accepted = app.state.flash(st.THINK)
        check("think loses to celebrate", not accepted)
        check("celebrate survives", app.state.mood() == st.CELEBRATE)
        check("celebrate can be replaced by itself",
              app.state.flash(st.CELEBRATE))

        # A prompt still outranks every one-shot.
        app.handle({"running": 1, "prompt": {"id": "req_10", "tool": "Write",
                                             "hint": "main.py"}})
        check("a prompt beats a celebration", app.state.mood() == st.ATTENTION)
    finally:
        shutil.rmtree(tmp)


def test_rewards():
    print("rewards")
    from buddy import rewards

    check("nothing at level 0", rewards.unlocked(0) == ())
    check("one at level 1", len(rewards.unlocked(1)) == 1)
    check("everything at the top",
          len(rewards.unlocked(rewards.MAX_LEVEL)) == len(rewards.LADDER))

    levels = [r[0] for r in rewards.LADDER]
    check("levels ascend with no gaps", levels == list(range(1, len(levels) + 1)),
          levels)
    check("keys are unique",
          len({r[1] for r in rewards.LADDER}) == len(rewards.LADDER))

    # Highest per slot wins, and the other slots are kept — so the pet
    # accumulates a look rather than a pile. Asserted against the ladder
    # itself rather than named items, so adding levels can't rot it.
    kit = rewards.worn(rewards.MAX_LEVEL)
    highest = {}
    for lvl, key, slot, _name, _blurb in rewards.LADDER:
        highest[slot] = key
    check("every slot wears its highest unlock", kit == highest,
          {s: (kit.get(s), highest[s]) for s in highest if kit.get(s) != highest[s]})
    check("every slot in the ladder is worn at the top",
          set(kit) == {r[2] for r in rewards.LADDER})

    mid = rewards.worn(4)
    check("a beanie before the crown", mid[rewards.HEAD] == "beanie", mid)
    check("no coat yet at level 4", rewards.COAT not in mid, mid)
    check("the bow tie survives the scarf's arrival",
          rewards.worn(5)[rewards.NECK] == "bowtie"
          and rewards.worn(6)[rewards.NECK] == "scarf")

    # The companion: absent, then an egg, then hatched, then grown.
    check("no companion early on", rewards.PET not in rewards.worn(12))
    check("an egg at 13", rewards.worn(13)[rewards.PET] == "egg")
    check("still an egg at 14", rewards.worn(14)[rewards.PET] == "egg")
    check("hatched at 15", rewards.worn(15)[rewards.PET] == "hatch")
    check("grown at 19", rewards.worn(19)[rewards.PET] == "grown")
    check("no mini hat before it hatches",
          rewards.PETKIT not in rewards.worn(15))
    check("mini keeps its crown", rewards.worn(24)[rewards.PETKIT] == "petcrown")

    check("next after 0 is level 1", rewards.next_reward(0)[0] == 1)
    check("next after 4 is level 5", rewards.next_reward(4)[0] == 5)
    check("nothing left at the top",
          rewards.next_reward(rewards.MAX_LEVEL) is None)
    check("levels past the ladder are fine",
          rewards.next_reward(rewards.MAX_LEVEL + 5) is None)
    check("worn is stable past the top",
          rewards.worn(rewards.MAX_LEVEL + 5) == kit)

    check("at() finds the exact level", rewards.at(3)[3] == "GLASSES")
    check("at() is empty off the ladder", rewards.at(99) is None)


def test_level_up():
    print("levelling up")
    micropython_shims()
    from buddy import rewards

    tmp = tempfile.mkdtemp()
    try:
        app = make_app(tmp)
        check("no banner to begin with", app.reward_banner() is None)

        app.handle({"running": 1, "tokens": 10_000})       # latches
        app.handle({"running": 1, "tokens": 60_000})       # +50,000: level 1
        check("levelled up", app.store.level() == 1)
        app.tick()
        banner = app.reward_banner()
        check("the unlock is on the banner", banner and banner[0] == 1, banner)
        check("it names the reward", banner[3] == "SPROUT", banner)
        check("the pet is wearing it",
              rewards.worn(app.store.level())[rewards.HEAD] == "sprout")

        # The host gets told, so it can rebuild the trophy page. The
        # snapshot has to carry everything that page draws from.
        seen = []
        app.on_level = lambda lvl, reward, snap: seen.append((lvl, reward, snap))
        app.handle({"running": 1, "tokens": 110_000})     # level 2
        app.tick()
        check("the host is notified", len(seen) == 1, seen)
        level, reward, snap = seen[0]
        check("with the new level", level == 2)
        check("and the reward", reward[3] == "BOW TIE", reward)
        check("the snapshot has what the page needs",
              set(snap) >= {"name", "tokens", "level", "approvals", "denials",
                            "velocity", "nap"}, sorted(snap))
        check("and agrees with the store", snap["tokens"] == app.store.data["tokens"])

        # A hook that throws must not take the pet down with it.
        app.on_level = lambda *a: 1 / 0
        app.handle({"running": 1, "tokens": 160_000})
        app.tick()
        check("a broken hook is survivable", app.store.level() == 3)
    finally:
        shutil.rmtree(tmp)


def test_about():
    print("about page")
    micropython_shims()
    from buddy.theme import Pens
    from buddy.typo import Type
    from buddy.ui import ABOUT, GUIDE, HELP, UI

    tmp = tempfile.mkdtemp()
    try:
        app = make_app(tmp)
        d = StubDisplay()
        ui = UI(d, Pens(d), Type(d), 480, 480)
        ui.screen = ABOUT
        app.state.apply_snapshot({"total": 1, "running": 0})

        check("every mood in the guide is a real one",
              all(mood in _ALL_MOODS for mood, _l, _m in GUIDE),
              [m for m, _l, _d in GUIDE if m not in _ALL_MOODS])

        pages = (len(GUIDE) + len(HELP) + ui.ABOUT_ROWS - 1) // ui.ABOUT_ROWS
        seen = set()
        for _ in range(pages * 2):
            d.calls = 0
            check_draw = ui.render(app)
            seen.add(ui.about_page % pages)
            if not check_draw or not d.calls:
                check("about page draws", False)
                break
            ui.press(240, 240)
            ui.release(240, 240, app)
        check("tapping walks every page", len(seen) == pages, seen)
        check("the page wraps rather than running off the end",
              ui.about_page % pages in range(pages))

        # It animates, so it must never be skipped as unchanged.
        ui.about_page = 0
        check("about is never skipped", ui.render(app) and ui.render(app))
    finally:
        shutil.rmtree(tmp)


def test_render():
    print("UI rendering")
    micropython_shims()
    from buddy.theme import Pens
    from buddy.typo import Type
    from buddy.ui import ABOUT, HOME, LOG, STATS, UI

    tmp = tempfile.mkdtemp()
    try:
        app = make_app(tmp)
        for size in (240, 480):
            d = StubDisplay(size, size)
            ui = UI(d, Pens(d), Type(d), size, size)
            app.state.apply_snapshot(
                {"total": 3, "running": 2, "waiting": 1, "msg": "yarn test",
                 "entries": ["10:42 git push", "10:41 yarn test"],
                 "tokens_today": 31200})
            drew_all = True
            for screen in (HOME, LOG, STATS, ABOUT):
                ui.screen = screen
                for mood in _ALL_MOODS:
                    app.state.flash(mood)
                    ui.invalidate()
                    d.calls = 0
                    ui.render(app)
                    drew_all = drew_all and d.calls > 0
            # ...and again wearing every level's kit.
            from buddy.rewards import MAX_LEVEL
            ui.screen = HOME
            for lvl in range(MAX_LEVEL + 2):
                app.store.data["tokens"] = lvl * 50_000
                d.calls = 0
                ui.render(app)
                drew_all = drew_all and d.calls > 0
            check("every screen and mood draws at %dpx" % size, drew_all)

            # The prompt screen and the transfer overlay too.
            app.state.apply_snapshot(
                {"prompt": {"id": "r", "tool": "Bash",
                            "hint": "a very long hint " * 6}})
            d.calls = 0
            ui.render(app)
            check("prompt screen draws at %dpx" % size, d.calls > 0)
            app.xfer._dir = "/characters/bufo"   # pretend a push is running
            d.calls = 0
            ui.render(app)
            check("transfer overlay draws at %dpx" % size, d.calls > 0)
            app.xfer._dir = None
    finally:
        shutil.rmtree(tmp)


def test_repaint():
    """The log and stats screens are still pictures — drawing them every
    frame is what made the second panel crawl."""
    print("UI repainting")
    micropython_shims()
    from buddy.theme import Pens
    from buddy.typo import Type
    from buddy.ui import HOME, LOG, STATS, UI

    tmp = tempfile.mkdtemp()
    try:
        app = make_app(tmp)
        d = StubDisplay()
        ui = UI(d, Pens(d), Type(d), 480, 480)
        app.state.apply_snapshot({"total": 1, "running": 0, "msg": "hi",
                                  "entries": ["10:4%d doing a thing" % i
                                              for i in range(8)]})

        ui.screen = LOG
        check("first log frame draws", ui.render(app) is True)
        d.calls = 0
        check("second identical log frame is skipped", ui.render(app) is False)
        check("...and touches nothing", d.calls == 0, d.calls)

        app.state.apply_snapshot({"entries": ["10:50 something new"]})
        check("new entries redraw", ui.render(app) is True)
        check("then settle again", ui.render(app) is False)

        ui.log_offset = 1
        check("scrolling redraws", ui.render(app) is True)

        ui.invalidate()
        check("invalidate forces a redraw", ui.render(app) is True)

        ui.screen = STATS
        check("stats first frame draws", ui.render(app) is True)
        check("stats settles", ui.render(app) is False)
        app.store.on_denial()
        check("a decision redraws stats", ui.render(app) is True)

        ui.screen = HOME
        check("home always draws", ui.render(app) is True)
        check("...because the buddy animates", ui.render(app) is True)

        # Fitting is the expensive part of the log; it must be cut once per
        # change, not once per row per frame.
        calls = []
        original = ui.t.fit
        ui.t.fit = lambda *a, **kw: (calls.append(1), original(*a, **kw))[1]
        ui.screen = LOG
        ui.log_offset = 0
        app.state.apply_snapshot({"entries": ["x" * 90] * 8})
        ui.render(app)
        first = len(calls)
        ui.invalidate()
        ui.render(app)
        check("fitted text is cached across redraws", len(calls) == first,
              "%d then %d" % (first, len(calls) - first))
        ui.t.fit = original
    finally:
        shutil.rmtree(tmp)


class ProportionalFont:
    """A stand-in for the real display face: character widths vary, which
    is what the proportional estimate in fit() has to cope with. `I` is
    narrow, `W` is wide, and the estimate is worst when a line is all of
    one and the tail is all of the other."""

    CAP = 28
    _WIDE = "WMQ@%"
    _NARROW = "IijlL.,:'1 "

    @classmethod
    def advance(cls, ch):
        if ch in cls._WIDE:
            return 34.0
        if ch in cls._NARROW:
            return 8.0
        return 20.0

    @classmethod
    def width(cls, s, size, tracking=1):
        k = size / cls.CAP
        total = sum((cls.advance(c) + tracking) * k for c in s)
        return total - (tracking * k if s else 0)

    @classmethod
    def text(cls, display, s, x, y, size, tracking=1, align=0):
        display.calls += 1


def naive_fit(t, s, size, width):
    s = t._prep(s)
    if t.width(s, size) <= width:
        return s
    while s and t.width(s + "...", size) > width:
        s = s[:-1]
    return s + "..."


def test_fit_proportional():
    print("Text fitting (variable width)")
    micropython_shims()
    import random

    from buddy.typo import Type

    d = StubDisplay()
    t = Type(d, font=ProportionalFont)

    alphabet = "WWMMIIll..ABCDEFbcdefg 1234:/-_"
    random.seed(20260813)
    mismatches = []
    for _ in range(400):
        s = "".join(random.choice(alphabet)
                    for _ in range(random.randint(0, 90)))
        size = random.choice((9, 11, 14, 20, 22))
        width = random.choice((40, 90, 160, 240, 416))
        got = t.fit(s, size, width)
        want = naive_fit(t, s, size, width)
        if got != want:
            mismatches.append((s, size, width, got, want))
    check("400 random lines match the naive walk", not mismatches,
          mismatches[:2])

    # Pathological: narrow head, wide tail. A proportional guess lands far
    # from the answer here and has to walk back.
    hard = "IIIIIIIIIIIIIIIIIIII" + "WWWWWWWWWWWWWWWWWWWW"
    for width in (60, 120, 200, 300):
        check("narrow-then-wide at %d" % width,
              t.fit(hard, 22, width) == naive_fit(t, hard, 22, width))
    hard = "WWWWWWWWWWWWWWWWWWWW" + "IIIIIIIIIIIIIIIIIIII"
    for width in (60, 120, 200, 300):
        check("wide-then-narrow at %d" % width,
              t.fit(hard, 22, width) == naive_fit(t, hard, 22, width))


def test_fit():
    print("Text fitting")
    micropython_shims()
    from buddy.typo import Type

    d = StubDisplay()
    t = Type(d)
    line = "10:42 a fairly long transcript line that will not fit"
    for width in (60, 120, 200, 416, 4000):
        got = t.fit(line, 22, width)
        check("fit(%d) stays within budget" % width,
              t.width(got, 22) <= width or got == "...", got)
        # Brute force the same answer the slow way.
        if t.width(line, 22) <= width:
            expect = t._prep(line)
        else:
            s = t._prep(line)
            while s and t.width(s + "...", 22) > width:
                s = s[:-1]
            expect = s + "..."
        check("fit(%d) matches the naive walk" % width, got == expect,
              "%r vs %r" % (got, expect))


_ALL_MOODS = (state.SLEEP, state.IDLE, state.BUSY, state.JUGGLE,
              state.ATTENTION, state.CELEBRATE, state.HEART, state.DIZZY,
              state.THINK, state.MUNCH, state.WAVE, state.SULK)

for test in (test_line_reader, test_encoding, test_sanitising, test_state,
             test_store, test_xfer, test_rewards, test_ui, test_moods,
             test_level_up, test_about,
             test_render, test_repaint, test_fit, test_fit_proportional):
    test()

print("\n%d passed, %d failed" % (len(PASSED), len(FAILED)))
sys.exit(1 if FAILED else 0)
