"""Consolidated Singles collision handling and verified Lidarr release reconciliation."""
import hashlib, json, logging, os, subprocess, time
from collections import defaultdict
from pathlib import Path
import app as m
import v6 as v
import v7 as t
import v78, release11

LOG=logging.getLogger('music-requestarr.singles')
SCHEMA="""
CREATE TABLE IF NOT EXISTS v131_monitor(mid TEXT PRIMARY KEY, body TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS v131_repair_dest ON v7_repairs(json_extract(body,'$.destination'));
CREATE INDEX IF NOT EXISTS v131_repair_path ON v7_repairs(json_extract(body,'$.path'));
CREATE INDEX IF NOT EXISTS v131_repair_keep ON v7_repairs(json_extract(body,'$.keep'));
"""
def group_ids(record):
    values=record.get('current_values') or {}
    return {str(x).strip().casefold() for k,vals in values.items()
            if k.startswith('Removed: ') and v78.norm(k[9:])=='musicbrainzreleasegroupid'
            for x in vals if m.valid_mid(x)} | {x for x in record.get('release_groups',[]) if m.valid_mid(x)}

def history(c,path=None):
    """Follow verified signature transitions; an externally replaced file breaks the chain."""
    evidence={};moves={}
    sql="SELECT body FROM v7_repairs WHERE json_extract(body,'$.status') IN ('complete','quarantined')"
    args=()
    if path is not None:
        sql+=" AND (json_extract(body,'$.path')=? OR json_extract(body,'$.destination')=? OR json_extract(body,'$.keep')=?)";args=(path,path,path)
    for raw, in c.execute(sql+" ORDER BY rowid",args):
        r=json.loads(raw);src=r.get('path');dst=r.get('destination') or r.get('keep')
        before=r.get('signature');after=r.get('after') or r.get('keep_signature')
        if not src or not dst or not after:continue
        previous=evidence.get((src,tuple(before or [])),set())
        gids=group_ids(r)|previous
        if gids:evidence[(dst,tuple(after))]=gids
        # A same-path tag edit carries prior move provenance forward.
        earlier=moves.get((src,tuple(before or [])))
        if earlier and src==dst:moves[(dst,tuple(after))]=earlier|{'after':after,'release_groups':sorted(gids|group_ids(earlier))}
        if (r.get('move') or r.get('single_collision')) and len(Path(dst).parts)==3 and Path(dst).parts[1]=='Singles' and Path(src).parts[0]==Path(dst).parts[0] and len(Path(src).parts)==3 and Path(src).parts[1]!='Singles':
            moves[(dst,tuple(after))]=r|{'destination':dst,'after':after,'release_groups':sorted(gids)}
    return evidence,moves

def apply_evidence(path,info,evidence):
    # Store evidence separately from physical tags. Never recreate a removed tag.
    gids=evidence.get((str(path),tuple(info.get('signature') or [])),set())
    if gids:info['preserved_release_groups']=sorted(gids)
    else:info.pop('preserved_release_groups',None)
    return info

def live_evidence(path,info):
    with m.db() as c:evidence,_=history(c,path)
    return apply_evidence(path,info,evidence)

def audio_hash(path):
    """Hash decoded PCM without storing or playing it. Include sample geometry."""
    from mutagen import File
    try:
        f=File(path)
        if not f or not getattr(f,'info',None):return None
        info=f.info
        geometry=(int(info.sample_rate),int(info.channels))
        if min(geometry)<=0:return None
        p=subprocess.run(['ffmpeg','-nostdin','-v','error','-xerror','-threads','1','-i',str(path),'-map','0:a:0','-vn','-sn','-dn','-c:a','pcm_s32le','-f','hash','-hash','sha256','-'],capture_output=True,text=True,timeout=90)
        value=p.stdout.strip()
        if p.returncode or not value.startswith('SHA256=') or len(value)!=71:return None
        return (*geometry,value[7:])
    except (OSError,ValueError,AttributeError,subprocess.SubprocessError):return None

def collision_target(p,dest,plan):
    """Identical verified audio uses quarantine; different audio gets its own filename."""
    src_sig=t.signature(p);source_identity=t.file_identity(p)
    if source_identity!=tuple(plan['source_identity']):m.err(409,'Source changed before collision verification.')
    source=audio_hash(p)
    if not source:m.err(409,'Singles destination occupied; audio identity could not be verified. Both files retained.')
    def compare(target):
        target=t.safe_file(str(target.relative_to(v.music_root())))
        stamp=t.signature(target);identity=t.file_identity(target);other=t.current_info(target);fingerprint=audio_hash(target)
        if t.signature(target)!=stamp or t.signature(p)!=src_sig or t.file_identity(target)!=identity or t.file_identity(p)!=source_identity:m.err(409,'File changed during Singles collision comparison.')
        if not fingerprint:m.err(409,'Singles destination occupied; existing audio could not be verified. Both files retained.')
        if other.get('values',{}).get('album')!=['Singles'] or other.get('values',{}).get('artist')!=[p.relative_to(v.music_root()).parts[0]] or other.get('values',{}).get('albumartist')!=[p.relative_to(v.music_root()).parts[0]]:
            m.err(409,'Singles destination has unexpected metadata. Review before resolving.')
        return fingerprint==source,stamp
    same,stamp=compare(dest)
    if same:return dest,'identical',stamp
    # The decoded hash is stable across ordinary tag edits and repeated imports.
    suffix=' [alternate '+source[-1][:24]+']'
    stem=p.stem
    while len((stem+suffix+p.suffix).encode())>240:stem=stem[:-1]
    dest=dest.with_name(stem+suffix+p.suffix)
    dest=v.safe_path(str(dest.relative_to(v.music_root())))
    if dest.exists():
        same,stamp=compare(dest)
        if not same:m.err(409,'Alternate Singles destination occupied by different audio. Review both files.')
        return dest,'identical',stamp
    return dest,'alternate',None

