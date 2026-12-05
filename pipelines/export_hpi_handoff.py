"""Build the trend page's small E2-B1 dataset from the immutable classmate handoff."""
import hashlib
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "archives/market-trends/handoff-20261115"
OUTPUT = ROOT / "frontend/data/market-trends/market_trends.json"


def pick(row, keys):
    return {key: row[key] for key in keys.split()}


def project(raw, validation):
    if raw["schema"] != "rental-hpi-website.v1" or raw["fit_version"] != "E2-B1":
        raise ValueError("Unsupported HPI handoff/version")
    if validation["status"] != "PASS" or not validation["no_refit"] or not validation["no_future_actual_inputs"]:
        raise ValueError("Handoff validation failed")
    if len(raw["cities"]) != validation["rows"]["cities"] or len(raw["cities"]) != 19:
        raise ValueError("Expected the 19 research cities")
    result = {key: value for key, value in raw.items() if key != "cities"}
    result["schema"] = "rental-hpi-page.v1"
    result["source_sha256"] = hashlib.sha256((SOURCE / "website_data.json").read_bytes()).hexdigest()
    result["regions"] = []
    codes = set()
    for city in raw["cities"]:
        code = city["city_code"]
        if code in codes:
            raise ValueError("Duplicate city code")
        codes.add(code)
        history = [pick(row, "month hpi n") for row in city["historical_hpi"] if row["version"] == "E2-B1"]
        for row in history:
            row["index"] = row.pop("hpi")
        if len(history) != 68 or sum(row["index"] is not None for row in history) != 61:
            raise ValueError(f"Unexpected history coverage: {code}")
        if next(row["index"] for row in history if row["month"] == raw["hpi_base_month"]) != 100:
            raise ValueError("HPI base mismatch")
        forecast_keys = ("target_month horizon_months expected_growth_pct mc_p025_growth_pct "
                         "mc_p50_growth_pct mc_p975_growth_pct mc_mean_growth_pct "
                         "beyond_original_export beyond_provisional_horizon")
        forecast = []
        for horizon, row in enumerate(city["rent_growth_monthly"], 1):
            if (row["version"] != "E2-B1" or row["origin_month"] != raw["scenario_origin_month"]
                    or row["horizon_months"] != horizon or row["mc_path_count"] != raw["scenarios_per_city"]
                    or not row["is_conditional_scenario"]):
                raise ValueError("Forecast contract mismatch")
            if not math.isclose(100 * (row["expected_multiplier"] - 1), row["expected_growth_pct"], abs_tol=1e-10):
                raise ValueError("Growth percentage scale mismatch")
            values = [row[key] for key in ("mc_p025_growth_pct", "mc_p50_growth_pct", "mc_p975_growth_pct")]
            if values != sorted(values) or not all(math.isfinite(value) for value in values):
                raise ValueError("Invalid forecast quantiles")
            item = pick(row, forecast_keys)
            item["month"] = item.pop("target_month")
            forecast.append(item)
        if len(forecast) != 60:
            raise ValueError("Expected 60 monthly forecasts")
        for year, row in enumerate(city["rent_growth_1_to_5_years"], 1):
            monthly = forecast[year * 12 - 1]
            if row["horizon_months"] != year * 12 or any(
                row[key] != monthly[key] for key in forecast_keys.split() if key != "target_month"
            ) or row["target_month"] != monthly["month"]:
                raise ValueError("Annual/monthly export mismatch")
        if len(city["rent_growth_1_to_5_years"]) != 5:
            raise ValueError("Expected five annual forecasts")
        coefficients = [pick(row, "term feature reference beta effect_pct hc3_ci_lower_pct hc3_ci_upper_pct")
                        for row in city["hedonic_additive_coefficients"] if row["version"] == "E2-B1"]
        floors = [pick(row, "model building floor reference_floor n n_months reference_n reference_n_months support effect_pct hc3_ci_lower_pct hc3_ci_upper_pct")
                  for row in city["hedonic_floor_effects"] if row["vintage"] == "E2" and row["data_scenario"] == "B1"]
        holdout = [pick(row, "month scenario hpi n role furniture_unknown_rate")
                   for row in city["observed_hpi_holdout"] if row["beta_version"] == "E2-B1"]
        if not coefficients or len(floors) != 48 or len(holdout) != 12:
            raise ValueError("Unexpected supplemental table coverage")
        result["regions"].append({
            "region": {"code": code, "name": city["city"]},
            "metadata": pick(city, "primary_model primary_status scenario scenario_target scenario_status simulation_anchor fit_start fit_end origin_month provisional_horizon_months applicable_horizon parameter_identification market_risk_calibrated parameter_uncertainty_included"),
            "history": history, "forecast": forecast, "coefficients": coefficients,
            "floor_effects": floors, "holdout": holdout,
        })
    return result


def main():
    raw = json.loads((SOURCE / "website_data.json").read_text(encoding="utf-8"))
    validation = json.loads((SOURCE / "validation.json").read_text(encoding="utf-8"))
    data = project(raw, validation)
    content = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n"
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    temporary = OUTPUT.with_suffix(".json.tmp")
    temporary.write_text(content, encoding="utf-8")
    temporary.replace(OUTPUT)
    print(f"Exported {len(data['regions'])} cities, {OUTPUT.stat().st_size:,} bytes: {OUTPUT}")


if __name__ == "__main__":
    main()
