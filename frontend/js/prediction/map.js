const searchBtn = document.getElementById("searchBtn");
const addressInput = document.getElementById("addressInput");
const openBtn = document.getElementById("openMapBtn");
const closeBtn = document.getElementById("closeMapBtn");
const confirmBtn = document.getElementById("confirmMapBtn");
const clearBtn = document.getElementById("clearMarkerBtn");
const resetBtn = document.getElementById("resetCoordinateBtn");
const modal = document.getElementById("mapModal");
const coordinateDisplay = document.getElementById("coordinateDisplay");

let map;
let markerGroup;
let selectedLatLng = null;

function stripTaiwanPostalCode(value) {
  return String(value || "")
    .trim()
    .replace(/^\d{3,6}\s*(?=[\u3400-\u9fff])/, "");
}

function dmsToDecimal(degrees, minutes, seconds, direction) {
  const deg = Number(degrees);
  const min = Number(minutes);
  const sec = Number(seconds);
  if (![deg, min, sec].every(Number.isFinite) || min >= 60 || sec >= 60) return NaN;
  const decimal = deg + min / 60 + sec / 3600;
  return /[SW]/i.test(direction) ? -decimal : decimal;
}

function parseCoordinateInput(value) {
  const input = String(value || "")
    .trim()
    .replace(/[′’]/g, "'")
    .replace(/[″”]/g, '"');
  if (!input) return null;

  const dmsPattern = /(\d{1,3})\s*°\s*(\d{1,2})\s*'\s*(\d+(?:\.\d+)?)\s*"?\s*([NSEW])/gi;
  const dmsMatches = Array.from(input.matchAll(dmsPattern));
  if (dmsMatches.length === 2) {
    let lat;
    let lng;
    dmsMatches.forEach(match => {
      const decimal = dmsToDecimal(match[1], match[2], match[3], match[4]);
      if (/[NS]/i.test(match[4])) lat = decimal;
      if (/[EW]/i.test(match[4])) lng = decimal;
    });
    if (Number.isFinite(lat) && Number.isFinite(lng) && Math.abs(lat) <= 90 && Math.abs(lng) <= 180) {
      return { lat, lng };
    }
    return null;
  }

  const decimalMatch = input.match(/^([+-]?\d+(?:\.\d+)?)\s*[,，]\s*([+-]?\d+(?:\.\d+)?)$/);
  if (!decimalMatch) return null;
  const lat = Number(decimalMatch[1]);
  const lng = Number(decimalMatch[2]);
  return Number.isFinite(lat) && Number.isFinite(lng) && Math.abs(lat) <= 90 && Math.abs(lng) <= 180
    ? { lat, lng }
    : null;
}

window.parseCoordinateInput = parseCoordinateInput;
window.stripTaiwanPostalCode = stripTaiwanPostalCode;

// --- 封裝初始化地圖的函數 ---
function initMap() {
  if (map) return; // 如果已經存在就不重複初始化

  console.log("正在初始化地圖...");
  map = L.map('map').setView([25.0330, 121.5654], 13);
  // 增加這一行，確保所有檔案都能透過 window.map 存取
  window.map = map;
  RentMaps.baseLayer().addTo(map);

  markerGroup = L.layerGroup().addTo(map);
  map.on('click', function(e) {
    updateMarker(e.latlng.lat, e.latlng.lng, false);
  });
}
// --- 反向地理編碼：座標轉地址 ---
async function coordsToAddress(lat, lon, updateAddressInput = true, address = null) {
  try {
    const data = address ? { address } : await RentMaps.geocode("reverse", { lat, lon, zoom: "18" });

    if (data && data.address) {
      const { country, state, county, city, suburb, town, city_district, village, road, house_number } = data.address;

      // 💡 只有在 updateAddressInput 為 true 時，才去覆蓋使用者的地址輸入框
      if (updateAddressInput) {
        const location = [
          country, state, county, city, suburb, town, city_district, village, road, house_number
        ].filter(Boolean).join("");
        addressInput.value = location || "未知地點";
      }

      window.syncDropdownsByAddress(data.address);

      // 3. 發動「尋找最近車站」
      if (typeof findNearestStation === 'function') {
        findNearestStation(lat, lon);
      }

    } else {
      if (updateAddressInput) addressInput.value = "未知地點";
    }
  } catch (error) {
    console.error("反向地理編碼失敗:", error);
    showToast(RentMaps.isFile ? RentMaps.startupMessage : "⚠️ 無法取得地址，請稍後重試或手動選擇縣市／鄉鎮市區");
  }
}

// 🌟【新增】：在 map.js 的結尾加入對 #coordinateDisplay 的手動輸入監聽
document.addEventListener("DOMContentLoaded", () => {
  if (coordinateDisplay) {
    coordinateDisplay.addEventListener("input", function() {
      this.setCustomValidity("");
    });
    // 當使用者手動在文字框輸入經緯度並按下 Enter 或離開焦點時觸發
    coordinateDisplay.addEventListener("change", function() {
      const val = this.value;
      if (val && !val.includes("尚未載入")) {
        const coordinates = parseCoordinateInput(val);
        if (!coordinates) {
          this.setCustomValidity("請輸入十進位經緯度，或 Google 地圖的度分秒座標。");
          this.reportValidity();
          return;
        }
        this.setCustomValidity("");
        this.value = `${coordinates.lat.toFixed(6)}, ${coordinates.lng.toFixed(6)}`;
        const manualAddress = stripTaiwanPostalCode(addressInput?.value);
        if (manualAddress && addressInput) addressInput.value = manualAddress;
        // 同步移動地圖標記；已有 Google 地址時保留原文字，仍以座標反查縣市與行政區。
        updateMarker(coordinates.lat, coordinates.lng, false);
        coordsToAddress(coordinates.lat, coordinates.lng, !manualAddress);
      }
    });
  }
});
// --- 封裝更新標記的函數 ---
function updateMarker(lat, lon, updateUI = false) {
  if (!map) initMap(); // 防呆：確保地圖已存在

    const numLat = parseFloat(lat);
    const numLon = parseFloat(lon);
    selectedLatLng = { lat: numLat, lng: numLon};

    // 1. 清除舊標記
    markerGroup.clearLayers();

    // 2. 新增標記並移動視角
    L.marker([numLat, numLon]).addTo(markerGroup);
    map.setView([lat, lon], 18);

    // 3. 更新 UI 顯示
    const coordDisplay = document.getElementById("coordinateDisplay");
    if (updateUI && coordDisplay) {
      coordDisplay.value = `${numLat.toFixed(6)}, ${numLon.toFixed(6)}`;
    }
    // 4. 尋找最近的捷運站/火車站
    // findNearestStation(numLat, numLon);
  }
