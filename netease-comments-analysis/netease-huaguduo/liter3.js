const fs=require("fs"),path=require("path");
const api=require("/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api");
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const songs=JSON.parse(fs.readFileSync(path.join(__dirname,"litterzy-songs.json"),"utf8"));
const RE=/(欠款|欠钱|欠了|还钱|借钱|催债|825|82\.5|12w|12W|债|老赖|跑了|骗钱|卷款)/;
const fmt=t=>t?new Date(t).toLocaleString("zh-CN",{timeZone:"Asia/Shanghai",hour12:false}):"";
async function call(name,p,retries=4){
 for(let i=0;i<retries;i++){
  try{ const r=await api[name](p); if(r.body&&r.body.code===200) return r.body; }catch(e){}
  await sleep(900*(i+1));
 }
 return null;
}
(async()=>{
 let out=""; let hitSongs=0, scanned=0;
 for(const s of songs.slice(0,45)){
  const b=await call("comment_music",{id:s.id,limit:100});
  scanned++;
  if(!b) continue;
  const list=[...(b.comments||[]),...(b.topComments||[]),...(b.hotComments||[])];
  const seen=new Set(), hits=[];
  for(const c of list){
   if(seen.has(c.commentId))continue; seen.add(c.commentId);
   if(RE.test(String(c.content||""))) hits.push(c);
  }
  if(hits.length){
   hitSongs++;
   out+=`\n\n##### ${s.name} - ${s.ar} (id ${s.id}) 总评论 ${b.total} 命中 ${hits.length}\n`;
   for(const c of hits){
    const r=c.beReplied&&c.beReplied[0];
    out+=`[${fmt(c.time)}][赞${c.likedCount||0}] ${(c.user&&c.user.nickname)||"匿名"}${r?`（回复 @${(r.user&&r.user.nickname)||""}）`:""}: ${String(c.content||"").trim()}\n`;
   }
   console.log("HIT",s.name,hits.length,"/",b.total);
  }
  await sleep(350);
 }
 console.log("scanned",scanned,"hitSongs",hitSongs);
 fs.writeFileSync(path.join(__dirname,"litterzy-debt-comments.txt"),out,"utf8");
})().catch(e=>{console.error(e);process.exit(1)});
