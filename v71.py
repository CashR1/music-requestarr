"""Reliability and management endpoints. No credentials are returned by API."""
import json, os, re, time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from fastapi import Request
from fastapi.responses import FileResponse
import app as m
import v6 as v
import v7 as t
import v5

def root_diagnostic():
    path=Path(os.getenv('MUSIC_LIBRARY_ROOT','/music'))
    uid=os.getuid();gid=os.getgid()
    out={'path':str(path),'uid':uid,'gid':gid,'mounted':path.is_dir(),'readable':False,'traversable':False,'permission_write':False,'mount_read_only':None,'write_enabled':v.write_enabled()}
    try:
        st=path.stat();out.update(owner=st.st_uid,group=st.st_gid,mode=oct(st.st_mode & 0o777),traversable=os.access(path,os.X_OK),permission_write=os.access(path,os.W_OK))
        out['mount_read_only']=bool(os.statvfs(path).f_flag & getattr(os,'ST_RDONLY',1))
        with os.scandir(path) as it:next(it,None)
        out['readable']=True
    except OSError as e:out['error']=str(e.strerror or e)[:200]
    out['can_scan']=out['readable'] and out['traversable']
    out['can_write']=out['can_scan'] and out['permission_write'] and out['mount_read_only'] is False and out['write_enabled']
    out['guidance']=f'Grant UID {uid} (GID {gid}) read/traverse access to the library and descendants in TrueNAS. For editing, also grant modify access and use a writable mount. Preserve existing ACL entries.' if not out['can_scan'] else 'Root access is working. Descendant permissions are checked during scans. Read-only scanning does not require write access.'
    return out

@m.app.get('/api/v71/diagnostics')
def diagnostics(req:Request):
    m.who(req,True)
    attempts,failed,known,failed_known=v.soul_evidence()
    base=Path(os.getenv('SOULARR_DATA_DIR','/soularr-data'))
    return {'library':root_diagnostic(),'soularr':{'path':str(base),'attempts_readable':known,'attempt_records':len(attempts),'failed_imports_readable':failed_known,'failed_imports':len(failed)},'storage':{'data_writable':os.access(m.DATA,os.W_OK|os.X_OK)},'scan':t.state()}

def conn_extra():
    return t.obj('v71_connections','keys',{}) or {}
def lastfm_key():return conn_extra().get("lastfm_key",os.getenv("LASTFM_API_KEY",""))
def fanart_key():return conn_extra().get('fanart_key',os.getenv('FANART_API_KEY',''))

@m.app.get('/api/v71/connections')
def connections(req:Request):
    m.who(req,True);cfg=m.config() or {};sl=m.v4_settings()
    return {'lidarr_url':cfg.get('lidarr_url',''),'navidrome_url':cfg.get('navidrome_url',''),'soularr_url':cfg.get('soularr_url',''),'slskd_url':sl.get('slskd_url',''),'lidarr_key_set':bool(cfg.get('lidarr_key')),'slskd_key_set':bool(sl.get('slskd_key')),'fanart_key_set':bool(fanart_key()),'lastfm_key_set':bool(lastfm_key()),'fanart_source':'editor' if 'fanart_key' in conn_extra() else 'environment'}

def key_value(body,k,old,required=False):
    val=body.get(k)
    if val in (None,''):return old
    if not isinstance(val,str) or len(val)>512 or any(ord(c)<32 for c in val):m.err(400,'Invalid API key.')
    val=val.strip()
    if required and not val:m.err(400,'Key required.')
    return val

