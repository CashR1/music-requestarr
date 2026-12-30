"""Issue causes, verified maintenance history, and lightweight import summaries."""
import hashlib,json
from collections import defaultdict,Counter
from pathlib import Path
from fastapi import Request
import app as m
import v7 as t
import v72

SCHEMA="""
CREATE TABLE IF NOT EXISTS v13_imports(path TEXT PRIMARY KEY, first_seen INTEGER NOT NULL,last_seen INTEGER NOT NULL,status TEXT NOT NULL,body TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS v13_imports_seen ON v13_imports(last_seen);
CREATE TABLE IF NOT EXISTS v13_showcase(name TEXT PRIMARY KEY REFERENCES users(name) ON DELETE CASCADE,body TEXT NOT NULL);
"""
def cause(row):
    k=row.get('kind','')
    if k=='missed singles':
        return row.get('single_reason') or 'Singles metadata or folder mismatch'
    if k=='metadata':
        pieces=[]
        if row.get('suggested',{}).get('artist'):pieces.append('Artist differs from root folder')
        if row.get('suggested',{}).get('albumartist'):pieces.append('Album artist differs from root folder')
        if row.get('suggested',{}).get('title'):pieces.append('Track title whitespace')
        pieces.extend('Remove '+x.replace('_',' ') for x in sorted(set(row.get('remove_flags') or [])))
        if row.get('remove') and not row.get('remove_flags'):pieces.append('Unwanted metadata fields')
        pieces.extend('Missing '+x for x in sorted(row.get('missing_fields') or []))
        return ' · '.join(pieces) or 'Metadata review'
    if k=='incorrect genres':
        if row.get('suggested',{}).get('genre'):return 'Recognized genre → '+row['suggested']['genre']
        if row.get('suggested_clear'):return 'Unresolved genre: clear and remember original values'
        return 'Unapproved or conflicting genre: needs review'
    if k=='missing genres':return 'Missing genre: '+('approved suggestion available' if row.get('suggested',{}).get('genre') else 'no reliable match')
    if k=='inconsistent genres':return 'Genre differs from album consensus'
    if k=='split albums':return 'Conflicting regular release identifiers'
    return {'duplicates':'Potential duplicate title and duration','low quality':'Below configured bitrate threshold','missing artwork':'No embedded or local cover','corrupted audio':'Unreadable or invalid audio'}.get(k,k)
def cause_key(row):
    return hashlib.sha256(json.dumps([row.get('kind'),cause(row)],ensure_ascii=False).encode()).hexdigest()[:32]

@m.app.get('/api/v13/causes')
def causes(req:Request,kind:str='',q:str='',artist:str='',album:str='',offset:int=0):
    m.who(req,True);conf=t.settings();groups={}
    clause,args=v72.filter_sql(kind,q,conf);extra,more=m.v73.scope_sql({'artist':artist,'album':album});clause+=extra;args+=more
    with m.db() as c:
        for raw, in c.execute('SELECT body FROM v7_issues'+clause,args):
            r=json.loads(raw);key=cause_key(r)
            g=groups.setdefault(key,{'id':key,'kind':r['kind'],'label':cause(r),'count':0,'artists':set(),'samples':[],'repairable':0})
            g['count']+=1;g['artists'].add(Path(r['path']).parts[0])
            g['repairable']+=bool(r.get('repairable') and (r.get('suggested') or r.get('remove') or r.get('suggested_clear') or r.get('single_move')))
            if len(g['samples'])<5:g['samples'].append({'path':r['path'],'detail':r.get('detail',''),'source':r.get('genre_source',''),'remove':r.get('remove',[]),'suggested':r.get('suggested',{})})
        counts=v72.active_counts(c,conf)
    rows=sorted(groups.values(),key=lambda x:(-x['count'],x['label']))
    for g in rows:g['artists']=len(g['artists'])
    return {'rows':rows[max(0,offset):max(0,offset)+30],'total':len(rows),'counts':counts,'findings':sum(x['count'] for x in rows)}

def track_events(c,rows):
    now=m.now()
    for kind,path,body in rows:
        if not path:continue
        if kind=='new':
            c.execute("INSERT INTO v13_imports VALUES(?,?,?,?,?) ON CONFLICT(path) DO UPDATE SET last_seen=excluded.last_seen,status=excluded.status,body=excluded.body",(path,now,now,'detected',json.dumps({'message':body.get('message','')})))
        elif kind in ('deferred','repair','repair error'):
            status={'deferred':'deferred','repair':'repaired','repair error':'error'}[kind]
            c.execute('UPDATE v13_imports SET last_seen=?,status=?,body=? WHERE path=?',(now,status,json.dumps({'message':body.get('message',''),'destination':body.get('destination',''),'changes':list(body.get('changes',{})),'removed':body.get('removed',[])}),path))
    c.execute('DELETE FROM v13_imports WHERE last_seen<?',(now-90*86400,))

