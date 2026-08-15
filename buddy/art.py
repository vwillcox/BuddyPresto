# The buddy itself: drawn with PicoGraphics primitives rather than shipped
# as sprites, so it scales to whatever resolution the host app is running
# and costs nothing in flash.
#
# Every state gets its own posture, eyes and props; the animation is driven
# by `t` (seconds since boot, float) so callers stay stateless.

import math

from . import rewards, theme
from .state import (ATTENTION, BUSY, CELEBRATE, DIZZY, HEART, IDLE, JUGGLE,
                    MUNCH, SLEEP, SULK, THINK, WAVE)


COATS = {
    "mint": ((88, 206, 168), (46, 128, 104)),
    "violet": ((156, 122, 232), (92, 68, 150)),
    "gold": ((235, 190, 78), (150, 116, 36)),
}


def draw(d, pens, mood, t, cx, cy, r, tier=2, level=0):
    """Draw the buddy centred on (cx, cy) with body radius r, wearing
    whatever its level has earned."""
    bob, tilt, squash = _posture(mood, t)
    by = cy + int(bob * r)
    bx = cx + int(tilt * r)
    body_r = int(r * (1.0 - squash * 0.12))
    kit = rewards.worn(level) if level else {}
    coat = COATS.get(kit.get(rewards.COAT))

    _shadow(d, pens, cx, cy + int(r * 1.35), r, bob)
    back = kit.get(rewards.BACK)
    if back == "cape":
        _cape(d, pens, bx, by, body_r, t)
    elif back == "wings":
        _wings(d, pens, bx, by, body_r, t)

    if mood == BUSY:
        _spinner(d, pens, cx, by, int(r * 1.5), t)
    if mood == CELEBRATE:
        _sparkles(d, pens, cx, by, r, t)
    if mood == DIZZY:
        _orbit_stars(d, pens, bx, by - int(r * 1.2), r, t)
    if mood == JUGGLE:
        _juggle(d, pens, bx, by, r, t, near=False)
    if mood == SULK:
        _huff(d, pens, bx, by, r, t)

    _antennae(d, pens, bx, by, body_r, mood, t, coat)
    _body(d, pens, bx, by, body_r, mood, coat)
    _face(d, pens, bx, by, body_r, mood, t, tier)
    _kit(d, pens, bx, by, body_r, kit, t)

    if kit.get(rewards.PET):
        _companion(d, pens, cx + int(r * 1.35), cy + int(r * 0.85),
                   max(4, int(r * 0.34)), kit, mood, t)

    if mood == JUGGLE:
        _juggle(d, pens, bx, by, r, t, near=True)

    if mood == ATTENTION:
        _bang(d, pens, bx, by - int(r * 1.65), r)
    elif mood == HEART:
        _heart(d, pens, bx, by - int(r * 1.5) - int(math.sin(t * 3) * r * 0.08),
               int(r * 0.42), theme.PINK)
    elif mood == THINK:
        _thought(d, pens, bx + int(r * 0.9), by - int(r * 1.3), r, t)
    elif mood == WAVE:
        _hand(d, pens, bx + int(r * 1.05), by - int(r * 0.2), r, t)


# --- posture --------------------------------------------------------------


def _posture(mood, t):
    """(vertical bob, horizontal tilt, squash) as fractions of the radius."""
    if mood == SLEEP:
        return math.sin(t * 0.9) * 0.06, 0.0, 0.0
    if mood == IDLE:
        # Every ~11s the idle bob turns into a stretch, so a pet left alone
        # on the desk isn't doing exactly one thing forever.
        if _stretching(t):
            ease = math.sin((t % 11.0 - 8.0) / 2.0 * math.pi)
            return -ease * 0.16, 0.0, -ease * 0.25
        return math.sin(t * 1.8) * 0.05, 0.0, 0.0
    if mood == JUGGLE:
        return math.sin(t * 7.0) * 0.05, math.sin(t * 3.5) * 0.07, 0.3
    if mood == THINK:
        return math.sin(t * 2.4) * 0.04, 0.0, 0.0
    if mood == MUNCH:
        return abs(math.sin(t * 7.0)) * 0.05, 0.0, abs(math.sin(t * 7.0)) * 0.5
    if mood == WAVE:
        return math.sin(t * 4.0) * 0.08, 0.03, 0.15
    if mood == SULK:
        # Sags, and turns its back on you a little.
        return 0.06, -0.10, 0.35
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


