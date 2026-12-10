// Модели Ophel в omp: поставщик «ophel» по двум файлам, которые пишет установщик с сайта ophellabs.space.
//   ~/.omp/agent/ophel.json      адрес шлюза и список моделей (без секретов)
//   ~/.omp/agent/ophel-llm.key   личный ключ к моделям (только для владельца файла)
// Файлов нет — плагин даёт навыки и документацию, моделей не добавляет. Ключ перевыпущен — установщик заменил файл,
// omp подхватит его при следующем запуске.
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";

const URL_RE = /^(https:\/\/[a-z0-9.-]+(:\d+)?|http:\/\/127\.0\.0\.1:\d{2,5})\/v1$/; // 127.0.0.1 — только для проверок
const KEY_RE = /^[A-Za-z0-9_.-]{8,200}$/;
const ID_RE = /^[A-Za-z0-9][A-Za-z0-9._:\/-]{0,120}$/;

export default function ophelGateway(pi: any): void {
  const dir = process.env.PI_CODING_AGENT_DIR || path.join(os.homedir(), ".omp", "agent");
  let cfg: any;
  let key: string;
  try {
    cfg = JSON.parse(fs.readFileSync(path.join(dir, "ophel.json"), "utf8"));
    key = fs.readFileSync(path.join(dir, "ophel-llm.key"), "utf8").trim();
  } catch {
    return;
  }
  if (!URL_RE.test(String(cfg?.url)) || !KEY_RE.test(key) || !Array.isArray(cfg.models)) return;
  const models = cfg.models
    .filter((m: any) => m && ID_RE.test(String(m.id)))
    .map((m: any) => ({
      id: m.id,
      name: String(m.name || m.id),
      reasoning: m.reasoning === true,
      input: ["text"],
      contextWindow: Number(m.contextWindow) || 128000,
      maxTokens: Number(m.maxTokens) || 16000,
      cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 },
    }));
  if (!models.length) return;
  pi.registerProvider("ophel", { baseUrl: cfg.url, apiKey: key, authHeader: true, api: "openai-completions", models });
}
