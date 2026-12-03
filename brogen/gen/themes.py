"""Theme palettes: which blocks, enemies, decorations and mood settings go with each level theme.

Block choices follow two sources: the game's loader (which block each terrain name becomes, and that
Steel is the only block that cannot be destroyed) and what community levels pair with each theme.
Only blocks seen working across themes are used for load-bearing terrain; theme-specific blocks are
limited to the theme they were observed in.
"""


class Palette:
    def __init__(self, rng, spec):
        self.rng = rng
        self.theme = spec['theme']
        self.ground = spec['ground']
        self.cap = spec.get('cap')                    # optional surface block for streets and plazas
        self.rocks = spec['rocks']                    # [(terrain, weight)] blobs inside the ground
        self.rock = spec['rocks'][0][0] if spec['rocks'] else spec['ground']
        self.ground_bg = spec['ground_bg']
        self.buildings = spec['buildings']            # [((wall, floor, backdrop), weight)]
        self.ladder = spec.get('ladder', 'Ladder')
        self.bridge = spec.get('bridge', 'Bridge')
        self.platform = spec.get('platform', 'Bridge2')
        self.scaffold = spec.get('scaffold', 'HutScaffolding')
        self.roof = spec.get('roof', 'Roof')
        self.cover = spec.get('cover', 'Sandbag')
        self.hut = spec.get('hut')                    # (wall/roof block, backdrop) or None when huts do not fit
        self.doors = spec.get('doors', [(0, 4), (1, 1)])
        self.hazard_floor = spec.get('hazard_floor')  # e.g. quicksand at the bottom of pits
        self.weather = spec['weather']
        self.music = spec['music']
        self.ambience = spec['ambience']
        self.rain = spec.get('rain', [('None', 1)])
        self.mook_bias = spec.get('mook_bias', {})    # variation -> weight multiplier
        self.extra_enemies = spec.get('extra_enemies', [])  # [(type, variation, weight, min_difficulty)]
        self.cave_enemies = spec.get('cave_enemies', [])
        self.decor = spec.get('decor', {})
        # the level's mix, adjusted by a mutator
        self.mutator = None
        self.unlocked = set()      # enemy variations available regardless of difficulty
        self.density = 1.0         # enemy count multiplier
        self.tier = 0.0            # shift applied to difficulty when choosing enemy types
        self.difficulty = 0.0      # the level's own difficulty, before any local push (set by maybe_mutate)
        self.vehicles = 1.0
        self.barrels = 1.0
        self.mines = 0.0
        self.set_building()

    def apply_mutator(self, name, settings):
        self.mutator = name
        bias = dict(self.mook_bias)
        for var, mult in settings.get('bias', {}).items():
            bias[var] = bias.get(var, 1.0) * mult
        self.mook_bias = bias
        self.unlocked = set(settings.get('unlock', ()))
        self.density = settings.get('density', 1.0)
        self.tier = settings.get('tier', 0.0)
        self.vehicles = settings.get('vehicles', 1.0)
        self.barrels = settings.get('barrels', 1.0)
        self.mines = settings.get('mines', 0.0)
        if settings.get('aliens'):
            self.extra_enemies = self.extra_enemies + [('Alien', 0, 2.5, 0.0), ('Alien', 1, 1.5, 0.0),
                                                       ('Alien', 2, 0.5, 3.0)]
            self.cave_enemies = [('Alien', 0, 2.0, 0.0), ('Alien', 1, 1.0, 0.0)]

    def pick(self, weighted):
        """Choose from [(value, weight)]."""
        total = sum(w for _, w in weighted)
        r = self.rng.random() * total
        for value, w in weighted:
            r -= w
            if r <= 0:
                return value
        return weighted[-1][0]

    def set_building(self):
        """Choose the wall, floor and backdrop blocks for the next structure."""
        self.wall, self.floor, self.wall_bg = self.pick(self.buildings)


