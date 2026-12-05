from pathlib import Path
import unicodedata
import warnings

import joblib
import numpy as np
import pandas as pd

warnings.filterwarnings("ignore", category=pd.errors.PerformanceWarning)


BASE_DIR = Path(__file__).resolve().parent
BUNDLE_PATH = BASE_DIR / "rent_model_bundle_model_final.joblib"
QUANTILE_CROSSING_POLICY = "raw_quantile_endpoints"

FURNITURE_NAMES = [
    "床",
    "桌子",
    "椅子",
    "電視",
    "熱水器",
    "冷氣",
    "沙發",
    "洗衣機",
    "衣櫃",
    "冰箱",
    "網路",
    "第四台",
    "天然瓦斯",
]
EXTRA_FEE_NAMES = ["電費", "水費", "瓦斯", "網路", "第四台"]
BOOL_COLUMNS = [
    "需要管理費？",
    "需要停車費？",
    *[f"額外費用_{name}？" for name in EXTRA_FEE_NAMES],
    "有身份限制？",
    "有性別限制？",
    "可炊？",
    "可寵？",
    "有產權登記？",
    *[f"提供家具_{name}？" for name in FURNITURE_NAMES],
]
NUMERIC_INPUT_COLUMNS = [
    "常見約略地點_x",
    "常見約略地點_y",
    "押金月數",
    "月管理費",
    "所在樓層",
    "建物樓高",
    "坪數",
    "陽台數",
    "衛浴數",
    "房數",
    "客廳數",
]
NATIVE_INPUT_COLUMNS = [
    "縣市",
    "鄉鎮市區",
    "常見約略地點_x",
    "常見約略地點_y",
    "押金月數",
    "月管理費",
    "需要管理費？",
    "需要停車費？",
    "建築類型",
    "物件類型",
    "所在樓層",
    "建物樓高",
    "坪數",
    "陽台數",
    "衛浴數",
    "房數",
    "客廳數",
    *[f"額外費用_{name}？" for name in EXTRA_FEE_NAMES],
    "有身份限制？",
    "有性別限制？",
    "性別限制",
    "可炊？",
    "可寵？",
    "有產權登記？",
    "刊登者類型",
    *[f"提供家具_{name}？" for name in FURNITURE_NAMES],
]

CATEGORY_ALIASES = {
    "物件類型": {
        "整層": "整層住家",
        "整戶": "整層住家",
        "整層住宅": "整層住家",
        "套房": "獨立套房",
        "獨套": "獨立套房",
        "分套": "分租套房",
        "分租": "分租套房",
    },
    "建築類型": {
        "電梯": "電梯大樓",
        "大樓": "電梯大樓",
        "電梯華廈": "電梯大樓",
        "華廈": "電梯大樓",
        "無電梯公寓": "公寓",
        "透天厝": "透天",
        "透天住宅": "透天",
    },
    "性別限制": {
        "無": "不限",
        "沒有": "不限",
        "皆可": "不限",
        "男女皆可": "不限",
        "女": "限女",
        "女性": "限女",
        "女生": "限女",
        "限女性": "限女",
        "只限女生": "限女",
        "男": "限男",
        "男性": "限男",
        "男生": "限男",
        "限男性": "限男",
        "只限男生": "限男",
    },
    "刊登者類型": {
        "仲介": "房仲",
        "中介": "房仲",
        "房仲業者": "房仲",
        "房東": "屋主",
        "出租人": "屋主",
        "代租人": "代理人",
    },
}


def _clean_text(value):
    if pd.isna(value):
        return None
    text = unicodedata.normalize("NFKC", str(value)).strip()
    text = "".join(text.split()).replace("台", "臺")
    return None if text in {"", "-", "不明", "__MISSING__"} else text


def _training_category_values(bundle, column):
    mappings = bundle.get("target_encoding_maps", {}).get("mappings", {})
    values = mappings.get(column, {})
    return sorted({str(value) for value in values if str(value) not in {"__MISSING__", "nan", "None", ""}})


def _normalize_category_value(value, column, bundle):
    cleaned = _clean_text(value)
    if cleaned is None:
        return np.nan
    cleaned = CATEGORY_ALIASES.get(column, {}).get(cleaned, cleaned)
    allowed = _training_category_values(bundle, column)
    normalized_lookup = {_clean_text(item): item for item in allowed}
    if cleaned in normalized_lookup:
        return normalized_lookup[cleaned]
    if column == "縣市":
        city_values = [
            "臺北市",
            "新北市",
            "桃園市",
            "基隆市",
            "新竹市",
            "新竹縣",
            "宜蘭縣",
            "臺中市",
            "苗栗縣",
            "彰化縣",
            "南投縣",
            "雲林縣",
            "臺南市",
            "高雄市",
            "嘉義市",
            "嘉義縣",
            "屏東縣",
            "花蓮縣",
            "臺東縣",
            "澎湖縣",
            "金門縣",
            "連江縣",
        ]
        if cleaned in city_values:
            return cleaned
        short = cleaned.rstrip("縣市")
        matches = [item for item in allowed + city_values if _clean_text(item).rstrip("縣市") == short]
        matches = sorted(set(matches))
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            raise ValueError(f"縣市「{value}」有多個可能結果，請提供完整名稱: {matches}")
        if not cleaned.endswith(("縣", "市")):
            raise ValueError(f"縣市「{value}」請提供完整縣市名稱。")
    # 合法新類別沿用正式值；target encoding 使用 train 全域平均。
    return cleaned


