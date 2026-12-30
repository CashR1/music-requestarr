"""V0.7 native library maintenance. All mutating operations require explicit opt-in."""
import base64, contextlib, hashlib, io, json, logging, os, re, shutil, subprocess, threading, time, uuid
from pathlib import Path
from collections import Counter, defaultdict
from fastapi import Request
from fastapi.responses import FileResponse, Response
import app as m
import v6 as v
import v5
import genre_rules as gr
import fileops
import v77
import v78
import release11
from functools import lru_cache

LOG=logging.getLogger('music-requestarr.tagger')
SCHEMA="""
CREATE TABLE IF NOT EXISTS v7_settings(id INTEGER PRIMARY KEY CHECK(id=1), body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS v7_files(path TEXT PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS v7_issues(id TEXT PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS v7_jobs(id TEXT PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS v7_repairs(id TEXT PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS v7_manual(path TEXT PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS v7_runtime(id TEXT PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS v7_art(mid TEXT PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS v7_art_queue(mid TEXT PRIMARY KEY, name TEXT NOT NULL, created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS v7_notify(name TEXT PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS v71_dismissed(id TEXT PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS v71_connections(id TEXT PRIMARY KEY, body TEXT NOT NULL);
"""
GENRES=['Alternative','Alternative Rock','Ambient','Blues','Classic Rock','Classical','Comedy','Country','Dance','Electronic','Emo','Rap','Folk','Funk','Hard Rock','Heavy Metal','Hip-Hop','Holiday','Indie','Indie Rock','Jazz','Metal','New Wave','Other','Pop','Pop Punk','Progressive Rock','Punk','Punk Rock','R&B','Reggae','Rock','Soul','Soundtrack','Synthpop']
LEGACY_MAPPING={'midwest emo':'Emo','emo revival':'Emo','indie pop':'Pop','bedroom pop':'Pop','grunge':'Alternative Rock','trap':'Hip-Hop','hip hop':'Hip-Hop','hiphop':'Hip-Hop','hip-hop/rap':'Hip-Hop','rhythm and blues':'R&B','rnb':'R&B','r&b/soul':'R&B','pop-punk':'Pop Punk','punk-rock':'Punk Rock','alt rock':'Alternative Rock','christmas':'Holiday','progressive metal':'Metal','singer-songwriter':'Folk','electronica':'Electronic','synth-pop':'Synthpop'}
MAPPING=gr.BUILTIN
DEFAULT=dict(repair_workers=2,learn_genre_corrections=False,genre_combinations={},enabled=True,auto_apply=False,watch_changes=True,scheduled_scan=False,interval_minutes=60,full_scan_schedule=False,full_scan_hours=24,repair_window=False,repair_start_hour=0,repair_end_hour=6,backup_mode="none",mapping_version=1,missing_genre=True,missing_title_album=True,missing_title=False,missing_album=True,genre_strip_unresolved=True,genre_auto_context=True,genre_enrichment=True,genre_from_library=True,autofix_genre=True,autofix_missing_genre=True,autofix_artist=True,autofix_albumartist=True,autofix_extra_fields=True,autofix_remove_mbid=True,autofix_title_cleanup=True,
 artist=True,albumartist=True,extra_fields=True,remove_mbid=True,genre=True,genre_from_artist=True,album_genre_consistency=True,title_cleanup=False,
 singles=True,singles_metadata=True,singles_identity=True,singles_folder=True,auto_singles=True,autofix_singles_identity=True,auto_single_move=True,duplicates=False,corrupt=True,quality=False,missing_art=False,
 protect_imports=False,nav_rescan=True,min_bitrate=192,settle_minutes=15,genres=GENRES,mappings=MAPPING,
 artwork_local=True,artwork_deezer=True,artwork_fanart=True,artwork_caa=True)
DEFAULT.update(nav_move_sync=True,single_folder_heuristic=True,resolve_single_collisions=True,protect_single_downloads=True,metadata_checks=True,singles_aliases=True,prioritize_imports=True,genre_wait_minutes=10,restore_album_singles=True,autofix_restore_album_singles=True,split_albums=True,autofix_split_albums=True,remove_album_ids=False,autofix_remove_album_ids=False,empty_folders=True,auto_empty_folders=True,cleanup_sidecars=True)
DEFAULT.update({k:True for flag in v78.META_FLAGS for k in (flag,'autofix_'+flag)})
# Existing settings are respected; old custom grouping is superseded by a fresh index.
JOB_LOCK=threading.RLock()
SCAN_CANCEL=threading.Event()
WORK_LOCK=threading.Lock()
ART_LOCK=threading.Lock()
TAG_KEYS=('artist','albumartist','title','album','genre','tracknumber','discnumber','date')
REMOVE_KEYS={'musicbrainz_artistid','musicbrainz_albumartistid','musicbrainz_artist_id','musicbrainz_album_artist_id','musicbrainz_albumartist_id','musicbrainz_artistids','musicbrainz_albumartistids','musicbrainz_artist_ids','musicbrainz_album_artist_ids','musicbrainz_releaseartistid','musicbrainz_release_artist_id','musicbrainz_trackartistid','musicbrainz_track_artist_id','artistid','artist_id','albumartistid','album_artist_id'}
EXTRA_KEYS={'artists','albumartists','artistsort','albumartistsort','artist_sort','album_artist_sort','album_artists','artist_list','albumartist_list','artistlist','albumartistlist','artist_credit','albumartist_credit','artist_credit_name','albumartist_credit_name','tsop','tso2','soar','soaa','album_artist','artist_name','albumartist_name','album_artist_name','artists_sort','album_artists_sort','artists_credit','albumartists_credit'}
EDITOR_KEYS=TAG_KEYS+('composer','comment','grouping','copyright','bpm','language','isrc','lyricist','conductor','organization','originaldate','description','compilation','encodedby','mood','version','catalognumber','barcode')
def tag_norm(key):
    norm=str(key).casefold().replace(' ','_').replace('-','_').removeprefix('txxx:')
    return norm.split(':',2)[2] if norm.startswith('----:com.apple.itunes:') else norm
def artist_extra(key):return v78.category(key) in v78.META_FLAGS
def artist_id(key):return v78.category(key)=="remove_mbid"
IMG_EXT={'.jpg','.jpeg','.png','.webp'}
MAX_ISSUES=200000

def obj(table,ident=1,default=None):
    key='path' if table in ('v7_files','v7_manual') else 'mid' if table=='v7_art' else 'name' if table=='v7_notify' else 'id'
    return v.obj(table,key,ident,default)
def put(table,ident,body):
    key='path' if table in ('v7_files','v7_manual') else 'mid' if table=='v7_art' else 'name' if table=='v7_notify' else 'id'
    with m.db() as c:c.execute(f'INSERT INTO {table}({key},body) VALUES(?,?) ON CONFLICT({key}) DO UPDATE SET body=excluded.body',(ident,json.dumps(body,ensure_ascii=False)))
def settings():
    saved=obj('v7_settings',default={}) or {}
    d=DEFAULT | saved
    if saved.get('missing_title_album') is False:
        for k in ('missing_title','missing_album'):
            if k not in saved:d[k]=False
    if not saved:
        # A write-enabled mount explicitly authorizes safe new-file normalization.
        d['auto_apply']=v.write_enabled()
    elif not saved.get('standard_singles_upgrade'):
        # Upgrade old opt-out defaults (the user explicitly requested standard moves).
        # Do not enable automatic writes if the master was off.
        d['auto_singles']=bool(d['auto_apply'] and d['singles_metadata'])
        d['auto_single_move']=bool(d['auto_apply'] and d['singles_folder'])
    if not d['auto_apply'] and not saved:
        d['auto_singles']=False
        d['auto_single_move']=False
    d['standard_singles_upgrade']=True
    if saved.get('mapping_version',0)<1:
        # Preserve custom mappings, upgrade untouched shipped defaults.
        custom={gr.normalize(k):x for k,x in saved.get('mappings',{}).items() if LEGACY_MAPPING.get(k)!=x}
        d['mappings']=MAPPING | custom
    allowed=set(d['genres'])
    d['mappings']={k:x for k,x in d['mappings'].items() if x in allowed}
    d['genre_combinations']={k:x for k,x in d.get('genre_combinations',{}).items() if x in allowed}
    return d
def state():return obj('v7_runtime','scan',{'status':'never','files':0,'changed':0,'issues':0})
def init_defaults(c,name=None):
    where=' WHERE name=?' if name is not None else ''
    args=(name,) if name is not None else ()
    c.execute('INSERT OR IGNORE INTO community_preferences(name,leaderboard) SELECT name,1 FROM users'+where,args)
    c.execute('INSERT OR IGNORE INTO v4_competition(name,enabled) SELECT name,1 FROM users'+where,args)
def validate_settings(body,base=None):
    d=dict(base or settings())
    for k,val in DEFAULT.items():
        if isinstance(val,bool) and k in body:
            if type(body[k]) is not bool:m.err(400,'Module switches must be true or false.')
            d[k]=body[k]
    if 'missing_title_album' in body:
        for k in ('missing_title','missing_album'):
            if k not in body:d[k]=body['missing_title_album']
    d['missing_title_album']=d['missing_title'] or d['missing_album']
    for k,lo,hi in [('genre_wait_minutes',0,60),('interval_minutes',5,1440),('min_bitrate',32,320),('settle_minutes',10,1440),('full_scan_hours',1,720),('repair_start_hour',0,23),('repair_end_hour',0,23),('repair_workers',1,4)]:
        if k in body:
            if type(body[k]) is not int or not lo<=body[k]<=hi:m.err(400,f'{k} must be between {lo} and {hi}.')
            d[k]=body[k]
    if 'backup_mode' in body:
        if body['backup_mode'] not in ('none','metadata','full'):m.err(400,'Invalid backup policy.')
        d['backup_mode']=body['backup_mode']
    if 'genres' in body:
        g=body['genres']
        if not isinstance(g,list) or not 1<=len(g)<=100 or any(not isinstance(x,str) or not x.strip() or len(x)>60 for x in g):m.err(400,'Provide 1–100 unique genre names.')
        d['genres']=list(dict.fromkeys(x.strip() for x in g))
        if len({gr.normalize(x) for x in d['genres']})!=len(d['genres']):m.err(400,'Genre names must be unique.')
    allowed={x.casefold():x for x in d['genres']}
    if 'mappings' in body:
        if not isinstance(body['mappings'],dict) or len(body['mappings'])>2500:m.err(400,'Invalid genre map.')
        out={}
        for k,val in body['mappings'].items():
            if not isinstance(k,str) or not k.strip() or len(k)>120 or not isinstance(val,str) or val.casefold() not in allowed:m.err(400,'Every mapping must point to an approved genre.')
            out[gr.normalize(k)]=allowed[val.casefold()]
        d['mappings']=out
    else:d['mappings']={k:allowed[val.casefold()] for k,val in d['mappings'].items() if val.casefold() in allowed}
    combinations=body.get('genre_combinations',d.get('genre_combinations',{}))
    if not isinstance(combinations,dict) or len(combinations)>2500:m.err(400,'Invalid learned genre combinations.')
    out={}
    for k,x in combinations.items():
        if not isinstance(k,str) or len(k)>2400 or not isinstance(x,str):m.err(400,'Invalid learned genre combination.')
        try:vals=json.loads(k)
        except ValueError:m.err(400,'Invalid learned genre combination.')
        if not isinstance(vals,list) or not 1<=len(vals)<=20 or not all(isinstance(v,str) and len(v)<=500 for v in vals):m.err(400,'Invalid learned genre combination.')
        if x.casefold() in allowed:out[m.v76.combo_key(vals)]=allowed[x.casefold()]
        elif 'genre_combinations' in body:m.err(400,'Learned genres must be approved.')
    d['genre_combinations']=out
    return d

@m.app.get('/api/v7/settings')
def get_settings(req:Request):
    m.who(req,True)
    return settings()|{'mounted':bool(v.music_root()),'write_enabled':v.write_enabled(),'fanart_key_set':bool(m.v71.fanart_key())}
@m.app.post('/api/v7/settings')
def set_settings(body:dict,req:Request):
    u=m.who(req,True)
    if WORK_LOCK.locked():m.err(409,'Wait for the active maintenance job.')
    d=validate_settings(body)
    if d['auto_apply'] and not d['enabled']:m.err(400,'Enable the metadata engine before automatic repairs.')
    if d['auto_apply'] and not v.write_enabled():m.err(409,'Enable the explicit music write environment option first.')
    if not d['auto_apply']:d['auto_singles']=False;d['auto_single_move']=False
    put('v7_settings',1,d);v.audit(u['name'],'metadata engine settings','V0.7')
    return d

def safe_file(rel):
    if not isinstance(rel,str) or len(rel)>2048:m.err(400,'Invalid path.')
    p=v.safe_path(rel)
    if not p.is_file() or p.suffix.lower() not in v.AUDIO:m.err(404,'Audio file no longer exists.')
    if p.stat().st_nlink>1:m.err(409,'Hardlinked audio requires manual review.')
    return p

