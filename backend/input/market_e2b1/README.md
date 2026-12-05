# 組員交接v2：19城主要模型皆可生成隨機路徑

## 這一版新增什麼

原Linear Trend只有Trend_mean一條均值。v2保留它，另外提供**歷史殘差獨立重抽、3月區塊、6月區塊**三種隨機情境。非常態不再被強行改成Gaussian，但原診斷限制仍保留。其他GBM、SS、ARIMA／AR(1)原抽樣全部保留。

19城主要模型都有可抽樣工作入口：七城Trend預設歷史殘差IID；基隆／新竹縣SS預設SS_latent；其餘依原ARIMA／AR(1)／M4。模型選用沒有改寫，新增的是定價研究用的隨機情境，不是宣告所有市場風險已校準。

**版本為E2-B1，2018-05～2023-12訓練，起點2023-12。h1=2024-01、h12=2024-12、h33=2026-09。沒有使用未來Actual重新估計，不可只改日期宣稱已更新到今日。**

## 給組員的操作

解壓後在本資料夾開啟終端機，安裝NumPy：

```bash
python -m pip install -r requirements.txt
```

直接用目前主要模型抽樣；以臺東為例，primary自動使用Trend歷史殘差：

```bash
python simulate_rent.py --city 19 --scenario primary --horizon 12 --n-paths 5000 --starting-rent 15000 --seed 42 --output results/taitung_iid.npz
```

比較保留區塊內時間順序的情境：

```bash
python simulate_rent.py --city 19 --scenario primary --trend-sampling blocks3 --horizon 12 --n-paths 5000 --starting-rent 15000 --output results/taitung_blocks3.npz
python simulate_rent.py --city 19 --scenario Trend_residual_blocks_6 --horizon 12 --n-paths 5000 --starting-rent 15000 --output results/taitung_blocks6.npz
```

一次輸出19城各5000條：

```bash
python simulate_all_primary.py --output-dir results/all19_iid --horizon 12 --n-paths 5000 --starting-rent 15000 --seed 42
```

批次程式會輸出19個NPZ及index.csv。每城使用不同seed，這只是計算安排，並未估計跨城聯合風險或市場相關。起點租金15000僅範例，實際物件自行給定。輸出拒絕覆蓋既有檔案／批次資料夾。

## 與收益程式串接

```python
from simulate_rent import simulate_primary

r = simulate_primary(19, trend_sampling='iid',
                     horizon=12, n_paths=5000, seed=42,
                     starting_rent=15000)
market_rent_paths = r['rents']        # (5000,13)，含h0
growth_paths = r['multipliers'] - 1  # 累計成長比例
months = r['months']

# asking_rents為13個月的候選開價，由定價程式決定
# relative_price = asking_rents[None,:] / market_rent_paths
# 再連結已估計的Hazard及收益計算。
```

每條path_id在月份間保持一致，不把各月分位數重新拼接。此包提供市場租金參考路徑，尚未實作或宣稱已完成收益最佳化。

## 新增抽樣的規格

- Trend_residual_iid：61個有效月log殘差等權重抽，不要求Gaussian；需要可交換及未來分布穩定等假設。
- Trend_residual_blocks_3／6：抽取完整連續日曆區塊，保留塊內排序，區塊間獨立；不跨來源缺月。3月支持59／61個不同月份，6月54／61，支持減少與排除月份全部列出。
- 三者皆保留原Trend的**算術均值路徑**，不將殘差逐月累加。不同抽樣中位數不一定等於Trend均值。
- 臺東2023-01極端殘差保留；沒有為常態檢定而刪除。
- 主要Trend七城未見raw殘差自相關拒絕，但不代表已證明IID。其他城市Trend比較模型若有自相關，IID不建議當主情境；區塊法也不自動修復非平穩或所有相關。

完整公式、均值校正與限制見[Trend隨機路徑方法](Trend隨機路徑方法.md)。新增抽樣尚未取得獨立OOS長期校準；Q1探索分數只有三個Actual月，不用來挑L或重寫原2023選模。

## 檔案索引

| 檔案 | 作用 |
| --- | --- |
| city_model_selection.csv | 主要模型及新增MC_Default_Scenario |
| primary_model_parameters_E2_B1.csv | 主要模型的原點估參數與SE |
| all_model_parameters_E2_B1.csv | 72個原模型的參數，沒有重估 |
| models/city_XX.json | 參數、條件狀態、原預測、Trend殘差及合法區塊 |
| trend_sampling_diagnostics.csv | 各城Trend非常態／自相關／平穩性限制與主要模型地位 |
| trend_residuals.csv | 68月完整日曆上的原殘差及缺失值 |
| trend_block_support.csv | 區塊支持及不能進入完整區塊的月份 |
| scenario_registry.csv | 原91及新增57個情境的角色、Target及假設 |
| reports/trend_Q1_exploratory_metrics.csv | 新殘差抽樣Q1單月邊際分布探索；未認證時間依賴或尾端 |
| reference/ | 原來源、原預測核對與測試紀錄 |

scenario_registry原NPZ_File仍是舊預先計算路徑的來源索引，本包不含舊NPZ。請用本包程式重新抽樣，無需原專案、pickle、pandas或statsmodels。

## 輸出與驗證

```python
import json, numpy as np
with np.load('results/taitung_iid.npz', allow_pickle=False) as z:
    rents = z['rents']
    multipliers = z['multipliers']
    metadata = json.loads(str(z['metadata_json']))
```

新增Trend情境另有residual_source_calendar_indices，可回查JSON的歷史月份。Trend_mean仍僅一條均值；新Trend_residual_*按n_paths生成隨機路徑。

```bash
python -m unittest discover -s tests -v
```

原72個模型的保存預測、參數及原91情境固定seed小型重播均保持一致。新情境檢查算術均值、塊內相關、日曆缺月、臺東極端值保留、可重現及19城入口。

## 定價研究的限制

Target會區分SS_latent潛在市場與其他observed_proxy。歷史Trend殘差含指數雜訊及模型未解釋成分，不等於已辨認的純市場衝擊。Gaussian模型原限制、SS弱辨識／邊界保留，不加人工波動下限。參數固定，未包含β、動態參數、個別房屋或Hazard估計的不確定性。

基隆／新竹縣SS暫定h1–3、臺中M4暫定h1–6；更長路徑只作條件敏感度。可以比較定價最佳策略對抽樣假設是否敏感，但不能因某模型模擬收益較高，反過來宣稱它是真實或最佳市場模型。
