"""Inline issue decisions, immutable bulk plans, and change-triggered scans."""
import json, logging, os, time, uuid, re, shutil
from pathlib import Path
from fastapi import Request
import app as m
import v7 as t
import v6 as v
import fileops
from concurrent.futures import ThreadPoolExecutor

LOG=logging.getLogger('music-requestarr.bulk')
SCHEMA="""
CREATE TABLE IF NOT EXISTS v72_plans(id TEXT PRIMARY KEY, actor TEXT NOT NULL, created INTEGER NOT NULL, state TEXT NOT NULL, body TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS v72_plans_state ON v72_plans(state,created);
CREATE INDEX IF NOT EXISTS v72_issues_path ON v7_issues(json_extract(body,'$.path'));
CREATE INDEX IF NOT EXISTS v72_issues_kind ON v7_issues(json_extract(body,'$.kind'));
CREATE INDEX IF NOT EXISTS v72_repairs_time ON v7_repairs(json_extract(body,'$.ts'));
"""
KINDS={'missed singles','incorrect genres','missing genres','inconsistent genres','metadata','duplicates','low quality','corrupted audio','missing artwork'}
SWITCHES={'missed singles':'singles','incorrect genres':'genre','missing genres':'missing_genre','inconsistent genres':'album_genre_consistency','duplicates':'duplicates','low quality':'quality','corrupted audio':'corrupt','missing artwork':'missing_art'}

def enabled_kinds(s=None):
    s=s or t.settings()
    return KINDS-{kind for kind,key in SWITCHES.items() if not s[key]}

def filter_sql(kind='',q='',s=None):
    active=sorted(enabled_kinds(s))
    clause=" WHERE id NOT IN (SELECT id FROM v71_dismissed) AND json_extract(body,'$.kind') IN ("+','.join('?' for _ in active)+") AND (?='' OR json_extract(body,'$.kind')=?) AND (?='' OR instr(lower(json_extract(body,'$.path')),?)>0)"
    conf=s or t.settings()
    meta=[]
    for key,flag in [('artist','artist'),('albumartist','albumartist'),('title','title_cleanup')]:
        if conf[flag]:meta.append("json_extract(body,'$.suggested."+key+"') IS NOT NULL")
    for flag,keys in [('extra_fields',t.EXTRA_KEYS),('remove_mbid',t.REMOVE_KEYS)]:
        if conf[flag]:
            # Normalize the raw key like the scanner (ID3 TXXX and MP4 freeform).
            norm="replace(replace(replace(replace(lower(value),'txxx:',''),'----:com.apple.itunes:',''),' ','_'),'-','_')"
            meta.append("EXISTS (SELECT 1 FROM json_each(json_extract(body,'$.remove')) WHERE "+norm+" IN ("+','.join("'"+k+"'" for k in sorted(keys))+"))")
    for k in ('title','album'):
        if conf['missing_'+k]:meta.append("json_extract(body,'$.tags."+k+"')=''")
    clause+=" AND (json_extract(body,'$.kind')!='metadata' OR ("+(' OR '.join(meta) if meta else '0')+"))"
    singles=[]
    if conf['singles_identity']:singles.append("json_extract(body,'$.single_group')=1")
    if conf['singles_metadata']:singles.append("(json_extract(body,'$.single_wrong_tag')=1 OR instr(json_extract(body,'$.single_reason'),'album tag')>0)")
    if conf['singles_folder']:singles.append("(json_extract(body,'$.single_move')=1 OR instr(json_extract(body,'$.single_reason'),'wrong folder')>0 OR json_extract(body,'$.single_reason')='tagged outside multi-file folder')")
    # Old records without the reason field remain visible until the preview refresh.
    singles.append("json_extract(body,'$.single_reason') IS NULL")
    clause+=" AND (json_extract(body,'$.kind')!='missed singles' OR ("+' OR '.join(singles)+"))"
    return clause,(*active,kind,kind,q[:200].casefold(),q[:200].casefold())

