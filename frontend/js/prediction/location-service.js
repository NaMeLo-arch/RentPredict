// 地址顯示、房屋圖片與鄰近車站服務
// 更新地點：優先用地址，否則用座標反推
async function updateLocation() {
  const address = document.getElementById("addressInput").value;
  if (address) {
    document.getElementById("location").innerText = address;
    return;
  }

  const value = document.getElementById("coordinateDisplay").value;
  if (!value) {
    document.getElementById("location").innerText = "未知地點";
    return;
  }

  const [lat, lon] = value.split(",").map(v => parseFloat(v.trim()));
  const data = await RentMaps.geocode("reverse", { lat, lon, zoom: "18" });

  if (data && data.address) {
  const { country, county, city, suburb, town, city_district, village, road, house_number } = data.address;

  // 依照指定順序組合
  const location = [
    country,
    county,
    city,
    suburb,
    town,
    city_district,
    village,
    road,
    house_number
  ].filter(Boolean).join(" ");

  document.getElementById("location").innerText = location || "未知地點";
  }
}
// --- 依房型從 Pexels 載入動態房屋圖片 ---
const PEXELS_API_KEY = "YOUR_PEXELS_API_KEY";
let latestHouseImageRequest = 0;

async function setHouseImage(type) {
  const houseImg = document.getElementById("houseImage");
  const credit = document.getElementById("houseImageCredit");
  if (!houseImg) return;

  const queryByType = {
    "不限": "modern apartment living room",
    "整層住家": "family apartment living room",
    "獨立套房": "small studio apartment interior",
    "分租套房": "shared apartment bedroom",
    "雅房": "simple private bedroom interior"
  };
  const query = queryByType[type] || queryByType["不限"];
  const requestId = ++latestHouseImageRequest;
  const page = Math.floor(Math.random() * 3) + 1;
  const params = new URLSearchParams({ query, orientation: "landscape", per_page: "24", page: String(page) });

  const showFallback = () => {
    houseImg.onerror = null;
    houseImg.src = "image/fallback.png";
    houseImg.alt = `${type || "租屋物件"}示意圖`;
    houseImg.classList.remove("is-loading");
    if (credit) credit.hidden = true;
  };

  houseImg.classList.add("is-loading");
  if (credit) credit.hidden = true;

  try {
    const response = await fetch(`https://api.pexels.com/v1/search?${params}`, {
      headers: { Authorization: PEXELS_API_KEY }
    });
    if (!response.ok) throw new Error(`Pexels 圖片服務回傳 ${response.status}`);

    const data = await response.json();
    const photos = Array.isArray(data.photos)
      ? data.photos.filter(photo => photo?.src?.landscape || photo?.src?.large)
      : [];
    if (!photos.length) throw new Error("Pexels 找不到符合房型的照片");
    if (requestId !== latestHouseImageRequest) return;

    const photo = photos[Math.floor(Math.random() * photos.length)];
    houseImg.onload = () => houseImg.classList.remove("is-loading");
    houseImg.onerror = showFallback;
    houseImg.src = photo.src.landscape || photo.src.large;
    houseImg.alt = `${type || "租屋物件"}參考照片`;
    if (credit) credit.hidden = false;
  } catch (error) {
    if (requestId !== latestHouseImageRequest) return;
    console.warn("動態房屋圖片載入失敗，改用本地備援圖：", error);
    showFallback();
  }
}

function initLocationServices() {
  setHouseImage("不限");
}

async function findNearestStation(lat, lon) {
    const query = `
        [out:json];
        (
          nwr["railway"~"station"](around:3000, ${lat}, ${lon});
          nwr["station"~"subway"](around:3000, ${lat}, ${lon});
        );
        out center;
    `;
    try {
        const data = await window.requestOverpassData(query);

        if (data.elements && data.elements.length > 0) {
            let minLinearDist = Infinity;
            let closestCandidate = null;

            // 1. 第一層篩選：先用「直線距離」找出最有可能的車站
            data.elements.forEach(e => {
                const sLat = e.lat || (e.center && e.center.lat);
                const sLon = e.lon || (e.center && e.center.lon);
                const linearDist = L.latLng(lat, lon).distanceTo([sLat, sLon]);

                if (linearDist < minLinearDist) {
                    minLinearDist = linearDist;
                    const isMRT = e.tags.station === 'subway' || (e.tags.subway && e.tags.subway !== 'no');
                    closestCandidate = {
                        name: e.tags.name || "未命名車站",
                        type: isMRT ? "捷運站" : "火車站",
                        lat: sLat,
                        lon: sLon,
                        distance: linearDist,// 備用直線距離
                        osrmDuration: null 
                    };
                }
            });

            // 2. 第二層修正：呼叫 OSRM 獲取「實際步行路徑」
            if (closestCandidate) {
                // 注意：OSRM 座標格式為 [經度,緯度]
                const osrmUrl = `https://router.project-osrm.org/route/v1/foot/${lon},${lat};${closestCandidate.lon},${closestCandidate.lat}?overview=false`;
                
                try {
                    const routeResponse = await fetch(osrmUrl);
                    const routeData = await routeResponse.json();
                    
                    if (routeData.routes && routeData.routes.length > 0) {
                        // 取得實際道路距離 (公尺) 與 預估秒數
                        const route = routeData.routes[0]
                        closestCandidate.distance = route.distance;
                        closestCandidate.osrmDuration = route.duration; // OSRM 自帶的步行預估秒數
                        console.log(`實際道路距離: ${Math.round(route.distance)}m, OSM 預估時間: ${route.duration}秒`);
                    } else {
                        // 若無路徑資料，回退使用直線距離並乘上係數
                        closestCandidate.distance = minLinearDist * 1.25;
                    }
                } catch (e) {
                    console.warn("OSRM 路徑請求失敗，使用估算係數修正", e);
                    closestCandidate.distance = minLinearDist * 1.25;
                }
                updateStationUI(closestCandidate);
            }
        } else {
            updateStationUI(null);
        }
    } catch (error) {
        console.error("車站搜尋失敗:", error);
    }
}

function updateStationUI(station) {
  const stationNameEl = document.getElementById('target-station-name');
  if (!stationNameEl) return;
  if (station) {
    const meters = station.distance;
    const vWalk = 1.2;  // 步行
    const vBike = 3.5;  // 腳踏車
    const vMoto = 8;  // 摩托車
    const vCar = 10;
    // 格式化函式：傳入總秒數，輸出 "X分Y秒"
    const toMinSec = (totalSec) => {
      const min = Math.floor(totalSec / 60);
      const sec = Math.round(totalSec % 60);
      return min > 0 ? `${min}分${sec}秒` : `${sec}秒`;
    }
    // 取得 OSM 預估時間的格式化字串
    stationNameEl.innerText = `${station.type}: ${station.name} (約 ${Math.round(meters)}m)
    🚶 步行:${toMinSec(meters / vWalk)} | 🚲 腳踏車:${toMinSec(meters / vBike)} | 🛵 摩托車:${toMinSec(meters / vMoto)} | 🚗 汽車:${toMinSec(meters / vCar)}`;
    
  } else {
    stationNameEl.innerText = "周邊 3km 無主要車站";
  }
}