def _normalize_district_value(value, city, bundle):
    cleaned = _clean_text(value)
    if cleaned is None:
        return np.nan
    city_cleaned = _clean_text(city)
    allowed = _training_category_values(bundle, "鄉鎮市區")
    lookup = {_clean_text(item): item for item in allowed}
    if cleaned in lookup:
        candidate = lookup[cleaned]
        if city_cleaned is not None and not _clean_text(candidate).startswith(city_cleaned):
            raise ValueError(f"鄉鎮市區「{candidate}」不屬於已輸入的縣市「{city}」。")
        return candidate
    matches = []
    for item in allowed:
        formal = _clean_text(item)
        if city_cleaned is not None and not formal.startswith(city_cleaned):
            continue
        local_name = formal[len(city_cleaned) :] if city_cleaned is not None else formal
        local_short = local_name[:-1] if local_name[-1:] in {"區", "鄉", "鎮", "市"} else local_name
        if cleaned in {local_name, local_short}:
            matches.append(item)
    matches = sorted(set(matches))
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        raise ValueError(f"鄉鎮市區「{value}」有多個可能結果，請提供完整名稱: {matches}")
    if city_cleaned is None:
        return cleaned
    if cleaned.startswith(city_cleaned):
        local_name = cleaned[len(city_cleaned) :]
        if local_name and local_name.endswith(("區", "鄉", "鎮", "市")):
            return cleaned
    else:
        other_cities = _training_category_values(bundle, "縣市")
        if any(cleaned.startswith(_clean_text(item)) for item in other_cities if _clean_text(item) != city_cleaned):
            raise ValueError(f"鄉鎮市區「{value}」不屬於已輸入的縣市「{city}」。")
        if cleaned.endswith(("區", "鄉", "鎮", "市")):
            return city_cleaned + cleaned
    raise ValueError(f"鄉鎮市區「{value}」請提供完整名稱，包含區／鄉／鎮／市。")


def normalize_native_input(input_data, bundle):
    frame = _as_frame(input_data, bundle.get("native_input_columns"))
    # 先整理不同值，避免逐列重建類別對照表。
    for column in ["縣市", "物件類型", "建築類型", "性別限制", "刊登者類型"]:
        if column not in frame.columns:
            continue
        cleaned = frame[column].map(_clean_text)
        lookup = {value: _normalize_category_value(value, column, bundle) for value in cleaned.dropna().unique()}
        frame[column] = cleaned.map(lookup)
    if "鄉鎮市區" in frame.columns:
        cleaned = frame["鄉鎮市區"].map(_clean_text)
        city_values = frame["縣市"] if "縣市" in frame.columns else pd.Series(np.nan, index=frame.index)
        pairs = list(zip(city_values.map(_clean_text), cleaned))
        lookup = {}
        for city, district in set(pairs):
            lookup[(city, district)] = _normalize_district_value(district, city, bundle)
        frame["鄉鎮市區"] = [lookup[pair] for pair in pairs]
    return frame


def load_bundle(path=None):
    bundle_path = BUNDLE_PATH if path is None else Path(path)
    if not bundle_path.exists():
        raise FileNotFoundError(f"找不到 bundle: {bundle_path}，請確認 bundle 與部署程式的位置。")
    bundle = joblib.load(bundle_path)
    _validate_bundle(bundle)
    return bundle


def _to_bool_number(value):
    if pd.isna(value):
        return np.nan
    if isinstance(value, (bool, np.bool_)):
        return float(value)
    if isinstance(value, (int, float, np.integer, np.floating)):
        return float(value != 0)
    text = str(value).strip().lower()
    if text in {"是", "y", "yes", "1", "t", "true"}:
        return 1.0
    if text in {"否", "n", "no", "0", "f", "false"}:
        return 0.0
    raise ValueError(f"無法判斷布林輸入值「{value}」，請使用是／否或1／0。")


