"""Traps and rigged set pieces.

Every trap here is built from mechanics read out of the game's code and prefab data:

  * an Area trigger fires once when a player's cell is inside its rectangle; a player standing on
    floor row F is in row F + 1; each of its actions runs after its own delay;
  * spikes kill only what falls onto them, so they go at the bottom of drops;
  * barrels and boulders fall when what holds them goes, crush what is under them, and barrels
    explode on landing;
  * a propane tank lying on a rotator flies along the floor about a second after anything damages it;
  * a saw blade hurts on touch and, shot loose, rolls along the floor (variation 2 right, 3 left);
  * oil-fire jets burn for one second in every five, all in step;
  * a rocket battery stands on a floor and fires when it has line of sight (variation 8 left, 9 right);
  * an alarm tower under open sky calls paratroopers once a scout or a player sets it off;
  * a bridge plank whose neighbours are gone falls, so a span cut plank by plank comes down for good.

Trap functions take the builder, the lattice, the cell and the difficulty, plus the route cells
before and after it, and return True if they rigged the cell. Nothing a trap makes or leaves behind
is indestructible, so no trap can block the route for good.
"""
from ..level import EMPTY
from ..triggers import Bombardment, Burn, Collapse, Explosion, SpawnMooks
from . import extras, themes
from .builder import BRIDGES, LADDERS
from .lattice import CAVE, EARTH, ROOM, YARD

LETHAL = 33  # explosion damage that kills and breaks nearby blocks, the value community levels use most
EXPLOSIVE_CRATE = {'Jungle': 3, 'BurningJungle': 3, 'Forest': 3, 'Desert': 3, 'City': 5}


def _clear_columns(cell, width, margin=2):
    """First columns of runs ``width`` wide that are free of doors, ladders and shafts."""
    out = []
    for x in range(cell.x0 + margin, cell.x1 - margin - width + 2):
        if not any(c in cell.reserved or c in cell.shafts for c in range(x - 1, x + width + 1)):
            out.append(x)
    return out


def _entry_side(cell, prev):
    """'L' or 'R' if the route walks into the cell from that side, else None."""
    if isinstance(cell, Space):
        return cell.entry
    if prev is None or prev.j != cell.j:
        return None
    return 'L' if prev.i < cell.i else 'R'


def _wall_closed(lat, cell, side):
    if isinstance(cell, Space):
        return cell.closed[side]
    key = (cell.i - 1, cell.j) if side == 'L' else (cell.i, cell.j)
    return lat.side.get(key) is None


class Space:
    """A room of a free-standing structure (bunker, tunnel, mountain passage) dressed as a lattice
    cell, so the same traps can be rigged in it. The way in is read off its walls."""

    def __init__(self, b, room, kind):
        self.x0, self.x1, self.y0, self.y1 = room.x0, room.x1, room.y0, room.y1
        self.floor = self.y0 - 1
        self.width, self.height = self.x1 - self.x0 + 1, self.y1 - self.y0 + 1
        self.kind = kind
        self.i = self.j = 0
        self.role = None
        self.reserved = set()
        self.shafts = {x for x in range(self.x0 - 1, self.x1 + 2)
                       if any(b.get(x, y) in LADDERS for y in range(self.y0 - 1, self.y1 + 2))}
        under = b.get(self.x0, self.floor)
        self.style = (under, under if b.solid(self.x0, self.floor) else b.pal.rock, None)
        self.closed = {'L': all(b.solid(self.x0 - 1, y) for y in range(self.y0, self.y1 + 1)),
                       'R': all(b.solid(self.x1 + 1, y) for y in range(self.y0, self.y1 + 1))}
        # walked into through the one open side; with both open, from the left like the level itself
        self.entry = None if self.closed['L'] and self.closed['R'] else 'R' if self.closed['L'] else 'L'