def _body(d, pens, cx, cy, r, mood, coat=None):
    light, dark = coat if coat else (theme.CORAL, theme.CORAL_DARK)
    base = dark if mood == SLEEP else light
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


def _antennae(d, pens, cx, cy, r, mood, t, coat=None):
    light, dark = coat if coat else (theme.CORAL, theme.CORAL_DARK)
    sway = math.sin(t * (4.0 if mood in (BUSY, ATTENTION, JUGGLE) else 1.4)) * r * 0.14
    pens.set(dark if mood == SLEEP else light)
    for side in (-1, 1):
        x0 = int(cx + side * r * 0.42)
        y0 = int(cy - r * 0.82)
        if mood == SULK:
            # Wilted: out and down rather than up. Half the sulk is here.
            x1 = int(x0 + side * r * 0.55)
            y1 = int(cy - r * 0.62)
        else:
            x1 = int(x0 + side * r * 0.30 + sway)
            y1 = int(cy - r * 1.42)
        d.line(x0, y0, x1, y1)
        d.line(x0 + side, y0, x1 + side, y1)  # 2px stroke
        d.circle(x1, y1, max(2, int(r * 0.11)))


def _stretching(t):
    """The idle stretch: a two-second arc every eleven seconds."""
    return 8.0 <= (t % 11.0) < 10.0


def _face(d, pens, cx, cy, r, mood, t, tier):
    eye_dx = int(r * 0.36)
    eye_y = int(cy - r * 0.06)
    eye_r = max(3, int(r * 0.20))

    shut = (mood in (SLEEP, HEART, MUNCH, SULK)
            or (mood == IDLE and _stretching(t))
            or _blinking(mood, t))
    if shut:
        _closed_eyes(d, pens, cx, eye_y, eye_dx, eye_r,
                     happy=(mood in (HEART, MUNCH)),
                     sad=(mood == SULK))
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