def active_counts(c,s=None):
    clause,args=filter_sql(s=s)
    return dict(c.execute("SELECT json_extract(body,'$.kind'),COUNT(*) FROM v7_issues"+clause+" GROUP BY 1",args))

def inline_plan(row,conf,genre='',move_singles=True,locks=None,operation=''):
    """Only use saved scanner suggestions. Unknown values are never invented."""
    path=row.get('path','');sig=row.get('signature');kind=row.get('kind')
    if kind not in enabled_kinds(conf) or not row.get('repairable') or not isinstance(sig,list) or len(sig)!=2:return None
    if kind not in ('missed singles','incorrect genres','missing genres','inconsistent genres','metadata'):return None
    if operation=='genre' and kind not in ('incorrect genres','missing genres','inconsistent genres'):return None
    if operation.startswith('singles_') and kind!='missed singles':return None
    if operation.startswith('metadata_') and kind!='metadata':return None
    changes=dict(row.get('suggested') or {});remove=list(row.get('remove') or [])
    move=False;single_group=False;clear=[];tags=row.get('tags') or {}
    if kind in ('incorrect genres','missing genres','inconsistent genres'):
        if row.get('genre_confidence')=='medium' and not genre and not conf['genre_auto_context']:return None
        if genre and (operation=='genre' or not changes.get('genre')):changes={'genre':genre}
        changes={k:x for k,x in changes.items() if k=='genre' and x in conf['genres']}
        if not changes and not genre and conf['genre_strip_unresolved'] and conf['genre'] and 'genre' not in (locks or {}) and row.get('suggested_clear')==['genre']:clear=['genre']
    elif kind=='missed singles':
        parts=Path(path).parts
        if len(parts)<3:return None
        inside=parts[1].casefold()=='singles'
        # Legacy rows are still safe: repair rechecks one-file source + signature.
        if row.get('single_reason')=='tagged outside multi-file folder' and not row.get('single_group'):return None
        move=not inside and move_singles and conf['singles_folder'] and row.get('single_move',True)
        single_group=bool(conf['singles_identity'] and row.get('single_group'))
        if operation=='singles_tags':move=False;remove=[]
        if operation=='singles_folder':single_group=False
        if operation=='singles_folder':
            if not move or tags.get('album','').casefold()!='singles':return None
            remove=[]
        if operation=='singles_both' and not (move or conf['singles_metadata'] or single_group):return None
        changes={'album':'Singles'}
        if single_group:changes['albumartist']=parts[0]
        # Do not override administrator's previous explicit artist identities.
        if operation not in ('singles_folder','singles_tags') and conf['artist'] and not (locks or {}).get('artist'):changes['artist']=parts[0]
        if operation not in ('singles_folder','singles_tags') and conf['albumartist'] and not (locks or {}).get('albumartist'):changes['albumartist']=parts[0]
    if kind=='metadata':
        changes={k:x for k,x in changes.items() if conf.get('title_cleanup' if k=='title' else k,True)}
        remove=[k for k in remove if t.artist_extra(k) and conf['remove_mbid' if t.artist_id(k) else 'extra_fields']]
        if operation=='metadata_normalize':
            # The combined operation always targets only artist identities.
            changes={k:x for k,x in changes.items() if k in ('artist','albumartist')}
            remove=[k for k in remove if t.artist_extra(k) and conf['remove_mbid' if t.artist_id(k) else 'extra_fields']]
        elif operation=='metadata_artist':changes={k:x for k,x in changes.items() if k=='artist'};remove=[]
        elif operation=='metadata_albumartist':changes={k:x for k,x in changes.items() if k=='albumartist'};remove=[]
        elif operation=='metadata_cleanup':changes={};
    changes={k:x for k,x in changes.items() if k in t.TAG_KEYS and isinstance(x,str) and x.strip() and len(x)<=300 and not any(ord(c)<32 for c in x) and (k!='genre' or x in conf['genres'])}
    if kind!='missed singles' and not changes and not remove and not clear:return None
    if kind=='missed singles' and not move and not single_group and (tags.get('album','').casefold()=='singles' or not conf['singles_metadata']):return None
    return {'path':path,'signature':sig,'changes':changes,'remove':remove,'move':move,'single_group':single_group,'clear':clear,'preserve_artist':operation=='singles_folder','source_ids':[row['id']]}

