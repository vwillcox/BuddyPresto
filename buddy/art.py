# The buddy itself: drawn with PicoGraphics primitives rather than shipped
# as sprites, so it scales to whatever resolution the host app is running
# and costs nothing in flash.
#
# Every state gets its own posture, eyes and props; the animation is driven
# by `t` (seconds since boot, float) so callers stay stateless.

import math

from . import theme
from .state import ATTENTION, BUSY, CELEBRATE, DIZZY, HEART, IDLE, SLEEP


def draw(d, pens, mood, t, cx, cy, r, tier=2):
    """Draw the buddy centred on (cx, cy) with body radius r."""
    bob, tilt, squash = _posture(mood, t)
    by = cy + int(bob * r)
    bx = cx + int(tilt * r)
    body_r = int(r * (1.0 - squash * 0.12))

    _shadow(d, pens, cx, cy + int(r * 1.35), r, bob)

    if mood == BUSY:
        _spinner(d, pens, cx, by, int(r * 1.5), t)
    if mood == CELEBRATE:
        _sparkles(d, pens, cx, by, r, t)
    if mood == DIZZY:
        _orbit_stars(d, pens, bx, by - int(r * 1.2), r, t)

    _antennae(d, pens, bx, by, body_r, mood, t)
    _body(d, pens, bx, by, body_r, mood)
    _face(d, pens, bx, by, body_r, mood, t, tier)

    if mood == ATTENTION:
        _bang(d, pens, bx, by - int(r * 1.65), r)
    elif mood == HEART:
        _heart(d, pens, bx, by - int(r * 1.5) - int(math.sin(t * 3) * r * 0.08),
               int(r * 0.42), theme.PINK)


# --- posture --------------------------------------------------------------


def _posture(mood, t):
    """(vertical bob, horizontal tilt, squash) as fractions of the radius."""
    if mood == SLEEP:
        return math.sin(t * 0.9) * 0.06, 0.0, 0.0
    if mood == IDLE:
        return math.sin(t * 1.8) * 0.05, 0.0, 0.0
    if mood == BUSY:
        return math.sin(t * 5.0) * 0.07, 0.0, abs(math.sin(t * 5.0)) * 0.4
    if mood == ATTENTION:
        return -abs(math.sin(t * 6.5)) * 0.22, math.sin(t * 13.0) * 0.05, 0.5
    if mood == CELEBRATE:
        return -abs(math.sin(t * 3.4)) * 0.45, 0.0, 0.6
    if mood == HEART:
        return math.sin(t * 3.2) * 0.09, 0.0, 0.2
    if mood == DIZZY:
        return math.sin(t * 4.0) * 0.05, math.sin(t * 2.6) * 0.16, 0.0
    return 0.0, 0.0, 0.0


# --- parts ----------------------------------------------------------------


def _shadow(d, pens, cx, cy, r, bob):
    # Shrinks as the buddy rises, which is what sells the jump.
    scale = 1.0 - min(0.45, abs(bob) * 1.2)
    rx = int(r * 0.85 * scale)
    ry = max(2, int(r * 0.16 * scale))
    pens.set(theme.mix(theme.BG, theme.BORDER, 0.55))
    _ellipse(d, cx, cy, rx, ry)


def _body(d, pens, cx, cy, r, mood):
    base = theme.CORAL_DARK if mood == SLEEP else theme.CORAL
    pens.set(base)
    _blob(d, cx, cy, r)
    # A soft highlight up and to the left gives it some volume.
    pens.set(theme.mix(base, theme.CREAM, 0.22))
    d.circle(int(cx - r * 0.34), int(cy - r * 0.38), max(2, int(r * 0.26)))


def _blob(d, cx, cy, r):
    """An egg: a circle with a slightly heavier, rounder bottom."""
    d.circle(int(cx), int(cy), int(r))
    lower = int(r * 0.34)
    d.rectangle(int(cx - r), int(cy), int(r * 2), lower)
    d.circle(int(cx), int(cy + lower), int(r))


