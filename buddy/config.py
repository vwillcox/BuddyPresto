# Tunables for BuddyPresto. Everything you'd reasonably want to poke at
# lives here so the rest of the modules stay free of magic numbers.

# --- BLE ------------------------------------------------------------------

# The desktop picker filters on a name starting with "Claude", so keep the
# prefix. A few bytes of the chip ID get appended at runtime to keep two
# Prestos apart in the scan list.
BLE_NAME_PREFIX = "Claude Presto"

NUS_SERVICE = "6e400001-b5a3-f393-e0a9-e50e24dcca9e"
NUS_RX = "6e400002-b5a3-f393-e0a9-e50e24dcca9e"  # desktop -> device (write)
NUS_TX = "6e400003-b5a3-f393-e0a9-e50e24dcca9e"  # device -> desktop (notify)

ADV_INTERVAL_US = 250_000
# Largest MTU we'll accept; macOS typically settles around 185.
PREFERRED_MTU = 517
# Biggest single write the desktop can make (sized for PREFERRED_MTU - 3).
RX_BUFFER = 600
# Longest line we'll reassemble before giving up and resyncing.
MAX_LINE = 4096

# --- Liveness -------------------------------------------------------------

# REFERENCE.md: heartbeat every 10s, treat as dead after ~30s of silence.
LIVE_TIMEOUT_MS = 30_000

# --- Progression ----------------------------------------------------------

TOKENS_PER_LEVEL = 50_000
VELOCITY_SAMPLES = 8

# --- Display --------------------------------------------------------------

# 240x240 (line-doubled to the panel's 480x480). Much smoother to animate
# than full_res, and text is still perfectly legible on a 4" screen. Set
# FULL_RES = True if you'd rather have crisp 480x480 at a lower frame rate.
FULL_RES = False
TARGET_FPS = 20
BACKLIGHT_AWAKE = 1.0
BACKLIGHT_ASLEEP = 0.35

# --- Feel -----------------------------------------------------------------

BUZZER_PIN = 43
NUM_LEDS = 7

# How long the one-shot moods stay on screen.
CELEBRATE_MS = 4000
HEART_MS = 2500
DIZZY_MS = 2500
THINK_MS = 1600
MUNCH_MS = 2200
WAVE_MS = 2600
SULK_MS = 3000
# The unlock banner outlasts the fireworks so it can be read.
REWARD_BANNER_MS = 9000

# Sessions running at once before "busy" becomes "swamped".
JUGGLE_AT = 3
# Output tokens in one heartbeat worth reacting to, and how often the pet
# is allowed to react — the desktop sends a count every 10s and a pet that
# chews continuously is just noise.
MUNCH_TOKENS = 1500
MUNCH_EVERY_MS = 25_000
# Answering a prompt this fast earns a heart.
SNAPPY_REPLY_S = 20

# --- Storage --------------------------------------------------------------

STATE_FILE = "/buddy_state.json"
CHAR_DIR = "/characters"
# The protocol caps a folder push at 1.8MB; refuse anything larger, and
# always leave this much filesystem free.
MAX_PUSH_BYTES = 1_800_000
FS_HEADROOM_BYTES = 512_000
