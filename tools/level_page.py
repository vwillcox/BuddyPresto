"""Build a trophy-cabinet page for the pet: level, progress, rewards.

    python3 tools/level_page.py                 # read the board, write build/buddy.html
    python3 tools/level_page.py --open          # ...and open it
    python3 tools/level_page.py --serve         # http://localhost:8770, rebuilt per load
    python3 tools/level_page.py --state s.json  # from a saved state file
    python3 tools/level_page.py --level 7       # make one up, for a look

The page is one self-contained HTML file — every picture of the pet is
rendered here with the device's own drawing code and embedded, so it opens
from disk with nothing to fetch and no server involved.

Reading the live state needs the board's serial port, which the MacStatP
LaunchAgent holds while it's running. Stop it first:

    launchctl unload ~/Library/LaunchAgents/local.statusdisplay.agent.plist
"""

import argparse
import base64
import glob
import io
import json
import os
import subprocess
import sys
import webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

from buddy import art, rewards, theme  # noqa: E402
from buddy.config import TOKENS_PER_LEVEL  # noqa: E402
from buddy.state import IDLE  # noqa: E402
from buddy.store import DEFAULTS  # noqa: E402

DEMO = dict(DEFAULTS, name="Presto", tokens=int(TOKENS_PER_LEVEL * 7.4),
            approvals=42, denials=3, velocity=[8, 11, 9, 14, 7, 12, 9, 10],
            nap=5340)


# --- getting the numbers --------------------------------------------------


def read_board(port=None):
    """Pull /buddy_state.json off the board with mpremote."""
    port = port or next(iter(sorted(glob.glob("/dev/cu.usbmodem*"))), None)
    if not port:
        return None, "no board on USB"
    try:
        out = subprocess.run(
            ["mpremote", "connect", port, "fs", "cat", ":buddy_state.json"],
            capture_output=True, timeout=25)
    except (OSError, subprocess.TimeoutExpired) as e:
        return None, "mpremote: %s" % e
    if out.returncode != 0:
        detail = out.stderr.decode(errors="replace").strip().splitlines()
        hint = detail[-1] if detail else "failed"
        if "no such file" in hint.lower():
            hint = "the pet has not saved any state yet"
        return None, hint
    try:
        # mpremote echoes the command it ran before the file contents.
        body = out.stdout.decode(errors="replace")
        return json.loads(body[body.index("{"):]), None
    except (ValueError, UnicodeError) as e:
        return None, "unparseable state: %s" % e


# --- pictures -------------------------------------------------------------


def render_pet(level, size=200, scale=3, t=1.4):
    """One PNG of the pet at a given level, as a data URI."""
    from pilshim import PILDisplay

    class Surface:
        def __init__(self, shim):
            self._shim = shim

        def __getattr__(self, name):
            return getattr(self._shim, name)

        def triangle(self, x0, y0, x1, y1, x2, y2):
            self._shim.polygon([(x0, y0), (x1, y1), (x2, y2)])

    shim = PILDisplay(w=size, h=size, scale=scale)
    d = Surface(shim)
    pens = theme.Pens(d)
    pens.set(theme.CARD)
    d.clear()
    art.draw(d, pens, IDLE, t, size // 2, int(size * 0.46),
             int(size * 0.30), tier=3, level=level)
    buf = io.BytesIO()
    shim.resolve().save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


# --- the page -------------------------------------------------------------


def rgb(c):
    return "rgb(%d,%d,%d)" % c


