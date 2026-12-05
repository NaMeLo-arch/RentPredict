const { svgNode, animateValue, whenVisible } = window.RentVisuals;
const STRATEGY_REQUEST_STORAGE_KEY = "rentPredict:lastStrategyRequest:v2";
const STRATEGY_HTTP_TIMEOUT_MS = 30000;
const STRATEGY_POLL_INTERVAL_MS = 2500;
const SIMULATION_MODE_COPY = Object.freeze({
  quick: {
    kicker: "QUICK SIMULATION",
    name: "快速模式",
    note: "使用 150 次重複、每次 5 個週期，共 750 個模擬週期；搜尋步長 0.05，另含價格彈性敏感度分析。"
  },
  web: {
    kicker: "WEB SIMULATION",
    name: "網頁模式",
    note: "新版預設：400 次重複、每次 5 個週期，共 2,000 個模擬週期；搜尋步長 0.02，另含價格彈性敏感度分析。"
  },
  report: {
    kicker: "REPORT SIMULATION",
    name: "報告模式",
    note: "使用 1,000 次重複、每次 10 個週期，共 10,000 個模擬週期；搜尋步長 0.02，另含價格彈性敏感度分析。"
  }
});
const prefersReducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const simulationModeSelect = document.getElementById("simulation-mode-select");
const runSimulationButton = document.getElementById("run-simulation-button");
let activeCase;
let savedStrategyRequest;
let activeSimulationToken = 0;
const completedModeResults = new Map();

function setStrategyState(state, title, message, kickerText = "") {
  const panel = document.getElementById("strategy-state");
  const results = document.getElementById("strategy-results");
  const kicker = document.getElementById("strategy-state-kicker");
  panel.className = `strategy-state ${state}`;
  panel.hidden = state === "success";
  results.hidden = state !== "success";
  kicker.textContent = kickerText || (state === "loading" ? "SIMULATION" : "SIMULATION UNAVAILABLE");
  document.getElementById("strategy-state-title").textContent = title;
  document.getElementById("strategy-state-message").textContent = message;
}

function readSavedStrategyRequest() {
  try {
    const record = JSON.parse(localStorage.getItem(STRATEGY_REQUEST_STORAGE_KEY) || "null");
    if (record?.schema_version !== "rent-predict-strategy-request-2.0" || !record?.strategy_api_url || !record?.request) return null;
    const request = record.request;
    const lower = Number(request.lower_rent_2023);
    const point = Number(request.point_rent_2023);
    const upper = Number(request.upper_rent_2023);
    if (
      request.model_version !== "Model paper final v3" ||
      ![0.8, 0.9, 0.95].includes(request.coverage) ||
      ![lower, point, upper].every(Number.isFinite) ||
      !(0 < lower && lower <= point && point <= upper)
    ) return null;
    return record;
  } catch (error) {
    console.warn("無法讀取最近一次策略模擬輸入。", error);
    return null;
  }
}

function validateLiveCase(data) {
  const valid = data
    && data.source === "live_api"
    && data.property
    && data.prediction
    && data.status === "success"
    && data.schema_version === "rental-strategy-v16"
    && data.model?.spec === "V16.3"
    && data.model?.parameter_version === "v16-final-no-temporal-calibration"
    && data.recommendation
    && data.sanity_checks
    && data.preferred_plateau_candidate
    && Array.isArray(data.policy_curve)
    && data.policy_curve.length > 1;
  if (!valid) throw new Error("API 尚未回傳出租策略最終版，請更新 Kaggle 部署包並重新啟動 Session。");
  const finite = value => typeof value === "number" && Number.isFinite(value);
  if (![data.prediction.point_display, data.prediction.lower_display, data.prediction.upper_display,
    data.model.failure_cutoff_days, data.preferred_plateau_candidate.median_vacancy_days,
    ...data.recommendation.plateau_p_range].every(finite)
    || !data.policy_curve.every(row => [row.p, row.asking_rent_display, row.annualized_revenue,
      row.probability_confirmed, row.probability_failure, row.median_vacancy_days].every(finite))) {
    throw new Error("模擬結果含有缺漏或無效數值。");
  }
  return data;
}

