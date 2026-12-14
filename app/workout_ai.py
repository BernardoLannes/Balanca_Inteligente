from __future__ import annotations

from datetime import datetime, timedelta, timezone
import difflib
import json
import re
from typing import Any
import unicodedata

from app.database import Database
from app.gemini_service import (
    _execute_ai_feature,
    build_maestri_context,
    get_ai_config,
)
from app.maestri_db import MaestriDB


VALID_BAND_MODES = {"nenhum", "assistencia", "resistencia"}
VALID_WORKOUT_MODALITIES = {
    "calistenia",
    "corrida",
    "futebol",
    "circuito_chuva",
    "mobilidade",
}


def _now_local() -> datetime:
    return datetime.now(timezone.utc).astimezone()


def _now_iso() -> str:
    return _now_local().isoformat(timespec="seconds")


def _norm_text(text: str) -> str:
    norm = unicodedata.normalize("NFKD", str(text or ""))
    ascii_str = norm.encode("ascii", "ignore").decode("ascii").lower()
    ascii_str = re.sub(r"[^a-z0-9\s_]", " ", ascii_str)
    return re.sub(r"\s+", " ", ascii_str).strip()


def _safe_json_list(raw: Any) -> list[Any]:
    if isinstance(raw, list):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            val = json.loads(raw)
            if isinstance(val, list):
                return val
        except Exception:
            pass
    return []


def _load_equipment_rows(maestri_db: MaestriDB, only_available: bool = False) -> list[dict[str, Any]]:
    with maestri_db.connect() as conn:
        if only_available:
            rows = conn.execute(
                "SELECT * FROM equipment WHERE available = 1 ORDER BY category ASC, id ASC"
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM equipment ORDER BY category ASC, id ASC"
            ).fetchall()
    return [
        {
            "id": r["id"],
            "name": r["name"],
            "category": r["category"],
            "band_tension_min_kg": float(r["band_tension_min_kg"] or 0.0),
            "band_tension_max_kg": float(r["band_tension_max_kg"] or 0.0),
            "band_color": r["band_color"] or "",
            "available": bool(r["available"]),
        }
        for r in rows
    ]


def _load_exercises_map(maestri_db: MaestriDB) -> dict[str, dict[str, Any]]:
    with maestri_db.connect() as conn:
        rows = conn.execute("SELECT * FROM exercises ORDER BY progression_tree ASC, level ASC, name ASC").fetchall()
    out: dict[str, dict[str, Any]] = {}
    for r in rows:
        d = dict(r)
        d["primary_muscles"] = _safe_json_list(d.get("primary_muscles_json"))
        d["secondary_muscles"] = _safe_json_list(d.get("secondary_muscles_json"))
        d["equipment_required"] = _safe_json_list(d.get("equipment_required_json"))
        out[d["id"]] = d
    return out


def _available_band_ids(maestri_db: MaestriDB) -> set[str]:
    return {
        eq["id"]
        for eq in _load_equipment_rows(maestri_db, only_available=True)
        if eq["category"] == "band"
    }


def _pick_default_band(available_bands: set[str], preferred: str | None = None) -> str | None:
    if preferred and preferred in available_bands:
        return preferred
    for cand in ("band_media", "band_leve", "band_forte", "band_extra"):
        if cand in available_bands:
            return cand
    return next(iter(available_bands), None)


# ---------- Pure Anti-Hallucination Grounding Function ----------


def _resolve_exercise_entry(
    raw_id: str,
    raw_name: str,
    valid_ex_map: dict[str, dict[str, Any]],
) -> dict[str, Any] | None:
    if raw_id and raw_id in valid_ex_map:
        return valid_ex_map[raw_id]

    lower_map = {k.lower(): v for k, v in valid_ex_map.items()}
    if raw_id and raw_id.lower() in lower_map:
        return lower_map[raw_id.lower()]

    norm_id = _norm_text(raw_id).replace(" ", "_")
    if norm_id and norm_id in lower_map:
        return lower_map[norm_id]

    # Match por nome exato ou alta similaridade (sem alucinar IDs inexistentes)
    query_norm = _norm_text(raw_name or raw_id.replace("_", " "))
    if not query_norm:
        return None

    best_ex: dict[str, Any] | None = None
    best_score = 0.0
    for ex in valid_ex_map.values():
        ex_name_norm = _norm_text(ex.get("name") or "")
        ex_id_norm = _norm_text(str(ex.get("id") or "").replace("_", " "))
        if query_norm == ex_name_norm or query_norm == ex_id_norm:
            return ex
        sc = max(
            difflib.SequenceMatcher(None, query_norm, ex_name_norm).ratio(),
            difflib.SequenceMatcher(None, query_norm, ex_id_norm).ratio(),
        )
        if sc > best_score:
            best_score = sc
            best_ex = ex

    if best_ex is not None and best_score >= 0.78:
        return best_ex
    return None