// 封裝清除座標的邏輯
function clearCoordinates() {
  if (markerGroup) {
    markerGroup.clearLayers();
  }
  selectedLatLng = null;
  if (coordinateDisplay) {
    coordinateDisplay.value = "";
  }
  if (addressInput) {
    addressInput.value = "";
  }
}
// 封裝地址格式化函數
function normalizeAddress(input) {
  input = stripTaiwanPostalCode(input);
  // 情況3：地址裡有「之」
  input = input.replace(/-/g, "之");
  if (input.includes("之")) {
    const matchZhi = input.match(/(.+?)(\d+之\d+)號?/);
    if (matchZhi) {
      const street = matchZhi[1].trim();
      const number = matchZhi[2].trim();
      return `${street},${number}號`;
    }
  }
  // 情況1：有「號」
  const matchWithHao = input.match(/(.+?)(\d+)號/);
  if (matchWithHao) {
    const street = matchWithHao[1].trim();
    const number = matchWithHao[2].trim();
    return `${street},${number}`;
  }
  // 情況2：沒有「號」但結尾是數字
  const matchWithoutHao = input.match(/(.+?)(\d+)$/);
  if (matchWithoutHao) {
    const street = matchWithoutHao[1].trim();
    const number = matchWithoutHao[2].trim();
    return `${street},${number}`;
  }
  return input; // 如果沒有符合格式就原樣返回
}

function buildAddressSearchCandidates(input) {
  const cleaned = stripTaiwanPostalCode(input);
  const withoutVillage = cleaned.replace(
    /([區鄉鎮市])([^市區鄉鎮路街巷弄號\d]{1,5})里(?=[\u3400-\u9fff0-9])/g,
    "$1"
  );
  return [...new Set([cleaned, withoutVillage].map(normalizeAddress).filter(Boolean))];
}

// 搜尋地址 (改用 Fetch API 確保穩定性)
searchBtn.addEventListener("click", async () => {
  if (RentMaps.isFile) { alert(RentMaps.startupMessage); return; }
  let address = addressInput.value;
  if (!address) {
    alert("請輸入搜尋地址");
    return;
  }
  const displayAddress = stripTaiwanPostalCode(address);
  addressInput.value = displayAddress;
  const searchCandidates = buildAddressSearchCandidates(displayAddress);
  console.log("1. 開始搜尋地址:", searchCandidates);
  if (!map) initMap();

  try {
    let data = [];
    for (const candidate of searchCandidates) {
      console.log("向API發送請求:", candidate);
      data = await RentMaps.geocode("search", { countrycodes: "tw", q: candidate, limit: "1" });
      if (data && data.length > 0) break;
    }
    console.log("3. 收到 API 資料:", data);

    if (data && data.length > 0) {
      const result = data[0];
      const lat = parseFloat(result.lat);
      const lon = parseFloat(result.lon);
      
      // 更新地圖標記與經緯度顯示框
      updateMarker(lat, lon, true);

      // Reuse search address details and preserve the user's typed address.
      await coordsToAddress(lat, lon, false, result.address);

      // 呼叫 project.js 的函式存檔
      saveAddress(true, null, lat, lon);
      showToast("✅ 成功搜尋到該地址");

    } else {
      let warningMsg = "搜尋不到該地址";
      if (displayAddress.includes("鄰")) warningMsg = "找不到地址，請嘗試去除『鄰』";
      alert(`⚠️ ${warningMsg}`);
      saveAddress(false, warningMsg);
    }
  } catch (error) {
    console.error("地址搜尋失敗:", error);
    alert("⚠️ 網路請求失敗，請檢查網路連線或稍後再試");
    saveAddress(false, "網路連線異常");
  }
});

// 打開地圖彈窗
openBtn.addEventListener("click", () => {
  if (RentMaps.isFile) { alert(RentMaps.startupMessage); return; }
  modal.showModal();

  initMap(); 
  
  // 修正地圖顯示異常
  setTimeout(() => {
    map.invalidateSize();
  }, 100);
});

// 確認選擇按鈕
confirmBtn.addEventListener("click", () => {
if (selectedLatLng) {
    // 1. ✨ 現在才正式把經緯度填入主介面的輸入框
    coordinateDisplay.value = `${selectedLatLng.lat.toFixed(6)}, ${selectedLatLng.lng.toFixed(6)}`;
    // 2. ✨ 現在才發動反向地理編碼，抓取地址文字
    coordsToAddress(selectedLatLng.lat, selectedLatLng.lng);
  }
  closeModal();
});

function closeModal() {
  modal.close();
}

closeBtn.addEventListener("click", closeModal);

// 清除按鈕
clearBtn.addEventListener("click", clearCoordinates);

// 重置按鈕
resetBtn.addEventListener("click", clearCoordinates);
