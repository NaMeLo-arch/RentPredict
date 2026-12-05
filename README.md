# RentPredict｜租金預測與出租策略分析系統

畢業專題的網頁整合成果，將物件租金預測、區域租金趨勢與出租策略模擬整合為三個可互相切換的操作介面。本儲存庫提供前端網頁、後端 API、模型適配程式與 Kaggle 部署 Notebook。

> 原始碼可供閱讀與研究重現；即時預測及策略模擬需要另行準備配對的模型檔案並啟動後端。大型模型與原始交接壓縮包不包含在一般 Git 版本控制中。

## 主要功能

| 功能 | 說明 |
| --- | --- |
| 物件租金預測 | 輸入地區、坪數、樓層及設備等房屋條件，取得預測月租金與預測區間。 |
| 租金市場趨勢 | 依縣市查看歷史租金指數與接續模擬情境，支援月份查詢及互動圖表。 |
| 出租策略模擬 | 使用物件預測結果，比較不同開價下的模擬收益、出租機率與空屋日數。 |
| 歷史紀錄與收藏 | 在目前瀏覽器保存預測紀錄與收藏物件，供後續查看及重新載入。 |
| 租金分布與生活機能 | 以地圖呈現租金資料、位置搜尋及周邊交通與生活設施。 |

## 系統架構

```text
使用者瀏覽器（HTML / CSS / JavaScript）
    │ JSON 請求與回應
    ▼
ngrok 公開 HTTPS 通道
    ▼
Kaggle：Uvicorn / FastAPI → 租金模型與出租策略模擬
```

前端負責表單、操作回饋與圖表繪製；FastAPI 接收並驗證資料，呼叫部署在 Kaggle 的 Python 程式進行運算。ngrok 將 Kaggle 內部的 `127.0.0.1:8000` 服務連接至公開網址。市場趨勢頁則讀取網站內事先匯出的 JSON，不會在每次切換縣市時重新執行模型。

## 專案結構

```text
RentPredict/
├─ frontend/
│  ├─ project.html                  物件租金預測
│  ├─ market-trends.html            租金市場趨勢
│  ├─ rental-strategy.html          出租策略模擬
│  ├─ css/                         頁面與共用樣式
│  ├─ js/                          表單、API、圖表及互動程式
│  ├─ data/                        行政區、租金與趨勢等網頁資料
│  └─ image/                       網頁圖片與裝飾素材
├─ backend/
│  ├─ rent_predict_api.py          Kaggle 共用 API 入口
│  ├─ rent_predictor_model_final.py 配對模型的前處理與預測程式
│  ├─ hazard_strategy_api.py       策略 API、背景工作及快取
│  ├─ hazard_runtime_v16.py        策略模型適配層
│  ├─ hazard_v16/                  最終版策略模擬核心
│  └─ input/                      策略參數及市場路徑資料
├─ notebooks/                     最終版 Kaggle 部署 Notebook
├─ pipelines/                     資料匯出及部署打包工具
└─ tests/                         API、資料與網頁互動驗證程式
```

## 開啟前端網頁

1. 下載或複製本儲存庫，使用 VS Code 開啟專案根目錄。
2. 安裝 VS Code 的 **Live Server** 擴充功能。
3. 在 `frontend/project.html` 按右鍵，選擇 **Open with Live Server**。
4. 網址應為 `http://127.0.0.1:連接埠/frontend/project.html` 或其他 HTTP 網址，可透過導覽列切換另外兩頁。

請勿直接以 `file://` 開啟 HTML；行政區 JSON、地圖及部分網路請求會受到瀏覽器限制。地圖、生活機能與外部字型等服務需要網路連線。租金趨勢可在未啟動模型 API 的情況下讀取網站內的資料。

## 啟動 Kaggle 後端

1. 在 Kaggle 建立 Notebook 並開啟 Internet，匯入 [`notebooks/rent-model-strategy-final-ver6-kaggle.ipynb`](notebooks/rent-model-strategy-final-ver6-kaggle.ipynb)。
2. 準備最終版 API 部署 ZIP，以及組員提供的模型 ZIP；模型 ZIP 必須包含互相配對的 `rent_predictor_model_final.py` 與 `rent_model_bundle_model_final.joblib`。
3. 檢查 Notebook 的模型與 API 套件下載連結，改為自己有權存取的檔案位置。下載、解壓及安裝時依 Notebook 順序執行，避免混用不同版本。
4. 在 Kaggle Secrets 建立 `NGROK_AUTHTOKEN`，並授權目前 Notebook 存取；不要把 token 直接寫進程式碼或公開 Notebook 輸出。
5. 依序執行儲存格，啟動同一個 FastAPI 與 ngrok，記下輸出的公開網址。
6. 修改 [`frontend/js/prediction/project.js`](frontend/js/prediction/project.js) 的 `APP_CONFIG.predictionApiUrl`，使用該網址下的 `/predict`，例如：

   ```js
   predictionApiUrl: "https://YOUR-NGROK-DOMAIN/predict"
   ```

7. 重新整理網頁，先完成一筆租金預測，再前往出租策略頁進行模擬。

