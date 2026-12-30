"""Inline issue decisions, immutable bulk plans, and change-triggered scans."""
import json, logging, os, time, uuid, re, shutil
from pathlib import Path
from fastapi import Request
import app as m
import v7 as t
import v6 as v
import fileops
import v78
from concurrent.futures import ThreadPoolExecutor

LOG=logging.getLogger('music-requestarr.bulk')
SCHEMA="""
CREATE TABLE IF NOT EXISTS v72_plans(id TEXT PRIMARY KEY, actor TEXT NOT NULL, created INTEGER NOT NULL, state TEXT NOT NULL, body TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS v72_plans_state ON v72_plans(state,created);
CREATE INDEX IF NOT EXISTS v72_issues_path ON v7_issues(json_extract(body,'$.path'));
CREATE INDEX IF NOT EXISTS v72_issues_kind ON v7_issues(json_extract(body,'$.kind'));
CREATE INDEX IF NOT EXISTS v72_repairs_time ON v7_repairs(json_extract(body,'$.ts'));
"""
KINDS={'missed singles','incorrect genres','missing genres','inconsistent genres','metadata','duplicates','low quality','corrupted audio','missing artwork','split albums'}
SWITCHES={'missed singles':'singles','incorrect genres':'genre','missing genres':'missing_genre','inconsistent genres':'album_genre_consistency','duplicates':'duplicates','low quality':'quality','corrupted audio':'corrupt','missing artwork':'missing_art'}

def enabled_kinds(s=None):
    s=s or t.settings()
    return KINDS-{kind for kind,key in SWITCHES.items() if not s[key]}-({'split albums'} if not (s['split_albums'] or s['remove_album_ids']) else set())-({'metadata'} if not s.get('metadata_checks',True) else set())

def filter_sql(kind='',q='',s=None):
    active=sorted(enabled_kinds(s))
    clause=" WHERE id NOT IN (SELECT id FROM v71_dismissed) AND json_extract(body,'$.kind') IN ("+','.join('?' for _ in active)+") AND (?='' OR json_extract(body,'$.kind')=?) AND (?='' OR instr(lower(json_extract(body,'$.path')),?)>0)"
    conf=s or t.settings()
    meta=[]
    for key,flag in [('artist','artist'),('albumartist','albumartist'),('title','title_cleanup')]:
        if conf[flag]:meta.append("json_extract(body,'$.suggested."+key+"') IS NOT NULL")
    for flag in v78.META_FLAGS:
        if conf.get(flag,True):
            meta.append("EXISTS (SELECT 1 FROM json_each(json_extract(body,'$.remove_flags')) WHERE value='"+flag+"')")
    # Pre-upgrade findings are only used until the versioned scan rebuilds them.
    for flag,keys in [('extra_fields',t.EXTRA_KEYS),('remove_mbid',t.REMOVE_KEYS)]:
        if conf[flag]:
            norm="replace(replace(replace(replace(lower(value),'txxx:',''),'----:com.apple.itunes:',''),' ','_'),'-','_')"
            meta.append("(json_extract(body,'$.remove_flags') IS NULL AND EXISTS (SELECT 1 FROM json_each(json_extract(body,'$.remove')) WHERE "+norm+" IN ("+','.join("'"+k+"'" for k in sorted(keys))+")))")
    for k in ('title','album'):
        if conf['missing_'+k]:meta.append("json_extract(body,'$.tags."+k+"')=''")
    clause+=" AND (json_extract(body,'$.kind')!='metadata' OR ("+(' OR '.join(meta) if meta else '0')+"))"
    singles=[]
    if conf['singles_identity']:singles.append("json_extract(body,'$.single_group')=1")
    if conf['restore_album_singles']:singles.append("json_extract(body,'$.restore_album')=1")
    if conf['singles']:singles.append("json_extract(body,'$.review_single')=1")
    if conf['singles_metadata']:singles.append("(json_extract(body,'$.single_wrong_tag')=1 OR instr(json_extract(body,'$.single_reason'),'album tag')>0)")
    if conf['singles_folder']:singles.append("(json_extract(body,'$.single_move')=1 OR instr(json_extract(body,'$.single_reason'),'wrong folder')>0 OR json_extract(body,'$.single_reason')='tagged outside multi-file folder')")
    # Old records without the reason field remain visible until the preview refresh.
    singles.append("json_extract(body,'$.single_reason') IS NULL")
    clause+=" AND (json_extract(body,'$.kind')!='missed singles' OR ("+' OR '.join(singles)+"))"
    return clause,(*active,kind,kind,q[:200].casefold(),q[:200].casefold())

