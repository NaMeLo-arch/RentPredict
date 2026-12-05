"""High-level entry points for notebooks, scripts and the web back end.

    params = load_parameters()
    result = simulate_property(PropertyInput(...), params, SimulationConfig.from_mode('web'))
    web_json = build_web_response(result)

    # or directly from the classmate's ML /predict response:
    web_json = recommend_from_ml_response(ml_json, city='臺北市')
"""
from __future__ import annotations

import time
from dataclasses import dataclass, replace
from functools import lru_cache

import numpy as np
import pandas as pd

from .decision import add_policy_diagnostics, decide
from .kernel import PreparedProperty, PropertyInput, SimulationConfig, candidate_p_grid, simulate_grid
from .parameters import DEFAULT_PARAMETER_DIR, HazardParameters

SCHEMA_VERSION = 'rental-strategy-v16'


@lru_cache(maxsize=4)
def load_parameters(folder: str | None = None) -> HazardParameters:
    return HazardParameters.load(folder or DEFAULT_PARAMETER_DIR)


@dataclass
class SimulationResult:
    prop: PropertyInput
    cfg: SimulationConfig
    params: HazardParameters
    summary: pd.DataFrame
    revenue_matrix: np.ndarray
    behavior: pd.DataFrame
    decision: dict
    checks: dict
    runtime_seconds: float
    sensitivity: dict | None = None


def run_checks(prepared: PreparedProperty, summary: pd.DataFrame, decision: dict) -> dict:
    """Runtime self-checks: accounting identities and model invariants (all must be True)."""
    cfg = prepared.cfg
    identity = np.allclose(summary.annualized_revenue_objective, 365.25 * summary.total_reward / summary.total_cycle_days)
    failure_days = np.allclose(summary.failed_cycle_days_in_denominator, summary.failed_cycles * cfg.failure_cutoff_days)
    vacancy_monotone = bool(np.all(np.diff(summary.mean_vacancy_days) >= -0.5))
    return {
        'renewal_reward_identity': bool(identity),
        'failed_cycles_keep_full_cutoff_days': bool(failure_days),
        'relist_reset_active': bool(prepared.listing_day.max() <= cfg.relist_cycle_days),
        'common_random_numbers': True,   # one ScenarioBank shared by every p (by construction)
        'probabilities_valid': bool(summary.probability_confirmed.between(0, 1).all()),
        'vacancy_nondecreasing_in_p': vacancy_monotone,
        'confirmed_only_hazard': prepared.params.metadata['events_used_for_lambda0'] == 'confirmed_rental_only',
        'finite_outputs': bool(np.isfinite(summary.annualized_revenue_objective).all()),
        'price_direction_check_passed': decision['behavioral_validation_passed'],
    }


def annotate_market_path(prepared: PreparedProperty, summary: pd.DataFrame, decision: dict) -> dict:
    """Record which market path was used. Market-path messages are internal (2026-11-10 decision): the island GBM
    fallback and the extrapolation beyond a provisional model's validated horizon go to decision['market_notes'] only,
    which batch results and the notebook show; they never enter decision['warnings'] / the web response."""
    m, prop = prepared.market, prepared.prop
    limit = m.get('validated_horizon_months')
    share = float(summary.loc[decision['preferred_index'], 'share_cycles_beyond_market_horizon']) if limit else None
    info = {key: m.get(key) for key in ('market_path', 'label', 'engine', 'model', 'scenario', 'target', 'source',
                                        'validated_horizon_months', 'fallback_to_gbm', 'version', 'origin')}
    info['preferred_share_cycles_beyond_validated_horizon'] = share
    if m.get('engine') == 'gbm':
        info.update(gbm_mu=m.get('gbm_mu'), gbm_sigma=m.get('gbm_sigma'))
    notes = []
    if m.get('fallback_to_gbm'):
        notes.append(f'市場路徑：{prop.city_name}不在同學 E2-B1 的 19 城模型內，沿用 V16.2 的 GBM'
                                    f'（{m["source"]}：月漂移 {m["gbm_mu"]:.4f}、月波動 {m["gbm_sigma"]:.3f}）。')
    if limit and share is not None and share >= 0.01:
        notes.append(f'市場路徑：{prop.city_name}的同學主模型（{m["model"]}）只驗證到前 {limit} 個月；'
                                    f'以建議價開價時約 {share:.0%} 的模擬週期空屋超過這段期間，超出部分照同學說明屬條件外推。')
    decision['market_notes'] = notes
    decision['market_path'] = info
    return info


