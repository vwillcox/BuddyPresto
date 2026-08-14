# Wire protocol helpers: newline-delimited UTF-8 JSON in both directions.
#
# Deliberately free of hardware imports so it can be exercised on a host
# with CPython (see tools/test_protocol.py).

import json

try:
    from .config import MAX_LINE
except ImportError:  # running the tests outside the package
    from config import MAX_LINE


class LineReader:
    """Reassembles BLE notifications/writes into whole JSON objects.

    Writes fragment at the MTU boundary, so bytes arrive in arbitrary
    chunks. Accumulate until a newline, then parse. Anything that isn't
    parseable JSON is dropped rather than raised — a malformed line from
    the desktop shouldn't take the pet down.
    """

    def __init__(self, max_line=MAX_LINE):
        self._buf = bytearray()
        self._max = max_line
        self._overflow = False

    def feed(self, data):
        out = []
        for byte in data:
            if byte == 0x0A or byte == 0x0D:  # \n or \r
                if self._overflow:
                    # We threw part of this line away; it can't be parsed.
                    self._overflow = False
                    self._buf = bytearray()
                    continue
                if self._buf:
                    obj = self._parse(self._buf)
                    if obj is not None:
                        out.append(obj)
                    self._buf = bytearray()
            elif len(self._buf) < self._max:
                self._buf.append(byte)
            else:
                # Line is longer than we're willing to hold. Drop it and
                # resync on the next newline.
                self._overflow = True
                self._buf = bytearray()
        return out

    @staticmethod
    def _parse(buf):
        if buf[0] != 0x7B:  # '{' — the protocol is objects only
            return None
        try:
            obj = json.loads(bytes(buf).decode())
        except (ValueError, UnicodeError):
            return None
        return obj if isinstance(obj, dict) else None


def encode(obj):
    """One JSON object, newline terminated, ready to notify."""
    return (json.dumps(obj) + "\n").encode()


def ack(cmd, ok=True, n=0, error=None, data=None):
    """Every `cmd` the desktop sends expects a matching ack."""
    msg = {"ack": cmd, "ok": ok, "n": n}
    if error is not None:
        msg["error"] = error
    if data is not None:
        msg["data"] = data
    return msg


def permission(request_id, decision):
    """decision is "once" (approve this call) or "deny"."""
    return {"cmd": "permission", "id": request_id, "decision": decision}


def sanitise_name(value, limit=24):
    """Names arrive from the desktop and get persisted, rendered, and
    echoed back inside JSON. Keep them printable and bounded."""
    if not isinstance(value, str):
        return ""
    out = []
    for ch in value:
        if len(out) >= limit:
            break
        # Printable ASCII only, and no quote or backslash: these names get
        # persisted and rendered, and on the integrated build they also go
        # out over a line-based serial protocol.
        if 0x20 <= ord(ch) < 0x7F and ch not in '"\\':
            out.append(ch)
    return "".join(out).strip()


def safe_filename(path):
    """Validate a `file.path` from a folder push.

    The desktop sends whatever filenames were in the dropped folder, so
    reject anything that could escape the character directory. Returns the
    bare filename, or None if we won't accept it.
    """
    if not isinstance(path, str) or not path or len(path) > 64:
        return None
    if path.startswith("/") or "\\" in path:
        return None
    # No recursion in the push protocol, so a separator means something odd.
    if "/" in path or path in (".", "..") or path.startswith("."):
        return None
    for ch in path:
        if not (ch.isalpha() or ch.isdigit() or ch in "._-"):
            return None
    return path
