# Piezo chirps. Every cue is a short (frequency Hz, duration ms) sequence
# played on a task, so nothing blocks the render loop.

import asyncio

from presto import Buzzer

from .config import BUZZER_PIN

CUES = {
    "attention": ((880, 90), (0, 60), (880, 90), (0, 60), (1175, 140)),
    "approve": ((784, 80), (1047, 120)),
    "deny": ((392, 110), (294, 160)),
    "levelup": ((523, 90), (659, 90), (784, 90), (1047, 200)),
    "connect": ((659, 70), (988, 110)),
    "tap": ((1319, 25),),
}


class Sound:
    def __init__(self, enabled=True):
        self._buzzer = Buzzer(BUZZER_PIN)
        self._enabled = enabled
        self._task = None

    def enable(self, on):
        self._enabled = on
        if not on:
            self.stop()

    def stop(self):
        if self._task:
            self._task.cancel()
            self._task = None
        self._buzzer.set_tone(-1)

    def play(self, cue):
        if not self._enabled or cue not in CUES:
            return
        # A new cue interrupts whatever was playing.
        if self._task:
            self._task.cancel()
        self._task = asyncio.create_task(self._play(CUES[cue]))

    async def _play(self, sequence):
        try:
            for freq, ms in sequence:
                self._buzzer.set_tone(freq if freq else -1)
                await asyncio.sleep_ms(ms)
        finally:
            self._buzzer.set_tone(-1)
            self._task = None
