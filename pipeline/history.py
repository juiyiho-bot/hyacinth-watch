"""十年逐月影像：每個河段每個月挑一張河面雲最少、品質合格的影像。

python pipeline/history.py --out web/data [--site donggang] [--start 2017] [--end 2026]
要先跑過 update.py（需要近一年影像當作定位與霧霾的比對基準）。已完成的月份不會重抓。
"""
import argparse, calendar, datetime as dt, json, pathlib, urllib.parse
from concurrent.futures import ThreadPoolExecutor
import numpy as np
from PIL import Image
from scipy import ndimage as nd
import core, update

COLLECTIONS = ("sentinel-2-c1-l2a", "sentinel-2-l2a")   # 前者缺的日期才用後者
MIN_CLEAR, TRIES = 0.5, 4
VERSION = 2                                 # 雲遮罩規則的版本，改規則時加 1
RAIN_DAYS, RAIN_MM, NEAR = 3, 100, 75      # 每年 4 月起首次三日累積達 100 毫米；前後各找 75 天內的影像


def first_rain(rain):
    """{年: 日期}：每年第一場大雨的估計日。"""
    out, keys = {}, sorted(rain)
    for i, k in enumerate(keys):
        y = k[:4]
        if y not in out and k[5:7] >= "04" and sum(rain[q] or 0 for q in keys[max(0, i - RAIN_DAYS + 1):i + 1]) >= RAIN_MM:
            out[y] = k
    return out


def search(bbox, start, end, max_cloud=85, fetch=update.get_json):
    """{日期: [item…]}。舊集合的反射率位移已經扣除（boa_offset_applied）或本來就沒有（基線 04.00 以前），
    但中繼資料仍寫 -0.1，照抄會重複扣除，所以改成 0。"""
    out = {}
    for c in COLLECTIONS:
        q = {"collections": c, "bbox": ",".join(map(str, bbox)), "limit": 100, "datetime": f"{start}T00:00:00Z/{end}T23:59:59Z"}
        url, days = update.API + "?" + urllib.parse.urlencode(q), {}
        while url:
            page = fetch(url)
            for it in page["features"]:
                p = it["properties"]
                if p.get("eo:cloud_cover", 100) > max_cloud:
                    continue
                if c == "sentinel-2-l2a":
                    if not p.get("earthsearch:boa_offset_applied") and float(p.get("s2:processing_baseline", "99")) >= 4:
                        continue
                    for a in it["assets"].values():
                        for b in a.get("raster:bands", []):
                            b["offset"] = 0
                days.setdefault(p["datetime"][:10], []).append(it)
            url = next((l["href"] for l in page.get("links", []) if l["rel"] == "next" and l.get("method", "GET") == "GET"), None)
        for d, items in days.items():
            out.setdefault(d, items)
    return dict(sorted(out.items()))


def reference(folder, meta):
    """近一年影像的中位數水指標與暗部亮度，用來檢查定位與霧霾。"""
    wet, dark = [], []
    for s in meta["scenes"]:
        if s["img"] and "bad" not in s:
            _, _, w, ok = core.decode(np.array(Image.open(folder / f"{s['date']}_idx.png")))
            wet.append(np.where(ok, w, np.nan).astype("float32"))
            b = (np.array(Image.open(folder / f"{s['date']}_rgb.jpg"))[..., 2] / 255) ** 1.4 * .25
            dark.append(np.percentile(b[ok], 2))
    return update.reference(wet), float(np.median(dark))


def clear_share(items, g, around, reader):
    scl, seen = update.mosaic(items, "scl", g, reader, True)
    ok = core.usable(scl, seen)
    return float(ok[around].mean()), ok


def load(items, ok, g, reader):
    b = {}
    with ThreadPoolExecutor(5) as pool:
        for name, (v, m) in zip(update.BANDS, pool.map(lambda n: update.mosaic(items, n, g, reader), update.BANDS)):
            b[name] = v; ok = ok & m
    return b, ok