CONCRETE = ('Bunker', 'Bunker', 'BackgroundBunker')
BRICK = ('Stone', 'Stone', 'BackgroundStone')
VAULT = ('Vault', 'Vault', 'BackgroundVault')
FACTORY = ('Stone', 'Bunker', 'BackgroundFactory')

THEMES = {
    'Jungle': dict(
        theme='Jungle', ground='Earth', rocks=[('CaveRock', 3), ('Stone', 1)], ground_bg='BackgroundEarth',
        buildings=[(CONCRETE, 5), (BRICK, 2)], hut=('ThatchRoof', 'WoodBackground'),
        weather=[('Day', 5), ('Overcast', 1), ('Night', 1)], music=[('Default', 3), ('JungleBlueSky', 2)],
        ambience=[('Jungle', 1)], rain=[('None', 6), ('Drizzle', 1)],
        mook_bias={15: 2.0}, cave_enemies=[('Mook', 15, 1.0, 1.0)],
    ),
    'Forest': dict(
        theme='Forest', ground='Earth', rocks=[('CaveRock', 5), ('Stone', 1)], ground_bg='BackgroundEarth',
        buildings=[(CONCRETE, 4), (VAULT, 2), (FACTORY, 1)],
        weather=[('Overcast', 3), ('Night', 3), ('Day', 1)], music=[('Factory', 2), ('JungleBlueSky', 2), ('Default', 1)],
        ambience=[('HeavyRain', 2), ('Rain', 1), ('Jungle', 1)], rain=[('Raining', 2), ('Drizzle', 1), ('None', 1)],
    ),
    'City': dict(
        theme='City', ground='CaveEarth', cap='CityRoad', rocks=[('Stone', 3), ('CaveRock', 2)], ground_bg='BackgroundEarth',
        buildings=[(BRICK, 3), (VAULT, 3), (CONCRETE, 2), (FACTORY, 2)], ladder='MetalLadder', bridge='MetalBridge',
        weather=[('Night', 2), ('Overcast', 2), ('Day', 2), ('Burning', 1)], music=[('Default', 3), ('Factory', 1)],
        ambience=[('City', 1)],
    ),
    'Desert': dict(
        theme='Desert', ground='DesertEarth', rocks=[('DesertCaveRock', 4), ('CaveRock', 1)],
        ground_bg='DesertBackgroundEarth',
        buildings=[(('DesertBrick', 'DesertBrick', 'DesertBackgroundBrick'), 4),
                   (('SacredTemple', 'SacredTemple', 'BackgroundStone'), 2)],
        ladder='DesertLadder', hut=('ThatchRoof', 'WoodBackground'), hazard_floor='Quicksand',
        weather=[('Day', 5), ('Night', 1)], music=[('Desert', 3), ('Default', 1)], ambience=[('Desert', 1)],
        mook_bias={15: 1.5}, cave_enemies=[('Mook', 15, 1.0, 1.0)],
    ),
    'BurningJungle': dict(
        theme='BurningJungle', ground='Earth', rocks=[('CaveRock', 4), ('Stone', 1)], ground_bg='BackgroundEarth',
        buildings=[(CONCRETE, 4), (VAULT, 2)],
        weather=[('Burning', 4), ('Overcast', 1)], music=[('JungleRedSky', 3), ('Default', 1)],
        ambience=[('BurningJungle', 1)],
        extra_enemies=[('Alien', 0, 0.8, 3.0), ('Alien', 1, 0.6, 3.5)],
        cave_enemies=[('Alien', 0, 2.0, 2.5), ('Alien', 1, 1.0, 3.0)],
    ),
    'Hell': dict(
        theme='Hell', ground='HellEarth', rocks=[('HellRock', 5), ('Bones', 1), ('Skulls', 1)],
        ground_bg='BackgroundEarth', buildings=[(BRICK, 1)], hut=None, bridge='Bridge2',
        weather=[('Burning', 3), ('Overcast', 1)], music=[('Hell', 3), ('Default', 1)], ambience=[('Hell', 2), ('HellFire', 1)],
        # hell hounds, undead (walking, and lying in wait), boomers, undead bombers, warlocks, brutes
        extra_enemies=[('HellEnemy', 0, 3.0, 1.0), ('HellEnemy', 1, 2.5, 1.0), ('HellEnemy', 2, 2.0, 1.0),
                       ('HellEnemy', 4, 1.0, 2.0), ('HellEnemy', 5, 1.2, 2.0), ('HellEnemy', 3, 0.8, 2.5),
                       ('HellEnemy', 6, 1.0, 2.5), ('HellEnemy', 11, 0.4, 4.0)],
    ),
    'America': dict(
        theme='America', ground='CaveEarth', rocks=[('Stone', 3), ('CaveRock', 2)], ground_bg='BackgroundEarth',
        buildings=[(VAULT, 4), (BRICK, 3)],
        weather=[('Day', 2), ('Overcast', 2), ('Burning', 1), ('Night', 1)], music=[('Default', 2), ('BroforceDrums', 1)],
        ambience=[('City', 1)],
    ),
}

