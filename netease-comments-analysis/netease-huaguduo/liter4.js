const fs=require("fs"),path=require("path");
const api=require("/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api");
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function call(name,p,retries=4){
 for(let i=0;i<retries;i++){
  try{ const r=await api[name](p); if(r.body&&r.body.code===200) return r.body; }catch(e){}
  await sleep(900*(i+1));
 }
 return null;
}
(async()=>{
 const all=[];
 for(let off=0;off<200;off+=100){
  const b=await call("artist_songs",{id:12055057,order:"time",limit:100,offset:off});
  if(!b||!b.songs||!b.songs.length)break;
  all.push(...b.songs);
  await sleep(500);
 }
 const songs=all.map(s=>({id:s.id,name:s.name,ar:(s.ar||[]).map(a=>a.name).join("/"),al:s.al&&s.al.name,pub:s.publishTime?new Date(s.publishTime).toISOString().slice(0,10):""}));
 fs.writeFileSync(path.join(__dirname,"litterzy-all-songs.json"),JSON.stringify(songs,null,2));
 console.log("total",songs.length);
 for(const s of songs.slice(0,40)) console.log(s.pub,s.id,"|",s.name,"|",s.ar,"|",s.al);
})().catch(e=>{console.error(e);process.exit(1)});