def active_counts(c,s=None):
    clause,args=filter_sql(s=s)
    return dict(c.execute("SELECT json_extract(body,'$.kind'),COUNT(*) FROM v7_issues"+clause+" GROUP BY 1",args))

GENRE_KINDS={'incorrect genres','missing genres','inconsistent genres'}
GENRE_ACTIONS={'genre','genre_auto','genre_artist','genre_clear'}
SINGLE_ACTIONS={'singles_folder','singles_tags','singles_both','singles_ids'}
META_ACTIONS={'metadata_artist','metadata_albumartist','metadata_cleanup','metadata_normalize','metadata_credits','metadata_custom'}
OPERATIONS={'','bulk_edit','split_album'}|GENRE_ACTIONS|SINGLE_ACTIONS|META_ACTIONS

def inline_plan(row,conf,genre='',move_singles=True,locks=None,operation='',info=None,context=None,bulk_changes=None):
    """One registry for per-file, group and all-matching repairs."""
    path=row.get('path','');sig=row.get('signature');kind=row.get('kind');parts=Path(path).parts
    if kind not in enabled_kinds(conf) or not row.get('repairable') or not isinstance(sig,list) or len(sig)!=2 or not parts:return None
    if kind not in GENRE_KINDS|{'missed singles','metadata','split albums'} and operation!='bulk_edit':return None
    if operation=='split_album' and kind!='split albums':return None
    if operation in GENRE_ACTIONS and kind not in GENRE_KINDS:return None
    if operation in SINGLE_ACTIONS and kind!='missed singles':return None
    if operation in META_ACTIONS and kind!='metadata':return None
    info=info or {};values=info.get('values',{});tags=row.get('tags') or {}
    changes=dict(row.get('suggested') or {});remove=list(row.get('remove') or [])
    move=False;single_group=False;clear=[]
    if operation=='bulk_edit':
        changes={k:x for k,x in (bulk_changes or {}).items() if values.get(k)!=[x]};remove=[]
    elif kind in GENRE_KINDS:
        if operation=='genre_artist':
            target=(context or {}).get('artist',{}).get(parts[0])
            changes={'genre':target} if target in conf['genres'] else {}
        elif operation=='genre_clear':
            changes={}
            if row.get('suggested_clear')==['genre'] and conf['genre_strip_unresolved'] and 'genre' not in (locks or {}):clear=['genre']
        else:
            if row.get('genre_confidence')=='medium' and not genre and not conf['genre_auto_context']:return None
            if genre and (operation=='genre' or not changes.get('genre')):changes={'genre':genre}
            changes={k:x for k,x in changes.items() if k=='genre' and x in conf['genres']}
            if not changes and not genre and conf['genre_strip_unresolved'] and conf['genre'] and 'genre' not in (locks or {}) and row.get('suggested_clear')==['genre']:clear=['genre']
        remove=[]
    elif kind=='missed singles':
        if len(parts)<3:return None
        if row.get('restore_album'):
            if not conf['restore_album_singles'] or operation not in ('','singles_both','singles_tags'):return None
            if row.get('restore_destination') and (operation=='singles_tags' or not move_singles):return None
            target=(row.get('suggested') or {}).get('album')
            if not target or target.casefold()=='singles':return None
            return {'path':path,'signature':sig,'changes':{'album':target},'remove':[],'move':bool(row.get('restore_destination')),'single_group':False,'restore_album':True,'restore_destination':row.get('restore_destination',''),'clear':[],'source_ids':[row['id']]}
        if row.get('review_single'):return None
        inside=len(parts)==3 and parts[1].casefold()=='singles'
        can_move=not inside and conf['singles_folder'] and row.get('single_move',True)
        # Candidate eligibility is revalidated on the actual file by inspect_plan.
        if not row.get('suggested') and not row.get('single_group') and not can_move:return None
        move=bool(can_move and move_singles and operation not in ('singles_tags','singles_ids'))
        single_group=bool(conf['singles_identity'] and (row.get('single_group') or row.get('single_wrong_tag') or move or operation in ('singles_tags','singles_both','singles_ids')))
        # A non-move action must actually change tags; no no-op completions.
        if not move and not single_group and not row.get('single_wrong_tag') and tags.get('album','').casefold()=='singles':return None
        if operation=='singles_folder' and not move:return None
        if operation=='singles_ids' and not row.get('single_group'):return None
        changes={'album':'Singles'} if move or single_group or row.get('single_wrong_tag') else {}
        if changes:
            changes.update({k:parts[0] for k in ('artist','albumartist') if conf[k]})
        # If the index was generated before v0.7.8, fresh inspection adds actual IDs.
        remove=remove if single_group else []
    elif kind=='split albums':
        changes={};remove=list(row.get('remove') or [])
    elif kind=='metadata':
        changes={k:x for k,x in changes.items() if conf.get('title_cleanup' if k=='title' else k,True)}
        remove=v78.enabled_removals(remove,conf)
        if operation=='metadata_normalize' and info:
            changes,remove=v78.artist_changes(path,info,conf)
            remove=[k for k in remove if v78.category(k) in v78.ARTIST_FLAGS]
        elif operation=='metadata_artist':changes={k:x for k,x in changes.items() if k=='artist'};remove=[]
        elif operation=='metadata_albumartist':changes={k:x for k,x in changes.items() if k=='albumartist'};remove=[]
        elif operation=='metadata_cleanup':changes={};remove=[k for k in remove if v78.category(k) in v78.ARTIST_FLAGS]
        elif operation=='metadata_credits':changes={};remove=[k for k in remove if v78.category(k) in {'remove_'+x for x in v78.ROLE_KEYS}]
        elif operation=='metadata_custom':changes={};remove=[k for k in remove if v78.old_custom(k)]
    changes={k:x for k,x in changes.items() if k in t.TAG_KEYS and isinstance(x,str) and x.strip() and len(x)<=300 and not any(ord(c)<32 for c in x) and (k!='genre' or x in conf['genres'])}
    if not changes and not remove and not clear and not move and not single_group:return None
    return {'path':path,'signature':sig,'changes':changes,'remove':remove,'move':move,'single_group':single_group,'split_album':kind=='split albums','clear':clear,'source_ids':[row['id']]}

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
    selected=[];genre_values=body.get('genre_values');cause=body.get('cause')
    if cause is not None and (not isinstance(cause,str) or not re.fullmatch('[a-f0-9]{32}',cause)):m.err(400,'Invalid issue cause.')
    if genre_values is not None:
        if not isinstance(genre_values,list) or len(genre_values)>20 or any(not isinstance(x,str) or len(x)>500 for x in genre_values):m.err(400,'Invalid source genre group.')
        genre_values=sorted(genre_values)
        values={p:sorted(json.loads(raw or '[]')) for p,raw in c.execute("SELECT path,json_extract(body,'$.values.genre') FROM v7_files WHERE json_extract(body,'$.error') IS NULL")}
    for r in c.execute('SELECT id,body FROM v7_issues'+clause+' ORDER BY json_extract(body,\'$.path\'),id',args):
        if (all_rows and r[0] not in excluded) or (not all_rows and r[0] in ids):
            item=json.loads(r[1])
            if cause and m.v13.cause_key(item)!=cause:continue
            if genre_values is not None and (item['kind'] not in ('incorrect genres','missing genres','inconsistent genres') or values.get(item['path'])!=genre_values):continue
            selected.append(item)
    return selected