def _antennae(d, pens, cx, cy, r, mood, t):
    sway = math.sin(t * (4.0 if mood in (BUSY, ATTENTION) else 1.4)) * r * 0.14
    pens.set(theme.CORAL_DARK if mood == SLEEP else theme.CORAL)
    for side in (-1, 1):
        x0 = int(cx + side * r * 0.42)
        y0 = int(cy - r * 0.82)
        x1 = int(x0 + side * r * 0.30 + sway)
        y1 = int(cy - r * 1.42)
        d.line(x0, y0, x1, y1)
        d.line(x0 + side, y0, x1 + side, y1)  # 2px stroke
        d.circle(x1, y1, max(2, int(r * 0.11)))


def _face(d, pens, cx, cy, r, mood, t, tier):
    eye_dx = int(r * 0.36)
    eye_y = int(cy - r * 0.06)
    eye_r = max(3, int(r * 0.20))

    if mood in (SLEEP, HEART) or _blinking(mood, t):
        _closed_eyes(d, pens, cx, eye_y, eye_dx, eye_r, happy=(mood == HEART))
    elif mood == DIZZY:
        for side in (-1, 1):
            _cross(d, pens, cx + side * eye_dx, eye_y, eye_r)
    else:
        wide = 1.35 if mood == ATTENTION else 1.0
        look_x, look_y = _gaze(mood, t)
        for side in (-1, 1):
            ex = int(cx + side * eye_dx)
            pens.set(theme.CREAM)
            d.circle(ex, eye_y, int(eye_r * wide))
            pens.set(theme.BG)
            d.circle(int(ex + look_x * eye_r * 0.45),
                     int(eye_y + look_y * eye_r * 0.45),
                     max(2, int(eye_r * 0.52)))

    _mouth(d, pens, cx, int(cy + r * 0.42), r, mood, tier, t)

    if mood in (HEART, CELEBRATE):
        pens.set(theme.mix(theme.CORAL, theme.PINK, 0.6))
        for side in (-1, 1):
            d.circle(int(cx + side * r * 0.62), int(cy + r * 0.28),
                     max(2, int(r * 0.11)))


def _blinking(mood, t):
    if mood in (ATTENTION, CELEBRATE, DIZZY):
        return False
    # A blink every ~4s, 120ms long.
    return (t % 4.0) < 0.12


def _gaze(mood, t):
    if mood == BUSY:
        return math.cos(t * 2.2), math.sin(t * 2.2) * 0.5
    if mood == ATTENTION:
        return 0.0, 0.0
    # Idle: glance around now and then, otherwise look straight out.
    phase = t % 7.0
    if phase < 1.0:
        return -0.8, 0.0
    if 2.0 < phase < 3.0:
        return 0.8, 0.0
    return 0.0, 0.0


