"""Fast genre jobs, unified artist normalization, and a local metadata editor."""
import json, re, time, threading, uuid, shutil
from collections import Counter, defaultdict
from pathlib import Path
from fastapi import Request
import app as m
import release11
import v6 as v
import v7 as t
import v72
import v74
import genre_rules as gr
import v77
import v78

STATE_LOCK=threading.RLock()
INFLIGHT={}
QUEUE_LOCK=threading.Lock()
QUEUE_CACHE={}
PAUSED=set()
PAUSE_CONDITION=threading.Condition()

def live_repair(rid,state):
    with STATE_LOCK:
        if state.get('status')=='running':INFLIGHT[rid]=dict(state)
        else:INFLIGHT.pop(rid,None)

def active_repairs():
    with STATE_LOCK:return list(INFLIGHT.values())

def import_queue(initial=False):
    # Only the initial preflight can reuse a recent check. Every publication
    # requires a new response; any error invalidates the cache.
    cfg=m.config()
    with QUEUE_LOCK:
        if initial and QUEUE_CACHE.get('config')==cfg and time.monotonic()-QUEUE_CACHE.get('ts',0)<1.5:
            return QUEUE_CACHE['value']
        QUEUE_CACHE.clear()
        q=m.lid(cfg,'queue',params={'page':1,'pageSize':1})
        if isinstance(q,dict) and q.get('totalRecords')==0:QUEUE_CACHE.update(config=cfg,ts=time.monotonic(),value=q)
        return q

def combo_key(values):
    return json.dumps(sorted(gr.normalize(x) for x in values),ensure_ascii=False,separators=(',',':'))

# Only explicit parent/child relationships, never a global 'Rock beats Emo' rule.
PARENTS={'Alternative Rock':{'Rock','Alternative'},'Indie Rock':{'Rock','Indie'},'Classic Rock':{'Rock'},'Hard Rock':{'Rock'},'Progressive Rock':{'Rock'},'Heavy Metal':{'Metal'},'Pop Punk':{'Pop','Punk','Punk Rock'},'Punk Rock':{'Punk','Rock'},'Synthpop':{'Pop','Electronic'}}
def tokens(values,s):
    allowed=t.approved_map(tuple(s['genres']));mappings=s['mappings']
    vals=[]
    for raw in values:
        x=gr.normalize(raw)
        if not x:continue
        if x in allowed or x in mappings:vals.append(x)
        else:vals.extend(y.strip() for y in re.split(r'[;,|/]',x) if y.strip())
    return vals,allowed,mappings

def genre_decision(values,s,evidence=None):
    if not values or not any(x.strip() for x in values):return '', 'review','No genre'
    if len(values)==1 and values[0] in s['genres']:return values[0],'high','Approved tag'
    learned=s.get('genre_combinations',{}).get(combo_key(values))
    if learned in s['genres']:return learned,'high','Learned exact combination'
    vals,allowed,mappings=tokens(values,s)
    direct={allowed[x] for x in vals if x in allowed}
    mapped={allowed.get(x) or mappings.get(x) for x in vals};mapped.discard(None)
    if len(direct)==1:return next(iter(direct)),'high','One approved genre in current tags'
    if vals and all(x in allowed or x in mappings for x in vals) and len(mapped)==1:
        return next(iter(mapped)),'high','All recognized tags agree'
    candidates=direct or mapped
    if len(candidates)>1:
        if evidence:
            for hint in evidence:
                if hint in candidates:return hint,'medium','Local album or artist consensus'
        specific={x for x in candidates if candidates-{x}<=PARENTS.get(x,set())}
        if len(specific)==1:return next(iter(specific)),'medium','More specific approved genre'
    return '', 'review','Conflicting or unknown tags'

