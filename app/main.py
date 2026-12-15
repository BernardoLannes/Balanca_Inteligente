from __future__ import annotations

import asyncio
from collections import deque
from contextlib import asynccontextmanager
import csv
from dataclasses import asdict
from datetime import datetime, timezone
import io
import json
import logging
import os
from pathlib import Path
import re
import time
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
import httpx
from pydantic import BaseModel, Field

from app.auth import AuthManager, COOKIE_NAME
from app.database import Database
from app.maestri_db import MaestriDB
from app.protocol import (
    BlueZManufacturerTracker,
    DecodedPacket,
    WeighInDeduplicator,
    decode_chipsea_c0,
)
from app.routers import configure_dbs
from app.routers import biometrics as biometrics_router
from app.routers import chadex as chadex_router
from app.routers import copilot as copilot_router
from app.routers import nutrition as nutrition_router
from app.routers import workouts as workouts_router
from app.sound import ensure_chime_files, play_weigh_in_chime

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("balanca")

DATA_DIR = Path(os.getenv("DATA_DIR", "/data"))
DB_PATH = DATA_DIR / "balanca.db"
BLE_ENABLED = os.getenv("BLE_ENABLED", "true").lower() not in ("0", "false", "no")
STATIC_DIR = Path(__file__).parent / "static"

db = Database(DB_PATH)
maestri_db = MaestriDB(DB_PATH)
configure_dbs(db, maestri_db)
auth = AuthManager(
    data_dir=DATA_DIR,
    session_days=int(os.getenv("AUTH_SESSION_DAYS", "90")),
)


def slugify(text: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "_", text.strip().lower()).strip("_")
    return s or "perfil"