@m.app.post('/api/v72/plan')
def create_plan(body:dict,req:Request):
    u=m.who(req,True);conf=t.settings()
    action=body.get('action','fix');genre=body.get('genre','');operation=body.get('operation','')
    if operation not in OPERATIONS:m.err(400,'Unknown group action.')
    if operation=='genre' and not genre:m.err(400,'Choose an approved genre.')
    bulk_changes={}
    if operation=='bulk_edit':
        bulk_changes=t.validate_changes(body.get('changes',{}))
        if not bulk_changes or set(bulk_changes)-{'artist','albumartist','album','genre'}:m.err(400,'Choose artist, album artist, album or an approved genre.')
    if action not in ('fix','dismiss'):m.err(400,'Unknown issue action.')
    if not isinstance(genre,str) or genre and genre not in conf['genres']:m.err(400,'Choose an approved genre.')
    if action=='fix' and not v.write_enabled():m.err(409,'Music library writes are disabled.')
    move=body.get('move_singles',True) is True
    if body.get('scope_edit') is True:
        return scope_edit_plan(body,u,conf)
    with m.db() as c:
        rows=selection(body,c,conf)
        if action=='fix' and operation in ('','split_album'):
            scopes={r.get('release_scope') for r in rows if r['kind']=='split albums'}
            if scopes:
                seen={r['id'] for r in rows}
                for raw, in c.execute("SELECT body FROM v7_issues WHERE json_extract(body,'$.kind')='split albums' AND id NOT IN (SELECT id FROM v71_dismissed)"):
                    r=json.loads(raw)
                    if r.get('release_scope') in scopes and r['id'] not in seen:rows.append(r);seen.add(r['id'])
        locks={r[0]:json.loads(r[1]) for r in c.execute('SELECT path,body FROM v7_manual')}
        indexed={r[0]:json.loads(r[1]) for r in c.execute('SELECT path,body FROM v7_files')} if operation in ('metadata_normalize','genre_artist','bulk_edit') else {}
    if operation in GENRE_ACTIONS:rows=[r for r in rows if r['kind'] in GENRE_KINDS]
    elif operation.startswith('singles_'):rows=[r for r in rows if r['kind']=='missed singles']
    elif operation=='split_album':rows=[r for r in rows if r['kind']=='split albums']
    elif operation.startswith('metadata_'):rows=[r for r in rows if r['kind']=='metadata']
    if not rows:m.err(409,'No matching active issues. Refresh first.')
    plans=[];skipped=0
    if action=='dismiss':
        plans=[{'id':r['id'],'path':r['path'],'signature':r.get('signature')} for r in rows]
    else:
        grouped={};conflicts=set()
        context=m.v76.genre_context(((path,info.get('values',{}).get('genre',[])) for path,info in indexed.items() if not info.get('error')),conf) if operation=='genre_artist' else {}
        for r in rows:
            p=inline_plan(r,conf,genre,move,locks.get(r['path'],{}),operation,indexed.get(r['path']),context,bulk_changes)
            if not p:skipped+=1;continue
            prior=grouped.get(p['path'])
            if prior:
                if p['signature']!=prior['signature'] or any(k in prior['changes'] and prior['changes'][k]!=x for k,x in p['changes'].items()):
                    conflicts.add(p['path']);continue
                if set(prior.get('clear',[])) & set(p['changes']) or set(p.get('clear',[])) & set(prior['changes']):
                    conflicts.add(p['path']);continue
                prior['clear']=sorted(set(prior.get('clear',[])+p.get('clear',[])));prior['single_group']=prior.get('single_group',False) or p.get('single_group',False);prior['split_album']=prior.get('split_album',False) or p.get('split_album',False)
                prior['restore_album']=prior.get('restore_album',False) or p.get('restore_album',False);prior['restore_destination']=prior.get('restore_destination') or p.get('restore_destination','');prior['changes'].update(p['changes']);prior['remove']=sorted(set(prior['remove']+p['remove']));prior['move']|=p['move'];prior['source_ids']+=p['source_ids']
            else:grouped[p['path']]=p
        plans=[p for k,p in grouped.items() if k not in conflicts]
        skipped=len(rows)-sum(len(p['source_ids']) for p in plans)
    ident=uuid.uuid4().hex
    estimate=m.v73.estimate_backup(plans,conf) if action=='fix' else {'backup_bytes':0,'backup_mode':conf['backup_mode'],'full_backups':0,'metadata_backups':0,'no_backups':0}
    summary={'id':ident,'action':action,'selected':len(rows),'eligible':len(plans),'covered':len(rows)-skipped,'skipped':skipped,**estimate,'backup_free':shutil.disk_usage(m.DATA).free if action=='fix' else None,'moves':sum(bool(p.get('move')) for p in plans),'cleared_genres':sum('genre' in p.get('clear',[]) for p in plans),'single_groups':sum(bool(p.get('single_group')) for p in plans),'sample':plans[:3],'fast':body.get('fast') is True}
    if action=='fix' and body.get('learn_genre') is True:
        with m.db() as c:
            sources={path:json.loads(raw or '[]') for path,raw in c.execute("SELECT path,json_extract(body,'$.values.genre') FROM v7_files")}
        choices={}
        for p in plans:
            values=m.v13.learning_source(p['path'],p['signature'],sources.get(p['path'],[]));target=p['changes'].get('genre')
            if target and values and any(x.strip() for x in values) and not (len(values)==1 and values[0] in conf['genres']):
                key=m.v76.combo_key(values)
                if len(key)<=2400 and len(values)<=20 and all(len(x)<=500 for x in values):choices.setdefault(key,[]).append((p,target))
        for key,entries in choices.items():
            if len({target for p,target in entries})==1:
                for p,target in entries:p['learn_genre']=True
    return save_draft(u,summary,plans)

