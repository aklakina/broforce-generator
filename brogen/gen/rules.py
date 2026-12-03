"""What the game needs from a level to start and finish it properly, and a checker for it.

These mirror the game's own logic: where it sets the players down, and what makes a flag the
final one that calls the extraction helicopter.
"""
from ..level import EMPTY

UNITS = ('Mook', 'Alien', 'HellEnemy', 'Cage', 'CheckPoint', 'PureEvil', 'Vehicle', 'AmmoCrate', 'Crate')


def start_row(level):
    """The row of the block the game treats as the players' starting ground, or None.

    The game scans column 0 from the top; after at least one empty cell, the first block it meets
    is the ground the players are set down on (at column 5).
    """
    seen_air = False
    column = level.fg[0]
    for y in range(level.height - 1, -1, -1):
        if column[y] == EMPTY:
            seen_air = True
        elif seen_air:
            return y
    return None


def walk(level):
    """Raise ValueError unless every flag can be walked to from the start and a prisoner can be freed."""
    from . import reach
    seen = reach.flood(level, reach.start_cell(level))
    for d in level.doodads:
        if d.type == 'CheckPoint' and not any((d.x + o, d.y) in seen for o in (-1, 0, 1)):
            raise ValueError('no way to walk to the flag at (%d, %d)' % (d.x, d.y))
    cages = [d for d in level.doodads if d.type == 'Cage']
    if cages and not any((d.x + o, d.y + p) in seen for d in cages for o in (-2, -1, 0, 1, 2) for p in (0, 1)):
        raise ValueError('no prisoner can be reached')


def check(b, start_floor=None):
    """Raise ValueError if the level would not start or end properly.

    ``start_floor`` is the floor row of an enclosed start chamber; leave it out for a start in the open.
    """
    lv = b.level
    row = start_row(lv)
    if start_floor is None:
        if row != b.surface[0]:
            raise ValueError('the game would not set the players down on the landing zone')
        for x in range(9):
            if b.surface[x] != row or b.fg[x][row] == EMPTY or b.headroom(x, row + 1, 10) < 10:
                raise ValueError('landing zone is not flat open ground at column %d' % x)
    else:
        if row != start_floor:
            raise ValueError('the game would set the players down on row %s, not in the start chamber' % row)
        for x in range(9):
            if b.fg[x][row] == EMPTY or b.headroom(x, row + 1, 3) < 3:
                raise ValueError('start chamber is not clear at column %d' % x)
        if not any(d.type == 'SpawnPoint' for d in lv.doodads):
            raise ValueError('an enclosed start needs a spawn point')
    bosses = [d for d in lv.doodads if d.type == 'PureEvil']
    flags = [d for d in lv.doodads if d.type == 'CheckPoint']
    if len(bosses) != 1:
        raise ValueError('expected exactly one boss, found %d' % len(bosses))
    boss = bosses[0]
    near = [f for f in flags if abs(f.x - boss.x) + abs(f.y - boss.y) < 4]
    if len(near) != 1:
        raise ValueError('expected exactly one flag next to the boss, found %d' % len(near))
    final = near[0]
    if not b.solid(final.x, final.y - 1) or not b.solid(boss.x, boss.y - 1):
        raise ValueError('boss or final flag is not standing on ground')
    if lv.settings['theme'] != 'Hell' or start_floor is None:
        # outside Hell the level ends with a helicopter, which needs open sky over the flag
        if b.headroom(final.x, final.y, 12) < 12:
            raise ValueError('no open sky above the final flag for the extraction helicopter')
    if any('Steel' in col for col in lv.fg):
        raise ValueError('level contains indestructible blocks')
    for dd in lv.doodads:
        if dd.type in UNITS and not b.inside(dd.x, dd.y):
            raise ValueError('%r is outside the map' % dd)
    lv.validate()
    walk(lv)
