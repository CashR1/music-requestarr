"""Durable, scan-gated file relocation. Navidrome is never modified through SQLite."""
import contextlib, hashlib, json, logging, os, sqlite3, time, uuid
from pathlib import Path
import app as m
import v6 as v
import v7 as t
import v78, fileops

LOG=logging.getLogger('music-requestarr.move-sync')
SCHEMA="""
CREATE TABLE IF NOT EXISTS v133_moves(path TEXT PRIMARY KEY, body TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS v133_move_dest ON v133_moves(json_extract(body,'$.destination'));
CREATE INDEX IF NOT EXISTS v133_move_state ON v133_moves(json_extract(body,'$.state'));
"""
ACTIVE=('staging','tagged','waiting_first_scan','ready','moving','moved','waiting_final_scan')
MAX_BATCH=10000
_LAST_TICK=0
_RETRY_AFTER=0
_REJECTED_AUTH=None

def row(path):
    with m.db() as c:
        r=c.execute('SELECT body FROM v133_moves WHERE path=?',(path,)).fetchone()
    return json.loads(r[0]) if r else None

def save(r):
    r['updated']=m.now()
    with m.db() as c:c.execute('INSERT OR REPLACE INTO v133_moves VALUES(?,?)',(r['path'],json.dumps(r,ensure_ascii=False)))

def save_many(rows):
    with m.db() as c:
        for r in rows:
            r['updated']=m.now();c.execute('INSERT OR REPLACE INTO v133_moves VALUES(?,?)',(r['path'],json.dumps(r,ensure_ascii=False)))

def waiting(c=None):
    if c is None:
        with m.db() as c:return waiting(c)
    return [json.loads(b) for b, in c.execute("SELECT body FROM v133_moves WHERE json_extract(body,'$.state') IN ("+','.join('?' for _ in ACTIVE)+") ORDER BY rowid",ACTIVE)]

def active_paths(c):
    return {p for r in waiting(c) for p in (r['path'],r['destination'])}

def locked(path,c=None):
    if c is None:
        with m.db() as c:return locked(path,c)
    return bool(c.execute("SELECT 1 FROM v133_moves WHERE (path=? OR json_extract(body,'$.destination')=?) AND json_extract(body,'$.state') IN ("+','.join('?' for _ in ACTIVE)+") LIMIT 1",(path,path,*ACTIVE)).fetchone())

def busy():
    with m.db() as c:return bool(c.execute("SELECT 1 FROM v133_moves WHERE json_extract(body,'$.state') IN ("+','.join('?' for _ in ACTIVE)+") LIMIT 1",ACTIVE).fetchone())

def event(r,msg,kind='sync'):
    m.v74.events([(kind,r.get('path',''),{'message':msg,'destination':r.get('destination',''),'stage':r.get('state','')})])

def review(r,msg):
    r.update(state='review',message=msg);save(r);event(r,msg,'sync review')

def defer(r,msg):
    r.update(message=msg,attempts=r.get('attempts',0)+1,due=m.now()+min(1800,30*2**min(r.get('attempts',0),6)))
    save(r)

def auth():
    cfg=m.config()
    if not cfg:raise m.ServiceError('Configure Navidrome in Connections.')
    base=cfg['navidrome_url']
    key=os.environ.get('NAVIDROME_SCAN_API_KEY','').strip()
    if key:return base,{'apiKey':key,'v':'1.16.1','c':'MusicRequestarr','f':'json'}
    with m.db() as c:valid={r[0] for r in c.execute('SELECT s.digest FROM sessions s JOIN users u ON u.name=s.name WHERE u.admin=1 AND u.enabled=1 AND s.expires>?',(m.now(),))}
    with m.NAV_LOCK:entry=next((e for tok,e in m.NAV_SESSIONS.items() if tok in valid and e[0]>m.now() and e[1]==base),None)
    if not entry:raise m.ServiceError('Navidrome scan authentication needed. Sign in as an admin or configure NAVIDROME_SCAN_API_KEY.')
    return base,dict(entry[2])

