# Folder push receiver.
#
# The Hardware Buddy window streams the flat contents of a dropped folder:
#   char_begin -> (file -> chunk* -> file_end)* -> char_end
# Each step is acked before the desktop sends the next, so we never have to
# buffer more than one chunk.
#
# The desktop sends whatever filenames were in the dropped folder, so every
# path is validated before it reaches the filesystem.

import binascii
import os

try:
    from .config import CHAR_DIR, MAX_PUSH_BYTES, FS_HEADROOM_BYTES
    from .protocol import ack, safe_filename
except ImportError:
    from config import CHAR_DIR, MAX_PUSH_BYTES, FS_HEADROOM_BYTES
    from protocol import ack, safe_filename


class Xfer:
    def __init__(self, root=CHAR_DIR, on_complete=None):
        self._root = root
        self._on_complete = on_complete
        self._reset()

    def _reset(self):
        if getattr(self, "_fh", None):
            try:
                self._fh.close()
            except OSError:
                pass
        self._fh = None
        self._dir = None
        self._name = None
        self._written = 0       # bytes in the current file
        self._total_written = 0  # bytes in this transfer
        self._budget = 0

    @property
    def active(self):
        return self._dir is not None

    def handle(self, cmd, obj):
        """Returns an ack dict for a push command, or None if `cmd` isn't
        one of ours."""
        if cmd == "char_begin":
            return self._begin(obj)
        if cmd == "file":
            return self._file(obj)
        if cmd == "chunk":
            return self._chunk(obj)
        if cmd == "file_end":
            return self._file_end()
        if cmd == "char_end":
            return self._end()
        return None

    # --- steps ------------------------------------------------------------

    def _begin(self, obj):
        self._reset()

        name = _safe_dirname(obj.get("name"))
        if not name:
            return ack("char_begin", False, error="bad name")

        total = obj.get("total")
        if not isinstance(total, int) or total < 0 or total > MAX_PUSH_BYTES:
            return ack("char_begin", False, error="too large")
        if not _room_for(total, self._root):
            return ack("char_begin", False, error="no space")

        path = self._root + "/" + name
        try:
            _mkdir(self._root)
            _mkdir(path)
            _empty(path)
        except OSError as e:
            return ack("char_begin", False, error="fs %s" % e)

        self._dir = path
        self._name = name
        self._budget = total
        return ack("char_begin")

    def _file(self, obj):
        if not self.active:
            return ack("file", False, error="no transfer")
        if self._fh:
            # Previous file never got its file_end; close it and move on.
            self._close()

        name = safe_filename(obj.get("path"))
        if not name:
            return ack("file", False, error="bad path")

        try:
            self._fh = open(self._dir + "/" + name, "wb")
        except OSError as e:
            return ack("file", False, error="open %s" % e)
        self._written = 0
        return ack("file")

    def _chunk(self, obj):
        if not self._fh:
            return ack("chunk", False, error="no file")

        data = obj.get("d")
        if not isinstance(data, str):
            return ack("chunk", False, error="bad chunk")
        try:
            raw = binascii.a2b_base64(data)
        except (ValueError, OSError):
            return ack("chunk", False, error="bad base64")

        if self._total_written + len(raw) > self._budget + 4096:
            # More bytes than char_begin advertised — stop before we chew
            # through the filesystem.
            self._reset()
            return ack("chunk", False, error="over budget")

        try:
            self._fh.write(raw)
        except OSError as e:
            self._reset()
            return ack("chunk", False, error="write %s" % e)

        self._written += len(raw)
        self._total_written += len(raw)
        return ack("chunk", n=self._written)

    def _file_end(self):
        if not self._fh:
            return ack("file_end", False, error="no file")
        size = self._written
        self._close()
        return ack("file_end", n=size)

    def _end(self):
        if not self.active:
            return ack("char_end", False, error="no transfer")
        self._close()
        name = self._name
        try:
            with open(self._root + "/active", "w") as f:
                f.write(name)
        except OSError:
            pass
        self._reset()
        if self._on_complete:
            try:
                self._on_complete(name)
            except Exception as e:  # a bad pack shouldn't kill the bridge
                print("[xfer] on_complete:", e)
        return ack("char_end")

    def _close(self):
        if self._fh:
            try:
                self._fh.close()
            except OSError:
                pass
            self._fh = None


# --- helpers --------------------------------------------------------------


def _safe_dirname(name, limit=24):
    if not isinstance(name, str):
        return None
    out = []
    for ch in name.lower():
        if len(out) >= limit:
            break
        if ch.isalpha() or ch.isdigit() or ch in "._-":
            out.append(ch)
    clean = "".join(out).strip("._-")
    return clean or None


def _mkdir(path):
    try:
        os.mkdir(path)
    except OSError:
        pass  # already there


def _empty(path):
    for entry in os.listdir(path):
        try:
            os.remove(path + "/" + entry)
        except OSError:
            pass


def _room_for(size, root):
    try:
        stat = os.statvfs(root if _exists(root) else "/")
    except (OSError, AttributeError):
        return True  # can't tell; let the write fail instead
    free = stat[0] * stat[3]  # f_bsize * f_bavail
    return free > size + FS_HEADROOM_BYTES


def _exists(path):
    try:
        os.stat(path)
        return True
    except OSError:
        return False


def active_pack(root=CHAR_DIR):
    """Name of the last successfully pushed pack, or None."""
    try:
        with open(root + "/active") as f:
            name = f.read().strip()
    except OSError:
        return None
    return name if name and _exists(root + "/" + name) else None