async function fetchStrategyJson(url, options = {}) {
  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), STRATEGY_HTTP_TIMEOUT_MS);
  try {
    const response = await fetch(url, {
      ...options,
      headers: {
        "Content-Type": "application/json",
        "ngrok-skip-browser-warning": "true",
        ...(options.headers || {})
      },
      signal: controller.signal
    });
    const data = await response.json().catch(() => null);
    if (!response.ok) {
      if (response.status === 404 && url.includes("/strategy/jobs")) {
        throw new Error("後端尚未更新背景任務 API，請重新上傳新版套件並重啟 Kaggle。 ");
      }
      throw new Error(data?.message || data?.detail || `HTTP ${response.status}`);
    }
    return data;
  } catch (error) {
    if (error.name === "AbortError") throw new Error("任務狀態連線逾時，請確認 Kaggle 與 ngrok 仍在線。");
    throw error;
  } finally {
    clearTimeout(timeoutId);
  }
}

function waitForNextStatus() {
  return new Promise(resolve => setTimeout(resolve, STRATEGY_POLL_INTERVAL_MS));
}

async function requestLiveStrategy(record, runMode, token, onStatus) {
  const jobsUrl = record.strategy_api_url.replace(/\/simulate\/?$/, "/jobs");
  if (jobsUrl === record.strategy_api_url) {
    throw new Error("策略 API 網址格式不正確，無法建立背景任務。");
  }

  let job = await fetchStrategyJson(jobsUrl, {
    method: "POST",
    body: JSON.stringify({ ...record.request, run_mode: runMode })
  });

  while (token === activeSimulationToken) {
    onStatus(job);
    if (job.status === "completed") {
      if (!job.result) throw new Error("背景任務已完成，但沒有可讀取的結果。");
      return { caseData: validateLiveCase(job.result), job };
    }
    if (["failed", "expired", "unavailable", "not_found"].includes(job.status)) {
      throw new Error(job.message || "背景模擬未能完成。");
    }
    await waitForNextStatus();
    if (token !== activeSimulationToken) return null;
    const statusUrl = new URL(job.status_url, record.strategy_api_url).href;
    job = await fetchStrategyJson(statusUrl);
  }
  return null;
}

function formatMoney(value, fallback = "—") {
  if (value === null || value === undefined || value === "") return fallback;
  const number = Number(value);
  return Number.isFinite(number)
    ? `${Math.round(number).toLocaleString("zh-TW")} 元`
    : fallback;
}

function formatPercent(value, digits = 1, fallback = "—") {
  if (value === null || value === undefined || value === "") return fallback;
  const number = Number(value);
  return Number.isFinite(number) ? `${(number * 100).toFixed(digits)}%` : fallback;
}

function formatMultiplier(value, fallback = "—") {
  if (value === null || value === undefined || value === "") return fallback;
  const number = Number(value);
  return Number.isFinite(number) ? `${number.toFixed(2)} 倍` : fallback;
}

function formatDays(value, digits = 1, fallback = "—") {
  if (value === null || value === undefined || value === "") return fallback;
  const number = Number(value);
  return Number.isFinite(number) ? `${number.toFixed(digits)} 天` : fallback;
}

function renderSuccessGauge(probability) {
  const gauge = document.getElementById("success-gauge");
  const value = Number(probability);
  const offset = Number.isFinite(value) ? String(100 - Math.min(1, Math.max(0, value)) * 100) : "100";
  gauge.revealObserver?.disconnect();
  gauge.revealObserver = whenVisible(gauge, () => {
    gauge.style.strokeDashoffset = offset;
  });
}

