// 歷史與收藏共用的安全 LocalStorage 清單工具
function readLocalList(storageKey, options = {}) {
  const { label = "本機資料", validate = () => true } = options;
  try {
    const storedValue = JSON.parse(localStorage.getItem(storageKey) || "[]");
    if (!Array.isArray(storedValue)) return [];
    return storedValue.filter(validate);
  } catch (error) {
    console.warn(`無法讀取${label}，將暫時顯示空清單。`, error);
    return [];
  }
}

function writeLocalList(storageKey, records, options = {}) {
  const { label = "本機資料", limit = 50 } = options;
  try {
    localStorage.setItem(storageKey, JSON.stringify(records.slice(0, limit)));
    return true;
  } catch (error) {
    console.error(`無法儲存${label}。`, error);
    if (typeof showToast === "function") showToast(`⚠️ ${label}儲存失敗`);
    return false;
  }
}

