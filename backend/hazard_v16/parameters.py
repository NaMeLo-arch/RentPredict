"""Load and validate the V16 hazard parameter folder (parameters/hazard_v16).

The folder is produced by estimation/04_build_parameter_folder.py. Nothing here re-estimates anything.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

PACKAGE_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PARAMETER_DIR = PACKAGE_ROOT / 'parameters' / 'hazard_v16'

DURATION_BANDS = [(1, 7, 'd01_07'), (8, 14, 'd08_14'), (15, 21, 'd15_21'), (22, 28, 'd22_28'),
                  (29, 30, 'd29_30'), (31, 33, 'd31_33_expiry'), (34, 45, 'd34_45'),
                  (46, 60, 'd46_60'), (61, 90, 'd61_90'), (91, 120, 'd91_120')]
BAND_TO_INDEX = {label: i for i, (_, _, label) in enumerate(DURATION_BANDS)}

REQUIRED_FILES = {
    'metadata': 'hazard_parameters_v16.json',
    'contract': 'simulation_input_contract_v16.json',
    'baseline': 'baseline_lambda0_v16.csv',
    'city_reference': 'city_reference_rent_v16.csv',
    'gbm': 'city_gbm_v16.csv',
    'rent_bins': 'rent_bin_edges_v16.csv',
    'demand_scale': 'city_rent_demand_scale_v16.csv',
    'price_support': 'price_support_v16.csv',
}
OPTIONAL_FILES = {
    'calibration': 'lambda0_calibration_v16.csv',          # V16.2 candidate: city x rent multipliers (step 5)
    'type_factor': 'property_type_factor_v16.csv',         # property-type factors at the λ0 grid points (step 5)
}
LAMBDA0_CALIBRATIONS = ('none', 'city_rent')
PROPERTY_TYPES = ('整層住家', '獨立套房', '分租套房', '雅房')
PROPERTY_TYPE_ALIASES = {'0': '整層住家', '1': '獨立套房', '2': '分租套房', '3': '雅房', '整層': '整層住家', '整戶': '整層住家',
                         '整層住宅': '整層住家', '套房': '獨立套房', '獨套': '獨立套房', '分套': '分租套房', '分租': '分租套房'}


def normalize_property_type(value) -> str | None:
    """'獨立套房' / '套房' / 1 -> '獨立套房'; None / '' / NaN -> None (unknown: use the cell's type mix)."""
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    text = str(value).strip()
    if text in ('', 'nan', 'None'):
        return None
    if text.endswith('.0') and text[:-2].isdigit():
        text = text[:-2]
    text = PROPERTY_TYPE_ALIASES.get(text, text)
    if text not in PROPERTY_TYPES:
        raise ValueError(f'物件類型只能是 {"、".join(PROPERTY_TYPES)}（或留空）；收到「{value}」。')
    return text


LAMBDA0_COLUMNS = {
    'broker_reference': 'lambda0_broker_reference',               # V16 main
    'observed_mix': 'lambda0_observed_mix',                       # = V15 calibrated baseline (lower level)
    'broker_reference_interaction': 'lambda0_broker_reference_interaction',  # robustness
}


class ParameterContractError(ValueError):
    """Raised when the parameter folder does not satisfy the V16 contract."""


def normalize_city_name(name: str) -> str:
    text = str(name).strip().replace('台', '臺').replace(' ', '')
    return text


@dataclass
class HazardParameters:
    folder: Path
    metadata: dict
    contract: dict
    baseline: pd.DataFrame
    city_reference: pd.DataFrame
    gbm: pd.DataFrame
    rent_bins: pd.DataFrame
    demand_scale: pd.DataFrame
    price_support: pd.DataFrame
    calibration: pd.DataFrame | None = None
    type_factor: pd.DataFrame | None = None
    _city_cache: dict = field(default_factory=dict, repr=False)

    # ------------------------------------------------------------------ loading
    @classmethod
    def load(cls, folder: str | Path | None = None) -> 'HazardParameters':
        folder = Path(folder) if folder else DEFAULT_PARAMETER_DIR
        missing = [name for name in REQUIRED_FILES.values() if not (folder / name).exists()]
        if missing:
            raise ParameterContractError(f'參數資料夾 {folder} 缺少：{missing}')
        read = lambda key: pd.read_csv(folder / REQUIRED_FILES[key], encoding='utf-8-sig')
        params = cls(
            folder=folder,
            metadata=json.loads((folder / REQUIRED_FILES['metadata']).read_text(encoding='utf-8')),
            contract=json.loads((folder / REQUIRED_FILES['contract']).read_text(encoding='utf-8')),
            baseline=read('baseline'), city_reference=read('city_reference'), gbm=read('gbm'),
            rent_bins=read('rent_bins'), demand_scale=read('demand_scale'), price_support=read('price_support'),
            calibration=pd.read_csv(folder / OPTIONAL_FILES['calibration'], encoding='utf-8-sig')
            if (folder / OPTIONAL_FILES['calibration']).exists() else None,
            type_factor=pd.read_csv(folder / OPTIONAL_FILES['type_factor'], encoding='utf-8-sig')
            if (folder / OPTIONAL_FILES['type_factor']).exists() else None,
        )
        params.validate()
        return params

    def validate(self) -> None:
        meta = self.metadata
        if not str(meta.get('model_version', '')).startswith('v16'):
            raise ParameterContractError('hazard_parameters_v16.json 的 model_version 不是 v16。')
        if meta.get('events_used_for_lambda0') != 'confirmed_rental_only':
            raise ParameterContractError('V16 λ0 只能使用確認出租事件。')
        price = meta['price_response']
        if not (price['raise_elasticity'] > 1.0 and price['cut_elasticity'] >= 0):
            raise ParameterContractError('漲價彈性必須大於 1、降價彈性不可為負。')
        needed = {'city_code', 'rent_bin', 'fhat_2023', 'duration_band', 'calendar_month', *LAMBDA0_COLUMNS.values()}
        absent = needed - set(self.baseline.columns)
        if absent:
            raise ParameterContractError(f'baseline 缺少欄位：{sorted(absent)}')
        for column in LAMBDA0_COLUMNS.values():
            values = self.baseline[column].to_numpy(float)
            if not (np.isfinite(values).all() and (values > 0).all() and values.max() < 1.0):
                raise ParameterContractError(f'{column} 必須是 0～1 之間的有限正值（每日強度）。')
        expected_rows = self.baseline.city_code.nunique() * len(DURATION_BANDS) * 12 * self.rent_bins.shape[0]
        if len(self.baseline) != expected_rows:
            raise ParameterContractError(f'baseline 格點不完整：{len(self.baseline)} 列，應為 {expected_rows}。')
        cities = set(self.baseline.city_code)
        if not cities <= set(self.gbm.city_code) or not cities <= set(self.city_reference.city_code):
            raise ParameterContractError('GBM 或城市參考租金缺少部分城市。')

    # ------------------------------------------------------------------ lookups
    @property
    def version(self) -> str:
        return str(self.metadata['model_version'])

    @property
    def raise_elasticity(self) -> float:
        return float(self.metadata['price_response']['raise_elasticity'])

    @property
    def cut_elasticity(self) -> float:
        return float(self.metadata['price_response']['cut_elasticity'])

    @property
    def cut_to_raise_ratio(self) -> float | None:
        ratio = self.metadata['price_response'].get('cut_to_raise_ratio')
        return None if ratio is None else float(ratio)

    def cut_elasticity_for(self, raise_override: float | None = None) -> float:
        """Cut-side elasticity. With an overridden raise elasticity (sensitivity runs) the cut side keeps the same
        cut/raise ratio, because both come from the same attenuation correction."""
        if raise_override is None or self.cut_to_raise_ratio is None:
            return self.cut_elasticity
        return self.cut_to_raise_ratio * float(raise_override)

    @property
    def calibration_factor_ci(self) -> tuple[float, float, float]:
        cal = self.metadata['lambda0']['temporal_calibration']
        return float(cal['factor_ci_low']), float(cal['factor']), float(cal['factor_ci_high'])

    def city_codes(self) -> list[int]:
        return sorted(int(c) for c in self.baseline.city_code.unique())

    def city_name(self, code: int) -> str:
        row = self.city_reference.loc[self.city_reference.city_code.eq(int(code))]
        return str(row.city_name.iloc[0]) if len(row) else f'city_{code}'

    def city_reference_rent(self, code: int) -> float:
        return float(self.city_reference.loc[self.city_reference.city_code.eq(int(code)), 'city_reference_fhat'].iloc[0])

    def city_code_from_any(self, city) -> int:
        """Accept a code (17, '17') or a name ('臺北市', '台北市', '臺北')."""
        if isinstance(city, (int, np.integer)) or (isinstance(city, str) and city.strip().isdigit()):
            code = int(city)
            if code not in self.city_codes():
                raise ValueError(f'V16 參數沒有 city_code={code}。')
            return code
        target = normalize_city_name(city)
        names = {normalize_city_name(n): int(c) for c, n in zip(self.city_reference.city_code, self.city_reference.city_name)}
        if target in names:
            return names[target]
        short = {k.rstrip('市縣'): v for k, v in names.items()}
        if target.rstrip('市縣') in short:
            return short[target.rstrip('市縣')]
        raise ValueError(f'無法辨識縣市「{city}」；可用：{sorted(names)}')

    def rent_support_log_edges(self, code: int) -> tuple[float, float]:
        """log rent range covered by the λ0 rent bins for this city: [lowest bin's lower edge, highest bin's upper edge]."""
        log_ref = math.log(self.city_reference_rent(code))
        return (log_ref + float(self.rent_bins.edge_low.min()), log_ref + float(self.rent_bins.edge_high.max()))

    def gbm_for_city(self, code: int, pooling: str = 'none') -> dict:
        """Monthly GBM (mu, sigma) of the city's rent index.

        pooling='high_uncertainty_to_median' (V16.2 candidate): cities flagged high_uncertainty (澎湖 23 monthly
        returns, σ 0.35; 金門 σ 0.48) use the median μ and σ of the standard-quality cities instead of their own noisy
        estimates, which otherwise make simulated market rents explode and push the optimum to the search boundary.
        """
        row = self.gbm.loc[self.gbm.city_code.eq(int(code))].iloc[0]
        out = {'mu': float(row.mu), 'sigma': float(row.sigma), 'quality_flag': str(row.quality_flag),
               'n_returns': int(row.n_returns), 'source': 'city'}
        if pooling == 'high_uncertainty_to_median' and out['quality_flag'] != 'standard':
            standard = self.gbm.loc[self.gbm.quality_flag.eq('standard')]
            out.update(mu=float(standard.mu.median()), sigma=float(standard.sigma.median()),
                       source='median of standard-quality cities')
        elif pooling not in ('none', 'high_uncertainty_to_median'):
            raise ValueError('gbm_pooling 只能是 none 或 high_uncertainty_to_median。')
        return out

    def initial_price_support(self, code: int, fair_rent: float, asking_rent: float) -> bool:
        """Empirical price support at the start of the listing (V15 rule, kept in V16).

        The asking rent must lie inside the 1%–99% range of where listings that actually rented were priced,
        for this city and rent level (expressed in the V15 demand-scale coordinate zD). Outside this range the
        hazard would be extrapolated, so such p are excluded from the economic search (never clipped).
        """
        edges = np.r_[self.rent_bins.edge_low.to_numpy(float), self.rent_bins.edge_high.to_numpy(float)[-1]]
        rp = math.log(fair_rent / self.city_reference_rent(code))
        if not (edges[0] <= rp <= edges[-1]):
            return False
        rent_bin = int(np.clip(np.searchsorted(edges, rp, side='left') - 1, 0, len(edges) - 2))
        row = self.demand_scale.loc[self.demand_scale.city_code.eq(int(code)) & self.demand_scale.rent_bin.eq(rent_bin)].iloc[0]
        log_p = math.log(asking_rent / fair_rent)
        z = log_p / float(row.demand_scale_high_log if log_p >= 0 else row.demand_scale_low_log)
        grid = self.price_support.sort_values('rent_position')
        z_min, z_max = self.metadata['price_support']['z_grid_bounds']
        if not (grid.rent_position.iloc[0] <= rp <= grid.rent_position.iloc[-1] and z_min <= z <= z_max):
            return False
        low = float(np.interp(rp, grid.rent_position, grid.support_z_low))
        high = float(np.interp(rp, grid.rent_position, grid.support_z_high))
        return bool(low <= z <= high)

    def baseline_cube(self, code: int, scenario: str = 'broker_reference', calibration: str = 'none',
                      property_type: str | None = None):
        """Return (rent_grid, log_intensity[band, month(1..12), rent_grid]) for one city and λ0 scenario.

        calibration='city_rent' multiplies each rent grid point by its city x rent calibration factor (V16.2
        candidate); property_type multiplies by the type factor of that grid point (unknown type = the cell's mix = 1).
        The kernel interpolates log λ0 between grid points, so both factors are interpolated the same way.
        """
        key = (int(code), scenario, calibration, property_type)
        if key in self._city_cache:
            return self._city_cache[key]
        if scenario not in LAMBDA0_COLUMNS:
            raise ValueError(f'lambda0_scenario 只能是 {list(LAMBDA0_COLUMNS)}')
        if calibration not in LAMBDA0_CALIBRATIONS:
            raise ValueError(f'lambda0_calibration 只能是 {list(LAMBDA0_CALIBRATIONS)}')
        column = LAMBDA0_COLUMNS[scenario]
        city = self.baseline.loc[self.baseline.city_code.eq(int(code))]
        rent_grid = np.sort(city.fhat_2023.unique().astype(float))
        bins = city.drop_duplicates('fhat_2023').set_index('fhat_2023').rent_bin.reindex(rent_grid).to_numpy(int)
        cube = np.full((len(DURATION_BANDS), 13, len(rent_grid)), np.nan)
        for (band, month), part in city.groupby(['duration_band', 'calendar_month']):
            values = part.set_index('fhat_2023')[column].reindex(rent_grid).to_numpy(float)
            cube[BAND_TO_INDEX[band], int(month), :] = np.log(values)
        if not np.isfinite(cube[:, 1:, :]).all():
            raise ParameterContractError(f'city_code={code} 的 baseline 格點不完整。')
        if calibration == 'city_rent':
            if self.calibration is None:
                raise ParameterContractError(f'找不到 {OPTIONAL_FILES["calibration"]}；請先執行 estimation/05。')
            factors = self.calibration.loc[self.calibration.city_code.eq(int(code))].set_index('rent_bin').calibration
            cube = cube + np.log(factors.reindex(bins).to_numpy(float))[None, None, :]
        if property_type is not None:
            if self.type_factor is None:
                raise ParameterContractError(f'找不到 {OPTIONAL_FILES["type_factor"]}；請先執行 estimation/05。')
            part = self.type_factor.loc[self.type_factor.city_code.eq(int(code))
                                        & self.type_factor.property_type.eq(property_type)]
            cube = cube + np.log(part.set_index('rent_bin').factor.reindex(bins).to_numpy(float))[None, None, :]
        if not np.isfinite(cube[:, 1:, :]).all():
            raise ParameterContractError(f'city_code={code} 的校準或物件類型係數不完整。')
        self._city_cache[key] = (rent_grid, cube)
        return rent_grid, cube
