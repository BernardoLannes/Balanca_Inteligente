from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
import re
from typing import Any
import unicodedata

from app.biometrics import resolve_active_weight
from app.database import Database
from app.maestri_db import MaestriDB


VALID_MODALITIES: tuple[str, ...] = (
    "calistenia",
    "corrida",
    "futebol",
    "mobilidade",
    "circuito_chuva",
)

MODALITY_LABELS: dict[str, str] = {
    "calistenia": "Calistenia",
    "corrida": "Corrida",
    "futebol": "Futebol",
    "mobilidade": "Mobilidade / Pré-Hab",
    "circuito_chuva": "Circuito Dia de Chuva",
}

VALID_EXERCISE_STATUSES: tuple[str, ...] = (
    "bloqueado_meta_futura",
    "desbloqueado",
    "em_progresso",
    "dominado",
)

VALID_BAND_MODES: tuple[str, ...] = ("nenhum", "assistencia", "resistencia")
VALID_BAND_USAGES: tuple[str, ...] = ("nenhum", "assistencia", "resistencia", "ambos", "obrigatorio")
VALID_METRIC_TYPES: tuple[str, ...] = ("reps", "tempo_seg", "distancia_km")

SKILL_TREE_ORDER: tuple[tuple[str, str], ...] = (
    ("pullup", "Puxada Vertical (Barra Fixa & Muscle-Up)"),
    ("front_lever", "Puxada Horizontal & Front Lever"),
    ("pushup_planche", "Empurrada Horizontal & Planche"),
    ("handstand", "Empurrada Vertical & Handstand"),
    ("dips", "Mergulhos (Dips) & Tríceps"),
    ("squat_pistol", "Inferiores — Joelho & Pistol Squat"),
    ("hinge_posterior", "Inferiores — Cadeia Posterior & Panturrilha"),
    ("core_lsit_flag", "Core, L-Sit & Dragon/Human Flag"),
    ("prehab_cardio", "Pré-Hab, Mobilidade & Cardio"),
)
SKILL_TREE_LABELS: dict[str, str] = dict(SKILL_TREE_ORDER)

TECH_ALERT_MESSAGE = "Sobrecarga com perda técnica — consolidar execução antes de subir reps"
RUNNING_GOAL_KM = 5.0


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _today_iso() -> str:
    return datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d")


def _normalize_search(text: str | None) -> str:
    norm = unicodedata.normalize("NFKD", str(text or ""))
    return norm.encode("ascii", "ignore").decode("ascii").strip().lower()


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


def _validate_status(status: str | None) -> str:
    s = (status or "").strip().lower()
    if s not in VALID_EXERCISE_STATUSES:
        raise ValueError(f"Status inválido: {status}. Use: {', '.join(VALID_EXERCISE_STATUSES)}")
    return s


def _validate_band_mode(band_mode: str | None, default: str = "nenhum") -> str:
    bm = (band_mode or default).strip().lower()
    if bm not in VALID_BAND_MODES:
        raise ValueError(f"band_mode inválido: {band_mode}. Use: {', '.join(VALID_BAND_MODES)}")
    return bm


def _parse_json_list(raw: Any) -> list[str]:
    if isinstance(raw, list):
        return [str(x).strip() for x in raw if str(x).strip()]
    if not raw:
        return []
    try:
        parsed = json.loads(str(raw))
        if isinstance(parsed, list):
            return [str(x).strip() for x in parsed if str(x).strip()]
    except Exception:
        pass
    return []


# ---------- Pure Deterministic Maestri Engine (Exported for Unit Tests) ----------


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


def compute_effective_load_kg(
    bodyweight_kg: float,
    extra_load_kg: float = 0.0,
    band_mode: str = "nenhum",
    band_min_kg: float = 0.0,
    band_max_kg: float = 0.0,
) -> float:
    """
    Calcula carga efetiva da série considerando peso corporal, carga extra e elastic band:
      - nenhum: bodyweight_kg + extra_load_kg
      - assistencia: max(0.0, bodyweight_kg - avg_band)
      - resistencia: bodyweight_kg + extra_load_kg + avg_band
    """
    bw = max(0.0, float(bodyweight_kg or 0.0))
    extra = max(0.0, float(extra_load_kg or 0.0))
    bmin = max(0.0, float(band_min_kg or 0.0))
    bmax = max(0.0, float(band_max_kg or 0.0))
    avg_band = (bmin + bmax) / 2.0
    mode = (band_mode or "nenhum").strip().lower()

    if mode == "assistencia":
        return round(max(0.0, bw - avg_band), 2)
    if mode == "resistencia":
        return round(bw + extra + avg_band, 2)
    return round(bw + extra, 2)


def classify_set_pe(rpe_p: float, exec_e: float) -> dict[str, str]:
    """
    Classifica uma série na matriz Maestri P (RPE) x E (Execução):
      - E >= 8 e 7 <= P <= 9 -> zona_maestri (ok)
      - E >= 9 e P <= 6 -> pronto_evoluir (info)
      - P >= 9 e E <= 6 -> alerta_tecnico (err)
      - outros -> controle ('')
    """
    p = float(rpe_p)
    e = float(exec_e)
    if e >= 8.0 and 7.0 <= p <= 9.0:
        return {"zone": "zona_maestri", "label": "Zona Ótima", "badge": "ok"}
    if e >= 9.0 and p <= 6.0:
        return {"zone": "pronto_evoluir", "label": "Pronto para Evoluir", "badge": "info"}
    if p >= 9.0 and e <= 6.0:
        return {"zone": "alerta_tecnico", "label": "Alerta Técnico", "badge": "err"}
    return {"zone": "controle", "label": "Estímulo Controlado", "badge": ""}


def parse_mastery_criteria(criteria_str: str | None) -> tuple[int, int, float]:
    """
    Extrai `(req_sets, req_target, req_e)` de critérios de maestria:
      - '3x10 E>=8' -> (3, 10, 8.0)
      - '4x15s E>=8' -> (4, 15, 8.0)
      - '3x45s E>=9' -> (3, 45, 9.0)
      - '3x6 (5s) E>=8' -> (3, 6, 8.0)
      - '3x8/lado E>=8' -> (3, 8, 8.0)
    """
    text = str(criteria_str or "").strip()
    req_sets = 3
    req_target = 10
    req_e = 8.0

    m_sets = re.search(r"(\d+)\s*[xX×]\s*(\d+)", text)
    if m_sets:
        req_sets = max(1, int(m_sets.group(1)))
        req_target = max(1, int(m_sets.group(2)))

    m_e = re.search(r"E\s*(?:>=|≥)\s*(\d+(?:\.\d+)?)", text, flags=re.IGNORECASE)
    if m_e:
        req_e = float(m_e.group(1))

    return req_sets, req_target, req_e


def _set_rep_value(s: dict[str, Any]) -> int:
    ros = s.get("reps_or_sec")
    rep = s.get("reps")
    if ros is not None and int(ros) > 0:
        return int(ros)
    if rep is not None and int(rep) > 0:
        return int(rep)
    return 0


def _set_extra_load(s: dict[str, Any]) -> float:
    ex_load = s.get("extra_load_kg")
    if ex_load is not None and float(ex_load) > 0:
        return max(0.0, float(ex_load))
    return max(0.0, float(s.get("load_kg") or 0.0))


