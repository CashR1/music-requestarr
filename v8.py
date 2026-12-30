"""V0.8 library intelligence. Folder operations never recursively delete."""
import datetime as dt
import hashlib
import json
import logging
import os
import re
import shutil
import threading
import time
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

from fastapi import Request
import app as m
import v6 as v
import v7 as t
import v78
import v5

LOG = logging.getLogger('music-requestarr.v8')
SCHEMA = """
CREATE TABLE IF NOT EXISTS v8_folders(path TEXT PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS v8_daily(day TEXT PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS v8_changes(id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER NOT NULL, path TEXT NOT NULL, kind TEXT NOT NULL, body TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS v8_changes_path ON v8_changes(path,ts);
CREATE TABLE IF NOT EXISTS v8_listening(name TEXT NOT NULL REFERENCES users(name), day TEXT NOT NULL, body TEXT NOT NULL, PRIMARY KEY(name,day));
CREATE TABLE IF NOT EXISTS v8_discovery(name TEXT NOT NULL REFERENCES users(name), mid TEXT NOT NULL, body TEXT NOT NULL, PRIMARY KEY(name,mid));
"""
ALBUM_KEYS = {'musicbrainzalbumid','musicbrainzreleaseid','albumid','releaseid','discogsalbumid','discogsreleaseid'}
GROUP_KEYS = {'musicbrainzreleasegroupid','releasegroupid','discogsmasterid'}
SIDE_EXT = {'.jpg', '.jpeg', '.png', '.webp'}
SIDE_NAMES = {'cover','folder','front','album','artwork'}

def release_keys(info):
    return [str(k) for k in info.get('singles_identity', {}).get('release_values', {}) if v78.norm(k) in ALBUM_KEYS|GROUP_KEYS]

def release_conflicts(found, conf, uncertain=lambda p:False):
    """One coherent first-level release folder, including nested disc folders.
    Never infer an album identity from similarly named folders."""
    if not conf['split_albums'] and not conf['remove_album_ids']: return []
    groups=defaultdict(list)
    for rel,info in found.items():
        p=Path(rel)
        if len(p.parts)>=3 and p.parts[1].casefold()!='singles':
            groups['/'.join(p.parts[:2])].append((rel,info))
    out=[]
    for scope,rows in groups.items():
        if any(uncertain(rel) or info.get('error') or Path(rel).suffix.lower() not in v.REPAIRABLE for rel,info in rows):continue
        albums={tuple(info.get('values',{}).get('album',[])) for _,info in rows}
        # Different album names in the same folder are ambiguous and are never auto-stripped.
        if len(albums)!=1:continue
        album=next(iter(albums))
        if len(album)!=1 or not album[0].strip() or album[0].casefold()=='singles':continue
        families=(
            {'musicbrainzalbumid','musicbrainzreleaseid'}, {'albumid','releaseid'},
            {'discogsalbumid','discogsreleaseid'}, {'musicbrainzreleasegroupid'},
            {'releasegroupid'}, {'discogsmasterid'},
        )
        conflicting=False
        for family in families:
            ids=[]
            for _,info in rows:
                values=info.get('singles_identity',{}).get('release_values',{})
                ids.append(tuple(sorted({str(x).strip().casefold() for k,vals in values.items() if v78.norm(k) in family for x in vals if str(x).strip()})))
            if len(set(ids))>1 or any(len(x)>1 for x in ids):
                conflicting=True
                break
        if not (conf['remove_album_ids'] or conf['split_albums'] and conflicting):continue
        for rel,info in rows:
            keys=release_keys(info)
            if not keys:continue
            out.append(t.issue('split albums',rel,info,'Conflicting release IDs in '+scope if conflicting else 'Remove existing album IDs by administrator policy',remove=keys,suggested={},split_album=True,release_scope=scope,release_conflict=conflicting))
    return out

def folder_stamp(p):
    st=p.stat(follow_symlinks=False)
    return [str(st.st_dev), str(st.st_ino), str(st.st_mtime_ns)]

def folder_info(p, root, moved, conf):
    rel=p.relative_to(root).as_posix();parts=Path(rel).parts
    if len(parts)!=2 or parts[1].casefold()=='singles' or any(x.startswith('.') for x in parts) or p.is_symlink():return None
    entries=list(p.iterdir())
    if not entries: return {'path':rel,'signature':folder_stamp(p),'sidecars':[],'safe':True}
    # Sidecar cleanup only after a recorded successful Singles move. Unknown files,
    # embedded subdirectories, symlinks and external hardlinks always block cleanup.
    if not conf['cleanup_sidecars'] or rel not in moved:return None
    if all(x.is_file() and not x.is_symlink() and x.suffix.lower() in SIDE_EXT and x.stem.casefold() in SIDE_NAMES and x.stat().st_nlink==1 and x.stat().st_size<=15*1024*1024 for x in entries):
        return {'path':rel,'signature':folder_stamp(p),'sidecars':[x.name for x in entries],'safe':True}
    return None

