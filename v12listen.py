"""Progressive listening collections, truthful period analytics and library milestones."""
import datetime as dt,json
from collections import Counter,defaultdict
from fastapi import Request
import app as m
import v10,v11,v7,v9

SCHEMA="""
CREATE TABLE IF NOT EXISTS v12_shared_recaps(name TEXT NOT NULL, kind TEXT NOT NULL, start TEXT NOT NULL, body TEXT NOT NULL, created INTEGER NOT NULL, PRIMARY KEY(name,kind,start));
CREATE TABLE IF NOT EXISTS v12_awards(name TEXT NOT NULL, collection TEXT NOT NULL, tier INTEGER NOT NULL, earned INTEGER NOT NULL, PRIMARY KEY(name,collection));
CREATE TABLE IF NOT EXISTS v12_discographies(name TEXT NOT NULL, artist TEXT NOT NULL, checked INTEGER NOT NULL, PRIMARY KEY(name,artist));
CREATE TABLE IF NOT EXISTS v12_playlist_receipts(name TEXT NOT NULL, playlist TEXT NOT NULL, created INTEGER NOT NULL, PRIMARY KEY(name,playlist));
"""
MATERIALS=['Copper','Iron','Quartz','Amber','Silver','Gold','Emerald','Sapphire','Ruby','Diamond','Obsidian','Platinum']
LEVELS={
 'tracks':('Track collector','Distinct tracks you have heard at least once.',[10,25,50,100,250,500,1000,2500,5000,10000,25000,50000,100000],'music'),
 'plays':('Dedicated listener','Total recorded lifetime plays, including repeats.',[100,250,500,1000,2500,5000,10000,20000,50000,100000,150000,200000,250000],'headphones'),
 'albums':('Album explorer','Albums with every known track played at least once.',[1,5,10,25,50,75,100,250,500,1000,1500,2500],'disc'),
 'artists':('Artist explorer','Distinct artists in your recorded listening history.',[5,10,25,50,100,150,250,500,1000,1500,2000,2500],'users'),
 'genres':('Genre explorer','Distinct approved genres represented in your listening history.',[1,3,5,8,10,15,20,25,30,35,50,75,100],'wave'),
 'hours':('Listening hours','Estimated lifetime hours from recorded plays times known track duration.',[1,5,10,25,50,100,250,500,1000,2500,5000,10000],'clock'),
 'streak':('On a roll','Longest consecutive run of recorded listening days in your time zone.',[3,7,14,21,30,45,60,90,120,180,270,365],'flame'),
 'days':('Music every day','Distinct days with dated listening activity.',[10,25,50,75,100,150,250,365,500,1000,1500,2500],'calendar'),
 'discographies':('Discography collector','Artists whose accessible discography was verified complete when viewed.',[1,3,5,10,15,25,50,75,100,150,200,250],'library'),
 'requests':('Collection builder','Artist requests recorded by Requestarr.',[1,3,5,10,15,25,50,75,100,150,200,250],'plus'),
 'challenges':('Challenge seeker','Completed saved weekly challenges, measured against recorded listening.',[1,3,5,10,15,25,50,75,100,150,200,250],'target'),
 'playlists':('Mix maker','Distinct playlists saved through Requestarr.',[1,3,5,10,15,25,50,75,100,150,200,250],'list'),
 'decades':('Time traveler','Distinct known release decades explored.',[1,2,3,4,5,6,7,8,9,10,12,15],'history'),
 'devotion':('Superfan','Lifetime plays of your single most-played artist.',[10,25,50,100,250,500,1000,2500,5000,10000,25000,50000],'heart'),
 'repeat':('On repeat','Hidden: hear a single track 100 times, then keep going.',[100,250,500,1000,2500,5000],'repeat')
}
# Existing earned awards remain evidence even if history was subsequently reset.
LEGACY={'First hundred tracks':('tracks',100),'Deep listener':('tracks',1000),'Album explorer':('albums',25),'Discography collector':('albums',100),'Dedicated listener':('plays',10000),'Genre explorer':('genres',10),'Discovery traveler':('artists',100),'On a roll':('streak',7),'Music every day':('streak',30),'Listening days':('days',100)}

