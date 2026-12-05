"""Final-model contract tests: real V16.3 core, no ML joblib or ngrok."""
import json
import io
from pathlib import Path
import sys
import tempfile
import time
import unittest
import zipfile
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
import hazard_strategy_api as api
from hazard_runtime_v16 import HazardRuntimeV16
from hazard_v16 import PropertyInput, SimulationConfig, build_web_response, simulate_property

SAMPLE = dict(property_id='integration-v163', city_code=17, city_name='臺北市',
              property_type='獨立套房', point_rent_2023=19641, lower_rent_2023=14586,
              upper_rent_2023=27974, coverage=0.9, display_scale_factor=20633 / 19641,
              model_version='Model paper final v3', run_mode='quick')


class V163IntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        assert api.hazard_runtime is not None, api.hazard_runtime_error
        cls.runtime = api.hazard_runtime
        cls.result = cls.runtime.simulate_strategy(SAMPLE, 'quick')
        app = FastAPI()
        app.include_router(api.router)
        cls.client = TestClient(app)
        (ROOT / 'tmp/v16_3_live_fixture.json').write_text(
            json.dumps(cls.result, ensure_ascii=False, allow_nan=False), encoding='utf-8')
        web_result = cls.runtime.simulate_strategy(SAMPLE, 'web')
        (ROOT / 'tmp/v16_3_web_fixture.json').write_text(
            json.dumps(web_result, ensure_ascii=False, allow_nan=False), encoding='utf-8')

    def test_original_core_result_is_preserved(self):
        prop = PropertyInput(**{key: value for key, value in SAMPLE.items()
                                if key not in {'run_mode', 'model_version'}})
        expected = build_web_response(simulate_property(
            prop, self.runtime.params, SimulationConfig.from_mode('quick'), sensitivity=True))
        self.assertEqual(self.result['recommendation'], expected['recommendation'])
        self.assertEqual(self.result['policy_curve'], expected['policy_curve'])
        self.assertEqual(self.result['sensitivity'], expected['sensitivity'])
        self.assertTrue(all(self.result['sanity_checks'].values()))
        self.assertEqual(self.result['property']['property_type'], '獨立套房')
        self.assertEqual(self.result['model']['spec'], 'V16.3')
        self.assertNotIn('reporting_horizon_days', self.result['model'])
        self.assertNotIn('reporting_horizon_confirmed_probability', self.result['preferred_plateau_candidate'])

    def test_final_presets_and_health(self):
        data = api.StrategySimulationRequest.model_validate({key: value for key, value in SAMPLE.items() if key != 'run_mode'})
        self.assertEqual(data.run_mode, 'web')
        for mode, size in [('quick', (150, 5)), ('web', (400, 5)), ('report', (1000, 10))]:
            cfg = SimulationConfig.from_mode(mode)
            self.assertEqual((cfg.n_replications, cfg.n_cycles), size)
            self.assertEqual(cfg.recommendation_rule, 'exact_argmax')
        health = self.client.get('/strategy/health').json()
        self.assertEqual(health['engine'], 'V16.3')
        self.assertEqual(len(health['market_cities']), 19)
        self.assertEqual(health['parameter_model_version'], 'v16-final-no-temporal-calibration')
        self.assertEqual(health['temporal_calibration_factor'], 1.0)
        self.assertFalse(health['baseline_already_temporally_calibrated'])

    def test_final_vacancy_statistics_and_uncalibrated_baseline(self):
        self.assertEqual(self.result['model']['parameter_version'], 'v16-final-no-temporal-calibration')
        self.assertEqual(self.result['model']['temporal_calibration_factor'], 1.0)
        for row in [*self.result['policy_curve'], self.result['preferred_plateau_candidate'], self.result['at_ml_point_p1']]:
            self.assertTrue(0 <= row['q1_vacancy_days'] <= row['median_vacancy_days'] <= row['q3_vacancy_days'] <= 730)
            self.assertTrue(0 <= row['expected_vacancy_days'] <= 730)
        self.assertNotEqual(self.result['preferred_plateau_candidate']['median_vacancy_days'],
                            self.result['preferred_plateau_candidate']['expected_vacancy_days'])
        with zipfile.ZipFile(ROOT / 'archives/rental-strategy/before-final-20261118.zip') as previous:
            old = pd.read_csv(io.BytesIO(previous.read('backend/input/hazard_v16/baseline_lambda0_v16.csv')))
            metadata = json.loads(previous.read('backend/input/hazard_v16/hazard_parameters_v16.json'))
        factor = metadata['lambda0']['temporal_calibration']['factor']
        baseline = self.runtime.params.baseline
        for column in ['lambda0_observed_mix', 'lambda0_broker_reference', 'lambda0_broker_reference_interaction']:
            np.testing.assert_allclose(baseline[column], old[column] / factor, rtol=1e-10)
        self.assertTrue((baseline.temporal_calibration_multiplier_included == 1).all())

    def test_cache_keys_include_parameter_version(self):
        current = api.request_cache_key(SAMPLE)
        with patch.object(api, 'hazard_runtime', SimpleNamespace(params=SimpleNamespace(version='previous-calibrated-version'))):
            self.assertNotEqual(current, api.request_cache_key(SAMPLE))

    def test_request_validation(self):
        for overrides in [{'coverage': 0.85}, {'run_mode': 'intensive'}, {'run_mode': 'final'},
                          {'property_type': '商辦'}, {'point_rent_2023': 1},
                          {'display_scale_factor': float('inf')}, {'property_id': ' '}]:
            with self.subTest(overrides=overrides), self.assertRaises(ValidationError):
                api.StrategySimulationRequest.model_validate({**SAMPLE, **overrides})
        for coverage in (0.8, 0.9, 0.95):
            self.assertEqual(api.StrategySimulationRequest.model_validate({**SAMPLE, 'coverage': coverage}).coverage, coverage)

    def test_type_and_coverage_affect_simulation(self):
        other = self.runtime.simulate_strategy({**SAMPLE, 'coverage': 0.8, 'property_type': '雅房'}, 'quick')
        self.assertEqual(other['prediction']['coverage'], 0.8)
        self.assertEqual(other['property']['property_type'], '雅房')
        self.assertNotEqual(other['policy_curve'], self.result['policy_curve'])

    def test_display_overrides_never_change_raw_values(self):
        request = api.StrategySimulationRequest.model_validate({**SAMPLE, 'point_rent_display': 20633,
            'lower_rent_display': 15322, 'upper_rent_display': 29387})
        displayed = api.apply_exact_display_values(self.result, request)
        self.assertEqual(displayed['prediction']['point_display'], 20633)
        self.assertEqual(displayed['prediction']['lower_2023'], SAMPLE['lower_rent_2023'])
        self.assertEqual(displayed['policy_curve'], self.result['policy_curve'])

    def test_job_polling_deduplication_and_sync_cache(self):
        response = self.client.post('/strategy/jobs', json=SAMPLE)
        self.assertIn(response.status_code, (200, 202))
        job = response.json()
        duplicate = self.client.post('/strategy/jobs', json=SAMPLE).json()
        self.assertEqual(duplicate['job_id'], job['job_id'])
        deadline = time.monotonic() + 40
        while job['status'] in {'queued', 'running'} and time.monotonic() < deadline:
            time.sleep(0.02)
            job = self.client.get(job['status_url']).json()
        self.assertEqual(job['status'], 'completed', job)
        self.assertEqual(job['result']['policy_curve'], self.result['policy_curve'])
        cached = self.client.post('/strategy/jobs', json=SAMPLE).json()
        self.assertTrue(cached['cached'])
        self.assertEqual(self.client.post('/strategy/simulate', json=SAMPLE).json()['recommendation'], self.result['recommendation'])
        self.assertEqual(self.client.get('/strategy/jobs/absent').status_code, 404)

    def test_missing_final_calibration_is_detected(self):
        with tempfile.TemporaryDirectory() as folder:
            missing = HazardRuntimeV16.missing_files(folder)
            self.assertIn('lambda0_calibration_v16.csv', missing)
            self.assertIn('property_type_factor_v16.csv', missing)
            with self.assertRaises(FileNotFoundError):
                HazardRuntimeV16(folder)

    def test_invalid_city_is_not_silently_relabelled(self):
        with self.assertRaises(ValueError):
            self.runtime.simulate_strategy({**SAMPLE, 'city_name': '臺南市'}, 'quick')
        with self.assertRaises(ValueError):
            self.runtime.simulate_strategy({**SAMPLE, 'city_code': 999}, 'quick')


if __name__ == '__main__':
    unittest.main()
