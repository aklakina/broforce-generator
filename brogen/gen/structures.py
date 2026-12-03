"""Structure stamps: buildings, towers, chasms, tunnels and other set pieces.

Every function takes the builder, the column range it may use and the ground height ``y`` (the top
solid row) at that spot. Structures record their rooms on the builder so the population pass can
fill them, and protect their cells from the cave and vein passes.
"""
from ..level import EMPTY
from . import terrain
from .builder import Room


def foundation(b, x0, x1, y, material=None):
    """Level the ground under a structure and cap it with the structure's floor material."""
    terrain.flat(b, x0, x1, y)
    b.fill(x0, y, x1, y, material or b.pal.floor)
    b.protect(x0, y - 1, x1, y)


def doorway(b, x, y, door_chance=0.6):
    """Cut a two-high opening at floor cell (x, y) and maybe hang a door in it."""
    b.fill(x, y, x, y + 1, EMPTY)
    b.taken.update(((x, y - 1), (x, y + 2)))  # the sill and lintel stay, whatever happens to the wall
    if b.rng.random() < door_chance and b.free(x, y):
        b.add(x, y, 'Door', b.pal.pick(b.pal.doors), reserve=((0, 0), (0, 1)))


def ladder(b, x, y0, y1):
    """A ladder from row y0 up to y1 inclusive, cutting through anything in the way."""
    b.fill(x, y0, x, y1, b.pal.ladder)
    for y in range(y0, y1 + 1):
        b.taken.add((x, y))


def basement(b, x0, x1, y, ih, avoid):
    """A cellar under a building whose ground floor slab is row ``y``, reached by a ladder.

    ``avoid`` lists ground-floor columns the hatch must stay clear of (partitions, other ladders).
    """
    pal = b.pal
    choices = [x for x in range(x0 + 2, x1 - 1) if all(abs(x - c) > 1 for c in avoid)]
    if not choices:
        return
    floor = y - ih - 1
    b.fill(x0, floor, x1, y - 1, pal.wall)
    b.fill(x0, floor, x1, floor, pal.floor)
    b.dig(x0 + 1, floor + 1, x1 - 1, y - 1, pal.wall_bg)
    lx = b.rng.choice(choices)
    ladder(b, lx, floor + 1, y)
    b.taken.add((lx, y + 1))  # keep the hatch clear
    b.rooms.append(Room(x0 + 1, floor + 1, x1 - 1, y - 1, 'room'))
    b.protect(x0, floor - 1, x1, y)


def ruin(b, x0, y0, x1, y1, holes):
    """Knock a few blocks out of a structure's shell so it reads as battle damage."""
    rng = b.rng
    for _ in range(holes):
        x, y = rng.randint(x0, x1), rng.randint(y0, y1)
        if b.fg[x][y] in (b.pal.wall, b.pal.floor) and (x, y) not in b.taken:
            b.fg[x][y] = EMPTY


def _ladder_column(b, left, right, blocked, ladders):
    """A column for a ladder between two storeys: clear of partitions and of the other ladders."""
    inner = range(left + 2, right - 1)
    for spacing in (3, 2, 1):
        choices = [x for x in inner if all(abs(x - c) > 1 for c in blocked)
                   and all(abs(x - other) >= spacing for other in ladders)]
        if choices:
            return b.rng.choice(choices)
    choices = [x for x in range(left + 1, right) if x not in blocked and x not in ladders]
    return b.rng.choice(choices) if choices else None


