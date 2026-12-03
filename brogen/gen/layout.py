"""Level assembly: plan the route as a run of segments, build each one, then populate and decorate.

A level reads left to right. The first columns are a flat landing zone (the game drops the players
at column 5), the last columns are the arena with the boss and the final flag, and everything in
between is a sequence of terrain and structure segments chosen for the theme and difficulty.
"""
from ..level import EMPTY
from . import decorate, populate, rules, structures, terrain, themes, traps
from .builder import Builder

START_W = 16
END_W = 24
HEIGHT = 64

# kind: (weight, minimum width, maximum width, difficulty at which it starts to appear)
SEGMENTS = {
    'plains': (4.0, 14, 26, 0.0),
    'hills': (3.0, 16, 30, 0.0),
    'bunker': (3.0, 16, 28, 0.0),
    'tower': (1.6, 11, 14, 0.0),
    'chasm': (2.0, 12, 18, 0.0),
    'camp': (2.0, 14, 20, 0.0),
    'cliff': (1.5, 10, 14, 0.0),
    'village': (1.2, 18, 26, 0.0),
    'keep': (1.0, 13, 16, 1.5),
    'mountain': (1.3, 34, 52, 0.0),
    'fortress': (1.0, 32, 42, 2.5),
}
BUILT = frozenset(['bunker', 'tower', 'camp', 'village', 'fortress', 'keep'])
RUGGED = frozenset(['hills', 'cliff', 'chasm', 'mountain'])
OPEN = frozenset(['plains', 'hills'])


def plan(b, d, style):
    """Split the columns between the landing zone and the arena into (kind, x0, x1) segments.

    ``style`` skews the mix: 'rugged' favours landforms, 'built' favours structures.
    """
    rng = b.rng
    limit = b.w - END_W
    x, prev, out = START_W, None, []

    def weight(kind, w):
        return w * (style['rugged'] if kind in RUGGED else style['built'] if kind in BUILT else 1.0)

    while x < limit:
        room = limit - x
        options = [(k, weight(k, w)) for k, (w, lo, hi, start) in SEGMENTS.items()
                   if lo <= room and d >= start and k != prev and not (k in BUILT and prev in BUILT)
                   and (k != 'village' or b.pal.hut)]
        if room < 14 or not options:
            kind, width = 'plains', room
        else:
            kind = b.pal.pick(options)
            _, lo, hi, _ = SEGMENTS[kind]
            width = rng.randint(lo, min(hi, room))
        out.append((kind, x, x + width - 1))
        x += width
        prev = kind
    # every level gets at least one building to storm
    if not any(k in ('bunker', 'fortress') for k, _, _ in out):
        wide = [i for i, (k, x0, x1) in enumerate(out) if k in OPEN and x1 - x0 + 1 >= 16
                and not (i and out[i - 1][0] in BUILT) and not (i + 1 < len(out) and out[i + 1][0] in BUILT)]
        if wide:
            i = rng.choice(wide)
            out[i] = ('bunker', out[i][1], out[i][2])
    return out


def _plains(b, x0, x1, y, d):
    return terrain.rolling(b, x0, x1, y, step=0.12, max_step=1, min_run=4)


def _hills(b, x0, x1, y, d):
    rng = b.rng
    r = rng.random()
    height = rng.randint(3, 6)
    if r < 0.3 and y + height <= b.h - 30:
        return terrain.mound(b, x0, x1, y, height)
    if r < 0.6 and y - height >= 7:
        return terrain.mound(b, x0, x1, y, -height)
    return terrain.rolling(b, x0, x1, y, step=0.34, max_step=2, min_run=2, drift=rng.uniform(-0.3, 0.3))


def _mountain(b, x0, x1, y, d):
    """A steep rise with a passage through its base: fight through it, or climb over the top."""
    rng = b.rng
    rise = min(rng.randint(9, 14), b.h - 16 - y)
    slope = rng.randint(4, 7)
    for x in range(x0, x1 + 1):
        if x < x0 + slope:
            h = rise * (x - x0 + 1) / slope
        elif x > x1 - slope:
            h = rise * (x1 - x + 1) / slope
        else:
            h = rise + rng.choice((0, 0, 0, 1, -1))
        terrain.lay(b, x, y + round(h))
    structures.passage(b, x0, x1, y)
    return y


def _keep(b, x0, x1, y, d):
    """A narrow tower block, three or four storeys of close-quarters fighting."""
    rng = b.rng
    terrain.flat(b, x0, x1, y)
    width = rng.randint(9, min(11, x1 - x0 - 1))
    left = x0 + 1 + rng.randint(0, x1 - x0 - 1 - width)
    structures.bunker(b, left, left + width - 1, y, storeys=rng.randint(3, 4))
    return y


def _bunker(b, x0, x1, y, d):
    terrain.flat(b, x0, x1, y)
    width = min(x1 - x0 - 3, 24)
    left = x0 + 1 + b.rng.randint(0, x1 - x0 - 2 - width)
    structures.bunker(b, left, left + width - 1, y)
    return y


def _fortress(b, x0, x1, y, d):
    terrain.flat(b, x0, x1, y)
    structures.tower(b, x0 + 2, y)
    structures.sandbags(b, x0 + 9, y, 2)
    structures.bunker(b, x0 + 12, min(x1 - 2, x0 + 38), y, storeys=3)
    return y


