"""V0.6: admin-only library diagnostics, reversible monitoring and local-file repair."""
import datetime as dt
import hashlib
import json
import logging
import os
import re
import shutil
import stat
import threading
import time
import uuid
from pathlib import Path
from collections import Counter, defaultdict

from fastapi import Request
import app as m

LOG = logging.getLogger('music-requestarr.stack')
SCHEMA = """
CREATE TABLE IF NOT EXISTS v6_settings(id INTEGER PRIMARY KEY CHECK(id=1), body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS v6_pauses(kind TEXT NOT NULL, ident INTEGER NOT NULL, body TEXT NOT NULL, PRIMARY KEY(kind,ident));
CREATE TABLE IF NOT EXISTS v6_scan(id INTEGER PRIMARY KEY CHECK(id=1), body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS v6_issues(id TEXT PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS v6_repairs(id TEXT PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS v6_daily(day TEXT PRIMARY KEY, body TEXT NOT NULL);
"""
DEFAULT = dict(failure_limit=5, artist_threshold=20, auto_pause_albums=False, auto_retry_paused=False,
               daily_scan=False, daily_report=True, protect_imports=True,
               flag_duplicates=True, flag_corrupt=True, flag_metadata=True, flag_artwork=True,
               cooldown_hours=48, storage_warning_pct=90)
AUDIO={'.mp3','.flac','.m4a','.mp4','.ogg','.opus','.wav','.aiff','.aif','.wma','.ape','.wv'}
REPAIRABLE={'.mp3','.flac','.m4a','.ogg','.opus'}
LOCK=threading.RLock()
SCAN_LOCK=threading.Lock()
ACTIVE_SCAN=None

def obj(table, key='id', ident=1, default=None):
    # table/key are internal constants, never request input.
    with m.db() as c:
        r=c.execute(f'SELECT body FROM {table} WHERE {key}=?',(ident,)).fetchone()
    return json.loads(r[0]) if r else default

def put(table, ident, body):
    with m.db() as c:
        c.execute(f'INSERT INTO {table}(id,body) VALUES(?,?) ON CONFLICT(id) DO UPDATE SET body=excluded.body',(ident,json.dumps(body)))

def settings():
    return DEFAULT | (obj('v6_settings',default={}) or {})

def audit(actor,action,target):
    with m.db() as c:c.execute('INSERT INTO audit(actor,action,target,ts) VALUES(?,?,?,?)',(actor,action,str(target)[:300],m.now()))

def integer(value,default=0):
    try:return int(value)
    except (TypeError,ValueError):return default

def music_root():
    root=Path(os.getenv('MUSIC_LIBRARY_ROOT','/music'))
    if not root.is_dir():return None
    return root.resolve()

def write_enabled():
    return os.getenv('MUSIC_LIBRARY_WRITE_ENABLED','false').lower()=='true'

def safe_path(relative):
    root=music_root()
    if not root:m.err(409,'Music library mount unavailable.')
    rel=Path(relative)
    if rel.is_absolute() or '..' in rel.parts or len(rel.parts)<2:m.err(400,'Invalid library path.')
    p=root/rel
    for parent in [p,*p.parents]:
        if parent==root:break
        if parent.is_symlink():m.err(409,'Symbolic links are not supported for repairs.')
    if not p.resolve().is_relative_to(root):m.err(400,'Path outside library.')
    return p

def bounded_json(p):
    try:
        if not p.is_file() or p.is_symlink() or p.stat().st_size>32*1024*1024:return None
        return json.loads(p.read_text(encoding='utf-8'))
    except (OSError,ValueError):return None

def soul_evidence():
    base=Path(os.getenv('SOULARR_DATA_DIR','/soularr-data'))
    a=bounded_json(base/'search_attempts.json')
    f=bounded_json(base/'failed_imports.json')
    # Some versions store a dictionary keyed by album ID, others expose only a list.
    attempts={str(k):v for k,v in a.items() if isinstance(v,dict)} if isinstance(a,dict) else {}
    failed=set()
    if isinstance(f,dict):failed.update(str(k) for k in f if str(k).isdigit())
    elif isinstance(f,list):
        for row in f:
            if isinstance(row,dict):
                val=row.get('albumId',row.get('album_id',row.get('id')))
                if val is not None:failed.add(str(val))
            elif isinstance(row,(int,str)) and str(row).isdigit():failed.add(str(row))
    return attempts,failed,isinstance(a,dict),isinstance(f,(dict,list))

