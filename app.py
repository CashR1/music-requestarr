"""Music Requestarr: Navidrome-authenticated, Lidarr-backed artist requests."""
import base64, binascii, datetime as dt, re, struct, random
from collections import Counter
import contextlib, copy, hashlib, hmac, json, logging, os, secrets, sqlite3, threading, time, uuid
from pathlib import Path
from urllib.parse import urlsplit
import requests
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles

VERSION = '0.13.3'
BASE = Path(__file__).resolve().parent
DATA = Path(os.getenv('DATA_DIR', '/data'))
DB = DATA / 'requests.sqlite3'
COOKIE = 'music_requests_session'
TTL = 12*3600
SETUP_TOKEN = os.getenv('SETUP_TOKEN', '')
SECURE = os.getenv('COOKIE_SECURE', 'false').lower() == 'true'
LOG = logging.getLogger('music-requestarr')
REQUIRED = {'album','ep','single'}
SCHEMA = '''CREATE TABLE IF NOT EXISTS config (id INTEGER PRIMARY KEY CHECK(id=1), body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS users (name TEXT PRIMARY KEY, admin INTEGER NOT NULL DEFAULT 0, enabled INTEGER NOT NULL DEFAULT 1, auto INTEGER NOT NULL DEFAULT 0, quota INTEGER, created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS sessions (digest TEXT PRIMARY KEY, name TEXT NOT NULL REFERENCES users(name), expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS jobs (id INTEGER PRIMARY KEY, mbid TEXT UNIQUE NOT NULL, artist TEXT NOT NULL, state TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', artist_id INTEGER, command_id INTEGER, created INTEGER NOT NULL, updated INTEGER NOT NULL, started INTEGER, search_sent INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS subscriptions (name TEXT NOT NULL REFERENCES users(name), job INTEGER NOT NULL REFERENCES jobs(id), created INTEGER NOT NULL, PRIMARY KEY(name,job));
CREATE TABLE IF NOT EXISTS attempts (scope TEXT NOT NULL, ts INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS attempts_scope ON attempts(scope,ts);
CREATE TABLE IF NOT EXISTS v4_settings (id INTEGER PRIMARY KEY CHECK(id=1), body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS v4_job_events (id INTEGER PRIMARY KEY, job INTEGER NOT NULL REFERENCES jobs(id), state TEXT NOT NULL, ts INTEGER NOT NULL);
CREATE TRIGGER IF NOT EXISTS v4_job_insert AFTER INSERT ON jobs BEGIN INSERT INTO v4_job_events(job,state,ts) VALUES(NEW.id,NEW.state,NEW.created); END;
CREATE TRIGGER IF NOT EXISTS v4_job_update AFTER UPDATE OF state ON jobs WHEN OLD.state != NEW.state BEGIN INSERT INTO v4_job_events(job,state,ts) VALUES(NEW.id,NEW.state,NEW.updated); END;
CREATE TABLE IF NOT EXISTS v4_library_daily (day TEXT PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS v4_listening_daily (name TEXT NOT NULL REFERENCES users(name), day TEXT NOT NULL, body TEXT NOT NULL, PRIMARY KEY(name,day));
CREATE TABLE IF NOT EXISTS v4_discovery_days (name TEXT NOT NULL REFERENCES users(name), day TEXT NOT NULL, PRIMARY KEY(name,day));
CREATE TABLE IF NOT EXISTS v4_badges (name TEXT NOT NULL REFERENCES users(name), badge TEXT NOT NULL, earned INTEGER NOT NULL, PRIMARY KEY(name,badge));
CREATE TABLE IF NOT EXISTS v4_competition (name TEXT PRIMARY KEY REFERENCES users(name), enabled INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS community_preferences (name TEXT PRIMARY KEY REFERENCES users(name), leaderboard INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS appearance (id INTEGER PRIMARY KEY CHECK(id=1), body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS audit (id INTEGER PRIMARY KEY, actor TEXT NOT NULL, action TEXT NOT NULL, target TEXT NOT NULL, ts INTEGER NOT NULL);
CREATE TRIGGER IF NOT EXISTS audit_job_insert AFTER INSERT ON jobs BEGIN INSERT INTO audit(actor,action,target,ts) VALUES('system','request created',NEW.artist,NEW.created); END;
CREATE TRIGGER IF NOT EXISTS audit_job_state AFTER UPDATE OF state ON jobs WHEN OLD.state != NEW.state BEGIN INSERT INTO audit(actor,action,target,ts) VALUES('system','state: '||NEW.state,NEW.artist,NEW.updated); END;
'''

def now(): return int(time.time())
def err(status, msg): raise HTTPException(status, msg)
@contextlib.contextmanager
def db():
    c=sqlite3.connect(DB, timeout=15); c.row_factory=sqlite3.Row
    c.execute('PRAGMA foreign_keys=ON')
    try:
        yield c; c.commit()
    except BaseException:
        c.rollback(); raise
    finally: c.close()

def init():
    os.umask(0o077); DATA.mkdir(parents=True, exist_ok=True)
    with db() as c:
        c.execute('PRAGMA journal_mode=WAL'); c.executescript(SCHEMA)
        c.execute('INSERT INTO v4_job_events(job,state,ts) SELECT id,state,updated FROM jobs WHERE NOT EXISTS(SELECT 1 FROM v4_job_events e WHERE e.job=jobs.id)')
        v7.init_defaults(c)
    DB.chmod(0o600)

def config():
    with db() as c: r=c.execute('SELECT body FROM config WHERE id=1').fetchone()
    return json.loads(r[0]) if r else None

def base_url(value):
    s=str(value or '').strip().rstrip('/')
    try: p=urlsplit(s)
    except ValueError: err(400,'Invalid service URL.')
    if p.scheme not in ('http','https') or not p.hostname or p.username or p.password or p.query or p.fragment or len(s)>400:
        err(400,'Enter an HTTP(S) service URL, without credentials, query or fragment.')
    return s

class ServiceError(Exception): pass

def call(base, path, method='GET', params=None, data=None, headers=None, form=None):
    # Do not forward authentication across redirects. Admin-configured services only.
    try:
        with requests.Session() as s:
            s.trust_env=False
            with s.request(method,base+path,params=params,json=data,data=form,headers=headers,timeout=(5,25),allow_redirects=False,stream=True) as r:
                if not 200<=r.status_code<300: raise ServiceError(f'Service returned HTTP {r.status_code}. Check URL, credentials and profiles.')
                chunks=[]; size=0
                for chunk in r.iter_content(65536):
                    size+=len(chunk)
                    if size>24*1024*1024: raise ServiceError('Service response exceeded safety limit.')
                    chunks.append(chunk)
                if not size: return {}
                return json.loads(b''.join(chunks))
    except ServiceError: raise
    except (requests.RequestException, ValueError): raise ServiceError('Service unavailable or response was not JSON.') from None

def lid(cfg,path,method='GET',params=None,data=None):
    return call(cfg['lidarr_url'],'/api/v1/'+path,method,params,data,{'X-Api-Key':cfg['lidarr_key']})

def nav_auth(url,user,password):
    if not user or not password or len(user)>128 or len(password)>1024: raise ServiceError('Invalid credentials.')
    salt=secrets.token_hex(16)
    fields={'u':user,'t':hashlib.md5((password+salt).encode()).hexdigest(),'s':salt,'v':'1.16.1','c':'MusicRequests','f':'json','username':user}
    response=call(url,'/rest/getUser.view','POST',form=fields).get('subsonic-response',{})
    u=response.get('user',{})
    # Do not accept ping-only success or a response for another account.
    if response.get('status')!='ok' or str(u.get('username','')).casefold()!=user.casefold(): raise ServiceError('Navidrome rejected the credentials.')
    return str(u['username']), u.get('adminRole') is True

def nav_health(cfg):
    try:
        with requests.Session() as s:
            s.trust_env=False
            with s.get(cfg['navidrome_url']+'/ping',timeout=(5,10),allow_redirects=False,stream=True) as r:
                return {'connected':r.status_code==200,'note':'HTTP reachability only; login verifies credentials.'}
    except requests.RequestException: raise ServiceError('Navidrome is unreachable.') from None

def soul(cfg):
    if not cfg.get('soularr_url'): return {'connected':False,'note':'Not configured'}
    data=call(cfg['soularr_url'],'/api/failed-imports')
    if not isinstance(data,list): raise ServiceError('Soularr failed-imports endpoint did not return a list.')
    return {'connected':True,'failed_imports':len(data),'note':'Web UI reachable; worker activity is not verified.'}

def names(profile,key,field):
    return {str(i.get(field,{}).get('name','')).strip().casefold() for i in profile.get(key,[]) if i.get('allowed') and isinstance(i.get(field),dict)}

def profile_info(p):
    primary=names(p,'primaryAlbumTypes','albumType'); secondary=names(p,'secondaryAlbumTypes','albumType'); status=names(p,'releaseStatuses','releaseStatus')
    return {'id':p['id'],'name':p['name'],'primary':sorted(primary),'secondary':sorted(secondary),'statuses':sorted(status),'compatible':REQUIRED<=primary and 'official' in status and bool(secondary & {'studio','none'})}

def profiles(cfg):
    stat=lid(cfg,'system/status'); q=lid(cfg,'qualityprofile'); m=lid(cfg,'metadataprofile'); roots=lid(cfg,'rootfolder')
    return {'version':stat.get('version','unknown'),'quality':[{'id':x['id'],'name':x['name']} for x in q],'metadata':[profile_info(x) for x in m],'roots':[{'id':x['id'],'path':x['path']} for x in roots]}

def create_request_profile(cfg):
    existing=lid(cfg,'metadataprofile')
    title='Music Requests - Studio Discography'
    exact=next((p for p in existing if p.get('name')==title),None)
    if exact:
        info=profile_info(exact)
        if info['compatible'] and set(info['primary'])==REQUIRED and set(info['secondary'])<={'studio','none'} and set(info['statuses'])=={'official'}:return info
        raise ServiceError('A profile with this name already exists but differs. Rename it in Lidarr or select a compatible profile.')
    if not existing: raise ServiceError('No Lidarr metadata profile template available.')
    template=next((p for p in existing if p.get('primaryAlbumTypes') and p.get('secondaryAlbumTypes') and p.get('releaseStatuses')),None)
    if not template: raise ServiceError('Lidarr did not provide metadata profile options.')
    profile={'name':title}
    for key,field,allowed in [('primaryAlbumTypes','albumType',REQUIRED),('secondaryAlbumTypes','albumType',{'studio','none'}),('releaseStatuses','releaseStatus',{'official'})]:
        profile[key]=copy.deepcopy(template[key])
        for row in profile[key]:row['allowed']=str(row.get(field,{}).get('name','')).casefold() in allowed
    if not profile_info(profile|{'id':0})['compatible']:raise ServiceError('This Lidarr version does not expose the required profile options. Create a profile manually.')
    created=lid(cfg,'metadataprofile','POST',data=profile)
    return profile_info(lid(cfg,'metadataprofile/'+str(created['id'])))

