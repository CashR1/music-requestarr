"""Persistent artwork resolver. Only fixed public providers and verified library paths."""
import base64, io, json, logging, os, re, time, threading, uuid
from pathlib import Path
from urllib.parse import urlsplit, urljoin
import requests
from PIL import Image, ImageOps, ImageStat
from fastapi import Request
from fastapi.responses import FileResponse
import app as m
import v5
import v6
import v7 as v

LOG=logging.getLogger('music-requestarr.artwork')
LOCK=threading.RLock()
HOSTS={'api.deezer.com','api.fanart.tv','assets.fanart.tv','images.fanart.tv','upload.wikimedia.org','artwork.lidarr.audio','images.lidarr.audio','cdn.lidarr.audio','images.plex.tv','www.theaudiodb.com','theaudiodb.com','coverartarchive.org','archive.org','e-cdns-images.dzcdn.net','cdn-images.dzcdn.net','cdn-images.dzcdn.net','api.discogs.com'}
RANK={'Manual upload':0,'Local artist photo':5,'Lidarr':10,'Navidrome':20,'Deezer':30,'Fanart.tv':40,'Wikimedia Commons':50,'Local album cover':65,'Cover Art Archive':80}
MAX=8*1024*1024

def host_ok(host):
    return host in HOSTS or host.endswith('.archive.org') or host.endswith('.dzcdn.net')
def http(url,params=None,as_json=False):
    with requests.Session() as s:
        s.trust_env=False
        for _ in range(5):
            p=urlsplit(url);host=p.hostname or ''
            if p.scheme not in ('http','https') or not host_ok(host) or p.username or p.password or p.port not in (None,443):raise ValueError('Unsupported artwork host')
            # No API keys are sent to redirects.
            url=p._replace(scheme='https').geturl()
            with s.get(url,params=params,timeout=(3,5),headers={'User-Agent':v5.USER_AGENT,'Accept':'application/json' if as_json else 'image/*'},allow_redirects=False,stream=True) as r:
                if r.status_code in (301,302,303,307,308):
                    if not r.headers.get('Location'):return None
                    if as_json:return None
                    url=urljoin(url,r.headers['Location']);params=None;continue
                if r.status_code in (401,403,429) or r.status_code>=500:raise RuntimeError('Provider HTTP '+str(r.status_code))
                if r.status_code!=200:return None
                raw=bytearray()
                for part in r.iter_content(65536):
                    raw.extend(part)
                    if len(raw)>MAX:return None
                return json.loads(raw) if as_json else bytes(raw)
    return None

def clean_image(raw):
    if not raw or len(raw)>MAX:return None
    try:
        with Image.open(io.BytesIO(raw)) as im:
            if im.format not in ('JPEG','PNG','WEBP') or im.width<64 or im.height<64 or im.width*im.height>40000000:return None
            im.load();im=ImageOps.exif_transpose(im).convert('RGB');im.thumbnail((800,800))
            # Reject blank/near-solid provider placeholder images.
            if max(ImageStat.Stat(im.resize((32,32))).stddev)<3:return None
            out=io.BytesIO();im.save(out,format='JPEG',quality=88,optimize=True);return out.getvalue()
    except Exception:return None

def folder():
    p=m.DATA/'v7-artwork';p.mkdir(mode=0o700,exist_ok=True);return p
def image_path(mid):return folder()/(mid+'.jpg')
def entry(mid):return v.obj('v7_art',mid,{}) or {}
def enqueue(mid,name='',force=False,priority=False):
    if not m.valid_mid(mid):return
    old=entry(mid)
    if old.get('locked'):return
    if not force and old.get('next_retry',0)>m.now():return
    with m.db() as c:
        if c.execute('SELECT COUNT(*) FROM v7_art_queue').fetchone()[0]>=2500:return
        c.execute('INSERT OR IGNORE INTO v7_art_queue VALUES(?,?,?)',(mid,str(name)[:200],0 if priority else m.now()))
        if priority:c.execute('UPDATE v7_art_queue SET created=0 WHERE mid=?',(mid,))
