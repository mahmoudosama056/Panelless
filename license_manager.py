"""Offline, machine-bound license verification for Panelless."""

import base64
import hashlib
import json
import os
import platform
import re
import subprocess
import time
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

PRODUCT_ID = "panelless"
TOKEN_PREFIX = "PL1"
SIGNING_CONTEXT = b"panelless-license-v1\0"
CLOCK_ROLLBACK_TOLERANCE_SECONDS = 300
TRIAL_DURATION_SECONDS = 30 * 24 * 60 * 60
MAX_ACTIVATION_CODE_LENGTH = 2048
MACHINE_ID_PATTERN = re.compile(r"^[0-9a-f]{64}$")


class LicenseError(ValueError):
    """Raised when a license cannot be verified or stored safely."""


def _b64url_encode(value):
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def _b64url_decode(value):
    if not value or not re.fullmatch(r"[A-Za-z0-9_-]+", value):
        raise LicenseError("Activation code contains invalid characters.")
    try:
        return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
    except (ValueError, base64.binascii.Error) as error:
        raise LicenseError("Activation code is not valid base64.") from error


def _raw_machine_id():
    system = platform.system()
    if system == "Windows":
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography") as key:
                value, _kind = winreg.QueryValueEx(key, "MachineGuid")
        except OSError as error:
            raise LicenseError(f"Could not read the Windows machine identifier: {error}") from error
        if not value:
            raise LicenseError("Windows did not provide a machine identifier.")
        return value

    if system == "Linux":
        for path in ("/etc/machine-id", "/var/lib/dbus/machine-id"):
            try:
                value = Path(path).read_text(encoding="ascii").strip()
            except OSError:
                continue
            if value:
                return value
        raise LicenseError("Linux did not provide a machine identifier.")

    if system == "Darwin":
        try:
            result = subprocess.run(
                ["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"],
                check=True, capture_output=True, text=True, timeout=5,
            )
        except (OSError, subprocess.SubprocessError) as error:
            raise LicenseError(f"Could not read the macOS machine identifier: {error}") from error
        match = re.search(r'"IOPlatformUUID"\s*=\s*"([^"]+)"', result.stdout)
        if match:
            return match.group(1)
        raise LicenseError("macOS did not provide a machine identifier.")

    raise LicenseError(f"License activation is not supported on {system or 'this operating system'}.")


def get_machine_id():
    """Return a stable, opaque device identifier without exposing the OS machine ID."""
    raw = _raw_machine_id()
    if not isinstance(raw, str) or not raw.strip():
        raise LicenseError("Could not read the machine identifier.")
    return hashlib.sha256((PRODUCT_ID + "\0" + raw.strip()).encode("utf-8")).hexdigest()


def encode_license_payload(payload):
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def create_activation_code(private_key, machine_id, issued_at, expires_at, license_id):
    if not MACHINE_ID_PATTERN.fullmatch(machine_id):
        raise LicenseError("Machine ID must be a 64-character hexadecimal identifier.")
    if expires_at <= issued_at:
        raise LicenseError("License expiration must be later than its issue time.")
    payload = {
        "expires_at": int(expires_at),
        "issued_at": int(issued_at),
        "license_id": str(license_id),
        "machine_id": machine_id,
        "product": PRODUCT_ID,
        "version": 1,
    }
    encoded_payload = _b64url_encode(encode_license_payload(payload))
    signature = private_key.sign(SIGNING_CONTEXT + encoded_payload.encode("ascii"))
    return f"{TOKEN_PREFIX}.{encoded_payload}.{_b64url_encode(signature)}"


