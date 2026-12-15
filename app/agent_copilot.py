from __future__ import annotations

from datetime import datetime, timezone
import json
import re
from typing import Any

from app.biometrics import log_hydration, update_biometrics
from app.chadex import (
    _load_custom_blends,
    create_custom_blend,
    create_tea_jar,
    delete_custom_blend,
    delete_tea_jar,
    drink_blend,
    get_blend_by_id,
    get_chadex_overview,
    list_tea_jars,
    update_tea_blend,
    update_tea_jar,
)
from app.chadex_v3 import restock_tea_jar
from app.database import Database
from app.gemini_service import (
    _execute_ai_feature,
    build_maestri_context,
    get_ai_config,
)
from app.maestri_db import MaestriDB
from app.nutrition import (
    activate_diet_mode,
    create_food,
    create_meal_plan_item,
    delete_food,
    delete_meal_plan_item,
    list_foods,
    list_meal_plan_items,
    set_auto_scale,
    set_salad_item_availability,
    update_bulk_stock,
    update_diet_mode,
    update_food,
    update_meal_plan_item,
    upsert_daily_meal_log,
)
from app.workout_ai import (
    VALID_WORKOUT_MODALITIES,
    _available_band_ids,
    _load_equipment_rows,
    _load_exercises_map,
    validate_and_ground_exercises,
)
from app.workouts import (
    create_exercise,
    create_session,
    create_template,
    delete_exercise,
    list_exercises,
    list_sessions,
    list_templates,
    update_exercise,
    update_session,
    update_template,
)


AGENT_MODES: dict[str, dict[str, Any]] = {
    "geral": {
        "id": "geral",
        "label": "Geral",
        "icon": "🧠",
        "description": "Quíron AI com autonomia sobre balança, dieta, treinos e CháDex.",
    },
    "treino": {
        "id": "treino",
        "label": "Treinos",
        "icon": "🏋️",
        "description": "Acompanhamento P & E, cria/edita exercícios, templates e sessões de treino.",
    },
    "nutricao": {
        "id": "nutricao",
        "label": "Nutricionista",
        "icon": "🥗",
        "description": "Cadastra alimentos, ajusta refeições, modos de dieta, salada e micronutrientes.",
    },
    "chadex": {
        "id": "chadex",
        "label": "Sommelier",
        "icon": "🍵",
        "description": "Cria blends (com ou sem base), cadastra/repõe potinhos no estoque do bar e registra xícaras.",
    },
    "executivo": {
        "id": "executivo",
        "label": "Metas & Review",
        "icon": "📊",
        "description": "Revisão cruzada de peso, aderência, metas biométricas e hidratação.",
    },
}

SUPPORTED_ACTION_TYPES: list[str] = [
    "start_live_workout",
    "update_equipment",
    "update_exercise_status",
    "create_exercise",
    "update_exercise",
    "delete_exercise",
    "create_workout_template",
    "update_workout_template",
    "create_workout_session",
    "update_workout_session",
    "create_food",
    "update_food",
    "add_meal_item",
    "update_meal_item",
    "remove_meal_item",
    "activate_diet_mode",
    "set_salad_availability",
    "update_biometrics",
    "log_hydration",
    "create_custom_tea_blend",
    "log_tea_cup",
]

VALID_EXERCISE_STATUSES = {
    "bloqueado_meta_futura",
    "desbloqueado",
    "em_progresso",
    "dominado",
}

AGENT_CHAT_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "reply": {"type": "STRING"},
        "highlights": {
            "type": "ARRAY",
            "items": {"type": "STRING"},
        },
        "actions": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "type": {"type": "STRING"},
                    "summary": {"type": "STRING"},
                    "params_json": {"type": "STRING"},
                },
                "required": ["type", "summary", "params_json"],
            },
        },
        "recommended_blend_ids": {
            "type": "ARRAY",
            "items": {"type": "STRING"},
        },
        "follow_ups": {
            "type": "ARRAY",
            "items": {"type": "STRING"},
        },
    },
    "required": ["reply", "highlights", "actions", "follow_ups"],
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


# ---------- Persistent Chat History ----------


def list_chat_messages(
    maestri_db: MaestriDB,
    mode: str | None = None,
    limit: int = 40,
) -> list[dict[str, Any]]:
    lim = max(1, min(200, int(limit)))
    clean_mode = str(mode).strip().lower() if mode else None
    with maestri_db.connect() as conn:
        if clean_mode:
            rows = conn.execute(
                "SELECT * FROM copilot_messages WHERE mode = ? ORDER BY id DESC LIMIT ?",
                (clean_mode, lim),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM copilot_messages ORDER BY id DESC LIMIT ?",
                (lim,),
            ).fetchall()
    out: list[dict[str, Any]] = []
    for r in reversed(rows):
        d = dict(r)
        for field, key in (("actions_json", "actions"), ("highlights_json", "highlights"), ("follow_ups_json", "follow_ups")):
            try:
                d[key] = json.loads(d.pop(field) or "[]")
            except Exception:
                d[key] = []
        out.append(d)
    return out


def clear_chat_messages(maestri_db: MaestriDB, mode: str | None = None) -> dict[str, Any]:
    clean_mode = str(mode).strip().lower() if mode else None
    with maestri_db.connect() as conn:
        if clean_mode:
            cur = conn.execute(
                "DELETE FROM copilot_messages WHERE mode = ?",
                (clean_mode,),
            )
        else:
            cur = conn.execute("DELETE FROM copilot_messages")
    return {"cleared": True, "mode": clean_mode, "deleted_count": cur.rowcount}