def validate_profile(cfg):
    p=lid(cfg,'metadataprofile/'+str(cfg['metadata_id'])); info=profile_info(p)
    if not info['compatible']: raise ServiceError('Selected metadata profile must allow Album, EP, Single, Studio and Official releases. Edit or create it in Lidarr.')
    return info

def config_input(body,old=None):
    old=old or {}; cfg={}
    for k in ('navidrome_url','lidarr_url'): cfg[k]=base_url(body.get(k,old.get(k)))
    val=body.get('soularr_url',old.get('soularr_url','')); cfg['soularr_url']=base_url(val) if val else ''
    cfg['lidarr_key']=str(body.get('lidarr_key') or old.get('lidarr_key','')).strip()
    if not cfg['lidarr_key'] or len(cfg['lidarr_key'])>512: err(400,'Lidarr API key required.')
    for k in ('quality_id','metadata_id','quota'):
        try: cfg[k]=int(body.get(k,old.get(k,5 if k=='quota' else 0)))
        except (ValueError,TypeError): err(400,'Invalid profile ID or quota.')
    if not 1<=cfg['quota']<=100: err(400,'Daily limit must be 1–100.')
    cfg['root']=str(body.get('root',old.get('root','')))
    for k in ('auto_approve','search_on_add'):
        cfg[k]=body.get(k,old.get(k,False)) is True
    return cfg

def validate_config(cfg):
    p=profiles(cfg)
    if cfg['quality_id'] not in [x['id'] for x in p['quality']] or cfg['root'] not in [x['path'] for x in p['roots']]: raise ServiceError('Select a valid quality profile and root folder.')
    validate_profile(cfg)
    if cfg['soularr_url']: soul(cfg)
    return p

def digest(token): return hashlib.sha256(token.encode()).hexdigest()
NAV_SESSIONS = {}
NAV_LOCK = threading.Lock()

def session_start(response,name,password=None,url=None):
    tok=secrets.token_urlsafe(32)
    with db() as c:
        c.execute('DELETE FROM sessions WHERE expires<?',(now(),)); c.execute('INSERT INTO sessions VALUES(?,?,?)',(digest(tok),name,now()+TTL))
    if password and url:
        salt=secrets.token_hex(16)
        with NAV_LOCK:
            for k,v in list(NAV_SESSIONS.items()):
                if v[0]<=now(): NAV_SESSIONS.pop(k,None)
            NAV_SESSIONS[digest(tok)]=(now()+TTL,url,{"u":name,"s":salt,"t":hashlib.md5((password+salt).encode()).hexdigest(),"v":"1.16.1","c":"MusicRequestarr","f":"json"})
    response.set_cookie(COOKIE,tok,max_age=TTL,httponly=True,secure=SECURE,samesite='strict',path='/')

def who(req,admin=False):
    token=req.cookies.get(COOKIE,'')
    with db() as c: u=c.execute('SELECT u.* FROM users u JOIN sessions s ON s.name=u.name WHERE s.digest=? AND s.expires>? AND u.enabled=1',(digest(token),now())).fetchone()
    if not u: err(401,'Sign in to continue.')
    if admin and not u['admin']: err(403,'Administrator required.')
    return dict(u)

def verified_admin(cfg,body):
    name,admin=nav_auth(cfg['navidrome_url'],str(body.get('username','')),str(body.get('password','')))
    if not admin: err(403,'A Navidrome administrator is required.')
    try: nav_auth(cfg['navidrome_url'],name,secrets.token_urlsafe(32))
    except ServiceError: pass
    else: err(400,'Navidrome accepted invalid credentials. Use its direct authenticated service URL.')
    return name

def setup_guard(body):
    if config(): err(409,'Setup is already complete.')
    if not SETUP_TOKEN or len(SETUP_TOKEN)<24 or not hmac.compare_digest(str(body.get('setup_token','')),SETUP_TOKEN): err(403,'A valid setup token is required. Check your deployment configuration.')

def rate(req,scope,user='',limit=10,window=300):
    ip=req.client.host if req.client else 'unknown'; keys=[f'{scope}:ip:{ip}']
    if user: keys.append(f'{scope}:user:{str(user).casefold()[:128]}')
    with db() as c:
        c.execute('BEGIN IMMEDIATE'); c.execute('DELETE FROM attempts WHERE ts<?',(now()-3600,))
        for k in keys:
            if c.execute('SELECT count(*) FROM attempts WHERE scope=? AND ts>?',(k,now()-window)).fetchone()[0]>=limit: err(429,'Too many attempts. Try again shortly.')
        c.executemany('INSERT INTO attempts VALUES(?,?)',[(k,now()) for k in keys])

def mbid(v):
    try: return str(uuid.UUID(str(v)))
    except (ValueError,TypeError,AttributeError): err(400,'Invalid MusicBrainz artist ID.')

def find_artist(cfg,mid):
    return next((a for a in lid(cfg,'artist',params={'mbId':mid}) if str(a.get('foreignArtistId','')).lower()==mid),None)

def lookup(cfg,mid):
    results=lid(cfg,'artist/lookup',params={'term':'lidarr:'+mid})
    a=next((a for a in results if str(a.get('foreignArtistId','')).lower()==mid),None)
    if not a: raise ServiceError('Artist could not be resolved by Lidarr.')
    return a

def art(a):
    for v in [a.get('remotePoster')]+[i.get('remoteUrl') for i in a.get('images',[]) if isinstance(i,dict)]:
        if isinstance(v,str) and v.startswith('https://') and len(v)<2000: return v
    return ''

def artist_summary(a,existing=None):
    e=existing or {}; s=e.get('statistics') or {}
    summary={'mbid':a.get('foreignArtistId'),'name':a.get('artistName','Unknown artist'),'description':str(a.get('overview') or a.get('disambiguation') or '')[:240],'genres':(a.get('genres') or [])[:4],'image':artwork(a.get('foreignArtistId')),'in_lidarr':bool(existing),'monitored':bool(e.get('monitored')),'future':e.get('monitorNewItems'),'albums':s.get('albumCount'),'tracks':s.get('trackFileCount')}
    # Preserve already available artwork instead of discarding it and doing a second lookup.
    mid=valid_mid(summary['mbid'])
    if mid:
        hint=v5.seed_artist(mid, a, bool(existing))
        if existing and existing is not a:hint=v5.seed_artist(mid,existing,True) or hint
        if hint:summary['initial_artwork']=hint
        summary.update(art7.hint(mid,summary['name']))
    return summary

def change_job(jid,**values):
    allowed={'state','note','artist_id','command_id','started','search_sent'}
    assert set(values)<=allowed
    values['updated']=now()
    with db() as c: c.execute('UPDATE jobs SET '+','.join(f'{k}=?' for k in values)+' WHERE id=?',(*values.values(),jid))

def eligible(a,p):
    if str(a.get('albumType','')).casefold() not in REQUIRED: return False
    secondary={str(x).casefold() for x in (a.get('secondaryTypes') or [])}
    return secondary <= set(p['secondary'])

def begin_job(cfg,j):
    p=validate_profile(cfg); mid=j['mbid']; a=find_artist(cfg,mid)
    if a:
        # Respect an explicit V0.6 artist pause; restore it from the admin dashboard first.
        with db() as c:
            if c.execute("SELECT 1 FROM v6_pauses WHERE kind='artist' AND ident=?",(a['id'],)).fetchone(): raise ServiceError('Artist monitoring is paused by an administrator. Restore monitoring in Wanted management first.')
        # Do not alter quality, tags, path or folder for existing artists.
        a.update(monitored=True,monitorNewItems='all',metadataProfileId=cfg['metadata_id'])
        lid(cfg,'artist/'+str(a['id']),'PUT',data=a)
    else:
        a=lookup(cfg,mid)
        a={k:v for k,v in a.items() if k not in ('id','path','statistics','nextAlbum','lastAlbum','addOptions')}
        a.update(qualityProfileId=cfg['quality_id'],metadataProfileId=cfg['metadata_id'],rootFolderPath=cfg['root'],monitored=True,monitorNewItems='all',addOptions={'monitor':'all','monitored':True,'searchForMissingAlbums':False})
        a=lid(cfg,'artist','POST',data=a)
    aid=int(a['id']); change_job(j['id'],artist_id=aid,note='Artist saved; refreshing release metadata.')
    cmd=lid(cfg,'command','POST',data={'name':'RefreshArtist','artistIds':[aid]})
    change_job(j['id'],state='refreshing',command_id=int(cmd['id']),note='Waiting for Lidarr metadata refresh.')

def finish_job(cfg,j):
    p=validate_profile(cfg)
    command=lid(cfg,'command/'+str(j['command_id']))
    state=str(command.get('status','')).lower()
    if state in ('failed','aborted','cancelled','orphaned'): raise ServiceError('Lidarr metadata refresh failed. Retry from administration.')
    if state!='completed':
        if now()-(j['started'] or now())>1800: raise ServiceError('Lidarr metadata refresh timed out. Retry after checking Lidarr.')
        return
    artist=lid(cfg,'artist/'+str(j['artist_id']))
    if not artist.get('monitored') or artist.get('monitorNewItems')!='all' or artist.get('metadataProfileId')!=cfg['metadata_id']: raise ServiceError('Artist monitoring or profile changed during refresh. Retry to reconcile.')
    albums=lid(cfg,'album',params={'artistId':j['artist_id']})
    target=[a for a in albums if eligible(a,p)]
    protected=v131.reconciled_ids() if v7.settings()['protect_single_downloads'] else set()
    ids=[a['id'] for a in target if not a.get('monitored') and a['id'] not in protected]
    for start in range(0,len(ids),100): lid(cfg,'album/monitor','PUT',data={'albumIds':ids[start:start+100],'monitored':True})
    verified=[a for a in lid(cfg,'album',params={'artistId':j['artist_id']}) if eligible(a,p)]
    if not verified or not all(a.get('monitored') or a['id'] in protected for a in verified): raise ServiceError('No eligible releases or some releases remain unmonitored. Retry after metadata refresh.')
    note=f'{len(verified)} releases reconciled; future releases enabled. Soularr handles missing music.'
    if cfg.get('search_on_add') and not j.get('search_sent'):
        lid(cfg,'command','POST',data={'name':'MissingAlbumSearch','artistId':j['artist_id']})
        change_job(j['id'],search_sent=1); note+=' Lidarr search queued.'
    change_job(j['id'],state='monitored',note=note)