def genre_context(rows,conf=None):
    conf=conf or t.settings();allowed=set(conf['genres'])
    album=defaultdict(Counter);artist=defaultdict(Counter)
    for path,values in rows:
        if len(values)!=1 or values[0] not in allowed:continue
        parts=Path(path).parts
        if not parts:continue
        artist[parts[0]][values[0]]+=1
        if len(parts)>2 and not release11.singles_folder(path,conf.get('singles_aliases',True)):album['/'.join(parts[:2])][values[0]]+=1
    def strong(c,minimum):
        top=c.most_common(1)[0]
        return top[0] if top[1]>=minimum and top[1]/sum(c.values())>=.75 else None
    return {'album':{k:strong(c,2) for k,c in album.items()},'artist':{k:strong(c,4) for k,c in artist.items()}}

def context_hint(path,context):
    parts=Path(path).parts
    return [x for x in (context.get('album',{}).get('/'.join(parts[:2])),context.get('artist',{}).get(parts[0])) if x] if parts else []

def queued_genres(c):
    data={}
    for raw, in c.execute("SELECT body FROM v7_jobs WHERE json_extract(body,'$.status') IN ('queued','running')"):
        job=json.loads(raw);body=job['body']
        for x in body.get('genre_groups',[]):
            data[x['id']]={'id':job['id'],'target':x['target'],'status':job['status']}
        if body.get('genre_group'):data[body['genre_group']]={'id':job['id'],'target':body['target'],'status':job['status']}
    return data

def genre_index(conf,c):
    rows=[];groups={};dist=Counter();counts=Counter();unreadable=0
    active=queued_genres(c)
    raw_rows=c.execute("SELECT path,json_extract(body,'$.values.genre'),json_extract(body,'$.signature'),json_extract(body,'$.error') FROM v7_files").fetchall()
    remembered=m.v11.genre_memory(c);cleared=set()
    decoded=[]
    for path,raw,sig,error in raw_rows:
        values=json.loads(raw or '[]');signature=json.loads(sig or 'null')
        if not values and path in remembered and remembered[path][0]==signature:
            values=remembered[path][1];cleared.add(path)
        decoded.append((path,values,signature,error))
    context=genre_context(((p,x) for p,x,s,e in decoded if not e and p not in cleared),conf) if conf['genre_from_library'] else {}
    candidates=defaultdict(Counter);cache={};decisions={}
    locks={path for path,raw in c.execute('SELECT path,body FROM v7_manual') if 'genre' in json.loads(raw)}
    dismissed={r[0] for r in c.execute('SELECT id FROM v71_dismissed')}

    for path,values,signature,error in decoded:
        if error:unreadable+=1;continue
        key=tuple(sorted(values))
        if key not in cache:cache[key]=v74.source_group(values,conf)
        g=cache[key]
        if path in cleared and g['kind']=='approved':g=g|{'kind':'consolidation'}
        counts[g['kind']]+=1
        if g['kind']=='approved':dist[g['genre']]+=1;continue
        group=groups.setdefault(g['id'],g|{'tracks':0,'suggested':'','confidence':'review','reason':'Choose approved genre','resolve_tracks':0,'strip_tracks':0})
        group['tracks']+=1
        if path in cleared:group['remembered']=group.get('remembered',0)+1
        hints=tuple(context_hint(path,context));decision_key=(key,hints)
        if decision_key not in decisions:decisions[decision_key]=v77.local_genre(values,conf,hints,genre_decision)
        target,confidence,reason=decisions[decision_key]
        candidates[g['id']][(target,confidence,reason)]+=1
        active_kind='missing genres' if g['kind']=='missing' or path in cleared else 'incorrect genres'
        can=(path not in locks and v.issue_id(active_kind,path) not in dismissed and Path(path).suffix.lower() in v.REPAIRABLE and isinstance(signature,list) and len(signature)==2 and (conf['missing_genre'] if g['kind']=='missing' else conf['genre']))
        choice=target if can and (confidence=='high' or conf['genre_auto_context']) else ''
        strip=bool(path not in cleared and can and not target and v77.should_strip(values,conf))
        if choice:group['resolve_tracks']+=1
        if strip:group['strip_tracks']+=1
        rows.append((path,signature,values,g['id'],choice,strip))

    for ident,g in groups.items():
        ccounts=candidates[ident]
        targets={x[0] for x in ccounts}
        if len(targets)==1 and '' not in targets:
            g['suggested']=next(iter(targets));g['confidence']='high' if all(x[1]=='high' for x in ccounts) else 'medium';g['reason']=ccounts.most_common(1)[0][0][2]
        if ident in active:g['pending']=active[ident]
    return rows,groups,dict(counts),dict(dist),unreadable

