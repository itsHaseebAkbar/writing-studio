"""Local Research Desk boards and stable links to Writing Studio."""
from contextlib import contextmanager
import copy
import json
import os
from pathlib import Path
import re
from urllib.parse import urlsplit
from uuid import uuid4

from writing_studio.captures import validate_capture_id

RESEARCH = 'research.json'
RELATIONS = ('Supports', 'Challenges', 'Adds context')
CITATION_FIELDS = ('authors', 'date', 'publisher', 'doi', 'type')
_LOCK = '.research-lock'
_UNCHANGED_CHECK_DISABLED = object()
_ID = re.compile(r'[A-Za-z0-9_-]{1,90}\Z')


def validate_research_id(value):
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ValueError('Invalid Research Desk record ID.')
    return value


def _text(value, label, *, required=False):
    if (not isinstance(value, str) or (required and not value.strip())
            or any(0xD800 <= ord(c) <= 0xDFFF for c in value)):
        raise ValueError(f'Enter valid text for {label}.')
    return value


def _item(row):
    if not isinstance(row, dict):
        raise ValueError('Invalid Research Desk record.')
    return validate_research_id(row.get('id'))


def _collection(value):
    if not isinstance(value, list):
        raise ValueError('Invalid Research Desk collection.')
    return value


def _url(value):
    _text(value, 'the source link')
    if not value:
        return value
    try:
        parsed = urlsplit(value)
        valid = (parsed.scheme in {'http', 'https'} and bool(parsed.hostname)
                 and parsed.username is None and parsed.password is None
                 and '\\' not in value
                 and not any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in value)
                 and (parsed.port is None or 1 <= parsed.port <= 65535))
    except ValueError:
        valid = False
    if not valid:
        raise ValueError('Enter an absolute HTTP or HTTPS source link, or leave it blank.')
    return value


def validate_citation_fields(row):
    """Check optional citation fields shared by board sources and reference snapshots."""
    for field in CITATION_FIELDS:
        _text(row.get(field, ''), f'the source {field}')
    return row


def source_origin_id(source):
    """Stable provenance for a library source, including independent board copies."""
    return validate_research_id(source.get('originSourceId', source.get('id')))


def linked_research_source_ids(references):
    """Actual and original IDs; both identify an already attached citation snapshot."""
    return {row[field].casefold() for row in references
            for field in ('researchSourceId', 'researchOriginId') if field in row}


def _validate_source(row):
    ident = _item(row)
    if 'originSourceId' in row and source_origin_id(row).casefold() == ident.casefold():
        raise ValueError('A Research Desk source copy must have a different record ID from its origin.')
    _text(row.get('title'), 'the source title', required=True)
    _url(row.get('url'))
    _text(row.get('notes'), 'the source notes')
    validate_citation_fields(row)
    if 'captureId' in row:
        validate_capture_id(row['captureId'])
    return row


def new_board(title):
    title = _text(title, 'the board title', required=True).strip()
    return dict(id=str(uuid4()), title=title, description='', deleted=False,
                claims=[], sources=[], questions=[], evidence=[], notes=[], report='')


def validate_board(board):
    """Reject malformed content and relationships before any on-disk change."""
    keys = {_item(board).casefold()}
    _text(board.get('title'), 'the board title', required=True)
    _text(board.get('description'), 'the board description')
    _text(board.get('report', ''), 'the report draft')
    if not isinstance(board.get('deleted', False), bool):
        raise ValueError('Invalid Research Desk Trash state.')

    def distinct(row):
        ident = _item(row)
        if ident.casefold() in keys:
            raise ValueError('Duplicate Research Desk record ID.')
        keys.add(ident.casefold())
        return ident

    claims, sources, captures, origins = set(), set(), set(), set()
    for row in _collection(board.get('claims')):
        claims.add(distinct(row))
        _text(row.get('text'), 'the claim', required=True)
    for row in _collection(board.get('sources')):
        sources.add(distinct(row))
        _validate_source(row)
        origin = source_origin_id(row).casefold()
        if origin in origins:
            raise ValueError('This library source is already on the board.')
        origins.add(origin)
        if 'captureId' in row:
            ident = row['captureId'].casefold()
            if ident in captures:
                raise ValueError('The same Quick Capture is already used as a source on this board.')
            captures.add(ident)
    for row in _collection(board.get('questions')):
        distinct(row)
        _text(row.get('text'), 'the question', required=True)
    for row in _collection(board.get('evidence')):
        distinct(row)
        claim = validate_research_id(row.get('claimId'))
        source = validate_research_id(row.get('sourceId'))
        if claim not in claims or source not in sources:
            raise ValueError('An evidence entry points to a missing claim or source.')
        if row.get('relation') not in RELATIONS:
            raise ValueError('Choose a supported evidence relationship.')
        _text(row.get('notes'), 'the evidence notes')
    for row in _collection(board.get('notes', [])):
        distinct(row)
        _text(row.get('title'), 'the note title', required=True)
        _text(row.get('text'), 'the note text', required=True)
        _text(row.get('location', ''), 'the note location')
        source = row.get('sourceId', '')
        if source != '' and validate_research_id(source) not in sources:
            raise ValueError('A research note points to a missing source.')
    return board