def worker_step():
    cfg=config()
    if not cfg: return
    # Single worker / one container replica. Interrupted submitting jobs are safe to reconcile by MBID.
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        j=c.execute("SELECT * FROM jobs WHERE state IN ('queued','submitting','refreshing') ORDER BY CASE state WHEN 'queued' THEN 1 ELSE 0 END, updated,id LIMIT 1").fetchone()
        if not j:return
        j=dict(j)
        if j['state']=='queued':
            c.execute("UPDATE jobs SET state='submitting',started=?,updated=? WHERE id=?",(now(),now(),j['id'])); j['state']='submitting';j['started']=now()
    cfg=config()
    try:
        if j['state']=='submitting': begin_job(cfg,j)
        else: finish_job(cfg,j)
    except ServiceError as e: change_job(j['id'],state='failed',note=str(e))
    except Exception:
        LOG.exception('Job %s failed',j['id']); change_job(j['id'],state='failed',note='Unexpected integration error. Check server logs.')

def worker(stop):
    while not stop.is_set():
        try: worker_step()
        except Exception: LOG.exception('Request worker error')
        stop.wait(5)

@contextlib.asynccontextmanager
async def lifespan(app):
    init(); stop=threading.Event(); t=threading.Thread(target=worker,args=(stop,),daemon=True); t.start()
    maintenance=threading.Thread(target=v5.maintenance,args=(stop,),daemon=True); maintenance.start()
    stack=threading.Thread(target=v6.maintenance,args=(stop,),daemon=True); stack.start()
    tagger=threading.Thread(target=v7.maintenance,args=(stop,),daemon=True); tagger.start()
    art_worker=threading.Thread(target=art7.worker,args=(stop,),daemon=True); art_worker.start()
    health_worker=threading.Thread(target=v71.maintenance,args=(stop,),daemon=True); health_worker.start()
    enrichment=threading.Thread(target=v73.maintenance,args=(stop,),daemon=True);enrichment.start()
    history_worker=threading.Thread(target=v10.maintenance,args=(stop,),daemon=True);history_worker.start()
    threading.Thread(target=v12auto.maintenance,args=(stop,),daemon=True).start()
    yield
    stop.set(); t.join(timeout=2); maintenance.join(timeout=2); stack.join(timeout=2); tagger.join(timeout=2); art_worker.join(timeout=2); health_worker.join(timeout=2); enrichment.join(timeout=2)

app=FastAPI(title='Music Requestarr',version=VERSION,docs_url=None,redoc_url=None,openapi_url=None,lifespan=lifespan)
app.mount('/static',StaticFiles(directory=BASE/'static'),name='static')
@app.middleware('http')
async def security(req,call_next):
    if req.method not in ('GET','HEAD','OPTIONS'):
        if req.headers.get('X-Music-Requests')!='1': return JSONResponse({'detail':'Missing same-origin request header.'},403)
        if req.headers.get('sec-fetch-site')=='cross-site': return JSONResponse({'detail':'Cross-site requests blocked.'},403)
        try:
            limit=12*1024*1024 if req.url.path=='/api/v7/artwork/upload' else 2*1024*1024 if req.url.path in ('/api/v76/editor-plan','/api/v76/genre-batch') else 512*1024 if req.url.path in ('/api/v7/settings','/api/v7/config-import') else 65536
            if int(req.headers.get('content-length','0'))>limit: return JSONResponse({'detail':'Request too large.'},413)
        except ValueError: return JSONResponse({'detail':'Invalid request.'},400)
    res=await call_next(req)
    res.headers['X-Content-Type-Options']='nosniff';res.headers['X-Frame-Options']='DENY';res.headers['Referrer-Policy']='no-referrer'
    res.headers['Content-Security-Policy']="default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' https: data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    if not req.url.path.startswith('/static/') or req.url.path.endswith(('.js','.css','.webmanifest')): res.headers['Cache-Control']='no-store'
    return res
@app.exception_handler(RequestValidationError)
async def invalid_body(req,exc):return JSONResponse({'detail':'Invalid request body or parameters.'},422)
@app.exception_handler(ServiceError)
async def service_error(req,exc):return JSONResponse({'detail':str(exc)},502)
@app.get('/')
def home(): return FileResponse(BASE/'static/index.html')
@app.get('/healthz')
def health():return {'ok':True,'version':VERSION}
@app.get('/api/bootstrap')
def bootstrap(req:Request):
    cfg=config();u=None
    if cfg:
        try:u=who(req)
        except HTTPException:pass
    return {'configured':bool(cfg),'setup_ready':bool(SETUP_TOKEN and len(SETUP_TOKEN)>=24),'user':u,'version':VERSION,'secure_cookie':SECURE,'appearance':appearance_config()}
@app.post('/api/setup/profiles')
def setup_profiles(body:dict,req:Request):
    rate(req,'setup',limit=30);setup_guard(body);cfg=config_input(body)
    return profiles(cfg)
@app.post('/api/setup/create-profile')
def setup_create_profile(body:dict,req:Request):
    rate(req,'setup',limit=30);setup_guard(body);cfg=config_input(body);verified_admin(cfg,body)
    return create_request_profile(cfg)
@app.post('/api/setup/test')
def setup_test(body:dict,req:Request):
    rate(req,'setup',limit=30);setup_guard(body);cfg=config_input(body)
    if body.get('service')=='navidrome':return {'connected':True,'name':verified_admin(cfg,body)}
    if body.get('service')=='soularr':return soul(cfg)
    err(400,'Unknown service.')
@app.post('/api/setup')
def setup(body:dict,req:Request,response:Response):
    rate(req,'setup',limit=30);setup_guard(body);cfg=config_input(body)
    name=verified_admin(cfg,body)
    validate_config(cfg)
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        if c.execute('SELECT 1 FROM config').fetchone():err(409,'Already configured.')
        c.execute('INSERT INTO config VALUES(1,?)',(json.dumps(cfg),));c.execute('INSERT INTO users(name,admin,enabled,auto,created) VALUES(?,1,1,1,?)',(name,now()))
    with db() as c:v7.init_defaults(c,name)
    session_start(response,name,str(body.get('password','')),cfg['navidrome_url']);return {'ok':True}
@app.post('/api/login')
def login(body:dict,req:Request,response:Response):
    cfg=config()
    if not cfg:err(409,'Complete setup first.')
    user=str(body.get('username','')).strip();rate(req,'login',user)
    try:name,admin=nav_auth(cfg['navidrome_url'],user,str(body.get('password','')))
    except ServiceError:err(401,'Login failed. Verify Navidrome credentials and connectivity.')
    with db() as c:
        c.execute('INSERT INTO users(name,admin,created) VALUES(?,?,?) ON CONFLICT(name) DO UPDATE SET admin=excluded.admin',(name,int(admin),now()))
        if not c.execute('SELECT enabled FROM users WHERE name=?',(name,)).fetchone()[0]:err(403,'Portal account disabled.')
    with db() as c:v7.init_defaults(c,name)
    session_start(response,name,str(body.get('password','')),cfg['navidrome_url']);return {'ok':True}
@app.post('/api/logout')
def logout(req:Request,response:Response):
    with db() as c:c.execute('DELETE FROM sessions WHERE digest=?',(digest(req.cookies.get(COOKIE,'')),))
    with NAV_LOCK: NAV_SESSIONS.pop(digest(req.cookies.get(COOKIE,'')),None)
    response.delete_cookie(COOKIE,path='/',secure=SECURE,samesite='strict');return {'ok':True}
@app.get('/api/search')
def search(req:Request,q:str=''):
    u=who(req);q=q.strip()
    if not 2<=len(q)<=100:err(400,'Enter 2–100 characters.')
    rate(req,'search',u['name'],limit=60,window=60);cfg=config()
    # Direct MusicBrainz artist link/UUID, exact local matches, then Lidarr's search.
    direct=valid_mid(q)
    if not direct:
        try:
            link=urlsplit(q)
            if link.scheme in ('http','https') and link.hostname in ('musicbrainz.org','www.musicbrainz.org') and re.fullmatch(r'/artist/[0-9a-fA-F-]{36}/?',link.path):direct=valid_mid(link.path.strip('/').split('/')[-1])
        except ValueError:pass
    existing={str(a.get('foreignArtistId','')).lower():a for a in dicts(lid(cfg,'artist'))}
    query=q.casefold().strip()
    local=[a for mid,a in existing.items() if (mid==direct if direct else query in str(a.get('artistName','')).casefold())]
    try:artists=lid(cfg,'artist/lookup',params={'term':'lidarr:'+direct if direct else q})
    except ServiceError:
        if not local:raise
        artists=[]
    def rank(a):
        name=str(a.get('artistName','')).casefold().strip()
        return (0 if direct and valid_mid(a.get('foreignArtistId'))==direct or name==query else 4 if 'tribute' in name or 'tribute' in str(a.get('disambiguation','')).casefold() else 1 if name.startswith(query) else 2 if query in name else 3)
    # A name is not an identity. Only deduplicate identical MusicBrainz IDs.
    merged={}
    for a in dicts(artists)+local:
        mid=valid_mid(a.get('foreignArtistId'))
        if mid and (not direct or mid==direct):merged.setdefault(mid,a)
    ordered=sorted(merged.values(),key=rank)
    return [artist_summary(a,existing.get(str(a.get('foreignArtistId','')).lower())) for a in ordered[:30]]

@app.post('/api/requests')
def request_artist(body:dict,req:Request):
    u=who(req);cfg=config();mid=mbid(body.get('mbid'));rate(req,'request',u['name'],limit=20)
    a=find_artist(cfg,mid) or lookup(cfg,mid);name=str(a.get('artistName') or '').strip()
    if not name:err(502,'Artist has no name.')
    with db() as c:
        c.execute('BEGIN IMMEDIATE');j=c.execute('SELECT * FROM jobs WHERE mbid=?',(mid,)).fetchone()
        if j and c.execute('SELECT 1 FROM subscriptions WHERE name=? AND job=?',(u['name'],j['id'])).fetchone():return {'id':j['id'],'state':j['state'],'already_requested':True}
        limit=u['quota'] if u['quota'] is not None else cfg['quota'];used=c.execute('SELECT count(*) FROM subscriptions WHERE name=? AND created>?',(u['name'],now()-86400)).fetchone()[0]
        if not u['admin'] and used>=limit:err(429,'Daily artist request limit reached.')
        state='queued' if u['admin'] or u['auto'] or cfg['auto_approve'] else 'pending'
        if not j:
            jid=c.execute('INSERT INTO jobs(mbid,artist,state,created,updated) VALUES(?,?,?,?,?)',(mid,name,state,now(),now())).lastrowid
        else:
            jid=j['id'];state=j['state']
        c.execute('INSERT INTO subscriptions VALUES(?,?,?)',(u['name'],jid,now()))
        c.execute('INSERT INTO audit(actor,action,target,ts) VALUES(?,?,?,?)',(u['name'],'requested',name,now()))
    return {'id':jid,'state':state}