@m.app.get('/api/v76/genre-report')
def genre_report(req:Request,kind:str='consolidation',offset:int=0,q:str=''):
    m.who(req,True);conf=t.settings()
    with m.db() as c:
        _,groups,counts,dist,unreadable=genre_index(conf,c)
    rows=sorted((g for g in groups.values() if (kind=='all' or g['kind']==kind) and (g['kind']!='missing' or conf['missing_genre']) and q[:200].casefold() in g['genre'].casefold()),key=lambda r:(-r['tracks'],r['genre'].casefold()))
    eligible=[x for x in rows if not x.get('pending') and x['suggested']]
    counts['all']=sum(n for k,n in counts.items() if k!='approved' and (k!='missing' or conf['missing_genre']))
    return {'rows':rows[max(0,offset):max(0,offset)+40],'group_total':len(rows),'counts':counts,'distribution':dist,'genres':conf['genres'],'missing_enabled':conf['missing_genre'],'unreadable':unreadable,'high_tracks':sum(x['tracks'] for x in eligible if x['confidence']=='high'),'suggested_tracks':sum(x['tracks'] for x in eligible),'high_groups':sum(x['confidence']=='high' for x in eligible),'suggested_groups':len(eligible),'queued_groups':sum(bool(x.get('pending')) for x in groups.values()),'learn':conf['learn_genre_corrections'],'resolve_tracks':sum(x['resolve_tracks'] for x in rows if not x.get('pending')),'strip_tracks':sum(x['strip_tracks'] for x in rows if not x.get('pending')),'strip_enabled':conf['genre_strip_unresolved']}

def summary_for(plans,conf,selected,**extra):
    return {'id':uuid.uuid4().hex,'action':'fix','selected':selected,'eligible':len(plans),'covered':len(plans),'skipped':max(0,selected-len(plans)),**m.v73.estimate_backup(plans,conf),'backup_free':shutil.disk_usage(m.DATA).free,'moves':sum(bool(x.get('move')) for x in plans),'sample':plans[:3],**extra}

