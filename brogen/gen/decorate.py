"""Visual dressing: backdrop hill layers and scenery. Nothing placed here affects gameplay."""
import math

from ..level import EMPTY


def _route(b, radius=6):
    """Route height per column: the ground surface, smoothed so the backdrop does not jitter."""
    s, w = b.surface, b.w
    out = []
    for x in range(w):
        lo, hi = max(0, x - radius), min(w, x + radius + 1)
        out.append(sum(s[lo:hi]) / (hi - lo))
    return out


def parallax(b, level=None):
    """Lay the far, middle and near backdrop layers along the route.

    The layers follow the ground surface; pass ``level`` to pin them to one height instead, for maps
    where most of the surface is the top of a mountain the players never see.
    """
    rng, w = b.rng, b.w
    route = _route(b) if level is None else [level] * w
    phase_a = rng.randrange(120) * 0.05
    phase_b = rng.randrange(120) * 0.05
    filler = b.pal.decor.get('filler')
    for kind, variants, margin, step, lift, amp in b.pal.decor.get('parallax', ()):
        for x in range(-margin, w + margin + 1, step):
            wobble = round((math.sin(phase_a) + math.sin(phase_b)) * amp)
            phase_a += 0.9
            phase_b += 0.51
            y = round(route[min(w - 1, max(0, x))]) + lift + wobble
            b.decorate(x, y, kind, rng.choice(variants))
            if filler and filler[0] == kind:  # fill the gap under the nearest layer down to the map floor
                while y > 6:
                    y -= 6
                    b.decorate(x + ((y // 3) % 3) - 1, y, filler[1], rng.choice(filler[2]))


def _open_ground(b, x):
    """A ground block under open sky that is not on the edge of a step."""
    s = b.surface[x]
    return (b.fg[x][s] != EMPTY and b.fg[x][s + 1] == EMPTY and b.bg[x][s + 1] == EMPTY
            and (x, s + 1) not in b.protected and b.surface[x - 1] >= s and b.surface[x + 1] >= s
            and b.headroom(x, s + 1, 5) >= 5)


def scenery(b, boss_x=None):
    """Trees, props and wrecks on open ground, furniture indoors, fittings on roofs and ceilings."""
    rng = b.rng
    ground = [x for x in range(1, b.w - 1) if _open_ground(b, x)]
    indoor = [(x, r.y0) for r in b.rooms if r.kind == 'room' for x in range(r.x0, r.x1 + 1)
              if b.standable(x, r.y0, 2)]
    ceiling = [(x, r.y1) for r in b.rooms if r.kind == 'room' and r.y1 - r.y0 >= 4
               for x in range(r.x0 + 1, r.x1) if b.fg[x][r.y1] == EMPTY and b.solid(x, r.y1 + 1)]
    roofs = [(x, r.y0) for r in b.rooms if r.kind == 'roof' for x in range(r.x0 + 1, r.x1)
             if b.standable(x, r.y0, 3)]
    pools = {'indoor': indoor, 'ceiling': ceiling, 'roof': roofs}
    for kind, variants, per, lift, where in b.pal.decor.get('scenery', ()):
        if where == 'ground':
            for x in rng.sample(ground, min(len(ground), len(ground) // per)):
                b.decorate(x, b.surface[x] + lift, kind, rng.choice(variants))
        else:
            pool = pools[where]
            for x, y in rng.sample(pool, min(len(pool), len(pool) // per)):
                b.decorate(x, y + lift, kind, rng.choice(variants))
    if boss_x is not None:
        near = [x for x in ground if 1 <= abs(x - boss_x) <= 4]
        for x in rng.sample(near, min(len(near), rng.randint(2, 3))):
            b.decorate(x, b.surface[x] + 1, 'PureEvilDecor', rng.randint(0, 5))


def walls(b, cells):
    """Windows, fans and pipes on the back walls of built rooms."""
    spec = b.pal.decor.get('windows')
    if not spec:
        return
    kind, variants = spec
    rng = b.rng
    for cell in cells:
        if cell.width < 6 or cell.height < 5:
            continue
        for _ in range(rng.choice((0, 1, 1, 2))):
            x = rng.randint(cell.x0 + 1, cell.x1 - 3)
            y = rng.randint(cell.y0 + 2, cell.y1 - 2)
            b.decorate(x, y, kind, rng.choice(variants))


SIGNPOSTS = {'L': 1, 'R': 2, 'U': 3, 'D': 4}  # TutorialObject arrow signs


def route_signs(b, route):
    """Point the way at every turn of the route, and now and then along straight runs."""
    from .lattice import ROOM
    from .themes import ARROWS
    kind, by_direction = ARROWS
    previous = None
    for k, (cell, nxt) in enumerate(zip(route, route[1:])):
        direction = 'U' if nxt.j > cell.j else 'D' if nxt.j < cell.j else 'R' if nxt.i > cell.i else 'L'
        if direction != previous or k % 5 == 0:
            x = (cell.x0 + cell.x1) // 2
            if cell.kind == ROOM:
                b.decorate(x, min(cell.y1 - 1, cell.y0 + 3), kind, by_direction[direction])
            elif b.standable(x, cell.y0, 2):
                b.decorate(x, cell.y0, 'TutorialObject', SIGNPOSTS[direction])
        previous = direction