@app.get('/api/requests')
def get_requests(req:Request):
    u=who(req)
    with db() as c:
        rows=c.execute('SELECT j.*,s.created AS requested_at FROM jobs j JOIN subscriptions s ON s.job=j.id WHERE s.name=? ORDER BY s.created DESC LIMIT 200',(u['name'],)).fetchall()
    return [dict(r) for r in rows]
@app.get('/api/requests/{jid}/progress')
def progress(jid:int,req:Request):
    u=who(req)
    with db() as c:
        j=c.execute('SELECT * FROM jobs WHERE id=?',(jid,)).fetchone();sub=c.execute('SELECT 1 FROM subscriptions WHERE name=? AND job=?',(u['name'],jid)).fetchone()
    if not j or not (u['admin'] or sub):err(404,'Request not found.')
    if not j['artist_id']:return {'available':False,'note':'Artist not submitted yet.'}
    rate(req,'progress',u['name'],limit=60,window=60);cfg=config();a=lid(cfg,'artist/'+str(j['artist_id']));p=profile_info(lid(cfg,'metadataprofile/'+str(a['metadataProfileId'])));albums=[x for x in lid(cfg,'album',params={'artistId':j['artist_id']}) if eligible(x,p)]
    total=len(albums);mon=sum(bool(x.get('monitored')) for x in albums);complete=sum((x.get('statistics') or {}).get('totalTrackCount',0)>0 and (x.get('statistics') or {}).get('trackFileCount',0)>=(x.get('statistics') or {}).get('totalTrackCount',0) for x in albums)
    return {'available':True,'albums':total,'monitored':mon,'complete':complete,'future':a.get('monitorNewItems'),'artist_monitored':bool(a.get('monitored')),'note':'Lidarr file counts, not Navidrome playback or Soularr download progress.'}
@app.get('/api/admin/settings')
def settings(req:Request):
    who(req,True);cfg=config();return {k:v for k,v in cfg.items() if k!='lidarr_key'}|{'lidarr_key_set':bool(cfg['lidarr_key'])}
@app.post('/api/admin/profiles')
def admin_profiles(body:dict,req:Request):
    who(req,True);return profiles(config_input(body,config()))
@app.post('/api/admin/create-profile')
def admin_create_profile(body:dict,req:Request):
    who(req,True);return create_request_profile(config_input(body,config()))
@app.post('/api/admin/test')
def admin_test(body:dict,req:Request):
    who(req,True);cfg=config_input(body,config())
    if body.get('service')=='navidrome':return {'connected':True,'name':verified_admin(cfg,body)}
    if body.get('service')=='soularr':return soul(cfg)
    err(400,'Unknown service.')
@app.post('/api/admin/settings')
def save_settings(body:dict,req:Request):
    u=who(req,True);old=config();cfg=config_input(body,old)
    # Do not redirect a running job to another backend or profile.
    with db() as c:
        if c.execute("SELECT 1 FROM jobs WHERE state IN ('queued','submitting','refreshing') LIMIT 1").fetchone():err(409,'Wait for active requests to finish before changing settings.')
        if c.execute('SELECT 1 FROM jobs LIMIT 1').fetchone() and cfg['lidarr_url']!=old['lidarr_url']:err(409,'Changing Lidarr instance after requests exist requires a fresh data volume.')
    if cfg['navidrome_url']!=old['navidrome_url']:
        name=verified_admin(cfg,body|{'username':u['name']})
    validate_config(cfg)
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        if c.execute("SELECT 1 FROM jobs WHERE state IN ('queued','submitting','refreshing') LIMIT 1").fetchone():err(409,'Active requests exist.')
        c.execute('UPDATE config SET body=? WHERE id=1',(json.dumps(cfg),))
        if cfg['navidrome_url']!=old['navidrome_url']:c.execute('DELETE FROM sessions')
        c.execute('INSERT INTO audit(actor,action,target,ts) VALUES(?,?,?,?)',(u['name'],'service settings updated','configuration',now()))
    return {'ok':True}
@app.get('/api/admin/status')
def status(req:Request):
    who(req,True);cfg=config();out={}
    for name,fn in [('lidarr',lambda:{'connected':True,'version':lid(cfg,'system/status').get('version')}),('navidrome',lambda:nav_health(cfg)),('soularr',lambda:soul(cfg))]:
        try:out[name]=fn()
        except ServiceError as e:out[name]={'connected':False,'note':str(e)}
    return out
@app.get('/api/admin/jobs')
def admin_jobs(req:Request):
    who(req,True)
    with db() as c: return [dict(x) for x in c.execute('SELECT j.*,(SELECT group_concat(name,\', \') FROM subscriptions WHERE job=j.id) AS requested_by FROM jobs j ORDER BY j.created DESC LIMIT 300')]
@app.post('/api/admin/jobs/{jid}')
def admin_job(jid:int,body:dict,req:Request):
    actor=who(req,True);action=body.get('action')
    with db() as c:
        c.execute('BEGIN IMMEDIATE');j=c.execute('SELECT * FROM jobs WHERE id=?',(jid,)).fetchone()
        if not j:err(404,'Request not found.')
        if action=='approve' and j['state']=='pending' or action=='retry' and j['state'] in ('failed','rejected','monitored'):
            c.execute("UPDATE jobs SET state='queued',note='',command_id=NULL,started=NULL,updated=?,search_sent=0 WHERE id=?",(now(),jid))
        elif action=='reject' and j['state']=='pending':c.execute("UPDATE jobs SET state='rejected',note='Declined by administrator.',updated=? WHERE id=?",(now(),jid))
        else:err(409,'Action unavailable in current state.')
        c.execute('INSERT INTO audit(actor,action,target,ts) VALUES(?,?,?,?)',(actor['name'],action,j['artist'],now()))
    return {'ok':True}
@app.get('/api/admin/users')
def users(req:Request):
    who(req,True)
    with db() as c:return [dict(x) for x in c.execute('SELECT * FROM users ORDER BY name')]
@app.post('/api/admin/users/{name}')
def update_user(name:str,body:dict,req:Request):
    u=who(req,True);enabled=body.get('enabled') is True;auto=body.get('auto') is True;quota=body.get('quota')
    if quota is not None and (type(quota) is not int or not 1<=quota<=100):err(400,'Quota must be 1–100 or blank.')
    if name==u['name'] and not enabled:err(400,'You cannot disable your own account.')
    with db() as c:
        if not c.execute('SELECT 1 FROM users WHERE name=?',(name,)).fetchone():err(404,'User not found.')
        c.execute('UPDATE users SET enabled=?,auto=?,quota=? WHERE name=?',(int(enabled),int(auto),quota,name))
        if not enabled:c.execute('DELETE FROM sessions WHERE name=?',(name,))
        c.execute('INSERT INTO audit(actor,action,target,ts) VALUES(?,?,?,?)',(u['name'],'user permissions updated',name,now()))
    return {'ok':True}

# V0.2 additions: all persistent schema changes are additive.
ART_COUNT=300
THEMES=('paper','midnight','blueprint','forest','sunset','graphite','lavender','sand','ocean','obsidian','terminal','copper','rose','arctic','plum')
DEFAULT_APPEARANCE={'login_title':'Tune in.','login_message':'Sign in with your Navidrome account.','login_art':'ascii','custom_logo':'','name':'Music Requestarr','accent':'blue','theme':'paper','logo':'waveform','show_developer':True,'navidrome_public_url':'','update_checks':False}

def artwork(mid):
    index=int(hashlib.sha256(str(mid or '').lower().encode()).hexdigest()[:16],16)%ART_COUNT
    return f'/static/art/{index:03d}.svg'

def appearance_config():
    with db() as c:r=c.execute('SELECT body FROM appearance WHERE id=1').fetchone()
    return DEFAULT_APPEARANCE | (json.loads(r[0]) if r else {})

@app.post('/api/admin/appearance')
def save_appearance(body:dict,req:Request):
    u=who(req,True); d=appearance_config()
    d['name']=str(body.get('name',d['name'])).strip()[:60] or 'Music Requestarr'
    for key,options in [('accent',('blue','violet','green','rust')),('theme',THEMES),('logo',('waveform','record','initials','custom'))]:
        v=body.get(key,d[key]);d[key]=v if v in options else d[key]
    for key,limit in [('login_title',80),('login_message',240)]:
        if key in body:d[key]=str(body[key]).strip()[:limit] or DEFAULT_APPEARANCE[key]
    if 'login_art' in body and body['login_art'] in ('ascii','002','039','088','147','211','299'):d['login_art']=body['login_art']
    if 'custom_logo' in body:d['custom_logo']=validate_logo(body['custom_logo'])
    if d['logo']=='custom' and not d['custom_logo']:err(400,'Upload a PNG logo first.')
    for key in ('show_developer','update_checks'):
        if key in body:d[key]=body[key] is True
    v=body.get('navidrome_public_url',d['navidrome_public_url']);d['navidrome_public_url']=base_url(v) if v else ''
    with db() as c:
        c.execute('INSERT INTO appearance VALUES(1,?) ON CONFLICT(id) DO UPDATE SET body=excluded.body',(json.dumps(d),))
        c.execute('INSERT INTO audit(actor,action,target,ts) VALUES(?,?,?,?)',(u['name'],'appearance updated','configuration',now()))
    return d

@app.get('/api/community')
def community(req:Request):
    who(req)
    with db() as c:
        query='SELECT j.mbid,j.artist AS name,j.state,j.updated,COUNT(s.name) AS requests,MAX(s.created) AS requested_at FROM jobs j JOIN subscriptions s ON j.id=s.job GROUP BY j.id '
        recent=[dict(r) for r in c.execute(query+'ORDER BY requested_at DESC LIMIT 12')]
        trending=[dict(r) for r in c.execute(query+'ORDER BY requests DESC,requested_at DESC LIMIT 12')]
    return {'recent':recent,'trending':trending}

def album_complete(a):
    st=a.get('statistics') or {}; total=st.get('totalTrackCount') or 0
    return total>0 and (st.get('trackFileCount') or 0)>=total

@app.get('/api/artists/{mid}')
def artist_detail(mid:str,req:Request):
    u=who(req);rate(req,'artist',u['name'],60,60);mid=mbid(mid);cfg=config();a=find_artist(cfg,mid)
    summary=artist_summary(a or lookup(cfg,mid),a); rows=[]
    if a:
        profile=profile_info(lid(cfg,'metadataprofile/'+str(a['metadataProfileId'])))
        rows=[{'id':x['id'],'title':x.get('title','Untitled release'),'type':x.get('albumType','Unknown'),'date':x.get('releaseDate',''),'monitored':bool(x.get('monitored')),'complete':album_complete(x)} for x in lid(cfg,'album',params={'artistId':a['id']}) if eligible(x,profile)]
    with db() as c: j=c.execute('SELECT j.id,j.state FROM jobs j JOIN subscriptions s ON s.job=j.id WHERE j.mbid=? AND s.name=?',(mid,u['name'])).fetchone()
    return summary|{'releases':rows,'release_data_available':bool(a),'request':dict(j) if j else None,'complete':sum(x['complete'] for x in rows),'total':len(rows)}