def pages(cfg,path,params=None,limit=100):
    rows=[];seen=set();total=None;complete=False
    for page in range(1,limit+1):
        d=m.lid(cfg,path,params={'page':page,'pageSize':100,**(params or {})})
        if not isinstance(d,dict) or not isinstance(d.get('records'),list):raise m.ServiceError('Unexpected paginated Lidarr response.')
        total=integer(d.get('totalRecords'),-1)
        batch=d['records']
        for r in batch:
            if isinstance(r,dict) and r.get('id') not in seen:
                seen.add(r.get('id'));rows.append(r)
        if not batch or len(batch)<100 or total>=0 and len(rows)>=total:
            complete=total<0 or len(rows)>=total;break
    return rows,total if total>=0 else len(rows),complete

def pauses():
    with m.db() as c:return [dict(kind=r[0],ident=r[1],**json.loads(r[2])) for r in c.execute('SELECT kind,ident,body FROM v6_pauses ORDER BY kind,ident')]

def store_pause(kind,ident,body):
    with m.db() as c:c.execute('INSERT INTO v6_pauses VALUES(?,?,?) ON CONFLICT(kind,ident) DO UPDATE SET body=excluded.body',(kind,ident,json.dumps(body)))

def wanted(cfg=None):
    cfg=cfg or m.config()
    rows,total,complete=pages(cfg,'wanted/missing',{'sortKey':'releaseDate','sortDirection':'ascending','includeArtist':'true'})
    attempts,failed,known,failed_known=soul_evidence();s=settings()
    out=[];groups=defaultdict(list)
    for r in rows:
        a=r.get('artist') or {};aid=integer(r.get('artistId') or a.get('id'));ident=integer(r.get('id'))
        if not ident:continue
        ev=attempts.get(str(ident),{});n=integer(ev.get('attempts'));last=ev.get('last_failed') or ''
        state='unverified' if not known else 'wanted'
        if str(ident) in failed:state='import failed'
        elif n>=s['failure_limit']:state='repeated failures'
        elif n:
            try:
                stamp=dt.datetime.fromisoformat(last)
                # Soularr stores local timestamps; match the configured container TZ.
                if time.time()-stamp.timestamp()<s['cooldown_hours']*3600:state='cooldown'
                else:state='retry eligible'
            except (ValueError,TypeError):state='previous failure'
        info={'id':ident,'artist_id':aid,'artist':str(a.get('artistName') or r.get('artistName') or 'Unknown artist'),
              'title':str(r.get('title','Untitled')),'type':str(r.get('albumType','')),'release_date':r.get('releaseDate'),
              'attempts':n if known else None,'last_failed':last,'state':state}
        out.append(info)
        if aid:groups[aid].append(info)
    artists=[{'id':aid,'name':rs[0]['artist'],'wanted':len(rs),'failed':sum(r['state'] in ('repeated failures','import failed') for r in rs),
              'threshold':len(rs)>=s['artist_threshold']} for aid,rs in groups.items()]
    artists.sort(key=lambda r:(r['wanted'],r['failed']),reverse=True)
    return {'total':total,'complete':complete,'rows':out,'artists':artists,'attempts_available':known,'failed_imports_available':failed_known,
            'counts':dict(Counter(r['state'] for r in out)),'paused':pauses()}

def guard_artist(cfg,aid):
    with m.db() as c:
        if c.execute("SELECT 1 FROM jobs WHERE state IN ('queued','submitting','refreshing') AND (artist_id=? OR artist_id IS NULL) LIMIT 1",(aid,)).fetchone():
            m.err(409,'A request is currently processing. Wait until it finishes.')
    rows,_,complete=pages(cfg,'queue',{'includeArtist':'true','includeAlbum':'true'})
    if not complete:m.err(409,'Cannot verify active queue. Try again later.')
    if any(integer(r.get('artistId') or (r.get('artist') or {}).get('id')) in (0,aid) for r in rows):
        m.err(409,'Artist has an active Lidarr queue entry. Resolve it first.')

def monitor_albums(cfg,ids,value):
    for start in range(0,len(ids),100):
        m.lid(cfg,'album/monitor','PUT',data={'albumIds':ids[start:start+100],'monitored':value})

