"""API for Model paper final v3 / Data paper final v1.

Deploy with the NEW rent_predictor_model_final.py and matching joblib.
Keep this file beside the matching predictor and joblib bundle.
This is the stable rent_predict_api.py entry point used by Kaggle.
"""
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal, Optional
import hashlib
import importlib

import numpy as np
import pandas as pd
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

import rent_predictor_model_final as predictor_model
from hazard_strategy_api import router as hazard_strategy_router

EXPECTED_MODEL_VERSION = "Model paper final v3"
EXPECTED_DATA_VERSION = "Data paper final v1"
KAGGLE_LAUNCHER_VERSION = "ver6-V16-final"

class RentInput(BaseModel):
    """Only the native columns accepted by predictor_model_final are allowed."""

    model_config = ConfigDict(populate_by_name=True, extra="forbid", allow_inf_nan=False)

    city: str = Field(alias="縣市")
    district: str = Field(alias="鄉鎮市區")
    building_type: str = Field(alias="建築類型")
    property_type: str = Field(alias="物件類型")
    latitude: float = Field(alias="常見約略地點_x")
    longitude: float = Field(alias="常見約略地點_y")
    deposit_months: Optional[float] = Field(None, alias="押金月數")
    management_fee: Optional[float] = Field(None, alias="月管理費", ge=0)
    management_fee_needed: Optional[Literal[0, 1]] = Field(None, alias="需要管理費？")
    parking_fee_needed: Optional[Literal[0, 1]] = Field(None, alias="需要停車費？")
    floor: float = Field(alias="所在樓層")
    building_height: float = Field(alias="建物樓高")
    area: float = Field(alias="坪數")
    balcony_count: Optional[float] = Field(None, alias="陽台數")
    bathroom_count: Optional[float] = Field(None, alias="衛浴數")
    bedroom_count: Optional[float] = Field(None, alias="房數")
    living_room_count: Optional[float] = Field(None, alias="客廳數")
    identity_restriction: Optional[Literal[0, 1]] = Field(None, alias="有身份限制？")
    gender_limit_present: Optional[Literal[0, 1]] = Field(None, alias="有性別限制？")
    gender_restriction: Optional[Literal["不限", "限男", "限女", "男", "女"]] = Field(None, alias="性別限制")
    cooking_allowed: Optional[Literal[0, 1]] = Field(None, alias="可炊？")
    pets_allowed: Optional[Literal[0, 1]] = Field(None, alias="可寵？")
    property_registration: Optional[Literal[0, 1]] = Field(None, alias="有產權登記？")
    publisher_type: Optional[str] = Field(None, alias="刊登者類型")

    coverage: Literal[0.80, 0.90, 0.95] = 0.90

    extra_electricity: Optional[Literal[0, 1]] = Field(None, alias="額外費用_電費？")
    extra_water: Optional[Literal[0, 1]] = Field(None, alias="額外費用_水費？")
    extra_gas: Optional[Literal[0, 1]] = Field(None, alias="額外費用_瓦斯？")
    extra_internet: Optional[Literal[0, 1]] = Field(None, alias="額外費用_網路？")
    extra_cable: Optional[Literal[0, 1]] = Field(None, alias="額外費用_第四台？")

    furniture_bed: Optional[Literal[0, 1]] = Field(None, alias="提供家具_床？")
    furniture_table: Optional[Literal[0, 1]] = Field(None, alias="提供家具_桌子？")
    furniture_chair: Optional[Literal[0, 1]] = Field(None, alias="提供家具_椅子？")
    furniture_tv: Optional[Literal[0, 1]] = Field(None, alias="提供家具_電視？")
    furniture_water_heater: Optional[Literal[0, 1]] = Field(None, alias="提供家具_熱水器？")
    furniture_air_conditioner: Optional[Literal[0, 1]] = Field(None, alias="提供家具_冷氣？")
    furniture_sofa: Optional[Literal[0, 1]] = Field(None, alias="提供家具_沙發？")
    furniture_washer: Optional[Literal[0, 1]] = Field(None, alias="提供家具_洗衣機？")
    furniture_wardrobe: Optional[Literal[0, 1]] = Field(None, alias="提供家具_衣櫃？")
    furniture_fridge: Optional[Literal[0, 1]] = Field(None, alias="提供家具_冰箱？")
    furniture_internet: Optional[Literal[0, 1]] = Field(None, alias="提供家具_網路？")
    furniture_cable: Optional[Literal[0, 1]] = Field(None, alias="提供家具_第四台？")
    furniture_natural_gas: Optional[Literal[0, 1]] = Field(None, alias="提供家具_天然瓦斯？")


