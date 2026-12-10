#!/usr/bin/env python3
"""Журнал пакетов студии: строка JSON на каждое действие исполнителя и короткая сводка для оркестратора.

    ledger.py append <событие> <текст> --agent WP-01 [--phase N] [--files a,b]   # пишет .plan/ledger-<агент>.jsonl
    ledger.py summary [каталог плана]                                           # сводка по всем журналам

Каталог плана: $PLAN_ID → ./.planning/$PLAN_ID, иначе ./.plan. Формат строки (его читают пульт и
оркестратор): {"tick", "ts", "agent", "phase", "event", "summary", "files"}; tick — сквозной номер по всем журналам плана.
Свой файл вместо скриптов скилла planning-with-files: студия на сервере не зависит от скиллов, установленных на Mac.
"""
from __future__ import annotations

import datetime as dt
import fcntl
import json
import os
import pathlib
import re
import sys

EVENTS = ("progress", "phase_complete", "error", "gate_block", "attest", "note")


def plan_dir(arg: str | None = None) -> pathlib.Path:
    if arg:
        return pathlib.Path(arg)
    pid = os.environ.get("PLAN_ID", "").strip()
    if pid:
        if not re.fullmatch(r"[A-Za-z0-9._-]{1,120}", pid):
            sys.exit(f"ledger: недопустимый PLAN_ID «{pid}»")
        return pathlib.Path(".planning") / pid
    return pathlib.Path(".plan")


def append(event: str, text: str, agent: str, phase: str, files: str) -> None:
    if event not in EVENTS:
        sys.exit(f"ledger: событие одно из {', '.join(EVENTS)}")
    d = plan_dir()
    if not d.is_dir():
        sys.exit(f"ledger: нет каталога плана {d}")
    agent = re.sub(r"[^A-Za-z0-9_-]", "", agent)[:40] or "main"
    text = " ".join(text.split())[:200]
    lock = d / ".ledger.lock"
    with open(lock, "a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        tick = 0
        for f in d.glob("ledger-*.jsonl"):
            for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
                try:
                    tick = max(tick, int(json.loads(line).get("tick") or 0))
                except (ValueError, AttributeError):
                    continue
        row = {"tick": tick + 1, "ts": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "agent": agent,
               "phase": phase, "event": event, "summary": text, "files": [x for x in files.split(",") if x.strip()]}
        with open(d / f"ledger-{agent}.jsonl", "a", encoding="utf-8") as out:
            out.write(json.dumps(row, ensure_ascii=False) + "\n")


def summary(arg: str | None) -> None:
    d = plan_dir(arg)
    print("=== RUN LEDGER ===")
    if not d.is_dir():
        print(f"ledger: unavailable (нет каталога {d})")
        print("==================")
        return
    total, last = 0, {}
    for f in sorted(d.glob("ledger-*.jsonl")):
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            total += 1
            last[r.get("agent", f.stem[7:])] = r.get("event", "?")
    plan = (d / "task_plan.md").read_text(encoding="utf-8", errors="replace") if (d / "task_plan.md").is_file() else ""
    done = len(re.findall(r"`?done`?", plan))
    print(f"entries: {total}")
    print(f"packages done (по task_plan.md): {done}")
    for agent, ev in sorted(last.items()):
        print(f"agent {agent}: {ev}")
    print("==================")


def main() -> None:
    a = sys.argv[1:]
    if not a or a[0] not in ("append", "summary"):
        sys.exit(__doc__)
    if a[0] == "summary":
        summary(a[1] if len(a) > 1 else None)
        return
    if len(a) < 3:
        sys.exit("ledger: append <событие> <текст> --agent WP-nn [--phase N] [--files a,b]")
    opts, rest = {"--agent": "main", "--phase": "", "--files": ""}, a[3:]
    for i in range(0, len(rest) - 1, 2):
        if rest[i] in opts:
            opts[rest[i]] = rest[i + 1]
    append(a[1], a[2], opts["--agent"], opts["--phase"], opts["--files"])


if __name__ == "__main__":
    main()
