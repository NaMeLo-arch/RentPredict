// =========================================================================
// 收藏清單側邊欄控制與資料還原模組 (全面支援全新三態晶片牆智慧渲染引擎)
// =========================================================================
const FAVORITES_STORAGE_KEY = "addressFavorites";
const FAVORITES_SCHEMA_VERSION = 3;
const MAX_FAVORITE_RECORDS = 50;

function readFavoriteRecords() {
  return readLocalList(FAVORITES_STORAGE_KEY, {
    label: "收藏紀錄",
    validate: item => item && typeof item.address === "string" && item.address.trim()
  });
}

function writeFavoriteRecords(records) {
  return writeLocalList(FAVORITES_STORAGE_KEY, records, {
    label: "收藏紀錄",
    limit: MAX_FAVORITE_RECORDS
  });
}

function formatFavoriteDate(item) {
  const date = item.createdAt ? new Date(item.createdAt) : new Date(item.time);
  if (!Number.isNaN(date.getTime())) {
    return new Intl.DateTimeFormat("zh-TW", {
      year: "numeric",
      month: "2-digit",
      day: "2-digit"
    }).format(date);
  }
  return String(item.time || "未知日期").trim().split(/\s+/)[0];
}

// 自訂彈出提示防呆機制
function triggerToast(msg) {
  if (typeof showToast === 'function') {
    showToast(msg);
  } else {
    alert(msg);
  }
}

// 加入或取消收藏
function handleHeartClick(checkbox) {
  const address = document.getElementById("location")?.textContent;
  const price = document.getElementById("price")?.textContent;

  if (!address || address === "請輸入地址開始預測" || address === "未知地點") {
    triggerToast("⚠️ 空地址並不會加入收藏喔");
    checkbox.checked = false;
    return;
  }
  
  if (checkbox.checked) {
    if (saveToFavorite(address, price)) {
      triggerToast("⭐ 已加入收藏");
    } else {
      checkbox.checked = false;
    }
  } else {
    const favorites = readFavoriteRecords();
    const newFavs = favorites.filter(item => item.address !== address);
    if (writeFavoriteRecords(newFavs)) triggerToast("⭐ 已取消收藏");
  }
  if (typeof displayFavorites === 'function') displayFavorites();
}

// 更新當前檢視地址的愛心勾選狀態
function updateHeartStatus() {
  const currentAddress = document.getElementById("location")?.textContent;
  const heartCheckbox = document.getElementById("fav-trigger");
  
  if (!heartCheckbox) return;
  if (!currentAddress || currentAddress === "--" || currentAddress === "請輸入地址開始預測") {
    heartCheckbox.checked = false;
    return;
  }
  const favorites = readFavoriteRecords();
  const isBookmarked = favorites.some(item => item.address === currentAddress);
  heartCheckbox.checked = isBookmarked;
}

// 顯示收藏清單側邊欄
function showFavorites() {
  openSidebarPanel("favoritesView", "favoritesTitle");
  displayFavorites();
}

