# Palette and pen cache.
#
# The colours deliberately match the MacStatP dashboard's dark theme
# so the buddy doesn't look like a different device when the two share a
# board. `Pens` has the same shape as that project's, so the integrated
# build can hand its own instance straight in.

BG = (6, 8, 12)
CARD = (19, 23, 31)
BORDER = (44, 53, 68)
TITLE = (232, 238, 248)
TEXT = (198, 208, 226)
MUTED = (112, 126, 150)
TRACK = (32, 38, 50)

CORAL = (217, 119, 87)      # the buddy itself
CORAL_DARK = (150, 74, 52)
CREAM = (245, 238, 230)
GREEN = (54, 222, 138)
AMBER = (255, 178, 40)
RED = (255, 72, 92)
PINK = (235, 96, 140)
PURPLE = (154, 100, 255)
CYAN = (0, 194, 255)
WHITE = (255, 255, 255)
BLACK = (0, 0, 0)


def dim(c, f):
    return (int(c[0] * f), int(c[1] * f), int(c[2] * f))


def mix(a, b, t):
    return (int(a[0] + (b[0] - a[0]) * t),
            int(a[1] + (b[1] - a[1]) * t),
            int(a[2] + (b[2] - a[2]) * t))


class Pens:
    """Caches created pens so redraws don't churn the palette."""

    def __init__(self, display):
        self.d = display
        self._cache = {}

    def __call__(self, colour):
        p = self._cache.get(colour)
        if p is None:
            p = self.d.create_pen(colour[0], colour[1], colour[2])
            self._cache[colour] = p
        return p

    def set(self, colour):
        self.d.set_pen(self(colour))
