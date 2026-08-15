# The brains: owns the bridge, the state, the persisted stats and the
# transfer receiver, and turns incoming JSON into moods and sounds.
#
# It deliberately owns no hardware and runs no event loop of its own — the
# host (standalone main.py, or the MacStatP render loop) drives it
# with tick() and hands it a UI to draw with. That's what lets the same
# code be a whole firmware or one mode inside a bigger app.

import gc
import time

from .bridge import Bridge
from . import rewards
from .config import (MUNCH_EVERY_MS, MUNCH_TOKENS, REWARD_BANNER_MS,
                    SNAPPY_REPLY_S)
from .protocol import ack, permission
from .state import CELEBRATE, DIZZY, MUNCH, SULK, THINK, WAVE, BuddyState
from .state import HEART as MOOD_HEART
from .store import Store
from .xfer import Xfer

_BOOT_MS = time.ticks_ms()


def _now_ms():
    return time.ticks_diff(time.ticks_ms(), _BOOT_MS)


class BuddyApp:
    def __init__(self, lights=None, sound=None, on_pack=None, on_level=None):
        # on_level(level, reward, snapshot) fires when a level is crossed,
        # for hosts that want to do something about it.
        self.on_level = on_level
        self.store = Store()
        self.state = BuddyState(_now_ms)
        self.xfer = Xfer(on_complete=on_pack)
        self.bridge = Bridge(self.handle)
        self.lights = lights
        self.sound = sound

        self.time_synced = False
        self.turns = 0
        self._last_prompt_id = ""
        self._deferred_id = ""   # prompt the user chose to deal with later
        self._asleep_since = _now_ms()
        self._xfer_name = ""
        self._last_munch = 0
        self.reward = None          # freshly unlocked, for the banner
        self._reward_until = 0

        if self.sound:
            self.sound.enable(self.store.data["sound"])
        if self.lights:
            self.lights.enable(self.store.data["leds"])

    # --- clocks -----------------------------------------------------------

    def clock_s(self):
        """Seconds since boot as a float — drives the animations."""
        return _now_ms() / 1000.0

    def uptime_s(self):
        return _now_ms() // 1000

    # --- prompts ----------------------------------------------------------

    def prompt_active(self):
        """A prompt is waiting *and* you haven't asked to be left alone
        about it. Deferring keeps it pending — the header goes on blinking
        and the pet stays in its attention mood — but stops it holding the
        screen (or, on the integrated build, the whole display) hostage."""
        return (self.state.has_prompt()
                and self.state.prompt_id != self._deferred_id)

    def defer_prompt(self):
        self._deferred_id = self.state.prompt_id

    # --- incoming ---------------------------------------------------------

    def handle(self, obj):
        """One decoded JSON object from the desktop."""
        cmd = obj.get("cmd")
        if cmd:
            reply = self.xfer.handle(cmd, obj)
            if reply is None:
                reply = self._command(cmd, obj)
            if reply is not None:
                self.bridge.send(reply)
            if cmd == "char_begin":
                self._xfer_name = obj.get("name") or "pack"
            return

        if "time" in obj:
            self._set_clock(obj.get("time"))
            return

        if obj.get("evt") == "turn":
            # One completed turn. Nothing on screen used to change for
            # these, which made the pet look asleep during a long run.
            self.turns += 1
            self.state.flash(THINK)
            return

        # Anything else is a heartbeat snapshot.
        self.state.apply_snapshot(obj)
        tokens = obj.get("tokens")
        if isinstance(tokens, int):
            before = self.store.data["tokens"]
            self.store.on_bridge_tokens(tokens)
            self._maybe_munch(self.store.data["tokens"] - before)

    def _maybe_munch(self, delta):
        """Output tokens are what feed the pet, so a decent lump of them is
        worth a chew. Rate-limited: the desktop reports every 10s and a pet
        that chews non-stop is just noise."""
        if delta < MUNCH_TOKENS:
            return
        now = _now_ms()
        if self._last_munch and time.ticks_diff(now, self._last_munch) < MUNCH_EVERY_MS:
            return
        self._last_munch = now
        self.state.flash(MUNCH)

    def _command(self, cmd, obj):
        if cmd == "status":
            return ack("status", data=self._status())
        if cmd == "name":
            return ack("name", self.store.set_name(obj.get("name")))
        if cmd == "owner":
            self.store.set_owner(obj.get("name"))
            self.state.owner = self.store.data["owner"]
            return ack("owner")
        if cmd == "unpair":
            # No bonds to erase: this build's BLE stack has no pairing
            # support (see bridge.py), so there's nothing stored to forget.
            return ack("unpair")
        if cmd == "permission":
            return None  # ours to send, not to receive
        return ack(cmd, False, error="unsupported")

    def _status(self):
        gc.collect()
        return {
            "name": self.store.data["name"],
            "sec": False,
            "sys": {"up": self.uptime_s(), "heap": gc.mem_free()},
            "stats": {
                "appr": self.store.data["approvals"],
                "deny": self.store.data["denials"],
                "vel": self.store.median_velocity(),
                "nap": self.store.data["nap"],
                "lvl": self.store.level(),
            },
        }

    def _set_clock(self, value):
        if not (isinstance(value, list) and len(value) == 2):
            return
        try:
            import machine
            epoch, offset = int(value[0]), int(value[1])
            # MicroPython on rp2 counts from 2000-01-01, the wire format
            # from 1970-01-01.
            base = 946684800 if time.gmtime(0)[0] == 2000 else 0
            y, mo, d, h, mi, s, wd, _ = time.gmtime(epoch + offset - base)
            machine.RTC().datetime((y, mo, d, wd, h, mi, s, 0))
            self.time_synced = True
        except Exception as e:
            print("[app] clock:", e)

    # --- outgoing ---------------------------------------------------------

    def answer(self, decision):
        """Approve ("once") or deny the pending permission prompt."""
        request_id = self.state.prompt_id
        if not request_id:
            return False
        sent = self.bridge.send(permission(request_id, decision))
        if not sent:
            return False

        seconds = self.state.seconds_since_prompt()
        if decision == "once":
            self.store.on_approval(seconds)
            if seconds <= SNAPPY_REPLY_S:
                self.state.flash(MOOD_HEART)
            self._play("approve")
        else:
            self.store.on_denial()
            self.state.flash(SULK)
            self._play("deny")

        # The desktop confirms on its next heartbeat; clear now so the
        # screen doesn't sit on a prompt that's already been answered.
        self.state.clear_prompt()
        self._last_prompt_id = ""
        self._deferred_id = ""
        return True

    # --- per-frame --------------------------------------------------------

    def tick(self):
        connected = self.state.connected()

        # Naps: time spent with no desktop on the other end.
        if connected and self._asleep_since is not None:
            napped = (_now_ms() - self._asleep_since) // 1000
            self._asleep_since = None
            if napped > 30:
                self.store.on_nap(napped)
            self.state.flash(WAVE)
            self._play("connect")
        elif not connected and self._asleep_since is None:
            self._asleep_since = _now_ms()

        # A prompt we haven't seen before is worth making a noise about.
        if self.state.prompt_id and self.state.prompt_id != self._last_prompt_id:
            self._last_prompt_id = self.state.prompt_id
            self._play("attention")
        elif not self.state.prompt_id:
            self._last_prompt_id = ""
            self._deferred_id = ""

        if self.store.poll_level_up():
            self.state.flash(CELEBRATE)
            self._play("levelup")
            # Hold the unlock on screen a little longer than the fireworks,
            # so you can read what you got.
            self.reward = rewards.at(self.store.level())
            self._reward_until = _now_ms() + REWARD_BANNER_MS
            if self.on_level:
                try:
                    self.on_level(self.store.level(), self.reward,
                                  self.snapshot())
                except Exception as e:      # a host's hook is not our problem
                    print("[app] on_level:", e)

    def snapshot(self):
        """Everything worth publishing about the pet's progress."""
        data = self.store.data
        return {"name": data["name"], "owner": data["owner"],
                "tokens": data["tokens"], "level": self.store.level(),
                "approvals": data["approvals"], "denials": data["denials"],
                "velocity": data["velocity"], "nap": data["nap"]}

    def reward_banner(self):
        """The reward just unlocked, while it's still worth showing."""
        if self.reward and time.ticks_diff(_now_ms(), self._reward_until) < 0:
            return self.reward
        self.reward = None
        return None

        if self.lights:
            self.lights.update(self.state.mood(), self.clock_s())

    def event(self, name):
        """Handle a UI event."""
        if name == "approve":
            self.answer("once")
        elif name == "deny":
            self.answer("deny")
        elif name == "defer":
            self.defer_prompt()
        elif name == "pet":
            self.state.flash(MOOD_HEART)
            self._play("tap")
        elif name == "dizzy":
            self.state.flash(DIZZY)
            self._play("tap")
        elif name == "toggle_sound":
            on = self.store.toggle("sound")
            if self.sound:
                self.sound.enable(on)
            self._play("tap")
        elif name == "toggle_leds":
            on = self.store.toggle("leds")
            if self.lights:
                self.lights.enable(on)

    def xfer_label(self):
        return self._xfer_name

    def _play(self, cue):
        if self.sound:
            self.sound.play(cue)