@m.app.post('/api/v71/connections')
def save_connections(body:dict,req:Request):
    u=m.who(req,True)
    if set(body)-{'lidarr_url','lidarr_key','soularr_url','slskd_url','slskd_key','fanart_key','remove_fanart_key','remove_slskd_key','lastfm_key','remove_lastfm_key'}:m.err(400,'Unsupported connection field. Navidrome login and URL are managed in Service configuration.')
    if not m.config():m.err(409,'Complete initial setup first.')
    if t.WORK_LOCK.locked():m.err(409,'Wait for metadata maintenance to finish.')
    old=m.config();sl=m.v4_settings();extra=conn_extra()
    cfg=old.copy();newsl=sl.copy()
    for field in ('lidarr_url','soularr_url'):
        if field in body:cfg[field]=m.base_url(body[field]) if body[field] or field=='lidarr_url' else ''
    if cfg['lidarr_url']!=old['lidarr_url'] and not body.get('lidarr_key'):m.err(400,'Enter a new Lidarr key when changing URL.')
    cfg['lidarr_key']=key_value(body,'lidarr_key',old['lidarr_key'],True)
    if 'slskd_url' in body:newsl['slskd_url']=m.base_url(body['slskd_url']) if body['slskd_url'] else ''
    if newsl['slskd_url']!=sl['slskd_url'] and not body.get('slskd_key'):newsl['slskd_key']=''
    newsl['slskd_key']=key_value(body,'slskd_key',newsl['slskd_key'])
    if body.get('remove_slskd_key') is True:newsl['slskd_key']=''
    if body.get('lastfm_key'):extra['lastfm_key']=key_value(body,'lastfm_key','')
    if body.get('remove_lastfm_key') is True:extra['lastfm_key']=''
    if body.get('fanart_key'):extra['fanart_key']=key_value(body,'fanart_key','')
    if body.get('remove_fanart_key') is True:extra['fanart_key']=''
    lid_changed=cfg['lidarr_url']!=old['lidarr_url'] or cfg['lidarr_key']!=old['lidarr_key']
    if lid_changed:
        # Validate credential/profile before storing, without blocking unrelated key edits on Soularr.
        test=cfg|{'soularr_url':''};m.validate_config(test)
    with v.LOCK,m.db() as c:
        c.execute('BEGIN IMMEDIATE')
        row=c.execute('SELECT body FROM config WHERE id=1').fetchone()
        if json.loads(row[0])!=old:m.err(409,'Connections changed during editing. Reload settings.')
        if lid_changed and c.execute("SELECT 1 FROM jobs WHERE state IN ('queued','submitting','refreshing')").fetchone():m.err(409,'Wait for active requests.')
        if cfg['lidarr_url']!=old['lidarr_url'] and c.execute('SELECT 1 FROM jobs LIMIT 1').fetchone():m.err(409,'Changing Lidarr instance requires a fresh data volume when request history exists.')
        c.execute('UPDATE config SET body=? WHERE id=1',(json.dumps(cfg),))
        c.execute('INSERT INTO v4_settings VALUES(1,?) ON CONFLICT(id) DO UPDATE SET body=excluded.body',(json.dumps(newsl),))
        c.execute("INSERT INTO v71_connections VALUES('keys',?) ON CONFLICT(id) DO UPDATE SET body=excluded.body",(json.dumps(extra),))
        c.execute('INSERT INTO audit(actor,action,target,ts) VALUES(?,?,?,?)',(u['name'],'connection editor saved','settings',m.now()))
    return connections(req)

def health_snapshot():
    cfg=m.config() or {};sl=m.v4_settings()
    def check_lid():
        if not cfg:return {'connected':None,'note':'Not configured'}
        result=m.lid(cfg,'system/status');return {'connected':True,'version':result.get('version')}
    def check_sl():
        if not sl['slskd_url'] or not sl['slskd_key']:return {'connected':None,'note':'Configure URL and key'}
        data=m.call(sl['slskd_url'],'/api/v0/transfers/downloads',headers={'X-API-Key':sl['slskd_key']})
        if not isinstance(data,(list,dict)):raise m.ServiceError('Unexpected transfer response')
        rows=m.transfer_rows(data);return {'connected':True,'retained':len(rows),'note':'Current and retained records'}
    jobs={'Lidarr':check_lid,'Soularr':lambda:m.soul(cfg) if cfg.get('soularr_url') else {'connected':None,'note':'Not configured'},'slskd':check_sl,'Navidrome':lambda:m.nav_health(cfg) if cfg.get('navidrome_url') else {'connected':None,'note':'Not configured'}}
    def run(item):
        name,func=item
        try:return name,func()|{'checked':m.now()}
        except Exception:return name,{'connected':False,'note':'Connection failed. Check service URL and credentials.','checked':m.now()}
    with ThreadPoolExecutor(max_workers=4) as pool:results=dict(pool.map(run,jobs.items()))
    snapshot={'services':results,'checked':m.now(),'library':root_diagnostic()}
    t.put('v7_runtime','service-health',snapshot);return snapshot

@m.app.get('/api/v71/health')
def health(req:Request):
    u=m.who(req,True);m.rate(req,'v71health',u['name'],12,60)
    snapshot=t.obj('v7_runtime','service-health',{}) or {}
    if not snapshot or m.now()-snapshot.get('checked',0)>60:snapshot=health_snapshot()
    return snapshot

