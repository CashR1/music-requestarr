"""V0.5 artist enrichment and community tools. Only additive database changes."""
import datetime as dt
import hashlib
import json
import logging
import random
import re
import sqlite3
import time
import threading
from pathlib import Path
from urllib.parse import quote, urlsplit
from html.parser import HTMLParser

import requests
from fastapi import Request
from fastapi.responses import Response, FileResponse, RedirectResponse
import app as m

SCHEMA = """
CREATE TABLE IF NOT EXISTS v5_settings (id INTEGER PRIMARY KEY CHECK(id=1), body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS v5_metadata (mid TEXT PRIMARY KEY, body TEXT NOT NULL, expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS v5_metadata_queue (mid TEXT PRIMARY KEY, created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS v5_overrides (mid TEXT PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS v5_preferences (name TEXT PRIMARY KEY REFERENCES users(name), body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS v5_saved (name TEXT NOT NULL REFERENCES users(name), mid TEXT NOT NULL, artist TEXT NOT NULL, bookmark INTEGER NOT NULL DEFAULT 0, follow INTEGER NOT NULL DEFAULT 0, shared INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(name,mid));
CREATE TABLE IF NOT EXISTS v5_votes (name TEXT NOT NULL REFERENCES users(name), job INTEGER NOT NULL REFERENCES jobs(id), PRIMARY KEY(name,job));
CREATE TABLE IF NOT EXISTS v5_notifications (id INTEGER PRIMARY KEY, name TEXT NOT NULL REFERENCES users(name), key TEXT NOT NULL, mid TEXT, message TEXT NOT NULL, created INTEGER NOT NULL, seen INTEGER NOT NULL DEFAULT 0, UNIQUE(name,key));
CREATE TABLE IF NOT EXISTS v5_follow_state (mid TEXT PRIMARY KEY, body TEXT NOT NULL, checked INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS v5_popularity (mid TEXT NOT NULL, day TEXT NOT NULL, name TEXT NOT NULL, listens INTEGER NOT NULL, PRIMARY KEY(mid,day));
CREATE TABLE IF NOT EXISTS v5_awards (name TEXT NOT NULL REFERENCES users(name), badge TEXT NOT NULL, earned INTEGER NOT NULL, PRIMARY KEY(name,badge));
CREATE TABLE IF NOT EXISTS v5_seasons (period TEXT PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS v5_clubs (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE, description TEXT NOT NULL, owner TEXT NOT NULL REFERENCES users(name), created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS v5_club_members (club INTEGER NOT NULL REFERENCES v5_clubs(id) ON DELETE CASCADE, name TEXT NOT NULL REFERENCES users(name), PRIMARY KEY(club,name));
CREATE TABLE IF NOT EXISTS v5_club_artists (club INTEGER NOT NULL REFERENCES v5_clubs(id) ON DELETE CASCADE, mid TEXT NOT NULL, artist TEXT NOT NULL, PRIMARY KEY(club,mid));
CREATE TABLE IF NOT EXISTS v5_runtime (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS v5_notify_user ON v5_notifications(name,seen,created);
"""
DEFAULT = dict(lidarr_metadata=True, musicbrainz=True, wikimedia=True, navidrome=True, cover_art=True,
               announcement='', homepage=['daily','weekly','trending','recent','library','community'], backups=True)
PREF = dict(images='real', genres='', country='', decade='', popularity='any', showcase=True, share_taste=False,
            title='', favorite='', sections=None, motion=True)
PHOTO_HOSTS = {'upload.wikimedia.org','assets.fanart.tv','images.fanart.tv','www.theaudiodb.com','theaudiodb.com',
               'artwork.lidarr.audio','images.lidarr.audio','cdn.lidarr.audio','images.plex.tv'}
USER_AGENT = 'MusicRequestarr/0.10.0 (https://github.com/CashR1/music-requestarr)'
SECTIONS = DEFAULT['homepage']
LOG = logging.getLogger('music-requestarr.v5')


def obj(table, key, value, defaults=None):
    with m.db() as c:
        row=c.execute(f'SELECT body FROM {table} WHERE {key}=?',(value,)).fetchone()
    return (defaults or {}) | (json.loads(row[0]) if row else {})


def store(table,key,value,body):
    with m.db() as c:
        c.execute(f'INSERT INTO {table}({key},body) VALUES(?,?) ON CONFLICT({key}) DO UPDATE SET body=excluded.body',(value,json.dumps(body)))


def settings(): return obj('v5_settings','id',1,DEFAULT)
def prefs(name): return obj('v5_preferences','name',name,PREF)


class Plain(HTMLParser):
    def __init__(self): super().__init__(convert_charrefs=True); self.parts=[]
    def handle_data(self,d): self.parts.append(d)


def plain(v,limit=4000):
    p=Plain()
    try: p.feed(str(v or '')[:limit*4]); return ' '.join(' '.join(p.parts).split())[:limit]
    except ValueError: return ''


def photo_url(value):
    """Known HTTPS image hosts only. Upgrade older public HTTP metadata links."""
    try:
        p=urlsplit(str(value or ''))
        if p.scheme in ('https','http') and p.hostname in PHOTO_HOSTS and not p.username and not p.password and not p.query and not p.fragment and p.port in (None,443) and len(str(value))<2000:
            return p._replace(scheme='https').geturl()
    except (ValueError,TypeError):pass
    return ''


def local_cover(value):
    v=str(value or '').split('?',1)[0]
    return v if re.fullmatch(r'/MediaCover/(?:Artists/)?[0-9]+/[a-zA-Z0-9_.-]+\.(?:jpg|jpeg|png|webp)',v,re.I) and '..' not in v else ''


def lid_photos(a):
    imgs=m.dicts(a.get('images'))
    imgs.sort(key=lambda i: 0 if str(i.get('coverType','')).lower() in ('poster','headshot') else 1)
    out=[]
    for i in imgs:
        for source in (local_cover(i.get('url')),photo_url(i.get('remoteUrl')),photo_url(i.get('url'))):
            if source and source not in out:out.append(source)
    poster=photo_url(a.get('remotePoster'))
    if poster and poster not in out:out.append(poster)
    return out[:8]

def lid_photo(a):
    return next(iter(lid_photos(a)),'')

def seed_artist(mid,a,local=False):
    """Merge search result hints without falsely marking metadata as fetched."""
    candidates=lid_photos(a) if settings()['lidarr_metadata'] else []
    with m.db() as c:
        c.execute('BEGIN IMMEDIATE')
        row=c.execute('SELECT body,expires FROM v5_metadata WHERE mid=?',(mid,)).fetchone()
        old=json.loads(row[0]) if row else {}
        d=dict(old)
        if not d.get('name'):d['name']=plain(a.get('artistName'),200)
        if local:d['in_lidarr']=True
        if candidates:
            d['lidarr_photos']=list(dict.fromkeys(candidates+d.get('lidarr_photos',[])))[:8]
            if not d.get('photo') or d.get('photo_provider')=='Lidarr':
                d.update(photo=d['lidarr_photos'][0],photo_provider='Lidarr')
        if d!=old:
            c.execute('INSERT INTO v5_metadata VALUES(?,?,?) ON CONFLICT(mid) DO UPDATE SET body=excluded.body,expires=excluded.expires',(mid,json.dumps(d),row[1] if row else 0))
    d,_=cached(mid)
    return '/api/v5/photo/'+mid if d.get('photo') else None


def cached(mid):
    with m.db() as c:
        row=c.execute('SELECT body,expires FROM v5_metadata WHERE mid=?',(mid,)).fetchone()
        override=c.execute('SELECT body FROM v5_overrides WHERE mid=?',(mid,)).fetchone()
    d=json.loads(row[0]) if row else {}
    s=settings()
    if d.get('bio_provider')=='Lidarr' and not s['lidarr_metadata'] or d.get('bio_provider')=='Wikipedia' and not s['wikimedia']: d.pop('bio',None)
    if d.get('photo_provider')=='Lidarr' and not s['lidarr_metadata'] or d.get('photo_provider')=='Wikimedia Commons' and not s['wikimedia']: d.pop('photo',None)
    if not s['musicbrainz']: d.pop('facts',None)
    if not s['lidarr_metadata']:d.pop('lidarr_photos',None)
    if not s['wikimedia']:d.pop('secondary_photo',None)
    if override:
        changes=json.loads(override[0]);d.update(changes);d['overridden']=True;d['photo_overridden']='photo' in changes
    return d, bool(row and row[1]>m.now())


def enqueue(mids, force=False, priority=False):
    with m.db() as c:
        for mid in mids:
            if c.execute('SELECT COUNT(*) FROM v5_metadata_queue').fetchone()[0]>=500:break
            if force or not c.execute('SELECT 1 FROM v5_metadata WHERE mid=? AND expires>?',(mid,m.now())).fetchone():
                c.execute('INSERT OR IGNORE INTO v5_metadata_queue VALUES(?,?)',(mid,0 if priority else m.now()))
                if priority:c.execute('UPDATE v5_metadata_queue SET created=0 WHERE mid=?',(mid,))