@m.app.post('/api/v76/genre-batch')
def genre_batch(body:dict,req:Request):
    u=m.who(req,True);conf=t.settings()
    if not v.write_enabled():m.err(409,'Music library writes are disabled.')
    mode=body.get('mode','manual');kind=body.get('kind','');q=body.get('q','')
    if mode not in ('manual','high','suggested','resolve') or not isinstance(q,str) or len(q)>200 or kind not in ('','consolidation','unmapped','multiple','missing'):m.err(400,'Invalid genre selection.')
    with m.db() as c:
        rows,groups,_,_,_=genre_index(conf,c);memory=m.v11.genre_memory(c)
        remembered_paths={p for p,s,values,_,_,_ in rows if p in memory and memory[p][0]==s and memory[p][1]==values}
    if mode=='resolve':
        allowed={g['id'] for g in groups.values() if not g.get('pending') and (not kind or g['kind']==kind) and q.casefold() in g['genre'].casefold()}
        plans=[];selected=0;counts=Counter();targets=defaultdict(set)
        for path,sig,values,ident,choice,strip in rows:
            if ident not in allowed:continue
            selected+=1
            if not choice and not strip:continue
            plans.append({'path':path,'signature':sig,'changes':{'genre':choice} if choice else {},'clear':['genre'] if strip else [],'remove':[],'move':False,'source_ids':[]})
            counts[ident]+=1;targets[ident].add(choice or 'Clear genre')
        if not plans:m.err(409,'No eligible genre corrections in this selection.')
        display=[{'id':ident,'label':groups[ident]['genre'],'target':next(iter(targets[ident])) if len(targets[ident])==1 else 'Per-artist resolution'} for ident in counts]
        summary=summary_for(plans,conf,selected,genre_groups=display,genre_label='Resolve or clear genres',target='Per-track resolution',fast=True,cleared_genres=sum('genre' in p['clear'] for p in plans))
        out=v72.save_draft(u,summary,plans)
        return {'job':v72.apply({'id':out['id'],'confirm':True},req),'summary':summary}
    if mode=='manual':
        choices=body.get('groups')
        if not isinstance(choices,list) or not 1<=len(choices)<=2500:m.err(400,'Choose genre groups.')
    else:
        choices=[{'id':g['id'],'target':g['suggested']} for g in groups.values() if g['suggested'] and not g.get('pending') and (not kind or kind==g['kind']) and q.casefold() in g['genre'].casefold() and (mode!='high' or g['confidence']=='high')]
    targets={};rules=[];display=[];selected=0
    for choice in choices:
        if not isinstance(choice,dict) or not isinstance(choice.get('id'),str):m.err(400,'Invalid genre choice.')
        g=groups.get(choice['id'])
        if not g or g.get('pending') or g['id'] in targets or g['kind']=='missing' and not conf['missing_genre']:continue
        approve=choice.get('approve') is True
        target=g['values'][0].strip() if approve and g['can_approve'] else choice.get('target')
        if approve:
            if not g['can_approve']:m.err(400,'Only a single unapproved genre can be added.')
            rules.append({'action':'approve','target':target,'key':gr.normalize(target)})
        elif not isinstance(target,str) or target not in conf['genres']:m.err(400,'Choose an approved genre.')
        if not approve and body.get('learn',conf['learn_genre_corrections']) is True and g['values'] and any(x.strip() for x in g['values']):
            key=combo_key(g['values'])
            if len(key)<=2400 and len(g['values'])<=20:
                rules.append({'action':'learn','key':key,'target':target,'previous':conf['genre_combinations'].get(key)})
        targets[g['id']]=target;display.append({'id':g['id'],'label':g['genre'],'target':target});selected+=g['tracks']
    if not targets:m.err(409,'No eligible unqueued genre groups.')
    plans=[]
    for path,sig,values,ident,_,_ in rows:
        if ident not in targets or not isinstance(sig,list) or len(sig)!=2 or Path(path).suffix.lower() not in v.REPAIRABLE or values==[targets[ident]] and not (path in remembered_paths):continue
        plans.append({'path':path,'signature':sig,'changes':{'genre':targets[ident]},'remove':[],'move':False,'source_ids':[]})
    # Validate all rule changes before enqueueing. At execution, stale rule edits fail atomically.
    if rules:rule_settings(conf,rules)
    summary=summary_for(plans,conf,selected,genre_groups=display,genre_rules=rules,genre_label=display[0]['label'] if len(display)==1 else str(len(display))+' genre groups',target=display[0]['target'] if len(display)==1 else 'approved genres',fast=True)
    if not plans and not rules:m.err(409,'No repairable files in this selection.')
    out=v72.save_draft(u,summary,plans)
    job=v72.apply({'id':out['id'],'confirm':True},req)
    return {'job':job,'summary':summary}

def rule_settings(conf,rules):
    genres=list(conf['genres']);mappings=dict(conf['mappings']);combos=dict(conf['genre_combinations']);seen={}
    for r in rules:
        if r['action']=='approve':
            if r['key'] in t.approved_map(tuple(genres)):m.err(409,'Approved genres changed. Refresh the selection.')
            genres.append(r['target']);mappings.pop(r['key'],None)
        elif r['action']=='learn':
            if r['key'] in seen:
                if seen[r['key']]!=r['target']:m.err(400,'Two choices conflict for the same normalized genre combination.')
                continue
            seen[r['key']]=r['target']
            if combos.get(r['key'])!=r['previous']:m.err(409,'Learned mappings changed. Review again.')
            combos[r['key']]=r['target']
    return t.validate_settings({'genres':genres,'mappings':mappings,'genre_combinations':combos},conf)