class ScaleService:
    def __init__(self) -> None:
        self.started_at = time.time()
        self.ble_running = False
        self.ble_error: str | None = None
        self.last_packet: dict[str, Any] | None = None
        self.recent_packets: deque[dict[str, Any]] = deque(maxlen=40)
        self.tracker = BlueZManufacturerTracker()
        settings = db.get_settings()
        self.dedup = WeighInDeduplicator(
            cooldown_seconds=float(settings.get("dedup_seconds", "15")),
            min_weight_kg=float(settings.get("min_weight_kg", "2.0")),
            pet_jump_kg=float(settings.get("pet_tare_min_diff_kg", "2.0")),
        )
        self._sse_queues: set[asyncio.Queue[str]] = set()
        self._task: asyncio.Task[None] | None = None
        self._cleanup_task: asyncio.Task[None] | None = None
        self._backup_task: asyncio.Task[None] | None = None
        self._loop: asyncio.AbstractEventLoop | None = None

    def refresh_settings(self) -> None:
        settings = db.get_settings()
        self.dedup.cooldown_seconds = max(3.0, float(settings.get("dedup_seconds", "15")))
        self.dedup.min_weight_kg = max(0.5, float(settings.get("min_weight_kg", "2.0")))
        self.dedup.pet_jump_kg = max(0.5, float(settings.get("pet_tare_min_diff_kg", "2.0")))

    def subscribe(self) -> asyncio.Queue[str]:
        q: asyncio.Queue[str] = asyncio.Queue(maxsize=50)
        self._sse_queues.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue[str]) -> None:
        self._sse_queues.discard(q)

    def broadcast_sse(self, event_name: str, data: dict[str, Any]) -> None:
        msg = f"event: {event_name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
        dead: list[asyncio.Queue[str]] = []
        for q in self._sse_queues:
            try:
                q.put_nowait(msg)
            except asyncio.QueueFull:
                dead.append(q)
        for q in dead:
            self._sse_queues.discard(q)

    async def notify_home_assistant(self, measurement: dict[str, Any]) -> dict[str, Any]:
        settings = db.get_settings()
        webhook_url = settings.get("ha_webhook_url", "").strip()
        ha_base = settings.get("ha_base_url", "").strip().rstrip("/")
        ha_token = settings.get("ha_token", "").strip()
        prefix = settings.get("ha_entity_prefix", "sensor.balanca").strip() or "sensor.balanca"

        results: dict[str, Any] = {"webhook": None, "rest_api": None}

        async with httpx.AsyncClient(timeout=8.0) as client:
            if webhook_url:
                try:
                    resp = await client.post(webhook_url, json=measurement)
                    results["webhook"] = {"ok": resp.is_success, "status": resp.status_code}
                except Exception as exc:
                    logger.warning("Erro ao enviar webhook HA: %s", exc)
                    results["webhook"] = {"ok": False, "error": str(exc)}

            if ha_base and ha_token:
                headers = {
                    "Authorization": f"Bearer {ha_token}",
                    "Content-Type": "application/json",
                }
                attrs = {
                    "unit_of_measurement": "kg",
                    "device_class": "weight",
                    "state_class": "measurement",
                    "friendly_name": "Balança Inteligente - Peso",
                    "measured_at": measurement["measured_at"],
                    "time_period": measurement.get("time_period"),
                    "profile": measurement.get("profile_name") or "Não atribuído",
                    "profile_type": measurement.get("profile_type") or "human",
                    "is_pet_tare": measurement.get("is_pet_tare", False),
                    "gross_weight_kg": measurement.get("gross_weight_kg"),
                    "match_confidence": measurement.get("match_confidence"),
                    "match_reason": measurement.get("match_reason"),
                    "bmi": measurement.get("bmi"),
                    "bmi_category": measurement.get("bmi_category"),
                    "rssi": measurement.get("rssi"),
                    "raw_hex": measurement.get("raw_hex"),
                }
                try:
                    r1 = await client.post(
                        f"{ha_base}/api/states/{prefix}_peso",
                        headers=headers,
                        json={"state": measurement["weight_kg"], "attributes": attrs},
                    )
                    rest_res: dict[str, Any] = {"ok": r1.is_success, "status": r1.status_code}

                    if measurement.get("profile_name"):
                        pslug = slugify(measurement["profile_name"])
                        profile_attrs = dict(attrs)
                        profile_attrs["friendly_name"] = f"Peso ({measurement['profile_name']})"
                        r2 = await client.post(
                            f"{ha_base}/api/states/{prefix}_peso_{pslug}",
                            headers=headers,
                            json={"state": measurement["weight_kg"], "attributes": profile_attrs},
                        )
                        rest_res["profile_entity_status"] = r2.status_code

                    results["rest_api"] = rest_res
                except Exception as exc:
                    logger.warning("Erro ao enviar estado para API REST do HA: %s", exc)
                    results["rest_api"] = {"ok": False, "error": str(exc)}

        return results

    async def handle_decoded_packet(self, packet: DecodedPacket) -> dict[str, Any] | None:
        pkt_dict = asdict(packet)
        self.last_packet = pkt_dict
        self.recent_packets.appendleft(pkt_dict)
        self.broadcast_sse("packet", pkt_dict)

        if self.dedup.should_save(packet):
            saved = db.add_measurement(
                weight_kg=packet.weight_kg,
                measured_at=packet.received_at,
                impedance_raw=packet.impedance_raw,
                impedance_ohm=packet.impedance_ohm,
                is_dummy_impedance=packet.is_dummy_impedance,
                unit=packet.unit,
                flags=packet.flags,
                seq=packet.seq,
                rssi=packet.rssi,
                raw_hex=packet.raw_hex,
            )
            logger.info(
                "Pesagem salva #%s: %.2f kg | perfil=%s | motivo=%s | seq=0x%02X | RSSI=%s",
                saved["id"],
                saved["weight_kg"],
                saved.get("profile_name") or "Sem perfil",
                saved.get("match_reason") or "-",
                packet.seq,
                packet.rssi,
            )
            self.broadcast_sse("saved", saved)
            asyncio.create_task(self.notify_home_assistant(saved))
            settings = db.get_settings()
            if settings.get("sound_enabled", "true").lower() in ("1", "true", "yes"):
                kind = "pet" if saved.get("profile_type") == "pet" else "human"
                vol = int(settings.get("sound_volume_pct", "100"))
                asyncio.create_task(play_weigh_in_chime(kind=kind, volume_pct=vol))
            return saved
        return None

    async def _ble_loop(self) -> None:
        from bleak import BleakScanner
        from bleak.backends.device import BLEDevice
        from bleak.backends.scanner import AdvertisementData

        backoff = 2.0
        while True:
            try:
                self.ble_error = None

                def on_detect(device: BLEDevice, adv: AdvertisementData) -> None:
                    settings = db.get_settings()
                    target_mac = settings.get("scale_mac", "").strip().upper()
                    mac = device.address.upper()
                    if target_mac and mac != target_mac:
                        return
                    if not adv.manufacturer_data:
                        return

                    changed = self.tracker.extract_changed(mac, adv.manufacturer_data)
                    if not changed:
                        return

                    name = adv.local_name or device.name or "Yoda1"
                    rssi = adv.rssi if adv.rssi is not None else -100
                    for cid, payload in changed:
                        decoded = decode_chipsea_c0(mac, name, rssi, cid, payload)
                        if decoded and self._loop:
                            self._loop.create_task(self.handle_decoded_packet(decoded))

                scanner = BleakScanner(detection_callback=on_detect)
                await scanner.start()
                self.ble_running = True
                backoff = 2.0
                logger.info("Scanner BLE ativo escutando balança (%s)", db.get_settings().get("scale_mac"))

                try:
                    while True:
                        await asyncio.sleep(5)
                finally:
                    self.ble_running = False
                    try:
                        await scanner.stop()
                    except Exception:
                        pass
            except asyncio.CancelledError:
                self.ble_running = False
                raise
            except Exception as exc:
                self.ble_running = False
                self.ble_error = str(exc)
                logger.error("Erro no scanner BLE: %s (tentando novamente em %.0fs)", exc, backoff)
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2.0, 30.0)

    async def _cleanup_loop(self) -> None:
        while True:
            try:
                removed = db.purge_expired_unassigned()
                if removed > 0:
                    logger.info("Limpeza automática: %s pesagem(ns) sem perfil expirada(s) removida(s).", removed)
                    self.broadcast_sse("purged", {"removed": removed})
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("Erro na limpeza de pesagens sem perfil: %s", exc)
            await asyncio.sleep(60)

    async def _backup_loop(self) -> None:
        while True:
            try:
                existing = db.list_backups()
                need_backup = True
                if existing:
                    try:
                        last_dt = datetime.fromisoformat(existing[0]["created_at"])
                        age_h = (datetime.now(timezone.utc) - last_dt.astimezone(timezone.utc)).total_seconds() / 3600.0
                        if age_h < 23.0:
                            need_backup = False
                    except Exception:
                        need_backup = True
                if need_backup:
                    info = db.create_backup(prefix="balanca", keep_last=7)
                    logger.info("Backup automático criado: %s (%s bytes)", info["filename"], info["size_bytes"])
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("Erro no backup automático: %s", exc)
            await asyncio.sleep(3600)

    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        try:
            ensure_chime_files()
        except Exception as exc:
            logger.warning("Aviso ao preparar arquivos de som: %s", exc)
        self._cleanup_task = asyncio.create_task(self._cleanup_loop())
        self._backup_task = asyncio.create_task(self._backup_loop())
        if BLE_ENABLED:
            self._task = asyncio.create_task(self._ble_loop())
        else:
            logger.info("BLE_ENABLED=false: scanner BLE desabilitado neste ambiente.")

    async def stop(self) -> None:
        for t in (self._task, self._cleanup_task, self._backup_task):
            if t:
                t.cancel()
                try:
                    await t
                except asyncio.CancelledError:
                    pass