def verify_activation_code(token, public_key_b64, machine_id, now=None):
    if not isinstance(token, str):
        raise LicenseError("Activation code must be text.")
    if len(token) > MAX_ACTIVATION_CODE_LENGTH:
        raise LicenseError("Activation code is too long.")
    if not public_key_b64:
        raise LicenseError("License verification key is not configured in this build.")
    if not MACHINE_ID_PATTERN.fullmatch(machine_id):
        raise LicenseError("This device's machine ID is invalid.")
    parts = token.strip().split(".")
    if len(parts) != 3 or parts[0] != TOKEN_PREFIX:
        raise LicenseError("Activation code format is invalid.")
    payload_bytes = _b64url_decode(parts[1])
    signature = _b64url_decode(parts[2])
    try:
        public_bytes = base64.b64decode(public_key_b64, validate=True)
        public_key = Ed25519PublicKey.from_public_bytes(public_bytes)
        public_key.verify(signature, SIGNING_CONTEXT + parts[1].encode("ascii"))
    except (ValueError, base64.binascii.Error, InvalidSignature) as error:
        raise LicenseError("Activation code signature is invalid.") from error
    try:
        payload = json.loads(payload_bytes.decode("ascii"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise LicenseError("Activation code payload is invalid.") from error
    if not isinstance(payload, dict):
        raise LicenseError("Activation code payload is invalid.")
    if payload.get("version") != 1 or payload.get("product") != PRODUCT_ID:
        raise LicenseError("Activation code is for a different product or version.")
    if payload.get("machine_id") != machine_id:
        raise LicenseError("Activation code belongs to a different device.")
    try:
        issued_at = int(payload["issued_at"])
        expires_at = int(payload["expires_at"])
        license_id = payload["license_id"]
    except (KeyError, TypeError, ValueError) as error:
        raise LicenseError("Activation code is missing required fields.") from error
    if not isinstance(license_id, str) or not license_id:
        raise LicenseError("Activation code license ID is invalid.")
    now = int(time.time() if now is None else now)
    if issued_at > now + CLOCK_ROLLBACK_TOLERANCE_SECONDS:
        raise LicenseError("Device clock is earlier than the license issue date.")
    if expires_at <= issued_at:
        raise LicenseError("Activation code expiration is invalid.")
    if now >= expires_at:
        raise LicenseError("This license has expired.")
    return payload


class LicenseManager:
    def __init__(self, public_key_b64, state_path=None, machine_id_provider=get_machine_id, clock=time.time):
        self.public_key_b64 = public_key_b64
        self.state_path = Path(state_path or (Path.home() / ".panelless-license.json"))
        self.machine_id_provider = machine_id_provider
        self.clock = clock

    def machine_id(self):
        return self.machine_id_provider()

    def _read_state(self):
        try:
            state = json.loads(self.state_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
            raise LicenseError(f"Cannot read the saved license: {error}") from error
        if not isinstance(state, dict):
            raise LicenseError("Saved license data is invalid.")
        return state

    def _write_state(self, state):
        parent = self.state_path.parent
        try:
            parent.mkdir(parents=True, exist_ok=True)
            temporary = self.state_path.with_name(self.state_path.name + ".tmp")
            with open(temporary, "w", encoding="utf-8") as file:
                json.dump(state, file, sort_keys=True)
                file.flush()
                os.fsync(file.fileno())
            try:
                os.chmod(temporary, 0o600)
            except OSError:
                pass
            os.replace(temporary, self.state_path)
        except OSError as error:
            raise LicenseError(f"Cannot save license data: {error}") from error

    def activate(self, token):
        machine_id = self.machine_id()
        now = int(self.clock())
        payload = verify_activation_code(token, self.public_key_b64, machine_id, now)
        self._write_state({"last_seen": now, "token": token.strip()})
        return payload

    def check(self):
        state = self._read_state()
        machine_id = self.machine_id()
        now = int(self.clock())
        if not state:
            state = {"last_seen": now, "trial_started_at": now}
            self._write_state(state)
            return self._trial_payload(machine_id, now)

        last_seen = state.get("last_seen")
        if not isinstance(last_seen, int) or isinstance(last_seen, bool) or last_seen < 0:
            raise LicenseError("Saved license clock data is invalid. Activate this device again.")
        if now + CLOCK_ROLLBACK_TOLERANCE_SECONDS < last_seen:
            raise LicenseError("Device clock moved backwards. Correct the clock and reactivate.")

        token = state.get("token")
        if token:
            if not isinstance(token, str):
                raise LicenseError("Saved activation code is invalid.")
            payload = verify_activation_code(token, self.public_key_b64, machine_id, now)
        else:
            trial_started_at = state.get("trial_started_at")
            if (not isinstance(trial_started_at, int) or isinstance(trial_started_at, bool)
                    or trial_started_at < 0):
                raise LicenseError("Saved trial data is invalid. Activate this device.")
            if now >= trial_started_at + TRIAL_DURATION_SECONDS:
                raise LicenseError("The 30-day free trial has expired.")
            payload = self._trial_payload(machine_id, trial_started_at)

        if now - last_seen >= 3600:
            state["last_seen"] = now
            self._write_state(state)
        return payload

    @staticmethod
    def _trial_payload(machine_id, trial_started_at):
        return {
            "expires_at": trial_started_at + TRIAL_DURATION_SECONDS,
            "issued_at": trial_started_at,
            "license_id": "free-trial",
            "machine_id": machine_id,
            "product": PRODUCT_ID,
            "trial": True,
            "version": 1,
        }