def folder_path(rel):
    root=v.music_root()
    if not root:m.err(409,'Mount your library first.')
    if not rel:return root
    if not isinstance(rel,str) or len(rel)>2048:m.err(400,'Invalid folder.')
    parts=Path(rel)
    if parts.is_absolute() or '..' in parts.parts:m.err(400,'Invalid folder.')
    p=root
    for part in parts.parts:
        p=p/part
        if p.is_symlink():m.err(409,'Symbolic links are not supported.')
    if not p.is_dir() or not p.resolve().is_relative_to(root):m.err(404,'Folder unavailable.')
    return p

def signature(p):
    stamp=v.stat_sig(p)
    return [str(stamp[0]),str(stamp[1])]

def file_identity(p):
    st=p.stat()
    return st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns,st.st_nlink

def safe_audio_info(p):
    from mutagen import File
    f=File(p,easy=True)
    if f is None or not getattr(f,'info',None) or not getattr(f.info,'length',0)>0:raise ValueError('Audio header unreadable.')
    t={k:[str(x)[:500] for x in f.get(k,[])][:20] for k in TAG_KEYS}
    tags={k:(vals[0] if vals else '') for k,vals in t.items()}
    raw=f if p.suffix.lower() in ('.flac','.ogg','.opus') else File(p); keys=[]
    for key in (getattr(raw,'tags',None) or {}).keys():
        val=str(key)
        norm=val.casefold().replace(' ','_').replace('-','_')
        if norm.startswith('txxx:'):norm=norm[5:]
        if norm.startswith('----:com.apple.itunes:'):norm=norm.split(':',2)[2]
        if artist_extra(val):
            keys.append(val)
    suffix=p.suffix.lower()
    lossless=suffix in ('.flac','.wav','.aiff','.aif','.ape','.wv') or type(f).__name__.lower()=='mp4' and 'alac' in str(getattr(f.info,'codec','')).lower()
    bitrate=int(getattr(f.info,'bitrate',0) or 0)
    if not bitrate and not lossless:bitrate=int(p.stat().st_size*8/f.info.length)
    return {'tags':tags,'values':t,'extra':keys,'length':round(float(f.info.length),2),'bitrate':round(bitrate/1000),'sample_rate':int(getattr(f.info,'sample_rate',0) or 0),'format':suffix[1:].upper(),'lossless':lossless,'signature':signature(p),'size':p.stat().st_size,'singles_identity':v78.identity_info(raw,t)}

def current_info(p):
    try:return safe_audio_info(p)
    except OSError:raise
    except Exception:return {'error':'Audio headers or tags could not be read. Full audio decode not verified.','signature':signature(p),'size':p.stat().st_size,'format':p.suffix[1:].upper(),'tags':{}}

@lru_cache(maxsize=32)
def approved_map(genres):return {gr.normalize(g):g for g in genres}

def canonical_genre(values,s):
    target,confidence,_=m.v76.genre_decision(values,s)
    return target if confidence=='high' else None

def singleton(p):
    if len(p.relative_to(v.music_root()).parts)!=3 or p.parent.name.casefold()=='singles':return False
    try:return len([x for x in p.parent.iterdir() if x.is_file() and x.suffix.lower() in v.AUDIO and not x.is_symlink()])==1 and not any(x.is_dir() for x in p.parent.iterdir())
    except OSError:return False

def issue(kind,rel,info,detail,**kw):
    return v.issue(kind,rel,detail,tags=info.get('tags',{}),signature=info.get('signature'),repairable=Path(rel).suffix.lower() in v.REPAIRABLE and not info.get('error'),**kw)

def artist_genres():
    return m.v73.cached_artist_hints()

def plan_for(rel,info,s,consensus=None,artist_hints=None,manual_locks=None):
    if info.get('error') or Path(rel).suffix.lower() not in v.REPAIRABLE:return {},[]
    t=info['tags'];values=info['values'];artist=Path(rel).parts[0];changes={}
    locked=(manual_locks.get(rel,{}) if manual_locks is not None else obj('v7_manual',rel,{}) or {})
    for key in ('artist','albumartist'):
        if s['metadata_checks'] and s[key] and values[key]!=[artist]:changes[key]=artist
    if s['metadata_checks'] and s['title_cleanup'] and t['title'] and t['title']!=t['title'].strip():changes['title']=t['title'].strip()
    if (s['genre'] if any(x.strip() for x in values['genre']) else s['missing_genre']) and 'genre' not in locked:
        mapped=canonical_genre(values['genre'],s)
        if not mapped and len([x for x in values['genre'] if x.strip()])<=1 and not any(re.search(r'[;,|/]',x) for x in values['genre']):
            mapped=consensus
            if not mapped and artist_hints:mapped=artist_hints.get(artist.casefold())
        if mapped and values['genre']!=[mapped]:changes['genre']=mapped
    remove=v78.enabled_removals(info['extra'],s) if s['metadata_checks'] else []
    return changes,remove

def job_enqueue(kind,actor,body=None):
    ident=uuid.uuid4().hex;d={'id':ident,'kind':kind,'actor':actor,'status':'queued','created':m.now(),'body':body or {}}
    with JOB_LOCK,m.db() as c:
        if c.execute("SELECT COUNT(*) FROM v7_jobs WHERE json_extract(body,'$.status') IN ('queued','running')").fetchone()[0]>=200:m.err(409,'Maintenance queue is full.')
        if kind=='scan' and c.execute("SELECT 1 FROM v7_jobs WHERE json_extract(body,'$.kind')='scan' AND json_extract(body,'$.status') IN ('queued','running')").fetchone():m.err(409,'A scan is already queued or running.')
        c.execute('INSERT INTO v7_jobs VALUES(?,?)',(ident,json.dumps(d)))
    return d

