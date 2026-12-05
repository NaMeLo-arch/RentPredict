const CITY_DISPLAY_ORDER = [
  "臺北市", "新北市", "桃園市", "臺中市", "臺南市", "高雄市",
  "宜蘭縣", "新竹縣", "苗栗縣", "彰化縣", "南投縣", "雲林縣",
  "嘉義縣", "屏東縣", "臺東縣", "花蓮縣", "澎湖縣",
  "基隆市", "新竹市", "嘉義市", "金門縣", "連江縣"
];
const cityDisplayRank = new Map(CITY_DISPLAY_ORDER.map((name, index) => [name, index]));

const citySelect = document.getElementById("city-select");
const horizonSelect = document.getElementById("horizon-select");
const svg = document.getElementById("trend-chart");
const { svgNode } = window.RentVisuals;
const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
let exportedDataPromise;
let latestRequestId = 0;
const finite = value => value !== null && value !== undefined && Number.isFinite(value);
const number = (value, digits = 2) => finite(value) ? value.toFixed(digits) : "—";
const pct = value => finite(value) ? `${value >= 0 ? "+" : ""}${value.toFixed(2)}%` : "無法估計";
const text = (id, value) => { document.getElementById(id).textContent = value; };
const escapeHtml = value => String(value).replace(/[&<>"']/g, char => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[char]));
const formatMonth = month => month.replace("-", ".");
const monthSerial = month => { const [year, value] = month.split("-").map(Number); return year * 12 + value - 1; };

async function loadExportedData() {
  if (!exportedDataPromise) {
    exportedDataPromise = fetch("data/market-trends/market_trends.json?v=20261116").then(async response => {
      if (!response.ok) throw new Error(`趨勢資料回應 ${response.status}`);
      const data = await response.json();
      if (data.schema !== "rental-hpi-page.v1" || data.fit_version !== "E2-B1" || !data.regions?.length) {
        throw new Error("趨勢資料版本不相容");
      }
      return data;
    }).catch(error => { exportedDataPromise = null; throw error; });
  }
  return exportedDataPromise;
}

// Keep calendar positions and restart the SVG path after every missing month.
function gapLine(points, x, y, key) {
  let connected = false;
  return points.map((point, index) => {
    if (!finite(point[key])) { connected = false; return ""; }
    const command = connected ? "L" : "M";
    connected = true;
    return `${command}${x(index).toFixed(2)},${y(point[key]).toFixed(2)}`;
  }).join(" ");
}

function renderSparkline(history) {
  const spark = document.getElementById("latest-sparkline");
  const points = history.slice(-24);
  const values = points.map(item => item.index).filter(finite);
  const low = Math.min(...values), high = Math.max(...values);
  const x = index => index / Math.max(1, points.length - 1) * 160;
  const y = value => 8 + (high - value) / Math.max(high - low, .01) * 44;
  spark.setAttribute("viewBox", "0 0 160 60");
  spark.replaceChildren(svgNode("path", { class: "spark-line", d: gapLine(points, x, y, "index"), "vector-effect": "non-scaling-stroke" }));
}

function renderRangeMarker(endpoint) {
  const span = endpoint.mc_p975_growth_pct - endpoint.mc_p025_growth_pct;
  const position = value => `${Math.min(100, Math.max(0, (value - endpoint.mc_p025_growth_pct) / (span || 1) * 100))}%`;
  const range = document.getElementById("kpi-range");
  range.style.setProperty("--mean", position(endpoint.expected_growth_pct));
  range.style.setProperty("--latest", position(0));
  range.querySelector(".kpi-range-latest").hidden = endpoint.mc_p025_growth_pct > 0 || endpoint.mc_p975_growth_pct < 0;
}

function renderTicker(regions) {
  const track = document.getElementById("ticker-track");
  const items = [...regions]
    .sort((first, second) =>
      (cityDisplayRank.get(first.region.name) ?? Number.MAX_SAFE_INTEGER)
      - (cityDisplayRank.get(second.region.name) ?? Number.MAX_SAFE_INTEGER)
    )
    .map(region => {
      const history = region.history || [];
      const latest = history.findLast(item => finite(item.index));
      if (!latest) return null;
      const target = monthSerial(latest.month) - 12;
      const yearAgo = [...history].reverse().find(item => monthSerial(item.month) === target && finite(item.index));
      const change = yearAgo ? (latest.index / yearAgo.index - 1) * 100 : null;
      const direction = change === null || Math.abs(change) < .005 ? "flat" : change > 0 ? "up" : "down";
      const arrow = direction === "up" ? "▲" : direction === "down" ? "▼" : "■";
      const changeText = change === null ? "—" : `${arrow} ${Math.abs(change).toFixed(2)}%`;
      return `<button type="button" class="ticker-item" data-city-code="${Number(region.region.code)}"><span>${region.region.name}</span><strong>${Number(latest.index).toFixed(2)}</strong><em class="${direction}">${changeText}</em></button>`;
    })
    .filter(Boolean);
  if (!items.length) {
    track.closest(".ticker").hidden = true;
    return;
  }
  const group = items.join("");
  track.innerHTML = `<div class="ticker-group">${group}</div><div class="ticker-group" aria-hidden="true" inert>${group}</div>`;
  track.style.setProperty("--ticker-duration", `${Math.max(30, items.length * 4)}s`);
  updateTickerActive(citySelect.value);
}

function updateTickerActive(cityCode) {
  document.querySelectorAll(".ticker-item").forEach(item => {
    item.classList.toggle("is-active", item.dataset.cityCode === String(cityCode));
  });
}

function horizonNote(row) {
  return [row.beyond_original_export ? "長期外推" : "原匯出期距", row.beyond_provisional_horizon ? "超過短期支持・敏感度情境" : ""].filter(Boolean).join("；");
}

function setSummary(data) {
  const latest = data.history.findLast(item => finite(item.index));
  const endpoint = data.forecast.at(-1);
  const meta = data.metadata;
  RentVisuals.animateValue(document.getElementById("latest-index"), latest.index, value => number(value));
  RentVisuals.animateValue(document.getElementById("forecast-index"), endpoint.expected_growth_pct, pct);
  RentVisuals.animateValue(document.getElementById("sample-count"), latest.n, value => Math.round(value).toLocaleString("zh-TW"), 0);
  text("latest-month", `正式資料截止 ${formatMonth(latest.month)}・2022-12＝100`);
  text("forecast-label", `${data.forecast.length} 個月累計期望成長`);
  text("forecast-change", `至 ${formatMonth(endpoint.month)}・${horizonNote(endpoint)}`);
  document.getElementById("forecast-change").className = endpoint.expected_growth_pct >= 0 ? "positive" : "negative";
  text("forecast-range", `${pct(endpoint.mc_p025_growth_pct)} – ${pct(endpoint.mc_p975_growth_pct)}`);
  text("chart-location", `${data.region.name} · ${meta.primary_model}`);
  text("parameter-city", data.region.name);
  const target = meta.scenario_target === "Latent_Market" ? "潛在市場" : "觀測 HPI 代理（含殘差）";
  const anchors = { observed_hpi_origin: "觀測 HPI 起點", fitted_trend_origin: "趨勢自身起點", per_path_latent_origin: "各路徑潛在起點" };
  const metadata = [
    ["主模型", meta.primary_model], ["模型狀態（研究登錄）", meta.primary_status],
    ["模型估計期間", `${meta.fit_start} – ${meta.fit_end}`],
    ["有效指數月份", `${data.history.filter(item => finite(item.index)).length}／${data.history.length} 個月`],
    ["情境目標", target], ["成長分母", anchors[meta.simulation_anchor] || meta.simulation_anchor],
    ["適用範圍", meta.applicable_horizon],
    ["短期支持上限", meta.provisional_horizon_months === null ? "原資料未指定固定期限" : `${meta.provisional_horizon_months} 個月`],
    ["市場風險已校準", meta.market_risk_calibrated ? "是" : "否"], ["已整合參數估計誤差", meta.parameter_uncertainty_included ? "是" : "否"], ["每城模擬路徑", "20,000 條"]
  ];
  document.getElementById("model-metadata").innerHTML = metadata.map(([key, value]) => `<tr><th scope="row">${key}</th><td>${escapeHtml(value)}</td></tr>`).join("");
  text("forecast-row-count", `${data.forecast.length} 個月・成長單位 %`);
  document.getElementById("forecast-table-body").innerHTML = data.forecast.map(row => `<tr data-month="${row.month}"><th scope="row">${formatMonth(row.month)}${row.beyond_original_export ? "＊" : ""}</th><td>${number(row.expected_growth_pct)}</td><td>${number(row.mc_mean_growth_pct)}</td><td>${number(row.mc_p025_growth_pct)}</td><td>${number(row.mc_p975_growth_pct)}</td></tr>`).join("");
  document.getElementById("annual-table-body").innerHTML = data.annual.map(row => `<tr><th scope="row">${row.horizon_months / 12} 年／${formatMonth(row.month)}</th><td>${pct(row.expected_growth_pct)}</td><td>${pct(row.mc_p50_growth_pct)}</td><td>${pct(row.mc_p025_growth_pct)} – ${pct(row.mc_p975_growth_pct)}</td><td>${horizonNote(row)}</td></tr>`).join("");
  text("method-message", `E2-B1 正式資料；19 城，金門與澎湖未編列動態模型。模擬固定以 2023-12 起算，未使用 2024／2026 觀測重估。${meta.applicable_horizon}。`);
  text("data-status", "E2-B1 正式匯出資料已載入");
  text("model-applicability", `${meta.applicable_horizon}。情境目標：${target}；成長以${anchors[meta.simulation_anchor] || meta.simulation_anchor}為分母。圖中指數已重定基於最後一期正式 HPI，供接續比較。`);
  renderSparkline(data.history);
  renderRangeMarker(endpoint);
}

function confidence(row) {
  return finite(row.hc3_ci_lower_pct) && finite(row.hc3_ci_upper_pct)
    ? `${pct(row.hc3_ci_lower_pct)} – ${pct(row.hc3_ci_upper_pct)}` : "無可用區間";
}

function renderOlsInterpretation(data) {
  text("ols-city", `${data.region.name}・E2-B1`);
  const groups = [
    ["空間與家具", ["坪數", "家具數量"]],
    ["物件類型", ["type_1", "type_2", "type_3"]],
    ["建築與管理", ["build_1", "build_2", "management_T", "management_-"]],
    ["所在樓層", ["floor_地下樓層", "floor_樓層0（可能整棟）", "floor_2-5樓", "floor_6-10樓", "floor_11樓以上"]]
  ];
  const max = Math.max(1, ...data.coefficients.map(row => Math.abs(row.effect_pct ?? 0)));
  document.getElementById("ols-effects").innerHTML = groups.map(([name, terms]) => {
    const rows = terms.map(term => data.coefficients.find(row => row.term === term)).filter(Boolean);
    return `<article class="ols-effect-group"><div class="ols-group-title"><span>${name}</span><small>HC3 95% CI</small></div>` + rows.map(row => {
      const valid = finite(row.effect_pct);
      const includesZero = finite(row.hc3_ci_lower_pct) && finite(row.hc3_ci_upper_pct) && row.hc3_ci_lower_pct <= 0 && row.hc3_ci_upper_pct >= 0;
      return `<div class="ols-effect-row${row.effect_pct < 0 ? " is-negative" : ""}${!valid ? " unavailable" : ""}" style="--bar:${valid ? Math.abs(row.effect_pct) / max : 0}"><span>${escapeHtml(row.feature)}</span><strong class="${row.effect_pct >= 0 ? "positive" : "negative"}">${pct(row.effect_pct)}</strong><small>${escapeHtml(row.reference)}<br>CI ${confidence(row)}${includesZero ? "（含 0）" : ""}</small><i class="ols-bar" aria-hidden="true"><b></b></i></div>`;
    }).join("") + "</article>";
  }).join("");
  renderFloorEffects(data);
  renderHoldout(data);
}

function renderFloorEffects(data = window.currentTrendResult) {
  if (!data) return;
  const rows = data.floor_effects.filter(row => row.model === document.getElementById("floor-model").value && row.building === document.getElementById("floor-building").value);
  const support = { Supported: "有支持", Sparse: "樣本支持偏少", Unidentified_or_No_Pair: "無法估計／無配對" };
  document.getElementById("floor-table-body").innerHTML = rows.map(row => `<tr><th scope="row">${escapeHtml(row.floor)}</th><td>${pct(row.effect_pct)}</td><td>${confidence(row)}</td><td>${row.n.toLocaleString("zh-TW")}／${row.reference_n.toLocaleString("zh-TW")}</td><td>${support[row.support] || escapeHtml(row.support)}</td></tr>`).join("");
}

function renderHoldout(data = window.currentTrendResult) {
  if (!data) return;
  const scenario = document.getElementById("holdout-scenario").value;
  document.getElementById("holdout-table-body").innerHTML = data.holdout.filter(row => row.scenario === scenario).map(row => `<tr><th scope="row">${formatMonth(row.month)}</th><td>${number(row.hpi)}</td><td>${row.n.toLocaleString("zh-TW")}</td><td>${finite(row.furniture_unknown_rate) ? (row.furniture_unknown_rate * 100).toFixed(2) + "%" : "—"}</td><td>${row.role === "Exploratory" ? "單月探索觀測" : "2024 Q1 補充觀測"}</td></tr>`).join("");
}

function niceAxisStep(span) {
  const raw = Math.max(span, .01) / 5;
  const magnitude = 10 ** Math.floor(Math.log10(raw));
  const normalized = raw / magnitude;
  return (normalized <= 1 ? 1 : normalized <= 2 ? 2 : normalized <= 2.5 ? 2.5 : normalized <= 5 ? 5 : 10) * magnitude;
}

function drawChart(data, { animate = false } = {}) {
  RentVisuals.cancelPlotReveal(svg);
  const wrap = document.getElementById("chart-wrap");
  const tooltip = document.getElementById("chart-tooltip");
  tooltip.hidden = true;
  const width = Math.max(300, wrap.clientWidth || 960);
  const height = width < 600 ? 380 : 460;
  const margin = { left: 52, right: 20, top: 46, bottom: 40 };
  const plotWidth = width - margin.left - margin.right;
  const bottom = height - margin.bottom;
  const plotHeight = bottom - margin.top;
  const origin = data.history.findLast(row => finite(row.index));
  const startMonth = monthSerial(data.history[0].month);
  const endMonth = monthSerial(data.forecast.at(-1).month);
  const x = month => margin.left + (monthSerial(month) - startMonth) / (endMonth - startMonth) * plotWidth;
  const cutoff = x(origin.month);
  const values = [...data.history.map(row => row.index).filter(finite), ...data.forecast.flatMap(row => [row.expected_index, row.mc_mean_index, row.mc_p025_index, row.mc_p975_index])];
  const low = Math.min(...values), high = Math.max(...values);
  const padding = Math.max(.5, (high - low) * .06);
  const step = niceAxisStep(high - low + padding * 2);
  const digits = [0, 1, 2].find(value => Math.abs(step * 10 ** value - Math.round(step * 10 ** value)) < 1e-6) ?? 2;
  const min = Math.floor((low - padding) / step) * step;
  const max = Math.ceil((high + padding) / step) * step;
  const y = value => margin.top + (max - value) / (max - min) * plotHeight;
  svg.replaceChildren();
  svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
  svg.style.height = `${height}px`;
  svg.setAttribute("aria-label", `${data.region.name}歷史租金指數與模擬接續情境`);
  svg.append(svgNode("desc", { id: "chart-svg-desc" }, "歷史與模擬共用月份及指數座標，基期為 2022-12＝100。模擬成長以 2023-12 的正式歷史指數重定基後接續，屬視覺比較情境，並非所有模型原生的絕對 HPI 預測。缺月斷線；色帶為各月模擬分位區間，未校準市場風險。可用月份滑桿或數值表檢視。"));
  const defs = svgNode("defs");
  const revealClip = svgNode("clipPath", { id: "reveal-clip" });
  const revealRect = svgNode("rect", { x: 0, y: 0, width, height });
  revealClip.append(revealRect);
  defs.append(revealClip);
  svg.append(defs);
  svg.append(svgNode("rect", { class: "forecast-zone", x: cutoff, y: margin.top, width: width - margin.right - cutoff, height: plotHeight }));
  svg.append(svgNode("text", { class: "zone-label", x: margin.left, y: 20 }, "租金指數 · 2022-12＝100"));
  const roomOnRight = width - margin.right - cutoff > 150;
  svg.append(svgNode("text", { class: "zone-label", x: cutoff + (roomOnRight ? 8 : -8), y: margin.top - 10, "text-anchor": roomOnRight ? "start" : "end" }, `${formatMonth(origin.month)}・模擬起點`));
  for (let tick = 0; tick <= Math.round((max - min) / step); tick++) {
    const value = min + step * tick;
    svg.append(svgNode("line", { class: "grid-line", x1: margin.left, x2: width - margin.right, y1: y(value), y2: y(value) }));
    svg.append(svgNode("text", { class: "axis-label", x: margin.left - 8, y: y(value) + 4, "text-anchor": "end" }, number(value, digits)));
  }
  if (min <= 100 && max >= 100) svg.append(svgNode("line", { class: "base-line", x1: margin.left, x2: width - margin.right, y1: y(100), y2: y(100) }));
  svg.append(svgNode("line", { class: "cutoff-line", x1: cutoff, x2: cutoff, y1: margin.top, y2: bottom }));
  const allMonths = [...data.history, ...data.forecast];
  const ticks = Math.max(2, Math.min(7, Math.floor(plotWidth / 110)));
  for (let tick = 0; tick <= ticks; tick++) {
    const item = allMonths[Math.round((allMonths.length - 1) * tick / ticks)];
    svg.append(svgNode("text", { class: "axis-label", x: x(item.month), y: bottom + 24, "text-anchor": tick === 0 ? "start" : tick === ticks ? "end" : "middle" }, formatMonth(item.month)));
  }
  const plot = svgNode("g", { "clip-path": "url(#reveal-clip)" });
  const forecast = [{ month: origin.month, expected_index: origin.index, mc_mean_index: origin.index, mc_p025_index: origin.index, mc_p975_index: origin.index }, ...data.forecast];
  const fx = index => x(forecast[index].month);
  const upper = forecast.map(row => `${x(row.month)},${y(row.mc_p975_index)}`).join(" L");
  const lower = forecast.map(row => `${x(row.month)},${y(row.mc_p025_index)}`).reverse().join(" L");
  plot.append(svgNode("path", { class: "band-path", d: `M${upper} L${lower} Z` }));
  plot.append(svgNode("path", { class: "history-path", d: gapLine(data.history, index => x(data.history[index].month), y, "index") }));
  for (const [key, className] of [["mc_p025_index", "bound-path"], ["mc_p975_index", "bound-path"], ["mc_mean_index", "simulation-mean-path"], ["expected_index", "forecast-path"]]) {
    plot.append(svgNode("path", { class: className, d: gapLine(forecast, fx, y, key) }));
  }
  // Keep the same open-circle treatment on both sides of the historical boundary.
  data.history.forEach(row => {
    if (finite(row.index)) plot.append(svgNode("circle", { class: "endpoint-dot", cx: x(row.month), cy: y(row.index), r: 2 }));
  });
  data.forecast.forEach(row => plot.append(svgNode("circle", { class: "forecast-dot", cx: x(row.month), cy: y(row.expected_index), r: 2 })));
  svg.append(plot);
  const points = [
    ...data.history.map(row => ({ ...row, forecast: false })),
    ...data.forecast.map(row => ({ ...row, forecast: true }))
  ].map(row => ({ ...row, x: x(row.month), y: row.forecast ? y(row.expected_index) : finite(row.index) ? y(row.index) : (margin.top + bottom) / 2 }));
  const selectionLayer = svgNode("g", { class: "trend-selection-layer", "aria-hidden": "true" });
  const selectionGuide = svgNode("line", { class: "insight-selection-guide", y1: margin.top, y2: bottom });
  const selectionInterval = svgNode("line", { class: "insight-selection-interval" });
  const selectionDot = svgNode("circle", { class: "insight-selection-point", r: 5 });
  selectionLayer.append(selectionGuide, selectionInterval, selectionDot);
  svg.append(selectionLayer);
  const hoverLayer = svgNode("g", { class: "hover-layer", "aria-hidden": "true" });
  const hoverDot = svgNode("circle", { class: "hover-dot", r: 5 });
  hoverLayer.append(hoverDot);
  svg.append(hoverLayer);
  const hideTooltip = () => {
    tooltip.hidden = true;
    hoverLayer.classList.remove("is-active");
  };
  window.RentTrendExplorer?.bindChart(selection => {
    RentVisuals.cancelPlotReveal(svg);
    const point = points[selection.index];
    if (!point) return;
    selectionGuide.setAttribute("x1", point.x);
    selectionGuide.setAttribute("x2", point.x);
    selectionDot.setAttribute("cx", point.x);
    selectionDot.setAttribute("cy", point.y);
    selectionDot.style.display = !point.forecast && !finite(point.index) ? "none" : "";
    selectionInterval.style.display = point.forecast ? "" : "none";
    if (point.forecast) {
      for (const [key, value] of Object.entries({ x1: point.x, x2: point.x, y1: y(point.mc_p025_index), y2: y(point.mc_p975_index) })) selectionInterval.setAttribute(key, value);
    }
    revealRect.setAttribute("width", selection.reveal ? Math.min(width, point.x + 4) : width);
    hideTooltip();
  });
  const capture = svgNode("rect", { class: "hover-capture", x: margin.left, y: margin.top, width: plotWidth, height: plotHeight });
  svg.append(capture);
  const show = event => {
    const matrix = svg.getScreenCTM();
    if (!matrix) return;
    const pointer = new DOMPoint(event.clientX, event.clientY).matrixTransform(matrix.inverse());
    const selection = window.RentTrendExplorer?.getSelection();
    const available = selection?.reveal ? points.slice(0, selection.index + 1) : points;
    const point = available.reduce((best, item) => Math.abs(item.x - pointer.x) < Math.abs(best.x - pointer.x) ? item : best);
    hoverDot.setAttribute("cx", point.x);
    hoverDot.setAttribute("cy", point.y);
    hoverLayer.classList.toggle("is-active", finite(point.forecast ? point.expected_index : point.index));
    const rows = point.forecast
      ? [["期望情境指數", number(point.expected_index)], ["模擬平均指數", number(point.mc_mean_index)], ["模擬中位數指數", number(point.mc_p50_index)], ["P2.5–P97.5 指數", `${number(point.mc_p025_index)} – ${number(point.mc_p975_index)}`], ["累計成長", pct(point.expected_growth_pct)]]
      : [["歷史 HPI", finite(point.index) ? number(point.index) : "缺月・無指數"], ["當月樣本", point.n.toLocaleString("zh-TW")]];
    tooltip.innerHTML = `<b>${formatMonth(point.month)}・${point.forecast ? "接續情境" : "正式歷史"}</b>` + rows.map(([label, value]) => `<div><span>${label}</span><strong>${value}</strong></div>`).join("");
    tooltip.hidden = false;
    const bounds = wrap.getBoundingClientRect();
    const anchor = new DOMPoint(point.x, point.y).matrixTransform(matrix);
    const tooltipWidth = tooltip.offsetWidth, tooltipHeight = tooltip.offsetHeight;
    const tooltipX = Math.max(0, Math.min(bounds.width - tooltipWidth, anchor.x - bounds.left - tooltipWidth / 2));
    let highest = anchor.y - bounds.top, lowest = highest;
    // Clear the nearby curve too, so a rising segment cannot run behind the card.
    available.forEach(item => {
      if (!finite(item.forecast ? item.expected_index : item.index)) return;
      const position = new DOMPoint(item.x, item.y).matrixTransform(matrix);
      const localX = position.x - bounds.left;
      if (localX < tooltipX - 18 || localX > tooltipX + tooltipWidth + 18) return;
      highest = Math.min(highest, position.y - bounds.top);
      lowest = Math.max(lowest, position.y - bounds.top);
    });
    const above = highest - tooltipHeight - 18;
    const minTop = wrap.closest(".chart-card").getBoundingClientRect().top - bounds.top + 8;
    const tooltipY = above >= minTop ? above : Math.max(0, Math.min(bounds.height - tooltipHeight, lowest + 18));
    tooltip.style.transform = `translate(${tooltipX}px,${tooltipY}px)`;
  };
  capture.addEventListener("pointermove", show);
  capture.addEventListener("pointerdown", show);
  capture.addEventListener("pointerleave", hideTooltip);
  if (animate && !motion.matches) RentVisuals.revealPlot(svg, revealRect, 1200);
}

async function updateTrend() {
  window.RentTrendExplorer?.setBusy(true);
  const requestId = ++latestRequestId;
  const feedback = document.getElementById("trend-query-feedback");
  feedback.textContent = "正在更新縣市與模擬期間…";
  feedback.dataset.state = "loading";
  document.querySelector(".controls").setAttribute("aria-busy", "true");
  try {
    const exported = await loadExportedData();
    if (requestId !== latestRequestId) return;
    const city = exported.regions.find(item => item.region.code === Number(citySelect.value));
    if (!city) throw new Error("找不到該縣市的正式資料");
    const origin = city.history.findLast(row => finite(row.index));
    if (!origin || origin.month !== city.metadata.origin_month) throw new Error("缺少模擬起點的正式歷史指數");
    // Rebase the supplied growth summaries for continuity; native model anchors remain unchanged.
    const toIndex = growth => origin.index * (1 + growth / 100);
    const result = {
      ...city,
      forecast: city.forecast.slice(0, Number(horizonSelect.value)).map(row => ({
        ...row,
        expected_index: toIndex(row.expected_growth_pct),
        mc_mean_index: toIndex(row.mc_mean_growth_pct),
        mc_p50_index: toIndex(row.mc_p50_growth_pct),
        mc_p025_index: toIndex(row.mc_p025_growth_pct),
        mc_p975_index: toIndex(row.mc_p975_growth_pct)
      })),
      annual: city.forecast.filter(row => row.horizon_months % 12 === 0)
    };
    window.currentTrendResult = result;
    setSummary(result);
    renderOlsInterpretation(result);
    window.RentTrendExplorer?.setData(result);
    drawChart(result, { animate: true });
    updateTickerActive(citySelect.value);
    feedback.textContent = `✓ ${result.region.name}・E2-B1 已更新`;
    feedback.dataset.state = "success";
    window.RentInsightUI?.flash(document.querySelector(".controls"));
    window.RentInsightUI?.flash(document.querySelector(".summary-grid"));
  } catch (error) {
    if (requestId !== latestRequestId) return;
    feedback.textContent = "資料載入失敗，請重新選擇縣市或重新整理。";
    feedback.dataset.state = "error";
    text("data-status", "資料載入失敗");
    text("method-message", `${error.message}。請用 Live Server 開啟，並確認 data/market-trends/market_trends.json 存在。`);
    window.RentTrendExplorer?.setBusy(true);
  } finally {
    if (requestId === latestRequestId) document.querySelector(".controls").setAttribute("aria-busy", "false");
  }
}

citySelect.addEventListener("change", updateTrend);
horizonSelect.addEventListener("change", updateTrend);
for (const id of ["floor-model", "floor-building"]) document.getElementById(id).addEventListener("change", () => renderFloorEffects());
document.getElementById("holdout-scenario").addEventListener("change", () => renderHoldout());
document.getElementById("ticker-track").addEventListener("click", event => {
  const item = event.target.closest(".ticker-item");
  if (!item || citySelect.value === item.dataset.cityCode) return;
  citySelect.value = item.dataset.cityCode;
  updateTrend();
});
let resizeTimer;
window.addEventListener("resize", () => {
  clearTimeout(resizeTimer);
  resizeTimer = setTimeout(() => window.currentTrendResult && drawChart(window.currentTrendResult), 120);
});

async function initializeMarketPage() {
  const exported = await loadExportedData();
  const cities = exported.regions.map(item => item.region).sort((a, b) => (cityDisplayRank.get(a.name) ?? 99) - (cityDisplayRank.get(b.name) ?? 99));
  const requestedCode = Number.parseInt(new URLSearchParams(location.search).get("city_code"), 10);
  const defaultCode = cities.some(city => city.code === requestedCode) ? requestedCode : 17;
  citySelect.replaceChildren(...cities.map(city => new Option(city.name, city.code, false, city.code === defaultCode)));
  renderTicker(exported.regions);
  await updateTrend();
}

RentVisuals.setupReveal(".summary-grid article, .chart-card, .ols-card, .output-card", ".summary-grid");
initializeMarketPage().catch(error => {
  text("trend-query-feedback", "找不到可用的租金趨勢資料。");
  document.getElementById("trend-query-feedback").dataset.state = "error";
  text("data-status", "資料載入失敗");
  text("method-message", error.message);
});
