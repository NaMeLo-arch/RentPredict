// OSM requires an HTTP referrer; file:// cannot provide one.
window.RentMaps = (() => {
  const isFile = location.protocol === "file:";
  const startupMessage = "請在 VS Code 對 project.html 按右鍵，選擇 Open with Live Server；直接以 file:// 開啟無法正常載入地圖與行政區資料。";
  const cache = new Map();
  let queue = Promise.resolve();
  let lastRequestAt = 0;

  if (isFile) {
    const notice = document.createElement("p");
    notice.className = "map-startup-notice";
    notice.setAttribute("role", "alert");
    notice.textContent = startupMessage;
    document.querySelector(".navbar").after(notice);
  }

  function baseLayer() {
    if (isFile) return L.layerGroup();
    return L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
      referrerPolicy: "strict-origin-when-cross-origin"
    });
  }

  function geocode(endpoint, parameters) {
    if (isFile) return Promise.reject(new Error(startupMessage));
    const query = new URLSearchParams({ format: "json", addressdetails: "1", "accept-language": "zh-TW", ...parameters });
    const url = `https://nominatim.openstreetmap.org/${endpoint}?${query}`;
    if (cache.has(url)) return cache.get(url);

    // Nominatim allows at most one request per second; reuse duplicate requests.
    const request = queue.then(async () => {
      const delay = Math.max(0, lastRequestAt + 1000 - Date.now());
      if (delay) await new Promise(resolve => setTimeout(resolve, delay));
      lastRequestAt = Date.now();
      const response = await fetch(url, {
        referrerPolicy: "strict-origin-when-cross-origin",
        signal: AbortSignal.timeout(15000)
      });
      if (!response.ok) throw new Error(`地址服務暫時無法使用（HTTP ${response.status}）`);
      const data = await response.json();
      if (data?.error) throw new Error(data.error);
      return data;
    });
    cache.set(url, request);
    queue = request.catch(() => { cache.delete(url); });
    return request;
  }

  return { isFile, startupMessage, baseLayer, geocode };
})();