def bunker(b, x0, x1, y, storeys=None):
    """A multi-storey building standing on ground row ``y``. Returns the roof row."""
    rng, pal = b.rng, b.pal
    width = x1 - x0 + 1
    ih = rng.choice((3, 4, 4))  # clear height of each storey
    if storeys is None:
        storeys = rng.choice((1, 2, 2, 3)) if width >= 12 else rng.choice((1, 1, 2))
    storeys = max(1, min(storeys, (b.h - 8 - y) // (ih + 1)))
    pal.set_building()
    wall, slab = pal.wall, pal.floor
    foundation(b, x0, x1, y, slab)
    left, right = x0, x1
    ladders = []        # columns of the ladders built so far
    below = []          # partition columns of the storey below the one being built
    ground_cuts = []
    roof = y
    for k in range(storeys):
        f = y + k * (ih + 1)           # floor row of this storey (solid)
        ceil = f + ih + 1              # ceiling slab row
        if k and right - left + 1 >= 13 and rng.random() < 0.45:
            left, right = left + rng.randint(1, 2), right - rng.randint(1, 2)  # stepped silhouette
        b.back(left, f + 1, right, ceil, pal.wall_bg)
        b.fill(left, f + 1, left, ceil, wall)
        b.fill(right, f + 1, right, ceil, wall)
        b.fill(left, ceil, right, ceil, slab)
        b.dig(left + 1, f + 1, right - 1, f + ih)
        # the ladder up from the storey below goes in first, so partitions can keep clear of it
        lx = None
        if k:
            lx = _ladder_column(b, left, right, below, ladders)
            if lx is not None:
                ladder(b, lx, f - ih, f)
                ladders.append(lx)
        # partition walls split wide storeys into rooms
        cuts = []
        inner = right - left - 1
        if inner >= 11:
            n = 1 if inner < 18 else rng.choice((1, 2))
            span = inner // (n + 1)
            for i in range(1, n + 1):
                p = left + i * span + rng.randint(-1, 1)
                if lx is None or abs(p - lx) > 1:
                    cuts.append(p)
        for p in cuts:
            b.fill(p, f + 1, p, f + ih, wall)
            doorway(b, p, f + 1, 0.5)
        edges = [left] + cuts + [right]
        for a, c in zip(edges, edges[1:]):
            if c - a - 1 >= 3:
                b.rooms.append(Room(a + 1, f + 1, c - 1, f + ih, 'room'))
        if k == 0:
            doorway(b, left, f + 1, 0.7)
            doorway(b, right, f + 1, 0.5)
            ground_cuts = list(cuts)
        elif rng.random() < 0.5:  # a window slit to shoot from
            b.put(rng.choice((left, right)), f + 2, EMPTY)
        below = cuts
        roof = ceil
    # roof access and battlements
    if rng.random() < 0.7:
        lx = _ladder_column(b, left, right, below, ladders)
        if lx is not None:
            ladder(b, lx, roof - ih, roof)
            ladders.append(lx)
    if rng.random() < 0.6:
        b.put(left, roof + 1, wall)
        b.put(right, roof + 1, wall)
    b.rooms.append(Room(left + 1, roof + 1, right - 1, roof + 3, 'roof'))
    if width >= 10 and y - ih - 4 >= 3 and rng.random() < 0.3:
        basement(b, x0, x1, y, ih, ground_cuts + ladders[:1])
    if rng.random() < 0.2:
        ruin(b, x0, y + 2, x1, roof + 1, rng.randint(3, 7))
    b.protect(x0, y, x1, roof + 1)
    return roof


def hut(b, x0, x1, y):
    """A small one-room shack with a pitched roof."""
    pal = b.pal
    block, backdrop = pal.hut
    foundation(b, x0, x1, y, pal.ground)
    top = y + 4
    b.back(x0, y + 1, x1, top - 1, backdrop)
    b.fill(x0, y + 1, x0, top - 1, block)
    b.fill(x1, y + 1, x1, top - 1, block)
    b.fill(x0 - 1, top, x1 + 1, top, block)
    inset = 1
    while x0 + inset <= x1 - inset and inset <= 2:
        b.fill(x0 + inset, top + inset, x1 - inset, top + inset, block)
        inset += 1
    doorway(b, x0, y + 1, 0.5)
    doorway(b, x1, y + 1, 0.3)
    b.rooms.append(Room(x0 + 1, y + 1, x1 - 1, top - 1, 'room'))
    b.protect(x0 - 1, y, x1 + 1, top + 2)


def tower(b, x, y, height=None):
    """A lookout platform on two legs with a ladder up the middle. Uses columns x-1 .. x+5."""
    rng, pal = b.rng, b.pal
    height = height or rng.randint(6, 10)
    height = min(height, b.h - 8 - y)
    top = y + height
    terrain.flat(b, x - 1, x + 5, y)
    b.fill(x, y + 1, x, top - 1, pal.scaffold)
    b.fill(x + 4, y + 1, x + 4, top - 1, pal.scaffold)
    b.fill(x - 1, top, x + 5, top, pal.platform)
    ladder(b, x + 2, y + 1, top)
    b.put(x - 1, top + 1, pal.scaffold)
    b.put(x + 5, top + 1, pal.scaffold)
    if rng.random() < 0.5:  # roof over the platform
        b.fill(x - 1, top + 4, x + 5, top + 4, pal.roof)
        b.fill(x - 1, top + 2, x - 1, top + 3, pal.scaffold)
        b.fill(x + 5, top + 2, x + 5, top + 3, pal.scaffold)
    b.rooms.append(Room(x, top + 1, x + 4, top + 3, 'perch'))
    b.protect(x - 1, y, x + 5, top + 4)
    return top


def chasm(b, x0, x1, y, style=None):
    """A drop between two cliffs, crossed by a bridge, a broken bridge or stepping pillars."""
    rng, pal = b.rng, b.pal
    depth = min(rng.randint(6, 11), y - 3)
    if depth < 4:
        return terrain.flat(b, x0, x1, y)
    terrain.lay(b, x0, y)
    terrain.lay(b, x1, y)
    floor = y - depth
    for x in range(x0 + 1, x1):
        terrain.lay(b, x, floor + (1 if rng.random() < 0.25 else 0))
    width = x1 - x0 - 1
    style = style or rng.choice(('bridge', 'bridge', 'broken', 'pillars') if width >= 6 else ('bridge', 'open'))
    if style == 'bridge':
        b.fill(x0 + 1, y, x1 - 1, y, pal.bridge)
    elif style == 'broken':
        gap = rng.randint(2, min(4, width - 2))
        g0 = x0 + 1 + rng.randint(1, width - gap - 1)
        for x in range(x0 + 1, x1):
            if not g0 <= x < g0 + gap:
                b.put(x, y, pal.bridge)
    elif style == 'pillars':
        x = x0 + 1 + rng.randint(1, 2)
        while x + 1 < x1:
            b.fill(x, floor + 1, x + 1, y, pal.rock)
            x += 2 + rng.randint(2, 3)
    b.spots.append(('pit', x0 + 1, x1 - 1, floor + 1))
    return y


def tunnel(b, x0, x1):
    """An underground passage under columns x0..x1 with a shaft and ladder at each end."""
    rng, pal = b.rng, b.pal
    low = min(b.surface[x] for x in range(x0, x1 + 1))
    floor = low - rng.randint(6, 8)  # leaves three to five rows of roof under the lowest ground
    if floor < 3 or x1 - x0 < 12:
        return False
    if any((x, y) in b.protected for x in range(x0, x1 + 1) for y in range(floor, floor + 5)):
        return False
    b.dig(x0 + 1, floor + 1, x1 - 1, floor + 3, pal.ground_bg)
    for sx in (x0 + 1, x1 - 2):
        topy = max(b.surface[sx], b.surface[sx + 1])
        b.dig(sx, floor + 1, sx + 1, topy, pal.ground_bg)
        ladder(b, sx if sx == x0 + 1 else sx + 1, floor + 1, topy)
    b.rooms.append(Room(x0 + 4, floor + 1, x1 - 4, floor + 3, 'tunnel'))
    b.protect(x0, floor, x1, floor + 4)
    return True


def sandbags(b, x, y, width=3):
    """A low wall to fight from."""
    b.fill(x, y + 1, x + width - 1, y + 1, b.pal.cover)
    if width >= 3 and b.rng.random() < 0.5:
        b.put(x + width // 2, y + 2, b.pal.cover)


def pile(b, x, y, width):
    """A stack of crates with the odd explosive barrel in it, the way supply dumps are built."""
    rng = b.rng
    for cx in range(x, x + width):
        for cy in range(y + 1, y + 1 + rng.choice((1, 1, 2, 2, 3))):
            b.put(cx, cy, 'Barrel' if rng.random() < 0.3 else 'Wood')
            b.taken.add((cx, cy))


def passage(b, x0, x1, y):
    """A corridor at ground row ``y`` through whatever stands above it, widened into a few chambers."""
    rng, pal = b.rng, b.pal
    b.dig(x0, y + 1, x1, y + 3, pal.ground_bg)
    x = x0 + rng.randint(5, 8)
    last = x0 + 2  # start of the corridor stretch not yet recorded as a room
    while x + 7 < x1 - 4:
        w = rng.randint(6, 10)
        h = rng.randint(5, 7)
        end = min(x + w - 1, x1 - 5)
        if all(b.surface[c] >= y + h + 3 for c in range(x, end + 1)):  # keep a solid roof over the chamber
            b.dig(x, y + 1, end, y + h, pal.ground_bg)
            if rng.random() < 0.5 and end - x >= 6:  # a ledge to fight from
                ledge = x + rng.randint(1, 2)
                b.fill(ledge, y + 3, min(ledge + 3, end), y + 3, pal.platform)
                b.rooms.append(Room(ledge, y + 4, min(ledge + 3, end), y + h, 'perch'))
            if x - last >= 4:
                b.rooms.append(Room(last, y + 1, x - 1, y + 3, 'passage'))
            b.rooms.append(Room(x, y + 1, end, y + h, 'passage'))
            last = end + 1
        x = end + rng.randint(5, 9)
    if x1 - 1 - last >= 4:
        b.rooms.append(Room(last, y + 1, x1 - 2, y + 3, 'passage'))
    b.spots.append(('mountain', x0, x1, y))
    b.protect(x0, y, x1, y + 8)
