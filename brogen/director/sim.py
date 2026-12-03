"""What a trigger's actions do to a room, played forward in time.

This is a model, not the game. It uses numbers read from the game's code where they could be found
(a bro runs 110 units a second and a block is 16 units; things fall under 1100 units/s^2 up to
400 units/s; a scripted explosion reaches 58 units) and plain assumptions elsewhere, each marked
``assumed``. Where it has to guess it guesses on the dangerous side.

  * Collapse removes the block. A barrel, propane tank or boulder resting on it falls; nothing else does.
    A collapse aimed at a barrel or tank itself drops it if there is room under it and otherwise sets
    it off where it stands (assumed: the game "disturbs" such a block rather than deleting it).
  * A falling barrel or tank explodes where it lands; a boulder comes to rest there as an obstacle.
  * An explosion kills within BLAST blocks (walls do not shield), breaks the blocks next to it and
    sets off barrels and tanks within CHAIN blocks.
  * Burn makes a barrel or tank explode after FUSE seconds and a crate burn away after BURN seconds.
  * SpawnBlock fills an empty cell (and is counted as deadly for whoever is standing in it).
  * Enemies are counted, not played.
"""
import heapq
import math

from ..level import EMPTY
from ..triggers import Bombardment, Burn, Collapse, Explosion, SpawnBlock, SpawnMooks, _TERRAIN_OF
from ..gen.builder import LADDERS, PASSABLE

STEP = 16.0 / 110.0   # seconds a bro takes to run one block
GRAVITY = 1100.0 / 16.0  # blocks/s^2
FALL_MAX = 400.0 / 16.0  # blocks/s
BLAST = 58.0 / 16.0   # blocks: HiddenExplosives.range
BREAK = 1.5           # assumed: blocks within this of a blast are destroyed
CHAIN = 2.5           # assumed: barrels and tanks within this go off too
FUSE = 1.0            # assumed: seconds from burning to exploding
BURN = 2.5            # assumed: seconds a crate burns before it is gone
SHELL = 1.6           # seconds a bombardment shell takes to arrive
LOOSE = ('Barrel', 'PropaneBarrel')
BOULDER = 'Boulder'   # a fallen boulder, as an obstacle (not a terrain the game knows)
TOUGH = (BOULDER,)    # blocks a blast does not break


def fall_time(n):
    """Seconds to fall ``n`` blocks from rest."""
    t_max = FALL_MAX / GRAVITY
    d_max = 0.5 * GRAVITY * t_max * t_max
    return math.sqrt(2.0 * n / GRAVITY) if n <= d_max else t_max + (n - d_max) / FALL_MAX


class World:
    """A window of the level: its blocks and the hazards standing in it."""

    def __init__(self, x0, y0, x1, y1):
        self.x0, self.y0, self.x1, self.y1 = x0, y0, x1, y1
        self.fg = {}
        self.spikes, self.mines, self.boulders = set(), set(), set()
        self.saws = []  # (x, y) centres

    @classmethod
    def window(cls, b, cell, plan=None, margin=6):
        """The room, its neighbours' edges and the ground under it, with ``plan`` built in if given."""
        w = cls(max(0, cell.x0 - margin), max(0, cell.y0 - 9), min(b.w - 1, cell.x1 + margin), min(b.h - 1, cell.y1 + 5))
        for x in range(w.x0, w.x1 + 1):
            col = b.fg[x]
            for y in range(w.y0, w.y1 + 1):
                w.fg[(x, y)] = col[y]
        for d in b.level.doodads:
            w.doodad(d.x, d.y, d.type, d.variation)
        if plan is not None:
            w.fg.update({k: v for k, v in plan.overlay.items() if k in w.fg})
            for x, y, type, variation, _ in plan.doodads:
                w.doodad(x, y, type, variation)
        return w

    def doodad(self, x, y, type, variation):
        if (x, y) not in self.fg:
            return
        if type == 'Trap' and variation == 0:
            self.spikes.add((x, y))
        elif type == 'Trap' and variation == 1:
            self.mines.add((x, y))
        elif type == 'Trap' and variation in (2, 3):
            self.saws.append((x, y))
        elif type == 'Boulder':
            self.boulders.add((x, y))

    def copy(self):
        w = World(self.x0, self.y0, self.x1, self.y1)
        w.fg = dict(self.fg)
        w.spikes, w.mines, w.boulders, w.saws = set(self.spikes), set(self.mines), set(self.boulders), list(self.saws)
        return w

    def get(self, x, y):
        """Terrain at a cell; everything outside the window is rock."""
        return self.fg.get((x, y), 'Stone')

    def free(self, x, y):
        return (x, y) in self.fg and self.fg[(x, y)] in PASSABLE and (x, y) not in self.boulders

    def block(self, x, y):
        return not self.free(x, y)

    def saw_cells(self):
        return {(x + dx, y + dy) for x, y in self.saws for dx in (-1, 0, 1) for dy in (-1, 0, 1)}