def activate_rules(rules,actor):
    with STATE_LOCK:
        s=rule_settings(t.settings(),rules);t.put('v7_settings',1,s)
        v.audit(actor,'genre rules updated',str(len(rules))+' confirmed rules')
        v74.events([('genre rule','',{'message':str(len(rules))+' exact genre rules updated','actor':actor})])

# Common metadata fields and safe, format-aware access to all raw tag names.
def _register_comment():
    from mutagen.easyid3 import EasyID3
    from mutagen.id3 import COMM
    def get(id3,key):return list(id3['COMM::eng'].text)
    def set_(id3,key,values):id3.add(COMM(encoding=3,lang='eng',desc='',text=values))
    def delete(id3,key):del id3['COMM::eng']
    if 'comment' not in EasyID3.valid_keys:EasyID3.RegisterKey('comment',get,set_,delete)
_register_comment()

def is_raw_editable(suffix,key,val):
    norm=t.tag_norm(key)
    if not isinstance(key,str) or len(key)>180 or any(ord(x)<32 for x in key) or t.artist_extra(key) or norm=='requestarr_albumid' or any(x in norm for x in ('musicbrainz','genre','picture','coverart','artwork','acoustid','replaygain','r128','ufid')) or norm in ('tcon','gnre','©gen') or norm in t.EDITOR_KEYS:return False
    data=getattr(val,'text',val)
    if not isinstance(data,(list,tuple)) or not all(isinstance(x,str) for x in data) or len(data)>1 or any(len(x)>1000 or any(ord(y)<32 for y in x) for x in data):return False
    if suffix in ('.flac','.ogg','.opus'):return True
    if suffix=='.mp3':return key.startswith('TXXX:')
    if suffix=='.m4a':return key.startswith('©') and key not in ('©nam','©ART','©alb','©day','©cmt','©grp')
    return False

def inspect_raw(path,edits):
    from mutagen import File
    if not isinstance(edits,dict) or len(edits)>30:m.err(400,'Invalid custom text tags.')
    raw=File(path);tags=getattr(raw,'tags',None) or {};before={}
    for k,x in edits.items():
        if not isinstance(k,str) or not isinstance(x,str) or len(x)>1000 or any(ord(y)<32 for y in x) or k not in tags or not is_raw_editable(path.suffix.lower(),k,tags[k]):m.err(400,'Only existing, supported custom text fields can be changed.')
        before[k]=list(getattr(tags[k],'text',tags[k]))
    return before

def apply_raw(raw,path,edits):
    for k,x in edits.items():
        if x:
            if path.suffix.lower()=='.mp3':raw[k].text=[x]
            else:raw[k]=[x]
        elif k in raw:del raw[k]

def verify_raw(path,edits):
    from mutagen import File
    raw=File(path);tags=getattr(raw,'tags',None) or {}
    return all((list(getattr(tags[k],'text',tags[k]))==[x] if k in tags else False) if x else k not in tags for k,x in edits.items())

def editor_values(path,raw=False):
    from mutagen import File
    from mutagen.easyid3 import EasyID3
    from mutagen.easymp4 import EasyMP4Tags
    f=File(path,easy=True)
    suffix=path.suffix.lower()
    editable=list(t.EDITOR_KEYS) if suffix in ('.flac','.ogg','.opus') else [k for k in t.EDITOR_KEYS if k in (EasyID3.valid_keys if suffix=='.mp3' else EasyMP4Tags.Get if suffix=='.m4a' else {})]
    values={}
    for k in editable:
        try:values[k]=[str(x)[:2000] for x in f.get(k,[])][:30]
        except (ValueError,KeyError,TypeError):values[k]=[]
    result={'editable':editable,'values':values}
    if raw:
        fraw=File(path)
        fields=[]
        for k,val in list((getattr(fraw,'tags',None) or {}).items())[:240]:
            data=getattr(val,'text',val)
            if isinstance(data,(str,int,float)):data=[str(data)]
            if isinstance(data,(list,tuple)) and all(isinstance(x,(str,int,float)) for x in data):display=' | '.join(str(x) for x in data)[:2000]
            else:display='Binary or structured metadata (preserved)'
            fields.append({'key':str(k)[:250],'value':display,'artist_extra':t.artist_extra(k),'editable':is_raw_editable(suffix,str(k),val)})
        result['raw']=fields
    return result

