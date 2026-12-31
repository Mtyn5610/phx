"""Offline contract tests for model discovery and CLI selection."""
import importlib
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import httpx

CLIENT = Path(__file__).resolve().parents[2] / "phoenix-client"


class InventoryTests(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, str(CLIENT))
        self.addCleanup(sys.path.remove, str(CLIENT))
        self.inventory = importlib.import_module("agent_core.model_inventory")
        self.unavailable = importlib.import_module("agent_core.local_model").ModelUnavailable
        self.digest = "ab" * 32

    def row(self, name="example:latest", **overrides):
        return {"name": name, "model": name, "digest": self.digest, "size": 123, **overrides}

    def client(self, response):
        def handler(request):
            self.assertEqual(str(request.url), self.inventory.ModelInventory.ENDPOINT)
            self.assertEqual(request.method, "GET")
            self.assertEqual(request.content, b"")
            self.assertNotIn("authorization", request.headers)
            return response
        return self.inventory.ModelInventory(transport=httpx.MockTransport(handler))

    def test_inventory_and_selection_filter_cloud_names(self):
        response = httpx.Response(200, json={"models": [
            self.row("z:latest"), self.row("example:cloud"), self.row(),
            self.row("https://remote.test/model"), self.row("example:other"),
        ]})
        client = self.client(response)
        self.assertEqual([x.name for x in client.installed(consent=True)],
                         ["example:latest", "example:other", "z:latest"])
        self.assertEqual(client.select("example", consent=True,
                                       expected_digest=self.digest.upper()).name, "example:latest")
        self.assertEqual(client.select("example:other", consent=True).size_bytes, 123)

    def test_no_consent_no_network(self):
        def handler(request):
            self.fail("Network touched before consent")
        client = self.inventory.ModelInventory(transport=httpx.MockTransport(handler))
        with self.assertRaises(PermissionError):
            client.installed()
        with self.assertRaises(PermissionError):
            client.select("example")

    def test_missing_and_digest_mismatch_fail_without_download(self):
        client = self.client(httpx.Response(200, json={"models": [self.row()]}))
        with self.assertRaisesRegex(self.unavailable, "not listed"):
            client.select("absent", consent=True)
        with self.assertRaisesRegex(self.unavailable, "does not match"):
            client.select("example", consent=True, expected_digest="00" * 32)
        with self.assertRaises(ValueError):
            client.select("example:cloud", consent=True)
        with self.assertRaises(ValueError):
            client.select("example", consent=True, expected_digest="invalid")

    def test_empty_inventory(self):
        client = self.client(httpx.Response(200, json={"models": []}))
        self.assertEqual(client.installed(consent=True), ())

    def test_invalid_metadata_fails_without_exposing_response(self):
        cases = [
            {"models": [self.row(size=True)]},
            {"models": [self.row(size=0)]},
            {"models": [self.row(digest="private-marker")]},
            {"models": [self.row(model="different")]},
            {"models": [self.row(), self.row(size=456)]},
            {"models": [None]},
            {"models": [self.row()] * 257},
            {"models": {}},
        ]
        for body in cases:
            with self.subTest(body=body):
                with self.assertRaises(self.unavailable) as error:
                    self.client(httpx.Response(200, json=body)).installed(consent=True)
                self.assertNotIn("private-marker", str(error.exception))

    def test_bad_http_and_size_never_follow_redirect(self):
        for response in [
            httpx.Response(302, headers={"Location": "https://remote.test"}),
            httpx.Response(503, content=b"private-marker"),
            httpx.Response(200, content=b"x" * (256 * 1024 + 1)),
            httpx.Response(200, content=b"private-marker"),
        ]:
            with self.subTest(status=response.status_code):
                with self.assertRaises(self.unavailable) as error:
                    self.client(response).installed(consent=True)
                self.assertNotIn("private-marker", str(error.exception))

    def test_cli_list_does_not_open_vault(self):
        cli = importlib.import_module("main_client")
        with patch.object(sys, "argv", ["main_client.py", "--list-models"]), \
             patch("builtins.input", return_value="yes"), \
             patch.object(cli, "ModelInventory") as inventory, \
             patch.object(cli, "getpass") as getpass, \
             patch.object(cli, "LocalPrivacyVault") as vault:
            inventory.return_value.installed.return_value = ()
            cli.main()
            inventory.return_value.installed.assert_called_once_with(consent=True)
            getpass.assert_not_called()
            vault.assert_not_called()

    def test_cli_declined_model_does_not_probe_or_open_vault(self):
        cli = importlib.import_module("main_client")
        with patch.object(sys, "argv", ["main_client.py", "--local-model", "example"]), \
             patch("builtins.input", return_value="no"), \
             patch.object(cli, "ModelInventory") as inventory, \
             patch.object(cli, "getpass") as getpass:
            cli.main()
            inventory.assert_not_called()
            getpass.assert_not_called()


if __name__ == "__main__":
    unittest.main()
