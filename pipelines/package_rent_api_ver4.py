"""Build the ver4 series from ver3; change only the API launcher and README."""
import ast
import hashlib
import json
from pathlib import Path
import zipfile


ROOT = Path(__file__).resolve().parents[1]
ORIGINAL = ROOT / "releases" / "rent_hazard_api_package_paper_final_v3_20261015.zip"


def api_contract(source):
    tree = ast.parse(source.decode("utf-8-sig"))
    tree.body = [node for node in tree.body
                 if not (isinstance(node, ast.FunctionDef) and node.name == "start_kaggle_tunnel")
                 and not (isinstance(node, ast.Assign)
                          and any(isinstance(target, ast.Name) and target.id == "KAGGLE_LAUNCHER_VERSION"
                                  for target in node.targets))]
    return ast.dump(tree, include_attributes=False)


def main():
    original_digest = hashlib.sha256(ORIGINAL.read_bytes()).hexdigest()
    replacements = {
        "rent_predict_api.py": (ROOT / "backend" / "rent_predict_api.py").read_bytes(),
        "KAGGLE_README.md": (ROOT / "backend" / "KAGGLE_README.md").read_bytes()
    }
    api_tree = ast.parse(replacements["rent_predict_api.py"].decode("utf-8-sig"))
    version = next(ast.literal_eval(node.value) for node in api_tree.body
                   if isinstance(node, ast.Assign) and any(
                       isinstance(target, ast.Name) and target.id == "KAGGLE_LAUNCHER_VERSION"
                       for target in node.targets))
    output = ROOT / "releases" / f"rent_hazard_api_package_paper_final_{version.replace('.', '_')}_20261101.zip"
    with zipfile.ZipFile(ORIGINAL) as source:
        if source.testzip() is not None:
            raise RuntimeError("Original ZIP integrity check failed")
        assert api_contract(source.read("rent_predict_api.py")) == api_contract(replacements["rent_predict_api.py"]), \
            "Refuse to package: prediction/API code changed outside the launcher"
        entries = [(info, replacements.get(info.filename, source.read(info.filename)))
                   for info in source.infolist()]
    for info, data in entries:
        if info.filename.endswith(".py"):
            ast.parse(data.decode("utf-8-sig"), filename=info.filename)
        elif info.filename.endswith(".json"):
            json.loads(data.decode("utf-8-sig"))
    # Exclusive creation: never overwrite the user's original ZIP or previous releases.
    with zipfile.ZipFile(output, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as target:
        for info, data in entries:
            target.writestr(info.filename, data)
    with zipfile.ZipFile(ORIGINAL) as source, zipfile.ZipFile(output) as target:
        assert target.testzip() is None
        assert source.namelist() == target.namelist()
        changed = [name for name in source.namelist() if source.read(name) != target.read(name)]
        assert set(changed) == set(replacements), changed
    assert hashlib.sha256(ORIGINAL.read_bytes()).hexdigest() == original_digest
    print("Created:", output)
    print("Changed entries:", ", ".join(changed))
    print("All other original entries are byte-for-byte unchanged.")
    print("Original SHA256:", original_digest)
    print(version, "SHA256:", hashlib.sha256(output.read_bytes()).hexdigest())
    print(version, "bytes:", output.stat().st_size)


if __name__ == "__main__":
    main()
