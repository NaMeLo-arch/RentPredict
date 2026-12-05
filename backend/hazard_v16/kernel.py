"""V16 simulation kernel: common-random-number scenarios, daily confirmed-rental hazard, renewal-reward accounting.

Daily confirmed-rental intensity for a listing with fixed asking rent A on day t of a vacancy spell:

    λ_t = λ0(listing_day_t, calendar_month_t, F_t; city) × G(A / F_t) × c_rel
    G(p) = p^(-ε_raise)   if p >= 1      (same property, price-only changes, 2023: 5.73; 2024Q1 replicates 5.73)
           p^(-ε_cut)     if p <  1      (cross-sectional below-fair slope x the raise side's attenuation factor: 3.14)
    listing_day_t = ((t - 1) mod 33) + 1   591 listings expire after ~30 days and are relisted; the listing-age
                                           clock restarts but the vacancy clock, F0 and the GBM path continue.
    F_t = F0 × H_t,  H_t = the city's monthly market path (steps at calendar-month boundaries, H = 1 at the start):
                     V16.3: the classmate's E2-B1 city-specific dynamics (market_paths.py; market_path='e2b1_primary');
                     V16.0–V16.2: log H follows the city's monthly GBM (mu, sigma) (market_path='gbm').
    F0 is drawn once per replication (shared by its cycles) from the classmate's ML output, so the ML model's own
    uncertainty enters the simulation. Main spec 'crqr_quantiles': the ML point is the median and the CRQR bounds are
    the 5% / 95% quantiles (the classmate's model: log-target point regression, quantile regression at 0.05 / 0.95),
    i.e. a two-piece log-normal, truncated at ±f0_truncation_z. Sensitivity: 'triangular' (V15 / earlier V16),
    'point' (F0 = F̂), 'uniform'.

A cycle ends with a confirmed rental (vacancy D + lease K days, reward = rent × K months) or, if no rental within
the failure cutoff C (730 days), with a failure (reward 0, length C). Annualised revenue = 365.25 Σ W / Σ L.
Unknown disappearances are never rentals.

The random-number stream (F0, start days, GBM shocks, Exp(1) thresholds) follows the V15 notebook exactly, so the
same seed reproduces the validated V16 draft runs. E2-B1 market paths come from a separate stream (market_paths.py),
so F0, start days and thresholds are the same for every market_path (paired comparisons).
"""
from __future__ import annotations

import calendar
import math
from statistics import NormalDist
from dataclasses import asdict, dataclass, replace
from datetime import date

import numpy as np
import pandas as pd

from .market_paths import (E2B1_MAX_HORIZON, MARKET_PATHS, describe_market, e2b1_multipliers, market_seed,
                           resolve_market_dir, use_market_dir)
from .parameters import BAND_TO_INDEX, DURATION_BANDS, LAMBDA0_CALIBRATIONS, HazardParameters, normalize_property_type

F0_METHODS = {'crqr_quantiles', 'triangular', 'point', 'uniform'}
SPEC_D = {'lambda0_calibration': 'city_rent', 'rent_support': 'bin_edges',      # V16.2 candidate (2026-10-13)
          'gbm_pooling': 'high_uncertainty_to_median', 'recommendation_rule': 'exact_argmax'}
# Version names. V16.0 = first V16 release (all-pairs elasticity 4.14, cross-section cut side 0.63, triangular F0);
# V16.1 = formerly "version C"; V16.2 = formerly "version D" (default 2026-10-15 to 2026-11-10);
# V16.3 = V16.2 + the classmate's final E2-B1 city-specific market dynamics instead of the GBM (2026-11-10).
SPEC_V163 = {**SPEC_D, 'market_path': 'e2b1_primary'}
SPECS = {'V16.0': {'raise_elasticity': 4.14, 'cut_elasticity': 0.63, 'f0_method': 'triangular'},
         'V16.1': {},
         'V16.2': SPEC_D,
         'V16.3': SPEC_V163}
