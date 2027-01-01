import json, pathlib, sys, tempfile
import numpy as np
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "pipeline"))
import core, update
TH = {"ndvi_sparse": .3, "ndvi_dense": .6, "fai_min": .02}
CFG = {**TH, "max_tile_cloud": 60, "min_clear": .7, "max_images": 2, "water_freq": .2, "min_obs": 2, "corridor_m": 50, "max_haze": .025}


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


def test_tm2():
    import build_masks as b
    x, y = b.tm2(121.0, 0.0); assert abs(x - 250000) < 1e-6 and abs(y) < 1e-6
    lon, lat = b.to_lonlat(*b.tm2(120.2, 23.1)); assert abs(lon - 120.2) < 1e-9 and abs(lat - 23.1) < 1e-9


def test_corridor():
    site = {"id": "_t", "name": "t", "area": "", "bbox": [120.0, 22.0, 120.01, 22.01], "note": "", "source": "", "corridor_m": 50, "max_haze": .025}
    f = update.MASKS / "_t.geojson"
    f.write_text(json.dumps({"type": "Polygon", "coordinates": [[[120.004, 22.0], [120.005, 22.0], [120.005, 22.01], [120.004, 22.01], [120.004, 22.0]]]}))
    wet = dict(zip(update.BANDS, (.05, .07, .05, .03, .015))); land = dict(zip(update.BANDS, (.04, .08, .06, .33, .2)))
    def reader(a, g, cat=False):          # 水路與河道面重疊並向東偏，旁邊有不相連的魚塭，遠方也有
        v = np.full((g["h"], g["w"]), 6.0 if a == "scl" else land[a])
        if not cat: v[:, 48:56] = wet[a]; v[:, 57:59] = wet[a]; v[:, 80:90] = wet[a]
        return v.astype("float32"), np.ones(v.shape, bool)
    try:
        with tempfile.TemporaryDirectory() as t:
            ds = ["2026-01-01", "2026-01-02"]
            m = update.update_site(site, CFG, pathlib.Path(t), None, None, lambda *_: {d: [{"id": d, "assets": {n: n for n in (*update.BANDS, "scl")}}] for d in ds}, reader)
            dom = np.array(update.Image.open(pathlib.Path(t) / "_t/domain.png")) > 0
    finally:
        f.unlink()
    assert m["domain_type"] == "observed" and set(np.where(dom.any(0))[0]) == set(range(48, 56))


