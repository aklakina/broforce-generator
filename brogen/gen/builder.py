"""Grid toolkit shared by all generation passes.

Coordinates are block cells with ``y == 0`` at the bottom. Rectangles are inclusive on both ends and
are clipped to the map, so features can draw near the edges without bounds checks.
"""
from ..level import EMPTY, Level
from ..triggers import Trigger

LADDERS = frozenset(['Ladder', 'MetalLadder', 'CityLadder', 'DesertLadder', 'AlienLadder'])
BRIDGES = frozenset(['Bridge', 'Bridge2', 'MetalBridge', 'MetalBridge2', 'SacredBridge', 'AlienBridge'])
# foreground cells a character can occupy
PASSABLE = frozenset([EMPTY]) | LADDERS


class Builder:
    def __init__(self, width, height, rng, palette):
        self.level = Level(width, height)
        self.w, self.h = width, height
        self.rng = rng
        self.pal = palette
        self.fg, self.bg = self.level.fg, self.level.bg
        self.taken = set()      # cells already used by a gameplay doodad
        self.quiet = []         # (x0, x1) column ranges kept free of enemies and hazards
        self.protected = set()  # cells later passes must not carve or overwrite (structures)
        self.rooms = []         # Room records registered by structure features
        self.spots = []         # (kind, x0, x1, y) places of interest, e.g. pit floors
        self.no_flag = []       # (x0, x1) column ranges where a checkpoint must not go (rigged ground)
        self.flags = set()      # one-per-level features already used, by name
        self.surface = [0] * width  # outdoor ground height per column, set by the terrain pass

    # ---- queries -----------------------------------------------------
    def inside(self, x, y):
        return 0 <= x < self.w and 0 <= y < self.h

    def get(self, x, y):
        return self.fg[x][y] if 0 <= x < self.w and 0 <= y < self.h else EMPTY

    def solid(self, x, y):
        """True if a character cannot occupy the cell. Below the map and beyond its sides count as solid."""
        if y < 0 or x < 0 or x >= self.w:
            return True
        if y >= self.h:
            return False
        return self.fg[x][y] not in PASSABLE

    def empty(self, x, y):
        return self.inside(x, y) and self.fg[x][y] == EMPTY

    def headroom(self, x, y, limit=8):
        n = 0
        while n < limit and not self.solid(x, y + n):
            n += 1
        return n

    def standable(self, x, y, head=2):
        """An unused cell with a floor directly under it and ``head`` clear cells."""
        if not self.inside(x, y) or (x, y) in self.taken:
            return False
        if not self.solid(x, y - 1) or self.get(x, y - 1) in LADDERS or self.get(x, y - 1) == 'Quicksand':
            return False
        return self.headroom(x, y, head) >= head

    def is_quiet(self, x):
        return any(a <= x <= b for a, b in self.quiet)

    # ---- drawing -----------------------------------------------------
    def put(self, x, y, terrain):
        if 0 <= x < self.w and 0 <= y < self.h:
            self.fg[x][y] = terrain

    def fill(self, x0, y0, x1, y1, terrain):
        for x in range(max(0, x0), min(self.w - 1, x1) + 1):
            col = self.fg[x]
            for y in range(max(0, y0), min(self.h - 1, y1) + 1):
                col[y] = terrain

    def back(self, x0, y0, x1, y1, terrain):
        for x in range(max(0, x0), min(self.w - 1, x1) + 1):
            col = self.bg[x]
            for y in range(max(0, y0), min(self.h - 1, y1) + 1):
                col[y] = terrain

    def dig(self, x0, y0, x1, y1, background=None):
        """Clear foreground cells. With ``background``, the cells that were solid get that wall
        behind them; cells that were already open air stay open, so cave mouths show the sky."""
        for x in range(max(0, x0), min(self.w - 1, x1) + 1):
            fg, bg = self.fg[x], self.bg[x]
            for y in range(max(0, y0), min(self.h - 1, y1) + 1):
                if fg[y] != EMPTY:
                    fg[y] = EMPTY
                    if background is not None:
                        bg[y] = background

    def protect(self, x0, y0, x1, y1):
        for x in range(max(0, x0), min(self.w - 1, x1) + 1):
            for y in range(max(0, y0), min(self.h - 1, y1) + 1):
                self.protected.add((x, y))

    # ---- triggers ----------------------------------------------------
    def trigger(self, x0, y0, x1, y1, actions):
        """Add an Area trigger over (x0, y0)..(x1, y1) with a name unique within the level."""
        t = Trigger('brogen%d' % (len(self.level.triggers) + 1), x0, y0, x1, y1, actions)
        self.level.triggers.append(t)
        return t

    # ---- doodads -----------------------------------------------------
    def add(self, x, y, type, variation=0, reserve=((0, 0),), **kw):
        """Place a doodad and mark the cells it occupies (offsets relative to its anchor) as used."""
        d = self.level.add(x, y, type, variation, **kw)
        for dx, dy in reserve:
            self.taken.add((x + dx, y + dy))
        return d

    def decorate(self, x, y, type, variation=0):
        """Place a purely visual doodad; it does not block gameplay placement."""
        return self.level.add(x, y, type, variation)

    def free(self, x, y, cells=((0, 0),)):
        return all((x + dx, y + dy) not in self.taken for dx, dy in cells)


class Room:
    """An enclosed space made by a structure: interior cell range plus what it is for."""

    __slots__ = ('x0', 'y0', 'x1', 'y1', 'kind')

    def __init__(self, x0, y0, x1, y1, kind='room'):
        self.x0, self.y0, self.x1, self.y1, self.kind = x0, y0, x1, y1, kind

    @property
    def width(self):
        return self.x1 - self.x0 + 1
