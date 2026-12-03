import unittest
import xml.etree.ElementTree as ET

from brogen.level import Campaign, Level


def small_level():
    lv = Level(6, 4, theme='Desert', levelDescription='a <test>')
    for x in range(6):
        lv.fg[x][0] = 'DesertEarth'
        lv.bg[x][1] = 'DesertBackgroundEarth'
    lv.add(1, 1, 'Mook', 3)
    lv.add(4, 1, 'Cage', 0, tag='t1')
    return lv


class LevelXmlTest(unittest.TestCase):
    def test_xml_shape(self):
        xml = Campaign('C & D', levels=[small_level()]).to_xml()
        self.assertTrue(xml.startswith(b'<?xml version="1.0" encoding="utf-8"?>\r\n<Campaign '))
        self.assertTrue(xml.endswith(b'</Campaign>'))
        self.assertNotIn(b'\n', xml.replace(b'\r\n', b''))  # CRLF only
        root = ET.fromstring(xml)
        self.assertEqual(root.findtext('name'), 'C & D')
        md = root.find('levels')[0]
        self.assertEqual((md.get('Width'), md.get('Height')), ('6', '4'))
        cols = md.find('Foreground')
        self.assertEqual(len(cols), 6)
        self.assertEqual([c.text for c in cols[0]], ['DesertEarth', 'Empty', 'Empty', 'Empty'])
        self.assertEqual(md.findtext('levelDescription'), 'a <test>')
        self.assertEqual(md.find('TriggerList').text, None)
        self.assertEqual(len(md.find('DoodadList')), 2)

    def test_round_trip_is_byte_identical(self):
        xml = Campaign('Round trip', levels=[small_level(), Level(3, 3)]).to_xml()
        again = Campaign.from_xml(xml)
        self.assertEqual(again.to_xml(), xml)
        self.assertEqual(again.levels[0].doodads[1].tag, 't1')

    def test_number_format_matches_the_game(self):
        lv = Level(2, 2, cameraSpeed=32.0, bloomEffectM=0.5625)
        lines = lv.xml_lines()
        self.assertIn('      <cameraSpeed>32</cameraSpeed>', lines)
        self.assertIn('      <bloomEffectM>0.5625</bloomEffectM>', lines)
        self.assertIn('      <themeScene />', lines)
        self.assertNotIn('forcedBros', ''.join(lines))

    def test_validation_catches_bad_names(self):
        lv = small_level()
        lv.validate()
        lv.fg[0][0] = 'Dirt'
        with self.assertRaises(ValueError):
            lv.validate()
        lv = small_level()
        lv.add(0, 0, 'Goblin')
        with self.assertRaises(ValueError):
            lv.validate()
        lv = small_level()
        lv.set('theme', 'Moon')
        with self.assertRaises(ValueError):
            lv.validate()
        with self.assertRaises(KeyError):
            lv.set('notASetting', 1)


if __name__ == '__main__':
    unittest.main()
