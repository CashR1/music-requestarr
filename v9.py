"""V0.9: per-user library graph and listening intelligence, using Navidrome's API."""
import datetime as dt
import hashlib
import json
import threading
from collections import Counter, defaultdict
from urllib.parse import quote
from fastapi import Request
import app as m
import v5
import v8

SCHEMA = """
CREATE TABLE IF NOT EXISTS v9_tracks(name TEXT NOT NULL REFERENCES users(name), id TEXT NOT NULL, album TEXT NOT NULL, artist TEXT NOT NULL, body TEXT NOT NULL, PRIMARY KEY(name,id));
CREATE INDEX IF NOT EXISTS v9_tracks_album ON v9_tracks(name,album);
CREATE INDEX IF NOT EXISTS v9_tracks_artist ON v9_tracks(name,artist);
CREATE TABLE IF NOT EXISTS v9_albums(name TEXT NOT NULL REFERENCES users(name), id TEXT NOT NULL, body TEXT NOT NULL, PRIMARY KEY(name,id));
CREATE TABLE IF NOT EXISTS v9_observations(name TEXT NOT NULL REFERENCES users(name), day TEXT NOT NULL, track TEXT NOT NULL, plays INTEGER NOT NULL, body TEXT NOT NULL, PRIMARY KEY(name,day,track));
CREATE TABLE IF NOT EXISTS v9_reviews(name TEXT NOT NULL REFERENCES users(name), album TEXT NOT NULL, body TEXT NOT NULL, PRIMARY KEY(name,album));
CREATE TABLE IF NOT EXISTS v9_weekly(name TEXT NOT NULL REFERENCES users(name), week TEXT NOT NULL, body TEXT NOT NULL, PRIMARY KEY(name,week));
CREATE TABLE IF NOT EXISTS v9_goals(name TEXT NOT NULL REFERENCES users(name), week TEXT NOT NULL, body TEXT NOT NULL, PRIMARY KEY(name,week));
CREATE TABLE IF NOT EXISTS v9_recs(id INTEGER PRIMARY KEY, sender TEXT NOT NULL REFERENCES users(name), recipient TEXT NOT NULL REFERENCES users(name), body TEXT NOT NULL, created INTEGER NOT NULL, dismissed INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS v9_rec_recipient ON v9_recs(recipient,dismissed,created);
CREATE TABLE IF NOT EXISTS v9_settings(id INTEGER PRIMARY KEY CHECK(id=1), body TEXT NOT NULL);
"""
LOCK=threading.RLock()
GENRES=['Alternative Rock','Hip-Hop','Rock','Pop','Indie Rock','Emo','Jazz','Folk','Electronic','Punk','R&B','Soul']
def valid_id(x):
    if not isinstance(x,str) or not x.strip() or len(x)>200:m.err(400,'Invalid library ID.')
    return x

def count(x):
    return x if type(x) is int and x>=0 else None

def bounded(x,n=200):
    return v5.plain(x,n)

def album_card(a,base=None):
    if base is None:base=(m.appearance_config()['navidrome_public_url'] or m.config()['navidrome_url']).rstrip('/')
    return {'id':str(a.get('id','')),'title':bounded(a.get('name') or a.get('title') or 'Untitled album'),
            'name':bounded(a.get('artist') or 'Unknown artist'),'artist_id':str(a.get('artistId') or ''),
            'genres':v8.album_genres(a),'song_count':count(a.get('songCount')),'year':count(a.get('year')),
            'nav_cover':a.get('coverArt'),'url':base+'/#/album/'+quote(str(a.get('id','')),safe='')+'/show','image':m.artwork(a.get('artistId') or a.get('artist'))}

def track_card(s,a):
    return {'id':str(s.get('id','')),'title':bounded(s.get('title') or 'Untitled track'),
            'artist':a['name'],'artist_id':a['artist_id'],'album_id':a['id'],'album':a['title'],
            'genre':bounded(s.get('genre') or (a['genres'][0] if len(a['genres'])==1 else ''),180),
            'genres':v8.album_genres(s),'play_count':count(s.get('playCount')),'played':bounded(s.get('played'),50),
            'duration':count(s.get('duration')),'url':a['url']}

