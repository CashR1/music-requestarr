"""Durable genre review, provenance-based album restoration, listening levels."""
import json, datetime as dt
from collections import Counter
from pathlib import Path
from fastapi import Request
import app as m
import v5,v8,v10,v78,release11

SCHEMA="""
CREATE TABLE IF NOT EXISTS v11_genre_memory(path TEXT PRIMARY KEY, signature TEXT NOT NULL, values_json TEXT NOT NULL, updated INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS v11_levels(name TEXT PRIMARY KEY, xp INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS v11_badges(name TEXT NOT NULL, badge TEXT NOT NULL, earned INTEGER NOT NULL, PRIMARY KEY(name,badge));
CREATE TABLE IF NOT EXISTS v11_playlists(name TEXT NOT NULL, mix TEXT NOT NULL, playlist TEXT NOT NULL,title TEXT NOT NULL, PRIMARY KEY(name,mix));
"""
def remember_genre(plan,after):
    src,dst=plan['path'],plan['destination']
    with m.db() as c:
        old=c.execute('SELECT signature,values_json FROM v11_genre_memory WHERE path=?',(src,)).fetchone()
        values=plan['current_values'].get('genre',[])
        c.execute('DELETE FROM v11_genre_memory WHERE path=?',(src,))
        if 'genre' in plan['changes']:return
        if 'genre' in plan['clear'] and any(str(v).strip() for v in values):
            raw=json.dumps(values[:20]);c.execute('INSERT OR REPLACE INTO v11_genre_memory VALUES(?,?,?,?)',(dst,json.dumps(after),raw,m.now()))
        elif old and json.loads(old[0])==plan['signature']:
            c.execute('INSERT OR REPLACE INTO v11_genre_memory VALUES(?,?,?,?)',(dst,json.dumps(after),old[1],m.now()))

def genre_memory(c):
    return {p:(json.loads(s),json.loads(v)) for p,s,v in c.execute('SELECT path,signature,values_json FROM v11_genre_memory')}

def provenance(c):
    rows={}
    for raw, in c.execute("SELECT body FROM v7_repairs WHERE json_extract(body,'$.status')='complete' AND json_extract(body,'$.move')=1 ORDER BY rowid"):
        r=json.loads(raw);src=r.get('path','');dest=r.get('destination','')
        if dest and len(Path(dest).parts)==3 and Path(dest).parts[1].casefold()=='singles':rows[dest]=r
    return rows

def original_release(path,info,record):
    """Only trust a matching recorded move of this exact file; never infer by title."""
    if not record or record.get('after')!=info.get('signature'):return None
    src=record.get('path','');p=Path(src);current=Path(path)
    if len(p.parts)!=3 or p.parts[0]!=current.parts[0] or p.parts[1].casefold()=='singles' or p.suffix.lower()!=current.suffix.lower():return None
    vals=record.get('current_values',{}).get('album',[])
    if len(vals)!=1 or not vals[0].strip() or vals[0].casefold()=='singles':return None
    if not release11.release_types(info)&{'album','ep','compilation'}:return None
    if record.get('current_values',{}).get('title')!=info.get('values',{}).get('title'):return None
    return (src,vals[0])

def streak(days):
    dates=sorted({dt.date.fromisoformat(x) for x in days});best=run=0;last=None
    for d in dates:
        run=run+1 if last and (d-last).days==1 else 1
        best=max(best,run);last=d
    return best

def listener_level(name):
    tracks=v10.lifetime(name);p=v10.progress(name);rows=v10.history_rows(name)
    genres,_=v10.taste(name);days={d for d,n,t in rows}
    specs=[('First hundred tracks',p['listened'],100),('Deep listener',p['listened'],1000),('Album explorer',p['complete'],25),('Discography collector',p['complete'],100),('Dedicated listener',p['lifetime_plays'],10000),('Genre explorer',len(genres),10),('Discovery traveler',p['artist_count'],100),('On a roll',streak(days),7),('Music every day',streak(days),30),('Listening days',len(days),100)]
    with m.db() as c:
        # Lifetime totals are recomputed, not incremented on import. Persist a high-water mark.
        requests=m.request_metrics(c,name);base=requests['requests']*20+requests['monitored']*30+requests.get('discovery_days',0)*10
        xp=max(base,0)+p['listened']*2+p['complete']*25+sum(int(t['play_count']) for t in tracks)//5+len(days)*3
        c.execute('INSERT INTO v11_levels VALUES(?,?) ON CONFLICT(name) DO UPDATE SET xp=MAX(xp,excluded.xp)',(name,xp))
        xp=c.execute('SELECT xp FROM v11_levels WHERE name=?',(name,)).fetchone()[0]
        c.executemany('INSERT OR IGNORE INTO v11_badges VALUES(?,?,?)',[(name,n,m.now()) for n,value,target in specs if value>=target])
        earned={r[0]:r[1] for r in c.execute('SELECT badge,earned FROM v11_badges WHERE name=?',(name,))}
    level=1+xp//250
    return {'xp':xp,'level':level,'next_xp':250-xp%250,'progress':xp%250,'title':'Music Veteran' if level>=40 else 'Music Enthusiast' if level>=15 else 'Record Collector' if level>=5 else 'Listener','earned':len(earned),'badges':[{'name':n,'current':value,'target':target,'earned':n in earned,'earned_at':earned.get(n)} for n,value,target in specs]}