def save_draft(u,summary,plans):
    summary['repair_revision']=133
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
        if summary['action']=='fix' and summary.get('repair_revision')!=133:m.err(409,'Repair policy changed. Scan and select again.')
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
    action=data['summary']['action'];items=data['items'];
    if action=='fix' and data['summary'].get('repair_revision')!=133:
        with m.db() as c:c.execute("UPDATE v72_plans SET state='cancelled' WHERE id=?",(ident,))
        m.err(409,'Old repair plan cancelled. Scan and select again.')
    errors=[];retry=[];permission_streak=0;stop_reason='';done=failed=checked=moved=staged=0;last=0;conf=t.settings();start=time.monotonic()
    workers=min(3,conf['repair_workers']) if data['summary'].get('fast') and action=='fix' else 1
    if action=='fix' and data['summary'].get('backup_mode','full')!=conf['backup_mode']:
        with m.db() as c:c.execute("UPDATE v72_plans SET state='cancelled',body='{}' WHERE id=?",(ident,))
        m.err(409,'Backup policy changed. Preview again.')
    def progress(force=False):
        nonlocal last
        if force or time.monotonic()-last>=0.8:
            elapsed=max(.01,time.monotonic()-start);rate=checked/elapsed
            job.update(progress={'done':checked,'total':len(items),'succeeded':done,'failed':failed,'moved':moved,'staged':staged,'elapsed':round(elapsed,1),'rate':round(rate,2),'eta':round((len(items)-checked)/rate) if rate else None,'workers':workers},errors=errors[:30])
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
                result=t.repair(p,job['actor'])
                if (result or {}).get('sync_pending'):p['_sync_pending']=True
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
                    if e is None:
                        done+=1
                        if p.pop('_sync_pending',False):staged+=1
                        else:moved+=bool(p.get('move')) if action=='fix' else 0
                        permission_streak=0;continue
                    failed+=1;retry.append(p);permission_streak=permission_streak+1 if fileops.permission_error(e) else 0
                    reason=str(getattr(e,'detail',e))[:250]
                    if len(errors)<30:errors.append({'path':p.get('path',''),'error':reason})
                    if action=='fix' and permission_streak>=3:stop_reason='Stopped after 3 consecutive filesystem permission errors. Remaining files were not attempted.'
                    if action=='fix' and ('Insufficient space' in reason or any(x in reason for x in ('Cannot verify Lidarr queue;','Read-only mode'))):stop_reason=reason
                progress()
                if stop_reason:break
    finally:
        with m.v76.PAUSE_CONDITION:m.v76.PAUSED.discard(job['id'])
        progress(True)
        with m.db() as c:
            c.execute("UPDATE v72_plans SET state='done',body=? WHERE id=?",(json.dumps({'summary':data['summary'],'retry':retry+items[checked:] if action=='fix' and (not has_rule or rule_applied) else []}),ident))
        if action=='fix' and (done or rule_applied):t.put('v7_runtime','quick-refresh',{'pending':True,'updated':m.now(),'artists':sorted({Path(p['path']).parts[0] for p in items if p.get('path')})})
    return {'status':'cancelled' if t.SCAN_CANCEL.is_set() else 'partial' if done and (failed or checked<len(items)) else 'failed' if failed or checked<len(items) else 'complete','progress':job['progress'],'errors':errors,'finished':m.now(),'genre_rule_applied':rule_applied,'message':stop_reason,'retry_available':action=='fix' and bool(retry or checked<len(items)) and (not has_rule or rule_applied)}