def _floor_free(b, cell, x, height=1):
    """A floor cell with solid footing and ``height`` clear, unused cells above it."""
    return (b.solid(x, cell.floor) and b.fg[x][cell.floor] != 'Quicksand'
            and all(b.empty(x, cell.y0 + h) and (x, cell.y0 + h) not in b.taken for h in range(height)))


KEEP_CLEAR = ('SpawnPoint', 'CheckPoint', 'PureEvil', 'Cage')


def _safe(b, cells, margin=5):
    """True if none of the cells about to be destroyed or blown up is near the start, a flag, a cage or the boss."""
    keep = [(d.x, d.y) for d in b.level.doodads if d.type in KEEP_CLEAR]
    return all(abs(x - kx) + abs(y - ky) > margin for x, y in cells for kx, ky in keep)


def _walkable(b, cell, xa, xb):
    """True if every column from xa to xb has floor under it and room to walk."""
    return all(b.solid(x, cell.floor) and b.headroom(x, cell.y0, 3) >= 3 for x in range(xa, xb + 1))


def _dig_pit(b, xa, xb, floor, depth, tell=0.7):
    """Hollow out a spiked pit under floor row ``floor`` and wire its lid to give way."""
    rng, pal = b.rng, b.pal
    for x in range(xa, xb + 1):
        for y in range(floor - depth, floor):
            b.fg[x][y] = EMPTY
            b.bg[x][y] = pal.ground_bg
        b.add(x, floor - depth, 'Trap', 0)
        b.taken.add((x, floor + 1))
        if rng.random() < tell:  # a planked-over stretch is the tell for anyone paying attention
            b.fg[x][floor] = pal.platform
    b.protect(xa - 1, floor - depth - 1, xb + 1, floor)
    b.trigger(xa, floor + 1, xb, floor + 3, [Collapse(x, floor, 0.04 * k) for k, x in enumerate(range(xa, xb + 1))])


def pit(b, lat, cell, d, prev=None, nxt=None):
    """A spike pit under a stretch of floor that gives way when someone walks onto it."""
    if lat is None:  # a structure's room: dig if there is untouched ground under it
        return ground_pit(b, cell.x0 - 1, cell.x1 + 1, cell.y0, d)
    below = lat.get(cell.i, cell.j - 1)
    if below is None or below.kind != EARTH or below.height < 5:
        return False
    width = b.rng.randint(3, 5)
    options = [x for x in _clear_columns(cell, width) if all(_floor_free(b, cell, c) for c in range(x, x + width))
               and _safe(b, [(c, cell.floor) for c in range(x, x + width)])]
    if not options:
        return False
    xa = b.rng.choice(options)
    _dig_pit(b, xa, xa + width - 1, cell.floor, min(4, below.height - 1), max(0.1, 0.75 - 0.1 * d))
    cell.reserved.update(range(xa - 1, xa + width + 1))
    return True


def deadfall(b, lat, cell, d, prev=None, nxt=None):
    """Barrels on a shelf under the ceiling; the shelf gives way as the players pass beneath."""
    rng = b.rng
    if cell.height < 6:
        return False
    width = rng.randint(3, 5)
    shelf, load = cell.y1 - 1, cell.y1
    options = [x for x in _clear_columns(cell, width, 1)
               if all(b.empty(c, shelf) and b.empty(c, load) and b.solid(c, load + 1) for c in range(x, x + width))
               and _walkable(b, cell, x, x + width - 1)
               and _safe(b, [(c, yy) for c in range(x, x + width) for yy in (cell.y0, shelf)])]
    if not options:
        return False
    xa = rng.choice(options)
    xb = xa + width - 1
    material = cell.style[1] if cell.kind == ROOM else b.pal.rock
    for x in range(xa, xb + 1):
        b.fg[x][shelf] = material
        b.fg[x][load] = 'Barrel'
        b.taken.update(((x, shelf), (x, load)))
    b.trigger(xa, cell.y0, xb, cell.y0 + 2, [Collapse(x, shelf, 0.0) for x in range(xa, xb + 1)])
    return True


