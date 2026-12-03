"""The director: description language, interpreter, trap simulator, survival search, gates, library,
the model client and the invention loop (against a stand-in server; no model is needed)."""
import copy
import json
import os
import random
import tempfile
import threading
import unittest
import unittest.mock
from http.server import BaseHTTPRequestHandler, HTTPServer

from brogen import gen
from brogen.director import gates, interp, invent, language, library, llm, plan, sim, stage, survive
from brogen.gen import extras, reach, rules
from brogen.gen.lattice import ROOM
from brogen.level import Level
from brogen.triggers import Burn, Collapse, Explosion, SpawnBlock


def example(name):
    return copy.deepcopy(next({k: v for k, v in p.items() if k != 'meta'} for p in library.examples() if p['name'] == name))


FUSE_BARRELS = {
    'name': 'fuse_barrels', 'kind': 'trap',
    'idea': 'Barrels stand in the way. Stepping on the planks in front of them lights them: back off and let them blow.',
    'needs': {'where': ['room', 'cave'], 'min_width': 10, 'min_height': 5, 'min_difficulty': 1},
    'span': {'width': [2, 3], 'zone': 'middle'},
    'build': [{'put': 'block', 'what': 'barrel', 'cols': 'span', 'rows': 'stand'}],
    'trigger': {'cols': ['span.start-3', 'span.start-2']},
    'actions': [{'do': 'burn', 'cols': 'span', 'rows': 'stand', 'delay': 0.2}],
    'tell': 'planks'}


class LanguageTest(unittest.TestCase):
    def test_examples_are_valid_and_cover_both_kinds(self):
        kinds = set()
        for piece in library.examples():
            spec = language.validate({k: v for k, v in piece.items() if k != 'meta'})
            kinds.add(spec['kind'])
            self.assertEqual(spec['needs']['far_wall'], 'any')
        self.assertEqual(kinds, {'trap', 'layout'})

    def test_bad_descriptions_are_refused_with_the_field_named(self):
        cases = [
            (lambda s: s.update(name='Bad Name'), 'name'),
            (lambda s: s['build'][0].update(cols='column 4'), 'build[0].cols'),
            (lambda s: s['build'][0].update(depth=9), 'build[0].depth'),
            (lambda s: s['actions'][0].update(delay=99), 'actions[0].delay'),
            (lambda s: s['actions'][0].update(do='teleport'), 'actions[0]'),
            (lambda s: s.update(extra=1), ''),
            (lambda s: s.pop('span'), 'span'),
            (lambda s: s['span'].update(width=[5, 2]), 'span.width'),
        ]
        for change, where in cases:
            spec = example('spike_pit')
            change(spec)
            with self.assertRaises(language.SpecError) as c:
                language.validate(spec)
            self.assertEqual(c.exception.where, where)
        layout = example('catwalk')
        layout['trigger'] = {'cols': 'span'}
        with self.assertRaises(language.SpecError):
            language.validate(layout)

    def test_schema_and_reference_come_from_the_same_tables(self):
        for kind in language.KINDS:
            schema = language.schema(kind)
            json.dumps(schema)  # plain data
            self.assertEqual(schema['properties']['kind'], {'const': kind})
            text = language.reference(kind)
            for block in language.BLOCKS:
                self.assertIn(block, text)
        trap = language.reference('trap')
        for name in list(language.DOODADS) + list(language.ACTIONS):
            self.assertIn(name, trap)
        self.assertNotIn('trigger', language.schema('layout')['properties'])


