"""Convert the accepted V15 strategy ZIP into a compact static web payload.

Only curated recommendation/configuration fields and policy-level chart data are
exported. Replication and cycle details stay out of the browser payload.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
from datetime import datetime
from pathlib import Path
from zipfile import ZipFile


PROJECT_ROOT = Path(__file__).resolve().parents[1]
FRONTEND_DATA_DIR = PROJECT_ROOT / "frontend" / "data"
ROOT = "模擬結果_v15_Hazard主模型"
POLICY_FIELDS = {
    "p_strategy": "p",
    "asking_rent_display": "asking_rent",
    "annualized_revenue_objective": "annualized_revenue",
    "mean_revenue_ci_low": "revenue_ci_low",
    "mean_revenue_ci_high": "revenue_ci_high",
    "probability_confirmed": "confirmed_probability",
    "probability_failure": "failure_probability",
    "probability_model_out_of_support": "out_of_support_share",
    "mean_vacancy_days": "mean_vacancy_days",
    "reporting_horizon_confirmed_probability": "reporting_horizon_confirmed_probability",
    "reporting_horizon_failure_probability": "reporting_horizon_failure_probability",
    "reporting_horizon_mean_successful_days": "reporting_horizon_mean_successful_days",
    "reporting_horizon_expected_vacancy_days": "reporting_horizon_expected_vacancy_days",
    "inside_CRQR": "inside_crqr",
    "initial_inside_empirical_support": "inside_initial_support",
    "in_99pct_revenue_plateau": "in_revenue_plateau",
    "in_paired_one_se_set": "in_paired_one_se_set",
    "path_coverage_grade": "path_coverage_grade",
}


def parse_value(value: str):
    text = (value or "").strip()
    if text == "":
        return None
    if text.lower() in {"true", "false"}:
        return text.lower() == "true"
    try:
        return float(text)
    except ValueError:
        return text


def read_json(archive: ZipFile, name: str):
    return json.loads(archive.read(name).decode("utf-8-sig"))


def read_policy(archive: ZipFile, name: str):
    text = archive.read(name).decode("utf-8-sig")
    rows = []
    for source in csv.DictReader(io.StringIO(text)):
        row = {
            target: parse_value(source.get(source_name, ""))
            for source_name, target in POLICY_FIELDS.items()
        }
        rows.append(row)
    return rows


def build_payload(zip_path: Path):
    cases = []
    with ZipFile(zip_path) as archive:
        case_ids = sorted({
            name.split("/")[1]
            for name in archive.namelist()
            if name.startswith(f"{ROOT}/")
            and name.endswith("/recommendation_web_response_v15.json")
        })
        for case_id in case_ids:
            base = f"{ROOT}/{case_id}"
            recommendation = read_json(
                archive, f"{base}/recommendation_web_response_v15.json"
            )
            run_configuration = read_json(
                archive, f"{base}/run_configuration_v15.json"
            )
            policy = read_policy(archive, f"{base}/policy_summary_v15.csv")
            cases.append({
                "case_id": case_id,
                "property": recommendation["property"],
                "prediction": recommendation["prediction"],
                "hazard": recommendation["hazard"],
                "exact_argmax": recommendation["exact_argmax"],
                "revenue_plateau_99pct": recommendation["revenue_plateau_99pct"],
                "paired_one_se_set": recommendation["paired_one_se_set"],
                "preferred_plateau_candidate": recommendation["preferred_plateau_candidate"],
                "formal_recommendation": recommendation["formal_recommendation"],
                "behavioral_validation": recommendation["behavioral_validation"],
                "run": {
                    "mode": run_configuration.get("run_mode"),
                    "n_replications": run_configuration.get("config", {}).get("n_replications"),
                    "n_cycles": run_configuration.get("config", {}).get("n_cycles"),
                    "lease_days": run_configuration.get("config", {}).get("lease_days"),
                    "failure_cutoff_days": run_configuration.get("config", {}).get("economic_failure_cutoff_days"),
                    "reporting_horizon_days": run_configuration.get("config", {}).get("listing_support_days", 120),
                    "p_min": run_configuration.get("config", {}).get("p_min"),
                    "p_max": run_configuration.get("config", {}).get("p_max"),
                    "p_step": run_configuration.get("config", {}).get("p_step"),
                    "tail_mode": run_configuration.get("config", {}).get("tail_mode"),
                    "seed": run_configuration.get("config", {}).get("seed"),
                },
                "policy_curve": policy,
            })

    status_counts = {}
    for case in cases:
        status = case["formal_recommendation"]["status"]
        status_counts[status] = status_counts.get(status, 0) + 1
    return {
        "schema_version": "rental-strategy-demo-1.0",
        "generated_at": datetime.now().astimezone().isoformat(),
        "source": "V15 Hazard simulator accepted static outputs",
        "case_count": len(cases),
        "status_counts": status_counts,
        "cases": cases,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--zip", type=Path, required=True)
    parser.add_argument(
        "--output", type=Path, default=FRONTEND_DATA_DIR / "rental_strategy_demo_v15.json"
    )
    args = parser.parse_args()
    payload = build_payload(args.zip)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    print(f"Exported {payload['case_count']} cases to {args.output}")


if __name__ == "__main__":
    main()
