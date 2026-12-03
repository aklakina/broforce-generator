"""A coarse lattice of cells laid over the block grid.

Vertical and multi-level layouts are planned on the lattice: a route is a chain of cells, structures
are groups of cells, and links between neighbouring cells become doorways, ladders and shafts. The
lattice is then rendered into blocks.

Wall columns sit at ``xs`` and floor slabs at ``ys``; cell (i, j) is the space between wall ``i`` and
``i + 1`` and between slab ``j`` and ``j + 1``. Column and row sizes may be irregular.
"""
from ..level import EMPTY
from .builder import Room

SKY, EARTH, CAVE, ROOM, YARD = 'sky', 'earth', 'cave', 'room', 'yard'


class Cell:
    """One lattice cell. Its interior spans columns x0..x1 and rows y0..y1; the floor is row y0 - 1."""

    __slots__ = ('i', 'j', 'x0', 'x1', 'y0', 'y1', 'kind', 'style', 'order', 'role', 'reserved', 'shafts', 'ledges')

    def __init__(self, i, j, x0, x1, y0, y1):
        self.i, self.j = i, j
        self.x0, self.x1, self.y0, self.y1 = x0, x1, y0, y1
        self.kind = EARTH
        self.style = None      # (wall, floor, backdrop) for rooms
        self.order = None      # position along the main route, None for cells off it
        self.role = None       # what the garrison pass makes of it
        self.reserved = set()  # interior columns that must stay clear at floor level (doors, ladders, landings)
        self.shafts = set()    # interior columns that must stay clear from floor to ceiling (ladders, holes)
        self.ledges = []       # (x0, x1, y) raised standing surfaces added by the furnishing pass

    @property
    def width(self):
        return self.x1 - self.x0 + 1

    @property
    def height(self):
        return self.y1 - self.y0 + 1

    @property
    def floor(self):
        return self.y0 - 1

    def __repr__(self):
        return 'Cell(%d, %d, %s)' % (self.i, self.j, self.kind)


class Lattice:
    def __init__(self, xs, ys):
        self.xs, self.ys = list(xs), list(ys)
        self.cols, self.rows = len(xs) - 1, len(ys) - 1
        self.cells = {}
        for i in range(self.cols):
            for j in range(self.rows):
                self.cells[(i, j)] = Cell(i, j, xs[i] + 1, xs[i + 1] - 1, ys[j] + 1, ys[j + 1] - 1)
        self.side = {}  # (i, j) -> link kind between cell (i, j) and (i + 1, j)
        self.up = {}    # (i, j) -> (link kind, first hole column, hole width) between cell (i, j) and (i, j + 1)
        self.ladders = {}  # (i, j) -> column of the ladder that goes with that up-link
        self.steps = {}    # (i, j) -> side ('L' or 'R') of the ledge an atrium link climbs to

    def get(self, i, j):
        return self.cells.get((i, j))

    def neighbours(self, cell):
        for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            other = self.cells.get((cell.i + di, cell.j + dj))
            if other is not None:
                yield other

    def link_side(self, a, b, kind):
        """Connect two cells of the same row; ``kind`` is 'door', 'arch' or 'open'."""
        left = a if a.i < b.i else b
        self.side[(left.i, left.j)] = kind
        wall = self.xs[left.i + 1]
        left.reserved.update((wall - 1, wall - 2))
        right = b if left is a else a
        right.reserved.update((wall + 1, wall + 2))

    def link_up(self, lower, upper, kind, column, width=1):
        """Connect a cell with the one above it through a hole ``width`` wide starting at ``column``."""
        self.up[(lower.i, lower.j)] = (kind, column, width)
        cols = range(column - 1, column + width + 1)
        lower.reserved.update(cols)
        upper.reserved.update(cols)
        lower.shafts.update(range(column, column + width))
        upper.shafts.update(range(column, column + width))

    def linked(self, a, b):
        if a.j == b.j:
            return self.side.get((min(a.i, b.i), a.j))
        link = self.up.get((a.i, min(a.j, b.j)))
        return link[0] if link else None


def build_shells(b, lat):
    """Hollow out every room and cave cell. Links are cut afterwards by ``build_links``."""
    pal = b.pal
    for cell in lat.cells.values():
        if cell.kind == ROOM:
            wall, floor, backdrop = cell.style
            b.fill(cell.x0 - 1, cell.y0 - 1, cell.x1 + 1, cell.y1 + 1, wall)
            b.fill(cell.x0 - 1, cell.y0 - 1, cell.x1 + 1, cell.y0 - 1, floor)
            b.fill(cell.x0 - 1, cell.y1 + 1, cell.x1 + 1, cell.y1 + 1, floor)
            b.back(cell.x0 - 1, cell.y0 - 1, cell.x1 + 1, cell.y1 + 1, backdrop)
            b.fill(cell.x0, cell.y0, cell.x1, cell.y1, EMPTY)
    for cell in lat.cells.values():
        if cell.kind == CAVE:
            carve_cave(b, cell)
        elif cell.kind == YARD:
            for x in range(cell.x0 - 1, cell.x1 + 2):  # a deck where there is nothing underfoot
                if b.fg[x][cell.y0 - 1] == EMPTY:
                    b.fg[x][cell.y0 - 1] = pal.bridge
    for cell in lat.cells.values():
        if cell.kind in (ROOM, CAVE):
            b.protect(cell.x0 - 1, cell.y0 - 1, cell.x1 + 1, cell.y1 + 1)