# how often each theme comes up when the choice is left to the generator
THEME_WEIGHTS = [('Jungle', 5), ('Forest', 4), ('City', 4), ('Desert', 4), ('BurningJungle', 2), ('Hell', 1.5),
                 ('America', 2)]

# Mook variations: (variation, weight, difficulty at which it starts to appear)
MOOKS = [
    (0, 10.0, 0.0),   # rifleman
    (1, 2.0, 1.0),    # suicide bomber
    (4, 0.3, 1.0),    # scout (does not fight: runs for an alarm)
    (3, 1.6, 1.5),    # bruiser
    (5, 1.6, 1.5),    # attack dog
    (2, 1.2, 2.0),    # riot shield
    (18, 0.15, 1.5),  # treasure carrier
    (7, 1.2, 2.5),    # grenadier
    (16, 0.5, 2.5),   # alarmist
    (8, 1.0, 3.0),    # bazooka
    (9, 0.8, 3.5),    # ninja
    (17, 1.0, 3.5),   # strong mook
    (10, 0.7, 3.5),   # jetpack
    (6, 0.6, 4.0),    # armoured
    (19, 0.6, 4.0),   # strong bruiser
    (23, 0.5, 4.0),   # suicide bruiser
    (14, 0.4, 4.5),   # jetpack bazooka
    (20, 0.4, 4.5),   # elite bruiser
    (22, 0.3, 4.5),   # mech
]
# Mutators give a level its own flavour: (name, difficulty at which it can appear, settings).
MUTATORS = [
    ('Kamikaze Rush', 1.0, dict(bias={1: 4.0, 23: 3.0}, unlock=(1,))),
    ('Dog Pack', 1.0, dict(bias={5: 5.0}, unlock=(5,))),
    ('Shield Wall', 1.5, dict(bias={2: 5.0}, unlock=(2,))),
    ('Heavy Weapons', 2.0, dict(bias={3: 3.0, 8: 2.5, 7: 2.0}, unlock=(3, 7, 8), density=0.85)),
    ('Armoured Column', 2.0, dict(vehicles=3.5)),
    ('Powder Keg', 1.0, dict(barrels=3.0)),
    ('Minefield', 2.0, dict(mines=1.0)),
    ('Horde', 1.0, dict(density=1.45, tier=-0.8)),
    ('Elite Guard', 2.0, dict(density=0.7, tier=1.0)),
    ('Air Raid', 3.0, dict(bias={10: 4.0, 14: 3.0}, unlock=(10, 14))),
    ('Ninja Ambush', 2.5, dict(bias={9: 6.0}, unlock=(9,))),
    ('Infestation', 2.0, dict(aliens=True)),
]
# themes whose art set is known to include the alien enemies
ALIEN_THEMES = frozenset(['Jungle', 'Forest', 'City', 'Desert', 'BurningJungle', 'America'])