# Navidrome auth tokens are reusable credentials: keep them only in RAM,
# scoped to the current portal session and verified on each access by Navidrome.
def nav_user_call(req,path,params=None):
    who(req);cfg=config()
    with NAV_LOCK: entry=NAV_SESSIONS.get(digest(req.cookies.get(COOKIE,'')))
    if not entry or entry[0]<=now() or entry[1]!=cfg['navidrome_url']:err(409,'Sign out and sign in again to reconnect your Navidrome library.')
    data=call(entry[1],'/rest/'+path+'.view','POST',form=entry[2]|(params or {})).get('subsonic-response',{})
    if data.get('status')!='ok':err(409,'Navidrome library access unavailable. Sign in again.')
    return data

@app.get('/api/library/recent')
def recent_library(req:Request):
    u=who(req);rate(req,'library',u['name'],30,60)
    data=nav_user_call(req,'getAlbumList2',{'type':'newest','size':16})
    return [{'id':str(a.get('id','')),'title':a.get('name') or a.get('title','Unknown album'),'name':a.get('artist','Unknown artist'),'artist_id':a.get('artistId'),'nav_cover':a.get('coverArt'),'image':artwork(a.get('artistId') or a.get('artist'))} for a in data.get('albumList2',{}).get('album',[])][:16]

@app.get('/api/library/match/{mid}')
def nav_match(mid:str,req:Request):
    u=who(req);rate(req,'navmatch',u['name'],30,60);mid=mbid(mid);cfg=config();a=find_artist(cfg,mid) or lookup(cfg,mid);name=a['artistName']
    data=nav_user_call(req,'search3',{'query':name,'artistCount':25,'albumCount':0,'songCount':0})
    rows=data.get('searchResult3',{}).get('artist',[])
    matches=[x for x in rows if str(x.get('musicBrainzId','')).lower()==mid] or [x for x in rows if str(x.get('name','')).casefold()==name.casefold() and not x.get('musicBrainzId')]
    if len(matches)!=1 or not matches[0].get('id'):return {'found':False,'note':'No unique matching artist in your Navidrome library.'}
    from urllib.parse import quote
    base=appearance_config()['navidrome_public_url'] or cfg['navidrome_url']
    return {'found':True,'url':base+'/#/artist/'+quote(str(matches[0]['id']),safe='')+'/show','note':'Matched artist in your Navidrome library.'}

@app.get('/api/profile')
def user_profile(req:Request):
    u=who(req)
    with db() as c:
        counts={r[0]:r[1] for r in c.execute('SELECT j.state,COUNT(*) FROM jobs j JOIN subscriptions s ON j.id=s.job WHERE s.name=? GROUP BY j.state',(u['name'],))}
        sessions=c.execute('SELECT COUNT(*) FROM sessions WHERE name=? AND expires>?',(u['name'],now())).fetchone()[0]
    return {'name':u['name'],'admin':bool(u['admin']),'created':u['created'],'counts':counts,'sessions':sessions,'quota':u['quota'] or config()['quota']}

@app.post('/api/profile/revoke')
def revoke_sessions(req:Request):
    u=who(req);keep=digest(req.cookies.get(COOKIE,''))
    with db() as c:
        tokens=[r[0] for r in c.execute('SELECT digest FROM sessions WHERE name=? AND digest!=?',(u['name'],keep))]
        c.execute('DELETE FROM sessions WHERE name=? AND digest!=?',(u['name'],keep))
    with NAV_LOCK:
        for t in tokens:NAV_SESSIONS.pop(t,None)
    return {'revoked':len(tokens)}

@app.get('/api/admin/audit')
def audit_log(req:Request):
    who(req,True)
    with db() as c:return [dict(x) for x in c.execute('SELECT * FROM audit ORDER BY id DESC LIMIT 200')]

@app.get('/api/admin/export')
def export_config(req:Request):
    who(req,True)
    with db() as c:
        tables={t:[dict(r) for r in c.execute('SELECT * FROM '+t)] for t in ('users','jobs','subscriptions','audit')}
    return {'version':VERSION,'configuration':{k:v for k,v in config().items() if k!='lidarr_key'},'appearance':appearance_config(),'discovery_integrations':{k:v for k,v in v4_settings().items() if k!='slskd_key'},**tables,'note':'Nonsecret export, not a complete restorable database backup. Contains user and request history.'}

@app.get('/api/admin/update')
def check_update(req:Request):
    u=who(req,True);rate(req,'update',u['name'],5,300)
    if not appearance_config()['update_checks']:return {'enabled':False}
    import re
    data=call('https://api.github.com','/repos/CashR1/music-requestarr/releases',params={'per_page':20})
    versions=[]
    for r in data:
        tag=str(r.get('tag_name',''))
        if not r.get('draft') and re.fullmatch(r'v?\d+\.\d+\.\d+',tag):versions.append((tuple(map(int,tag.lstrip('v').split('.'))),tag))
    latest=max(versions,default=(tuple(map(int,VERSION.split('.'))),'v'+VERSION))
    return {'enabled':True,'current':VERSION,'latest':latest[1],'update_available':latest[0]>tuple(map(int,VERSION.split('.'))),'url':'https://github.com/CashR1/music-requestarr/releases'}

@app.get('/sw.js')
def service_worker():
    return FileResponse(BASE/'static/sw.js',media_type='application/javascript',headers={'Cache-Control':'no-store'})

@app.get('/api/artwork/{mid}')
def artist_art(mid:str):
    # Public, immutable decorative art; no library data or remote fetch.
    index=artwork(mbid(mid)).split('/')[-1]
    return FileResponse(BASE/'static/art'/index,media_type='image/svg+xml')

# v0.3: read-only discovery, activity and opt-in community features.
def validate_logo(value):
    """Only small PNG raster images, never active SVG or arbitrary URL content."""
    if value=='':return ''
    if not isinstance(value,str) or not value.startswith('data:image/png;base64,') or len(value)>48000:err(400,'Logo must be a small PNG (maximum 35 KB).')
    try:
        raw=base64.b64decode(value.split(',',1)[1],validate=True)
        if len(raw)<33 or raw[:8]!=b'\x89PNG\r\n\x1a\n' or raw[12:16]!=b'IHDR':raise ValueError()
        w,h=struct.unpack('>II',raw[16:24])
        if not 1<=w<=256 or not 1<=h<=256:raise ValueError()
        # Check complete PNG framing and checksums, reject trailing content.
        pos=8;end=False;image=False
        while pos+12<=len(raw):
            n=struct.unpack('>I',raw[pos:pos+4])[0]; stop=pos+12+n
            if stop>len(raw):raise ValueError()
            typ=raw[pos+4:pos+8]; chunk=raw[pos+4:stop-4]
            if binascii.crc32(chunk)&0xffffffff!=struct.unpack('>I',raw[stop-4:stop])[0]:raise ValueError()
            image|=typ==b'IDAT';pos=stop
            if typ==b'IEND':end=n==0;break
        if not end or not image or pos!=len(raw):raise ValueError()
    except (ValueError,TypeError,struct.error,binascii.Error):err(400,'Invalid PNG logo. Use a raster image up to 256 × 256.')
    return value

@app.get('/branding-icon')
def branding_icon():
    a=appearance_config(); headers={'Cache-Control':'no-store'}
    if a['logo']=='custom' and a['custom_logo']:
        return Response(base64.b64decode(a['custom_logo'].split(',',1)[1]),media_type='image/png',headers=headers)
    return FileResponse(BASE/'static'/('record.svg' if a['logo']=='record' else 'favicon.svg'),media_type='image/svg+xml',headers=headers)

@app.get('/api/discover/random')
def random_artist(req:Request):
    u=who(req);rate(req,'random',u['name'],30,60)
    rows=[a for a in lid(config(),'artist') if a.get('foreignArtistId')]
    if not rows:return {'artist':None,'note':'No artists indexed in Lidarr yet.'}
    a=random.choice(rows);return {'artist':artist_summary(a,a),'note':'Random artist from your server’s Lidarr catalog.'}

@app.get('/api/calendar')
def release_calendar(req:Request,days:int=60):
    u=who(req);rate(req,'calendar',u['name'],20,60);days=max(1,min(days,90));start=dt.datetime.now(dt.timezone.utc).date();end=start+dt.timedelta(days=days)
    rows=lid(config(),'calendar',params={'start':start.isoformat(),'end':end.isoformat(),'includeArtist':'true','unmonitored':'false'})
    out=[]
    for a in rows:
        artist=a.get('artist') or {};date=str(a.get('releaseDate') or '')[:10]
        if not start.isoformat()<=date<=end.isoformat() or not a.get('monitored') or str(a.get('albumType','')).lower() not in REQUIRED:continue
        out.append({'title':a.get('title','Unknown release'),'name':artist.get('artistName','Unknown artist'),'mbid':artist.get('foreignArtistId'),'date':date,'type':a.get('albumType'),'complete':album_complete(a)})
    return {'start':start.isoformat(),'end':end.isoformat(),'releases':sorted(out,key=lambda a:a['date'])[:500],'limited':len(out)>500}

def library_albums(req,kind,size=50):
    d=nav_user_call(req,'getAlbumList2',{'type':kind,'size':size})
    return [a for a in d.get('albumList2',{}).get('album',[]) if isinstance(a,dict)][:size]

def album_summary(a):
    return {'id':str(a.get('id','')),'title':a.get('name') or a.get('title','Unknown album'),'name':a.get('artist','Unknown artist'),'artist_id':a.get('artistId'),'nav_cover':a.get('coverArt'),'play_count':a.get('playCount') if isinstance(a.get('playCount'),int) else None,'image':artwork(a.get('artistId') or a.get('artist'))}

@app.get('/api/profile/listening')
def listening_stats(req:Request):
    u=who(req);rate(req,'listening',u['name'],15,60)
    frequent=library_albums(req,'frequent');recent=library_albums(req,'recent',12)
    top=Counter(a.get('artist') or 'Unknown artist' for a in frequent)
    return {'frequent':[album_summary(a) for a in frequent[:12]],'recent':[album_summary(a) for a in recent],'artists':[{'name':n,'albums':v} for n,v in top.most_common(10)],'sample_size':len(frequent),'note':'Based on up to 50 frequent albums and 12 recently played albums from your Navidrome account. Not lifetime track plays or listening minutes.'}

