"""Grouped issue navigation, genre enrichment, and library-wide statistics."""
import json, time, os, shutil, re
from pathlib import Path
from collections import Counter, defaultdict
from fastapi import Request
import app as m
import v7 as t
import v6 as v
import v72
import genre_rules as gr

SCHEMA="""
CREATE TABLE IF NOT EXISTS v73_pending_auto(path TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS v73_pending_genre(path TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS v73_genre_attempt(artist TEXT PRIMARY KEY, expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS v73_genre_cache(mid TEXT PRIMARY KEY, body TEXT NOT NULL, expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS v73_genre_queue(artist TEXT PRIMARY KEY, created INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS v73_issues_artist ON v7_issues(substr(json_extract(body,'$.path'),1,instr(json_extract(body,'$.path'),'/')-1));
"""

def repair_allowed(s, hour=None):
    if not s['repair_window']:return True
    hour=time.localtime().tm_hour if hour is None else hour
    a,b=s['repair_start_hour'],s['repair_end_hour']
    return a==b or (a<=hour<b if a<b else hour>=a or hour<b)

def backup_mode(path,move,conf):
    # No permanent backup when explicitly disabled; protected atomic moves still verify.
    mode=conf['backup_mode']
    if move and mode!='none':return 'full'
    if mode=='metadata' and Path(path).suffix.lower()!='.flac':return 'full'
    return mode

def estimate_backup(plans,conf):
    total=metadata=full=none=0
    for p in plans:
        mode=backup_mode(p['path'],p.get('move',False),conf)
        if p.get('move') and conf.get('resolve_single_collisions') and not p.get('restore_album'):
            try:
                parts=Path(p['path']).parts;target=v.safe_path(str(Path(parts[0])/'Singles'/parts[-1]))
                if target.exists():mode='full' # reserve maximum for possible quarantine
            except (OSError,m.HTTPException):pass
        if mode=='full':full+=1;total+=int(p['signature'][0])
        elif mode=='metadata':metadata+=1;total+=min(int(p['signature'][0]),1024*1024)
        else:none+=1
    return {'backup_bytes':total,'backup_mode':conf['backup_mode'],'full_backups':full,'metadata_backups':metadata,'no_backups':none}

def scope_sql(body):
    artist=body.get('artist','');album=body.get('album','')
    if not isinstance(artist,str) or not isinstance(album,str) or len(artist)>512 or len(album)>1900 or '/' in artist or (album and (not artist or album!=artist and not album.startswith(artist+'/') or '..' in Path(album).parts)):m.err(400,'Invalid artist or album folder.')
    clause='';args=[]
    if artist:clause+=" AND substr(json_extract(body,'$.path'),1,length(?)+1)=?||'/'";args.extend([artist,artist])
    if album==artist and album:
        clause+=" AND instr(substr(json_extract(body,'$.path'),length(?)+2),'/')=0";args.append(artist)
    elif album:clause+=" AND substr(json_extract(body,'$.path'),1,length(?)+1)=?||'/'";args.extend([album,album])
    return clause,tuple(args)

def album_folder(path):
    p=Path(path);parts=p.parts
    return '/'.join(parts[:2]) if len(parts)>2 else parts[0]

