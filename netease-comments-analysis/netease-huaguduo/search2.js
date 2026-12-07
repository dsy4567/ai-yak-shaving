const api=require("/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api");
(async()=>{
 for(const kw of ["花骨朵","花骨朵 亚细亚"]){
  const res=await api.cloudsearch({keywords:kw,type:1,limit:30});
  console.log("=== ",kw,"total",res.body.result&&res.body.result.songCount);
  for(const s of (res.body.result&&res.body.result.songs)||[]){
   console.log(s.id,"|",s.name,"|",(s.ar||[]).map(a=>a.name).join("/"),"|",s.al&&s.al.name);
  }
 }
})().catch(e=>{console.error(e);process.exit(1)});