def hint(mid,name=''):
    d=entry(mid)
    if not d.get('locked') and (not image_path(mid).is_file() or d.get('rank',999)>=65):enqueue(mid,name)
    with m.db() as c:queued=bool(c.execute('SELECT 1 FROM v7_art_queue WHERE mid=?',(mid,)).fetchone())
    if image_path(mid).is_file() and d.get('source'):
        return {'artwork_pending':queued,'managed_image':'/api/v7/artwork/image/'+mid+'?v='+str(d.get('updated',0)),'managed_source':d['source'],'managed_rank':d.get('rank',50),'managed_credit':d.get('credit',''),'managed_license':d.get('license',''),'managed_url':d.get('source_url','')}
    return {'artwork_pending':queued}

def save(mid,name,raw,source,attempts,lock=False,credit='',license='',source_url=''):
    clean=clean_image(raw)
    if not clean:return False
    with LOCK:
        old=entry(mid)
        if old.get('locked') and not lock:return False
        path=image_path(mid);tmp=path.with_name('.'+uuid.uuid4().hex+'.jpg')
        try:tmp.write_bytes(clean);os.replace(tmp,path)
        finally:tmp.unlink(missing_ok=True)
        rank=RANK[source]
        v.put('v7_art',mid,{'mid':mid,'name':name,'source':source,'rank':rank,'credit':credit,'license':license,'source_url':source_url,'locked':lock,'updated':m.now(),'next_retry':m.now()+(365 if rank<65 else 2)*86400,'attempts':attempts,'status':'available'})
        return True

def local_artist(a):
    root=v6.music_root()
    if not root or not a:return None
    # Lidarr's container root may differ. Match its artist folder's basename, not arbitrary paths.
    name=Path(str(a.get('path') or a.get('artistName') or '')).name
    if not name or name in ('.','..'):return None
    candidate=root/name
    if candidate.is_symlink() or not candidate.is_dir() or not candidate.resolve().is_relative_to(root):return None
    return candidate

def local_photo(p,album=False):
    if not p:return None
    if not album:
        paths=[x for x in p.iterdir() if x.is_file() and not x.is_symlink() and x.suffix.lower() in v.IMG_EXT and x.stem.casefold() in ('artist','folder','poster','artist-photo','artist_photo','artistphoto')]
        # folder.jpg at artist root is less reliable but still associated with that exact artist.
        paths.sort(key=lambda x:x.stem.casefold()!='artist')
        for path in paths[:8]:
            if path.stat().st_size<=MAX:
                raw=path.read_bytes()
                if clean_image(raw):return raw
        return None
    for folder in sorted(p.iterdir())[:60]:
        if folder.is_symlink() or not folder.is_dir():continue
        tracks=[]
        for x in sorted(folder.iterdir())[:100]:
            if x.is_symlink() or not x.is_file():continue
            if x.suffix.lower() in v.IMG_EXT and x.stem.casefold() in ('cover','folder','front','album','artwork') and x.stat().st_size<=MAX:
                raw=x.read_bytes()
                if clean_image(raw):return raw
            if x.suffix.lower() in v6.AUDIO:tracks.append(x)
        for audio in tracks[:2]:
            try:
                from mutagen import File
                f=File(audio);tags=f.tags or {}
                pics=[p.data for p in getattr(f,'pictures',[])]+[getattr(tags[k],'data',None) for k in tags if str(k).startswith('APIC')]
                pics+=list(tags.get('covr',[]))
                for raw in pics[:4]:
                    if raw and clean_image(bytes(raw)):return bytes(raw)
            except Exception:continue
    return None

def release_groups(mid):
    d=m.public_metadata('mb','/ws/2/release-group',{'artist':mid,'fmt':'json','limit':50})
    rows=m.dicts(d.get('release-groups'))
    return sorted(rows,key=lambda r: 0 if r.get('primary-type')=='Album' else 1 if r.get('primary-type') in ('EP','Single') else 2)

