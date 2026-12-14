from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from app.database import Database
from app.maestri_db import ACTIVITY_FACTORS, MaestriDB


WEIGHT_SOURCES = {
    "norm_7d": "Peso Normalizado 7d (média móvel 7 registros)",
    "ema_02": "Tendência EMA (α = 0,2)",
    "latest_raw": "Último Peso Bruto",
    "manual": "Peso Manual (Override)",
}


def compute_bmi_who(weight_kg: float, height_cm: float) -> tuple[float, str]:
    height_m = max(0.5, float(height_cm) / 100.0)
    bmi = round(float(weight_kg) / (height_m * height_m), 2)
    if bmi < 18.5:
        cat = "Abaixo do peso"
    elif bmi < 25.0:
        cat = "Normal"
    elif bmi < 30.0:
        cat = "Sobrepeso"
    else:
        cat = "Obesidade"
    return bmi, cat


def compute_tmb_mifflin(weight_kg: float, height_cm: float, age: int, sex: str) -> float:
    """Mifflin-St Jeor: 10*P + 6.25*H_cm - 5*Idade + (5 se M, senão -161)."""
    sex_offset = 5.0 if (sex or "M").upper() == "M" else -161.0
    tmb = (10.0 * float(weight_kg)) + (6.25 * float(height_cm)) - (5.0 * int(age)) + sex_offset
    return round(tmb, 1)


def compute_ema_alpha(weights_chrono: list[float], alpha: float = 0.2) -> float | None:
    """EMA_t = alpha * P_t + (1 - alpha) * EMA_{t-1} em ordem cronológica."""
    if not weights_chrono:
        return None
    ema = float(weights_chrono[0])
    for w in weights_chrono[1:]:
        ema = alpha * float(w) + (1.0 - alpha) * ema
    return round(ema, 2)


def compute_moving_avg_7(weights_chrono: list[float]) -> float | None:
    """Média móvel dos últimos 7 registros (ou menos se houver < 7)."""
    if not weights_chrono:
        return None
    window = weights_chrono[-7:]
    return round(sum(float(x) for x in window) / len(window), 2)


def compute_water_target_l(
    weight_kg: float,
    ml_per_kg: float = 40.0,
    bonus_ml: float = 500.0,
) -> float:
    return round((float(weight_kg) * float(ml_per_kg) + float(bonus_ml)) / 1000.0, 2)


def compute_weekly_rate_from_kcal(delta_kcal_daily: float) -> float:
    """(Delta_Kcal_Diario * 7) / 7700 em kg/semana."""
    return round((float(delta_kcal_daily) * 7.0) / 7700.0, 2)


def get_activity_factor(activity_level: str, custom_factor: float | None = None) -> float:
    if custom_factor is not None and float(custom_factor) > 0:
        return round(float(custom_factor), 3)
    entry = ACTIVITY_FACTORS.get(activity_level, ACTIVITY_FACTORS["moderado"])
    return float(entry["factor"])


def get_biometrics_record(maestri_db: MaestriDB) -> dict[str, Any]:
    with maestri_db.connect() as conn:
        row = conn.execute("SELECT * FROM maestri_biometrics WHERE id = 1").fetchone()
    return dict(row) if row else {}