class InterpTest(unittest.TestCase):
    def test_columns_follow_the_way_the_players_walk(self):
        spec = language.validate(example('spike_pit'))
        for entry in 'LR':
            b, cell, start = gates.test_room(12, 6, ROOM, entry, True)
            p = interp.plan(spec, b, cell, 3.0, entry, None, random.Random(1), guard=False)
            first, last = p.frame.span
            self.assertEqual(first < last, entry == 'L')
            xs = sorted({x for x, _ in p.digs})
            self.assertEqual(xs, list(range(min(first, last), max(first, last) + 1)))
            self.assertEqual({y for _, y in p.digs}, set(range(cell.y0 - 5, cell.y0 - 1)))
            # the lid goes in the order it is walked over
            order = [a.x for a in sorted(p.actions, key=lambda a: a.delay)]
            self.assertEqual(order, sorted(order, reverse=entry == 'R'))
            self.assertEqual(p.zone, (xs[0], cell.y0, xs[-1], cell.y0 + 2))
            self.assertTrue(p.tell and p.visible)

    def test_a_plan_touches_nothing_until_it_is_applied(self):
        spec = language.validate(example('barrel_shelf'))
        b, cell, start = gates.test_room(12, 6, ROOM, 'L', True)
        before = [list(col) for col in b.fg]
        p = interp.plan(spec, b, cell, 3.0, 'L', None, random.Random(2), guard=False)
        self.assertEqual(before, [list(col) for col in b.fg])
        self.assertFalse(b.level.triggers)
        interp.apply(b, cell, p)
        self.assertEqual(len(b.level.triggers), 1)
        self.assertTrue(b.level.triggers[0].name.startswith('barrel_shelf '))
        self.assertTrue(any('Barrel' in col for col in b.fg))
        b.level.validate()

    def test_what_does_not_fit_is_refused(self):
        b, cell, start = gates.test_room(9, 5, ROOM, 'L', True)
        with self.assertRaises(interp.NoFit) as c:  # needs a higher room
            interp.plan(language.validate(example('barrel_shelf')), b, cell, 3.0, 'L', None, random.Random(3))
        self.assertFalse(c.exception.fault)
        b, cell, start = gates.test_room(12, 6, ROOM, 'L', True)
        backwards = example('spike_pit')
        backwards['trigger'] = {'cols': ['span.end', 'span.start']}  # far end first: read as the same stretch
        p = interp.plan(language.validate(backwards), b, cell, 3.0, 'L', None, random.Random(3), guard=False)
        self.assertEqual((p.zone[0], p.zone[2]), tuple(sorted(p.frame.span)))
        buried = example('barrel_shelf')
        buried['build'][0]['rows'] = 'floor-1'
        with self.assertRaises(interp.NoFit) as c:  # a contradiction, wherever it is built
            interp.plan(language.validate(buried), b, cell, 3.0, 'L', None, random.Random(3), guard=False)
        self.assertTrue(c.exception.fault)
        self.assertIn('below the room', c.exception.reason)


class SimTest(unittest.TestCase):
    def setUp(self):
        self.b, self.cell, self.start = gates.test_room(12, 6, ROOM, 'L', True)
        self.y0 = self.cell.y0

    def world(self, blocks):
        for x, y, terrain in blocks:
            self.b.fg[x][y] = terrain
        return sim.World.window(self.b, self.cell)

    def test_a_barrel_falls_when_its_shelf_goes_and_explodes_where_it_lands(self):
        x, top = self.cell.x0 + 5, self.cell.y1
        w = self.world([(x, top - 1, 'Stone'), (x, top, 'Barrel')])
        out = sim.run(w, [Collapse(x, top - 1, 0.5)])
        blasts = [(t0, cells) for t0, t1, cells, what in out.hazards if what == 'an explosion']
        self.assertEqual(len(blasts), 1)
        self.assertAlmostEqual(blasts[0][0], 0.52 + sim.fall_time(top - self.y0), places=2)
        self.assertIn((x, self.y0), blasts[0][1])
        self.assertIn((x + 3, self.y0), blasts[0][1])
        self.assertNotIn((x + 4, self.y0), blasts[0][1])
        self.assertTrue(out.final.free(x, top) and out.final.free(x, top - 1))
        falling = [cells for _, _, cells, what in out.hazards if what == 'a falling barrel']
        self.assertEqual(len(falling), top - self.y0)

    def test_blocks_appear_and_are_taken_away_again(self):
        x = self.cell.x0 + 4
        w = self.world([])
        out = sim.run(w, [SpawnBlock(x, self.y0, 'Wood', 0.2), Collapse(x, self.y0, 3.0)])
        frames = out.frames()
        self.assertTrue(frames[0][0].free(x, self.y0))
        self.assertTrue(frames[4][0].block(x, self.y0))
        self.assertTrue(out.final.free(x, self.y0))

    def test_fire_sets_barrels_off_and_they_set_each_other_off(self):
        x = self.cell.x0 + 4
        w = self.world([(x, self.y0, 'Barrel'), (x + 2, self.y0, 'Barrel')])
        out = sim.run(w, [Burn(x, self.y0, 0.0)])
        times = sorted(t0 for t0, _, _, what in out.hazards if what == 'an explosion')
        self.assertEqual(len(times), 2)
        self.assertAlmostEqual(times[0], sim.FUSE, places=2)
        self.assertAlmostEqual(times[1], sim.FUSE + 0.15, places=2)

    def test_small_blasts_are_only_for_show(self):
        out = sim.run(self.world([]), [Explosion(self.cell.x0 + 4, self.y0, 0.0, damage=0)])
        self.assertFalse(out.hazards)