def deezer_art(mid,name,groups,mb_data):
    # Match linked Deezer artist ID first; otherwise require exact name plus matching release title.
    linked=None
    for r in m.dicts(mb_data.get('relations')):
        p=urlsplit(str((r.get('url') or {}).get('resource','')))
        if p.hostname in ('deezer.com','www.deezer.com') and re.fullmatch(r'/(?:[a-z]{2}/)?artist/\d+/?',p.path):linked=p.path.strip('/').split('/')[-1];break
    if linked:
        a=http('https://api.deezer.com/artist/'+linked,as_json=True)
    else:
        d=http('https://api.deezer.com/search/artist',{'q':name,'limit':12},True) or {}
        candidates=[x for x in m.dicts(d.get('data')) if str(x.get('name','')).casefold()==name.casefold() and str(x.get('id','')).isdigit()]
        if len(candidates)!=1:return None
        a=candidates[0];titles={str(r.get('title','')).casefold() for r in groups}
        albums=http('https://api.deezer.com/artist/'+str(a['id'])+'/albums',{'limit':50},True) or {}
        if not titles.intersection(str(r.get('title','')).casefold() for r in m.dicts(albums.get('data'))):return None
    if not a:return None
    url=a.get('picture_xl') or a.get('picture_big')
    return http(url) if isinstance(url,str) and url else None

def nav_portrait(a,mid):
    if not a:return None
    try:
        cfg=m.config()
        with m.db() as c:valid={r[0] for r in c.execute('SELECT s.digest FROM sessions s JOIN users u ON u.name=s.name WHERE u.enabled=1 AND s.expires>?',(m.now(),))}
        with m.NAV_LOCK:e=next((e for tok,e in m.NAV_SESSIONS.items() if tok in valid and e[0]>m.now() and e[1]==cfg['navidrome_url']),None)
        if not e:return None
        data=m.call(e[1],'/rest/search3.view','POST',form=e[2]|{'query':a.get('artistName',''),'artistCount':20,'albumCount':0,'songCount':0}).get('subsonic-response',{})
        rows=m.dicts((data.get('searchResult3') or {}).get('artist'))
        matches=[r for r in rows if m.valid_mid(r.get('musicBrainzId'))==mid]
        if not matches:
            same=[r for r in rows if str(r.get('name','')).casefold()==str(a.get('artistName','')).casefold() and not m.valid_mid(r.get('musicBrainzId'))]
            if len(same)==1:matches=same
        if len(matches)!=1:return None
        cover=matches[0].get('coverArt')
        raw=v5.image_bytes(e[1]+'/rest/getCoverArt.view',form=e[2]|{'id':cover,'size':640}) if cover else None
        return raw[0] if raw else None
    except Exception:return None

