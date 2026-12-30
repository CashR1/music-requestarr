"""Private historical listening, mixes and profiles. Navidrome is always read-only."""
import contextlib, os, json, sqlite3, datetime as dt, hashlib, base64, io, logging, threading
from pathlib import Path
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from zoneinfo import ZoneInfo
from fastapi import Request
from fastapi.responses import Response
from PIL import Image, ImageOps
import app as m
import v5, v8, v9

SCHEMA = """
CREATE TABLE IF NOT EXISTS v10_history_state(name TEXT PRIMARY KEY REFERENCES users(name), source TEXT NOT NULL, cursor INTEGER NOT NULL, updated INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS v10_history_events(name TEXT NOT NULL REFERENCES users(name), event INTEGER NOT NULL, track TEXT NOT NULL, ts INTEGER NOT NULL, PRIMARY KEY(name,event));
CREATE INDEX IF NOT EXISTS v10_history_time ON v10_history_events(name,ts);
CREATE TABLE IF NOT EXISTS v10_history_tracks(name TEXT NOT NULL REFERENCES users(name), id TEXT NOT NULL, body TEXT NOT NULL, PRIMARY KEY(name,id));
CREATE TABLE IF NOT EXISTS v10_profiles(name TEXT PRIMARY KEY REFERENCES users(name), body TEXT NOT NULL, avatar BLOB, banner BLOB);
CREATE TABLE IF NOT EXISTS v10_mixes(name TEXT NOT NULL REFERENCES users(name), id TEXT NOT NULL, day TEXT NOT NULL, body TEXT NOT NULL, PRIMARY KEY(name,id));
"""
LOG=logging.getLogger('music-requestarr.v10')
LOCK=threading.Lock()
STATUS={'available':False,'message':'Historical source has not been checked yet.'}
def source_path():
    return Path(os.environ.get('NAVIDROME_HISTORY_DB','/navidrome-data/navidrome.db'))
def columns(c,table):
    return {r[1] for r in c.execute('PRAGMA table_info('+table+')')}
def pickcol(cols, choices, alias):
    return next(('f."'+s+'" AS '+alias for s in choices if s in cols), "NULL AS "+alias)
def as_num(v):
    try:return max(0,int(float(v or 0)))
    except (TypeError, ValueError, OverflowError):return 0
def stamp(v):
    try:
        n=int(float(v))
        if n>100000000000:n//=1000
        return n if 0<n<4102444800 else 0
    except (TypeError,ValueError,OverflowError):
        try:
            t=dt.datetime.fromisoformat(str(v).replace('Z','+00:00'));return int((t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)).timestamp())
        except (ValueError,TypeError,OverflowError,OSError):return 0
def track_data(r):
    genre=str(r['genre'] or '')
    if not genre and r['tags']:
        try:
            tags=json.loads(r['tags']);g=tags.get('genre',tags.get('genres',[]))
            if isinstance(g,list) and g:
                value=g[0];genre=str(value.get('value','')) if isinstance(value,dict) else str(value)
            elif isinstance(g,str):genre=g
        except (ValueError,AttributeError,TypeError):pass
    return {'id':str(r['track']), 'title':str(r['title'] or 'Unavailable track'), 'artist':str(r['artist'] or 'Unknown artist'),
            'artist_id':str(r['artist_id'] or ''),'album':str(r['album'] or 'Unknown album'),'album_id':str(r['album_id'] or ''),
            'genre':genre,'duration':as_num(r['duration']),'year':as_num(r['year']),'play_count':as_num(r['count']),
            'album_total':as_num(r['album_total']),'played':str(r['played'] or '')}
