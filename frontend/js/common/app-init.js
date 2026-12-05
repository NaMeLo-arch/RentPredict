// 全站介面、對話框與事件的集中初始化
function openSidebarPanel(viewId, titleId) {
  const sidebar = document.getElementById("sidebar");
  document.getElementById("historyView").hidden = viewId !== "historyView";
  document.getElementById("favoritesView").hidden = viewId !== "favoritesView";
  sidebar.setAttribute("aria-labelledby", titleId);
  if (!sidebar.open) sidebar.showModal();
  document.getElementById(titleId).focus();
}

// 歷史紀錄與收藏清單共用同一個側邊欄關閉行為。
function closeSidebar() {
  document.getElementById("sidebar").close();
}

// 日夜模式與背景畫布
// 日夜按鈕轉換
const toggleDarkBtn = document.getElementById("toggleDarkMode");

function initThemeAndCanvas() {
  const savedTheme = localStorage.getItem("theme");
  if (savedTheme === "dark") {
    document.body.classList.add("dark-mode");
    if (toggleDarkBtn) toggleDarkBtn.checked = true;
  }

  toggleDarkBtn?.addEventListener("click", () => {
    document.body.classList.toggle("dark-mode");
    const isDark = document.body.classList.contains("dark-mode");
    showToast(isDark ? "🌙 黑夜模式" : "☀️ 白天模式");
    localStorage.setItem("theme", isDark ? "dark" : "light");
    updateCanvasTheme();
  });

  initCanvasBackground();
}

/* 實境導覽功能：讀取座標並開啟 Google Maps */
function initStreetViewNavigation() {
  const openGoogleMapBtn = document.getElementById("google-btn");
  if (!openGoogleMapBtn) return;

  openGoogleMapBtn.addEventListener("click", () => {
    const coordsText = document.getElementById("coordinateDisplay")?.value || "";
    if (coordsText.includes(",")) {
      const [lat, lon] = coordsText.split(",").map(c => c.trim());
      const googleUrl = `https://www.google.com/maps/search/?api=1&query=${lat},${lon}`;
      window.open(googleUrl, "_blank");
    } else {
      alert("💡 導覽小提醒：請先確認上方已有地址座標，或在地圖上點選位置後再開啟喔！");
    }
  });
}

/* 生活機能分析：讀取座標*/
function initLifeAnalysisControl() {
  const lifeAnalysisBtn = document.getElementById("lifeanalysis-btn");
  if (!lifeAnalysisBtn) return;

  lifeAnalysisBtn.addEventListener("click", () => {
    const coordInput = document.getElementById("coordinateDisplay")?.value || "";
    if (coordInput && coordInput.includes(",")) {
      const parts = coordInput.split(",");
      const lat = parseFloat(parts[0].trim());
      const lon = parseFloat(parts[1].trim());

      if (Number.isFinite(lat) && Number.isFinite(lon)) {
        fetchLifeCircleData(lat, lon);
      } else {
        alert("⚠️ 座標格式錯誤，請重新搜尋地址");
      }
    } else {
      alert("⚠️ 需要座標值，請先搜尋地址或在地圖上點擊位置");
    }
  });
}

// 前導頁面
function initWelcomeOverlay() {
  const overlay = document.getElementById("welcome-overlay");
  const startBtn = document.getElementById("start-guide-btn");
  const closeButton = document.getElementById("close-welcome-x");
  if (!overlay) return;

  const hideWelcome = () => {
    overlay.classList.add("is-closing");
    setTimeout(() => {
      overlay.hidden = true;
    }, 500);
  };

  startBtn?.addEventListener("click", event => {
    event.stopPropagation();
    hideWelcome();
  });
  closeButton?.addEventListener("click", event => {
    event.stopPropagation();
    hideWelcome();
  });
}

function initInteractionBindings() {
  const bindClick = (id, handler) => document.getElementById(id)?.addEventListener('click', handler);

  bindClick('historyBtn', showHistory);
  bindClick('favoriteBtn', showFavorites);
  bindClick('rent-distributeBtn', showDistributes);
  bindClick('clearHistoryBtn', clearHistory);
  bindClick('closeHistoryBtn', closeSidebar);
  bindClick('clearFavoritesBtn', clearAllFavorites);
  bindClick('closeFavoritesBtn', closeSidebar);
  bindClick('closeDistributeBtn', closeDistributeModal);
  bindClick('Predict-button', predictRent);

  document.getElementById('fav-trigger')?.addEventListener('change', event => {
    handleHeartClick(event.currentTarget);
  });

  // Older browsers without closedby still need backdrop-click dismissal.
  if (!("closedBy" in HTMLDialogElement.prototype)) {
    document.querySelectorAll('dialog[closedby="any"]').forEach(dialog => {
      const outside = event => {
        const r = dialog.getBoundingClientRect();
        return event.clientX < r.left || event.clientX > r.right || event.clientY < r.top || event.clientY > r.bottom;
      };
      let pressedOutside = false;
      dialog.addEventListener("pointerdown", event => { pressedOutside = outside(event); });
      dialog.addEventListener("pointerup", event => { if (pressedOutside && outside(event)) dialog.close(); });
    });
  }
}

async function initApp() {
  await initCitySelectors();
  initThemeAndCanvas();
  initLocationServices();
  initDynamicFeeInputs();
  initPredictionFormValidation();
  initStreetViewNavigation();
  initLifeAnalysisControl();
  initFormReset();
  initWelcomeOverlay();
  initTernarySelectInteractions();
  initResultTabs();
  initSceneInteractions();
  initInteractionBindings();
}

document.addEventListener("DOMContentLoaded", initApp);
