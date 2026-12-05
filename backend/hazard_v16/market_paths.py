"""V16.3 market paths: the classmate's E2-B1 city-specific rent dynamics (動態模型交接 v2) as H_t in F_t = F0 × H_t.

Source: parameters/market_e2b1/ is the classmate's portable package (simulate_rent.py + models/city_XX.json + docs),
copied unchanged; every file is checked against the package's own manifest.json (SHA-256). Nothing is re-estimated.

market_path (SimulationConfig field)
    'gbm'                      V16.0–V16.2: city GBM from city_gbm_v16.csv (monthly Gaussian log shocks accumulate)
    'e2b1_primary'             V16.3 main: each city's registered primary model through the classmate's simulate_primary
                               (7 Trend cities: historical-residual IID around the trend; 基隆／新竹縣: SS M2 latent state;
                               8 ARIMA cities, 新北 Trend+AR(1), 臺中 M4: observed-index proxy)
    'e2b1_primary_trend_mean'  sensitivity: as e2b1_primary, but the 7 Trend cities use the deterministic Trend mean
    'e2b1_ss_latent'           sensitivity: SS M2 latent market state for all 19 cities (observation noise R removed)
Cities outside the classmate's 19 (澎湖 15, 金門 23) keep the V16.2 GBM (median of the standard cities, through
gbm_pooling) under every E2-B1 option, and the result carries a warning.

Paths are monthly multipliers M(path, h) = I(T+h) / I(T), h = 0..H, M(., 0) = 1, from the classmate's frozen origin
2023-12 (the hazard parameters are on the 2023 scale as well). The kernel indexes them by the calendar-month offset
from each cycle's start day, exactly like the GBM path, so H_t still steps once per calendar month. Every cycle gets
its own path and the bank is shared by every p (common random numbers). The market paths use their own RNG stream
(seeded from cfg.seed and the city), so F0, start days and Exp(1) thresholds are identical for every market_path:
comparisons between market paths are paired.

The classmate validated 基隆／新竹縣 (SS) only for h1–3 and 臺中 (M4) only for h1–6; longer vacancies keep the same
model as a conditional extrapolation (his stated use) and the result reports the share of cycles that reach it.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import sys
from functools import lru_cache
from pathlib import Path

import numpy as np

PACKAGE_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MARKET_DIR = PACKAGE_ROOT / 'parameters' / 'market_e2b1'
MARKET_DIR = DEFAULT_MARKET_DIR
MARKET_DIR_ENV = 'V16_MARKET_DIR'
MARKET_PATHS = ('gbm', 'e2b1_primary', 'e2b1_primary_trend_mean', 'e2b1_ss_latent')
MARKET_PATH_LABELS = {
    'gbm': 'GBM（V16.0–V16.2）',
    'e2b1_primary': '同學 E2-B1 分城市主模型',
    'e2b1_primary_trend_mean': '同學主模型；Trend 7 城改用 Trend 均值',
    'e2b1_ss_latent': '19 城 SS 潛在市場（扣觀測雜訊）',
}
E2B1_ORIGIN = '2023-12'
E2B1_MAX_HORIZON = 33
# Validated horizons the classmate states for his provisional primaries (README, city_model_selection.csv):
# 基隆市／新竹縣 SS M2 h1–3, 臺中市 M4 h1–6. Other primaries have no stated limit ("long horizons are conditional").
PRIMARY_VALIDATED_HORIZON = {7: 3, 13: 3, 16: 6}
GBM_SOURCE_ZH = {'city': '該城市 GBM', 'median of standard-quality cities': '其他城市 GBM 中位數'}


class MarketPackageError(ValueError):
    """The vendored E2-B1 package is missing or does not match its manifest."""


def resolve_market_dir(parameter_dir=None) -> Path:
    """Folder of the E2-B1 package: $V16_MARKET_DIR, else 'market_e2b1' next to the hazard parameter folder
    (parameters/market_e2b1 in this package, input/market_e2b1 in the website backend), else the package default."""
    candidates = [Path(os.environ[MARKET_DIR_ENV])] if os.environ.get(MARKET_DIR_ENV) else []
    if parameter_dir is not None:
        candidates.append(Path(parameter_dir).resolve().parent / 'market_e2b1')
    candidates.append(DEFAULT_MARKET_DIR)
    for candidate in candidates:
        if (candidate / 'manifest.json').is_file():
            return candidate.resolve()
    return candidates[0].resolve()


def use_market_dir(path) -> Path:
    """Point the E2-B1 loader at another folder (clears the caches when it changes)."""
    global MARKET_DIR
    path = Path(path).resolve()
    if path != Path(MARKET_DIR).resolve():
        MARKET_DIR = path
        for cached in (verify_package, _module, available_cities, city_info, _cached_multipliers):
            cached.cache_clear()
    return MARKET_DIR


@lru_cache(maxsize=1)
def verify_package() -> dict:
    """SHA-256 of every vendored file against the classmate's manifest.json (CRLF-tolerant). Returns the manifest."""
    manifest_path = MARKET_DIR / 'manifest.json'
    if not manifest_path.is_file():
        raise MarketPackageError(f'找不到 {manifest_path}；E2-B1 市場路徑需要 parameters/market_e2b1/。')
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    required = ['simulate_rent.py', 'city_model_selection.csv'] + [k for k in manifest if k.startswith('models/')]
    for rel in required:
        path = MARKET_DIR / rel
        if not path.is_file():
            raise MarketPackageError(f'E2-B1 市場模型缺少 {rel}')
        data = path.read_bytes()
        if manifest.get(rel) not in (hashlib.sha256(data).hexdigest(), hashlib.sha256(data.replace(b'\r\n', b'\n')).hexdigest()):
            raise MarketPackageError(f'{rel} 與同學交接包 manifest 不符（檔案被修改過？）')
    return manifest


