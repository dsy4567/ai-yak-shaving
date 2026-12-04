# Slopstrap 本地注入器

## 它是什么

[slopstrap.mikelacher.com](https://slopstrap.mikelacher.com/) 是一个恶搞版 CSS 框架（"Enterprise-Grade Vibecoded CSS Framework"），
把网页批量改造成典型 LLM 生成 SaaS 落地页的样子：紫青渐变标题、Inter 字体 + 一个斜体衬线单词、
闪烁的"All Systems Operational"绿点、4px 彩色左边框、bento 网格、玻璃卡片、假 logo 跑马灯、
Dr. Sarah Chen 五星好评、手写马克笔下划线、emoji 标题、"It's not just X — it's Y" 文案。

v4.2.0，零依赖，仅 `dist/slopstrap.css` + `dist/slopstrap.js` 两个文件。

## 本目录结构

| 路径 | 作用 |
| --- | --- |
| `dist/slopstrap.css` | 官方样式表（约 50KB，全部规则作用域在 `.slop-body` / `.slop-scope` 下） |
| `dist/slopstrap.js` | 官方运行时 UMD，挂 `window.Slopstrap` |
| `serve.py` | 本地静态服务器（8787），带 CORS + Private-Network-Access 头 |
| `console-slop.js` | 注入脚本：在任意站点控制台粘贴即生效 |
| `index.html` | 服务器首页，带"复制代码 / 本页演示"按钮 |
| `plain-test.html` | 纯语义、零 CSS 的虚构公司介绍页，用作注入测试基准 |

## 用法

```bash
~/pyvenv/bin/python /home/dsy/Projects/temp/slopstrap/serve.py   # 默认 127.0.0.1:8787
```

然后任意网页 F12 → Console → 粘贴 `console-slop.js` 全文 → 回车。

还原：`Slopstrap.unslopify(document.querySelector('body'))` 或直接刷新。

## 关键实现点

- **为什么用 fetch + 内联 `<style>`/`new Function`，而不是直接 `<script src>`**：
  目标站 CSP 的 `script-src` 会拦掉外部脚本，但控制台里的 eval 不受 CSP 约束；
  样式同理，取文本塞进 `<style>` 可绕开 `style-src` 对外部样式表的限制。
- **为什么 `Access-Control-Allow-Private-Network: true`**：Chrome 的 PNA 预检会拦
  "公网 https 页面 → 本机 localhost" 的请求，必须显式回这个头。
- **混合内容**：`127.0.0.1` 属于 potentially trustworthy origin，https 页面可以直接 fetch，
  不会被判定为 mixed content。
- **`slopify()` 的行为**：给目标元素打 `.slop-scope`/`.slop-grid-bg`，在首个 `h1/h2` 前插
  eyebrow 药丸 + 绿点、把标题最后一个词改成渐变斜体衬线、给 `p` 加 `.slop-muted`、
  把 `article/section/blockquote` 变玻璃卡片、把 `ul>li` 变三列图标卡、按钮变渐变 CTA，
  末尾追加假 logo 跑马灯 + 3 条假好评。首次调用会把 `innerHTML` 快照存进 WeakMap 供还原。
- **副作用**：`slopify` 会重写 `h1` 和 `li` 的 innerHTML，原有事件监听会丢失；
  对 React/Vue 等 SPA，接管后组件再渲染可能报错。整站改造 `body` 属破坏性操作，仅客户端临时生效。

## 浓度等级（`data-slop-level` / `Slopstrap.setLevel()`）

1. 微妙的 YC 创业风　2. 一般　3. 峰值手搓 AI 风（默认）　4. 过载，额外的光标撒花轨迹

## 常用 API

```js
Slopstrap.slopify('#main')                     // 只改造某容器
Slopstrap.unslopify(document.body)             // 还原
Slopstrap.setLevel(4)                          // 调浓度
Slopstrap.sparkleBurst(100, 100, 10)           // 撒花
Slopstrap.renderProse('#x', 'ai', 2)           // 塞行业腔文案：saas|ai|fintech|robotics|devices|defense
```

## 验证记录

无头 Chrome（`--headless=new --allow-file-access-from-files`）加载一个纯语义 HTML 页并引入
`console-slop.js`，`--dump-dom` 结果确认：`slop-body` / `slop-grid-bg` / `slop-orb-layer` /
`slop-serif-emphasis` / `slop-dot-green` / `slop-card` / `slop-btn-primary` / `slop-icon-box` /
`data-slop-marquee` / Sarah Chen 好评 均已生成，`data-slop-level="3"` 生效。
