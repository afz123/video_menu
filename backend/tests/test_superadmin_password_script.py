import os
import shutil
import subprocess
from pathlib import Path

import pytest

from app.core.security import verify_password

DEPLOY = Path(__file__).resolve().parents[2] / "deploy"
PASSWORD = "Новый $пароль' 2026"


@pytest.fixture
def run_script(tmp_path):
    for name in ("set_superadmin_password.sh", "ensure_secrets.sh"):
        shutil.copy(DEPLOY / name, tmp_path / name)
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    docker = fake_bin / "docker"
    docker.write_text(f'#!/bin/sh\necho "$@" >> "{tmp_path}/docker.log"\n')
    docker.chmod(0o755)
    env = {**os.environ, "PATH": f"{fake_bin}:{os.environ['PATH']}"}

    def run(first, second=None):
        return subprocess.run(
            ["bash", str(tmp_path / "set_superadmin_password.sh")],
            input=f"{first}\n{first if second is None else second}\n",
            text=True, capture_output=True, env=env,
        )

    return run


def _hashes(tmp_path):
    lines = (tmp_path / "secrets.env").read_text().splitlines()
    return [line.split("=", 1)[1].strip("'") for line in lines if line.startswith("IMMUTABLE_SUPERADMIN_HASH=")]


def test_script_stores_hash_and_restarts_backend(run_script, tmp_path):
    result = run_script(PASSWORD)
    assert result.returncode == 0, result.stderr
    assert PASSWORD not in result.stdout + result.stderr

    content = (tmp_path / "secrets.env").read_text()
    assert PASSWORD not in content
    assert "JWT_SECRET_KEY=" in content and "QR_SECRET_KEY=" in content
    assert (tmp_path / "secrets.env").stat().st_mode & 0o777 == 0o600
    (stored,) = _hashes(tmp_path)
    assert verify_password(PASSWORD, stored)
    assert "compose up -d backend" in (tmp_path / "docker.log").read_text()


def test_second_run_replaces_password_and_keeps_keys(run_script, tmp_path):
    run_script("first-password-1")
    keys = [line for line in (tmp_path / "secrets.env").read_text().splitlines() if "SECRET_KEY=" in line]
    run_script("second-password-2")
    (stored,) = _hashes(tmp_path)
    assert verify_password("second-password-2", stored)
    assert not verify_password("first-password-1", stored)
    assert keys == [line for line in (tmp_path / "secrets.env").read_text().splitlines() if "SECRET_KEY=" in line]


@pytest.mark.parametrize("first, second", [
    ("long-password-1", "long-password-2"),
    ("short", "short"),
    (" long-password-1", " long-password-1"),
])
def test_bad_input_changes_nothing(run_script, tmp_path, first, second):
    result = run_script(first, second)
    assert result.returncode == 1
    assert not (tmp_path / "secrets.env").exists()
    assert not (tmp_path / "docker.log").exists()
