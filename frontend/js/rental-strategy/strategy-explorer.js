// 只檢視後端已完成的 policy_curve，不發送預測或模擬請求。
(() => {
  const panel = document.getElementById("strategy-explorer");
  const slider = document.getElementById("strategy-multiplier");
  const reset = document.getElementById("strategy-explorer-reset");
  const painters = new Map();
  let rows = [];
  let preferredP = null;
  let selectedIndex = 0;
  const finite = value => value !== null && value !== undefined && value !== "" && Number.isFinite(Number(value));
  const money = value => finite(value) ? `${Math.round(Number(value)).toLocaleString("zh-TW")} 元` : "—";
  const percent = value => finite(value) ? `${(Number(value) * 100).toFixed(1)}%` : "—";
  const days = value => finite(value) ? `${Math.round(Number(value))} 天` : "—";
  const multiplier = value => `${Number(value).toLocaleString("zh-TW", { minimumFractionDigits: 2, maximumFractionDigits: 4 })} 倍`;
  const text = (id, value) => { document.getElementById(id).textContent = value; };

  function show(index, announce = false) {
    if (!rows.length) return;
    selectedIndex = Math.max(0, Math.min(rows.length - 1, Math.round(Number(index) || 0)));
    const row = rows[selectedIndex];
    slider.value = String(selectedIndex);
    const rent = money(row.asking_rent_display);
    text("strategy-multiplier-value", multiplier(row.p));
    text("explorer-asking-rent", rent);
    text("explorer-success", percent(row.probability_confirmed));
    text("explorer-vacancy", days(row.median_vacancy_days));
    text("explorer-revenue", money(row.annualized_revenue));
    slider.setAttribute("aria-valuetext", `${multiplier(row.p)}，開價 ${rent}`);
    painters.forEach(paint => paint(row));
    if (announce) text("strategy-explorer-announcement", `${multiplier(row.p)}，開價 ${rent}，出租成功率 ${percent(row.probability_confirmed)}`);
  }

  function selectP(p, announce = false) {
    if (!rows.length || !finite(p)) return;
    let nearest = 0;
    rows.forEach((row, index) => {
      if (Math.abs(Number(row.p) - Number(p)) < Math.abs(Number(rows[nearest].p) - Number(p))) nearest = index;
    });
    show(nearest, announce);
  }

  function setData(data) {
    painters.clear();
    rows = (data.policy_curve || []).filter(row => finite(row.p)).slice().sort((a, b) => Number(a.p) - Number(b.p));
    panel.hidden = rows.length < 2;
    slider.disabled = rows.length < 2;
    reset.disabled = rows.length < 2;
    if (panel.hidden) return;
    preferredP = data.preferred_plateau_candidate.p;
    slider.max = String(rows.length - 1);
    const horizon = data.model.failure_cutoff_days;
    text("explorer-probability-label", `${horizon}天內出租成功率`);
    text("explorer-vacancy-label", "空屋日數中位數");
    text("strategy-explorer-min", multiplier(rows[0].p));
    text("strategy-explorer-max", multiplier(rows.at(-1).p));
    selectP(preferredP);
  }

  function bindChart(svg, chartRows, series, geometry) {
    const node = (name, attributes) => {
      const element = document.createElementNS("http://www.w3.org/2000/svg", name);
      Object.entries(attributes).forEach(([key, value]) => element.setAttribute(key, value));
      return element;
    };
    const layer = node("g", { class: "strategy-selection-layer", "aria-hidden": "true" });
    const guide = node("line", { class: "insight-selection-guide", y1: geometry.top, y2: geometry.bottom });
    const dots = series.map(() => node("circle", { class: "insight-selection-point", r: 5 }));
    layer.append(guide, ...dots);
    svg.append(layer);
    const paint = selected => {
      const row = chartRows.reduce((best, item) => Math.abs(Number(item.p) - Number(selected.p)) < Math.abs(Number(best.p) - Number(selected.p)) ? item : best, chartRows[0]);
      const position = geometry.x(Number(row.p));
      guide.setAttribute("x1", position);
      guide.setAttribute("x2", position);
      dots.forEach((dot, index) => {
        const value = row[series[index].key];
        dot.style.display = finite(value) ? "" : "none";
        if (!finite(value)) return;
        dot.setAttribute("cx", position);
        dot.setAttribute("cy", geometry.y(series[index].transform(Number(value))));
      });
    };
    painters.set(svg.id, paint);
    if (rows.length) paint(rows[selectedIndex]);
  }

  slider.addEventListener("input", () => show(slider.value));
  slider.addEventListener("change", () => show(slider.value, true));
  reset.addEventListener("click", () => {
    selectP(preferredP, true);
    window.RentInsightUI?.flash(panel);
  });
  window.RentStrategyExplorer = Object.freeze({ setData, bindChart, selectP });
})();