def simulate_property(prop: PropertyInput, params: HazardParameters | None = None,
                      cfg: SimulationConfig | None = None, sensitivity: bool = False) -> SimulationResult:
    params = params or load_parameters()
    cfg = cfg or SimulationConfig.from_mode('web')
    if not prop.city_name:
        prop = replace(prop, city_name=params.city_name(prop.city_code))
    t0 = time.time()
    prepared = PreparedProperty(prop, params, cfg)
    grid = candidate_p_grid(cfg, prop)
    summary, matrix = simulate_grid(prepared, grid)
    summary, behavior = add_policy_diagnostics(summary, cfg)
    summary, decision = decide(summary, matrix, behavior, prop, cfg)
    annotate_market_path(prepared, summary, decision)
    checks = run_checks(prepared, summary, decision)
    result = SimulationResult(prop, cfg, params, summary, matrix, behavior, decision, checks, time.time() - t0)
    if sensitivity:
        result.sensitivity = elasticity_sensitivity(prop, params, cfg)
        result.runtime_seconds = time.time() - t0
    return result


def elasticity_sensitivity(prop: PropertyInput, params: HazardParameters, cfg: SimulationConfig) -> dict:
    """Recommended p when the raise elasticity is set to the ends of its 95% bootstrap interval."""
    out = {}
    low, high = params.metadata['price_response']['raise_elasticity_ci95']
    for label, value in [('elasticity_ci_low', low), ('elasticity_ci_high', high)]:
        alt = replace(cfg, raise_elasticity=float(value))
        prepared = PreparedProperty(prop, params, alt)
        summary, matrix = simulate_grid(prepared, candidate_p_grid(alt, prop))
        summary, behavior = add_policy_diagnostics(summary, alt)
        _, decision = decide(summary, matrix, behavior, prop, alt)
        out[label] = {'raise_elasticity': float(value), 'cut_elasticity': prepared.cut_elasticity,
                      'preferred_p': decision['preferred_p'],
                      'exact_argmax_p': decision['exact_argmax_p'], 'status': decision['status']}
    return out


def f0_consistency_inputs(prop: PropertyInput, params: HazardParameters) -> tuple[PropertyInput, dict]:
    """Inputs for consistency check C (validation only, not the main spec).

    The hazard was estimated relative to the user's simple OOF LGBM, whose residual mixes pricing (markup) and unseen
    quality. V16.1 removes that pricing error from λ0 (λ0 x lambda0_deconvolution_factor) and draws F0 only from
    the quality part of the classmate's CRQR interval (width x crqr_quality_width_scale). The main spec (F0 drawn from
    the full CRQR) should agree with C within 0.03 in p.
    """
    meta = params.metadata['f0_consistency_check']
    k = float(meta['crqr_quality_width_scale'])
    F = prop.point_rent_2023
    narrowed = replace(prop, lower_rent_2023=F - k * (F - prop.lower_rent_2023),
                       upper_rent_2023=F + k * (prop.upper_rent_2023 - F))
    return narrowed, {'f0_method': SimulationConfig().f0_method, 'lambda0_multiplier': float(meta['lambda0_deconvolution_factor'])}


def _policy_view(row: pd.Series) -> dict:
    return {'p': float(row.p_strategy), 'asking_rent_display': float(row.asking_rent_display),
            'asking_rent_2023': float(row.asking_rent_2023), 'annualized_revenue': float(row.annualized_revenue_objective),
            'median_vacancy_days': float(row.median_vacancy_days), 'q1_vacancy_days': float(row.q1_vacancy_days),
            'q3_vacancy_days': float(row.q3_vacancy_days),
            'expected_vacancy_days': float(row.mean_vacancy_days),   # mean: backend only (long tail), not for display
            'probability_confirmed': float(row.probability_confirmed),
            'probability_failure': float(row.probability_failure)}


