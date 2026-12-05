"""Batch simulation: many properties in one table -> one result row per property (+ policy curves, summary, figures).

    from hazard_v16.batch import read_batch_input, run_batch, write_batch_outputs
    table = read_batch_input('batch/範本_批次輸入.csv')
    batch = run_batch(table, mode='web', jobs=2)
    write_batch_outputs(batch, 'outputs/batch/my_run')

Command line: ``python batch_simulate.py <input.csv> [--mode web] [--jobs 2]`` (see batch_simulate.py).

Input columns (Chinese or English names; 2023 rent scale, the scale the hazard parameters use):
    city / 縣市                         city name (臺北市 / 台北市) or code (17)                       required
    point_rent_2023 / 點預測            ML point prediction                                         required*
    lower_rent_2023 / 下界              ML interval lower bound                                     required*
    upper_rent_2023 / 上界              ML interval upper bound                                     required*
    property_id / 物件編號              any label                                                   optional
    property_type / 物件類型            整層住家／獨立套房／分租套房／雅房 (套房、分租… also accepted); blank = the
                                       cell's type mix. Changes λ0 by the type factor (step 5)       optional
    coverage / 區間涵蓋率               nominal coverage of [lower, upper]; classmate CRQR = 0.90    optional (0.90)
    display_scale_factor / 顯示倍率     2026 display rent / 2023 rent (CPI); only changes displayed amounts   optional (1.0;
                                       or point_pred_2026 / point_pred_raw when the /predict columns are given)
    actual_asking_rent_2023 / 實際開價  a historical asking rent: the row also reports p = actual / point and the
                                       simulated rental probability and vacancy at that price         optional
  * or leave the three ML columns out and give the classmate model's native columns (縣市, 鄉鎮市区, 建築類型, 物件類型,
    坪數, ...); the batch then calls rent_predictor_model_final.py first (``ml_model_dir``), exactly like /predict.
"""
from __future__ import annotations

import json
import math
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from .api import elasticity_sensitivity, load_parameters, simulate_property
from .kernel import DEFAULT_SPEC, MODE_PRESETS, PropertyInput, SimulationConfig, normalize_spec

COLUMN_ALIASES = {
    'property_id': ['property_id', '物件編號', 'id', 'case_id'],
    'city': ['city', '縣市', 'city_name', 'city_code'],
    'point_rent_2023': ['point_rent_2023', '點預測', 'point_pred_raw', '預測月租金_2023尺度'],
    'lower_rent_2023': ['lower_rent_2023', '下界', 'interval_lower_raw', '預測下界_2023尺度'],
    'upper_rent_2023': ['upper_rent_2023', '上界', 'interval_upper_raw', '預測上界_2023尺度'],
    'coverage': ['coverage', '區間涵蓋率'],
    'display_scale_factor': ['display_scale_factor', '顯示倍率'],
    'actual_asking_rent_2023': ['actual_asking_rent_2023', '實際開價', 'asking_rent_2023'],
    'property_type': ['property_type', '物件類型'],
}
ML_COLUMNS = ('point_rent_2023', 'lower_rent_2023', 'upper_rent_2023')
STATUS_ZH = {
    'identified_plateau_preferred': '正式建議',
    'conditional_plateau_candidate': '條件式候選',
    'initial_input_outside_support': '只給診斷：點預測在價格支持外',
    'upper_search_boundary_unidentified': '只給診斷：最高點在搜尋上界',
    'lower_search_boundary_unidentified': '只給診斷：最高點在搜尋下界',
    'initial_support_boundary_unidentified': '只給診斷：最高點在價格支持邊界',
    'plateau_reaches_search_boundary': '只給診斷：收益平臺碰到搜尋邊界',
    'low_path_coverage': '只給診斷：路徑覆蓋不足',
    'behavioral_validation_failed': '只給診斷：價格方向檢查未過',
}


# --------------------------------------------------------------------------- input
def _pick(frame: pd.DataFrame, key: str):
    for name in COLUMN_ALIASES[key]:
        if name in frame.columns:
            return frame[name]
    return None