class Outcome:
    """The result of a run: block changes and deadly cells over time, and how it all ends."""

    def __init__(self, world):
        self.start = world
        self.changes = []   # (time, x, y, terrain)
        self.moves = []     # (time, 'boulder', from, to)
        self.hazards = []   # (t0, t1, frozenset of cells, what)
        self.log = []       # (time, text) for reports
        self.enemies = 0
        self.end = 0.0
        self.final = None   # World after everything has happened

    def note(self, t, text):
        self.log.append((round(t, 2), text))
        self.end = max(self.end, t)

    def frames(self, step=STEP, limit=140):
        """The world and the deadly cells at each time step: [(World, set of cells)]."""
        n = min(limit, int(math.ceil(self.end / step)) + 3)
        changes = sorted(self.changes, key=lambda c: c[0])
        moves = sorted(self.moves, key=lambda m: m[0])
        out, w, ci, mi = [], self.start.copy(), 0, 0
        for s in range(n + 1):
            t0, t1 = s * step, (s + 1) * step
            while ci < len(changes) and changes[ci][0] < t1:
                _, x, y, terrain = changes[ci]
                if (x, y) in w.fg:
                    w.fg[(x, y)] = terrain
                ci += 1
            while mi < len(moves) and moves[mi][0] < t1:
                _, _, src, dst = moves[mi]
                w.boulders.discard(src)
                if dst is not None:
                    w.boulders.add(dst)
                mi += 1
            deadly = set()
            for a, c, cells, _ in self.hazards:
                if a < t1 and c >= t0:
                    deadly |= cells
            out.append((w.copy(), deadly))
        return out


