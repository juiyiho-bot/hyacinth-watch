"""產生「模擬」示範資料，用來測試流程與介面。河段是虛構的，數值不代表任何真實河川。
它把模擬反射率餵給 update.py 的同一套程式，只替換搜尋與讀檔兩個函式。"""
import datetime as dt, json, pathlib, sys
import numpy as np
import core, update

OUT = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else pathlib.Path(__file__).parent.parent / "web/demo-data")
SITE = {"id": "demo", "name": "示範河段（虛構）", "area": "模擬資料", "bbox": [119.60, 22.300, 119.645, 22.335],
        "note": "電腦模擬的河道、魚塭與農田，僅供試用功能。", "source": ""}
SPEC = {  # 近似光譜：blue green red nir swir16
    "water": (.05, .07, .05, .03, .015), "weed": (.03, .07, .04, .42, .17), "crop": (.04, .08, .06, .33, .20),
    "soil": (.09, .12, .15, .22, .28), "town": (.13, .14, .15, .19, .20), "sand": (.15, .19, .22, .27, .32), "pond": (.05, .08, .05, .035, .02)}
# 日期、上游/中游/下游覆蓋程度、雲
DAYS = [("2026-01-08", .10, .04, .00, 0), ("2026-01-28", .14, .06, .00, 0), ("2026-02-17", .20, .09, .02, .1), ("2026-03-09", .30, .14, .03, 0),
        ("2026-03-29", .44, .22, .05, 0), ("2026-04-18", .62, .34, .08, .1), ("2026-05-08", .82, .50, .12, 0), ("2026-05-28", .92, .66, .20, .15),
        ("2026-06-17", .25, .30, .80, .2), ("2026-07-12", .20, .12, .10, 0), ("2026-08-06", .32, .20, .05, .15), ("2026-08-31", .48, .30, .08, 0),
        ("2026-09-20", .60, .42, .12, 0), ("2026-10-10", .72, .52, .16, .1), ("2026-10-30", .80, .60, .20, 0), ("2026-11-14", .30, .56, .20, 0),
        ("2026-11-29", .12, .18, .14, 0), ("2026-12-14", .15, .10, .06, 0)]
g = core.grid_for(SITE["bbox"]); H, W = g["h"], g["w"]
rng = np.random.default_rng(7)


def noise(scale, seed):
    r = np.random.default_rng(seed); n = r.random((H // scale + 3, W // scale + 3))
    yy, xx = np.mgrid[0:H, 0:W] / scale
    y, x = yy.astype(int), xx.astype(int); fy, fx = yy - y, xx - x
    fy, fx = fy * fy * (3 - 2 * fy), fx * fx * (3 - 2 * fx)
    return (n[y, x] * (1 - fy) * (1 - fx) + n[y + 1, x] * fy * (1 - fx) + n[y, x + 1] * (1 - fy) * fx + n[y + 1, x + 1] * fy * fx)


Y, X = np.mgrid[0:H, 0:W]; t = Y / H
center = W * (.62 - .30 * t + .13 * np.sin(t * 7.5)); half = 9 + 9 * t
slope = np.gradient(center, axis=0); dist = (X - center) / np.sqrt(1 + slope ** 2)
river = np.abs(dist) < half; bank = (np.abs(dist) < half + 9) & ~river
cell = (X // 23) * 131 + (Y // 17) * 977
kind = np.random.default_rng(3).random(4000)[cell % 4000]
edge = (X % 23 < 1) | (Y % 17 < 1)
base = np.where(kind < .62, 0, np.where(kind < .82, 1, 2))
pond = (X < W * .3) & (Y > H * .55) & (kind < .7) & ~edge
town = (noise(60, 11) > .68) & (Y < H * .5)
patch = .55 * noise(26, 5) + .45 * noise(7, 6); order = np.argsort(np.argsort(patch[river])) / river.sum()
rank = np.zeros((H, W)); rank[river] = order


def scene(i):
    _, a, b, c, cloud = DAYS[i]
    want = np.interp(t, [0, .3, .55, .8, 1], [a, a, b, c, c])
    pushed = rank - .25 * (np.abs(dist) / half - .5)              # 靠岸先長
    frac = np.clip((want - pushed) / .10 + .5, 0, 1) * river * (want > .01)
    season = .75 + .25 * np.sin((i / len(DAYS)) * 6.3 + kind * 6)
    out = {}
    tex = 1 + .10 * (noise(3, 100 + i) - .5) + .05 * rng.standard_normal((H, W))
    for k, name in enumerate(update.BANDS):
        s = {n: v[k] for n, v in SPEC.items()}
        a_ = np.where(base == 0, s["crop"] * season + s["soil"] * (1 - season), np.where(base == 1, s["soil"], s["crop"]))
        a_ = np.where(edge, .5 * s["soil"] + .5 * s["town"], a_); a_ = np.where(town, s["town"], a_)
        a_ = np.where(pond, s["pond"], a_); a_ = np.where(bank, np.where(noise(12, 8) > .5, s["sand"], s["crop"]), a_)
        a_ = np.where(river, s["water"] * (1 - frac) + s["weed"] * frac, a_)
        out[name] = a_ * tex
    cl = noise(45, 300 + i) > (1 - cloud * 1.6) if cloud else np.zeros((H, W), bool)
    for name in update.BANDS:
        out[name] = np.where(cl, .55 + .2 * noise(9, 9), out[name])
    out["scl"] = np.where(cl, 9, 4)
    return out


def find(*_):
    return {d[0]: [{"id": f"SIMULATED_{d[0]}", "assets": {n: (i, n) for n in (*update.BANDS, "scl")}}] for i, d in enumerate(DAYS)}


cache = {}
def reader(asset, _g, categorical=False):
    i, name = asset
    if i not in cache:
        cache.clear(); cache[i] = scene(i)
    return cache[i][name].astype("uint8" if categorical else "float32"), np.ones((H, W), bool)


# 示範河段附上水域範圍，等同使用者自行圈繪
def unproject(px, py):
    x, y = g["x0"] + (px + .5) * g["res"], g["y0"] - (py + .5) * g["res"]
    return [round(np.degrees(x / core.R), 6), round(np.degrees(2 * np.arctan(np.exp(y / core.R)) - np.pi / 2), 6)]


rows = list(range(0, H, 6)) + [H - 1]
left = [unproject(center[r, 0] - half[r, 0] * np.hypot(1, slope[r, 0]), r) for r in rows]
right = [unproject(center[r, 0] + half[r, 0] * np.hypot(1, slope[r, 0]), r) for r in rows]
mask_f = update.MASKS / "demo.geojson"
mask_f.write_text(json.dumps({"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {}, "geometry": {
    "type": "Polygon", "coordinates": [left + right[::-1] + left[:1]]}}]}), "utf-8")
conf = json.loads((update.HERE / "sites.json").read_text("utf-8"))
try:
    m = update.update_site(SITE, conf["settings"], OUT, None, None, find, reader)
finally:
    mask_f.unlink()
conf["sites"] = [SITE] + conf["sites"]
update.write_index(conf, OUT, demo=True)
for s in m["scenes"]:
    print(s["date"], f"覆蓋率 {s['cover']:.1%}  可觀測 {s['clear']:.0%}")