def moved_folders(c):
    return {str(Path(r[0]).parent) for r in c.execute("SELECT json_extract(body,'$.path') FROM v7_repairs WHERE json_extract(body,'$.status')='complete' AND json_extract(body,'$.move')=1") if r[0]}

def scan_folders(root, candidates, conf):
    if not conf['empty_folders']:
        with m.db() as c:c.execute('DELETE FROM v8_folders')
        return []
    with m.db() as c:moved=moved_folders(c)
    rows=[]
    for p in candidates:
        try:
            info=folder_info(p,root,moved,conf)
            if info:rows.append(info)
        except OSError:continue
    with m.db() as c:
        c.execute('DELETE FROM v8_folders')
        c.executemany('INSERT INTO v8_folders VALUES(?,?)',[(r['path'],json.dumps(r)) for r in rows])
    return rows

def import_idle(conf):
    if not v.write_enabled():m.err(409,'Read-only music library.')
    if not conf['protect_imports']:return
    try:q=m.v76.import_queue(False)
    except Exception:m.err(409,'Cannot verify Lidarr queue.')
    if not isinstance(q,dict) or q.get('totalRecords')!=0:m.err(409,'Lidarr queue is active or unavailable.')
    with m.db() as c:
        if c.execute("SELECT 1 FROM jobs WHERE state IN ('queued','submitting','refreshing')").fetchone():m.err(409,'Request is currently importing.')

def cleanup_one(row,actor,immediate=False):
    conf=t.settings()
    if not conf['empty_folders']:m.err(409,'Empty folder cleanup is disabled.')
    root=v.music_root()
    if not root:m.err(409,'Music library not mounted.')
    rel=row.get('path')
    if not isinstance(rel,str) or len(Path(rel).parts)!=2 or Path(rel).parts[1].casefold()=='singles':m.err(400,'Only release folders can be removed.')
    p=t.folder_path(rel)
    import_idle(conf)
    with m.db() as c:moved=moved_folders(c)
    current=folder_info(p,root,moved,conf)
    if current is None or current['signature']!=row.get('signature') or sorted(current['sidecars'])!=sorted(row.get('sidecars',[])):m.err(409,'Folder changed or is not safe to remove.')
    if not immediate and time.time()-p.stat().st_mtime<conf['settle_minutes']*60:m.err(409,'Folder has not settled.')
    archived=[]
    identity=current['signature'][:2]
    # Preserve approved artwork as ordinary files, independently of audio backup mode.
    # Copy + verify + exclusive publication before unlinking any original.
    for name in current['sidecars']:
        import_idle(conf)
        if t.folder_path(rel)!=p or folder_stamp(p)[:2]!=identity:m.err(409,'Release folder changed.')
        src=p/name
        if src.is_symlink() or not src.is_file() or src.stat().st_nlink!=1:m.err(409,'Sidecar changed.')
        stamp=folder_stamp(src);digest=t.digest_file(src)
        dest_dir=m.DATA/'v8-sidecars'/hashlib.sha256(rel.encode()).hexdigest()[:24]
        dest_dir.mkdir(parents=True,exist_ok=True)
        target=dest_dir/(digest[:16]+'-'+name)
        if not target.exists():
            fd,tmp=tempfile.mkstemp(prefix='.archive-',dir=dest_dir)
            try:
                with os.fdopen(fd,'wb') as out,src.open('rb') as inp:
                    shutil.copyfileobj(inp,out);out.flush();os.fsync(out.fileno())
                if t.digest_file(Path(tmp))!=digest:m.err(409,'Sidecar copy verification failed.')
                try:os.link(tmp,target)
                except FileExistsError:pass
            finally:Path(tmp).unlink(missing_ok=True)
        if t.digest_file(target)!=digest or folder_stamp(src)!=stamp or t.digest_file(src)!=digest:m.err(409,'Sidecar verification failed. Original retained.')
        if t.folder_path(rel)!=p or folder_stamp(p)[:2]!=identity or folder_stamp(src)!=stamp:m.err(409,'Source changed before cleanup.')
        src.unlink();archived.append(str(target.relative_to(m.DATA)))
    import_idle(conf)
    # rmdir fails if a new file arrives. No rmtree, glob deletion, or audio unlink.
    if t.folder_path(rel)!=p or folder_stamp(p)[:2]!=identity:m.err(409,'Release folder changed before cleanup.')
    p.rmdir()
    record={'path':rel,'actor':actor,'archived':archived,'message':'Empty release folder removed','status':'complete'}
    with m.db() as c:
        c.execute('DELETE FROM v8_folders WHERE path=?',(rel,))
        c.execute('INSERT INTO v8_changes(ts,path,kind,body) VALUES(?,?,?,?)',(m.now(),rel,'folder removed',json.dumps(record)))
    m.v74.events([('folder cleanup',rel,record)])
    return record

