"""Command line: generate campaigns, inspect campaign files, tidy up generated ones."""
import argparse
import collections
import os
import random
import sys

from . import __version__, files, gen, paths, preview
from .gen import themes

COMMANDS = ('generate', 'inspect', 'list', 'clean', 'invent', 'library', 'rate', 'tui')
ENEMIES = ('Mook', 'Alien', 'HellEnemy', 'Vehicle')
HAZARDS = ('TrapAlien', 'WallOfGuns', 'Alarm')


def count_traps(level):
    """Rigged spots: every trigger, plus the hazards that work on their own (saws, mines, jets, turrets...)."""
    placed = sum(1 for d in level.doodads if d.type in HAZARDS or (d.type == 'Trap' and d.variation != 0))
    return len(level.triggers) + placed


def _levels_dir(arg):
    folder = arg or os.environ.get('BROFORCE_LEVELS') or paths.find_levels_dir()
    if not folder:
        sys.exit('Could not find the Broforce install. Pass --out <folder>, or set BROFORCE_DIR to the game folder.')
    return folder


def _describe(level):
    counts = collections.Counter(d.type for d in level.doodads)
    enemies = sum(counts[t] for t in ENEMIES)
    return '%-13s %3dx%-3d %3d enemies, %2d traps, %d cages, %d flags  %s' % (
        level.settings.get('theme'), level.width, level.height, enemies, count_traps(level),
        counts['Cage'], counts['CheckPoint'], level.settings.get('levelDescription') or '')


def _write_previews(campaign, folder, stem, scale):
    os.makedirs(folder, exist_ok=True)
    out = []
    for i, level in enumerate(campaign.levels):
        path = os.path.join(folder, '%s - level %d.png' % (stem, i + 1))
        preview.write(level, path, scale)
        out.append(path)
    return out


def cmd_generate(args, say=print):
    """Generate ``args.count`` campaigns; progress lines go to ``say``. Returns the paths written."""
    folder = _levels_dir(args.out)
    written = []
    for n in range(args.count):
        seed = args.seed if args.seed is not None else random.SystemRandom().randrange(10 ** 6)
        if args.seed is not None and args.count > 1:
            seed = '%s-%d' % (args.seed, n + 1)
        pieces = plan = None
        if args.library is not None or args.director is not None:
            from .director import library
            pieces = library.load(args.library or None)
            if not pieces:
                say('(the library is empty: run "brogen invent" first to give the director pieces of its own)')
        if args.director is not None:
            from .director import llm, plan as planner
            try:
                plan = planner.ask(llm.Client(args.url, args.model), args.levels, args.difficulty, pieces or (),
                                   args.director, args.effort)
            except llm.LLMError as e:
                sys.exit('The director could not plan the campaign: %s' % e)
        campaign = gen.generate_campaign(seed, levels=args.levels, difficulty=args.difficulty, theme=args.theme,
                                         length=args.length, name=args.name if args.count == 1 else None,
                                         shape=args.shape, pieces=pieces, plan=plan)
        if plan and plan.get('story'):
            campaign.description = '%s (brogen seed %s, difficulty %g)' % (plan['story'], seed, args.difficulty)
        path = files.save(campaign, folder, published=args.format == 'bfg')
        written.append(path)
        say('%s  (seed %s, difficulty %g)' % (campaign.name, seed, args.difficulty))
        if plan and plan.get('story'):
            say('  "%s"' % plan['story'])
        for i, level in enumerate(campaign.levels):
            say('  %d. %s' % (i + 1, _describe(level)))
            if getattr(level, 'pieces', None):
                counts = collections.Counter(level.pieces)
                say('       from the library: %s' % ', '.join(
                    '%s x%d' % (n, c) if c > 1 else n for n, c in sorted(counts.items())))
        say('  -> %s' % path)
        if args.preview:
            shots = _write_previews(campaign, args.preview, files.file_name(campaign.name), args.scale)
            say('  previews: %s' % os.path.dirname(shots[0]))
    section = 'PUBLISHED' if args.format == 'bfg' else 'UNPUBLISHED'
    say('In the game: Custom Campaigns, then look under %s in the local list.' % section)
    return written


def check_generate(args):
    """Refuse out-of-range generate options (SystemExit with the reason) and clamp the difficulty."""
    if not 1 <= args.levels <= 30:
        sys.exit('--levels must be between 1 and 30')
    if not 1 <= args.count <= 50:
        sys.exit('--count must be between 1 and 50')
    args.difficulty = max(1.0, min(themes.MAX_DIFFICULTY, args.difficulty))


