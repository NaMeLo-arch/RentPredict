// 月份檢視與播放只讀取交接結果，不重抽隨機路徑。
(() => {
  const panel = document.getElementById("trend-explorer");
  const slider = document.getElementById("trend-month");
  const playButton = document.getElementById("trend-play");
  const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
  let points = [];
  let historyEnd = 0;
  let selected = 0;
  let timer = null;
  let reveal = false;
  let busy = true;
  let paint = null;
  const text = (id, value) => { document.getElementById(id).textContent = value; };
  const number = value => value !== null && value !== undefined && Number.isFinite(Number(value)) ? Number(value).toFixed(2) : "—";
  const month = value => value.replace("-", ".");
  const getSelection = () => ({ index: selected, reveal, playing: timer !== null });

  function updatePlayButton() {
    playButton.disabled = busy || points.length - 1 <= historyEnd;
    playButton.setAttribute("aria-pressed", String(timer !== null));
    playButton.textContent = timer !== null ? "暫停播放" : selected === points.length - 1 ? "重播模擬" : "播放模擬";
  }

  function stop(announce = false) {
    if (timer !== null) clearInterval(timer);
    timer = null;
    updatePlayButton();
    if (announce && points[selected]) text("trend-explorer-announcement", `已停在 ${month(points[selected].month)}`);
  }

  function show(index, { announce = false, revealFuture = false } = {}) {
    if (!points.length) return;
    selected = Math.max(0, Math.min(points.length - 1, Math.round(Number(index) || 0)));
    reveal = revealFuture;
    const item = points[selected];
    const label = `${month(item.month)} · ${item.forecast ? "模擬" : "歷史"}`;
    slider.value = String(selected);
    slider.setAttribute("aria-valuetext", label);
    text("trend-month-value", label);
    text("trend-selected-type", item.forecast ? "重定基接續情境" : item.index === null ? "歷史缺月（無指數）" : "正式歷史 HPI");
    text("trend-selected-index-label", item.forecast ? "期望情境指數" : "歷史指數");
    text("trend-selected-index", number(item.forecast ? item.expected_index : item.index));
    text("trend-selected-mean", item.forecast ? number(item.mc_mean_index) : "不適用");
    text("trend-selected-range", item.forecast ? `${number(item.mc_p025_index)} – ${number(item.mc_p975_index)}` : "不適用");
    document.querySelectorAll("#forecast-table-body tr[data-month]").forEach(row => {
      const active = item.forecast && row.dataset.month === item.month;
      row.classList.toggle("is-month-selected", active);
      if (active) row.setAttribute("aria-current", "date");
      else row.removeAttribute("aria-current");
    });
    paint?.(getSelection());
    updatePlayButton();
    if (announce) text("trend-explorer-announcement", `${label}，${item.forecast ? "期望情境指數 " + number(item.expected_index) : item.index === null ? "缺月，無指數" : "指數 " + number(item.index)}`);
  }

  function setBusy(value) {
    busy = value;
    if (busy) stop();
    slider.disabled = busy || points.length < 2;
    updatePlayButton();
  }

  function setData(data) {
    stop();
    paint = null;
    reveal = false;
    points = [...data.history.map(item => ({ ...item, forecast: false })), ...data.forecast.map(item => ({ ...item, forecast: true }))];
    historyEnd = Math.max(0, data.history.length - 1);
    panel.hidden = points.length < 2;
    slider.max = String(Math.max(0, points.length - 1));
    busy = false;
    setBusy(false);
    if (!points.length) return;
    text("trend-explorer-min", month(points[0].month));
    text("trend-explorer-max", month(points.at(-1).month));
    show(historyEnd);
  }

  function play() {
    if (timer !== null) { stop(true); return; }
    if (busy || points.length - 1 <= historyEnd) return;
    if (selected < historyEnd || selected === points.length - 1) selected = historyEnd;
    show(selected, { revealFuture: true });
    timer = setInterval(() => {
      if (document.hidden) { stop(); return; }
      show(selected + 1, { revealFuture: true });
      if (selected === points.length - 1) {
        stop();
        text("trend-explorer-announcement", `播放完成，${month(points[selected].month)}`);
      }
    }, motion.matches ? 1000 : 650);
    updatePlayButton();
  }

  slider.addEventListener("input", () => { stop(); show(slider.value); });
  slider.addEventListener("change", () => show(slider.value, { announce: true }));
  playButton.addEventListener("click", play);
  document.addEventListener("visibilitychange", () => { if (document.hidden) stop(); });
  window.addEventListener("pagehide", () => stop());
  motion.addEventListener?.("change", () => stop());
  if ("IntersectionObserver" in window) {
    const observer = new IntersectionObserver(entries => {
      if (entries.some(entry => !entry.isIntersecting)) stop();
    });
    observer.observe(panel.closest(".chart-card"));
  }
  window.RentTrendExplorer = Object.freeze({ setData, setBusy, stop, getSelection,
    bindChart(callback) { paint = callback; if (points.length) paint(getSelection()); }
  });
})();
