from __future__ import annotations

import json
from typing import Any

from app.biometrics import get_biometrics_summary
from app.database import Database
from app.gemini_service import _execute_ai_feature, get_ai_config
from app.maestri_db import MaestriDB
from app.nutrition import get_nutrition_overview, get_shopping_list, list_diet_modes, list_foods
from app.workouts import get_weekly_cross_dashboard


BIO_NUTRI_SYSTEM_PROMPT = (
    "Você é o Quíron AI — especialista em Biometria, Fisiologia do Metabolismo, Nutrição de Precisão (TACO/TBCA) "
    "e Economia Alimentar no Brasil. Você analisa dados REAIS da balança (média 7d, EMA α=0,2, histórico), "
    "TMB/GET, aderência à dieta, micronutrientes, estoque a granel e treinos. "
    "Seja objetivo, analítico, prático e orientado a custo-benefício e preservação de massa magra. "
    "NUNCA invente IDs de alimentos ou modos de dieta fora das listas enviadas no contexto."
)


def _compact_foods_catalog(maestri_db: MaestriDB) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    foods = list_foods(maestri_db)
    fmap = {f["id"]: f for f in foods}
    compact = [
        {
            "id": f["id"],
            "name": f["name"],
            "store": f["store"],
            "unit": f["unit"],
            "price": f["price"],
            "kcal_100g": f["kcal"],
            "protein_100g": f["protein"],
            "carbs_100g": f["carbs"],
            "fat_100g": f["fat"],
            "fiber_100g": f["fiber"],
        }
        for f in foods
    ]
    return compact, fmap


# ---------- 1. Análise Biométrica & TDEE Adaptativo ----------


BIO_ANALYSIS_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "status_badge": {"type": "STRING"},
        "headline": {"type": "STRING"},
        "trend_diagnosis": {"type": "STRING"},
        "tdee_assessment": {"type": "STRING"},
        "goal_feasibility": {"type": "STRING"},
        "hydration_note": {"type": "STRING"},
        "practical_recommendations": {"type": "ARRAY", "items": {"type": "STRING"}},
        "recommended_actions": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "type": {"type": "STRING"},
                    "label": {"type": "STRING"},
                    "params_json": {"type": "STRING"},
                },
                "required": ["type", "label", "params_json"],
            },
        },
    },
    "required": [
        "status_badge",
        "headline",
        "trend_diagnosis",
        "tdee_assessment",
        "goal_feasibility",
        "hydration_note",
        "practical_recommendations",
        "recommended_actions",
    ],
}


def _parse_recommended_actions(raw_actions: list[dict[str, Any]], valid_modes: set[str], valid_foods: set[str]) -> list[dict[str, Any]]:
    allowed_types = {
        "activate_diet_mode",
        "update_biometrics",
        "add_meal_item",
        "update_meal_item",
        "log_hydration",
    }
    clean: list[dict[str, Any]] = []
    for a in (raw_actions or [])[:4]:
        atype = str(a.get("type") or "").strip()
        if atype not in allowed_types:
            continue
        p_raw = a.get("params")
        if p_raw is None:
            try:
                p_raw = json.loads(a.get("params_json") or "{}")
            except Exception:
                p_raw = {}
        if not isinstance(p_raw, dict):
            continue
        if atype == "activate_diet_mode" and p_raw.get("mode_id") not in valid_modes:
            continue
        if atype == "add_meal_item" and p_raw.get("food_id") not in valid_foods:
            continue
        clean.append(
            {
                "type": atype,
                "label": str(a.get("label") or atype).strip()[:90],
                "params": p_raw,
            }
        )
    return clean