def pause_album(cfg,ident,actor):
    a=m.lid(cfg,'album/'+str(ident));aid=integer(a.get('artistId') or (a.get('artist') or {}).get('id'))
    if not aid or a.get('id')!=ident:m.err(409,'Album cannot be verified.')
    if not a.get('monitored'):m.err(409,'Album is already unmonitored.')
    if any(p['kind']=='album' and p['ident']==ident for p in pauses()):m.err(409,'Album already has a monitoring snapshot.')
    guard_artist(cfg,aid)
    if any(p['kind']=='artist' and p['ident']==aid for p in pauses()):m.err(409,'Restore artist monitoring first.')
    snap={'artist_id':aid,'name':str(a.get('title','')),'artist':str((a.get('artist') or {}).get('artistName','')),
          'ts':m.now(),'actor':actor,'state':'pending'}
    if actor=='automation':snap['retry_at']=m.now()+settings()['cooldown_hours']*3600
    store_pause('album',ident,snap)
    try:
        monitor_albums(cfg,[ident],False)
        if m.lid(cfg,'album/'+str(ident)).get('monitored') is not False:raise m.ServiceError('Album monitoring change could not be verified.')
        snap['state']='paused'
    except Exception:
        snap['state']='review';raise
    finally:
        store_pause('album',ident,snap);audit(actor,'album monitoring '+snap['state'],snap['name'])
    return snap

def pause_artist(cfg,ident,actor):
    a=m.lid(cfg,'artist/'+str(ident))
    if a.get('id')!=ident:m.err(409,'Artist cannot be verified.')
    guard_artist(cfg,ident)
    if any(p['kind']=='artist' and p['ident']==ident for p in pauses()):m.err(409,'Artist already has a monitoring snapshot.')
    albums=m.lid(cfg,'album',params={'artistId':ident})
    if not isinstance(albums,list):raise m.ServiceError('Album list unavailable.')
    ids=[r['id'] for r in albums if r.get('monitored')]
    snap={'name':str(a.get('artistName','')),'actor':actor,'ts':m.now(),'monitored':bool(a.get('monitored')),
          'monitorNewItems':a.get('monitorNewItems','all'),'albums':ids,'known_albums':[r['id'] for r in albums],'state':'pending'}
    store_pause('artist',ident,snap)
    try:
        m.lid(cfg,'artist/'+str(ident),'PUT',data=a|{'monitored':False,'monitorNewItems':'none'})
        monitor_albums(cfg,ids,False)
        check=m.lid(cfg,'artist/'+str(ident));album_check=m.lid(cfg,'album',params={'artistId':ident})
        if check.get('monitored') is not False or check.get('monitorNewItems')!='none' or any(r.get('monitored') for r in album_check):
            raise m.ServiceError('Monitoring change partially applied. Use saved snapshot to restore or review Lidarr.')
        snap['state']='paused'
    except Exception:
        snap['state']='review';raise
    finally:
        store_pause('artist',ident,snap);audit(actor,'artist monitoring '+snap['state'],snap['name'])
    return snap

def restore(cfg,kind,ident,actor):
    p=next((r for r in pauses() if r['kind']==kind and r['ident']==ident),None)
    if not p:m.err(404,'Monitoring snapshot not found.')
    if kind=='artist':
        guard_artist(cfg,ident)
        a=m.lid(cfg,'artist/'+str(ident));albums=m.lid(cfg,'album',params={'artistId':ident})
        existing={r['id'] for r in albums}
        m.lid(cfg,'artist/'+str(ident),'PUT',data=a|{'monitored':p['monitored'],'monitorNewItems':p['monitorNewItems']})
        targets=[i for i in p['albums'] if i in existing]
        monitor_albums(cfg,targets,True)
        originally_unmonitored=set(p.get('known_albums',[]))-set(p['albums'])
        monitor_albums(cfg,sorted(originally_unmonitored & existing),False)
        latest=m.lid(cfg,'artist/'+str(ident));checked={r['id'] for r in m.lid(cfg,'album',params={'artistId':ident}) if r.get('monitored')}
        if latest.get('monitored')!=p['monitored'] or latest.get('monitorNewItems')!=p['monitorNewItems'] or not set(targets)<=checked or checked & originally_unmonitored:
            raise m.ServiceError('Restore not verified; snapshot retained.')
    else:
        guard_artist(cfg,p['artist_id'])
        if any(r['kind']=='artist' and r['ident']==p['artist_id'] for r in pauses()):m.err(409,'Restore artist first.')
        monitor_albums(cfg,[ident],True)
        if not m.lid(cfg,'album/'+str(ident)).get('monitored'):raise m.ServiceError('Restore not verified; snapshot retained.')
    with m.db() as c:c.execute('DELETE FROM v6_pauses WHERE kind=? AND ident=?',(kind,ident))
    audit(actor,'monitoring restored',p['name']);return {'restored':True}