def validate_and_ground_exercises(
    exercises_list: list[dict[str, Any]],
    valid_ex_map: dict[str, dict[str, Any]],
    available_band_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    """
    Função pura de grounding anti-alucinação:
    Garante que TODO `exercise_id` retornado pela IA existe na tabela `exercises` local
    (descarta ou substitui por match exato/verificado) e normaliza metas de séries, bands e P/E.
    """
    grounded: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for raw in exercises_list or []:
        if not isinstance(raw, dict):
            continue
        raw_id = str(raw.get("exercise_id") or raw.get("id") or "").strip()
        raw_name = str(raw.get("exercise_name") or raw.get("name") or "").strip()
        ex = _resolve_exercise_entry(raw_id, raw_name, valid_ex_map)
        if not ex:
            continue

        eid = str(ex["id"])
        if eid in seen_ids:
            continue
        seen_ids.add(eid)

        default_sets = max(1, int(ex.get("default_sets") or 3))
        default_reps = max(1, int(ex.get("default_reps") or 10))
        default_rest = max(0, int(ex.get("default_rest_sec") if ex.get("default_rest_sec") is not None else 90))
        metric_type = str(ex.get("metric_type") or "reps")

        try:
            sets_val = max(1, min(10, int(raw.get("sets") or default_sets)))
        except Exception:
            sets_val = default_sets

        try:
            tmin_raw = raw.get("target_min")
            tmin = max(1, min(600, int(tmin_raw))) if tmin_raw is not None else max(1, default_reps - 2 if default_reps > 6 else default_reps)
        except Exception:
            tmin = max(1, default_reps - 2 if default_reps > 6 else default_reps)

        try:
            tmax_raw = raw.get("target_max")
            tmax = max(tmin, min(600, int(tmax_raw))) if tmax_raw is not None else max(tmin, default_reps)
        except Exception:
            tmax = max(tmin, default_reps)

        try:
            rest_raw = raw.get("rest_sec")
            rest_sec = max(0, min(600, int(rest_raw))) if rest_raw is not None else default_rest
        except Exception:
            rest_sec = default_rest

        raw_bm = _norm_text(str(raw.get("band_mode") or raw.get("suggested_band_mode") or "nenhum"))
        if raw_bm in ("assistencia", "assistido", "assist"):
            band_mode = "assistencia"
        elif raw_bm in ("resistencia", "resistido", "carga", "obrigatorio"):
            band_mode = "resistencia"
        else:
            band_mode = "nenhum"

        raw_bid = raw.get("band_id") or raw.get("suggested_band_id")
        band_id = str(raw_bid).strip() if raw_bid not in (None, "", "none", "null", "nenhum") else None

        # Se o exercício exige band obrigatória e o modo veio 'nenhum', ajusta automaticamente
        ex_band_usage = str(ex.get("band_usage") or "nenhum")
        if ex_band_usage == "obrigatorio" and band_mode == "nenhum":
            band_mode = "resistencia"
        if band_mode == "nenhum":
            band_id = None
        elif available_band_ids is not None:
            if not band_id or band_id not in available_band_ids:
                # Tenta usar band padrão listada no equipamento do exercício se disponível
                req_bands = [eq for eq in (ex.get("equipment_required") or []) if eq in available_band_ids]
                band_id = req_bands[0] if req_bands else _pick_default_band(available_band_ids)
            if band_id is None:
                band_mode = "nenhum"

        try:
            target_p = round(max(1.0, min(10.0, float(raw.get("target_p") if raw.get("target_p") is not None else 8.0))), 1)
        except Exception:
            target_p = 8.0

        try:
            target_e = round(max(1.0, min(10.0, float(raw.get("target_e") if raw.get("target_e") is not None else 8.5))), 1)
        except Exception:
            target_e = 8.5

        notes = str(raw.get("notes") or "").strip() or str(ex.get("maestri_cues") or ex.get("notes") or "").strip()

        item_out: dict[str, Any] = {
            "exercise_id": eid,
            "exercise_name": str(ex.get("name") or eid),
            "sets": sets_val,
            "target_min": tmin,
            "target_max": tmax,
            "metric_type": metric_type,
            "rest_sec": rest_sec,
            "band_mode": band_mode,
            "band_id": band_id,
            "target_p": target_p,
            "target_e": target_e,
            "notes": notes,
        }
        # Preserva metadados úteis quando presentes (ex.: swap_rationale / difficulty_delta)
        for extra_k in ("swap_rationale", "difficulty_delta"):
            if raw.get(extra_k) is not None:
                item_out[extra_k] = str(raw[extra_k]).strip()
        grounded.append(item_out)

    return grounded


# ---------- Standard Workout AI Context Builder ----------


def build_workout_ai_context(base_db: Database, maestri_db: MaestriDB) -> dict[str, Any]:
    """
    Construtor de contexto padrão para todos os 5 fluxos de IA de Treino:
    - perfil (peso_ativo_kg, tendencia_7d_kg, modo_dieta, kcal_alvo, prot_alvo_g)
    - equipamentos_disponiveis (somente equipment onde available=1)
    - ultimos_7_dias_treinos (resumo de sessões, médias P/E, corrida/futebol)
    - status_arvores (exercícios em_progresso/dominado com melhor série e médias E/P)
    - catalogo_exercicios_ids (lista compacta dos exercícios locais)
    """
    base_ctx = build_maestri_context(base_db, maestri_db)
    bio = base_ctx.get("biometrics") or {}
    nut = base_ctx.get("nutrition") or {}
    wk_weekly = (base_ctx.get("workouts") or {}).get("weekly") or {}
    active_mode = nut.get("active_mode") or {}
    cal_adj = float(active_mode.get("cal_adjust_pct") or 0.0)
    diet_phase = "cutting" if cal_adj < -5.0 else ("bulking" if cal_adj > 5.0 else "manutencao")

    perfil = {
        "peso_ativo_kg": bio.get("active_weight_kg"),
        "tendencia_7d_kg": bio.get("weight_7d_kg"),
        "tendencia_ema_kg": bio.get("weight_ema_kg"),
        "delta_semanal_kg": bio.get("weight_weekly_delta_kg"),
        "meta_peso_kg": bio.get("target_weight_kg"),
        "modo_dieta": active_mode.get("name"),
        "modo_dieta_id": active_mode.get("id"),
        "cal_adjust_pct": cal_adj,
        "fase_dieta": diet_phase,
        "kcal_alvo": (nut.get("targets") or {}).get("kcal"),
        "prot_alvo_g": (nut.get("targets") or {}).get("protein"),
        "adesao_dieta_7d_pct": wk_weekly.get("diet_adherence_7d_pct"),
    }

    equipamentos_disponiveis = _load_equipment_rows(maestri_db, only_available=True)
    ex_map = _load_exercises_map(maestri_db)

    cutoff_7d = (_now_local().date() - timedelta(days=7)).isoformat()
    with maestri_db.connect() as conn:
        sess_rows = conn.execute(
            """
            SELECT * FROM workout_sessions
            WHERE session_date >= ?
            ORDER BY session_date DESC, id DESC
            """,
            (cutoff_7d,),
        ).fetchall()

        sessions_7d: list[dict[str, Any]] = []
        p_vals_7d: list[float] = []
        e_vals_7d: list[float] = []
        cardio_sessions: list[dict[str, Any]] = []

        for s in sess_rows:
            sd = dict(s)
            set_count = conn.execute(
                "SELECT COUNT(*) AS c FROM workout_sets WHERE session_id = ?",
                (sd["id"],),
            ).fetchone()["c"]
            cardio_row = conn.execute(
                "SELECT * FROM cardio_logs WHERE session_id = ? LIMIT 1",
                (sd["id"],),
            ).fetchone()

            if sd.get("avg_rpe_p") is not None:
                p_vals_7d.append(float(sd["avg_rpe_p"]))
            if sd.get("avg_exec_e") is not None:
                e_vals_7d.append(float(sd["avg_exec_e"]))

            entry = {
                "id": sd["id"],
                "date": sd["session_date"],
                "modality": sd["modality"],
                "title": sd["title"],
                "duration_min": sd["duration_min"],
                "distance_km": sd.get("distance_km"),
                "pace_min_km": sd.get("pace_min_km"),
                "avg_rpe_p": sd.get("avg_rpe_p"),
                "avg_exec_e": sd.get("avg_exec_e"),
                "weather_rescheduled": bool(sd.get("weather_rescheduled")),
                "sets_count": int(set_count),
            }
            sessions_7d.append(entry)
            if sd["modality"] in ("corrida", "futebol", "circuito_chuva") or cardio_row:
                c_info = {
                    "date": sd["session_date"],
                    "modality": sd["modality"],
                    "duration_min": sd["duration_min"],
                    "distance_km": float(cardio_row["distance_km"]) if cardio_row else sd.get("distance_km"),
                    "pace_min_km": float(cardio_row["pace_min_km"]) if (cardio_row and cardio_row["pace_min_km"]) else sd.get("pace_min_km"),
                    "avg_p": float(cardio_row["avg_p"]) if (cardio_row and cardio_row["avg_p"]) else sd.get("avg_rpe_p"),
                }
                cardio_sessions.append(c_info)

        # Estatísticas por exercício (melhor série + médias E/P) para status_arvores
        agg_rows = conn.execute(
            """
            SELECT
                exercise_id,
                COUNT(*) AS total_sets,
                COUNT(DISTINCT session_id) AS sessions_count,
                MAX(CASE WHEN reps_or_sec > 0 THEN reps_or_sec ELSE reps END) AS best_reps_or_sec,
                MAX(COALESCE(effective_load_kg, load_kg, 0)) AS best_load_kg,
                AVG(rpe_p) AS avg_p,
                AVG(exec_e) AS avg_e
            FROM workout_sets
            GROUP BY exercise_id
            """
        ).fetchall()
        agg_map = {r["exercise_id"]: dict(r) for r in agg_rows}

    status_arvores: list[dict[str, Any]] = []
    for eid, ex in ex_map.items():
        st = str(ex.get("status") or "desbloqueado")
        agg = agg_map.get(eid)
        if st in ("em_progresso", "dominado") or agg:
            status_arvores.append(
                {
                    "exercise_id": eid,
                    "name": ex["name"],
                    "progression_tree": ex.get("progression_tree"),
                    "level": int(ex.get("level") or 2),
                    "status": st,
                    "metric_type": ex.get("metric_type") or "reps",
                    "mastery_criteria": ex.get("mastery_criteria") or "",
                    "best_reps_or_sec": int(agg["best_reps_or_sec"] or 0) if agg else 0,
                    "best_load_kg": round(float(agg["best_load_kg"] or 0.0), 1) if agg else 0.0,
                    "avg_e": round(float(agg["avg_e"]), 2) if (agg and agg["avg_e"] is not None) else None,
                    "avg_p": round(float(agg["avg_p"]), 2) if (agg and agg["avg_p"] is not None) else None,
                    "sessions_count": int(agg["sessions_count"] or 0) if agg else 0,
                }
            )

    catalogo_exercicios_ids = [
        {
            "id": ex["id"],
            "name": ex["name"],
            "pattern": ex.get("pattern") or "",
            "level": int(ex.get("level") or 2),
            "metric_type": ex.get("metric_type") or "reps",
            "band_usage": ex.get("band_usage") or "nenhum",
            "next_exercise_id": ex.get("next_exercise_id"),
            "prev_exercise_id": ex.get("prev_exercise_id"),
        }
        for ex in ex_map.values()
    ]

    ultimos_7_dias_treinos = {
        "total_sessoes": len(sessions_7d),
        "por_modalidade": wk_weekly.get("workouts_by_modality") or {},
        "media_p_7d": round(sum(p_vals_7d) / len(p_vals_7d), 2) if p_vals_7d else None,
        "media_e_7d": round(sum(e_vals_7d) / len(e_vals_7d), 2) if e_vals_7d else None,
        "progressoes_reais_7d": len(wk_weekly.get("real_progressions") or []),
        "alertas_tecnicos_7d": len(wk_weekly.get("technical_alerts") or []),
        "corrida_futebol": cardio_sessions,
        "sessoes": sessions_7d[:10],
    }

    return {
        "data_hoje": base_ctx.get("current_date"),
        "perfil": perfil,
        "equipamentos_disponiveis": equipamentos_disponiveis,
        "ultimos_7_dias_treinos": ultimos_7_dias_treinos,
        "status_arvores": status_arvores,
        "catalogo_exercicios_ids": catalogo_exercicios_ids,
    }


# ---------- Flow 1: Gerar Treino Adaptado ----------


ADAPT_WORKOUT_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "name": {"type": "STRING"},
        "rationale": {"type": "STRING"},
        "modality": {"type": "STRING"},
        "estimated_duration_min": {"type": "INTEGER"},
        "exercises": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "exercise_id": {"type": "STRING"},
                    "sets": {"type": "INTEGER"},
                    "target_min": {"type": "INTEGER"},
                    "target_max": {"type": "INTEGER"},
                    "rest_sec": {"type": "INTEGER"},
                    "band_mode": {"type": "STRING"},
                    "band_id": {"type": "STRING"},
                    "target_p": {"type": "NUMBER"},
                    "target_e": {"type": "NUMBER"},
                    "notes": {"type": "STRING"},
                },
                "required": [
                    "exercise_id",
                    "sets",
                    "target_min",
                    "target_max",
                    "rest_sec",
                    "band_mode",
                    "target_p",
                    "target_e",
                    "notes",
                ],
            },
        },
    },
    "required": ["name", "rationale", "modality", "estimated_duration_min", "exercises"],
}


