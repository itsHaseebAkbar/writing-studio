"""Local project records and recoverable, atomic writes."""
from collections import defaultdict
from contextlib import ExitStack
import copy
import json
import os
from pathlib import Path
import re
import tempfile
from datetime import datetime, timezone
from uuid import uuid4

from writing_studio.captures import CAPTURES, capture_lock, load_captures, validate_capture_id, validate_captures
from writing_studio.research import RESEARCH, load_boards, research_lock, validate_boards, validate_research_id, validate_citation_fields

# Keep legacy on-disk format identifiers stable for shared-workspace/backups.
# They are protocol values only, not a dependency on another application.
MASTER = 'master.json'
JOURNAL = '.pending-write.json'
TOKEN = r'[A-Za-z0-9_-]{1,90}'
DATA_PATH = re.compile(rf'(?:master\.json|drafts/{TOKEN}\.json|projects/{TOKEN}/(?:project\.json|drafts/{TOKEN}\.json|seasons/{TOKEN}/(?:season\.json|{TOKEN}\.json)))\Z')
CUE = re.compile(r'^>\s*(?:Sound|Visuals|Notes):(?:\s|$)', re.I)

def now():
    return datetime.now(timezone.utc).isoformat()

def key(value):
    if not isinstance(value, str) or not re.fullmatch(TOKEN, value) or value.casefold() in {'master', 'project', 'season'}:
        raise ValueError('Invalid record ID in workspace.')
    return value

def record(title, **extra):
    return dict(id=str(uuid4()), title=title, description='', **extra)

def new_workspace():
    return dict(format='writing-studio', schemaVersion=1, id=str(uuid4()),
                title='Writing Studio', updatedAt=now(), series=[], documents=[], ideas=[])

def draft(title, series=None, season=None, body=''):
    row = record(title, body=body, notes='', sources=[], versions=[], updatedAt=now())
    if series:
        row['seriesId'] = series
    if season:
        row['seasonId'] = season
    return row

def metadata(row):
    return {k: row[k] for k in ('id','title','description','deleted') if k in row}

def script(row):
    if 'scenes' not in row:
        return row['body']
    chunks = []
    for scene in row['scenes']:
        title = ' '.join(scene['title'].split())
        pieces = [f'## {title}' if title else '', scene['narration']]
        for field, label in [('sound','Sound'),('visuals','Visuals'),('notes','Notes')]:
            if scene[field].strip():
                pieces.append('\n'.join(f'> {label}: {line}' for line in scene[field].splitlines()))
        chunks.append('\n\n'.join(p for p in pieces if p.strip()))
    return '\n\n'.join(c for c in chunks if c)

def voice(row):
    if 'scenes' in row:
        return '\n\n'.join(s['narration'] for s in row['scenes'] if s['narration'].strip())
    lines = [line for line in row['body'].splitlines() if not CUE.match(line) and not re.match(r'^#{1,6}\s',line)]
    lines = [re.sub(r'^\s*(?:[-*]|\d+[.)])\s+', '', line) for line in lines]
    return re.sub(r'\n{3,}', '\n\n', '\n'.join(lines)).strip()

def snapshot(row, name):
    version = dict(id=str(uuid4()),label=name,at=now(),body=script(row))
    if 'scenes' in row:
        version['scenes'] = copy.deepcopy(row['scenes'])
    if row.get('formatting'):version['formatting']=copy.deepcopy(row['formatting'])
    row['versions'].insert(0, version)

