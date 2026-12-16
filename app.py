"""Music Requestarr: Navidrome-authenticated, Lidarr-backed artist requests."""
import contextlib, copy, hashlib, hmac, json, logging, os, secrets, sqlite3, threading, time, uuid
from pathlib import Path
from urllib.parse import urlsplit
import requests
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles

VERSION = '0.2.0'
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
    return {'mbid':a.get('foreignArtistId'),'name':a.get('artistName','Unknown artist'),'description':str(a.get('disambiguation') or a.get('overview') or '')[:240],'genres':(a.get('genres') or [])[:4],'image':artwork(a.get('foreignArtistId')),'in_lidarr':bool(existing),'monitored':bool(e.get('monitored')),'future':e.get('monitorNewItems'),'albums':s.get('albumCount'),'tracks':s.get('trackFileCount')}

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
    ids=[a['id'] for a in target if not a.get('monitored')]
    for start in range(0,len(ids),100): lid(cfg,'album/monitor','PUT',data={'albumIds':ids[start:start+100],'monitored':True})
    verified=[a for a in lid(cfg,'album',params={'artistId':j['artist_id']}) if eligible(a,p)]
    if not verified or not all(a.get('monitored') for a in verified): raise ServiceError('No eligible releases or some releases remain unmonitored. Retry after metadata refresh.')
    note=f'{len(verified)} known releases monitored; future releases enabled. Soularr handles missing music.'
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
    yield
    stop.set(); t.join(timeout=2)

app=FastAPI(title='Music Requestarr',version=VERSION,docs_url=None,redoc_url=None,openapi_url=None,lifespan=lifespan)
app.mount('/static',StaticFiles(directory=BASE/'static'),name='static')
@app.middleware('http')
async def security(req,call_next):
    if req.method not in ('GET','HEAD','OPTIONS'):
        if req.headers.get('X-Music-Requests')!='1': return JSONResponse({'detail':'Missing same-origin request header.'},403)
        if req.headers.get('sec-fetch-site')=='cross-site': return JSONResponse({'detail':'Cross-site requests blocked.'},403)
        try:
            if int(req.headers.get('content-length','0'))>65536: return JSONResponse({'detail':'Request too large.'},413)
        except ValueError: return JSONResponse({'detail':'Invalid request.'},400)
    res=await call_next(req)
    res.headers['X-Content-Type-Options']='nosniff';res.headers['X-Frame-Options']='DENY';res.headers['Referrer-Policy']='no-referrer'
    res.headers['Content-Security-Policy']="default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' https: data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    if not req.url.path.startswith('/static/'): res.headers['Cache-Control']='no-store'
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
    artists=lid(cfg,'artist/lookup',params={'term':q})
    existing={str(a.get('foreignArtistId','')).lower():a for a in lid(cfg,'artist')}
    return [artist_summary(a,existing.get(str(a.get('foreignArtistId','')).lower())) for a in artists[:30] if a.get('foreignArtistId')]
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
DEFAULT_APPEARANCE={'name':'Music Requestarr','accent':'blue','theme':'paper','logo':'waveform','show_developer':True,'navidrome_public_url':'','update_checks':False}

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
    for key,options in [('accent',('blue','violet','green','rust')),('theme',('paper','midnight','blueprint')),('logo',('waveform','record','initials'))]:
        v=body.get(key,d[key]);d[key]=v if v in options else d[key]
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
    return [{'id':str(a.get('id','')),'title':a.get('name') or a.get('title','Unknown album'),'name':a.get('artist','Unknown artist'),'artist_id':a.get('artistId'),'image':artwork(a.get('artistId') or a.get('artist'))} for a in data.get('albumList2',{}).get('album',[])][:16]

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
    return {'version':VERSION,'configuration':{k:v for k,v in config().items() if k!='lidarr_key'},'appearance':appearance_config(),**tables,'note':'Nonsecret export, not a complete restorable database backup. Contains user and request history.'}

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