def editor_where(q,artist='',album=''):
    if not isinstance(q,str) or len(q)>200:m.err(400,'Invalid search.')
    scope,args=m.v73.scope_sql({'artist':artist,'album':album})
    return " WHERE (?='' OR instr(lower(path||' '||coalesce(json_extract(body,'$.tags.title'),'')||' '||coalesce(json_extract(body,'$.tags.artist'),'')||' '||coalesce(json_extract(body,'$.tags.album'),'')||' '||coalesce(json_extract(body,'$.tags.genre'),'')),?)>0)"+scope.replace("json_extract(body,'$.path')",'path'),(q.casefold(),q.casefold(),*args)

@m.app.get('/api/v76/editor-files')
def editor_files(req:Request,q:str='',artist:str='',album:str='',offset:int=0,sort:str='path'):
    m.who(req,True);clause,args=editor_where(q,artist,album);offset=max(0,offset)
    order={'path':'path','title':"json_extract(body,'$.tags.title') COLLATE NOCASE,path",'artist':"json_extract(body,'$.tags.artist') COLLATE NOCASE,path",'album':"json_extract(body,'$.tags.album') COLLATE NOCASE,path",'genre':"json_extract(body,'$.tags.genre') COLLATE NOCASE,path"}.get(sort,'path')
    with m.db() as c:
        total=c.execute('SELECT COUNT(*) FROM v7_files'+clause,args).fetchone()[0]
        rows=[]
        for p,raw in c.execute('SELECT path,body FROM v7_files'+clause+' ORDER BY '+order+' LIMIT 100 OFFSET ?',(*args,offset)):
            x=json.loads(raw);rows.append({'path':p,'tags':x.get('tags',{}),'values':x.get('values',{}),'signature':x.get('signature'),'format':x.get('format'),'size':x.get('size'),'bitrate':x.get('bitrate'),'error':x.get('error'),'editable':Path(p).suffix.lower() in v.REPAIRABLE and not x.get('error')})
    return {'rows':rows,'total':total,'offset':offset,'genres':t.settings()['genres'],'write_enabled':v.write_enabled()}

@m.app.get('/api/v76/editor-file')
def editor_file(req:Request,path:str):
    m.who(req,True);p=t.safe_file(path);info=t.current_info(p)
    if info.get('error'):m.err(409,info['error'])
    return info|editor_values(p,raw=True)|{'path':path,'write_enabled':v.write_enabled()}

