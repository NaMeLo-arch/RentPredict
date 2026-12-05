// 分析頁共用的短暫操作回饋與低負擔背景生命週期。
(() => {
  const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
  const feedbackTimers = new WeakMap();

  function clearFeedback(button) {
    const previous = feedbackTimers.get(button);
    if (previous) {
      clearTimeout(previous.timer);
      button.textContent = previous.label;
      feedbackTimers.delete(button);
    }
    button?.classList.remove("insight-complete");
  }

  function complete(button, label, restingLabel) {
    if (!button) return;
    clearFeedback(button);
    button.textContent = label;
    button.classList.add("insight-complete");
    const timer = setTimeout(() => {
      button.classList.remove("insight-complete");
      button.textContent = restingLabel;
      feedbackTimers.delete(button);
    }, 1800);
    feedbackTimers.set(button, { timer, label: restingLabel });
  }

  function flash(element) {
    if (!element || motion.matches || typeof element.animate !== "function") return;
    element.animate([
      { outline: "2px solid rgba(240,161,58,.65)", outlineOffset: "2px" },
      { outline: "2px solid rgba(240,161,58,0)", outlineOffset: "7px" }
    ], { duration: 700, easing: "ease-out" });
  }

  // 純裝飾示意，並非模型資料；SVG 保持輕量，不增加 Canvas 或逐幀 JS。
  function cityScene(index) {
    const fadeId = `insight-city-fade-${index}`;
    const windows = (x, y, columns, rows, dx, dy) => Array.from({ length: rows }, (_, row) =>
      Array.from({ length: columns }, (_, col) =>
        `<path class="insight-city-window" d="M${x + col * dx} ${y + row * dy}h8v11h-8z"/>`).join("")).join("");
    const trace = "M0 165 95 148 140 165 215 118 265 135 345 88 405 110 475 58 530 82 600 48 650 76 725 24 775 47 855 8 910 32 975 -18 1040 0 1115 -42 1175 -15 1250 -65 1320 -48";
    return `<span class="insight-softlight insight-softlight--blue"></span>
      <span class="insight-softlight insight-softlight--amber"></span>
      <svg class="insight-cityscape" viewBox="0 0 1440 560" preserveAspectRatio="xMidYMid slice" focusable="false">
        <defs><linearGradient id="${fadeId}"><stop stop-color="white" stop-opacity="0"/>
          <stop offset=".37" stop-color="white" stop-opacity=".15"/>
          <stop offset=".55" stop-color="white" stop-opacity=".55"/>
          <stop offset="1" stop-color="white" stop-opacity=".2"/></linearGradient>
          <mask id="${fadeId}-mask"><path fill="url(#${fadeId})" d="M0 0h1440v560H0z"/></mask>
        </defs>
        <g mask="url(#${fadeId}-mask)" class="insight-city-buildings">
          <path d="M500 422V272l58-22 39 20v152 M500 272l58 18 39-20 M558 290v132"/>
          <path d="M731 407V147l82-28 51 25v263 M731 147l82 27 51-30 M813 174v233"/>
          <path class="insight-city-roof" d="m731 147 82-28 51 25-51 30z"/>
          <path d="M750 141v-24l42-14 29 14v6 M768 108V88"/>
          <path d="M895 400V233l57-20 36 18v169 M895 233l57 20 36-22 M952 253v147"/>
          <path class="insight-city-roof" d="m895 233 57-20 36 18-36 22z"/>
          <g class="insight-city-windows">${windows(745, 190, 3, 8, 20, 24)} ${windows(908, 268, 2, 5, 20, 24)} ${windows(513, 302, 2, 4, 20, 24)}</g>
          <path class="insight-city-windows" d="m825 196 25-9m-25 33 25-9m-25 33 25-9m-25 33 25-9m-25 33 25-9m-25 33 25-9m-25 33 25-9"/>
          <g class="insight-city-house">
            <path d="m600 341 53-48 64 37-53 48z M611 351v71l53 26 42-23v-84 M664 378v70 M653 293v-17l16 9v17"/>
            <path d="m623 365 16 8v20l-16-8z m55 27 15-8v20l-15 8z m-34 46v-30l12 6v30"/>
          </g>
          <path opacity=".35" d="m449 439 380 39 272-95 M475 457l350 38 294-98"/>
        </g>
        <g transform="translate(60 410) skewY(-10) scale(1 .65)">
          <path class="insight-market-grid" d="M0 0h1320M0 60h1320M0 120h1320M0 180h1320M0 240h1320 M0 0v240M120 0v240M240 0v240M360 0v240M480 0v240M600 0v240M720 0v240M840 0v240M960 0v240M1080 0v240M1200 0v240M1320 0v240"/>
          <path class="insight-market-trace is-secondary" d="M0 200 95 180 170 198 240 161 320 174 400 133 470 149 550 102 635 122 710 88 800 105 880 60 960 81 1045 38 1120 54 1210 12 1320 36"/>
          <path class="insight-market-trace" d="${trace}"/>
          <path class="insight-market-signal" d="${trace}"/>
        </g>
      </svg>`;
  }

  function strategyScene() {
    return `<span class="insight-softlight insight-softlight--blue"></span>
      <span class="insight-softlight insight-softlight--amber"></span>
      <svg class="insight-strategy-paths" viewBox="0 0 1200 400" preserveAspectRatio="none" focusable="false">
        <g class="insight-simulation-paths">
          <path d="M0 360C200 330 420 170 640 120S865 61 950 88S1120 183 1200 255"/>
          <path d="M0 360C200 330 420 170 640 120S850 145 940 163S1110 262 1200 333"/>
          <path d="M0 360C200 330 420 170 640 120S820 89 930 139S1120 249 1200 280"/>
          <path d="M0 360C200 330 420 170 640 120S855 117 950 103S1100 207 1200 322"/>
        </g>
      </svg>
      <svg class="insight-strategy-symbols" viewBox="0 0 1440 560" preserveAspectRatio="xMidYMid slice" focusable="false">
        <g class="insight-lease-outline" transform="translate(802 113) rotate(9 52 72)">
          <path class="insight-lease-paper" d="M0 10Q0 0 10 0H70L104 34V140Q104 150 94 150H10Q0 150 0 140Z"/>
          <path d="M70 0V26Q70 34 78 34H104 M19 29H47 M19 49H79 M43 73H79 M43 96H79"/>
          <path class="insight-lease-check" d="m19 71 5 5 10-12m-15 30 5 5 10-12"/>
          <path d="M19 128c10-21 12 6 21-5s10-2 16-6m8 11h20"/>
        </g>
        <g class="insight-key-outline" transform="translate(654 209) rotate(-29 50 38)">
          <circle cx="28" cy="28" r="24"/>
          <circle cx="28" cy="28" r="10"/>
          <path d="M52 21H133V38H119V51H103V38H89V48H75V35H52"/>
        </g>
      </svg>`;
  }

  const sceneHeroes = new Map();
  const backgrounds = [...document.querySelectorAll(".insight-hero")].map((hero, index) => {
    const background = document.createElement("div");
    background.className = "insight-backdrop";
    background.setAttribute("aria-hidden", "true");
    background.innerHTML = hero.classList.contains("strategy-hero") ? strategyScene() : cityScene(index);
    hero.prepend(background);
    hero.classList.add("has-insight-scene");
    sceneHeroes.set(background, hero);
    return background;
  });
  const visible = new Set(backgrounds);
  function syncMotion() {
    backgrounds.forEach(background => {
      const state = motion.matches ? "reduced" : document.hidden ? "hidden" :
        !visible.has(background) ? "offscreen" : "running";
      background.dataset.motionState = state;
      background.classList.toggle("motion-paused", state !== "running");
      sceneHeroes.get(background).classList.toggle("insight-motion-paused", state !== "running");
    });
  }
  if (backgrounds.length && "IntersectionObserver" in window) {
    const observer = new IntersectionObserver(entries => {
      entries.forEach(entry => {
        if (entry.isIntersecting) visible.add(entry.target);
        else visible.delete(entry.target);
      });
      syncMotion();
    });
    backgrounds.forEach(background => observer.observe(background));
  }
  document.addEventListener("visibilitychange", syncMotion);
  motion.addEventListener?.("change", syncMotion);
  syncMotion();
  window.RentInsightUI = Object.freeze({ clearFeedback, complete, flash });
})();