def observed_album(req,aid):
    aid=valid_id(aid);name=m.who(req)['name']
    # Serialized read/commit prevents older concurrent reads from rolling counts backward.
    with LOCK:
        raw=m.nav_user_call(req,'getAlbum',{'id':aid}).get('album',{})
        if str(raw.get('id'))!=aid:m.err(404,'Album unavailable.')
        a=album_card(raw);songs=list({str(s['id']):track_card(s,a) for s in m.dicts(raw.get('song')) if s.get('id')}.values())
        a['song_count']=max(len(songs),a['song_count'] or 0)
        a['known']=sum(s['play_count'] is not None for s in songs)
        a['listened']=sum((s['play_count'] or 0)>0 for s in songs)
        a['complete']=a['song_count']>0 and a['listened']==a['song_count']
        day=m.day_utc()
        with m.db() as c:
            old={r[0]:json.loads(r[1]) for r in c.execute('SELECT id,body FROM v9_tracks WHERE name=? AND album=?',(name,aid))}
            # A track moved between albums may retain the same ID.
            for s in songs:
                prev=old.get(s['id'])
                if prev is None:
                    row=c.execute('SELECT body FROM v9_tracks WHERE name=? AND id=?',(name,s['id'])).fetchone()
                    prev=json.loads(row[0]) if row else {}
                p=prev.get('baseline',prev.get('play_count'))
                n=s['play_count']
                # An omitted count is unknown, never an invented zero. Keep last known baseline.
                s['baseline']=n if n is not None else p
                if n is not None and p is not None and n>p:
                    c.execute('INSERT INTO v9_observations VALUES(?,?,?,?,?) ON CONFLICT(name,day,track) DO UPDATE SET plays=plays+excluded.plays,body=excluded.body',
                              (name,day,s['id'],n-p,json.dumps(s)))
                c.execute('INSERT INTO v9_tracks VALUES(?,?,?,?,?) ON CONFLICT(name,id) DO UPDATE SET album=excluded.album,artist=excluded.artist,body=excluded.body',(name,s['id'],aid,a['artist_id'],json.dumps(s)))
            for tid in set(old)-{s['id'] for s in songs}:
                c.execute('DELETE FROM v9_tracks WHERE name=? AND album=? AND id=?',(name,aid,tid))
            c.execute('INSERT INTO v9_albums VALUES(?,?,?) ON CONFLICT(name,id) DO UPDATE SET body=excluded.body',(name,aid,json.dumps(a)))
            review=c.execute('SELECT body FROM v9_reviews WHERE name=? AND album=?',(name,aid)).fetchone()
    return {'album':a,'songs':songs,'review':json.loads(review[0]) if review else {}}

def catalog_page(req,offset):
    if not 0<=offset<=50000:m.err(400,'Invalid library offset.')
    def fetch():
        raw=m.nav_user_call(req,'getAlbumList2',{'type':'alphabeticalByArtist','size':500,'offset':offset})
        base=(m.appearance_config()['navidrome_public_url'] or m.config()['navidrome_url']).rstrip('/')
        albums=[album_card(a,base) for a in m.dicts(raw.get('albumList2',{}).get('album')) if a.get('id')]
        return {'albums':albums,'next_offset':offset+500 if len(albums)==500 and offset<50000 else None}
    return v8.cached(v8.session_key(req,'v9catalog:'+str(offset)),180,fetch)

@m.app.get('/api/v9/catalog')
def catalog(req:Request,offset:int=0):
    u=m.who(req);m.rate(req,'v9catalog',u['name'],120,60)
    return catalog_page(req,offset)

@m.app.get('/api/v9/album')
def album(req:Request,id:str):
    u=m.who(req);m.rate(req,'v9album',u['name'],90,60)
    return observed_album(req,id)

