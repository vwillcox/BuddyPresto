# BuddyPresto — a Claude desk pet for the Pimoroni Presto

A MicroPython port of the idea behind
[anthropics/claude-desktop-buddy](https://github.com/anthropics/claude-desktop-buddy):
a little creature that lives on your desk, watches your Claude sessions over
Bluetooth, and lets you approve or deny permission prompts by tapping the
screen instead of reaching for the keyboard.

The reference implementation is C++ for an ESP32/M5StickC. This one is
MicroPython for the Presto's RP2350 + RM2, and uses what that board has that
the stick doesn't: a 480×480 touchscreen, seven RGB LEDs and a piezo.

![the screens](docs/preview.png)

## What it does

- Advertises the Nordic UART service the Claude desktop apps speak, under a
  name starting with `Claude` so their device picker finds it.
- Shows what your sessions are doing: how many are open, how many are
  running, the current one-line summary, and the recent transcript lines.
- When a session blocks on a permission prompt, the pet jumps up and down,
  the LEDs pulse red and the piezo chirps. **ALLOW** and **DENY** are big
  touch targets.
- Keeps score: output tokens feed a level, decisions and how fast you make
  them set the pet's mood, and all of it survives a reboot.
- Accepts the folder push the Hardware Buddy window offers (drag a folder
  onto it), validating every filename before it touches the filesystem.

## Requirements

- A Pimoroni Presto running the
  [Pimoroni MicroPython build](https://github.com/pimoroni/presto/releases/latest)
  — it ships with BLE (btstack) and `aioble` already frozen in.
- Claude for macOS or Windows, with **Help → Troubleshooting → Enable
  Developer Mode** turned on.
- `mpremote` for deploying.

```bash
tools/deploy.sh --run
```

Then in Claude: **Developer → Open Hardware Buddy…**, click **Connect**, and
pick `Claude Presto XXXX` (the suffix is from the board's chip ID, so two
Prestos stay distinguishable).

## Controls

| Gesture | What it does |
|---|---|
| Swipe left / right | Buddy → log → stats → about |
| Tap the about page | Next page of the field guide |
| Tap the pet | Pet it |
| Tap it three times | It gets dizzy |
| Swipe up / down on the log | Scroll |
| Tap **ALLOW** / **DENY** | Answer the pending prompt |
| Tap **X** on a prompt | Look away without answering; it stays pending |
| Tap **SOUND** / **LIGHTS** on stats | Toggle, remembered across reboots |

## Moods

Every one of these is driven by something the desktop actually reports, so
the pet is readable at a glance rather than merely animated. The **about**
screen is the same list on the device itself, each entry drawn with the
real animation beside it — the pet documents itself.

| | |
|---|---|
| **sleep** | no desktop on the other end — screen dims, LEDs breathe |
| **idle** | connected, nothing urgent; it stretches and yawns now and then |
| **busy** | a session is generating; a comet runs round the LEDs |
| **juggle** | three or more sessions at once — orbs orbit the body |
| **think** | a turn just landed (`evt: turn`); thought dots rise |
| **munch** | a lump of output tokens arrived. Tokens are food |
| **attention** | a permission prompt is blocking |
| **celebrate** | you crossed a level (50,000 output tokens each) |
| **heart** | you answered a prompt inside 20 seconds, or petted it |
| **sulk** | you denied something; antennae wilt, it turns away and huffs |
| **wave** | the desktop just reconnected |
| **dizzy** | you tapped it three times |

One-shot moods are ranked, so a turn landing mid-celebration doesn't stomp
on the level-up, and a pending prompt outranks all of them. Munching is
rate limited — the desktop reports tokens every ten seconds and a pet that
chews continuously is just noise.

## Running it inside the Mac status monitor

The board can wear both faces. The
[MacStatP](https://github.com/vwillcox/MacStatP/tree/withBuddy) dashboard
carries the integration on its `withBuddy` branch: clone the two side by
side and its `tools/deploy.sh` picks this package up automatically
(`BUDDY_SRC=none` to opt out), and its `device/main.py` gains a second mode:

```bash
git clone https://github.com/vwillcox/BuddyPresto.git
git clone -b withBuddy https://github.com/vwillcox/MacStatP.git
cd MacStatP && tools/deploy.sh --run   # both faces, one board
```

- **Swipe down from the top edge** to switch between the dashboard and the
  pet, either way. The choice is remembered on the SD card.
- The BLE bridge runs in **both** modes, so the LEDs stay an ambient status
  light while you're looking at the dashboard.
- A permission prompt pulls the pet to the front on its own, and drops you
  back to the dashboard once you've answered.

The pet borrows that project's display face and palette in this mode, so it
looks like it belongs to the same device. Everything specific to it is in
that repo's `device/buddy_mode.py`; if this package isn't on the board, the
dashboard runs exactly as it did before.

One caveat worth knowing: that project overclocks the RP2350 to 264 MHz.
The radio is driven over PIO SPI, so if BLE turns out to be flaky there,
drop `CLOCK_HZ` in its `device/main.py` back to 200 MHz and compare.

## Levels and rewards

Output tokens are what feed the pet: 50,000 of them is a level. A level
used to be a number and a firework — now each one unlocks something it
keeps, so the thing on your desk visibly changes as it eats.

| | | | |
|---|---|---|---|
| 1 sprout | 2 bow tie | 3 glasses | 4 beanie |
| 5 mint coat | 6 scarf | 7 shades | 8 headphones |
| 9 party hat | 10 violet coat | 11 cape | 12 crown |
| 13 **an egg** | 14 star badge | 15 **it hatched** | 16 goggles |
| 17 mini bobble | 18 gold coat | 19 **mini grew up** | 20 wings |
| 21 mini in mint | 22 halo | 23 **mini hops** | 24 mini crown |

Rewards sit in slots — head, face, neck, coat, back, badge — and the
highest one earned in each slot is worn, so the pet accumulates a look
rather than a pile: the halo replaces the crown, but the bow tie stays on.

Halfway up, it stops collecting hats and starts raising something. **An egg
turns up at 13**, rocking now and then; it **hatches at 15**; the hatchling
**grows up at 19**, opening its eyes and sprouting an antenna. After that
the levels dress and train the little one instead — a bobble hat, its own
colour, a hop, and finally a crown of its own. The mini takes its cues from
the big one, so it shuts its eyes when the pet sleeps and goes wide-eyed
when a prompt is waiting.

![the ladder](docs/levels.png)

### The trophy page

```bash
python3 tools/level_page.py --serve   # http://localhost:8770
python3 tools/level_page.py --open    # or just write build/buddy.html
```

Level, progress, stats and the whole ladder, earned rewards in colour and
the rest greyed out. Every picture on it is rendered by the device's own
drawing code and embedded in the page, so it is one self-contained file
with nothing to fetch.

`--serve` rebuilds on each load and binds to localhost only — these are
your pet's numbers, not the internet's. Reading the live state needs the
board's serial port, which the MacStatP agent holds while it runs, so stop
that first or pass `--state` a copy. `--level 24` makes numbers up if you
only want to look at the ladder.

### It rebuilds itself when you level

On the integrated build you don't have to run anything: the page is
regenerated the moment the pet levels up.

The obvious approach — have the generator poll the board — can't work,
because the MacStatP agent holds the serial port. So the announcement goes
the other way. The pet prints one line to its stdout:

```
#B:{"level": 8, "reward": "HEADPHONES", "tokens": 400000, ...}
```

and the agent, which is *already* draining that stream for the dashboard's
`#V:` panel tags, picks it up, saves the figures and rebuilds the page in
the background. No polling, no second connection, and nothing contends for
the port.

The board repeats the announcement every ten minutes, so a line lost while
the agent restarts heals itself; the agent ignores any announcement that
says nothing new, so those repeats cost nothing. Set `BUDDY_REPO` if this
checkout isn't the agent's neighbour, and if it's missing entirely the
agent quietly does nothing.

## What a frame costs

Only the buddy screen animates. The log and stats screens are still
pictures, so they're drawn when something about them changes and skipped
entirely otherwise — which also skips the panel blit. Measured on the board
at 480×480, log screen, six long transcript lines
(`tools/bench_log.py` via `mpremote run`):

| | ms |
|---|---|
| full redraw + blit | 153 |
| unchanged frame (skipped) | **0.2** |
| cutting six lines to width, one character at a time | 438 |
| ...proportional estimate, then step | **52** |

The text fitting mattered more than the drawing did. Measuring a string
walks the glyph table in Python, so trimming one character per measurement
was quadratic and cost more than everything else on screen put together;
`Type.fit` now measures once, estimates the cut proportionally and steps
the last character or two. The result is byte-identical to the naive walk —
there's a property test over 400 random lines against a variable-width face
that says so, which is how an off-by-one from the face's tracking got
caught.

On top of that, the fitted lines are cached against the entries and the
scroll offset, so a static log screen costs nothing at all and the BLE
bridge gets the time instead.

## Testing without Claude

`tools/fake_desktop.py` pretends to be the desktop app — heartbeats, a
`time`/`owner` handshake, `status` polls, permission prompts and folder
pushes — so the board can be exercised before developer mode is anywhere
near it:

```bash
pip3 install bleak
python3 tools/fake_desktop.py --prompt
python3 tools/fake_desktop.py --push ~/Downloads/bufo
```

`tools/preview.py` renders the screens on the Mac (it borrows
MacStatP's Pillow-backed PicoGraphics shim), and
`tools/test_protocol.py` runs the logic that isn't hardware — line framing,
snapshot handling, token accounting, path validation — under CPython:

```bash
python3 tools/preview.py
python3 tools/test_protocol.py
```

## Security: this link is not encrypted

The protocol reference asks devices to require LE Secure Connections
bonding, because transcript snippets and tool-call hints go over this link.
**This device can't.** MicroPython only implements pairing and bonding on
its NimBLE ports (ESP32, STM32, unix); the Presto's rp2 + btstack build has
no pairing support at all, so there is no way to mark the characteristics
encrypted-only from Python. The firmware reports `"sec": false` in its
status ack rather than claiming otherwise, and acks `unpair` as a no-op
because there are no bonds to erase.

In practice: anyone in radio range with a cheap nRF dongle can read your
session summaries and tool hints while the bridge is connected. Fine for a
desk at home; think twice in an office or at a conference. The fix would be
a firmware rebuild with `MICROPY_PY_BLUETOOTH_ENABLE_PAIRING_BONDING` and
the btstack SM plumbing, which is a C change to the Pimoroni build, not
something this project can do from Python.

Two things it *does* do: it refuses folder-push filenames containing `..`,
separators or absolute paths, and it caps a push at 1.8 MB with a
filesystem-headroom check, so a dropped folder can't overwrite `main.py` or
fill the flash.

## Layout

```
main.py              standalone entry point: Presto + asyncio loop
buddy/  config.py    tunables — BLE names, timings, sizes, palette knobs
        rewards.py   the level ladder: what's earned, and which slot
        protocol.py  line framing, acks, name/path validation
        state.py     the snapshot and the mood derived from it
        store.py     persisted stats and settings (/buddy_state.json)
        xfer.py      folder push receiver
        bridge.py    aioble Nordic UART peripheral
        app.py       message dispatch, decisions, per-frame tick
        ui.py        screens and touch, in a scalable 240-unit space
        art.py       the creature, drawn with PicoGraphics primitives
        theme.py     palette and pen cache
        typo.py      text via bitmap8, or a host app's own face
        lights.py    the seven LEDs, per mood
        sound.py     piezo cues
tools/  deploy.sh    copy to the board with mpremote
        fake_desktop.py  BLE central that impersonates the desktop app
        preview.py   render the screens to a PNG on the Mac
        level_page.py  the trophy cabinet, as a standalone HTML file
        bench_log.py what a frame of the log screen costs, on the board
        test_protocol.py CPython tests for the hardware-free modules
```

`app.py` owns no hardware and runs no event loop of its own — the host
drives it. That's what lets the same package be a whole firmware here and
one mode inside the status monitor there.

## Protocol notes

The wire format is Anthropic's, documented in
[REFERENCE.md](https://github.com/anthropics/claude-desktop-buddy/blob/main/REFERENCE.md).
Worth knowing if you're reading the code:

- Notifications fragment at the MTU boundary; both ends reassemble on
  newlines. `bridge.py` chunks outgoing lines at `min(mtu - 3, 180)`.
- The RX characteristic is a `BufferedCharacteristic` with `capture=True` —
  buffered so a full-MTU write isn't truncated to the default 20 bytes,
  capture so back-to-back writes queue instead of overwriting each other.
- `tokens` is the desktop's cumulative count *since it started*. The store
  latches the first value it sees and only credits deltas, so a reboot
  mid-session doesn't hand you five levels, and a desktop restart (the count
  drops) resyncs instead of going backwards.
- The desktop waits for an ack before sending the next chunk of a folder
  push, so a slow render loop throttles the transfer. Both hosts drop frames
  while one is running.

## Licence

MIT.