bundle = None
bundle_sha256 = None


def reload_model_runtime() -> None:
    """Load the matched paper-final code and bundle; reject the old final."""
    global predictor_model, bundle, bundle_sha256
    module = importlib.reload(predictor_model)
    if not {"需要管理費？", "有性別限制？"}.issubset(module.NATIVE_INPUT_COLUMNS):
        raise RuntimeError("仍是舊版 predictor.py；請更新為 paper final v3 配套程式。")
    candidate = module.load_bundle()
    if (
        candidate.get("model_version") != EXPECTED_MODEL_VERSION
        or candidate.get("data_version") != EXPECTED_DATA_VERSION
    ):
        raise RuntimeError("請使用 Model paper final v3 / Data paper final v1 的配套 joblib。")
    digest = hashlib.sha256()
    with Path(module.BUNDLE_PATH).open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    predictor_model, bundle, bundle_sha256 = module, candidate, digest.hexdigest()


def model_metadata() -> dict:
    if bundle is None:
        raise RuntimeError("模型尚未載入；請先啟動服務。")
    return {
        "model_version": bundle["model_version"],
        "data_version": bundle["data_version"],
        "schema_version": bundle["schema_version"],
        "cpi_factor": float(bundle["cpi_factor"]),
        "bundle_sha256": bundle_sha256,
        "supported_coverage_levels": [float(v) for v in bundle["supported_coverage_levels"]],
        "quantile_crossing_policy": bundle["quantile_crossing_policy"],
    }


@asynccontextmanager
async def lifespan(app):
    reload_model_runtime()
    yield


app = FastAPI(title="RentPredict Paper Final API", version="3.0", lifespan=lifespan)
app.include_router(hazard_strategy_router)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


def as_model_input(data: RentInput) -> dict:
    """Omit absent flags; preserve explicit null as np.nan.

    The predictor uses COLUMN PRESENCE to decide whether to derive these flags.
    Filling absent flags with null would suppress derivation for the old web form.
    """
    raw = data.model_dump(by_alias=True, exclude={"coverage"})
    for field, alias in (
        ("management_fee_needed", "需要管理費？"),
        ("gender_limit_present", "有性別限制？"),
    ):
        if field not in data.model_fields_set:
            raw.pop(alias, None)
    native_columns = list(predictor_model.NATIVE_INPUT_COLUMNS)
    allowed = set(native_columns)
    required = set()
    if bundle is not None:
        allowed = set(bundle.get("native_input_columns", native_columns))
        required = set(bundle.get("required_input_columns", []))
    unexpected = set(raw) - allowed
    if unexpected:
        raise ValueError(f"API 包含模型不接受的欄位: {sorted(unexpected)}")
    missing = [key for key in required if key not in raw or raw[key] is None]
    if missing:
        raise ValueError(f"缺少必要原生欄位: {sorted(missing)}")
    return {
        key: np.nan if raw[key] is None else raw[key]
        for key in native_columns if key in raw
    }


def prediction_response(row) -> dict:
    """Keep existing rent response keys and unrounded interval semantics."""
    fields = {
        "point_pred_2026": "預測月租金_CPI2026",
        "interval_lower_2026": "預測下界_CPI2026",
        "interval_upper_2026": "預測上界_CPI2026",
        "point_pred_raw": "預測月租金_2023尺度",
        "interval_lower_raw": "預測下界_2023尺度",
        "interval_upper_raw": "預測上界_2023尺度",
    }
    values = {key: float(row[column]) for key, column in fields.items()}
    widths = {
        "interval_width_raw": float(row["預測區間寬度_2023尺度"]),
        "interval_width_2026": float(row["預測區間寬度_CPI2026"]),
    }
    if not all(np.isfinite(v) for v in [*values.values(), *widths.values()]):
        raise RuntimeError("模型回傳非有限租金或區間值。")
    # Evaluate before rounding: crossed endpoints may round to the same integer.
    is_empty = values["interval_lower_raw"] > values["interval_upper_raw"]
    return {
        "status": "success",
        **model_metadata(),
        **{key: int(round(v)) for key, v in values.items()},
        **widths,
        "coverage_level": float(row["coverage_level"]),
        "interval_is_empty": bool(is_empty),
        "interval_status": "empty" if is_empty else "valid",
        "strategy_compatible": bool(
            not is_empty and values["interval_lower_raw"] > 0
            and int(round(values["interval_lower_raw"])) > 0
        ),
    }


