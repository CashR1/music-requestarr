const v9Palette=['#81a7ff','#77d8b3','#f3bd79','#d79cf5','#f28fa1','#68cddd','#c6d77a','#af9dfc','#ec9e66','#86b4c9','#e6aada','#a9c5ef'];
const v9Hash=s=>{let h=2166136261;for(const c of String(s)){h=Math.imul(h^c.charCodeAt(0),16777619)}return h>>>0};
const v9Color=s=>v9Palette[v9Hash(s)%v9Palette.length];
function v9Layout(albums){
  const artists=new Map(),clouds=new Map(),albumMap=new Map(),nodes=new Map();
  for(const a of albums){if(albumMap.has(a.id))continue;albumMap.set(a.id,a);const key=a.artist_id||'name:'+a.name;let ar=artists.get(key);if(!ar){ar={key:'a:'+key,id:a.artist_id,label:a.name,kind:'artist',albums:[],genres:new Map()};artists.set(key,ar)}ar.albums.push(a);for(const g of a.genres?.length?a.genres:['No genre'])ar.genres.set(g,(ar.genres.get(g)||0)+1)}
  for(const a of artists.values()){
    a.genre=[...a.genres].sort((x,y)=>y[1]-x[1]||x[0].localeCompare(y[0]))[0][0];
    for(const g of a.genres.keys()){
      if(!clouds.has(g))clouds.set(g,{key:'g:'+g,label:g,kind:'genre',artists:[],members:[],color:v9Color(g),songs:0});
      const c=clouds.get(g);c.members.push(a);
      if(g===a.genre)c.artists.push(a);
      c.songs+=a.albums.filter(b=>(b.genres?.length?b.genres:['No genre']).includes(g)).reduce((n,b)=>n+(b.song_count||0),0);
    }
  }
  const cs=[...clouds.values()].sort((a,b)=>b.artists.length-a.artists.length||a.label.localeCompare(b.label));
  // Allocate enough space for the largest album orbit around each artist.
  for(const g of cs){g.artists.sort((a,b)=>a.label.localeCompare(b.label));let area=0;for(const a of g.artists){a.orbit=Math.max(31,Math.sqrt(a.albums.length)*18);area+=(a.orbit+25)**2}g.r=Math.max(100,Math.sqrt(area)*1.2);g.color=v9Color(g.label)}
  // Deterministic nonoverlapping expanding spiral of genre clouds.
  const placed=[];for(const g of cs){let x=0,y=0;for(let i=0;i<20000;i++){const angle=i*2.39996323,rad=32*Math.sqrt(i)*Math.max(1,g.r/160);x=Math.cos(angle)*rad;y=Math.sin(angle)*rad;if(placed.every(p=>Math.hypot(x-p.x,y-p.y)>g.r+p.r+85))break}g.x=x;g.y=y;placed.push(g);nodes.set(g.key,g);
    
    // Spread vertices within cloud; detailed album/song clusters expand around selected artist.
    g.artists.forEach((a,i)=>{const rad=g.artists.length===1?0:(g.r-35)*Math.sqrt((i+.35)/g.artists.length);const angle=i*2.39996323;a.x=g.x+Math.cos(angle)*rad;a.y=g.y+Math.sin(angle)*rad;a.color=g.color;a.r=7+Math.min(13,Math.sqrt(a.albums.length)*1.4);nodes.set(a.key,a);
      a.albums.forEach((b,j)=>{const rr=30+Math.sqrt(j+1)*21,ang=j*2.39996323;nodes.set('b:'+b.id,{key:'b:'+b.id,id:b.id,label:b.title,kind:'album',data:b,parent:a.key,x:a.x+rr*Math.cos(ang),y:a.y+rr*Math.sin(ang),r:5.5,color:a.color})})
    });
  }
  return {nodes,artists,clouds,albumMap};
}

self.onmessage=e=>{try{self.postMessage({graph:v9Layout(e.data)})}catch(err){self.postMessage({error:String(err)})}};