class SurviveTest(unittest.TestCase):
    def check(self, spec, room=(12, 6, ROOM, 'L', True)):
        b, cell, start = gates.test_room(*room)
        p = interp.plan(language.validate(spec), b, cell, 3.0, room[3], None, random.Random(5), guard=False)
        world = sim.World.window(b, cell, p)
        return survive.check(world, p.zone, p.actions, start, 1 if room[3] == 'L' else -1,
                             (cell.x0, cell.y0, cell.x1, cell.y1)), p

    def test_a_bro_jumps_three_blocks_high(self):
        b, cell, start = gates.test_room(16, 9, ROOM, 'L', True)
        w = sim.World.window(b, cell)
        mid = cell.x0 + 7
        closure = {(mid, cell.y0, survive.G)}
        stack = list(closure)
        while stack:
            for new, passed, fast in survive.moves(w, stack.pop()):
                if new not in closure and abs(new[0] - mid) <= 4:  # stay off the walls, which can be climbed
                    closure.add(new)
                    stack.append(new)
        self.assertEqual(max(y for x, y, mode in closure), cell.y0 + 3)

    def test_a_bro_falls_when_the_floor_goes(self):
        b, cell, start = gates.test_room(12, 6, ROOM, 'L', True)
        w = sim.World.window(b, cell)
        x = cell.x0 + 5
        for y in range(cell.y0 - 4, cell.y0):
            for c in (x - 1, x, x + 1):
                w.fg[(c, y)] = 'Empty'
        (state, passed, fast), = survive.moves(w, (x, cell.y0, survive.G), run=1)
        self.assertEqual(state, (x + 1, cell.y0 - 1, -2))

    def test_spike_pit_kills_the_careless_and_spares_the_careful(self):
        v, p = self.check(example('spike_pit'))
        self.assertEqual(v.naive, 'killed')
        self.assertTrue(v.aware and v.after and v.teeth)
        self.assertTrue(v.fair(p.visible))

    def test_a_blast_nobody_can_outrun_is_unfair(self):
        spec = example('rolling_charges')
        spec['span'] = {'width': [6, 6], 'zone': 'middle'}
        spec['trigger'] = {'cols': 'span'}
        spec['actions'] = [{'do': 'explode', 'cols': 'span', 'rows': 'stand', 'delay': 0.0}]
        v, p = self.check(spec)
        self.assertEqual(v.naive, 'killed')
        self.assertFalse(v.aware)
        self.assertTrue(v.wiped)

    def test_being_walled_in_for_good_is_caught(self):
        spec = example('lock_in')
        spec['actions'] = [
            {'do': 'spawn_block', 'what': 'stone', 'cols': ['span.start-1', 'span.start'], 'rows': ['stand', 'top'], 'delay': 0.25},
            {'do': 'spawn_block', 'what': 'stone', 'cols': ['span.end', 'span.end+1'], 'rows': ['stand', 'top'], 'delay': 0.25}]
        v, p = self.check(spec, (16, 6, ROOM, 'L', True))
        self.assertFalse(v.aware)
        self.assertFalse(v.wiped)
        self.assertTrue(v.cut)
        ok, _ = self.check(example('lock_in'), (16, 6, ROOM, 'L', True))
        self.assertTrue(ok.aware and ok.after)
        self.assertEqual(ok.naive, 'stopped')


