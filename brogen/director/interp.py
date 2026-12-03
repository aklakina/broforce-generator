"""Turn a description into a plan for one room, and a plan into blocks.

``plan`` only reads the level. It resolves every column and row reference against the room, picks a
place for the span, and checks each part against what is already there; if the piece does not fit
it raises ``NoFit`` and nothing has been touched. ``apply`` writes a plan into the level.
"""
from ..level import EMPTY
from ..triggers import Burn, Collapse, Explosion, SpawnBlock, SpawnMooks
from ..gen import traps
from ..gen.builder import LADDERS
from ..gen.lattice import EARTH, ROOM
from . import language

LETHAL = traps.LETHAL
FLOOR_OK = ('platform', 'crate', 'barrel', 'propane')  # what may stand in for a floor block
FLAMMABLE = ('Barrel', 'PropaneBarrel', 'Wood')
MAX_DIG = 5


class NoFit(Exception):
    """The piece cannot be built in this room. ``fault`` is True when no room could ever take it
    (the description contradicts itself), False when this room simply does not suit."""

    def __init__(self, reason, fault=False):
        super().__init__(reason)
        self.reason, self.fault = reason, fault


class Frame:
    """Resolves the language's column and row names for one room entered from one side."""

    def __init__(self, cell, entry, span=None):
        self.cell, self.entry = cell, entry
        self.dir = 1 if entry == 'L' else -1
        self.near = cell.x0 if entry == 'L' else cell.x1
        self.far = cell.x1 if entry == 'L' else cell.x0
        self.span = span  # (first, last) columns, first being the one the players reach first

    def col(self, ref):
        m = language.COL.match(ref)
        width = self.cell.width
        if m.group(2):
            if self.span is None:
                raise NoFit('%s used without a span' % ref, True)
            first, last = self.span
            n = abs(last - first)
            x = {'start': first, 'end': last, 'mid': first + self.dir * (n // 2)}[m.group(2)]
        elif m.group(3).endswith('%'):
            x = self.near + self.dir * int(round((width - 1) * int(m.group(3)[:-1]) / 100.0))
        else:
            x = {'entry': self.near, 'far': self.far, 'mid': self.near + self.dir * ((width - 1) // 2)}[m.group(3)]
        return x + self.dir * int(m.group(4) or 0)

    def row(self, ref):
        m = language.ROW.match(ref)
        c = self.cell
        return {'stand': c.y0, 'floor': c.y0 - 1, 'top': c.y1, 'ceiling': c.y1 + 1}[m.group(1)] + int(m.group(2) or 0)

    def cols(self, value, every=1):
        """Columns in the order the players reach them."""
        if value == 'span':
            if self.span is None:
                raise NoFit('"span" used without a span', True)
            a, b = self.span
        elif isinstance(value, list):
            a, b = self.col(value[0]), self.col(value[1])
        else:
            a = b = self.col(value)
        if (b - a) * self.dir < 0:
            a, b = b, a  # given far end first: taken as the same stretch
        return list(range(a, b + self.dir, self.dir))[::max(1, int(every))]

    def rows(self, value):
        refs = value if isinstance(value, list) else [value]
        ys = [self.row(r) for r in refs]
        return list(range(min(ys), max(ys) + 1))


class Plan:
    """Everything a piece will put into one room."""

    def __init__(self, spec, cell, frame):
        self.spec, self.cell, self.frame = spec, cell, frame
        self.digs = []      # (x, y)
        self.blocks = []    # (x, y, terrain)
        self.doodads = []   # (x, y, type, variation, reserve offsets)
        self.tell = []      # (x, y) floor cells that become planks
        self.zone = None    # trigger rectangle (x0, y0, x1, y1)
        self.actions = []   # triggers.Action
        self.enemies = 0
        self.overlay = {}   # (x, y) -> terrain after the build

    @property
    def visible(self):
        """True if a player looking at the room can see something is up."""
        y0 = self.cell.y0
        return bool(self.tell) or any(y >= y0 - 1 for _, y, _ in self.blocks) or any(y >= y0 for _, y, t, _, _ in self.doodads)

    def at(self, b, x, y):
        return self.overlay[(x, y)] if (x, y) in self.overlay else b.get(x, y)

    def solid(self, b, x, y):
        if (x, y) in self.overlay:
            return self.overlay[(x, y)] != EMPTY and self.overlay[(x, y)] not in LADDERS
        return b.solid(x, y)


def _terrain(b, cell, what):
    pal = b.pal
    styled = cell.kind == ROOM and cell.style
    return {'wall': cell.style[0] if styled else pal.rock, 'slab': cell.style[1] if styled else pal.rock,
            'platform': pal.platform, 'ladder': pal.ladder, 'crate': 'Wood', 'sandbag': pal.cover,
            'barrel': 'Barrel', 'propane': 'PropaneBarrel'}[what]


def _spans(spec, cell, frame, rng):
    """Candidate spans in a random order: (first, last) in travel order."""
    span = spec.get('span')
    if span is None:
        return [None]
    lo, hi = span['width']
    out = []
    for width in range(lo, hi + 1):
        for start in range(cell.x0 + 2, cell.x1 - width):
            centre = (start + (width - 1) / 2.0 - cell.x0) / max(1, cell.width - 1)
            along = centre if frame.dir > 0 else 1.0 - centre
            zone = 'entry' if along < 0.38 else 'far' if along > 0.62 else 'middle'
            if span['zone'] in ('anywhere', zone):
                a, c = start, start + width - 1
                out.append((a, c) if frame.dir > 0 else (c, a))
    rng.shuffle(out)
    out.sort(key=lambda s: -abs(s[1] - s[0]))  # the widest that fits first; ties stay shuffled
    return out


def _dig_ok(b, lat, cell, x, y):
    floor = cell.y0 - 1
    if (x, floor) in b.taken or x in cell.shafts or x in cell.reserved:
        raise NoFit('a pit cannot go under a doorway or a ladder')
    if lat is not None:
        below = lat.get(cell.i, cell.j - 1)
        if below is None or below.kind != EARTH or floor - y > below.height - 1:
            raise NoFit('no solid ground deep enough under this room')
    elif floor < 8 or not all(b.solid(c, yy) and (c, yy) not in b.protected and b.get(c, yy) not in LADDERS
                               for c in (x - 1, x, x + 1) for yy in range(floor - MAX_DIG - 1, floor)):
        raise NoFit('no untouched ground deep enough under this room')


def _row_name(cell, y):
    if y < cell.y0:
        return '"floor%s"' % ('-%d' % (cell.y0 - 1 - y) if y < cell.y0 - 1 else '')
    return '"stand+%d"' % (y - cell.y0) if y <= cell.y1 else '"ceiling"'


def _pit(b, lat, cell, frame, plan, part, at):
    floor = cell.y0 - 1
    depth = int(part['depth'])
    cols = [x for x in frame.cols(part['cols']) if cell.x0 < x < cell.x1]
    if not cols:
        raise NoFit('%s: the pit lies outside the room or against its wall; give "cols" as "span" or a pair such as '
                    '["span.start", "span.end"]' % at, True)
    for x in cols:
        for y in range(floor - depth, floor):
            _dig_ok(b, lat, cell, x, y)
            plan.digs.append((x, y))
            plan.overlay[(x, y)] = EMPTY
        plan.doodads.append((x, floor - depth, 'Trap', 0, ((0, 0),)))


def _build(b, lat, cell, frame, plan, part, i):
    at = 'build[%d]' % i
    if part['put'] == 'pit':
        return _pit(b, lat, cell, frame, plan, part, at)
    cols = frame.cols(part['cols'], part.get('every', 1))
    rows = frame.rows(part['rows'])
    cells = [(x, y) for x in cols for y in rows]
    if len(cells) > language.LIMITS['part_cells']:
        raise NoFit('%s covers %d cells; at most %d' % (at, len(cells), language.LIMITS['part_cells']), True)
    floor = cell.y0 - 1
    what = part['what']
    if part['put'] == 'block':
        terrain = _terrain(b, cell, what)
        low, high = min(rows), max(rows)
        if low < floor or high > cell.y1:
            raise NoFit('%s puts %s on row %s, which is %s the room: blocks go on rows "stand" to "top" (or "floor" to '
                        'replace the floor); use a pit to go below' % (at, what, _row_name(cell, low if low < floor else high),
                                                                       'below' if low < floor else 'above'), True)
        cells = [(x, y) for x, y in cells if cell.x0 <= x <= cell.x1]  # what sticks out through a wall is dropped
        if not cells:
            raise NoFit('%s lies wholly outside the room' % at, True)
        for x, y in cells:
            if (x, y) in b.taken or x in cell.shafts:
                raise NoFit('%s: cell already in use' % at)
            if y == floor:
                if what not in FLOOR_OK:
                    raise NoFit('%s: only %s may replace the floor' % (at, ', '.join(FLOOR_OK)), True)
                if not plan.solid(b, x, y) or b.get(x, y) == 'Quicksand' or x in cell.reserved:
                    raise NoFit('%s: no plain floor there to replace' % at)
            else:
                if plan.at(b, x, y) != EMPTY:
                    raise NoFit('%s: cell is not empty' % at)
                if y <= cell.y0 + 1 and x in cell.reserved and what != 'ladder':
                    raise NoFit('%s: would block a doorway or a ladder foot' % at)
            plan.blocks.append((x, y, terrain))
            plan.overlay[(x, y)] = terrain
        return
    for x, y in cells:
        if not (cell.x0 <= x <= cell.x1 and cell.y0 <= y <= cell.y1):
            raise NoFit('%s puts a %s outside the room' % (at, what), True)
        if plan.at(b, x, y) != EMPTY or (x, y) in b.taken or x in cell.shafts:
            raise NoFit('%s: no free cell for the %s' % (at, what))
        if what == 'mine':
            if y != cell.y0:
                raise NoFit('%s: a mine goes on row "stand"' % at, True)
            if not plan.solid(b, x, floor) or x in cell.reserved or plan.at(b, x, y + 1) != EMPTY:
                raise NoFit('%s: no clear floor for a mine' % at)
            plan.doodads.append((x, y, 'Trap', 1, ((0, 0),)))
        else:  # saw
            if y != cell.y0 + 1:
                raise NoFit('%s: a saw goes on row "stand+1"' % at, True)
            box = [(x + dx, y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)]
            if any(plan.at(b, cx, cy) != EMPTY or (cx, cy) in b.taken for cx, cy in box if (cx, cy) != (x, y)):
                raise NoFit('%s: a saw needs three clear columns and rows' % at)
            if any(not plan.solid(b, cx, floor) or cx in cell.shafts or cx in cell.reserved or not cell.x0 <= cx <= cell.x1
                   for cx in range(x - 2, x + 3)):
                raise NoFit('%s: no clear, solid floor for a saw' % at)
            away = 2 if frame.dir > 0 else 3
            plan.doodads.append((x, y, 'Trap', away if part.get('rolls', 'away') == 'away' else 5 - away,
                                 tuple((dx, dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1))))
        plan.overlay[(x, y)] = EMPTY


def _zone(b, cell, frame, plan, trigger):
    cols = sorted(frame.cols(trigger['cols']))
    if cols[0] < cell.x0 or cols[-1] > cell.x1:
        raise NoFit('the trigger reaches outside the room', True)
    if len(cols) < 2:  # a one-column tripwire can be run past
        extra = cols[0] + frame.dir
        if not cell.x0 <= extra <= cell.x1:
            raise NoFit('no room for a trigger two columns wide')
        cols = sorted(cols + [extra])
    top = min(cell.y1, cell.y0 + 2)
    # somewhere in the zone a player must be able to stand: on the floor, or on top of what was built
    if not any(plan.at(b, x, y) == EMPTY and plan.solid(b, x, y - 1) for x in cols for y in range(cell.y0, top + 1)):
        raise NoFit('nobody can stand anywhere in the trigger: it is filled with what you built, or has no floor. '
                    'Put the trigger on open floor (it reaches three rows up from "stand")', True)
    plan.zone = (cols[0], cell.y0, cols[-1], top)
    return cols


def _order(n, i, order):
    mid = (n - 1) / 2.0
    return {'travel': i, 'against': n - 1 - i, 'outward': int(abs(i - mid)), 'inward': int(mid - abs(i - mid))}[order]


def _actions(b, cell, frame, plan, d):
    explosions = 0
    appear = {}  # cells a spawn_block fills, and when: a later collapse may take them out again
    for action in plan.spec['actions']:
        if action['do'] == 'spawn_block':
            cols = frame.cols(action['cols'])
            for k, x in enumerate(cols):
                when = float(action.get('delay', 0.0)) + float(action.get('stagger', 0.0)) * _order(len(cols), k, action.get('order', 'travel'))
                for y in frame.rows(action['rows']):
                    appear[(x, y)] = min(when, appear.get((x, y), when))
    for i, action in enumerate(plan.spec['actions']):
        at = 'actions[%d]' % i
        do = action['do']
        delay = float(action.get('delay', 0.0))
        if do == 'spawn_enemies':
            x, y = frame.col(action['cols']), frame.row(action['rows'])
            if not (cell.x0 <= x <= cell.x1 and cell.y0 <= y <= cell.y1):
                raise NoFit('%s: enemies must arrive inside the room' % at, True)
            if plan.at(b, x, y) != EMPTY:
                raise NoFit('%s: no room for the enemies to arrive' % at)
            count = max(1, min(int(action['count']), 2 + int(d)))
            kind = action.get('enemy', 'soldiers')
            mooks, suicide = (count, 0) if kind == 'soldiers' else (0, count) if kind == 'bombers' else (0, -count)
            plan.actions.append(SpawnMooks(x, y, mooks, suicide, bool(action.get('parachute', True)),
                                           max(3, min(8, cell.width - 4)), delay))
            plan.enemies += count
            continue
        cols = frame.cols(action['cols'])
        rows = frame.rows(action['rows'])
        if len(cols) * len(rows) > language.LIMITS['part_cells']:
            raise NoFit('%s covers too many cells' % at, True)
        made = 0
        for k, x in enumerate(cols):
            when = round(delay + float(action.get('stagger', 0.0)) * _order(len(cols), k, action.get('order', 'travel')), 3)
            for y in rows:
                if not (cell.x0 - 1 <= x <= cell.x1 + 1 and cell.y0 - 1 - MAX_DIG <= y <= cell.y1 + 2):
                    raise NoFit('%s reaches outside the room' % at, True)
                here = plan.at(b, x, y)
                if do == 'collapse':
                    if here == EMPTY and not appear.get((x, y), 1e9) < when:
                        continue
                    plan.actions.append(Collapse(x, y, when))
                elif do == 'burn':
                    if here not in FLAMMABLE:
                        continue
                    plan.actions.append(Burn(x, y, when))
                elif do == 'explode':
                    explosions += 1
                    plan.actions.append(Explosion(x, y, when, LETHAL))
                else:
                    if here != EMPTY or (x, y) in b.taken or not cell.y0 <= y <= cell.y1:
                        continue
                    plan.actions.append(SpawnBlock(x, y, language.SPAWNABLE[action['what']], when))
                made += 1
        if not made:
            raise NoFit({'collapse': '%s: nothing there to collapse (the cells are empty)',
                         'burn': '%s: nothing there burns (only barrel, propane and crate do)',
                         'spawn_block': '%s: no empty cell there for a new block'}.get(do, '%s does nothing') % at, True)
    if explosions > language.LIMITS['explosions']:
        raise NoFit('%d explosions; at most %d' % (explosions, language.LIMITS['explosions']), True)


def plan(spec, b, cell, d, entry, lat=None, rng=None, guard=True):
    """Fit a (validated) description into ``cell``, walked into from ``entry`` ('L' or 'R').

    Returns a Plan, or raises NoFit. With ``guard`` the piece keeps its distance from the start, the
    flags, the cages and the boss, as every built-in trap does.
    """
    rng = rng or b.rng
    needs = spec['needs']
    kind = 'room' if cell.kind == ROOM else 'cave'
    if kind not in needs['where'] or cell.width < needs['min_width'] or cell.height < needs['min_height']:
        raise NoFit('room is the wrong kind or too small')
    if d < needs['min_difficulty']:
        raise NoFit('level is not hard enough')
    frame = Frame(cell, entry)
    if needs['far_wall'] == 'solid' and not traps._wall_closed(lat, cell, 'R' if entry == 'L' else 'L'):
        raise NoFit('the far wall is not solid')
    last = NoFit('no place for the span')
    for span in _spans(spec, cell, frame, rng):
        frame.span = span
        p = Plan(spec, cell, frame)
        try:
            for i, part in enumerate(spec['build']):
                _build(b, lat, cell, frame, p, part, i)
            if spec['kind'] == 'trap':
                cols = _zone(b, cell, frame, p, spec['trigger'])
                _actions(b, cell, frame, p, d)
                if spec.get('tell') == 'planks':
                    floor = cell.y0 - 1
                    p.tell = [(x, floor) for x in cols if (x, floor) not in p.overlay and b.solid(x, floor)
                              and (x, floor) not in b.taken and b.get(x, floor) not in LADDERS]
                    for x, y in p.tell:
                        p.overlay[(x, y)] = b.pal.platform
                if guard:
                    hot = [(a.x, a.y) for a in p.actions if isinstance(a, (Collapse, Explosion, SpawnBlock))]
                    hot += [(x, cell.y0) for x in cols] + p.digs
                    if not traps._safe(b, hot, 6):
                        raise NoFit('too close to the start, a flag, a cage or the boss')
            return p
        except NoFit as e:
            if e.fault:
                raise
            last = e
    raise last


def apply(b, cell, p):
    """Write a plan into the level."""
    pal = b.pal
    floor = cell.y0 - 1
    for x, y in p.digs:
        if b.fg[x][y] != EMPTY:
            b.fg[x][y] = EMPTY
            b.bg[x][y] = pal.ground_bg
    for x, y, terrain in p.blocks:
        b.fg[x][y] = terrain
        b.taken.add((x, y))
    for x, y in p.tell:
        b.fg[x][y] = pal.platform
    for x, y, type, variation, reserve in p.doodads:
        b.add(x, y, type, variation, reserve=reserve)
    if p.digs:
        xs = [x for x, _ in p.digs]
        b.protect(min(xs) - 1, min(y for _, y in p.digs) - 1, max(xs) + 1, floor)
        for x in xs:
            b.taken.add((x, floor + 1))
    if p.zone is not None:
        t = b.trigger(p.zone[0], p.zone[1], p.zone[2], p.zone[3], p.actions)
        t.name = '%s %d' % (p.spec['name'], len(b.level.triggers))  # says which piece it is, in the editor too
        for x in range(p.zone[0], p.zone[2] + 1):
            b.taken.add((x, cell.y0))  # nobody is posted on the tripwire
    if p.frame.span is not None:
        a, c = sorted(p.frame.span)
        cell.reserved.update(range(a - 1, c + 2))
    # raised standing surfaces a layout made, for the garrison
    ledges = getattr(cell, 'ledges', None)
    if ledges is None:
        return
    tops = sorted((y, x) for x, y, t in p.blocks if t not in LADDERS and y >= cell.y0 and y < cell.y1 - 1
                  and b.fg[x][y + 1] == EMPTY and b.fg[x][y + 2] == EMPTY)
    run = []
    for y, x in tops + [(None, None)]:
        if run and (y != run[-1][0] or x != run[-1][1] + 1):
            if len(run) >= 2:
                ledges.append((run[0][1], run[-1][1], run[0][0] + 1))
            run = []
        if y is not None:
            run.append((y, x))
