"""Ground shaping: the surface profile, rock veins, caves and the walls behind them."""
from ..level import EMPTY


def clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


def lay(b, x, y):
    """Make ``y`` the top ground row of column ``x``: earth from the bottom up to it, air above."""
    if not 0 <= x < b.w:
        return y
    y = clamp(y, 2, b.h - 4)
    b.surface[x] = y
    col = b.fg[x]
    ground = b.pal.ground
    for yy in range(y + 1):
        col[yy] = ground
    for yy in range(y + 1, b.h):
        col[yy] = EMPTY
    return y


def flat(b, x0, x1, y):
    for x in range(x0, x1 + 1):
        lay(b, x, y)
    return y


def rolling(b, x0, x1, y, step=0.18, max_step=1, min_run=3, lo=6, hi=None, drift=0.0):
    """Stepped terrain from ``x0`` to ``x1`` starting at height ``y``. Returns the final height.

    ``step`` is the chance per column of changing height once a plateau is ``min_run`` wide,
    ``drift`` biases the direction (positive climbs).
    """
    hi = b.h - 30 if hi is None else hi
    rng = b.rng
    run = 0
    for x in range(x0, x1 + 1):
        if run >= min_run and rng.random() < step:
            dy = rng.randint(1, max_step)
            if y - dy < lo:
                up = True
            elif y + dy > hi:
                up = False
            else:
                up = rng.random() < 0.5 + drift
            y = clamp(y + (dy if up else -dy), lo, hi)
            run = 0
        lay(b, x, y)
        run += 1
    return y


def mound(b, x0, x1, y, height):
    """A hill (positive height) or a hollow (negative): slope, level stretch, slope back to ``y``."""
    n = x1 - x0 + 1
    flank = max(2, min(n // 3, abs(height) * 2))
    for i, x in enumerate(range(x0, x1 + 1)):
        if i < flank:
            h = height * (i + 1) / flank
        elif i >= n - flank:
            h = height * (n - i) / flank
        else:
            h = height
        lay(b, x, y + round(h))
    return y


def veins(b, density=1.0):
    """Scatter blobs of harder rock through the ground so digging is not uniform."""
    pal, rng = b.pal, b.rng
    if not pal.rocks:
        return
    area = sum(b.surface)
    for _ in range(int(area * density / 150)):
        cx = rng.randrange(b.w)
        if b.surface[cx] < 4:
            continue
        cy = rng.randint(0, b.surface[cx] - 2)
        rock = pal.pick(pal.rocks)
        rx, ry = rng.randint(2, 7), rng.randint(1, 3)
        for x in range(max(0, cx - rx), min(b.w, cx + rx + 1)):
            for y in range(max(0, cy - ry), cy + ry + 1):
                if y >= b.surface[x] or (x, y) in b.protected or b.fg[x][y] != pal.ground:
                    continue
                d = ((x - cx) / (rx + 0.5)) ** 2 + ((y - cy) / (ry + 0.5)) ** 2
                if d + rng.random() * 0.35 < 1.0:
                    b.fg[x][y] = rock


def _can_carve(b, x, y, cover):
    if not (1 <= x < b.w - 1) or y < 3 or y > b.surface[x] - cover:
        return False
    return (x, y) not in b.protected


def cave(b, cx, cy, steps, cover=3, brush=1):
    """Carve a winding pocket with a drunkard's walk. Returns the carved cells."""
    rng = b.rng
    carved = set()
    x, y = cx, cy
    dx = rng.choice((-1, 1))
    for _ in range(steps):
        for ox in range(-brush, brush + 1):
            for oy in range(0, brush + 2):
                if _can_carve(b, x + ox, y + oy, cover):
                    carved.add((x + ox, y + oy))
        r = rng.random()
        if r < 0.62:
            x += dx
        elif r < 0.74:
            dx = -dx
            x += dx
        elif r < 0.87:
            y += 1
        else:
            y -= 1
        x = clamp(x, 2, b.w - 3)
        y = clamp(y, 3, max(3, b.surface[x] - cover - brush - 1))
    for x, y in carved:
        b.fg[x][y] = EMPTY
        b.bg[x][y] = b.pal.ground_bg
    return carved


def caves(b, count, x0=0, x1=None):
    """Carve ``count`` hidden pockets under the surface. Returns a list of carved cell sets."""
    rng = b.rng
    x1 = b.w - 1 if x1 is None else x1
    out = []
    for _ in range(count * 4):
        if len(out) >= count:
            break
        cx = rng.randint(x0 + 3, max(x0 + 3, x1 - 3))
        if b.surface[cx] < 11 or b.is_quiet(cx):
            continue
        cy = rng.randint(3, b.surface[cx] - 6)
        if (cx, cy) in b.protected:
            continue
        cells = cave(b, cx, cy, rng.randint(14, 44))
        if len(cells) >= 12:
            out.append(cells)
    return out