def validate_boards(boards):
    board_ids, source_ids = set(), set()
    for board in _collection(boards):
        validate_board(board)
        ident = board['id'].casefold()
        if ident in board_ids:
            raise ValueError('Duplicate Research Desk board ID.')
        board_ids.add(ident)
        for source in board['sources']:
            ident = source['id'].casefold()
            if ident in source_ids:
                raise ValueError('Duplicate source ID across Research Desk boards.')
            source_ids.add(ident)
    return boards


def _local_path(root, name):
    root = Path(root).resolve()
    path = (root / name).resolve()
    if not path.is_relative_to(root):
        raise ValueError('Research Desk data must stay inside the workspace folder.')
    return path


def load_boards(root):
    """Read all boards, including those in Trash, for portable backups."""
    try:
        raw = _local_path(root, RESEARCH).read_text(encoding='utf-8')
    except FileNotFoundError:
        return []
    return validate_boards(json.loads(raw))


@contextmanager
def research_lock(root):
    lock = _local_path(root, _LOCK)
    lock.parent.mkdir(parents=True, exist_ok=True)
    with lock.open('a+b') as stream:
        try:
            if os.name == 'nt':
                import msvcrt
                stream.seek(0)
                if not stream.read(1):
                    stream.write(b'0')
                    stream.flush()
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise OSError('Research Desk is finishing another save. Try again shortly.') from exc
        yield


def save_board(root, board, *, expected=_UNCHANGED_CHECK_DISABLED):
    """Upsert; optionally compare a previous snapshot under the save lock."""
    from writing_studio.store import JOURNAL, atomic_write, encode

    saved = copy.deepcopy(validate_board(board))
    key = saved['id'].casefold()
    with research_lock(root):
        try:
            pending = json.loads(_local_path(root, JOURNAL).read_text(encoding='utf-8'))
        except FileNotFoundError:
            pending = None
        if pending is not None and (not isinstance(pending, dict)
                                    or not isinstance(pending.get('changes'), dict)
                                    or RESEARCH in pending['changes']):
            raise OSError('Open Writing Studio to recover its pending backup before changing boards.')
        rows = load_boards(root)
        for i, current in enumerate(rows):
            if current['id'].casefold() == key:
                if current['id'] != saved['id']:
                    raise ValueError('This board ID conflicts with an existing board.')
                if expected is not _UNCHANGED_CHECK_DISABLED and current != expected:
                    raise OSError('This board changed while you were editing. Reload it and try again.')
                rows[i] = saved
                break
        else:
            if expected is not _UNCHANGED_CHECK_DISABLED and expected is not None:
                raise OSError('This board is no longer available. Reload Research Desk and try again.')
            rows.append(saved)
        atomic_write(_local_path(root, RESEARCH), encode(validate_boards(rows)))
    return saved


def attach_research_sources(document, sources):
    """Link sources once by stable ID, keeping portable readable snapshots."""
    candidates = [_validate_source(source) for source in sources]
    existing = document['sources']
    research_ids = linked_research_source_ids(existing)
    capture_ids = {r['captureId'].casefold() for r in existing if 'captureId' in r}
    add = []
    for source in candidates:
        ident = source['id'].casefold()
        origin = source_origin_id(source)
        capture_id = source.get('captureId')
        if (ident in research_ids or origin.casefold() in research_ids
                or (capture_id and capture_id.casefold() in capture_ids)):
            continue
        ref = dict(id=str(uuid4()), researchSourceId=source['id'],
                   title=source['title'], url=source['url'], notes=source['notes'])
        ref.update({field: source[field] for field in CITATION_FIELDS if source.get(field)})
        if 'originSourceId' in source:
            ref['researchOriginId'] = origin
        if capture_id:
            ref['captureId'] = capture_id
            capture_ids.add(capture_id.casefold())
        research_ids.update({ident, origin.casefold()})
        add.append(ref)
    existing.extend(add)
    return len(add)
