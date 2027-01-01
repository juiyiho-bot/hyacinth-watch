"""介面測試：python tests/ui.py <截圖資料夾>（需要 playwright 與 Chrome）"""
import http.server, functools, json, pathlib, sys, threading
from playwright.sync_api import sync_playwright
web = pathlib.Path(__file__).parent.parent / "web"; shots = pathlib.Path(sys.argv[1]); shots.mkdir(exist_ok=True, parents=True)
class Q(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Q, directory=str(web)))
threading.Thread(target=srv.serve_forever, daemon=True).start()
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
    pg = b.new_page(viewport={"width": 1360, "height": 860}); errs = []
    pg.on("pageerror", lambda e: errs.append(str(e))); pg.goto(f"http://127.0.0.1:{srv.server_port}/?demo")
    pg.wait_for_selector("#kpi b"); pg.wait_for_timeout(400); pg.screenshot(path=shots / "1.png")
    site = json.loads((web / "demo-data/demo/site.json").read_text("utf-8"))
    # 瀏覽器重算要與 Python 統計逐期一致
    before = len(site["scenes"]); pg.click("#recalc"); pg.wait_for_function("document.getElementById('chartNote').textContent.includes('重算')")
    tips = pg.eval_on_selector_all("#chart title", "e=>e.map(x=>x.textContent)")
    want = [f"{s['date']} 覆蓋率 {s['cover']*100:.1f}%" for s in site["scenes"]]
    bad = [(x, y) for x, y in zip(want, tips) if x[:10] != y[:10] or abs(float(x.split()[-1][:-1]) - float(y.split("覆蓋率 ")[1].split("%")[0])) > .11]
    assert len(tips) == before and not bad, bad; print("ok 瀏覽器與 Python 統計一致", before, "期")
    pg.click("[data-tab=chg]"); pg.click("[data-kind=shrink]"); pg.click("#scan"); pg.wait_for_selector("#patches .item")
    pg.click("#patches .item button >> nth=1"); pg.click("#patches .item button >> nth=0"); pg.wait_for_timeout(200); pg.screenshot(path=shots / "2.png")
    print("ok 變化篩選", pg.inner_text("#patches .hint"), "清單", pg.inner_text("#nList")); assert pg.inner_text("#nList") == "1"
    pg.click("[data-tab=list]")
    with pg.expect_download() as d: pg.click("#expCsv")
    print("ok CSV", d.value.path().read_text("utf-8-sig").splitlines()[1][:90])
    pg.click("[data-tab=cmp]"); pg.click("#home"); pg.click("#draw"); box = pg.locator("#cv").bounding_box()
    for x, y in ((.3, .2), (.44, .2), (.44, .7), (.3, .7)): pg.mouse.click(box["x"] + box["width"] * x, box["y"] + box["height"] * y); pg.wait_for_timeout(60)
    pg.click("#drawDone"); pg.wait_for_selector("#exportPoly")
    with pg.expect_download() as d: pg.click("#exportPoly")
    gj = d.value.path(); pg.click("#clearPoly"); pg.set_input_files("#file", str(gj)); pg.wait_for_selector("#exportPoly"); print("ok 圈繪、匯出、匯入", pg.inner_text("#domainHint"))
    pg.click("#clearPoly"); pg.click("#layers button >> nth=1"); pg.wait_for_timeout(300); pg.mouse.click(box["x"] + box["width"] * .4, box["y"] + box["height"] * .4); pg.wait_for_selector("#pop table"); pg.screenshot(path=shots / "3.png")
    pg.select_option("#site", "donggang"); pg.wait_for_selector("#empty b"); pg.wait_for_function("document.getElementById('domainHint').textContent.includes('東港溪')"); print(pg.inner_text("#domainHint")); pg.screenshot(path=shots / "4.png"); assert pg.locator("#chart *").count() == 0 and not pg.inner_text("#kpi"); print("ok 尚無影像的河段")
    for s in json.loads((web / "demo-data/index.json").read_text("utf-8"))["sites"][1:]:
        pg.select_option("#site", s["id"]); pg.wait_for_function("n=>document.querySelector('#empty b')?.textContent===n", arg=s["name"]); pg.wait_for_timeout(250); pg.locator("#map").screenshot(path=shots / f"m_{s['id']}.png")
    pg.select_option("#site", "demo"); pg.wait_for_selector("#kpi b"); print("ok 各河段範圍圖、切回示範")
    pg.click("[data-page=weekly]"); pg.wait_for_selector("#wkRows tr"); n = pg.locator("#wkRows tr").count(); last = pg.inner_text("#wkTitle"); pg.wait_for_selector("#wkPics canvas")
    pg.click("#wkPrev"); assert pg.inner_text("#wkTitle") != last; pg.click("#wkNext"); assert pg.inner_text("#wkTitle") == last; pg.click("#wkRows tr:first-child .nm"); pg.wait_for_timeout(300); pg.screenshot(path=shots / "6.png")
    pg.click("#wkOpen"); pg.wait_for_function("document.getElementById('tagB').textContent"); assert pg.is_visible("main"); print("ok 每週追蹤", n, "個河段")
    w = b.new_page(viewport={"width": 1200, "height": 800}); w.goto(f"http://127.0.0.1:{srv.server_port}/?demo#weekly"); w.wait_for_selector("#wkRows tr"); w.wait_for_timeout(500); w.click("[data-page=map]"); w.wait_for_timeout(700)
    assert w.evaluate("(()=>{const c=document.getElementById('cv'),d=c.getContext('2d').getImageData(c.width>>2,c.height>>1,1,1).data;return d[3]})()") == 255; print("ok 從每週追蹤進站再切到地圖")
    m = b.new_page(viewport={"width": 390, "height": 844}, color_scheme="dark"); m.goto(f"http://127.0.0.1:{srv.server_port}/?demo"); m.wait_for_selector("#kpi b"); m.wait_for_timeout(400); m.screenshot(path=shots / "5.png", full_page=True)
    assert m.evaluate("document.documentElement.scrollWidth") <= 390; assert not errs, errs; print("ok 手機版、無程式錯誤")