def scan_library(full=False,apply=False,only=None,refresh=False,new_only=False,artists=None):
    root=v.music_root()
    if not root:m.err(409,'Mount your music library at /music.')
    s=settings();start=m.now();previous=state()
    stats={'status':'running','phase':'Discovering files','phase_done':0,'phase_total':None,'files':0,'total':None,'changed':0,'issues':0,'started':start,'current':'','skipped':0,'repaired':0,'errors':[],'error_count':0,'retained':0,'folders':0,'full':full,'apply':apply,'failure_streak':previous.get('failure_streak',0)}
    put('v7_runtime','scan',stats)
    m.v74.events([('scan','',{'message':'Full scan started' if full else 'Incremental scan started','apply':apply,'new_only':new_only})])
    with m.db() as c:
        old={r[0]:json.loads(r[1]) for r in c.execute('SELECT path,body FROM v7_files')}
        old_issues=[json.loads(r[0]) for r in c.execute('SELECT body FROM v7_issues')]
        pending_auto={r[0] for r in c.execute('SELECT path FROM v73_pending_auto')}
        pending_genre={r[0] for r in c.execute('SELECT path FROM v73_pending_genre')}
        dismissal_rows={r[0]:json.loads(r[1]) for r in c.execute('SELECT id,body FROM v71_dismissed')}
        dismissed=set(dismissal_rows);rediscovered=set()
        manual_locks={r[0]:json.loads(r[1]) for r in c.execute('SELECT path,body FROM v7_manual')}
        move_history=m.v11.provenance(c);genre_memory=m.v11.genre_memory(c)
        release_evidence,prior_moves=m.v131.history(c)
        prior_sources={r["path"] for r in prior_moves.values()}
        dirty={r[0] for r in c.execute("SELECT path FROM v132_dirty")}
        sync_paths=m.v133.active_paths(c)
        rules=m.v12auto.rules(c);retries=m.v12auto.retry_rows(c)
        genre_wait={p:(json.loads(sig),since) for p,sig,since in c.execute('SELECT path,signature,since FROM v12_wait_genre')}
        attempted={r[0] for r in c.execute('SELECT artist FROM v73_genre_attempt WHERE expires>?',(m.now(),))}
    found={};changed_paths=set();folders=defaultdict(list);candidates=[];uncertain_dirs=set();uncertain_files=set();unsafe_folders=set()
    target=set(artists or []) if old and not full else set()
    if any(not isinstance(a,str) or a in ('','.','..') or '/' in a or '\\' in a for a in target):target=set()
    if target:
        # Duplicate keys are case-folded artist folders. Include aliases of the
        # same folder name so localized scans do not lose cross-case candidates.
        folded={a.casefold() for a in target}
        target.update(Path(p).parts[0] for p in old if Path(p).parts[0].casefold() in folded)
        found={p:info for p,info in old.items() if Path(p).parts[0] not in target}
        stats.update(files=len(found),targeted=True,target_artists=len(target))
    last_update=0;activity=[];release_dirs=[]
    def cancelled():return SCAN_CANCEL.is_set()
    def progress(force=False):
        nonlocal last_update
        if force or time.monotonic()-last_update>=0.6:
            stats['elapsed']=max(0,m.now()-start)
            stats['rate']=round(stats['files']/max(1,stats['elapsed']),1)
            put('v7_runtime','scan',stats);last_update=time.monotonic()
            if activity:m.v74.events(activity);activity.clear()
    def finish_cancel():
        stats.update(status='cancelled',message='Scan stopped. Previous index retained until the next completed scan.' if not stats.get('index_saved') else 'Stopped safely after saving the index; completed edits remain recorded.',finished=m.now(),current='')
        return stats
    def relative(p):
        try:return p.relative_to(root).as_posix()
        except ValueError:return '.'
    def record_error(p,e,directory=False):
        rel=relative(p)
        stats['error_count']+=1;stats['skipped']+=1
        if len(stats['errors'])<100:stats['errors'].append({'path':rel,'reason':str(getattr(e,'strerror',None) or e)[:220],'directory':directory})
        if directory:uncertain_dirs.add(rel)
        else:uncertain_files.add(rel);unsafe_folders.add(str(p.parent))
    def walk_error(e):
        p=Path(e.filename) if e.filename else root
        record_error(p,e,True)
    def uncertain(rel):
        return rel in uncertain_files or '.' in uncertain_dirs or any(str(parent) in uncertain_dirs for parent in Path(rel).parents) or str((root/rel).parent) in unsafe_folders
    try:
        # Actually list the root. An existing mount can still be unreadable.
        try:
            with os.scandir(root) as entries:root_entries={e.name:e.is_dir(follow_symlinks=False) for e in entries}
        except OSError as e:
            record_error(root,e,True)
            raise OSError('Cannot read library root. Grant the container UID/GID read and traverse access; a writable mount is not required.')
        for a in target:
            if a in root_entries and not root_entries[a]:record_error(root/a,ValueError('Artist folder is no longer a regular directory'),True)
        walk_roots=[root/a for a in sorted(target) if root_entries.get(a)] if target else [root]
        for directory,dirs,files in __import__('itertools').chain.from_iterable(os.walk(base,followlinks=False,onerror=walk_error) for base in walk_roots):
            if cancelled():return finish_cancel()
            folder=Path(directory);stats['folders']+=1;stats['current']=relative(folder)
            if len(folder.relative_to(root).parts)==2:release_dirs.append(folder)
            keep_dirs=[]
            for d in dirs:
                if d.startswith('.'):continue
                try:
                    if not (folder/d).is_symlink():keep_dirs.append(d)
                except OSError as e:record_error(folder/d,e,True)
            dirs[:]=keep_dirs
            if folder!=root:
                for filename in files:
                    p=folder/filename
                    if filename.startswith('.') or p.suffix.lower() not in v.AUDIO:continue
                    try:
                        if not p.is_symlink():candidates.append(p)
                    except OSError as e:record_error(p,e)
            stats['discovered']=len(candidates);progress()
        if '.' in uncertain_dirs:raise OSError('Cannot traverse library root; previous index retained.')
        stats.update(phase='Reading metadata',phase_done=0,phase_total=len(candidates),total=len(found)+len(candidates));progress(True)
        for i,p in enumerate(candidates,1):
            if cancelled():return finish_cancel()
            rel=relative(p);stats.update(current=rel,phase_done=i)
            try:
                stamp=signature(p)
                # A recently imported file is safe to read only if its signature stays unchanged.
                if not os.access(p,os.R_OK):raise PermissionError('File is not readable')
                info=dict(old[rel]) if rel in old else None
                if info and 'extra' in info:info['extra']=[k for k in info['extra'] if artist_extra(k)]
                if full or rel in dirty or (rel in prior_sources and len(Path(rel).parts)==3) or not info or info.get('signature')!=stamp or (not info.get('error') and info.get('singles_identity',{}).get('version')!=v78.INDEX_VERSION):
                    if not info or info.get('signature')!=stamp:changed_paths.add(rel)
                    info=current_info(p);stats['changed']+=1
                    if not info.get('error'):info.setdefault('singles_identity',{'version':v78.INDEX_VERSION,'group':[]})
                    if old.get(rel,{}).get('repair_signature')==stamp:info['repair_signature']=stamp
                if ((full or rel in changed_paths) and signature(p)!=stamp) or info.get('signature')!=stamp:raise OSError('File changed during scan; retry after import')
                found[rel]=info;folders[p.parent.as_posix()].append(rel);stats['files']+=1
                if rel in changed_paths and (old or previous.get('index_saved')) and not refresh:
                    before=old.get(rel,{}).get('values',{});after=info.get('values',{})
                    changes={k:{'before':before.get(k,[]),'after':after.get(k,[])} for k in after if before.get(k,[])!=after.get(k,[])}
                    activity.append(('changed' if rel in old else 'new',rel,{'message':info.get('error') or ('Existing file changed' if rel in old else 'New audio file detected'),'changes':changes}))
                    if len(activity)>=100:m.v74.events(activity);activity.clear()
            except OSError as e:record_error(p,e)
            progress()
        if not found and stats['error_count']:raise OSError('No readable audio files found; previous index retained. See skipped paths.')
        scan_rows={p:i for p,i in found.items() if not target or Path(p).parts[0] in target}
        stats.update(phase='Checking library consistency',phase_done=0,phase_total=len(scan_rows));progress(True)
        hints,hint_sources=m.v73.library_hints(scan_rows,s)
        unresolved_artists=set()
        issues=[x for x in old_issues if target and Path(x['path']).parts[0] not in target];dups=defaultdict(list);planned=[];new_unknown=set();resolved_genres=set()
        analyzed=0;single_decisions={};folder_catalogs={}
        local_evidence=m.v76.genre_context(((rel,info.get('values',{}).get('genre',[])) for rel,info in scan_rows.items() if not info.get('error')),s) if s['genre_from_library'] else {}
        for path,info in scan_rows.items():m.v131.apply_evidence(path,info,release_evidence)
        catalog_index=release11.catalog_index({Path(p).parts[0] for p,i in scan_rows.items() if release11.release_groups(i) and not release11.singles_folder(p)})
        release_rows=defaultdict(list)
        for path,info in scan_rows.items():
            release11.catalog_hint(info,catalog_index)
            if len(Path(path).parts)>=3:release_rows[release11.scope(path)].append(info)
        for folder,rels in folders.items():
            if cancelled():return finish_cancel()
            if folder in unsafe_folders:continue
            if target and Path(rels[0]).parts[0] not in target:continue
            genres=[canonical_genre(found[r].get('values',{}).get('genre',[]),s) for r in rels]
            known={g for g in genres if g}
            consensus=next(iter(known)) if len(known)==1 and sum(g is not None for g in genres)>=2 and not release11.singles_folder(rels[0],s['singles_aliases']) else None
            majority=Counter(g for g in genres if g).most_common(1)
            preferred=majority[0][0] if len(rels)>=3 and majority and majority[0][1]>=2 and majority[0][1]/len(rels)>=2/3 else None
            try:album_cover=any(p.suffix.lower() in IMG_EXT and p.is_file() and not p.is_symlink() for p in Path(folder).iterdir()) if s['missing_art'] else False
            except OSError as e:
                record_error(Path(folder),e,True);unsafe_folders.add(folder);continue
            for rel in rels:
                if cancelled():return finish_cancel()
                p=root/rel;info=found[rel];t=info['tags']
                analyzed+=1
                stats.update(phase_done=analyzed,issues=len(issues),current=rel)
                progress()
                if info.get('error'):
                    if s['corrupt']:issues.append(issue('corrupted audio',rel,info,info['error']))
                    continue
                evidence=m.v76.context_hint(rel,local_evidence)
                edits,remove=plan_for(rel,info,s,consensus if s['genre_from_library'] else None,hints,manual_locks)
                medium_genre=False
                strip_genre=False
                genre_values=info['values']['genre']
                remembered=genre_memory.get(rel)
                if not genre_values and remembered and remembered[0]==info.get('signature') and s['genre'] and 'genre' not in manual_locks.get(rel,{}):
                    learned=s['genre_combinations'].get(m.v76.combo_key(remembered[1]))
                    if learned in s['genres']:edits['genre']=learned

                if not genre_values and remembered and remembered[0]==info.get('signature') and 'genre' not in manual_locks.get(rel,{}):
                    decision,confidence,_=v77.local_genre(remembered[1],s,evidence,m.v76.genre_decision)
                    if not decision and Path(rel).parts[0].casefold() in hints:
                        decision,confidence,_=v77.local_genre(remembered[1],s,[hints[Path(rel).parts[0].casefold()]],m.v76.genre_decision)
                    # Do not replace remembered ambiguous evidence with an unrelated blank-genre guess.
                    if decision:edits['genre']=decision;medium_genre=confidence=='medium'
                    else:edits.pop('genre',None)
                has_genre=any(x.strip() for x in genre_values)
                genre_enabled=s['genre'] if has_genre else s['missing_genre']
                locked_genre='genre' in manual_locks.get(rel,{})
                if not genre_enabled:edits.pop('genre',None)
                if genre_enabled and not locked_genre and not edits.get('genre') and not canonical_genre(genre_values,s) and not (not genre_values and remembered and remembered[0]==info.get('signature')):
                    target,confidence,source=v77.local_genre(genre_values,s,evidence,m.v76.genre_decision)
                    if not target and s['genre_from_artist'] and hint_sources.get(parts_artist:=Path(rel).parts[0].casefold()) not in (None,'Consistent artist library'):
                        target,confidence,source=v77.local_genre(genre_values,s,[hints[parts_artist]] if parts_artist in hints else [],m.v76.genre_decision)
                    if target:
                        edits['genre']=target;medium_genre=confidence=='medium'
                    elif v77.should_strip(genre_values,s):
                        strip_genre=True
                if strip_genre and apply and new_only and (rel in changed_paths or rel in pending_auto or rel in pending_genre) and m.v12auto.grant_genre_wait(rel,info,s,genre_wait,attempted,m.now()):
                    strip_genre=False;new_unknown.add(rel)
                genre_source='Clear unresolved genre; assign an approved genre later' if strip_genre else 'Local genre evidence or specific approved genre' if medium_genre else 'Recognized approved genre or exact mapping' if canonical_genre(genre_values,s) else 'Album consensus' if consensus and s['genre_from_library'] else hint_sources.get(Path(rel).parts[0].casefold(),'')
                if not strip_genre and not edits.get('genre') and not canonical_genre(info['values']['genre'],s) and (s['missing_genre'] if not any(x.strip() for x in info['values']['genre']) else s['genre']):
                    unresolved_artists.add(Path(rel).parts[0])
                    if (rel in changed_paths and (old or apply) or rel in pending_genre) and s['auto_apply'] and s['genre_enrichment']:
                        new_unknown.add(rel)
                else:resolved_genres.add(rel)
                parts=Path(rel).parts
                canonical_singles=len(parts)>=3 and parts[1].casefold()=='singles'
                inside_singles=release11.singles_folder(rel,s['singles_aliases'])
                tagged_single=t.get('album','').strip().casefold()=='singles'
                siblings=release_rows.get(release11.scope(rel),[info])
                if len(siblings)==1 and not release11.release_types(info) and not inside_singles:info['nested_release']=not singleton(p)
                classification=release11.classify(rel,info,siblings,s['singles_aliases'],s['single_folder_heuristic'])
                if classification=='single' and not inside_singles and not release11.release_types(info):
                    # Only provisional one-file matches need this extra scoped check.
                    # Bound remote reads on a full scan; repair validation repeats it.
                    artist=parts[0]
                    if artist not in folder_catalogs and len(folder_catalogs)<20:
                        folder_catalogs[artist]=release11.catalog_index([artist])
                    release11.folder_catalog_hint(rel,info,folder_catalogs.get(artist,{}))
                    classification=release11.classify(rel,info,siblings,s['singles_aliases'],s['single_folder_heuristic'])
                confirmed=classification=='single'
                if s['singles'] and rel in changed_paths and not refresh and (classification!='album' or tagged_single):
                    activity.append(('release decision',rel,{'message':classification+': '+(', '.join(sorted(release11.release_types(info))) or 'no verified release type'),'release_groups':sorted(release11.release_groups(info)),'catalog':info.get('catalog_release'),'album':t.get('album','')}))
                one_file=bool(s['singles_folder'] and confirmed and not canonical_singles and len(parts)==3)
                occupied=bool(len(parts)==3 and not canonical_singles and (root/parts[0]/'Singles'/parts[-1]).is_file())
                reappeared=bool(rel in prior_sources and occupied)
                collision=bool(one_file and occupied)
                wrong_tag=bool(s['singles_metadata'] and confirmed and info['values']['album']!=['Singles'])
                single_remove=v78.standard_keys(info) if confirmed and s['singles_identity'] else []
                identity_wrong=bool(s['singles_identity'] and confirmed and (single_remove or info['values']['albumartist']!=[parts[0]] or info['values']['artist']!=[parts[0]]))
                restore_album=release11.restore_title(rel,info,siblings,s['singles_aliases']) if tagged_single and s['restore_album_singles'] else ''
                original=m.v11.original_release(rel,info,move_history.get(rel)) if inside_singles and tagged_single and classification=='album' and s['restore_album_singles'] else None
                if original:
                    try:
                        if v.safe_path(original[0]).exists():original=None
                    except (ValueError,OSError,m.HTTPException):original=None
                if original:restore_album=original[1]
                tagged_outside=bool(tagged_single and not canonical_singles and not confirmed)
                misplaced_album=inside_singles and classification=='album'
                unknown_single=classification=='review' and not inside_singles and len(parts)==3 and len(siblings)==1 and not v77.protected_release(info)
                is_single=s['singles'] and (one_file or wrong_tag or identity_wrong)
                historical_review=reappeared and not confirmed
                if s['singles'] and (is_single or tagged_outside or misplaced_album or unknown_single or restore_album or historical_review):
                    reasons=[]
                    if wrong_tag:reasons.append('wrong album tag')
                    if identity_wrong:reasons.append('conflicting Singles metadata')
                    if one_file:reasons.append('wrong folder: Singles alias' if inside_singles else 'wrong folder')
                    if collision:reasons.append('Singles destination occupied')
                    if reappeared:reasons.append('previously consolidated source returned')
                    if historical_review:reasons.append('conflicting or incomplete release evidence')
                    if restore_album:reasons.append('restore original album folder and tag' if original else 'restore original album tag')
                    elif misplaced_album:reasons.append('album track inside Singles — review original release')
                    elif tagged_outside:reasons.append('tagged outside multi-file folder')
                    elif unknown_single:reasons.append('unverified one-file release')
                    suggestion={'album':'Singles'} if confirmed and (wrong_tag or one_file or identity_wrong) else {'album':restore_album} if restore_album else {}
                    if confirmed and suggestion:
                        if s['artist']:suggestion['artist']=parts[0]
                        if s['albumartist']:suggestion['albumartist']=parts[0]
                    if restore_album:detail='Verified prior move: restore original album folder and title.' if original else 'Album/EP evidence: restore the original release title; do not move into Singles.'
                    elif misplaced_album:detail='Album/EP evidence inside Singles. Original release must be verified before restoring its path.'
                    elif unknown_single:detail='One file is not proof of a single. Confirm release type before moving.'
                    elif tagged_outside:detail='Release type uncertain; no automatic move or retag.'
                    else:detail=('Remove conflicting album identifiers. ' if identity_wrong else '')+('Confirmed single outside Artist/Singles. ' if one_file else '')+('Album tag must be Singles.' if wrong_tag else '')
                    if historical_review:detail='A previously moved source returned, but current release evidence is not safe to consolidate. Review the original and Singles copy.'
                    if collision:detail+=' Destination already exists; compare decoded audio, quarantine identical copy or preserve different audio under an alternate name.'
                    ident=v.issue_id('missed singles',rel)
                    if ident in dismissed and (dismissal_rows[ident].get('standard_version')!=v78.INDEX_VERSION or (one_file and inside_singles and not dismissal_rows[ident].get('single_move')) or (collision and (not dismissal_rows[ident].get('single_collision') or dismissal_rows[ident].get('signature')!=info['signature']))):
                        dismissed.discard(ident);rediscovered.add(ident)
                    issues.append(issue('missed singles',rel,info,detail.strip(),suggested=suggestion,remove=single_remove,single_collision=collision,reappeared=reappeared,single_reason='wrong folder and album tag' if set(reasons)=={'wrong folder','wrong album tag'} else ' + '.join(reasons),single_move=one_file,single_wrong_tag=wrong_tag,single_group=identity_wrong,restore_album=bool(restore_album),restore_destination=original[0] if original else '',review_single=not confirmed and not restore_album,standard_version=v78.INDEX_VERSION))
                if len(parts)==3 and not canonical_singles and (len(siblings)==1 or reappeared or confirmed):
                    action='protected' if classification=='album' else 'review' if not confirmed else 'eligible' if (one_file or wrong_tag or identity_wrong) else 'clean'
                    if not s['singles']:action='disabled'
                    elif v.issue_id('missed singles',rel) in dismissed:action='blocked'
                    elif m.v12auto.effective(rel,rules).get('exclude') or m.v12auto.effective(rel,rules).get('singles') is False:action='blocked'
                    elif confirmed and one_file and (m.v12auto.effective(rel,rules).get('move') is False or not s['auto_single_move']):action='blocked'
                    elif confirmed and manual_locks.get(rel,{}).get('album','Singles')!='Singles':action='blocked'
                    single_decisions[rel]={'path':rel,'classification':classification,'types':sorted(release11.release_types(info)),'catalog':info.get('catalog_release'),'collision':occupied,'reappeared':reappeared,'action':action,'checked':m.now()}
                genre_mismatch=bool(s['album_genre_consistency'] and preferred and t['genre'] and t['genre']!=preferred and not manual_locks.get(rel,{}).get('genre') and not release11.singles_folder(rel,s['singles_aliases']))
                genre_kind='missing genres' if not any(x.strip() for x in info['values']['genre']) else 'incorrect genres'
                genre_enabled=s['missing_genre'] if genre_kind=='missing genres' else s['genre']
                invalid=not t['genre'].strip() or t['genre'] not in s['genres'] or len(info['values']['genre'])>1
                if genre_enabled and invalid:
                    issues.append(issue(genre_kind,rel,info,'Genre is empty.' if genre_kind=='missing genres' else 'Genre outside approved list or multiple values.',suggested={'genre':edits['genre']} if 'genre' in edits else {},genre_source=genre_source if 'genre' in edits or strip_genre else '',suggested_clear=['genre'] if strip_genre else [],genre_values=info['values']['genre'],genre_confidence='medium' if medium_genre else 'high' if edits.get('genre') else 'review'))
                elif genre_mismatch:
                    issues.append(issue('inconsistent genres',rel,info,'Genre differs from the dominant approved album genre.',suggested={'genre':preferred},genre_source='Album majority; review recommended'))
                if s['metadata_checks'] and (any(k!='genre' for k in edits) or remove or any(s['missing_'+k] and not t[k] for k in ('title','album'))):
                    ident=v.issue_id('metadata',rel)
                    if ident in dismissed and set(remove)-set(dismissal_rows[ident].get('remove',[])):
                        dismissed.discard(ident);rediscovered.add(ident)
                    meta_detail=[]
                    for key,val in edits.items():
                        if key!='genre':meta_detail.append(key+': '+(' · '.join(info['values'].get(key,[])) or '(missing)')+' → '+val)
                    if remove:meta_detail.append('Remove redundant fields: '+', '.join(remove))
                    meta_detail.extend('Missing '+k for k in ('title','album') if s['missing_'+k] and not t[k])
                    issues.append(issue('metadata',rel,info,'; '.join(meta_detail) or 'Metadata review.',suggested={k:val for k,val in edits.items() if k!='genre'},remove=remove,missing_fields=[k for k in ('title','album') if s['missing_'+k] and not t[k]],remove_flags=sorted({v78.category(k) for k in remove})))
                if s['quality'] and not info['lossless'] and 0<info['bitrate']<s['min_bitrate']:
                    issues.append(issue('low quality',rel,info,f"{info['bitrate']} kbps below your {s['min_bitrate']} kbps threshold.",quality={k:info[k] for k in ('bitrate','sample_rate','format','size')}))
                if s['missing_art'] and not album_cover:
                    if 'embedded_art' not in info:
                        try:info['embedded_art']=v.has_art(p)
                        except Exception:info['embedded_art']=False
                    if not info['embedded_art']:issues.append(issue('missing artwork',rel,info,'No local cover or embedded artwork detected.'))
                if s['duplicates'] and t['title']:
                    dups[(Path(rel).parts[0].casefold(),t['title'].casefold(),round(info['length']))].append(rel)
                if medium_genre and not s['genre_auto_context']:edits.pop('genre',None)
                rule=m.v12auto.effective(rel,rules)
                if v.issue_id('metadata',rel) in dismissed:edits={k:val for k,val in edits.items() if k=='genre'};remove=[]
                if v.issue_id(genre_kind,rel) in dismissed:edits.pop('genre',None);strip_genre=False
                edits={k:x for k,x in edits.items() if s.get('autofix_'+('missing_genre' if k=='genre' and genre_kind=='missing genres' else 'title_cleanup' if k=='title' else k),True)}
                remove=v78.enabled_removals(remove,s,auto=True)
                strip_genre=strip_genre and s['autofix_genre']
                if apply and only not in ('metadata','singles') and s['genre' if has_genre else 'missing_genre'] and s['autofix_genre' if has_genre else 'autofix_missing_genre'] and rule.get('genre') in s['genres'] and 'genre' not in manual_locks.get(rel,{}) and v.issue_id(genre_kind,rel) not in dismissed:
                    if info['values']['genre']!=[rule['genre']]:edits['genre']=rule['genre']
                    strip_genre=False
                restore_auto=bool(restore_album and s['singles'] and s['autofix_restore_album_singles'] and v.issue_id('missed singles',rel) not in dismissed and only not in ('genre','metadata') and manual_locks.get(rel,{}).get('album','Singles')=='Singles')
                if apply and (not new_only or rel in changed_paths or rel in pending_auto or rel in pending_genre or rel in dirty or rel in retries or restore_auto or is_single and confirmed) and (edits or remove or strip_genre or restore_auto or is_single and (s['auto_singles'] or s['autofix_singles_identity'] or s['auto_single_move'])) and (not only or only in ('all','genre','metadata','singles')):
                    if only=='genre':edits={k:x for k,x in edits.items() if k=='genre'};remove=[]
                    elif only=='metadata':edits={k:x for k,x in edits.items() if k!='genre'};strip_genre=False
                    elif only=='singles':edits={};remove=[];strip_genre=False
                    if restore_auto:edits['album']=restore_album
                    fix_single=bool(is_single and confirmed and v.issue_id('missed singles',rel) not in dismissed and ((wrong_tag and s['auto_singles']) or (identity_wrong and s['autofix_singles_identity']) or (one_file and s['auto_single_move'])) and only not in ('genre','metadata') and manual_locks.get(rel,{}).get('album','Singles')=='Singles')
                    move=bool(fix_single and one_file and s['auto_single_move']) or bool(restore_auto and original)
                    if fix_single:
                        edits['album']='Singles'
                        for k in ('artist','albumartist'):
                            if s[k] and s['autofix_'+k]:edits[k]=Path(rel).parts[0]
                    group=bool(fix_single and s['singles_identity'] and (identity_wrong or wrong_tag or move))
                    if group:
                        edits.update(artist=parts[0],albumartist=parts[0])
                        remove=sorted(set(remove+single_remove))
                    if edits or remove or move or group or strip_genre:planned.append({'path':rel,'signature':info['signature'],'changes':edits,'remove':remove,'move':move,'single_group':group,'restore_album':restore_auto,'restore_destination':original[0] if restore_auto and original else '', 'clear':['genre'] if strip_genre else []})
        # Release IDs are normalized only across a coherent album folder.
        album_issues=m.v8.release_conflicts(scan_rows,s,uncertain)
        issues.extend(album_issues)
        if apply and s['auto_apply'] and only not in ('genre','singles'):
            by_path={p['path']:p for p in planned}
            active_scopes={r['release_scope'] for r in album_issues} if not new_only else {'/'.join(Path(p).parts[:2]) for p in set(changed_paths)|set(pending_auto)}
            for row in album_issues:
                if row['id'] in dismissed or row['release_scope'] not in active_scopes:continue
                if not (s['split_albums'] and s['autofix_split_albums'] and row['release_conflict'] or s['remove_album_ids'] and s['autofix_remove_album_ids']):continue
                if row['path'] in by_path:
                    plan=by_path[row['path']]
                    if plan.get('move') or plan.get('single_group'):continue
                    plan['remove']=sorted(set(plan['remove']+row['remove']));plan['split_album']=True
                else:
                    plan={'path':row['path'],'signature':row['signature'],'changes':{},'remove':row['remove'],'move':False,'split_album':True,'clear':[]}
                    planned.append(plan);by_path[row['path']]=plan
        planned=[p for plan in planned if plan['path'] not in sync_paths and (p:=m.v12auto.filter_plan(plan,m.v12auto.effective(plan['path'],rules),found[plan['path']],s)) is not None]
        for matches in dups.values():
            if len(matches)>1:
                matches=sorted(matches,key=lambda r:(not found[r]['lossless'], -found[r]['bitrate'],r))
                for rel in matches[1:]:
                    issues.append(issue('duplicates',rel,found[rel],'Same artist, title and approximate duration. Verify this is not another version.',matches=matches[:20],comparison=[{'path':x,'bitrate':found[x]['bitrate'],'format':found[x]['format'],'size':found[x]['size'],'length':found[x]['length'],'lossless':found[x]['lossless']} for x in matches[:20]]))
        # Retain prior index and issues for inaccessible branches, unstable files, and incomplete folders.
        # Never manufacture a single/consensus from an incomplete folder.
        retained={rel:info for rel,info in old.items() if uncertain(rel) and rel not in found}
        found.update(retained)
        stats['retained']=len(retained)
        preserved={x['id']:x for x in old_issues if uncertain(x['path'])}
        preserved.update({x['id']:x for x in issues if not uncertain(x['path'])})
        issues=list(preserved.values())
        if len(issues)>MAX_ISSUES:raise ValueError('Issue limit reached.')
        if cancelled():return finish_cancel()
        stats.update(phase='Saving library index',phase_total=None,phase_done=0);progress(True)
        with m.db() as c:
            c.executemany('DELETE FROM v7_files WHERE path=?',[(k,) for k in old.keys()-found.keys()])
            missing=[(k,) for k in old.keys()-found.keys()]
            c.executemany('DELETE FROM v12_retries WHERE path=?',missing)
            c.executemany('DELETE FROM v12_wait_genre WHERE path=?',missing)
            c.executemany('DELETE FROM v73_pending_auto WHERE path=?',missing)
            planned_paths={p['path'] for p in planned}
            if apply:c.executemany('DELETE FROM v12_wait_genre WHERE path=?',[(k,) for k in resolved_genres if k not in new_unknown and k in genre_wait and k not in planned_paths and (canonical_genre(found[k].get('values',{}).get('genre',[]),s) or 'genre' in manual_locks.get(k,{}))])

            c.executemany('INSERT INTO v7_files VALUES(?,?) ON CONFLICT(path) DO UPDATE SET body=excluded.body',[(k,json.dumps(x)) for k,x in found.items() if k not in old or k in changed_paths or old[k]!=x])
            c.executemany('DELETE FROM v71_dismissed WHERE id=?',[(k,) for k in rediscovered])
            prev_issues={x['id']:x for x in old_issues};new_issues={x['id']:x for x in issues}
            c.executemany('DELETE FROM v7_issues WHERE id=?',[(k,) for k in prev_issues.keys()-new_issues.keys()])
            c.executemany('INSERT INTO v7_issues VALUES(?,?) ON CONFLICT(id) DO UPDATE SET body=excluded.body',[(k,json.dumps(x)) for k,x in new_issues.items() if prev_issues.get(k)!=x])
            if not apply and s['auto_apply'] and s['enabled']:
                auto_singles={x['path'] for x in issues if x['kind']=='missed singles' and not x.get('review_single') and x['id'] not in dismissed and (not target or Path(x['path']).parts[0] in target) and not m.v12auto.effective(x['path'],rules).get('exclude') and m.v12auto.effective(x['path'],rules).get('singles') is not False and ((x.get('single_move') and s['auto_single_move'] and m.v12auto.effective(x['path'],rules).get('move') is not False) or x.get('single_wrong_tag') and s['auto_singles'] or x.get('single_group') and s['autofix_singles_identity']) and manual_locks.get(x['path'],{}).get('album','Singles')=='Singles'}
                changes=changed_paths if not refresh and old and s['watch_changes'] else set()
                c.executemany('INSERT OR IGNORE INTO v73_pending_auto(path) VALUES(?)',[(k,) for k in changes|auto_singles if k in found])
            c.executemany('DELETE FROM v132_dirty WHERE path=?',[(k,) for k in dirty if not uncertain(k) and (not target or Path(k).parts[0] in target)])
            # Remove stale decisions from this scan scope, then record refreshed ones.
            prior_decisions=[p for p, in c.execute('SELECT path FROM v132_single_decisions')]
            c.executemany('DELETE FROM v132_single_decisions WHERE path=?',[(p,) for p in prior_decisions if not uncertain(p) and (not target or Path(p).parts[0] in target) and p not in single_decisions])
            c.executemany('INSERT OR REPLACE INTO v132_single_decisions VALUES(?,?)',[(p,json.dumps(d)) for p,d in single_decisions.items()])
            c.executemany('INSERT OR IGNORE INTO v73_pending_genre(path) VALUES(?)',[(k,) for k in new_unknown])
            c.executemany('DELETE FROM v73_pending_genre WHERE path=?',[(k,) for k in pending_genre if (k in resolved_genres and k not in new_unknown and apply) or k not in found and not uncertain(k)])
            if apply:
                c.executemany('INSERT OR IGNORE INTO v73_pending_auto(path) VALUES(?)',[(p['path'],) for p in planned])
                planned_paths={p['path'] for p in planned}
                if only in (None,'all'):
                    resolved=[(k,) for k in pending_auto|set(retries) if k not in planned_paths and not uncertain(k) and (not target or Path(k).parts[0] in target)]
                    c.executemany('DELETE FROM v73_pending_auto WHERE path=?',resolved)
                    c.executemany('DELETE FROM v12_retries WHERE path=?',resolved)
        if activity:m.v74.events(activity);activity.clear()
        if s['genre_enrichment'] and s['genre_from_artist']:
            m.v73.queue_enrichment(unresolved_artists)
        put('v7_runtime','scan-config',{'value':json.dumps(s,sort_keys=True)})
        stats.update(index_saved=True,status='partial' if stats['error_count'] else 'complete',issues=count_issues(),counts=issue_counts(),finished=m.now(),current='',elapsed=m.now()-start)
        if stats['error_count']:
            stats.update(message='Partial scan. Prior records for inaccessible paths retained; automatic writes deferred until a clean scan.',failure_streak=previous.get('failure_streak',0)+1)
        else:stats['failure_streak']=0
        # A preview only updates findings and snapshots; automatic writes run below.
        folder_rows=[]
        if not stats['error_count']:
            folder_rows=m.v8.scan_folders(root,release_dirs,s,target)
            try:m.v8.record_scan(found,old,stats)
            except Exception:LOG.exception('Could not save daily library snapshot')
        if apply and new_only and not m.v73.repair_allowed(s):stats['deferred']=len(planned);stats['message']='Automatic repair window closed; new-file repairs remain queued.'
        if apply and s['enabled'] and s['auto_apply'] and v.write_enabled() and not stats['error_count'] and (not new_only or m.v73.repair_allowed(s)):
            stats.update(status='running',phase='Applying automatic repairs',phase_done=0,phase_total=len(planned));progress(True)
            m.v12auto.drain(planned,stats,progress,retries if new_only else {},s,priority=(changed_paths|set(pending_auto)) if s['prioritize_imports'] else set())
            if cancelled():return finish_cancel()
            if s['empty_folders'] and s['auto_empty_folders'] and only not in ('genre','metadata','singles') and not cancelled():
                for row in folder_rows[:250]:
                    if cancelled():break
                    try:
                        if m.v12auto.effective(row['path'],rules).get('exclude'):continue
                        m.v8.cleanup_one(row,'automatic tagger');stats['folders_removed']=stats.get('folders_removed',0)+1
                    except Exception as e:
                        if 'Lidarr queue' in str(getattr(e,'detail',e)):break
            if stats['repaired'] or stats.get('partial_metadata'):
                # Keep original scan metrics while refreshing issue records after writes.
                stats.update(phase='Refreshing repaired files',phase_total=None);progress(True)
                try:
                    refreshed=scan_library(full=False,apply=False,refresh=True,artists=sorted({Path(p['path']).parts[0] for p in planned}))
                    stats['counts']=refreshed.get('counts',{});stats['issues']=refreshed.get('issues',0)
                    if refreshed['status'] in ('partial','cancelled'):stats.update(status=refreshed['status'],message=refreshed.get('message'),errors=refreshed.get('errors',[]),failure_streak=refreshed.get('failure_streak',0))
                except Exception:stats['refresh_warning']='Repair completed; re-scan to refresh issue list.'
            if stats['status']=='running':stats['status']='complete'
            stats['issues']=count_issues();stats['counts']=issue_counts()
        if not refresh and stats['status']=='complete':
            m.v13.finish_import_scan(changed_paths,found,planned)
        if full and stats['status']=='complete':
            put('v7_runtime','last-full',{'ts':m.now()});m.v132.complete_full()
        stats.update(phase='Finished',finished=m.now(),current='',elapsed=m.now()-start,phase_total=None)
        return stats
    except Exception as e:
        stats.update(status='failed',message=str(getattr(e,'detail',e))[:250],finished=m.now(),failure_streak=previous.get('failure_streak',0)+1);raise
    finally:
        if activity:m.v74.events(activity)
        put('v7_runtime','scan',stats)
        m.v74.events([('scan','',{'message':stats.get('message') or 'Scan '+stats['status'],'files':stats['files'],'changed':len(changed_paths),'repaired':stats['repaired'],'status':stats['status']})])