@app.get("/health")
def health():
    if bundle is None:
        return JSONResponse(status_code=503, content={"status": "error", "message": "模型尚未載入"})
    return {"status": "ok", **model_metadata()}


@app.post("/predict")
def predict(data: RentInput):
    if bundle is None:
        return JSONResponse(status_code=503, content={"status": "error", "message": "模型尚未載入"})
    try:
        result = predictor_model.predict_rent_with_interval(
            pd.DataFrame([as_model_input(data)]), bundle, coverage=data.coverage
        )
        return prediction_response(result.iloc[0])
    except ValueError as error:
        return JSONResponse(status_code=422, content={"status": "error", "message": str(error)})
    except Exception as error:
        return JSONResponse(status_code=500, content={"status": "error", "message": str(error)})


# Retain notebook server references if this API module is reloaded.
_notebook_server = globals().get("_notebook_server")
_notebook_task = globals().get("_notebook_task")
_notebook_tunnel_url = globals().get("_notebook_tunnel_url")


def start_kaggle_tunnel():
    """Start the API and create/reuse its tunnel without rewriting ngrok credentials."""
    import asyncio
    import os
    from copy import copy
    import nest_asyncio
    import uvicorn
    from pyngrok import conf, ngrok

    global _notebook_server, _notebook_task, _notebook_tunnel_url
    print(f"Kaggle launcher: {KAGGLE_LAUNCHER_VERSION}")
    token = (os.environ.get("NGROK_AUTHTOKEN") or "").strip()
    if not token:
        from kaggle_secrets import UserSecretsClient
        token = (UserSecretsClient().get_secret("NGROK_AUTHTOKEN") or "").strip()
    if not token:
        raise RuntimeError("NGROK_AUTHTOKEN 是空白；請確認 Kaggle Secret 已授權給本 Notebook。")

    # Preserve the caller's ngrok paths/version options without changing its defaults.
    # auth_token is passed at runtime, avoiding the CLI's output-sensitive token writer.
    ngrok_config = copy(conf.get_default())
    ngrok_config.auth_token = token
    nest_asyncio.apply()
    loop = asyncio.get_event_loop()

    async def restart():
        global _notebook_server, _notebook_task
        if _notebook_task is not None and not _notebook_task.done():
            _notebook_server.should_exit = True
            await asyncio.wait_for(asyncio.shield(_notebook_task), timeout=10)
        _notebook_server = uvicorn.Server(
            uvicorn.Config(app, host="127.0.0.1", port=8000, log_level="info")
        )
        _notebook_task = loop.create_task(_notebook_server.serve())
        for _ in range(200):
            if _notebook_task.done():
                await _notebook_task
                raise RuntimeError("API 啟動失敗，請確認模型版本或 8000 port。")
            if _notebook_server.started:
                return
            await asyncio.sleep(0.05)
        _notebook_server.should_exit = True
        raise RuntimeError("API 啟動逾時；請檢查服務日誌。")

    loop.run_until_complete(restart())
    try:
        if _notebook_tunnel_url:
            active_urls = {
                tunnel.public_url
                for tunnel in ngrok.get_tunnels(pyngrok_config=ngrok_config)
            }
            if _notebook_tunnel_url not in active_urls:
                _notebook_tunnel_url = None
        if not _notebook_tunnel_url:
            public_url = ngrok.connect(
                # Explicit scheme works in both tunnel-v2 and endpoint-v3 modes.
                "http://127.0.0.1:8000", proto="http", pyngrok_config=ngrok_config
            ).public_url
            if not isinstance(public_url, str) or not public_url.startswith(("https://", "http://")):
                raise RuntimeError("ngrok 未回傳有效的公開網址。")
            _notebook_tunnel_url = public_url
    except Exception as error:
        _notebook_tunnel_url = None
        detail = str(error).replace(token, "[REDACTED]")
        raise RuntimeError(
            "ngrok 隧道啟動失敗；FastAPI 已在 127.0.0.1:8000 啟動，"
            "但尚未確認公開網址可用。請檢查 ngrok 帳號、網路及隧道狀態。"
            f"原因：{detail}"
        ) from None
    print(f"Prediction API：{_notebook_tunnel_url}/predict")
    print(f"Health：{_notebook_tunnel_url}/health")
    print(f"模型：{model_metadata()}")
    return _notebook_tunnel_url


# Preserve compatibility with existing Kaggle cells that inspect metadata immediately after import.
reload_model_runtime()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)