def selection(body,c,conf):
    kind=body.get('kind','');q=body.get('q','')
    if not isinstance(kind,str) or kind and kind not in KINDS or not isinstance(q,str) or len(q)>200:m.err(400,'Invalid selection filter.')
    all_rows=body.get('all') is True
    ids=body.get('ids',[]);excluded=body.get('exclude',[])
    for arr in (ids,excluded):
        if not isinstance(arr,list) or len(arr)>10000 or any(not isinstance(x,str) or not re.fullmatch('[a-f0-9]{32}',x) for x in arr):m.err(400,'Invalid issue selection.')
    ids=set(ids);excluded=set(excluded)
    if not all_rows and not ids:m.err(400,'Select at least one issue.')
    clause,args=filter_sql(kind,q,conf)
    extra,more=m.v73.scope_sql(body);clause+=extra;args+=more
    if not all_rows and len(ids)<=500:
        clause+=' AND id IN ('+','.join('?' for _ in ids)+')';args=(*args,*sorted(ids))
    selected=[];genre_values=body.get('genre_values')
    if genre_values is not None:
        if not isinstance(genre_values,list) or len(genre_values)>20 or any(not isinstance(x,str) or len(x)>500 for x in genre_values):m.err(400,'Invalid source genre group.')
        genre_values=sorted(genre_values)
        values={p:sorted(json.loads(raw or '[]')) for p,raw in c.execute("SELECT path,json_extract(body,'$.values.genre') FROM v7_files WHERE json_extract(body,'$.error') IS NULL")}
    for r in c.execute('SELECT id,body FROM v7_issues'+clause+' ORDER BY json_extract(body,\'$.path\'),id',args):
        if (all_rows and r[0] not in excluded) or (not all_rows and r[0] in ids):
            item=json.loads(r[1])
            if genre_values is not None and (item['kind'] not in ('incorrect genres','missing genres','inconsistent genres') or values.get(item['path'])!=genre_values):continue
            selected.append(item)
    return selected