Kaggle Session 與 ngrok 必須持續運作；若重新啟動後公開網址改變，需同步更新前端設定。儲存庫內既有的公開網址是先前部署設定，不保證仍有效。

詳細流程見 [`backend/KAGGLE_FINAL_STRATEGY_README.md`](backend/KAGGLE_FINAL_STRATEGY_README.md)。該文件提及的部署 ZIP、原始交接包及部分備份可能未包含在本儲存庫中，需另行取得；`pipelines/` 中的打包或重建工具也可能依賴這些原始檔案，並非僅下載原始碼就能完整重建。

### API 端點

| 端點 | 用途 |
| --- | --- |
| `GET /health` | 查看租金模型載入狀態與版本。 |
| `POST /predict` | 傳入房屋條件，取得預測租金與區間。 |
| `GET /strategy/health` | 查看策略引擎及參數版本。 |
| `POST /strategy/jobs` | 建立或取得策略模擬背景工作。 |
| `GET /strategy/jobs/{job_id}` | 查詢工作狀態及完成結果。 |
| `POST /strategy/simulate` | 保留的同步策略模擬介面。 |

網頁使用背景工作機制執行策略模擬，並定期查詢進度。後端快取與工作狀態保存在執行環境的記憶體中，重啟服務後不會永久保留。

## 模型與結果的解讀

- 租金模型版本為 `Model paper final v3`，搭配 `Data paper final v1`；預測程式與 joblib 必須來自同一配對版本。載入外部 joblib 前應確認來源可信。
- 租金 API 保留原始 2023 尺度與經 CPI 調整的顯示金額；策略使用原始尺度的預測與區間，顯示倍率只用於金額呈現。
- 策略引擎規格名為 `V16.3`，最終參數版本為 `v16-final-no-temporal-calibration`。空屋日數主要呈現中位數；收益最高點及 99% 收益平臺屬於模擬比較結果。
- 市場趨勢的歷史基期為 `2022-12 = 100`，模擬起點為 `2023-12`；未來情境以歷史末值換算為接續指數，不代表以今日為起點重新估計。
- 預測區間、趨勢情境分位帶與策略收益平臺的意義不同；模擬結果不代表實際市場保證，亦不表示模型的高估或泛化限制已完全消除。

趨勢資料的詳細定義見 [`frontend/data/market-trends/README.md`](frontend/data/market-trends/README.md)。

## 資料與外部服務

- **租金分布資料**：依專題使用的政府公開租賃資料整理，網站讀取 `frontend/data/taiwan_rental_data.json`；引用時應以組員的原始資料來源及研究報告所列版本為準。
- **租金趨勢資料**：組員提供的研究交接結果，整理為 `frontend/data/market-trends/market_trends.json`。前端不重新訓練模型，歷史缺月亦不補造觀測值。
- **地圖與地址搜尋**：使用 Leaflet 顯示地圖，搭配 OpenStreetMap 圖資及 Nominatim 地址服務。
- **生活機能與車站搜尋**：使用 Overpass 查詢 OpenStreetMap 的周邊設施；公開服務的負載及資料完整度會影響速度與結果，這部分不是政府租金資料。
- **示意照片**：使用 Pexels 搜尋照片，照片僅供視覺示意，不代表輸入物件的實際屋況。`frontend/js/prediction/location-service.js` 的 `PEXELS_API_KEY` 需要自行設定。
- **圖片與裝飾素材**：包含組員提供及專案使用的素材。原始碼公開不等於所有資料與素材均可自由再利用，使用時請遵守各來源的授權與標示要求。

## 紀錄儲存與維護

歷史紀錄與收藏清單使用瀏覽器 `localStorage`，含資料版本與讀寫失敗處理，不會自動同步至其他裝置；清除網站資料或更換來源網址也可能使既有紀錄無法讀取。JavaScript 依表單控制、API 請求、儲存、地圖與圖表等職責拆分，方便各功能獨立維護。

`tests/` 提供 API 契約、模型安裝、ngrok 啟動、趨勢資料及前端互動等驗證程式。部分測試需要配對模型、原始交接檔案或 Playwright 等額外環境，請先閱讀對應測試的依賴與路徑設定；測試程式存在不代表目前部署已通過所有檢查。

## 公開前確認

- 移除或替換程式中現存的 API 金鑰；`.gitignore` 無法隱藏已寫在 JavaScript 或 Notebook 裡的金鑰。若金鑰曾公開，應向服務供應商撤銷或更換。瀏覽器直接使用的金鑰仍可被檢視，需保密時應由後端代為呼叫。
- 分享 Notebook 前清除含金鑰、個人資訊或不宜公開網址的輸出，確認模型及資料連結的分享範圍。
- 本 `.gitignore` 排除大型模型、壓縮包、歷史頁面、備份與暫存檔，但保留執行所需的圖片、JSON、策略參數及依賴清單。忽略規則不會自動移除已納入 Git 追蹤的檔案。
- 與組員確認程式、資料及素材可公開的範圍，再決定儲存庫的可見性與授權。本說明不另行授予第三方素材或模型的再利用權利。

## 書面報告引用

可於報告中附上本儲存庫的 GitHub 網址，並在交件時建立如 `v1.0-report` 的版本標籤或 Release，註明報告對應版本，方便查閱相同的程式成果。
