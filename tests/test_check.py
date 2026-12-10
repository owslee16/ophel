"""Проверка пакета Ophel перед выпуском (tools/check.py): версии совпадают, навыки оформлены, секретов и ссылок нет."""
import importlib.util
import json
import pathlib
import shutil

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]


def load():
    spec = importlib.util.spec_from_file_location("check", ROOT / "tools/check.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def pkg(tmp_path):
    dst = tmp_path / "ophel"
    shutil.copytree(ROOT, dst, ignore=shutil.ignore_patterns(".git", "__pycache__", ".pytest_cache"))
    return dst


def test_package_as_committed_is_clean():
    assert load().problems(ROOT) == []


def test_version_must_match_everywhere(pkg):
    f = pkg / "plugins/ophel/package.json"
    d = json.loads(f.read_text())
    d["version"] = "9.9.9"
    f.write_text(json.dumps(d))
    assert any("версия" in p for p in load().problems(pkg))


def test_skill_needs_name_equal_to_dir_and_description(pkg):
    sk = pkg / "plugins/ophel/skills/bad"
    sk.mkdir()
    (sk / "SKILL.md").write_text("---\nname: other\n---\nтекст\n")
    out = load().problems(pkg)
    assert any("bad" in p and "name" in p for p in out) and any("bad" in p and "description" in p for p in out)


def test_secret_like_text_is_refused(pkg):
    (pkg / "plugins/ophel/skills/plan-once/leak.md").write_text("ключ sk-" + "a" * 40 + "\n")
    assert any("секрет" in p for p in load().problems(pkg))


def test_mcp_servers_carry_no_headers(pkg):
    f = pkg / "plugins/ophel/.mcp.json"
    d = json.loads(f.read_text())
    d["mcpServers"]["context7"]["headers"] = {"Authorization": "Bearer x"}
    f.write_text(json.dumps(d))
    assert any("заголов" in p for p in load().problems(pkg))


def test_symlink_is_refused(pkg):
    (pkg / "plugins/ophel/skills/plan-once/link").symlink_to("/etc/passwd")
    assert any("ссылка" in p for p in load().problems(pkg))