def issue_counts():
    with m.db() as c:return m.v72.active_counts(c)

def log_deferred(path,reason):
    m.v74.events([('deferred',path,{'message':reason})])
    # Keep a bounded, deduplicated list instead of one failed job per file.
    with m.db() as c:
        row=c.execute("SELECT body FROM v7_runtime WHERE id='deferred'").fetchone()
        d=json.loads(row[0]) if row else {}
        d[path]={'path':path,'reason':reason,'ts':m.now(),'attempts':d.get(path,{}).get('attempts',0)+1}
        d=dict(sorted(d.items(),key=lambda x:x[1]['ts'],reverse=True)[:200])
        c.execute("INSERT INTO v7_runtime VALUES('deferred',?) ON CONFLICT(id) DO UPDATE SET body=excluded.body",(json.dumps(d),))

def count_issues():
    return sum(issue_counts().values())

def guard(p,initial=False):
    if not v.write_enabled():m.err(409,'Read-only mode. Use /music:rw and MUSIC_LIBRARY_WRITE_ENABLED=true to enable edits.')
    s=settings()
    if time.time()-p.stat().st_mtime<s['settle_minutes']*60:
        # A verified, unchanged Requestarr replacement is not a new download.
        # Never bypass settling for externally changed files. Publication still
        # requires a fresh Lidarr guard and the original signature.
        rel=p.relative_to(v.music_root()).as_posix();indexed=obj('v7_files',rel,{}) or {}
        if indexed.get('repair_signature')!=signature(p):m.err(409,'File has not settled after import.')
    if s['protect_imports']:m.v12auto.import_guard(p,initial)

