"""BuddyPresto — a Claude desk pet for the Pimoroni Presto.

Advertises the Nordic UART service the Claude desktop apps speak, then
shows what your sessions are doing and lets you answer permission prompts
from the touchscreen.

Standalone entry point: copy this and the `buddy/` package to the board and
it runs at boot. To use the buddy as one mode inside another app (the
MacStatP dashboard, say), don't run this — drive `BuddyApp` and `UI`
from that app's loop instead.
"""

import asyncio
import gc
import time

from presto import Presto

from buddy.app import BuddyApp
from buddy.config import (
    BACKLIGHT_ASLEEP,
    BACKLIGHT_AWAKE,
    FULL_RES,
    TARGET_FPS,
)
from buddy.lights import Lights
from buddy.sound import Sound
from buddy.state import SLEEP
from buddy.theme import Pens
from buddy.typo import Type
from buddy.ui import UI

FRAME_MS = 1000 // TARGET_FPS


async def render_loop(presto, app, ui):
    touching = False
    last_xy = (0, 0)
    backlight = None
    next_gc = time.ticks_ms()

    while True:
        started = time.ticks_ms()

        presto.touch_poll()
        touch = presto.touch_a
        if touch.touched:
            last_xy = (touch.x, touch.y)
            if not touching:
                touching = True
                ui.press(touch.x, touch.y)
            else:
                # Swipes resolve during the drag: at this frame rate the
                # position at release has lost most of a quick flick.
                ui.drag(touch.x, touch.y, app)
        elif touching:
            touching = False
            event = ui.release(last_xy[0], last_xy[1], app)
            if event:
                app.event(event)

        app.tick()

        want = BACKLIGHT_ASLEEP if app.state.mood() == SLEEP else BACKLIGHT_AWAKE
        if want != backlight:
            backlight = want
            presto.set_backlight(want)

        # A static screen that hasn't changed skips both the drawing and
        # the panel blit.
        if ui.render(app):
            presto.update()

        if time.ticks_diff(time.ticks_ms(), next_gc) >= 0:
            gc.collect()
            next_gc = time.ticks_ms() + 5000

        # Whatever's left of the frame budget goes to the BLE tasks. A
        # folder push is lock-step — one ack per chunk — so while one is
        # running we hand the loop over as fast as we can instead.
        if app.xfer.active:
            await asyncio.sleep_ms(1)
            continue
        spent = time.ticks_diff(time.ticks_ms(), started)
        await asyncio.sleep_ms(max(2, FRAME_MS - spent))


async def main():
    presto = Presto(full_res=FULL_RES, ambient_light=False, layers=1)
    display = presto.display
    width, height = display.get_bounds()

    lights = Lights(presto)
    sound = Sound()
    app = BuddyApp(lights=lights, sound=sound)
    ui = UI(display, Pens(display), Type(display), width, height)

    print("[buddy] advertising as", app.bridge.name)
    print("[buddy] Claude desktop: Developer -> Open Hardware Buddy...")

    await asyncio.gather(
        asyncio.create_task(app.bridge.run()),
        asyncio.create_task(render_loop(presto, app, ui)),
    )


try:
    asyncio.run(main())
except KeyboardInterrupt:
    # Always leave the board reachable over the REPL.
    print("[buddy] interrupted")
