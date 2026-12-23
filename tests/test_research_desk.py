"""Independent Research Desk checks using disposable, offline workspaces."""
import json
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

from writing_studio.captures import add_capture, attach_capture
from writing_studio.research import (attach_research_sources, linked_research_source_ids, load_boards,
                                 new_board, save_board, source_origin_id)
from writing_studio.store import Store, draft, encode, new_workspace, validate


def row(**fields):
    return {'id': str(uuid4()), **fields}


class ResearchDeskTests(unittest.TestCase):
    def setUp(self):
        tests = Path(__file__).resolve().parent
        temp = self.enterContext(TemporaryDirectory(prefix='writing-research-tests-', dir=tests))
        self.root = Path(temp).resolve()
        self.assertTrue(self.root.is_relative_to(tests))
        self.enterContext(patch('socket.create_connection', side_effect=AssertionError('Network disabled')))
        self.enterContext(patch('socket.getaddrinfo', side_effect=AssertionError('Network disabled')))

    def example(self, root):
        capture = add_capture(root, 'Captured article', 'https://example.com/article', 'Check the scope.')
        board = new_board('Economics board')
        board['description'] = 'Editorial scope.'
        claim = row(text='What is described is narrower than the headline.')
        source = row(title=capture['title'], url=capture['url'], notes=capture['notes'],
                     captureId=capture['id'])
        question = row(text='Did the study distinguish selection from impact?')
        evidence = row(claimId=claim['id'], sourceId=source['id'], relation='Adds context',
                       notes='The comparison is descriptive.')
        board['claims'].append(claim)
        board['sources'].append(source)
        board['questions'].append(question)
        board['evidence'].append(evidence)
        return save_board(root, board), capture

    def test_board_crud_relations_and_capture_uniqueness(self):
        board, capture = self.example(self.root)
        ident = board['id']
        self.assertEqual(load_boards(self.root), [board])
        board['title'] = 'Revised board'
        board['sources'][0]['notes'] = 'Clarify methods.'
        board['evidence'][0]['relation'] = 'Supports'
        board['questions'].clear()
        updated = save_board(self.root, board)
        self.assertEqual(updated['id'], ident)
        self.assertEqual(updated['sources'][0]['captureId'], capture['id'])
        self.assertEqual(updated['evidence'][0]['relation'], 'Supports')
        self.assertEqual(updated['questions'], [])
        corrupt = json.loads(encode(updated))
        corrupt['sources'].append(row(title='Duplicate capture', url=capture['url'],
                                      notes='', captureId=capture['id']))
        with self.assertRaises(ValueError):
            save_board(self.root, corrupt)
        dangling = json.loads(encode(updated))
        dangling['claims'].clear()
        with self.assertRaises(ValueError):
            save_board(self.root, dangling)
        self.assertEqual(load_boards(self.root), [updated])

        updated['evidence'].clear()
        updated['claims'].clear()
        updated['sources'].clear()
        updated['deleted'] = True
        trashed = save_board(self.root, updated)
        self.assertTrue(trashed['deleted'])
        self.assertEqual(trashed['sources'], [])
        self.assertEqual(load_boards(self.root), [trashed])
        trashed['deleted'] = False
        restored = save_board(self.root, trashed)
        self.assertFalse(restored['deleted'])
        self.assertEqual(restored['id'], ident)

    def test_attachment_dedupes_by_source_and_by_capture(self):
        board, capture = self.example(self.root)
        source, = board['sources']
        episode = draft('Research-linked episode')
        self.assertEqual(attach_research_sources(episode, [source, source]), 1)
        self.assertEqual(attach_research_sources(episode, [source]), 0)
        self.assertEqual(len(episode['sources']), 1)
        ref, = episode['sources']
        self.assertEqual(ref['researchSourceId'], source['id'])
        self.assertEqual(ref['captureId'], capture['id'])
        self.assertEqual((ref['title'], ref['url'], ref['notes']),
                         (source['title'], source['url'], source['notes']))

        capture_first = draft('Capture-linked episode')
        self.assertTrue(attach_capture(capture_first, capture))
        self.assertEqual(attach_research_sources(capture_first, [source]), 0)
        self.assertEqual(len(capture_first['sources']), 1)

    def test_trashed_research_and_link_snapshot_survive_relocated_restore(self):
        with TemporaryDirectory(dir=self.root, prefix='original-') as tmp:
            origin = Path(tmp).resolve()
            self.assertTrue(origin.is_relative_to(self.root))
            board, capture = self.example(origin)
            episode = draft('Research-linked episode', body='Leave this script alone.')
            source, = board['sources']
            source.update(authors='Source Author', date='2025-01', publisher='Public Archive',
                          doi='10.1000/example', type='Primary')
            attach_research_sources(episode, [source])
            original_ref = episode['sources'][0].copy()
            for field in ('authors', 'date', 'publisher', 'doi', 'type'):
                self.assertEqual(original_ref[field], source[field])
            data = new_workspace()
            data['documents'].append(episode)
            with closing(Store(origin)) as store:
                store.load()
                store.save(data)
            source['title'] = 'New upstream title'
            source['notes'] = 'New upstream note.'
            source['authors'] = 'Later attribution'
            board['deleted'] = True
            saved = save_board(origin, board)
            with closing(Store(origin)) as store:
                snapshot = store.load()
                self.assertEqual(snapshot['researchBoards'], [saved])
                self.assertEqual(snapshot['documents'][0]['sources'], [original_ref])
                backup = self.root / 'test.writing-studio.json'
                backup.write_text(encode(snapshot), encoding='utf-8')
        self.assertFalse(origin.exists())

        relocated = self.root / 'relocated'
        imported = validate(json.loads(backup.read_text(encoding='utf-8')))
        with closing(Store(relocated)) as store:
            store.load()
            store.import_backup(imported)
        with closing(Store(relocated)) as store:
            recovered = store.load()
            self.assertEqual(recovered['researchBoards'], [saved])
            self.assertTrue(recovered['researchBoards'][0]['deleted'])
            self.assertEqual(recovered['captures'], [capture])
            self.assertEqual(recovered['documents'][0]['body'], episode['body'])
            self.assertEqual(recovered['documents'][0]['sources'], [original_ref])

    def test_legacy_board_opens_unchanged_and_can_add_citations_and_notes(self):
        board, _ = self.example(self.root)
        legacy = json.loads(encode(board))
        legacy.pop('notes')
        legacy.pop('report')
        stored = save_board(self.root, legacy, expected=board)
        self.assertEqual(load_boards(self.root), [legacy])
        self.assertNotIn('notes', stored)
        source, = legacy['sources']
        source.update(authors='Sample Author; Research Team', date='2025-04-03',
                      publisher='Example Institute', doi='10.1000/example', type='Report')
        annotation = row(title='Interpretation', text='The sample has two groups.',
                         location='Table 3, p. 16', sourceId=source['id'])
        legacy['notes'] = [annotation, row(title='Follow-up', text='Find the public dataset.')]
        legacy['report'] = 'Working synthesis.\nReview publication history.'
        upgraded = save_board(self.root, legacy, expected=stored)
        self.assertEqual(load_boards(self.root), [upgraded])
        self.assertEqual(upgraded['notes'][0]['sourceId'], source['id'])
        self.assertEqual(upgraded['sources'][0]['doi'], '10.1000/example')
        with self.assertRaises(OSError):
            save_board(self.root, stored, expected=stored)
        self.assertEqual(load_boards(self.root), [upgraded])

        # Removing a source can retain the annotation as an independent note.
        legacy['notes'][0]['sourceId'] = ''
        legacy['evidence'].clear()
        legacy['sources'].clear()
        detached = save_board(self.root, legacy, expected=upgraded)
        self.assertEqual(detached['notes'][0]['location'], 'Table 3, p. 16')
        self.assertEqual(detached['notes'][0]['text'], 'The sample has two groups.')

    def test_research_upgrade_rejects_malformed_data_without_writing(self):
        board, _ = self.example(self.root)
        source, = board['sources']
        board['notes'] = [row(title='A note', text='Retain the exact text.',
                              sourceId=source['id'], location='p. 12')]
        original = save_board(self.root, board)
        before = (self.root / 'research.json').read_bytes()

        mutations = {
            'untyped citation': lambda b: b['sources'][0].update(authors=['name']),
            'untyped year': lambda b: b['sources'][0].update(date=2025),
            'untyped report': lambda b: b.update(report=None),
            'not a notes collection': lambda b: b.update(notes={}),
            'missing note text': lambda b: b['notes'][0].update(text='  '),
            'invalid note location': lambda b: b['notes'][0].update(location=12),
            'untyped source link': lambda b: b['notes'][0].update(sourceId=None),
            'dangling source link': lambda b: b['notes'][0].update(sourceId='missing'),
            'colliding note ID': lambda b: b['notes'][0].update(id=b['claims'][0]['id'].upper()),
        }
        for label, mutate in mutations.items():
            with self.subTest(label=label):
                bad = json.loads(encode(original))
                mutate(bad)
                with self.assertRaises(ValueError):
                    save_board(self.root, bad, expected=original)
                self.assertEqual((self.root / 'research.json').read_bytes(), before)

    def test_upgraded_board_fields_round_trip_with_writing_studio_backup(self):
        board, _ = self.example(self.root)
        source, = board['sources']
        source.update(authors='Original author', date='1997', publisher='Archive',
                      doi='10.1000/source', type='Archive record')
        board['notes'] = [row(title='Source passage', text='A draft annotation.',
                              sourceId=source['id'], location='Appendix B')]
        board['report'] = 'Draft conclusion'
        original = save_board(self.root, board)
        with closing(Store(self.root)) as origin:
            backup = validate(json.loads(encode(origin.load())))
        with closing(Store(self.root / 'upgraded-restoration')) as destination:
            destination.load()
            restored = destination.import_backup(backup)
            self.assertEqual(restored['researchBoards'], [original])
        self.assertEqual(load_boards(self.root / 'upgraded-restoration'), [original])

    def test_reused_library_source_is_distinct_record_with_shared_episode_provenance(self):
        start = new_board('First board')
        source = row(title='Shared evidence', url='https://example.com/evidence', notes='', date='2021')
        start['sources'] = [source]
        save_board(self.root, start)
        other = new_board('Other board')
        copied = {**source, 'id': str(uuid4()), 'originSourceId': source_origin_id(source)}
        other['sources'] = [copied]
        saved_other = save_board(self.root, other)
        self.assertEqual(source_origin_id(copied), source['id'])
        self.assertNotEqual(copied['id'], source['id'])

        episode = draft('Research-linked episode')
        self.assertEqual(attach_research_sources(episode, [copied, source]), 1)
        ref, = episode['sources']
        self.assertEqual(ref['researchSourceId'], copied['id'])
        self.assertEqual(ref['researchOriginId'], source['id'])
        self.assertEqual(ref['date'], '2021')
        self.assertEqual(linked_research_source_ids(episode['sources']),
                         {copied['id'].casefold(), source['id'].casefold()})
        episode = draft('Original already attached')
        self.assertEqual(attach_research_sources(episode, [source, copied]), 1)

        other['sources'].append({**copied, 'id': str(uuid4())})
        with self.assertRaises(ValueError):
            save_board(self.root, other)
        self.assertEqual(load_boards(self.root)[1], saved_other)

        # Copies are portable snapshots, not foreign-key presences in the original board.
        start['sources'].clear()
        save_board(self.root, start)
        self.assertEqual(load_boards(self.root)[1]['sources'], [copied])

    def test_legacy_backup_without_research_boards(self):
        legacy = new_workspace()
        legacy.pop('researchBoards', None)
        legacy['documents'].append(draft('Legacy episode', body='Prior user work.'))
        payload = validate(json.loads(encode(legacy)))
        with closing(Store(self.root)) as store:
            store.load()
            store.import_backup(payload)
        with closing(Store(self.root)) as store:
            self.assertEqual(store.load()['documents'], legacy['documents'])
        self.assertEqual(load_boards(self.root), [])


if __name__ == '__main__':
    unittest.main()