def _as_frame(input_data, native_columns=None):
    if isinstance(input_data, pd.DataFrame):
        frame = input_data.copy()
    elif isinstance(input_data, dict):
        frame = pd.DataFrame([input_data])
    else:
        raise TypeError("input_data 必須是 dict 或 pandas DataFrame。")
    if len(frame) == 0:
        raise ValueError("輸入資料不可為空。")
    derived = [column for column in frame.columns if str(column).startswith(("衍生_", "CRQR_"))]
    if derived:
        raise ValueError(f"使用者只需輸入原生欄位，不可提供衍生欄位: {derived}")
    allowed = set(NATIVE_INPUT_COLUMNS if native_columns is None else native_columns)
    unknown = [column for column in frame.columns if column not in allowed]
    if unknown:
        raise ValueError(f"包含非正式原生輸入欄位: {unknown}")
    return frame.reset_index(drop=True)


def validate_native_input(input_data, bundle):
    frame = _as_frame(input_data, bundle.get("native_input_columns"))
    required = bundle.get(
        "required_input_columns",
        [
            "縣市",
            "鄉鎮市區",
            "物件類型",
            "建築類型",
            "坪數",
            "所在樓層",
            "建物樓高",
            "常見約略地點_x",
            "常見約略地點_y",
        ]
    )
    missing = [column for column in required if column not in frame.columns or frame[column].isna().any()]
    if missing:
        raise ValueError(f"缺少必要原生欄位: {missing}")
    frame = normalize_native_input(frame, bundle)
    missing = [column for column in required if frame[column].isna().any()]
    if missing:
        raise ValueError(f"缺少必要原生欄位: {missing}")
    for column in ["坪數", "所在樓層", "建物樓高", "常見約略地點_x", "常見約略地點_y"]:
        values = pd.to_numeric(frame[column], errors="coerce")
        if not np.isfinite(values.to_numpy(dtype=float)).all():
            raise ValueError(f"{column} 必須是有限數字。")
    area = pd.to_numeric(frame["坪數"], errors="coerce")
    floor = pd.to_numeric(frame["所在樓層"], errors="coerce")
    height = pd.to_numeric(frame["建物樓高"], errors="coerce")
    latitude = pd.to_numeric(frame["常見約略地點_x"], errors="coerce")
    longitude = pd.to_numeric(frame["常見約略地點_y"], errors="coerce")
    if area.le(2).any():
        raise ValueError("坪數必須大於 2 坪。")
    if floor.lt(0).any() or height.le(0).any():
        raise ValueError("所在樓層不可為負數，建物樓高必須大於 0。")
    if floor.sub(height).gt(10).any():
        raise ValueError("所在樓層高於建物樓高超過 10 層，請確認輸入。")
    if (~latitude.between(20.0, 27.0)).any() or (~longitude.between(117.0, 123.5)).any():
        raise ValueError("座標不在臺灣常見範圍，請確認 x 為緯度、y 為經度。")
    return frame