async def analisar_biometria_tendencia(
    base_db: Database,
    maestri_db: MaestriDB,
) -> dict[str, Any]:
    """Analisa curva real da balança (7d/EMA), TDEE adaptativo, prazo da meta e hidratação."""
    bio = get_biometrics_summary(base_db, maestri_db)
    weekly = get_weekly_cross_dashboard(base_db, maestri_db)
    modes = list_diet_modes(maestri_db)
    mode_ids = {m["id"] for m in modes}
    _, food_map = _compact_foods_catalog(maestri_db)
    cfg = get_ai_config(maestri_db)

    m = bio["metrics"]
    w = bio["weight"]
    p = bio["profile"]
    active_mode = m["active_diet_mode"]
    rem_kg = float(m.get("remaining_to_target_kg") or 0.0)
    days_left = m.get("days_to_deadline")
    real_rate = w.get("scale_weekly_delta_kg")
    theo_rate = float(m.get("estimated_weekly_rate_kg") or 0.0)
    needed_rate = round(rem_kg / (days_left / 7.0), 2) if (days_left and days_left > 0) else None

    # Fallback determinístico de alta qualidade
    if real_rate is not None and rem_kg < 0 and real_rate < -1.0:
        status_badge = "Ritmo Agressivo"
        headline = f"Perda acelerada ({real_rate:+.2f} kg/sem) — atenção à preservação de massa magra"
        recs = [
            "Garanta 2,0 g/kg de proteína diários e monitore se a qualidade técnica E nos treinos segue >= 8.",
            "Se sentir queda de força ou fadiga, considere migrar para Cutting Leve / Recomp por 1 semana.",
        ]
        fb_actions = [
            {"type": "activate_diet_mode", "label": "Mudar para Cutting Leve (-15%)", "params": {"mode_id": "cutting_leve"}},
        ]
    elif real_rate is not None and rem_kg < 0 and real_rate > -0.15:
        status_badge = "Possível Platô"
        headline = f"Peso estável ({real_rate:+.2f} kg/sem) frente à meta de {p.get('target_weight_kg')} kg"
        recs = [
            "Compare a média 7d e EMA antes de cortar calorias — retenção hídrica pós-treino mascara perda real.",
            "Verifique adesão da dieta nos últimos 7 dias e mantenha hidratação >= 100% da meta.",
        ]
        fb_actions = [
            {"type": "update_biometrics", "label": "Usar Tendência EMA α=0,2 como peso ativo", "params": {"weight_source": "ema_02"}},
        ]
    else:
        status_badge = "No Alvo"
        headline = f"Peso ativo {m['active_weight_kg']} kg em rota consistente para {p.get('target_weight_kg')} kg"
        recs = [
            f"Mantenha o modo {active_mode['name']} ({int(m['target_kcal'])} kcal/dia) e pese-se preferencialmente no mesmo período (manhã).",
            f"Hidratação alvo: {m['water_target_l']} L/dia (média 7d: {round((m.get('hydration_avg_7d_ml') or 0)/1000, 2)} L).",
        ]
        fb_actions = []

    fallback = {
        "status_badge": status_badge,
        "headline": headline,
        "trend_diagnosis": (
            f"Peso ativo ({w['selected_source_label']}): {m['active_weight_kg']} kg | "
            f"Média 7d: {w['candidates'].get('norm_7d')} kg | EMA: {w['candidates'].get('ema_02')} kg | "
            f"Ritmo real balança: {f'{real_rate:+.2f} kg/sem' if real_rate is not None else 'em formação'}."
        ),
        "tdee_assessment": (
            f"GET teórico (Mifflin-St Jeor): {int(m['get_kcal'])} kcal/dia. "
            + (
                f"TDEE adaptativo estimado pela balança: ~{m['adaptive_tdee_kcal']} kcal/dia."
                if m.get("adaptive_tdee_kcal")
                else "Continue registrando pesagens para calibrar o TDEE adaptativo real."
            )
        ),
        "goal_feasibility": (
            f"Faltam {rem_kg:+.2f} kg para {p.get('target_weight_kg')} kg"
            + (f" em {days_left} dias (necessário ~{needed_rate:+.2f} kg/sem vs teórico {theo_rate:+.2f} kg/sem)." if needed_rate is not None else ".")
            + (f" ETA estimada no ritmo atual do modo: {m['projected_eta_date']}." if m.get("projected_eta_date") else "")
        ),
        "hydration_note": (
            f"Hoje: {m['water_today_ml']} ml de {int(m['water_target_l']*1000)} ml "
            f"(média 7d: {m.get('hydration_avg_7d_ml', 0)} ml/dia)."
        ),
        "practical_recommendations": recs,
        "recommended_actions": fb_actions,
    }

    user_prompt = json.dumps(
        {
            "task": (
                "Analisar profundamente a biometria, tendência da balança (7d vs EMA vs bruto), TDEE teórico vs adaptativo, "
                "viabilidade da meta no prazo e hidratação. Se fizer sentido, proponha até 2 ações executáveis em `recommended_actions` "
                "usando apenas `activate_diet_mode` (com mode_id válido) ou `update_biometrics`."
            ),
            "biometrics_metrics": {
                k: v for k, v in m.items() if k != "hydration_history_7d"
            },
            "weight_summary": {
                "active_weight_kg": w["active_weight_kg"],
                "selected_source": w["selected_source"],
                "candidates": w["candidates"],
                "records_count": w["records_count"],
                "scale_min_kg": w["scale_min_kg"],
                "scale_max_kg": w["scale_max_kg"],
                "scale_weekly_delta_kg": w["scale_weekly_delta_kg"],
                "morning_evening_spread_kg": w.get("morning_evening_spread_kg"),
                "recent_10_weighins": w["history_tail"][-10:],
            },
            "weekly_cross": {
                "workouts_7d": weekly.get("workouts_7d"),
                "diet_adherence_7d_pct": weekly.get("diet_adherence_7d_pct"),
                "streak_weeks": weekly.get("streak_weeks"),
            },
            "valid_diet_modes": [{"id": x["id"], "name": x["name"], "cal_adjust_pct": x["cal_adjust_pct"]} for x in modes],
        },
        ensure_ascii=False,
    )

    res = await _execute_ai_feature(
        maestri_db=maestri_db,
        feature="bio_trend_analysis",
        model=cfg["model_fast"],
        system_prompt=BIO_NUTRI_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        response_schema=BIO_ANALYSIS_SCHEMA,
        use_cache=False,
        fallback_data=fallback,
        temperature=0.35,
    )
    if res["ok"] and isinstance(res.get("data"), dict):
        res["data"]["recommended_actions"] = _parse_recommended_actions(
            res["data"].get("recommended_actions") or [], mode_ids, set(food_map.keys())
        )
    return res


