let lastAnalyzedLatLng = null;
let lifeAnalysisRequest = null;

function setLifeQueryProgress(value, message) {
  document.getElementById("life-query-progress").value = value;
  document.getElementById("life-query-status").textContent = message;
}

// Cache the last result briefly; cancel superseded work before updating the map.
async function fetchLifeCircleData(lat, lon) {
  const currentLat = Number(lat);
  const currentLon = Number(lon);
  if (!Number.isFinite(currentLat) || !Number.isFinite(currentLon)
      || Math.abs(currentLat) > 90 || Math.abs(currentLon) > 180) {
    showToast("⚠️ 座標格式錯誤，請重新搜尋地址");
    return;
  }
  const key = `${currentLat.toFixed(6)},${currentLon.toFixed(6)}`;
  if (lifeAnalysisRequest?.key === key) return;
  lifeAnalysisRequest?.controller.abort();

  const panel = document.getElementById("life-map-panel");
  const loading = document.getElementById("life-map-loading");
  const mapElement = document.getElementById("mini-map");
  const progress = document.getElementById("life-query-progress");
  const button = document.getElementById("lifeanalysis-btn");
  const hint = document.getElementById("analysis-hint");
  if (lastAnalyzedLatLng?.key === key && Date.now() - lastAnalyzedLatLng.at < 300000) {
    lifeAnalysisRequest = null;
    panel.dataset.state = "ready";
    loading.hidden = true;
    mapElement.hidden = false;
    button.disabled = false;
    button.textContent = "重新分析";
    updateLifeCircleUI(lastAnalyzedLatLng.stats);
    initMiniMap(currentLat, currentLon, lastAnalyzedLatLng.elements);
    hint.textContent = "已載入最近 5 分鐘內相同位置的分析結果";
    return;
  }

  const controller = new AbortController();
  lifeAnalysisRequest = { key, controller };
  panel.dataset.state = "loading";
  loading.hidden = false;
  mapElement.hidden = true;
  progress.hidden = false;
  button.disabled = true;
  button.textContent = "分析中…";
  hint.textContent = "正在查詢半徑 300 公尺內的設施";
  document.querySelectorAll("#life-badges b").forEach(count => { count.textContent = "--"; });
  setLifeQueryProgress(10, "準備查詢周邊設施");

  // Merge the three amenity scans while retaining the same facility categories.
  const query = `
    [out:json];
    (
      node["highway"~"bus_stop"](around:300, ${currentLat}, ${currentLon});
      node["railway"~"station"](around:300, ${currentLat}, ${currentLon});
      nwr["shop"~"convenience|supermarket|beverages"](around:300, ${currentLat}, ${currentLon});
      nwr["amenity"~"bank|atm|restaurant|cafe|fast_food|bubble_tea|hospital|pharmacy|clinic"](around:300, ${currentLat}, ${currentLon});
      nwr["leisure"~"park|gym|playground"](around:300, ${currentLat}, ${currentLon});
    );
    out center;
  `;

  try {
    const data = await window.requestOverpassData(query, {
      signal: controller.signal,
      onStage(stage) {
        if (controller.signal.aborted) return;
        if (stage === "request") setLifeQueryProgress(25, "正在查詢周邊設施…");
        if (stage === "fallback") setLifeQueryProgress(40, "服務忙碌，正在切換備援…");
        if (stage === "received") setLifeQueryProgress(75, "資料已收到，正在整理設施…");
      }
    });
    controller.signal.throwIfAborted();
    const selected = window.parseCoordinateInput?.(document.getElementById("coordinateDisplay").value);
    if (selected && `${selected.lat.toFixed(6)},${selected.lng.toFixed(6)}` !== key) {
      throw new Error("座標已變更，請重新分析目前位置");
    }
    const elements = data.elements.filter(element => element.tags);
    const stats = { transport: 0, shop: 0, food: 0, drink: 0, medical: 0, finance: 0, leisure: 0 };
    elements.forEach(({ tags: t }) => {
      if (t.highway || t.railway) stats.transport++;
      if (t.shop && t.shop !== "beverages") stats.shop++;
      if (["restaurant", "fast_food"].includes(t.amenity)) stats.food++;
      else if (["cafe", "bubble_tea"].includes(t.amenity) || t.shop === "beverages") stats.drink++;
      if (["hospital", "pharmacy", "clinic"].includes(t.amenity)) stats.medical++;
      if (["bank", "atm"].includes(t.amenity)) stats.finance++;
      if (t.leisure) stats.leisure++;
    });
    setLifeQueryProgress(90, "正在準備地圖標記…");
    mapElement.hidden = false;
    initMiniMap(currentLat, currentLon, elements);
    setLifeQueryProgress(100, "分析完成");
    await new Promise(resolve => setTimeout(resolve, 180));
    controller.signal.throwIfAborted();
    lastAnalyzedLatLng = { key, at: Date.now(), stats, elements };
    updateLifeCircleUI(stats);
    panel.dataset.state = "ready";
    loading.hidden = true;
    miniMap.invalidateSize();
    hint.textContent = "已完成半徑 300 公尺內的設施分析";
    button.textContent = "重新分析";
  } catch (error) {
    if (controller.signal.aborted) return;
    console.error("生活機能分析請求失敗:", error);
    panel.dataset.state = "error";
    mapElement.hidden = true;
    progress.hidden = true;
    document.getElementById("life-query-status").textContent = "暫時無法完成分析";
    hint.textContent = error.message === "座標已變更，請重新分析目前位置"
      ? error.message : "資料服務暫時無法回應，請稍後點選重試分析";
    button.textContent = "重試分析";
    showToast("⚠️ " + hint.textContent);
  } finally {
    if (lifeAnalysisRequest?.controller === controller) {
      lifeAnalysisRequest = null;
      button.disabled = false;
    }
  }
}

