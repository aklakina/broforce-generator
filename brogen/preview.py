"""Render a level to a PNG image using only the standard library.

This is a schematic map, not game art: one coloured square per block, darker squares for background
walls, and small markers for the things that matter when judging a layout (enemies, cages,
checkpoints, the spawn, the boss, crates and hazards).
"""
import struct
import zlib

from .level import EMPTY

SKY = {
    'Jungle': (126, 178, 214), 'Forest': (140, 176, 196), 'City': (120, 140, 170), 'Desert': (226, 196, 150),
    'BurningJungle': (150, 96, 70), 'Hell': (60, 20, 24), 'America': (130, 170, 220),
}

TERRAIN_COLOURS = {
    'Earth': (121, 85, 52), 'CaveEarth': (104, 74, 50), 'CaveRock': (112, 112, 118), 'Stone': (150, 150, 152),
    'Bunker': (98, 108, 120), 'Steel': (64, 70, 82), 'Metal': (132, 144, 156), 'BigBlock': (168, 158, 146),
    'SacredBigBlock': (190, 170, 110), 'Sand': (214, 190, 130), 'DesertSand': (222, 198, 140),
    'DesertEarth': (190, 150, 92), 'DesertCaveRock': (150, 122, 86), 'DesertCaveEarth': (170, 132, 84),
    'DesertBrick': (200, 164, 110), 'CityEarth': (110, 96, 84), 'CityBrick': (152, 92, 80),
    'CityRoad': (78, 78, 84), 'Bridge': (150, 110, 60), 'Bridge2': (140, 104, 60), 'MetalBridge': (120, 130, 140),
    'MetalBridge2': (120, 130, 140), 'SacredBridge': (180, 160, 100), 'AlienBridge': (120, 80, 130),
    'Ladder': (206, 174, 92), 'MetalLadder': (170, 180, 190), 'CityLadder': (170, 180, 190),
    'DesertLadder': (206, 174, 92), 'AlienLadder': (150, 100, 160), 'Wood': (160, 120, 70),
    'Roof': (140, 62, 52), 'FactoryRoof': (110, 70, 64), 'ThatchRoof': (196, 170, 90), 'DesertRoof': (190, 120, 80),
    'DesertRoofRed': (180, 70, 56), 'TentRoof': (120, 130, 90), 'Barrel': (214, 44, 32),
    'DesertOilBarrel': (214, 44, 32), 'PropaneBarrel': (236, 236, 240), 'OilTank': (180, 60, 40),
    'FallingBlock': (136, 120, 108), 'Vault': (88, 94, 110), 'Pipe': (88, 124, 92), 'OilPipe': (70, 70, 74),
    'HellEarth': (124, 42, 36), 'HellRock': (74, 30, 30), 'Skulls': (210, 204, 186), 'Bones': (196, 190, 170),
    'Corpses': (150, 60, 56), 'AlienEarth': (92, 72, 112), 'AlienFlesh': (164, 72, 112), 'AlienDirt': (100, 84, 104),
    'AlienExplodingFlesh': (220, 90, 60), 'AlienEgg': (190, 200, 110), 'AlienEggExplosive': (230, 150, 60),
    'Quicksand': (204, 172, 104), 'Sandbag': (172, 162, 122), 'SacredTemple': (176, 150, 96),
    'SacredTempleGold': (226, 190, 70), 'Statue': (170, 170, 160), 'Tyre': (40, 40, 44), 'AssMouth': (190, 120, 110),
    'CityAssMouth': (190, 120, 110), 'Beehive': (220, 180, 60), 'WatchTower': (130, 100, 70),
    'HutScaffolding': (150, 120, 80), 'BuriedRocket': (200, 80, 60), 'SmallCage': (230, 210, 80),
    'Door': (120, 80, 50), 'Air': (255, 0, 255),
    'BackgroundEarth': (72, 52, 34), 'BackgroundStone': (88, 88, 94), 'BackgroundBunker': (56, 63, 72),
    'BackgroundVault': (50, 55, 66), 'BackgroundFactory': (62, 60, 66), 'BackgroundVent': (44, 48, 54),
    'BackgroundShaft': (40, 42, 48), 'BackgroundBathroom': (96, 110, 110), 'BackgroundStoneDoodads': (84, 84, 96),
    'WoodBackground': (92, 68, 42), 'DesertBackgroundEarth': (120, 96, 60), 'DesertBackgroundBrick': (128, 104, 70),
    'CityBackgroundBrick': (92, 58, 52), 'AlienEarthBehind': (56, 44, 70),
}

# marker colour and shape per doodad type; anything not listed is treated as decoration and skipped
MARKERS = {
    'Mook': ((224, 48, 48), 'body'), 'Alien': ((170, 60, 200), 'body'), 'HellEnemy': ((255, 120, 20), 'body'),
    'Miniboss': ((255, 0, 120), 'big'), 'Vehicle': ((180, 30, 30), 'big'), 'Animal': ((230, 150, 90), 'body'),
    'MookDoor': ((150, 20, 20), 'door'), 'Door': ((92, 60, 36), 'door'), 'AlienDoor': ((110, 60, 130), 'door'),
    'Cage': ((250, 220, 40), 'frame'), 'CageEmpty': ((170, 150, 60), 'frame'), 'AlienCage': ((250, 220, 40), 'frame'),
    'CheckPoint': ((255, 255, 255), 'flag'), 'CheckPointAirdrop': ((255, 255, 255), 'flag'),
    'HorizontalCheckPoint': ((255, 255, 255), 'flag'), 'VerticalCheckPoint': ((255, 255, 255), 'flag'),
    'SpawnPoint': ((40, 230, 80), 'big'), 'PureEvil': ((150, 0, 190), 'big'),
    'Crate': ((176, 132, 72), 'box'), 'AmmoCrate': ((60, 150, 60), 'box'), 'Trap': ((255, 150, 0), 'spike'),
    'TrapAlien': ((255, 150, 0), 'spike'), 'HiddenExplosives': ((255, 80, 0), 'spike'),
    'Villager': ((120, 200, 230), 'body'), 'VillagerCaptured': ((120, 200, 230), 'body'),
    'WallOfGuns': ((200, 60, 60), 'box'), 'Boulder': ((130, 130, 130), 'box'), 'Zipline': ((240, 240, 160), 'spike'),
    'Elevator': ((180, 180, 200), 'box'), 'Alarm': ((255, 60, 60), 'spike'), 'Switch': ((255, 255, 120), 'spike'),
    'AlienSpawner': ((170, 60, 200), 'big'), 'Agents': ((40, 40, 40), 'body'),
    'TrapAlien': ((120, 230, 60), 'spike'), 'TerrainRotators': ((255, 255, 255), 'box'),
    'QuickTrigger': ((255, 230, 0), 'spike'),
}
TRIGGER_ZONE = (255, 230, 0)