@m.app.post('/api/v71/health/test')
def test_health(req:Request):
    u=m.who(req,True);m.rate(req,'v71test',u['name'],4,60)
    return health_snapshot()

def maintenance(stop):
    if stop.wait(35):return
    while not stop.is_set():
        try:
            if m.config():health_snapshot()
        except Exception:pass
        stop.wait(300)

@m.app.get('/api/v71/dismissed')
def dismissed(req:Request):
    m.who(req,True)
    with m.db() as c:return [json.loads(r[0]) for r in c.execute("SELECT body FROM v71_dismissed ORDER BY json_extract(body,'$.ts') DESC LIMIT 500")]

@m.app.post('/api/v71/dismiss')
def dismiss(body:dict,req:Request):
    u=m.who(req,True);ident=body.get('id')
    if not isinstance(ident,str) or not re.fullmatch('[a-f0-9]{32}',ident):m.err(400,'Invalid issue.')
    if t.WORK_LOCK.locked():m.err(409,'Wait for the active maintenance job.')
    with m.db() as c:
        if body.get('restore') is True:c.execute('DELETE FROM v71_dismissed WHERE id=?',(ident,))
        else:
            r=c.execute('SELECT body FROM v7_issues WHERE id=?',(ident,)).fetchone()
            if not r:m.err(404,'Issue no longer available.')
            d=json.loads(r[0]);d.update(actor=u['name'],ts=m.now())
            c.execute('INSERT OR REPLACE INTO v71_dismissed VALUES(?,?)',(ident,json.dumps(d)))
    return {'saved':True}

@m.app.get('/api/v71/tag-activity')
def tag_activity(req:Request):
    m.who(req,True)
    with m.db() as c:
        rows=[json.loads(r[0]) for r in c.execute("SELECT body FROM v7_repairs ORDER BY json_extract(body,'$.ts') DESC LIMIT 60")]
    return {'repairs':rows,'deferred':list((t.obj('v7_runtime','deferred',{}) or {}).values()),'scan':t.state()}

@m.app.get('/api/v71/backups')
def backups(req:Request):
    m.who(req,True);folder=m.DATA/'backups'
    return [{'file':p.name,'size':p.stat().st_size,'ts':int(p.stat().st_mtime)} for p in sorted(folder.glob('requestarr-*.sqlite3'),reverse=True) if p.is_file() and not p.is_symlink()][:30]

@m.app.get('/api/v71/backups/{name}')
def backup_file(name:str,req:Request):
    m.who(req,True)
    if not re.fullmatch(r'requestarr-\d{4}-\d{2}-\d{2}\.sqlite3',name):m.err(404,'Backup not found.')
    p=m.DATA/'backups'/name
    if not p.is_file() or p.is_symlink():m.err(404,'Backup not found.')
    return FileResponse(p,filename=name,media_type='application/octet-stream',headers={'Cache-Control':'no-store'})

@m.app.post('/api/v71/wanted/bulk')
def bulk(body:dict,req:Request):
    u=m.who(req,True);ids=body.get('ids');kind=body.get('kind');action=body.get('action')
    if body.get('confirm') is not True or kind not in ('artist','album') or action not in ('pause','restore') or not isinstance(ids,list) or not 1<=len(ids)<=20 or any(type(i)!=int or i<=0 for i in ids):m.err(400,'Confirm up to 20 monitoring changes.')
    m.rate(req,'v71bulk',u['name'],4,60);results=[]
    with v.LOCK:
        cfg=m.config()
        for ident in dict.fromkeys(ids):
            try:
                if action=='restore':v.restore(cfg,kind,ident,u['name'])
                else:(v.pause_artist if kind=='artist' else v.pause_album)(cfg,ident,u['name'])
                results.append({'id':ident,'ok':True})
            except Exception as e:results.append({'id':ident,'ok':False,'error':str(getattr(e,'detail',e))[:200]})
    return {'results':results}

