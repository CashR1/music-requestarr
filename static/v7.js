// V0.7: native metadata engine, unified repair workspace and artwork controller.
const v7Admin=[['stack','Music Stack','▣'],['wanted','Wanted management','☷'],['tagger','Automatic Tagger','♫'],['fixes','Library Fixes','!'],['dashboard','Library dashboard','▥'],['rules','Automation rules','⚙'],['activity','System Activity','↗'],['admin','Administration','♙'],['settings','Settings','⚙'],['connections','Connections','⌁']];
const v74Sections={stack:[['stack','Overview'],['health','Library health'],['artwork','Artwork Manager'],['files','File Explorer'],['metadata','Metadata Editor']],activity:[['activity','Acquisition activity'],['jobs','Job Queue'],['logs','System logs']]};
function v74Parent(id){return Object.keys(v74Sections).find(k=>v74Sections[k].some(([x])=>x===id))||id}
function v74SectionTabs(id){const parent=v74Parent(id),tabs=v74Sections[parent];if(!tabs||!boot.user?.admin)return null;return E('nav',{class:'v74-tabs','aria-label':parent==='stack'?'Music Stack sections':parent==='fixes'?'Library Fixes sections':'System Activity sections'},...tabs.map(([k,label])=>E('button',{type:'button',class:k===id?'active primary':'','aria-current':k===id?'page':null,onclick:()=>show(k)},label)))}
function v74Prepend(node){const tabs=main.querySelector(':scope > .v74-tabs');if(tabs)tabs.after(node);else main.prepend(node)}
const v7Map={tagger:v7Tagger,fixes:v7Fixes,files:v7Files,artwork:v7Artwork,jobs:v7Jobs,metadata:v76MetadataEditor};
const v7OldShow=show;
let v74JumpActivity=false;
show=function(id){
  if(id==='issues'||id==='singles')id='fixes';
  if(!boot.user?.admin&&(v7Admin.some(a=>a[0]===v74Parent(id))||id==='tagactivity'))id='discover';
  if(id==='tagactivity'){if(view==='tagger'&&document.getElementById('tagger-activity')){document.getElementById('tagger-activity').scrollIntoView({block:'start'});return}v74JumpActivity=true;id='tagger'}else v74JumpActivity=false;
  if(v7Map[id]){stopTimer();view=id;renderNav();window.scrollTo(0,0);v7Map[id]();return}
  v7OldShow(id);
};
function v7Group(label,items){
  const key='mr-nav-'+(boot.user?.name||'')+'-'+label;
  const open=localGet(key,true)||items.some(x=>x[0]===v74Parent(view));
  const group=E('div',{class:'v7-navgroup'},...items.map(x=>v6NavRow(...x)));group.hidden=!open;
  const b=btn(label+' '+(open?'⌄':'›'),()=>{group.hidden=!group.hidden;localSet(key,!group.hidden);b.setAttribute('aria-expanded',String(!group.hidden));b.textContent=label+' '+(!group.hidden?'⌄':'›')},'v7-group-title');b.setAttribute('aria-expanded',String(open));
  nav.append(b,group);
}
renderNav=function(){
  clear(nav);document.body.classList.toggle('v6-signed-in',!!boot.user);account.textContent=boot.user?.name||'';navToggle.hidden=!boot.user;nav.classList.remove('v5-open');navToggle.setAttribute('aria-expanded','false');
  const compact=!!boot.user&&localGet('mr-sidebar-compact',false);document.body.classList.toggle('v7-compact',compact);
  if(!boot.user)return;
  nav.append(v6NavRow('search','Search music','⌕',globalSearch),btn(compact?'Expand sidebar':'Collapse sidebar',()=>{localSet('mr-sidebar-compact',!compact);renderNav()},'v7-collapse'));
  v7Group('Library',v6NavItems.filter(a=>['discover','atlas','mymusic'].includes(a[0])));
  v7Group('Community',v6NavItems.filter(a=>['requests','community','inbox','profile'].includes(a[0])));
  if(boot.user.admin)v7Group('Administration',v7Admin);
  nav.append(E('div',{class:'v6-account'},text('strong',boot.user.name),text('small',boot.user.admin?'Administrator':'Listener'),v6NavRow('logout','Sign out','↪',async()=>{try{await api('/logout',{});view='discover';await refresh()}catch(e){toast(e.message)}})));
  for(const el of nav.querySelectorAll('.v6-navrow'))el.title=el.textContent;
  api('/v5/notifications').then(d=>{if(d.unread){const b=[...nav.querySelectorAll('.v6-navrow')].find(n=>n.textContent.includes('Inbox'));if(b)b.append(text('span',d.unread,'v6-unread'))}}).catch(()=>{});
};
const v7ArtApply=applyArtwork;
applyArtwork=function(im,credit,d){
  if(d.managed_image){offerArtwork(im,credit,d.managed_image,E('span',{class:'photo-credit'},d.managed_url?link(d.managed_source,d.managed_url):d.managed_source,d.managed_credit?' · '+d.managed_credit:'',d.managed_license?' · '+d.managed_license:''),-1);return}
  v7ArtApply(im,credit,d);
};
const v7OldCover=coverFor;
coverFor=function(a){const box=v7OldCover(a);if(a.managed_image&&v5Prefs.images!=='abstract'){const im=box.querySelector('img'),credit=box.querySelector('.v5-credit');if(im&&credit){const prev=box.v5Load;box.v5Load=()=>{applyArtwork(im,credit,a);prev?.()};if(!v5Observer)setTimeout(box.v5Load,0)}}return box};
globalSearch=function(){
  if(!boot.user||document.querySelector('dialog[open]'))return;
  const field=E('input',{type:'search',placeholder:'Artist, album or song…','aria-label':'Global artist search',maxlength:100}),mode=choice('Search type',[['artist','Artist / MusicBrainz ID'],['album','Album or EP'],['track','Track / song']],'artist'),box=E('div',{},msg('Search artists, albums and tracks.'));
  let serial=0,delay;const dlg=v5Dialog('Search music',E('div',{class:'v7-search'},mode,field),box);
  async function load(){const q=field.value.trim(),id=++serial;if(q.length<2){clear(box,msg('Enter at least two characters.'));return}clear(box,skeleton());try{const d=await api('/v7/search?q='+encodeURIComponent(q)+'&mode='+mode.value);if(!dlg.open||id!==serial)return;clear(box,...d.artists.map(a=>E('div',{class:'release-row'},E('div',{},text('strong',a.name),text('p',a.description||a.genres?.join(' · ')||'','meta')),btn('Open',()=>{dlg.close();artistPage(a.mbid)}))),...d.matches.map(a=>E('div',{class:'release-row'},E('div',{},text('strong',a.title),text('p',a.artist+(a.disambiguation?' · '+a.disambiguation:''),'meta')),btn('View artist',()=>{dlg.close();artistPage(a.mbid)}))),!d.artists.length&&!d.matches.length?msg('No matching results.'):null)}catch(e){if(id===serial)clear(box,msg(e.message,true))}}
  field.oninput=()=>{clearTimeout(delay);delay=setTimeout(load,450)};mode.onchange=load;field.onkeydown=e=>{if(e.key==='Enter')load()};field.focus();
};
const v7OldProfile=profilePage;
profilePage=async function(){await v7OldProfile();if(view!=='profile')return;const panel=v6Panel('Notification preferences',skeleton());main.append(panel);try{const d=await api('/v7/notification-preferences');if(view!=='profile')return;const inputs=Object.entries({requests:'Request availability and import updates',releases:'New releases from followed artists',community:'Community notices'}).map(([k,label])=>[k,E('input',{type:'checkbox',checked:d[k]}),label]);clear(panel,text('h2','Notification preferences'),...inputs.map(([k,n,l])=>E('label',{class:'v7-switch'},E('span',{},l),n)),btn('Save notifications',e=>busy(e.currentTarget,async()=>{await api('/v7/notification-preferences',Object.fromEntries(inputs.map(([k,n])=>[k,n.checked])));toast('Notification preferences saved')}),'primary'),text('p','You can leave the leaderboard, competitions, and public showcase independently. Your detailed listening history stays private.','help'))}catch(e){clear(panel,msg(e.message,true))}};
function v7Size(n){if(!Number.isFinite(n))return 'Unknown';const u=['B','KiB','MiB','GiB','TiB'];let i=0;while(n>=1024&&i<u.length-1){n/=1024;i++}return n.toFixed(i?1:0)+' '+u[i]}
const v7Kinds=[['missed singles','Missed singles'],['incorrect genres','Incorrect genres'],['missing genres','Missing genres'],['inconsistent genres','Inconsistent album genres'],['duplicates','Duplicates'],['metadata','Metadata'],['split albums','Split albums'],['low quality','Low quality'],['corrupted audio','Corrupted audio'],['missing artwork','Missing artwork']];
const v7Labels={enabled:['Enable automatic tagger','Enable automatic new-file detection and scheduled scans.'],auto_apply:['Apply safe metadata rules automatically','Requires write-enabled mount. Preview scans never edit files.'],watch_changes:['Watch new and changed files','Check file signatures about every minute and scan only when audio files change.'],scheduled_scan:['Scheduled scan','Optional periodic incremental verification, not a full scan.'],artist:['Normalize artist','Use the top-level artist folder.'],albumartist:['Normalize album artist','Match the artist folder.'],extra_fields:['Remove extra artist fields','Remove detected artist-list and sort fields.'],remove_mbid:['Remove MusicBrainz artist IDs','Preserve release, recording, work and other non-artist IDs.'],genre:['Normalize genres','Use your approved genres and mapping rules.'],album_genre_consistency:['Review inconsistent album genres','Suggest the dominant approved genre for outliers, without silently overwriting them.'],genre_from_artist:['Use exact artist metadata for unresolved genres','Requires unambiguous artist identity and agreeing recognized genres.'],title_cleanup:['Trim track titles','Remove surrounding whitespace only.'],singles:['Detect missed singles','Detect wrong Singles album tags, split album identities, and optional folder placement.'],auto_singles:['Automatically apply singles consolidation','Automatically correct album tags for confirmed standalone singles. Folder moves have their own switch.'],duplicates:['Detect suspected duplicates','Compare artist, title and approximate duration. Manual quarantine only.'],corrupt:['Flag unreadable audio','Inspect file headers; not a full decode test.'],quality:['Check audio quality','Flag lossy tracks below your bitrate threshold.'],missing_art:['Detect missing album artwork','Check local and embedded cover images.'],protect_imports:['Require Lidarr queue clearance (strict mode)','Optional. When off, the tagger uses file settlement, fresh signatures and verified atomic writes.'],nav_move_sync:['Synchronize Singles moves with Navidrome','Tag in place, wait for a completed Navidrome scan, move unchanged files, then scan again. A valid admin API key or session is required.'],nav_rescan:['Refresh Navidrome after repair','Request a scan using the configured admin API key or a valid admin session.'],artwork_local:['Local library artwork','Check artist and album files and embedded covers.'],artwork_deezer:['Deezer artwork','Match exact artist and release titles, or a linked artist ID.'],artwork_fanart:['Fanart.tv artwork','Set a Fanart.tv API key in Connections or the environment.'],artwork_caa:['Cover Art Archive','Try release groups and individual releases.']};
function v7Switch(key,s){const n=E('input',{type:'checkbox',checked:s[key],'aria-label':v7Labels[key][0]});return [n,E('label',{class:'v7-switch'},E('span',{},text('strong',v7Labels[key][0]),text('small',v7Labels[key][1],'muted')),n)]}
function v7Progress(s){return E('div',{class:'v7-progress'},E('div',{class:'v6-metrics'},v6Stat('Status',s.status),v6Stat('Files checked',s.files??0,s.indexed?String(s.indexed)+' indexed':''),v6Stat('Changed files',s.changed||0),v6Stat('Issues',s.issues||0),v6Stat('Repaired',s.repaired||0)),s.status==='running'?E('progress',{'aria-label':'Scan running'}):null,text('p',s.current||('Last scan: '+v6Time(s.finished)),'meta'),s.message?msg(s.message,true):null,s.last_deferred?msg('Deferred: '+s.last_deferred):null,!s.mounted?msg('Mount your music dataset at /music.'):null,!s.write_enabled?msg('Read-only mode. Preview and scanning work; modifications require an explicitly writable mount.'):null,s.rescan_pending?msg('Navidrome rescan pending. Sign in as admin and use Request rescan if it has not happened.'):null)}
function v73Confirm(title,body,action='Continue'){
  return new Promise(resolve=>{
    let accepted=false;
    const d=v5Dialog(title,body,E('div',{class:'actions v73-dialog-actions'},btn('Cancel',()=>d.close()),btn(action,()=>{accepted=true;d.close()},'primary')));
    d.addEventListener('close',()=>resolve(accepted),{once:true});
  });
}
function v73BackupNote(mode){return mode==='none'?'No permanent backup for routine repairs. These changes cannot be undone from Requestarr.':mode==='metadata'?'FLAC comment backups; other formats use full-file backups.':'Full-file backups enabled.'}
function v78PlanSummary(plan){
  return E('div',{class:'v78-plan-summary'},text('strong',plan.eligible.toLocaleString()+' '+(plan.action==='dismiss'?'issues':'files')+' queued'),text('p',plan.skipped.toLocaleString()+' left for review · '+(plan.moves||0)+' moves · '+(plan.cleared_genres||0)+' genres cleared','meta'),plan.action==='fix'?text('p',v73BackupNote(plan.backup_mode),'help'):null,btn('View Job Queue',()=>show('jobs')));
}
async function v74Report(host,conf,refreshSettings){
  let offset=0,kind='all',seq=0,delay,loading=false,lastData='',lastJobs='',data=null;
  const filter=E('input',{type:'search',placeholder:'Find genre tags','aria-label':'Search genre groups'}),body=E('div',{},skeleton()),tabs=E('div',{class:'v74-genre-tabs'}),notice=E('div',{}),summary=E('div',{}),learn=E('input',{type:'checkbox',checked:conf.learn_genre_corrections,'aria-label':'Remember exact genre choices'}),choices=new Map(),pending=new Map();
  const kinds=[['all','All corrections'],['approved','Approved genres'],['consolidation','Consolidation needed'],['unmapped','Unmapped genres'],['multiple','Multiple genres'],['missing','No genre']];
  clear(host,text('h2','Genre distribution & corrections'),text('p','Choose an approved genre and apply once. Batch corrections cover all matching pages. '+v73BackupNote(conf.backup_mode),'help'),tabs,filter,E('label',{class:'v7-switch'},text('span','Remember exact genre choices for future imports'),learn),summary,notice,body);
  async function submit(mode,groups=[]){
    const d=await api('/v76/genre-batch',{mode,kind:['all','approved'].includes(kind)?'':kind,q:filter.value,groups,learn:learn.checked});
    for(const g of d.summary.genre_groups)pending.set(g.id,{id:d.job.id,target:g.target});
    clear(notice,E('div',{class:'v6-line'},text('strong',d.summary.eligible.toLocaleString()+' files queued · '+d.summary.genre_groups.length+' genre groups'),btn('Job Queue',()=>show('jobs'))));
    toast('Genre correction queued.');render();await load(true)
  }
  function render(){if(!data||!host.isConnected)return;
    const d=data;
    clear(tabs,...kinds.filter(([k])=>k!=='missing'||d.missing_enabled).map(([k,label])=>btn(label+' · '+(d.counts[k]||0).toLocaleString(),()=>{kind=k;offset=0;lastData='';load(true)},k===kind?'primary':'')));
    clear(summary,kind==='approved'?null:E('div',{class:'v76-genre-summary'},E('div',{class:'v6-metrics'},v6Stat('High confidence',d.high_tracks.toLocaleString(),d.high_groups+' groups'),v6Stat('All suggestions',d.suggested_tracks.toLocaleString(),d.suggested_groups+' groups'),v6Stat('Unresolved to clear',d.strip_tracks||0),v6Stat('Queued groups',d.queued_groups)),E('div',{class:'actions'},btn('Apply high-confidence fixes',e=>busy(e.currentTarget,()=>submit('high')),'primary',!d.high_groups||!conf.write_enabled),btn('Apply all suggestions',e=>busy(e.currentTarget,()=>submit('suggested')),'',!d.suggested_groups||!conf.write_enabled),btn('Resolve or clear all',e=>busy(e.currentTarget,()=>submit('resolve')),'primary',!(d.resolve_tracks||d.strip_tracks)||!conf.write_enabled),btn('Job Queue',()=>show('jobs'))),text('p','Resolve or clear uses per-artist evidence and clears only unresolved tags if enabled. High confidence uses an exact learned rule, one approved genre, or agreeing mappings. Conflicting genres require evidence or review. Actions cover the current tab and filter.','help')));
    clear(body,kind==='approved'?E('div',{},...Object.entries(d.distribution).sort((a,b)=>b[1]-a[1]).filter(([g])=>g.toLowerCase().includes(filter.value.toLowerCase())).map(([g,n])=>E('div',{class:'v73-genre-bar'},E('div',{class:'v6-line'},text('strong',g),text('span',n.toLocaleString()+' tracks','meta')),E('progress',{value:n,max:Math.max(1,...Object.values(d.distribution)),'aria-label':g+' distribution'})))):E('div',{},
      ...d.rows.map(r=>{const selected=choices.get(r.id)??r.suggested,sel=choice('Approved genre for '+r.genre,[['','Choose approved genre'],...d.genres],selected);sel.onchange=()=>choices.set(r.id,sel.value);const job=r.pending||pending.get(r.id);return E('div',{class:'v74-genre-row'},E('div',{},text('strong',r.genre,'v7-path'),text('small',r.tracks.toLocaleString()+' tracks'+(r.remembered?' · '+r.remembered+' remembered from cleared tags':''),'meta'),E('div',{class:'v76-confidence'},v6Flag(r.confidence==='high'?'High confidence':r.confidence==='medium'?'Review suggestion':'Choose manually'),text('small',r.reason,'muted'),r.strip_tracks?text('small',r.strip_tracks+' unresolved tracks will be cleared by Resolve or clear all.','muted'):null)),sel,E('div',{class:'actions'},btn(job?'Queued / running':'Apply',e=>busy(e.currentTarget,async()=>{if(!sel.value)throw Error('Choose an approved genre.');await submit('manual',[{id:r.id,target:sel.value}])}),'primary',!!job||!conf.write_enabled),r.can_approve?btn('Add to approved genres',e=>busy(e.currentTarget,()=>submit('manual',[{id:r.id,approve:true}])),'',!!job||!conf.write_enabled):null))}),
      !d.rows.length?msg('No matching genre groups.'):null,E('div',{class:'actions'},btn('Previous',()=>{offset=Math.max(0,offset-40);load(true)},'',!offset),text('span',d.group_total+' groups','meta'),btn('Next',()=>{offset+=40;load(true)},'',offset+40>=d.group_total))));
  }
  async function load(force=false){const n=++seq;try{
    const d=await api('/v76/genre-report?kind='+kind+'&offset='+offset+'&q='+encodeURIComponent(filter.value));if(n!==seq||!host.isConnected)return;
    if(kind==='missing'&&!d.missing_enabled){kind='consolidation';offset=0;return load(true)}
    if(offset>=d.group_total&&offset>0){offset=Math.max(0,Math.floor((d.group_total-1)/40)*40);return load(true)}
    const stamp=JSON.stringify(d);if(force||stamp!==lastData){lastData=stamp;data=d;render()}
  }catch(e){if(n===seq)clear(body,msg(e.message,true))}}
  async function tick(){if(loading||!host.isConnected)return;loading=true;try{
    const jobs=await api('/v72/jobs-summary'),signature=JSON.stringify(jobs.slice(0,30));let changed=false;
    for(const [id,p] of pending){const j=jobs.find(x=>x.id===p.id);if(j&&!['queued','running'].includes(j.status)){pending.delete(id);changed=true}}
    if(changed||signature!==lastJobs){await refreshSettings();await load(true)}
    lastJobs=signature;
  }catch(e){clear(notice,msg(e.message,true))}finally{loading=false}}
  filter.oninput=()=>{offset=0;clearTimeout(delay);delay=setTimeout(()=>load(true),250)};await load(true);await tick();return {tick,reload:()=>load(true)};
}
async function v7Tagger(){
  clear(main,v6Heading('Automatic Tagger','Incremental library maintenance, genre rules and scan schedules.'),skeleton());
  try{
    const s=await api('/v7/settings');if(view!=='tagger')return;
    const controls={};const toggle=(k,label)=>{const n=E('input',{type:'checkbox',checked:s[k],'aria-label':label});controls[k]=n;return n};
    const group=(title,keys)=>v6Panel(title,...keys.map(k=>{const [n,r]=v7Switch(k,s);controls[k]=n;return r}));
    const rows=[
      ['genre','Normalize genres','autofix_genre'],['missing_genre','Missing genres','autofix_missing_genre'],['album_genre_consistency','Inconsistent album genres',null],['title_cleanup','Trim track titles','autofix_title_cleanup'],['singles','Missed singles (master)',null],['singles_metadata','Singles album tag','auto_singles'],['singles_identity','Conflicting Singles album IDs / metadata','autofix_singles_identity'],['singles_folder','Singles folder placement','auto_single_move'],['singles_aliases','Recognize artist-prefixed Singles folders',null],['single_folder_heuristic','Recognize standalone one-file releases',null],['resolve_single_collisions','Resolve occupied Singles destinations safely',null],['protect_single_downloads','Automatically unmonitor verified owned singles',null],['restore_album_singles','Restore incorrectly tagged album tracks','autofix_restore_album_singles'],['split_albums','Conflicting regular album IDs','autofix_split_albums'],['remove_album_ids','Strip all regular album release IDs','autofix_remove_album_ids'],['empty_folders','Empty release folders','auto_empty_folders'],['cleanup_sidecars','Archive leftover artwork from verified Singles moves',null],['duplicates','Duplicates',null],['quality','Low-quality audio',null],['missing_art','Missing artwork',null],['corrupt','Corrupted audio',null]];
    const metaRows=[['metadata_checks','Metadata issue detection',null],['artist','Normalize artist','autofix_artist'],['albumartist','Normalize album artist','autofix_albumartist'],['extra_fields','Extra artist / album artist aliases','autofix_extra_fields'],['remove_mbid','Artist-specific MusicBrainz IDs','autofix_remove_mbid'],['remove_composer','Composer credits','autofix_remove_composer'],['remove_performer','Performer / musician credits','autofix_remove_performer'],['remove_producer','Producer credits','autofix_remove_producer'],['remove_remixer','Remixer / mixer credits','autofix_remove_remixer'],['remove_conductor','Conductor credits','autofix_remove_conductor'],['remove_writer','Writer / lyricist credits','autofix_remove_writer'],['remove_credits','Other contributor credits','autofix_remove_credits'],['cleanup_requestarr_id','Retired Requestarr album IDs','autofix_cleanup_requestarr_id'],['title_cleanup','Trim track titles','autofix_title_cleanup'],['missing_title','Missing track title',null],['missing_album','Missing album name',null]];
    const ruleGrid=(items)=>E('div',{class:'v73-rule-grid'},text('strong','Issue'),text('strong','Detect'),text('strong','Auto-fix'),...items.flatMap(([k,label,auto])=>{const detect=toggle(k,label),fix=auto?toggle(auto,'Auto-fix '+label):null;if(fix){fix.disabled=!detect.checked;detect.onchange=()=>{fix.disabled=!detect.checked;if(!detect.checked)fix.checked=false}}return [text('span',label),detect,fix||text('span','Review','meta')]}));
    const matrix=v6Panel('Library Fixes configuration',v11RuleSections(rows,metaRows,ruleGrid));const categoryPanel=v6Panel('Issue categories',v13CategoryControls(controls));
    const workers=choice('Repair performance',[[1,'Eco · 1 worker'],[2,'Balanced · 2 workers'],[3,'Fast · 3 workers'],[4,'Legacy maximum · capped at 3 for safety']],s.repair_workers),learnDefault=toggle('learn_genre_corrections','Remember confirmed genre combinations by default');
    const genreWait=E('input',{type:'number',min:0,max:60,value:s.genre_wait_minutes});
    const interval=E('input',{type:'number',min:5,max:1440,value:s.interval_minutes}),settle=E('input',{type:'number',min:10,max:1440,value:s.settle_minutes}),min=E('input',{type:'number',min:32,max:320,value:s.min_bitrate}),fullHours=E('input',{type:'number',min:1,max:720,value:s.full_scan_hours});
    const start=E('input',{type:'number',min:0,max:23,value:s.repair_start_hour}),end=E('input',{type:'number',min:0,max:23,value:s.repair_end_hour});
    const backup=choice('Backup policy',[['none','None for routine repairs'],['metadata','Metadata-only for FLAC (full for others)'],['full','Complete file backups']],s.backup_mode);
    const genre=E('textarea',{rows:10,'aria-label':'Approved genres'},s.genres.join('\n')),mapping=E('textarea',{rows:12,'aria-label':'Genre mappings',spellcheck:false},Object.entries(s.mappings).sort((a,b)=>a[0].localeCompare(b[0])).map(([k,v])=>k+' = '+v).join('\n'));
    const status=E('div',{},skeleton()),stats=E('div',{},skeleton()),report=E('section',{class:'panel'},skeleton()),activity=E('section',{class:'panel',id:'tagger-activity'},skeleton()),moveReview=E('div',{});
    let genreBaseline=genre.value,mappingBaseline=mapping.value,reportUI;
    const learnedBox=E('div',{});
    function renderLearned(){const rules=Object.entries(s.genre_combinations||{});clear(learnedBox,text('p',rules.length+' learned exact combinations. These take precedence over default genre aliases.','meta'),...rules.slice(0,100).map(([key,target])=>E('div',{class:'v6-line'},text('span',JSON.parse(key).join(' + ')+' → '+target,'v7-path'),btn('Forget',e=>busy(e.currentTarget,async()=>{const d=await api('/v76/forget-combination',{key});s.genre_combinations=d.genre_combinations;renderLearned();reportUI?.reload()})))),rules.length>100?msg('Showing first 100 learned rules. Full rules are included in configuration export.'):null)}
    renderLearned();
    const save=btn('Save configuration',e=>busy(e.currentTarget,async()=>{
      const current=await api('/v7/settings');if(JSON.stringify(current.genres)!==JSON.stringify(s.genres)||JSON.stringify(current.mappings)!==JSON.stringify(s.mappings))throw Error('Genre rules changed in another job. Reload Automatic Tagger before saving.');
      const map={};for(const line of mapping.value.split('\n').filter(x=>x.trim())){const [from,...to]=line.split('=');if(!from.trim()||!to.join('=').trim())throw Error('Use one source = approved genre mapping per line.');map[from.trim()]=to.join('=').trim()}
      const saved=await api('/v7/settings',{...Object.fromEntries(Object.entries(controls).map(([k,n])=>[k,n.checked])),genres:genre.value.split('\n').map(x=>x.trim()).filter(Boolean),mappings:map,genre_wait_minutes:Number(genreWait.value),interval_minutes:Number(interval.value),settle_minutes:Number(settle.value),min_bitrate:Number(min.value),full_scan_hours:Number(fullHours.value),repair_start_hour:Number(start.value),repair_end_hour:Number(end.value),backup_mode:backup.value,repair_workers:Number(workers.value)});Object.assign(s,saved);genreBaseline=genre.value;mappingBaseline=mapping.value;toast('Configuration saved');await loadStatus();loadStats();reportUI?.reload();
    }),'primary');
    const engine=group('Engine and automation',['enabled','auto_apply','watch_changes','scheduled_scan','protect_imports','nav_rescan','nav_move_sync']);
    const art=group('Artwork providers',['artwork_local','artwork_deezer','artwork_fanart','artwork_caa']);
    engine.append(E('label',{class:'v7-switch'},text('span','Prioritize new imports ahead of maintenance backlog'),toggle('prioritize_imports','Prioritize new imports')));
    const task=choice('Tagging task',[['all','All enabled rules'],['genre','Genres only'],['metadata','Metadata only'],['singles','Singles only']],'all');
    const fullToggle=toggle('full_scan_schedule','Schedule full scans'),windowToggle=toggle('repair_window','Restrict automatic repair hours');
    const provider=group('Genre intelligence',['genre_from_artist']);
    const libraryCheck=toggle('genre_from_library','Infer from local album and artist tags'),enrichCheck=toggle('genre_enrichment','Refresh external genre cache in background'),stripCheck=toggle('genre_strip_unresolved','Clear unresolved genres'),contextCheck=toggle('genre_auto_context','Automatically apply strong local genre suggestions');
    provider.append(E('label',{class:'field'},'Wait for genre enrichment (minutes)',genreWait),E('label',{class:'v7-switch'},text('span','Remember confirmed genre combinations by default'),learnDefault),E('label',{class:'v7-switch'},text('span','Infer from local album and artist tags'),libraryCheck),E('label',{class:'v7-switch'},text('span','Refresh external genre cache in background'),enrichCheck),E('label',{class:'v7-switch'},text('span','Automatically apply strong local or specific genre suggestions'),contextCheck),E('label',{class:'v7-switch'},text('span','Clear unresolved nonempty genres for later review'),stripCheck),text('p','Learned choices and approved mappings take priority; clear only when no reliable genre can be found. Cleared tracks appear under Missing genres if enabled. Existing manual genre choices are protected.','help'));
    async function scan(full,apply){await api('/v7/scan',{full,apply,only:task.value});toast('Maintenance job queued');await loadStatus()}
    async function loadStatus(){try{const d=await api('/v7/status');if(view==='tagger')clear(status,v7Progress(d))}catch(e){clear(status,msg(e.message,true))}}
    async function loadStats(){try{const d=await api('/v73/stats');if(view!=='tagger')return;clear(stats,v6Panel('Library health & tagging statistics',E('div',{class:'v6-metrics'},v6Stat('Library health',d.score==null?'Not scanned':d.score+'%'),v6Stat('Clean indexed files',d.clean.toLocaleString()),v6Stat('Files with visible issues',d.affected.toLocaleString()),v6Stat('Completed repairs',d.repairs.toLocaleString()),v6Stat('Genre corrections',d.genres_corrected.toLocaleString()),v6Stat('Singles moved',d.singles_moved.toLocaleString()),v6Stat('Automatic repairs',d.automatic.toLocaleString()),v6Stat('Pending new-file edits',d.pending_auto.toLocaleString())),text('p','Health = indexed files with no active enabled findings. Dismissals and disabled checks are excluded; this is not an audio integrity score.','help'),text('p','Last full scan: '+(d.last_full?v6Time(d.last_full):'Never')+' · Repair window '+(d.window_open?'open':'closed'),'meta'),btn('Refresh statistics',loadStats)))}catch(e){clear(stats,msg(e.message,true))}}
    const imp=E('input',{type:'file',accept:'application/json,.json','aria-label':'Import configuration'});
    clear(main,v6Heading('Automatic Tagger','Incremental library maintenance, genre rules and scan schedules.'),E('div',{class:'actions v7-sticky-actions'},save,btn('Preview scan',e=>busy(e.currentTarget,()=>scan(false,false))),btn('Full scan',e=>busy(e.currentTarget,()=>scan(true,false))),btn('Run automatic fixes',e=>busy(e.currentTarget,()=>scan(false,true)),'danger'),task,btn('Library Fixes',()=>show('fixes')),btn('Tagger Activity',()=>show('tagactivity')),btn('Job Queue',()=>show('jobs'))),categoryPanel,status,stats,v12AutomationPanel(),
      E('div',{class:'v7-config-grid'},engine,matrix,provider,v6Panel('Scan scheduling & backups',
        E('label',{class:'v7-switch'},text('span','Schedule full scans (reread all metadata)'),fullToggle),E('label',{class:'field'},'Full scan interval (hours)',fullHours),E('label',{class:'field'},'Incremental verification interval (minutes)',interval),
        E('label',{class:'field'},'File settle time (minutes)',settle),E('label',{class:'field'},'Minimum lossy bitrate (kbps)',min),
        E('label',{class:'v7-switch'},text('span','Restrict automatic repair hours'),windowToggle),E('div',{class:'formgrid'},E('label',{class:'field'},'Start hour (server time)',start),E('label',{class:'field'},'End hour (server time)',end)),
        E('label',{class:'field'},'Concurrent bulk repair workers (1–4)',workers),E('label',{class:'field'},'Backup policy for routine repairs',backup),text('p','No backup means no undo for routine moves or tag edits. Duplicate quarantine retains a full backup. New files are checked about every minute; scheduled full scans are independent.','help')),art),
      v6Panel('Genre Manager',text('p',Object.keys(s.mappings).length.toLocaleString()+' editable mappings. Approved genres remain your controlled vocabulary.','help'),E('details',{},text('summary','Edit approved genres and mappings'),E('div',{class:'v7-config-grid'},E('label',{class:'field'},'Approved genres',genre),E('label',{class:'field'},'Automatic mappings (source = genre)',mapping)),btn('Save genre rules',()=>save.click())),E('details',{},text('summary','Learned genre combinations'),learnedBox)),
      report,
      v6Panel('Configuration backup',E('div',{class:'actions'},E('a',{href:'/api/v7/config-export',class:'button-link',download:'requestarr-settings.json'},'Export configuration'),btn('Create full database backup',e=>busy(e.currentTarget,async()=>{const d=await api('/v5/backup',{});toast('Database backup saved: '+d.file)})),imp,btn('Restore configuration',e=>busy(e.currentTarget,async()=>{if(!imp.files[0])throw Error('Select an exported JSON file');if(imp.files[0].size>512*1024)throw Error('Configuration file too large');if(!await v73Confirm('Restore configuration',msg('Automatic repairs will be disabled.')))return;await api('/v7/config-import',{...JSON.parse(await imp.files[0].text()),confirm:true});toast('Configuration restored');v7Tagger()}))),msg('Database backups include private credentials. The exported settings JSON does not.')),
      E('div',{class:'actions'},btn('Request Navidrome rescan',e=>busy(e.currentTarget,async()=>{await api('/v7/rescan',{});toast('Navidrome scan requested')}))));
    main.append(v6Panel('Lidarr moved file review',text('p','Physical grouping can change paths tracked by Lidarr. Requestarr verifies the queue before publishing moves and logs exact paths. This check is read-only and does not unmonitor or search for music.','help'),btn('Load moved files',e=>busy(e.currentTarget,async()=>{
      const d=await api('/v78/moved-files');
      const pick=choice('Artist folder',[['','Choose artist folder'],...Object.entries(d.artists).map(([a,n])=>[a,a+' · '+n+' moves'])],'');
      const result=E('div',{});clear(moveReview,text('p',d.total.toLocaleString()+' recorded moves','meta'),pick,btn('Check artist paths in Lidarr',ev=>busy(ev.currentTarget,async()=>{if(!pick.value)throw Error('Choose artist folder.');const r=await api('/v78/check-lidarr-moves',{artist:pick.value});clear(result,msg(r.message),r.status==='checked'?E('div',{class:'v6-metrics'},v6Stat('Recognized',r.recognized),v6Stat('Old path',r.old_path),v6Stat('Unmatched',r.unmatched)):null)})),result,E('details',{},text('summary','Recent old and new paths'),...d.rows.slice(0,100).map(r=>E('div',{class:'v71-log'},text('p',r.path,'v7-path'),text('p','→ '+r.destination,'v7-path'),text('small',r.status,'meta')))));
    })),moveReview),v13MaintenancePanels(),activity);

    async function refreshSettings(){
      if(!activity.isConnected)return;
      const fresh=await api('/v7/settings');
      if(JSON.stringify(fresh.genre_combinations)!==JSON.stringify(s.genre_combinations)){s.genre_combinations=fresh.genre_combinations;renderLearned()}
      if(JSON.stringify(fresh.genres)!==JSON.stringify(s.genres)||JSON.stringify(fresh.mappings)!==JSON.stringify(s.mappings)){
        if(genre.value!==genreBaseline||mapping.value!==mappingBaseline){toast('Genre rules changed. Copy any unsaved edits, then reload before saving.');return}
        Object.assign(s,fresh);genre.value=genreBaseline=s.genres.join('\n');mapping.value=mappingBaseline=Object.entries(s.mappings).sort((a,b)=>a[0].localeCompare(b[0])).map(([k,v])=>k+' = '+v).join('\n');
      }
    }
    const [, , rep, log]=await Promise.all([loadStatus(),loadStats(),v74Report(report,s,refreshSettings),v74MountTagActivity(activity)]);reportUI=rep;
    if(view==='tagger'&&activity.isConnected){if(v74JumpActivity){v74JumpActivity=false;activity.scrollIntoView({block:'start'})}let ticks=0;timer=setInterval(()=>{loadStatus();log();rep.tick();if(++ticks%3===0)loadStats()},3000)}

  }catch(e){clear(main,v6Heading('Automatic Tagger',''),msg(e.message,true))}
}

