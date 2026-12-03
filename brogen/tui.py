"""Text UI: generate campaigns, browse and delete the generated ones, look at their maps, run the director.

Needs the third-party ``textual`` package (``pip install textual``); the rest of brogen stays
standard library only. Start it with ``python -m brogen tui``.

Everything slow (writing files, decoding a campaign, asking the model) runs in a worker thread and
reports back through ``call_from_thread``, so the screen never freezes.
"""
import argparse
import json
import os

from rich.color import Color
from rich.segment import Segment
from rich.style import Style
from rich.text import Text
from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, HorizontalGroup, Vertical, VerticalScroll
from textual.geometry import Size
from textual.screen import ModalScreen
from textual.scroll_view import ScrollView
from textual.strip import Strip
from textual.widgets import (Button, Checkbox, DataTable, Footer, Header, Input, Label, RichLog, Select, Static,
                             TabbedContent, TabPane)

from . import cli, files, gen, paths, preview
from .gen import themes
from .level import EMPTY

MIXED = 'mixed'
UPPER_HALF = '▀'


# ---- the map ----------------------------------------------------------------------------------

def map_rows(level, step=1):
    """The level as rows of coloured half-block characters, top row first, as Textual strips.

    One character is ``step`` columns by 2 x ``step`` rows. Same colours as the PNG preview: blocks,
    darker background walls, sky, and one marked cell per enemy, cage, checkpoint, spawn, boss and
    hazard. Neighbouring cells of the same colours are merged into one segment.
    """
    w, h = level.width, level.height
    sky = preview.SKY.get(level.settings.get('theme'), (126, 178, 214))
    marks = {}
    for d in level.doodads:
        marker = preview.MARKERS.get(d.type)
        if marker and 0 <= d.x < w and 0 <= d.y < h:
            marks[(d.x // step, d.y // step)] = marker[0]

    def colour(x, y):
        mark = marks.get((x // step, y // step))
        if mark is not None:
            return mark
        t = level.fg[x][y]
        if t != EMPTY:
            return preview._colour(t, False)
        b = level.bg[x][y]
        return preview._colour(b, True) if b != EMPTY else sky

    styles = {}
    columns = range(0, w, step)
    rows = list(range(h - 1, -1, -step))
    out = []
    for i in range(0, len(rows), 2):
        upper = rows[i]
        lower = rows[i + 1] if i + 1 < len(rows) else None
        segments, run, last = [], 0, None
        for x in columns:
            pair = (colour(x, upper), colour(x, lower) if lower is not None else (0, 0, 0))
            if pair != last and run:
                segments.append(Segment(UPPER_HALF * run, styles[last]))
                run = 0
            if pair not in styles:
                styles[pair] = Style(color=Color.from_rgb(*pair[0]), bgcolor=Color.from_rgb(*pair[1]))
            last = pair
            run += 1
        if run:
            segments.append(Segment(UPPER_HALF * run, styles[last]))
        out.append(Strip(segments, len(columns)))
    return out


LEGEND = ('[rgb(40,230,80)]■[/] start  [rgb(150,0,190)]■[/] boss  [white]■[/] flag  '
          '[rgb(250,220,40)]■[/] cage  [rgb(224,48,48)]■[/] enemy  [rgb(255,150,0)]■[/] hazard')


class MapView(ScrollView, can_focus=True):
    """A scrollable map of one level; + and - zoom out and in.

    Uses the line API: the rows are built once per level and zoom, and drawing a frame only crops
    the visible rows, so scrolling and switching levels stay quick on large maps.
    """

    BINDINGS = [Binding('minus', 'zoom(1)', 'Zoom out'), Binding('plus,equals_sign', 'zoom(-1)', 'Zoom in')]
    CACHE = 24  # built maps kept around (level, zoom)

    def __init__(self, **kw):
        super().__init__(**kw)
        self.level = None
        self.step = 1
        self.rows = []
        self._built = {}

    def on_mount(self):
        self.clear('Pick a level to see its map.')

    def show(self, level):
        if level is not self.level:
            self.level = level
            self.scroll_to(0, 0, animate=False)
        self._draw()

    def clear(self, message=''):
        self.level = None
        self._set_rows([Strip([Segment(message)])] if message else [])

    def action_zoom(self, change):
        self.step = max(1, min(4, self.step + change))
        self._draw()

    def _draw(self):
        if self.level is None:
            return
        key = (id(self.level), self.step)
        rows = self._built.get(key)
        if rows is None or rows[0] is not self.level:
            if len(self._built) >= self.CACHE:
                self._built.pop(next(iter(self._built)))
            rows = self._built[key] = (self.level, map_rows(self.level, self.step))
        self._set_rows(rows[1])

    def _set_rows(self, rows):
        self.rows = rows
        self.virtual_size = Size(max((r.cell_length for r in rows), default=0), len(rows))
        self.refresh()

    def render_line(self, y):
        scroll_x, scroll_y = self.scroll_offset
        i = scroll_y + y
        width = self.scrollable_content_region.width
        if 0 <= i < len(self.rows):
            return self.rows[i].crop_extend(scroll_x, scroll_x + width, self.rich_style)
        return Strip.blank(width, self.rich_style)


# ---- dialogs ----------------------------------------------------------------------------------

class Confirm(ModalScreen):
    """Yes / no question; dismisses with True or False."""

    BINDINGS = [Binding('escape', 'dismiss(False)', 'Cancel'), Binding('y', 'dismiss(True)', 'Yes', show=False),
                Binding('n', 'dismiss(False)', 'No', show=False)]

    def __init__(self, question):
        super().__init__()
        self.question = question

    def compose(self):
        with Vertical(id='dialog'):
            yield Label(self.question, id='question')
            with Horizontal(id='dialog-buttons'):
                yield Button('Yes', variant='error', id='yes')
                yield Button('No', variant='primary', id='no')

    def on_mount(self):
        self.query_one('#no', Button).focus()

    @on(Button.Pressed)
    def _answer(self, event):
        self.dismiss(event.button.id == 'yes')


# ---- the app ----------------------------------------------------------------------------------

def _field(label, widget):
    return Vertical(Label(label, classes='field-label'), widget, classes='field')


class BrogenApp(App):
    TITLE = 'brogen'
    SUB_TITLE = 'Broforce campaign generator'
    CSS = """
    TabPane { padding: 0 1; }
    .field { height: auto; margin-bottom: 1; }
    .field-label { color: $text-muted; }
    .form { width: 50; min-width: 50; padding-right: 1; }
    .form Checkbox { margin-bottom: 1; }
    .buttons { height: auto; margin-bottom: 1; }
    .buttons Button { margin-right: 1; }
    RichLog { border: round $primary; }
    .side { width: 1fr; }
    #campaigns-left { width: 2fr; }
    #campaigns-right { width: 3fr; }
    #campaign-table { height: 1fr; }
    #level-table { height: 1fr; }
    #map { border: round $primary; height: 1fr; }
    #map:focus { border: round $accent; }
    #level-info { height: auto; }
    #legend { height: 1; color: $text-muted; }
    #library-table { width: 3fr; }
    #piece { width: 2fr; border: round $primary; }
    #settings { width: 100; }
    Confirm { align: center middle; }
    #dialog { width: 70; height: auto; border: thick $error; background: $surface; padding: 1 2; }
    #question { width: 100%; margin-bottom: 1; }
    #dialog-buttons { height: auto; align-horizontal: center; }
    #dialog-buttons Button { margin: 0 1; }
    """
    BINDINGS = [
        Binding('f1', "show_tab('generate')", 'Generate'),
        Binding('f2', "show_tab('campaigns')", 'Campaigns'),
        Binding('f3', "show_tab('library')", 'Library'),
        Binding('f4', "show_tab('invent')", 'Invent'),
        Binding('f5', "show_tab('settings')", 'Settings'),
        Binding('ctrl+g', 'generate', 'Generate now'),
        Binding('ctrl+q', 'quit', 'Quit'),
    ]

    def __init__(self, out=None, library_dir=None, url=None, model=None, effort=None):
        super().__init__()
        self.start = {'out': out or os.environ.get('BROFORCE_LEVELS') or paths.find_levels_dir() or '',
                      'library': library_dir or '', 'url': url or '', 'model': model or '', 'effort': effort or 'low'}
        self.campaign = None     # the campaign shown in the Campaigns tab
        self.campaign_path = None
        self.pieces = {}         # library table row key -> (source, piece)
        self._level_timer = None

    # ---- layout

    def compose(self) -> ComposeResult:
        yield Header()
        with TabbedContent(initial='generate'):
            with TabPane('Generate', id='generate'):
                yield from self._generate_tab()
            with TabPane('Campaigns', id='campaigns'):
                yield from self._campaigns_tab()
            with TabPane('Library', id='library'):
                yield from self._library_tab()
            with TabPane('Invent', id='invent'):
                yield from self._invent_tab()
            with TabPane('Settings', id='settings-tab'):
                yield from self._settings_tab()
        yield Footer()

    def _generate_tab(self):
        any_theme = [('mixed', MIXED)] + [(t, t) for t in sorted(themes.THEMES)]
        shapes = [('mixed (ascent, descent, sprawl)', MIXED)] + [(s, s) for s in sorted(gen.SHAPES)]
        with Horizontal():
            with VerticalScroll(classes='form'):
                yield _field('Levels (1-30)', Input('5', type='integer', id='g-levels'))
                yield _field('Difficulty (1 gentle, 5 brutal, 10 merciless)', Input('3', type='number', id='g-difficulty'))
                yield _field('Theme', Select(any_theme, value=MIXED, allow_blank=False, id='g-theme'))
                yield _field('Level shape', Select(shapes, value=MIXED, allow_blank=False, id='g-shape'))
                yield _field('Length', Select([(s, s) for s in gen.SIZES], value='medium', allow_blank=False,
                                              id='g-length'))
                yield _field('Seed (empty = random)', Input(id='g-seed'))
                yield _field('Campaigns to generate (1-50)', Input('1', type='integer', id='g-count'))
                yield _field('Name (empty = from the seed)', Input(id='g-name'))
                yield _field('Format', Select([('bfg - published (recommended)', 'bfg'),
                                               ('bfc - unpublished, opens in the level editor', 'bfc')],
                                              value='bfg', allow_blank=False, id='g-format'))
                yield _field('PNG previews into folder (empty = none)', Input(id='g-preview'))
                yield Checkbox('Mix in invented library pieces', id='g-library')
                yield Checkbox('Let the local model plan the campaign', id='g-director')
                yield _field('Director brief', Input(placeholder='e.g. a long way down into hell', id='g-brief'))
                with HorizontalGroup(classes='buttons'):
                    yield Button('Generate', variant='success', id='g-go')
            yield RichLog(id='g-log', wrap=True, markup=False, classes='side')

    def _campaigns_tab(self):
        with Horizontal():
            with Vertical(id='campaigns-left'):
                with HorizontalGroup(classes='buttons'):
                    yield Button('Refresh', id='c-refresh')
                    yield Button('Delete', variant='warning', id='c-delete')
                    yield Button('Delete all generated', variant='error', id='c-clean')
                yield Input(placeholder='Open any .bfg/.bfc file: type its path and press Enter', id='c-open')
                yield DataTable(id='campaign-table', cursor_type='row', zebra_stripes=True)
                yield DataTable(id='level-table', cursor_type='row', zebra_stripes=True)
            with Vertical(id='campaigns-right'):
                yield Static('', id='level-info')
                yield Static(LEGEND, id='legend')
                yield MapView(id='map')

    def _library_tab(self):
        with HorizontalGroup(classes='buttons'):
            yield Button('Refresh', id='l-refresh')
            yield Button('Rate up', variant='success', id='l-up')
            yield Button('Rate down', variant='warning', id='l-down')
        with Horizontal():
            yield DataTable(id='library-table', cursor_type='row', zebra_stripes=True)
            with VerticalScroll(id='piece'):
                yield Static('Pick a piece to see its description and gate report.', id='piece-text')

    def _invent_tab(self):
        with Horizontal():
            with VerticalScroll(classes='form'):
                yield _field('What to invent', Select([('traps and layouts, alternating', 'any'), ('trap', 'trap'),
                                                       ('room layout', 'layout')],
                                                      value='trap', allow_blank=False, id='i-kind'))
                yield _field('Difficulty of the piece', Select(
                    [('1 easy - beaten on reflexes; any level', 1),
                     ('2 hard - read the warning or die; levels 3+', 2),
                     ('3 deadly - no survival checks; levels 5+', 3)], value=2, allow_blank=False, id='i-difficulty'))
                yield _field('How many', Input('1', type='integer', id='i-count'))
                yield _field('Tries at fixing a refused piece', Input('4', type='integer', id='i-rounds'))
                yield _field('Brief (what you would like)', Input(placeholder='e.g. no barrels: saws, mines, crates',
                                                                  id='i-brief'))
                with HorizontalGroup(classes='buttons'):
                    yield Button('Invent', variant='success', id='i-go')
                yield Static('The model server and effort are set on the Settings tab. Pieces that pass the gates '
                             'are saved to the library.', classes='field-label')
            yield RichLog(id='i-log', wrap=True, markup=False, classes='side')

    def _settings_tab(self):
        with VerticalScroll(id='settings'):
            yield _field('Levels folder (where campaigns are written; empty = detect the game)',
                         Input(self.start['out'], id='s-out'))
            yield _field('Library folder (invented pieces; empty = library/ next to the package)',
                         Input(self.start['library'], id='s-library'))
            yield _field('Model server URL (empty = $BROGEN_LLM_URL or http://127.0.0.1:9931)',
                         Input(self.start['url'], id='s-url'))
            yield _field('Model name (empty = the one the server has loaded)', Input(self.start['model'], id='s-model'))
            yield _field('Effort (more is slower and can run out of room)',
                         Select([(e, e) for e in ('low', 'medium', 'high')], value=self.start['effort'],
                                allow_blank=False, id='s-effort'))

    def on_mount(self):
        self.query_one('#campaign-table', DataTable).add_columns('Campaign', 'Levels', 'File', 'Description')
        self.query_one('#level-table', DataTable).add_columns('#', 'Theme', 'Size', 'Enemies', 'Traps', 'Cages',
                                                              'Flags', 'Title')
        self.query_one('#library-table', DataTable).add_columns('Source', 'Kind', 'Difficulty', 'Name', 'Rating',
                                                                'Idea')
        self.refresh_campaigns()
        self.refresh_library()

    # ---- helpers

    def value(self, selector):
        widget = self.query_one(selector)
        return widget.value.strip() if isinstance(widget, Input) else widget.value

    def settings(self):
        return {key: self.value('#s-' + key) or None for key in ('out', 'library', 'url', 'model')} | {
            'effort': self.value('#s-effort')}

    def levels_dir(self):
        return self.value('#s-out') or os.environ.get('BROFORCE_LEVELS') or paths.find_levels_dir()

    def _number(self, selector, kind, label):
        text = self.value(selector)
        try:
            return kind(text)
        except ValueError:
            raise SystemExit('%s: "%s" is not a number' % (label, text))

    FIRST = {'generate': '#g-levels', 'campaigns': '#campaign-table', 'library': '#library-table',
             'invent': '#i-kind', 'settings': '#s-out'}

    def action_show_tab(self, tab):
        # Drop the focus first: TabbedContent switches to whichever pane holds the focused widget, so a
        # focused widget in the old pane would pull the old tab straight back.
        self.set_focus(None)
        self.query_one(TabbedContent).active = 'settings-tab' if tab == 'settings' else tab
        self.call_after_refresh(self.query_one(self.FIRST[tab]).focus)

    # ---- generate

    @on(Button.Pressed, '#g-go')
    def action_generate(self):
        log = self.query_one('#g-log', RichLog)
        try:
            args = self._generate_args()
            cli.check_generate(args)
        except SystemExit as e:
            log.write(Text(str(e), style='bold red'))
            return
        self.query_one('#g-go', Button).disabled = True
        self._generate(args)

    def _generate_args(self):
        s = self.settings()
        director = self.query_one('#g-director', Checkbox).value
        return argparse.Namespace(
            levels=self._number('#g-levels', int, 'Levels'),
            difficulty=self._number('#g-difficulty', float, 'Difficulty'),
            theme=None if self.value('#g-theme') == MIXED else self.value('#g-theme'),
            shape=None if self.value('#g-shape') == MIXED else self.value('#g-shape'),
            length=self.value('#g-length'), seed=self.value('#g-seed') or None,
            count=self._number('#g-count', int, 'Campaigns'), name=self.value('#g-name') or None,
            format=self.value('#g-format'), preview=self.value('#g-preview') or None, scale=8, out=s['out'],
            library=(s['library'] or '') if self.query_one('#g-library', Checkbox).value else None,
            director=self.value('#g-brief') if director else None,
            url=s['url'], model=s['model'], effort=s['effort'])

    @work(thread=True, exclusive=True, group='generate')
    def _generate(self, args):
        log = self.query_one('#g-log', RichLog)
        say = lambda line: self.call_from_thread(log.write, line)
        if args.director is not None:
            say('Asking the model to plan the campaign ...')
        try:
            written = cli.cmd_generate(args, say=say)
        except SystemExit as e:
            self.call_from_thread(log.write, Text(str(e), style='bold red'))
            written = []
        except Exception as e:  # keep the UI alive and show what went wrong
            self.call_from_thread(log.write, Text('Failed: %s: %s' % (type(e).__name__, e), style='bold red'))
            written = []
        self.call_from_thread(self._generated, written)

    def _generated(self, written):
        self.query_one('#g-go', Button).disabled = False
        log = self.query_one('#g-log', RichLog)
        if written:
            log.write(Text('Done. F2 shows the campaigns and their maps.', style='green'))
            log.write('')
            self.refresh_campaigns(select=written[-1])

    # ---- campaigns

    def refresh_campaigns(self, select=None):
        table = self.query_one('#campaign-table', DataTable)
        table.clear()
        folder = self.levels_dir()
        if not folder:
            self.query_one('#level-info', Static).update(
                'Broforce was not found. Set the Levels folder on the Settings tab (F5).')
            return
        found = files.generated(folder)
        for path in found:
            try:
                info = files.read_header(path)
            except OSError:
                continue
            table.add_row(info['name'] or '?', info['length'] or '?', os.path.basename(path),
                          info['description'] or '', key=path)
        self.query_one('#campaign-table', DataTable).border_title = '%d generated in %s' % (len(found), folder)
        if select in found:
            table.move_cursor(row=found.index(select))
            self.load_campaign(select)
        elif self.campaign_path and self.campaign_path not in found and os.path.dirname(self.campaign_path) == folder:
            self._show_campaign(None, None)

    @on(Button.Pressed, '#c-refresh')
    def _refresh_campaigns(self):
        self.refresh_campaigns()

    @on(DataTable.RowSelected, '#campaign-table')
    def _pick_campaign(self, event):
        self.load_campaign(event.row_key.value)

    @on(Input.Submitted, '#c-open')
    def _open_file(self, event):
        path = event.value.strip().strip('"')
        if not os.path.isfile(path):
            self.notify('No such file: %s' % path, severity='error')
            return
        self.load_campaign(path)

    @work(thread=True, exclusive=True, group='load')
    def load_campaign(self, path):
        self.call_from_thread(self.query_one('#level-info', Static).update, 'Reading %s ...' % path)
        try:
            _, campaign, verdict = files.load(path)
        except Exception as e:
            self.call_from_thread(self.query_one('#level-info', Static).update,
                                  Text('Could not read %s: %s' % (path, e), style='bold red'))
            return
        self.call_from_thread(self._show_campaign, path, campaign, verdict)

    def _show_campaign(self, path, campaign, verdict=None):
        self.campaign, self.campaign_path = campaign, path
        table = self.query_one('#level-table', DataTable)
        table.clear()
        mapview = self.query_one('#map', MapView)
        if campaign is None:
            self.query_one('#level-info', Static).update('')
            mapview.clear('Pick a campaign and press Enter.')
            return
        for i, level in enumerate(campaign.levels):
            enemies, traps, cages, flags = _counts(level)
            table.add_row(str(i + 1), level.settings.get('theme') or '?', '%dx%d' % (level.width, level.height),
                          str(enemies), str(traps), str(cages), str(flags),
                          level.settings.get('levelDescription') or '', key=str(i))
        table.border_title = campaign.name
        if verdict is False:
            self.notify('This published file has an INVALID checksum; the game may refuse it.', severity='warning')
        if campaign.levels:
            table.move_cursor(row=0)
            self._show_level(0)

    @on(DataTable.RowHighlighted, '#level-table')
    def _pick_level(self, event):
        if event.row_key is not None and self.campaign is not None:
            # wait for the cursor to settle, so holding an arrow key does not build every map on the way
            if self._level_timer is not None:
                self._level_timer.stop()
            campaign, i = self.campaign, int(event.row_key.value)
            self._level_timer = self.set_timer(
                0.08, lambda: self._show_level(i) if self.campaign is campaign else None)

    def _show_level(self, i):
        level = self.campaign.levels[i]
        self.query_one('#level-info', Static).update(Text.assemble(
            (self.campaign.name, 'bold'), '  level %d of %d\n' % (i + 1, len(self.campaign.levels)),
            cli._describe(level), '\n', (self.campaign.description or '', 'dim')))
        self.query_one('#map', MapView).show(level)

    @on(Button.Pressed, '#c-delete')
    def _delete(self):
        table = self.query_one('#campaign-table', DataTable)
        if not table.row_count:
            return
        path = table.coordinate_to_cell_key(table.cursor_coordinate).row_key.value

        def done(yes):
            if yes:
                try:
                    os.remove(path)
                    self.notify('Removed %s' % os.path.basename(path))
                except OSError as e:
                    self.notify('Could not remove %s: %s' % (path, e), severity='error')
                self.refresh_campaigns()
        self.push_screen(Confirm('Delete %s?' % os.path.basename(path)), done)

    @on(Button.Pressed, '#c-clean')
    def _clean(self):
        folder = self.levels_dir()
        found = files.generated(folder) if folder else []
        if not found:
            self.notify('No generated campaigns to delete.')
            return

        def done(yes):
            if yes:
                failed = 0
                for path in found:
                    try:
                        os.remove(path)
                    except OSError:
                        failed += 1
                self.notify('Removed %d campaign(s)%s' % (len(found) - failed,
                                                          ', %d could not be removed' % failed if failed else ''))
                self.refresh_campaigns()
        self.push_screen(Confirm('Delete all %d campaigns brogen generated in %s? Nothing else in the folder is '
                                 'touched.' % (len(found), folder)), done)

    # ---- library

    @on(Button.Pressed, '#l-refresh')
    def refresh_library(self):
        from .director import library
        table = self.query_one('#library-table', DataTable)
        table.clear()
        self.pieces = {}
        folder = self.settings()['library']
        rows = [('invented', p) for p in library.load(folder)] + [('example', p) for p in library.examples()]
        for n, (source, piece) in enumerate(rows):
            key = '%s/%s/%d' % (source, piece.get('name'), n)
            self.pieces[key] = (source, piece)
            rating = '%+d' % piece.get('meta', {}).get('rating', 0) if source == 'invented' else ''
            tier = library.difficulty(piece) if source == 'invented' else library.classify(piece)
            piece.setdefault('meta', {})['difficulty'] = tier  # examples: worked out here, for the gate report
            table.add_row(source, piece.get('kind', '?'), '%d %s' % (tier, library.DIFFICULTIES[tier]),
                          piece.get('name', '?'), rating, (piece.get('idea') or '')[:80], key=key)
        table.border_title = '%d invented in %s' % (sum(1 for s, _ in rows if s == 'invented'),
                                                    folder or library.default_dir())

    @on(DataTable.RowHighlighted, '#library-table')
    def _pick_piece(self, event):
        if event.row_key is not None and event.row_key.value in self.pieces:
            self._judge(*self.pieces[event.row_key.value])

    @work(thread=True, exclusive=True, group='judge')
    def _judge(self, source, piece):
        from .director import gates, library
        spec = {k: v for k, v in piece.items() if k != 'meta'}
        body = json.dumps(spec, indent=2)
        meta = piece.get('meta') or {}
        head = '%s  (%s %s)\n%s\n' % (piece.get('name'), source, piece.get('kind'), piece.get('idea', ''))
        if meta:
            head += '\n' + ', '.join('%s: %s' % kv for kv in sorted(meta.items())) + '\n'
        out = self.query_one('#piece-text', Static)
        self.call_from_thread(out.update, Text(head + '\n' + body + '\n\nJudging ...'))
        try:
            report = gates.judge(spec, tier=library.difficulty(piece)).text()
        except Exception as e:
            report = 'Could not judge it: %s' % e
        self.call_from_thread(out.update, Text(head + '\n' + body + '\n\n' + report))

    @on(Button.Pressed, '#l-up')
    def _rate_up(self):
        self._rate(1)

    @on(Button.Pressed, '#l-down')
    def _rate_down(self):
        self._rate(-1)

    def _rate(self, change):
        from .director import library
        table = self.query_one('#library-table', DataTable)
        if not table.row_count:
            return
        key = table.coordinate_to_cell_key(table.cursor_coordinate).row_key.value
        source, piece = self.pieces[key]
        if source != 'invented':
            self.notify('Only invented pieces can be rated; the examples are built into the generator.',
                        severity='warning')
            return
        try:
            meta = library.rate(piece['name'], change, self.settings()['library'])
        except (OSError, ValueError) as e:
            self.notify('Could not rate %s: %s' % (piece['name'], e), severity='error')
            return
        self.notify('%s is now rated %+d%s' % (piece['name'], meta['rating'], ' and retired' if meta.get('retired')
                                               else ''))
        self.refresh_library()

    # ---- invent

    @on(Button.Pressed, '#i-go')
    def _invent_pressed(self):
        log = self.query_one('#i-log', RichLog)
        try:
            count = self._number('#i-count', int, 'How many')
            rounds = self._number('#i-rounds', int, 'Tries')
        except SystemExit as e:
            log.write(Text(str(e), style='bold red'))
            return
        if not 1 <= count <= 50 or not 1 <= rounds <= 10:
            log.write(Text('How many must be 1-50 and tries 1-10.', style='bold red'))
            return
        self.query_one('#i-go', Button).disabled = True
        self._invent(self.value('#i-kind'), count, rounds, self.value('#i-brief'), self.settings(),
                     self.value('#i-difficulty'))

    @work(thread=True, exclusive=True, group='invent')
    def _invent(self, kind, count, rounds, brief, s, tier):
        from .director import invent, llm
        log = self.query_one('#i-log', RichLog)
        say = lambda line: self.call_from_thread(log.write, line)
        try:
            kept = invent.run(llm.Client(s['url'], s['model']), kind, count, s['library'], brief, rounds, s['effort'],
                              say=say, tier=tier)
            say(Text('%d of %d kept.' % (len(kept), count), style='green'))
        except llm.LLMError as e:
            say(Text(str(e), style='bold red'))
        except Exception as e:
            say(Text('Failed: %s: %s' % (type(e).__name__, e), style='bold red'))
        say('')
        self.call_from_thread(self._invented)

    def _invented(self):
        self.query_one('#i-go', Button).disabled = False
        self.refresh_library()

    # ---- settings

    @on(Input.Submitted, '#s-out')
    def _out_changed(self):
        self.refresh_campaigns()

    @on(Input.Submitted, '#s-library')
    def _library_changed(self):
        self.refresh_library()


def _counts(level):
    import collections
    counts = collections.Counter(d.type for d in level.doodads)
    return (sum(counts[t] for t in cli.ENEMIES), cli.count_traps(level), counts['Cage'], counts['CheckPoint'])


def run(args=None):
    BrogenApp(out=getattr(args, 'out', None), library_dir=getattr(args, 'library', None),
              url=getattr(args, 'url', None), model=getattr(args, 'model', None),
              effort=getattr(args, 'effort', None)).run()


if __name__ == '__main__':
    run()
