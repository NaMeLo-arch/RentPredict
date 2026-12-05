// 導覽提示
// 1. 初始化 Driver
document.addEventListener('DOMContentLoaded', () => {
  const mainDriver = window.driver.js.driver({
    showProgress: true, // 顯示第幾步 (例如 1/3)
    allowClose: true,  // 允許點擊遮罩或按 X 關閉
    nextBtnText: '下一步',
    prevBtnText: '上一步',
    doneBtnText: '完成教學',
  });

  mainDriver.setSteps([
    { 
      element: '#addressInput', // 指向你的輸入框 ID
      popover: { 
        title: '第一步：輸入地址', 
        description: '請輸入您想查詢的房屋地址。', 
        side: "bottom", 
        align: 'start'
      } 
    },
    { 
      element: '#searchBtn', 
      popover: { 
        title: '第二步：點擊搜尋', 
        description: '點擊後，地圖會自動跳轉到該位置，並在下方顯示經緯度座標。', 
        side: "left" 
      } 
    },
    { 
      element: '#openMapBtn', 
      popover: { 
        title: '第三步：地圖搜尋', 
        description: '透過在地圖上標記位置，會自動回傳地址及經緯度座標。', 
        side: "left" 
      } 
    },
    { 
      element: '.section-form', 
      popover: { 
        title: '第四步：勾選物件狀態', 
        description: '請根據您的物件，勾選對應的狀態。', 
        side: "top" 
      } 
    },
    { 
      element: '#Predict-button', 
      popover: { 
        title: '第五步：預測租金', 
        description: '點擊後，模型會根據您的物件狀態預測租金，並將結果顯示在下方預測欄。', 
        side: "top" 
      } 
    },
    { 
      element: '#result-tab', 
      popover: { 
        title: '查看預測結果', 
        description: '這裡會顯示您的物件預測租金和各項指標。', 
        side: "top" 
      } 
    },
    { 
      element: '.heart-icon', 
      popover: { 
        title: '點擊愛心', 
        description: '加入收藏清單。', 
        side: "left" 
      }
    },
    { 
      element: '#street-tab', 
      popover: { 
        title: 'Google地圖導覽', 
        description: '可以開啟Google地圖，並自動導引至該座標位置。', 
        side: "top" 
      },
        onHighlightStarted: () => {
            switchTab('street-tab');
        }
    },
    { 
      element: '.life-analysis-content', 
      popover: { 
        title: '生活機能分析', 
        description: '自動分析該物件周遭300m的生活機能，如:超商、餐廳、醫院等。', 
        side: "right" 
      },
        onHighlightStarted: () => {
            switchTab('life-tab');
        }
    },
    { 
      element: '#historyBtn', 
      popover: { 
        title: '歷史紀錄', 
        description: '搜尋地址後，不論搜尋成功與否都會在此處顯示。', 
        side: "left" 
      }
    },
     { 
      element: '#favoriteBtn', 
      popover: { 
        title: '收藏紀錄', 
        description: '這裡可以顯示您的收藏物件。', 
        side: "left" 
      }
    },
    { 
      element: '#rent-distributeBtn', 
      popover: { 
        title: '租金分布', 
        description: '根據內政部國土管理署「300 億元中央擴大租金補貼專案計畫」114年09月有效租賃契約資料，繪製各個行政區的租金中位數，可供使用者參考。', 
        side: "left" 
      }
    },
    { 
      element: '#start-guide', 
      popover: { 
        title: '導覽提示', 
        description: '點此可以重新瀏覽導覽提示。', 
        side: "left" 
      } 
    }
  ]);
  
  // 3. 啟動導覽
  document.getElementById('start-guide-btn').addEventListener('click', () => {
    mainDriver.drive();
  });
  document.getElementById('start-guide').addEventListener('click', () => {
    mainDriver.drive();
});
});
