import json, pathlib, sys, tempfile
import numpy as np
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "pipeline"))
import core, update
TH = {"ndvi_sparse": .3, "ndvi_dense": .6, "fai_min": .02}
CFG = {**TH, "max_tile_cloud": 60, "min_clear": .7, "max_images": 2, "water_freq": .2, "min_obs": 2}


def px(*rows):
    b = np.array(rows, float)[None]
    return core.encode(*core.indices(b[..., 1], b[..., 2], b[..., 3], b[..., 4]), np.ones(b.shape[:2], bool))


def test_classes():
    c = core.classify(px((.05, .07, .05, .03, .015), (.03, .07, .04, .42, .17), (.15, .19, .22, .27, .32)), TH)
    assert c.tolist() == [[core.WATER, core.DENSE, core.OTHER]]


def test_roundtrip():
    v = np.linspace(-.05, .35, 200)[None]
    n, f, m, ok = core.decode(core.encode(v, v, v, np.ones(v.shape, bool)))
    assert ok.all() and abs(n - v).max() < .003 and abs(f - v).max() < .0011 and abs(m - v).max() < .0041


def test_ground_area():
    b = [120.44, 22.462, 120.485, 22.515]; g = core.grid_for(b)
    # 球面近似的真實面積，容許 1%（邊界無條件進位）
    k = np.pi / 180 * core.R
    true = (b[2] - b[0]) * k * np.cos(np.radians(22.4885)) * (b[3] - b[1]) * k
    assert abs(g["w"] * g["h"] * g["px_m2"] / true - 1) < .01


def test_search_groups_and_pages():
    def it(i, d, c): return {"id": i, "properties": {"datetime": d + "T02:31:00Z", "eo:cloud_cover": c}}
    pages = {"next": {"features": [it("c", "2026-12-10", 10)], "links": []}}
    first = {"features": [it("a", "2026-12-15", 45), it("b", "2026-12-15", 47), it("x", "2026-12-20", 97)],
             "links": [{"rel": "next", "href": "next", "method": "GET"}]}
    r = update.search([0, 0, 1, 1], "2026-12-01", "2026-12-24", 60, lambda u: pages.get(u, first))
    assert {k: len(v) for k, v in r.items()} == {"2026-12-10": 1, "2026-12-15": 2}