@m.app.get('/api/v73/groups')
def groups(req:Request,kind:str='',q:str='',artist:str='',album:str='',offset:int=0):
    m.who(req,True);conf=t.settings()
    clause,args=v72.filter_sql(kind,q,conf);extra,more=scope_sql({'artist':artist,'album':album})
    clause+=extra;args+=more;offset=max(0,offset)
    with m.db() as c:
        counts=v72.active_counts(c,conf);total=c.execute('SELECT COUNT(*) FROM v7_issues'+clause,args).fetchone()[0]
        if album:
            # Page by songs rather than issue rows, so all issues for a song stay together.
            paths=[x[0] for x in c.execute("SELECT DISTINCT json_extract(body,'$.path') FROM v7_issues"+clause+" ORDER BY 1 LIMIT 25 OFFSET ?",(*args,offset))]
            data=[json.loads(x[0]) for x in c.execute('SELECT body FROM v7_issues'+clause+" AND json_extract(body,'$.path') IN ("+','.join('?' for _ in paths)+") ORDER BY json_extract(body,'$.path'),id",(*args,*paths))] if paths else []
            number=c.execute("SELECT COUNT(DISTINCT json_extract(body,'$.path')) FROM v7_issues"+clause,args).fetchone()[0]
            return {'counts':counts,'total':total,'groups':[],'rows':data,'group_total':number,'offset':offset,'limit':25}
        # Aggregate issue kinds at song level; exact genre combinations use the
        # indexed full values. Limit displayed group summaries to the current page.
        records=c.execute("SELECT json_extract(body,'$.path') AS p,json_extract(body,'$.kind') AS k,COUNT(*) AS n, CASE WHEN json_extract(body,'$.kind') IN ('incorrect genres','missing genres','inconsistent genres') THEN (SELECT json_extract(f.body,'$.values.genre') FROM v7_files f WHERE f.path=json_extract(v7_issues.body,'$.path')) END AS vals FROM v7_issues"+clause+' GROUP BY p,k',args)
        buckets={};seen=defaultdict(set);genre_seen=defaultdict(set);genre_counts=defaultdict(Counter)
        for path,k,n,vals in records:
            key=album_folder(path) if artist else path.split('/')[0]
            d=buckets.setdefault(key,{'path':key,'name':'Loose tracks' if artist and key==artist else key.split('/')[-1],'issues':0,'songs':0,'kinds':{}})
            d['issues']+=n;d['kinds'][k]=d['kinds'].get(k,0)+n
            if path not in seen[key]:seen[key].add(path);d['songs']+=1
            if k in m.v75.GENRE_KINDS and path not in genre_seen[key]:
                genre_seen[key].add(path);genre_counts[key][m.v75.genre_label(m.v75.genre_values(vals))]+=1
        ordered=sorted(buckets.values(),key=lambda d:(-d['issues'],d['name'].casefold()))
        page=ordered[offset:offset+40]
        for d in page:
            d['genre_summary']=[{'label':g,'tracks':n} for g,n in genre_counts[d['path']].most_common(3)]
            # Exact local folder artwork first, cached exact artist photo otherwise.
            d['artwork']='/api/v75/group-art?path='+m.v75.quote_path(d['path'])
        return {'counts':counts,'total':total,'groups':page,'rows':[],'group_total':len(ordered),'offset':offset,'limit':40}

def strong_local(values,minimum=3):
    n=sum(values.values())
    if not n:return None
    genre,count=values.most_common(1)[0]
    return genre if count>=minimum and count/n>=.85 else None

def cached_artist_hints():
    with m.db() as c:
        data=t.obj('v7_runtime','genre-catalog',{}) or {}
        rows={r[0]:json.loads(r[1]) for r in c.execute('SELECT mid,body FROM v73_genre_cache WHERE expires>?',(m.now(),))}
    return {name:{'lidarr':d.get('genres',[]),**rows.get(d.get('mid'),{})} for name,d in data.get('artists',{}).items()}

def library_hints(found,s):
    votes=defaultdict(Counter);albums=defaultdict(set);hints={};sources={}
    if s['genre_from_library']:
        for path,info in found.items():
            g=t.canonical_genre(info.get('values',{}).get('genre',[]),s)
            if g:
                key=Path(path).parts[0].casefold()
                votes[key][g]+=1;albums[(key,g)].add(album_folder(path))
        for key,counts in votes.items():
            g=strong_local(counts)
            if g and len(albums[(key,g)])>=2:hints[key]=g;sources[key]='Consistent artist library'
    if s['genre_from_artist']:
        for key,d in cached_artist_hints().items():
            if key in hints:continue
            for provider,label in [('lidarr','Lidarr'),('musicbrainz','MusicBrainz'),('lastfm','Last.fm')]:
                tags=d.get(provider,[])
                if not tags:continue
                # Map each known genre, then require all recognized sources in this
                # provider to agree. Unknown genre tags never count as votes.
                mapped={t.canonical_genre([x],s) for x in tags}
                mapped.discard(None)
                if len(mapped)==1:
                    hints[key]=next(iter(mapped));sources[key]=label+' exact artist';break
                if len(mapped)>1:break # conflicting exact artist tags require review
    return hints,sources

