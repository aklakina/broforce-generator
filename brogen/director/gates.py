"""The gates a description has to pass before it is kept.

A description is built in a set of test rooms (different sizes, room and cave, entered from either
side, with and without a way out at the far end) and judged there:

  buildable   it fits several of the rooms and never contradicts itself
  walkable    the room can be crossed before the trap goes off, and again afterwards
  teeth       a player who just walks in is hurt, stopped or ambushed (a trap that does nothing is dropped)
  fair        a player can live through it: on reflexes, or - if something visible gives it away -
              by knowing it is there
  new         it is not a near copy of a piece already in the library

A trap is judged for one of three difficulties (``tier``, see ``library.DIFFICULTIES``):

  1 easy      fair, and beaten on reflexes alone in every room: whoever walks in blind can still get away
  2 hard      fair, but not beaten on reflexes alone everywhere: only reading the warning always works
  3 deadly    no reflex or survival requirement at all; it must kill whoever walks in, and reflexes
              alone must not be enough everywhere

``judge`` returns a Report; ``Report.text()`` is what the model is shown when it has to try again.
"""
import random

from ..level import EMPTY
from ..gen import themes, traps
from ..gen.builder import Builder, Room
from ..gen.lattice import CAVE, ROOM
from . import interp, language, sim, survive

# (width, height, kind, entered from, far end open). The first eight are the sizes most rooms in real
# levels have (9-14 wide, 6-8 high); the rest are the widest real rooms and beyond, and the heights a
# piece may ask for that real levels rarely build, so a piece is not tuned to small rooms only.
ROOMS = [(12, 6, ROOM, 'L', True), (16, 8, ROOM, 'R', True), (9, 5, ROOM, 'L', True), (14, 7, CAVE, 'L', True),
         (10, 5, CAVE, 'R', True), (13, 6, ROOM, 'L', False), (15, 7, ROOM, 'R', False), (12, 6, CAVE, 'R', False),
         (18, 8, ROOM, 'L', True), (20, 9, ROOM, 'R', True), (22, 8, ROOM, 'L', False), (24, 10, ROOM, 'R', True),
         (18, 9, CAVE, 'R', True), (21, 8, CAVE, 'L', True), (17, 10, CAVE, 'L', False), (24, 9, CAVE, 'R', False)]
WIDTHS = (min(r[0] for r in ROOMS), max(r[0] for r in ROOMS))
HEIGHTS = (min(r[1] for r in ROOMS), max(r[1] for r in ROOMS))
PAD, DEPTH, HALL = 9, 12, 3


def test_room(width, height, kind, entry, far_open, theme='Jungle', seed=0):
    """A room on its own in solid ground with a hall leading in (and out). Returns (builder, cell, start)."""
    rng = random.Random('gate/%s' % seed)
    pal = themes.make_palette(rng, theme)
    b = Builder(width + 2 * PAD, height + DEPTH + 8, rng, pal)
    b.fill(0, 0, b.w - 1, b.h - 1, pal.ground)
    x0, y0 = PAD, DEPTH
    x1, y1 = x0 + width - 1, y0 + height - 1
    if kind == ROOM:
        wall, floor, backdrop = pal.buildings[0][0]
        b.fill(x0 - 1, y0 - 1, x1 + 1, y1 + 1, wall)
        b.fill(x0 - 1, y0 - 1, x1 + 1, y0 - 1, floor)
        b.back(x0 - 1, y0 - 1, x1 + 1, y1 + 1, backdrop)
    b.fill(x0, y0, x1, y1, EMPTY)
    b.protect(x0 - 1, y0 - 1, x1 + 1, y1 + 1)
    near, far = (x0 - 1, x1 + 1) if entry == 'L' else (x1 + 1, x0 - 1)
    step = -1 if entry == 'L' else 1
    for wall_x, open_ in ((near, True), (far, far_open)):
        if not open_:
            continue
        away = step if wall_x == near else -step
        xs = [wall_x + away * k for k in range(PAD - 2)]
        for x in xs:
            b.fill(x, y0, x, y0 + HALL - 1, EMPTY)
    cell = traps.Space(b, Room(x0, y0, x1, y1), kind)
    cell.ledges = []
    cell.reserved.update((x0, x0 + 1, x1, x1 - 1) if far_open else ((x0, x0 + 1) if entry == 'L' else (x1, x1 - 1)))
    return b, cell, (near + 3 * step, y0)


def labelled(world, cell, zone=None):
    """A picture of the room with its rows named down the left side."""
    rows = sim.picture(world, zone=zone).split('\n')
    out = []
    for i, row in enumerate(rows):
        y = world.y1 - i
        if cell.y0 - 6 <= y <= cell.y1 + 1:
            name = ('ceiling' if y == cell.y1 + 1 else 'top' if y == cell.y1 else 'stand' if y == cell.y0 else
                    'stand+%d' % (y - cell.y0) if y > cell.y0 else 'floor' if y == cell.y0 - 1 else 'floor-%d' % (cell.y0 - 1 - y))
            out.append('%-8s %s' % (name, row))
    return '\n'.join(out)


