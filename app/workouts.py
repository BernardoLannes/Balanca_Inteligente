from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
import re
from typing import Any
import unicodedata

from app.biometrics import resolve_active_weight
from app.database import Database
from app.maestri_db import MaestriDB


VALID_MODALITIES: tuple[str, ...] = ("calistenia", "corrida", "futebol")

MODALITY_LABELS: dict[str, str] = {
    "calistenia": "Calistenia",
    "corrida": "Corrida",
    "futebol": "Futebol",
}

TECH_ALERT_MESSAGE = "Sobrecarga com perda técnica — consolidar execução antes de subir reps"
RUNNING_GOAL_KM = 5.0


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _today_iso() -> str:
    return datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d")


def _slugify_id(text: str, prefix: str = "item") -> str:
    norm = unicodedata.normalize("NFKD", text or "")
    ascii_text = norm.encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", ascii_text.strip().lower()).strip("_")
    return slug or f"{prefix}_{int(datetime.now().timestamp())}"


def _parse_iso_date(date_str: str | None) -> date:
    if not date_str:
        return datetime.now(timezone.utc).astimezone().date()
    try:
        return date.fromisoformat(str(date_str)[:10])
    except Exception:
        return datetime.now(timezone.utc).astimezone().date()


def _validate_modality(modality: str | None, default: str = "calistenia") -> str:
    m = (modality or default).strip().lower()
    if m not in VALID_MODALITIES:
        raise ValueError(f"Modalidade inválida: {modality}. Use: {', '.join(VALID_MODALITIES)}")
    return m


# ---------- Pure Calculation & Mastery Helpers ----------


def compute_pace_min_km(distance_km: float | None, duration_min: float | None) -> float | None:
    """Calcula pace automático em min/km (duration_min / distance_km)."""
    if distance_km is None or duration_min is None:
        return None
    d = float(distance_km)
    t = float(duration_min)
    if d <= 0 or t <= 0:
        return None
    return round(t / d, 2)


def format_pace_label(pace_min_km: float | None) -> str | None:
    """Formata pace decimal (ex.: 5.5 -> '5:30 /km')."""
    if pace_min_km is None or pace_min_km <= 0:
        return None
    total_sec = int(round(float(pace_min_km) * 60.0))
    mins, secs = divmod(total_sec, 60)
    return f"{mins}:{secs:02d} /km"


def compute_sets_volume(sets: list[dict[str, Any]]) -> float:
    """
    Volume efetivo de calistenia:
    - Com peso corporal puro (load_kg == 0): equivale ao total de reps.
    - Com carga extra (load_kg > 0): reps * (1 + load_kg), garantindo crescimento monotônico.
    """
    total = 0.0
    for s in sets:
        reps = max(0, int(s.get("reps") or 0))
        load = max(0.0, float(s.get("load_kg") or 0.0))
        total += reps * (1.0 + load)
    return round(total, 2)


