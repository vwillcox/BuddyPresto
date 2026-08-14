# Text adapter.
#
# Standalone, the buddy draws with PicoGraphics' built-in bitmap fonts.
# Dropped into the MacStatP project it borrows that project's
# "Presto Techno" face instead, so both modes on one board share a voice.
# Either way the UI just calls text()/width() with a pixel size.

LEFT, CENTER, RIGHT = 0, 1, 2


class Type:
    def __init__(self, display, font=None, caps=False):
        """font: the MacStatP `font` module, or None for bitmap8.
        caps: uppercase everything (that face has no lowercase)."""
        self._d = display
        self._font = font
        self._caps = caps or font is not None

    def _prep(self, s):
        s = str(s)
        return s.upper() if self._caps else s

    def width(self, s, size):
        s = self._prep(s)
        if self._font:
            return int(self._font.width(s, size))
        # measure_text reads whatever font is currently selected.
        self._d.set_font("bitmap8")
        return self._d.measure_text(s, _scale(size))

    def text(self, s, x, y, size, align=LEFT):
        """Draw with the cap-line of the text at y."""
        s = self._prep(s)
        if self._font:
            self._font.text(self._d, s, x, y, size, align=align)
            return
        scale = _scale(size)
        if align != LEFT:
            w = self._d.measure_text(s, scale)
            x -= w if align == RIGHT else w // 2
        self._d.set_font("bitmap8")
        self._d.text(s, int(x), int(y), -1, scale)

    def line_height(self, size):
        return int(size * 1.45)

    def fit(self, s, size, max_width):
        """Truncate to fit, with an ellipsis if anything was dropped.

        Measuring text is a Python loop over the glyph table, so the way
        the cut is found matters more than it looks: trimming one
        character per measurement is quadratic and cost ~440 ms for six
        transcript lines on the board. Instead, measure once, estimate the
        cut proportionally, and step the last character or two — the
        estimate is close because text is near-uniform in width, so this
        is two or three measurements rather than fifty.
        """
        s = self._prep(s)
        # No real face averages under 0.4 em, so anything past this could
        # not possibly fit and needn't be measured at all.
        cap = int(max_width / (size * 0.4)) + 4
        clipped = len(s) > cap
        if clipped:
            s = s[:cap]

        full = self.width(s, size)
        if not clipped and full <= max_width:
            return s

        budget = max_width - self.width("...", size)
        if budget <= 0:
            return "..."
        # The estimate only has to land close; the steps below decide.
        # They test the exact predicate — the whole string *including* the
        # ellipsis — because a face's tracking sits between the two, so
        # width(s + "...") is not width(s) + width("...").
        n = min(len(s), max(0, int(len(s) * budget / full)) if full else 0)
        while n > 0 and self.width(s[:n] + "...", size) > max_width:
            n -= 1
        while n < len(s) and self.width(s[:n + 1] + "...", size) <= max_width:
            n += 1
        return s[:n] + "..."


def _scale(size):
    # bitmap8 is 8px tall at scale 1.
    return max(1, int(round(size / 8.0)))
