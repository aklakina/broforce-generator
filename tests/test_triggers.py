"""Trigger XML and the invariants every generated trap must keep."""
import os
import re
import unittest
import xml.etree.ElementTree as ET

from brogen import container, gen, triggers
from brogen.gen import rules, themes
from brogen.gen.builder import BRIDGES, PASSABLE
from brogen.level import Campaign, Level

NS = 'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"'


def parse(lines):
    return ET.fromstring('<r %s>%s</r>' % (NS, '\n'.join(lines)))[0]


class TriggerXmlTest(unittest.TestCase):
    def test_area_trigger_layout(self):
        t = triggers.Trigger('trap1', 60, 14, 62, 15, [triggers.Collapse(60, 14, 0.5, '1')])
        self.assertEqual(t.xml_lines(), [
            '        <TriggerInfo>',
            '          <type>Area</type>',
            '          <bottomLeft>',
            '            <collumn>60</collumn>',
            '            <row>14</row>',
            '            <c>60</c>',
            '            <r>14</r>',
            '          </bottomLeft>',
            '          <upperRight>',
            '            <collumn>62</collumn>',
            '            <row>15</row>',
            '            <c>62</c>',
            '            <r>15</r>',
            '          </upperRight>',
            '          <startEnabled>true</startEnabled>',
            '          <name>trap1</name>',
            '          <variableName />',
            '          <evaluateAgainstValue>1</evaluateAgainstValue>',
            '          <evaluateOnSmallerThan>false</evaluateOnSmallerThan>',
            '          <isTerrainEmpty>true</isTerrainEmpty>',
            '          <useDefaultBrotality>false</useDefaultBrotality>',
            '          <useCustomBrotality>false</useCustomBrotality>',
            '          <minBrotalityLevel>0</minBrotalityLevel>',
            '          <enemyDeathFrequency>0</enemyDeathFrequency>',
            '          <actions>',
            '            <TriggerActionInfo xsi:type="CollapseActionInfo">',
            '              <name>1</name>',
            '              <timeOffset>0.5</timeOffset>',
            '              <type>Collapse</type>',
            '              <onlyOnHardMode>false</onlyOnHardMode>',
            '              <targetPoint>',
            '                <collumn>60</collumn>',
            '                <row>14</row>',
            '                <c>60</c>',
            '                <r>14</r>',
            '              </targetPoint>',
            '              <damage>0</damage>',
            '            </TriggerActionInfo>',
            '          </actions>',
            '          <onlyTriggerOnce>false</onlyTriggerOnce>',
            '        </TriggerInfo>',
        ])

    def test_every_action_names_its_type_and_round_trips(self):
        # the game picks the action class from <type>, so it must always agree with xsi:type
        actions = [triggers.Collapse(1, 2), triggers.Explosion(3, 4, 0.4, 33), triggers.Burn(5, 6),
                   triggers.Bombardment(7, 8, 1.5), triggers.SpawnBlock(9, 10, 'Stone', 0.1),
                   triggers.SpawnMooks(11, 12, 4, 1, True, 6, 0.3), triggers.SpawnMooks(11, 12, 2, -2, False, 4),
                   triggers.AlienSpawn(13, 14, 6, 1.5, 'Down')]
        t = triggers.Trigger('all', 2, 3, 9, 6, actions)
        el = parse(t.xml_lines())
        for a in el.find('actions'):
            kind = a.get('{http://www.w3.org/2001/XMLSchema-instance}type')
            self.assertEqual(kind, a.findtext('type') + 'ActionInfo')
            self.assertEqual([c.tag for c in a][:4], ['name', 'timeOffset', 'type', 'onlyOnHardMode'])
        again = triggers.parse_trigger(el)
        self.assertEqual(again.xml_lines(), t.xml_lines())

    def test_level_carries_triggers(self):
        level = Level(20, 12)
        for x in range(20):
            level.fg[x][0] = 'Earth'
        level.triggers.append(triggers.Trigger('a', 4, 1, 6, 3, [triggers.Explosion(5, 1)]))
        xml = Campaign('T', levels=[level]).to_xml()
        self.assertIn(b'<TriggerList>\r\n        <TriggerInfo>', xml)
        self.assertEqual(Campaign.from_xml(xml).to_xml(), xml)
        level.triggers.append(triggers.Trigger('a', 4, 1, 6, 3, []))
        with self.assertRaises(ValueError):  # names must be unique
            level.validate()
        level.triggers[-1] = triggers.Trigger('b', 4, 1, 6, 3, [triggers.Collapse(40, 1)])
        with self.assertRaises(ValueError):  # an action outside the map would throw in the game
            level.validate()