def rockfall(b, lat, cell, d, prev=None, nxt=None):
    """Loose boulders wedged under the roof; the rock holding them is blown out as the players pass."""
    rng = b.rng
    if cell.height < 5:
        return False
    width = rng.randint(2, 4)
    top, roof = cell.y1, cell.y1 + 1
    options = [x for x in _clear_columns(cell, width, 1)
               if all(b.empty(c, top) and (c, top) not in b.taken and b.solid(c, roof) and (c, roof) not in b.taken
                      and (c, roof + 1) not in b.taken for c in range(x, x + width))
               and _walkable(b, cell, x, x + width - 1)
               and _safe(b, [(c, yy) for c in range(x, x + width) for yy in (cell.y0, roof, roof + 1)])]
    if not options:
        return False
    xa = rng.choice(options)
    for x in range(xa, xa + width):
        b.add(x, top, 'Boulder', 0)
        b.taken.add((x, roof + 1))  # nothing gets stood on the floor that is about to go
    b.trigger(xa, cell.y0, xa + width - 1, cell.y0 + 2, [Collapse(x, roof, 0.05) for x in range(xa, xa + width)])
    return True


def chase(b, lat, cell, d, prev=None, nxt=None):
    """Charges go off one after another along the room, starting behind whoever walked in."""
    side = _entry_side(cell, prev)
    if side is None or cell.width < 9 or d < 2.5:
        return False
    y = cell.y0
    xs = [x for x in range(cell.x0 + 1, cell.x1, 3) if b.empty(x, y) and x not in cell.shafts]
    if len(xs) < 3 or not _safe(b, [(x, y) for x in xs], 7):
        return False
    if side == 'R':
        xs.reverse()
    trip = xs[1]
    if not _walkable(b, cell, trip, trip + 1):
        return False
    b.trigger(trip, y, trip + 1, y + 2, [Explosion(x, y, 0.9 + 0.4 * k, LETHAL) for k, x in enumerate(xs)])
    return True


def ambush(b, lat, cell, d, prev=None, nxt=None):
    """Paratroopers drop out of the rafters once the players reach the middle of the room."""
    rng = b.rng
    if cell.height < 6 or cell.width < 8:
        return False
    mid = (cell.x0 + cell.x1) // 2
    if mid in cell.shafts or not b.empty(mid, cell.y1 - 1) or not _walkable(b, cell, mid - 1, mid + 1):
        return False
    count = 2 + int(d * 0.6) + rng.randint(0, 1)
    suicide = rng.choice((0, 0, 1)) if d >= 2 else 0
    b.trigger(mid - 1, cell.y0, mid + 1, cell.y0 + 2,
              [SpawnMooks(mid, cell.y1 - 1, count, suicide, True, max(3, cell.width - 4), 0.3)])
    return True


def cannon(b, lat, cell, d, prev=None, nxt=None):
    """A propane tank lying at the far end of the room, lit as the players walk in: it comes down the
    floor at them about a second later. Jump it."""
    side = _entry_side(cell, prev)
    if side is None or cell.width < 9:
        return False
    far = 'R' if side == 'L' else 'L'
    if not _wall_closed(lat, cell, far):
        return False
    # variation 0 flies left and lies over (x, x - 1); variation 1 flies right over (x, x + 1)
    x, other, variation = (cell.x1, cell.x1 - 1, 0) if far == 'R' else (cell.x0, cell.x0 + 1, 1)
    if not (_floor_free(b, cell, x, 2) and _floor_free(b, cell, other) and x not in cell.shafts
            and other not in cell.shafts):
        return False
    trip = cell.x0 + 2 if side == 'L' else cell.x1 - 3
    if not _walkable(b, cell, trip, trip + 1):
        return False
    b.fg[x][cell.y0] = 'PropaneBarrel'
    b.add(x, cell.y0, 'TerrainRotators', variation, reserve=((0, 0), (0, 1), (other - x, 0)))
    b.trigger(trip, cell.y0, trip + 1, cell.y0 + 2, [Burn(x, cell.y0, 0.0)])
    return True