@m.app.post('/api/v72/plan')
def create_plan(body:dict,req:Request):
    u=m.who(req,True);conf=t.settings()
    action=body.get('action','fix');genre=body.get('genre','');operation=body.get('operation','')
    if operation not in ('','genre','singles_folder','singles_tags','singles_both','metadata_artist','metadata_albumartist','metadata_cleanup','metadata_normalize'):m.err(400,'Unknown group action.')
    if operation=='genre' and not genre:m.err(400,'Choose an approved genre.')
    if action not in ('fix','dismiss'):m.err(400,'Unknown issue action.')
    if not isinstance(genre,str) or genre and genre not in conf['genres']:m.err(400,'Choose an approved genre.')
    if action=='fix' and not v.write_enabled():m.err(409,'Music library writes are disabled.')
    move=body.get('move_singles',True) is True
    if body.get('scope_edit') is True:
        return scope_edit_plan(body,u,conf)
    with m.db() as c:
        rows=selection(body,c,conf)
        locks={r[0]:json.loads(r[1]) for r in c.execute('SELECT path,body FROM v7_manual')}
        indexed={r[0]:json.loads(r[1]) for r in c.execute('SELECT path,body FROM v7_files')} if operation=='metadata_normalize' else {}
    if operation=='genre':rows=[r for r in rows if r['kind'] in ('incorrect genres','missing genres','inconsistent genres')]
    elif operation.startswith('singles_'):rows=[r for r in rows if r['kind']=='missed singles']
    elif operation.startswith('metadata_'):rows=[r for r in rows if r['kind']=='metadata']
    if not rows:m.err(409,'No matching active issues. Refresh first.')
    plans=[];skipped=0
    if action=='dismiss':
        plans=[{'id':r['id'],'path':r['path'],'signature':r.get('signature')} for r in rows]
    else:
        grouped={};conflicts=set()
        for r in rows:
            if operation=='metadata_normalize':
                info=indexed.get(r['path'],{});desired=Path(r['path']).parts[0]
                ch={k:desired for k in ('artist','albumartist') if conf[k] and info.get('values',{}).get(k)!=[desired]}
                rm=[k for k in info.get('extra',[]) if t.artist_extra(k) and conf['remove_mbid' if t.artist_id(k) else 'extra_fields']]
                p={'path':r['path'],'signature':r['signature'],'changes':ch,'remove':rm,'move':False,'source_ids':[r['id']]} if info and not info.get('error') and r.get('repairable') and (ch or rm) else None
            else:p=inline_plan(r,conf,genre,move,locks.get(r['path'],{}),operation)
            if not p:skipped+=1;continue
            prior=grouped.get(p['path'])
            if prior:
                if p['signature']!=prior['signature'] or any(k in prior['changes'] and prior['changes'][k]!=x for k,x in p['changes'].items()):
                    conflicts.add(p['path']);continue
                if set(prior.get('clear',[])) & set(p['changes']) or set(p.get('clear',[])) & set(prior['changes']):
                    conflicts.add(p['path']);continue
                prior['clear']=sorted(set(prior.get('clear',[])+p.get('clear',[])));prior['single_group']=prior.get('single_group',False) or p.get('single_group',False)
                prior['changes'].update(p['changes']);prior['remove']=sorted(set(prior['remove']+p['remove']));prior['move']|=p['move'];prior['source_ids']+=p['source_ids']
            else:grouped[p['path']]=p
        plans=[p for k,p in grouped.items() if k not in conflicts]
        skipped=len(rows)-sum(len(p['source_ids']) for p in plans)
    ident=uuid.uuid4().hex
    estimate=m.v73.estimate_backup(plans,conf) if action=='fix' else {'backup_bytes':0,'backup_mode':conf['backup_mode'],'full_backups':0,'metadata_backups':0,'no_backups':0}
    summary={'id':ident,'action':action,'selected':len(rows),'eligible':len(plans),'covered':len(rows)-skipped,'skipped':skipped,**estimate,'backup_free':shutil.disk_usage(m.DATA).free if action=='fix' else None,'moves':sum(bool(p.get('move')) for p in plans),'cleared_genres':sum('genre' in p.get('clear',[]) for p in plans),'single_groups':sum(bool(p.get('single_group')) for p in plans),'sample':plans[:3],'fast':body.get('fast') is True}
    if action=='fix' and body.get('learn_genre') is True:
        with m.db() as c:
            sources={path:json.loads(raw or '[]') for path,raw in c.execute("SELECT path,json_extract(body,'$.values.genre') FROM v7_files")}
        if summary['fast']:
            choices={}
            for p in plans:
                values=sources.get(p['path'],[]);target=p['changes'].get('genre')
                if target and values and any(x.strip() for x in values) and not (len(values)==1 and values[0] in conf['genres']):
                    key=m.v76.combo_key(values)
                    if len(key)<=2400 and len(values)<=20:choices.setdefault(key,set()).add(target)
            rules=[{'action':'learn','key':key,'target':next(iter(targets)),'previous':conf['genre_combinations'].get(key)} for key,targets in choices.items() if len(targets)==1 and conf['genre_combinations'].get(key)!=next(iter(targets))]
            if rules:m.v76.rule_settings(conf,rules);summary['genre_rules']=rules
        else:
            for p in plans:
                values=sources.get(p['path'],[]);source=values[0] if len(values)==1 else '';p['learn_genre']=bool(p['changes'].get('genre') and source and t.gr.normalize(source) not in t.approved_map(tuple(conf['genres'])) and len(source)<=120 and not re.search(r'[;,|/]',source))
    return save_draft(u,summary,plans)

