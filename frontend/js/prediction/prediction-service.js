// 預測 API、回應驗證、市場備援、表單驗證與 payload 組裝
const HAZARD_CITY_CODE_BY_NAME = Object.freeze({
  "南投縣": 0, "嘉義市": 5, "嘉義縣": 6, "基隆市": 7, "宜蘭縣": 8,
  "屏東縣": 9, "彰化縣": 10, "新北市": 11, "新竹市": 12,
  "新竹縣": 13, "桃園市": 14, "澎湖縣": 15, "臺中市": 16,
  "臺北市": 17, "臺南市": 18, "臺東縣": 19, "花蓮縣": 20,
  "苗栗縣": 21, "金門縣": 23, "雲林縣": 24, "高雄市": 25
});

const STRATEGY_REQUEST_STORAGE_KEY = "rentPredict:lastStrategyRequest:v2";

function setStrategySimulationAvailability(available, message = "") {
  const link = document.getElementById("strategy-demo-link");
  const note = document.getElementById("strategy-demo-note");
  if (note && message) note.textContent = message;
  if (!link) return;
  link.setAttribute("aria-disabled", String(!available));
  if (available) {
    link.setAttribute("href", "rental-strategy.html");
    link.removeAttribute("tabindex");
    link.textContent = "模擬這筆物件 ↗";
  } else {
    link.removeAttribute("href");
    link.setAttribute("tabindex", "-1");
    link.textContent = "目前無法模擬";
  }
}

function clearSavedStrategyRequest(message) {
  try {
    localStorage.removeItem(STRATEGY_REQUEST_STORAGE_KEY);
  } catch (error) {
    console.warn("無法清除舊策略模擬輸入。", error);
  }
  setStrategySimulationAvailability(false, message);
}

function saveStrategySimulationRequest(predictionPayload, predictionResult) {
  const cityName = String(predictionPayload["縣市"] || "").replace(/^台/, "臺");
  const cityCode = HAZARD_CITY_CODE_BY_NAME[cityName];
  const pointRaw = Number(predictionResult.point_pred_raw);
  const point2026 = Number(predictionResult.point_pred_2026);
  const cpiFactor = Number(predictionResult.cpi_factor)
    || (pointRaw > 0 ? point2026 / pointRaw : NaN);
  const lowerRaw = Number(predictionResult.interval_lower_raw);
  const upperRaw = Number(predictionResult.interval_upper_raw);
  const lowerDisplay = Number(predictionResult.interval_lower_2026);
  const upperDisplay = Number(predictionResult.interval_upper_2026);
  if (
    predictionResult.interval_is_empty || predictionResult.strategy_compatible === false ||
    ![lowerRaw, upperRaw, pointRaw, lowerDisplay, upperDisplay, point2026].every(Number.isFinite) ||
    !(0 < lowerRaw && lowerRaw <= pointRaw && pointRaw <= upperRaw) ||
    !(0 < lowerDisplay && lowerDisplay <= point2026 && point2026 <= upperDisplay)
  ) {
    clearSavedStrategyRequest("本次租金區間不符合策略模擬條件；租金點預測仍可參考，請確認資料後重新預測。");
    return false;
  }
  if (!Number.isInteger(cityCode) || !Number.isFinite(cpiFactor) || cpiFactor <= 0) {
    clearSavedStrategyRequest("本次預測的地區或價格倍率不適用於策略模擬。");
    return false;
  }
  const strategyApiUrl = APP_CONFIG.predictionApiUrl.replace(/\/predict\/?(?:\?.*)?$/, "/strategy/simulate");
  const record = {
    schema_version: "rent-predict-strategy-request-2.0",
    saved_at: new Date().toISOString(),
    strategy_api_url: strategyApiUrl,
    request: {
      property_id: `web-${cityCode}-${Date.now()}`,
      city_code: cityCode,
      city_name: cityName,
      property_type: predictionPayload["物件類型"] || null,
      point_rent_2023: pointRaw,
      lower_rent_2023: Number(predictionResult.interval_lower_raw),
      upper_rent_2023: Number(predictionResult.interval_upper_raw),
      point_rent_display: point2026,
      lower_rent_display: Number(predictionResult.interval_lower_2026),
      upper_rent_display: Number(predictionResult.interval_upper_2026),
      display_scale_factor: cpiFactor,
      coverage: predictionResult.coverage_level,
      model_version: predictionResult.model_version,
      run_mode: "web"
    }
  };
  try {
    localStorage.setItem(STRATEGY_REQUEST_STORAGE_KEY, JSON.stringify(record));
    setStrategySimulationAvailability(true, "可用這筆物件執行 V16.3 快速、網頁或報告模擬，並保留背景任務結果。");
    return true;
  } catch (error) {
    console.warn("無法保存出租策略模擬輸入。", error);
    clearSavedStrategyRequest("無法儲存本次物件，請確認瀏覽器允許儲存資料後重新預測。");
    return false;
  }
}

