from __future__ import annotations

from datetime import datetime, timezone
import json
import re
from typing import Any
import unicodedata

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
    apply_day_meal_override,
    create_food,
    create_meal_plan_item,
    create_off_diet_log,
    delete_food,
    delete_meal_plan_item,
    delete_off_diet_log,
    get_nutrition_overview,
    list_foods,
    list_meal_plan_items,
    rebalance_open_meals_for_day,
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
    "override_today_meal",
    "log_off_diet_item",
    "delete_off_diet_item",
    "rebalance_today_meals",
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


def _norm_txt(text: Any) -> str:
    norm = unicodedata.normalize("NFKD", str(text or ""))
    ascii_s = norm.encode("ascii", "ignore").decode("ascii").lower()
    ascii_s = re.sub(r"[^a-z0-9\s_]", " ", ascii_s)
    return re.sub(r"\s+", " ", ascii_s).strip()


_MEAL_KEY_ALIASES: dict[str, str] = {
    "cafe": "cafe",
    "cafe da manha": "cafe",
    "cafe_da_manha": "cafe",
    "manha": "cafe",
    "breakfast": "cafe",
    "desjejum": "cafe",
    "almoco": "almoco",
    "almoço": "almoco",
    "lunch": "almoco",
    "lanche": "lanche",
    "lanche da tarde": "lanche",
    "lanche_da_tarde": "lanche",
    "cuscuz": "lanche",
    "snack": "lanche",
    "jantar": "jantar",
    "janta": "jantar",
    "dinner": "jantar",
    "ceia": "ceia",
    "pre treino": "pre_treino",
    "pre_treino": "pre_treino",
    "pos treino": "pos_treino",
    "pos_treino": "pos_treino",
}


def _normalize_meal_key(raw: Any) -> str:
    s = _norm_txt(raw)
    if not s:
        return ""
    if s in _MEAL_KEY_ALIASES:
        return _MEAL_KEY_ALIASES[s]
    s_under = s.replace(" ", "_")
    if s_under in _MEAL_KEY_ALIASES:
        return _MEAL_KEY_ALIASES[s_under]
    for k, v in _MEAL_KEY_ALIASES.items():
        if k in s:
            return v
    return s_under


def _normalize_qty_unit(raw: Any) -> str:
    s = _norm_txt(raw)
    if s in ("g", "gr", "grama", "gramas"):
        return "g"
    if s in ("un", "und", "unid", "unidade", "unidades", "ovo", "ovos", "unit"):
        return "un"
    if s in ("kg", "quilo", "quilos", "kilo"):
        return "kg"
    return s or "g"


def _normalize_scale_rule(raw: Any) -> str:
    s = _norm_txt(raw)
    aliases = {
        "fixo": "fixo",
        "fixed": "fixo",
        "proteina": "proteina",
        "protein": "proteina",
        "carbo": "carbo",
        "carboidrato": "carbo",
        "carbs": "carbo",
        "gordura": "gordura",
        "fat": "gordura",
        "calorias": "calorias",
        "kcal": "calorias",
    }
    return aliases.get(s, "fixo")


def _pick_first(d: dict[str, Any], keys: tuple[str, ...]) -> Any:
    for k in keys:
        if k in d and d[k] is not None and d[k] != "":
            return d[k]
    return None


def _resolve_food_id(maestri_db: MaestriDB, raw_food: Any) -> str:
    raw = str(raw_food or "").strip()
    if not raw:
        return ""
    foods = list_foods(maestri_db)
    by_id = {f["id"]: f["id"] for f in foods}
    if raw in by_id:
        return raw
    low = raw.lower()
    for fid in by_id:
        if fid.lower() == low:
            return fid
    q_norm = _norm_txt(raw.replace("_", " "))
    # Match exato de nome normalizado ou slug
    for f in foods:
        if _norm_txt(f["name"]) == q_norm or _norm_txt(f["id"].replace("_", " ")) == q_norm:
            return f["id"]
    # Match parcial forte (ex: "girassol", "gergelim", "linhaca", "amendoim")
    q_tokens = [t for t in q_norm.split() if len(t) >= 3]
    best_id = ""
    best_score = 0.0
    for f in foods:
        f_norm = _norm_txt(f["name"])
        if q_norm and (q_norm in f_norm or f_norm in q_norm):
            score = min(len(q_norm), len(f_norm)) / max(1, max(len(q_norm), len(f_norm))) + 0.5
        elif q_tokens:
            hits = sum(1 for t in q_tokens if t in f_norm)
            score = hits / len(q_tokens) if hits else 0.0
        else:
            score = 0.0
        if score > best_score:
            best_score = score
            best_id = f["id"]
    if best_score >= 0.75 and best_id:
        return best_id
    return raw


