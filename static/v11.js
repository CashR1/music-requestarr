// V0.11: a unified listening workspace and accessible maintenance controls.
v7Admin.splice(0,v7Admin.length,...v7Admin.filter(([id])=>!['dashboard','rules','settings','connections'].includes(id)));
v74Sections.stack.splice(1,0,['dashboard','Library dashboard']);
v74Sections.admin=[['admin','Users'],['settings','Settings'],['connections','Connections'],['rules','Automation rules']];
const v11Parent=v74Parent;
v74Parent=function(id){return id==='atlas'?'mymusic':v11Parent(id)};
const v11Sections=v74SectionTabs;
v74SectionTabs=function(id){
  if(id==='atlas')return E('nav',{class:'v10-tabs','aria-label':'My Music sections'},...['Overview','Collection','Your listening','Mixes','Music Atlas'].map((label,i)=>btn(label,()=>{if(i===4)return;v9MusicTab=['overview','collection','listening','mixes'][i];show('mymusic')},i===4?'active':'')));
  return v11Sections(id);
};
const atlasNav=v6NavItems.findIndex(a=>a[0]==='atlas');if(atlasNav>=0)v6NavItems.splice(atlasNav,1);
globalSearch=function(){if(!boot.user)return;document.querySelector('dialog[open]')?.close();if(view!=='discover')show('discover');requestAnimationFrame(()=>{const f=main.querySelector('.v8-search input');if(f){f.scrollIntoView({block:'center',behavior:'smooth'});f.focus();f.select()}})};
const v11CardBase=artistCard;
artistCard=function(a){
  const card=v11CardBase(a),title=card.querySelector('h3'),genres=title?.parentNode?.querySelector('p.meta');
  card.classList.add('v11-artist');
  const state=(a.state||'').toLowerCase(),requested=['queued','pending','submitting','refreshing','monitored','approved'].includes(state);
  const viewBtn=[...card.querySelectorAll('button')].find(b=>b.textContent.includes('View artist'));
  if(viewBtn&&v5UUID(a.mbid)){
    const request=btn(requested?'Requested':a.in_lidarr&&a.monitored?'In library':a.in_lidarr?'Request monitoring':'Request artist',e=>busy(e.currentTarget,async()=>{
      const d=await api('/requests',{mbid:a.mbid});toast('Request recorded: '+a.name);request.textContent='Requested';request.dataset.done='true';request.disabled=true;setTimeout(()=>request.disabled=true,0);card.querySelector('.tag')?.replaceChildren(d.state||'Requested');
    }),'primary',requested||!!(a.in_lidarr&&a.monitored));
    viewBtn.classList.remove('primary');viewBtn.textContent='View artist';const actions=E('div',{class:'v11-card-actions'},request);viewBtn.parentNode.insertBefore(actions,viewBtn);actions.append(viewBtn);request.addEventListener('click',()=>{if(request.dataset.done)request.disabled=true});
    // Metadata source is shared with detail view; never present retrieval genre as artist genre.
    const anchor=E('span',{class:'v9-meta-anchor'});anchor.v5Load=()=>scheduleMeta(a.mbid,d=>{if(card.isConnected&&genres&&d.genres?.length)genres.textContent=d.genres.slice(0,4).join(' · ')});
    if(v5Observer){card.append(anchor);v5Observer.observe(anchor)}else anchor.v5Load();
  }
  return card;
};
const v11Descriptions={'':'Apply all verified corrections in this scope. Review-only findings stay untouched.',suggested:'Apply all verified corrections in this group.',genre_auto:'Use approved mappings and reliable context, otherwise clear unresolved genres.',genre_artist:'Use a strong approved genre from the artist’s other tracks.',genre:'Set the selected approved genre on matching tracks.',genre_clear:'Clear unresolved genres; remember the original values.',singles_both:'Restore mislabelled album tracks and consolidate verified singles, then clean empty release folders.',singles_tags:'Fix confirmed Singles tags or restore verified original album titles without moving files.',singles_folder:'Move confirmed single releases into Artist/Singles; never move an album.',singles_ids:'Remove conflicting album identifiers from confirmed Singles.',metadata_normalize:'Use root artist folder for Artist and Album Artist; remove enabled extra artist identities and credits.',metadata_cleanup:'Remove enabled redundant artist metadata and artist IDs.',metadata_credits:'Remove configured composer, performer, writer and contributor credits.',metadata_custom:'Remove retired Requestarr album identity tags.',split_album:'Remove conflicting release IDs from a verified regular release.',edit:'Edit metadata for the selected folder scope.',select:'Select every matching finding in this scope.',dismiss:'Hide findings without changing the files.',review:'Open individual files for review.',export:'Download matching findings as CSV.'};
function v11ActionControl(select){
  const summary=E('summary',{},''),list=E('div',{class:'v11-action-options'}),details=E('details',{class:'v11-action-menu'},summary,list);
  const sync=()=>{const opt=select.selectedOptions[0];summary.textContent=opt?.textContent||'Choose action';summary.title=v11Descriptions[select.value]||'';summary.setAttribute('aria-description',summary.title)};
  const render=()=>{clear(list,...Array.from(select.options).map(o=>E('button',{type:'button',title:v11Descriptions[o.value]||'','aria-description':v11Descriptions[o.value]||'',onclick:()=>{select.value=o.value;select.dispatchEvent(new Event('change'));details.open=false;sync()}},text('span',o.textContent))));sync()};
  select.hidden=true;select.addEventListener('change',sync);details.addEventListener('toggle',()=>{if(details.open)render()});new MutationObserver(render).observe(select,{childList:true});render();
  return E('div',{class:'v11-action-control'},select,details);
}
function v11RuleSections(rows,meta,grid){
  const groups=[['All issues',rows.filter(r=>r[0]!=='title_cleanup').concat(meta)],['Singles',rows.filter(r=>r[0].startsWith('singles')||['single_folder_heuristic','resolve_single_collisions','protect_single_downloads'].includes(r[0])||r[0].includes('restore_album')||r[0].includes('folder')||r[0]==='cleanup_sidecars')],['Genres',rows.filter(r=>['genre','missing_genre','album_genre_consistency'].includes(r[0]))],['Metadata',meta.concat(rows.filter(r=>['split_albums','remove_album_ids'].includes(r[0])))],['Duplicates',rows.filter(r=>r[0]==='duplicates')],['Artwork & audio',rows.filter(r=>['quality','missing_art','corrupt'].includes(r[0]))]];
  // Make one grid, so switching categories never resets an unsaved setting.
  const all=grid(groups[0][1]),tabs=E('div',{class:'v10-tabs v11-rule-tabs'}),caption=text('p','Detect shows the issue. Auto-fix permits automatic edits.','help');
  const entries=Array.from(all.children).slice(3);function open(i){const keys=new Set(groups[i][1].map(r=>r[0]));entries.forEach((node,j)=>node.hidden=!keys.has(groups[0][1][Math.floor(j/3)][0]));clear(tabs,...groups.map(([n],j)=>btn(n,()=>open(j),i===j?'active':'')));caption.textContent=i===1?'Only confirmed release types are consolidated. Album and EP tracks stay with their original release.':i===2?'Approved genres and learned mappings take priority; unresolved genres remain in review memory.':'Detect controls findings. Auto-fix requires automatic writes.'}
  open(0);return E('div',{},tabs,caption,all);
}
const v11PlaylistSaved=new Map();
async function v11SaveMix(m,button){
  const previous=v11PlaylistSaved.get(m.id),field=E('input',{value:previous?.title||m.title,maxlength:100,'aria-label':'Playlist name'}),host=E('div',{},E('label',{class:'field'},'Playlist name',field));
  const dialog=v5Dialog(previous?'Update playlist':'Save to Navidrome',host,previous?.url?v8NavLink('Open saved playlist',previous.url):null,btn(previous?'Update existing playlist':'Create playlist',e=>busy(e.currentTarget,async()=>{const d=await api('/v11/playlist',{id:m.id,title:field.value,update:!!previous});v11PlaylistSaved.set(m.id,d);if(button)button.textContent='Saved · update';dialog.close();toast('Playlist saved to your Navidrome account')}),'primary'));
}
v10MixCard=function(m,i){
  const songs=m.songs||[],art=E('div',{class:'v10-mix-art'},...songs.filter((s,i,a)=>a.findIndex(x=>(x.cover||x.album_id)===(s.cover||s.album_id))===i).slice(0,4).map(v10MixImage));if(!art.children.length)art.append(v10MixImage({}));
  const save=btn(v11PlaylistSaved.has(m.id)?'Saved · update':'Save playlist',e=>v11SaveMix(m,e.currentTarget),'primary');
  const box=E('article',{class:'v10-mix-card v11-mix'},art,E('div',{class:'v10-mix-content'},text('h3',m.title),text('p',m.description,'muted'),text('small',songs.length+' tracks','meta'),E('div',{class:'actions'},btn('View tracks',()=>v10MixDialog(m)),save,m.title.endsWith(' Daily Mix')?btn('Regenerate',e=>busy(e.currentTarget,async()=>{const fresh=await api('/v11/regenerate',{id:m.id});box.replaceWith(v10MixCard(fresh,i))})):null)));
  box.style.setProperty('--mix-color',v10Themes[i%v10Themes.length]);return box;
};
v10MixDialog=function(m){v5Dialog(m.title,text('p',m.description,'muted'),E('div',{class:'v10-mix-tracklist'},...m.songs.map((s,i)=>E('div',{class:'v10-mix-track'},text('small',i+1,'meta'),v10MixImage(s),E('div',{},text('strong',s.title),text('small',s.artist+' · '+s.album,'muted')),s.album_id?btn('Album',()=>v9AlbumDialog(s.album_id)):null))),btn('Save to Navidrome',e=>v11SaveMix(m,e.currentTarget),'primary'))};
const v11MixesBase=v10Mixes;
v10Mixes=function(host,compact=false){clear(host,skeleton());api('/v11/playlist-status').then(d=>{Object.entries(d.saved).forEach(([id,v])=>v11PlaylistSaved.set(id,v))}).catch(()=>{}).finally(()=>{if(host.isConnected)v11MixesBase(host,compact)})};
function v11ExportRecap(d,kind){
  const c=document.createElement('canvas');c.width=1080;c.height=1350;const ctx=c.getContext('2d'),g=ctx.createLinearGradient(0,0,1080,1350);g.addColorStop(0,'#7252ba');g.addColorStop(.55,'#173f72');g.addColorStop(1,'#102b37');ctx.fillStyle=g;ctx.fillRect(0,0,1080,1350);ctx.fillStyle='#fff';ctx.font='bold 42px system-ui';ctx.fillText('MUSIC REQUESTARR · '+kind.toUpperCase(),72,100,936);ctx.font='bold 130px system-ui';ctx.fillText(v10Fmt(d.plays),72,305,936);ctx.font='36px system-ui';ctx.fillText('recorded plays',72,365);ctx.font='30px system-ui';ctx.fillText(d.start+' – '+d.end,72,445);let y=560;for(const [label,value] of [['Top artist',d.top_artist[0]?.label],['Top track',d.top_song[0]?.label],['Top genre',d.top_genre[0]?.label],['Unique tracks',v10Fmt(d.songs)],['Estimated listening time',v10Hours(d.seconds)]]){ctx.font='28px system-ui';ctx.fillStyle='#cbd5f7';ctx.fillText(label,72,y);ctx.fillStyle='#fff';ctx.font='bold 47px system-ui';ctx.fillText(value||'No data',72,y+57,936);y+=140}c.toBlob(blob=>{if(!blob)return;const u=URL.createObjectURL(blob),a=E('a',{href:u,download:'requestarr-'+kind+'-'+d.start+'.png'});a.click();setTimeout(()=>URL.revokeObjectURL(u),1000)});
}
v10Wrapped=function(d,kind){
  const host=E('div',{class:'v11-wrapped'}),cards=[
    {k:'Your '+kind+' Wrapped',v:v10Fmt(d.plays),label:'recorded plays',desc:d.start+' — '+d.end},
    {k:'On repeat',v:d.top_song[0]?.label||'No data',label:v10Fmt(d.top_song[0]?.plays)+' plays',desc:d.top_song[0]?.artist||'',art:d.top_song[0]?.album_id},
    {k:'Your favorite artist',v:d.top_artist[0]?.label||'No data',label:v10Fmt(d.top_artist[0]?.plays)+' plays',desc:v10Fmt(d.artists)+' artists explored',art:d.top_artist[0]?.album_id},
    {k:'Your sound',v:d.top_genre[0]?.label||'No data',label:v10Hours(d.seconds)+' estimated listening time',genres:d.top_genre},
    {k:'New territory',v:v10Fmt(d.new_songs),label:'first heard tracks in recorded history',desc:v10Fmt(d.active_days)+' active days'},
    {k:'Your listening journey',v:v10Fmt(d.songs),label:'distinct tracks',desc:v10Fmt(d.albums)+' albums represented · '+v10Fmt(d.previous)+' plays in previous period'}
  ];let i=0;
  const dialog=v5Dialog('Your listening story',host);dialog.classList.add('v11-wrapped-dialog');
  function render(){const c=cards[i],slide=E('div',{class:'v11-story'},E('div',{class:'v11-story-rings'}),text('small',c.k,'v11-story-kicker'),c.art?v10MixImage({album_id:c.art,cover:'al-'+c.art}):null,text('h2',c.v),text('strong',c.label),c.desc?text('p',c.desc):null,c.genres?v10Taste(Object.fromEntries(c.genres.map(x=>[x.label,x.plays]))):null);slide.style.setProperty('--story',v10Themes[i%6]);clear(host,E('div',{class:'v11-story-progress'},...cards.map((_,j)=>E('button',{class:j<=i?'filled':'','aria-label':'Slide '+(j+1),onclick:()=>{i=j;render()}},''))),slide,E('div',{class:'v11-story-controls'},btn('Previous',()=>{i--;render()},'',i===0),btn('Download recap',()=>v11ExportRecap(d,kind)),d.plays?btn('Save top tracks',e=>busy(e.currentTarget,async()=>{const mix=await api('/v11/recap-playlist',{kind,date:d.start,tz:v10Tz()});await v11SaveMix(mix)})):null,btn(i===cards.length-1?'Replay':'Continue',()=>{i=(i+1)%cards.length;render()},'primary')))}
  dialog.addEventListener('keydown',e=>{if(!['ArrowLeft','ArrowRight'].includes(e.key))return;e.preventDefault();i=Math.max(0,Math.min(cards.length-1,i+(e.key==='ArrowRight'?1:-1)));render()});render()
};