function validatePredictionResponse(data) {
  if (!data || data.status !== "success") {
    throw new PredictionRequestError("service", data?.message || "模型目前無法完成這次預測。");
  }

  const fields = [
    "point_pred_2026",
    "point_pred_raw",
    "interval_lower_2026",
    "interval_upper_2026",
    "interval_lower_raw",
    "interval_upper_raw"
  ];
  if (fields.some(field => typeof data[field] !== "number" || !Number.isFinite(data[field]))) {
    throw new PredictionRequestError("format", "模型回傳的租金資料不完整。");
  }
  if (
    data.model_version !== APP_CONFIG.predictionModelVersion ||
    data.data_version !== APP_CONFIG.predictionDataVersion || data.schema_version !== 3 ||
    data.quantile_crossing_policy !== "raw_quantile_endpoints"
  ) {
    throw new PredictionRequestError(
      "version",
      "預測服務的模型版本尚未更新，請確認 Kaggle 已載入配套的 paper final v3 模型與新版 API。"
    );
  }
  if (
    ![0.8, 0.9, 0.95].includes(data.coverage_level) ||
    data.coverage_level !== APP_CONFIG.predictionCoverage ||
    typeof data.interval_is_empty !== "boolean" ||
    typeof data.strategy_compatible !== "boolean" ||
    typeof data.cpi_factor !== "number" || !Number.isFinite(data.cpi_factor) || data.cpi_factor <= 0 ||
    ![data.interval_width_raw, data.interval_width_2026].every(v => typeof v === "number" && Number.isFinite(v) && v >= 0) ||
    (data.interval_is_empty && (data.interval_width_raw !== 0 || data.interval_width_2026 !== 0)) ||
    (!data.interval_is_empty && (data.interval_lower_raw > data.interval_upper_raw || data.interval_lower_2026 > data.interval_upper_2026))
  ) {
    throw new PredictionRequestError("format", "模型回傳的涵蓋率或區間狀態不完整，請確認已啟用新版 API。");
  }
  return data;
}

async function requestPrediction(payload) {
  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), APP_CONFIG.predictionTimeoutMs);

  try {
    const response = await fetch(APP_CONFIG.predictionApiUrl, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "ngrok-skip-browser-warning": "true"
      },
      body: JSON.stringify(payload),
      signal: controller.signal
    });

    const responseText = await response.text();
    let data;
    try {
      data = responseText ? JSON.parse(responseText) : null;
    } catch (_) {
      throw new PredictionRequestError("format", "預測服務回傳了無法辨識的內容。");
    }

    if (!response.ok) {
      const details = Array.isArray(data?.detail)
        ? data.detail.map(item => `${item.loc?.slice(1).join(".") || "欄位"}：${item.msg}`).join("；")
        : typeof data?.detail === "string" ? data.detail : "";
      throw new PredictionRequestError("http", data?.message || details || `預測服務暫時無法使用（${response.status}）。`);
    }
    return validatePredictionResponse(data);
  } catch (error) {
    if (error.name === "AbortError") {
      throw new PredictionRequestError("timeout", `預測超過 ${APP_CONFIG.predictionTimeoutMs / 1000} 秒仍未完成。`);
    }
    if (error instanceof PredictionRequestError) throw error;
    throw new PredictionRequestError("network", "目前無法連線至預測服務，請檢查網路或服務狀態。");
  } finally {
    clearTimeout(timeoutId);
  }
}

