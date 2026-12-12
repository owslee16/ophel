#!/usr/bin/env python3
"""Приёмка плана кодом (v2): механические критерии Е1–Е6, Е8–Е9, П1, П3–П8, П11–П18, Р1–Р7 и сводка «что запускать».

Запуск: python3 plan-check.py [.plan] [--no-count]
Совместим с планами v1 (с отдельным VERIFY.md) и планами v2 (4 базовых файла + проверки П14 No-Placeholders и П15
сходимости символов и волн с CONTRACTS.md).
Заход вида «рефакторинг» (в плане лежит снимок `facts/refactor-before.json`): пакеты только двух видов — «страховка»
(тесты, зелёные на нынешнем коде) и «преобразование» (шаги из закрытого списка, тесты не меняются); критерии Р1–Р7
вместо Е2 и П4 («тест сейчас падает» у рефакторинга не бывает). Статус `reverted` — пакет откатан, его файлы как в базе.
Заход вида bugfix (в плане лежит `facts/bugs-confirmed.json` — итог сверки ошибок прода дирижёром): правила Б1–Б4 —
пакет на каждую подтверждённую ошибку (строки «Баг:» и «Фича:»), фича из карты продукта, сценарий
`tests/features/<фича>.feature` в шагах.
Отказы считаются в `<план>/plan-check-rejects.json`: повторная проверка того же плана — тот же отказ, принятый план
обнуляет счёт. Второй отказ подряд (план переписан, а нарушения остались) — строка «СТОП: план не принят дважды — итог
и выход» и код 3: дирижёр по нему гасит заход, второго возврата планировщику не бывает.
Запись, а не смысл, правит сам скрипт (строки «ИСПРАВЛЕНО КОДОМ»): знаки после «→ код 0» в строках проверок и пробы
доставки, записанные таблицей. Содержание плана при этом не меняется, повторный запуск ничего не трогает.
Две части для владельца — `PRODUCT.md` (П16: продукт, без кода и путей) и `SPEC.md` (П17: техническое задание рою) —
обязательны, когда в каталоге плана лежит метка `owner-doc.on`: её кладёт студия на фазах плана и правки.
Код возврата: 0 — нарушений нет, 1 — есть (первый отказ), 2 — плана нет, 3 — второй отказ подряд, стоп.
"""
import hashlib
import json
import re
import sys
from pathlib import Path

ARGS = [x for x in sys.argv[1:] if not x.startswith("--")]
NO_COUNT = "--no-count" in sys.argv[1:]          # самопроверка планировщика: отказ в счёт не идёт, заход не останавливает
plan = Path(ARGS[0] if ARGS else ".plan")
if not plan.is_dir() or not (plan / "task_plan.md").is_file():
    print(f"ПЛАНА НЕТ: в {plan}/ нет task_plan.md — один вызов planner с брифом дословно.")
    sys.exit(2)

# Наличие отдельного VERIFY.md отличает старый формат при продолжении захода.
legacy = (plan / "VERIFY.md").is_file()

BANNED = ["при необходимости", "на усмотрение", "по возможности", "и т. д.", "и т.д.", "аналогично"]
PLACEHOLDERS_RX = re.compile(
    r"(?:\b(?:TODO|TBD|FIXME)\b|implement\s+later|fill\s+in\s+details|"
    r"(?:similar\s+to|как\s+в|по\s+аналогии\s+с)\s+WP-\d+)",
    re.I,
)
STATUS = re.compile(r"(done|pending|blocked|reverted|in[_ ]progress|готов\w*)", re.I)
# рефакторинг: виды пакетов, закрытый список преобразований, что считается тестом
KINDS = ("страховка", "преобразование")
TRANSFORMS = ("выделить функцию", "перенести в модуль", "убрать повтор", "убрать мёртвый код", "разрезать файл",
              "переименовать внутреннее")
TEST_PATH = re.compile(r"(?:^|/)(?:tests?/.*|test_[^/]*\.py|[^/]*_test\.py|conftest\.py)$")
refactor_run = (plan / "facts" / "refactor-before.json").is_file()
bugfix_file = plan / "facts" / "bugs-confirmed.json"
bugfix_run = bugfix_file.is_file()
# Файлы, которые пишет планировщик. Только их читают П7/П14 и только из них складывается вариант плана для счёта отказов:
# остальное пишут другие — оркестратор (progress.md, LESSONS.md), наблюдатель захода (ANSWERS.md — ответ владельца
# кнопкой, с текстом варианта из QUESTIONS.md), критик и сверка. Нарушение в чужом файле планировщик не исправит, и после
# единственного возврата заход вставал бы (ревью PR 445).
PLANNER_FILES = ("task_plan.md", "CONTRACTS.md", "DELIVERY.md", "VERIFY.md", "STACK.md", "QUESTIONS.md", "PRODUCT.md", "SPEC.md")


def planner_file(name: str) -> bool:
    return name in PLANNER_FILES or name.startswith("WP-")
bad: list[str] = []
notes: list[str] = []


def v(crit: str, where: str, what: str) -> None:
    bad.append(f"{crit}: {where} — {what}")


# ── запись, а не смысл: её правит код ───────────────────────────────────────
# Заход center-tg-bot 12.12.2026: содержание плана было верным, а два платных круга правки ушли на точку после «код 0» и
# на пробы доставки, записанные таблицей, — планировщик по словам «нет ни одной пробы» не понял, что дело в записи.
PROBES = {"repo-ref": 2, "repo-path": 2, "host-file": 1, "host-unit": 2, "host-metric": 1, "grafana-dashboard": 2,
          "bot-revision": 1, "bot-healthy": 1}
CHECK_LABELS = ("Проверка после волны", "Финальная проверка")
PROBE_CELL = re.compile(r"`?((?:" + "|".join(PROBES) + r")(?:[ \t]+[^`|]+)?)`?")
TABLE_RULE = re.compile(r"\|?[ \t]*:?-{2,}:?[ \t]*(?:\|[ \t]*:?-{2,}:?[ \t]*)*\|?")
fixed: list[str] = []


def table_probe(line: str) -> str | None:
    """Строка таблицы с пробой → строка «- что | кладёт: `путь` | проба: вид аргументы»; не проба или неясно что куда — None."""
    cells = [c.strip() for c in line.strip().strip("|").split("|")]
    at = next((i for i, c in enumerate(cells) if PROBE_CELL.fullmatch(c)), None)
    if at is None:
        return None
    probe = " ".join(PROBE_CELL.fullmatch(cells[at]).group(1).split())
    rest = [c for i, c in enumerate(cells) if i != at and c]
    path = next((c for c in rest if re.fullmatch(r"`[^`]+`", c)), None)
    what = next((c for c in rest if c is not path), None)
    if path is None and probe.startswith("repo-") and len(probe.split()) > 1:
        path = f"`{probe.split()[1]}`"
    return f"- {what} | кладёт: {path} | проба: {probe}" if what and path else None


def normalize_delivery(text: str) -> tuple[str, int]:
    """Таблицы, в которых каждая строка — проба, становятся строками-пробами. Таблица, где проба не в каждой строке,
    остаётся как есть: что в ней проба, а что пояснение, код решать не берётся — об этом скажет П13."""
    lines, out, done, i = text.splitlines(), [], 0, 0
    while i < len(lines):
        if not lines[i].lstrip().startswith("|"):
            out.append(lines[i])
            i += 1
            continue
        j = i
        while j < len(lines) and lines[j].lstrip().startswith("|"):
            j += 1
        block = lines[i:j]
        body = block[2:] if len(block) > 2 and TABLE_RULE.fullmatch(block[1].strip()) else []
        rows = [table_probe(x) for x in body]
        if rows and all(rows):
            out += rows
            done += len(rows)
        else:
            out += block
        i = j
    return "\n".join(out) + ("\n" if text.endswith("\n") else ""), done


