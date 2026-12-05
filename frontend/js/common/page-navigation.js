// 讓原生 target 連結切換分頁；只使用同文件錨點返回既有預測頁，不重新載入表單。
(() => {
  const predictionName = "rentpredict-prediction";
  const pageNames = {
    "project.html": predictionName,
    "market-trends.html": "rentpredict-market",
    "rental-strategy.html": "rentpredict-strategy"
  };
  const currentName = pageNames[window.location.pathname.split("/").pop()];
  if (currentName) window.name = currentName;

  function isPredictionPage(candidate, expectedUrl) {
    const actualUrl = new URL(candidate.location.href);
    return actualUrl.origin === expectedUrl.origin && actualUrl.pathname === expectedUrl.pathname;
  }

  function findPredictionOpener(expectedUrl) {
    const visited = new Set([window]);
    let candidate = window.opener;
    while (candidate && !visited.has(candidate)) {
      visited.add(candidate);
      try {
        if (candidate.closed) return null;
        if (isPredictionPage(candidate, expectedUrl)) return candidate;
        // 支援「預測 → 市場趨勢 → 出租策略 → 預測」的開啟順序。
        candidate = candidate.opener;
      } catch {
        // 不讀取或操作已導向其他來源的分頁。
        return null;
      }
    }
    return null;
  }

  document.addEventListener("click", event => {
    if (event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    const link = event.target.closest?.("a[data-focus-prediction]");
    if (!link) return;
    const expectedUrl = new URL(link.href);
    const predictionWindow = findPredictionOpener(expectedUrl) || window.open("", predictionName);
    if (!predictionWindow) {
      // 新分頁受阻擋時改用目前頁面，仍由連結的預設行為完成導覽。
      link.target = "_self";
      return;
    }
    try {
      if (isPredictionPage(predictionWindow, expectedUrl)) {
        const returnUrl = new URL(predictionWindow.location.href);
        // 與原頁僅差 fragment 的導覽不會重建 Document；也保留既有 query/hash。
        if (!returnUrl.hash) returnUrl.hash = "rentpredict-return";
        predictionWindow.name = predictionName;
        link.href = returnUrl.href;
      }
    } catch {
      // 來源已改變時保留原連結，讓原生 target 導覽處理。
    }
    link.target = predictionName;
    // 不 preventDefault，也不靠 Window.focus()：由使用者點擊的原生連結切換分頁。
  });
})();
