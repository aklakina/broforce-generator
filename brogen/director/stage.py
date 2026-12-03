"""Putting library pieces into real levels.

``use`` offers a set of pieces to the generator's trap and furnishing passes for as long as the
``with`` block lasts. Each piece is fitted to the actual room and judged again there, with the
room's own furniture and neighbours: a trap is only built where the room can still be crossed
afterwards and, below level difficulty ``UNCHECKED_FROM``, where it still meets its own difficulty
there (easy: beaten on reflexes; hard: a player who knows it lives; deadly: no check). From that
level difficulty on a trap may kill whoever walks in, however careful: only the way through has to
survive it.

A piece only goes into levels at or above the floor of its difficulty (``library.FLOOR``), and comes
up most often in the levels its difficulty suits best.
"""
import contextlib

from ..gen import extras, traps
from ..gen.lattice import CAVE, ROOM
from . import interp, library, sim, survive

KINDS = {'room': ROOM, 'cave': CAVE}
REPEATS = {'trap': 2, 'layout': 3}  # how often one piece may appear in one level
UNCHECKED_FROM = library.FLOOR[3]  # level difficulty from which traps no longer have to be survivable
# weight by how far a piece's difficulty is below the one that suits the level best
BELOW = {0: 1.5, 1: 1.0, 2: 0.5}


def _start(b, cell, entry):
    """Where the players stand as they come into the room from ``entry``, or None."""
    xs = range(cell.x0, cell.x0 + 3) if entry == 'L' else range(cell.x1, cell.x1 - 3, -1)
    for x in xs:
        if b.empty(x, cell.y0) and b.empty(x, cell.y0 + 1) and b.solid(x, cell.y0 - 1):
            return x, cell.y0
    return None


def trap(spec):
    """A trap function for ``traps.INDOOR`` that builds ``spec``."""
    tier = library.difficulty(spec)

    def place(b, lat, cell, d, prev=None, nxt=None):
        if extras.PLACED.count(spec['name']) >= REPEATS['trap']:
            return False
        entry = traps._entry_side(cell, prev) or b.rng.choice('LR')
        start = _start(b, cell, entry)
        if start is None:
            return False
        try:
            p = interp.plan(spec, b, cell, d, entry, lat, b.rng)
        except interp.NoFit:
            return False
        box = (cell.x0, cell.y0, cell.x1, cell.y1)
        before = survive._sides(survive.flood(sim.World.window(b, cell), [start]), box)
        world = sim.World.window(b, cell, p)
        if not survive._sides(survive.flood(world, [start]), box) >= before:
            return False
        v = survive.check(world, p.zone, p.actions, start, 1 if entry == 'L' else -1, box)
        if not v.after:  # the room must stay crossable for whoever comes next
            return False
        if d < UNCHECKED_FROM and tier < 3:
            if not (v.aware and v.fair(p.visible)) or (tier == 1 and not v.blind):
                return False
        interp.apply(b, cell, p)
        extras.PLACED.append(spec['name'])
        return True
    place.__name__ = spec['name']
    return place


def layout(spec):
    """A layout function for ``furnish.LAYOUTS`` that builds ``spec``."""
    def place(b, cell):
        if extras.PLACED.count(spec['name']) >= REPEATS['layout']:
            return False
        entry = b.rng.choice('LR')
        start = _start(b, cell, entry) or _start(b, cell, 'R' if entry == 'L' else 'L')
        if start is None:
            return False
        try:
            p = interp.plan(spec, b, cell, b.pal.difficulty or 3.0, entry, None, b.rng, guard=False)
        except interp.NoFit:
            return False
        box = (cell.x0, cell.y0, cell.x1, cell.y1)
        before = survive._sides(survive.flood(sim.World.window(b, cell), [start]), box)
        if not survive._sides(survive.flood(sim.World.window(b, cell, p), [start]), box) >= before:
            return False
        interp.apply(b, cell, p)
        extras.PLACED.append(spec['name'])
        return True
    place.__name__ = spec['name']
    return place


@contextlib.contextmanager
def use(pieces, weight=3.0, featured=(), difficulty=None):
    """Offer ``pieces`` to the generator. ``weight`` is how often each comes up beside the built-in
    traps and layouts (which weigh 1.5 to 3); pieces named in ``featured`` come up three times as often.

    With the level's ``difficulty``, pieces too hard for it are left out and the rest are weighted
    by how well their own difficulty suits it."""
    saved = (list(extras.TRAPS), list(extras.LAYOUTS))
    best = library.band(difficulty) if difficulty is not None else None
    for spec in pieces:
        tier = library.difficulty(spec)
        if best is not None and tier > best:
            continue
        w = weight * (1.0 + 0.25 * max(-2, min(4, spec.get('meta', {}).get('rating', 0))))
        w *= 3.0 if spec['name'] in featured else 1.0
        w *= BELOW[best - tier] if best is not None else 1.0
        if spec['kind'] == 'trap':
            extras.TRAPS.append((trap(spec), w, tuple(KINDS[k] for k in spec['needs']['where'])))
        else:
            extras.LAYOUTS.append((layout(spec), w))
    # invented pieces share the stage with the built-in ones: together they get about two picks in five
    for pool, cap in ((extras.TRAPS, 18.0), (extras.LAYOUTS, 9.0)):
        total = sum(entry[1] for entry in pool)
        if total > cap:
            pool[:] = [(entry[0], entry[1] * cap / total) + tuple(entry[2:]) for entry in pool]
    try:
        yield
    finally:
        extras.TRAPS[:], extras.LAYOUTS[:] = saved