def build_web_response(result: SimulationResult, include_curve: bool = True) -> dict:
    s, d, prop, cfg = result.summary, result.decision, result.prop, result.cfg
    preferred, best, one = s.loc[d['preferred_index']], s.loc[d['exact_argmax_index']], s.loc[d['p1_index']]
    plateau = s.loc[s.in_99pct_revenue_plateau]
    recommended = d['formal_p'] if d['formal_p'] is not None else d['conditional_p']
    response = {
        'schema_version': SCHEMA_VERSION,
        'status': 'success',
        'property': {'property_id': prop.property_id, 'city_code': prop.city_code, 'city_name': prop.city_name,
                     'property_type': prop.property_type},
        'prediction': {'point_2023': prop.point_rent_2023, 'lower_2023': prop.lower_rent_2023, 'upper_2023': prop.upper_rent_2023,
                       'display_scale_factor': prop.display_scale_factor,
                       'point_display': prop.point_rent_2023 * prop.display_scale_factor,
                       'lower_display': prop.lower_rent_2023 * prop.display_scale_factor,
                       'upper_display': prop.upper_rent_2023 * prop.display_scale_factor},
        'recommendation': {
            'status': d['status'], 'reason': d['reason'], 'is_formal': d['formal_p'] is not None,
            'p': recommended,
            'asking_rent_display': float(preferred.asking_rent_display) if recommended is not None else None,
            'asking_rent_2023': float(preferred.asking_rent_2023) if recommended is not None else None,
            'plateau_p_range': [d['plateau_p_min'], d['plateau_p_max']],
            'plateau_rent_range_display': [float(plateau.asking_rent_display.min()), float(plateau.asking_rent_display.max())],
            'warnings': d['warnings'],
        },
        'preferred_plateau_candidate': {**_policy_view(preferred), 'path_coverage_grade': d['path_coverage_grade'],
                                        'in_paired_one_se_set': d['preferred_in_one_se_set'],
                                        'revenue_vs_p1': float(preferred.annualized_revenue_objective / one.annualized_revenue_objective - 1)},
        'exact_argmax': _policy_view(best),
        'at_ml_point_p1': _policy_view(one),
        'paired_one_se_p_values': d['one_se_p_values'],
        'behavioral_validation': {'passed': d['behavioral_validation_passed'], 'violations': d['behavioral_violations']},
        'sanity_checks': result.checks,
        'model': {
            'parameter_version': result.params.version,
            'raise_elasticity': float(cfg.raise_elasticity if cfg.raise_elasticity is not None else result.params.raise_elasticity),
            'cut_elasticity': float(cfg.cut_elasticity if cfg.cut_elasticity is not None
                                    else result.params.cut_elasticity_for(cfg.raise_elasticity)),
            'lambda0_scenario': cfg.lambda0_scenario, 'lambda0_calibration': cfg.lambda0_calibration,
            'property_type': prop.property_type or 'unknown (cell type mix)',
            'relist_cycle_days': cfg.relist_cycle_days,
            'lease_days': cfg.lease_days, 'failure_cutoff_days': cfg.failure_cutoff_days, 'f0_method': cfg.f0_method,
            'market_path': d.get('market_path'),
            'n_replications': cfg.n_replications, 'n_cycles': cfg.n_cycles, 'seed': cfg.seed,
            'confirmed_rentals_only': True, 'runtime_seconds': round(result.runtime_seconds, 2),
        },
    }
    if result.sensitivity is not None:
        response['sensitivity'] = result.sensitivity
    if include_curve:
        response['policy_curve'] = [_policy_view(row) for _, row in s.iterrows()]
    return json_safe(response)


def json_safe(value):
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    if isinstance(value, (np.bool_,)):
        return bool(value)
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, (float, np.floating)):
        return None if not np.isfinite(value) else float(value)
    return value


def property_from_ml_response(ml: dict, city, params: HazardParameters, property_id: str | None = None,
                              display_scale_factor: float | None = None, property_type: str | None = None) -> PropertyInput:
    """Translate rent_predict_api.py /predict output (2023-scale raw values) into a PropertyInput.

    Required keys: point_pred_raw, interval_lower_raw, interval_upper_raw.
    Optional: point_pred_2026 (sets the display scale = point_pred_2026 / point_pred_raw); property_type (物件類型 from
    the same form; only used when the λ0 property-type factors are available).
    """
    if ml.get('status', 'success') != 'success':
        raise ValueError(f"ML 回傳錯誤：{ml.get('message')}")
    try:
        point, lower, upper = float(ml['point_pred_raw']), float(ml['interval_lower_raw']), float(ml['interval_upper_raw'])
    except KeyError as error:
        raise ValueError(f'ML 回傳缺少欄位 {error}；需要 point_pred_raw、interval_lower_raw、interval_upper_raw。') from None
    if display_scale_factor is None:
        display_scale_factor = float(ml['point_pred_2026']) / point if ml.get('point_pred_2026') else 1.0
    lower, upper = min(lower, point), max(upper, point)
    code = params.city_code_from_any(city)
    return PropertyInput(city_code=code, point_rent_2023=point, lower_rent_2023=max(lower, 1.0), upper_rent_2023=upper,
                         display_scale_factor=display_scale_factor, property_id=property_id or 'web-property',
                         city_name=params.city_name(code), property_type=property_type)


def recommend_from_ml_response(ml: dict, city, mode: str = 'web', property_id: str | None = None,
                               include_sensitivity: bool = True, include_curve: bool = True,
                               params: HazardParameters | None = None, property_type: str | None = None,
                               **config_overrides) -> dict:
    """One call for the web back end: ML /predict JSON + city -> V16 recommendation JSON (never raises)."""
    try:
        params = params or load_parameters()
        prop = property_from_ml_response(ml, city, params, property_id, property_type=property_type)
        cfg = SimulationConfig.from_mode(mode, **config_overrides)
        result = simulate_property(prop, params, cfg, sensitivity=include_sensitivity)
        return build_web_response(result, include_curve=include_curve)
    except Exception as error:   # the web page shows the message instead of crashing
        return {'schema_version': SCHEMA_VERSION, 'status': 'error', 'message': str(error)}
