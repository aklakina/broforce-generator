"""In-memory model of a campaign and its XML form.

The XML mirrors what the game's XmlSerializer writes for its ``Campaign`` / ``MapData`` classes:
element order, two-space indentation, CRLF line endings and no trailing newline. Terrain is stored
column by column, bottom row first: ``fg[x][y]`` with ``y == 0`` at the bottom of the map.
"""
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

from . import _enums
from . import triggers as _triggers
from .container import clean_text

EMPTY = 'Empty'

# Terrain that belongs in the Background grid. The game picks the block by type, not by grid: a
# foreground type written into Background becomes a stray solid block.
BACKGROUND_TYPES = frozenset([
    'BackgroundEarth', 'BackgroundStone', 'BackgroundStoneDoodads', 'BackgroundBunker', 'BackgroundFactory',
    'BackgroundBathroom', 'BackgroundShaft', 'BackgroundVent', 'BackgroundVault', 'WoodBackground',
    'AlienEarthBehind', 'DesertBackgroundEarth', 'DesertBackgroundBrick', 'CityBackgroundBrick',
])

# MapData scalar fields in serialization order: (name, kind, default). ``kind`` is bool / int / float /
# str or the name of an enum in _enums.
SETTINGS = [
    ('suppressAnnouncer', 'bool', False),
    ('cameraSpeed', 'float', 32),
    ('heroSpawnMode', 'HeroSpawnMode', 'Auto'),
    ('cameraFollowMode', 'CameraFollowMode', 'Normal'),
    ('regualrMookSpawnProbability', 'float', 0.45),
    ('bigMookSpawnProbability', 'float', 0.15),
    ('suicideMookSpawnProbability', 'float', 0.2),
    ('riotShieldMookSpawnProbability', 'float', 0.2),
    ('oilBarrelSpawnProbability', 'float', 0.5),
    ('propaneTankSpawnProbability', 'float', 0.4),
    ('acidBarrelSpawnProbability', 'float', 0),
    ('spikeTrapSpawnProbability', 'float', 0.4),
    ('mineFieldSpawnProbability', 'float', 0.4),
    ('coconutProbability', 'float', 0),
    ('spawnAmmoCrates', 'bool', True),
    ('canHighFiveSlowDownThisLevel', 'bool', True),
    ('ammoCrateFrequencyMultiplier', 'float', 1),
    ('ammoCrateRemoteCarProbability', 'float', 0),
    ('themeScene', 'str', ''),
    ('levelDescription', 'str', ''),
    ('theme', 'LevelTheme', 'Jungle'),
    ('forcedBro', 'HeroType', 'Random'),
    ('forcedBros', 'HeroType[]', None),
    ('musicType', 'MusicType', 'Default'),
    ('weatherType', 'WeatherType', 'Day'),
    ('vignettingEffect', 'bool', False),
    ('bloomEffect', 'bool', False),
    ('bloomEffectM', 'float', 1),
    ('bloomThresholdM', 'float', 1),
    ('forceHardMode', 'bool', False),
    ('alienExplosiveBlockSpawnProbability', 'float', 0),
    ('useStandardDeathmatchCollapse', 'bool', True),
    ('collapseInterval', 'float', 3),
    ('restartOnDeathInHardcore', 'bool', False),
    ('waitForAllPlayersInOnline', 'bool', False),
    ('constantFireworks', 'bool', False),
    ('brosStartWithFullSpecials', 'bool', True),
    ('alwaysShowBubblesInMultiplayer', 'bool', False),
    ('onlyTriggersCanWinLevel', 'bool', False),
    ('ambience', 'AmbienceType', 'None'),
    ('procGenLevelNumber', 'int', 1),
    ('rainType', 'RainType', 'None'),
    ('recordDestruction', 'bool', False),
    ('applyDestruction', 'bool', False),
    ('applyDestructionFromIndex', 'int', -1),
    ('flexPowerType', 'FlexPowerMapType', 'Default'),
]
_KINDS = {name: kind for name, kind, _ in SETTINGS}
_NS = 'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns:xsd="http://www.w3.org/2001/XMLSchema"'


def format_number(value):
    value = float(value)
    return str(int(value)) if value == int(value) else repr(value)


