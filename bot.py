import os
import requests
from flask import Flask, request

TOKEN = os.environ["TELEGRAM_TOKEN"]
CHAT_ID = os.environ["CHAT_ID"]

app = Flask(__name__)

def send_message(text):
    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    requests.post(url, json={
        "chat_id": CHAT_ID,
        "text": text
    }, timeout=15)

@app.route("/", methods=["GET"])
def home():
    return "EUR USD Signals bot is running!"

@app.route("/telegram", methods=["POST"])
def telegram():
    data = request.json or {}
    message = data.get("message", {})
    text = message.get("text", "")

    if text == "/start":
        send_message("Salut! EUR USD Signals este pornit. Scrie /test pentru verificare.")
    elif text == "/test":
        send_message("Test reusit! Botul Telegram este conectat.")
    return "OK"

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8080)))