def history_sync():
    if not LOCK.acquire(blocking=False):return
    try:
        path=source_path()
        if not path.is_file():
            STATUS.update(available=False,message='Mount your Navidrome data directory read-only to import historical listening.')
            return
        with contextlib.closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=3)) as src:
            src.row_factory=sqlite3.Row
            src.execute('PRAGMA query_only=ON');src.execute('PRAGMA busy_timeout=3000')
            if not {'media_file_id','user_id','submission_time'}<=columns(src,'scrobbles'):raise ValueError('Scrobble history is not available in this Navidrome schema.')
            if not {'id','user_name'}<=columns(src,'user'):raise ValueError('User mapping is not available.')
            fc=columns(src,'media_file')
            if 'id' not in fc:raise ValueError('Track metadata is not available.')
            sc=columns(src,'scrobbles');eid='s.id' if 'id' in sc else 's.rowid'
            meta=','.join(pickcol(fc,choices,alias) for alias,choices in {
                'title':['title'],'artist':['album_artist','artist'],'artist_id':['album_artist_id','artist_id'],'album':['album'],'album_id':['album_id'],'genre':['genre'],'tags':['tags'],'duration':['duration'],'year':['year']}.items())
            totals={}
            if 'album_id' in fc:totals=dict(src.execute("SELECT album_id,COUNT(*) FROM media_file WHERE album_id IS NOT NULL"+(" AND COALESCE(missing,0)=0" if 'missing' in fc else '')+" GROUP BY album_id"))
            with m.db() as c:names=[r[0] for r in c.execute('SELECT name FROM users WHERE enabled=1')]
            ac=columns(src,'annotation')
            for name in names:
                u=src.execute('SELECT id FROM user WHERE user_name=? COLLATE BINARY',(name,)).fetchone()
                if not u:continue
                source=str(u[0]);sid=hashlib.sha256((str(path.resolve())+'|'+source).encode()).hexdigest()
                with m.db() as c:
                    prior=c.execute('SELECT source,cursor FROM v10_history_state WHERE name=?',(name,)).fetchone()
                    cursor=prior[1] if prior and prior[0]==sid else 0
                    if prior and prior[0]!=sid:
                        c.execute('DELETE FROM v10_history_events WHERE name=?',(name,));c.execute('DELETE FROM v10_history_tracks WHERE name=?',(name,))
                # Bounded transactions; use source's monotonic scrobble ID, never timestamp.
                for _ in range(20):
                    rows=src.execute(f'SELECT {eid} event,s.media_file_id track,s.submission_time ts,{meta},0 count,NULL played,0 album_total FROM scrobbles s LEFT JOIN media_file f ON f.id=s.media_file_id WHERE s.user_id=? AND {eid}>? ORDER BY {eid} LIMIT 5000',(source,cursor)).fetchall()
                    if not rows:break
                    tracks={}
                    for r in rows:
                        d=track_data(r);d['album_total']=totals.get(d['album_id'],0);tracks[d['id']]=d
                    with m.db() as c:
                        c.executemany('INSERT OR IGNORE INTO v10_history_events VALUES(?,?,?,?)',[(name,r['event'],str(r['track']),stamp(r['ts'])) for r in rows if stamp(r['ts'])])
                        c.executemany('INSERT INTO v10_history_tracks VALUES(?,?,?) ON CONFLICT(name,id) DO UPDATE SET body=json_set(excluded.body,"$.play_count",MAX(COALESCE(json_extract(v10_history_tracks.body,"$.play_count"),0),COALESCE(json_extract(excluded.body,"$.play_count"),0)),"$.played",COALESCE(NULLIF(json_extract(v10_history_tracks.body,"$.played"),""),json_extract(excluded.body,"$.played")))',[(name,k,json.dumps(d)) for k,d in tracks.items()])
                        cursor=rows[-1]['event'];c.execute('INSERT INTO v10_history_state VALUES(?,?,?,?) ON CONFLICT(name) DO UPDATE SET source=excluded.source,cursor=excluded.cursor,updated=excluded.updated',(name,sid,cursor,m.now()))
                    if len(rows)<5000:break
                if {'user_id','item_id','item_type','play_count'}<=ac:
                    played='a.play_date' if 'play_date' in ac else 'NULL'
                    rows=src.execute(f"SELECT a.item_id track,{meta},a.play_count count,{played} played,0 album_total FROM annotation a JOIN media_file f ON f.id=a.item_id WHERE a.user_id=? AND a.item_type='media_file' AND a.play_count>0",(source,)).fetchall()
                    items=[]
                    for r in rows:
                        d=track_data(r);d['album_total']=totals.get(d['album_id'],0);items.append((name,d['id'],json.dumps(d)))
                    with m.db() as c:c.executemany('INSERT INTO v10_history_tracks VALUES(?,?,?) ON CONFLICT(name,id) DO UPDATE SET body=excluded.body WHERE v10_history_tracks.body<>excluded.body',items)
                with m.db() as c:
                    c.execute('INSERT INTO v10_history_state VALUES(?,?,?,?) ON CONFLICT(name) DO UPDATE SET source=excluded.source,cursor=excluded.cursor,updated=excluded.updated',(name,sid,cursor,m.now()))
                    if not prior or prior[0]!=sid:
                        c.execute('DELETE FROM v10_mixes WHERE name=? AND day=?',(name,m.day_utc()))
                        c.execute('DELETE FROM v9_weekly WHERE name=?',(name,))
            STATUS.update(available=True,message='Historical Navidrome synchronization enabled.')
    except Exception as e:
        LOG.warning('Historical import could not complete: %s',type(e).__name__)
        STATUS.update(available=False,message='Historical source unavailable or incompatible. Existing imported records retained.')
    finally:LOCK.release()
