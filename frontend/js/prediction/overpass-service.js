// 共用 Overpass 查詢與備援端點，供車站搜尋及生活圈分析使用。
const OVERPASS_ENDPOINTS = [
  "https://overpass.private.coffee/api/interpreter",
  "https://overpass-api.de/api/interpreter"
];
let preferredOverpassEndpoint = OVERPASS_ENDPOINTS[0];

window.requestOverpassData = async function(query, { signal, onStage = () => {} } = {}) {
  let lastError = null;

  const endpoints = [preferredOverpassEndpoint, ...OVERPASS_ENDPOINTS.filter(endpoint => endpoint !== preferredOverpassEndpoint)];
  for (const [attempt, endpoint] of endpoints.entries()) {
    signal?.throwIfAborted();
    onStage(attempt === 0 ? "request" : "fallback");
    try {
      const url = `${endpoint}?data=${encodeURIComponent(query)}`;
      const response = await fetch(url, {
        headers: { Accept: "application/json" },
        signal
      });

      if (!response.ok) {
        throw new Error(`Overpass 伺服器回應 ${response.status}`);
      }

      const data = await response.json();
      if (data.remark || !Array.isArray(data.elements)) {
        throw new Error("Overpass 回傳逾時或不完整的資料");
      }
      preferredOverpassEndpoint = endpoint;
      onStage("received");
      return data;
    } catch (error) {
      if (signal?.aborted) throw error;
      lastError = error;
      console.warn(`Overpass 查詢端點暫時無法使用：${endpoint}`, error);
    }
  }

  throw lastError || new Error("所有 Overpass 查詢端點皆無法使用");
};