@m.app.get('/api/v11/level')
def level(req:Request):
    name=m.who(req)['name'];m.rate(req,'v11level',name,30,60)
    return listener_level(name)

@m.app.get('/api/v11/playlist-status')
def playlist_status(req:Request):
    name=m.who(req)['name']
    with m.db() as c:return {'saved':{r[0]:{'id':r[1],'title':r[2],'url':v8.nav_url('playlist',r[1])} for r in c.execute('SELECT mix,playlist,title FROM v11_playlists WHERE name=?',(name,))}}

@m.app.post('/api/v11/playlist')
def playlist(body:dict,req:Request):
    name=m.who(req)['name'];m.rate(req,'v11playlist',name,12,60)
    mix=str(body.get('id',''))
    with m.db() as c:
        row=c.execute('SELECT body FROM v10_mixes WHERE name=? AND id=?',(name,mix)).fetchone()
        saved=c.execute('SELECT playlist,title FROM v11_playlists WHERE name=? AND mix=?',(name,mix)).fetchone()
    if not row:m.err(404,'Mix unavailable.')
    d=json.loads(row[0]);title=str(body.get('title') or d['title']).strip()[:100]
    songs=[s['id'] for s in d['songs']]
    if not title or not songs:m.err(400,'Choose a playlist name and tracks.')
    if saved and body.get('update') is not True:return {'id':saved[0],'title':saved[1],'already_saved':True,'url':v8.nav_url('playlist',saved[0])}
    args={'name':title,'songId':songs}
    if saved:args['playlistId']=saved[0]
    res=m.nav_user_call(req,'createPlaylist',args)
    ident=(res.get('playlist') or {}).get('id') or (saved[0] if saved else '')
    if not ident:m.err(409,'Navidrome did not return a playlist ID.')
    with m.db() as c:c.execute('INSERT OR REPLACE INTO v11_playlists VALUES(?,?,?,?)',(name,mix,ident,title))
    return {'id':ident,'title':title,'already_saved':False,'url':v8.nav_url('playlist',ident)}

@m.app.post('/api/v11/recap-playlist')
def recap_playlist(body:dict,req:Request):
    name=m.who(req)['name'];m.rate(req,'v11recapplaylist',name,8,60)
    kind=str(body.get('kind','monthly'));date=str(body.get('date',''));tz=str(body.get('tz','UTC'))
    recap=v10.recap_data(name,kind,date,tz)
    songs=[]
    for track in recap['top_song'][:12]:
        try:
            row=m.nav_user_call(req,'getSong',{'id':track['id']}).get('song',{})
            if row.get('id')==track['id']:songs.append(v10.song_card(row))
        except (m.ServiceError,m.HTTPException):pass
    if not songs:m.err(409,'No accessible top tracks in this recap.')
    mix=v10.save_mix(name,m.day_utc(),kind.title()+' Wrapped · '+recap['start'],'Custom recap playlist',songs)
    return mix

@m.app.post('/api/v11/regenerate')
def regenerate(body:dict,req:Request):
    name=m.who(req)['name'];m.rate(req,'v11regen',name,8,60)
    with m.db() as c:r=c.execute('SELECT body FROM v10_mixes WHERE name=? AND id=?',(name,str(body.get('id','')))).fetchone()
    if not r:m.err(404,'Mix unavailable.')
    d=json.loads(r[0]);genres,_=v10.taste(name)
    genre=next((g for g in genres if d['title']==g+' Daily Mix'),'')
    if not genre:m.err(409,'Regeneration is available for genre daily mixes. Create a custom mix for other selections.')
    from random import SystemRandom
    songs=v10.pool(req,genre);SystemRandom().shuffle(songs)
    if not songs:m.err(404,'No matching songs.')
    return v10.save_mix(name,m.day_utc(),d['title'],'Custom regenerated daily mix',songs[:30])
