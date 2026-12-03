# TermoBot

Pagina web (Flask) protetta da password con un pulsante che preme uno SwitchBot Bot via Bluetooth LE.

- Pulsante grande: preme il bot; se la pressione va a buon fine la scritta diventa **acceso**.
- Bottoncino "segna spento": rimette la scritta su **spento** senza toccare il bot.
- Lo stato è salvato in `state.json`, quindi è lo stesso su tutti i dispositivi.

## File

| File | Cosa fa |
|---|---|
| `app.py` | server web + API (`/api/login`, `/api/state`, `/api/press`, `/api/reset`, `/api/logout`) |
| `main.py` | logica Bluetooth dello SwitchBot (usabile anche da riga di comando: `python main.py --scan`) |
| `templates/`, `static/` | interfaccia |
| `.env` | configurazione (copia da `.env.example`) |
| `bin/start.sh` | avvio con gunicorn su `127.0.0.1:8001` |
| `bin/termobot.service` | unit systemd |

## Prova veloce in locale (senza Bluetooth)

```bash
cp .env.example .env    # poi metti TERMOBOT_SECRET_KEY, TERMOBOT_SECURE_COOKIE=0, TERMOBOT_DRY_RUN=1
python app.py           # http://127.0.0.1:8001
```