def change_probe(root):
    """Stat-only inventory. No tags, artwork, duplicate detection or file writes."""
    with m.db() as c:
        indexed={r[0]:[r[1],r[2]] for r in c.execute("SELECT path,json_extract(body,'$.signature[0]'),json_extract(body,'$.signature[1]') FROM v7_files")}
    seen=set();changed=0;errors=0;changed_artists=set()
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
                if t.signature(p)!=indexed.get(rel):changed+=1;changed_artists.add(Path(rel).parts[0])
            except OSError:errors+=1
    missing_paths=set(indexed)-seen;missing=len(missing_paths)
    changed_artists.update(Path(x).parts[0] for x in missing_paths)
    return {'changed':changed,'missing':missing,'errors':errors,'checked':m.now(),'seen':len(seen),'artists':sorted(changed_artists)}

def auto_scan_tick(last_probe):
    conf=t.settings();scan=t.state();now=m.now();root=v.music_root()
    if not root:return last_probe
    with m.db() as c:
        if c.execute("SELECT 1 FROM v7_jobs WHERE json_extract(body,'$.status')='running' OR (json_extract(body,'$.status')='queued' AND json_extract(body,'$.kind')='scan') LIMIT 1").fetchone():return last_probe
        backlog=bool(c.execute("SELECT 1 FROM v7_jobs WHERE json_extract(body,'$.status')='queued' LIMIT 1").fetchone())
    if backlog:
        if not (conf['prioritize_imports'] and conf['enabled']):return last_probe
        if conf['auto_apply'] and v.write_enabled() and m.v73.repair_allowed(conf) and now-(scan.get('finished') or 0)>=30:
            with m.db() as c:due=m.v12auto.pending_due(c)+m.v12auto.genre_due(c,conf)
            if due:
                try:t.job_enqueue('scan','automatic tagger',{'full':False,'apply':True,'new_only':True,'reason':'Deferred imports first','priority':'import','artists':sorted({Path(p).parts[0] for p in due})})
                except m.HTTPException:pass
                return last_probe
        if not (conf['watch_changes'] and time.monotonic()-last_probe>=60):return last_probe
        last_probe=time.monotonic()
        try:probe=change_probe(root)
        except OSError:return last_probe
        t.put('v7_runtime','watch',probe)
        if probe['changed'] and not probe['errors']:
            try:t.job_enqueue('scan','automatic tagger',{'full':False,'apply':conf['auto_apply'] and v.write_enabled(),'new_only':True,'reason':'New imports first','priority':'import','artists':probe.get('artists') or None})
            except m.HTTPException:pass
        return last_probe
    pending=t.obj('v7_runtime','quick-refresh',{}) or {}
    if pending.get('pending') and now-pending.get('updated',now)>=4:
        try:t.job_enqueue('scan','repair refresh',{'full':False,'apply':False,'artists':pending.get('artists')});t.put('v7_runtime','quick-refresh',{'pending':False,'updated':now})
        except m.HTTPException:pass
        return last_probe
    with m.db() as c:dirty=[p for p, in c.execute('SELECT path FROM v132_dirty')]
    if dirty and now-(scan.get('finished') or 0)>=(60 if scan.get('status') in ('failed','partial','cancelled') else 5):
        try:t.job_enqueue('scan','repair refresh',{'full':False,'apply':False,'artists':sorted({Path(p).parts[0] for p in dirty})})
        except m.HTTPException:pass
        return last_probe
    if not conf['enabled']:return last_probe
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
    with m.db() as c:
        due=m.v12auto.pending_due(c)+m.v12auto.genre_due(c,conf)
        waiting=[p for p, in c.execute('SELECT path FROM v73_pending_genre')]
    artists=None
    reason=None;full=False;apply=conf['auto_apply'] and v.write_enabled();new_only=True
    if m.v132.needs_full():reason='Upgrade index reconciliation';full=True
    elif not scan.get('finished') or not scanned.get('value'):
        reason='Initial library index';apply=False
    elif conf['full_scan_schedule'] and now-last_full>=conf['full_scan_hours']*3600:
        reason='Scheduled full scan';full=True
    elif scanned.get('value')!=stamp:
        reason='Configuration change'
        try:m.v12auto.queue_changed_genres(json.loads(scanned['value']),conf)
        except Exception:pass
    elif conf['scheduled_scan'] and elapsed>=conf['interval_minutes']*60:reason='Scheduled incremental check'
    elif conf['empty_folders'] and conf['auto_empty_folders'] and apply and elapsed>=3600:reason='Empty-folder maintenance'
    elif due and apply and m.v73.repair_allowed(conf) and elapsed>=10:
        reason='Ready deferred file repairs';artists=sorted({Path(p).parts[0] for p in due})
    elif enrichment.get('pending') and elapsed>=300:
        reason='New genre evidence';artists=sorted({Path(p).parts[0] for p in waiting})
    elif conf['watch_changes'] and time.monotonic()-last_probe>=60:
        last_probe=time.monotonic()
        try:probe=change_probe(root)
        except OSError:probe={'checked':now,'changed':0,'missing':0,'errors':1,'seen':0}
        t.put('v7_runtime','watch',probe)
        if probe['changed'] or probe['missing'] or probe['errors']:
            reason='Library files changed or inaccessible'
            if not probe['errors']:artists=sorted(set(probe.get('artists',[]))|{Path(p).parts[0] for p in due})
    if reason:
        try:
            t.job_enqueue('scan','automatic tagger',{'full':full,'apply':apply,'new_only':new_only,'reason':reason,'artists':artists})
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