def resolve(mid,name):
    old=entry(mid)
    if old.get('locked'):return
    s=v.settings();vs=v5.settings();attempts=[];start=time.monotonic()
    a=None
    try:
        a=next((r for r in m.dicts(m.catalog()) if m.valid_mid(r.get('foreignArtistId'))==mid),None)
    except Exception:pass
    d,_=v5.cached(mid)
    name=str((a or {}).get('artistName') or d.get('name') or name or 'Unknown artist')[:200]
    p=local_artist(a);best=old.get('rank',999) if image_path(mid).is_file() else 999
    if d.get('photo_overridden'):
        src=d.get('photo')
        if src:
            try:
                result=v5.image_bytes(src,{'User-Agent':v5.USER_AGENT})
                if result and save(mid,name,result[0],'Manual upload',[{'provider':'Existing manual override','status':'found'}],True,credit=d.get('photo_credit',''),license=d.get('photo_license','')):return
            except Exception:pass
        with LOCK:
            current=entry(mid)
            if not current.get('locked'):
                current.update(mid=mid,name=name,status='missing',attempts=[{'provider':'Existing manual override','status':'No valid image; administrator can upload a replacement'}],next_retry=m.now()+3600)
                v.put('v7_art',mid,current)
        return
    def attempt(source,fn,credit='',license='',source_url=''):
        if RANK[source]>=best:return False
        try:
            raw=fn()
            if raw and clean_image(raw):
                attempts.append({'provider':source,'status':'found'})
                return save(mid,name,raw,source,attempts,credit=credit,license=license,source_url=source_url)
            attempts.append({'provider':source,'status':'no verified image'})
        except Exception as e:attempts.append({'provider':source,'status':'provider error','detail':str(e)[:80] if isinstance(e,RuntimeError) and str(e).startswith('Provider HTTP ') else type(e).__name__})
        return False
    if s['artwork_local'] and attempt('Local artist photo',lambda:local_photo(p)):return
    # For artists already in the library, show an exact associated cover immediately
    # while the resolver continues looking for a true artist portrait.
    if s['artwork_local'] and best==999 and p:
        try:
            raw=local_photo(p,True)
            if raw and save(mid,name,raw,'Local album cover',[{'provider':'Local album cover','status':'temporary cover found'}]):best=RANK['Local album cover']
        except Exception:pass
    def lidraw():
        for src in list(dict.fromkeys(v5.lid_photos(a or {})+d.get('lidarr_photos',[])+([d['photo']] if d.get('photo_provider') in ('Lidarr','Administrator') and d.get('photo') else [])))[:8]:
            remote=v5.photo_url(src);local=v5.local_cover(src)
            if local:r=v5.image_bytes(m.config()['lidarr_url']+local,{'X-Api-Key':m.config()['lidarr_key']})
            elif remote:
                r=v5.image_bytes(remote,{'User-Agent':v5.USER_AGENT})
            else:continue
            if r and clean_image(r[0]):return r[0]
        return None
    if vs['lidarr_metadata'] and attempt('Lidarr',lidraw):return
    if vs['navidrome'] and attempt('Navidrome',lambda:nav_portrait(a,mid)):return
    groups=[];mb={}
    if vs['musicbrainz'] and (s['artwork_deezer'] or s['artwork_caa']):
        try:groups=release_groups(mid)
        except Exception:attempts.append({'provider':'MusicBrainz','status':'release lookup failed'})
        if s['artwork_deezer']:
            try:mb=m.public_metadata('mb','/ws/2/artist/'+mid,{'inc':'url-rels','fmt':'json'})
            except Exception:pass
    if s['artwork_deezer'] and attempt('Deezer',lambda:deezer_art(mid,name,groups,mb)):return
    key=os.getenv('FANART_API_KEY','')
    def fanart():
        if not key:return None
        data=http('https://api.fanart.tv/v3/music/'+mid,{'api_key':key},True) or {}
        for item in sorted(m.dicts(data.get('artistthumb')),key=lambda x:-int(x.get('likes',0) or 0))[:4]:
            u=item.get('url')
            if u:
                raw=http(u)
                if clean_image(raw):return raw
        return None
    if s['artwork_fanart']:
        if key:
            if attempt('Fanart.tv',fanart):return
        else:attempts.append({'provider':'Fanart.tv','status':'API key not configured'})
    wiki=d if d.get('photo_provider')=='Wikimedia Commons' else d.get('secondary_photo') or {}
    if vs['wikimedia'] and wiki.get('photo') and attempt('Wikimedia Commons',lambda:http(wiki['photo']),wiki.get('photo_credit',''),wiki.get('photo_license',''),wiki.get('photo_url','')):return
    if s['artwork_local'] and attempt('Local album cover',lambda:local_photo(p,True)):return
    def caa():
        for g in groups[:10]:
            if time.monotonic()-start>65:break
            gid=m.valid_mid(g.get('id'))
            if not gid:continue
            try:r=v5.caa_bytes('https://coverartarchive.org/release-group/'+gid+'/front-500')
            except Exception:r=None
            if r and clean_image(r[0]):return r[0]
        # Some release groups do not expose a front image, but individual releases do.
        for g in groups[:3]:
            if time.monotonic()-start>80:break
            try:
                gid=m.valid_mid(g.get('id'))
                if not gid:continue
                rel=m.public_metadata('mb','/ws/2/release',{'release-group':gid,'fmt':'json','limit':6})
                for r in m.dicts(rel.get('releases'))[:4]:
                    rid=m.valid_mid(r.get('id'))
                    if not rid:continue
                    result=v5.caa_bytes('https://coverartarchive.org/release/'+rid+'/front-250')
                    if result and clean_image(result[0]):return result[0]
            except Exception:continue
        return None
    if s['artwork_caa'] and vs['cover_art'] and attempt('Cover Art Archive',caa):return
    # Retain a known successful image when a refresh fails.
    with LOCK:
        old=entry(mid)
        if old.get('locked'):return
        if old.get('source')=='Local album cover':attempts.append({'provider':'Local album cover','status':'retained fallback'})
        old.update(mid=mid,name=name,attempts=attempts,next_retry=m.now()+3600,status='available' if image_path(mid).is_file() else 'missing')
        v.put('v7_art',mid,old)