def _resolve_meal_item_id(maestri_db: MaestriDB, params: dict[str, Any]) -> int | None:
    raw_id = _pick_first(params, ("item_id", "meal_item_id", "plan_item_id", "id"))
    if raw_id is not None:
        try:
            return int(raw_id)
        except Exception:
            pass
    mkey_raw = _pick_first(params, ("meal_key", "meal", "meal_name", "refeicao"))
    fid_raw = _pick_first(params, ("food_id", "food", "food_name", "alimento", "name"))
    mkey = _normalize_meal_key(mkey_raw) if mkey_raw else ""
    fid = _resolve_food_id(maestri_db, fid_raw) if fid_raw else ""
    if not fid:
        return None
    all_items = list_meal_plan_items(maestri_db)
    if mkey:
        match = next((x for x in all_items if x["meal_key"] == mkey and x["food_id"] == fid), None)
        if match:
            return int(match["id"])
    # Se o alimento aparece apenas uma vez no plano inteiro, resolve mesmo sem meal_key exato
    matches = [x for x in all_items if x["food_id"] == fid]
    if len(matches) == 1:
        return int(matches[0]["id"])
    return None


def _normalize_action_params(
    maestri_db: MaestriDB,
    atype: str,
    raw_params: dict[str, Any],
) -> dict[str, Any]:
    """Normaliza aliases comuns emitidos pelo LLM para os nomes exatos esperados pelo backend."""
    p = dict(raw_params or {})

    if atype == "add_meal_item":
        mkey = _pick_first(p, ("meal_key", "meal", "meal_name", "refeicao"))
        if mkey is not None:
            p["meal_key"] = _normalize_meal_key(mkey)
        fid = _pick_first(p, ("food_id", "food", "food_name", "alimento", "name"))
        if fid is not None:
            p["food_id"] = _resolve_food_id(maestri_db, fid)
        qty = _pick_first(p, ("base_qty", "qty", "quantity", "grams", "gramas", "amount_g", "amount", "quantidade"))
        if qty is not None:
            p["base_qty"] = float(qty)
        unit = _pick_first(p, ("qty_unit", "unit", "unidade"))
        if unit is not None:
            p["qty_unit"] = _normalize_qty_unit(unit)
        rule = _pick_first(p, ("scale_rule", "rule", "regra"))
        if rule is not None:
            p["scale_rule"] = _normalize_scale_rule(rule)

    elif atype == "update_meal_item":
        resolved_id = _resolve_meal_item_id(maestri_db, p)
        if resolved_id is not None:
            p["item_id"] = resolved_id
        mkey = _pick_first(p, ("meal_key", "meal", "meal_name", "refeicao"))
        if mkey is not None:
            p["meal_key"] = _normalize_meal_key(mkey)
        fid = _pick_first(p, ("food_id", "food", "food_name", "alimento"))
        if fid is not None:
            p["food_id"] = _resolve_food_id(maestri_db, fid)
        qty = _pick_first(p, ("base_qty", "qty", "new_qty", "quantity", "grams", "gramas", "amount_g", "amount", "quantidade"))
        if qty is not None:
            p["base_qty"] = float(qty)
        unit = _pick_first(p, ("qty_unit", "unit", "unidade"))
        if unit is not None:
            p["qty_unit"] = _normalize_qty_unit(unit)
        rule = _pick_first(p, ("scale_rule", "rule", "regra"))
        if rule is not None:
            p["scale_rule"] = _normalize_scale_rule(rule)

    elif atype == "remove_meal_item":
        resolved_id = _resolve_meal_item_id(maestri_db, p)
        if resolved_id is not None:
            p["item_id"] = resolved_id
        mkey = _pick_first(p, ("meal_key", "meal", "meal_name", "refeicao"))
        if mkey is not None:
            p["meal_key"] = _normalize_meal_key(mkey)
        fid = _pick_first(p, ("food_id", "food", "food_name", "alimento"))
        if fid is not None:
            p["food_id"] = _resolve_food_id(maestri_db, fid)

    elif atype in ("create_food", "update_food"):
        alias_map = {
            "food_id": ("food_id", "id"),
            "name": ("name", "nome"),
            "store": ("store", "local", "loja"),
            "unit": ("unit", "unidade"),
            "price": ("price", "preco", "price_brl"),
            "kcal": ("kcal", "calories", "calorias"),
            "protein": ("protein", "P", "proteina", "proteinas"),
            "carbs": ("carbs", "C", "carbo", "carboidrato", "carboidratos"),
            "fat": ("fat", "G", "gordura", "gorduras"),
            "fiber": ("fiber", "fibra", "fibras"),
        }
        for target_k, src_keys in alias_map.items():
            if target_k not in p or p[target_k] is None:
                val = _pick_first(p, src_keys)
                if val is not None:
                    p[target_k] = val
        if atype == "update_food" and p.get("food_id"):
            p["food_id"] = _resolve_food_id(maestri_db, p["food_id"])

    elif atype == "set_salad_availability":
        fid = _pick_first(p, ("food_id", "food", "id", "name"))
        if fid is not None:
            p["food_id"] = _resolve_food_id(maestri_db, fid)

    elif atype == "mark_meal_completed":
        mkey = _pick_first(p, ("meal_key", "meal", "meal_name", "refeicao"))
        if mkey is not None:
            p["meal_key"] = _normalize_meal_key(mkey)

    elif atype == "override_today_meal":
        mkey = _pick_first(p, ("meal_key", "meal", "meal_name", "refeicao"))
        if mkey is not None:
            p["meal_key"] = _normalize_meal_key(mkey)
        fid = _pick_first(p, ("food_id", "food", "food_name", "alimento"))
        if fid is not None:
            p["food_id"] = _resolve_food_id(maestri_db, fid)
        resolved_id = _resolve_meal_item_id(maestri_db, p)
        if resolved_id is not None:
            p["item_id"] = resolved_id
        qty = _pick_first(p, ("qty", "base_qty", "new_qty", "quantity", "grams", "gramas", "amount_g"))
        if qty is not None:
            p["qty"] = float(qty)
        unit = _pick_first(p, ("qty_unit", "unit", "unidade"))
        if unit is not None:
            p["qty_unit"] = _normalize_qty_unit(unit)

    elif atype == "log_off_diet_item":
        alias_map = {
            "name": ("name", "nome", "food_name", "alimento", "item"),
            "qty_desc": ("qty_desc", "porcao", "quantidade", "qty"),
            "eaten_at": ("eaten_at", "hora", "time"),
            "kcal": ("kcal", "calories", "calorias"),
            "protein": ("protein", "P", "proteina"),
            "carbs": ("carbs", "C", "carbo", "carboidrato"),
            "fat": ("fat", "G", "gordura"),
            "fiber": ("fiber", "fibra"),
        }
        for tk, sk in alias_map.items():
            if tk not in p or p[tk] is None:
                val = _pick_first(p, sk)
                if val is not None:
                    p[tk] = val

    elif atype == "log_hydration":
        if p.get("water_ml") is None and p.get("delta_ml") is None:
            ml = _pick_first(p, ("ml", "amount_ml", "qty_ml"))
            if ml is not None:
                p["delta_ml"] = int(ml)

    elif atype == "update_biometrics":
        bio_aliases = {
            "target_weight_kg": ("target_weight_kg", "peso_meta", "meta_peso"),
            "height_cm": ("height_cm", "altura", "altura_cm"),
            "age": ("age", "idade"),
            "manual_weight_kg": ("manual_weight_kg", "peso_manual"),
        }
        for target_k, src_keys in bio_aliases.items():
            if target_k not in p or p[target_k] is None:
                val = _pick_first(p, src_keys)
                if val is not None:
                    p[target_k] = val

    elif atype in ("restock_tea_jar", "update_tea_jar", "delete_tea_jar"):
        jid = _pick_first(p, ("jar_id", "id", "ingredient_id"))
        if jid is not None:
            p["jar_id"] = str(jid).strip().upper()

    return p