def _load_profile_weights_chrono(base_db: Database, profile_id: int | None) -> list[dict[str, Any]]:
    with base_db._connect() as conn:
        pid = profile_id
        if pid is None:
            human = conn.execute(
                "SELECT id FROM profiles WHERE profile_type = 'human' ORDER BY id ASC LIMIT 1"
            ).fetchone()
            if human:
                pid = int(human["id"])
        if pid is not None:
            rows = conn.execute(
                """
                SELECT id, weight_kg, measured_at, time_period
                FROM measurements
                WHERE profile_id = ?
                ORDER BY measured_at ASC, id ASC
                """,
                (pid,),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT m.id, m.weight_kg, m.measured_at, m.time_period
                FROM measurements m
                LEFT JOIN profiles p ON p.id = m.profile_id
                WHERE m.profile_id IS NULL OR p.profile_type = 'human'
                ORDER BY m.measured_at ASC, m.id ASC
                """
            ).fetchall()
    return [dict(r) for r in rows]


def resolve_active_weight(base_db: Database, maestri_db: MaestriDB) -> dict[str, Any]:
    """
    Single Source of Truth do peso ativo a partir da balança (`measurements`).
    Retorna todos os candidatos (norm_7d, ema_02, latest_raw, manual) e o peso ativo selecionado.
    """
    bio = get_biometrics_record(maestri_db)
    source = bio.get("weight_source") or "norm_7d"
    manual_w = float(bio.get("manual_weight_kg") or bio.get("reference_weight_kg") or 77.75)
    ref_w = float(bio.get("reference_weight_kg") or 77.75)

    rows = _load_profile_weights_chrono(base_db, bio.get("profile_id"))
    weights = [float(r["weight_kg"]) for r in rows]

    norm_7d = compute_moving_avg_7(weights)
    ema_02 = compute_ema_alpha(weights, alpha=0.2)
    latest_raw = round(weights[-1], 2) if weights else None
    latest_at = rows[-1]["measured_at"] if rows else None

    candidates = {
        "norm_7d": norm_7d,
        "ema_02": ema_02,
        "latest_raw": latest_raw,
        "manual": round(manual_w, 2),
    }

    active_weight = candidates.get(source)
    fallback_used = False
    if active_weight is None:
        active_weight = round(manual_w if manual_w > 0 else ref_w, 2)
        fallback_used = True

    # Tendência semanal real da balança (últimos 7 dias vs 7 dias anteriores ou início)
    scale_weekly_delta = None
    if len(rows) >= 2:
        try:
            last_dt = datetime.fromisoformat(rows[-1]["measured_at"])
            first_dt = datetime.fromisoformat(rows[0]["measured_at"])
            span_days = max(1.0, (last_dt - first_dt).total_seconds() / 86400.0)
            if span_days >= 1.0:
                # usa EMA para suavizar variação
                start_val = float(weights[0])
                end_val = float(ema_02 if ema_02 is not None else weights[-1])
                scale_weekly_delta = round(((end_val - start_val) / span_days) * 7.0, 2)
        except Exception:
            pass

    # Série cronológica com EMA ponto-a-ponto e spread manhã vs noite
    ema_running: float | None = None
    series_with_ema: list[dict[str, Any]] = []
    morning_vals: list[float] = []
    evening_vals: list[float] = []
    for r in rows:
        w_val = float(r["weight_kg"])
        ema_running = w_val if ema_running is None else (0.2 * w_val + 0.8 * ema_running)
        tp = r.get("time_period") or ""
        if tp == "morning":
            morning_vals.append(w_val)
        elif tp == "evening":
            evening_vals.append(w_val)
        series_with_ema.append(
            {
                "measured_at": r["measured_at"],
                "weight_kg": round(w_val, 2),
                "ema_kg": round(ema_running, 2),
                "time_period": tp,
            }
        )

    morning_evening_spread = (
        round((sum(evening_vals[-10:]) / len(evening_vals[-10:])) - (sum(morning_vals[-10:]) / len(morning_vals[-10:])), 2)
        if (morning_vals and evening_vals)
        else None
    )

    return {
        "active_weight_kg": active_weight,
        "selected_source": source,
        "selected_source_label": WEIGHT_SOURCES.get(source, source),
        "fallback_used": fallback_used,
        "candidates": candidates,
        "records_count": len(rows),
        "latest_measured_at": latest_at,
        "scale_min_kg": round(min(weights), 2) if weights else None,
        "scale_max_kg": round(max(weights), 2) if weights else None,
        "scale_weekly_delta_kg": scale_weekly_delta,
        "morning_evening_spread_kg": morning_evening_spread,
        "history_tail": series_with_ema[-30:],
    }


def get_biometrics_summary(base_db: Database, maestri_db: MaestriDB) -> dict[str, Any]:
    """Calcula o painel completo do Módulo 1 vinculado à balança e ao modo de dieta ativo."""
    bio = get_biometrics_record(maestri_db)
    weight_info = resolve_active_weight(base_db, maestri_db)
    active_w = float(weight_info["active_weight_kg"])

    height_cm = float(bio.get("height_cm") or 178.0)
    age = int(bio.get("age") or 23)
    sex = (bio.get("sex") or "M").upper()
    activity_level = bio.get("activity_level") or "moderado"
    custom_af = bio.get("custom_activity_factor")
    af = get_activity_factor(activity_level, custom_af)
    bf_pct = bio.get("body_fat_pct")
    target_w = float(bio.get("target_weight_kg") or 73.0)
    ref_w = float(bio.get("reference_weight_kg") or 77.75)

    bmi, bmi_cat = compute_bmi_who(active_w, height_cm)
    tmb = compute_tmb_mifflin(active_w, height_cm, age, sex)
    get_kcal = round(tmb * af, 1)
    water_l = compute_water_target_l(
        active_w,
        float(bio.get("water_ml_per_kg") or 40.0),
        float(bio.get("water_bonus_ml") or 500.0),
    )

    lean_mass_kg = None
    fat_mass_kg = None
    if bf_pct is not None and 0 < float(bf_pct) < 70:
        bf_frac = float(bf_pct) / 100.0
        lean_mass_kg = round(active_w * (1.0 - bf_frac), 2)
        fat_mass_kg = round(active_w * bf_frac, 2)

    # Modo de dieta ativo + histórico de hidratação 7d
    now_local = datetime.now(timezone.utc).astimezone()
    today = now_local.strftime("%Y-%m-%d")
    last_7_dates = [(now_local - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(6, -1, -1)]
    with maestri_db.connect() as conn:
        mode_row = conn.execute(
            "SELECT * FROM diet_modes WHERE is_active = 1 ORDER BY sort_order ASC LIMIT 1"
        ).fetchone()
        if not mode_row:
            mode_row = conn.execute("SELECT * FROM diet_modes ORDER BY sort_order ASC LIMIT 1").fetchone()
        hyd = conn.execute(
            "SELECT water_ml FROM daily_hydration_logs WHERE log_date = ?", (today,)
        ).fetchone()
        hyd_rows = conn.execute(
            "SELECT log_date, water_ml FROM daily_hydration_logs WHERE log_date >= ?",
            (last_7_dates[0],),
        ).fetchall()

    hyd_map = {r["log_date"]: int(r["water_ml"] or 0) for r in hyd_rows}
    water_target_ml = max(500, int(round(water_l * 1000)))
    hydration_history_7d = [
        {
            "date": d,
            "water_ml": hyd_map.get(d, 0),
            "pct": round(min(150.0, (hyd_map.get(d, 0) / water_target_ml) * 100.0), 1),
        }
        for d in last_7_dates
    ]
    logged_hyd = [h["water_ml"] for h in hydration_history_7d if h["water_ml"] > 0]
    hydration_avg_7d_ml = int(round(sum(logged_hyd) / len(logged_hyd))) if logged_hyd else 0

    active_mode = dict(mode_row) if mode_row else {
        "id": "cutting_padrao",
        "name": "Cutting Padrão",
        "cal_adjust_pct": -27.0,
        "protein_g_per_kg": 2.0,
        "fat_g_per_kg": 0.75,
    }
    cal_adj_pct = float(active_mode["cal_adjust_pct"])
    target_kcal = round(get_kcal * (1.0 + cal_adj_pct / 100.0), 1)
    delta_kcal = round(target_kcal - get_kcal, 1)
    estimated_weekly_kg = compute_weekly_rate_from_kcal(delta_kcal)

    # Dias até prazo do objetivo (ex: Carnaval 2027)
    days_to_deadline = None
    deadline = bio.get("goal_deadline") or "2027-02-09"
    try:
        dl_dt = datetime.fromisoformat(deadline).date()
        days_to_deadline = (dl_dt - datetime.now().date()).days
    except Exception:
        pass

    # Perfis humanos disponíveis na balança para vínculo
    profiles = [p for p in base_db.list_profiles() if p.get("profile_type") == "human"]

    height_m = height_cm / 100.0
    ideal_min_kg = round(18.5 * height_m * height_m, 1)
    ideal_max_kg = round(24.9 * height_m * height_m, 1)

    # Progresso % até a meta, projeção ETA e TDEE adaptativo estimado
    total_journey = target_w - ref_w
    done_journey = active_w - ref_w
    if abs(total_journey) >= 0.1:
        goal_progress_pct = round(max(0.0, min(100.0, (done_journey / total_journey) * 100.0)), 1)
    else:
        goal_progress_pct = 100.0

    rem_kg = round(target_w - active_w, 2)
    projected_eta_date = None
    projected_weeks_to_goal = None
    if abs(rem_kg) >= 0.05 and estimated_weekly_kg != 0 and ((rem_kg < 0 and estimated_weekly_kg < 0) or (rem_kg > 0 and estimated_weekly_kg > 0)):
        wks = abs(rem_kg / estimated_weekly_kg)
        if wks <= 260:
            projected_weeks_to_goal = round(wks, 1)
            projected_eta_date = (now_local.date() + timedelta(days=int(round(wks * 7)))).isoformat()

    adaptive_tdee_kcal = None
    real_wk = weight_info.get("scale_weekly_delta_kg")
    if real_wk is not None and weight_info.get("records_count", 0) >= 4:
        # TDEE real estimado = calorias planejadas - (delta_kg_sem * 7700 / 7)
        implied_daily_balance = (float(real_wk) * 7700.0) / 7.0
        est_tdee = round(target_kcal - implied_daily_balance, 0)
        if 1200 <= est_tdee <= 4800:
            adaptive_tdee_kcal = int(est_tdee)

    return {
        "profile": {
            **bio,
            "auto_scale_enabled": bool(bio.get("auto_scale_enabled", 1)),
        },
        "weight": weight_info,
        "metrics": {
            "active_weight_kg": active_w,
            "bmi": bmi,
            "bmi_category": bmi_cat,
            "ideal_weight_min_kg": ideal_min_kg,
            "ideal_weight_max_kg": ideal_max_kg,
            "tmb_kcal": tmb,
            "activity_factor": af,
            "activity_label": ACTIVITY_FACTORS.get(activity_level, {}).get("label", activity_level),
            "get_kcal": get_kcal,
            "adaptive_tdee_kcal": adaptive_tdee_kcal,
            "active_diet_mode": active_mode,
            "target_kcal": target_kcal,
            "delta_kcal_daily": delta_kcal,
            "estimated_weekly_rate_kg": estimated_weekly_kg,
            "lean_mass_kg": lean_mass_kg,
            "fat_mass_kg": fat_mass_kg,
            "water_target_l": water_l,
            "water_today_ml": int(hyd["water_ml"]) if hyd else 0,
            "hydration_avg_7d_ml": hydration_avg_7d_ml,
            "hydration_history_7d": hydration_history_7d,
            "delta_from_reference_kg": round(active_w - ref_w, 2),
            "remaining_to_target_kg": rem_kg,
            "goal_progress_pct": goal_progress_pct,
            "days_to_deadline": days_to_deadline,
            "projected_eta_date": projected_eta_date,
            "projected_weeks_to_goal": projected_weeks_to_goal,
        },
        "options": {
            "weight_sources": WEIGHT_SOURCES,
            "activity_factors": ACTIVITY_FACTORS,
            "human_profiles": profiles,
        },
    }


def update_biometrics(
    base_db: Database,
    maestri_db: MaestriDB,
    updates: dict[str, Any],
) -> dict[str, Any]:
    allowed = {
        "profile_id",
        "weight_source",
        "manual_weight_kg",
        "reference_weight_kg",
        "reference_date",
        "target_weight_kg",
        "goal_title",
        "goal_deadline",
        "height_cm",
        "age",
        "sex",
        "activity_level",
        "custom_activity_factor",
        "body_fat_pct",
        "water_ml_per_kg",
        "water_bonus_ml",
        "auto_scale_enabled",
    }
    clean: dict[str, Any] = {}
    for k, v in updates.items():
        if k not in allowed:
            continue
        if k == "weight_source" and v not in WEIGHT_SOURCES:
            raise ValueError(f"Fonte de peso inválida: {v}")
        if k == "activity_level" and v not in ACTIVITY_FACTORS:
            raise ValueError(f"Nível de atividade inválido: {v}")
        if k == "sex" and v is not None:
            v = str(v).upper()
            if v not in ("M", "F"):
                raise ValueError("Sexo deve ser 'M' ou 'F'")
        if k == "auto_scale_enabled" and v is not None:
            v = 1 if bool(v) else 0
        clean[k] = v

    if clean:
        now = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
        clean["updated_at"] = now
        sets = ", ".join(f"{col} = ?" for col in clean.keys())
        vals = list(clean.values())
        with maestri_db.connect() as conn:
            conn.execute(f"UPDATE maestri_biometrics SET {sets} WHERE id = 1", vals)

        # Sincroniza altura e meta de peso no perfil da balança se vinculado
        bio = get_biometrics_record(maestri_db)
        pid = bio.get("profile_id")
        if pid is not None and any(k in clean for k in ("height_cm", "target_weight_kg", "sex")):
            profile = base_db.get_profile(int(pid))
            if profile:
                try:
                    base_db.update_profile(
                        int(pid),
                        {
                            "height_cm": float(bio["height_cm"]),
                            "sex": bio["sex"],
                            "target_weight_kg": float(bio["target_weight_kg"]),
                        },
                    )
                except Exception:
                    pass

    return get_biometrics_summary(base_db, maestri_db)


def log_hydration(maestri_db: MaestriDB, log_date: str | None, water_ml: int, delta_ml: int | None = None) -> dict[str, Any]:
    date_str = log_date or datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d")
    now = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    with maestri_db.connect() as conn:
        if delta_ml is not None:
            cur = conn.execute(
                "SELECT water_ml FROM daily_hydration_logs WHERE log_date = ?", (date_str,)
            ).fetchone()
            base = int(cur["water_ml"]) if cur else 0
            new_val = max(0, base + int(delta_ml))
        else:
            new_val = max(0, int(water_ml))
        conn.execute(
            """
            INSERT INTO daily_hydration_logs (log_date, water_ml, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(log_date) DO UPDATE SET water_ml = excluded.water_ml, updated_at = excluded.updated_at
            """,
            (date_str, new_val, now),
        )
    return {"log_date": date_str, "water_ml": new_val}