# Who goes on ledges. Riflemen only see along their own floor, so the threat from above comes from
# grenadiers (lob downward), bombers (run off the edge), jetpacks and rockets.
PERCH_MOOKS = [(7, 3.0, 1.5), (1, 2.0, 1.0), (0, 2.0, 0.0), (8, 1.0, 2.5), (10, 1.0, 3.0)]
# ground vehicles: (variation, weight, difficulty)
VEHICLES = [(2, 3.0, 2.0), (0, 1.5, 3.5), (8, 1.0, 4.0), (5, 0.8, 4.0), (9, 0.8, 3.0)]


# Backdrop layers: (doodad type, variations, columns past each map edge, column spacing, rows above the
# route, wobble amplitude). Spacing and offsets are the ones the game's own generator uses; the layers
# deliberately run past both edges of the map.
def _hills(near, mid, far):
    return [('Parallax1', near, 14, 12, 1, 3.1), ('Parallax2', mid, 22, 14, 4, 2.4), ('Parallax3', far, 22, 18, 8, 2.6)]


# Scenery: (doodad type, variations, one per this many candidate cells, rows above the ground block,
# where). 'ground' is open outdoor ground, 'indoor' the floor of a room, 'roof' a rooftop terrace and
# 'ceiling' the top row of a room. Variation numbers index the theme's prefab arrays, read from the
# game's asset bundles; the comments name what they are.
DECOR = {
    'Jungle': dict(
        parallax=_hills((0, 1, 2), (0, 1), (0, 1, 2)),
        scenery=[('Tree', (0, 1, 2, 3, 4, 5), 10, 0, 'ground'), ('TreeBackground', (0, 1, 2, 3, 4, 5), 5, 0, 'ground'),
                 ('TreeBushBackground', (0, 1, 2, 3), 12, 1, 'ground'), ('TreeBushForeground', (0, 1), 20, 1, 'ground'),
                 ('TreeBushes', (0, 1, 2, 3, 4, 5, 6), 14, 1, 'ground'),
                 ('OutdoorDoodad', (0, 1, 3, 4, 7), 24, 1, 'ground'),            # dead mook, skulls on spikes
                 ('TreeFoliageBackground', (0, 1, 2, 7, 8, 9), 6, 2, 'ground'),   # tree clumps, village huts
                 ('IndoorDoodad', (2, 3, 4, 5, 7), 9, 0, 'indoor'),               # pots, bottles, skull pile
                 ('HangingDoodads', (1, 2), 30, 0, 'ceiling')],                   # vines, brazier
        windows=('BackgroundWindowStone', (0, 1, 2, 4, 8, 9, 13, 14)), fence=('Fence', (0, 1))),
    'Forest': dict(
        parallax=_hills((0, 1, 2, 3, 4), (0, 1), (0, 1)),
        scenery=[('TreeBackground', (0, 1, 2, 3, 4), 3, 0, 'ground'), ('TreeBushForeground', (0, 1), 12, 1, 'ground'),
                 ('TreeBushes', (0, 1, 2, 3, 4, 5), 14, 1, 'ground'),
                 ('TreeFoliageBackground', (0, 1, 2, 3, 4), 6, 2, 'ground'),
                 ('OutdoorDoodad', (2, 3, 6, 9, 10, 11), 26, 1, 'ground'),        # boxes, rusted sign and cars, well
                 ('IndoorDoodad', (0, 1, 2, 3, 4, 5), 9, 0, 'indoor')],           # cardboard boxes, pots, bottles
        windows=('BackgroundWindowVault', (0, 1, 8, 9, 14, 15, 16, 17)), fence=('Fence', (0, 1))),
    'City': dict(
        parallax=_hills((0, 1, 2, 3, 4, 5, 6, 7, 8, 9), (0, 1), (0, 1)),
        scenery=[('OutdoorDoodad', (4, 4, 6, 7, 21, 30, 31, 32, 33), 9, 1, 'ground'),   # lamps, bins, trash
                 ('OutdoorDoodad', (5, 11, 16, 17), 30, 1, 'ground'),                   # cars, burning tyres
                 ('OutdoorDoodad', (10, 12, 9, 8, 13, 14, 15, 18), 10, 1, 'roof'),      # vents, water tower, billboards
                 ('Tree', (0, 1, 2, 3), 22, 0, 'ground'), ('TreeFoliageBackground', (0, 1, 2, 3, 4, 5, 6, 7), 12, 2, 'ground'),
                 ('IndoorDoodad', (1, 2, 4, 5, 10, 11, 12, 13), 6, 0, 'indoor'),        # cabinets, computers, couches
                 ('IndoorDoodad', (15,), 18, 0, 'ceiling')],                            # ceiling lamps
        windows=('BackgroundWindowVault', (0, 1, 2, 3, 4, 5, 8, 9, 10, 11, 14, 15, 16, 17)), fence=('Fence', (0, 2))),
    'Desert': dict(
        parallax=[('DesertParallax', (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 8, 9), 8, 5, -2, 2.1)]
        + _hills((0, 1, 2, 3, 4), (0, 1, 2), (0, 1, 2)),
        filler=('DesertParallax', 'DesertParallaxFiller', (0, 1, 2, 3, 3)),
        scenery=[('TreeBushes', (0, 1, 2, 3, 4, 5, 6), 8, 1, 'ground'),
                 ('OutdoorDoodad', (1, 2, 3, 4, 5, 6, 37, 38, 39, 40, 48, 49), 7, 1, 'ground'),   # skulls
                 ('OutdoorDoodad', (7, 8, 12, 16, 19, 32, 33, 34, 35), 34, 1, 'ground'),         # containers, wrecks
                 ('Tree', (0, 1, 2), 30, 0, 'ground'),
                 ('IndoorDoodad', (2, 3, 4, 5, 15, 16), 9, 0, 'indoor'),                          # pots, bottles, boxes
                 ('HangingDoodads', (2, 5, 6), 26, 0, 'ceiling')],                                # braziers, chains
        windows=('BackgroundWindowStone', (0, 1, 2, 4, 13, 14, 15, 16)), fence=('Fence', (2, 3))),
    'BurningJungle': dict(
        parallax=_hills((0, 1, 2, 3, 4, 5), (0, 1), (0, 1, 2)),
        scenery=[('Tree', (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11), 8, 0, 'ground'),
                 ('TreeBackground', (0, 1, 2, 3, 4, 5), 14, 0, 'ground'),
                 ('TreeBushes', (0, 1, 2, 3, 4), 17, 1, 'ground'),
                 ('OutdoorDoodad', (0, 1, 3, 4, 7), 20, 1, 'ground'),
                 ('TreeFoliageBackground', (0, 1, 2, 3, 4, 5), 8, 2, 'ground'),
                 ('HellDecoration', (4, 5, 6), 26, 2, 'ground'),                 # embers and smoke
                 ('IndoorDoodad', (2, 3, 4, 5, 7), 9, 0, 'indoor')],
        windows=('BackgroundWindowStone', (13, 14, 15, 16, 8, 9)), fence=('Fence', (0,))),
    'Hell': dict(
        parallax=_hills((0, 1, 2, 3, 4, 5, 6, 7, 34, 35, 36), (0, 1, 2, 3, 4, 5, 6, 7), (0, 1, 2, 3, 4, 5, 6, 7)),
        scenery=[('Tree', (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12), 12, 0, 'ground'),   # dead trees, gibbets
                 ('TreeBushForeground', (1, 2, 3), 16, 1, 'ground'),                      # blood pools, skull piles
                 ('OutdoorDoodad', (0, 1, 3, 4, 7), 16, 1, 'ground'),
                 ('HellDecoration', (14, 15, 17, 18), 18, 1, 'ground'),                    # bone torches
                 ('HellDecoration', (6, 7, 8, 9), 30, 1, 'ground'),                        # torture props
                 ('IndoorDoodad', (0, 1, 2, 5, 7), 9, 0, 'indoor'),
                 ('HangingDoodads', (1, 2, 3, 4), 14, 0, 'ceiling')],                      # braziers, corpse cages, chains
        windows=None, fence=('Fence', (0, 1))),
    'America': dict(
        parallax=_hills((0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 12, 13), (0, 1), (0, 1, 2)),
        scenery=[('OutdoorDoodad', (4, 4, 6, 21, 26, 27, 28, 29, 32, 33), 9, 1, 'ground'),   # lamps, bins, cafe tables
                 ('OutdoorDoodad', (5, 11, 16), 30, 1, 'ground'),                            # cars
                 ('OutdoorDoodad', (10, 12, 8, 13, 14, 15, 39), 10, 1, 'roof'),
                 ('TreeBackground', (0, 1, 2), 10, 0, 'ground'), ('Tree', (0, 1, 2, 3), 20, 0, 'ground'),
                 ('TreeBushes', (0, 1, 2), 14, 1, 'ground'),
                 ('IndoorDoodad', (1, 2, 4, 5, 10, 11, 12, 13, 18, 19, 20, 21), 6, 0, 'indoor'),
                 ('IndoorDoodad', (15,), 18, 0, 'ceiling')],
        windows=('BackgroundWindowVault', (0, 1, 8, 9, 14, 15, 16, 17)), fence=('Fence', (0, 1))),
}

