"""Generator invariants: every level must satisfy the rules the game relies on to load, start and end."""
import os
import random
import tempfile
import unittest

from brogen import _enums, cli, container, files, gen
from brogen.gen import populate, rules, themes
from brogen.gen.builder import BRIDGES, PASSABLE
from brogen.level import BACKGROUND_TYPES, EMPTY, Campaign, Level

UNITS = ('Mook', 'Alien', 'HellEnemy', 'PureEvil')
ON_FLOOR = UNITS + ('CheckPoint', 'SpawnPoint', 'Crate', 'AmmoCrate', 'MookDoor', 'Vehicle')
GAMEPLAY = ON_FLOOR + ('Cage', 'Door')
ENCLOSED = ('ascent', 'descent')


def solid(level, x, y):
    if y < 0 or x < 0 or x >= level.width:
        return True
    if y >= level.height:
        return False
    return level.fg[x][y] not in PASSABLE


def sample_levels(count=56):
    """A spread of shapes, themes, difficulties and sizes: [(shape, theme, difficulty, level)]."""
    out = []
    theme_names = sorted(themes.THEMES)
    shapes = sorted(gen.SHAPES)
    for i in range(count):
        shape = shapes[i % len(shapes)]
        theme = theme_names[(i // len(shapes) + i) % len(theme_names)]
        d = 1.0 + (i % 6)
        out.append((shape, theme, d, gen.generate_level('t%d' % i, theme, d, shape, gen.SIZES[i % 3])))
    return out


class LevelRulesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.levels = sample_levels()

    def each(self):
        """The sample levels; ``self.where`` names the current one for failure messages."""
        for shape, theme, d, level in self.levels:
            self.where = '%s theme=%s difficulty=%g size=%dx%d' % (shape, theme, d, level.width, level.height)
            self.shape = shape
            yield level

    def _formatMessage(self, msg, standardMsg):
        return '%s [%s]' % (super()._formatMessage(msg, standardMsg), getattr(self, 'where', ''))

    def test_valid_names_and_layers(self):
        for level in self.each():
            level.validate()
            self.assertTrue(32 <= level.width <= 384 and 32 <= level.height <= 256)
            for col in level.fg:
                self.assertFalse(BACKGROUND_TYPES & set(col))
            for col in level.bg:
                self.assertTrue(set(col) <= BACKGROUND_TYPES | {EMPTY})

    def test_nothing_indestructible(self):
        # Steel is the only block the players cannot blast through, so it must never appear
        for level in self.each():
            self.assertFalse(any('Steel' in col for col in level.fg))

    def test_start(self):
        # the game sets the players down at column 5 on the ground it finds by scanning column 0 from the top
        for level in self.each():
            row = rules.start_row(level)
            self.assertIsNotNone(row)
            for x in range(9):
                self.assertNotEqual(level.fg[x][row], EMPTY)
                self.assertTrue(all(level.fg[x][y] in PASSABLE for y in range(row + 1, row + 4)))
            self.assertFalse([d for d in level.doodads if d.type in UNITS and d.x < 9 and abs(d.y - row) < 8])
            spawns = [d for d in level.doodads if d.type == 'SpawnPoint']
            if self.shape in ENCLOSED:
                # inside a mountain there is no sky to arrive from: the players appear at a spawn point
                self.assertEqual(level.settings['heroSpawnMode'], 'Auto')
                self.assertEqual([(d.y, d.variation) for d in spawns], [(row + 1, 1)])
            else:
                self.assertIn(level.settings['heroSpawnMode'], ('Helicopter', 'Truck'))
                self.assertFalse(spawns)
                for x in range(9):
                    self.assertTrue(all(level.fg[x][y] == EMPTY for y in range(row + 1, level.height)))

    def test_ending(self):
        # a flag with a living boss within four blocks is the final flag; raising it calls the helicopter
        for level in self.each():
            bosses = [d for d in level.doodads if d.type == 'PureEvil']
            self.assertEqual(len(bosses), 1)
            boss = bosses[0]
            self.assertIn(boss.variation, (0, 2))  # variation 1 does not count as a boss for the flag
            flags = [d for d in level.doodads if d.type == 'CheckPoint']
            close = [f for f in flags if abs(f.x - boss.x) + abs(f.y - boss.y) < 4]
            self.assertEqual(len(close), 1)
            final = close[0]
            self.assertTrue(all(level.fg[final.x][y] == EMPTY for y in range(final.y, level.height)))
            self.assertFalse(level.settings['onlyTriggersCanWinLevel'])
            # every other flag is far enough from the boss to stay an ordinary checkpoint
            for f in flags:
                if f is not final:
                    self.assertGreater(abs(f.x - boss.x) + abs(f.y - boss.y), 8)

    def test_units_and_props_stand_on_something(self):
        for level in self.each():
            for d in level.doodads:
                if d.type in ON_FLOOR:
                    self.assertTrue(0 <= d.x < level.width and 0 < d.y < level.height, d)
                    self.assertEqual(level.fg[d.x][d.y], EMPTY, d)
                    self.assertTrue(solid(level, d.x, d.y - 1), d)

    def test_cages(self):
        # 2x2, anchored at the top-left cell, hanging on solid ground two rows below the anchor
        for level in self.each():
            for c in (d for d in level.doodads if d.type == 'Cage'):
                for dx, dy in populate.CAGE_CELLS:
                    self.assertEqual(level.fg[c.x + dx][c.y + dy], EMPTY, c)
                self.assertTrue(solid(level, c.x, c.y - 2) and solid(level, c.x + 1, c.y - 2), c)

    def test_doors_sit_in_two_high_doorways(self):
        for level in self.each():
            for d in level.doodads:
                if d.type == 'Door':
                    self.assertEqual(level.fg[d.x][d.y], EMPTY, d)
                    self.assertEqual(level.fg[d.x][d.y + 1], EMPTY, d)
                    self.assertTrue(solid(level, d.x, d.y - 1) and solid(level, d.x, d.y + 2), d)

    def test_no_two_gameplay_doodads_share_a_cell(self):
        for level in self.each():
            seen = {}
            for d in level.doodads:
                if d.type not in GAMEPLAY:
                    continue
                cells = [(d.x + dx, d.y + dy) for dx, dy in populate.CAGE_CELLS] if d.type == 'Cage' else [(d.x, d.y)]
                for cell in cells:
                    self.assertNotIn(cell, seen, '%r overlaps %r' % (d, seen.get(cell)))
                    seen[cell] = d

    def test_checkpoints_and_rescues(self):
        for level in self.each():
            flags = [d for d in level.doodads if d.type == 'CheckPoint']
            self.assertGreaterEqual(len(flags), 2)
            self.assertTrue([d for d in level.doodads if d.type == 'Cage'])

    def test_vertical_shapes_use_the_height(self):
        for level in self.each():
            if self.shape in ENCLOSED:
                self.assertGreater(level.height, level.width)
                ys = [d.y for d in level.doodads if d.type == 'Mook']
                self.assertGreater(max(ys) - min(ys), level.height * 0.4)  # the map includes open sky on top
            elif self.shape == 'sprawl':
                ys = [d.y for d in level.doodads if d.type == 'Mook']
                self.assertGreater(max(ys) - min(ys), 20)


class ScalingTest(unittest.TestCase):
    def test_difficulty_scales_enemy_count(self):
        def enemies(shape, d):
            total = 0
            for seed in range(8):
                level = gen.generate_level('scale%d' % seed, 'Jungle', d, shape, 'medium')
                total += sum(1 for x in level.doodads if x.type in ('Mook', 'Alien', 'Vehicle'))
            return total

        for shape in gen.SHAPES:
            self.assertGreater(enemies(shape, 5.0), enemies(shape, 1.0) * 1.4, shape)


class DeterminismTest(unittest.TestCase):
    def test_same_seed_same_bytes(self):
        a = gen.generate_campaign(1234, levels=4, difficulty=3).to_xml()
        b = gen.generate_campaign(1234, levels=4, difficulty=3).to_xml()
        c = gen.generate_campaign(1235, levels=4, difficulty=3).to_xml()
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)

    def test_campaign_shape(self):
        c = gen.generate_campaign('shape', levels=6, difficulty=2)
        self.assertEqual(len(c.levels), 6)
        self.assertEqual(c.author, files.AUTHOR)
        seq = [lv.settings['theme'] for lv in c.levels]
        self.assertTrue(all(a != b for a, b in zip(seq, seq[1:])))
        one = gen.generate_campaign('shape', levels=3, theme='Desert', shape='ascent')
        self.assertEqual({lv.settings['theme'] for lv in one.levels}, {'Desert'})
        self.assertTrue(all(lv.height > lv.width for lv in one.levels))


class StartRuleTest(unittest.TestCase):
    """rules.start_row mirrors the game's scan of column 0."""

    def column(self, cells):
        level = Level(12, len(cells))
        level.fg[0] = ['Earth' if c == '#' else EMPTY for c in cells]  # bottom row first
        return rules.start_row(level)

    def test_open_ground(self):
        self.assertEqual(self.column('###...'), 2)

    def test_chamber_under_solid_rock(self):
        self.assertEqual(self.column('##...####'), 1)

    def test_upper_gap_wins(self):
        # any opening higher up in column 0 would steal the start, which is why the generator plugs it
        self.assertEqual(self.column('##...##..#'), 6)

    def test_no_air(self):
        self.assertIsNone(self.column('#####'))


class PaletteTest(unittest.TestCase):
    def test_every_name_exists_in_the_game(self):
        for name in themes.THEMES:
            pal = themes.make_palette(random.Random(1), name)
            self.assertIn(name, _enums.LevelTheme)
            terrain = [pal.ground, pal.ground_bg, pal.ladder, pal.bridge, pal.platform, pal.scaffold, pal.roof, pal.cover]
            terrain += [t for t in (pal.cap, pal.hazard_floor) if t]
            terrain += [t for t, _ in pal.rocks] + [t for trio, _ in pal.buildings for t in trio]
            terrain += list(pal.hut or ())
            for t in terrain:
                self.assertIn(t, _enums.TerrainType, '%s: %s' % (name, t))
            self.assertIn(pal.ground_bg, BACKGROUND_TYPES)
            self.assertTrue(all(trio[2] in BACKGROUND_TYPES for trio, _ in pal.buildings))
            self.assertIn(pal.bridge, BRIDGES)
            for group, enum in ((pal.weather, _enums.WeatherType), (pal.music, _enums.MusicType),
                                (pal.ambience, _enums.AmbienceType), (pal.rain, _enums.RainType)):
                for value, _ in group:
                    self.assertIn(value, enum, name)
            for kind, _, _, _ in pal.extra_enemies + pal.cave_enemies:
                self.assertIn(kind, _enums.DoodadType)
            for rule in pal.decor['parallax'] + pal.decor['scenery']:
                self.assertIn(rule[0], _enums.DoodadType)
            for key in ('windows', 'fence'):
                if pal.decor.get(key):
                    self.assertIn(pal.decor[key][0], _enums.DoodadType)


class FilesTest(unittest.TestCase):
    def test_both_formats_read_back(self):
        campaign = gen.generate_campaign('files', levels=2)
        xml = campaign.to_xml()
        for published in (True, False):
            raw = files.campaign_bytes(campaign, published)
            header, body, verdict = container.unpack(raw, published)
            self.assertEqual(body, xml)
            self.assertEqual(verdict, True if published else None)
            self.assertIn('<author>brogen</author>', header)
            self.assertIn('<length>2</length>', header)
            self.assertIn('<hasTimeScoreBoard>false</hasTimeScoreBoard>', header)
            self.assertIn('<hasBrotalityScoreboard>false</hasBrotalityScoreboard>', header)
            self.assertIn('<gameMode>Campaign</gameMode>', header)
            self.assertEqual(Campaign.from_xml(body).to_xml(), xml)

    def test_save_replaces_own_files_only(self):
        campaign = gen.generate_campaign('save', levels=1, name='Shared Name')
        with tempfile.TemporaryDirectory() as folder:
            foreign = os.path.join(folder, 'Shared Name.bfg')
            with open(foreign, 'wb') as f:
                f.write(b'<CampaignHeader><name>Shared Name</name><author>someone</author></CampaignHeader>\x1fdata')
            first = files.save(campaign, folder)
            self.assertNotEqual(os.path.normcase(first), os.path.normcase(foreign))
            self.assertEqual(files.save(campaign, folder), first)  # our own file is replaced in place
            with open(foreign, 'rb') as f:
                self.assertTrue(f.read().endswith(b'data'))
            self.assertEqual(files.generated(folder), [first])
            _, loaded, verdict = files.load(first)
            self.assertTrue(verdict)
            self.assertEqual(loaded.to_xml(), campaign.to_xml())

    def test_cli_round_trip(self):
        with tempfile.TemporaryDirectory() as folder:
            cli.main(['-s', '5', '-n', '2', '-o', folder, '--preview', os.path.join(folder, 'png')])
            made = files.generated(folder)
            self.assertEqual(len(made), 1)
            shots = os.listdir(os.path.join(folder, 'png'))
            self.assertEqual(len(shots), 2)
            with open(os.path.join(folder, 'png', shots[0]), 'rb') as f:
                self.assertEqual(f.read(8), b'\x89PNG\r\n\x1a\n')
            cli.main(['inspect', made[0]])
            cli.main(['clean', '-o', folder, '--dry-run'])
            self.assertEqual(len(files.generated(folder)), 1)
            cli.main(['clean', '-o', folder])
            self.assertEqual(files.generated(folder), [])
            cli.main(['--shape', 'descent', '-s', '9', '-n', '1', '-o', folder])
            _, loaded, _ = files.load(files.generated(folder)[0])
            self.assertGreater(loaded.levels[0].height, loaded.levels[0].width)


if __name__ == '__main__':
    unittest.main()