def url_rel(artist, host):
    for r in m.dicts(artist.get('relations')):
        v=str((r.get('url') or {}).get('resource',''))
        try:
            p=urlsplit(v)
            if p.scheme in ('https','http') and p.hostname==host:return p
        except ValueError:pass
    return None


def enrich(mid):
    s=settings(); old,_=cached(mid); d={}; errors=[]
    if old.get('in_lidarr'):d['in_lidarr']=True
    if s['lidarr_metadata'] and old.get('lidarr_photos'):
        d.update(lidarr_photos=old['lidarr_photos'],photo=old['lidarr_photos'][0],photo_provider='Lidarr')
    if s['lidarr_metadata']:
        try:
            a=m.find_artist(m.config(),mid) or m.lookup(m.config(),mid)
            d['name']=plain(a.get('artistName'),200)
            d['genres']=[plain(g,80) for g in (a.get('genres') or [])[:12]]
            if a.get('overview'):d.update(bio=plain(a['overview']),bio_provider='Lidarr')
            if lid_photo(a):
                candidates=list(dict.fromkeys(lid_photos(a)+d.get('lidarr_photos',[])))[:8]
                d.update(photo=candidates[0],photo_provider='Lidarr',lidarr_photos=candidates)
            d['disambiguation']=plain(a.get('disambiguation'),300)
        except (m.ServiceError,KeyError,TypeError):errors.append('Lidarr')
    if s['musicbrainz']:
        try:
            a=m.public_metadata('mb','/ws/2/artist/'+mid,{'fmt':'json','inc':'url-rels+genres+artist-rels'})
            if m.valid_mid(a.get('id'))!=mid:raise m.ServiceError('Artist identity mismatch.')
            facts={k:plain(a.get(k),100) for k in ['type','country','disambiguation'] if a.get(k)}
            for k in ['area','begin-area']:
                if isinstance(a.get(k),dict):facts[k]=plain(a[k].get('name'),100)
            life=a.get('life-span') or {}
            facts['begin']=plain(life.get('begin'),20);facts['end']=plain(life.get('end'),20)
            members=[plain((r.get('artist') or {}).get('name'),150) for r in m.dicts(a.get('relations')) if r.get('type')=='member of band' and r.get('direction')=='backward']
            facts['members']=list(dict.fromkeys(x for x in members if x))[:30]
            d['facts']=facts;d['name']=plain(a.get('name'),200) or d.get('name','')
            d['genres']=list(dict.fromkeys(d.get('genres',[])+[plain(g.get('name'),80) for g in m.dicts(a.get('genres')) if g.get('name')]))[:12]
            q=url_rel(a,'www.wikidata.org') or url_rel(a,'wikidata.org')
            wiki=url_rel(a,'en.wikipedia.org')
            if s['wikimedia']:
                item={}
                if q and re.fullmatch(r'/wiki/Q[0-9]+',q.path):
                    qid=q.path.rsplit('/',1)[-1]
                    try:
                        wd=m.public_metadata('wd','/w/api.php',{'action':'wbgetentities','ids':qid,'props':'claims|sitelinks','format':'json','sitefilter':'enwiki'})
                        item=wd.get('entities',{}).get(qid,{})
                    except m.ServiceError:errors.append('Wikidata')
                title=(item.get('sitelinks',{}).get('enwiki') or {}).get('title')
                if not title and wiki and wiki.path.startswith('/wiki/'):
                    from urllib.parse import unquote
                    title=unquote(wiki.path[6:]).replace('_',' ')
                if title and not d.get('bio'):
                    try:
                        w=m.public_metadata('wiki','/w/api.php',{'action':'query','prop':'extracts','exintro':1,'explaintext':1,'titles':title,'redirects':1,'format':'json'})
                        page=next(iter(w.get('query',{}).get('pages',{}).values()),{})
                        if page.get('extract'):
                            d.update(bio=plain(page['extract']),bio_provider='Wikipedia',bio_url='https://en.wikipedia.org/wiki/'+quote(str(page.get('title',title)).replace(' ','_'),safe=''),bio_license='CC BY-SA (Wikipedia)')
                    except m.ServiceError:errors.append('Wikipedia')
                if not d.get('photo') or d.get('photo_provider')=='Lidarr':
                    claims=m.dicts(item.get('claims',{}).get('P18'))
                    for claim in claims[:2]:
                        file=(((claim.get('mainsnak') or {}).get('datavalue') or {}).get('value'))
                        if not isinstance(file,str) or len(file)>250:continue
                        try:
                            im=m.public_metadata('commons','/w/api.php',{'action':'query','titles':'File:'+file,'prop':'imageinfo','iiprop':'url|extmetadata','iiurlwidth':640,'format':'json'})
                            p=next(iter(im.get('query',{}).get('pages',{}).values()),{})
                            info=next(iter(m.dicts(p.get('imageinfo'))),{})
                            meta=info.get('extmetadata') or {}
                            license=plain((meta.get('LicenseShortName') or {}).get('value'),100)
                            image=photo_url(info.get('thumburl') or info.get('url'))
                            if image and license:
                                wiki_photo=dict(photo=image,photo_provider='Wikimedia Commons',photo_license=license,photo_credit=plain((meta.get('Artist') or {}).get('value'),300),photo_url='https://commons.wikimedia.org/wiki/'+quote('File:'+file.replace(' ','_'),safe=':'))
                                if not d.get('photo'):d.update(wiki_photo)
                                else:d['secondary_photo']=wiki_photo
                                break
                        except m.ServiceError:errors.append('Wikimedia Commons')
                # Last resort: a free lead image on the verified Wikipedia page.
                # Do not guess artist identity by name or scrape search engine images.
                if title and not d.get('secondary_photo') and (not d.get('photo') or d.get('photo_provider')=='Lidarr'):
                    try:
                        w=m.public_metadata('wiki','/w/api.php',{'action':'query','prop':'pageimages','piprop':'name','pilicense':'free','titles':title,'redirects':1,'format':'json'})
                        p=next(iter(w.get('query',{}).get('pages',{}).values()),{})
                        file=p.get('pageimage')
                        if isinstance(file,str) and 0<len(file)<=250:
                            raw=m.public_metadata('commons','/w/api.php',{'action':'query','titles':'File:'+file,'prop':'imageinfo','iiprop':'url|extmetadata','iiurlwidth':640,'format':'json'})
                            page=next(iter(raw.get('query',{}).get('pages',{}).values()),{})
                            info=next(iter(m.dicts(page.get('imageinfo'))),{})
                            meta=info.get('extmetadata') or {};license=plain((meta.get('LicenseShortName') or {}).get('value'),100)
                            image=photo_url(info.get('thumburl') or info.get('url'))
                            if image and license:
                                candidate=dict(photo=image,photo_provider='Wikimedia Commons',photo_license=license,photo_credit=plain((meta.get('Artist') or {}).get('value'),300),photo_url='https://commons.wikimedia.org/wiki/'+quote('File:'+file.replace(' ','_'),safe=':'))
                                if not d.get('photo'):d.update(candidate)
                                else:d['secondary_photo']=candidate
                    except (m.ServiceError,KeyError,TypeError,AttributeError):errors.append('Wikipedia artwork')
        except (m.ServiceError,KeyError,TypeError,AttributeError):errors.append('MusicBrainz')
    # Retain last known good data during outages, but never emit disabled-provider values.
    if errors:
        for k in ['name','genres','facts','bio','bio_provider','bio_url','bio_license','photo','photo_provider','photo_license','photo_credit','photo_url']:
            if k not in d and k in old and not old.get('overridden'):d[k]=old[k]
    d['providers_unavailable']=list(dict.fromkeys(errors));d['updated']=m.now()
    expiry=m.now()+(1800 if errors else (7*86400 if d.get('photo') or d.get('bio') else 86400))
    with m.db() as c:
        c.execute('INSERT INTO v5_metadata VALUES(?,?,?) ON CONFLICT(mid) DO UPDATE SET body=excluded.body,expires=excluded.expires',(mid,json.dumps(d),expiry))
        c.execute('DELETE FROM v5_metadata_queue WHERE mid=?',(mid,))


def public_profile(mid):
    d,fresh=cached(mid)
    if not fresh:enqueue([mid])
    return {k:v for k,v in d.items() if k not in ('photo','lidarr_photos','secondary_photo')} | {'mbid':mid,'image':'/api/v5/photo/'+mid if d.get('photo') else None,'pending':not fresh,'fallback':m.artwork(mid)}


def image_bytes(url,headers=None,form=None):
    # Reject redirects and executable image formats. The only credentialed URLs are admin-configured services.
    with requests.Session() as session:
        session.trust_env=False
        with session.request('POST' if form else 'GET',url,headers=headers or {},data=form,timeout=(4,10),allow_redirects=False,stream=True) as r:
            if r.status_code!=200:return None
            raw=bytearray()
            for chunk in r.iter_content(32768):
                raw.extend(chunk)
                if len(raw)>4*1024*1024:return None
            raw=bytes(raw)
            typ='image/jpeg' if raw.startswith(b'\xff\xd8\xff') else 'image/png' if raw.startswith(b'\x89PNG\r\n\x1a\n') else 'image/webp' if raw[:4]==b'RIFF' and raw[8:12]==b'WEBP' else None
            return (raw,typ) if typ else None