def after_move(source,actor):
    conf=t.settings()
    if not (conf['empty_folders'] and conf['auto_empty_folders']):return
    try:
        root=v.music_root();p=t.folder_path(str(Path(source).parent))
        row=folder_info(p,root,{str(Path(source).parent)},conf)
        if row:cleanup_one(row,actor,immediate=True)
    except Exception as e:
        m.v74.events([('folder cleanup',str(Path(source).parent),{'message':'Cleanup deferred: '+str(getattr(e,'detail',e))[:180]})])

def cleanup_job(job):
    rows=job['body']['items'];done=[];errors=[]
    for i,row in enumerate(rows):
        if t.SCAN_CANCEL.is_set():break
        try:done.append(cleanup_one(row,job['actor']))
        except Exception as e:errors.append({'path':row['path'],'error':str(getattr(e,'detail',e))[:200]})
        if i%10==0 or i==len(rows)-1:
            job['progress']={'done':i+1,'total':len(rows),'succeeded':len(done),'failed':len(errors)}
            t.put('v7_jobs',job['id'],job)
        if errors and any(x in errors[-1]['error'] for x in ('Lidarr queue','Request is currently importing','Read-only')):break
    return {'status':'cancelled' if t.SCAN_CANCEL.is_set() else 'partial' if done and errors else 'failed' if errors else 'complete','results':done[:100],'errors':errors[:100],'finished':m.now(),'progress':{'done':len(done)+len(errors),'total':len(rows),'succeeded':len(done),'failed':len(errors)}}

@m.app.get('/api/v8/folders')
def folders(req:Request,q:str='',offset:int=0):
    m.who(req,True)
    with m.db() as c:
        clause=" WHERE instr(lower(path),?)>0";args=(q.casefold()[:200],)
        total=c.execute('SELECT COUNT(*) FROM v8_folders'+clause,args).fetchone()[0]
        rows=[json.loads(x[0]) for x in c.execute('SELECT body FROM v8_folders'+clause+' ORDER BY path LIMIT 100 OFFSET ?',(*args,max(0,offset)))]
    return {'total':total,'rows':rows,'enabled':t.settings()['empty_folders'],'write_enabled':v.write_enabled()}

@m.app.post('/api/v8/folders/clean')
def clean_folders(body:dict,req:Request):
    u=m.who(req,True)
    if not v.write_enabled():m.err(409,'Music writes disabled.')
    if not t.settings()['empty_folders']:m.err(409,'Empty folder cleanup disabled.')
    paths=body.get('paths',[]);q=body.get('q','')
    if not isinstance(q,str) or len(q)>200 or not isinstance(paths,list) or len(paths)>10000 or not all(isinstance(x,str) for x in paths):m.err(400,'Invalid folder selection.')
    wanted=set(paths)
    with m.db() as c:rows=[json.loads(r[0]) for r in c.execute('SELECT body FROM v8_folders WHERE instr(lower(path),?)>0 ORDER BY path',(q.casefold(),))]
    if body.get('all') is not True:rows=[r for r in rows if r['path'] in wanted]
    if not rows:m.err(409,'No matching folders. Run a preview scan.')
    if len(rows)>10000:m.err(409,'Narrow the filter to 10,000 folders or fewer.')
    return t.job_enqueue('folder cleanup',u['name'],{'items':rows})

def record_scan(found,old,stats):
    if stats.get('error_count') or not stats.get('index_saved'):return
    genres=Counter()
    artists=set();albums=set();size=0
    for path,info in found.items():
        parts=Path(path).parts
        if not parts:continue
        artists.add(parts[0]);albums.add('/'.join(parts[:2]));size+=info.get('size',0)
        gs=info.get('values',{}).get('genre',[])
        genres[gs[0] if len(gs)==1 and gs[0] else 'Multiple genres' if gs else 'No genre']+=1
    day=m.day_utc()
    with m.db() as c:
        previous=c.execute('SELECT day,body FROM v8_daily ORDER BY day DESC LIMIT 1').fetchone()
        previous_ts=json.loads(previous[1]).get('captured',0) if previous else 0
        moves={r[0] for r in c.execute("SELECT json_extract(body,'$.destination') FROM v7_repairs WHERE json_extract(body,'$.move')=1 AND json_extract(body,'$.status')='complete' AND json_extract(body,'$.ts')>=?",(previous_ts,))}
        old_moves={r[0] for r in c.execute("SELECT json_extract(body,'$.path') FROM v7_repairs WHERE json_extract(body,'$.move')=1 AND json_extract(body,'$.status')='complete' AND json_extract(body,'$.ts')>=?",(previous_ts,))}
        if previous or old:
            new=[(m.now(),r,'added',json.dumps({'tags':found[r].get('tags',{}),'size':found[r].get('size',0)})) for r in sorted(found.keys()-old.keys()-moves)]
            missing=[(m.now(),r,'missing',json.dumps({'tags':old[r].get('tags',{})})) for r in sorted(old.keys()-found.keys()-old_moves)]
            c.executemany('INSERT INTO v8_changes(ts,path,kind,body) VALUES(?,?,?,?)',new+missing)
        repaired=c.execute("SELECT COUNT(*) FROM v7_repairs WHERE json_extract(body,'$.status')='complete' AND date(json_extract(body,'$.ts'),'unixepoch')=?",(day,)).fetchone()[0]
        data={'day':day,'captured':m.now(),'songs':len(found),'artists':len(artists),'albums':len(albums),'bytes':size,'genres':dict(genres),'issues':stats.get('issues',0),'repairs':repaired}
        c.execute('INSERT INTO v8_daily VALUES(?,?) ON CONFLICT(day) DO UPDATE SET body=excluded.body',(day,json.dumps(data)))
        c.execute("DELETE FROM v8_changes WHERE id <= (SELECT COALESCE(MAX(id),0)-50000 FROM v8_changes)")
        c.execute("DELETE FROM v8_daily WHERE day < date(?, '-730 days')",(day,))