def validate(p):
    def fields(row, names):
        if not isinstance(row, dict) or any(not isinstance(row.get(k),str) for k in names):
            raise ValueError('An invalid or incomplete writing record was found.')
    def info(row):
        fields(row,('id','title'))
        key(row['id'])
        if not isinstance(row.get('description',''),str) or not isinstance(row.get('deleted',False),bool):
            raise ValueError('Invalid description or Trash state.')
    def seq(row,k,default=None):
        values=row.get(k,default)
        if not isinstance(values,list):
            raise ValueError(f'Invalid {k} collection.')
        return values
    def scenes(row):
        tags=row.get('formatting',{})
        if not isinstance(tags,dict) or any(k not in ('bold','italic','underline','center','right','justify') or not isinstance(v,list) or any(not isinstance(p,list) or len(p)!=2 or type(p[0]) is not int or type(p[1]) is not int or not 0<=p[0]<p[1]<=len(row['body']) for p in v) for k,v in tags.items()):
            raise ValueError('Invalid document formatting.')
        if 'scenes' in row:
            for scene in seq(row,'scenes'):
                fields(scene,('id','title','narration','sound','visuals','notes'))
    fields(p,('id','title','updatedAt'))
    if p.get('format')!='writing-studio' or p.get('schemaVersion')!=1:
        raise ValueError('This is not a supported Writing Studio backup.')
    validate_captures(p.get('captures', []))
    validate_boards(p.get('researchBoards', []))
    ids=set()
    def distinct(row):
        info(row)
        v=row['id'].casefold()
        if v in ids: raise ValueError('Duplicate record ID.')
        ids.add(v)
    mapping={}
    for g in seq(p,'series',[]):
        distinct(g)
        mapping[g['id']]=set()
        for season in seq(g,'seasons'):
            distinct(season)
            mapping[g['id']].add(season['id'])
    for idea in seq(p,'ideas',[]):
        distinct(idea)
        if 'seriesId' in idea and idea['seriesId'] not in mapping:
            raise ValueError('An idea points to a missing project.')
    for d in seq(p,'documents'):
        distinct(d)
        fields(d,('body','notes','updatedAt'))
        if any(k in d and not isinstance(d[k],str) for k in ('code','status','tags','due')):
            raise ValueError('Invalid production details.')
        sid, gid = d.get('seasonId'),d.get('seriesId')
        if (gid is not None and (not isinstance(gid,str) or gid not in mapping)) or (sid is not None and (not isinstance(sid,str) or sid not in mapping.get(gid,set()))):
            raise ValueError('A draft points to a missing project or season.')
        capture_refs=set()
        research_refs=set()
        for source in seq(d,'sources'):
            fields(source,('id','title','url','notes'))
            validate_citation_fields(source)
            if 'captureId' in source:
                linked_id=validate_capture_id(source['captureId']).casefold()
                if linked_id in capture_refs:
                    raise ValueError('An episode links to the same capture more than once.')
                capture_refs.add(linked_id)
            if 'researchSourceId' in source:
                linked_id=validate_research_id(source['researchSourceId']).casefold()
                canonical_id=validate_research_id(source.get('researchOriginId',source['researchSourceId'])).casefold()
                if {linked_id, canonical_id} & research_refs:
                    raise ValueError('An episode links to the same research source more than once.')
                research_refs.update((linked_id, canonical_id))
            elif 'researchOriginId' in source:
                raise ValueError('A research source origin requires a research reference.')
            if any(k in source and not isinstance(source[k],str) for k in ('type','status')):
                raise ValueError('Invalid reference details.')
        for ver in seq(d,'versions'):
            fields(ver,('id','label','at','body'))
            scenes(ver)
        scenes(d)
    return p

def encode(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True)+'\n'

def atomic_write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix='.writing-studio-', suffix='.tmp', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(text.encode('utf-8'))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)

def records(p):
    validate(p)
    files={}
    scoped=defaultdict(list)
    for d in p['documents']:
        scoped[d.get('seriesId'),d.get('seasonId')].append(d)
    def persist(base,docs):
        for row in docs:
            files[f"{base}/{key(row['id'])}.json"]=encode(row)
        return list(map(metadata,docs))
    for g in p.get('series',[]):
        gid = g['id']
        base = f"projects/{key(gid)}"
        for season in g['seasons']:
            sid=season['id']
            place=f'{base}/seasons/{key(sid)}'
            files[place+'/season.json']=encode({**metadata(season),'episodes':persist(place,scoped[gid,sid])})
        files[base+'/project.json']=encode({**metadata(g),'seasons':list(map(metadata,g['seasons'])),
                                          'drafts':persist(base+'/drafts',scoped[gid,None])})
    files[MASTER]=encode({k:p[k] for k in ('id','title','updatedAt')} | dict(
      format='hos-writing-files',schemaVersion=1,projects=list(map(metadata,p.get('series',[]))),
      drafts=persist('drafts',scoped[None,None]), ideas=p.get('ideas',[])))
    return files

