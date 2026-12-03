"""The invention loop: ask the model for a new piece, judge it, send the faults back, keep what passes."""
import datetime
import json

from . import gates, language, library, llm

WORLD = """You are the level director of a 2D side-view run-and-gun platformer built from a grid of blocks.
You invent pieces that a level generator then builds into rooms: LAYOUTS (ledges, steps, cover) and TRAPS.

How the game plays, in the numbers that matter:
- A player ("bro") runs about 7 blocks a second, jumps 3 blocks high and 4 blocks across, climbs any
  wall face and any ladder, and shoots sideways. One hit kills.
- Rooms are 8-16 blocks wide and 4-9 high, walked through from one side wall to the other.
- Nearly every block can be shot or blown apart. Barrels and propane tanks explode.
- An explosion kills within about 3.5 blocks, through walls. A barrel falls 5 blocks in 0.4 seconds
  and explodes where it lands. Spikes only kill what falls onto them.
- A good trap can be seen or guessed by a careful player and beaten by acting on it; it punishes
  walking in blind. A trap nobody can survive, or one that does nothing, is thrown away.
- A good layout gives the room a second level, cover, or a climb, and leaves the floor walkable."""

TASK = {
    'trap': 'Invent ONE new trap. Make it a different idea from everything listed above: a new combination of '
            'what is built and what happens, not the same trap with other numbers.',
    'layout': 'Invent ONE new layout. Make it a different shape from everything listed above.',
}


def _strip(piece):
    return {k: v for k, v in piece.items() if k != 'meta'}


def opening(kind, known, examples, brief=''):
    """The first two messages of a conversation that asks for one new piece."""
    shown = [p for p in examples if p['kind'] == kind]
    listed = '\n'.join('- %s: %s' % (p['name'], p['idea']) for p in known if p['kind'] == kind) or '- (none yet)'
    user = ['THE LANGUAGE', language.reference(kind), '',
            'COMPLETE EXAMPLES'] + [json.dumps(_strip(p)) for p in shown] + [
            '', 'ALREADY IN THE LIBRARY (do not repeat these)', listed, '', TASK[kind]]
    if brief:
        user.append('The player asked for: ' + brief)
    user.append('Answer with the JSON object only. Use a new "name". In "idea", say what happens and how a '
                'careful player beats it.')
    return [{'role': 'system', 'content': WORLD}, {'role': 'user', 'content': '\n'.join(user)}]


def invent(client, kind, known, examples=None, brief='', rounds=4, effort='low', temperature=0.9, say=None):
    """Ask for one new piece of ``kind``. Returns (spec, report, rounds used) or (None, last report, rounds).

    ``known`` are the pieces it must differ from. ``say`` is called with progress lines."""
    say = say or (lambda text: None)
    examples = examples if examples is not None else library.examples()
    messages = opening(kind, known, examples, brief)
    schema = language.schema(kind)
    report = None
    for n in range(1, rounds + 1):
        try:
            spec, raw = client.ask_json(messages, schema, temperature=temperature, effort=effort or 'low')
        except llm.LLMError as e:
            say('  round %d: %s' % (n, e))
            if 'no model loaded' in str(e) or 'cannot reach' in str(e):
                raise
            continue
        report = gates.judge(spec, known)
        name = spec.get('name', '?') if isinstance(spec, dict) else '?'
        if report.ok:
            say('  round %d: "%s" accepted' % (n, name))
            return report.spec, report, n
        say('  round %d: "%s" refused: %s' % (n, name, '; '.join(f.split('  [')[0] for f in report.faults)[:300]))
        messages = messages + [
            {'role': 'assistant', 'content': raw},
            {'role': 'user', 'content': report.text() + '\n\nThe generator tried your description and refused it for the '
             'reasons above. Change the design so it passes, and send the whole JSON object again.'}]
    return None, report, rounds


def run(client, kind='trap', count=1, folder=None, brief='', rounds=4, effort=None, say=print):
    """Invent ``count`` pieces and save the ones that pass. Returns the saved descriptions."""
    known = library.examples() + library.load(folder)
    kept = []
    model = client.pick_model()
    for i in range(count):
        which = kind if kind != 'any' else ('trap', 'layout')[i % 2]
        say('inventing %s %d of %d with %s ...' % (which, i + 1, count, model))
        spec, report, used = invent(client, which, known, brief=brief, rounds=rounds, effort=effort, say=say)
        if spec is None:
            say('  gave up after %d rounds' % used)
            continue
        if any(p['name'] == spec['name'] for p in known):
            spec['name'] = '%s_%d' % (spec['name'][:28], len(known))
        meta = {'model': model, 'made': datetime.date.today().isoformat(), 'rounds': used,
                'grade': report.grade, 'rating': 0}
        target = library.save(spec, meta, folder)
        say('  saved %s' % target)
        spec = dict(spec, meta=meta)
        known.append(spec)
        kept.append(spec)
    return kept