@m.app.get('/api/v6/wanted')
def wanted_route(req:Request):
    u=m.who(req,True);m.rate(req,'v6wanted',u['name'],12,60)
    return wanted()

@m.app.post('/api/v6/monitor')
def monitor_route(body:dict,req:Request):
    u=m.who(req,True);m.rate(req,'v6monitor',u['name'],15,60)
    kind=body.get('kind');action=body.get('action');ident=integer(body.get('id'))
    if kind not in ('artist','album') or action not in ('pause','restore') or ident<=0 or body.get('confirm') is not True:m.err(400,'Select a monitoring action and confirm.')
    with LOCK:
        cfg=m.config()
        if action=='restore':return restore(cfg,kind,ident,u['name'])
        return (pause_artist if kind=='artist' else pause_album)(cfg,ident,u['name'])

def scan_state():return obj('v6_scan',default={'status':'never','files':0,'folders':0,'issues':0})
def stat_sig(p):
    st=p.stat();return [st.st_size,st.st_mtime_ns]

def issue_id(kind,rel):return hashlib.sha256((kind+'\0'+rel).encode()).hexdigest()[:32]
def issue(kind,rel,detail,**fields):return {'id':issue_id(kind,rel),'kind':kind,'path':rel,'detail':detail,**fields}
def tags(p):
    from mutagen import File
    f=File(p,easy=True)
    if f is None or not f.info or not getattr(f.info,'length',0)>0:raise ValueError('Unreadable audio metadata')
    def get(k):
        v=f.get(k,[])
        return str(v[0]) if v else ''
    return {k:get(k) for k in ('album','artist','albumartist','title','genre') }|{'length':round(float(f.info.length),1)}

def has_art(p):
    from mutagen import File
    f=File(p)
    if f is None:return False
    t=f.tags or {}
    return bool(getattr(f,'pictures',None) or any(str(k).startswith('APIC') for k in t) or t.get('covr') or t.get('metadata_block_picture'))

def scan_library():
    root=music_root()
    if not root:return
    start=m.now();s=settings();stats={'status':'running','started':start,'files':0,'folders':0,'issues':0,'skipped':0,'bytes':0}
    put('v6_scan',1,stats)
    found=[];dups=defaultdict(list);errors=[]
    try:
        for directory,dirs,files in os.walk(root,followlinks=False,onerror=lambda e:errors.append(str(e))):
            dirs[:]=[d for d in dirs if not d.startswith('.') and not (Path(directory)/d).is_symlink()]
            folder=Path(directory);relfolder=folder.relative_to(root)
            if len(relfolder.parts)<1:continue
            audio=[folder/f for f in files if Path(f).suffix.lower() in AUDIO and not (folder/f).is_symlink()]
            if not audio:continue
            stats['folders']+=1
            # Exactly one audio file, not one arbitrary file; avoid multidisc/nested release directories.
            candidate=len(relfolder.parts)>=2 and len(audio)==1 and not dirs and relfolder.parts[-1].casefold()!='singles'
            cover=any(Path(f).suffix.lower() in {'.jpg','.jpeg','.png','.webp'} for f in files)
            for p in audio:
                rel=p.relative_to(root).as_posix();artist=relfolder.parts[0]
                try:
                    stamp=stat_sig(p);stats['bytes']+=stamp[0];stats['files']+=1
                    t=tags(p)
                except Exception:
                    if s['flag_corrupt']:found.append(issue('unreadable audio',rel,'Audio headers or metadata cannot be read; this is not a full decode test.'))
                    continue
                if candidate:
                    found.append(issue('missed single',rel,'Only audio file in its folder; verify that this is a single, not an incomplete album.',artist=artist,tags=t,signature=stamp,repairable=p.suffix.lower() in REPAIRABLE))
                elif relfolder.parts[-1].casefold()=='singles' and t['album'].casefold()!='singles':
                    found.append(issue('missed single',rel,'Already in Singles folder but album tag is inconsistent.',artist=artist,tags=t,signature=stamp,repairable=p.suffix.lower() in REPAIRABLE))
                if s['flag_metadata'] and (not t['album'] or not t['title'] or not t['genre'] or t['artist'].casefold()!=artist.casefold() or t['albumartist'].casefold()!=artist.casefold()):
                    found.append(issue('metadata',rel,'Missing title, album, genre or artist-folder mismatch.',tags=t))
                if s['flag_artwork'] and not cover:
                    try:
                        if not has_art(p):found.append(issue('missing artwork',rel,'No external image or embedded cover detected.'))
                    except Exception:pass
                if s['flag_duplicates'] and t['title']:
                    key=(artist.casefold(),t['title'].casefold(),round(t['length']))
                    dups[key].append(rel)
                if stats['files']%100==0:
                    stats.update(issues=len(found),current=relfolder.as_posix(),elapsed=m.now()-start);put('v6_scan',1,stats)
            if len(found)>150000:raise RuntimeError('Issue limit reached; scan a smaller library.')
        for group in dups.values():
            if len(group)>1:
                found.append(issue('possible duplicate',group[0],'Same folder artist, title and rounded duration; manual review required.',matches=group[:25],count=len(group)))
        # Atomically publish complete results; old complete scan remains visible until then.
        with m.db() as c:
            c.execute('DELETE FROM v6_issues')
            c.executemany('INSERT INTO v6_issues VALUES(?,?)',[(i['id'],json.dumps(i)) for i in found])
        stats.update(status='complete' if not errors else 'partial',issues=len(found),counts=dict(Counter(i['kind'] for i in found)),finished=m.now(),elapsed=m.now()-start,skipped=len(errors),current='')
    except Exception:
        LOG.exception('Library scan failed')
        stats.update(status='failed',message='Scan failed; previous complete results retained. Check container access and logs.',finished=m.now())
    finally:put('v6_scan',1,stats)