def _load_template_exercises(
    maestri_db: MaestriDB,
    template_id: str,
    ex_map: dict[str, dict[str, Any]],
    avail_bands: set[str],
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    with maestri_db.connect() as conn:
        tpl_row = conn.execute(
            "SELECT * FROM workout_templates WHERE id = ?",
            (template_id,),
        ).fetchone()
        if not tpl_row:
            return None, []
        te_rows = conn.execute(
            "SELECT * FROM template_exercises WHERE template_id = ? ORDER BY sort_order ASC, id ASC",
            (template_id,),
        ).fetchall()

    tpl = dict(tpl_row)
    raw_items: list[dict[str, Any]] = []
    if te_rows:
        for te in te_rows:
            raw_items.append(
                {
                    "exercise_id": te["exercise_id"],
                    "sets": te["sets"],
                    "target_min": te["target_min"],
                    "target_max": te["target_max"],
                    "rest_sec": te["rest_sec"],
                    "band_mode": te["suggested_band_mode"],
                    "band_id": te["suggested_band_id"],
                    "target_p": te["target_p"],
                    "target_e": te["target_e"],
                    "notes": te["notes"],
                }
            )
    else:
        for eid in _safe_json_list(tpl.get("exercise_ids_json")):
            ex = ex_map.get(str(eid))
            if ex:
                raw_items.append({"exercise_id": ex["id"]})

    grounded = validate_and_ground_exercises(raw_items, ex_map, available_band_ids=avail_bands)
    return tpl, grounded


def _offline_adapt_workout(
    maestri_db: MaestriDB,
    request_text: str,
    duration_min: int | None,
    ex_map: dict[str, dict[str, Any]],
    avail_bands: set[str],
    avail_eq_ids: set[str],
) -> dict[str, Any]:
    q = _norm_text(request_text)

    if any(k in q for k in ("chuva", "chovendo", "indoor", "circuito", "suar", "cardio", "hiit")):
        tpl_id = "tpl_rainy_cardio"
        reason = "Selecionado Plano B Dia de Chuva (condicionamento indoor com bands sem impacto excessivo)."
    elif any(k in q for k in ("mobilidade", "prehab", "recupera", "along", "soltura", "regenerat")):
        tpl_id = "tpl_prehab_recovery"
        reason = "Selecionado protocolo de Recuperação Ativa & Mobilidade com foco articular (E >= 9)."
    elif any(k in q for k in ("skill", "parada", "handstand", "muscle", "front lever", "planche", "lsit", "l sit")):
        tpl_id = "tpl_skill_lab"
        reason = "Selecionado Laboratório de Maestria & Skills com descansos longos e foco neural limpo."
    elif any(k in q for k in ("perna", "pernas", "inferior", "inferiores", "lower", "corrida", "futebol", "agachamento")):
        tpl_id = "tpl_lower_runner"
        reason = "Selecionado Inferiores Força + Blindagem Corrida/Futebol para proteger posterior, joelho e tornozelo."
    elif any(k in q for k in ("empurr", "peito", "ombro", "triceps", "push")):
        tpl_id = "tpl_push_bands"
        reason = "Selecionado PPL Empurrar com bands para sobrecarga progressiva em peito, ombros e tríceps."
    elif any(k in q for k in ("puxar", "costas", "dorsal", "biceps", "pull", "barra")):
        tpl_id = "tpl_pull_bands"
        reason = "Selecionado PPL Puxar combinando barra fixa, remadas com band e core."
    elif any(k in q for k in ("rapido", "express", "corrido", "curto", "pouco tempo", "full body", "fullbody")) or (
        duration_min is not None and duration_min <= 35
    ):
        tpl_id = "tpl_fullbody_express"
        reason = "Selecionado Full Body Express otimizado para tempo reduzido em pares antagonistas."
    else:
        tpl_id = "tpl_upper_maestri"
        reason = "Selecionado Superiores Completo + Core (Maestri c/ Bands) equilibrando puxada, empurrada e pré-hab."

    tpl, items = _load_template_exercises(maestri_db, tpl_id, ex_map, avail_bands)
    if not tpl or not items:
        tpl, items = _load_template_exercises(maestri_db, "tpl_fullbody_express", ex_map, avail_bands)

    # Filtra exercícios que exijam barra caso usuário tenha desabilitado barra_porta ou pedido "sem barra"
    no_bar = ("sem barra" in q) or ("barra_porta" not in avail_eq_ids)
    if no_bar:
        filtered = [
            it for it in items
            if "barra_porta" not in (ex_map.get(it["exercise_id"], {}).get("equipment_required") or [])
        ]
        if filtered:
            items = filtered
            reason += " Adaptado removendo exercícios que exigem barra fixa."

    est_dur = int(duration_min or (tpl["estimated_duration_min"] if tpl else 40))
    if duration_min is not None and duration_min <= 25 and len(items) > 5:
        items = items[:5]
        for it in items:
            it["sets"] = min(it["sets"], 3)
        reason += f" Volume compactado para caber em ~{est_dur} min mantendo qualidade E >= 8."

    return {
        "name": tpl["name"] if tpl else "Treino Maestri Adaptado",
        "rationale": reason,
        "modality": (tpl["modality"] if tpl else "calistenia"),
        "estimated_duration_min": est_dur,
        "exercises": items,
    }


async def gerar_treino_adaptado(
    base_db: Database,
    maestri_db: MaestriDB,
    request_text: str,
    duration_min: int | None = None,
) -> dict[str, Any]:
    clean_req = (request_text or "").strip() or "Monte um treino equilibrado para hoje respeitando minha dieta e equipamentos."
    cfg = get_ai_config(maestri_db)
    ctx = build_workout_ai_context(base_db, maestri_db)
    ex_map = _load_exercises_map(maestri_db)
    avail_bands = _available_band_ids(maestri_db)
    avail_eq_ids = {eq["id"] for eq in ctx["equipamentos_disponiveis"]}

    fallback_data = _offline_adapt_workout(
        maestri_db, clean_req, duration_min, ex_map, avail_bands, avail_eq_ids
    )

    system_prompt = (
        "Você é Quíron AI, treinador especialista em Calistenia com Resistance Bands e sistema de Maestria P/E (P=RPE 1-10, E=Qualidade de Execução 1-10). "
        "Monte um treino sob medida para o pedido do usuário respeitando RIGOROSAMENTE: "
        "1) Use EXCLUSIVAMENTE exercise_id presentes em `catalogo_exercicios_ids`. NUNCA invente IDs. "
        "2) Use apenas equipamentos listados em `equipamentos_disponiveis`. "
        "3) Considere `fase_dieta` (em cutting preserve força com volume inteligente e E>=8; evite falha suja P>=9/E<=6). "
        "4) Se o usuário pedir band de assistência ou resistência, informe `band_mode` ('nenhum'|'assistencia'|'resistencia') e `band_id` dentre as bands disponíveis. "
        "5) `modality` deve ser uma de: calistenia, corrida, futebol, circuito_chuva, mobilidade. "
        "Responda estritamente no JSON especificado em português do Brasil."
    )

    user_prompt = json.dumps(
        {
            "pedido_usuario": clean_req,
            "duracao_alvo_min": duration_min,
            "contexto": ctx,
        },
        ensure_ascii=False,
    )

    res = await _execute_ai_feature(
        maestri_db=maestri_db,
        feature="workout_adapt",
        model=cfg["model_fast"],
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_schema=ADAPT_WORKOUT_SCHEMA,
        use_cache=False,
        fallback_data=fallback_data,
        temperature=0.25,
    )

    data = res.get("data") if isinstance(res.get("data"), dict) else fallback_data
    grounded = validate_and_ground_exercises(
        data.get("exercises") or [],
        ex_map,
        available_band_ids=avail_bands,
    )
    if not grounded:
        grounded = fallback_data["exercises"]

    mod = str(data.get("modality") or fallback_data["modality"]).strip().lower()
    if mod not in VALID_WORKOUT_MODALITIES:
        mod = fallback_data["modality"]

    try:
        est_dur = max(10, min(180, int(data.get("estimated_duration_min") or duration_min or fallback_data["estimated_duration_min"])))
    except Exception:
        est_dur = fallback_data["estimated_duration_min"]

    final_data = {
        "name": str(data.get("name") or fallback_data["name"]).strip(),
        "rationale": str(data.get("rationale") or fallback_data["rationale"]).strip(),
        "modality": mod,
        "estimated_duration_min": est_dur,
        "exercises": grounded,
    }

    return {
        "ok": bool(res.get("ok")),
        "offline": bool(res.get("offline")),
        "configured": bool(res.get("configured")),
        "cached": bool(res.get("cached", False)),
        "model_used": res.get("model_used"),
        "fallback_model_used": bool(res.get("fallback_model_used", False)),
        "error": res.get("error"),
        "data": final_data,
    }


# ---------- Flow 2: Debriefing Pós-Treino ----------


DEBRIEF_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "headline": {"type": "STRING"},
        "verdict": {"type": "STRING"},
        "diet_context_note": {"type": "STRING"},
        "mastery_highlights": {"type": "ARRAY", "items": {"type": "STRING"}},
        "technical_alerts": {"type": "ARRAY", "items": {"type": "STRING"}},
        "next_session_plan": {"type": "ARRAY", "items": {"type": "STRING"}},
        "recovery_tip": {"type": "STRING"},
    },
    "required": [
        "headline",
        "verdict",
        "diet_context_note",
        "mastery_highlights",
        "technical_alerts",
        "next_session_plan",
        "recovery_tip",
    ],
}