function renderPlateauRuler(caseData) {
  const ruler = document.getElementById("plateau-ruler");
  const pValues = caseData.policy_curve.map(row => Number(row.p)).filter(Number.isFinite);
  const pMin = Math.min(...pValues);
  const pMax = Math.max(...pValues);
  const position = p => `${Math.min(100, Math.max(0, (Number(p) - pMin) / Math.max(pMax - pMin, .01) * 100)).toFixed(1)}%`;
  ruler.style.setProperty("--band-start", position(caseData.recommendation.plateau_p_range[0]));
  ruler.style.setProperty("--band-end", position(caseData.recommendation.plateau_p_range[1]));
  ruler.style.setProperty("--exact", position(1));
  ruler.style.setProperty("--preferred", position(caseData.preferred_plateau_candidate.p));
  document.getElementById("plateau-min-p").textContent = formatMultiplier(pMin);
  document.getElementById("plateau-max-p").textContent = formatMultiplier(pMax);
}

function renderRecommendation(caseData) {
  const recommendation = caseData.recommendation;
  const checksPassed = Object.values(caseData.sanity_checks).every(value => value === true);
  const available = checksPassed && recommendation.p !== null;
  document.getElementById("asking-rent-label").textContent = !available ? "未提供正式建議"
    : recommendation.is_formal ? "收益最高建議開價" : "條件式開價候選";
  animateValue(document.getElementById("recommended-rent"), available ? recommendation.asking_rent_display : null, formatMoney);
  document.getElementById("recommended-multiplier").textContent = available
    ? `合理租金的 ${formatMultiplier(recommendation.p)}` : "請查看下方診斷原因";
  document.getElementById("recommendation-reason").textContent = recommendation.reason;
  const warnings = document.getElementById("strategy-warnings");
  warnings.replaceChildren();
  for (const warning of recommendation.warnings) {
    const item = document.createElement("li");
    item.textContent = warning;
    warnings.append(item);
  }
  warnings.hidden = !warnings.children.length;
}

function renderSummary(caseData) {
  const prediction = caseData.prediction;
  const preferred = caseData.preferred_plateau_candidate;
  const reportingHorizon = caseData.model.failure_cutoff_days;
  const confirmedProbability = preferred.probability_confirmed;
  const failureProbability = preferred.probability_failure;
  const vacancyMedian = preferred.median_vacancy_days;
  animateValue(document.getElementById("prediction-point"), prediction.point_display, formatMoney);
  document.getElementById("prediction-range").textContent = `${Math.round(prediction.coverage * 100)}% 預測區間 ${formatMoney(prediction.lower_display)}–${formatMoney(prediction.upper_display)}`;
  document.getElementById("success-probability-label").textContent = `${reportingHorizon}天內出租成功率`;
  animateValue(document.getElementById("confirmed-probability"), confirmedProbability, value => formatPercent(value));
  renderSuccessGauge(confirmedProbability);
  document.getElementById("failure-probability").textContent = `${reportingHorizon}天內未出租 ${formatPercent(failureProbability)}`;
  animateValue(document.getElementById("vacancy-days"), vacancyMedian, value => formatDays(value, 0));
  document.getElementById("vacancy-days-note").textContent = `最長模擬 ${reportingHorizon} 天；未出租案例以截止天數計`;
  animateValue(document.getElementById("annualized-revenue"), preferred.annualized_revenue, formatMoney);
  document.getElementById("annualized-revenue-note").textContent = `依總收益及總經過時間換算；租期 ${caseData.model.lease_days} 天，模擬截止期 ${reportingHorizon} 天，並非保證收益。`;

}

function renderDecision(caseData) {
  const exact = caseData.at_ml_point_p1;
  const preferred = caseData.preferred_plateau_candidate;
  const [pMin, pMax] = caseData.recommendation.plateau_p_range;
  document.getElementById("plateau-range").textContent = `99% 收益平臺 ${pMin.toFixed(2)}–${pMax.toFixed(2)} 倍`;
  animateValue(document.getElementById("exact-rent"), exact.asking_rent_display, formatMoney);
  document.getElementById("exact-detail").textContent = `${formatMultiplier(exact.p)} · 年化收益 ${formatMoney(exact.annualized_revenue)}`;
  animateValue(document.getElementById("preferred-rent"), preferred.asking_rent_display, formatMoney);
  document.getElementById("preferred-detail").textContent = `${formatMultiplier(preferred.p)} · 年化收益 ${formatMoney(preferred.annualized_revenue)}`;
  renderPlateauRuler(caseData);
}

