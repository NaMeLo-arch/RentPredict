// 預測狀態、價格與結果區塊渲染
class PredictionRequestError extends Error {
  constructor(code, message) {
    super(message);
    this.name = "PredictionRequestError";
    this.code = code;
  }
}

let priceAnimationFrameId = null;
let priceAnimationTimerId = null;
let priceVisibilityObserver = null;

function setPredictionStatus(state, title, message, actions = {}) {
  const panel = document.getElementById("prediction-status");
  if (!panel) return;

  const icons = { loading: "…", success: "✓", error: "!", fallback: "≈", info: "i" };
  panel.hidden = false;
  panel.dataset.state = state;
  panel.querySelector(".prediction-status-icon").textContent = icons[state] || icons.info;
  document.getElementById("prediction-status-title").textContent = title;
  document.getElementById("prediction-status-message").textContent = message;
  document.getElementById("retry-prediction-btn").hidden = !actions.retry;
  document.getElementById("market-fallback-btn").hidden = !actions.marketFallback;

  const card = document.querySelector(".house-card");
  const isLoading = state === "loading";
  card?.classList.toggle("is-updating", isLoading);
  card?.setAttribute("aria-busy", String(isLoading));
}

function setPredictionLoading(isLoading) {
  const button = document.getElementById("Predict-button");
  if (!button) return;
  button.disabled = isLoading;
  button.setAttribute("aria-busy", String(isLoading));
  button.textContent = isLoading ? "模型分析中…" : "預測租金";
}

function renderPredictionPrice(target) {
  const price = document.getElementById("price");
  if (!price) return;

  const current = Number(price.querySelector(".number")?.textContent.replace(/,/g, "")) || 0;
  price.innerHTML = `
    <div class="price-tag">
      <span class="currency">$</span>
      <span class="number">${current.toLocaleString()}</span>
      <span class="unit">元 / 月</span>
    </div>
  `;
  price.dataset.target = String(target);
}

function animatePredictionPrice(target, duration = 1100) {
  const number = document.querySelector("#price .number");
  const numericTarget = Number(target);
  if (!number || !Number.isFinite(numericTarget)) return;

  if (priceAnimationFrameId !== null) cancelAnimationFrame(priceAnimationFrameId);
  const start = Number(number.textContent.replace(/,/g, "")) || 0;
  const startTime = performance.now();

  const update = currentTime => {
    const progress = Math.min((currentTime - startTime) / duration, 1);
    const easedProgress = 1 - Math.pow(1 - progress, 3);
    const current = Math.round(start + (numericTarget - start) * easedProgress);
    number.textContent = current.toLocaleString();

    if (progress < 1) {
      priceAnimationFrameId = requestAnimationFrame(update);
    } else {
      number.textContent = numericTarget.toLocaleString();
      priceAnimationFrameId = null;
    }
  };

  priceAnimationFrameId = requestAnimationFrame(update);
}

function scrollToPredictionPriceAndAnimate(target) {
  const priceSection = document.querySelector(".price-section");
  const priceNumber = document.querySelector("#price .number");
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  if (priceAnimationTimerId !== null) {
    clearTimeout(priceAnimationTimerId);
    priceAnimationTimerId = null;
  }
  if (priceAnimationFrameId !== null) {
    cancelAnimationFrame(priceAnimationFrameId);
    priceAnimationFrameId = null;
  }
  if (priceVisibilityObserver !== null) {
    priceVisibilityObserver.disconnect();
    priceVisibilityObserver = null;
  }

  priceSection?.scrollIntoView({
    behavior: reduceMotion ? "auto" : "smooth",
    block: "center",
    inline: "nearest"
  });

  if (reduceMotion) {
    if (priceNumber) priceNumber.textContent = Number(target).toLocaleString();
    return;
  }

  if (!priceSection || !("IntersectionObserver" in window)) {
    priceAnimationTimerId = setTimeout(() => {
      priceAnimationTimerId = null;
      animatePredictionPrice(target);
    }, 420);
    return;
  }

  let hasStarted = false;
  const startWhenVisible = () => {
    if (hasStarted) return;
    hasStarted = true;
    priceVisibilityObserver?.disconnect();
    priceVisibilityObserver = null;
    if (priceAnimationTimerId !== null) clearTimeout(priceAnimationTimerId);
    priceAnimationTimerId = null;
    animatePredictionPrice(target);
  };
  priceVisibilityObserver = new IntersectionObserver(entries => {
    if (entries.some(entry => entry.isIntersecting && entry.intersectionRatio >= 0.72)) {
      startWhenVisible();
    }
  }, { threshold: [0.72] });

  priceVisibilityObserver.observe(priceSection);
  priceAnimationTimerId = setTimeout(startWhenVisible, 1100);
}

function escapeResultHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function normalizeTernaryValue(value) {
  if (value === null || value === undefined || value === "") return null;
  const numericValue = Number(value);
  return numericValue === 1 || numericValue === 0 ? numericValue : null;
}

function renderBasicPropertyDetails(details = {}) {
  const detail = document.getElementById("detail");
  if (!detail) return;

  const displayValue = (value) => escapeResultHtml(
    value === null || value === undefined || value === "" ? "未知" : value
  );

  detail.innerHTML = `
    <span class="badge">🏢: ${displayValue(details.buildingType)}</span>
    <span class="badge">🏠: ${displayValue(details.housingType)}</span>
    <span class="badge">📏: ${displayValue(details.area)} 坪</span>
    <span class="badge">🚪: ${displayValue(details.rooms)} 房</span>
    <span class="badge">🛋️: ${displayValue(details.livingRooms)} 廳</span>
    <span class="badge">🚽: ${displayValue(details.bathrooms)} 衛</span>
    <span class="badge">🪜所在樓層: ${displayValue(details.floor)} 樓</span>
    <span class="badge">🏙️建物樓高: ${displayValue(details.buildingHeight)} 樓</span>
    <span class="badge">🌅陽台數: ${displayValue(details.balconies)} 個</span>
  `;
}

function getResultBadgeTemplate(label, value, isFee = false) {
  const normalizedValue = normalizeTernaryValue(value);
  if (normalizedValue === null) return "";
  const safeLabel = escapeResultHtml(label);

  if (normalizedValue === 1) {
    return `<span class="t-badge ${isFee ? "status-fee" : "status-yes"}">✔️ ${safeLabel}</span>`;
  }
  return `<span class="t-badge status-no">❌ ${safeLabel}</span>`;
}

function normalizeFeatureEntries(features) {
  if (Array.isArray(features)) {
    return features.map(item => [item?.feature, item?.value]);
  }
  return Object.entries(features || {});
}

