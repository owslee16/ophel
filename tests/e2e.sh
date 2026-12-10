#!/usr/bin/env bash
# omp + каталог Ophel + расширение против поддельного шлюза — во временном домашнем каталоге.
#   bash tests/e2e.sh [версия omp]      (по умолчанию — omp-version.txt сайта)
# Успех — последняя строка «e2e: готово». Нужны bun, python3, curl.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
V="${1:-$(curl -fsSL -m 20 https://ophellabs.space/omp-version.txt | tr -d '[:space:]')}"
export HOME="$(mktemp -d)"; trap 'if [ -n "${GW:-}" ]; then kill "$GW" 2>/dev/null; fi; rm -rf "$HOME"' EXIT
export PATH="$HOME/.bun/bin:$PATH" BUN_INSTALL="$HOME/.bun"
curl -fsSL https://bun.sh/install | bash >/dev/null 2>&1
bun install -g "@oh-my-pi/pi-coding-agent@$V" >/dev/null 2>&1
omp --version
KEY="e2e-$(date +%s)-key"; PORT=$((20000 + RANDOM % 20000))
python3 -I "$ROOT/tests/fake_gateway.py" "$PORT" "$KEY" > "$HOME/gw.log" 2>&1 & GW=$!
for _ in $(seq 1 50); do grep -q ready "$HOME/gw.log" 2>/dev/null && break; sleep 0.1; done
omp plugin marketplace add "$ROOT"
omp plugin install ophel@ophel
omp plugin list --json > "$HOME/plugins.json"; grep -q '"ophel' "$HOME/plugins.json"
A="$HOME/.omp/agent"; mkdir -p "$A"
printf '%s\n' "$KEY" > "$A/ophel-llm.key"; chmod 600 "$A/ophel-llm.key"
printf '{"url":"http://127.0.0.1:%s/v1","models":[{"id":"test/fast","name":"fast","contextWindow":32000,"maxTokens":4000}],"default":"test/fast"}\n' "$PORT" > "$A/ophel.json"
# без --no-tools: этот флаг выключает и расширения (omp --help), а модели Ophel подключает именно расширение
OUT="$(omp -p --no-session --model ophel/test/fast "Ответь одним словом: готово" </dev/null 2>"$HOME/omp.err" || true)"
printf '%s\n' "$OUT" | grep -q "готово" || { cat "$HOME/omp.err" >&2; echo "e2e: модель не ответила через расширение" >&2; exit 1; }
ls "$HOME"/.omp/plugins* "$HOME"/.omp/agent/plugins* 2>/dev/null | head -5 || true
omp plugin list 2>/dev/null | head -20
# навыки лежат в кэше плагина, который omp подключает при запуске (вид пути — omp 19: plugins/cache/plugins/ophel___ophel___<версия>)
for s in plan-once studio-tdd orchestrate-plan; do
  find "$HOME/.omp" -path "*ophel*/skills/$s/SKILL.md" | grep -q . || { echo "e2e: навыка $s нет в установленном плагине" >&2; exit 1; }
done
echo "e2e: готово"