def normalize_checks(text: str) -> tuple[str, int]:
    """Строки проверок раздела «## Стек и проверки»: маркер «-», стрелка «→», после «код 0» — ничего. Правятся только
    знаки (точка, запятая, пробел); пояснение словами код не выбрасывает — его назовёт П5."""
    section = re.search(r"^##[ \t]+Стек и проверки[ \t]*\n(.*?)(?=^#{1,2}[ \t]|\Z)", text, re.M | re.S)
    if not section:
        return text, 0
    done, out = 0, []
    for line in section.group(1).split("\n"):
        m = re.fullmatch(r"[ \t]*[-*+][ \t]+(" + "|".join(CHECK_LABELS) + r"):[ \t]*(`[^`\n]*[^`\s][^`\n]*`)[ \t]*(?:→|->|=>|—>)"
                         r"[ \t]*код[ \t]+0[ \t.;,!]*", line)
        new = f"- {m.group(1)}: {m.group(2)} → код 0" if m else line
        done += new != line
        out.append(new)
    return text[:section.start(1)] + "\n".join(out) + text[section.end(1):], done


def normalize() -> None:
    for name, fix, what in (("task_plan.md", normalize_checks, "строк проверок приведено к виду «→ код 0»"),
                            ("DELIVERY.md", normalize_delivery, "проб переписано из таблицы строками")):
        f = plan / name
        if not f.is_file():
            continue
        old = f.read_text(encoding="utf-8", errors="replace")
        new, n = fix(old)
        if n and new != old:
            try:
                f.write_text(new, encoding="utf-8")
            except OSError:                      # каталог только для чтения: приёмка идёт по тому, что на диске
                continue
            fixed.append(f"{name}: {what} — {n}")


if not legacy:
    normalize()


def contract_tokens(contracts_text: str) -> set[str]:
    """Целые фрагменты в обратных кавычках и имена из объявлений функций и классов."""
    declaration = r"(?:async\s+def|def|class)\s+([A-Za-z_]\w*)(?=[ \t]*(?:\(|:|$))"
    found = set(re.findall(r"^[ \t]*" + declaration, contracts_text, re.M))
    for chunk in re.findall(r"`([^`\n]+)`", contracts_text):
        chunk = chunk.strip()
        found.add(chunk)
        signature = re.match(declaration, chunk) or re.fullmatch(r"([A-Za-z_]\w*)\([^\n]*\)\s*(?:->|:)\s*.+", chunk)
        if signature:
            found.add(signature.group(1))
    return found


contracts_file = plan / "CONTRACTS.md"
contracts_set = (
    contract_tokens(contracts_file.read_text(encoding="utf-8", errors="replace"))
    if not legacy and contracts_file.is_file()
    else set()
)

# ── пакеты ──────────────────────────────────────────────────────────────────
pk: dict[str, dict] = {}
deps_raw: list[tuple[str, str, str]] = []  # (from_num, dep_num, dep_tail)

for f in sorted(plan.glob("WP-*.md")):
    m = re.match(r"WP-(\d+)", f.name)
    if not m:
        continue
    num = m.group(1)
    lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
    body = [(i + 1, x) for i, x in enumerate(lines) if x.strip()]
    head = body[0][1] if body else ""
    wave = re.search(r"волна\s+(\d+)", head, re.I)
    wait = re.search(r"ждёт ответа\s+(В-\d+)", head)
    p = pk[num] = {
        "file": f.name,
        "wave": int(wave.group(1)) if wave else None,
        "wait": wait.group(1) if wait else None,
        "files": [],
        "status": "pending",
    }
    if not re.match(r"#\s*WP-\d+", head) or not wave:
        v("Е1", f"{f.name}:1", "первая строка должна называть пакет и волну: «# WP-nn имя … волна N … допущение | ждёт ответа | —»")
    second = body[1] if len(body) > 1 else (0, "")
    if not second[1].lower().startswith("файлы пакета"):
        v("Е1", f"{f.name}:{second[0] or 2}", "вторая строка должна начинаться с «Файлы пакета»")
    files_line = next((x for _, x in body if x.lower().startswith("файлы пакета")), "")
    p["files"] = re.findall(r"`([^`]+)`", files_line)
    if not p["files"]:
        v("П3", f"{f.name}", "в строке «Файлы пакета» нет явного списка файлов в обратных кавычках")
    if len(p["files"]) > 6:
        v("П8", f"{f.name}", f"файлов {len(p['files'])}, предел 6 — пакет делить")
    text = "\n".join(lines)
    km = re.search(r"^Вид пакета:\s*([^\s.,;]+)", text, re.M)
    kind = p["kind"] = km.group(1).strip("`«»").lower() if km else None
    numbered = [(n, x) for n, x in body if re.match(r"\s*\d+\.\s", x)]
    steps: list[tuple[int, str]] = []
    if kind is None:
        steps = [(n, x) for n, x in numbered if re.search(r"[Тт]ест", x)]
        if not steps:
            v("Е2", f"{f.name}", "нет пронумерованных шагов вида «N. Тест … Правка: …»")
        if len(steps) > 5:
            v("П8", f"{f.name}", f"шагов {len(steps)}, предел 5 — пакет делить")
        edits = sum(1 for _, x in body if re.search(r"[Пп]равка", x))
        if steps and edits < len(steps):
            v("Е2", f"{f.name}", f"шагов {len(steps)}, строк «Правка:» {edits} — у каждого шага должна быть правка")
        for n, x in steps:
            if not re.search(r"пада(?:ет|ют)", x):
                v("П4", f"{f.name}:{n}", "у шага не сказано, почему тест сейчас падает")
    elif kind not in KINDS:
        v("Р1", f.name, f"«Вид пакета: {kind}» — бывает только «страховка» или «преобразование»")
    elif kind == "страховка":  # тесты на нынешнее поведение: зелёные до правки, код цели не трогается
        steps = [(n, x) for n, x in numbered if re.search(r"[Тт]ест", x)]
        if not steps:
            v("Р2", f.name, "нет шагов вида «N. Тест `имя` в `файл`: фиксирует <поведение на настоящем примере>; на нынешнем коде проходит»")
        if len(steps) > 5:
            v("П8", f.name, f"шагов {len(steps)}, предел 5 — пакет делить")
        for n, x in steps:
            if re.search(r"пада(?:ет|ют)", x) or not re.search(r"проход(?:ит|ят)", x):
                v("Р2", f"{f.name}:{n}", "страховочный тест на нынешнем коде проходит — так и напиши; слова «падает» здесь быть не может")
        code = [x for x in p["files"] if not TEST_PATH.search(x)]
        if code:
            v("Р3", f.name, f"пакет «страховка» меняет только тесты, а в его файлах есть код: {', '.join(code)}")
    else:  # преобразование: шаги из закрытого списка, тесты заморожены
        steps = [(n, x) for n, x in numbered if re.search(r"[Пп]реобразование", x)]
        if not steps:
            v("Р4", f.name, "нет шагов вида «N. Преобразование: <вид из списка> — `файл:функция` … Страховка: `файл теста`»")
        if len(steps) > 3 or len(p["files"]) > 4:
            v("П8", f.name, f"шагов {len(steps)}, файлов {len(p['files'])}; у пакета «преобразование» предел 3 шага и 4 файла — пакет делить")
        for n, x in steps:
            if not any(t in x.lower() for t in TRANSFORMS):
                v("Р4", f"{f.name}:{n}", "вид преобразования не из списка: " + ", ".join(TRANSFORMS))
        tests = [x for x in p["files"] if TEST_PATH.search(x)]
        if tests:
            v("Р5", f.name, f"пакет «преобразование» не меняет тесты, а в его файлах есть: {', '.join(tests)}")
        p["safety"] = re.findall(r"Страховка:\s*`([^`\n]+)`", text)
        if len(p["safety"]) < len(steps) or any(not TEST_PATH.search(x) for x in p["safety"]):
            v("Р6", f.name, "у каждого шага нужна «Страховка: `файл теста`» — тест, который покраснеет, если шаг сломал поведение")
    p["steps"] = len(steps)
    p["bugs"] = re.findall(r"^Баг:\s*`?([^`\s]+)`?\s*$", text, re.M)
    p["feature"] = (re.findall(r"^Фича:\s*`?([^`\s]+)`?\s*$", text, re.M) or [None])[0]
    p["step_text"] = "\n".join(x for _, x in numbered)
    for crit, needle, what in (
        ("Е3", r"Журнал:.*studio-ledger", "нет строки «Журнал: по скиллу studio-ledger, агент WP-nn»"),
        ("Е5", r"Пределы:", "нет строки «Пределы: …»"),
        ("Е8", r"^Не должно измениться:\s*\S", "нет строки «Не должно измениться: <настоящие примеры из данных, которые сейчас дают верный ответ>»"),
        ("Е6", r"Отчёт:", "нет строки «Отчёт: …»"),
        ("Е9", r"^Доставка:\s*\S", "нет строки «Доставка: <кто кладёт результат на место>; проба: <вид аргументы> | не нужна — <причина>»"),
        ("П5", r"[Пп]риёмка[^`\n]{0,40}`[^`]+`", "нет команды приёмки вида «приёмка: `команда` → ожидается …»"),
    ):
        if not re.search(needle, text, re.M):
            v(crit, f.name, what)
    ban = next((x for _, x in body if x.startswith("Запрещено")), "")
    if not ban or "git commit" not in ban or "ssh" not in ban:
        v("Е4", f.name, "в строке «Запрещено:» должны быть перечислены файлы вне пакета, git commit/push/stash, ssh, scp, ansible, внешние curl")
    dep_matches = list(re.finditer(
        r"^[ \t]*(?:(?:[-*+]|\d+[.)])[ \t]+)?Зависит от[ \t]+([^\n:]+):([^\n]*)$",
        text,
        re.M,
    ))
    has_dependency = (
        any(re.search(r"WP-\d+", dm.group(1)) for dm in dep_matches)
        or (legacy and re.search(r"Зависит от WP-\d+\s*:", text))
    )
    if p["wave"] and p["wave"] > 1 and not has_dependency:
        v("П12", f.name, f"пакет стоит в волне {p['wave']}, но нет строки «Зависит от WP-xx: <модуль или функция>»")
    for dm in dep_matches:
        dep_spec, tail = dm.groups()
        if not legacy and not re.fullmatch(r"WP-\d+(?:\s*,\s*WP-\d+)*", dep_spec.strip()):
            v("П12", f.name, f"в строке «Зависит от {dep_spec}» ожидается номер WP-xx или список через запятую")
            continue
        for dn in re.findall(r"WP-(\d+)", dep_spec):
            deps_raw.append((num, dn, tail.strip()))