PHOTO_MISSES={};PHOTO_MISS_LOCK=threading.Lock()
def serve_artist_source(src):
    remote=photo_url(src);local=local_cover(src)
    if not (remote or local):return None
    key=hashlib.sha256((src+'|'+(m.config()['lidarr_url'] if local else '')).encode()).hexdigest()
    folder=m.DATA/'v5-images';folder.mkdir(exist_ok=True)
    for ext,typ in [('jpg','image/jpeg'),('png','image/png'),('webp','image/webp')]:
        f=folder/(key+'.'+ext)
        if f.is_file() and m.now()-f.stat().st_mtime<30*86400:return FileResponse(f,media_type=typ)
    with PHOTO_MISS_LOCK:
        if PHOTO_MISSES.get(key,0)>m.now():return None
    try:
        data=image_bytes(remote or m.config()['lidarr_url']+local,{'User-Agent':USER_AGENT} if remote else {'X-Api-Key':m.config()['lidarr_key']})
        if data:
            raw,typ=data;ext={'image/jpeg':'jpg','image/png':'png','image/webp':'webp'}[typ]
            f=folder/(key+'.'+ext)
            import tempfile
            with tempfile.NamedTemporaryFile(dir=folder,delete=False) as temp:temp.write(raw);tmp=Path(temp.name)
            tmp.replace(f);return FileResponse(f,media_type=typ)
    except (requests.RequestException,OSError):pass
    with PHOTO_MISS_LOCK:
        PHOTO_MISSES[key]=m.now()+300
        while len(PHOTO_MISSES)>2000:PHOTO_MISSES.pop(next(iter(PHOTO_MISSES)))
    return None

@m.app.get('/api/v5/photo/{mid}')
def photo(mid:str,req:Request):
    u=m.who(req);mid=m.mbid(mid);d,_=cached(mid)
    if prefs(u['name'])['images']=='abstract':return RedirectResponse(m.artwork(mid))
    if not d.get('photo'):m.err(404,'No artist photo found.')
    m.rate(req,'v5photo',u['name'],180,60)
    candidates=[d['photo']]
    if d.get('photo_provider')=='Lidarr' and not d.get('photo_overridden'):
        candidates+=d.get('lidarr_photos',[])
    for src in list(dict.fromkeys(candidates))[:4]:
        response=serve_artist_source(src)
        if response:return response
    m.err(404,'Artist image unavailable.')

@m.app.get('/api/v061/secondary-photo/{mid}')
def secondary_photo(mid:str,req:Request):
    u=m.who(req);mid=m.mbid(mid);d,_=cached(mid)
    if prefs(u['name'])['images']=='abstract' or d.get('photo_overridden'):m.err(404,'Artwork unavailable.')
    m.rate(req,'v061second',u['name'],120,60)
    result=serve_artist_source((d.get('secondary_photo') or {}).get('photo')) if d.get('secondary_photo') else None
    if result:return result
    m.err(404,'Artwork unavailable.')

NAV_INDEX={};NAV_INDEX_LOCK=threading.Lock()
def nav_index(req):
    key=m.digest(req.cookies.get(m.COOKIE,''))
    with NAV_INDEX_LOCK:
        found=NAV_INDEX.get(key)
        if found and found[0]>m.now():return found[1]
    data=m.nav_user_call(req,'getArtists')
    rows=[a for idx in m.dicts((data.get('artists') or {}).get('index')) for a in m.dicts(idx.get('artist'))]
    with NAV_INDEX_LOCK:
        NAV_INDEX[key]=(m.now()+300,rows)
        for k in list(NAV_INDEX):
            if NAV_INDEX[k][0]<=m.now():NAV_INDEX.pop(k,None)
        while len(NAV_INDEX)>32:NAV_INDEX.pop(next(iter(NAV_INDEX)))
    return rows

def nav_candidate(req,d,index):
    mid=d['mbid'];matches=[a for a in index if m.valid_mid(a.get('musicBrainzId'))==mid]
    if not matches and d.get('in_lidarr') and d.get('name'):
        # User's library may intentionally omit MusicBrainz tags. Only accept unique, exact local identities.
        name=d['name'].casefold().strip()
        local=[a for a in index if not a.get('musicBrainzId') and str(a.get('name','')).casefold().strip()==name]
        try:owners=[a for a in m.dicts(m.catalog()) if str(a.get('artistName','')).casefold().strip()==name]
        except (m.ServiceError,TypeError):owners=[]
        if len(owners)==1 and m.valid_mid(owners[0].get('foreignArtistId'))==mid:matches=local
    if len(matches)!=1:return None
    a=matches[0]
    if a.get('coverArt'):return '/api/v5/nav-art?id='+quote(str(a['coverArt']),safe='')
    return None

@m.app.post('/api/v5/metadata')
def metadata(body:dict,req:Request):
    u=m.who(req);m.rate(req,'v5meta',u['name'],100,60)
    ids=body.get('mbids')
    if not isinstance(ids,list) or len(ids)>40:m.err(400,'Choose up to 40 artist IDs.')
    mids=list(dict.fromkeys(m.mbid(x) for x in ids))
    if body.get('priority') is True and len(mids)==1:enqueue(mids,priority=True)
    rows=[public_profile(mid) for mid in mids]
    if prefs(u['name'])['images']!='abstract':
        for row in rows:
            d,_=cached(row['mbid'])
            row.update(m.art7.hint(row['mbid'],row.get('name','')))
            sec=d.get('secondary_photo')
            if sec and not d.get('photo_overridden'):
                row['secondary_image']='/api/v061/secondary-photo/'+row['mbid']
                row['secondary_credit']={k:v for k,v in sec.items() if k!='photo'}
            if settings()['cover_art'] and settings()['musicbrainz'] and not d.get('photo_overridden'):
                row['album_image']='/api/v061/album-art/'+row['mbid']
        if settings()['navidrome'] and any(r.get('in_lidarr') for r in rows):
            try:
                index=nav_index(req)
                for row in rows:
                    if row.get('in_lidarr'):row['nav_image']=nav_candidate(req,row,index)
            except (m.ServiceError,m.HTTPException,TypeError,KeyError):pass
    if prefs(u['name'])['images']=='abstract':
        for row in rows:row['image']=None
    return {'artists':rows}


@m.app.get('/api/v5/nav-art')
def nav_art(req:Request,id:str):
    u=m.who(req);m.rate(req,'v5navart',u['name'],100,60)
    if not settings()['navidrome'] or prefs(u['name'])['images']=='abstract' or not id or len(id)>200:m.err(404,'Artwork unavailable.')
    with m.NAV_LOCK:entry=m.NAV_SESSIONS.get(m.digest(req.cookies.get(m.COOKIE,'')))
    if not entry or entry[0]<=m.now() or entry[1]!=m.config()['navidrome_url']:m.err(404,'Artwork unavailable.')
    try:
        data=image_bytes(entry[1]+'/rest/getCoverArt.view',form=entry[2]|{'id':id,'size':640})
        if data:return Response(data[0],media_type=data[1])
    except requests.RequestException:pass
    m.err(404,'Artwork unavailable.')


@m.app.get('/api/v5/nav-info/{mid}')
def nav_info(mid:str,req:Request):
    u=m.who(req);mid=m.mbid(mid);m.rate(req,'v5navinfo',u['name'],20,60)
    if not settings()['navidrome']:return {}
    existing=m.find_artist(m.config(),mid);a=existing or m.lookup(m.config(),mid)
    rows=m.dicts(m.nav_user_call(req,'search3',{'query':a['artistName'],'artistCount':25,'albumCount':0,'songCount':0}).get('searchResult3',{}).get('artist'))
    matches=[r for r in rows if m.valid_mid(r.get('musicBrainzId'))==mid]
    if not matches and existing:
        name=str(a['artistName']).casefold().strip()
        owners=[r for r in m.dicts(m.catalog()) if str(r.get('artistName','')).casefold().strip()==name]
        if len(owners)==1 and m.valid_mid(owners[0].get('foreignArtistId'))==mid:
            matches=[r for r in rows if not r.get('musicBrainzId') and str(r.get('name','')).casefold().strip()==name]
    if len(matches)!=1:return {}
    r=matches[0]
    try:r=r|m.nav_user_call(req,'getArtist',{'id':r['id']}).get('artist',{})
    except (m.ServiceError,m.HTTPException):pass
    try:info=m.nav_user_call(req,'getArtistInfo2',{'id':r['id'],'count':0}).get('artistInfo2',{})
    except (m.ServiceError,m.HTTPException):info={}
    art=next((x.get('coverArt') for x in m.dicts(r.get('album')) if x.get('coverArt')),None)
    return {'bio':plain(info.get('biography')),'image':'/api/v5/nav-art?id='+quote(str(r['coverArt']),safe='') if r.get('coverArt') else None,'album_image':'/api/v5/nav-art?id='+quote(str(art),safe='') if art else None,'source':'Navidrome'}

