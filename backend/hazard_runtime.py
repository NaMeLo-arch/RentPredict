"""Reusable V15 Hazard strategy simulation runtime.

This module is the service-safe extraction of the teammate's Colab/local
simulator.  It intentionally contains no IPython display, plotting, output
folders, CSV exports, or work performed at import time.  ``HazardRuntime``
loads the seven accepted V15 parameter files once and each simulation keeps
all request-specific state in local variables.
"""

from __future__ import annotations

import calendar
import json
import math
import threading
from dataclasses import dataclass
from datetime import date, datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import pandas as pd
from scipy.interpolate import RegularGridInterpolator


CITY_NAME_MAP = {
    0: "南投縣", 5: "嘉義市", 6: "嘉義縣", 7: "基隆市", 8: "宜蘭縣",
    9: "屏東縣", 10: "彰化縣", 11: "新北市", 12: "新竹市",
    13: "新竹縣", 14: "桃園市", 15: "澎湖縣", 16: "臺中市",
    17: "臺北市", 18: "臺南市", 19: "臺東縣", 20: "花蓮縣",
    21: "苗栗縣", 23: "金門縣", 24: "雲林縣", 25: "高雄市",
}

GBM_ROWS = [
    (0, "南投縣", 0.005083, 0.078988, 57, 122.983048),
    (5, "嘉義市", 0.003912, 0.041275, 57, 128.472098),
    (6, "嘉義縣", 0.001717, 0.091929, 57, 117.865915),
    (7, "基隆市", 0.004769, 0.038531, 57, 123.588137),
    (8, "宜蘭縣", 0.004381, 0.045229, 57, 118.578975),
    (9, "屏東縣", 0.007831, 0.043657, 57, 135.788233),
    (10, "彰化縣", 0.004845, 0.051118, 57, 130.119514),
    (11, "新北市", 0.004199, 0.011572, 57, 125.559173),
    (12, "新竹市", 0.005802, 0.023465, 57, 141.786132),
    (13, "新竹縣", 0.006158, 0.022617, 57, 147.160912),
    (14, "桃園市", 0.004387, 0.012775, 57, 132.499630),
    (15, "澎湖縣", -0.010398, 0.350599, 23, 109.033455),
    (16, "臺中市", 0.003473, 0.008337, 57, 123.758607),
    (17, "臺北市", 0.002481, 0.014337, 57, 113.449301),
    (18, "臺南市", 0.004027, 0.016904, 57, 134.100489),
    (19, "臺東縣", 0.003721, 0.084802, 57, 120.701384),
    (20, "花蓮縣", 0.007156, 0.045234, 57, 129.131117),
    (21, "苗栗縣", 0.004152, 0.037605, 57, 137.472842),
    (23, "金門縣", 0.007442, 0.479290, 49, 99.166459),
    (24, "雲林縣", 0.005785, 0.064830, 57, 129.641153),
    (25, "高雄市", 0.005115, 0.018528, 57, 129.227140),
]
GBM_TABLE = pd.DataFrame(
    GBM_ROWS,
    columns=["city_code", "city_name", "mu", "sigma", "n_returns", "last_hpi"],
)
GBM_TABLE["quality_flag"] = np.where(
    (GBM_TABLE["n_returns"] >= 48) & (GBM_TABLE["sigma"] <= 0.15),
    "standard",
    "high_uncertainty",
)

DURATION_BANDS = [
    (1, 7, "d01_07"), (8, 14, "d08_14"), (15, 21, "d15_21"),
    (22, 28, "d22_28"), (29, 30, "d29_30"),
    (31, 33, "d31_33_expiry"), (34, 45, "d34_45"),
    (46, 60, "d46_60"), (61, 90, "d61_90"), (91, 120, "d91_120"),
]
BAND_TO_INDEX = {label: index for index, (_, _, label) in enumerate(DURATION_BANDS)}

RUN_PROFILES = {
    "quick": {"n_replications": 200, "n_cycles": 10, "p_step": 0.05},
    "final": {"n_replications": 1000, "n_cycles": 10, "p_step": 0.02},
    "intensive": {"n_replications": 2000, "n_cycles": 10, "p_step": 0.01},
}


@dataclass(frozen=True)
class PredictionInput:
    property_id: str
    city_code: int
    city_name: str
    point_rent_2023: float
    lower_rent_2023: float
    upper_rent_2023: float
    display_scale_factor: float = 1.0
    coverage: float = 0.90
    model_version: str = "CRQR-output"

    def __post_init__(self) -> None:
        if not self.property_id.strip():
            raise ValueError("property_id 不可為空白。")
        if self.city_code not in CITY_NAME_MAP:
            raise ValueError(f"Hazard GBM 沒有 city_code={self.city_code}。")
        if self.city_name != CITY_NAME_MAP[self.city_code]:
            raise ValueError(
                f"city_code={self.city_code} 應對應 {CITY_NAME_MAP[self.city_code]}，"
                f"不是 {self.city_name}。"
            )
        if not (0 < self.lower_rent_2023 <= self.point_rent_2023 <= self.upper_rent_2023):
            raise ValueError("必須滿足 0 < lower <= point <= upper。")
        if not np.isfinite(self.display_scale_factor) or self.display_scale_factor <= 0:
            raise ValueError("display_scale_factor 必須為有限正值。")
        if not 0 < self.coverage < 1:
            raise ValueError("coverage 必須介於 0 與 1。")

    @classmethod
    def from_mapping(cls, payload: Mapping[str, Any]) -> "PredictionInput":
        return cls(
            property_id=str(payload["property_id"]),
            city_code=int(payload["city_code"]),
            city_name=str(payload.get("city_name") or CITY_NAME_MAP[int(payload["city_code"])]),
            point_rent_2023=float(payload["point_rent_2023"]),
            lower_rent_2023=float(payload["lower_rent_2023"]),
            upper_rent_2023=float(payload["upper_rent_2023"]),
            display_scale_factor=float(payload.get("display_scale_factor", 1.0)),
            coverage=float(payload.get("coverage", 0.90)),
            model_version=str(payload.get("model_version", "CRQR-output")),
        )

    @property
    def point_rent_display(self) -> float:
        return self.point_rent_2023 * self.display_scale_factor

    @property
    def lower_rent_display(self) -> float:
        return self.lower_rent_2023 * self.display_scale_factor

    @property
    def upper_rent_display(self) -> float:
        return self.upper_rent_2023 * self.display_scale_factor


