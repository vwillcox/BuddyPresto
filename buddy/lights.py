# The seven SK6812s behind the screen, driven from the pet's mood.

import math

from .config import NUM_LEDS
from .state import ATTENTION, BUSY, CELEBRATE, DIZZY, HEART, IDLE, SLEEP


class Lights:
    def __init__(self, presto, enabled=True):
        self._presto = presto
        self._enabled = enabled
        self._last = None
        self._presto.auto_ambient_leds(False)

    def enable(self, on):
        self._enabled = on
        if not on:
            self.off()

    def off(self):
        for i in range(NUM_LEDS):
            self._presto.set_led_rgb(i, 0, 0, 0)
        self._last = None

    def update(self, mood, t):
        """t is seconds since boot, as a float."""
        if not self._enabled:
            return
        frame = _FRAMES.get(mood, _idle)(t)
        # The LED writes are cheap but not free; skip identical frames.
        if frame == self._last:
            return
        self._last = frame
        for i, (r, g, b) in enumerate(frame):
            self._presto.set_led_rgb(i, r, g, b)


def _wave(t, period, low=0.0, high=1.0):
    phase = (math.sin(t * 2 * math.pi / period) + 1) / 2
    return low + (high - low) * phase


def _solid(r, g, b):
    return tuple([(int(r), int(g), int(b))] * NUM_LEDS)


def _sleep(t):
    v = _wave(t, 6.0, 0.04, 0.16)
    return _solid(30 * v, 20 * v, 70 * v)


def _idle(t):
    v = _wave(t, 8.0, 0.12, 0.28)
    return _solid(217 * v, 119 * v, 87 * v)


def _busy(t):
    # A comet running around the ring.
    head = (t * 2.2) % NUM_LEDS
    out = []
    for i in range(NUM_LEDS):
        d = min(abs(i - head), NUM_LEDS - abs(i - head))
        v = max(0.0, 1.0 - d / 2.5) * 0.55
        out.append((int(235 * v), int(150 * v), int(40 * v)))
    return tuple(out)


def _attention(t):
    v = _wave(t, 0.7, 0.15, 1.0)
    return _solid(230 * v, 45 * v, 35 * v)


def _celebrate(t):
    out = []
    for i in range(NUM_LEDS):
        hue = (t * 0.8 + i / NUM_LEDS) % 1.0
        out.append(_hsv(hue, 1.0, 0.7))
    return tuple(out)


def _heart(t):
    # Two quick beats then a rest, roughly heartbeat shaped.
    phase = t % 1.2
    v = 0.9 if phase < 0.12 else (0.7 if 0.24 < phase < 0.34 else 0.18)
    return _solid(235 * v, 70 * v, 120 * v)


def _dizzy(t):
    out = []
    for i in range(NUM_LEDS):
        v = 0.5 if int(t * 8 + i) % 2 else 0.05
        out.append((int(120 * v), int(210 * v), int(90 * v)))
    return tuple(out)


def _hsv(h, s, v):
    i = int(h * 6)
    f = h * 6 - i
    p, q, u = v * (1 - s), v * (1 - f * s), v * (1 - (1 - f) * s)
    r, g, b = [(v, u, p), (q, v, p), (p, v, u), (p, q, v), (u, p, v), (v, p, q)][i % 6]
    return int(r * 255), int(g * 255), int(b * 255)


_FRAMES = {
    SLEEP: _sleep,
    IDLE: _idle,
    BUSY: _busy,
    ATTENTION: _attention,
    CELEBRATE: _celebrate,
    HEART: _heart,
    DIZZY: _dizzy,
}
