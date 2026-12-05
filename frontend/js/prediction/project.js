// 預測服務的共用設定與狀態
// 其他頁面功能分別位於 form-controller、location-service、tabs-controller 與 app-init。
const APP_CONFIG = Object.freeze({
  predictionApiUrl: "https://playroom-wavy-hurt.ngrok-free.dev/predict",
  predictionTimeoutMs: 15000,
  predictionModelVersion: "Model paper final v3",
  predictionDataVersion: "Data paper final v1",
  predictionCoverage: 0.90,
  rentalDataUrl: "data/taiwan_rental_data.json"
});

let lastPredictionPayload = null;
let rentalMarketDataPromise = null;
let lastStablePredictionView = null;
let pendingPredictionView = null;