class RoomResult:
    def __init__(self, label):
        self.label = label
        self.fit = False
        self.reason = ''
        self.faults = []
        self.verdict = None
        self.picture = ''
        self.empty = ''


class Report:
    def __init__(self, spec):
        self.spec = spec
        self.faults = []     # reasons the description is refused
        self.notes = []      # things worth knowing that are not faults
        self.rooms = []
        self.grade = {}      # what was measured, kept with the piece

    @property
    def ok(self):
        return not self.faults

    def text(self):
        lines = ['REFUSED:' if self.faults else 'ACCEPTED.']
        lines += ['- ' + f for f in self.faults]
        lines += ['note: ' + n for n in self.notes]
        shown = next((r for r in self.rooms if r.faults and r.picture), None) or next((r for r in self.rooms if r.picture), None)
        if shown is None and self.rooms:
            shown = self.rooms[0]
            lines += ['', 'Nothing was built. This is test room "%s", empty (# solid, . open); the players walk in along '
                      'row "stand" from the %s:' % (shown.label, 'left' if ' L ' in ' %s ' % shown.label else 'right'),
                      shown.empty]
        elif shown is not None:
            lines += ['', 'Test room "%s" with the piece built in (# solid, . open, t trigger, = planks, B barrel,'
                      % shown.label, 'P propane, C crate, ^ spikes, S saw, m mine, H ladder; the players enter '
                      'from the %s):' % ('left' if ' L ' in ' %s ' % shown.label else 'right'), shown.picture]
            if shown.verdict is not None and shown.verdict.log:
                lines += ['', 'What happens after the trigger (seconds: event):']
                lines += ['  %.2f: %s' % (t, text) for t, text in sorted(shown.verdict.log)[:14]]
        return '\n'.join(lines)


def _label(width, height, kind, entry, far_open):
    return '%s %dx%d entered from %s %s' % (kind, width, height, entry, 'through' if far_open else 'dead end')


def _layout_faults(b, cell, start, far_open, p, before):
    """Judge a layout that has just been built into the room."""
    faults = []
    world = sim.World.window(b, cell)
    seen = survive.flood(world, [start])
    if far_open and not (survive._sides(seen, (cell.x0, cell.y0, cell.x1, cell.y1)) >= survive._sides(before, (cell.x0, cell.y0, cell.x1, cell.y1))):
        faults.append('the room can no longer be crossed from door to door')
    solid = [(x, y) for x, y, t in p.blocks if b.solid(x, y)]
    if len(solid) > 0.35 * cell.width * cell.height:
        faults.append('it fills %d of the room\'s %d cells; leave at least two thirds open' % (len(solid), cell.width * cell.height))
    stand = [(x, y + 1) for x, y in solid if y + 1 <= cell.y1 and b.fg[x][y + 1] == EMPTY
             and (y + 2 > cell.y1 or b.fg[x][y + 2] == EMPTY)]
    if len(stand) < 3:
        faults.append('it adds almost nothing to stand on (%d cells); a layout should make ledges, steps or cover' % len(stand))
    elif sum(1 for c in stand if c in seen) < 0.6 * len(stand):
        faults.append('most of what it adds cannot be reached: give the players a ladder, steps, or a ledge '
                      'no more than three rows above the last')
    floor_open = sum(1 for x in range(cell.x0, cell.x1 + 1) if b.fg[x][cell.y0] == EMPTY and b.fg[x][cell.y0 + 1] == EMPTY)
    if floor_open < 0.5 * cell.width:
        faults.append('it leaves less than half of the floor open to walk on')
    return faults


