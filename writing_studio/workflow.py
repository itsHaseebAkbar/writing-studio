"""Production workflow shared by the desk, episode editor, and file import."""
import json
import re
from urllib.parse import urlsplit
from uuid import NAMESPACE_URL, uuid5

from .store import draft

STAGES = ('Idea', 'Outline', 'Research', 'Draft', 'Review', 'Ready', 'Recorded', 'Published')
ACTIVE = STAGES[2:6]
SOURCE_TYPES = ('Official data', 'Study', 'Public record', 'Editorial', 'Reporting', 'Other')
CHECKS = ('To check', 'Checked', 'Disputed')


def stage(row):
    return row.get('status') or ('Draft' if row.get('body','').strip() or row.get('scenes') else
                                  'Outline' if row.get('description','').strip() else 'Idea')


def public_url(value):
    try:
        url = urlsplit(value)
        return (url.scheme in ('http', 'https') and bool(url.hostname)
                and url.username is None and url.password is None
                and not any(c.isspace() or ord(c) < 32 for c in value) and '\\' not in value)
    except ValueError:
        return False


def live_documents(data):
    groups = {g['id']: {s['id'] for s in g['seasons'] if not s.get('deleted')}
              for g in data.get('series', []) if not g.get('deleted')}
    return [d for d in data['documents'] if not d.get('deleted')
            and (d.get('seriesId') is None or d['seriesId'] in groups)
            and (d.get('seasonId') is None or d['seasonId'] in groups.get(d.get('seriesId'), ()))]


def search_documents(rows, query='', selected=''):
    q = query.strip().casefold()
    number = re.fullmatch(r'(?:file[\s#]*|#)?([0-9]{1,12})', q)
    scoped = [d for d in rows if not selected or stage(d) == selected]
    if number:
        exact=[]
        for d in scoped:
            code=re.fullmatch(r'(?:file[\s#]*|#)?([0-9]{1,12})',d.get('code','').strip().casefold())
            if code and int(code[1])==int(number[1]):exact.append(d)
        if exact:return exact
    return [d for d in scoped if not q or q in ' '.join(d.get(k,'') for k in
            ('code','title','description','tags')).casefold()]


def import_dark_files(raw):
    if not isinstance(raw, dict) or not isinstance(raw.get('series'), list) or not raw['series']:
        raise ValueError('Choose a Dark Files workspace JSON saved from its web app.')
    def field(row, key, default=None):
        if not isinstance(row, dict) or not isinstance(val := row.get(key,default), str):
            raise ValueError('Invalid Dark Files '+key+' field.')
        return val
    def seq(row,key,default=None):
        if not isinstance(row,dict) or not isinstance(values := row.get(key,default),list):
            raise ValueError('Invalid Dark Files '+key+' list.')
        return values
    def identity(*parts):
        # Legacy deterministic ID namespace retained to avoid duplicate imports.
        return str(uuid5(NAMESPACE_URL, 'hos:dark-files:'+json.dumps(parts,ensure_ascii=True)))
    projects, documents, ideas = [], [], []
    series_ids = {}
    for group in raw['series']:
        g0 = field(group, 'id')
        g = dict(id=identity(g0), title=field(group,'title'), description=field(group,'notes'), seasons=[])
        projects.append(g)
        series_ids[g0] = g['id']
        for season in seq(group, 'seasons'):
            s0 = field(season,'id')
            s = dict(id=identity(g0,s0),title=field(season,'title'),description=field(season,'notes'))
            g['seasons'].append(s)
            for item in seq(season,'episodes'):
                d0 = field(item,'id')
                d = draft(field(item,'title'),g['id'],s['id'],field(item,'script'))
                d.update(id=identity(g0,s0,d0),description=field(item,'outline'),notes=field(item,'notes'),
                         code=field(item,'code'),status=field(item,'status'),tags=field(item,'tags'),due=field(item,'due'))
                if d['status'] not in STAGES:
                    raise ValueError('Unrecognized production stage.')
                documents.append(d)
                for ref in seq(item,'sources'):
                    link = field(ref,'url')
                    if link and not public_url(link):
                        raise ValueError('A reference URL is not a valid HTTP or HTTPS link.')
                    d['sources'].append({k:field(ref,k) for k in ('id','title','url','type','status','notes')})
                for ver in seq(item,'versions'):
                    d['versions'].append({k:field(ver,k) for k in ('id','label','at','body')})
    for item in seq(raw,'ideas',[]):
        idea = dict(id=identity('idea',field(item,'id')),title=field(item,'title'),description=field(item,'notes'))
        if item.get('seriesId') in series_ids:
            idea['seriesId']=series_ids[item['seriesId']]
        ideas.append(idea)
    return projects, documents, ideas