@lru_cache(maxsize=1)
def _module():
    verify_package()
    spec = importlib.util.spec_from_file_location('hazard_v16_e2b1_simulate_rent', MARKET_DIR / 'simulate_rent.py')
    module = importlib.util.module_from_spec(spec)
    previous, sys.dont_write_bytecode = sys.dont_write_bytecode, True     # keep the parameter folder free of .pyc files
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    module.ROOT = MARKET_DIR             # the classmate's loader reads ROOT / 'models' / 'city_XX.json'
    return module


@lru_cache(maxsize=1)
def available_cities() -> frozenset:
    return frozenset(int(p.stem.split('_')[1]) for p in (MARKET_DIR / 'models').glob('city_*.json'))


@lru_cache(maxsize=32)
def city_info(code: int) -> dict:
    city = _module().load_city(int(code))
    primary = city['primary_model']
    if primary == 'Trend':
        primary_scenario = 'Trend_residual_iid'                     # simulate_primary(trend_sampling='iid')
    elif primary == 'State-Space':
        primary_scenario = 'SS_latent'
    else:
        primary_scenario = primary.replace('+', '_plus_') + '_observed_proxy'
    return {'city': city['city'], 'primary_model': primary, 'primary_label': city.get('primary_label', primary),
            'primary_scenario': primary_scenario, 'applicable_horizon_text': city.get('applicable_horizon', ''),
            'version': city.get('version', 'E2-B1'), 'origin': city.get('origin', E2B1_ORIGIN),
            'scenario_metadata': city['scenario_metadata']}


def market_seed(seed: int, city_code: int) -> int:
    """Market-path RNG seed: separate from the V15/V16 stream, reproducible from cfg.seed and the city."""
    return int(np.random.SeedSequence([int(seed), 202312, int(city_code)]).generate_state(1, dtype=np.uint32)[0])


