"""Use real pyngrok address translation; stub only the agent and HTTP transport."""
import ast
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

from pyngrok import conf, ngrok, __version__


ROOT = Path(__file__).resolve().parents[1]


class NgrokAddressCompatibilityTests(unittest.TestCase):
    def translated_request(self, version, addr, proto="http"):
        # No real config/credentials are read and no ngrok binary/process is started.
        with tempfile.TemporaryDirectory(prefix="ngrok-address-test-") as directory:
            config = conf.PyngrokConfig(
                config_version=version, auth_token="fake-unit-test-token",
                config_path=str(Path(directory) / "absent-ngrok.yml"),
                ngrok_path=str(Path(directory) / "absent-ngrok.exe")
            )
            with patch.object(ngrok, "get_ngrok_process", return_value=types.SimpleNamespace(
                    api_url="http://127.0.0.1:4040")) as process, \
                    patch.object(ngrok, "api_request", return_value={
                        "name": "unit-test", "public_url": "https://unit-test.example.invalid"
                    }) as transport, patch.dict(ngrok._current_tunnels, {}, clear=True):
                tunnel = ngrok.connect(addr, proto=proto, pyngrok_config=config)
                self.assertEqual(tunnel.public_url, "https://unit-test.example.invalid")
                process.assert_called_once_with(config)
                return transport.call_args.args[0], transport.call_args.kwargs["data"]

    def launcher_args(self, filename):
        tree = ast.parse((ROOT / "backend" / filename).read_text(encoding="utf-8-sig"))
        launcher = next(node for node in tree.body if isinstance(node, ast.FunctionDef)
                        and node.name == "start_kaggle_tunnel")
        call = next(node for node in ast.walk(launcher) if isinstance(node, ast.Call)
                    and ast.unparse(node.func) == "ngrok.connect")
        proto = next(ast.literal_eval(item.value) for item in call.keywords if item.arg == "proto")
        return ast.literal_eval(call.args[0]), proto

    def test_ver4_bare_address_reproduces_reported_v3_failure(self):
        endpoint, request = self.translated_request("3", "127.0.0.1:8000")
        self.assertTrue(endpoint.endswith("/api/endpoints"))
        bad_url = request["upstream"]["url"]
        self.assertEqual(bad_url, "http://localhost:127.0.0.1:8000")
        with self.assertRaises(ValueError):
            _ = urlsplit(bad_url).port

    def assert_launcher_upstream(self, filename, version):
        addr, proto = self.launcher_args(filename)
        endpoint, request = self.translated_request(version, addr, proto)
        if version == "3":
            self.assertTrue(endpoint.endswith("/api/endpoints"))
            upstream = request["upstream"]["url"]
        else:
            self.assertTrue(endpoint.endswith("/api/tunnels"))
            self.assertEqual(request["proto"], "http")
            upstream = request["addr"]
        self.assertEqual(upstream, "http://127.0.0.1:8000")
        self.assertEqual(urlsplit(upstream).hostname, "127.0.0.1")
        self.assertEqual(urlsplit(upstream).port, 8000)

    def test_stable_launcher_config_v2(self):
        self.assert_launcher_upstream("rent_predict_api.py", "2")

    def test_stable_launcher_config_v3(self):
        self.assert_launcher_upstream("rent_predict_api.py", "3")

    def test_alternate_launcher_config_v2(self):
        self.assert_launcher_upstream("rent_predict_api_paper_final.py", "2")

    def test_alternate_launcher_config_v3(self):
        self.assert_launcher_upstream("rent_predict_api_paper_final.py", "3")


if __name__ == "__main__":
    print("Real pyngrok version:", __version__)
    unittest.main()