function addStrategyChartHover(svg, rows, series, options, geometry) {
  if (typeof options.hoverDetails !== "function" || !series.length) return null;

  const { width, height, margin, innerWidth, innerHeight, xMin, xMax, x, y } = geometry;
  const primarySeries = series[0];
  const tooltipWidth = 224;
  const tooltipHeight = 84;
  const hoverLayer = svgNode("g", { class: "strategy-hover-layer" });
  const crosshair = svgNode("line", { class: "strategy-hover-crosshair" });
  const point = svgNode("circle", { class: "strategy-hover-point", r: 5 });
  const tooltip = svgNode("g", { class: "strategy-hover-tooltip" });
  const tooltipBackground = svgNode("rect", {
    class: "strategy-hover-tooltip-bg",
    width: tooltipWidth,
    height: tooltipHeight,
    rx: 10,
    ry: 10
  });
  const tooltipLines = Array.from({ length: 3 }, (_, index) => svgNode("text", {
    class: `strategy-hover-tooltip-line line-${index + 1}`,
    x: 12,
    y: 21 + index * 23
  }));
  const hitArea = svgNode("rect", {
    class: "strategy-hover-hit-area",
    x: margin.left,
    y: margin.top,
    width: innerWidth,
    height: innerHeight
  });

  tooltip.append(tooltipBackground, ...tooltipLines);
  hoverLayer.append(crosshair, point, tooltip);
  svg.append(hoverLayer, hitArea);
  let pinned = false;

  function renderTooltip(row, pointX, pointY, heading = "") {
    const details = options.hoverDetails(row).slice(0, tooltipLines.length);
    const tooltipX = pointX + tooltipWidth + 16 <= width - margin.right
      ? pointX + 12
      : pointX - tooltipWidth - 12;
    const tooltipY = Math.min(
      height - margin.bottom - tooltipHeight - 4,
      Math.max(margin.top + 4, pointY - tooltipHeight / 2)
    );

    crosshair.setAttribute("x1", pointX);
    crosshair.setAttribute("x2", pointX);
    crosshair.setAttribute("y1", margin.top);
    crosshair.setAttribute("y2", height - margin.bottom);
    point.setAttribute("cx", pointX);
    point.setAttribute("cy", pointY);
    tooltip.setAttribute("transform", `translate(${tooltipX},${tooltipY})`);
    tooltipLines.forEach((line, index) => {
      const detail = details[index];
      line.textContent = detail
        ? `${index === 0 && heading ? heading : detail.label}　${detail.value}`
        : "";
    });
    hoverLayer.classList.add("is-visible");
  }

  function showCurvePosition(clientX, clientY) {
    pinned = false;
    const screenMatrix = svg.getScreenCTM();
    if (!screenMatrix) return;
    const cursor = svg.createSVGPoint();
    cursor.x = clientX;
    cursor.y = clientY;
    const svgCursor = cursor.matrixTransform(screenMatrix.inverse());
    const pointerX = Math.min(
      width - margin.right,
      Math.max(margin.left, svgCursor.x)
    );
    const targetP = xMin + (pointerX - margin.left) / innerWidth * (xMax - xMin);
    const upperIndex = rows.findIndex(item => Number(item.p) >= targetP);
    const upperRow = upperIndex < 0 ? rows[rows.length - 1] : rows[upperIndex];
    const lowerRow = upperIndex <= 0 ? rows[0] : rows[upperIndex - 1];
    const lowerP = Number(lowerRow.p);
    const upperP = Number(upperRow.p);
    const ratio = upperP === lowerP ? 0 : (targetP - lowerP) / (upperP - lowerP);
    const row = { ...lowerRow, p: targetP };
    const interpolationKeys = new Set([
      ...series.map(item => item.key),
      ...(options.hoverValueKeys || [])
    ]);
    interpolationKeys.forEach(key => {
      const lowerValue = Number(lowerRow[key]);
      const upperValue = Number(upperRow[key]);
      if (Number.isFinite(lowerValue) && Number.isFinite(upperValue)) {
        row[key] = lowerValue + (upperValue - lowerValue) * ratio;
      }
    });
    const pointX = pointerX;
    const pointValue = primarySeries.transform(Number(row[primarySeries.key]));
    const pointY = y(pointValue);
    renderTooltip(row, pointX, pointY);
  }

  hitArea.addEventListener("pointerenter", event => showCurvePosition(event.clientX, event.clientY));
  hitArea.addEventListener("pointermove", event => showCurvePosition(event.clientX, event.clientY));
  hitArea.addEventListener("pointerdown", event => showCurvePosition(event.clientX, event.clientY));
  hitArea.addEventListener("pointerleave", () => {
    if (!pinned) hoverLayer.classList.remove("is-visible");
  });

  return {
    pinRow(row, heading) {
      pinned = true;
      const pointX = x(Number(row.p));
      const pointValue = primarySeries.transform(Number(row[primarySeries.key]));
      renderTooltip(row, pointX, y(pointValue), heading);
    }
  };
}