def save_draft(u,summary,plans):
    if not plans and not summary.get('genre_rule') and not summary.get('genre_rules'):return summary|{'id':None}
    ident=summary['id']
    with m.db() as c:
        c.execute("DELETE FROM v72_plans WHERE state='draft' AND created<?",(m.now()-900,))
        c.execute("DELETE FROM v72_plans WHERE id IN (SELECT id FROM v72_plans WHERE actor=? AND state='draft' ORDER BY created DESC,rowid DESC LIMIT -1 OFFSET 8)",(u['name'],))
        c.execute("DELETE FROM v72_plans WHERE state IN ('done','cancelled') AND created<?",(m.now()-86400,))
        c.execute("INSERT INTO v72_plans VALUES(?,?,?,'draft',?)",(ident,u['name'],m.now(),json.dumps({'summary':summary,'items':plans})))
    return summary

def scope_edit_plan(body,u,conf):
    if body.get('action','fix')!='fix' or not body.get('artist'):m.err(400,'Select an artist or album scope.')
    changes=t.validate_changes(body.get('changes',{}))
    if not changes or set(changes)-{'genre','artist','albumartist','album'}:m.err(400,'Group edits support genre, artist, album artist and album.')
    if 'album' in changes and not body.get('album'):m.err(400,'Album title edits require an album scope.')
    clause,args=m.v73.scope_sql(body)
    # v7_files have a real path column; use the exact same boundary semantics.
    clause=clause.replace("json_extract(body,'$.path')",'path')
    plans=[];total=0
    with m.db() as c:
        for rel,raw in c.execute('SELECT path,body FROM v7_files WHERE 1=1'+clause,args):
            total+=1;info=json.loads(raw)
            if info.get('error') or Path(rel).suffix.lower() not in v.REPAIRABLE:continue
            applied={k:x for k,x in changes.items() if info.get('values',{}).get(k)!=[x]}
            if not applied:continue
            plans.append({'path':rel,'signature':info['signature'],'changes':applied,'remove':[],'move':False,'source_ids':[]})
    summary={'id':uuid.uuid4().hex,'action':'fix','selected':total,'eligible':len(plans),'covered':len(plans),'skipped':total-len(plans),'scope_edit':True,**m.v73.estimate_backup(plans,conf),'backup_free':shutil.disk_usage(m.DATA).free,'moves':0,'sample':plans[:3]}
    return save_draft(u,summary,plans)

@m.app.post('/api/v72/apply')
def apply(body:dict,req:Request):
    u=m.who(req,True);ident=body.get('id')
    if body.get('confirm') is not True or not isinstance(ident,str):m.err(400,'Confirm selection.')
    # Consume the snapshot and create its job in one transaction; no double submissions.
    with t.JOB_LOCK,m.db() as c:
        c.execute('BEGIN IMMEDIATE')
        row=c.execute('SELECT * FROM v72_plans WHERE id=?',(ident,)).fetchone()
        if not row or row['actor']!=u['name'] or row['state']!='draft' or row['created']<m.now()-900:m.err(409,'Selection expired or already queued. Select again.')
        data=json.loads(row['body']);summary=data['summary']
        if summary['action']=='fix' and summary.get('backup_mode','full')!=t.settings()['backup_mode']:m.err(409,'Backup policy changed. Preview again.')
        if summary['action']=='fix' and summary['eligible'] and not v.write_enabled():m.err(409,'Music library writes are disabled.')
        queued=m.v76.queued_genres(c) if summary.get('genre_groups') or summary.get('genre_group') else {}
        if summary.get('genre_groups') and any(g['id'] in queued for g in summary['genre_groups']):m.err(409,'A selected genre group is already queued or running.')
        if summary.get('genre_group') and summary['genre_group'] in queued:m.err(409,'A correction for this genre group is already queued or running.')
        if summary.get('genre_group') and c.execute("SELECT 1 FROM v7_jobs WHERE json_extract(body,'$.status') IN ('queued','running') AND json_extract(body,'$.body.genre_group')=?",(summary['genre_group'],)).fetchone():m.err(409,'A correction for this genre group is already queued or running.')
        if c.execute("SELECT COUNT(*) FROM v7_jobs WHERE json_extract(body,'$.status') IN ('queued','running')").fetchone()[0]>=200:m.err(409,'Maintenance queue is full.')
        job={'id':uuid.uuid4().hex,'kind':'bulk '+summary['action'],'actor':u['name'],'status':'queued','created':m.now(),'body':{'plan':ident,'total':summary['eligible'],'selected':summary['selected'],'skipped':summary['skipped'],'backup_bytes':summary['backup_bytes']}}
        if summary.get('genre_groups'):job['body'].update(genre_groups=summary['genre_groups'],genre_label=summary['genre_label'],target=summary['target'])
        if summary.get('genre_group'):job['body'].update(genre_group=summary['genre_group'],genre_label=summary['genre_label'],target=summary['target'])
        c.execute('INSERT INTO v7_jobs VALUES(?,?)',(job['id'],json.dumps(job)))
        c.execute("UPDATE v72_plans SET state='queued' WHERE id=?",(ident,))
    return job