# ---------- 2. Simulador de Estratégia de Meta ----------


GOAL_STRATEGY_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "strategy_name": {"type": "STRING"},
        "verdict": {"type": "STRING"},
        "required_weekly_kg": {"type": "NUMBER"},
        "recommended_mode_id": {"type": "STRING"},
        "phases": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "phase_name": {"type": "STRING"},
                    "duration_weeks": {"type": "INTEGER"},
                    "mode_id": {"type": "STRING"},
                    "focus": {"type": "STRING"},
                },
                "required": ["phase_name", "duration_weeks", "mode_id", "focus"],
            },
        },
        "risk_warnings": {"type": "ARRAY", "items": {"type": "STRING"}},
        "apply_biometrics_patch": {
            "type": "OBJECT",
            "properties": {
                "target_weight_kg": {"type": "NUMBER"},
                "goal_deadline": {"type": "STRING"},
                "goal_title": {"type": "STRING"},
            },
            "required": ["target_weight_kg", "goal_deadline", "goal_title"],
        },
    },
    "required": [
        "strategy_name",
        "verdict",
        "required_weekly_kg",
        "recommended_mode_id",
        "phases",
        "risk_warnings",
        "apply_biometrics_patch",
    ],
}


async def simular_estrategia_meta(
    base_db: Database,
    maestri_db: MaestriDB,
    target_weight_kg: float | None = None,
    goal_deadline: str | None = None,
    priority: str = "definicao_preservando_forca",
) -> dict[str, Any]:
    """Simula estratégia em fases para alcançar peso meta até o prazo escolhido."""
    bio = get_biometrics_summary(base_db, maestri_db)
    modes = list_diet_modes(maestri_db)
    mode_ids = {m["id"] for m in modes}
    cfg = get_ai_config(maestri_db)

    p = bio["profile"]
    m = bio["metrics"]
    tgt_w = float(target_weight_kg if target_weight_kg is not None else p.get("target_weight_kg") or 73.0)
    dl = (goal_deadline or p.get("goal_deadline") or "2027-02-09").strip()
    active_w = float(m["active_weight_kg"])
    diff_kg = round(tgt_w - active_w, 2)

    from datetime import date as _date
    try:
        days_left = max(7, (_date.fromisoformat(dl) - _date.today()).days)
    except Exception:
        days_left = 56
    weeks_left = max(1.0, days_left / 7.0)
    req_wk = round(diff_kg / weeks_left, 2)

    if diff_kg < -0.5:
        rec_mode = "cutting_agressivo" if req_wk <= -0.75 else ("cutting_padrao" if req_wk <= -0.45 else "cutting_leve")
    elif diff_kg > 0.5:
        rec_mode = "bulking_classico" if req_wk >= 0.35 else "lean_bulking"
    else:
        rec_mode = "manutencao"

    fallback = {
        "strategy_name": f"Plano para {tgt_w:.1f} kg até {dl}",
        "verdict": (
            f"De {active_w:.2f} kg para {tgt_w:.2f} kg ({diff_kg:+.2f} kg) em ~{weeks_left:.1f} semanas "
            f"exige média de {req_wk:+.2f} kg/sem. Modo indicado: {rec_mode}."
        ),
        "required_weekly_kg": req_wk,
        "recommended_mode_id": rec_mode,
        "phases": [
            {
                "phase_name": "Fase 1 — Consistência & Proteína Alta",
                "duration_weeks": max(2, int(round(weeks_left * 0.65))),
                "mode_id": rec_mode,
                "focus": "Consolidar déficit/superávit controlado com 2,0 g/kg de proteína e treinos com E >= 8.",
            },
            {
                "phase_name": "Fase 2 — Polimento & Consolidação",
                "duration_weeks": max(1, int(round(weeks_left * 0.35))),
                "mode_id": "cutting_leve" if diff_kg < 0 else "manutencao",
                "focus": "Preservar volume muscular, reduzir estresse metabólico e estabilizar o peso na balança.",
            },
        ],
        "risk_warnings": (
            ["Ritmo acima de 0,9 kg/sem aumenta risco de fadiga e queda de força — monitore P/E nos treinos."]
            if req_wk < -0.9
            else ["Ritmo fisiologicamente sustentável com excelente margem de preservação de massa magra."]
        ),
        "apply_biometrics_patch": {
            "target_weight_kg": round(tgt_w, 2),
            "goal_deadline": dl,
            "goal_title": p.get("goal_title") or f"Meta {tgt_w:.1f} kg",
        },
    }

    user_prompt = json.dumps(
        {
            "task": "Simular estratégia em 2 a 3 fases para atingir o peso meta no prazo, preservando saúde, massa magra e performance.",
            "peso_atual_kg": active_w,
            "peso_meta_kg": tgt_w,
            "prazo": dl,
            "semanas_restantes": round(weeks_left, 1),
            "ritmo_necessario_kg_sem": req_wk,
            "prioridade_usuario": priority,
            "get_kcal": m["get_kcal"],
            "valid_modes": [{"id": x["id"], "name": x["name"], "cal_adjust_pct": x["cal_adjust_pct"]} for x in modes],
        },
        ensure_ascii=False,
    )

    res = await _execute_ai_feature(
        maestri_db=maestri_db,
        feature="bio_goal_strategy",
        model=cfg["model_fast"],
        system_prompt=BIO_NUTRI_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        response_schema=GOAL_STRATEGY_SCHEMA,
        use_cache=False,
        fallback_data=fallback,
        temperature=0.4,
    )
    if res["ok"] and isinstance(res.get("data"), dict):
        d = res["data"]
        if d.get("recommended_mode_id") not in mode_ids:
            d["recommended_mode_id"] = rec_mode
        for ph in d.get("phases") or []:
            if ph.get("mode_id") not in mode_ids:
                ph["mode_id"] = d["recommended_mode_id"]
    return res


