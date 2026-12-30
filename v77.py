"""V0.7.7: preserve original release identities while grouping synthetic Singles."""
import hashlib
import re
from pathlib import Path

GROUP_TAG = 'REQUESTARR_ALBUMID'
INDEX_VERSION = 1

def group_id(artist):
    return 'requestarr-singles-' + hashlib.sha256(artist.encode('utf-8')).hexdigest()[:32]

def _text(value):
    if hasattr(value, 'text'): value = value.text
    if not isinstance(value, (list, tuple)): value = [value]
    return [x.decode('utf-8', 'replace') if isinstance(x, bytes) else str(x) for x in value]

def _norm(key):
    return re.sub(r'[^a-z0-9]', '', str(key).lower().removeprefix('txxx:').removeprefix('----:com.apple.itunes:'))

def identity_info(raw, values):
    tags = getattr(raw, 'tags', None) or {}
    group = []; types = []; totals = []
    for key, val in tags.items():
        k = _norm(key)
        if k == 'requestarralbumid': group.extend(_text(val))
        if k in ('musicbrainzalbumtype','releasetype','albumtype'): types.extend(_text(val))
        if k in ('tracktotal','totaltracks','totaltrack','totaltracknumber'): totals.extend(_text(val))
        if k == 'trkn' and isinstance(val, list):
            totals.extend(str(x[1]) for x in val if isinstance(x, tuple) and len(x)>1)
    for x in values.get('tracknumber', []):
        if '/' in x: totals.append(x.split('/', 1)[1])
    return {'version': INDEX_VERSION, 'group':group, 'release_types':types,
            'multi_track': any(re.match(r'^\d+$', x.strip()) and int(x.strip())>1 for x in totals)}

def protected_release(info):
    data=info.get('singles_identity', {})
    types={x.strip().lower() for v in data.get('release_types',[]) for x in re.split(r'[;,/|]',v)}
    return bool(types & {'album','ep'} or data.get('multi_track'))

def set_group(raw, path, value):
    if raw.tags is None: raw.add_tags()
    tags=raw.tags
    for key in list(tags.keys()):
        if _norm(key)=='requestarralbumid': del tags[key]
    if value:
        suffix=Path(path).suffix.lower()
        if suffix=='.mp3':
            from mutagen.id3 import TXXX
            tags.add(TXXX(encoding=3,desc=GROUP_TAG,text=[value]))
        elif suffix=='.m4a':
            from mutagen.mp4 import MP4FreeForm
            tags['----:com.apple.iTunes:'+GROUP_TAG]=[MP4FreeForm(value.encode('utf-8'))]
        else: tags[GROUP_TAG]=[value]
    raw.save()

def local_genre(values, conf, evidence, base_decision):
    """Only use strong, explicitly approved local hints; never guess an unrelated genre."""
    target,confidence,reason=base_decision(values,conf,evidence)
    if target: return target,confidence,reason
    # No recognized source contradicts the artist/album evidence.
    from v76 import tokens
    vals, allowed, mappings=tokens(values,conf)
    known={allowed.get(x) or mappings.get(x) for x in vals}-{None}
    for hint in evidence or []:
        if hint in conf['genres'] and (not known or hint in known):
            return hint,'medium','Strong local album or artist baseline'
    return '',confidence,reason

def should_strip(values, conf):
    return bool(conf.get('genre_strip_unresolved') and conf.get('genre') and any(x.strip() for x in values)
                and not (len(values)==1 and values[0] in conf['genres']))
