"""Command line: generate campaigns, inspect campaign files, tidy up generated ones."""
import argparse
import collections
import os
import random
import sys

from . import __version__, files, gen, paths, preview
from .gen import themes

COMMANDS = ('generate', 'inspect', 'list', 'clean')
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


def cmd_generate(args):
    folder = _levels_dir(args.out)
    for n in range(args.count):
        seed = args.seed if args.seed is not None else random.SystemRandom().randrange(10 ** 6)
        if args.seed is not None and args.count > 1:
            seed = '%s-%d' % (args.seed, n + 1)
        campaign = gen.generate_campaign(seed, levels=args.levels, difficulty=args.difficulty, theme=args.theme,
                                         length=args.length, name=args.name if args.count == 1 else None,
                                         shape=args.shape)
        path = files.save(campaign, folder, published=args.format == 'bfg')
        print('%s  (seed %s, difficulty %g)' % (campaign.name, seed, args.difficulty))
        for i, level in enumerate(campaign.levels):
            print('  %d. %s' % (i + 1, _describe(level)))
        print('  -> %s' % path)
        if args.preview:
            shots = _write_previews(campaign, args.preview, files.file_name(campaign.name), args.scale)
            print('  previews: %s' % os.path.dirname(shots[0]))
    section = 'PUBLISHED' if args.format == 'bfg' else 'UNPUBLISHED'
    print('In the game: Custom Campaigns, then look under %s in the local list.' % section)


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


def build_parser():
    p = argparse.ArgumentParser(prog='brogen', description='Procedural campaign generator for Broforce.')
    p.add_argument('--version', action='version', version='brogen ' + __version__)
    sub = p.add_subparsers(dest='command')

    g = sub.add_parser('generate', help='generate campaigns into the game\'s Levels folder (the default command)')
    g.add_argument('-n', '--levels', type=int, default=5, help='levels per campaign (default 5)')
    g.add_argument('-s', '--seed', help='seed; the same seed and options always give the same campaign')
    g.add_argument('-d', '--difficulty', type=float, default=3.0,
                   help='1 gentle .. 5 brutal; it rises through the campaign (default 3)')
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
    g.set_defaults(func=cmd_generate)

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
    return p


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or (argv[0] not in COMMANDS and argv[0] not in ('-h', '--help', '--version')):
        argv.insert(0, 'generate')
    args = build_parser().parse_args(argv)
    if args.command == 'generate':
        if not 1 <= args.levels <= 30:
            sys.exit('--levels must be between 1 and 30')
        if not 1 <= args.count <= 50:
            sys.exit('--count must be between 1 and 50')
        args.difficulty = max(1.0, min(5.0, args.difficulty))
    args.func(args)


if __name__ == '__main__':
    main()
