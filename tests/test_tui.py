"""The text UI, driven headless: generate into a temporary folder, browse it, switch tabs, clean up."""
import asyncio
import os
import tempfile
import unittest

try:
    import textual  # noqa: F401
except ImportError:
    textual = None

from brogen import gen


@unittest.skipIf(textual is None, 'the text UI needs the textual package')
class TuiTest(unittest.TestCase):
    def test_map_size(self):
        from brogen import tui
        level = gen.generate_campaign('tui-map', levels=1).levels[0]
        rows = tui.map_rows(level)
        self.assertEqual(len(rows), (level.height + 1) // 2)
        self.assertTrue(all(r.cell_length == level.width for r in rows))
        self.assertTrue(all(len(r.text) == level.width for r in rows))
        self.assertEqual(tui.map_rows(level, 2)[0].cell_length, (level.width + 1) // 2)

    def test_generate_browse_clean(self):
        asyncio.run(self._session())

    async def _session(self):
        from textual.widgets import DataTable, Input, TabbedContent
        from brogen import files, tui
        with tempfile.TemporaryDirectory() as out, tempfile.TemporaryDirectory() as lib:
            app = tui.BrogenApp(out=out, library_dir=lib)
            async with app.run_test(size=(180, 50)) as pilot:
                app.query_one('#g-seed', Input).value = 'tui'
                app.query_one('#g-levels', Input).value = '2'
                await pilot.press('ctrl+g')
                await app.workers.wait_for_complete()
                await pilot.pause()
                await app.workers.wait_for_complete()
                await pilot.pause()
                self.assertEqual(len(files.generated(out)), 1)
                self.assertEqual(app.query_one('#campaign-table', DataTable).row_count, 1)
                self.assertEqual(app.query_one('#level-table', DataTable).row_count, 2)

                tabs = app.query_one(TabbedContent)
                for key, tab in (('f3', 'library'), ('f2', 'campaigns'), ('f3', 'library'), ('f1', 'generate'),
                                 ('f2', 'campaigns')):
                    await pilot.press(key)
                    await pilot.pause()
                    self.assertEqual(tabs.active, tab)  # focus left in the old tab must not pull it back

                await pilot.click('#c-clean')
                await pilot.pause()
                await pilot.press('y')
                await pilot.pause()
                self.assertEqual(files.generated(out), [])
                self.assertEqual(app.query_one('#campaign-table', DataTable).row_count, 0)


if __name__ == '__main__':
    unittest.main()
