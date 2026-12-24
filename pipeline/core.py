"""指標計算、編碼、分類。與 web/core.js 的公式相同，修改時兩邊要一起改。"""
import math
import numpy as np

R = 6378137.0
# 指標以 8 位元存入 PNG：紅=NDVI、綠=FAI、藍=MNDWI，數值 1–255；紅=0 代表雲或缺值
RANGES = {"ndvi": (-0.4, 1.0), "fai": (-0.1, 0.4), "mndwi": (-1.0, 1.0)}
# Sentinel-2 SCL：0 缺值 1 飽和 3 雲影 8/9 雲 10 卷雲 11 雪
BAD_SCL = (0, 1, 3, 8, 9, 10, 11)


def usable(scl, seen):
    """可用像元。範圍內幾乎沒有雲時，SCL 的「雲影」多半是把深色水面認錯，予以保留。"""
    bad = BAD_SCL if np.isin(scl, (8, 9, 10)).mean() > .005 else tuple(v for v in BAD_SCL if v != 3)
    return seen & ~np.isin(scl, bad)


OTHER, WATER, SPARSE, DENSE = 1, 2, 3, 4
L_RED, L_NIR, L_SWIR = 664.6, 832.8, 1613.7


def merc(lon, lat):
    return R * math.radians(lon), R * math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))


def grid_for(bbox, ground=10.0):
    w, s, e, n = bbox
    k = math.cos(math.radians((s + n) / 2))
    res = ground / k
    x0, y0 = merc(w, n)
    x1, y1 = merc(e, s)
    return {"x0": x0, "y0": y0, "res": res, "w": math.ceil((x1 - x0) / res),
            "h": math.ceil((y0 - y1) / res), "px_m2": ground * ground}


def _nd(a, b):
    s = a + b
    return np.where(np.abs(s) > 1e-6, (a - b) / np.where(np.abs(s) > 1e-6, s, 1), 0)


def indices(green, red, nir, swir):
    """輸入為地表反射率（0–1）。FAI 採 Hu (2009) 的基線法，套用 S2 波段。"""
    green, red, nir, swir = (np.clip(b, 0.0001, 1.5) for b in (green, red, nir, swir))
    base = red + (swir - red) * (L_NIR - L_RED) / (L_SWIR - L_RED)
    return _nd(nir, red), nir - base, _nd(green, swir)


def encode(ndvi, fai, mndwi, ok):
    out = np.zeros(ndvi.shape + (3,), np.uint8)
    for i, (k, a) in enumerate(zip(("ndvi", "fai", "mndwi"), (ndvi, fai, mndwi))):
        lo, hi = RANGES[k]
        out[..., i] = np.floor(np.clip((a - lo) / (hi - lo), 0, 1) * 254 + 0.5) + 1
    out[~ok] = 0
    return out


def decode(img):
    img = img.astype(np.float64)
    vals = []
    for i, k in enumerate(("ndvi", "fai", "mndwi")):
        lo, hi = RANGES[k]
        vals.append((img[..., i] - 1) / 254 * (hi - lo) + lo)
    return (*vals, img[..., 0] > 0)


def classify(img, th):
    ndvi, fai, mndwi, ok = decode(img)
    c = np.where(mndwi > 0, WATER, OTHER)
    veg = (ndvi >= th["ndvi_sparse"]) & (fai >= th["fai_min"])
    c = np.where(veg, np.where(ndvi >= th["ndvi_dense"], DENSE, SPARSE), c)
    return np.where(ok, c, 0).astype(np.uint8)


def stats(img, domain, th, px_m2=100.0):
    c = classify(img, th)[domain]
    n = {k: int((c == v).sum()) for k, v in
         (("other", OTHER), ("water", WATER), ("sparse", SPARSE), ("dense", DENSE))}
    seen = sum(n.values())
    return {"clear": round(seen / max(1, int(domain.sum())), 4),
            "veg_m2": (n["sparse"] + n["dense"]) * px_m2, "dense_m2": n["dense"] * px_m2,
            "water_m2": n["water"] * px_m2, "other_m2": n["other"] * px_m2,
            "cover": round((n["sparse"] + n["dense"]) / seen, 4) if seen else None}


