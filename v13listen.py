"""Personal listening insight and playlists based on recorded, user-specific history."""
import datetime as dt,json
from collections import Counter,defaultdict
from concurrent.futures import ThreadPoolExecutor
from fastapi import Request
import app as m
import v10,v9,v5,v12listen
SCHEMA=""

def insights_data(rows,today):
    monthly=defaultdict(list);daily=Counter();seconds=Counter();monthly_plays=Counter();seen=set();first_by_month=Counter()
    for day,n,t in sorted(rows,key=lambda r:r[0]):
        month=day[:7];monthly[month].append((day,n,t));daily[day]+=n;monthly_plays[month]+=n;seconds[day]+=n*(t.get('duration') or 0)
        if t['id'] not in seen:seen.add(t['id']);first_by_month[month]+=1
    evolution=[]
    for month,entries in sorted(monthly.items())[-24:]:
        g=Counter()
        for _,n,t in entries:
            if t.get('genre'):g[t['genre']]+=n
        evolution.append({'period':month,'plays':monthly_plays[month],'genres':dict(g.most_common(5)),'known':sum(g.values()),'new_tracks':first_by_month[month]})
    def best(counts):
        if not counts:return None
        key,n=max(counts.items(),key=lambda x:(x[1],x[0]));return {'period':key,'value':n}
    streak=0;longest=0;prev=None
    for day in sorted(daily):
        d=dt.date.fromisoformat(day);streak=streak+1 if prev and (d-prev).days==1 else 1;longest=max(longest,streak);prev=d
    eras=[]
    for month,entries in sorted(monthly.items(),reverse=True):
        s=v10.totals(entries);eras.append({'period':month,'plays':s['plays'],'songs':s['songs'],'artist':s['top_artist'][0]['label'] if s['top_artist'] else '', 'genre':s['top_genre'][0]['label'] if s['top_genre'] else ''})
    return {'evolution':evolution,'eras':eras[:60],'records':{'day':best(daily),'month':best(monthly_plays),'hours':best(seconds),'streak':longest,'discovery':best(first_by_month)},'first':min(daily,default=None),'last':max(daily,default=None)}

@m.app.get('/api/v13/insights')
def insights(req:Request,tz:str='UTC'):
    name=m.who(req)['name'];m.rate(req,'v13insights',name,30,60)
    return insights_data(v10.history_rows(name,tz=tz),dt.datetime.now(v10.zone(tz)).date())|{'historical':v10.ready(name)}

def historical_candidates(rows,played,today):
    last={};months=defaultdict(Counter);by_id={t['id']:t for t in played}
    for d,n,t in rows:
        last[t['id']]=max(last.get(t['id'],''),d);months[d[:7]][t['id']]+=n
    cutoff=str(today-dt.timedelta(days=60))
    def old(t):
        stamp=v10.stamp(t.get('played'))
        return not stamp or dt.datetime.fromtimestamp(stamp,dt.timezone.utc).date().isoformat()<cutoff
    forgotten=sorted((t for t in played if t['play_count']>=2 and last.get(t['id']) and last[t['id']]<cutoff and old(t)),key=lambda t:(-t['play_count'],last[t['id']]))
    return months,forgotten,by_id

def verify_tracks(req,ids):
    def check(ident):
        try:
            s=m.nav_user_call(req,'getSong',{'id':ident}).get('song',{})
            if str(s.get('id'))==str(ident):return v10.song_card(s)
        except (m.ServiceError,m.HTTPException):pass
        return None
    with ThreadPoolExecutor(max_workers=4) as pool:return [x for x in pool.map(check,list(dict.fromkeys(ids))[:30]) if x]

