"""Release classification with corroborated standalone-folder evidence."""
import re, unicodedata
from pathlib import Path
from collections import Counter

def release_types(info):
    return {x.strip().casefold() for v in info.get('singles_identity',{}).get('release_types',[]) for x in re.split(r'[;,/|]',v) if x.strip()} | ({info['catalog_release'][0]} if info.get('catalog_release') else set())

def scope(path):
    return '/'.join(Path(path).parts[:2])

def folder_title(path):
    return re.sub(r'\s+\(\d{4}\)$','',Path(path).parts[1]).strip()

def singles_alias(path):
    parts=Path(path).parts
    if len(parts)<3:return False
    def norm(s):return ''.join(c for c in unicodedata.normalize('NFKC',s).casefold() if c.isalnum())
    # Exact artist prefix/suffix only; never match arbitrary album names containing "single".
    a,f=map(norm,parts[:2])
    return bool(a and f in (a+'singles','singles'+a))

def singles_folder(path,aliases=True):
    parts=Path(path).parts
    return len(parts)>=3 and (parts[1].casefold()=='singles' or (aliases and singles_alias(path)))

def classify(path,info,rows,aliases=True,folder_heuristic=True):
    parts=Path(path).parts
    if len(parts)<3:return 'review'
    inside=parts[1].casefold()=='singles'
    types=release_types(info)
    if types & {'album','ep','compilation','audiobook','broadcast','other'}:return 'album'
    if inside:return 'single'
    if aliases and singles_alias(path):
        if any(r.get('error') for r in rows):return 'review'
        if any(release_types(r)&{'album','ep','compilation','audiobook','broadcast','other'} for r in rows):return 'review'
        if len(parts)==3 and (info.get('values',{}).get('album',[])==['Singles'] or 'single' in types or [x.strip().casefold() for x in info.get('values',{}).get('album',[])]==['singles']):return 'single'
        return 'review'
    if any(r.get('error') for r in rows):return 'review'
    if any(release_types(r)&{'album','ep','compilation','audiobook','broadcast','other'} for r in rows):return 'album'
    if 'single' in types and all('single' in release_types(r) for r in rows):
        if len(set().union(*(release_groups(r) for r in rows)))>1:return 'review'
        return 'single' if len(parts)==3 else 'review'
    if folder_heuristic and len(parts)==3 and len(rows)==1 and not types and not info.get('nested_release') and not info.get('singles_identity',{}).get('multi_track'):
        # A standalone folder is strong evidence when its release and track name
        # agree, not just because only one file happens to have imported.
        vals=info.get('values',{})
        title=vals.get('title',[]);album=vals.get('album',[])
        track=vals.get('tracknumber',[]);disc=vals.get('discnumber',[])
        def first(values):
            return len(values)<=1 and (not values or values[0].split('/')[0].strip() in ('','1','01'))
        if len(title)==1 and title[0].strip() and first(track) and first(disc):
            name=normalize_title(title[0])
            if name==normalize_title(folder_title(path)) and (not album or len(album)==1 and normalize_title(album[0]) in (name,'singles')):
                return 'single'
    return 'review'

def normalize_title(s):
    return ' '.join(unicodedata.normalize('NFKC',str(s)).casefold().split())

def restore_title(path,info,rows,aliases=True):
    if classify(path,info,rows,aliases)!='album' or singles_folder(path,aliases):return ''
    if info.get('catalog_release') and info['catalog_release'][0] in ('album','ep','compilation') and info['catalog_release'][1]:return info['catalog_release'][1]
    albums=Counter(v[0] for r in rows if len(v:=r.get('values',{}).get('album',[]))==1 and v[0].strip() and v[0].casefold()!='singles')
    if len(albums)==1:return next(iter(albums))
    if albums:return ''
    if release_types(info)&{'album','ep','compilation'}:
        return folder_title(path)
    return ''

def read_scope(path,root,read,audio):
    """Recheck live siblings immediately before planning/publishing a move."""
    folder=root/Path(path).parts[0]/Path(path).parts[1]
    rows=[];index=catalog_index([Path(path).parts[0]])
    for p in folder.rglob('*'):
        if p.is_symlink():continue
        if p.is_file() and p.suffix.lower() in audio and not p.name.startswith('.'):
            rows.append(catalog_hint(read(p),index))
    return rows

# Exact release group lookup. Prefer artist-scoped reads to the enormous
# unfiltered Lidarr album response; failure is never cached as a success.
_catalog_cache=(0,{})
_artist_album_cache={}
def catalog_index(folders=None):
    global _catalog_cache
    import time,app as m
    now=time.monotonic()
    def convert(albums):
        result={}
        if isinstance(albums,list):
            for a in albums:
                if not isinstance(a,dict):continue
                mid=m.valid_mid(a.get('foreignAlbumId'));kind=str(a.get('albumType','')).casefold()
                if mid and kind in ('album','ep','single','compilation'):
                    result[mid]=(kind,str(a.get('title','')).strip()[:300])
        return result
    if folders is None:
        if _catalog_cache[1] and now-_catalog_cache[0]<300:return _catalog_cache[1]
        try:
            result=convert(m.lid(m.config(),'album')) if m.config() else {}
            if result:_catalog_cache=(now,result)
            return result
        except Exception:return {}
    wanted={str(x).casefold() for x in folders}
    cfg=m.config()
    if not wanted or not cfg:return {}
    # Avoid hundreds of blocking HTTP requests during a whole-library scan.
    # Metadata alone supports local classification; live move verification
    # always uses the exact artist's catalog, where available.
    try:artists=m.v12auto.catalog(True)
    except Exception:return {}
    ids=[];result={};uncached=0
    for a in artists:
        if m.v12auto.normname(a.get('path')) in wanted:ids.append(a['id'])
    for ident in ids:
        key=(str(cfg.get('lidarr_url','')),ident)
        cached=_artist_album_cache.get(key)
        if cached and now-cached[0]<300:
            result.update(cached[1]);continue
        if len(wanted)>20 or uncached>=20:continue
        uncached+=1
        try:
            albums=m.lid(cfg,'album',params={'artistId':ident})
            if not isinstance(albums,list):continue
            values=convert(albums)
            if len(_artist_album_cache)>1024:_artist_album_cache.clear()
            _artist_album_cache[key]=(now,values);result.update(values)
        except Exception:continue
    return result
def release_groups(info):
    from v78 import norm
    return {str(x).strip().casefold() for k,vals in info.get('singles_identity',{}).get('release_values',{}).items() if norm(k)=='musicbrainzreleasegroupid' for x in vals if x} | set(info.get('preserved_release_groups',[]))
def catalog_hint(info,index):
    found={index[k] for k in release_groups(info) if k in index}
    info.pop('catalog_release',None)
    if len(found)==1:info['catalog_release']=list(next(iter(found)))
    return info


def folder_catalog_hint(path,info,index):
    """An exact artist-scoped catalog album/EP blocks an inference from a one-file folder."""
    if release_types(info) or len(Path(path).parts)!=3:return info
    title=normalize_title(folder_title(path))
    matches={val for val in index.values() if normalize_title(val[1])==title}
    protected=sorted(x for x in matches if x[0] in ('album','ep','compilation'))
    if protected:info['catalog_release']=list(protected[0])
    return info
