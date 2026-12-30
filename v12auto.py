"""Scoped import guards, automatic repair scheduling and explicit path exceptions."""
import json,time,threading
from pathlib import Path
from collections import defaultdict,deque
from concurrent.futures import ThreadPoolExecutor
from fastapi import Request
import app as m
import v7 as t
import v6 as v
import v78,release11,fileops

SCHEMA="""
CREATE TABLE IF NOT EXISTS v12_retries(path TEXT PRIMARY KEY, signature TEXT NOT NULL, attempts INTEGER NOT NULL, due INTEGER NOT NULL, kind TEXT NOT NULL, message TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS v12_wait_genre(path TEXT PRIMARY KEY, signature TEXT NOT NULL, since INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS v12_rules(scope TEXT PRIMARY KEY, body TEXT NOT NULL);
"""
CACHE_LOCK=threading.RLock()
QUEUE_CACHE={}
ART_CACHE={}

def scope(path):
    return '/'.join(Path(path).parts[:2])

def normname(path):
    return str(path or '').replace('\\','/').rstrip('/').rsplit('/',1)[-1].casefold()

def queue_records(initial=False):
    cfg=m.config()
    with CACHE_LOCK:
        if initial and QUEUE_CACHE.get('cfg')==cfg and time.monotonic()-QUEUE_CACHE.get('ts',0)<1.5:return QUEUE_CACHE['rows']
        QUEUE_CACHE.clear()
        rows=[];page=1;total=None;seen=set()
        while page<=100:
            q=m.lid(cfg,'queue',params={'page':page,'pageSize':100,'includeArtist':'true','includeAlbum':'true'})
            if not isinstance(q,dict) or not isinstance(q.get('totalRecords'),int) or q['totalRecords']<0:raise ValueError('Invalid queue')
            if total is None:total=q['totalRecords']
            if q['totalRecords']!=total:raise ValueError('Queue changed during pagination')
            if not total:break
            records=q.get('records')
            if not isinstance(records,list) or not records or not all(isinstance(r,dict) for r in records):raise ValueError('Incomplete queue')
            for record in records:
                ident=record.get('id')
                if ident is not None:
                    if str(ident) in seen:raise ValueError('Queue moved during pagination')
                    seen.add(str(ident))
            rows+=records
            if len(rows)>=total:
                if len(rows)!=total:raise ValueError('Incomplete queue')
                break
            page+=1
        if len(rows)!=total:raise ValueError('Queue too large to verify')
        QUEUE_CACHE.update(cfg=cfg,ts=time.monotonic(),rows=rows)
        return rows

def catalog(initial=True):
    cfg=m.config()
    with CACHE_LOCK:
        if initial and ART_CACHE.get('cfg')==cfg and time.monotonic()-ART_CACHE.get('ts',0)<30:return ART_CACHE['rows']
        a=m.lid(cfg,'artist')
        if not isinstance(a,list):raise ValueError('Artist catalog unavailable')
        rows=[r for r in a if isinstance(r,dict) and r.get('id') and r.get('path')]
        ART_CACHE.update(cfg=cfg,ts=time.monotonic(),rows=rows)
        return rows