def build_inference_features(input_data, bundle):
    df = validate_native_input(input_data, bundle).replace("-", np.nan)
    provided_flags = {column: column in df.columns for column in ["需要管理費？", "有性別限制？"]}
    native_columns = list(dict.fromkeys(NATIVE_INPUT_COLUMNS + list(bundle.get("native_input_columns", []))))
    df = df.reindex(columns=native_columns).copy()

    for column in BOOL_COLUMNS:
        df[column] = df[column].map(_to_bool_number).astype(float)
    for column in NUMERIC_INPUT_COLUMNS:
        df[column] = pd.to_numeric(df[column], errors="coerce")
    for column in ["縣市", "鄉鎮市區", "建築類型", "物件類型", "性別限制", "刊登者類型"]:
        df[column] = df[column].replace("不明", np.nan)

    # 原始旗標有提供時保留；未提供才由欄位推導。
    if not provided_flags["有性別限制？"]:
        gender_text = df["性別限制"].astype("object")
        gender_missing = gender_text.isna()
        gender_text = gender_text.fillna("").astype(str).str.strip()
        df["有性別限制？"] = np.where(gender_missing, np.nan, gender_text.ne("不限").astype(float))

    # 推論只做欄位修正與特徵工程；不套用需要真實月租金的訓練樣本刪除規則。
    floor = df["所在樓層"]
    height = df["建物樓高"]
    df.loc[floor.eq(0), "所在樓層"] = np.nan
    floor = df["所在樓層"]
    cap_mask = floor.notna() & height.notna() & floor.gt(height) & floor.sub(height).le(10)
    df.loc[cap_mask, "所在樓層"] = height[cap_mask]
    df["距頂樓層數"] = df["建物樓高"] - df["所在樓層"]

    df.loc[df["陽台數"].gt(5), "陽台數"] = np.nan
    df.loc[df["月管理費"].gt(10000), "月管理費"] = np.nan
    if not provided_flags["需要管理費？"]:
        management_fee = pd.to_numeric(df["月管理費"], errors="coerce")
        df["需要管理費？"] = np.where(management_fee.isna(), np.nan, management_fee.gt(0).astype(float))
    whole_home = df["物件類型"].eq("整層住家")
    for column in ["房數", "客廳數", "衛浴數"]:
        df.loc[whole_home & df[column].eq(0), column] = np.nan
    room_type = df["物件類型"].isin(["獨立套房", "分租套房", "雅房"])
    df.loc[room_type & df["坪數"].gt(30), "坪數"] = np.nan
    df.loc[df["物件類型"].eq("雅房") & df["坪數"].gt(20), "坪數"] = np.nan

    safe_height = df["建物樓高"].replace(0, np.nan)
    df["衍生_樓層_樓層比例"] = df["所在樓層"] / safe_height
    df["衍生_樓層_是否頂樓"] = (df["距頂樓層數"].eq(0) & df["距頂樓層數"].notna()).astype("int8")
    df["衍生_空間_總和"] = df[["房數", "客廳數", "衛浴數", "陽台數"]].sum(axis=1, min_count=1)
    df["衍生_坪數_每房坪數"] = df["坪數"] / df["房數"].replace(0, np.nan)
    df["衍生_坪數_每衛浴坪數"] = df["坪數"] / df["衛浴數"].replace(0, np.nan)
    furniture_columns = [f"提供家具_{name}？" for name in FURNITURE_NAMES]
    extra_fee_columns = [f"額外費用_{name}？" for name in EXTRA_FEE_NAMES]
    df["衍生_家具_提供數量"] = df[furniture_columns].sum(axis=1, min_count=1)
    df["衍生_額外費用_項目數"] = df[extra_fee_columns].sum(axis=1, min_count=1)
    df["衍生_限制_項目數"] = df[["有身份限制？", "有性別限制？", "可炊？", "可寵？"]].sum(axis=1, min_count=1)

    df["衍生_坪數級距"] = pd.cut(
        df["坪數"],
        bins=[0, 5, 7, 10, 15, 20, 30, 45, 80, np.inf],
        labels=["0_5", "5_7", "7_10", "10_15", "15_20", "20_30", "30_45", "45_80", "80_plus"],
        include_lowest=True,
    ).astype("object")
    north = ["臺北市", "新北市", "桃園市", "基隆市", "新竹市", "新竹縣", "宜蘭縣"]
    central = ["臺中市", "苗栗縣", "彰化縣", "南投縣", "雲林縣"]
    south = ["臺南市", "高雄市", "嘉義市", "嘉義縣", "屏東縣"]
    east = ["花蓮縣", "臺東縣"]
    islands = ["澎湖縣", "金門縣", "連江縣"]
    region = pd.Series("其他", index=df.index, dtype="object")
    for values, label in [(north, "北部"), (central, "中部"), (south, "南部"), (east, "東部"), (islands, "離島"),]:
        region[df["縣市"].isin(values)] = label
    df["衍生_區域"] = region
    city_tier = pd.Series("其他縣市", index=df.index, dtype="object")
    city_tier[df["縣市"].isin(["臺北市", "新北市"])] = "雙北"
    city_tier[df["縣市"].isin(["桃園市", "臺中市", "臺南市", "高雄市", "新竹市", "新竹縣"])] = "六都新竹"
    df["衍生_城市等級"] = city_tier
    df["衍生_縣市_物件類型"] = df["縣市"].astype(str) + "_" + df["物件類型"].astype(str)
    df["衍生_縣市_建築類型"] = df["縣市"].astype(str) + "_" + df["建築類型"].astype(str)
    df["衍生_物件_建築類型"] = df["物件類型"].astype(str) + "_" + df["建築類型"].astype(str)
    df["衍生_縣市_坪數級距"] = df["縣市"].astype(str) + "_" + df["衍生_坪數級距"].astype(str)
    df["衍生_物件_坪數級距"] = df["物件類型"].astype(str) + "_" + df["衍生_坪數級距"].astype(str)

    df["衍生_坪數_細級距"] = pd.cut(
        df["坪數"],
        bins=[0, 4, 6, 8, 10, 12, 15, 20, 25, 30, 40, 55, 80, np.inf],
        labels=[
            "0_4",
            "4_6",
            "6_8",
            "8_10",
            "10_12",
            "12_15",
            "15_20",
            "20_25",
            "25_30",
            "30_40",
            "40_55",
            "55_80",
            "80_plus",
        ],
        include_lowest=True,
    ).astype("object")
    df["衍生_城市等級_物件_坪數細"] = (
        df["衍生_城市等級"].astype(str) + "_" + df["物件類型"].astype(str) + "_" + df["衍生_坪數_細級距"].astype(str)
    )
    df["衍生_縣市_坪數細級距"] = df["縣市"].astype(str) + "_" + df["衍生_坪數_細級距"].astype(str)
    df["衍生_鄉鎮_坪數級距"] = df["鄉鎮市區"].astype(str) + "_" + df["衍生_坪數級距"].astype(str)
    df["衍生_縣市_建築_物件"] = (
        df["縣市"].astype(str) + "_" + df["建築類型"].astype(str) + "_" + df["物件類型"].astype(str)
    )
    df["衍生_鄉鎮_物件類型"] = df["鄉鎮市區"].astype(str) + "_" + df["物件類型"].astype(str)

    latitude = pd.to_numeric(df["常見約略地點_x"], errors="coerce")
    longitude = pd.to_numeric(df["常見約略地點_y"], errors="coerce")
    MARKET_CORE_REFERENCE_POINTS = {
        "台北_信義計畫區_台北101": (25.0340, 121.5645),
        "新北_新板特區_板橋車站": (25.0143, 121.4639),
        "桃園_青埔高鐵特區_高鐵桃園站": (25.0138, 121.2142),
        "新竹_竹科關新生活圈": (24.7869, 121.0204),
        "台中_七期新市政中心": (24.1618, 120.6469),
        "台南_南科臺南園區": (23.1020, 120.2830),
        "高雄_前金新興苓雅中心商業區": (22.6248, 120.3015),
    }
    distance_columns = []
    for name, (center_latitude, center_longitude) in MARKET_CORE_REFERENCE_POINTS.items():
        column = f"衍生_距離_{name}"
        df[column] = np.sqrt((latitude - center_latitude) ** 2 + (longitude - center_longitude) ** 2)
        distance_columns.append(column)
    df["衍生_最近主要城市距離"] = df[distance_columns].min(axis=1)

    df["衍生_管理費_每坪"] = df["月管理費"] / df["坪數"].replace(0, np.nan)
    management_fee_bin = pd.cut(
        df["月管理費"],
        bins=[-np.inf, 0, 500, 1000, 2000, 4000, np.inf],
        labels=["0", "1_500", "500_1000", "1000_2000", "2000_4000", "4000_plus"],
    ).astype("object")
    df["衍生_縣市_管理費級距"] = df["縣市"].astype(str) + "_" + management_fee_bin.astype(str)
    df["衍生_物件_管理費級距"] = df["物件類型"].astype(str) + "_" + management_fee_bin.astype(str)
    floor_bin = pd.cut(
        df["所在樓層"], bins=[-1, 1, 3, 6, 10, 20, np.inf], labels=["0_1", "2_3", "4_6", "7_10", "11_20", "20_plus"],
    ).astype("object")
    df["衍生_建築_樓層級距"] = df["建築類型"].astype(str) + "_" + floor_bin.astype(str)
    df["衍生_樓高_log1p"] = np.log1p(df["建物樓高"].clip(lower=0))
    df["衍生_坪數x衛浴數"] = df["坪數"] * df["衛浴數"]
    df["衍生_格局_房廳衛文字"] = (
        df["房數"].fillna(-1).astype(int).astype(str)
        + "房_"
        + df["客廳數"].fillna(-1).astype(int).astype(str)
        + "廳_"
        + df["衛浴數"].fillna(-1).astype(int).astype(str)
        + "衛"
    )
    df["衍生_地點_經緯度乘積"] = latitude * longitude
    df["衍生_地點_經度平方"] = longitude**2
    df["衍生_地點_x_round3"] = latitude.round(3)
    df["衍生_地點_y_round3"] = longitude.round(3)
    df["衍生_地點_grid1_key"] = latitude.round(1).astype(str) + "_" + longitude.round(1).astype(str)
    df["衍生_grid1_物件類型"] = df["衍生_地點_grid1_key"].astype(str) + "_" + df["物件類型"].astype(str)

    center_distance = pd.to_numeric(df["衍生_最近主要城市距離"], errors="coerce")
    df["衍生_最近主要城市距離_log1p"] = np.log1p(center_distance)
    city_distance_bin = pd.cut(
        center_distance,
        bins=[-np.inf, 0.03, 0.07, 0.15, 0.35, np.inf],
        labels=["核心", "近核心", "近郊", "遠郊", "其他"],
    ).astype("object")
    df["衍生_套房城市距離"] = np.where(room_type, center_distance, 0).astype("float32")
    townhouse = df["建築類型"].eq("透天")
    df["衍生_透天城市距離"] = np.where(townhouse, center_distance, 0).astype("float32")
    df["衍生_縣市_物件_城市距離"] = (
        df["縣市"].astype(str) + "_" + df["物件類型"].astype(str) + "_" + city_distance_bin.astype(str)
    )
    df["衍生_城市距離_建築_物件"] = (
        city_distance_bin.astype(str) + "_" + df["建築類型"].astype(str) + "_" + df["物件類型"].astype(str)
    )

    missing_features = [column for column in bundle["feature_columns"] if column not in df.columns]
    if missing_features:
        raise RuntimeError(f"推論特徵工程缺少模型欄位: {missing_features}")
    return df[bundle["feature_columns"]].copy()