def quarantine_identical(plan,actor,keep,stamp):
    p=t.safe_file(plan['path'])
    # Existing quarantine implementation provides a full, verified, restorable backup.
    rec=t.quarantine({'path':plan['path'],'keep':str(keep.relative_to(v.music_root())),
                      'signature':plan['signature'],'keep_signature':stamp},actor,single_plan=plan)
    t.put('v7_runtime','rescan_pending',{'pending':True,'updated':m.now()})
    m.v8.after_move(plan['path'],actor)
    m.v74.events([('repair',plan['path'],{'message':'Identical decoded audio already in Singles; redundant source quarantined with verified backup.','actor':actor,'destination':str(keep.relative_to(v.music_root())),'changes':{},'collision':'identical'})])
    return rec

def reconciled_ids(c=None):
    if c is None:
        with m.db() as c:return reconciled_ids(c)
    return {int(d['id']) for raw, in c.execute("SELECT body FROM v131_monitor") if (d:=json.loads(raw)).get('state')=='paused'}

def opt_out(ident):
    with m.db() as c:
        for mid,raw in c.execute('SELECT mid,body FROM v131_monitor').fetchall():
            d=json.loads(raw)
            if d.get('id')==ident:
                d['state']='restored';c.execute('UPDATE v131_monitor SET body=? WHERE mid=?',(json.dumps(d),mid))

def save_monitor(mid,album,state,detail=''):
    d={'id':album['id'],'title':album.get('title',''),'state':state,'detail':detail,'checked':m.now()}
    with m.db() as c:c.execute('INSERT OR REPLACE INTO v131_monitor VALUES(?,?)',(mid,json.dumps(d)))