def run_scan():
    if not SCAN_LOCK.acquire(False):return False
    def run():
        try:scan_library()
        finally:SCAN_LOCK.release()
    threading.Thread(target=run,daemon=True).start();return True

@m.app.get('/api/v6/scan')
def scan_route(req:Request):
    m.who(req,True)
    status=scan_state()
    if status.get('status')=='running' and not SCAN_LOCK.locked():status=status|{'status':'interrupted'}
    root=music_root()
    return status|{'mounted':bool(root),'write_enabled':write_enabled(),'disk':dict(zip(('total','used','free'),shutil.disk_usage(root))) if root else None}

@m.app.post('/api/v6/scan')
def start_scan(body:dict,req:Request):
    u=m.who(req,True)
    if not music_root():m.err(409,'Mount your music library at /music first.')
    with LOCK:
        if not run_scan():m.err(409,'A scan is already running.')
    audit(u['name'],'library scan started','music library');return {'started':True}

@m.app.get('/api/v6/issues')
def issues_route(req:Request,kind:str='',q:str='',offset:int=0):
    m.who(req,True)
    offset=max(0,offset);q=q.casefold()[:200]
    with m.db() as c:
        counts=dict(c.execute("SELECT json_extract(body,'$.kind'),COUNT(*) FROM v6_issues GROUP BY 1"))
        clause="WHERE (?='' OR json_extract(body,'$.kind')=?) AND (?='' OR instr(lower(json_extract(body,'$.path')),?)>0)"
        args=(kind,kind,q,q)
        total=c.execute('SELECT COUNT(*) FROM v6_issues '+clause,args).fetchone()[0]
        rows=[json.loads(r[0]) for r in c.execute('SELECT body FROM v6_issues '+clause+" ORDER BY json_extract(body,'$.path') LIMIT 50 OFFSET ?",(*args,offset))]
    return {'rows':rows,'total':total,'counts':counts,'offset':offset}

def verify_single(row):
    if not row or row.get('kind')!='missed single' or not row.get('repairable'):m.err(409,'Single repair is not available for this file.')
    p=safe_path(row['path'])
    if not p.is_file() or stat_sig(p)!=row['signature']:m.err(409,'File changed since scan. Run a new scan.')
    root=music_root();parts=p.relative_to(root).parts
    if len(parts)<3:m.err(409,'Expected artist/album/track layout.')
    if p.parent.name.casefold()!='singles':
        if any(d.is_dir() for d in p.parent.iterdir()) or len([f for f in p.parent.iterdir() if f.is_file() and f.suffix.lower() in AUDIO])!=1:
            m.err(409,'Folder no longer contains exactly one audio file.')
    return p,parts[0]

def repair_preview(row,move):
    p,artist=verify_single(row);root=music_root()
    dest=safe_path(Path(artist,'Singles',p.name).as_posix()) if move else p
    if dest!=p and dest.exists():m.err(409,'Destination already exists. Resolve duplicate manually.')
    return {'path':row['path'],'destination':dest.relative_to(root).as_posix(),'current':tags(p),
            'changes':{'album':'Singles','artist':artist,'albumartist':artist},
            'warning':'One-track folders are candidates, not proof of release type. Changing tags or paths can require Lidarr reconciliation.'}

