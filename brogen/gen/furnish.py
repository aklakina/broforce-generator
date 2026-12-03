"""Interior layouts for lattice cells: galleries, catwalks, pillars, ledges, cover and clutter.

Each function shapes one cell and records any raised standing surface it makes in ``cell.ledges``
as (x0, x1, y), where y is the row a unit stands on. Furnishing never blocks ``cell.reserved``
columns at floor level or ``cell.shafts`` columns at any height.
"""
from ..level import EMPTY
from . import extras
from .lattice import CAVE, ROOM


def _clear_span(cell, xa, xb):
    """Trim a span so it does not cross a shaft; returns the longest clear part or None."""
    best, start = None, None
    for x in range(xa, xb + 2):
        blocked = x > xb or x in cell.shafts
        if not blocked and start is None:
            start = x
        elif blocked and start is not None:
            if best is None or x - start > best[1] - best[0] + 1:
                best = (start, x - 1)
            start = None
    return best


def _slab(b, cell):
    return cell.style[1] if cell.kind == ROOM else b.pal.rock


def gallery(b, cell):
    """A solid gallery along one wall at mid height, with a ladder at its open end."""
    rng = b.rng
    if cell.height < 6 or cell.width < 8:
        return False
    span = rng.randint(max(3, cell.width // 3), max(4, cell.width * 2 // 3))
    left = rng.random() < 0.5
    xa, xb = (cell.x0, cell.x0 + span - 1) if left else (cell.x1 - span + 1, cell.x1)
    part = _clear_span(cell, xa, xb)
    if part is None or part[1] - part[0] < 2 or part[0] != xa and part[1] != xb:
        return False
    xa, xb = part
    y = cell.y0 + rng.choice((2, 3)) if cell.height < 7 else cell.y0 + 3
    b.fill(xa, y, xb, y, _slab(b, cell))
    cell.ledges.append((xa, xb, y + 1))
    lx = xb + 1 if xa == cell.x0 else xa - 1
    if cell.x0 < lx < cell.x1 and lx not in cell.shafts and rng.random() < 0.6:
        b.fill(lx, cell.y0, lx, y, b.pal.ladder)
        for yy in range(cell.y0, y + 1):
            b.taken.add((lx, yy))
    return True


def catwalk(b, cell):
    """A plank walkway across the middle of the room, open at both ends."""
    rng = b.rng
    if cell.height < 6 or cell.width < 9:
        return False
    part = _clear_span(cell, cell.x0 + rng.randint(2, 3), cell.x1 - rng.randint(2, 3))
    if part is None or part[1] - part[0] < 3:
        return False
    y = cell.y0 + 3
    b.fill(part[0], y, part[1], y, b.pal.platform)
    cell.ledges.append((part[0], part[1], y + 1))
    return True


def pillars(b, cell):
    """Columns that split the hall into bays; each leaves a two-high gap at the floor."""
    rng = b.rng
    if cell.width < 9 or cell.height < 5:
        return False
    spots = [x for x in range(cell.x0 + 3, cell.x1 - 2) if x not in cell.reserved and x not in cell.shafts]
    if not spots:
        return False
    material = cell.style[0] if cell.kind == ROOM else b.pal.rock
    made = []
    for _ in range(rng.choice((1, 1, 2))):
        options = [x for x in spots if all(abs(x - m) >= 4 for m in made)]
        if not options:
            break
        x = rng.choice(options)
        b.fill(x, cell.y0 + 2, x, cell.y1, material)
        b.taken.update(((x, cell.y0), (x, cell.y0 + 1)))
        cell.reserved.update(range(x - 2, x + 3))  # nothing gets stacked in or beside the gap under it
        made.append(x)
    return bool(made)


def dais(b, cell):
    """A raised block of floor to fight over: cover from below, high ground from above."""
    rng = b.rng
    if cell.width < 9:
        return False
    w = rng.randint(3, max(3, cell.width // 3))
    options = [x for x in range(cell.x0 + 2, cell.x1 - w - 1)
               if not any(c in cell.reserved or c in cell.shafts for c in range(x - 1, x + w + 1))]
    if not options:
        return False
    x = rng.choice(options)
    h = 1 if cell.height < 6 else rng.choice((1, 2))
    b.fill(x, cell.y0, x + w - 1, cell.y0 + h - 1, _slab(b, cell))
    cell.ledges.append((x, x + w - 1, cell.y0 + h))
    return True


def shelf(b, cell):
    """A rock or concrete ledge jutting from a wall, high enough to shoot down from."""
    rng = b.rng
    if cell.height < 6 or cell.width < 7:
        return False
    w = rng.randint(2, 4)
    left = rng.random() < 0.5
    xa, xb = (cell.x0, cell.x0 + w - 1) if left else (cell.x1 - w + 1, cell.x1)
    if any(x in cell.shafts for x in range(xa, xb + 1)):
        return False
    y = cell.y0 + rng.randint(3, min(4, cell.height - 3))
    b.fill(xa, y, xb, y, _slab(b, cell))
    cell.ledges.append((xa, xb, y + 1))
    return True


def clutter(b, cell):
    """Stacks of crates with the odd barrel, against a wall or mid-room."""
    rng = b.rng
    # cells already spoken for stay clear: the gap under a pillar is the only way past it
    spots = [x for x in range(cell.x0 + 1, cell.x1) if x not in cell.reserved and x not in cell.shafts
             and b.empty(x, cell.y0) and b.solid(x, cell.y0 - 1) and b.free(x, cell.y0)]
    if not spots:
        return False
    x = rng.choice(spots)
    for cx in range(x, min(x + rng.randint(1, 3), cell.x1)):
        if cx in cell.reserved or cx in cell.shafts or not b.empty(cx, cell.y0) or not b.free(cx, cell.y0):
            break
        for cy in range(cell.y0, cell.y0 + rng.choice((1, 1, 2))):
            if b.empty(cx, cy) and b.free(cx, cy):
                b.put(cx, cy, 'Barrel' if rng.random() < 0.25 * b.pal.barrels else 'Wood')
                b.taken.add((cx, cy))
    return True


def barricade(b, cell):
    """A low wall of sandbags facing the way the players come in."""
    rng = b.rng
    spots = [x for x in range(cell.x0 + 3, cell.x1 - 2) if x not in cell.reserved and x not in cell.shafts
             and b.empty(x, cell.y0) and b.solid(x, cell.y0 - 1) and b.free(x, cell.y0)]
    if not spots:
        return False
    x = rng.choice(spots)
    b.put(x, cell.y0, b.pal.cover)
    b.taken.add((x, cell.y0))
    if rng.random() < 0.4 and b.empty(x, cell.y0 + 1) and b.free(x, cell.y0 + 1) and cell.height > 4:
        b.put(x, cell.y0 + 1, b.pal.cover)
        b.taken.add((x, cell.y0 + 1))
    return True


LAYOUTS = [(gallery, 3.0), (catwalk, 2.0), (pillars, 2.0), (dais, 2.0), (shelf, 2.0), (None, 2.0)]


def furnish(b, cell):
    """Give a cell one structural layout and some clutter."""
    rng = b.rng
    if cell.kind not in (ROOM, CAVE):
        return
    layout = b.pal.pick(LAYOUTS + extras.LAYOUTS)
    if layout is not None:
        layout(b, cell)
        if rng.random() < 0.25:  # big rooms can take a second feature
            other = b.pal.pick(LAYOUTS + extras.LAYOUTS)
            if other is not None and other is not layout and cell.width >= 11:
                other(b, cell)
    for _ in range(rng.choice((0, 1, 1, 2))):
        (clutter if rng.random() < 0.65 else barricade)(b, cell)


def standing_spots(b, cell):
    """Free cells a unit can stand on in this cell: [(x, y)] on the floor and on every ledge."""
    out = [(x, cell.y0) for x in range(cell.x0, cell.x1 + 1) if b.standable(x, cell.y0, 2)]
    for xa, xb, y in cell.ledges:
        out += [(x, y) for x in range(xa, xb + 1) if b.standable(x, y, 2)]
    return out


def is_clear(b, x, y0, y1):
    return all(b.fg[x][y] == EMPTY for y in range(y0, y1 + 1))