def read_batch_input(path: str | Path) -> pd.DataFrame:
    path = Path(path)
    if path.suffix.lower() in {'.xlsx', '.xls'}:
        return pd.read_excel(path)
    return pd.read_csv(path, encoding='utf-8-sig')


def predict_with_classmate_model(native: pd.DataFrame, ml_model_dir: str | Path) -> pd.DataFrame:
    """Run the classmate's rent_predictor_model_final.py on native columns (same as the website's /predict).

    Only the model's own input columns are passed (other columns such as 物件編號 are ignored); each row is predicted
    separately so one bad row does not stop the others (its error is kept in `ml_error`).
    """
    ml_model_dir = Path(ml_model_dir)
    if not (ml_model_dir / 'rent_predictor_model_final.py').is_file():
        raise FileNotFoundError(f'找不到同學模型：{ml_model_dir / "rent_predictor_model_final.py"}')
    sys.path.insert(0, str(ml_model_dir))
    import rent_predictor_model_final as predictor           # noqa: E402  (classmate's deploy script)
    bundle = predictor.load_bundle()
    columns = [c for c in native.columns if c in predictor.NATIVE_INPUT_COLUMNS]
    rows = []
    for index, record in native[columns].iterrows():
        one = pd.DataFrame([record.dropna().to_dict()])           # blank cells = not given (like the web form)
        try:
            out = predictor.predict_rent_with_interval(one, bundle).iloc[0]
            point = float(out['預測月租金_2023尺度'])
            rows.append({'point_rent_2023': point, 'lower_rent_2023': float(out['預測下界_2023尺度']),
                         'upper_rent_2023': float(out['預測上界_2023尺度']),
                         'display_scale_factor': float(out['預測月租金_CPI2026']) / point, 'coverage': 0.90, 'ml_error': ''})
        except Exception as error:
            rows.append({'point_rent_2023': np.nan, 'lower_rent_2023': np.nan, 'upper_rent_2023': np.nan,
                         'display_scale_factor': 1.0, 'coverage': 0.90, 'ml_error': f'ML：{error}'})
    return pd.DataFrame(rows, index=native.index)


def normalize_batch_input(table: pd.DataFrame, params=None, ml_model_dir: str | Path | None = None) -> pd.DataFrame:
    """Map aliases to standard columns; call the classmate model when the ML columns are missing."""
    params = params or load_parameters()
    if table.empty:
        raise ValueError('輸入表是空的。')
    out = pd.DataFrame(index=table.index)
    ids = _pick(table, 'property_id')
    out['property_id'] = ids.astype(str) if ids is not None else [f'case-{i + 1:04d}' for i in range(len(table))]
    city = _pick(table, 'city')
    if city is None:
        raise ValueError('輸入表需要「縣市」（city）欄位。')
    out['city_input'] = city.astype(str)
    has_ml = all(_pick(table, key) is not None for key in ML_COLUMNS)
    if has_ml:
        for key in ML_COLUMNS:
            out[key] = pd.to_numeric(_pick(table, key), errors='coerce')
        out['ml_source'] = 'input_table'
    else:
        if ml_model_dir is None:
            raise ValueError('輸入表沒有點預測／下界／上界；請補上，或用 --ml-dir 指向同學模型資料夾，讓程式先跑 ML。')
        predicted = predict_with_classmate_model(table, ml_model_dir)
        for key in predicted.columns:
            out[key] = predicted[key]
        out['ml_source'] = 'classmate_model'
    if _pick(table, 'display_scale_factor') is None and has_ml:
        for name in ('point_pred_2026', '預測月租金_CPI2026'):          # /predict output pasted as a table
            if name in table.columns:
                out['display_scale_factor'] = pd.to_numeric(table[name], errors='coerce') / out['point_rent_2023']
                break
    for key, default in [('coverage', 0.90), ('display_scale_factor', 1.0)]:
        column = _pick(table, key)
        if column is not None:
            out[key] = pd.to_numeric(column, errors='coerce').fillna(out[key] if key in out else default)
        elif key not in out:
            out[key] = default
    actual = _pick(table, 'actual_asking_rent_2023')
    out['actual_asking_rent_2023'] = pd.to_numeric(actual, errors='coerce') if actual is not None else np.nan
    ptype = _pick(table, 'property_type')
    out['property_type'] = ptype.where(ptype.notna(), None) if ptype is not None else None
    return out.reset_index(drop=True)