def cmd_tui(args):
    try:
        from . import tui
    except ImportError as e:
        sys.exit('The text UI needs the "textual" package (%s). Install it with:  pip install textual' % e)
    tui.run(args)


def _client(args):
    from .director import llm
    return llm.Client(args.url, args.model)


def cmd_invent(args):
    from .director import invent, llm
    try:
        kept = invent.run(_client(args), args.kind, args.count, args.library, args.brief or '', args.rounds, args.effort,
                          tier=args.difficulty)
    except llm.LLMError as e:
        sys.exit(str(e))
    print('%d of %d kept. Use them with:  python -m brogen generate --library' % (len(kept), args.count))


def cmd_library(args):
    from .director import gates, library
    mine = library.load(args.library)
    if args.show:
        piece = next((p for p in mine + library.examples() if p['name'] == args.show), None)
        if piece is None:
            sys.exit('No piece called %s' % args.show)
        import json
        spec = {k: v for k, v in piece.items() if k != 'meta'}
        tier = library.difficulty(piece) if piece in mine else library.classify(spec)
        print(json.dumps(spec, indent=2))
        print('Difficulty %d (%s)' % (tier, library.DIFFICULTIES[tier]))
        print(gates.judge(spec, tier=tier).text())
        return
    for title, pieces, invented in (('Invented (%s)' % (args.library or library.default_dir()), mine, True),
                                    ('Shipped examples (already built into the generator)', library.examples(), False)):
        print(title)
        for p in pieces:
            meta = p.get('meta', {})
            tier = library.difficulty(p) if invented else library.classify(p)
            print('  %-7s %-6s %-24s %+d  %s' % (p['kind'], library.DIFFICULTIES[tier], p['name'], meta.get('rating', 0),
                                              p['idea'][:84]))
        if not pieces:
            print('  (none)')


def cmd_rate(args):
    from .director import library
    try:
        meta = library.rate(args.name, 1 if args.verdict == 'up' else -1, args.library)
    except (OSError, ValueError):
        sys.exit('No invented piece called %s' % args.name)
    print('%s is now rated %+d%s' % (args.name, meta['rating'], ' and retired' if meta.get('retired') else ''))


def cmd_inspect(args):
    header, campaign, verdict = files.load(args.file)
    info = files.read_header(args.file)
    print('%s  by %s  (%s levels)' % (info['name'], info['author'] or '?', info['length']))
    if info['description']:
        print('  ' + info['description'])
    if verdict is not None:
        print('  published file, checksum %s' % ('valid' if verdict else 'INVALID'))
    for i, level in enumerate(campaign.levels):
        print('  %d. %s' % (i + 1, _describe(level)))
    if args.preview:
        stem = files.file_name(os.path.splitext(os.path.basename(args.file))[0])
        shots = _write_previews(campaign, args.preview, stem, args.scale)
        print('  previews: %s' % os.path.dirname(shots[0]))


def cmd_list(args):
    folder = _levels_dir(args.out)
    found = files.generated(folder)
    for path in found:
        info = files.read_header(path)
        print('%-40s %s levels  %s' % (os.path.basename(path), info['length'], info['description']))
    print('%d generated campaign(s) in %s' % (len(found), folder))


def cmd_clean(args):
    folder = _levels_dir(args.out)
    found = files.generated(folder)
    for path in found:
        if args.dry_run:
            print('would remove %s' % path)
        else:
            os.remove(path)
            print('removed %s' % path)
    if not found:
        print('No generated campaigns in %s' % folder)


def _model_args(p):
    p.add_argument('--url', help='the local model server (default: $BROGEN_LLM_URL or http://127.0.0.1:9931)')
    p.add_argument('--model', help='model name to ask for (default: the one the server has loaded)')
    p.add_argument('--effort', choices=('low', 'medium', 'high'),
                   help='how hard the model should think (default low; more is slower and can run out of room)')