def encode_for_model(feature_frame, bundle):
    pieces = []
    numeric = feature_frame[bundle["numeric_columns"]].copy()
    for column in bundle["numeric_columns"]:
        numeric[column] = (
            pd.to_numeric(numeric[column], errors="coerce")
            .replace([np.inf, -np.inf], np.nan)
            .fillna(bundle["numeric_medians"][column])
            .astype("float32")
        )
    pieces.append(numeric.reset_index(drop=True))
    metadata = bundle["target_encoding_maps"]
    encoded_categories = {}
    for column in bundle["target_encoding_columns"]:
        normalized = (
            feature_frame[column].astype("object").where(feature_frame[column].notna(), "__MISSING__").astype(str)
        )
        encoded_categories[f"TE_{column}"] = (
            normalized.map(metadata["mappings"].get(column, {}))
            .fillna(metadata["global_mean"])
            .astype("float32")
            .values
        )
        encoded_categories[f"TE_RAW_{column}"] = (
            normalized.map(metadata["raw_mappings"].get(column, {}))
            .fillna(metadata["global_raw_log_mean"])
            .astype("float32")
            .values
        )
    pieces.append(pd.DataFrame(encoded_categories))
    encoded = pd.concat(pieces, axis=1).astype("float32")
    return encoded[bundle["encoded_feature_columns"]]