def queue_enrichment(artists):
    with m.db() as c:
        known=(t.obj('v7_runtime','genre-catalog',{}) or {}).get('artists',{})
        cached={r[0] for r in c.execute('SELECT mid FROM v73_genre_cache WHERE expires>?',(m.now(),))}
        tried={r[0] for r in c.execute('SELECT artist FROM v73_genre_attempt WHERE expires>?',(m.now(),))}
        for name in sorted(artists)[:1500]:
            if name in tried:continue
            old=known.get(name.casefold())
            if old and old.get('mid') in cached:continue
            c.execute('INSERT OR IGNORE INTO v73_genre_queue VALUES(?,?)',(name,m.now()))

def refresh_catalog():
    a={}
    for row in m.dicts(m.catalog()):
        name=str(row.get('artistName','')).casefold();mid=m.valid_mid(row.get('foreignArtistId'))
        if not name or not mid:continue
        if name in a:a[name]=None
        else:a[name]={'mid':mid,'genres':[x for x in (row.get('genres') or []) if isinstance(x,str)][:20]}
    a={k:d for k,d in a.items() if d}
    t.put('v7_runtime','genre-catalog',{'artists':a,'ts':m.now()})
    return a

def enrich_once(catalog):
    with m.db() as c:r=c.execute('SELECT artist FROM v73_genre_queue ORDER BY created,artist LIMIT 1').fetchone()
    if not r:return False
    name=r[0];match=catalog.get(name.casefold())
    if match:
        mid=match['mid'];values={};good=False
        try:
            response=m.public_metadata('mb','/ws/2/artist/'+mid,{'fmt':'json','inc':'genres'})
            values['musicbrainz']=[x['name'] for x in m.dicts(response.get('genres')) if isinstance(x.get('name'),str) and x.get('count',1)>0][:20];good=True
        except Exception:pass
        key=m.v71.lastfm_key()
        if key:
            try:
                d=m.call('https://ws.audioscrobbler.com','/2.0/',params={'method':'artist.getTopTags','mbid':mid,'api_key':key,'format':'json','autocorrect':0})
                values['lastfm']=[x['name'] for x in m.dicts(d.get('toptags',{}).get('tag')) if isinstance(x.get('name'),str) and int(x.get('count',0))>=20][:8];good=True
            except Exception:pass
        with m.db() as c:c.execute('INSERT OR REPLACE INTO v73_genre_cache VALUES(?,?,?)',(mid,json.dumps(values),m.now()+(7*86400 if good else 3600)))
        if match.get('genres') or any(values.values()):
            # Reconsider exact remembered paths after new evidence, but never manufacture missing history.
            with m.db() as c:
                c.execute("INSERT OR IGNORE INTO v73_pending_genre SELECT p.path FROM v11_genre_memory p JOIN v7_files f ON f.path=p.path WHERE substr(p.path,1,length(?)+1)=?||'/' AND json_extract(f.body,'$.signature')=json(p.signature)",(name,name))
            t.put('v7_runtime','genre-refresh',{'pending':True,'updated':m.now()})
    with m.db() as c:
        c.execute('DELETE FROM v73_genre_queue WHERE artist=?',(name,))
        c.execute('INSERT OR REPLACE INTO v73_genre_attempt VALUES(?,?)',(name,m.now()+86400))
    return True

def maintenance(stop):
    if stop.wait(20):return
    catalog={};last=0
    while not stop.is_set():
        try:
            s=t.settings()
            if m.config() and s['enabled'] and s['genre_enrichment'] and s['genre_from_artist']:
                if time.monotonic()-last>=900 or not last:
                    catalog=refresh_catalog();last=time.monotonic()
                enrich_once(catalog)
        except Exception:pass
        stop.wait(3)