@app.get('/api/discover/weekly')
def weekly_discovery(req:Request):
    u=who(req);rate(req,'weekly',u['name'],10,60);albums=library_albums(req,'frequent',30)
    favorites={str(a.get('artist','')).casefold() for a in albums if a.get('artist')}
    # Recommendations from the existing Lidarr catalog; no external metadata service required.
    catalog=[a for a in lid(config(),'artist') if a.get('foreignArtistId')]
    tastes=Counter(str(g).casefold() for a in catalog if str(a.get('artistName','')).casefold() in favorites for g in a.get('genres') or [])
    with db() as c:requested={r[0] for r in c.execute('SELECT j.mbid FROM jobs j JOIN subscriptions s ON s.job=j.id WHERE s.name=?',(u['name'],))}
    week=dt.datetime.now(dt.timezone.utc).strftime('%G-W%V')
    candidates=[a for a in catalog if str(a.get('artistName','')).casefold() not in favorites and a['foreignArtistId'] not in requested]
    def rank(a):
        score=sum(tastes[str(g).casefold()] for g in a.get('genres') or [])
        seed=hashlib.sha256((u['name']+'|'+week+'|'+a['foreignArtistId']).encode()).hexdigest()
        return (-score,seed)
    candidates.sort(key=rank)
    return {'week':week,'genres':[g for g,_ in tastes.most_common(5)],'artists':[artist_summary(a,a) for a in candidates[:12]],'note':'Weekly suggestions from the Lidarr catalog, ranked by genres of your frequent Navidrome albums. Falls back to weekly shuffled catalog picks if no genre match exists. Not an external recommendation service.'}

@app.get('/api/community/leaderboard')
def leaderboard(req:Request):
    u=who(req)
    with db() as c:
        rows=[dict(r) for r in c.execute('SELECT u.name,COUNT(s.job) AS requests FROM community_preferences p JOIN users u ON u.name=p.name LEFT JOIN subscriptions s ON s.name=u.name WHERE p.leaderboard=1 AND u.enabled=1 GROUP BY u.name ORDER BY requests DESC,u.name LIMIT 50')]
        pref=c.execute('SELECT leaderboard FROM community_preferences WHERE name=?',(u['name'],)).fetchone()
    return {'participants':rows,'opted_in':bool(pref and pref[0]),'note':'Opt-in only. Your Navidrome username and distinct requested artist count are shown to signed-in users.'}

@app.post('/api/profile/community')
def community_preference(body:dict,req:Request):
    u=who(req);enabled=body.get('leaderboard') is True
    with db() as c:c.execute('INSERT INTO community_preferences VALUES(?,?) ON CONFLICT(name) DO UPDATE SET leaderboard=excluded.leaderboard',(u['name'],int(enabled)))
    return {'opted_in':enabled}

@app.get('/api/profile/achievements')
def achievements(req:Request):
    u=who(req)
    with db() as c:
        count,monitored=c.execute("SELECT COUNT(*),COALESCE(SUM(j.state='monitored'),0) FROM subscriptions s JOIN jobs j ON j.id=s.job WHERE s.name=?",(u['name'],)).fetchone()
    badges=[('First signal','Request your first artist',count,1),('Curator','Request five artists',count,5),('Archivist','Request 25 artists',count,25),('On the radar','Have one requested artist monitored',monitored,1),('Library builder','Have ten requested artists monitored',monitored,10)]
    return {'requests':count,'monitored':monitored,'badges':[{'name':n,'description':d,'progress':v,'target':t,'earned':v>=t} for n,d,v,t in badges]}

ACTIVITY_LOCK=threading.RLock();ACTIVITY_CACHE={}
def cached_activity(key,fn,ttl=30):
    with ACTIVITY_LOCK:
        item=ACTIVITY_CACHE.get(key)
        if item and time.monotonic()-item[0]<ttl:return item[1]
        result=fn();ACTIVITY_CACHE[key]=(time.monotonic(),result)
        if len(ACTIVITY_CACHE)>12:
            oldest=min(ACTIVITY_CACHE,key=lambda k:ACTIVITY_CACHE[k][0]);ACTIVITY_CACHE.pop(oldest,None)
        return result

def soul_log_sample(cfg):
    """Bounded snapshot of upstream SSE stream; never expose raw logs or config."""
    if not cfg.get('soularr_url'):return {'connected':False,'events':[],'note':'Soularr is not configured.'}
    events=[];count=0;size=0;start=time.monotonic();limited=False;reached=False
    try:
        with requests.Session() as s:
            s.trust_env=False
            with s.get(cfg['soularr_url']+'/stream',timeout=(3,1.5),stream=True,allow_redirects=False) as r:
                if r.status_code!=200 or 'text/event-stream' not in r.headers.get('Content-Type',''):raise ServiceError('Soularr log stream unavailable.')
                reached=True
                buf=b''
                for chunk in r.iter_content(256):
                    size+=len(chunk);buf+=chunk
                    if size>512*1024 or time.monotonic()-start>4:limited=True;break
                    while b'\n' in buf:
                        raw,buf=buf.split(b'\n',1)
                        if not raw.startswith(b'data:'):continue
                        line=raw[5:].decode('utf-8','replace').strip();count+=1
                        low=line.lower();kind=None
                        if 'log file not found' in low or 'waiting for log file' in low:kind='Waiting for log file'
                        elif 'failed' in low or 'error' in low:kind='Error / failure reported'
                        elif 'import' in low:kind='Import activity'
                        elif 'download' in low or 'grab' in low:kind='Download activity'
                        elif 'search' in low:kind='Search activity'
                        if kind:
                            stamp=re.search(r'\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:[+-]\d{4}|Z)?',line)
                            events.append({'date':stamp.group(0) if stamp else '', 'event':kind});events=events[-25:]
    except (requests.RequestException,ServiceError):pass
    return {'connected':reached,'events':list(reversed(events)),'lines_sampled':count,'limited':limited,'note':'Bounded sample of Soularr log stream, not guaranteed latest when truncated. Raw logs and credentials are never returned.' if reached else 'Soularr log stream unavailable.'}

def activity_history(cfg):
    start=dt.datetime.now(dt.timezone.utc).date()-dt.timedelta(days=29);daily={str(start+dt.timedelta(days=i)):{'track_imports':0,'download_imports':0} for i in range(30)};events=[];seen=set();limited=False
    # Newest first; bounded paging protects large libraries. Counts are actual history events, not unique albums.
    for page in range(1,11):
        result=lid(cfg,'history',params={'page':page,'pageSize':100,'sortKey':'date','sortDirection':'descending','includeArtist':'true','includeAlbum':'true'})
        rows=result.get('records',[]) if isinstance(result,dict) else result
        if not isinstance(rows,list):raise ServiceError('Lidarr history response unavailable.')
        for r in rows:
            stamp=str(r.get('date',''));day=stamp[:10];typ=str(r.get('eventType','unknown'));ident=r.get('id')
            if ident is not None and ident in seen:continue
            if ident is not None:seen.add(ident)
            if day not in daily:continue
            if typ=='trackFileImported':daily[day]['track_imports']+=1
            if typ=='downloadImported':daily[day]['download_imports']+=1
            if len(events)<40:
                a=r.get('artist') or {};b=r.get('album') or {}
                events.append({'date':stamp,'event':typ,'artist':a.get('artistName',''),'title':b.get('title','')})
        if not rows or len(rows)<100 or any(str(r.get('date',''))[:10]<str(start) for r in rows) or isinstance(result,dict) and result.get('totalRecords',1000000)<=page*100:break
        if page==10:limited=True
    return {'events':events,'daily':[{'date':d,**v} for d,v in daily.items()],'limited':limited,'note':'Lidarr history events, not unique releases or actual transfer percentages. At most 1,000 recent records; counts may be incomplete.' if limited else 'Counts are recorded Lidarr import events, not unique albums. Deleted or pruned history is not recoverable.'}

@app.get('/api/admin/activity')
def activity(req:Request):
    u=who(req,True);rate(req,'activity',u['name'],15,60);cfg=config();key=digest(json.dumps(cfg,sort_keys=True))
    def load():
        out={}
        for label,fn in [('lidarr',lambda:activity_history(cfg)),('soularr',lambda:soul(cfg)),('soularr_logs',lambda:soul_log_sample(cfg))]:
            try:out[label]=fn()
            except ServiceError as e:out[label]={'error':str(e)}
        return out|{'as_of':now()}
    return cached_activity(key,load)

# v0.4: additive data, optional public metadata, read-only acquisition metrics.
from fastapi import Query
V4_DEFAULT={'discovery':True,'slskd_url':'','slskd_key':''}
PUBLIC_LOCK=threading.Lock(); PUBLIC_CACHE={}; PUBLIC_LAST={}; PUBLIC_PROVIDER_LOCKS={k:threading.Lock() for k in ('lb','mb','wd','wiki','commons')}

def v4_settings():
    with db() as c:r=c.execute('SELECT body FROM v4_settings WHERE id=1').fetchone()
    return V4_DEFAULT | (json.loads(r[0]) if r else {})

def public_metadata(provider,path,params,body=None):
    base={'lb':'https://api.listenbrainz.org','mb':'https://musicbrainz.org','wd':'https://www.wikidata.org','wiki':'https://en.wikipedia.org','commons':'https://commons.wikimedia.org'}[provider]
    key=(provider,path,json.dumps(params,sort_keys=True),json.dumps(body,sort_keys=True))
    with PUBLIC_PROVIDER_LOCKS[provider]:
        with PUBLIC_LOCK:
            t=time.monotonic();item=PUBLIC_CACHE.get(key)
            if item and t-item[0]<3600:return item[1]
        delay=1.1-(t-PUBLIC_LAST.get(provider,0))
        if delay>0:time.sleep(delay)
        PUBLIC_LAST[provider]=time.monotonic()
        result=call(base,path,method='POST' if body is not None else 'GET',params=params,data=body,headers={'User-Agent':'MusicRequestarr/0.13.3 (https://github.com/CashR1/music-requestarr)'})
        with PUBLIC_LOCK:
            PUBLIC_CACHE[key]=(time.monotonic(),result)
            if len(PUBLIC_CACHE)>128:PUBLIC_CACHE.pop(min(PUBLIC_CACHE,key=lambda k:PUBLIC_CACHE[k][0]))
        return result

def valid_mid(value):
    try:return str(uuid.UUID(str(value)))
    except (TypeError,ValueError,AttributeError):return None

def integer(value):
    return max(0,value) if isinstance(value,int) and not isinstance(value,bool) else 0

def dicts(value):return [x for x in value if isinstance(x,dict)] if isinstance(value,list) else []

def catalog():
    cfg=config();return cached_activity('v4catalog:'+digest(json.dumps(cfg,sort_keys=True)),lambda:lid(cfg,'artist'),60)

