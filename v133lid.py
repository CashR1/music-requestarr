"""Protect owned individual singles without rewriting Lidarr's library database."""
import json, logging
from collections import Counter, defaultdict
from pathlib import Path
import app as m
import v6 as v
import v7 as t
import v131, release11

LOG=logging.getLogger('music-requestarr.owned-singles')
ACTOR='singles consolidation'
norm=release11.normalize_title

def owner(a):return a.get('artistId') or (a.get('artist') or {}).get('id')
def group(a):return str(a.get('foreignAlbumId') or '').casefold()
def review(scope,reason):m.v132.monitor_review(scope,'review',reason)

def save(mid,a,name,state,files=(),detail='',**extra):
    body={'id':a['id'],'artist_id':owner(a),'artist':name,'title':a.get('title',''),
          'state':state,'checked':m.now(),'detail':detail,
          'files':[{'path':f['path'],'signature':f['signature']} for f in files]}|extra
    with m.db() as c:c.execute('INSERT OR REPLACE INTO v131_monitor VALUES(?,?)',(mid,json.dumps(body)))
    return body

def allowed(p,rules):
    r=m.v12auto.effective(p,rules)
    return not(r.get('exclude') or r.get('singles') is False or r.get('move') is False)

def local_files(folder,moves,evidence,rules,active):
    root=v.music_root();name=folder.parent.name;out=[]
    for p in folder.iterdir():
        if p.suffix.lower() not in v.AUDIO or not p.is_file() or p.is_symlink():continue
        rel=p.relative_to(root).as_posix()
        if rel in active or not allowed(rel,rules):continue
        try:
            p=t.safe_file(rel);stamp=t.signature(p);info=t.current_info(p);vals=info.get('values',{})
            if info.get('error') or vals.get('artist')!=[name] or vals.get('albumartist')!=[name] or vals.get('album')!=['Singles']:continue
            if len(vals.get('title',[]))!=1 or not norm(vals['title'][0]):continue
            types=release11.release_types(info)
            if types&{'album','ep','compilation','audiobook','broadcast','other'}:continue
            if t.signature(p)!=stamp:continue
            old=moves.get((rel,tuple(stamp)),{})
            if old.get('restore_album'):continue
            if old and (not allowed(old['path'],rules) or old.get('current_values',{}).get('title')!=vals['title']):continue
            gids=release11.release_groups(info)|evidence.get((rel,tuple(stamp)),set())|v131.group_ids(old)
            out.append({'path':rel,'signature':stamp,'title':norm(vals['title'][0]),
                        'groups':{str(x).casefold() for x in gids if m.valid_mid(x)},
                        'origin':norm(release11.folder_title(old['path'])) if old and ('single' in types or old.get('single_proof')=='standalone folder corroborated') else ''})
        except (OSError,ValueError,m.HTTPException):continue
    return out

def candidates(album,albums,files):
    mid=group(album);title=norm(album.get('title',''))
    exact=[f for f in files if f['groups']=={mid}]
    if exact:return exact
    # Never match a disputed identity or a duplicate release title by name.
    if not title or sum(norm(a.get('title',''))==title for a in albums)!=1:return []
    historical=[f for f in files if not f['groups'] and f['origin']==title]
    if historical:return historical
    # Recovery for already-consolidated singles with no saved move record.
    # Exact artist, canonical tags, unique release title and one complete track
    # must all agree. An album or EP is never a candidate.
    if (album.get('statistics') or {}).get('totalTrackCount')==1:
        return [f for f in files if not f['groups'] and not f['origin'] and f['title']==title]
    return []

def queue_clear(a,queue):
    for q in queue:
        qid=q.get('albumId') or (q.get('album') or {}).get('id')
        aid=q.get('artistId') or (q.get('artist') or {}).get('id')
        if qid==a['id'] or (not qid and (not aid or aid==owner(a))):return False
    return True