def maintenance(stop):
    while not stop.is_set():
        history_sync()
        stop.wait(180)
def ready(name):
    with m.db() as c:return c.execute('SELECT updated FROM v10_history_state WHERE name=?',(name,)).fetchone()
def zone(tz):
    try:return ZoneInfo(tz or 'UTC') if len(tz or '')<100 else dt.timezone.utc
    except (ValueError,KeyError):return dt.timezone.utc
def history_rows(name,start='',end='9999-12-31',tz='UTC'):
    if not ready(name):return old_observations(name,start,end)
    z=zone(tz)
    with m.db() as c:
        tracks={r[0]:json.loads(r[1]) for r in c.execute('SELECT id,body FROM v10_history_tracks WHERE name=?',(name,))}
        grouped=Counter()
        lo=int(dt.datetime.combine(dt.date.fromisoformat(start),dt.time.min,z).timestamp()) if start else 0
        hi=int(dt.datetime.combine(dt.date.fromisoformat(end),dt.time.min,z).timestamp()) if end!='9999-12-31' else 4102444800
        for r in c.execute('SELECT track,ts FROM v10_history_events WHERE name=? AND ts>=? AND ts<?',(name,lo,hi)):
            if r[0] in tracks:grouped[(dt.datetime.fromtimestamp(r[1],z).date().isoformat(),r[0])]+=1
    return [(day,n,tracks[k]) for (day,k),n in sorted(grouped.items())]
old_observations=v9.observations
v9.observations=history_rows
def lifetime(name):
    if not ready(name):
        tracks,_,_=v9.private_rows(name)
        return [t|{'album_total':0} for t in tracks if (t.get('play_count') or 0)>0]
    with m.db() as c:
        counts=dict(c.execute('SELECT track,COUNT(*) FROM v10_history_events WHERE name=? GROUP BY track',(name,)))
        out=[]
        for r in c.execute('SELECT id,body FROM v10_history_tracks WHERE name=?',(name,)):
            d=json.loads(r[1]);d['play_count']=max(d.get('play_count',0),counts.get(r[0],0))
            if d['play_count']:out.append(d)
        return out
def totals(rows):
    counts={k:Counter() for k in ['artist','genre','album','song']}
    details={k:{} for k in counts};duration=0;known=0
    for _,n,t in rows:
        duration+=n*(t.get('duration') or 0);known+=n if t.get('duration') else 0
        for k,label,key in [('artist',t.get('artist'),t.get('artist_id') or t.get('artist')),('genre',t.get('genre'),t.get('genre')),('album',t.get('album'),t.get('album_id')),('song',t.get('title'),t.get('id'))]:
            if key and label:counts[k][key]+=n;details[k][key]={'id':key,'label':label,'artist':t.get('artist'),'album_id':t.get('album_id')}
    return {'plays':sum(n for _,n,_ in rows),'songs':len(counts['song']),'artists':len(counts['artist']),'albums':len(counts['album']),'seconds':duration,'known_duration_plays':known,
            **{'top_'+k:[details[k][key]|{'plays':v} for key,v in counter.most_common(12)] for k,counter in counts.items()}}