@m.app.get('/api/v8/admin/dashboard')
def dashboard(req:Request):
    m.who(req,True)
    with m.db() as c:
        history=[json.loads(r[0]) for r in c.execute('SELECT body FROM v8_daily ORDER BY day DESC LIMIT 365')][::-1]
        repairs=[{'day':r[0],'count':r[1]} for r in c.execute("SELECT date(json_extract(body,'$.ts'),'unixepoch'),COUNT(*) FROM v7_repairs WHERE json_extract(body,'$.status')='complete' AND json_extract(body,'$.ts')>=? GROUP BY 1 ORDER BY 1",(m.now()-90*86400,))]
        changes=[dict(r)|{'body':json.loads(r['body'])} for r in c.execute('SELECT ts,path,kind,body FROM v8_changes ORDER BY id DESC LIMIT 40')]
        folder_count=c.execute('SELECT COUNT(*) FROM v8_folders').fetchone()[0]
        jobs=[json.loads(r[0]) for r in c.execute("SELECT body FROM v7_jobs WHERE json_extract(body,'$.status') IN ('queued','running') ORDER BY rowid DESC LIMIT 20")]
        count=c.execute('SELECT COUNT(*) FROM v7_files').fetchone()[0]
    return {'history':history,'current':history[-1] if history else {'songs':count},'repairs':repairs,'changes':changes,'empty_folders':folder_count,'jobs':jobs,'scan':t.state(),'note':'Filesystem index snapshots start with v0.8.0; album counts represent release folders. No historical data is invented.'}

@m.app.get('/api/v8/admin/jobs')
def active_jobs(req:Request):
    m.who(req,True)
    with m.db() as c:
        return [{'id':j['id'],'kind':j['kind'],'status':j['status'],'progress':j.get('progress',{})} for r in c.execute("SELECT body FROM v7_jobs WHERE json_extract(body,'$.status') IN ('queued','running') ORDER BY rowid DESC LIMIT 20") for j in [json.loads(r[0])]]

@m.app.get('/api/v8/admin/changes')
def changes(req:Request,q:str='',kind:str='',offset:int=0):
    m.who(req,True)
    args=(q.casefold()[:200],kind,kind)
    with m.db() as c:
        rows=[dict(r)|{'body':json.loads(r['body'])} for r in c.execute("SELECT ts,path,kind,body FROM v8_changes WHERE instr(lower(path),?)>0 AND (?='' OR kind=?) ORDER BY id DESC LIMIT 100 OFFSET ?",(*args,max(0,offset)))]
        total=c.execute("SELECT COUNT(*) FROM v8_changes WHERE instr(lower(path),?)>0 AND (?='' OR kind=?)",args).fetchone()[0]
    return {'rows':rows,'total':total}

@m.app.get('/api/v8/admin/search')
def admin_search(req:Request,q:str=''):
    m.who(req,True);q=q.strip().casefold()[:200]
    if len(q)<2:return {'files':[],'issues':[]}
    with m.db() as c:
        files=[{'path':r[0],'tags':json.loads(r[1]).get('tags',{})} for r in c.execute('SELECT path,body FROM v7_files WHERE instr(lower(path),?)>0 OR instr(lower(body),?)>0 ORDER BY path LIMIT 60',(q,q))]
        issues=[json.loads(r[0]) for r in c.execute("SELECT body FROM v7_issues WHERE id NOT IN (SELECT id FROM v71_dismissed) AND instr(lower(body),?)>0 LIMIT 60",(q,))]
    return {'files':files,'issues':issues}

def nav_artists(req):
    data=m.nav_user_call(req,'getArtists')
    return [a for idx in data.get('artists',{}).get('index',[]) for a in idx.get('artist',[]) if isinstance(a,dict) and a.get('id')]

