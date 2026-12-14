from __future__ import annotations

from datetime import datetime, timezone
import json
from typing import Any

from app.biometrics import log_hydration, update_biometrics
from app.chadex import create_custom_blend, drink_blend, list_tea_jars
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
    delete_meal_plan_item,
    list_foods,
    list_meal_plan_items,
    set_salad_item_availability,
    update_food,
    update_meal_plan_item,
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
        "description": "Quíron completo com autonomia sobre balança, dieta, treinos e CháDex.",
    },
    "treino": {
        "id": "treino",
        "label": "Coach Treino",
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
        "description": "Sugere blends respeitando corte de cafeína, cria Boss Blends e registra xícaras.",
    },
    "executivo": {
        "id": "executivo",
        "label": "Metas & Review",
        "icon": "📊",
        "description": "Revisão cruzada de peso, aderência, metas biométricas e hidratação.",
    },
}

SUPPORTED_ACTION_TYPES: list[str] = [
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


def list_chat_messages(maestri_db: MaestriDB, limit: int = 40) -> list[dict[str, Any]]:
    lim = max(1, min(200, int(limit)))
    with maestri_db.connect() as conn:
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


def clear_chat_messages(maestri_db: MaestriDB) -> dict[str, Any]:
    with maestri_db.connect() as conn:
        cur = conn.execute("DELETE FROM copilot_messages")
    return {"cleared": True, "deleted_count": cur.rowcount}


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
            tpl = create_template(maestri_db, params)
            return {
                "type": atype,
                "ok": True,
                "executed": True,
                "entity_id": tpl["id"],
                "summary": f"Template criado: {tpl['name']} ({len(tpl['exercise_ids'])} exercícios)",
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
            ex_ids = list(cur["exercise_ids"])
            if isinstance(params.get("exercise_ids"), list):
                ex_ids = [str(x).strip() for x in params["exercise_ids"] if str(x).strip()]
            for add_id in params.get("add_exercise_ids") or []:
                s_id = str(add_id).strip()
                if s_id and s_id not in ex_ids:
                    ex_ids.append(s_id)
            for rem_id in params.get("remove_exercise_ids") or []:
                s_id = str(rem_id).strip()
                ex_ids = [x for x in ex_ids if x != s_id]

            upd = update_template(
                maestri_db,
                tpl_id,
                {
                    "name": params.get("name", cur["name"]),
                    "modality": params.get("modality", cur["modality"]),
                    "exercise_ids": ex_ids,
                },
            )
            return {
                "type": atype,
                "ok": True,
                "executed": True,
                "entity_id": upd["id"],
                "summary": f"Template atualizado: {upd['name']} ({len(upd['exercise_ids'])} exercícios)",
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
            created = create_custom_blend(maestri_db, params)
            return {
                "type": atype,
                "ok": True,
                "executed": True,
                "entity_id": created["id"],
                "summary": f"Blend salvo no CháDex: {created['name']} ({created['id']})",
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
            {
                "id": e["id"],
                "name": e["name"],
                "modality": e["modality"],
                "muscle_group": e["muscle_group"],
                "sets_reps": f"{e['default_sets']}x{e['default_reps']}",
            }
            for e in exercises
        ],
        "workout_templates": [
            {
                "id": t["id"],
                "name": t["name"],
                "exercise_ids": t["exercise_ids"],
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
    }
    return ctx


def _build_system_prompt(mode: str, auto_execute: bool) -> str:
    mode_focus = {
        "treino": (
            "FOCO ATUAL: COACH TÉCNICO DE TREINO MAESTRI (P e E). "
            "Acompanhe progressão real (E >= 8), alerte sobrecarga técnica (P >= 9 e E <= 6), proponha e EXECUTE mudanças nos treinos, "
            "crie novos exercícios, atualize templates (add_exercise_ids/remove_exercise_ids), renomeie títulos/notas de sessões "
            "e registre sessões quando o usuário pedir ou relatar um treino."
        ),
        "nutricao": (
            "FOCO ATUAL: NUTRICIONISTA MAESTRI (TACO/TBCA, AUTO-ESCALA E CUSTO-BENEFÍCIO). "
            "Cadastre novos alimentos com tabela TACO/TBCA realista (kcal, protein, carbs, fat, fiber e micros principais + preço médio BR), "
            "adicione/ajuste itens nas refeições, troque modos de dieta e ajuste a disponibilidade da salada."
        ),
        "chadex": (
            "FOCO ATUAL: SOMMELIER DO CHÁDEX. "
            "Respeite rigorosamente o corte de cafeína após o horário configurado, crie Boss Blends personalizados usando apenas tea_jar_ids existentes "
            "e registre xícaras tomadas."
        ),
        "executivo": (
            "FOCO ATUAL: REVISÃO EXECUTIVA & METAS MAESTRI. "
            "Cruze peso normalizado 7d/EMA, dieta, treinos P/E e ajuste metas biométricas, prazo ou modo de dieta quando solicitado."
        ),
    }.get(
        mode,
        "FOCO ATUAL: QUÍRON GERAL com autonomia completa sobre Treinos, Nutrição, Biometria e CháDex.",
    )

    actions_doc = """
AÇÕES AUTÔNOMAS DISPONÍVEIS (retorne no array `actions` com `type`, `summary` em PT-BR e `params_json` como string JSON válida):
1. create_exercise: {"name","modality":"calistenia|corrida|futebol","muscle_group","default_sets":3,"default_reps":10,"default_rest_sec":90,"notes"}
2. update_exercise: {"exercise_id","name?","muscle_group?","default_sets?","default_reps?","default_rest_sec?","notes?"}
3. delete_exercise: {"exercise_id"}
4. create_workout_template: {"name","modality":"calistenia","exercise_ids":["id1","id2"]}
5. update_workout_template: {"template_id","name?","add_exercise_ids?":["id"],"remove_exercise_ids?":["id"],"exercise_ids?":["..."]}
6. create_workout_session: {"session_date":"YYYY-MM-DD","modality","title","duration_min","distance_km?","avg_rpe_p?","avg_exec_e?","weather_rescheduled?":false,"notes?","sets?":[{"exercise_id","reps","load_kg":0,"rpe_p":8,"exec_e":8.5}]}
7. update_workout_session: {"session_id":123 ou "latest","title?","session_date?","duration_min?","distance_km?","avg_rpe_p?","avg_exec_e?","weather_rescheduled?","reschedule_note?","notes?"}
8. create_food: {"name","store":"Mercado|Feira|Granel","unit":"kg|un","price":12.0,"yield_factor":1.0,"unit_weight_g":1000,"kcal":100,"protein":10,"carbs":10,"fat":2,"fiber":2,"calcium":20,"iron":1.0,"magnesium":25,"potassium":250,"zinc":0.8,"sodium":10,"vit_c":5,"vit_d":0,"vit_b12":0,"vit_a":10,"folate":20,"vit_e":0.5,"omega3":0.05}
9. update_food: {"food_id","price?","name?","kcal?","protein?","carbs?","fat?"}
10. add_meal_item: {"meal_key":"cafe|almoco|lanche|jantar|extra","meal_name?","food_id","base_qty":100,"qty_unit":"g|un","scale_rule":"fixo|proteina|carbo|gordura|calorias","is_extra?":false}
11. update_meal_item: {"item_id" ou ("meal_key"+"food_id"),"base_qty?","scale_rule?","enabled?"}
12. remove_meal_item: {"item_id" ou ("meal_key"+"food_id")}
13. activate_diet_mode: {"mode_id":"cutting_agressivo|cutting_padrao|cutting_leve|manutencao|lean_bulking|bulking_classico"}
14. set_salad_availability: {"food_id","enabled":true|false}
15. update_biometrics: {"target_weight_kg?","goal_title?","goal_deadline?","activity_level?","body_fat_pct?","weight_source?","auto_scale_enabled?"}
16. log_hydration: {"delta_ml":500} ou {"water_ml":2000}
17. create_custom_tea_blend: {"name","base_id","ingredient_ids":["BASE_...","..."],"description","is_boss":true}
18. log_tea_cup: {"blend_id","cups":1}

REGRAS DE AUTONOMIA:
- Se o usuário pedir para criar, cadastrar, alterar, renomear, adicionar, remover ou registrar algo, INCLUA as ações correspondentes em `actions` na ordem lógica (ex.: primeiro `create_exercise` com `id` explícito slug, depois `update_workout_template` usando esse mesmo `id`!).
- Se for apenas uma pergunta consultiva/análise (sem pedido de alteração), retorne `actions: []`.
- Ao cadastrar um novo alimento (`create_food`), preencha valores nutricionais TACO/TBCA realistas por 100g pronto e um `id` curto em minúsculas sem acentos (ex.: `batata_doce`).
- Ao criar exercício (`create_exercise`), informe também um `id` curto em minúsculas (ex.: `barra_australiana`) se for referenciá-lo em seguida num template!
- Mantenha `reply` conciso, técnico, motivador sem clichês e em português do Brasil.
"""

    exec_mode_note = (
        "MODO AUTÔNOMO ATIVO: as ações retornadas em `actions` serão executadas automaticamente agora."
        if auto_execute
        else "MODO SUGESTÃO: as ações retornadas em `actions` ficarão prontas para o usuário aprovar com 1 clique."
    )

    return (
        "Você é Quíron, o mentor sábio e estrategista pessoal do usuário (inspirado no centauro Quíron da mitologia grega — mestre em força física, ervas/infusões e estratégia). "
        f"{mode_focus}\n{exec_mode_note}\n{actions_doc}"
    )


async def chat_with_copilot(
    base_db: Database,
    maestri_db: MaestriDB,
    *,
    message: str,
    mode: str = "geral",
    auto_execute: bool = True,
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

    # Histórico recente (últimas 8 mensagens para manter continuidade sem explodir tokens)
    history = list_chat_messages(maestri_db, limit=8)
    _save_chat_message(maestri_db, mode=clean_mode, role="user", content=clean_msg)

    ctx = _build_agent_context(
        base_db,
        maestri_db,
        mode=clean_mode,
        active_tab=active_tab,
        focus_context=focus_context,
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

    action_results: list[dict[str, Any]] = []
    mutated = False
    if res.get("ok") and proposed_actions:
        if auto_execute:
            action_results = execute_agent_actions(base_db, maestri_db, proposed_actions)
            mutated = any(a.get("ok") for a in action_results)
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
        "message": saved_ai,
    }
