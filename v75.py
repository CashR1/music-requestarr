"""ACL diagnostics, exact issue-group previews and safe failed-job retries."""
import json, os, shutil, stat, tempfile, uuid, errno
from collections import Counter
from pathlib import Path
from fastapi import Request
from fastapi.responses import Response, FileResponse
from urllib.parse import quote
import app as m
import v6 as v
import v7 as t
import v72
import fileops

GENRE_KINDS={'incorrect genres','missing genres','inconsistent genres'}

def genre_values(raw):
    try:return sorted(json.loads(raw or '[]'))
    except (TypeError,ValueError):return []

def genre_label(values):
    return ' + '.join(x or '(empty)' for x in values) or '(no genre)'

def group_preview_row(row, raw, summary, conf):
    kind=row['kind'];path=row['path'];tags=row.get('tags',{});suggested=row.get('suggested',{})
    summary['kinds'][kind]+=1
    if kind in GENRE_KINDS:
        values=tuple(genre_values(raw))
        g=summary['genres'].setdefault(values,{'paths':set(),'suggestions':Counter()})
        if path not in g['paths']:
            g['paths'].add(path)
            if suggested.get('genre'):g['suggestions'][suggested['genre']]+=1
    elif kind=='missed singles':
        summary['singles'][row.get('single_reason','Review single candidate')]+=1
    elif kind in ('metadata','split albums'):
        for k,val in suggested.items():
            if k!='genre':summary['metadata'][(k,tags.get(k,'') or '(missing)',val)]+=1
        for k in row.get('remove',[]):summary['extra'][k]+=1
        for k in row.get('missing_fields',[]):summary['missing'][k]+=1
    elif kind=='low quality':
        q=row.get('quality') or {};summary['quality'][(q.get('format','Unknown'),q.get('bitrate',0))]+=1
    elif kind in ('duplicates','corrupted audio','missing artwork'):
        summary['manual'][kind]+=1

@m.app.get('/api/v75/group-detail')
def group_detail(req:Request,kind:str='',q:str='',artist:str='',album:str=''):
    m.who(req,True)
    if not artist or kind and kind not in v72.KINDS:m.err(400,'Select a valid group.')
    conf=t.settings();clause,args=v72.filter_sql(kind,q,conf);extra,more=m.v73.scope_sql({'artist':artist,'album':album})
    summary={'kinds':Counter(),'genres':{},'singles':Counter(),'metadata':Counter(),'extra':Counter(),'missing':Counter(),'quality':Counter(),'manual':Counter()}
    paths=set();samples=[]
    with m.db() as c:
        # Pull exact genre values from the index rather than first-value tags.
        query="SELECT body,(SELECT json_extract(f.body,'$.values.genre') FROM v7_files f WHERE f.path=json_extract(v7_issues.body,'$.path')) FROM v7_issues"+clause+extra
        for raw,vals in c.execute(query,(*args,*more)):
            row=json.loads(raw);paths.add(row['path']);group_preview_row(row,vals,summary,conf)
            if len(samples)<8:samples.append({'path':row['path'],'kind':row['kind'],'detail':row.get('detail','')})
    genres=[{'values':list(k),'label':genre_label(k),'tracks':len(d['paths']),'suggested':d['suggestions'].most_common(1)[0][0] if len(d['suggestions'])==1 else ''} for k,d in summary['genres'].items()]
    genres.sort(key=lambda x:(-x['tracks'],x['label'].casefold()))
    return {'songs':len(paths),'issues':sum(summary['kinds'].values()),'kinds':dict(summary['kinds']),
            'genres':genres[:100],'genre_total':len(genres),'singles':dict(summary['singles']),
            'metadata':[{'field':k,'before':b,'after':a,'tracks':n} for (k,b,a),n in summary['metadata'].most_common(40)],
            'extra':dict(summary['extra'].most_common(40)),'missing':dict(summary['missing']),
            'quality':[{'format':f,'bitrate':b,'tracks':n} for (f,b),n in summary['quality'].most_common(30)],
            'manual':dict(summary['manual']),'samples':samples}

@m.app.post('/api/v75/write-test')
def write_test(body:dict,req:Request):
    m.who(req,True)
    if not v.write_enabled():m.err(409,'Enable library writes before running this test.')
    if not t.WORK_LOCK.acquire(False):m.err(409,'Wait for maintenance to finish.')
    temp_paths=[];steps=[];sample=body.get('path','')
    try:
        if not sample:
            with m.db() as c:
                # A previously failed repair is the most informative sample.
                for raw, in c.execute("SELECT body FROM v7_jobs ORDER BY rowid DESC LIMIT 50"):
                    errors=json.loads(raw).get('errors') or []
                    sample=next((x.get('path') for x in errors if x.get('path') and any(term in x.get('error','').lower() for term in ('permission','operation not permitted'))),'')
                    if sample:break
                if not sample:
                    r=c.execute("SELECT path FROM v7_files WHERE json_extract(body,'$.error') IS NULL LIMIT 1").fetchone()
                    sample=r[0] if r else ''
        if not sample:m.err(409,'Scan the library or enter a relative audio file path.')
        source=t.safe_file(sample);st=source.stat();out={'path':sample,'uid':os.getuid(),'gid':os.getgid(),'source_mode':oct(stat.S_IMODE(st.st_mode)&0o777),'source_write_access':os.access(source,os.W_OK),'steps':steps}
        stage='Read source'
        try:
            with source.open('rb') as f:f.read(1)
            steps.append({'step':stage,'status':'passed'})
            stage='Create and write temporary file'
            ident=uuid.uuid4().hex;first=source.parent/('.mr7-test-'+ident+'.tmp');second=source.parent/('.mr7-test-'+ident+'-dest.tmp')
            for p in (first,second):
                fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,'O_NOFOLLOW',0),0o600);temp_paths.append(p)
                with os.fdopen(fd,'wb') as f:f.write(b'permission test')
            steps.append({'step':stage,'status':'passed'})
            stage='Copy permissions (chmod)'
            try:os.chmod(first,stat.S_IMODE(st.st_mode)&0o777,follow_symlinks=False);steps.append({'step':stage,'status':'passed'})
            except OSError as e:
                if e.errno not in fileops.ACL_DENIED:raise
                steps.append({'step':stage,'status':'ACL restricted','detail':'Expected on some TrueNAS datasets. Repairs retain the new file ACL if chmod is denied.'})
            stage='Replace temporary destination'
            os.replace(first,second)
            steps.append({'step':stage,'status':'passed'})
            stage='Remove temporary destination';second.unlink()
            steps.append({'step':stage,'status':'passed'})
            out['status']='passed'
        except OSError as e:
            steps.append({'step':stage,'status':'failed','detail':str(e)[:250]});out['status']='failed'
        return out
    finally:
        for p in temp_paths:
            try:p.unlink(missing_ok=True)
            except OSError:pass
        t.WORK_LOCK.release()