def floor_drops(level, t):
    """The trigger's actions if all of them take away the floor the zone stands on, else None."""
    drops = [a for a in t.actions if isinstance(a, triggers.Collapse) and a.y == t.y0 - 1]
    return drops if drops and len(drops) == len(t.actions) else None


def is_pit(t, drops):
    """A pit lid goes exactly under its zone; a rigged bridge goes well beyond it."""
    return sorted(a.x for a in drops) == list(range(t.x0, t.x1 + 1))


class TrapRulesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.levels = []
        names = sorted(themes.THEMES)
        for i in range(48):
            shape = sorted(gen.SHAPES)[i % 4]
            cls.levels.append((shape, gen.generate_level('trap%d' % i, names[i % 7], 2.0 + i % 4, shape, gen.SIZES[i % 3])))

    def test_levels_are_rigged(self):
        hazards = ('TrapAlien', 'WallOfGuns', 'TerrainRotators', 'Alarm')
        counts = {}
        for shape, level in self.levels:
            placed = sum(1 for d in level.doodads if d.type in hazards or (d.type == 'Trap' and d.variation != 0))
            counts.setdefault(shape, []).append(len(level.triggers) + placed)
        for shape in ('ascent', 'descent', 'sprawl'):
            self.assertGreater(sum(counts[shape]) / len(counts[shape]), 3.0, shape)

    def test_trigger_zones_can_be_walked_into(self):
        for shape, level in self.levels:
            for t in level.triggers:
                self.assertGreaterEqual(t.x1 - t.x0, 1, t.name)  # a one-column tripwire can be run past
                self.assertGreaterEqual(t.y1 - t.y0, 2, t.name)
                # somewhere in the zone a player can actually stand (on the floor or on furniture in it)
                footing = [(x, y) for x in range(t.x0, t.x1 + 1) for y in range(t.y0, t.y1 + 1)
                           if level.fg[x][y] in PASSABLE and level.fg[x][y - 1] not in PASSABLE]
                self.assertTrue(footing, '%s %s' % (shape, t.name))

    def test_traps_keep_clear_of_start_flags_and_boss(self):
        for shape, level in self.levels:
            row = rules.start_row(level)
            keep = [(d.x, d.y) for d in level.doodads if d.type in ('CheckPoint', 'PureEvil', 'SpawnPoint')]
            for t in level.triggers:
                # nothing may fire on the spot where the players are set down
                self.assertFalse(t.x0 <= 5 <= t.x1 and t.y0 <= row + 1 <= t.y1, t.name)
                for a in t.actions:
                    if isinstance(a, (triggers.Collapse, triggers.Explosion, triggers.Bombardment)):
                        for x, y in keep:
                            self.assertGreater(abs(a.x - x) + abs(a.y - y), 3, '%s %s near (%d,%d)' % (shape, t.name, x, y))

    def test_pits_are_deep_and_spiked(self):
        seen = 0
        for shape, level in self.levels:
            spikes = {(d.x, d.y) for d in level.doodads if d.type == 'Trap' and d.variation == 0}
            for t in level.triggers:
                lids = floor_drops(level, t)
                if not lids or not is_pit(t, lids):
                    continue
                seen += 1
                for a in lids:
                    depth = 0
                    while level.fg[a.x][a.y - 1 - depth] == 'Empty':
                        depth += 1
                    # spikes only kill what falls onto them, so the drop has to be a real one
                    self.assertGreaterEqual(depth, 3, t.name)
                    self.assertIn((a.x, a.y - depth), spikes, t.name)
        self.assertGreater(seen, 3)

    def test_rigged_bridges_are_real_spans(self):
        seen = 0
        for shape, level in self.levels:
            for t in level.triggers:
                planks = floor_drops(level, t)
                if not planks or is_pit(t, planks):
                    continue
                seen += 1
                xs = sorted(a.x for a in planks)
                for a in planks:
                    self.assertIn(level.fg[a.x][a.y], BRIDGES, t.name)
                self.assertEqual(xs, list(range(xs[0], xs[-1] + 1)), t.name)  # no plank left hanging
                self.assertGreaterEqual(len(xs), 3, t.name)
                self.assertTrue(xs[0] <= t.x0 and t.x1 <= xs[-1], t.name)  # set off from on the span
                for a in planks:
                    self.assertEqual(a.y, t.y0 - 1, t.name)
                    self.assertGreaterEqual(a.delay, 0.25, t.name)  # time to react
                for x in range(t.x0, t.x1 + 1):  # a real drop under the middle
                    self.assertTrue(all(level.fg[x][y] == 'Empty' for y in range(t.y0 - 4, t.y0 - 1)), t.name)
        self.assertGreater(seen, 3)

    def test_spikes_sit_at_the_bottom_of_a_drop(self):
        # spikes only kill what falls onto them: each needs footing at least two rows higher close by
        for shape, level in self.levels:
            for d in level.doodads:
                if d.type == 'Trap' and d.variation == 0:
                    higher = [(x, y) for x in range(max(0, d.x - 8), min(level.width, d.x + 9))
                              for y in range(d.y + 2, min(level.height, d.y + 14))
                              if level.fg[x][y] in PASSABLE and level.fg[x][y - 1] not in PASSABLE]
                    self.assertTrue(higher, '%s spike at (%d,%d)' % (shape, d.x, d.y))

    def test_cannons_have_room_to_lie_down(self):
        # variation 0 lies over the cell to its left and flies left, variation 1 the mirror image
        for shape, level in self.levels:
            for d in level.doodads:
                if d.type == 'TerrainRotators':
                    self.assertEqual(level.fg[d.x][d.y], 'PropaneBarrel')
                    beside = d.x - 1 if d.variation == 0 else d.x + 1
                    self.assertEqual(level.fg[beside][d.y], 'Empty')
                    self.assertTrue(any(isinstance(a, triggers.Burn) and (a.x, a.y) == (d.x, d.y)
                                        for t in level.triggers for a in t.actions))


@unittest.skipUnless(os.environ.get('BROFORCE_LEVELS'), 'set BROFORCE_LEVELS to a folder of .bfg files to run')
class RealTriggersTest(unittest.TestCase):
    def test_writer_reproduces_real_triggers(self):
        folder = os.environ['BROFORCE_LEVELS']
        block = re.compile(rb' *<TriggerInfo>.*?</TriggerInfo>', re.S)
        same = 0
        for name in os.listdir(folder):
            if not name.lower().endswith('.bfg'):
                continue
            _, xml, _ = container.read_file(os.path.join(folder, name))
            for m in block.finditer(xml):
                raw = m.group(0)
                el = ET.fromstring(b'<r %s>%s</r>' % (NS.encode(), raw))[0]
                t = triggers.parse_trigger(el)
                if t is not None:
                    self.assertEqual('\r\n'.join(t.xml_lines()).encode('utf-8'), raw, name)
                    same += 1
        self.assertGreater(same, 10)


if __name__ == '__main__':
    unittest.main()