def compute_sets_volume(sets: list[dict[str, Any]]) -> float:
    """
    Volume efetivo de calistenia:
    - Com peso corporal puro (extra_load == 0): equivale ao total de reps/segundos.
    - Com carga extra (extra_load > 0): reps_or_sec * (1 + extra_load), garantindo crescimento monotônico.
    """
    total = 0.0
    for s in sets:
        reps = _set_rep_value(s)
        load = _set_extra_load(s)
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
            "pe_zone": "controle",
            "pe_classification": classify_set_pe(7.0, 7.0),
            "real_progression": False,
            "progression_reason": None,
            "technical_alert": False,
            "alert_message": None,
            "delta_reps": None,
            "delta_max_reps": None,
            "delta_volume": None,
        }

    reps_list = [_set_rep_value(s) for s in sets]
    loads_list = [_set_extra_load(s) for s in sets]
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
    pe_cls = classify_set_pe(avg_p, avg_e)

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
        prev_reps_list = [_set_rep_value(s) for s in prev_sets]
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
        "pe_zone": pe_cls["zone"],
        "pe_classification": pe_cls,
        "real_progression": real_progression,
        "progression_reason": progression_reason,
        "technical_alert": technical_alert,
        "alert_message": alert_message,
        "delta_reps": delta_reps,
        "delta_max_reps": delta_max_reps,
        "delta_volume": delta_volume,
    }