@dataclass(frozen=True)
class SimulationConfig:
    n_replications: int
    n_cycles: int
    lease_days: int = 365
    listing_support_days: int = 120
    economic_failure_cutoff_days: int = 730
    p_min: float = 0.75
    p_max: float = 1.60
    p_step: float = 0.05
    f0_method: str = "triangular"
    start_date_mode: str = "uniform_calendar"
    fixed_start_date: str = "2025-01-15"
    tail_mode: str = "carry_last_band"
    tail_half_life_days: float = 180.0
    calibration_scenario: str = "base"
    owner_monthly_cost_occupied: float = 0.0
    vacancy_cost_per_day: float = 0.0
    turnover_cost_per_success: float = 0.0
    max_model_out_of_support_share: float = 0.01
    moderate_model_out_of_support_share: float = 0.10
    max_allowed_confirmed_increase: float = 0.005
    revenue_plateau_ratio: float = 0.99
    seed: int = 20260906

    def __post_init__(self) -> None:
        if min(
            self.n_replications,
            self.n_cycles,
            self.lease_days,
            self.listing_support_days,
            self.economic_failure_cutoff_days,
        ) <= 0:
            raise ValueError("replications、cycles 與天數都必須為正。")
        if self.economic_failure_cutoff_days < self.listing_support_days:
            raise ValueError("cutoff 不可短於 V15 的 120 日支持期。")
        if not (0 < self.p_min < 1 < self.p_max and self.p_step > 0):
            raise ValueError("p 搜尋範圍必須涵蓋 1。")
        if self.f0_method not in {"triangular", "uniform", "point"}:
            raise ValueError("f0_method 無效。")
        if self.start_date_mode not in {"uniform_calendar", "fixed"}:
            raise ValueError("start_date_mode 無效。")
        if self.tail_mode not in {"carry_last_band", "exponential_decay", "zero_after_support"}:
            raise ValueError("tail_mode 無效。")
        if self.calibration_scenario not in {"low", "base", "high"}:
            raise ValueError("calibration_scenario 無效。")

    @classmethod
    def for_mode(cls, mode: str) -> "SimulationConfig":
        try:
            profile = RUN_PROFILES[mode]
        except KeyError as error:
            raise ValueError("run_mode 只能是 quick、final 或 intensive。") from error
        return cls(**profile)


class DemandScaleV15:
    """Exact V15 rent-bin assignment and asymmetric city demand scale."""

    def __init__(self, scale: pd.DataFrame, surface: pd.DataFrame,
                 city_reference: pd.DataFrame, city_code: int):
        city = scale.loc[scale["city_code"].eq(int(city_code))].sort_values("rent_bin").copy()
        if city.empty:
            raise KeyError(f"city_rent_demand_scale_v15.csv 沒有 city_code={city_code}。")
        bins = city["rent_bin"].to_numpy(int)
        if len(city) != 10 or not np.array_equal(bins, np.arange(10)):
            raise ValueError("V15 城市需求尺度必須恰有 rent_bin 0～9。")
        if city["rent_bin"].duplicated().any():
            raise ValueError("V15 城市需求尺度有重複 rent_bin。")

        reference = city_reference.loc[city_reference["city_code"].eq(int(city_code))]
        if reference.empty:
            raise KeyError(f"city_reference_rent_v15.csv 沒有 city_code={city_code}。")
        self.city_reference_fhat = float(reference["city_reference_fhat"].iloc[0])
        if not np.allclose(city["city_reference_fhat"], self.city_reference_fhat):
            raise ValueError("需求尺度與 city_reference 的參考租金不一致。")

        self.centers = city["rent_position"].to_numpy(float)
        self.low = city["demand_scale_low_log"].to_numpy(float)
        self.high = city["demand_scale_high_log"].to_numpy(float)
        if not (
            np.isfinite(self.low).all()
            and np.isfinite(self.high).all()
            and (self.low > 0).all()
            and (self.high > 0).all()
        ):
            raise ValueError("V15 需求尺度必須全部為有限正值。")

        edges = [float(surface["rent_position"].min())]
        for center in self.centers:
            edges.append(2.0 * float(center) - edges[-1])
        self.edges = np.asarray(edges, float)
        if not np.all(np.diff(self.edges) > 0):
            raise ValueError("由 V15 中心重建的 rent-bin 邊界不是嚴格遞增。")
        if not np.isclose(
            self.edges[-1], float(surface["rent_position"].max()), rtol=0, atol=1e-8
        ):
            raise ValueError("V15 rent-bin 邊界無法與價格曲面端點一致。")

    def evaluate(self, fair_rent: Any, asking_rent: Any) -> dict[str, np.ndarray]:
        fair = np.asarray(fair_rent, float)
        asking = np.asarray(asking_rent, float)
        rent_position = np.log(np.maximum(fair, 1e-12) / self.city_reference_fhat)
        inside_rent = (
            np.isfinite(rent_position)
            & (rent_position >= self.edges[0])
            & (rent_position <= self.edges[-1])
        )
        rent_bin = np.searchsorted(self.edges, rent_position, side="left") - 1
        rent_bin = np.clip(rent_bin, 0, len(self.centers) - 1).astype(np.int8)
        log_p = np.log(np.maximum(asking, 1e-12) / np.maximum(fair, 1e-12))
        chosen_scale = np.where(log_p >= 0, self.high[rent_bin], self.low[rent_bin])
        z_demand = log_p / chosen_scale
        return {
            "z": z_demand,
            "rent_position": rent_position,
            "rent_bin": rent_bin,
            "scale": chosen_scale,
            "supported": inside_rent & np.isfinite(z_demand),
        }


