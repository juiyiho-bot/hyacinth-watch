{
const $ = id => document.getElementById(id), H = window.HW;
const el = (t, txt, attr = {}) => { const e = document.createElement(t); if (txt != null) e.textContent = txt; for (const k in attr) k.startsWith('on') ? e.addEventListener(k.slice(2), attr[k]) : e.setAttribute(k, attr[k]); return e; };
const pct = v => v == null ? '–' : (v * 100).toFixed(1) + '%', ha = m => (m / 1e4).toFixed(2) + ' 公頃';
const say = t => { $('msg').textContent = t; };
const LAYERS = { cls: ['漂浮植生判釋', '分類結果'], rgb: ['自然色', 'RGB'], ndvi: ['植生指標', 'NDVI'], fai: ['漂浮藻類指標', 'FAI'] };
const CLS = [null, [201, 190, 168], [120, 178, 214], [240, 130, 205], [168, 16, 140]], CLSN = ['無觀測', '裸地或其他', '水面', '漂浮植生（稀疏）', '漂浮植生（濃密）'];
const RAMP = { ndvi: [[-.2, [40, 80, 140]], [.1, [222, 214, 190]], [.4, [150, 190, 90]], [.85, [10, 80, 40]]], fai: [[-.05, [30, 60, 120]], [.02, [235, 232, 240]], [.12, [214, 120, 200]], [.32, [110, 10, 95]]] };
const rampAt = (k, v) => { const r = RAMP[k]; let i = 1; while (i < r.length - 1 && v > r[i][0]) i++; const t = Math.min(1, Math.max(0, (v - r[i - 1][0]) / (r[i][0] - r[i - 1][0]))); return r[i - 1][1].map((c, j) => c + (r[i][1][j] - c) * t); };
const S = { index: null, root: '', site: null, a: null, b: null, layer: 'cls', th: null, split: 50, op: 1, view: null, poly: null, draw: null, domain: null, base0: null, series: [], kind: 'grow', mode: 'near', near: null, hist: null, found: [], hi: null, list: [], cache: new Map(), tiles: new Map(), custom: false, play: null };
const cv = $('cv'), cx = cv.getContext('2d');

// ---- 資料 ----
async function bitmapData(url) {
  const r = await fetch(url); if (!r.ok) throw Error(url);
  const bm = await createImageBitmap(await r.blob(), { colorSpaceConversion: 'none', premultiplyAlpha: 'none' });
  const c = new OffscreenCanvas(bm.width, bm.height), x = c.getContext('2d', { willReadFrequently: true });
  x.drawImage(bm, 0, 0); return x.getImageData(0, 0, bm.width, bm.height);
}
const dir = () => `${S.root}/${S.site.id}/${S.mode === 'hist' ? 'hist/' : ''}`;
const need = () => S.site.id + S.mode + '/';
// 十年影像的監測範圍逐年不同
async function domOf(date) {
  if (S.poly || S.mode !== 'hist') return S.domain;
  const k = need() + 'dom' + date.slice(0, 4);
  if (!S.cache.has(k)) S.cache.set(k, bitmapData(dir() + `domain_${date.slice(0, 4)}.png`).then(({ data }) => { const m = new Uint8Array(data.length / 4); for (let i = 0; i < m.length; i++) m[i] = data[i * 4] > 127 ? 1 : 0; return m; }));
  return S.cache.get(k);
}
async function idx(date) {
  const k = need() + date;
  if (!S.cache.has(k)) {
    const old = [...S.cache.keys()].filter(q => !q.includes('dom')); if (old.length > 20) S.cache.delete(old[0]);   // 播放十年影像時控制記憶體
    S.cache.set(k, bitmapData(dir() + date + '_idx.png').then(d => d.data));
  }
  try { return await S.cache.get(k); } catch (e) { S.cache.delete(k); throw e; }
}
async function picture(date, layer) {
  const g = S.site.grid, c = new OffscreenCanvas(g.w, g.h), x = c.getContext('2d');
  if (layer === 'rgb') { x.putImageData(await bitmapData(dir() + date + '_rgb.jpg'), 0, 0); return c; }
  const px = await idx(date), im = x.createImageData(g.w, g.h), o = im.data;
  if (layer === 'cls') {
    const k = H.classify(px, S.th), dm = await domOf(date);
    // 水域外只顯示自然色，避免把農田看成漂浮植生
    o.set((await bitmapData(dir() + date + '_rgb.jpg')).data);
    for (let i = 0; i < k.length; i++) if (dm[i] && k[i]) o.set(CLS[k[i]], i * 4);
  } else {
    const ch = layer === 'ndvi' ? 0 : 1, lut = Array.from({ length: 256 }, (_, v) => rampAt(layer, H.LUT[layer][v]));
    for (let i = 0; i < px.length; i += 4) if (px[i]) { o.set(lut[px[i + ch]], i); o[i + 3] = 255; }
  }
  x.putImageData(im, 0, 0); return c;
}
let tick = 0;
async function refresh() {
  if (S.play) { S.play.frames.clear(); return frame(S.play.i); }
  if (!S.a) return;
  const n = ++tick;
  try {
    if (S.mode === 'hist' && !S.poly) { const m = await domOf(S.b); if (n !== tick) return; S.domain = m; edge(); }
    const [pa, pb] = await Promise.all([picture(S.a, S.layer), picture(S.b, S.layer)]);
    if (n !== tick) return; S.pa = pa; S.pb = pb;
    const g = S.site.grid, st = [];
    for (const d of [S.a, S.b]) st.push(H.stats(H.classify(await idx(d), S.th), await domOf(d), g.px_m2));
    if (n !== tick) return; kpi(st);
  } catch (e) { say('影像載入失敗，請重新整理再試。'); }
  $('tagA').textContent = S.a; $('tagB').textContent = S.b; legend(); chart(); heatOn(); paint();
}
function kpi([a, b]) {
  const box = $('kpi'); box.replaceChildren();
  const d = a.cover == null || b.cover == null ? null : (b.cover - a.cover) * 100;
  for (const [t, v] of [[S.play ? '本期覆蓋率' : 'B 期覆蓋率', pct(b.cover)], [S.play ? '較前一期' : '較 A 期', d == null ? '–' : (d > 0 ? '+' : '') + d.toFixed(1) + ' 百分點'], [S.play ? '本期漂浮植生' : 'B 期漂浮植生', ha(b.veg_m2)], [S.play ? '本期可觀測' : 'B 期可觀測', (b.clear * 100).toFixed(0) + '%']]) { const s = el('span', t); s.prepend(el('b', v)); box.append(s); }
}
function setDomain() {
  const g = S.site.grid;
  S.domain = S.poly ? H.rasterize(S.poly, g) : S.base0; edge(); S.found = []; S.hi = null; showPatches(null);
}
function edge() {
  const g = S.site.grid;
  const c = new OffscreenCanvas(g.w, g.h), x = c.getContext('2d'), im = x.createImageData(g.w, g.h), m = S.domain;
  for (let i = 0; i < m.length; i++) { const X = i % g.w; if (m[i] && (!m[i - 1] || !m[i + 1] || !m[i - g.w] || !m[i + g.w] || !X || X === g.w - 1)) im.data.set([255, 210, 63, 255], i * 4); }
  x.putImageData(im, 0, 0); S.edge = c;
  const n = m.reduce((s, v) => s + (v ? 1 : 0), 0) * g.px_m2;
  const z = S.poly ? null : S.sum; $('domainHint').textContent = (S.poly ? '使用你圈繪或匯入的範圍，' : S.site.domain_type === 'polygon' && S.site.id !== 'demo' ? '固定的渠道範圍，' : S.mode === 'hist' ? `${S.b ? S.b.slice(0, 4) : ''} 年的監測範圍，` : S.site.domain_type === 'observed' ? '以近一年實測水面定出的範圍，' : S.site.domain_type === 'polygon' ? '使用河段設定的水域範圍，' : '依歷次水面自動推估，建議改用圈繪範圍，') + ha(n) + '。' + (z ? `河川：${z.rivers.join('、')}。` : '');
  $('polyRow').hidden = !S.poly;
}
async function recalc() {
  $('recalc').disabled = true; const id = S.site.id, out = [];
  const withImg = S.site.scenes.filter(s => s.img && !s.bad);
  try {
    for (const [i, s] of withImg.entries()) { say(`重算中 ${i + 1}／${withImg.length}`); out.push({ date: s.date, ...H.stats(H.classify(await idx(s.date), S.th), await domOf(s.date), S.site.grid.px_m2) }); if (S.site.id !== id) return; }
    S.series = out; S.custom = true; say(''); chart();
  } catch { say('有影像載入失敗，曲線未更新。'); } finally { $('recalc').disabled = false; }
}
const defaults = () => { S.th = { ...S.index.settings }; $('thS').value = S.th.ndvi_sparse; $('thD').value = S.th.ndvi_dense; $('thF').value = S.th.fai_min; labels(); };
const labels = () => { $('oS').textContent = S.th.ndvi_sparse.toFixed(2); $('oD').textContent = S.th.ndvi_dense.toFixed(2); $('oF').textContent = S.th.fai_min.toFixed(3); };
async function openSite(id) {
  const keep = S.mode === 'hist';          // 換河段時留在原本的模式
  closePlay(false); tick++; S.a = S.b = S.pa = S.pb = null; S.poly = null; endDraw(); $('pop').hidden = true; S.cache.clear(); S.edge = null; S.river = null; S.sum = null; S.site = null; S.found = []; showPatches(null); S.near = S.hist = null; S.mode = 'near'; modeUI(); ten(); $('empty').hidden = true; $('panel').hidden = false; $('demoBar').textContent = id === 'demo' ? '模擬示範資料：這個河段、影像與數值都是電腦產生的，不是實際觀測。' : '這裡是實際河段的水域範圍。衛星影像要完成部署並執行首次更新後才會出現。'; $('tagA').textContent = $('tagB').textContent = ''; $('legend').hidden = false; $('swipe').hidden = false; $('playOpen').hidden = false;
  const row = S.index.sites.find(s => s.id === id);
  let river = null, sum = null;
  if (id !== 'demo') try { const r = await fetch(`masks/${id}.geojson`, { cache: 'no-cache' }); if (r.ok) { const gj = await r.json(); river = H.polygonsOf(gj); sum = gj.summary || null; } } catch {}
  if ($('site').value !== id) return;
  // 還沒有影像的河段：先顯示水域範圍圖
  const none = t => {
    S.site = { ...row, grid: H.gridFor(row.bbox), scenes: [], domain_type: 'polygon' }; S.series = []; S.river = river; S.sum = sum; S.base0 = river ? H.rasterize(river, S.site.grid) : new Uint8Array(S.site.grid.w * S.site.grid.h); S.custom = false;
    $('empty').replaceChildren(el('b', row.name), el('div', t), el('div', row.note)); $('empty').hidden = false; $('panel').hidden = true; $('kpi').replaceChildren(); $('chart').replaceChildren(); $('chartNote').textContent = '尚無影像'; $('legend').hidden = true; $('swipe').hidden = true; $('playOpen').hidden = true; $('attr').textContent = S.index.demo ? '水域範圍：河道圖資' : '水域範圍：河道圖資 · 底圖：內政部國土測繪中心';
    for (const k of ['dateA', 'dateB']) $(k).replaceChildren(); chgHint(); setDomain(); home();
  };
  if (!row.count) return none('這個河段還沒有影像。執行首次更新後就會出現。');
  try {
    const site = await (await fetch(`${S.root}/${id}/site.json`)).json(); S.site = site; S.sum = sum;
    const dm = (await bitmapData(`${S.root}/${id}/domain.png`)).data; if (S.site !== site) return;
    S.base0 = new Uint8Array(site.grid.w * site.grid.h); for (let i = 0; i < S.base0.length; i++) S.base0[i] = dm[i * 4] > 127 ? 1 : 0;
  } catch { return none('資料載入失敗，請重新整理再試。'); }
  S.near = S.site; S.hist = null;
  S.histReady = id === 'demo' ? null : fetch(`${S.root}/${id}/hist/hist.json`, { cache: 'no-cache' }).then(r => r.ok ? r.json() : null).then(h => { if (h && $('site').value === id) { S.hist = h; modeUI(); ten(); chart(); } }).catch(() => {}).finally(() => { if ($('site').value === id && !S.hist) { S.histReady = null; modeUI(); } });
  modeUI();
  await start(none);
  if (keep && S.histReady) { await S.histReady; if (S.hist && $('site').value === id && S.mode !== 'hist') await setMode('hist'); }
}
// 換成近一年或十年的影像清單；want 指定要看的兩個日期
async function setMode(mode, want) {
  closePlay(false);
  if (mode === S.mode && !want) return;
  if (mode !== S.mode) { S.mode = mode; S.site = mode === 'hist' ? { ...S.near, scenes: S.hist.scenes } : S.near; S.poly = null; modeUI(); await start(null, want); }
  else { [S.a, S.b] = want; $('dateA').value = S.a; $('dateB').value = S.b; S.found = []; S.hi = null; showPatches(null); chgHint(); $('pop').hidden = true; await refresh(); }
}
const modeUI = () => { for (const b of document.querySelectorAll('[data-mode]')) { b.setAttribute('aria-pressed', b.dataset.mode === S.mode); b.disabled = b.dataset.mode === 'hist' && !S.hist; }
  const n = S.near?.scenes.filter(s => s.cover != null).length; document.querySelector('[data-mode=near] small').textContent = n ? `${n} 期` : ''; document.querySelector('[data-mode=hist] small').textContent = S.hist ? '2017 年至今' : S.histReady ? '載入中' : '尚無資料'; };
async function start(none, want) {
  const im = S.site.scenes.filter(s => s.img && !s.bad && s.cover != null); S.series = S.site.scenes; S.custom = false;
  if (!im.length) return none && none('這個河段目前沒有晴空足夠的影像。');
  for (const k of ['dateA', 'dateB']) $(k).replaceChildren(...im.map(s => el('option', s.date, { value: s.date })));
  // 預設比較覆蓋率最高的一期與最新一期
  const last = im[im.length - 1], top = im.slice(0, -1).reduce((m, s) => (s.cover ?? -1) > (m.cover ?? -1) ? s : m, im[0]);
  [S.a, S.b] = want || [top.date, last.date]; $('dateA').value = S.a; $('dateB').value = S.b;
  setDomain(); if (!want || !S.view) home(); chgHint(); await refresh();
}
const chgHint = () => { $('chgHint').textContent = S.a ? `比較 ${S.a}（A）到 ${S.b}（B），找出水域內漂浮植生新增或消退的相連區塊。` : ''; };
function setDate(k, d) {
  if (S.play) { const i = S.play.list.findIndex(s => s.date === d); if (i >= 0) { pause(); frame(i); } return; }
  S[k] = d; $(k === 'a' ? 'dateA' : 'dateB').value = d; S.found = []; S.hi = null; showPatches(null); chgHint(); $('pop').hidden = true; refresh(); }

// ---- 地圖 ----
const size = () => [cv.clientWidth, cv.clientHeight];
const toS = (x, y) => { const [w, h] = size(), v = S.view; return [w / 2 + (x - v.x) / v.r, h / 2 - (y - v.y) / v.r]; };
const toW = (x, y) => { const [w, h] = size(), v = S.view; return [v.x + (x - w / 2) * v.r, v.y - (y - h / 2) * v.r]; };
function home() { if (!S.site || !size()[0]) return; const g = S.site.grid, [w, h] = size(); S.view = { x: g.x0 + g.w * g.res / 2, y: g.y0 - g.h * g.res / 2, r: Math.max(g.w * g.res / w, g.h * g.res / h) * 1.02, fit: true }; paint(); }
function zoom(f, sx, sy) { if (!S.view) return; const [w, h] = size(); sx ??= w / 2; sy ??= h / 2; S.view.fit = false; const p = toW(sx, sy); S.view.r = Math.min(200, Math.max(.4, S.view.r * f)); const q = toW(sx, sy); S.view.x += p[0] - q[0]; S.view.y += p[1] - q[1]; paint(); }
const HALF = Math.PI * 6378137;
function drawTiles(w, h) {
  const z = Math.max(7, Math.min(19, Math.round(Math.log2(2 * HALF / 256 / S.view.r)))), t = 2 * HALF / 2 ** z, [x0, y0] = toW(0, 0), [x1, y1] = toW(w, h);
  for (let X = Math.floor((x0 + HALF) / t); X <= (x1 + HALF) / t; X++) for (let Y = Math.floor((HALF - y0) / t); Y <= (HALF - y1) / t; Y++) {
    const k = `${z}/${Y}/${X}`; let im = S.tiles.get(k);
    if (!im) { im = new Image(); im.onload = paint; im.src = `https://wmts.nlsc.gov.tw/wmts/EMAP/default/GoogleMapsCompatible/${k}`; S.tiles.set(k, im); if (S.tiles.size > 400) S.tiles.delete(S.tiles.keys().next().value); }
    if (im.complete && im.naturalWidth) { const [a, b] = toS(X * t - HALF, HALF - Y * t); cx.drawImage(im, a, b, t / S.view.r + .5, t / S.view.r + .5); }
  }
}
let queued = false;
const paint = () => { if (!queued) { queued = true; requestAnimationFrame(() => { queued = false; draw(); }); } };
function path(pts, close) { cx.beginPath(); pts.forEach((p, i) => { const [x, y] = toS(...p); i ? cx.lineTo(x, y) : cx.moveTo(x, y); }); if (close) cx.closePath(); }
function draw() {
  const [w, h] = size(), k = devicePixelRatio || 1; if (cv.width !== Math.round(w * k) || cv.height !== Math.round(h * k)) { cv.width = Math.round(w * k); cv.height = Math.round(h * k); }
  cx.setTransform(k, 0, 0, k, 0, 0); cx.clearRect(0, 0, w, h); if (!S.site || !S.view) return;
  if ($('showBase').checked && !S.index.demo) drawTiles(w, h);
  const g = S.site.grid, [x, y] = toS(g.x0, g.y0), W = g.w * g.res / S.view.r, Hh = g.h * g.res / S.view.r, sx = S.play ? 0 : w * S.split / 100;
  cx.imageSmoothingEnabled = false;
  for (const [im, l, r] of [[S.pa, 0, sx], [S.pb, sx, w]]) if (im) { cx.save(); cx.beginPath(); cx.rect(l, 0, r - l, h); cx.clip(); cx.globalAlpha = S.op; cx.drawImage(im, x, y, W, Hh); cx.restore(); }
  if (S.edge && $('showDomain').checked) cx.drawImage(S.edge, x, y, W, Hh);
  const s = g.res / S.view.r;
  S.found.forEach((p, i) => { const [a, b] = toS(...ctr(p)); cx.fillStyle = i === S.hi ? '#ffd23f' : '#fff'; cx.strokeStyle = '#3d2b7a'; cx.lineWidth = 2;
    if (i === S.hi) { cx.fillStyle = '#ffd23f99'; for (const q of p.px) cx.fillRect(x + q % g.w * s, y + Math.floor(q / g.w) * s, s + .3, s + .3); cx.fillStyle = '#ffd23f'; }
    cx.beginPath(); cx.arc(a, b, 12, 0, 7); cx.fill(); cx.stroke(); cx.fillStyle = '#221b3a'; cx.font = '700 13px sans-serif'; cx.textAlign = 'center'; cx.textBaseline = 'middle'; cx.fillText(i + 1, a, b + 1); });
  if (S.river) { cx.fillStyle = '#3f8fbf'; for (const p of S.river) { cx.beginPath(); for (const r of p) { r.forEach((q, i) => { const [a, b] = toS(...q); i ? cx.lineTo(a, b) : cx.moveTo(a, b); }); cx.closePath(); } cx.fill('evenodd'); } }
  cx.lineWidth = 3; cx.strokeStyle = '#ffd23f';
  if (S.poly) for (const p of S.poly) for (const r of p) { path(r, true); cx.stroke(); }
  if (S.draw) { path(S.draw); cx.stroke(); cx.fillStyle = '#3d2b7a'; for (const p of S.draw) { const q = toS(...p); cx.beginPath(); cx.arc(q[0], q[1], 5, 0, 7); cx.fill(); } }
  if (S.a && !S.play) { cx.fillStyle = '#fff'; cx.fillRect(sx - 1.5, 0, 3, h); }
  const lat = H.toLL(S.view.x, S.view.y)[1], gm = S.view.r * Math.cos(lat * Math.PI / 180), len = [50, 100, 200, 500, 1000, 2000, 5000, 1e4].find(m => m / gm > 60) || 2e4;
  cx.fillStyle = '#fff'; cx.fillRect(12, h - 52, len / gm + 12, 26); cx.fillStyle = '#221b3a'; cx.fillRect(18, h - 32, len / gm, 2); cx.font = '13px sans-serif'; cx.textAlign = 'left'; cx.textBaseline = 'alphabetic'; cx.fillText(len < 1000 ? len + ' m' : len / 1000 + ' km', 18, h - 37);
}
const ctr = p => { const g = S.site.grid; return [g.x0 + (p.cx + .5) * g.res, g.y0 - (p.cy + .5) * g.res]; };
const ptr = new Map(); let moved = 0;
cv.addEventListener('pointerdown', e => { cv.setPointerCapture(e.pointerId); ptr.set(e.pointerId, [e.offsetX, e.offsetY]); if (ptr.size === 1) moved = 0; });
cv.addEventListener('pointermove', e => {
  const p = ptr.get(e.pointerId); if (!p || !S.view) return; const n = [e.offsetX, e.offsetY], d = [n[0] - p[0], n[1] - p[1]];
  S.view.fit = false; if (ptr.size === 1) { moved += Math.abs(d[0]) + Math.abs(d[1]); S.view.x -= d[0] * S.view.r; S.view.y += d[1] * S.view.r; }
  else { moved = 99; const o = [...ptr].find(([i]) => i !== e.pointerId)[1], l0 = Math.hypot(p[0] - o[0], p[1] - o[1]), l1 = Math.hypot(n[0] - o[0], n[1] - o[1]); if (l1 > 5) zoom(l0 / l1, o[0], o[1]); }
  ptr.set(e.pointerId, n); if (moved > 5) $('pop').hidden = true; paint();
});
cv.addEventListener('pointerup', e => { ptr.delete(e.pointerId); if (moved < 6 && S.view) { const w = toW(e.offsetX, e.offsetY); S.draw ? (S.draw.push(w), paint()) : query(w, e.offsetX, e.offsetY); } });
cv.addEventListener('pointercancel', e => ptr.delete(e.pointerId));
cv.addEventListener('wheel', e => { e.preventDefault(); zoom(Math.exp(e.deltaY * .0015), e.offsetX, e.offsetY); $('pop').hidden = true; }, { passive: false });
cv.addEventListener('keydown', e => { const m = { ArrowLeft: [-60, 0], ArrowRight: [60, 0], ArrowUp: [0, 60], ArrowDown: [0, -60] }[e.key]; if (m && S.view) { S.view.x += m[0] * S.view.r; S.view.y += m[1] * S.view.r; paint(); e.preventDefault(); } if (e.key === '+') zoom(.7); if (e.key === '-') zoom(1.4); });
async function query([X, Y], sx, sy) {
  const g = S.site?.grid; if (!g || !S.a) return; const px = Math.floor((X - g.x0) / g.res), py = Math.floor((g.y0 - Y) / g.res), box = $('pop');
  if (px < 0 || py < 0 || px >= g.w || py >= g.h) { box.hidden = true; return; }
  const i = py * g.w + px, d = await Promise.all([idx(S.a), idx(S.b)]), v = d.map(q => q.subarray(i * 4, i * 4 + 4)), ll = H.toLL(X, Y);
  const t = el('table'), add = (...c) => { const r = el('tr'); c.forEach((q, j) => r.append(el(j ? 'td' : 'th', q))); t.append(r); };
  add('', S.a, S.b);
  [['NDVI', 'ndvi', 0, 2], ['FAI', 'fai', 1, 3], ['MNDWI', 'mndwi', 2, 2]].forEach(([n, k, c, f]) => add(n, ...v.map(q => q[0] ? H.LUT[k][q[c]].toFixed(f) : '無觀測')));
  const cls = v.map(q => H.classify(q, S.th)[0]);
  box.replaceChildren(el('b', `${ll[1].toFixed(5)}, ${ll[0].toFixed(5)}`), t, el('div', `A：${CLSN[cls[0]]}`), el('div', `B：${CLSN[cls[1]]}`), el('div', S.domain[i] ? '' : '位於水域範圍外'), el('button', '加入巡查清單', { onclick: () => { addList({ ll, area: null, kind: '點選位置' }); box.hidden = true; } }));
  const [w, h] = size(); box.hidden = false; box.style.left = Math.max(6, Math.min(w - 244, sx + 10)) + 'px'; box.style.top = Math.max(6, Math.min(h - box.offsetHeight - 26, sy + 10)) + 'px';
}
function legend() {
  const L = $('legend'); L.replaceChildren(el('b', LAYERS[S.layer].join(' '))); $('attr').textContent = S.index.demo ? '模擬資料，非實際觀測' : 'Copernicus Sentinel-2 · Element 84 Earth Search · 內政部國土測繪中心';
  if (S.layer === 'cls') for (const c of [4, 3, 2, 1]) { const d = el('div', CLSN[c]), i = el('i'); i.style.background = `rgb(${CLS[c]})`; d.prepend(i); L.append(d); }
  else if (S.layer !== 'rgb') { const r = RAMP[S.layer], lo = r[0][0], hi = r[r.length - 1][0], b = el('div', null, { class: 'bar' }), e = el('div', null, { class: 'ends' }); b.style.background = `linear-gradient(90deg,${r.map(s => `rgb(${s[1]}) ${(s[0] - lo) / (hi - lo) * 100}%`)})`; e.append(el('span', '低 ' + lo), el('span', hi + ' 高')); L.append(b, e); }
}
// ---- 曲線 ----
function chart() {
  const s = $('chart'), w = s.clientWidth, h = 150, d = S.series.filter(q => q.cover != null); s.replaceChildren(); if (!d.length || !w) return;
  const N = (t, a, x) => { const e = document.createElementNS('http://www.w3.org/2000/svg', t); for (const k in a) e.setAttribute(k, a[k]); if (x != null) e.textContent = x; s.append(e); return e; };
  const T = q => Date.parse(q.date + 'T00:00Z'), t0 = T(d[0]), t1 = Math.max(T(d[d.length - 1]), t0 + 864e5), top = Math.max(.1, Math.ceil(Math.max(...d.map(q => q.cover)) * 5) / 5);
  const X = t => 44 + (t - t0) / (t1 - t0) * (w - 68), Y = v => 118 - v / top * 100;
  for (const v of [0, top / 2, top]) { N('line', { class: 'g', x1: 44, x2: w - 14, y1: Y(v), y2: Y(v) }); N('text', { x: 38, y: Y(v) + 4, 'text-anchor': 'end' }, Math.round(v * 100) + '%'); }
  const m = new Date(t0); m.setUTCDate(1); const step = Math.max(1, Math.ceil((t1 - t0) / 2.63e9 / (w / 62))); let px = -99;
  const long = t1 - t0 > 1e11; if (long) for (let y = m.getUTCFullYear() + 1; Date.UTC(y, 0) < t1; y++) { const x = X(Date.UTC(y, 0)); if (x < w - 20 && x > 50) N('text', { x, y: 143, 'text-anchor': 'middle' }, y); }
  for (let i = 0; i < 400 && !long; i++) { m.setUTCMonth(m.getUTCMonth() + step); if (+m > t1) break; const x = X(+m); if (x - px < 52 || x > w - 30) continue; px = x; N('text', { x, y: 143, 'text-anchor': 'middle' }, (m.getUTCMonth() ? '' : m.getUTCFullYear() + '/') + (m.getUTCMonth() + 1) + '月'); }
  for (const [k, c] of [[S.play ? null : S.a, 'var(--a)'], [S.b, 'var(--b)']]) if (k) N('line', { x1: X(T({ date: k })), x2: X(T({ date: k })), y1: 6, y2: 118, stroke: c, 'stroke-width': 3 });
  if (S.mode === 'hist') for (const e of Object.values(S.hist.events || {})) { const x = X(T(e)); if (x >= 44) N('line', { x1: x, x2: x, y1: 14, y2: 118, stroke: '#0b63ce', 'stroke-width': 1.5, 'stroke-dasharray': '3 3' }); }
  N('path', { class: 'l', d: d.map((q, i) => (i ? 'L' : 'M') + X(T(q)).toFixed(1) + ' ' + Y(q.cover).toFixed(1)).join('') });
  for (const q of d) { N('circle', { cx: X(T(q)), cy: Y(q.cover), r: 5 }); const c = N('circle', { class: 'hit', cx: X(T(q)), cy: Y(q.cover), r: 13 }); const t = document.createElementNS('http://www.w3.org/2000/svg', 'title'); t.textContent = `${q.date} 覆蓋率 ${pct(q.cover)}，可觀測 ${Math.round(q.clear * 100)}%`; c.append(t); c.addEventListener('click', () => S.site.scenes.some(z => z.date === q.date && z.img && !z.bad) ? setDate('b', q.date) : say('這一期的影像已移除，只保留統計值。')); }
  $('chartNote').textContent = S.mode === 'hist' && !S.custom ? '藍虛線為每年第一場大雨（估計）' : S.custom ? '依目前門檻與範圍重算' : '預設門檻；點圓點可設為 B 期';
}
// ---- 十年 ----
const heatColor = c => { const t = Math.min(1, Math.sqrt(c / .3)), l = [243, 238, 246], h = [130, 10, 110]; return `rgb(${l.map((v, i) => Math.round(v + (h[i] - v) * t))})`; };
function ten() {
  const has = !!S.hist; $('tenBox').hidden = !has; $('tenNone').hidden = has; $('heat').replaceChildren(); $('events').replaceChildren(); if (!has) return;
  const by = new Map(S.hist.scenes.map(s => [s.date, s])), ev = S.hist.events || {}, years = [...new Set(Object.keys(S.hist.months).map(k => k.slice(0, 4)))];
  $('heat').append(el('span', ''), ...Array.from({ length: 12 }, (_, i) => el('span', i + 1)));
  for (const y of years) {
    $('heat').append(el('span', y));
    for (let m = 1; m <= 12; m++) {
      const k = `${y}-${String(m).padStart(2, '0')}`, s = by.get(S.hist.months[k]?.date), rain = ev[y]?.date?.slice(0, 7) === k ? ' rain' : '';
      if (!s || s.cover == null) { $('heat').append(el('span', '', { class: 'no' + rain, title: k + ' 沒有合格影像' })); continue; }
      const b = el('button', Math.round(s.cover * 100), { 'data-d': s.date, class: rain, title: `${s.date} 覆蓋率 ${pct(s.cover)}`, onclick: () => pickHist(s.date) });
      b.style.background = heatColor(s.cover); b.style.color = s.cover > .075 ? '#fff' : '#221b3a'; $('heat').append(b);
    }
  }
  for (const y of years) {
    const e = ev[y]; if (!e) continue; const a = by.get(e.before), b = by.get(e.after), d = el('div', null, { class: 'item' });
    d.append(el('b', `${y} 年 ${+e.date.slice(5, 7)}/${+e.date.slice(8)}`));
    if (a?.cover != null && b?.cover != null) d.append(el('button', '比對', { onclick: () => setMode('hist', [a.date, b.date]) }), el('div', `${pct(a.cover)} → ${pct(b.cover)}（${a.date.slice(5)}、${b.date.slice(5)}）`));
    else d.append(el('div', '前後缺少清楚影像')); $('events').append(d);
  }
}
const heatOn = () => { for (const b of $('heat').querySelectorAll('button')) b.classList.toggle('on', S.mode === 'hist' && (b.dataset.d === S.a || b.dataset.d === S.b)); };
function pickHist(date) {
  const im = S.hist.scenes.filter(s => s.cover != null), i = im.findIndex(s => s.date === date);
  setMode('hist', [S.mode === 'hist' && S.b !== date ? S.b : im[i ? i - 1 : 1].date, date].sort());
}
// ---- 逐月播放 ----
const playable = () => S.site.scenes.filter(s => s.img && !s.bad && s.cover != null && (!s.why || s.why.includes('month')));
function frameOf(i) {
  const p = S.play, d = p.list[i].date;
  if (!p.frames.has(d)) { if (p.frames.size > 12) p.frames.delete(p.frames.keys().next().value); p.frames.set(d, picture(d, S.layer)); p.frames.get(d).catch(() => p.frames.delete(d)); }
  return p.frames.get(d);
}
async function frame(i) {
  const p = S.play; if (!p) return; const n = ++p.token, s = p.list[i], prev = p.list[Math.max(0, i - 1)]; p.i = i;
  let im, st;
  try {
    im = await frameOf(i); if (S.play !== p || n !== p.token) return;
    const dm = await domOf(s.date), was = await domOf(prev.date);
    st = [H.stats(H.classify(await idx(prev.date), S.th), was, S.site.grid.px_m2), H.stats(H.classify(await idx(s.date), S.th), dm, S.site.grid.px_m2)];
    if (S.play !== p || n !== p.token) return; if (!S.poly) { S.domain = dm; edge(); }
  } catch { if (S.play === p) { pause(); say('這一期影像載入失敗。'); } return; }
  S.a = prev.date; S.b = s.date; S.pb = im; $('dateA').value = S.a; $('dateB').value = S.b; $('pop').hidden = true;
  $('tagB').textContent = s.date; $('pDate').textContent = s.date.replace(/^(\d+)-0?(\d+)-.*/, '$1 年 $2 月'); $('pSeek').value = i; $('pSeek').setAttribute('aria-valuetext', s.date);
  // 這一期與前一期之間發生當年第一場大雨，就標出來
  const e = S.mode === 'hist' && i ? Object.values(S.hist.events || {}).find(q => q.date > prev.date && q.date <= s.date) : null;
  $('pInfo').textContent = `覆蓋率 ${pct(st[1].cover)}` + (e ? `，${e.date.slice(5).replace('-', '/')} 第一場大雨後` : ''); $('pInfo').className = e ? 'ev' : '';
  kpi(st); chart(); heatOn(); legend(); paint();
  for (let k = 1; k < 4; k++) if (i + k < p.list.length) frameOf(i + k).catch(() => {});
  if (p.on) { clearTimeout(p.timer); p.timer = setTimeout(() => { if (S.play === p && p.on) p.i + 1 < p.list.length ? frame(p.i + 1) : pause(); }, +$('pSpeed').value); }
}
function pause() { if (!S.play) return; S.play.on = false; clearTimeout(S.play.timer); $('pPlay').textContent = '播放'; }
function resume() { const p = S.play; if (!p) return; p.on = true; $('pPlay').textContent = '暫停'; frame(p.i + 1 < p.list.length ? p.i : 0); }
function setRange() { const y = $('pYear').value, p = S.play; clearTimeout(p.timer); p.list = p.all.filter(s => !y || s.date.startsWith(y)); $('pSeek').max = p.list.length - 1; frame(0); }
async function openPlay() {
  if (!S.site || !S.a || S.play) return;
  if (S.hist && S.mode !== 'hist') await setMode('hist');
  const all = playable(); if (all.length < 2) return say('影像不足，無法播放。');
  endDraw(); S.found = []; S.hi = null; showPatches(null); chgHint();
  S.play = { all, list: all, i: 0, on: true, token: 0, timer: 0, frames: new Map() }; $('map').classList.add('playing'); $('player').hidden = false; $('pPlay').textContent = '暫停';
  $('pYear').replaceChildren(el('option', '全部', { value: '' }), ...[...new Set(all.map(s => s.date.slice(0, 4)))].map(y => el('option', y + ' 年', { value: y }))); setRange(); $('pPlay').focus();
}
function closePlay(redraw = true) {
  if (!S.play) return; clearTimeout(S.play.timer); S.play = null; $('player').hidden = true; $('map').classList.remove('playing');
  if (redraw) { chgHint(); refresh(); $('playOpen').focus(); }
}
// ---- 變化與清單 ----
const mark = (p, i) => { S.hi = i; const [x, y] = ctr(p); S.view.x = x; S.view.y = y; S.view.r = Math.min(S.view.r, 6); paint(); };
function showPatches(m2) {
  const box = $('patches'); box.replaceChildren(); if (m2 == null) { paint(); return; }
  box.append(el('p', S.found.length ? `共 ${S.found.length} 處，合計 ${ha(m2)}${S.found.length > 50 ? '，列出最大的 50 處' : ''}` : '沒有符合條件的區塊。可以降低最小面積再試。', { class: 'hint' }));
  S.found = S.found.slice(0, 50);
  S.found.forEach((p, i) => { const area = p.px.length * S.site.grid.px_m2, ll = H.toLL(...ctr(p)), d = el('div', null, { class: 'item' }), r = el('div', null, { class: 'row' }); r.append(el('button', '定位', { onclick: () => mark(p, i) }), el('button', '加入清單', { onclick: e => { addList({ ll, area, kind: p.kind }); e.target.disabled = true; e.target.textContent = '已加入'; } })); d.append(el('b', `${i + 1}. ${ha(area)}`), el('div', `${ll[1].toFixed(5)}, ${ll[0].toFixed(5)}`), r); box.append(d); });
  paint();
}
const KEY = 'hyacinth-watch-list';
const save = () => { try { localStorage.setItem(KEY, JSON.stringify(S.list)); } catch {} };
function addList({ ll, area, kind }) { S.list.push({ id: Date.now().toString(36) + Math.random().toString(36).slice(2, 5), site: S.site.name, simulated: !!S.index.demo, lat: +ll[1].toFixed(6), lon: +ll[0].toFixed(6), area_m2: area, change: kind, date_a: S.a, date_b: S.b, ndvi_min: S.th.ndvi_sparse, fai_min: S.th.fai_min, species: '待確認', note: '' }); save(); showList(); say('已加入巡查清單。'); }
function showList() {
  $('nList').textContent = S.list.length; const box = $('listBox'); box.replaceChildren(); $('expGeo').disabled = $('expCsv').disabled = !S.list.length;
  if (!S.list.length) box.append(el('p', '清單是空的。從「變化篩選」或點選地圖加入位置。'));
  for (const q of S.list) { const d = el('div', null, { class: 'item' }), s = el('select', null, { 'aria-label': '現場確認物種' }); for (const o of ['待確認', '布袋蓮', '大萍', '其他漂浮植物', '非漂浮植物（誤判）', '已清除']) s.append(el('option', o)); s.value = q.species; s.onchange = () => { q.species = s.value; save(); };
    const n = el('input', null, { placeholder: '備註', 'aria-label': '備註', maxlength: 300 }); n.value = q.note; n.oninput = () => { q.note = n.value; save(); };
    d.append(el('b', q.site), el('div', `${q.change}${q.area_m2 ? '，' + ha(q.area_m2) : ''}（${q.date_a} → ${q.date_b}）`), el('div', `${q.lat}, ${q.lon}`), s, n, el('button', '移除', { class: 'plain', onclick: () => { S.list = S.list.filter(z => z !== q); save(); showList(); } })); box.append(d); }
}
async function give(name, text, type) {
  try {
    if (window.claude?.use) { const d = await window.claude.use('downloads'); if (!d) return say('這個檢視環境不能存檔，請在部署後的網站匯出。'); await d.save({ filename: name, data: new Blob([text], { type }) }); return; }
    const a = el('a', null, { href: URL.createObjectURL(new Blob([text], { type })), download: name }); document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  } catch { say('沒有存檔。'); }
}
const expGeo = () => JSON.stringify({ type: 'FeatureCollection', features: S.list.map(({ lat, lon, ...p }) => ({ type: 'Feature', properties: p, geometry: { type: 'Point', coordinates: [lon, lat] } })) }, null, 1);
const expCsv = () => { const k = Object.keys(S.list[0]), f = v => { v = String(v ?? ''); if (/^[=+@\t\r-]/.test(v) && isNaN(v)) v = "'" + v; return '"' + v.replace(/"/g, '""') + '"'; }; return '\ufeff' + [k.join(), ...S.list.map(q => k.map(c => f(q[c])).join())].join('\r\n'); };
// ---- 範圍 ----
function endDraw() { S.draw = null; $('drawBar').hidden = true; $('draw').disabled = false; paint(); }
function usePoly(p) { S.poly = p; setDomain(); refresh(); recalc(); }
// ---- 綁定 ----
for (const b of document.querySelectorAll('[data-tab]')) b.onclick = () => { for (const q of document.querySelectorAll('[data-tab]')) { const on = q === b; q.setAttribute('aria-selected', on); $('tab-' + q.dataset.tab).hidden = !on; } };
for (const [k, [t, s]] of Object.entries(LAYERS)) { const b = el('button', t, { 'aria-pressed': k === S.layer, onclick: () => { S.layer = k; for (const q of $('layers').children) q.setAttribute('aria-pressed', q === b); refresh(); } }); b.append(el('small', s)); $('layers').append(b); }
$('site').onchange = e => openSite(e.target.value);
$('dateA').onchange = e => setDate('a', e.target.value); $('dateB').onchange = e => setDate('b', e.target.value);
$('swap').onclick = () => { if (!S.a || S.play) return; const t = S.a; S.a = S.b; setDate('b', t); $('dateA').value = S.a; };
$('swipe').oninput = e => { S.split = +e.target.value; paint(); };
$('opacity').oninput = e => { S.op = e.target.value / 100; $('oOp').textContent = e.target.value + '%'; paint(); };
$('showDomain').onchange = $('showBase').onchange = paint;
let tm; for (const [id, k] of [['thS', 'ndvi_sparse'], ['thD', 'ndvi_dense'], ['thF', 'fai_min']]) $(id).oninput = e => { S.th[k] = +e.target.value; labels(); clearTimeout(tm); tm = setTimeout(() => { S.found = []; showPatches(null); refresh(); }, 60); };
$('recalc').onclick = () => S.site && recalc();
$('resetTh').onclick = () => { defaults(); if (!S.site) return; S.poly ? recalc() : (S.series = S.site.scenes, S.custom = false); refresh(); };
$('draw').onclick = () => { closePlay(); if (!S.site) return; S.draw = []; $('drawBar').hidden = false; $('draw').disabled = true; $('pop').hidden = true; };
$('drawUndo').onclick = () => { S.draw.pop(); paint(); }; $('drawCancel').onclick = endDraw;
$('drawDone').onclick = () => { const p = S.draw; if (p.length < 3) return say('至少需要三個頂點。'); endDraw(); usePoly([[p]]); };
$('clearPoly').onclick = () => { S.poly = null; S.series = S.site.scenes; S.custom = false; setDomain(); refresh(); };
$('exportPoly').onclick = () => give(`${S.site.id}.geojson`, JSON.stringify({ type: 'FeatureCollection', features: S.poly.map(p => ({ type: 'Feature', properties: {}, geometry: { type: 'Polygon', coordinates: p.map(r => { const c = r.map(q => H.toLL(...q).map(v => +v.toFixed(6))), z = c[c.length - 1]; if (c[0][0] !== z[0] || c[0][1] !== z[1]) c.push(c[0]); return c; }) } })) }), 'application/geo+json');
$('file').onchange = async e => { const f = e.target.files[0]; e.target.value = ''; if (!f || !S.site) return; try { if (f.size > 8e6) throw Error('檔案超過 8 MB'); usePoly(H.polygonsOf(JSON.parse(await f.text()))); } catch (x) { say('無法匯入：' + (x instanceof SyntaxError ? '不是有效的 GeoJSON' : x.message)); } };
for (const b of document.querySelectorAll('[data-mode]')) b.onclick = () => setMode(b.dataset.mode);
for (const b of document.querySelectorAll('[data-kind]')) b.onclick = () => { S.kind = b.dataset.kind; for (const q of document.querySelectorAll('[data-kind]')) q.setAttribute('aria-pressed', q === b); };
const minL = () => { $('oMin').textContent = (+$('minA').value).toLocaleString() + ' 平方公尺'; }; $('minA').oninput = minL; minL();
$('scan').onclick = async () => { closePlay(); if (!S.a) return; const g = S.site.grid, [a, b] = await Promise.all([idx(S.a), idx(S.b)]); S.hi = null; const [da, db] = await Promise.all([domOf(S.a), domOf(S.b)]); S.found = H.patches(H.classify(a, S.th), H.classify(b, S.th), da.map((v, i) => v & db[i]), g.w, g.h, S.kind, Math.ceil($('minA').value / g.px_m2)); for (const p of S.found) p.kind = S.kind === 'grow' ? '新增' : '消退'; showPatches(S.found.reduce((s, p) => s + p.px.length, 0) * g.px_m2); };
$('expGeo').onclick = () => give('patrol-list.geojson', expGeo(), 'application/geo+json'); $('expCsv').onclick = () => give('patrol-list.csv', expCsv(), 'text/csv');
$('playOpen').onclick = openPlay; $('pClose').onclick = () => closePlay(); $('pPlay').onclick = () => S.play.on ? pause() : resume();
$('pPrev').onclick = () => { pause(); frame(Math.max(0, S.play.i - 1)); }; $('pNext').onclick = () => { pause(); frame(Math.min(S.play.list.length - 1, S.play.i + 1)); };
$('pSeek').oninput = e => { pause(); frame(+e.target.value); }; $('pYear').onchange = setRange;
$('zin').onclick = () => zoom(.6); $('zout').onclick = () => zoom(1.6); $('home').onclick = home;
$('openInfo').onclick = () => $('info').showModal();
$('closeInfo').onclick = () => $('info').close();
// ---- 淹水影片 ----
// go: 對應河段|年份，沒有就不顯示
const VIDEOS = {
  flood: [
    { id: 'knI7M8vMEic', t: '關心里內淹水：每逢大雨必定淹水，怪手待命清疏布袋蓮', by: '高雄都會台（中嘉寬頻），約 2021 年', d: '楠梓區藍田里的排水溝因布袋蓮卡住橋墩，過去每逢大雨就淹水，汛期前以怪手待命清疏。', go: 'houjin|2021', g: '看附近的後勁溪 2021 年影像' },
    { id: 'fEnuUuBmW2o', t: '嘉南大圳滿是布袋蓮，居民憂引發水患', by: '公視新聞網，2015-05-05', d: '臺南安南區的嘉南大圳（鹽水溪排水）水面長滿布袋蓮，居民擔心影響排水。', go: 'jianan', g: '看嘉南大圳十年影像' },
    { id: 'BTxSo472JM0', t: '暴雨攪局，布袋蓮「吞掉」舞台', by: '華視新聞，2015 年', d: '連日大雨把東港溪上游的布袋蓮沖到下游，堆擠推歪溪畔的水幕秀舞台。', go: 'donggang', g: '看東港溪十年影像' },
    { id: '0xP2V4KQ3iM', t: '大雨沖刷，布袋蓮塞滿東琉線碼頭', by: 'TVBS 選新聞，2023 年', d: '大雨把布袋蓮沖到下游，塞滿往返小琉球的東琉線碼頭。碼頭就在東港溪出海口附近。', go: 'donggang|2023', g: '看東港溪 2023 年影像' },
    { id: '0Qeh1Cnx2P8', t: '排水溝被「布袋蓮吞沒」，長滿如大草原', by: '中視新聞《生活一把罩》，2023 年', d: '高雄林園區的排水溝整段長滿布袋蓮，從橋上看像一片草原。' },
  ],
  more: [
    { id: 'miDLj9QWWGQ', t: '魚暴斃扯布袋蓮氾濫', by: '台視新聞，約 2024 年', d: '臺中大里頭汴坑溪大量魚群死亡，環保局起初認為是布袋蓮氾濫造成缺氧，後來查出上游食品工廠排放廢水。' },
    { id: 'ZpzegflP0O0', t: '直擊驚人布袋蓮河，恐釀蚵、文蛤大量死亡', by: '台視新聞，約 2017 年', d: '彰化的河道被布袋蓮蓋滿，報導指出可能造成蚵和文蛤大量死亡。' },
    { id: '9QY-JB9iulc', t: '布袋蓮在灌溉溝渠與水庫內之入侵與防治', by: '農業藥物試驗所，1997 年製作', d: '五分鐘短片，介紹布袋蓮如何入侵溝渠與水庫，以及防治方法。' },
  ],
};
function card(v) {
  const c = el('div', null, { class: 'vid' }), box = el('div', null, { class: 'box' }), b = el('button', null, { 'aria-label': '播放：' + v.t }), r = el('div', null, { class: 'row' }); c.v = v;
  b.append(el('span', '▶ 播放')); box.append(el('img', null, { src: `https://i.ytimg.com/vi/${v.id}/hqdefault.jpg`, alt: '', loading: 'lazy' }), b);
  b.onclick = () => box.replaceChildren(el('iframe', null, { src: `https://www.youtube-nocookie.com/embed/${v.id}?autoplay=1&rel=0`, title: v.t, allow: 'autoplay; encrypted-media; fullscreen; picture-in-picture', allowfullscreen: '', referrerpolicy: 'strict-origin-when-cross-origin' }));
  if (v.go) r.append(el('button', v.g, { onclick: () => go(v.go) }));
  r.append(el('a', '在 YouTube 開啟', { href: 'https://www.youtube.com/watch?v=' + v.id, target: '_blank', rel: 'noopener' }));
  c.append(box, el('h4', v.t), el('div', v.by, { class: 'by' }), el('p', v.d), r); return c;
}
for (const g of document.querySelectorAll('[data-vids]')) g.append(...VIDEOS[g.dataset.vids].map(card));
// ---- 認識布袋蓮 ----
function page(p) {
  const about = p !== 'map'; $('about').hidden = p !== 'about'; $('weekly').hidden = p !== 'weekly'; if (p !== 'weekly') WEEKLY.stop(); else if (S.index) WEEKLY.show(S.index, S.root, openPair); $('videos').hidden = p !== 'videos'; if (p !== 'videos') for (const f of document.querySelectorAll('.vid iframe')) f.closest('.vid').replaceWith(card(f.closest('.vid').v)); document.querySelector('main').hidden = about; $('demoBar').hidden = about || !S.index?.demo;
  document.querySelector('.site').hidden = about; $('openInfo').hidden = about;
  for (const b of document.querySelectorAll('[data-page]')) b.setAttribute('aria-pressed', b.dataset.page === p); if (about) closePlay(false);
}
for (const b of document.querySelectorAll('[data-page]')) b.onclick = () => { history.replaceState(null, '', b.dataset.page !== 'map' ? '#' + b.dataset.page : location.pathname + location.search); page(b.dataset.page); };
for (const b of document.querySelectorAll('[data-go]')) b.onclick = () => go(b.dataset.go);
async function openPair(id, a, b) {
  document.querySelector('[data-page=map]').click(); if ($('site').value !== id || !S.near) { $('site').value = id; await openSite(id); }
  document.querySelector('[data-tab=cmp]').click(); await setMode('near', [a, b]); home();
}
async function go(to) {
  const [id, y] = to.split('|'); if (!S.index?.sites.some(s => s.id === id && s.count)) return;
  document.querySelector('[data-page=map]').click(); if ($('site').value !== id || !S.near) { $('site').value = id; await openSite(id); }
  await S.histReady; const e = S.hist?.events?.[y];
  if (!e?.before || !e.after) { if (S.hist) { document.querySelector('[data-tab=ten]').click(); await setMode('hist'); } return; }
  document.querySelector('[data-tab=ten]').click(); await setMode('hist', [e.before, e.after]); home();
}
{
  const P = $('plant'), leaf = (x, y, r, k = 1) => `<g transform="translate(${x} ${y}) rotate(${r}) scale(${k})"><path d="M-5 0C-15-22-15-52-4-74L4-74C15-52 15-22 5 0Z" fill="#8cc870"/><path d="M-5-10C-9-28-9-48-2-66" stroke="#b9e39c" stroke-width="3" fill="none"/><path d="M0-72C-34-80-40-116-22-136C-10-148 10-148 22-136C40-116 34-80 0-72Z" fill="#3f9a4c"/><path d="M0-74V-140M-6-80C-20-96-22-114-14-132M6-80C20-96 22-114 14-132" stroke="#75bf73" stroke-width="2" fill="none"/></g>`;
  const roots = (x, k = 1) => Array.from({ length: 13 }, (_, i) => { const d = (i - 6) * 9 * k; return `<path d="M${x + d * .35} 262C${x + d * .6} ${300 * 1} ${x + d} ${310 + 20 * k} ${x + d * 1.1 + (i % 2 ? 7 : -7)} ${262 + (95 + (i * 37 % 40)) * k}" stroke="#a88fc9" stroke-width="3" fill="none" stroke-linecap="round"/>`; }).join('');
  const petals = (x, y, k) => `<g transform="translate(${x} ${y}) scale(${k})">${[0, 60, 120, 180, 240, 300].map(r => `<ellipse cy="-15" rx="10" ry="17" fill="${r ? '#c4a8f0' : '#a98ae6'}" transform="rotate(${r})"/>`).join('')}</g>`;
  const eye = (x, y, k) => `<g transform="translate(${x} ${y}) scale(${k})"><ellipse cy="-14" rx="4" ry="8" fill="#ffd23f"/><circle r="4" fill="#7d5cc4"/></g>`;
  const spike = [[184, 126, .95], [230, 122, .95], [184, 84, 1], [230, 80, 1], [206, 46, 1.1]];
  const tag = (x, y, t, x2, y2, a = 'start') => `<path d="M${x2} ${y2}L${a === 'start' ? x - 6 : x + 6} ${y - 5}" stroke="#fff" stroke-width="1.5"/><text x="${x}" y="${y}" text-anchor="${a}" fill="#fff" font-size="17">${t}</text>`;
  P.innerHTML = `<rect y="256" width="520" height="174" rx="0" fill="#2a4f8f"/><path d="M0 256H520" stroke="#8fc1ea" stroke-width="3"/>${roots(205)}${roots(400, .6)}
    <path d="M225 262C270 286 340 286 385 260" stroke="#8cc870" stroke-width="8" fill="none" stroke-linecap="round"/>
    ${leaf(190, 262, -62, .95)}${leaf(222, 262, 60, .95)}${leaf(196, 262, -32)}<path d="M206 262V74" stroke="#7fbf66" stroke-width="8"/>${leaf(218, 262, 30)}${leaf(392, 262, -46, .6)}${leaf(408, 262, 44, .6)}${leaf(400, 262, 0, .64)}
    ${spike.map(f => petals(...f)).join('')}${spike.map(f => eye(...f)).join('')}
    ${tag(300, 52, '淡紫色花，上瓣有黃斑', 226, 52)}${tag(330, 120, '葉柄膨大，像葫蘆', 246, 214)}${tag(292, 398, '匍匐莖長出新株', 306, 284)}${tag(128, 398, '鬚根懸在水中', 176, 345, 'end')}`;
  $('growBars').innerHTML = [0, 1, 2, 3, 4, 5].map(i => `<div>第 ${i * 12} 天<span><i style="width:${2 ** i / 32 * 72}%"></i>${(100 * 2 ** i).toLocaleString()} 平方公尺</span></div>`).join('');
  if (['#about', '#videos', '#weekly'].includes(location.hash)) page(location.hash.slice(1));
}
const roChart = new ResizeObserver(() => { chart(); !S.view || S.view.fit ? home() : paint(); }); roChart.observe($('chart')); roChart.observe($('map'));
(async () => {
  try { S.list = JSON.parse(localStorage.getItem(KEY)) || []; } catch {} showList();
  // 有真實資料就用真實資料；還沒更新過（或網址加 ?demo）才顯示模擬資料
  for (const root of new URLSearchParams(location.search).has('demo') ? ['demo-data'] : ['data', 'demo-data']) { try { const r = await fetch(root + '/index.json', { cache: 'no-cache' }); if (r.ok) { S.index = await r.json(); S.root = root; break; } } catch {} }
  if (!S.index) { $('empty').textContent = '讀不到資料檔。請用網頁伺服器開啟，不要直接點兩下 index.html。'; $('empty').hidden = false; $('panel').hidden = true; return; }
  if (location.hash === '#weekly') page('weekly');
  $('demoBar').hidden = !S.index.demo || document.querySelector('main').hidden; $('baseRow').hidden = S.index.demo; defaults();
  const grp = new Map(); for (const s of S.index.sites) { const k = s.area || '其他'; if (!grp.has(k)) grp.set(k, el('optgroup', null, { label: k })); grp.get(k).append(el('option', s.name + (s.count ? '' : '　尚無影像'), { value: s.id })); }
  $('site').replaceChildren(...grp.values());
  for (const s of S.index.sites) { if (s.id === 'demo') continue; const d = el('div'); d.append(el('b', `${s.name}（${s.area}）`), el('div', s.note));
    if (s.domain_m2) d.append(el('div', `監測水域 ${ha(s.domain_m2)}，已收錄 ${s.count} 期影像`)); if (/^https:/.test(s.source)) d.append(el('a', '資料出處', { href: s.source, target: '_blank', rel: 'noopener' })); $('siteTable').append(d); }
  const first = S.index.sites.find(s => s.id === 'demo') || S.index.sites.find(s => s.id === 'donggang' && s.count) || S.index.sites.find(s => s.count) || S.index.sites[0]; $('site').value = first.id; await openSite(first.id);
})();
}