function renderPropertyExtras(options = {}) {
  const extra = document.getElementById("extra");
  if (!extra) return;

  let extraFeesBadges = normalizeFeatureEntries(options.extraFees)
    .map(([feature, value]) => getResultBadgeTemplate(feature, value, true))
    .join("");

  const managementStatus = normalizeTernaryValue(options.managementStatus);
  if (managementStatus === 1) {
    const fee = options.managementFee || 0;
    extraFeesBadges += `<span class="t-badge status-fee">🏢 管理費: ${escapeResultHtml(fee)}元</span>`;
  } else if (managementStatus === 0) {
    extraFeesBadges += `<span class="t-badge status-no">❌ 管理費</span>`;
  }

  const parkingStatus = normalizeTernaryValue(options.parkingStatus);
  if (parkingStatus === 1) {
    extraFeesBadges += `<span class="t-badge status-fee">🚗 另收停車費</span>`;
  } else if (parkingStatus === 0) {
    extraFeesBadges += `<span class="t-badge status-no">❌ 停車費</span>`;
  }

  let rulesBadges = getResultBadgeTemplate("可開伙", options.cookStatus);
  rulesBadges += getResultBadgeTemplate("可養寵物", options.petStatus);
  rulesBadges += getResultBadgeTemplate("身份限制", options.identityStatus);

  const genderStatus = normalizeTernaryValue(options.genderStatus);
  if (genderStatus === 1 && options.genderDetail) {
    rulesBadges += `<span class="t-badge status-yes">👩 ${escapeResultHtml(options.genderDetail)}</span>`;
  } else if (genderStatus === 0) {
    rulesBadges += `<span class="t-badge status-no">❌ 性別限制</span>`;
  }

  const furnitureBadges = normalizeFeatureEntries(options.furniture)
    .map(([feature, value]) => getResultBadgeTemplate(feature, value))
    .join("");

  const registrationStatus = normalizeTernaryValue(options.propertyRegistration);
  const registrationText = registrationStatus === 1
    ? "有產權登記"
    : registrationStatus === 0 ? "無產權登記" : "產權未知";
  const contactText = options.contactType
    ? `刊登身分：${escapeResultHtml(options.contactType)}`
    : "身分未知";

  extra.innerHTML = `
    <div class="result-extras">
      <div class="result-summary">
        <span>🏠 ${registrationText}</span> ｜ <span>👤 ${contactText}</span>
      </div>
      ${extraFeesBadges ? `
        <div class="result-group-box">
          <div class="group-title">💰 附加費用項目</div>
          <div class="badges-container">${extraFeesBadges}</div>
        </div>
      ` : ""}
      ${rulesBadges ? `
        <div class="result-group-box">
          <div class="group-title">📜 居住規範要求</div>
          <div class="badges-container">${rulesBadges}</div>
        </div>
      ` : ""}
      ${furnitureBadges ? `
        <div class="result-group-box">
          <div class="group-title">🛋️ 提供家具設備</div>
          <div class="badges-container">${furnitureBadges}</div>
        </div>
      ` : ""}
    </div>
  `;
}

function clearPredictionIntervals() {
  const intervalDiv = document.getElementById("price-interval");
  if (!intervalDiv) return;
  intervalDiv.innerHTML = "";
  Object.keys(intervalDiv.dataset).forEach(key => delete intervalDiv.dataset[key]);
}

function formatPredictionNumber(value, fallback = "--") {
  if (value === null || value === undefined || value === "") return fallback;
  const number = Number(value);
  return Number.isFinite(number) ? number.toLocaleString() : fallback;
}