def _fallback(name):
    h = zlib.crc32(name.encode('ascii', 'replace'))
    return 80 + (h & 0x7F), 80 + ((h >> 8) & 0x7F), 80 + ((h >> 16) & 0x7F)


def _colour(name, background):
    c = TERRAIN_COLOURS.get(name)
    if c is None:
        c = _fallback(name)
        if background:
            c = tuple(v // 2 for v in c)
    return c


class Canvas:
    def __init__(self, width, height, fill):
        self.width, self.height = width, height
        self.rows = [bytearray(bytes(fill) * width) for _ in range(height)]

    def rect(self, x, y, w, h, colour):
        x0, x1 = max(0, x), min(self.width, x + w)
        if x1 <= x0:
            return
        span = bytes(colour) * (x1 - x0)
        for row in self.rows[max(0, y):min(self.height, y + h)]:
            row[x0 * 3:x1 * 3] = span

    def png(self):
        raw = b''.join(b'\x00' + bytes(row) for row in self.rows)

        def chunk(kind, data):
            body = kind + data
            return struct.pack('>I', len(data)) + body + struct.pack('>I', zlib.crc32(body) & 0xFFFFFFFF)

        header = struct.pack('>IIBBBBB', self.width, self.height, 8, 2, 0, 0, 0)
        return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header) + chunk(b'IDAT', zlib.compress(raw, 6)) + chunk(b'IEND', b'')


def render(level, scale=8):
    """Return PNG bytes for ``level`` at ``scale`` pixels per block."""
    s = scale
    w, h = level.width, level.height
    sky = SKY.get(level.settings.get('theme'), (126, 178, 214))
    canvas = Canvas(w * s, h * s, sky)
    for x in range(w):
        fg, bg = level.fg[x], level.bg[x]
        for y in range(h):
            t = fg[y]
            if t != EMPTY:
                c = _colour(t, False)
                canvas.rect(x * s, (h - 1 - y) * s, s, s, c)
                if (y + 1 >= h or fg[y + 1] == EMPTY) and s >= 4:  # lighter top edge reads as a walkable surface
                    canvas.rect(x * s, (h - 1 - y) * s, s, max(1, s // 6), tuple(min(255, v + 46) for v in c))
            elif bg[y] != EMPTY:
                canvas.rect(x * s, (h - 1 - y) * s, s, s, _colour(bg[y], True))
    edge = (0, 0, 0)
    for t in getattr(level, 'triggers', ()):  # outline the zone that sets each trap off
        x, y = t.x0 * s, (h - 1 - t.y1) * s
        tw, th = (t.x1 - t.x0 + 1) * s, (t.y1 - t.y0 + 1) * s
        for rx, ry, rw, rh in ((x, y, tw, 1), (x, y + th - 1, tw, 1), (x, y, 1, th), (x + tw - 1, y, 1, th)):
            canvas.rect(rx, ry, rw, rh, TRIGGER_ZONE)
    for d in level.doodads:
        marker = MARKERS.get(d.type)
        if marker is None:
            continue
        colour, shape = marker
        px, py = d.x * s, (h - 1 - d.y) * s
        if shape == 'body':
            canvas.rect(px + s // 4, py - s // 3, s // 2 + 1, s + s // 3, edge)
            canvas.rect(px + s // 4 + 1, py - s // 3 + 1, max(1, s // 2 - 1), s + s // 3 - 2, colour)
        elif shape == 'big':
            canvas.rect(px - s // 2, py - s, s * 2, s * 2, edge)
            canvas.rect(px - s // 2 + 1, py - s + 1, s * 2 - 2, s * 2 - 2, colour)
        elif shape == 'frame':
            canvas.rect(px, py - s, s * 2, s * 2, colour)
            canvas.rect(px + 2, py - s + 2, s * 2 - 4, s * 2 - 4, sky)
        elif shape == 'flag':
            canvas.rect(px + s // 2, py - s * 3, max(1, s // 5), s * 4, colour)
            canvas.rect(px + s // 2, py - s * 3, s, s * 2 // 3, (220, 40, 40))
        elif shape == 'door':
            canvas.rect(px + s // 3, py - s, max(2, s // 3), s * 2, colour)
        elif shape == 'box':
            canvas.rect(px + 1, py + 1, s - 2, s - 2, edge)
            canvas.rect(px + 2, py + 2, s - 4, s - 4, colour)
        elif shape == 'spike':
            canvas.rect(px + s // 3, py + s // 3, max(2, s // 3), max(2, s // 3), colour)
    return canvas.png()


def write(level, path, scale=8):
    with open(path, 'wb') as f:
        f.write(render(level, scale))
