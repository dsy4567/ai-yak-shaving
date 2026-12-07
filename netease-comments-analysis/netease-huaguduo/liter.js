const api=require("/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api");
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function call(name,p){
 for(let i=0;i<5;i++){
  try{ const r=await api[name](p); if(r.body&&r.body.code===200) return r.body; console.error("code",r.body&&r.body.code); }
  catch(e){ console.error("try",i+1,e.message); }
  await sleep(1500*(i+1));
 }
 throw new Error("failed "+name+" "+JSON.stringify(p));
}
(async()=>{
 for(const kw of ["litterzy","李特基"]){
  const b=await call("cloudsearch",{keywords:kw,type:100,limit:10});
  console.log("=== artist",kw);
  for(const a of (b.result&&b.result.artists)||[]) console.log(a.id,"|",a.name,"|",(a.alias||[]).join("/"),"|",a.albumSize,"|",a.musicSize);
  await sleep(800);
 }
})().catch(e=>{console.error(e.message);process.exit(1)});
