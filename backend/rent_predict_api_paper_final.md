# Paper final v3 API 使用說明

新入口：`rent_predict_api_paper_final.py`。
原有 `rent_predict_api.py` 與網頁程式均未修改。

## 部署檔案

在 Kaggle 的同一個可匯入資料夾放置：

- rent_predict_api_paper_final.py（本次新增）
- rent_predictor_model_final.py（組員提供的最新版，不能使用 backend 目前的舊版）
- rent_model_bundle_model_final.joblib（對應 Model paper final v3 / Data paper final v1）
- 現有 hazard_strategy_api.py、hazard_runtime.py 及原本 Hazard 所需參數

本 API 保留現有 /strategy 路由。Hazard 的區間適用規則並未修改。

沿用原本 Kaggle 的模型下載與 Hazard 設定流程，改為下載／上傳新的 API 檔。
先停止原本的 API 或重新啟動 Kaggle Session，避免舊服務佔用 8000 port。
保留原本的 sys.path 與 HAZARD_V15_DIR 設定，將最後的匯入／啟動 cell 改成：

```python
import rent_predict_api_paper_final as api

public_url = api.start_kaggle_tunnel()
```

啟動時會重新載入模型。版本或 bundle 格式不符就停止，避免誤用舊模型。
NGROK_AUTHTOKEN 可由環境變數提供；未設定時會讀取同名 Kaggle Secret。
首次使用時先安裝 requirements-api-paper-final.txt 中的套件；
LightGBM 等模型依賴版本仍應與組員訓練環境一致。

獨立伺服器可使用：

```bash
uvicorn rent_predict_api_paper_final:app --host 0.0.0.0 --port 8000
```

模型改在 FastAPI 啟動時載入；單純 import API 模組不會載入 joblib。
可開啟 /health 確認 model_version、data_version、bundle_sha256。

## 請求規則

沿用現有中文正式欄位。額外費用、家具、停車費等三態皆為 1、0、null。
API 將 null 轉成 np.nan，不把未知改為 0。

新增可選欄位：

- 需要管理費？
- 有性別限制？

這兩個旗標未出現在 JSON 時，API 會省略它們，讓模型依月管理費／性別限制推導。
若明確送 null，模型就保留 NaN，不會推導。
明確送 0 或 1 時，模型會保留原旗標；請讓旗標與詳細欄位一致。
性別限制接受 不限、限男、限女，以及相容現有請求的 男、女；未知使用 null。

可額外傳 coverage：0.80、0.90、0.95（預設 0.90）。
coverage 是 API 選項，不會混進模型原生欄位。

## 回應規則

保留原有六個租金數值欄位及整數四捨五入方式。
不裁切負下界、不交換交叉端點。

新增：

- coverage_level：本次採用的涵蓋率
- interval_is_empty：以四捨五入前端點判斷是否為空區間
- interval_status：valid 或 empty
- interval_width_raw、interval_width_2026：模型提供的未取整區間寬度
- strategy_compatible：非空且原尺度下界（含取整後）大於 0 才為 true；
  此欄只表示租金區間的基本條件，不保證符合所有 Hazard 城市與參數限制
- schema_version、supported_coverage_levels、quantile_crossing_policy

模型輸入錯誤回傳 HTTP 422；未載入模型回傳 503；其他執行錯誤回傳 500。
均包含 status=error 與 message。Pydantic 的請求驗證錯誤使用 FastAPI 標準 detail 格式。

網頁已對齊新版版本檢查、兩個三態旗標、空區間顯示及策略入口判斷。
部署後將 frontend/js/prediction/project.js 的 APP_CONFIG.predictionApiUrl
設為此 API 的 ngrok /predict 網址；舊 API 不符合新版網頁的版本檢查。

## 本機驗證

測試以最新版 predictor 的真實前處理驗證旗標語義；
API 路由測試使用模擬預測結果，不載入 joblib 或啟動 ngrok。
將 PAPER_FINAL_PREDICTOR_PATH 指向組員最新 PY：

```powershell
$env:PAPER_FINAL_PREDICTOR_PATH = 'C:\Users\USER\Downloads\rent_predictor_model_final.py'
python -m unittest discover -s tests -p test_rent_predict_api_paper_final.py -v
```

部署到 Kaggle 後仍需使用新版 joblib 做實際預測驗證。