def import_guard(p,initial=False,info=None):
    """A nonempty queue blocks only exact conflicting scopes OR unresolved identity.
    Never infer release identity from title, queue download name or substring.
    """
    root=v.music_root();rel=p.relative_to(root).as_posix();parts=Path(rel).parts
    if not parts:m.err(409,'Unknown import scope.')
    folder=parts[0].casefold()
    try:rows=queue_records(initial)
    except Exception:m.err(409,'Cannot verify Lidarr queue; repair deferred.')
    with m.db() as c:requests=[dict(x) for x in c.execute("SELECT mbid,artist,artist_id FROM jobs WHERE state IN ('queued','submitting','refreshing')")]
    if not rows and not requests:return
    # Exact folder names and artist IDs across differently mounted containers.
    artists=None
    def artist_for(ident,mid=None):
        nonlocal artists
        if artists is None:artists=catalog(initial)
        matches=[a for a in artists if (ident is not None and str(a.get('id'))==str(ident)) or (mid and str(a.get('foreignArtistId','')).casefold()==str(mid).casefold())]
        return normname(matches[0]['path']) if len(matches)==1 else ''
    try:
        for r in requests:
            if r['artist'].casefold()==folder:m.err(409,'Request is currently importing this artist.')
            name=artist_for(r['artist_id'],r['mbid'])
            if not name:m.err(409,'Cannot verify active request scope; repair deferred.')
            if name==folder:m.err(409,'Request is currently importing this artist.')
        for row in rows:
            a=row.get('artist') if isinstance(row.get('artist'),dict) else {}
            name=normname(a.get('path')) or artist_for(row.get('artistId') or a.get('id'))
            if not name:m.err(409,'Lidarr queue is active; import scope could not be verified.')
            if name!=folder:continue
            # Same artist: only an exact, different release-group ID proves independence.
            # Singles and folder deletion are always artist-wide for this check.
            if len(parts)<3 or parts[1].casefold()=='singles' or not p.is_file():m.err(409,'Lidarr queue is active for this artist.')
            if info is None:info=t.current_info(p)
            gids=release11.release_groups(info)
            album=row.get('album') if isinstance(row.get('album'),dict) else {}
            mid=str(album.get('foreignAlbumId') or '').casefold()
            if not mid and row.get('albumId'):
                a=m.lid(m.config(),'album/'+str(row['albumId']))
                if isinstance(a,dict):mid=str(a.get('foreignAlbumId') or '').casefold()
            if len(gids)!=1 or not m.valid_mid(mid) or not all(m.valid_mid(x) for x in gids) or mid in gids:
                m.err(409,'Lidarr queue is active for this release or its identity is uncertain.')
    except m.HTTPException:raise
    except Exception:m.err(409,'Cannot verify Lidarr queue scope; repair deferred.')

def rules(c=None):
    if c is not None:return {p:json.loads(b) for p,b in c.execute('SELECT scope,body FROM v12_rules')}
    with m.db() as c:return rules(c)

def effective(path,all_rules):
    parts=Path(path).parts
    if not parts:return {}
    result=dict(all_rules.get(parts[0],{}))
    if len(parts)>=2:result.update(all_rules.get('/'.join(parts[:2]),{}))
    return result

def validate_scope(value):
    if not isinstance(value,str) or len(value)>1800 or '\\' in value or '\x00' in value:m.err(400,'Invalid scope.')
    parts=value.split('/')
    if not 1<=len(parts)<=2 or any(not x or x in ('.','..') or x.startswith('.') for x in parts):m.err(400,'Choose an artist or release folder.')
    return '/'.join(parts)

@m.app.get('/api/v12/rules')
def rule_list(req:Request):
    m.who(req,True)
    return {'rules':rules(),'genres':t.settings()['genres']}

@m.app.post('/api/v12/rules')
def rule_save(body:dict,req:Request):
    u=m.who(req,True);p=validate_scope(body.get('scope'))
    # Serialize against running operations so rules cannot change after preflight.
    if not t.WORK_LOCK.acquire(False):m.err(409,'Wait for the active maintenance job.')
    try:
        data=body.get('rule')
        if data is not None:
            if not isinstance(data,dict) or set(data)-{'exclude','singles','move','genre','preserve_credits'}:m.err(400,'Invalid exception.')
            for k in ('exclude','singles','move','preserve_credits'):
                if k in data and type(data[k]) is not bool:m.err(400,'Invalid exception switch.')
            if 'genre' in data and data['genre'] not in ['']+t.settings()['genres']:m.err(400,'Choose an approved genre or inherit.')
            with m.db() as c:c.execute('INSERT OR REPLACE INTO v12_rules VALUES(?,?)',(p,json.dumps(data)))
        else:
            with m.db() as c:c.execute('DELETE FROM v12_rules WHERE scope=?',(p,))
        with m.db() as c:
            c.execute("INSERT OR IGNORE INTO v73_pending_auto SELECT path FROM v7_files WHERE substr(path,1,length(?)+1)=?||'/'",(p,p))
            c.execute("DELETE FROM v12_retries WHERE substr(path,1,length(?)+1)=?||'/'",(p,p))
        v.audit(u['name'],'automatic tagging exception',p)
        return {'rules':rules()}
    finally:t.WORK_LOCK.release()

