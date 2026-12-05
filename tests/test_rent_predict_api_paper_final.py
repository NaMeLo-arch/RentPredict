"""Contract tests; set PAPER_FINAL_PREDICTOR_PATH to the new predictor source."""
import importlib.util
import os
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd
from fastapi import APIRouter
from fastapi.testclient import TestClient
from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[1]
MODEL_PATH = Path(os.environ.get(
    "PAPER_FINAL_PREDICTOR_PATH", ROOT / "backend" / "rent_predictor_model_final.py"
))


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


# Load real predictor preprocessing, without loading a serialized model.
predictor = load_module("rent_predictor_model_final", MODEL_PATH)
hazard_stub = types.ModuleType("hazard_strategy_api")
hazard_stub.router = APIRouter(prefix="/strategy")
with patch.dict(sys.modules, {"hazard_strategy_api": hazard_stub}):
    api = load_module("paper_final_api_test", ROOT / "backend" / "rent_predict_api_paper_final.py")

PAYLOAD = {
    "縣市": "臺北市", "鄉鎮市區": "臺北市中正區",
    "物件類型": "整層住家", "建築類型": "公寓",
    "坪數": 15, "所在樓層": 2, "建物樓高": 5,
    "常見約略地點_x": 25.03, "常見約略地點_y": 121.52,
    "月管理費": 1500, "性別限制": "不限",
}
HAS_NEW_FLAGS = {"需要管理費？", "有性別限制？"}.issubset(predictor.NATIVE_INPUT_COLUMNS)


@unittest.skipUnless(HAS_NEW_FLAGS, "Set PAPER_FINAL_PREDICTOR_PATH to paper final v3 source.")
class PaperFinalApiTest(unittest.TestCase):
    def setUp(self):
        api.bundle = {
            "model_version": "Model paper final v3",
            "data_version": "Data paper final v1",
            "schema_version": 3, "cpi_factor": 1.1,
            "native_input_columns": predictor.NATIVE_INPUT_COLUMNS,
            "required_input_columns": list(PAYLOAD)[:9],
            "supported_coverage_levels": [0.8, 0.9, 0.95],
            "quantile_crossing_policy": "raw_quantile_endpoints",
            "feature_columns": ["需要管理費？", "有性別限制？", "需要停車費？"],
            "target_encoding_maps": {"mappings": {}},
        }

    def transformed(self, **overrides):
        data = api.RentInput.model_validate({**PAYLOAD, **overrides})
        record = api.as_model_input(data)
        return record, predictor.build_inference_features(record, api.bundle).iloc[0]

    def test_existing_web_request_derives_missing_flags(self):
        record, row = self.transformed()
        self.assertNotIn("需要管理費？", record)
        self.assertNotIn("有性別限制？", record)
        self.assertEqual(row["需要管理費？"], 1)
        self.assertEqual(row["有性別限制？"], 0)
        self.assertTrue(np.isnan(row["需要停車費？"]))

    def test_explicit_null_suppresses_derivation(self):
        record, row = self.transformed(**{"需要管理費？": None, "有性別限制？": None})
        self.assertTrue(np.isnan(record["需要管理費？"]))
        self.assertTrue(np.isnan(row["需要管理費？"]))
        self.assertTrue(np.isnan(row["有性別限制？"]))

    def test_explicit_flags_are_retained(self):
        _, row = self.transformed(**{
            "需要管理費？": 1, "有性別限制？": 1,
            "性別限制": None, "月管理費": None, "需要停車費？": 0,
        })
        self.assertEqual(row["需要管理費？"], 1)
        self.assertEqual(row["有性別限制？"], 1)
        self.assertEqual(row["需要停車費？"], 0)

    def test_zero_fee_and_restricted_gender_derive_correctly(self):
        _, row = self.transformed(**{"月管理費": 0, "性別限制": "限女"})
        self.assertEqual(row["需要管理費？"], 0)
        self.assertEqual(row["有性別限制？"], 1)

    def test_schema_matches_predictor_and_rejects_invalid_values(self):
        aliases = {field.alias for name, field in api.RentInput.model_fields.items() if name != "coverage"}
        self.assertEqual(aliases, set(predictor.NATIVE_INPUT_COLUMNS))
        for invalid in [{"需要停車費？": 2}, {"coverage": 0.85}, {"坪數": float("inf")}]:
            with self.subTest(invalid=invalid), self.assertRaises(ValidationError):
                api.RentInput.model_validate({**PAYLOAD, **invalid})

    def result(self, lower, upper, coverage=0.9):
        width = max(upper - lower, 0)
        return pd.Series({
            "預測月租金_2023尺度": 10000,
            "預測下界_2023尺度": lower, "預測上界_2023尺度": upper,
            "預測月租金_CPI2026": 11000,
            "預測下界_CPI2026": lower * 1.1, "預測上界_CPI2026": upper * 1.1,
            "預測區間寬度_2023尺度": width,
            "預測區間寬度_CPI2026": width * 1.1, "coverage_level": coverage,
        })

    def test_crossed_endpoints_before_rounding_are_empty(self):
        response = api.prediction_response(self.result(10000.2, 10000.1))
        self.assertTrue(response["interval_is_empty"])
        self.assertEqual(response["interval_width_raw"], 0)
        self.assertFalse(response["strategy_compatible"])

    def test_negative_bound_is_not_clipped(self):
        response = api.prediction_response(self.result(-200, 20000))
        self.assertEqual(response["interval_lower_raw"], -200)
        self.assertFalse(response["interval_is_empty"])
        self.assertFalse(response["strategy_compatible"])

    def test_http_coverage_is_forwarded_and_not_a_native_column(self):
        returned = pd.DataFrame([self.result(8000, 12000, 0.95)])
        with patch.object(predictor, "predict_rent_with_interval", return_value=returned) as inference:
            response = TestClient(api.app).post("/predict", json={**PAYLOAD, "coverage": 0.95})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["coverage_level"], 0.95)
        args, kwargs = inference.call_args
        self.assertEqual(kwargs["coverage"], 0.95)
        self.assertNotIn("coverage", args[0].columns)
        self.assertNotIn("需要管理費？", args[0].columns)

    def test_missing_required_and_inference_error_are_structured(self):
        client = TestClient(api.app)
        self.assertEqual(client.post("/predict", json={}).status_code, 422)
        with patch.object(predictor, "predict_rent_with_interval", side_effect=ValueError("測試輸入錯誤")):
            response = client.post("/predict", json=PAYLOAD)
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["message"], "測試輸入錯誤")


if __name__ == "__main__":
    unittest.main()

