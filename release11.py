"""Conservative release classification. Folder count is never proof of a single."""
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

def classify(path,info,rows,aliases=True):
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
    return 'review'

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
    rows=[];index=catalog_index()
    for p in folder.rglob('*'):
        if p.is_symlink():continue
        if p.is_file() and p.suffix.lower() in audio and not p.name.startswith('.'):
            rows.append(catalog_hint(read(p),index))
    return rows

# Optional exact release-group lookup. No title-based catalog matching.
_catalog_cache=(0,{})
def catalog_index():
    global _catalog_cache
    import time,app as m
    now=time.monotonic()
    if now-_catalog_cache[0]<300:return _catalog_cache[1]
    result={}
    try:
        if m.config():
            albums=m.lid(m.config(),'album')
            if isinstance(albums,list):
                for a in albums:
                    if not isinstance(a,dict):continue
                    mid=m.valid_mid(a.get('foreignAlbumId'))
                    kind=str(a.get('albumType','')).lower()
                    if mid and kind in ('album','ep','single','compilation'):
                        result[mid]=(kind,str(a.get('title','')).strip()[:300])
    except Exception:pass
    _catalog_cache=(now,result)
    return result

def release_groups(info):
    from v78 import norm
    return {str(x).strip().casefold() for k,vals in info.get('singles_identity',{}).get('release_values',{}).items() if norm(k)=='musicbrainzreleasegroupid' for x in vals if x} | set(info.get('preserved_release_groups',[]))
def catalog_hint(info,index):
    found={index[k] for k in release_groups(info) if k in index}
    info.pop('catalog_release',None)
    if len(found)==1:info['catalog_release']=list(next(iter(found)))
    return info