def safe_repair_guard():
    if not write_enabled():m.err(409,'Read-only mode. Enable MUSIC_LIBRARY_WRITE_ENABLED and mount the music dataset read/write to repair.')
    if SCAN_LOCK.locked():m.err(409,'Wait for the scan to finish.')
    if settings()['protect_imports']:
        q=m.lid(m.config(),'queue',params={'page':1,'pageSize':1})
        if not isinstance(q,dict) or q.get('totalRecords')!=0:m.err(409,'Lidarr queue is active or cannot be verified. Wait until it is empty.')

def repair_one(row,move,actor):
    from mutagen import File
    p,artist=verify_single(row);preview=repair_preview(row,move)
    if time.time()-p.stat().st_mtime<600:m.err(409,'File changed in last 10 minutes. Try later.')
    dest=safe_path(preview['destination']);rid=uuid.uuid4().hex
    backups=m.DATA/'v6-repair-backups';backups.mkdir(mode=0o700,exist_ok=True)
    backup=backups/(rid+p.suffix);tmp=p.parent/('.mr-'+rid+p.suffix)
    if shutil.disk_usage(backups).free < p.stat().st_size*2:m.err(409,'Insufficient backup storage.')
    # Preserve original bytes; publish only after verification. Never overwrite another track.
    try:
        shutil.copy2(p,backup);shutil.copy2(p,tmp)
    except OSError:
        tmp.unlink(missing_ok=True);backup.unlink(missing_ok=True);m.err(409,'Could not create a complete repair backup. No source changes made.')
    record={'path':row['path'],'destination':preview['destination'],'backup':backup.name,'actor':actor,'ts':m.now(),'status':'prepared'}
    put('v6_repairs',rid,record)
    try:
        f=File(tmp,easy=True)
        if f is None:raise ValueError('unsupported audio')
        if f.tags is None:f.add_tags()
        for key,value in preview['changes'].items():f[key]=[value]
        # Release identifiers can split a consolidated Singles album in Navidrome.
        for key in ('musicbrainz_albumid','musicbrainz_releasegroupid','musicbrainz_albumartistid','musicbrainz_artistid'):
            if key in f:del f[key]
        f.save()
        t=tags(tmp)
        if any(t[k]!=v for k,v in preview['changes'].items()):raise ValueError('tags not verified')
        if stat_sig(p)!=row['signature']:raise ValueError('source changed')
        if dest==p:os.replace(tmp,p)
        else:
            dest.parent.mkdir(exist_ok=True)
            if dest.parent.is_symlink():raise ValueError('invalid destination')
            # Hardlink create is atomic and fails on existing destination; same dataset required.
            os.link(tmp,dest)
            try:p.unlink()
            except OSError:
                dest.unlink();raise
            tmp.unlink()
        record.update(status='complete',signature=stat_sig(dest))
        put('v6_repairs',rid,record)
        with m.db() as c:c.execute('DELETE FROM v6_issues WHERE id=?',(row['id'],))
        audit(actor,'single repaired',row['path'])
        return {'id':rid,**record}
    except Exception:
        record['status']='review';put('v6_repairs',rid,record);audit(actor,'single repair needs review',row['path'])
        m.err(409,'Repair could not be completed. Original backup retained; check repair history.')
    finally:tmp.unlink(missing_ok=True)

@m.app.post('/api/v6/single')
def single_route(body:dict,req:Request):
    u=m.who(req,True);action=body.get('action');ident=str(body.get('id',''))
    row=obj('v6_issues',ident=ident)
    move=body.get('move') is True
    if action=='preview':return repair_preview(row,move)
    if action!='repair' or body.get('confirm') is not True or body.get('tagger_paused') is not True:m.err(400,'Confirm the preview and pause the Music Tagger first.')
    with LOCK:
        safe_repair_guard();return repair_one(row,move,u['name'])

@m.app.get('/api/v6/repairs')
def repairs_route(req:Request):
    m.who(req,True)
    with m.db() as c:rows=[{'id':r[0],**json.loads(r[1])} for r in c.execute('SELECT id,body FROM v6_repairs')]
    return sorted(rows,key=lambda r:r['ts'],reverse=True)[:200]