def carve_cave(b, cell):
    """An irregular cavity: level floor near the walls where the doors are, a ragged roof and rubble."""
    rng, pal = b.rng, b.pal
    drop = 0
    for x in range(cell.x0, cell.x1 + 1):
        edge = min(x - cell.x0, cell.x1 - x)
        if rng.random() < 0.45:
            drop = max(0, min(2, drop + rng.choice((-1, 1))))
        roof = cell.y1 - drop - (1 if edge == 0 and cell.height > 5 else 0)
        rubble = 1 if edge >= 3 and x not in cell.reserved and rng.random() < 0.12 else 0
        for y in range(cell.y0 + rubble, roof + 1):
            b.fg[x][y] = EMPTY
            b.bg[x][y] = pal.ground_bg


def _backdrop(b, cell):
    return cell.style[2] if cell.kind == ROOM else b.pal.ground_bg if cell.kind == CAVE else None


def _climbs(lat, cell, side):
    """True if the way up out of ``cell`` is a ladder or a shaft against its wall on ``side``."""
    up = lat.up.get((cell.i, cell.j))
    if not up or up[0] not in ('ladder', 'shaft'):
        return False
    return up[1] == cell.x0 if side == 'L' else up[1] + up[2] - 1 == cell.x1


def build_links(b, lat, door_chance=0.35):
    """Cut the doorways, arches, ladders and shafts that connect the cells."""
    rng, pal = b.rng, b.pal
    for (i, j), kind in lat.side.items():
        a, c = lat.cells[(i, j)], lat.cells[(i + 1, j)]
        x = lat.xs[i + 1]
        height = {'door': 2, 'arch': 3}.get(kind, min(a.height, c.height))
        if _climbs(lat, a, 'R') or _climbs(lat, c, 'L'):
            height = min(height, 3)  # a wall with a climb against it stays a wall above the opening
        backdrop = _backdrop(b, a) or _backdrop(b, c)
        for y in range(a.y0, a.y0 + height):
            b.fg[x][y] = EMPTY
            if backdrop:
                b.bg[x][y] = backdrop
        b.taken.update(((x, a.y0 - 1), (x, a.y0 + height)))  # sill and lintel stay put
        for cell, cx in ((a, x - 1), (c, x + 1)):  # a cave's ragged roof must not close the doorway
            if cell.kind == CAVE:
                for y in range(cell.y0, cell.y0 + height):
                    b.fg[cx][y] = EMPTY
                    b.bg[cx][y] = pal.ground_bg
        if kind == 'door' and ROOM in (a.kind, c.kind) and rng.random() < door_chance:
            b.add(x, a.y0, 'Door', pal.pick(pal.doors), reserve=((0, 0), (0, 1)))
    for (i, j), (kind, column, width) in lat.up.items():
        lower, upper = lat.cells[(i, j)], lat.cells[(i, j + 1)]
        slab = lat.ys[j + 1]
        backdrop = _backdrop(b, upper) or _backdrop(b, lower)
        for x in range(column, column + width):
            b.fg[x][slab] = EMPTY
            if backdrop:
                b.bg[x][slab] = backdrop
            b.taken.add((x, slab))
            for y in range(lower.y0, lower.y1 + 1):  # clear the way up through a cave's low roof
                if lower.kind == CAVE and b.fg[x][y] != EMPTY and y > lower.y0 + 1:
                    b.fg[x][y] = EMPTY
                    b.bg[x][y] = pal.ground_bg
            if upper.kind == CAVE:
                for y in range(upper.y0, upper.y0 + 3):
                    b.fg[x][y] = EMPTY
                    b.bg[x][y] = pal.ground_bg
        if kind == 'shaft':
            # a shaft is climbed on the wall beside it: without a sheer face there, hang a ladder
            left = column == lower.x0
            wall, lx = (column - 1, column) if left else (column + width, column + width - 1)
            if not all(b.solid(wall, y) for y in range(lower.y0 + 3, slab + 1)):
                kind = 'ladder'
                lat.up[(i, j)] = (kind, column, width)
                lat.ladders[(i, j)] = lx
        if kind == 'ladder':
            lx = lat.ladders.get((i, j), column)
            for y in range(lower.y0, slab + 1):
                if b.fg[lx][y] == EMPTY:
                    b.fg[lx][y] = pal.ladder
                b.taken.add((lx, y))


def register_rooms(b, lat):
    """Record every hollow cell on the builder so later passes can find floors to stand things on."""
    for cell in lat.cells.values():
        if cell.kind in (ROOM, CAVE):
            b.rooms.append(Room(cell.x0, cell.y0, cell.x1, cell.y1, 'room' if cell.kind == ROOM else 'tunnel'))
        elif cell.kind == YARD and cell.j > 1:
            b.rooms.append(Room(cell.x0, cell.y0, cell.x1, cell.y1, 'roof'))


