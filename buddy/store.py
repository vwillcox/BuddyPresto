# Persisted stats and settings.
#
# Flash has finite write cycles, so this saves on events that matter
# (a decision, a level up, waking from a nap) and never on a timer.

import json
import os

try:
    from .config import STATE_FILE, TOKENS_PER_LEVEL, VELOCITY_SAMPLES
    from .protocol import sanitise_name
except ImportError:
    from config import STATE_FILE, TOKENS_PER_LEVEL, VELOCITY_SAMPLES
    from protocol import sanitise_name


DEFAULTS = {
    "name": "Presto",
    "owner": "",
    "approvals": 0,
    "denials": 0,
    "velocity": [],  # seconds-to-respond, most recent last
    "tokens": 0,     # cumulative output tokens, drives the level
    "nap": 0,        # seconds spent asleep (no bridge)
    "sound": True,
    "leds": True,
}


class Store:
    def __init__(self, path=STATE_FILE):
        self._path = path
        self.data = dict(DEFAULTS)
        self._level_up = False
        # The desktop reports tokens cumulative since *it* started. We track
        # deltas, and latch on the first value we see so a device reboot
        # mid-session doesn't re-credit the whole session.
        self._last_bridge_tokens = None
        self.load()

    # --- persistence ------------------------------------------------------

    def load(self):
        try:
            with open(self._path) as f:
                stored = json.load(f)
        except (OSError, ValueError):
            return
        if isinstance(stored, dict):
            for key in DEFAULTS:
                if key in stored:
                    self.data[key] = stored[key]

    def save(self):
        tmp = self._path + ".tmp"
        try:
            with open(tmp, "w") as f:
                json.dump(self.data, f)
            try:
                os.remove(self._path)
            except OSError:
                pass
            os.rename(tmp, self._path)
        except OSError as e:
            print("[store] save failed:", e)

    # --- names ------------------------------------------------------------

    def set_name(self, name):
        clean = sanitise_name(name)
        if clean:
            self.data["name"] = clean
            self.save()
        return bool(clean)

    def set_owner(self, name):
        self.data["owner"] = sanitise_name(name, 32)
        self.save()
        return True

    # --- progression ------------------------------------------------------

    def level(self):
        return self.data["tokens"] // TOKENS_PER_LEVEL

    def level_progress(self):
        """0.0 - 1.0 through the current level."""
        return (self.data["tokens"] % TOKENS_PER_LEVEL) / TOKENS_PER_LEVEL

    def on_bridge_tokens(self, total):
        """Fold in the desktop's cumulative token count."""
        if not isinstance(total, int) or total < 0:
            return
        if self._last_bridge_tokens is None or total < self._last_bridge_tokens:
            # First sight, or the desktop restarted and reset its counter.
            self._last_bridge_tokens = total
            return
        delta = total - self._last_bridge_tokens
        self._last_bridge_tokens = total
        if not delta:
            return

        before = self.level()
        self.data["tokens"] += delta
        if self.level() > before:
            self._level_up = True
            # Only touch flash on the milestone; a hard power-off costs at
            # most one level's worth of unsaved progress.
            self.save()

    def poll_level_up(self):
        was, self._level_up = self._level_up, False
        return was

    # --- decisions --------------------------------------------------------

    def on_approval(self, seconds):
        self.data["approvals"] += 1
        vel = self.data["velocity"]
        vel.append(int(seconds))
        del vel[:-VELOCITY_SAMPLES]
        self.save()

    def on_denial(self):
        self.data["denials"] += 1
        self.save()

    def on_nap(self, seconds):
        self.data["nap"] += int(seconds)
        self.save()

    def median_velocity(self):
        vel = sorted(self.data["velocity"])
        if not vel:
            return 0
        return vel[len(vel) // 2]

    def mood_tier(self):
        """0-4. Fast answers make for a happy pet; a heavy denial rate
        drags it down."""
        vel = self.median_velocity()
        if vel == 0:
            tier = 2
        elif vel < 15:
            tier = 4
        elif vel < 30:
            tier = 3
        elif vel < 60:
            tier = 2
        elif vel < 120:
            tier = 1
        else:
            tier = 0

        approvals = self.data["approvals"]
        denials = self.data["denials"]
        if approvals + denials >= 3:
            if denials > approvals:
                tier -= 2
            elif denials * 2 > approvals:
                tier -= 1
        return max(0, min(4, tier))

    # --- settings ---------------------------------------------------------

    def toggle(self, key):
        self.data[key] = not self.data[key]
        self.save()
        return self.data[key]
