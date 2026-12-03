"""Level triggers: an area that, when a player steps into it, sets off timed actions.

Only the trigger and action kinds the generator uses are modelled. The XML mirrors the game's
serializer exactly: element order, indentation and the ``xsi:type`` attribute on each action.

How the game runs them: an Area trigger fires once when any living player's cell is inside its
rectangle (both corners inclusive; a player standing on a floor block in row F is in row F + 1).
All of its actions start counting down together and each runs after its own ``delay`` in seconds.
"""
from xml.sax.saxutils import escape

# GroundType numbers accepted by SpawnBlock for blocks the generator uses (the action takes the
# game's internal ground type, not the terrain name)
GROUND_TYPE = {'Earth': 2, 'Stone': 7, 'Barrel': 26, 'PropaneBarrel': 27, 'Wood': 33, 'Bunker': 38,
               'CaveRock': 42, 'CaveEarth': 69, 'Vault': 77, 'Sandbag': 109}


_TERRAIN_OF = {number: name for name, number in GROUND_TYPE.items()}


def _point(tag, x, y, pad):
    return ['%s<%s>' % (pad, tag), '%s  <collumn>%d</collumn>' % (pad, x), '%s  <row>%d</row>' % (pad, y),
            '%s  <c>%d</c>' % (pad, x), '%s  <r>%d</r>' % (pad, y), '%s</%s>' % (pad, tag)]


def _bool(v):
    return 'true' if v else 'false'


def _num(v):
    v = float(v)
    return str(int(v)) if v == int(v) else repr(v)


class Action:
    """Base for trigger actions. ``delay`` is seconds after the trigger fires."""

    xsi = kind = None

    def __init__(self, x, y, delay=0.0, name=''):
        self.x, self.y, self.delay, self.name = x, y, delay, name

    def body(self, pad):
        raise NotImplementedError

    def xml_lines(self):
        pad = ' ' * 14
        name = escape(self.name)
        out = ['            <TriggerActionInfo xsi:type="%s">' % self.xsi,
               '%s<name>%s</name>' % (pad, name) if name else '%s<name />' % pad,
               '%s<timeOffset>%s</timeOffset>' % (pad, _num(self.delay)),
               '%s<type>%s</type>' % (pad, self.kind),
               '%s<onlyOnHardMode>false</onlyOnHardMode>' % pad]
        out += self.body(pad)
        out.append('            </TriggerActionInfo>')
        return out


class Collapse(Action):
    """Destroy the block in one cell; whatever rests on it is disturbed and may fall."""

    xsi, kind = 'CollapseActionInfo', 'Collapse'

    def body(self, pad):
        return _point('targetPoint', self.x, self.y, pad) + ['%s<damage>0</damage>' % pad]


class Explosion(Action):
    """A blast centred on a cell. Damage 0 is only for show; around 30 kills and breaks blocks nearby."""

    xsi, kind = 'ExplosionActionInfo', 'Explosion'

    def __init__(self, x, y, delay=0.0, damage=33, name=''):
        super().__init__(x, y, delay, name)
        self.damage = damage

    def body(self, pad):
        return _point('targetPoint', self.x, self.y, pad) + ['%s<damage>%d</damage>' % (pad, self.damage)]


class Burn(Action):
    """Set fire to the block in one cell (only wood, thatch and oil actually catch)."""

    xsi, kind = 'BurnActionInfo', 'Burn'

    def body(self, pad):
        return _point('targetPoint', self.x, self.y, pad) + ['%s<damage>0</damage>' % pad]


class Bombardment(Action):
    """One artillery shell that lands on a cell about 1.6 s later, arriving from the upper right."""

    xsi, kind = 'BombardmentActionInfo', 'Bombardment'

    def __init__(self, x, y, delay=0.0, repeat=False, name=''):
        super().__init__(x, y, delay, name)
        self.repeat = repeat

    def body(self, pad):
        return _point('targetPoint', self.x, self.y, pad) + [
            '%s<repeat>%s</repeat>' % (pad, _bool(self.repeat)), '%s<fireBall>false</fireBall>' % pad,
            '%s<fireBallVertical>false</fireBallVertical>' % pad, '%s<damage>0</damage>' % pad]


