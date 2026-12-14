# Навык Алисы <-> OpenAI API (хостинг: Vercel)
# Без сторонних библиотек — так функция быстрее запускается.
import json
import os
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler

OPENAI_KEY = os.environ.get("OPENAI_API_KEY", "")
MODEL = os.environ.get("OPENAI_MODEL", "gpt-4.1-mini")
SYSTEM = ("Ты голосовой помощник внутри Алисы. Отвечай по-русски, коротко: "
          "1-3 предложения. Без markdown, списков, эмодзи и ссылок — ответ озвучивается.")
EXIT_WORDS = {"хватит", "стоп", "выход", "закончить", "пока"}


def ask_openai(history, text):
    # Responses API — новые модели (GPT-6 и т.д.) работают через него
    payload = {
        "model": MODEL,
        "instructions": SYSTEM,
        "input": history + [{"role": "user", "content": text}],
        "max_output_tokens": 400,
    }
    if MODEL.startswith(("gpt-5", "gpt-6", "o")):
        payload["reasoning"] = {"effort": "none"}  # без «размышлений» — быстрее
    req = urllib.request.Request(
        "https://api.openai.com/v1/responses", data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {OPENAI_KEY}"})
    try:
        # Алиса ждёт ответ не больше 4,5 с — оставляем запас
        with urllib.request.urlopen(req, timeout=3.6) as r:
            data = json.loads(r.read())
    except urllib.error.HTTPError as e:
        print("OpenAI error:", e.code, e.read()[:500])  # видно в Vercel → Logs
        raise
    parts = []
    for item in data.get("output", []):
        if item.get("type") == "message":
            for c in item.get("content", []):
                if c.get("type") == "output_text":
                    parts.append(c.get("text", ""))
    answer = "".join(parts).strip()
    if not answer:
        raise ValueError("empty answer")
    return answer


def trim_history(history):
    # История хранится в session_state; держим её маленькой
    while history and len(json.dumps(history, ensure_ascii=False).encode()) > 900:
        history = history[2:]
    return history


def build_answer(event):
    req = event.get("request", {})
    text = (req.get("original_utterance") or "").strip()
    history = (event.get("state", {}).get("session", {}) or {}).get("h", [])
    end = False

    if text.lower() == "ping":  # служебная проверка Яндекса
        answer = "pong"
    elif not text:
        answer = "Привет! Я на связи с ChatGPT. Спросите что угодно."
    elif text.lower().strip(".!") in EXIT_WORDS:
        answer, end = "До встречи!", True
    else:
        try:
            answer = ask_openai(history, text)
            history = history + [
                {"role": "user", "content": text[:200]},
                {"role": "assistant", "content": answer[:200]}]
        except Exception as e:
            print("ask_openai failed:", repr(e))
            answer = "Не успела получить ответ. Повторите, пожалуйста, или спросите короче."

    return {
        "version": event.get("version", "1.0"),
        "session": event.get("session", {}),
        "session_state": {"h": trim_history(history)},
        "response": {"text": answer[:1024], "end_session": end},
    }


class handler(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        event = json.loads(self.rfile.read(length) or b"{}")
        out = json.dumps(build_answer(event), ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.end_headers()
        self.wfile.write(out)

    def do_GET(self):  # чтобы проверить в браузере, что сервер жив
        self.send_response(200)
        self.end_headers()
        self.wfile.write("OK, навык работает".encode())
