/* ============================================================================
   SLOPSTRAP 控制台注入脚本
   ----------------------------------------------------------------------------
   用法：先运行 serve.py，然后在任意网页按 F12 → Console → 整段粘贴 → 回车。
   改 LEVEL 调浓度；改 SCOPE 只改造页面里某一块。
   还原：Slopstrap.unslopify(document.querySelector(SCOPE))
   ========================================================================== */
(async function slopApply() {
  'use strict';

  const BASE = 'http://127.0.0.1:8787'; // serve.py 默认地址
  const LEVEL = 3;                      // 1 微妙的 YC 创业风 | 2 一般 | 3 峰值手搓 AI 风 | 4 过载（带光标撒花）
  const SCOPE = 'body';                 // 想只改造某个容器就填选择器，如 'main' / '#app'
  const FONTS =
    'https://fonts.googleapis.com/css2?family=Instrument+Serif:ital@1' +
    '&family=Inter:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;600;700&display=swap';

  const log = (...a) =>
    console.log(
      '%c✨ SLOPSTRAP %c',
      'background:linear-gradient(135deg,#6366f1,#a855f7,#06b6d4);color:#fff;padding:2px 8px;border-radius:6px;font-weight:700',
      'background:transparent',
      ...a
    );

  // 重复运行就先还原，避免二次套娃把 DOM 弄花
  if (window.__slopApplied && window.Slopstrap) {
    window.Slopstrap.unslopify(document.querySelector(SCOPE) || document.body);
    window.__slopApplied = false;
  }

  const getText = async (url) => {
    const res = await fetch(url, { cache: 'no-store' });
    if (!res.ok) throw new Error(`${url} → HTTP ${res.status}`);
    return res.text();
  };

  try {
    // 1. 字体（Inter / Instrument Serif 斜体 / JetBrains Mono）
    if (!document.querySelector('link[data-slop-fonts]')) {
      const link = document.createElement('link');
      link.rel = 'stylesheet';
      link.href = FONTS;
      link.setAttribute('data-slop-fonts', '');
      document.head.appendChild(link);
    }

    // 2. 样式表：取本地 CSS 文本后内联进 <style>，不会被目标站 CSP 拦
    const css = await getText(`${BASE}/dist/slopstrap.css`);
    let styleEl = document.getElementById('slopstrap-injected-css');
    if (!styleEl) {
      styleEl = document.createElement('style');
      styleEl.id = 'slopstrap-injected-css';
      document.head.appendChild(styleEl);
    }
    styleEl.textContent = css;

    // 3. 运行时：优先在控制台上下文里 eval（不受目标站 CSP 限制）
    if (!window.Slopstrap) {
      const js = await getText(`${BASE}/dist/slopstrap.js`);
      try {
        new Function(js)();
      } catch (e) {
        // 兜底：直接挂 <script src>，只在目标站 CSP 比较宽松时可用
        await new Promise((resolve, reject) => {
          const s = document.createElement('script');
          s.src = `${BASE}/dist/slopstrap.js`;
          s.onload = resolve;
          s.onerror = () => reject(new Error('目标站 CSP 拦截了外部 <script src>'));
          document.head.appendChild(s);
        });
      }
    }
    if (!window.Slopstrap) throw new Error('Slopstrap 未挂载，脚本可能被拦截');

    const S = window.Slopstrap;

    // 4. 页面外壳：深色网格底 + 弥散光球
    document.body.classList.add('slop-body', 'slop-grid-bg');
    if (!document.querySelector('.slop-orb-layer')) {
      const orbs = document.createElement('div');
      orbs.className = 'slop-orb-layer';
      orbs.setAttribute('aria-hidden', 'true');
      orbs.innerHTML =
        '<div class="slop-orb slop-orb-purple"></div>' +
        '<div class="slop-orb slop-orb-cyan"></div>' +
        '<div class="slop-orb slop-orb-pink"></div>' +
        '<div class="slop-orb slop-orb-emerald"></div>';
      document.body.insertBefore(orbs, document.body.firstChild);
    }

    // 5. 浓度 + 自动改造
    S.setLevel(LEVEL);
    const target = document.querySelector(SCOPE) || document.body;
    S.slopify(target);
    S.sparkleBurst(window.innerWidth / 2, window.innerHeight * 0.28, 14);
    window.__slopApplied = true;

    log(`已上料 ✅ 浓度 ${S.getLevel()} / 范围 ${SCOPE}`);
    log(`还原：Slopstrap.unslopify(document.querySelector('${SCOPE}') || document.body)`);
    log('调浓度：Slopstrap.setLevel(1|2|3|4)  撒花：Slopstrap.sparkleBurst(100,100,10)');
  } catch (err) {
    console.error(
      '%c[SLOPSTRAP] 注入失败%c',
      'color:#fff;background:#e11d48;padding:1px 6px;border-radius:4px',
      'background:transparent',
      err,
      '\n排查：1) serve.py 是否在跑 2) 端口是否 8787 3) 目标站 CSP 是否拦了 connect-src 到本机'
    );
  }
})();