@m.app.get('/api/v9/artist')
def artist(req:Request,id:str):
    u=m.who(req);m.rate(req,'v9artist',u['name'],45,60);valid_id(id)
    raw=m.nav_user_call(req,'getArtist',{'id':id}).get('artist',{})
    if str(raw.get('id'))!=id:m.err(404,'Artist unavailable.')
    base=(m.appearance_config()['navidrome_public_url'] or m.config()['navidrome_url']).rstrip('/')
    a=[album_card(x,base) for x in m.dicts(raw.get('album')) if x.get('id')]
    with m.db() as c:
        tracked={r[0]:json.loads(r[1]) for r in c.execute('SELECT id,body FROM v9_albums WHERE name=?',(u['name'],))}
    import v10
    historical=defaultdict(set)
    history_ready=bool(v10.ready(u['name']))
    if history_ready:
        for t in v10.lifetime(u['name']):
            if t.get('album_id'):historical[t['album_id']].add(t['id'])
    for x in a:
        if x['id'] in tracked:
            saved=tracked[x['id']]
            x.update(known=saved['known'],listened=saved['listened'],complete=saved['complete'])
            if x['song_count'] is None:x['song_count']=saved['song_count']
        if history_ready:
            count=len(historical.get(x['id'],()))
            x.update(listened=count,known=x['song_count'] or count,complete=bool(x['song_count'] and count>=x['song_count']))
    try:
        info=v8.cached(v8.session_key(req,'v9artistinfo:'+id),600,lambda:m.nav_user_call(req,'getArtistInfo2',{'id':id,'count':15,'includeNotPresent':False})).get('artistInfo2',{})
    except (m.ServiceError,m.HTTPException):info={}
    mid=m.valid_mid(raw.get('musicBrainzId') or info.get('musicBrainzId'))
    if not mid:
        # Normalized artist tags may intentionally have no MusicBrainz ID.
        # Use a unique exact match from the configured Lidarr artist catalog.
        try:
            candidates={m.valid_mid(a.get('foreignArtistId')) for a in m.dicts(m.catalog()) if str(a.get('artistName','')).casefold()==str(raw.get('name','')).casefold()}
            candidates.discard(None)
            if len(candidates)==1:mid=next(iter(candidates))
        except (m.ServiceError,m.HTTPException,KeyError,TypeError):pass
    if mid:
        v5.seed_artist(mid,{'artistName':raw.get('name')});v5.enqueue([mid])
    meta=v5.public_profile(mid) if mid else {}
    related=[{'id':str(x['id']),'name':bounded(x.get('name'))} for x in m.dicts(info.get('similarArtist')) if x.get('id') and str(x['id'])!='-1']
    m.v12listen.verify_discography(u['name'],id,a,raw.get('albumCount'))
    return {'id':id,'name':bounded(raw.get('name')),'url':v8.nav_url('artist',id),'albums':a,
            'bio':meta.get('bio') or bounded(info.get('biography'),4000),'bio_provider':meta.get('bio_provider') or 'Navidrome','bio_url':meta.get('bio_url'),
            'image':meta.get('image'),'nav_cover':raw.get('coverArt'),'mbid':mid,'related':related,
            'coverage':{'albums':len(a),'complete':sum(bool(x.get('complete')) for x in a),'known':sum(x.get('known',0) for x in a),
                        'listened':sum(x.get('listened',0) for x in a),'total':sum(x['song_count'] or 0 for x in a) if all(x['song_count'] is not None for x in a) else None}}

@m.app.post('/api/v9/scan')
def scan(body:dict,req:Request):
    u=m.who(req);m.rate(req,'v9scan',u['name'],120,60)
    ids=body.get('albums')
    if not isinstance(ids,list) or not 1<=len(ids)<=8:m.err(400,'Choose 1–8 accessible album IDs per batch.')
    out=[];errors=[]
    for aid in dict.fromkeys(valid_id(x) for x in ids):
        try:out.append(observed_album(req,aid)['album'])
        except (m.ServiceError,m.HTTPException):errors.append(aid)
    return {'albums':out,'failed':errors}

