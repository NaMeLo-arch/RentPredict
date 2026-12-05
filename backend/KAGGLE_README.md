# Kaggle 啟動說明

此壓縮檔已包含新版 `rent_predict_api.py`、`rent_predictor_model_final.py`、Hazard API 與參數檔。

## 部署包 ver4.1（2026-11-01）

ver4.1 修正 pyngrok v3 endpoint 的位址轉換：以完整 `http://127.0.0.1:8000` 和 `proto="http"` 建立隧道，避免裸的 `127.0.0.1:8000` 被接成 `http://localhost:127.0.0.1:8000`。
已使用真實 pyngrok 9.1.1 的轉換流程測試 config v2 / v3，未連線至 ngrok 雲端，實際公開隧道仍需在 Kaggle 驗證。

這是 **ngrok 啟動器修正版**；模型仍是 Model paper final v3 / Data paper final v1，不是新版訓練模型。

- token 由 Kaggle Secret 或 `NGROK_AUTHTOKEN` 環境變數讀取，透過 pyngrok 執行設定傳入。
- 不再呼叫 `ngrok.set_auth_token()`，避免「Authtoken already set」被誤判為儲存失敗。
- 重跑同一個已匯入模組的啟動函式時，先確認並重用原有隧道，不先斷線；原隧道已消失才重建。
- 隧道啟動失敗時不回傳舊網址；錯誤訊息會說明 FastAPI 已啟動但公開隧道尚未確認可用，並遮蔽 token。
- 保留原有 `/predict`、`/health`、`/strategy` 介面、模型、Hazard 參數及其他套件設定。

### 從 ver3 或 ver4 更新

1. 在 Google Drive 替換部署壓縮包。若使用同一檔案的「管理版本」上傳新版，可保留原本的檔案 ID；若另外上傳成新檔，請更新 Notebook 的 `HAZARD_PACKAGE_URL`。
2. 這次更新請先重新啟動 Kaggle Session，再重新執行下載、解壓縮及匯入各格，避免記憶體仍保留舊模組或舊服務佔用 8000 port。
3. 模型 joblib 的下載位置和檔名保持不變；仍需另行提供，沒有包含在這份壓縮包內。
4. 原啟動程式維持不變：

```python
public_url = rent_predict_api.start_kaggle_tunnel()
PREDICT_URL = f"{public_url}/predict"
STRATEGY_URL = f"{public_url}/strategy/simulate"
print("Prediction API：", PREDICT_URL)
print("Strategy API：", STRATEGY_URL)
```

啟動時應看到 `Kaggle launcher: ver4.1`。若仍顯示 `ver4` 或舊的 `set_auth_token` 錯誤堆疊，請確認下載到 ver4.1 並重新啟動 Session。
新建隧道時公開網址可能改變；請以這次成功輸出的網址更新前端。
如更換了 ngrok token，亦請重啟 Session，讓 ngrok agent 以新憑證啟動。

## 另外需要的模型檔

請把組員提供的新版檔案放在解壓縮後的同一層：

```text
rent_model_bundle_model_final.joblib
```

API 啟動時會檢查：

- `model_version = Model paper final v3`
- `data_version = Data paper final v1`
- `schema_version = 3`

## Kaggle Notebook

```python
!pip install -q -r requirements-api.txt

import rent_predict_api as api
public_url = api.start_kaggle_tunnel()
```

請在 Kaggle Secrets 建立 `NGROK_AUTHTOKEN`。啟動後使用輸出的 `/predict` 網址更新前端 `APP_CONFIG.predictionApiUrl`。

可使用 `/health` 確認模型版本、bundle SHA-256 與支援的 coverage。

## 預測介面

- 預設 `coverage` 為 `0.90`，亦支援 `0.80`、`0.95`。
- `需要管理費？`、`有性別限制？` 與其他三態欄位接受 `1`、`0`、`null`。
- `/strategy` 路由與 Hazard v15 參數一併保留。