def link_climb(b, lat, run, exit_side=None, styles=None):
    """Connect a vertical run of cells (bottom to top).

    Players jump about three and a half blocks, climb any sheer wall, and are stopped by an overhang;
    ladders can be shot away. So every link here keeps a wall face beside it to climb:

      * 'ladder': a two-wide hole against a side wall with a ladder up the wall;
      * 'shaft': the same hole without the ladder, for wall-climbing;
      * 'atrium': each floor slab is cut back to a ledge on alternating sides, with stepping
        platforms across the open space (built by ``build_steps``).

    ``exit_side`` ('L' or 'R') is the side on which the route leaves the top cell, so the top ledge
    of an atrium ends up there.
    """
    rng = b.rng
    low = run[0]
    width = low.width
    style = rng.choice(styles or (('ladder', 'ladder', 'shaft', 'atrium', 'atrium') if 8 <= width <= 13
                                  else ('ladder', 'ladder', 'shaft')))
    if style == 'atrium':
        side = exit_side or rng.choice('LR')
        ledge = max(3, min(5, width // 3))
        for lower, upper in reversed(list(zip(run, run[1:]))):
            column = lower.x0 if side == 'R' else lower.x0 + ledge
            lat.link_up(lower, upper, 'gap', column, width - ledge)
            lat.steps[(lower.i, lower.j)] = side
            side = 'L' if side == 'R' else 'R'
        return
    left = rng.random() < 0.5
    for lower, upper in zip(run, run[1:]):
        column = lower.x0 if left else lower.x1 - 1
        lat.link_up(lower, upper, style, column, 2)
        if style == 'ladder':
            lat.ladders[(lower.i, lower.j)] = lower.x0 if left else lower.x1
            left = not left  # a zigzag of ladders, so one fall does not drop a player down the whole run


def build_steps(b, lat):
    """Stepping platforms up through every atrium: rises of at most three blocks, gaps of at most two."""
    pal = b.pal
    for (i, j), side in lat.steps.items():
        lower, upper = lat.cells[(i, j)], lat.cells[(i, j + 1)]
        _, column, width = lat.up[(i, j)]
        slab = lat.ys[j + 1]
        # where the players stand below: on this cell's own ledge if its floor is cut back, else anywhere
        under = lat.up.get((i, j - 1))
        if under and under[0] == 'gap':
            start = under[1] - 1 if lat.steps.get((i, j - 1)) == 'L' else under[1] + under[2]
        else:
            start = lower.x1 - 2 if side == 'L' else lower.x0 + 2
        target = column - 1 if side == 'L' else column + width  # inner edge of the ledge to reach
        rise = slab - lower.floor
        hops = -(-rise // 3)
        material = lower.style[1] if lower.kind == ROOM else pal.rock
        for k in range(1, hops):
            y = lower.floor + min(3 * k, rise - (hops - k))  # never leave a last hop of more than three
            cx = round(start + (target - start) * k / hops)
            xa, xb = max(column, cx - 1), min(column + width - 1, cx + 1)
            for x in range(xa, xb + 1):
                if b.fg[x][y] == EMPTY:
                    b.fg[x][y] = material
                    b.taken.add((x, y))
            lower.ledges.append((xa, xb, y + 1))


def side_link_kind(rng, a, c):
    """What joins two neighbouring cells of one floor, or None when both are open air."""
    kinds = {a.kind, c.kind}
    if kinds == {YARD}:
        return None
    if YARD in kinds:
        return 'arch' if CAVE in kinds else 'door'
    if kinds == {CAVE}:
        return rng.choice(('arch', 'arch', 'open'))
    if CAVE in kinds:
        return 'door'
    return rng.choice(('door', 'door', 'door', 'arch', 'arch', 'open'))


def link_route(b, lat, route):
    """Join consecutive route cells: doors and arches along a floor, climbs between floors.

    The route may go up or down; a vertical run is always linked bottom to top, and an atrium's top
    ledge is put on the side where the route joins or leaves the top of the run.
    """
    rng = b.rng
    k, n = 0, len(route)
    while k < n - 1:
        a, c = route[k], route[k + 1]
        if a.j == c.j:
            kind = side_link_kind(rng, a, c)
            if kind:
                lat.link_side(a, c, kind)
            k += 1
            continue
        direction = c.j - a.j
        first = k
        while k < n - 1 and route[k + 1].i == a.i and route[k + 1].j - route[k].j == direction:
            k += 1
        run = route[first:k + 1]
        if direction > 0:
            beyond = route[k + 1] if k + 1 < n else None
        else:
            run = run[::-1]
            beyond = route[first - 1] if first else None
        top = run[-1]
        side = None if beyond is None or beyond.i == top.i else 'R' if beyond.i > top.i else 'L'
        open_air = any(cell.kind == YARD for cell in run)
        link_climb(b, lat, run, side, ('ladder', 'ladder', 'shaft') if open_air else None)