# ---------- 3. Auditoria Nutricional do Dia (com Ações 1-Clique) ----------


DAILY_AUDIT_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "day_score": {"type": "NUMBER"},
        "headline": {"type": "STRING"},
        "macro_verdict": {"type": "STRING"},
        "protein_distribution_note": {"type": "STRING"},
        "cost_efficiency_note": {"type": "STRING"},
        "highlights": {"type": "ARRAY", "items": {"type": "STRING"}},
        "gaps_and_risks": {"type": "ARRAY", "items": {"type": "STRING"}},
        "recommended_actions": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "type": {"type": "STRING"},
                    "label": {"type": "STRING"},
                    "params_json": {"type": "STRING"},
                },
                "required": ["type", "label", "params_json"],
            },
        },
    },
    "required": [
        "day_score",
        "headline",
        "macro_verdict",
        "protein_distribution_note",
        "cost_efficiency_note",
        "highlights",
        "gaps_and_risks",
        "recommended_actions",
    ],
}


async def auditar_plano_diario(
    base_db: Database,
    maestri_db: MaestriDB,
    date_str: str | None = None,
) -> dict[str, Any]:
    """Auditoria completa do plano alimentar do dia (macros, proteína/refeição, custo/100g prot, faltas e micros)."""
    ov = get_nutrition_overview(base_db, maestri_db, log_date=date_str)
    modes = list_diet_modes(maestri_db)
    mode_ids = {m["id"] for m in modes}
    compact_foods, food_map = _compact_foods_catalog(maestri_db)
    cfg = get_ai_config(maestri_db)

    t = ov["totals"]
    tg = ov["targets"]
    kcal_gap = round(float(t["kcal"]) - float(tg["kcal"]), 1)
    prot_gap = round(float(t["protein"]) - float(tg["protein"]), 1)
    cost_day = float(t["cost_daily"])
    cost_per_100g_prot = round((cost_day / max(1.0, float(t["protein"]))) * 100.0, 2)

    missing_items = []
    meal_prot_summary = []
    for meal in ov["meals"]:
        meal_prot_summary.append(
            {
                "meal_key": meal["meal_key"],
                "meal_name": meal["meal_name"],
                "completed": meal["completed"],
                "kcal": meal["totals"]["kcal"],
                "protein": meal["totals"]["protein"],
                "cost": meal["totals"]["cost"],
            }
        )
        for it in meal["items"]:
            if not it.get("enabled", True):
                missing_items.append({"meal_key": meal["meal_key"], "food_id": it["food_id"], "food_name": it["food_name"]})

    micros_att = [mc for mc in (ov.get("micros") or ov.get("micronutrients") or []) if mc["status"] == "ATENÇÃO"]

    score = 9.0
    if prot_gap < -15:
        score -= 1.5
    if abs(kcal_gap) > 250:
        score -= 1.0
    if missing_items:
        score -= min(1.5, len(missing_items) * 0.4)
    score = round(max(4.0, min(10.0, score)), 1)

    fb_actions: list[dict[str, Any]] = []
    if prot_gap < -15 and "pts" in food_map:
        fb_actions.append(
            {
                "type": "add_meal_item",
                "label": "Adicionar 40g de PTS Clara (+20g Prot) no Lanche",
                "params": {"meal_key": "lanche", "meal_name": "Lanche / Cuscuz", "food_id": "pts", "base_qty": 40, "qty_unit": "g", "scale_rule": "fixo", "is_extra": True},
            }
        )
    elif prot_gap < -10 and "ovo" in food_map:
        fb_actions.append(
            {
                "type": "add_meal_item",
                "label": "Adicionar +2 Ovos (+13g Prot) no Lanche",
                "params": {"meal_key": "lanche", "meal_name": "Lanche / Cuscuz", "food_id": "ovo", "base_qty": 2, "qty_unit": "un", "scale_rule": "fixo", "is_extra": True},
            }
        )

    fallback = {
        "day_score": score,
        "headline": f"Plano em {ov['active_mode']['name']} avaliado em {score}/10 (R$ {cost_day:.2f}/dia)",
        "macro_verdict": (
            f"Calorias: {t['kcal']:.0f}/{tg['kcal']:.0f} kcal ({kcal_gap:+.0f}) • "
            f"Proteína: {t['protein']:.1f}/{tg['protein']:.1f}g ({prot_gap:+.1f}g) • "
            f"Fibras: {t['fiber']:.1f}/{tg['fiber']:.1f}g."
        ),
        "protein_distribution_note": " | ".join(f"{m['meal_name']}: {m['protein']}g P" for m in meal_prot_summary),
        "cost_efficiency_note": f"Custo diário de R$ {cost_day:.2f} → R$ {cost_per_100g_prot:.2f} a cada 100g de proteína (excelente eficiência).",
        "highlights": [
            f"Adesão do dia: {ov['adherence_pct']:.0f}%.",
            f"Auto-escala {'ativada' if ov['auto_scale_enabled'] else 'manual'} sincronizada ao peso de {ov['weight_kg']} kg.",
        ],
        "gaps_and_risks": (
            ([f"{len(missing_items)} item(ns) marcado(s) como em falta nas refeições."] if missing_items else [])
            + ([f"Micros em ATENÇÃO: {', '.join(x['name'] for x in micros_att[:4])}."] if micros_att else ["Nenhum micronutriente crítico em déficit."])
        ),
        "recommended_actions": fb_actions,
    }

    user_prompt = json.dumps(
        {
            "task": (
                "Auditar o plano alimentar do dia. Avalie macros vs meta, distribuição proteica por refeição, "
                "custo/100g de proteína, itens em falta e micros em ATENÇÃO. Se houver gap relevante, proponha 1 a 2 "
                "ações em `recommended_actions` usando apenas food_id reais de `valid_foods`."
            ),
            "mode": ov["active_mode"],
            "weight_kg": ov["weight_kg"],
            "targets": tg,
            "totals": t,
            "cost_per_100g_protein_brl": cost_per_100g_prot,
            "meals": meal_prot_summary,
            "missing_items": missing_items,
            "micros_attention": [{"name": x["name"], "pct": x["pct"], "deficit": x["deficit"], "unit": x["unit"]} for x in micros_att],
            "valid_foods": compact_foods,
        },
        ensure_ascii=False,
    )

    res = await _execute_ai_feature(
        maestri_db=maestri_db,
        feature="nutrition_daily_audit",
        model=cfg["model_fast"],
        system_prompt=BIO_NUTRI_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        response_schema=DAILY_AUDIT_SCHEMA,
        use_cache=False,
        fallback_data=fallback,
        temperature=0.35,
    )
    if res["ok"] and isinstance(res.get("data"), dict):
        res["data"]["recommended_actions"] = _parse_recommended_actions(
            res["data"].get("recommended_actions") or [], mode_ids, set(food_map.keys())
        )
    return res