class ConfirmedPriceSurfaceV15:
    def __init__(self, surface: pd.DataFrame):
        self.rent_grid = np.sort(surface["rent_position"].unique().astype(float))
        self.z_grid = np.sort(surface["z_score"].unique().astype(float))
        pivot = surface.pivot(
            index="rent_position", columns="z_score", values="G"
        ).reindex(index=self.rent_grid, columns=self.z_grid)
        values = pivot.to_numpy(float)
        if pivot.isna().any().any():
            raise ValueError("V15 G 曲面網格不完整。")
        if not np.isfinite(values).all() or (values <= 0).any():
            raise ValueError("V15 G 曲面含非有限值或非正值。")
        self.log_interp = RegularGridInterpolator(
            (self.rent_grid, self.z_grid),
            np.log(values),
            bounds_error=False,
            fill_value=np.nan,
        )
        by_rent = surface.groupby("rent_position", as_index=False).first().sort_values("rent_position")
        self.support_low = by_rent["support_z_low"].to_numpy(float)
        self.support_high = by_rent["support_z_high"].to_numpy(float)

    def evaluate(self, rent_position: Any, z_demand: Any,
                 pre_supported: Any = None) -> dict[str, np.ndarray]:
        rent_position = np.asarray(rent_position, float)
        z_demand = np.asarray(z_demand, float)
        in_rent = (rent_position >= self.rent_grid[0]) & (rent_position <= self.rent_grid[-1])
        in_z = (z_demand >= self.z_grid[0]) & (z_demand <= self.z_grid[-1])
        support_low = np.full(rent_position.shape, np.nan, float)
        support_high = np.full(rent_position.shape, np.nan, float)
        support_low[in_rent] = np.interp(
            rent_position[in_rent], self.rent_grid, self.support_low
        )
        support_high[in_rent] = np.interp(
            rent_position[in_rent], self.rent_grid, self.support_high
        )
        supported = (
            in_rent & in_z & (z_demand >= support_low) & (z_demand <= support_high)
        )
        if pre_supported is not None:
            supported &= np.asarray(pre_supported, bool)
        multiplier = np.full(rent_position.shape, np.nan, np.float32)
        if supported.any():
            points = np.column_stack([rent_position[supported], z_demand[supported]])
            multiplier[supported] = np.exp(self.log_interp(points)).astype(np.float32)
        return {
            "multiplier": multiplier,
            "supported": supported,
            "z": z_demand,
            "rent_position": rent_position,
            "support_low": support_low,
            "support_high": support_high,
        }


class CalibratedBaselineV15:
    def __init__(self, baseline: pd.DataFrame, city_code: int, support_days: int = 120):
        city = baseline.loc[baseline["city_code"].eq(int(city_code))].copy()
        if city.empty:
            raise KeyError(f"baseline 沒有 city_code={city_code}。")
        self.support_days = int(support_days)
        self.rent_grid = np.sort(city["fhat_2023"].unique().astype(float))
        if len(self.rent_grid) < 2:
            raise ValueError("V15 baseline 至少需要兩個租金格點。")
        self.log_rent_grid = np.log(self.rent_grid)
        self.log_intensity = np.full((len(DURATION_BANDS), 13, len(self.rent_grid)), np.nan)
        for (band, month), part in city.groupby(["duration_band", "calendar_month"]):
            if band not in BAND_TO_INDEX:
                continue
            row = part.set_index("fhat_2023")[
                "confirmed_daily_intensity_at_z0"
            ].reindex(self.rent_grid)
            self.log_intensity[BAND_TO_INDEX[band], int(month), :] = np.log(
                np.clip(row.to_numpy(float), 1e-12, None)
            )
        if not np.isfinite(self.log_intensity[:, 1:, :]).all():
            raise ValueError("V15 baseline 的城市×月份×期間×租金格點不完整。")
        self.day_to_band = np.zeros(self.support_days + 1, np.int8)
        for start, end, label in DURATION_BANDS:
            self.day_to_band[start:end + 1] = BAND_TO_INDEX[label]

    def evaluate(self, fair_rent: Any, listing_days: Any, calendar_months: Any,
                 tail_mode: str, tail_half_life: float) -> tuple[np.ndarray, np.ndarray]:
        fair = np.asarray(fair_rent, float)
        days = np.asarray(listing_days, int)
        months = np.asarray(calendar_months, int)
        band = self.day_to_band[np.minimum(days, self.support_days)]
        if band.ndim == 1 and fair.ndim == 2:
            band = np.broadcast_to(band[None, :], fair.shape)
        log_fair = np.log(np.maximum(fair, 1e-12))
        inside = (
            (log_fair >= self.log_rent_grid[0])
            & (log_fair <= self.log_rent_grid[-1])
        )
        high = np.searchsorted(self.log_rent_grid, log_fair, side="right")
        high = np.clip(high, 1, len(self.log_rent_grid) - 1)
        low = high - 1
        x0 = self.log_rent_grid[low]
        x1 = self.log_rent_grid[high]
        weight = np.divide(
            log_fair - x0, x1 - x0, out=np.zeros_like(log_fair), where=(x1 > x0)
        )
        value0 = self.log_intensity[band, months, low]
        value1 = self.log_intensity[band, months, high]
        intensity = np.exp(value0 + weight * (value1 - value0)).astype(np.float32)
        if tail_mode == "exponential_decay":
            tail = np.maximum(days - self.support_days, 0)
            intensity *= np.exp(-np.log(2) * tail / float(tail_half_life)).astype(np.float32)
        elif tail_mode == "zero_after_support":
            intensity = np.where(days > self.support_days, 0.0, intensity).astype(np.float32)
        intensity[~inside] = np.nan
        return intensity, inside