@m.app.post('/api/v78/export-findings')
def export_findings(body:dict,req:Request):
    import csv,io
    m.who(req,True)
    with m.db() as c:rows=selection(body,c,t.settings())
    buf=io.StringIO()
    writer=csv.writer(buf);writer.writerow(['Path','Issue','Detail','Format','Bitrate','Current genre'])
    def safe(value):
        value=str(value or '')
        return "'"+value if value.startswith(('=','+','-','@','\t','\r')) else value
    for r in rows:
        q=r.get('quality',{});writer.writerow([safe(x) for x in (r['path'],r['kind'],r.get('detail',''),q.get('format',''),q.get('bitrate',''),r.get('tags',{}).get('genre',''))])
    return {'csv':buf.getvalue(),'count':len(rows)}

@m.app.post('/api/v78/page-ids')
def page_ids(body:dict,req:Request):
    m.who(req,True);groups=body.get('groups',[])
    if not isinstance(groups,list) or len(groups)>40 or not all(isinstance(x,str) and len(x)<=1900 for x in groups):m.err(400,'Invalid page groups.')
    out=set();by_group={};artist=body.get('artist','')
    with m.db() as c:
        for group in groups:
            a=artist or group;b=group if artist else ''
            rows=selection({'kind':body.get('kind',''),'q':body.get('q',''),'artist':a,'album':b,'all':True},c,t.settings())
            by_group[group]=[x['id'] for x in rows]
            out.update(by_group[group])
            if len(out)>10000:m.err(409,'Page exceeds selection limit. Use Select all matching instead.')
    return {'ids':sorted(out),'groups':by_group}

