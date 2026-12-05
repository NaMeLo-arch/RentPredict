import copy
import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("export_hpi_handoff", ROOT / "pipelines/export_hpi_handoff.py")
exporter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(exporter)


class HpiHandoffTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = json.loads((exporter.SOURCE / "website_data.json").read_text(encoding="utf-8"))
        cls.validation = json.loads((exporter.SOURCE / "validation.json").read_text(encoding="utf-8"))
        cls.page = json.loads(exporter.OUTPUT.read_text(encoding="utf-8"))

    def test_projection_is_reproducible_and_retains_native_values(self):
        self.assertEqual(exporter.project(self.raw, self.validation), self.page)
        self.assertEqual(len(self.page["regions"]), 19)
        for source, page in zip(self.raw["cities"], self.page["regions"]):
            self.assertEqual(source["city_code"], page["region"]["code"])
            history = [row for row in source["historical_hpi"] if row["version"] == "E2-B1"]
            self.assertEqual([row["hpi"] for row in history], [row["index"] for row in page["history"]])
            self.assertEqual(sum(row["index"] is None for row in page["history"]), 7)
            self.assertEqual(page["history"][-1]["month"], "2023-12")
            for original, projected in zip(source["rent_growth_monthly"], page["forecast"]):
                self.assertEqual(original["expected_growth_pct"], projected["expected_growth_pct"])
                self.assertEqual(original["mc_p025_growth_pct"], projected["mc_p025_growth_pct"])
                self.assertEqual(projected["beyond_original_export"], projected["horizon_months"] > 33)
            annual = page["forecast"][11::12]
            self.assertEqual([row["month"] for row in annual], [f"{year}-12" for year in range(2024, 2029)])
            self.assertFalse(page["metadata"]["market_risk_calibrated"])
            self.assertTrue(all(row["effect_pct"] is None for row in page["floor_effects"] if row["support"] == "Unidentified_or_No_Pair"))

    def test_floor_contrast_is_not_the_interaction_coefficient(self):
        city = next(row for row in self.page["regions"] if row["region"]["code"] == 11)
        floors = [row for row in city["floor_effects"] if row["floor"] == "2-5樓" and row["building"] == "電梯大樓"]
        self.assertEqual(len(floors), 2)
        effects = {row["model"]: row["effect_pct"] for row in floors}
        self.assertAlmostEqual(effects["Additive"], -4.32, places=2)
        self.assertAlmostEqual(effects["Candidate_Interaction"], 3.08, places=2)
        taipei = next(row for row in self.page["regions"] if row["region"]["code"] == 17)
        self.assertAlmostEqual(taipei["forecast"][11]["expected_growth_pct"], 3.125463301735998)
        self.assertEqual(len(taipei["holdout"]), 12)

    def test_reject_invalid_percentage_units(self):
        raw = copy.deepcopy(self.raw)
        raw["cities"][0]["rent_growth_monthly"][0]["expected_growth_pct"] *= 100
        with self.assertRaisesRegex(ValueError, "percentage scale"):
            exporter.project(raw, self.validation)


if __name__ == "__main__":
    unittest.main()
