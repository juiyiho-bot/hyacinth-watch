"""從 Earth Search（Sentinel-2 L2A Collection 1，免帳號）更新監測資料。

python pipeline/update.py --out web/data [--site donggang] [--days 60]
"""
import shutil, argparse, datetime as dt, json, pathlib, time, urllib.parse, urllib.request
import numpy as np
from PIL import Image
import core

HERE = pathlib.Path(__file__).parent
MASKS = HERE.parent / "web/masks"
API = "https://earth-search.aws.element84.com/v1/search"
COLLECTION = "sentinel-2-c1-l2a"
HIST_PX = 3                           # 十年影像的指標只留監測範圍外 30 公尺
NEAR_PX = 80                          # 指標影像只保留河道外 800 公尺內，控制網站容量
METHOD = 3                            # 監測範圍的算法版本，改算法時加 1
BANDS = ("blue", "green", "red", "nir", "swir16")


def get_json(url, tries=4):
    for i in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                return json.load(r)
        except Exception:
            if i == tries - 1:
                raise
            time.sleep(3 * 2 ** i)


def search(bbox, start, end, max_cloud, fetch=get_json):
    """回傳 {日期: [STAC item, …]}；同日相鄰圖幅放在一起，稍後鑲嵌。"""
    q = {"collections": COLLECTION, "bbox": ",".join(map(str, bbox)), "limit": 50,
         "datetime": f"{start}T00:00:00Z/{end}T23:59:59Z"}
    url, days = API + "?" + urllib.parse.urlencode(q), {}
    while url:
        page = fetch(url)
        for it in page["features"]:
            if it["properties"].get("eo:cloud_cover", 100) <= max_cloud:
                days.setdefault(it["properties"]["datetime"][:10], []).append(it)
        url = next((l["href"] for l in page.get("links", [])
                    if l["rel"] == "next" and l.get("method", "GET") == "GET"), None)
    return dict(sorted(days.items()))


def read_asset(asset, g, categorical=False):
    """把單一 COG 讀到監測網格。回傳 (反射率或類別, 有效遮罩)。"""
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.transform import from_origin
    from rasterio.vrt import WarpedVRT
    env = dict(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_MAX_RETRY=4,
               GDAL_HTTP_RETRY_DELAY=2, CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif")
    with rasterio.Env(**env), rasterio.open(asset["href"]) as src:
        with WarpedVRT(src, crs="EPSG:3857", src_nodata=0, nodata=0,
                       transform=from_origin(g["x0"], g["y0"], g["res"], g["res"]),
                       width=g["w"], height=g["h"],
                       resampling=Resampling.nearest if categorical else Resampling.bilinear) as v:
            dn = v.read(1)
    if categorical:
        return dn, dn > 0
    rb = (asset.get("raster:bands") or [{}])[0]
    return dn.astype("float32") * rb.get("scale", 1e-4) + rb.get("offset", 0.0), dn > 0


def mosaic(items, name, g, reader, categorical=False):
    out = ok = None
    for it in items:
        a, m = reader(it["assets"][name], g, categorical)
        if out is None:
            out, ok = a.copy(), m.copy()
        else:
            fill = m & ~ok
            out[fill], ok = a[fill], ok | m
        if ok.all():
            break
    return out, ok


def load_mask(site_id, g):
    f = MASKS / f"{site_id}.geojson"
    return core.coverage(json.loads(f.read_text("utf-8")), g) >= .5 if f.exists() else None


def rgb_image(r, g, b):
    a = np.clip(np.dstack([r, g, b]) / 0.25, 0, 1) ** (1 / 1.4)
    return Image.fromarray((a * 255).astype(np.uint8))


def reference(wet):
    """歷次影像的中位數水指標；沒有資料的地方補平均值，才不會在邊界產生假特徵。"""
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)      # 修剪掉的區域整片沒有資料
        r = np.nanmedian(wet, 0)
    return np.where(np.isnan(r), np.nanmean(r), r)