def _load_session_detail_for_debrief(maestri_db: MaestriDB, session_id: int) -> dict[str, Any] | None:
    with maestri_db.connect() as conn:
        srow = conn.execute("SELECT * FROM workout_sessions WHERE id = ?", (int(session_id),)).fetchone()
        if not srow:
            return None
        sess = dict(srow)
        set_rows = conn.execute(
            "SELECT * FROM workout_sets WHERE session_id = ? ORDER BY exercise_id ASC, set_number ASC, id ASC",
            (int(session_id),),
        ).fetchall()
        cardio_rows = conn.execute(
            "SELECT * FROM cardio_logs WHERE session_id = ?",
            (int(session_id),),
        ).fetchall()

        # Busca histórico imediato anterior por exercício para detectar progressão real
        prev_by_ex: dict[str, dict[str, Any]] = {}
        ex_ids_in_sess = list({r["exercise_id"] for r in set_rows})
        for eid in ex_ids_in_sess:
            prev_s = conn.execute(
                """
                SELECT ws.id AS sid, ws.session_date
                FROM workout_sessions ws
                JOIN workout_sets st ON st.session_id = ws.id
                WHERE st.exercise_id = ?
                  AND (ws.session_date < ? OR (ws.session_date = ? AND ws.id < ?))
                ORDER BY ws.session_date DESC, ws.id DESC
                LIMIT 1
                """,
                (eid, sess["session_date"], sess["session_date"], int(session_id)),
            ).fetchone()
            if prev_s:
                p_agg = conn.execute(
                    """
                    SELECT
                        COUNT(*) AS sets_count,
                        MAX(CASE WHEN reps_or_sec > 0 THEN reps_or_sec ELSE reps END) AS max_val,
                        SUM(CASE WHEN reps_or_sec > 0 THEN reps_or_sec ELSE reps END) AS total_val,
                        AVG(rpe_p) AS avg_p,
                        AVG(exec_e) AS avg_e
                    FROM workout_sets
                    WHERE session_id = ? AND exercise_id = ?
                    """,
                    (prev_s["sid"], eid),
                ).fetchone()
                prev_by_ex[eid] = {
                    "session_date": prev_s["session_date"],
                    "sets_count": int(p_agg["sets_count"] or 0),
                    "max_val": int(p_agg["max_val"] or 0),
                    "total_val": int(p_agg["total_val"] or 0),
                    "avg_p": round(float(p_agg["avg_p"]), 2) if p_agg["avg_p"] is not None else None,
                    "avg_e": round(float(p_agg["avg_e"]), 2) if p_agg["avg_e"] is not None else None,
                }

    sess["sets"] = [dict(r) for r in set_rows]
    sess["cardio_logs"] = [dict(r) for r in cardio_rows]
    sess["previous_by_exercise"] = prev_by_ex
    return sess


def _build_offline_debrief(sess: dict[str, Any], perfil: dict[str, Any]) -> dict[str, Any]:
    sets = sess.get("sets") or []
    prev_map = sess.get("previous_by_exercise") or {}
    fase = perfil.get("fase_dieta") or "cutting"
    modo_nome = perfil.get("modo_dieta") or "Cutting Padrão"

    grouped: dict[str, list[dict[str, Any]]] = {}
    for st in sets:
        grouped.setdefault(st["exercise_id"], []).append(st)

    highlights: list[str] = []
    alerts: list[str] = []
    next_plan: list[str] = []

    for eid, ex_sets in grouped.items():
        name = ex_sets[0].get("exercise_name") or eid
        vals = [int(s.get("reps_or_sec") or s.get("reps") or 0) for s in ex_sets]
        ps = [float(s.get("rpe_p") if s.get("rpe_p") is not None else 7.5) for s in ex_sets]
        es = [float(s.get("exec_e") if s.get("exec_e") is not None else 8.0) for s in ex_sets]
        avg_p = round(sum(ps) / len(ps), 1)
        avg_e = round(sum(es) / len(es), 1)
        tot_val = sum(vals)
        max_val = max(vals) if vals else 0

        has_alert = any((p >= 9.0 and e <= 6.0) for p, e in zip(ps, es)) or bool(
            any(s.get("technical_failure") for s in ex_sets)
        )
        if has_alert:
            alerts.append(
                f"{name}: sobrecarga com perda técnica (P={avg_p}, E={avg_e}). Consolidar execução com band/menos reps antes de subir carga."
            )
            next_plan.append(f"Em {name}, manter alvo atual ou usar band de assistência até estabilizar E >= 8.0.")
        elif avg_e >= 8.0:
            prev = prev_map.get(eid)
            if prev and (tot_val > prev["total_val"] or max_val > prev["max_val"]):
                highlights.append(
                    f"Progressão Real em {name}: {tot_val} total (máx {max_val}) com média E={avg_e} e P={avg_p}."
                )
            elif avg_p <= 7.5:
                highlights.append(
                    f"{name} com execução limpa (E={avg_e}) e folga de esforço (P={avg_p}) — pronto para evoluir."
                )
                next_plan.append(f"Subir +1–2 reps ou aumentar tensão de band em {name} mantendo E >= 8.0.")
            else:
                highlights.append(f"{name} na Zona Maestri (P={avg_p}, E={avg_e}).")
                next_plan.append(f"Repetir {name} buscando +1 rep limpa na primeira série.")
        else:
            alerts.append(f"{name}: execução abaixo do padrão Maestri (E={avg_e}). Priorize controle excêntrico.")
            next_plan.append(f"Refinar cadência em {name} para elevar E acima de 8.0.")

    if not sets:
        dur = sess.get("duration_min") or 0
        dist = sess.get("distance_km")
        if dist:
            highlights.append(f"Sessão cardio concluída: {dist} km em {dur} min (P={sess.get('avg_rpe_p') or '-'}).")
        else:
            highlights.append(f"Sessão '{sess.get('title') or sess.get('modality')}' registrada ({dur} min).")
        next_plan.append("Manter consistência semanal e hidratar bem após o treino.")

    if fase == "cutting":
        diet_note = (
            f"Em {modo_nome} ({perfil.get('kcal_alvo')} kcal / {perfil.get('prot_alvo_g')}g prot), "
            "preservar carga/reps com E >= 8.0 já é vitória anabólica — evite volume lixo perto da falha suja."
        )
    elif fase == "bulking":
        diet_note = (
            f"Em {modo_nome} ({perfil.get('kcal_alvo')} kcal), o superávit favorece progressão de reps/tensão de band mantendo E >= 8.0."
        )
    else:
        diet_note = f"Em {modo_nome}, equilíbrio ideal para consolidar técnica e avançar nas árvores de skill."

    avg_e_sess = sess.get("avg_exec_e")
    avg_p_sess = sess.get("avg_rpe_p")
    if alerts:
        headline = "Sessão concluída com ponto de atenção técnica (P/E)"
        verdict = f"Houve {len(alerts)} alerta(s) de execução/sobrecarga. Priorize qualidade mecânica na próxima sessão."
    else:
        headline = f"Sessão na Zona Maestri (E={avg_e_sess or '8.0+'} / P={avg_p_sess or '-'})"
        verdict = "Excelente controle técnico e estímulo consistente alinhado ao seu plano atual."

    return {
        "headline": headline,
        "verdict": verdict,
        "diet_context_note": diet_note,
        "mastery_highlights": highlights[:6],
        "technical_alerts": alerts[:5],
        "next_session_plan": next_plan[:5] or ["Manter progressão controlada buscando E >= 8.0 em todas as séries."],
        "recovery_tip": "Garanta a meta proteica e hídrica hoje; se treinar à noite, feche com chá zero cafeína do CháDex.",
    }