# --------------------------------------------------------------------------- one property
def _interp(curve: pd.DataFrame, p: float, column: str) -> float:
    ps = curve.p_strategy.to_numpy(float)
    if not np.isfinite(p) or p < ps.min() or p > ps.max():
        return float('nan')
    return float(np.interp(p, ps, curve[column].to_numpy(float)))


def simulate_one(record: dict, mode: str = 'web', overrides: dict | None = None, sensitivity: bool = False,
                 params_dir: str | None = None, keep_curve: bool = True, spec: str = DEFAULT_SPEC) -> dict:
    """Simulate one normalized record. Never raises: errors are returned in the 'error' field."""
    t0 = time.time()
    base = {'property_id': record['property_id'], 'city_input': record['city_input']}
    try:
        if record.get('ml_error'):
            raise ValueError(record['ml_error'])
        params = load_parameters(params_dir)
        code = params.city_code_from_any(record['city_input'])
        point, lower, upper = (float(record[k]) for k in ML_COLUMNS)
        if not all(math.isfinite(v) for v in (point, lower, upper)):
            raise ValueError('點預測／下界／上界有空值。')
        prop = PropertyInput(city_code=code, point_rent_2023=point, lower_rent_2023=min(lower, point),
                             upper_rent_2023=max(upper, point), display_scale_factor=float(record['display_scale_factor']),
                             coverage=float(record['coverage']), property_id=str(record['property_id']),
                             city_name=params.city_name(code), property_type=record.get('property_type'))
        spec = normalize_spec(spec)
        cfg = SimulationConfig.from_mode(mode, spec=spec, **(overrides or {}))
        result = simulate_property(prop, params, cfg)
        s, d = result.summary, result.decision
        one, pref, best = s.loc[d['p1_index']], s.loc[d['preferred_index']], s.loc[d['exact_argmax_index']]
        recommended = d['formal_p'] if d['formal_p'] is not None else d['conditional_p']
        failed_checks = [k for k, v in result.checks.items() if not v]
        actual = record.get('actual_asking_rent_2023')
        actual_p = float(actual) / point if actual is not None and np.isfinite(actual) else float('nan')
        row = {
            **base, 'city_code': code, 'city_name': prop.city_name, 'ml_source': record.get('ml_source', ''),
            'property_type': prop.property_type or '', 'spec': spec, 'lambda0_calibration': cfg.lambda0_calibration,
            'rent_support': cfg.rent_support, 'gbm_pooling': cfg.gbm_pooling, 'recommendation_rule': cfg.recommendation_rule,
            'market_path': cfg.market_path, 'market_model': d['market_path']['model'],
            'market_scenario': d['market_path']['scenario'],
            'market_validated_horizon_months': d['market_path']['validated_horizon_months'],
            'preferred_share_beyond_market_horizon': d['market_path']['preferred_share_cycles_beyond_validated_horizon'],
            'point_rent_2023': point, 'lower_rent_2023': prop.lower_rent_2023, 'upper_rent_2023': prop.upper_rent_2023,
            'coverage': prop.coverage, 'display_scale_factor': prop.display_scale_factor,
            'crqr_width_ratio': (prop.upper_rent_2023 - prop.lower_rent_2023) / point,
            'status': d['status'], 'status_zh': STATUS_ZH.get(d['status'], d['status']),
            'is_formal': d['formal_p'] is not None, 'recommended_p': recommended,
            'recommended_rent_display': float(pref.asking_rent_display) if recommended is not None else None,
            'preferred_p': d['preferred_p'], 'preferred_rent_display': float(pref.asking_rent_display),
            'exact_argmax_p': d['exact_argmax_p'], 'exact_argmax_rent_display': float(best.asking_rent_display),
            'plateau_p_min': d['plateau_p_min'], 'plateau_p_max': d['plateau_p_max'],
            'p1_probability_confirmed': float(one.probability_confirmed), 'p1_vacancy_days': float(one.mean_vacancy_days),
            'p1_vacancy_median_days': float(one.median_vacancy_days), 'p1_vacancy_q1_days': float(one.q1_vacancy_days),
            'p1_vacancy_q3_days': float(one.q3_vacancy_days),
            'p1_annual_revenue_display': float(one.annualized_revenue_objective),
            'preferred_probability_confirmed': float(pref.probability_confirmed),
            'preferred_vacancy_days': float(pref.mean_vacancy_days),
            'preferred_vacancy_median_days': float(pref.median_vacancy_days), 'preferred_vacancy_q1_days': float(pref.q1_vacancy_days),
            'preferred_vacancy_q3_days': float(pref.q3_vacancy_days),
            'preferred_annual_revenue_display': float(pref.annualized_revenue_objective),
            'preferred_revenue_vs_p1': float(pref.annualized_revenue_objective / one.annualized_revenue_objective - 1),
            'argmax_probability_confirmed': float(best.probability_confirmed),
            'argmax_vacancy_days': float(best.mean_vacancy_days),
            'argmax_vacancy_median_days': float(best.median_vacancy_days), 'argmax_vacancy_q1_days': float(best.q1_vacancy_days),
            'argmax_vacancy_q3_days': float(best.q3_vacancy_days),
            'actual_asking_rent_2023': float(actual) if np.isfinite(actual_p) else float('nan'),
            'actual_p': actual_p,
            'actual_probability_confirmed': _interp(s, actual_p, 'probability_confirmed'),
            'actual_vacancy_days': _interp(s, actual_p, 'mean_vacancy_days'),
            'actual_vacancy_median_days': _interp(s, actual_p, 'median_vacancy_days'),
            'actual_vacancy_q1_days': _interp(s, actual_p, 'q1_vacancy_days'),
            'actual_vacancy_q3_days': _interp(s, actual_p, 'q3_vacancy_days'),
            'actual_annual_revenue_display': _interp(s, actual_p, 'annualized_revenue_objective'),
            'path_coverage_grade': d['path_coverage_grade'],
            'warnings': '；'.join(d['warnings']),
            'market_notes': '；'.join(d.get('market_notes', [])),
            'checks_all_pass': not failed_checks, 'failed_checks': ','.join(failed_checks),
            'mode': mode, 'runtime_seconds': round(result.runtime_seconds, 2), 'error': '',
        }
        if sensitivity:
            sens = elasticity_sensitivity(prop, params, cfg)
            row['preferred_p_elasticity_ci_low'] = sens['elasticity_ci_low']['preferred_p']
            row['preferred_p_elasticity_ci_high'] = sens['elasticity_ci_high']['preferred_p']
        curve = None
        if keep_curve:
            curve = s[['p_strategy', 'asking_rent_display', 'annualized_revenue_objective', 'se_mean_annualized_revenue',
                       'probability_confirmed', 'median_vacancy_days', 'q1_vacancy_days', 'q3_vacancy_days',
                       'mean_vacancy_days', 'probability_model_out_of_support',
                       'initial_inside_empirical_support', 'in_99pct_revenue_plateau']].copy()
            curve.insert(0, 'property_id', prop.property_id)
        return {'row': row, 'curve': curve}
    except Exception as error:                      # keep going; the error is listed in the output
        return {'row': {**base, 'error': f'{type(error).__name__}: {error}', 'runtime_seconds': round(time.time() - t0, 2)},
                'curve': None}