def _tower(b, x0, x1, y, d):
    terrain.flat(b, x0, x1, y)
    structures.tower(b, b.rng.randint(x0 + 2, x1 - 6), y)
    return y


def _chasm(b, x0, x1, y, d):
    terrain.flat(b, x0, x0 + 1, y)
    structures.chasm(b, x0 + 2, x1 - 2, y)
    terrain.flat(b, x1 - 1, x1, y)
    return y


def _camp(b, x0, x1, y, d):
    rng = b.rng
    terrain.flat(b, x0, x1, y)
    structures.sandbags(b, x0 + 2, y, rng.randint(2, 3))
    x = x0 + 7
    while x < x1 - 4:
        n = rng.randint(1, 3)
        structures.pile(b, x, y, n)
        x += n + rng.randint(3, 5)
    if rng.random() < 0.5:
        structures.sandbags(b, x1 - 3, y, 2)
    return y


def _cliff(b, x0, x1, y, d):
    rng = b.rng
    mid = (x0 + x1) // 2
    rise = rng.randint(4, 7)
    lo, hi = 6, b.h - 30
    up = y + rise <= hi and (y - rise < lo or rng.random() < 0.5)
    y2 = y + rise if up else y - rise
    terrain.flat(b, x0, mid - 1, y)
    terrain.flat(b, mid, x1, y2)
    if rng.random() < 0.6:  # a ladder against the face, on the low side
        if up:
            structures.ladder(b, mid - 1, y + 1, y2)
        else:
            structures.ladder(b, mid, y2 + 1, y)
    return y2


def _village(b, x0, x1, y, d):
    rng = b.rng
    terrain.flat(b, x0, x1, y)
    x = x0 + 2
    while True:
        w = rng.randint(5, 7)
        if x + w > x1 - 1:
            break
        structures.hut(b, x, x + w - 1, y)
        x += w + rng.randint(3, 5)
    return y


FEATURES = {'plains': _plains, 'hills': _hills, 'bunker': _bunker, 'fortress': _fortress, 'tower': _tower,
            'chasm': _chasm, 'camp': _camp, 'cliff': _cliff, 'village': _village, 'keep': _keep,
            'mountain': _mountain}


def _cap(b):
    """Pave level stretches of open ground (streets) where the theme has a surface block."""
    cap = b.pal.cap
    if not cap:
        return
    for x in range(1, b.w - 1):
        s = b.surface[x]
        if (b.fg[x][s] == b.pal.ground and b.fg[x][s + 1] == EMPTY and (x, s) not in b.protected
                and b.surface[x - 1] == s == b.surface[x + 1]):
            b.fg[x][s] = cap


def build_level(rng, theme, difficulty, width, title=''):
    """Generate one level. ``difficulty`` runs from 1 (gentle) through 6 (brutal) to 11 (merciless)."""
    pal = themes.make_palette(rng, theme)
    b = Builder(width, HEIGHT, rng, pal)
    d = difficulty
    # each level leans its own way: wild or built-up, solid or riddled with caves
    style = dict(rugged=rng.uniform(0.6, 1.6), built=rng.uniform(0.6, 1.6), caves=rng.uniform(0.4, 2.0))
    themes.maybe_mutate(rng, pal, d)
    y = rng.randint(14, 22)
    terrain.flat(b, 0, START_W - 1, y)
    b.quiet.append((0, START_W + 9))
    segments = plan(b, d, style)
    for kind, x0, x1 in segments:
        y = FEATURES[kind](b, x0, x1, y, d)
    arena = width - END_W
    terrain.flat(b, arena, width - 1, y)
    for kind, x0, x1 in segments:
        if kind in OPEN and x1 - x0 >= 16 and rng.random() < 0.3 * style['caves']:
            structures.tunnel(b, x0 + 1, x1 - 1)
    terrain.veins(b)
    pockets = terrain.caves(b, round(width / 50 * style['caves']), START_W + 6, arena - 4)
    _cap(b)

    flag = populate.place_ending(b, arena, width - 1, d)
    populate.place_checkpoints(b, START_W, arena)
    populate.place_cages(b, d, START_W + 10, arena)
    quiet = list(b.quiet)
    traps.rig_outdoor(b, d, START_W + 12, arena - 4, share=min(0.9, 0.4 + 0.1 * d))
    traps.rig_bridges(b, d, share=min(0.9, 0.4 + 0.1 * d))
    traps.rig_rooms(b, d)
    b.quiet = quiet  # rigged stretches still get their garrison
    populate.fill_rooms(b, d)
    populate.fill_caves(b, pockets, d)
    populate.place_encounters(b, d, START_W + 10, arena - 2)
    populate.place_pickups(b, d, START_W, arena)
    populate.place_hazards(b, d)
    decorate.parallax(b)
    decorate.scenery(b, flag - 1)

    lv = b.level
    themes.apply_mood(lv, pal, theme, title)
    themes.apply_difficulty(lv, d)
    lv.set('heroSpawnMode', rng.choice(('Helicopter', 'Truck')))
    rules.check(b)
    return lv
