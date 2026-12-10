#!/usr/bin/env python3
"""Поддельный шлюз моделей для проверок: формат OpenAI, ответ потоком, ключ сверяется. Ответ всегда «готово».

  python3 -I tests/fake_gateway.py <порт> <ключ>
"""
import http.server
import json
import sys

PORT, KEY = int(sys.argv[1]), sys.argv[2]


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, code, obj):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.path == "/v1/models":
            return self.reply(200, {"object": "list", "data": [{"id": "test/fast", "object": "model"}]})
        self.reply(404, {"error": {"message": "нет"}})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        if self.headers.get("Authorization") != f"Bearer {KEY}":
            return self.reply(401, {"error": {"message": "ключ не тот"}})
        if self.path != "/v1/chat/completions":
            return self.reply(404, {"error": {"message": "нет"}})
        model = body.get("model")
        usage = {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}
        if not body.get("stream"):
            return self.reply(200, {"id": "x", "object": "chat.completion", "model": model, "usage": usage,
                                    "choices": [{"index": 0, "finish_reason": "stop",
                                                 "message": {"role": "assistant", "content": "готово"}}]})
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        chunks = [{"choices": [{"index": 0, "delta": {"role": "assistant", "content": "готово"}, "finish_reason": None}]},
                  {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]},
                  {"choices": [], "usage": usage}]
        for c in chunks:
            ev = {"id": "x", "object": "chat.completion.chunk", "model": model, **c}
            self.wfile.write(f"data: {json.dumps(ev, ensure_ascii=False)}\n\n".encode())
        self.wfile.write(b"data: [DONE]\n\n")


srv = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), H)
print("ready", flush=True)
srv.serve_forever()
