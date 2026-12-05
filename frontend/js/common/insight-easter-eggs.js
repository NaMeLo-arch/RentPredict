// 僅供分析頁的裝飾彩蛋；不呼叫 API、不更動查詢、圖表或儲存內容。
(() => {
  const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
  const resetReactions = [];
  const catArtwork = `<svg viewBox="0 0 100 90" aria-hidden="true" focusable="false">
    <g class="insight-cat-line">
      <path class="insight-cat-tail" d="M70 72c28 0 29-24 19-27-10-3-13 10-5 11"/>
      <path d="M25 73c-5-13-5-29 2-38L25 16l17 12q8-3 16 0l16-12-2 21c6 9 6 24 0 36"/>
      <g class="insight-cat-eye"><path d="M37 45v5m24-5v5"/></g>
      <path class="insight-cat-happy" d="M33 49q5-7 10 0m14 0q5-7 10 0"/>
      <path class="insight-cat-nose" d="m47 54 4 0-2 3z"/>
      <path fill="none" d="M49 57v3m-5 0q5 5 10 0"/>
      <path class="insight-cat-whiskers" d="m34 56-13-2m13 6-13 3m43-7 13-2m-13 6 13 3"/>
      <path d="M28 70c-7-1-10 4-8 8 1 4 16 4 18 0 2-5-3-9-10-8zm35 0c-7-1-12 3-10 8 2 4 17 4 18 0 2-4-1-9-8-8z"/>
      <path fill="none" stroke-width="1" d="M26 75v4m5-4v4m28-4v4m5-4v4"/>
      <g class="insight-cat-hearts"><path d="M78 14c-8-9-15 2 0 10 15-8 8-19 0-10z"/>
        <path d="M91 4c-5-6-10 1 0 7 10-6 5-13 0-7z"/></g>
    </g></svg><span class="insight-cat-hand" aria-hidden="true">🫳</span>`;

  document.querySelectorAll(".insight-hero").forEach(hero => {
    const controls = hero.querySelector(".controls");
    const backdrop = hero.querySelector(".insight-backdrop");
    if (!controls || !backdrop || controls.querySelector(".insight-cat")) return;
    const hasCity = Boolean(backdrop.querySelector(".insight-cityscape"));
    const cat = document.createElement("button");
    cat.type = "button";
    cat.className = "insight-cat";
    cat.setAttribute("aria-label", hasCity ? "撫摸小貓，喚醒城市窗燈" : "撫摸小貓");
    cat.innerHTML = catArtwork;
    controls.classList.add("has-insight-cat");
    controls.append(cat);
    let petTimer = null;
    let lightTimer = null;
    function reset() {
      clearTimeout(petTimer);
      clearTimeout(lightTimer);
      petTimer = lightTimer = null;
      cat.classList.remove("is-petting");
      backdrop.classList.remove("is-neighborhood-awake");
    }
    cat.addEventListener("click", () => {
      if (document.hidden) return;
      clearTimeout(petTimer);
      clearTimeout(lightTimer);
      cat.classList.add("is-petting");
      petTimer = setTimeout(() => {
        cat.classList.remove("is-petting");
        petTimer = null;
      }, 1600);
      if (hasCity) {
        backdrop.classList.add("is-neighborhood-awake");
        lightTimer = setTimeout(() => {
          backdrop.classList.remove("is-neighborhood-awake");
          lightTimer = null;
        }, 4200);
      }
    });
    resetReactions.push(reset);
  });
  if (!resetReactions.length) return;
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) resetReactions.forEach(reset => reset());
  });
  motion.addEventListener?.("change", () => resetReactions.forEach(reset => reset()));
})();