@m.app.get('/api/v8/admin/compare')
def compare(req:Request,artist:str=''):
    m.who(req,True)
    # Explicitly report unavailable services, never treat an error as an empty library.
    with m.db() as c:
        fs=Counter(Path(p).parts[0] for p, in c.execute('SELECT path FROM v7_files'))
    lid=None;nav=None;issues=[]
    try:
        raw=m.catalog()
        if not isinstance(raw,list):raise ValueError('Invalid Lidarr response')
        lid=m.dicts(raw)
    except Exception:issues.append('Lidarr unavailable.')
    try:nav=nav_artists(req)
    except Exception:issues.append('Navidrome unavailable or session needs renewal.')
    lk={str(a.get('artistName','')).casefold():a for a in lid or []};nk={str(a.get('name','')).casefold():a for a in nav or []}
    keys={a.casefold():a for a in fs}
    for a in lid or []:keys.setdefault(str(a.get('artistName','')).casefold(),str(a.get('artistName','')))
    for a in nav or []:keys.setdefault(str(a.get('name','')).casefold(),str(a.get('name','')))
    rows=[]
    for lower,name in sorted(keys.items()):
        if not lower or artist and artist.casefold() not in lower:continue
        la=lk.get(lower);na=nk.get(lower);actual=fs.get(name,0);indexed=(la.get('statistics') or {}).get('trackFileCount') if la else 0 if lid is not None else None
        rows.append({'artist':name,'files':actual,'lidarr_tracks':indexed,'navidrome_albums':na.get('albumCount') if na else 0 if nav is not None else None,'in_lidarr':bool(la) if lid is not None else None,'in_navidrome':bool(na) if nav is not None else None,'mismatch':(indexed is not None and indexed!=actual) or (nav is not None and bool(na)!=bool(actual))})
    rows.sort(key=lambda r:(not r['mismatch'],r['artist'].casefold()))
    return {'rows':rows[:300],'total':len(rows),'mismatches':sum(r['mismatch'] for r in rows),'warnings':issues,'note':'Name-based comparison: Navidrome album counts are not track counts. Use Lidarr moved-file review to verify exact paths. No service records are modified.'}

# Listener-facing routes use each signed-in user's Navidrome session. The
# filesystem index is never exposed to a listener or used to expand access.
def album_genres(album):
    return list(dict.fromkeys(([album['genre']] if isinstance(album.get('genre'),str) and album['genre'] else [])+
        [str(x['name']) for x in (album.get('genres') or []) if isinstance(x,dict) and x.get('name')]))[:20]

def nav_url(kind,id):
    from urllib.parse import quote
    cfg=m.config()
    return (m.appearance_config()['navidrome_public_url'] or cfg['navidrome_url']).rstrip('/')+'/#/'+kind+'/'+quote(str(id),safe='')+'/show'

def album_card(a):
    d=m.album_summary(a)
    d.update(genres=album_genres(a),url=nav_url('album',a.get('id','')),year=a.get('year'))
    return d

def session_key(req, suffix=''):
    return m.digest(req.cookies.get(m.COOKIE,''))+':'+suffix

CACHE={}
CACHE_LOCK=threading.Lock()
def cached(key,ttl,fetch):
    with CACHE_LOCK:
        old=CACHE.get(key)
        if old and old[0]>time.monotonic():return old[1]
    val=fetch()
    with CACHE_LOCK:
        if len(CACHE)>=300:
            for k,_ in sorted(CACHE.items(),key=lambda x:x[1][0])[:50]:CACHE.pop(k,None)
        CACHE[key]=(time.monotonic()+ttl,val)
    return val

def live_sample(req):
    def fetch():
        frequent=m.library_albums(req,'frequent',50);recent=m.library_albums(req,'recent',30)
        return frequent,recent
    return cached(session_key(req,'sample'),180,fetch)

def save_sample(name,frequent,recent):
    albums={str(a['id']):a for a in frequent if a.get('id')}
    genres=Counter(g for a in albums.values() for g in album_genres(a))
    artists=Counter(str(a.get('artist')) for a in albums.values() if a.get('artist'))
    plays={i:a['playCount'] for i,a in albums.items() if type(a.get('playCount')) is int and a['playCount']>0}
    body={'albums':len(albums),'artists':len(artists),'genres':dict(genres.most_common(30)),'reported_plays':sum(plays.values()),'play_counts':plays,'play_counts_available':bool(plays)}
    private={'artists':dict(artists.most_common(50)),'genres':body['genres'],'album_genres':{i:album_genres(a) for i,a in albums.items()},'frequent_ids':list(albums),'recent_ids':[str(a['id']) for a in recent if a.get('id')]}
    with m.db() as c:
        day=m.day_utc()
        c.execute('INSERT INTO v4_listening_daily VALUES(?,?,?) ON CONFLICT(name,day) DO UPDATE SET body=excluded.body',(name,day,json.dumps(body)))
        c.execute('INSERT INTO v8_listening VALUES(?,?,?) ON CONFLICT(name,day) DO UPDATE SET body=excluded.body',(name,day,json.dumps(private)))
    return private