@m.app.post('/api/v9/sync')
def sync(body:dict,req:Request):
    u=m.who(req);m.rate(req,'v9sync',u['name'],20,60)
    import v10
    if v10.ready(u['name']):return {'checked':0,'failed':0,'historical':True,'at':m.now()}
    def fetch():
        frequent,recent=v8.live_sample(req)
        # Recent first; frequent baselines improve coverage of new accounts.
        candidates=list(dict.fromkeys(str(x['id']) for x in recent[:20]+frequent[:8] if x.get('id')))[:24]
        done=0;failed=0;consecutive=0
        for aid in candidates:
            try:observed_album(req,aid);done+=1;consecutive=0
            except (m.ServiceError,m.HTTPException):
                failed+=1;consecutive+=1
                if consecutive>=3:break
        return {'checked':done,'failed':failed,'at':m.now()}
    return v8.cached(v8.session_key(req,'v9sync'),120,fetch)

def private_rows(name):
    with m.db() as c:
        tracks=[json.loads(r[0]) for r in c.execute('SELECT body FROM v9_tracks WHERE name=?',(name,))]
        albums=[json.loads(r[0]) for r in c.execute('SELECT body FROM v9_albums WHERE name=?',(name,))]
        reviews=[json.loads(r[0]) for r in c.execute('SELECT body FROM v9_reviews WHERE name=? ORDER BY json_extract(body,"$.updated") DESC',(name,))]
    return tracks,albums,reviews

def period_stats(rows):
    return {'plays':sum(r[1] for r in rows),'songs':len({r[2]['id'] for r in rows}),
            'artists':len({r[2]['artist_id'] or r[2]['artist'] for r in rows}),
            'albums':len({r[2]['album_id'] for r in rows}),
            'genres':{}}
def stats(rows):
    result=period_stats(rows); genres=Counter();artists=Counter()
    for _,n,s in rows:
        genres[s.get('genre') or 'No genre']+=n;artists[s['artist']]+=n
    return result|{'genres':dict(genres.most_common(12)),'top_artists':dict(artists.most_common(10))}
def observations(name,start='',end='9999-12-31'):
    with m.db() as c:
        return [(r[0],r[1],json.loads(r[2])) for r in c.execute('SELECT day,plays,body FROM v9_observations WHERE name=? AND day>=? AND day<? ORDER BY day',(name,start,end))]

@m.app.get('/api/v9/insights')
def insights(req:Request):
    u=m.who(req);m.rate(req,'v9insight',u['name'],60,60)
    tracks,albums,reviews=private_rows(u['name']);rows=observations(u['name']);today=dt.date.fromisoformat(m.day_utc())
    heat=Counter();months=defaultdict(list);years=defaultdict(list);artists=defaultdict(list)
    for d,n,s in rows:
        if d>=str(today-dt.timedelta(days=364)):heat[d]+=n
        months[d[:7]].append((d,n,s));years[d[:4]].append((d,n,s))
    for s in tracks:artists[s['artist_id'] or s['artist']].append(s)
    completed=Counter(a['artist_id'] or a['name'] for a in albums if a.get('complete'))
    progress=[{'id':ts[0]['artist_id'],'name':ts[0]['artist'],'checked':len(ts),'known':sum(t['play_count'] is not None for t in ts),'listened':sum((t['play_count'] or 0)>0 for t in ts),'complete':completed[k]} for k,ts in artists.items()]
    return {'tracked':len(tracks),'known':sum(s['play_count'] is not None for s in tracks),'listened':sum((s['play_count'] or 0)>0 for s in tracks),
            'albums':len(albums),'complete':sum(bool(a.get('complete')) for a in albums),'artists':sorted(progress,key=lambda p:(-p['listened'],p['name'])),
            'heatmap':dict(heat),'months':[{'period':k,**stats(v)} for k,v in sorted(months.items(),reverse=True)[:36]],
            'years':[{'period':k,**stats(v)} for k,v in sorted(years.items(),reverse=True)],'reviews':reviews,
            'note':'Completion uses reported per-song play counts. Historical totals are baselines; heatmaps and challenges count only increases observed after tracking begins, on the UTC day detected. Unreported counts remain unknown.'}

