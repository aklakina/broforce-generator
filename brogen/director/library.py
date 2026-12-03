"""Pieces on disk: the examples that ship with the tool and the ones the director invented.

A piece is one JSON file: the description itself plus a ``meta`` block the tool adds (when it was
made, by which model, what the gates measured, and the player's rating). The shipped examples live
in ``pieces/`` next to this module and are only examples: the generator already has those traps
and layouts built in, so they are never placed twice.
"""
import functools
import json
import os

from . import language

BUILTIN = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'pieces')
TOO_CLOSE = 0.8

# A piece's own difficulty, stored as meta "difficulty": what the gates demand of it when it is
# invented, and the level difficulty from which the generator uses it.
DIFFICULTIES = {1: 'easy', 2: 'hard', 3: 'deadly'}
FLOOR = {1: 1.0, 2: 3.0, 3: 5.0}  # lowest level difficulty a piece of each difficulty goes into
DEFAULT = 2                       # what a piece without one is treated as (the rules every piece once met)


def difficulty(piece):
    """The piece's difficulty, 1-3."""
    value = (piece.get('meta') or {}).get('difficulty', DEFAULT)
    return value if value in DIFFICULTIES else DEFAULT


def band(level_difficulty):
    """Which piece difficulty suits a level best: the highest whose floor the level has reached."""
    return max(t for t, floor in FLOOR.items() if level_difficulty >= floor)


def classify(spec):
    """The difficulty of a piece invented before pieces had one: an easy trap if a player who only reacts
    once it goes off gets through in every test room, otherwise a hard one; every layout counts as easy."""
    if spec['kind'] != 'trap':
        return 1
    return _classify(json.dumps({k: v for k, v in spec.items() if k != 'meta'}, sort_keys=True))


@functools.lru_cache(maxsize=256)
def _classify(text):
    from . import gates
    grade = gates.judge(json.loads(text), tier=DEFAULT).grade
    return 1 if grade.get('rooms') and grade.get('reflex') == grade['rooms'] else 2


def default_dir():
    """Where invented pieces are kept: $BROGEN_LIBRARY, else ``library/`` beside the package."""
    return os.environ.get('BROGEN_LIBRARY') or os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'library')


def _read(folder):
    out = []
    if not os.path.isdir(folder):
        return out
    for name in sorted(os.listdir(folder)):
        if name.endswith('.json'):
            try:
                with open(os.path.join(folder, name), encoding='utf-8') as f:
                    piece = json.load(f)
            except (OSError, ValueError):
                continue  # not one of ours
            if isinstance(piece, dict):
                piece.setdefault('meta', {})
                out.append(piece)
    return out


def examples():
    """The shipped example pieces."""
    return _read(BUILTIN)


def load(folder=None):
    """Invented pieces in ``folder`` that are valid and not retired, best rated first.

    A piece saved before pieces had a difficulty is classified once and saved with it."""
    out = []
    for piece in _read(folder or default_dir()):
        try:
            spec = language.validate({k: v for k, v in piece.items() if k != 'meta'})
        except (language.SpecError, KeyError, TypeError):
            continue
        if piece['meta'].get('difficulty') not in DIFFICULTIES:
            piece['meta']['difficulty'] = classify(spec)
            try:
                save(spec, piece['meta'], folder)
            except OSError:
                pass  # a read-only library still works; it is classified again next time
        spec['meta'] = piece['meta']
        if not spec['meta'].get('retired'):
            out.append(spec)
    out.sort(key=lambda p: -p['meta'].get('rating', 0))
    return out


def path(name, folder=None):
    return os.path.join(folder or default_dir(), name + '.json')


def save(spec, meta, folder=None):
    folder = folder or default_dir()
    os.makedirs(folder, exist_ok=True)
    piece = {k: v for k, v in spec.items() if k != 'meta'}
    piece['meta'] = meta
    target = path(spec['name'], folder)
    with open(target + '.tmp', 'w', encoding='utf-8', newline='\n') as f:
        json.dump(piece, f, indent=2)
        f.write('\n')
    os.replace(target + '.tmp', target)
    return target


def rate(name, change, folder=None):
    """Move a piece's rating up or down; three steps down retires it. Returns the new meta."""
    target = path(name, folder)
    with open(target, encoding='utf-8') as f:
        piece = json.load(f)
    meta = piece.setdefault('meta', {})
    meta['rating'] = meta.get('rating', 0) + change
    meta['retired'] = meta['rating'] <= -3
    save({k: v for k, v in piece.items() if k != 'meta'}, meta, folder)
    return meta


# ---- likeness ---------------------------------------------------------------------------------

def _height(rows):
    ref = rows[-1] if isinstance(rows, list) else rows
    m = language.ROW.match(ref)
    anchor, off = m.group(1), int(m.group(2) or 0)
    if anchor == 'floor':
        return 'under' if off < 0 else 'floor'
    if anchor == 'stand':
        return 'low' if off <= 1 else 'high'
    return 'roof' if anchor == 'ceiling' else 'high'


def _where(cols):
    """Where along the room a part sits and whether it is a point or a run."""
    if cols == 'span':
        return 'span run'
    refs = cols if isinstance(cols, list) else [cols]
    names = []
    for ref in refs:
        m = language.COL.match(ref)
        base = 'span' if m.group(2) else 'room.%s' % ('part' if m.group(3).endswith('%') else m.group(3))
        names.append(base + (' off' if m.group(4) and m.group(2) else ''))
    return '%s %s' % ('>'.join(sorted(set(names))), 'run' if len(refs) == 2 and refs[0] != refs[1] else 'point')


def signature(spec):
    """What a piece is made of and what it does, with the numbers taken out. A layout is nothing
    but its shape, so for layouts where each part sits and how tall it is count as well."""
    out = {'kind:' + spec['kind']}
    shape = spec['kind'] == 'layout'
    for part in spec.get('build', ()):
        feature = 'build:%s:%s:%s' % (part['put'], part.get('what', ''), _height(part['rows']) if 'rows' in part else 'under')
        if shape:
            rows = part['rows']
            feature += ':%s:%s' % (_where(part['cols']), 'tall' if isinstance(rows, list) and rows[0] != rows[1] else 'flat')
        out.add(feature)
    if shape:
        out.add('parts:%d' % len(spec.get('build', ())))
    for action in spec.get('actions', ()):
        delay = action.get('delay', 0.0)
        pace = 'at once' if delay < 0.3 else 'soon' if delay < 1.5 else 'late'
        out.add('do:%s:%s:%s:%s%s' % (action['do'], action.get('what', action.get('enemy', '')),
                                      _height(action['rows']), pace, ':rolling' if action.get('stagger', 0) > 0 else ''))
    if spec.get('tell', 'none') != 'none':
        out.add('tell:' + spec['tell'])
    return out


def likeness(a, b):
    sa, sb = signature(a), signature(b)
    return len(sa & sb) / float(len(sa | sb))


def nearest(spec, others):
    """(piece, likeness) of the most similar piece of the same kind, or None."""
    best = None
    for other in others:
        if other['kind'] == spec['kind'] and other['name'] != spec['name']:
            score = likeness(spec, other)
            if best is None or score > best[1]:
                best = (other, score)
    return best