@dataclass
class ScenarioBank:
    f0_by_replication: np.ndarray
    f0_by_cycle: np.ndarray
    start_day_of_year: np.ndarray
    calendar_month_daily: np.ndarray
    relative_hpi_daily: np.ndarray
    event_thresholds: np.ndarray


def candidate_p_grid(config: SimulationConfig, prediction: PredictionInput) -> np.ndarray:
    count = int(round((config.p_max - config.p_min) / config.p_step)) + 1
    base = np.linspace(config.p_min, config.p_max, count)
    anchors = [
        config.p_min,
        prediction.lower_rent_2023 / prediction.point_rent_2023,
        1.0,
        prediction.upper_rent_2023 / prediction.point_rent_2023,
        config.p_max,
    ]
    anchors = [value for value in anchors if config.p_min <= value <= config.p_max]
    return np.unique(np.round(np.r_[base, anchors], 8))


def sample_f0(rng: np.random.Generator, prediction: PredictionInput,
              count: int, method: str) -> np.ndarray:
    if method == "triangular":
        return rng.triangular(
            prediction.lower_rent_2023,
            prediction.point_rent_2023,
            prediction.upper_rent_2023,
            count,
        )
    if method == "uniform":
        return rng.uniform(prediction.lower_rent_2023, prediction.upper_rent_2023, count)
    if method == "point":
        return np.full(count, prediction.point_rent_2023)
    raise ValueError(method)


@lru_cache(maxsize=4)
def make_calendar_lookup(max_days: int, reference_year: int = 2025) -> tuple[np.ndarray, np.ndarray]:
    origin = pd.Timestamp(reference_year, 1, 1)
    months = np.empty((365, max_days), np.uint8)
    offsets = np.empty((365, max_days), np.uint16)
    steps = np.arange(max_days)
    for start_index in range(365):
        dates = origin + pd.to_timedelta(start_index + steps, unit="D")
        months[start_index] = dates.month.to_numpy(np.uint8)
        serial = dates.year.to_numpy() * 12 + dates.month.to_numpy()
        offsets[start_index] = (serial - serial[0]).astype(np.uint16)
    return months, offsets


def sample_start_days(rng: np.random.Generator, count: int,
                      config: SimulationConfig, reference_year: int = 2025) -> np.ndarray:
    if config.start_date_mode == "fixed":
        fixed = pd.Timestamp(config.fixed_start_date)
        normalized = date(
            reference_year,
            fixed.month,
            min(fixed.day, calendar.monthrange(reference_year, fixed.month)[1]),
        )
        return np.full(count, normalized.timetuple().tm_yday - 1, np.int16)
    return rng.integers(0, 365, size=count, dtype=np.int16)


def build_scenario_bank(prediction: PredictionInput, gbm: pd.Series,
                        config: SimulationConfig) -> ScenarioBank:
    rng = np.random.default_rng(config.seed)
    replications = config.n_replications
    cycles = config.n_cycles
    max_days = config.economic_failure_cutoff_days
    path_count = replications * cycles
    f0_replication = sample_f0(rng, prediction, replications, config.f0_method)
    f0_cycle = np.repeat(f0_replication, cycles)
    start_days = sample_start_days(rng, path_count, config)
    month_lookup, offset_lookup = make_calendar_lookup(max_days)
    months = month_lookup[start_days]
    month_offsets = offset_lookup[start_days]
    max_month = int(month_offsets.max())
    shocks = rng.standard_normal((path_count, max_month))
    increments = float(gbm["mu"]) + float(gbm["sigma"]) * shocks
    log_states = np.c_[np.zeros(path_count), np.cumsum(increments, axis=1)]
    monthly = np.exp(log_states).astype(np.float32)
    daily = np.take_along_axis(monthly, month_offsets, axis=1).astype(np.float32)
    return ScenarioBank(
        f0_by_replication=f0_replication,
        f0_by_cycle=f0_cycle,
        start_day_of_year=start_days,
        calendar_month_daily=months,
        relative_hpi_daily=daily,
        event_thresholds=rng.exponential(1.0, (replications, cycles)).astype(np.float32),
    )


def calibration_relative_multiplier(metadata: Mapping[str, Any], scenario: str) -> float:
    policy = metadata["calibration_policy"]
    base = float(policy["selected_price_calibration_factor"])
    absolute = {
        "low": float(policy["selected_factor_poisson_ci_low"]),
        "base": base,
        "high": float(policy["selected_factor_poisson_ci_high"]),
    }[scenario]
    return absolute / base