def progress(name,tracks=None):
    tracks=lifetime(name) if tracks is None else tracks;artists=defaultdict(list);albums=defaultdict(list)
    for t in tracks:
        artists[t['artist_id'] or t['artist']].append(t)
        if t.get('album_id'):albums[t['album_id']].append(t)
    complete={k for k,ts in albums.items() if max(t.get('album_total',0) for t in ts)>0 and len(ts)>=max(t.get('album_total',0) for t in ts)}
    if not ready(name):
        _,a,_=v9.private_rows(name);complete={x['id'] for x in a if x.get('complete')}
    return {'listened':len(tracks),'complete':len(complete),'artist_count':len(artists),'lifetime_plays':sum(t['play_count'] for t in tracks),'artists':[{'id':ts[0]['artist_id'],'name':ts[0]['artist'],'listened':len(ts),'albums':len({t['album_id'] for t in ts if t['album_id']}),'complete':len({t['album_id'] for t in ts}&complete)} for ts in sorted(artists.values(),key=lambda ts:-len(ts))[:200]]}
def taste(name):
    c=Counter();a=Counter()
    for t in lifetime(name):
        if t.get('genre'):c[t['genre']]+=t['play_count']
        a[t['artist']]+=t['play_count']
    return c,a
def taste_display(genres):
    d=dict(genres.most_common(12));rest=sum(genres.values())-sum(d.values())
    if rest:d['Other genres']=rest
    return d
def bounds(day,kind):
    if kind=='daily':return day,day+dt.timedelta(days=1)
    if kind=='weekly':
        start=day-dt.timedelta(days=day.weekday());return start,start+dt.timedelta(days=7)
    if kind=='monthly':
        start=day.replace(day=1);return start,(start.replace(day=28)+dt.timedelta(days=4)).replace(day=1)
    if kind=='yearly':return day.replace(month=1,day=1),dt.date(day.year+1,1,1)
    m.err(400,'Invalid period.')
def recap_data(name,kind,date,tz='UTC'):
    try:day=dt.date.fromisoformat(date)
    except ValueError:m.err(400,'Choose a valid date.')
    if not 1970<=day.year<=2099:m.err(400,'Date outside available range.')
    start,end=bounds(day,kind);prev,_=bounds(start-dt.timedelta(days=1),kind)
    rows=history_rows(name,str(start),str(end),tz);previous=totals(history_rows(name,str(prev),str(start),tz));s=totals(rows)
    earlier=history_rows(name,'',str(start),tz);first=set(t['id'] for _,_,t in earlier);new={t['id'] for _,_,t in rows}-first
    return s|m.v12listen.recap_extra(name,kind,start,end,rows,previous,earlier,tz)|{'start':str(start),'end':str(end-dt.timedelta(days=1)),'previous':previous['plays'],'new_songs':len(new),'active_days':len({d for d,_,_ in rows}),'historical':bool(ready(name))}
@m.app.get('/api/v10/listening')
def listening(req:Request,tz:str='UTC'):
    name=m.who(req)['name'];m.rate(req,'v10listen',name,40,60)
    rows=history_rows(name,tz=tz);summary=totals(rows);heat=Counter();months=defaultdict(list)
    for d,n,t in rows:heat[d]+=n;months[d[:7]].append((d,n,t))
    today=dt.datetime.now(zone(tz)).date();genres,artists=taste(name);p=progress(name);since=str(today-dt.timedelta(days=364))
    return summary|p|{'historical':bool(ready(name)),'source':STATUS['message'],'source_available':STATUS['available'],'heatmap':{d:n for d,n in heat.items() if d>=since},'first':min(heat,default=str(today)),'last':max(heat,default=str(today)),'today':str(today),'taste':taste_display(genres),'eras':[{'period':k,**totals(v)} for k,v in sorted(months.items(),reverse=True)[:24]],'milestones':[{'name':n,'current':v,'target':target,'earned':v>=target} for n,v,target in [('First hundred tracks',p['listened'],100),('Deep listener',p['listened'],1000),('Album explorer',p['complete'],25),('Dedicated listener',p['lifetime_plays'],10000),('Genre explorer',len(genres),10),('Listening days',len(heat),30)]]}
