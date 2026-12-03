"""The walkability model: what a bro can and cannot get to without digging."""
import unittest

from brogen import gen
from brogen.gen import reach, rules, themes
from brogen.level import Level


def level(rows):
    """Build a level from text rows (top row first): '#' block, 'H' ladder, anything else empty."""
    height, width = len(rows), len(rows[0])
    lv = Level(width, height)
    for r, row in enumerate(rows):
        for x, ch in enumerate(row):
            if ch == '#':
                lv.fg[x][height - 1 - r] = 'Earth'
            elif ch == 'H':
                lv.fg[x][height - 1 - r] = 'Ladder'
    return lv


def cells(rows, mark):
    height = len(rows)
    return [(x, height - 1 - r) for r, row in enumerate(rows) for x, ch in enumerate(row) if ch == mark]


class FloodTest(unittest.TestCase):
    def reached(self, rows):
        lv = level(rows)
        seen = reach.flood(lv, cells(rows, 'S')[0])
        return all(c in seen for c in cells(rows, 'T'))

    def test_walks_and_steps_up_three(self):
        self.assertTrue(self.reached(['          T ',
                                      '         ###',
                                      '         ###',
                                      'S        ###',
                                      '############']))

    def test_a_ledge_out_of_jump_reach_needs_a_wall_or_a_ladder(self):
        floating = ['             ',
                    '      T      ',
                    '     ###     ',
                    '             ',
                    '             ',
                    '             ',
                    'S            ',
                    '#############']
        self.assertFalse(self.reached(floating))
        with_ladder = [row[:9] + ('H' if 1 < r < 7 else row[9]) + row[10:] for r, row in enumerate(floating)]
        self.assertTrue(self.reached(with_ladder))

    def test_sheer_wall_is_climbed_but_an_overhang_stops_it(self):
        wall = ['        T  ',
                '       ####',
                '       ####',
                '       ####',
                '       ####',
                '       ####',
                'S      ####',
                '###########']
        self.assertTrue(self.reached(wall))
        overhang = ['   T      ',
                    ' #########',
                    '         #',
                    '         #',
                    '         #',
                    '         #',
                    'S        #',
                    '##########']
        # the wall can be climbed, but the roof runs out over the climber's head, and its open end
        # is five cells above the floor with nothing beside it to climb
        self.assertFalse(self.reached(overhang))

    def test_gaps(self):
        self.assertTrue(self.reached(['S        T', '###    ###', '###    ###']))
        # six across: falls short, catches the far bank's face and climbs it
        self.assertTrue(self.reached(['S          T', '###      ###', '###      ###']))
        # nine across over a drop out of the map: no
        self.assertFalse(self.reached(['S             T', '###         ###', '###         ###']))

    def test_fits_through_a_one_cell_gap(self):
        self.assertTrue(self.reached(['##########',
                                      '#   ##   #',
                                      '#S      T#',
                                      '##########']))

    def test_shoots_one_block_but_not_a_thick_wall(self):
        self.assertTrue(self.reached(['##########', '#S  #   T#', '##########']))
        self.assertFalse(self.reached(['##########', '#S  ##  T#', '##########']))


class WalkRuleTest(unittest.TestCase):
    def test_generated_levels_can_be_walked(self):
        names = sorted(themes.THEMES)
        for i in range(32):
            shape = sorted(gen.SHAPES)[i % 4]
            lv = gen.generate_level('walk%d' % i, names[i % 7], 1.0 + i % 6, shape, gen.SIZES[i % 3])
            self.assertEqual(reach.unreachable(lv), [], '%s %d' % (shape, i))
            rules.walk(lv)

    def test_sealed_flag_is_refused(self):
        lv = level(['          ', '       ###', 'S      # #', '##########'])
        lv.add(1, 1, 'SpawnPoint', 1)
        lv.add(8, 1, 'CheckPoint', 0)
        self.assertEqual(reach.unreachable(lv), [])  # one block thick: shot through
        lv.fg[6][1] = 'Earth'
        self.assertEqual(reach.unreachable(lv), [(8, 1)])
        with self.assertRaises(ValueError):
            rules.walk(lv)


if __name__ == '__main__':
    unittest.main()
