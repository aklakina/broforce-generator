"""The sprawl: a wide, tall complex of buildings to fight through, over and under.

Buildings of different heights stand on open ground with alleys between them. The route enters at
street level and keeps changing height: up through a building, across a bridge several storeys
up, down a stairwell, through a sewer under the next alley, out over the rooftops. The finale is
on the last roof or in the plaza beyond it.
"""
from . import decorate, furnish, garrison, populate, rules, terrain, themes, traps
from .builder import Builder
from .lattice import (CAVE, ROOM, YARD, Lattice, build_links, build_shells, build_steps, link_route,
                      register_rooms)

LENGTH = {'short': 165, 'medium': 225, 'long': 295}
START = 18    # landing zone columns
END = 26      # plaza columns after the last building
SKY = 24      # open rows above the tallest possible roof


def _blocks(rng, cols, top):
    """Split the lattice columns into buildings (first column, last column, storeys) with alleys between."""
    out = []
    i = 0
    while i < cols:
        w = min(rng.choice((1, 2, 2, 3)), cols - i)
        out.append((i, i + w - 1, rng.randint(2, top - 1)))
        i += w + rng.choice((1, 1, 1, 2))
    # at least one pair of neighbours tall enough for a crossing three storeys up
    if len(out) >= 2 and not any(min(p[2], q[2]) >= 3 for p, q in zip(out, out[1:])):
        k = rng.randrange(len(out) - 1)
        for n in (k, k + 1):
            a, c, h = out[n]
            out[n] = (a, c, max(h, rng.randint(3, top - 1)))
    return out


def _pick_level(rng, options, current):
    """Choose the level at which the route crosses to the next building, favouring a change of height."""
    weighted = []
    for r in options:
        w = 1.0 if r == 0 else 1.2 if r == 1 else 2.0
        weighted.append((r, w * (0.25 if r == current else 1.0)))
    total = sum(w for _, w in weighted)
    roll = rng.random() * total
    for r, w in weighted:
        roll -= w
        if roll <= 0:
            return r
    return weighted[-1][0]


def _plan_route(rng, lat, blocks, roof_finale):
    """The chain of cells from the street door of the first building to the end of the last one.

    Levels: 0 is the basement, 1 the ground floor, up to the roof terrace one above the top storey.
    """
    cells = lat.cells
    for _ in range(20):  # crossing levels between consecutive buildings; reroll until one is high up
        outs, level = [], 1
        for (a, c, h), nxt in zip(blocks, blocks[1:]):
            level = _pick_level(rng, [0, 1] + list(range(2, min(h, nxt[2]) + 2)), level)
            outs.append(level)
        if not outs or max(outs) >= 4:
            break
    route = []
    level = 1
    for k, (a, c, h) in enumerate(blocks):
        nxt = blocks[k + 1] if k + 1 < len(blocks) else None
        if nxt is not None:
            out = outs[k]
        else:
            out = h + 1 if roof_finale else 1
        pivot = rng.randint(a, c)
        path = [(i, level) for i in range(a, pivot + 1)]
        if out != level:
            step = 1 if out > level else -1
            path += [(pivot, r) for r in range(level + step, out + step, step)]
        path += [(i, out) for i in range(pivot + 1, c + 1)]
        route += [cells[p] for p in path]
        if nxt is not None:
            for i in range(c + 1, nxt[0]):
                cell = cells[(i, out)]
                cell.kind = CAVE if out == 0 else YARD
                route.append(cell)
        level = out
    for k, cell in enumerate(route):
        cell.order = k
    return route


def _raise_buildings(b, lat, blocks, route):
    """Give every building its rooms and roof terrace; returns the rooms that are off the route."""
    rng, pal = b.rng, b.pal
    on_route = {(c.i, c.j) for c in route}
    extras = []
    for a, c, h in blocks:
        pal.set_building()
        style = (pal.wall, pal.floor, pal.wall_bg)
        cellar = any((i, 0) in on_route for i in range(a, c + 1)) or rng.random() < 0.25
        for i in range(a, c + 1):
            for j in range(0 if cellar else 1, h + 1):
                cell = lat.cells[(i, j)]
                cell.kind, cell.style = ROOM, style
                if (i, j) not in on_route:
                    extras.append(cell)
            lat.cells[(i, h + 1)].kind = YARD
        # a penthouse or lookout tower on part of the roof breaks up the skyline
        if h + 2 < lat.rows and rng.random() < 0.5:
            free = [i for i in range(a, c + 1) if (i, h + 1) not in on_route]
            if free and (len(free) < c - a + 1 or rng.random() < 0.5):
                i = rng.choice(free)
                tower = lat.cells[(i, h + 1)]
                tower.kind, tower.style = ROOM, style
                lat.cells[(i, h + 2)].kind = YARD
                lat.link_up(lat.cells[(i, h)], tower, 'ladder', rng.randint(tower.x0 + 2, tower.x1 - 2))
                for n in lat.neighbours(tower):
                    if n.j == tower.j and n.kind == YARD:
                        lat.link_side(tower, n, 'door')
                extras.append(tower)
    # side rooms get a door or a ladder to a neighbour most of the time; the rest stay sealed
    for cell in extras:
        if rng.random() > 0.7:
            continue
        same_floor = [n for n in lat.neighbours(cell) if n.j == cell.j and n.kind == ROOM and n.style is cell.style]
        below = lat.get(cell.i, cell.j - 1)
        if same_floor:
            other = rng.choice(same_floor)
            if lat.linked(cell, other) is None:
                lat.link_side(cell, other, 'door')
        elif below is not None and below.kind == ROOM and (cell.i, cell.j - 1) not in lat.up:
            lat.link_up(below, cell, 'ladder', rng.randint(cell.x0 + 2, cell.x1 - 2))
    return extras