def nav_call(method,params=None):
    global _REJECTED_AUTH
    base,fields=auth()
    fingerprint=hashlib.sha256(json.dumps([base,fields],sort_keys=True).encode()).digest()
    if _REJECTED_AUTH==fingerprint:raise m.ServiceError('Navidrome rejected scan authentication. Set a new admin API key or sign in again.')
    d=m.call(base,'/rest/'+method+'.view','POST',form=fields|(params or {})).get('subsonic-response',{})
    if d.get('status')!='ok':
        if str((d.get('error') or {}).get('code')) in ('40','43','44','50'):_REJECTED_AUTH=fingerprint
        raise m.ServiceError('Navidrome rejected the scan request or credentials. Use an admin API key.')
    _REJECTED_AUTH=None
    return d

def scan_status():
    d=nav_call('getScanStatus').get('scanStatus')
    if not isinstance(d,dict) or type(d.get('scanning')) is not bool  :
        raise m.ServiceError('Navidrome did not provide a verifiable scan status.')
    return d

def request_scan():
    # Full scan ensures a tag-only replacement with retained timestamps is seen.
    nav_call('startScan',{'fullScan':'true'})

def view_db(paths):
    """Exact path lookup, read-only. None means path verification unavailable."""
    db=m.v10.source_path()
    if not db.is_file():return None
    root=os.environ.get('NAVIDROME_MUSIC_ROOT','/music').rstrip('/')
    with contextlib.closing(sqlite3.connect(db.resolve().as_uri()+'?mode=ro',uri=True,timeout=3)) as c:
        c.row_factory=sqlite3.Row;c.execute('PRAGMA query_only=ON')
        cols=m.v10.columns(c,'media_file')
        if not {'id','path','missing','album','title','artist'}<=cols:raise m.ServiceError('Navidrome history DB lacks path verification fields.')
        libcols=m.v10.columns(c,'library')
        library_ids=[]
        if {'id','path'}<=libcols and 'library_id' in cols:
            library_ids=[r[0] for r in c.execute('SELECT id FROM library WHERE rtrim(path,\'/\')=?',(root,))]
            if len(library_ids)!=1:raise m.ServiceError('Set NAVIDROME_MUSIC_ROOT to the exact Navidrome library path (one matching library required).')
        out={}
        for p in set(paths):
            if not p:continue
            query='SELECT id,path,missing,album,title,artist FROM media_file WHERE path IN (?,?)'
            args=[p,root+'/'+p]
            if library_ids:query+=' AND library_id=?';args.append(library_ids[0])
            hits=[dict(r) for r in c.execute(query,args)]
            out[p]=hits
        return out

def stage(plan,actor,manual):
    """Stage metadata in place and keep the original repair's backup/identity."""
    p=t.safe_file(plan['path']);t.guard(p,initial=True)
    if t.signature(p)!=plan['signature'] or t.file_identity(p)!=tuple(plan['source_identity']):m.err(409,'Source changed before metadata staging.')
    old=row(plan['path'])
    if old and old['state'] in ACTIVE:m.err(409,'This file is already queued for Navidrome-synchronized relocation.')
    # Resolve the target before retagging. Any occupied target must be proven
    # identical or distinct; otherwise leave the original metadata untouched.
    dest=v.safe_path(plan['destination']);keep=None
    if dest.exists():
        if plan.get('restore_album') or not t.settings()['resolve_single_collisions']:m.err(409,'Destination exists. Review before moving.')
        dest,kind,stamp=m.v131.collision_target(p,dest,plan)
        if kind=='identical':keep={'signature':stamp,'identity':list(t.file_identity(dest))}
    with m.db() as c:
        if locked(dest.relative_to(v.music_root()).as_posix(),c):m.err(409,'Destination already queued; retry after synchronized relocation.')
    rid=uuid.uuid4().hex
    r={'path':plan['path'],'destination':dest.relative_to(v.music_root()).as_posix(),'state':'staging',
       'rid':rid,'actor':actor,'manual':manual,'before':plan['signature'],'created':m.now(),'keep':keep,
       'restore_album':plan.get('restore_album',False),'message':'Normalizing metadata at the original path.'}
    save(r)
    staged=plan|{'move':False,'destination':plan['path']}
    try:
        record=t._repair(staged,actor,manual,stage_id=rid,move_stage=True,force_full=bool(keep))
        r.update(state='tagged',signature=record['after'],identity=list(t.file_identity(p)),message='Metadata verified. Waiting for first Navidrome scan.')
        save(r);event(r,r['message']);return record|{'sync_pending':True,'planned_destination':r['destination']}
    except Exception:
        # A pre-publication failure can be retried, while a prepared record
        # with changed bytes needs review rather than a blind second edit.
        try:unchanged=t.signature(p)==plan['signature']
        except OSError:unchanged=False
        if unchanged:
            with m.db() as c:c.execute('DELETE FROM v133_moves WHERE path=?',(r['path'],))
        else:review(r,'Metadata stage interrupted; verify source and repair history.')
        raise

