"""Can a player live through a trap? A search over where a bro can be, one time step at a time.

One step is the time a bro takes to run one block (``sim.STEP``). In a step a bro moves at most one
column and, in the air, rises or falls by the amount a real jump would in that time: +2, +1, 0, -2,
-3, -3 blocks for a full jump (3 up, 4 across a gap), -1, -2, -3 for walking off an edge. A bro
holding a ladder or a wall, or standing on something, is *grounded* and may wait, walk, climb or jump.

Three players are tried against the same trap:

  naive   walks straight on at a run and never reacts. If nothing happens to this one, the trap has
          no teeth.
  blind   walks in the same way, then gets ``reaction`` steps of running on before choosing freely.
          If this one can live, the trap can be beaten on reflexes.
  aware   knows the trap and may do anything from the start, including never touching the trigger.
          If this one cannot live, the trap is unfair however it is signposted.

Afterwards the room is flooded again from wherever a survivor stands: every way out of the room
that could be reached before the trap must still be reachable.
"""
from ..gen import reach
from ..gen.builder import LADDERS
from . import sim

NEXT = {2: 1, 1: 0, 0: -2, -1: -2, -2: -3, -3: -3}  # vertical speed after a step at each speed
G = 'g'


def held(w, x, y):
    return (w.block(x, y - 1) or w.get(x, y) in LADDERS or w.get(x, y - 1) in LADDERS
            or w.block(x - 1, y) or w.block(x + 1, y))


def _grip(w, x, y):
    """Something to hang on to that is not a floor."""
    return w.get(x, y) in LADDERS or w.block(x - 1, y) or w.block(x + 1, y)


def _air(w, x, y, vy, dx):
    """One step in the air: sideways, then up or down. Returns (x, y, landed, cells passed) or None."""
    passed = []
    if dx:
        if not w.free(x + dx, y):
            return None
        x += dx
        passed.append((x, y))
    step = 1 if vy > 0 else -1
    for _ in range(abs(vy)):
        if not w.free(x, y + step):
            break
        y += step
        passed.append((x, y))
    return x, y, vy <= 0 and w.block(x, y - 1), passed


def moves(w, state, run=0):
    """Everything a bro in ``state`` can do in one step: [(new state, cells passed, fell fast)].

    With ``run`` (+1 or -1) the bro only keeps running that way."""
    x, y, mode = state
    out = []
    if mode == G and not held(w, x, y):
        mode = -1  # the footing has gone
    if mode != G:
        for dx in ((run,) if run else (0, -1, 1)):
            res = _air(w, x, y, mode, dx) or (_air(w, x, y, mode, 0) if run else None)
            if res is None:
                continue
            nx, ny, landed, passed = res
            fast = mode <= -2
            if landed:
                out.append(((nx, ny, G), passed, fast))
                continue
            out.append(((nx, ny, NEXT[mode]), passed, fast))
            if not run:
                if mode > 0:
                    out.append(((nx, ny, 0), passed, fast))  # let go of the jump early
                if _grip(w, nx, ny):
                    out.append(((nx, ny, G), passed, fast))
        return out
    if run:
        if w.free(x + run, y):
            out.append(((x + run, y, G if held(w, x + run, y) else -1), [(x + run, y)], False))
            return out
        for up in (1, 2):  # a runner hops onto anything up to two blocks high
            if not w.free(x, y + up):
                break
            if w.free(x + run, y + up):
                passed = [(x, y + k) for k in range(1, up + 1)] + [(x + run, y + up)]
                out.append(((x + run, y + up, G if held(w, x + run, y + up) else -1), passed, False))
                return out
        out.append(((x, y, G), [], False))  # stopped by something in the way
        return out
    out.append(((x, y, G), [], False))
    for dx in (-1, 1):
        if w.free(x + dx, y):
            out.append(((x + dx, y, G if held(w, x + dx, y) else -1), [(x + dx, y)], False))
    for vy in (2, 1):
        for dx in (0, -1, 1):
            res = _air(w, x, y, vy, dx)
            if res is not None:
                nx, ny, landed, passed = res
                out.append(((nx, ny, G if landed else NEXT[vy]), passed, False))
                if not landed and _grip(w, nx, ny):
                    out.append(((nx, ny, G), passed, False))
    if w.free(x, y + 1) and (w.get(x, y) in LADDERS or _grip(w, x, y + 1)):
        out.append(((x, y + 1, G), [(x, y + 1)], False))
    if w.free(x, y - 1):
        if w.get(x, y - 1) in LADDERS or _grip(w, x, y - 1):
            out.append(((x, y - 1, G), [(x, y - 1)], False))
        res = _air(w, x, y, -1, 0)
        out.append(((res[0], res[1], G if res[2] else -2), res[3], False))
    return out


def _dies(w, new, passed, fast, deadly, saws):
    cells = passed + [(new[0], new[1])]
    if any(c in deadly or c in saws for c in cells):
        return True
    if fast and any(c in w.spikes for c in cells):
        return True
    return new[2] == G and (new[0], new[1]) in w.mines


class Verdict:
    def __init__(self):
        self.naive = 'unharmed'   # the one who runs on: 'killed', 'stopped' or 'unharmed'
        self.lingerer = 'unharmed'  # the one who stops where the trap went off: 'killed' or 'unharmed'
        self.blind = self.aware = self.avoidable = self.after = self.wiped = False
        self.enemies = 0
        self.cut = []             # sides of the room that can no longer be reached afterwards
        self.log = []

    @property
    def teeth(self):
        return self.naive != 'unharmed' or self.lingerer == 'killed' or self.enemies > 0

    def fair(self, visible):
        return self.blind or (self.aware and visible)