# ---------- 4. Montar Refeição / Fechar Macros IA (Aterrado em `foods`) ----------


SMART_MEAL_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "meal_title": {"type": "STRING"},
        "rationale": {"type": "STRING"},
        "prep_instructions": {"type": "STRING"},
        "items": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "food_id": {"type": "STRING"},
                    "qty": {"type": "NUMBER"},
                    "qty_unit": {"type": "STRING"},
                    "role": {"type": "STRING"},
                },
                "required": ["food_id", "qty", "qty_unit", "role"],
            },
        },
    },
    "required": ["meal_title", "rationale", "prep_instructions", "items"],
}


def validate_and_price_smart_meal(
    raw_items: list[dict[str, Any]],
    food_map: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Valida estritamente `food_id` contra o catálogo real e calcula macros e custo reais localmente."""
    grounded: list[dict[str, Any]] = []
    tot_kcal = tot_p = tot_c = tot_g = tot_fib = tot_cost = 0.0

    for it in (raw_items or [])[:6]:
        fid = str(it.get("food_id") or "").strip()
        if fid not in food_map:
            continue
        f = food_map[fid]
        unit = "un" if (str(it.get("qty_unit") or "").lower() == "un" or f["unit"] == "un") else "g"
        qty = float(it.get("qty") or (2.0 if unit == "un" else 100.0))
        qty = round(max(0.5, min(6.0, qty)), 1) if unit == "un" else round(max(5.0, min(500.0, qty)), 0)
        grams = qty * float(f["unit_weight_g"]) if unit == "un" else qty
        factor = grams / 100.0

        kcal = round(float(f["kcal"]) * factor, 1)
        prot = round(float(f["protein"]) * factor, 1)
        carb = round(float(f["carbs"]) * factor, 1)
        fat = round(float(f["fat"]) * factor, 1)
        fib = round(float(f["fiber"]) * factor, 1)
        yf = max(0.1, float(f.get("yield_factor") or 1.0))
        if f["unit"] == "un":
            cost = round((grams / max(1.0, float(f["unit_weight_g"]))) * float(f["price"]), 2)
        else:
            cost = round(((grams / yf) / 1000.0) * float(f["price"]), 2)

        tot_kcal += kcal
        tot_p += prot
        tot_c += carb
        tot_g += fat
        tot_fib += fib
        tot_cost += cost
        grounded.append(
            {
                "food_id": fid,
                "food_name": f["name"],
                "qty": qty,
                "qty_unit": unit,
                "grams": round(grams, 1),
                "role": str(it.get("role") or "base").strip(),
                "kcal": kcal,
                "protein": prot,
                "carbs": carb,
                "fat": fat,
                "fiber": fib,
                "cost": cost,
            }
        )

    return {
        "items": grounded,
        "totals": {
            "kcal": round(tot_kcal, 1),
            "protein": round(tot_p, 1),
            "carbs": round(tot_c, 1),
            "fat": round(tot_g, 1),
            "fiber": round(tot_fib, 1),
            "cost": round(tot_cost, 2),
        },
    }


async def planejar_refeicao_ou_ajuste(
    base_db: Database,
    maestri_db: MaestriDB,
    goal_prompt: str = "",
    meal_key: str = "extra",
    budget_max_brl: float | None = None,
) -> dict[str, Any]:
    """Monta refeição ou complemento sob medida aterrado 100% na base real de alimentos (`foods`)."""
    ov = get_nutrition_overview(base_db, maestri_db)
    compact_foods, food_map = _compact_foods_catalog(maestri_db)
    cfg = get_ai_config(maestri_db)

    t = ov["totals"]
    tg = ov["targets"]
    prot_gap = round(float(tg["protein"]) - float(t["protein"]), 1)
    kcal_gap = round(float(tg["kcal"]) - float(t["kcal"]), 1)
    req = (goal_prompt or "").strip() or (
        f"Fechar saldo do dia (~{max(150, int(kcal_gap))} kcal e ~{max(20, int(prot_gap))}g proteína) gastando pouco"
        if prot_gap > 10
        else "Refeição proteica prática, econômica e saborosa com alimentos da minha base"
    )

    fb_items_raw = []
    if "frango" in food_map and "banana" in food_map:
        fb_items_raw = [
            {"food_id": "frango", "qty": 100, "qty_unit": "g", "role": "proteina"},
            {"food_id": "banana", "qty": 100, "qty_unit": "g", "role": "carbo_energia"},
            {"food_id": "aveia", "qty": 20, "qty_unit": "g", "role": "fibras"},
        ]
    elif "ovo" in food_map and "flocao" in food_map:
        fb_items_raw = [
            {"food_id": "ovo", "qty": 2, "qty_unit": "un", "role": "proteina"},
            {"food_id": "flocao", "qty": 50, "qty_unit": "g", "role": "carbo"},
        ]
    fb_priced = validate_and_price_smart_meal(fb_items_raw, food_map)
    fallback = {
        "meal_title": "Combo Proteico Econômico",
        "target_meal_key": meal_key or "extra",
        "rationale": "Combinação balanceada usando exclusivamente itens reais do seu banco TACO/TBCA com baixo custo.",
        "prep_instructions": "Prepare de forma rápida, ajuste o sal e finalize com limão se incluir ferro vegetal.",
        "items": fb_priced["items"],
        "totals": fb_priced["totals"],
    }

    user_prompt = json.dumps(
        {
            "task": (
                "Montar 1 refeição ou complemento prático usando EXCLUSIVAMENTE `food_id` existentes em `valid_foods`. "
                "Respeite a unidade do alimento (`un` para ovo/limão, `g` para os demais) e o orçamento máximo se informado."
            ),
            "pedido": req,
            "meal_key_destino": meal_key,
            "orcamento_max_brl": budget_max_brl,
            "saldo_restante_hoje": {
                "kcal": kcal_gap,
                "protein_g": prot_gap,
                "carbs_g": round(float(tg["carbs"]) - float(t["carbs"]), 1),
                "fat_g": round(float(tg["fat"]) - float(t["fat"]), 1),
            },
            "valid_foods": compact_foods,
        },
        ensure_ascii=False,
    )

    res = await _execute_ai_feature(
        maestri_db=maestri_db,
        feature="nutrition_smart_meal",
        model=cfg["model_fast"],
        system_prompt=BIO_NUTRI_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        response_schema=SMART_MEAL_SCHEMA,
        use_cache=False,
        fallback_data=fallback,
        temperature=0.5,
    )
    if res["ok"] and isinstance(res.get("data"), dict):
        d = res["data"]
        priced = validate_and_price_smart_meal(d.get("items") or [], food_map)
        if not priced["items"]:
            priced = fb_priced
        d["items"] = priced["items"]
        d["totals"] = priced["totals"]
        d["target_meal_key"] = meal_key or "extra"
    return res


# ---------- 5. Otimizador de Lista de Compras & Meal Prep ----------


SHOPPING_OPT_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "headline": {"type": "STRING"},
        "estimated_savings_brl": {"type": "NUMBER"},
        "top_cost_drivers": {"type": "ARRAY", "items": {"type": "STRING"}},
        "saving_tips": {"type": "ARRAY", "items": {"type": "STRING"}},
        "bulk_stock_alerts": {"type": "ARRAY", "items": {"type": "STRING"}},
        "meal_prep_plan": {"type": "ARRAY", "items": {"type": "STRING"}},
    },
    "required": [
        "headline",
        "estimated_savings_brl",
        "top_cost_drivers",
        "saving_tips",
        "bulk_stock_alerts",
        "meal_prep_plan",
    ],
}


async def otimizar_lista_compras(
    base_db: Database,
    maestri_db: MaestriDB,
    days: int = 7,
    budget_brl: float | None = None,
) -> dict[str, Any]:
    """Analisa a lista de compras (Mercado + Granel), custo total e estoque para gerar plano de economia e Meal Prep."""
    shop = get_shopping_list(base_db, maestri_db, days=days)
    cfg = get_ai_config(maestri_db)

    all_items = list(shop.get("market_items") or []) + list(shop.get("bulk_items") or [])
    by_cost = sorted(all_items, key=lambda x: -float(x.get("estimated_cost") or 0.0))
    total_cost = float(shop.get("grand_total_cost") or 0.0)
    top_drivers = [
        f"{it['name']}: R$ {float(it.get('estimated_cost') or 0.0):.2f} ({it.get('suggested_qty', it.get('suggested_g', ''))} {it.get('unit', 'g')})"
        for it in by_cost[:3]
    ]
    low_bulk = [
        f"{it['name']}: estoque atual dura ~{it['days_remaining']} dias (repor na loja a granel)."
        for it in (shop.get("bulk_items") or [])
        if it.get("days_remaining") is not None and float(it["days_remaining"]) < days
    ]

    fallback = {
        "headline": f"Lista de {days} dias: R$ {total_cost:.2f} (R$ {total_cost / max(1, days):.2f}/dia)",
        "estimated_savings_brl": round(total_cost * 0.12, 2),
        "top_cost_drivers": top_drivers or ["Sem itens ativos no período."],
        "saving_tips": [
            "Alternar 2–3 refeições semanais de frango por PTS Clara reduz o custo proteico mantendo ~50g de proteína/100g.",
            "Comprar vegetais da salada em feira/hortifruti e germinar broto de lentilha em casa dobra o rendimento (yield 2,0x).",
        ],
        "bulk_stock_alerts": low_bulk or ["Estoque da loja a granel cobre o período selecionado."],
        "meal_prep_plan": [
            "Domingo: cozinhar feijão e arroz em lote + assar/grelhar frango para 4 dias.",
            "Preparar lote de Salada Mix (~1,25 kg) e deixar metade do broto de lentilha reservado para o dia 5.",
            "Misturar linhaça marrom + gergelim em pote vedado na geladeira (20g/dia no café).",
        ],
    }

    user_prompt = json.dumps(
        {
            "task": (
                "Analisar a lista de compras real (Mercado/Feira + Loja a Granel), apontar os 3 maiores vilões de custo, "
                "propor estratégias concretas de economia sem perder proteína/micronutrientes, alertar sobre estoques baixos "
                "e montar um roteiro prático de Meal Prep em 3 passos."
            ),
            "dias": days,
            "orcamento_alvo_brl": budget_brl,
            "custo_total_brl": total_cost,
            "custo_mercado_brl": shop.get("market_total_cost"),
            "custo_granel_brl": shop.get("bulk_total_cost"),
            "itens_mercado": [
                {"name": x["name"], "qty": f"{x.get('suggested_qty')} {x.get('unit')}", "cost": x.get("estimated_cost")}
                for x in (shop.get("market_items") or [])
            ],
            "itens_granel": [
                {"name": x["name"], "qty": f"{x.get('suggested_g')} g", "cost": x.get("estimated_cost"), "stock_days": x.get("days_remaining")}
                for x in (shop.get("bulk_items") or [])
            ],
        },
        ensure_ascii=False,
    )

    return await _execute_ai_feature(
        maestri_db=maestri_db,
        feature="nutrition_optimize_shopping",
        model=cfg["model_fast"],
        system_prompt=BIO_NUTRI_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        response_schema=SHOPPING_OPT_SCHEMA,
        use_cache=False,
        fallback_data=fallback,
        temperature=0.4,
    )