def filter_plan(plan,rule,info,conf):
    if rule.get('exclude'):return None
    plan=dict(plan);changes=dict(plan.get('changes',{}));remove=list(plan.get('remove',[]));clear=list(plan.get('clear',[]))
    # A suppression of singles must also suppress the associated forced grouping.
    if rule.get('singles') is False and (plan.get('single_group') or plan.get('restore_album') or plan.get('move') or changes.get('album')=='Singles'):
        plan.update(move=False,single_group=False,restore_album=False,restore_destination='')
        changes.pop('album',None)
        remove=[k for k in remove if v78.category(k)!='singles_identity']
        if not conf['artist'] or not conf['autofix_artist']:changes.pop('artist',None)
        if not conf['albumartist'] or not conf['autofix_albumartist']:changes.pop('albumartist',None)
    if rule.get('move') is False:
        if plan.get('restore_album') and plan.get('move'):changes.pop('album',None);plan['restore_album']=False
        plan.update(move=False,restore_destination='')
    if rule.get('preserve_credits'):remove=[k for k in remove if v78.category(k) not in {'remove_'+role for role in v78.ROLE_KEYS}]
    plan.update(changes=changes,remove=remove,clear=clear)
    if not (changes or remove or clear or plan.get('move') or plan.get('single_group')):return None
    return plan

def retry_rows(c):
    return {p:{'signature':json.loads(s),'attempts':a,'due':d,'kind':k,'message':msg} for p,s,a,d,k,msg in c.execute('SELECT path,signature,attempts,due,kind,message FROM v12_retries')}

def eligible(plan,retries,now=None):
    r=retries.get(plan['path'])
    return not r or r['signature']!=plan['signature'] or r['due']<=(now if now is not None else m.now())

def classify_error(e):
    s=str(getattr(e,'detail',e));low=s.casefold()
    if 'settled' in low or 'changed' in low:return 'settling',60
    if 'lidarr queue' in low or 'currently importing' in low or 'request scope' in low:return 'import',90
    if fileops.permission_error(e) or 'permission' in low or 'read-only' in low:return 'permission',900
    if 'destination exists' in low or 'occupied' in low or 'not a confirmed' in low or 'cannot be safely verified' in low or 'hardlinked' in low:return 'review',86400
    if 'space' in low:return 'space',300
    return 'retry',120

def record_failure(plan,e):
    p=plan['path'];sig=json.dumps(plan['signature']);kind,base=classify_error(e);msg=str(getattr(e,'detail',e))[:250]
    with m.db() as c:
        row=c.execute('SELECT attempts,signature FROM v12_retries WHERE path=?',(p,)).fetchone()
        attempts=row[0]+1 if row and row[1]==sig else 1
        due=m.now()+min(86400,base*2**min(attempts-1,5))
        c.execute('INSERT OR REPLACE INTO v12_retries VALUES(?,?,?,?,?,?)',(p,sig,attempts,due,kind,msg))
        c.execute('INSERT OR IGNORE INTO v73_pending_auto VALUES(?)',(p,))
    t.log_deferred(p,msg)
    return kind,msg

def clear_retry(path):
    with m.db() as c:
        c.execute('DELETE FROM v12_retries WHERE path=?',(path,));c.execute('DELETE FROM v12_wait_genre WHERE path=?',(path,))

def drain(planned,stats,progress,retries,conf,priority=None):
    """Process different artist folders concurrently; all same-artist edits serialized."""
    priority=priority or set()
    work=defaultdict(deque)
    for p in sorted(planned,key=lambda p:p['path'] not in priority):
        if eligible(p,retries):work[Path(p['path']).parts[0].casefold()].append(p)
    remaining=sum(map(len,work.values()));stats['phase_total']=remaining
    stats['deferred']=len(planned)-remaining
    workers=max(1,min(3,int(conf['repair_workers'])));stats['workers']=workers
    # Fair round-robin batches, never submit two edits of the same artist together.
    order=deque(work);permission_streak=0;completed=0
    def execute(p):
        try:
            result=t.repair(p,'automatic tagger',manual=False)
            if (result or {}).get('sync_pending'):p['_sync_pending']=True
            return None
        except Exception as e:
            detail=str(getattr(e,'detail',e))
            if p.get('move') and not p.get('restore_album') and ('Singles destination' in detail or 'Destination exists' in detail):
                # A blocked move must not block unrelated, independently safe genre edits.
                # Leave album identity and original release evidence untouched.
                edits={k:x for k,x in p.get('changes',{}).items() if k=='genre'}
                clear=[k for k in p.get('clear',[]) if k=='genre']
                if edits or clear:
                    try:
                        t.repair({'path':p['path'],'signature':p['signature'],'changes':edits,'clear':clear},'automatic tagger',manual=False)
                        p['signature']=t.signature(t.safe_file(p['path']));p['_partial_metadata']=True
                        with m.db() as c:c.execute('INSERT OR IGNORE INTO v73_pending_auto(path) VALUES(?)',(p['path'],))
                    except Exception:pass
            return e
    with ThreadPoolExecutor(max_workers=workers) as pool:
        while order and not t.SCAN_CANCEL.is_set():
            batch=[];fresh=any(work[k][0]['path'] in priority for k in order)
            for _ in range(min(workers,len(order),max(1,3-permission_streak))):
                # Prefer artists whose next file is a new import, but never run two
                # workers against the same artist during this batch.
                a=next((k for k in order if work[k][0]['path'] in priority and k not in {x[0] for x in batch}),None)
                if a is None and not fresh:a=next((k for k in order if k not in {x[0] for x in batch}),None)
                if a is None:break
                order.remove(a);p=work[a].popleft();batch.append((a,p))
                if work[a]:order.append(a)
            for (_,p),result in zip(batch,pool.map(execute,[p for _,p in batch])):
                completed+=1;stats.update(current=p['path'],phase_done=completed)
                if result is None:
                    stats['repaired']+=1;permission_streak=0
                    if p.pop('_sync_pending',False):stats['staged_moves']=stats.get('staged_moves',0)+1
                else:
                    if p.pop('_partial_metadata',False):stats['partial_metadata']=stats.get('partial_metadata',0)+1
                    kind,msg=record_failure(p,result);stats['deferred']+=1;stats['last_deferred']=msg
                    permission_streak=permission_streak+1 if kind=='permission' else 0
                progress()
            if permission_streak>=3:
                t.put('v7_runtime','permission-pause',{'until':m.now()+300})
                stats.update(status='partial',message='Stopped automatic repairs after 3 consecutive filesystem permission errors.')
                break
    stats['remaining_plans']=remaining-completed
    stats['deferred']+=remaining-completed