DEFAULT_SPEC = 'V16.3'          # final version (2026-11-10); 'V16.2' / 'V16.1' / 'V16.0' kept for comparison
SPEC_ALIASES = {'C': 'V16.1', 'D': 'V16.2'}


def normalize_spec(spec) -> str:
    """'V16.1' / 'v16.1' / '16.1' / 'C' (old name) -> 'V16.1'; same for V16.0, V16.2 ('D') and V16.3."""
    key = str(spec if spec is not None else DEFAULT_SPEC).strip()
    key = SPEC_ALIASES.get(key.upper(), key)
    key = 'V' + key.lstrip('vV')
    if key not in SPECS:
        raise ValueError(f'spec 只能是 {"、".join(SPECS)}（舊名 C＝V16.1、D＝V16.2）。')
    return key
MODE_PRESETS = {
    'quick': dict(n_replications=150, n_cycles=5, p_step=0.05),
    'web': dict(n_replications=400, n_cycles=5, p_step=0.02),
    'report': dict(n_replications=1000, n_cycles=10, p_step=0.02),
}


@dataclass(frozen=True)
class PropertyInput:
    city_code: int
    point_rent_2023: float
    lower_rent_2023: float
    upper_rent_2023: float
    display_scale_factor: float = 1.0
    coverage: float = 0.90
    property_id: str = 'property'
    city_name: str = ''
    property_type: str | None = None      # 整層住家／獨立套房／分租套房／雅房; None = the cell's type mix

    def __post_init__(self):
        object.__setattr__(self, 'property_type', normalize_property_type(self.property_type))
        if not (0 < self.lower_rent_2023 <= self.point_rent_2023 <= self.upper_rent_2023):
            raise ValueError('必須滿足 0 < lower <= point <= upper（2023 尺度）。')
        if not self.display_scale_factor > 0:
            raise ValueError('display_scale_factor 必須大於 0。')