def turret(b, lat, cell, d, prev=None, nxt=None):
    """A rocket battery against the far wall, covering the way in."""
    side = _entry_side(cell, prev)
    if side is None or cell.width < 9 or cell.height < 4 or d < 2.5:
        return False
    far = 'R' if side == 'L' else 'L'
    if not _wall_closed(lat, cell, far):
        return False
    x, variation = (cell.x1 - 1, 8) if far == 'R' else (cell.x0, 9)  # two columns wide: x and x + 1
    if not all(_floor_free(b, cell, c, 3) and c not in cell.shafts for c in (x, x + 1)):
        return False
    b.add(x, cell.y0, 'WallOfGuns', variation, reserve=tuple((dx, dy) for dx in (0, 1) for dy in (0, 1, 2)))
    return True


def saw(b, lat, cell, d, prev=None, nxt=None):
    """A saw blade spinning across the walkway. Shot loose it rolls off down the floor: away from
    the players on gentler levels, back at them on the hardest."""
    side = _entry_side(cell, prev)
    if side is None or cell.height < 5:
        return False
    options = [x for x in _clear_columns(cell, 3)
               if all(b.empty(c, y) and (c, y) not in b.taken for c in range(x, x + 3) for y in range(cell.y0, cell.y0 + 3))
               and all(b.solid(c, cell.floor) for c in range(x, x + 3))]
    if not options:
        return False
    x = b.rng.choice(options) + 1
    away = 2 if side == 'L' else 3
    variation = away if d < 4 or b.rng.random() < 0.5 else 5 - away
    b.add(x, cell.y0 + 1, 'Trap', variation,
          reserve=tuple((dx, dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)))
    return True


def fire_jets(b, lat, cell, d, prev=None, nxt=None):
    """Oil-fire jets under the ceiling: a second of flame every five. Wait for it, then run."""
    if b.pal.theme != 'Desert' or not 5 <= cell.height <= 7 or cell.width < 8:
        return False
    xs = [x for x in range(cell.x0 + 2, cell.x1 - 1, 3)
          if x not in cell.shafts and b.empty(x, cell.y1) and (x, cell.y1) not in b.taken
          and b.solid(x, cell.y1 + 1) and all(b.empty(x, y) for y in range(cell.y0, cell.y1))]
    if len(xs) < 2:
        return False
    for x in xs[:2 + int(d >= 3.5)]:
        b.add(x, cell.y1, 'Trap', 10)
    return True


def mines(b, lat, cell, d, prev=None, nxt=None):
    """A mined floor: each sign hides one mine somewhere within two blocks of it."""
    rng = b.rng
    spots = [x for x in range(cell.x0 + 2, cell.x1 - 1)
             if x not in cell.reserved and x not in cell.shafts and _floor_free(b, cell, x, 2)
             and b.fg[x][cell.floor] not in ('Barrel', 'PropaneBarrel', 'FallingBlock') + tuple(b.pal.bridge.split())]
    rng.shuffle(spots)
    placed = []
    for x in spots:
        if len(placed) >= 2 + int(d >= 3):
            break
        if all(abs(x - p) >= 5 for p in placed):
            b.add(x, cell.y0, 'Trap', 1)
            placed.append(x)
    return bool(placed)


def tentacles(b, lat, cell, d, prev=None, nxt=None):
    """Spikes that lance out of the cave floor at anything crossing them, a quarter second after they stir."""
    rng = b.rng
    if cell.kind != CAVE or d < 2:
        return False
    spots = [x for x in range(cell.x0 + 2, cell.x1 - 1)
             if x not in cell.reserved and x not in cell.shafts and _floor_free(b, cell, x, 3)]
    rng.shuffle(spots)
    placed = []
    for x in spots:
        if len(placed) >= 2 + int(d >= 3.5):
            break
        if all(abs(x - p) >= 3 for p in placed):
            b.add(x, cell.y0, 'TrapAlien', 0)
            placed.append(x)
    return bool(placed)