@m.app.post('/api/v6/undo')
def undo_route(body:dict,req:Request):
    u=m.who(req,True);rid=str(body.get('id',''));r=obj('v6_repairs',ident=rid)
    if not r or r['status']!='complete' or body.get('confirm') is not True or body.get('tagger_paused') is not True:m.err(409,'Select a completed repair and confirm Music Tagger is paused.')
    with LOCK:
        safe_repair_guard()
        p=safe_path(r['path']);dest=safe_path(r['destination'])
        if not dest.is_file() or stat_sig(dest)!=r['signature'] or (p!=dest and p.exists()):m.err(409,'Files changed since repair; undo blocked.')
        backup=m.DATA/'v6-repair-backups'/r['backup']
        if not backup.is_file():m.err(409,'Original backup unavailable.')
        p.parent.mkdir(exist_ok=True);tmp=p.parent/('.mr-undo-'+rid+p.suffix)
        try:
            shutil.copy2(backup,tmp)
            if p==dest:os.replace(tmp,p)
            else:
                os.link(tmp,p)
                try:dest.unlink()
                except OSError:p.unlink();raise
            r['status']='undone';put('v6_repairs',rid,r);audit(u['name'],'single repair undone',r['path'])
        finally:tmp.unlink(missing_ok=True)
    return {'undone':True}

@m.app.get('/api/v6/settings')
def settings_route(req:Request):
    m.who(req,True);return settings()

@m.app.post('/api/v6/settings')
def save_settings(body:dict,req:Request):
    u=m.who(req,True);s=settings()
    for k,v in DEFAULT.items():
        if k not in body:continue
        if isinstance(v,bool):s[k]=body[k] is True
        else:
            limits={'failure_limit':(2,100),'artist_threshold':(1,10000),'cooldown_hours':(1,720),'storage_warning_pct':(50,99)}
            lo,hi=limits[k];n=integer(body[k],-1)
            if not lo<=n<=hi:m.err(400,'Invalid '+k)
            s[k]=n
    put('v6_settings',1,s);audit(u['name'],'maintenance rules updated','v6 settings');return s

def log_events(path):
    # No raw lines, names, tokens or peer information exposed.
    if not path or not Path(path).is_file():return {'available':False,'events':[]}
    try:
        p=Path(path)
        with p.open('rb') as f:
            f.seek(max(0,p.stat().st_size-256*1024));lines=f.read(256*1024).decode('utf-8','replace').splitlines()
        rows=[]
        for line in lines[-500:]:
            low=line.lower();kind=next((name for key,name in [('error','Error'),('failed','Failure'),('corrupt','Corrupt file'),('single','Singles activity'),('import','Import'),('scan','Scan'),('progress','Progress'),('tag','Tagging'),('search','Search')] if key in low),None)
            if kind:
                stamp=re.search(r'\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}',line)
                percent=re.search(r'\b(\d{1,3}(?:\.\d+)?)%',line)
                rows.append({'event':kind,'date':stamp.group(0) if stamp else '', 'percent':float(percent.group(1)) if percent and float(percent.group(1))<=100 else None})
        return {'available':True,'updated':int(p.stat().st_mtime),'events':rows[-50:][::-1]}
    except OSError:return {'available':False,'events':[]}