def find_bad(folder, scenes, cfg):
    """與歷次影像比對，找出定位偏移或整片薄雲的影像。回傳 {日期: 原因}。"""
    if len(scenes) < 5:
        return {}
    wet, dark = [], []
    for s in scenes:
        _, _, w, ok = core.decode(np.array(Image.open(folder / f"{s['date']}_idx.png")))
        wet.append(np.where(ok, w, np.nan).astype("float32"))
        blue = (np.array(Image.open(folder / f"{s['date']}_rgb.jpg"))[..., 2] / 255) ** 1.4 * 0.25
        dark.append(np.percentile(blue[ok], 2) if ok.any() else 1)
    ref = reference(wet); haze = np.array(dark) - np.median(dark)
    bad = {}
    for s, w, h in zip(scenes, wet, haze):
        dx, dy, sharp = core.shift(w, ref)
        if h > cfg["max_haze"]:
            bad[s["date"]] = "薄雲或霾"
        elif sharp < 20:
            bad[s["date"]] = "與歷次影像不符"
        elif max(abs(dx), abs(dy)) > 1:
            bad[s["date"]] = f"定位偏移約 {round(float(np.hypot(dx, dy)) * 10)} 公尺"
    return bad


def update_site(site, cfg, out, start, end, find=search, reader=read_asset):
    folder = out / site["id"]
    folder.mkdir(parents=True, exist_ok=True)
    meta_f = folder / "site.json"
    (folder / "occurrence.npz").unlink(missing_ok=True)   # 舊版檔案
    g = core.grid_for(site["bbox"])
    old = json.loads(meta_f.read_text("utf-8")) if meta_f.exists() else {}
    stale = old.get("method") != METHOD and any(not s["img"] for s in old.get("scenes", []))
    mask = load_mask(site["id"], g)
    if old.get("domain_type") == "auto" and mask is not None:   # 後來才補上河道範圍：先前因雲剔除的日期重新檢查
        old["checked"] = [s["date"] for s in old["scenes"]]
    if old.get("grid") != g or stale:  # 範圍改過，或方法改過而舊影像已移除無法重算：重來
        old = {}
    scenes = {s["date"]: s for s in old.get("scenes", [])}
    checked = set(old.get("checked", []))
    shape = (g["h"], g["w"])
    if mask is not None:
        from scipy import ndimage as nd
        reach = site.get("corridor_m", cfg["corridor_m"]) / 10
        away = nd.distance_transform_edt(~mask); around, near = away <= reach, away <= NEAR_PX
        if old.get("hist_px") != HIST_PX:                    # 修剪先前存的十年影像；監測範圍內的值不變
            for f in (folder / "hist").glob("*_idx.png"):
                a = np.array(Image.open(f)); a[away > reach + HIST_PX] = 0
                Image.fromarray(a).save(f, optimize=True)

    for day, items in find(site["bbox"], start, end, cfg["max_tile_cloud"]).items():
        if day in checked:
            continue
        try:
            scl, seen = mosaic(items, "scl", g, reader, True)
            ok = core.usable(scl, seen)
            area = around if mask is not None else np.ones(shape, bool)
            if ok[area].mean() < cfg["min_clear"]:
                checked.add(day); continue
            b = {}
            for name in BANDS:
                b[name], m = mosaic(items, name, g, reader)
                ok &= m
        except Exception as e:        # 單景失敗不影響其他日期，下次再試
            print(f"  {day} 讀取失敗，下次重試：{type(e).__name__} {e}")
            continue
        img = core.encode(*core.indices(b["green"], b["red"], b["nir"], b["swir16"]), ok)
        if mask is not None:
            img[~near] = 0
        Image.fromarray(img).save(folder / f"{day}_idx.png", optimize=True)
        rgb_image(b["red"], b["green"], b["blue"]).save(folder / f"{day}_rgb.jpg", quality=82)
        scenes[day] = {"date": day, "ids": [i["id"] for i in items], "img": True}
        checked.add(day)
        print(f"  {day} 已加入")

    ordered = [scenes[d] for d in sorted(scenes)]
    held = [s for s in ordered if s["img"]]
    if mask is not None and not old.get("trimmed"):          # 舊影像補修剪
        for s in held:
            f = folder / f"{s['date']}_idx.png"; a = np.array(Image.open(f)); a[~near] = 0
            Image.fromarray(a).save(f, optimize=True)
    bad = find_bad(folder, held, cfg)
    n_ok, n_w = np.zeros(shape, int), np.zeros(shape, int)
    for s in held:
        s.pop("bad", None)
        if s["date"] in bad:
            s["bad"] = bad[s["date"]]; continue
        ndvi, _, mndwi, ok = core.decode(np.array(Image.open(folder / f"{s['date']}_idx.png")))
        n_ok += ok; n_w += ok & (mndwi > 0) & (ndvi < cfg["ndvi_sparse"])
    if mask is not None and site.get("fixed"):   # 窄而固定的人工渠道：直接用描繪範圍
        domain, kind = mask, "polygon"
    elif mask is not None:
        domain, kind = core.river_domain(n_ok, n_w, mask, reach, cfg["water_freq"], cfg["min_obs"]), "observed"
    else:
        domain, kind = core.water_domain(n_ok, n_w, cfg["water_freq"], cfg["min_obs"]), "auto"
    Image.fromarray((domain * 255).astype(np.uint8)).save(folder / "domain.png")
    for s in ordered:
        if s["img"]:
            s.update(core.stats(np.array(Image.open(folder / f"{s['date']}_idx.png")), domain, cfg, g["px_m2"]))
            if s["clear"] < cfg["min_clear"] or "bad" in s:
                s["cover"] = None     # 河面被雲遮太多或影像品質不佳，不列入曲線
    for s in held[:-cfg["max_images"]]:
        s["img"] = False              # 舊影像移除，統計值保留
        for suffix in ("idx.png", "rgb.jpg"):
            (folder / f"{s['date']}_{suffix}").unlink(missing_ok=True)
    live = {s["date"] for s in ordered if s["img"]}
    for f in folder.glob("20*_*"):    # 範圍改過時，舊網格留下的影像
        if f.name[:10] not in live:
            f.unlink()
    meta = {**{k: site[k] for k in ("id", "name", "area", "bbox", "note", "source")}, "grid": g,
            "method": METHOD, "trimmed": mask is not None, "hist_px": HIST_PX, "domain_type": kind,
            "domain_m2": int(domain.sum()) * g["px_m2"], "scenes": ordered, "checked": sorted(checked)}
    meta_f.write_text(json.dumps(meta, ensure_ascii=False), "utf-8")
    return meta