def test_update_incremental_mosaic_and_prune():
    site = {"id": "t", "name": "t", "area": "", "bbox": [120.0, 22.0, 120.002, 22.002], "note": "", "source": ""}
    spec = dict(zip(update.BANDS, (.05, .07, .05, .03, .015)))
    reads = []
    def reader(a, g, cat=False):
        day, part, name = a; reads.append(a)
        ok = np.zeros((g["h"], g["w"]), bool); ok[:, :g["w"] // 2] = part == 0; ok[:, g["w"] // 2:] = part == 1
        v = (9 if day == "2026-01-02" else 6) if name == "scl" else spec[name]
        return np.where(ok, v, 0).astype("uint8" if cat else "float32"), ok
    def finder(days):
        return lambda *_: {d: [{"id": f"{d}{p}", "assets": {n: (d, p, n) for n in (*update.BANDS, "scl")}} for p in (0, 1)] for d in days}
    with tempfile.TemporaryDirectory() as t:
        out = pathlib.Path(t); days = ["2026-01-01", "2026-01-02", "2026-01-03"]
        m = update.update_site(site, CFG, out, None, None, finder(days), reader)
        assert [s["date"] for s in m["scenes"]] == ["2026-01-01", "2026-01-03"]      # 全雲日剔除
        assert m["domain_type"] == "auto" and m["scenes"][0]["cover"] == 0 and m["scenes"][0]["clear"] == 1
        reads.clear()
        m = update.update_site(site, CFG, out, None, None, finder(days + ["2026-01-04"]), reader)
        assert {r[0] for r in reads} == {"2026-01-04"}                                # 只讀新影像
        assert [s["img"] for s in m["scenes"]] == [False, True, True]
        assert not (out / "t/2026-01-01_idx.png").exists() and m["scenes"][0]["cover"] == 0


def test_coverage_and_hole():
    g = core.grid_for([120.0, 22.0, 120.01, 22.01]); sq = lambda a, b: [[120 + a, 22 + a], [120 + b, 22 + a], [120 + b, 22 + b], [120 + a, 22 + b], [120 + a, 22 + a]]
    c = core.coverage({"type": "Polygon", "coordinates": [sq(.002, .008), sq(.004, .006)]}, g)
    k = np.pi / 180 * core.R; true = (.006 ** 2 - .002 ** 2) * k * k * np.cos(np.radians(22.005))
    assert abs(c.sum() * 100 / true - 1) < .01 and c[g["h"] // 2, g["w"] // 2] == 0


def test_narrow_area_unbiased():
    # 斜向 20 公尺寬的窄河道，面積誤差要小於 1%
    g = core.grid_for([120.0, 22.0, 120.02, 22.02]); k = np.pi / 180 * core.R; w = 20 * np.sqrt(2) / (k * np.cos(np.radians(22.01)))
    r = [[120.002, 22.002], [120.002 + w, 22.002], [120.017 + w, 22.0159], [120.017, 22.0159], [120.002, 22.002]]
    true = w * .0139 * k * k * np.cos(np.radians(22.01))
    assert abs(core.coverage({"type": "Polygon", "coordinates": [r]}, g).sum() * 100 / true - 1) < .01


def test_dilate():
    m = np.zeros((21, 21), bool); m[10, 10] = True
    d = core.dilate(m, 5); assert d[10, 15] and d[5, 10] and not d[5, 5] and d.sum() == 81


def test_tm2():
    import build_masks as b
    x, y = b.tm2(121.0, 0.0); assert abs(x - 250000) < 1e-6 and abs(y) < 1e-6
    lon, lat = b.to_lonlat(*b.tm2(120.2, 23.1)); assert abs(lon - 120.2) < 1e-9 and abs(lat - 23.1) < 1e-9


def test_corridor():
    site = {"id": "_t", "name": "t", "area": "", "bbox": [120.0, 22.0, 120.01, 22.01], "note": "", "source": "", "corridor_m": 50}
    f = update.MASKS / "_t.geojson"
    f.write_text(json.dumps({"type": "Polygon", "coordinates": [[[120.004, 22.0], [120.005, 22.0], [120.005, 22.01], [120.004, 22.01], [120.004, 22.0]]]}))
    wet = dict(zip(update.BANDS, (.05, .07, .05, .03, .015))); land = dict(zip(update.BANDS, (.04, .08, .06, .33, .2)))
    def reader(a, g, cat=False):          # 水路在河道面東側 20 公尺外，另有一處遠方魚塭
        v = np.full((g["h"], g["w"]), 6.0 if a == "scl" else land[a])
        if not cat: v[:, 55:57] = wet[a]; v[:, 80:90] = wet[a]
        return v.astype("float32"), np.ones(v.shape, bool)
    try:
        with tempfile.TemporaryDirectory() as t:
            ds = ["2026-01-01", "2026-01-02"]
            m = update.update_site(site, CFG, pathlib.Path(t), None, None, lambda *_: {d: [{"id": d, "assets": {n: n for n in (*update.BANDS, "scl")}}] for d in ds}, reader)
            dom = np.array(update.Image.open(pathlib.Path(t) / "_t/domain.png")) > 0
    finally:
        f.unlink()
    assert m["domain_type"] == "corridor" and set(np.where(dom.any(0))[0]) == {55, 56}


def test_config():
    c = json.loads((update.HERE / "sites.json").read_text("utf-8"))
    assert len({s["id"] for s in c["sites"]}) == len(c["sites"])
    for s in c["sites"]:
        w, so, e, n = s["bbox"]; assert 119 < w < e < 122 and 21 < so < n < 24


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f(); print("ok", k)