def recover_staged(r):
    rec=t.obj('v7_repairs',r['rid'])
    if rec and rec.get('status')=='complete' and rec.get('destination')==r['path']:
        try:
            p=t.safe_file(r['path'])
            if t.signature(p)==rec['after']:
                r.update(state='tagged',signature=rec['after'],identity=list(t.file_identity(p)),message='Recovered verified metadata stage.');save(r);return
        except Exception:pass
    review(r,'Interrupted metadata stage requires review; original file was not moved.')

def start_barrier(rows,phase,status):
    ident=uuid.uuid4().hex
    batch={'id':ident,'phase':phase,'baseline':status.get('lastScan'),'requested':m.now(),'accepted':False}
    # Persist the membership BEFORE asking Navidrome to scan.
    for r in rows:
        r.update(state='waiting_first_scan' if phase=='first' else 'waiting_final_scan',batch=batch,
                 message='Waiting for '+('metadata' if phase=='first' else 'relocation')+' scan.')
    save_many(rows)
    try:
        request_scan()
        batch['accepted']=True
        for r in rows:r['batch']=batch
        save_many(rows)
        event({'state':phase},f'Navidrome {phase} scan requested for {len(rows)} staged files.')
    except Exception:
        # A lost HTTP response is not a confirmed scan. Re-request when idle.
        raise

def completed_barrier(rows,status):
    b=rows[0]['batch']
    if status['scanning']:return False
    if not b.get('accepted'):
        # The service may have restarted between request and commit. Re-run
        # the scan; no file is moved based on an unacknowledged request.
        start_barrier(rows,b['phase'],status);return False
    if status.get('error'):
        if m.now()-b['requested']>=60:start_barrier(rows,b['phase'],status)
        return False
    if not status.get('lastScan') or status['lastScan']==b['baseline']:
        if m.now()-b['requested']>=1800:start_barrier(rows,b['phase'],status)
        return False
    return True

def validate_stage(r,check_policy=True):
    p=t.safe_file(r['path'])
    if t.signature(p)!=r['signature'] or list(t.file_identity(p))!=r['identity']:raise ValueError('Source changed after the metadata stage.')
    rec=t.obj('v7_repairs',r['rid'])
    if not rec or rec.get('status')!='complete' or rec.get('after')!=r['signature'] or rec.get('destination')!=r['path']:raise ValueError('Metadata stage no longer matches repair history.')
    if check_policy and not r['manual']:
        conf=t.settings();rule=m.v12auto.effective(r['path'],m.v12auto.rules())
        if not(conf['enabled'] and conf['auto_apply'] and conf['singles'] and (conf['auto_single_move'] or r['restore_album'])) or rule.get('exclude') or rule.get('singles') is False or rule.get('move') is False:raise m.ServiceError('Automatic relocation disabled or excluded; waiting.')
    if check_policy and not v.write_enabled():raise m.ServiceError('Music library writes disabled; waiting.')
    return p,rec