def write_index(conf, out, demo=False):
    keys = ("id", "name", "area", "bbox", "note", "source")
    rows = []
    for s in conf["sites"]:
        f = out / s["id"] / "site.json"
        m = json.loads(f.read_text("utf-8")) if f.exists() else {"scenes": []}
        rows.append({**{k: s[k] for k in keys}, "count": sum(s["cover"] is not None for s in m["scenes"]), "domain_m2": m.get("domain_m2")})
    (out / "index.json").write_text(json.dumps(
        {"demo": demo, "generated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"),
         "settings": conf["settings"], "sites": rows}, ensure_ascii=False, indent=1), "utf-8")
    import weekly
    weekly.build(conf, out)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=pathlib.Path, default=HERE.parent / "web/data")
    p.add_argument("--site"); p.add_argument("--days", type=int)
    a = p.parse_args()
    conf = json.loads((HERE / "sites.json").read_text("utf-8"))
    end = dt.datetime.now(dt.timezone.utc).date()
    start = end - dt.timedelta(days=a.days or conf["settings"]["lookback_days"])
    failed = []
    todo = [s for s in conf["sites"] if a.site in (None, s["id"])]
    for s in todo:
        print(s["name"])
        try:
            update_site(s, conf["settings"], a.out, start, end)
        except Exception as e:
            failed.append(s["name"]); print(f"  失敗：{type(e).__name__} {e}")
    a.out.mkdir(parents=True, exist_ok=True)
    if not a.site:                    # 已從 sites.json 移除的河段
        for f in a.out.glob("*/site.json"):
            if f.parent.name not in {s["id"] for s in conf["sites"]}:
                shutil.rmtree(f.parent)
    write_index(conf, a.out)
    if todo and len(failed) == len(todo):
        raise SystemExit("所有河段都更新失敗")


if __name__ == "__main__":
    main()