# --------------------------------------------------------------------------- many properties
@dataclass
class BatchResult:
    results: pd.DataFrame
    curves: pd.DataFrame
    config: dict = field(default_factory=dict)

    @property
    def ok(self) -> pd.DataFrame:
        return self.results.loc[self.results.error.fillna('').eq('')]

    @property
    def errors(self) -> pd.DataFrame:
        return self.results.loc[self.results.error.fillna('').ne('')]


def default_jobs() -> int:
    return max(1, min(4, (os.cpu_count() or 2) // 2))


def run_batch(table: pd.DataFrame, mode: str = 'web', jobs: int | None = None, overrides: dict | None = None,
              sensitivity: bool = False, keep_curves: bool = True, params_dir: str | None = None,
              ml_model_dir: str | Path | None = None, progress: bool = True, spec: str = DEFAULT_SPEC) -> BatchResult:
    if mode not in MODE_PRESETS:
        raise ValueError(f'mode 只能是 {list(MODE_PRESETS)}')
    spec = normalize_spec(spec)
    probe = SimulationConfig.from_mode(mode, spec=spec, **(overrides or {}))   # fail fast on a bad override
    params = load_parameters(params_dir)
    records = normalize_batch_input(table, params, ml_model_dir).to_dict('records')
    jobs = jobs or default_jobs()
    t0 = time.time()
    outputs: list[dict | None] = [None] * len(records)
    kwargs = dict(mode=mode, overrides=overrides, sensitivity=sensitivity, params_dir=params_dir, keep_curve=keep_curves,
                  spec=spec)

    def report(done):
        if progress and (done == len(records) or done % max(1, len(records) // 20) == 0):
            elapsed = time.time() - t0
            print(f'  {done}/{len(records)} 筆完成（{elapsed:.0f} 秒）', flush=True)

    if jobs == 1 or len(records) == 1:
        for i, record in enumerate(records):
            outputs[i] = simulate_one(record, **kwargs)
            report(i + 1)
    else:
        with ProcessPoolExecutor(max_workers=jobs) as pool:
            futures = {pool.submit(simulate_one, record, **kwargs): i for i, record in enumerate(records)}
            for done, future in enumerate(as_completed(futures), start=1):
                outputs[futures[future]] = future.result()
                report(done)
    results = pd.DataFrame([o['row'] for o in outputs])
    curves = [o['curve'] for o in outputs if o['curve'] is not None]
    curves = pd.concat(curves, ignore_index=True) if curves else pd.DataFrame()
    config = {'mode': mode, **MODE_PRESETS[mode], 'overrides': overrides or {}, 'jobs': jobs, 'sensitivity': sensitivity,
              'parameter_version': params.version, 'raise_elasticity': params.raise_elasticity,
              'cut_elasticity': params.cut_elasticity_for((overrides or {}).get('raise_elasticity')),
              'f0_method': (overrides or {}).get('f0_method', SimulationConfig().f0_method),
              'spec': spec, 'lambda0_calibration': probe.lambda0_calibration, 'rent_support': probe.rent_support,
              'recommendation_rule': probe.recommendation_rule,
              'n_input_rows': len(records), 'elapsed_seconds': round(time.time() - t0, 1)}
    return BatchResult(results, curves, config)


# --------------------------------------------------------------------------- summaries
def _q(series, q):
    series = pd.to_numeric(series, errors='coerce').dropna()
    return float(series.quantile(q)) if len(series) else float('nan')


def city_summary(ok: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for (code, name), g in ok.groupby(['city_code', 'city_name'], sort=False):
        rows.append({
            'city_code': code, 'city_name': name, 'n': len(g),
            'formal_share': float(g.is_formal.mean()),
            'preferred_p_median': _q(g.preferred_p, .5), 'preferred_p_mean': float(g.preferred_p.mean()),
            'preferred_p_min': float(g.preferred_p.min()), 'preferred_p_max': float(g.preferred_p.max()),
            'share_preferred_below_1': float((g.preferred_p < 0.995).mean()),
            'share_preferred_above_1_2': float((g.preferred_p > 1.2).mean()),
            'argmax_p_median': _q(g.exact_argmax_p, .5), 'argmax_p_max': float(g.exact_argmax_p.max()),
            'p1_vacancy_median_days_median': _q(g.p1_vacancy_median_days, .5),
            'preferred_vacancy_median_days_median': _q(g.preferred_vacancy_median_days, .5),
            'preferred_probability_confirmed_mean': float(g.preferred_probability_confirmed.mean()),
            'actual_p_median': _q(g.actual_p, .5),
        })
    return pd.DataFrame(rows).sort_values('preferred_p_median').reset_index(drop=True)


def _fmt(x, digits=2):
    return '—' if x is None or (isinstance(x, float) and not math.isfinite(x)) else f'{x:.{digits}f}'


def summary_markdown(batch: BatchResult, title: str = 'V16 批次模擬結果') -> str:
    ok, errors, cfg = batch.ok, batch.errors, batch.config
    lines = [f'# {title}', '',
             f'- 模式：{cfg["mode"]}（{cfg["n_replications"]} 次 × {cfg["n_cycles"]} 輪，p 步長 {cfg["p_step"]}）；'
             f'漲價彈性 {cfg["raise_elasticity"]}、降價 {cfg["cut_elasticity"]:.2f}；F0：{cfg["f0_method"]}；'
             f'{normalize_spec(cfg.get("spec", DEFAULT_SPEC))}（λ0 校準 {cfg.get("lambda0_calibration", "none")}、租金支持 {cfg.get("rent_support", "grid_centers")}、'
             f'市場路徑 {cfg.get("market_path", "gbm")}）'
             + (f'；覆寫設定 {cfg["overrides"]}' if cfg['overrides'] else ''),
             f'- 物件：輸入 {cfg["n_input_rows"]} 筆，成功 {len(ok)} 筆，錯誤 {len(errors)} 筆；耗時 {cfg["elapsed_seconds"]} 秒（{cfg["jobs"]} 個行程）',
             '']
    if ok.empty:
        lines.append('沒有成功的物件。')
        return '\n'.join(lines)
    checks_ok = bool(ok.checks_all_pass.all())
    lines += ['## 總覽', '',
              '| 項目 | 結果 |', '|---|---|',
              f'| 模擬自我檢查全部通過 | {"是" if checks_ok else "否：" + "、".join(ok.loc[~ok.checks_all_pass, "property_id"].astype(str).head(10))} |',
              f'| 正式建議比例 | {ok.is_formal.mean():.0%} |',
              f'| 平臺最低 p（建議）中位數／平均 | {_q(ok.preferred_p, .5):.2f}／{ok.preferred_p.mean():.3f} |',
              f'| 建議 p < 1 ／ 1–1.2 ／ > 1.2 | {(ok.preferred_p < 0.995).mean():.0%}／'
              f'{((ok.preferred_p >= 0.995) & (ok.preferred_p <= 1.2)).mean():.0%}／{(ok.preferred_p > 1.2).mean():.0%} |',
              f'| 精確最高點中位數／最大 | {_q(ok.exact_argmax_p, .5):.2f}／{ok.exact_argmax_p.max():.2f} |',
              f'| 精確最高點 ≥ 1.6 的物件 | {int((ok.exact_argmax_p >= 1.6 - 1e-9).sum())} 筆 |',
              f'| p=1 空屋天數中位數（各物件的中位數，再取中位數） | {_q(ok.p1_vacancy_median_days, .5):.0f} 天 |',
              f'| 建議價空屋天數中位數（同上） | {_q(ok.preferred_vacancy_median_days, .5):.0f} 天 |',
              f'| 建議價收益比 p=1 高（中位數） | {_q(ok.preferred_revenue_vs_p1, .5):+.1%} |', '']
    status = ok.status_zh.value_counts()
    lines += ['## 判定狀態', '', '| 狀態 | 筆數 | 比例 |', '|---|---|---|']
    lines += [f'| {k} | {v} | {v / len(ok):.0%} |' for k, v in status.items()] + ['']
    by_city = city_summary(ok)
    lines += ['## 各城市', '',
              '| 城市 | 筆數 | 正式建議 | 建議 p 中位數（範圍） | 建議 p<1 | 最高點中位數／最大 | p=1 空屋中位數 | 建議價空屋中位數 | 建議價出租機率 |',
              '|---|---|---|---|---|---|---|---|---|']
    for r in by_city.itertuples():
        lines.append(f'| {r.city_name} | {r.n} | {r.formal_share:.0%} | {r.preferred_p_median:.2f}（{r.preferred_p_min:.2f}–{r.preferred_p_max:.2f}） | '
                     f'{r.share_preferred_below_1:.0%} | {r.argmax_p_median:.2f}／{r.argmax_p_max:.2f} | '
                     f'{r.p1_vacancy_median_days_median:.0f} 天 | {r.preferred_vacancy_median_days_median:.0f} 天 | {r.preferred_probability_confirmed_mean:.1%} |')
    lines.append('')
    if ok.actual_p.notna().any():
        a = ok.loc[ok.actual_p.notna()]
        lines += ['## 和實際開價比較', '',
                  f'- 有實際開價的物件 {len(a)} 筆：實際 p（實際開價／點預測）中位數 {_q(a.actual_p, .5):.2f}（10%–90%：'
                  f'{_q(a.actual_p, .1):.2f}–{_q(a.actual_p, .9):.2f}）；建議 p 中位數 {_q(a.preferred_p, .5):.2f}。',
                  f'- 實際開價下模擬空屋天數中位數 {_q(a.actual_vacancy_median_days, .5):.0f} 天；建議價 {_q(a.preferred_vacancy_median_days, .5):.0f} 天。',
                  '- 實際 p 超出搜尋範圍（0.75–1.60）時，實際開價下的模擬值留空。', '']
    if len(errors):
        lines += ['## 錯誤', '', '| 物件 | 錯誤 |', '|---|---|']
        lines += [f'| {r.property_id} | {r.error} |' for r in errors.itertuples()] + ['']
    lines += ['## 欄位說明（results.csv）', '',
              '- `preferred_p`：99% 收益平臺內最低 p（正式建議用的價格）；`recommended_p` 只在正式建議或條件式候選時有值。',
              '- `exact_argmax_p`：模擬年收益最高的 p；`plateau_p_min`–`plateau_p_max`：收益在最高點 99% 以內的範圍。',
              '- `*_probability_confirmed`：兩年（730 天）內確認出租的機率。',
              '- `*_vacancy_median_days`／`*_vacancy_q1_days`／`*_vacancy_q3_days`：空屋天數的中位數與第一、第三四分位數'
              '（一半的模擬結果落在 Q1–Q3 之間；顯示用）。',
              '- `*_vacancy_days`：平均空屋天數（後台用；失敗以 730 天計，會被少數很久才租出的情況拉高）。',
              '- `*_annual_revenue_display`：年化收益（顯示尺度＝2023 租金 × 顯示倍率）；`preferred_revenue_vs_p1`：建議價比 p=1 多（少）的年收益比例。',
              '- `actual_*`：在實際開價下的模擬結果（由 p 網格內插）。',
              '- `checks_all_pass`：模擬自我檢查（收益恆等式、重新刊登、機率合法、價格方向…）全部為真。']
    return '\n'.join(lines)


def make_batch_figures(batch: BatchResult, out_dir: str | Path) -> list[Path]:
    """Three single-series charts (matplotlib optional)."""
    try:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
    except ImportError:
        return []
    ok = batch.ok
    if ok.empty:
        return []
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for font in ['Microsoft JhengHei', 'Noto Sans CJK TC', 'PingFang TC', 'Heiti TC']:
        plt.rcParams['font.sans-serif'] = [font] + plt.rcParams['font.sans-serif']
    plt.rcParams.update({'axes.unicode_minus': False, 'axes.spines.top': False, 'axes.spines.right': False,
                         'axes.edgecolor': '#8a8984', 'axes.labelcolor': '#52514e', 'xtick.color': '#52514e',
                         'ytick.color': '#52514e', 'axes.titlesize': 12, 'axes.titleweight': 'bold'})
    blue, ref, grid = '#2a78d6', '#8a8984', '#e6e5e0'
    paths = []

    fig, ax = plt.subplots(figsize=(7.5, 4.2))
    bins = np.arange(0.74, 1.62, 0.02)
    ax.hist(ok.preferred_p, bins=bins, color=blue, edgecolor='white', linewidth=1.5)
    ax.axvline(1.0, color=ref, lw=1.2, ls='--')
    ax.set_xlabel('建議開價倍數 p（99% 收益平臺內最低 p）')
    ax.set_ylabel('物件數')
    ax.set_title(f'建議 p 的分布（{len(ok)} 筆，中位數 {ok.preferred_p.median():.2f}）', loc='left')
    ax.grid(axis='y', color=grid, lw=0.8)
    ax.set_axisbelow(True)
    fig.tight_layout()
    paths.append(out_dir / 'fig1_建議p分布.png')
    fig.savefig(paths[-1], dpi=150)
    plt.close(fig)

    by_city = city_summary(ok)
    order = by_city.city_name.tolist()
    fig, ax = plt.subplots(figsize=(7.5, max(3.0, 0.32 * len(order) + 1.2)))
    for i, name in enumerate(order):
        values = ok.loc[ok.city_name == name, 'preferred_p'].to_numpy()
        jitter = (np.random.default_rng(i).random(len(values)) - 0.5) * 0.35
        ax.scatter(values, i + jitter, s=16, color=blue, alpha=0.55, linewidths=0)
        ax.plot([np.median(values)] * 2, [i - 0.32, i + 0.32], color='#0b0b0b', lw=2)
    ax.axvline(1.0, color=ref, lw=1.2, ls='--')
    ax.set_yticks(range(len(order)), [f'{n}（{c}）' for n, c in zip(order, by_city.n)])
    ax.set_xlabel('建議開價倍數 p（黑線＝中位數）')
    ax.set_title('各城市建議 p', loc='left')
    ax.grid(axis='x', color=grid, lw=0.8)
    ax.set_axisbelow(True)
    fig.tight_layout()
    paths.append(out_dir / 'fig2_各城市建議p.png')
    fig.savefig(paths[-1], dpi=150)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(7.5, 4.2))
    ax.scatter(ok.p1_vacancy_median_days, ok.preferred_p, s=14, color=blue, alpha=0.45, linewidths=0)
    ax.axhline(1.0, color=ref, lw=1.2, ls='--')
    ax.set_xscale('log')
    ax.set_xlabel('照點預測開價（p=1）時的空屋天數中位數（對數軸）')
    ax.set_ylabel('建議 p')
    ax.set_title('越難租的物件，建議 p 越低', loc='left')
    ax.grid(color=grid, lw=0.8)
    ax.set_axisbelow(True)
    fig.tight_layout()
    paths.append(out_dir / 'fig3_空屋天數與建議p.png')
    fig.savefig(paths[-1], dpi=150)
    plt.close(fig)
    return paths


def write_batch_outputs(batch: BatchResult, out_dir: str | Path, title: str = 'V16 批次模擬結果',
                        figures: bool = True) -> Path:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    batch.results.to_csv(out_dir / 'results.csv', index=False, encoding='utf-8-sig')
    if not batch.curves.empty:
        batch.curves.to_csv(out_dir / 'policy_curves.csv', index=False, encoding='utf-8-sig')
    if not batch.ok.empty:
        city_summary(batch.ok).to_csv(out_dir / 'city_summary.csv', index=False, encoding='utf-8-sig')
    (out_dir / 'run_config.json').write_text(json.dumps(batch.config, ensure_ascii=False, indent=2), encoding='utf-8')
    (out_dir / 'summary.md').write_text(summary_markdown(batch, title), encoding='utf-8')
    if figures:
        make_batch_figures(batch, out_dir)
    return out_dir