def validate_changes(changes,editor=False):
    keys=EDITOR_KEYS if editor else TAG_KEYS
    if not isinstance(changes,dict) or len(changes)>len(keys):m.err(400,'Invalid tag changes.')
    s=settings()
    for key,val in changes.items():
        if key not in keys or not isinstance(val,str) or not val.strip() or len(val)>300 or any(ord(c)<32 for c in val):m.err(400,'Invalid tag value.')
        if key=='genre' and val not in s['genres']:m.err(400,'Choose an approved genre.')
    return changes

def inspect_plan(body):
    p=safe_file(body.get('path'));identity=file_identity(p);info=current_info(p)
    if file_identity(p)!=identity:m.err(409,'Source changed during metadata inspection.')
    rel=p.relative_to(v.music_root());m.v131.live_evidence(str(rel),info)
    if info.get('error') or p.suffix.lower() not in v.REPAIRABLE:m.err(409,'File format or headers do not support safe metadata edits.')
    signature=body.get('signature')
    if signature is not None and signature!=info['signature']:m.err(409,'File changed since review. Reload.')
    editor=body.get('editor') is True
    changes=validate_changes(body.get('changes',{}),editor)
    clear=body.get('clear',[])
    if not isinstance(clear,list) or len(clear)>len(EDITOR_KEYS) or any(not isinstance(k,str) or k not in EDITOR_KEYS or k in changes for k in clear) or clear and not editor and (clear!=['genre'] or not settings()['genre_strip_unresolved'] or not v77.should_strip(info['values']['genre'],settings()) or canonical_genre(info['values']['genre'],settings())):m.err(400,'Invalid tag clearing selection.')
    raw_edits=body.get('raw_edits',{})
    if raw_edits and not editor:m.err(400,'Custom tags require the metadata editor.')
    if any(v78.old_custom(k) and val for k,val in raw_edits.items()):m.err(400,'Requestarr IDs are retired; no new ones may be written.')
    if raw_edits:
        raw_before=m.v76.inspect_raw(p,raw_edits)
        info['values'].update({'Raw: '+k:x for k,x in raw_before.items()})
    if editor:
        extended=m.v76.editor_values(p)
        if not set(changes).union(clear)<=set(extended['editable']):m.err(409,'Selected field is not supported in this format.')
        info['values'].update(extended['values']);info['tags'].update({k:vals[0] if vals else '' for k,vals in extended['values'].items()})
    learn=body.get('learn_genre') is True
    learn_values=[]
    if learn:
        learn_values=m.v13.learning_source(p.relative_to(v.music_root()),info['signature'],info['values'].get('genre',[]))
        if not learn_values or len(learn_values)>20 or any(len(x)>500 for x in learn_values) or len(m.v76.combo_key(learn_values))>2400 or (len(learn_values)==1 and learn_values[0] in settings()['genres']) or 'genre' not in changes:m.err(400,'Learning requires original unapproved genre values and an approved replacement.')
    remove=body.get('remove',[])
    if not isinstance(remove,list) or len(remove)>160 or not all(isinstance(x,str) for x in remove):m.err(400,'Invalid extra fields.')
    conf=settings();rel=p.relative_to(v.music_root());move=body.get('move') is True
    inside=len(rel.parts)>=3 and rel.parts[1].casefold()=='singles'
    tagged=info.get('tags',{}).get('album','').casefold()=='singles'
    restoration=body.get('restore_album') is True
    single_group=body.get('single_group') is True or (move and conf['singles_identity'] and not restoration)
    restore_destination='';single_proof=''
    if single_group or move or restoration:
        if len(rel.parts)<3:m.err(409,'Release folder unavailable.')
        # Verify release metadata and current folder evidence again before writing.
        release11.catalog_hint(info,release11.catalog_index([rel.parts[0]]) if release11.release_groups(info) else {})
        siblings=[info] if inside or singleton(p) else release11.read_scope(rel,v.music_root(),lambda f:m.v131.live_evidence(str(f.relative_to(v.music_root())),current_info(f)),v.AUDIO)
        if not inside and not singleton(p):info['nested_release']=True
        classification=release11.classify(rel,info,siblings,conf['singles_aliases'],conf['single_folder_heuristic'])
        if classification=='single' and not inside and not release11.release_types(info) and not release11.singles_folder(rel,conf['singles_aliases']):
            release11.folder_catalog_hint(rel,info,release11.catalog_index([rel.parts[0]]))
            classification=release11.classify(rel,info,siblings,conf['singles_aliases'],conf['single_folder_heuristic'])
        if classification=='single' and not inside and not release11.singles_folder(rel,conf['singles_aliases']) and not release11.release_types(info):single_proof='standalone folder corroborated'
        if restoration:
            expected=release11.restore_title(rel,info,siblings,conf['singles_aliases'])
            if move and inside:
                with m.db() as c:history=m.v11.provenance(c)
                original=m.v11.original_release(str(rel),info,history.get(str(rel)))
                if original and body.get('restore_destination')==original[0]:
                    restore_destination,expected=original
            if not conf['restore_album_singles'] or not tagged or not expected or changes.get('album')!=expected or (move and not restore_destination) or single_group:m.err(409,'Original album cannot be safely verified.')
        elif classification!='single':m.err(409,'Not a confirmed single release; review the original release first.')
    if single_group and not conf['singles_identity']:m.err(409,'Singles metadata cleanup is disabled.')
    if move and not restoration and (inside or len(rel.parts)!=3):m.err(409,'Only confirmed single releases outside Singles can be moved.')
    split_album=body.get('split_album') is True
    if split_album and (not (conf['split_albums'] or conf['remove_album_ids']) or release11.singles_folder(rel,conf['singles_aliases']) or tagged or move or single_group or len(rel.parts)<3):m.err(409,'Regular album ID cleanup is disabled or this is not a regular album.')
    allowed=set(info.get('extra',[]))
    if split_album:allowed.update(m.v8.release_keys(info))
    if single_group:allowed.update(v78.standard_keys(info))
    if not set(remove)<=allowed:m.err(400,'Only detected unwanted fields may be removed.')
    if single_group:
        if changes.get('album','Singles').casefold()!='singles':m.err(400,'Singles grouping requires the Singles album title.')
        changes=dict(changes)|{'album':'Singles','artist':rel.parts[0],'albumartist':rel.parts[0]}
        remove=sorted(set(remove+v78.standard_keys(info)))
    # The old ID is only removed, never written, even if an old plan is replayed.
    if single_group:
        remove=sorted(set(remove+info.get('singles_identity',{}).get('custom',[])))
    dest=p
    if move and restore_destination:
        dest=v.safe_path(restore_destination)
        if dest.exists():m.err(409,'Original album path occupied. Review first.')
    elif move:
        changes={'artist':rel.parts[0],'albumartist':rel.parts[0]}|changes|{'album':'Singles'}
        dest=v.safe_path(str(Path(rel.parts[0])/'Singles'/p.name))
        if dest.exists() and not conf['resolve_single_collisions']:m.err(409,'Destination exists. Review duplicate first.')
    if not changes and not remove and not move and not clear and not raw_edits:m.err(400,'No changes selected.')
    if remove:
        from mutagen import File
        raw=File(p)
        for key in remove:
            if key in raw:info['values']['Removed: '+key]=v77._text(raw[key])
    return {'path':str(rel),'signature':info['signature'],'source_identity':identity,'current':info['tags'],'current_values':info['values'],'changes':changes,'remove':remove,'move':move,'destination':str(dest.relative_to(v.music_root())),'learn_genre':learn,'learn_values':learn_values,'editor':editor,'clear':clear,'raw_edits':raw_edits,'single_group':single_group,'split_album':split_album,'restore_album':restoration,'restore_destination':restore_destination,'group_value':None,'single_proof':single_proof,'release_groups':sorted(release11.release_groups(info))}