def powder(b, lat, cell, d, prev=None, nxt=None):
    """A store of explosives: crates that cook off in all directions, barrels, a propane tank to knock over."""
    rng = b.rng
    crate = EXPLOSIVE_CRATE.get(b.pal.theme)
    spots = [x for x in range(cell.x0 + 1, cell.x1)
             if x not in cell.reserved and x not in cell.shafts and _floor_free(b, cell, x, 2)]
    if len(spots) < 4:
        return False
    rng.shuffle(spots)
    placed = 0
    for x in spots[:3 + int(d)]:
        if not _floor_free(b, cell, x, 2):
            continue
        r = rng.random()
        if crate is not None and r < 0.35 and x + 1 in spots and _floor_free(b, cell, x + 1):
            b.add(x, cell.y0, 'Crate', crate, reserve=((0, 0), (1, 0)))
        elif r < 0.5:
            b.fg[x][cell.y0] = 'PropaneBarrel'
            b.taken.update(((x, cell.y0), (x, cell.y0 + 1)))
        else:
            b.fg[x][cell.y0] = 'Barrel'
            b.taken.add((x, cell.y0))
        placed += 1
    return placed >= 2


# ---- open ground ------------------------------------------------------------

def shelling(b, x0, x1, y, d):
    """Artillery ranging in on an open stretch: the first shells fall short, then they walk forward."""
    rng = b.rng
    if x1 - x0 < 10:
        return False
    count = 3 + int(d * 0.7)
    targets = sorted(rng.sample(range(x0 + 2, x1 - 1), min(count, x1 - x0 - 3)))
    if not _safe(b, [(x, y) for x in targets], 7):
        return False
    b.trigger(x0 + 1, y, x0 + 2, y + 3, [Bombardment(x, y, 0.5 * k + rng.random() * 0.3) for k, x in enumerate(targets)])
    return True


def paradrop(b, x0, x1, y, d):
    """A stick of paratroopers over an open stretch."""
    rng = b.rng
    if x1 - x0 < 8:
        return False
    mid = (x0 + x1) // 2
    top = min(b.h - 2, y + 12)
    if any(b.solid(mid + o, yy) for o in (-2, 0, 2) for yy in range(y + 1, top + 1)):
        return False
    count = 3 + int(d * 0.6)
    b.trigger(mid - 1, y, mid, y + 3,
              [SpawnMooks(mid, top, count, rng.choice((0, 1, 2)) if d >= 2 else 0, True, min(10, x1 - x0 - 2), 0.2)])
    return True


def ground_pit(b, x0, x1, y, d):
    """A covered spike pit dug into open ground. ``y`` is the row the players walk in."""
    rng = b.rng
    width = rng.randint(3, 5)
    floor = y - 1
    options = [x for x in range(x0 + 2, x1 - width - 1)
               if all(b.solid(c, floor) and b.empty(c, y) and (c, y) not in b.taken
                      and all(b.solid(c, yy) and (c, yy) not in b.protected for yy in range(floor - 6, floor))
                      for c in range(x - 1, x + width + 1))]
    options = [x for x in options if _safe(b, [(c, floor) for c in range(x, x + width)])]
    if not options or floor < 8:
        return False
    xa = rng.choice(options)
    _dig_pit(b, xa, xa + width - 1, floor, 4, max(0.1, 0.75 - 0.1 * d))
    return True


def alarm_post(b, x0, x1, y, d):
    """An alarm tower with scouts to run for it: once it is going, paratroopers keep coming until
    the ground under the tower is destroyed."""
    rng = b.rng
    if x1 - x0 < 10 or d < 2 or 'alarm' in b.flags:
        return False
    xs = [x for x in range(x0 + 3, x1 - 2) if b.headroom(x, y, 16) >= 16 and b.empty(x, y) and (x, y) not in b.taken]
    if not xs:
        return False
    x = rng.choice(xs)
    b.add(x, y, 'Alarm', 1, reserve=((0, 0), (0, 1), (0, 2)))
    scouts = [c for c in range(x0 + 1, x1) if abs(c - x) >= 2 and b.standable(c, y, 2)]
    rng.shuffle(scouts)
    for c in scouts[:2]:
        b.add(c, y, 'Mook', 4)
    b.flags.add('alarm')
    return True


