from __future__ import annotations

from datetime import datetime, timedelta, timezone
import math
import os
from pathlib import Path
import sqlite3
from typing import Any


DEFAULT_SETTINGS = {
    "scale_mac": os.getenv("SCALE_MAC", ""),
    "dedup_seconds": "15",
    "min_weight_kg": "2.0",
    "unassigned_ttl_hours": "3",
    "pet_tare_min_diff_kg": "2.0",
    "pet_tare_max_diff_kg": "15.0",
    "pet_tare_window_seconds": "180",
    "norm_tau_days": "4.0",
    "sound_enabled": "true",
    "sound_volume_pct": "100",
    "ha_webhook_url": "",
    "ha_base_url": "http://127.0.0.1:8123",
    "ha_token": "",
    "ha_entity_prefix": "sensor.balanca",
}

TIME_PERIOD_LABELS = {
    "morning": "Manhã",
    "afternoon": "Tarde",
    "evening": "Noite",
}


def classify_time_period(iso_ts: str) -> str:
    """
    Classifica o período do dia no fuso local do timestamp:
      - morning  : 05:00 – 11:59
      - afternoon: 12:00 – 17:59
      - evening  : 18:00 – 04:59
    """
    try:
        dt = datetime.fromisoformat(iso_ts)
        hour = dt.hour
    except Exception:
        hour = datetime.now().hour

    if 5 <= hour < 12:
        return "morning"
    if 12 <= hour < 18:
        return "afternoon"
    return "evening"


def compute_pet_bcs(weight_kg: float, ideal_weight_kg: float | None) -> dict[str, Any]:
    """
    Equivalente veterinário ao IMC para pets: Escore de Condição Corporal (ECC / BCS 1–9,
    referência WSAVA/AAHA) baseado no desvio percentual em relação ao peso ideal do pet.
    """
    if ideal_weight_kg is None or float(ideal_weight_kg) <= 0:
        return {
            "pet_bcs": None,
            "pet_bcs_category": None,
            "pet_ideal_pct": None,
        }

    ideal = float(ideal_weight_kg)
    pct = round(((weight_kg - ideal) / ideal) * 100.0, 1)

    if pct < -20.0:
        bcs, cat = 2, "Muito abaixo do ideal"
    elif pct < -10.0:
        bcs, cat = 3, "Abaixo do ideal"
    elif pct <= 10.0:
        bcs, cat = 5, "Peso ideal"
    elif pct <= 20.0:
        bcs, cat = 6, "Levemente acima"
    elif pct <= 30.0:
        bcs, cat = 7, "Sobrepeso"
    elif pct <= 40.0:
        bcs, cat = 8, "Obesidade"
    else:
        bcs, cat = 9, "Obesidade severa"

    return {
        "pet_bcs": bcs,
        "pet_bcs_category": cat,
        "pet_ideal_pct": pct,
    }


def compute_metrics(weight_kg: float, profile: dict[str, Any] | None) -> dict[str, Any]:
    """
    Calcula métricas transparentes a partir do peso e perfil.
    Para humanos: IMC (OMS) + estimativa Deurenberg.
    Para pets: ECC / BCS (1–9) baseado no peso ideal veterinário (`target_weight_kg`).
    """
    empty = {
        "bmi": None,
        "bmi_category": None,
        "estimated_body_fat_pct": None,
        "target_weight_kg": None,
        "target_diff_kg": None,
        "ideal_weight_min_kg": None,
        "ideal_weight_max_kg": None,
        "pet_bcs": None,
        "pet_bcs_category": None,
        "pet_ideal_pct": None,
    }
    if not profile:
        return empty

    target_w = float(profile["target_weight_kg"]) if profile.get("target_weight_kg") is not None else None
    # Dinâmico: negativo (-) se precisa perder peso para atingir a meta; positivo (+) se precisa ganhar
    target_diff = round(target_w - weight_kg, 2) if target_w is not None else None

    if profile.get("profile_type") == "pet":
        pet_stats = compute_pet_bcs(weight_kg, target_w)
        ideal_min = round(target_w * 0.90, 2) if target_w else None
        ideal_max = round(target_w * 1.10, 2) if target_w else None
        return {
            **empty,
            "target_weight_kg": target_w,
            "target_diff_kg": target_diff,
            "ideal_weight_min_kg": ideal_min,
            "ideal_weight_max_kg": ideal_max,
            **pet_stats,
        }

    if not profile.get("height_cm"):
        return {**empty, "target_weight_kg": target_w, "target_diff_kg": target_diff}

    height_m = float(profile["height_cm"]) / 100.0
    if height_m <= 0:
        return {**empty, "target_weight_kg": target_w, "target_diff_kg": target_diff}

    bmi = round(weight_kg / (height_m * height_m), 1)
    ideal_min = round(18.5 * height_m * height_m, 1)
    ideal_max = round(24.9 * height_m * height_m, 1)
    if bmi < 18.5:
        cat = "Abaixo do peso"
    elif bmi < 25.0:
        cat = "Peso normal"
    elif bmi < 30.0:
        cat = "Sobrepeso"
    elif bmi < 35.0:
        cat = "Obesidade grau I"
    elif bmi < 40.0:
        cat = "Obesidade grau II"
    else:
        cat = "Obesidade grau III"

    est_bf: float | None = None
    birth_year = profile.get("birth_year")
    sex = (profile.get("sex") or "").upper()
    if birth_year and sex in ("M", "F"):
        age = max(5, datetime.now().year - int(birth_year))
        sex_num = 1 if sex == "M" else 0
        bf = (1.20 * bmi) + (0.23 * age) - (10.8 * sex_num) - 5.4
        est_bf = round(max(3.0, min(65.0, bf)), 1)

    return {
        **empty,
        "bmi": bmi,
        "bmi_category": cat,
        "estimated_body_fat_pct": est_bf,
        "target_weight_kg": target_w,
        "target_diff_kg": target_diff,
        "ideal_weight_min_kg": ideal_min,
        "ideal_weight_max_kg": ideal_max,
    }


def _gaussian_pdf(x: float, mu: float, sigma: float) -> float:
    sigma = max(sigma, 0.3)
    z = (x - mu) / sigma
    return math.exp(-0.5 * z * z) / (sigma * math.sqrt(2.0 * math.pi))