function v7Action(label,fn,danger=false){return btn(label,e=>busy(e.currentTarget,fn),danger?'danger':'primary')}
async function v7Edit(path,issue,host,done){
  clear(host,skeleton());
  try{
    const [f,s]=await Promise.all([api('/v7/file?path='+encodeURIComponent(path)),api('/v7/settings')]);
    const can=f.repairable&&!f.error&&s.write_enabled;
    if(f.error){clear(host,text('h2','Unreadable file'),text('p',path,'v7-path'),msg(f.error,true),text('p','Preserve the original. Review storage or replacement manually.','help'));return}
    const fields={};
    const keys=['artist','albumartist','title','album','genre','tracknumber','discnumber','date'];
    const suggestions=issue?.suggested||{};
    for(const k of keys){
      const val=suggestions[k]??f.tags[k]??'';
      fields[k]=k==='genre'?choice('Genre',[['','Choose approved genre'],...s.genres],s.genres.includes(val)?val:''):E('input',{value:val,'aria-label':k==='albumartist'?'Album artist':k});
    }
    const move=E('input',{type:'checkbox',checked:false,'aria-label':'Move to Singles folder'}),remove=E('input',{type:'checkbox',checked:!!issue?.remove?.length,'aria-label':'Remove extra metadata fields'});
    const learn=E('input',{type:'checkbox',checked:false,'aria-label':'Learn this genre mapping'});
    const singleGroup=E('input',{type:'checkbox',checked:!!issue?.single_group,'aria-label':'Group into Singles album'});
    const result=E('div',{}),details=E('details',{},text('summary','Edit all metadata'),E('div',{class:'formgrid'},...keys.filter(k=>k!=='genre').map(k=>E('label',{class:'field'},k==='albumartist'?'Album artist':k[0].toUpperCase()+k.slice(1),fields[k]))));
    const actions=E('div',{class:'actions'},v7Action('Preview changes',async()=>{
      const changes={};for(const k of keys)if(fields[k].value&&(fields[k].value!==f.tags[k] || k==='genre'&&JSON.stringify(f.values?.genre)!==JSON.stringify([fields[k].value])))changes[k]=fields[k].value;
      const p=await api('/v7/preview',{path,signature:f.signature,changes,remove:remove.checked?f.extra:[],move:move.checked,single_group:singleGroup.checked,learn_genre:learn.checked});
      clear(result,text('h3','Review proposed changes'),v6Table(['Tag','Before','After'],Object.entries(p.changes).map(([k,val])=>[k,p.current[k]||'—',val])),p.single_group?text('p','Standard Singles grouping will remove conflicting album IDs and retired Requestarr IDs.','meta'):null,p.remove.length?text('p','Remove: '+p.remove.join(', '),'meta'):null,text('p','Destination: '+p.destination,'v7-path'),msg(v73BackupNote(p.move?'full':s.backup_mode)+' Enabled import protection blocks edits during an active import.'),btn('Queue repair',e=>busy(e.currentTarget,async()=>{if(!await v73Confirm('Apply reviewed file changes',msg(v73BackupNote(p.move?'full':s.backup_mode)),'Apply changes'))return;await api('/v7/repair',{confirm:true,items:[p]});toast('Repair queued. Check Job Queue for the result.');clear(result,msg('Queued for repair.'));done?.()}),'primary',!can));result.scrollIntoView({block:'nearest'});
    }));
    const quality=E('div',{class:'v6-metrics'},v6Stat('Format',f.format),v6Stat('Bitrate',f.lossless?'Lossless':f.bitrate+' kbps'),v6Stat('Sample rate',f.sample_rate?Math.round(f.sample_rate/100)/10+' kHz':'Unknown'),v6Stat('Size',v7Size(f.size)));
    clear(host,text('h2','Review file'),text('p',path,'v7-path'),issue?msg(issue.detail):null,quality,
      !can?msg(s.write_enabled?'This format is review-only.':'Write access is disabled. You can still preview.'):null,
      text('p','Current genre: '+(f.values?.genre?.join(' + ')||'Missing'),'meta'),E('label',{class:'field'},'Genre',fields.genre),
      f.values?.genre?.length===1&&f.tags.genre&&!/[;,|/]/.test(f.tags.genre)&&!s.genres.includes(f.tags.genre)?E('label',{class:'v7-switch'},E('span',{},text('strong','Learn this genre mapping'),text('small','Use the selected approved genre for future files with this exact source tag.','muted')),learn):null,
      Object.keys(f.manual||{}).length?E('div',{class:'v6-line'},text('span','Manual overrides: '+Object.entries(f.manual).map(([k,v])=>k+' = '+v).join(' · ')),v7Action('Unlock tags',async()=>{if(!confirm('Allow automatic changes to these manually corrected tags again?'))return;await api('/v7/manual/unlock',{path});v7Edit(path,issue,host,done)})):null,
      details,(issue?.single_group||f.tags.album?.toLowerCase()==='singles'||f.single_candidate)&&s.singles_identity?E('label',{class:'v7-switch'},E('span',{},text('strong','Consolidate Singles album identity'),text('small','No move or change to track numbers.','muted')),singleGroup):null, f.single_candidate?E('label',{class:'v7-switch'},E('span',{},text('strong','Move file to Artist / Singles'),text('small','Only one audio file in source folder. Verify release identity.','muted')),move):null,
      f.extra.length?E('label',{class:'v7-switch'},E('span',{},text('strong','Remove detected extra fields'),text('small',f.extra.join(', '),'muted')),remove):null,
      issue?.kind==='low quality'?text('p','Flagged for review. Do not upscale or re-encode low-quality audio; replace using your authorized source when ready.','help'):null,
      issue?.kind==='duplicates'?v7Duplicate(issue,f,can,done):null,actions,result);
  }catch(e){clear(host,msg(e.message,true))}
}
function v7Duplicate(issue,f,can,done){
  const comparison=E('div',{}),candidates=issue.comparison||[];
  const choices=candidates.map(x=>[x.path,x.path+' · '+x.format+' '+x.bitrate+' kbps']);
  const keep=choice('Keep duplicate candidate',choices,candidates.find(x=>x.path!==f.path)?.path||f.path),remove=choice('Quarantine duplicate candidate',choices,f.path);
  function validate(){if(keep.value===remove.value)throw Error('Select two different recordings.')}
  keep.onchange=remove.onchange=()=>clear(comparison);
  return v6Panel('Possible duplicates',msg('Same title and similar duration do not prove two files are identical. Select the recording to keep and the one to quarantine. Original bytes are backed up.'),
    v6Table(['File','Quality','Duration'],candidates.map(x=>[x.path,x.lossless?'Lossless':x.bitrate+' kbps',x.length+' s'])),E('label',{class:'field'},'Keep this file',keep),E('label',{class:'field'},'Quarantine this file',remove),
    btn('Compare fingerprints',e=>busy(e.currentTarget,async()=>{validate();const d=await api('/v7/duplicates/compare',{path:remove.value,keep:keep.value});clear(comparison,msg((d.identical_file?'Exact file match. ':d.fingerprint_similarity!=null?'Acoustic similarity '+d.fingerprint_similarity+'%. ':'')+d.note))}),'',candidates.length<2),comparison,
    btn('Quarantine selected file',e=>busy(e.currentTarget,async()=>{validate();if(!confirm('Keep '+keep.value+' and quarantine '+remove.value+' into reversible backup?'))return;const [peer,target]=await Promise.all([api('/v7/file?path='+encodeURIComponent(keep.value)),api('/v7/file?path='+encodeURIComponent(remove.value))]);await api('/v7/quarantine',{path:target.path,signature:target.signature,keep:peer.path,keep_signature:peer.signature,confirm:true});toast('Quarantine queued');done?.()}),'danger',!can||candidates.length<2))
}
const v78GenreKinds=['incorrect genres','missing genres','inconsistent genres'];
function v78Actions(kinds,{group=false}={}){
  const has=k=>kinds.includes(k),genre=kinds.some(k=>v78GenreKinds.includes(k)),meta=has('metadata'),single=has('missed singles'),review=kinds.some(k=>['duplicates','low quality','missing artwork','corrupted audio'].includes(k));
  const options=[['','Apply safe suggestions']];
  if(genre)options.push(['genre_auto','Consolidate genres automatically'],['genre_artist','Use strong approved artist genre'],['genre','Choose approved genre'],['genre_clear','Clear unresolved genres']);
  if(single)options.push(['singles_both','Repair Singles completely'],['singles_tags','Repair Singles metadata only'],['singles_folder','Move confirmed singles into Singles'],['singles_ids','Remove conflicting Singles identifiers']);
  if(has('split albums'))options.push(['split_album','Remove conflicting album IDs']);
  if(meta)options.push(['metadata_normalize','Normalize artist'],['metadata_cleanup','Remove extra artist tags and IDs'],['metadata_credits','Remove contributor credits'],['metadata_custom','Remove retired Requestarr IDs']);
  if(review)options.push(['review','Review affected files'],['export','Export matching findings (CSV)']);
  options.push(['edit','Advanced metadata editor'],['select','Select all in scope'],['dismiss','Dismiss issues']);
  return options;
}
async function v7Fixes(){
  const status=E('div',{},skeleton()),metrics=E('div',{},skeleton()),list=E('div',{},skeleton()),toolbar=E('div',{class:'v72-toolbar'}),scanOptions=E('div',{}),filter=E('input',{type:'search',placeholder:'Filter by artist, folder or file','aria-label':'Filter issues'});
  let groupMode='artist',kind='',artist='',album='',groups=[],groupTotal=0,limit=40,offset=0,serial=0,last=null,rows=[],selected=new Set(),excluded=new Set(),allSelected=false,total=0,conf=null,pending=new Map(),loading=false,lastJobs='',openGroups=new Set(),groupIds=new Map();
  const groupSwitch=E('div',{class:'v13-group-switch'}),bulkControls=E('div',{}),scanSummary=text('summary','Library scan status'),scanDetails=E('details',{class:'v13-scan-details'},scanSummary,status);function toggleMode(mode){groupMode=mode;offset=0;reset();bulkControls.hidden=mode==='cause';load()}
  const genre=choice('Genre for unresolved selected issues',[['','Use configured genre resolution policy']],'');
  const globalAction=choice('Bulk repair action',[['','Apply safe suggestions'],['metadata_normalize','Normalize artist'],['genre','Choose approved genre'],['singles_folder','Move already-tagged Singles'],['singles_tags','Consolidate Singles album (no move)'],['singles_both','Fix Singles folder and tags']],'');
  const scopeNav=E('div',{class:'v73-breadcrumb'}),learn=E('input',{type:'checkbox',checked:false,'aria-label':'Learn selected genre mappings'});
  const move=E('input',{type:'checkbox',checked:true,'aria-label':'Consolidate selected singles'}),repairNotice=E('div',{class:'v78-repair-notice'});
  const count=()=>allSelected?Math.max(0,total-excluded.size):selected.size;
  const checked=id=>allSelected?!excluded.has(id):selected.has(id);
  const reset=()=>{selected.clear();excluded.clear();allSelected=false;groupIds.clear()};
  function change(id,yes,refresh=true){if(allSelected){if(yes)excluded.delete(id);else excluded.add(id)}else{if(yes)selected.add(id);else selected.delete(id)}if(refresh)updateToolbar()}
  async function selectGroups(paths,yes){const d=await api('/v78/page-ids',{kind,q:filter.value,artist,album,groups:paths});const next=new Set(allSelected?excluded:selected);for(const id of d.ids){if(pending.has(id))continue;if(yes!==allSelected)next.add(id);else next.delete(id)}if(next.size>10000)throw Error('Selection exceeds 10,000 findings. Use Select all matching or narrow your filter.');for(const [key,ids] of Object.entries(d.groups))groupIds.set(key,ids);for(const id of d.ids)if(!pending.has(id))change(id,yes,false);renderRows();updateToolbar()}
  function selection(){return {kind,q:filter.value,artist,album,all:allSelected,ids:[...selected],exclude:[...excluded],move_singles:move.checked,genre:genre.value,learn_genre:learn.checked}}
  async function submit(payload,action,bulk=false,affected=[]){
    const plan=await api('/v72/plan',{...payload,action,fast:true});
    if(!plan.id){toast('No safe changes available. Choose an approved genre or edit the file details.');return}
    const j=await api('/v72/apply',{id:plan.id,confirm:true});
    clear(repairNotice,v78PlanSummary(plan));
    for(const id of affected)pending.set(id,j.id);
    toast((action==='fix'?'Repair':'Dismissal')+' queued for '+plan.eligible+' '+(action==='fix'?'file(s)':'issue(s)')+(plan.skipped?' · '+plan.skipped+' left for review':''));
    if(bulk)reset();await load();
  }
  function globalPayload(all=false){const operation=globalAction.value;if(operation==='genre'&&!genre.value)throw Error('Choose an approved genre.');return {...selection(),operation,...(all?{all:true,ids:[],exclude:[]}:{}),...(operation.startsWith('singles_')?{move_singles:['singles_folder','singles_both'].includes(operation)}:{})}}
  async function exportFindings(payload){
    const r=await api('/v78/export-findings',payload);
    const url=URL.createObjectURL(new Blob([r.csv],{type:'text/csv;charset=utf-8'}));const a=E('a',{href:url,download:'library-findings.csv'});document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  async function bulkEdit(payload){
    const fields={genre:choice('Approved genre',[['','Keep existing'],...conf.genres],''),artist:E('input',{placeholder:'Keep existing'}),albumartist:E('input',{placeholder:'Keep existing'}),album:E('input',{placeholder:'Keep existing'})};
    const host=E('div',{},text('p','Edit selected affected files only. Blank fields remain unchanged.','help'),...Object.entries(fields).map(([k,f])=>E('label',{class:'field'},k==='albumartist'?'Album artist':k,f)));
    const dialog=v5Dialog('Advanced metadata editor',host,btn('Apply edits',e=>busy(e.currentTarget,async()=>{
      const changes=Object.fromEntries(Object.entries(fields).filter(([k,f])=>f.value.trim()).map(([k,f])=>[k,f.value.trim()]));
      if(!Object.keys(changes).length)throw Error('Choose at least one changed field.');
      dialog.close();await submit({...payload,operation:'bulk_edit',changes},'fix',true);
    }),'primary'));
  }
  async function applyGlobal(all=false){
    const payload=globalPayload(all),op=payload.operation;
    if(op==='dismiss')return submit({...payload,operation:''},'dismiss',true);
    if(op==='select'){allSelected=true;selected.clear();excluded.clear();renderRows();updateToolbar();return}
    if(op==='review'){list.scrollIntoView({block:'start'});return}
    if(op==='export')return exportFindings(payload);
    if(op==='edit')return bulkEdit(payload);
    if(!conf.write_enabled)throw Error('Music library writes are disabled.');
    return submit(payload,'fix',true,rows.filter(r=>checked(r.id)).map(r=>r.id));
  }
  const fix=btn('Fix selected',e=>busy(e.currentTarget,()=>applyGlobal(false)),'primary',true);
  const fixAll=btn('Apply to all matching artists',e=>busy(e.currentTarget,()=>applyGlobal(true)),'primary',true);
  globalAction.onchange=()=>{updateToolbar()};

  const dismiss=btn('Dismiss selected',e=>busy(e.currentTarget,()=>submit(selection(),'dismiss',true,rows.filter(r=>checked(r.id)).map(r=>r.id))),'',true);
  const all=btn('Select all matching',()=>{allSelected=true;selected.clear();excluded.clear();renderRows();updateToolbar()});
  const page=btn('Select page',e=>busy(e.currentTarget,async()=>{if(!rows.length)return selectGroups(groups.map(g=>g.path),true);if(!allSelected&&new Set([...selected,...rows.map(r=>r.id)]).size>10000)throw Error('Selection exceeds 10,000 findings. Use Select all matching.');for(const r of rows)if(!pending.has(r.id))change(r.id,true,false);renderRows();updateToolbar()}));
  move.onchange=()=>renderRows();
  const none=btn('Clear selection',()=>{reset();renderRows();updateToolbar()});
  const selectedText=text('strong','0 selected','v72-selected-count');
  function updateToolbar(){const n=count(),op=globalAction.value;selectedText.textContent=n.toLocaleString()+' selected'+(allSelected?' across all matching pages':'');const readOnlyAction=['review','export','select','dismiss'].includes(op);const reviewOnly=['duplicates','missing artwork','corrupted audio','low quality'].includes(kind)&&!op;fix.disabled=!n||(!conf?.write_enabled&&!readOnlyAction)||reviewOnly;fixAll.disabled=!total||(!conf?.write_enabled&&!readOnlyAction)||reviewOnly;fix.textContent=op==='dismiss'?'Dismiss selected':op==='export'?'Export selected':'Apply to selected';fixAll.textContent='Apply to all matching '+(album?'songs':artist?'albums':'artists');dismiss.disabled=!n;all.disabled=!total;all.textContent='Select all matching ('+total.toLocaleString()+')';page.disabled=!rows.length&&!groups.length;none.disabled=!n;}
  function renderOptions(){
    if(!conf)return;
    clear(scanOptions,E('div',{class:'v73-config-note'},text('span',v73BackupNote(conf.backup_mode),'help'),btn('Configure Library Fixes',()=>show('tagger'))));
  }
  function scopeTo(a='',b='',selectGroup=false){artist=a;album=b;offset=0;reset();if(selectGroup)allSelected=true;load()}
  async function groupEdit(a,b=''){
    const fields={genre:choice('Group genre',[['','Keep existing genres'],...conf.genres],''),
      artist:E('input',{placeholder:'Keep existing artist','aria-label':'Group artist'}),albumartist:E('input',{placeholder:'Keep existing album artist','aria-label':'Group album artist'})};
    if(b)fields.album=E('input',{placeholder:'Keep existing album title','aria-label':'Group album title'});
    const host=E('div',{},text('p',b||a,'v7-path'),msg('Applies chosen tags to every indexed audio file in this exact folder group, including files without issues. Blank fields remain unchanged.'),...Object.entries(fields).map(([k,field])=>E('label',{class:'field'},k==='albumartist'?'Album artist':k[0].toUpperCase()+k.slice(1),field)));
    const dialog=v5Dialog('Edit group metadata',host,btn('Apply group edits',e=>busy(e.currentTarget,async()=>{
      const changes=Object.fromEntries(Object.entries(fields).filter(([k,field])=>field.value.trim()).map(([k,field])=>[k,field.value.trim()]));
      if(!Object.keys(changes).length)throw Error('Choose at least one changed tag.');
      const payload={action:'fix',scope_edit:true,artist:a,album:b,changes};
      dialog.close();await submit(payload,'fix',true);
    }),'primary'));
  }
  function groupScope(g){return {artist:artist||g.path,album:artist?g.path:''}}
  function groupPayload(g){return {...selection(),...groupScope(g),all:true,ids:[],exclude:[]}}
  function groupDetailsURL(g){return '/v75/group-detail?'+new URLSearchParams({kind,q:filter.value,...groupScope(g)})}
  function issueLabels(g){return Object.entries(g.kinds||{}).map(([k,n])=>v6Flag((v7Kinds.find(x=>x[0]===k)?.[1]||k)+' · '+n))}
  async function chooseGroupGenre(g,source=null){
    const host=E('div',{},skeleton()),dialog=v5Dialog('Choose approved genre',host);
    try{
      const d=await api(groupDetailsURL(g));if(!dialog.open)return;
      const selected=source?source.suggested:'',target=choice('Approved genre',[['','Choose approved genre'],...conf.genres],selected||'');
      const whole=E('input',{type:'checkbox',checked:false,'aria-label':'Apply to entire folder group'});
      const affected=source?source.tracks:d.genres.reduce((n,x)=>n+x.tracks,0);
      clear(host,text('p',g.name,'v7-path'),text('p',source?source.label+' · '+affected+' matching tracks':d.issues+' findings in this group','meta'),
        !source?E('div',{class:'v75-genre-values'},...d.genres.slice(0,8).map(x=>text('p',x.label+' · '+x.tracks+' tracks','meta'))):null,
        E('label',{class:'field'},'Corrected genre',target),!source?E('label',{class:'v7-switch'},text('span','Apply to entire artist / album, including correct tracks'),whole):null,
        msg('By default, only active genre findings'+(source?' with this exact tag combination':' in this group')+' are edited. No global mapping changes.'),
        btn('Apply genre correction',e=>busy(e.currentTarget,async()=>{if(!target.value)throw Error('Choose an approved genre.');const payload=whole.checked?{...groupScope(g),scope_edit:true,changes:{genre:target.value}}:{...groupPayload(g),operation:'genre',genre:target.value,learn_genre:false,...(source?{genre_values:source.values}:{})};dialog.close();await submit(payload,'fix',true)}),'primary',!conf.write_enabled))
    }catch(e){clear(host,msg(e.message,true))}
  }
  function breakdown(g){
    const groupKey=kind+'|'+g.path;const panel=E('details',{class:'v75-group-breakdown',open:openGroups.has(groupKey)},text('summary','Issue breakdown'),E('div',{},skeleton()));const body=panel.lastChild;let loaded=false;
    panel.addEventListener('toggle',async()=>{if(panel.open)openGroups.add(groupKey);else openGroups.delete(groupKey);if(!panel.open||loaded)return;loaded=true;try{
      const d=await api(groupDetailsURL(g));if(!panel.isConnected)return;
      clear(body,
        d.genres.length?E('section',{class:'v75-issue-block'},text('h4','Current genre values'),...d.genres.map(x=>{const pick=choice('Approved genre for '+x.label,[['','Choose approved genre'],...conf.genres],x.suggested||'');return E('div',{class:'v74-genre-row'},E('div',{},text('strong',x.label,'v7-path'),text('small',x.tracks+' tracks','meta')),pick,btn('Fix matching',e=>busy(e.currentTarget,async()=>{if(!pick.value)throw Error('Choose an approved genre.');await submit({...groupPayload(g),operation:'genre',genre:pick.value,genre_values:x.values,learn_genre:false},'fix',false)}),'primary',!conf.write_enabled))}),d.genre_total>d.genres.length?msg('Showing the 100 most common combinations. Open the artist or album for remaining findings.'):null):null,
        Object.keys(d.singles).length?E('section',{class:'v75-issue-block'},text('h4','Singles'),...Object.entries(d.singles).map(([k,n])=>E('div',{class:'v6-line'},text('span',k),text('strong',n+' tracks')))):null,
        d.metadata.length||Object.keys(d.extra).length||Object.keys(d.missing).length?E('section',{class:'v75-issue-block'},text('h4',kind==='split albums'?'Conflicting release IDs':'Metadata'),d.metadata.length?v6Table(['Tag','Current','Suggested','Tracks'],d.metadata.map(x=>[x.field,x.before,x.after,x.tracks])):null,...Object.entries(d.extra).map(([k,n])=>text('p','Remove '+k+' · '+n+' tracks','meta')),...Object.entries(d.missing).map(([k,n])=>text('p','Missing '+k+' · '+n+' tracks (review individually)','meta'))):null,
        d.quality.length?E('section',{class:'v75-issue-block'},text('h4','Audio quality'),v6Table(['Format','Bitrate (kbps)','Tracks'],d.quality.map(x=>[x.format,x.bitrate,x.tracks]))):null,
        Object.keys(d.manual).length?E('section',{class:'v75-issue-block'},text('h4','Manual review'),...Object.entries(d.manual).map(([k,n])=>text('p',k+' · '+n+' findings','meta')),btn('Open affected '+(artist?'songs':'albums'),()=>{const sc=groupScope(g);scopeTo(sc.artist,sc.album)})):null,
        d.samples.length?E('details',{},text('summary','Example affected files'),...d.samples.map(x=>E('div',{class:'v71-log'},text('strong',x.path,'v7-path'),text('p',x.detail,'meta')))):null)
    }catch(e){loaded=false;clear(body,msg(e.message,true))}});return panel
  }
  function groupActions(g){
    const {artist:a,album:b}=groupScope(g),opts=v78Actions(Object.keys(g.kinds||{}),{group:true});
    opts[0]=['suggested','Apply safe suggestions'];opts.unshift(['','Fix group…']);
    const menu=choice('Fix group for '+g.name,opts,'');
    const go=btn('Apply',e=>busy(e.currentTarget,async()=>{const choice=menu.value;menu.value='';if(!choice)return;
      if(choice==='genre')return chooseGroupGenre(g);
      if(choice==='edit')return groupEdit(a,b);
      if(choice==='review')return scopeTo(a,b);
      if(choice==='export')return exportFindings(groupPayload(g));
      if(choice==='select')return selectGroups([g.path],true);
      if(choice==='dismiss')return submit(groupPayload(g),'dismiss',true);
      if(!conf.write_enabled)throw Error('Music library writes are disabled.');
      return submit({...groupPayload(g),operation:choice==='suggested'?'':choice,...(choice.startsWith('singles_')?{move_singles:['singles_folder','singles_both'].includes(choice)}:{})},'fix',true)
    }),'',true);
    menu.onchange=()=>{go.disabled=!menu.value||(!conf.write_enabled&&!['review','export','select','dismiss'].includes(menu.value))};
    return E('div',{class:'actions v75-group-actions'},btn(artist?'Open album':'Open artist',()=>scopeTo(a,b),'primary'),v11ActionControl(menu),go);
  }
  function groupCard(g){
    const symbol=E('div',{class:'v73-folder-symbol'},artist?'▤':'♫');
    const ids=groupIds.get(g.path),box=E('input',{type:'checkbox','aria-label':'Select '+g.name,checked:ids?.length?ids.every(checked):allSelected});
    if(ids?.length)box.indeterminate=ids.some(checked)&&!ids.every(checked);
    box.onchange=async()=>{box.disabled=true;try{await selectGroups([g.path],box.checked)}catch(e){toast(e.message,true);renderRows()}finally{box.disabled=false}};
    if(g.artwork){const im=E('img',{src:g.artwork,alt:'',loading:'lazy',onerror:()=>im.remove()});symbol.append(im)}
    return E('article',{class:'v73-group panel v75-group'},E('div',{class:'v75-group-head'},E('div',{class:'v73-group-title'},box,symbol,E('div',{},text('h3',g.name),text('p',g.songs.toLocaleString()+' songs · '+g.issues.toLocaleString()+' issues','meta'),E('div',{class:'v75-kind-chips'},...issueLabels(g)))),groupActions(g)),g.genre_summary?.length?E('div',{class:'v75-genre-values'},...g.genre_summary.map(x=>text('span',x.label+' · '+x.tracks,'meta'))):null,breakdown(g))
  }
  function renderScope(){
    clear(scopeNav,btn('All artists',()=>scopeTo()),artist?btn(artist,()=>scopeTo(artist),'',false):null,album?text('strong',album.split('/').pop()):null,artist?btn('Edit '+(album?'album':'artist')+' tags',()=>groupEdit(artist,album),'',!conf.write_enabled):null);
  }
  function renderRows(){
    const items=rows.map(r=>{
      const tag=r.tags||{},suggested=r.suggested||{},isSingle=r.kind==='missed singles',isGenre=['incorrect genres','missing genres','inconsistent genres'].includes(r.kind),wasQueued=pending.has(r.id);
      const canClear=isGenre&&(r.suggested_clear||[]).includes('genre')&&conf?.genre_strip_unresolved;const needsGenre=isGenre&&!suggested.genre&&!canClear&&r.repairable;
      const approved=isGenre&&r.repairable?choice('Approved genre for '+r.path,[['','Choose approved genre'],...(conf?.genres||[])],suggested.genre||''):null;
      const doMove=isSingle&&move.checked&&r.single_reason!=='tagged outside multi-file folder'&&(r.single_move??r.path.split('/').slice(-2,-1)[0]?.toLowerCase()!=='singles');
      const eligible=r.repairable&&(['metadata','incorrect genres','missing genres','inconsistent genres','missed singles','split albums'].includes(r.kind))&&(Object.keys(suggested).length||r.remove?.length||needsGenre||canClear||r.single_group)&&r.single_reason!=='tagged outside multi-file folder';
      const proposed=Object.entries(suggested).filter(([k,val])=>tag[k]!==val);
      const yes=btn('Yes, fix',e=>busy(e.currentTarget,()=>submit({ids:[r.id],genre:approved?.value||'',operation:approved?.value?'genre':'',move_singles:move.checked,learn_genre:learn.checked},'fix',false,[r.id])),'primary',wasQueued||!conf?.write_enabled||!eligible||needsGenre);
      if(approved)approved.onchange=()=>{yes.disabled=(!approved.value&&!canClear)||!conf?.write_enabled||wasQueued};
      return E('article',{class:'v7-issue v72-issue'+(checked(r.id)?' v72-checked':'')},
        E('div',{class:'v7-issue-top'},E('input',{type:'checkbox',checked:checked(r.id),disabled:wasQueued,'aria-label':'Select '+r.path,onchange:e=>{change(r.id,e.target.checked);e.target.closest('article').classList.toggle('v72-checked',e.target.checked)}}),v6Flag(r.kind),wasQueued?v6Flag('Queued'):null),
        text('p',r.path,'v7-path'),text('p',r.detail,'muted'),r.genre_source?text('small','Suggestion: '+r.genre_source,'meta'):null,
        proposed.length?E('div',{class:'v72-diff'},...proposed.map(([key,val])=>E('div',{class:'v72-diff-row'},text('small',key==='albumartist'?'Album artist':key,'meta'),text('span',tag[key]||'Missing','v72-before'),text('span','→','meta'),text('strong',val,'v72-after')))):null,
        canClear?text('p','Unresolved genre → no genre (assign later in Missing genres).','meta'):null,r.single_group?text('p','Remove conflicting album IDs and retired Requestarr IDs. Preserve recording IDs and dates.','meta'):null,
        r.remove?.length?text('p','Remove extra tags: '+r.remove.join(', '),'meta'):null,
        doMove&&eligible?E('div',{class:'v72-destination'},text('small','Move to','meta'),text('strong',r.path.split('/')[0]+'/Singles/'+r.path.split('/').pop(),'v7-path')):null,
        approved?E('div',{class:'v72-unknown'},text('small','Current genre: '+(r.genre_values?.join(' + ')||tag.genre||'Missing'),'meta'),approved):null,
        r.quality?text('p',r.quality.format+' · '+r.quality.bitrate+' kbps','meta'):null,
        !eligible?text('p','Manual review required; no automatic repair is available.','help'):null,
        E('div',{class:'actions'},eligible?yes:null,btn('No, dismiss',e=>busy(e.currentTarget,()=>submit({ids:[r.id]},'dismiss',false,[r.id])),'',wasQueued),btn(r.kind==='duplicates'?'Compare duplicates':'Edit details',()=>{const host=E('div',{},skeleton());v5Dialog('File details',host);v7Edit(r.path,r,host,()=>{load();})})));
    });
    renderScope();
    const songs=new Map();
    rows.forEach((r,i)=>{if(!songs.has(r.path))songs.set(r.path,[]);songs.get(r.path).push(items[i])});
    const content=album?[...songs].map(([path,cards])=>E('div',{class:'v73-song-group'},E('div',{class:'v73-song-header'},text('strong',path.split('/').pop()),text('span',cards.length+' issue'+(cards.length===1?'':'s'),'meta')), ...cards)):
      groups.map(groupCard);
    clear(list,...content,!content.length?msg('No matching issues. Run a library scan or change the filters.'):null,E('div',{class:'actions'},btn('Previous',()=>{offset=Math.max(0,offset-limit);load()},'',offset===0),text('span',groupTotal?Math.min(offset+1,groupTotal)+'–'+Math.min(offset+limit,groupTotal)+' of '+groupTotal.toLocaleString()+' '+(album?'songs':artist?'albums':'artists'):'0 results','meta'),btn('Next',()=>{offset+=limit;load()},'',offset+limit>=groupTotal)));
  }
  let lastMetrics='',folderCount=null;
  function renderMetrics(counts){
    const key=JSON.stringify([counts,folderCount,kind]);if(key===lastMetrics)return;lastMetrics=key;
    const disabled=v13Disabled(conf);
    clear(metrics,E('div',{class:'v7-issue-categories'},...([['','All issues'],...v7Kinds]).filter(([k])=>!disabled[k]).map(([k,label])=>btn(label+' · '+(k?counts[k]||0:Object.values(counts).reduce((a,b)=>a+b,0)).toLocaleString(),()=>{kind=k;offset=0;reset();globalAction.value='';load()},kind===k?'v7-selected':''))));
    if(conf.empty_folders){if(folderCount==null)v10FolderChip(metrics.firstChild);else metrics.firstChild.append(btn('Empty folders · '+v10Fmt(folderCount),v10FoldersDialog))}
  }
  async function load(){
    const seq=++serial;
    clear(groupSwitch,btn('By artist',()=>toggleMode('artist'),groupMode==='artist'?'primary':''),btn('By cause',()=>toggleMode('cause'),groupMode==='cause'?'primary':''));
    if(groupMode==='cause'){
      try{const d=await api('/v13/causes?'+new URLSearchParams({kind,q:filter.value,artist,album,offset}));if(view!=='fixes'||seq!==serial)return;renderMetrics(d.counts);renderScope();clear(list,v13CauseCards(d,conf,{q:filter.value,artist,album},{submit,edit:bulkEdit,export:exportFindings,reload:load}),E('div',{class:'actions'},btn('Previous',()=>{offset=Math.max(0,offset-30);load()},'',offset===0),text('span',d.total+' causes · '+d.findings+' findings','meta'),btn('Next',()=>{offset+=30;load()},'',offset+30>=d.total)));}catch(e){clear(list,msg(e.message,true))}return;
    }
    try{const d=await api('/v73/groups?'+new URLSearchParams({kind,q:filter.value,artist,album,offset:String(offset)}));if(view!=='fixes'||seq!==serial)return;
      total=d.total;groupTotal=d.group_total;limit=d.limit;
      const before=globalAction.value,opts=v78Actions(kind?[kind]:v7Kinds.map(x=>x[0]).filter(k=>!v13Disabled(conf)[k]));
      clear(globalAction,...opts.map(([value,label])=>E('option',{value},label)));globalAction.value=opts.some(x=>x[0]===before)?before:'';
if(offset>=groupTotal&&offset>0){offset=Math.max(0,Math.floor((groupTotal-1)/limit)*limit);return load()}rows=d.rows;groups=d.groups;
      renderMetrics(d.counts);
      updateToolbar();renderRows();
    }catch(e){if(view==='fixes')clear(list,msg(e.message,true))}
  }
  async function loadStatus(){
    if(loading)return;loading=true;
    try{const [d,jobs]=await Promise.all([api('/v7/status'),api('/v72/jobs-summary')]);if(view!=='fixes')return;clear(status,v7Progress(d));scanSummary.textContent='Library scan: '+(d.status||'Not scanned')+' · '+v10Fmt(d.indexed||0)+' indexed files'+(d.status==='running'?' · '+(d.phase||'working'):'');folderCount=d.empty_folder_count??null;if(conf)renderMetrics(d.counts||{});let changed=false;
      for(const [id,jid] of pending){const job=jobs.find(x=>x.id===jid);if(job&&!['running','queued'].includes(job.status)){pending.delete(id);changed=true}}
      const key=jobs.slice(0,30).map(x=>x.id+':'+x.status).join('|');if(d.finished!==last||changed||lastJobs!==key){last=d.finished;lastJobs=key;await load()}
    }catch(e){if(view==='fixes')clear(status,msg(e.message,true))}finally{loading=false}
  }
  clear(main,v6Heading('Library Fixes','Review issues by artist or by the underlying cause. Apply repairs to an entire matching group.'),E('div',{class:'actions'},v7Action('Scan library',async()=>{await api('/v7/scan',{full:false});toast('Scan queued');loadStatus()}),btn('Automatic Tagger',()=>show('tagger')),btn('File Explorer',()=>show('files')),btn('Job Queue',()=>show('jobs')),btn('Tagger Activity & Undo',()=>show('tagactivity')),btn('Refresh',()=>{loadStatus();load()}),btn('Dismissed issues',v71Dismissed)),scanDetails,scanOptions,metrics,scopeNav,groupSwitch,
    E('div',{class:'v72-toolbar'},filter,bulkControls),repairNotice,list);
    clear(bulkControls,E('div',{class:'actions'},all,page,none,selectedText),E('div',{class:'v76-bulk-action'},E('div',{class:'field'},text('span','Bulk repair action'),v11ActionControl(globalAction)),fixAll),text('p','Actions apply to selected findings or all matching results. Normalize artist removes enabled extra identities and contributor credits. No confirmation popup.','help'),E('div',{class:'v72-bulk-options'},E('label',{class:'field'},'Approved genre (override for Choose genre; fallback otherwise)',genre),E('label',{class:'v7-switch'},text('span','Move confirmed singles into Singles'),move)),E('label',{class:'v7-switch'},text('span','Learn exact source genres from these corrections'),learn),E('div',{class:'actions'},fix,dismiss));
  let delay;filter.oninput=()=>{reset();offset=0;clearTimeout(delay);delay=setTimeout(load,200)};
  try{conf=await api('/v7/settings');if(view!=='fixes')return;learn.checked=conf.learn_genre_corrections;clear(genre,E('option',{value:''},'Use configured genre resolution policy'),...conf.genres.map(x=>E('option',{value:x},x)));renderOptions();await loadStatus();if(view==='fixes')timer=setInterval(loadStatus,4000)}catch(e){clear(list,msg(e.message,true))}
}
async function v7Files(){
  const list=E('div',{},skeleton()),editor=E('section',{class:'panel v7-editor'},text('h2','File details'),text('p','Select an audio file to edit its metadata.','help')),filter=E('input',{type:'search',placeholder:'Filter current folder','aria-label':'Filter files'}),crumb=E('div',{class:'actions'});let path='',offset=0,seq=0;
  clear(main,v6Heading('File Explorer','Browse only your mounted music library.'),E('div',{class:'filterbar'},filter,btn('Library root',()=>{path='';offset=0;load()}),btn('Library Fixes',()=>show('fixes'))),crumb,E('div',{class:'v7-fix-layout'},list,editor));
  async function load(){const n=++seq;try{const d=await api('/v7/files?path='+encodeURIComponent(path)+'&q='+encodeURIComponent(filter.value)+'&offset='+offset);if(n!==seq||view!=='files')return;clear(crumb,btn('Back',()=>{path=d.parent;offset=0;load()},'',!path),text('strong',path||'Music library','v7-path'));clear(list,...d.rows.map(r=>E('div',{class:'v7-file-row'},text('span',r.type==='folder'?'▤':'♫','v7-file-icon'),E('div',{},text('strong',r.name),r.size?text('small',v7Size(r.size),'meta'):null),btn(r.type==='folder'?'Open':'Edit',()=>{if(r.type==='folder'){path=r.path;offset=0;filter.value='';load()}else{v7Edit(r.path,null,editor);if(innerWidth<900)editor.scrollIntoView({block:'start'})}}))),!d.rows.length?msg('No audio or folders found.'):null,E('div',{class:'actions'},btn('Previous',()=>{offset=Math.max(0,offset-100);load()},'',!offset),text('span',d.total+' items','meta'),btn('Next',()=>{offset+=100;load()},'',offset+100>=d.total)))}catch(e){clear(list,msg(e.message,true))}}filter.oninput=()=>{offset=0;load()};await load()
}
async function v7Jobs(){
  const box=E('div',{},skeleton());clear(main,v6Heading('Job Queue','Track scans, repairs, quarantines and undo operations.'),E('div',{class:'actions'},btn('Refresh',()=>load()),btn('Library Fixes',()=>show('fixes')),btn('Automatic Tagger',()=>show('tagger'))),box);
  async function load(){try{const d=await api('/v7/jobs');if(view!=='jobs')return;clear(box,...d.map(j=>E('article',{class:'panel v7-issue'},E('div',{class:'v6-service-top'},text('h3',j.body?.genre_label?'Genre: '+j.body.genre_label+' → '+j.body.target:j.kind),v6Flag(j.paused?'Paused':j.status)),text('p',j.actor+' · '+v6Time(j.created),'meta'),j.body?.items?text('p',j.body.items.length+' reviewed files','meta'):j.body?.total!=null?text('p',j.body.total+' selected operations · '+(j.body.skipped||0)+' left for review','meta'):null,j.progress?E('div',{class:'v71-scan-progress'},text('strong',j.progress.done+' / '+j.progress.total+' checked'),E('progress',{value:j.progress.done,max:Math.max(1,j.progress.total),'aria-label':'Bulk repair progress'}),text('p',(j.progress.succeeded-(j.progress.staged||0))+' completed · '+(j.progress.staged||0)+' staged for Navidrome · '+j.progress.failed+' failed · '+(j.progress.moved||0)+' moved · '+Math.max(0,j.progress.total-j.progress.done)+' not attempted','meta'),j.progress.rate!=null?E('div',{class:'v6-metrics'},v6Stat('Files / sec',j.progress.rate),v6Stat('ETA',j.progress.eta==null?'—':Math.ceil(j.progress.eta/60)+' min'),v6Stat('Workers',j.progress.workers||1)):null):j.status==='running'?E('progress',{'aria-label':'Job running'}):null,j.kind==='scan'&&j.results?.[0]?.message?msg(j.results[0].message):null,j.message?msg(j.message,true):null,j.errors?.length?E('details',{open:j.status==='failed'},text('summary',j.errors.length+' recorded errors'),...j.errors.map(e=>msg((e.path?e.path+' · ':'')+e.error,true))):null,j.retry_available?btn('Retry failed / unattempted files',e=>busy(e.currentTarget,async()=>{const p=await api('/v75/retry-preview',{id:j.id});if(!p.id)throw Error('No unchanged eligible files remain. Review Library Fixes.');await api('/v72/apply',{id:p.id,confirm:true});toast('Retry queued');load()}),'primary'):null,j.results?.length?text('p',j.kind==='scan'?(j.results[0].files||0)+' files checked · '+(j.results[0].repaired||0)+' repaired':j.results.length+' completed operation(s)','meta'):null,j.status==='running'&&j.kind==='bulk fix'?btn(j.paused?'Resume job':'Pause after active files',e=>busy(e.currentTarget,async()=>{await api('/v76/job-pause',{id:j.id,pause:!j.paused});load()})):null,(j.status==='queued'||j.status==='running'&&['scan','bulk fix','bulk dismiss','folder cleanup'].includes(j.kind))?v7Action(j.status==='running'?'Stop job safely':'Cancel job',async()=>{await api('/v7/jobs/cancel',{id:j.id});load()}):null)),!d.length?msg('No maintenance jobs yet.'):null)}catch(e){clear(box,msg(e.message,true))}}
  await load();if(view==='jobs')timer=setInterval(load,2500)
}
async function v7Artwork(){
  const top=E('div',{},skeleton()),box=E('div',{},skeleton()),filter=E('input',{type:'search',placeholder:'Find an artist','aria-label':'Filter artwork'}),kind=choice('Artwork status',[['','All artists'],['missing','Missing'],['not checked','Not checked'],['available','Available']],'');
  let offset=0,seq=0;clear(main,v6Heading('Artwork Manager','Resolve artist photographs and release covers, with persistent caching.'),E('div',{class:'actions'},v7Action('Refresh missing local artists',async()=>{const d=await api('/v7/artwork/retry',{all_missing:true});toast(d.requested+' artists requested for artwork refresh');load()}),btn('Refresh status',()=>load()),btn('Provider settings',()=>show('tagger'))),top,E('div',{class:'filterbar'},filter,kind),box);
  async function upload(a){
    const input=E('input',{type:'file',accept:'image/jpeg,image/png,image/webp','aria-label':'Choose artwork image'}),preview=E('img',{class:'v7-upload-preview',alt:'Artwork preview',hidden:true}),crop=E('input',{type:'checkbox',checked:false}),dlg=v5Dialog('Upload artwork for '+a.name,input,E('label',{class:'v4-check'},crop,' Center-crop to a square'),preview,msg('Your approved image is locked until you unlock it.'),v7Action('Save artwork',async()=>{
      const file=input.files[0];if(!file||file.size>8*1024*1024)throw Error('Choose a JPEG, PNG or WebP below 8 MB.');
      const src=await dataURL(file);const im=new Image();im.src=src;await im.decode();const canvas=document.createElement('canvas'),side=Math.min(im.width,im.height),w=crop.checked?side:im.width,h=crop.checked?side:im.height,scale=Math.min(1,800/Math.max(w,h));canvas.width=Math.round(w*scale);canvas.height=Math.round(h*scale);canvas.getContext('2d').drawImage(im,(im.width-w)/2,(im.height-h)/2,w,h,0,0,canvas.width,canvas.height);
      await api('/v7/artwork/upload',{mid:a.mid,name:a.name,image:canvas.toDataURL('image/jpeg',0.9).split(',')[1]});dlg.close();toast('Artwork saved and locked');metaReady.delete(a.mid);load()
    }));
    const dataURL=f=>new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(r.result);r.onerror=reject;r.readAsDataURL(f)});
    input.onchange=async()=>{if(input.files[0]&&input.files[0].size<=8*1024*1024){preview.src=await dataURL(input.files[0]);preview.hidden=false}}
  }
  async function load(){const n=++seq;try{const d=await api('/v7/artwork?q='+encodeURIComponent(filter.value)+'&status='+encodeURIComponent(kind.value)+'&offset='+offset);if(n!==seq||view!=='artwork')return;clear(top,E('div',{class:'v6-metrics'},v6Stat('Artwork cached',d.counts.available),v6Stat('Missing',d.counts.missing),v6Stat('Not checked',d.counts['not checked']),v6Stat('Queued',d.queued)),!d.fanart_key_set?msg('Fanart.tv needs an optional FANART_API_KEY. Other sources work without it.'):null);
    clear(box,E('div',{class:'v7-art-grid'},...d.rows.map(a=>E('article',{class:'panel v7-art-card'},E('img',{src:a.image||artPath(a.mid),alt:a.name+' artwork',loading:'lazy',onerror:e=>{e.target.onerror=null;e.target.src=artPath(a.mid)}}),text('h3',a.name||a.mid),v6Flag(a.queued?'queued':a.status),text('p',a.source||'Using generated artwork','meta'),a.credit?text('small',a.credit+' '+(a.license||''),'meta'):null,a.locked?text('small','Manual artwork locked','meta'):null,E('details',{},text('summary','Provider diagnostics'),...(a.attempts||[]).map(t=>E('div',{class:'v6-line'},text('strong',t.provider),E('div',{},text('span',t.status,'meta'),t.detail?text('small',t.detail,'muted'):null))),!(a.attempts||[]).length?text('p','No provider attempts recorded yet.','help'):null),E('div',{class:'actions'},btn('Retry',e=>busy(e.currentTarget,async()=>{await api('/v7/artwork/retry',{mid:a.mid});toast('Artwork retry queued');load()}),'',!!a.locked),btn('Upload',()=>upload(a),'primary'),a.image?btn('Publish to library',e=>busy(e.currentTarget,async()=>{if(!confirm('Create an artist.jpg file in the verified artist folder? Existing artwork will not be overwritten.'))return;await api('/v7/artwork/publish',{mid:a.mid,confirm:true});toast('Artist image saved to library; rescan Navidrome.')})):null,a.locked?btn('Unlock',e=>busy(e.currentTarget,async()=>{if(!confirm('Allow providers to replace this manual artwork?'))return;await api('/v7/artwork/unlock',{mid:a.mid});load()})):null)))),!d.rows.length?msg('No matching artists. Search and discover artists to populate the artwork cache.'):null,E('div',{class:'actions'},btn('Previous',()=>{offset=Math.max(0,offset-30);load()},'',!offset),text('span',d.total+' artists','meta'),btn('Next',()=>{offset+=30;load()},'',offset+30>=d.total)))}catch(e){clear(box,msg(e.message,true))}}
  filter.oninput=kind.onchange=()=>{offset=0;load()};await load();if(view==='artwork')timer=setInterval(load,7000)
}

