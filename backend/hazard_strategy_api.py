"""Background jobs and cached results for the final V16.3 Hazard runtime."""

from __future__ import annotations

import hashlib
import json
import os
import threading
import uuid
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal, Optional

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator

from hazard_runtime_v16 import DEFAULT_PARAMETER_DIR, HazardRuntimeV16


class StrategySimulationRequest(BaseModel):
    """ML raw-scale predictions and final V16.3 execution settings."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    property_id: str = Field(min_length=1, max_length=120)
    city_code: int
    city_name: Optional[str] = None
    property_type: Literal["整層住家", "獨立套房", "分租套房", "雅房"] | None = None
    point_rent_2023: float = Field(gt=0)
    lower_rent_2023: float = Field(gt=0)
    upper_rent_2023: float = Field(gt=0)
    point_rent_display: Optional[float] = Field(default=None, gt=0)
    lower_rent_display: Optional[float] = Field(default=None, gt=0)
    upper_rent_display: Optional[float] = Field(default=None, gt=0)
    display_scale_factor: float = Field(default=1.0, gt=0)
    coverage: Literal[0.80, 0.90, 0.95] = 0.90
    model_version: str = Field(default="CRQR-output", max_length=120)
    run_mode: Literal["quick", "web", "report"] = "web"

    @model_validator(mode="after")
    def valid_interval(self):
        if not self.property_id.strip():
            raise ValueError("property_id 不可為空白。")
        if not self.lower_rent_2023 <= self.point_rent_2023 <= self.upper_rent_2023:
            raise ValueError("必須滿足 0 < lower <= point <= upper（2023 尺度）。")
        return self


router = APIRouter(prefix="/strategy", tags=["rental-strategy"])
PARAMETER_DIR = Path(
    os.environ.get("HAZARD_V16_DIR", str(DEFAULT_PARAMETER_DIR))
).expanduser().resolve()

hazard_runtime: HazardRuntimeV16 | None = None
hazard_runtime_error: str | None = None
simulation_lock = threading.BoundedSemaphore(value=1)
state_lock = threading.RLock()
job_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="hazard-v16")
result_cache: OrderedDict[str, dict[str, Any]] = OrderedDict()
simulation_jobs: dict[str, dict[str, Any]] = {}
job_by_cache_key: dict[str, str] = {}
MAX_CACHED_RESULTS = max(1, int(os.environ.get("HAZARD_RESULT_CACHE_SIZE", "12")))


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def request_payload(data: StrategySimulationRequest) -> dict[str, Any]:
    return data.model_dump(mode="json")


def request_cache_key(payload: dict[str, Any]) -> str:
    identity = {"parameter_version": hazard_runtime.params.version if hazard_runtime else None, "request": payload}
    serialized = json.dumps(identity, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def apply_exact_display_values(
    result: dict[str, Any], data: StrategySimulationRequest
) -> dict[str, Any]:
    """Use the prediction API's final rounded values for presentation only."""
    exact_values = {
        "point_display": data.point_rent_display,
        "lower_display": data.lower_rent_display,
        "upper_display": data.upper_rent_display,
    }
    if all(value is None for value in exact_values.values()):
        return result

    prediction = dict(result.get("prediction") or {})
    for key, value in exact_values.items():
        if value is not None:
            prediction[key] = value
    return {**result, "prediction": prediction}


def store_cached_result(cache_key: str, result: dict[str, Any]) -> None:
    with state_lock:
        result_cache[cache_key] = result
        result_cache.move_to_end(cache_key)
        while len(result_cache) > MAX_CACHED_RESULTS:
            expired_key, _ = result_cache.popitem(last=False)
            expired_job_id = job_by_cache_key.get(expired_key)
            if expired_job_id and simulation_jobs.get(expired_job_id, {}).get("status") == "completed":
                simulation_jobs[expired_job_id].update(
                    status="expired",
                    message="這項較早的快取已清除，請重新執行模擬。",
                )
                job_by_cache_key.pop(expired_key, None)


def public_job(job: dict[str, Any], *, include_result: bool = True) -> dict[str, Any]:
    response = {
        key: job.get(key)
        for key in (
            "job_id", "status", "run_mode", "property_id", "created_at",
            "started_at", "finished_at", "cached", "message"
        )
    }
    response["status_url"] = f"/strategy/jobs/{job['job_id']}"
    if include_result and job.get("status") == "completed":
        cached_result = result_cache.get(job["cache_key"])
        if cached_result is not None:
            response["result"] = cached_result
    return response


def run_simulation_job(job_id: str, payload: dict[str, Any]) -> None:
    cache_key = request_cache_key(payload)
    simulation_lock.acquire()
    try:
        with state_lock:
            job = simulation_jobs[job_id]
            job.update(
                status="running",
                started_at=utc_now(),
                message="Hazard 模擬正在後端執行。",
            )
        data = StrategySimulationRequest.model_validate(payload)
        result = hazard_runtime.simulate_strategy(
            request_payload(data), run_mode=data.run_mode
        )
        result = apply_exact_display_values(result, data)
        store_cached_result(cache_key, result)
        with state_lock:
            simulation_jobs[job_id].update(
                status="completed",
                finished_at=utc_now(),
                cached=False,
                message="模擬完成，結果已保留於後端快取。",
            )
    except Exception as error:
        with state_lock:
            simulation_jobs[job_id].update(
                status="failed",
                finished_at=utc_now(),
                message=str(error),
            )
            if job_by_cache_key.get(cache_key) == job_id:
                job_by_cache_key.pop(cache_key, None)
    finally:
        simulation_lock.release()


