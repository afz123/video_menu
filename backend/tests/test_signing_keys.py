import os
import subprocess
from pathlib import Path

import pytest

from app.core.config import resolve_signing_key, settings
from app.core.security import generate_table_signature, verify_table_signature

SCRIPT = Path(__file__).resolve().parents[2] / "deploy" / "ensure_secrets.sh"
PUBLISHED_QR_KEY = "video_menu_luxury_qr_secret_salt_9981"  # allowlist secret


@pytest.mark.parametrize("value", ["", "   ", PUBLISHED_QR_KEY])
def test_production_refuses_missing_or_published_key(value):
    with pytest.raises(RuntimeError, match="QR_SECRET_KEY"):
        resolve_signing_key("QR_SECRET_KEY", value, "production")


def test_unknown_environment_is_treated_as_production():
    with pytest.raises(RuntimeError):
        resolve_signing_key("JWT_SECRET_KEY", "", "staging")


def test_development_gets_random_key():
    first = resolve_signing_key("JWT_SECRET_KEY", "", "development")
    second = resolve_signing_key("JWT_SECRET_KEY", PUBLISHED_QR_KEY, "test")
    assert len(first) == 64 and len(second) == 64 and first != second


def test_own_key_is_kept():
    assert resolve_signing_key("JWT_SECRET_KEY", "own-key", "production") == "own-key"


def test_previous_qr_key_is_accepted_only_while_configured(monkeypatch):
    monkeypatch.setattr(settings, "QR_SECRET_KEY_PREVIOUS", "")
    old_signature = generate_table_signature(1, "5", "old-key")
    assert not verify_table_signature(1, "5", old_signature)

    monkeypatch.setattr(settings, "QR_SECRET_KEY_PREVIOUS", "old-key")
    assert verify_table_signature(1, "5", old_signature)
    assert not verify_table_signature(1, "6", old_signature)
    assert generate_table_signature(1, "5") != old_signature


def test_non_ascii_signature_is_rejected():
    assert not verify_table_signature(1, "5", "подпись")


def _run_script(tmp_path, volumes=""):
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir(exist_ok=True)
    docker = fake_bin / "docker"
    docker.write_text(f"#!/bin/sh\necho '{volumes}'\n")
    docker.chmod(0o755)
    target = tmp_path / "app"
    target.mkdir(exist_ok=True)
    env = {**os.environ, "PATH": f"{fake_bin}:{os.environ['PATH']}"}
    subprocess.run(["bash", str(SCRIPT), str(target)], check=True, env=env, capture_output=True)
    file = target / "secrets.env"
    assert file.stat().st_mode & 0o777 == 0o600
    lines = (line.split("=", 1) for line in file.read_text().splitlines())
    return {name: value.strip("'") for name, value in lines}


def test_script_creates_keys_once(tmp_path):
    keys = _run_script(tmp_path)
    assert set(keys) == {"JWT_SECRET_KEY", "QR_SECRET_KEY"}
    assert len(keys["JWT_SECRET_KEY"]) == 64 and keys["JWT_SECRET_KEY"] != keys["QR_SECRET_KEY"]
    assert _run_script(tmp_path) == keys


def test_script_keeps_printed_qr_codes_working_on_existing_install(tmp_path):
    keys = _run_script(tmp_path, volumes="video_menu_postgres_data")
    assert keys["QR_SECRET_KEY_PREVIOUS"] == PUBLISHED_QR_KEY
    assert keys["QR_SECRET_KEY"] != PUBLISHED_QR_KEY


def test_script_reuses_own_keys_and_replaces_published(tmp_path):
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / ".env").write_text(f"JWT_SECRET_KEY=my-own-key\nQR_SECRET_KEY={PUBLISHED_QR_KEY}\n")
    keys = _run_script(tmp_path)
    assert keys["JWT_SECRET_KEY"] == "my-own-key"
    assert keys["QR_SECRET_KEY"] not in ("", PUBLISHED_QR_KEY)