@m.app.get('/api/v5/releases/{mid}')
def releases(mid:str,req:Request,offset:int=0):
    u=m.who(req);mid=m.mbid(mid);m.rate(req,'v5releases',u['name'],20,60)
    if offset<0 or offset>1000:m.err(400,'Invalid page.')
    a=m.find_artist(m.config(),mid);local={}
    if a:
        profile=m.profile_info(m.lid(m.config(),'metadataprofile/'+str(a['metadataProfileId'])))
        for r in m.dicts(m.lid(m.config(),'album',params={'artistId':a['id']})):
            if not m.eligible(r,profile):continue
            rid=m.valid_mid(r.get('foreignAlbumId'))
            if rid:local[rid]=r
    rows=[];s=settings();next_offset=None
    if s['musicbrainz']:
        try:
            data=m.public_metadata('mb','/ws/2/release-group',{'artist':mid,'type':'album|ep|single','fmt':'json','limit':50,'offset':offset})
            for r in m.dicts(data.get('release-groups')):
                rid=m.valid_mid(r.get('id'))
                if rid:
                    own=local.get(rid)
                    rows.append({'mbid':rid,'title':plain(r.get('title'),300),'type':r.get('primary-type'),'date':r.get('first-release-date'),'status':('complete' if m.album_complete(own) else 'missing files' if own.get('monitored') else 'unmonitored') if own else 'not tracked','image':'https://coverartarchive.org/release-group/'+rid+'/front-250' if s['cover_art'] else None})
            if offset+50<int(data.get('release-group-count',0)):next_offset=offset+50
        except (m.ServiceError,ValueError,TypeError):pass
    if not rows and not offset:
        rows=[{'mbid':rid,'title':plain(r.get('title'),300),'type':r.get('albumType'),'date':r.get('releaseDate'),'status':'complete' if m.album_complete(r) else 'missing files' if r.get('monitored') else 'unmonitored','image':'https://coverartarchive.org/release-group/'+rid+'/front-250' if s['cover_art'] else None} for rid,r in local.items()][:100]
    return {'releases':rows,'next_offset':next_offset,'complete':sum(m.album_complete(r) for r in local.values()),'tracked':len(local),'note':'MusicBrainz release groups may include editions outside your Lidarr metadata profile. Availability uses matched release-group IDs, not titles.'}

@m.app.get('/api/v5/settings')
def get_settings(req:Request):
    m.who(req,True);s=settings()
    with m.db() as c:
        s['cached_artists']=c.execute('SELECT COUNT(*) FROM v5_metadata').fetchone()[0]
        s['queued_artists']=c.execute('SELECT COUNT(*) FROM v5_metadata_queue').fetchone()[0]
    s['backups_available']=[p.name for p in sorted((m.DATA/'backups').glob('requestarr-*.sqlite3'),reverse=True)][:14]
    return s


@m.app.post('/api/v5/settings')
def set_settings(body:dict,req:Request):
    u=m.who(req,True);s=settings();old=s.copy()
    for k in ('lidarr_metadata','musicbrainz','wikimedia','navidrome','cover_art','backups'):
        if k in body:s[k]=body[k] is True
    if 'announcement' in body:s['announcement']=plain(body['announcement'],500)
    if 'homepage' in body:
        if not isinstance(body['homepage'],list) or any(x not in SECTIONS for x in body['homepage']):m.err(400,'Invalid homepage sections.')
        s['homepage']=list(dict.fromkeys(body['homepage']))
    store('v5_settings','id',1,s)
    with m.db() as c:
        if any(old[k]!=s[k] for k in ('lidarr_metadata','musicbrainz','wikimedia')):c.execute('UPDATE v5_metadata SET expires=0')
        c.execute('INSERT INTO audit(actor,action,target,ts) VALUES(?,?,?,?)',(u['name'],'metadata settings updated','v5 configuration',m.now()))
    return s


@m.app.post('/api/v5/provider-test')
def provider_test(body:dict,req:Request):
    u=m.who(req,True);m.rate(req,'v5provider',u['name'],6,60)
    which=body.get('provider')
    tests={'lidarr':lambda:m.lid(m.config(),'system/status'),'navidrome':lambda:m.nav_user_call(req,'ping'),
           'musicbrainz':lambda:m.public_metadata('mb','/ws/2/artist',{'query':'artist:example','fmt':'json','limit':1}),
           'wikimedia':lambda:m.public_metadata('commons','/w/api.php',{'action':'query','meta':'siteinfo','format':'json'}),
           'listenbrainz':lambda:m.public_metadata('lb','/1/stats/sitewide/artists',{'range':'month','count':1})}
    if which not in tests:m.err(400,'Unknown provider.')
    try:tests[which]();return {'connected':True,'provider':which}
    except (m.ServiceError,m.HTTPException):return {'connected':False,'provider':which}


@m.app.post('/api/v5/override/{mid}')
def override(mid:str,body:dict,req:Request):
    u=m.who(req,True);mid=m.mbid(mid)
    if body.get('reset') is True:
        with m.db() as c:c.execute('DELETE FROM v5_overrides WHERE mid=?',(mid,))
    else:
        d={}
        if 'bio' in body:d.update(bio=plain(body['bio']),bio_provider='Administrator',bio_url='',bio_license='')
        if 'photo' in body:
            photo=photo_url(body['photo'])
            if body['photo'] and not photo:m.err(400,'Use an HTTPS URL from Wikimedia Commons or a supported artwork host. No arbitrary or private URLs.')
            d.update(photo=photo,photo_provider='Administrator',photo_credit=plain(body.get('credit'),300),photo_license=plain(body.get('license'),100),photo_url='')
        store('v5_overrides','mid',mid,d)
    if body.get('refresh') is True:enqueue([mid],True)
    with m.db() as c:c.execute('INSERT INTO audit(actor,action,target,ts) VALUES(?,?,?,?)',(u['name'],'artist metadata override',mid,m.now()))
    return {'saved':True}


@m.app.get('/api/v5/preferences')
def get_preferences(req:Request):
    u=m.who(req);s=settings();return prefs(u['name'])|{'default_sections':s['homepage'],'announcement':s['announcement']}


@m.app.post('/api/v5/preferences')
def set_preferences(body:dict,req:Request):
    u=m.who(req);p=prefs(u['name'])
    for k,options in [('images',('real','abstract')),('popularity',('any','underground','popular'))]:
        if k in body and body[k] in options:p[k]=body[k]
    for k in ('showcase','share_taste','motion'):
        if k in body:p[k]=body[k] is True
    for k,n in [('genres',80),('country',2),('decade',4),('title',50),('favorite',36)]:
        if k in body:p[k]=plain(body[k],n)
    if p['favorite'] and not m.valid_mid(p['favorite']):m.err(400,'Invalid favorite artist.')
    if 'sections' in body:
        if body['sections'] is None:p['sections']=None
        elif isinstance(body['sections'],list) and all(x in SECTIONS for x in body['sections']):p['sections']=list(dict.fromkeys(body['sections']))
        else:m.err(400,'Invalid homepage sections.')
    store('v5_preferences','name',u['name'],p);return p


def saved_row(c,name,mid):
    r=c.execute('SELECT * FROM v5_saved WHERE name=? AND mid=?',(name,mid)).fetchone()
    return dict(r) if r else {'mid':mid,'bookmark':0,'follow':0,'shared':0}


@m.app.get('/api/v5/saved')
def saved(req:Request,mid:str=''):
    u=m.who(req)
    with m.db() as c:
        if mid:return saved_row(c,u['name'],m.mbid(mid))
        rows=[dict(r) for r in c.execute('SELECT mid,artist,bookmark,follow,shared FROM v5_saved WHERE name=? ORDER BY artist LIMIT 500',(u['name'],))]
    return {'artists':[r|{'mbid':r['mid'],'name':r['artist'],'image':m.artwork(r['mid'])} for r in rows]}


@m.app.post('/api/v5/saved')
def save_artist(body:dict,req:Request):
    u=m.who(req);mid=m.mbid(body.get('mbid'));m.rate(req,'v5save',u['name'],50,60)
    a=m.find_artist(m.config(),mid) or m.lookup(m.config(),mid)
    with m.db() as c:
        c.execute('BEGIN IMMEDIATE')
        row=saved_row(c,u['name'],mid)
        for k in ('bookmark','follow','shared'):
            if k in body:row[k]=int(body[k] is True)
        if not row['bookmark']:row['shared']=0
        if any(row[k] for k in ('bookmark','follow','shared')):
            if not c.execute('SELECT 1 FROM v5_saved WHERE name=? AND mid=?',(u['name'],mid)).fetchone() and c.execute('SELECT COUNT(*) FROM v5_saved WHERE name=?',(u['name'],)).fetchone()[0]>=500:m.err(400,'Watchlist limit reached.')
            c.execute('INSERT INTO v5_saved VALUES(?,?,?,?,?,?) ON CONFLICT(name,mid) DO UPDATE SET artist=excluded.artist,bookmark=excluded.bookmark,follow=excluded.follow,shared=excluded.shared',(u['name'],mid,plain(a['artistName'],200),row['bookmark'],row['follow'],row['shared']))
        else:c.execute('DELETE FROM v5_saved WHERE name=? AND mid=?',(u['name'],mid))
    return {k:row[k] for k in ('mid','bookmark','follow','shared')}