def material(tier):
    if tier<=0:return 'Unranked'
    return MATERIALS[min(tier,len(MATERIALS))-1]+(' '+str(tier-len(MATERIALS)+1) if tier>len(MATERIALS) else '')

def event_hours(name,start,end,tz):
    if not v10.ready(name):return None
    z=v10.zone(tz);lo=int(dt.datetime.combine(start,dt.time.min,z).timestamp());hi=int(dt.datetime.combine(end,dt.time.min,z).timestamp())
    with m.db() as c:
        rows=c.execute('SELECT ts FROM v10_history_events WHERE name=? AND ts>=? AND ts<?',(name,lo,hi)).fetchall()
    if not rows:return None
    hours=Counter(dt.datetime.fromtimestamp(r[0],z).hour for r in rows)
    return [hours[h] for h in range(24)]

def library_totals(c):
    row=c.execute('SELECT body FROM v8_daily ORDER BY day DESC LIMIT 1').fetchone()
    snap=json.loads(row[0]) if row else {}
    # Only authoritative complete scans are saved to v8_daily.
    if not snap:
        scan=v7.state()
        if scan.get('index_saved') and not scan.get('error_count'):
            artists=set();albums=set();songs=bytes_=0
            for p,size in c.execute("SELECT path,COALESCE(json_extract(body,'$.size'),0) FROM v7_files"):
                parts=p.split('/');artists.add(parts[0])
                if len(parts)>=3:albums.add('/'.join(parts[:2]))
                songs+=1;bytes_+=int(size)
            snap={'songs':songs,'artists':len(artists),'albums':len(albums),'bytes':bytes_,'captured':scan.get('finished')}
    catalog=c.execute('SELECT body FROM v4_library_daily ORDER BY day DESC LIMIT 1').fetchone()
    cat=json.loads(catalog[0]) if catalog else {}
    return {'artists':snap.get('artists'),'albumCount':snap.get('albums'),'trackFileCount':snap.get('songs'),'sizeOnDisk':snap.get('bytes'),
        'catalogArtists':cat.get('artists'),'catalogAlbums':cat.get('albumCount'),'catalogTrackFiles':cat.get('trackFileCount'),
        'repairs':c.execute("SELECT COUNT(*) FROM v7_repairs WHERE json_extract(body,'$.status')='complete'").fetchone()[0],
        'captured':snap.get('captured'),'source':'Requestarr completed filesystem scan' if snap else 'Waiting for completed library scan'}

def library_milestones():
    with m.db() as c:
        d=library_totals(c)
        snapshots=[json.loads(x[0]) for x in c.execute('SELECT body FROM v8_daily ORDER BY day DESC LIMIT 31')]
    d['growth']={k: snapshots[0].get(k,0)-snapshots[-1].get(k,0) for k in ('artists','albums','songs','bytes')} if len(snapshots)>1 else None
    d['growth_days']=len(snapshots)
    targets={'artists':[25,50,100,250,500,1000,2500,5000],'albumCount':[100,250,500,1000,2500,5000,10000],'trackFileCount':[1000,5000,10000,25000,50000,100000,250000],'sizeOnDisk':[10*2**30,50*2**30,100*2**30,250*2**30,500*2**30,2**40,2*2**40],'repairs':[100,500,1000,2500,5000,10000,25000,50000]}
    series=[]
    for key,steps in targets.items():
        n=d[key];tier=sum(n is not None and n>=x for x in steps)
        series.append({'metric':key,'current':n,'targets':steps,'tier':tier,'material':material(tier),'target':steps[min(tier,len(steps)-1)]})
    # Legacy consumers receive a compatible flattened list.
    return {'current':d,'collections':series,'milestones':[{'metric':r['metric'],'target':n,'current':r['current'],'earned':r['current'] is not None and r['current']>=n} for r in series for n in r['targets']],
            'note':'Downloaded artists, release folders (including Singles groups), audio files and bytes from the last complete Requestarr scan; Lidarr catalog totals are separate. Repair count represents verified completed operations.'}

