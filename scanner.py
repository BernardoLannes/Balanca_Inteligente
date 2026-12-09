#!/usr/bin/env python3
"""
BLE Sniffer / Inspector para engenharia reversa de balanças OKOK / Chipsea.

Uso:
  1) Descoberta geral (suba na balança durante o scan):
     python3 scanner.py

  2) Filtrar por MAC específico (depois de achar a balança):
     python3 scanner.py --mac AA:BB:CC:DD:EE:FF

  3) Inspecionar serviços GATT (caso a balança também aceite conexão):
     python3 scanner.py --inspect-gatt AA:BB:CC:DD:EE:FF
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from bleak import BleakClient, BleakScanner
from bleak.backends.device import BLEDevice
from bleak.backends.scanner import AdvertisementData


KNOWN_SCALE_HINTS = ("okok", "yoda", "chipsea", "scale", "adv", "bf", "qn", "cs")


def fmt_manufacturer_data(mfg_data: dict[int, bytes]) -> dict[str, str]:
    """Formata {company_id: bytes} como {'0xXXXX': 'aa bb cc ...'}."""
    return {
        f"0x{company_id:04X}": payload.hex(" ")
        for company_id, payload in sorted(mfg_data.items())
    }


def fmt_service_data(svc_data: dict[str, bytes]) -> dict[str, str]:
    return {uuid: payload.hex(" ") for uuid, payload in sorted(svc_data.items())}


def looks_like_scale(name: str | None, mfg_data: dict[int, bytes], uuids: list[str]) -> bool:
    if name:
        low = name.lower()
        if any(hint in low for hint in KNOWN_SCALE_HINTS):
            return True
    # Muitas balanças OKOK/Chipsea anunciam UUID 0xFFF0 ou Company IDs específicos (0x10C0, 0x06C0, etc.)
    for uuid in uuids:
        if "fff0" in uuid.lower() or "181d" in uuid.lower() or "181b" in uuid.lower():
            return True
    return False


async def scan_ble(
    target_mac: str | None,
    duration: int,
    output_file: Path,
    only_changes: bool,
    min_rssi: int,
) -> None:
    normalized_target = target_mac.upper() if target_mac else None
    last_payload_by_mac: dict[str, str] = {}
    packet_count = 0

    print("=" * 72)
    print("Iniciando scanner BLE...")
    if normalized_target:
        print(f"Filtro MAC : {normalized_target}")
    else:
        print("Filtro MAC : NENHUM (mostrando todos os dispositivos)")
    print(f"Duração    : {'contínuo (Ctrl+C para parar)' if duration <= 0 else f'{duration}s'}")
    print(f"RSSI mínimo: {min_rssi} dBm")
    print(f"Log salvo  : {output_file}")
    print("Dica       : Suba na balança agora e aguarde o peso estabilizar.")
    print("=" * 72)

    output_file.parent.mkdir(parents=True, exist_ok=True)
    log_fp = output_file.open("a", encoding="utf-8")

    def detection_callback(device: BLEDevice, adv: AdvertisementData) -> None:
        nonlocal packet_count

        mac = device.address.upper()
        if normalized_target and mac != normalized_target:
            return

        rssi = adv.rssi if adv.rssi is not None else -999
        if not normalized_target and rssi < min_rssi:
            return

        mfg_formatted = fmt_manufacturer_data(adv.manufacturer_data)
        svc_formatted = fmt_service_data(adv.service_data)
        uuids = sorted(adv.service_uuids or [])
        name = adv.local_name or device.name or ""

        signature = json.dumps(
            {"name": name, "mfg": mfg_formatted, "svc": svc_formatted, "uuids": uuids},
            sort_keys=True,
        )

        if only_changes and last_payload_by_mac.get(mac) == signature:
            return

        changed = mac in last_payload_by_mac
        last_payload_by_mac[mac] = signature
        packet_count += 1

        now = datetime.now(timezone.utc).astimezone().isoformat(timespec="milliseconds")
        record = {
            "ts": now,
            "mac": mac,
            "name": name,
            "rssi": rssi,
            "manufacturer_data": mfg_formatted,
            "service_data": svc_formatted,
            "service_uuids": uuids,
            "tx_power": adv.tx_power,
        }
        log_fp.write(json.dumps(record, ensure_ascii=False) + "\n")
        log_fp.flush()

        hint_tag = " [POSSIVEL BALANCA]" if looks_like_scale(name, adv.manufacturer_data, uuids) else ""
        change_tag = " [MUDOU!]" if changed else ""
        print(f"\n[{now}] MAC={mac} RSSI={rssi}dBm Nome='{name}'{hint_tag}{change_tag}")
        if mfg_formatted:
            for cid, hex_bytes in mfg_formatted.items():
                byte_len = len(hex_bytes.split()) if hex_bytes else 0
                print(f"  Manufacturer {cid} ({byte_len}B): {hex_bytes}")
        if svc_formatted:
            for uuid, hex_bytes in svc_formatted.items():
                print(f"  ServiceData  {uuid}: {hex_bytes}")
        if uuids:
            print(f"  ServiceUUIDs : {', '.join(uuids)}")

    scanner = BleakScanner(detection_callback=detection_callback)
    await scanner.start()
    try:
        if duration > 0:
            await asyncio.sleep(duration)
        else:
            while True:
                await asyncio.sleep(1)
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass
    finally:
        await scanner.stop()
        log_fp.close()
        print(f"\nScan finalizado. {packet_count} pacotes gravados em {output_file}.")


async def inspect_gatt(mac: str, listen_seconds: int) -> None:
    print(f"Conectando via GATT em {mac} (suba na balança para acordá-la)...")
    async with BleakClient(mac, timeout=20.0) as client:
        print(f"Conectado: {client.is_connected}")
        notify_chars = []

        for service in client.services:
            print(f"\n[Service] {service.uuid} ({service.description})")
            for char in service.characteristics:
                props = ",".join(char.properties)
                print(f"  [Char] {char.uuid} | handle={char.handle} | props=[{props}]")
                if "read" in char.properties:
                    try:
                        val = await client.read_gatt_char(char.uuid)
                        print(f"         read => {val.hex(' ')} | ascii={val!r}")
                    except Exception as exc:
                        print(f"         read erro: {exc}")
                if "notify" in char.properties or "indicate" in char.properties:
                    notify_chars.append(char.uuid)

        if notify_chars and listen_seconds > 0:
            print(f"\nAssinando notificações por {listen_seconds}s em {len(notify_chars)} característica(s)...")

            def make_cb(char_uuid: str):
                def _cb(_sender, data: bytearray):
                    ts = datetime.now().strftime("%H:%M:%S.%f")[:-3]
                    print(f"[{ts}] NOTIFY {char_uuid} ({len(data)}B): {bytes(data).hex(' ')}")
                return _cb

            for uuid in notify_chars:
                try:
                    await client.start_notify(uuid, make_cb(uuid))
                except Exception as exc:
                    print(f"  Falha ao assinar {uuid}: {exc}")

            await asyncio.sleep(listen_seconds)

            for uuid in notify_chars:
                try:
                    await client.stop_notify(uuid)
                except Exception:
                    pass


def main() -> None:
    parser = argparse.ArgumentParser(description="BLE Sniffer para balança OKOK / Chipsea")
    parser.add_argument("--mac", help="Filtra apenas o endereço MAC especificado (ex: AA:BB:CC:DD:EE:FF)")
    parser.add_argument("--duration", type=int, default=0, help="Duração em segundos (0 = contínuo até Ctrl+C)")
    parser.add_argument("--output", default="captura_ble.jsonl", help="Arquivo de log JSONL")
    parser.add_argument("--all-packets", action="store_true", help="Mostra todos os pacotes, mesmo repetidos")
    parser.add_argument("--min-rssi", type=int, default=-90, help="RSSI mínimo em dBm quando sem filtro MAC (padrão: -90)")
    parser.add_argument("--inspect-gatt", metavar="MAC", help="Conecta no MAC via GATT, lista serviços e escuta notificações")
    parser.add_argument("--gatt-seconds", type=int, default=20, help="Tempo escutando notificações GATT (padrão: 20s)")

    args = parser.parse_args()

    try:
        if args.inspect_gatt:
            asyncio.run(inspect_gatt(args.inspect_gatt, args.gatt_seconds))
        else:
            asyncio.run(
                scan_ble(
                    target_mac=args.mac,
                    duration=args.duration,
                    output_file=Path(args.output),
                    only_changes=not args.all_packets,
                    min_rssi=args.min_rssi,
                )
            )
    except KeyboardInterrupt:
        sys.exit(0)


if __name__ == "__main__":
    main()