def publish_move(r):
    """The second stage is a metadata-free, no-overwrite relocation."""
    p,rec=validate_stage(r);dest=v.safe_path(r['destination'])
    t.guard(p,initial=True);fileops.check_parent(p)
    if r['keep']:
        # Already present identical content is a quarantine, not a rename.
        # Preserve both until a full backup and exact decoded hash comparison.
        keep=t.safe_file(r['destination'])
        if list(t.file_identity(keep))!=r['keep']['identity'] or t.signature(keep)!=r['keep']['signature']:raise ValueError('Identical destination changed.')
        h=m.v131.audio_hash(p)
        if not h or h!=m.v131.audio_hash(keep) or list(t.file_identity(p))!=r['identity'] or list(t.file_identity(keep))!=r['keep']['identity']:raise ValueError('Duplicate audio no longer verifies.')
        r.update(state='moving',message='Quarantining verified redundant copy.');save(r)
        q=m.v131.quarantine_identical(rec|{'signature':r['signature']},r['actor'],keep,r['keep']['signature'])
        # Preserve original metadata-stage evidence on the quarantine record.
        r.update(state='moved',final_id=q['id'],final_signature=t.signature(keep),message='Identical copy retained; waiting for final scan.');save(r);return
    if dest.exists():raise ValueError('Destination became occupied after the metadata stage.')
    dest.parent.mkdir(parents=True,exist_ok=True)
    if dest.parent.is_symlink():raise ValueError('Unsafe destination.')
    if t.settings()['protect_imports']:m.v12auto.import_guard(dest.parent)
    if list(t.file_identity(p))!=r['identity']:raise ValueError('Source changed before relocation.')
    # Store exact byte digest before publication for restart recovery.
    r.update(state='moving',digest=t.digest_file(p),message='Publishing unchanged audio at destination.');save(r)
    if list(t.file_identity(p))!=r['identity']:raise ValueError('Source changed before relocation.')
    fileops.operation('publishing unchanged audio',os.link,p,dest)
    try:fileops.operation('removing original after relocation',p.unlink)
    except OSError:
        fileops.operation('rolling back destination',dest.unlink);raise
    finish_move(r,rec,dest)

def finish_move(r,rec,dest):
    if t.signature(dest)!=r['signature'] or t.digest_file(dest)!=r['digest']:raise ValueError('Relocated file failed byte verification.')
    rec.update(move=True,destination=r['destination'],after=t.signature(dest),lidarr_path_review='pending',nav_sync='moved')
    t.put('v7_repairs',rec['id'],rec)
    with m.db() as c:
        pending=bool(c.execute('SELECT 1 FROM v73_pending_genre WHERE path=?',(r['path'],)).fetchone())
        wait=c.execute('SELECT since FROM v12_wait_genre WHERE path=?',(r['path'],)).fetchone()
        if c.execute('SELECT 1 FROM v7_manual WHERE path=?',(r['path'],)).fetchone():
            c.execute('DELETE FROM v7_manual WHERE path=?',(r['destination'],))
            c.execute('UPDATE v7_manual SET path=? WHERE path=?',(r['destination'],r['path']))
        genre_memory=c.execute('SELECT 1 FROM v11_genre_memory WHERE path=?',(r['path'],)).fetchone()
    info=t.current_info(dest);info['repair_signature']=rec['after']
    if genre_memory:m.v11.remember_genre(rec|{'signature':r['signature'],'changes':{},'clear':[]},rec['after'])
    t.mark_changed(r['path'],r['destination'],info);m.v12auto.clear_retry(r['path'])
    with m.db() as c:
        if pending:c.execute('INSERT OR IGNORE INTO v73_pending_genre VALUES(?)',(r['destination'],))
        if wait:c.execute('INSERT OR REPLACE INTO v12_wait_genre VALUES(?,?,?)',(r['destination'],json.dumps(rec['after']),wait[0]))
    r.update(state='moved',final_id=rec['id'],final_signature=rec['after'],message='File relocated without retagging. Waiting for final Navidrome scan.');save(r)
    t.put('v7_runtime','rescan_pending',{'pending':True,'updated':m.now()})
    event(r,r['message']);m.v8.after_move(r['path'],r['actor'])

