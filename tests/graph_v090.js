const vm=require('node:vm'),fs=require('node:fs'),assert=require('node:assert/strict');
const src=fs.readFileSync('static/v9.js','utf8');
const ctx=vm.createContext({});
vm.runInContext(src.slice(src.indexOf('const v9Palette'),src.indexOf('function v9Treemap'))+'\nthis.layout=v9Layout;',ctx);
const data=Array.from({length:3000},(_,i)=>({id:'b'+i,title:'Album '+i,artist_id:'a'+(i%1300),name:'Artist '+(i%1300),genres:i%9===0?['Rock','Pop']:['Genre '+(i%25)],song_count:12}));
const g=ctx.layout(data);
assert.equal(g.albumMap.size,3000);assert.equal(g.artists.size,1300);assert.equal(g.nodes.size,3000+1300+g.clouds.size);
assert(g.clouds.get('Pop').members.length>0);assert(g.clouds.get('Rock').members.length>0);
for(const a of g.nodes.values())assert(Number.isFinite(a.x)&&Number.isFinite(a.y));
const clouds=[...g.clouds.values()];for(let i=0;i<clouds.length;i++)for(let j=i+1;j<clouds.length;j++){const a=clouds[i],b=clouds[j];assert(Math.hypot(a.x-b.x,a.y-b.y)>a.r+b.r)}
const g2=ctx.layout(data);assert.equal(g.nodes.get('b:b100').x,g2.nodes.get('b:b100').x);
console.log('Continuous 3,000-album layout, cross-genre links, finite coordinates, and non-overlap verified.');