@m.app.get('/api/v71/pipeline/{jid}')
def pipeline(jid:int,req:Request):
    u=m.who(req);m.rate(req,'v71pipeline',u['name'],15,60)
    timeline=m.request_timeline(jid,req)
    with m.db() as c:j=dict(c.execute('SELECT * FROM jobs WHERE id=?',(jid,)).fetchone())
    stages=[{'service':'Requestarr','state':j['state'],'detail':'Request recorded','verified':True}]
    aid=j.get('artist_id')
    albums=[];queue=[];complete=False
    if aid:
        try:
            cfg=m.config();a=m.lid(cfg,'artist/'+str(aid));albums=m.lid(cfg,'album',params={'artistId':aid})
            if a.get('id')!=aid or not isinstance(albums,list):raise ValueError()
            complete=True
            stages.append({'service':'Lidarr','state':'Monitored' if a.get('monitored') else 'Unmonitored','detail':str(len(albums))+' known releases','verified':True})
        except Exception:stages.append({'service':'Lidarr','state':'Unavailable','verified':False})
    else:stages.append({'service':'Lidarr','state':'Not yet linked','verified':False})
    ids={str(x.get('id')) for x in albums if isinstance(x,dict)}
    attempts,failed,known,_=v.soul_evidence()
    matches={k:x for k,x in attempts.items() if k in ids}
    stages.append({'service':'Soularr','state':'Recorded search failures' if matches else 'No matching failure record' if known and complete else 'Unverified','detail':str(len(matches))+' matching releases; absence does not prove a search occurred','verified':bool(matches)})
    stages.append({'service':'slskd','state':'Unverified','detail':'Transfer records lack a reliable request/album ID; see Music Stack for transfer activity.','verified':False})
    if aid and complete:
        try:
            rows,_,all_pages=v.pages(m.config(),'queue',{'includeArtist':'true','includeAlbum':'true'},limit=5)
            queue=[r for r in rows if v.integer(r.get('artistId') or (r.get('artist') or {}).get('id'))==aid]
        except Exception:all_pages=False
        imported=sum(m.album_complete(x) for x in albums if isinstance(x,dict))
        stages.append({'service':'Lidarr import','state':'Queue activity' if queue else 'Library files reported' if imported else 'Not verified','detail':f'{len(queue)} matching queue entries; {imported} complete releases reported by Lidarr','verified':bool(queue or imported)})
    else:stages.append({'service':'Lidarr import','state':'Unverified','verified':False})
    with m.db() as c:
        # Match exact top-level artist folder, not a substring; this is local metadata evidence only.
        records=[json.loads(r[0]) for r in c.execute("SELECT body FROM v7_repairs WHERE substr(json_extract(body,'$.path'),1,?)=? ORDER BY json_extract(body,'$.ts') DESC LIMIT 30",(len(j['artist'])+1,j['artist']+'/'))]
    stages.append({'service':'Automatic Tagger','state':'Repair history recorded' if records else 'No matching repair record','detail':str(len(records))+' recent matching folder records (not necessarily from this request)','verified':bool(records)})
    try:
        data=m.nav_user_call(req,'search3',{'query':j['artist'],'artistCount':25,'albumCount':0,'songCount':0})
        rows=data.get('searchResult3',{}).get('artist',[])
        found=[r for r in rows if str(r.get('musicBrainzId','')).lower()==j['mbid']] or [r for r in rows if str(r.get('name','')).casefold()==j['artist'].casefold() and not r.get('musicBrainzId')]
        ok=len(found)==1
        stages.append({'service':'Navidrome','state':'Artist found in library' if ok else 'No unique match','detail':'Artist visibility, not proof of a particular release import','verified':ok})
    except Exception:stages.append({'service':'Navidrome','state':'Unverified','verified':False})
    return timeline|{'stages':stages}