def worker(stop):
    if stop.wait(5):return
    while not stop.is_set():
        mid=None
        try:
            with m.db() as c:r=c.execute('SELECT mid,name FROM v7_art_queue ORDER BY created,rowid LIMIT 1').fetchone()
            if r:
                mid,name=r
                resolve(mid,name)
        except Exception:
            LOG.exception('Artwork resolver failed')
            if mid:
                d=entry(mid);d.update(mid=mid,status='missing' if not image_path(mid).exists() else 'available',next_retry=m.now()+900,attempts=[{'provider':'resolver','status':'temporary error'}]);v.put('v7_art',mid,d)
        finally:
            if mid:
                with m.db() as c:c.execute('DELETE FROM v7_art_queue WHERE mid=?',(mid,))
        stop.wait(0.5 if mid else 3)

@m.app.get('/api/v7/artwork/image/{mid}')
def image(mid:str,req:Request):
    u=m.who(req);mid=m.mbid(mid)
    if v5.prefs(u['name'])['images']=='abstract':m.err(404,'Abstract art chosen.')
    path=image_path(mid)
    if not path.is_file():m.err(404,'No artwork cached.')
    return FileResponse(path,media_type='image/jpeg',headers={'Cache-Control':'private,max-age=86400'})

@m.app.get('/api/v7/artwork')
def list_art(req:Request,q:str='',status:str='',offset:int=0):
    m.who(req,True);offset=max(0,offset);artists={}
    try:
        for a in m.dicts(m.catalog()):
            mid=m.valid_mid(a.get('foreignArtistId'))
            if mid:artists[mid]={'mid':mid,'name':a.get('artistName',''),'status':'not checked'}
    except Exception:pass
    with m.db() as c:
        rows=[json.loads(r[0]) for r in c.execute('SELECT body FROM v7_art')]
        queued={r[0]:r[1] for r in c.execute('SELECT mid,name FROM v7_art_queue')}
    for d in rows:artists[d['mid']]=artists.get(d['mid'],{})|d
    for mid,name in queued.items():artists[mid]=artists.get(mid,{'mid':mid,'name':name})|{'queued':True}
    for d in artists.values():
        if d.get('source') and image_path(d['mid']).is_file():d['image']='/api/v7/artwork/image/'+d['mid']+'?v='+str(d.get('updated',0))
        else:d['status']='missing' if d.get('status')=='available' else d.get('status','not checked')
    allrows=sorted(artists.values(),key=lambda d:(d.get('status')=='available',str(d.get('name','')).casefold()))
    counts={k:sum(1 for d in allrows if d.get('status')==k) for k in ('available','missing','not checked')}
    filtered=[d for d in allrows if (not status or d.get('status')==status) and q.casefold() in str(d.get('name','')).casefold()]
    return {'rows':filtered[offset:offset+30],'total':len(filtered),'counts':counts,'queued':len(queued),'offset':offset,'fanart_key_set':bool(os.getenv('FANART_API_KEY'))}

