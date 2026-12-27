
import os
import logging
import requests
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from flask import Flask, request

logging.basicConfig(level=logging.INFO)

TOKEN = os.environ["TELEGRAM_TOKEN"]
API_KEY = os.environ["TWELVE_DATA_API_KEY"]

app = Flask(__name__)

BUCHAREST = ZoneInfo("Europe/Bucharest")


def send_message(chat_id, text):
    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    response = requests.post(
        url,
        json={"chat_id": chat_id, "text": text},
        timeout=15
    )
    logging.info("Telegram response: %s", response.status_code)


def ema(values, period):
    result = values[0]
    multiplier = 2 / (period + 1)

    for value in values[1:]:
        result = (value - result) * multiplier + result

    return result


def rsi(values, period=14):
    changes = [
        values[i] - values[i - 1]
        for i in range(1, len(values))
    ]

    gains = [max(change, 0) for change in changes]
    losses = [max(-change, 0) for change in changes]

    avg_gain = sum(gains[-period:]) / period
    avg_loss = sum(losses[-period:]) / period

    if avg_loss == 0:
        return 100

    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))


def analyze():
    url = "https://api.twelvedata.com/time_series"

    params = {
        "symbol": "EUR/USD",
        "interval": "1min",
        "outputsize": 100,
        "timezone": "UTC",
        "apikey": API_KEY
    }

    response = requests.get(url, params=params, timeout=20)
    data = response.json()

    if response.status_code != 200 or "values" not in data:
        message = data.get("message", "Datele nu sunt disponibile.")
        return f"Nu pot analiza acum EUR/USD: {message}"

    candles = list(reversed(data["values"]))

    if len(candles) < 30:
        return "Nu există suficiente date pentru analiză."

    try:
        candle_time = datetime.fromisoformat(
            candles[-1]["datetime"]
        ).replace(tzinfo=timezone.utc)

    except (ValueError, KeyError):
        return "Nu pot verifica ora ultimei lumânări. Semnal oprit."

    now_utc = datetime.now(timezone.utc)
    now_local = now_utc.astimezone(BUCHAREST)
    candle_local = candle_time.astimezone(BUCHAREST)

    age_seconds = (now_utc - candle_time).total_seconds()

    if age_seconds < -60:
        return (
            "ATENȚIE: Datele primite au o oră în viitor.\n"
            "Nu emit niciun semnal.\n\n"
            f"Ora România: {now_local:%Y-%m-%d %H:%M:%S}\n"
            f"Ultima lumânare: {candle_local:%Y-%m-%d %H:%M:%S}"
        )

    if age_seconds > 300:
        age_minutes = int(age_seconds // 60)

        return (
            "DATE PREA VECHI – SEMNAL OPRIT.\n\n"
            f"Ultima lumânare: {candle_local:%Y-%m-%d %H:%M:%S}\n"
            f"Vechimea datelor: {age_minutes} minute\n"
            f"Ora România: {now_local:%Y-%m-%d %H:%M:%S}\n\n"
            "Așteaptă date actualizate înainte de o nouă analiză."
        )

    closes = [float(candle["close"]) for candle in candles]

    fast_ema = ema(closes[-50:], 9)
    slow_ema = ema(closes[-50:], 21)
    current_rsi = rsi(closes[-15:])
    last_price = closes[-1]

    if fast_ema > slow_ema and 50 < current_rsi < 70:
        signal = "CALL 🟢"
    elif fast_ema < slow_ema and 30 < current_rsi < 50:
        signal = "PUT 🔴"
    else:
        signal = "WAIT 🟡"

    age_minutes = max(0, int(age_seconds // 60))

    return (
        "EUR/USD – ANALIZĂ DEMO\n\n"
        f"Semnal: {signal}\n"
        f"Preț: {last_price:.5f}\n"
        f"RSI (14): {current_rsi:.2f}\n"
        f"EMA 9: {fast_ema:.5f}\n"
        f"EMA 21: {slow_ema:.5f}\n\n"
        f"Ora România: {now_local:%Y-%m-%d %H:%M:%S}\n"
        f"Ultima lumânare: {candle_local:%Y-%m-%d %H:%M:%S}\n"
        f"Vechimea datelor: {age_minutes} minute\n\n"
        "Expirare de test: 1 minut.\n"
        "Semnal experimental, fără garanția rezultatului."
    )


@app.route("/", methods=["GET"])
def home():
    return "EUR USD Signals bot is running!"


@app.route("/telegram", methods=["POST"])
def telegram():
    data = request.get_json(silent=True) or {}
    message = data.get("message") or {}
    chat = message.get("chat") or {}
    chat_id = chat.get("id")
    text = message.get("text", "").strip()

    if not chat_id:
        return "OK", 200

    if text == "/start":
        send_message(
            chat_id,
            "Salut! EUR USD Signals este pornit. "
            "Scrie /signal pentru analiza EUR/USD."
        )

    elif text == "/test":
        send_message(
            chat_id,
            "Test reusit! Botul Telegram este conectat."
        )

    elif text.startswith("/signal"):
        send_message(
            chat_id,
            "Verific datele EUR/USD. Te rog asteapta..."
        )

        try:
            result = analyze()
            send_message(chat_id, result)

        except Exception:
            logging.exception("Eroare la analiza EUR/USD")
            send_message(
                chat_id,
                "Analiza nu a reusit. Verifica Logs in Render."
            )

    return "OK", 200


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 8080))
    )