@m.app.post('/api/v9/review')
def review(body:dict,req:Request):
    u=m.who(req);m.rate(req,'v9review',u['name'],30,60);aid=valid_id(body.get('album'))
    stars=body.get('rating');note=body.get('review','')
    if type(stars) is not int or not 0<=stars<=5 or not isinstance(note,str) or len(note)>2000:m.err(400,'Rating must be 0–5 and review at most 2,000 characters.')
    a=observed_album(req,aid)['album']
    d={'album':a,'rating':stars,'review':note.strip(),'updated':m.now()}
    with m.db() as c:
        if not stars and not note.strip():c.execute('DELETE FROM v9_reviews WHERE name=? AND album=?',(u['name'],aid))
        else:c.execute('INSERT INTO v9_reviews VALUES(?,?,?) ON CONFLICT(name,album) DO UPDATE SET body=excluded.body',(u['name'],aid,json.dumps(d)))
    return {'saved':True}

def seed_order(items,seed):
    return sorted(items,key=lambda x:hashlib.sha256((seed+str(x['id'])).encode()).digest())

@m.app.get('/api/v9/mixes')
def mixes(req:Request):
    u=m.who(req);m.rate(req,'v9mix',u['name'],30,60)
    tracks,_,_=private_rows(u['name']);day=m.day_utc();seed=u['name']+day
    played=[s for s in tracks if (s['play_count'] or 0)>0];unplayed=[s for s in tracks if s['play_count']==0]
    taste=Counter(s['genre'] for s in played if s.get('genre'))
    groups=[]
    for g,_ in taste.most_common(3):
        pool=[s for s in tracks if s.get('genre')==g]
        groups.append({'title':g+' daily mix','description':'From your checked library and listening taste.','songs':seed_order(pool,seed+g)[:25]})
    if not groups:
        groups.append({'title':'Daily library mix','description':'A rotating mix from checked albums.','songs':seed_order(tracks,seed)[:25]})
    old=sorted((s for s in played if s.get('played')),key=lambda s:s['played'])
    groups.append({'title':'Rediscovery radio','description':'Previously played tracks with the oldest reported last-played dates.','songs':old[:25]})
    groups.append({'title':'Unplayed library','description':'Tracks verified by a reported zero play count. Unknown counts excluded.','songs':seed_order(unplayed,seed+'unplayed')[:40]})
    return {'mixes':groups}

@m.app.post('/api/v9/playlist')
def playlist(body:dict,req:Request):
    u=m.who(req);m.rate(req,'v9playlist',u['name'],8,60);ids=body.get('songs');title=body.get('title')
    if not isinstance(title,str) or not 1<=len(title.strip())<=100 or not isinstance(ids,list) or not 1<=len(ids)<=100:m.err(400,'Choose a playlist name and 1–100 songs.')
    ids=list(dict.fromkeys(valid_id(x) for x in ids))
    # Verify each track against current user's observations; server enforces access on playlist creation.
    with m.db() as c:
        mine={r[0] for r in c.execute('SELECT id FROM v9_tracks WHERE name=?',(u['name'],))}
    if not set(ids)<=mine:m.err(400,'Playlist contains unchecked tracks.')
    d=m.nav_user_call(req,'createPlaylist',{'name':title.strip(),'songId':ids})
    ident=(d.get('playlist') or {}).get('id');m.v12listen.playlist_receipt(u['name'],ident)
    return {'created':True,'id':ident}

def week_start():
    today=dt.date.fromisoformat(m.day_utc());return today-dt.timedelta(days=today.weekday())