@m.app.get('/api/v10/recap')
def recap(req:Request,kind:str='monthly',date:str='',tz:str='UTC'):
    name=m.who(req)['name'];m.rate(req,'v10recap',name,30,60)
    return recap_data(name,kind,date or str(dt.datetime.now(zone(tz)).date()),tz)
@m.app.get('/api/v10/history-status')
def history_status(req:Request):
    m.who(req,admin=True)
    with m.db() as c:users=c.execute('SELECT COUNT(*) FROM v10_history_state').fetchone()[0]
    return STATUS|{'users':users}
def song_card(s):
    return {'id':str(s['id']),'title':str(s.get('title') or 'Untitled track'),'artist':str(s.get('artist') or ''),'album':str(s.get('album') or ''),'album_id':str(s.get('albumId') or ''),'cover':str(s.get('coverArt') or ''),'genre':str(s.get('genre') or '')}
def pool(req,genre='',artist=''):
    if artist:
        a=m.nav_user_call(req,'getArtist',{'id':artist}).get('artist',{})
        songs=[]
        for al in m.dicts(a.get('album'))[:10]:
            songs.extend(m.dicts(m.nav_user_call(req,'getAlbum',{'id':al['id']}).get('album',{}).get('song')))
    elif genre:
        songs=m.dicts(m.nav_user_call(req,'getSongsByGenre',{'genre':genre,'count':100}).get('songsByGenre',{}).get('song'))
    else:songs=m.dicts(m.nav_user_call(req,'getRandomSongs',{'size':100}).get('randomSongs',{}).get('song'))
    return [song_card(s) for s in songs if s.get('id') and (not artist or not genre or str(s.get('genre','')).casefold()==genre.casefold())]
def save_mix(name,day,title,description,songs):
    songs=list({s['id']:s for s in songs if s.get('id')}.values())[:100]
    key=hashlib.sha256(json.dumps([name,day,title,[s['id'] for s in songs]]).encode()).hexdigest()[:32]
    d={'id':key,'title':title,'description':description,'songs':songs}
    with m.db() as c:c.execute('INSERT OR REPLACE INTO v10_mixes VALUES(?,?,?,?)',(name,key,day,json.dumps(d)))
    return d
@m.app.get('/api/v10/mixes')
def mixes(req:Request):
    name=m.who(req)['name'];m.rate(req,'v10mixes',name,30,60);day=m.day_utc()
    with m.db() as c:
        cached=[json.loads(r[0]) for r in c.execute('SELECT body FROM v10_mixes WHERE name=? AND day=? AND json_extract(body,"$.description") NOT LIKE "Custom%" ORDER BY rowid',(name,day))]
    cached=[x for x in cached if not x.get('description','').startswith('Discovery: ')]
    if cached:return {'mixes':cached}
    genres,_=taste(name);played=lifetime(name);out=[]
    def add(title,note,songs):
        if songs:out.append(save_mix(name,day,title,note,songs))
    def genre_mix(g):
        try:return g,v9.seed_order(pool(req,g),name+day+g)[:30]
        except (m.ServiceError,m.HTTPException):return g,[]
    with ThreadPoolExecutor(max_workers=4) as threads:
        for g,songs in threads.map(genre_mix,[g for g,_ in genres.most_common(4)]):
            add(g+' Daily Mix','Based on your most played genre',songs)
    if not out:
        try:add('Daily discovery','A rotating library mix until listening taste is available',v9.seed_order(pool(req),name+day)[:30])
        except (m.ServiceError,m.HTTPException):pass
    if played:
        artists=Counter()
        for t in played:
            if t.get('artist_id'):artists[t['artist_id']]+=t['play_count']
        if artists:
            aid=artists.most_common(1)[0][0];label=next(t['artist'] for t in played if t['artist_id']==aid)
            try:
                ss=pool(req,artist=aid);add(label+' essentials','Your favorite artist and more',v9.seed_order(ss,name+day)[:30])
                known={t['id'] for t in played};add('Beyond the favorites','Tracks not found in your listening history',[s for s in ss if s['id'] not in known][:30])
            except (m.ServiceError,m.HTTPException):pass
        old=sorted([s for s in played if s.get('played')],key=lambda t:t['played'])
        # Verify media IDs via current user's API before allowing playlist creation.
        def check(t):
            try:
                r=m.nav_user_call(req,'getSong',{'id':t['id']}).get('song',{})
                if r.get('id')==t['id']:return song_card(r)
            except (m.ServiceError,m.HTTPException):pass
            return None
        with ThreadPoolExecutor(max_workers=4) as threads:valid=[s for s in threads.map(check,old[:24]) if s]
        add('Rediscovery radio','Previously played, oldest reported last play first',valid)
    with m.db() as c:c.execute('DELETE FROM v10_mixes WHERE name=? AND day<?',(name,str(dt.date.today()-dt.timedelta(days=14))))
    return {'mixes':out}
