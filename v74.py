"""Exact genre groups and bounded, admin-only tagger events."""
import hashlib, json, logging, re, shutil, uuid
from collections import Counter
from pathlib import Path
from fastapi import Request
import app as m
import v7 as t
import v6 as v
import v72
import genre_rules as gr

SCHEMA="""
CREATE TABLE IF NOT EXISTS v74_events(id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER NOT NULL, kind TEXT NOT NULL, path TEXT NOT NULL, body TEXT NOT NULL);
"""
LOG=logging.getLogger('music-requestarr.tagger')
def events(rows):
    if not rows:return
    try:
        with m.db() as c:
            c.executemany('INSERT INTO v74_events(ts,kind,path,body) VALUES(?,?,?,?)',[(m.now(),kind,path,json.dumps(body,ensure_ascii=False)) for kind,path,body in rows])
            m.v13.track_events(c,rows)
            c.execute('DELETE FROM v74_events WHERE id <= (SELECT COALESCE(MAX(id),0)-3000 FROM v74_events)')
    except Exception:LOG.exception('Could not store tagger activity')

@m.app.get('/api/v74/events')
def event_report(req:Request,kind:str='',offset:int=0):
    m.who(req,True)
    with m.db() as c:
        rows=c.execute("SELECT * FROM v74_events WHERE (?='' OR kind=?) ORDER BY id DESC LIMIT 60 OFFSET ?",(kind,kind,max(0,offset))).fetchall()
        total=c.execute("SELECT COUNT(*) FROM v74_events WHERE (?='' OR kind=?)",(kind,kind)).fetchone()[0]
    return {'rows':[dict(r)|{'body':json.loads(r['body'])} for r in rows],'total':total}

def source_group(raw,s):
    raw=sorted(str(x) for x in raw)
    nonempty=[x for x in raw if x.strip()]
    allowed=t.approved_map(tuple(s['genres']))
    suggestion=t.canonical_genre(raw,s)
    if not nonempty:kind='missing'
    elif len(raw)==1 and raw[0] in s['genres']:kind='approved'
    elif len(raw)>1 or (re.search(r'[;,|/]',raw[0]) and gr.normalize(raw[0]) not in allowed and gr.normalize(raw[0]) not in s['mappings']):kind='multiple'
    elif suggestion:kind='consolidation'
    else:kind='unmapped'
    ident=hashlib.sha256(json.dumps(raw,ensure_ascii=False).encode()).hexdigest()[:32]
    return {'id':ident,'values':raw,'genre':' + '.join(x or '(empty)' for x in raw) or '(no genre)','kind':kind,'suggested':suggestion or '', 'can_approve':len(raw)==1 and bool(raw[0].strip()) and len(raw[0].strip())<=60 and not re.search(r'[;,|/\r\n\x00-\x1f=]',raw[0]) and gr.normalize(raw[0]) not in allowed}

def report(s):
    counts=Counter();groups={};distribution=Counter();total=unreadable=0
    with m.db() as c:
        rows=c.execute("SELECT json_extract(body,'$.values.genre'),json_extract(body,'$.error'),COUNT(*) FROM v7_files GROUP BY 1,2")
        for val,error,n in rows:
            total+=n
            if error:unreadable+=n;continue
            g=source_group(json.loads(val or '[]'),s);counts[g['kind']]+=n
            if g['kind']=='approved':distribution[g['genre']]+=n
            else:
                row=groups.setdefault(g['id'],g|{'tracks':0});row['tracks']+=n
        queued=c.execute('SELECT COUNT(*) FROM v73_genre_queue').fetchone()[0]
    return {'total':total,'unreadable':unreadable,'counts':dict(counts),'distribution':dict(distribution),'groups':sorted(groups.values(),key=lambda r:(-r['tracks'],r['genre'].casefold())),'mapping_count':len(s['mappings']),'queued':queued,'missing_enabled':s['missing_genre'],'genres':s['genres']}

