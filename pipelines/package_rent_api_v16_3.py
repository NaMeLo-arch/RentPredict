"""Package V16.3 for Kaggle, preserving old releases and the supplied model files."""
import ast
import hashlib
import json
from pathlib import Path
import zipfile

from package_rent_api_ver4 import api_contract

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / 'releases/rent_hazard_api_package_V16_3_ver5_20261112.zip'
PREVIOUS = ROOT / 'releases/rent_hazard_api_package_paper_final_ver4_1_20261101.zip'


def main():
    names = ['rent_predict_api.py', 'rent_predictor_model_final.py', 'hazard_strategy_api.py',
             'hazard_runtime_v16.py', 'requirements-api.txt']
    entries = {name: (ROOT / 'backend' / name).read_bytes() for name in names}
    entries['KAGGLE_README.md'] = (ROOT / 'backend/KAGGLE_V16_3_README.md').read_bytes()
    for folder in ('hazard_v16', 'input/hazard_v16', 'input/market_e2b1'):
        for path in sorted((ROOT / 'backend' / folder).rglob('*')):
            if path.is_file() and '__pycache__' not in path.parts:
                entries[path.relative_to(ROOT / 'backend').as_posix()] = path.read_bytes()
    notebook = 'rent-model-hazard-api-v16-3-kaggle.ipynb'
    entries[notebook] = (ROOT / 'notebooks' / notebook).read_bytes()
    with zipfile.ZipFile(PREVIOUS) as old:
        assert api_contract(old.read('rent_predict_api.py')) == api_contract(entries['rent_predict_api.py'])
        assert old.read('rent_predictor_model_final.py') == entries['rent_predictor_model_final.py']
    source = ROOT / 'archives/V16.3_對接包.zip'
    assert hashlib.sha256(source.read_bytes()).hexdigest() == 'dd671d218440a10f62a66ce82e4fa8fe178aa59a4581385d3fa7036e054003ca'
    with zipfile.ZipFile(source) as original_package:
        base = original_package.namelist()[0].split('/')[0]
        for prefix, original in [('hazard_v16/', 'hazard_v16'), ('input/hazard_v16/', 'parameters/hazard_v16'),
                                 ('input/market_e2b1/', 'parameters/market_e2b1')]:
            for name, content in entries.items():
                if name.startswith(prefix):
                    assert content == original_package.read(f'{base}/{original}/{name[len(prefix):]}'), name
    for name, content in entries.items():
        if name.endswith('.py'):
            ast.parse(content.decode('utf-8-sig'), filename=name)
        if name.endswith(('.json', '.ipynb')):
            json.loads(content.decode('utf-8-sig'))
    manifest = {'release': 'ver5-V16.3', 'model': 'Model paper final v3',
                'files': {name: hashlib.sha256(data).hexdigest() for name, data in entries.items()}}
    entries['deployment_manifest.json'] = json.dumps(manifest, ensure_ascii=False, indent=2).encode('utf-8')
    with zipfile.ZipFile(OUTPUT, 'x', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, content in entries.items():
            archive.writestr(name, content)
    with zipfile.ZipFile(OUTPUT) as archive:
        assert archive.testzip() is None
        assert set(archive.namelist()) == set(entries)
        for name, digest in manifest['files'].items():
            assert hashlib.sha256(archive.read(name)).hexdigest() == digest
    print(OUTPUT)
    print('Files:', len(entries), 'Bytes:', OUTPUT.stat().st_size)
    print('SHA256:', hashlib.sha256(OUTPUT.read_bytes()).hexdigest())


if __name__ == '__main__':
    main()
