"""The description language: what a room layout or a trap may say, and nothing else.

A description never names a coordinate. Columns are given relative to the room or to a *span* (a
run of columns the placer picks), always in the direction the players travel; rows are given
relative to the floor and the ceiling. That keeps a description valid in a room of any size, facing
either way.

  column   span.start | span.mid | span.end | room.entry | room.mid | room.far | room.NN%
           optionally followed by +N or -N (N columns further along / back against the way of travel)
  row      stand (where feet are) | floor (the block under them) | top (highest open row) |
           ceiling (the block above it), optionally followed by +N or -N

``cols`` is one column, a [first, last] pair, or the word "span"; ``rows`` is one row or a pair.
"""
import re

COL = re.compile(r'^(span\.(start|mid|end)|room\.(entry|mid|far|[0-9]{1,3}%))([+-][0-9]{1,2})?$')
ROW = re.compile(r'^(stand|floor|top|ceiling)([+-][0-9])?$')
NAME = re.compile(r'^[a-z][a-z0-9_]{2,31}$')
COL_PATTERN = '^(span\\.(start|mid|end)|room\\.(entry|mid|far|[0-9]{1,3}%))([+-][0-9]{1,2})?$'
ROW_PATTERN = '^(stand|floor|top|ceiling)([+-][0-9])?$'

KINDS = ('trap', 'layout')
WHERE = ('room', 'cave')
ZONES = ('entry', 'middle', 'far', 'anywhere')
ORDERS = ('travel', 'against', 'outward', 'inward')
ENEMIES = ('soldiers', 'bombers', 'dogs')
TELLS = ('none', 'planks')

# what a description may build with: name -> what it is, in words the model reads
BLOCKS = {
    'wall': 'the room\'s own wall material; solid',
    'slab': 'the room\'s own floor material; solid, good for ledges and shelves',
    'platform': 'thin planks; solid to stand on, break easily, and look different from the floor',
    'ladder': 'climbable, does not block movement',
    'crate': 'wooden crate; solid, breaks when shot, burns',
    'sandbag': 'low cover; solid, breaks when shot',
    'barrel': 'explosive barrel; solid, explodes when shot, burnt, blasted or dropped',
    'propane': 'propane tank; solid, explodes about a second after it is shot or burnt',
}
DOODADS = {
    'saw': 'spinning blade three blocks wide and high; kills on touch, rolls away when shot from the '
           'side; must be on row stand+1 over solid floor',
    'mine': 'buried in the floor on row stand; goes off under whoever walks over it, can be jumped',
}
# blocks a trigger can bring into being during play (the game only accepts these ground types)
SPAWNABLE = {'crate': 'Wood', 'sandbag': 'Sandbag', 'barrel': 'Barrel', 'propane': 'PropaneBarrel',
             'stone': 'Stone', 'earth': 'Earth'}
ACTIONS = {
    'collapse': 'destroy the block in each target cell (things resting on it fall)',
    'explode': 'a lethal blast centred on each target cell, about 3.5 blocks in radius',
    'burn': 'set fire to each target cell: barrels and propane go off about a second later, crates burn away',
    'spawn_block': 'make a block (crate, sandbag, barrel, propane, stone, earth) appear in each empty target cell',
    'spawn_enemies': 'bring in enemies at one cell: soldiers, bombers or dogs, by parachute or on foot',
}

LIMITS = {'build': 8, 'actions': 6, 'part_cells': 48, 'explosions': 6, 'enemies': 6, 'delay': 12.0, 'stagger': 1.0,
          'ambushes': 2}
PIT = (2, 5)  # shallowest and deepest pit, in blocks


_PLAIN = {0x2010: '-', 0x2011: '-', 0x2012: '-', 0x2013: '-', 0x2014: '-', 0x2018: "'", 0x2019: "'", 0x201c: '"',
          0x201d: '"', 0x00a0: ' ', 0x202f: ' ', 0x2009: ' ', 0x2026: '...'}


def plain(text):
    """Model text as plain ASCII on one line: the game's font and a Windows console both want it."""
    return ' '.join(str(text).translate(_PLAIN).encode('ascii', 'ignore').decode('ascii').split())


class SpecError(ValueError):
    """A description that breaks the language. ``where`` is the path of the offending field."""

    def __init__(self, where, message):
        super().__init__('%s: %s' % (where, message) if where else message)
        self.where = where


def _need(cond, where, message):
    if not cond:
        raise SpecError(where, message)