@m.app.get('/api/v73/genre-report')
def genre_report(req:Request,offset:int=0,q:str=''):
    m.who(req,True);s=t.settings();distribution=Counter();unknown=Counter();missing=0;mapped=0;total=0;unreadable=0
    with m.db() as c:
        for r in c.execute("SELECT json_extract(body,'$.values.genre'),json_extract(body,'$.error') FROM v7_files"):
            total+=1
            if r[1]:unreadable+=1;continue
            raw=json.loads(r[0] or '[]')
            raw=[x for x in raw if x.strip()]
            if not raw:missing+=1;continue
            g=t.canonical_genre(raw,s)
            if len(raw)==1 and raw[0] in s['genres']:distribution[raw[0]]+=1
            elif g:mapped+=1
            else:
                if len(raw)==1 and raw[0] not in s['genres'] and not re.search(r'[;,|/]',raw[0]):unknown[raw[0]]+=1
        queued=c.execute('SELECT COUNT(*) FROM v73_genre_queue').fetchone()[0]
        cache=c.execute('SELECT COUNT(*) FROM v73_genre_cache WHERE expires>?',(m.now(),)).fetchone()[0]
    all_rows=[{'genre':g,'tracks':n} for g,n in unknown.most_common() if q.casefold() in g.casefold()]
    offset=max(0,offset)
    return {'total':total,'missing':missing,'unreadable':unreadable,'mapped':mapped,'approved':sum(distribution.values()),'distribution':dict(distribution),'unknown':all_rows[offset:offset+40],'unknown_total':len(all_rows),'mapping_count':len(s['mappings']),'queued':queued,'cached_artists':cache}

@m.app.post('/api/v73/learn')
def learn(body:dict,req:Request):
    u=m.who(req,True);source=body.get('source');target=body.get('genre')
    if not isinstance(source,str) or not source.strip() or len(source)>120 or not isinstance(target,str):m.err(400,'Invalid genre mapping.')
    if not t.WORK_LOCK.acquire(False):m.err(409,'Wait for maintenance to finish.')
    try:
        conf=t.settings()
        if source in conf['genres'] or target not in conf['genres']:m.err(400,'Choose an unapproved source and approved target.')
        mapping=conf['mappings']|{gr.normalize(source):target}
        conf=t.validate_settings({'mappings':mapping},conf)
        t.put('v7_settings',1,conf);t.put('v7_runtime','quick-refresh',{'pending':True,'updated':m.now()})
        v.audit(u['name'],'genre mapping learned',source)
        return {'saved':True,'mapping_count':len(mapping)}
    finally:t.WORK_LOCK.release()

@m.app.get('/api/v73/stats')
def stats(req:Request):
    m.who(req,True);s=t.settings()
    with m.db() as c:
        total=c.execute('SELECT COUNT(*) FROM v7_files').fetchone()[0]
        counts=v72.active_counts(c,s);clause,args=v72.filter_sql(s=s)
        affected=c.execute("SELECT COUNT(DISTINCT json_extract(body,'$.path')) FROM v7_issues"+clause,args).fetchone()[0]
        # Only completed (not undone) repairs count as applied.
        r=c.execute("""SELECT COUNT(*), COALESCE(SUM(json_extract(body,'$.changes.genre') IS NOT NULL),0),
        COALESCE(SUM(json_extract(body,'$.move')=1),0), COALESCE(SUM(json_extract(body,'$.actor')='automatic tagger'),0),
        COALESCE(SUM(json_extract(body,'$.backup_bytes')),0) FROM v7_repairs WHERE json_extract(body,'$.status')='complete'""").fetchone()
        pending=c.execute('SELECT COUNT(*) FROM v73_pending_auto').fetchone()[0]+c.execute('SELECT COUNT(*) FROM v73_pending_genre WHERE path NOT IN (SELECT path FROM v73_pending_auto)').fetchone()[0]
    return {'indexed':total,'affected':affected,'clean':max(0,total-affected),'score':round(max(0,total-affected)*100/total,1) if total else None,'issues':counts,'repairs':r[0],'genres_corrected':r[1],'singles_moved':r[2],'automatic':r[3],'backup_bytes':r[4],'pending_auto':pending,'last_full':(t.obj('v7_runtime','last-full',{}) or {}).get('ts'),'window_open':repair_allowed(s)}