function updateLifeCircleUI(stats) {
  // 更新數量文字
  document.getElementById('count-transport').innerText = stats.transport;
  document.getElementById('count-shop').innerText = stats.shop;
  document.getElementById('count-food').innerText = stats.food;
  document.getElementById('count-drink').innerText = stats.drink;
  document.getElementById('count-medical').innerText = stats.medical;
  document.getElementById('count-finance').innerText = stats.finance;
  document.getElementById('count-leisure').innerText = stats.leisure;
}

let miniMap;
let miniMapLayerGroup = L.layerGroup(); // 用來管理小地圖上的標記

function getEmojiByType(tags) {
  if (tags.highway || tags.railway) return "🚌";
  if (tags.shop === "beverages" || tags.amenity === "bubble_tea") return "🧋";
  if (tags.shop) return "🏪";
  // if (tags.amenity === "restaurant" || tags.amenity === "cafe" || tags.amenity === "fast_food") return "🍴";
  if (tags.amenity === "restaurant") return "🍱";
  if (tags.amenity === "fast_food") return "🍔"; 
  if (tags.amenity === "cafe") return "☕";
  if (tags.amenity === "hospital" || tags.amenity === "pharmacy" || tags.amenity === "clinic") return "🏥";
  if (tags.leisure === "park" || tags.leisure === "gym" || tags.leisure === "playground") return "🌳";
  if (tags.amenity === "atm" || tags.amenity === "bank") return "💰";
  return "📍"; // 預設
}

let routingControl = null; // 用於儲存導航實例

function initMiniMap(lat, lon, elements) {
  const homeLat = lat; // 房屋緯度
  const homeLon = lon; // 房屋經度[cite: 1]
  if (!miniMap) {
    miniMap = L.map('mini-map', {
      zoomControl: false
    }).setView([homeLat, homeLon], 17);
    RentMaps.baseLayer().addTo(miniMap);
    miniMapLayerGroup.addTo(miniMap);
  } else {
    miniMap.setView([homeLat, homeLon], 17);
    miniMapLayerGroup.clearLayers();
  }

  // 移除舊的導航路徑
  if (routingControl) {
    miniMap.removeControl(routingControl);
    routingControl = null;
  }
  // 畫出 300 公尺的圓圈範圍
  L.circle([lat, lon], {
    color: '#4a90e2',      // 圓圈線條顏色
    fillColor: '#4a90e2',  // 填充顏色
    fillOpacity: 0.15,     // 透明度，設淡一點才不會遮住底下的地圖
    radius: 300            // 單位是公尺
  }).addTo(miniMapLayerGroup);

  // 中心點：您的位置
  L.circleMarker([lat, lon], {
    radius: 4,
    color: '#fff',
    fillColor: '#4a90e2',
    fillOpacity: 1,
    weight: 2
  }).addTo(miniMapLayerGroup).bindPopup("預測目標位置");

  elements.forEach(el => {
    const elLat = el.lat || (el.center && el.center.lat);
    const elLon = el.lon || (el.center && el.center.lon);
    if (elLat && elLon) {
      const emoji = getEmojiByType(el.tags)

      // 建立自定義 Emoji 圖示
      const emojiIcon = L.divIcon({
        html: `<div class="map-emoji">${emoji}</div>`,
        className: 'custom-div-icon', // 清除 Leaflet 預設白框樣式
        iconSize: [24, 24],
        iconAnchor: [12, 12]
      });

      const marker = L.marker([elLat, elLon], { icon: emojiIcon })
        .addTo(miniMapLayerGroup);
      // 當點擊標記時，計算導航
      marker.on('click', function() {
        calculateRoute(homeLat, homeLon, elLat, elLon, el.tags.name || "未命名設施");
      });
    }
  });

  setTimeout(() => {
    miniMap.invalidateSize();
  }, 300);
}