service = ScaleService()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    await service.start()
    try:
        yield
    finally:
        await service.stop()


app = FastAPI(title="Quíron AI", version="2.1.0", lifespan=lifespan)


def _client_ip(request: Request) -> str:
    xff = request.headers.get("x-forwarded-for", "").strip()
    if xff:
        return xff.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _is_https(request: Request) -> bool:
    proto = request.headers.get("x-forwarded-proto", "").lower()
    return proto == "https" or request.url.scheme == "https"


@app.middleware("http")
async def auth_middleware(request: Request, call_next):
    if not auth.enabled or auth.is_public_path(request.url.path):
        return await call_next(request)

    token = request.cookies.get(COOKIE_NAME)
    user = auth.verify_session_token(token)
    if user:
        request.state.user = user
        return await call_next(request)

    if request.url.path.startswith("/api/"):
        return JSONResponse(status_code=401, content={"detail": "Autenticação necessária."})
    return RedirectResponse(url="/login", status_code=302)


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

# Routers dos 5 módulos do Ecossistema Maestri
app.include_router(biometrics_router.router)
app.include_router(nutrition_router.router)
app.include_router(workouts_router.router)
app.include_router(chadex_router.router)
app.include_router(copilot_router.router)


# ---------- Pydantic Schemas ----------