class SpawnBlock(Action):
    """Place a block in an empty cell, for instance to wall a doorway up behind the players."""

    xsi, kind = 'SpawnBlockActionInfo', 'SpawnBlock'

    def __init__(self, x, y, terrain, delay=0.0, name=''):
        super().__init__(x, y, delay, name)
        self.ground_type = GROUND_TYPE[terrain]

    def body(self, pad):
        return _point('targetPoint', self.x, self.y, pad) + [
            '%s<groundType>%d</groundType>' % (pad, self.ground_type), '%s<disturbed>false</disturbed>' % pad]


class SpawnMooks(Action):
    """Bring in enemies around a cell: ``mooks`` riflemen and ``suicide`` bombers (negative = dogs).

    ``spread`` is the width in blocks they are scattered over. With ``parachute`` they float down from
    the target cell; otherwise they appear there already alert.
    """

    xsi, kind = 'SpawnMooksActionInfo', 'SpawnMooks'

    def __init__(self, x, y, mooks=3, suicide=0, parachute=True, spread=6, delay=0.0, name=''):
        super().__init__(x, y, delay, name)
        self.mooks, self.suicide, self.parachute, self.spread = mooks, suicide, parachute, spread

    def body(self, pad):
        return ['%s<mooksCount>%d</mooksCount>' % (pad, self.mooks),
                '%s<mooksSuicideCount>%d</mooksSuicideCount>' % (pad, self.suicide),
                '%s<tumble>false</tumble>' % pad, '%s<parachute>%s</parachute>' % (pad, _bool(self.parachute)),
                '%s<isAlert>%s</isAlert>' % (pad, _bool(not self.parachute)), '%s<isOnFire>false</isOnFire>' % pad,
                '%s<xRange>%d</xRange>' % (pad, self.spread * 16), '%s<yRange>0</yRange>' % pad,
                '%s<spawnTruck>false</spawnTruck>' % pad, '%s<spawnUndead>false</spawnUndead>' % pad,
                '%s<spawnBoomer>false</spawnBoomer>' % pad, '%s<spawnSatan>false</spawnSatan>' % pad
                ] + _point('targetPoint', self.x, self.y, pad)


class AlienSpawn(Action):
    """A stream of aliens: ``count`` of them, one every ``rate`` seconds, climbing in from below
    ('Up') or dropping in from above ('Down') near the target column."""

    xsi, kind = 'AlienSpawnActionInfo', 'AlienSpawn'

    def __init__(self, x, y, count=5, rate=1.5, direction='Up', facehuggers=False, delay=0.0, name=''):
        super().__init__(x, y, delay, name)
        self.count, self.rate, self.direction, self.facehuggers = count, rate, direction, facehuggers

    def body(self, pad):
        return _point('targetPoint', self.x, self.y, pad) + [
            '%s<spawnRate>%s</spawnRate>' % (pad, _num(self.rate)), '%s<spawnCount>%d</spawnCount>' % (pad, self.count),
            '%s<faceHuggers>%s</faceHuggers>' % (pad, _bool(self.facehuggers)), '%s<melters>false</melters>' % pad,
            '%s<xenomorphs>%s</xenomorphs>' % (pad, _bool(not self.facehuggers)),
            '%s<mosquitoes>false</mosquitoes>' % pad, '%s<checkScreenExtents>false</checkScreenExtents>' % pad,
            '%s<direction>%s</direction>' % (pad, self.direction), '%s<spawnOffScreen>false</spawnOffScreen>' % pad]


class Trigger:
    """An Area trigger over the cells (x0, y0)..(x1, y1), both corners inclusive."""

    def __init__(self, name, x0, y0, x1, y1, actions):
        self.name = name
        self.x0, self.y0, self.x1, self.y1 = min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)
        self.actions = list(actions)

    def xml_lines(self):
        pad = ' ' * 10
        out = ['        <TriggerInfo>', '%s<type>Area</type>' % pad]
        out += _point('bottomLeft', self.x0, self.y0, pad) + _point('upperRight', self.x1, self.y1, pad)
        name = escape(self.name)
        out += ['%s<startEnabled>true</startEnabled>' % pad,
                '%s<name>%s</name>' % (pad, name) if name else '%s<name />' % pad,
                '%s<variableName />' % pad, '%s<evaluateAgainstValue>1</evaluateAgainstValue>' % pad,
                '%s<evaluateOnSmallerThan>false</evaluateOnSmallerThan>' % pad,
                '%s<isTerrainEmpty>true</isTerrainEmpty>' % pad,
                '%s<useDefaultBrotality>false</useDefaultBrotality>' % pad,
                '%s<useCustomBrotality>false</useCustomBrotality>' % pad,
                '%s<minBrotalityLevel>0</minBrotalityLevel>' % pad,
                '%s<enemyDeathFrequency>0</enemyDeathFrequency>' % pad]
        if self.actions:
            out.append('%s<actions>' % pad)
            for action in self.actions:
                out += action.xml_lines()
            out.append('%s</actions>' % pad)
        else:
            out.append('%s<actions />' % pad)
        out += ['%s<onlyTriggerOnce>false</onlyTriggerOnce>' % pad, '        </TriggerInfo>']
        return out


