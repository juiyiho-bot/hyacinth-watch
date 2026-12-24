"""把河道面圖資（shapefile，TWD97 TM2 121 分帶）轉成各河段的水域範圍。

python pipeline/build_masks.py riverpoly.shp
依 sites.json 的 rivers（河川名稱）挑選圖徵，輸出 web/masks/<id>.geojson。只需 numpy、scipy、pillow。
"""
import json, pathlib, struct, sys
import numpy as np
import core

A, F, K0 = 6378137.0, 1 / 298.257222101, 0.9999
E2 = F * (2 - F); EP = E2 / (1 - E2)


def tm2(lon, lat):
    p, l = np.radians(lat), np.radians(np.asarray(lon, float) - 121)
    n = A / np.sqrt(1 - E2 * np.sin(p) ** 2); t = np.tan(p) ** 2; c = EP * np.cos(p) ** 2; a = l * np.cos(p)
    m = A * ((1 - E2 / 4 - 3 * E2 ** 2 / 64 - 5 * E2 ** 3 / 256) * p - (3 * E2 / 8 + 3 * E2 ** 2 / 32 + 45 * E2 ** 3 / 1024) * np.sin(2 * p)
             + (15 * E2 ** 2 / 256 + 45 * E2 ** 3 / 1024) * np.sin(4 * p) - 35 * E2 ** 3 / 3072 * np.sin(6 * p))
    return (250000 + K0 * n * (a + (1 - t + c) * a ** 3 / 6 + (5 - 18 * t + t * t + 72 * c - 58 * EP) * a ** 5 / 120),
            K0 * (m + n * np.tan(p) * (a * a / 2 + (5 - t + 9 * c + 4 * c * c) * a ** 4 / 24 + (61 - 58 * t + t * t + 600 * c - 330 * EP) * a ** 6 / 720)))


def to_lonlat(x, y):
    x, y = np.asarray(x, float), np.asarray(y, float)
    lat = y / 111000; lon = 121 + (x - 250000) / (111320 * np.cos(np.radians(lat)))
    for _ in range(12):
        X, Y = tm2(lon, lat)
        lon = lon + (x - X) / (111320 * np.cos(np.radians(lat))); lat = lat + (y - Y) / 110700
    return lon, lat


def read_dbf(path):
    b = path.read_bytes(); n, hl, rl = struct.unpack("<IHH", b[4:12]); fields, o = [], 32
    while b[o] != 13:
        fields.append((b[o:o + 11].split(b"\0")[0].decode(), b[o + 16])); o += 32
    for i in range(n):
        p, row, r = 1, {}, b[hl + i * rl:hl + (i + 1) * rl]
        for k, l in fields:
            row[k] = r[p:p + l].decode("utf-8", "replace").strip(); p += l
        yield row


def read_shp(path):
    b, o = path.read_bytes(), 100
    while o < len(b):
        size = struct.unpack(">I", b[o + 4:o + 8])[0] * 2; c = b[o + 8:o + 8 + size]; o += 8 + size
        if struct.unpack("<i", c[:4])[0] != 5:
            yield None, []; continue
        parts, pts = struct.unpack("<2i", c[36:44])
        cut = [*struct.unpack(f"<{parts}i", c[44:44 + 4 * parts]), pts]
        xy = np.frombuffer(c, "<f8", pts * 2, 44 + 4 * parts).reshape(-1, 2)
        yield struct.unpack("<4d", c[4:36]), [xy[cut[i]:cut[i + 1]] for i in range(parts)]


def area(r):
    return np.sum(r[:-1, 0] * r[1:, 1] - r[1:, 0] * r[:-1, 1]) / 2


def inside(pt, r):
    x, y = pt; a, b = r[:-1], r[1:]
    hit = (a[:, 1] > y) != (b[:, 1] > y)
    return bool(np.sum(x < (b[hit, 0] - a[hit, 0]) * (y - a[hit, 1]) / (b[hit, 1] - a[hit, 1]) + a[hit, 0]) % 2)


def polygons(rings):
    """Shapefile 外環順時針、內環逆時針；把每個內環歸到包住它的最小外環。"""
    outer = sorted([[r] for r in rings if area(r) < 0], key=lambda p: -area(p[0]))
    for h in (r for r in rings if area(r) >= 0):
        for p in outer:
            if inside(h[0], p[0]):
                p.append(h); break
    return outer


def summarize(geojson, bbox):
    """wide30：河面中，放得下直徑 30 公尺圓的部分所占比例（2 公尺網格的形態學開運算）。"""
    from scipy import ndimage as nd
    m = np.pad(core.coverage(geojson, core.grid_for(bbox, 2.0), 1) > .5, 10)
    core_px = nd.distance_transform_edt(m) * 2 >= 15
    wide = m & (nd.distance_transform_edt(~core_px) * 2 <= 15)
    cov = core.coverage(geojson, core.grid_for(bbox)); used = cov >= .5
    return {"area_ha": round(float(m.sum()) * 4 / 1e4, 1), "wide30": round(float(wide.sum() / m.sum()), 3),
            "pixels": int(used.sum()), "pure": round(float((cov[used] > .99).mean()), 3)}


def main(shp):
    shp = pathlib.Path(shp); here = pathlib.Path(__file__).parent; out = here.parent / "web/masks"; out.mkdir(exist_ok=True)
    rows, shapes = list(read_dbf(shp.with_suffix(".dbf"))), list(read_shp(shp))
    assert len(rows) == len(shapes)
    for s in json.loads((here / "sites.json").read_text("utf-8"))["sites"]:
        w, so, e, n = s["bbox"]; x, y = tm2([w, e, w, e], [so, so, n, n]); feats = []
        for row, (bb, rings) in zip(rows, shapes):
            if row["RIVER_NAME"] not in s["rivers"] or not bb or bb[0] > x.max() or bb[2] < x.min() or bb[1] > y.max() or bb[3] < y.min():
                continue
            for p in polygons(rings):
                p = [np.round(np.c_[to_lonlat(r[:, 0], r[:, 1])], 6).tolist() for r in p]
                feats.append({"type": "Feature", "properties": {"river": row["RIVER_NAME"]}, "geometry": {"type": "Polygon", "coordinates": p}})
        extra = here / "extra" / f"{s['id']}.geojson"   # 圖資沒有、另外描繪的河段
        names = list(s["rivers"])
        if extra.exists():
            more = json.loads(extra.read_text("utf-8"))["features"]; feats += more
            names += dict.fromkeys(f["properties"]["river"] for f in more)
        gj = {"type": "FeatureCollection", "features": feats}
        if not feats:
            print(s["name"], "圖資中找不到", s["rivers"]); continue
        gj["summary"] = {"rivers": list(dict.fromkeys(names)), **summarize(gj, s["bbox"])}
        (out / f"{s['id']}.geojson").write_text(json.dumps(gj, ensure_ascii=False, separators=(",", ":")), "utf-8")
        print(s["name"], len(feats), "面", gj["summary"])


if __name__ == "__main__":
    main(sys.argv[1])
