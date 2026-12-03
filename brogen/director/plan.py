"""Campaign plans: the director chooses where the campaign goes and which pieces each level shows off."""
import re

from ..gen import themes
from . import language, library, llm

SHAPES = {
    'ascent': 'an enclosed climb up through a mountain or tower to a summit',
    'descent': 'the same kind of mountain taken from the top down to a valley',
    'sprawl': 'a wide complex of tower blocks joined by bridges, cellars and rooftops',
}
THEMES = {
    'Jungle': 'green jungle, bamboo huts and bunkers', 'BurningJungle': 'the jungle on fire, at night',
    'Forest': 'cold pine forest and stone bunkers', 'Desert': 'sand, oil pipes and brick compounds',
    'City': 'streets, factories and rooftops', 'America': 'home soil: suburbs, monuments, flags',
    'Hell': 'bone, flesh and fire under a red sky; the hardest enemies',
}
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 '\-]{2,38}$")


def schema(levels, piece_names):
    level = {'type': 'object', 'additionalProperties': False, 'properties': {
        'title': {'type': 'string', 'minLength': 3, 'maxLength': 30},
        'theme': {'enum': sorted(THEMES)}, 'shape': {'enum': sorted(SHAPES)}},
        'required': ['title', 'theme', 'shape']}
    if piece_names:
        level['properties']['pieces'] = {'type': 'array', 'items': {'enum': sorted(piece_names)}, 'maxItems': 3}
        level['required'].append('pieces')
    return {'type': 'object', 'additionalProperties': False, 'properties': {
        'name': {'type': 'string', 'minLength': 3, 'maxLength': 36},
        'story': {'type': 'string', 'minLength': 10, 'maxLength': 300},
        'levels': {'type': 'array', 'items': level, 'minItems': levels, 'maxItems': levels}},
        'required': ['name', 'story', 'levels']}


def ask(client, levels, difficulty, pieces=(), brief='', effort=None):
    """Ask the model for a campaign plan. Returns {'name', 'story', 'levels': [...]}, cleaned up."""
    names = [p['name'] for p in pieces]
    lines = ['Plan a campaign of %d levels for a 2D run-and-gun platformer. Difficulty starts at %g of %g and rises.'
             % (levels, difficulty, themes.MAX_DIFFICULTY), '', 'THEMES']
    lines += ['- %s: %s' % kv for kv in sorted(THEMES.items())]
    lines += ['', 'LEVEL SHAPES']
    lines += ['- %s: %s' % kv for kv in sorted(SHAPES.items())]
    if pieces:
        lines += ['', 'PIECES you may feature (rooms and traps from the library; up to three per level). Easy pieces '
                  'go into any level, hard ones only from difficulty %g, deadly ones only from %g.'
                  % (library.FLOOR[2], library.FLOOR[3])]
        lines += ['- %s (%s, %s): %s' % (p['name'], library.DIFFICULTIES[library.difficulty(p)], p['kind'], p['idea'])
                  for p in pieces]
    lines += ['', 'Give the campaign a short name in the style of an action film ("Operation ..."), a one or two '
              'sentence story, and for every level a title, a theme and a shape. Vary the shapes: never the same '
              'shape twice running. Let the themes tell the story in order.']
    if brief:
        lines.append('The player asked for: ' + brief)
    lines.append('Answer with the JSON object only.')
    plan, _ = client.ask_json([{'role': 'user', 'content': '\n'.join(lines)}], schema(levels, names),
                              temperature=0.9, effort=effort or 'low', max_tokens=4000)
    return tidy(plan, levels, names)


def tidy(plan, levels, piece_names=()):
    """Make a plan safe to use: valid themes and shapes, no shape twice running, plain-text names."""
    if not isinstance(plan, dict) or not isinstance(plan.get('levels'), list):
        raise llm.LLMError('the plan has no list of levels')
    out = {'name': None, 'story': language.plain(plan.get('story', ''))[:300], 'levels': []}
    name = language.plain(plan.get('name', ''))
    if NAME.match(name):
        out['name'] = name
    last = None
    for item in plan['levels'][:levels]:
        item = item if isinstance(item, dict) else {}
        shape = item.get('shape') if item.get('shape') in SHAPES else None
        if shape is not None and shape == last:
            shape = sorted(s for s in SHAPES if s != last)[len(out['levels']) % 2]
        last = shape or last
        title = language.plain(item.get('title', ''))[:30]
        out['levels'].append({
            'theme': item.get('theme') if item.get('theme') in themes.THEMES else None, 'shape': shape,
            'title': title if NAME.match(title) else None,
            'pieces': [n for n in item.get('pieces', []) if n in piece_names][:3]})
    return out