def _format(kind, value):
    if kind == 'bool':
        return 'true' if value else 'false'
    if kind == 'int':
        return str(int(value))
    if kind == 'float':
        return format_number(value)
    return escape(clean_text(str(value)))


def _parse(kind, text):
    if kind == 'bool':
        return text == 'true'
    if kind == 'int':
        return int(text)
    if kind == 'float':
        return float(text)
    return text or ''


class Doodad:
    """One entry of a level's DoodadList: an enemy, prop, cage, checkpoint, decoration..."""

    __slots__ = ('x', 'y', 'type', 'variation', 'tag', 'only_hard')

    def __init__(self, x, y, type, variation=0, tag=None, only_hard=False):
        self.x, self.y, self.type, self.variation = x, y, type, variation
        self.tag, self.only_hard = tag, only_hard

    def __repr__(self):
        return 'Doodad(%d, %d, %r, %d)' % (self.x, self.y, self.type, self.variation)


class Level:
    def __init__(self, width, height, **settings):
        self.width, self.height = width, height
        self.fg = [[EMPTY] * height for _ in range(width)]
        self.bg = [[EMPTY] * height for _ in range(width)]
        self.doodads = []
        self.triggers = []  # brogen.triggers.Trigger objects
        self.settings = {name: default for name, _, default in SETTINGS}
        for name, value in settings.items():
            self.set(name, value)

    def set(self, name, value):
        if name not in _KINDS:
            raise KeyError('unknown level setting %r' % name)
        self.settings[name] = value

    def add(self, x, y, type, variation=0, tag=None, only_hard=False):
        d = Doodad(x, y, type, variation, tag, only_hard)
        self.doodads.append(d)
        return d

    def validate(self):
        """Raise ValueError if the level holds anything the game's deserializer would reject."""
        problems = []
        for label, grid in (('foreground', self.fg), ('background', self.bg)):
            if len(grid) != self.width or any(len(col) != self.height for col in grid):
                problems.append('%s grid is not %dx%d' % (label, self.width, self.height))
            used = {t for col in grid for t in col}
            bad = {t for t in used if t not in _enums.TerrainType}
            if bad:
                problems.append('unknown %s terrain: %s' % (label, ', '.join(sorted(map(str, bad)))))
            if label == 'foreground':
                misplaced = used & BACKGROUND_TYPES
            else:
                misplaced = {t for t in used - bad if t != EMPTY and t not in BACKGROUND_TYPES}
            if misplaced:
                problems.append('%s grid holds terrain of the other layer: %s' % (label, ', '.join(sorted(misplaced))))
        names = [t.name for t in self.triggers]
        if len(set(names)) != len(names) or not all(names):
            problems.append('trigger names must be unique and non-empty')
        for t in self.triggers:
            for a in t.actions:
                if not (0 <= a.x < self.width and 0 <= a.y < self.height):
                    problems.append('trigger %r acts outside the map at (%d, %d)' % (t.name, a.x, a.y))
        for d in self.doodads:
            if d.type not in _enums.DoodadType:
                problems.append('unknown doodad type %r' % (d.type,))
            if not isinstance(d.variation, int):
                problems.append('doodad %r has a non-integer variation' % (d,))
        for name, kind, _ in SETTINGS:
            value = self.settings.get(name)
            if value is None:
                continue
            if kind.endswith('[]'):
                bad = [v for v in value if v not in getattr(_enums, kind[:-2])]
                if bad:
                    problems.append('%s has unknown values %r' % (name, bad))
            elif hasattr(_enums, kind) and value not in getattr(_enums, kind):
                problems.append('%s = %r is not a %s' % (name, value, kind))
        if problems:
            raise ValueError('invalid level: ' + '; '.join(problems))

    # ---- XML ---------------------------------------------------------
    def xml_lines(self):
        out = ['    <MapData Width="%d" Height="%d">' % (self.width, self.height)]
        for name, kind, _ in SETTINGS:
            value = self.settings.get(name)
            if value is None:
                continue
            if kind.endswith('[]'):
                if not value:
                    out.append('      <%s />' % name)
                    continue
                out.append('      <%s>' % name)
                out.extend('        <%s>%s</%s>' % (kind[:-2], v, kind[:-2]) for v in value)
                out.append('      </%s>' % name)
            else:
                text = _format(kind, value)
                out.append('      <%s>%s</%s>' % (name, text, name) if text else '      <%s />' % name)
        if self.triggers:
            out.append('      <TriggerList>')
            for trigger in self.triggers:
                out.extend(trigger.xml_lines())
            out.append('      </TriggerList>')
        else:
            out.append('      <TriggerList />')
        if self.doodads:
            out.append('      <DoodadList>')
            for d in self.doodads:
                out += ['        <DoodadInfo>', '          <position>',
                        '            <collumn>%d</collumn>' % d.x, '            <row>%d</row>' % d.y,
                        '            <c>%d</c>' % d.x, '            <r>%d</r>' % d.y,
                        '          </position>', '          <type>%s</type>' % d.type,
                        '          <variation>%d</variation>' % d.variation]
                if d.tag is not None:
                    tag = escape(clean_text(d.tag))
                    out.append('          <tag>%s</tag>' % tag if tag else '          <tag />')
                out += ['          <onlyInHardMode>%s</onlyInHardMode>' % ('true' if d.only_hard else 'false'),
                        '        </DoodadInfo>']
            out.append('      </DoodadList>')
        else:
            out.append('      <DoodadList />')
        cell = {}
        for label, grid in (('Foreground', self.fg), ('Background', self.bg)):
            out.append('      <%s>' % label)
            for col in grid:
                out.append('        <ArrayOfTerrainType>')
                for t in col:
                    line = cell.get(t)
                    if line is None:
                        line = cell[t] = '          <TerrainType>%s</TerrainType>' % t
                    out.append(line)
                out.append('        </ArrayOfTerrainType>')
            out.append('      </%s>' % label)
        out.append('    </MapData>')
        return out

    @classmethod
    def from_element(cls, el):
        """Build a Level from a parsed <MapData> element.

        Triggers of the kinds the generator writes are kept; any other trigger is dropped.
        """
        level = cls(int(el.get('Width')), int(el.get('Height')))
        level.settings = {name: None for name, _, _ in SETTINGS}
        for ch in el:
            if ch.tag == 'DoodadList':
                for di in ch:
                    pos = di.find('position')
                    tag = di.find('tag')
                    level.doodads.append(Doodad(
                        int(pos.findtext('collumn')), int(pos.findtext('row')), di.findtext('type'),
                        int(di.findtext('variation') or 0), None if tag is None else (tag.text or ''),
                        di.findtext('onlyInHardMode') == 'true'))
            elif ch.tag == 'TriggerList':
                level.triggers = [t for t in map(_triggers.parse_trigger, ch) if t is not None]
            elif ch.tag == 'Foreground':
                level.fg = [[c.text for c in col] for col in ch]
            elif ch.tag == 'Background':
                level.bg = [[c.text for c in col] for col in ch]
            elif ch.tag in _KINDS:
                kind = _KINDS[ch.tag]
                level.settings[ch.tag] = [c.text for c in ch] if kind.endswith('[]') else _parse(kind, ch.text)
        return level


