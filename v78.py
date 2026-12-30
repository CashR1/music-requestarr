"""Standard metadata only. Classify actual raw keys, not Mutagen's easy aliases."""
import re
from pathlib import Path
import v77

INDEX_VERSION = 3
# Compact names include native ID3 frames, Vorbis comments and MP4 atoms.
# Never include TPE1/TPE2, ©ART/aART or the canonical ARTIST/ALBUMARTIST.
def norm(key):
    k=str(key).casefold().removeprefix('txxx:').removeprefix('----:com.apple.itunes:')
    if k.startswith('©'): return k
    return re.sub(r'[^a-z0-9]', '', k)

ARTIST_IDS = {
    'musicbrainzartistid','musicbrainzartistids','musicbrainzalbumartistid','musicbrainzalbumartistids',
    'musicbrainzreleaseartistid','musicbrainzreleaseartistids','musicbrainztrackartistid','musicbrainztrackartistids',
    'artistid','artistids','albumartistid','albumartistids','musicbrainzartistidentifier','musicbrainzalbumartistidentifier'
}
ALIASES = {
    'artists','albumartists','artistsort','albumartistsort','artistlist','albumartistlist',
    'artistcredit','albumartistcredit','artistcreditname','albumartistcreditname','artistscredit','albumartistscredit',
    'artistname','albumartistname','artistssort','albumartistssort','tsop','tso2','soar','soaa',
    'featuredartist','featuredartists','featuring','featuringartist','featuringartists','guestartist','guestartists',
    'contributingartist','contributingartists','additionalartist','additionalartists'
}
ROLE_KEYS = {
    'composer': {'composer','composers','composersort','tcom','tsoc','©wrt','soco','wmcomposer','wmcomposersortorder'},
    'performer': {'performer','performers','performername','musician','musicians','musiciancredits','tmcl','wmperformer'},
    'producer': {'producer','producers','executiveproducer','executiveproducers','wmproducer'},
    'remixer': {'remixer','remixers','mixartist','mixartists','tpe4','wmmixartist','mixer','mixers','mixingengineer'},
    'conductor': {'conductor','conductors','tpe3','wmconductor'},
    'writer': {'lyricist','lyricists','writer','writers','songwriter','songwriters','text','wmauthor','author','authors','lyricistsort'},
    'credits': {'tipl','ipls','involvedpeople','involvedpeoplelist','engineer','engineers','arranger','arrangers','director','directors','credit','credits'}
}
SINGLE_IDS = {'musicbrainzalbumid','musicbrainzreleaseid','musicbrainzreleasegroupid','albumid','releaseid','releasegroupid',
              'discogsalbumid','discogsreleaseid','discogsmasterid','albumversion','releaseversion','version','edition'}
CUSTOM = {'requestarralbumid'}

def category(key):
    raw=str(key).casefold()
    k=norm(key)
    # Vorbis alternate names normalize to the canonical atom; distinguish them.
    if raw in {'album artist','album_artist','album-artist','artist name'} or k in ALIASES:return 'extra_fields'
    if raw.startswith(('txxx:','----:com.apple.itunes:')) and k in ('artist','albumartist'):return 'extra_fields'
    if k in ARTIST_IDS:return 'remove_mbid'
    if k in CUSTOM:return 'cleanup_requestarr_id'
    if k in SINGLE_IDS:return 'singles_identity'
    for role,keys in ROLE_KEYS.items():
        if k in keys or role=='performer' and (raw.startswith('performer:') or raw.startswith('performer (')):return 'remove_'+role
    return None

ARTIST_FLAGS = ('extra_fields','remove_mbid',*('remove_'+k for k in ROLE_KEYS))
META_FLAGS = (*ARTIST_FLAGS,'cleanup_requestarr_id')
def enabled_removals(keys,conf,auto=False):
    return [k for k in keys if (flag:=category(k)) in META_FLAGS and conf.get(flag,True)
            and (not auto or conf.get('autofix_'+flag,True))]

