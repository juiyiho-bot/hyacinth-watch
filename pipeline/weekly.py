"""每週追蹤：把各河段的影像整理成逐週紀錄，並標出增加、待複驗、減少。輸出 weekly.json。

規則
  每週（週一到週日）挑河面看得最清楚的一張，一樣清楚就用較新的。
  基準：之前三次清楚觀測的中位數。門檻：該河段平常週間變化的第 80 百分位，至少 3 個百分點。
  高出門檻只出現一次，或河面可觀測不到九成，標「待複驗」；下一次清楚觀測仍偏高才標「增加」。
"""
import datetime as dt
import json
import statistics as st

CLEAR = .9      # 低於這個可觀測比例，不用來確認增減
MIN_STEP = .03
SPAN = 52


def monday(day):
    d = dt.date.fromisoformat(day) if isinstance(day, str) else day
    return d - dt.timedelta(d.weekday())


def best_by_week(scenes):
    out = {}
    for s in sorted(scenes, key=lambda s: s["date"]):
        if s.get("cover") is None:
            continue
        k = monday(s["date"])
        if k not in out or s["clear"] >= out[k]["clear"] - .02:
            out[k] = s
    return out


def judge(obs):
    """obs 依日期排序。回傳 (門檻, 每期 {base, status, weak})。"""
    step = sorted(abs(b["cover"] - a["cover"]) for a, b in zip(obs, obs[1:]))
    limit = max(MIN_STEP, step[int(.8 * (len(step) - 1))]) if step else MIN_STEP
    rows, good = [], []           # good：可當基準的清楚觀測
    for s in obs:
        weak = s["clear"] < CLEAR
        base = st.median(g["cover"] for g in good[-3:]) if len(good) >= 2 else None
        status = "first" if base is None else "flat"
        if base is not None:
            d = s["cover"] - base
            if d >= limit:
                status = "up" if not weak and good[-1]["status"] in ("check", "up") else "check"
            elif d <= -limit and not weak:
                status = "down"
        rows.append({"base": base, "status": status, "weak": weak})
        if not weak:
            good.append({"cover": s["cover"], "status": status})
    return limit, rows


def track(meta, hist, weeks):
    best = best_by_week(meta.get("scenes", []))
    keys = sorted(best)
    limit, rows = judge([best[k] for k in keys])
    by = {}
    for i, k in enumerate(keys):
        s, r = best[k], rows[i]
        by[k] = {"date": s["date"], "cover": s["cover"], "veg_m2": s["veg_m2"], "dense_m2": s["dense_m2"], "clear": s["clear"],
                 "img": bool(s.get("img")), "prev": best[keys[i - 1]]["date"] if i and best[keys[i - 1]].get("img") else None, **r}
    month = {}
    for s in (hist or {}).get("scenes", []):
        if s.get("cover") is not None:
            month.setdefault(s["date"][5:7], {}).setdefault(s["date"][:4], []).append(s["cover"])
    usual = {m: {"cover": round(st.median(st.mean(v) for v in ys.values()), 4), "years": len(ys)} for m, ys in month.items()}
    return {"limit": round(limit, 4), "usual": usual, "weeks": [by.get(w) for w in weeks]}


def build(conf, out, today=None):
    today = today or (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=8)).date()
    weeks = [monday(today) - dt.timedelta(7 * i) for i in range(SPAN - 1, -1, -1)]
    load = lambda f: json.loads(f.read_text("utf-8")) if f.exists() else {}
    sites = {s["id"]: track(load(out / s["id"] / "site.json"), load(out / s["id"] / "hist/hist.json"), weeks) for s in conf["sites"]}
    doc = {"weeks": [w.isoformat() for w in weeks], "sites": sites}
    (out / "weekly.json").write_text(json.dumps(doc, ensure_ascii=False), "utf-8")
    return doc