async def debriefing_pos_treino(
    base_db: Database,
    maestri_db: MaestriDB,
    session_id: int,
) -> dict[str, Any]:
    sess = _load_session_detail_for_debrief(maestri_db, int(session_id))
    if not sess:
        raise ValueError(f"Sessão de treino #{session_id} não encontrada.")

    cfg = get_ai_config(maestri_db)
    ctx = build_workout_ai_context(base_db, maestri_db)
    fallback_data = _build_offline_debrief(sess, ctx["perfil"])

    system_prompt = (
        "Você é Quíron AI, coach técnico de Calistenia P/E (P=RPE 1-10, E=Execução 1-10). "
        "Faça um debriefing cirúrgico desta sessão recém-concluída. "
        "Regras obrigatórias: "
        "- Em cutting (déficit calórico), manter força/reps com E >= 8.0 é excelente sinal de retenção muscular; alerte contra volume excessivo e falha suja (P >= 9 e E <= 6). "
        "- Em bulking, incentive sobrecarga progressiva limpa (mais reps ou band mais forte mantendo E >= 8.0). "
        "- Compare as séries da sessão com `previous_by_exercise` para destacar Progressão Real ou estagnação. "
        "- Seja direto, técnico e prático em português do Brasil."
    )

    compact_session = {
        "id": sess["id"],
        "date": sess["session_date"],
        "modality": sess["modality"],
        "title": sess["title"],
        "duration_min": sess["duration_min"],
        "bodyweight_kg": sess.get("bodyweight_kg"),
        "distance_km": sess.get("distance_km"),
        "pace_min_km": sess.get("pace_min_km"),
        "avg_rpe_p": sess.get("avg_rpe_p"),
        "avg_exec_e": sess.get("avg_exec_e"),
        "notes": sess.get("notes"),
        "sets": [
            {
                "exercise_id": st["exercise_id"],
                "exercise_name": st["exercise_name"],
                "set_number": st["set_number"],
                "reps_or_sec": st.get("reps_or_sec") or st.get("reps"),
                "band_id": st.get("band_id"),
                "band_mode": st.get("band_mode"),
                "effective_load_kg": st.get("effective_load_kg"),
                "rpe_p": st["rpe_p"],
                "exec_e": st["exec_e"],
                "technical_failure": bool(st.get("technical_failure")),
            }
            for st in (sess.get("sets") or [])
        ],
        "cardio_logs": sess.get("cardio_logs") or [],
        "previous_by_exercise": sess.get("previous_by_exercise") or {},
    }

    user_prompt = json.dumps(
        {
            "sessao": compact_session,
            "perfil": ctx["perfil"],
            "equipamentos_disponiveis": ctx["equipamentos_disponiveis"],
            "ultimos_7_dias_treinos": ctx["ultimos_7_dias_treinos"],
        },
        ensure_ascii=False,
    )

    res = await _execute_ai_feature(
        maestri_db=maestri_db,
        feature="workout_debrief",
        model=cfg["model_fast"],
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_schema=DEBRIEF_SCHEMA,
        cache_context={"session_id": int(session_id), "sets": compact_session["sets"], "mode": ctx["perfil"].get("modo_dieta_id")},
        use_cache=True,
        fallback_data=fallback_data,
        temperature=0.25,
    )

    data = res.get("data") if isinstance(res.get("data"), dict) else fallback_data
    debrief_payload = {
        **data,
        "session_id": int(session_id),
        "generated_at": _now_iso(),
        "model_used": res.get("model_used") or "offline_maestri",
    }

    # Salva o debriefing estruturado em workout_sessions.ai_debriefing
    with maestri_db.connect() as conn:
        conn.execute(
            "UPDATE workout_sessions SET ai_debriefing = ? WHERE id = ?",
            (json.dumps(debrief_payload, ensure_ascii=False), int(session_id)),
        )

    return {
        "ok": bool(res.get("ok")),
        "offline": bool(res.get("offline")),
        "configured": bool(res.get("configured")),
        "cached": bool(res.get("cached", False)),
        "model_used": res.get("model_used"),
        "fallback_model_used": bool(res.get("fallback_model_used", False)),
        "error": res.get("error"),
        "saved_to_session": True,
        "data": debrief_payload,
    }


# ---------- Flow 3: Gerar Roadmap de Skill (4 Semanas) ----------


ROADMAP_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "skill_id": {"type": "STRING"},
        "skill_name": {"type": "STRING"},
        "current_stage_summary": {"type": "STRING"},
        "band_strategy": {"type": "STRING"},
        "mastery_gate_tip": {"type": "STRING"},
        "weeks": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "week": {"type": "INTEGER"},
                    "focus": {"type": "STRING"},
                    "frequency_per_week": {"type": "INTEGER"},
                    "target_p": {"type": "NUMBER"},
                    "target_e": {"type": "NUMBER"},
                    "milestone": {"type": "STRING"},
                    "exercises": {
                        "type": "ARRAY",
                        "items": {
                            "type": "OBJECT",
                            "properties": {
                                "exercise_id": {"type": "STRING"},
                                "sets": {"type": "INTEGER"},
                                "target_min": {"type": "INTEGER"},
                                "target_max": {"type": "INTEGER"},
                                "rest_sec": {"type": "INTEGER"},
                                "band_mode": {"type": "STRING"},
                                "band_id": {"type": "STRING"},
                                "target_p": {"type": "NUMBER"},
                                "target_e": {"type": "NUMBER"},
                                "notes": {"type": "STRING"},
                            },
                            "required": [
                                "exercise_id",
                                "sets",
                                "target_min",
                                "target_max",
                                "rest_sec",
                                "band_mode",
                                "target_p",
                                "target_e",
                                "notes",
                            ],
                        },
                    },
                },
                "required": [
                    "week",
                    "focus",
                    "frequency_per_week",
                    "target_p",
                    "target_e",
                    "milestone",
                    "exercises",
                ],
            },
        },
    },
    "required": [
        "skill_id",
        "skill_name",
        "current_stage_summary",
        "band_strategy",
        "mastery_gate_tip",
        "weeks",
    ],
}