def run(world, actions):
    """Play ``actions`` (triggers.Action objects, all counted from the moment the trigger fires)."""
    w = world.copy()
    out = Outcome(world)
    queue, n = [], 0
    lit = set()  # cells already burning

    def at(t, kind, x, y, extra=None):
        nonlocal n
        n += 1
        heapq.heappush(queue, (t, n, kind, x, y, extra))

    def set_block(t, x, y, terrain):
        if (x, y) in w.fg:
            w.fg[(x, y)] = terrain
            out.changes.append((t, x, y, terrain))

    def unsupported(t, x, y):
        """Whatever rested on (x, y - 1) has lost its footing."""
        if w.get(x, y) in LOOSE:
            at(t, 'drop', x, y, w.get(x, y))
        elif (x, y) in w.boulders:
            at(t, 'drop', x, y, BOULDER)

    def remove(t, x, y):
        if (x, y) in w.fg and w.fg[(x, y)] != EMPTY:
            set_block(t, x, y, EMPTY)
            unsupported(t + 0.02, x, y + 1)

    for a in actions:
        if isinstance(a, Collapse):
            at(a.delay, 'collapse', a.x, a.y)
        elif isinstance(a, Explosion):
            at(a.delay, 'blast', a.x, a.y, a.damage)
        elif isinstance(a, Burn):
            at(a.delay, 'burn', a.x, a.y)
        elif isinstance(a, Bombardment):
            at(a.delay + SHELL, 'blast', a.x, a.y, 33)
        elif isinstance(a, SpawnBlock):
            at(a.delay, 'spawn', a.x, a.y, _TERRAIN_OF[a.ground_type])
        elif isinstance(a, SpawnMooks):
            out.enemies += abs(a.mooks) + abs(a.suicide)
            out.note(a.delay, 'enemies arrive at (%d, %d)' % (a.x, a.y))

    guard = 0
    while queue and guard < 4000:
        guard += 1
        t, _, kind, x, y, extra = heapq.heappop(queue)
        if kind == 'collapse':
            here = w.get(x, y)
            if here in LOOSE:  # a barrel or tank is not removed: it is shaken loose, or goes off where it stands
                if w.free(x, y - 1):
                    at(t, 'drop', x, y, here)
                else:
                    out.note(t, 'the %s at (%d, %d) is set off' % (here, x, y))
                    at(t + 0.05, 'cook', x, y, here)
            elif here != EMPTY and (x, y) in w.fg:
                out.note(t, 'the %s at (%d, %d) gives way' % (here, x, y))
                remove(t, x, y)
        elif kind == 'spawn':
            if w.free(x, y):
                set_block(t, x, y, extra)
                out.hazards.append((t, t + 0.1, frozenset([(x, y)]), 'a block appears'))
                out.note(t, 'a %s appears at (%d, %d)' % (extra, x, y))
                if extra in LOOSE and w.free(x, y - 1):
                    at(t + 0.02, 'drop', x, y, extra)
        elif kind == 'burn':
            if (x, y) in lit:
                continue
            lit.add((x, y))
            here = w.get(x, y)
            if here in LOOSE:
                out.note(t, 'the %s at (%d, %d) is alight' % (here, x, y))
                at(t + FUSE, 'cook', x, y, here)
            elif here == 'Wood':
                near = frozenset((x + dx, y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1))
                out.hazards.append((t + 0.2, t + BURN, near, 'fire'))
                out.note(t, 'the crate at (%d, %d) is alight' % (x, y))
                at(t + BURN, 'collapse', x, y)
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    if w.get(x + dx, y + dy) in ('Wood',) + LOOSE and (x + dx, y + dy) in w.fg:
                        at(t + 0.6, 'burn', x + dx, y + dy)
        elif kind == 'cook':
            if w.get(x, y) == extra:
                set_block(t, x, y, EMPTY)
                unsupported(t + 0.02, x, y + 1)
                at(t, 'blast', x, y, 33)
        elif kind == 'drop':
            what = extra
            if what == BOULDER:
                if (x, y) not in w.boulders:
                    continue
                w.boulders.discard((x, y))
            else:
                if w.get(x, y) != what:
                    continue
                set_block(t, x, y, EMPTY)
            ny = y
            while w.free(x, ny - 1):
                ny -= 1
            fell = y - ny
            if fell == 0:  # it never left: put it back
                if what == BOULDER:
                    w.boulders.add((x, y))
                else:
                    set_block(t, x, y, what)
                continue
            unsupported(t + 0.02, x, y + 1)
            for k in range(1, fell + 1):
                out.hazards.append((t + fall_time(k - 1) - 0.05, t + fall_time(k) + 0.08,
                                    frozenset([(x, y - k)]), 'a falling %s' % what.lower()))
            land = t + fall_time(fell)
            out.note(t, 'a %s falls from (%d, %d) to (%d, %d)' % (what.lower(), x, y, x, ny))
            if what == BOULDER:
                out.moves.append((t, 'boulder', (x, y), None))
                out.moves.append((land, 'boulder', None, (x, ny)))
                w.boulders.add((x, ny))
                out.end = max(out.end, land)
            else:
                at(land, 'blast', x, ny, 33)
        elif kind == 'blast':
            if extra is not None and extra < 15:
                continue  # a blast that small is for show
            cells = frozenset((cx, cy) for cx in range(x - 4, x + 5) for cy in range(y - 4, y + 5)
                              if (cx - x) ** 2 + (cy - y) ** 2 <= BLAST * BLAST)
            out.hazards.append((t, t + 0.2, cells, 'an explosion'))
            out.note(t, 'explosion at (%d, %d)' % (x, y))
            for cx in range(x - 3, x + 4):
                for cy in range(y - 3, y + 4):
                    dist = math.hypot(cx - x, cy - y)
                    here = w.get(cx, cy)
                    if (cx, cy) not in w.fg or here == EMPTY:
                        continue
                    if here in LOOSE and dist <= CHAIN:
                        set_block(t, cx, cy, EMPTY)
                        unsupported(t + 0.02, cx, cy + 1)
                        at(t + 0.15, 'blast', cx, cy, 33)
                    elif dist <= BREAK and here not in TOUGH:
                        remove(t, cx, cy)
    out.final = w
    out.end = max([out.end] + [h[1] for h in out.hazards])
    return out


def picture(world, marks=None, zone=None):
    """The window as text, top row first: # solid, . open, H ladder, = planks, B barrel, P propane,
    C crate, o boulder, ^ spikes, S saw, m mine, and lower-case t under the trigger zone."""
    marks = marks or {}
    rows = []
    saw = world.saw_cells()
    for y in range(world.y1, world.y0 - 1, -1):
        row = ''
        for x in range(world.x0, world.x1 + 1):
            here = world.fg[(x, y)]
            if (x, y) in marks:
                ch = marks[(x, y)]
            elif (x, y) in world.boulders:
                ch = 'o'
            elif (x, y) in world.spikes:
                ch = '^'
            elif (x, y) in world.mines:
                ch = 'm'
            elif (x, y) in saw:
                ch = 'S'
            elif here == EMPTY:
                ch = 't' if zone and zone[0] <= x <= zone[2] and zone[1] <= y <= zone[3] else '.'
            elif here in LADDERS:
                ch = 'H'
            else:
                ch = {'Barrel': 'B', 'PropaneBarrel': 'P', 'Wood': 'C', 'Bridge2': '=', 'Bridge': '=',
                      'MetalBridge2': '=', 'MetalBridge': '=', 'SacredBridge': '=', 'AlienBridge': '='}.get(here, '#')
            row += ch
        rows.append(row)
    return '\n'.join(rows)