@m.app.post('/api/v75/retry-preview')
def retry_preview(body:dict,req:Request):
    u=m.who(req,True);ident=body.get('id')
    if not isinstance(ident,str):m.err(400,'Select a job.')
    if not v.write_enabled():m.err(409,'Music library writes are disabled.')
    conf=t.settings()
    with m.db() as c:
        row=c.execute('SELECT body FROM v7_jobs WHERE id=?',(ident,)).fetchone()
        if not row:m.err(404,'Job not found.')
        job=json.loads(row[0])
        if job['kind']!='bulk fix' or not job.get('retry_available') or job['status'] not in ('failed','partial','cancelled'):m.err(409,'This job has no saved retry selection. Open Library Fixes and select the affected files again.')
        r=c.execute("SELECT body FROM v72_plans WHERE id=? AND state='done'",(job['body']['plan'],)).fetchone()
        if not r:m.err(409,'Retry selection expired. Open Library Fixes again.')
        data=json.loads(r[0]);items=data.get('retry',[]);plans=[]
        if data.get('summary',{}).get('repair_revision')!=78:m.err(409,'Old repair policy. Scan and select the files again.')
        for p in items:
            try:
                if t.signature(t.safe_file(p['path']))!=p['signature']:continue
                if not all(v72.still_active(c,x,p['signature'],conf) for x in p['source_ids']):continue
                t.validate_changes(p['changes'],p.get('editor') is True)
                if p.get('move') and not t.singleton(t.safe_file(p['path'])):continue
                plans.append(p)
            except Exception:continue
    summary={'id':uuid.uuid4().hex,'action':'fix','selected':len(items),'eligible':len(plans),'covered':len(plans),'skipped':len(items)-len(plans),'moves':sum(bool(p.get('move')) for p in plans),'sample':plans[:3],'fast':True,**m.v73.estimate_backup(plans,conf),'backup_free':shutil.disk_usage(m.DATA).free}
    return v72.save_draft(u,summary,plans)

def quote_path(path):return quote(path,safe='')

@m.app.get('/api/v75/group-art')
def group_art(req:Request,path:str=''):
    m.who(req,True)
    if not path:m.err(404,'Artwork unavailable.')
    folder=t.folder_path(path);parts=Path(path).parts
    try:
        names={'artist','folder','poster','artist-photo','artist_photo','artistphoto'} if len(parts)==1 else {'cover','folder','front','album','artwork'}
        for p in sorted(folder.iterdir(),key=lambda p:p.stem.casefold() not in ('artist','cover'))[:500]:
            if p.is_file() and not p.is_symlink() and p.stem.casefold() in names and p.suffix.lower() in t.IMG_EXT and p.stat().st_size<=m.art7.MAX:
                data=m.art7.clean_image(p.read_bytes())
                if data:return Response(data,media_type='image/jpeg',headers={'Cache-Control':'private,max-age=3600'})
        if len(parts)==1:
            catalog=t.obj('v7_runtime','genre-catalog',{}) or {}
            mid=m.valid_mid(catalog.get('artists',{}).get(parts[0].casefold(),{}).get('mid'))
            if mid and m.art7.image_path(mid).is_file():return FileResponse(m.art7.image_path(mid),media_type='image/jpeg',headers={'Cache-Control':'private,max-age=3600'})
    except OSError:pass
    m.err(404,'No verified folder artwork.')


@m.app.get('/api/v75/live')
def live(req:Request):
    m.who(req,True)
    conf=t.settings()
    with m.db() as c:
        rows=c.execute("SELECT body FROM v7_jobs ORDER BY rowid DESC LIMIT 12").fetchall()
    jobs=[]
    for r in rows:
        d=json.loads(r[0]);jobs.append({k:d[k] for k in ('id','kind','actor','status','created','progress','message') if k in d})
    return {'scan':t.state(),'repair':t.obj('v7_runtime','active-repair',{}) or {},'jobs':jobs,'active_repairs':m.v76.active_repairs(),'enabled':conf['enabled'],'auto_apply':conf['auto_apply'],'watch':conf['watch_changes'],'rescan_pending':bool((t.obj('v7_runtime','rescan_pending',{}) or {}).get('pending'))}