@m.app.get('/api/v13/imports')
def imports(req:Request):
    m.who(req,True);groups={}
    with m.db() as c:
        for p,first,last,status,raw in c.execute('SELECT path,first_seen,last_seen,status,body FROM v13_imports ORDER BY last_seen DESC LIMIT 10000'):
            parts=Path(p).parts;key='/'.join(parts[:2]);g=groups.setdefault(key,{'path':key,'first':first,'last':last,'counts':Counter(),'samples':[],'changed_fields':set()})
            g['first']=min(first,g['first']);g['last']=max(last,g['last']);g['counts'][status]+=1;d=json.loads(raw);g['changed_fields'].update(d.get('changes',[]));g['changed_fields'].update(d.get('removed',[]))
            if len(g['samples'])<8:g['samples'].append({'path':p,'status':status,**d})
    out=sorted(groups.values(),key=lambda x:-x['last'])[:30]
    for g in out:g['changed_fields']=sorted(g['changed_fields'])
    return {'rows':out}

def finish_import_scan(changed,found,planned):
    planned_paths={p['path'] for p in planned}
    with m.db() as c:
        c.executemany("UPDATE v13_imports SET status='indexed' WHERE path=? AND status='detected'",[(p,) for p in changed if p not in planned_paths and p in found and not found[p].get('error')])
def repair_diff(r):
    before=r.get('current_values',{});out={}
    for k,val in r.get('changes',{}).items():out[k]={'before':before.get(k,[]),'after':[val]}
    for k in r.get('clear',[]):out[k]={'before':before.get(k,[]),'after':[]}
    for k in r.get('remove',[]):out['Removed: '+k]={'before':before.get('Removed: '+k,[]),'after':[]}
    for k,val in r.get('raw_edits',{}).items():out['Raw: '+k]={'before':before.get('Raw: '+k,[]),'after':[val] if val else []}
    return out

@m.app.get('/api/v13/history')
def history(req:Request,q:str='',offset:int=0):
    m.who(req,True)
    with m.db() as c:
        args=(q.casefold()[:200],);where=" WHERE instr(lower(json_extract(body,'$.path')),?)>0"
        total=c.execute('SELECT COUNT(*) FROM v7_repairs'+where,args).fetchone()[0]
        rows=[]
        for raw, in c.execute("SELECT body FROM v7_repairs"+where+" ORDER BY json_extract(body,'$.ts') DESC,rowid DESC LIMIT 25 OFFSET ?",(*args,max(0,offset))):
            r=json.loads(raw);rows.append({k:r.get(k) for k in ('id','path','destination','actor','ts','status','error','backup_mode')}|{'changes':repair_diff(r),'destination':r.get('destination') or r.get('keep'),'collision':r.get('collision') or ('identical' if r.get('single_collision') else None)})
    return {'rows':rows,'total':total}

def learning_source(path,signature,values):
    if not values or not any(x.strip() for x in values):
        with m.db() as c:
            row=c.execute('SELECT signature,values_json FROM v11_genre_memory WHERE path=?',(str(path),)).fetchone()
        if row and json.loads(row[0])==signature:values=json.loads(row[1])
    return list(values or [])

def learn_verified(plan):
    values=plan.get('learn_values',[]);target=plan.get('changes',{}).get('genre')
    if not values or not target:return
    with m.v76.STATE_LOCK:
        conf=t.settings();key=m.v76.combo_key(values);combos=dict(conf['genre_combinations'])
        if target not in conf['genres'] or (key in combos and combos[key]!=target) or len(combos)>=2500 and key not in combos:return
        combos[key]=target
        mappings=dict(conf['mappings'])
        if len(values)==1 and not any(c in values[0] for c in ';,|/') and len(values[0])<=120:
            norm=t.gr.normalize(values[0])
            if norm not in mappings and len(mappings)<2500:mappings[norm]=target
        t.put('v7_settings',1,t.validate_settings({'genre_combinations':combos,'mappings':mappings},conf))

@m.app.get('/api/v13/activity')
def activity(req:Request):
    m.who(req,True)
    with m.db() as c:
        jobs=[json.loads(r[0]) for r in c.execute("SELECT body FROM v7_jobs WHERE json_extract(body,'$.status') IN ('queued','running') ORDER BY json_extract(body,'$.status')='running' DESC,json_extract(body,'$.created') LIMIT 200")]
    active=jobs[0] if jobs else None
    if active:
        p=active.get('progress') or {};scan=t.state() if active['kind']=='scan' and active['status']=='running' else {}
        return {'queued':sum(j['status']=='queued' for j in jobs),'job':{'kind':active['kind'],'status':active['status'],'done':p.get('done',scan.get('phase_done',0)),'total':p.get('total',scan.get('phase_total',0)),'failed':p.get('failed',0),'phase':scan.get('phase','')}}
    return {'queued':0,'job':None}