@m.app.post('/api/v7/artwork/retry')
def retry(req:Request,body:dict):
    u=m.who(req,True);m.rate(req,'v7artretry',u['name'],10,60)
    if body.get('all_missing') is True:
        count=0
        for a in m.dicts(m.catalog()):
            mid=m.valid_mid(a.get('foreignArtistId'))
            if mid and not image_path(mid).is_file() and not entry(mid).get('locked'):
                enqueue(mid,a.get('artistName',''),True);count+=1
        return {'requested':count}
    mid=m.mbid(body.get('mid'));d=entry(mid)
    enqueue(mid,d.get('name',''),True,True);return {'requested':1,'locked':bool(d.get('locked'))}

@m.app.post('/api/v7/artwork/upload')
def upload(req:Request,body:dict):
    u=m.who(req,True);m.rate(req,'v7artupload',u['name'],10,60);mid=m.mbid(body.get('mid'))
    raw=body.get('image')
    if not isinstance(raw,str) or len(raw)>MAX*4//3+10:m.err(400,'Choose a JPEG, PNG or WebP under 8 MB.')
    try:raw=base64.b64decode(raw,validate=True)
    except ValueError:m.err(400,'Invalid image.')
    with LOCK:
        if not save(mid,str(body.get('name') or entry(mid).get('name',''))[:200],raw,'Manual upload',[],True):m.err(400,'Unsupported, blank, or oversized image.')
    v6.audit(u['name'],'artist artwork uploaded',mid);return {'saved':True}

@m.app.post('/api/v7/artwork/unlock')
def unlock(req:Request,body:dict):
    u=m.who(req,True);mid=m.mbid(body.get('mid'));d=entry(mid)
    with LOCK:
        d=entry(mid)
        if d.get('locked'):
            # Explicit confirmation permits replacing the manual image; preserve it until a new image resolves.
            d.update(locked=False,rank=999,next_retry=0);v.put('v7_art',mid,d)
    enqueue(mid,d.get('name',''),True,True);v6.audit(u['name'],'artist artwork unlocked',mid);return {'saved':True}

@m.app.post('/api/v7/artwork/publish')
def publish(req:Request,body:dict):
    u=m.who(req,True);mid=m.mbid(body.get('mid'))
    if body.get('confirm') is not True:m.err(400,'Confirm publishing the artist image.')
    if not v6.write_enabled():m.err(409,'Write access is disabled.')
    # Only a verified, already tracked local artist is eligible.
    a=next((x for x in m.dicts(m.catalog()) if m.valid_mid(x.get('foreignArtistId'))==mid),None)
    target=local_artist(a);cache=image_path(mid)
    if not target or not cache.is_file():m.err(409,'No verified local artist folder or cached image.')
    with v6.LOCK:
        if any(x.stem.casefold()=='artist' and x.suffix.lower() in v.IMG_EXT for x in target.iterdir()):m.err(409,'Artist artwork already exists; no overwrite performed.')
        if v.settings()['protect_imports']:
            try:q=m.lid(m.config(),'queue',params={'page':1,'pageSize':1})
            except Exception:m.err(409,'Cannot verify active imports.')
            if not isinstance(q,dict) or q.get('totalRecords')!=0:m.err(409,'Wait until Lidarr queue is empty.')
        dest=target/'artist.jpg';tmp=target/('.mr-art-'+uuid.uuid4().hex+'.jpg')
        try:
            tmp.write_bytes(cache.read_bytes());os.link(tmp,dest)
        except OSError:m.err(409,'Unable to safely publish image. Check folder permissions and existing artwork.')
        finally:tmp.unlink(missing_ok=True)
    v6.audit(u['name'],'artist artwork published',mid)
    return {'saved':True,'path':dest.relative_to(v6.music_root()).as_posix()}
