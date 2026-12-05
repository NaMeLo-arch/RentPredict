"""Decision layer (same contract as V15): exact argmax, 99% revenue plateau, paired one-SE set, formal status.

Formal recommendation = the lowest p inside the 99% revenue plateau (cfg.recommendation_rule='plateau_lowest',
V16.1) or the exact argmax itself ('exact_argmax', V16.2), only if the exact argmax is interior (not at a search
or support boundary), path coverage is high and the price-direction check passes. The 99% plateau is always reported
(it is the "reasonable price range" shown next to the recommendation).
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

STATUS_TEXT = {
    'identified_plateau_preferred': '精確最高點位於內部；依契約選擇 99% 收益平臺內最低 p，路徑覆蓋與方向檢查通過。',
    'conditional_plateau_candidate': '平臺最低 p 候選有 1%～10% 動態路徑離開租金支持，列為條件式候選。',
    'initial_input_outside_support': '所有候選 p 的初始狀態都在經驗支持外，只輸出診斷。',
    'upper_search_boundary_unidentified': '精確最高點位於搜尋上界，未識別有限最佳點；上界不是推薦。',
    'lower_search_boundary_unidentified': '精確最高點位於搜尋下界，未識別有限最佳點；下界不是推薦。',
    'initial_support_boundary_unidentified': '精確最高點位於初始經驗支持邊界，無法判定邊界外收益。',
    'plateau_reaches_search_boundary': '99% 收益平臺延伸到搜尋邊界；依契約不把邊界候選列為正式推薦。',
    'low_path_coverage': '平臺最低 p 候選有超過 10% 動態路徑離開租金支持，只輸出診斷。',
    'behavioral_validation_failed': '價格方向檢查出現反向上升，不輸出正式推薦。',
}


STATUS_TEXT_ARGMAX = {
    'identified_plateau_preferred': '精確最高點位於內部；建議價＝精確最高點（收益最高的 p），路徑覆蓋與方向檢查通過。',
    'conditional_plateau_candidate': '精確最高點有 1%～10% 動態路徑離開租金支持，列為條件式候選。',
    'low_path_coverage': '精確最高點有超過 10% 動態路徑離開租金支持，只輸出診斷。',
}


def add_policy_diagnostics(summary_df: pd.DataFrame, cfg) -> tuple[pd.DataFrame, pd.DataFrame]:
    df = summary_df.copy()
    prob = np.clip(df.probability_confirmed.to_numpy(float), 1e-8, None)
    df['confirmed_probability_elasticity'] = np.gradient(np.log(prob), np.log(df.p_strategy.to_numpy(float)))
    df['path_coverage_grade'] = np.select(
        [df.probability_model_out_of_support <= cfg.max_model_out_of_support_share,
         df.probability_model_out_of_support <= cfg.moderate_model_out_of_support_share], ['high', 'moderate'], 'low')
    df['strict_path_coverage'] = df.initial_inside_empirical_support & df.probability_model_out_of_support.le(cfg.max_model_out_of_support_share)
    rows = []
    supported = df.loc[df.initial_inside_empirical_support].sort_values('p_strategy')
    for left, right in zip(supported.iloc[:-1].itertuples(index=False), supported.iloc[1:].itertuples(index=False)):
        increase = float(right.probability_confirmed - left.probability_confirmed)
        comparable = bool(max(left.probability_model_out_of_support, right.probability_model_out_of_support)
                          <= cfg.moderate_model_out_of_support_share)
        rows.append({'p_left': float(left.p_strategy), 'p_right': float(right.p_strategy),
                     'confirmed_probability_increase': increase, 'comparable_path_coverage': comparable,
                     'violation': bool(comparable and increase > cfg.max_allowed_confirmed_increase)})
    return df, pd.DataFrame(rows)


def decide(summary_df: pd.DataFrame, revenue_matrix: np.ndarray, behavior: pd.DataFrame, prop, cfg) -> tuple[pd.DataFrame, dict]:
    df = summary_df.copy()
    supported = df.loc[df.initial_inside_empirical_support]
    initial_support_available = not supported.empty
    pool = supported if initial_support_available else df
    best_index = int(pool.annualized_revenue_objective.idxmax())
    best = df.loc[best_index]
    best_p = float(best.p_strategy)
    max_revenue = float(best.annualized_revenue_objective)
    threshold = max_revenue - (1.0 - cfg.revenue_plateau_ratio) * max(abs(max_revenue), 1.0)
    plateau_index = pool.index[pool.annualized_revenue_objective.ge(threshold)]
    df['in_99pct_revenue_plateau'] = df.index.isin(plateau_index)

    best_vector = revenue_matrix[:, best_index]
    one_se = np.zeros(len(df), bool)
    for j, row in df.iterrows():
        diff = revenue_matrix[:, j] - best_vector
        se = float(diff.std(ddof=1) / math.sqrt(len(diff))) if len(diff) > 1 else np.nan
        one_se[j] = bool(row.initial_inside_empirical_support and (j == best_index or (np.isfinite(se) and diff.mean() >= -se)))
    df['in_paired_one_se_set'] = one_se

    plateau = df.loc[df.in_99pct_revenue_plateau]
    rule = getattr(cfg, 'recommendation_rule', 'plateau_lowest')
    preferred_index = best_index if rule == 'exact_argmax' else int(plateau.p_strategy.idxmin())
    preferred = df.loc[preferred_index]
    preferred_p = float(preferred.p_strategy)
    grid_min, grid_max = float(df.p_strategy.min()), float(df.p_strategy.max())
    at_lower, at_upper = bool(np.isclose(best_p, grid_min)), bool(np.isclose(best_p, grid_max))
    preferred_at_boundary = bool(rule != 'exact_argmax' and (np.isclose(preferred_p, grid_min) or np.isclose(preferred_p, grid_max)))
    pool_p = np.sort(pool.p_strategy.to_numpy(float))
    at_support_boundary = bool(initial_support_available and not (at_lower or at_upper)
                               and (np.isclose(best_p, pool_p.min()) or np.isclose(best_p, pool_p.max())))
    coverage = str(preferred.path_coverage_grade)
    violations = int(behavior.violation.sum()) if len(behavior) else 0

    if not initial_support_available:
        status = 'initial_input_outside_support'
    elif at_upper:
        status = 'upper_search_boundary_unidentified'
    elif at_lower:
        status = 'lower_search_boundary_unidentified'
    elif at_support_boundary:
        status = 'initial_support_boundary_unidentified'
    elif preferred_at_boundary:
        status = 'plateau_reaches_search_boundary'
    elif coverage == 'low':
        status = 'low_path_coverage'
    elif violations > 0:
        status = 'behavioral_validation_failed'
    elif coverage == 'moderate':
        status = 'conditional_plateau_candidate'
    else:
        status = 'identified_plateau_preferred'
    formal_p = preferred_p if status == 'identified_plateau_preferred' else None
    conditional_p = preferred_p if status == 'conditional_plateau_candidate' else None

    warnings = []
    if preferred_p > cfg.thin_price_data_p:
        warnings.append(f'建議 p={preferred_p:.2f} 高於 {cfg.thin_price_data_p:.2f}：同物件漲價資料約九成在 +20% 以內，此區段彈性屬外推，請搭配敏感度結果解讀。')
    if not bool(preferred.inside_CRQR):
        warnings.append('建議開價位於 ML 預測區間（CRQR）之外。')
    one = df.iloc[(df.p_strategy - 1.0).abs().argmin()]
    decision = {
        'status': status,
        'reason': (STATUS_TEXT_ARGMAX.get(status, STATUS_TEXT[status]) if rule == 'exact_argmax' else STATUS_TEXT[status]),
        'recommendation_rule': rule,
        'formal_p': formal_p, 'conditional_p': conditional_p,
        'preferred_p': preferred_p, 'preferred_index': preferred_index,
        'exact_argmax_p': best_p, 'exact_argmax_index': best_index,
        'plateau_threshold': threshold,
        'plateau_p_min': float(plateau.p_strategy.min()), 'plateau_p_max': float(plateau.p_strategy.max()),
        'one_se_p_values': df.loc[df.in_paired_one_se_set, 'p_strategy'].astype(float).tolist(),
        'preferred_in_one_se_set': bool(preferred.in_paired_one_se_set),
        'path_coverage_grade': coverage,
        'behavioral_violations': violations,
        'behavioral_validation_passed': bool(len(behavior) > 0 and violations == 0),
        'at_upper_search_boundary': at_upper, 'at_lower_search_boundary': at_lower,
        'at_initial_support_boundary': at_support_boundary, 'preferred_at_search_boundary': preferred_at_boundary,
        'supported_p_range': [float(pool_p.min()), float(pool_p.max())] if initial_support_available else None,
        'p1_index': int(one.name), 'warnings': warnings,
        'crqr_p_range': [prop.lower_rent_2023 / prop.point_rent_2023, prop.upper_rent_2023 / prop.point_rent_2023],
    }
    return df, decision
