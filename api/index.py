# Навык Алисы <-> OpenAI API (хостинг: Vercel)
# Без сторонних библиотек — так функция быстрее запускается.
import json
import os
import urllib.request
from http.server import BaseHTTPRequestHandler

OPENAI_KEY = os.environ.get("OPENAI_API_KEY", "")
MODEL = os.environ.get("OPENAI_MODEL", "gpt-4.1-mini")
SYSTEM = ("Ты голосовой помощник внутри Алисы. Отвечай по-русски, коротко: "
          "1-3 предложения. Без markdown, списков, эмодзи и ссылок — ответ озвучивается.")
EXIT_WORDS = {"хватит", "стоп", "выход", "закончить", "пока"}


def ask_openai(history, text):
    messages = [{"role": "system", "content": SYSTEM}] + history + [
        {"role": "user", "content": text}]
    body = json.dumps({"model": MODEL, "messages": messages,
                       "max_tokens": 250, "temperature": 0.7}).encode()
    req = urllib.request.Request(
        "https://api.openai.com/v1/chat/completions", data=body,
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {OPENAI_KEY}"})
    # Алиса ждёт ответ не больше 4,5 с — оставляем запас
    with urllib.request.urlopen(req, timeout=3.6) as r:
        data = json.loads(r.read())
    return data["choices"][0]["message"]["content"].strip()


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
        except Exception:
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