CSS = """
:root {
  --bg: %(bg)s; --card: %(card)s; --border: %(border)s;
  --title: %(title)s; --text: %(text)s; --muted: %(muted)s;
  --accent: %(accent)s; --gold: %(gold)s;
}
* { box-sizing: border-box; }
body {
  margin: 0; padding: 2.5rem 1.25rem 4rem; background: var(--bg);
  color: var(--text); font: 16px/1.55 ui-sans-serif, -apple-system,
  "Helvetica Neue", sans-serif;
}
.wrap { max-width: 60rem; margin: 0 auto; }
h1 { color: var(--title); font-size: 1.6rem; margin: 0 0 .25rem; }
h2 { color: var(--title); font-size: 1.05rem; letter-spacing: .08em;
     text-transform: uppercase; margin: 2.5rem 0 1rem; }
.sub { color: var(--muted); margin: 0 0 2rem; }
.hero { display: flex; gap: 1.75rem; align-items: center; flex-wrap: wrap;
        background: var(--card); border: 1px solid var(--border);
        border-radius: 1rem; padding: 1.5rem; }
.hero img { width: 200px; height: 200px; border-radius: .75rem; }
.hero .facts { flex: 1 1 18rem; }
.level { font-size: 3rem; line-height: 1; color: var(--title);
         font-weight: 700; }
.level span { font-size: 1rem; color: var(--muted); font-weight: 400;
              letter-spacing: .1em; text-transform: uppercase; }
.bar { height: .6rem; background: rgba(255,255,255,.07); border-radius: 1rem;
       overflow: hidden; margin: 1rem 0 .5rem; }
.bar div { height: 100%%; background: var(--accent); border-radius: 1rem; }
.next { color: var(--muted); font-size: .95rem; }
.next b { color: var(--accent); font-weight: 600; }
.stats { display: grid; gap: .75rem 2rem; margin-top: 1.25rem;
         grid-template-columns: repeat(auto-fit, minmax(9rem, 1fr)); }
.stats div { border-top: 1px solid var(--border); padding-top: .5rem; }
.stats dt { color: var(--muted); font-size: .78rem; letter-spacing: .07em;
            text-transform: uppercase; }
.stats dd { margin: .15rem 0 0; color: var(--title); font-size: 1.15rem; }
.ladder { display: grid; gap: 1rem;
          grid-template-columns: repeat(auto-fill, minmax(11rem, 1fr)); }
.card { background: var(--card); border: 1px solid var(--border);
        border-radius: .9rem; padding: 1rem; text-align: center; }
.card.earned { border-color: var(--accent); }
.card.now { border-color: var(--gold); box-shadow: 0 0 0 1px var(--gold); }
.card img { width: 100%%; max-width: 8rem; border-radius: .6rem; }
.card.locked img { filter: grayscale(1) brightness(.45); }
.card .lv { font-size: .72rem; letter-spacing: .1em; color: var(--muted);
            text-transform: uppercase; margin-top: .6rem; }
.card .name { color: var(--title); font-weight: 600; margin: .2rem 0; }
.card .blurb { color: var(--muted); font-size: .82rem; }
.card .slot { display: inline-block; margin-top: .5rem; font-size: .68rem;
              letter-spacing: .08em; text-transform: uppercase;
              color: var(--muted); border: 1px solid var(--border);
              border-radius: 1rem; padding: .1rem .5rem; }
footer { color: var(--muted); font-size: .85rem; margin-top: 3rem;
         border-top: 1px solid var(--border); padding-top: 1rem; }
code { background: rgba(255,255,255,.06); padding: .1rem .35rem;
       border-radius: .3rem; font-size: .85em; }
.warn { background: rgba(255,178,40,.1); border: 1px solid rgba(255,178,40,.4);
        color: #ffce7a; border-radius: .6rem; padding: .75rem 1rem;
        margin-bottom: 1.5rem; font-size: .9rem; }
"""