class Campaign:
    def __init__(self, name, author='brogen', description='', levels=None):
        self.name, self.author, self.description = name, author, description
        self.levels = list(levels or [])
        self.brodown_level = -1

    def validate(self):
        if not self.levels:
            raise ValueError('a campaign needs at least one level')
        for i, level in enumerate(self.levels):
            try:
                level.validate()
            except ValueError as e:
                raise ValueError('level %d: %s' % (i + 1, e)) from None

    def to_xml(self):
        """The Campaign XML document as bytes."""
        out = ['<?xml version="1.0" encoding="utf-8"?>', '<Campaign %s>' % _NS]
        name = escape(clean_text(self.name))
        out.append('  <name>%s</name>' % name if name else '  <name />')
        out.append('  <levels>')
        for level in self.levels:
            out.extend(level.xml_lines())
        out += ['  </levels>', '  <brodownLevel>%d</brodownLevel>' % self.brodown_level, '</Campaign>']
        return '\r\n'.join(out).encode('utf-8')

    @classmethod
    def from_xml(cls, data):
        root = ET.fromstring(data)
        campaign = cls(root.findtext('name') or '')
        levels = root.find('levels')
        campaign.levels = [Level.from_element(el) for el in levels] if levels is not None else []
        campaign.brodown_level = int(root.findtext('brodownLevel') or -1)
        return campaign
