// 租金分布地圖
let distributeMap = null;
let rentGeojsonLayer = null;

let labelLayer = null; // 新增：專門管理文字標籤的圖層

async function showDistributes() {
    if (RentMaps.isFile) { alert(RentMaps.startupMessage); return; }
    const modal = document.getElementById("distributeModal");
    modal.showModal();

    if (!distributeMap) {
        distributeMap = L.map('distributeMap').setView([23.6, 121], 8);
        RentMaps.baseLayer().addTo(distributeMap);

        // 隨著視角顯示鄉鎮區細節
        distributeMap.on('zoomend', () => {
            if (labelLayer) {
                const currentZoom = distributeMap.getZoom();
                if (currentZoom < 10) {
                    distributeMap.removeLayer(labelLayer);
                } else {
                    distributeMap.addLayer(labelLayer);
                }
            }
        });
    }

    setTimeout(() => {
        distributeMap.invalidateSize();
    }, 100);

    if (rentGeojsonLayer)   distributeMap.removeLayer(rentGeojsonLayer);

    if (labelLayer) distributeMap.removeLayer(labelLayer);
    labelLayer = L.layerGroup(); // 初始化標籤群組
    try {
        const [geoResponse, rentResponse] = await Promise.all([
            fetch('data/TaiwanMap(District).json'),
            fetch('data/taiwan_rental_data.json')
        ]);
        const geoData = await geoResponse.json();
        const rawRentData = await rentResponse.json();

        // --- 核心優化 1：建立快速查找表 ---
        const rentLookup = {};
        rawRentData.forEach(item => {
            if (item.租屋型態與屋齡 === "不分類 不分類") {
                const key = (item.縣市 + item.行政區).replace(/台/g, "臺");
                rentLookup[key] = {
                    p25: item.總價_25分位,
                    p50: item.總價_50分位,
                    p75: item.總價_75分位
                };
            }
        });

        // --- 核心優化 2：一次性將數據注入 GeoJSON 屬性中 ---
        geoData.features.forEach(feature => {
            const props = feature.properties;
            const mapKey = ((props.county || "") + (props.town || "")).replace(/台/g, "臺");
            const data = rentLookup[mapKey];
            if (data) {
                // 地圖渲染仍主要參考中位數 (p50)
                feature.properties.rentPrice = data.p50; 
                // 額外存入其他分位供 Popup 使用
                feature.properties.rentP25 = data.p25;
                feature.properties.rentP75 = data.p75;
            } else {
                feature.properties.rentPrice = 0;
            }
            feature.properties.fullAreaName = mapKey;
        });

        function getColor(price) {
            if (price > 15000) return '#1A4322'; 
            if (price > 12000) return '#2D6A3E';
            if (price > 9000)  return '#40916C';
            if (price > 6000)  return '#74C69D';
            if (price > 3000)  return '#B3FFBF';
            if (price > 0)     return '#D1FFDB';
            // 不公開或無數據 (40筆以下)
            return '#E6F2F2'; 
        }

        // --- 核心優化 3：簡化 style 邏輯，只讀取不計算 ---
        function style(feature) {
            return {
                fillColor: getColor(feature.properties.rentPrice),
                weight: 1,
                opacity: 1,
                color: 'white',
                dashArray: '3',
                fillOpacity: 0.7
            };
        }

        function onEachFeature(feature, layer) {
            const props = feature.properties;
            const price = feature.properties.rentPrice;
            const p25 = props.rentP25;
            const p75 = props.rentP75;
            const townName = props.town || "";
        // --- 修改後的標籤邏輯：名字固定顯示，租金依條件顯示 ---
            const center = layer.getBounds().getCenter();
            
            // 決定租金部分的 HTML (若 <= 0 則回傳空字串)
            const priceHtml = price > 0 
                ? `<span class="price-text">${price}元</span>` 
                : "";

            const textIcon = L.divIcon({
                className: 'plain-rent-label',
                html: `<div>${townName}${priceHtml}</div>`,
                iconSize: [45, 30],
                iconAnchor: [22, 15]
            });

            // 無論有無租金，都將標籤加入圖層
            L.marker(center, { icon: textIcon, interactive: false }).addTo(labelLayer);

            let popupContent = `<strong>${props.fullAreaName}</strong><br/>`;
                if (price > 0) {
                    popupContent += `租金25分位：${p25.toLocaleString()} 元</br>租金中位數：${price.toLocaleString()} 元<br/>租金75分位：${p75.toLocaleString()} 元`;
                } else {
                    popupContent += `無數據(未達40筆資料)`;
                }           
            layer.on({
                mouseover: (e) => {
                    e.target.setStyle({ weight: 3, color: '#666', fillOpacity: 0.9 });
                    e.target.bringToFront();
                },
                mouseout: (e) => {
                    rentGeojsonLayer.resetStyle(e.target);
                },
                click: (e) => {
                    distributeMap.setView(e.target.getBounds().getCenter());
                }
            });
            layer.bindPopup(popupContent);
        }

        rentGeojsonLayer = L.geoJson(geoData, {
            style: style,
            onEachFeature: onEachFeature
        }).addTo(distributeMap);

        // 初始縮放檢查：若一開始就很大就顯示文字
        if (distributeMap.getZoom() >= 10) {
            labelLayer.addTo(distributeMap);
        }

        console.log("租金分布與文字標籤渲染完成");

    } catch (error) {
        console.error("載入失敗:", error);
    }
}

function closeDistributeModal() {
    document.getElementById("distributeModal").close();
}