def recover_moving(r):
    p=v.safe_path(r['path']);dest=v.safe_path(r['destination']);rec=t.obj('v7_repairs',r['rid'])
    if r.get('keep'):
        # If a quarantine completed before the state update, find its durable
        # record before considering any further deletion.
        with m.db() as c:
            q=c.execute("SELECT body FROM v7_repairs WHERE json_extract(body,'$.path')=? AND json_extract(body,'$.keep')=? AND json_extract(body,'$.status')='quarantined' AND json_extract(body,'$.signature[0]')=? AND json_extract(body,'$.signature[1]')=? ORDER BY rowid DESC LIMIT 1",(r['path'],r['destination'],*r['signature'])).fetchone()
        if q and not p.exists() and dest.is_file() and t.signature(dest)==r['keep']['signature']:
            r.update(state='moved',final_id=json.loads(q[0])['id'],final_signature=t.signature(dest),message='Recovered completed quarantine.');save(r);return
        if p.exists() and dest.exists() and list(t.file_identity(p))==r['identity']:
            r['state']='ready';save(r);return
        raise ValueError('Interrupted duplicate quarantine needs review.')
    if dest.is_file() and r.get('digest') and t.signature(dest)==r['signature'] and t.digest_file(dest)==r['digest'] and list(t.file_identity(dest)[:2])==r['identity'][:2]:
        if p.exists():
            if not os.path.samefile(p,dest) or p.stat().st_nlink!=2:raise ValueError('Interrupted move has conflicting source and destination.')
            p.unlink()
        if not rec:raise ValueError('Missing repair history.')
        finish_move(r,rec,dest);return
    if p.exists() and not dest.exists() and list(t.file_identity(p))==r['identity']:
        r['state']='ready';save(r);return
    raise ValueError('Interrupted relocation needs review; files retained.')

def verify_first(rows):
    try:observed=view_db([r['path'] for r in rows])
    except Exception as e:
        for r in rows:defer(r,'Read-only Navidrome verification unavailable: '+str(getattr(e,'detail',e))[:180])
        return
    for r in rows:
        try:
            _,rec=validate_stage(r,False)
            if observed is not None:
                found=[x for x in observed.get(r['path'],[]) if not x['missing']]
                expected={k:vals[0] for k,vals in rec['current_values'].items() if k in ('album','title','artist') and len(vals)==1}|rec['changes']
                if len(found)!=1 or any(k in expected and found[0].get(k)!=expected[k] for k in ('album','title','artist')):
                    review(r,'Navidrome did not index the updated source uniquely; no file moved.');continue
                r['nav_source_id']=str(found[0]['id'])
            r.update(state='ready',message='First scan verified. Ready to relocate.',due=0);save(r)
        except m.ServiceError as e:defer(r,str(e))
        except Exception as e:review(r,str(getattr(e,'detail',e))[:220])

def verify_final(rows):
    try:observed=view_db([p for r in rows for p in (r['path'],r['destination'])])
    except Exception as e:
        for r in rows:defer(r,'Read-only Navidrome verification unavailable: '+str(getattr(e,'detail',e))[:180])
        return
    for r in rows:
        msg='Final Navidrome scan completed.'
        state='complete'
        if observed is not None:
            new=[x for x in observed.get(r['destination'],[]) if not x['missing']]
            old=observed.get(r['path'],[])
            if len(new)!=1:state='review';msg='Destination not uniquely indexed by Navidrome.'
            elif old:state='review';msg='Navidrome retained the old entry. Review the verified source/destination pair; no listening data deleted.'
            else:msg='Relocated file verified in Navidrome; old path cleared.'
        else:msg+=' Exact path verification unavailable without the read-only Navidrome DB.'
        r.update(state=state,message=msg);save(r);event(r,msg)
    pending=t.obj('v7_runtime','rescan_pending',{}) or {}
    if not busy() and pending.get('updated',0)<=rows[0]['batch']['requested']:t.put('v7_runtime','rescan_pending',{'pending':False,'updated':m.now()})

