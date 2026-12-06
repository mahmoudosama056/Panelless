import base64
import contextlib
import io
import json
import re
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import license_admin
from license_manager import (
    LicenseError,
    LicenseManager,
    create_activation_code,
    verify_activation_code,
)


class LicenseManagerTests(unittest.TestCase):
    def setUp(self):
        self.private_key = Ed25519PrivateKey.generate()
        public_key = self.private_key.public_key().public_bytes(
            serialization.Encoding.Raw,
            serialization.PublicFormat.Raw,
        )
        self.public_key_b64 = base64.b64encode(public_key).decode("ascii")
        self.machine_id = "a" * 64
        self.token = create_activation_code(
            self.private_key, self.machine_id, 1_000, 20_000, "test-license",
        )

    def test_signed_license_is_bound_to_device_and_expiration(self):
        payload = verify_activation_code(
            self.token, self.public_key_b64, self.machine_id, now=2_000,
        )
        self.assertEqual(payload["license_id"], "test-license")

        with self.assertRaisesRegex(LicenseError, "different device"):
            verify_activation_code(self.token, self.public_key_b64, "b" * 64, now=2_000)
        with self.assertRaisesRegex(LicenseError, "expired"):
            verify_activation_code(self.token, self.public_key_b64, self.machine_id, now=20_000)

    def test_tampered_activation_code_is_rejected(self):
        parts = self.token.split(".")
        signature = parts[2]
        replacement = "A" if signature[0] != "A" else "B"
        parts[2] = replacement + signature[1:]
        with self.assertRaisesRegex(LicenseError, "signature"):
            verify_activation_code(".".join(parts), self.public_key_b64, self.machine_id, now=2_000)

    def test_saved_clock_detects_rollback(self):
        clock = [2_000]
        with tempfile.TemporaryDirectory() as directory:
            manager = LicenseManager(
                self.public_key_b64,
                state_path=Path(directory) / "license.json",
                machine_id_provider=lambda: self.machine_id,
                clock=lambda: clock[0],
            )
            manager.activate(self.token)
            self.assertEqual(manager.check()["license_id"], "test-license")
            clock[0] = 1_000
            with self.assertRaisesRegex(LicenseError, "backwards"):
                manager.check()

    def test_saved_state_cannot_replace_signed_token_payload(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "license.json"
            path.write_text(json.dumps({"token": "PL1.invalid.invalid", "last_seen": 2_000}))
            manager = LicenseManager(
                self.public_key_b64,
                state_path=path,
                machine_id_provider=lambda: self.machine_id,
                clock=lambda: 2_000,
            )
            with self.assertRaises(LicenseError):
                manager.check()

    def test_first_run_starts_a_persistent_30_day_trial(self):
        clock = [1_000]
        with tempfile.TemporaryDirectory() as directory:
            state_path = Path(directory) / "license.json"
            manager = LicenseManager(
                self.public_key_b64,
                state_path=state_path,
                machine_id_provider=lambda: self.machine_id,
                clock=lambda: clock[0],
            )
            trial = manager.check()
            self.assertTrue(trial["trial"])
            self.assertEqual(trial["expires_at"], 1_000 + 30 * 24 * 60 * 60)

            clock[0] += 60
            restarted_manager = LicenseManager(
                self.public_key_b64,
                state_path=state_path,
                machine_id_provider=lambda: self.machine_id,
                clock=lambda: clock[0],
            )
            self.assertEqual(restarted_manager.check()["issued_at"], 1_000)

            clock[0] = trial["expires_at"]
            with self.assertRaisesRegex(LicenseError, "trial has expired"):
                restarted_manager.check()

    def test_trial_rejects_clock_rollback(self):
        clock = [2_000]
        with tempfile.TemporaryDirectory() as directory:
            manager = LicenseManager(
                self.public_key_b64,
                state_path=Path(directory) / "license.json",
                machine_id_provider=lambda: self.machine_id,
                clock=lambda: clock[0],
            )
            manager.check()
            clock[0] += 3_600
            manager.check()
            clock[0] = 2_000
            with self.assertRaisesRegex(LicenseError, "backwards"):
                manager.check()

    def test_admin_keypair_issues_a_verifiable_code_without_exposing_private_key(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            private_path = folder / "signing-key.pem"
            public_module = folder / "license_public_key.py"
            public_module.write_text('PUBLIC_KEY_B64 = ""\n', encoding="utf-8")
            with patch.object(license_admin, "PUBLIC_KEY_MODULE", public_module):
                license_admin.initialize_keypair(
                    private_path, passphrase="a secure test passphrase",
                )
                self.assertNotIn("PRIVATE", public_module.read_text(encoding="utf-8"))
                code = license_admin.issue_activation_code(
                    private_path, self.machine_id, 30,
                    passphrase="a secure test passphrase",
                )

            payload = verify_activation_code(
                code,
                re.search(r'PUBLIC_KEY_B64 = "([^"]+)"',
                          public_module.read_text(encoding="utf-8")).group(1),
                self.machine_id,
                now=int(time.time()),
            )
            self.assertEqual(payload["machine_id"], self.machine_id)

    def test_interactive_admin_issues_code_from_device_id_and_days(self):
        output = io.StringIO()
        with patch("builtins.input", side_effect=[self.machine_id, "30"]), \
                patch.object(license_admin, "issue_activation_code", return_value="PL1.test.code") as issue, \
                contextlib.redirect_stdout(output):
            result = license_admin.interactive_issue()

        self.assertEqual(result, 0)
        issue.assert_called_once_with(
            license_admin.DEFAULT_PRIVATE_KEY, self.machine_id, 30, remember_passphrase=True,
        )
        self.assertIn("PL1.test.code", output.getvalue())

    def test_interactive_admin_rejects_non_numeric_duration(self):
        output = io.StringIO()
        with patch("builtins.input", side_effect=[self.machine_id, "thirty"]), \
                contextlib.redirect_stderr(output), contextlib.redirect_stdout(io.StringIO()):
            result = license_admin.interactive_issue()

        self.assertEqual(result, 1)
        self.assertIn("invalid literal", output.getvalue())

    def test_interactive_admin_remembers_passphrase_with_windows_dpapi(self):
        password = b"a secure test passphrase"
        with tempfile.TemporaryDirectory() as directory:
            private_path = Path(directory) / "signing-key.pem"
            cache_path = Path(directory) / "signing-key-passphrase.dpapi"
            private_path.write_bytes(self.private_key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.BestAvailableEncryption(password),
            ))

            def fake_dpapi(data, protect):
                return b"protected:" + data[::-1] if protect else data[len(b"protected:"):][::-1]

            with patch.object(license_admin, "_windows_dpapi_available", return_value=True), \
                    patch.object(license_admin, "PASSPHRASE_CACHE", cache_path), \
                    patch.object(license_admin, "_protect_with_windows_dpapi", side_effect=fake_dpapi), \
                    patch.object(license_admin.getpass, "getpass", return_value=password.decode()) as prompt:
                first_code = license_admin.issue_activation_code(
                    private_path, self.machine_id, 30, remember_passphrase=True,
                )
                second_code = license_admin.issue_activation_code(
                    private_path, self.machine_id, 30, remember_passphrase=True,
                )
                stored_cache = cache_path.read_bytes()

        self.assertEqual(prompt.call_count, 1)
        self.assertNotIn(password, stored_cache)
        for code in (first_code, second_code):
            verify_activation_code(code, self.public_key_b64, self.machine_id)

    def test_running_admin_without_arguments_uses_interactive_cli(self):
        with patch.object(license_admin.sys, "argv", ["license_admin.py"]), \
                patch.object(license_admin, "interactive_issue", return_value=0) as interactive:
            self.assertEqual(license_admin.main(), 0)

        interactive.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