def extra_mixes(req,name,day,played):
    if not played:played=[]
    known={t['id'] for t in played};rows=v10.history_rows(name);today=dt.date.fromisoformat(day)
    months,forgotten,_=historical_candidates(rows,played,today);out=[]
    def add(title,desc,songs):
        if songs:out.append(v10.save_mix(name,day,title,'Discovery: '+desc,songs[:30]))
    # Verify current availability and play counts through the listener's own API.
    if forgotten:add('Forgotten favorites','Previously repeated tracks with no recorded play for 60 days',verify_tracks(req,[t['id'] for t in forgotten]))
    month=f'{today.year-1:04d}-{today.month:02d}'
    if month not in months:
        month=next((k for k in sorted(months) if k<str(today)[:7]),'')
    if month:
        add('Music time machine · '+month,'Your most played tracks from this recorded month',verify_tracks(req,[k for k,n in months[month].most_common(30)]))
    # Completion mixes use accessible album metadata, not estimated totals.
    by_album=defaultdict(list)
    for t in played:
        if t.get('album_id'):by_album[t['album_id']].append(t)
    incomplete=sorted((ts for ts in by_album.values() if (max(t.get('album_total',0) for t in ts)>len(ts) or not max(t.get('album_total',0) for t in ts))),key=lambda ts:(-len(ts)/max(len(ts),max(t.get('album_total',0) for t in ts)),-len(ts)))
    missing=[]
    for ts in incomplete[:8]:
        try:
            a=m.nav_user_call(req,'getAlbum',{'id':ts[0]['album_id']}).get('album',{})
            for s in m.dicts(a.get('song')):
                if s.get('id') and str(s['id']) not in known and not v10.as_num(s.get('playCount')):missing.append(v10.song_card(s))
            if len(missing)>=30:break
        except (m.ServiceError,m.HTTPException):continue
    add('Finish the album','Unplayed tracks from albums you have partly heard, verified against your library',missing)
    try:
        songs=m.dicts(m.nav_user_call(req,'getRandomSongs',{'size':100}).get('randomSongs',{}).get('song'))
        add('Unplayed collection','A rotating sample with no known play in your history or current track play count',[v10.song_card(s) for s in songs if s.get('id') and str(s['id']) not in known and not v10.as_num(s.get('playCount'))])
    except (m.ServiceError,m.HTTPException):pass
    return out

@m.app.get('/api/v13/mixes')
def discovery_mixes(req:Request):
    name=m.who(req)['name'];m.rate(req,'v13mixes',name,20,60);day=m.day_utc()
    with m.db() as c:
        cached=[json.loads(r[0]) for r in c.execute("SELECT body FROM v10_mixes WHERE name=? AND day=? AND json_extract(body,'$.description') LIKE 'Discovery: %' ORDER BY rowid",(name,day))]
    if cached:return {'mixes':cached}
    return {'mixes':extra_mixes(req,name,day,v10.lifetime(name))}

@m.app.get('/api/v13/time-machine')
def time_machine(req:Request,month:str):
    name=m.who(req)['name'];m.rate(req,'v13time',name,15,60)
    try:
        start=dt.date.fromisoformat(month+'-01')
        if not 1970<=start.year<=2099:raise ValueError()
    except ValueError:m.err(400,'Choose a valid month.')
    end=(start.replace(day=28)+dt.timedelta(days=4)).replace(day=1)
    data=v10.totals(v10.history_rows(name,str(start),str(end)))
    songs=verify_tracks(req,[x['id'] for x in data['top_song']])
    return {'mix':v10.save_mix(name,m.day_utc(),'Time machine · '+month,'Custom playback from recorded listening in '+month,songs) if songs else None,'stats':data}

def showcase_data(name):
    with m.db() as c:
        row=c.execute('SELECT body FROM v13_showcase WHERE name=?',(name,)).fetchone()
        if not row:return []
        awards=dict(c.execute('SELECT collection,tier FROM v12_awards WHERE name=?',(name,)))
    return [{'key':k,'name':v12listen.LEVELS[k][0],'tier':awards[k],'material':v12listen.material(awards[k])} for k in json.loads(row[0]) if k in v12listen.LEVELS and awards.get(k,0)>0][:4]

@m.app.post('/api/v13/showcase')
def save_showcase(body:dict,req:Request):
    name=m.who(req)['name'];keys=body.get('keys')
    if not isinstance(keys,list) or len(keys)>4 or any(not isinstance(k,str) or k not in v12listen.LEVELS for k in keys) or len(set(keys))!=len(keys):m.err(400,'Choose up to four distinct achievement collections.')
    with m.db() as c:
        awards=dict(c.execute('SELECT collection,tier FROM v12_awards WHERE name=?',(name,)))
        if any(awards.get(k,0)<1 for k in keys):m.err(400,'Only unlocked collections can be showcased.')
        c.execute('INSERT OR REPLACE INTO v13_showcase VALUES(?,?)',(name,json.dumps(keys)))
    return {'showcase':showcase_data(name)}

def shared_taste(mine,other):
    mg,ma=mine;og,oa=other
    def common(a,b):
        x=dict(a.most_common(15));y=dict(b.most_common(15))
        if not x or not y:return []
        return sorted(set(x)&set(y),key=lambda k:(-min(x[k]/sum(x.values()),y[k]/sum(y.values())),k))[:5]
    return {'genres':common(mg,og),'artists':common(ma,oa)}