def _trace_skill_chain_to_root(
    skill_id: str,
    ex_map: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """Percorre prev_exercise_id do alvo até a raiz e devolve na ordem [raiz -> ... -> alvo]."""
    chain_rev: list[dict[str, Any]] = []
    visited: set[str] = set()
    curr_id: str | None = skill_id
    while curr_id and curr_id in ex_map and curr_id not in visited:
        visited.add(curr_id)
        ex = ex_map[curr_id]
        chain_rev.append(ex)
        curr_id = ex.get("prev_exercise_id")
    chain_rev.reverse()
    return chain_rev


def _build_offline_roadmap(
    target_ex: dict[str, Any],
    chain: list[dict[str, Any]],
    ex_map: dict[str, dict[str, Any]],
    avail_bands: set[str],
) -> dict[str, Any]:
    tree = target_ex.get("progression_tree") or ""
    same_tree = [
        ex for ex in ex_map.values()
        if ex.get("progression_tree") == tree and ex["id"] != target_ex["id"]
    ]
    same_tree.sort(key=lambda e: int(e.get("level") or 2))

    # Seleciona degraus da cadeia prev -> alvo
    prev_1 = chain[-2] if len(chain) >= 2 else target_ex
    prev_2 = chain[-3] if len(chain) >= 3 else prev_1
    support = next(
        (ex for ex in same_tree if ex["id"] not in {target_ex["id"], prev_1["id"], prev_2["id"]}),
        None,
    )

    band_med = _pick_default_band(avail_bands, "band_media")
    band_light = _pick_default_band(avail_bands, "band_leve")

    def _mk_ex(ex: dict[str, Any], sets: int, tp: float, te: float, bmode: str, bid: str | None, note: str) -> dict[str, Any]:
        reps = max(1, int(ex.get("default_reps") or 8))
        return {
            "exercise_id": ex["id"],
            "sets": sets,
            "target_min": max(1, reps - 2 if reps > 4 else reps),
            "target_max": reps,
            "rest_sec": int(ex.get("default_rest_sec") or 120),
            "band_mode": bmode if bid else "nenhum",
            "band_id": bid if bmode != "nenhum" else None,
            "target_p": tp,
            "target_e": te,
            "notes": note,
        }

    can_assist_target = target_ex.get("band_usage") in ("assistencia", "ambos", "obrigatorio")
    assist_mode = "assistencia" if (can_assist_target and band_med) else "nenhum"

    week1_raw = [
        _mk_ex(prev_2, 3, 7.5, 8.5, "nenhum", None, "Base técnica e controle escapular/articular."),
        _mk_ex(prev_1, 4, 8.0, 8.5, "nenhum", None, "Consolidar volume limpo no degrau anterior."),
    ]
    if support:
        week1_raw.append(_mk_ex(support, 3, 7.5, 8.5, "resistencia" if support.get("band_usage") == "obrigatorio" else "nenhum", band_light, "Acessório específico da mesma árvore."))

    week2_raw = [
        _mk_ex(target_ex, 3, 7.5, 8.5, assist_mode, band_med if assist_mode != "nenhum" else None, "Primeiro contato específico controlando cadência e postura."),
        _mk_ex(prev_1, 4, 8.0, 8.5, "nenhum", None, "Manter força de base sem perder execução."),
    ]
    if support:
        week2_raw.append(_mk_ex(support, 3, 8.0, 8.5, "resistencia" if support.get("band_usage") == "obrigatorio" else "nenhum", band_med, "Fortalecimento complementar."))

    week3_raw = [
        _mk_ex(target_ex, 4, 8.5, 8.0, assist_mode, band_light if assist_mode != "nenhum" else None, "Reduzir assistência da band e buscar amplitude completa."),
        _mk_ex(prev_1, 3, 8.5, 8.0, "resistencia" if (prev_1.get("band_usage") in ("resistencia", "ambos") and band_light) else "nenhum", band_light, "Sobrecarga controlada para transferir força ao alvo."),
    ]

    week4_raw = [
        _mk_ex(target_ex, 4, 8.5, 8.5, "nenhum" if target_ex.get("band_usage") != "obrigatorio" else assist_mode, band_light if target_ex.get("band_usage") == "obrigatorio" else None, f"Teste Mastery Gate: {target_ex.get('mastery_criteria') or 'E >= 8.0'}."),
        _mk_ex(prev_1, 2, 7.0, 9.0, "nenhum", None, "Manutenção leve para chegar fresco ao teste."),
    ]

    weeks_spec = [
        (1, "Fundação & Controle Técnico", 2, 7.5, 8.5, f"Fechar todas as séries de {prev_1['name']} com E >= 8.5.", week1_raw),
        (2, "Adaptação Específica com Band", 3, 8.0, 8.5, f"Executar {target_ex['name']} com assistência controlada mantendo postura limpa.", week2_raw),
        (3, "Progressão de Intensidade & Redução de Band", 3, 8.5, 8.0, "Migrar para band mais leve ou livre sem cair abaixo de E=8.0.", week3_raw),
        (4, "Consolidação & Teste de Mastery Gate", 2, 8.5, 8.5, f"Bater o critério '{target_ex.get('mastery_criteria') or '3x8 E>=8'}' em 2 sessões consecutivas.", week4_raw),
    ]

    weeks_out: list[dict[str, Any]] = []
    for w_num, focus, freq, tp, te, mile, raw_exs in weeks_spec:
        weeks_out.append(
            {
                "week": w_num,
                "focus": focus,
                "frequency_per_week": freq,
                "target_p": tp,
                "target_e": te,
                "milestone": mile,
                "exercises": validate_and_ground_exercises(raw_exs, ex_map, available_band_ids=avail_bands),
            }
        )

    return {
        "skill_id": target_ex["id"],
        "skill_name": target_ex["name"],
        "tree_path": [
            {"exercise_id": c["id"], "name": c["name"], "level": int(c.get("level") or 2), "status": c.get("status") or "desbloqueado"}
            for c in chain
        ],
        "current_stage_summary": (
            f"Caminho da árvore '{tree}' possui {len(chain)} degrau(s) até {target_ex['name']} "
            f"(Nível {target_ex.get('level')}, critério: {target_ex.get('mastery_criteria')})."
        ),
        "band_strategy": (
            "Comece com Band Média para mapear o padrão motor sem falha técnica, migre para Band Leve na semana 3 e teste livre na semana 4."
            if avail_bands
            else "Evolua por excêntricas lentas e consolidação total do degrau anterior antes de subir carga."
        ),
        "mastery_gate_tip": f"Mastery Gate: cumpra '{target_ex.get('mastery_criteria') or 'meta de reps/tempo'}' com média E >= 8.0 em 2 sessões consecutivas.",
        "weeks": weeks_out,
    }


async def gerar_roadmap_skill(
    base_db: Database,
    maestri_db: MaestriDB,
    skill_id: str,
) -> dict[str, Any]:
    ex_map = _load_exercises_map(maestri_db)
    target_ex = ex_map.get(str(skill_id or "").strip())
    if not target_ex:
        raise ValueError(f"Skill/exercício '{skill_id}' não encontrado na base local.")

    cfg = get_ai_config(maestri_db)
    ctx = build_workout_ai_context(base_db, maestri_db)
    avail_bands = _available_band_ids(maestri_db)
    chain = _trace_skill_chain_to_root(target_ex["id"], ex_map)

    fallback_data = _build_offline_roadmap(target_ex, chain, ex_map, avail_bands)

    system_prompt = (
        "Você é Quíron AI, especialista em progressões de Calistenia (Skill Trees) com Resistance Bands e método P/E. "
        "Crie um roadmap estruturado de EXATAMENTE 4 semanas (week 1, 2, 3, 4) para conquistar o `skill_alvo`. "
        "Regras obrigatórias: "
        "1) Use EXCLUSIVAMENTE exercise_id presentes em `catalogo_exercicios_ids`. "
        "2) Respeite `cadeia_arvore` (da raiz até o skill alvo) e `equipamentos_disponiveis`. "
        "3) Defina progressão clara de bands (assistência decrescente ou resistência crescente) e metas semanais de P e E (sempre E >= 8.0). "
        "4) Adapte o volume à `fase_dieta` do usuário. "
        "Responda estritamente no JSON especificado em português do Brasil."
    )

    user_prompt = json.dumps(
        {
            "skill_alvo": {
                "id": target_ex["id"],
                "name": target_ex["name"],
                "level": target_ex.get("level"),
                "progression_tree": target_ex.get("progression_tree"),
                "metric_type": target_ex.get("metric_type"),
                "band_usage": target_ex.get("band_usage"),
                "mastery_criteria": target_ex.get("mastery_criteria"),
                "maestri_cues": target_ex.get("maestri_cues"),
                "status": target_ex.get("status"),
            },
            "cadeia_arvore": [
                {
                    "id": c["id"],
                    "name": c["name"],
                    "level": c.get("level"),
                    "status": c.get("status"),
                    "band_usage": c.get("band_usage"),
                    "mastery_criteria": c.get("mastery_criteria"),
                }
                for c in chain
            ],
            "contexto": ctx,
        },
        ensure_ascii=False,
    )

    res = await _execute_ai_feature(
        maestri_db=maestri_db,
        feature="workout_roadmap",
        model=cfg["model_fast"],
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_schema=ROADMAP_SCHEMA,
        cache_context={"skill_id": target_ex["id"], "status": target_ex.get("status"), "bands": sorted(avail_bands)},
        use_cache=True,
        fallback_data=fallback_data,
        temperature=0.25,
    )

    data = res.get("data") if isinstance(res.get("data"), dict) else fallback_data
    raw_weeks = data.get("weeks") or []
    cleaned_weeks: list[dict[str, Any]] = []
    for idx in range(4):
        fb_w = fallback_data["weeks"][idx]
        rw = raw_weeks[idx] if idx < len(raw_weeks) and isinstance(raw_weeks[idx], dict) else fb_w
        grounded_exs = validate_and_ground_exercises(
            rw.get("exercises") or [],
            ex_map,
            available_band_ids=avail_bands,
        )
        if not grounded_exs:
            grounded_exs = fb_w["exercises"]
        cleaned_weeks.append(
            {
                "week": idx + 1,
                "focus": str(rw.get("focus") or fb_w["focus"]).strip(),
                "frequency_per_week": max(1, min(6, int(rw.get("frequency_per_week") or fb_w["frequency_per_week"]))),
                "target_p": round(max(1.0, min(10.0, float(rw.get("target_p") or fb_w["target_p"]))), 1),
                "target_e": round(max(1.0, min(10.0, float(rw.get("target_e") or fb_w["target_e"]))), 1),
                "milestone": str(rw.get("milestone") or fb_w["milestone"]).strip(),
                "exercises": grounded_exs,
            }
        )

    final_data = {
        "skill_id": target_ex["id"],
        "skill_name": target_ex["name"],
        "tree_path": fallback_data["tree_path"],
        "current_stage_summary": str(data.get("current_stage_summary") or fallback_data["current_stage_summary"]).strip(),
        "band_strategy": str(data.get("band_strategy") or fallback_data["band_strategy"]).strip(),
        "mastery_gate_tip": str(data.get("mastery_gate_tip") or fallback_data["mastery_gate_tip"]).strip(),
        "weeks": cleaned_weeks,
    }

    return {
        "ok": bool(res.get("ok")),
        "offline": bool(res.get("offline")),
        "configured": bool(res.get("configured")),
        "cached": bool(res.get("cached", False)),
        "model_used": res.get("model_used"),
        "fallback_model_used": bool(res.get("fallback_model_used", False)),
        "error": res.get("error"),
        "data": final_data,
    }


# ---------- Flow 4: Substituir Exercício em Tempo Real ----------


SWAP_EXERCISE_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "strategy_summary": {"type": "STRING"},
        "substitutes": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "exercise_id": {"type": "STRING"},
                    "sets": {"type": "INTEGER"},
                    "target_min": {"type": "INTEGER"},
                    "target_max": {"type": "INTEGER"},
                    "rest_sec": {"type": "INTEGER"},
                    "band_mode": {"type": "STRING"},
                    "band_id": {"type": "STRING"},
                    "target_p": {"type": "NUMBER"},
                    "target_e": {"type": "NUMBER"},
                    "swap_rationale": {"type": "STRING"},
                    "difficulty_delta": {"type": "STRING"},
                },
                "required": [
                    "exercise_id",
                    "sets",
                    "target_min",
                    "target_max",
                    "rest_sec",
                    "band_mode",
                    "target_p",
                    "target_e",
                    "swap_rationale",
                    "difficulty_delta",
                ],
            },
        },
    },
    "required": ["strategy_summary", "substitutes"],
}