@m.app.get('/api/v9/weekly')
def weekly(req:Request):
    u=m.who(req);week=str(week_start());m.rate(req,'v9weekly',u['name'],15,60)
    if not m.v4_settings()['discovery'] or not v5.settings()['musicbrainz']:return {'artists':[],'genres':[],'note':'External discovery is disabled by your administrator.'}
    with m.db() as c:
        row=c.execute('SELECT body FROM v9_weekly WHERE name=? AND week=?',(u['name'],week)).fetchone()
    if row and json.loads(row[0]).get('recommendation_version')==11:
        d=json.loads(row[0])
        with m.db() as c:
            excluded={r[0] for r in c.execute("SELECT mid FROM v8_discovery WHERE name=? AND json_extract(body,'$.action')='dismissed'",(u['name'],))}
            excluded.update(r[0] for r in c.execute('SELECT j.mbid FROM jobs j JOIN subscriptions s ON s.job=j.id WHERE s.name=?',(u['name'],)))
        d['artists']=[a for a in d.get('artists',[]) if a['mbid'] not in excluded]
        return d
    d=v8.recommendations(req);d['recommendation_version']=11
    if d.get('artists'):
        with m.db() as c:
            c.execute('INSERT OR REPLACE INTO v9_weekly VALUES(?,?,?)',(u['name'],week,json.dumps(d)))
    return d

@m.app.get('/api/v9/challenges')
def challenges(req:Request):
    u=m.who(req);name=u['name'];start=week_start();week=str(start);end=str(start+dt.timedelta(days=7))
    m.rate(req,'v9goals',name,50,60)
    with m.db() as c:
        row=c.execute('SELECT body FROM v9_goals WHERE name=? AND week=?',(name,week)).fetchone()
    if row:goals=json.loads(row[0])
    else:
        try:
            raw=m.nav_user_call(req,'getAlbumList2',{'type':'random','size':50}).get('albumList2',{})
            base=(m.appearance_config()['navidrome_public_url'] or m.config()['navidrome_url']).rstrip('/')
            albs=[album_card(x,base) for x in m.dicts(raw.get('album')) if x.get('id')]
        except (m.ServiceError,m.HTTPException):albs=[]
        if not albs:albs=catalog_page(req,0)['albums']
        # Pick specific goals from actual accessible albums, stable for the week.
        pool=seed_order([a for a in albs if a['artist_id'] and (a['song_count'] or 0)>0],name+week)
        goals=[{'kind':'artists','title':'Explore 3 different artists','target':3,'shared':True},
               {'kind':'genre','title':'Genre challenge: '+GENRES[start.isocalendar().week%len(GENRES)],'value':GENRES[start.isocalendar().week%len(GENRES)],'target':5,'shared':True}]
        if pool:
            a=pool[0];goals.extend([{'kind':'artist','title':'Listen to '+a['name'],'value':a['artist_id'],'target':min(5,a['song_count']),'shared':False},
                                   {'kind':'album','title':'Listen to '+a['title'],'value':a['id'],'target':a['song_count'],'shared':False}])
            # Goal for a particular track, not merely opening album.
            try:
                ss=observed_album(req,a['id'])['songs']
                if ss:
                    s=seed_order(ss,name+week)[0];goals.append({'kind':'song','title':'Play '+s['title'],'value':s['id'],'target':1,'shared':False})
            except (m.HTTPException,m.ServiceError):pass
            with m.db() as c:c.execute('INSERT OR IGNORE INTO v9_goals VALUES(?,?,?)',(name,week,json.dumps(goals)))
    def progress(g,rows):
        if g['kind']=='artists':return len({s['artist_id'] or s['artist'] for _,_,s in rows})
        field={'genre':'genre','artist':'artist_id','album':'album_id','song':'id'}[g['kind']]
        return len({s['id'] for _,_,s in rows if str(s.get(field,'')).casefold()==g['value'].casefold()})
    rows=observations(name,week,end)
    with m.db() as c:
        names=[r[0] for r in c.execute('SELECT u.name FROM users u JOIN v4_competition p ON u.name=p.name WHERE u.enabled=1 AND p.enabled=1 LIMIT 200')]
    # Only opt-in contestants share scores. No private history, titles or album targets.
    public={n:observations(n,week,end) for n in names}
    return {'start':week,'end':end,'goals':[g|{'progress':progress(g,rows),'leaders':sorted([{'name':n,'progress':progress(g,r)} for n,r in public.items()],key=lambda r:-r['progress'])[:10] if g['shared'] else []} for g in goals],
            'note':'Weekly goals use distinct tracks/artists with recorded listening activity (or play-count increases if historical data is unavailable). Competition participation is opt-in.'}