// 導航系統
function calculateRoute(startLat, startLon, endLat, endLon, storeName) {
  // 如果已有路徑，先移除
  if (routingControl) {
    miniMap.removeControl(routingControl);
  }

  // 初始化導航控制 (預設使用 OSRM 引擎)
  routingControl = L.Routing.control({
    waypoints: [
      L.latLng(startLat, startLon),
      L.latLng(endLat, endLon)
    ],
    router: L.Routing.osrmv1({
      serviceUrl: `https://router.project-osrm.org/route/v1`
    }),
    // --- 新增這段來修改導航標記 ---
    createMarker: function(i, waypoint, n) {
      // i=0 是起點，i=n-1 是終點
      return L.marker(waypoint.latLng, {
        draggable: false,
        icon: L.icon({
          iconUrl: 'https://cdn.rawgit.com/pointhi/leaflet-color-markers/master/img/marker-icon-2x-red.png',
          shadowUrl: 'https://cdnjs.cloudflare.com/ajax/libs/leaflet/0.7.7/images/marker-shadow.png',
          iconSize: [25, 41],
          iconAnchor: [12, 41],
          popupAnchor: [1, -34],
          shadowSize: [41, 41]
        })
      });
    },
    lineOptions: {
      styles: [{ color: '#ff0000', weight: 6, opacity: 0.7 }]
    },
    addWaypoints: false,
    draggableWaypoints: false,
    fitSelectedRoutes: false,
    show: false // 不顯示預設的右側面板
  }).addTo(miniMap);

  // 當路徑計算成功後，更新 Popup 內容
  routingControl.on('routesfound', function(e) {
    const routes = e.routes;
    const summary = routes[0].summary; // 取得主要路徑摘要
    const meters = summary.totalDistance; // 公尺
    
    // 定義每秒速度 (公尺/秒)
    const vWalk = 1.2;  // 步行
    const vBike = 3.5;  // 腳踏車
    const vMoto = 8;  // 摩托車
    // 格式化函式：傳入總秒數，輸出 "X分Y秒"
    const toMinSec = (totalSec) => {
    const min = Math.floor(totalSec / 60);
    const sec = Math.round(totalSec % 60);
    return min > 0 ? `${min}分${sec}秒` : `${sec}秒`;
    }
    const popupContent = `
      <div class="route-popup">
        <strong class="route-popup-title">${storeName}</strong><br/>
        <span class="route-popup-distance">距離約 ${Math.round(meters).toFixed(1)} 公尺</span>
        <hr class="route-popup-divider">
        <div class="route-popup-row">
          <span>🚶 步行:</span> <strong>${toMinSec(meters / vWalk)} </strong>
        </div>
        <div class="route-popup-row">
          <span>🚲 腳踏車:</span> <strong>${toMinSec(meters / vBike)} </strong>
        </div>
        <div class="route-popup-row">
          <span>🛵 摩托車:</span> <strong>${toMinSec(meters / vMoto)} </strong>
        </div>
      </div>
    `;

    L.popup()
      .setLatLng([endLat, endLon])
      .setContent(popupContent)
      .openOn(miniMap);
  });
}