@m.app.get('/api/v8/listening')
def listening(req:Request):
    u=m.who(req);name=u['name'];m.rate(req,'v8listen',name,25,60)
    frequent,recent=live_sample(req)
    private=save_sample(name,frequent,recent)
    recent_ids=set(private['recent_ids'])
    with m.db() as c:
        metrics=m.listening_metrics(c,name);xp,level,_,_=v5.user_xp(c,name)
        periods=[]
        today=dt.date.fromisoformat(m.day_utc())
        for k in range(6):
            month=(today.year*12+today.month-1)-k;start=dt.date(month//12,month%12+1,1);end=dt.date((month+1)//12,(month+1)%12+1,1)
            s=v5.period_stats(c,name,start,end)
            sample=c.execute('SELECT body FROM v8_listening WHERE name=? AND day>=? AND day<? ORDER BY day DESC LIMIT 1',(name,str(start),str(end))).fetchone()
            days=c.execute('SELECT COUNT(*) FROM v4_listening_daily WHERE name=? AND day>=? AND day<?',(name,str(start),str(end))).fetchone()[0]
            if days or s['requests'] or s['discovery_days']:
                p=json.loads(sample[0]) if sample else {}
                periods.append({'month':start.strftime('%Y-%m'),'samples':days,'score':s['score'],'observed_plays':s['observed_plays'],'requests':s['requests'],'genres':p.get('genres',{}),'artists':p.get('artists',{})})
    return {'name':name,'xp':xp,'level':level,'metrics':metrics,'artists':private['artists'],'genres':private['genres'],'frequent':[album_card(a) for a in frequent[:12]],'recent':[album_card(a) for a in recent[:12]],'forgotten':[album_card(a) for a in frequent if str(a.get('id')) not in recent_ids][:12],'months':periods,'note':'Your private frequent/recent album samples sync on this page. Observed plays compare matching album counters. Rediscovery picks are frequent albums absent from the current recent sample, not proven last-play dates.'}

def safe_genre(q):
    return isinstance(q,str) and bool(re.fullmatch(r"[\w &/.,'+\-]{1,80}",q))

@m.app.get('/api/v8/recommendations')
def recommendations(req:Request,genre:str='',country:str='',decade:str=''):
    u=m.who(req);name=u['name'];m.rate(req,'v8suggest',name,12,60)
    if genre and not safe_genre(genre) or country and not re.fullmatch('[A-Za-z]{2}',country) or decade and not re.fullmatch(r'(?:19|20)[0-9]0',decade):m.err(400,'Invalid discovery filters.')
    import v10
    genres_hist,artists_hist=v10.taste(name) if v10.ready(name) else ({},{})
    if genres_hist and artists_hist:
        frequent=[];p={'genres':dict(genres_hist.most_common(12)),'artists':dict(artists_hist.most_common(12))}
    else:
        frequent,recent=live_sample(req);p=save_sample(name,frequent,recent)
    genres=[g for g,n in sorted(p['genres'].items(),key=lambda x:-x[1]) if safe_genre(g)]
    if not genres:
        # Use only metadata of artists actually in the listener's frequent album sample.
        try:
            names={str(a.get('artist','')).casefold() for a in frequent}
            genres=list(Counter(g for a in m.dicts(m.catalog()) if str(a.get('artistName','')).casefold() in names for g in a.get('genres',[]) if safe_genre(g)))
        except Exception:pass
    queries=[genre] if genre else genres[:3]
    if not m.v4_settings()['discovery'] or not v5.settings()['musicbrainz']:return {'artists':[],'genres':genres,'note':'External discovery is disabled by your administrator.'}
    # Navidrome library exclusion uses the user's accessible artist list; Lidarr
    # exclusion removes artists already in the acquisition catalog as well.
    try:
        owned=nav_artists(req);raw=m.catalog()
        if not isinstance(raw,list):raise ValueError('Invalid Lidarr response')
        catalog=m.dicts(raw)
    except Exception:return {'artists':[],'genres':genres,'note':'Cannot verify library/catalog membership, so new-artist recommendations are deferred.'}
    known_names={str(a.get('name','')).casefold() for a in owned}|{str(a.get('artistName','')).casefold() for a in catalog}
    known_ids={m.valid_mid(a.get('foreignArtistId')) for a in catalog}|{m.valid_mid(a.get('musicBrainzId')) for a in owned}
    with m.db() as c:
        dismissed={r[0] for r in c.execute("SELECT mid FROM v8_discovery WHERE name=? AND json_extract(body,'$.action')='dismissed'",(name,))}
        requested={r[0] for r in c.execute('SELECT j.mbid FROM jobs j JOIN subscriptions s ON s.job=j.id WHERE s.name=?',(name,))}
    result={};errors=[]
    def real_artist(name,description=''):
        return name.casefold().strip() not in {'various artists','unknown artist','[unknown]','[no artist]','[traditional]'} and not re.search(r'\btribute\b',name+' '+description,re.I)
    if not any((genre,country,decade)):
        # Seed related-artist lookup with the actual most frequently sampled artists.
        # Only the public artist MBID (not username, listening history or counts) is sent.
        sources={str(a.get('artistName','')).casefold():m.valid_mid(a.get('foreignArtistId')) for a in catalog}
        sources.update({str(a.get('name','')).casefold():mid for a in owned if (mid:=m.valid_mid(a.get('musicBrainzId')))})
        seeds=[(a,sources.get(a.casefold())) for a in p['artists'] if sources.get(a.casefold())][:2]
        for seed_name,seed in seeds:
            try:data=cached('lb-related:'+seed,3600,lambda:m.public_metadata('lb','/1/lb-radio/artist/'+seed,{'mode':'medium','max_similar_artists':24,'max_recordings_per_artist':1}))
            except Exception:errors.append(seed_name);continue
            for items in data.values() if isinstance(data,dict) else []:
                for a in m.dicts(items):
                    mid=m.valid_mid(a.get('similar_artist_mbid'));an=str(a.get('similar_artist_name') or a.get('artist_name') or '').strip()
                    if not mid or not an or not real_artist(an) or mid==seed or mid in known_ids|dismissed|requested or an.casefold() in known_names:continue
                    result.setdefault(mid,{'mbid':mid,'name':an[:200],'image':m.artwork(mid),'genres':[],'reason':'Related to '+seed_name+' in ListenBrainz','in_lidarr':False})
    for g in queries:
        terms=['tag:"'+g+'"']
        if country:terms.append('country:'+country.upper())
        if decade:terms.append('begin:['+decade+'-01-01 TO '+str(int(decade)+9)+'-12-31]')
        query=' AND '.join(terms)
        try:data=cached('mb-genre:'+query,3600,lambda:m.public_metadata('mb','/ws/2/artist',{'query':query,'fmt':'json','limit':40}))
        except Exception:errors.append(g);continue
        for a in m.dicts(data.get('artists')):
            mid=m.valid_mid(a.get('id'));an=str(a.get('name','')).strip()
            if not mid or not an or not real_artist(an,str(a.get('disambiguation',''))) or mid in known_ids|dismissed|requested or an.casefold() in known_names:continue
            result.setdefault(mid,{'mbid':mid,'name':an[:200],'image':m.artwork(mid),'genres':[str(x.get('name'))[:80] for x in m.dicts(a.get('tags')) if x.get('name')][:5],'reason':'Genre match from your listening: '+g if g in genres else 'Selected genre: '+g,'in_lidarr':False,'description':str(a.get('disambiguation',''))[:200]})
    return {'artists':list(result.values())[:24],'genres':genres,'note':'Recommendations prioritize related artists and use your imported listening history when available. Existing library/catalog artists and dismissed recommendations are excluded. Not acoustic similarity.'+(' Some provider lookups failed: '+', '.join(errors) if errors else '')}

@m.app.get('/api/v8/discovery-history')
def history(req:Request):
    u=m.who(req)
    with m.db() as c:return {'rows':[json.loads(r[0]) for r in c.execute("SELECT body FROM v8_discovery WHERE name=? ORDER BY json_extract(body,'$.ts') DESC LIMIT 200",(u['name'],))]}

@m.app.post('/api/v8/discovery-history')
def save_history(body:dict,req:Request):
    u=m.who(req);m.rate(req,'v8history',u['name'],60,60);mid=m.valid_mid(body.get('mbid'));action=body.get('action');name=body.get('name')
    if not mid or action not in ('opened','saved','dismissed','restore') or not isinstance(name,str) or not name.strip() or len(name)>200:m.err(400,'Invalid discovery history action.')
    with m.db() as c:
        if action=='restore':c.execute('DELETE FROM v8_discovery WHERE name=? AND mid=?',(u['name'],mid))
        else:
            c.execute('INSERT INTO v8_discovery VALUES(?,?,?) ON CONFLICT(name,mid) DO UPDATE SET body=excluded.body',(u['name'],mid,json.dumps({'mbid':mid,'name':name,'action':action,'ts':m.now()})))
            c.execute('INSERT OR IGNORE INTO v4_discovery_days VALUES(?,?)',(u['name'],m.day_utc()))
            c.execute("DELETE FROM v8_discovery WHERE name=? AND mid IN (SELECT mid FROM v8_discovery WHERE name=? ORDER BY json_extract(body,'$.ts') DESC LIMIT -1 OFFSET 2000)",(u['name'],u['name']))
    return {'saved':True}

@m.app.get('/api/v8/atlas/genres')
def atlas_genres(req:Request):
    u=m.who(req);m.rate(req,'v8atlas',u['name'],60,60)
    d=cached(session_key(req,'genres'),120,lambda:m.nav_user_call(req,'getGenres'))
    rows=[{'name':g['value'],'songs':g.get('songCount',0),'albums':g.get('albumCount',0)} for g in d.get('genres',{}).get('genre',[]) if isinstance(g,dict) and isinstance(g.get('value'),str)]
    rows.sort(key=lambda g:(-g['songs'],g['name'].casefold()))
    return {'genres':rows,'note':'Genres reflect your accessible Navidrome library. Position is genre-based; distances do not measure audio similarity.'}

@m.app.get('/api/v8/atlas/genre')
def atlas_genre(req:Request,genre:str,offset:int=0):
    u=m.who(req);m.rate(req,'v8atlas',u['name'],60,60)
    if not isinstance(genre,str) or not 1<=len(genre)<=180 or not 0<=offset<=100000:m.err(400,'Invalid genre page.')
    d=m.nav_user_call(req,'getAlbumList2',{'type':'byGenre','genre':genre,'size':100,'offset':offset})
    albums=[a for a in d.get('albumList2',{}).get('album',[]) if isinstance(a,dict) and a.get('id')]
    artists={}
    for a in albums:
        key=str(a.get('artistId',''))
        if not key:continue
        row=artists.setdefault(key,{'id':key,'name':str(a.get('artist','Unknown')),'albums':0,'cover':a.get('coverArt')})
        row['albums']+=1
    return {'artists':sorted(artists.values(),key=lambda x:(-x['albums'],x['name'].casefold())),'albums':[album_card(a) for a in albums],'next_offset':offset+100 if len(albums)==100 else None,'offset':offset}

@m.app.get('/api/v8/atlas/artist')
def atlas_artist(req:Request,id:str):
    u=m.who(req);m.rate(req,'v8atlas',u['name'],60,60)
    if not id or len(id)>200:m.err(400,'Invalid artist ID.')
    d=m.nav_user_call(req,'getArtist',{'id':id}).get('artist',{})
    related=[]
    try:
        info=m.nav_user_call(req,'getArtistInfo2',{'id':id,'count':15,'includeNotPresent':False}).get('artistInfo2',{})
        related=[{'id':str(a['id']),'name':a.get('name','Unknown')} for a in info.get('similarArtist',[]) if isinstance(a,dict) and a.get('id') and a['id']!='-1']
    except Exception:pass
    return {'name':d.get('name','Artist'),'id':id,'url':nav_url('artist',id),'albums':[album_card(a) for a in d.get('album',[]) if isinstance(a,dict) and a.get('id')],'related':related,'note':'Related artists are provided by your configured Navidrome agents when available.'}

@m.app.get('/api/v8/atlas/album')
def atlas_album(req:Request,id:str):
    u=m.who(req);m.rate(req,'v8atlas',u['name'],60,60)
    if not id or len(id)>200:m.err(400,'Invalid album ID.')
    a=m.nav_user_call(req,'getAlbum',{'id':id}).get('album',{})
    songs=[{'id':str(s.get('id','')),'title':s.get('title','Untitled'),'artist':s.get('artist',''),'genre':s.get('genre',''),'duration':s.get('duration'),'year':s.get('year'),'bitrate':s.get('bitRate'),'track':s.get('track'),'disc':s.get('discNumber')} for s in a.get('song',[]) if isinstance(s,dict)]
    return {'album':album_card(a),'songs':songs}

@m.app.get('/api/v8/challenges')
def challenges(req:Request):
    u=m.who(req);today=dt.date.fromisoformat(m.day_utc());start=today-dt.timedelta(days=today.weekday())
    specs=[('Discovery week','discovery_days',3),('Share the sound','requests',3),('Listening week','observed_plays',20)]
    spec=specs[start.isocalendar().week%len(specs)]
    periods=[('Weekly',start,start+dt.timedelta(days=7),spec),('Seasonal',v5.periods(today)[1][1],v5.periods(today)[1][2],('Explore this season','discovery_days',10))]
    with m.db() as c:
        rows=[]
        for kind,begin,end,(label,metric,target) in periods:
            own=v5.period_stats(c,u['name'],begin,end)
            members=v5.season_rows(c,begin,end)
            rows.append({'period':kind,'title':label,'metric':metric,'target':target,'start':str(begin),'end':str(end),'progress':own[metric],'participants':len(members),'completed':sum(x.get(metric) is not None and x[metric]>=target for x in members),'leaders':[{'name':x['name'],'progress':x[metric]} for x in sorted((p for p in members if p.get(metric) is not None),key=lambda p:-p[metric])[:10]]})
    return {'challenges':rows,'note':'UTC periods; only competition participants appear publicly. Observed listening counts require comparable snapshots.'}