def _cols(value, where, span_ok=True):
    if value == 'span':
        _need(span_ok, where, '"span" used but the description has no span')
        return
    refs = value if isinstance(value, list) else [value]
    _need(1 <= len(refs) <= 2, where, 'cols is one column, a [first, last] pair, or "span"')
    for ref in refs:
        _need(isinstance(ref, str) and COL.match(ref), where, 'not a column reference: %r' % (ref,))
        _need(span_ok or not ref.startswith('span.'), where, '%r used but the description has no span' % ref)
        m = COL.match(ref)
        if m.group(3) and m.group(3).endswith('%'):
            _need(int(m.group(3)[:-1]) <= 100, where, 'percentage over 100 in %r' % ref)


def _rows(value, where):
    refs = value if isinstance(value, list) else [value]
    _need(1 <= len(refs) <= 2, where, 'rows is one row or a [low, high] pair')
    for ref in refs:
        _need(isinstance(ref, str) and ROW.match(ref), where, 'not a row reference: %r' % (ref,))


def _number(value, where, low, high):
    _need(isinstance(value, (int, float)) and not isinstance(value, bool), where, 'must be a number')
    _need(low <= value <= high, where, 'must be between %g and %g' % (low, high))


def _keys(obj, where, required, optional=()):
    _need(isinstance(obj, dict), where, 'must be an object')
    for key in required:
        _need(key in obj, where, 'missing "%s"' % key)
    for key in obj:
        _need(key in required or key in optional, where, 'unknown field "%s"' % key)