def tick(force=False):
    global _LAST_TICK,_RETRY_AFTER
    if not force and (time.monotonic()-_LAST_TICK<5 or time.monotonic()<_RETRY_AFTER):return
    _LAST_TICK=time.monotonic()
    if not busy() or not t.WORK_LOCK.acquire(False):return
    if not v.SCAN_LOCK.acquire(False):t.WORK_LOCK.release();return
    try:
        with v.LOCK:
            conf=t.settings()
            if not conf['nav_move_sync'] or not conf['nav_rescan']:return
            rows=waiting()
            # First recover any interrupted filesystem transaction.
            for r in rows:
                if r['state']=='staging':recover_staged(r)
                if r['state']=='moving':
                    try:recover_moving(r)
                    except Exception as e:review(r,str(getattr(e,'detail',e))[:220])
            rows=waiting()
            if not rows:return
            # Resume a barrier before starting another, never interleave two
            # requests with ambiguous ownership of the scan completion token.
            barriers=[r for r in rows if r['state'] in ('waiting_first_scan','waiting_final_scan')]
            if barriers:
                batch=[r for r in barriers if r['batch']['id']==barriers[0]['batch']['id']]
                if not force and all(r.get('due',0)>m.now() for r in batch):return
                status=scan_status()
                t.put('v7_runtime','nav-sync-health',{'message':'Navidrome scan connection available.','checked':m.now()})
                if completed_barrier(batch,status):
                    (verify_first if batch[0]['state']=='waiting_first_scan' else verify_final)(batch)
                return
            # Moved files take priority over additional tagging batches.
            moved=[r for r in rows if r['state']=='moved'][:MAX_BATCH]
            ready=[r for r in rows if r['state']=='ready' and (force or r.get('due',0)<=m.now())]
            if ready:
                for r in ready[:MAX_BATCH]:
                    try:publish_move(r)
                    except m.ServiceError as e:defer(r,str(e))
                    except Exception as e:
                        # Preserve recoverable moving state if publication may
                        # have happened; do not mark a half-move complete.
                        if r['state']=='moving':
                            try:recover_moving(r)
                            except Exception as err:review(r,str(getattr(err,'detail',err))[:220])
                        else:
                            kind,_=m.v12auto.classify_error(e)
                            if kind in ('permission','import','space') or isinstance(e,m.HTTPException) and kind=='settling':defer(r,str(getattr(e,'detail',e))[:220])
                            else:review(r,str(getattr(e,'detail',e))[:220])
                moved=[r for r in waiting() if r['state']=='moved'][:MAX_BATCH]
            tagged=[r for r in rows if r['state']=='tagged'][:MAX_BATCH]
            if moved or tagged:
                status=scan_status()
                if not status['scanning']:start_barrier(moved or tagged,'final' if moved else 'first',status)
            t.put('v7_runtime','nav-sync-health',{'message':'Navidrome scan connection available.','checked':m.now()})
    except Exception as e:
        _RETRY_AFTER=time.monotonic()+60
        t.put('v7_runtime','nav-sync-health',{'message':str(getattr(e,'detail',e))[:220],'checked':m.now()})
        LOG.info('Navidrome relocation deferred: %s',str(getattr(e,'detail',e))[:160])
    finally:v.SCAN_LOCK.release();t.WORK_LOCK.release()

def diagnostics(c):
    counts=dict(c.execute("SELECT json_extract(body,'$.state'),COUNT(*) FROM v133_moves GROUP BY 1"))
    rows=[json.loads(x[0]) for x in c.execute("SELECT body FROM v133_moves WHERE json_extract(body,'$.state')!='complete' ORDER BY json_extract(body,'$.updated') DESC LIMIT 100")]
    return {'counts':counts,'rows':[{k:r.get(k) for k in ('path','destination','state','message','created','updated')} for r in rows],
            'key_configured':bool(os.environ.get('NAVIDROME_SCAN_API_KEY','').strip()),'health':t.obj('v7_runtime','nav-sync-health',{}) or {}}