def blade(b, x0, x1, y, d):
    """A saw blade set in the path out in the open: jump it, or shoot it loose and let it roll."""
    rng = b.rng
    xs = [x for x in range(x0 + 2, x1 - 1)
          if all(b.empty(c, yy) and (c, yy) not in b.taken for c in (x - 1, x, x + 1) for yy in (y, y + 1, y + 2))
          and all(b.solid(c, y - 1) for c in (x - 1, x, x + 1))]
    if not xs:
        return False
    x = rng.choice(xs)
    variation = 3 if d >= 4 and rng.random() < 0.5 else 2  # rolls on ahead, or back at whoever shot it
    b.add(x, y + 1, 'Trap', variation, reserve=tuple((dx, dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)))
    return True


# ---- bridges ----------------------------------------------------------------

def bridges(b):
    """Spans worth rigging: (x0, x1, y) for every run of five or more planks that is anchored at both
    ends, can be walked, and has a real drop under it."""
    out = []
    for y in range(4, b.h - 4):
        x = 1
        while x < b.w - 1:
            if b.fg[x][y] not in BRIDGES:
                x += 1
                continue
            end = x
            while end + 1 < b.w - 1 and b.fg[end + 1][y] in BRIDGES:
                end += 1
            if (end - x >= 4 and b.solid(x - 1, y) and b.solid(end + 1, y)
                    and all(b.headroom(c, y + 1, 3) >= 3 for c in range(x, end + 1))
                    and all(b.empty(c, yy) for c in range(x + 1, end) for yy in range(y - 3, y))):
                out.append((x, end, y))
            x = end + 1
    return out


def _share(d, base, slope, cap, top):
    """Part of the candidate spots to rig: ``base + slope * d`` up to ``cap``, which held up to the
    original top difficulty; past it the cap rises towards ``top``."""
    return min(cap, base + slope * d) + (top - cap) * themes.beyond(d)


def rig_bridges(b, d, share=None):
    """Rig a share of the bridges to give way under whoever reaches the middle. Returns how many.

    Most unravel outwards from the middle, a little slower than a bro runs: keep moving and you make
    it. On harder levels some drop the whole span at once.
    """
    rng = b.rng
    share = _share(d, 0.25, 0.1, 0.75, 0.9) if share is None else share
    count = 0
    for x0, x1, y in bridges(b):
        if rng.random() > share:
            continue
        planks = list(range(x0, x1 + 1))
        if not _safe(b, [(x, y) for x in planks], 6):
            continue
        if any(t.y0 <= y + 3 and t.y1 >= y + 1 and t.x0 <= x1 + 2 and t.x1 >= x0 - 2 for t in b.level.triggers):
            continue  # this stretch is rigged already
        mid = (x0 + x1) // 2
        if d >= 3 and rng.random() < 0.1 * d:
            actions = [Collapse(x, y, 0.3 + 0.02 * k) for k, x in enumerate(planks)]
        else:
            pace = max(0.12, 0.2 - 0.015 * d) - 0.04 * themes.beyond(d)
            actions = [Collapse(x, y, 0.3 + pace * abs(x - mid)) for x in planks[1:-1]]
        b.trigger(mid, y + 1, mid + 1, y + 3, actions)
        for x in planks:
            b.taken.add((x, y + 1))  # nothing gets stood on a span that is going to fall
        b.no_flag.append((x0 - 3, x1 + 3))
        count += 1
    return count