function drawStrategyChart(svg, rows, series, options = {}) {
  const width = Math.max(560, svg.parentElement.clientWidth - 42 || 720);
  const height = 300;
  const margin = { top: 24, right: 18, bottom: 42, left: 60 };
  const innerWidth = width - margin.left - margin.right;
  const innerHeight = height - margin.top - margin.bottom;
  const pValues = rows.map(row => Number(row.p));
  const values = rows.flatMap(row => series.map(item => item.transform(Number(row[item.key])))).filter(Number.isFinite);
  const xMin = Math.min(...pValues);
  const xMax = Math.max(...pValues);
  const valueMin = options.yMin ?? Math.min(...values);
  const valueMax = options.yMax ?? Math.max(...values);
  const span = Math.max(valueMax - valueMin, 1);
  const yMin = options.yMin ?? Math.max(0, valueMin - span * .08);
  const yMax = options.yMax ?? valueMax + span * .08;
  const x = value => margin.left + (value - xMin) / Math.max(xMax - xMin, .01) * innerWidth;
  const y = value => margin.top + (yMax - value) / Math.max(yMax - yMin, .01) * innerHeight;

  RentVisuals.cancelPlotReveal(svg);
  const shouldAnimate = options.animate && !prefersReducedMotion;
  svg.replaceChildren();
  svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
  const defs = svgNode("defs");
  const revealClip = svgNode("clipPath", { id: `${svg.id}-reveal` });
  const revealRect = svgNode("rect", { x: 0, y: 0, width, height });
  if (shouldAnimate) revealRect.style.transform = "scaleX(0)";
  revealClip.append(revealRect);
  defs.append(revealClip);
  series.filter(item => item.area).forEach(item => {
    const gradient = svgNode("linearGradient", { id: `${svg.id}-${item.key}-area`, class: `area-gradient ${item.area}`, x1: 0, x2: 0, y1: 0, y2: 1 });
    gradient.append(
      svgNode("stop", { class: "area-stop-top", offset: "0%" }),
      svgNode("stop", { class: "area-stop-bottom", offset: "100%" })
    );
    defs.append(gradient);
  });
  svg.append(defs);
  if (!options.hideNativeTitle) {
    svg.append(svgNode("title", {}, options.title || "策略模擬圖表"));
  }

  if (options.plateau) {
    const left = x(options.plateau.p_min);
    const right = x(options.plateau.p_max);
    svg.append(svgNode("rect", { class: "strategy-plateau-band", x: left, y: margin.top, width: Math.max(1, right - left), height: innerHeight }));
    svg.append(svgNode("line", { class: "strategy-plateau-bound", x1: left, x2: left, y1: margin.top, y2: height - margin.bottom }));
    svg.append(svgNode("line", { class: "strategy-plateau-bound", x1: right, x2: right, y1: margin.top, y2: height - margin.bottom }));
  }

  for (let tick = 0; tick <= 4; tick += 1) {
    const value = yMin + (yMax - yMin) * tick / 4;
    const yPos = y(value);
    svg.append(svgNode("line", { class: "strategy-grid-line", x1: margin.left, x2: width - margin.right, y1: yPos, y2: yPos }));
    svg.append(svgNode("text", { class: "strategy-axis-label", x: margin.left - 8, y: yPos + 4, "text-anchor": "end" }, options.yFormat(value)));
  }
  for (let tick = 0; tick <= 4; tick += 1) {
    const value = xMin + (xMax - xMin) * tick / 4;
    svg.append(svgNode("text", { class: "strategy-axis-label", x: x(value), y: height - 15, "text-anchor": "middle" }, value.toFixed(2)));
  }
  svg.append(svgNode("text", { class: "strategy-axis-title", x: width - margin.right, y: height - 3, "text-anchor": "end" }, "開價倍率 p"));

  if (Number.isFinite(Number(options.guideP))) {
    const guideX = x(Number(options.guideP));
    svg.append(svgNode("line", { class: "strategy-guide", x1: guideX, x2: guideX, y1: margin.top, y2: height - margin.bottom }));
  }

  // 曲線以 clipPath 由左至右展開，呈現「畫出」的效果。
  const seriesLayer = svgNode("g", { "clip-path": `url(#${svg.id}-reveal)` });
  series.forEach(item => {
    const line = RentVisuals.linePath(rows, row => x(Number(row.p)), y, item.key, item.transform);
    if (item.area) {
      const baseline = height - margin.bottom;
      seriesLayer.append(svgNode("path", {
        class: "strategy-area",
        fill: `url(#${svg.id}-${item.key}-area)`,
        d: `${line} L${x(Number(rows.at(-1).p)).toFixed(2)},${baseline} L${x(Number(rows[0].p)).toFixed(2)},${baseline} Z`
      }));
    }
    seriesLayer.append(svgNode("path", { class: item.className, d: line }));
  });
  svg.append(seriesLayer);

  window.RentStrategyExplorer?.bindChart(svg, rows, series, {
    x, y, top: margin.top, bottom: height - margin.bottom
  });

  const markerEntries = [];
  if (options.markers) {
    const preparedMarkers = options.markers.map(marker => {
      const row = rows.reduce((nearest, item) => Math.abs(Number(item.p) - marker.p) < Math.abs(Number(nearest.p) - marker.p) ? item : nearest, rows[0]);
      const value = marker.transform(Number(row[marker.key]));
      return { marker, row, value };
    });
    preparedMarkers.forEach(({ marker, row, value }, markerIndex) => {
      const overlaps = preparedMarkers.some((other, otherIndex) => (
        otherIndex !== markerIndex
        && Math.abs(Number(other.row.p) - Number(row.p)) < 1e-8
        && Math.abs(Number(other.value) - Number(value)) < 1e-6
      ));
      const radius = overlaps ? (marker.className === "exact" ? 9 : 5) : 6;
      const circle = svgNode("circle", {
        class: `strategy-point ${marker.className}${overlaps ? " is-overlapping" : ""}${shouldAnimate ? " is-pending" : ""}`,
        cx: x(Number(row.p)),
        cy: y(value),
        r: radius,
        tabindex: 0,
        role: "button",
        "aria-label": `${marker.label}，${formatMultiplier(row.p)}，點擊查看完整資訊`
      });
      if (!options.hideNativeTitle) {
        circle.append(svgNode("title", {}, `${marker.label}：p=${Number(row.p).toFixed(2)}，${options.yFormat(value)}`));
      }
      markerEntries.push({ circle, marker, row });
    });
  }

  const hoverController = addStrategyChartHover(svg, rows, series, options, {
    width, height, margin, innerWidth, innerHeight, xMin, xMax, x, y
  });

  markerEntries.forEach(({ circle, marker, row }) => {
    const activateMarker = event => {
      event?.preventDefault();
      event?.stopPropagation();
      markerEntries.forEach(entry => {
        entry.circle.classList.remove("is-selected");
      });
      circle.classList.add("is-selected");
      hoverController?.pinRow(row, marker.label);
      window.RentStrategyExplorer?.selectP(row.p, true);
    };
    circle.addEventListener("click", activateMarker);
    circle.addEventListener("keydown", event => {
      if (event.key === "Enter" || event.key === " ") activateMarker(event);
    });
    svg.append(circle);
  });

  if (shouldAnimate) {
    svg.revealObserver = whenVisible(svg, () => {
      markerEntries.forEach(({ circle }) => circle.classList.replace("is-pending", "is-entering"));
      RentVisuals.revealPlot(svg, revealRect, 1100);
    });
  }
}