def compute_normalization_analytics(
    measurements_desc: list[dict[str, Any]],
    tau_days: float = 4.0,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """
    Calcula normalização do peso por perfil:
      1) `trend_kg`: Média Móvel Exponencial ponderada pelo tempo (EWMA, estilo Libra/Hacker's Diet),
         suavizando oscilações diárias de retenção/alimentação.
      2) `period_normalized_kg`: Normalização por período do dia (ajusta Noite/Tarde para a base
         Manhã subtraindo o offset médio do próprio usuário).
    """
    if not measurements_desc:
        return [], {
            "latest_trend_kg": None,
            "weekly_rate_kg": None,
            "goal_eta_date": None,
            "goal_eta_days": None,
            "target_weight_kg": None,
            "ideal_band": None,
            "period_offsets": {"morning": 0.0, "afternoon": None, "evening": None},
            "period_counts": {"morning": 0, "afternoon": 0, "evening": 0},
            "period_comparison": {
                "morning_avg": None,
                "afternoon_avg": None,
                "evening_avg": None,
                "evening_minus_morning": None,
                "daily_points": [],
            },
        }

    # Processa em ordem cronológica por grupo de perfil
    chrono = list(reversed(measurements_desc))
    tau = max(1.0, float(tau_days))

    by_group: dict[Any, list[dict[str, Any]]] = {}
    for m in chrono:
        by_group.setdefault(m.get("profile_id"), []).append(m)

    period_residuals: dict[str, list[float]] = {"morning": [], "afternoon": [], "evening": []}
    period_counts = {"morning": 0, "afternoon": 0, "evening": 0}

    for _gid, items in by_group.items():
        prev_trend: float | None = None
        prev_dt: datetime | None = None

        for m in items:
            w = float(m["weight_kg"])
            try:
                cur_dt = datetime.fromisoformat(m["measured_at"])
            except Exception:
                cur_dt = datetime.now(timezone.utc)

            if prev_trend is None or prev_dt is None:
                trend = w
            else:
                dt_days = max(0.0, (cur_dt - prev_dt).total_seconds() / 86400.0)
                if dt_days < 0.01:
                    alpha = 0.15
                else:
                    alpha = 1.0 - math.exp(-dt_days / tau)
                    alpha = max(0.08, min(0.55, alpha))
                trend = prev_trend + alpha * (w - prev_trend)

            m["trend_kg"] = round(trend, 2)
            prev_trend = trend
            prev_dt = cur_dt

            p = m.get("time_period") or classify_time_period(m["measured_at"])
            if p in period_counts:
                period_counts[p] += 1
                period_residuals[p].append(w - trend)

    # Calcula offsets de período relativos à Manhã (ou à média geral se ainda não houver manhã)
    def _mean(vals: list[float]) -> float | None:
        return (sum(vals) / len(vals)) if vals else None

    m_res = _mean(period_residuals["morning"])
    a_res = _mean(period_residuals["afternoon"])
    e_res = _mean(period_residuals["evening"])

    baseline = m_res if m_res is not None else 0.0
    period_offsets: dict[str, float | None] = {
        "morning": 0.0 if m_res is not None else None,
        "afternoon": round(a_res - baseline, 2) if (a_res is not None and m_res is not None) else None,
        "evening": round(e_res - baseline, 2) if (e_res is not None and m_res is not None) else None,
    }

    # Aplica normalização de horário em cada medição
    for m in chrono:
        p = m.get("time_period") or classify_time_period(m["measured_at"])
        off = period_offsets.get(p)
        if off is not None:
            m["period_normalized_kg"] = round(float(m["weight_kg"]) - off, 2)
        else:
            m["period_normalized_kg"] = m["trend_kg"]

    # Calcula tendência atual e taxa semanal para a série principal
    latest = chrono[-1]
    latest_trend = latest.get("trend_kg")
    weekly_rate: float | None = None

    same_profile = [m for m in chrono if m.get("profile_id") == latest.get("profile_id")]
    if len(same_profile) >= 2:
        try:
            t_end = datetime.fromisoformat(same_profile[-1]["measured_at"])
            # Procura ponto entre 3 e 21 dias atrás (ou o mais antigo disponível)
            ref = same_profile[0]
            for candidate in reversed(same_profile[:-1]):
                t_c = datetime.fromisoformat(candidate["measured_at"])
                age_days = (t_end - t_c).total_seconds() / 86400.0
                if age_days >= 3.0:
                    ref = candidate
                    break
            t_start = datetime.fromisoformat(ref["measured_at"])
            span_days = (t_end - t_start).total_seconds() / 86400.0
            if span_days >= 1.0:
                delta = float(same_profile[-1]["trend_kg"]) - float(ref["trend_kg"])
                weekly_rate = round((delta / span_days) * 7.0, 2)
        except Exception:
            weekly_rate = None

    # Calcula comparativo diário Manhã vs Noite
    morning_vals: list[float] = []
    afternoon_vals: list[float] = []
    evening_vals: list[float] = []
    daily_map: dict[str, dict[str, list[float]]] = {}

    for m in chrono:
        p = m.get("time_period") or classify_time_period(m["measured_at"])
        w = float(m["weight_kg"])
        if p == "morning":
            morning_vals.append(w)
        elif p == "afternoon":
            afternoon_vals.append(w)
        else:
            evening_vals.append(w)

        day_key = m["measured_at"][:10]
        if p in ("morning", "evening"):
            bucket = daily_map.setdefault(day_key, {"morning": [], "evening": []})
            bucket[p].append(w)

    daily_points = []
    for day_key in sorted(daily_map.keys())[-30:]:
        b = daily_map[day_key]
        m_avg = round(sum(b["morning"]) / len(b["morning"]), 2) if b["morning"] else None
        e_avg = round(sum(b["evening"]) / len(b["evening"]), 2) if b["evening"] else None
        diff = round(e_avg - m_avg, 2) if (m_avg is not None and e_avg is not None) else None
        daily_points.append({"date": day_key, "morning_kg": m_avg, "evening_kg": e_avg, "diff_kg": diff})

    m_all_avg = round(sum(morning_vals) / len(morning_vals), 2) if morning_vals else None
    a_all_avg = round(sum(afternoon_vals) / len(afternoon_vals), 2) if afternoon_vals else None
    e_all_avg = round(sum(evening_vals) / len(evening_vals), 2) if evening_vals else None
    paired_diffs = [pt["diff_kg"] for pt in daily_points if pt["diff_kg"] is not None]
    if paired_diffs:
        ev_minus_morn = round(sum(paired_diffs) / len(paired_diffs), 2)
    elif m_all_avg is not None and e_all_avg is not None:
        ev_minus_morn = round(e_all_avg - m_all_avg, 2)
    else:
        ev_minus_morn = period_offsets.get("evening")

    # Previsão de meta (ETA) e faixa ideal se todas as medições forem do mesmo perfil
    distinct_profiles = {m.get("profile_id") for m in chrono if m.get("profile_id") is not None}
    goal_eta_date: str | None = None
    goal_eta_days: int | None = None
    target_w = latest.get("target_weight_kg") if len(distinct_profiles) == 1 else None
    ideal_band = None
    if len(distinct_profiles) == 1 and latest.get("ideal_weight_min_kg") is not None and latest.get("ideal_weight_max_kg") is not None:
        ideal_band = {
            "min_kg": latest["ideal_weight_min_kg"],
            "max_kg": latest["ideal_weight_max_kg"],
            "label": "ECC ideal 5/9" if latest.get("profile_type") == "pet" else "IMC ideal (18.5–24.9)",
        }

    if target_w is not None and latest_trend is not None and weekly_rate is not None:
        rem = float(target_w) - float(latest_trend)
        if abs(rem) >= 0.15 and abs(weekly_rate) >= 0.05 and (rem * weekly_rate > 0):
            days_needed = int(round((rem / weekly_rate) * 7.0))
            if 1 <= days_needed <= 1095:
                goal_eta_days = days_needed
                eta_dt = datetime.now(timezone.utc).astimezone() + timedelta(days=days_needed)
                goal_eta_date = eta_dt.strftime("%Y-%m-%d")

    return list(reversed(chrono)), {
        "latest_trend_kg": latest_trend,
        "weekly_rate_kg": weekly_rate,
        "goal_eta_date": goal_eta_date,
        "goal_eta_days": goal_eta_days,
        "target_weight_kg": target_w,
        "ideal_band": ideal_band,
        "period_offsets": period_offsets,
        "period_counts": period_counts,
        "period_comparison": {
            "morning_avg": m_all_avg,
            "afternoon_avg": a_all_avg,
            "evening_avg": e_all_avg,
            "evening_minus_morning": ev_minus_morn,
            "daily_points": daily_points,
        },
    }


class Database:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def _ensure_column(self, conn: sqlite3.Connection, table: str, col_name: str, col_def: str) -> None:
        cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        if col_name not in cols:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_def}")

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS profiles (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    color TEXT NOT NULL DEFAULT '#38bdf8',
                    profile_type TEXT NOT NULL DEFAULT 'human',
                    expected_weight_kg REAL,
                    height_cm REAL,
                    birth_year INTEGER,
                    sex TEXT,
                    min_weight_kg REAL NOT NULL DEFAULT 0,
                    max_weight_kg REAL NOT NULL DEFAULT 200,
                    target_weight_kg REAL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS measurements (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    profile_id INTEGER REFERENCES profiles(id) ON DELETE SET NULL,
                    measured_at TEXT NOT NULL,
                    time_period TEXT NOT NULL DEFAULT 'evening',
                    weight_kg REAL NOT NULL,
                    gross_weight_kg REAL,
                    tare_base_weight_kg REAL,
                    tare_parent_id INTEGER REFERENCES measurements(id) ON DELETE SET NULL,
                    match_confidence REAL,
                    match_reason TEXT NOT NULL DEFAULT '',
                    impedance_raw INTEGER NOT NULL DEFAULT 0,
                    impedance_ohm REAL,
                    is_dummy_impedance INTEGER NOT NULL DEFAULT 1,
                    unit TEXT NOT NULL DEFAULT 'kg',
                    flags INTEGER NOT NULL DEFAULT 0,
                    seq INTEGER NOT NULL DEFAULT 0,
                    rssi INTEGER,
                    raw_hex TEXT NOT NULL DEFAULT '',
                    note TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_measurements_measured_at
                    ON measurements(measured_at DESC);
                CREATE INDEX IF NOT EXISTS idx_measurements_profile_id
                    ON measurements(profile_id, measured_at DESC);

                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )

            # Migrações idempotentes para bancos já existentes
            self._ensure_column(conn, "profiles", "profile_type", "TEXT NOT NULL DEFAULT 'human'")
            self._ensure_column(conn, "profiles", "expected_weight_kg", "REAL")

            self._ensure_column(conn, "measurements", "time_period", "TEXT NOT NULL DEFAULT 'evening'")
            self._ensure_column(conn, "measurements", "gross_weight_kg", "REAL")
            self._ensure_column(conn, "measurements", "tare_base_weight_kg", "REAL")
            self._ensure_column(conn, "measurements", "tare_parent_id", "INTEGER")
            self._ensure_column(conn, "measurements", "match_confidence", "REAL")
            self._ensure_column(conn, "measurements", "match_reason", "TEXT NOT NULL DEFAULT ''")

            # Backfill de time_period em registros antigos se necessário
            rows = conn.execute("SELECT id, measured_at, time_period FROM measurements").fetchall()
            for r in rows:
                expected_period = classify_time_period(r["measured_at"])
                if r["time_period"] != expected_period:
                    conn.execute(
                        "UPDATE measurements SET time_period = ? WHERE id = ?",
                        (expected_period, r["id"]),
                    )

            for k, v in DEFAULT_SETTINGS.items():
                conn.execute(
                    "INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)",
                    (k, v),
                )

    # ---------- Settings ----------

    def get_settings(self) -> dict[str, str]:
        with self._connect() as conn:
            rows = conn.execute("SELECT key, value FROM settings").fetchall()
        merged = dict(DEFAULT_SETTINGS)
        for r in rows:
            merged[r["key"]] = r["value"]
        return merged

    def update_settings(self, updates: dict[str, Any]) -> dict[str, str]:
        with self._connect() as conn:
            for k, v in updates.items():
                if k in DEFAULT_SETTINGS and v is not None:
                    conn.execute(
                        "INSERT INTO settings(key, value) VALUES (?, ?) "
                        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                        (k, str(v).strip()),
                    )
        return self.get_settings()

    # ---------- Adaptive Gaussian Model per Profile ----------

    def _profile_distribution(self, conn: sqlite3.Connection, profile: dict[str, Any]) -> dict[str, float | int]:
        """
        Estima (mu, sigma) adaptativos a partir das últimas 25 pesagens do perfil,
        com decaimento exponencial para acompanhar naturalmente ganho/perda de peso.
        """
        rows = conn.execute(
            """
            SELECT weight_kg FROM measurements
            WHERE profile_id = ?
            ORDER BY measured_at DESC, id DESC
            LIMIT 25
            """,
            (profile["id"],),
        ).fetchall()
        weights = [float(r["weight_kg"]) for r in rows]
        is_pet = profile.get("profile_type") == "pet"

        if weights:
            # Média exponencialmente ponderada (recentes pesam mais)
            decay = 0.85
            num = 0.0
            den = 0.0
            for idx, w in enumerate(weights):
                wt = decay ** idx
                num += wt * w
                den += wt
            mu = num / den

            if len(weights) >= 3:
                var = sum((w - mu) ** 2 for w in weights) / len(weights)
                raw_std = math.sqrt(var)
                if is_pet:
                    sigma = max(0.6, min(2.0, raw_std * 1.5))
                else:
                    sigma = max(1.8, min(4.5, raw_std * 1.6))
            else:
                sigma = 1.0 if is_pet else 2.5
        else:
            if profile.get("expected_weight_kg") is not None:
                mu = float(profile["expected_weight_kg"])
            else:
                mu = (float(profile["min_weight_kg"]) + float(profile["max_weight_kg"])) / 2.0
            span = max(0.5, float(profile["max_weight_kg"]) - float(profile["min_weight_kg"]))
            if is_pet:
                sigma = max(0.8, min(2.5, span / 3.5))
            else:
                sigma = max(2.5, min(6.0, span / 4.0))

        return {"mu": round(mu, 2), "sigma": round(sigma, 2), "samples": len(weights)}

    # ---------- Profiles ----------

    def list_profiles(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT p.*,
                       (SELECT COUNT(*) FROM measurements m WHERE m.profile_id = p.id) AS measurement_count,
                       (SELECT m.weight_kg FROM measurements m WHERE m.profile_id = p.id ORDER BY m.measured_at DESC LIMIT 1) AS last_weight_kg,
                       (SELECT m.measured_at FROM measurements m WHERE m.profile_id = p.id ORDER BY m.measured_at DESC LIMIT 1) AS last_measured_at
                FROM profiles p
                ORDER BY CASE WHEN p.profile_type = 'pet' THEN 1 ELSE 0 END, p.id ASC
                """
            ).fetchall()
            result = []
            for r in rows:
                d = dict(r)
                d["model"] = self._profile_distribution(conn, d)
                if d["last_weight_kg"] is not None:
                    d["metrics"] = compute_metrics(d["last_weight_kg"], d)
                else:
                    d["metrics"] = compute_metrics(0.0, None)
                result.append(d)
        return result

    def get_profile(self, profile_id: int) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM profiles WHERE id = ?", (profile_id,)).fetchone()
            if not row:
                return None
            d = dict(row)
            d["model"] = self._profile_distribution(conn, d)
        return d

    def create_profile(self, data: dict[str, Any]) -> dict[str, Any]:
        now = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
        ptype = "pet" if data.get("profile_type") == "pet" else "human"
        expected_w = data.get("expected_weight_kg")
        min_w = float(data.get("min_weight_kg", 2.0 if ptype == "pet" else 40.0))
        max_w = float(data.get("max_weight_kg", 12.0 if ptype == "pet" else 130.0))
        if expected_w is None and min_w < max_w:
            expected_w = round((min_w + max_w) / 2.0, 2)

        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO profiles (
                    name, color, profile_type, expected_weight_kg,
                    height_cm, birth_year, sex,
                    min_weight_kg, max_weight_kg, target_weight_kg, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    data["name"].strip(),
                    data.get("color") or ("#f472b6" if ptype == "pet" else "#38bdf8"),
                    ptype,
                    expected_w,
                    None if ptype == "pet" else data.get("height_cm"),
                    data.get("birth_year"),
                    None if ptype == "pet" else ((data.get("sex") or "").upper() or None),
                    min_w,
                    max_w,
                    data.get("target_weight_kg"),
                    now,
                ),
            )
            pid = int(cur.lastrowid)
        return self.get_profile(pid)  # type: ignore[return-value]

    def update_profile(self, profile_id: int, data: dict[str, Any]) -> dict[str, Any] | None:
        existing = self.get_profile(profile_id)
        if not existing:
            return None
        ptype = "pet" if data.get("profile_type", existing["profile_type"]) == "pet" else "human"
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE profiles
                SET name = ?, color = ?, profile_type = ?, expected_weight_kg = ?,
                    height_cm = ?, birth_year = ?, sex = ?,
                    min_weight_kg = ?, max_weight_kg = ?, target_weight_kg = ?
                WHERE id = ?
                """,
                (
                    data.get("name", existing["name"]).strip(),
                    data.get("color", existing["color"]),
                    ptype,
                    data.get("expected_weight_kg", existing["expected_weight_kg"]),
                    None if ptype == "pet" else data.get("height_cm", existing["height_cm"]),
                    data.get("birth_year", existing["birth_year"]),
                    None if ptype == "pet" else (
                        ((data.get("sex") or "").upper() or None) if "sex" in data else existing["sex"]
                    ),
                    float(data.get("min_weight_kg", existing["min_weight_kg"])),
                    float(data.get("max_weight_kg", existing["max_weight_kg"])),
                    data.get("target_weight_kg", existing["target_weight_kg"]),
                    profile_id,
                ),
            )
        return self.get_profile(profile_id)

    def delete_profile(self, profile_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM profiles WHERE id = ?", (profile_id,))
        return cur.rowcount > 0

    # ---------- Probabilistic Auto-ID + Pet Tare Engine ----------

    def classify_weigh_in(self, raw_weight_kg: float, measured_at: str) -> dict[str, Any]:
        """
        Decide automaticamente:
          1) Se é pesagem de Pet por TARA (usuário se pesou e logo em seguida subiu
             com o pet no colo -> diferença >= 2 kg vira o peso líquido do pet!).
          2) Se é pesagem direta de Pet (pet subiu sozinho na balança).
          3) Qual perfil humano tem maior probabilidade Bayesiana/Gaussiana adaptativa.
        """
        settings = self.get_settings()
        tare_min = float(settings.get("pet_tare_min_diff_kg", "2.0"))
        tare_max = float(settings.get("pet_tare_max_diff_kg", "15.0"))
        tare_window = float(settings.get("pet_tare_window_seconds", "180"))

        profiles = self.list_profiles()
        humans = [p for p in profiles if p.get("profile_type") != "pet"]
        pets = [p for p in profiles if p.get("profile_type") == "pet"]

        try:
            cur_dt = datetime.fromisoformat(measured_at)
        except Exception:
            cur_dt = datetime.now(timezone.utc).astimezone()

        # 1) Verifica modo TARA para Pet (diferença de peso segurando o pet no colo)
        if pets:
            with self._connect() as conn:
                recent_rows = conn.execute(
                    """
                    SELECT m.*, p.name AS profile_name, p.profile_type
                    FROM measurements m
                    LEFT JOIN profiles p ON p.id = m.profile_id
                    WHERE m.tare_parent_id IS NULL
                      AND (p.profile_type IS NULL OR p.profile_type = 'human')
                    ORDER BY m.measured_at DESC, m.id DESC
                    LIMIT 3
                    """
                ).fetchall()

                for prev in recent_rows:
                    try:
                        prev_dt = datetime.fromisoformat(prev["measured_at"])
                    except Exception:
                        continue
                    age_sec = (cur_dt - prev_dt).total_seconds()
                    if age_sec < 0 or age_sec > tare_window:
                        continue

                    # Evita reusar a mesma pesagem-base para duas taras duplicadas
                    already_used = conn.execute(
                        "SELECT 1 FROM measurements WHERE tare_parent_id = ? LIMIT 1",
                        (prev["id"],),
                    ).fetchone()
                    if already_used:
                        continue

                    base_w = float(prev["weight_kg"])
                    diff_kg = round(raw_weight_kg - base_w, 2)
                    if diff_kg < tare_min or diff_kg > tare_max:
                        continue

                    # Desambiguação: checa se raw_weight_kg bate exatamente em OUTRO perfil humano
                    other_human_strong_match = False
                    for h in humans:
                        if h["id"] == prev["profile_id"]:
                            continue
                        mu_h = float(h["model"]["mu"])
                        sd_h = float(h["model"]["sigma"])
                        if abs(raw_weight_kg - mu_h) / max(sd_h, 0.5) <= 1.6:
                            other_human_strong_match = True
                            break
                    if other_human_strong_match:
                        continue

                    # Escolhe o pet mais provável para `diff_kg`
                    best_pet = pets[0]
                    best_pet_prob = 0.95
                    if len(pets) > 1:
                        scores = []
                        for pet in pets:
                            mu_p = float(pet["model"]["mu"])
                            sd_p = float(pet["model"]["sigma"])
                            s = _gaussian_pdf(diff_kg, mu_p, sd_p)
                            if float(pet["min_weight_kg"]) <= diff_kg <= float(pet["max_weight_kg"]):
                                s *= 1.2
                            scores.append((s, pet))
                        total_s = sum(s for s, _ in scores) or 1e-12
                        scores.sort(key=lambda x: x[0], reverse=True)
                        best_pet = scores[0][1]
                        best_pet_prob = min(0.99, scores[0][0] / total_s)

                    holder = prev["profile_name"] or f"base {base_w:.2f}kg"
                    return {
                        "profile_id": int(best_pet["id"]),
                        "net_weight_kg": diff_kg,
                        "gross_weight_kg": round(raw_weight_kg, 2),
                        "tare_base_weight_kg": round(base_w, 2),
                        "tare_parent_id": int(prev["id"]),
                        "confidence": round(best_pet_prob, 3),
                        "reason": f"Tara c/ {holder} ({raw_weight_kg:.2f} − {base_w:.2f} = {diff_kg:.2f} kg)",
                    }

        # 2) Verifica se um pet subiu sozinho na balança (peso leve bem distante de humanos)
        if pets:
            human_min_z = min(
                (abs(raw_weight_kg - float(h["model"]["mu"])) / max(float(h["model"]["sigma"]), 0.5) for h in humans),
                default=99.0,
            )
            if human_min_z > 4.0:
                best_pet = None
                best_z = 99.0
                for pet in pets:
                    mu_p = float(pet["model"]["mu"])
                    sd_p = float(pet["model"]["sigma"])
                    z_p = abs(raw_weight_kg - mu_p) / max(sd_p, 0.5)
                    if (z_p <= 2.8 or float(pet["min_weight_kg"]) <= raw_weight_kg <= float(pet["max_weight_kg"])) and z_p < best_z:
                        best_z = z_p
                        best_pet = pet
                if best_pet:
                    return {
                        "profile_id": int(best_pet["id"]),
                        "net_weight_kg": round(raw_weight_kg, 2),
                        "gross_weight_kg": None,
                        "tare_base_weight_kg": None,
                        "tare_parent_id": None,
                        "confidence": round(max(0.6, min(0.98, 1.0 - best_z * 0.1)), 3),
                        "reason": f"Pet direto (μ={best_pet['model']['mu']:.1f}kg)",
                    }

        # 3) Classificação probabilística adaptativa (Bayes + Gaussiana) para perfis humanos
        if not humans:
            return {
                "profile_id": None,
                "net_weight_kg": round(raw_weight_kg, 2),
                "gross_weight_kg": None,
                "tare_base_weight_kg": None,
                "tare_parent_id": None,
                "confidence": None,
                "reason": "Nenhum perfil cadastrado",
            }

        # Verossimilhança de "desconhecido" (z = 3.6 em sigma=3.0) para rejeitar outliers
        unknown_likelihood = _gaussian_pdf(3.6 * 3.0, 0.0, 3.0)
        scored: list[tuple[float, float, dict[str, Any]]] = []

        for h in humans:
            mu = float(h["model"]["mu"])
            sigma = float(h["model"]["sigma"])
            z = abs(raw_weight_kg - mu) / max(sigma, 0.5)
            likelihood = _gaussian_pdf(raw_weight_kg, mu, sigma)
            # Bônus suave se estiver dentro da faixa configurada (não bloqueia drift natural!)
            if float(h["min_weight_kg"]) <= raw_weight_kg <= float(h["max_weight_kg"]):
                likelihood *= 1.15
            scored.append((likelihood, z, h))

        denom = unknown_likelihood + sum(item[0] for item in scored)
        scored.sort(key=lambda x: x[0], reverse=True)
        best_l, best_z, best_h = scored[0]
        posterior = best_l / denom if denom > 0 else 0.0

        # Só atribui se probabilidade >= 45% e não for um outlier absurdo (z <= 3.8)
        in_soft_range = float(best_h["min_weight_kg"]) <= raw_weight_kg <= float(best_h["max_weight_kg"])
        if posterior >= 0.45 and (best_z <= 3.8 or in_soft_range):
            pct = int(round(posterior * 100))
            return {
                "profile_id": int(best_h["id"]),
                "net_weight_kg": round(raw_weight_kg, 2),
                "gross_weight_kg": None,
                "tare_base_weight_kg": None,
                "tare_parent_id": None,
                "confidence": round(posterior, 3),
                "reason": f"Prob. {pct}% (μ={best_h['model']['mu']:.1f}kg, σ={best_h['model']['sigma']:.1f}kg)",
            }

        return {
            "profile_id": None,
            "net_weight_kg": round(raw_weight_kg, 2),
            "gross_weight_kg": None,
            "tare_base_weight_kg": None,
            "tare_parent_id": None,
            "confidence": round(posterior, 3),
            "reason": f"Fora da distribuição (melhor: {best_h['name']} {int(round(posterior * 100))}%)",
        }

    # ---------- Measurements ----------

    def add_measurement(
        self,
        *,
        weight_kg: float,
        measured_at: str | None = None,
        profile_id: int | None = None,
        auto_match_profile: bool = True,
        impedance_raw: int = 0,
        impedance_ohm: float | None = None,
        is_dummy_impedance: bool = True,
        unit: str = "kg",
        flags: int = 0x25,
        seq: int = 0,
        rssi: int | None = None,
        raw_hex: str = "",
        note: str = "",
    ) -> dict[str, Any]:
        now = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
        ts = measured_at or now
        period = classify_time_period(ts)

        resolved_profile_id = profile_id
        final_weight = round(float(weight_kg), 2)
        gross_weight: float | None = None
        tare_base: float | None = None
        tare_parent_id: int | None = None
        confidence: float | None = None
        reason = "Manual" if profile_id is not None else ""

        if resolved_profile_id is None and auto_match_profile:
            decision = self.classify_weigh_in(final_weight, ts)
            resolved_profile_id = decision["profile_id"]
            final_weight = decision["net_weight_kg"]
            gross_weight = decision["gross_weight_kg"]
            tare_base = decision["tare_base_weight_kg"]
            tare_parent_id = decision["tare_parent_id"]
            confidence = decision["confidence"]
            reason = decision["reason"]

        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO measurements (
                    profile_id, measured_at, time_period, weight_kg,
                    gross_weight_kg, tare_base_weight_kg, tare_parent_id,
                    match_confidence, match_reason,
                    impedance_raw, impedance_ohm, is_dummy_impedance,
                    unit, flags, seq, rssi, raw_hex, note, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    resolved_profile_id,
                    ts,
                    period,
                    final_weight,
                    gross_weight,
                    tare_base,
                    tare_parent_id,
                    confidence,
                    reason,
                    int(impedance_raw),
                    impedance_ohm,
                    1 if is_dummy_impedance else 0,
                    unit,
                    int(flags),
                    int(seq),
                    rssi,
                    raw_hex,
                    note.strip(),
                    now,
                ),
            )
            mid = int(cur.lastrowid)
        return self.get_measurement(mid)  # type: ignore[return-value]

    def get_measurement(self, measurement_id: int) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT m.*, p.name AS profile_name, p.color AS profile_color,
                       p.profile_type, p.height_cm, p.birth_year, p.sex, p.target_weight_kg
                FROM measurements m
                LEFT JOIN profiles p ON p.id = m.profile_id
                WHERE m.id = ?
                """,
                (measurement_id,),
            ).fetchone()
        if not row:
            return None
        ttl_hours = float(self.get_settings().get("unassigned_ttl_hours", "3"))
        return self._enrich_measurement_row(dict(row), ttl_hours=ttl_hours)

    def purge_expired_unassigned(self, ttl_hours: float | None = None) -> int:
        """
        Apaga automaticamente pesagens que ficaram sem perfil por mais de `ttl_hours`
        (padrão: 3 horas).
        """
        if ttl_hours is None:
            ttl_hours = float(self.get_settings().get("unassigned_ttl_hours", "3"))
        if ttl_hours <= 0:
            return 0

        now = datetime.now(timezone.utc)
        cutoff = now - timedelta(hours=ttl_hours)
        expired_ids: list[int] = []

        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, created_at, measured_at FROM measurements WHERE profile_id IS NULL"
            ).fetchall()
            for r in rows:
                ref_str = r["created_at"] or r["measured_at"]
                try:
                    dt = datetime.fromisoformat(ref_str)
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=timezone.utc)
                    if dt.astimezone(timezone.utc) <= cutoff:
                        expired_ids.append(int(r["id"]))
                except Exception:
                    continue

            if expired_ids:
                placeholders = ",".join("?" for _ in expired_ids)
                conn.execute(f"DELETE FROM measurements WHERE id IN ({placeholders})", expired_ids)

        return len(expired_ids)

    def count_unassigned(self) -> int:
        self.purge_expired_unassigned()
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS c FROM measurements WHERE profile_id IS NULL").fetchone()
        return int(row["c"]) if row else 0

    def compute_pet_health_alerts(self, threshold_pct: float = 5.0, window_days: int = 30) -> list[dict[str, Any]]:
        """
        Monitora todos os perfis de pets e dispara alerta se o peso variar >= ±5%
        dentro dos últimos 30 dias (sinal importante de saúde em gatos/cães).
        """
        cutoff = (datetime.now(timezone.utc).astimezone() - timedelta(days=window_days)).isoformat(
            timespec="seconds"
        )
        alerts: list[dict[str, Any]] = []
        with self._connect() as conn:
            pets = conn.execute(
                "SELECT id, name, color, target_weight_kg FROM profiles WHERE profile_type = 'pet'"
            ).fetchall()
            for pet in pets:
                rows = conn.execute(
                    """
                    SELECT weight_kg, measured_at
                    FROM measurements
                    WHERE profile_id = ? AND measured_at >= ?
                    ORDER BY measured_at ASC, id ASC
                    """,
                    (pet["id"], cutoff),
                ).fetchall()
                if len(rows) < 2:
                    continue
                first_w = float(rows[0]["weight_kg"])
                last_w = float(rows[-1]["weight_kg"])
                if first_w <= 0:
                    continue
                pct_change = round(((last_w - first_w) / first_w) * 100.0, 1)
                if abs(pct_change) >= threshold_pct:
                    direction = "loss" if pct_change < 0 else "gain"
                    severity = "high" if (direction == "loss" or abs(pct_change) >= 10.0) else "warn"
                    verb = "queda" if direction == "loss" else "aumento"
                    advice = (
                        "Perda rápida de peso em pets merece avaliação veterinária."
                        if direction == "loss"
                        else "Ganho rápido de peso — vale observar alimentação/porções."
                    )
                    alerts.append(
                        {
                            "profile_id": int(pet["id"]),
                            "profile_name": pet["name"],
                            "color": pet["color"],
                            "direction": direction,
                            "severity": severity,
                            "pct_change": pct_change,
                            "from_kg": first_w,
                            "to_kg": last_w,
                            "from_date": rows[0]["measured_at"],
                            "to_date": rows[-1]["measured_at"],
                            "message": (
                                f"Alerta de saúde ({pet['name']}): {verb} de {pct_change:+.1f}% "
                                f"nos últimos {window_days} dias ({first_w:.2f} → {last_w:.2f} kg). {advice}"
                            ),
                        }
                    )
        return alerts

    # ---------- Safe SQLite Backups ----------

    def backup_dir(self) -> Path:
        bdir = self.db_path.parent / "backups"
        bdir.mkdir(parents=True, exist_ok=True)
        return bdir

    def create_backup(self, prefix: str = "balanca", keep_last: int = 7) -> dict[str, Any]:
        bdir = self.backup_dir()
        stamp = datetime.now(timezone.utc).astimezone().strftime("%Y%m%d_%H%M%S")
        filename = f"{prefix}_{stamp}.db"
        dest = bdir / filename

        src_conn = self._connect()
        try:
            dst_conn = sqlite3.connect(dest)
            try:
                src_conn.backup(dst_conn)
            finally:
                dst_conn.close()
        finally:
            src_conn.close()

        # Mantém os últimos `keep_last` backups automáticos (sem apagar snapshots de segurança manuais)
        if keep_last > 0 and prefix == "balanca":
            existing = sorted(
                [p for p in bdir.glob("balanca_*.db") if p.is_file()],
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            for old_file in existing[keep_last:]:
                try:
                    old_file.unlink()
                except OSError:
                    pass

        st = dest.stat()
        return {
            "filename": filename,
            "size_bytes": st.st_size,
            "created_at": datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).astimezone().isoformat(timespec="seconds"),
        }

    def list_backups(self) -> list[dict[str, Any]]:
        bdir = self.backup_dir()
        files = sorted(
            [p for p in bdir.glob("*.db") if p.is_file()],
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        return [
            {
                "filename": p.name,
                "size_bytes": p.stat().st_size,
                "created_at": datetime.fromtimestamp(p.stat().st_mtime, tz=timezone.utc)
                .astimezone()
                .isoformat(timespec="seconds"),
            }
            for p in files
        ]

    def _safe_backup_path(self, filename: str) -> Path:
        if not filename.endswith(".db") or "/" in filename or "\\" in filename or ".." in filename:
            raise ValueError("Nome de backup inválido.")
        path = (self.backup_dir() / filename).resolve()
        if path.parent != self.backup_dir().resolve() or not path.exists():
            raise FileNotFoundError("Backup não encontrado.")
        return path

    def get_backup_path(self, filename: str) -> Path:
        return self._safe_backup_path(filename)

    def delete_backup(self, filename: str) -> bool:
        path = self._safe_backup_path(filename)
        path.unlink()
        return True

    def restore_backup(self, filename: str) -> dict[str, Any]:
        src_path = self._safe_backup_path(filename)
        # Cria snapshot de segurança antes de restaurar
        safety = self.create_backup(prefix="pre_restore", keep_last=0)
        src_conn = sqlite3.connect(src_path)
        try:
            dst_conn = self._connect()
            try:
                src_conn.backup(dst_conn)
            finally:
                dst_conn.close()
        finally:
            src_conn.close()
        self._init_schema()
        return {"restored": filename, "safety_backup": safety["filename"]}

    def list_measurements_with_analytics(
        self,
        *,
        profile_id: int | None = None,
        unassigned_only: bool = False,
        assigned_only: bool = False,
        period: str | None = None,
        days: int | None = None,
        limit: int = 500,
    ) -> dict[str, Any]:
        self.purge_expired_unassigned()
        settings = self.get_settings()
        ttl_hours = float(settings.get("unassigned_ttl_hours", "3"))

        clauses: list[str] = []
        params: list[Any] = []

        if unassigned_only:
            clauses.append("m.profile_id IS NULL")
        elif profile_id is not None:
            clauses.append("m.profile_id = ?")
            params.append(profile_id)
        elif assigned_only:
            clauses.append("m.profile_id IS NOT NULL")

        if days is not None and days > 0:
            cutoff = (datetime.now(timezone.utc).astimezone() - timedelta(days=days)).isoformat(
                timespec="seconds"
            )
            clauses.append("m.measured_at >= ?")
            params.append(cutoff)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(max(1, min(limit, 5000)))

        with self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT m.*, p.name AS profile_name, p.color AS profile_color,
                       p.profile_type, p.height_cm, p.birth_year, p.sex, p.target_weight_kg
                FROM measurements m
                LEFT JOIN profiles p ON p.id = m.profile_id
                {where_sql}
                ORDER BY m.measured_at DESC, m.id DESC
                LIMIT ?
                """,
                params,
            ).fetchall()

        enriched = [self._enrich_measurement_row(dict(r), ttl_hours=ttl_hours) for r in rows]
        tau = float(settings.get("norm_tau_days", "4.0"))
        with_norm, summary = compute_normalization_analytics(enriched, tau_days=tau)

        if period and period in ("morning", "afternoon", "evening"):
            filtered = [m for m in with_norm if m["time_period"] == period]
        else:
            filtered = with_norm

        return {
            "measurements": filtered,
            "analytics": summary,
            "unassigned_count": self.count_unassigned(),
            "pet_alerts": self.compute_pet_health_alerts(),
        }

    def list_measurements(
        self,
        *,
        profile_id: int | None = None,
        unassigned_only: bool = False,
        assigned_only: bool = False,
        period: str | None = None,
        days: int | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        return self.list_measurements_with_analytics(
            profile_id=profile_id,
            unassigned_only=unassigned_only,
            assigned_only=assigned_only,
            period=period,
            days=days,
            limit=limit,
        )["measurements"]

    def update_measurement(
        self,
        measurement_id: int,
        *,
        profile_id: int | None = None,
        update_profile: bool = False,
        note: str | None = None,
    ) -> dict[str, Any] | None:
        existing = self.get_measurement(measurement_id)
        if not existing:
            return None
        new_pid = profile_id if update_profile else existing["profile_id"]
        new_note = note.strip() if note is not None else existing["note"]
        new_reason = existing["match_reason"]
        new_conf = existing["match_confidence"]
        if update_profile and new_pid != existing["profile_id"]:
            new_reason = "Atribuído manualmente"
            new_conf = 1.0 if new_pid is not None else None
        with self._connect() as conn:
            conn.execute(
                "UPDATE measurements SET profile_id = ?, note = ?, match_reason = ?, match_confidence = ? WHERE id = ?",
                (new_pid, new_note, new_reason, new_conf, measurement_id),
            )
        return self.get_measurement(measurement_id)

    def undo_tare(self, measurement_id: int) -> dict[str, Any] | None:
        """Desfaz uma detecção de tara, restaurando o peso bruto original e reclassificando."""
        existing = self.get_measurement(measurement_id)
        if not existing or existing.get("gross_weight_kg") is None:
            return None
        gross = float(existing["gross_weight_kg"])
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE measurements
                SET weight_kg = ?, gross_weight_kg = NULL, tare_base_weight_kg = NULL,
                    tare_parent_id = NULL, profile_id = NULL, match_confidence = NULL,
                    match_reason = 'Tara desfeita (peso bruto restaurado)'
                WHERE id = ?
                """,
                (gross, measurement_id),
            )
        return self.get_measurement(measurement_id)

    def delete_measurement(self, measurement_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM measurements WHERE id = ?", (measurement_id,))
        return cur.rowcount > 0

    def _enrich_measurement_row(self, row: dict[str, Any], ttl_hours: float = 3.0) -> dict[str, Any]:
        profile_stub = None
        if row.get("profile_id") is not None:
            profile_stub = {
                "profile_type": row.get("profile_type") or "human",
                "height_cm": row.get("height_cm"),
                "birth_year": row.get("birth_year"),
                "sex": row.get("sex"),
                "target_weight_kg": row.get("target_weight_kg"),
            }
        metrics = compute_metrics(float(row["weight_kg"]), profile_stub)
        period = row.get("time_period") or classify_time_period(row["measured_at"])

        expires_in_minutes: int | None = None
        if row.get("profile_id") is None and ttl_hours > 0:
            try:
                ref_dt = datetime.fromisoformat(row.get("created_at") or row["measured_at"])
                if ref_dt.tzinfo is None:
                    ref_dt = ref_dt.replace(tzinfo=timezone.utc)
                exp_dt = ref_dt.astimezone(timezone.utc) + timedelta(hours=ttl_hours)
                rem = (exp_dt - datetime.now(timezone.utc)).total_seconds()
                expires_in_minutes = max(0, int(rem // 60))
            except Exception:
                expires_in_minutes = None

        return {
            "id": row["id"],
            "profile_id": row["profile_id"],
            "profile_name": row["profile_name"],
            "profile_color": row["profile_color"],
            "profile_type": row.get("profile_type") or "human",
            "measured_at": row["measured_at"],
            "time_period": period,
            "time_period_label": TIME_PERIOD_LABELS.get(period, period),
            "weight_kg": row["weight_kg"],
            "gross_weight_kg": row.get("gross_weight_kg"),
            "tare_base_weight_kg": row.get("tare_base_weight_kg"),
            "tare_parent_id": row.get("tare_parent_id"),
            "is_pet_tare": row.get("tare_parent_id") is not None,
            "match_confidence": row.get("match_confidence"),
            "match_reason": row.get("match_reason") or "",
            "expires_in_minutes": expires_in_minutes,
            "impedance_raw": row["impedance_raw"],
            "impedance_ohm": row["impedance_ohm"],
            "is_dummy_impedance": bool(row["is_dummy_impedance"]),
            "unit": row["unit"],
            "flags": row["flags"],
            "seq": row["seq"],
            "rssi": row["rssi"],
            "raw_hex": row["raw_hex"],
            "note": row["note"],
            "bmi": metrics["bmi"],
            "bmi_category": metrics["bmi_category"],
            "estimated_body_fat_pct": metrics["estimated_body_fat_pct"],
            "target_weight_kg": metrics["target_weight_kg"],
            "target_diff_kg": metrics["target_diff_kg"],
            "ideal_weight_min_kg": metrics["ideal_weight_min_kg"],
            "ideal_weight_max_kg": metrics["ideal_weight_max_kg"],
            "pet_bcs": metrics["pet_bcs"],
            "pet_bcs_category": metrics["pet_bcs_category"],
            "pet_ideal_pct": metrics["pet_ideal_pct"],
        }