class ProfilePayload(BaseModel):
    name: str = Field(..., min_length=1, max_length=60)
    color: str = Field(default="#38bdf8", max_length=20)
    profile_type: str = Field(default="human", pattern="^(human|pet)$")
    expected_weight_kg: float | None = Field(default=None, gt=0.5, lt=300)
    height_cm: float | None = Field(default=None, gt=40, lt=260)
    birth_year: int | None = Field(default=None, ge=1900, le=2026)
    sex: str | None = Field(default=None, pattern="^(M|F|m|f)?$")
    min_weight_kg: float = Field(default=0.0, ge=0, le=300)
    max_weight_kg: float = Field(default=200.0, ge=0, le=300)
    target_weight_kg: float | None = Field(default=None, gt=0, lt=300)


class MeasurementCreate(BaseModel):
    weight_kg: float = Field(..., gt=0.5, lt=300)
    profile_id: int | None = None
    measured_at: str | None = None
    note: str = Field(default="", max_length=300)


class MeasurementPatch(BaseModel):
    profile_id: int | None = None
    update_profile: bool = False
    note: str | None = Field(default=None, max_length=300)


class SettingsPatch(BaseModel):
    scale_mac: str | None = None
    dedup_seconds: int | None = Field(default=None, ge=3, le=120)
    min_weight_kg: float | None = Field(default=None, ge=0.5, le=50)
    unassigned_ttl_hours: float | None = Field(default=None, ge=0.1, le=72)
    pet_tare_min_diff_kg: float | None = Field(default=None, ge=0.5, le=20)
    pet_tare_max_diff_kg: float | None = Field(default=None, ge=2.0, le=40)
    pet_tare_window_seconds: int | None = Field(default=None, ge=5, le=600)
    norm_tau_days: float | None = Field(default=None, ge=1.0, le=30.0)
    sound_enabled: str | None = Field(default=None, pattern="^(true|false)$")
    sound_volume_pct: int | None = Field(default=None, ge=10, le=100)
    ha_webhook_url: str | None = None
    ha_base_url: str | None = None
    ha_token: str | None = None
    ha_entity_prefix: str | None = None


class SimulatePayload(BaseModel):
    weight_kg: float = Field(..., gt=0.5, lt=250)
    rssi: int = Field(default=-75)


class LoginPayload(BaseModel):
    username: str = Field(..., min_length=1, max_length=80)
    password: str = Field(..., min_length=1, max_length=200)


# ---------- Auth Routes ----------


@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    if not auth.enabled or auth.verify_session_token(request.cookies.get(COOKIE_NAME)):
        return RedirectResponse(url="/", status_code=302)
    return FileResponse(STATIC_DIR / "login.html", headers={"Cache-Control": "no-cache"})


@app.get("/api/auth/status")
async def auth_status(request: Request) -> dict[str, Any]:
    user = auth.verify_session_token(request.cookies.get(COOKIE_NAME)) if auth.enabled else auth.username
    return {
        "auth_enabled": auth.enabled,
        "authenticated": bool(user),
        "username": user,
    }


@app.post("/api/auth/login")
async def auth_login(payload: LoginPayload, request: Request) -> JSONResponse:
    if not auth.enabled:
        return JSONResponse({"ok": True, "username": auth.username})

    ip = _client_ip(request)
    blocked, retry_after = auth.rate_limiter.is_blocked(ip)
    if blocked:
        return JSONResponse(
            status_code=429,
            content={"detail": f"Muitas tentativas. Aguarde {retry_after}s e tente novamente."},
            headers={"Retry-After": str(retry_after)},
        )

    if not auth.check_credentials(payload.username, payload.password):
        auth.rate_limiter.record_failure(ip)
        raise HTTPException(status_code=401, detail="Usuário ou senha inválidos.")

    auth.rate_limiter.reset(ip)
    token = auth.create_session_token(auth.username)
    resp = JSONResponse({"ok": True, "username": auth.username})
    resp.set_cookie(
        key=COOKIE_NAME,
        value=token,
        max_age=auth.session_days * 86400,
        httponly=True,
        samesite="lax",
        secure=_is_https(request),
        path="/",
    )
    return resp


