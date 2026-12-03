"""Gameplay placement: the ending, checkpoints, cages, enemies, hazards and pickups.

Placement rules come from the game's loader and from community levels:
  * every doodad is anchored at the centre of its cell; units stand in the empty cell above a floor;
  * a cage is 2x2 with its anchor at the top-left cell and solid ground two rows below the anchor;
  * a checkpoint with a living boss (PureEvil 0 or 2) within four blocks is the level's final flag:
    once the boss is dead, raising it calls the extraction helicopter;
  * a variation outside a type's range falls back to a random one, so nothing here can break a load.
"""
from ..level import EMPTY
from . import themes

CAGE_CELLS = ((0, 0), (1, 0), (0, -1), (1, -1))
SPECIAL_CRATES = [(3, 2.0), (1, 1.5), (2, 1.5), (6, 1.5), (4, 0.7)]  # airstrike, time slow, RC car, steroids, mech


def roster(pal, d, table=None, extras=True):
    """Weighted enemy choices [((type, variation), weight)] for difficulty ``d``."""
    out = []
    # past the original top the rank and file thin out, so the tougher types make up more of every squad
    # (from the level's own difficulty: the pushes callers add for deep or guarded spots, and a mutator's
    # tier, must not start it early)
    thin = 1.0 - 0.65 * themes.beyond(pal.difficulty)
    d += pal.tier
    for var, w, start in (table or themes.MOOKS):
        if d >= start or var in pal.unlocked:
            ramp = min(1.0, 0.4 + max(0.0, d - start) * 0.6)
            if start < 1.5 and var not in pal.mook_bias:
                ramp *= thin
            out.append((('Mook', var), w * ramp * pal.mook_bias.get(var, 1.0)))
    if extras:
        out += [((t, v), w) for t, v, w, start in pal.extra_enemies if d >= start]
    return out


def outdoor_cells(b):
    """Standable cells under open sky: {x: y} for columns whose surface is free."""
    out = {}
    for x in range(b.w):
        y = b.surface[x] + 1
        if (b.fg[x][y] == EMPTY and b.bg[x][y] == EMPTY and (x, y) not in b.protected
                and b.standable(x, y, 3)):
            out[x] = y
    return out


def _flat_run(cells, x, half):
    """True if the surface is level from x-half to x+half."""
    y = cells.get(x)
    return y is not None and all(cells.get(x + o) == y for o in range(-half, half + 1))


def portal_post(b, flag_x, y):
    """In Hell the level ends through a portal that settles seven or eight rows above the final flag,
    out of jump reach. Stand a rock pillar beside it to climb. Returns True if one was built."""
    if b.pal.theme != 'Hell':
        return False
    xs = (flag_x + 4, flag_x + 5)
    if not all(b.inside(x, y + 8) and b.solid(x, y - 1) and all(b.empty(x, yy) for yy in range(y, y + 9)) for x in xs):
        return False
    for x in xs:
        b.fill(x, y, x, y + 8, b.pal.rock)
        for yy in range(y, y + 9):
            b.taken.add((x, yy))
    return True


def stage_finale(b, flag_x, y):
    """The boss and the final flag side by side at row y, with the boss on the left."""
    b.add(flag_x - 1, y, 'PureEvil', 0 if b.rng.random() < 0.7 else 2)
    b.add(flag_x, y, 'CheckPoint', 0)
    b.quiet.append((flag_x - 6, flag_x + 6))
    portal_post(b, flag_x, y)


def place_ending(b, x0, x1, d):
    """Boss and final flag in the arena between x0 and x1. Returns the flag column."""
    rng = b.rng
    flag_x = x1 - 6
    y = b.surface[flag_x] + 1
    boss_x = flag_x - 1
    stage_finale(b, flag_x, y)
    b.quiet.append((boss_x - 3, x1))
    # bodyguards between the players and the boss
    guards = roster(b.pal, d + 0.5)
    n = 2 + int(d) + rng.randint(0, 1)
    xs = [x for x in range(x0 + 1, boss_x - 4) if b.standable(x, b.surface[x] + 1, 2)]
    for x in sorted(_spread(b, xs, min(n, 7), 2)):
        t, v = b.pal.pick(guards)
        b.add(x, b.surface[x] + 1, t, v)
    return flag_x