def evaluate_mastery_gate(maestri_db: MaestriDB, exercise_id: str) -> dict[str, Any]:
    """
    Portão de Maestria (2 sessões consecutivas):
    Verifica as últimas sessões consecutivas do exercício; se pelo menos 2 sessões
    consecutivas atingirem `sets >= req_sets`, média ou mínimo de `reps_or_sec >= req_target`
    e `avg_E >= max(8.0, req_e)`, promove `exercise.status = 'dominado'` e, se houver
    `next_exercise_id` com status `'bloqueado_meta_futura'`, desbloqueia para `'desbloqueado'`.
    """
    with maestri_db.connect() as conn:
        ex_row = conn.execute("SELECT * FROM exercises WHERE id = ?", (exercise_id,)).fetchone()
        if not ex_row:
            return {
                "mastered": False,
                "newly_mastered": False,
                "unlocked_next_id": None,
                "consecutive_qualifying": 0,
            }
        ex = dict(ex_row)
        criteria_raw = str(ex.get("mastery_criteria") or "")

        # Exercícios puramente descritivos de cardio sem padrão NxM não disparam gate de séries
        if criteria_raw and not re.search(r"\d+\s*[xX×]\s*\d+", criteria_raw):
            return {
                "mastered": False,
                "newly_mastered": False,
                "unlocked_next_id": None,
                "consecutive_qualifying": 0,
            }

        req_sets, req_target, parsed_e = parse_mastery_criteria(criteria_raw)
        req_e = max(8.0, parsed_e)

        sess_rows = conn.execute(
            """
            SELECT ws.id AS session_id, ws.session_date
            FROM workout_sessions ws
            JOIN workout_sets st ON st.session_id = ws.id
            WHERE st.exercise_id = ?
            GROUP BY ws.id
            ORDER BY ws.session_date DESC, ws.id DESC
            LIMIT 10
            """,
            (exercise_id,),
        ).fetchall()

        consecutive = 0
        for srow in sess_rows:
            st_rows = conn.execute(
                """
                SELECT reps, reps_or_sec, rpe_p, exec_e
                FROM workout_sets
                WHERE session_id = ? AND exercise_id = ?
                """,
                (srow["session_id"], exercise_id),
            ).fetchall()
            if not st_rows:
                break

            sets_dicts = [dict(r) for r in st_rows]
            vals = [_set_rep_value(s) for s in sets_dicts]
            e_vals = [float(s.get("exec_e") if s.get("exec_e") is not None else 8.0) for s in sets_dicts]
            p_vals = [float(s.get("rpe_p") if s.get("rpe_p") is not None else 7.0) for s in sets_dicts]

            sets_ok = len(sets_dicts) >= req_sets
            avg_val = sum(vals) / len(vals)
            min_val = min(vals)
            target_ok = (avg_val >= req_target) or (min_val >= req_target)
            avg_e = sum(e_vals) / len(e_vals)
            e_ok = avg_e >= req_e
            no_tech_alert = not any(p >= 9.0 and e <= 6.0 for p, e in zip(p_vals, e_vals))

            if sets_ok and target_ok and e_ok and no_tech_alert:
                consecutive += 1
            else:
                break

        mastered = consecutive >= 2
        newly_mastered = False
        unlocked_next_id: str | None = None

        if mastered:
            if ex.get("status") != "dominado":
                conn.execute("UPDATE exercises SET status = 'dominado' WHERE id = ?", (exercise_id,))
                newly_mastered = True

            next_id = ex.get("next_exercise_id")
            if next_id:
                next_row = conn.execute(
                    "SELECT id, status FROM exercises WHERE id = ?",
                    (next_id,),
                ).fetchone()
                if next_row and next_row["status"] == "bloqueado_meta_futura":
                    conn.execute(
                        "UPDATE exercises SET status = 'desbloqueado' WHERE id = ?",
                        (next_id,),
                    )
                    unlocked_next_id = str(next_id)

    return {
        "mastered": mastered,
        "newly_mastered": newly_mastered,
        "unlocked_next_id": unlocked_next_id,
        "consecutive_qualifying": consecutive,
        "required_sets": req_sets,
        "required_target": req_target,
        "required_e": req_e,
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


# ---------- CRUD: Equipment ----------


def _hydrate_equipment(row: dict[str, Any]) -> dict[str, Any]:
    bmin = round(float(row.get("band_tension_min_kg") or 0.0), 2)
    bmax = round(float(row.get("band_tension_max_kg") or 0.0), 2)
    return {
        "id": row["id"],
        "name": row["name"],
        "category": row.get("category") or "peso_corporal",
        "band_tension_min_kg": bmin,
        "band_tension_max_kg": bmax,
        "band_tension_avg_kg": round((bmin + bmax) / 2.0, 2),
        "band_color": row.get("band_color") or "",
        "available": bool(row.get("available", 1)),
    }


def list_equipment(
    maestri_db: MaestriDB,
    category: str | None = None,
    only_available: bool = False,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if category and category.strip():
        clauses.append("category = ?")
        params.append(category.strip().lower())
    if only_available:
        clauses.append("available = 1")
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with maestri_db.connect() as conn:
        rows = conn.execute(
            f"SELECT * FROM equipment {where_sql} ORDER BY category ASC, band_tension_min_kg ASC, name ASC",
            params,
        ).fetchall()
    return [_hydrate_equipment(dict(r)) for r in rows]


def get_equipment(maestri_db: MaestriDB, eq_id: str) -> dict[str, Any] | None:
    with maestri_db.connect() as conn:
        row = conn.execute("SELECT * FROM equipment WHERE id = ?", (eq_id,)).fetchone()
    return _hydrate_equipment(dict(row)) if row else None


def create_equipment(maestri_db: MaestriDB, data: dict[str, Any]) -> dict[str, Any]:
    name = str(data.get("name") or "").strip()
    if not name:
        raise ValueError("Nome do equipamento é obrigatório.")
    category = str(data.get("category") or "band").strip().lower()
    bmin = max(0.0, float(data.get("band_tension_min_kg") or 0.0))
    bmax = max(bmin, float(data.get("band_tension_max_kg") if data.get("band_tension_max_kg") is not None else bmin))
    color = str(data.get("band_color") or "").strip()
    available = 1 if bool(data.get("available", True)) else 0
    eq_id = _slugify_id(str(data.get("id") or name), prefix="eq")

    with maestri_db.connect() as conn:
        if conn.execute("SELECT 1 FROM equipment WHERE id = ?", (eq_id,)).fetchone():
            suffix = 2
            while conn.execute("SELECT 1 FROM equipment WHERE id = ?", (f"{eq_id}_{suffix}",)).fetchone():
                suffix += 1
            eq_id = f"{eq_id}_{suffix}"

        conn.execute(
            """
            INSERT INTO equipment (
                id, name, category, band_tension_min_kg, band_tension_max_kg, band_color, available
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (eq_id, name, category, round(bmin, 2), round(bmax, 2), color, available),
        )
    return get_equipment(maestri_db, eq_id)  # type: ignore[return-value]


def update_equipment(maestri_db: MaestriDB, eq_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
    existing = get_equipment(maestri_db, eq_id)
    if not existing:
        return None

    allowed = {"name", "category", "band_tension_min_kg", "band_tension_max_kg", "band_color", "available"}
    clean: dict[str, Any] = {}
    for k, v in updates.items():
        if k not in allowed or v is None:
            continue
        if k == "name":
            v = str(v).strip()
            if not v:
                raise ValueError("Nome do equipamento não pode ficar vazio.")
        elif k == "category":
            v = str(v).strip().lower()
        elif k in ("band_tension_min_kg", "band_tension_max_kg"):
            v = round(max(0.0, float(v)), 2)
        elif k == "band_color":
            v = str(v).strip()
        elif k == "available":
            v = 1 if bool(v) else 0
        clean[k] = v

    if clean:
        sets_sql = ", ".join(f"{col} = ?" for col in clean.keys())
        vals = list(clean.values()) + [eq_id]
        with maestri_db.connect() as conn:
            conn.execute(f"UPDATE equipment SET {sets_sql} WHERE id = ?", vals)
    return get_equipment(maestri_db, eq_id)


# ---------- CRUD: Exercises 2.0 ----------


def _hydrate_exercise(row: dict[str, Any]) -> dict[str, Any]:
    primary = _parse_json_list(row.get("primary_muscles_json"))
    secondary = _parse_json_list(row.get("secondary_muscles_json"))
    equip_req = _parse_json_list(row.get("equipment_required_json"))
    muscle_group = row.get("muscle_group") or (" / ".join(primary) if primary else "")
    maestri_cues = row.get("maestri_cues") or row.get("notes") or ""
    return {
        "id": row["id"],
        "name": row["name"],
        "modality": row.get("modality") or "calistenia",
        "muscle_group": muscle_group,
        "pattern": row.get("pattern") or "puxada_vertical",
        "primary_muscles": primary,
        "secondary_muscles": secondary,
        "level": int(row.get("level") or 2),
        "metric_type": row.get("metric_type") or "reps",
        "equipment_required": equip_req,
        "band_usage": row.get("band_usage") or "nenhum",
        "band_anchor": row.get("band_anchor") or "nenhum",
        "progression_tree": row.get("progression_tree") or "pullup",
        "prev_exercise_id": row.get("prev_exercise_id"),
        "next_exercise_id": row.get("next_exercise_id"),
        "default_tempo": row.get("default_tempo") or "3-1-1-0",
        "mastery_criteria": row.get("mastery_criteria") or "3x10 E>=8",
        "maestri_cues": maestri_cues,
        "status": row.get("status") or "desbloqueado",
        "default_sets": int(row.get("default_sets") or 3),
        "default_reps": int(row.get("default_reps") or 10),
        "default_rest_sec": int(row.get("default_rest_sec") if row.get("default_rest_sec") is not None else 90),
        "notes": row.get("notes") or maestri_cues,
    }


def list_exercises(
    maestri_db: MaestriDB,
    modality: str | None = None,
    pattern: str | None = None,
    tree: str | None = None,
    level: int | None = None,
    status: str | None = None,
    q: str | None = None,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []

    if modality and modality.strip().lower() not in ("", "all"):
        clauses.append("modality = ?")
        params.append(_validate_modality(modality))
    if pattern and pattern.strip().lower() not in ("", "all"):
        clauses.append("LOWER(pattern) = ?")
        params.append(pattern.strip().lower())
    if tree and tree.strip().lower() not in ("", "all"):
        clauses.append("LOWER(progression_tree) = ?")
        params.append(tree.strip().lower())
    if level is not None:
        clauses.append("level = ?")
        params.append(int(level))
    if status and status.strip().lower() not in ("", "all"):
        clauses.append("status = ?")
        params.append(_validate_status(status))

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with maestri_db.connect() as conn:
        rows = conn.execute(
            f"SELECT * FROM exercises {where_sql} ORDER BY progression_tree ASC, level ASC, name ASC",
            params,
        ).fetchall()

    items = [_hydrate_exercise(dict(r)) for r in rows]

    if q and q.strip():
        needle = _normalize_search(q)
        filtered: list[dict[str, Any]] = []
        for ex in items:
            haystack = " ".join(
                [
                    ex["id"],
                    ex["name"],
                    ex["muscle_group"],
                    ex["pattern"],
                    ex["progression_tree"],
                    ex["maestri_cues"],
                    " ".join(ex["primary_muscles"]),
                    " ".join(ex["secondary_muscles"]),
                ]
            )
            if needle in _normalize_search(haystack):
                filtered.append(ex)
        return filtered

    return items


def get_exercise(maestri_db: MaestriDB, exercise_id: str) -> dict[str, Any] | None:
    with maestri_db.connect() as conn:
        row = conn.execute("SELECT * FROM exercises WHERE id = ?", (exercise_id,)).fetchone()
    return _hydrate_exercise(dict(row)) if row else None


def create_exercise(maestri_db: MaestriDB, data: dict[str, Any]) -> dict[str, Any]:
    name = str(data.get("name") or "").strip()
    if not name:
        raise ValueError("Nome do exercício é obrigatório.")
    modality = _validate_modality(data.get("modality"), default="calistenia")
    ex_id = _slugify_id(str(data.get("id") or name), prefix="ex")

    primary = _parse_json_list(data.get("primary_muscles"))
    secondary = _parse_json_list(data.get("secondary_muscles"))
    equip_req = _parse_json_list(data.get("equipment_required"))

    muscle_group = str(data.get("muscle_group") or "").strip()
    if not muscle_group and primary:
        muscle_group = " / ".join(primary)

    level = max(1, min(5, int(data.get("level") or 2)))
    metric_type = str(data.get("metric_type") or "reps").strip().lower()
    if metric_type not in VALID_METRIC_TYPES:
        raise ValueError(f"metric_type inválido: {metric_type}. Use: {', '.join(VALID_METRIC_TYPES)}")

    band_usage = str(data.get("band_usage") or "nenhum").strip().lower()
    if band_usage not in VALID_BAND_USAGES:
        raise ValueError(f"band_usage inválido: {band_usage}. Use: {', '.join(VALID_BAND_USAGES)}")

    default_status = "bloqueado_meta_futura" if level >= 4 else "desbloqueado"
    status = _validate_status(data.get("status") or default_status)

    cues = str(data.get("maestri_cues") or data.get("notes") or "").strip()
    notes = str(data.get("notes") or cues).strip()

    with maestri_db.connect() as conn:
        if conn.execute("SELECT 1 FROM exercises WHERE id = ?", (ex_id,)).fetchone():
            suffix = 2
            while conn.execute("SELECT 1 FROM exercises WHERE id = ?", (f"{ex_id}_{suffix}",)).fetchone():
                suffix += 1
            ex_id = f"{ex_id}_{suffix}"

        conn.execute(
            """
            INSERT INTO exercises (
                id, name, modality, muscle_group, pattern,
                primary_muscles_json, secondary_muscles_json, level, metric_type,
                equipment_required_json, band_usage, band_anchor, progression_tree,
                prev_exercise_id, next_exercise_id, default_tempo, mastery_criteria,
                maestri_cues, status, default_sets, default_reps, default_rest_sec, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ex_id,
                name,
                modality,
                muscle_group,
                str(data.get("pattern") or "puxada_vertical").strip().lower(),
                json.dumps(primary, ensure_ascii=False),
                json.dumps(secondary, ensure_ascii=False),
                level,
                metric_type,
                json.dumps(equip_req, ensure_ascii=False),
                band_usage,
                str(data.get("band_anchor") or "nenhum").strip().lower(),
                str(data.get("progression_tree") or "pullup").strip().lower(),
                str(data.get("prev_exercise_id")).strip() if data.get("prev_exercise_id") else None,
                str(data.get("next_exercise_id")).strip() if data.get("next_exercise_id") else None,
                str(data.get("default_tempo") or "3-1-1-0").strip(),
                str(data.get("mastery_criteria") or "3x10 E>=8").strip(),
                cues,
                status,
                max(1, int(data.get("default_sets") or 3)),
                max(1, int(data.get("default_reps") or 10)),
                max(0, int(data.get("default_rest_sec") if data.get("default_rest_sec") is not None else 90)),
                notes,
            ),
        )
    return get_exercise(maestri_db, ex_id)  # type: ignore[return-value]


def update_exercise(maestri_db: MaestriDB, exercise_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
    existing = get_exercise(maestri_db, exercise_id)
    if not existing:
        return None

    clean: dict[str, Any] = {}
    simple_str_cols = {
        "muscle_group", "pattern", "band_anchor", "progression_tree",
        "default_tempo", "mastery_criteria", "maestri_cues", "notes",
    }

    for k, v in updates.items():
        if k == "name" and v is not None:
            v = str(v).strip()
            if not v:
                raise ValueError("Nome do exercício não pode ficar vazio.")
            clean["name"] = v
        elif k == "modality" and v is not None:
            clean["modality"] = _validate_modality(v)
        elif k == "level" and v is not None:
            clean["level"] = max(1, min(5, int(v)))
        elif k == "metric_type" and v is not None:
            mt = str(v).strip().lower()
            if mt not in VALID_METRIC_TYPES:
                raise ValueError(f"metric_type inválido: {v}")
            clean["metric_type"] = mt
        elif k == "band_usage" and v is not None:
            bu = str(v).strip().lower()
            if bu not in VALID_BAND_USAGES:
                raise ValueError(f"band_usage inválido: {v}")
            clean["band_usage"] = bu
        elif k == "status" and v is not None:
            clean["status"] = _validate_status(v)
        elif k == "primary_muscles" and v is not None:
            pm = _parse_json_list(v)
            clean["primary_muscles_json"] = json.dumps(pm, ensure_ascii=False)
            if "muscle_group" not in updates and pm:
                clean["muscle_group"] = " / ".join(pm)
        elif k == "secondary_muscles" and v is not None:
            clean["secondary_muscles_json"] = json.dumps(_parse_json_list(v), ensure_ascii=False)
        elif k == "equipment_required" and v is not None:
            clean["equipment_required_json"] = json.dumps(_parse_json_list(v), ensure_ascii=False)
        elif k in ("prev_exercise_id", "next_exercise_id"):
            clean[k] = str(v).strip() if v else None
        elif k in ("default_sets", "default_reps") and v is not None:
            clean[k] = max(1, int(v))
        elif k == "default_rest_sec" and v is not None:
            clean[k] = max(0, int(v))
        elif k in simple_str_cols and v is not None:
            clean[k] = str(v).strip()

    if clean:
        sets_sql = ", ".join(f"{col} = ?" for col in clean.keys())
        vals = list(clean.values()) + [exercise_id]
        with maestri_db.connect() as conn:
            conn.execute(f"UPDATE exercises SET {sets_sql} WHERE id = ?", vals)
    return get_exercise(maestri_db, exercise_id)


def set_exercise_status(maestri_db: MaestriDB, ex_id: str, status: str) -> dict[str, Any] | None:
    clean_status = _validate_status(status)
    with maestri_db.connect() as conn:
        cur = conn.execute("UPDATE exercises SET status = ? WHERE id = ?", (clean_status, ex_id))
        if cur.rowcount == 0:
            return None
    return get_exercise(maestri_db, ex_id)


def delete_exercise(maestri_db: MaestriDB, exercise_id: str) -> bool:
    with maestri_db.connect() as conn:
        cur = conn.execute("DELETE FROM exercises WHERE id = ?", (exercise_id,))
    return cur.rowcount > 0


# ---------- CRUD: Workout Templates 2.0 ----------


def _hydrate_template(
    conn: Any,
    row: dict[str, Any],
    exercise_map: dict[str, dict[str, Any]],
    equipment_map: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    raw_ex_ids = _parse_json_list(row.get("exercise_ids_json"))
    recommended_modes = _parse_json_list(row.get("recommended_modes_json")) or ["qualquer"]

    te_rows = conn.execute(
        """
        SELECT * FROM template_exercises
        WHERE template_id = ?
        ORDER BY sort_order ASC, id ASC
        """,
        (row["id"],),
    ).fetchall()

    items: list[dict[str, Any]] = []
    if te_rows:
        for tr in te_rows:
            td = dict(tr)
            eid = str(td["exercise_id"])
            ex = exercise_map.get(eid)
            band_id = td.get("suggested_band_id")
            eq = equipment_map.get(band_id) if band_id else None
            items.append(
                {
                    "id": td["id"],
                    "sort_order": int(td.get("sort_order") or 0),
                    "exercise_id": eid,
                    "exercise_name": ex["name"] if ex else eid.replace("_", " ").title(),
                    "metric_type": ex["metric_type"] if ex else "reps",
                    "band_usage": ex["band_usage"] if ex else "nenhum",
                    "band_anchor": ex["band_anchor"] if ex else "nenhum",
                    "pattern": ex["pattern"] if ex else "",
                    "level": ex["level"] if ex else 2,
                    "default_tempo": ex["default_tempo"] if ex else "3-1-1-0",
                    "mastery_criteria": ex["mastery_criteria"] if ex else "3x10 E>=8",
                    "maestri_cues": ex["maestri_cues"] if ex else "",
                    "status": ex["status"] if ex else "desbloqueado",
                    "sets": int(td.get("sets") or 3),
                    "target_min": int(td.get("target_min") or 8),
                    "target_max": int(td.get("target_max") or 12),
                    "rest_sec": int(td.get("rest_sec") if td.get("rest_sec") is not None else 90),
                    "target_p": float(td.get("target_p") if td.get("target_p") is not None else 8.5),
                    "target_e": float(td.get("target_e") if td.get("target_e") is not None else 8.0),
                    "suggested_band_mode": td.get("suggested_band_mode") or "nenhum",
                    "suggested_band_id": band_id,
                    "suggested_band_name": eq["name"] if eq else None,
                    "notes": td.get("notes") or "",
                }
            )
        ex_ids = [it["exercise_id"] for it in items]
    else:
        ex_ids = raw_ex_ids
        for order_idx, eid in enumerate(ex_ids, start=1):
            ex = exercise_map.get(eid)
            rep_def = int(ex["default_reps"]) if ex else 10
            items.append(
                {
                    "id": None,
                    "sort_order": order_idx,
                    "exercise_id": eid,
                    "exercise_name": ex["name"] if ex else eid.replace("_", " ").title(),
                    "metric_type": ex["metric_type"] if ex else "reps",
                    "band_usage": ex["band_usage"] if ex else "nenhum",
                    "band_anchor": ex["band_anchor"] if ex else "nenhum",
                    "pattern": ex["pattern"] if ex else "",
                    "level": ex["level"] if ex else 2,
                    "default_tempo": ex["default_tempo"] if ex else "3-1-1-0",
                    "mastery_criteria": ex["mastery_criteria"] if ex else "3x10 E>=8",
                    "maestri_cues": ex["maestri_cues"] if ex else "",
                    "status": ex["status"] if ex else "desbloqueado",
                    "sets": int(ex["default_sets"]) if ex else 3,
                    "target_min": max(1, rep_def - 2),
                    "target_max": rep_def,
                    "rest_sec": int(ex["default_rest_sec"]) if ex else 90,
                    "target_p": 8.5,
                    "target_e": 8.0,
                    "suggested_band_mode": "nenhum",
                    "suggested_band_id": None,
                    "suggested_band_name": None,
                    "notes": ex["maestri_cues"] if ex else "",
                }
            )

    exercises = [exercise_map[eid] for eid in ex_ids if eid in exercise_map]
    return {
        "id": row["id"],
        "name": row["name"],
        "modality": row["modality"],
        "goal_tag": row.get("goal_tag") or "hipertrofia",
        "estimated_duration_min": int(row.get("estimated_duration_min") or 45),
        "recommended_modes": recommended_modes,
        "exercise_ids": ex_ids,
        "exercises": exercises,
        "items": items,
    }


def _save_template_exercises(
    conn: Any,
    template_id: str,
    items: list[dict[str, Any]] | None,
    exercise_ids: list[str],
    exercise_map: dict[str, dict[str, Any]],
) -> list[str]:
    conn.execute("DELETE FROM template_exercises WHERE template_id = ?", (template_id,))

    final_ids: list[str] = []
    if items:
        for idx, it in enumerate(items, start=1):
            eid = str(it.get("exercise_id") or "").strip()
            if not eid:
                continue
            ex = exercise_map.get(eid)
            def_sets = int(ex["default_sets"]) if ex else 3
            def_reps = int(ex["default_reps"]) if ex else 10
            def_rest = int(ex["default_rest_sec"]) if ex else 90

            sets_val = max(1, int(it.get("sets") or def_sets))
            tmin = max(1, int(it.get("target_min") if it.get("target_min") is not None else max(1, def_reps - 2)))
            tmax = max(tmin, int(it.get("target_max") if it.get("target_max") is not None else max(tmin, def_reps)))
            rest_sec = max(0, int(it.get("rest_sec") if it.get("rest_sec") is not None else def_rest))
            target_p = round(max(1.0, min(10.0, float(it.get("target_p") if it.get("target_p") is not None else 8.5))), 2)
            target_e = round(max(1.0, min(10.0, float(it.get("target_e") if it.get("target_e") is not None else 8.0))), 2)
            band_mode = _validate_band_mode(it.get("suggested_band_mode") or it.get("band_mode"), default="nenhum")
            band_id = str(it.get("suggested_band_id") or it.get("band_id") or "").strip() or None
            notes = str(it.get("notes") or "").strip()

            conn.execute(
                """
                INSERT INTO template_exercises (
                    template_id, sort_order, exercise_id, sets, target_min, target_max,
                    rest_sec, target_p, target_e, suggested_band_mode, suggested_band_id, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    template_id,
                    int(it.get("sort_order") or idx),
                    eid,
                    sets_val,
                    tmin,
                    tmax,
                    rest_sec,
                    target_p,
                    target_e,
                    band_mode,
                    band_id,
                    notes,
                ),
            )
            final_ids.append(eid)
    else:
        for idx, eid in enumerate(exercise_ids, start=1):
            ex = exercise_map.get(eid)
            def_sets = int(ex["default_sets"]) if ex else 3
            def_reps = int(ex["default_reps"]) if ex else 10
            def_rest = int(ex["default_rest_sec"]) if ex else 90
            conn.execute(
                """
                INSERT INTO template_exercises (
                    template_id, sort_order, exercise_id, sets, target_min, target_max,
                    rest_sec, target_p, target_e, suggested_band_mode, suggested_band_id, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    template_id,
                    idx,
                    eid,
                    def_sets,
                    max(1, def_reps - 2),
                    def_reps,
                    def_rest,
                    8.5,
                    8.0,
                    "nenhum",
                    None,
                    "",
                ),
            )
            final_ids.append(eid)

    return final_ids


def list_templates(maestri_db: MaestriDB, modality: str | None = None) -> list[dict[str, Any]]:
    ex_map = {ex["id"]: ex for ex in list_exercises(maestri_db)}
    eq_map = {eq["id"]: eq for eq in list_equipment(maestri_db)}
    with maestri_db.connect() as conn:
        if modality and modality.strip().lower() not in ("", "all"):
            mod = _validate_modality(modality)
            rows = conn.execute(
                "SELECT * FROM workout_templates WHERE modality = ? ORDER BY name ASC",
                (mod,),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM workout_templates ORDER BY modality ASC, name ASC").fetchall()
        return [_hydrate_template(conn, dict(r), ex_map, eq_map) for r in rows]


def get_template(maestri_db: MaestriDB, template_id: str) -> dict[str, Any] | None:
    ex_map = {ex["id"]: ex for ex in list_exercises(maestri_db)}
    eq_map = {eq["id"]: eq for eq in list_equipment(maestri_db)}
    with maestri_db.connect() as conn:
        row = conn.execute("SELECT * FROM workout_templates WHERE id = ?", (template_id,)).fetchone()
        return _hydrate_template(conn, dict(row), ex_map, eq_map) if row else None


def create_template(maestri_db: MaestriDB, data: dict[str, Any]) -> dict[str, Any]:
    name = str(data.get("name") or "").strip()
    if not name:
        raise ValueError("Nome do template é obrigatório.")
    modality = _validate_modality(data.get("modality"), default="calistenia")
    goal_tag = str(data.get("goal_tag") or "hipertrofia").strip().lower()
    est_dur = max(5, int(data.get("estimated_duration_min") or 45))
    rec_modes = _parse_json_list(data.get("recommended_modes")) or ["qualquer"]

    raw_items = data.get("items")
    if raw_items is not None and not isinstance(raw_items, list):
        raise ValueError("items deve ser uma lista.")
    raw_ids = data.get("exercise_ids") or []
    if not isinstance(raw_ids, list):
        raise ValueError("exercise_ids deve ser uma lista de IDs de exercícios.")
    ex_ids = [str(x).strip() for x in raw_ids if str(x).strip()]

    tpl_id = _slugify_id(str(data.get("id") or name), prefix="tpl")
    ex_map = {ex["id"]: ex for ex in list_exercises(maestri_db)}

    with maestri_db.connect() as conn:
        if conn.execute("SELECT 1 FROM workout_templates WHERE id = ?", (tpl_id,)).fetchone():
            suffix = 2
            while conn.execute("SELECT 1 FROM workout_templates WHERE id = ?", (f"{tpl_id}_{suffix}",)).fetchone():
                suffix += 1
            tpl_id = f"{tpl_id}_{suffix}"

        conn.execute(
            """
            INSERT INTO workout_templates (
                id, name, modality, exercise_ids_json, goal_tag, estimated_duration_min, recommended_modes_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                tpl_id,
                name,
                modality,
                json.dumps(ex_ids, ensure_ascii=False),
                goal_tag,
                est_dur,
                json.dumps(rec_modes, ensure_ascii=False),
            ),
        )
        final_ids = _save_template_exercises(conn, tpl_id, raw_items, ex_ids, ex_map)
        conn.execute(
            "UPDATE workout_templates SET exercise_ids_json = ? WHERE id = ?",
            (json.dumps(final_ids, ensure_ascii=False), tpl_id),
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
    goal_tag = str(updates.get("goal_tag", existing["goal_tag"])).strip().lower()
    est_dur = max(5, int(updates.get("estimated_duration_min", existing["estimated_duration_min"])))
    rec_modes = (
        _parse_json_list(updates["recommended_modes"])
        if updates.get("recommended_modes") is not None
        else existing["recommended_modes"]
    ) or ["qualquer"]

    has_items = "items" in updates and updates["items"] is not None
    has_ids = "exercise_ids" in updates and updates["exercise_ids"] is not None

    if has_items and not isinstance(updates["items"], list):
        raise ValueError("items deve ser uma lista.")
    if has_ids and not isinstance(updates["exercise_ids"], list):
        raise ValueError("exercise_ids deve ser uma lista.")

    ex_map = {ex["id"]: ex for ex in list_exercises(maestri_db)}

    with maestri_db.connect() as conn:
        final_ids = existing["exercise_ids"]
        if has_items or has_ids:
            clean_ids = [str(x).strip() for x in (updates.get("exercise_ids") or []) if str(x).strip()]
            final_ids = _save_template_exercises(
                conn,
                template_id,
                updates.get("items") if has_items else None,
                clean_ids,
                ex_map,
            )

        conn.execute(
            """
            UPDATE workout_templates
            SET name = ?, modality = ?, exercise_ids_json = ?,
                goal_tag = ?, estimated_duration_min = ?, recommended_modes_json = ?
            WHERE id = ?
            """,
            (
                name,
                modality,
                json.dumps(final_ids, ensure_ascii=False),
                goal_tag,
                est_dur,
                json.dumps(rec_modes, ensure_ascii=False),
                template_id,
            ),
        )
    return get_template(maestri_db, template_id)


def delete_template(maestri_db: MaestriDB, template_id: str) -> bool:
    with maestri_db.connect() as conn:
        cur = conn.execute("DELETE FROM workout_templates WHERE id = ?", (template_id,))
    return cur.rowcount > 0


# ---------- Sessions 2.0 & Mastery Enrichment ----------


def _load_equipment_map(conn: Any) -> dict[str, dict[str, Any]]:
    rows = conn.execute("SELECT * FROM equipment").fetchall()
    return {r["id"]: _hydrate_equipment(dict(r)) for r in rows}


def _enrich_set_row(
    st: dict[str, Any],
    equipment_map: dict[str, dict[str, Any]],
    session_date: str | None = None,
) -> dict[str, Any]:
    reps_or_sec = _set_rep_value(st)
    extra_load = _set_extra_load(st)
    band_id = st.get("band_id") or None
    band_mode = st.get("band_mode") or "nenhum"
    eq = equipment_map.get(band_id) if band_id else None
    rpe_p = float(st.get("rpe_p") if st.get("rpe_p") is not None else 7.0)
    exec_e = float(st.get("exec_e") if st.get("exec_e") is not None else 8.0)
    pe_cls = classify_set_pe(rpe_p, exec_e)

    out = {
        "id": st["id"],
        "session_id": st["session_id"],
        "exercise_id": st["exercise_id"],
        "exercise_name": st["exercise_name"],
        "set_number": st["set_number"],
        "reps": int(st.get("reps") or reps_or_sec),
        "reps_or_sec": reps_or_sec,
        "load_kg": extra_load,
        "extra_load_kg": extra_load,
        "band_id": band_id,
        "band_name": eq["name"] if eq else None,
        "band_mode": band_mode,
        "effective_load_kg": st.get("effective_load_kg"),
        "rpe_p": rpe_p,
        "exec_e": exec_e,
        "technical_failure": bool(st.get("technical_failure", 0)),
        "completed": bool(st.get("completed", 1)),
        "completed_at": st.get("completed_at"),
        "actual_rest_sec": st.get("actual_rest_sec"),
        "pe_zone": pe_cls["zone"],
        "pe_classification": pe_cls,
        "notes": st.get("notes") or "",
    }
    if session_date is not None:
        out["session_date"] = session_date
    return out


def _get_previous_sets_for_exercise(
    conn: Any,
    exercise_id: str,
    before_session_id: int,
    before_session_date: str,
    equipment_map: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Busca as séries da sessão imediatamente anterior do mesmo exercício (ghost previous session)."""
    eq_map = equipment_map if equipment_map is not None else _load_equipment_map(conn)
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
        SELECT * FROM workout_sets
        WHERE session_id = ? AND exercise_id = ?
        ORDER BY set_number ASC, id ASC
        """,
        (prev_row["session_id"], exercise_id),
    ).fetchall()
    return [_enrich_set_row(dict(r), eq_map, session_date=prev_row["session_date"]) for r in rows]


def _enrich_session(
    conn: Any,
    session_row: dict[str, Any],
    equipment_map: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    eq_map = equipment_map if equipment_map is not None else _load_equipment_map(conn)
    sid = int(session_row["id"])
    set_rows = conn.execute(
        """
        SELECT * FROM workout_sets
        WHERE session_id = ?
        ORDER BY id ASC, set_number ASC
        """,
        (sid,),
    ).fetchall()
    sets = [_enrich_set_row(dict(r), eq_map) for r in set_rows]

    cardio_row = conn.execute(
        "SELECT * FROM cardio_logs WHERE session_id = ? ORDER BY id DESC LIMIT 1",
        (sid,),
    ).fetchone()
    cardio_log = dict(cardio_row) if cardio_row else None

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
        prev_sets = _get_previous_sets_for_exercise(conn, eid, sid, session_row["session_date"], eq_map)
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
        "bodyweight_kg": session_row.get("bodyweight_kg"),
        "ai_debriefing": session_row.get("ai_debriefing") or "",
        "weather_rescheduled": bool(session_row.get("weather_rescheduled")),
        "modality_label": MODALITY_LABELS.get(session_row["modality"], session_row["modality"]),
        "pace_min_km": pace,
        "pace_label": format_pace_label(pace),
        "goal_5k_met": bool(session_row["modality"] == "corrida" and dist is not None and float(dist) >= RUNNING_GOAL_KM),
        "is_completed": _is_completed_session(session_row, len(sets)),
        "cardio_log": cardio_log,
        "sets": sets,
        "exercise_mastery": exercise_mastery,
        "session_mastery": {
            "total_sets": len(sets),
            "total_reps": sum(int(s["reps_or_sec"]) for s in sets),
            "total_volume": compute_sets_volume(sets),
            "avg_rpe_p": session_row.get("avg_rpe_p"),
            "avg_exec_e": session_row.get("avg_exec_e"),
            "has_real_progression": bool(real_progressions),
            "has_technical_alert": bool(technical_alerts),
            "real_progressions": real_progressions,
            "technical_alerts": technical_alerts,
        },
    }


def _resolve_session_bodyweight(
    maestri_db: MaestriDB,
    provided_bw: Any,
    base_db: Database | None,
) -> float | None:
    if provided_bw is not None:
        val = float(provided_bw)
        if val > 0:
            return round(val, 2)
    if base_db is not None:
        try:
            w_info = resolve_active_weight(base_db, maestri_db)
            if w_info.get("active_weight_kg") is not None:
                return round(float(w_info["active_weight_kg"]), 2)
        except Exception:
            pass
    with maestri_db.connect() as conn:
        bio = conn.execute("SELECT manual_weight_kg FROM maestri_biometrics WHERE id = 1").fetchone()
    if bio and bio["manual_weight_kg"] is not None:
        return round(float(bio["manual_weight_kg"]), 2)
    return None


def create_session(
    maestri_db: MaestriDB,
    data: dict[str, Any],
    base_db: Database | None = None,
) -> dict[str, Any]:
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
    ai_debriefing = str(data.get("ai_debriefing") or "").strip()
    bodyweight_kg = _resolve_session_bodyweight(maestri_db, data.get("bodyweight_kg"), base_db)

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
    executed_ex_ids: list[str] = []
    ex_name_map: dict[str, str] = {}

    with maestri_db.connect() as conn:
        ex_rows = conn.execute("SELECT id, name, status FROM exercises").fetchall()
        ex_name_map = {r["id"]: r["name"] for r in ex_rows}
        ex_status_map = {r["id"]: r["status"] for r in ex_rows}
        eq_map = _load_equipment_map(conn)

        planned_sets_val = int(data["planned_sets"]) if data.get("planned_sets") is not None else len(raw_sets)
        completed_sets_val = (
            int(data["completed_sets"])
            if data.get("completed_sets") is not None
            else sum(1 for st in raw_sets if st.get("completed", True))
        )
        completion_pct_val = (
            round(float(data["completion_pct"]), 1)
            if data.get("completion_pct") is not None
            else (round((completed_sets_val / planned_sets_val) * 100.0, 1) if planned_sets_val > 0 else None)
        )
        rest_samples = [
            int(st["actual_rest_sec"])
            for st in raw_sets
            if st.get("actual_rest_sec") is not None and int(st["actual_rest_sec"]) > 0
        ]
        avg_rest_sec_val = (
            int(data["avg_rest_sec"])
            if data.get("avg_rest_sec") is not None
            else (int(round(sum(rest_samples) / len(rest_samples))) if rest_samples else None)
        )

        cur = conn.execute(
            """
            INSERT INTO workout_sessions (
                session_date, modality, title, template_id, duration_min,
                distance_km, pace_min_km, avg_rpe_p, avg_exec_e,
                weather_rescheduled, reschedule_note, notes,
                bodyweight_kg, ai_debriefing,
                planned_sets, completed_sets, completion_pct, avg_rest_sec,
                created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                bodyweight_kg,
                ai_debriefing,
                planned_sets_val if planned_sets_val > 0 else None,
                completed_sets_val if planned_sets_val > 0 else None,
                completion_pct_val,
                avg_rest_sec_val,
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

            if eid not in executed_ex_ids:
                executed_ex_ids.append(eid)

            per_ex_counter[eid] = per_ex_counter.get(eid, 0) + 1
            set_number = int(st.get("set_number") or per_ex_counter[eid])

            if st.get("reps_or_sec") is not None:
                reps_or_sec = max(0, int(st["reps_or_sec"]))
                reps = max(0, int(st["reps"])) if st.get("reps") is not None else reps_or_sec
            else:
                reps = max(0, int(st.get("reps") or 0))
                reps_or_sec = reps

            if st.get("extra_load_kg") is not None:
                extra_load = max(0.0, float(st["extra_load_kg"]))
            else:
                extra_load = max(0.0, float(st.get("load_kg") or 0.0))

            band_id = str(st.get("band_id") or "").strip() or None
            band_mode = _validate_band_mode(st.get("band_mode"), default="nenhum")
            band_eq = eq_map.get(band_id) if band_id else None
            bmin = float(band_eq["band_tension_min_kg"]) if band_eq else 0.0
            bmax = float(band_eq["band_tension_max_kg"]) if band_eq else 0.0

            if st.get("effective_load_kg") is not None:
                effective_load = round(max(0.0, float(st["effective_load_kg"])), 2)
            elif bodyweight_kg is not None:
                effective_load = compute_effective_load_kg(bodyweight_kg, extra_load, band_mode, bmin, bmax)
            else:
                effective_load = None

            rpe_p = round(max(1.0, min(10.0, float(st.get("rpe_p") if st.get("rpe_p") is not None else 7.0))), 2)
            exec_e = round(max(1.0, min(10.0, float(st.get("exec_e") if st.get("exec_e") is not None else 8.0))), 2)
            tech_fail = 1 if bool(st.get("technical_failure")) else 0
            completed_flag = 1 if st.get("completed", True) else 0
            completed_at_val = str(st.get("completed_at") or "").strip() or None
            actual_rest_val = int(st["actual_rest_sec"]) if st.get("actual_rest_sec") is not None else None
            st_notes = str(st.get("notes") or "").strip()

            conn.execute(
                """
                INSERT INTO workout_sets (
                    session_id, exercise_id, exercise_name, set_number,
                    reps, reps_or_sec, load_kg, extra_load_kg,
                    band_id, band_mode, effective_load_kg,
                    rpe_p, exec_e, technical_failure,
                    completed, completed_at, actual_rest_sec, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    eid,
                    ename,
                    set_number,
                    reps,
                    reps_or_sec,
                    extra_load,
                    extra_load,
                    band_id,
                    band_mode,
                    effective_load,
                    rpe_p,
                    exec_e,
                    tech_fail,
                    completed_flag,
                    completed_at_val,
                    actual_rest_val,
                    st_notes,
                ),
            )

            # Promove exercício 'desbloqueado' -> 'em_progresso' no primeiro registro
            if ex_status_map.get(eid) == "desbloqueado":
                conn.execute("UPDATE exercises SET status = 'em_progresso' WHERE id = ?", (eid,))
                ex_status_map[eid] = "em_progresso"

        # Salva cardio_logs quando corrida/futebol e houver dados de cardio
        surface = str(data.get("surface") or "").strip()
        if modality in ("corrida", "futebol") and (
            (distance_km is not None and distance_km > 0) or duration_min > 0 or bool(surface)
        ):
            conn.execute(
                """
                INSERT INTO cardio_logs (
                    session_id, distance_km, duration_sec, pace_min_km, avg_p, surface, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    round(distance_km, 2) if distance_km is not None else 0.0,
                    int(round(duration_min * 60.0)),
                    pace_min_km,
                    avg_rpe_p,
                    surface or ("campo" if modality == "futebol" else "rua"),
                    notes,
                ),
            )

    # Executa Mastery Gate fora da transação anterior para cada exercício da sessão
    newly_mastered: list[dict[str, Any]] = []
    newly_unlocked: list[dict[str, Any]] = []
    for eid in executed_ex_ids:
        gate = evaluate_mastery_gate(maestri_db, eid)
        if gate.get("newly_mastered"):
            newly_mastered.append(
                {
                    "exercise_id": eid,
                    "exercise_name": ex_name_map.get(eid, eid),
                    "status": "dominado",
                    "consecutive_qualifying": gate["consecutive_qualifying"],
                }
            )
        next_id = gate.get("unlocked_next_id")
        if next_id:
            newly_unlocked.append(
                {
                    "exercise_id": next_id,
                    "exercise_name": ex_name_map.get(next_id, next_id),
                    "status": "desbloqueado",
                    "unlocked_by": eid,
                }
            )

    with maestri_db.connect() as conn:
        row = conn.execute("SELECT * FROM workout_sessions WHERE id = ?", (session_id,)).fetchone()
        enriched = _enrich_session(conn, dict(row))

    enriched["newly_mastered"] = newly_mastered
    enriched["newly_unlocked"] = newly_unlocked
    return enriched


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
    """Atualiza metadados de uma sessão (título, data, duração, distância, notas, chuva, P/E, debriefing)."""
    with maestri_db.connect() as conn:
        existing = conn.execute("SELECT * FROM workout_sessions WHERE id = ?", (session_id,)).fetchone()
        if not existing:
            return None
        ex = dict(existing)

        new_title = str(updates.get("title", ex["title"])).strip()
        new_date = str(updates.get("session_date", ex["session_date"]))[:10]
        new_modality = _validate_modality(updates.get("modality", ex["modality"]))
        new_duration = (
            max(0.0, float(updates["duration_min"]))
            if updates.get("duration_min") is not None
            else float(ex["duration_min"] or 0.0)
        )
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
        new_debrief = (
            str(updates["ai_debriefing"]).strip()
            if updates.get("ai_debriefing") is not None
            else (ex.get("ai_debriefing") or "")
        )

        conn.execute(
            """
            UPDATE workout_sessions
            SET session_date = ?, modality = ?, title = ?, duration_min = ?,
                distance_km = ?, pace_min_km = ?, avg_rpe_p = ?, avg_exec_e = ?,
                weather_rescheduled = ?, reschedule_note = ?, notes = ?, ai_debriefing = ?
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
                new_debrief,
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
        eq_map = _load_equipment_map(conn)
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
        return [_enrich_session(conn, dict(r), eq_map) for r in rows]


def delete_session(maestri_db: MaestriDB, session_id: int) -> bool:
    with maestri_db.connect() as conn:
        cur = conn.execute("DELETE FROM workout_sessions WHERE id = ?", (session_id,))
    return cur.rowcount > 0


# ---------- Skill Trees (Árvores de Progressão & Maestria) ----------


def get_skill_trees(maestri_db: MaestriDB) -> list[dict[str, Any]]:
    """
    Retorna todas as árvores de progressão ordenadas por level com estatísticas
    (`total`, `unlocked`, `mastered`, `progress_pct`) e melhor série / média E / média P
    de cada exercício.
    """
    all_exercises = list_exercises(maestri_db)
    with maestri_db.connect() as conn:
        eq_map = _load_equipment_map(conn)
        set_rows = conn.execute(
            """
            SELECT st.*, ws.session_date
            FROM workout_sets st
            JOIN workout_sessions ws ON ws.id = st.session_id
            ORDER BY ws.session_date DESC, st.id DESC
            """
        ).fetchall()

    stats_by_ex: dict[str, dict[str, Any]] = {}
    for r in set_rows:
        sd = dict(r)
        eid = sd["exercise_id"]
        bucket = stats_by_ex.setdefault(
            eid,
            {"session_ids": set(), "p_vals": [], "e_vals": [], "best_set": None, "best_score": (-1, -1, -1.0, -1.0)},
        )
        bucket["session_ids"].add(int(sd["session_id"]))
        p = float(sd.get("rpe_p") if sd.get("rpe_p") is not None else 7.0)
        e = float(sd.get("exec_e") if sd.get("exec_e") is not None else 8.0)
        val = _set_rep_value(sd)
        eff_load = float(sd.get("effective_load_kg") or 0.0)

        bucket["p_vals"].append(p)
        bucket["e_vals"].append(e)

        # Prioriza séries com execução limpa (E >= 8), depois maior reps/tempo, depois maior carga efetiva, depois melhor E
        cand_score = (1 if e >= 8.0 else 0, val, eff_load, e)
        if cand_score > bucket["best_score"]:
            bucket["best_score"] = cand_score
            band_id = sd.get("band_id") or None
            band_eq = eq_map.get(band_id) if band_id else None
            bucket["best_set"] = {
                "reps": int(sd.get("reps") or val),
                "reps_or_sec": val,
                "rpe_p": p,
                "exec_e": e,
                "band_id": band_id,
                "band_name": band_eq["name"] if band_eq else None,
                "band_mode": sd.get("band_mode") or "nenhum",
                "extra_load_kg": _set_extra_load(sd),
                "effective_load_kg": sd.get("effective_load_kg"),
                "session_date": sd.get("session_date"),
                "pe_zone": classify_set_pe(p, e)["zone"],
            }

    grouped: dict[str, list[dict[str, Any]]] = {}
    for ex in all_exercises:
        tid = ex["progression_tree"]
        st_info = stats_by_ex.get(ex["id"])
        if st_info:
            avg_e = round(sum(st_info["e_vals"]) / len(st_info["e_vals"]), 2)
            avg_p = round(sum(st_info["p_vals"]) / len(st_info["p_vals"]), 2)
            best_set = st_info["best_set"]
            sessions_count = len(st_info["session_ids"])
        else:
            avg_e = None
            avg_p = None
            best_set = None
            sessions_count = 0

        enriched_ex = {
            **ex,
            "sessions_count": sessions_count,
            "avg_e": avg_e,
            "avg_p": avg_p,
            "best_set": best_set,
        }
        grouped.setdefault(tid, []).append(enriched_ex)

    # Ordena na sequência oficial das árvores + eventuais árvores customizadas
    ordered_ids: list[str] = [tid for tid, _ in SKILL_TREE_ORDER]
    for tid in sorted(grouped.keys()):
        if tid not in ordered_ids:
            ordered_ids.append(tid)

    trees: list[dict[str, Any]] = []
    for tid in ordered_ids:
        ex_list = grouped.get(tid, [])
        ex_list.sort(key=lambda x: (int(x["level"]), 0 if x["prev_exercise_id"] is None else 1, x["name"]))
        total = len(ex_list)
        mastered = sum(1 for x in ex_list if x["status"] == "dominado")
        in_progress = sum(1 for x in ex_list if x["status"] == "em_progresso")
        unlocked = sum(1 for x in ex_list if x["status"] in ("desbloqueado", "em_progresso", "dominado"))
        locked = sum(1 for x in ex_list if x["status"] == "bloqueado_meta_futura")
        progress_pct = round((mastered / total) * 100.0, 1) if total > 0 else 0.0

        trees.append(
            {
                "tree_id": tid,
                "label": SKILL_TREE_LABELS.get(tid, tid.replace("_", " ").title()),
                "total": total,
                "unlocked": unlocked,
                "in_progress": in_progress,
                "mastered": mastered,
                "locked": locked,
                "progress_pct": progress_pct,
                "exercises": ex_list,
            }
        )

    return trees


# ---------- Exercise History, PRs & Ghost Last Session ----------


def get_exercise_history(maestri_db: MaestriDB, exercise_id: str) -> dict[str, Any]:
    """
    Retorna histórico cronológico por exercício para gráficos (data, total_reps, volume, avg_e, avg_p),
    PRs (max_reps, max_volume, best_e), séries da última sessão (ghost_last_session com bands/carga efetiva/zona P/E)
    e resumo de maestria.
    """
    with maestri_db.connect() as conn:
        eq_map = _load_equipment_map(conn)
        ex_row = conn.execute("SELECT * FROM exercises WHERE id = ?", (exercise_id,)).fetchone()
        exercise = _hydrate_exercise(dict(ex_row)) if ex_row else None

        rows = conn.execute(
            """
            SELECT ws.session_date, ws.title AS session_title,
                   ws.bodyweight_kg, st.*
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
            "pattern": "puxada_vertical",
            "primary_muscles": [],
            "secondary_muscles": [],
            "level": 2,
            "metric_type": "reps",
            "equipment_required": [],
            "band_usage": "nenhum",
            "band_anchor": "nenhum",
            "progression_tree": "pullup",
            "prev_exercise_id": None,
            "next_exercise_id": None,
            "default_tempo": "3-1-1-0",
            "mastery_criteria": "3x10 E>=8",
            "maestri_cues": "",
            "status": "desbloqueado",
            "default_sets": 3,
            "default_reps": 10,
            "default_rest_sec": 90,
            "notes": "",
        }

    # Agrupa cronologicamente por sessão
    sessions_order: list[int] = []
    by_session: dict[int, dict[str, Any]] = {}
    for r in rows:
        rd = dict(r)
        sid = int(rd["session_id"])
        if sid not in by_session:
            sessions_order.append(sid)
            by_session[sid] = {
                "session_id": sid,
                "date": rd["session_date"],
                "session_title": rd["session_title"],
                "bodyweight_kg": rd.get("bodyweight_kg"),
                "sets": [],
            }
        by_session[sid]["sets"].append(_enrich_set_row(rd, eq_map, session_date=rd["session_date"]))

    history: list[dict[str, Any]] = []
    prev_sets: list[dict[str, Any]] | None = None
    pr_max_reps = 0
    pr_max_volume = 0.0
    pr_best_e = 0.0
    pr_max_total_reps = 0
    pr_max_load_kg = 0.0
    pr_max_effective_load_kg = 0.0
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
        for cs in cur_sets:
            eff = cs.get("effective_load_kg")
            if eff is not None and float(eff) > pr_max_effective_load_kg:
                pr_max_effective_load_kg = float(eff)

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
                "bodyweight_kg": entry["bodyweight_kg"],
                "sets_count": ev["sets_count"],
                "total_reps": ev["total_reps"],
                "max_reps": ev["max_reps"],
                "max_load_kg": ev["max_load_kg"],
                "volume": ev["volume"],
                "avg_e": ev["avg_e"],
                "avg_p": ev["avg_p"],
                "best_e": ev["best_e"],
                "mastery_score": ev["mastery_score"],
                "pe_zone": ev["pe_zone"],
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
            "max_effective_load_kg": round(pr_max_effective_load_kg, 2),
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
        eq_map = _load_equipment_map(conn)
        recent_rows = conn.execute(
            """
            SELECT * FROM workout_sessions
            WHERE session_date >= ? AND session_date <= ?
            ORDER BY session_date DESC, id DESC
            """,
            (start_str, end_str),
        ).fetchall()
        enriched_7d = [_enrich_session(conn, dict(r), eq_map) for r in recent_rows]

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

    by_modality = {m: 0 for m in VALID_MODALITIES}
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