def validate(spec):
    """Check a description against the language. Returns it with defaults filled in; raises SpecError."""
    _keys(spec, '', ('name', 'kind', 'idea', 'build'), ('needs', 'span', 'trigger', 'actions', 'tell'))
    _need(isinstance(spec['name'], str) and NAME.match(spec['name']), 'name', 'lower case letters, digits and _, 3-32 long')
    _need(spec['kind'] in KINDS, 'kind', 'one of %s' % ', '.join(KINDS))
    _need(isinstance(spec['idea'], str) and 10 <= len(spec['idea']) <= 400, 'idea', 'one or two sentences')
    trap = spec['kind'] == 'trap'
    out = {'name': spec['name'], 'kind': spec['kind'], 'idea': plain(spec['idea'])}

    needs = spec.get('needs', {})
    _keys(needs, 'needs', (), ('where', 'min_width', 'min_height', 'min_difficulty', 'far_wall'))
    where = needs.get('where', list(WHERE))
    _need(isinstance(where, list) and where and all(w in WHERE for w in where), 'needs.where', 'a list from %s' % ', '.join(WHERE))
    _number(needs.get('min_width', 8), 'needs.min_width', 6, 16)
    _number(needs.get('min_height', 5), 'needs.min_height', 4, 9)
    _number(needs.get('min_difficulty', 1), 'needs.min_difficulty', 1, 5)
    _need(needs.get('far_wall', 'any') in ('any', 'solid'), 'needs.far_wall', '"any" or "solid"')
    out['needs'] = {'where': sorted(set(where)), 'min_width': int(needs.get('min_width', 8)),
                    'min_height': int(needs.get('min_height', 5)), 'min_difficulty': needs.get('min_difficulty', 1),
                    'far_wall': needs.get('far_wall', 'any')}

    span = spec.get('span')
    _need(span is not None or not trap, 'span', 'a trap needs a span')
    if span is not None:
        _keys(span, 'span', ('width',), ('zone',))
        width = span['width']
        _need(isinstance(width, list) and len(width) == 2 and all(isinstance(w, int) and not isinstance(w, bool) for w in width),
              'span.width', 'a [narrowest, widest] pair of whole numbers')
        _need(1 <= width[0] <= width[1] <= 8, 'span.width', 'between 1 and 8, narrowest first')
        _need(span.get('zone', 'anywhere') in ZONES, 'span.zone', 'one of %s' % ', '.join(ZONES))
        out['span'] = {'width': list(width), 'zone': span.get('zone', 'anywhere')}
    has_span = span is not None

    build = spec['build']
    _need(isinstance(build, list) and len(build) <= LIMITS['build'], 'build', 'a list of at most %d parts' % LIMITS['build'])
    _need(build or trap, 'build', 'a layout must build something')
    out['build'] = []
    for i, part in enumerate(build):
        at = 'build[%d]' % i
        _need(isinstance(part, dict) and part.get('put') in ('block', 'doodad', 'pit'), at, '"put" must be block, doodad or pit')
        if part['put'] == 'pit':
            _need(trap, at, 'only a trap may dig a pit')
            _keys(part, at, ('put', 'cols', 'depth'))
            _number(part['depth'], at + '.depth', PIT[0], PIT[1])
            _cols(part['cols'], at + '.cols', has_span)
            out['build'].append(dict(part))
            continue
        elif part['put'] == 'block':
            _keys(part, at, ('put', 'what', 'cols', 'rows'), ('every',))
            _need(part['what'] in BLOCKS, at + '.what', 'one of %s' % ', '.join(BLOCKS))
            if 'every' in part:
                _number(part['every'], at + '.every', 1, 6)
        else:
            _keys(part, at, ('put', 'what', 'cols', 'rows'), ('rolls',))
            _need(part['what'] in DOODADS, at + '.what', 'one of %s' % ', '.join(DOODADS))
            _need(trap, at, 'only a trap may place %s' % part['what'])
            _need(part.get('rolls', 'away') in ('away', 'back'), at + '.rolls', '"away" or "back"')
        _cols(part['cols'], at + '.cols', has_span)
        _rows(part['rows'], at + '.rows')
        out['build'].append(dict(part))

    if not trap:
        for key in ('trigger', 'actions', 'tell'):
            _need(key not in spec, key, 'a layout has no %s' % key)
        return out

    _need('trigger' in spec and 'actions' in spec, 'trigger', 'a trap needs a trigger and actions')
    trigger = spec['trigger']
    _keys(trigger, 'trigger', ('cols',), ('rows',))
    _cols(trigger['cols'], 'trigger.cols', has_span)
    out['trigger'] = {'cols': trigger['cols']}

    actions = spec['actions']
    _need(isinstance(actions, list) and 1 <= len(actions) <= LIMITS['actions'], 'actions', 'a list of 1 to %d actions' % LIMITS['actions'])
    out['actions'] = []
    for i, action in enumerate(actions):
        at = 'actions[%d]' % i
        _need(isinstance(action, dict) and action.get('do') in ACTIONS, at, '"do" must be one of %s' % ', '.join(ACTIONS))
        do = action['do']
        if do == 'spawn_enemies':
            _keys(action, at, ('do', 'cols', 'rows', 'count'), ('enemy', 'parachute', 'delay'))
            _need(isinstance(action['cols'], str) and action['cols'] != 'span', at + '.cols', 'enemies arrive at one column')
            _need(isinstance(action['rows'], str), at + '.rows', 'enemies arrive at one row')
            _number(action['count'], at + '.count', 1, LIMITS['enemies'])
            _need(action.get('enemy', 'soldiers') in ENEMIES, at + '.enemy', 'one of %s' % ', '.join(ENEMIES))
            _need(isinstance(action.get('parachute', True), bool), at + '.parachute', 'true or false')
        elif do == 'spawn_block':
            _keys(action, at, ('do', 'what', 'cols', 'rows'), ('delay', 'stagger', 'order'))
            _need(action['what'] in SPAWNABLE, at + '.what', 'one of %s' % ', '.join(SPAWNABLE))
        else:
            _keys(action, at, ('do', 'cols', 'rows'), ('delay', 'stagger', 'order'))
        _cols(action['cols'], at + '.cols', has_span)
        _rows(action['rows'], at + '.rows')
        _number(action.get('delay', 0.0), at + '.delay', 0.0, LIMITS['delay'])
        _number(action.get('stagger', 0.0), at + '.stagger', 0.0, LIMITS['stagger'])
        _need(action.get('order', 'travel') in ORDERS, at + '.order', 'one of %s' % ', '.join(ORDERS))
        if action not in out['actions']:  # the same action twice changes nothing
            out['actions'].append(dict(action))
    _need(sum(1 for a in out['actions'] if a['do'] == 'spawn_enemies') <= LIMITS['ambushes'], 'actions',
          'at most %d spawn_enemies actions' % LIMITS['ambushes'])
    _need(spec.get('tell', 'none') in TELLS, 'tell', 'one of %s' % ', '.join(TELLS))
    out['tell'] = spec.get('tell', 'none')
    return out


# ---- what the model is shown and held to -------------------------------------------------------

def _cells_schema():
    col = {'type': 'string', 'pattern': COL_PATTERN}
    row = {'type': 'string', 'pattern': ROW_PATTERN}
    return ({'anyOf': [{'const': 'span'}, col, {'type': 'array', 'items': col, 'minItems': 2, 'maxItems': 2}]},
            {'anyOf': [row, {'type': 'array', 'items': row, 'minItems': 2, 'maxItems': 2}]})


