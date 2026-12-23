"""Quick Capture round trips using disposable local fixtures only."""
import json
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from writing_studio.captures import (
    add_capture, attach_capture, load_captures, set_capture_deleted, update_capture,
)
from writing_studio.store import Store, draft, encode, new_workspace, record, snapshot, validate


class QuickCaptureTests(unittest.TestCase):
    def setUp(self):
        tests = Path(__file__).resolve().parent
        parent = self.enterContext(TemporaryDirectory(prefix='writing-capture-tests-', dir=tests))
        self.parent = Path(parent).resolve()
        self.enterContext(patch('socket.create_connection', side_effect=AssertionError('Network is disabled')))
        self.enterContext(patch('socket.getaddrinfo', side_effect=AssertionError('Network is disabled')))

    def example(self):
        data = new_workspace()
        season = record('Fixture season')
        group = record('Fixture series', seasons=[season])
        doc = draft('Fixture episode', group['id'], season['id'], 'Preserve this narration.')
        doc['notes'] = 'Preserve these production notes.'
        doc['sources'] = [{'id': 'existing-source', 'title': 'Existing source',
                           'url': 'https://example.org/reference', 'notes': 'Keep this.'}]
        snapshot(doc, 'Original')
        data['series'].append(group)
        data['documents'].append(doc)
        return data

    def assert_round_trip(self, data, capture, episode):
        doc, = data['documents']
        self.assertEqual(doc['id'], episode['id'])
        self.assertEqual(doc['body'], episode['body'])
        self.assertEqual(doc['notes'], episode['notes'])
        self.assertEqual(doc['versions'], episode['versions'])
        self.assertEqual(doc['sources'], episode['sources'])
        linked, = [source for source in doc['sources'] if source.get('captureId') == capture['id']]
        self.assertEqual(linked['title'], capture['title'])
        self.assertEqual(linked['url'], capture['url'])
        self.assertEqual(linked['notes'], capture['notes'])

    def test_link_survives_restart_and_relocated_backup_restore(self):
        # The original directory ceases to exist before the restore starts.
        with TemporaryDirectory(dir=self.parent, prefix='original-') as tmp:
            origin = Path(tmp).resolve()
            self.assertTrue(origin.is_relative_to(self.parent))
            with closing(Store(origin)) as original:
                original.load()
                original.save(self.example())
            capture = add_capture(origin, 'Field notes', 'https://example.com/', 'Read this later.')
            self.assertEqual(load_captures(origin), [capture])
            with closing(Store(origin)) as editing:
                data = editing.load()
                doc, = data['documents']
                self.assertTrue(attach_capture(doc, capture))
                self.assertFalse(attach_capture(doc, capture))
                self.assertEqual(len(doc['sources']), 2)
                editing.save(data)
            with closing(Store(origin)) as reopened:
                data = reopened.load()
                self.assertEqual(load_captures(origin), [capture])
                self.assert_round_trip(data, capture, doc)
                backup = self.parent / 'export.writing-studio.json'
                backup.write_text(encode(data), encoding='utf-8')
        self.assertFalse(origin.exists())

        restored_root = self.parent / 'relocated'
        imported = validate(json.loads(backup.read_text(encoding='utf-8')))
        with closing(Store(restored_root)) as restored:
            self.assertEqual(restored.load()['documents'], [])
            restored.import_backup(imported)
        with closing(Store(restored_root)) as reopened:
            data = reopened.load()
            self.assertEqual(load_captures(restored_root), [capture])
            self.assert_round_trip(data, capture, doc)
            self.assertFalse(attach_capture(data['documents'][0], capture))
            self.assertEqual(data['series'], imported['series'])

    def test_legacy_backup_restores_without_capture_field(self):
        data = self.example()
        data.pop('captures', None)
        imported = validate(json.loads(encode(data)))
        root = self.parent / 'legacy'
        with closing(Store(root)) as restored:
            restored.load()
            restored.import_backup(imported)
        with closing(Store(root)) as reopened:
            data = reopened.load()
            self.assertEqual(data['documents'], imported['documents'])
            self.assertEqual(data['series'], imported['series'])
            self.assertEqual(load_captures(root), [])

    def test_note_without_link_is_valid_and_can_be_attached(self):
        root = self.parent / 'notes-only'
        with closing(Store(root)) as store:
            store.load()
            store.save(self.example())
        note = add_capture(root, 'Idea to develop', notes='A short local-only idea.')
        self.assertEqual(note['url'], '')
        self.assertEqual(load_captures(root), [note])
        with closing(Store(root)) as store:
            data = store.load()
            doc, = data['documents']
            self.assertTrue(attach_capture(doc, note))
            store.save(data)
        with closing(Store(root)) as reopened:
            self.assert_round_trip(reopened.load(), note, doc)


    def test_edit_and_trash_preserve_the_episode_reference_snapshot(self):
        root = self.parent / 'edit-and-trash'
        with closing(Store(root)) as store:
            store.load()
            store.save(self.example())
        original = add_capture(root, 'Original title', 'https://example.com/', 'Original note')
        ident = original['id']
        with closing(Store(root)) as store:
            data = store.load()
            doc, = data['documents']
            self.assertTrue(attach_capture(doc, original))
            store.save(data)

        update_capture(root, ident, 'Edited title', 'https://example.org/', 'Edited note')
        edited, = load_captures(root)
        self.assertEqual(edited['id'], ident)
        self.assertEqual(edited['createdAt'], original['createdAt'])
        self.assertEqual((edited['title'], edited['url'], edited['notes']),
                         ('Edited title', 'https://example.org/', 'Edited note'))
        with self.assertRaises(ValueError):
            update_capture(root, ident, 'Invalid edit', 'not-a-link', 'Do not save')
        self.assertEqual(load_captures(root), [edited])

        set_capture_deleted(root, ident)
        with closing(Store(root)) as reopened:
            data = reopened.load()
            trashed, = data['captures']
            self.assertEqual(trashed['id'], ident)
            self.assertTrue(trashed['deleted'])
            self.assertEqual(trashed['title'], 'Edited title')
            self.assert_round_trip(data, original, doc)

        set_capture_deleted(root, ident, False)
        with closing(Store(root)) as reopened:
            data = reopened.load()
            restored, = data['captures']
            self.assertFalse(restored.get('deleted', False))
            self.assertEqual(restored['id'], ident)
            self.assertEqual(restored['title'], 'Edited title')
            self.assert_round_trip(data, original, doc)
            self.assertFalse(attach_capture(data['documents'][0], restored))

    def test_trashed_capture_survives_relocated_backup(self):
        with TemporaryDirectory(dir=self.parent, prefix='trash-original-') as tmp:
            origin = Path(tmp).resolve()
            self.assertTrue(origin.is_relative_to(self.parent))
            with closing(Store(origin)) as store:
                store.load()
                store.save(self.example())
            original = add_capture(origin, 'Source in Trash', notes='Retain in backup.')
            ident = original['id']
            with closing(Store(origin)) as store:
                data = store.load()
                doc, = data['documents']
                self.assertTrue(attach_capture(doc, original))
                store.save(data)
            set_capture_deleted(origin, ident)
            with closing(Store(origin)) as store:
                encoded = encode(store.load())
                imported = validate(json.loads(encoded))
                self.assertTrue(imported['captures'][0]['deleted'])
        self.assertFalse(origin.exists())

        relocated = self.parent / 'trash-restored'
        with closing(Store(relocated)) as store:
            store.load()
            store.import_backup(imported)
        with closing(Store(relocated)) as store:
            data = store.load()
            trashed, = data['captures']
            self.assertEqual(trashed['id'], ident)
            self.assertTrue(trashed['deleted'])
            self.assert_round_trip(data, original, doc)
        set_capture_deleted(relocated, ident, False)
        recovered, = load_captures(relocated)
        self.assertFalse(recovered.get('deleted', False))
        self.assertEqual(recovered['id'], ident)


if __name__ == '__main__':
    unittest.main()