def still_active(c,ident,signature,conf):
    row=c.execute('SELECT body FROM v7_issues WHERE id=? AND id NOT IN (SELECT id FROM v71_dismissed)',(ident,)).fetchone()
    if not row:return None
    d=json.loads(row[0])
    if d.get('signature')!=signature or d['kind'] not in enabled_kinds(conf):return None
    return d

def run_batch(job):
    ident=job['body']['plan']
    with m.db() as c:
        r=c.execute('SELECT body,state FROM v72_plans WHERE id=?',(ident,)).fetchone()
        if not r or r['state']!='queued':m.err(409,'Saved selection unavailable.')
        data=json.loads(r['body']);c.execute("UPDATE v72_plans SET state='running' WHERE id=?",(ident,))
    action=data['summary']['action'];items=data['items'];errors=[];retry=[];permission_streak=0;stop_reason='';done=failed=checked=0;last=0;conf=t.settings();start=time.monotonic()
    workers=conf['repair_workers'] if data['summary'].get('fast') and action=='fix' else 1
    if action=='fix' and data['summary'].get('backup_mode','full')!=conf['backup_mode']:
        with m.db() as c:c.execute("UPDATE v72_plans SET state='cancelled',body='{}' WHERE id=?",(ident,))
        m.err(409,'Backup policy changed. Preview again.')
    def progress(force=False):
        nonlocal last
        if force or time.monotonic()-last>=0.8:
            elapsed=max(.01,time.monotonic()-start);rate=checked/elapsed
            job.update(progress={'done':checked,'total':len(items),'succeeded':done,'failed':failed,'elapsed':round(elapsed,1),'rate':round(rate,2),'eta':round((len(items)-checked)/rate) if rate else None,'workers':workers},errors=errors[:30])
            t.put('v7_jobs',job['id'],job);last=time.monotonic()
    def execute(p):
        try:
            if action=='dismiss':
                with m.db() as c:
                    d=still_active(c,p['id'],p.get('signature'),conf)
                    if not d:m.err(409,'Issue changed or was already resolved.')
                    d.update(actor=job['actor'],ts=m.now());c.execute('INSERT OR REPLACE INTO v71_dismissed VALUES(?,?)',(p['id'],json.dumps(d)))
            else:
                with m.db() as c:
                    if not all(still_active(c,x,p['signature'],conf) for x in p['source_ids']):m.err(409,'Issue changed or was already resolved.')
                t.repair(p,job['actor'])
            return None
        except Exception as e:return e
    rule_applied=False;has_rule=bool(data['summary'].get('genre_rule') or data['summary'].get('genre_rules'))
    try:
        if has_rule and not t.SCAN_CANCEL.is_set():
            if items and not v.write_enabled():m.err(409,'Music library writes are disabled.')
            if data['summary'].get('genre_rules'):m.v76.activate_rules(data['summary']['genre_rules'],job['actor'])
            else:m.v74.activate_genre_rule(data['summary']['genre_rule'],job['actor'])
            rule_applied=True;conf=t.settings()
        with ThreadPoolExecutor(max_workers=workers) as pool:
            while checked<len(items):
                m.v76.wait_pause(job)
                if t.SCAN_CANCEL.is_set():break
                # Bound in-flight operations and permission-failure streak. Moves
                # and per-file rule learning are serialized.
                n=min(workers,3-permission_streak,len(items)-checked)
                if items[checked].get('move') or items[checked].get('learn_genre'):n=1
                else:
                    for k in range(1,n):
                        if items[checked+k].get('move') or items[checked+k].get('learn_genre'):n=k;break
                batch=items[checked:checked+n]
                results=list(pool.map(execute,batch)) if n>1 else [execute(batch[0])]
                for p,e in zip(batch,results):
                    checked+=1
                    if e is None:done+=1;permission_streak=0;continue
                    failed+=1;retry.append(p);permission_streak=permission_streak+1 if fileops.permission_error(e) else 0
                    reason=str(getattr(e,'detail',e))[:250]
                    if len(errors)<30:errors.append({'path':p.get('path',''),'error':reason})
                    if action=='fix' and permission_streak>=3:stop_reason='Stopped after 3 consecutive filesystem permission errors. Remaining files were not attempted.'
                    if action=='fix' and ('Insufficient space' in reason or any(x in reason for x in ('Lidarr queue is active','Cannot verify Lidarr queue','Request is currently importing','Read-only mode'))):stop_reason=reason
                progress()
                if stop_reason:break
    finally:
        with m.v76.PAUSE_CONDITION:m.v76.PAUSED.discard(job['id'])
        progress(True)
        with m.db() as c:
            c.execute("UPDATE v72_plans SET state='done',body=? WHERE id=?",(json.dumps({'summary':data['summary'],'retry':retry+items[checked:] if action=='fix' and (not has_rule or rule_applied) else []}),ident))
        if action=='fix' and (done or rule_applied):t.put('v7_runtime','quick-refresh',{'pending':True,'updated':m.now()})
    return {'status':'cancelled' if t.SCAN_CANCEL.is_set() else 'partial' if done and (failed or checked<len(items)) else 'failed' if failed or checked<len(items) else 'complete','progress':job['progress'],'errors':errors,'finished':m.now(),'genre_rule_applied':rule_applied,'message':stop_reason,'retry_available':action=='fix' and bool(retry or checked<len(items)) and (not has_rule or rule_applied)}

