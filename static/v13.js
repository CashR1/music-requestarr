// V0.13: focused maintenance controls and personal listening views.
const v13Categories=[
 ['singles','Missed singles','Find and consolidate verified singles, including artist-prefixed Singles folders.'],
 ['genre','Incorrect genres','Find genres outside your approved list or multiple conflicting tags.'],
 ['missing_genre','Missing genres','Find tracks with no genre.'],
 ['album_genre_consistency','Album genre consistency','Find tracks differing from strong album consensus.'],
 ['metadata_checks','Metadata','Detect artist identity and other configured metadata problems.'],
 ['split_albums','Split albums','Find conflicting release identifiers in regular albums.'],
 ['duplicates','Duplicates','Find possible duplicate titles and durations for review.'],
 ['quality','Low quality','Check the minimum lossy bitrate.'],
 ['corrupt','Corrupted audio','Report files with unreadable or invalid metadata.'],
 ['missing_art','Missing artwork','Check local and embedded covers.'],
 ['empty_folders','Empty folders','Find and safely remove empty release folders.']
];
function v13CategoryControls(controls){
 const grid=E('div',{class:'v13-category-grid'});
 for(const [key,name,why] of v13Categories){
  const sources=key==='split_albums'?[controls.split_albums,controls.remove_album_ids]:[controls[key]];
  const input=E('input',{type:'checkbox',role:'switch','aria-label':name,checked:sources.some(n=>n?.checked)});
  const sync=()=>{input.checked=sources.some(n=>n?.checked)};
  sources.forEach(n=>n?.addEventListener('change',sync));
  input.onchange=()=>{const checked=input.checked;if(checked&&key==='split_albums'){sources[0].checked=true;sources[0].dispatchEvent(new Event('change'))}else for(const n of sources.filter(Boolean)){n.checked=checked;n.dispatchEvent(new Event('change'))}sync()};
  grid.append(E('label',{class:'v13-category',title:why},text('strong',name),input));
 }
 return E('div',{class:'v13-category-controls'},text('p','Choose what counts as an issue. Disabled categories disappear from Library Fixes and health counts. Save configuration to apply.','muted'),grid);
}
function v13Disabled(conf){return {'duplicates':!conf.duplicates,'low quality':!conf.quality,'missing artwork':!conf.missing_art,'missing genres':!conf.missing_genre,'incorrect genres':!conf.genre,'inconsistent genres':!conf.album_genre_consistency,'missed singles':!conf.singles,'metadata':!conf.metadata_checks,'corrupted audio':!conf.corrupt,'split albums':!(conf.split_albums||conf.remove_album_ids)}}
function v13Diff(changes){
 return E('div',{class:'v72-diff'},...Object.entries(changes||{}).map(([k,v])=>E('div',{class:'v72-diff-row'},text('small',k,'meta'),text('span',(v.before||[]).join(' · ')||'Empty','v72-before'),text('span','→','meta'),text('strong',(v.after||[]).join(' · ')||'Removed','v72-after'))));
}
function v13MaintenancePanels(){
 const imports=E('div',{},skeleton()),history=E('div',{},skeleton()),q=E('input',{type:'search',placeholder:'Find a repaired file','aria-label':'Search repair history'});let offset=0,seq=0;
 async function loadImports(){try{const d=await api('/v13/imports');if(!imports.isConnected)return;clear(imports,...d.rows.map(g=>E('details',{class:'v13-history-entry'},E('summary',{},text('strong',g.path),text('small',Object.entries(g.counts).map(([k,n])=>n+' '+k).join(' · '),'muted')),text('p','First detected '+v6Time(g.first)+' · Latest activity '+v6Time(g.last),'meta'),g.changed_fields.length?text('p','Changed: '+g.changed_fields.join(', '),'muted'):null,...g.samples.map(r=>E('div',{class:'v71-log'},text('strong',r.path,'v7-path'),text('small',r.status+' · '+r.message,'muted'),r.destination&&r.destination!==r.path?text('small','Moved to '+r.destination,'v7-path'):null)))),!d.rows.length?v8Empty('New files detected after this update will appear here.'):null)}catch(e){clear(imports,msg(e.message,true))}}
 async function loadHistory(){const n=++seq;try{const d=await api('/v13/history?'+new URLSearchParams({q:q.value,offset}));if(!history.isConnected||seq!==n)return;clear(history,...d.rows.map(r=>E('details',{class:'v13-history-entry'},E('summary',{},text('strong',r.path,'v7-path'),v6Flag(r.status||'unknown')),text('small',v6Time(r.ts)+' · '+r.actor+' · '+(r.backup_mode||'legacy')+' backup','meta'),r.destination&&r.destination!==r.path?text('p','Destination: '+r.destination,'v7-path'):null,r.error?msg(r.error,true):null,r.status==='complete'?v13Diff(r.changes):text('p','Planned changes were not confirmed complete.','muted'))),!d.rows.length?v8Empty('No matching repair records.'):null,E('div',{class:'actions'},btn('Previous',()=>{offset=Math.max(0,offset-25);loadHistory()},'',offset===0),text('span',d.total+' records','meta'),btn('Next',()=>{offset+=25;loadHistory()},'',offset+25>=d.total)))}catch(e){clear(history,msg(e.message,true))}}
 let delay;q.oninput=()=>{offset=0;clearTimeout(delay);delay=setTimeout(loadHistory,250)};
 const result=E('div',{class:'v13-maintenance-panels'},v8Panel('Recently imported releases',E('div',{class:'actions'},btn('Refresh',loadImports)),imports),v8Panel('Repair history',q,history));queueMicrotask(()=>{loadImports();loadHistory()});return result;
}
function v13CauseCards(d,s,scope,handlers){
 const cards=d.rows.map(g=>{
  const review=['duplicates','low quality','missing artwork','corrupted audio'].includes(g.kind),genreKind=['incorrect genres','missing genres','inconsistent genres'].includes(g.kind);
  const opts=v78Actions([g.kind]).filter(([k])=>k!=='select'&&(!review||k!=='')&&(g.repairable||k!==''||genreKind||g.kind==='metadata'));
  if(!opts.some(([k])=>k==='review'))opts.push(['review','Review affected files']);
  if(!opts.some(([k])=>k==='export'))opts.push(['export','Export matching findings (CSV)']);
  const op=choice('Repair action',opts,review?'review':!g.repairable&&genreKind?'genre':g.repairable?'':'review');
  const genre=choice('Approved genre',[['','Choose approved genre'],...s.genres],'');
  genre.hidden=op.value!=='genre';op.onchange=()=>{genre.hidden=op.value!=='genre'};
  const apply=btn('Apply',e=>busy(e.currentTarget,async()=>{
   const payload={...scope,kind:g.kind,cause:g.id,all:true,ids:[],exclude:[],operation:op.value,genre:genre.value,move_singles:!['singles_tags','singles_ids'].includes(op.value),learn_genre:s.learn_genre_corrections};
   if(op.value==='genre'&&!genre.value)throw Error('Choose an approved genre.');
   if(op.value==='review'){const details=e.currentTarget.closest('article').querySelector('details');details.open=true;details.scrollIntoView({block:'nearest'});return}
   if(op.value==='edit')return handlers.edit(payload);
   if(op.value==='export')return handlers.export(payload);
   if(op.value==='dismiss')return handlers.submit({...payload,operation:''},'dismiss',true);
   if(!s.write_enabled)throw Error('Music library writes are disabled.');
   if(!g.repairable&&!['genre','genre_artist','genre_auto','genre_clear','metadata_normalize'].includes(op.value))throw Error('No verified safe fix. Review the affected files.');
   return handlers.submit(payload,'fix',true);
  }),'primary');
  return E('article',{class:'panel v13-cause-card'},E('div',{class:'v13-cause-head'},E('div',{},v6Flag(g.kind),text('h3',g.label),text('small',v10Fmt(g.count)+' findings · '+g.artists+' artists · '+g.repairable+' with proposed changes','muted')),E('div',{class:'actions'},v11ActionControl(op),genre,apply)),E('details',{},text('summary','Why this is flagged · affected files'),...g.samples.map(r=>E('div',{class:'v71-log'},text('strong',r.path,'v7-path'),text('p',r.detail,'muted'),r.source?text('small',r.source,'meta'):null,Object.keys(r.suggested).length?text('p','Proposed: '+Object.entries(r.suggested).map(([k,v])=>k+' → '+v).join(' · '),'meta'):null,r.remove.length?text('small','Remove: '+r.remove.join(', '),'meta'):null,btn('Open file',()=>{const host=E('div',{},skeleton());v5Dialog('File details',host);v7Edit(r.path,null,host,handlers.reload)})))));
 });
 return E('div',{class:'v13-causes'},...cards,!cards.length?v8Empty('No active issues match these filters.'):null);
}
function v13Insights(d){
 const host=E('div',{},skeleton());
 api('/v13/insights?tz='+encodeURIComponent(v10Tz())).then(data=>{
  if(!host.isConnected)return;
  const r=data.records,records=[['Most plays in a day',r.day?.value,r.day?.period],['Most plays in a month',r.month?.value,r.month?.period],['Biggest listening day',r.hours?Math.round(r.hours.value/3600*10)/10+' h':null,r.hours?.period],['Longest listening streak',r.streak+' days','Recorded dates'],['Most new tracks in a month',r.discovery?.value,r.discovery?.period]];
  const period=choice('Recorded month',data.eras.map(e=>[e.period,e.period+' · '+v10Fmt(e.plays)+' plays']),data.eras[0]?.period||'');
  const machine=E('div',{class:'v13-time-result'});
  const renderEra=()=>{const e=data.eras.find(e=>e.period===period.value);clear(machine,e?E('div',{class:'v13-era-feature'},text('small',e.period),text('h2',e.artist||'Your listening'),text('p',(e.genre||'Unknown genre')+' · '+v10Fmt(e.songs)+' distinct tracks'),btn('Generate time machine mix',ev=>busy(ev.currentTarget,async()=>{const x=await api('/v13/time-machine?month='+encodeURIComponent(period.value));if(x.mix)v10MixDialog(x.mix);else toast('No currently accessible tracks from this month.')}),'primary')):v8Empty('No recorded listening months.'))};period.onchange=renderEra;renderEra();
  const colors=['#81a7fa','#72cbb2','#c597ed','#f1b86d','#e88091','#90a4ad'],genreNames=[...new Set(data.evolution.flatMap(e=>Object.keys(e.genres)))],color=g=>colors[genreNames.indexOf(g)%colors.length];
  const evolution=E('div',{class:'v13-evolution'},...data.evolution.map(e=>E('div',{class:'v13-evolution-row'},text('small',e.period),E('div',{class:'v13-evo-bar'},...Object.entries(e.genres).map(([g,n])=>{const el=E('i',{title:g+' · '+Math.round(100*n/Math.max(1,e.known))+'% of known-genre plays',tabindex:0});el.style.width=100*n/Math.max(1,e.known)+'%';el.style.background=color(g);return el})),text('small',Object.keys(e.genres)[0]||'Unknown','muted'))));
  clear(host,v8Panel('Personal records',E('div',{class:'v13-record-grid'},...records.map(([label,n,p])=>E('article',{},text('small',label,'muted'),text('strong',n==null?'—':typeof n==='number'?v10Fmt(n):n),text('small',p||'No dated data','meta')))),text('small','Based on retained dated listening history, not estimated historical dates.','muted')),v8Panel('Taste evolution',data.evolution.length?evolution:v8Empty('No dated genre activity yet.'),E('div',{class:'v13-legend'},...genreNames.map(g=>{const dot=E('i',{});dot.style.background=color(g);return E('span',{},dot,g)})),text('small','Each bar shows the five leading genres as a share of known-genre plays that month.','muted')),v8Panel('Music time machine',period,machine));
 }).catch(e=>clear(host,msg(e.message,true)));
 return host;
}
function v13ShowcasePicker(p,x){
 const chosen=new Set((p.achievement_showcase||[]).map(b=>b.key)),host=E('div',{class:'v13-showcase-picker'}),status=text('small','','muted');
 function render(){status.textContent=chosen.size+' / 4 selected';clear(host,...x.badges.filter(b=>b.earned).map(b=>E('button',{type:'button',class:'v13-pin '+(chosen.has(b.key)?'active':''),'aria-pressed':chosen.has(b.key),onclick:()=>{if(chosen.has(b.key))chosen.delete(b.key);else if(chosen.size<4)chosen.add(b.key);else return toast('Choose up to four collections.');render()}},v12Gem(b.tier),E('span',{},text('strong',b.name),text('small',b.material)))))}render();
 return v8Panel('Achievement showcase',text('p','Pin up to four unlocked collections to your profile. Community visibility follows your profile privacy setting.','muted'),status,host,btn('Save showcase',e=>busy(e.currentTarget,async()=>{await api('/v13/showcase',{keys:[...chosen]});toast('Showcase saved');v10Profile()}),'primary'));
}
function v13ShowcaseBadges(p){return E('div',{class:'v13-pinned'},...(p.achievement_showcase||[]).map(b=>E('div',{title:b.name+' · '+b.material},v12Gem(b.tier),text('small',b.name))))}
function v13SharedTaste(p){const t=p.shared_taste;if(!t||!t.artists?.length&&!t.genres?.length)return null;return E('div',{class:'v13-shared-taste'},text('strong','Shared taste'),t.genres.length?text('small','Genres: '+t.genres.join(' · '),'muted'):null,t.artists.length?text('small','Artists: '+t.artists.join(' · '),'muted'):null)}
// Replace the existing maintenance bubble, preserving its position and click target.
const v13PriorNav=renderNav;
renderNav=function(){
 v13PriorNav();if(!boot.user?.admin)return;
 if(v8JobTimer)clearInterval(v8JobTimer);
 const bubble=document.getElementById('v8-job-bubble');if(!bubble)return;
 let loading=false;async function poll(){if(loading||!bubble.isConnected)return;loading=true;try{const d=await api('/v13/activity');if(!bubble.isConnected)return;const j=d.job;bubble.hidden=!j;if(!j)return;const pct=j.total?Math.min(100,Math.round(100*j.done/j.total)):null;clear(bubble,E('span',{class:'v13-job-dot'}),E('span',{},text('strong',j.kind+(pct==null?'':' · '+pct+'%')),text('small',[j.phase||j.status,d.queued?d.queued+' queued':'',j.failed?j.failed+' failed':''].filter(Boolean).join(' · '))));bubble.title='Open System Activity';}catch{bubble.hidden=true}finally{loading=false}}
 poll();v8JobTimer=setInterval(poll,5000);
};

function v13AdditionalMixes(){
 const host=E('div',{},skeleton()),panel=v8Panel('Explore your listening history',host);
 api('/v13/mixes').then(d=>{if(!host.isConnected)return;clear(host,d.mixes.length?E('div',{class:'v10-mix-grid'},...d.mixes.map((m,i)=>v10MixCard({...m,description:m.description.replace(/^Discovery: /,'')},i))):v8Empty('These mixes appear when accessible tracks and listening history provide enough evidence.'))}).catch(e=>clear(host,msg(e.message,true)));
 return panel;
}
