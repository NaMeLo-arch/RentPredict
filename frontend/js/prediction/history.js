// 地址搜尋歷史紀錄側邊欄
const HISTORY_STORAGE_KEY = "addressHistory";
const HISTORY_SCHEMA_VERSION = 2;
const MAX_HISTORY_RECORDS = 50;

function parseHistoryCoordinate(value) {
  if (value === null || value === undefined || value === "") return null;
  const coordinate = Number(value);
  return Number.isFinite(coordinate) ? coordinate : null;
}

function isHistorySuccess(value) {
  return value === true || value === 1 || value === "true";
}

function readHistoryRecords() {
  return readLocalList(HISTORY_STORAGE_KEY, {
    label: "地址歷史紀錄",
    validate: item => item && typeof item.address === "string" && item.address.trim()
  });
}

function writeHistoryRecords(records) {
  return writeLocalList(HISTORY_STORAGE_KEY, records, {
    label: "歷史紀錄",
    limit: MAX_HISTORY_RECORDS
  });
}

function showHistory() {
  openSidebarPanel("historyView", "historyTitle");
  displayHistory();
}

function saveAddress(success = true, warning = null, lat = null, lon = null) {
  const input = document.getElementById("addressInput")?.value.trim();
  if (!input) return;

  const latitude = parseHistoryCoordinate(lat);
  const longitude = parseHistoryCoordinate(lon);
  const now = new Date();
  const record = {
    schemaVersion: HISTORY_SCHEMA_VERSION,
    address: input,
    lat: latitude,
    lon: longitude,
    success: Boolean(success),
    warning: warning ? String(warning) : null,
    createdAt: now.toISOString(),
    // 保留舊欄位，讓既有程式或匯出的資料仍可辨識。
    time: now.toLocaleString()
  };

  const history = readHistoryRecords().filter(item => item.address !== input);
  history.unshift(record);
  if (writeHistoryRecords(history)) displayHistory();
}

function formatHistoryTime(item) {
  const parsedDate = item.createdAt ? new Date(item.createdAt) : new Date(item.time);
  if (!Number.isNaN(parsedDate.getTime())) {
    const parts = new Intl.DateTimeFormat("zh-TW", {
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hour12: false
    }).formatToParts(parsedDate);
    const valueOf = type => parts.find(part => part.type === type)?.value || "";
    return {
      date: `${valueOf("year")}/${valueOf("month")}/${valueOf("day")}`,
      time: `${valueOf("hour")}:${valueOf("minute")}`
    };
  }

  const legacyParts = String(item.time || "未知時間").trim().split(/\s+/);
  return {
    date: legacyParts.shift() || "未知日期",
    time: legacyParts.join(" ") || ""
  };
}

function restoreHistoryRecord(item) {
  const addressInput = document.getElementById("addressInput");
  if (addressInput) addressInput.value = item.address;

  const latitude = parseHistoryCoordinate(item.lat);
  const longitude = parseHistoryCoordinate(item.lon);
  if (latitude !== null && longitude !== null) {
    const coordinateDisplay = document.getElementById("coordinateDisplay");
    if (coordinateDisplay) coordinateDisplay.value = `${latitude.toFixed(6)}, ${longitude.toFixed(6)}`;
    if (typeof updateMarker === "function") updateMarker(latitude, longitude);
    if (typeof coordsToAddress === "function") coordsToAddress(latitude, longitude, false);
  } else if (!isHistorySuccess(item.success) && item.warning && typeof showToast === "function") {
    showToast(`⚠️ ${item.warning}`);
  }

  closeSidebar();
}

function createHistoryStatus(item) {
  const status = document.createElement("span");
  const isSuccess = isHistorySuccess(item.success);
  status.className = `history-status-icon ${isSuccess ? "is-success" : "is-error"}`;
  status.textContent = isSuccess ? "✔" : "✖";
  status.setAttribute("aria-label", isSuccess ? "搜尋成功" : "搜尋失敗");
  if (!isSuccess && item.warning) status.title = item.warning;
  return status;
}

function displayHistory() {
  const tbody = document.querySelector("#historyTable tbody");
  if (!tbody) return;
  tbody.replaceChildren();

  const history = readHistoryRecords();
  if (history.length === 0) {
    const row = document.createElement("tr");
    const cell = document.createElement("td");
    cell.colSpan = 4;
    cell.className = "history-empty";
    cell.textContent = "目前沒有地址搜尋紀錄";
    row.appendChild(cell);
    tbody.appendChild(row);
    return;
  }

  history.forEach(item => {
    const row = document.createElement("tr");

    const addressCell = document.createElement("td");
    addressCell.className = "history-address";
    const addressButton = document.createElement("button");
    addressButton.type = "button";
    addressButton.className = "history-address-button";
    addressButton.textContent = item.address;
    addressButton.title = `重新載入：${item.address}`;
    addressButton.addEventListener("click", () => restoreHistoryRecord(item));
    addressCell.appendChild(addressButton);

    const statusCell = document.createElement("td");
    statusCell.className = "history-status";
    statusCell.appendChild(createHistoryStatus(item));

    const timeCell = document.createElement("td");
    timeCell.className = "history-time";
    const formattedTime = formatHistoryTime(item);
    const dateLine = document.createElement("div");
    dateLine.textContent = formattedTime.date;
    const timeLine = document.createElement("div");
    timeLine.textContent = formattedTime.time;
    timeCell.append(dateLine, timeLine);

    const actionCell = document.createElement("td");
    const deleteButton = document.createElement("button");
    deleteButton.type = "button";
    deleteButton.className = "history-delete-button";
    deleteButton.textContent = "🗑️";
    deleteButton.title = `刪除 ${item.address}`;
    deleteButton.setAttribute("aria-label", `刪除 ${item.address}`);
    deleteButton.addEventListener("click", () => deleteHistory(item.address));
    actionCell.appendChild(deleteButton);

    row.append(addressCell, statusCell, timeCell, actionCell);
    tbody.appendChild(row);
  });
}

function deleteHistory(addressOrIndex) {
  const history = readHistoryRecords();
  const nextHistory = typeof addressOrIndex === "number"
    ? history.filter((_, index) => index !== addressOrIndex)
    : history.filter(item => item.address !== addressOrIndex);

  if (writeHistoryRecords(nextHistory)) displayHistory();
}

function clearHistory() {
  const history = readHistoryRecords();
  if (history.length === 0) {
    showToast("📭 目前沒有任何紀錄喔！");
    return;
  }

  if (confirm("確定要清空所有紀錄嗎？此動作無法復原。")) {
    if (writeHistoryRecords([])) {
      displayHistory();
      showToast("🗑️ 已清空所有紀錄");
    }
  }
}