function loadRentalMarketData() {
  if (!rentalMarketDataPromise) {
    rentalMarketDataPromise = fetch(APP_CONFIG.rentalDataUrl)
      .then(response => {
        if (!response.ok) throw new Error(`租金資料載入失敗（${response.status}）`);
        return response.json();
      })
      .catch(error => {
        rentalMarketDataPromise = null;
        throw error;
      });
  }
  return rentalMarketDataPromise;
}

function findMarketReference(data, payload) {
  const district = String(payload["鄉鎮市區"] || "")
    .replace(payload["縣市"] || "", "")
    .replace("万華區", "萬華區");
  const typeMap = {
    "整層住家": "整戶(層)",
    "獨立套房": "獨立套房",
    "分租套房": "分租套 (雅)房",
    "雅房": "分租套 (雅)房"
  };
  const marketType = typeMap[payload["物件類型"]];
  const districtRows = data.filter(row =>
    row["縣市"] === payload["縣市"] &&
    String(row["行政區"]).replace("万華區", "萬華區") === district
  );
  return districtRows.find(row => row["租屋型態與屋齡"] === `${marketType} 不分類`)
    || districtRows.find(row => row["租屋型態與屋齡"] === "不分類 不分類")
    || null;
}

async function useMarketFallback() {
  if (!lastPredictionPayload) return;
  setPredictionStatus("loading", "正在載入市場資料", "將依行政區與租屋型態取得實價統計。", {});

  try {
    const data = await loadRentalMarketData();
    const row = findMarketReference(data, lastPredictionPayload);
    if (!row) throw new Error("找不到符合目前行政區與房型的市場資料。");

    const marketResult = {
      lower: Number(row["總價_25分位"]),
      point: Number(row["總價_50分位"]),
      upper: Number(row["總價_75分位"])
    };
    if (Object.values(marketResult).some(value => !Number.isFinite(value))) {
      throw new Error("市場資料內容不完整。");
    }

    restorePredictionView(pendingPredictionView);
    renderPredictionPrice(marketResult.point);
    renderPredictionIntervals(marketResult, "market");
    clearSavedStrategyRequest("市場統計估算不適用於模型的出租策略模擬，請先完成一次 AI 預測。");
    lastStablePredictionView = capturePredictionView();
    setPredictionStatus(
      "fallback",
      "目前顯示市場資料估算",
      `依 ${lastPredictionPayload["縣市"]}${String(lastPredictionPayload["鄉鎮市區"]).replace(lastPredictionPayload["縣市"], "")}的租賃實價分位呈現，並非 AI 模型預測。`,
      { retry: true }
    );
    scrollToPredictionPriceAndAnimate(marketResult.point);
  } catch (error) {
    setPredictionStatus("error", "市場資料也無法載入", error.message, { retry: true });
  }
}

document.getElementById("retry-prediction-btn")?.addEventListener("click", predictRent);
document.getElementById("market-fallback-btn")?.addEventListener("click", useMarketFallback);
lastStablePredictionView = capturePredictionView();

// =========================================================================
// 預測租金打包與發送 (無需任何額外對照表轉換)
function updateFloorValidation() {
  const floorInput = document.getElementById("所在樓層");
  const heightInput = document.getElementById("建物樓高");
  const floor = Number(floorInput?.value);
  const buildingHeight = Number(heightInput?.value);

  floorInput?.setCustomValidity("");
  if (
    floorInput?.value !== "" &&
    heightInput?.value !== "" &&
    Number.isFinite(floor) &&
    Number.isFinite(buildingHeight) &&
    floor > buildingHeight
  ) {
    floorInput.setCustomValidity("所在樓層不能高於建物樓高。");
  }
}

function validatePredictionForm() {
  const form = document.getElementById("section-form");
  if (!form) return true;
  updateFloorValidation();

  if (form.checkValidity()) return true;
  const invalidField = form.querySelector(":invalid");
  invalidField?.closest(".form-card")?.scrollIntoView({ behavior: "smooth", block: "center" });
  form.reportValidity();
  return false;
}

