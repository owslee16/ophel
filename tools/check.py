#!/usr/bin/env python3
"""Проверка пакета Ophel перед выпуском. Пусто — можно выпускать; иначе список того, что исправить.

  python3 tools/check.py            проверить этот репозиторий (код выхода 1 — есть замечания)
"""
from __future__ import annotations

import json
import pathlib
import re
import sys

PLUGIN = "plugins/ophel"
SECRET = re.compile(r"(sk-[A-Za-z0-9_-]{20,}|ghp_[A-Za-z0-9]{20,}|xox[bap]-[A-Za-z0-9-]{10,}|-----BEGIN [A-Z ]*PRIVATE KEY-----"
                    r"|AKIA[0-9A-Z]{16}|fa[mpo]_[A-Za-z0-9_-]{20,})")
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
MAX_FILE = 512 * 1024


def front(text: str) -> dict:
    """Шапка SKILL.md между строками «---»: только пары «ключ: значение» верхнего уровня."""
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    out = {}
    for line in (m.group(1).splitlines() if m else []):
        k, sep, v = line.partition(":")
        if sep and not line.startswith((" ", "\t")):
            out[k.strip()] = v.strip()
    return out


def problems(root: pathlib.Path) -> list[str]:
    out: list[str] = []
    try:
        cat = json.loads((root / ".omp-plugin/marketplace.json").read_text(encoding="utf-8"))
        pkg = json.loads((root / PLUGIN / "package.json").read_text(encoding="utf-8"))
        man = json.loads((root / PLUGIN / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))
        mcp = json.loads((root / PLUGIN / ".mcp.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return [f"не читается манифест: {e}"]
    entry = next((p for p in cat.get("plugins", []) if p.get("name") == "ophel"), None)
    if cat.get("name") != "ophel" or entry is None or entry.get("source") != f"./{PLUGIN}":
        out.append("каталог: нужен name=ophel и плагин ophel с source ./plugins/ophel")
    versions = {entry.get("version") if entry else None, pkg.get("version"), man.get("version")}
    if len(versions) != 1 or not re.fullmatch(r"\d+\.\d+\.\d+", str(next(iter(versions)))):
        out.append(f"версия не совпадает в каталоге, package.json и plugin.json: {sorted(map(str, versions))}")
    for ext in (pkg.get("omp") or {}).get("extensions") or []:
        if not (root / PLUGIN / ext).is_file():
            out.append(f"расширение {ext} не найдено")
    for name, srv in (mcp.get("mcpServers") or {}).items():
        if srv.get("headers") or srv.get("env"):
            out.append(f".mcp.json: у {name} заголовки или окружение — секретов в пакете быть не должно")
        if not str(srv.get("url", "")).startswith("https://"):
            out.append(f".mcp.json: у {name} адрес не https")
    skills = root / PLUGIN / "skills"
    for d in sorted(p for p in skills.iterdir() if p.is_dir()):
        f = d / "SKILL.md"
        meta = front(f.read_text(encoding="utf-8")) if f.is_file() else {}
        if not NAME.fullmatch(d.name) or meta.get("name") != d.name:
            out.append(f"навык {d.name}: name в SKILL.md должен совпадать с именем каталога")
        if not meta.get("description"):
            out.append(f"навык {d.name}: нет description в SKILL.md")
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).as_posix()
        if rel.startswith((".git/", ".pytest_cache/")) or "/__pycache__/" in f"/{rel}/":
            continue
        if p.is_symlink():
            out.append(f"{rel}: ссылка — в пакете только обычные файлы")
        elif p.is_file():
            if p.stat().st_size > MAX_FILE:
                out.append(f"{rel}: больше {MAX_FILE // 1024} КБ")
            elif not rel.startswith("tests/") and SECRET.search(p.read_text(encoding="utf-8", errors="replace")):
                out.append(f"{rel}: похоже на секрет")
    return out


if __name__ == "__main__":
    found = problems(pathlib.Path(__file__).resolve().parents[1])
    print("\n".join(found) if found else "пакет в порядке")
    sys.exit(1 if found else 0)