def run_site(site, cfg, out, start, end, find=search, reader=update.read_asset, events=None):
    folder = out / site["id"]; hist = folder / "hist"; hist.mkdir(parents=True, exist_ok=True)
    meta = json.loads((folder / "site.json").read_text("utf-8")); g = meta["grid"]
    hf = hist / "hist.json"
    old = json.loads(hf.read_text("utf-8")) if hf.exists() else {}
    if old.get("grid") != g:
        old = {}
    clear, scenes = old.get("clear", {}), {s["date"]: s for s in old.get("scenes", [])}
    rejected = old.get("rejected", {})
    prior = clear if old and old.get("version") != VERSION else {}
    if prior:                                # 規則改過：雲量全部重算，有變動的影像重抓
        clear, rejected, old = {}, {}, {}
    rivers = update.load_mask(site["id"], g)
    reach = site.get("corridor_m", cfg["corridor_m"]) / 10
    dist = nd.distance_transform_edt(~rivers); around, keep = dist <= reach, dist <= reach + update.HIST_PX
    near = dist <= update.NEAR_PX
    days = find(site["bbox"], start, end)
    todo = [d for d in days if d not in clear]

    def check(d):
        try:
            return d, round(clear_share(days[d], g, around, reader)[0], 3)
        except Exception as e:
            print(f"  {d} 雲量讀取失敗：{type(e).__name__}"); return d, None
    with ThreadPoolExecutor(12) as pool:
        clear.update({d: c for d, c in pool.map(check, todo) if c is not None})
    print(f"  候選 {len(days)} 日，河面可觀測達五成 {sum(c >= MIN_CLEAR for c in clear.values())} 日")
    for d in [d for d in prior if d in scenes and abs(clear.get(d, -1) - prior[d]) > .002]:
        del scenes[d]
    for s in scenes.values():
        if not old:
            s["why"] = []
    ref, dark = reference(folder, meta)

    def take(d, why):
        """下載並檢查一個日期，合格就存檔。"""
        if d in scenes:
            if why not in scenes[d]["why"]:
                scenes[d]["why"].append(why)
            return True
        if d in rejected or d not in days:
            return False
        try:
            b, ok = load(days[d], clear_share(days[d], g, around, reader)[1], g, reader)
        except Exception as e:
            print(f"  {d} 讀取失敗：{type(e).__name__} {e}"); return False
        ndvi, fai, mndwi = core.indices(b["green"], b["red"], b["nir"], b["swir16"])
        see = ok & near
        haze = float(np.percentile(np.clip(b["blue"][see], 0, .25), 2)) - dark if see.any() else 1
        dx, dy, sharp = core.shift(np.where(see, np.clip(mndwi, -1, 1), np.nan), ref)
        if haze > cfg["max_haze"]:
            rejected[d] = "薄雲或霾"; return False
        if sharp < 20 or max(abs(dx), abs(dy)) > 1:
            rejected[d] = f"定位不符（東 {dx*10}、北 {dy*10} 公尺）"; return False
        Image.fromarray(core.encode(ndvi, fai, mndwi, ok & keep)).save(hist / f"{d}_idx.png", optimize=True)
        update.rgb_image(b["red"], b["green"], b["blue"]).save(hist / f"{d}_rgb.jpg", quality=72)
        scenes[d] = {"date": d, "img": True, "why": [why], "source": days[d][0]["collection"] if "collection" in days[d][0] else ""}
        return True

    months, today = {}, dt.date.today().isoformat()
    for y in range(int(str(start)[:4]), int(str(end)[:4]) + 1):
        for m in range(1, 13):
            key = f"{y}-{m:02d}"
            if key > today[:7]:
                break
            done = old.get("months", {}).get(key)
            if done and done.get("date") and key < today[:7]:
                months[key] = done; continue
            cand = sorted((d for d in clear if d[:7] == key and clear[d] >= MIN_CLEAR), key=lambda d: (-clear[d], abs(int(d[8:]) - 15)))
            pick = next((d for d in cand[:TRIES] if take(d, "month")), None)
            best = max((clear[d] for d in clear if d[:7] == key), default=None)
            months[key] = {"date": pick, "candidates": sum(d[:7] == key for d in clear), "best_clear": best}
    pairs, gap = {}, lambda a, b: (dt.date.fromisoformat(a) - dt.date.fromisoformat(b)).days
    for y, e in (events or {}).items():
        usable = sorted(d for d in clear if clear[d] >= MIN_CLEAR and d in days)
        before = next((d for d in reversed(usable) if 0 < gap(e, d) <= NEAR and take(d, "before")), None)
        after = next((d for d in usable if 0 < gap(d, e) <= NEAR and take(d, "after")), None)
        pairs[y] = {"date": e, "before": before, "after": after}

    # 監測範圍逐年計算：用前後各一年的影像，跟著河道變遷走
    for d in [d for d in scenes if not scenes[d]["why"]]:   # 不再被選用
        del scenes[d]
    for f in hist.glob("20*_*"):
        if f.name[:10] not in scenes:
            f.unlink()
    ordered = [scenes[d] for d in sorted(scenes)]; domains = {}
    arr = {s["date"]: np.array(Image.open(hist / f"{s['date']}_idx.png")) for s in ordered}
    for y in sorted({s["date"][:4] for s in ordered}):
        n_ok, n_w = np.zeros(ref.shape, int), np.zeros(ref.shape, int)
        for d, a in arr.items():
            if abs(int(d[:4]) - int(y)) <= 1:
                nv, _, w, ok = core.decode(a); n_ok += ok; n_w += ok & (w > 0) & (nv < cfg["ndvi_sparse"])
        dom = rivers if site.get("fixed") else core.river_domain(n_ok, n_w, rivers, reach, cfg["water_freq"], cfg["min_obs"])
        Image.fromarray((dom * 255).astype(np.uint8)).save(hist / f"domain_{y}.png"); domains[y] = int(dom.sum()) * g["px_m2"]
        for s in ordered:
            if s["date"][:4] == y:
                s.update(core.stats(arr[s["date"]], dom, cfg, g["px_m2"]))
                if s["clear"] < MIN_CLEAR:
                    s["cover"] = None
    res = {"version": VERSION, "grid": g, "domains_m2": domains, "months": months, "scenes": ordered, "rejected": rejected, "clear": clear, "events": pairs}
    hf.write_text(json.dumps(res, ensure_ascii=False), "utf-8")
    print(f"  選出 {sum(bool(m['date']) for m in months.values())}／{len(months)} 個月，剔除 {len(rejected)} 張")
    return res


