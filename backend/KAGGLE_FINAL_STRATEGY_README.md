# Kaggle 部署 ver6：出租策略最終版（2026-11-18）

來源為組員的「租金策略模擬器_最終版_對接包.zip」（2026-11-17）。本包直接使用其核心、Hazard 參數與 E2-B1 市場檔案，網站適配層保留現有輸入驗證、物件類型、coverage、背景任務與原版 quick／web／report 模式。

## 這次更新

- 參數版本 `v16-final-no-temporal-calibration`；時間校準倍率為 **1.0**，不再乘原本約 0.761 的事後選定倍率。
- 空屋卡片、開價滑桿與圖表使用 `median_vacancy_days`。平均值與 Q1／Q3 仍保留於 API，供後台分析。
- 模型自我檢查、收益最高點、敏感度分析與 99% 收益平臺規則沿用原包，不自行修改計算。
- API 快取識別納入參數版本；前端拒絕舊參數版或缺中位數的結果，不把平均值誤標成中位數。

## 部署

1. 將 `rent_hazard_api_package_V16_final_ver6_20261118.zip` 上傳為原 Drive API 部署檔案的「新版本」，即可沿用原連結。若建立新 Drive 檔案，更新 `HAZARD_PACKAGE_URL`。
2. **重啟 Kaggle Session**，停止舊服務，避免舊模組與背景工作繼續留在記憶體。
3. 匯入本包的 `rent-model-strategy-final-ver6-kaggle.ipynb`；或用 `kaggle_final_strategy_cells_20261118.py` 取代原本設定、下載、解壓與依賴安裝格。新版格會拒絕 ver5 部署包。
4. ML 模型沿用原本最終版 Drive ZIP，先解壓 API，再安裝 ZIP 裡配對的 predictor 與 joblib。大型 joblib 不包含在本部署包。
5. 執行既有 `NGROK_AUTHTOKEN` Secret／API 匯入與 ngrok 啟動格；同一個網址服務 `/predict` 與 `/strategy/*`。
6. 更新網頁使用的公開網址，重新整理網頁並重新預測一次，再前往出租策略頁。新版前端已更新快取版本。

## 檢查是否成功

啟動文字應為 `Kaggle launcher: ver6-V16-final`。`/strategy/health` 應包含：

```json
{
  "engine": "V16.3",
  "parameter_model_version": "v16-final-no-temporal-calibration",
  "temporal_calibration_factor": 1.0,
  "baseline_already_temporally_calibrated": false
}
```

spec 仍名為 V16.3；請依參數版本辨識本次最終版。回傳的 `preferred_plateau_candidate`、`exact_argmax`、`at_ml_point_p1` 與每一列 `policy_curve` 應有 `median_vacancy_days`、`q1_vacancy_days`、`q3_vacancy_days`，`expected_vacancy_days` 仍是平均值，不能當作中位數顯示。

`/predict` 的欄位與 ML 模型介面不變。策略必須傳入 2023 原始尺度的預測與真實 CRQR 上下界，顯示倍率只用於金額呈現。模式仍是 quick（150×5）、web（400×5）、report（1000×10）。

## 來源限制

組員說明：移除事後時間校準後，2023 Q4 留出資料的出租件數預期／實際約 **1.33**，30 天出租率約 **1.28**，仍有高估限制。這不是宣告過擬合或泛化問題已全部消除。E2-B1 起點仍是 2023-12，沒有用之後實際資料重估。

完整新舊原檔保存在專案 `archives/rental-strategy/`。打包檔的 SHA-256 清單僅驗證檔案一致性，並非獨立模型泛化驗證。
