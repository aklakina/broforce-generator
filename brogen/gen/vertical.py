"""Vertical levels: an enclosed climb to a summit, or a descent through a mountain to a valley.

The map is a solid mass with the route carved into it, so there is no way round. On the way up the
players start in a chamber at the bottom-left, work upward floor by floor and come out on top for
the boss. On the way down they start in a chamber under the peak and drop through the mountain to
a door at its foot, which opens on a valley where the boss waits. The maps are narrow and tall.
"""
from ..level import EMPTY
from . import decorate, furnish, garrison, populate, rules, terrain, themes, traps
from .builder import Builder
from .lattice import CAVE, ROOM, Lattice, build_links, build_shells, build_steps, link_route, register_rooms

ROWS = {'short': (8, 10), 'medium': (11, 14), 'long': (15, 19)}
BASE = 3      # rows of solid ground under the lowest floor
SKY = 26      # open rows above the summit, for the extraction helicopter
CAP = 5       # rows of rock above the top floor of a descent
VALLEY = 26   # columns of open valley at the foot of a descent


def _bands(rng, pal, rows):
    """Split the floors into districts, each either natural cave or one building style."""
    out = []
    while len(out) < rows:
        size = rng.randint(3, 6)
        if rng.random() < 0.4:
            kind, style = CAVE, None
        else:
            pal.set_building()
            kind, style = ROOM, (pal.wall, pal.floor, pal.wall_bg)
        out += [(kind, style)] * size
    return out[:rows]


def _plan_route(rng, lat, down):
    """Alternate runs along a floor with climbs or drops of one to three floors.

    A climb starts at the bottom-left and ends anywhere on the top floor. A descent starts at the
    top-left and ends at the right-hand end of the bottom floor, where the way out is.
    """
    cells = lat.cells
    j, end, dj = (lat.rows - 1, 0, -1) if down else (0, lat.rows - 1, 1)
    i = 0
    route = [cells[(0, j)]]
    while True:
        near = [c for c in range(lat.cols) if c != i]
        far = [c for c in near if abs(c - i) >= 2]
        if down and j == end:
            target = lat.cols - 1
        else:
            target = rng.choice(far if far and rng.random() < 0.6 else near)
        if target != i:
            step = 1 if target > i else -1
            route += [cells[(c, j)] for c in range(i + step, target + step, step)]
            i = target
        if j == end:
            break
        run = min(rng.choice((1, 1, 1, 2, 2, 3)), abs(end - j))
        route += [cells[(i, j + dj * n)] for n in range(1, run + 1)]
        j += dj * run
    for k, cell in enumerate(route):
        cell.order = k
    return route


def _side_rooms(b, lat, bands):
    """Dead-end rooms hanging off the route, each behind a door."""
    rng = b.rng
    out = []
    for cell in lat.cells.values():
        if cell.order is not None or rng.random() > 0.4:
            continue
        hosts = [n for n in lat.neighbours(cell) if n.j == cell.j and n.order is not None and n.order > 0]
        if not hosts:
            continue
        cell.kind, cell.style = bands[cell.j]
        lat.link_side(cell, rng.choice(hosts), 'door')
        cell.role = 'cache'
        out.append(cell)
    return out


def _start_chamber(b, start):
    """Run the first chamber out to the map edge and set the players down in it."""
    for y in range(start.y0, start.y1 + 1):
        if b.fg[1][y] == EMPTY:
            b.fg[0][y] = EMPTY
            b.bg[0][y] = b.bg[1][y]
    start.x0 = 0
    b.quiet.append((0, start.x1 + 1))
    b.add(3, start.y0, 'SpawnPoint', 1)
    b.add(6, start.y0, 'CheckPoint', 0)