@m.app.get('/api/v9/config')
def config(req:Request):
    m.who(req);return v5.obj('v9_settings','id',1,{'sonic':True})

@m.app.post('/api/v9/config')
def set_config(body:dict,req:Request):
    m.who(req,admin=True)
    if type(body.get('sonic')) is not bool:m.err(400,'Choose whether to enable sonic similarity.')
    v5.store('v9_settings','id',1,{'sonic':body['sonic']});return {'saved':True}

@m.app.get('/api/v9/sonic')
def sonic(req:Request,id:str):
    u=m.who(req);m.rate(req,'v9sonic',u['name'],25,60);valid_id(id)
    if not config(req)['sonic']:return {'tracks':[],'available':False,'note':'Sonic connections are disabled by the administrator.'}
    try:
        ex=v8.cached(v8.session_key(req,'v9extensions'),300,lambda:m.nav_user_call(req,'getOpenSubsonicExtensions'))
        if not any(x.get('name')=='sonicSimilarity' for x in m.dicts(ex.get('openSubsonicExtensions'))):
            return {'tracks':[],'available':False,'note':'Navidrome has not advertised the sonicSimilarity extension. Enable your AudioMuse-AI plugin if supported.'}
        s=m.nav_user_call(req,'getSong',{'id':id}).get('song',{})
        if str(s.get('id'))!=id:m.err(404,'Track unavailable.')
        d=m.nav_user_call(req,'getSonicSimilarTracks',{'id':id,'count':12})
    except (m.ServiceError,m.HTTPException):return {'tracks':[],'available':False,'note':'Sonic similarity unavailable for this track.'}
    result=[]
    for x in m.dicts(d.get('sonicMatch')):
        a=x.get('entry') or {};score=x.get('similarity')
        if a.get('id') and a.get('albumId') and str(a['id'])!=id and type(score) in (int,float) and 0<=score<=1:
            result.append({'id':str(a['id']),'title':bounded(a.get('title')),'artist':bounded(a.get('artist')),'artist_id':str(a.get('artistId') or ''),'album_id':str(a['albumId']),'album':bounded(a.get('album')),'similarity':score})
    return {'tracks':result,'available':True,'note':'Measured sonic connections reported by the Navidrome plugin.'}

@m.app.get('/api/v9/friends')
def friends(req:Request):
    u=m.who(req)
    with m.db() as c:
        rows=c.execute('SELECT name FROM users WHERE enabled=1 AND name!=? ORDER BY name LIMIT 200',(u['name'],)).fetchall()
    return {'friends':[r[0] for r in rows if v5.prefs(r[0])['showcase']]}

@m.app.get('/api/v9/recommendations')
def recs(req:Request):
    u=m.who(req)
    with m.db() as c:
        rows=c.execute('SELECT id,sender,body,created FROM v9_recs WHERE recipient=? AND dismissed=0 ORDER BY created DESC LIMIT 100',(u['name'],)).fetchall()
    return {'items':[{'id':r[0],'sender':r[1],'created':r[3],**json.loads(r[2])} for r in rows]}

