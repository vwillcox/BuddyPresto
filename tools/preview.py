"""Render the buddy's screens on the Mac, without flashing anything.

    python3 tools/preview.py [--out build/preview.png]

Borrows the MacStatP project's Pillow-backed PicoGraphics shim and
its display face, so what comes out is what the *integrated* mode looks
like on the board. The UI, state and art modules are the real ones.

Point --status at the MacStatP checkout if it isn't the sibling
directory next to this one.
"""

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

from buddy import art, theme  # noqa: E402
from buddy.state import (ATTENTION, BUSY, CELEBRATE, DIZZY, HEART, IDLE,  # noqa: E402
                         JUGGLE, MUNCH, SLEEP, SULK, THINK, WAVE, BuddyState)
from buddy.store import Store  # noqa: E402
from buddy.typo import Type  # noqa: E402
from buddy.ui import ABOUT, HOME, LOG, STATS, UI  # noqa: E402


class Display:
    """PILDisplay plus the couple of calls the buddy makes that the
    dashboard never did."""

    def __init__(self, shim):
        self._shim = shim

    def __getattr__(self, name):
        return getattr(self._shim, name)

    def triangle(self, x0, y0, x1, y1, x2, y2):
        self._shim.polygon([(x0, y0), (x1, y1), (x2, y2)])


class FakeBridge:
    name = "CLAUDE PRESTO 3A7F"

    def __init__(self, up=True):
        self._up = up

    def connected(self):
        return self._up


class FakeXfer:
    active = False


class FakeApp:
    """Everything ui.UI reads, with the real state and store behind it."""

    def __init__(self, t=0.0, connected=True):
        self.t = t
        self.state = BuddyState(lambda: int(self.t * 1000))
        self.store = Store(os.path.join(HERE, "..", "build", "preview_state.json"))
        self.bridge = FakeBridge(connected)
        self.xfer = FakeXfer()

    def clock_s(self):
        return self.t

    def uptime_s(self):
        return 8412

    def prompt_active(self):
        return self.state.has_prompt()

    def reward_banner(self):
        return None

    def xfer_label(self):
        return "bufo"

    def event(self, name):
        pass


def scene(name, screen, snapshot, t=0.0, mood=None, connected=True, level=0):
    return {"name": name, "screen": screen, "snapshot": snapshot, "t": t,
            "mood": mood, "connected": connected, "level": level}


SCENES = [
    scene("idle", HOME, {"total": 1, "running": 0, "msg": "waiting on you",
                         "tokens_today": 31200}, t=2.4),
    scene("busy", HOME, {"total": 4, "running": 3, "msg": "yarn test",
                         "tokens_today": 184502}, t=1.1),
    scene("prompt", HOME, {"total": 2, "running": 1, "waiting": 1,
                           "msg": "approve: Bash",
                           "prompt": {"id": "req_abc123", "tool": "Bash",
                                      "hint": "rm -rf /tmp/foo"}}, t=0.62),
    scene("sleep", HOME, None, t=3.0, connected=False),
    scene("celebrate", HOME, {"total": 1, "running": 1, "msg": "level up"},
          t=0.46, mood=CELEBRATE),
    scene("log", LOG, {"total": 3, "running": 1, "msg": "git push",
                       "entries": ["10:42 git push",
                                   "10:41 yarn test --watch",
                                   "10:39 reading src/main.py",
                                   "10:38 editing device/ui.py",
                                   "10:36 grep for handle_touch",
                                   "10:35 npm install"]}),
    scene("stats", STATS, {"total": 1, "running": 0, "tokens_today": 31200}),
    scene("about", ABOUT, {"total": 1, "running": 0}, t=1.7),
    scene("level 24", HOME, {"total": 2, "running": 1, "msg": "with the mini",
                             "tokens_today": 61000}, t=3.1, level=24),
]

MOODS = (SLEEP, IDLE, BUSY, JUGGLE, ATTENTION, CELEBRATE, HEART,
         DIZZY, THINK, MUNCH, WAVE, SULK)


def render_scene(shim_factory, sc, font):
    shim = shim_factory()
    d = Display(shim)
    pens = theme.Pens(d)
    app = FakeApp(t=sc["t"], connected=sc["connected"])
    if sc.get("level"):
        app.store.data["tokens"] = sc["level"] * 50_000
    if sc["snapshot"]:
        app.state.apply_snapshot(sc["snapshot"])
    if sc["mood"]:
        app.state.flash(sc["mood"])
    ui = UI(d, pens, Type(d, font=font), *d.get_bounds())
    ui.screen = sc["screen"]
    ui.render(app)
    return shim.resolve()


def render_moods(shim_factory, font):
    """One strip with the buddy in every mood."""
    shim = shim_factory(w=200 * len(MOODS), h=240)
    d = Display(shim)
    pens = theme.Pens(d)
    pens.set(theme.BG)
    d.clear()
    typo = Type(d, font=font)
    step = 200
    for i, mood in enumerate(MOODS):
        cx = step // 2 + i * step
        art.draw(d, pens, mood, 0.4 + i * 0.37, cx, 110, 46, tier=3)
        pens.set(theme.MUTED)
        typo.text(mood, cx, 205, 14, align=1)
    return shim.resolve()


def _find_status():
    """The dashboard checkout, whatever its directory ended up called."""
    for name in ("MacStatP", "Status-Display"):
        path = os.path.join(HERE, "..", "..", name)
        if os.path.isdir(path):
            return path
    return os.path.join(HERE, "..", "..", "MacStatP")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(HERE, "..", "build", "preview.png"))
    ap.add_argument("--status", default=_find_status(),
                    help="MacStatP checkout (for pilshim and the font)")
    ap.add_argument("--scale", type=int, default=3)
    ap.add_argument("--plain", action="store_true",
                    help="bitmap8 text instead of the Presto Techno face")
    args = ap.parse_args()

    sys.path.insert(0, os.path.join(args.status, "host"))
    sys.path.insert(0, os.path.join(args.status, "device"))
    from PIL import Image
    from pilshim import PILDisplay

    font = None
    if not args.plain:
        # device/font.py is decorated with @micropython.native; under
        # CPython the decorator just has to hand the function back.
        import builtins

        class _MicroPythonShim:
            @staticmethod
            def native(fn):
                return fn

            @staticmethod
            def viper(fn):
                return fn

        builtins.micropython = _MicroPythonShim
        try:
            import font as font_module
            font = font_module
        except ImportError:
            print("no Presto Techno face found; falling back to blocks")

    def shim_factory(w=480, h=480):
        return PILDisplay(w=w, h=h, scale=args.scale)

    frames = [(sc["name"], render_scene(shim_factory, sc, font)) for sc in SCENES]
    strip = render_moods(shim_factory, font)

    cols = 4
    rows = (len(frames) + cols - 1) // cols
    pad, label = 12, 22
    sheet = Image.new("RGB", (max(cols * (480 + pad) + pad, strip.width + pad * 2),
                              rows * (480 + pad + label) + pad + strip.height + pad),
                      (18, 18, 22))
    for i, (name, img) in enumerate(frames):
        x = pad + (i % cols) * (480 + pad)
        y = pad + (i // cols) * (480 + pad + label)
        sheet.paste(img, (x, y))
    sheet.paste(strip, (pad, pad + rows * (480 + pad + label)))

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    sheet.save(args.out)
    print("wrote", args.out, "(%d scenes: %s)" % (len(frames),
                                                  ", ".join(n for n, _ in frames)))


if __name__ == "__main__":
    main()