def place_checkpoints(b, x_from, x_to, spacing=52):
    """Flags along the route so a wipe does not send everyone back to the start."""
    rng = b.rng
    # flags belong on the main route: not at the bottom of a pit, not on a summit the route tunnels under
    off_route = [(x0, x1) for kind, x0, x1, _ in b.spots if kind in ('pit', 'mountain')]
    cells = {x: y for x, y in outdoor_cells(b).items() if not any(a <= x <= c for a, c in off_route)}
    good = sorted(x for x in cells if x_from + 20 <= x <= x_to - 24 and _flat_run(cells, x, 1)
                  and b.headroom(x, cells[x], 6) >= 6 and b.free(x, cells[x]))
    placed = []
    prev = x_from
    while True:
        target = prev + rng.randint(spacing - 8, spacing + 8)
        if target > x_to - 24:
            break
        near = [x for x in good if prev + 28 <= x <= target + 22]
        if near:
            spot = min(near, key=lambda x: abs(x - target))
        else:  # a structure is in the way: take the first clear spot beyond it
            later = [x for x in good if x > target + 22]
            if not later:
                break
            spot = later[0]
        b.add(spot, cells[spot], 'CheckPoint', 0)
        b.quiet.append((spot - 3, spot + 3))
        placed.append(spot)
        prev = spot
    # close any long stretch left over, accepting lower ceilings and the floor of a mountain passage
    relaxed = {x: y for x, y in cells.items() if _flat_run(cells, x, 1) and b.headroom(x, y, 4) >= 4}
    for room in b.rooms:
        if room.kind == 'passage':
            relaxed.update((x, room.y0) for x in range(room.x0 + 1, room.x1) if b.standable(x, room.y0, 3))
    final = b.w - 6
    while True:
        marks = [x_from] + sorted(placed) + [final]
        a, c = max(zip(marks, marks[1:]), key=lambda p: p[1] - p[0])
        if c - a <= 90:
            break
        options = [x for x in relaxed if a + 28 <= x <= c - 28 and x <= x_to - 12 and b.free(x, relaxed[x])]
        if not options:
            break
        spot = min(options, key=lambda x: abs(x - (a + c) // 2))
        b.add(spot, relaxed[spot], 'CheckPoint', 0)
        b.quiet.append((spot - 3, spot + 3))
        placed.append(spot)
    return placed


def _cage_fits(b, x, r):
    """Anchor (x, r): the cage fills rows r-1..r, columns x..x+1, and hangs on the floor at r-2."""
    for dx, dy in CAGE_CELLS:
        if not b.empty(x + dx, r + dy) or (x + dx, r + dy) in b.taken:
            return False
    return (b.solid(x, r - 2) and b.solid(x + 1, r - 2)
            and not b.solid(x, r + 1) and not b.solid(x + 1, r + 1))


def place_cage(b, x, floor_y):
    """Put a prisoner cage standing on the floor cell row ``floor_y``. Returns True on success."""
    r = floor_y + 1
    if not _cage_fits(b, x, r):
        return False
    b.add(x, r, 'Cage', 0, reserve=CAGE_CELLS)
    return True


def place_cages(b, d, x_from, x_to):
    """Rescues are the players' extra lives: roughly one per 60-70 columns, fewer on hard levels."""
    rng = b.rng
    want = max(1, round((x_to - x_from) / (58 + 6 * d)))
    done = []
    rooms = [r for r in b.rooms if r.kind in ('room', 'tunnel', 'passage', 'roof') and r.width >= 4
             and x_from < r.x0 < x_to]
    rng.shuffle(rooms)
    for room in rooms:
        if len(done) >= want:
            break
        if any(abs(room.x0 - c) < 30 for c in done):
            continue
        xs = list(range(room.x0, room.x1))
        rng.shuffle(xs)
        for x in xs:
            if place_cage(b, x, room.y0):
                done.append(x)
                break
    cells = outdoor_cells(b)
    tries = 0
    while len(done) < want and tries < 200:
        tries += 1
        x = rng.randint(x_from, x_to - 2)
        if b.is_quiet(x) or any(abs(x - c) < 30 for c in done):
            continue
        if cells.get(x) is not None and cells.get(x) == cells.get(x + 1) and place_cage(b, x, cells[x]):
            done.append(x)
    return done


def _spread(b, xs, n, gap=2):
    """Choose up to n columns from xs keeping at least ``gap`` columns between them."""
    b.rng.shuffle(xs)
    out = []
    for x in xs:
        if len(out) >= n:
            break
        if all(abs(x - o) >= gap for o in out):
            out.append(x)
    return out


def fill_rooms(b, d):
    """Garrison the structures: enemies, loot and the odd barrel in every room."""
    rng, pal = b.rng, b.pal
    inside = roster(pal, d)
    perch = roster(pal, d, themes.PERCH_MOOKS, extras=False)
    cave_mix = [((t, v), w) for t, v, w, start in pal.cave_enemies if d >= start]
    for room in b.rooms:
        y = room.y0
        xs = [x for x in range(room.x0, room.x1 + 1) if b.standable(x, y, 2) and not b.is_quiet(x)]
        if not xs:
            continue
        if room.kind == 'perch':
            for x in _spread(b, xs, rng.choice((1, 1, 2)), 2):
                t, v = pal.pick(perch)
                b.add(x, y, t, v)
            continue
        base = room.width / 5.0 * (0.55 + 0.18 * d) * pal.density
        if room.kind == 'roof':
            base *= 0.6
        n = min(max(5, room.width // 6), int(base + rng.random()))
        table = inside
        if room.kind in ('tunnel', 'passage') and cave_mix and rng.random() < 0.5:
            table = cave_mix
        for x in _spread(b, list(xs), n, 2):
            t, v = pal.pick(table)
            b.add(x, y, t, v)
        free = [x for x in xs if b.free(x, y)]
        if room.kind != 'roof' and free and rng.random() < 0.55:
            x = rng.choice(free)
            if rng.random() < 0.35:
                b.add(x, y, 'AmmoCrate', 0)
            else:
                b.add(x, y, 'Crate', rng.randint(0, 3))
        free = [x for x in xs if b.free(x, y) and b.solid(x, y - 1)]
        if room.kind == 'room' and free and rng.random() < (0.3 + 0.05 * d) * pal.barrels:
            x = rng.choice(free)
            b.put(x, y, 'Barrel')
            b.taken.add((x, y))
        if room.kind == 'room' and room.width >= 7 and d >= 2 and rng.random() < 0.12 * d:
            doors = [x for x in xs if b.free(x, y) and b.headroom(x, y, 3) >= 3]
            if doors:
                b.add(rng.choice(doors), y, 'MookDoor', 0, reserve=((0, 0), (0, 1), (1, 0), (1, 1)))


def fill_caves(b, pockets, d):
    """Hidden pockets reward digging: mostly loot, sometimes something that bites."""
    rng, pal = b.rng, b.pal
    cave_mix = [((t, v), w) for t, v, w, start in pal.cave_enemies if d >= start] or roster(pal, d, extras=False)
    for cells in pockets:
        floor = [(x, y) for x, y in cells if b.standable(x, y, 2)]
        if not floor:
            continue
        rng.shuffle(floor)
        x, y = floor[0]
        r = rng.random()
        if r < 0.4:
            b.add(x, y, 'AmmoCrate', 0)
        elif r < 0.6:
            b.add(x, y, 'AmmoCrate', pal.pick(SPECIAL_CRATES))
        elif r < 0.75 and place_cage(b, x, y):
            pass
        else:
            b.add(x, y, 'Crate', rng.randint(0, 3))
        for x, y in floor[1:1 + rng.choice((0, 1, 1, 2))]:
            if b.free(x, y) and not b.is_quiet(x) and rng.random() < 0.3 + 0.1 * d:
                t, v = pal.pick(cave_mix)
                b.add(x, y, t, v)


def place_encounters(b, d, x_from, x_to):
    """Groups of enemies along the open ground, denser and meaner as difficulty rises."""
    rng, pal = b.rng, b.pal
    cells = outdoor_cells(b)
    summits = [(x0, x1) for kind, x0, x1, _ in b.spots if kind == 'mountain']
    army = roster(pal, d)
    count = 0
    x = x_from + rng.randint(2, 8)
    while x < x_to:
        # the way over a mountain is the quiet route; the garrison is in the passage below
        thin = any(a <= x <= c for a, c in summits) and rng.random() < 0.6
        if x in cells and not b.is_quiet(x) and not thin:
            y = cells[x]
            size = rng.randint(1, 2) + int(rng.random() * (0.8 + 0.55 * d))
            size = min(size, 6)
            if (d >= 2 or pal.vehicles > 1) and rng.random() < 0.035 * d * pal.vehicles:
                # a vehicle needs level ground and sky: look for room near this spot
                for vx in sorted(range(x - 8, x + 9), key=lambda c: abs(c - x)):
                    vy = cells.get(vx)
                    if (vy is not None and _flat_run(cells, vx, 3) and b.headroom(vx, vy, 6) >= 6
                            and not b.is_quiet(vx) and all(b.free(vx + o, vy) for o in range(-2, 3))):
                        pick = [(v, w) for v, w, start in themes.VEHICLES if d >= start] or [(2, 1.0)]
                        b.add(vx, vy, 'Vehicle', pal.pick(pick),
                              reserve=tuple((o, dy) for o in range(-2, 3) for dy in (0, 1)))
                        count += 1
                        size = max(1, size - 2)
                        break
            offsets = [o for o in range(-6, 7) if cells.get(x + o) is not None and abs(cells[x + o] - y) <= 1
                       and not b.is_quiet(x + o) and b.free(x + o, cells[x + o])]
            for cx in _spread(b, [x + o for o in offsets], size, 2):
                t, v = pal.pick(army)
                b.add(cx, cells[cx], t, v)
                count += 1
            # something explosive to shoot near about a third of the groups
            if rng.random() < 0.34 * pal.barrels:
                spots = [x + o for o in range(-5, 6) if cells.get(x + o) is not None and b.free(x + o, cells[x + o])
                         and not b.is_quiet(x + o) and b.solid(x + o, cells[x + o] - 1)]
                for bx in _spread(b, spots, rng.choice((1, 1, 2)), 1):
                    by = cells[bx]
                    b.put(bx, by, 'PropaneBarrel' if rng.random() < 0.2 else 'Barrel')
                    b.taken.add((bx, by))
                    if rng.random() < 0.25 and b.empty(bx, by + 1):
                        b.put(bx, by + 1, 'Barrel')
                        b.taken.add((bx, by + 1))
        x += max(3, int((rng.uniform(8.5, 13.5) - 0.9 * (d - 1)) / pal.density))
    return count


def place_pickups(b, d, x_from, x_to):
    """Ammo along the route, with a rare special crate."""
    rng = b.rng
    cells = outdoor_cells(b)
    x = x_from + rng.randint(20, 40)
    while x < x_to:
        for off in sorted(range(-6, 7), key=abs):
            cx = x + off
            if cells.get(cx) is not None and b.free(cx, cells[cx]) and not b.is_quiet(cx):
                var = 0 if rng.random() < 0.8 else b.pal.pick(SPECIAL_CRATES)
                b.add(cx, cells[cx], 'AmmoCrate', var)
                break
        x += rng.randint(38, 60) + int(4 * d)


def place_hazards(b, d):
    """Spikes in the pits, plus the occasional minefield on harder levels."""
    rng = b.rng
    for kind, x0, x1, y in b.spots:
        if kind != 'pit':
            continue
        far = x1 + 2  # the far bank: one rocket takes out the planks under whoever is crossing
        if d >= 2.5 and rng.random() < 0.5 and far < b.w and b.standable(far, b.surface[far] + 1, 2) \
                and not b.is_quiet(far):
            b.add(far, b.surface[far] + 1, 'Mook', 8)
        if b.pal.hazard_floor and rng.random() < 0.4:
            for x in range(x0, x1 + 1):
                fy = b.surface[x]
                for yy in range(fy - 2, fy + 1):
                    if b.fg[x][yy] == b.pal.ground and (x, yy) not in b.protected:
                        b.fg[x][yy] = b.pal.hazard_floor
        elif rng.random() < 0.3 + 0.1 * d:
            for x in range(x0, x1 + 1):
                fy = b.surface[x] + 1
                if b.standable(x, fy, 2) and rng.random() < 0.7:
                    b.add(x, fy, 'Trap', 0)
    if d >= 2.5 or b.pal.mines:
        cells = outdoor_cells(b)
        for _ in range(int((max(d, 2.5) - 1.5 + 2.5 * b.pal.mines) * b.w / 120)):
            x = rng.randint(30, b.w - 30)
            if _flat_run(cells, x, 1) and not b.is_quiet(x) and b.free(x, cells[x]):
                b.add(x, cells[x], 'Trap', 1)
