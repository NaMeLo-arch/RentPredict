# Kaggle 部署 ver5：V16.3 出租策略（2026-11-12）

本包包含 FastAPI、paper final v3 predictor、V16.3 Hazard 核心、Hazard 參數，以及 19 城 E2-B1 市場模型。無需額外的 Hazard 檔案、原始租屋大表或第二條 ngrok。

仍需另外提供 `rent_model_bundle_model_final.joblib`，並在 Kaggle 授權 `NGROK_AUTHTOKEN` Secret。joblib 必須對應 Model paper final v3 / Data paper final v1 / schema 3，請沿用已配對的正式模型。

## 更新方式

1. 用本 ZIP 替換 Drive 舊部署包；若另建 Drive 檔案，更新 Notebook 的 `HAZARD_PACKAGE_URL`。
2. **重新啟動 Kaggle Session**，避免舊模組、背景工作或 8000 port 留在記憶體。
3. 使用隨包 `rent-model-hazard-api-v16-3-kaggle.ipynb`，或同步下方新路徑與匯入設定。
4. 新 Notebook 只下載 ZIP 和 joblib；predictor 已包含在 ZIP，不再另外下載覆蓋。
5. 解壓後執行 `pip install -r requirements-api.txt`，再設定參數路徑並匯入。

```python
import os
os.environ['HAZARD_V16_DIR'] = str(WORK_ROOT / 'input' / 'hazard_v16')
os.environ['V16_MARKET_DIR'] = str(WORK_ROOT / 'input' / 'market_e2b1')

import rent_predict_api
public_url = rent_predict_api.start_kaggle_tunnel()
PREDICT_URL = f'{public_url}/predict'
STRATEGY_URL = f'{public_url}/strategy/simulate'
```

啟動應顯示 `Kaggle launcher: ver5-V16.3`。沿用已修好的完整本機 upstream URL 與執行時 token 設定，不會呼叫 `ngrok.set_auth_token()`。

成功後以本次 `/predict` 公開網址更新網頁的 `APP_CONFIG.predictionApiUrl`。新版策略頁使用 v2 儲存資料，請回物件頁重新預測一次；舊版策略請求不會直接套用。

## 端點與資料

- `/predict`、`/health`：ML 預測介面維持原版本與三態欄位；coverage 支援 0.80、0.90、0.95。
- `/strategy/health`：應顯示 `engine = V16.3`、`market_path = e2b1_primary`。
- `/strategy/jobs`、`/strategy/jobs/{id}`：保留背景任務、排隊與結果快取。
- `/strategy/simulate`：保留同步入口，輸出改用原包 `rental-strategy-v16` 格式。
- 策略輸入使用 2023 原始尺度，加上 coverage、顯示倍率與可選 property_type（整層住家／獨立套房／分租套房／雅房）。
- 模式採原包 quick（150×5）、web（400×5，預設）、report（1000×10）。各模式另計價格彈性敏感度。
- 建議價為收益最高點，99% 收益平臺為參考範圍；沒有正式建議時需顯示診斷原因。
- 移除舊版 120 天統計與成功案例平均出租時間；風險數值使用原包 730 天截止期。

E2-B1 模型固定原點為 2023-12，並非即時市場預測；金門、澎湖採 GBM。市場模型 JSON 與 `simulate_rent.py` 受組員 manifest 校驗，請整套部署，不要修改個別參數。

## 檢查

`deployment_manifest.json` 記錄部署檔案 SHA-256；Notebook 會驗證完整性。這是檔案一致性檢查，不是模型結果正確性的證明。

Notebook 最後可啟用策略 smoke test，檢查真正的背景任務結果。原 joblib 未隨包附送，且本機打包測試未建立 Kaggle 公開隧道。
