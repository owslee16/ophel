"""tests/e2e.sh, упавший до запуска поддельного шлюза, не должен убивать вызвавший его процесс (kill 0 — вся группа)."""
import os
import pathlib
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[1]


def test_early_failure_does_not_kill_caller(tmp_path):
    stub = tmp_path / "bin"
    stub.mkdir()
    curl = stub / "curl"
    curl.write_text("#!/bin/sh\nexit 22\n")  # нет сети: установка bun падает до запуска шлюза
    curl.chmod(0o755)
    env = {**os.environ, "PATH": f"{stub}:{os.environ['PATH']}"}
    # отдельная сессия: если скрипт сделает kill 0, он убьёт только эту группу, а не pytest
    r = subprocess.run(
        ["bash", "-c", 'bash "$1" 0.0.0; echo "caller-alive rc=$?"', "_", str(ROOT / "tests/e2e.sh")],
        env=env, capture_output=True, text=True, timeout=60, start_new_session=True,
    )
    assert r.returncode == 0, (r.returncode, r.stdout, r.stderr)
    assert "caller-alive rc=" in r.stdout and "caller-alive rc=0" not in r.stdout