function renderPredictionIntervals(data, source = "ai") {
  const intervalDiv = document.getElementById("price-interval");
  if (!intervalDiv) return;
  clearPredictionIntervals();

  if (source === "market") {
    intervalDiv.innerHTML = `
      <div class="prediction-intervals-container">
        <div class="interval-block market-reference">
          <p>📊 行政區市場租金分布：${Number(data.lower).toLocaleString()} ～ ${Number(data.upper).toLocaleString()} 元／月
            <span class="interval-note">中位數 ${Number(data.point).toLocaleString()} 元，資料來源為本專案的租賃實價統計；此結果不是 AI 模型預測。</span>
          </p>
        </div>
      </div>
    `;
    intervalDiv.dataset.source = "market";
    return;
  }

  const pointRawText = formatPredictionNumber(data.pointRaw, "");
  const rawPredictionText = pointRawText
    ? `點預測 ${pointRawText} 元；區間 `
    : "區間 ";
  const coverage = [0.8, 0.9, 0.95].includes(Number(data.coverage)) ? Number(data.coverage) : 0.9;
  // Older favorites lack this flag; infer only if the stored endpoints cross.
  const isEmpty = data.isEmpty === true || Number(data.lowerRaw) > Number(data.upperRaw)
    || Number(data.lowerCpi) > Number(data.upperCpi);
  const intervalLabel = `${Math.round(coverage * 100)}% 預測區間`;
  const intervalNote = isEmpty
    ? `<div class="interval-block interval-warning"><p>本次預測區間為空</p><span class="interval-note">模型的下界高於上界，無法提供有效範圍。租金點預測仍可參考；請確認輸入資料後重新預測。</span></div>`
    : Number(data.lowerRaw) < 0 || Number(data.lowerCpi) < 0
      ? `<div class="interval-block interval-warning"><p>本次區間包含負值</p><span class="interval-note">負值是模型區間的原始端點，不代表實際租金可為負數；本筆結果不適用於策略模擬。</span></div>`
      : "";

  intervalDiv.innerHTML = `
    <div class="prediction-intervals-container">
      ${intervalNote}
      <div class="interval-block cpi-adjusted">
        <p>📈 2026 Q1 價格水準（CPI 調整後）：${isEmpty ? "無有效預測範圍" : `${Number(data.lowerCpi).toLocaleString()} ～ ${Number(data.upperCpi).toLocaleString()} 元／月`}</p>
        <span class="interval-note">${intervalLabel}${isEmpty ? "；原始下界 " + formatPredictionNumber(data.lowerCpi) + " 元，上界 " + formatPredictionNumber(data.upperCpi) + " 元" : ""}</span>
      </div>
      <div class="interval-block raw-model">
        <p>📊 AI 模型 2023 原始尺度：${isEmpty ? `${pointRawText ? `點預測 ${pointRawText} 元；` : ""}無有效預測範圍` : `${rawPredictionText}${formatPredictionNumber(data.lowerRaw)} ～ ${formatPredictionNumber(data.upperRaw)} 元／月`}</p>
        ${isEmpty ? `<span class="interval-note">原始下界 ${formatPredictionNumber(data.lowerRaw)} 元，上界 ${formatPredictionNumber(data.upperRaw)} 元</span>` : ""}
      </div>
    </div>
  `;
  intervalDiv.dataset.lower = data.lowerCpi;
  intervalDiv.dataset.upper = data.upperCpi;
  intervalDiv.dataset.lowerRaw = data.lowerRaw;
  intervalDiv.dataset.upperRaw = data.upperRaw;
  if (pointRawText) intervalDiv.dataset.pointRaw = data.pointRaw;
  intervalDiv.dataset.intervalIsEmpty = String(isEmpty);
  intervalDiv.dataset.coverage = String(coverage);
  intervalDiv.dataset.source = "ai";
}

function capturePredictionView() {
  const image = document.getElementById("houseImage");
  const imageCredit = document.getElementById("houseImageCredit");
  const interval = document.getElementById("price-interval");
  const price = document.getElementById("price");
  const stablePrice = price?.cloneNode(true);
  const targetPrice = Number(price?.dataset.target);
  if (stablePrice && Number.isFinite(targetPrice)) {
    const number = stablePrice.querySelector(".number");
    if (number) number.textContent = targetPrice.toLocaleString();
  }
  return {
    locationText: document.getElementById("location")?.textContent || "",
    detailHtml: document.getElementById("detail")?.innerHTML || "",
    extraHtml: document.getElementById("extra")?.innerHTML || "",
    priceHtml: stablePrice?.innerHTML || "",
    intervalHtml: interval?.innerHTML || "",
    intervalData: interval ? { ...interval.dataset } : {},
    imageSrc: image?.src || "",
    imageAlt: image?.alt || "",
    imageCreditHidden: imageCredit?.hidden ?? true
  };
}

function restorePredictionView(snapshot) {
  if (!snapshot) return;
  document.getElementById("location").textContent = snapshot.locationText;
  document.getElementById("detail").innerHTML = snapshot.detailHtml;
  document.getElementById("extra").innerHTML = snapshot.extraHtml;
  document.getElementById("price").innerHTML = snapshot.priceHtml;

  const interval = document.getElementById("price-interval");
  interval.innerHTML = snapshot.intervalHtml;
  Object.keys(interval.dataset).forEach(key => delete interval.dataset[key]);
  Object.assign(interval.dataset, snapshot.intervalData);

  const image = document.getElementById("houseImage");
  image.src = snapshot.imageSrc;
  image.alt = snapshot.imageAlt;
  const imageCredit = document.getElementById("houseImageCredit");
  if (imageCredit) imageCredit.hidden = snapshot.imageCreditHidden;
}