def change_probe(root):
    """Stat-only inventory. No tags, artwork, duplicate detection or file writes."""
    with m.db() as c:
        indexed={r[0]:[r[1],r[2]] for r in c.execute("SELECT path,json_extract(body,'$.signature[0]'),json_extract(body,'$.signature[1]') FROM v7_files")}
    seen=set();changed=0;errors=0
    def error(e):
        nonlocal errors
        errors+=1
    for directory,dirs,files in os.walk(root,followlinks=False,onerror=error):
        folder=Path(directory)
        dirs[:]=[name for name in dirs if not name.startswith('.') and not (folder/name).is_symlink()]
        if folder==root:continue
        for name in files:
            p=folder/name
            if name.startswith('.') or p.suffix.lower() not in v.AUDIO:continue
            try:
                if p.is_symlink():continue
                rel=p.relative_to(root).as_posix();seen.add(rel)
                if t.signature(p)!=indexed.get(rel):changed+=1
            except OSError:errors+=1
    missing=len(set(indexed)-seen)
    return {'changed':changed,'missing':missing,'errors':errors,'checked':m.now(),'seen':len(seen)}

def auto_scan_tick(last_probe):
    conf=t.settings();scan=t.state();now=m.now();root=v.music_root()
    if not root:return last_probe
    with m.db() as c:
        if c.execute("SELECT 1 FROM v7_jobs WHERE json_extract(body,'$.status') IN ('queued','running') LIMIT 1").fetchone():return last_probe
    pending=t.obj('v7_runtime','quick-refresh',{}) or {}
    if pending.get('pending') and now-pending.get('updated',now)>=4:
        try:t.job_enqueue('scan','repair refresh',{'full':False,'apply':False});t.put('v7_runtime','quick-refresh',{'pending':False,'updated':now})
        except m.HTTPException:pass
        return last_probe
    if not m.config() or not conf['enabled']:return last_probe
    elapsed=now-(scan.get('finished') or 0)
    backoff=min(3600,60*2**min(6,scan.get('failure_streak',0))) if scan.get('failure_streak') else 0
    if scan.get('status')=='cancelled':backoff=max(backoff,300)
    if elapsed<backoff:return last_probe
    stamp=json.dumps(conf,sort_keys=True)
    scanned=t.obj('v7_runtime','scan-config',{}) or {}
    last_full=(t.obj('v7_runtime','last-full',{}) or {}).get('ts') or (t.obj('v7_runtime','full-schedule-baseline',{}) or {}).get('ts') or now
    if conf['full_scan_schedule'] and not (t.obj('v7_runtime','full-schedule-baseline',{}) or {}).get('ts'):
        t.put('v7_runtime','full-schedule-baseline',{'ts':now})
    enrichment=t.obj('v7_runtime','genre-refresh',{}) or {}
    with m.db() as c:pending_auto=bool(c.execute('SELECT 1 FROM v73_pending_auto LIMIT 1').fetchone())
    reason=None;full=False;apply=conf['auto_apply'] and v.write_enabled();new_only=True
    if not scan.get('finished') or not scanned.get('value'):
        reason='Initial library index';apply=False
    elif conf['full_scan_schedule'] and now-last_full>=conf['full_scan_hours']*3600:
        reason='Scheduled full scan';full=True
    elif scanned.get('value')!=stamp:reason='Configuration change'
    elif conf['scheduled_scan'] and elapsed>=conf['interval_minutes']*60:reason='Scheduled incremental check'
    elif pending_auto and apply and m.v73.repair_allowed(conf) and elapsed>=300:reason='Deferred new-file repairs'
    elif enrichment.get('pending') and elapsed>=300:
        reason='New genre evidence'
    elif conf['watch_changes'] and time.monotonic()-last_probe>=60:
        last_probe=time.monotonic()
        try:probe=change_probe(root)
        except OSError:probe={'checked':now,'changed':0,'missing':0,'errors':1,'seen':0}
        t.put('v7_runtime','watch',probe)
        if probe['changed'] or probe['missing'] or probe['errors']:reason='Library files changed or inaccessible'
    if reason:
        try:
            t.job_enqueue('scan','automatic tagger',{'full':full,'apply':apply,'new_only':new_only,'reason':reason})
            if reason=='New genre evidence':t.put('v7_runtime','genre-refresh',{'pending':False,'updated':now})
        except m.HTTPException:pass
    return last_probe