@m.app.post('/api/v76/editor-plan')
def editor_plan(body:dict,req:Request):
    u=m.who(req,True);conf=t.settings()
    if not v.write_enabled():m.err(409,'Music library writes are disabled.')
    changes=t.validate_changes(body.get('changes',{}),True)
    clear=body.get('clear',[])
    if not isinstance(clear,list) or len(clear)>len(t.EDITOR_KEYS) or any(not isinstance(x,str) or x not in t.EDITOR_KEYS or x in changes for x in clear):m.err(400,'Choose valid fields to clear.')
    normalize=body.get('normalize') is True;raw_edits=body.get('raw_edits',{})
    if not isinstance(raw_edits,dict) or len(raw_edits)>30:m.err(400,'Invalid custom text tags.')
    if not (changes or clear or normalize or raw_edits):m.err(400,'Choose fields to edit.')
    items=body.get('files',[]);all_matching=body.get('all') is True
    if not isinstance(items,list) or len(items)>10000 or not all(isinstance(x,dict) and isinstance(x.get('path'),str) and isinstance(x.get('signature'),list) for x in items):m.err(400,'Choose valid files.')
    wanted={x['path']:x['signature'] for x in items}
    exclude=body.get('exclude',[])
    if not isinstance(exclude,list) or len(exclude)>10000 or any(not isinstance(x,str) or len(x)>2048 for x in exclude):m.err(400,'Invalid excluded files.')
    exclude=set(exclude)
    if not all_matching and not wanted:m.err(400,'Select audio files first.')
    if raw_edits:
        if all_matching or len(wanted)!=1:m.err(400,'Custom text tags require a single selected file.')
        rp=t.safe_file(next(iter(wanted)));inspect_raw(rp,raw_edits)
    clause,args=editor_where(body.get('q',''),body.get('artist',''),body.get('album',''))
    plans=[];selected=0
    with m.db() as c:
        for path,raw in c.execute('SELECT path,body FROM v7_files'+clause,args):
            if all_matching and path in exclude or not all_matching and path not in wanted:continue
            selected+=1;info=json.loads(raw);sig=info['signature']
            if info.get('error') or not all_matching and sig!=wanted[path] or Path(path).suffix.lower() not in v.REPAIRABLE:continue
            # Extended fields are read at execution rather than scanning all audio on preview.
            supported=editor_format_keys(Path(path).suffix.lower())
            ch={k:x for k,x in changes.items() if k in supported and (k not in info.get('values',{}) or info['values'][k]!=[x])}
            rm=[k for k in clear if k in supported and (k not in info.get('values',{}) or info['values'][k])]
            extra=[]
            if normalize:
                a=Path(path).parts[0]
                for k in ('artist','albumartist'):
                    if k not in changes and k not in clear and info['values'].get(k)!=[a]:ch[k]=a
                extra=v78.enabled_removals(info.get('extra',[]),conf)
            if ch or rm or extra or raw_edits:plans.append({'path':path,'signature':sig,'changes':ch,'clear':rm,'raw_edits':raw_edits,'remove':extra,'move':False,'editor':True,'source_ids':[]})
    return v72.save_draft(u,summary_for(plans,conf,selected,scope_edit=True,fast=True),plans)

def editor_format_keys(suffix):
    from mutagen.easyid3 import EasyID3
    from mutagen.easymp4 import EasyMP4Tags
    return set(t.EDITOR_KEYS) if suffix in ('.flac','.ogg','.opus') else set(t.EDITOR_KEYS)&set(EasyID3.valid_keys if suffix=='.mp3' else EasyMP4Tags.Get if suffix=='.m4a' else {})

@m.app.post('/api/v76/job-pause')
def job_pause(body:dict,req:Request):
    m.who(req,True);ident=body.get('id');pause=body.get('pause')
    if not isinstance(ident,str) or type(pause) is not bool:m.err(400,'Choose a running job.')
    with t.JOB_LOCK:
        job=t.obj('v7_jobs',ident)
        if not job or job['kind']!='bulk fix' or job['status']!='running':m.err(409,'Only a running bulk repair can be paused.')
        with PAUSE_CONDITION:
            if pause:PAUSED.add(ident)
            else:PAUSED.discard(ident)
            PAUSE_CONDITION.notify_all()
    return {'paused':pause}

def wait_pause(job):
    with PAUSE_CONDITION:
        while job['id'] in PAUSED and not t.SCAN_CANCEL.is_set():PAUSE_CONDITION.wait(.5)
        if t.SCAN_CANCEL.is_set():PAUSED.discard(job['id'])

def paused(ident):
    with PAUSE_CONDITION:return ident in PAUSED


@m.app.post('/api/v76/forget-combination')
def forget_combination(body:dict,req:Request):
    u=m.who(req,True);key=body.get('key')
    if not isinstance(key,str) or len(key)>2400:m.err(400,'Choose a learned rule.')
    if not t.WORK_LOCK.acquire(False):m.err(409,'Wait for active repairs.')
    try:
        conf=t.settings()
        if key not in conf['genre_combinations']:m.err(409,'Rule already changed.')
        combos=dict(conf['genre_combinations']);combos.pop(key)
        conf=t.validate_settings({'genre_combinations':combos},conf);t.put('v7_settings',1,conf)
        v.audit(u['name'],'learned combination removed',key[:200])
        return {'removed':True,'genre_combinations':conf['genre_combinations']}
    finally:t.WORK_LOCK.release()
