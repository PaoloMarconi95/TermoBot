#!/usr/bin/env python3
"""
TermoBot - interfaccia web per premere lo SwitchBot Bot via BLE.

Avvio in sviluppo:   python app.py
Avvio in produzione: bin/start.sh  (gunicorn su 127.0.0.1:8001)

Configurazione nel file .env (vedi .env.example).
"""

import asyncio
import hmac
import json
import logging
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from functools import wraps
from pathlib import Path

from flask import Flask, jsonify, render_template, request, session

from main import send as switchbot_send

BASE_DIR = Path(__file__).resolve().parent


def _load_env_file(path: Path) -> None:
    """Legge le righe KEY=VALUE del file .env senza sovrascrivere variabili già impostate."""
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _require(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"Variabile {name} mancante: impostala nel file .env (vedi .env.example)")
    return value


_load_env_file(BASE_DIR / ".env")

APP_PASSWORD = _require("TERMOBOT_PASSWORD")
SWITCHBOT_MAC = os.environ.get("SWITCHBOT_MAC", "EC:6F:03:86:7C:61").strip().upper()
SWITCHBOT_PASSWORD = os.environ.get("SWITCHBOT_PASSWORD", "").strip() or None
DRY_RUN = os.environ.get("TERMOBOT_DRY_RUN", "0") == "1"
STATE_FILE = Path(os.environ.get("TERMOBOT_STATE_FILE", BASE_DIR / "state.json"))

MAX_FAILED_LOGINS = 5
LOCKOUT_SECONDS = 5 * 60

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("termobot")

app = Flask(__name__, template_folder="templates", static_folder="static")
app.secret_key = _require("TERMOBOT_SECRET_KEY")
app.config.update(
    SESSION_COOKIE_NAME="termobot_session",
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    # Dietro Cloudflare il sito è in https: il cookie viaggia solo su https.
    # Metti TERMOBOT_SECURE_COOKIE=0 per provare in locale su http.
    SESSION_COOKIE_SECURE=os.environ.get("TERMOBOT_SECURE_COOKIE", "1") == "1",
    PERMANENT_SESSION_LIFETIME=timedelta(days=30),
)

_state_lock = threading.Lock()
_ble_lock = threading.Lock()
_failed_lock = threading.Lock()
_failed_logins: dict[str, list[float]] = {}


# ---------------------------------------------------------------- stato

def read_state() -> dict:
    with _state_lock:
        try:
            data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
            return {"acceso": bool(data.get("acceso")), "updated_at": data.get("updated_at")}
        except (OSError, json.JSONDecodeError):
            return {"acceso": False, "updated_at": None}


def write_state(acceso: bool) -> dict:
    state = {"acceso": acceso, "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    with _state_lock:
        tmp = STATE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(state), encoding="utf-8")
        tmp.replace(STATE_FILE)
    return state


# ---------------------------------------------------------------- login / sicurezza

def _client_ip() -> str:
    # Dietro il tunnel Cloudflare remote_addr è sempre 127.0.0.1
    return request.headers.get("CF-Connecting-IP") or request.remote_addr or "?"


def _seconds_locked(ip: str) -> int:
    now = time.time()
    with _failed_lock:
        attempts = [t for t in _failed_logins.get(ip, []) if now - t < LOCKOUT_SECONDS]
        if attempts:
            _failed_logins[ip] = attempts
        else:
            _failed_logins.pop(ip, None)
        if len(attempts) >= MAX_FAILED_LOGINS:
            return int(LOCKOUT_SECONDS - (now - attempts[0])) + 1
    return 0


def _register_failure(ip: str) -> None:
    with _failed_lock:
        _failed_logins.setdefault(ip, []).append(time.time())


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("auth"):
            return jsonify(error="Sessione scaduta, rifai il login"), 401
        return fn(*args, **kwargs)

    return wrapper


@app.before_request
def only_json_posts():
    # Una POST cross-site con application/json richiede un preflight CORS che non concediamo:
    # basta questo (più SameSite=Lax) come protezione CSRF.
    if request.method == "POST" and not request.is_json:
        return jsonify(error="Richiesta non valida"), 400


@app.after_request
def no_cache_api(response):
    if request.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


# ---------------------------------------------------------------- pagine

@app.get("/")
def index():
    if session.get("auth"):
        return render_template("home.html", state=read_state())
    return render_template("login.html")


# ---------------------------------------------------------------- API

@app.post("/api/login")
def api_login():
    ip = _client_ip()
    wait = _seconds_locked(ip)
    if wait:
        return jsonify(error=f"Troppi tentativi. Riprova tra {max(1, round(wait / 60))} min"), 429

    password = (request.get_json(silent=True) or {}).get("password", "")
    if isinstance(password, str) and hmac.compare_digest(password.encode(), APP_PASSWORD.encode()):
        session.clear()
        session.permanent = True
        session["auth"] = True
        log.info("Login OK da %s", ip)
        return jsonify(ok=True)

    _register_failure(ip)
    log.warning("Login fallito da %s", ip)
    return jsonify(error="Password errata"), 401


@app.post("/api/logout")
def api_logout():
    session.clear()
    return jsonify(ok=True)


@app.get("/api/state")
@login_required
def api_state():
    return jsonify(read_state())


@app.post("/api/press")
@login_required
def api_press():
    if not _ble_lock.acquire(blocking=False):
        return jsonify(error="Il bot sta già premendo, aspetta un attimo"), 409
    try:
        if DRY_RUN:
            log.info("DRY RUN: pressione simulata")
            time.sleep(1.2)
            ok = True
        else:
            ok = asyncio.run(
                switchbot_send(SWITCHBOT_MAC, "press", SWITCHBOT_PASSWORD, retries=2, timeout=10.0)
            )
    except Exception:  # noqa: BLE001 - qualsiasi errore BLE va mostrato come "non ha risposto"
        log.exception("Errore durante la pressione")
        ok = False
    finally:
        _ble_lock.release()

    if not ok:
        return jsonify(error="Il bot non ha risposto. Riprova."), 502
    log.info("Pressione eseguita -> acceso")
    return jsonify(write_state(True))


@app.post("/api/reset")
@login_required
def api_reset():
    log.info("Stato impostato manualmente a spento")
    return jsonify(write_state(False))


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.environ.get("TERMOBOT_PORT", "8001")), debug=False)
