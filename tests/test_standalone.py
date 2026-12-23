"""Exercise the direct standalone Tk window using disposable local data only."""
from contextlib import closing
from pathlib import Path
from runpy import run_path
from tempfile import TemporaryDirectory
import tkinter as tk
import unittest
from unittest.mock import patch

from apps.capture.store import add_capture
from apps.research.store import new_board, save_board
from apps.writing.store import Store

TESTS = Path(__file__).resolve().parent
PROJECT = TESTS.parent
ENTRY = run_path(str(PROJECT / 'app.pyw'))


class StandaloneTests(unittest.TestCase):
    def test_default_is_repository_storage_not_hos(self):
        self.assertEqual(ENTRY['DEFAULT_WORKSPACE'], PROJECT / 'storage')
        self.assertFalse((PROJECT / 'apps' / 'capture' / 'app.py').exists())
        self.assertFalse((PROJECT / 'apps' / 'research' / 'app.py').exists())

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
                with patch('apps.writing.app.simpledialog.askstring',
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