@dataclass(frozen=True)
class SimulationConfig:
    n_replications: int = 400
    n_cycles: int = 5
    p_step: float = 0.02
    p_min: float = 0.75
    p_max: float = 1.60
    lease_days: int = 365
    failure_cutoff_days: int = 730
    relist_cycle_days: int = 33
    f0_method: str = 'crqr_quantiles'        # point = median, CRQR = 5%/95%; 'triangular' / 'point' / 'uniform' = sensitivity
    f0_truncation_z: float = 1.96            # crqr_quantiles: keep draws within the 2.5%–97.5% range
    start_date_mode: str = 'uniform_calendar'
    fixed_start_date: str = '2025-01-15'
    raise_elasticity: float | None = None    # None -> parameter file (5.73)
    cut_elasticity: float | None = None      # None -> parameter file (3.14), or cut/raise ratio x an overridden raise
    lambda0_scenario: str = 'broker_reference'
    calibration_scenario: str = 'base'
    lambda0_multiplier: float = 1.0          # extra λ0 scale (validation: consistency check C uses 1.0996)
    lambda0_calibration: str = 'none'        # 'city_rent' = V16.2 candidate (city x rent calibration, step 5)
    rent_support: str = 'grid_centers'       # 'bin_edges' = V16.2 candidate: λ0 rent support = the rent bins' range
    gbm_enabled: bool = True                 # False = no market movement (H_t = 1) for every market_path
    gbm_sigma_multiplier: float = 1.0        # GBM: sigma x k; E2-B1: log-path deviations from the cross-path mean x k
    gbm_pooling: str = 'none'                # 'high_uncertainty_to_median' = V16.2: 澎湖／金門 use the median GBM
    market_path: str = 'gbm'                 # 'e2b1_primary' = V16.3 (market_paths.MARKET_PATHS lists the options)
    owner_monthly_cost_occupied: float = 0.0
    vacancy_cost_per_day: float = 0.0
    turnover_cost_per_success: float = 0.0
    max_model_out_of_support_share: float = 0.01
    moderate_model_out_of_support_share: float = 0.10
    max_allowed_confirmed_increase: float = 0.005
    revenue_plateau_ratio: float = 0.99
    recommendation_rule: str = 'plateau_lowest'   # 'exact_argmax' = V16.2: recommend the revenue-maximising p
    thin_price_data_p: float = 1.20          # ~90% of observed raises are below +20%
    first_chunk_days: int = 365
    seed: int = 20260906

    @classmethod
    def from_mode(cls, mode: str = 'web', spec: str = DEFAULT_SPEC, **overrides) -> 'SimulationConfig':
        """spec='V16.3' = final specification (default): V16.2 with the classmate's E2-B1 city-specific market dynamics
        (market_path='e2b1_primary'; 澎湖／金門 keep the V16.2 GBM). 'V16.2' = V16.1 + λ0 city x rent calibration, property
        type, rent-bin support, pooled GBM for the two high-uncertainty island cities, recommendation = exact argmax;
        'V16.1' = earlier main spec; 'V16.0' = first V16 release (sensitivity).
        The old names 'C' and 'D' are accepted for V16.1 and V16.2."""
        if mode not in MODE_PRESETS:
            raise ValueError(f'mode 只能是 {list(MODE_PRESETS)}')
        return cls(**{**MODE_PRESETS[mode], **SPECS[normalize_spec(spec)], **overrides})

    def __post_init__(self):
        if min(self.n_replications, self.n_cycles, self.lease_days, self.failure_cutoff_days, self.relist_cycle_days) <= 0:
            raise ValueError('replications、cycles 與天數都必須為正。')
        if not (0 < self.p_min < 1 < self.p_max and self.p_step > 0):
            raise ValueError('p 搜尋範圍必須涵蓋 1。')
        if self.f0_method not in F0_METHODS:
            raise ValueError('f0_method 只能是 ' + '、'.join(sorted(F0_METHODS)) + '。')
        if not self.f0_truncation_z > 0:
            raise ValueError('f0_truncation_z 必須為正。')
        if self.start_date_mode not in {'uniform_calendar', 'fixed'}:
            raise ValueError('start_date_mode 只能是 uniform_calendar 或 fixed。')
        if self.calibration_scenario not in {'low', 'base', 'high'}:
            raise ValueError('calibration_scenario 只能是 low、base 或 high。')
        if not self.relist_cycle_days <= 120:
            raise ValueError('relist_cycle_days 不可超過 baseline 的 120 日支持期。')
        if self.recommendation_rule not in ('plateau_lowest', 'exact_argmax'):
            raise ValueError('recommendation_rule 只能是 plateau_lowest 或 exact_argmax。')
        if self.market_path not in MARKET_PATHS:
            raise ValueError(f'market_path 只能是 {"、".join(MARKET_PATHS)}。')
        if not self.gbm_sigma_multiplier >= 0:
            raise ValueError('gbm_sigma_multiplier 不可為負。')
        if self.gbm_pooling not in ('none', 'high_uncertainty_to_median'):
            raise ValueError('gbm_pooling 只能是 none 或 high_uncertainty_to_median。')
        if self.rent_support not in ('grid_centers', 'bin_edges'):
            raise ValueError('rent_support 只能是 grid_centers 或 bin_edges。')
        if self.lambda0_calibration not in LAMBDA0_CALIBRATIONS:
            raise ValueError(f'lambda0_calibration 只能是 {list(LAMBDA0_CALIBRATIONS)}。')
        if not self.lambda0_multiplier > 0:
            raise ValueError('lambda0_multiplier 必須為正。')
        if not 0 < self.revenue_plateau_ratio <= 1:
            raise ValueError('revenue_plateau_ratio 必須介於 0 與 1。')

    def to_dict(self) -> dict:
        return asdict(self)


def candidate_p_grid(cfg: SimulationConfig, prop: PropertyInput) -> np.ndarray:
    n = int(round((cfg.p_max - cfg.p_min) / cfg.p_step)) + 1
    anchors = [cfg.p_min, prop.lower_rent_2023 / prop.point_rent_2023, 1.0,
               prop.upper_rent_2023 / prop.point_rent_2023, cfg.p_max]
    anchors = [x for x in anchors if cfg.p_min <= x <= cfg.p_max]
    return np.unique(np.round(np.r_[np.linspace(cfg.p_min, cfg.p_max, n), anchors], 8))


