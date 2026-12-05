"""Validate archive installation without unpickling weights or accessing Kaggle."""
import ast
from contextlib import redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "notebooks" / "kaggle_final_strategy_cells_20261118.py"


class ModelInstallTests(unittest.TestCase):
    def setUp(self):
        tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
        function = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "install_final_model")
        self.contents = {"rent_predictor_model_final.py": b"# new predictor\n", "rent_model_bundle_model_final.joblib": b"test weights"}
        self.namespace = {"ZipFile": ZipFile, "hashlib": hashlib,
                          "MODEL_FILES": {name: hashlib.sha256(data).hexdigest() for name, data in self.contents.items()}}
        exec(compile(ast.Module(body=[function], type_ignores=[]), str(SOURCE), "exec"), self.namespace)
        temp_root = (ROOT / "tmp").resolve()
        self.temp = tempfile.TemporaryDirectory(prefix="model-install-", dir=temp_root)
        self.folder = Path(self.temp.name)
        self.assertEqual(self.folder.resolve().parent, temp_root)
        self.addCleanup(self.temp.cleanup)
        self.archive_path = self.folder / "model.zip"

    def write_archive(self, contents):
        with ZipFile(self.archive_path, "w") as archive:
            for name, data in contents.items():
                archive.writestr("rent_deploy_model_final/" + name, data)
            archive.writestr("../must-not-extract.txt", b"ignored")

    def install(self):
        with redirect_stdout(io.StringIO()):
            self.namespace["install_final_model"](self.archive_path, self.folder)

    def test_installs_both_files_over_old_api_copy(self):
        for name in self.contents:
            (self.folder / name).write_bytes(b"old artifact")
        self.write_archive(self.contents)
        if os.name == "nt":
            # Windows can briefly lock a freshly created weight fixture.
            time.sleep(0.3)
        self.install()
        for name, data in self.contents.items():
            self.assertEqual((self.folder / name).read_bytes(), data)
        self.assertEqual(list(self.folder.glob("*.part")), [])
        self.assertFalse((self.folder / "must-not-extract.txt").exists())

    def test_missing_member_keeps_existing_files(self):
        predictor = self.folder / "rent_predictor_model_final.py"
        predictor.write_bytes(b"old")
        self.write_archive({"rent_predictor_model_final.py": b"different"})
        with self.assertRaisesRegex(RuntimeError, "缺少"):
            self.install()
        self.assertEqual(predictor.read_bytes(), b"old")

    def test_checksum_failure_preserves_target_and_cleans_partial(self):
        target = self.folder / "rent_model_bundle_model_final.joblib"
        target.write_bytes(b"previous weights")
        self.write_archive({**self.contents, target.name: b"wrong version"})
        with self.assertRaisesRegex(RuntimeError, "校驗失敗"):
            self.install()
        self.assertEqual(target.read_bytes(), b"previous weights")
        self.assertEqual(list(self.folder.glob("*.part")), [])

    def test_notebook_has_model_install_after_api_extract_before_import(self):
        notebook = json.loads((ROOT / "notebooks" / "rent-model-strategy-final-ver6-kaggle.ipynb").read_text(encoding="utf-8"))
        cells = ["".join(c["source"]) for c in notebook["cells"]]
        api_extract = next(i for i, source in enumerate(cells) if "archive.extractall(WORK_ROOT)" in source)
        model_install = next(i for i, source in enumerate(cells) if "install_final_model(WORK_ROOT" in source)
        api_import = next(i for i, source in enumerate(cells) if "import rent_predict_api\n" in source)
        self.assertLess(api_extract, model_install)
        self.assertLess(model_install, api_import)
        self.assertIn('manifest["release"] != "ver6-V16-final"', cells[api_extract])
        self.assertIn('v16-final-no-temporal-calibration', cells[api_import])
        for cell in notebook["cells"]:
            if cell["cell_type"] == "code":
                compile("".join(cell["source"]), "notebook", "exec")
        download = next(source for source in cells if "gdown_file(MODEL_PACKAGE_URL" in source)
        self.assertNotIn("PREDICTOR_URL", download)
        self.assertNotIn("BUNDLE_URL", download)
        self.assertIn("10bX2J6toYEU353sC1_KDelYU5asc1WfD", download)


if __name__ == "__main__":
    unittest.main()