# (function, weight, cell kinds it suits)
INDOOR = [(pit, 3.0, (ROOM, CAVE)), (deadfall, 2.5, (ROOM, CAVE)), (rockfall, 2.0, (CAVE,)),
          (chase, 1.5, (ROOM,)), (ambush, 2.5, (ROOM, CAVE)), (cannon, 3.0, (ROOM, CAVE)),
          (turret, 2.0, (ROOM,)), (saw, 2.5, (ROOM, CAVE)), (fire_jets, 3.0, (ROOM, CAVE)),
          (mines, 1.5, (ROOM, CAVE)), (tentacles, 2.0, (CAVE,)), (powder, 1.5, (ROOM,))]
OUTDOOR = [(shelling, 2.0), (paradrop, 3.0), (ground_pit, 2.5), (alarm_post, 1.5), (blade, 1.5)]


def _ranked(rng, options):
    """Options in a weighted random order."""
    return [o for _, o in sorted(((rng.random() ** (1.0 / o[1]), o) for o in options), key=lambda p: -p[0])]


def rig_route(b, lat, route, d, skip=2):
    """Rig a share of the route's cells, never the same trap twice running. Returns how many were rigged."""
    rng = b.rng
    share = _share(d, 0.2, 0.08, 0.65, 0.85)  # tried on about four cells in ten at difficulty 3; not every try fits
    last = None
    count = 0
    for k in range(skip, len(route) - 1):
        cell = route[k]
        if cell.role is not None or rng.random() > share:
            continue
        if cell.kind == YARD:
            if cell.j > 1:
                for fn, _ in _ranked(rng, OUTDOOR[:2]):
                    if fn(b, cell.x0, cell.x1, cell.y0, d):
                        cell.role = 'trap'
                        count += 1
                        break
            continue
        options = [o for o in INDOOR + extras.TRAPS if cell.kind in o[2] and o[0] is not last]
        for fn, _, _ in _ranked(rng, options):
            if fn(b, lat, cell, d, route[k - 1], route[k + 1]):
                cell.role = 'trap'
                last = fn
                count += 1
                break
    return count


SPACES = {'room': ROOM, 'passage': CAVE, 'tunnel': CAVE}


def rig_rooms(b, d, share=None):
    """Rig a share of the rooms that structures registered with the builder. Returns how many."""
    rng = b.rng
    share = _share(d, 0.2, 0.09, 0.7, 0.9) if share is None else share
    last = None
    count = 0
    for room in sorted(b.rooms, key=lambda r: (r.x0, r.y0)):
        if room.kind not in SPACES or room.width < 6 or rng.random() > share:
            continue
        if b.is_quiet(room.x0) or b.is_quiet(room.x1):
            continue
        cell = Space(b, room, SPACES[room.kind])
        for fn, _, _ in _ranked(rng, [o for o in INDOOR + extras.TRAPS if cell.kind in o[2] and o[0] is not last]):
            if fn(b, None, cell, d):
                b.no_flag.append((room.x0 - 2, room.x1 + 2))
                last = fn
                count += 1
                break
    return count


def rig_outdoor(b, d, x_from, x_to, share=None):
    """Rig a share of the level stretches of open ground between two columns. Returns how many."""
    from . import populate
    rng = b.rng
    share = _share(d, 0.15, 0.07, 0.6, 0.8) if share is None else share
    cells = populate.outdoor_cells(b)
    count = 0
    x = x_from
    while x < x_to:
        y = cells.get(x)
        if y is None or b.is_quiet(x):
            x += 1
            continue
        end = x
        while end + 1 < x_to and cells.get(end + 1) == y and not b.is_quiet(end + 1):
            end += 1
        lo = x
        while end - lo >= 6:  # a long stretch is rigged piece by piece
            hi = end if end - lo <= 18 else lo + rng.randint(9, 14)
            if rng.random() < share:
                for fn, _ in _ranked(rng, OUTDOOR):
                    if fn(b, lo, hi, y, d):
                        b.no_flag.append((lo - 3, hi + 3))  # one trap per piece, and no flag on top of it
                        count += 1
                        break
            lo = hi + 1
        x = end + 1
    return count