def _select_offline_substitutes(
    orig: dict[str, Any],
    reason: str,
    ex_map: dict[str, dict[str, Any]],
    avail_bands: set[str],
    avail_eq_ids: set[str],
) -> tuple[str, list[dict[str, Any]]]:
    r_norm = _norm_text(reason)
    orig_id = orig["id"]
    orig_level = int(orig.get("level") or 2)
    orig_pattern = str(orig.get("pattern") or "")
    orig_tree = str(orig.get("progression_tree") or "")

    want_easier = any(k in r_norm for k in ("dificil", "pesad", "nao consigo", "falh", "muito forte", "regred"))
    want_harder = any(k in r_norm for k in ("facil", "leve", "sobr", "evolu", "progred", "desafio"))
    no_bar = any(k in r_norm for k in ("sem barra", "barra", "viagem"))
    joint_pain = any(k in r_norm for k in ("dor", "ombro", "punho", "joelho", "cotovelo", "lombar", "articul", "desconfort"))

    band_med = _pick_default_band(avail_bands, "band_media")
    band_light = _pick_default_band(avail_bands, "band_leve")

    candidates: list[tuple[float, dict[str, Any], str, str, str, str | None]] = []
    # (score, ex, rationale, diff_delta, band_mode, band_id)

    for eid, ex in ex_map.items():
        if eid == orig_id:
            continue
        req = set(ex.get("equipment_required") or [])
        if no_bar and "barra_porta" in req:
            continue
        # Penaliza se exige equipamento não disponível
        missing_eq = [e for e in req if e not in avail_eq_ids]
        score = 0.0
        if ex.get("pattern") == orig_pattern:
            score += 50.0
        if ex.get("progression_tree") == orig_tree:
            score += 30.0
        # Sobreposição de músculos primários
        orig_m = set(orig.get("primary_muscles") or [])
        ex_m = set(ex.get("primary_muscles") or [])
        if orig_m and ex_m:
            score += 12.0 * len(orig_m & ex_m)
        if missing_eq:
            score -= 40.0

        lvl = int(ex.get("level") or 2)
        bmode = "resistencia" if ex.get("band_usage") == "obrigatorio" else "nenhum"
        bid = band_light if bmode != "nenhum" else None
        delta_lbl = "similar"
        rat = f"Mantém o padrão motor '{orig_pattern}' com estímulo equivalente."

        if want_easier:
            if eid == orig.get("prev_exercise_id"):
                score += 60.0
                rat = "Degrau imediatamente anterior na mesma árvore de progressão — reduz carga preservando técnica."
                delta_lbl = "mais_facil"
            elif lvl < orig_level:
                score += 25.0 - abs(orig_level - lvl) * 4.0
                rat = "Variação mais acessível no mesmo padrão para manter E >= 8.0."
                delta_lbl = "mais_facil"
            elif ex.get("band_usage") in ("assistencia", "ambos") and band_med:
                score += 20.0
                bmode = "assistencia"
                bid = band_med
                rat = "Variação assistida com band para aliviar carga mantendo o gesto motor."
                delta_lbl = "mais_facil"
        elif want_harder:
            if eid == orig.get("next_exercise_id"):
                score += 60.0
                rat = "Próximo degrau oficial da árvore de progressão para aumentar estímulo."
                delta_lbl = "mais_dificil"
            elif lvl > orig_level:
                score += 25.0 - abs(lvl - orig_level) * 4.0
                rat = "Progressão mais exigente no mesmo padrão mantendo foco Maestri."
                delta_lbl = "mais_dificil"
            elif ex.get("band_usage") in ("resistencia", "ambos", "obrigatorio") and band_med:
                score += 18.0
                bmode = "resistencia"
                bid = band_med
                rat = "Adiciona sobrecarga progressiva com band mantendo o padrão."
                delta_lbl = "mais_dificil"
        elif joint_pain:
            if lvl <= orig_level:
                score += 20.0
            if ex.get("band_usage") in ("obrigatorio", "assistencia"):
                score += 18.0
                bmode = "assistencia" if ex.get("band_usage") == "assistencia" else "resistencia"
                bid = band_light
            rat = "Opção com menor estresse articular e controle suave de tensão com band — interrompa se houver dor aguda."
            delta_lbl = "mais_facil" if lvl < orig_level else "similar"
        elif no_bar:
            if ex.get("band_usage") in ("obrigatorio", "resistencia"):
                score += 22.0
                bmode = "resistencia"
                bid = band_med
            rat = "Substituto sem barra fixa usando chão/bands no mesmo grupo muscular."
            delta_lbl = "similar" if lvl == orig_level else ("mais_facil" if lvl < orig_level else "mais_dificil")
        else:
            if eid in (orig.get("prev_exercise_id"), orig.get("next_exercise_id")):
                score += 25.0
            score -= abs(lvl - orig_level) * 5.0
            delta_lbl = "similar" if lvl == orig_level else ("mais_facil" if lvl < orig_level else "mais_dificil")

        if score > 15.0:
            candidates.append((score, ex, rat, delta_lbl, bmode, bid))

    candidates.sort(key=lambda x: (-x[0], x[1]["id"]))
    top3_raw: list[dict[str, Any]] = []
    for _sc, ex, rat, delta_lbl, bmode, bid in candidates[:3]:
        reps = max(1, int(ex.get("default_reps") or 10))
        top3_raw.append(
            {
                "exercise_id": ex["id"],
                "sets": int(ex.get("default_sets") or 3),
                "target_min": max(1, reps - 2 if reps > 6 else reps),
                "target_max": reps,
                "rest_sec": int(ex.get("default_rest_sec") or 90),
                "band_mode": bmode,
                "band_id": bid,
                "target_p": 7.5 if joint_pain else 8.0,
                "target_e": 9.0 if joint_pain else 8.5,
                "swap_rationale": rat,
                "difficulty_delta": delta_lbl,
            }
        )

    grounded = validate_and_ground_exercises(top3_raw, ex_map, available_band_ids=avail_bands)

    if joint_pain:
        strategy = f"Substituição protetiva para '{orig['name']}' priorizando conforto articular e controle técnico (E >= 8.5)."
    elif no_bar:
        strategy = f"Substituição de '{orig['name']}' sem uso de barra fixa mantendo o padrão '{orig_pattern}'."
    elif want_easier:
        strategy = f"Regressão inteligente de '{orig['name']}' (degrau anterior / assistência com band) para restaurar E >= 8.0."
    elif want_harder:
        strategy = f"Progressão de '{orig['name']}' (próximo degrau / sobrecarga com band) para aumentar o estímulo."
    else:
        strategy = f"3 substitutos válidos para '{orig['name']}' preservando o padrão '{orig_pattern}'."

    return strategy, grounded


async def substituir_exercicio_em_tempo_real(
    base_db: Database,
    maestri_db: MaestriDB,
    exercise_id: str,
    reason: str = "",
) -> dict[str, Any]:
    ex_map = _load_exercises_map(maestri_db)
    orig = ex_map.get(str(exercise_id or "").strip())
    if not orig:
        raise ValueError(f"Exercício '{exercise_id}' não encontrado na base local.")

    clean_reason = (reason or "").strip() or "Substituir preservando o padrão motor e equipamentos disponíveis."
    cfg = get_ai_config(maestri_db)
    ctx = build_workout_ai_context(base_db, maestri_db)
    avail_bands = _available_band_ids(maestri_db)
    avail_eq_ids = {eq["id"] for eq in ctx["equipamentos_disponiveis"]}

    fb_strategy, fb_subs = _select_offline_substitutes(orig, clean_reason, ex_map, avail_bands, avail_eq_ids)
    fallback_data = {
        "original_exercise_id": orig["id"],
        "original_exercise_name": orig["name"],
        "reason": clean_reason,
        "strategy_summary": fb_strategy,
        "substitutes": fb_subs,
    }

    # Lista focada de candidatos do mesmo padrão/árvore para resposta rápida e precisa
    same_family = [
        {
            "id": ex["id"],
            "name": ex["name"],
            "pattern": ex.get("pattern"),
            "progression_tree": ex.get("progression_tree"),
            "level": ex.get("level"),
            "metric_type": ex.get("metric_type"),
            "band_usage": ex.get("band_usage"),
            "equipment_required": ex.get("equipment_required"),
        }
        for ex in ex_map.values()
        if ex["id"] != orig["id"]
        and (ex.get("pattern") == orig.get("pattern") or ex.get("progression_tree") == orig.get("progression_tree"))
    ]

    system_prompt = (
        "Você é Quíron AI atuando durante um treino ao vivo. "
        "Retorne EXATAMENTE 3 substitutos válidos para o exercício atual preservando o padrão motor e respeitando o motivo informado "
        "(ex.: dor articular -> menor impacto; sem barra -> chão/bands; muito difícil -> regredir via prev_exercise_id ou band de assistência; muito fácil -> progredir via next_exercise_id ou band de resistência). "
        "REGRA ABSOLUTA: Use EXCLUSIVAMENTE `exercise_id` presentes em `candidatos_validos` (nunca invente IDs e nunca repita o exercício original). "
        "`difficulty_delta` deve ser 'mais_facil', 'similar' ou 'mais_dificil'. "
        "Responda estritamente no JSON especificado em português do Brasil."
    )

    user_prompt = json.dumps(
        {
            "exercicio_original": {
                "id": orig["id"],
                "name": orig["name"],
                "pattern": orig.get("pattern"),
                "progression_tree": orig.get("progression_tree"),
                "level": orig.get("level"),
                "prev_exercise_id": orig.get("prev_exercise_id"),
                "next_exercise_id": orig.get("next_exercise_id"),
                "band_usage": orig.get("band_usage"),
            },
            "motivo": clean_reason,
            "equipamentos_disponiveis": ctx["equipamentos_disponiveis"],
            "candidatos_validos": same_family or ctx["catalogo_exercicios_ids"],
        },
        ensure_ascii=False,
    )

    res = await _execute_ai_feature(
        maestri_db=maestri_db,
        feature="workout_swap_exercise",
        model=cfg["model_fast"],
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_schema=SWAP_EXERCISE_SCHEMA,
        use_cache=False,
        fallback_data=fallback_data,
        temperature=0.2,
    )

    data = res.get("data") if isinstance(res.get("data"), dict) else fallback_data
    grounded = validate_and_ground_exercises(
        data.get("substitutes") or [],
        ex_map,
        available_band_ids=avail_bands,
    )
    # Remove eventual auto-referência ao exercício original
    grounded = [g for g in grounded if g["exercise_id"] != orig["id"]]

    # Completa até 3 substitutos válidos a partir do fallback determinístico se faltarem
    existing_ids = {g["exercise_id"] for g in grounded}
    for fb in fb_subs:
        if len(grounded) >= 3:
            break
        if fb["exercise_id"] not in existing_ids and fb["exercise_id"] != orig["id"]:
            grounded.append(fb)
            existing_ids.add(fb["exercise_id"])

    final_data = {
        "original_exercise_id": orig["id"],
        "original_exercise_name": orig["name"],
        "reason": clean_reason,
        "strategy_summary": str(data.get("strategy_summary") or fb_strategy).strip(),
        "substitutes": grounded[:3],
    }

    return {
        "ok": bool(res.get("ok")),
        "offline": bool(res.get("offline")),
        "configured": bool(res.get("configured")),
        "cached": bool(res.get("cached", False)),
        "model_used": res.get("model_used"),
        "fallback_model_used": bool(res.get("fallback_model_used", False)),
        "error": res.get("error"),
        "data": final_data,
    }


