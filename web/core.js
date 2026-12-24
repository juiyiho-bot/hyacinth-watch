// 與 pipeline/core.py 相同的解碼、分類與座標公式；修改時兩邊要一起改。
(function (g) {
  const R = 6378137, D = Math.PI / 180;
  const RANGES = { ndvi: [-0.4, 1], fai: [-0.1, 0.4], mndwi: [-1, 1] };
  const dec = (v, k) => (v - 1) / 254 * (RANGES[k][1] - RANGES[k][0]) + RANGES[k][0];
  const LUT = {}; for (const k in RANGES) LUT[k] = Float64Array.from({ length: 256 }, (_, v) => dec(v, k));
  // px: RGBA；回傳 0 缺值 1 其他 2 水面 3 稀疏漂浮植生 4 濃密漂浮植生
  function classify(px, th) {
    const n = px.length / 4, out = new Uint8Array(n);
    for (let i = 0, j = 0; i < n; i++, j += 4) {
      if (!px[j]) continue;
      const nd = LUT.ndvi[px[j]];
      out[i] = nd >= th.ndvi_sparse && LUT.fai[px[j + 1]] >= th.fai_min ? (nd >= th.ndvi_dense ? 4 : 3) : LUT.mndwi[px[j + 2]] > 0 ? 2 : 1;
    }
    return out;
  }
  function stats(cls, domain, a) {
    const c = [0, 0, 0, 0, 0]; let total = 0;
    for (let i = 0; i < cls.length; i++) if (domain[i]) { c[cls[i]]++; total++; }
    const seen = total - c[0];
    return { total_m2: total * a, clear: total ? seen / total : 0, veg_m2: (c[3] + c[4]) * a, dense_m2: c[4] * a, water_m2: c[2] * a, other_m2: c[1] * a, cover: seen ? (c[3] + c[4]) / seen : null };
  }
  const isVeg = c => c > 2;
  // 兩期變化的相連區塊。kind: grow 新增 / shrink 消退；兩期都要有觀測值
  function patches(a, b, domain, w, h, kind, minPx) {
    const hit = new Uint8Array(w * h), out = [];
    for (let i = 0; i < hit.length; i++) if (domain[i] && a[i] && b[i]) hit[i] = kind === 'grow' ? !isVeg(a[i]) && isVeg(b[i]) : isVeg(a[i]) && !isVeg(b[i]);
    const label = new Int32Array(w * h);
    for (let s = 0; s < hit.length; s++) {
      if (!hit[s] || label[s]) continue;
      const id = out.length + 1, q = [s]; label[s] = id;
      for (let k = 0; k < q.length; k++) {
        const p = q[k], x = p % w, y = (p - x) / w;
        for (let dy = -1; dy <= 1; dy++) for (let dx = -1; dx <= 1; dx++) {
          const X = x + dx, Y = y + dy, t = Y * w + X;
          if (X >= 0 && Y >= 0 && X < w && Y < h && hit[t] && !label[t]) { label[t] = id; q.push(t); }
        }
      }
      out.push(q);
    }
    return out.filter(q => q.length >= minPx).sort((p, q) => q.length - p.length).map(q => {
      let sx = 0, sy = 0; for (const p of q) { sx += p % w; sy += Math.floor(p / w); }
      sx /= q.length; sy /= q.length;                       // 取離重心最近的像元，確保點落在區塊內
      const c = q.reduce((m, p) => { const d = (p % w - sx) ** 2 + (Math.floor(p / w) - sy) ** 2; return d < m[1] ? [p, d] : m; }, [q[0], Infinity])[0];
      return { px: q, cx: c % w, cy: Math.floor(c / w) };
    });
  }
  const toMerc = (lon, lat) => [R * lon * D, R * Math.log(Math.tan(Math.PI / 4 + lat * D / 2))];
  const toLL = (x, y) => [x / R / D, (2 * Math.atan(Math.exp(y / R)) - Math.PI / 2) / D];
  // 與 core.py 的 grid_for 相同
  function gridFor([w, s, e, n]) {
    const res = 10 / Math.cos((s + n) / 2 * D), [x0, y0] = toMerc(w, n), [x1, y1] = toMerc(e, s);
    return { x0, y0, res, w: Math.ceil((x1 - x0) / res), h: Math.ceil((y0 - y1) / res), px_m2: 100 };
  }
  // polys: [[ring,…],…]，座標為 EPSG:3857。每個像元取 5×5 點，過半在面內才算（與 core.py 相同）
  function rasterize(polys, gr, sub = 5) {
    const W = gr.w * sub, Hh = gr.h * sub, hit = new Uint8Array(W * Hh), k = sub / gr.res, clamp = v => Math.max(0, Math.min(W, v));
    for (const p of polys) {
      const rows = new Map();
      for (const r of p) for (let i = 0, j = r.length - 1; i < r.length; j = i++) {
        const ax = (r[j][0] - gr.x0) * k, ay = (gr.y0 - r[j][1]) * k, bx = (r[i][0] - gr.x0) * k, by = (gr.y0 - r[i][1]) * k;
        if (ay === by) continue;
        for (let y = Math.max(0, Math.ceil(Math.min(ay, by) - .5)), e = Math.min(Hh, Math.ceil(Math.max(ay, by) - .5)); y < e; y++) {
          const c = clamp(Math.ceil(ax + (y + .5 - ay) * (bx - ax) / (by - ay) - .5)); rows.has(y) ? rows.get(y).push(c) : rows.set(y, [c]);
        }
      }
      for (const [y, c] of rows) { c.sort((a, b) => a - b); for (let i = 0; i + 1 < c.length; i += 2) hit.fill(1, y * W + c[i], y * W + c[i + 1]); }
    }
    const m = new Uint8Array(gr.w * gr.h);
    for (let y = 0; y < gr.h; y++) for (let x = 0; x < gr.w; x++) {
      let n = 0; for (let b = 0; b < sub; b++) for (let a = 0; a < sub; a++) n += hit[(y * sub + b) * W + x * sub + a];
      if (n * 2 >= sub * sub) m[y * gr.w + x] = 1;
    }
    return m;
  }
  function polygonsOf(gj) {
    const gs = gj.type === 'FeatureCollection' ? gj.features.map(f => f.geometry) : [gj.geometry || gj], out = [];
    for (const q of gs) if (q) for (const p of q.type === 'Polygon' ? [q.coordinates] : q.type === 'MultiPolygon' ? q.coordinates : [])
      out.push(p.map(r => r.map(c => { if (!(Math.abs(c[0]) <= 180 && Math.abs(c[1]) <= 85)) throw Error('座標不是 WGS84 經緯度'); return toMerc(c[0], c[1]); })));
    if (!out.length) throw Error('檔案裡沒有面資料（Polygon）');
    return out;
  }
  g.HW = { LUT, classify, stats, patches, toMerc, toLL, gridFor, rasterize, polygonsOf };
})(typeof window === 'undefined' ? globalThis : window);