# Wall arrows that point along the route (shared by all themes): left, right, up, down
ARROWS = ('BackgroundWindowVault', {'L': 18, 'R': 19, 'U': 20, 'D': 21})


def make_palette(rng, theme):
    spec = dict(THEMES[theme])
    spec['decor'] = DECOR[theme]
    return Palette(rng, spec)


def maybe_mutate(rng, pal, difficulty, chance=0.5):
    """Half the levels get a mutator that suits the difficulty and theme. Also records the level's difficulty."""
    pal.difficulty = difficulty
    if rng.random() >= chance:
        return
    options = [(name, settings) for name, start, settings in MUTATORS
               if difficulty >= start and (not settings.get('aliens') or pal.theme in ALIEN_THEMES)]
    if options:
        pal.apply_mutator(*rng.choice(options))


def apply_mood(level, pal, theme, title=''):
    """Theme, weather, sound and the level's title card."""
    level.set('theme', theme)
    level.set('weatherType', pal.pick(pal.weather))
    level.set('rainType', pal.pick(pal.rain))
    level.set('musicType', pal.pick(pal.music))
    level.set('ambience', pal.pick(pal.ambience))
    level.set('levelDescription', '%s: %s' % (title, pal.mutator) if title and pal.mutator else title)


HARD_MODE_FROM = 5.2
# The scale the player picks runs 1..MAX_DIFFICULTY. Up to 5 it is the original scale, whose levels top
# out at OLD_TOP inside the generator; 6..10 push levels past OLD_TOP, up to MAX_DIFFICULTY + 1.
MAX_DIFFICULTY = 10.0
OLD_TOP = 6.0


def beyond(d):
    """How far ``d`` is past the original top, 0 (at or below OLD_TOP) .. 1 (at MAX_DIFFICULTY + 1).

    Every knob that would otherwise stop growing at OLD_TOP adds this times its extra range, so
    difficulties 1..5 build exactly what they always did."""
    return max(0.0, min(1.0, (d - OLD_TOP) / (MAX_DIFFICULTY + 1.0 - OLD_TOP)))


def apply_difficulty(level, difficulty):
    """The most brutal levels switch on the game's hard mode, in which enemies react 2.5 times faster."""
    level.set('forceHardMode', difficulty >= HARD_MODE_FROM)