@m.app.get('/api/v5/recommendations')
def recommendations(req:Request):
    m.who(req)
    with m.db() as c:
        rows=[dict(r) for r in c.execute('SELECT s.mid AS mbid,MIN(s.artist) AS name,COUNT(*) AS recommendations FROM v5_saved s JOIN users u ON u.name=s.name WHERE s.shared=1 AND s.bookmark=1 AND u.enabled=1 GROUP BY s.mid ORDER BY recommendations DESC,name LIMIT 30')]
    return {'artists':[r|{'image':m.artwork(r['mbid'])} for r in rows]}


@m.app.get('/api/v5/votes')
def votes(req:Request):
    u=m.who(req)
    with m.db() as c:
        rows=[dict(r) for r in c.execute("""SELECT j.id,j.mbid,j.artist AS name,COUNT(v.name) AS votes,
             EXISTS(SELECT 1 FROM v5_votes x WHERE x.job=j.id AND x.name=?) AS voted
             FROM jobs j LEFT JOIN v5_votes v ON v.job=j.id AND EXISTS(SELECT 1 FROM users vu WHERE vu.name=v.name AND vu.enabled=1)
             WHERE j.state='pending' GROUP BY j.id ORDER BY votes DESC,j.created LIMIT 100""",(u['name'],))]
    return {'requests':rows}


@m.app.post('/api/v5/vote/{jid}')
def vote(jid:int,body:dict,req:Request):
    u=m.who(req);m.rate(req,'v5vote',u['name'],30,60)
    with m.db() as c:
        c.execute('BEGIN IMMEDIATE')
        if not c.execute("SELECT 1 FROM jobs WHERE id=? AND state='pending'",(jid,)).fetchone():m.err(404,'Pending request not found.')
        if body.get('enabled') is True:c.execute('INSERT OR IGNORE INTO v5_votes VALUES(?,?)',(u['name'],jid))
        else:c.execute('DELETE FROM v5_votes WHERE name=? AND job=?',(u['name'],jid))
    return {'saved':True}


@m.app.get('/api/v5/notifications')
def notifications(req:Request):
    u=m.who(req)
    with m.db() as c:
        rows=[dict(r) for r in c.execute('SELECT id,mid,message,created,seen FROM v5_notifications WHERE name=? ORDER BY created DESC,id DESC LIMIT 100',(u['name'],))]
        count=c.execute('SELECT COUNT(*) FROM v5_notifications WHERE name=? AND seen=0',(u['name'],)).fetchone()[0]
    return {'notifications':rows,'unread':count}


@m.app.post('/api/v5/notifications')
def read_notifications(body:dict,req:Request):
    u=m.who(req)
    with m.db() as c:
        if body.get('all') is True:c.execute('UPDATE v5_notifications SET seen=1 WHERE name=?',(u['name'],))
        elif isinstance(body.get('id'),int):c.execute('UPDATE v5_notifications SET seen=1 WHERE name=? AND id=?',(u['name'],body['id']))
        else:m.err(400,'Choose a notification.')
    return {'saved':True}


def notify(c,name,key,mid,message):
    pref=c.execute('SELECT body FROM v7_notify WHERE name=?',(name,)).fetchone()
    if pref:
        prefs=json.loads(pref[0]);category='releases' if key.startswith('new:') else 'requests' if key.startswith(('available:','complete:')) else 'community'
        if not prefs.get(category,True):return
    c.execute('INSERT OR IGNORE INTO v5_notifications(name,key,mid,message,created) VALUES(?,?,?,?,?)',(name,key,mid,message,m.now()))


def follow_poll(limit=12):
    cfg=m.config()
    with m.db() as c:
        targets=c.execute("""SELECT t.mid FROM (SELECT mid FROM v5_saved WHERE follow=1 UNION SELECT mbid FROM jobs WHERE state='monitored') t
             LEFT JOIN v5_follow_state f ON f.mid=t.mid WHERE COALESCE(f.checked,0)<? ORDER BY COALESCE(f.checked,0) LIMIT ?""",(m.now()-900,limit)).fetchall()
    if not targets:return
    artists={m.valid_mid(a.get('foreignArtistId')):a for a in m.dicts(m.catalog())}
    for (mid,) in targets:
        a=artists.get(mid)
        try:
            releases=m.dicts(m.lid(cfg,'album',params={'artistId':a['id']})) if a else []
            if not a and settings()['musicbrainz'] and m.v4_settings()['discovery']:
                # Public untracked follow: bounded release-group sample, no download/import claims.
                mb=m.public_metadata('mb','/ws/2/release-group',{'artist':mid,'type':'album|ep|single','fmt':'json','limit':100,'offset':0})
                releases=[{'foreignAlbumId':r.get('id'),'albumType':r.get('primary-type'),'title':r.get('title'),'releaseDate':r.get('first-release-date')} for r in m.dicts(mb.get('release-groups'))]
            result={}
            for r in releases:
                if str(r.get('albumType','')).lower() not in m.REQUIRED:continue
                rid=str(r.get('foreignAlbumId') or r.get('id') or '')
                if rid:result[rid]={'title':plain(r.get('title'),200),'date':str(r.get('releaseDate') or '')[:10],'complete':m.album_complete(r)}
            with m.db() as c:
                prev=c.execute('SELECT body FROM v5_follow_state WHERE mid=?',(mid,)).fetchone()
                old=json.loads(prev[0]) if prev else {}
                followers=[r[0] for r in c.execute('SELECT s.name FROM v5_saved s JOIN users u ON u.name=s.name WHERE s.mid=? AND s.follow=1 AND u.enabled=1',(mid,))]
                subscribers=[r[0] for r in c.execute("SELECT s.name FROM jobs j JOIN subscriptions s ON j.id=s.job JOIN users u ON u.name=s.name WHERE j.mbid=? AND j.state='monitored' AND u.enabled=1",(mid,))]
                saved=c.execute('SELECT artist FROM v5_saved WHERE mid=? LIMIT 1',(mid,)).fetchone()
                name=plain((a or {}).get('artistName'),200) or (saved[0] if saved else 'Followed artist')
                for rid,r in result.items():
                    if prev and rid not in old:
                        for n in followers:notify(c,n,'new:'+mid+':'+rid,mid,name+' · New indexed release: '+r['title']+((' ('+r['date']+')') if r['date'] else ''))
                    if prev and r['complete'] and not old.get(rid,{}).get('complete'):
                        for n in set(followers if prev else [])|set(subscribers):notify(c,n,'complete:'+mid+':'+rid,mid,name+' · Available in Lidarr: '+r['title'])
                # A later requester should still receive a single availability notification, not a flood of old albums.
                if any(r['complete'] for r in result.values()):
                    for n in subscribers:notify(c,n,'available:'+mid,mid,name+' · At least one requested release has imported files.')
                c.execute('INSERT INTO v5_follow_state VALUES(?,?,?) ON CONFLICT(mid) DO UPDATE SET body=excluded.body,checked=excluded.checked',(mid,json.dumps(result),m.now()))
        except (m.ServiceError,KeyError):continue


def remember_popularity(rows):
    with m.db() as c:
        c.executemany('INSERT INTO v5_popularity VALUES(?,?,?,?) ON CONFLICT(mid,day) DO UPDATE SET name=excluded.name,listens=excluded.listens',[(a['mbid'],m.day_utc(),a['name'],a['listen_count']) for a in rows if isinstance(a.get('listen_count'),int)])
        c.execute('DELETE FROM v5_popularity WHERE day<?',((dt.date.fromisoformat(m.day_utc())-dt.timedelta(days=90)).isoformat(),))


