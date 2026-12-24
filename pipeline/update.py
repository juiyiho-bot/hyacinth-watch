"""從 Earth Search（Sentinel-2 L2A Collection 1，免帳號）更新監測資料。

python pipeline/update.py --out web/data [--site donggang] [--days 60]
"""
import argparse, datetime as dt, json, pathlib, time, urllib.parse, urllib.request
import numpy as np
from PIL import Image
import core

HERE = pathlib.Path(__file__).parent
MASKS = HERE.parent / "web/masks"
API = "https://earth-search.aws.element84.com/v1/search"
COLLECTION = "sentinel-2-c1-l2a"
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


def update_site(site, cfg, out, start, end, find=search, reader=read_asset):
    folder = out / site["id"]
    folder.mkdir(parents=True, exist_ok=True)
    meta_f, occ_f = folder / "site.json", folder / "occurrence.npz"
    g = core.grid_for(site["bbox"])
    old = json.loads(meta_f.read_text("utf-8")) if meta_f.exists() else {}
    if old.get("grid") != g:          # 範圍改過就重來
        old = {}
    scenes = {s["date"]: s for s in old.get("scenes", [])}
    checked = set(old.get("checked", []))
    shape = (g["h"], g["w"])
    if old and occ_f.exists():
        z = np.load(occ_f); n_ok, n_w = z["ok"].astype(int), z["water"].astype(int)
    else:
        n_ok, n_w = np.zeros(shape, int), np.zeros(shape, int)
    mask = load_mask(site["id"], g)
    corridor = site.get("corridor_m", 0) if mask is not None else 0
    if corridor:                      # 辮狀河道會改道：河道面外擴成廊帶，再以實測水面篩選
        mask = core.dilate(mask, round(corridor / 10))

    for day, items in find(site["bbox"], start, end, cfg["max_tile_cloud"]).items():
        if day in checked:
            continue
        try:
            scl, seen = mosaic(items, "scl", g, reader, True)
            ok = seen & ~np.isin(scl, core.BAD_SCL)
            area = mask if mask is not None else np.ones(shape, bool)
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
        Image.fromarray(img).save(folder / f"{day}_idx.png")
        rgb_image(b["red"], b["green"], b["blue"]).save(folder / f"{day}_rgb.jpg", quality=82)
        n_ok += ok; n_w += ok & (core.decode(img)[2] > 0) & (core.decode(img)[0] < cfg["ndvi_sparse"])
        scenes[day] = {"date": day, "ids": [i["id"] for i in items], "img": True}
        checked.add(day)
        print(f"  {day} 已加入")

    if mask is not None and not corridor:
        domain, kind = mask, "polygon"
    else:
        domain, kind = core.water_domain(n_ok, n_w, cfg["water_freq"], cfg["min_obs"]), "auto"
        if corridor:
            domain, kind = domain & mask, "corridor"
    Image.fromarray((domain * 255).astype(np.uint8)).save(folder / "domain.png")
    np.savez_compressed(occ_f, ok=n_ok.astype("uint16"), water=n_w.astype("uint16"))
    ordered = [scenes[d] for d in sorted(scenes)]
    for s in ordered:
        if s["img"]:
            s.update(core.stats(np.array(Image.open(folder / f"{s['date']}_idx.png")), domain, cfg, g["px_m2"]))
    for s in [s for s in ordered if s["img"]][:-cfg["max_images"]]:
        s["img"] = False              # 舊影像移除，統計值保留
        for suffix in ("idx.png", "rgb.jpg"):
            (folder / f"{s['date']}_{suffix}").unlink(missing_ok=True)
    meta = {**{k: site[k] for k in ("id", "name", "area", "bbox", "note", "source")}, "grid": g,
            "domain_type": kind,
            "domain_m2": int(domain.sum()) * g["px_m2"], "scenes": ordered, "checked": sorted(checked)}
    meta_f.write_text(json.dumps(meta, ensure_ascii=False), "utf-8")
    return meta


def write_index(conf, out, demo=False):
    keys = ("id", "name", "area", "bbox", "note", "source")
    rows = []
    for s in conf["sites"]:
        f = out / s["id"] / "site.json"
        n = len(json.loads(f.read_text("utf-8"))["scenes"]) if f.exists() else 0
        rows.append({**{k: s[k] for k in keys}, "count": n})
    (out / "index.json").write_text(json.dumps(
        {"demo": demo, "generated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"),
         "settings": conf["settings"], "sites": rows}, ensure_ascii=False, indent=1), "utf-8")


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
    write_index(conf, a.out)
    if todo and len(failed) == len(todo):
        raise SystemExit("所有河段都更新失敗")


if __name__ == "__main__":
    main()