def simulate_policy(
    p_strategy: float,
    prediction: PredictionInput,
    config: SimulationConfig,
    scenario_bank: ScenarioBank,
    demand_scale: DemandScaleV15,
    surface: ConfirmedPriceSurfaceV15,
    baseline: CalibratedBaselineV15,
    calibration_multiplier: float,
) -> tuple[dict[str, Any], np.ndarray]:
    replications = config.n_replications
    cycles = config.n_cycles
    max_days = config.economic_failure_cutoff_days
    path_count = replications * cycles
    asking_2023 = float(p_strategy) * prediction.point_rent_2023
    asking_display = asking_2023 * prediction.display_scale_factor
    listing_days = np.arange(1, max_days + 1, dtype=np.int32)

    fair = scenario_bank.f0_by_cycle[:, None] * scenario_bank.relative_hpi_daily
    demand = demand_scale.evaluate(fair, asking_2023)
    effect = surface.evaluate(
        demand["rent_position"], demand["z"], pre_supported=demand["supported"]
    )
    base, base_supported = baseline.evaluate(
        fair,
        listing_days,
        scenario_bank.calendar_month_daily,
        config.tail_mode,
        config.tail_half_life_days,
    )
    supported = effect["supported"] & base_supported & np.isfinite(base)
    supported_prefix = np.logical_and.accumulate(supported, axis=1)
    daily_lambda = np.where(
        supported_prefix,
        base * effect["multiplier"] * calibration_multiplier,
        0.0,
    )
    cumulative = np.cumsum(daily_lambda, axis=1, dtype=np.float64)
    reached = cumulative >= scenario_bank.event_thresholds.reshape(path_count, 1)
    confirmed = reached.any(axis=1)
    first_event_index = reached.argmax(axis=1)
    model_out_of_support = (~confirmed) & (~supported_prefix).any(axis=1)
    event_day = np.where(confirmed, first_event_index + 1, max_days).astype(np.int32)

    occupied_months = config.lease_days / (365.25 / 12.0)
    gross = np.where(confirmed, asking_display * occupied_months, 0.0)
    occupied_cost = np.where(
        confirmed, config.owner_monthly_cost_occupied * occupied_months, 0.0
    )
    vacancy_days = np.where(confirmed, event_day, max_days)
    reporting_horizon_days = min(config.listing_support_days, max_days)
    confirmed_within_reporting_horizon = confirmed & (
        event_day <= reporting_horizon_days
    )
    reporting_horizon_vacancy_days = np.where(
        confirmed_within_reporting_horizon,
        event_day,
        reporting_horizon_days,
    )
    successful_days_within_reporting_horizon = event_day[
        confirmed_within_reporting_horizon
    ]
    mean_successful_days_within_reporting_horizon = (
        float(successful_days_within_reporting_horizon.mean())
        if successful_days_within_reporting_horizon.size
        else np.nan
    )
    reward = (
        gross
        - occupied_cost
        - vacancy_days * config.vacancy_cost_per_day
        - np.where(confirmed, config.turnover_cost_per_success, 0.0)
    )
    cycle_length = np.where(
        confirmed, event_day + config.lease_days, max_days
    ).astype(float)

    reward_rk = reward.reshape(replications, cycles)
    length_rk = cycle_length.reshape(replications, cycles)
    vacancy_rk = vacancy_days.reshape(replications, cycles)
    confirmed_rk = confirmed.reshape(replications, cycles)
    out_of_support_rk = model_out_of_support.reshape(replications, cycles)
    failed_rk = ~confirmed_rk
    cutoff_rk = failed_rk & (~out_of_support_rk)
    annualized_replication = 365.25 * reward_rk.sum(axis=1) / length_rk.sum(axis=1)
    q10, q50, q90 = np.quantile(annualized_replication, [0.10, 0.50, 0.90])
    mean_replication = float(annualized_replication.mean())
    standard_error = (
        float(annualized_replication.std(ddof=1) / math.sqrt(replications))
        if replications > 1
        else np.nan
    )
    total_reward = float(reward_rk.sum())
    total_time = float(length_rk.sum())
    out_of_support_share = float(out_of_support_rk.mean())

    initial_demand = demand_scale.evaluate(
        np.array([prediction.point_rent_2023]), asking_2023
    )
    initial_effect = surface.evaluate(
        initial_demand["rent_position"],
        initial_demand["z"],
        pre_supported=initial_demand["supported"],
    )
    initial_supported = bool(initial_effect["supported"][0])
    summary = {
        "p_strategy": float(p_strategy),
        "asking_rent_2023": asking_2023,
        "asking_rent_display": asking_display,
        "inside_CRQR": bool(
            prediction.lower_rent_2023 <= asking_2023 <= prediction.upper_rent_2023
        ),
        "initial_zD_at_point": float(initial_effect["z"][0]),
        "initial_rent_bin": int(initial_demand["rent_bin"][0]),
        "initial_demand_scale": float(initial_demand["scale"][0]),
        "initial_inside_empirical_support": initial_supported,
        "policy_supported_for_recommendation": bool(
            initial_supported
            and out_of_support_share <= config.max_model_out_of_support_share
        ),
        "annualized_revenue_objective": 365.25 * total_reward / total_time,
        "mean_replication_annualized_revenue": mean_replication,
        "mean_revenue_ci_low": mean_replication - 1.96 * standard_error,
        "mean_revenue_ci_high": mean_replication + 1.96 * standard_error,
        "median_annualized_revenue": float(q50),
        "p10_annualized_revenue": float(q10),
        "p90_annualized_revenue": float(q90),
        "se_mean_annualized_revenue": standard_error,
        "probability_confirmed": float(confirmed_rk.mean()),
        "probability_failure": float(failed_rk.mean()),
        "probability_cutoff": float(cutoff_rk.mean()),
        "probability_model_out_of_support": out_of_support_share,
        "mean_vacancy_days": float(vacancy_rk.mean()),
        "reporting_horizon_days": int(reporting_horizon_days),
        "reporting_horizon_confirmed_probability": float(
            confirmed_within_reporting_horizon.mean()
        ),
        "reporting_horizon_failure_probability": float(
            (~confirmed_within_reporting_horizon).mean()
        ),
        "reporting_horizon_mean_successful_days": (
            mean_successful_days_within_reporting_horizon
        ),
        "reporting_horizon_expected_vacancy_days": float(
            reporting_horizon_vacancy_days.mean()
        ),
        "reporting_horizon_successful_cycles": int(
            confirmed_within_reporting_horizon.sum()
        ),
        "mean_cycle_days": float(length_rk.mean()),
        "failed_cycles": int(failed_rk.sum()),
        "total_reward": total_reward,
        "total_cycle_days": total_time,
    }
    return summary, annualized_replication.copy()


def _json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.floating):
        return None if not np.isfinite(value) else float(value)
    if isinstance(value, np.ndarray):
        return value.tolist()
    if np.isscalar(value) and pd.isna(value):
        return None
    return value