@app.post("/api/auth/logout")
async def auth_logout() -> JSONResponse:
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(key=COOKIE_NAME, path="/")
    return resp


# ---------- Routes ----------


@app.get("/", response_class=HTMLResponse)
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/sw.js")
async def service_worker() -> FileResponse:
    return FileResponse(
        STATIC_DIR / "sw.js",
        media_type="application/javascript",
        headers={"Service-Worker-Allowed": "/", "Cache-Control": "no-cache"},
    )


@app.get("/manifest.webmanifest")
async def web_manifest() -> FileResponse:
    return FileResponse(
        STATIC_DIR / "manifest.json",
        media_type="application/manifest+json",
        headers={"Cache-Control": "no-cache"},
    )


@app.get("/api/status")
async def get_status() -> dict[str, Any]:
    settings = db.get_settings()
    return {
        "auth_enabled": auth.enabled,
        "ble_enabled": BLE_ENABLED,
        "ble_running": service.ble_running,
        "ble_error": service.ble_error,
        "scale_mac": settings.get("scale_mac"),
        "uptime_seconds": int(time.time() - service.started_at),
        "last_packet": service.last_packet,
        "recent_packets": list(service.recent_packets),
        "pet_alerts": db.compute_pet_health_alerts(),
    }


@app.get("/api/stream")
async def stream_events() -> StreamingResponse:
    queue = service.subscribe()

    async def event_gen():
        try:
            init_payload = {
                "ble_running": service.ble_running,
                "last_packet": service.last_packet,
            }
            yield f"event: init\ndata: {json.dumps(init_payload, ensure_ascii=False)}\n\n"
            while True:
                try:
                    msg = await asyncio.wait_for(queue.get(), timeout=20.0)
                    yield msg
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            service.unsubscribe(queue)

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ---------- Profiles ----------


@app.get("/api/profiles")
async def list_profiles() -> list[dict[str, Any]]:
    return db.list_profiles()


@app.post("/api/profiles", status_code=201)
async def create_profile(payload: ProfilePayload) -> dict[str, Any]:
    if payload.min_weight_kg > payload.max_weight_kg:
        raise HTTPException(status_code=400, detail="Peso mínimo não pode ser maior que o máximo.")
    return db.create_profile(payload.model_dump())


@app.put("/api/profiles/{profile_id}")
async def update_profile(profile_id: int, payload: ProfilePayload) -> dict[str, Any]:
    if payload.min_weight_kg > payload.max_weight_kg:
        raise HTTPException(status_code=400, detail="Peso mínimo não pode ser maior que o máximo.")
    updated = db.update_profile(profile_id, payload.model_dump())
    if not updated:
        raise HTTPException(status_code=404, detail="Perfil não encontrado.")
    return updated


@app.delete("/api/profiles/{profile_id}")
async def delete_profile(profile_id: int) -> dict[str, Any]:
    if not db.delete_profile(profile_id):
        raise HTTPException(status_code=404, detail="Perfil não encontrado.")
    return {"deleted": True}


# ---------- Measurements & Analytics ----------


@app.get("/api/analytics")
async def get_analytics(
    profile_id: int | None = Query(default=None),
    unassigned_only: bool = Query(default=False),
    assigned_only: bool = Query(default=False),
    period: str | None = Query(default=None, pattern="^(all|morning|afternoon|evening)?$"),
    days: int | None = Query(default=None, ge=1, le=3650),
    limit: int = Query(default=500, ge=1, le=5000),
) -> dict[str, Any]:
    return db.list_measurements_with_analytics(
        profile_id=profile_id,
        unassigned_only=unassigned_only,
        assigned_only=assigned_only,
        period=None if period in (None, "", "all") else period,
        days=days,
        limit=limit,
    )