def discovery_rows(rows,hide=False):
    try:existing={str(a.get('foreignArtistId')):a for a in dicts(catalog())}
    except ServiceError:existing=None
    out=[];seen=set()
    for r in rows:
        mid=valid_mid(r.get('artist_mbid') or r.get('similar_artist_mbid') or r.get('id'))
        name=r.get('artist_name') or r.get('similar_artist_name') or r.get('name')
        if not mid or not isinstance(name,str) or not name or mid in seen:continue
        seen.add(mid);a=(existing or {}).get(mid)
        if hide and a and a.get('monitored'):continue
        tags=[str(t.get('name','')) for t in dicts(r.get('tags')) if t.get('name')][:5]
        out.append(artist_summary(a or {'foreignArtistId':mid,'artistName':name[:200],'genres':tags,'disambiguation':r.get('disambiguation','')},a)|{'availability_known':existing is not None,'listen_count':r.get('listen_count')})
    return out

@app.get('/api/v4/discovery')
def external_discovery(req:Request,mode:str='top',q:str='',offset:int=0,hide:bool=False):
    u=who(req);rate(req,'v4discovery',u['name'],15,60)
    if mode!='artist' and not v4_settings()['discovery']:err(403,'External discovery is disabled in Settings.')
    if offset<0 or offset>900:err(400,'Invalid page.')
    if mode=='artist':
        q=q.strip()
        if not 2<=len(q)<=100:err(400,'Enter an artist name (2–100 characters).')
        rows=dicts(lid(config(),'artist/lookup',params={'term':q}))
        rows=[{'id':r.get('foreignArtistId'),'name':r.get('artistName'),'disambiguation':r.get('disambiguation',''),'tags':[{'name':g} for g in r.get('genres') or []]} for r in rows]
        return {'artists':discovery_rows(rows[:100],hide),'note':'Lidarr artist search. Select exact matches before submitting requests.','next_offset':None}
    if mode=='top':
        result=public_metadata('lb','/1/stats/sitewide/artists',{'range':'month','count':24,'offset':offset})
        rows=dicts(result.get('payload',{}).get('artists'));note='ListenBrainz community charts, not worldwide rankings. Artists without a MusicBrainz ID are omitted.'
    elif mode in ('genre','genre_popular'):
        q=q.strip()
        if not 1<=len(q)<=80 or any(not (x.isalnum() or x in ' -&/.,\'') for x in q):err(400,'Enter a genre name, such as Midwest Emo.')
        result=public_metadata('mb','/ws/2/artist',{'query':'tag:"'+q+'"','fmt':'json','limit':24,'offset':offset})
        rows=dicts(result.get('artists'));note='MusicBrainz tag matches, not a popularity ranking.'
        if mode=='genre_popular' and rows:
            ids=[valid_mid(r.get('id')) for r in rows];ids=[i for i in ids if i]
            if ids:
                pop=public_metadata('lb','/1/popularity/artist',{}, {'artist_mbids':ids})
                counts={r.get('artist_mbid'):r.get('total_listen_count') for r in dicts(pop)}
                rows=[r|{'listen_count':counts.get(r.get('id'))} for r in rows]
                rows.sort(key=lambda r:integer(r.get('listen_count')),reverse=True)
            note='MusicBrainz genre search results ranked within this page by all-time ListenBrainz community listens. Not a complete genre chart.'
    elif mode=='similar':
        mid=mbid(q);result=public_metadata('lb','/1/lb-radio/artist/'+mid,{'mode':'medium','max_similar_artists':24,'max_recordings_per_artist':1})
        rows=[]
        if isinstance(result,dict):
            for values in result.values():rows.extend(dicts(values))
        rows=[r for r in rows if r.get('similar_artist_mbid')!=mid];note='ListenBrainz radio related artists.'
    else:err(400,'Unknown discovery mode.')
    artists=discovery_rows(rows,hide)
    if artists:
        with db() as c:c.execute('INSERT OR IGNORE INTO v4_discovery_days VALUES(?,?)',(u['name'],day_utc()))
    return {'artists':artists,'note':note,'next_offset':offset+24 if mode!='similar' and len(rows)==24 and offset<876 else None}

@app.get('/api/v4/integrations')
def v4_integrations(req:Request):
    who(req,True);s=v4_settings();return {'discovery':s['discovery'],'slskd_url':s['slskd_url'],'slskd_key_set':bool(s['slskd_key'])}

@app.post('/api/v4/integrations')
def save_v4_integrations(body:dict,req:Request):
    u=who(req,True);s=v4_settings();url=body.get('slskd_url',s['slskd_url']);url=base_url(url) if url else ''
    key=body.get('slskd_key') or s['slskd_key']
    if not isinstance(key,str) or len(key)>255 or any(ord(c)<32 for c in key):err(400,'Invalid slskd key.')
    if url!=s['slskd_url'] and not body.get('slskd_key'):key=''
    if not url:key=''
    s.update(discovery=body.get('discovery',s['discovery']) is True,slskd_url=url,slskd_key=key)
    with db() as c:
        c.execute('INSERT INTO v4_settings VALUES(1,?) ON CONFLICT(id) DO UPDATE SET body=excluded.body',(json.dumps(s),));c.execute('INSERT INTO audit(actor,action,target,ts) VALUES(?,?,?,?)',(u['name'],'integrations updated','v4 configuration',now()))
    return {'saved':True,'slskd_key_set':bool(key)}

@app.post('/api/v4/bulk')
def bulk_requests(body:dict,req:Request):
    who(req);ids=body.get('mbids')
    if not isinstance(ids,list) or not 1<=len(ids)<=10:err(400,'Select 1–10 artists.')
    ids=list(dict.fromkeys(mbid(x) for x in ids));rows=[]
    for mid in ids:
        try:rows.append({'mbid':mid,'ok':True,**request_artist({'mbid':mid},req)})
        except HTTPException as e:rows.append({'mbid':mid,'ok':False,'error':str(e.detail)})
        except ServiceError as e:rows.append({'mbid':mid,'ok':False,'error':str(e)})
    return {'results':rows}

@app.get('/api/v4/timeline/{jid}')
def request_timeline(jid:int,req:Request):
    u=who(req)
    with db() as c:
        j=c.execute('SELECT * FROM jobs WHERE id=?',(jid,)).fetchone();sub=c.execute('SELECT created FROM subscriptions WHERE name=? AND job=?',(u['name'],jid)).fetchone()
        if not j or not (u['admin'] or sub):err(404,'Request not found.')
        rows=[dict(r) for r in c.execute('SELECT state,ts FROM v4_job_events WHERE job=? ORDER BY ts,id',(jid,))]
    return {'artist':j['artist'],'submitted':sub[0] if sub else j['created'],'events':rows,'note':'State transitions recorded since v0.4. Older requests show their last known state at migration.'}

def transfer_rows(value):
    # slskd groups downloads by remote user, directory and file. Never return peer names or full paths.
    rows=[];stack=[value];visited=0
    while stack and visited<30000 and len(rows)<2000:
        obj=stack.pop();visited+=1
        if isinstance(obj,list):stack.extend(reversed(obj))
        elif isinstance(obj,dict):
            if 'state' in obj and 'filename' in obj:
                size=integer(obj.get('size'));done=integer(obj.get('bytesTransferred'));state=str(obj['state'])[:80]
                rows.append({'file':str(obj['filename']).replace('\\','/').split('/')[-1][:200],'size':size,'bytes':done,'percent':min(100,round(done*100/size,1)) if size else None,'state':state,'average_speed':obj.get('averageSpeed') if isinstance(obj.get('averageSpeed'),(float,int)) else None})
            else:stack.extend(reversed([v for v in obj.values() if isinstance(v,(dict,list))]))
    return rows

@app.get('/api/v4/transfers')
def transfers(req:Request):
    u=who(req,True);rate(req,'v4transfer',u['name'],20,60);s=v4_settings()
    if not s['slskd_url'] or not s['slskd_key']:return {'configured':False,'rows':[]}
    data=cached_activity('slskd:'+digest(s['slskd_url']+s['slskd_key']),lambda:call(s['slskd_url'],'/api/v0/transfers/downloads',headers={'X-API-Key':s['slskd_key']}),10)
    if not isinstance(data,(list,dict)):raise ServiceError('Unrecognized slskd response.')
    rows=transfer_rows(data);return {'configured':True,'rows':rows[:200],'total':len(rows),'note':'Read-only current and retained downloads. Average speed is reported by slskd; retention controls how much history is visible. At most 200 displayed.'}

@app.get('/api/v4/library-health')
def library_health(req:Request):
    u=who(req,True);rate(req,'v4health',u['name'],12,60);cfg=config()
    def load():
        artists=dicts(catalog());stats=[a.get('statistics') or {} for a in artists];total={k:sum(integer(s.get(k)) for s in stats) if all(isinstance(s.get(k),int) for s in stats) else None for k in ['sizeOnDisk','trackFileCount','albumCount']};total['artists']=len(artists)
        # Lidarr artist statistics count indexed albums, not necessarily downloaded albums.
        today=dt.datetime.now(dt.timezone.utc).date().isoformat()
        with db() as c:
            c.execute('INSERT INTO v4_library_daily VALUES(?,?) ON CONFLICT(day) DO UPDATE SET body=excluded.body',(today,json.dumps(total)))
            growth=[{'day':r[0],**json.loads(r[1])} for r in c.execute('SELECT day,body FROM v4_library_daily ORDER BY day DESC LIMIT 365')][::-1]
        try:
            missing=lid(cfg,'wanted/missing',params={'page':1,'pageSize':50,'sortKey':'releaseDate','sortDirection':'descending','includeArtist':'true'});missing_rows=[{'title':str(r.get('title','')),'artist':str((r.get('artist') or {}).get('artistName',''))} for r in dicts(missing.get('records'))];missing_count=missing.get('totalRecords')
        except (ServiceError,AttributeError):missing_rows=[];missing_count=None
        try:
            h=activity_history(cfg);failures=[e for e in h['events'] if 'fail' in e['event'].lower() or 'error' in e['event'].lower()];history_note=h['note']
        except ServiceError:failures=[];history_note='Lidarr history unavailable.'
        try:failed=soul(cfg).get('failed_imports')
        except ServiceError:failed=None
        groups=Counter((e['artist'],e['title']) for e in failures if e['artist'] or e['title'])
        repeated=[{'artist':a,'title':t,'count':n} for (a,t),n in groups.most_common() if n>1]
        return {'totals':total,'growth':growth,'missing':missing_rows,'missing_count':missing_count,'failed_imports':failed,'errors':failures,'repeated_errors':repeated,'note':history_note+' Growth is recorded by daily snapshots and dashboard visits; storage is Lidarr-reported track file size, not disk free space.'}
    return cached_activity('v4health:'+digest(json.dumps(cfg,sort_keys=True)),load,60)