def _predict_main(encoded, bundle):
    entry = bundle["main_model"]
    prediction = entry["model"].predict(encoded, num_iteration=entry.get("best_iteration") or None,)
    if entry.get("target") == "log":
        prediction = np.expm1(prediction)
    return np.clip(np.asarray(prediction, dtype=float), 1.0, None)


def _expert_mask(name, frame, prediction, routing):
    object_type = frame[routing["object_type_col"]].astype(str)
    if name == "whole_home_lgbm":
        return object_type.eq(routing["whole_home_label"]).to_numpy()
    if name == "high_rent_lgbm_route":
        return np.asarray(prediction, dtype=float) >= 30000
    if name == "yafang_lgbm_route":
        return object_type.eq(routing["room_like_labels"][2]).to_numpy()
    return np.zeros(len(frame), dtype=bool)


def predict_point(feature_frame, encoded, bundle):
    main_prediction = _predict_main(encoded, bundle)
    prediction = main_prediction.copy()
    routing = bundle["routing"]
    masks = {
        expert["name"]: _expert_mask(expert["name"], feature_frame, main_prediction, routing)
        for expert in bundle["expert_models"]
    }
    for expert in bundle["expert_models"]:
        mask = masks[expert["name"]]
        if not mask.any():
            continue
        expert_prediction = np.clip(
            np.expm1(expert["model"].predict(encoded.loc[mask], num_iteration=expert.get("best_iteration") or None,)),
            1.0,
            None
        )
        weight = float(expert["weight"])
        prediction[mask] = np.clip((1.0 - weight) * prediction[mask] + weight * expert_prediction, 1.0, None)
    return prediction


def build_crqr_features(feature_frame, encoded, point_prediction, bundle):
    # 區間模型只用正式 encoded features，不增加 CRQR 專用訊號。
    feature_order = list(bundle["encoded_feature_columns"])
    if encoded.columns.tolist() != feature_order:
        raise RuntimeError("區間輸入的 encoded feature 順序與 bundle 不一致。")
    if len(feature_frame) != len(encoded) or len(point_prediction) != len(encoded):
        raise RuntimeError("區間輸入的資料列未對齊。")
    interval_order = bundle.get("cqr_encoded_feature_columns", feature_order)
    if list(interval_order) != feature_order:
        raise RuntimeError("區間模型必須只使用原本 encoded features。")
    return encoded[feature_order].copy()
def predict_rent_with_interval(input_data, bundle=None, coverage=0.90):
    if bundle is None:
        bundle = load_bundle()
    else:
        _validate_bundle(bundle)
    coverage, interval_models = _get_crqr_models(bundle, coverage)
    feature_frame = build_inference_features(input_data, bundle)
    encoded = encode_for_model(feature_frame, bundle)
    point_raw = predict_point(feature_frame, encoded, bundle)
    crqr_features = build_crqr_features(feature_frame, encoded, point_raw, bundle)
    residual_lower = np.asarray(interval_models["lower_model"].predict(crqr_features), dtype=float)
    residual_upper = np.asarray(interval_models["upper_model"].predict(crqr_features), dtype=float)
    # 保留分位數模型的原始端點；校準與推論使用同一規則。
    qhat = float(interval_models["qhat"])
    lower_raw = point_raw + residual_lower - qhat
    upper_raw = point_raw + residual_upper + qhat
    # 下界大於上界代表空集合，其區間長度為零；不修正端點。
    width_raw = np.where(lower_raw <= upper_raw, upper_raw - lower_raw, 0.0)
    cpi_factor = float(bundle["cpi_factor"])
    return pd.DataFrame(
        {
            "預測月租金_2023尺度": point_raw,
            "預測下界_2023尺度": lower_raw,
            "預測上界_2023尺度": upper_raw,
            "預測月租金_CPI2026": point_raw * cpi_factor,
            "預測下界_CPI2026": lower_raw * cpi_factor,
            "預測上界_CPI2026": upper_raw * cpi_factor,
            "預測區間寬度_2023尺度": width_raw,
            "預測區間寬度_CPI2026": width_raw * cpi_factor,
            "coverage_level": coverage,
        }
    )


