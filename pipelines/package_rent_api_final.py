"""Package the supplied final strategy core without changing the ML prediction contract."""
import ast
import hashlib
import json
from pathlib import Path
import zipfile

from package_rent_api_ver4 import api_contract

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "releases/rent_hazard_api_package_V16_final_ver6_20261118.zip"
PREVIOUS = ROOT / "releases/rent_hazard_api_package_V16_3_ver5_20261112.zip"
SOURCE = ROOT / "archives/rental-strategy/final-20261118/租金策略模擬器_最終版_對接包.zip"


def main():
    entries = {name: (ROOT / "backend" / name).read_bytes() for name in (
        "rent_predict_api.py", "rent_predictor_model_final.py", "hazard_strategy_api.py",
        "hazard_runtime_v16.py", "requirements-api.txt")}
    entries["KAGGLE_README.md"] = (ROOT / "backend/KAGGLE_FINAL_STRATEGY_README.md").read_bytes()
    for name in ("rent-model-strategy-final-ver6-kaggle.ipynb", "kaggle_final_strategy_cells_20261118.py"):
        entries[name] = (ROOT / "notebooks" / name).read_bytes()
    prefixes = {"hazard_v16/": "hazard_v16", "input/hazard_v16/": "parameters/hazard_v16",
                "input/market_e2b1/": "parameters/market_e2b1"}
    for prefix in prefixes:
        for path in sorted((ROOT / "backend" / prefix).rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts:
                entries[path.relative_to(ROOT / "backend").as_posix()] = path.read_bytes()
    with zipfile.ZipFile(PREVIOUS) as old:
        assert api_contract(old.read("rent_predict_api.py")) == api_contract(entries["rent_predict_api.py"])
        assert old.read("rent_predictor_model_final.py") == entries["rent_predictor_model_final.py"]
    assert hashlib.sha256(SOURCE.read_bytes()).hexdigest() == "16a15eddc3dd88698dd168208efdcf7b8a15e527b8fd98363c465c397fb2103d"
    with zipfile.ZipFile(SOURCE) as original:
        assert original.testzip() is None
        base = original.namelist()[0].split("/")[0]
        for prefix, supplied in prefixes.items():
            expected = {name for name in original.namelist() if name.startswith(f"{base}/{supplied}/") and not name.endswith("/")}
            packaged = {f"{base}/{supplied}/{name[len(prefix):]}" for name in entries if name.startswith(prefix)}
            assert packaged == expected, prefix
            for name, content in entries.items():
                if name.startswith(prefix):
                    assert content == original.read(f"{base}/{supplied}/{name[len(prefix):]}"), name
    for name, content in entries.items():
        if name.endswith(".py"):
            ast.parse(content.decode("utf-8-sig"), filename=name)
        if name.endswith((".json", ".ipynb")):
            json.loads(content.decode("utf-8-sig"))
    params = json.loads(entries["input/hazard_v16/hazard_parameters_v16.json"].decode("utf-8-sig"))
    assert params["model_version"] == "v16-final-no-temporal-calibration"
    assert params["lambda0"]["temporal_calibration"]["factor"] == 1.0
    manifest = {
        "release": "ver6-V16-final", "model": "Model paper final v3",
        "parameter_model_version": params["model_version"], "temporal_calibration_factor": 1.0,
        "source_archive_sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
        "files": {name: hashlib.sha256(content).hexdigest() for name, content in entries.items()}}
    entries["deployment_manifest.json"] = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
    with zipfile.ZipFile(OUTPUT, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, content in entries.items():
            archive.writestr(name, content)
    with zipfile.ZipFile(OUTPUT) as archive:
        assert archive.testzip() is None
        assert set(archive.namelist()) == set(entries)
        for name, digest in manifest["files"].items():
            assert hashlib.sha256(archive.read(name)).hexdigest() == digest, name
    print(OUTPUT)
    print("Files:", len(entries), "Bytes:", OUTPUT.stat().st_size)
    print("SHA256:", hashlib.sha256(OUTPUT.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