@m.app.post('/api/v10/mixes/custom')
def custom_mix(body:dict,req:Request):
    name=m.who(req)['name'];m.rate(req,'v10custom',name,8,60)
    genre=str(body.get('genre') or '')[:80];artist=str(body.get('artist') or '')[:200];size=body.get('size',30)
    if type(size) is not int or not 5<=size<=100 or genre and not v8.safe_genre(genre):m.err(400,'Choose a genre and 5–100 tracks.')
    songs=pool(req,genre,artist);songs=v9.seed_order(songs,str(m.now())+name)[:size]
    if not songs:m.err(404,'No matching songs.')
    return save_mix(name,m.day_utc(),genre+' mix' if genre else 'Custom mix','Custom library mix',songs)
@m.app.post('/api/v10/playlist')
def playlist(body:dict,req:Request):
    name=m.who(req)['name'];m.rate(req,'v10playlist',name,8,60)
    with m.db() as c:r=c.execute('SELECT body FROM v10_mixes WHERE name=? AND id=?',(name,str(body.get('id','')))).fetchone()
    if not r:m.err(404,'Mix unavailable.')
    d=json.loads(r[0]);title=str(body.get('title') or d['title']).strip()[:100]
    if not title or not d['songs']:m.err(400,'Choose a playlist name and tracks.')
    p=m.nav_user_call(req,'createPlaylist',{'name':title,'songId':[s['id'] for s in d['songs']]})
    ident=(p.get('playlist') or {}).get('id');m.v12listen.playlist_receipt(name,ident)
    return {'created':True,'id':ident}
def profile_data(name,private=False):
    with m.db() as c:r=c.execute('SELECT body,avatar IS NOT NULL,banner IS NOT NULL FROM v10_profiles WHERE name=?',(name,)).fetchone()
    d={'name':name,'display_name':name,'bio':'','favorite':'','share_wrapped':True,'avatar':False,'banner':False}
    if r:d.update(json.loads(r[0]));d.update(avatar=bool(r[1]),banner=bool(r[2]))
    if not private:d.pop('share_wrapped',None)
    if private or v5.prefs(name)['showcase']:d['achievement_showcase']=m.v13listen.showcase_data(name)
    return d
def image_bytes(value,kind):
    if not isinstance(value,str) or len(value)>2800000:m.err(400,'Image must be under 2 MB.')
    try:
        raw=base64.b64decode(value,validate=True)
        if len(raw)>2000000:raise ValueError()
        with Image.open(io.BytesIO(raw)) as im:
            if im.format not in ('JPEG','PNG','WEBP') or im.width*im.height>16000000:raise ValueError()
            im=ImageOps.exif_transpose(im).convert('RGB');im.thumbnail((1200,450) if kind=='banner' else (512,512));out=io.BytesIO();im.save(out,'WEBP',quality=86)
        return out.getvalue()
    except Exception:m.err(400,'Upload a valid JPEG, PNG or WebP image.')