# ── П15 (v2): сходимость символов и волн с CONTRACTS.md ─────────────────────
if not legacy:
    if len(pk) > 1 and not contracts_file.is_file():
        v("П15", "CONTRACTS.md", "в плане больше одного пакета, но нет CONTRACTS.md с общими интерфейсами")
    for src_num, dep_num, dep_tail in deps_raw:
        src_file = pk[src_num]["file"]
        src_wave = pk[src_num]["wave"]
        if dep_num not in pk:
            v("П15", src_file, f"зависит от несуществующего пакета WP-{dep_num}")
        elif src_wave and pk[dep_num]["wave"] and pk[dep_num]["wave"] >= src_wave:
            v("П15", src_file, f"волна {src_wave} зависит от WP-{dep_num} из волны {pk[dep_num]['wave']} (зависимость должна быть из более ранней волны)")
        if not re.fullmatch(r"`[^`\n]+`(?:\s*,\s*`[^`\n]+`)*", dep_tail):
            v("П15", src_file, f"после «Зависит от WP-{dep_num}:» нужны символы или пути в обратных кавычках")
            continue
        for sym in re.findall(r"`([^`\n]+)`", dep_tail):
            target = sym.strip()
            if not target or target not in contracts_set:
                v("П15", src_file, f"символ `{target}` из «Зависит от WP-{dep_num}» не объявлен в CONTRACTS.md")

# ── Р: заход вида «рефакторинг» не смешивается с новыми возможностями; страховка — волной раньше преобразования ──
kinds = {p.get("kind") for p in pk.values()}
if refactor_run:
    for p in pk.values():
        if p.get("kind") is None:
            v("Р1", p["file"], "заход вида «рефакторинг»: у пакета нет строки «Вид пакета: страховка | преобразование» — новое поведение сюда не входит")
    if pk and "преобразование" not in kinds:
        v("Р1", "task_plan.md", "в плане рефакторинга нет ни одного пакета «преобразование»")
elif kinds - {None}:
    v("Р1", "facts/refactor-before.json", "в плане есть пакеты рефакторинга, а снимка «до» нет — рефакторинг идёт только заходом вида refactor")
safety_owner = {x: p for p in pk.values() if p.get("kind") == "страховка" for x in p["files"]}
for p in pk.values():
    for t in p.get("safety", []):
        owner = safety_owner.get(t)
        if owner and p["wave"] and owner["wave"] and owner["wave"] >= p["wave"]:
            v("Р6", p["file"], f"страховка `{t}` пишется пакетом {owner['file']} в волне {owner['wave']} — она нужна волной раньше преобразования")

# ── Б: заход вида bugfix — ровно пакет на подтверждённую ошибку, фича из карты продукта, сценарий BDD в шагах ──
if bugfix_run:
    try:
        facts = json.loads(bugfix_file.read_text(encoding="utf-8"))
        confirmed = [str(b["signature"]) for b in facts["confirmed"]]
        product_ids = {str(x) for x in facts["features"]}
    except (OSError, ValueError, KeyError, TypeError) as e:
        confirmed, product_ids = [], set()
        v("Б1", "facts/bugs-confirmed.json", f"не читается: {type(e).__name__}")
    for p in pk.values():
        if len(p["bugs"]) != 1 or p["bugs"][0] not in confirmed:
            v("Б1", p["file"], "нужна ровно одна строка «Баг: <подпись>» с подписью подтверждённой ошибки из "
              f"facts/bugs-confirmed.json, а в пакете: {', '.join(p['bugs']) or 'нет'}")
        if p["feature"] not in product_ids:
            v("Б3", p["file"], f"«Фича: {p['feature'] or '—'}» — нужен id фичи из карты продукта")
        elif f"tests/features/{p['feature']}.feature" not in p["step_text"]:
            v("Б4", p["file"], f"в шагах нет сценария `tests/features/{p['feature']}.feature` (Gherkin, метки @req, @bug, @since)")
    for sig in confirmed:
        owners = [p["file"] for p in pk.values() if sig in p["bugs"]]
        if len(owners) != 1:
            v("Б2", "task_plan.md", f"подтверждённая ошибка {sig}: пакетов {len(owners)}"
              + (f" ({', '.join(owners)})" if owners else "") + " — нужен ровно один")