# ---------- Flow 5: Revisão Semanal Treino x Dieta x Balança ----------


WEEKLY_REVIEW_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "headline": {"type": "STRING"},
        "status_tag": {"type": "STRING"},
        "weight_vs_strength_analysis": {"type": "STRING"},
        "diet_impact_analysis": {"type": "STRING"},
        "signals": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "type": {"type": "STRING"},
                    "severity": {"type": "STRING"},
                    "title": {"type": "STRING"},
                    "detail": {"type": "STRING"},
                },
                "required": ["type", "severity", "title", "detail"],
            },
        },
        "action_plan": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "priority": {"type": "INTEGER"},
                    "area": {"type": "STRING"},
                    "action": {"type": "STRING"},
                    "why": {"type": "STRING"},
                },
                "required": ["priority", "area", "action", "why"],
            },
        },
        "next_week_focus": {"type": "STRING"},
    },
    "required": [
        "headline",
        "status_tag",
        "weight_vs_strength_analysis",
        "diet_impact_analysis",
        "signals",
        "action_plan",
        "next_week_focus",
    ],
}


def _build_offline_weekly_review(ctx: dict[str, Any]) -> dict[str, Any]:
    perfil = ctx["perfil"]
    wk = ctx["ultimos_7_dias_treinos"]

    fase = perfil.get("fase_dieta") or "cutting"
    delta_w = perfil.get("delta_semanal_kg")
    avg_e = wk.get("media_e_7d")
    avg_p = wk.get("media_p_7d")
    progs = int(wk.get("progressoes_reais_7d") or 0)
    alerts = int(wk.get("alertas_tecnicos_7d") or 0)
    total_sess = int(wk.get("total_sessoes") or 0)
    adherence = perfil.get("adesao_dieta_7d_pct")

    signals: list[dict[str, Any]] = []
    actions: list[dict[str, Any]] = []

    strength_drop = (
        fase == "cutting"
        and (
            alerts >= 1
            or (avg_e is not None and avg_e < 7.5)
            or (avg_p is not None and avg_p >= 9.0)
            or (delta_w is not None and delta_w < -0.9)
        )
    )
    positive_recomp = (
        (progs >= 1 or (avg_e is not None and avg_e >= 8.0))
        and alerts == 0
        and (delta_w is None or -0.7 <= delta_w <= 0.15)
        and total_sess >= 2
    )

    if strength_drop:
        status_tag = "alerta_deficit_forca"
        headline = "Atenção: sinais de fadiga ou déficit agressivo pressionando técnica/força"
        signals.append(
            {
                "type": "deficit_strength_alert",
                "severity": "warning",
                "title": "Possível queda de força/execução no déficit",
                "detail": (
                    f"Fase {perfil.get('modo_dieta')} com {alerts} alerta(s) técnico(s), média E={avg_e or '-'}, "
                    f"P={avg_p or '-'} e variação semanal de peso {delta_w if delta_w is not None else 'N/D'} kg."
                ),
            }
        )
        actions.append(
            {
                "priority": 1,
                "area": "treino",
                "action": "Reduzir 1 série acessória nos exercícios com P >= 9 ou usar band de assistência até E >= 8.0.",
                "why": "Em déficit, preservar intensidade técnica supera acumular fadiga neural.",
            }
        )
        actions.append(
            {
                "priority": 2,
                "area": "dieta",
                "action": "Garantir 100% da meta de proteína e considerar migrar para Cutting Leve se queda persistir por 2 semanas.",
                "why": "Protege massa magra e recuperação entre sessões.",
            }
        )
    elif positive_recomp:
        status_tag = "recomposicao_positiva"
        headline = "Recomposição corporal positiva: peso sob controle com força limpa (E >= 8)"
        signals.append(
            {
                "type": "positive_recomp",
                "severity": "success",
                "title": "Sinal de recomposição corporal positiva",
                "detail": (
                    f"{total_sess} treino(s) na semana, {progs} progressão(ões) real(is), média E={avg_e or '8.0+'} "
                    f"e curva de peso normalizado em {perfil.get('tendencia_7d_kg') or perfil.get('peso_ativo_kg')} kg."
                ),
            }
        )
        actions.append(
            {
                "priority": 1,
                "area": "treino",
                "action": "Manter estrutura atual e testar +1 rep ou tensão de band nos exercícios com P <= 7.5 e E >= 8.5.",
                "why": "Você está progredindo força mesmo sem ganhar gordura.",
            }
        )
    else:
        status_tag = "estavel"
        headline = f"Semana consistente: {total_sess} treino(s) registrados e dieta em {perfil.get('modo_dieta')}"
        signals.append(
            {
                "type": "weekly_baseline",
                "severity": "info",
                "title": "Panorama consolidado da semana",
                "detail": f"Peso ativo {perfil.get('peso_ativo_kg')} kg | Adesão dieta 7d: {adherence if adherence is not None else 'N/D'}% | Treinos: {total_sess}.",
            }
        )
        actions.append(
            {
                "priority": 1,
                "area": "consistencia",
                "action": "Registrar séries com P/E em todas as sessões e manter checklist diário de refeições.",
                "why": "Dados completos calibram o Mastery Gate e o cruzamento balança x treino.",
            }
        )

    if len(wk.get("corrida_futebol") or []) >= 2:
        signals.append(
            {
                "type": "leg_load",
                "severity": "info",
                "title": "Carga combinada em inferiores (Corrida/Futebol)",
                "detail": f"{len(wk['corrida_futebol'])} sessão(ões) de cardio/futebol nos últimos 7 dias — priorize mobilidade de tornozelo e posterior.",
            }
        )
        actions.append(
            {
                "priority": len(actions) + 1,
                "area": "recuperacao",
                "action": "Incluir 10–15 min de pré-hab (dorsiflexão de tornozelo + panturrilha/posterior) antes ou pós-corrida.",
                "why": "Previne canelite e sobrecarga de isquiotibiais.",
            }
        )

    return {
        "headline": headline,
        "status_tag": status_tag,
        "weight_vs_strength_analysis": (
            f"Peso ativo em {perfil.get('peso_ativo_kg')} kg (7d: {perfil.get('tendencia_7d_kg')} kg, EMA: {perfil.get('tendencia_ema_kg')} kg, "
            f"ritmo semanal: {delta_w if delta_w is not None else 'N/D'} kg/sem) cruzado com {total_sess} treino(s), "
            f"média E={avg_e if avg_e is not None else 'N/D'} e P={avg_p if avg_p is not None else 'N/D'}."
        ),
        "diet_impact_analysis": (
            f"Modo ativo: {perfil.get('modo_dieta')} ({perfil.get('kcal_alvo')} kcal, {perfil.get('prot_alvo_g')}g proteína, "
            f"adesão 7d: {adherence if adherence is not None else 'N/D'}%)."
        ),
        "signals": signals,
        "action_plan": actions[:4],
        "next_week_focus": (
            "Consolidar técnica E >= 8.0, bater proteína diária e manter consistência nas 3–4 sessões planejadas."
        ),
    }


async def revisao_semanal_treino_dieta(
    base_db: Database,
    maestri_db: MaestriDB,
    force_refresh: bool = False,
) -> dict[str, Any]:
    cfg = get_ai_config(maestri_db)
    ctx = build_workout_ai_context(base_db, maestri_db)
    fallback_data = _build_offline_weekly_review(ctx)

    system_prompt = (
        "Você é Quíron AI, estrategista sênior de recomposição corporal e performance em calistenia. "
        "Faça a revisão semanal cruzando: curva de peso normalizado (7d/EMA e delta semanal), adesão e fase da dieta (cutting/manutenção/bulking), "
        "volume de treinos, médias P (esforço) e E (execução), progressões reais, alertas técnicos e carga de corrida/futebol. "
        "REGRA OBRIGATÓRIA: Detecte explicitamente se o déficit calórico está derrubando força/execução (alerta) OU se há recomposição corporal positiva "
        "(peso estável ou caindo mantendo/subindo força com E >= 8.0). "
        "Entregue um plano de 1 a 3 ajustes cirúrgicos para a próxima semana em português do Brasil."
    )

    compact_ctx = {
        "data_hoje": ctx["data_hoje"],
        "perfil": ctx["perfil"],
        "ultimos_7_dias_treinos": ctx["ultimos_7_dias_treinos"],
        "status_arvores": ctx["status_arvores"][:25],
    }

    res = await _execute_ai_feature(
        maestri_db=maestri_db,
        feature="workout_weekly_review",
        model=cfg["model_deep"],
        system_prompt=system_prompt,
        user_prompt=json.dumps(compact_ctx, ensure_ascii=False),
        response_schema=WEEKLY_REVIEW_SCHEMA,
        cache_context=compact_ctx,
        use_cache=True,
        force_refresh=bool(force_refresh),
        fallback_data=fallback_data,
        temperature=0.25,
    )

    data = res.get("data") if isinstance(res.get("data"), dict) else fallback_data
    return {
        "ok": bool(res.get("ok")),
        "offline": bool(res.get("offline")),
        "configured": bool(res.get("configured")),
        "cached": bool(res.get("cached", False)),
        "model_used": res.get("model_used"),
        "fallback_model_used": bool(res.get("fallback_model_used", False)),
        "error": res.get("error"),
        "data": data,
    }
