"""Populate lattice levels room by room along the route: flags, prisoners, enemies and loot."""
from ..triggers import Bombardment, Collapse, Explosion
from . import populate, themes
from .furnish import standing_spots
from .lattice import CAVE


def spaced(rng, spots, n, gap=2):
    """Choose up to n (x, y) spots, keeping ``gap`` columns between units that share a row."""
    spots = list(spots)
    rng.shuffle(spots)
    out = []
    for x, y in spots:
        if len(out) >= n:
            break
        if all(oy != y or abs(ox - x) >= gap for ox, oy in out):
            out.append((x, y))
    return out


def place_flag(b, cell, strict=True):
    """A checkpoint on a level stretch of the cell's floor. Returns its column or None.

    ``strict`` keeps a wide berth from traps and other flags; the relaxed form is the fallback that
    guarantees a level gets a checkpoint at all.
    """
    reach, spread = (6, (-6, -3, 0, 3, 6)) if strict else (4, (-3, 0, 3))
    # a flag is a respawn point: keep it well away from anything rigged to blow up or give way
    danger = [(a.x, a.y) for t in b.level.triggers for a in t.actions
              if isinstance(a, (Bombardment, Collapse, Explosion))]
    xs = [x for x in range(cell.x0 + 1, cell.x1)
          if x not in cell.shafts and all(b.standable(x + o, cell.y0, 4) for o in (-1, 0, 1))
          and all(abs(x - ax) + abs(cell.y0 - ay) > reach for ax, ay in danger)
          and not any(b.is_quiet(x + o) for o in spread)   # well clear of the boss and other flags
          and not any(lo <= x <= hi for lo, hi in b.no_flag)]
    if not xs:
        return None
    mid = (cell.x0 + cell.x1) // 2
    x = min(xs, key=lambda c: abs(c - mid))
    b.add(x, cell.y0, 'CheckPoint', 0)
    b.quiet.append((x - 2, x + 2))
    return x


def place_loot(b, cell, rich=False):
    spots = [(x, y) for x, y in standing_spots(b, cell) if x not in cell.shafts]
    if not spots:
        return
    x, y = b.rng.choice(spots)
    if rich and y == cell.y0 and b.rng.random() < 0.3 and populate.place_cage(b, x, y):
        return
    if b.rng.random() < (0.5 if rich else 0.3):
        b.add(x, y, 'AmmoCrate', b.pal.pick(populate.SPECIAL_CRATES) if rich and b.rng.random() < 0.5 else 0)
    else:
        b.add(x, y, 'Crate', b.rng.randint(0, 3))


def place_squad(b, cell, d, scale=1.0):
    """Enemies for one cell: gunners on the ledges, the rest on the floor. Returns how many were placed."""
    rng, pal = b.rng, b.pal
    floor = populate.roster(pal, d)
    perch = populate.roster(pal, d, themes.PERCH_MOOKS, extras=False)
    if cell.kind == CAVE and pal.cave_enemies and rng.random() < 0.4:
        floor = [((t, v), w) for t, v, w, start in pal.cave_enemies if d >= start] or floor
    spots = [(x, y) for x, y in standing_spots(b, cell) if not b.is_quiet(x)]
    want = cell.width / 4.5 * (0.6 + 0.22 * d) * pal.density * scale
    n = min(len(spots), max(1, int(want + rng.random())))
    placed = 0
    for x, y in spaced(rng, spots, n):
        t, v = pal.pick(perch if y > cell.y0 + 1 else floor)
        b.add(x, y, t, v)
        placed += 1
    return placed


def garrison_route(b, route, d, flag_every=6):
    """Fill the cells of the main route in order. The first cell is the start and stays empty."""
    rng = b.rng
    since_flag = 1
    since_cage = 2
    total = len(route)
    for k, cell in enumerate(route[1:], 1):
        local = d + 0.8 * k / total  # the garrison stiffens as the players get deeper in
        since_flag += 1
        since_cage += 1
        if since_flag >= flag_every and cell.role != 'trap' and place_flag(b, cell) is not None:
            since_flag = 0
        if since_cage >= 9 + int(d) and rng.random() < 0.5 and cell.width >= 5:
            xs = [x for x in range(cell.x0, cell.x1) if x not in cell.shafts and x + 1 not in cell.shafts]
            rng.shuffle(xs)
            if any(populate.place_cage(b, x, cell.y0) for x in xs):
                since_cage = 0
        place_squad(b, cell, local, 0.5 if k == 1 else 1.0)
        if rng.random() < 0.3:
            place_loot(b, cell)


def ensure_cage(b, cells):
    """Every level has at least one prisoner to rescue: add a cage if none was placed."""
    if any(d.type == 'Cage' for d in b.level.doodads):
        return
    cells = list(cells)
    b.rng.shuffle(cells)
    for cell in cells:
        for x in range(cell.x0, cell.x1):
            if x not in cell.shafts and x + 1 not in cell.shafts and not b.is_quiet(x)                     and populate.place_cage(b, x, cell.y0):
                return


def garrison_side_rooms(b, cells, d):
    """Dead-end rooms off the route: something worth having, and something guarding it."""
    for cell in cells:
        place_loot(b, cell, rich=True)
        place_squad(b, cell, d + 0.5, 0.7)


def ensure_flag(b, route, others=()):
    """Every level has at least one checkpoint besides the final one: add one near the middle if not.

    Route cells are tried first, then any of ``others`` (rooms off the route, roofs, alleys).
    """
    boss = [d for d in b.level.doodads if d.type == 'PureEvil']
    start = [d for d in b.level.doodads if d.type == 'SpawnPoint']
    for d in b.level.doodads:
        if d.type == 'CheckPoint' and all(abs(d.x - o.x) + abs(d.y - o.y) > 8 for o in boss + start):
            return
    middle = len(route) // 2
    centre = route[middle]
    spare = sorted(others, key=lambda c: abs(c.i - centre.i) + abs(c.j - centre.j))
    for strict in (True, False):
        for cell in sorted(route[2:-2], key=lambda c: abs(c.order - middle)) + spare:
            if place_flag(b, cell, strict) is not None:
                return