function renderCharts(caseData, { animate = false } = {}) {
  const rows = caseData.policy_curve;
  const reportingHorizon = caseData.model.failure_cutoff_days;
  const [pMin, pMax] = caseData.recommendation.plateau_p_range;
  const plateau = { p_min: pMin, p_max: pMax };
  const preferredP = Number(caseData.preferred_plateau_candidate.p);
  drawStrategyChart(document.getElementById("revenue-chart"), rows, [
    { key: "annualized_revenue", transform: Number, className: "strategy-revenue-line", area: "revenue" }
  ], {
    title: "開價倍率與年化收益",
    animate,
    hideNativeTitle: true,
    yFormat: value => `${Math.round(value / 1000)}k`,
    plateau,
    guideP: preferredP,
    markers: [
      { p: 1, key: "annualized_revenue", transform: Number, className: "exact", label: "合理租金開價" },
      { p: preferredP, key: "annualized_revenue", transform: Number, className: "preferred", label: "收益最高點" }
    ],
    hoverValueKeys: ["asking_rent_display", "annualized_revenue"],
    hoverDetails: row => [
      { label: "開價倍率", value: formatMultiplier(row.p) },
      { label: "模擬開價", value: formatMoney(row.asking_rent_display) },
      { label: "預期年收益", value: formatMoney(row.annualized_revenue) }
    ]
  });
  drawStrategyChart(document.getElementById("probability-chart"), rows, [
    { key: "probability_confirmed", transform: value => value * 100, className: "strategy-confirmed-line" },
    { key: "probability_failure", transform: value => value * 100, className: "strategy-failed-line" }
  ], {
    title: `開價倍率與${reportingHorizon}天內出租結果機率`,
    animate,
    yMin: 0,
    yMax: 100,
    yFormat: value => `${Math.round(value)}%`,
    guideP: preferredP
  });
  drawStrategyChart(document.getElementById("vacancy-chart"), rows, [
    { key: "median_vacancy_days", transform: Number, className: "strategy-vacancy-line", area: "vacancy" }
  ], {
    title: "開價倍率與空屋日數中位數",
    animate,
    yFormat: value => `${Math.round(value)}日`,
    guideP: preferredP
  });
}