@m.app.post('/api/v9/recommend')
def recommend(body:dict,req:Request):
    u=m.who(req);m.rate(req,'v9send',u['name'],15,60)
    recipient=body.get('recipient');kind=body.get('kind');item=valid_id(body.get('id'))
    if recipient not in friends(req)['friends'] or not v5.prefs(u['name'])['showcase']:m.err(403,'Both users must have community showcases enabled.')
    note=body.get('note','')
    if not isinstance(note,str) or len(note)>280:m.err(400,'Note must be at most 280 characters.')
    if kind=='album':
        a=observed_album(req,item)['album'];d={'kind':kind,'item':item,'title':a['title'],'artist':a['name']}
    elif kind=='artist':
        a=m.nav_user_call(req,'getArtist',{'id':item}).get('artist',{})
        if str(a.get('id'))!=item:m.err(404,'Artist unavailable.')
        d={'kind':kind,'item':item,'title':bounded(a.get('name'))}
    elif kind=='mb_artist':
        mid=m.mbid(item);a=m.public_metadata('mb','/ws/2/artist/'+mid,{'fmt':'json'})
        if m.valid_mid(a.get('id'))!=mid:m.err(404,'Artist unavailable.')
        d={'kind':kind,'item':mid,'title':bounded(a.get('name'))}
    elif kind=='song':
        a=m.nav_user_call(req,'getSong',{'id':item}).get('song',{})
        if str(a.get('id'))!=item or not a.get('albumId'):m.err(404,'Track unavailable.')
        d={'kind':kind,'item':item,'title':bounded(a.get('title')),'artist':bounded(a.get('artist')),'album_id':str(a['albumId'])}
    else:m.err(400,'Unsupported recommendation type.')
    d['note']=note.strip()
    with m.db() as c:
        c.execute('INSERT INTO v9_recs(sender,recipient,body,created) VALUES(?,?,?,?)',(u['name'],recipient,json.dumps(d),m.now()))
        c.execute('DELETE FROM v9_recs WHERE recipient=? AND id IN (SELECT id FROM v9_recs WHERE recipient=? ORDER BY created DESC,id DESC LIMIT -1 OFFSET 500)',(recipient,recipient))
    return {'sent':True}

@m.app.post('/api/v9/recommend/dismiss')
def dismiss(body:dict,req:Request):
    u=m.who(req)
    if type(body.get('id')) is not int:m.err(400,'Invalid recommendation.')
    with m.db() as c:c.execute('UPDATE v9_recs SET dismissed=1 WHERE recipient=? AND id=?',(u['name'],body['id']))
    return {'dismissed':True}

@m.app.get('/api/v9/search')
def search(req:Request,q:str):
    u=m.who(req);m.rate(req,'v9search',u['name'],45,60)
    if not 2<=len(q.strip())<=150:m.err(400,'Search must contain 2–150 characters.')
    raw=m.nav_user_call(req,'search3',{'query':q.strip(),'artistCount':0,'albumCount':0,'songCount':25})
    return {'songs':[{'id':str(s['id']),'title':bounded(s.get('title')),'artist':bounded(s.get('artist')),'album_id':str(s['albumId'])} for s in m.dicts(raw.get('searchResult3',{}).get('song')) if s.get('id') and s.get('albumId')]}

@m.app.get('/api/v9/compatibility')
def compatibility(req:Request):
    u=m.who(req);name=u['name'];m.rate(req,'v9compatibility',name,25,60)
    p=v5.prefs(name)
    if not p['showcase'] or not p['share_taste']:return {'matches':[],'note':'Enable your public showcase and taste sharing in Profile to compare with friends.'}
    def taste(user):
        with m.db() as c:
            genres=set();artists=set()
            for row in c.execute('SELECT body FROM v9_tracks WHERE name=? AND json_extract(body,"$.play_count")>0',(user,)):
                s=json.loads(row[0])
                if s.get('genre'):genres.add(s['genre'].casefold())
                if s.get('artist'):artists.add(s['artist'].casefold())
            if not genres:
                genres={str(g).casefold() for g in m.listening_metrics(c,user)['genres']}
        return genres,artists
    g,a=taste(name);results=[]
    with m.db() as c:
        people=[r[0] for r in c.execute('SELECT name FROM users WHERE enabled=1 AND name!=? ORDER BY name LIMIT 200',(name,))]
    for other in people:
        p=v5.prefs(other)
        if not p['showcase'] or not p['share_taste']:continue
        h,b=taste(other)
        if g and h:
            genre_score=len(g&h)/len(g|h)
            artist_score=len(a&b)/len(a|b) if a and b else None
            overlap=round(100*(genre_score if artist_score is None else .65*genre_score+.35*artist_score))
            results.append({'name':other,'overlap':overlap,'shared':sorted(g&h),'shared_artist_count':len(a&b) if a and b else None})
    return {'matches':sorted(results,key=lambda x:-x['overlap']),'note':'Opt-in comparison of genre and listened-artist overlap. Private track histories and reviews never appear here. Uses sampled genres if track coverage is unavailable.'}