@m.app.get('/api/v5/discovery')
def discovery(req:Request,mode:str='daily',q:str='',country:str='',decade:str='',popularity:str='any',availability:str='any',offset:int=0):
    u=m.who(req);m.rate(req,'v5discover',u['name'],20,60)
    if offset<0 or offset>900 or len(q)>80:m.err(400,'Invalid discovery query.')
    try:cat=m.dicts(m.catalog())
    except m.ServiceError:cat=[]
    if mode=='daily':
        rows=[a for a in cat if m.valid_mid(a.get('foreignArtistId'))]
        seed=hashlib.sha256((m.day_utc()+'|'+u['name']).encode()).hexdigest()
        chosen=random.Random(seed).choice(rows) if rows else None
        return {'artists':[m.artist_summary(chosen,chosen)] if chosen else [],'note':'Daily seeded recommendation from the local Lidarr catalog.'}
    if not m.v4_settings()['discovery'] or not settings()['musicbrainz']:m.err(403,'External discovery is disabled.')
    if mode=='emerging':
        data=m.public_metadata('lb','/1/stats/sitewide/artists',{'range':'month','count':100,'offset':0})
        rows=m.discovery_rows(m.dicts(data.get('payload',{}).get('artists')))
        remember_popularity(rows)
        previous=(dt.date.fromisoformat(m.day_utc())-dt.timedelta(days=7)).isoformat()
        out=[]
        with m.db() as c:
            for a in rows:
                r=c.execute('SELECT listens,day FROM v5_popularity WHERE mid=? AND day<=? ORDER BY day DESC LIMIT 1',(a['mbid'],previous)).fetchone()
                if r and isinstance(a.get('listen_count'),int) and a['listen_count']>r[0]:out.append(a|{'growth':a['listen_count']-r[0],'since':r[1]})
        return {'artists':sorted(out,key=lambda a:-a['growth'])[:24],'note':'Growth in rolling monthly ListenBrainz chart counts compared with a locally observed sample at least seven days old. Open this page periodically to build a baseline; not a real-time global chart.'}
    if mode not in ('filter','underground','genre'):m.err(400,'Unknown discovery mode.')
    if q and not re.fullmatch(r"[\w &/.,'\-]{1,80}",q):m.err(400,'Invalid genre.')
    terms=[]
    if q:terms.append('tag:"'+q+'"')
    if country:
        if not re.fullmatch('[A-Za-z]{2}',country):m.err(400,'Enter a two-letter country code.')
        terms.append('country:'+country.upper())
    if decade:
        if not re.fullmatch(r'(?:19|20)[0-9]0',decade):m.err(400,'Enter a decade, such as 1990.')
        terms.append('begin:['+decade+'-01-01 TO '+str(int(decade)+9)+'-12-31]')
    if not terms:m.err(400,'Enter a genre, country or formation decade.')
    d=m.public_metadata('mb','/ws/2/artist',{'query':' AND '.join(terms),'fmt':'json','limit':24,'offset':offset})
    original=m.dicts(d.get('artists'));rows=m.discovery_rows(original)
    ids=[r['mbid'] for r in rows]
    if ids:
        pop=m.public_metadata('lb','/1/popularity/artist',{}, {'artist_mbids':ids})
        counts={r.get('artist_mbid'):r.get('total_listen_count') for r in m.dicts(pop)}
        for r in rows:r['listen_count']=counts.get(r['mbid'])
    byid={m.valid_mid(a.get('id')):a for a in original}
    for r in rows:
        a=byid.get(r['mbid'],{});r['country']=a.get('country');r['begin']=(a.get('life-span') or {}).get('begin')
    if availability=='missing':rows=[a for a in rows if a.get('availability_known') and not a.get('in_lidarr')]
    if availability=='library':rows=[a for a in rows if a.get('in_lidarr')]
    if popularity=='underground' or mode=='underground':rows=sorted((a for a in rows if isinstance(a.get('listen_count'),int) and a['listen_count']>0),key=lambda a:a['listen_count'])[:12]
    elif popularity=='popular':rows=sorted((a for a in rows if isinstance(a.get('listen_count'),int)),key=lambda a:-a['listen_count'])
    if rows:
        with m.db() as c:c.execute('INSERT OR IGNORE INTO v4_discovery_days VALUES(?,?)',(u['name'],m.day_utc()))
    return {'artists':rows,'next_offset':offset+24 if len(original)==24 and offset<876 else None,'note':'MusicBrainz matches filtered by metadata. Popularity ranks known ListenBrainz counts within this page only; lesser-known means lower positive counts here, not a universal underground classification.'}


@m.app.get('/api/v5/genre')
def genre(req:Request,q:str):
    u=m.who(req);m.rate(req,'v5genre',u['name'],20,60);q=q.strip()
    if not re.fullmatch(r"[\w &/.,'\-]{1,80}",q):m.err(400,'Invalid genre.')
    rows=m.dicts(m.catalog());matching=[a for a in rows if q.casefold() in [str(g).casefold() for g in a.get('genres') or []]]
    related={}
    for a in matching:
        for g in a.get('genres') or []:
            if str(g).casefold()!=q.casefold():related[g]=related.get(g,0)+1
    description='';source=''
    if settings()['wikimedia']:
        try:
            w=m.public_metadata('wiki','/w/api.php',{'action':'query','titles':q+' music','redirects':1,'prop':'extracts','exintro':1,'explaintext':1,'format':'json'})
            p=next(iter(w.get('query',{}).get('pages',{}).values()),{})
            if p.get('extract'):description=plain(p['extract'],1200);source='https://en.wikipedia.org/wiki/'+quote(p['title'].replace(' ','_'),safe='')
        except m.ServiceError:pass
    return {'genre':q,'description':description,'source':source,'related':sorted(related,key=lambda g:-related[g])[:15],'library_artists':len(matching),'library_tracks':sum(m.integer((a.get('statistics') or {}).get('trackFileCount')) for a in matching),'artists':[m.artist_summary(a,a) for a in matching[:12]],'note':'Related genres are co-occurring Lidarr tags. Track counts are Lidarr file counts, not listening totals.'}

# XP is computed from recorded activity, not arbitrary client-submitted scores.
EXTRA_BADGES=[
    ('Bookmark collector','bookmarks',10,'common'),('Archive keeper','bookmarks',50,'rare'),
    ('Release watcher','follows',5,'uncommon'),('Scene monitor','follows',20,'rare'),
    ('Community curator','shared',5,'uncommon'),('Signal booster','votes',5,'common'),
    ('Local club member','clubs',1,'common'),('Scene connector','clubs',3,'rare'),
    ('Century of discovery','discovery_days',100,'epic'),('Year of exploration','discovery_days',365,'legendary'),
    ('Discography collector','requests',200,'epic'),('Library legend','monitored',200,'legendary'),
    ('Genre atlas','genre_count',15,'epic'),('Sound atlas','genre_count',20,'legendary'),
    ('Thirty day signal','discovery_streak',30,'epic'),('One hundred days','discovery_streak',100,'legendary')]
TITLES=[(1,'Listener'),(5,'Crate Digger'),(10,'Genre Explorer'),(20,'Underground Explorer'),(35,'Signal Hunter'),(50,'Station Master'),(75,'Library Legend')]


def period_stats(c,name,start,end):
    start_ts=int(dt.datetime.combine(start,dt.time(),dt.timezone.utc).timestamp())
    end_ts=int(dt.datetime.combine(end,dt.time(),dt.timezone.utc).timestamp())
    requests=c.execute('SELECT COUNT(*) FROM subscriptions WHERE name=? AND created>=? AND created<?',(name,start_ts,end_ts)).fetchone()[0]
    days=c.execute('SELECT COUNT(*) FROM v4_discovery_days WHERE name=? AND day>=? AND day<?',(name,str(start),str(end))).fetchone()[0]
    samples=[(r[0],json.loads(r[1])) for r in c.execute('SELECT day,body FROM v4_listening_daily WHERE name=? AND day>=? AND day<? ORDER BY day',(name,str(start),str(end)))]
    plays=0;intervals=0
    for (old_day,old),(new_day,new) in zip(samples,samples[1:]):
        prev=old.get('play_counts',{});cur=new.get('play_counts',{});common=set(prev)&set(cur)
        if common:
            intervals+=1
            # Limit XP from unusually high jumps or long gaps; display observed counts separately.
            plays+=sum(max(0,cur[k]-prev[k]) for k in common)
    return {'requests':requests,'discovery_days':days,'observed_plays':plays if intervals else None,
            'score':requests*20+days*10+min(plays,100*max(1,(end-start).days))}


def user_xp(c,name):
    r=m.request_metrics(c,name);l=m.listening_metrics(c,name)
    total=period_stats(c,name,dt.date(1970,1,1),dt.date.fromisoformat(m.day_utc())+dt.timedelta(days=1))
    samples=[json.loads(x[0]) for x in c.execute('SELECT body FROM v4_listening_daily WHERE name=? ORDER BY day',(name,))]
    sampled_xp=0
    for old,new in zip(samples,samples[1:]):
        a=old.get('play_counts',{});b=new.get('play_counts',{})
        sampled_xp+=min(100,sum(max(0,b[k]-a[k]) for k in set(a)&set(b)))
    xp=total['requests']*20+r['monitored']*30+total['discovery_days']*10+sampled_xp
    level=1+xp//100
    metrics=r|l|{'genre_count':len(l['genres'])}
    metrics.update(dict(zip(('bookmarks','follows','shared'),c.execute('SELECT COALESCE(SUM(bookmark),0),COALESCE(SUM(follow),0),COALESCE(SUM(shared),0) FROM v5_saved WHERE name=?',(name,)).fetchone())))
    metrics['votes']=c.execute('SELECT COUNT(*) FROM v5_votes WHERE name=?',(name,)).fetchone()[0]
    metrics['clubs']=c.execute('SELECT COUNT(*) FROM v5_club_members WHERE name=?',(name,)).fetchone()[0]
    earned_titles=[t for n,t in TITLES if level>=n]
    return xp,level,metrics,earned_titles


