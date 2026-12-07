const fs=require("fs"),path=require("path");
const api=require("/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api");
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const targets=[[3438968283,"花骨朵（洛天依×亚细亚）"],[3459752385,"花骨朵（亚细亚独唱）"]];
const fmt=t=>t?new Date(t).toLocaleString("zh-CN",{timeZone:"Asia/Shanghai",hour12:false}):"";
(async()=>{
 let out="";
 for(const [id,name] of targets){
  const all=[];
  for(let off=0;off<300;off+=100){
   const b=(await api.comment_music({id,limit:100,offset:off})).body;
   const list=b.comments||[];
   all.push(...list);
   fs.appendFileSync(path.join(__dirname,"dbg.log"),`${id} off=${off} got=${list.length} more=${b.more}\n`);
   if(!b.more||!list.length) break;
   await sleep(500);
  }
  out+=`\n\n${"#".repeat(6)} ${name} id ${id} 抓取 ${all.length}\n`;
  for(const c of all){
   const r=c.beReplied&&c.beReplied[0];
   out+=`[${fmt(c.time)}][赞${c.likedCount||0}] ${(c.user&&c.user.nickname)||"匿名"}${r?`（回复 @${(r.user&&r.user.nickname)||""}）`:""}: ${String(c.content||"").trim()}\n`;
  }
  console.log("OK",id,all.length);
  await sleep(500);
 }
 fs.writeFileSync(path.join(__dirname,"huaguduo-latest300.txt"),out,"utf8");
})().catch(e=>{console.error(e);process.exit(1)});