def initialize_hazard_runtime() -> None:
    """Load and verify both final Hazard and E2-B1 packages at startup."""
    global hazard_runtime, hazard_runtime_error
    try:
        hazard_runtime = HazardRuntimeV16(PARAMETER_DIR)
        hazard_runtime_error = None
    except Exception as error:  # The prediction API must still be able to report this failure.
        hazard_runtime = None
        hazard_runtime_error = str(error)


initialize_hazard_runtime()


@router.get("/health")
def strategy_health():
    missing_files = HazardRuntimeV16.missing_files(PARAMETER_DIR)
    if hazard_runtime is None:
        return JSONResponse(
            status_code=503,
            content={
                "status": "unavailable",
                "message": hazard_runtime_error or "Hazard Runtime 尚未載入。",
                "parameter_dir": str(PARAMETER_DIR),
                "missing_files": missing_files,
            },
        )
    with state_lock:
        job_counts = {
            status: sum(job.get("status") == status for job in simulation_jobs.values())
            for status in ("queued", "running", "completed", "failed")
        }
        cached_results = len(result_cache)
    return {
        **hazard_runtime.health(),
        "default_web_mode": "web",
        "available_modes": ["quick", "web", "report"],
        "background_jobs": job_counts,
        "cached_results": cached_results,
        "cache_capacity": MAX_CACHED_RESULTS,
    }


@router.post("/jobs")
def create_strategy_job(data: StrategySimulationRequest):
    """Create or reconnect to one background simulation, deduplicated by input and mode."""
    if hazard_runtime is None:
        return JSONResponse(
            status_code=503,
            content={
                "status": "unavailable",
                "message": hazard_runtime_error or "Hazard Runtime 尚未載入。",
                "missing_files": HazardRuntimeV16.missing_files(PARAMETER_DIR),
            },
        )

    payload = request_payload(data)
    cache_key = request_cache_key(payload)
    with state_lock:
        existing_job_id = job_by_cache_key.get(cache_key)
        existing_job = simulation_jobs.get(existing_job_id) if existing_job_id else None

        if cache_key in result_cache:
            result_cache.move_to_end(cache_key)
            if not existing_job:
                existing_job_id = uuid.uuid4().hex
                now = utc_now()
                existing_job = {
                    "job_id": existing_job_id,
                    "cache_key": cache_key,
                    "status": "completed",
                    "run_mode": data.run_mode,
                    "property_id": data.property_id,
                    "created_at": now,
                    "started_at": now,
                    "finished_at": now,
                    "cached": True,
                    "message": "已讀取後端快取結果。",
                }
                simulation_jobs[existing_job_id] = existing_job
                job_by_cache_key[cache_key] = existing_job_id
            else:
                existing_job["cached"] = True
                existing_job["message"] = "已讀取後端快取結果。"
            return public_job(existing_job)

        if existing_job and existing_job.get("status") in {"queued", "running"}:
            existing_job["cached"] = False
            existing_job["message"] = (
                "模擬正在後端執行。"
                if existing_job["status"] == "running"
                else "模擬已加入後端排程。"
            )
            return JSONResponse(status_code=202, content=public_job(existing_job, include_result=False))

        job_id = uuid.uuid4().hex
        job = {
            "job_id": job_id,
            "cache_key": cache_key,
            "status": "queued",
            "run_mode": data.run_mode,
            "property_id": data.property_id,
            "created_at": utc_now(),
            "started_at": None,
            "finished_at": None,
            "cached": False,
            "message": "模擬已加入後端排程。",
        }
        simulation_jobs[job_id] = job
        job_by_cache_key[cache_key] = job_id

    try:
        job_executor.submit(run_simulation_job, job_id, payload)
    except Exception as error:
        with state_lock:
            job.update(status="failed", finished_at=utc_now(), message=str(error))
            job_by_cache_key.pop(cache_key, None)
        return JSONResponse(status_code=500, content=public_job(job, include_result=False))
    return JSONResponse(status_code=202, content=public_job(job, include_result=False))


@router.get("/jobs/{job_id}")
def strategy_job_status(job_id: str):
    """Return queued/running/completed state and the cached result when ready."""
    with state_lock:
        job = simulation_jobs.get(job_id)
        if not job:
            return JSONResponse(
                status_code=404,
                content={"status": "not_found", "message": "找不到這項模擬任務。"},
            )
        response = public_job(job)
    return response


@router.post("/simulate")
def strategy_simulate(data: StrategySimulationRequest):
    if hazard_runtime is None:
        return JSONResponse(
            status_code=503,
            content={
                "status": "unavailable",
                "message": hazard_runtime_error or "Hazard Runtime 尚未載入。",
                "missing_files": HazardRuntimeV16.missing_files(PARAMETER_DIR),
            },
        )
    payload = request_payload(data)
    cache_key = request_cache_key(payload)
    with state_lock:
        cached_result = result_cache.get(cache_key)
        if cached_result is not None:
            result_cache.move_to_end(cache_key)
            return cached_result
    if not simulation_lock.acquire(blocking=False):
        return JSONResponse(
            status_code=429,
            content={
                "status": "busy",
                "message": "Hazard 模擬器正在處理另一個案例，請稍後再試。",
            },
        )
    try:
        result = hazard_runtime.simulate_strategy(
            request_payload(data), run_mode=data.run_mode
        )
        result = apply_exact_display_values(result, data)
        store_cached_result(cache_key, result)
        return result
    except ValueError as error:
        return JSONResponse(
            status_code=422,
            content={"status": "invalid_request", "message": str(error)},
        )
    except Exception as error:
        return JSONResponse(
            status_code=500,
            content={"status": "error", "message": str(error)},
        )
    finally:
        simulation_lock.release()