def _grid(w):
    """The window as a level for ``reach.flood``; a fallen boulder counts as rubble."""
    class Grid:
        pass
    g = Grid()
    g.width, g.height = w.x1 - w.x0 + 1, w.y1 - w.y0 + 1
    g.fg = [[('Stone' if (x, y) in w.boulders else w.fg[(x, y)]) for y in range(w.y0, w.y1 + 1)]
            for x in range(w.x0, w.x1 + 1)]
    return g


def flood(w, starts):
    """Cells reachable in a still world from any of ``starts``, by the level walk check's rules."""
    g = _grid(w)
    saws = frozenset((x - w.x0, y - w.y0) for x, y in w.saw_cells())
    seen = set()
    for x, y in starts:
        if (x, y) not in seen and w.free(x, y):
            seen |= {(cx + w.x0, cy + w.y0) for cx, cy in reach.flood(g, (x - w.x0, y - w.y0), saws)}
    return seen


def _sides(cells, box):
    x0, y0, x1, y1 = box
    out = set()
    for x, y in cells:
        if x < x0 - 1:
            out.add('left')
        elif x > x1 + 1:
            out.add('right')
        elif y > y1 + 1:
            out.add('above')
        elif y < y0 - 2:
            out.add('below')
    return out


def check(world, zone, actions, start, direction, box, reaction=2):
    """Judge a trap. ``start`` is where the players stand as they come in, ``direction`` (+1 or -1)
    the way they walk, ``zone`` the trigger rectangle and ``box`` the room's interior."""
    v = Verdict()
    outcome = sim.run(world, actions)
    v.enemies, v.log = outcome.enemies, outcome.log
    frames = outcome.frames()
    saws = world.saw_cells()
    in_zone = lambda cells: any(zone[0] <= x <= zone[2] and zone[1] <= y <= zone[3] for x, y in cells)

    # the naive player, and the blind one up to the end of the reaction time
    state, fired, blind_from, tripped = (start[0], start[1], G), None, None, None
    for s in range(len(frames) + 60):
        if fired is None:
            w, deadly = world, frozenset()
        elif s - fired < len(frames):
            w, deadly = frames[s - fired]
        else:
            w, deadly = outcome.final, frozenset()
        new, passed, fast = moves(w, state, direction)[0]
        if fired is None and in_zone(passed + [(new[0], new[1])]):
            fired, tripped = s, new
            w, deadly = frames[0]
        if _dies(w, new, passed, fast, deadly, saws):
            v.naive = 'killed'
            break
        if fired is not None and s - fired == reaction - 1:
            blind_from = new
        if new == state and new[2] == G:
            if fired is not None and world.free(new[0] + direction, new[1]):
                v.naive = 'stopped'  # by something that was not there before
            break
        state = new
    if fired is None:
        v.log.append((0.0, 'a player walking in never reaches the trigger'))
    elif tripped is not None:
        # the one who stops dead where the trap went off (to fight, or to look around)
        st = tripped
        for s in range(1, len(frames)):
            w, deadly = frames[s]
            st, passed, fast = (st, [], False) if st[2] == G and held(w, st[0], st[1]) else moves(w, st, direction)[0]
            if _dies(w, st, passed, fast, deadly, saws):
                v.lingerer = 'killed'
                break

    def timed(frontier, first):
        """Survivors (grounded states) at the end, starting ``first`` steps after the trigger."""
        for s in range(first, len(frames)):
            w, deadly = frames[s]
            nxt = set()
            for st in frontier:
                for new, passed, fast in moves(w, st):
                    if new not in nxt and not _dies(w, new, passed, fast, deadly, saws):
                        nxt.add(new)
            frontier = nxt
            if not frontier:
                break
        return {(x, y) for x, y, mode in frontier if mode == G}

    before = flood(world, [start])
    wanted = _sides(before, box)

    def crossable(survivors):
        if not survivors:
            return False, sorted(wanted)
        after = flood(outcome.final, survivors)
        lost = sorted(wanted - _sides(after, box))
        return not lost, lost

    if blind_from is not None:
        v.blind = crossable(timed({blind_from}, reaction))[0]

    # the aware player: everything reachable before the trigger, then the timed search from each way in
    closure, stack, entries = {(start[0], start[1], G)}, [(start[0], start[1], G)], set()
    w0, deadly0 = frames[0]
    while stack:
        st = stack.pop()
        for new, passed, fast in moves(world, st):
            cells = passed + [(new[0], new[1])]
            if in_zone(cells):
                if not _dies(w0, new, passed, fast, deadly0, saws):
                    entries.add(new)
            elif new not in closure and not _dies(world, new, passed, fast, frozenset(), saws):
                closure.add(new)
                stack.append(new)
    v.avoidable = 'right' in _sides({(x, y) for x, y, _ in closure}, box) if direction > 0 else \
        'left' in _sides({(x, y) for x, y, _ in closure}, box)
    survivors = timed(entries, 1) if entries else set()
    ok, lost = crossable(survivors)
    v.aware = ok
    v.wiped = not survivors
    # the room after the trap, for whoever comes next (a respawned player walks in the same way)
    again = flood(outcome.final, [start]) if outcome.final.free(*start) else set()
    v.cut = sorted(wanted - _sides(again, box))
    v.after = not v.cut
    if not v.aware and lost and not v.wiped:
        v.cut = sorted(set(v.cut) | set(lost))
    return v