@app.get("/api/measurements")
async def list_measurements(
    profile_id: int | None = Query(default=None),
    unassigned_only: bool = Query(default=False),
    assigned_only: bool = Query(default=False),
    period: str | None = Query(default=None, pattern="^(all|morning|afternoon|evening)?$"),
    days: int | None = Query(default=None, ge=1, le=3650),
    limit: int = Query(default=200, ge=1, le=5000),
) -> list[dict[str, Any]]:
    return db.list_measurements(
        profile_id=profile_id,
        unassigned_only=unassigned_only,
        assigned_only=assigned_only,
        period=None if period in (None, "", "all") else period,
        days=days,
        limit=limit,
    )


@app.get("/api/latest")
async def get_latest(profile_id: int | None = Query(default=None)) -> dict[str, Any]:
    items = db.list_measurements(profile_id=profile_id, limit=1)
    if not items:
        return {"measurement": None}
    return {"measurement": items[0]}


@app.post("/api/measurements", status_code=201)
async def create_measurement(payload: MeasurementCreate) -> dict[str, Any]:
    saved = db.add_measurement(
        weight_kg=payload.weight_kg,
        measured_at=payload.measured_at,
        profile_id=payload.profile_id,
        auto_match_profile=(payload.profile_id is None),
        note=payload.note,
        raw_hex="manual",
    )
    service.broadcast_sse("saved", saved)
    asyncio.create_task(service.notify_home_assistant(saved))
    return saved


@app.patch("/api/measurements/{measurement_id}")
async def patch_measurement(measurement_id: int, payload: MeasurementPatch) -> dict[str, Any]:
    updated = db.update_measurement(
        measurement_id,
        profile_id=payload.profile_id,
        update_profile=payload.update_profile,
        note=payload.note,
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Pesagem não encontrada.")
    return updated


@app.post("/api/measurements/{measurement_id}/undo-tare")
async def undo_tare(measurement_id: int) -> dict[str, Any]:
    updated = db.undo_tare(measurement_id)
    if not updated:
        raise HTTPException(status_code=404, detail="Pesagem não é uma tara ou não foi encontrada.")
    return updated


@app.delete("/api/measurements/{measurement_id}")
async def delete_measurement(measurement_id: int) -> dict[str, Any]:
    if not db.delete_measurement(measurement_id):
        raise HTTPException(status_code=404, detail="Pesagem não encontrada.")
    return {"deleted": True}


@app.post("/api/simulate")
async def simulate_packet(payload: SimulatePayload) -> dict[str, Any]:
    """Simula um pacote BLE estabilizado da Yoda1 para testar auto-ID e modo tara pet."""
    settings = db.get_settings()
    weight_raw = int(round(payload.weight_kg * 100))
    seq = int(time.time() * 10) & 0xFF
    company_id = (seq << 8) | 0xC0
    raw_payload = (
        weight_raw.to_bytes(2, "big")
        + (5000).to_bytes(2, "big")
        + b"\x00\x00\x25\x00\x00\x00\x00\x00\x00"
    )
    decoded = decode_chipsea_c0(
        mac=settings.get("scale_mac") or "AA:BB:CC:DD:EE:FF",
        name="Yoda1 (simulado)",
        rssi=payload.rssi,
        company_id=company_id,
        payload=raw_payload,
    )
    assert decoded is not None
    service.dedup._last_saved_ts = 0.0
    saved = await service.handle_decoded_packet(decoded)
    return {"packet": asdict(decoded), "saved": saved}


@app.get("/api/measurements/export.csv")
async def export_csv(
    profile_id: int | None = Query(default=None),
    assigned_only: bool = Query(default=False),
    period: str | None = Query(default=None, pattern="^(all|morning|afternoon|evening)?$"),
) -> StreamingResponse:
    rows = db.list_measurements(
        profile_id=profile_id,
        assigned_only=assigned_only,
        period=None if period in (None, "", "all") else period,
        limit=5000,
    )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "id",
            "measured_at",
            "time_period",
            "profile_name",
            "profile_type",
            "weight_kg",
            "trend_kg",
            "period_normalized_kg",
            "gross_weight_kg",
            "tare_base_weight_kg",
            "match_confidence",
            "match_reason",
            "bmi",
            "bmi_category",
            "pet_bcs",
            "pet_bcs_category",
            "pet_ideal_pct",
            "rssi",
            "raw_hex",
            "note",
        ]
    )
    for r in rows:
        writer.writerow(
            [
                r["id"],
                r["measured_at"],
                r["time_period"],
                r["profile_name"] or "",
                r["profile_type"],
                r["weight_kg"],
                r.get("trend_kg", ""),
                r.get("period_normalized_kg", ""),
                r.get("gross_weight_kg") if r.get("gross_weight_kg") is not None else "",
                r.get("tare_base_weight_kg") if r.get("tare_base_weight_kg") is not None else "",
                r.get("match_confidence") if r.get("match_confidence") is not None else "",
                r.get("match_reason", ""),
                r["bmi"] if r["bmi"] is not None else "",
                r["bmi_category"] or "",
                r.get("pet_bcs") if r.get("pet_bcs") is not None else "",
                r.get("pet_bcs_category") or "",
                r.get("pet_ideal_pct") if r.get("pet_ideal_pct") is not None else "",
                r["rssi"] if r["rssi"] is not None else "",
                r["raw_hex"],
                r["note"],
            ]
        )
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="balanca_historico.csv"'},
    )