refresh().catch(e=>clear(main,msg(e.message,true)));

// A separate, indexed file-oriented editor; check the fields you want to change.
async function v76MetadataEditor(){
  const fieldsList=[['title','Title'],['artist','Artist'],['albumartist','Album artist'],['album','Album'],['genre','Genre'],['date','Year / date'],['tracknumber','Track number'],['discnumber','Disc number'],['composer','Composer'],['comment','Comment'],['grouping','Grouping'],['copyright','Copyright'],['bpm','BPM'],['language','Language'],['isrc','ISRC'],['lyricist','Lyricist'],['conductor','Conductor'],['organization','Label / organization'],['originaldate','Original date'],['description','Description'],['compilation','Compilation'],['encodedby','Encoded by'],['mood','Mood'],['version','Version'],['catalognumber','Catalog number'],['barcode','Barcode']];
  const search=E('input',{type:'search',placeholder:'Filter artist, album, song or path','aria-label':'Search music metadata'}),list=E('div',{},skeleton()),edit=E('div',{},msg('Select a track to inspect its tags, or select multiple tracks to edit shared fields.')),selectionText=text('strong','0 selected'),status=E('div',{}),rawBox=E('div',{}),scope=E('div',{class:'actions'});
  let data=null,selected=new Map(),excluded=new Set(),all=false,offset=0,seq=0,delay,current=null,editorSeq=0,fields={},base={},writeEnabled=false,activeFile=null,rawFields={},editorJobs=new Set(),jobPolling=false;
  const normalize=E('input',{type:'checkbox','aria-label':'Normalize selected artist identities'}),sort=choice('Sort metadata files',[['path','Folder / filename'],['title','Title'],['artist','Artist'],['album','Album'],['genre','Genre']],'path');
  const save=btn('Save selected tags',e=>busy(e.currentTarget,async()=>{
    const changes={},clearFields=[],rawEdits={};for(const [k,x] of Object.entries(rawFields))if(x.enable.checked)rawEdits[k]=x.input.value;if(Object.keys(rawEdits).length&&(all||selected.size!==1||!selected.has(current)))throw Error('Raw tags can only be edited for the open file.');
    for(const [k,{enable,input}] of Object.entries(fields))if(enable.checked){if(input.value.trim())changes[k]=input.value.trim();else clearFields.push(k)}
    if(!Object.keys(changes).length&&!clearFields.length&&!normalize.checked&&!Object.keys(rawEdits).length)throw Error('Check at least one field to change.');
    const payload={files:[...selected.values()].map(x=>({path:x.path,signature:x.signature})),all,exclude:[...excluded],q:search.value,changes,clear:clearFields,raw_edits:rawEdits,normalize:normalize.checked};
    const p=await api('/v76/editor-plan',payload);
    if(!p.id){toast('No eligible metadata changes.');return}

    const job=await api('/v72/apply',{id:p.id,confirm:true});editorJobs.add(job.id);clear(status,msg(p.eligible.toLocaleString()+' files queued · '+p.skipped+' unchanged / skipped.'),btn('View job queue',()=>show('jobs')));toast('Metadata repair queued');normalize.checked=false;for(const f of [...Object.values(fields),...Object.values(rawFields)])f.enable.checked=false;update();
  }),'primary',true);
  function update(){
    const n=all?Math.max(0,(data?.total||0)-excluded.size):selected.size;
    selectionText.textContent=n.toLocaleString()+' selected'+(all?' across all matching pages':'');
    save.disabled=!n||!writeEnabled;
    for(const el of list.querySelectorAll('input[data-path]'))el.checked=all?!excluded.has(el.dataset.path):selected.has(el.dataset.path);
  }
  function renderFields(f=null){
    fields={};base={};rawFields={};let nodes=[];
    for(const [k,label] of fieldsList){
      const values=f?.values?.[k]||[],val=values[0]||'',allowed=!f||f.editable.includes(k),input=k==='genre'?choice(label,[['','Clear genre'],...(data?.genres||[])],(data?.genres||[]).includes(val)?val:''):E('input',{'aria-label':label,value:val,placeholder:'Leave unchanged unless checked'}),enable=E('input',{type:'checkbox',checked:false,disabled:!allowed,'aria-label':'Edit '+label});
      input.disabled=!allowed;input.oninput=()=>{enable.checked=true;update()};input.onchange=()=>{enable.checked=true;update()};fields[k]={enable,input};base[k]=val;
      nodes.push(E('div',{class:'v76-tag-field'},E('label',{class:'v76-tag-label'},enable,text('span',label)),input,values.length>1?text('small','Current: '+values.join(' + '),'meta'):null,k==='genre'&&val&&!(data?.genres||[]).includes(val)?text('small','Current unapproved genre: '+val,'meta'):null));
    }
    clear(edit,E('div',{class:'v6-service-top'},text('h2','Metadata'),f?btn('Refresh file',()=>openFile({path:f.path,signature:f.signature},false)):null),f?text('p',f.path,'v7-path'):text('p','Set only the tags you want to apply across selected files.','help'),f?text('p',f.format+' · '+(f.lossless?'Lossless':f.bitrate+' kbps')+' · '+v7Size(f.size),'meta'):null,text('p','Check a field to replace it. A checked empty field clears that tag. Unchecked fields stay unchanged.','help'),...nodes.slice(0,8),E('details',{},text('summary','Additional metadata'),...nodes.slice(8)),E('label',{class:'v7-switch'},text('span','Normalize artist and album artist from folder; remove extra artist IDs'),normalize),save,rawBox);
    clear(rawBox,f?E('details',{},text('summary','All raw tags ('+f.raw.length+')'),text('p','Supported custom text tags can be edited for this file. Binary tags, approved genre fields and MusicBrainz IDs are protected here.','help'),...f.raw.map(x=>{if(!x.editable)return E('div',{class:'v71-log'},text('strong',x.key,'v7-path'),text('p',x.value,'meta'));const enable=E('input',{type:'checkbox','aria-label':'Edit raw '+x.key}),input=E('input',{value:x.value,'aria-label':'Raw '+x.key});input.oninput=()=>enable.checked=true;rawFields[x.key]={enable,input};return E('div',{class:'v76-tag-field'},E('label',{class:'v76-tag-label'},enable,text('span',x.key,'v7-path')),input)})):null);
    update();
  }
  async function openFile(row,choose=true){
    if(choose){all=false;excluded.clear();selected.clear();selected.set(row.path,row);update()}
    const n=++editorSeq;current=row.path;activeFile=null;clear(edit,skeleton());
    try{
      const f=await api('/v76/editor-file?path='+encodeURIComponent(row.path));
      if(view!=='metadata'||n!==editorSeq)return;
      activeFile=f;writeEnabled=!!f.write_enabled; // keep indexed signature from the selection; stale files require refreshing library index
      renderFields(f);
      if(innerWidth<900)edit.scrollIntoView({block:'start'});
    }catch(e){if(n===editorSeq)clear(edit,msg(e.message,true),btn('Edit selected as a group',()=>renderFields()))}
  }
  function renderRows(){
    const rows=data?.rows||[];
    clear(list,E('div',{class:'v76-table-wrap'},E('table',{class:'v76-file-table'},E('thead',{},E('tr',{},...['','Title / file','Artist','Album','Genre','Year','Track','Format'].map(k=>E('th',{},k)))),E('tbody',{},...rows.map(r=>{
      const tags=r.tags||{},check=E('input',{type:'checkbox','aria-label':'Select '+r.path,'data-path':r.path,checked:all?!excluded.has(r.path):selected.has(r.path),disabled:!r.editable});
      check.onchange=()=>{if(all){if(check.checked)excluded.delete(r.path);else excluded.add(r.path)}else if(check.checked)selected.set(r.path,r);else selected.delete(r.path);update()};
      return E('tr',{class:current===r.path?'v76-current':''},E('td',{},check),E('td',{},btn(tags.title||r.path.split('/').pop(),()=>openFile(r),'v76-track-link'),text('small',r.path.split('/').pop(),'meta'),text('small',r.values?.genre?.join(' + ')||'No genre','meta v76-mobile-genre')),E('td',{},tags.artist||'—'),E('td',{},tags.album||'—'),E('td',{},r.values?.genre?.join(' + ')||'—'),E('td',{},tags.date||'—'),E('td',{},tags.tracknumber||'—'),E('td',{},r.format||'—'))
    })))),!rows.length?msg('No matching indexed audio. Run a library scan if needed.'):null,E('div',{class:'actions'},btn('Previous',()=>{offset=Math.max(0,offset-100);load()},'',!offset),text('span',data.total.toLocaleString()+' indexed files · '+(rows.length?offset+1:0)+'–'+(offset+rows.length),'meta'),btn('Next',()=>{offset+=100;load()},'',offset+100>=data.total)));
    update()
  }
  async function load(){
    const n=++seq;try{const d=await api('/v76/editor-files?'+new URLSearchParams({q:search.value,offset:String(offset),sort:sort.value}));if(n!==seq||view!=='metadata')return;data=d;writeEnabled=d.write_enabled;renderRows();if(!Object.keys(fields).length)renderFields()}catch(e){if(n===seq)clear(list,msg(e.message,true))}
  }
  sort.onchange=()=>{offset=0;load()};search.oninput=()=>{clearTimeout(delay);delay=setTimeout(()=>{all=false;excluded.clear();selected.clear();offset=0;current=null;editorSeq++;renderFields();load()},250)};
  clear(main,v6Heading('Metadata Editor','Browse indexed music, inspect tags, edit a track or apply selected fields to multiple files.'),E('div',{class:'filterbar v76-editor-tools'},search,sort,btn('Refresh library index',e=>busy(e.currentTarget,async()=>{await api('/v7/scan',{full:false});toast('Incremental scan queued')})),btn('Refresh list',()=>load()),btn('Library Fixes',()=>show('fixes'))),status,E('div',{class:'v76-editor-layout'},E('section',{class:'panel v76-editor-form'},edit),E('section',{class:'panel v76-files-panel'},E('div',{class:'actions'},btn('Select page',()=>{if(all){for(const r of data?.rows||[])excluded.delete(r.path)}else for(const r of data?.rows||[])if(r.editable)selected.set(r.path,r);update()}),btn('Select all matching',()=>{all=true;excluded.clear();selected.clear();update()}),btn('Clear selection',()=>{all=false;excluded.clear();selected.clear();update()}),btn('Edit selection',()=>renderFields()),selectionText),list)));
  await load();
  if(view==='metadata')timer=setInterval(async()=>{if(jobPolling||!editorJobs.size||view!=='metadata')return;jobPolling=true;try{const jobs=await api('/v72/jobs-summary');let refresh=false;for(const id of [...editorJobs]){const j=jobs.find(x=>x.id===id);if(j&&!['queued','running'].includes(j.status)){editorJobs.delete(id);refresh=true;clear(status,msg('Metadata job '+j.status+'. Refresh or reselect files before additional edits.'),btn('Job Queue',()=>show('jobs')))}}if(refresh)await load()}catch(e){clear(status,msg(e.message,true))}finally{jobPolling=false}},2500);
}