class GatesTest(unittest.TestCase):
    def test_every_shipped_example_passes(self):
        for piece in library.examples():
            spec = {k: v for k, v in piece.items() if k != 'meta'}
            report = gates.judge(spec, tier=library.classify(spec))
            self.assertTrue(report.ok, '%s: %s' % (spec['name'], report.faults))
            self.assertGreaterEqual(report.grade['rooms'], 4, spec['name'])

    def test_a_new_idea_passes_and_a_renamed_one_does_not(self):
        known = library.examples()
        self.assertTrue(gates.judge(FUSE_BARRELS, known, tier=1).ok)
        twin = example('spike_pit')
        twin.update(name='deeper_pit')
        twin['span']['width'] = [4, 5]
        twin['actions'][0]['stagger'] = 0.06
        report = gates.judge(twin, known, tier=1)
        self.assertFalse(report.ok)
        self.assertIn('too close to "spike_pit"', report.text())

    def test_a_trap_that_does_nothing_is_dropped(self):
        dud = copy.deepcopy(FUSE_BARRELS)
        dud.update(name='far_bang', build=[],
                   actions=[{'do': 'explode', 'cols': 'room.far', 'rows': 'top', 'delay': 8.0}],
                   trigger={'cols': ['room.entry+2', 'room.entry+3']}, span={'width': [2, 2], 'zone': 'entry'})
        report = gates.judge(dud)
        self.assertFalse(report.ok)
        self.assertIn('does nothing', report.text())

    def test_each_difficulty_asks_for_its_own_kind_of_trap(self):
        reflexes = example('spike_pit')      # anyone who reacts once it goes off gets clear
        warning = example('barrel_shelf')    # only reading the shelf gets everyone through
        nobody = example('barrel_shelf')
        nobody['actions'][0].update(delay=0.0, stagger=0.0)  # all at once: nobody gets clear in a low room
        nobody['name'] = 'instant_shelf'
        # the shelf kills a player who walks in in too few of the rooms to count as deadly
        for spec, passes in ((reflexes, [1]), (warning, [2]), (nobody, [3])):
            self.assertEqual([t for t in (1, 2, 3) if gates.judge(spec, tier=t).ok], passes, spec['name'])
        self.assertIn('makes it an easy trap', gates.judge(reflexes, tier=2).text())
        self.assertIn('cannot be beaten on reflexes', gates.judge(warning, tier=1).text())
        self.assertEqual(library.classify(reflexes), 1)
        self.assertEqual(library.classify(warning), 2)

    def test_reports_show_the_room_and_what_happened(self):
        spec = example('barrel_shelf')
        spec['actions'][0].update(delay=0.0, stagger=0.0)  # all at once: no time to get clear in a low room
        report = gates.judge(spec)
        self.assertFalse(report.ok)
        text = report.text()
        self.assertIn('nobody can live through it', text)
        self.assertIn('BBB', text)
        self.assertIn('explosion at', text)

    def test_layouts_must_leave_the_room_usable(self):
        wall = example('ziggurat')
        wall.update(name='plug', build=[{'put': 'block', 'what': 'wall', 'cols': 'span', 'rows': ['stand', 'top']}],
                    span={'width': [2, 2], 'zone': 'middle'})
        report = gates.judge(wall)
        self.assertFalse(report.ok)
        self.assertIn('can no longer be crossed', report.text())