def water_domain(n_ok, n_water, freq, min_obs):
    """無人工圈繪範圍時的替代：曾在足夠比例的晴空影像中呈現水面的像元。
    長年被完全覆蓋、從未露出水面的河段會漏掉，所以仍應提供水域範圍。"""
    return (n_ok >= min_obs) & (n_water >= freq * np.maximum(n_ok, 1))


def _fill(acc, rings):
    """掃描線奇偶填色（像元中心在面內才算），直接畫進 acc。"""
    H, W = acc.shape
    a = np.concatenate([r for r in rings]); b = np.concatenate([np.roll(r, -1, 0) for r in rings])
    y0 = max(0, math.floor(a[:, 1].min())); y1 = min(H, math.ceil(a[:, 1].max()) + 1)
    x0 = max(0, math.floor(a[:, 0].min())); x1 = min(W, math.ceil(a[:, 0].max()) + 1)
    if y0 >= y1 or x0 >= x1:
        return
    flip = np.zeros((y1 - y0, x1 - x0 + 1), np.int32)
    for (ax, ay), (bx, by) in zip(a, b):
        if ay == by:
            continue
        lo, hi = (ay, by) if ay < by else (by, ay)
        r = np.arange(max(y0, math.ceil(lo - .5)), min(y1, math.ceil(hi - .5)))
        if len(r):
            x = ax + (r + .5 - ay) * (bx - ax) / (by - ay)
            np.add.at(flip, (r - y0, np.clip(np.ceil(x - .5).astype(int), x0, x1) - x0), 1)
    acc[y0:y1, x0:x1] |= (np.cumsum(flip, 1)[:, :-1] % 2).astype(bool)


def coverage(geojson, g, sub=5):
    """每個像元落在面資料內的面積比例（sub×sub 次取樣）。"""
    geoms = [f["geometry"] for f in geojson["features"]] if geojson["type"] == "FeatureCollection" else [geojson.get("geometry", geojson)]
    acc = np.zeros((g["h"] * sub, g["w"] * sub), bool)
    for geom in geoms:
        for rings in {"Polygon": [geom["coordinates"]], "MultiPolygon": geom["coordinates"]}.get(geom["type"], []):
            _fill(acc, [np.array([((x - g["x0"]) / g["res"] * sub, (g["y0"] - y) / g["res"] * sub)
                                  for x, y in (merc(*p[:2]) for p in r)]) for r in rings])
    return acc.reshape(g["h"], sub, g["w"], sub).mean((1, 3))


def river_domain(n_ok, n_water, rivers, corridor_px, freq, min_obs, min_px=10):
    """監測範圍：河道圖資周邊 corridor_px 內、曾在足夠比例的晴空影像中呈現水面、
    而且與圖資河道相連的像元。圖資只用來指出是哪條河，實際位置以影像為準。"""
    from scipy import ndimage as nd
    near = nd.distance_transform_edt(~rivers) <= corridor_px
    lab, _ = nd.label(water_domain(n_ok, n_water, freq, min_obs) & near)
    size = np.bincount(lab.ravel())
    keep = [k for k in np.unique(lab[rivers]) if k and size[k] >= min_px]
    return np.isin(lab, keep)


def shift(img, ref):
    """相位相關：img 相對 ref 往東、往北偏了幾個像元，以及相關峰值的銳利程度。"""
    a = np.where(np.isnan(img), 0, img - np.nanmean(img)); b = ref - ref.mean()
    x = np.fft.rfft2(a) * np.conj(np.fft.rfft2(b))
    c = np.fft.irfft2(x / np.maximum(np.abs(x), 1e-6), s=ref.shape)
    h, w = ref.shape; dy, dx = np.unravel_index(np.argmax(c), c.shape)
    return (int(dx) + w // 2) % w - w // 2, -((int(dy) + h // 2) % h - h // 2), float(c.max() / max(c.std(), 1e-12))