def _save_chat_message(
    maestri_db: MaestriDB,
    *,
    mode: str,
    role: str,
    content: str,
    actions: list[dict[str, Any]] | None = None,
    highlights: list[str] | None = None,
    follow_ups: list[str] | None = None,
    model_used: str = "",
) -> dict[str, Any]:
    now = _now_iso()
    with maestri_db.connect() as conn:
        cur = conn.execute(
            """
            INSERT INTO copilot_messages (
                mode, role, content, actions_json, highlights_json, follow_ups_json, model_used, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                mode,
                role,
                content,
                json.dumps(actions or [], ensure_ascii=False),
                json.dumps(highlights or [], ensure_ascii=False),
                json.dumps(follow_ups or [], ensure_ascii=False),
                model_used,
                now,
            ),
        )
        mid = int(cur.lastrowid)
    return {
        "id": mid,
        "mode": mode,
        "role": role,
        "content": content,
        "actions": actions or [],
        "highlights": highlights or [],
        "follow_ups": follow_ups or [],
        "model_used": model_used,
        "created_at": now,
    }


# ---------- Autonomous Action Execution Engine ----------


def _parse_params(action: dict[str, Any]) -> dict[str, Any]:
    if isinstance(action.get("params"), dict):
        return action["params"]
    raw = action.get("params_json")
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            pass
    return {}


def _sync_template_exercises(
    maestri_db: MaestriDB,
    template_id: str,
    ex_ids: list[str],
    detailed_exercises: list[dict[str, Any]] | None = None,
    goal_tag: str | None = None,
    estimated_duration_min: int | None = None,
) -> list[dict[str, Any]]:
    """Sincroniza `template_exercises` e colunas extras de `workout_templates` com exercise_ids validados."""
    ex_map = _load_exercises_map(maestri_db)
    avail_bands = _available_band_ids(maestri_db)

    if isinstance(detailed_exercises, list) and detailed_exercises:
        grounded = validate_and_ground_exercises(detailed_exercises, ex_map, available_band_ids=avail_bands)
    else:
        raw_list = [{"exercise_id": eid} for eid in (ex_ids or []) if str(eid).strip()]
        grounded = validate_and_ground_exercises(raw_list, ex_map, available_band_ids=avail_bands)

    final_ids = [g["exercise_id"] for g in grounded] if grounded else [str(x).strip() for x in ex_ids if str(x).strip()]

    with maestri_db.connect() as conn:
        upd_cols: list[str] = ["exercise_ids_json = ?"]
        upd_vals: list[Any] = [json.dumps(final_ids, ensure_ascii=False)]
        if goal_tag is not None and str(goal_tag).strip():
            upd_cols.append("goal_tag = ?")
            upd_vals.append(str(goal_tag).strip())
        if estimated_duration_min is not None:
            upd_cols.append("estimated_duration_min = ?")
            upd_vals.append(max(5, min(240, int(estimated_duration_min))))
        upd_vals.append(template_id)
        conn.execute(
            f"UPDATE workout_templates SET {', '.join(upd_cols)} WHERE id = ?",
            upd_vals,
        )

        conn.execute("DELETE FROM template_exercises WHERE template_id = ?", (template_id,))
        for idx, g in enumerate(grounded, start=1):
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
                    g["exercise_id"],
                    g["sets"],
                    g["target_min"],
                    g["target_max"],
                    g["rest_sec"],
                    g["target_p"],
                    g["target_e"],
                    g["band_mode"],
                    g["band_id"],
                    g["notes"],
                ),
            )
    return grounded


def execute_single_action(
    base_db: Database,
    maestri_db: MaestriDB,
    action: dict[str, Any],
) -> dict[str, Any]:
    """Executa uma única ação validada contra o SQLite Maestri e retorna relatório auditável."""
    atype = str(action.get("type") or "").strip().lower()
    summary_hint = str(action.get("summary") or "").strip()
    params = _parse_params(action)

    try:
        # ---- TREINOS 2.0 (AÇÕES AO VIVO, EQUIPAMENTOS & SKILL TREE) ----
        if atype == "start_live_workout":
            ex_map = _load_exercises_map(maestri_db)
            avail_bands = _available_band_ids(maestri_db)
            raw_exs = params.get("exercises")
            if not isinstance(raw_exs, list) or not raw_exs:
                raw_ids = params.get("exercise_ids") or []
                raw_exs = [{"exercise_id": eid} for eid in raw_ids if str(eid).strip()]
            grounded = validate_and_ground_exercises(raw_exs, ex_map, available_band_ids=avail_bands)
            if not grounded:
                raise ValueError("Nenhum exercise_id válido encontrado no catálogo local para start_live_workout.")
            w_name = str(params.get("name") or "Treino Quíron ao Vivo").strip()
            modality = str(params.get("modality") or "calistenia").strip().lower()
            if modality not in VALID_WORKOUT_MODALITIES:
                modality = "calistenia"
            rationale = str(params.get("rationale") or summary_hint or "Treino montado pelo Quíron AI pronto para execução.").strip()
            try:
                est_dur = max(10, min(180, int(params.get("estimated_duration_min") or (len(grounded) * 6 + 10))))
            except Exception:
                est_dur = len(grounded) * 6 + 10

            live_workout = {
                "name": w_name,
                "modality": modality,
                "rationale": rationale,
                "estimated_duration_min": est_dur,
                "exercises": grounded,
            }
            return {
                "type": atype,
                "ok": True,
                "executed": True,
                "entity_id": "live_workout",
                "summary": f"Treino ao vivo pronto: {w_name} ({len(grounded)} exercícios)",
                "params": params,
                "live_workout": live_workout,
            }

        if atype == "update_equipment":
            eq_id = str(params.get("equipment_id") or params.get("id") or "").strip()
            if not eq_id:
                raise ValueError("equipment_id é obrigatório para update_equipment.")
            clean_eq: dict[str, Any] = {}
            if "available" in params and params["available"] is not None:
                clean_eq["available"] = 1 if bool(params["available"]) else 0
            if "band_tension_min_kg" in params and params["band_tension_min_kg"] is not None:
                clean_eq["band_tension_min_kg"] = max(0.0, float(params["band_tension_min_kg"]))
            if "band_tension_max_kg" in params and params["band_tension_max_kg"] is not None:
                clean_eq["band_tension_max_kg"] = max(0.0, float(params["band_tension_max_kg"]))
            if "name" in params and params["name"] is not None and str(params["name"]).strip():
                clean_eq["name"] = str(params["name"]).strip()
            if "band_color" in params and params["band_color"] is not None:
                clean_eq["band_color"] = str(params["band_color"]).strip()

            with maestri_db.connect() as conn:
                cur = conn.execute("SELECT * FROM equipment WHERE id = ?", (eq_id,)).fetchone()
                if not cur:
                    raise KeyError(f"Equipamento '{eq_id}' não encontrado.")
                if clean_eq:
                    sets_sql = ", ".join(f"{col} = ?" for col in clean_eq.keys())
                    conn.execute(
                        f"UPDATE equipment SET {sets_sql} WHERE id = ?",
                        [*clean_eq.values(), eq_id],
                    )
                upd = conn.execute("SELECT * FROM equipment WHERE id = ?", (eq_id,)).fetchone()
            status_lbl = "disponível" if bool(upd["available"]) else "indisponível"
            return {
                "type": atype,
                "ok": True,
                "executed": True,
                "entity_id": upd["id"],
                "summary": f"Equipamento atualizado: {upd['name']} ({status_lbl})",
                "params": params,
            }

        if atype == "update_exercise_status":
            ex_id = str(params.get("exercise_id") or params.get("id") or "").strip()
            new_status = str(params.get("status") or "").strip().lower()
            if not ex_id:
                raise ValueError("exercise_id é obrigatório para update_exercise_status.")
            if new_status not in VALID_EXERCISE_STATUSES:
                raise ValueError(
                    f"Status inválido '{new_status}'. Use: {', '.join(sorted(VALID_EXERCISE_STATUSES))}."
                )
            with maestri_db.connect() as conn:
                cur = conn.execute("SELECT id, name FROM exercises WHERE id = ?", (ex_id,)).fetchone()
                if not cur:
                    raise KeyError(f"Exercício '{ex_id}' não encontrado.")
                conn.execute(
                    "UPDATE exercises SET status = ? WHERE id = ?",
                    (new_status, ex_id),
                )
            return {
                "type": atype,
                "ok": True,
                "executed": True,
                "entity_id": cur["id"],
                "summary": f"Status da Skill Tree atualizado: {cur['name']} → {new_status}",
                "params": params,
            }

        # ---- TREINOS ----
        if atype == "create_exercise":
            created = create_exercise(maestri_db, params)
            return {
                "type": atype,
                "ok": True,
                "executed": True,
                "entity_id": created["id"],
                "summary": f"Exercício criado: {created['name']} ({created['default_sets']}×{created['default_reps']})",
                "params": params,
            }

        if atype == "update_exercise":
            ex_id = str(params.get("exercise_id") or params.get("id") or "").strip()
            if not ex_id:
                raise ValueError("exercise_id é obrigatório para update_exercise.")
            upd = update_exercise(maestri_db, ex_id, params)
            if not upd:
                raise KeyError(f"Exercício '{ex_id}' não encontrado.")
            return {
                "type": atype,
                "ok": True,
                "executed": True,
                "entity_id": upd["id"],
                "summary": f"Exercício atualizado: {upd['name']} ({upd['default_sets']}×{upd['default_reps']})",
                "params": params,
            }

        if atype == "delete_exercise":
            ex_id = str(params.get("exercise_id") or params.get("id") or "").strip()
            if not ex_id or not delete_exercise(maestri_db, ex_id):
                raise KeyError(f"Exercício '{ex_id}' não encontrado.")
            return {
                "type": atype,
                "ok": True,
                "executed": True,
                "entity_id": ex_id,
                "summary": f"Exercício removido: {ex_id}",
                "params": params,
            }

        if atype == "create_workout_template":
            detailed_exs = params.get("exercises") if isinstance(params.get("exercises"), list) else None
            ex_ids = list(params.get("exercise_ids") or [])
            if detailed_exs and not ex_ids:
                ex_ids = [
                    str(x.get("exercise_id") or x.get("id") or "").strip()
                    for x in detailed_exs
                    if isinstance(x, dict) and str(x.get("exercise_id") or x.get("id") or "").strip()
                ]
            tpl_modality = str(params.get("modality") or "calistenia").strip().lower()
            if tpl_modality not in VALID_WORKOUT_MODALITIES:
                tpl_modality = "calistenia"

            try:
                tpl = create_template(
                    maestri_db,
                    {
                        **params,
                        "modality": tpl_modality,
                        "exercise_ids": ex_ids,
                    },
                )
                tpl_id = tpl["id"]
                tpl_name = tpl["name"]
            except ValueError:
                # Suporte seguro a modalidades estendidas (circuito_chuva / mobilidade)
                tpl_name = str(params.get("name") or "").strip()
                if not tpl_name:
                    raise
                raw_slug = "".join(ch if ch.isalnum() else "_" for ch in tpl_name.lower()).strip("_") or "tpl"
                tpl_id = str(params.get("id") or f"tpl_{raw_slug[:32]}").strip()
                with maestri_db.connect() as conn:
                    base_id = tpl_id
                    suf = 2
                    while conn.execute("SELECT 1 FROM workout_templates WHERE id = ?", (tpl_id,)).fetchone():
                        tpl_id = f"{base_id}_{suf}"
                        suf += 1
                    conn.execute(
                        """
                        INSERT INTO workout_templates (id, name, modality, exercise_ids_json)
                        VALUES (?, ?, ?, ?)
                        """,
                        (tpl_id, tpl_name, tpl_modality, json.dumps(ex_ids, ensure_ascii=False)),
                    )

            grounded = _sync_template_exercises(
                maestri_db,
                tpl_id,
                ex_ids,
                detailed_exercises=detailed_exs,
                goal_tag=params.get("goal_tag"),
                estimated_duration_min=params.get("estimated_duration_min"),
            )
            return {
                "type": atype,
                "ok": True,
                "executed": True,
                "entity_id": tpl_id,
                "summary": f"Template criado: {tpl_name} ({len(grounded) or len(ex_ids)} exercícios)",
                "params": params,
            }

        if atype == "update_workout_template":
            tpl_id = str(params.get("template_id") or params.get("id") or "").strip()
            templates = {t["id"]: t for t in list_templates(maestri_db)}
            if tpl_id not in templates:
                # Tenta match por nome parcial se a IA passou o nome
                q_low = tpl_id.lower()
                found = next((t for t in templates.values() if q_low and q_low in t["name"].lower()), None)
                if found:
                    tpl_id = found["id"]
            if tpl_id not in templates:
                raise KeyError(f"Template '{tpl_id}' não encontrado.")
            cur = templates[tpl_id]
            detailed_exs = params.get("exercises") if isinstance(params.get("exercises"), list) else None
            ex_ids = list(
                cur.get("exercise_ids")
                or [x["exercise_id"] for x in (cur.get("items") or []) if isinstance(x, dict) and x.get("exercise_id")]
            )
            if detailed_exs:
                ex_ids = [
                    str(x.get("exercise_id") or x.get("id") or "").strip()
                    for x in detailed_exs
                    if isinstance(x, dict) and str(x.get("exercise_id") or x.get("id") or "").strip()
                ]
            elif isinstance(params.get("exercise_ids"), list):
                ex_ids = [str(x).strip() for x in params["exercise_ids"] if str(x).strip()]
            for add_id in params.get("add_exercise_ids") or []:
                s_id = str(add_id).strip()
                if s_id and s_id not in ex_ids:
                    ex_ids.append(s_id)
            for rem_id in params.get("remove_exercise_ids") or []:
                s_id = str(rem_id).strip()
                ex_ids = [x for x in ex_ids if x != s_id]

            new_name = str(params.get("name", cur["name"])).strip() or cur["name"]
            new_mod = str(params.get("modality", cur["modality"])).strip().lower()
            if new_mod not in VALID_WORKOUT_MODALITIES:
                new_mod = cur["modality"]

            try:
                update_template(
                    maestri_db,
                    tpl_id,
                    {
                        "name": new_name,
                        "modality": new_mod,
                        "exercise_ids": ex_ids,
                    },
                )
            except ValueError:
                with maestri_db.connect() as conn:
                    conn.execute(
                        "UPDATE workout_templates SET name = ?, modality = ?, exercise_ids_json = ? WHERE id = ?",
                        (new_name, new_mod, json.dumps(ex_ids, ensure_ascii=False), tpl_id),
                    )

            # Se houve apenas add/remove sem detailed_exs, preserva parâmetros existentes de template_exercises para os mantidos
            merged_detailed = detailed_exs
            if not merged_detailed:
                with maestri_db.connect() as conn:
                    old_te = {
                        r["exercise_id"]: dict(r)
                        for r in conn.execute(
                            "SELECT * FROM template_exercises WHERE template_id = ?",
                            (tpl_id,),
                        ).fetchall()
                    }
                merged_detailed = []
                for eid in ex_ids:
                    if eid in old_te:
                        te = old_te[eid]
                        merged_detailed.append(
                            {
                                "exercise_id": eid,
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
                        merged_detailed.append({"exercise_id": eid})

            grounded = _sync_template_exercises(
                maestri_db,
                tpl_id,
                ex_ids,
                detailed_exercises=merged_detailed,
                goal_tag=params.get("goal_tag"),
                estimated_duration_min=params.get("estimated_duration_min"),
            )
            return {
                "type": atype,
                "ok": True,
                "executed": True,
                "entity_id": tpl_id,
                "summary": f"Template atualizado: {new_name} ({len(grounded) or len(ex_ids)} exercícios)",
                "params": params,
            }

        if atype == "create_workout_session":
            sess = create_session(maestri_db, params)
            return {
                "type": atype,
                "ok": True,
                "executed": True,
                "entity_id": sess["id"],
                "summary": f"Sessão #{sess['id']} registrada: {sess['title'] or sess['modality']} ({sess['session_date']})",
                "params": params,
            }

        if atype == "update_workout_session":
            raw_sid = params.get("session_id", params.get("id"))
            if raw_sid in (None, "", "latest", "last", "ultima", "última"):
                recent = list_sessions(maestri_db, limit=1)
                if not recent:
                    raise KeyError("Nenhuma sessão registrada para atualizar.")
                sid = int(recent[0]["id"])
            else:
                sid = int(raw_sid)
            upd = update_session(maestri_db, sid, params)
            if not upd:
                raise KeyError(f"Sessão #{sid} não encontrada.")
            return {
                "type": atype,
                "ok": True,
                "executed": True,
                "entity_id": upd["id"],
                "summary": f"Sessão #{upd['id']} atualizada: \"{upd['title']}\" ({upd['session_date']})",
                "params": params,
            }

        # ---- NUTRIÇÃO & ALIMENTOS ----
        if atype == "create_food":
            created = create_food(maestri_db, params)
            return {
                "type": atype,
                "ok": True,
                "executed": True,
                "entity_id": created["id"],
                "summary": f"Alimento cadastrado: {created['name']} ({created['kcal']:.0f} kcal | P {created['protein']}g | R$ {created['price']:.2f}/{created['unit']})",
                "params": params,
            }

        if atype == "update_food":
            fid = str(params.get("food_id") or params.get("id") or "").strip()
            if not fid:
                raise ValueError("food_id é obrigatório para update_food.")
            upd = update_food(maestri_db, fid, params)
            return {
                "type": atype,
                "ok": True,
                "executed": True,
                "entity_id": upd["id"],
                "summary": f"Alimento atualizado: {upd['name']} (R$ {upd['price']:.2f}/{upd['unit']})",
                "params": params,
            }

        if atype == "add_meal_item":
            created = create_meal_plan_item(maestri_db, params)
            return {
                "type": atype,
                "ok": True,
                "executed": True,
                "entity_id": created["id"],
                "summary": f"Adicionado em {created['meal_name']}: {created['food_id']} ({created['base_qty']}{created['qty_unit']}, {created['scale_rule']})",
                "params": params,
            }

        if atype == "update_meal_item":
            item_id = params.get("item_id") or params.get("id")
            if item_id is None and params.get("meal_key") and params.get("food_id"):
                all_items = list_meal_plan_items(maestri_db)
                match = next(
                    (
                        x for x in all_items
                        if x["meal_key"] == str(params["meal_key"]).strip()
                        and x["food_id"] == str(params["food_id"]).strip()
                    ),
                    None,
                )
                if match:
                    item_id = match["id"]
            if item_id is None:
                raise ValueError("Informe item_id (ou meal_key + food_id) para update_meal_item.")
            upd = update_meal_plan_item(maestri_db, int(item_id), params)
            return {
                "type": atype,
                "ok": True,
                "executed": True,
                "entity_id": upd["id"],
                "summary": f"Item atualizado em {upd['meal_name']}: {upd['food_id']} → {upd['base_qty']}{upd['qty_unit']}",
                "params": params,
            }

        if atype == "remove_meal_item":
            item_id = params.get("item_id") or params.get("id")
            if item_id is None and params.get("meal_key") and params.get("food_id"):
                all_items = list_meal_plan_items(maestri_db)
                match = next(
                    (
                        x for x in all_items
                        if x["meal_key"] == str(params["meal_key"]).strip()
                        and x["food_id"] == str(params["food_id"]).strip()
                    ),
                    None,
                )
                if match:
                    item_id = match["id"]
            if item_id is None:
                raise ValueError("Informe item_id (ou meal_key + food_id) para remove_meal_item.")
            delete_meal_plan_item(maestri_db, int(item_id))
            return {
                "type": atype,
                "ok": True,
                "executed": True,
                "entity_id": int(item_id),
                "summary": f"Item #{item_id} removido do plano alimentar.",
                "params": params,
            }

        if atype == "activate_diet_mode":
            mode_id = str(params.get("mode_id") or params.get("id") or "").strip()
            mode = activate_diet_mode(maestri_db, mode_id)
            return {
                "type": atype,
                "ok": True,
                "executed": True,
                "entity_id": mode["id"],
                "summary": f"Modo de dieta ativado: {mode['name']} ({mode['cal_adjust_pct']:+.0f}%)",
                "params": params,
            }

        if atype == "set_salad_availability":
            fid = str(params.get("food_id") or "").strip()
            enabled = bool(params.get("enabled", True))
            res = set_salad_item_availability(maestri_db, fid, enabled=enabled, sync_all_meals=True)
            return {
                "type": atype,
                "ok": True,
                "executed": True,
                "entity_id": fid,
                "summary": f"Salada ({fid}): {'disponível' if enabled else 'em falta'} ({res['updated_rows']} refeições)",
                "params": params,
            }

        if atype == "delete_food":
            fid = str(params.get("food_id") or params.get("id") or "").strip()
            if not fid:
                raise ValueError("Informe 'food_id' para remover o alimento.")
            delete_food(maestri_db, fid)
            return {
                "type": atype,
                "ok": True,
                "executed": True,
                "entity_id": fid,
                "summary": f"Alimento removido da base: {fid}",
                "params": params,
            }

        if atype == "toggle_auto_scale":
            enabled = bool(params.get("enabled", True))
            set_auto_scale(maestri_db, enabled)
            return {
                "type": atype,
                "ok": True,
                "executed": True,
                "entity_id": "auto_scale",
                "summary": f"Auto-escala nutricional {'ATIVADA' if enabled else 'DESATIVADA (Manual)'}.",
                "params": params,
            }

        if atype == "mark_meal_completed":
            mkey = str(params.get("meal_key") or "").strip()
            if not mkey:
                raise ValueError("Informe 'meal_key' (cafe, almoco, lanche, jantar).")
            res = upsert_daily_meal_log(
                maestri_db,
                meal_key=mkey,
                log_date=params.get("log_date"),
                completed=params.get("completed") if "completed" in params else True,
                swapped_pts=params.get("swapped_pts") if "swapped_pts" in params else None,
                notes=params.get("notes"),
            )
            return {
                "type": atype,
                "ok": True,
                "executed": True,
                "entity_id": mkey,
                "summary": f"Refeição '{mkey}' atualizada (concluída={bool(res.get('completed'))}, PTS={bool(res.get('swapped_pts'))}).",
                "params": params,
            }

        if atype == "update_bulk_stock":
            fid = str(params.get("food_id") or "").strip()
            bought_g = float(params.get("bought_g") or 0.0)
            res = update_bulk_stock(maestri_db, fid, bought_g)
            return {
                "type": atype,
                "ok": True,
                "executed": True,
                "entity_id": fid,
                "summary": f"Estoque a granel de '{fid}' atualizado para {res['bought_g']}g.",
                "params": params,
            }

        if atype == "update_diet_mode":
            mid = str(params.get("mode_id") or params.get("id") or "").strip()
            if not mid:
                raise ValueError("Informe 'mode_id' para editar o modo de dieta.")
            upd_data = {k: v for k, v in params.items() if k not in ("mode_id", "id")}
            upd = update_diet_mode(maestri_db, mid, upd_data)
            return {
                "type": atype,
                "ok": True,
                "executed": True,
                "entity_id": upd["id"],
                "summary": f"Modo de dieta '{upd['name']}' ajustado ({upd['cal_adjust_pct']:+.0f}%, P {upd['protein_g_per_kg']}g/kg).",
                "params": params,
            }

        # ---- BIOMETRIA & HIDRATAÇÃO ----
        if atype == "update_biometrics":
            update_biometrics(base_db, maestri_db, params)
            return {
                "type": atype,
                "ok": True,
                "executed": True,
                "entity_id": 1,
                "summary": summary_hint or "Parâmetros biométricos atualizados.",
                "params": params,
            }

        if atype == "log_hydration":
            res = log_hydration(
                maestri_db,
                log_date=params.get("log_date"),
                water_ml=int(params.get("water_ml") or 0),
                delta_ml=int(params["delta_ml"]) if params.get("delta_ml") is not None else None,
            )
            return {
                "type": atype,
                "ok": True,
                "executed": True,
                "entity_id": res["log_date"],
                "summary": f"Hidratação registrada: {res['water_ml']} ml hoje",
                "params": params,
            }

        # ---- CHÁDEX ----
        if atype == "create_custom_tea_blend":
            # Checa automaticamente se já existe no álbum; se existir e não for v2/allow_duplicate, enriquece o existente em vez de duplicar
            payload_blend = dict(params)
            if not payload_blend.get("parent_blend_id") and not payload_blend.get("allow_duplicate"):
                payload_blend.setdefault("upsert_if_exists", True)
            created = create_custom_blend(maestri_db, payload_blend)
            already = bool(created.get("already_existed_in_album"))
            return {
                "type": atype,
                "ok": True,
                "executed": True,
                "entity_id": created["id"],
                "summary": (
                    f"Chá já existia no álbum ({created['id']} — {created['name']}): dicas/preparo atualizados sem duplicar!"
                    if already
                    else f"Novo chá adicionado ao álbum: {created['name']} ({created['id']})"
                ),
                "params": params,
            }

        if atype == "update_tea_blend":
            bid = str(params.get("blend_id") or params.get("id") or "").strip()
            if not bid:
                raise ValueError("Informe 'blend_id' para editar o chá do álbum.")
            upd_payload = {k: v for k, v in params.items() if k not in ("blend_id", "id")}
            updated = update_tea_blend(maestri_db, bid, upd_payload)
            return {
                "type": atype,
                "ok": True,
                "executed": True,
                "entity_id": updated["id"],
                "summary": f"Chá revisado/editado no álbum: {updated['name']} ({updated['id']})",
                "params": params,
            }

        if atype == "delete_tea_blend":
            bid = str(params.get("blend_id") or params.get("id") or "").strip()
            if not bid:
                raise ValueError("Informe 'blend_id' para remover o chá do álbum.")
            delete_custom_blend(maestri_db, bid)
            return {
                "type": atype,
                "ok": True,
                "executed": True,
                "entity_id": bid,
                "summary": f"Chá customizado removido do álbum: {bid}",
                "params": params,
            }

        if atype == "log_tea_cup":
            bid = str(params.get("blend_id") or "").strip()
            cups = max(1, int(params.get("cups") or 1))
            res = drink_blend(maestri_db, bid, cups=cups)
            bname = res.get("blend", {}).get("name", bid)
            return {
                "type": atype,
                "ok": True,
                "executed": True,
                "entity_id": bid,
                "summary": f"+{cups} xícara registrada: {bname} (estoque atualizado)",
                "params": params,
            }

        if atype == "create_tea_jar":
            created = create_tea_jar(maestri_db, params)
            return {
                "type": atype,
                "ok": True,
                "executed": True,
                "entity_id": created["id"],
                "summary": f"Novo potinho adicionado ao bar: {created['name']} ({created['id']}, {created['bought_g']}g)",
                "params": params,
            }

        if atype == "update_tea_jar":
            jid = str(params.get("jar_id") or params.get("id") or "").strip().upper()
            if not jid:
                raise ValueError("Informe 'jar_id' para atualizar o potinho.")
            upd_payload = {k: v for k, v in params.items() if k not in ("jar_id", "id")}
            updated = update_tea_jar(maestri_db, jid, upd_payload)
            return {
                "type": atype,
                "ok": True,
                "executed": True,
                "entity_id": updated["id"],
                "summary": f"Potinho atualizado: {updated['name']} (restante: {updated['remaining_g']}g, R$ {updated['price_per_kg']}/kg)",
                "params": params,
            }

        if atype == "restock_tea_jar":
            jid = str(params.get("jar_id") or params.get("id") or "").strip().upper()
            if not jid:
                raise ValueError("Informe 'jar_id' para repor o potinho.")
            grams = float(params.get("grams_added") or params.get("grams") or 50.0)
            rs = restock_tea_jar(
                maestri_db,
                jar_id=jid,
                grams_added=grams,
                price_per_kg=params.get("price_per_kg"),
                lot_code=params.get("lot_code"),
                expires_at=params.get("expires_at"),
                source="quiron_ai",
                notes=str(params.get("notes") or "Reposição confirmada via Quíron AI"),
            )
            return {
                "type": atype,
                "ok": True,
                "executed": True,
                "entity_id": jid,
                "summary": f"Estoque reposto: {rs['jar']['name']} (+{rs['grams_added']}g • R$ {rs['total_cost_brl']})",
                "params": params,
            }

        if atype == "delete_tea_jar":
            jid = str(params.get("jar_id") or params.get("id") or "").strip().upper()
            if not jid:
                raise ValueError("Informe 'jar_id' para remover o potinho.")
            delete_tea_jar(maestri_db, jid)
            return {
                "type": atype,
                "ok": True,
                "executed": True,
                "entity_id": jid,
                "summary": f"Potinho removido do estoque do bar: {jid}",
                "params": params,
            }

        raise ValueError(f"Tipo de ação não suportado: '{atype}'")
    except Exception as exc:
        return {
            "type": atype or "unknown",
            "ok": False,
            "executed": False,
            "summary": summary_hint or atype,
            "error": str(exc),
            "params": params,
        }


def execute_agent_actions(
    base_db: Database,
    maestri_db: MaestriDB,
    actions: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for act in (actions or [])[:10]:
        if isinstance(act, dict):
            results.append(execute_single_action(base_db, maestri_db, act))
    return results


# ---------- Rich Context Builder for Agentic Chat ----------


def _build_agent_context(
    base_db: Database,
    maestri_db: MaestriDB,
    mode: str,
    active_tab: str = "",
    focus_context: dict[str, Any] | None = None,
    user_message: str = "",
) -> dict[str, Any]:
    ctx = build_maestri_context(base_db, maestri_db)
    exercises = list_exercises(maestri_db)
    templates = list_templates(maestri_db)
    recent_sessions = list_sessions(maestri_db, limit=6)
    foods = list_foods(maestri_db)
    meal_items = list_meal_plan_items(maestri_db)
    jars = list_tea_jars(maestri_db)

    # Compacta listas para economizar tokens mantendo IDs reais para mutações exatas
    ctx["mode"] = mode
    ctx["active_tab"] = active_tab
    if focus_context:
        ctx["focus"] = focus_context

    ctx["catalog_ids"] = {
        "exercises": [
            (
                {
                    "id": e["id"],
                    "name": e["name"],
                    "pattern": e.get("pattern") or "",
                    "level": e.get("level") or 2,
                    "metric_type": e.get("metric_type") or "reps",
                    "band_usage": e.get("band_usage") or "nenhum",
                    "tree": e.get("progression_tree") or "",
                    "status": e.get("status") or "desbloqueado",
                    "prev_id": e.get("prev_exercise_id"),
                    "next_id": e.get("next_exercise_id"),
                    "sets_reps": f"{e['default_sets']}x{e['default_reps']}",
                }
                if mode in ("treino", "geral")
                else {
                    "id": e["id"],
                    "name": e["name"],
                    "modality": e["modality"],
                    "muscle_group": e["muscle_group"],
                    "sets_reps": f"{e['default_sets']}x{e['default_reps']}",
                }
            )
            for e in exercises
        ],
        "workout_templates": [
            {
                "id": t["id"],
                "name": t["name"],
                "modality": t["modality"],
                "exercise_ids": t.get("exercise_ids") or [x["exercise_id"] for x in (t.get("items") or []) if isinstance(x, dict) and x.get("exercise_id")],
            }
            for t in templates
        ],
        "recent_workout_sessions": [
            {
                "id": s["id"],
                "date": s["session_date"],
                "modality": s["modality"],
                "title": s["title"],
                "duration_min": s["duration_min"],
                "distance_km": s["distance_km"],
                "avg_rpe_p": s["avg_rpe_p"],
                "avg_exec_e": s["avg_exec_e"],
                "weather_rescheduled": s["weather_rescheduled"],
                "notes": s["notes"],
                "sets_summary": [
                    f"{st['exercise_id']}:{st['reps']}r(P{st['rpe_p']}/E{st['exec_e']})"
                    for st in (s.get("sets") or [])[:12]
                ],
            }
            for s in recent_sessions
        ],
        "foods": [
            {
                "id": f["id"],
                "name": f["name"],
                "store": f["store"],
                "unit": f["unit"],
                "price": f["price"],
                "kcal": f["kcal"],
                "P": f["protein"],
                "C": f["carbs"],
                "G": f["fat"],
            }
            for f in foods
        ],
        "meal_plan_summary": [
            {
                "id": m["id"],
                "meal_key": m["meal_key"],
                "food_id": m["food_id"],
                "qty": m["base_qty"],
                "unit": m["qty_unit"],
                "rule": m["scale_rule"],
                "enabled": bool(m["enabled"]),
            }
            for m in meal_items
        ],
        "tea_jar_ids": [
            {"id": j["id"], "name": j["name"], "group": j["group_type"], "caffeine": j["caffeine"], "rem_g": j["remaining_g"]}
            for j in jars
        ],
        "tea_blends_custom_and_boss": [
            {
                "id": b["id"],
                "name": b["name"],
                "signature": b["canonical_signature"],
                "has_base": b["has_base"],
                "prep_method": b["prep_method"],
            }
            for b in _load_custom_blends(maestri_db)[:45]
        ],
    }
    if mode in ("treino", "geral"):
        all_eq = _load_equipment_rows(maestri_db, only_available=False)
        ctx["available_equipment"] = [eq for eq in all_eq if eq["available"]]
        ctx["all_equipment"] = all_eq

    try:
        from app.chadex_v3 import select_smart_album_candidates

        ch_ov = get_chadex_overview(maestri_db)
        ctx["chadex_live"] = {
            "level": ch_ov["profile"]["level"],
            "streak_days": ch_ov["streak"]["current_streak_days"],
            "brewed_today": ch_ov["streak"]["brewed_today"],
            "caffeine_cutoff_active": ch_ov["caffeine_cutoff_active"],
            "tannin_guard_active": ch_ov["tannin_guard_active"],
            "low_stock_jars": [j["id"] for j in (ch_ov["analytics"].get("low_stock_jars") or [])],
            "active_cold_brews": [
                {"blend_name": cb["blend_name"], "status": cb["status"]}
                for cb in (ch_ov.get("cold_brews") or [])
            ],
        }
        msg_low = (user_message or "").lower()
        wants_tea = (
            mode == "chadex"
            or active_tab == "chadex"
            or any(
                k in msg_low
                for k in (
                    "cha", "chá", "tisana", "infus", "blend", "chadex", "decoc",
                    "camomila", "hibisco", "hortela", "hortelã", "mate", "lavanda",
                    "cardamomo", "gengibre", "canela", "laranja", "cacau", "coco",
                )
            )
        )
        if wants_tea:
            smart_tea = select_smart_album_candidates(
                maestri_db,
                query_text=user_message,
                limit=26,
            )
            ctx["catalog_ids"]["tea_album_candidates"] = [
                {
                    "id": b["id"],
                    "name": b["name"],
                    "arch": b.get("architecture"),
                    "has_base": b["has_base"],
                    "rarity": b["rarity"],
                    "caffeine": b["caffeine"],
                    "prep": b["prep_method"],
                    "temp_c": b["temp_c"],
                    "cost": b["cost_per_cup"],
                    "unlocked": b["unlocked"],
                    "rating": b.get("rating"),
                    "ing": [i["short_name"] for i in (b.get("ingredients") or [])],
                }
                for b in smart_tea["candidates"]
            ]
    except Exception:
        pass
    return ctx


def _build_system_prompt(mode: str, auto_execute: bool) -> str:
    mode_focus = {
        "treino": (
            "FOCO ATUAL: TREINOS, CALISTENIA COM BANDS, SKILL TREES & QUALIDADE DE EXECUÇÃO (P e E). "
            "Avalie progressão real (E >= 8), alerte perda técnica (P >= 9 e E <= 6), gerencie equipamentos e árvores de skill. "
            "Quando o usuário pedir para montar, adaptar ou iniciar um treino agora, proponha a ação `start_live_workout` usando EXCLUSIVAMENTE `exercise_id` existentes em `catalog_ids.exercises`, respeitando `available_equipment`."
        ),
        "nutricao": (
            "FOCO ATUAL: NUTRIÇÃO (TACO/TBCA, AUTO-ESCALA, MICRONUTRIENTES E CUSTO-BENEFÍCIO). "
            "Analise o consumo real do dia, micros em atenção (<75%) e custo/dia. Ao propor cadastro de alimento (`create_food`), use macros/micros TACO/TBCA realistas e preço BR plausível."
        ),
        "chadex": (
            "FOCO ATUAL: SOMMELIER E ALQUIMISTA DO CHÁDEX (ÁLBUM DE 1.119+ BLENDS). "
            "REGRA DE OURO DO ÁLBUM: Sempre que recomendar chás/tisanas, escolha EXCLUSIVAMENTE blends reais em "
            "`catalog_ids.tea_album_candidates` (que cobre 1.040 com base CHA-xxxx, 79 sem base CHA-SBxxx, 10 Boss CHA-Lxxx e custom) "
            "OU `catalog_ids.tea_blends_custom_and_boss`. Cite SEMPRE o código real entre colchetes ou backticks (ex.: `CHA-0412`, `CHA-SB023`, `CHA-L007`) "
            "E preencha `recommended_blend_ids` com esses IDs exatos para o app renderizar cartões clicáveis que abrem o chá direto no álbum e iniciam o preparo! "
            "Só proponha `create_custom_tea_blend` se o usuário pedir explicitamente uma receita inédita fora do álbum; se já existir, use `update_tea_blend` para gravar `prep_tips`/ajustes. "
            "Respeite `caffeine_cutoff_active` e `tannin_guard_active`, e sempre dê temperatura, tempo, método e dicas práticas."
        ),
        "executivo": (
            "FOCO ATUAL: ESTRATÉGIA, BIOMETRIA E REVISÃO CRUZADA. "
            "Cruze tendência real da balança (7d/EMA), TDEE adaptativo, adesão alimentar, treinos (P/E) e constância de hidratação/chás para propor 1 a 3 decisões objetivas de alto impacto."
        ),
    }.get(
        mode,
        "FOCO ATUAL: ASSISTENTE INTEGRADO QUÍRON (visão completa de Balança, Biometria, Nutrição, Treinos e CháDex).",
    )

    actions_doc = """
AÇÕES SUPORTADAS (retorne no array `actions` com `type`, `summary` claro em PT-BR indicando o antes/depois ou valores exatos, e `params_json` como string JSON válida):
1. start_live_workout: {"name","modality":"calistenia|circuito_chuva|mobilidade|corrida|futebol","rationale","estimated_duration_min":40,"exercises":[{"exercise_id","sets":3,"target_min":8,"target_max":12,"rest_sec":90,"band_mode":"nenhum|assistencia|resistencia","band_id":"band_media"|null,"target_p":8.0,"target_e":8.5,"notes":""}]}
2. update_equipment: {"equipment_id","available?":true|false,"band_tension_min_kg?":5,"band_tension_max_kg?":15}
3. update_exercise_status: {"exercise_id","status":"bloqueado_meta_futura|desbloqueado|em_progresso|dominado"}
4. create_exercise / update_exercise / delete_exercise
5. create_workout_template / update_workout_template
6. create_workout_session / update_workout_session
7. create_food / update_food / delete_food
8. add_meal_item / update_meal_item / remove_meal_item
9. activate_diet_mode / update_diet_mode / toggle_auto_scale / mark_meal_completed / set_salad_availability / update_bulk_stock
10. update_biometrics / log_hydration
11. create_custom_tea_blend / update_tea_blend / delete_tea_blend / log_tea_cup
12. create_tea_jar / update_tea_jar / restock_tea_jar / delete_tea_jar

DIRETRIZES DE INTELIGÊNCIA E SEGURANÇA:
1. PENSE A PARTIR DOS DADOS REAIS em `live_state`: cite números concretos do usuário (peso 7d/EMA, kcal/proteína do dia, micros em atenção, último treino, estoque real de chás) — nunca dê respostas genéricas de livro.
2. CONFIRMAÇÃO OBRIGATÓRIA: Toda e qualquer alteração no banco (`actions`) será exibida ao usuário em um cartão de confirmação antes de ser aplicada. Por isso, explique objetivamente em `reply` O QUE você propõe alterar e POR QUÊ, e peça para ele revisar e clicar em "Confirmar e Aplicar". Nunca diga "já alterei" se `auto_execute` estiver desativado; diga "Preparei a alteração abaixo para sua confirmação".
3. PRECISÃO DE IDs: Use APENAS IDs reais existentes em `catalog_ids`. Se faltar alguma informação essencial para uma alteração (ex.: peso ou quantidade incerta), pergunte antes ou proponha um valor sensato deixando claro no resumo.
4. SEM CONVERSA FIADA: Seja direto, técnico, estruturado e útil em português do Brasil. Se for apenas uma pergunta analítica sem pedido de mudança, retorne `actions: []`.
"""

    exec_mode_note = (
        "ESTADO DE EXECUÇÃO: Confirmação obrigatória ativa — NENHUMA ação será gravada no banco até o usuário confirmar explicitamente na interface."
        if not auto_execute
        else "ESTADO DE EXECUÇÃO: Execução direta autorizada."
    )

    return (
        "Você é Quíron, estrategista pessoal de saúde, força física, nutrição e infusões do usuário. "
        f"{mode_focus}\n{exec_mode_note}\n{actions_doc}"
    )


async def chat_with_copilot(
    base_db: Database,
    maestri_db: MaestriDB,
    *,
    message: str,
    mode: str = "geral",
    auto_execute: bool = False,
    active_tab: str = "",
    focus_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Conversa multi-turno com o Co-Piloto Maestri com execução autônoma de ações reais no banco.
    """
    clean_msg = (message or "").strip()
    if not clean_msg:
        raise ValueError("Digite uma mensagem para Quíron.")

    clean_mode = mode if mode in AGENT_MODES else "geral"
    cfg = get_ai_config(maestri_db)

    # Histórico recente ISOLADO POR MODO (últimas 8 mensagens daquele modo apenas)
    history = list_chat_messages(maestri_db, mode=clean_mode, limit=8)
    _save_chat_message(maestri_db, mode=clean_mode, role="user", content=clean_msg)

    ctx = _build_agent_context(
        base_db,
        maestri_db,
        mode=clean_mode,
        active_tab=active_tab,
        focus_context=focus_context,
        user_message=clean_msg,
    )

    bio = ctx["biometrics"]
    nut = ctx["nutrition"]
    wk = ctx["workouts"]["weekly"]

    fallback = {
        "reply": (
            f"Estou sem acesso momentâneo à API Gemini, mas aqui está seu panorama atual: "
            f"peso ativo {bio['active_weight_kg']} kg (meta {bio['target_weight_kg']} kg), "
            f"dieta {nut['active_mode']['name']} ({nut['targets']['kcal']} kcal), "
            f"{wk['workouts_7d']} treino(s) nos últimos 7 dias."
        ),
        "highlights": [
            f"Exercícios cadastrados: {len(ctx['catalog_ids']['exercises'])}",
            f"Alimentos cadastrados: {len(ctx['catalog_ids']['foods'])}",
        ],
        "actions": [],
        "follow_ups": ["Tentar novamente", "Ver resumo da semana"],
    }

    system_prompt = _build_system_prompt(clean_mode, auto_execute=auto_execute)
    user_prompt = json.dumps(
        {
            "conversation_history": [
                {"role": m["role"], "content": m["content"][:500]}
                for m in history[-6:]
            ],
            "user_message": clean_msg,
            "live_state": ctx,
        },
        ensure_ascii=False,
    )

    model_to_use = cfg["model_deep"] if clean_mode == "executivo" else cfg["model_fast"]
    res = await _execute_ai_feature(
        maestri_db=maestri_db,
        feature=f"agent_chat_{clean_mode}",
        model=model_to_use,
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_schema=AGENT_CHAT_SCHEMA,
        use_cache=False,
        fallback_data=fallback,
        temperature=0.3,
    )

    data = res.get("data") if isinstance(res.get("data"), dict) else fallback
    reply_text = str(data.get("reply") or fallback["reply"])
    highlights = [str(x) for x in (data.get("highlights") or []) if str(x).strip()]
    follow_ups = [str(x) for x in (data.get("follow_ups") or []) if str(x).strip()][:3]
    proposed_actions = data.get("actions") or []

    # Resolve quaisquer blend_ids reais do álbum recomendados (no campo estruturado ou citados no texto)
    raw_rec_ids: list[str] = [str(x).strip() for x in (data.get("recommended_blend_ids") or []) if str(x).strip()]
    for m_id in re.findall(r"\b(?:CHA-(?:SB\d{3}|L\d{3}|AI-[A-Z0-9-]+|USR-[A-Z0-9-]+|\d{4})|BOSS-\d{2})\b", reply_text, flags=re.IGNORECASE):
        raw_rec_ids.append(m_id.upper())
    recommended_blends: list[dict[str, Any]] = []
    seen_bids: set[str] = set()
    for bid in raw_rec_ids:
        if not bid or bid in seen_bids:
            continue
        try:
            b = get_blend_by_id(maestri_db, bid)
            seen_bids.add(b["id"])
            recommended_blends.append(
                {
                    "id": b["id"],
                    "name": b["name"],
                    "rarity": b["rarity"],
                    "has_base": b["has_base"],
                    "prep_method": b["prep_method"],
                    "prep_method_label": b.get("prep_method_label") or b["prep_method"],
                    "caffeine": b["caffeine"],
                    "cost_per_cup": b["cost_per_cup"],
                    "temp_c": b["temp_c"],
                    "unlocked": b["unlocked"],
                    "rating": b.get("rating"),
                    "ingredients_summary": " + ".join(i.get("short_name") or i.get("name") or i["id"] for i in (b.get("ingredients") or [])),
                }
            )
            if len(recommended_blends) >= 5:
                break
        except Exception:
            continue

    action_results: list[dict[str, Any]] = []
    mutated = False
    live_workout: dict[str, Any] | None = None
    if res.get("ok") and proposed_actions:
        if auto_execute:
            action_results = execute_agent_actions(base_db, maestri_db, proposed_actions)
            mutated = any(a.get("ok") and a.get("type") != "start_live_workout" for a in action_results)
            for a in action_results:
                if a.get("ok") and a.get("type") == "start_live_workout" and isinstance(a.get("live_workout"), dict):
                    live_workout = a["live_workout"]
        else:
            for act in proposed_actions[:10]:
                action_results.append(
                    {
                        "type": str(act.get("type") or ""),
                        "ok": True,
                        "executed": False,
                        "pending": True,
                        "summary": str(act.get("summary") or act.get("type") or "Ação proposta"),
                        "params": _parse_params(act),
                    }
                )

    saved_ai = _save_chat_message(
        maestri_db,
        mode=clean_mode,
        role="assistant",
        content=reply_text,
        actions=action_results,
        highlights=highlights,
        follow_ups=follow_ups,
        model_used=str(res.get("model_used") or ""),
    )

    return {
        "ok": bool(res.get("ok")),
        "offline": bool(res.get("offline")),
        "configured": bool(res.get("configured")),
        "model_used": res.get("model_used"),
        "fallback_model_used": bool(res.get("fallback_model_used", False)),
        "error": res.get("error"),
        "mode": clean_mode,
        "mutated": mutated,
        "live_workout": live_workout,
        "recommended_blends": recommended_blends,
        "message": saved_ai,
    }
