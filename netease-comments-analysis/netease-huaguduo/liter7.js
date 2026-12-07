const api=require("/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api");
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const fmt=t=>t?new Date(t).toLocaleString("zh-CN",{timeZone:"Asia/Shanghai",hour12:false}):"";
(async()=>{
 const ly=await api.lyric({id:2698007457});
 console.log("LYRIC:\n",(ly.body.lrc&&ly.body.lrc.lyric)||"none");
 console.log("\n=== comments 别来有恙 ===");
 for(let off=0;off<100;off+=100){
  const b=(await api.comment_music({id:2698007457,limit:100,offset:off})).body;
  for(const c of b.comments||[]) console.log(`[${fmt(c.time)}][赞${c.likedCount||0}] ${(c.user&&c.user.nickname)||""}: ${String(c.content||"").trim()}`);
  if(!b.more)break;
 }
})().catch(e=>{console.error(e);process.exit(1)});