def rain(site, out, start, end):
    """Open-Meteo 歷史天氣（ERA5 系列再分析，CC BY 4.0）的每日雨量，取範圍中心。
    約 10–25 公里解析度，會低估局部豪雨，只用來找雨期先後，不是測站值。"""
    w, s, e, n = site["bbox"]
    q = {"latitude": round((s + n) / 2, 3), "longitude": round((w + e) / 2, 3), "start_date": start, "end_date": end,
         "daily": "precipitation_sum", "timezone": "Asia/Taipei"}
    d = update.get_json("https://archive-api.open-meteo.com/v1/archive?" + urllib.parse.urlencode(q))["daily"]
    (out / site["id"] / "hist" / "rain.json").write_text(json.dumps(dict(zip(d["time"], d["precipitation_sum"]))), "utf-8")
    return dict(zip(d["time"], d["precipitation_sum"]))


def main():
    p = argparse.ArgumentParser(); here = pathlib.Path(__file__).parent
    p.add_argument("--out", type=pathlib.Path, default=here.parent / "web/data")
    p.add_argument("--site"); p.add_argument("--start", type=int, default=2017); p.add_argument("--end", type=int)
    a = p.parse_args(); conf = json.loads((here / "sites.json").read_text("utf-8"))
    last = dt.date.today(); start = f"{a.start}-01-01"
    end = min(last.isoformat(), f"{a.end or last.year}-12-31")
    ev = here / "events.json"; events = json.loads(ev.read_text("utf-8")) if ev.exists() else {}
    bad = 0; todo = [s for s in conf["sites"] if a.site in (None, "", s["id"])]
    for s in todo:
        print(s["name"], flush=True)
        (a.out / s["id"] / "hist").mkdir(parents=True, exist_ok=True)
        try:
            when = first_rain(rain(s, a.out, start, min(end, (last - dt.timedelta(days=6)).isoformat())))
        except Exception as e:
            when = {}; print(f"  雨量讀取失敗：{type(e).__name__} {e}")
        when.update(events.get(s["id"], {})); when.update(events.get("全部", {}))   # events.json 的實際事件日優先
        try:
            run_site(s, conf["settings"], a.out, start, end, events=when)
        except Exception:
            import traceback; traceback.print_exc(); bad += 1
    if bad == len(todo):
        raise SystemExit("全部失敗")


if __name__ == "__main__":
    main()