// 讀取當前表單狀態並儲存到 LocalStorage
function saveToFavorite(address, price) {
  const houseImg = document.getElementById("houseImage");
  const currentImgUrl = houseImg ? houseImg.src : "image/fallback.png";
  const stationText = document.getElementById('target-station-name')?.innerText || "";
  const coords = document.getElementById("coordinateDisplay")?.value || "";
  
  // 抓取模型預測區間 dataset
  const intervalDiv = document.getElementById("price-interval");
  const lowerInterval = intervalDiv ? intervalDiv.dataset.lower || "" : "";
  const upperInterval = intervalDiv ? intervalDiv.dataset.upper || "" : "";
  const pointRaw = intervalDiv ? intervalDiv.dataset.pointRaw || "" : "";
  const lowerRaw = intervalDiv ? intervalDiv.dataset.lowerRaw || "" : "";
  const upperRaw = intervalDiv ? intervalDiv.dataset.upperRaw || "" : "";

  if (!address) return false;

  // 通用單一控制項選取器
  const getElementValue = (idOrName) => {
    const el = document.getElementById(idOrName) || 
               document.querySelector(`input[name="${idOrName}"]:checked`) || 
               document.querySelector(`select[name="${idOrName}"]`);
    return el ? el.value.trim() : "";
  };

  const propertyRegChecked = getElementValue("有產權登記") || "";
  const propertyRegText = propertyRegChecked === "1" ? "有" : (propertyRegChecked === "0" ? "無" : "未知");

  // 建立與專案 HTML 欄位 100% 咬合的數據包
  const specs = {
    // 1. 位置區域下拉選單
    city: document.getElementById("citySelect")?.value || "",
    district: document.getElementById("districtSelect")?.value || "",

    // 2. 基本單選與下拉
    building_type: getElementValue("建築類型") || "公寓",
    housing_type: getElementValue("物件類型") || "整層住家",
    contact_type: getElementValue("刊登者類型") || "",
    property_reg: propertyRegText,
    property_reg_value: propertyRegChecked,
    
    // 3. 數字特徵
    area_range: document.getElementById("坪數")?.value || "2",
    layout: document.getElementById("房數")?.value || "0",
    hall_count: document.getElementById("客廳數")?.value || "0",
    bath_count: document.getElementById("衛浴數")?.value || "0",
    floor_level: document.getElementById("所在樓層")?.value || "1",
    house_floors: document.getElementById("建物樓高")?.value || "1",
    balcony_count: document.getElementById("陽台數")?.value || "0",
    deposit_months: document.getElementById("押金月數")?.value || "2",

    // 4. 遍歷抓取所有帶有 data-feature 的三態下拉選單群組值
    extra_fees_list: Array.from(document.querySelectorAll('select[name="extra_fees"]')).map(el => ({
      feature: el.getAttribute('data-feature'),
      value: el.value
    })),
    furniture_list: Array.from(document.querySelectorAll('select[name="furniture"]')).map(el => ({
      feature: el.getAttribute('data-feature'),
      value: el.value
    })),
    
    // 5. 獨立型三態 Select (包含動態觸發生成的內部欄位)
    need_management_value: document.getElementById("need_management")?.value || "",
    mgmt_fee: document.getElementById("月管理費")?.value || "",                     
    need_parking_value: document.getElementById("need_parking")?.value || "",

    identity_limit_value: document.getElementById("有身份限制")?.value || "",
    gender_limit_value: document.getElementById("gender_limit_cb")?.value || "",
    gender_limit_detailed: document.getElementById("gender_limit")?.value || "",   
    cook_value: document.getElementById("可炊")?.value || "",
    pet_value: document.getElementById("可寵")?.value || ""
  };

  const now = new Date();
  const record = {
    schemaVersion: FAVORITES_SCHEMA_VERSION,
    address: address,
    price: String(price).replace(/[^0-9]/g, ''),
    coords: coords,                 
    lowerInterval: lowerInterval,   
    upperInterval: upperInterval,   
    pointRaw: pointRaw,
    lowerRaw: lowerRaw,             
    upperRaw: upperRaw,             
    intervalIsEmpty: intervalDiv?.dataset.intervalIsEmpty === "true",
    coverageLevel: Number(intervalDiv?.dataset.coverage) || 0.90,
    intervalSource: intervalDiv?.dataset.source || "ai",
    specs: specs,
    imageUrl: currentImgUrl, 
    stationText: stationText,
    createdAt: now.toISOString(),
    // 保留舊欄位，讓既有資料匯出或舊版程式仍可辨識。
    time: now.toLocaleString()
  };

  const favorites = readFavoriteRecords();
  const existingIndex = favorites.findIndex(item => item.address === address);
  if (existingIndex !== -1) {
    favorites.splice(existingIndex, 1);
  }

  favorites.unshift(record);
  return writeFavoriteRecords(favorites);
}