def schema(kind):
    """JSON schema for one description of ``kind``; the server turns it into a grammar for the model."""
    cols, rows = _cells_schema()
    needs = {'type': 'object', 'additionalProperties': False, 'properties': {
        'where': {'type': 'array', 'items': {'enum': list(WHERE)}, 'minItems': 1, 'maxItems': 2},
        'min_width': {'type': 'integer', 'minimum': 6, 'maximum': 16},
        'min_height': {'type': 'integer', 'minimum': 4, 'maximum': 9},
        'min_difficulty': {'type': 'integer', 'minimum': 1, 'maximum': 5},
        'far_wall': {'enum': ['any', 'solid']}},
        'required': ['where', 'min_width', 'min_height', 'min_difficulty']}
    span = {'type': 'object', 'additionalProperties': False, 'properties': {
        'width': {'type': 'array', 'items': {'type': 'integer', 'minimum': 1, 'maximum': 8}, 'minItems': 2, 'maxItems': 2},
        'zone': {'enum': list(ZONES)}}, 'required': ['width', 'zone']}
    block = {'type': 'object', 'additionalProperties': False, 'properties': {
        'put': {'const': 'block'}, 'what': {'enum': list(BLOCKS)}, 'cols': cols, 'rows': rows},
        'required': ['put', 'what', 'cols', 'rows']}
    parts = [block]
    if kind == 'trap':
        parts.append({'type': 'object', 'additionalProperties': False, 'properties': {
            'put': {'const': 'doodad'}, 'what': {'enum': list(DOODADS)}, 'cols': cols, 'rows': rows},
            'required': ['put', 'what', 'cols', 'rows']})
        parts.append({'type': 'object', 'additionalProperties': False, 'properties': {
            'put': {'const': 'pit'}, 'cols': cols, 'depth': {'type': 'integer', 'minimum': PIT[0], 'maximum': PIT[1]}},
            'required': ['put', 'cols', 'depth']})
    props = {'name': {'type': 'string', 'pattern': '^[a-z][a-z0-9_]{2,31}$'}, 'kind': {'const': kind},
             'idea': {'type': 'string', 'minLength': 10, 'maxLength': 400}, 'needs': needs, 'span': span,
             'build': {'type': 'array', 'items': {'anyOf': parts}, 'minItems': 0 if kind == 'trap' else 1,
                       'maxItems': LIMITS['build']}}
    required = ['name', 'kind', 'idea', 'needs', 'span', 'build']
    if kind == 'trap':
        # property order matters: the server's grammar makes the model write them in this order, and it
        # must be able to say what the action is before anything else
        def action(first, required):
            props_ = dict(first)
            props_.update(cols=cols, rows=rows, delay={'type': 'number', 'minimum': 0, 'maximum': LIMITS['delay']},
                          stagger={'type': 'number', 'minimum': 0, 'maximum': LIMITS['stagger']},
                          order={'enum': list(ORDERS)})
            return {'type': 'object', 'additionalProperties': False, 'properties': props_,
                    'required': required + ['cols', 'rows', 'delay']}

        actions = [
            action({'do': {'enum': ['collapse', 'explode', 'burn']}}, ['do']),
            action({'do': {'const': 'spawn_block'}, 'what': {'enum': list(SPAWNABLE)}}, ['do', 'what']),
            {'type': 'object', 'additionalProperties': False, 'properties': {
                'do': {'const': 'spawn_enemies'}, 'cols': {'type': 'string', 'pattern': COL_PATTERN},
                'rows': {'type': 'string', 'pattern': ROW_PATTERN},
                'count': {'type': 'integer', 'minimum': 1, 'maximum': LIMITS['enemies']},
                'enemy': {'enum': list(ENEMIES)}, 'parachute': {'type': 'boolean'},
                'delay': {'type': 'number', 'minimum': 0, 'maximum': LIMITS['delay']}},
             'required': ['do', 'cols', 'rows', 'count', 'enemy', 'parachute', 'delay']}]
        props['trigger'] = {'type': 'object', 'additionalProperties': False, 'properties': {'cols': cols},
                            'required': ['cols']}
        props['actions'] = {'type': 'array', 'items': {'anyOf': actions}, 'minItems': 1, 'maxItems': LIMITS['actions']}
        props['tell'] = {'enum': list(TELLS)}
        required += ['trigger', 'actions', 'tell']
    return {'type': 'object', 'additionalProperties': False, 'properties': props, 'required': required}


