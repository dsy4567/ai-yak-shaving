const fs=require("fs"),path=require("path");
const api=require("/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api");
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const ids=[3438968283,3459752385,3455184919,3444158332];
const fmt=t=>t?new Date(t).toLocaleString("zh-CN",{timeZone:"Asia/Shanghai",hour12:false}):"";
(async()=>{
 const d=(await api.song_detail({ids:ids.join(",")})).body;
 let out="";
 for(const s of d.songs||[]){
  console.log("DETAIL",s.id,"|",s.name,"|",(s.ar||[]).map(a=>a.name).join("/"),"|",s.al&&s.al.name,"|",s.publishTime&&new Date(s.publishTime).toISOString().slice(0,10),"|",s.dt);
 }
 for(const id of ids){
  let body={};
  try{ body=(await api.comment_music({id,limit:50})).body; }catch(e){ console.error(id,e.message); continue; }
  const latest=body.comments||[];
  const hot=[...(body.topComments||[]),...(body.hotComments||[])];
  out+=`\n\n${"#".repeat(6)} id ${id} 总评论 ${body.total}\n`;
  out+=`\n--- 最新 ${latest.length} 条 ---\n`;
  for(const c of latest){
   const r=c.beReplied&&c.beReplied[0];
   out+=`[${fmt(c.time)}][赞${c.likedCount||0}] ${(c.user&&c.user.nickname)||"匿名"}${r?`（回复 @${(r.user&&r.user.nickname)||""}）`:""}: ${String(c.content||"").trim()}\n`;
  }
  out+=`\n--- 热门/置顶 ${hot.length} 条 ---\n`;
  for(const c of hot){
   out+=`[${fmt(c.time)}][赞${c.likedCount||0}] ${(c.user&&c.user.nickname)||"匿名"}: ${String(c.content||"").trim()}\n`;
  }
  console.log("OK",id,"total",body.total,"latest",latest.length,"hot",hot.length);
  await sleep(400);
 }
 fs.writeFileSync(path.join(__dirname,"huaguduo-raw.txt"),out,"utf8");
})().catch(e=>{console.error(e);process.exit(1)});