@m.app.get('/api/v74/genre-report')
def genre_report(req:Request,kind:str='consolidation',offset:int=0,q:str=''):
    m.who(req,True);d=report(t.settings())
    rows=[r for r in d.pop('groups') if r['kind']==kind and q[:200].casefold() in r['genre'].casefold()]
    if kind=='missing' and not d['missing_enabled']:rows=[]
    offset=max(0,offset)
    return d|{'rows':rows[offset:offset+40],'group_total':len(rows),'group_counts':{k:sum(r['kind']==k for r in rows) for k in ('consolidation','unmapped','multiple','missing')}}

def activate_genre_rule(rule,actor):
    if not rule:return
    s=t.settings();key=rule['key'];target=rule['target']
    if key in t.approved_map(tuple(s['genres'])) or s['mappings'].get(key)!=rule['previous']:m.err(409,'Genre rules changed since confirmation. Review again.')
    if rule['action']=='approve':
        genres=s['genres']+[target]
        # An approved genre takes precedence over an older automatic mapping.
        mappings={k:x for k,x in s['mappings'].items() if k!=key}
        s=t.validate_settings({'genres':genres,'mappings':mappings},s)
    else:
        if target not in s['genres']:m.err(409,'Target is no longer approved.')
        s=t.validate_settings({'mappings':s['mappings']|{key:target}},s)
    t.put('v7_settings',1,s)
    v.audit(actor,'genre '+rule['action'],key+' = '+target)
    events([('genre rule','',{'message':rule['action']+': '+key+' → '+target,'actor':actor})])

@m.app.post('/api/v74/genre-plan')
def genre_plan(body:dict,req:Request):
    u=m.who(req,True);s=t.settings();ident=body.get('group')
    if not isinstance(ident,str) or not re.fullmatch('[a-f0-9]{32}',ident):m.err(400,'Choose a genre group.')
    target=body.get('genre');approve=body.get('approve') is True
    selected=0;skipped=0;correct=0;plans=[];group=None;rule=None
    with m.db() as c:
        for path,raw in c.execute('SELECT path,body FROM v7_files'):
            info=json.loads(raw)
            if info.get('error'):continue
            values=info.get('values',{}).get('genre',[])
            g=source_group(values,s)
            if g['id']!=ident:continue
            if g['kind']=='approved' or g['kind']=='missing' and not s['missing_genre']:m.err(409,'Group has no active genre correction.')
            if group is None:
                group=g
                if approve:
                    if not g['can_approve']:m.err(400,'Only a single unapproved genre can be added.')
                    target=g['values'][0].strip()
                elif not isinstance(target,str) or target not in s['genres']:m.err(400,'Choose an approved genre.')
                if len(g['values'])==1 and g['kind'] in ('consolidation','unmapped'):
                    source=g['values'][0];key=gr.normalize(source)
                    if key and len(source)<=120 and key not in t.approved_map(tuple(s['genres'])) and not any(ord(x)<32 for x in source):
                        if approve or s['mappings'].get(key)!=target:rule={'action':'approve' if approve else 'map','key':key,'target':target,'previous':s['mappings'].get(key)}
                if approve:
                    t.validate_settings({'genres':s['genres']+[target]},s)
                    if not rule:m.err(400,'Invalid new genre.')
                elif rule:t.validate_settings({'mappings':s['mappings']|{rule['key']:target}},s)
            selected+=1
            if values==[target]:correct+=1;continue
            if Path(path).suffix.lower() not in v.REPAIRABLE or not isinstance(info.get('signature'),list) or len(info['signature'])!=2:skipped+=1;continue
            plans.append({'path':path,'signature':info['signature'],'changes':{'genre':target},'remove':[],'move':False,'source_ids':[]})
    if not group:m.err(409,'Group changed or was resolved. Refresh.')
    if plans and not v.write_enabled():m.err(409,'Music library writes are disabled.')
    summary={'id':uuid.uuid4().hex,'action':'fix','selected':selected,'eligible':len(plans),'covered':len(plans)+correct,'skipped':skipped,'already_correct':correct,'genre_rule':rule,'genre_group':ident,'genre_label':group['genre'],'target':target,**m.v73.estimate_backup(plans,s),'backup_free':shutil.disk_usage(m.DATA).free,'moves':0,'sample':plans[:3]}
    return v72.save_draft(u,summary,plans)