def overview(req):
    cfg=m.config();services={}
    def service(name,fn):
        try:services[name]=fn()
        except Exception:services[name]={'connected':False,'note':'Unavailable'}
    def lid_status():
        d=m.lid(cfg,'system/status');return {'connected':True,'version':d.get('version'),'started':d.get('startTime')}
    service('Lidarr',lid_status)
    service('Navidrome',lambda:m.nav_health(cfg))
    try:
        scan=m.nav_user_call(req,'getScanStatus').get('scanStatus',{});services['Navidrome']['scan']=scan.get('scanning');services['Navidrome']['tracks_indexed']=scan.get('count')
    except Exception:pass
    service('Soularr',lambda:m.soul(cfg))
    sl=m.v4_settings()
    if sl.get('slskd_url') and sl.get('slskd_key'):
        def sl_status():
            rows=m.transfer_rows(m.call(sl['slskd_url'],'/api/v0/transfers/downloads',headers={'X-API-Key':sl['slskd_key']}));return {'connected':True,'retained':len(rows),'states':dict(Counter(r['state'] for r in rows)), 'note':'Retained transfer records, not active downloads.'}
        service('slskd',sl_status)
    else:services['slskd']={'connected':None,'note':'Not configured'}
    service('ListenBrainz',lambda:dict(connected=True, note='Public API reachable') if isinstance(m.public_metadata('lb','/1/stats/sitewide/artists',{'range':'week','count':1}),dict) else {'connected':False})
    native=m.v7.state();tag={'available':True,'updated':native.get('finished'),'events':[{'event':'Native metadata scan '+native.get('status','never'),'date':str(native.get('finished') or ''),'percent':None}]}
    soul=log_events(str(Path(os.getenv('SOULARR_DATA_DIR','/soularr-data'))/'soularr.log'))
    services['Metadata engine']={'connected':bool(m.v7.settings()['enabled']),'note':'Built-in native tagging engine','last_log':tag.get('updated')}
    vpn=os.getenv('VPN_HEALTH_URL','')
    if vpn:
        service('VPN',lambda:dict(connected=m.requests.get(vpn,timeout=(3,5),allow_redirects=False).ok,note='Configured health endpoint; not a leak test.'))
    else:services['VPN']={'connected':None,'note':'Optional health URL not configured'}
    try:q=m.lid(cfg,'queue',params={'page':1,'pageSize':100});queue={'total':q.get('totalRecords'),'rows':[{'title':str(r.get('title','')),'status':str(r.get('trackedDownloadStatus') or r.get('status') or ''),'artist_id':r.get('artistId')} for r in q.get('records',[]) if isinstance(r,dict)]}
    except Exception:queue={'total':None,'rows':[]}
    try:
        w=wanted(cfg);summary={k:w[k] for k in ('total','counts','complete','attempts_available')};summary['paused']=len(w['paused'])
        summary['failed_import_total']=services['Soularr'].get('failed_imports')
    except Exception:summary={'total':None,'counts':{},'complete':False,'paused':len(pauses())}
    try:history=m.activity_history(cfg)
    except Exception:history={'events':[],'daily':[],'note':'Lidarr history unavailable.'}
    with m.db() as c:
        request_counts=dict(c.execute('SELECT state,COUNT(*) FROM jobs GROUP BY state').fetchall())
        daily=[{'day':r[0],**json.loads(r[1])} for r in c.execute('SELECT day,body FROM v6_daily ORDER BY day DESC LIMIT 30')][::-1]
    root=music_root();disk=dict(zip(('total','used','free'),shutil.disk_usage(root))) if root else None
    return {'services':services,'queue':queue,'wanted':summary,'history':history,'logs':{'Soularr':soul,'Metadata engine':tag},'scan':m.v7.state(),'disk':disk,
            'requests':request_counts,'daily':daily,'time':m.now(),'storage_warning_pct':settings()['storage_warning_pct']}

@m.app.get('/api/v6/overview')
def overview_route(req:Request):
    u=m.who(req,True);m.rate(req,'v6overview',u['name'],10,60)
    return m.cached_activity('v6-overview',lambda:overview(req),20)

def maintenance(stop):
    last_poll=0;last_day=''
    if stop.wait(20):return
    while not stop.is_set():
        try:
            cfg=m.config();s=settings()
            if cfg and time.monotonic()-last_poll>=300:
                last_poll=time.monotonic()
                day=m.day_utc()
                with LOCK:
                    if s['auto_retry_paused']:
                        for pause in [p for p in pauses() if p['kind']=='album' and p.get('actor')=='automation' and p.get('state')=='paused' and p.get('retry_at',m.now()+1)<=m.now()][:5]:
                            try:restore(cfg,'album',pause['ident'],'automation cooldown')
                            except Exception:LOG.warning('Cooldown restore deferred for %s',pause['ident'])
                    if s['auto_pause_albums']:
                        w=wanted(cfg)
                        if w['complete'] and w['attempts_available']:
                            for r in [r for r in w['rows'] if r['state']=='repeated failures'][:5]:
                                # Do not pause repeatedly on the exact same Soularr failure record.
                                key='cooldown:'+str(r['id']);evidence=[r['attempts'],r['last_failed']]
                                if (m.v7.obj('v7_runtime',key,{}) or {}).get('evidence')==evidence:continue
                                try:
                                    pause_album(cfg,r['id'],'automation')
                                    m.v7.put('v7_runtime',key,{'evidence':evidence,'ts':m.now()})
                                except Exception:LOG.warning('Automatic monitoring pause skipped for album %s',r['id'])
                if day!=last_day:
                    last_day=day
                    if s['daily_report']:
                        w=wanted(cfg);summary={'wanted':w['total'],'counts':w['counts'],'paused':len(w['paused']),'scan':m.v7.state().get('counts',{})}
                        with m.db() as c:c.execute('INSERT INTO v6_daily VALUES(?,?) ON CONFLICT(day) DO UPDATE SET body=excluded.body',(day,json.dumps(summary)))
        except Exception:LOG.exception('V0.6 maintenance failed')
        stop.wait(30)