def execute_single_action(
    base_db: Database,
    maestri_db: MaestriDB,
    action: dict[str, Any],
) -> dict[str, Any]:
    """Executa uma única ação validada contra o SQLite Maestri e retorna relatório auditável."""
    atype = str(action.get("type") or "").strip().lower()
    summary_hint = str(action.get("summary") or "").strip()
    params = _normalize_action_params(maestri_db, atype, _parse_params(action))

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
            item_id = _resolve_meal_item_id(maestri_db, params)
            if item_id is None:
                raise ValueError("Não encontrei esse item na refeição. Informe o item_id ou refeição + alimento válido.")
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
            item_id = _resolve_meal_item_id(maestri_db, params)
            if item_id is None:
                raise ValueError("Não encontrei esse item para remover. Informe item_id ou refeição + alimento válido.")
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
                completed_at=params.get("completed_at"),
                swapped_pts=params.get("swapped_pts") if "swapped_pts" in params else None,
                notes=params.get("notes"),
                base_db=base_db,
            )
            at_lbl = f" às {res['completed_at']}" if res.get("completed_at") else ""
            return {
                "type": atype,
                "ok": True,
                "executed": True,
                "entity_id": mkey,
                "summary": f"Refeição '{mkey}' {'concluída' + at_lbl if res.get('completed') else 'reaberta'}.",
                "params": params,
            }

        if atype == "override_today_meal":
            act_sub = str(params.get("action") or "").strip().lower()
            if not act_sub:
                if params.get("reset") is True:
                    act_sub = "reset_meal"
                elif params.get("enabled") is not None and params.get("qty") is None:
                    act_sub = "toggle_item"
                elif params.get("item_id") is not None and params.get("qty") is not None:
                    act_sub = "set_qty"
                elif params.get("food_id") and params.get("qty") is not None:
                    act_sub = "add_item"
                else:
                    act_sub = "set_qty"
            res = apply_day_meal_override(
                maestri_db,
                action=act_sub,
                log_date=params.get("log_date"),
                meal_key=params.get("meal_key"),
                item_id=int(params["item_id"]) if params.get("item_id") is not None else None,
                food_id=params.get("food_id"),
                enabled=params.get("enabled"),
                qty=float(params["qty"]) if params.get("qty") is not None else None,
                qty_unit=params.get("qty_unit"),
                sync_open_meals_by_food_id=bool(params.get("sync_open_meals_by_food_id", False)),
            )
            return {
                "type": atype,
                "ok": True,
                "executed": True,
                "entity_id": res.get("meal_key") or params.get("meal_key") or "today",
                "summary": summary_hint or f"Ajuste aplicado só para hoje ({act_sub}).",
                "params": params,
            }

        if atype == "log_off_diet_item":
            created = create_off_diet_log(maestri_db, {**params, "source": "quiron_ai"})
            return {
                "type": atype,
                "ok": True,
                "executed": True,
                "entity_id": created["id"],
                "summary": f"Fora da dieta registrado ({created['eaten_at']}): {created['name']} ({created['kcal']:.0f} kcal, P {created['protein']:.0f}g)",
                "params": params,
            }

        if atype == "delete_off_diet_item":
            eid = int(params.get("entry_id") or params.get("id") or 0)
            if eid <= 0:
                raise ValueError("Informe o ID do registro fora da dieta para remover.")
            delete_off_diet_log(maestri_db, eid)
            return {
                "type": atype,
                "ok": True,
                "executed": True,
                "entity_id": eid,
                "summary": f"Registro fora da dieta #{eid} removido.",
                "params": params,
            }

        if atype == "rebalance_today_meals":
            res = rebalance_open_meals_for_day(base_db, maestri_db, log_date=params.get("log_date"))
            return {
                "type": atype,
                "ok": bool(res.get("ok")),
                "executed": True,
                "entity_id": res.get("date"),
                "summary": res.get("message") or "Refeições abertas de hoje reequilibradas.",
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
    """
    Constrói contexto ENXUTO e escopado por modo para cortar ~80% dos tokens de entrada
    sem perder nenhum ID necessário para ações exatas no banco.
    """
    base = build_maestri_context(base_db, maestri_db, include_chadex=False)
    msg_low = _norm_txt(user_message)

    want_nutrition = mode == "nutricao" or (
        mode == "geral"
        and (
            active_tab == "nutrition"
            or any(
                k in msg_low
                for k in (
                    "dieta", "refeic", "cafe", "almoco", "jantar", "lanche", "comida", "alimento",
                    "caloria", "kcal", "proteina", "carbo", "gordura", "salada", "mercado", "granel",
                    "macro", "micro", "vitamina", "ferro", "sodio", "amendoim", "ovo", "frango",
                    "arroz", "feijao", "aveia", "banana", "girassol", "gergelim", "linhaca", "pts",
                )
            )
        )
    )
    want_workouts = mode == "treino" or (
        mode == "geral"
        and (
            active_tab == "workouts"
            or any(
                k in msg_low
                for k in (
                    "treino", "exercic", "barra", "flexao", "agach", "corrida", "futebol", "band",
                    "elastico", "serie", "repet", "rpe", "skill", "calistenia", "pistol", "muscle",
                    "handstand", "planche", "lever", "core", "perna", "superior", "template",
                )
            )
        )
    )
    want_chadex = mode == "chadex" or (
        mode == "geral"
        and (
            active_tab == "chadex"
            or any(
                k in msg_low
                for k in (
                    "cha", "tisana", "infus", "blend", "chadex", "decoc", "potinho", "bar",
                    "camomila", "hibisco", "hortela", "mate", "lavanda", "cardamomo", "gengibre",
                    "canela", "laranja", "cacau", "coco", "erva doce", "cravo", "anis",
                )
            )
        )
    )

    bio = base["biometrics"]
    nut = base["nutrition"]
    wk = base["workouts"]

    ctx: dict[str, Any] = {
        "time": base["current_time_iso"],
        "hour": base["current_hour"],
        "caffeine_cutoff_active": base["caffeine_cutoff_active"],
        "mode": mode,
        "biometrics": {
            "active_weight_kg": bio.get("active_weight_kg"),
            "weight_7d_kg": bio.get("weight_7d_kg"),
            "weight_ema_kg": bio.get("weight_ema_kg"),
            "weekly_delta_kg": bio.get("weight_weekly_delta_kg"),
            "target_weight_kg": bio.get("target_weight_kg"),
            "days_to_deadline": bio.get("days_to_deadline"),
            "tmb_kcal": bio.get("tmb_kcal"),
            "get_kcal": bio.get("get_kcal"),
            "water_ml": f"{bio.get('water_today_ml') or 0}/{int((bio.get('water_target_l') or 3.0) * 1000)}",
        },
        "nutrition_kpi": {
            "mode_id": nut["active_mode"]["id"],
            "mode_name": nut["active_mode"]["name"],
            "targets": nut["targets"],
            "planned": nut["planned_totals"],
            "meals_done": f"{nut['today_meals_completed']}/{nut['today_meals_total']}",
        },
        "workouts_kpi": {
            "workouts_7d": wk["weekly"]["workouts_7d"],
            "adherence_7d_pct": wk["weekly"]["diet_adherence_7d_pct"],
            "latest": wk["latest_session"],
        },
    }
    if focus_context:
        ctx["focus"] = focus_context

    catalog: dict[str, Any] = {}

    if want_nutrition:
        ctx["nutrition_kpi"]["micros_attention"] = nut["micros_attention"]
        try:
            nut_ov = get_nutrition_overview(base_db, maestri_db)
            ctx["today_diet"] = {
                "consumed": nut_ov["consumed_totals"],
                "open_planned": nut_ov["open_totals"],
                "remaining_to_target": nut_ov["remaining_to_target"],
                "meals_status": [
                    f"{m['meal_key']}:{'feito ' + (m.get('completed_at') or '') if m['completed'] else 'aberta'}({m['totals']['kcal']:.0f}kcal)"
                    for m in nut_ov["meals"]
                ],
                "off_diet_today": [
                    f"#{od['id']} {od['eaten_at']} {od['name']}({od['kcal']:.0f}kcal,P{od['protein']:.0f}g)"
                    for od in (nut_ov.get("off_diet_items") or [])
                ],
            }
        except Exception:
            pass
        foods = list_foods(maestri_db)
        meal_items = list_meal_plan_items(maestri_db)
        catalog["foods_format"] = "id|name|unit|R$price|kcal|P|C|G"
        catalog["foods"] = [
            f"{f['id']}|{f['name']}|{f['unit']}|{f['price']:.2f}|{f['kcal']:.0f}|{f['protein']:.1f}|{f['carbs']:.1f}|{f['fat']:.1f}"
            for f in foods
        ]
        catalog["meal_plan"] = [
            {
                "item_id": m["id"],
                "meal_key": m["meal_key"],
                "food_id": m["food_id"],
                "base_qty": m["base_qty"],
                "qty_unit": m["qty_unit"],
                "scale_rule": m["scale_rule"],
                "enabled": bool(m["enabled"]),
            }
            for m in meal_items
        ]

    if want_workouts:
        exercises = list_exercises(maestri_db)
        templates = list_templates(maestri_db)
        recent_sessions = list_sessions(maestri_db, limit=3)
        all_eq = _load_equipment_rows(maestri_db, only_available=False)
        ctx["equipment"] = [
            {
                "id": eq["id"],
                "name": eq["name"],
                "avail": bool(eq["available"]),
                **({"kg": f"{eq['band_tension_min_kg']}-{eq['band_tension_max_kg']}"} if eq.get("band_tension_max_kg") else {}),
            }
            for eq in all_eq
        ]
        catalog["exercises_format"] = "id|name|pattern|L{lvl}|metric|band|status"
        catalog["exercises"] = [
            f"{e['id']}|{e['name']}|{e.get('pattern') or ''}|L{e.get('level') or 2}|{e.get('metric_type') or 'reps'}|{e.get('band_usage') or 'nenhum'}|{e.get('status') or 'desbloqueado'}"
            for e in exercises
        ]
        catalog["workout_templates"] = [
            {
                "id": t["id"],
                "name": t["name"],
                "modality": t["modality"],
                "exercise_ids": t.get("exercise_ids") or [x["exercise_id"] for x in (t.get("items") or []) if isinstance(x, dict) and x.get("exercise_id")],
            }
            for t in templates
        ]
        catalog["recent_sessions"] = [
            {
                "id": s["id"],
                "date": s["session_date"],
                "modality": s["modality"],
                "title": s["title"],
                "min": s["duration_min"],
                "P": s["avg_rpe_p"],
                "E": s["avg_exec_e"],
                "sets": [f"{st['exercise_id']}:{st['reps']}r(P{st['rpe_p']}/E{st['exec_e']})" for st in (s.get("sets") or [])[:8]],
            }
            for s in recent_sessions
        ]

    if want_chadex:
        try:
            from app.chadex_v3 import select_smart_album_candidates

            jars = list_tea_jars(maestri_db)
            ch_ov = get_chadex_overview(maestri_db)
            ctx["chadex_live"] = {
                "level": ch_ov["profile"]["level"],
                "streak_days": ch_ov["streak"]["current_streak_days"],
                "brewed_today": ch_ov["streak"]["brewed_today"],
                "caffeine_cutoff_active": ch_ov["caffeine_cutoff_active"],
                "tannin_guard_active": ch_ov["tannin_guard_active"],
                "low_stock": [j["id"] for j in (ch_ov["analytics"].get("low_stock_jars") or [])],
            }
            catalog["tea_jars_format"] = "id|name|group|caffeine|rem_g|temp_c"
            catalog["tea_jars"] = [
                f"{j['id']}|{j['name']}|{j['group_type']}|{j['caffeine']}|{j['remaining_g']}g|{j['temp_c']}C"
                for j in jars
            ]
            catalog["tea_custom_boss"] = [
                f"{b['id']}|{b['name']}|{'base' if b['has_base'] else 'sem_base'}|{b['prep_method']}"
                for b in _load_custom_blends(maestri_db)[:15]
            ]
            smart_tea = select_smart_album_candidates(maestri_db, query_text=user_message, limit=15)
            catalog["tea_album_candidates"] = [
                f"{b['id']}|{b['name']}|{b['rarity']}|{b['caffeine']}|{b['prep_method']}|{b['temp_c']}C|R${b['cost_per_cup']:.2f}|{'ok' if b['unlocked'] else 'novo'}|{'+'.join(i['short_name'] for i in (b.get('ingredients') or []))}"
                for b in smart_tea["candidates"]
            ]
        except Exception:
            pass

    if catalog:
        ctx["catalog_ids"] = catalog
    return ctx


def _build_system_prompt(mode: str, auto_execute: bool) -> str:
    mode_focus = {
        "treino": (
            "FOCO: TREINOS, CALISTENIA COM BANDS, SKILL TREES E QUALIDADE (P e E). "
            "Use EXCLUSIVAMENTE `exercise_id` de `catalog_ids.exercises` respeitando `equipment`."
        ),
        "nutricao": (
            "FOCO: NUTRIÇÃO (TACO/TBCA, AUTO-ESCALA, MICROS E CUSTO). "
            "Para editar o plano alimentar use os IDs exatos de `catalog_ids.meal_plan` (`item_id`, `meal_key`, `food_id`) e `catalog_ids.foods`."
        ),
        "chadex": (
            "FOCO: SOMMELIER CHÁDEX. Recomende blends reais de `catalog_ids.tea_album_candidates` ou `tea_custom_boss`, "
            "citando o código real (`CHA-xxxx`, `CHA-SBxxx`, `CHA-Lxxx`) e preenchendo `recommended_blend_ids`. "
            "Respeite `caffeine_cutoff_active` e `tannin_guard_active`."
        ),
        "executivo": (
            "FOCO: BIOMETRIA E ESTRATÉGIA. Cruze peso (7d/EMA), adesão alimentar, treinos e hidratação para propor 1–3 ajustes objetivos."
        ),
    }.get(mode, "FOCO: ASSISTENTE INTEGRADO QUÍRON (Balança, Biometria, Alimentação, Treinos e CháDex).")

    action_schemas_by_mode = {
        "nutricao": (
            'AÇÕES DE ALIMENTAÇÃO (`params_json` com chaves EXATAS):\n'
            '- SÓ HOJE (não muda cardápio fixo nem refeições já concluídas):\n'
            '  - log_off_diet_item: {"name","qty_desc":"2 fatias","eaten_at":"13:30","kcal":480,"protein":20,"carbs":52,"fat":20,"notes":""}\n'
            '  - override_today_meal: {"meal_key":"jantar","item_id":20,"qty":50} ou {"meal_key":"jantar","food_id":"arroz","qty":50} ou {"meal_key":"jantar","item_id":20,"enabled":false}\n'
            '  - rebalance_today_meals: {} (recalcula porções das refeições abertas de hoje)\n'
            '  - mark_meal_completed: {"meal_key":"cafe","completed":true,"completed_at":"08:15"}\n'
            '- CARDÁPIO FIXO (vale para próximas refeições e próximos dias):\n'
            '  - create_food: {"name","store":"Mercado|Granel|Feira","unit":"kg|un","price":25.0,"kcal":580,"protein":26,"carbs":16,"fat":49,"fiber":8}\n'
            '  - update_food: {"food_id","price?":15.0} | add_meal_item: {"meal_key","food_id","base_qty":20,"qty_unit":"g|un","scale_rule":"fixo|proteina|carbo|gordura|calorias"}\n'
            '  - update_meal_item: {"item_id":37,"base_qty":10} | remove_meal_item: {"item_id":37} | activate_diet_mode: {"mode_id"} | log_hydration: {"delta_ml":500}'
        ),
        "treino": (
            'AÇÕES DE TREINO (`params_json` com chaves EXATAS):\n'
            '- start_live_workout: {"name","modality":"calistenia|circuito_chuva|mobilidade|corrida|futebol","rationale","estimated_duration_min":40,"exercises":[{"exercise_id","sets":3,"target_min":8,"target_max":12,"rest_sec":90,"band_mode":"nenhum|assistencia|resistencia","band_id":"band_media"|null,"target_p":8,"target_e":8.5,"notes":""}]}\n'
            '- update_equipment: {"equipment_id","available":true|false}\n'
            '- update_exercise_status: {"exercise_id","status":"bloqueado_meta_futura|desbloqueado|em_progresso|dominado"}\n'
            '- create_workout_template / update_workout_template: {"template_id?","name","modality","exercise_ids":[...]}\n'
            '- create_exercise / update_exercise / create_workout_session / update_workout_session'
        ),
        "chadex": (
            'AÇÕES DE CHÁDEX (`params_json` com chaves EXATAS):\n'
            '- log_tea_cup: {"blend_id":"CHA-0001","cups":1}\n'
            '- create_custom_tea_blend: {"name","ingredients":[{"ingredient_id","grams":1.5}],"prep_method":"infusao|decoccao_leve|infusao_dupla|cold_brew","prep_tips":""}\n'
            '- update_tea_blend: {"blend_id","prep_tips?":"","name?":""}\n'
            '- create_tea_jar / update_tea_jar / restock_tea_jar: {"jar_id","grams_added":50,"price_per_kg?":80}'
        ),
        "executivo": (
            'AÇÕES (`params_json` com chaves EXATAS):\n'
            '- update_biometrics: {"target_weight_kg?":73,"activity_level?":"moderado","water_ml_per_kg?":40}\n'
            '- activate_diet_mode: {"mode_id"} | log_hydration: {"delta_ml":500}'
        ),
    }
    actions_doc = action_schemas_by_mode.get(
        mode,
        (
            'AÇÕES (`params_json` com chaves EXATAS):\n'
            '- Alimentação: create_food, update_food, add_meal_item {"meal_key","food_id","base_qty","qty_unit","scale_rule"}, update_meal_item {"item_id","base_qty"}, remove_meal_item {"item_id"}, activate_diet_mode, set_salad_availability\n'
            '- Treino: start_live_workout, update_equipment, update_exercise_status, create_workout_template, update_workout_template, create_exercise\n'
            '- Biometria/Chá: update_biometrics, log_hydration {"delta_ml"}, log_tea_cup {"blend_id","cups"}, create_custom_tea_blend, restock_tea_jar'
        ),
    )

    confirm_rule = (
        "CONFIRMAÇÃO: Toda ação em `actions` pede aprovação do usuário antes de gravar — diga 'Preparei a alteração para você confirmar', nunca 'já alterei'."
        if not auto_execute
        else "Execução direta autorizada."
    )

    return (
        f"Você é Quíron, assistente pessoal de saúde, alimentação, treinos e chás. {mode_focus}\n"
        f"{actions_doc}\n"
        f"{confirm_rule}\n"
        "REGRAS: Cite números reais de `live_state`; use apenas IDs reais de `catalog_ids`; responda de forma direta e enxuta em PT-BR; se for apenas dúvida, retorne `actions: []`."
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
    Conversa multi-turno com o Quíron com execução validada de ações reais no banco.
    """
    clean_msg = (message or "").strip()
    if not clean_msg:
        raise ValueError("Digite uma mensagem para Quíron.")

    clean_mode = mode if mode in AGENT_MODES else "geral"
    cfg = get_ai_config(maestri_db)

    # Histórico recente ISOLADO POR MODO (últimas 4 mensagens curtas para economizar tokens)
    history = list_chat_messages(maestri_db, mode=clean_mode, limit=4)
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
    nut = ctx["nutrition_kpi"]
    wk = ctx["workouts_kpi"]

    fallback = {
        "reply": (
            f"Estou sem acesso momentâneo à API Gemini, mas aqui está seu panorama atual: "
            f"peso ativo {bio['active_weight_kg']} kg (meta {bio['target_weight_kg']} kg), "
            f"dieta {nut['mode_name']} ({nut['targets']['kcal']} kcal), "
            f"{wk['workouts_7d']} treino(s) nos últimos 7 dias."
        ),
        "highlights": [
            f"Peso ativo: {bio['active_weight_kg']} kg",
            f"Meta diária: {nut['targets']['kcal']} kcal",
        ],
        "actions": [],
        "follow_ups": ["Tentar novamente", "Ver resumo da semana"],
    }

    system_prompt = _build_system_prompt(clean_mode, auto_execute=auto_execute)
    user_prompt = json.dumps(
        {
            "history": [
                {"role": m["role"], "content": m["content"][:320]}
                for m in history[-4:]
            ],
            "user_message": clean_msg,
            "live_state": ctx,
        },
        ensure_ascii=False,
        separators=(",", ":"),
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
        temperature=0.25,
        max_output_tokens=1400,
        thinking_budget=256 if clean_mode == "executivo" else 0,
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
                atype_clean = str(act.get("type") or "").strip().lower()
                norm_params = _normalize_action_params(maestri_db, atype_clean, _parse_params(act))
                action_results.append(
                    {
                        "type": atype_clean,
                        "ok": True,
                        "executed": False,
                        "pending": True,
                        "summary": str(act.get("summary") or atype_clean or "Ação proposta"),
                        "params": norm_params,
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
        "usage": res.get("usage"),
        "error": res.get("error"),
        "mode": clean_mode,
        "mutated": mutated,
        "live_workout": live_workout,
        "recommended_blends": recommended_blends,
        "message": saved_ai,
    }