def judge(spec, others=(), difficulty=3.0, seed=0, tier=2):
    """Run a description through every gate. ``others`` are library pieces to compare it with,
    ``difficulty`` the level difficulty it is built at and ``tier`` the piece difficulty (1-3) it must meet."""
    from . import library
    report = Report(spec)
    try:
        spec = language.validate(spec)
    except language.SpecError as e:
        report.faults.append('not valid: %s' % e)
        return report
    report.spec = spec
    trap = spec['kind'] == 'trap'
    d = max(difficulty, spec['needs']['min_difficulty'], library.FLOOR[tier])
    for n, (width, height, kind, entry, far_open) in enumerate(ROOMS):
        res = RoomResult(_label(width, height, kind, entry, far_open))
        report.rooms.append(res)
        b, cell, start = test_room(width, height, kind, entry, far_open, seed='%s/%d' % (seed, n))
        direction = 1 if entry == 'L' else -1
        box = (cell.x0, cell.y0, cell.x1, cell.y1)
        if n == 0:
            res.empty = labelled(sim.World.window(b, cell), cell)
        try:
            p = interp.plan(spec, b, cell, d, entry, None, random.Random('plan/%s/%d' % (seed, n)), guard=False)
        except interp.NoFit as e:
            res.reason = e.reason
            if e.fault:
                res.faults.append(e.reason)
            continue
        res.fit = True
        before = survive.flood(sim.World.window(b, cell), [start])
        world = sim.World.window(b, cell, p)
        res.picture = labelled(world, cell, p.zone)
        if not trap:
            interp.apply(b, cell, p)
            res.picture = labelled(sim.World.window(b, cell), cell)
            res.faults += _layout_faults(b, cell, start, far_open, p, before)
            continue
        built = survive.flood(world, [start])
        if far_open and not survive._sides(built, box) >= survive._sides(before, box):
            res.faults.append('what it builds blocks the room before the trap has even gone off')
            continue
        v = res.verdict = survive.check(world, p.zone, p.actions, start, direction, box)
        if tier >= 3:
            pass  # deadly: nobody has to live through it
        elif not v.aware:
            res.faults.append('nobody can live through it, even knowing it is there: give more time (a bro runs '
                              'about 7 columns a second and a blast reaches 3.5), or leave somewhere to stand clear'
                              if v.wiped or not v.cut else
                              'a player who lives through it is shut in: no way on to the %s' % ', '.join(v.cut))
        elif tier == 1 and not v.blind:
            res.faults.append('it cannot be beaten on reflexes: an easy trap must let a player who walks in blind get '
                              'away once it goes off (about two columns of running later); give more time or more room')
        elif not v.fair(p.visible):
            res.faults.append('it cannot be beaten on reflexes and nothing visible gives it away: add "tell": "planks", '
                              'build something the players can see, or give more time')
        if not v.after:
            res.faults.append('after it has gone off the room cannot be crossed any more (way to the %s is cut); '
                              'leave a gap of at most four columns or a wall one block thick' % ', '.join(v.cut))

    fitted = [r for r in report.rooms if r.fit]
    hard = sorted({f for r in report.rooms if not r.fit for f in r.faults})
    if hard:
        report.faults += hard
    elif len(fitted) < 2:
        why = {}
        for r in report.rooms:
            if not r.fit and r.reason:
                why[r.reason] = why.get(r.reason, 0) + 1
        reasons = '; '.join('%s [%d rooms]' % kv for kv in sorted(why.items(), key=lambda kv: -kv[1])[:3])
        report.faults.append('it fits only %d of the %d test rooms (they are %d-%d wide and %d-%d high). Why not: %s'
                             % (len(fitted), len(ROOMS), WIDTHS[0], WIDTHS[1], HEIGHTS[0], HEIGHTS[1], reasons))
    for fault in sorted({f for r in fitted for f in r.faults}):
        bad = [r.label for r in fitted if fault in r.faults]
        report.faults.append('%s  [in %d of %d rooms, e.g. %s]' % (fault, len(bad), len(fitted), bad[0]))
    if trap and fitted and not hard:
        verdicts = [r.verdict for r in fitted if r.verdict is not None]
        toothless = [v for v in verdicts if not v.teeth]
        if verdicts and len(toothless) > 0.4 * len(verdicts):
            report.faults.append('it does nothing to a player who simply walks in (in %d of %d rooms): the danger '
                                 'must reach the path the players take, at the time they are on it'
                                 % (len(toothless), len(verdicts)))
        report.grade = {'rooms': len(fitted), 'reflex': sum(1 for v in verdicts if v.blind),
                        'kills': sum(1 for v in verdicts if v.naive == 'killed'),
                        'stops': sum(1 for v in verdicts if v.naive == 'stopped'),
                        'avoidable': sum(1 for v in verdicts if v.avoidable),
                        'enemies': max([v.enemies for v in verdicts] or [0])}
        if tier >= 2 and verdicts and all(v.blind for v in verdicts):
            report.faults.append('it is beaten on reflexes alone in every room, which makes it an easy trap: a %s one '
                                 'must catch out a player who only reacts once it goes off (less time, or danger '
                                 'from where they will run)%s' % (library.DIFFICULTIES[tier],
                                 '' if tier >= 3 else ', while one who reads the warning still gets through'))
        killed = sum(1 for v in verdicts if v.naive == 'killed')
        if tier >= 3 and verdicts and killed < 0.5 * len(verdicts):
            report.faults.append('a deadly trap must kill a player who simply walks in; it does in only %d of %d rooms'
                                 % (killed, len(verdicts)))
        if verdicts and all(v.avoidable for v in verdicts):
            report.notes.append('the trigger can be jumped or walked around in every room')
    elif fitted:
        report.grade = {'rooms': len(fitted)}
    if report.ok:
        twin = library.nearest(spec, others)
        if twin is not None and twin[1] >= library.TOO_CLOSE:
            report.faults.append('too close to "%s", which is already in the library (%.0f%% alike): change what it '
                                 'is built from or what happens, not just the numbers' % (twin[0]['name'], 100 * twin[1]))
    return report
