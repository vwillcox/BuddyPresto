# The pet's view of the world: the latest heartbeat snapshot plus the mood
# derived from it. No hardware imports — testable on a host.

try:
    from .config import (CELEBRATE_MS, DIZZY_MS, HEART_MS, JUGGLE_AT,
                         LIVE_TIMEOUT_MS, MUNCH_MS, SULK_MS, THINK_MS, WAVE_MS)
except ImportError:
    from config import (CELEBRATE_MS, DIZZY_MS, HEART_MS, JUGGLE_AT,
                        LIVE_TIMEOUT_MS, MUNCH_MS, SULK_MS, THINK_MS, WAVE_MS)

# Moods, in the order the pet prefers to show them.
SLEEP = "sleep"
IDLE = "idle"
BUSY = "busy"
JUGGLE = "juggle"        # several sessions running at once
ATTENTION = "attention"
CELEBRATE = "celebrate"
HEART = "heart"
DIZZY = "dizzy"
THINK = "think"          # a turn just landed
MUNCH = "munch"          # a big lump of output tokens arrived
WAVE = "wave"            # the desktop just came back
SULK = "sulk"            # you denied something

FLASH_MS = {
    CELEBRATE: CELEBRATE_MS,
    HEART: HEART_MS,
    DIZZY: DIZZY_MS,
    THINK: THINK_MS,
    MUNCH: MUNCH_MS,
    WAVE: WAVE_MS,
    SULK: SULK_MS,
}

# A one-shot mood only interrupts another if it ranks at least as high;
# a "turn landed" twitch shouldn't stomp on a level-up celebration.
FLASH_RANK = {
    THINK: 0,
    MUNCH: 1,
    HEART: 2,
    SULK: 2,
    DIZZY: 2,
    WAVE: 3,
    CELEBRATE: 4,
}

MAX_ENTRIES = 8


class BuddyState:
    def __init__(self, clock):
        # clock() -> milliseconds, monotonic. Injected so tests can drive it.
        self._clock = clock

        self.total = 0
        self.running = 0
        self.waiting = 0
        self.msg = ""
        self.entries = []
        self.tokens = 0
        self.tokens_today = 0

        self.prompt_id = ""
        self.prompt_tool = ""
        self.prompt_hint = ""
        # None, not 0: the clock legitimately reads 0 for the first
        # millisecond after boot, and "never" has to stay distinguishable.
        self.prompt_at = None

        self.last_snapshot = None
        self.owner = ""
        # Bumps whenever `entries` changes, so the log screen knows to
        # reset its scroll position.
        self.entries_gen = 0

        self._mood_until = 0
        self._mood = None

    # --- ingest -----------------------------------------------------------

    def apply_snapshot(self, obj):
        """Fold a heartbeat snapshot in. Missing fields keep their previous
        value; `prompt` is authoritative — its absence clears the prompt."""
        self.total = _int(obj.get("total"), self.total)
        self.running = _int(obj.get("running"), self.running)
        self.waiting = _int(obj.get("waiting"), self.waiting)
        self.tokens_today = _int(obj.get("tokens_today"), self.tokens_today)

        msg = obj.get("msg")
        if isinstance(msg, str):
            self.msg = msg

        entries = obj.get("entries")
        if isinstance(entries, list):
            new = [e for e in entries[:MAX_ENTRIES] if isinstance(e, str)]
            if new != self.entries:
                self.entries = new
                self.entries_gen += 1

        prompt = obj.get("prompt")
        if isinstance(prompt, dict):
            pid = prompt.get("id") or ""
            if pid != self.prompt_id:
                self.prompt_at = self._clock()
            self.prompt_id = pid
            self.prompt_tool = prompt.get("tool") or ""
            self.prompt_hint = prompt.get("hint") or ""
        else:
            self.clear_prompt()

        self.last_snapshot = self._clock()

    def clear_prompt(self):
        self.prompt_id = ""
        self.prompt_tool = ""
        self.prompt_hint = ""
        self.prompt_at = None

    def seconds_since_prompt(self):
        if self.prompt_at is None:
            return 0
        return max(0, (self._clock() - self.prompt_at) // 1000)

    # --- derived ----------------------------------------------------------

    def connected(self):
        if self.last_snapshot is None:
            return False
        return (self._clock() - self.last_snapshot) < LIVE_TIMEOUT_MS

    def has_prompt(self):
        return bool(self.prompt_id)

    def flash(self, mood):
        """Show a one-shot mood for a few seconds. Returns False if a
        higher-ranked one is already playing and this was dropped."""
        now = self._clock()
        playing = self._mood if self._mood and now < self._mood_until else None
        if playing and FLASH_RANK.get(playing, 0) > FLASH_RANK.get(mood, 0):
            return False
        self._mood = mood
        self._mood_until = now + FLASH_MS.get(mood, 2000)
        return True

    def mood(self):
        if not self.connected():
            return SLEEP
        if self.has_prompt():
            return ATTENTION
        if self._mood and self._clock() < self._mood_until:
            return self._mood
        self._mood = None
        if self.running >= JUGGLE_AT:
            return JUGGLE
        if self.running > 0:
            return BUSY
        return IDLE

    def headline(self):
        """One line for the bottom of the buddy screen."""
        if not self.connected():
            return "no bridge"
        if self.has_prompt():
            return "approve: " + (self.prompt_tool or "?")
        if self.msg:
            return self.msg
        if self.total == 0:
            return "nothing running"
        return "%d session%s" % (self.total, "" if self.total == 1 else "s")


def _int(value, fallback):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return fallback
    return int(value)