@m.app.get('/api/v72/watch')
def watch(req:Request):
    m.who(req,True);s=t.settings();return {'enabled':s['enabled'] and s['watch_changes'],'interval':60,'last':t.obj('v7_runtime','watch',{}) or {}}

@m.app.get('/api/v72/jobs-summary')
def jobs_summary(req:Request):
    m.who(req,True)
    with m.db() as c:
        return [dict(r) for r in c.execute("SELECT id,json_extract(body,'$.status') AS status,json_extract(body,'$.kind') AS kind,json_extract(body,'$.finished') AS finished,json_extract(body,'$.body.genre_group') AS genre_group,json_extract(body,'$.body.genre_label') AS genre_label,json_extract(body,'$.body.target') AS target FROM v7_jobs ORDER BY rowid DESC LIMIT 200")]

@m.app.post('/api/v72/restore-dismissed')
def restore_dismissed(body:dict,req:Request):
    u=m.who(req,True)
    if body.get('confirm') is not True:m.err(400,'Confirm restoration.')
    if not t.WORK_LOCK.acquire(False):m.err(409,'Wait for the active maintenance job.')
    try:
        with m.db() as c:
            count=c.execute('SELECT COUNT(*) FROM v71_dismissed').fetchone()[0]
            c.execute('DELETE FROM v71_dismissed')
        v.audit(u['name'],'dismissed issues restored',str(count))
        return {'restored':count}
    finally:t.WORK_LOCK.release()