function renderCase(caseData) {
  activeCase = caseData;
  renderRecommendation(caseData);
  renderSummary(caseData);
  renderDecision(caseData);
  window.RentStrategyExplorer?.setData(caseData);
  renderCharts(caseData, { animate: true });
  document.getElementById("market-trend-link").href = `market-trends.html?city_code=${encodeURIComponent(caseData.property.city_code)}`;
}

function updateSimulationModeNote() {
  const mode = simulationModeSelect.value;
  const savedResult = completedModeResults.get(mode);
  document.getElementById("simulation-mode-note").textContent = savedResult
    ? `${SIMULATION_MODE_COPY[mode].note} 已載入本頁完成的結果。`
    : SIMULATION_MODE_COPY[mode].note;
  if (savedResult) {
    // 先顯示結果區塊再繪圖，圖表才量得到實際寬度。
    setStrategyState("success", "模擬完成", "");
    renderCase(savedResult);
  }
}

function setSimulationControlsBusy(isBusy) {
  window.RentInsightUI?.clearFeedback(runSimulationButton);
  simulationModeSelect.disabled = isBusy || !savedStrategyRequest;
  runSimulationButton.disabled = isBusy || !savedStrategyRequest;
  runSimulationButton.setAttribute("aria-busy", String(isBusy));
  runSimulationButton.textContent = isBusy ? "建立任務中…" : "讀取／執行模擬";
}