@m.app.get('/api/v5/xp')
def xp(req:Request):
    u=m.who(req);name=u['name'];p=prefs(name)
    with m.db() as c:
        value,level,metrics,titles=user_xp(c,name)
        c.executemany('INSERT OR IGNORE INTO v5_awards VALUES(?,?,?)',[(name,b,m.now()) for b,k,target,rarity in EXTRA_BADGES if metrics[k]>=target])
        earned=dict(c.execute('SELECT badge,earned FROM v5_awards WHERE name=?',(name,)))
        old_badges=c.execute('SELECT COUNT(*) FROM v4_badges WHERE name=?',(name,)).fetchone()[0]
    return {'xp':value,'level':level,'next_xp':level*100,'titles':titles,'title':p['title'] if p['title'] in titles else titles[-1],
            'earned':old_badges+len(earned),'badges':[{'name':b,'metric':k,'target':t,'progress':metrics[k],'rarity':rarity,'earned':b in earned} for b,k,t,rarity in EXTRA_BADGES],
            'note':'20 XP per requested artist, 30 per currently monitored request, 10 per discovery day, up to 100 observed listening XP per snapshot interval. XP can decrease if listening data is deleted or monitoring changes. Rarity is a fixed tier.'}


def periods(today):
    month=today.replace(day=1);quarter=today.replace(month=((today.month-1)//3)*3+1,day=1)
    def advance(d,n):
        x=d.year*12+d.month-1+n;return dt.date(x//12,x%12+1,1)
    return [('monthly',month,advance(month,1)),('quarterly',quarter,advance(quarter,3))]


def season_rows(c,start,end):
    names=[r[0] for r in c.execute('SELECT u.name FROM users u JOIN v4_competition p ON u.name=p.name WHERE u.enabled=1 AND p.enabled=1 ORDER BY u.name LIMIT 200')]
    rows=[{'name':name,**period_stats(c,name,start,end)} for name in names]
    return sorted(rows,key=lambda x:(-x['score'],x['name'].casefold()))


def archive_seasons(today):
    with m.db() as c:
        for kind,start,_ in periods(today):
            # Record the immediately preceding ended period on first observation; do not fabricate older winners.
            prev=periods(start-dt.timedelta(days=1))[0 if kind=='monthly' else 1][1]
            key=kind+':'+str(prev)
            if c.execute('SELECT 1 FROM v5_seasons WHERE period=?',(key,)).fetchone():continue
            rows=season_rows(c,prev,start)
            c.execute('INSERT INTO v5_seasons VALUES(?,?)',(key,json.dumps({'kind':kind,'start':str(prev),'end':str(start),'winners':[r for r in rows if r['score']>0][:3]})))


@m.app.get('/api/v5/seasons')
def seasons(req:Request):
    u=m.who(req);today=dt.date.fromisoformat(m.day_utc())
    archive_seasons(today)
    with m.db() as c:
        current=[{'kind':k,'start':str(start),'end':str(end),'participants':season_rows(c,start,end)} for k,start,end in periods(today)]
        permitted={r[0] for r in c.execute('SELECT u.name FROM users u JOIN v4_competition p ON p.name=u.name WHERE u.enabled=1 AND p.enabled=1')}
        history=[]
        for (raw,) in c.execute('SELECT body FROM v5_seasons ORDER BY period DESC LIMIT 24'):
            d=json.loads(raw);d['winners']=[r for r in d['winners'] if r['name'] in permitted];history.append(d)
    return {'current':current,'history':history,'note':'UTC seasons. Only opted-in members are visible. Scores reflect recorded requests, discovery days and comparable album-count snapshots; no exact listening history.'}


@m.app.get('/api/v5/showcases')
def showcases(req:Request):
    m.who(req);out=[]
    with m.db() as c:
        users=c.execute("SELECT u.name,COALESCE(p.body,'{}') FROM users u LEFT JOIN v5_preferences p ON p.name=u.name WHERE u.enabled=1 LIMIT 200").fetchall()
        for name,raw in users:
            p=PREF|json.loads(raw)
            if not p['showcase']:continue
            value,level,metrics,titles=user_xp(c,name)
            favorite=c.execute('SELECT artist,mid FROM v5_saved WHERE name=? AND mid=? AND bookmark=1',(name,p['favorite'])).fetchone()
            out.append({'name':name,'level':level,'title':p['title'] if p['title'] in titles else titles[-1],'xp':value,
                        'favorite':{'name':favorite[0],'mbid':favorite[1]} if favorite else None,
                        'genres':list(metrics['genres'])[:8] if p['share_taste'] else [],'share_taste':p['share_taste'],
                        'badges':[r[0] for r in c.execute('SELECT badge FROM v4_badges WHERE name=? UNION SELECT badge FROM v5_awards WHERE name=? ORDER BY badge LIMIT 60',(name,name))]})
    return {'profiles':out}


@m.app.get('/api/v5/compatibility')
def compatibility(req:Request):
    u=m.who(req);p=prefs(u['name'])
    if not (p['showcase'] and p['share_taste']):return {'matches':[],'note':'Enable your showcase and taste sharing to compare with other opt-in users.'}
    with m.db() as c:
        mine={g.casefold() for g in m.listening_metrics(c,u['name'])['genres']};rows=[]
        for name,raw in c.execute('SELECT u.name,p.body FROM users u JOIN v5_preferences p ON u.name=p.name WHERE u.enabled=1 AND u.name!=? LIMIT 200',(u['name'],)):
            a=json.loads(raw)
            if not (a.get('showcase') and a.get('share_taste')):continue
            their={g.casefold() for g in m.listening_metrics(c,name)['genres']}
            if mine and their:rows.append({'name':name,'overlap':round(100*len(mine&their)/len(mine|their)),'shared':sorted(mine&their)})
    return {'matches':sorted(rows,key=lambda r:-r['overlap']),'note':'Genre-set overlap from users’ latest frequent-album samples; not a personality or full listening-history comparison.'}


@m.app.get('/api/v5/clubs')
def clubs(req:Request):
    u=m.who(req)
    with m.db() as c:
        rows=[dict(r) for r in c.execute("""SELECT c.id,c.name,c.description,c.owner,COUNT(cm.name) AS members,
              EXISTS(SELECT 1 FROM v5_club_members x WHERE x.club=c.id AND x.name=?) AS joined
              FROM v5_clubs c LEFT JOIN v5_club_members cm ON c.id=cm.club GROUP BY c.id ORDER BY c.name LIMIT 100""",(u['name'],))]
        for r in rows:
            r['can_manage']=u['admin'] or r['owner']==u['name']
            r['artists']=[dict(x) for x in c.execute('SELECT mid AS mbid,artist AS name FROM v5_club_artists WHERE club=? ORDER BY artist LIMIT 30',(r['id'],))]
    return {'clubs':rows}


@m.app.post('/api/v5/clubs')
def create_club(body:dict,req:Request):
    u=m.who(req);m.rate(req,'v5club',u['name'],5,60)
    name=plain(body.get('name'),60);desc=plain(body.get('description'),240)
    if len(name)<3:m.err(400,'Enter a club name of at least three characters.')
    with m.db() as c:
        c.execute('BEGIN IMMEDIATE')
        if c.execute('SELECT COUNT(*) FROM v5_clubs').fetchone()[0]>=100 or c.execute('SELECT COUNT(*) FROM v5_clubs WHERE owner=?',(u['name'],)).fetchone()[0]>=5:m.err(400,'Club limit reached.')
        try:cid=c.execute('INSERT INTO v5_clubs(name,description,owner,created) VALUES(?,?,?,?)',(name,desc,u['name'],m.now())).lastrowid
        except sqlite3.IntegrityError:m.err(409,'Club name already exists.')
        c.execute('INSERT INTO v5_club_members VALUES(?,?)',(cid,u['name']))
    return {'id':cid}


@m.app.post('/api/v5/clubs/{cid}')
def club_action(cid:int,body:dict,req:Request):
    u=m.who(req);action=body.get('action');m.rate(req,'v5clubaction',u['name'],30,60)
    with m.db() as c:
        club=c.execute('SELECT * FROM v5_clubs WHERE id=?',(cid,)).fetchone()
        if not club:m.err(404,'Club not found.')
        joined=c.execute('SELECT 1 FROM v5_club_members WHERE club=? AND name=?',(cid,u['name'])).fetchone()
        manage=u['admin'] or club['owner']==u['name']
        if action=='join':c.execute('INSERT OR IGNORE INTO v5_club_members VALUES(?,?)',(cid,u['name']))
        elif action=='leave':c.execute('DELETE FROM v5_club_members WHERE club=? AND name=?',(cid,u['name']))
        elif action=='delete' and manage:c.execute('DELETE FROM v5_clubs WHERE id=?',(cid,))
        elif action=='remove' and manage:c.execute('DELETE FROM v5_club_artists WHERE club=? AND mid=?',(cid,m.mbid(body.get('mbid'))))
        elif action=='recommend' and joined:
            mid=m.mbid(body.get('mbid'))
            if c.execute('SELECT COUNT(*) FROM v5_club_artists WHERE club=?',(cid,)).fetchone()[0]>=30:m.err(400,'Club recommendation limit reached.')
            a=m.find_artist(m.config(),mid) or m.lookup(m.config(),mid)
            added=c.execute('INSERT OR IGNORE INTO v5_club_artists VALUES(?,?,?)',(cid,mid,plain(a['artistName'],200))).rowcount
            if added:
                for (name,) in c.execute('SELECT name FROM v5_club_members WHERE club=? AND name<>?',(cid,u['name'])).fetchall():
                    notify(c,name,'club:'+str(cid)+':'+mid,mid,club['name']+' · New artist recommendation: '+plain(a['artistName'],200))
        else:m.err(403,'Club action not permitted.')
    return {'saved':True}


def snapshot_library():
    artists=m.dicts(m.catalog());stats=[a.get('statistics') or {} for a in artists]
    total={k:sum(m.integer(s.get(k)) for s in stats) if all(isinstance(s.get(k),int) for s in stats) else None for k in ['sizeOnDisk','trackFileCount','albumCount']}
    total['artists']=len(artists)
    with m.db() as c:
        c.execute('INSERT INTO v4_library_daily VALUES(?,?) ON CONFLICT(day) DO UPDATE SET body=excluded.body',(m.day_utc(),json.dumps(total)))
    return total


@m.app.get('/api/v5/milestones')
def milestones(req:Request):
    m.who(req)
    with m.db() as c:
        row=c.execute('SELECT body FROM v4_library_daily ORDER BY day DESC LIMIT 1').fetchone()
    d=json.loads(row[0]) if row else {}
    return {'milestones':[{'metric':k,'target':target,'current':d.get(k),'earned':d.get(k) is not None and d[k]>=target}
                          for k,targets in [('artists',[100,250,500,1000]),('albumCount',[500,1000,2500,5000]),('trackFileCount',[1000,10000,25000,50000,100000])] for target in targets],
            'note':'Lidarr indexed album/artist counts and imported track file counts. Updated by daily snapshots.'}


def make_backup():
    folder=m.DATA/'backups';folder.mkdir(exist_ok=True)
    path=folder/('requestarr-'+m.day_utc()+'.sqlite3')
    import tempfile
    with tempfile.NamedTemporaryFile(dir=folder,delete=False) as f:temp=Path(f.name)
    try:
        with m.db() as source:
            with sqlite3.connect(temp) as dest:source.backup(dest)
        temp.chmod(0o600);temp.replace(path)
    finally:temp.unlink(missing_ok=True)
    for f in sorted(folder.glob('requestarr-*.sqlite3'),reverse=True)[14:]:f.unlink()
    return path.name


@m.app.post('/api/v5/backup')
def backup(req:Request):
    u=m.who(req,True);m.rate(req,'v5backup',u['name'],3,60)
    return {'file':make_backup()}


def maintenance(stop):
    # Independent of the existing request worker. Defer startup work so requests can start first.
    if stop.wait(15):return
    last_poll=0;last_daily=''
    while not stop.is_set():
        try:
            if m.config():
                with m.db() as c:job=c.execute('SELECT mid FROM v5_metadata_queue ORDER BY created LIMIT 1').fetchone()
                if job:
                    try:enrich(job[0])
                    except Exception:
                        LOG.exception('Artist enrichment failed')
                        with m.db() as c:
                            c.execute('DELETE FROM v5_metadata_queue WHERE mid=?',(job[0],))
                            c.execute('INSERT INTO v5_metadata VALUES(?,?,?) ON CONFLICT(mid) DO UPDATE SET expires=excluded.expires',(job[0],'{}',m.now()+1800))
                if time.monotonic()-last_poll>=300:
                    last_poll=time.monotonic()
                    try:follow_poll()
                    except m.ServiceError:pass
                if last_daily!=m.day_utc():
                    last_daily=m.day_utc()
                    try:snapshot_library()
                    except m.ServiceError:pass
                    archive_seasons(dt.date.fromisoformat(last_daily))
                    if settings()['backups']:make_backup()
                    folder=m.DATA/'v5-images'
                    # Keep the image cache bounded; source metadata remains intact.
                    files=sorted((p for p in folder.glob('*') if p.is_file()),key=lambda p:p.stat().st_mtime,reverse=True)
                    size=0
                    for i,f in enumerate(files):
                        size+=f.stat().st_size
                        if i>=2500 or size>512*1024*1024 or m.now()-f.stat().st_mtime>45*86400:f.unlink(missing_ok=True)
        except Exception:LOG.exception('V0.5 maintenance loop failed')
        stop.wait(2 if job else 8) if 'job' in locals() else stop.wait(8)

@m.app.get('/api/v5/activity')
def live_activity(req:Request):
    u=m.who(req,True);m.rate(req,'v5activity',u['name'],20,60)
    out={}
    try:
        q=m.lid(m.config(),'queue',params={'page':1,'pageSize':100})
        out['lidarr_queue']=q.get('totalRecords')
        out['import_statuses']={}
        for r in m.dicts(q.get('records')):
            state=plain(r.get('trackedDownloadStatus') or r.get('status') or 'Unknown',80)
            out['import_statuses'][state]=out['import_statuses'].get(state,0)+1
    except (m.ServiceError,AttributeError):out['lidarr_queue']=None
    try:out['soularr_failed']=m.soul(m.config()).get('failed_imports')
    except m.ServiceError:out['soularr_failed']=None
    try:
        d=m.transfers(req);rows=d.get('rows',[])
        out['slskd_retained']=d.get('total',0) if d.get('configured') else None
        out['slskd_states']={}
        for r in rows:out['slskd_states'][r['state']]=out['slskd_states'].get(r['state'],0)+1
    except m.ServiceError:out['slskd_retained']=None
    with m.db() as c:out['requests']={r[0]:r[1] for r in c.execute('SELECT state,COUNT(*) FROM jobs GROUP BY state')}
    return out|{'note':'Independent live pipeline counts. Soularr does not provide a reliable shared request ID, so transfers are not falsely matched to individual artist requests.'}

# V0.6.1: artist-associated release cover is not an artist portrait. Use exact release-group identity.
ART_MISSES={}
ART_LOCK=threading.Lock()
def caa_bytes(url):
    from urllib.parse import urljoin
    with requests.Session() as session:
        session.trust_env=False
        for _ in range(5):
            p=urlsplit(url);host=p.hostname or ''
            if p.scheme not in ('http','https') or p.username or p.password or p.port not in (None,443) or not (host=='coverartarchive.org' or host=='archive.org' or host.endswith('.archive.org')):return None
            url=p._replace(scheme='https').geturl()
            with session.get(url,headers={'User-Agent':USER_AGENT},timeout=(4,7),allow_redirects=False,stream=True) as r:
                if r.status_code in (301,302,303,307,308):
                    if not r.headers.get('Location'):return None
                    url=urljoin(url,r.headers['Location']);continue
                if r.status_code!=200:return None
                raw=bytearray()
                for part in r.iter_content(32768):
                    raw.extend(part)
                    if len(raw)>4*1024*1024:return None
                raw=bytes(raw)
                typ='image/jpeg' if raw.startswith(b'\xff\xd8\xff') else 'image/png' if raw.startswith(b'\x89PNG\r\n\x1a\n') else 'image/webp' if raw[:4]==b'RIFF' and raw[8:12]==b'WEBP' else None
                return (raw,typ) if typ else None
    return None

@m.app.get('/api/v061/album-art/{mid}')
def album_art(mid:str,req:Request):
    u=m.who(req);mid=m.mbid(mid);d,_=cached(mid)
    if not settings()['cover_art'] or not settings()['musicbrainz'] or prefs(u['name'])['images']=='abstract' or d.get('photo_overridden'):m.err(404,'Artwork unavailable.')
    folder=m.DATA/'v5-images';folder.mkdir(exist_ok=True)
    key='caa-artist-'+mid
    for ext,typ in [('jpg','image/jpeg'),('png','image/png'),('webp','image/webp')]:
        f=folder/(key+'.'+ext)
        if f.is_file() and m.now()-f.stat().st_mtime<30*86400:return FileResponse(f,media_type=typ)
    with ART_LOCK:
        if ART_MISSES.get(mid,0)>m.now():m.err(404,'No release cover found recently.')
    m.rate(req,'v061albumart',u['name'],35,60)
    try:
        data=m.public_metadata('mb','/ws/2/release-group',{'artist':mid,'fmt':'json','limit':8,'type':'album|ep|single'})
        groups=m.dicts(data.get('release-groups'))
        groups=sorted(groups,key=lambda x:0 if x.get('primary-type')=='Album' else 1)
        for group in groups[:3]:
            rid=m.valid_mid(group.get('id'))
            if not rid:continue
            result=caa_bytes('https://coverartarchive.org/release-group/'+rid+'/front-250')
            if result:
                raw,typ=result;ext={'image/jpeg':'jpg','image/png':'png','image/webp':'webp'}[typ]
                import tempfile
                with tempfile.NamedTemporaryFile(dir=folder,delete=False) as temp:temp.write(raw);tmp=Path(temp.name)
                dest=folder/(key+'.'+ext);tmp.replace(dest)
                return FileResponse(dest,media_type=typ)
    except (m.ServiceError,requests.RequestException,OSError,ValueError):pass
    with ART_LOCK:
        ART_MISSES[mid]=m.now()+3600
        while len(ART_MISSES)>2000:ART_MISSES.pop(next(iter(ART_MISSES)))
    m.err(404,'No release cover found.')