def test_bad_images():
    rng = np.random.default_rng(1); H, W = 120, 160
    base = rng.random((H // 8, W // 8)).repeat(8, 0).repeat(8, 1)
    with tempfile.TemporaryDirectory() as t:
        t = pathlib.Path(t); sc = [{"date": f"2026-01-{d:02d}"} for d in range(1, 9)]
        for i, s in enumerate(sc):
            w = np.roll(base, (-9, -6), (0, 1)) if i == 3 else base          # 往北 9、往西 6
            w = w - .5 + rng.normal(0, .03, (H, W)); z = np.zeros((H, W))
            update.Image.fromarray(core.encode(z, z, w, z == 0)).save(t / f"{s['date']}_idx.png")
            b = .04 + .05 * base + (.05 if i == 6 else 0)
            update.rgb_image(b, b, b).save(t / f"{s['date']}_rgb.jpg", quality=95)
        bad = update.find_bad(t, sc, CFG)
    assert bad == {"2026-01-04": "定位偏移約 108 公尺", "2026-01-07": "薄雲或霾"}, bad


def test_history_picks_clearest_month():
    import history
    site = {"id": "_h", "name": "t", "area": "", "bbox": [120.0, 22.0, 120.012, 22.012], "note": "", "source": ""}
    f = update.MASKS / "_h.geojson"
    f.write_text(json.dumps({"type": "Polygon", "coordinates": [[[120.005, 22.0], [120.007, 22.0], [120.007, 22.012], [120.005, 22.012], [120.005, 22.0]]]}))
    wet = dict(zip(update.BANDS, (.05, .07, .05, .03, .015))); land = dict(zip(update.BANDS, (.04, .08, .06, .33, .2)))
    tex = np.random.default_rng(2).random((40, 40)).repeat(4, 0).repeat(4, 1)
    cloudy = {"2020-05-05": 30, "2020-05-25": 200, "2020-06-10": 0, "2020-07-01": 0}      # 上方被雲遮住的列數
    def reader(a, g, cat=False):
        d, n = a; H, W = g["h"], g["w"]
        if cat:
            v = np.full((H, W), 6); v[:cloudy.get(d, 0)] = 9; return v.astype("uint8"), np.ones((H, W), bool)
        v = land[n] * ((1.3 - .6 * tex[:H, :W]) if n == 'swir16' else (.8 + .4 * tex[:H, :W])); v[:, W // 2 - 8:W // 2 + 8] = wet[n]
        if d == "2020-06-10": v[:40, W // 2 - 8:W // 2 + 8] = land[n]                    # 六月有漂浮植生
        if d == "2020-07-01": v = np.roll(v, 5, 1)                                       # 七月整張偏移
        return v.astype("float32"), np.ones((H, W), bool)
    item = lambda d: [{"id": d, "assets": {n: (d, n) for n in (*update.BANDS, "scl")}}]
    try:
        with tempfile.TemporaryDirectory() as t:
            out = pathlib.Path(t); live = [f"2026-01-{i:02d}" for i in range(1, 7)]
            update.update_site(site, CFG, out, None, None, lambda *_: {d: item(d) for d in live}, reader)
            more = [f"2020-0{m}-15" for m in (1, 2, 3, 4)]
            r = history.run_site(site, CFG, out, "2020-01-01", "2020-12-31", lambda *_: {d: item(d) for d in (*more, *cloudy)}, reader, events={"2020": "2020-06-01"})
    finally:
        f.unlink()
    m = r["months"]
    assert m["2020-05"]["date"] == "2020-05-05" and m["2020-08"]["date"] is None, (m, r["rejected"])
    assert m["2020-07"]["date"] is None and "定位不符" in r["rejected"]["2020-07-01"], r["rejected"]
    s = {q["date"]: q for q in r["scenes"]}
    assert r["events"]["2020"] == {"date": "2020-06-01", "before": "2020-05-05", "after": "2020-06-10"}
    assert history.first_rain({"2020-03-01": 300, "2020-03-02": 0, "2020-03-03": 0, "2020-04-29": 0, "2020-04-30": 0, "2020-05-01": 60, "2020-05-02": None, "2020-05-03": 45, "2020-06-01": 200}) == {"2020": "2020-05-03"}
    assert s["2020-04-15"]["cover"] == 0 and .2 < s["2020-06-10"]["cover"] < .4, s["2020-06-10"]


def test_false_shadow():
    s = np.full((50, 50), 6); s[:20] = 3
    assert core.usable(s, s > 0).all()                       # 無雲卻有雲影：保留
    s[30:40] = 9
    assert core.usable(s, s > 0).sum() == 50 * 20            # 有雲：雲與雲影都剔除


def test_fixed_channel_added_later():
    site = {"id": "_f", "name": "t", "area": "", "bbox": [120.0, 22.0, 120.01, 22.01], "note": "", "source": "", "fixed": True}
    land = dict(zip(update.BANDS, (.04, .08, .06, .33, .2))); f = update.MASKS / "_f.geojson"
    rd = lambda a, g, cat=False: (np.full((g["h"], g["w"]), 6 if cat else land[a]).astype("uint8" if cat else "float32"), np.ones((g["h"], g["w"]), bool))
    find = lambda *_: {"2026-01-01": [{"id": "x", "assets": {n: n for n in (*update.BANDS, "scl")}}]}
    try:
        with tempfile.TemporaryDirectory() as t:
            a = update.update_site(site, CFG, pathlib.Path(t), None, None, find, rd)
            f.write_text(json.dumps({"type": "Polygon", "coordinates": [[[120.004, 22.0], [120.005, 22.0], [120.005, 22.01], [120.004, 22.01], [120.004, 22.0]]]}))
            b = update.update_site(site, CFG, pathlib.Path(t), None, None, find, rd)
    finally:
        f.unlink(missing_ok=True)
    assert a["domain_type"] == "auto" and b["domain_type"] == "polygon" and b["domain_m2"] > 0 and b["scenes"][0]["cover"] == 1


def test_many_scenes_at_once():
    """首次就抓到超過上限的影像：舊影像移除，但統計值要保留。"""
    site = {"id": "_m", "name": "t", "area": "", "bbox": [120.0, 22.0, 120.01, 22.01], "note": "", "source": ""}
    land = dict(zip(update.BANDS, (.04, .08, .06, .02, .01)))
    rd = lambda a, g, cat=False: (np.full((g["h"], g["w"]), 6 if cat else land[a]).astype("uint8" if cat else "float32"), np.ones((g["h"], g["w"]), bool))
    find = lambda *_: {f"2026-01-0{i}": [{"id": "x", "assets": {n: n for n in (*update.BANDS, "scl")}}] for i in (1, 2, 3, 4)}
    with tempfile.TemporaryDirectory() as t:
        m = update.update_site(site, {**CFG, "max_images": 2}, pathlib.Path(t), None, None, find, rd)
        assert [s["img"] for s in m["scenes"]] == [False, False, True, True] and all("cover" in s for s in m["scenes"])
        assert len(list(pathlib.Path(t).glob("_m/*_rgb.jpg"))) == 2


def test_weekly():
    import weekly
    day = lambda i: (weekly.dt.date(2026, 1, 5) + weekly.dt.timedelta(7 * i)).isoformat()
    run = lambda v: [r["status"] for r in weekly.judge([{"date": day(i), "cover": c, "clear": k} for i, (c, k) in enumerate(v)])[1]]
    calm = [(.01, 1)] * 20
    assert run(calm + [(.1, 1)])[-1] == "check"                          # 第一次偏高：待複驗
    assert run(calm + [(.1, 1), (.11, 1)])[-1] == "up"                   # 再次偏高：增加
    assert run(calm + [(.1, .8), (.11, 1)])[-2:] == ["check", "check"]   # 有雲的那次不算複驗
    assert run(calm + [(.1, 1), (.01, 1)])[-1] == "flat"
    assert run([(.2, 1)] * 20 + [(.02, 1)])[-1] == "down" and run([(.2, 1)] * 20 + [(.02, .8)])[-1] == "flat"
    s = [{"date": "2026-01-05", "cover": .1, "clear": .8}, {"date": "2026-01-07", "cover": .2, "clear": 1}, {"date": "2026-01-10", "cover": None, "clear": .2}]
    assert weekly.best_by_week(s)[weekly.monday("2026-01-11")]["cover"] == .2


def test_config():
    c = json.loads((update.HERE / "sites.json").read_text("utf-8"))
    assert len({s["id"] for s in c["sites"]}) == len(c["sites"])
    for s in c["sites"]:
        w, so, e, n = s["bbox"]; assert 119 < w < e < 122 and 21 < so < n < 25.5


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f(); print("ok", k)