# --------------------------------------------------------------------------- scenarios (same RNG order as V15)
@dataclass
class ScenarioBank:
    f0_by_replication: np.ndarray
    f0_by_cycle: np.ndarray
    start_day_of_year: np.ndarray
    calendar_month_daily: np.ndarray
    relative_hpi_daily: np.ndarray
    event_thresholds: np.ndarray
    first_day_beyond_market_horizon: np.ndarray | None = None   # per cycle: first day (0-based) past the validated
                                                                # market horizon; failure_cutoff_days = never


def _truncated_standard_normal(rng, n, bound):
    z = rng.standard_normal(n)
    outside = np.abs(z) > bound
    while outside.any():                                   # rejection keeps the exact truncated-normal shape
        z[outside] = rng.standard_normal(int(outside.sum()))
        outside = np.abs(z) > bound
    return z


def _sample_f0(rng, prop, n, method, truncation_z=1.96):
    F, L, U = prop.point_rent_2023, prop.lower_rent_2023, prop.upper_rent_2023
    if method == 'point' or not L < U:
        return np.full(n, F)                               # degenerate interval -> nothing to sample (no RNG draw)
    if method == 'triangular':
        return rng.triangular(L, F, U, n)
    if method == 'uniform':
        return rng.uniform(L, U, n)
    # crqr_quantiles: two-piece log-normal with median F, P(F0 < L) = P(F0 > U) = (1 - coverage) / 2
    q = NormalDist().inv_cdf(0.5 + prop.coverage / 2)      # 1.645 for a 90% interval
    s_lo, s_hi = math.log(F / L) / q, math.log(U / F) / q
    z = _truncated_standard_normal(rng, n, truncation_z)
    return F * np.exp(np.where(z < 0, z * s_lo, z * s_hi))


_CALENDAR_CACHE: dict = {}


def _calendar_lookup(max_days, reference_year=2025):
    key = (max_days, reference_year)
    if key not in _CALENDAR_CACHE:
        origin = pd.Timestamp(reference_year, 1, 1)
        months = np.empty((365, max_days), np.uint8)
        offsets = np.empty((365, max_days), np.uint16)
        steps = np.arange(max_days)
        for start in range(365):
            dates = origin + pd.to_timedelta(start + steps, unit='D')
            months[start] = dates.month.to_numpy(np.uint8)
            serial = dates.year.to_numpy() * 12 + dates.month.to_numpy()
            offsets[start] = (serial - serial[0]).astype(np.uint16)
        _CALENDAR_CACHE[key] = (months, offsets)
    return _CALENDAR_CACHE[key]