def pending_due(c,now=None):
    now=now if now is not None else m.now()
    pause=c.execute("SELECT body FROM v7_runtime WHERE id='permission-pause'").fetchone()
    if pause and json.loads(pause[0]).get('until',0)>now:return []
    return [r[0] for r in c.execute("SELECT p.path FROM v73_pending_auto p LEFT JOIN v12_retries r ON r.path=p.path WHERE (r.path IS NULL OR r.due<=?) AND p.path NOT IN (SELECT path FROM v133_moves WHERE json_extract(body,'$.state') IN ('staging','tagged','waiting_first_scan','ready','moving','moved','waiting_final_scan'))",(now if now is not None else m.now(),))]

def grant_genre_wait(path,info,conf,waiting,attempted,now):
    # Wait only with enrichment enabled, and only for genuinely ambiguous new tags.
    if not (conf['genre_enrichment'] and conf['genre_from_artist'] and conf.get('genre_wait_minutes',10)):return False
    if Path(path).parts[0] in attempted:return False
    sig=info['signature'];old=waiting.get(path);since=old[1] if old and old[0]==sig else now
    if not old or old[0]!=sig:
        with m.db() as c:c.execute('INSERT OR REPLACE INTO v12_wait_genre VALUES(?,?,?)',(path,json.dumps(sig),since))
    return now-since<60*conf['genre_wait_minutes']

@m.app.get('/api/v12/automation')
def automation(req:Request):
    m.who(req,True)
    with m.db() as c:
        r=retry_rows(c);pending=c.execute('SELECT COUNT(*) FROM v73_pending_auto').fetchone()[0];due=len(pending_due(c));enrich=c.execute('SELECT COUNT(*) FROM v73_pending_genre').fetchone()[0]
        move=c.execute("SELECT COUNT(*) FROM v7_repairs WHERE json_extract(body,'$.move')=1 AND json_extract(body,'$.status')='complete' AND COALESCE(json_extract(body,'$.lidarr_path_review'),'pending')!='recognized'").fetchone()[0]
        diagnostics=m.v132.diagnostics(c);diagnostics['nav_sync']=m.v133.diagnostics(c)
    return {'diagnostics':diagnostics,'pending':pending,'ready':due,'genre_wait':enrich,'moves_review':move,'active':m.v76.active_repairs(),'retries':[{'path':p,**{k:v for k,v in d.items() if k!='signature'}} for p,d in sorted(r.items(),key=lambda x:x[1]['due'])[:100]],'groups':dict(__import__('collections').Counter(x['kind'] for x in r.values())),'scan':t.state()}

