"""Cost of the log panel on the real board.

    mpremote connect /dev/cu.usbmodem* run tools/bench_log.py

Stop the MacStatP LaunchAgent first — it holds the serial port.
Expects the buddy package deployed to /buddy on the board.
"""

import time

from presto import Presto

import font
from buddy.state import BuddyState
from buddy.store import Store
from buddy.theme import Pens
from buddy.typo import Type
from buddy.ui import LOG, UI

presto = Presto(full_res=True)
d = presto.display


class FakeBridge:
    name = "BENCH"

    def connected(self):
        return True


class FakeXfer:
    active = False


class App:
    def __init__(self):
        self.state = BuddyState(time.ticks_ms)
        self.store = Store("/bench_state.json")
        self.bridge = FakeBridge()
        self.xfer = FakeXfer()

    def clock_s(self):
        return time.ticks_ms() / 1000.0

    def uptime_s(self):
        return 1000

    def prompt_active(self):
        return False

    def xfer_label(self):
        return ""


app = App()
entries = ["10:4%d reading src/very/long/path/to/a/module_%d.py" % (i, i)
           for i in range(8)]
app.state.apply_snapshot({"total": 3, "running": 1, "msg": "yarn test",
                          "entries": entries})

ui = UI(d, Pens(d), Type(d, font=font), *d.get_bounds())
ui.screen = LOG

N = 10
ui.render(app)
presto.update()

t0 = time.ticks_ms()
for _ in range(N):
    ui.invalidate()
    ui.render(app)
    presto.update()
forced = time.ticks_diff(time.ticks_ms(), t0) / N

t0 = time.ticks_ms()
skipped = 0
for _ in range(N):
    if not ui.render(app):
        skipped += 1
idle = time.ticks_diff(time.ticks_ms(), t0) / N

typo = ui.t
size = ui.u(11)
width = ui.w - ui.u(32)


def naive(s):
    if typo.width(s, size) <= width:
        return s
    while s and typo.width(s + "...", size) > width:
        s = s[:-1]
    return s + "..."


t0 = time.ticks_ms()
for _ in range(N):
    for line in entries[:6]:
        naive(line)
old_fit = time.ticks_diff(time.ticks_ms(), t0) / N

t0 = time.ticks_ms()
for _ in range(N):
    for line in entries[:6]:
        typo.fit(line[:72], size, width)
new_fit = time.ticks_diff(time.ticks_ms(), t0) / N

print("RESULT redraw_forced_ms=%.1f idle_ms=%.2f skipped=%d/%d" %
      (forced, idle, skipped, N))
print("RESULT fit_naive_ms=%.1f fit_binary_ms=%.1f" % (old_fit, new_fit))
