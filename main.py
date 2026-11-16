#!/usr/bin/env python3
"""
Premere un SwitchBot Bot via Bluetooth LE da Raspberry Pi (senza Hub, senza cloud).

Uso:
    python3 switchbot_press.py --scan                       # trova i Bot nelle vicinanze
    python3 switchbot_press.py --mac AA:BB:CC:DD:EE:FF      # pressione singola
    python3 switchbot_press.py --mac AA:BB:CC:DD:EE:FF --password segreta
    python3 switchbot_press.py --mac AA:BB:CC:DD:EE:FF --action on|off

Requisiti: pip install bleak
"""

import argparse
import asyncio
import binascii
import logging
import sys

from bleak import BleakClient, BleakScanner
from bleak.exc import BleakError

# UUID GATT del SwitchBot Bot
SERVICE_UUID = "cba20d00-224d-11e6-9fb8-0002a5d5c51b"
WRITE_CHAR_UUID = "cba20002-224d-11e6-9fb8-0002a5d5c51b"
NOTIFY_CHAR_UUID = "cba20003-224d-11e6-9fb8-0002a5d5c51b"

# Comandi (senza password)
COMMANDS = {
    "press": "570100",
    "on": "570101",   # richiede modalità "Switch" nell'app
    "off": "570102",  # richiede modalità "Switch" nell'app
}

log = logging.getLogger("switchbot")


def build_command(action: str, password: str | None) -> bytes:
    """Costruisce il payload; se c'è una password usa il formato 5711<crc32><suffix>."""
    key = COMMANDS[action]
    if password:
        crc = format(binascii.crc32(password.encode("ascii")) & 0xFFFFFFFF, "08x")
        key = "571" + key[3] + crc + key[4:]
    return bytes.fromhex(key)


async def scan(timeout: float = 10.0) -> None:
    """Elenca i dispositivi SwitchBot che pubblicizzano il service UUID."""
    print(f"Scansione BLE per {timeout:.0f}s...")
    found = await BleakScanner.discover(timeout=timeout, return_adv=True)
    bots = [
        (dev, adv)
        for dev, adv in found.values()
        if SERVICE_UUID in [u.lower() for u in adv.service_uuids]
        or "fd3d" in "".join(adv.service_data.keys()).lower()
    ]
    if not bots:
        print("Nessun SwitchBot trovato. Avvicina il Pi al Bot e riprova.")
        return
    for dev, adv in bots:
        print(f"{dev.address}  RSSI={adv.rssi:>4}  nome={dev.name or '-'}")


async def send(mac: str, action: str, password: str | None,
               retries: int = 3, timeout: float = 15.0) -> bool:
    payload = build_command(action, password)

    for attempt in range(1, retries + 1):
        try:
            log.info("Tentativo %d/%d: cerco %s...", attempt, retries, mac)
            device = await BleakScanner.find_device_by_address(mac, timeout=timeout)
            if device is None:
                raise BleakError(f"Dispositivo {mac} non trovato")

            response: asyncio.Future = asyncio.get_running_loop().create_future()

            def on_notify(_sender, data: bytearray) -> None:
                if not response.done():
                    response.set_result(bytes(data))

            async with BleakClient(device, timeout=timeout) as client:
                await client.start_notify(NOTIFY_CHAR_UUID, on_notify)
                log.info("Invio comando '%s' (%s)", action, payload.hex())
                await client.write_gatt_char(WRITE_CHAR_UUID, payload, response=True)

                try:
                    data = await asyncio.wait_for(response, timeout=5.0)
                except asyncio.TimeoutError:
                    log.warning("Nessuna risposta dal Bot (il comando potrebbe comunque essere andato a buon fine)")
                    return True
                finally:
                    try:
                        await client.stop_notify(NOTIFY_CHAR_UUID)
                    except BleakError:
                        pass

            status = data[0] if data else None
            if status == 0x01:
                log.info("OK: comando eseguito")
                return True
            if status == 0x09:
                log.error("Password errata o mancante (il Bot è protetto da password)")
                return False
            log.warning("Risposta inattesa dal Bot: %s", data.hex())
            return False

        except (BleakError, asyncio.TimeoutError, OSError) as exc:
            log.warning("Errore: %s", exc)
            if attempt < retries:
                await asyncio.sleep(2)

    log.error("Comando fallito dopo %d tentativi", retries)
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description="Controlla un SwitchBot Bot via BLE")
    parser.add_argument("--mac", help="Indirizzo BLE del Bot (es. EC:6F:03:86:7C:61)", default="EC:6F:03:86:7C:61")
    parser.add_argument("--action", choices=COMMANDS.keys(), default="press")
    parser.add_argument("--password", help="Password impostata nell'app SwitchBot (se presente)")
    parser.add_argument("--retries", type=int, default=3)
    parser.add_argument("--scan", action="store_true", help="Cerca i Bot nelle vicinanze")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )

    if args.scan:
        asyncio.run(scan())
        return 0
    if not args.mac:
        parser.error("serve --mac (oppure usa --scan per trovarlo)")

    ok = asyncio.run(send(args.mac.upper(), args.action, args.password, args.retries))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())