@app.get('/api/v4/collection')
def artist_collection(req:Request,offset:int=0,q:str=''):
    u=who(req);rate(req,'v4collection',u['name'],30,60)
    if offset<0 or offset>100000 or len(q)>100:err(400,'Invalid collection search.')
    # Use the signed-in user's Navidrome library, not global Lidarr catalog.
    d=nav_user_call(req,'getArtists');rows=[]
    for group in dicts(d.get('artists',{}).get('index')):
        for a in dicts(group.get('artist')):
            if q.casefold() not in str(a.get('name','')).casefold():continue
            mid=valid_mid(a.get('musicBrainzId'));rows.append({'name':str(a.get('name','Unknown artist')),'id':str(a.get('id','')),'mbid':mid,'nav_cover':a.get('coverArt'),'image':artwork(mid or a.get('id')),'albums':a.get('albumCount')})
    rows.sort(key=lambda a:a['name'].casefold());return {'artists':rows[offset:offset+48],'total':len(rows),'next_offset':offset+48 if offset+48<len(rows) else None}

def day_utc():return dt.datetime.now(dt.timezone.utc).date().isoformat()

def request_metrics(c,name):
    rows=c.execute('SELECT s.created,j.state FROM subscriptions s JOIN jobs j ON j.id=s.job WHERE s.name=?',(name,)).fetchall();days={dt.datetime.fromtimestamp(r[0],dt.timezone.utc).date() for r in rows};today=dt.date.fromisoformat(day_utc());streak=0;cursor=today if today in days else today-dt.timedelta(days=1)
    while cursor in days:streak+=1;cursor-=dt.timedelta(days=1)
    week=today-dt.timedelta(days=today.weekday());month=today.replace(day=1)
    explored={dt.date.fromisoformat(r[0]) for r in c.execute('SELECT day FROM v4_discovery_days WHERE name=?',(name,))};discovery_streak=0;cursor=today if today in explored else today-dt.timedelta(days=1)
    while cursor in explored:discovery_streak+=1;cursor-=dt.timedelta(days=1)
    return {'discovery_days':len(explored),'discovery_streak':discovery_streak,'monthly_discovery':sum(d>=month for d in explored),'requests':len(rows),'monitored':sum(r[1]=='monitored' for r in rows),'days':len(days),'streak':streak,'weekly':sum(dt.datetime.fromtimestamp(r[0],dt.timezone.utc).date()>=week for r in rows),'monthly':sum(dt.datetime.fromtimestamp(r[0],dt.timezone.utc).date()>=month for r in rows),'yearly':sum(dt.datetime.fromtimestamp(r[0],dt.timezone.utc).year==today.year for r in rows)}

def listening_sample(req):
    albums=library_albums(req,'frequent',50);byid={str(a['id']):a for a in albums if a.get('id')};genres=Counter();artists=set();plays={}
    for i,a in byid.items():
        if a.get('artist'):artists.add(str(a['artist']).casefold())
        if isinstance(a.get('playCount'),int) and a['playCount']>0:plays[i]=a['playCount']
        g=a.get('genre');
        if isinstance(g,str) and g:genres[g]+=1
        elif isinstance(a.get('genres'),list):
            for g in a['genres']:
                if isinstance(g,dict) and g.get('name'):genres[str(g['name'])]+=1
    return {'albums':len(byid),'artists':len(artists),'genres':dict(genres.most_common(20)),'reported_plays':sum(plays.values()),'play_counts':plays,'play_counts_available':bool(plays)}

@app.post('/api/v4/listening-sync')
def sync_listening(body:dict,req:Request):
    u=who(req);rate(req,'v4sync',u['name'],6,60);sample=listening_sample(req);day=day_utc()
    with db() as c:
        c.execute('INSERT INTO v4_listening_daily VALUES(?,?,?) ON CONFLICT(name,day) DO UPDATE SET body=excluded.body',(u['name'],day,json.dumps(sample)))
    return {'synced':day,'albums':sample['albums']}

def listening_metrics(c,name):
    rows=[(r[0],json.loads(r[1])) for r in c.execute('SELECT day,body FROM v4_listening_daily WHERE name=? ORDER BY day',(name,))];latest=rows[-1][1] if rows else {};today=dt.date.fromisoformat(day_utc());week=(today-dt.timedelta(days=today.weekday())).isoformat();month=today.replace(day=1).isoformat();year=today.replace(month=1,day=1).isoformat();counts={'weekly_plays':0,'monthly_plays':0,'yearly_plays':0,'weekly_intervals':0,'monthly_intervals':0,'yearly_intervals':0};prev={}
    # Only compare albums present in two consecutive snapshots, never count lifetime plays as new plays.
    for i,(day,s) in enumerate(rows):
        current=s.get('play_counts',{});delta=sum(max(0,v-prev[k]) for k,v in current.items() if k in prev) if i else 0
        # Cross-boundary intervals cannot be accurately attributed to a period; exclude them.
        for field,start in [('weekly_plays',week),('monthly_plays',month),('yearly_plays',year)]:
            if i and rows[i-1][0]>=start and day>=start and set(current)&set(prev):
                counts[field]+=delta;counts[field.replace('_plays','_intervals')]+=1
        prev=current
    return {**counts,'sample_days':len(rows),'last_sync':rows[-1][0] if rows else None,'sample_albums':latest.get('albums',0),'sample_artists':latest.get('artists',0),'genres':latest.get('genres',{}),'reported_plays':latest.get('reported_plays',0),'play_counts_available':latest.get('play_counts_available',False)}

@app.get('/api/v4/stats')
def v4_stats(req:Request):
    u=who(req)
    with db() as c:r=request_metrics(c,u['name']);l=listening_metrics(c,u['name']);pref=c.execute('SELECT enabled FROM v4_competition WHERE name=?',(u['name'],)).fetchone()
    specs=[('First signal','requests',1),('Curator','requests',5),('Archivist','requests',25),('Collector','requests',50),('Record hunter','requests',100),('On the radar','monitored',1),('Library builder','monitored',10),('Station master','monitored',50),('Regular visitor','days',7),('Dedicated curator','days',30),('Three in a row','streak',3),('Week of discovery','streak',7),('Monthly challenger','monthly',10),('First snapshot','sample_days',1),('Listening explorer','sample_artists',10),('Eclectic ear','sample_artists',25),('Genre traveler','genre_count',5),('Genre navigator','genre_count',10),('Observed listener','weekly_plays',25),('Heavy rotation','monthly_plays',100),('First expedition','discovery_days',1),('Weekend explorer','discovery_streak',3),('Seven-day explorer','discovery_streak',7),('Discovery marathon','discovery_streak',14),('Always curious','discovery_days',30),('Signal seeker','monthly_discovery',15)]
    values=r|l|{'genre_count':len(l['genres'])}
    with db() as c:
        c.executemany('INSERT OR IGNORE INTO v4_badges VALUES(?,?,?)',[(u['name'],n,now()) for n,k,t in specs if values[k]>=t])
        earned={r[0]:r[1] for r in c.execute('SELECT badge,earned FROM v4_badges WHERE name=?',(u['name'],))}
    badges=[{'name':n,'metric':k,'target':t,'progress':values[k],'earned':n in earned,'earned_at':earned.get(n)} for n,k,t in specs]
    return {'requests':r,'listening':l,'badges':badges,'opted_in':bool(pref and pref[0]),'note':'Listening data is sampled from up to 50 frequent albums. Observed increases are lower bounds between snapshots within the period; no exact listening time or lifetime totals. Request streaks count actual UTC days with requests. Discovery streaks count UTC days with successful external discovery results; the search terms are not saved.'}

@app.post('/api/v4/competition')
def competition_preference(body:dict,req:Request):
    u=who(req);enabled=body.get('enabled') is True
    with db() as c:c.execute('INSERT INTO v4_competition VALUES(?,?) ON CONFLICT(name) DO UPDATE SET enabled=excluded.enabled',(u['name'],int(enabled)))
    return {'enabled':enabled}

@app.get('/api/v4/competition')
def competition(req:Request):
    who(req);rows=[]
    with db() as c:
        for r in c.execute('SELECT u.name FROM users u JOIN v4_competition p ON p.name=u.name WHERE u.enabled=1 AND p.enabled=1 LIMIT 200').fetchall():
            name=r[0];m=request_metrics(c,name);l=listening_metrics(c,name);rows.append({'name':name,'weekly_requests':m['weekly'],'weekly_plays':l['weekly_plays'] if l['weekly_intervals'] else None,'request_streak':m['streak'],'discovery_streak':m['discovery_streak'],'monthly_discovery':m['monthly_discovery'],'monthly_requests':m['monthly']})
    rows.sort(key=lambda a:(-a['weekly_requests'],a['name'].casefold()))
    return {'participants':rows,'challenges':[{'name':'Weekly crate digger','metric':'weekly_requests','target':5},{'name':'Monthly curator','metric':'monthly_requests','target':15},{'name':'Steady rotation','metric':'weekly_plays','target':50},{'name':'Three-day request streak','metric':'request_streak','target':3},{'name':'Discovery week','metric':'discovery_streak','target':7},{'name':'Monthly explorer','metric':'monthly_discovery','target':15}],'note':'Opt-in competition. Weekly/monthly UTC request and discovery totals and observed album play-count increases only; no track titles or private listening histories. Listening counts depend on snapshots and are not directly comparable to complete scrobble histories.'}

@app.post('/api/v4/listening-clear')
def clear_listening(body:dict,req:Request):
    u=who(req)
    if body.get('confirm') is not True:err(400,'Confirmation required.')
    with db() as c:
        c.execute('DELETE FROM v4_listening_daily WHERE name=?',(u['name'],))
        c.execute('DELETE FROM v8_listening WHERE name=?',(u['name'],))
        c.execute("DELETE FROM v5_awards WHERE name=? AND badge IN ('Genre atlas','Sound atlas')",(u['name'],))
        c.execute("DELETE FROM v4_badges WHERE name=? AND badge IN ('First snapshot','Listening explorer','Eclectic ear','Genre traveler','Genre navigator','Observed listener','Heavy rotation')",(u['name'],))
    return {'cleared':True}

# Register additive v0.5 routes and schema after the existing application.
import v5
SCHEMA += v5.SCHEMA

import v6
SCHEMA += v6.SCHEMA

import v7
SCHEMA += v7.SCHEMA
import art7

import v71

import v72
SCHEMA += v72.SCHEMA
import v73
SCHEMA += v73.SCHEMA
import v74
SCHEMA += v74.SCHEMA
import v75
import v76

import v8
SCHEMA += v8.SCHEMA

import v9
SCHEMA += v9.SCHEMA

import v10
SCHEMA += v10.SCHEMA

import v11
SCHEMA += v11.SCHEMA
import v12auto
SCHEMA += v12auto.SCHEMA
import v12listen
SCHEMA += v12listen.SCHEMA
import v13
SCHEMA += v13.SCHEMA
import v13listen
SCHEMA += v13listen.SCHEMA

import v131
SCHEMA += v131.SCHEMA
import v132
SCHEMA += v132.SCHEMA
import v133
SCHEMA += v133.SCHEMA
import v133lid
