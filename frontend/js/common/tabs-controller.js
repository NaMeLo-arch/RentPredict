// 預測結果分頁與鍵盤操作
function switchTab(tabId) {
  document.querySelectorAll('.tab-btn[data-tab-target]').forEach(button => {
    const isActive = button.dataset.tabTarget === tabId;
    button.classList.toggle('active', isActive);
    button.setAttribute('aria-selected', String(isActive));
    button.tabIndex = isActive ? 0 : -1;
  });

  document.querySelectorAll('.tab-content[role="tabpanel"]').forEach(content => {
    const isActive = content.id === tabId;
    content.classList.toggle('active', isActive);
    content.hidden = !isActive;
  });
}

function initResultTabs() {
  const tabs = Array.from(document.querySelectorAll('.tab-btn[data-tab-target]'));
  tabs.forEach((tab, index) => {
    tab.addEventListener('click', () => switchTab(tab.dataset.tabTarget));
    tab.addEventListener('keydown', event => {
      let nextIndex = null;
      if (event.key === 'ArrowRight') nextIndex = (index + 1) % tabs.length;
      if (event.key === 'ArrowLeft') nextIndex = (index - 1 + tabs.length) % tabs.length;
      if (event.key === 'Home') nextIndex = 0;
      if (event.key === 'End') nextIndex = tabs.length - 1;
      if (nextIndex === null) return;

      event.preventDefault();
      const nextTab = tabs[nextIndex];
      switchTab(nextTab.dataset.tabTarget);
      nextTab.focus();
    });
  });

  const activeTab = tabs.find(tab => tab.classList.contains('active')) || tabs[0];
  if (activeTab) switchTab(activeTab.dataset.tabTarget);
}