def _ziplines(b, lat, blocks):
    """A line from a tall roof down to a lower neighbour: drop onto it and slide across the alley.

    The game pairs zipline points in the order they are listed and runs each line from its higher end.
    """
    rng = b.rng
    for (a, c, h), (a2, c2, h2) in zip(blocks, blocks[1:]):
        if abs(h - h2) < 2 or rng.random() > 0.45:
            continue
        left = (lat.xs[c + 1] - 1, lat.ys[h + 1] + 3)       # just inside the right edge of the left roof
        right = (lat.xs[a2] + 2, lat.ys[h2 + 1] + 3)        # just inside the left edge of the right roof
        if all(b.empty(x, y) and b.empty(x, y - 1) for x, y in (left, right)):
            b.decorate(left[0], left[1], 'Zipline', 0)
            b.decorate(right[0], right[1], 'Zipline', 0)


def _battlements(b, lat, blocks):
    for a, c, h in blocks:
        if b.rng.random() < 0.6:
            y = lat.ys[h + 1] + 1
            for x in (lat.xs[a], lat.xs[c + 1]):
                b.put(x, y, b.pal.wall)


def build_level(rng, theme, difficulty, size='medium', title=''):
    pal = themes.make_palette(rng, theme)
    themes.maybe_mutate(rng, pal, difficulty)
    d = difficulty
    ground = rng.randint(14, 17)
    ys = [ground - 8, ground]
    for _ in range(rng.randint(6, 9)):
        ys.append(ys[-1] + rng.choice((6, 7, 7, 8)) + 1)
    xs = [START]
    limit = LENGTH[size] + rng.randint(-10, 20) - END
    while xs[-1] + 10 < limit:
        xs.append(xs[-1] + rng.randint(8, 14) + 1)
    b = Builder(xs[-1] + END, ys[-1] + SKY, rng, pal)
    for x in range(b.w):
        terrain.lay(b, x, ground)
    b.quiet.append((0, START + 4))

    lat = Lattice(xs, ys)
    blocks = _blocks(rng, lat.cols, lat.rows - 1)
    roof_finale = rng.random() < 0.5
    route = _plan_route(rng, lat, blocks, roof_finale)
    extras = _raise_buildings(b, lat, blocks, route)
    link_route(b, lat, route)
    # street door into the first building
    first = route[0]
    build_shells(b, lat)
    build_links(b, lat)
    build_steps(b, lat)
    for y in (first.y0, first.y0 + 1):
        b.fg[lat.xs[0]][y] = 'Empty'
    b.taken.update(((lat.xs[0], first.y0 - 1), (lat.xs[0], first.y0 + 2)))
    _battlements(b, lat, blocks)
    _ziplines(b, lat, blocks)

    for cell in lat.cells.values():
        if cell.kind in (ROOM, CAVE) and cell is not first:
            furnish.furnish(b, cell)
        elif cell.kind == YARD and rng.random() < 0.4:
            (furnish.clutter if rng.random() < 0.5 else furnish.barricade)(b, cell)

    arena = b.w - END
    flag = None
    if roof_finale:
        a, c, h = blocks[-1]
        y = lat.ys[h + 1] + 1
        # as far along the last roof as there is solid, unbroken footing for the boss and the flag
        # in Hell leave room on the roof for the pillar that reaches the exit portal
        edge = lat.xs[c + 1] - (8 if theme == 'Hell' else 2)
        for x in range(edge, lat.xs[a] + 2, -1):
            if all(b.standable(x + o, y, 4) for o in (-2, -1, 0, 1)):
                flag = x
                break
    if flag is not None:
        populate.stage_finale(b, flag, y)
    else:
        flag = populate.place_ending(b, arena, b.w - 1, d)
    traps.rig_route(b, lat, route, d, skip=1)
    quiet = list(b.quiet)
    traps.rig_outdoor(b, d, START + 10, arena - 2)
    traps.rig_bridges(b, d)
    b.quiet = quiet
    terrain.veins(b)
    pockets = terrain.caves(b, max(2, b.w // 60), START + 6, arena - 4)
    garrison.garrison_route(b, route, d)
    occupied = [cell for cell in extras if rng.random() < 0.22 + 0.07 * d]
    garrison.garrison_side_rooms(b, occupied, d)
    garrison.ensure_cage(b, route[1:])
    garrison.ensure_flag(b, route, [c for c in lat.cells.values() if c.kind in (ROOM, YARD) and c.order is None])
    roofs = [cell for cell in lat.cells.values() if cell.kind == YARD and cell.order is None and cell.j > 1]
    for cell in roofs:
        if rng.random() < 0.5:
            garrison.place_squad(b, cell, d, 0.5)
    populate.fill_caves(b, pockets, d)
    populate.place_encounters(b, d, START + 8, arena - 2)
    populate.place_pickups(b, d, START, arena)
    register_rooms(b, lat)
    decorate.parallax(b)
    decorate.scenery(b, flag - 1)
    decorate.walls(b, [c for c in lat.cells.values() if c.kind == ROOM])
    decorate.route_signs(b, route)

    lv = b.level
    themes.apply_mood(lv, pal, theme, title)
    themes.apply_difficulty(lv, d)
    lv.set('heroSpawnMode', rng.choice(('Helicopter', 'Truck')))
    rules.check(b)
    return lv