class StageTest(unittest.TestCase):
    def test_library_pieces_are_built_into_levels_that_still_pass_every_rule(self):
        pieces = [language.validate(example(n)) for n in ('lock_in', 'catwalk', 'ziggurat')] + [language.validate(FUSE_BARRELS)]
        seen = set()
        for i, shape in enumerate(('ascent', 'descent', 'sprawl', 'ascent')):
            campaign = gen.generate_campaign('stage%d' % i, levels=1, difficulty=3.0 + i % 2, shape=shape, pieces=pieces)
            level = campaign.levels[0]
            rules.walk(level)
            level.validate()
            seen.update(level.pieces)
            named = [t.name for t in level.triggers if not t.name.startswith('brogen')]
            self.assertEqual(sorted(n.rsplit(' ', 1)[0] for n in named),
                             sorted(p for p in level.pieces if p in ('lock_in', 'fuse_barrels')))
        self.assertTrue({'lock_in', 'catwalk'} & seen, seen)
        self.assertFalse(extras.TRAPS or extras.LAYOUTS)  # nothing left behind for plain generation

    def test_survivability_is_only_required_below_difficulty_five(self):
        real = survive.check

        def nobody_lives(*args, **kw):  # the real search, with every player killed: the room still has to stay crossable
            v = real(*args, **kw)
            v.blind = v.aware = False
            return v

        def placed(difficulty):
            out = []
            for i, shape in enumerate(('ascent', 'descent', 'sprawl') * 2):
                level = gen.generate_campaign('deadly%d' % i, levels=1, difficulty=difficulty, shape=shape,
                                              pieces=[language.validate(FUSE_BARRELS)]).levels[0]
                rules.walk(level)  # the way through must still be there either way
                level.validate()
                out += level.pieces
            return out
        with unittest.mock.patch.object(stage.survive, 'check', nobody_lives):
            self.assertEqual(placed(stage.UNCHECKED_FROM - 0.5), [])
            self.assertIn('fuse_barrels', placed(stage.UNCHECKED_FROM))

    def test_pieces_only_go_into_levels_hard_enough_for_them(self):
        def piece(name, tier):
            return dict(language.validate(dict(FUSE_BARRELS, name=name)), meta={'difficulty': tier})
        pieces = [piece('soft', 1), piece('mean', 2), piece('lethal', 3)]
        for d, offered in ((2.0, ['soft']), (3.0, ['soft', 'mean']), (5.0, ['soft', 'mean', 'lethal'])):
            with stage.use(pieces, difficulty=d):
                weights = {fn.__name__: w for fn, w, _ in extras.TRAPS}
            self.assertEqual(sorted(weights), sorted(offered), d)
            self.assertEqual(max(weights, key=weights.get), offered[-1], d)  # the one that suits it best
        self.assertFalse(extras.TRAPS)
        level = gen.generate_campaign('tiers', levels=1, difficulty=2.0, shape='ascent', pieces=pieces).levels[0]
        self.assertFalse({'mean', 'lethal'} & set(level.pieces))

    def test_old_pieces_get_a_difficulty_once(self):
        with tempfile.TemporaryDirectory() as folder:
            library.save(language.validate(example('spike_pit')), {'rating': 0}, folder)
            library.save(language.validate(example('barrel_shelf')), {'rating': 0}, folder)
            library.save(language.validate(example('ziggurat')), {'rating': 0}, folder)
            got = {p['name']: p['meta']['difficulty'] for p in library.load(folder)}
            self.assertEqual(got, {'spike_pit': 1, 'barrel_shelf': 2, 'ziggurat': 1})
            with open(library.path('barrel_shelf', folder), encoding='utf-8') as f:
                self.assertEqual(json.load(f)['meta'], {'rating': 0, 'difficulty': 2})  # written back

    def test_plain_generation_does_not_use_the_library(self):
        level = gen.generate_level('plain', 'Jungle', 3.0, 'ascent', 'medium')
        self.assertEqual(level.pieces, [])
        self.assertTrue(all(t.name.startswith('brogen') for t in level.triggers))


class SawWalkTest(unittest.TestCase):
    def level(self):
        lv = Level(30, 14)
        for x in range(30):
            lv.fg[x][0] = 'Earth'
        return lv

    def test_a_saw_in_the_way_can_be_shot_loose_from_its_own_floor(self):
        lv = self.level()
        for x in range(30):
            lv.fg[x][4] = 'Earth'  # a tunnel three high: the blade fills it
        lv.add(15, 2, 'Trap', 2)
        self.assertIn((25, 1), reach.walk(lv, (3, 1)))
        self.assertNotIn((25, 1), reach.flood(lv, (3, 1), frozenset(c for box in reach.saw_boxes(lv) for c in box)))

    def test_a_saw_at_the_head_of_a_ladder_closes_it(self):
        lv = self.level()
        for x in range(10, 30):
            for y in range(1, 8):
                lv.fg[x][y] = 'Earth'  # a cliff; the only way up is the ladder against it
        for y in range(1, 8):
            lv.fg[9][y] = 'Ladder'
        self.assertIn((15, 8), reach.walk(lv, (3, 1)))
        lv.add(9, 9, 'Trap', 2)  # its reach covers the top of the ladder and nobody can get level with it
        self.assertNotIn((15, 8), reach.walk(lv, (3, 1)))


class Scripted(BaseHTTPRequestHandler):
    replies = []
    requests = []
    models = ['gpt-oss-20b']

    def log_message(self, *args):
        pass

    def _send(self, body):
        data = json.dumps(body).encode('utf-8')
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._send({'object': 'list', 'data': [{'id': m} for m in self.models]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])).decode('utf-8'))
        Scripted.requests.append(body)
        reply = Scripted.replies.pop(0)
        self._send({'choices': [{'finish_reason': 'stop', 'message': {
            'content': reply if isinstance(reply, str) else json.dumps(reply), 'reasoning_content': 'thinking...'}}],
            'usage': {'completion_tokens': 50}})


class ModelTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(('127.0.0.1', 0), Scripted)
        cls.url = 'http://127.0.0.1:%d' % cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        Scripted.replies, Scripted.requests, Scripted.models = [], [], ['some-other-model', 'gpt-oss-20b']

    def test_refused_pieces_go_back_with_the_reasons_and_good_ones_are_saved(self):
        dud = copy.deepcopy(FUSE_BARRELS)
        dud['actions'] = [{'do': 'burn', 'cols': 'span', 'rows': 'top', 'delay': 0.2}]  # nothing up there burns
        Scripted.replies = [dud, 'Here you go: ' + json.dumps(FUSE_BARRELS)]
        lines = []
        with tempfile.TemporaryDirectory() as folder:
            kept = invent.run(llm.Client(self.url), 'trap', 1, folder, brief='something with barrels', say=lines.append,
                              tier=1)
            self.assertEqual([p['name'] for p in kept], ['fuse_barrels'])
            saved = library.load(folder)
            self.assertEqual(saved[0]['meta']['model'], 'gpt-oss-20b')
            self.assertEqual(saved[0]['meta']['rounds'], 2)
            self.assertEqual(saved[0]['meta']['difficulty'], 1)
            self.assertEqual(library.rate('fuse_barrels', -1, folder)['rating'], -1)
            library.rate('fuse_barrels', -1, folder)
            self.assertTrue(library.rate('fuse_barrels', -1, folder)['retired'])
            self.assertEqual(library.load(folder), [])
        first, second = Scripted.requests
        self.assertEqual(first['model'], 'gpt-oss-20b')
        self.assertEqual(first['response_format']['type'], 'json_schema')
        self.assertEqual(first['response_format']['json_schema']['schema'], language.schema('trap'))
        self.assertIn('something with barrels', first['messages'][-1]['content'])
        self.assertIn('spike_pit', first['messages'][-1]['content'])
        self.assertIn('DIFFICULTY 1 of 3, EASY', first['messages'][-1]['content'])
        self.assertIn('An EASY trap is kept only if', first['messages'][-1]['content'])
        self.assertEqual(len(second['messages']), 4)
        self.assertIn('nothing there burns', second['messages'][-1]['content'])
        self.assertTrue(any('refused' in line for line in lines))

    def test_an_empty_answer_is_asked_again_without_the_schema(self):
        Scripted.replies = ['', {'ok': True}]
        got, raw = llm.Client(self.url).ask_json([{'role': 'user', 'content': 'hello'}], {'type': 'object'})
        self.assertEqual(got, {'ok': True})
        self.assertIn('response_format', Scripted.requests[0])
        self.assertNotIn('response_format', Scripted.requests[1])
        Scripted.replies = ['no json here', 'still none']
        with self.assertRaises(llm.LLMError):
            llm.Client(self.url).ask_json([{'role': 'user', 'content': 'hello'}], {'type': 'object'})

    def test_a_server_without_a_model_says_what_to_do(self):
        Scripted.models = []
        with tempfile.TemporaryDirectory() as folder, self.assertRaises(llm.LLMError) as c:
            invent.run(llm.Client(self.url), 'trap', 1, folder, say=lambda text: None)
        self.assertIn('no model loaded', str(c.exception))
        with self.assertRaises(llm.LLMError) as c:
            llm.Client('http://127.0.0.1:9').models()
        self.assertIn('cannot reach', str(c.exception))

    def test_a_plan_from_the_model_shapes_the_campaign(self):
        Scripted.replies = [{'name': 'Operation Long Drop', 'story': 'Down the mountain and into the fire.', 'levels': [
            {'title': 'The Summit', 'theme': 'Forest', 'shape': 'descent', 'pieces': ['fuse_barrels']},
            {'title': 'Second Summit', 'theme': 'Atlantis', 'shape': 'descent', 'pieces': ['nonsense']}]}]
        pieces = [dict(language.validate(FUSE_BARRELS), meta={})]
        got = plan.ask(llm.Client(self.url), 2, 3.0, pieces, 'a long way down')
        self.assertEqual(got['name'], 'Operation Long Drop')
        self.assertEqual([lv['theme'] for lv in got['levels']], ['Forest', None])
        self.assertNotEqual(got['levels'][0]['shape'], got['levels'][1]['shape'])
        self.assertEqual(got['levels'][1]['pieces'], [])
        campaign = gen.generate_campaign('planned', levels=2, pieces=pieces, plan=got)
        self.assertEqual(campaign.name, 'Operation Long Drop')
        self.assertEqual(campaign.levels[0].settings.get('theme'), 'Forest')
        self.assertIn('The Summit', campaign.levels[0].settings.get('levelDescription') or '')
        self.assertIn('fuse_barrels', Scripted.requests[0]['response_format']['json_schema']['schema']
                      ['properties']['levels']['items']['properties']['pieces']['items']['enum'])


if __name__ == '__main__':
    unittest.main()