def build(state, source_note, warning=None):
    level = state["tokens"] // TOKENS_PER_LEVEL
    into = state["tokens"] % TOKENS_PER_LEVEL
    pct = into * 100.0 / TOKENS_PER_LEVEL
    nxt = rewards.next_reward(level)
    velocity = sorted(state.get("velocity") or [])
    median = velocity[len(velocity) // 2] if velocity else None

    cards = []
    for lvl, _key, slot, name, blurb in rewards.LADDER:
        earned = lvl <= level
        classes = "card" + (" earned" if earned else " locked")
        if lvl == level:
            classes += " now"
        cards.append(
            '<div class="%s"><img src="%s" alt="the pet at level %d">'
            '<div class="lv">Level %d</div><div class="name">%s</div>'
            '<div class="blurb">%s</div><span class="slot">%s</span></div>'
            % (classes, render_pet(lvl, 160), lvl, lvl, name,
               blurb if earned else "Locked", slot))

    stats = [("Tokens fed", "{:,}".format(state["tokens"])),
             ("Approved", str(state["approvals"])),
             ("Denied", str(state["denials"])),
             ("Typical reply", "%ds" % median if median else "—"),
             ("Time asleep", _hours(state.get("nap", 0)))]

    html = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>%(name)s — level %(level)d</title>
<style>%(css)s</style></head>
<body><div class="wrap">
<h1>%(name)s</h1>
<p class="sub">Claude desk pet, Pimoroni Presto</p>
%(warning)s
<div class="hero">
  <img src="%(pet)s" alt="the pet as it looks now">
  <div class="facts">
    <div class="level">%(level)d <span>level</span></div>
    <div class="bar"><div style="width:%(pct).1f%%"></div></div>
    <div class="next">%(next)s</div>
    <dl class="stats">%(stats)s</dl>
  </div>
</div>
<h2>Rewards</h2>
<div class="ladder">%(cards)s</div>
<footer>%(source)s · one level per %(per)s output tokens ·
regenerate with <code>python3 tools/level_page.py</code></footer>
</div></body></html>
""" % {
        "css": CSS % {"bg": rgb(theme.BG), "card": rgb(theme.CARD),
                      "border": rgb(theme.BORDER), "title": rgb(theme.TITLE),
                      "text": rgb(theme.TEXT), "muted": rgb(theme.MUTED),
                      "accent": rgb(theme.CORAL), "gold": rgb(theme.AMBER)},
        "name": state.get("name") or "Buddy",
        "level": level,
        "pct": pct,
        "pet": render_pet(level, 220),
        "next": ("<b>%s</b> at level %d — %s tokens to go"
                 % (nxt[3], nxt[0], "{:,}".format(TOKENS_PER_LEVEL - into))
                 if nxt else "<b>Every reward earned.</b> Monarch of the desk."),
        "stats": "".join("<div><dt>%s</dt><dd>%s</dd></div>" % s for s in stats),
        "cards": "".join(cards),
        "source": source_note,
        "per": "{:,}".format(TOKENS_PER_LEVEL),
        "warning": ('<div class="warn">%s</div>' % warning) if warning else "",
    }
    return html


def _hours(seconds):
    seconds = int(seconds)
    if seconds < 3600:
        return "%dm" % (seconds // 60)
    return "%dh %dm" % (seconds // 3600, (seconds % 3600) // 60)


def serve(make_page, port):
    """Serve the page on localhost, rebuilt on each load.

    Handy for leaving open in a tab: reload and the numbers are current.
    Bound to localhost only — this is your pet's stats, not the internet's.
    """
    import http.server

    last = [None]

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path not in ("/", "/index.html", "/buddy.html"):
                self.send_error(404)
                return
            try:
                body = make_page().encode()
                last[0] = body
            except Exception as e:                  # keep serving the last
                if last[0] is None:                 # good page if the board
                    self.send_error(500, str(e))    # vanishes mid-session
                    return
                print("rebuild failed (%s); serving the previous page" % e,
                      file=sys.stderr)
                body = last[0]
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass                                     # quiet

    httpd = http.server.HTTPServer(("127.0.0.1", port), Handler)
    print("http://localhost:%d  (ctrl-c to stop)" % port)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nbye")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(HERE, "..", "build", "buddy.html"))
    ap.add_argument("--serve", action="store_true",
                    help="serve on localhost instead of writing a file")
    ap.add_argument("--http-port", type=int, default=8770,
                    help="port for --serve (default 8770)")
    ap.add_argument("--state", help="a saved buddy_state.json instead of the board")
    ap.add_argument("--level", type=int, help="pretend, for a look at the ladder")
    ap.add_argument("--port", help="serial port (default: first usbmodem)")
    ap.add_argument("--status", default=os.path.join(HERE, "..", "..", "MacStatP"),
                    help="MacStatP checkout, for the drawing shim")
    ap.add_argument("--open", action="store_true", help="open it when done")
    args = ap.parse_args()

    status = args.status
    if not os.path.isdir(status):
        status = os.path.join(HERE, "..", "..", "Status-Display")
    sys.path.insert(0, os.path.join(status, "host"))

    def page():
        warning = None
        if args.level is not None:
            state = dict(DEMO, tokens=args.level * TOKENS_PER_LEVEL)
            note = "Made up, for a look at the ladder"
        elif args.state:
            with open(args.state) as f:
                state = dict(DEFAULTS, **json.load(f))
            note = "From %s" % os.path.basename(args.state)
        else:
            live, err = read_board(args.port)
            if live:
                state = dict(DEFAULTS, **live)
                note = "Read from the board"
            else:
                state = dict(DEMO)
                note = "Sample figures"
                warning = ("Couldn't read the board (%s), so these are made "
                           "up. Stop the MacStatP agent to free the serial "
                           "port, or pass --state." % err)
                print("warning:", warning, file=sys.stderr)
        return build(state, note, warning)

    if args.serve:
        serve(page, args.http_port)
        return

    html = page()
    out = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w") as f:
        f.write(html)
    print("wrote %s (%.0f KB)" % (out, len(html) / 1024.0))
    if args.open:
        webbrowser.open("file://" + out)


if __name__ == "__main__":
    main()