def build_scenarios(prop: PropertyInput, gbm: dict, cfg: SimulationConfig, market: dict | None = None) -> ScenarioBank:
    """market = describe_market(...) (None or engine 'gbm' -> the GBM path from `gbm`, exactly as V16.0–V16.2)."""
    rng = np.random.default_rng(cfg.seed)
    R, K, D = cfg.n_replications, cfg.n_cycles, cfg.failure_cutoff_days
    N = R * K
    f0 = _sample_f0(rng, prop, R, cfg.f0_method, cfg.f0_truncation_z)
    if cfg.start_date_mode == 'fixed':
        fixed = pd.Timestamp(cfg.fixed_start_date)
        day = date(2025, fixed.month, min(fixed.day, calendar.monthrange(2025, fixed.month)[1]))
        starts = np.full(N, day.timetuple().tm_yday - 1, np.int16)
    else:
        starts = rng.integers(0, 365, size=N, dtype=np.int16)
    month_lookup, offset_lookup = _calendar_lookup(D)
    months = month_lookup[starts]
    offsets = offset_lookup[starts]
    horizon = int(offsets.max())
    shocks = rng.standard_normal((N, horizon))      # always drawn, so the threshold stream is the same for every market_path
    if market is not None and market.get('engine') == 'e2b1':
        if not cfg.gbm_enabled or horizon == 0:
            hpi_monthly = np.ones((N, horizon + 1), np.float32)
        else:
            if horizon > E2B1_MAX_HORIZON:
                raise ValueError(f'E2-B1 市場路徑最長 {E2B1_MAX_HORIZON} 個月；failure_cutoff_days 太長。')
            m = e2b1_multipliers(prop.city_code, market, N, horizon, market_seed(cfg.seed, prop.city_code))
            if cfg.gbm_sigma_multiplier != 1.0:                  # volatility sensitivity around the cross-path mean
                log_m = np.log(m)
                centre = log_m.mean(axis=0, keepdims=True)
                m = np.exp(centre + cfg.gbm_sigma_multiplier * (log_m - centre))
            hpi_monthly = m.astype(np.float32)
    else:
        mu = float(gbm['mu']) if cfg.gbm_enabled else 0.0
        sigma = float(gbm['sigma']) * cfg.gbm_sigma_multiplier if cfg.gbm_enabled else 0.0
        log_states = np.c_[np.zeros(N), np.cumsum(mu + sigma * shocks, axis=1)]   # mu is the monthly log-return mean
        hpi_monthly = np.exp(log_states).astype(np.float32)
    hpi_daily = np.take_along_axis(hpi_monthly, offsets, axis=1).astype(np.float32)
    thresholds = rng.exponential(1.0, (R, K)).astype(np.float32)
    limit = (market or {}).get('validated_horizon_months')
    first_beyond = np.full(N, D, np.int32)
    if limit is not None:
        beyond = offsets > int(limit)
        first_beyond = np.where(beyond.any(axis=1), beyond.argmax(axis=1), D).astype(np.int32)
    return ScenarioBank(f0, np.repeat(f0, K), starts, months, hpi_daily, thresholds, first_beyond)