# ── размытые слова (П7) и заглушки/отсылки (П14 Superpowers No-Placeholders) ──
for f in sorted(plan.glob("*.md")):
    if not planner_file(f.name) or f.name == "QUESTIONS.md":   # в вопросах владельцу варианты описывают и размыто
        continue
    for i, line in enumerate(f.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        low = line.lower()
        for b in BANNED:
            if b in low:
                v("П7", f"{f.name}:{i}", f"размытое слово «{b}»")
        # П14 только в v2; строка «Запрещено: … TODO/TBD» сама не заглушка.
        if not legacy and not line.lstrip().startswith("Запрещено"):
            pm = PLACEHOLDERS_RX.search(line)
            if pm:
                v("П14", f"{f.name}:{i}", f"запрещённая заглушка или отсылка «{pm.group(0)}» — напиши явно")

# ── доставка: пробы, которые ведущий исполнит до и после выкладки ───────────────
dl = plan / "DELIVERY.md"
probes = 0
if not dl.is_file():
    v("П13", "DELIVERY.md", "файла нет — по строке на каждый результат: «- <что> | кладёт: `путь` | проба: <вид> <аргументы>»")
else:
    dtext = dl.read_text(encoding="utf-8", errors="replace")
    for i, line in enumerate(dtext.splitlines(), 1):
        if not line.lstrip().startswith("- "):
            continue
        m = re.search(r"проба:\s*`?([a-z-]+)((?:\s+[^\s`|]+)*)", line)
        if not m or "кладёт:" not in line:
            v("П13", f"DELIVERY.md:{i}", "строка не в виде «- <что> | кладёт: `путь` | проба: <вид> <аргументы>»")
            continue
        kind, args = m.group(1), m.group(2).split()
        if kind not in PROBES:
            v("П13", f"DELIVERY.md:{i}", f"вид пробы «{kind}» не из списка: {', '.join(PROBES)}")
        elif len(args) < PROBES[kind]:
            v("П13", f"DELIVERY.md:{i}", f"у пробы «{kind}» аргументов {len(args)}, нужно {PROBES[kind]}")
        else:
            probes += 1
    if not probes and not re.search(r"Доставка не нужна:\s*\S", dtext):
        in_table = [i for i, line in enumerate(dtext.splitlines(), 1) if line.lstrip().startswith("|")
                    and (re.search(r"\bпроба\b", line, re.I) or any(PROBE_CELL.fullmatch(c.strip()) for c in line.strip().strip("|").split("|")))]
        v("П13", "DELIVERY.md", "нет ни одной пробы и нет строки «Доставка не нужна: <причина>»"
          + (f"; пробы записаны таблицей (строки {in_table[0]}–{in_table[-1]}) — таблицу скрипт и дирижёр не читают: каждую "
             "пробу перепиши отдельной строкой «- <что> | кладёт: `путь` | проба: <вид> <аргументы>»" if in_table else ""))
needs = [p["file"] for p in pk.values() if re.search(r"^Доставка:(?!\s*не нужна)", (plan / p["file"]).read_text(encoding="utf-8", errors="replace"), re.M)]
if needs and dl.is_file() and not probes:
    v("П13", "DELIVERY.md", f"пакеты с доставкой есть ({', '.join(needs)}), а проб в DELIVERY.md нет")

# ── П16 и П17: две части плана для владельца (PRODUCT.md и SPEC.md) ──────────
# Часть 1 (PRODUCT.md) владелец читает вместо пакетов: зачем продукт и какую проблему решает, функции, модули,
# архитектура, безопасность, этапы, выкладка, что поддерживать. Кода и путей в ней нет вовсе (владелец 13.12.2026:
# «в плане не должно быть кода или путей до файлов»). Часть 2 (SPEC.md) — техническое задание рою: стек, документация
# с вызовами context7, архитектура кода, уникальные решения, конфигурация, данные, выкладка, наблюдаемость, версии, тесты.
# Обе части собирает в один документ код студии, поэтому вид строк строгий.
PRODUCT_SECTIONS = ("Зачем продукт", "Что получит владелец", "Функции", "Модули", "Связи модулей", "Архитектура",
                    "Контур безопасности", "Обзор безопасности", "Этапы", "Выкладка в прод", "Что поддерживать", "Границы",
                    "Нужно от владельца", "Риски и ограничения")
WHY_LINES = ("Проблема", "Кому нужен", "Как сейчас", "Что изменится", "Как поймём, что сработало", "Если не делать")
ARCH_LINES = ("Устройство", "Ключевые решения", "Данные", "Точки отказа", "Пределы")
PERIMETER_LINES = ("Секреты", "Доступ людей", "Открыто наружу", "Личные данные")
DEPLOY_LINES = ("Среда", "Как выкладывается", "Данные и секреты", "Обновление", "Откат", "Проверка после выкладки", "Кто выполняет")
PRODUCT_TABLES = {"Функции": 3, "Модули": 3, "Контур безопасности": 4, "Обзор безопасности": 4, "Этапы": 4, "Что поддерживать": 4}
PRODUCT_MAX = 200                                   # непустых строк: документ владельцу, а не второй план
SPEC_SECTIONS = ("Стек", "Документация", "Архитектура кода", "Уникальные решения", "Конфигурация и секреты", "Данные",
                 "Выкладка", "Наблюдаемость", "Версионирование", "Тестирование", "Ошибки и устойчивость", "Стандарты кода",
                 "Инструкции исполнителям", "Критерии приёмки")
SPEC_TABLES = {"Стек": 4, "Документация": 4, "Архитектура кода": 4, "Уникальные решения": 4, "Конфигурация и секреты": 4,
               "Наблюдаемость": 4, "Критерии приёмки": 3}
SPEC_EMPTY = {"Уникальные решения": "Уникальных решений нет", "Конфигурация и секреты": "Секретов и настроек нет",
              "Данные": "Данных нет", "Выкладка": "Выкладка не нужна", "Наблюдаемость": "Наблюдаемость не меняется"}
SPEC_LINES = {"Данные": ("Хранилище", "Схема", "Миграции", "Резервная копия"),
              "Выкладка": ("Система", "Ресурс", "Сборка", "Переменные", "Здоровье", "Обновление", "Откат"),
              "Наблюдаемость": ("Журналы", "Оповещения"),
              "Версионирование": ("Схема", "Где версия", "Журнал изменений", "Метка выпуска", "Совместимость данных"),
              "Тестирование": ("Методика", "Уровни", "Подделки", "Покрытие", "Лишнее", "Фиктивные тесты"),
              "Стандарты кода": ("Стиль", "Типы", "Структура", "Имена и подписи", "Ошибки", "Зависимости")}
SPEC_MAX = 270
SPEC_RULES_MIN = 5                                  # инструкций исполнителям — не меньше: меньше пяти — это не инструкция, а лозунг
URL = re.compile(r"https?://\S+")
# Что в части 1 выдаёт код: путь, имя файла с расширением кода, имя с подчёркиванием, вызов со скобками.
CODE_MARKS = (
    (re.compile(r"`"), "обратная кавычка"),
    (re.compile(r"(?<![\w/.-])[A-Za-z0-9_.-]+/[A-Za-z0-9_./-]+\.[A-Za-z]{1,5}\b|(?<![\w/.-])(?:[A-Za-z0-9_.-]+/){2,}[A-Za-z0-9_.-]*"), "путь к файлу"),
    (re.compile(r"(?<![\w/.-])[\w-]+\.(?:py|pyi|md|ya?ml|json|toml|sh|jsx|tsx|sql|env|lock|cfg|ini|txt|service|conf)\b|\b(?:Dockerfile|Makefile)\b|(?<![\w/])\.env\b"), "имя файла"),
    (re.compile(r"\b[A-Za-z][A-Za-z0-9]*_[A-Za-z0-9_]+\b"), "имя из кода"),
    (re.compile(r"\b[A-Za-z_][\w.]*\(\)?"), "вызов из кода"),
)


def md_sections(lines: list[str]) -> dict[str, list[tuple[int, str]]]:
    out: dict[str, list[tuple[int, str]]] = {}
    cur = None
    for i, x in enumerate(lines, 1):
        h = re.match(r"##\s+(.+?)\s*$", x)
        if h:
            cur = out.setdefault(h.group(1), [])
        elif cur is not None and x.strip():
            cur.append((i, x))
    return out


def md_rows(sec: dict[str, list[tuple[int, str]]], name: str) -> list[tuple[int, list[str]]]:
    body = [(i, x) for i, x in sec.get(name, []) if x.lstrip().startswith("|")]
    return [(i, [c.strip() for c in x.strip().strip("|").split("|")]) for i, x in body[1:] if not TABLE_RULE.fullmatch(x.strip())]


def has_line(sec: dict[str, list[tuple[int, str]]], name: str, label: str) -> bool:
    return any(re.match(rf"\s*[-*]\s+{re.escape(label)}:\s*\S", x) for _, x in sec.get(name, []))


def said_none(sec: dict[str, list[tuple[int, str]]], name: str, words: str) -> bool:
    return any(re.match(rf"\s*{re.escape(words)}:\s*\S", x) for _, x in sec.get(name, []))


def norm_name(name: str) -> str:
    return name.strip(" `*«»").casefold()


product, spec = plan / "PRODUCT.md", plan / "SPEC.md"
own_modules: set[str] = set()
if not legacy and (plan / "owner-doc.on").is_file():
    if not product.is_file():
        v("П16", "PRODUCT.md", "файла нет — часть 1 для владельца по шаблону скилла plan-once: зачем продукт, что получит владелец, "
          "функции, модули и связи, архитектура, контур и обзор безопасности, этапы, выкладка в прод, что поддерживать, границы, "
          "нужно от владельца, риски")
    else:
        plines = product.read_text(encoding="utf-8", errors="replace").splitlines()
        if not re.match(r"#\s+Продукт:\s*\S", next((x for x in plines if x.strip()), "")):
            v("П16", "PRODUCT.md:1", "первая строка — «# Продукт: <название одной фразой>»")
        sec = md_sections(plines)
        for name in PRODUCT_SECTIONS:
            if not sec.get(name):
                v("П16", "PRODUCT.md", f"нет раздела «## {name}» или он пуст")
        size = sum(1 for x in plines if x.strip())
        if size > PRODUCT_MAX:
            v("П16", "PRODUCT.md", f"непустых строк {size}, предел {PRODUCT_MAX} — это документ владельцу: техника остаётся в SPEC.md, WP и CONTRACTS")
        # кода в части 1 нет: по одному нарушению на строку, с названием того, что в ней нашлось
        stage_lines = {i for i, _ in sec.get("Этапы", [])}
        for i, x in enumerate(plines, 1):
            bare = URL.sub(" ", x)
            found = next((what for rx, what in CODE_MARKS if rx.search(bare)), "")
            if found:
                v("П16", f"PRODUCT.md:{i}", f"в части для владельца кода нет, а здесь {found} — скажи то же словами, техническое перенеси в SPEC.md")
            elif re.search(r"WP-\d+", x) and i not in stage_lines:
                v("П16", f"PRODUCT.md:{i}", "номера пакетов в части для владельца — только в столбце «Пакеты» раздела «Этапы»")
        for label in WHY_LINES if sec.get("Зачем продукт") else ():
            if not has_line(sec, "Зачем продукт", label):
                v("П16", "PRODUCT.md", f"в разделе «## Зачем продукт» нет строки «- {label}: …» — с этого раздела владелец начинает читать")
        for label in ARCH_LINES if sec.get("Архитектура") else ():
            if not has_line(sec, "Архитектура", label):
                v("П16", "PRODUCT.md", f"в разделе «## Архитектура» нет строки «- {label}: …»")
        for label in PERIMETER_LINES if sec.get("Контур безопасности") else ():
            if not has_line(sec, "Контур безопасности", label):
                v("П16", "PRODUCT.md", f"в разделе «## Контур безопасности» нет строки «- {label}: …»")
        for name, width in PRODUCT_TABLES.items():
            rows = md_rows(sec, name)
            if sec.get(name) and not any(len([c for c in cells if c]) >= width for _, cells in rows):
                v("П16", "PRODUCT.md", f"в разделе «## {name}» нужна таблица по шаблону ({width} столбца) хотя бы с одной заполненной строкой")
        if sec.get("Обзор безопасности") and 0 < len(md_rows(sec, "Обзор безопасности")) < 2:
            v("П16", "PRODUCT.md", "в разделе «## Обзор безопасности» одна угроза — нужны хотя бы две по сути этого продукта")
        modules = {norm_name(cells[0]) for _, cells in md_rows(sec, "Модули") if cells and cells[0].strip(" `*")}
        own_modules = {norm_name(cells[0]) for _, cells in md_rows(sec, "Модули")
                       if cells and cells[0].strip(" `*") and "внешн" not in (cells[2] if len(cells) > 2 else "").casefold()}
        for i, x in sec.get("Связи модулей", []):
            if re.match(r"\s*Связей нет:\s*\S", x):
                continue
            m = re.match(r"\s*[-*]\s+(.+?)\s*(?:->|→)\s*(.+?)\s*:\s*\S", x)
            if not m:
                v("П16", f"PRODUCT.md:{i}", "строка связи — «- <модуль> -> <модуль>: <что передаёт>» либо одна строка «Связей нет: <причина>»")
                continue
            for end in m.groups():
                if modules and norm_name(end) not in modules:
                    v("П16", f"PRODUCT.md:{i}", f"«{end.strip(' `*')}» нет в таблице «## Модули» — схема рисуется по ней; внешнюю систему тоже впиши туда строкой")
        staged = {n for _, x in sec.get("Этапы", []) for n in re.findall(r"WP-(\d+)", x)}
        missing = [pk[n]["file"] for n in pk if n not in staged]
        if sec.get("Этапы") and missing:
            v("П16", "PRODUCT.md", f"в разделе «## Этапы» не названы пакеты: {', '.join(missing)} — каждый пакет плана относится к этапу")
        for i, x in enumerate(plines, 1):
            for n in re.findall(r"WP-(\d+)", x):
                if n not in pk:
                    v("П16", f"PRODUCT.md:{i}", f"назван WP-{n}, а такого пакета в плане нет")
        deploy = [x for _, x in sec.get("Выкладка в прод", [])]
        if deploy and not any(re.match(r"\s*Выкладка не нужна:\s*\S", x) for x in deploy):
            for label in DEPLOY_LINES:
                if not has_line(sec, "Выкладка в прод", label):
                    v("П16", "PRODUCT.md", f"в разделе «## Выкладка в прод» нет строки «- {label}: …» (если выкладки нет вовсе — одна строка «Выкладка не нужна: <причина>»)")

    if not spec.is_file():
        v("П17", "SPEC.md", "файла нет — часть 2, техническое задание рою по шаблону скилла plan-once: стек, документация с вызовами "
          "context7, архитектура кода, уникальные решения, конфигурация и секреты, данные, выкладка, наблюдаемость, версионирование, "
          "тестирование, ошибки и устойчивость, стандарты кода, инструкции исполнителям, критерии приёмки")
    else:
        slines = spec.read_text(encoding="utf-8", errors="replace").splitlines()
        if not re.match(r"#\s+ТЗ:\s*\S", next((x for x in slines if x.strip()), "")):
            v("П17", "SPEC.md:1", "первая строка — «# ТЗ: <название одной фразой>»")
        ssec = md_sections(slines)
        for name in SPEC_SECTIONS:
            if not ssec.get(name):
                v("П17", "SPEC.md", f"нет раздела «## {name}» или он пуст")
        size = sum(1 for x in slines if x.strip())
        if size > SPEC_MAX:
            v("П17", "SPEC.md", f"непустых строк {size}, предел {SPEC_MAX} — шаги пакетов остаются в WP, сигнатуры — в CONTRACTS")
        absent = {name for name, words in SPEC_EMPTY.items() if said_none(ssec, name, words)}
        for name, width in SPEC_TABLES.items():
            if ssec.get(name) and name not in absent and not any(len([c for c in cells if c]) >= width for _, cells in md_rows(ssec, name)):
                tail = f" либо одна строка «{SPEC_EMPTY[name]}: <причина>»" if name in SPEC_EMPTY else ""
                v("П17", "SPEC.md", f"в разделе «## {name}» нужна таблица по шаблону ({width} столбца) хотя бы с одной заполненной строкой{tail}")
        for name, labels in SPEC_LINES.items():
            for label in labels if ssec.get(name) and name not in absent else ():
                if not has_line(ssec, name, label):
                    tail = f" (если раздела у продукта нет — одна строка «{SPEC_EMPTY[name]}: <причина>»)" if name in SPEC_EMPTY else ""
                    v("П17", "SPEC.md", f"в разделе «## {name}» нет строки «- {label}: …»{tail}")
        for i, cells in md_rows(ssec, "Документация"):
            cells += [""] * (4 - len(cells))
            lib, link = re.search(r"/[\w.-]+/[\w.-]+", cells[1]), URL.search(cells[3])
            if not lib and not link:
                v("П17", f"SPEC.md:{i}", "строке документации нужен идентификатор context7 вида «/<орг>/<проект>» с запросом либо ссылка https:// "
                  "на раздел документации — без них исполнителю нечего открыть")
            elif not lib and not re.fullmatch(r"(?:нет\W*|[—–-])", cells[1].strip(" `"), re.I):
                v("П17", f"SPEC.md:{i}", "в столбце «context7» — идентификатор вида «/<орг>/<проект>» с запросом либо слово «нет»")
        rules = [x for _, x in ssec.get("Инструкции исполнителям", []) if re.match(r"\s*\d+[.)]\s+\S", x)]
        if ssec.get("Инструкции исполнителям") and len(rules) < SPEC_RULES_MIN:
            v("П17", "SPEC.md", f"в разделе «## Инструкции исполнителям» нумерованных правил {len(rules)}, нужно не меньше {SPEC_RULES_MIN}: "
              "одно правило — одна строка «N. что делать и чем это проверяется»")
        for i, cells in md_rows(ssec, "Критерии приёмки"):
            cells += [""] * (3 - len(cells))
            if "`" not in cells[1]:
                v("П17", f"SPEC.md:{i}", "критерий приёмки проверяет код: во втором столбце — команда или проба в обратных кавычках; "
                  "условие, которое можно проверить только глазами, критерием не является")
        coded = {norm_name(cells[0]) for _, cells in md_rows(ssec, "Архитектура кода") if cells}
        lost = sorted(m for m in own_modules if m not in coded)
        if ssec.get("Архитектура кода") and lost:
            v("П17", "SPEC.md", f"в разделе «## Архитектура кода» нет своих модулей из PRODUCT.md: {', '.join(lost)} — у каждого модуля есть место в коде")
        for i, x in enumerate(slines, 1):
            for n in re.findall(r"WP-(\d+)", x):
                if n not in pk:
                    v("П17", f"SPEC.md:{i}", f"назван WP-{n}, а такого пакета в плане нет")
        # П18: то, что ТЗ закрепляет за пакетом, — работа этого пакета. Заход center-tg-bot 13.12.2026: планировщик написал
        # новые PRODUCT.md и SPEC.md (вход по кнопке, вебхуки, склад), а пакеты оставил прежними и приписал к ним новые
        # модули — документ обещал одно, исполнители сделали бы другое.
        def spec_paths(cell: str) -> list[str]:
            got = []
            for tok in re.findall(r"`([^`]+)`", cell):
                path = tok.split(":", 1)[0].strip()
                if re.fullmatch(r"[\w.-]+(?:/[\w.-]+)*\.[A-Za-z0-9]{1,6}|[\w.-]+(?:/[\w.-]+)+", path):
                    got.append(path)
            return got

        all_files = {f for n in pk for f in pk[n]["files"]}
        for name, col in (("Архитектура кода", 1), ("Уникальные решения", 2)):
            if name in absent:
                continue
            for i, cells in md_rows(ssec, name):
                cells += [""] * (4 - len(cells))
                owners = [n for n in re.findall(r"WP-(\d+)", cells[3]) if n in pk]
                if not owners:
                    continue                             # модуль в заходе не меняется — пакета у строки нет
                files = {f for n in owners for f in pk[n]["files"]}
                lost = [path for path in spec_paths(cells[col]) if path not in files]
                if lost:
                    v("П18", f"SPEC.md:{i}", f"{', '.join('`' + x + '`' for x in lost)} — закреплено за {', '.join('WP-' + n for n in owners)}, а в "
                      "«Файлы пакета» этого нет: обещанное в ТЗ должно быть работой пакета — добавь файл и шаг в пакет либо заведи новый пакет")
        if "Наблюдаемость" not in absent:
            for i, cells in md_rows(ssec, "Наблюдаемость"):
                cells += [""] * (4 - len(cells))
                lost = [path for path in spec_paths(cells[2]) if path not in all_files]
                if lost:
                    v("П18", f"SPEC.md:{i}", f"сигнал ставится в {', '.join('`' + x + '`' for x in lost)}, а этого нет ни в одном пакете — "
                      "такой сигнал никто не поставит")

# ── сводная таблица и команды проверки волн ─────────────────────────────────
tp_lines = (plan / "task_plan.md").read_text(encoding="utf-8", errors="replace").splitlines()
tp = "\n".join(tp_lines)
if not legacy:
    section = re.search(r"^##[ \t]+Стек и проверки[ \t]*\n(.*?)(?=^#{1,2}[ \t]|\Z)", tp, re.M | re.S)
    checks = section.group(1) if section else ""
    for label in CHECK_LABELS:
        if re.search(rf"^[ \t]*-[ \t]+{label}:[ \t]*`[^`\n]*[^`\s][^`\n]*`[ \t]*→[ \t]*код 0[ \t]*$", checks, re.M):
            continue
        need = f"«- {label}: `команда` → код 0»"
        near = next((x.strip() for x in checks.splitlines() if label in x), "")
        away = next((i for i, x in enumerate(tp_lines, 1) if label + ":" in x), 0)
        if near:      # строка есть, но записана не так: назвать её саму — иначе планировщик «восстанавливает» то, что на месте
            v("П5", "task_plan.md", f"строка «{label}» в разделе «## Стек и проверки» записана не так: нужна ровно {need} — "
              f"команда в обратных кавычках, после «код 0» ничего. Сейчас: «{near[:200]}»")
        elif away:
            v("П5", f"task_plan.md:{away}", f"строка «{label}» стоит вне раздела «## Стек и проверки» — перенеси её в этот раздел в виде {need}")
        else:
            v("П5", "task_plan.md", f"нет строки {need} в разделе «## Стек и проверки»")
wave, table, seen = None, [], set()
for line in tp_lines:
    h = re.match(r"\s*#{1,6}\s.*?волна\s+(\d+)", line, re.I)
    if h:
        wave, table = int(h.group(1)), []
        continue
    sm = re.search(r"Статус\s+фазы(?:\s+(\d+))?\s*:", line)
    if sm:
        tail = line.split(":", 1)[1]
        if sm.group(1):  # «Статус фазы 2: `done`» — одна таблица на все волны: только пакеты названной волны
            table = [n for n, q in pk.items() if q["wave"] == int(sm.group(1))]
        per = re.findall(r"WP-(\d+)[^A-Za-zА-Яа-яё]{0,6}" + STATUS.pattern, tail, re.I)
        first = STATUS.search(tail)
        if per:  # «Статус фазы: WP-08 `done`, WP-09 `blocked`»
            for num, st in per:
                if num in pk:
                    pk[num]["status"], pk[num]["own"] = st.lower(), True
        elif first:  # «Статус фазы: `done`» — всем пакетам таблицы выше; строка под таблицей главнее ячейки «Статус»
            for num in table:
                pk[num]["status"] = first.group(1).lower()
        else:
            notes.append(f"СТАТУС НЕ ПРОЧИТАН: task_plan.md, строка «{line.strip()[:60]}» — исправь её сам: «Статус фазы: `done`» или «Статус фазы: WP-08 `done`, WP-09 `blocked`».")
        table = []
        continue
    if not line.lstrip().startswith("|"):
        continue
    cells = [c.strip(" `") for c in line.strip().strip("|").split("|")]
    for m in re.finditer(r"WP-(\d+)", line):
        num = m.group(1)
        if num in seen:
            continue
        seen.add(num)
        if num not in pk:
            v("П1", "task_plan.md", f"в таблице есть WP-{num}, а файла пакета нет")
            continue
        own = next((c.lower() for c in cells if STATUS.fullmatch(c)), None)
        if own:
            pk[num]["status"], pk[num]["own"] = own, True
        row_wave = next((int(c) for c in cells if c.isdigit()), None) or wave
        if row_wave and pk[num]["wave"] and row_wave != pk[num]["wave"]:
            v("П3", "task_plan.md", f"WP-{num}: в таблице волна {row_wave}, в файле пакета волна {pk[num]['wave']}")
        table.append(num)
for num, p in pk.items():
    if num not in seen:
        v("П1", "task_plan.md", f"{p['file']} не упомянут в сводной таблице")

waves: dict[int, list[str]] = {}
for num, p in pk.items():
    waves.setdefault(p["wave"] or 0, []).append(num)
for w, nums in sorted(waves.items()):
    for i, a in enumerate(nums):
        for b in nums[i + 1:]:
            both = set(pk[a]["files"]) & set(pk[b]["files"])
            if both:
                v("П3", f"волна {w}", f"{pk[a]['file']} и {pk[b]['file']} делят файлы: {', '.join(sorted(both))}")
order = sorted(w for w in waves if w)
# П12: соседние волны по одному пакету. Проба 07.12.2026: сообщение обещало «или обосновать импортом», планировщик
# обосновал, скрипт отклонил снова, а оркестратор 18 запросов подряд читал этот скрипт и правил план сам, пока заход не
# упёрся в потолок трат. Импорт отдельной волны не оправдывает: строку «Зависит от WP-xx» обязан иметь каждый пакет волны
# ≥ 2, и такое исключение пропускало бы любой план. Пара законна, только если её нельзя сложить: второй берёт код первого
# (или делит с ним файлы), а слитый пакет не влез бы в П8; либо второй — «преобразование» рефакторинга (шаги одного файла
# идут строго друг за другом, пакет — до трёх шагов; проба 07.12.2026 «страховка → 3 шага → 3 шага» была отклонена).
# Цепочка из трёх и больше таких волн получает ОДНО указание на всю цепочку: попарные указания, выполненные вместе,
# давали план, который снова отклонялся, — а второй отказ останавливает заход.
def takes_code(later: list[str], earlier: list[str]) -> bool:
    """Пакеты later берут код пакетов earlier («Зависит от») или делят с ними файлы — в одну волну им нельзя."""
    deps_of = {(src, dep) for src, dep, _ in deps_raw}
    files_a = {x for n in earlier for x in pk[n]["files"]}
    return any((s, e) in deps_of for s in later for e in earlier) or any(x in files_a for n in later for x in pk[n]["files"])


def merged_size(nums: list[str]) -> tuple[int, int]:
    return len({x for n in nums for x in pk[n]["files"]}), sum(pk[n]["steps"] for n in nums)


def foldable(first: list[str], second: list[str]) -> bool:
    """Две соседние одиночные волны (first, second — номера пакетов, слитых в один) можно сложить в одну."""
    kinds = {pk[n].get("kind") for n in first + second}
    if "преобразование" in kinds or len(kinds) > 1:    # у пакета один вид: «страховка» не меняет код, «преобразование» — тесты
        return False
    if not takes_code(second, first):
        return True                                        # второй — в волну первого
    files, steps = merged_size(first + second)
    return files <= 6 and steps <= 5                       # второй — в один пакет с первым


chains, run_ = [], []
for w in order:
    if len(waves[w]) == 1 and run_ and order.index(w) == order.index(run_[-1]) + 1:
        run_.append(w)
    else:
        if len(run_) > 1:
            chains.append(run_)
        run_ = [w] if len(waves[w]) == 1 else []
if len(run_) > 1:
    chains.append(run_)
for chain in chains:
    nums = [waves[w][0] for w in chain]
    if not any(foldable([a], [b]) for a, b in zip(nums, nums[1:])):
        continue
    layout: list[list[list[str]]] = []                    # волны → пакеты → номера исходных пакетов в слитом пакете
    for n in nums:
        last = layout[-1] if layout else None
        same = {pk[x].get("kind") for pkg in last for x in pkg} == {pk[n].get("kind")} if last else False
        if last and same and pk[n].get("kind") != "преобразование" and not takes_code([n], [x for pkg in last for x in pkg]):
            last.append([n])                               # в ту же волну, параллельно
        elif last and len(last) == 1 and foldable(last[0], [n]):
            last[0].append(n)                              # в тот же пакет
        else:
            layout.append([[n]])
    names = {n: pk[n]["file"] for n in nums}
    shown = []
    for i, wave_pkgs in enumerate(layout):
        parts = []
        for pkg in wave_pkgs:
            if len(pkg) == 1:
                parts.append(names[pkg[0]])
            else:
                files, steps = merged_size(pkg)
                parts.append(" + ".join(names[n] for n in pkg) + f" одним пакетом (файлов {files}, шагов {steps})")
        shown.append(f"волна {chain[0] + i}: " + ", ".join(parts))
    where = f"волны {chain[0]} и {chain[1]}" if len(chain) == 2 else "волны " + ", ".join(map(str, chain[:-1])) + f" и {chain[-1]}"
    v("П12", "task_plan.md", f"{where} — по одному пакету подряд ({', '.join(names[n] for n in nums)}). Сложить так — "
      + "; ".join(shown) + ". Пакет, который берёт код предыдущего, сливается с ним в один пакет (пока вместе не больше "
      "6 файлов и 5 шагов), а который не берёт — идёт в его волну. Зависимость импортом отдельную волну не оправдывает: "
      "лишняя волна — лишний запуск исполнителя и лишняя проверка")
if (plan / "LESSONS.md").is_file() and (plan / "LESSONS.md").stat().st_size > 50 and not re.search(r"LESSONS|[Уу]рок", tp):
    v("П11", "task_plan.md", "нет раздела об учёте уроков `.plan/LESSONS.md`")
for i, line in enumerate(tp_lines, 1):
    if re.search(r"Приёмка", line) and re.search(r"\bкроме\b", line):
        v("Строгость", f"task_plan.md:{i}", "в строке приёмки есть «кроме» — план не принят")

# ── вывод ───────────────────────────────────────────────────────────────────
def completed(p):
    return not p["wait"] and p["status"].startswith(("done", "готов"))


deps = {n: set() for n in pk}
for src, dep, _ in deps_raw:
    deps[src].add(dep)


def unmet_dependencies(n):
    pending, seen, unmet = list(deps[n]), set(), set()
    while pending:
        dep = pending.pop()
        if dep in seen:
            continue
        seen.add(dep)
        if dep not in pk or not completed(pk[dep]):
            unmet.add(dep)
        if dep in pk:
            pending.extend(deps[dep] - seen)
    return sorted(unmet)


for p in pk.values():
    if p["status"].startswith("reverted") and p.get("kind") not in KINDS:
        v("Р7", "task_plan.md", f"{p['file']}: статус `reverted` бывает только у пакетов рефакторинга")
pending = {n: unmet_dependencies(n) for n, p in pk.items()
           if not completed(p) and not p["wait"] and not p["status"].startswith(("blocked", "reverted"))}
print(f"ПЛАН {plan}: пакетов {len(pk)}, волн {len(order)}, проб доставки {probes}")
for x in fixed:
    print("ИСПРАВЛЕНО КОДОМ (запись, не смысл): " + x)
for w in order:
    print(f"  волна {w}:")
    for n in waves[w]:
        mark = f"ждёт {pk[n]['wait']}" if pk[n]["wait"] else pk[n]["status"]
        print(f"    {pk[n]['file']}  [{mark}]  файлы: {', '.join(pk[n]['files']) or '—'}")
ready = {w: [pk[n]["file"] for n in waves[w] if n in pending and not pending[n]] for w in order}
nxt = next((w for w in order if ready[w]), None)
held = [f"{pk[n]['file']} (не завершены: {', '.join('WP-' + dep for dep in deps_)})"
        for n, deps_ in pending.items() if deps_]
if bad:
    print("НЕ ЗАПУСКАТЬ: план не принят.")
elif nxt is not None:
    print(f"К ЗАПУСКУ ОДНОЙ ПАЧКОЙ — волна {nxt}: {', '.join(ready[nxt])}")
    print("  после проверки запиши статусы только запущенных пакетов: «Статус фазы: WP-08 `done`, WP-09 `blocked`».")
elif not held:
    print("К ЗАПУСКУ: ничего — все запускаемые пакеты закрыты.")
if held:
    print("ЗАБЛОКИРОВАНЫ зависимостями, не запускать: " + "; ".join(held))
blocked = [p["file"] for p in pk.values() if p["status"].startswith("blocked") and not p["wait"]]
if blocked:
    print("ЗАБЛОКИРОВАНЫ, повторно не запускать, назвать в итоге с причиной: " + ", ".join(blocked))
reverted = [f"{p['file']} [{', '.join(p['files'])}]" for p in pk.values() if p["status"].startswith("reverted")]
if reverted:
    print("ОТКАЧЕНЫ, файлы пакета должны совпадать с базой, назвать в итоге: " + "; ".join(reverted))
for n in notes:
    print(n)
waiting = [f"{p['file']} ({p['wait']})" for p in pk.values() if p["wait"]]
if waiting:
    print("НЕ ЗАПУСКАТЬ, назвать в итоге как ждущие владельца: " + ", ".join(waiting))


# ── счёт отказов: предел «один возврат планировщику» держит код, а не послушание модели ──────────────
# Проба 07.12.2026: после второго отказа оркестратор не написал итог, а 18 запросов подряд читал этот скрипт и правил
# task_plan.md сам, пока заход не упёрся в потолок трат 1,3 $; ни один исполнитель не запустился.
REJECTS = plan / "plan-check-rejects.json"
# Вариант плана — только файлы планировщика (PLANNER_FILES): иначе ответ владельца кнопкой или запись оркестратора на тот
# же план считались бы вторым отказом и гасили заход без положенного возврата планировщику.


def plan_version() -> str:
    h = hashlib.sha256()
    for f in sorted(plan.glob("*.md")):
        if planner_file(f.name):
            text = f.read_text(encoding="utf-8", errors="replace")
            if f.name == "task_plan.md":        # статусы пакетов ведёт оркестратор — план от них другим не становится
                text = STATUS.sub("·", "\n".join(x for x in text.splitlines() if x.strip() and not re.search(r"Статус\s+фазы", x)))
            h.update(f.name.encode() + b"\0" + text.encode() + b"\0")
    return h.hexdigest()[:16]


stop = False
try:
    if NO_COUNT:
        pass
    elif bad:
        try:
            rejected = json.loads(REJECTS.read_text(encoding="utf-8")).get("rejected", [])
        except (OSError, ValueError, AttributeError):
            rejected = []
        version = plan_version()
        if version not in rejected:        # та же проверка того же плана — тот же отказ, а не второй
            rejected.append(version)
        stop = len(rejected) >= 2
        REJECTS.write_text(json.dumps({"rejected": rejected, "stop": stop, "lines": bad[:10]}, ensure_ascii=False, indent=1) + "\n",
                           encoding="utf-8")
    else:
        REJECTS.unlink(missing_ok=True)    # план принят — возврат сработал, следующий отказ снова первый
except OSError as e:                       # каталог только для чтения: счёта нет, приёмка та же
    notes.append(f"СЧЁТ ОТКАЗОВ НЕ ЗАПИСАН: {type(e).__name__} — {REJECTS}")
    print(notes[-1])

print()
if stop:
    print("СТОП: план не принят дважды — итог и выход. Планировщика больше не звать, план самому не править, этот скрипт "
          "не читать: итог «план не принят» с этими строками, и ход окончен. Дирижёр останавливает заход сам.")
if bad:
    print(f"НАРУШЕНИЙ: {len(bad)} — план НЕ принят. "
          + ("Строки для итога:" if stop else "Один возврат планировщику, эти строки дословно (второй отказ — стоп захода):"))
    for x in bad:
        print("  " + x)
else:
    print("НАРУШЕНИЙ, проверяемых кодом, НЕТ.")
if not stop:
    print("Остаётся на тебе (ответ «да/нет» по каждому): П1 — каждый пункт брифа в пакете, в «Не делаем» или в QUESTIONS; "
          "П2 — у вопросов варианты и рекомендация; П9 — у фактов источники; П10 — «Не делаем» не отменяет требований брифа; "
          "Е7 — исполнителю хватает WP и CONTRACTS.")
sys.exit(3 if stop else 1 if bad else 0)
