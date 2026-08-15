# Screens and touch handling.
#
# Layout is written in a 240-unit design space and scaled to whatever the
# display actually is, so the same code runs at 240x240 (standalone, fast)
# and 480x480 (alongside the MacStatP dashboard).

import time

from . import art, rewards, theme
from .config import TOKENS_PER_LEVEL
from .state import (ATTENTION, BUSY, CELEBRATE, DIZZY, HEART, IDLE, JUGGLE,
                    MUNCH, SLEEP, SULK, THINK, WAVE)
from .typo import CENTER, LEFT, RIGHT

HOME, LOG, STATS, ABOUT = 0, 1, 2, 3
SCREENS = (HOME, LOG, STATS, ABOUT)
NAMES = ("BUDDY", "LOG", "STATS", "ABOUT")

# What the pet is telling you, in the order it's worth learning.
GUIDE = (
    (IDLE, "IDLE", "CONNECTED, ALL QUIET"),
    (BUSY, "BUSY", "A SESSION IS RUNNING"),
    (JUGGLE, "JUGGLE", "THREE OR MORE AT ONCE"),
    (THINK, "THINK", "A TURN JUST FINISHED"),
    (MUNCH, "MUNCH", "TOKENS ARRIVED. FOOD"),
    (ATTENTION, "ATTENTION", "A PROMPT IS BLOCKING"),
    (HEART, "HEART", "FAST ANSWER, OR A PET"),
    (SULK, "SULK", "YOU DENIED SOMETHING"),
    (CELEBRATE, "LEVEL UP", "ANOTHER %dK TOKENS FED" % (TOKENS_PER_LEVEL // 1000)),
    (WAVE, "WAVE", "THE DESKTOP IS BACK"),
    (SLEEP, "SLEEP", "NO DESKTOP CONNECTED"),
    (DIZZY, "DIZZY", "YOU TAPPED IT 3 TIMES"),
)

HELP = (
    ("SWIPE", "BUDDY LOG STATS ABOUT"),
    ("TAP THE PET", "PET IT. 3 TAPS: DIZZY"),
    ("ALLOW / DENY", "ANSWER THE PROMPT"),
    ("X ON A PROMPT", "DEAL WITH IT LATER"),
    ("SWIPE FROM TOP", "SWAP TO THE DASHBOARD"),
    ("LEVELS", "%dK OUTPUT TOKENS EACH" % (TOKENS_PER_LEVEL // 1000)),
    ("MOOD", "HOW FAST YOU ANSWER"),
    ("BLE LINK", "NOT ENCRYPTED"),
)

SWIPE_MIN = 30      # design units of travel before a drag counts as a swipe
TAP_SLOP = 14


class UI:
    def __init__(self, display, pens, typo, width, height):
        self.d = display
        self.pens = pens
        self.t = typo
        self.w = width
        self.h = height
        self.s = height / 240.0

        self.screen = HOME
        self.log_offset = 0
        self.about_page = 0
        self._press_xy = None
        self._press_ms = 0
        self._consumed = False   # this gesture already fired as a swipe
        self._sig = None         # last drawn signature of a static screen
        self._fit_key = None     # (entries_gen, offset) the log text is cut for
        self._fit_rows = []
        self._hint_for = None    # prompt id the wrapped hint belongs to
        self._hint_lines = []
        self._taps = []          # recent buddy taps, for the triple-tap easter egg
        self._buttons = {}       # name -> (x, y, w, h) in device pixels

    # --- helpers ----------------------------------------------------------

    def u(self, v):
        """Design units -> device pixels."""
        return int(v * self.s)

    def _button(self, name, x, y, w, h):
        self._buttons[name] = (self.u(x), self.u(y), self.u(w), self.u(h))

    def _hit(self, name, x, y):
        box = self._buttons.get(name)
        if not box:
            return False
        bx, by, bw, bh = box
        return bx <= x <= bx + bw and by <= y <= by + bh

    # --- touch ------------------------------------------------------------

    def press(self, x, y):
        self._press_xy = (x, y)
        self._press_ms = time.ticks_ms()
        self._consumed = False

    def cancel(self):
        """Forget the current press — for when the host app claims the
        gesture (the integrated build's mode-switch swipe, say)."""
        self._press_xy = None
        self._consumed = False

    def drag(self, x, y, app):
        """Call every frame while a finger is down.

        Swipes fire the moment they cross the threshold rather than on
        release. The render loop samples touch only a handful of times a
        second — a full frame is ~140ms on the integrated build — so by the
        time a flick ends, the last sampled position is stale and most of
        the travel has been missed. Deciding during the drag uses whichever
        sample is furthest from the start instead of whichever happened to
        be last.
        """
        if self._press_xy is None or self._consumed:
            return
        x0, y0 = self._press_xy
        dx, dy = x - x0, y - y0
        swipe = self.u(SWIPE_MIN)

        if abs(dx) > swipe and abs(dx) > abs(dy):
            self._consumed = True
            if not app.prompt_active():
                self._go(1 if dx < 0 else -1)
        elif abs(dy) > swipe and self.screen == LOG:
            self._consumed = True
            self.log_offset = max(0, self.log_offset + (1 if dy < 0 else -1))

    def release(self, x, y, app):
        """Returns an event name, or None. Called on finger-up."""
        if not self._press_xy:
            return None
        # One last look, in case the whole gesture happened between frames.
        self.drag(x, y, app)
        x0, y0 = self._press_xy
        self._press_xy = None
        if self._consumed:
            self._consumed = False
            return None

        dx, dy = x - x0, y - y0
        if abs(dx) > self.u(TAP_SLOP) or abs(dy) > self.u(TAP_SLOP):
            return None

        return self._tap(x, y, app)

    def _tap(self, x, y, app):
        if app.prompt_active() and self.screen == HOME:
            if self._hit("approve", x, y):
                return "approve"
            if self._hit("deny", x, y):
                return "deny"
            if self._hit("dismiss", x, y):
                return "defer"
            return None

        if self._hit("dots", x, y):
            self._go(1)
            return None

        if self.screen == HOME and self._hit("buddy", x, y):
            now = time.ticks_ms()
            self._taps = [t for t in self._taps
                          if time.ticks_diff(now, t) < 1500] + [now]
            if len(self._taps) >= 3:
                self._taps = []
                return "dizzy"
            return "pet"

        if self.screen == STATS:
            for name in ("sound", "leds"):
                if self._hit(name, x, y):
                    return "toggle_" + name
        if self.screen == ABOUT and self._hit("about_next", x, y):
            self.about_page += 1
        return None

    def _go(self, delta):
        self.screen = (self.screen + delta) % len(SCREENS)
        self.log_offset = 0

    # --- render -----------------------------------------------------------

    def _signature(self, app):
        """Everything the static screens draw from. Same signature means
        the same pixels, so there's nothing to do."""
        st = app.state
        base = (self.screen, self.log_offset, st.entries_gen, st.connected(),
                st.has_prompt(), app.bridge.connected(), app.store.level(),
                # The header dot only blinks while a prompt is pending;
                # including the phase unconditionally would wake the screen
                # up twice a second for nothing.
                int(app.clock_s() * 2) % 2 if st.has_prompt() else 0)
        if self.screen == STATS:
            data = app.store.data
            return base + (st.tokens_today, data["approvals"], data["denials"],
                           data["sound"], data["leds"],
                           app.store.median_velocity(), app.uptime_s() // 60)
        return base

    def invalidate(self):
        """Force the next render, whatever the signature says — the host
        app has drawn over our framebuffer."""
        self._sig = None

    def render(self, app):
        """Returns False if the frame was skipped as unchanged, in which
        case the caller should skip its update() too."""
        d, pens, u = self.d, self.pens, self.u

        # The about page animates too — the mood thumbnails are the point
        # of it, so it can't be a still picture.
        animated = (self.screen in (HOME, ABOUT) or app.xfer.active
                    or app.prompt_active())
        if animated:
            # The buddy and the prompt move every frame; nothing to cache.
            self._sig = None
        else:
            # The log and stats screens are still pictures. Redrawing them
            # seven times a second costs a full clear, ~240 glyphs of
            # transcript text and a 24 ms blit to the panel, all to produce
            # the pixels that are already up there.
            sig = self._signature(app)
            if sig == self._sig:
                return False
            self._sig = sig

        pens.set(theme.BG)
        d.clear()
        self._buttons = {}

        if app.xfer.active:
            self._chrome(app)
            self._xfer(app)
            return True
        # A deferred prompt drops out of this branch: it stays pending (the
        # header keeps flashing) but stops commandeering the screen.
        if app.prompt_active():
            self.screen = HOME
            self._chrome(app)
            self._prompt(app)
            return True

        self._chrome(app)
        if self.screen == HOME:
            self._home(app)
        elif self.screen == LOG:
            self._log(app)
        elif self.screen == STATS:
            self._stats(app)
        else:
            self._about(app)
        self._dots()
        return True

    # --- chrome -----------------------------------------------------------

    def _chrome(self, app):
        d, pens, u = self.d, self.pens, self.u
        name = app.store.data["name"]
        pens.set(theme.MUTED)
        self.t.text(name, u(10), u(8), u(11), LEFT)

        # Connection dot: green when the desktop is talking to us, amber
        # when BLE is up but the app has gone quiet, grey when unpaired —
        # and a red blink that outranks all of it while a prompt is
        # waiting, including one you've deferred.
        if app.state.has_prompt():
            colour = theme.RED if int(app.clock_s() * 2) % 2 else theme.TRACK
        elif app.state.connected():
            colour = theme.GREEN
        elif app.bridge.connected():
            colour = theme.AMBER
        else:
            colour = theme.BORDER
        pens.set(colour)
        d.circle(self.w - u(14), u(13), u(4))

        pens.set(theme.MUTED)
        self.t.text("LV %d" % app.store.level(), self.w - u(24), u(8), u(11), RIGHT)
        pens.set(theme.BORDER)
        d.rectangle(0, u(24), self.w, max(1, u(1)))

    def _dots(self):
        d, pens, u = self.d, self.pens, self.u
        y = u(228)
        gap = u(14)
        x0 = self.w // 2 - gap * (len(SCREENS) - 1) // 2
        for i, _ in enumerate(SCREENS):
            pens.set(theme.CORAL if i == self.screen else theme.TRACK)
            d.circle(x0 + i * gap, y, u(3))
        self._button("dots", 70, 216, 100, 24)

    # --- screens ----------------------------------------------------------

    def _home(self, app):
        d, pens, u = self.d, self.pens, self.u
        st = app.state
        mood = st.mood()

        art.draw(d, pens, mood, app.clock_s(), self.w // 2, u(108),
                 u(44), app.store.mood_tier(), app.store.level())
        self._button("buddy", 60, 40, 120, 130)

        reward = app.reward_banner()
        if reward:
            self._reward(reward, app)
            return

        if mood == SLEEP:
            pens.set(theme.MUTED)
            for i, dz in enumerate(("Z", "z", "z")):
                drift = int((app.clock_s() * 8 + i * 12) % 36)
                self.t.text(dz, self.w // 2 + u(34) + drift // 3,
                            u(70) - drift, u(9 + i * 2), LEFT)

        pens.set(theme.TITLE)
        self.t.text(self.t.fit(st.headline(), u(13), self.w - u(20)),
                    self.w // 2, u(172), u(13), CENTER)

        # Session counters.
        pens.set(theme.MUTED)
        cells = (("TOTAL", st.total, theme.TEXT),
                 ("RUN", st.running, theme.CYAN),
                 ("WAIT", st.waiting, theme.AMBER))
        for i, (label, value, colour) in enumerate(cells):
            x = (i + 1) * self.w // 4
            pens.set(theme.MUTED)
            self.t.text(label, x, u(194), u(9), CENTER)
            pens.set(colour if value else theme.TRACK)
            self.t.text(str(value), x, u(204), u(14), CENTER)

    def _reward(self, reward, app):
        """Replaces the counters for a few seconds after a level-up: what
        you just earned matters more than the session tally right then."""
        d, pens, u = self.d, self.pens, self.u
        level, _key, _slot, name, blurb = reward
        pens.set(theme.AMBER)
        self.t.text("LEVEL %d" % level, self.w // 2, u(168), u(15), CENTER)
        pens.set(theme.TITLE)
        self.t.text(name, self.w // 2, u(186), u(17), CENTER)
        pens.set(theme.MUTED)
        self.t.text(self.t.fit(blurb, u(9), self.w - u(16)),
                    self.w // 2, u(206), u(9), CENTER)

    def _prompt(self, app):
        d, pens, u = self.d, self.pens, self.u
        st = app.state

        art.draw(d, pens, ATTENTION, app.clock_s(), self.w // 2, u(74),
                 u(28), app.store.mood_tier())

        pens.set(theme.RED)
        self.t.text("PERMISSION", self.w // 2, u(112), u(10), CENTER)
        pens.set(theme.TITLE)
        self.t.text(self.t.fit(st.prompt_tool or "?", u(20), self.w - u(24)),
                    self.w // 2, u(124), u(20), CENTER)

        pens.set(theme.TEXT)
        # Wrapping measures text word by word; the prompt screen animates,
        # so cache it against the request id rather than redo it 7x a
        # second for a hint that cannot change.
        if self._hint_for != st.prompt_id:
            self._hint_for = st.prompt_id
            self._hint_lines = _wrap(self.t, st.prompt_hint, u(10),
                                     self.w - u(28), 2)
        lines = self._hint_lines
        for i, line in enumerate(lines):
            self.t.text(line, self.w // 2, u(150) + i * u(13), u(10), CENTER)

        pens.set(theme.MUTED)
        self.t.text("WAITING %ds" % st.seconds_since_prompt(),
                    self.w // 2, u(176), u(9), CENTER)

        self._pill("deny", 12, 190, 100, 38, theme.RED, "DENY")
        self._pill("approve", 128, 190, 100, 38, theme.GREEN, "ALLOW")

        # Small escape hatch: look at something else without answering.
        pens.set(theme.MUTED)
        self.t.text("X", self.w - u(14), u(36), u(11), CENTER)
        self._button("dismiss", 210, 28, 30, 26)

    def _pill(self, name, x, y, w, h, colour, label):
        d, pens, u = self.d, self.pens, self.u
        self._button(name, x, y, w, h)
        pens.set(theme.mix(theme.BG, colour, 0.22))
        d.rectangle(u(x), u(y), u(w), u(h))
        pens.set(colour)
        d.rectangle(u(x), u(y), u(w), max(1, u(2)))
        d.rectangle(u(x), u(y + h) - max(1, u(2)), u(w), max(1, u(2)))
        self.t.text(label, u(x + w // 2), u(y + h // 2) - u(6), u(15), CENTER)

    LOG_ROWS = 6

    def _fitted(self, app):
        """The visible transcript lines, already cut to the panel width.

        Cutting text means measuring it, and measuring walks the glyph
        table in Python — so it's done when the entries or the scroll
        position change, not once per row per frame.
        """
        entries = app.state.entries
        rows = self.LOG_ROWS
        self.log_offset = min(self.log_offset, max(0, len(entries) - rows))
        key = (app.state.entries_gen, self.log_offset, self.w)
        if key != self._fit_key:
            self._fit_key = key
            width = self.w - self.u(32)
            self._fit_rows = [self.t.fit(line, self.u(11), width)
                              for line in entries[self.log_offset:
                                                  self.log_offset + rows]]
        return self._fit_rows

    def _log(self, app):
        d, pens, u = self.d, self.pens, self.u
        view = self._fitted(app)
        pens.set(theme.MUTED)
        self.t.text("RECENT", u(10), u(36), u(10), LEFT)
        if not view:
            pens.set(theme.TRACK)
            self.t.text("NOTHING YET", self.w // 2, u(110), u(12), CENTER)
            return

        for i, line in enumerate(view):
            y = u(56) + i * u(26)
            pens.set(theme.CARD)
            d.rectangle(u(8), y - u(4), self.w - u(16), u(22))
            pens.set(theme.CORAL if i == 0 and not self.log_offset else theme.BORDER)
            d.rectangle(u(8), y - u(4), max(1, u(2)), u(22))
            pens.set(theme.TEXT)
            self.t.text(line, u(16), y + u(2), u(11), LEFT)

        if len(app.state.entries) > self.LOG_ROWS:
            pens.set(theme.MUTED)
            self.t.text("SWIPE UP FOR MORE", self.w // 2, u(212), u(8), CENTER)

    ABOUT_ROWS = 5

    def _about(self, app):
        """A field guide to the pet: each mood drawn with the same code
        that draws it full size, next to what it means."""
        d, pens, u = self.d, self.pens, self.u
        rows = GUIDE + HELP
        pages = (len(rows) + self.ABOUT_ROWS - 1) // self.ABOUT_ROWS
        page = self.about_page % pages
        window = rows[page * self.ABOUT_ROWS:(page + 1) * self.ABOUT_ROWS]

        pens.set(theme.MUTED)
        self.t.text("ABOUT", u(10), u(36), u(10), LEFT)
        pens.set(theme.TRACK)
        self.t.text("%d/%d" % (page + 1, pages), self.w - u(10), u(36), u(9), RIGHT)

        for i, row in enumerate(window):
            y = u(52) + i * u(31)
            if len(row) == 3:
                mood, label, meaning = row
                # The real animation, drawn small. Offsetting t per row
                # keeps them from moving in lockstep like a chorus line.
                art.draw(d, pens, mood, app.clock_s() + i * 0.7,
                         u(28), y + u(11), u(11), app.store.mood_tier())
            else:
                label, meaning = row
                pens.set(theme.CORAL)
                d.circle(u(28), y + u(11), u(3))
            pens.set(theme.TITLE)
            self.t.text(label, u(46), y + u(2), u(11), LEFT)
            pens.set(theme.MUTED)
            self.t.text(self.t.fit(meaning, u(9), self.w - u(52)),
                        u(46), y + u(17), u(9), LEFT)

        pens.set(theme.TRACK)
        self.t.text("TAP FOR MORE", self.w // 2, u(216), u(8), CENTER)
        self._button("about_next", 0, 30, 240, 180)

    def _stats(self, app):
        d, pens, u = self.d, self.pens, self.u
        store, st = app.store, app.state

        pens.set(theme.MUTED)
        self.t.text("STATS", u(10), u(36), u(10), LEFT)

        # Level and progress to the next one.
        pens.set(theme.TITLE)
        self.t.text("LEVEL %d" % store.level(), u(10), u(52), u(18), LEFT)
        pens.set(theme.TRACK)
        d.rectangle(u(10), u(78), self.w - u(20), u(6))
        pens.set(theme.CORAL)
        d.rectangle(u(10), u(78), int((self.w - u(20)) * store.level_progress()), u(6))

        nxt = rewards.next_reward(store.level())
        rows = (
            ("NEXT REWARD", "%s @ LV%d" % (nxt[3], nxt[0]) if nxt else "ALL EARNED"),
            ("TOKENS TODAY", _thousands(st.tokens_today)),
            ("APPROVED / DENIED", "%d / %d" % (store.data["approvals"],
                                               store.data["denials"])),
            ("TYPICAL REPLY", "%ds" % store.median_velocity()
             if store.median_velocity() else "-"),
            ("UPTIME", _uptime(app.uptime_s())),
            ("BLE", app.bridge.name),
        )
        for i, (label, value) in enumerate(rows):
            y = u(92) + i * u(17)
            pens.set(theme.MUTED)
            self.t.text(label, u(10), y, u(9), LEFT)
            pens.set(theme.TEXT)
            self.t.text(str(value), self.w - u(10), y, u(9), RIGHT)

        self._toggle("sound", 10, 190, "SOUND", store.data["sound"])
        self._toggle("leds", 125, 190, "LIGHTS", store.data["leds"])

    def _toggle(self, name, x, y, label, on):
        d, pens, u = self.d, self.pens, self.u
        w, h = 105, 26
        self._button(name, x, y, w, h)
        pens.set(theme.CARD)
        d.rectangle(u(x), u(y), u(w), u(h))
        pens.set(theme.GREEN if on else theme.BORDER)
        d.rectangle(u(x), u(y), max(1, u(2)), u(h))
        pens.set(theme.TEXT if on else theme.MUTED)
        self.t.text(label, u(x + 8), u(y + 8), u(10), LEFT)
        self.t.text("ON" if on else "OFF", u(x + w - 8), u(y + 8), u(10), RIGHT)

    def _xfer(self, app):
        d, pens, u = self.d, self.pens, self.u
        pens.set(theme.TITLE)
        self.t.text("RECEIVING", self.w // 2, u(96), u(16), CENTER)
        pens.set(theme.CORAL)
        self.t.text(str(app.xfer_label()), self.w // 2, u(120), u(11), CENTER)
        pens.set(theme.MUTED)
        self.t.text("KEEP THE WINDOW OPEN", self.w // 2, u(150), u(9), CENTER)


# --- small helpers --------------------------------------------------------


def _wrap(typo, text, size, max_width, max_lines):
    if not text:
        return []
    words = str(text).split(" ")
    lines, current = [], ""
    for word in words:
        candidate = (current + " " + word).strip()
        if current and typo.width(candidate, size) > max_width:
            lines.append(current)
            current = word
            if len(lines) == max_lines:
                break
        else:
            current = candidate
    if current and len(lines) < max_lines:
        lines.append(current)
    if lines:
        lines[-1] = typo.fit(lines[-1], size, max_width)
    return lines[:max_lines]


def _thousands(n):
    s = str(int(n))
    out = ""
    while len(s) > 3:
        out = "," + s[-3:] + out
        s = s[:-3]
    return s + out


def _uptime(seconds):
    seconds = int(seconds)
    if seconds < 3600:
        return "%dM" % (seconds // 60)
    if seconds < 86400:
        return "%dH %dM" % (seconds // 3600, (seconds % 3600) // 60)
    return "%dD %dH" % (seconds // 86400, (seconds % 86400) // 3600)
