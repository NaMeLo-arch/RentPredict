"""Exercise the launcher without joblib, real credentials, network or a real server."""
import ast
import asyncio
from contextlib import redirect_stdout
import io
import os
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[1]
FAKE_TOKEN = "unit-test-token-not-a-real-credential"
PUBLIC_URL = "https://unit-test.example.invalid"


class KaggleTunnelTests(unittest.TestCase):
    api_filename = "rent_predict_api.py"

    def setUp(self):
        source = ROOT / "backend" / self.api_filename
        tree = ast.parse(source.read_text(encoding="utf-8-sig"))
        launcher = next(node for node in tree.body if isinstance(node, ast.FunctionDef)
                        and node.name == "start_kaggle_tunnel")
        self.launcher_version = next(ast.literal_eval(node.value) for node in tree.body
                                     if isinstance(node, ast.Assign) and any(
                                         isinstance(target, ast.Name) and target.id == "KAGGLE_LAUNCHER_VERSION"
                                         for target in node.targets))
        self.namespace = {
            "KAGGLE_LAUNCHER_VERSION": self.launcher_version, "app": object(),
            "_notebook_server": None, "_notebook_task": None, "_notebook_tunnel_url": None,
            "model_metadata": lambda: {"model_version": "Model paper final v3"}
        }
        exec(compile(ast.Module(body=[launcher], type_ignores=[]), str(source), "exec"), self.namespace)
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        self.servers = []
        self.server_failure = False
        owner = self

        class Server:
            def __init__(self, config):
                self.config = config
                self.should_exit = False
                self.started = False
                self.stopped = False
                owner.servers.append(self)

            async def serve(self):
                if owner.server_failure:
                    raise RuntimeError("fake startup failure")
                self.started = True
                try:
                    while not self.should_exit:
                        await asyncio.sleep(0.001)
                finally:
                    self.stopped = True

        self.default_config = types.SimpleNamespace(
            auth_token="preexisting-config-value", ngrok_path="/fake/ngrok",
            config_path="/fake/ngrok.yml", config_version="2", ngrok_version="3"
        )
        self.ngrok = types.SimpleNamespace(
            connect=Mock(return_value=types.SimpleNamespace(public_url=PUBLIC_URL)),
            get_tunnels=Mock(return_value=[]),
            set_auth_token=Mock(side_effect=AssertionError("Must not write ngrok credentials")),
            disconnect=Mock(side_effect=AssertionError("Must not preemptively disconnect"))
        )
        self.secret_getter = Mock(return_value=FAKE_TOKEN)
        pyngrok = types.ModuleType("pyngrok")
        pyngrok.ngrok = self.ngrok
        pyngrok.conf = types.SimpleNamespace(get_default=lambda: self.default_config)
        self.module_patch = patch.dict(sys.modules, {
            "pyngrok": pyngrok,
            "nest_asyncio": types.SimpleNamespace(apply=lambda: None),
            "uvicorn": types.SimpleNamespace(Server=Server, Config=lambda app, **kwargs: kwargs),
            "kaggle_secrets": types.SimpleNamespace(
                UserSecretsClient=lambda: types.SimpleNamespace(get_secret=self.secret_getter)
            )
        })
        self.module_patch.start()
        self.env_patch = patch.dict(os.environ, {"NGROK_AUTHTOKEN": FAKE_TOKEN})
        self.env_patch.start()
        self.output = io.StringIO()

    def tearDown(self):
        for server in self.servers:
            server.should_exit = True
        pending = asyncio.all_tasks(self.loop)
        if pending:
            self.loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
        self.loop.close()
        asyncio.set_event_loop(None)
        self.env_patch.stop()
        self.module_patch.stop()

    def start(self):
        with redirect_stdout(self.output):
            return self.namespace["start_kaggle_tunnel"]()

    def test_runtime_auth_without_config_write(self):
        self.assertEqual(self.start(), PUBLIC_URL)
        addr = self.ngrok.connect.call_args.args[0]
        config = self.ngrok.connect.call_args.kwargs["pyngrok_config"]
        self.assertEqual(addr, "http://127.0.0.1:8000")
        self.assertEqual(self.ngrok.connect.call_args.kwargs["proto"], "http")
        self.assertIsNot(config, self.default_config)
        self.assertEqual(config.auth_token, FAKE_TOKEN)
        self.assertEqual(config.config_path, self.default_config.config_path)
        self.assertEqual(config.config_version, "2")
        self.assertEqual(self.default_config.auth_token, "preexisting-config-value")
        self.ngrok.set_auth_token.assert_not_called()
        self.ngrok.disconnect.assert_not_called()
        self.assertIn(f"Kaggle launcher: {self.launcher_version}\n", self.output.getvalue())
        self.assertNotIn(FAKE_TOKEN, self.output.getvalue())
        self.assertEqual(self.servers[0].config["port"], 8000)

    def test_environment_token_is_trimmed(self):
        os.environ["NGROK_AUTHTOKEN"] = "  " + FAKE_TOKEN + "\n"
        self.start()
        self.assertEqual(self.ngrok.connect.call_args.kwargs["pyngrok_config"].auth_token, FAKE_TOKEN)
        self.secret_getter.assert_not_called()

    def test_blank_environment_uses_kaggle_secret(self):
        os.environ["NGROK_AUTHTOKEN"] = " \n"
        self.start()
        self.secret_getter.assert_called_once_with("NGROK_AUTHTOKEN")

    def test_blank_secret_stops_before_starting_server(self):
        os.environ["NGROK_AUTHTOKEN"] = ""
        self.secret_getter.return_value = " \n"
        with self.assertRaisesRegex(RuntimeError, "NGROK_AUTHTOKEN"):
            self.start()
        self.assertEqual(self.servers, [])
        self.ngrok.connect.assert_not_called()

    def test_repeat_reuses_live_owned_tunnel(self):
        self.start()
        first_server = self.servers[0]
        self.ngrok.get_tunnels.return_value = [types.SimpleNamespace(public_url=PUBLIC_URL)]
        self.assertEqual(self.start(), PUBLIC_URL)
        self.assertTrue(first_server.stopped)
        self.assertTrue(self.servers[1].started)
        self.assertEqual(self.ngrok.connect.call_count, 1)
        self.assertEqual(self.ngrok.get_tunnels.call_count, 1)
        self.ngrok.disconnect.assert_not_called()

    def test_missing_old_tunnel_is_recreated(self):
        self.namespace["_notebook_tunnel_url"] = "https://stale.example.invalid"
        self.assertEqual(self.start(), PUBLIC_URL)
        self.ngrok.get_tunnels.assert_called_once()
        self.ngrok.connect.assert_called_once()

    def test_failed_connect_is_redacted_and_does_not_publish_url(self):
        self.ngrok.connect.side_effect = RuntimeError("Authentication failed: " + FAKE_TOKEN)
        with self.assertRaises(RuntimeError) as caught:
            self.start()
        self.assertIn("127.0.0.1:8000", str(caught.exception))
        self.assertNotIn(FAKE_TOKEN, str(caught.exception))
        self.assertIn("[REDACTED]", str(caught.exception))
        self.assertTrue(caught.exception.__suppress_context__)
        self.assertIsNone(self.namespace["_notebook_tunnel_url"])
        self.assertTrue(self.servers[0].started)
        self.assertNotIn("Prediction API", self.output.getvalue())

    def test_failed_status_check_never_returns_stale_url(self):
        self.namespace["_notebook_tunnel_url"] = PUBLIC_URL
        self.ngrok.get_tunnels.side_effect = RuntimeError("ngrok agent unavailable")
        with self.assertRaises(RuntimeError):
            self.start()
        self.assertIsNone(self.namespace["_notebook_tunnel_url"])
        self.ngrok.connect.assert_not_called()
        self.ngrok.disconnect.assert_not_called()

    def test_server_failure_does_not_touch_ngrok(self):
        self.server_failure = True
        with self.assertRaisesRegex(RuntimeError, "fake startup failure"):
            self.start()
        self.ngrok.get_tunnels.assert_not_called()
        self.ngrok.connect.assert_not_called()

    def test_invalid_tunnel_response_does_not_publish_url(self):
        self.ngrok.connect.return_value.public_url = None
        with self.assertRaises(RuntimeError):
            self.start()
        self.assertIsNone(self.namespace["_notebook_tunnel_url"])

    def test_can_retry_after_connect_failure(self):
        self.ngrok.connect.side_effect = RuntimeError("temporary network failure")
        with self.assertRaises(RuntimeError):
            self.start()
        self.ngrok.connect.side_effect = None
        self.assertEqual(self.start(), PUBLIC_URL)
        self.assertEqual(self.ngrok.connect.call_count, 2)
        self.assertTrue(self.servers[0].stopped)


class AlternateApiKaggleTunnelTests(KaggleTunnelTests):
    api_filename = "rent_predict_api_paper_final.py"


if __name__ == "__main__":
    unittest.main()