@m.app.get('/api/v10/profile')
def profile(req:Request):return profile_data(m.who(req)['name'],True)
@m.app.post('/api/v10/profile')
def update_profile(body:dict,req:Request):
    name=m.who(req)['name'];m.rate(req,'v10profile',name,15,60);d=profile_data(name,True)
    for field,limit in [('display_name',60),('bio',600),('favorite',100)]:
        if field in body:d[field]=v5.plain(body[field],limit)
    d['display_name']=d['display_name'] or name
    if 'share_wrapped' in body:d['share_wrapped']=body['share_wrapped'] is True
    d.pop('avatar',None);d.pop('banner',None)
    updates={k:(None if body[k] is None else image_bytes(body[k],k)) for k in ('avatar','banner') if k in body}
    with m.db() as c:
        c.execute('INSERT INTO v10_profiles(name,body) VALUES(?,?) ON CONFLICT(name) DO UPDATE SET body=excluded.body',(name,json.dumps(d)))
        for k,value in updates.items():c.execute('UPDATE v10_profiles SET '+k+'=? WHERE name=?',(value,name))
    return profile_data(name,True)
@m.app.get('/api/v10/profile-image')
def profile_image(req:Request,name:str,kind:str='avatar'):
    viewer=m.who(req)['name']
    if kind not in ('avatar','banner'):m.err(404,'Image unavailable.')
    with m.db() as c:
        enabled=c.execute('SELECT enabled FROM users WHERE name=?',(name,)).fetchone()
        if not enabled or not enabled[0] or viewer!=name and not v5.prefs(name)['showcase']:m.err(404,'Image unavailable.')
        row=c.execute('SELECT '+kind+' FROM v10_profiles WHERE name=?',(name,)).fetchone()
    if not row or row[0] is None:m.err(404,'Image unavailable.')
    return Response(row[0],media_type='image/webp',headers={'Cache-Control':'private, no-store'})
@m.app.get('/api/v10/community')
def community(req:Request,year:int=0):
    viewer=m.who(req)['name'];m.rate(req,'v10community',viewer,20,60);year=year or dt.date.today().year
    if not 1970<=year<=2099:m.err(400,'Invalid year.')
    mine,mine_artists=taste(viewer)
    with m.db() as c:names=[r[0] for r in c.execute('SELECT name FROM users WHERE enabled=1 ORDER BY name LIMIT 200')]
    people=[];shared=[]
    for name in names:
        p=v5.prefs(name)
        if not p['showcase']:continue
        d=profile_data(name);d['match']=None
        with m.db() as c:
            xp,level,_,titles=v5.user_xp(c,name)
            d.update(level=level,title=p['title'] if p['title'] in titles else titles[-1],achievements=c.execute('SELECT COUNT(*) FROM v5_awards WHERE name=?',(name,)).fetchone()[0]+c.execute('SELECT COUNT(*) FROM v4_badges WHERE name=?',(name,)).fetchone()[0])
        if p['share_taste'] and v5.prefs(viewer)['share_taste'] and name!=viewer and (mine or mine_artists):
            other,other_artists=taste(name);d['shared_taste']=m.v13listen.shared_taste((mine,mine_artists),(other,other_artists));keys=set(mine)|set(other);a=sum(mine.values());b=sum(other.values())
            if a and b:d['match']=round(100*sum(min(mine[k]/a,other[k]/b) for k in keys))
        lv=m.v11.listener_level(name);d.update(level=lv['level'],title=lv['title'],achievements=lv['earned'])
        people.append(d)
        if profile_data(name,True)['share_wrapped']:
            r=recap_data(name,'yearly',str(dt.date(year,1,1)))
            shared.append({'name':name,'display_name':d['display_name'],'plays':r['plays'],'songs':r['songs'],'artists':r['artists'],'top_genre':r['top_genre'][0]['label'] if r['top_genre'] else ''})
    return {'people':people,'wrapped':sorted(shared,key=lambda d:-d['plays']),'year':year}

@m.app.get('/api/v10/artist-lookup')
def artist_lookup(req:Request,q:str=''):
    name=m.who(req)['name'];m.rate(req,'v10lookup',name,20,60)
    if not q.strip() or len(q)>120:m.err(400,'Enter an artist name.')
    return {'artists':[{'id':a['id'],'name':a['name']} for a in v8.nav_artists(req) if str(a.get('name','')).casefold()==q.strip().casefold()][:10]}