class Store:
    def __init__(self, root):
        self.root=Path(root).resolve()
        self.root.mkdir(parents=True,exist_ok=True)
        self.baseline={}
        self.lock=(self.root/'.writer-lock').open('a+b')
        try:
            if os.name=='nt':
                import msvcrt
                self.lock.seek(0)
                if not self.lock.read(1):
                    self.lock.write(b'0')
                    self.lock.flush()
                self.lock.seek(0)
                msvcrt.locking(self.lock.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(self.lock.fileno(),fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            self.lock.close()
            raise OSError('Writing Studio is already open for this library.') from exc

    def close(self):
        self.lock.close()

    def path(self, relative):
        if relative not in (JOURNAL, CAPTURES, RESEARCH) and not DATA_PATH.fullmatch(relative):
            raise ValueError('Unsafe path in Writing Studio catalog.')
        p=(self.root/relative).resolve()
        if not p.is_relative_to(self.root):
            raise ValueError('Writing Studio data must stay inside its storage folder.')
        return p

    def apply_pending(self, *, module_locks_held=False):
        path=self.path(JOURNAL)
        if not path.exists():return
        tx=json.loads(path.read_text(encoding='utf-8'))
        if tx.get('format')!='hos-writing-txn' or not isinstance(tx.get('changes'),dict):
            raise ValueError('Unrecognized save recovery file.')
        entries=tx['changes']
        with ExitStack() as locks:
            # Use the same fixed order as import_backup whenever both are needed.
            if not module_locks_held:
                if CAPTURES in entries: locks.enter_context(capture_lock(self.root))
                if RESEARCH in entries: locks.enter_context(research_lock(self.root))
            self._apply_pending_entries(path, entries)

    def _apply_pending_entries(self, path, entries):
        for name, change in entries.items():
            target=self.path(name)
            if name==JOURNAL or not isinstance(change.get('next'),str):
                raise ValueError('Invalid pending record.')
            current=target.read_text(encoding='utf-8') if target.is_file() else None
            if current not in (change.get('old'),change['next']):
                raise OSError('Storage files changed outside Writing Studio. No recovery files were overwritten.')
        for name, change in sorted(entries.items(),key=lambda item:item[0]==MASTER):
            target=self.path(name)
            if not target.is_file() or target.read_text(encoding='utf-8')!=change['next']:
                atomic_write(target,change['next'])
            self.baseline[name]=change['next']
        path.unlink()

    def load(self):
        self.apply_pending()
        self.baseline={}
        captures=load_captures(self.root)
        boards=load_boards(self.root)
        if not self.path(MASTER).is_file():
            data=new_workspace()
            if captures:data['captures']=captures
            if boards:data['researchBoards']=boards
            return data
        def get(name):
            raw=self.path(name).read_text(encoding='utf-8')
            self.baseline[name]=raw
            return json.loads(raw)
        top=get(MASTER)
        if top.get('format')!='hos-writing-files' or top.get('schemaVersion')!=1:
            raise ValueError('Unrecognized Writing Studio catalog. Existing files were not changed.')
        p={k:top[k] for k in ('id','title','updatedAt')} | dict(format='writing-studio',schemaVersion=1,series=[],documents=[],ideas=top.get('ideas',[]))
        def read_docs(base,cards,gid=None,sid=None):
            for c in cards:
                d=get(f"{base}/{key(c['id'])}.json")
                if (d['id'], d.get('seriesId'), d.get('seasonId'))!=(c['id'],gid,sid):
                    raise ValueError('An episode does not match its catalog or folder.')
                p['documents'].append(d)
        for c in top['projects']:
            gid=key(c['id'])
            base=f'projects/{gid}'
            g=get(base+'/project.json')
            if g['id']!=gid:raise ValueError('A project does not match the master catalog.')
            row=metadata(g) | dict(seasons=[])
            p['series'].append(row)
            for card in g['seasons']:
                sid=key(card['id'])
                place=f'{base}/seasons/{sid}'
                season=get(place+'/season.json')
                if season['id']!=sid:raise ValueError('A season does not match the project catalog.')
                row['seasons'].append(metadata(season))
                read_docs(place,season['episodes'],gid,sid)
            read_docs(base+'/drafts',g['drafts'],gid)
        read_docs('drafts',top['drafts'])
        if captures:p['captures']=captures
        if boards:p['researchBoards']=boards
        return validate(p)

    def import_backup(self,p):
        """Restore writing records and merge related local apps in one journal."""
        validate(p)
        current=self.load()
        if any(current.get(k) for k in ('series','documents','ideas')):
            raise ValueError('Import into an empty Writing Studio library to avoid overwriting work.')
        def additions(local, imported, label):
            indexed={row['id'].casefold(): row for row in local}
            merged=list(local)
            for row in imported:
                ident=row['id'].casefold()
                if ident in indexed:
                    if indexed[ident]!=row:
                        raise ValueError(f'This backup conflicts with a local {label} record.')
                else:
                    merged.append(row)
            return merged if merged!=local else None
        with capture_lock(self.root), research_lock(self.root):
            captures=additions(load_captures(self.root),p.get('captures', []),'Quick Capture')
            boards=additions(load_boards(self.root),p.get('researchBoards', []),'Research Desk')
            self._save(p, captures=captures, boards=boards, module_locks_held=True)
        return self.load()

    def save(self,p):
        self._save(p)

    def _save(self,p, *, captures=None, boards=None, module_locks_held=False):
        self.apply_pending(module_locks_held=module_locks_held)
        files=records(p)
        for filename, rows, check in ((CAPTURES,captures,validate_captures), (RESEARCH,boards,validate_boards)):
            if rows is not None:
                try:
                    self.baseline[filename]=self.path(filename).read_text(encoding='utf-8')
                except FileNotFoundError:
                    self.baseline.pop(filename,None)
                files[filename]=encode(check(rows))
        changes={name:{'old':self.baseline.get(name),'next':value}
                 for name,value in files.items() if value!=self.baseline.get(name)}
        if not changes:return
        master=self.path(MASTER)
        on_disk=master.read_text(encoding='utf-8') if master.is_file() else None
        if on_disk!=self.baseline.get(MASTER):
            raise OSError('The master catalog changed outside Writing Studio. Restart before continuing.')
        for name,ch in changes.items():
            target=self.path(name)
            current=target.read_text(encoding='utf-8') if target.is_file() else None
            if current!=ch['old']:raise OSError('A project file changed outside Writing Studio.')
        atomic_write(self.path(JOURNAL),encode(dict(format='hos-writing-txn',changes=changes)))
        self.apply_pending(module_locks_held=module_locks_held)
