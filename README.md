# 臺灣西部布袋蓮觀測站

用免費的 Sentinel-2 衛星影像追蹤臺灣西部河段的漂浮植生。網站是靜態頁面，由 GitHub Actions 每週二、五自動抓新影像並發布，不需要伺服器，也不需要申請資料帳號。

## 上線步驟

1. 在 GitHub 建立一個公開儲存庫，把這個資料夾的**所有**內容放到 `main` 分支（包含隱藏的 `.github` 資料夾）。
2. 到 Settings → Pages，把 Source 設為 **GitHub Actions**。
3. 到 Actions →「更新衛星資料並發布」→ Run workflow。首次會回溯一年的影像，時間較久。
4. 完成後，網址會顯示在該次執行的結果頁。

首次更新完成前，網站會顯示標明「模擬示範資料」的虛構河段；之後要再看示範，在網址後加 `?demo`。

## 調整河段

編輯 `pipeline/sites.json`，`bbox` 是［西, 南, 東, 北］的經緯度。改動 `bbox` 會讓該河段從頭重建。

### 水域範圍

大部分河段的水域範圍已由河道面圖資（`riverpoly`，TWD97 TM2）轉成 `web/masks/<河段 id>.geojson`。圖資更新或改了 `rivers`、`bbox` 時重新產生：

```
python pipeline/build_masks.py riverpoly.shp
```

河道圖資測製較早，東港溪、高屏溪等河段的河道已經改變。因此圖資只用來指出「是哪條河」，實際監測範圍由影像決定：在圖資河道外 `corridor_m` 公尺內，取至少 `water_freq`（兩成）晴空日呈現水面、而且與圖資河道相連的像元。

- **嘉南大圳（鹽水溪排水）**不在圖資中，中心線由 2026 年影像描繪，放在 `pipeline/extra/`，不是官方圖資。
- **麻豆排水**（將軍溪上游）也不在圖資中，由影像描繪。渠道窄而固定，設 `"fixed": true` 直接使用描繪範圍。
- **曾文溪排水**只有以「鹿耳門溪」收錄的下游段。
- 長年被蓋滿、從未露出水面的河段會漏掉。已知有這種河段時，請另外圈繪檢視。
- 早於保留期數的影像會移除，只留當時算出的統計值。

| 設定 | 預設 | 意義 |
|---|---|---|
| `lookback_days` | 365 | 每次檢查的回溯天數 |
| `max_tile_cloud` | 60 | 整幅影像雲量上限（%） |
| `min_clear` | 0.7 | 範圍內晴空比例下限 |
| `max_images` | 40 | 每個河段保留的影像期數；更早的只留統計值 |
| `ndvi_sparse`／`ndvi_dense` | 0.30／0.60 | 漂浮植生與濃密的 NDVI 門檻 |
| `corridor_m` | 150 | 從圖資河道往外找水面的距離（公尺），可逐河段設定 |
| `max_haze` | 0.025 | 暗部藍光反射率比平時高出多少就視為薄雲或霾 |
| `fai_min` | 0.02 | FAI 門檻 |

## 十年逐月影像與洪水前後對照

`pipeline/history.py` 從 2017 年起，每個河段每月挑一張河面可觀測範圍最大的合格影像，並找出每年第一場大雨前後最接近的清楚影像。每月 4 日自動補上個月，也可到 Actions →「十年逐月影像」手動執行。

第一場大雨的日期由再分析雨量估計（4 月起首次三日累積達 100 毫米），會漏掉局部豪雨。有實際災害日期時，填進 `pipeline/events.json` 就會優先採用，重跑後生效：

```
{"全部": {"2024": "2024-07-25"}, "donggang": {"2017": "2017-06-03"}}
```

GitHub Pages 的網站容量上限約 1 GB，目前約 0.7 GB，增加河段前請先調低 `max_images`。

## 發布數據前必做：校正

門檻是起始值，未經現地資料驗證。建議選晴空過境日前後三天內現勘或空拍，每類（布袋蓮、大萍、其他水生植物、水面、岸邊草生）至少取數十個點，用巡查清單匯出紀錄，再調整門檻並計算混淆矩陣。

判釋出來的是「漂浮植生」，不能只憑這套門檻認定為布袋蓮。

## 本機執行

```
pip install -r pipeline/requirements.txt
python tests/test_core.py
python pipeline/update.py --site donggang --days 60
python -m http.server -d web 8000
```

## 檔案

- `pipeline/core.py`：指標與分類；`web/core.js` 有相同公式，要一起改
- `pipeline/update.py`：搜尋、讀取、去雲、統計
- `pipeline/build_masks.py`：河道圖資轉水域範圍（另需 scipy）
- `pipeline/make_demo.py`：產生模擬示範資料
- `web/`：網站
- `.github/workflows/update.yml`：自動更新與發布

## 資料來源

- 含修改後的 Copernicus Sentinel 資料，經 Element 84 Earth Search（集合 `sentinel-2-c1-l2a`）取得
- 水域範圍：由河道面開放資料 `riverpoly` 轉製（請依該資料集的授權條款補上提供機關與資料集名稱）
- 雨量：Open-Meteo 歷史天氣（ERA5 系列再分析，CC BY 4.0）
- 底圖：內政部國土測繪中心臺灣通用電子地圖
- 介面構想參考 LTSER 花蓮站「鳳林地景觀測站」，程式為重新撰寫

## 每週追蹤

`pipeline/weekly.py` 在每次更新後產生 `weekly.json`：每週挑一張最清楚的影像，與前三次清楚觀測的中位數比較，標出增加、待複驗、減少。規則寫在該檔開頭。
