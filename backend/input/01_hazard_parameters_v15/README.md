# V15 Hazard 執行參數

將組員匯出的下列七個正式 V15 參數檔放在本資料夾。後端啟動時會一次載入，API 請求不會重讀檔案，也不會在這裡寫入模擬結果。

- `hazard_parameters_v15.json`
- `simulation_input_contract_v15.json`
- `baseline_hazard_by_duration_city_rent_v15.csv`
- `confirmed_price_surface_G_v15.csv`
- `price_support_v15.csv`
- `city_reference_rent_v15.csv`
- `city_rent_demand_scale_v15.csv`

亦可用環境變數 `HAZARD_V15_DIR` 指向其他參數資料夾。若缺檔，`GET /strategy/health` 與 `POST /strategy/simulate` 會回傳 `503`，前端則改讀 `data/rental_strategy_demo_v15.json`。

放入或更新參數檔後請重新啟動 FastAPI，避免執行中的服務混用新舊版本。可在專案根目錄執行：

```powershell
python -m pip install -r requirements-api.txt
python -m uvicorn rent_predict_api:app --host 127.0.0.1 --port 8000
```

啟動後先查看 `http://127.0.0.1:8000/strategy/health`，狀態為 `ready` 才會執行即時模擬。

網站呼叫固定使用 `quick`。`final` 與 `intensive` 保留給報告分析或人工呼叫，三個模式的 replication、cycle 與策略間距均由後端固定，不接受前端任意放大。