@m.app.get('/api/v78/moved-files')
def moved_files(req:Request,artist:str=''):
    """Read-only move ledger. Old and new paths remain visible after index refresh."""
    m.who(req,True)
    with m.db() as c:
        rows=[json.loads(raw) for raw, in c.execute("SELECT body FROM v7_repairs WHERE json_extract(body,'$.status')='complete' AND json_extract(body,'$.move')=1 ORDER BY rowid DESC")]
    rows=[r for r in rows if not artist or Path(r['path']).parts[0]==artist]
    counts={}
    for row in rows:
        a=Path(row['path']).parts[0];counts[a]=counts.get(a,0)+1
    return {'total':len(rows),'artists':counts,'rows':[{'path':r['path'],'destination':r['destination'],'status':r.get('lidarr_path_review','not checked')} for r in rows[:100]]}

@m.app.post('/api/v78/check-lidarr-moves')
def check_lidarr_moves(body:dict,req:Request):
    """Verify exact artist-folder trackfile paths; never modify Lidarr's monitoring."""
    m.who(req,True);artist=body.get('artist')
    if not isinstance(artist,str) or not artist or '/' in artist or len(artist)>512:m.err(400,'Choose one artist folder.')
    info=moved_files(req,artist);cfg=m.config()
    if not cfg:m.err(409,'Configure Lidarr first.')
    catalog=m.lid(cfg,'artist')
    if not isinstance(catalog,list):m.err(502,'Lidarr artist list unavailable.')
    matches=[a for a in catalog if isinstance(a,dict) and a.get('id') and str(a.get('path','')).replace('\\','/').rstrip('/').rsplit('/',1)[-1]==artist]
    if len(matches)!=1:return {'artist':artist,'status':'unverified','message':'No unique exact artist folder in Lidarr; no changes made.'}
    a=matches[0];root=str(a['path']).replace('\\','/').rstrip('/')
    files=m.lid(cfg,'trackfile',params={'artistId':a['id']})
    if not isinstance(files,list):return {'artist':artist,'status':'unverified','message':'Lidarr track file list unavailable.'}
    paths={str(f.get('path','')).replace('\\','/') for f in files if isinstance(f,dict) and f.get('path')}
    paths.update(root+'/'+str(f['relativePath']).replace('\\','/').lstrip('/') for f in files if isinstance(f,dict) and f.get('relativePath'))
    counts={'recognized':0,'old_path':0,'unmatched':0}
    with m.db() as c:
        for rid,raw in c.execute("SELECT id,body FROM v7_repairs WHERE json_extract(body,'$.status')='complete' AND json_extract(body,'$.move')=1").fetchall():
            r=json.loads(raw)
            if Path(r['path']).parts[0]!=artist:continue
            old=root+'/'+r['path'].split('/',1)[1];new=root+'/'+r['destination'].split('/',1)[1]
            status='recognized' if new in paths else 'old_path' if old in paths else 'unmatched'
            counts[status]+=1;r['lidarr_path_review']=status;c.execute('UPDATE v7_repairs SET body=? WHERE id=?',(json.dumps(r),rid))
    return {'artist':artist,'status':'checked',**counts,'message':'Read-only check. Old-path or unmatched files need Lidarr review; monitoring and search settings were not changed.'}