function initPredictionFormValidation() {
  const form = document.getElementById("section-form");
  [document.getElementById("所在樓層"), document.getElementById("建物樓高")]
    .filter(Boolean)
    .forEach(input => input.addEventListener("input", updateFloorValidation));

  form?.addEventListener("submit", event => {
    event.preventDefault();
    if (document.activeElement === document.getElementById("addressInput")) {
      document.getElementById("searchBtn")?.click();
      return;
    }
    predictRent();
  });
}

async function predictRent() {
  if (!validatePredictionForm()) return;

  // HTML 的空值在 JSON 中以 null 傳送；後端應將 null 轉換成 numpy.nan。
  // JSON 不支援 NaN，JSON.stringify(NaN) 也會自動轉成 null。
  const getTernaryValue = (id) => {
    const value = document.getElementById(id)?.value;
    return value === "" || value === undefined ? null : Number(value);
  };
  const getTernaryFeatures = (name) => Object.fromEntries(
    Array.from(document.querySelectorAll(`select[name="${name}"]`)).map(select => [
      select.dataset.feature,
      select.value === "" ? null : Number(select.value)
    ])
  );
  const toModelBooleanFields = (prefix, values) => Object.fromEntries(
    Object.entries(values).map(([name, value]) => [`${prefix}_${name}？`, value])
  );

  const toNum = (v, fallback = 0) => {
    const n = Number(v);
    return Number.isFinite(n) ? n : fallback;
  };
  const toOptionalNum = (v) => (
    v === "" || v === undefined || v === null ? null : toNum(v, null)
  );

  // ---------- 座標防呆 ----------
  const coordInput = document.getElementById("coordinateDisplay")?.value || "";
  if (!coordInput || coordInput.includes("尚未載入")) {
    alert("請先在地圖上點選物件位置以獲取經緯度座標！");
    return;
  }
  const coordinates = typeof window.parseCoordinateInput === "function"
    ? window.parseCoordinateInput(coordInput)
    : null;
  if (!coordinates) {
    alert("經緯度格式錯誤，請輸入十進位座標或 Google 地圖的度分秒座標。");
    return;
  }
  const { lat, lng } = coordinates;

  // ---------- 直出對齊 API 格式的 Payload ----------
  const buildingTypeValue = document.querySelector('input[name="建築類型"]:checked')?.value || "不限";
  const housingTypeValue = document.querySelector('input[name="物件類型"]:checked')?.value || "不限";

  const managementFeeStatus = getTernaryValue("need_management");
  const parkingFeeStatus = getTernaryValue("need_parking");
  const genderLimitStatus = getTernaryValue("gender_limit_cb");
  const extraFees = getTernaryFeatures("extra_fees");
  const furniture = getTernaryFeatures("furniture");
  const genderLimit = genderLimitStatus === 1
    ? document.getElementById("gender_limit")?.value ?? null
    : genderLimitStatus === 0 ? "不限" : null;
  const managementFee = managementFeeStatus === null
    ? null
    : managementFeeStatus === 0
      ? 0
      : toOptionalNum(document.getElementById("月管理費")?.value);

  if (managementFeeStatus === 1 && managementFee === null) {
    alert("請輸入月管理費金額，或改選「未知」／「無」。");
    return;
  }
  if (genderLimitStatus === 1 && !genderLimit) {
    alert("請選擇性別限制為「限男」或「限女」，或改選「未知」／「無」。");
    return;
  }

  const payload = {
    "縣市": document.getElementById("citySelect")?.value || "",
    "鄉鎮市區": document.getElementById("districtSelect")?.value || "",

    "建築類型": buildingTypeValue,
    "物件類型": housingTypeValue,

    "坪數": toNum(document.getElementById("坪數")?.value, 0),
    "所在樓層": toNum(document.getElementById("所在樓層")?.value, 0),
    "建物樓高": toNum(document.getElementById("建物樓高")?.value, 0),
    "房數": toOptionalNum(document.getElementById("房數")?.value),
    "客廳數": toOptionalNum(document.getElementById("客廳數")?.value),
    "衛浴數": toOptionalNum(document.getElementById("衛浴數")?.value),
    "陽台數": toOptionalNum(document.getElementById("陽台數")?.value),

    "月管理費": managementFee,
    "需要管理費？": managementFeeStatus,
    "需要停車費？": parkingFeeStatus,

    "押金月數": toOptionalNum(document.getElementById("押金月數")?.value),
    "刊登者類型": document.getElementById("刊登者類型")?.value || null,

    "可炊？": getTernaryValue("可炊"),
    "可寵？": getTernaryValue("可寵"),
    "有身份限制？": getTernaryValue("有身份限制"),
    "性別限制": genderLimit,
    "有性別限制？": genderLimitStatus,
    "有產權登記？": getTernaryValue("有產權登記"),

    "常見約略地點_x": lat,
    "常見約略地點_y": lng,
    ...toModelBooleanFields("額外費用", extraFees),
    ...toModelBooleanFields("提供家具", furniture),
    coverage: APP_CONFIG.predictionCoverage
  };

  if (!payload.縣市 || !payload.鄉鎮市區) {
    alert("請選擇縣市與鄉鎮市區！");
    return;
  }

  // ---------- UI 更新（保留前一次成功價格，直到新結果完成） ----------
  renderBasicPropertyDetails({
    buildingType: buildingTypeValue,
    housingType: housingTypeValue,
    area: payload.坪數,
    rooms: payload.房數,
    livingRooms: payload.客廳數,
    bathrooms: payload.衛浴數,
    floor: payload.所在樓層,
    buildingHeight: payload.建物樓高,
    balconies: payload.陽台數
  });

  renderPropertyExtras({
    extraFees,
    furniture,
    managementStatus: managementFeeStatus,
    managementFee,
    parkingStatus: parkingFeeStatus,
    cookStatus: payload["可炊？"],
    petStatus: payload["可寵？"],
    identityStatus: payload["有身份限制？"],
    genderStatus: genderLimitStatus,
    genderDetail: genderLimit,
    propertyRegistration: payload["有產權登記？"],
    contactType: payload.刊登者類型
  });
  await updateLocation();
  updateHeartStatus();
  setHouseImage(housingTypeValue);
  lastPredictionPayload = payload;
  pendingPredictionView = capturePredictionView();

  // ---------- 呼叫 API ----------
  clearSavedStrategyRequest("正在更新預測，完成後會確認本筆物件是否可進行策略模擬。");
  setPredictionLoading(true);
  setPredictionStatus("loading", "AI 模型分析中", `最長等待 ${APP_CONFIG.predictionTimeoutMs / 1000} 秒，期間請勿重複送出。`, {});
  try {
    const data = await requestPrediction(payload);
    saveStrategySimulationRequest(payload, data);
    renderPredictionPrice(Number(data.point_pred_2026));
    renderPredictionIntervals({
      lowerCpi: data.interval_lower_2026,
      upperCpi: data.interval_upper_2026,
      pointRaw: data.point_pred_raw,
      lowerRaw: data.interval_lower_raw,
      upperRaw: data.interval_upper_raw,
      isEmpty: data.interval_is_empty,
      coverage: data.coverage_level
    });
    lastStablePredictionView = capturePredictionView();
    setPredictionStatus(
      "success", "AI 模型預測完成", data.interval_is_empty
        ? "已完成租金點預測；本次區間為空，請確認輸入資料後重新預測。"
        : `已完成 2026 Q1 價格調整與 ${Math.round(data.coverage_level * 100)}% 預測區間分析。`, {}
    );
    scrollToPredictionPriceAndAnimate(Number(data.point_pred_2026));
    document.dispatchEvent(new CustomEvent("rentPrediction:success", {
      detail: { price: Number(data.point_pred_2026), source: "ai" }
    }));
  } catch (error) {
    console.error("預測服務請求失敗:", error);
    restorePredictionView(lastStablePredictionView);
    setPredictionStatus(
      "error",
      error.code === "timeout" ? "預測等待逾時" : "AI 預測服務暫時無法使用",
      `${error.message} 上一次成功結果（若有）已保留。`,
      { retry: true, marketFallback: true }
    );
  } finally {
    setPredictionLoading(false);
  }
}
// 用於搜尋最近的捷運站/火車站 (整合 OSRM 實際路徑)
