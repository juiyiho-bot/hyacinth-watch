# 南部布袋蓮觀測站

用免費的 Sentinel-2 衛星影像追蹤南部河段的漂浮植生。網站是靜態頁面，由 GitHub Actions 每週二、五自動抓新影像並發布，不需要伺服器，也不需要申請資料帳號。

## 上線步驟

1. 在 GitHub 建立一個公開儲存庫，把這個資料夾的**所有**內容放到 `main` 分支（包含隱藏的 `.github` 資料夾）。
2. 到 Settings → Pages，把 Source 設為 **GitHub Actions**。
3. 到 Actions →「更新衛星資料並發布」→ Run workflow。首次會回溯一年的影像，時間較久。
4. 完成後，網址會顯示在該次執行的結果頁。

首次更新完成前，網站會顯示標明「模擬示範資料」的虛構河段；之後要再看示範，在網址後加 `?demo`。

## 調整河段

編輯 `pipeline/sites.json`，`bbox` 是［西, 南, 東, 北］的經緯度。改動 `bbox` 會讓該河段從頭重建。

### 水域範圍

八個河段的水域範圍已由河道面圖資（`riverpoly`，TWD97 TM2）轉成 `web/masks/<河段 id>.geojson`。圖資更新或改了 `rivers`、`bbox` 時重新產生：

```
python pipeline/build_masks.py riverpoly.shp
```

- **鹽水溪排水**不在圖資中，目前只統計鹽水溪本流。**曾文溪排水**只有以「鹿耳門溪」收錄的下游段。要補上，請用網站的「圈繪範圍」或匯入 GeoJSON，匯出後合併到對應的檔案。
- **高屏溪**是會改道的辮狀河道，`corridor_m: 150` 表示：把河道面外擴 150 公尺，只統計其中實際出現過水面的位置。從未露出水面的地方會漏掉。

| 設定 | 預設 | 意義 |
|---|---|---|
| `lookback_days` | 365 | 每次檢查的回溯天數 |
| `max_tile_cloud` | 60 | 整幅影像雲量上限（%） |
| `min_clear` | 0.7 | 範圍內晴空比例下限 |
| `max_images` | 40 | 每個河段保留的影像期數；更早的只留統計值 |
| `ndvi_sparse`／`ndvi_dense` | 0.30／0.60 | 漂浮植生與濃密的 NDVI 門檻 |
| `fai_min` | 0.02 | FAI 門檻 |

## 發布數據前必做：校正

門檻是起始值，未經南部現地資料驗證。建議選晴空過境日前後三天內現勘或空拍，每類（布袋蓮、大萍、其他水生植物、水面、岸邊草生）至少取數十個點，用巡查清單匯出紀錄，再調整門檻並計算混淆矩陣。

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
- 底圖：內政部國土測繪中心臺灣通用電子地圖
- 介面構想參考 LTSER 花蓮站「鳳林地景觀測站」，程式為重新撰寫
