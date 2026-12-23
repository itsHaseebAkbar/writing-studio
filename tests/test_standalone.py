"""Exercise the direct standalone Tk window using disposable local data only."""
from contextlib import closing
from pathlib import Path
from runpy import run_path
from tempfile import TemporaryDirectory
import tkinter as tk
import unittest
from unittest.mock import patch

from writing_studio.captures import add_capture
from writing_studio.research import new_board, save_board
from writing_studio.store import Store

TESTS = Path(__file__).resolve().parent
PROJECT = TESTS.parent
ENTRY = run_path(str(PROJECT / 'app.pyw'))


class StandaloneTests(unittest.TestCase):
    def test_default_is_repository_storage(self):
        self.assertEqual(ENTRY['DEFAULT_WORKSPACE'], PROJECT / 'storage')
        self.assertFalse((PROJECT / 'apps').exists())
        self.assertFalse((PROJECT / 'hos').exists())
        self.assertTrue((PROJECT / 'writing_studio' / 'editor.py').is_file())

    def test_smoke_cli_uses_only_a_fresh_explicit_workspace(self):
        with TemporaryDirectory(dir=TESTS, prefix='.writing-studio-fixtures-') as folder:
            workspace = Path(folder).resolve()
            self.assertTrue(workspace.is_relative_to(TESTS))
            self.assertEqual(ENTRY['main'](['--smoke-test', '--workspace', str(workspace)]), 0)
            library = workspace / 'writing-studio'
            before = (library / 'master.json').read_bytes()
            with closing(Store(library)) as disk:
                self.assertEqual(disk.load()['documents'][0]['body'], 'Synthetic writing fixture.')
            self.assertEqual(ENTRY['main'](['--smoke-test', '--workspace', str(workspace)]), 2)
            self.assertEqual((library / 'master.json').read_bytes(), before)

    def test_native_launch_edit_save_and_restore_with_companion_records(self):
        with TemporaryDirectory(dir=TESTS, prefix='.writing-studio-fixtures-') as folder:
            workspace = Path(folder).resolve()
            self.assertTrue(workspace.is_relative_to(TESTS))
            library = workspace / 'writing-studio'
            root = tk.Tk()
            root.withdraw()
            view = None
            try:
                view, close = ENTRY['create_window'](root, workspace)
                root.update()
                self.assertEqual(root.title(), 'Writing Studio')
                self.assertEqual(view.route[0], 'desk')
                self.assertEqual(view.store.root, library)
                self.assertFalse(view.data['series'])
                with patch('writing_studio.editor.simpledialog.askstring',
                           side_effect=('Fixture project', 'Fixture season', 'Fixture episode')):
                    view.put('project')
                    project, _, _ = view.get()
                    view.put('season', project)
                    _, season, _ = view.get()
                    view.put('episode', project, season)
                _, _, doc = view.get()
                doc['body'] = 'Standalone writing fixture.'
                view.change(doc)
                capture = add_capture(library, 'Fixture capture', '', 'Reference fixture')
                board = save_board(library, new_board('Fixture board'))
                root.update()
                close()
                view = None
            finally:
                if view is not None:
                    view.on_close()
                    root.destroy()
            self.assertTrue((library / 'master.json').is_file())
            with closing(Store(library)) as disk:
                backup = disk.load()
            self.assertEqual(backup['documents'][0]['body'], 'Standalone writing fixture.')
            self.assertEqual(backup['captures'][0]['id'], capture['id'])
            self.assertEqual(backup['researchBoards'][0]['id'], board['id'])
            with closing(Store(workspace / 'restored' / 'writing-studio')) as restored:
                restored.import_backup(backup)
                restored_data = restored.load()
            for key in ('documents', 'series', 'captures', 'researchBoards'):
                self.assertEqual(restored_data[key], backup[key])


if __name__ == '__main__':
    unittest.main()
