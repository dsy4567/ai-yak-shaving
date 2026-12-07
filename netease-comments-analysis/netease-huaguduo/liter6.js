const fs=require("fs"),path=require("path");
const api=require("/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api");
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const songs=JSON.parse(fs.readFileSync(path.join(__dirname,"litterzy-all-songs.json"),"utf8"));
const RE=/(欠款|欠钱|欠债|欠了|还债|还钱|催债|索赔|赔款|官司|被告|起诉|825|82\.5|12w|12W|老赖|卷款|借条|债务|赔偿)/;
const fmt=t=>t?new Date(t).toLocaleString("zh-CN",{timeZone:"Asia/Shanghai",hour12:false}):"";
async function call(name,p,retries=4){
 for(let i=0;i<retries;i++){
  try{ const r=await api[name](p); if(r.body&&r.body.code===200) return r.body; }catch(e){}
  await sleep(700*(i+1));
 }
 return null;
}
(async()=>{
 let out="";
 for(const s of songs){
  const sets=[];
  const hot=await call("comment_hot",{id:s.id,type:0,limit:100,offset:0});
  if(hot) sets.push(...(hot.hotComments||[]));
  await sleep(180);
  const mus=await call("comment_music",{id:s.id,limit:100,offset:0});
  if(mus) sets.push(...(mus.comments||[]),...(mus.topComments||[]),...(mus.hotComments||[]));
  const seen=new Set(), hits=[];
  for(const c of sets){ if(seen.has(c.commentId))continue; seen.add(c.commentId); if(RE.test(String(c.content||""))) hits.push(c); }
  if(hits.length){
   out+=`\n\n##### ${s.name} - ${s.ar} (id ${s.id}) 命中 ${hits.length}\n`;
   for(const c of hits){
    const r=c.beReplied&&c.beReplied[0];
    out+=`[${fmt(c.time)}][赞${c.likedCount||0}] ${(c.user&&c.user.nickname)||"匿名"}${r?`（回复 @${(r.user&&r.user.nickname)||""}）`:""}: ${String(c.content||"").trim()}\n`;
   }
   console.log("HIT",s.name,hits.length);
  }
  await sleep(180);
 }
 fs.writeFileSync(path.join(__dirname,"litterzy-debt-comments3.txt"),out,"utf8");
 console.log("done",out.length);
})().catch(e=>{console.error(e);process.exit(1)});
