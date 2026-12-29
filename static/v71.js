// V0.7.1 operational views. All writes go through administrator-only API routes.
function v71Duration(n){if(!Number.isFinite(n))return 'Estimating';n=Math.max(0,Math.round(n));return n>=3600?Math.floor(n/3600)+'h '+Math.floor(n%3600/60)+'m':Math.floor(n/60)+'m '+n%60+'s'}
const v70Progress=v7Progress;
v7Progress=function(s){
  const running=s.status==='running',total=s.phase_total,done=s.phase_done||0,pct=Number.isFinite(total)&&total>0?Math.min(100,Math.round(done/total*100)):null;
  const eta=running&&s.phase==='Reading metadata'&&s.rate>0&&Number.isFinite(total)?(total-done)/s.rate:null;
  return v6Panel('Library scan',E('div',{class:'v6-service-top'},v6Flag(s.status||'never'),text('strong',s.phase||'Ready')),
    running?E('div',{class:'v71-scan-progress'},E('div',{class:'v6-line'},text('strong',pct===null?'Working…':pct+'%'),text('span',total!=null?done.toLocaleString()+' / '+total.toLocaleString():'Discovering or saving','meta')),E('progress',pct===null?{'aria-label':'Scan progress'}:{value:pct,max:100,'aria-label':'Scan progress'}),text('p','Progress for the current phase; full scan time varies.','meta')):null,
    E('div',{class:'v6-metrics'},v6Stat('Files checked',s.files??0,s.total!=null?s.total+' discovered':''),v6Stat('Elapsed',v71Duration(s.elapsed)),v6Stat('Remaining (metadata phase)',eta==null?'—':v71Duration(eta)),v6Stat('Folders',s.folders||0),v6Stat('Issues',s.issues||0),v6Stat('Files repaired',s.repaired||0),v6Stat('Skipped / errors',s.error_count||s.skipped||0),v6Stat('Retained previous entries',s.retained||0)),
    text('p',s.current||('Last finished: '+v6Time(s.finished)),'v7-path'),running?btn('Cancel scan',e=>busy(e.currentTarget,async()=>{const jobs=await api('/v7/jobs');const j=jobs.find(x=>x.kind==='scan'&&x.status==='running');if(!j){toast('No cancellable scan job.');return}await api('/v7/jobs/cancel',{id:j.id});toast('Cancellation requested; waiting for a safe stop.')})):null,
    s.message?msg(s.message,s.status==='failed'):null,s.last_deferred?msg('Deferred: '+s.last_deferred):null,
    s.watch?.checked?text('p','File watcher last checked '+v6Time(s.watch.checked)+' · '+s.watch.changed+' changed / '+s.watch.missing+' missing paths','meta'):null,
    s.errors?.length?E('details',{open:s.status==='failed'},text('summary','Skipped paths ('+s.error_count+')'),...s.errors.map(x=>E('div',{class:'v71-log'},text('strong',x.path,'v7-path'),text('p',x.reason,'meta')))):null,
    !s.mounted?msg('Mount your music dataset at /music.'):null,!s.write_enabled?msg('Read-only mode: scans and previews work without writing.'):null,s.rescan_pending?msg('Navidrome refresh pending.'):null,
    E('div',{class:'actions'},btn('Check permissions',v71Diagnostics),btn('Tagger Activity',()=>show('tagactivity'))));
};
async function v71Diagnostics(){
  const body=E('div',{},skeleton());v5Dialog('Library & configuration diagnostics',body);
  try{const d=await api('/v71/diagnostics'),l=d.library;
    clear(body,v6Panel('Music dataset',E('div',{class:'v6-metrics'},v6Stat('Container UID / GID',l.uid+' / '+l.gid),v6Stat('Directory owner',l.owner==null?'Unknown':l.owner+' / '+l.group),v6Stat('Mode',l.mode||'Unknown'),v6Stat('Scan access',l.can_scan?'Ready':'Blocked'),v6Stat('Edit access',l.can_write?'Ready':'Disabled / blocked')),
    text('p',l.path,'v7-path'),l.error?msg(l.error,true):null,msg(l.guidance),text('p','Checks are read-only. The root check does not guarantee every descendant is accessible.','help')),
    v6Panel('Soularr data',text('p',d.soularr.path,'v7-path'),v6Flag(d.soularr.attempts_readable?'Attempt records readable':'Attempt records unavailable'),text('p',d.soularr.attempt_records+' attempt records · '+d.soularr.failed_imports+' failed imports','meta'),!d.soularr.attempts_readable?msg('Mount your Soularr data read-only at /soularr-data for verified Wanted automation.'):null),
    v6Panel('Data volume',v6Flag(d.storage.data_writable?'Writable':'Not writable')));
  }catch(e){clear(body,msg(e.message,true))}
}
function v71RepairCard(x,refresh){
  return E('article',{class:'v71-log'},E('div',{class:'v7-issue-top'},v6Flag(x.status),text('small',x.actor+' · '+v6Time(x.ts),'meta')),text('strong',x.path,'v7-path'),x.destination&&x.destination!==x.path?text('p','Moved to '+x.destination,'v7-path'):null,x.changes?v6Table(['Tag','Before','After'],Object.entries(x.changes).map(([k,val])=>[k,x.current_values?.[k]?.join(' + ')||x.current?.[k]||'—',val])):null,x.remove?.length?text('p','Removed: '+x.remove.join(', '),'meta'):null,x.error?msg(x.error,true):null,x.backup_mode==='none'?text('p','No backup · undo unavailable','meta'):x.backup_mode?text('p',x.backup_mode+' backup · '+v7Size(x.backup_bytes||0),'meta'):null,x.backup&&['complete','quarantined'].includes(x.status)?v7Action('Undo repair',async()=>{if(!await v73Confirm('Undo repair',msg('Restore original tags or file from the verified backup.'),'Undo repair'))return;await api('/v7/undo',{id:x.id,confirm:true});toast('Undo queued');refresh()}):null);
}
async function v74MountTagActivity(host){
  const box=E('div',{},skeleton()),filter=E('input',{type:'search',placeholder:'Filter paths or tag changes','aria-label':'Filter tagger activity'}),kind=choice('Activity type',[['all','All activity'],['new','New files'],['changed','Changed files'],['scan','Scans'],['automatic','Automatic repairs'],['manual','Administrator repairs'],['deferred','Deferred files']],'all');
  let data=null,loading=false,offset=0,last='';
  clear(host,text('h2','Tagger Activity'),text('p','Live new-file detections, external changes, repairs and deferred work.','help'),E('div',{class:'filterbar'},kind,filter,btn('Refresh',()=>load(true)),btn('Job Queue',()=>show('jobs'))),box);
  function render(){if(!data||!host.isConnected)return;const q=filter.value.toLowerCase(),matches=x=>JSON.stringify(x).toLowerCase().includes(q),k=kind.value;
    const rows=data.repairs.filter(x=>matches(x)&&(k==='all'||k==='automatic'&&x.actor==='automatic tagger'||k==='manual'&&x.actor!=='automatic tagger'));
    clear(box,['all','new','changed','scan'].includes(k)?E('div',{},
      ...data.events.rows.filter(matches).map(x=>E('article',{class:'v71-log'},E('div',{class:'v7-issue-top'},v6Flag(x.kind),text('small',v6Time(x.ts),'meta')),x.path?text('strong',x.path,'v7-path'):null,text('p',(x.body.message||x.kind)+(x.body.actor?' · '+x.body.actor:'')),x.body.files!=null?text('p',x.body.files+' checked · '+x.body.changed+' changed · '+x.body.repaired+' repaired','meta'):null,Object.keys(x.body.changes||{}).length?E('details',{},text('summary','Metadata values'),v6Table(['Tag','Before','After'],Object.entries(x.body.changes).map(([tag,val])=>[tag,val.before.join(' + ')||'—',val.after.join(' + ')||'—']))):null)),
      !data.events.rows.length?msg('No matching activity recorded yet.'):null,E('div',{class:'actions'},btn('Newer',()=>{offset=Math.max(0,offset-60);load(true)},'',!offset),text('span',data.events.total+' events','meta'),btn('Older',()=>{offset+=60;load(true)},'',offset+60>=data.events.total))):null,
      ['all','automatic','manual'].includes(k)?E('details',{open:k!=='all'},text('summary','Recent file repairs ('+rows.length+')'),...rows.map(x=>v71RepairCard(x,()=>load(true))),!rows.length?msg('No matching edits recorded.'):null):null,
      ['all','deferred'].includes(k)?E('details',{open:k==='deferred'},text('summary','Deferred files ('+data.deferred.length+')'),...data.deferred.filter(matches).map(x=>E('div',{class:'v71-log'},text('strong',x.path,'v7-path'),text('p',x.reason,'meta'),text('p',x.attempts+' attempts · '+v6Time(x.ts),'meta'))),!data.deferred.length?msg('No deferred repairs.'):null):null);
  }
  async function load(force=false){if(loading||!host.isConnected)return;loading=true;try{const k=kind.value;const [d,events]=await Promise.all([api('/v71/tag-activity'),api('/v74/events?kind='+(['new','changed','scan','deferred'].includes(k)?k:'')+'&offset='+offset)]);if(k!==kind.value)return;const next={...d,events},sig=JSON.stringify(next);if(force||sig!==last){last=sig;data=next;render()}}catch(e){if(host.isConnected)clear(box,msg(e.message,true))}finally{loading=false}}
  filter.oninput=render;kind.onchange=()=>{offset=0;load(true)};await load(true);return load;
}
async function v71Dismissed(){
  const box=E('div',{},skeleton());v5Dialog('Dismissed issues',box);
  async function load(){try{const rows=await api('/v71/dismissed');clear(box,rows.length?v7Action('Restore all dismissed issues',async()=>{if(!confirm('Restore every dismissed issue, including those not shown here?'))return;const d=await api('/v72/restore-dismissed',{confirm:true});toast(d.restored+' issues restored');load()}):null,...rows.map(r=>E('div',{class:'v71-log'},v6Flag(r.kind),text('strong',r.path,'v7-path'),v7Action('Restore issue',async()=>{await api('/v71/dismiss',{id:r.id,restore:true});toast('Issue restored. Scan again if necessary.');load()}))),!rows.length?msg('No dismissed issues.'):null)}catch(e){clear(box,msg(e.message,true))}}await load();
}
async function v71Connections(){
  clear(main,v6Heading('Settings / Connections','Manage service addresses and API keys. Existing secrets are never displayed.'),skeleton());
  try{const d=await api('/v71/connections');if(view!=='connections')return;
    const fields={},keyFields=['lidarr_key','slskd_key','fanart_key','lastfm_key'];
    function field(k,label,type='url'){const f=E('input',{type,value:type==='password'?'':d[k]||'',autocomplete:type==='password'?'new-password':'off',placeholder:type==='password'?(d[k+'_set']?'Saved key • leave blank to retain':'Enter API key'):'http://service:port','aria-label':label});fields[k]=f;return E('label',{class:'field'},label,f)}
    const lastClear=E('input',{type:'checkbox'}),fanClear=E('input',{type:'checkbox'}),slClear=E('input',{type:'checkbox'}),status=E('div',{},skeleton()),backup=E('div',{},skeleton());
    const editor=E('textarea',{rows:9,spellcheck:false,'aria-label':'JSON connection editor',placeholder:'{ "slskd_key": "your new key" }'});
    function payload(){const out=Object.fromEntries(Object.entries(fields).map(([k,n])=>[k,n.value]));if(editor.value.trim()){let j;try{j=JSON.parse(editor.value)}catch(e){throw Error('Invalid JSON. Correct the connection editor syntax.')}if(!j||typeof j!=='object'||Array.isArray(j))throw Error('Provide a JSON object.');Object.assign(out,j)}if(lastClear.checked)out.remove_lastfm_key=true;if(fanClear.checked)out.remove_fanart_key=true;if(slClear.checked)out.remove_slskd_key=true;return out}
    async function save(){await api('/v71/connections',payload());for(const k of keyFields)fields[k].value='';editor.value='';toast('Connections saved');v71Connections()}
    async function health(force=false){try{const h=await api(force?'/v71/health/test':'/v71/health',...(force?[{}]:[]));if(view!=='connections')return;clear(status,E('div',{class:'v6-services'},...Object.entries(h.services).map(([k,x])=>E('div',{class:'v6-service'},text('strong',k),v6Flag(x.connected===true?'Online':x.connected===false?'Offline':'Not configured'),text('p',x.version?'Version '+x.version:x.note||'','meta'),text('small',v6Time(x.checked),'meta')))))}catch(e){clear(status,msg(e.message,true))}}
    async function backups(){try{const rows=await api('/v71/backups');if(view!=='connections')return;clear(backup,...rows.map(r=>E('div',{class:'v71-log'},text('strong',r.file),text('p',v7Size(r.size)+' · '+v6Time(r.ts),'meta'),E('a',{class:'button-link',href:'/api/v71/backups/'+encodeURIComponent(r.file),download:r.file},'Download private backup'))),!rows.length?msg('No database backups yet.'):null)}catch(e){clear(backup,msg(e.message,true))}}
    clear(main,v6Heading('Settings / Connections','Configure supported integrations from one place.'),E('div',{class:'actions v7-sticky-actions'},v7Action('Save connections',save),btn('Service configuration',()=>show('settings')),btn('Check permissions',v71Diagnostics)),
      E('div',{class:'v7-config-grid'},
      v6Panel('Lidarr',field('lidarr_url','Lidarr URL'),field('lidarr_key','Lidarr API key','password'),text('p','Lidarr → Settings → General. Profiles and library root remain in Service configuration.','help')),
      v6Panel('Soularr',field('soularr_url','Soularr Web UI URL'),text('p','No API key is used by the supported Web UI diagnostics endpoint. Mount Soularr data read-only for attempt evidence.','help')),
      v6Panel('slskd',field('slskd_url','slskd URL'),field('slskd_key','slskd API key','password'),E('label',{class:'v7-switch'},text('span','Remove saved slskd key'),slClear),text('p','Use a read-only key for transfer diagnostics.','help')),
      v6Panel('Navidrome',text('p',d.navidrome_url||'Not configured','v7-path'),text('p','Uses each user’s verified Navidrome sign-in. Change the server URL and verify your admin login in Service configuration.','help'),btn('Open service configuration',()=>show('settings'))),
      v6Panel('Artwork providers',field('fanart_key','Fanart.tv API key','password'),E('label',{class:'v7-switch'},text('span','Remove / disable Fanart.tv key'),fanClear),text('p','Key source: '+d.fanart_source+'. MusicBrainz, ListenBrainz and Cover Art Archive public lookups need no key.','help'))),
      v6Panel('Genre providers',field('lastfm_key','Last.fm API key','password'),E('label',{class:'v7-switch'},text('span','Remove / disable Last.fm key'),lastClear),text('p','Optional exact artist genre lookups. Only the artist MusicBrainz ID and API key are sent to Last.fm.','help')),v6Panel('Connection editor',text('p','Optional JSON editor for supported fields: lidarr_url, lidarr_key, soularr_url, slskd_url, slskd_key, fanart_key, lastfm_key. Values override the form above for this save. Blank keys keep the saved secret. Existing credentials are never loaded into the editor.','help'),editor,v7Action('Save editor',save)),
      v6Panel('Service health',btn('Test connections',e=>busy(e.currentTarget,()=>health(true))),status),
      v6Panel('Backups and restore',text('p','Full database backups contain API credentials and private account data. Keep them private. Restore the database offline with the container stopped; see UPGRADE.md. Configuration JSON import is available in Automatic Tagger.','help'),E('div',{class:'actions'},v7Action('Create database backup',async()=>{await api('/v5/backup',{});toast('Backup created');backups()}),E('a',{class:'button-link',href:'/api/v7/config-export',download:'requestarr-settings.json'},'Export non-secret rules'),btn('Restore rule settings',()=>show('tagger'))),backup));
    await Promise.all([health(),backups()]);
  }catch(e){if(view==='connections')clear(main,msg(e.message,true))}
}
v7Map.connections=v71Connections;
const v71Settings=settingsPage;
settingsPage=async function(){await v71Settings();if(view==='settings')main.prepend(v6Panel('Connection editor',text('p','Manage API keys, service tests and private backups in one place.','help'),btn('Open Connections',()=>show('connections'),'primary')))}
function v71Stage(service,state,detail){return E('div',{class:'v71-stage'},E('div',{class:'v71-stage-icon'},text('strong',service==='Automatic Tagger'?'♫':service==='Navidrome'?'◉':'▣')),E('div',{class:'v71-stage-body'},text('strong',service),text('p',detail||'','meta')),v6Flag(state||'Unverified'))}
const v70Stack=v6Stack;
v6Stack=async function(){
  // Maintain the existing activity charts further down the page.
  await v70Stack();if(view!=='stack')return;
  const box=E('div',{},skeleton());v74Prepend(v6Panel('Music pipeline',box,E('div',{class:'actions'},btn('Connections',()=>show('connections')),btn('Wanted management',()=>show('wanted')),btn('Tagger Activity',()=>show('tagactivity')),btn('Transfer activity',()=>show('activity')))));
  let busyLoad=false;
  async function load(){if(busyLoad)return;busyLoad=true;try{
    const [d,h,t]=await Promise.all([api('/v6/overview'),api('/v71/health'),api('/v7/status')]);if(view!=='stack')return;
    const state=k=>h.services[k]?.connected===true?'Online':h.services[k]?.connected===false?'Offline':'Unconfigured';
    const steps=[['Requestarr','Online',Object.entries(d.requests).map(([k,n])=>n+' '+k).join(' · ')||'No requests'],['Lidarr',state('Lidarr'),(d.wanted.total??'Unknown')+' wanted releases'],['Soularr',state('Soularr'),d.wanted.attempts_available?(d.wanted.counts['repeated failures']||0)+' confirmed repeated failures':'Mount Soularr data for attempt details'],['slskd',state('slskd'),(h.services.slskd?.retained??'Unknown')+' retained transfer records'],['Lidarr import',state('Lidarr'),(d.queue.total??'Unknown')+' queue entries'],['Automatic Tagger',t.status,t.files+' checked · '+t.repaired+' repaired'],['Navidrome',state('Navidrome'),t.rescan_pending?'Rescan pending':d.services.Navidrome?.scan===true?'Scanning':'HTTP availability; current library content not guaranteed']];
    clear(box,...steps.map((x,i)=>E('div',{},i?E('div',{class:'v71-arrow'},'↓'):null,v71Stage(...x))),text('p','Live service readings; global counts are not per-request transfer progress.','help'));
  }catch(e){if(view==='stack')clear(box,msg(e.message,true))}finally{busyLoad=false}}
  await load();if(view==='stack'){stopTimer();timer=setInterval(load,30000)}
};
const v71JobRow=jobRow;
jobRow=function(j,admin=false){const row=v71JobRow(j,admin);row.append(btn('Music pipeline',e=>busy(e.currentTarget,async()=>{const box=E('div',{},skeleton());v5Dialog(j.artist+' · Music pipeline',box);try{const d=await api('/v71/pipeline/'+j.id);clear(box,...d.stages.map((x,i)=>E('div',{},i?E('div',{class:'v71-arrow'},'↓'):null,v71Stage(x.service,x.state,x.detail))),text('p','Stages display verified evidence where available, not a guaranteed history of the exact download.','help'))}catch(e){clear(box,msg(e.message,true))}})));return row};
function v71BulkSelection(rows,kind,load){
  const controls=rows.map(r=>[r,E('input',{type:'checkbox','aria-label':'Select '+(r.name||r.title)})]);const dialog=v5Dialog('Review '+kind+' monitoring pauses',msg('Select up to 20 items. Existing files stay untouched. Current monitoring is saved for restoration.'),...controls.map(([r,c])=>E('label',{class:'v7-switch'},E('span',{},text('strong',r.name||r.artist+' · '+r.title),text('small',kind==='artist'?r.wanted+' wanted · '+r.failed+' failures':r.state,'meta')),c)),v7Action('Pause selected',async()=>{const ids=controls.filter(([r,c])=>c.checked).map(([r])=>r.id);if(!ids.length||ids.length>20)throw Error('Choose 1–20 items.');if(!confirm('Pause the selected '+kind+' monitoring?'))return;const d=await api('/v71/wanted/bulk',{kind,action:'pause',ids,confirm:true});dialog.close();toast(d.results.filter(r=>r.ok).length+' updated · '+d.results.filter(r=>!r.ok).length+' deferred');if(d.results.some(r=>!r.ok))v5Dialog('Monitoring results',...d.results.map(r=>msg('ID '+r.id+': '+(r.ok?'Updated':r.error),!r.ok)));load()}));
}
function v71BulkWanted(rows,load){v71BulkSelection(rows,'album',load)}
function v71BulkArtists(rows,load){v71BulkSelection(rows,'artist',load)}
async function v71WantedPreview(refresh){
  const box=E('div',{},skeleton());v5Dialog('Automatic Wanted monitoring',box);
  async function load(){try{const d=await api('/v71/wanted/preview');clear(box,E('div',{class:'v6-metrics'},v6Stat('Eligible',d.eligible),v6Stat('Review / protected',d.total-d.eligible),v6Stat('Failure threshold',d.rules.failure_limit),v6Stat('Cooldown',d.rules.cooldown_hours+'h')),msg(d.rules.auto_pause_albums?'Automatic pausing is enabled. A maximum of five verified releases are paused per cycle.':'Automatic pausing is disabled. This is a read-only preview.'),
    d.last?.note?msg(d.last.note):null,...d.rows.map(x=>E('div',{class:'v71-log'},v6Flag(x.eligible?'Eligible':'Review / deferred'),text('strong',x.artist+' · '+x.title),text('p',x.attempts+' failed attempts · '+x.reason,'meta'))),
    !d.rows.length?msg('No recorded repeated failures or import failures.'):null,btn('Automation rules',()=>{document.querySelector('dialog[open]')?.close();show('rules')}),btn('Run verified pauses now',e=>busy(e.currentTarget,async()=>{if(!confirm('Pause eligible releases using the current rules? Protected items are skipped.'))return;const r=await api('/v71/wanted/run',{confirm:true});toast(r.note||r.results.filter(x=>x.ok).length+' paused');await load();refresh()}),'primary',!d.rules.auto_pause_albums||!d.eligible))}catch(e){clear(box,msg(e.message,true))}}await load();
}
