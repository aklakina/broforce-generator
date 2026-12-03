"""Can the level be walked? A flood fill over the cells a bro can get to.

The movement model is the game's own numbers, rounded down:

  * a bro fits anywhere one cell is open (the game ducks it into single-cell gaps by itself);
  * a jump from footing rises three cells at most and carries four cells across a gap on the level,
    less the higher it has to go;
  * any solid face beside the body can be climbed, and so can a ladder, which makes a new place to
    jump from; an overhang stops a climb;
  * anything not held up falls, drifting a cell sideways per cell dropped;
  * standing on a floor, a bro shoots one block out of its way on its own level (a crate-sized bit
    of rubble or furniture), but never digs further, nor up or down.

Doors, crates and enemies are ignored: they open or break. Triggers are ignored too, so this is the
level as built, before any trap has gone off.
"""
from collections import deque

from .builder import LADDERS, PASSABLE

REACH = {0: 4, 1: 3, 2: 2, 3: 1}  # cells of rise in a jump -> cells it can still carry sideways
DIG = 1  # blocks in a row a bro on a floor shoots out of its way


def flood(level, start, forbidden=frozenset()):
    """The set of (x, y) feet positions reachable from ``start``. ``forbidden`` cells are open but
    deadly (a saw blade's reach): they cannot be entered and give nothing to hold on to."""
    fg, w, h = level.fg, level.width, level.height

    def free(x, y):
        return 0 <= x < w and 0 <= y < h and fg[x][y] in PASSABLE and (x, y) not in forbidden

    def block(x, y):
        return 0 <= x < w and 0 <= y < h and fg[x][y] not in PASSABLE

    def held(x, y):
        return (block(x, y - 1) or fg[x][y] in LADDERS or (y > 0 and fg[x][y - 1] in LADDERS)
                or block(x - 1, y) or block(x + 1, y))

    seen = {start}
    queue = deque([start])

    def visit(x, y):
        if (x, y) not in seen:
            seen.add((x, y))
            queue.append((x, y))

    while queue:
        x, y = queue.popleft()
        if free(x, y - 1):
            visit(x, y - 1)
        if not held(x, y):  # falling
            for dx in (-1, 1):
                if free(x + dx, y - 1):
                    visit(x + dx, y - 1)
            continue
        if block(x, y - 1):  # on a floor: shoot through what is in the way on this level
            for dx in (-1, 1):
                for far in range(2, DIG + 2):
                    if free(x + dx * far, y):
                        visit(x + dx * far, y)
                        break
        for rise in range(4):
            if rise and not free(x, y + rise):
                break
            if rise:
                visit(x, y + rise)
            for dx in (-1, 1):
                for run in range(1, REACH[rise] + 1):
                    if not free(x + dx * run, y + rise):
                        break
                    visit(x + dx * run, y + rise)
    return seen


SAW_RANGE = 14  # blocks a shot is counted on to carry to a saw blade


def saw_boxes(level):
    """The 3x3 reach of every saw blade: [set of cells]."""
    return [{(d.x + dx, d.y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)}
            for d in level.doodads if d.type == 'Trap' and d.variation in (2, 3)]


def walk(level, start):
    """Cells reachable from ``start`` with the saw blades taken into account.

    A blade kills on touch and cannot be jumped from its own floor, so its reach is closed. Bros
    shoot sideways: once somewhere level with the blade and in clear line of it can be reached,
    the blade can be shot loose and its reach opens. A blade nobody can get level with (at the
    head of a ladder, say) stays closed for good."""
    fg, w = level.fg, level.width
    boxes = saw_boxes(level)
    while True:
        closed = frozenset(c for box in boxes for c in box)
        seen = flood(level, start, closed)
        if not boxes:
            return seen
        left = []
        for box in boxes:
            xs = [x for x, _ in box]
            shot = False
            for y in {y for _, y in box}:
                for edge, step in ((min(xs), -1), (max(xs), 1)):
                    x = edge + step
                    while 0 <= x < w and abs(x - edge) <= SAW_RANGE and fg[x][y] in PASSABLE:
                        if (x, y) in seen:
                            shot = True
                            break
                        x += step
            if not shot:
                left.append(box)
        if len(left) == len(boxes):
            return seen
        boxes = left


def start_cell(level):
    """Where the players' feet first touch: at the spawn point if the level has one, else where the
    game sets them down in column 5."""
    from . import rules
    for d in level.doodads:
        if d.type == 'SpawnPoint':
            return d.x, d.y
    return 5, rules.start_row(level) + 1


def unreachable(level):
    """Checkpoints (the final flag among them) that cannot be walked to from the start: [(x, y)]."""
    seen = walk(level, start_cell(level))
    return [(d.x, d.y) for d in level.doodads if d.type == 'CheckPoint'
            and not any((d.x + o, d.y) in seen for o in (-1, 0, 1))]