def reconcile_monitoring():
    """Artist-scoped, complete-release verification with explicit review reasons."""
    conf=t.settings()
    if not(conf['enabled'] and conf['auto_apply'] and conf['singles'] and conf['protect_single_downloads'] and v.write_enabled() and v.music_root() and m.config()):return
    if not t.WORK_LOCK.acquire(False):return
    try:
        with v.LOCK:
            cfg=m.config()
            with m.db() as c:
                _,moves=history(c)
                prior={mid:json.loads(raw) for mid,raw in c.execute('SELECT mid,body FROM v131_monitor')}
            # Identities may have been stripped long before this upgrade. Keep
            # exact previous move provenance, but never infer from a song name alone.
            scopes=defaultdict(dict)
            for (dest,stamp),r in moves.items():
                src=r['path'];scope=release11.scope(src)
                if r.get('restore_album'):continue
                gids=group_ids(r)
                if len(gids)==1 and prior.get(next(iter(gids)),{}).get('state') in ('paused','restored'):continue
                try:
                    p=t.safe_file(dest)
                    if tuple(t.signature(p))!=stamp:continue
                    info=t.current_info(p);vals=info.get('values',{});a=Path(src).parts[0]
                    if vals.get('album')!=['Singles'] or vals.get('artist')!=[a] or vals.get('albumartist')!=[a] or vals.get('title')!=r.get('current_values',{}).get('title'):continue
                    if release11.release_types(info)&{'album','ep','compilation'}:continue
                    scopes[scope][src]=r|{'local_single_type':'single' in release11.release_types(info)}
                except (OSError,m.HTTPException):continue
            if not scopes:return
            try:artists=m.v12auto.catalog(False)
            except Exception:
                m.v132.monitor_review('Lidarr','review','Artist catalog unavailable; no monitoring changed.');return
            by_artist=defaultdict(list)
            for scope in scopes:by_artist[Path(scope).parts[0]].append(scope)
            names=sorted(by_artist);cursor=int((t.obj('v7_runtime','v132-monitor-cursor',{}) or {}).get('next',0))%len(names)
            batch=(names[cursor:]+names[:cursor])[:12]
            t.put('v7_runtime','v132-monitor-cursor',{'next':(cursor+len(batch))%len(names)})
            rules=m.v12auto.rules()
            for name in batch:
                owners=[a for a in artists if m.v12auto.normname(a.get('path'))==name.casefold()]
                if len(owners)!=1:
                    m.v132.monitor_review(name,'review','No unique Lidarr artist matches the root folder.');continue
                aid=owners[0]['id']
                try:
                    albums=m.lid(cfg,'album',params={'artistId':aid})
                    if not isinstance(albums,list):raise ValueError('Invalid album catalog')
                except Exception:
                    m.v132.monitor_review(name,'review','Artist-specific album lookup failed.');continue
                singles=[a for a in albums if isinstance(a,dict) and str(a.get('albumType','')).casefold()=='single' and type(a.get('id')) is int and (a.get('artistId') or (a.get('artist') or {}).get('id'))==aid]
                for scope in by_artist[name]:
                    records=scopes[scope]
                    if any(m.v12auto.effective(p,rules).get('exclude') or m.v12auto.effective(p,rules).get('singles') is False or m.v12auto.effective(p,rules).get('move') is False for p in records):
                        m.v132.monitor_review(scope,'review','An artist or release exception disables consolidation.');continue
                    gids=set().union(*(group_ids(r) for r in records.values()))
                    if len(gids)>1:
                        m.v132.monitor_review(scope,'review','Conflicting historical release-group IDs.');continue
                    if gids:
                        matches=[a for a in singles if str(a.get('foreignAlbumId','')).casefold() in gids]
                    else:
                        # Legacy moves lacked stored release-group IDs. Require a
                        # unique exact single title matching the ORIGINAL release
                        # folder and explicit single type on each retained file.
                        if not all(r['local_single_type'] or r.get('single_proof')=='standalone folder corroborated' for r in records.values()):
                            m.v132.monitor_review(scope,'review','No saved release ID, explicit single type or verified standalone-folder evidence.');continue
                        folder=release11.normalize_title(release11.folder_title(next(iter(records))))
                        matches=[a for a in singles if release11.normalize_title(a.get('title',''))==folder]
                    if len(matches)!=1:
                        m.v132.monitor_review(scope,'review','No unique single release matched the recorded release identity.');continue
                    album=matches[0];mid=m.valid_mid(album.get('foreignAlbumId'))
                    if not mid:
                        m.v132.monitor_review(scope,'review','Lidarr single has no valid release-group identifier.');continue
                    if prior.get(mid,{}).get('state') in ('paused','restored'):
                        m.v132.monitor_review(scope,prior[mid]['state'],'Monitoring previously protected or restored by an administrator.');continue
                    if prior.get(mid,{}).get('checked',0)>m.now()-300:continue
                    expected=(album.get('statistics') or {}).get('totalTrackCount')
                    if type(expected)!=int or expected<=0 or expected!=len(records) or len({r['destination'] for r in records.values()})!=expected:
                        m.v132.monitor_review(scope,'review','Retained tracks do not match the complete Lidarr single release count.');continue
                    try:
                        tracks=m.lid(cfg,'track',params={'albumId':album['id']})
                        if not isinstance(tracks,list) or len(tracks)!=expected:raise ValueError('Lidarr track list incomplete.')
                        from collections import Counter
                        expected_titles=Counter(release11.normalize_title(x.get('title','')) for x in tracks if isinstance(x,dict))
                        actual_titles=Counter(release11.normalize_title(r['current_values']['title'][0]) for r in records.values())
                        if '' in expected_titles or expected_titles!=actual_titles:raise ValueError('Exact track titles do not match the complete release.')
                        if not album.get('monitored'):
                            save_monitor(mid,album,'already_unmonitored');m.v132.monitor_review(scope,'protected','Single already unmonitored.');continue
                        if any(p['kind']=='album' and p['ident']==album['id'] for p in v.pauses()):
                            m.v132.monitor_review(scope,'review','Existing Wanted management monitoring snapshot.');continue
                        latest=m.lid(cfg,'album/'+str(album['id']))
                        if str(latest.get('foreignAlbumId','')).casefold()!=mid or str(latest.get('albumType','')).casefold()!='single' or (latest.get('statistics') or {}).get('totalTrackCount')!=expected:raise ValueError('Lidarr release changed during verification.')
                        if any(t.signature(t.safe_file(r['destination']))!=r['after'] for r in records.values()):raise ValueError('Consolidated audio changed during verification.')
                        v.pause_album(cfg,album['id'],'singles consolidation')
                        save_monitor(mid,album,'paused');prior[mid]={'state':'paused'}
                        m.v132.monitor_review(scope,'protected','Verified complete single unmonitored; restore through Wanted management.')
                    except Exception as e:
                        detail=str(getattr(e,'detail',e))[:200]
                        save_monitor(mid,album,'deferred',detail);m.v132.monitor_review(scope,'review',detail)
    except Exception:LOG.exception('Singles monitoring reconciliation deferred')
    finally:t.WORK_LOCK.release()

def migrate():
    """Retry old destination conflicts once after enabling the collision policy."""
    with m.db() as c:
        if c.execute("SELECT 1 FROM v7_runtime WHERE id='v131-collision-migration'").fetchone():return
        c.execute("INSERT OR IGNORE INTO v73_pending_auto SELECT path FROM v12_retries WHERE message LIKE '%Destination exists%'")
        c.execute("DELETE FROM v12_retries WHERE message LIKE '%Destination exists%'")
        c.execute("INSERT INTO v7_runtime VALUES('v131-collision-migration','{}')")
