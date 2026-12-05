"""Website adapter for the final, uncalibrated V16.3 core supplied on 2026-11-17."""
from pathlib import Path
from typing import Any

from hazard_v16 import (MODE_PRESETS, PropertyInput, SimulationConfig, build_web_response,
                        load_parameters, simulate_property)
from hazard_v16 import market_paths
from hazard_v16.kernel import DEFAULT_SPEC
from hazard_v16.parameters import OPTIONAL_FILES, REQUIRED_FILES

DEFAULT_PARAMETER_DIR = Path(__file__).resolve().parent / "input" / "hazard_v16"


class HazardRuntimeV16:
    def __init__(self, parameter_dir=DEFAULT_PARAMETER_DIR):
        self.parameter_dir = Path(parameter_dir).resolve()
        missing = self.missing_files(self.parameter_dir)
        if missing:
            raise FileNotFoundError("V16.3 缺少參數：" + "、".join(missing))
        self.params = load_parameters(str(self.parameter_dir))
        self.temporal_calibration_factor = float(self.params.metadata["lambda0"]["temporal_calibration"]["factor"])
        market_paths.use_market_dir(market_paths.resolve_market_dir(self.parameter_dir))
        market_paths.verify_package()

    @staticmethod
    def missing_files(parameter_dir):
        return [name for name in (*REQUIRED_FILES.values(), *OPTIONAL_FILES.values())
                if not (Path(parameter_dir) / name).is_file()]

    def health(self):
        return {"status": "ready", "engine": DEFAULT_SPEC,
                "parameter_model_version": self.params.version,
                "temporal_calibration_factor": self.temporal_calibration_factor,
                "baseline_already_temporally_calibrated": self.temporal_calibration_factor != 1.0,
                "market_path": "e2b1_primary", "market_origin": "2023-12",
                "market_cities": sorted(market_paths.available_cities()),
                "available_modes": list(MODE_PRESETS)}

    def simulate_strategy(self, request: dict[str, Any], run_mode="web"):
        city_code = self.params.city_code_from_any(request["city_code"])
        city_name = self.params.city_name(city_code)
        if request.get("city_name") and request["city_name"].replace("台", "臺") != city_name:
            raise ValueError("縣市名稱與代碼不一致。")
        prop = PropertyInput(
            city_code=city_code, city_name=city_name, property_id=request["property_id"],
            point_rent_2023=request["point_rent_2023"],
            lower_rent_2023=request["lower_rent_2023"], upper_rent_2023=request["upper_rent_2023"],
            coverage=request["coverage"], display_scale_factor=request["display_scale_factor"],
            property_type=request.get("property_type"))
        result = simulate_property(prop, self.params, SimulationConfig.from_mode(run_mode), sensitivity=True)
        response = build_web_response(result)
        return {**response, "source": "live_api",
                "prediction": {**response["prediction"], "coverage": prop.coverage,
                               "model_version": request.get("model_version", "")},
                "model": {**response["model"], "spec": DEFAULT_SPEC,
                          "temporal_calibration_factor": self.temporal_calibration_factor,
                          "baseline_already_temporally_calibrated": self.temporal_calibration_factor != 1.0,
                          "recommendation_rule": result.decision["recommendation_rule"]}}