// 渲染與顯示 LocalStorage 中的收藏紀錄
function displayFavorites() {
  const favorites = readFavoriteRecords();
  const listContainer = document.getElementById("favoritesList");
  if (!listContainer) return;
  listContainer.replaceChildren();

  if (favorites.length === 0) {
    const emptyMessage = document.createElement("p");
    emptyMessage.className = "favorites-empty";
    emptyMessage.textContent = "目前沒有收藏的房源";
    listContainer.appendChild(emptyMessage);
    return;
  }

  favorites.forEach(item => {
    const li = document.createElement("li");
    li.className = "fav-card";

    const thumbImg = document.createElement("img");
    thumbImg.className = "fav-thumb";
    thumbImg.src = item.imageUrl || "image/fallback.png";
    thumbImg.onerror = () => {
      thumbImg.onerror = null;
      thumbImg.src = "image/fallback.png";
    };

    const infoDiv = document.createElement("div");
    infoDiv.className = "fav-info";
    infoDiv.tabIndex = 0;
    infoDiv.setAttribute("role", "button");
    infoDiv.setAttribute("aria-label", `載入收藏：${item.address}`);
    
    const addrDiv = document.createElement("div");
    addrDiv.className = "fav-address";
    addrDiv.textContent = item.address;
  
    // 點擊收藏卡片還原
    li.addEventListener("click", () => {
      const s = item.specs;
      if (!s) return;
      
      // 還原表單輸入控制項
      syncInputsToForm(s);

      // 還原主看板地址與價格
      const addressInput = document.getElementById("addressInput");
      if (addressInput) addressInput.value = item.address;
      document.getElementById("location").textContent = item.address;
      
      const rawPrice = String(item.price).replace(/[^0-9]/g, '');
      const priceNum = parseInt(rawPrice, 10);
      const formattedPrice = isNaN(priceNum) ? "0" : priceNum.toLocaleString();
      document.getElementById("price").innerHTML = `
        <div class="price-tag">
          <span class="currency">$</span>
          <span class="number">${formattedPrice}</span>
          <span class="unit">元 / 月</span>
        </div>
      `;

      // 還原地理地圖座標
      const coordInput = document.getElementById("coordinateDisplay");
      if (coordInput && item.coords) {
        coordInput.value = item.coords;
      }

      // 更新結果區塊的詳細數據標籤
      renderBasicPropertyDetails({
        buildingType: s.building_type,
        housingType: s.housing_type,
        area: s.area_range,
        rooms: s.layout,
        livingRooms: s.hall_count,
        bathrooms: s.bath_count,
        floor: s.floor_level,
        buildingHeight: s.house_floors,
        balconies: s.balcony_count
      });

      renderPropertyExtras({
        extraFees: s.extra_fees_list,
        furniture: s.furniture_list,
        managementStatus: s.need_management_value,
        managementFee: s.mgmt_fee,
        parkingStatus: s.need_parking_value,
        cookStatus: s.cook_value,
        petStatus: s.pet_value,
        identityStatus: s.identity_limit_value,
        genderStatus: s.gender_limit_value,
        genderDetail: s.gender_limit_detailed,
        propertyRegistration: s.property_reg_value,
        contactType: s.contact_type
      });

      if (item.lowerInterval && item.upperInterval) {
        renderPredictionIntervals({
          lower: item.lowerInterval,
          upper: item.upperInterval,
          point: item.price,
          lowerCpi: item.lowerInterval,
          upperCpi: item.upperInterval,
          pointRaw: item.pointRaw || "",
          lowerRaw: item.lowerRaw || "",
          upperRaw: item.upperRaw || "",
          isEmpty: item.intervalIsEmpty === true,
          coverage: item.coverageLevel
        }, item.intervalSource || "ai");
      } else {
        clearPredictionIntervals();
      }
      clearSavedStrategyRequest("已載入收藏物件，請重新預測以建立這筆物件的策略模擬資料。");

      const stationNameEl = document.getElementById('target-station-name');
      if (stationNameEl) stationNameEl.innerText = item.stationText || "尚無車站資訊";

      const houseImgEl = document.getElementById("houseImage");
      if (houseImgEl && item.imageUrl) houseImgEl.src = item.imageUrl;
      const houseImgCredit = document.getElementById("houseImageCredit");
      if (houseImgCredit) {
        houseImgCredit.hidden = !String(item.imageUrl || "").includes("images.pexels.com");
      }
      
      closeSidebar();
      updateHeartStatus();
    });
    infoDiv.addEventListener("keydown", event => {
      if (event.key !== "Enter" && event.key !== " ") return;
      event.preventDefault();
      li.click();
    });

    const metaDiv = document.createElement("div");
    metaDiv.className = "fav-meta";
    const storedPrice = Number(item.price);
    const priceText = Number.isFinite(storedPrice) ? storedPrice.toLocaleString() : "--";
    metaDiv.textContent = `💰 預測: ${priceText} 元 | 📅 ${formatFavoriteDate(item)}`;

    infoDiv.appendChild(addrDiv);
    infoDiv.appendChild(metaDiv);

    const delBtn = document.createElement("button");
    delBtn.innerHTML = "🗑️";
    delBtn.className = "fav-delete-btn";
    delBtn.onclick = (e) => {
      e.stopPropagation(); 
      deleteFavorite(item.address);
    };

    li.appendChild(thumbImg);
    li.appendChild(infoDiv);
    li.appendChild(delBtn);
    listContainer.appendChild(li);
  });
}

