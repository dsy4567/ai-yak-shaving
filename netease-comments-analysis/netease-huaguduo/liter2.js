const fs=require("fs"),path=require("path");
const api=require("/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api");
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function call(name,p,retries=5){
 for(let i=0;i<retries;i++){
  try{ const r=await api[name](p); if(r.body&&r.body.code===200) return r.body; }catch(e){}
  await sleep(1200*(i+1));
 }
 return null;
}
(async()=>{
 const b=await call("artist_songs",{id:12055057,order:"hot",limit:100,offset:0});
 if(!b){console.log("no data");return;}
 const songs=(b.songs||[]).map(s=>({id:s.id,name:s.name,ar:(s.ar||[]).map(a=>a.name).join("/"),al:s.al&&s.al.name,dt:s.dt}));
 console.log("songs",songs.length);
 fs.writeFileSync(path.join(__dirname,"litterzy-songs.json"),JSON.stringify(songs,null,2));
 for(const s of songs.slice(0,40)) console.log(s.id,"|",s.name,"|",s.ar,"|",s.al);
})().catch(e=>{console.error(e);process.exit(1)});
