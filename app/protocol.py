from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import time


OKOK_HEADER_BYTE = 0xC0
DUMMY_IMPEDANCE_VALUES = {0, 5000}


@dataclass(frozen=True)
class DecodedPacket:
    mac: str
    name: str
    rssi: int
    seq: int
    weight_raw: int
    weight_kg: float
    impedance_raw: int
    impedance_ohm: float | None
    is_dummy_impedance: bool
    flags: int
    stabilized: bool
    unit: str
    raw_hex: str
    received_at: str


def decode_chipsea_c0(
    mac: str,
    name: str,
    rssi: int,
    company_id: int,
    payload: bytes,
) -> DecodedPacket | None:
    """
    Decodifica pacote Manufacturer Specific Data da balança Chipsea/OKOK (Yoda1).

    Estrutura confirmada (15 bytes = 2B company_id LE + 13B payload):
      company_id LE: [0xC0] [SEQ]
      payload[0:2] : peso uint16 big-endian (dividido por 100 -> kg)
      payload[2:4] : impedância uint16 big-endian (0x1388 = 5000 -> valor fixo/fake)
      payload[4:6] : reservado (00 00)
      payload[6]   : flags (0x24 instável/vazia, 0x25 estabilizada)
                     bit 0 (0x01): estabilizado
                     bit 2 (0x04): unidade kg (resolução 0.01 kg)
      payload[7:13]: reservado / MAC em outras variantes
    """
    if (company_id & 0xFF) != OKOK_HEADER_BYTE:
        return None
    if len(payload) < 7:
        return None

    seq = (company_id >> 8) & 0xFF
    weight_raw = int.from_bytes(payload[0:2], byteorder="big", signed=False)
    impedance_raw = int.from_bytes(payload[2:4], byteorder="big", signed=False)
    flags = payload[6]

    stabilized = bool(flags & 0x01)
    if flags & 0x04:
        unit = "kg"
        weight_kg = round(weight_raw / 100.0, 2)
    else:
        unit = "lb"
        weight_kg = round((weight_raw / 100.0) * 0.45359237, 2)

    is_dummy = impedance_raw in DUMMY_IMPEDANCE_VALUES
    impedance_ohm = None if is_dummy else round(impedance_raw / 10.0, 1)

    full_bytes = company_id.to_bytes(2, "little") + payload
    now = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")

    return DecodedPacket(
        mac=mac.upper(),
        name=name or "Yoda1",
        rssi=rssi,
        seq=seq,
        weight_raw=weight_raw,
        weight_kg=weight_kg,
        impedance_raw=impedance_raw,
        impedance_ohm=impedance_ohm,
        is_dummy_impedance=is_dummy,
        flags=flags,
        stabilized=stabilized,
        unit=unit,
        raw_hex=full_bytes.hex(" "),
        received_at=now,
    )


class BlueZManufacturerTracker:
    """
    No Linux/BlueZ, o dicionário `manufacturer_data` acumula chaves antigas
    quando o 2º byte do Company ID muda a cada ciclo (`0x01C0`, `0x02C0`, ...).
    """

    def __init__(self) -> None:
        self._previous_by_mac: dict[str, dict[int, bytes]] = {}

    def extract_changed(
        self,
        mac: str,
        manufacturer_data: dict[int, bytes],
    ) -> list[tuple[int, bytes]]:
        mac_u = mac.upper()
        prev = self._previous_by_mac.get(mac_u)
        changed: list[tuple[int, bytes]] = []

        if prev is None:
            c0_items = [
                (cid, bytes(val))
                for cid, val in manufacturer_data.items()
                if (cid & 0xFF) == OKOK_HEADER_BYTE
            ]
            self._previous_by_mac[mac_u] = {cid: bytes(val) for cid, val in manufacturer_data.items()}
            if len(c0_items) == 1:
                return c0_items
            return []

        for cid, val in manufacturer_data.items():
            if (cid & 0xFF) != OKOK_HEADER_BYTE:
                continue
            val_b = bytes(val)
            if cid not in prev or prev[cid] != val_b:
                changed.append((cid, val_b))

        self._previous_by_mac[mac_u] = {cid: bytes(val) for cid, val in manufacturer_data.items()}
        return changed

    def reset(self, mac: str | None = None) -> None:
        if mac is None:
            self._previous_by_mac.clear()
        else:
            self._previous_by_mac.pop(mac.upper(), None)


class WeighInDeduplicator:
    """
    Agrupa repetições da mesma pesagem estabilizada dentro da janela de cooldown,
    mas libera imediatamente quando há um salto real de peso (ex.: subir de novo
    segurando um pet com diferença >= 2 kg para modo tara!).
    """

    def __init__(
        self,
        cooldown_seconds: float = 15.0,
        min_weight_kg: float = 2.0,
        pet_jump_kg: float = 2.0,
    ) -> None:
        self.cooldown_seconds = cooldown_seconds
        self.min_weight_kg = min_weight_kg
        self.pet_jump_kg = pet_jump_kg
        self._last_saved_ts: float = 0.0
        self._last_saved_weight: float | None = None
        self._last_saved_seq: int | None = None
        self._saw_zero_since_last: bool = True

    def should_save(self, packet: DecodedPacket) -> bool:
        if packet.weight_kg < self.min_weight_kg:
            self._saw_zero_since_last = True
            return False

        if not packet.stabilized:
            return False

        now = time.monotonic()
        elapsed = now - self._last_saved_ts

        # Mesmo número de sequência imediatamente repetido -> ignora
        if self._last_saved_seq == packet.seq and elapsed < self.cooldown_seconds:
            return False

        weight_jump = (
            abs(packet.weight_kg - self._last_saved_weight)
            if self._last_saved_weight is not None
            else 999.0
        )

        # Salto grande de peso (ex.: pegou um pet no colo e subiu de novo!):
        # libera imediatamente após 2s mesmo se BlueZ não capturou o pacote 0.00 kg intermediário
        if weight_jump >= self.pet_jump_kg and elapsed >= 2.0:
            self._last_saved_ts = now
            self._last_saved_weight = packet.weight_kg
            self._last_saved_seq = packet.seq
            self._saw_zero_since_last = False
            return True

        # Dentro da janela de cooldown com peso praticamente igual -> ignora repetição
        if (
            self._last_saved_weight is not None
            and elapsed < self.cooldown_seconds
            and weight_jump <= 0.40
        ):
            return False

        # Se não voltou a zero e ainda está dentro da janela curta, evita ruído de estabilização
        if not self._saw_zero_since_last and elapsed < min(self.cooldown_seconds, 8.0):
            return False

        self._last_saved_ts = now
        self._last_saved_weight = packet.weight_kg
        self._last_saved_seq = packet.seq
        self._saw_zero_since_last = False
        return True