@app.get("/api/measurements/export.json")
async def export_json(
    profile_id: int | None = Query(default=None),
    assigned_only: bool = Query(default=False),
    period: str | None = Query(default=None, pattern="^(all|morning|afternoon|evening)?$"),
) -> JSONResponse:
    data = db.list_measurements_with_analytics(
        profile_id=profile_id,
        assigned_only=assigned_only,
        period=None if period in (None, "", "all") else period,
        limit=5000,
    )
    return JSONResponse(
        content={"exported_at": datetime.now(timezone.utc).astimezone().isoformat(), **data}
    )


# ---------- Settings ----------


@app.get("/api/settings")
async def get_settings() -> dict[str, Any]:
    s = db.get_settings()
    return {
        **s,
        "ha_token_configured": bool(s.get("ha_token")),
        "ha_token": "",
    }


@app.put("/api/settings")
async def put_settings(payload: SettingsPatch) -> dict[str, Any]:
    updates = payload.model_dump(exclude_none=True)
    if "ha_token" in updates:
        if updates["ha_token"] == "__CLEAR__":
            updates["ha_token"] = ""
        elif updates["ha_token"].strip() == "":
            updates.pop("ha_token")
    if "scale_mac" in updates:
        updates["scale_mac"] = updates["scale_mac"].strip().upper()
    db.update_settings(updates)
    service.refresh_settings()
    if "unassigned_ttl_hours" in updates:
        db.purge_expired_unassigned()
    return await get_settings()


@app.post("/api/settings/test-ha")
async def test_home_assistant() -> dict[str, Any]:
    items = db.list_measurements(limit=1)
    sample = items[0] if items else {
        "id": 0,
        "measured_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "weight_kg": 75.0,
        "profile_name": "Teste",
        "bmi": 23.5,
        "bmi_category": "Peso normal",
        "rssi": -80,
        "raw_hex": "test",
    }
    return await service.notify_home_assistant(sample)


@app.post("/api/settings/test-sound")
async def test_sound(kind: str = Query(default="human", pattern="^(human|pet)$")) -> dict[str, Any]:
    settings = db.get_settings()
    vol = int(settings.get("sound_volume_pct", "100"))
    return await play_weigh_in_chime(kind=kind, volume_pct=vol)


# ---------- Backups ----------


@app.get("/api/backups")
async def list_backups() -> list[dict[str, Any]]:
    return db.list_backups()


@app.post("/api/backups", status_code=201)
async def create_backup() -> dict[str, Any]:
    return db.create_backup(prefix="balanca", keep_last=7)


@app.get("/api/backups/{filename}")
async def download_backup(filename: str) -> FileResponse:
    try:
        path = db.get_backup_path(filename)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(path, filename=filename, media_type="application/octet-stream")


@app.post("/api/backups/{filename}/restore")
async def restore_backup(filename: str) -> dict[str, Any]:
    try:
        res = db.restore_backup(filename)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    service.refresh_settings()
    maestri_db._init_schema()
    return res


@app.delete("/api/backups/{filename}")
async def delete_backup(filename: str) -> dict[str, Any]:
    try:
        db.delete_backup(filename)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"deleted": True}