// 內部輔助函式：同步填回主表單的所有 Select/Input/Radio
function syncInputsToForm(specs) {
  if (!specs) return;

  // 1. 優先連動還原位置區域（縣市與鄉鎮市區非同步復歸）
  const cityEl = document.getElementById("citySelect");
  const distEl = document.getElementById("districtSelect");
  if (cityEl && specs.city) {
    cityEl.value = specs.city;
    cityEl.dispatchEvent(new Event('change')); 
    
    // 延遲 80ms 等待 project.js 選單節點渲染完畢後，填入行政區
    setTimeout(() => {
      if (distEl && specs.district) {
        distEl.value = specs.district;
        distEl.dispatchEvent(new Event('change'));
      }
    }, 80);
  }

  // 2. 還原一般數值與標準型下拉選單
  const formMap = {
    '坪數': specs.area_range,
    '房數': specs.layout,
    '客廳數': specs.hall_count,
    '衛浴數': specs.bath_count,
    '所在樓層': specs.floor_level, 
    '建物樓高': specs.house_floors,
    '陽台數': specs.balcony_count,
    '押金月數': specs.deposit_months || 2,
    '刊登者類型': specs.contact_type,
    '有產權登記': specs.property_reg_value
  };

  for (const [id, value] of Object.entries(formMap)) {
    const el = document.getElementById(id);
    if (el) {
      el.value = value;
      el.dispatchEvent(new Event('input'));
      el.dispatchEvent(new Event('change'));
    }
  }

  // 3. 還原單選 Radio 群組 (建築類型、物件類型)
  setRadioChecked("建築類型", specs.building_type);
  setRadioChecked("物件類型", specs.housing_type);

  // 4. 遍歷還原額外費用與家具的三態下拉選單群組 (比對 data-feature)
  if (specs.extra_fees_list) {
    specs.extra_fees_list.forEach(item => {
      const el = document.querySelector(`select[name="extra_fees"][data-feature="${item.feature}"]`);
      if (el) {
        el.value = item.value;
        el.dispatchEvent(new Event('change'));
      }
    });
  }
  if (specs.furniture_list) {
    specs.furniture_list.forEach(item => {
      const el = document.querySelector(`select[name="furniture"][data-feature="${item.feature}"]`);
      if (el) {
        el.value = item.value;
        el.dispatchEvent(new Event('change'));
      }
    });
  }

  // 5. 還原三態選項，同步附加欄位的顯示與停用狀態。
  const singleSelects = {
    "need_management": specs.need_management_value,
    "need_parking": specs.need_parking_value,
    "有身份限制": specs.identity_limit_value,
    "gender_limit_cb": specs.gender_limit_value,
    "可炊": specs.cook_value,
    "可寵": specs.pet_value
  };

  for (const [id, val] of Object.entries(singleSelects)) {
    const el = document.getElementById(id);
    if (el) {
      el.value = val;
      el.dispatchEvent(new Event('change')); 
    }
  }

  // 6. 附加欄位已存在於 HTML，可直接還原。
    // A. 還原月管理費金額數字
    const mgmtInput = document.getElementById("月管理費");
    if (mgmtInput && specs.mgmt_fee !== undefined) {
      mgmtInput.value = specs.mgmt_fee;
      mgmtInput.dispatchEvent(new Event('input'));
    }
    
    // B. 還原詳細性別規範 (限男 / 限女)
    const genderSelect = document.getElementById("gender_limit");
    if (genderSelect && specs.gender_limit_detailed) {
      genderSelect.value = specs.gender_limit_detailed;
      genderSelect.dispatchEvent(new Event('change'));
    }

}

// 輔助設定單一 Radio 是否被勾選
function setRadioChecked(name, value) {
  const radio = document.querySelector(`input[name="${name}"][value="${value}"]`);
  if (radio) {
    radio.checked = true;
    radio.dispatchEvent(new Event('change'));
  }
}

// 刪除單筆紀錄
function deleteFavorite(addressOrIndex) {
  const favorites = readFavoriteRecords();
  const nextFavorites = typeof addressOrIndex === "number"
    ? favorites.filter((_, index) => index !== addressOrIndex)
    : favorites.filter(item => item.address !== addressOrIndex);
  if (writeFavoriteRecords(nextFavorites)) {
    displayFavorites();
    updateHeartStatus();
  }
}

// 清空全部收藏
function clearAllFavorites() {
  const favorites = readFavoriteRecords();
  if (favorites.length === 0) {
    triggerToast("目前沒有任何收藏喔！");
    return; 
  }
  if (confirm("確定要清空所有收藏嗎？此動作無法復原。")) {
    if (writeFavoriteRecords([])) {
      displayFavorites();
      updateHeartStatus();
      triggerToast("已清空所有收藏");
    }
  }
}