def _closed_eyes(d, pens, cx, y, dx, r, happy=False, sad=False):
    pens.set(theme.BG)
    for side in (-1, 1):
        ex = int(cx + side * dx)
        if happy:
            # ^ ^
            d.line(ex - r, y + r // 2, ex, y - r // 2)
            d.line(ex - r, y + r // 2 + 1, ex, y - r // 2 + 1)
            d.line(ex, y - r // 2, ex + r, y + r // 2)
            d.line(ex, y - r // 2 + 1, ex + r, y + r // 2 + 1)
        elif sad:
            # Lids angled down and away, the classic sulk.
            outer, inner = ex - side * r, ex + side * r
            d.line(outer, y - r // 2, inner, y + r // 3)
            d.line(outer, y - r // 2 + 1, inner, y + r // 3 + 1)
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
    if mood == MUNCH:
        # Chewing: the mouth opens and shuts on a fast cycle.
        h = max(2, int(r * 0.20 * (0.35 + 0.65 * abs(math.sin(t * 7.0)))))
        d.rectangle(int(cx - w), int(y - h // 2), int(w * 2), h)
        d.circle(int(cx), int(y + h // 2), max(2, w // 2))
        return
    if mood == IDLE and _stretching(t):
        # Yawn: a big round O for the length of the stretch.
        d.circle(int(cx), int(y + r * 0.05), max(3, int(r * 0.22)))
        return
    if mood == SULK:
        # A flat, unimpressed line, tilted down.
        d.line(int(cx - w), int(y - r * 0.04), int(cx + w), int(y + r * 0.06))
        d.line(int(cx - w), int(y - r * 0.04) + 1,
               int(cx + w), int(y + r * 0.06) + 1)
        return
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


# --- earned kit -----------------------------------------------------------


def _kit(d, pens, cx, cy, r, kit, t):
    """Everything the pet has earned, drawn over the body."""
    neck = kit.get(rewards.NECK)
    if neck == "bowtie":
        _bowtie(d, pens, cx, cy + int(r * 1.02), r)
    elif neck == "scarf":
        _scarf(d, pens, cx, cy + int(r * 0.98), r, t)

    face = kit.get(rewards.FACE)
    if face == "glasses":
        _glasses(d, pens, cx, cy - int(r * 0.06), r, dark=False)
    elif face == "shades":
        _glasses(d, pens, cx, cy - int(r * 0.06), r, dark=True)
    elif face == "goggles":
        _goggles(d, pens, cx, cy - int(r * 0.06), r)

    if kit.get(rewards.BADGE):
        _badge(d, pens, cx - int(r * 0.52), cy + int(r * 0.62), r)

    head = kit.get(rewards.HEAD)
    if head == "halo":
        _halo(d, pens, cx, cy - int(r * 1.25), r, t)
    elif head == "sprout":
        _sprout(d, pens, cx, cy - int(r * 0.95), r)
    elif head == "beanie":
        _beanie(d, pens, cx, cy - int(r * 0.62), r)
    elif head == "cans":
        _cans(d, pens, cx, cy - int(r * 0.35), r)
    elif head == "party":
        _party_hat(d, pens, cx, cy - int(r * 0.78), r)
    elif head == "crown":
        _crown(d, pens, cx, cy - int(r * 0.82), r)


def _bowtie(d, pens, cx, cy, r):
    pens.set(theme.RED)
    w, h = int(r * 0.34), int(r * 0.22)
    d.triangle(cx, cy, cx - w, cy - h, cx - w, cy + h)
    d.triangle(cx, cy, cx + w, cy - h, cx + w, cy + h)
    pens.set(theme.mix(theme.RED, theme.BG, 0.35))
    d.circle(cx, cy, max(2, int(r * 0.09)))


def _scarf(d, pens, cx, cy, r, t):
    pens.set(theme.CYAN)
    d.rectangle(int(cx - r * 0.75), int(cy - r * 0.10),
                int(r * 1.5), max(3, int(r * 0.22)))
    # The loose end lifts as the pet bobs.
    tail = int(math.sin(t * 2.2) * r * 0.12)
    d.rectangle(int(cx + r * 0.42), int(cy + r * 0.08),
                max(3, int(r * 0.20)), int(r * 0.42) + tail)


def _glasses(d, pens, cx, cy, r, dark):
    lens_r = int(r * 0.26)
    dx = int(r * 0.36)
    if dark:
        pens.set(theme.BG)
        for side in (-1, 1):
            d.circle(cx + side * dx, cy, lens_r)
        pens.set(theme.MUTED)
        d.rectangle(cx - dx, cy - 1, dx * 2, 2)
        return
    pens.set(theme.CREAM)
    for side in (-1, 1):
        for ring in (lens_r, lens_r - 1):
            _ring(d, cx + side * dx, cy, ring)
    d.rectangle(cx - int(dx * 0.5), cy - 1, dx, 2)


def _arc(d, cx, cy, radius, start, end, steps=14):
    """An outline arc, from short chords — there's no stroke primitive."""
    prev = None
    for i in range(steps + 1):
        angle = start + (end - start) * i / steps
        point = (int(cx + math.cos(angle) * radius),
                 int(cy + math.sin(angle) * radius))
        if prev:
            d.line(prev[0], prev[1], point[0], point[1])
        prev = point


def _ring(d, cx, cy, radius, steps=14):
    _arc(d, cx, cy, radius, 0, 2 * math.pi, steps)


def _sprout(d, pens, cx, cy, r):
    pens.set(theme.GREEN)
    d.rectangle(cx - 1, cy - int(r * 0.26), 2, int(r * 0.28))
    for side in (-1, 1):
        lx = int(cx + side * r * 0.16)
        ly = int(cy - r * 0.24)
        d.circle(lx, ly, max(2, int(r * 0.11)))


def _dome(d, cx, cy, radius):
    """A filled half-disc, top half only.

    Not a circle with the bottom masked out: the kit is drawn over the
    body, so masking with the background colour punches a hole through the
    pet's face.
    """
    cx, cy, radius = int(cx), int(cy), int(radius)
    for y in range(radius):
        half = int(math.sqrt(max(0, radius * radius - y * y)))
        if half:
            d.rectangle(cx - half, cy - y, half * 2, 1)


def _beanie(d, pens, cx, cy, r):
    pens.set(theme.PURPLE)
    _dome(d, cx, int(cy + r * 0.10), int(r * 0.72))
    pens.set(theme.mix(theme.PURPLE, theme.CREAM, 0.3))
    d.rectangle(int(cx - r * 0.75), int(cy + r * 0.06),
                int(r * 1.5), max(3, int(r * 0.16)))
    pens.set(theme.CREAM)
    d.circle(cx, int(cy - r * 0.72), max(3, int(r * 0.14)))


def _cans(d, pens, cx, cy, r):
    # Band over the top only — a full ring would cut across the face.
    pens.set(theme.MUTED)
    band = int(r * 0.95)
    for offset in (0, 1):
        _arc(d, cx, cy, band - offset, math.pi, 2 * math.pi)
    pens.set(theme.TITLE)
    cup_w, cup_h = max(3, int(r * 0.16)), int(r * 0.44)
    for side in (-1, 1):
        x = int(cx + side * band) - (cup_w if side > 0 else 0)
        d.rectangle(x, int(cy - cup_h // 2), cup_w, cup_h)


def _party_hat(d, pens, cx, cy, r):
    pens.set(theme.PINK)
    d.triangle(cx, int(cy - r * 0.85), int(cx - r * 0.42), cy,
               int(cx + r * 0.42), cy)
    pens.set(theme.AMBER)
    d.circle(cx, int(cy - r * 0.85), max(2, int(r * 0.11)))


def _crown(d, pens, cx, cy, r):
    pens.set(theme.AMBER)
    w = int(r * 0.62)
    base = int(r * 0.16)
    d.rectangle(cx - w, cy - base // 2, w * 2, base)
    for i in (-1, 0, 1):
        px = int(cx + i * w * 0.72)
        d.triangle(px, int(cy - r * 0.45), px - int(w * 0.3), cy,
                   px + int(w * 0.3), cy)
    pens.set(theme.CREAM)
    d.circle(cx, int(cy - r * 0.45), max(2, int(r * 0.07)))


def _goggles(d, pens, cx, cy, r):
    lens_r = int(r * 0.27)
    dx = int(r * 0.37)
    pens.set(theme.CORAL_DARK)
    d.rectangle(int(cx - r * 0.95), cy - max(2, int(r * 0.06)),
                int(r * 1.9), max(3, int(r * 0.12)))
    for side in (-1, 1):
        pens.set(theme.MUTED)
        d.circle(cx + side * dx, cy, lens_r)
        pens.set(theme.mix(theme.CYAN, theme.BG, 0.35))
        d.circle(cx + side * dx, cy, max(2, lens_r - 2))
        pens.set(theme.CREAM)
        d.circle(int(cx + side * dx - lens_r * 0.35),
                 int(cy - lens_r * 0.35), max(1, int(lens_r * 0.22)))


def _badge(d, pens, cx, cy, r):
    """A little star on the chest."""
    size = max(3, int(r * 0.17))
    pens.set(theme.AMBER)
    d.triangle(cx, cy - size, cx - size, cy + int(size * 0.7),
               cx + size, cy + int(size * 0.7))
    d.triangle(cx, cy + size, cx - size, cy - int(size * 0.7),
               cx + size, cy - int(size * 0.7))


def _halo(d, pens, cx, cy, r, t):
    lift = int(math.sin(t * 1.6) * r * 0.05)
    pens.set(theme.AMBER)
    for ry in (int(r * 0.14), int(r * 0.14) - 1):
        _oval(d, cx, cy + lift, int(r * 0.5), max(2, ry))


def _oval(d, cx, cy, rx, ry, steps=18):
    prev = None
    for i in range(steps + 1):
        angle = i / steps * 2 * math.pi
        point = (int(cx + math.cos(angle) * rx), int(cy + math.sin(angle) * ry))
        if prev:
            d.line(prev[0], prev[1], point[0], point[1])
        prev = point


def _wings(d, pens, cx, cy, r, t):
    """Drawn behind the body. They beat slowly, which is the whole point
    of having them rather than a cape."""
    beat = abs(math.sin(t * 2.2))
    span = r * (1.15 + beat * 0.25)
    pens.set(theme.CREAM)
    for side in (-1, 1):
        tip_x = int(cx + side * span)
        d.triangle(int(cx + side * r * 0.35), int(cy - r * 0.35),
                   tip_x, int(cy - r * (0.55 + beat * 0.35)),
                   tip_x, int(cy + r * 0.55))
    pens.set(theme.mix(theme.CREAM, theme.BORDER, 0.45))
    for side in (-1, 1):
        d.line(int(cx + side * r * 0.4), int(cy - r * 0.2),
               int(cx + side * span * 0.92), int(cy + r * 0.3))


def _cape(d, pens, cx, cy, r, t):
    """Drawn before the body, so it hangs behind — and wider than the
    body, or the body covers all of it."""
    sway = int(math.sin(t * 1.8) * r * 0.2)
    pens.set(theme.RED)
    d.triangle(int(cx - r * 0.7), int(cy - r * 0.55),
               int(cx - r * 1.18 + sway), int(cy + r * 1.5),
               int(cx + r * 1.18 + sway), int(cy + r * 1.5))
    d.triangle(int(cx - r * 0.7), int(cy - r * 0.55),
               int(cx + r * 0.7), int(cy - r * 0.55),
               int(cx + r * 1.18 + sway), int(cy + r * 1.5))
    pens.set(theme.mix(theme.RED, theme.CREAM, 0.25))
    d.rectangle(int(cx - r * 0.72), int(cy - r * 0.66),
                int(r * 1.44), max(3, int(r * 0.16)))


# --- the companion --------------------------------------------------------

PET_COATS = {"petmint": ((88, 206, 168), (46, 128, 104))}


def _companion(d, pens, cx, cy, r, kit, mood, t):
    """The mini pet: an egg at first, then a hatchling, then grown.

    It takes its cues from the big one — asleep when it sleeps, alert when
    a prompt is waiting — so the pair read as one animal, not two widgets.
    """
    stage = kit.get(rewards.PET)
    coat = PET_COATS.get(kit.get(rewards.PETCOAT))
    light, dark = coat if coat else (theme.CREAM, theme.MUTED)

    if stage == "egg":
        _egg(d, pens, cx, cy, r, mood, t)
        return

    hop = 0
    if kit.get(rewards.PETTRICK) == "pethop" and mood not in (SLEEP, SULK):
        # Two quick hops, then a pause to look pleased with itself.
        phase = t % 2.4
        if phase < 0.8:
            hop = int(abs(math.sin(phase / 0.4 * math.pi)) * r * 0.9)
    by = cy - hop

    pens.set(theme.mix(theme.BG, theme.BORDER, 0.5))
    _ellipse(d, cx, cy + int(r * 0.95), int(r * 0.8), max(2, int(r * 0.18)))

    grown = stage == "grown"
    body_r = int(r * (1.0 if grown else 0.78))
    if grown:
        pens.set(dark if mood == SLEEP else light)
        sway = math.sin(t * 2.0) * r * 0.2
        tip = (int(cx + sway), int(by - body_r * 1.6))
        d.line(cx, int(by - body_r * 0.7), tip[0], tip[1])
        d.line(cx + 1, int(by - body_r * 0.7), tip[0] + 1, tip[1])
        d.circle(tip[0], tip[1], max(2, int(r * 0.16)))

    pens.set(dark if mood == SLEEP else light)
    d.circle(cx, by, body_r)
    d.rectangle(cx - body_r, by, body_r * 2, int(body_r * 0.4))
    d.circle(cx, by + int(body_r * 0.4), body_r)

    # Eyes: shut while the big one sleeps, wide when it's alarmed.
    eye_dx = max(2, int(body_r * 0.38))
    eye_y = by + int(body_r * 0.05)
    pens.set(theme.BG)
    if mood == SLEEP or (t % 5.0) < 0.14:
        for side in (-1, 1):
            d.rectangle(cx + side * eye_dx - max(1, body_r // 4), eye_y,
                        max(2, body_r // 2), max(1, body_r // 6))
    else:
        wide = 1.5 if mood == ATTENTION else 1.0
        for side in (-1, 1):
            d.circle(cx + side * eye_dx, eye_y,
                     max(1, int(body_r * 0.2 * wide)))

    hat = kit.get(rewards.PETKIT)
    if hat == "petbobble":
        pens.set(theme.PURPLE)
        _dome(d, cx, by - int(body_r * 0.55), int(body_r * 0.75))
        pens.set(theme.CREAM)
        d.circle(cx, by - int(body_r * 1.25), max(2, int(body_r * 0.2)))
    elif hat == "petcrown":
        _crown(d, pens, cx, by - int(body_r * 0.95), int(body_r * 1.1))


def _egg(d, pens, cx, cy, r, mood, t):
    """It rocks now and then, so you know there's something in there."""
    rock = 0
    if mood != SLEEP:
        phase = t % 4.0
        if phase < 0.9:
            rock = int(math.sin(phase / 0.45 * math.pi) * r * 0.28)
    pens.set(theme.mix(theme.BG, theme.BORDER, 0.5))
    _ellipse(d, cx, cy + int(r * 0.95), int(r * 0.7), max(2, int(r * 0.16)))
    pens.set(theme.CREAM)
    d.circle(cx + rock, cy, int(r * 0.72))
    d.circle(cx + rock, cy - int(r * 0.42), int(r * 0.52))
    pens.set(theme.mix(theme.CREAM, theme.CORAL, 0.45))
    for dx, dy in ((-0.3, 0.1), (0.28, -0.2), (0.05, 0.42)):
        d.circle(int(cx + rock + r * dx), int(cy + r * dy),
                 max(1, int(r * 0.12)))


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


def _juggle(d, pens, cx, cy, r, t, near):
    """Three sessions in flight at once.

    They orbit the body rather than arcing over the head: at the size the
    buddy is drawn there isn't room above it — an overhead arc collides
    with the antennae or clips into the header. Called twice, once before
    the body and once after, so the orbit passes behind and in front and
    actually reads as an orbit.
    """
    colours = (theme.CYAN, theme.AMBER, theme.PINK)
    for i in range(3):
        angle = (t * 1.8 + i / 3.0) * 2 * math.pi
        if (math.sin(angle) > 0) != near:
            continue
        x = int(cx + math.cos(angle) * r * 1.45)
        y = int(cy + math.sin(angle) * r * 0.95)
        pens.set(colours[i] if near else theme.mix(theme.BG, colours[i], 0.5))
        d.circle(x, y, max(2, int(r * (0.16 if near else 0.11))))


def _thought(d, pens, cx, cy, r, t):
    """Three dots trailing up, growing as they go."""
    pens.set(theme.CREAM)
    for i in range(3):
        rise = (t * 1.4 + i * 0.33) % 1.0
        x = int(cx + i * r * 0.22)
        y = int(cy - rise * r * 0.5 - i * r * 0.28)
        size = max(1, int(r * (0.05 + 0.05 * i)))
        d.circle(x, y, size)


def _hand(d, pens, cx, cy, r, t):
    """A paw on the end of an arm, waving hello.

    Drawn in the darker coral: an arm the same colour as the body is
    invisible for the half of its swing that overlaps the silhouette.
    """
    swing = math.sin(t * 7.0)
    sx, sy = int(cx - r * 0.55), int(cy)           # shoulder, on the body edge
    hx = int(cx + r * 0.30 + swing * r * 0.30)     # paw, clear of the body
    hy = int(cy - r * 0.55 - abs(swing) * r * 0.15)
    pens.set(theme.CORAL_DARK)
    for off in (-1, 0, 1):                          # a 3px arm
        d.line(sx, sy + off, hx, hy + off)
    d.circle(hx, hy, max(3, int(r * 0.18)))


def _huff(d, pens, cx, cy, r, t):
    """Two puffs of breath — 'hmph' — drifting away from the sulk."""
    for i in range(2):
        drift = (t * 0.9 + i * 0.5) % 1.0
        pens.set(theme.mix(theme.BG, theme.MUTED, 0.9 - drift * 0.7))
        x = int(cx + r * (0.95 + drift * 0.75))
        y = int(cy + r * (0.15 - drift * 0.5))
        d.circle(x, y, max(2, int(r * (0.18 - drift * 0.08))))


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
