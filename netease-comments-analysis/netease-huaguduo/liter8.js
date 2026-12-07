const fs=require("fs"),path=require("path");
const api=require("/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api");
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const RE=/(litterzy|李特基|欠|825|82\.5|12w|12W|赔|官司|起诉|AI|ai|侵权|索赔)/;
const fmt=t=>t?new Date(t).toLocaleString("zh-CN",{timeZone:"Asia/Shanghai",hour12:false}):"";
async function call(name,p,retries=4){
 for(let i=0;i<retries;i++){
  try{ const r=await api[name](p); if(r.body&&r.body.code===200) return r.body; }catch(e){}
  await sleep(800*(i+1));
 }
 return null;
}
(async()=>{
 let out="", total=0, kept=0;
 for(let off=0;off<1500;off+=100){
  const b=await call("comment_music",{id:3438968283,limit:100,offset:off});
  if(!b) break;
  total=b.total;
  for(const c of b.comments||[]){
   kept++;
   if(RE.test(String(c.content||""))){
    const r=c.beReplied&&c.beReplied[0];
    const pid=c.parentCommentId||"";
    out+=`[${fmt(c.time)}][赞${c.likedCount||0}][cid${c.commentId}][pid${pid}] ${(c.user&&c.user.nickname)||""}${r?`（回复 @${(r.user&&r.user.nickname)||""}）`:""}: ${String(c.content||"").trim()}\n`;
   }
  }
  if(!b.more) break;
  await sleep(300);
 }
 fs.writeFileSync(path.join(__dirname,"huaguduo-litterzy-threads.txt"),out,"utf8");
 console.log("scanned",kept,"total",total,"hits",out.split("\n").length);
})().catch(e=>{console.error(e);process.exit(1)});
