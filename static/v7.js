// V0.7: native metadata engine, unified repair workspace and artwork controller.
const v7Admin=[['stack','Music Stack','▣'],['wanted','Wanted management','☷'],['tagger','Automatic Tagger','♫'],['tagactivity','Tagger Activity','≋'],['fixes','Library Fixes','!'],['files','File Explorer','▤'],['artwork','Artwork Manager','▧'],['health','Library health','♡'],['jobs','Job Queue','≋'],['rules','Automation rules','⚙'],['activity','System activity','↗'],['logs','System logs','▧'],['admin','Administration','♙'],['settings','Settings','⚙'],['connections','Connections','⌁']];
const v7Map={tagger:v7Tagger,fixes:v7Fixes,files:v7Files,artwork:v7Artwork,jobs:v7Jobs};
const v7OldShow=show;
show=function(id){
  if(id==='issues'||id==='singles')id='fixes';
  if(!boot.user?.admin&&(v7Admin.some(a=>a[0]===id)))id='discover';
  if(v7Map[id]){stopTimer();view=id;renderNav();window.scrollTo(0,0);v7Map[id]();return}
  v7OldShow(id);
};
function v7Group(label,items){
  const key='mr-nav-'+(boot.user?.name||'')+'-'+label;
  const open=localGet(key,true)||items.some(x=>x[0]===view);
  const group=E('div',{class:'v7-navgroup'},...items.map(x=>v6NavRow(...x)));group.hidden=!open;
  const b=btn(label+' '+(open?'⌄':'›'),()=>{group.hidden=!group.hidden;localSet(key,!group.hidden);b.setAttribute('aria-expanded',String(!group.hidden));b.textContent=label+' '+(!group.hidden?'⌄':'›')},'v7-group-title');b.setAttribute('aria-expanded',String(open));
  nav.append(b,group);
}
renderNav=function(){
  clear(nav);document.body.classList.toggle('v6-signed-in',!!boot.user);account.textContent=boot.user?.name||'';navToggle.hidden=!boot.user;nav.classList.remove('v5-open');navToggle.setAttribute('aria-expanded','false');
  const compact=!!boot.user&&localGet('mr-sidebar-compact',false);document.body.classList.toggle('v7-compact',compact);
  if(!boot.user)return;
  nav.append(v6NavRow('search','Search','⌕',globalSearch),btn(compact?'Expand sidebar':'Collapse sidebar',()=>{localSet('mr-sidebar-compact',!compact);renderNav()},'v7-collapse'));
  v7Group('Library',v6NavItems.filter(a=>['discover','explore','collection','watchlist','calendar'].includes(a[0])));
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
const v7Kinds=[['missed singles','Missed singles'],['incorrect genres','Incorrect genres'],['duplicates','Duplicates'],['metadata','Metadata'],['low quality','Low quality'],['corrupted audio','Corrupted audio'],['missing artwork','Missing artwork']];
const v7Labels={enabled:['Enable automatic tagger','Allow scheduled scans. File writes remain separately controlled.'],auto_apply:['Apply safe metadata rules automatically','Requires write-enabled mount. Preview scans never edit files.'],watch_changes:['Watch new and changed files','Check file signatures about every minute and scan only when audio files change.'],scheduled_scan:['Scheduled scan','Recheck at your chosen interval.'],artist:['Normalize artist','Use the top-level artist folder.'],albumartist:['Normalize album artist','Match the artist folder.'],extra_fields:['Remove extra artist fields','Remove detected artist-list and sort fields.'],remove_mbid:['Remove MusicBrainz tag IDs','Preserve Requestarr’s separate artist identity mapping.'],genre:['Normalize genres','Use your approved genres and mapping rules.'],album_genre_consistency:['Review inconsistent album genres','Suggest the dominant approved genre for outliers, without silently overwriting them.'],genre_from_artist:['Use cached artist genres when tags are blank','Only if all available mapped genre values agree.'],title_cleanup:['Trim track titles','Remove surrounding whitespace only.'],singles:['Detect missed singles','Detect wrong Singles folder placement, wrong album tags, or both.'],auto_singles:['Automatically apply singles consolidation','Moves one-file folders after checking for collisions. Off by default.'],duplicates:['Detect suspected duplicates','Compare artist, title and approximate duration. Manual quarantine only.'],corrupt:['Flag unreadable audio','Inspect file headers; not a full decode test.'],quality:['Check audio quality','Flag lossy tracks below your bitrate threshold.'],missing_art:['Detect missing album artwork','Check local and embedded cover images.'],protect_imports:['Protect active Lidarr imports','Defer edits when queue is active or cannot be verified.'],nav_rescan:['Refresh Navidrome after repair','Request a scan if a valid admin session is available.'],artwork_local:['Local library artwork','Check artist and album files and embedded covers.'],artwork_deezer:['Deezer artwork','Match exact artist and release titles, or a linked artist ID.'],artwork_fanart:['Fanart.tv artwork','Set a Fanart.tv API key in Connections or the environment.'],artwork_caa:['Cover Art Archive','Try release groups and individual releases.']};
function v7Switch(key,s){const n=E('input',{type:'checkbox',checked:s[key],'aria-label':v7Labels[key][0]});return [n,E('label',{class:'v7-switch'},E('span',{},text('strong',v7Labels[key][0]),text('small',v7Labels[key][1],'muted')),n)]}
function v7Progress(s){return E('div',{class:'v7-progress'},E('div',{class:'v6-metrics'},v6Stat('Status',s.status),v6Stat('Files checked',s.files??0,s.indexed?String(s.indexed)+' indexed':''),v6Stat('Changed files',s.changed||0),v6Stat('Issues',s.issues||0),v6Stat('Repaired',s.repaired||0)),s.status==='running'?E('progress',{'aria-label':'Scan running'}):null,text('p',s.current||('Last scan: '+v6Time(s.finished)),'meta'),s.message?msg(s.message,true):null,s.last_deferred?msg('Deferred: '+s.last_deferred):null,!s.mounted?msg('Mount your music dataset at /music.'):null,!s.write_enabled?msg('Read-only mode. Preview and scanning work; modifications require an explicitly writable mount.'):null,s.rescan_pending?msg('Navidrome rescan pending. Sign in as admin and use Request rescan if it has not happened.'):null)}
async function v7Tagger(){
  clear(main,v6Heading('Automatic Tagger','Native metadata rules, safe incremental scans and genre normalization.'),skeleton());
  try{
    const s=await api('/v7/settings');if(view!=='tagger')return;
    const controls={};const group=(title,keys)=>v6Panel(title,...keys.map(k=>{const [n,r]=v7Switch(k,s);controls[k]=n;return r}));
    const interval=E('input',{type:'number',min:5,max:1440,value:s.interval_minutes}),settle=E('input',{type:'number',min:10,max:1440,value:s.settle_minutes}),min=E('input',{type:'number',min:32,max:320,value:s.min_bitrate});
    const genre=E('textarea',{rows:10,'aria-label':'Approved genres'},s.genres.join('\n')),mapping=E('textarea',{rows:10,'aria-label':'Genre mappings'},Object.entries(s.mappings).map(([k,v])=>k+' = '+v).join('\n'));
    const status=E('div',{},skeleton()),save=btn('Save configuration',e=>busy(e.currentTarget,async()=>{
      const map={};for(const line of mapping.value.split('\n').filter(x=>x.trim())){const [from,...to]=line.split('=');if(!from.trim()||!to.join('=').trim())throw Error('Use one source = approved genre mapping per line.');map[from.trim()]=to.join('=').trim()}
      await api('/v7/settings',{...Object.fromEntries(Object.entries(controls).map(([k,n])=>[k,n.checked])),genres:genre.value.split('\n').map(x=>x.trim()).filter(Boolean),mappings:map,interval_minutes:Number(interval.value),settle_minutes:Number(settle.value),min_bitrate:Number(min.value)});toast('Configuration saved');await loadStatus();
    }),'primary');
    const engine=group('Engine and automation',['enabled','auto_apply','watch_changes','scheduled_scan','protect_imports','nav_rescan']);
    const metadata=group('Metadata rules',['artist','albumartist','extra_fields','remove_mbid','genre','genre_from_artist','album_genre_consistency','title_cleanup']);
    const quality=group('File organization and detection',['singles','auto_singles','corrupt']);
    const optional=group('Optional scan checks',['duplicates','quality','missing_art']);
    const art=group('Artwork providers',['artwork_local','artwork_deezer','artwork_fanart','artwork_caa']);
    const task=choice('Tagging task',[['all','All enabled rules'],['genre','Genres only'],['metadata','Metadata only'],['singles','Singles only']],'all');
    async function scan(full,apply){if(apply&&!confirm('Apply the saved automatic rules to eligible files? Original files are backed up.'))return;await api('/v7/scan',{full,apply,only:task.value});toast('Maintenance job queued');await loadStatus()}
    async function loadStatus(){try{const d=await api('/v7/status');if(view==='tagger')clear(status,v7Progress(d))}catch(e){clear(status,msg(e.message,true))}}
    const imp=E('input',{type:'file',accept:'application/json,.json','aria-label':'Import configuration'});
    clear(main,v6Heading('Automatic Tagger','Native metadata rules, safe incremental scans and genre normalization.'),E('div',{class:'actions v7-sticky-actions'},save,btn('Preview scan',e=>busy(e.currentTarget,()=>scan(false,false))),btn('Full scan',e=>busy(e.currentTarget,()=>scan(true,false))),btn('Run automatic fixes',e=>busy(e.currentTarget,()=>scan(false,true)),'danger'),task,btn('Library Fixes',()=>show('fixes')),btn('Tagger Activity',()=>show('tagactivity')),btn('Job Queue',()=>show('jobs'))),status,
      E('div',{class:'v7-config-grid'},engine,metadata,quality,optional,art),
      v6Panel('Schedules and quality threshold',E('div',{class:'formgrid'},E('label',{class:'field'},'Scan interval (minutes)',interval),E('label',{class:'field'},'File settle time (minutes)',settle),E('label',{class:'field'},'Minimum lossy bitrate (kbps)',min)),msg('Backups are mandatory for music edits. Disable the old Music Tagger before enabling write access. Automatic singles are optional because one-track folders include legitimate releases.')),
      v6Panel('Genre Manager',text('p','One approved genre per line. Define source = approved genre mappings. Unknown or ambiguous genres remain reviewable in Library Fixes.','help'),E('div',{class:'v7-config-grid'},E('label',{class:'field'},'Approved genres',genre),E('label',{class:'field'},'Automatic mappings',mapping)),btn('Save genre rules',()=>save.click())),
      v6Panel('Configuration backup',E('div',{class:'actions'},E('a',{href:'/api/v7/config-export',class:'button-link',download:'requestarr-settings.json'},'Export configuration'),btn('Create full database backup',e=>busy(e.currentTarget,async()=>{const d=await api('/v5/backup',{});toast('Database backup saved: '+d.file)})),imp,btn('Restore configuration',e=>busy(e.currentTarget,async()=>{if(!imp.files[0])throw Error('Select an exported JSON file');if(imp.files[0].size>65536)throw Error('Configuration file too large');if(!confirm('Restore metadata settings? Automatic repairs will be disabled.'))return;await api('/v7/config-import',{...JSON.parse(await imp.files[0].text()),confirm:true});toast('Configuration restored');v7Tagger()}))),msg('Full backups are private in /data/backups. The JSON export does not include service keys.')),
      E('div',{class:'actions'},btn('Request Navidrome rescan',e=>busy(e.currentTarget,async()=>{await api('/v7/rescan',{});toast('Navidrome scan requested')}))));
    await loadStatus();if(view==='tagger')timer=setInterval(loadStatus,3000)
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
    const move=E('input',{type:'checkbox',checked:issue?.kind==='missed singles'&&f.single_candidate,'aria-label':'Move to Singles folder'}),remove=E('input',{type:'checkbox',checked:!!issue?.remove?.length,'aria-label':'Remove extra metadata fields'});
    const learn=E('input',{type:'checkbox',checked:false,'aria-label':'Learn this genre mapping'});
    const result=E('div',{}),details=E('details',{},text('summary','Edit all metadata'),E('div',{class:'formgrid'},...keys.filter(k=>k!=='genre').map(k=>E('label',{class:'field'},k==='albumartist'?'Album artist':k[0].toUpperCase()+k.slice(1),fields[k]))));
    const actions=E('div',{class:'actions'},v7Action('Preview changes',async()=>{
      const changes={};for(const k of keys)if(fields[k].value&&fields[k].value!==f.tags[k])changes[k]=fields[k].value;
      const p=await api('/v7/preview',{path,signature:f.signature,changes,remove:remove.checked?f.extra:[],move:move.checked,learn_genre:learn.checked});
      clear(result,text('h3','Review proposed changes'),v6Table(['Tag','Before','After'],Object.entries(p.changes).map(([k,val])=>[k,p.current[k]||'—',val])),p.remove.length?text('p','Remove: '+p.remove.join(', '),'meta'):null,text('p','Destination: '+p.destination,'v7-path'),msg('A byte-for-byte backup is retained. Enabled import protection blocks edits during an active import.'),btn('Queue repair',e=>busy(e.currentTarget,async()=>{if(!confirm('Apply the reviewed changes to this file?'))return;await api('/v7/repair',{confirm:true,items:[p]});toast('Repair queued. Check Job Queue for the result.');clear(result,msg('Queued for repair.'));done?.()}),'primary',!can));result.scrollIntoView({block:'nearest'});
    }));
    const quality=E('div',{class:'v6-metrics'},v6Stat('Format',f.format),v6Stat('Bitrate',f.lossless?'Lossless':f.bitrate+' kbps'),v6Stat('Sample rate',f.sample_rate?Math.round(f.sample_rate/100)/10+' kHz':'Unknown'),v6Stat('Size',v7Size(f.size)));
    clear(host,text('h2','Review file'),text('p',path,'v7-path'),issue?msg(issue.detail):null,quality,
      !can?msg(s.write_enabled?'This format is review-only.':'Write access is disabled. You can still preview.'):null,
      text('p','Current genre: '+(f.tags.genre||'Missing'),'meta'),E('label',{class:'field'},'Genre',fields.genre),
      f.tags.genre&&!s.genres.includes(f.tags.genre)?E('label',{class:'v7-switch'},E('span',{},text('strong','Learn this genre mapping'),text('small','Use the selected approved genre for future files with this exact source tag.','muted')),learn):null,
      Object.keys(f.manual||{}).length?E('div',{class:'v6-line'},text('span','Manual overrides: '+Object.entries(f.manual).map(([k,v])=>k+' = '+v).join(' · ')),v7Action('Unlock tags',async()=>{if(!confirm('Allow automatic changes to these manually corrected tags again?'))return;await api('/v7/manual/unlock',{path});v7Edit(path,issue,host,done)})):null,
      details, f.single_candidate?E('label',{class:'v7-switch'},E('span',{},text('strong','Move file to Artist / Singles'),text('small','Only one audio file in source folder. Verify release identity.','muted')),move):null,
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
async function v7Fixes(){
  const status=E('div',{},skeleton()),metrics=E('div',{},skeleton()),list=E('div',{},skeleton()),toolbar=E('div',{class:'v72-toolbar'}),scanOptions=E('div',{}),filter=E('input',{type:'search',placeholder:'Filter by artist, folder or file','aria-label':'Filter issues'});
  let kind='',offset=0,serial=0,last=null,rows=[],selected=new Set(),excluded=new Set(),allSelected=false,total=0,conf=null,pending=new Map(),loading=false,lastJobs='';
  const genre=choice('Genre for unresolved selected issues',[['','Leave unresolved genres for manual review']],'');
  const move=E('input',{type:'checkbox',checked:true,'aria-label':'Consolidate selected singles'});
  const count=()=>allSelected?Math.max(0,total-excluded.size):selected.size;
  const checked=id=>allSelected?!excluded.has(id):selected.has(id);
  const reset=()=>{selected.clear();excluded.clear();allSelected=false};
  function change(id,yes){if(allSelected){if(yes)excluded.delete(id);else excluded.add(id)}else{if(yes)selected.add(id);else selected.delete(id)}updateToolbar()}
  function selection(){return {kind,q:filter.value,all:allSelected,ids:[...selected],exclude:[...excluded],move_singles:move.checked,genre:genre.value}}
  async function submit(payload,action,bulk=false,affected=[]){
    const plan=await api('/v72/plan',{...payload,action});
    if(!plan.id){toast('No safe changes available. Choose an approved genre or edit the file details.');return}
    if(bulk){
      const note=action==='fix'?plan.eligible.toLocaleString()+' files will be repaired ('+plan.covered+' issues). '+plan.skipped+' issues require separate review. '+plan.moves+' files will move into Singles. Estimated full-file backup size: '+v7Size(plan.backup_bytes)+'. Available data storage: '+v7Size(plan.backup_free)+'. If space runs low or imports are active, the job stops safely.':plan.eligible.toLocaleString()+' issues will be dismissed until restored. No audio files will change.';
      if(!confirm(note+' Continue?'))return;
    }
    const j=await api('/v72/apply',{id:plan.id,confirm:true});
    for(const id of affected)pending.set(id,j.id);
    toast((action==='fix'?'Repair':'Dismissal')+' queued for '+plan.eligible+' '+(action==='fix'?'file(s)':'issue(s)')+(plan.skipped?' · '+plan.skipped+' left for review':''));
    if(bulk)reset();await load();
  }
  const fix=btn('Fix selected',e=>busy(e.currentTarget,()=>submit(selection(),'fix',true,rows.filter(r=>checked(r.id)).map(r=>r.id))),'primary',true);
  const dismiss=btn('Dismiss selected',e=>busy(e.currentTarget,()=>submit(selection(),'dismiss',true,rows.filter(r=>checked(r.id)).map(r=>r.id))),'',true);
  const all=btn('Select all matching',()=>{allSelected=true;selected.clear();excluded.clear();renderRows();updateToolbar()});
  const page=btn('Select page',()=>{for(const r of rows)if(!pending.has(r.id))change(r.id,true);renderRows()});
  const none=btn('Clear selection',()=>{reset();renderRows();updateToolbar()});
  const selectedText=text('strong','0 selected','v72-selected-count');
  function updateToolbar(){const n=count();selectedText.textContent=n.toLocaleString()+' selected'+(allSelected?' across all matching pages':'');fix.disabled=!n||!conf?.write_enabled;dismiss.disabled=!n;all.disabled=!total;all.textContent='Select all matching ('+total.toLocaleString()+')';page.disabled=!rows.length;none.disabled=!n;}
  function renderOptions(){
    if(!conf)return;
    const controls=[['duplicates','Duplicates'],['quality','Low quality'],['missing_art','Missing artwork']].map(([key,label])=>[key,E('input',{type:'checkbox',checked:conf[key],'aria-label':'Scan '+label}),label]);
    clear(scanOptions,E('details',{class:'v72-checks',open:true},text('summary','Optional scan checks'),E('div',{class:'v72-check-grid'},...controls.map(([k,n,l])=>E('label',{class:'v7-switch'},text('strong',l),n))),v7Action('Save scan checks',async()=>{await api('/v7/settings',Object.fromEntries(controls.map(([k,n])=>[k,n.checked])));conf=await api('/v7/settings');if(({duplicates:!conf.duplicates,'low quality':!conf.quality,'missing artwork':!conf.missing_art})[kind]){kind='';offset=0;reset()}toast('Scan checks saved');renderOptions();await load()}),text('p','Turn off checks to hide their findings and skip detection during future scans. Core metadata checks remain independent.','help')));
  }
  function renderRows(){
    const items=rows.map(r=>{
      const tag=r.tags||{},suggested=r.suggested||{},isSingle=r.kind==='missed singles',isGenre=r.kind==='incorrect genres',wasQueued=pending.has(r.id);
      const needsGenre=isGenre&&!suggested.genre&&r.repairable;
      const approved=needsGenre?choice('Approved genre for '+r.path,[['','Choose approved genre'],...(conf?.genres||[])],''):null;
      const doMove=isSingle&&r.single_reason!=='tagged outside multi-file folder'&&(r.single_move??r.path.split('/').slice(-2,-1)[0]?.toLowerCase()!=='singles');
      const eligible=r.repairable&&(['metadata','incorrect genres','missed singles'].includes(r.kind))&&(Object.keys(suggested).length||r.remove?.length||needsGenre)&&r.single_reason!=='tagged outside multi-file folder';
      const proposed=Object.entries(suggested).filter(([k,val])=>tag[k]!==val);
      const yes=btn('Yes, fix',e=>busy(e.currentTarget,()=>submit({ids:[r.id],genre:approved?.value||'',move_singles:true},'fix',false,[r.id])),'primary',wasQueued||!conf?.write_enabled||!eligible||needsGenre);
      if(approved)approved.onchange=()=>{yes.disabled=!approved.value||!conf?.write_enabled||wasQueued};
      return E('article',{class:'v7-issue v72-issue'+(checked(r.id)?' v72-checked':'')},
        E('div',{class:'v7-issue-top'},E('input',{type:'checkbox',checked:checked(r.id),disabled:wasQueued,'aria-label':'Select '+r.path,onchange:e=>{change(r.id,e.target.checked);e.target.closest('article').classList.toggle('v72-checked',e.target.checked)}}),v6Flag(r.kind),wasQueued?v6Flag('Queued'):null),
        text('strong',r.path.split('/').pop()),text('p',r.path,'v7-path'),text('p',r.detail,'muted'),
        proposed.length?E('div',{class:'v72-diff'},...proposed.map(([key,val])=>E('div',{class:'v72-diff-row'},text('small',key==='albumartist'?'Album artist':key,'meta'),text('span',tag[key]||'Missing','v72-before'),text('span','→','meta'),text('strong',val,'v72-after')))):null,
        r.remove?.length?text('p','Remove extra tags: '+r.remove.join(', '),'meta'):null,
        doMove&&eligible?E('div',{class:'v72-destination'},text('small','Move to','meta'),text('strong',r.path.split('/')[0]+'/Singles/'+r.path.split('/').pop(),'v7-path')):null,
        needsGenre?E('div',{class:'v72-unknown'},text('small','Current genre: '+(tag.genre||'Missing'),'meta'),approved):null,
        r.quality?text('p',r.quality.format+' · '+r.quality.bitrate+' kbps','meta'):null,
        !eligible?text('p','Manual review required; no automatic repair is available.','help'):null,
        E('div',{class:'actions'},eligible?yes:null,btn('No, dismiss',e=>busy(e.currentTarget,()=>submit({ids:[r.id]},'dismiss',false,[r.id])),'',wasQueued),btn(r.kind==='duplicates'?'Compare duplicates':'Edit details',()=>{const host=E('div',{},skeleton());v5Dialog('File details',host);v7Edit(r.path,r,host,()=>{load();})})));
    });
    clear(list,...items,!rows.length?msg('No matching issues. Run a library scan or change the filters.'):null,E('div',{class:'actions'},btn('Previous',()=>{offset=Math.max(0,offset-30);load()},'',offset===0),text('span',total?Math.min(offset+1,total)+'–'+Math.min(offset+30,total)+' of '+total.toLocaleString():'0 issues','meta'),btn('Next',()=>{offset+=30;load()},'',offset+30>=total)));
  }
  async function load(){
    const seq=++serial;
    try{const d=await api('/v7/issues?kind='+encodeURIComponent(kind)+'&q='+encodeURIComponent(filter.value)+'&offset='+offset);if(view!=='fixes'||seq!==serial)return;
      total=d.total;if(offset>=total&&offset>0){offset=Math.max(0,Math.floor((total-1)/30)*30);return load()}rows=d.rows;
      const disabled={'duplicates':!conf?.duplicates,'low quality':!conf?.quality,'missing artwork':!conf?.missing_art};
      clear(metrics,E('div',{class:'v7-issue-categories'},...([['','All issues'],...v7Kinds]).map(([k,label])=>btn(label+' · '+(disabled[k]?'Off':(k?d.counts[k]||0:Object.values(d.counts).reduce((a,b)=>a+b,0)).toLocaleString()),()=>{kind=k;offset=0;reset();load()},kind===k?'v7-selected':'',!!disabled[k]))));
      updateToolbar();renderRows();
    }catch(e){if(view==='fixes')clear(list,msg(e.message,true))}
  }
  async function loadStatus(){
    if(loading)return;loading=true;
    try{const [d,jobs]=await Promise.all([api('/v7/status'),api('/v72/jobs-summary')]);if(view!=='fixes')return;clear(status,v7Progress(d));let changed=false;
      for(const [id,jid] of pending){const job=jobs.find(x=>x.id===jid);if(job&&!['running','queued'].includes(job.status)){pending.delete(id);changed=true}}
      const key=jobs.slice(0,30).map(x=>x.id+':'+x.status).join('|');if(d.finished!==last||changed||lastJobs!==key){last=d.finished;lastJobs=key;await load()}
    }catch(e){if(view==='fixes')clear(status,msg(e.message,true))}finally{loading=false}
  }
  clear(main,v6Heading('Library Fixes','Choose Yes to apply the displayed correction, No to dismiss, or select multiple issues.'),E('div',{class:'actions'},v7Action('Scan library',async()=>{await api('/v7/scan',{full:false});toast('Scan queued');loadStatus()}),btn('Automatic Tagger',()=>show('tagger')),btn('File Explorer',()=>show('files')),btn('Job Queue',()=>show('jobs')),btn('Tagger Activity & Undo',()=>show('tagactivity')),btn('Refresh',()=>{loadStatus();load()}),btn('Dismissed issues',v71Dismissed)),status,scanOptions,metrics,
    E('div',{class:'v72-toolbar'},filter,E('div',{class:'actions'},all,page,none,selectedText),E('div',{class:'v72-bulk-options'},E('label',{class:'field'},'Use this genre only when no safe suggestion exists',genre),E('label',{class:'v7-switch'},text('span','Move selected one-file releases into Singles'),move)),E('div',{class:'actions'},fix,dismiss)),
    list);
  let delay;filter.oninput=()=>{reset();offset=0;clearTimeout(delay);delay=setTimeout(load,200)};
  try{conf=await api('/v7/settings');if(view!=='fixes')return;clear(genre,E('option',{value:''},'Leave unresolved genres for manual review'),...conf.genres.map(x=>E('option',{value:x},x)));renderOptions();await loadStatus();if(view==='fixes')timer=setInterval(loadStatus,4000)}catch(e){clear(list,msg(e.message,true))}
}
async function v7Files(){
  const list=E('div',{},skeleton()),editor=E('section',{class:'panel v7-editor'},text('h2','File details'),text('p','Select an audio file to edit its metadata.','help')),filter=E('input',{type:'search',placeholder:'Filter current folder','aria-label':'Filter files'}),crumb=E('div',{class:'actions'});let path='',offset=0,seq=0;
  clear(main,v6Heading('File Explorer','Browse only your mounted music library.'),E('div',{class:'filterbar'},filter,btn('Library root',()=>{path='';offset=0;load()}),btn('Library Fixes',()=>show('fixes'))),crumb,E('div',{class:'v7-fix-layout'},list,editor));
  async function load(){const n=++seq;try{const d=await api('/v7/files?path='+encodeURIComponent(path)+'&q='+encodeURIComponent(filter.value)+'&offset='+offset);if(n!==seq||view!=='files')return;clear(crumb,btn('Back',()=>{path=d.parent;offset=0;load()},'',!path),text('strong',path||'Music library','v7-path'));clear(list,...d.rows.map(r=>E('div',{class:'v7-file-row'},text('span',r.type==='folder'?'▤':'♫','v7-file-icon'),E('div',{},text('strong',r.name),r.size?text('small',v7Size(r.size),'meta'):null),btn(r.type==='folder'?'Open':'Edit',()=>{if(r.type==='folder'){path=r.path;offset=0;filter.value='';load()}else{v7Edit(r.path,null,editor);if(innerWidth<900)editor.scrollIntoView({block:'start'})}}))),!d.rows.length?msg('No audio or folders found.'):null,E('div',{class:'actions'},btn('Previous',()=>{offset=Math.max(0,offset-100);load()},'',!offset),text('span',d.total+' items','meta'),btn('Next',()=>{offset+=100;load()},'',offset+100>=d.total)))}catch(e){clear(list,msg(e.message,true))}}filter.oninput=()=>{offset=0;load()};await load()
}
async function v7Jobs(){
  const box=E('div',{},skeleton());clear(main,v6Heading('Job Queue','Track scans, repairs, quarantines and undo operations.'),E('div',{class:'actions'},btn('Refresh',()=>load()),btn('Library Fixes',()=>show('fixes')),btn('Automatic Tagger',()=>show('tagger'))),box);
  async function load(){try{const d=await api('/v7/jobs');if(view!=='jobs')return;clear(box,...d.map(j=>E('article',{class:'panel v7-issue'},E('div',{class:'v6-service-top'},text('h3',j.kind),v6Flag(j.status)),text('p',j.actor+' · '+v6Time(j.created),'meta'),j.body?.items?text('p',j.body.items.length+' reviewed files','meta'):j.body?.total!=null?text('p',j.body.total+' selected operations · '+(j.body.skipped||0)+' left for review','meta'):null,j.progress?E('div',{class:'v71-scan-progress'},text('strong',j.progress.done+' / '+j.progress.total+' checked'),E('progress',{value:j.progress.done,max:Math.max(1,j.progress.total),'aria-label':'Bulk repair progress'}),text('p',j.progress.succeeded+' completed · '+j.progress.failed+' failed · '+Math.max(0,j.progress.total-j.progress.done)+' not attempted','meta')):j.status==='running'?E('progress',{'aria-label':'Job running'}):null,j.kind==='scan'&&j.results?.[0]?.message?msg(j.results[0].message):null,...(j.errors||[]).map(e=>msg((e.path?e.path+' · ':'')+e.error,true)),j.results?.length?text('p',j.kind==='scan'?(j.results[0].files||0)+' files checked · '+(j.results[0].repaired||0)+' repaired':j.results.length+' completed operation(s)','meta'):null,(j.status==='queued'||j.status==='running'&&['scan','bulk fix','bulk dismiss'].includes(j.kind))?v7Action(j.status==='running'?'Stop job safely':'Cancel job',async()=>{await api('/v7/jobs/cancel',{id:j.id});load()}):null)),!d.length?msg('No maintenance jobs yet.'):null)}catch(e){clear(box,msg(e.message,true))}}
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
