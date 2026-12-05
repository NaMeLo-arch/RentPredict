import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from hazard_runtime import DURATION_BANDS, HazardRuntime, PredictionInput, RUN_PROFILES


class HazardRuntimeTest(unittest.TestCase):
    def build_parameters(self, root: Path) -> None:
        metadata = {
            "model_version": "v15-test",
            "recommended_primary": True,
            "individual_crqr_width_used_in_hazard_z": False,
            "calibration_policy": {
                "selected_price_calibration_factor": 1.0,
                "selected_factor_poisson_ci_low": 0.9,
                "selected_factor_poisson_ci_high": 1.1,
            },
        }
        contract = {
            "out_of_support": "reject; do not clip or extrapolate",
            "hazard_transform": "use city_rent_demand_scale_v15.csv",
        }
        (root / "hazard_parameters_v15.json").write_text(
            json.dumps(metadata), encoding="utf-8"
        )
        (root / "simulation_input_contract_v15.json").write_text(
            json.dumps(contract), encoding="utf-8"
        )

        baseline_rows = []
        for _, _, duration_band in DURATION_BANDS:
            for month in range(1, 13):
                for rent in (5000.0, 100000.0):
                    baseline_rows.append({
                        "city_code": 17,
                        "duration_band": duration_band,
                        "calendar_month": month,
                        "fhat_2023": rent,
                        "confirmed_daily_intensity_at_z0": 0.02,
                    })
        pd.DataFrame(baseline_rows).to_csv(
            root / "baseline_hazard_by_duration_city_rent_v15.csv", index=False
        )

        edges = np.linspace(-1.0, 1.0, 11)
        surface_rows = []
        for rent_position in edges:
            for z_score in (-10.0, 0.0, 10.0):
                surface_rows.append({
                    "rent_position": rent_position,
                    "z_score": z_score,
                    "G": float(np.exp(-0.08 * z_score)),
                    "support_z_low": -10.0,
                    "support_z_high": 10.0,
                })
        pd.DataFrame(surface_rows).to_csv(
            root / "confirmed_price_surface_G_v15.csv", index=False
        )
        pd.DataFrame([{"note": "test support"}]).to_csv(
            root / "price_support_v15.csv", index=False
        )
        pd.DataFrame([{"city_code": 17, "city_reference_fhat": 30000.0}]).to_csv(
            root / "city_reference_rent_v15.csv", index=False
        )
        centers = (edges[:-1] + edges[1:]) / 2
        pd.DataFrame([
            {
                "city_code": 17,
                "rent_bin": index,
                "city_reference_fhat": 30000.0,
                "rent_position": center,
                "demand_scale_low_log": 0.25,
                "demand_scale_high_log": 0.25,
            }
            for index, center in enumerate(centers)
        ]).to_csv(root / "city_rent_demand_scale_v15.csv", index=False)

    def test_quick_simulation_returns_web_payload_without_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            self.build_parameters(root)
            expected_files = sorted(path.name for path in root.iterdir())
            runtime = HazardRuntime(root)
            prediction = PredictionInput(
                property_id="test-property",
                city_code=17,
                city_name="臺北市",
                point_rent_2023=30000,
                lower_rent_2023=27000,
                upper_rent_2023=33000,
                display_scale_factor=1.1,
            )
            test_profile = {"n_replications": 6, "n_cycles": 2, "p_step": 0.25}
            with patch.dict(RUN_PROFILES, {"quick": test_profile}):
                result = runtime.simulate_strategy(prediction, "quick")

            self.assertEqual(result["source"], "live_api")
            self.assertEqual(result["run"]["mode"], "quick")
            self.assertEqual(result["run"]["n_replications"], 6)
            self.assertAlmostEqual(result["prediction"]["point"], 33000)
            self.assertGreater(len(result["policy_curve"]), 1)
            self.assertEqual(result["run"]["reporting_horizon_days"], 120)
            preferred = result["preferred_plateau_candidate"]
            self.assertAlmostEqual(
                preferred["reporting_horizon_confirmed_probability"]
                + preferred["reporting_horizon_failure_probability"],
                1.0,
            )
            self.assertGreaterEqual(
                preferred["reporting_horizon_expected_vacancy_days"], 0
            )
            self.assertLessEqual(
                preferred["reporting_horizon_expected_vacancy_days"], 120
            )
            if preferred["reporting_horizon_mean_successful_days"] is not None:
                self.assertGreaterEqual(
                    preferred["reporting_horizon_mean_successful_days"], 1
                )
                self.assertLessEqual(
                    preferred["reporting_horizon_mean_successful_days"], 120
                )
            self.assertEqual(
                sorted(path.name for path in root.iterdir()), expected_files,
                "A request must not create plots, CSV files, or JSON output files.",
            )

    def test_missing_parameter_files_are_reported(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            missing = HazardRuntime.missing_files(temp_dir)
            self.assertEqual(len(missing), 7)
            self.assertIn("hazard_parameters_v15.json", missing)


if __name__ == "__main__":
    unittest.main()