class HazardRuntime:
    """In-memory V15 parameter runtime, safe to reuse across API requests."""

    REQUIRED_FILES = {
        "metadata": "hazard_parameters_v15.json",
        "contract": "simulation_input_contract_v15.json",
        "baseline": "baseline_hazard_by_duration_city_rent_v15.csv",
        "surface": "confirmed_price_surface_G_v15.csv",
        "support": "price_support_v15.csv",
        "city_reference": "city_reference_rent_v15.csv",
        "demand_scale": "city_rent_demand_scale_v15.csv",
    }

    def __init__(self, parameter_dir: str | Path):
        self.parameter_dir = Path(parameter_dir).expanduser().resolve()
        missing = self.missing_files(self.parameter_dir)
        if missing:
            raise FileNotFoundError(
                "V15 參數資料夾缺少必要檔案：" + "、".join(missing)
            )
        paths = {
            key: self.parameter_dir / filename
            for key, filename in self.REQUIRED_FILES.items()
        }
        self.metadata = json.loads(paths["metadata"].read_text(encoding="utf-8-sig"))
        self.contract = json.loads(paths["contract"].read_text(encoding="utf-8-sig"))
        self.baseline_df = pd.read_csv(paths["baseline"], encoding="utf-8-sig")
        self.surface_df = pd.read_csv(paths["surface"], encoding="utf-8-sig")
        self.support_df = pd.read_csv(paths["support"], encoding="utf-8-sig")
        self.city_reference_df = pd.read_csv(paths["city_reference"], encoding="utf-8-sig")
        self.demand_scale_df = pd.read_csv(paths["demand_scale"], encoding="utf-8-sig")
        for frame in (self.baseline_df, self.city_reference_df, self.demand_scale_df):
            frame["city_code"] = pd.to_numeric(frame["city_code"], errors="raise").astype(int)
        self._validate_contract()
        self.surface = ConfirmedPriceSurfaceV15(self.surface_df)
        self._city_cache: dict[int, tuple[DemandScaleV15, CalibratedBaselineV15]] = {}
        self._cache_lock = threading.Lock()
        self.loaded_at = datetime.now(timezone.utc).isoformat()

    @classmethod
    def missing_files(cls, parameter_dir: str | Path) -> list[str]:
        root = Path(parameter_dir).expanduser().resolve()
        return [filename for filename in cls.REQUIRED_FILES.values() if not (root / filename).is_file()]

    def _validate_contract(self) -> None:
        if not str(self.metadata.get("model_version", "")).startswith("v15"):
            raise ValueError("讀到的不是 V15 參數。")
        if not bool(self.metadata.get("recommended_primary", False)):
            raise ValueError("V15 參數未被標記為 recommended_primary。")
        if bool(self.metadata.get("individual_crqr_width_used_in_hazard_z", True)):
            raise ValueError("V15 metadata 顯示仍以個別 CRQR 寬度縮放 Hazard。")
        if self.contract.get("out_of_support") != "reject; do not clip or extrapolate":
            raise ValueError("參數契約不是『支持外拒絕、不剪裁、不外插』。")
        if "city_rent_demand_scale_v15.csv" not in str(self.contract.get("hazard_transform", "")):
            raise ValueError("V15 契約未指定需求尺度檔案。")

    def _city_models(self, city_code: int) -> tuple[DemandScaleV15, CalibratedBaselineV15]:
        with self._cache_lock:
            if city_code not in self._city_cache:
                self._city_cache[city_code] = (
                    DemandScaleV15(
                        self.demand_scale_df,
                        self.surface_df,
                        self.city_reference_df,
                        city_code,
                    ),
                    CalibratedBaselineV15(self.baseline_df, city_code, 120),
                )
            return self._city_cache[city_code]

    def health(self) -> dict[str, Any]:
        return {
            "status": "ready",
            "parameter_model_version": self.metadata.get("model_version"),
            "loaded_at": self.loaded_at,
            "parameter_dir": str(self.parameter_dir),
            "loaded_files": list(self.REQUIRED_FILES.values()),
            "cached_cities": sorted(self._city_cache),
        }

    def simulate_strategy(self, request: PredictionInput | Mapping[str, Any],
                          run_mode: str = "quick") -> dict[str, Any]:
        prediction = (
            request if isinstance(request, PredictionInput)
            else PredictionInput.from_mapping(request)
        )
        config = SimulationConfig.for_mode(run_mode)
        demand_scale, baseline = self._city_models(prediction.city_code)
        gbm_match = GBM_TABLE.loc[GBM_TABLE["city_code"].eq(prediction.city_code)]
        if gbm_match.empty:
            raise ValueError(f"GBM 表沒有 city_code={prediction.city_code}。")
        gbm = gbm_match.iloc[0]
        bank = build_scenario_bank(prediction, gbm, config)
        calibration_multiplier = calibration_relative_multiplier(
            self.metadata, config.calibration_scenario
        )

        rows: list[dict[str, Any]] = []
        replication_vectors: list[np.ndarray] = []
        for p_strategy in candidate_p_grid(config, prediction):
            row, vector = simulate_policy(
                float(p_strategy),
                prediction,
                config,
                bank,
                demand_scale,
                self.surface,
                baseline,
                calibration_multiplier,
            )
            rows.append(row)
            replication_vectors.append(vector)

        summary = pd.DataFrame(rows).sort_values("p_strategy").reset_index(drop=True)
        replication_matrix = np.column_stack(replication_vectors)
        if replication_matrix.shape != (config.n_replications, len(summary)):
            raise RuntimeError("replication 收益矩陣維度錯誤。")

        safe_probability = np.clip(summary["probability_confirmed"].to_numpy(float), 1e-8, None)
        summary["confirmed_probability_elasticity"] = np.gradient(
            np.log(safe_probability), np.log(summary["p_strategy"].to_numpy(float))
        )
        summary["path_coverage_grade"] = np.select(
            [
                summary["probability_model_out_of_support"] <= config.max_model_out_of_support_share,
                summary["probability_model_out_of_support"] <= config.moderate_model_out_of_support_share,
            ],
            ["high", "moderate"],
            default="low",
        )
        summary["strict_path_coverage"] = (
            summary["initial_inside_empirical_support"]
            & summary["probability_model_out_of_support"].le(
                config.max_model_out_of_support_share
            )
        )

        behavior_rows = []
        behavior_pool = summary.loc[
            summary["initial_inside_empirical_support"]
        ].sort_values("p_strategy")
        for left, right in zip(
            behavior_pool.iloc[:-1].itertuples(index=False),
            behavior_pool.iloc[1:].itertuples(index=False),
        ):
            increase = float(right.probability_confirmed - left.probability_confirmed)
            comparable = bool(
                max(
                    left.probability_model_out_of_support,
                    right.probability_model_out_of_support,
                ) <= config.moderate_model_out_of_support_share
            )
            behavior_rows.append({
                "increase": increase,
                "violation": bool(
                    comparable and increase > config.max_allowed_confirmed_increase
                ),
            })
        behavior_evaluable = bool(behavior_rows)
        behavior_violation_count = sum(row["violation"] for row in behavior_rows)
        behavior_passed = behavior_evaluable and behavior_violation_count == 0

        initially_supported = summary.loc[summary["initial_inside_empirical_support"]].copy()
        initial_support_available = not initially_supported.empty
        economic_pool = initially_supported if initial_support_available else summary.copy()
        economic_index = int(economic_pool["annualized_revenue_objective"].idxmax())
        economic_best = summary.loc[economic_index].copy()
        economic_best_p = float(economic_best["p_strategy"])

        max_revenue = float(economic_best["annualized_revenue_objective"])
        plateau_tolerance = (1.0 - config.revenue_plateau_ratio) * max(abs(max_revenue), 1.0)
        plateau_threshold = max_revenue - plateau_tolerance
        plateau_indices = economic_pool.index[
            economic_pool["annualized_revenue_objective"].ge(plateau_threshold)
        ]
        summary["in_99pct_revenue_plateau"] = summary.index.isin(plateau_indices)

        best_vector = replication_matrix[:, economic_index]
        one_se_flags = np.zeros(len(summary), dtype=bool)
        for column, row in summary.iterrows():
            difference = replication_matrix[:, column] - best_vector
            standard_error = (
                float(difference.std(ddof=1) / math.sqrt(len(difference)))
                if len(difference) > 1
                else np.nan
            )
            one_se_flags[column] = bool(
                row.initial_inside_empirical_support
                and (
                    column == economic_index
                    or (
                        np.isfinite(standard_error)
                        and float(difference.mean()) >= -standard_error
                    )
                )
            )
        summary["in_paired_one_se_set"] = one_se_flags

        plateau_pool = summary.loc[summary["in_99pct_revenue_plateau"]].copy()
        preferred_index = int(plateau_pool["p_strategy"].idxmin())
        preferred = summary.loc[preferred_index].copy()
        preferred_p = float(preferred["p_strategy"])

        grid_min = float(summary["p_strategy"].min())
        grid_max = float(summary["p_strategy"].max())
        at_lower_boundary = bool(np.isclose(economic_best_p, grid_min))
        at_upper_boundary = bool(np.isclose(economic_best_p, grid_max))
        preferred_at_boundary = bool(
            np.isclose(preferred_p, grid_min) or np.isclose(preferred_p, grid_max)
        )
        economic_p_values = np.sort(economic_pool["p_strategy"].to_numpy(float))
        at_initial_support_boundary = bool(
            initial_support_available
            and not (at_lower_boundary or at_upper_boundary)
            and (
                np.isclose(economic_best_p, economic_p_values.min())
                or np.isclose(economic_best_p, economic_p_values.max())
            )
        )
        coverage_grade = str(preferred["path_coverage_grade"])
        formal_p = None
        conditional_p = None
        if not initial_support_available:
            status = "initial_input_outside_support"
            reason = "所有候選 p 的初始狀態都在 V15 經驗支持外，只輸出診斷。"
        elif at_upper_boundary:
            status = "upper_search_boundary_unidentified"
            reason = "精確最高點位於搜尋上界，未識別有限最佳點；上界不是推薦。"
        elif at_lower_boundary:
            status = "lower_search_boundary_unidentified"
            reason = "精確最高點位於搜尋下界，未識別有限最佳點；下界不是推薦。"
        elif at_initial_support_boundary:
            status = "initial_support_boundary_unidentified"
            reason = "精確最高點位於初始經驗支持邊界，無法判定邊界外收益。"
        elif preferred_at_boundary:
            status = "plateau_reaches_search_boundary"
            reason = "99% 收益平臺延伸到搜尋邊界；不把邊界候選列為正式推薦。"
        elif coverage_grade == "low":
            status = "low_path_coverage"
            reason = "平臺最低 p 候選有超過 10% 動態路徑離開支持，只輸出診斷。"
        elif behavior_violation_count > 0:
            status = "behavioral_validation_failed"
            reason = f"價格方向檢查出現 {behavior_violation_count} 次反向上升，不輸出正式推薦。"
        elif coverage_grade == "moderate":
            status = "conditional_plateau_candidate"
            reason = "平臺最低 p 候選有 1%～10% 動態路徑離開支持，列為條件式候選。"
            conditional_p = preferred_p
        else:
            status = "identified_plateau_preferred"
            reason = "精確最高點位於內部；選擇 99% 收益平臺內最低 p，且覆蓋與方向檢查通過。"
            formal_p = preferred_p

        if not np.allclose(
            summary["probability_confirmed"] + summary["probability_failure"], 1.0
        ):
            raise RuntimeError("出租與失敗機率未加總為 1。")
        p_one = summary.iloc[(summary["p_strategy"] - 1).abs().argmin()]
        if not np.isclose(p_one["asking_rent_2023"], prediction.point_rent_2023):
            raise RuntimeError("p=1 未對應 ML 原始尺度點預測。")

        policy_curve = [
            {
                "p": float(row.p_strategy),
                "asking_rent": float(row.asking_rent_display),
                "annualized_revenue": float(row.annualized_revenue_objective),
                "revenue_ci_low": float(row.mean_revenue_ci_low),
                "revenue_ci_high": float(row.mean_revenue_ci_high),
                "confirmed_probability": float(row.probability_confirmed),
                "failure_probability": float(row.probability_failure),
                "out_of_support_share": float(row.probability_model_out_of_support),
                "mean_vacancy_days": float(row.mean_vacancy_days),
                "reporting_horizon_confirmed_probability": float(
                    row.reporting_horizon_confirmed_probability
                ),
                "reporting_horizon_failure_probability": float(
                    row.reporting_horizon_failure_probability
                ),
                "reporting_horizon_mean_successful_days": float(
                    row.reporting_horizon_mean_successful_days
                ),
                "reporting_horizon_expected_vacancy_days": float(
                    row.reporting_horizon_expected_vacancy_days
                ),
                "inside_crqr": bool(row.inside_CRQR),
                "inside_initial_support": bool(row.initial_inside_empirical_support),
                "in_revenue_plateau": bool(row.in_99pct_revenue_plateau),
                "in_paired_one_se_set": bool(row.in_paired_one_se_set),
                "path_coverage_grade": str(row.path_coverage_grade),
            }
            for row in summary.itertuples(index=False)
        ]

        response = {
            "schema_version": "rental-strategy-v15-stabilized-demand-scale",
            "source": "live_api",
            "case_id": prediction.property_id,
            "property": {
                "property_id": prediction.property_id,
                "city_code": prediction.city_code,
                "city_name": prediction.city_name,
            },
            "prediction": {
                "point": prediction.point_rent_display,
                "lower": prediction.lower_rent_display,
                "upper": prediction.upper_rent_display,
                "point_2023": prediction.point_rent_2023,
                "lower_2023": prediction.lower_rent_2023,
                "upper_2023": prediction.upper_rent_2023,
                "display_scale_factor": prediction.display_scale_factor,
                "coverage": prediction.coverage,
                "input_mode": "api_prediction",
                "crqr_role": "F0 uncertainty only; not Hazard scale",
            },
            "hazard": {
                "parameter_model_version": self.metadata["model_version"],
                "internal_coordinate": "zD=log(asking/F)/city-rent-side demand scale",
                "confirmed_only": True,
                "baseline_already_temporally_calibrated": True,
                "calibration_scenario": config.calibration_scenario,
                "tail_mode_after_day_120": config.tail_mode,
                "out_of_support_rule": "reject; unresolved cycle kept as full-cutoff failure",
                "gbm_quality_flag": str(gbm["quality_flag"]),
            },
            "exact_argmax": {
                "p": economic_best_p,
                "asking_rent": float(economic_best.asking_rent_display),
                "annualized_revenue": float(economic_best.annualized_revenue_objective),
                "model_out_of_support_share": float(
                    economic_best.probability_model_out_of_support
                ),
            },
            "revenue_plateau_99pct": {
                "ratio": config.revenue_plateau_ratio,
                "threshold": plateau_threshold,
                "p_min": float(plateau_pool.p_strategy.min()),
                "p_max": float(plateau_pool.p_strategy.max()),
                "preferred_lowest_p": preferred_p,
            },
            "paired_one_se_set": {
                "p_values": summary.loc[
                    summary.in_paired_one_se_set, "p_strategy"
                ].astype(float).tolist(),
                "preferred_is_member": bool(preferred.in_paired_one_se_set),
            },
            "preferred_plateau_candidate": {
                "p": preferred_p,
                "asking_rent": float(preferred.asking_rent_display),
                "annualized_revenue": float(preferred.annualized_revenue_objective),
                "confirmed_probability": float(preferred.probability_confirmed),
                "failure_probability": float(preferred.probability_failure),
                "mean_vacancy_days": float(preferred.mean_vacancy_days),
                "reporting_horizon_confirmed_probability": float(
                    preferred.reporting_horizon_confirmed_probability
                ),
                "reporting_horizon_failure_probability": float(
                    preferred.reporting_horizon_failure_probability
                ),
                "reporting_horizon_mean_successful_days": float(
                    preferred.reporting_horizon_mean_successful_days
                ),
                "reporting_horizon_expected_vacancy_days": float(
                    preferred.reporting_horizon_expected_vacancy_days
                ),
                "reporting_horizon_successful_cycles": int(
                    preferred.reporting_horizon_successful_cycles
                ),
                "model_out_of_support_share": float(
                    preferred.probability_model_out_of_support
                ),
                "path_coverage_grade": coverage_grade,
                "inside_crqr": bool(preferred.inside_CRQR),
            },
            "formal_recommendation": {
                "p": formal_p,
                "conditional_p": conditional_p,
                "asking_rent": (
                    float(preferred.asking_rent_display)
                    if formal_p is not None or conditional_p is not None
                    else None
                ),
                "status": status,
                "reason": reason,
                "path_coverage_grade": coverage_grade,
            },
            "behavioral_validation": {
                "evaluable": behavior_evaluable,
                "passed": behavior_passed,
                "violation_count": int(behavior_violation_count),
                "max_allowed_confirmed_increase": config.max_allowed_confirmed_increase,
            },
            "run": {
                "mode": run_mode,
                "n_replications": config.n_replications,
                "n_cycles": config.n_cycles,
                "lease_days": config.lease_days,
                "failure_cutoff_days": config.economic_failure_cutoff_days,
                "reporting_horizon_days": config.listing_support_days,
                "p_min": config.p_min,
                "p_max": config.p_max,
                "p_step": config.p_step,
                "tail_mode": config.tail_mode,
                "seed": config.seed,
            },
            "policy_curve": policy_curve,
        }
        return _json_safe(response)
