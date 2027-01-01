// 每週追蹤頁。資料由 pipeline/weekly.py 每次更新時產生。
{
const $ = id => document.getElementById(id), H = window.HW, NS = 'http://www.w3.org/2000/svg';
const el = (t, txt, attr = {}) => { const e = document.createElement(t); if (txt != null) e.textContent = txt; for (const k in attr) k.startsWith('on') ? e.addEventListener(k.slice(2), attr[k]) : e.setAttribute(k, attr[k]); return e; };
const pct = v => (v * 100).toFixed(1) + '%', pts = v => (v > 0 ? '+' : v < 0 ? '−' : '') + Math.abs(v * 100).toFixed(1), md = d => `${+d.slice(5, 7)}/${+d.slice(8, 10)}`;
const plus = (d, n) => new Date(Date.parse(d + 'T00:00Z') + n * 864e5).toISOString().slice(0, 10);
const NAME = { up: '增加', check: '待複驗', down: '減少', flat: '持平', first: '首次觀測', none: '無影像' };
const ORDER = ['up', 'check', 'down', 'flat', 'first', 'none'];
const heat = c => { const t = Math.min(1, Math.sqrt(c / .3)), l = [243, 238, 246], h = [130, 10, 110]; return `rgb(${l.map((v, i) => Math.round(v + (h[i] - v) * t))})`; };
const W = { d: null, idx: null, root: '', open: null, i: 0, id: null, timer: 0, tok: 0 };
const short = s => s.name.replace(/（.*/, '');
const at = (id, i = W.i) => W.d.sites[id].weeks[i];
const state = (id, i) => at(id, i)?.status || 'none';
const tag = k => el('span', NAME[k], { class: 'st s-' + k });
const latest = id => { for (let i = W.i; i >= 0; i--) if (at(id, i)) return at(id, i); return null; };

// ---- 總覽地圖：內政部底圖，標籤放在海上 ----
const Z = 9, N = 2 ** Z, tx = lon => (lon + 180) / 360 * N, ty = lat => (1 - Math.asinh(Math.tan(lat * Math.PI / 180)) / Math.PI) / 2 * N;
const B = { x0: tx(119.45), x1: tx(121.15), y0: ty(24.86), y1: ty(22.38) };
function buildMap() {
  const box = $('wkMap'), w = B.x1 - B.x0, h = B.y1 - B.y0; box.style.aspectRatio = `${w}/${h}`; const base = el('div', null, { class: 'tiles' });
  if (!W.idx.demo) for (let X = Math.floor(B.x0); X < B.x1; X++) for (let Y = Math.floor(B.y0); Y < B.y1; Y++) { const im = el('img', null, { src: `https://wmts.nlsc.gov.tw/wmts/EMAP/default/GoogleMapsCompatible/${Z}/${Y}/${X}`, alt: '', draggable: 'false' }); im.style.cssText = `left:${(X - B.x0) / w * 100}%;top:${(Y - B.y0) / h * 100}%;width:${100 / w}%;height:${100 / h}%`; base.append(im); }
  const svg = document.createElementNS(NS, 'svg'); svg.setAttribute('viewBox', '0 0 100 100'); svg.setAttribute('preserveAspectRatio', 'none'); box.replaceChildren(base, svg);
  const p = W.idx.sites.map(s => { const [a, b, c, d] = s.bbox; return { s, x: (tx((a + c) / 2) - B.x0) / w * 100, y: (ty((b + d) / 2) - B.y0) / h * 100 }; }).sort((a, b) => a.y - b.y || a.x - b.x);
  const gap = Math.min(7.6, 92 / p.length); let y = 3; for (const q of p) { q.ly = y = Math.max(q.y, y); y += gap; }
  for (let i = p.length - 1, m = 97; i >= 0; i--) { p[i].ly = Math.min(p[i].ly, m); m = p[i].ly - gap; }
  for (const q of p) {
    const l = document.createElementNS(NS, 'path'); l.setAttribute('d', `M33 ${q.ly}L${q.x} ${q.y}`); svg.append(l);
    const dot = el('i', null, { class: 'dot', 'data-dot': q.s.id }); dot.style.left = q.x + '%'; dot.style.top = q.y + '%';
    const b = el('button', null, { 'data-pick': q.s.id, class: 'lab', onclick: () => pick(q.s.id) }); b.style.top = q.ly + '%'; box.append(dot, b);
  }
}
function paintMap() {
  for (const s of W.idx.sites) { const o = at(s.id), k = state(s.id), d = document.querySelector(`[data-dot="${s.id}"]`), b = document.querySelector(`.lab[data-pick="${s.id}"]`);
    d.className = 'dot s-' + k; b.className = 'lab s-' + k; b.replaceChildren(el('span', short(s)), el('b', o ? pct(o.cover) : '–')); b.setAttribute('aria-label', `${s.name}，${o ? pct(o.cover) : ''}${NAME[k]}`); }
}
// ---- 本週清單 ----
function table() {
  const t = $('wkRows'); t.replaceChildren();
  const rows = W.idx.sites.map(s => ({ s, o: at(s.id), k: state(s.id) })).sort((a, b) => ORDER.indexOf(a.k) - ORDER.indexOf(b.k) || (b.o?.cover || 0) - (a.o?.cover || 0));
  for (const { s, o, k } of rows) {
    const r = el('tr', null, { 'data-pick': s.id, onclick: () => pick(s.id) }), n = el('td'); n.append(el('button', s.name, { class: 'nm' })); const st = el('td'); st.append(tag(k)); r.append(st, n);
    if (o) r.append(el('td', pct(o.cover), { class: 'num' }), el('td', o.base == null ? '–' : pts(o.cover - o.base), { class: 'num' }), el('td', md(o.date) + (o.weak ? '，部分有雲' : '')));
    else { const q = latest(s.id); r.append(el('td', q ? `最近一次 ${md(q.date)}，${pct(q.cover)}` : '還沒有影像', { colspan: 3, class: 'mute' })); }
    t.append(r);
  }
}
function headline() {
  const a = W.d.weeks[W.i], n = W.idx.sites.length, by = k => W.idx.sites.filter(s => state(s.id) === k).map(short), have = n - by('none').length;
  $('wkTitle').textContent = `${a.slice(0, 4)} 年 ${md(a)} 至 ${md(plus(a, 6))}`;
  const t = [have ? `${n} 個河段有 ${have} 個取得清楚影像。` : '這一週沒有清楚的影像。']; for (const k of ['up', 'check', 'down']) if (by(k).length) t.push(`${NAME[k]}：${by(k).join('、')}。`);
  if (have && t.length === 1) t.push('都沒有明顯變化。'); $('wkSay').textContent = t.join('');
}
// ---- 全年逐週 ----
function grid() {
  const g = $('wkGrid'); g.replaceChildren(el('span')); let m = '';
  for (const w of W.d.weeks) { const k = w.slice(5, 7); g.append(el('span', k === m ? '' : +k + '月', { class: 'mo' })); m = k; }
  for (const s of W.idx.sites) { g.append(el('button', short(s), { class: 'nm', 'data-pick': s.id, onclick: () => pick(s.id) }));
    W.d.weeks.forEach((w, i) => { const o = at(s.id, i), c = el('button', null, { 'data-w': i, tabindex: -1, class: 'c s-' + (o ? o.status : 'none'), title: `${s.name} ${o ? `${o.date} ${pct(o.cover)} ${NAME[o.status]}` : `${md(w)} 起這週無影像`}`, onclick: () => { stop(); W.id = s.id; go(i); } }); if (o) c.style.background = heat(o.cover); g.append(c); }); }
}
// ---- 單一河段 ----
async function bits(url) { const r = await fetch(url); if (!r.ok) throw Error(url); const bm = await createImageBitmap(await r.blob(), { colorSpaceConversion: 'none', premultiplyAlpha: 'none' }), c = new OffscreenCanvas(bm.width, bm.height), x = c.getContext('2d', { willReadFrequently: true }); x.drawImage(bm, 0, 0); return x.getImageData(0, 0, bm.width, bm.height); }
const COL = { 3: [240, 130, 205], 4: [168, 16, 140] };
async function shot(cv, id, date) {
  const p = `${W.root}/${id}/`, [rgb, px, dm] = await Promise.all([bits(p + date + '_rgb.jpg'), bits(p + date + '_idx.png'), bits(p + 'domain.png')]), { width: w, height: h } = rgb;
  let x0 = w, x1 = 0, y0 = h, y1 = 0; const k = $('wkOver').checked ? H.classify(px.data, W.idx.settings) : null;
  for (let i = 0; i < w * h; i++) if (dm.data[i * 4] > 127) { const x = i % w, y = (i - x) / w; if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y; if (k && COL[k[i]]) rgb.data.set(COL[k[i]], i * 4); }
  x0 = Math.max(0, x0 - 20); y0 = Math.max(0, y0 - 20); x1 = Math.min(w, x1 + 20); y1 = Math.min(h, y1 + 20); cv.width = x1 - x0; cv.height = y1 - y0; cv.getContext('2d').putImageData(rgb, -x0, -y0);
}
function detail() {
  const s = W.idx.sites.find(q => q.id === W.id), o = at(s.id), k = state(s.id), T = W.d.sites[s.id], n = ++W.tok, box = $('wkPics'); box.replaceChildren();
  $('wkName').replaceChildren(s.name, ' ', tag(k)); const say = [];
  if (!o) { const q = latest(s.id); say.push('這一週的影像都被雲遮住，或衛星沒有拍到。' + (q ? `最近一次是 ${md(q.date)}，覆蓋率 ${pct(q.cover)}。` : '')); }
  else {
    say.push(`${md(o.date)} 覆蓋率 ${pct(o.cover)}，漂浮植生 ${(o.veg_m2 / 1e4).toFixed(1)} 公頃，其中濃密 ${(o.dense_m2 / 1e4).toFixed(1)} 公頃。`);
    if (o.base != null) say.push(`前三次清楚觀測的中位數是 ${pct(o.base)}，這個河段要相差 ${(T.limit * 100).toFixed(1)} 個百分點才算變化。`);
    const u = T.usual[o.date.slice(5, 7)]; if (u) say.push(`過去 ${+o.date.slice(5, 7)} 月通常是 ${pct(u.cover)}（${u.years} 年）。`);
    if (k === 'check') say.push(o.weak ? '河面有部分被雲遮住，植生可能是雲霧造成的誤判，請等下一張清楚影像。' : '只出現一次，下一次清楚影像仍偏高才會改標「增加」。');
  }
  $('wkText').textContent = say.join('');
  const pair = o && o.img ? [o.prev, o.date].filter(Boolean) : [];
  for (const [j, d] of pair.entries()) { const f = el('figure'), c = el('canvas', null, { role: 'img', 'aria-label': `${s.name} ${d} 衛星影像` }); f.append(c, el('figcaption', `${d}${pair.length > 1 && !j ? '　前一期' : '　這一週'}`)); box.append(f); shot(c, s.id, d).then(() => { if (n !== W.tok) c.width = 1; }).catch(() => f.append(el('p', '影像載入失敗'))); }
  $('wkOpen').hidden = pair.length < 2; $('wkOpen').onclick = () => W.open(s.id, pair[0], pair[1]); $('wkOverRow').hidden = !pair.length; line(T);
}
function line(T) {
  const s = $('wkLine'), w = s.clientWidth, h = 190; s.replaceChildren(); if (!w) return;
  const A = (t, a, x) => { const e = document.createElementNS(NS, t); for (const k in a) e.setAttribute(k, a[k]); if (x != null) e.textContent = x; s.append(e); return e; };
  const q = T.weeks.map((o, i) => o && { ...o, i }).filter(Boolean), us = W.d.weeks.map(d => T.usual[plus(d, 3).slice(5, 7)]?.cover), top = Math.max(.1, Math.ceil(Math.max(0, ...q.map(o => o.cover), ...us.filter(v => v != null)) * 10) / 10);
  const X = i => 44 + i / (T.weeks.length - 1) * (w - 62), Y = v => 156 - v / top * 140;
  for (const v of [0, top / 2, top]) { A('line', { class: 'g', x1: 44, x2: w - 12, y1: Y(v), y2: Y(v) }); A('text', { x: 38, y: Y(v) + 4, 'text-anchor': 'end' }, +(v * 100).toFixed(1) + '%'); }
  let m = '', px = -99; W.d.weeks.forEach((d, i) => { const k = d.slice(5, 7); if (k !== m && X(i) - px > 44) { A('text', { x: X(i), y: 178 }, +k + '月'); px = X(i); } m = k; });
  A('line', { class: 'now', x1: X(W.i), x2: X(W.i), y1: 10, y2: 156 });
  let d = ''; us.forEach((v, i) => { if (v != null) d += `${d ? 'L' : 'M'}${X(i).toFixed(1)} ${Y(v).toFixed(1)}`; }); if (d) A('path', { class: 'u', d });
  if (q.length) A('path', { class: 'l', d: q.map((o, j) => (j ? 'L' : 'M') + X(o.i).toFixed(1) + ' ' + Y(o.cover).toFixed(1)).join('') });
  for (const o of q) { A('circle', { class: o.weak ? 'weak' : '', cx: X(o.i), cy: Y(o.cover), r: 5 }); const c = A('circle', { class: 'hit', cx: X(o.i), cy: Y(o.cover), r: 12 }), t = document.createElementNS(NS, 'title'); t.textContent = `${o.date} ${pct(o.cover)}`; c.append(t); c.addEventListener('click', () => { stop(); go(o.i); }); }
}
// ---- 操作 ----
function marks() { for (const e of document.querySelectorAll('#weekly [data-pick]')) e.classList.toggle('on', e.dataset.pick === W.id); for (const e of $('wkGrid').querySelectorAll('[data-w]')) e.classList.toggle('on', +e.dataset.w === W.i); }
function pick(id) { W.id = id; detail(); marks(); if (innerWidth < 1100) $('wkDetail').scrollIntoView({ behavior: 'smooth' }); }
function go(i) { W.i = Math.max(0, Math.min(W.d.weeks.length - 1, i)); $('wkSeek').value = W.i; $('wkSeek').setAttribute('aria-valuetext', $('wkTitle').textContent); headline(); paintMap(); table(); W.timer ? line(W.d.sites[W.id]) : detail(); marks(); $('wkNext').disabled = W.i === W.d.weeks.length - 1; $('wkPrev').disabled = !W.i; }
function stop() { if (!W.timer) return; clearInterval(W.timer); W.timer = 0; $('wkPlay').textContent = '逐週播放'; if (W.d) detail(); }
function play() { if (W.timer) return stop(); if (W.i === W.d.weeks.length - 1) W.i = -1; $('wkPlay').textContent = '暫停'; W.timer = setInterval(() => { go(W.i + 1); if (W.i === W.d.weeks.length - 1) stop(); }, 700); go(W.i + 1); }
window.WEEKLY = {
  stop,
  async show(idx, root, open) {
    if (W.d) return go(W.i);
    Object.assign(W, { idx, root, open });
    try { const r = await fetch(root + '/weekly.json', { cache: 'no-cache' }); if (!r.ok) throw 0; W.d = await r.json(); } catch { $('wkSay').textContent = '追蹤資料載入失敗，請重新整理再試。'; return; }
    idx = W.idx = { ...idx, sites: idx.sites.filter(s => W.d.sites[s.id]) };
    const age = (Date.now() - Date.parse(idx.generated)) / 864e5, when = new Date(idx.generated).toLocaleString('zh-TW', { timeZone: 'Asia/Taipei', month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false });
    $('wkWhen').textContent = `上次檢查：${when}。每週二、五清晨自動檢查新影像。`; $('wkOld').hidden = idx.demo || age < 6;
    W.i = W.d.weeks.length - 1; while (W.i > 0 && idx.sites.every(s => !at(s.id))) W.i--;
    W.id = idx.sites.map(s => s.id).sort((a, b) => ORDER.indexOf(state(a)) - ORDER.indexOf(state(b)))[0];
    $('wkSeek').max = W.d.weeks.length - 1; buildMap(); grid(); go(W.i); $('wkGridBox').scrollLeft = 1e5; for (const k of ['wkBody', 'wkDetail', 'wkYear', 'wkCtl']) $(k).hidden = false; line(W.d.sites[W.id]); $('wkGridBox').scrollLeft = 1e5;
    new ResizeObserver(() => W.id && line(W.d.sites[W.id])).observe($('wkLine'));
  },
};
$('wkSeek').oninput = e => { stop(); go(+e.target.value); }; $('wkPrev').onclick = () => { stop(); go(W.i - 1); }; $('wkNext').onclick = () => { stop(); go(W.i + 1); }; $('wkPlay').onclick = play; $('wkOver').onchange = detail;
}