def build_parser():
    p = argparse.ArgumentParser(prog='brogen', description='Procedural campaign generator for Broforce.')
    p.add_argument('--version', action='version', version='brogen ' + __version__)
    sub = p.add_subparsers(dest='command')

    g = sub.add_parser('generate', help='generate campaigns into the game\'s Levels folder (the default command)')
    g.add_argument('-n', '--levels', type=int, default=5, help='levels per campaign (default 5)')
    g.add_argument('-s', '--seed', help='seed; the same seed and options always give the same campaign')
    g.add_argument('-d', '--difficulty', type=float, default=3.0,
                   help='1 gentle, 5 brutal, 10 merciless; it rises through the campaign (default 3)')
    g.add_argument('-t', '--theme', choices=sorted(themes.THEMES), help='use one theme for every level')
    g.add_argument('--shape', choices=sorted(gen.SHAPES),
                   help='use one level shape for every level (default: a mix): ascent = climb to a summit, '
                        'descent = drop through a mountain, sprawl = multi-storey complex, overland = open country')
    g.add_argument('-l', '--length', choices=gen.SIZES, default='medium', help='level size (default medium)')
    g.add_argument('-c', '--count', type=int, default=1, help='how many campaigns to generate (default 1)')
    g.add_argument('--name', help='campaign name (default: generated from the seed)')
    g.add_argument('-o', '--out', help='output folder (default: the Levels folder of the detected Broforce install)')
    g.add_argument('--format', choices=('bfg', 'bfc'), default='bfg',
                   help='bfg = published form (default); bfc = unpublished form, which the in-game editor can open')
    g.add_argument('--preview', metavar='DIR', help='also write a PNG map of every level into DIR')
    g.add_argument('--scale', type=int, default=8, help='preview pixels per block (default 8)')
    g.add_argument('--library', nargs='?', const='', metavar='DIR',
                   help='also use the pieces the director invented (default folder: library/)')
    g.add_argument('--director', nargs='?', const='', metavar='BRIEF',
                   help='let the local model plan the campaign (themes, shapes, featured pieces); '
                        'optionally say what you want, e.g. --director "a long way down into hell"')
    _model_args(g)
    g.set_defaults(func=cmd_generate)

    v = sub.add_parser('invent', help='have the local model invent new traps and room layouts for the library')
    v.add_argument('kind', nargs='?', choices=('trap', 'layout', 'any'), default='any')
    v.add_argument('-n', '--count', type=int, default=1, help='how many to invent (default 1)')
    v.add_argument('-d', '--difficulty', type=int, choices=(1, 2, 3), default=2,
                   help='1 easy (beaten on reflexes, used in every level), 2 hard (only reading the warning gets you '
                        'through; levels from difficulty 3), 3 deadly (no survival checks; levels from difficulty 5). '
                        'Default 2')
    v.add_argument('--brief', help='what you would like, in your own words')
    v.add_argument('--rounds', type=int, default=4, help='tries the model gets at fixing a refused piece (default 4)')
    v.add_argument('--library', metavar='DIR', help='where invented pieces are kept (default: library/)')
    _model_args(v)
    v.set_defaults(func=cmd_invent)

    lib = sub.add_parser('library', help='list the pieces in the library')
    lib.add_argument('--show', metavar='NAME', help='print one piece, a picture of it in a test room, and its gate report')
    lib.add_argument('--library', metavar='DIR')
    lib.set_defaults(func=cmd_library)

    r = sub.add_parser('rate', help='rate an invented piece after playing: up = more of it, down = less (three downs retire it)')
    r.add_argument('name')
    r.add_argument('verdict', choices=('up', 'down'))
    r.add_argument('--library', metavar='DIR')
    r.set_defaults(func=cmd_rate)

    i = sub.add_parser('inspect', help='summarize a campaign file (.bfg or .bfc)')
    i.add_argument('file')
    i.add_argument('--preview', metavar='DIR', help='write a PNG map of every level into DIR')
    i.add_argument('--scale', type=int, default=8)
    i.set_defaults(func=cmd_inspect)

    ls = sub.add_parser('list', help='list the campaigns this tool generated')
    ls.add_argument('-o', '--out', help='folder to look in (default: the game\'s Levels folder)')
    ls.set_defaults(func=cmd_list)

    c = sub.add_parser('clean', help='delete the campaigns this tool generated (nothing else is touched)')
    c.add_argument('-o', '--out', help='folder to clean (default: the game\'s Levels folder)')
    c.add_argument('--dry-run', action='store_true', help='only show what would be removed')
    c.set_defaults(func=cmd_clean)

    t = sub.add_parser('tui', help='open the text UI: generate, browse and clean campaigns, run the director')
    t.add_argument('-o', '--out', help='Levels folder to use (default: the detected Broforce install)')
    t.add_argument('--library', metavar='DIR', help='where invented pieces are kept (default: library/)')
    _model_args(t)
    t.set_defaults(func=cmd_tui)
    return p


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or (argv[0] not in COMMANDS and argv[0] not in ('-h', '--help', '--version')):
        argv.insert(0, 'generate')
    args = build_parser().parse_args(argv)
    if args.command == 'generate':
        check_generate(args)
    args.func(args)


if __name__ == '__main__':
    main()