def _validate_bundle(bundle):
    required_keys = {
        "schema_version",
        "model_version",
        "data_version",
        "feature_columns",
        "encoded_feature_columns",
        "numeric_columns",
        "target_encoding_columns",
        "numeric_medians",
        "target_encoding_maps",
        "main_model",
        "expert_models",
        "routing",
        "preprocessing_metadata",
        "basic_input_columns",
        "native_input_columns",
        "required_input_columns",
        "optional_input_columns",
        "cqr_encoded_feature_columns",
        "crqr_models",
        "supported_coverage_levels",
        "quantile_crossing_policy",
        "cpi_factor",
        "cpi_info",
        "interval_feature_mode",
    }
    missing = sorted(required_keys - set(bundle))
    if missing:
        raise ValueError(f"bundle 缺少推論 metadata: {missing}")
    if bundle["schema_version"] != 3:
        raise ValueError("bundle schema_version 必須是 3。")
    if bundle["model_version"] != "Model paper final v3":
        raise ValueError("bundle 模型版本不是 Model paper final v3。")
    if bundle["data_version"] != "Data paper final v1":
        raise ValueError("bundle 資料版本不是 Data paper final v1。")
    if bundle["interval_feature_mode"] != "encoded_only":
        raise ValueError("bundle 區間特徵模式必須是 encoded_only。")
    if list(bundle["cqr_encoded_feature_columns"]) != list(bundle["encoded_feature_columns"]):
        raise ValueError("bundle 區間模型不得包含額外 CRQR 專用特徵。")
    if bundle["quantile_crossing_policy"] != QUANTILE_CROSSING_POLICY:
        raise ValueError(
            "bundle quantile_crossing_policy 必須是 raw_quantile_endpoints；請重新計算 qhat 並重新匯出 bundle。"
        )
    levels = tuple(float(value) for value in bundle["supported_coverage_levels"])
    if set(levels) != {0.80, 0.90, 0.95}:
        raise ValueError("bundle 必須支援 CRQR 80%／90%／95%。")
    entry_keys = {"lower_model", "upper_model", "qhat", "lower_alpha", "upper_alpha", "rank", "n_cal"}
    for coverage in levels:
        _, entry = _get_crqr_models(bundle, coverage)
        missing = sorted(entry_keys - set(entry))
        if missing:
            raise ValueError(f"CRQR {coverage:.0%} 缺少 metadata: {missing}")
        if not np.isfinite(float(entry["qhat"])):
            raise ValueError(f"CRQR {coverage:.0%} qhat 必須是有限數值。")
    if not np.isfinite(float(bundle["cpi_factor"])) or float(bundle["cpi_factor"]) <= 0:
        raise ValueError("bundle CPI factor 必須大於 0 且為有限數值。")


def _get_crqr_models(bundle, coverage):
    requested = float(coverage)
    supported = [float(value) for value in bundle["supported_coverage_levels"]]
    matches = [value for value in supported if np.isclose(requested, value, atol=1e-12, rtol=0.0)]
    if not matches:
        raise ValueError(f"不支援 coverage={coverage}；可使用: {supported}")
    level = matches[0]
    for key, entry in bundle["crqr_models"].items():
        if np.isclose(float(key), level, atol=1e-12, rtol=0.0):
            return level, entry
    raise ValueError(f"bundle 缺少 coverage={level} 的 CRQR models/qhat。")
class RentPredictor:
    def __init__(self, bundle_path=None, bundle=None):
        if bundle is not None and bundle_path is not None:
            raise ValueError("bundle_path 與 bundle 請擇一提供。")
        self.bundle = load_bundle(bundle_path) if bundle is None else bundle
        _validate_bundle(self.bundle)

    def preprocess(self, input_data):
        feature_frame = build_inference_features(input_data, self.bundle)
        return feature_frame, encode_for_model(feature_frame, self.bundle)

    def predict(self, input_data):
        feature_frame, encoded = self.preprocess(input_data)
        point_raw = predict_point(feature_frame, encoded, self.bundle)
        return pd.DataFrame(
            {"預測月租金_2023尺度": point_raw, "預測月租金_CPI2026": point_raw * float(self.bundle["cpi_factor"]),}
        )

    def predict_interval(self, input_data, coverage=0.90):
        return predict_rent_with_interval(input_data, self.bundle, coverage)


def _ask_text(label):
    value = input(f"{label}: ").strip()
    return value if value else np.nan


def _ask_number(label, minimum=None):
    while True:
        text = input(f"{label}: ").strip()
        if not text:
            return np.nan
        value = float(text)
        if minimum is not None and value < minimum:
            print(f"數值不可小於 {minimum}。")
            continue
        return value