def achievement_data(name,tz='UTC'):
    tracks=v10.lifetime(name);p=v10.progress(name,tracks);rows=v10.history_rows(name,tz=tz)
    days={d for d,_,_ in rows};approved=set(v7.settings()['genres']);genres={t['genre'] for t in tracks if t.get('genre') in approved}
    artistplays=Counter()
    for t in tracks:artistplays[t.get('artist_id') or t.get('artist','')]+=t.get('play_count',0)
    decades={t['year']//10*10 for t in tracks if 1900<=t.get('year',0)<=dt.datetime.now().year+1}
    with m.db() as c:
        req=m.request_metrics(c,name);goals=[(w,json.loads(b)) for w,b in c.execute('SELECT week,body FROM v9_goals WHERE name=?',(name,))]
        # Weekly goals are stored in UTC by the original system.
        disc=c.execute('SELECT COUNT(*) FROM v12_discographies WHERE name=?',(name,)).fetchone()[0]
        playlists=c.execute('SELECT COUNT(*) FROM (SELECT playlist FROM v11_playlists WHERE name=? UNION SELECT playlist FROM v12_playlist_receipts WHERE name=?)',(name,name)).fetchone()[0]
        legacy={r[0]:r[1] for r in c.execute('SELECT badge,earned FROM v11_badges WHERE name=?',(name,))}
        saved={k:(tier,ts) for k,tier,ts in c.execute('SELECT collection,tier,earned FROM v12_awards WHERE name=?',(name,))}
    by_week=defaultdict(list)
    if goals:
        for d,n,t in (rows if tz=='UTC' else v10.history_rows(name)):
            date=dt.date.fromisoformat(d);by_week[str(date-dt.timedelta(days=date.weekday()))].append(t)
    completed=0
    for week,gs in goals:
        ts=by_week.get(week,[])
        for g in gs:
            field={'genre':'genre','artist':'artist_id','album':'album_id','song':'id'}.get(g.get('kind'))
            if g.get('kind')=='artists':n=len({t.get('artist_id') or t.get('artist') for t in ts})
            elif field:n=len({t['id'] for t in ts if str(t.get(field,'')).casefold()==str(g.get('value','')).casefold()})
            else:continue
            completed+=n>=g.get('target',1)
    values={'tracks':p['listened'],'plays':p['lifetime_plays'],'albums':p['complete'],'artists':p['artist_count'],'genres':len(genres),
            'hours':sum(int(t.get('duration') or 0)*int(t.get('play_count') or 0) for t in tracks)//3600,'streak':v11.streak(days),'days':len(days),'discographies':disc,
            'requests':req['requests'],'challenges':completed,'playlists':playlists,'decades':len(decades),'devotion':max(artistplays.values(),default=0),'repeat':max((t.get('play_count',0) for t in tracks),default=0)}
    # Preserve the existing XP scale and high-water mark.
    xp=max(0,req['requests']*20+req['monitored']*30+req.get('discovery_days',0)*10)+p['listened']*2+p['complete']*25+p['lifetime_plays']//5+len(days)*3
    result=[]
    with m.db() as c:
        c.execute('INSERT INTO v11_levels VALUES(?,?) ON CONFLICT(name) DO UPDATE SET xp=MAX(xp,excluded.xp)',(name,xp))
        xp=c.execute('SELECT xp FROM v11_levels WHERE name=?',(name,)).fetchone()[0]
        for key,(label,description,steps,icon) in LEVELS.items():
            n=values[key];tier=sum(n>=step for step in steps);previous,when=saved.get(key,(0,None))
            for badge,(collection,threshold) in LEGACY.items():
                if collection==key and badge in legacy:
                    floor=sum(threshold>=x for x in steps)
                    if floor>previous:previous,when=floor,legacy[badge]
            earned=max(previous,tier);ts=m.now() if tier>previous else when
            if earned:c.execute('INSERT INTO v12_awards VALUES(?,?,?,?) ON CONFLICT(name,collection) DO UPDATE SET tier=MAX(tier,excluded.tier),earned=CASE WHEN excluded.tier>tier THEN excluded.earned ELSE earned END',(name,key,earned,ts or m.now()))
            hidden=key=='repeat' and not earned
            result.append({'key':key,'name':'Hidden achievement' if hidden else label,'description':'Keep listening to reveal this collection.' if hidden else description,'current':None if hidden else n,'tier':earned,'material':material(earned),'targets':[] if hidden else steps,'target':None if hidden else steps[min(earned,len(steps)-1)],'last_target':steps[earned-1] if earned else 0,'maxed':earned>=len(steps),'earned':bool(earned),'earned_at':ts,'icon':icon,'hidden':hidden})
    level=1+xp//250
    ranks=[(1,'Listener'),(5,'Record Collector'),(15,'Music Enthusiast'),(40,'Music Veteran'),(75,'Music Archivist'),(125,'Sound Curator'),(200,'Discography Master'),(350,'Music Historian'),(500,'Library Legend'),(1000,'Lifetime Listener')]
    title=next(label for threshold,label in reversed(ranks) if level>=threshold)
    next_rank=next(({'level':threshold,'title':label} for threshold,label in ranks if level<threshold),None)
    return {'xp':xp,'level':level,'next_xp':250-xp%250,'progress':xp%250,'title':title,'next_rank':next_rank,'earned':sum(x['tier']>0 for x in result),'tiers':sum(x['tier'] for x in result),'badges':result,'timezone':tz}

def verify_discography(name,artist,albums,reported):
    if albums and len({a['id'] for a in albums})==len(albums) and (reported is None or reported==len(albums)) and all(a.get('song_count') and a.get('complete') for a in albums):
        with m.db() as c:c.execute('INSERT OR IGNORE INTO v12_discographies VALUES(?,?,?)',(name,artist,m.now()))

def playlist_receipt(name,ident):
    if ident:
        with m.db() as c:c.execute('INSERT OR IGNORE INTO v12_playlist_receipts VALUES(?,?,?)',(name,str(ident),m.now()))

def recap_extra(name,kind,start,end,rows,previous,earlier,tz):
    counts=Counter();weekdays=Counter();decades=Counter();bygenre=Counter();repeat=Counter()
    for day,n,t in rows:
        counts[day]+=n;weekdays[dt.date.fromisoformat(day).weekday()]+=n;repeat[t['id']]+=n
        if 1900<=t.get('year',0)<=dt.datetime.now().year+1:decades[str(t['year']//10*10)+'s']+=n
        if t.get('genre'):bygenre[t['genre']]+=n
    old_artists={t.get('artist_id') or t.get('artist') for _,_,t in earlier};old_albums={t.get('album_id') for _,_,t in earlier if t.get('album_id')}
    new_artists={t.get('artist_id') or t.get('artist') for _,_,t in rows}-old_artists
    new_albums={t.get('album_id') for _,_,t in rows if t.get('album_id')}-old_albums
    albums=defaultdict(set);album_totals={}
    for _,_,t in rows:
        if t.get('album_id'):
            albums[t['album_id']].add(t['id']);album_totals[t['album_id']]=max(album_totals.get(t['album_id'],0),t.get('album_total',0))
    full=sum(album_totals[k]>0 and len(v)>=album_totals[k] for k,v in albums.items())
    # Bucket the timeline to at most 31 points, retaining total recorded plays.
    timeline=Counter()
    for day,n in counts.items():
        key=day[:7] if kind=='yearly' else day
        timeline[key]+=n
    hours=event_hours(name,start,end,tz)
    total=sum(counts.values());top=bygenre.most_common(1)
    personality='No listening data' if not total else 'Genre explorer' if len(bygenre)>=8 and (not top or top[0][1]/total<.45) else 'Focused listener' if top and top[0][1]/total>=.6 else 'Repeat enthusiast' if sum(max(0,n-1) for n in repeat.values())/total>=.5 else 'Curious listener'
    return {'new_artists':len(new_artists),'new_albums':len(new_albums),'complete_albums':full,'longest_streak':v11.streak(counts.keys()),'genre_count':len(bygenre),
            'busiest_day':max(counts,key=counts.get) if counts else None,'busiest_day_plays':max(counts.values(),default=0),'favorite_weekday':['Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday'][max(weekdays,key=weekdays.get)] if weekdays else None,
            'hours':hours,'favorite_hour':max(range(24),key=lambda h:hours[h]) if hours else None,'decades':dict(sorted(decades.items())),'timeline':dict(sorted(timeline.items())),'genre_counts':dict(bygenre.most_common()),
            'repeat_plays':sum(max(0,n-1) for n in repeat.values()),'personality':personality,'previous_stats':{k:previous.get(k,0) for k in ('plays','songs','artists','albums','seconds')},
            'first_recorded':min((d for d,_,_ in earlier+rows),default=None),'recorded_history':bool(v10.ready(name)),'album_completion_note':'Every known track played during this selected period; not lifetime completion.'}

@m.app.get('/api/v12/achievements')
def achievements(req:Request,tz:str='UTC'):
    name=m.who(req)['name'];m.rate(req,'v12achievements',name,30,60);return achievement_data(name,tz[:100])

@m.app.get('/api/v12/library-milestones')
def library_route(req:Request):
    m.who(req);return library_milestones()

# Publishing a recap stores aggregate facts, never a person's raw listening events.
@m.app.post('/api/v12/share-recap')
def share_recap(body:dict,req:Request):
    name=m.who(req)['name'];m.rate(req,'v12share',name,15,60)
    kind=body.get('kind','monthly');date=body.get('date','');tz=body.get('tz','UTC')
    if not all(isinstance(x,str) and len(x)<=100 for x in (kind,date,tz)):m.err(400,'Invalid period.')
    if kind not in ('daily','weekly','monthly','yearly'):m.err(400,'Invalid period.')
    r=v10.recap_data(name,kind,date,tz)
    with m.db() as c:
        if body.get('remove') is True:
            c.execute('DELETE FROM v12_shared_recaps WHERE name=? AND kind=? AND start=?',(name,kind,r['start']))
            return {'shared':False}
        if not v10.profile_data(name,True)['share_wrapped'] or not m.v5.prefs(name)['showcase']:
            m.err(409,'Enable Community profile and Wrapped sharing in your profile first.')
        if not r['plays']:m.err(400,'No recorded plays to share.')
        summary={k:r[k] for k in ('plays','songs','artists','albums','seconds','active_days','start','end','personality')}
        summary['top_genre']=r['top_genre'][0]['label'] if r['top_genre'] else ''
        c.execute('INSERT OR REPLACE INTO v12_shared_recaps VALUES(?,?,?,?,?)',(name,kind,r['start'],json.dumps(summary),m.now()))
    return {'shared':True}

@m.app.get('/api/v12/shared-recaps')
def shared_recaps(req:Request):
    viewer=m.who(req)['name'];m.rate(req,'v12shared',viewer,30,60)
    with m.db() as c:
        rows=c.execute('SELECT r.name,r.kind,r.body,r.created FROM v12_shared_recaps r JOIN users u ON u.name=r.name WHERE u.enabled=1 ORDER BY r.created DESC LIMIT 100').fetchall()
    result=[]
    for name,kind,body,created in rows:
        if not v10.profile_data(name,True)['share_wrapped'] or not m.v5.prefs(name)['showcase']:continue
        result.append(json.loads(body)|{'name':name,'display_name':v10.profile_data(name)['display_name'],'kind':kind,'created':created,'mine':viewer==name})
        if len(result)>=24:break
    return {'recaps':result}
