// 表單欄位、行政區連動、條件輸入與重設
const citySelect = document.getElementById('citySelect');
const districtSelect = document.getElementById('districtSelect');
let countyData = {};
let pendingDropdownSelection = null;

function applyCityData(data) {
  if (!data || typeof data !== "object" || Array.isArray(data)) {
    throw new TypeError("行政區資料格式不正確");
  }

  countyData = data;
  citySelect.querySelectorAll("option:not(:first-child)").forEach(option => option.remove());

  Object.keys(countyData).forEach(city => {
    const option = document.createElement("option");
    option.value = city;
    option.textContent = city;
    citySelect.appendChild(option);
  });

  if (pendingDropdownSelection) {
    window.syncDropdownsByNames(
      pendingDropdownSelection.city,
      pendingDropdownSelection.district
    );
    pendingDropdownSelection = null;
  }
}

async function initCitySelectors() {
  if (!citySelect || !districtSelect) return;
  if (window.RentMaps?.isFile) {
    citySelect.disabled = true;
    districtSelect.disabled = true;
    return;
  }

  try {
    const response = await fetch("data/city.json", { cache: "no-store" });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    applyCityData(await response.json());
  } catch (error) {
    console.error("行政區資料載入失敗：", error);
    citySelect.disabled = true;
    districtSelect.disabled = true;
  }

  citySelect.addEventListener("change", function() {
    renderDistrictOptions(this.value);
  });
}

/**
 * 提取成共用函式：根據選擇的縣市，渲染鄉鎮區的 Option
 */
function renderDistrictOptions(selectedCity) {
  districtSelect.innerHTML = '<option value="">請選擇鄉鎮市區</option>';
  if (selectedCity && countyData[selectedCity]) {
    districtSelect.disabled = false;
    countyData[selectedCity].forEach(fullDistrictName => {
      const option = document.createElement('option');
      option.value = fullDistrictName;
      option.textContent = fullDistrictName.replace(selectedCity, '');
      districtSelect.appendChild(option);
    });
  } else {
    districtSelect.disabled = true;
  }
}

// 月管理費與性別限制的條件欄位
function setConditionalFieldVisibility(container, isVisible) {
  if (!container) return;
  container.hidden = !isVisible;
  container.querySelectorAll("input, select").forEach(control => {
    control.disabled = !isVisible;
  });
}

const conditionalFields = [
  ["need_management", "mgmt-fee-input-container"],
  ["gender_limit_cb", "gender-limit-container"]
];

function syncConditionalFields() {
  conditionalFields.forEach(([selectId, containerId]) => {
    setConditionalFieldVisibility(document.getElementById(containerId), document.getElementById(selectId).value === "1");
  });
}

function initDynamicFeeInputs() {
  conditionalFields.forEach(([selectId]) => {
    document.getElementById(selectId).addEventListener("change", syncConditionalFields);
  });
  syncConditionalFields();
}

function initFormReset() {
  const form = document.getElementById("section-form");
  document.getElementById("resetFormBtn").addEventListener("click", () => {
    if (!confirm("確定要清空所有填寫的內容嗎？")) return;
    form.reset();
    pendingDropdownSelection = null;
    renderDistrictOptions(citySelect.value);
    syncConditionalFields();
    updateFloorValidation();
    showToast("🧹 表單已成功清空");
  });
}

// Nominatim's administrative field names vary by location.
window.syncDropdownsByAddress = function(address) {
  window.syncDropdownsByNames(
    [address.state, address.county, address.city, address.municipality],
    [address.city_district, address.district, address.borough, address.suburb,
      address.city, address.town, address.village, address.quarter]
  );
};

window.syncDropdownsByNames = function(osmCity, osmDistrict) {
  if (!countyData || !citySelect || !districtSelect) return;

  if (Object.keys(countyData).length === 0) {
    pendingDropdownSelection = { city: osmCity, district: osmDistrict };
    return;
  }

  const normalize = str => String(str || "").trim().replace(/臺/g, "台").replace(/万/g, "萬");
  const targetCities = [].concat(osmCity || []).map(normalize).filter(Boolean);
  const targetDistricts = [].concat(osmDistrict || []).map(normalize).filter(Boolean);

  let matchedCity = "";
  let matchedDistrict = "";

  // 1. 比對縣市
  for (const city in countyData) {
    if (targetCities.some(name => name.includes(normalize(city)))) {
      matchedCity = city;
      break;
    }
  }

  if (matchedCity) {
    citySelect.value = matchedCity;
    
    // 呼叫共用渲染函式渲染行政區 Option
    renderDistrictOptions(matchedCity);

    // 2. 比對並填入鄉鎮區
    for (const fullDist of countyData[matchedCity]) {
      const normShortDist = normalize(fullDist).replace(normalize(matchedCity), "");

      if (targetDistricts.some(name => name.includes(normShortDist))) {
        matchedDistrict = fullDist;
        break;
      }
    }

    if (matchedDistrict) {
      districtSelect.value = matchedDistrict;
    }
  }
};

// =========================================================================
// 🖱️ 三態選單：自動展開外掛（終極零抖動版：強制不換行 + 瞬間排版同步）
// =========================================================================
function initTernarySelectInteractions() {
  const ternarySelects = document.querySelectorAll(".ternary-options .ternary-select");

  ternarySelects.forEach(select => {
    const parentLabel = select.closest("label");
    if (!parentLabel) return;

    const filterRow = select.closest(".filter-row");
    let isPointerSelection = false;

    parentLabel.classList.add("ternary-field");

    // 💡 2. 滑鼠移入：瞬間展開並補足空間
    parentLabel.addEventListener("mouseenter", () => {
      filterRow?.classList.add("has-expanded-select");
      parentLabel.classList.add("is-select-expanded");
      select.classList.add("is-expanded");
      select.size = 3;
    });

    // 提取還原收回邏輯（同步瞬間還原，防震動）
    function shrinkDropdown() {
      select.size = 1;
      filterRow?.classList.remove("has-expanded-select");
      parentLabel.classList.remove("is-select-expanded");
      select.classList.remove("is-expanded");
    }

    // 💡 4. 滑鼠移出整個 Label 區塊：瞬間縮回
    parentLabel.addEventListener("mouseleave", shrinkDropdown);

    // 滑鼠／觸控完成點選時維持原本的自動收合體驗。
    // 鍵盤方向鍵也會觸發 change，因此需分辨輸入方式，避免焦點被意外移走。
    select.addEventListener("pointerdown", () => {
      isPointerSelection = true;
    });

    select.addEventListener("keydown", () => {
      isPointerSelection = false;
    });

    select.addEventListener("change", () => {
      if (!isPointerSelection) return;

      isPointerSelection = false;
      shrinkDropdown();
      select.blur();
    });

    // 使用 Tab 或點擊其他欄位離開時，確保展開樣式完整還原。
    select.addEventListener("blur", () => {
      isPointerSelection = false;
      shrinkDropdown();
    });
  });
}