def reconcile_due():
    """Read-only reconciliation. Never ask Lidarr to search or mutate files."""
    now=m.now()
    with m.db() as c:
        rows=[(i,json.loads(b)) for i,b in c.execute("SELECT id,body FROM v7_repairs WHERE json_extract(body,'$.move')=1 AND json_extract(body,'$.status')='complete' AND COALESCE(json_extract(body,'$.lidarr_path_review'),'pending')!='recognized' AND COALESCE(json_extract(body,'$.lidarr_checked'),0)<? ORDER BY rowid LIMIT 500",(now-1800,))]
    if not rows:return
    by_artist=defaultdict(list)
    for rid,r in rows:
        if len(Path(r.get('path','')).parts)>=3 and len(Path(r.get('destination','')).parts)>=3 and Path(r['path']).parts[0]==Path(r['destination']).parts[0]:by_artist[Path(r['path']).parts[0]].append((rid,r))
    try:artists=catalog(False)
    except Exception:return
    for name,records in list(by_artist.items())[:3]:
        matches=[a for a in artists if normname(a.get('path'))==name.casefold()]
        if len(matches)!=1:
            with m.db() as c:
                for rid,r in records:
                    c.execute("UPDATE v7_repairs SET body=json_set(body,'$.lidarr_path_review','artist_unmatched','$.lidarr_checked',?) WHERE id=?",(now,rid))
            continue
        a=matches[0];root=str(a['path']).replace('\\','/').rstrip('/')
        try:files=m.lid(m.config(),'trackfile',params={'artistId':a['id']})
        except Exception:files=None
        if not isinstance(files,list):
            with m.db() as c:
                for rid,r in records:
                    c.execute("UPDATE v7_repairs SET body=json_set(body,'$.lidarr_path_review','unavailable','$.lidarr_checked',?) WHERE id=?",(now,rid))
            continue
        paths={str(f.get('path','')).replace('\\','/') for f in files if isinstance(f,dict) and f.get('path')}
        paths.update(root+'/'+str(f['relativePath']).replace('\\','/').lstrip('/') for f in files if isinstance(f,dict) and f.get('relativePath'))
        with m.db() as c:
            for rid,r in records:
                old=root+'/'+r['path'].split('/',1)[1];new=root+'/'+r['destination'].split('/',1)[1]
                r['lidarr_path_review']='recognized' if new in paths else 'old_path' if old in paths else 'unmatched';r['lidarr_checked']=now
                c.execute("UPDATE v7_repairs SET body=json_set(body,'$.lidarr_path_review',?,'$.lidarr_checked',?) WHERE id=? AND json_extract(body,'$.status')='complete'",(r['lidarr_path_review'],now,rid))

def maintenance(stop):
    if stop.wait(30):return
    while not stop.is_set():
        try:
            if m.config() and t.settings()['enabled']:
                reconcile_due()
                m.v131.reconcile_monitoring()
        except Exception:pass
        stop.wait(60)

def genre_due(c,conf):
    """Only grace-period rows trigger timed retries; ordinary missing genres wait for evidence."""
    now=m.now()
    return [p for p, in c.execute('SELECT p.path FROM v73_pending_genre p JOIN v12_wait_genre w ON w.path=p.path LEFT JOIN v12_retries r ON r.path=p.path WHERE (w.since<=? OR substr(p.path,1,instr(p.path,\'/\')-1) IN (SELECT artist FROM v73_genre_attempt WHERE expires>?)) AND (r.path IS NULL OR r.due<=?)',(now-60*conf.get('genre_wait_minutes',10),now,now))]

def queue_changed_genres(old,conf):
    if not any(old.get(k)!=conf.get(k) for k in ('genres','mappings','genre_combinations')):return []
    if not old.get('genres') or not old.get('mappings'):return []
    changed=[];memo={}
    with m.db() as c:
        memory=m.v11.genre_memory(c)
        locks={p for p,b in c.execute('SELECT path,body FROM v7_manual') if 'genre' in json.loads(b)}
        for p,raw,sig in c.execute("SELECT path,json_extract(body,'$.values.genre'),json_extract(body,'$.signature') FROM v7_files WHERE json_extract(body,'$.error') IS NULL"):
            if p in locks:continue
            values=json.loads(raw or '[]')
            if not values and p in memory and memory[p][0]==json.loads(sig or 'null'):values=memory[p][1]
            key=tuple(values)
            if key not in memo:
                a=m.v76.genre_decision(values,old)[0];b=m.v76.genre_decision(values,conf)[0];memo[key]=(a!=b)
            if memo[key]:changed.append(p)
        c.executemany('INSERT OR IGNORE INTO v73_pending_auto VALUES(?)',[(p,) for p in changed])
        c.executemany('DELETE FROM v12_retries WHERE path=?',[(p,) for p in changed])
    return changed