def digest_file(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def mark_changed(rel,dest=None,verified=None):
    with m.db() as c:
        for x in set([rel,dest or rel]):
            c.execute('DELETE FROM v7_files WHERE path=?',(x,));c.execute('DELETE FROM v73_pending_auto WHERE path=?',(x,));c.execute('DELETE FROM v73_pending_genre WHERE path=?',(x,))
            # Retain unrelated findings for an in-place edit until rechecking.
            if verified is None or (dest is not None and rel!=dest):
                c.execute("DELETE FROM v7_issues WHERE json_extract(body,'$.path')=?",(x,))
        m.v132.mark_dirty(c,rel,dest)

        if verified is not None:c.execute('INSERT INTO v7_files(path,body) VALUES(?,?)',(dest or rel,json.dumps(verified,ensure_ascii=False)))

def repair(body,actor,manual=True):
    active=m.v133.locked(body.get('path'))
    if active:m.err(409,'File is queued for Navidrome-synchronized relocation.')
    plan=inspect_plan(body)
    if body.get('signature')!=plan['signature']:m.err(409,'Preview the current file first.')
    if plan['move'] and settings()['nav_move_sync']:return m.v133.stage(plan,actor,manual)
    return _repair(plan,actor,manual)

def _repair(plan,actor,manual=True,stage_id=None,move_stage=False,force_full=False):
    from mutagen import File
    p=safe_file(plan['path']);source_identity=tuple(plan['source_identity']);guard(p,initial=True);fileops.check_parent(p);dest=v.safe_path(plan['destination']);rid=stage_id or uuid.uuid4().hex
    if plan['move'] and not plan.get('restore_album') and dest.exists():
        if not settings()['resolve_single_collisions']:m.err(409,'Destination exists. Review duplicate first.')
        dest,kind,keep_stamp=m.v131.collision_target(p,dest,plan)
        if kind=='identical':return m.v131.quarantine_identical(plan,actor,dest,keep_stamp)
        plan['destination']=str(dest.relative_to(v.music_root()));plan['collision']='alternate'
    folder=m.DATA/'v7-repair-backups';folder.mkdir(mode=0o700,exist_ok=True)
    mode='full' if force_full else m.v73.backup_mode(plan['path'],plan['move'] or move_stage,settings())
    backup=folder/(rid+('.tags.json' if mode=='metadata' else p.suffix)) if mode!='none' else None
    tmp=p.parent/('.mr7-'+rid+p.suffix)
    size=p.stat().st_size
    if shutil.disk_usage(p.parent).free<size or mode=='full' and shutil.disk_usage(folder).free<size:m.err(409,'Insufficient space for backup and copy.')
    record=plan|{'id':rid,'backup':backup.name if backup else None,'backup_mode':mode,'backup_bytes':0,'actor':actor,'ts':m.now(),'status':'prepared','old_manual':obj('v7_manual',plan['path'],{})}
    published=False;stage='creating repair backup'
    active={'status':'running','actor':actor,'path':plan['path'],'destination':plan['destination'],'before':{k:plan['current_values'].get(k,[]) for k in list(plan['changes'])+plan['clear']+['Raw: '+k for k in plan['raw_edits']]},'changes':plan['changes']|{k:'' for k in plan['clear']}|{'Raw: '+k:x for k,x in plan['raw_edits'].items()},'remove':plan['remove'],'started':m.now(),'stage':stage}
    def live(stage):
        active['stage']=stage;m.v76.live_repair(rid,active)
        if stage=='creating repair backup':put('v7_runtime','active-repair',active)
    live(stage)
    try:
        if mode=='full':
            fileops.copy_file(p,backup)
            record['backup_sha256']=digest_file(backup)
        elif mode=='metadata':
            from mutagen.flac import FLAC
            audio=FLAC(p)
            snapshot=json.dumps({'tags':list(audio.tags) if audio.tags is not None else None},ensure_ascii=False).encode()
            if len(snapshot)>16*1024*1024:m.err(409,'Metadata is unusually large; use full backup or no backup.')
            if shutil.disk_usage(folder).free<len(snapshot):m.err(409,'Insufficient space for metadata backup.')
            backup.write_bytes(snapshot);record['backup_sha256']=digest_file(backup)
        if backup:record['backup_bytes']=backup.stat().st_size
        stage='preparing temporary audio copy';live(stage)
        record['permissions']=fileops.copy_file(p,tmp)
        if (mode=='full' and digest_file(tmp)!=record['backup_sha256']) or signature(p)!=plan['signature'] or file_identity(p)!=source_identity:raise ValueError('Backup integrity or source verification failed.')
        put('v7_repairs',rid,record)
        stage='editing temporary audio metadata';live(stage)
        raw=File(tmp)
        for key in plan['remove']:
            if key in raw:del raw[key]
        if plan['raw_edits']:m.v76.apply_raw(raw,tmp,plan['raw_edits'])
        if plan['remove'] or plan['raw_edits']:raw.save()
        easy=File(tmp,easy=True)
        if easy.tags is None:easy.add_tags()
        for key in plan['clear']:
            if key in easy:del easy[key]
        for key,val in plan['changes'].items():easy[key]=[val]
        if plan['changes'] or plan['clear']:easy.save()
        if (plan['move'] or move_stage) and not plan.get('restore_album'):
            cover=v78.preserve_sidecar(p,tmp,v.has_art)
            if cover:record['embedded_source_cover']=cover
        stage='verifying temporary audio metadata';live(stage)
        verified=safe_audio_info(tmp)
        if plan['editor']:
            actual=m.v76.editor_values(tmp)['values']
        else:actual=verified['values']
        after_raw=File(tmp)
        after_keys={str(k).casefold() for k in v78.raw_keys(after_raw)}
        if any(k.casefold() in after_keys for k in plan['remove']):raise ValueError('Removed metadata still present.')
        if plan['single_group'] and (v78.standard_keys(verified) or verified['values']['album']!=['Singles'] or any(verified['values'][k]!=[Path(plan['path']).parts[0]] for k in ('artist','albumartist'))):raise ValueError('Standard Singles metadata verification failed.')
        if plan['raw_edits'] and not m.v76.verify_raw(tmp,plan['raw_edits']):raise ValueError('Custom tag verification failed.')
        if any(actual.get(k)!=[val] for k,val in plan['changes'].items()) or any(actual.get(k) for k in plan['clear']) or any(k in verified['extra'] for k in plan['remove']):raise ValueError('Tag verification failed.')
        record['permissions'].update(fileops.replacement_info(p,tmp))
        if record['permissions'].get('acl_compatible') and int(record['permissions']['replacement_mode'],8)&0o077&~int(record['permissions']['source_mode'],8):
            raise fileops.OperationError('verifying access to the edited file',PermissionError(1,'Refusing to broaden file permissions'))
        if signature(p)!=plan['signature'] or file_identity(p)!=source_identity:raise ValueError('Original changed during repair.')
        guard(p)
        if plan['move'] and settings()['protect_imports']:m.v12auto.import_guard(dest.parent)
        if signature(p)!=plan['signature'] or file_identity(p)!=source_identity:raise ValueError('Original changed before publication.')
        stage='publishing verified audio';live(stage)
        if dest==p:fileops.operation('replacing the original audio file',os.replace,tmp,p)
        else:
            fileops.operation('creating release folder',dest.parent.mkdir,exist_ok=True)
            if dest.parent.is_symlink():raise ValueError('Unsafe destination')
            if file_identity(p)!=source_identity:raise ValueError('Original changed before move.')
            fileops.operation('publishing destination',os.link,tmp,dest)
            try:fileops.operation('removing original after verified move',p.unlink)
            except OSError:
                fileops.operation('rolling back destination',dest.unlink);raise
            tmp.unlink(missing_ok=True)
        published=True
        record.update(status='complete',after=signature(dest));
        if plan['move']:record['lidarr_path_review']='pending'
        put('v7_repairs',rid,record)
        lock=dict(record['old_manual'] or {})
        if manual:
            for key in ('genre','artist','albumartist','album'):
                if key in plan['changes']:lock[key]=plan['changes'][key]
                elif key in plan['clear']:
                    if key=='genre' and not plan['editor']:lock.pop(key,None)
                    else:lock[key]=''
        with m.v76.STATE_LOCK:
            deferred=obj('v7_runtime','deferred',{}) or {}
            if plan['path'] in deferred:deferred.pop(plan['path']);put('v7_runtime','deferred',deferred)
        if plan.get('restore_album'):lock['album']=plan['changes']['album']
        if lock:put('v7_manual',plan['destination'],lock)
        else:
            with m.db() as c:c.execute('DELETE FROM v7_manual WHERE path=?',(plan['destination'],))
        if dest!=p:
            with m.db() as c:c.execute('DELETE FROM v7_manual WHERE path=?',(plan['path'],))
        if manual and plan.get('learn_genre'):
            m.v13.learn_verified(plan)
        # Keep unresolved genre work when a different tag or folder changes.
        waiting=None;pending=False
        if 'genre' not in plan['changes'] and 'genre' not in plan['clear']:
            with m.db() as c:
                waiting=c.execute('SELECT since FROM v12_wait_genre WHERE path=?',(plan['path'],)).fetchone()
                pending=bool(c.execute('SELECT 1 FROM v73_pending_genre WHERE path=?',(plan['path'],)).fetchone())
        m.v11.remember_genre(plan,record['after']);m.v12auto.clear_retry(plan['path'])
        verified['signature']=record['after'];verified['repair_signature']=record['after'];mark_changed(plan['path'],plan['destination'],verified)
        if pending or waiting:
            with m.db() as c:
                c.execute('INSERT OR IGNORE INTO v73_pending_genre VALUES(?)',(plan['destination'],))
                if waiting:c.execute('INSERT OR REPLACE INTO v12_wait_genre VALUES(?,?,?)',(plan['destination'],json.dumps(record['after']),waiting[0]))
        m.v74.events([('repair',plan['path'],{'message':'Different decoded audio preserved under alternate Singles filename' if plan.get('collision')=='alternate' else 'Metadata verified and file moved' if plan['move'] else 'Metadata repaired and verified','actor':actor,'changes':{k:{'before':plan['current_values'].get(k,[]),'after':[val]} for k,val in plan['changes'].items()}|{k:{'before':plan['current_values'].get(k,[]),'after':[]} for k in plan['clear']}|{'Raw: '+k:{'before':plan['current_values'].get('Raw: '+k,[]),'after':[val] if val else []} for k,val in plan['raw_edits'].items()}|({'Requestarr album identity':{'before':plan['current_values'].get('Requestarr album identity',[]),'after':[plan['group_value']] if plan['group_value'] else []}} if plan['group_value'] is not None else {}),'destination':plan['destination'],'removed':plan['remove'],'removed_values':{k:plan['current_values'].get('Removed: '+k,[]) for k in plan['remove']},'single_group':plan['single_group'],'permissions':record['permissions']})]);v.audit(actor,'metadata repaired',plan['path'])
        put('v7_runtime','rescan_pending',{'pending':True,'updated':m.now()})
        active.update(status='complete',finished=m.now(),stage='Completed',permissions=record['permissions']);m.v76.live_repair(rid,active);put('v7_runtime','active-repair',active)
        if plan['move']:m.v8.after_move(plan['path'],actor)
        return record
    except Exception as e:
        # A verified original with no published replacement needs no orphan backup.
        # Keep the backup if source state cannot be proven, or a move may have published.
        try:tmp.unlink(missing_ok=True)
        except OSError:pass
        try:
            if backup and not published and signature(p)==plan['signature'] and (dest==p or not dest.exists()):
                backup.unlink(missing_ok=True);record.update(backup=None,backup_bytes=0)
        except OSError:pass
        if isinstance(e,OSError) and not isinstance(e,fileops.OperationError):e=fileops.OperationError(stage,e)
        record.update(status='review',error=str(getattr(e,'detail',e))[:250]);put('v7_repairs',rid,record)
        active.update(status='failed',stage=stage,finished=m.now(),error=record['error']);m.v76.live_repair(rid,active);put('v7_runtime','active-repair',active)
        m.v74.events([('repair error',plan['path'],{'message':record['error'],'actor':actor,'stage':stage})])
        raise e

def quarantine(body,actor,single_plan=None):
    if not single_plan:
        with m.db() as c:active=m.v133.active_paths(c)
        if body.get('path') in active or body.get('keep') in active:m.err(409,'File is queued for synchronized relocation.')
    p=safe_file(body.get('path'));peer=safe_file(body.get('keep'))
    if p==peer:m.err(400,'Choose a different file to keep.')
    source_identity=file_identity(p);peer_identity=file_identity(peer)
    info=current_info(p);other=current_info(peer)
    if info['signature']!=body.get('signature') or other['signature']!=body.get('keep_signature'):m.err(409,'Duplicate candidate changed.')
    if info.get('error') or other.get('error') or Path(body['path']).parts[0]!=Path(body['keep']).parts[0] or info['tags']['title'].casefold()!=other['tags']['title'].casefold() or abs(info['length']-other['length'])>2:m.err(409,'Files are not matching duplicate candidates.')
    guard(p);guard(peer)
    rid=uuid.uuid4().hex;folder=m.DATA/'v7-repair-backups';folder.mkdir(mode=0o700,exist_ok=True);backup=folder/(rid+p.suffix)
    record={'id':rid,'path':body['path'],'destination':None,'backup':backup.name,'actor':actor,'status':'prepared','ts':m.now(),'keep':body['keep'],'old_manual':obj('v7_manual',body['path'],{})}
    if single_plan is not None:
        plan=single_plan
        record.update(single_collision=True,signature=plan['signature'],keep_signature=body['keep_signature'],current_values=plan['current_values'],single_proof=plan.get('single_proof',''),release_groups=plan.get('release_groups',[]))
    if shutil.disk_usage(folder).free<p.stat().st_size*2:m.err(409,'Not enough backup space.')
    fileops.copy_file(p,backup);record['backup_sha256']=digest_file(backup);record['backup_mode']='full';record['backup_bytes']=backup.stat().st_size
    if digest_file(p)!=record['backup_sha256']:m.err(409,'Backup verification failed; source retained.')
    put('v7_repairs',rid,record)
    if signature(p)!=info['signature'] or signature(peer)!=other['signature'] or file_identity(p)!=source_identity or file_identity(peer)!=peer_identity:m.err(409,'File changed during backup. No file removed.')
    guard(p);guard(peer)
    if signature(p)!=info['signature'] or signature(peer)!=other['signature'] or file_identity(p)!=source_identity or file_identity(peer)!=peer_identity:m.err(409,'File changed before quarantine. No file removed.')
    p.unlink();record['status']='quarantined';put('v7_repairs',rid,record);mark_changed(body['path']);m.v12auto.clear_retry(body['path']);v.audit(actor,'duplicate quarantined',body['path']);put('v7_runtime','rescan_pending',{'pending':True,'updated':m.now()});return record

def undo_repair(ident,actor):
    record=obj('v7_repairs',ident)
    if record and (active:=m.v133.row(record['path'])) and active['state'] in m.v133.ACTIVE:m.err(409,'Wait for synchronized relocation before undoing this repair.')
    if not record or record['status'] not in ('complete','quarantined') or not record.get('backup'):m.err(409,'Repair is not eligible for undo; no restorable backup.')
    if not v.write_enabled():m.err(409,'Read-only mode.')
    original=v.safe_path(record['path']);dest=v.safe_path(record['destination']) if record.get('destination') else None
    if dest is not None:
        if not dest.is_file() or signature(dest)!=record['after']:m.err(409,'Repaired file changed. Restore original manually from backup.')
        # Undo immediately is safe despite settle delay; still require queue idle.
    if original!=dest and original.exists():m.err(409,'Original path occupied.')
    if settings()['protect_imports']:
        try:q=m.lid(m.config(),'queue',params={'page':1,'pageSize':1})
        except Exception:m.err(409,'Cannot verify import queue.')
        if not isinstance(q,dict) or q.get('totalRecords')!=0:m.err(409,'Active import. Wait before undo.')
    folder=m.DATA/'v7-repair-backups';backup=folder/record['backup']
    if not backup.is_file() or backup.is_symlink():m.err(409,'Backup missing.')
    if record.get('backup_sha256') and digest_file(backup)!=record['backup_sha256']:m.err(409,'Backup integrity check failed.')
    original.parent.mkdir(parents=True,exist_ok=True)
    tmp=original.parent/('.mr7-undo-'+ident+original.suffix)
    try:
        if record.get('backup_mode')=='metadata':
            from mutagen.flac import FLAC
            if dest!=original or not dest or dest.suffix.lower()!='.flac':m.err(409,'Unsupported metadata restoration.')
            snapshot=json.loads(backup.read_text())
            fileops.copy_file(dest,tmp);audio=FLAC(tmp)
            if audio.tags is not None:audio.tags.clear()
            if snapshot['tags'] is not None:
                if audio.tags is None:audio.add_tags()
                for key,val in snapshot['tags']:audio.tags.append((key,val))
            audio.save()
            check=FLAC(tmp);expected=snapshot['tags'] or []
            if list(check.tags or [])!=[tuple(x) for x in expected]:raise ValueError('Metadata restore verification failed.')
            if signature(dest)!=record['after']:m.err(409,'Repaired file changed during undo.')
        else:fileops.copy_file(backup,tmp)
        if dest==original:os.replace(tmp,original)
        else:
            os.link(tmp,original)
            if dest:
                try:dest.unlink()
                except OSError:original.unlink();raise
            tmp.unlink()
    finally:tmp.unlink(missing_ok=True)
    with m.db() as c:
        for rel in (record['path'],record.get('destination')):
            if rel:c.execute('DELETE FROM v7_manual WHERE path=?',(rel,))
    if record.get('old_manual'):put('v7_manual',record['path'],record['old_manual'])
    record['status']='undone';put('v7_repairs',ident,record);mark_changed(record['path'],record.get('destination'));v.audit(actor,'repair undone',record['path']);put('v7_runtime','rescan_pending',{'pending':True,'updated':m.now()});return record

def rescan(req=None):
    if not req and os.environ.get('NAVIDROME_SCAN_API_KEY','').strip():
        data=m.v133.nav_call('startScan')
    elif req:
        m.who(req,True);data=m.nav_user_call(req,'startScan')
    else:
        cfg=m.config()
        with m.db() as c:valid={r[0] for r in c.execute('SELECT s.digest FROM sessions s JOIN users u ON u.name=s.name WHERE u.admin=1 AND u.enabled=1 AND s.expires>?',(m.now(),))}
        with m.NAV_LOCK:entry=next((e for tok,e in m.NAV_SESSIONS.items() if tok in valid and e[0]>m.now() and e[1]==cfg['navidrome_url']),None)
        if not entry:return False
        data=m.call(entry[1],'/rest/startScan.view','POST',form=entry[2]).get('subsonic-response',{})
        if data.get('status')!='ok':return False
    put('v7_runtime','rescan_pending',{'pending':False,'updated':m.now()});m.v74.events([('sync','',{'message':'Navidrome accepted library rescan request.'})]);return True

def process_job():
    if not WORK_LOCK.acquire(False):return False
    if not v.SCAN_LOCK.acquire(False):WORK_LOCK.release();return False
    try:
        with JOB_LOCK,m.db() as c:
            row=c.execute("SELECT id,body FROM v7_jobs WHERE json_extract(body,'$.status')='queued' ORDER BY CASE WHEN json_extract(body,'$.body.priority')='import' THEN 0 ELSE 1 END,json_extract(body,'$.created'),rowid LIMIT 1").fetchone()
            if not row:return False
            ident=row[0];job=json.loads(row[1]);SCAN_CANCEL.clear();job.update(status='running',started=m.now());c.execute('UPDATE v7_jobs SET body=? WHERE id=?',(json.dumps(job),ident))
        body=job['body'];errors=[];results=[]
        try:
            with v.LOCK:
                if job['kind'] in ('bulk fix','bulk dismiss'):
                    job.update(m.v72.run_batch(job))
                elif job['kind']=='scan':results=[scan_library(full=body.get('full',False),apply=body.get('apply',False),only=body.get('only'),new_only=body.get('new_only',False),artists=body.get('artists'))]
                elif job['kind']=='repair':
                    permission_streak=0
                    for item in body['items']:
                        try:results.append(repair(item,job['actor']));permission_streak=0
                        except Exception as e:
                            errors.append({'path':item.get('path'),'error':str(getattr(e,'detail',e))[:250]})
                            permission_streak=permission_streak+1 if fileops.permission_error(e) else 0
                            if permission_streak>=3:
                                job['message']='Stopped after 3 consecutive filesystem permission errors.';break
                elif job['kind']=='folder cleanup':job.update(m.v8.cleanup_job(job))
                elif job['kind']=='quarantine':results=[quarantine(body,job['actor'])]
                elif job['kind']=='undo':results=[undo_repair(body['id'],job['actor'])]
                else:raise ValueError('Unknown maintenance job.')
            if results and job['kind'] in ('repair','quarantine','undo'):
                try:scan_library(full=False,apply=False)
                except Exception:job['refresh_warning']='Changes completed; scan again to refresh issues.'
            if job['kind'] not in ('bulk fix','bulk dismiss','folder cleanup'):job.update(status=results[0]['status'] if job['kind']=='scan' and results else 'partial' if errors and results else 'failed' if errors else 'complete',results=results,errors=errors,finished=m.now())
        except Exception as e:job.update(status='failed',errors=[{'error':str(getattr(e,'detail',e))[:300]}],finished=m.now())
        put('v7_jobs',ident,job)
        if job['kind'] not in ('bulk fix','bulk dismiss') and settings()['nav_rescan'] and not m.v133.busy() and (obj('v7_runtime','rescan_pending',{}) or {}).get('pending'):
            try:rescan()
            except Exception:pass
        return True
    finally:SCAN_CANCEL.clear();v.SCAN_LOCK.release();WORK_LOCK.release()

def maintenance(stop):
    m.v131.migrate();m.v132.migrate()
    # The old persisted repair plans used a different Singles identity policy.
    # Consuming them under the new engine would silently change their meaning.
    with m.db() as c:
        if not c.execute("SELECT 1 FROM v7_runtime WHERE id='v78-repair-migration'").fetchone():
            for ident,raw in c.execute("SELECT id,body FROM v7_jobs WHERE json_extract(body,'$.status')='queued'").fetchall():
                job=json.loads(raw)
                if job['kind'] in ('repair','bulk fix') or (job['kind']=='scan' and job['body'].get('apply')):
                    job.update(status='cancelled',finished=m.now(),message='Old repair plan cancelled during v0.7.8 migration. Scan and select again.')
                    c.execute('UPDATE v7_jobs SET body=? WHERE id=?',(json.dumps(job),ident))
                    if job['body'].get('plan'):c.execute("UPDATE v72_plans SET state='cancelled' WHERE id=?",(job['body']['plan'],))
            c.execute("DELETE FROM v72_plans WHERE state='draft'")
            c.execute("INSERT INTO v7_runtime VALUES('v78-repair-migration','{}')")
    with m.db() as c:
        for r in c.execute("SELECT id,body FROM v7_jobs WHERE json_extract(body,'$.status')='running'").fetchall():
            d=json.loads(r[1]);d.update(status='interrupted',finished=m.now(),errors=[{'error':'Application restarted. Review any prepared repair before retrying.'}]);c.execute('UPDATE v7_jobs SET body=? WHERE id=?',(json.dumps(d),r[0]))
    with m.db() as c:c.execute("UPDATE v72_plans SET state='cancelled',body='{}' WHERE state='running'")
    active=obj('v7_runtime','active-repair',{}) or {}
    if active.get('status')=='running':put('v7_runtime','active-repair',active|{'status':'interrupted','finished':m.now()})
    if state().get('status')=='running':put('v7_runtime','scan',state()|{'status':'interrupted','finished':m.now(),'message':'Application restarted during scan.'})
    if stop.wait(8):return
    last_probe=0
    while not stop.is_set():
        try:
            m.v133.tick()
            last_probe=m.v72.auto_scan_tick(last_probe)
            process_job()
        except Exception:LOG.exception('Metadata engine maintenance failed')
        stop.wait(2)

@m.app.get('/api/v7/status')
def status(req:Request):
    m.who(req,True)
    s=settings()
    with m.db() as c:
        counts=m.v72.active_counts(c,s)
        num=c.execute('SELECT COUNT(*) FROM v7_files').fetchone()[0]
        folders=c.execute('SELECT COUNT(*) FROM v8_folders').fetchone()[0] if s['empty_folders'] else 0
    st=state();return st|{'empty_folder_count':folders}|{'watch':obj('v7_runtime','watch',{}) or {},'counts':counts,'issues':st.get('issues',0) if st.get('status')=='running' else sum(counts.values()),'indexed':num,'mounted':bool(v.music_root()),'write_enabled':v.write_enabled(),'enabled':s['enabled'],'auto_apply':s['auto_apply'],'rescan_pending':(obj('v7_runtime','rescan_pending',{}) or {}).get('pending',False)}

@m.app.post('/api/v7/scan')
def start_scan(body:dict,req:Request):
    u=m.who(req,True)
    if not v.music_root():m.err(409,'Mount the music dataset at /music.')
    apply=body.get('apply') is True
    if apply and (not settings()['enabled'] or not settings()['auto_apply'] or not v.write_enabled()):m.err(409,'Enable automatic repairs and write access first.')
    only=body.get('only','all')
    if only not in ('all','genre','metadata','singles'):m.err(400,'Unknown task.')
    return job_enqueue('scan',u['name'],{'full':body.get('full') is True,'apply':apply,'only':only})

@m.app.get('/api/v7/issues')
def issues(req:Request,kind:str='',q:str='',offset:int=0):
    m.who(req,True);offset=max(0,offset)
    conf=settings();clause,args=m.v72.filter_sql(kind,q,conf)
    with m.db() as c:
        counts=m.v72.active_counts(c,conf);total=c.execute('SELECT COUNT(*) FROM v7_issues '+clause,args).fetchone()[0]
        rows=[json.loads(r[0]) for r in c.execute('SELECT body FROM v7_issues '+clause+" ORDER BY json_extract(body,'$.path'),id LIMIT 30 OFFSET ?",(*args,offset))]
    return {'counts':counts,'rows':rows,'total':total,'offset':offset}

@m.app.get('/api/v7/file')
def file_info(req:Request,path:str):
    m.who(req,True);p=safe_file(path)
    info=current_info(p);parts=Path(path).parts;conf=settings()
    m.v131.live_evidence(path,info)
    if len(parts)>=3 and release11.release_groups(info):release11.catalog_hint(info,release11.catalog_index([parts[0]]))
    rows=release11.read_scope(path,v.music_root(),current_info,v.AUDIO) if len(parts)>=3 and parts[1].casefold()!='singles' and not singleton(p) else [info]
    info['nested_release']=not singleton(p)
    return info|{'path':path,'single_candidate':release11.classify(path,info,rows,conf['singles_aliases'],conf['single_folder_heuristic'])=='single' and len(parts)==3 and parts[1].casefold()!='singles','manual':obj('v7_manual',path,{}) or {},'repairable':p.suffix.lower() in v.REPAIRABLE}

@m.app.get('/api/v7/files')
def browse(req:Request,path:str='',offset:int=0,q:str=''):
    m.who(req,True);folder=folder_path(path);root=v.music_root();offset=max(0,offset)
    rows=[]
    for p in folder.iterdir():
        if p.name.startswith('.') or p.is_symlink() or q.casefold() not in p.name.casefold():continue
        if p.is_dir():rows.append({'name':p.name,'path':p.relative_to(root).as_posix(),'type':'folder'})
        elif p.is_file() and p.suffix.lower() in v.AUDIO:rows.append({'name':p.name,'path':p.relative_to(root).as_posix(),'type':'audio','size':p.stat().st_size})
    rows.sort(key=lambda x:(x['type']!='folder',x['name'].casefold()))
    return {'path':path,'parent':str(Path(path).parent) if path and str(Path(path).parent)!='.' else '', 'rows':rows[offset:offset+100],'total':len(rows),'offset':offset}

@m.app.post('/api/v7/preview')
def preview(body:dict,req:Request):
    m.who(req,True);return inspect_plan(body)

@m.app.post('/api/v7/repair')
def repair_route(body:dict,req:Request):
    u=m.who(req,True)
    if body.get('confirm') is not True:m.err(400,'Review and confirm the changes.')
    if not v.write_enabled():m.err(409,'Music library writes are disabled.')
    items=body.get('items')
    if not isinstance(items,list) or not 1<=len(items)<=30 or any(not isinstance(x,dict) for x in items):m.err(400,'Choose up to 30 reviewed files.')
    plans=[inspect_plan(x) for x in items]
    if any(item.get('signature')!=p['signature'] for item,p in zip(items,plans)):m.err(409,'Preview every file before submitting.')
    if len({p['path'] for p in plans})!=len(plans):m.err(400,'Duplicate selection.')
    return job_enqueue('repair',u['name'],{'items':plans})

@m.app.post('/api/v7/quarantine')
def quarantine_route(body:dict,req:Request):
    u=m.who(req,True)
    if body.get('confirm') is not True:m.err(400,'Confirm which file to keep. Other file is backed up, not permanently deleted.')
    if not v.write_enabled():m.err(409,'Music library writes are disabled.')
    if not isinstance(body.get('path'),str) or not isinstance(body.get('keep'),str):m.err(400,'Select both files.')
    return job_enqueue('quarantine',u['name'],{k:body.get(k) for k in ('path','keep','signature','keep_signature')})

@m.app.get('/api/v7/repairs')
def repairs(req:Request):
    m.who(req,True)
    with m.db() as c:return [json.loads(r[0]) for r in c.execute("SELECT body FROM v7_repairs ORDER BY json_extract(body,'$.ts') DESC LIMIT 100")]

@m.app.post('/api/v7/undo')
def undo(body:dict,req:Request):
    u=m.who(req,True)
    if body.get('confirm') is not True or not isinstance(body.get('id'),str):m.err(400,'Confirm undo.')
    if not v.write_enabled():m.err(409,'Music library writes are disabled.')
    record=obj('v7_repairs',body['id'])
    if not record or not record.get('backup'):m.err(409,'No restorable backup for this repair.')
    return job_enqueue('undo',u['name'],{'id':body['id']})

@m.app.get('/api/v7/jobs')
def jobs(req:Request):
    m.who(req,True)
    with m.db() as c:return [j|{'paused':m.v76.paused(j['id'])} for r in c.execute("SELECT body FROM v7_jobs ORDER BY json_extract(body,'$.created') DESC,rowid DESC LIMIT 100") for j in [json.loads(r[0])]]

@m.app.post('/api/v7/jobs/cancel')
def cancel(body:dict,req:Request):
    u=m.who(req,True)
    with JOB_LOCK:
        d=obj('v7_jobs',str(body.get('id','')))
        if not d or d['status'] not in ('queued','running'):m.err(409,'Only queued jobs or running scans can be cancelled.')
        if d['status']=='running':
            if d['kind'] not in ('scan','bulk fix','bulk dismiss','folder cleanup'):m.err(409,'An active file repair cannot be interrupted.')
            SCAN_CANCEL.set()
            return d|{'cancel_requested':True}
        d.update(status='cancelled',finished=m.now());put('v7_jobs',d['id'],d)
        if d['kind'] in ('bulk fix','bulk dismiss'):
            with m.db() as c:c.execute("UPDATE v72_plans SET state='cancelled',body='{}' WHERE id=?",(d['body']['plan'],))
    v.audit(u['name'],'maintenance job cancelled',d['id']);return d

@m.app.post('/api/v7/rescan')
def rescan_route(req:Request):
    m.who(req,True);return {'requested':rescan(req)}

@m.app.post('/api/v7/manual/unlock')
def unlock(body:dict,req:Request):
    u=m.who(req,True);p=safe_file(body.get('path'))
    with m.db() as c:c.execute('DELETE FROM v7_manual WHERE path=?',(body['path'],))
    v.audit(u['name'],'manual genre lock removed',body['path']);return {'saved':True}

@m.app.get('/api/v7/config-export')
def export(req:Request):
    m.who(req,True)
    return Response(json.dumps({'version':m.VERSION,'metadata_engine':settings(),'automation':v.settings()},indent=2),media_type='application/json',headers={'Content-Disposition':'attachment; filename="requestarr-settings.json"','Cache-Control':'no-store'})

@m.app.post('/api/v7/config-import')
def import_settings(body:dict,req:Request):
    u=m.who(req,True)
    if body.get('confirm') is not True or not isinstance(body.get('metadata_engine'),dict):m.err(400,'Confirm a valid exported configuration.')
    if WORK_LOCK.locked():m.err(409,'Wait for maintenance to finish.')
    d=validate_settings(body['metadata_engine'])
    # Do not re-enable destructive automation silently on restore.
    d.update(enabled=False,auto_apply=False,auto_singles=False,protect_imports=True)
    automation=body.get('automation')
    if isinstance(automation,dict):v.save_settings(automation|{'auto_pause_albums':False,'daily_scan':False,'auto_retry_paused':False,'protect_imports':True},req)
    put('v7_settings',1,d);v.audit(u['name'],'metadata settings imported','Automation remains disabled')
    return d

def notify_prefs(name):return {'requests':True,'releases':True,'community':True}|(obj('v7_notify',name,{}) or {})
@m.app.get('/api/v7/notification-preferences')
def notification_preferences(req:Request):return notify_prefs(m.who(req)['name'])
@m.app.post('/api/v7/notification-preferences')
def save_notification_preferences(body:dict,req:Request):
    name=m.who(req)['name'];d=notify_prefs(name)
    for k in d:
        if k in body:d[k]=body[k] is True
    put('v7_notify',name,d);return d

@m.app.get('/api/v7/search')
def advanced_search(req:Request,q:str='',mode:str='artist'):
    u=m.who(req);q=q.strip()
    if not 2<=len(q)<=100 or mode not in ('artist','album','track'):m.err(400,'Enter 2–100 characters and select a search type.')
    if mode=='artist':
        rows=m.search(req,q)
        if not any(q.casefold() in str(x.get('name','')).casefold() for x in rows) and not m.valid_mid(q) and not q.startswith('https://'):
            try:
                extra=m.public_metadata('mb','/ws/2/artist',{'query':q,'fmt':'json','limit':12})
                seen={r['mbid'] for r in rows}
                for a in m.dicts(extra.get('artists')):
                    mid=m.valid_mid(a.get('id'))
                    if mid and mid not in seen:
                        rows.append(m.artist_summary({'foreignArtistId':mid,'artistName':a.get('name'),'disambiguation':a.get('disambiguation'),'genres':[]}));seen.add(mid)
            except Exception:pass
        return {'artists':rows[:40],'matches':[]}
    m.rate(req,'v7search',u['name'],30,60)
    entity='release-group' if mode=='album' else 'recording'
    field='releasegroup' if mode=='album' else 'recording'
    safe=re.sub(r'[\\\"\x00-\x1f]', ' ',q)
    data=m.public_metadata('mb','/ws/2/'+entity,{'query':field+':"'+safe+'"','fmt':'json','limit':20})
    rows=[];seen=set()
    for r in m.dicts(data.get('release-groups' if mode=='album' else 'recordings')):
        for c in m.dicts(r.get('artist-credit')):
            a=c.get('artist') or {};mid=m.valid_mid(a.get('id'))
            if not mid or (mid,r.get('id')) in seen:continue
            seen.add((mid,r.get('id')));rows.append({'title':str(r.get('title',''))[:200],'artist':str(a.get('name',''))[:200],'mbid':mid,'disambiguation':str(a.get('disambiguation',''))[:150]})
    return {'artists':[],'matches':rows[:40]}

@m.app.post('/api/v7/duplicates/compare')
def compare_duplicate(body:dict,req:Request):
    u=m.who(req,True);m.rate(req,'v7fingerprints',u['name'],8,60)
    p=safe_file(body.get('path'));q=safe_file(body.get('keep'))
    if p==q:m.err(400,'Select two different audio files.')
    a=current_info(p);b=current_info(q)
    if a.get('error') or b.get('error'):m.err(409,'Audio headers unavailable.')
    same=digest_file(p)==digest_file(q)
    result={'identical_file':same,'fingerprint_similarity':None,'note':'Exact SHA-256 match' if same else 'Different file bytes; acoustic comparison is optional.'}
    if same:return result
    exe=shutil.which('fpcalc')
    if not exe:return result|{'note':'Chromaprint not installed; only exact file comparison available.'}
    def fp(path):
        out=subprocess.run([exe,'-raw','-json','-length','120',str(path)],stdin=subprocess.DEVNULL,capture_output=True,timeout=35,check=False)
        data=json.loads(out.stdout)
        vals=data.get('fingerprint',[])
        if isinstance(vals,str):vals=[int(x) for x in vals.split(',') if x.strip()]
        return vals[:20000]
    try:
        x,y=fp(p),fp(q);n=min(len(x),len(y))
        if n<20:raise ValueError('Insufficient audio')
        similarity=100*(1-sum(((int(x[i])^int(y[i]))&0xffffffff).bit_count() for i in range(n))/(32*n))
        result.update(fingerprint_similarity=round(similarity,1),note='Approximate aligned Chromaprint similarity over the first 120 seconds. Not proof of identical recording.')
    except Exception:result['note']='Acoustic fingerprint unavailable for one of the files.'
    return result