# --------------------------------------------------------------------------- p-independent pieces
class PreparedProperty:
    """Everything that does not depend on the asking rent: F_t, λ0 along each path, rent-level support."""

    def __init__(self, prop: PropertyInput, params: HazardParameters, cfg: SimulationConfig):
        self.prop, self.params, self.cfg = prop, params, cfg
        gbm = params.gbm_for_city(prop.city_code, cfg.gbm_pooling)
        if cfg.market_path != 'gbm':                     # E2-B1 package next to the parameter folder (or $V16_MARKET_DIR)
            use_market_dir(resolve_market_dir(params.folder))
        self.market = describe_market(prop.city_code, cfg.market_path, gbm)
        self.bank = build_scenarios(prop, gbm, cfg, self.market)
        D = cfg.failure_cutoff_days
        self.fair = self.bank.f0_by_cycle[:, None] * self.bank.relative_hpi_daily          # float64, N x D
        rent_grid, cube = params.baseline_cube(prop.city_code, cfg.lambda0_scenario, cfg.lambda0_calibration,
                                               prop.property_type)
        self.rent_grid = rent_grid
        log_grid = np.log(rent_grid)
        self.listing_day = (np.arange(D, dtype=np.int32) % cfg.relist_cycle_days) + 1     # relist reset
        day_to_band = np.zeros(121, np.int8)
        for start, end, label in DURATION_BANDS:
            day_to_band[start:end + 1] = BAND_TO_INDEX[label]
        band = np.broadcast_to(day_to_band[np.minimum(self.listing_day, 120)][None, :], self.fair.shape)
        log_f = np.log(np.maximum(self.fair, 1e-12))
        if cfg.rent_support == 'bin_edges':
            # λ0 rent bins cover [first bin's lower edge, last bin's upper edge] (0.14x–10.8x the city reference rent);
            # beyond the outermost grid points (bin centres) λ0 stays at the bin-centre value.
            edge_low, edge_high = params.rent_support_log_edges(prop.city_code)
            inside = (log_f >= edge_low) & (log_f <= edge_high)
            log_f = np.clip(log_f, log_grid[0], log_grid[-1])
        else:                                                                              # V16.1: bin centres
            inside = (log_f >= log_grid[0]) & (log_f <= log_grid[-1])
        hi = np.clip(np.searchsorted(log_grid, log_f, side='right'), 1, len(log_grid) - 1)
        lo = hi - 1
        weight = np.divide(log_f - log_grid[lo], log_grid[hi] - log_grid[lo],
                           out=np.zeros_like(log_f), where=(log_grid[hi] > log_grid[lo]))
        months = self.bank.calendar_month_daily
        v0, v1 = cube[band, months, lo], cube[band, months, hi]
        base = np.exp(v0 + weight * (v1 - v0)).astype(np.float32)
        base[~inside] = np.nan
        self.base = base
        supported = inside & np.isfinite(base)
        self.supported_prefix = np.logical_and.accumulate(supported, axis=1)
        self.ever_unsupported = (~self.supported_prefix).any(axis=1)
        low, base_cal, high = params.calibration_factor_ci
        self.calibration_relative = {'low': low, 'base': base_cal, 'high': high}[cfg.calibration_scenario] / base_cal * cfg.lambda0_multiplier
        self.raise_elasticity = float(cfg.raise_elasticity if cfg.raise_elasticity is not None else params.raise_elasticity)
        self.cut_elasticity = float(cfg.cut_elasticity if cfg.cut_elasticity is not None
                                    else params.cut_elasticity_for(cfg.raise_elasticity))

    # ------------------------------------------------------------------ daily λ on a block of days
    def _daily_lambda(self, asking, rows, days):
        fair = self.fair[rows, days] if rows is not None else self.fair[:, days]
        pt = asking / np.maximum(fair, 1e-9)
        mult = np.empty(pt.shape, np.float64)
        up = pt >= 1
        mult[up] = pt[up] ** (-self.raise_elasticity)
        mult[~up] = pt[~up] ** (-self.cut_elasticity)
        base = self.base[rows, days] if rows is not None else self.base[:, days]
        prefix = self.supported_prefix[rows, days] if rows is not None else self.supported_prefix[:, days]
        return np.where(prefix, base * mult.astype(np.float32) * self.calibration_relative, 0.0)

    def simulate_policy(self, p: float, keep_details: bool = False):
        cfg, prop, bank = self.cfg, self.prop, self.bank
        R, K, D = cfg.n_replications, cfg.n_cycles, cfg.failure_cutoff_days
        N = R * K
        asking = float(p) * prop.point_rent_2023
        asking_display = asking * prop.display_scale_factor
        thresholds = bank.event_thresholds.reshape(N, 1)
        C = min(D, cfg.first_chunk_days)
        lam = self._daily_lambda(asking, None, slice(0, C))
        cumulative = np.cumsum(lam, axis=1, dtype=np.float64)
        reached = cumulative >= thresholds
        confirmed = reached.any(axis=1)
        first = reached.argmax(axis=1)
        if C < D and (~confirmed).any():
            rows = np.flatnonzero(~confirmed)
            lam2 = self._daily_lambda(asking, rows[:, None], np.arange(C, D)[None, :])
            cum2 = np.cumsum(np.concatenate([cumulative[rows, -1:], lam2], axis=1), axis=1)[:, 1:]
            reached2 = cum2 >= thresholds[rows]
            hit2 = reached2.any(axis=1)
            confirmed[rows[hit2]] = True
            first[rows[hit2]] = C + reached2[hit2].argmax(axis=1)
        model_oos = (~confirmed) & self.ever_unsupported
        beyond_day = bank.first_day_beyond_market_horizon
        beyond_share = (float(np.mean(np.where(confirmed, first >= beyond_day, beyond_day < D)))
                        if beyond_day is not None else 0.0)
        event_day = np.where(confirmed, first + 1, D).astype(np.int32)

        occupied_months = cfg.lease_days / (365.25 / 12.0)
        gross = np.where(confirmed, asking_display * occupied_months, 0.0)
        occupied_cost = np.where(confirmed, cfg.owner_monthly_cost_occupied * occupied_months, 0.0)
        vacancy = np.where(confirmed, event_day, D)
        reward = gross - occupied_cost - vacancy * cfg.vacancy_cost_per_day - np.where(confirmed, cfg.turnover_cost_per_success, 0.0)
        length = np.where(confirmed, event_day + cfg.lease_days, D).astype(float)

        reward_rk, length_rk = reward.reshape(R, K), length.reshape(R, K)
        vacancy_rk, confirmed_rk, oos_rk = vacancy.reshape(R, K), confirmed.reshape(R, K), model_oos.reshape(R, K)
        failed_rk = ~confirmed_rk
        annualized_rep = 365.25 * reward_rk.sum(axis=1) / length_rk.sum(axis=1)
        q10, q50, q90 = np.quantile(annualized_rep, [.10, .50, .90])
        se_rep = float(annualized_rep.std(ddof=1) / math.sqrt(R)) if R > 1 else np.nan
        total_reward, total_time = float(reward_rk.sum()), float(length_rk.sum())
        oos_share = float(oos_rk.mean())
        # vacancy is right-skewed (long tail up to the 730-day cutoff): report median and quartiles for display;
        # the mean stays as a backend field (it is what the revenue objective averages over).
        vac_q1, vac_median, vac_q3 = (float(v) for v in np.quantile(vacancy, [.25, .50, .75]))
        initial_supported = bool(self.params.initial_price_support(prop.city_code, prop.point_rent_2023, asking))
        summary = {
            'p_strategy': float(p),
            'asking_rent_2023': asking,
            'asking_rent_display': asking_display,
            'inside_CRQR': bool(prop.lower_rent_2023 <= asking <= prop.upper_rent_2023),
            'initial_inside_empirical_support': initial_supported,
            'policy_supported_for_recommendation': bool(initial_supported and oos_share <= cfg.max_model_out_of_support_share),
            'annualized_revenue_objective': 365.25 * total_reward / total_time,
            'mean_replication_annualized_revenue': float(annualized_rep.mean()),
            'median_annualized_revenue': float(q50),
            'p10_annualized_revenue': float(q10),
            'p90_annualized_revenue': float(q90),
            'se_mean_annualized_revenue': se_rep,
            'probability_confirmed': float(confirmed_rk.mean()),
            'probability_failure': float(failed_rk.mean()),
            'probability_model_out_of_support': oos_share,
            'share_cycles_beyond_market_horizon': beyond_share,
            'mean_vacancy_days': float(vacancy_rk.mean()),
            'mean_vacancy_days_confirmed': float(vacancy_rk[confirmed_rk].mean()) if confirmed_rk.any() else np.nan,
            'median_vacancy_days': vac_median,
            'q1_vacancy_days': vac_q1,
            'q3_vacancy_days': vac_q3,
            'mean_cycle_days': float(length_rk.mean()),
            'failed_cycles': int(failed_rk.sum()),
            'failed_cycle_days_in_denominator': float(length_rk[failed_rk].sum()),
            'total_reward': total_reward,
            'total_cycle_days': total_time,
        }
        details = None
        if keep_details:
            details = pd.DataFrame({
                'replication': np.repeat(np.arange(R), K), 'cycle': np.tile(np.arange(1, K + 1), R),
                'p_strategy': float(p), 'f0_2023': bank.f0_by_cycle, 'start_day_of_year': bank.start_day_of_year,
                'outcome': np.where(confirmed, 'confirmed', np.where(model_oos, 'model_out_of_support', 'cutoff')),
                'vacancy_days': vacancy, 'cycle_reward': reward, 'cycle_length_days': length})
        return summary, annualized_rep, details


def simulate_grid(prepared: PreparedProperty, p_grid: np.ndarray):
    rows, vectors = [], []
    for p in p_grid:
        summary, vector, _ = prepared.simulate_policy(float(p))
        rows.append(summary)
        vectors.append(vector)
    summary_df = pd.DataFrame(rows).sort_values('p_strategy').reset_index(drop=True)
    matrix = np.column_stack(vectors)
    order = np.argsort(np.asarray(p_grid, float))
    return summary_df, matrix[:, order]
