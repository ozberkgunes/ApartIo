"""Ayarların .env dosyasından okunması. config.py geçici bir klasöre kopyalanıp ayrı süreçte çalıştırılır."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

CONFIG = Path(__file__).resolve().parent.parent / "app" / "config.py"
KEYS = ("DATABASE_URL", "APARTIO_SECRET_KEY", "FORWARDED_ALLOW_IPS", "APARTIO_REMINDERS", "RENDER")


def run_config(tmp_path, env_file=None, **env):
    (tmp_path / "app").mkdir()
    shutil.copy(CONFIG, tmp_path / "app" / "config.py")
    if env_file is not None:
        (tmp_path / ".env").write_text(env_file)
    base = {k: v for k, v in os.environ.items() if k not in KEYS}
    code = "import config as c; print(c.DATABASE_URL, c.SECRET_KEY, c.TRUSTED_PROXIES, c.REMINDERS_ENABLED)"
    return subprocess.run([sys.executable, "-c", code], cwd=tmp_path / "app", env=base | env, capture_output=True, text=True)


def test_settings_come_from_env_file(tmp_path):
    r = run_config(tmp_path, "DATABASE_URL=sqlite:///x.db\nAPARTIO_SECRET_KEY=abc\nAPARTIO_REMINDERS=0\nFORWARDED_ALLOW_IPS=*\n")
    assert r.stdout.split() == ["sqlite:///x.db", "abc", "*", "False"], r.stderr


def test_real_environment_wins_over_file(tmp_path):
    r = run_config(tmp_path, "DATABASE_URL=sqlite:///dosya.db\n", DATABASE_URL="sqlite:///ortam.db")
    assert r.stdout.split()[0] == "sqlite:///ortam.db", r.stderr


@pytest.mark.parametrize("prefix", ["postgres://", "postgresql://", "postgresql+psycopg://"])
def test_hosted_postgres_urls_use_installed_driver(tmp_path, prefix):
    r = run_config(tmp_path, f"DATABASE_URL={prefix}u:p$a#b@h/d\n")
    assert r.stdout.split()[0] == "postgresql+psycopg://u:p$a#b@h/d", r.stderr


def test_missing_settings_fail_loudly(tmp_path):
    r = run_config(tmp_path)
    assert r.returncode != 0 and ".env.example" in r.stderr


def test_render_requires_secret_key(tmp_path):
    r = run_config(tmp_path, "DATABASE_URL=sqlite:///x.db\nAPARTIO_SECRET_KEY=\n", RENDER="true")
    assert r.returncode != 0 and "APARTIO_SECRET_KEY" in r.stderr