def _ask_yes_no(label):
    while True:
        text = input(f"{label} [是/否，可留空]: ").strip().lower()
        if not text:
            return np.nan
        if text in {"是", "y", "yes", "1", "true"}:
            return 1
        if text in {"否", "n", "no", "0", "false"}:
            return 0
        print("請輸入「是」或「否」。")


def _ask_choice(label, options):
    option_text = "／".join(options)
    while True:
        value = _ask_text(f"{label}（{option_text}，可留空）")
        if pd.isna(value):
            return np.nan
        cleaned = _clean_text(value)
        if cleaned in options:
            return cleaned
        print(f"請輸入以下其中一項：{option_text}")


def _parse_list(text):
    if not text.strip():
        return None
    normalized = text.replace("，", ",").replace("、", ",")
    items = {item.strip() for item in normalized.split(",") if item.strip()}
    if items <= {"無", "沒有", "none", "None"}:
        return set()
    return items


def ask_user_input():
    print("請輸入房屋原生欄位；衍生特徵會由程式自動建立。")
    print("常見名稱會在預測前轉成模型訓練時使用的正式值。")

    print("\n[1/6] 地點")
    record = {
        "縣市": _ask_text("縣市，例如臺中市或台中市"),
        "鄉鎮市區": _ask_text("鄉鎮市區，例如大雅區或臺中市大雅區"),
        "常見約略地點_x": _ask_number("房屋約略緯度（市場核心相對距離使用），例如25.033"),
        "常見約略地點_y": _ask_number("房屋約略經度（市場核心相對距離使用），例如121.5654"),
    }

    print("\n[2/6] 房屋類型")
    record.update(
        {
            "物件類型": _ask_choice("物件類型", ["整層住家", "獨立套房", "分租套房", "雅房"]),
            "建築類型": _ask_choice("建築類型", ["電梯大樓", "公寓", "透天"]),
        }
    )

    print("\n[3/6] 空間與樓層")
    record.update(
        {
            "坪數": _ask_number("坪數", minimum=2.01),
            "所在樓層": _ask_number("所在樓層", minimum=0),
            "建物樓高": _ask_number("建物總樓層", minimum=1),
            "陽台數": _ask_number("陽台數", minimum=0),
        }
    )
    record["房數"] = _ask_number("房數", minimum=0)
    record["客廳數"] = _ask_number("客廳數", minimum=0)
    record["衛浴數"] = _ask_number("衛浴數", minimum=0)

    print("\n[4/6] 費用")
    record.update(
        {
            "押金月數": _ask_number("押金月數", minimum=0),
            "月管理費": _ask_number("月管理費", minimum=0),
            "需要停車費？": _ask_yes_no("需要停車費"),
        }
    )

    print("\n[5/6] 租住限制與刊登資訊")
    record.update(
        {
            "有身份限制？": _ask_yes_no("有身份限制"),
            "性別限制": _ask_choice("性別限制", ["不限", "限女", "限男"]),
            "可炊？": _ask_yes_no("可炊"),
            "可寵？": _ask_yes_no("可養寵物"),
            "有產權登記？": _ask_yes_no("有產權登記"),
            "刊登者類型": _ask_choice("刊登者類型", ["房仲", "屋主", "代理人"]),
        }
    )

    print("\n[6/6] 家具與額外費用")
    furniture = _parse_list(input(f"提供家具，以逗號分隔（{','.join(FURNITURE_NAMES)}；可留空）: ").strip())
    extra_fees = _parse_list(input(f"額外費用，以逗號分隔（{','.join(EXTRA_FEE_NAMES)}；可留空）: ").strip())
    unknown_furniture = sorted(furniture - set(FURNITURE_NAMES)) if furniture is not None else []
    unknown_extra_fees = sorted(extra_fees - set(EXTRA_FEE_NAMES)) if extra_fees is not None else []
    if unknown_furniture:
        raise ValueError(f"無法識別的家具項目: {unknown_furniture}")
    if unknown_extra_fees:
        raise ValueError(f"無法識別的額外費用項目: {unknown_extra_fees}")
    for name in FURNITURE_NAMES:
        record[f"提供家具_{name}？"] = np.nan if furniture is None else int(name in furniture)
    for name in EXTRA_FEE_NAMES:
        record[f"額外費用_{name}？"] = np.nan if extra_fees is None else int(name in extra_fees)
    return record


def main():
    predictor = RentPredictor()
    result = predictor.predict_interval(ask_user_input(), coverage=0.90)
    row = result.iloc[0]
    print("\n預測結果（CPI 2026 尺度）")
    print(f"月租金點預測：{row['預測月租金_CPI2026']:,.0f}")
    print(f"預測範圍：{row['預測下界_CPI2026']:,.0f}" f" ～ {row['預測上界_CPI2026']:,.0f}")


if __name__ == "__main__":
    main()