def evaluate_exercise_mastery(
    sets: list[dict[str, Any]],
    prev_sets: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """
    Avalia o Índice de Maestria (P e E) de um exercício em uma sessão,
    comparando contra a sessão anterior (`prev_sets`).
    - Progressão Real: aumento de reps máximas ou volume total mantendo média E >= 8.0.
    - Alerta Técnico: qualquer série ou média com P >= 9 e E <= 6.
    """
    if not sets:
        return {
            "sets_count": 0,
            "total_reps": 0,
            "max_reps": 0,
            "max_load_kg": 0.0,
            "volume": 0.0,
            "added_load_volume": 0.0,
            "avg_p": None,
            "avg_e": None,
            "best_e": None,
            "mastery_score": 0.0,
            "real_progression": False,
            "progression_reason": None,
            "technical_alert": False,
            "alert_message": None,
            "delta_reps": None,
            "delta_max_reps": None,
            "delta_volume": None,
        }

    reps_list = [max(0, int(s.get("reps") or 0)) for s in sets]
    loads_list = [max(0.0, float(s.get("load_kg") or 0.0)) for s in sets]
    p_list = [float(s.get("rpe_p") if s.get("rpe_p") is not None else 7.0) for s in sets]
    e_list = [float(s.get("exec_e") if s.get("exec_e") is not None else 8.0) for s in sets]

    total_reps = sum(reps_list)
    max_reps = max(reps_list)
    max_load_kg = round(max(loads_list), 2)
    volume = compute_sets_volume(sets)
    added_load_volume = round(sum(r * l for r, l in zip(reps_list, loads_list)), 2)

    avg_p = round(sum(p_list) / len(p_list), 2)
    avg_e = round(sum(e_list) / len(e_list), 2)
    best_e = round(max(e_list), 2)

    any_set_alert = any(p >= 9.0 and e <= 6.0 for p, e in zip(p_list, e_list))
    avg_alert = avg_p >= 9.0 and avg_e <= 6.0
    technical_alert = bool(any_set_alert or avg_alert)
    alert_message = TECH_ALERT_MESSAGE if technical_alert else None

    real_progression = False
    progression_reason: str | None = None
    delta_reps: int | None = None
    delta_max_reps: int | None = None
    delta_volume: float | None = None

    if prev_sets:
        prev_reps_list = [max(0, int(s.get("reps") or 0)) for s in prev_sets]
        prev_total_reps = sum(prev_reps_list)
        prev_max_reps = max(prev_reps_list) if prev_reps_list else 0
        prev_volume = compute_sets_volume(prev_sets)

        delta_reps = total_reps - prev_total_reps
        delta_max_reps = max_reps - prev_max_reps
        delta_volume = round(volume - prev_volume, 2)

        improved_max = max_reps > prev_max_reps
        improved_vol = volume > prev_volume or total_reps > prev_total_reps

        if (improved_max or improved_vol) and avg_e >= 8.0 and not technical_alert:
            real_progression = True
            reasons: list[str] = []
            if improved_max:
                reasons.append(f"+{delta_max_reps} rep(s) máx")
            if delta_volume > 0:
                reasons.append(f"+{delta_volume:g} volume")
            elif delta_reps > 0:
                reasons.append(f"+{delta_reps} reps totais")
            progression_reason = f"Progressão Real ({', '.join(reasons)}) com média E={avg_e:.1f}"

    penalty = 15.0 if technical_alert else 0.0
    bonus = 5.0 if real_progression else 0.0
    mastery_score = round(max(0.0, min(100.0, avg_e * 10.0 - penalty + bonus)), 1)

    return {
        "sets_count": len(sets),
        "total_reps": total_reps,
        "max_reps": max_reps,
        "max_load_kg": max_load_kg,
        "volume": volume,
        "added_load_volume": added_load_volume,
        "avg_p": avg_p,
        "avg_e": avg_e,
        "best_e": best_e,
        "mastery_score": mastery_score,
        "real_progression": real_progression,
        "progression_reason": progression_reason,
        "technical_alert": technical_alert,
        "alert_message": alert_message,
        "delta_reps": delta_reps,
        "delta_max_reps": delta_max_reps,
        "delta_volume": delta_volume,
    }


def _is_completed_session(session: dict[str, Any], sets_count: int = 0) -> bool:
    """
    Uma sessão marcada como `weather_rescheduled` sem atividade realizada serve
    para preservar o streak semanal sem inflar a contagem de treinos concluídos.
    """
    if not session.get("weather_rescheduled"):
        return True
    dur = float(session.get("duration_min") or 0.0)
    dist = float(session.get("distance_km") or 0.0)
    return dur > 0.0 or dist > 0.0 or sets_count > 0


# ---------- CRUD: Exercises ----------


def list_exercises(maestri_db: MaestriDB, modality: str | None = None) -> list[dict[str, Any]]:
    with maestri_db.connect() as conn:
        if modality:
            mod = _validate_modality(modality)
            rows = conn.execute(
                "SELECT * FROM exercises WHERE modality = ? ORDER BY name ASC",
                (mod,),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM exercises ORDER BY modality ASC, name ASC").fetchall()
    return [dict(r) for r in rows]


def get_exercise(maestri_db: MaestriDB, exercise_id: str) -> dict[str, Any] | None:
    with maestri_db.connect() as conn:
        row = conn.execute("SELECT * FROM exercises WHERE id = ?", (exercise_id,)).fetchone()
    return dict(row) if row else None


def create_exercise(maestri_db: MaestriDB, data: dict[str, Any]) -> dict[str, Any]:
    name = str(data.get("name") or "").strip()
    if not name:
        raise ValueError("Nome do exercício é obrigatório.")
    modality = _validate_modality(data.get("modality"), default="calistenia")
    ex_id = _slugify_id(str(data.get("id") or name), prefix="ex")

    with maestri_db.connect() as conn:
        exists = conn.execute("SELECT 1 FROM exercises WHERE id = ?", (ex_id,)).fetchone()
        if exists:
            suffix = 2
            while conn.execute("SELECT 1 FROM exercises WHERE id = ?", (f"{ex_id}_{suffix}",)).fetchone():
                suffix += 1
            ex_id = f"{ex_id}_{suffix}"

        conn.execute(
            """
            INSERT INTO exercises (id, name, modality, muscle_group, default_sets, default_reps, default_rest_sec, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ex_id,
                name,
                modality,
                str(data.get("muscle_group") or "").strip(),
                max(1, int(data.get("default_sets") or 3)),
                max(1, int(data.get("default_reps") or 10)),
                max(0, int(data.get("default_rest_sec") if data.get("default_rest_sec") is not None else 90)),
                str(data.get("notes") or "").strip(),
            ),
        )
    return get_exercise(maestri_db, ex_id)  # type: ignore[return-value]


def update_exercise(maestri_db: MaestriDB, exercise_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
    existing = get_exercise(maestri_db, exercise_id)
    if not existing:
        return None

    allowed = {"name", "modality", "muscle_group", "default_sets", "default_reps", "default_rest_sec", "notes"}
    clean: dict[str, Any] = {}
    for k, v in updates.items():
        if k not in allowed or v is None:
            continue
        if k == "name":
            v = str(v).strip()
            if not v:
                raise ValueError("Nome do exercício não pode ficar vazio.")
        elif k == "modality":
            v = _validate_modality(v)
        elif k in ("default_sets", "default_reps"):
            v = max(1, int(v))
        elif k == "default_rest_sec":
            v = max(0, int(v))
        else:
            v = str(v).strip()
        clean[k] = v

    if clean:
        sets_sql = ", ".join(f"{col} = ?" for col in clean.keys())
        vals = list(clean.values()) + [exercise_id]
        with maestri_db.connect() as conn:
            conn.execute(f"UPDATE exercises SET {sets_sql} WHERE id = ?", vals)
    return get_exercise(maestri_db, exercise_id)


def delete_exercise(maestri_db: MaestriDB, exercise_id: str) -> bool:
    with maestri_db.connect() as conn:
        cur = conn.execute("DELETE FROM exercises WHERE id = ?", (exercise_id,))
    return cur.rowcount > 0


# ---------- CRUD: Workout Templates ----------


def _hydrate_template(row: dict[str, Any], exercise_map: dict[str, dict[str, Any]]) -> dict[str, Any]:
    try:
        ex_ids = json.loads(row.get("exercise_ids_json") or "[]")
        if not isinstance(ex_ids, list):
            ex_ids = []
    except Exception:
        ex_ids = []
    ex_ids = [str(x) for x in ex_ids]
    exercises = [exercise_map[eid] for eid in ex_ids if eid in exercise_map]
    return {
        "id": row["id"],
        "name": row["name"],
        "modality": row["modality"],
        "exercise_ids": ex_ids,
        "exercises": exercises,
    }


def list_templates(maestri_db: MaestriDB, modality: str | None = None) -> list[dict[str, Any]]:
    ex_map = {ex["id"]: ex for ex in list_exercises(maestri_db)}
    with maestri_db.connect() as conn:
        if modality:
            mod = _validate_modality(modality)
            rows = conn.execute(
                "SELECT * FROM workout_templates WHERE modality = ? ORDER BY name ASC",
                (mod,),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM workout_templates ORDER BY modality ASC, name ASC").fetchall()
    return [_hydrate_template(dict(r), ex_map) for r in rows]


def get_template(maestri_db: MaestriDB, template_id: str) -> dict[str, Any] | None:
    ex_map = {ex["id"]: ex for ex in list_exercises(maestri_db)}
    with maestri_db.connect() as conn:
        row = conn.execute("SELECT * FROM workout_templates WHERE id = ?", (template_id,)).fetchone()
    return _hydrate_template(dict(row), ex_map) if row else None


def create_template(maestri_db: MaestriDB, data: dict[str, Any]) -> dict[str, Any]:
    name = str(data.get("name") or "").strip()
    if not name:
        raise ValueError("Nome do template é obrigatório.")
    modality = _validate_modality(data.get("modality"), default="calistenia")
    raw_ids = data.get("exercise_ids") or []
    if not isinstance(raw_ids, list):
        raise ValueError("exercise_ids deve ser uma lista de IDs de exercícios.")
    ex_ids = [str(x).strip() for x in raw_ids if str(x).strip()]
    tpl_id = _slugify_id(str(data.get("id") or name), prefix="tpl")

    with maestri_db.connect() as conn:
        exists = conn.execute("SELECT 1 FROM workout_templates WHERE id = ?", (tpl_id,)).fetchone()
        if exists:
            suffix = 2
            while conn.execute("SELECT 1 FROM workout_templates WHERE id = ?", (f"{tpl_id}_{suffix}",)).fetchone():
                suffix += 1
            tpl_id = f"{tpl_id}_{suffix}"

        conn.execute(
            """
            INSERT INTO workout_templates (id, name, modality, exercise_ids_json)
            VALUES (?, ?, ?, ?)
            """,
            (tpl_id, name, modality, json.dumps(ex_ids, ensure_ascii=False)),
        )
    return get_template(maestri_db, tpl_id)  # type: ignore[return-value]


def update_template(maestri_db: MaestriDB, template_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
    existing = get_template(maestri_db, template_id)
    if not existing:
        return None
    name = str(updates.get("name", existing["name"])).strip()
    if not name:
        raise ValueError("Nome do template não pode ficar vazio.")
    modality = _validate_modality(updates.get("modality", existing["modality"]))
    ex_ids = updates.get("exercise_ids", existing["exercise_ids"])
    if not isinstance(ex_ids, list):
        raise ValueError("exercise_ids deve ser uma lista.")
    clean_ids = [str(x).strip() for x in ex_ids if str(x).strip()]

    with maestri_db.connect() as conn:
        conn.execute(
            """
            UPDATE workout_templates
            SET name = ?, modality = ?, exercise_ids_json = ?
            WHERE id = ?
            """,
            (name, modality, json.dumps(clean_ids, ensure_ascii=False), template_id),
        )
    return get_template(maestri_db, template_id)


def delete_template(maestri_db: MaestriDB, template_id: str) -> bool:
    with maestri_db.connect() as conn:
        cur = conn.execute("DELETE FROM workout_templates WHERE id = ?", (template_id,))
    return cur.rowcount > 0


# ---------- Sessions & Mastery Enrichment ----------


def _get_previous_sets_for_exercise(
    conn: Any,
    exercise_id: str,
    before_session_id: int,
    before_session_date: str,
) -> list[dict[str, Any]]:
    """Busca as séries da sessão imediatamente anterior do mesmo exercício."""
    prev_row = conn.execute(
        """
        SELECT ws.id AS session_id, ws.session_date
        FROM workout_sessions ws
        JOIN workout_sets st ON st.session_id = ws.id
        WHERE st.exercise_id = ?
          AND (ws.session_date < ? OR (ws.session_date = ? AND ws.id < ?))
        GROUP BY ws.id
        ORDER BY ws.session_date DESC, ws.id DESC
        LIMIT 1
        """,
        (exercise_id, before_session_date, before_session_date, before_session_id),
    ).fetchone()
    if not prev_row:
        return []

    rows = conn.execute(
        """
        SELECT id, session_id, exercise_id, exercise_name, set_number, reps, load_kg, rpe_p, exec_e, notes
        FROM workout_sets
        WHERE session_id = ? AND exercise_id = ?
        ORDER BY set_number ASC, id ASC
        """,
        (prev_row["session_id"], exercise_id),
    ).fetchall()
    return [{**dict(r), "session_date": prev_row["session_date"]} for r in rows]


def _enrich_session(conn: Any, session_row: dict[str, Any]) -> dict[str, Any]:
    sid = int(session_row["id"])
    set_rows = conn.execute(
        """
        SELECT id, session_id, exercise_id, exercise_name, set_number, reps, load_kg, rpe_p, exec_e, notes
        FROM workout_sets
        WHERE session_id = ?
        ORDER BY id ASC, set_number ASC
        """,
        (sid,),
    ).fetchall()
    sets = [dict(r) for r in set_rows]

    # Agrupa séries por exercício preservando a ordem da sessão
    grouped: dict[str, list[dict[str, Any]]] = {}
    ex_names: dict[str, str] = {}
    for st in sets:
        eid = st["exercise_id"]
        grouped.setdefault(eid, []).append(st)
        ex_names[eid] = st["exercise_name"]

    exercise_mastery: list[dict[str, Any]] = []
    real_progressions: list[dict[str, Any]] = []
    technical_alerts: list[dict[str, Any]] = []

    for eid, ex_sets in grouped.items():
        prev_sets = _get_previous_sets_for_exercise(conn, eid, sid, session_row["session_date"])
        ev = evaluate_exercise_mastery(ex_sets, prev_sets)
        entry = {
            "exercise_id": eid,
            "exercise_name": ex_names[eid],
            **ev,
            "ghost_last_session": prev_sets,
        }
        exercise_mastery.append(entry)
        if ev["real_progression"]:
            real_progressions.append(
                {
                    "session_id": sid,
                    "session_date": session_row["session_date"],
                    "exercise_id": eid,
                    "exercise_name": ex_names[eid],
                    "total_reps": ev["total_reps"],
                    "max_reps": ev["max_reps"],
                    "volume": ev["volume"],
                    "avg_e": ev["avg_e"],
                    "avg_p": ev["avg_p"],
                    "delta_reps": ev["delta_reps"],
                    "delta_max_reps": ev["delta_max_reps"],
                    "delta_volume": ev["delta_volume"],
                    "reason": ev["progression_reason"],
                }
            )
        if ev["technical_alert"]:
            technical_alerts.append(
                {
                    "session_id": sid,
                    "session_date": session_row["session_date"],
                    "exercise_id": eid,
                    "exercise_name": ex_names[eid],
                    "avg_p": ev["avg_p"],
                    "avg_e": ev["avg_e"],
                    "message": TECH_ALERT_MESSAGE,
                }
            )

    # Alerta técnico para sessões sem séries (ex.: corrida/futebol com P>=9 e E<=6 explícito)
    if not grouped:
        avg_p_sess = session_row.get("avg_rpe_p")
        avg_e_sess = session_row.get("avg_exec_e")
        if avg_p_sess is not None and avg_e_sess is not None and float(avg_p_sess) >= 9.0 and float(avg_e_sess) <= 6.0:
            technical_alerts.append(
                {
                    "session_id": sid,
                    "session_date": session_row["session_date"],
                    "exercise_id": session_row["modality"],
                    "exercise_name": session_row["title"] or MODALITY_LABELS.get(session_row["modality"], session_row["modality"]),
                    "avg_p": float(avg_p_sess),
                    "avg_e": float(avg_e_sess),
                    "message": TECH_ALERT_MESSAGE,
                }
            )

    dist = session_row.get("distance_km")
    pace = session_row.get("pace_min_km")
    if pace is None and dist is not None and session_row.get("duration_min"):
        pace = compute_pace_min_km(dist, session_row["duration_min"])

    return {
        **session_row,
        "weather_rescheduled": bool(session_row.get("weather_rescheduled")),
        "modality_label": MODALITY_LABELS.get(session_row["modality"], session_row["modality"]),
        "pace_min_km": pace,
        "pace_label": format_pace_label(pace),
        "goal_5k_met": bool(session_row["modality"] == "corrida" and dist is not None and float(dist) >= RUNNING_GOAL_KM),
        "is_completed": _is_completed_session(session_row, len(sets)),
        "sets": sets,
        "exercise_mastery": exercise_mastery,
        "session_mastery": {
            "total_sets": len(sets),
            "total_reps": sum(int(s["reps"]) for s in sets),
            "total_volume": compute_sets_volume(sets),
            "avg_rpe_p": session_row.get("avg_rpe_p"),
            "avg_exec_e": session_row.get("avg_exec_e"),
            "has_real_progression": bool(real_progressions),
            "has_technical_alert": bool(technical_alerts),
            "real_progressions": real_progressions,
            "technical_alerts": technical_alerts,
        },
    }


def create_session(maestri_db: MaestriDB, data: dict[str, Any]) -> dict[str, Any]:
    modality = _validate_modality(data.get("modality"), default="calistenia")
    session_date = str(data.get("session_date") or _today_iso())[:10]
    template_id = data.get("template_id")
    duration_min = max(0.0, float(data.get("duration_min") or 0.0))
    distance_km = float(data["distance_km"]) if data.get("distance_km") is not None else None
    if distance_km is not None and distance_km < 0:
        raise ValueError("distance_km não pode ser negativo.")

    pace_min_km = data.get("pace_min_km")
    if pace_min_km is not None:
        pace_min_km = round(float(pace_min_km), 2)
    elif modality == "corrida" or (distance_km is not None and distance_km > 0):
        pace_min_km = compute_pace_min_km(distance_km, duration_min)

    weather_rescheduled = 1 if bool(data.get("weather_rescheduled")) else 0
    reschedule_note = str(data.get("reschedule_note") or "").strip()
    notes = str(data.get("notes") or "").strip()

    raw_sets = data.get("sets") or []
    if not isinstance(raw_sets, list):
        raise ValueError("sets deve ser uma lista.")

    avg_rpe_p = data.get("avg_rpe_p")
    if avg_rpe_p is None and data.get("rpe_p") is not None:
        avg_rpe_p = data.get("rpe_p")
    avg_exec_e = data.get("avg_exec_e")
    if avg_exec_e is None and data.get("exec_e") is not None:
        avg_exec_e = data.get("exec_e")

    if raw_sets:
        p_vals = [float(s.get("rpe_p") if s.get("rpe_p") is not None else 7.0) for s in raw_sets]
        e_vals = [float(s.get("exec_e") if s.get("exec_e") is not None else 8.0) for s in raw_sets]
        if avg_rpe_p is None:
            avg_rpe_p = round(sum(p_vals) / len(p_vals), 2)
        if avg_exec_e is None:
            avg_exec_e = round(sum(e_vals) / len(e_vals), 2)
    else:
        if avg_rpe_p is not None:
            avg_rpe_p = round(max(1.0, min(10.0, float(avg_rpe_p))), 2)
        if avg_exec_e is not None:
            avg_exec_e = round(max(1.0, min(10.0, float(avg_exec_e))), 2)

    title = str(data.get("title") or "").strip()
    if not title:
        if template_id:
            tpl = get_template(maestri_db, str(template_id))
            if tpl:
                title = tpl["name"]
        if not title:
            if modality == "corrida" and weather_rescheduled and not distance_km:
                title = "Corrida 5 km (Reagendada — Chuva)"
            elif modality == "corrida":
                title = f"Corrida {distance_km:.1f} km" if distance_km else "Corrida 5 km"
            else:
                title = MODALITY_LABELS.get(modality, modality.title())

    now = _now_iso()
    with maestri_db.connect() as conn:
        ex_rows = conn.execute("SELECT id, name FROM exercises").fetchall()
        ex_name_map = {r["id"]: r["name"] for r in ex_rows}

        cur = conn.execute(
            """
            INSERT INTO workout_sessions (
                session_date, modality, title, template_id, duration_min,
                distance_km, pace_min_km, avg_rpe_p, avg_exec_e,
                weather_rescheduled, reschedule_note, notes, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                session_date,
                modality,
                title,
                template_id,
                round(duration_min, 2),
                round(distance_km, 2) if distance_km is not None else None,
                pace_min_km,
                avg_rpe_p,
                avg_exec_e,
                weather_rescheduled,
                reschedule_note,
                notes,
                now,
            ),
        )
        session_id = int(cur.lastrowid)

        per_ex_counter: dict[str, int] = {}
        for st in raw_sets:
            eid = str(st.get("exercise_id") or "").strip()
            ename = str(st.get("exercise_name") or "").strip()
            if not eid and ename:
                eid = _slugify_id(ename, prefix="ex")
            if not eid:
                raise ValueError("Cada série precisa de exercise_id ou exercise_name.")
            if not ename:
                ename = ex_name_map.get(eid, eid.replace("_", " ").title())

            per_ex_counter[eid] = per_ex_counter.get(eid, 0) + 1
            set_number = int(st.get("set_number") or per_ex_counter[eid])
            reps = max(0, int(st.get("reps") or 0))
            load_kg = max(0.0, float(st.get("load_kg") or 0.0))
            rpe_p = round(max(1.0, min(10.0, float(st.get("rpe_p") if st.get("rpe_p") is not None else 7.0))), 2)
            exec_e = round(max(1.0, min(10.0, float(st.get("exec_e") if st.get("exec_e") is not None else 8.0))), 2)
            st_notes = str(st.get("notes") or "").strip()

            conn.execute(
                """
                INSERT INTO workout_sets (
                    session_id, exercise_id, exercise_name, set_number,
                    reps, load_kg, rpe_p, exec_e, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (session_id, eid, ename, set_number, reps, load_kg, rpe_p, exec_e, st_notes),
            )

        row = conn.execute("SELECT * FROM workout_sessions WHERE id = ?", (session_id,)).fetchone()
        return _enrich_session(conn, dict(row))


def get_session(maestri_db: MaestriDB, session_id: int) -> dict[str, Any] | None:
    with maestri_db.connect() as conn:
        row = conn.execute("SELECT * FROM workout_sessions WHERE id = ?", (session_id,)).fetchone()
        if not row:
            return None
        return _enrich_session(conn, dict(row))


def update_session(
    maestri_db: MaestriDB,
    session_id: int,
    updates: dict[str, Any],
) -> dict[str, Any] | None:
    """Atualiza metadados de uma sessão (título, data, duração, distância, notas, chuva, P/E)."""
    with maestri_db.connect() as conn:
        existing = conn.execute("SELECT * FROM workout_sessions WHERE id = ?", (session_id,)).fetchone()
        if not existing:
            return None
        ex = dict(existing)

        new_title = str(updates.get("title", ex["title"])).strip()
        new_date = str(updates.get("session_date", ex["session_date"]))[:10]
        new_modality = _validate_modality(updates.get("modality", ex["modality"]))
        new_duration = max(0.0, float(updates["duration_min"])) if updates.get("duration_min") is not None else float(ex["duration_min"] or 0.0)
        new_distance = (
            max(0.0, float(updates["distance_km"]))
            if updates.get("distance_km") is not None
            else ex["distance_km"]
        )
        new_pace = ex["pace_min_km"]
        if updates.get("pace_min_km") is not None:
            new_pace = round(float(updates["pace_min_km"]), 2)
        elif new_modality == "corrida" and new_distance and new_duration > 0:
            new_pace = compute_pace_min_km(new_distance, new_duration)

        new_p = (
            round(max(1.0, min(10.0, float(updates["avg_rpe_p"]))), 2)
            if updates.get("avg_rpe_p") is not None
            else ex["avg_rpe_p"]
        )
        new_e = (
            round(max(1.0, min(10.0, float(updates["avg_exec_e"]))), 2)
            if updates.get("avg_exec_e") is not None
            else ex["avg_exec_e"]
        )
        new_rain = (
            (1 if bool(updates["weather_rescheduled"]) else 0)
            if updates.get("weather_rescheduled") is not None
            else int(ex["weather_rescheduled"] or 0)
        )
        new_resched_note = (
            str(updates["reschedule_note"]).strip()
            if updates.get("reschedule_note") is not None
            else (ex["reschedule_note"] or "")
        )
        new_notes = (
            str(updates["notes"]).strip()
            if updates.get("notes") is not None
            else (ex["notes"] or "")
        )

        conn.execute(
            """
            UPDATE workout_sessions
            SET session_date = ?, modality = ?, title = ?, duration_min = ?,
                distance_km = ?, pace_min_km = ?, avg_rpe_p = ?, avg_exec_e = ?,
                weather_rescheduled = ?, reschedule_note = ?, notes = ?
            WHERE id = ?
            """,
            (
                new_date,
                new_modality,
                new_title,
                round(new_duration, 1),
                round(new_distance, 2) if new_distance is not None else None,
                new_pace,
                new_p,
                new_e,
                new_rain,
                new_resched_note,
                new_notes,
                session_id,
            ),
        )
        row = conn.execute("SELECT * FROM workout_sessions WHERE id = ?", (session_id,)).fetchone()
        return _enrich_session(conn, dict(row))


def list_sessions(
    maestri_db: MaestriDB,
    limit: int = 50,
    modality: str | None = None,
) -> list[dict[str, Any]]:
    lim = max(1, min(500, int(limit)))
    with maestri_db.connect() as conn:
        if modality and modality.strip().lower() not in ("", "all"):
            mod = _validate_modality(modality)
            rows = conn.execute(
                """
                SELECT * FROM workout_sessions
                WHERE modality = ?
                ORDER BY session_date DESC, id DESC
                LIMIT ?
                """,
                (mod, lim),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT * FROM workout_sessions
                ORDER BY session_date DESC, id DESC
                LIMIT ?
                """,
                (lim,),
            ).fetchall()
        return [_enrich_session(conn, dict(r)) for r in rows]


def delete_session(maestri_db: MaestriDB, session_id: int) -> bool:
    with maestri_db.connect() as conn:
        cur = conn.execute("DELETE FROM workout_sessions WHERE id = ?", (session_id,))
    return cur.rowcount > 0


# ---------- Exercise History, PRs & Ghost Last Session ----------


def get_exercise_history(maestri_db: MaestriDB, exercise_id: str) -> dict[str, Any]:
    """
    Retorna histórico cronológico por exercício para gráficos (data, total_reps, volume, avg_e, avg_p),
    PRs (max_reps, max_volume, best_e), séries da última sessão (ghost_last_session) e resumo de maestria.
    """
    with maestri_db.connect() as conn:
        ex_row = conn.execute("SELECT * FROM exercises WHERE id = ?", (exercise_id,)).fetchone()
        exercise = dict(ex_row) if ex_row else None

        rows = conn.execute(
            """
            SELECT ws.id AS session_id, ws.session_date, ws.title AS session_title,
                   st.id, st.exercise_id, st.exercise_name, st.set_number,
                   st.reps, st.load_kg, st.rpe_p, st.exec_e, st.notes
            FROM workout_sets st
            JOIN workout_sessions ws ON ws.id = st.session_id
            WHERE st.exercise_id = ?
            ORDER BY ws.session_date ASC, ws.id ASC, st.set_number ASC, st.id ASC
            """,
            (exercise_id,),
        ).fetchall()

    if exercise is None and rows:
        exercise = {
            "id": exercise_id,
            "name": rows[-1]["exercise_name"],
            "modality": "calistenia",
            "muscle_group": "",
            "default_sets": 3,
            "default_reps": 10,
            "default_rest_sec": 90,
            "notes": "",
        }

    # Agrupa cronologicamente por sessão
    sessions_order: list[int] = []
    by_session: dict[int, dict[str, Any]] = {}
    for r in rows:
        sid = int(r["session_id"])
        if sid not in by_session:
            sessions_order.append(sid)
            by_session[sid] = {
                "session_id": sid,
                "date": r["session_date"],
                "session_title": r["session_title"],
                "sets": [],
            }
        by_session[sid]["sets"].append(
            {
                "id": r["id"],
                "session_id": sid,
                "session_date": r["session_date"],
                "exercise_id": r["exercise_id"],
                "exercise_name": r["exercise_name"],
                "set_number": r["set_number"],
                "reps": r["reps"],
                "load_kg": r["load_kg"],
                "rpe_p": r["rpe_p"],
                "exec_e": r["exec_e"],
                "notes": r["notes"],
            }
        )

    history: list[dict[str, Any]] = []
    prev_sets: list[dict[str, Any]] | None = None
    pr_max_reps = 0
    pr_max_volume = 0.0
    pr_best_e = 0.0
    pr_max_total_reps = 0
    pr_max_load_kg = 0.0
    real_prog_count = 0
    tech_alert_count = 0
    last_alert_message: str | None = None

    for sid in sessions_order:
        entry = by_session[sid]
        cur_sets = entry["sets"]
        ev = evaluate_exercise_mastery(cur_sets, prev_sets)

        if ev["max_reps"] > pr_max_reps:
            pr_max_reps = ev["max_reps"]
        if ev["volume"] > pr_max_volume:
            pr_max_volume = ev["volume"]
        if ev["best_e"] is not None and ev["best_e"] > pr_best_e:
            pr_best_e = ev["best_e"]
        if ev["total_reps"] > pr_max_total_reps:
            pr_max_total_reps = ev["total_reps"]
        if ev["max_load_kg"] > pr_max_load_kg:
            pr_max_load_kg = ev["max_load_kg"]

        if ev["real_progression"]:
            real_prog_count += 1
        if ev["technical_alert"]:
            tech_alert_count += 1
            last_alert_message = ev["alert_message"]

        history.append(
            {
                "session_id": sid,
                "date": entry["date"],
                "session_title": entry["session_title"],
                "sets_count": ev["sets_count"],
                "total_reps": ev["total_reps"],
                "max_reps": ev["max_reps"],
                "max_load_kg": ev["max_load_kg"],
                "volume": ev["volume"],
                "avg_e": ev["avg_e"],
                "avg_p": ev["avg_p"],
                "best_e": ev["best_e"],
                "mastery_score": ev["mastery_score"],
                "real_progression": ev["real_progression"],
                "progression_reason": ev["progression_reason"],
                "technical_alert": ev["technical_alert"],
                "alert_message": ev["alert_message"],
                "sets": cur_sets,
            }
        )
        prev_sets = cur_sets

    ghost_last_session = history[-1]["sets"] if history else []
    latest = history[-1] if history else None

    if not latest:
        trend_status = "sem_dados"
    elif latest["technical_alert"]:
        trend_status = "alerta_tecnico"
    elif latest["real_progression"]:
        trend_status = "progressao_real"
    elif latest["avg_e"] is not None and latest["avg_e"] >= 8.0:
        trend_status = "consolidado"
    else:
        trend_status = "em_ajuste"

    return {
        "exercise": exercise,
        "history": history,
        "pr": {
            "max_reps": pr_max_reps,
            "max_volume": round(pr_max_volume, 2),
            "best_e": round(pr_best_e, 2),
            "max_total_reps": pr_max_total_reps,
            "max_load_kg": round(pr_max_load_kg, 2),
        },
        "ghost_last_session": ghost_last_session,
        "mastery_summary": {
            "sessions_count": len(history),
            "real_progressions_count": real_prog_count,
            "technical_alerts_count": tech_alert_count,
            "latest_avg_e": latest["avg_e"] if latest else None,
            "latest_avg_p": latest["avg_p"] if latest else None,
            "latest_mastery_score": latest["mastery_score"] if latest else 0.0,
            "trend_status": trend_status,
            "last_alert_message": last_alert_message,
        },
    }


# ---------- Weekly Cross-Dashboard ----------


def _compute_weekly_streak(all_sessions: list[dict[str, Any]], ref_date: date) -> tuple[int, bool, bool]:
    """
    Calcula o streak semanal (semanas ISO consecutivas com >= 1 treino OU >= 1 reagendamento de chuva).
    Retorna (streak_weeks, current_week_active, rain_protected_streak).
    """
    active_weeks: set[tuple[int, int]] = set()
    completed_weeks: set[tuple[int, int]] = set()
    rain_weeks: set[tuple[int, int]] = set()

    for s in all_sessions:
        d = _parse_iso_date(s.get("session_date"))
        iso = d.isocalendar()
        wk = (iso.year, iso.week)
        active_weeks.add(wk)
        if s.get("weather_rescheduled"):
            rain_weeks.add(wk)
        if _is_completed_session(s, int(s.get("sets_count") or 0)):
            completed_weeks.add(wk)

    cur_monday = ref_date - timedelta(days=ref_date.weekday())
    cur_iso = cur_monday.isocalendar()
    cur_wk = (cur_iso.year, cur_iso.week)
    current_week_active = cur_wk in active_weeks

    # Se a semana atual ainda não tem treino, começa contagem da semana anterior para não zerar na segunda-feira
    probe_monday = cur_monday if current_week_active else (cur_monday - timedelta(days=7))
    streak = 0
    rain_protected = False

    while True:
        iso = probe_monday.isocalendar()
        wk = (iso.year, iso.week)
        if wk in active_weeks:
            streak += 1
            if wk in rain_weeks and wk not in completed_weeks:
                rain_protected = True
            probe_monday -= timedelta(days=7)
        else:
            break

    return streak, current_week_active, rain_protected


def _compute_diet_adherence_7d(conn: Any, start_date_str: str, end_date_str: str) -> tuple[float, int]:
    """Calcula a adesão média (%) da dieta nos últimos 7 dias a partir de `daily_meal_logs`."""
    base_meals = conn.execute(
        """
        SELECT DISTINCT meal_key FROM meal_plan_items
        WHERE enabled = 1 AND is_extra = 0
        """
    ).fetchall()
    expected_per_day = max(1, len(base_meals))
    valid_keys = {r["meal_key"] for r in base_meals}

    logs = conn.execute(
        """
        SELECT log_date, meal_key, completed
        FROM daily_meal_logs
        WHERE log_date >= ? AND log_date <= ?
        """,
        (start_date_str, end_date_str),
    ).fetchall()

    if not logs:
        return 0.0, 0

    by_day: dict[str, int] = {}
    for row in logs:
        d = row["log_date"]
        by_day.setdefault(d, 0)
        if row["completed"] and (not valid_keys or row["meal_key"] in valid_keys):
            by_day[d] += 1

    day_pcts = [min(100.0, (completed / expected_per_day) * 100.0) for completed in by_day.values()]
    avg_pct = round(sum(day_pcts) / len(day_pcts), 1)
    return avg_pct, len(by_day)


def get_weekly_cross_dashboard(
    base_db: Database,
    maestri_db: MaestriDB,
    ref_date_str: str | None = None,
) -> dict[str, Any]:
    """
    Cruzamento Semanal (7 dias):
    - Treinos concluídos 7d por modalidade
    - Streak semanal (preservado quando houver `weather_rescheduled`)
    - Adesão média da dieta 7d (%) lendo `daily_meal_logs`
    - Peso ativo 7d e EMA da balança (via `resolve_active_weight`)
    - Progressões reais e alertas técnicos da semana
    """
    ref_date = _parse_iso_date(ref_date_str)
    start_date = ref_date - timedelta(days=6)
    start_str = start_date.isoformat()
    end_str = ref_date.isoformat()

    with maestri_db.connect() as conn:
        recent_rows = conn.execute(
            """
            SELECT * FROM workout_sessions
            WHERE session_date >= ? AND session_date <= ?
            ORDER BY session_date DESC, id DESC
            """,
            (start_str, end_str),
        ).fetchall()
        enriched_7d = [_enrich_session(conn, dict(r)) for r in recent_rows]

        all_rows = conn.execute(
            """
            SELECT ws.id, ws.session_date, ws.duration_min, ws.distance_km, ws.weather_rescheduled,
                   (SELECT COUNT(*) FROM workout_sets st WHERE st.session_id = ws.id) AS sets_count
            FROM workout_sessions ws
            ORDER BY ws.session_date DESC, ws.id DESC
            """
        ).fetchall()
        all_sessions = [dict(r) for r in all_rows]

        diet_adherence_pct, diet_logged_days = _compute_diet_adherence_7d(conn, start_str, end_str)

    by_modality = {"calistenia": 0, "corrida": 0, "futebol": 0}
    rain_rescheduled_count = 0
    running_7d_km = 0.0
    total_duration_7d_min = 0.0
    real_progressions: list[dict[str, Any]] = []
    technical_alerts: list[dict[str, Any]] = []

    for sess in enriched_7d:
        if sess["weather_rescheduled"]:
            rain_rescheduled_count += 1
        if sess["is_completed"]:
            mod = sess["modality"]
            if mod in by_modality:
                by_modality[mod] += 1
            total_duration_7d_min += float(sess.get("duration_min") or 0.0)
            if mod == "corrida" and sess.get("distance_km"):
                running_7d_km += float(sess["distance_km"])
        real_progressions.extend(sess["session_mastery"]["real_progressions"])
        technical_alerts.extend(sess["session_mastery"]["technical_alerts"])

    workouts_7d = sum(by_modality.values())
    streak_weeks, current_week_active, rain_protected_streak = _compute_weekly_streak(all_sessions, ref_date)

    weight_info = resolve_active_weight(base_db, maestri_db)
    candidates = weight_info.get("candidates") or {}
    active_w = weight_info.get("active_weight_kg")
    weight_7d_kg = candidates.get("norm_7d") if candidates.get("norm_7d") is not None else active_w
    weight_ema_kg = candidates.get("ema_02") if candidates.get("ema_02") is not None else active_w
    weight_delta_7d = weight_info.get("scale_weekly_delta_kg")

    return {
        "window": {"start_date": start_str, "end_date": end_str},
        "workouts_7d": workouts_7d,
        "workouts_by_modality": by_modality,
        "running_7d_km": round(running_7d_km, 2),
        "running_goal_km": RUNNING_GOAL_KM,
        "total_duration_7d_min": round(total_duration_7d_min, 1),
        "streak_weeks": streak_weeks,
        "current_week_active": current_week_active,
        "rain_protected_streak": rain_protected_streak,
        "rain_rescheduled_count": rain_rescheduled_count,
        "diet_adherence_7d_pct": diet_adherence_pct,
        "diet_logged_days_7d": diet_logged_days,
        "active_weight_kg": active_w,
        "weight_source": weight_info.get("selected_source"),
        "weight_7d_kg": weight_7d_kg,
        "weight_ema_kg": weight_ema_kg,
        "weight_delta_7d": weight_delta_7d,
        "real_progressions": real_progressions,
        "technical_alerts": technical_alerts,
    }
