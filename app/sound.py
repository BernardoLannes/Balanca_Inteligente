from __future__ import annotations

import asyncio
import logging
import math
import os
from pathlib import Path
import re
import struct
import subprocess
import wave

logger = logging.getLogger("balanca.sound")

SOUND_DIR = Path(os.getenv("SOUND_DIR", "/tmp/balanca_sounds"))
SAMPLE_RATE = 44100


def _synthesize_chime_wav(path: Path, notes: list[tuple[float, float, float]]) -> None:
    """
    Gera um arquivo WAV estéreo suave (estilo sino/marimba harmônico).
    `notes`: lista de (start_sec, freq_hz, decay_rate).
    """
    duration = max(start + 0.72 for start, _, _ in notes)
    total_samples = int(duration * SAMPLE_RATE)
    buf = [0.0] * total_samples

    attack_sec = 0.008
    for start_sec, freq, decay in notes:
        start_idx = int(start_sec * SAMPLE_RATE)
        note_len = int(0.70 * SAMPLE_RATE)
        for i in range(note_len):
            idx = start_idx + i
            if idx >= total_samples:
                break
            t = i / SAMPLE_RATE
            env = min(1.0, t / attack_sec) * math.exp(-decay * t)
            # Fundamental + 2º e 3º harmônicos suaves (timbre quente e audível em falante de notebook)
            val = (
                0.70 * math.sin(2.0 * math.pi * freq * t)
                + 0.22 * math.sin(2.0 * math.pi * (freq * 2.0) * t) * math.exp(-2.0 * t)
                + 0.08 * math.sin(2.0 * math.pi * (freq * 3.0) * t) * math.exp(-4.0 * t)
            )
            buf[idx] += env * val * 0.62

    # Normalização suave (tanh soft-clipping) para volume alto, claro e sem distorção
    peak = max((abs(x) for x in buf), default=1.0)
    scale = 0.92 / max(peak, 0.5)

    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path.parent, 0o755)
    except OSError:
        pass
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        frames = bytearray()
        for sample in buf:
            y = math.tanh(sample * scale * 1.15) * 0.96
            s16 = max(-32767, min(32767, int(y * 32767)))
            frames += struct.pack("<hh", s16, s16)
        wf.writeframes(bytes(frames))
    try:
        os.chmod(path, 0o644)
    except OSError:
        pass


def ensure_chime_files() -> dict[str, Path]:
    human_wav = SOUND_DIR / "chime_human.wav"
    pet_wav = SOUND_DIR / "chime_pet.wav"

    if not human_wav.exists():
        # Acorde ascendente suave C5 -> E5 -> G5 (calmo, agradável e nítido)
        _synthesize_chime_wav(
            human_wav,
            [
                (0.00, 523.25, 5.2),   # C5
                (0.13, 659.25, 4.8),   # E5
                (0.26, 783.99, 3.8),   # G5
            ],
        )

    if not pet_wav.exists():
        # Acorde alegre E5 -> G#5 -> B5 -> E6 para pesagem de pet
        _synthesize_chime_wav(
            pet_wav,
            [
                (0.00, 659.25, 6.0),   # E5
                (0.11, 830.61, 5.5),   # G#5
                (0.22, 987.77, 5.0),   # B5
                (0.33, 1318.51, 3.8),  # E6
            ],
        )

    return {"human": human_wav, "pet": pet_wav}


async def _run_cmd(*args: str, env: dict[str, str]) -> tuple[int, str, str]:
    kwargs: dict[str, object] = {}
    if os.name == "posix" and os.geteuid() == 0:
        pulse_uid = int(os.getenv("PULSE_UID", "1000"))
        pulse_gid = int(os.getenv("PULSE_GID", "1000"))
        if pulse_uid > 0:
            kwargs["user"] = pulse_uid
            kwargs["group"] = pulse_gid

    res = await asyncio.to_thread(
        subprocess.run,
        list(args),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
        timeout=10,
        **kwargs,
    )
    return (
        res.returncode,
        res.stdout.decode("utf-8", "ignore"),
        res.stderr.decode("utf-8", "ignore"),
    )


_play_lock = asyncio.Lock()


async def play_weigh_in_chime(kind: str = "human", volume_pct: int = 100) -> dict[str, object]:
    """
    Reproduz o chime agradável no servidor CasaOS via PulseAudio (paplay/pactl).
    Eleva o volume do sink para `volume_pct` (padrão 100%) durante o toque e
    restaura o volume/mute anterior imediatamente depois.
    """
    files = ensure_chime_files()
    wav_path = files["pet"] if kind == "pet" else files["human"]
    vol_clamped = max(10, min(100, int(volume_pct)))

    env = dict(os.environ)
    if Path("/run/pulse/native").exists() and not env.get("PULSE_SERVER"):
        env["PULSE_SERVER"] = "unix:/run/pulse/native"
    if Path("/etc/pulse-cookie").exists() and not env.get("PULSE_COOKIE"):
        env["PULSE_COOKIE"] = "/etc/pulse-cookie"

    async with _play_lock:
        prev_vol: str | None = None
        prev_mute: str | None = None

        try:
            rc_v, out_v, _ = await _run_cmd("pactl", "get-sink-volume", "@DEFAULT_SINK@", env=env)
            if rc_v == 0:
                m = re.search(r"(\d+)%", out_v)
                if m:
                    prev_vol = f"{m.group(1)}%"

            rc_m, out_m, _ = await _run_cmd("pactl", "get-sink-mute", "@DEFAULT_SINK@", env=env)
            if rc_m == 0:
                prev_mute = "1" if "yes" in out_m.lower() else "0"

            await _run_cmd("pactl", "set-sink-mute", "@DEFAULT_SINK@", "0", env=env)
            await _run_cmd("pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{vol_clamped}%", env=env)

            rc_p, _out_p, err_p = await _run_cmd("paplay", "--volume=65536", str(wav_path), env=env)
            if rc_p == 0:
                return {"ok": True, "backend": "pulseaudio", "kind": kind, "volume_pct": vol_clamped}

            logger.warning("paplay falhou (rc=%s): %s", rc_p, err_p.strip())
            return {"ok": False, "backend": "pulseaudio", "error": err_p.strip() or f"rc={rc_p}"}
        except FileNotFoundError as exc:
            logger.warning("Utilitário de áudio não encontrado: %s", exc)
            return {"ok": False, "error": str(exc)}
        except Exception as exc:
            logger.warning("Erro ao tocar som: %s", exc)
            return {"ok": False, "error": str(exc)}
        finally:
            try:
                if prev_vol:
                    await _run_cmd("pactl", "set-sink-volume", "@DEFAULT_SINK@", prev_vol, env=env)
                if prev_mute is not None:
                    await _run_cmd("pactl", "set-sink-mute", "@DEFAULT_SINK@", prev_mute, env=env)
            except Exception:
                pass