def _closed_eyes(d, pens, cx, y, dx, r, happy=False):
    pens.set(theme.BG)
    for side in (-1, 1):
        ex = int(cx + side * dx)
        if happy:
            # ^ ^
            d.line(ex - r, y + r // 2, ex, y - r // 2)
            d.line(ex - r, y + r // 2 + 1, ex, y - r // 2 + 1)
            d.line(ex, y - r // 2, ex + r, y + r // 2)
            d.line(ex, y - r // 2 + 1, ex + r, y + r // 2 + 1)
        else:
            d.rectangle(ex - r, y - 1, r * 2, max(2, r // 3))


def _cross(d, pens, cx, cy, r):
    pens.set(theme.CREAM)
    cx, cy, r = int(cx), int(cy), int(r)
    for off in (0, 1):
        d.line(cx - r, cy - r + off, cx + r, cy + r + off)
        d.line(cx + r, cy - r + off, cx - r, cy + r + off)


def _mouth(d, pens, cx, y, r, mood, tier, t):
    pens.set(theme.BG)
    w = int(r * 0.34)
    if mood == CELEBRATE or mood == ATTENTION:
        # An open mouth: a filled round-bottomed shape.
        h = int(r * 0.26 * (1.4 if mood == CELEBRATE else 1.0))
        d.rectangle(int(cx - w), int(y - h // 2), int(w * 2), h)
        d.circle(int(cx), int(y + h // 2), w)
        return
    if mood == SLEEP:
        d.rectangle(int(cx - w // 2), int(y), int(w), 2)
        return
    # Curve: the middle of the mouth drops for a smile and rises for a
    # frown. Tier 2 is "no opinion yet", which still gets a small smile.
    lift = 0.35 + (tier - 2) * 0.5
    if mood == HEART:
        lift = 1.2
    steps = 7
    for i in range(steps):
        f0 = i / (steps - 1.0) * 2 - 1
        f1 = (i + 1) / (steps - 1.0) * 2 - 1
        x0 = int(cx + f0 * w)
        x1 = int(cx + f1 * w)
        y0 = int(y + lift * (1 - f0 * f0) * r * 0.16)
        y1 = int(y + lift * (1 - f1 * f1) * r * 0.16)
        d.line(x0, y0, x1, y1)
        d.line(x0, y0 + 1, x1, y1 + 1)


# --- props ----------------------------------------------------------------


def _spinner(d, pens, cx, cy, r, t):
    """Eight dots orbiting the buddy, one lit at a time."""
    for i in range(8):
        angle = i / 8.0 * 2 * math.pi
        lead = (int(t * 6) % 8)
        f = 1.0 if i == lead else (0.5 if i == (lead - 1) % 8 else 0.22)
        pens.set(theme.mix(theme.BG, theme.AMBER, f))
        d.circle(int(cx + math.cos(angle) * r),
                 int(cy + math.sin(angle) * r * 0.8),
                 max(2, int(r * 0.07)))


def _sparkles(d, pens, cx, cy, r, t):
    for i in range(6):
        angle = i / 6.0 * 2 * math.pi + t * 1.5
        dist = r * (1.5 + 0.25 * math.sin(t * 4 + i))
        x = int(cx + math.cos(angle) * dist)
        y = int(cy + math.sin(angle) * dist * 0.75)
        s = max(2, int(r * 0.12))
        pens.set(theme.AMBER if i % 2 else theme.CREAM)
        d.line(x - s, y, x + s, y)
        d.line(x, y - s, x, y + s)


def _orbit_stars(d, pens, cx, cy, r, t):
    for i in range(3):
        angle = t * 4.0 + i / 3.0 * 2 * math.pi
        x = int(cx + math.cos(angle) * r * 0.7)
        y = int(cy + math.sin(angle) * r * 0.22)
        pens.set(theme.CREAM)
        d.circle(x, y, max(2, int(r * 0.08)))


def _bang(d, pens, cx, cy, r):
    """The exclamation mark that means 'a prompt is waiting'."""
    h = int(r * 0.62)
    w = max(3, int(r * 0.16))
    pens.set(theme.RED)
    d.rectangle(int(cx - w // 2), int(cy - h // 2), w, int(h * 0.66))
    d.circle(int(cx), int(cy + h * 0.42), max(2, w // 2))


def _heart(d, pens, cx, cy, s, colour):
    pens.set(colour)
    cx, cy, s = int(cx), int(cy), int(s)
    d.circle(cx - s // 2, cy, s // 2 + 1)
    d.circle(cx + s // 2, cy, s // 2 + 1)
    d.triangle(cx - s, cy, cx + s, cy, cx, cy + s)


def _ellipse(d, cx, cy, rx, ry):
    """No ellipse primitive, so: two end caps and a bar between them."""
    cx, cy, rx, ry = int(cx), int(cy), int(rx), int(ry)
    if rx <= ry:
        d.circle(cx, cy, rx)
        return
    d.circle(cx - rx + ry, cy, ry)
    d.circle(cx + rx - ry, cy, ry)
    d.rectangle(cx - rx + ry, cy - ry, (rx - ry) * 2, ry * 2)