def latest_verified(cfg,a):
    fresh=m.lid(cfg,'album/'+str(a['id']))
    if fresh.get('id')!=a['id'] or owner(fresh)!=owner(a) or group(fresh)!=group(a) or str(fresh.get('albumType','')).casefold()!='single' or (fresh.get('statistics') or {}).get('totalTrackCount')!=(a.get('statistics') or {}).get('totalTrackCount'):
        raise ValueError('Lidarr single changed during verification.')
    return fresh

def verify_files(cfg,a,files):
    count=(a.get('statistics') or {}).get('totalTrackCount')
    if type(count)!=int or count<=0 or len(files)!=count or len({f['path'] for f in files})!=count:return False
    tracks=m.lid(cfg,'track',params={'albumId':a['id']})
    if not isinstance(tracks,list) or len(tracks)!=count or not all(isinstance(x,dict) for x in tracks):return False
    titles=Counter(norm(x.get('title','')) for x in tracks)
    return '' not in titles and titles==Counter(f['title'] for f in files)

def pause(cfg,a,name,files,queue,snapshots,previous):
    mid=group(a);ident=a['id'];aid=owner(a)
    if not queue_clear(a,queue):review(name+'/'+a['title'],'Matching single is in the Lidarr import queue.');return
    old=snapshots.get(('album',ident))
    if ('artist',aid) in snapshots or (old and old.get('actor')!=ACTOR):return
    fresh=latest_verified(cfg,a)
    if not all(t.signature(t.safe_file(f['path']))==f['signature'] for f in files):raise ValueError('Local audio changed during ownership verification.')
    if fresh.get('monitored') is False:
        state='paused' if old and old.get('actor')==ACTOR else 'already_unmonitored'
        if old and old.get('state')!='paused':v.store_pause('album',ident,{k:x for k,x in old.items() if k not in ('kind','ident')}|{'state':'paused'})
        save(mid,a,name,state,files)
        return
    if fresh.get('monitored') is not True:return
    # Record before changing monitoring. On a restart, the existing snapshot
    # identifies only changes made by this automatic protection.
    snap={'artist_id':aid,'name':a.get('title',''),'artist':name,'actor':ACTOR,'ts':m.now(),'state':'pending'}
    v.store_pause('album',ident,snap)
    save(mid,a,name,'pending',files)
    try:
        v.monitor_albums(cfg,[ident],False)
        if latest_verified(cfg,a).get('monitored') is not False:raise ValueError('Lidarr did not confirm unmonitoring.')
        snap['state']='paused';save(mid,a,name,'paused',files)
        m.v132.monitor_review(name+'/'+a['title'],'protected','Verified complete single already in Singles; unmonitored.')
    except Exception:
        snap['state']='review';raise
    finally:
        v.store_pause('album',ident,snap);v.audit(ACTOR,'album monitoring '+snap['state'],snap['name'])

def restore_if_lost(cfg,a,name,prior,queue,snapshots):
    # Only restore our own monitoring change, never a manual unmonitor.
    old=snapshots.get(('album',a['id']))
    if prior.get('state') not in ('paused','ownership_missing') or not prior.get('files') or not old or old.get('actor')!=ACTOR or ('artist',owner(a)) in snapshots:return
    if not queue_clear(a,queue):return
    try:
        root=v.music_root()
        # Confirm the library and artist directory can be read before treating
        # an absent path as missing, rather than an unmounted disk.
        directory=root/name/'Singles'
        if not directory.is_dir() or directory.is_symlink():return
        list(directory.iterdir())
        gone=any(not v.safe_path(f['path']).exists() for f in prior['files'])
    except (OSError,m.HTTPException):return
    if not gone:return
    since=prior.get('missing_since',m.now())
    if m.now()-since<300:
        save(group(a),a,name,'ownership_missing',prior['files'],missing_since=since);return
    fresh=latest_verified(cfg,a)
    stats=fresh.get('statistics') or {}
    # Lidarr might already own a replacement. In that case leave monitoring
    # for the administrator instead of changing it based on an old path.
    if stats.get('trackFileCount')!=0:return
    if fresh.get('monitored') is False:
        v.monitor_albums(cfg,[a['id']],True)
        if latest_verified(cfg,a).get('monitored') is not True:raise ValueError('Could not verify monitoring restoration.')
    elif fresh.get('monitored') is not True:return
    with m.db() as c:c.execute("DELETE FROM v6_pauses WHERE kind='album' AND ident=?",(a['id'],))
    save(group(a),a,name,'ownership_lost',detail='Previously owned file missing; automatic monitoring restored.')
    v.audit(ACTOR,'album monitoring restored after ownership lost',a['title'])

