"""用組員已輸出的 HPI 與 GBM 參數建立網頁用 JSON。

這個步驟不讀取原始 485 萬筆資料，只重現組員程式中的 run_monthly_gbm。
"""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime
from pathlib import Path

import numpy as np


PROJECT_ROOT = Path(__file__).resolve().parents[1]
FRONTEND_DATA_DIR = PROJECT_ROOT / "frontend" / "data"
PARAMETER_HEADER = re.compile(r"(?m)^(\d+)\s*-\s*([^\r\n]+)\s*$")


def extract_number(segment: str, pattern: str, *, integer: bool = False):
    match = re.search(pattern, segment)
    if not match:
        return None
    value = match.group(1).replace(",", "")
    return int(value) if integer else float(value)


def parse_parameters(text: str) -> dict[int, dict]:
    matches = list(PARAMETER_HEADER.finditer(text))
    parameters: dict[int, dict] = {}
    for index, match in enumerate(matches):
        code = int(match.group(1))
        city_name = match.group(2).strip()
        segment_end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        segment = text[match.end():segment_end]
        mu = extract_number(segment, r"(?m)^mu\s*=\s*([-+\d.eE]+)")
        sigma = extract_number(segment, r"(?m)^sigma\s*=\s*([-+\d.eE]+)")
        if mu is None or sigma is None:
            continue
        parameters[code] = {
            "city_name": city_name,
            "sample_count": extract_number(segment, r"(?m)^樣本數\s*=\s*([\d,]+)", integer=True),
            "n_months": extract_number(segment, r"(?m)^有效月份\s*=\s*(\d+)", integer=True),
            "n_returns": extract_number(segment, r"(?m)^log return 數\s*=\s*(\d+)", integer=True),
            "mu": mu,
            "sigma": sigma,
            "variance": extract_number(segment, r"(?m)^variance\s*=\s*([-+\d.eE]+)"),
            "last_hpi": extract_number(segment, r"(?m)^最後 HPI\s*=\s*([-+\d.eE]+)"),
            "r_squared": extract_number(segment, r"(?m)^R-square\s*=\s*([-+\d.eE]+)"),
        }
    return parameters


def add_months(month: str, count: int) -> str:
    date = datetime.strptime(month, "%Y-%m")
    absolute_month = date.year * 12 + date.month - 1 + count
    return f"{absolute_month // 12:04d}-{absolute_month % 12 + 1:02d}"


def run_monthly_gbm(start_value: float, mu: float, sigma: float, months: int, *, seed: int = 42, source_paths: int = 1000):
    rng = np.random.default_rng(seed)
    shocks = rng.normal(0, 1, size=(months, source_paths))
    cumulative_returns = np.cumsum(mu + sigma * shocks, axis=0)
    paths = start_value * np.exp(cumulative_returns)
    paths = np.vstack([np.full(source_paths, start_value), paths]).T
    time = np.arange(1, months + 1)
    theoretical_mean = start_value * np.exp((mu + 0.5 * sigma**2) * time)
    lower_pi = start_value * np.exp(mu * time - 1.96 * sigma * np.sqrt(time))
    upper_pi = start_value * np.exp(mu * time + 1.96 * sigma * np.sqrt(time))
    simulation_mean = np.mean(paths, axis=0)
    return paths, theoretical_mean, simulation_mean, lower_pi, upper_pi


def build_payload(hpi_data: dict, parameters: dict[int, dict], months: int, display_paths: int):
    regions = []
    for code_text, city in hpi_data.items():
        code = int(code_text)
        parameter = parameters.get(code)
        if not parameter:
            continue
        history = sorted(
            ({"month": item["Month"], "index": round(float(item["Index"]), 6)} for item in city.get("hpi", [])),
            key=lambda item: item["month"],
        )
        if not history:
            continue
        start_value = history[-1]["index"]
        paths, theoretical, simulated, lower_pi, upper_pi = run_monthly_gbm(
            start_value, parameter["mu"], parameter["sigma"], months
        )
        forecast = [
            {
                "month": add_months(history[-1]["month"], step),
                "theoretical_mean": round(float(theoretical[step - 1]), 6),
                "simulation_mean": round(float(simulated[step]), 6),
                "lower_95": round(float(lower_pi[step - 1]), 6),
                "upper_95": round(float(upper_pi[step - 1]), 6),
            }
            for step in range(1, months + 1)
        ]
        path_statistics = []
        for step in range(1, months + 1):
            final_values = paths[:, step]
            return_rates = (final_values - start_value) / start_value
            p25, median, p75 = np.percentile(final_values, [25, 50, 75])
            path_statistics.append({
                "month": add_months(history[-1]["month"], step),
                "mean_final_index": round(float(np.mean(final_values)), 6),
                "std_final_index": round(float(np.std(final_values, ddof=1)), 6),
                "p25": round(float(p25), 6),
                "median": round(float(median), 6),
                "p75": round(float(p75), 6),
                "mean_return_pct": round(float(np.mean(return_rates) * 100), 6),
                "decrease_probability": round(float(np.mean(return_rates < -0.01) * 100), 6),
                "stable_probability": round(float(np.mean((return_rates >= -0.01) & (return_rates <= 0.01)) * 100), 6),
                "increase_probability": round(float(np.mean(return_rates > 0.01) * 100), 6),
            })
        regions.append({
            "region": {"code": code, "name": city["city_name"]},
            "history": history,
            "forecast": forecast,
            "simulation_paths": [[round(float(value), 6) for value in path] for path in paths[:display_paths]],
            "path_statistics": path_statistics,
            "metadata": {
                "source": "pipeline_export",
                "base_month": history[0]["month"],
                "as_of_month": history[-1]["month"],
                "sample_count": parameter["sample_count"],
                "mu": parameter["mu"],
                "sigma": parameter["sigma"],
                "variance": parameter["variance"],
                "r_squared": parameter["r_squared"],
                "n_months": parameter["n_months"],
                "n_returns": parameter["n_returns"],
                "interval_type": "prediction_interval",
                "simulation_source_path_count": 1000,
            },
        })
    return {
        "schema_version": "1.1",
        "generated_at": datetime.now().astimezone().isoformat(),
        "forecast_max_months": months,
        "simulation_path_count": display_paths,
        "interval_type": "prediction_interval",
        "regions": regions,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--hpi", type=Path, default=FRONTEND_DATA_DIR / "all_city_hpi_2018_2023.json")
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=FRONTEND_DATA_DIR / "market_trends_demo.json")
    parser.add_argument("--months", type=int, default=48)
    parser.add_argument("--display-paths", type=int, default=100)
    args = parser.parse_args()

    hpi_data = json.loads(args.hpi.read_text(encoding="utf-8"))
    parameters = parse_parameters(args.results.read_text(encoding="utf-8"))
    payload = build_payload(hpi_data, parameters, args.months, args.display_paths)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Exported {len(payload['regions'])} cities to {args.output}")


if __name__ == "__main__":
    main()