def wanted_candidates(data):
    """Determine which wanted rows have *new*, verified failure evidence."""
    s=v.settings();now=m.now();seen=[];pauses={(p['kind'],p['ident']) for p in data['paused']}
    with m.db() as c:
        recent={r[0]:r[1] for r in c.execute("SELECT j.artist_id,MAX(s.created) FROM jobs j JOIN subscriptions s ON s.job=j.id WHERE j.artist_id IS NOT NULL GROUP BY j.artist_id")}
    for r in sorted(data['rows'],key=lambda x:(-(x.get('attempts') or 0),str(x.get('last_failed') or ''))):
        if r['state'] not in ('repeated failures','import failed'):continue
        reason=''
        evidence=[r['attempts'],r['last_failed']]
        if r['state']=='import failed':reason='Import failure needs review, not a search pause.'
        elif not data['complete'] or not data['attempts_available']:reason='Wanted or attempt records are incomplete.'
        elif ('artist',r['artist_id']) in pauses or ('album',r['id']) in pauses:reason='Already has a monitoring snapshot.'
        else:
            try:
                stamp=m.dt.datetime.fromisoformat(r['last_failed']).timestamp()
                if stamp>now+300:reason='Failure timestamp is in the future; check time zone.'
                elif stamp<recent.get(r['artist_id'],0):reason='Newer user request; wait for fresh search evidence.'
            except (TypeError,ValueError,OverflowError):reason='Missing valid failure timestamp.'
            try:
                if r.get('release_date') and m.dt.datetime.fromisoformat(r['release_date']).timestamp()>now:reason='Release is not yet available.'
            except (TypeError,ValueError,OverflowError):pass
            prev=t.obj('v7_runtime','cooldown:'+str(r['id']),{}) or {}
            if not reason and prev.get('evidence')==evidence:reason='Already processed this failure record; waiting for fresh evidence.'
            attempt=t.obj('v7_runtime','pause-retry:'+str(r['id']),{}) or {}
            if not reason and attempt.get('next',0)>now:reason='Safety retry delayed: '+attempt.get('reason','Previous attempt deferred.')
        seen.append(r|{'eligible':not reason,'reason':reason or 'Verified repeated failures; active queue checked before mutation.','evidence':evidence})
    return seen

def slskd_transfer_guard():
    sl=m.v4_settings()
    if not sl.get('slskd_url') or not sl.get('slskd_key'):return
    try:
        data=m.call(sl['slskd_url'],'/api/v0/transfers/downloads',headers={'X-API-Key':sl['slskd_key']})
        if not isinstance(data,(dict,list)):raise ValueError()
        rows=m.transfer_rows(data)
    except Exception:m.err(409,'Cannot verify slskd transfer activity.')
    for r in rows:
        state=r['state'].casefold()
        terminal=any(x in state for x in ('completed','succeeded','failed','errored','cancelled','canceled','rejected','timedout','aborted'))
        if not terminal and (r.get('percent') is None or r['percent']<100):
            m.err(409,'slskd has an unfinished transfer; album association is unavailable. Retry when idle.')

def auto_pause_cycle(cfg,data=None):
    # Caller holds v6.LOCK. At most five successful changes and 25 checks per cycle.
    data=data if data is not None else v.wanted(cfg);candidates=wanted_candidates(data)
    eligible=[r for r in candidates if r['eligible']]
    outcomes=[]
    if not v.settings()['auto_pause_albums']:return {'eligible':len(eligible),'results':[],'note':'Automatic pausing disabled.'}
    if not eligible:return {'eligible':0,'results':[],'note':'No new verified failure evidence.'}
    if v.settings()['protect_imports']:
        try:slskd_transfer_guard()
        except m.HTTPException as e:return {'eligible':len(eligible),'results':[],'note':str(e.detail)}
    done=0
    for row in eligible[:25]:
        if done>=5:break
        ident=row['id']
        try:
            v.pause_album(cfg,ident,'automation')
            t.put('v7_runtime','cooldown:'+str(ident),{'evidence':row['evidence'],'ts':m.now()})
            t.put('v7_runtime','pause-retry:'+str(ident),{})
            outcomes.append({'id':ident,'title':row['title'],'ok':True});done+=1
        except Exception as e:
            reason=str(getattr(e,'detail',e))[:200]
            t.put('v7_runtime','pause-retry:'+str(ident),{'next':m.now()+900,'reason':reason})
            outcomes.append({'id':ident,'title':row['title'],'ok':False,'reason':reason})
    result={'eligible':len(eligible),'results':outcomes,'checked':m.now()}
    t.put('v7_runtime','wanted-auto-last',result)
    return result

@m.app.get('/api/v71/wanted/preview')
def wanted_preview(req:Request):
    u=m.who(req,True);m.rate(req,'v71wantedpreview',u['name'],8,60)
    data=v.wanted();rows=wanted_candidates(data)
    return {'eligible':sum(r['eligible'] for r in rows),'rows':rows[:100],'total':len(rows),'rules':v.settings(),'last':t.obj('v7_runtime','wanted-auto-last',{})}

@m.app.post('/api/v71/wanted/run')
def wanted_run(body:dict,req:Request):
    u=m.who(req,True);m.rate(req,'v71wantedrun',u['name'],3,60)
    if body.get('confirm') is not True:m.err(400,'Review and confirm automatic monitoring changes.')
    with v.LOCK:return auto_pause_cycle(m.config())