KEPT = {
    1: ['An EASY trap is kept only if: it does something to a player who just walks in; a player who walks in',
        'without knowing it can still get away by reacting once it goes off, in every room; the room can still',
        'be crossed after it has gone off; and it is not a copy of a trap already in the library.'],
    2: ['A HARD trap is kept only if: it does something to a player who just walks in; a player who knows',
        'it is there can get through alive; reacting once it goes off is NOT enough in at least one room; the',
        'room can still be crossed after it has gone off; and it is not a copy of a trap already in the library.',
        'A trap that cannot be survived by reacting needs something visible (its build parts or "tell": "planks").'],
    3: ['A DEADLY trap is kept only if: it kills a player who just walks in, in most rooms; reacting once it',
        'goes off is NOT enough in at least one room; the room can still be crossed after it has gone off; and it',
        'is not a copy of a trap already in the library. It does NOT have to be survivable, even knowing it is there.'],
}


def reference(kind, tier=2):
    """The language in words, for the model's instructions. Built from the same tables as the checks.
    ``tier`` is the piece difficulty (1 easy, 2 hard, 3 deadly) whose rules are spelled out for traps."""
    lines = [
        'A description is one JSON object. It never uses coordinates.',
        '',
        'COLUMNS are named relative to the room or to the span, in the direction the players walk:',
        '  room.entry (first column inside the wall they come through), room.mid, room.far (last column),',
        '  room.NN% (NN percent of the way across), span.start, span.mid, span.end.',
        '  Add +N or -N to move N columns further on or back, e.g. "span.end+2", "room.far-1".',
        'ROWS are named relative to the floor and ceiling:',
        '  stand (the row the players\' feet are in), floor (the solid row under it), top (highest open row),',
        '  ceiling (the solid row above it). Add +N or -N, e.g. "stand+3", "floor-4", "top-1".',
        '"cols" is one column, a ["first", "last"] pair, or the word "span" (every column of the span).',
        '"rows" is one row or a ["low", "high"] pair.',
        'The SPAN is a run of columns "width": [narrowest, widest] that the generator places for you in the',
        '  "zone" you ask for (entry, middle, far, anywhere). Hang everything off the span so the piece fits any room.',
        '',
        '"needs": the room the piece wants: "where" (room, cave), "min_width" 6-16, "min_height" 4-9,',
        '  "min_difficulty" 1-5, and for traps optionally "far_wall": "solid".',
        '',
        '"build" lists what is placed when the level is made:',
    ]
    lines += ['  block %-9s %s' % (name, text) for name, text in BLOCKS.items()]
    lines += ['  A block goes into empty cells only, except on row "floor", where platform, crate, barrel',
              '  and propane replace the floor block itself.']
    if kind == 'trap':
        lines += ['  doodad %-8s %s' % (name, text) for name, text in DOODADS.items()]
        lines += ['  pit              {"put": "pit", "cols": ..., "depth": 2-5} digs a spiked pit under the floor. The floor',
                  '                   over it stays as a lid until an action collapses it (row "floor"). Spikes kill',
                  '                   only what falls onto them, so the lid has to give way under the players.',
                  '',
                  '"trigger": {"cols": ...} is the stretch of floor that sets the trap off when a player enters it',
                  '  (two columns wide or more; it reaches three rows up from the floor).',
                  '"actions" then run, each "delay" seconds after the trigger (0-12). With several target columns,',
                  '  "stagger" adds that many seconds per column in the "order" given: travel (first reached first),',
                  '  against, outward (from the middle), inward.']
        lines += ['  %-13s %s' % (name, text) for name, text in ACTIONS.items()]
        lines += ['"tell": "planks" lays planks over the trigger floor as a warning; "none" leaves it bare.',
                  '',
                  'The room, with its row names (players walk in along row "stand"):',
                  '  ceiling  ##############   solid',
                  '  top      #............#   highest open row',
                  '  stand+2  #............#',
                  '  stand+1  .............. <- doorways are three rows high',
                  '  stand    .............. <- feet',
                  '  floor    ##############   solid; blocks placed here REPLACE the floor',
                  '  floor-1  ##############   solid ground; only a pit goes down here',
                  'Blocks and doodads go on rows stand..top (and row floor for platform, crate, barrel, propane).',
                  'Timing: a bro covers 7 columns a second. An explosion 0.3 s after the trigger cannot be escaped;',
                  'one after 1 s can be outrun by anyone who keeps moving; falling barrels need about 0.4 s to land.',
                  ''] + KEPT[tier]
    else:
        lines += ['',
                  'A layout is kept only if the room can still be crossed door to door, most of what it adds can',
                  'be stood on and reached, and it leaves most of the room open.']
    return '\n'.join(lines)
