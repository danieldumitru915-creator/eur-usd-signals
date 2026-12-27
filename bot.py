
import os
import time
import logging
import threading
import requests

from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from flask import Flask, request

logging.basicConfig(level=logging.INFO)

TOKEN = os.environ["TELEGRAM_TOKEN"]
API_KEY = os.environ["TWELVE_DATA_API_KEY"]

app = Flask(__name__)
BUCHAREST = ZoneInfo("Europe/Bucharest")

stats = {
    "win": 0,
    "loss": 0,
    "tie": 0
}

stats_lock = threading.Lock()


def send_message(chat_id, text):
    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"

    response = requests.post(
        url,
        json={"chat_id": chat_id, "text": text},
        timeout=15
    )

    response.raise_for_status()


def get_latest_candle():
    url = "https://api.twelvedata.com/time_series"

    params = {
        "symbol": "EUR/USD",
        "interval": "1min",
        "outputsize": 5,
        "timezone": "UTC",
        "apikey": API_KEY
    }

    response = requests.get(url, params=params, timeout=20)
    data = response.json()

    if response.status_code != 200 or "values" not in data:
        raise ValueError(
            data.get("message", "Date indisponibile")
        )

    candle = data["values"][0]

    candle_time = datetime.fromisoformat(
        candle["datetime"]
    ).replace(tzinfo=timezone.utc)

    price = float(candle["close"])

    return price, candle_time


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

    gains = [max(x, 0) for x in changes]
    losses = [max(-x, 0) for x in changes]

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
        raise ValueError(
            data.get("message", "Date indisponibile")
        )

    candles = list(reversed(data["values"]))

    if len(candles) < 30:
        raise ValueError("Nu există suficiente date.")

    candle_time = datetime.fromisoformat(
        candles[-1]["datetime"]
    ).replace(tzinfo=timezone.utc)

    now = datetime.now(timezone.utc)
    age = (now - candle_time).total_seconds()

    if age < -60 or age > 180:
        raise ValueError(
            "Datele sunt prea vechi sau au o oră incorectă."
        )

    closes = [float(c["close"]) for c in candles]

    fast = ema(closes[-50:], 9)
    slow = ema(closes[-50:], 21)
    current_rsi = rsi(closes[-15:])
    price = closes[-1]

    if fast > slow and 50 < current_rsi < 70:
        signal = "CALL"
        emoji = "🟢"
    elif fast < slow and 30 < current_rsi < 50:
        signal = "PUT"
        emoji = "🔴"
    else:
        signal = "WAIT"
        emoji = "🟡"

    local_now = datetime.now(timezone.utc).astimezone(BUCHAREST)
    local_candle = candle_time.astimezone(BUCHAREST)

    message = (
        "EUR/USD – ANALIZĂ DEMO\n\n"
        f"Semnal: {signal} {emoji}\n"
        f"Preț: {price:.5f}\n"
        f"RSI (14): {current_rsi:.2f}\n"
        f"EMA 9: {fast:.5f}\n"
        f"EMA 21: {slow:.5f}\n\n"
        f"Ora România: {local_now:%Y-%m-%d %H:%M:%S}\n"
        f"Ultima lumânare: {local_candle:%Y-%m-%d %H:%M:%S}\n"
        f"Vechimea datelor: {int(age // 60)} minute\n\n"
        "Expirare de test: 1 minut.\n"
        "Semnal experimental, fără garanția rezultatului."
    )

    return signal, price, candle_time, message


def check_result(chat_id, signal, entry_price, entry_time):
    time.sleep(65)

    try:
        result_data = None

        for attempt in range(5):
            price, candle_time = get_latest_candle()

            now = datetime.now(timezone.utc)
            age = (now - candle_time).total_seconds()

            if age < -60 or age > 180:
                time.sleep(10)
                continue

            if candle_time > entry_time:
                result_data = (price, candle_time)
                break

            time.sleep(10)

        if result_data is None:
            send_message(
                chat_id,
                "REZULTAT INDISPONIBIL.\n"
                "Nu am primit o lumânare nouă și validă."
            )
            return

        final_price, final_time = result_data

        if final_price == entry_price:
            result = "EGALITATE ⚪"
            category = "tie"

        elif signal == "CALL" and final_price > entry_price:
            result = "CÂȘTIGĂTOR 🟢"
            category = "win"

        elif signal == "PUT" and final_price < entry_price:
            result = "CÂȘTIGĂTOR 🟢"
            category = "win"

        else:
            result = "PIERZĂTOR 🔴"
            category = "loss"

        with stats_lock:
            stats[category] += 1

        local_time = final_time.astimezone(BUCHAREST)

        send_message(
            chat_id,
            "REZULTAT SEMNAL EUR/USD\n\n"
            f"Semnal: {signal}\n"
            f"Preț intrare: {entry_price:.5f}\n"
            f"Preț după expirare: {final_price:.5f}\n"
            f"Rezultat: {result}\n"
            f"Ora verificării: {local_time:%H:%M:%S}\n\n"
            "Rezultat demo, calculat după prețul EUR/USD."
        )

    except Exception:
        logging.exception("Eroare la verificarea rezultatului")
        send_message(
            chat_id,
            "REZULTAT INDISPONIBIL.\n"
            "Nu am putut verifica datele EUR/USD."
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
            "EUR USD Signals este pornit.\n"
            "Comenzi:\n"
            "/signal - analiză EUR/USD\n"
            "/stats - statistica rezultatelor"
        )

    elif text == "/test":
        send_message(chat_id, "Test reusit! Botul este conectat.")

    elif text == "/stats":
        with stats_lock:
            wins = stats["win"]
            losses = stats["loss"]
            ties = stats["tie"]

        total = wins + losses
        rate = (wins / total * 100) if total else 0

        send_message(
            chat_id,
            "STATISTICĂ DEMO\n\n"
            f"Câștigătoare: {wins}\n"
            f"Pierzătoare: {losses}\n"
            f"Egalități: {ties}\n"
            f"Rată de câștig: {rate:.1f}%\n\n"
            "Statistica se resetează dacă serverul repornește."
        )

    elif text.startswith("/signal"):
        send_message(chat_id, "Verific datele EUR/USD...")

        try:
            signal, price, candle_time, result = analyze()
            send_message(chat_id, result)

            if signal in ("CALL", "PUT"):
                threading.Thread(
                    target=check_result,
                    args=(chat_id, signal, price, candle_time),
                    daemon=True
                ).start()

                send_message(
                    chat_id,
                    "Am înregistrat semnalul. "
                    "Voi verifica rezultatul după expirare."
                )
            else:
                send_message(
                    chat_id,
                    "Semnal WAIT: nu încep verificarea câștigului."
                )

        except Exception:
            logging.exception("Eroare analiză")
            send_message(
                chat_id,
                "Analiza nu a reușit. Verifică Logs în Render."
            )

    return "OK", 200


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 8080))
    )