def _summit(b, lat, route, d):
    """Open the way out on top and stage the finale on the far side. Returns the flag column."""
    rng, pal = b.rng, b.pal
    top = lat.ys[-1]
    last = route[-1]
    hole = rng.randint(last.x0 + 2, last.x1 - 2)
    b.fill(hole, last.y0, hole, top, pal.ladder)
    for y in range(last.y0, top + 1):
        b.taken.add((hole, y))
    last.shafts.add(hole)
    last.reserved.update((hole - 1, hole, hole + 1))
    b.quiet.append((hole - 4, hole + 4))
    # a rock spire on the left edge: the game finds the players' start by scanning column 0 from the
    # top, so nothing above the start chamber may be open in that column
    for x, height in ((0, b.h - 1), (1, top + rng.randint(5, 12)), (2, top + rng.randint(1, 4))):
        b.fill(x, top + 1, x, height, pal.rock)
    if hole < b.w // 2:
        flag_x = b.w - 6
        guard_xs = range(hole + 6, flag_x - 4)
    else:
        flag_x = 8
        guard_xs = range(flag_x + 7, hole - 5)
    y = top + 1
    populate.stage_finale(b, flag_x, y)
    spots = [(x, y) for x in guard_xs if b.standable(x, y, 2) and not b.is_quiet(x)]
    guards = populate.roster(pal, d + 1.0)
    for x, gy in garrison.spaced(rng, spots, 3 + int(d) + rng.randint(0, 2)):
        t, v = pal.pick(guards)
        b.add(x, gy, t, v)
    for x, gy in garrison.spaced(rng, [s for s in spots if b.free(*s)], rng.randint(1, 3), 3):
        b.put(x, gy, 'Barrel')
        b.taken.add((x, gy))
    return flag_x


def _valley(b, lat, route, d):
    """Cut the door at the foot of the mountain and stage the finale outside. Returns the flag column."""
    last = route[-1]
    wall = lat.xs[-1]
    for y in range(last.y0, last.y0 + 3):
        b.fg[wall][y] = EMPTY
    b.taken.update(((wall, last.y0 - 1), (wall, last.y0 + 3)))
    last.reserved.update((last.x1, last.x1 - 1))
    return populate.place_ending(b, wall + 1, b.w - 1, d)


def build_level(rng, theme, difficulty, size='medium', title='', down=False):
    pal = themes.make_palette(rng, theme)
    themes.maybe_mutate(rng, pal, difficulty)
    d = difficulty
    cols = rng.randint(4, {'short': 4, 'medium': 5, 'long': 6}[size])
    rows = rng.randint(*ROWS[size])
    xs = [0]
    for _ in range(cols):
        xs.append(xs[-1] + rng.randint(9, 15) + 1)
    width = xs[-1] + 1 + (VALLEY if down else 0)
    ys = [BASE]
    # a vertical level is always clearly taller than it is wide
    while len(ys) <= rows or ys[-1] + (CAP if down else SKY) < width + 12:
        ys.append(ys[-1] + rng.choice((6, 7, 7, 8)) + 1)
    rows = len(ys) - 1
    top = ys[-1]
    if down:
        b = Builder(xs[-1] + 1 + VALLEY, top + CAP + 1, rng, pal)
        for x in range(xs[-1] + 1):  # rock to the very top of the map over the whole mountain
            b.fill(x, 0, x, b.h - 1, pal.ground)
            b.surface[x] = b.h - 2
        for x in range(xs[-1] + 1, b.w):
            terrain.lay(b, x, BASE)
    else:
        b = Builder(xs[-1] + 1, top + SKY, rng, pal)
        for x in range(b.w):
            terrain.lay(b, x, top)

    lat = Lattice(xs, ys)
    bands = _bands(rng, pal, rows)
    route = _plan_route(rng, lat, down)
    for cell in route:
        cell.kind, cell.style = bands[cell.j]
    link_route(b, lat, route)
    side_rooms = _side_rooms(b, lat, bands)
    start = route[0]
    start.reserved.update(range(start.x0 - 1, start.x1 + 1))  # keep rubble and clutter out of the start
    build_shells(b, lat)
    build_links(b, lat)
    build_steps(b, lat)
    _start_chamber(b, start)

    for cell in route[1:] + side_rooms:
        furnish.furnish(b, cell)
    flag = _valley(b, lat, route, d) if down else _summit(b, lat, route, d)
    traps.rig_route(b, lat, route, d)
    traps.rig_bridges(b, d)
    terrain.veins(b)
    pockets = terrain.caves(b, max(2, b.w * b.h // 2200), 0, xs[-1])
    garrison.garrison_route(b, route, d)
    garrison.garrison_side_rooms(b, side_rooms, d)
    garrison.ensure_cage(b, route[2:])
    garrison.ensure_flag(b, route, side_rooms)
    populate.fill_caves(b, pockets, d)
    register_rooms(b, lat)
    decorate.parallax(b, BASE if down else None)
    decorate.scenery(b, flag)
    decorate.walls(b, [c for c in route[1:] + side_rooms if c.kind == ROOM])
    decorate.route_signs(b, route)

    lv = b.level
    themes.apply_mood(lv, pal, theme, title)
    themes.apply_difficulty(lv, d)
    lv.set('heroSpawnMode', 'Auto')
    rules.check(b, start_floor=start.floor)
    return lv
