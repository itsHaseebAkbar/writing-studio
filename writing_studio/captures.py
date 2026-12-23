"""Offline capture records shared with Writing Studio."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
from urllib.parse import urlsplit
from uuid import uuid4

CAPTURES = 'captures.json'
_LOCK = '.capture-lock'
_CAPTURE_ID = re.compile(r'[A-Za-z0-9_-]{1,90}\Z')


def validate_capture_id(value):
    if not isinstance(value, str) or not _CAPTURE_ID.fullmatch(value):
        raise ValueError('Invalid Quick Capture record ID.')
    return value


def _content(title, url, notes):
    if not all(isinstance(value, str) for value in (title, url, notes)):
        raise ValueError('Enter a title, link, or note as text.')
    title, url, notes = title.strip(), url.strip(), notes.strip()
    if not title:
        raise ValueError('Enter a title for this capture.')
    if not url and not notes:
        raise ValueError('Enter a link or a note to save.')
    if any(0xD800 <= ord(c) <= 0xDFFF for value in (title, url, notes) for c in value):
        raise ValueError('This capture contains invalid text characters.')
    if url:
        try:
            parsed = urlsplit(url)
            valid = (
                parsed.scheme in {'http', 'https'}
                and bool(parsed.hostname)
                and parsed.username is None
                and parsed.password is None
                and '\\' not in url
                and not any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in url)
                and (parsed.port is None or 1 <= parsed.port <= 65535)
            )
        except ValueError:
            valid = False
        if not valid:
            raise ValueError('Enter an absolute HTTP or HTTPS link, or leave the link blank.')
    return title, url, notes


def validate_captures(rows):
    if not isinstance(rows, list):
        raise ValueError('Invalid Quick Capture collection.')
    ids = set()
    for row in rows:
        required = ('id', 'title', 'url', 'notes', 'createdAt')
        if not isinstance(row, dict) or any(not isinstance(row.get(k), str) for k in required):
            raise ValueError('An invalid or incomplete Quick Capture record was found.')
        ident = validate_capture_id(row['id'])
        if ident.casefold() in ids:
            raise ValueError('Duplicate Quick Capture record ID.')
        ids.add(ident.casefold())
        if not isinstance(row.get('deleted', False), bool):
            raise ValueError('Invalid Quick Capture Trash state.')
        _content(row['title'], row['url'], row['notes'])
    return rows


def _local_path(root, filename):
    base = Path(root).resolve()
    path = (base / filename).resolve()
    if not path.is_relative_to(base):
        raise ValueError('Quick Capture data must stay inside the workspace folder.')
    return path


def load_captures(root):
    """Read the canonical list rather than any open Writing Studio cache."""
    try:
        raw = _local_path(root, CAPTURES).read_text(encoding='utf-8')
    except FileNotFoundError:
        return []
    return validate_captures(json.loads(raw))


@contextmanager
def capture_lock(root):
    """Serialize short read/modify/write operations, not the app lifetime."""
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
            raise OSError('Quick Capture is finishing another save. Try again shortly.') from exc
        yield


def _mutate_captures(root, change):
    from writing_studio.store import JOURNAL, atomic_write, encode

    with capture_lock(root):
        try:
            pending = json.loads(_local_path(root, JOURNAL).read_text(encoding='utf-8'))
        except FileNotFoundError:
            pending = None
        if pending and (not isinstance(pending, dict)
                        or not isinstance(pending.get('changes'), dict)
                        or CAPTURES in pending['changes']):
            raise OSError('Open Writing Studio to recover its pending backup before changing captures.')
        captures = load_captures(root)
        result = change(captures)
        atomic_write(_local_path(root, CAPTURES), encode(validate_captures(captures)))
    return result


def _find_capture(rows, capture_id):
    ident = validate_capture_id(capture_id).casefold()
    for row in rows:
        if row['id'].casefold() == ident:
            return row
    raise ValueError('This Quick Capture record no longer exists.')


def add_capture(root, title, url='', notes=''):
    from writing_studio.store import now

    title, url, notes = _content(title, url, notes)
    row = dict(id=str(uuid4()), title=title, url=url, notes=notes, createdAt=now())

    def change(rows):
        rows.append(row)
        return row

    return _mutate_captures(root, change)


def update_capture(root, id, title, url='', notes=''):
    """Update an active record without changing its identity."""
    title, url, notes = _content(title, url, notes)

    def change(rows):
        row = _find_capture(rows, id)
        if row.get('deleted', False):
            raise ValueError('Restore this capture from Trash before editing it.')
        row.update(title=title, url=url, notes=notes)
        return row

    return _mutate_captures(root, change)


def set_capture_deleted(root, id, deleted=True):
    """Move a capture to Trash or restore it without removing reference targets."""
    if not isinstance(deleted, bool):
        raise ValueError('Invalid Quick Capture Trash state.')

    def change(rows):
        row = _find_capture(rows, id)
        if deleted:
            row['deleted'] = True
        else:
            row.pop('deleted', None)
        return row

    return _mutate_captures(root, change)


def attach_capture(document, capture):
    """Link once by ID, with a readable fallback for standalone exports."""
    validate_captures([capture])
    if capture.get('deleted', False):
        raise ValueError('Restore this capture from Trash before linking it.')
    sources = document['sources']
    ident = capture['id']
    if any(source.get('captureId', '').casefold() == ident.casefold() for source in sources):
        return False
    sources.append(dict(id=str(uuid4()), captureId=ident,
                        title=capture['title'], url=capture['url'], notes=capture['notes']))
    return True
