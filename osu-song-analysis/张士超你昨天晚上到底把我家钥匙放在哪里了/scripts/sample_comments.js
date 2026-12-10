// 对高评论量歌曲做分层抽样：按 offset 等距取 100 条，用于估算年份分布
const fs = require('fs');
const path = require('path');
const api = require('/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api');
const OUT = path.join(__dirname, '..', 'data');

(async () => {
  const id = 41602869;
  const total = 29263;
  const offsets = [];
  for (let o = 0; o < total; o += 2500) offsets.push(o);
  const rows = [];
  for (const offset of offsets) {
    let list = [];
    for (let attempt = 0; attempt < 3; attempt++) {
      try {
        const r = await api.comment_music({ id, limit: 100, offset });
        list = (r.body && r.body.comments) || [];
        break;
      } catch (e) {
        console.log('retry', offset, String(e).slice(0, 80));
        await new Promise((res) => setTimeout(res, 1500));
      }
    }
    rows.push(...list);
    console.log('offset', offset, 'got', list.length);
    await new Promise((res) => setTimeout(res, 350));
  }
  fs.writeFileSync(path.join(OUT, 'original2016_stratified.json'), JSON.stringify(rows, null, 2));
  console.log('total sampled', rows.length);
})();