function renderJobStatus(job, modeCopy) {
  if (["queued", "running"].includes(job.status)) {
    runSimulationButton.disabled = true;
    runSimulationButton.setAttribute("aria-busy", "true");
    runSimulationButton.textContent = job.status === "queued" ? "排隊中…" : "模擬中…";
  }
  if (job.status === "queued") {
    setStrategyState(
      "loading",
      `${modeCopy.name}已加入排程`,
      "後端會依序執行；你可以切換其他模式，這項任務不會被取消。",
      modeCopy.kicker
    );
    return;
  }
  if (job.status === "running") {
    setStrategyState(
      "loading",
      `正在執行${modeCopy.name}`,
      "模擬正在後端持續運算；離開或重新整理頁面後仍會完成並保留結果。",
      modeCopy.kicker
    );
  }
}

async function runSelectedSimulation() {
  if (!savedStrategyRequest) return;
  const runMode = simulationModeSelect.value;
  const modeCopy = SIMULATION_MODE_COPY[runMode];
  const token = ++activeSimulationToken;
  let succeeded = false;
  setSimulationControlsBusy(true);
  setStrategyState(
    "loading",
    `正在執行${modeCopy.name}`,
    "後端正在比較不同開價的出租機率、空屋時間與年化收益。",
    modeCopy.kicker
  );
  try {
    let controlsReleased = false;
    const completed = await requestLiveStrategy(
      savedStrategyRequest,
      runMode,
      token,
      job => {
        if (token !== activeSimulationToken) return;
        if (!controlsReleased) {
          setSimulationControlsBusy(false);
          controlsReleased = true;
        }
        renderJobStatus(job, modeCopy);
      }
    );
    if (!completed || token !== activeSimulationToken) return;
    completedModeResults.set(runMode, completed.caseData);
    setStrategyState("success", "模擬完成", "");
    renderCase(completed.caseData);
    succeeded = true;
    window.RentInsightUI?.flash(document.querySelector(".strategy-summary"));
    document.getElementById("simulation-mode-note").textContent = completed.job.cached
      ? `${modeCopy.note} 已直接讀取後端快取結果。`
      : `${modeCopy.note} 本次結果已保留於後端快取。`;
  } catch (error) {
    if (token !== activeSimulationToken) return;
    console.warn("Hazard 即時模擬失敗。", error);
    setStrategyState(
      "error",
      "這筆物件暫時無法完成策略模擬",
      error.message || "出租策略服務目前無法使用，請稍後再試。"
    );
  } finally {
    if (token === activeSimulationToken) {
      setSimulationControlsBusy(false);
      if (succeeded) window.RentInsightUI?.complete(runSimulationButton, "模擬完成", "讀取／執行模擬");
    }
  }
}

async function initializeStrategyPage() {
  savedStrategyRequest = readSavedStrategyRequest();
  updateSimulationModeNote();
  if (!savedStrategyRequest) {
    setSimulationControlsBusy(false);
    setStrategyState(
      "empty",
      "尚未有可模擬的物件",
      "請先回到物件租金預測完成一次預測，再開啟出租策略。"
    );
    return;
  }
  await runSelectedSimulation();
}

simulationModeSelect.addEventListener("change", () => {
  activeSimulationToken += 1;
  setSimulationControlsBusy(false);
  const hasPageResult = completedModeResults.has(simulationModeSelect.value);
  updateSimulationModeNote();
  if (savedStrategyRequest && !hasPageResult) runSelectedSimulation();
});
runSimulationButton.addEventListener("click", runSelectedSimulation);

// A new prediction or a cleared request in the other tab invalidates this case.
window.addEventListener("storage", event => {
  if (event.key !== STRATEGY_REQUEST_STORAGE_KEY && event.key !== null) return;
  activeSimulationToken += 1;
  completedModeResults.clear();
  activeCase = null;
  initializeStrategyPage();
});

let resizeTimer;
window.addEventListener("resize", () => {
  clearTimeout(resizeTimer);
  resizeTimer = setTimeout(() => activeCase && renderCharts(activeCase), 120);
});

RentVisuals.setupReveal(".strategy-summary article, .strategy-metric-details, .decision-card, .strategy-chart-card", ".strategy-summary");
initializeStrategyPage();