def reconcile():
    conf=t.settings()
    if not(conf['enabled'] and conf['auto_apply'] and conf['singles'] and conf['protect_single_downloads'] and v.write_enabled() and v.music_root() and m.config()):return
    if not t.WORK_LOCK.acquire(False):return
    try:
        with v.LOCK:
            cfg=m.config();root=v.music_root()
            with m.db() as c:
                evidence,moves=v131.history(c)
                active=m.v133.active_paths(c)
                prior={mid:json.loads(raw) for mid,raw in c.execute('SELECT mid,body FROM v131_monitor')}
            try:
                names=sorted(p.name for p in root.iterdir() if p.is_dir() and not p.is_symlink() and (p/'Singles').is_dir() and not (p/'Singles').is_symlink())
                if not names:return
                artists=m.v12auto.catalog(False);queue=m.v12auto.queue_records(False)
            except Exception:
                review('Lidarr','Artist catalog, queue or library unavailable; no monitoring changed.');return
            cursor=int((t.obj('v7_runtime','v133-monitor-cursor',{}) or {}).get('next',0))%len(names)
            batch=(names[cursor:]+names[:cursor])[:24]
            t.put('v7_runtime','v133-monitor-cursor',{'next':(cursor+len(batch))%len(names)})
            rules=m.v12auto.rules();snapshots={(x['kind'],x['ident']):x for x in v.pauses()}
            for name in batch:
                try:
                    files=local_files(root/name/'Singles',moves,evidence,rules,active)
                    owners=[a for a in artists if m.v12auto.normname(a.get('path'))==name.casefold()]
                    if len(owners)!=1:review(name,'No unique Lidarr artist matches root folder.');continue
                    aid=owners[0]['id']
                    catalog=m.lid(cfg,'album',params={'artistId':aid})
                    if not isinstance(catalog,list):raise ValueError('Artist-specific catalog unavailable.')
                    all_albums=[a for a in catalog if isinstance(a,dict) and type(a.get('id')) is int and owner(a)==aid]
                    albums=[a for a in all_albums if str(a.get('albumType','')).casefold()=='single' and m.valid_mid(group(a))]
                    matches={a['id']:candidates(a,all_albums,files) for a in albums}
                    uses=Counter(f['path'] for fs in matches.values() for f in fs)
                    for a in albums:
                        mid=group(a);p=prior.get(mid,{});fs=matches[a['id']]
                        if p.get('state')=='restored':continue
                        if p.get('state') in ('paused','already_unmonitored') and p.get('checked',0)>m.now()-300 and a.get('monitored') is False:continue
                        try:
                            if fs and all(uses[f['path']]==1 for f in fs) and verify_files(cfg,a,fs):
                                pause(cfg,a,name,fs,queue,snapshots,p)
                            elif fs:review(name+'/'+a['title'],'Ambiguous identity or incomplete track match; monitoring unchanged.')
                            elif allowed(name+'/Singles/track',rules):
                                restore_if_lost(cfg,a,name,p,queue,snapshots)
                        except Exception as e:review(name+'/'+a['title'],str(getattr(e,'detail',e))[:200])
                except Exception as e:review(name,str(getattr(e,'detail',e))[:200])
    except Exception:LOG.exception('Owned Singles reconciliation deferred')
    finally:t.WORK_LOCK.release()