def describe_market(city_code: int, market_path: str, gbm: dict) -> dict:
    """Which market path a city gets under market_path (no simulation). gbm = params.gbm_for_city(code, pooling)."""
    if market_path not in MARKET_PATHS:
        raise ValueError(f'market_path 只能是 {"、".join(MARKET_PATHS)}。')
    if market_path != 'gbm':
        verify_package()            # a missing package must fail loudly, never fall back to the GBM silently
    code = int(city_code)
    if market_path == 'gbm' or code not in available_cities():
        fallback = market_path != 'gbm'
        return {'market_path': market_path, 'label': MARKET_PATH_LABELS[market_path], 'engine': 'gbm',
                'model': 'GBM', 'scenario': 'GBM', 'target': 'Observed_HPI_GBM',
                'source': GBM_SOURCE_ZH.get(gbm.get('source', 'city'), gbm.get('source', '')),
                'gbm_mu': float(gbm['mu']), 'gbm_sigma': float(gbm['sigma']),
                'validated_horizon_months': None, 'fallback_to_gbm': fallback, 'version': 'city_gbm_v16', 'origin': None}
    info = city_info(code)
    if market_path == 'e2b1_ss_latent':
        scenario, model = 'SS_latent', 'State-Space'
    elif market_path == 'e2b1_primary_trend_mean' and info['primary_model'] == 'Trend':
        scenario, model = 'Trend_mean', 'Trend'
    else:
        scenario, model = info['primary_scenario'], info['primary_model']
    role = info['scenario_metadata'].get(scenario, {})
    is_primary = scenario == info['primary_scenario']
    return {'market_path': market_path, 'label': MARKET_PATH_LABELS[market_path], 'engine': 'e2b1',
            'model': model, 'scenario': scenario, 'target': role.get('Target', ''),
            'source': f"同學 E2-B1（{info['primary_label']}）" if is_primary else f'同學 E2-B1 {scenario}（敏感度）',
            'is_city_primary': is_primary,
            'validated_horizon_months': PRIMARY_VALIDATED_HORIZON.get(code) if is_primary else None,
            'applicable_horizon_text': info['applicable_horizon_text'],
            'fallback_to_gbm': False, 'version': info['version'], 'origin': info['origin']}


@lru_cache(maxsize=64)
def _cached_multipliers(code: int, scenario: str, use_primary_entry: bool, n_paths: int, horizon: int, seed: int):
    module = _module()
    if use_primary_entry:
        result = module.simulate_primary(code, trend_sampling='iid', horizon=horizon, n_paths=n_paths, seed=seed,
                                         starting_rent=1.0)
    else:
        result = module.simulate_paths(code, scenario, horizon=horizon, n_paths=n_paths, seed=seed, starting_rent=1.0)
    if result['metadata']['Scenario'] != scenario:
        raise MarketPackageError(f"E2-B1 情境不符：預期 {scenario}，收到 {result['metadata']['Scenario']}")
    m = np.asarray(result['multipliers'], dtype=np.float64)
    if m.shape[0] == 1:                                            # Trend_mean: one deterministic path
        m = np.repeat(m, n_paths, axis=0)
    if m.shape != (n_paths, horizon + 1) or not np.isfinite(m).all() or (m <= 0).any() or not np.all(m[:, 0] == 1):
        raise MarketPackageError('E2-B1 市場路徑形狀或數值不合法。')
    m.setflags(write=False)
    return m


def e2b1_multipliers(city_code: int, market: dict, n_paths: int, horizon: int, seed: int) -> np.ndarray:
    """(n_paths, horizon + 1) monthly multipliers for the scenario chosen by describe_market (read-only, cached)."""
    if market.get('engine') != 'e2b1':
        raise ValueError('e2b1_multipliers 只用在 E2-B1 市場路徑。')
    if not 1 <= int(horizon) <= E2B1_MAX_HORIZON:
        raise ValueError(f'E2-B1 市場路徑最長 {E2B1_MAX_HORIZON} 個月（起點 {E2B1_ORIGIN}）；請縮短 failure_cutoff_days。')
    use_primary_entry = bool(market.get('is_city_primary')) and market['scenario'] != 'Trend_mean'
    return _cached_multipliers(int(city_code), market['scenario'], use_primary_entry, int(n_paths), int(horizon), int(seed))