def parse_trigger(el, ns='{http://www.w3.org/2001/XMLSchema-instance}'):
    """Rebuild a Trigger from a parsed <TriggerInfo>, or return None if it uses anything not modelled here.

    Used to check the writer against triggers in real campaigns.
    """
    if el.findtext('type') != 'Area' or el.find('tag') is not None or el.findtext('startEnabled') != 'true':
        return None
    expected = {'evaluateAgainstValue': '1', 'evaluateOnSmallerThan': 'false', 'isTerrainEmpty': 'true',
                'useDefaultBrotality': 'false', 'useCustomBrotality': 'false', 'minBrotalityLevel': '0',
                'enemyDeathFrequency': '0', 'onlyTriggerOnce': 'false'}
    if any(el.findtext(k) != v for k, v in expected.items()) or (el.findtext('variableName') or ''):
        return None

    def point(parent, tag):
        p = parent.find(tag)
        return int(p.findtext('collumn')), int(p.findtext('row'))

    actions = []
    for a in el.find('actions'):
        kind = a.get(ns + 'type')
        name, delay = a.findtext('name') or '', float(a.findtext('timeOffset'))
        if a.findtext('onlyOnHardMode') != 'false':
            return None
        x, y = point(a, 'targetPoint') if a.find('targetPoint') is not None else (0, 0)
        if kind == 'CollapseActionInfo' and a.findtext('damage') == '0':
            actions.append(Collapse(x, y, delay, name))
        elif kind == 'BurnActionInfo' and a.findtext('damage') == '0':
            actions.append(Burn(x, y, delay, name))
        elif kind == 'ExplosionActionInfo':
            actions.append(Explosion(x, y, delay, int(a.findtext('damage')), name))
        elif kind == 'BombardmentActionInfo' and (a.findtext('fireBall'), a.findtext('fireBallVertical'),
                                                   a.findtext('damage')) == ('false', 'false', '0'):
            actions.append(Bombardment(x, y, delay, a.findtext('repeat') == 'true', name))
        elif kind == 'SpawnBlockActionInfo' and a.findtext('disturbed') == 'false'                 and int(a.findtext('groundType')) in _TERRAIN_OF:
            actions.append(SpawnBlock(x, y, _TERRAIN_OF[int(a.findtext('groundType'))], delay, name))
        elif kind == 'SpawnMooksActionInfo':
            parachute = a.findtext('parachute') == 'true'
            fixed = {'tumble': 'false', 'isAlert': _bool(not parachute), 'isOnFire': 'false', 'yRange': '0',
                     'spawnTruck': 'false', 'spawnUndead': 'false', 'spawnBoomer': 'false', 'spawnSatan': 'false'}
            spread = int(a.findtext('xRange'))
            if any(a.findtext(k) != v for k, v in fixed.items()) or spread % 16:
                return None
            actions.append(SpawnMooks(x, y, int(a.findtext('mooksCount')), int(a.findtext('mooksSuicideCount')),
                                      parachute, spread // 16, delay, name))
        elif kind == 'AlienSpawnActionInfo':
            fh, xe = a.findtext('faceHuggers') == 'true', a.findtext('xenomorphs') == 'true'
            fixed = {'melters': 'false', 'mosquitoes': 'false', 'checkScreenExtents': 'false', 'spawnOffScreen': 'false'}
            if fh == xe or any(a.findtext(k) != v for k, v in fixed.items()):
                return None
            actions.append(AlienSpawn(x, y, int(a.findtext('spawnCount')), float(a.findtext('spawnRate')),
                                      a.findtext('direction'), fh, delay, name))
        else:
            return None
    x0, y0 = point(el, 'bottomLeft')
    x1, y1 = point(el, 'upperRight')
    if x0 > x1 or y0 > y1:
        return None
    return Trigger(el.findtext('name') or '', x0, y0, x1, y1, actions)