def identity_info(raw,values):
    data=v77.identity_info(raw,values)
    tags=getattr(raw,'tags',None) or {}
    data.update(version=INDEX_VERSION, conflicting=[str(k) for k in tags.keys() if category(k)=='singles_identity'],
                custom=[str(k) for k in tags.keys() if category(k)=='cleanup_requestarr_id'],
                release_values={str(k):v77._text(val)[:20] for k,val in tags.items() if category(k)=='singles_identity'})
    # A one-track folder with a disc total of 2 is not a standalone single.
    for key,val in tags.items():
        if norm(key) in ('disctotal','totaldiscs','totaldiscnumber'):
            data['multi_track'] |= any(x.strip().isdigit() and int(x.strip())>1 for x in v77._text(val))
        if norm(key)=='disk' and isinstance(val,list):
            data['multi_track'] |= any(isinstance(x,tuple) and len(x)>1 and x[1]>1 for x in val)
    for x in values.get('discnumber',[]):
        if '/' in x and x.split('/',1)[1].isdigit() and int(x.split('/',1)[1])>1:data['multi_track']=True
    return data

def single_state(path,info,root,one_file):
    parts=Path(path).parts
    inside=len(parts)==3 and parts[1].casefold()=='singles'
    tagged=info.get('tags',{}).get('album','').strip().casefold()=='singles'
    protected=v77.protected_release(info) and not inside
    confirmed=inside or (len(parts)==3 and not protected and one_file)
    return inside,tagged,protected,confirmed

def standard_keys(info):
    data=info.get('singles_identity',{})
    return sorted(set(data.get('conflicting',[])+data.get('custom',[])))

def artist_changes(path,info,conf,auto=False):
    artist=Path(path).parts[0];values=info.get('values',{})
    ch={k:artist for k in ('artist','albumartist') if conf.get(k,True)
        and (not auto or conf.get('autofix_'+k,True)) and values.get(k)!=[artist]}
    return ch,enabled_removals(info.get('extra',[]),conf,auto)

def raw_keys(raw):
    return list((getattr(raw,'tags',None) or {}).keys())

def old_custom(key):
    return category(key)=='cleanup_requestarr_id'

def preserve_sidecar(source,tmp,has_art):
    """Carry a valid release cover into a moved single without changing existing art."""
    if has_art(tmp):return None
    from PIL import Image
    import io,base64
    from mutagen import File
    from mutagen.flac import Picture
    from mutagen.id3 import APIC
    from mutagen.mp4 import MP4Cover
    names={'cover':0,'folder':1,'front':2,'album':3}
    candidates=sorted((p for p in source.parent.iterdir() if p.is_file() and not p.is_symlink() and p.stem.casefold() in names and p.suffix.lower() in ('.jpg','.jpeg','.png','.webp')),key=lambda p:(names[p.stem.casefold()],p.name))
    if not candidates:return None
    for p in candidates:
        try:
            if p.stat().st_size>15*1024*1024:continue
            with Image.open(p) as im:
                if im.width*im.height>25_000_000:continue
                im.thumbnail((1600,1600))
                buf=io.BytesIO();im.convert('RGB').save(buf,format='JPEG',quality=92);data=buf.getvalue()
                width,height=im.size
        except (OSError,ValueError):continue
        f=File(tmp);suffix=tmp.suffix.lower()
        if f.tags is None:f.add_tags()
        if suffix=='.mp3':f.tags.add(APIC(encoding=3,mime='image/jpeg',type=3,desc='Cover',data=data))
        elif suffix=='.m4a':f.tags['covr']=[MP4Cover(data,imageformat=MP4Cover.FORMAT_JPEG)]
        elif suffix in ('.flac','.ogg','.opus'):
            pic=Picture();pic.type=3;pic.mime='image/jpeg';pic.width=width;pic.height=height;pic.depth=24;pic.data=data
            if suffix=='.flac':f.add_picture(pic)
            else:f.tags['metadata_block_picture']=[base64.b64encode(pic.write()).decode('ascii')]
        else:raise ValueError('Unsupported artwork embedding format.')
        f.save()
        if not has_art(tmp):raise ValueError('Release artwork could not be verified.')
        return p.name
    raise ValueError('Release artwork exists but could not be safely embedded; original retained.')
