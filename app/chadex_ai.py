from __future__ import annotations

from datetime import datetime, timezone
import json
from typing import Any

from app.chadex import (
    CAFFEINE_BY_RANK,
    CAFFEINE_ORDER,
    PREP_METHOD_LABELS,
    VALID_PREP_METHODS,
    _load_custom_blends,
    build_prep_specifications,
    check_blend_in_album,
    compute_canonical_signature,
    find_duplicate_by_signature,
    get_blend_by_id,
    get_chadex_overview,
    get_diet_tea_guard,
    get_tea_jars_map,
    list_tasting_logs,
    list_tea_jars,
    recommend_prep_method,
    save_generated_quests,
    spin_roulette,
)
from app.database import Database
from app.gemini_service import _execute_ai_feature, build_maestri_context, get_ai_config
from app.maestri_db import MaestriDB


ALCHEMIST_SYSTEM_PROMPT = (
    "Você é o Alquimista de Chás e Sommelier do Quíron AI. Você conhece exatamente os potinhos "
    "disponíveis no estoque do usuário, TODOS os blends já existentes no álbum e seu histórico de notas. "
    "REGRA DE DEDUPLICAÇÃO DO ÁLBUM: Antes de criar ou sugerir um chá novo, verifique `album_existente` "
    "(os 1.040 blends estruturados de 1 base + 0..1 fruta + 0..1 flor + 0..1 especiaria e as 79 tisanas "
    "estruturadas de 0..1 fruta + 0..1 lavanda + 0..1 especiaria JÁ estão no álbum, além dos Boss/Custom listados). "
    "Para criar uma alquimia verdadeiramente INÉDITA, combine múltiplos itens (ex.: 2+ especiarias, 2+ frutas ou "
    "4 a 6 ingredientes harmônicos) cuja assinatura ordenada NÃO esteja em `album_existente`. "
    "Você NÃO é obrigado a usar uma folha/erva base (como chá verde, preto, mate, capim-limão, "
    "hortelã, camomila ou hibisco). Sinta-se totalmente livre — e incentivado sempre que fizer sentido "
    "para o pedido ou horário — para criar infusões e tisanas SEM BASE, combinando frutas desidratadas, "
    "especiarias, cacau, coco e flores. "
    "Quando criar um blend sem base contendo especiarias duras, cascas ou nibs de cacau, aumente "
    "proporcionalmente a gramagem total (2,5 g a 4,5 g para 250 ml) e especifique corretamente "
    "`decoccao_leve` ou `infusao_dupla` (ferver itens duros primeiro, desligar o fogo e abafar flores/morango) "
    "para garantir corpo e aroma intensos sem ficar aguado. "
    "SEMPRE entregue dicas práticas e especificações claras de preparo em `prep_tips` (temperatura exata, "
    "esmagar cardamomo, ordem de entrada na água, tampar, ponto de coar e harmonização com dieta/horário). "
    "NUNCA invente ingredientes fora da lista de estoque enviada (`estoque_disponivel`)."
)


def _build_chadex_ai_payload(base_db: Database, maestri_db: MaestriDB) -> dict[str, Any]:
    """Payload compacto padrão enviado ao Gemini para todos os 6 fluxos do CháDex 2.0."""
    ctx = build_maestri_context(base_db, maestri_db, include_chadex=False)
    ov = get_chadex_overview(maestri_db)
    jars = list_tea_jars(maestri_db)
    guard = ov["diet_guard"]
    analytics = ov["analytics"]

    estoque_disponivel = [
        {
            "id": j["id"],
            "nome": j["name"],
            "grupo": j["group_type"],
            "pode_ser_base": j["can_act_as_base"],
            "estoque_g": j["remaining_g"],
            "estoque_pct": j["stock_pct"],
            "cafeina": j["caffeine"],
            "decoccao": j["decoction_mode"],
            "temp_c": j["temp_c"],
            "preco_kg": j["price_per_kg"],
            "dose_com_base_g": j["dose_g"],
            "dose_sem_base_g": j["dose_base_free_g"],
            "tags": j["flavor_tags"],
        }
        for j in jars
        if j["remaining_g"] > 0.1
    ]

    custom_and_boss = _load_custom_blends(maestri_db)
    tested_sigs = [
        b["canonical_signature"]
        for b in (ov["hall_of_fame"] + ov["blacklist"])
        if b.get("canonical_signature")
    ]
    existing_custom_sigs = [
        {"id": c["id"], "name": c["name"], "signature": c["canonical_signature"], "has_base": c["has_base"]}
        for c in custom_and_boss[:40]
    ]

    return {
        "hora_atual": datetime.now(timezone.utc).astimezone().strftime("%H:%M"),
        "corte_cafeina_ativo": guard["caffeine_cutoff_active"],
        "corte_cafeina_hora": guard["caffeine_cutoff_hour"],
        "guardiao_ferro_ativo": guard["tannin_guard_active"],
        "minutos_desde_refeicao_principal": guard["minutes_since_main_meal"],
        "contexto_dieta": {
            "modo": (ctx.get("nutrition", {}).get("active_mode") or {}).get("id") or "cutting_padrao",
            "modo_nome": (ctx.get("nutrition", {}).get("active_mode") or {}).get("name") or "Cutting Padrão",
            "refeicoes_hoje_concluidas": guard["all_meals_done_today"],
        },
        "estoque_disponivel": estoque_disponivel,
        "perfil_paladar": {
            "nivel": ov["profile"]["level"],
            "patente": ov["profile"]["title"],
            "desbloqueados": ov["profile"]["unlocked_count"],
            "sem_base_desbloqueados": ov["profile"]["base_free_unlocked"],
            "top_ingredientes": [
                {"id": x["id"], "nome": x["short_name"], "media": x["avg_rating"], "blends": x["blends_unlocked"]}
                for x in analytics["top_ingredients"][:5]
            ],
            "evitar_ou_moderar": [
                {"id": x["id"], "nome": x["short_name"], "media": x["avg_rating"]}
                for x in analytics["critical_ingredients"][:3]
                if (x["avg_rating"] or 10) < 7.0
            ],
            "top_blends": [
                {"id": b["id"], "nome": b["name"], "nota": b["rating"], "has_base": b["has_base"]}
                for b in ov["hall_of_fame"][:5]
            ],
            "tags_frequentes": analytics["top_quick_tags"][:5],
            "assinaturas_ja_testadas": tested_sigs[:25],
        },
        "album_existente": {
            "regra_catalogo_fixo": (
                "1.040 blends (1 Base + 0..1 Fruta + 0..1 Flor + 0..1 Especiaria) e 79 tisanas sem base "
                "(0..1 Fruta + 0..1 Lavanda + 0..1 Especiaria) JÁ existem no álbum oficial. "
                "Para criar receita inédita, use combinações com 2+ especiarias, 2+ frutas ou 4–6 ingredientes fora da lista abaixo."
            ),
            "boss_e_custom_salvos": existing_custom_sigs,
        },
        "estoque_baixo": [
            {"id": j["id"], "nome": j["name"], "restante_g": j["remaining_g"], "preco_kg": j["price_per_kg"]}
            for j in analytics["low_stock_jars"]
        ],
    }


def validate_and_ground_tea_recipe(
    raw_recipe: dict[str, Any],
    jars_map: dict[str, dict[str, Any]],
    *,
    force_zero_caffeine: bool = False,
    modo_base: str = "livre",
    maestri_db: MaestriDB | None = None,
) -> dict[str, Any]:
    """
    Validação estrita & grounding de receita retornada pela IA:
    - Todo `ingredient_id` deve existir em `jars_map` com `remaining_g > 0`.
    - Respeita `force_zero_caffeine` (bloqueia cafeína != Zero).
    - Respeita `modo_base` (`sem_base_obrigatorio` remove folhas base).
    - Gramas > 0 e soma coerente (1.0 g a 6.0 g por 250 ml).
    - Recalcula localmente `canonical_signature`, `caffeine_level`, `cost_per_cup_brl`, `prep_method`.
    """
    eligible = {
        jid: j for jid, j in jars_map.items()
        if j["remaining_g"] > 0.1
        and (not force_zero_caffeine or j["caffeine"] == "Zero")
        and (modo_base != "sem_base_obrigatorio" or not j["can_act_as_base"])
    }

    raw_ings = raw_recipe.get("ingredients") or []
    cleaned: list[dict[str, Any]] = []
    seen: set[str] = set()

    for it in raw_ings:
        if not isinstance(it, dict):
            continue
        jid = str(it.get("ingredient_id") or it.get("id") or "").strip().upper()
        if not jid or jid in seen or jid not in eligible:
            continue
        seen.add(jid)
        jar = eligible[jid]
        raw_g = it.get("grams")
        try:
            g = float(raw_g)
        except (TypeError, ValueError):
            g = float(jar.get("dose_base_free_g") or jar["dose_g"] or 0.5)
        if g <= 0:
            g = float(jar.get("dose_base_free_g") or jar["dose_g"] or 0.5)
        g = round(max(0.1, min(3.5, g)), 2)
        # Garante que não pede mais do que existe em estoque
        g = round(min(g, max(0.1, float(jar["remaining_g"]))), 2)
        cleaned.append(
            {
                "ingredient_id": jid,
                "name": jar["name"],
                "short_name": jar["short_name"],
                "grams": g,
                "role": str(it.get("role") or jar["group_type"].lower()).strip()[:40],
                "prep_step": str(it.get("prep_step") or ("ferver" if jar["decoction_mode"] == "sim" else "abafar")).strip().lower(),
            }
        )
        if len(cleaned) >= 6:
            break

    # Se sobrou menos de 2 ingredientes válidos, completa de forma segura com itens elegíveis
    if len(cleaned) < 2:
        pref_order = ["FRUT_LARANJA", "FRUT_COCO", "ESP_CANELA", "ESP_GENGIBRE", "ESP_ERVADOCE", "ESP_CARDAMOMO", "FRUT_MORANGO"]
        if modo_base == "com_base":
            pref_order = ["FLOR_CAMOMILA", "BASE_CAPIM", "BASE_HORTELA", "FLOR_HIBISCO"] + pref_order
        for cand_id in pref_order + list(eligible.keys()):
            if cand_id in eligible and cand_id not in seen:
                jar = eligible[cand_id]
                g = float(jar.get("dose_base_free_g") or jar["dose_g"] or 0.8)
                g = round(min(max(0.15, g), max(0.1, float(jar["remaining_g"]))), 2)
                cleaned.append(
                    {
                        "ingredient_id": cand_id,
                        "name": jar["name"],
                        "short_name": jar["short_name"],
                        "grams": g,
                        "role": jar["group_type"].lower(),
                        "prep_step": "ferver" if jar["decoction_mode"] == "sim" else "abafar",
                    }
                )
                seen.add(cand_id)
            if len(cleaned) >= 3:
                break

    # Normaliza soma total de gramas para ficar entre 1.0g e 6.0g (250ml)
    total_g = sum(x["grams"] for x in cleaned)
    if total_g > 6.0 and total_g > 0:
        factor = 5.5 / total_g
        for x in cleaned:
            x["grams"] = round(max(0.1, x["grams"] * factor), 2)
    elif total_g < 1.0 and total_g > 0:
        factor = 2.0 / total_g
        for x in cleaned:
            x["grams"] = round(min(2.5, x["grams"] * factor), 2)

    ing_ids = [x["ingredient_id"] for x in cleaned]
    has_base_items = [jid for jid in ing_ids if jars_map[jid]["can_act_as_base"]]
    if modo_base == "sem_base_obrigatorio":
        has_base = False
        base_id = None
    elif modo_base == "com_base":
        has_base = bool(has_base_items)
        base_id = has_base_items[0] if has_base_items else None
    else:
        has_base = bool(raw_recipe.get("has_base")) and bool(has_base_items)
        base_id = has_base_items[0] if has_base else None

    rec_prep = recommend_prep_method(ing_ids, has_base=has_base, jars_map=jars_map)
    prep_method = str(raw_recipe.get("prep_method") or rec_prep["prep_method"]).strip().lower()
    if prep_method not in VALID_PREP_METHODS:
        prep_method = rec_prep["prep_method"]

    # Se for sem base com itens de decocção obrigatória, garante decocção ou infusão dupla
    if not has_base and any(jars_map[jid]["decoction_mode"] == "sim" for jid in ing_ids) and prep_method == "infusao":
        prep_method = rec_prep["prep_method"]

    water_ml = max(150, min(600, int(raw_recipe.get("water_ml") or 250)))
    temp_c = max(65, min(100, int(raw_recipe.get("temp_c") or rec_prep["temp_c"])))
    decoction_sec = int(raw_recipe.get("decoction_sec") if raw_recipe.get("decoction_sec") is not None else rec_prep["decoction_sec"])
    if prep_method in ("decoccao_leve", "infusao_dupla") and decoction_sec < 120:
        decoction_sec = max(180, rec_prep["decoction_sec"])
    elif prep_method in ("infusao", "cold_brew"):
        decoction_sec = 0
    steep_sec = max(120, min(36000, int(raw_recipe.get("steep_sec") or rec_prep["steep_sec"])))

    max_caf_rank = max((CAFFEINE_ORDER.get(jars_map[jid]["caffeine"], 0) for jid in ing_ids), default=0)
    caffeine_level = CAFFEINE_BY_RANK.get(max_caf_rank, "Zero")
    cost_brl = round(
        sum((x["grams"] / 1000.0) * float(jars_map[x["ingredient_id"]]["price_per_kg"]) for x in cleaned),
        4,
    )
    total_grams = round(sum(x["grams"] for x in cleaned), 2)
    sig = compute_canonical_signature(ing_ids)
    album_check = check_blend_in_album(maestri_db, ing_ids, name=raw_recipe.get("name")) if maestri_db else {"exists": False, "existing_blend": None}
    duplicate = album_check.get("existing_blend")
    raw_tips = str(raw_recipe.get("prep_tips") or "").strip()
    prep_guide = build_prep_specifications(
        ingredients=cleaned,
        prep_method=prep_method,
        water_ml=water_ml,
        temp_c=temp_c,
        decoction_sec=decoction_sec,
        steep_sec=steep_sec,
        custom_tips=raw_tips,
    )

    return {
        "name": str(raw_recipe.get("name") or "Alquimia Quíron Sem Base").strip()[:120],
        "tagline": str(raw_recipe.get("tagline") or "Criação alquímica sob medida para seu estoque e paladar.").strip()[:260],
        "has_base": has_base,
        "base_id": base_id,
        "architecture": "alquimia_ia",
        "canonical_signature": sig,
        "ingredients": cleaned,
        "ingredient_ids": ing_ids,
        "total_grams": total_grams,
        "prep_method": prep_method,
        "prep_method_label": PREP_METHOD_LABELS.get(prep_method, prep_method),
        "water_ml": water_ml,
        "temp_c": temp_c,
        "decoction_sec": decoction_sec,
        "steep_sec": steep_sec,
        "prep_tips": raw_tips or (prep_guide["tips"][0] if prep_guide["tips"] else ""),
        "prep_guide": prep_guide,
        "caffeine_level": caffeine_level,
        "cost_per_cup_brl": cost_brl,
        "served_suggestion": str(raw_recipe.get("served_suggestion") or "Quente").strip(),
        "why_it_works": str(raw_recipe.get("why_it_works") or "Combinação equilibrada de notas aromáticas e corpo extraído sob medida.").strip(),
        "diet_synergy": str(raw_recipe.get("diet_synergy") or "Zero calorias e excelente apoio de saciedade na dieta.").strip(),
        "estimated_rarity": str(raw_recipe.get("estimated_rarity") or "Alquimia").strip(),
        "xp_rarity": 90,
        "already_in_album": bool(album_check.get("exists")),
        "duplicate_existing": duplicate,
    }


# ---------- Fluxo 1: criar_blend_alquimico ----------


ALCHEMY_RECIPE_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "name": {"type": "STRING"},
        "tagline": {"type": "STRING"},
        "has_base": {"type": "BOOLEAN"},
        "ingredients": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "ingredient_id": {"type": "STRING"},
                    "grams": {"type": "NUMBER"},
                    "role": {"type": "STRING"},
                    "prep_step": {"type": "STRING"},
                },
                "required": ["ingredient_id", "grams", "role", "prep_step"],
            },
        },
        "prep_method": {"type": "STRING"},
        "water_ml": {"type": "INTEGER"},
        "temp_c": {"type": "INTEGER"},
        "decoction_sec": {"type": "INTEGER"},
        "steep_sec": {"type": "INTEGER"},
        "served_suggestion": {"type": "STRING"},
        "why_it_works": {"type": "STRING"},
        "diet_synergy": {"type": "STRING"},
        "prep_tips": {"type": "STRING"},
        "estimated_rarity": {"type": "STRING"},
    },
    "required": [
        "name", "tagline", "has_base", "ingredients", "prep_method",
        "water_ml", "temp_c", "decoction_sec", "steep_sec",
        "served_suggestion", "why_it_works", "diet_synergy", "prep_tips", "estimated_rarity",
    ],
}


async def criar_blend_alquimico(
    base_db: Database,
    maestri_db: MaestriDB,
    request_text: str = "",
    modo_base: str = "livre",
    zero_caffeine: bool | None = None,
) -> dict[str, Any]:
    """Fluxo 1: Cria receita alquímica (livre, sem_base_obrigatorio ou com_base) com grounding estrito."""
    payload = _build_chadex_ai_payload(base_db, maestri_db)
    cfg = get_ai_config(maestri_db)
    jars_map = get_tea_jars_map(maestri_db)

    modo = (modo_base or "livre").strip().lower()
    if modo not in ("livre", "sem_base_obrigatorio", "com_base"):
        modo = "livre"
    enforce_zero = bool(zero_caffeine) if zero_caffeine is not None else bool(payload["corte_cafeina_ativo"])
    req = (request_text or "").strip() or (
        "Tisana sobremesa sem base, quente e reconfortante para cortar fome noturna no cutting"
        if enforce_zero
        else "Blend aromático criativo e equilibrado com alta complexidade usando meu estoque atual"
    )

    # Fallback local inteligente (respeita modo_base e corte de cafeína)
    q_low = req.lower()
    if modo == "com_base":
        fb_raw = {
            "name": "Infusão Equilibrada do Granel",
            "tagline": "Base aromática harmonizada com frutas e especiarias do estoque.",
            "has_base": True,
            "ingredients": [
                {"ingredient_id": "BASE_CAPIM" if enforce_zero else "BASE_MATE", "grams": 1.5, "role": "base", "prep_step": "abafar"},
                {"ingredient_id": "FRUT_LARANJA", "grams": 0.7, "role": "citrico", "prep_step": "abafar"},
                {"ingredient_id": "ESP_CANELA", "grams": 0.3, "role": "dulcor", "prep_step": "abafar"},
            ],
            "prep_method": "infusao",
            "water_ml": 250,
            "temp_c": 95,
            "decoction_sec": 0,
            "steep_sec": 300,
            "served_suggestion": "Quente",
            "why_it_works": "Combinação clássica com dulçor natural sem açúcar.",
            "diet_synergy": "Zero calorias e ótimo suporte de hidratação.",
            "estimated_rarity": "Alquimia",
        }
    elif any(k in q_low for k in ("doce", "sobremesa", "fome", "chocolate", "cacau", "noturn")):
        fb_raw = {
            "name": "Néctar de Coco, Canela & Cardamomo" if enforce_zero else "Trufa Quente de Cacau & Coco",
            "tagline": "Tisana sem base em decocção leve com dulçor natural anti-fome.",
            "has_base": False,
            "ingredients": (
                [
                    {"ingredient_id": "FRUT_COCO", "grams": 1.5, "role": "cremosidade", "prep_step": "ferver"},
                    {"ingredient_id": "ESP_CANELA", "grams": 0.8, "role": "dulcor_quente", "prep_step": "ferver"},
                    {"ingredient_id": "ESP_CARDAMOMO", "grams": 0.3, "role": "aroma", "prep_step": "ferver"},
                    {"ingredient_id": "ESP_ERVADOCE", "grams": 0.8, "role": "final_doce", "prep_step": "abafar"},
                ]
                if enforce_zero
                else [
                    {"ingredient_id": "ESP_CACAU", "grams": 1.5, "role": "chocolate", "prep_step": "ferver"},
                    {"ingredient_id": "FRUT_COCO", "grams": 1.5, "role": "cremosidade", "prep_step": "ferver"},
                    {"ingredient_id": "ESP_CANELA", "grams": 0.6, "role": "dulcor_quente", "prep_step": "ferver"},
                ]
            ),
            "prep_method": "decoccao_leve",
            "water_ml": 250,
            "temp_c": 100,
            "decoction_sec": 240,
            "steep_sec": 180,
            "served_suggestion": "Quente",
            "why_it_works": "A decocção de 4 min extrai corpo do coco e dulçor natural da canela e erva-doce sem amargar.",
            "diet_synergy": "Excelente aliado anti-fome noturno no cutting com zero calorias.",
            "estimated_rarity": "Alquimia",
        }
    else:
        fb_raw = {
            "name": "Elixir Cítrico de Laranja, Gengibre & Anis",
            "tagline": "Tisana vibrante sem base com decocção leve de especiarias e cítricos.",
            "has_base": False,
            "ingredients": [
                {"ingredient_id": "FRUT_LARANJA", "grams": 1.5, "role": "corpo_citrico", "prep_step": "ferver"},
                {"ingredient_id": "ESP_GENGIBRE", "grams": 0.8, "role": "picancia", "prep_step": "ferver"},
                {"ingredient_id": "ESP_ANIS", "grams": 0.3, "role": "dulcor_alcacuz", "prep_step": "ferver"},
                {"ingredient_id": "FRUT_LIMAO", "grams": 0.8, "role": "frescor", "prep_step": "abafar"},
            ],
            "prep_method": "infusao_dupla",
            "water_ml": 250,
            "temp_c": 95,
            "decoction_sec": 240,
            "steep_sec": 180,
            "served_suggestion": "Quente ou Gelado",
            "why_it_works": "Decocção inicial libera óleos essenciais de laranja e gengibre; limão no abafamento evita amargor.",
            "diet_synergy": "Zero cafeína e zero taninos — ideal inclusive logo após as refeições.",
            "estimated_rarity": "Alquimia",
        }

    fallback_grounded = validate_and_ground_tea_recipe(
        fb_raw, jars_map, force_zero_caffeine=enforce_zero, modo_base=modo, maestri_db=maestri_db
    )

    modo_instr = {
        "livre": "Você tem liberdade total: decida se usa base ou cria uma tisana 100% SEM BASE (incentivado quando combina melhor com o pedido ou horário).",
        "sem_base_obrigatorio": "OBRIGATÓRIO: crie uma tisana 100% SEM BASE (`has_base: false`). NÃO use nenhum ingrediente com `pode_ser_base: true`. Ajuste gramas entre 2,5g e 4,5g total e use `decoccao_leve` ou `infusao_dupla` se houver especiarias/cascas/cacau/coco.",
        "com_base": "Use exatamente 1 ingrediente com `pode_ser_base: true` como base principal (`has_base: true`) mais 1 a 4 complementos.",
    }[modo]

    user_prompt = json.dumps(
        {
            "task": "Criar 1 receita alquímica inédita de chá/tisana com gramas exatas por ingrediente.",
            "pedido_usuario": req,
            "modo_base": modo,
            "instrucao_modo": modo_instr,
            "zero_cafeina_obrigatorio": enforce_zero,
            "contexto": payload,
        },
        ensure_ascii=False,
    )

    res = await _execute_ai_feature(
        maestri_db=maestri_db,
        feature="chadex_create_alchemy",
        model=cfg["model_fast"],
        system_prompt=ALCHEMIST_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        response_schema=ALCHEMY_RECIPE_SCHEMA,
        use_cache=False,
        fallback_data=fallback_grounded,
        temperature=0.65,
    )

    if res["ok"] and isinstance(res.get("data"), dict):
        res["data"] = validate_and_ground_tea_recipe(
            res["data"], jars_map, force_zero_caffeine=enforce_zero, modo_base=modo, maestri_db=maestri_db
        )
    return res


# ---------- Fluxo 2: diagnosticar_e_melhorar_blend (v1 -> v2) ----------


REFINE_BLEND_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "diagnosis": {"type": "STRING"},
        "changes_summary": {"type": "ARRAY", "items": {"type": "STRING"}},
        "v2_recipe": ALCHEMY_RECIPE_SCHEMA,
    },
    "required": ["diagnosis", "changes_summary", "v2_recipe"],
}


async def diagnosticar_e_melhorar_blend(
    base_db: Database,
    maestri_db: MaestriDB,
    blend_id: str,
    feedback: str = "",
    quick_tags: list[str] | None = None,
) -> dict[str, Any]:
    """Fluxo 2: Diagnostica problemas da v1 e gera Versão 2 (v2) otimizada para buscar +40 XP."""
    blend = get_blend_by_id(maestri_db, blend_id)
    jars_map = get_tea_jars_map(maestri_db)
    payload = _build_chadex_ai_payload(base_db, maestri_db)
    cfg = get_ai_config(maestri_db)

    tags = quick_tags if quick_tags is not None else (blend.get("quick_tags") or [])
    tags_low = {t.lower() for t in tags}
    fb_text = (feedback or blend.get("notes") or "").strip()

    # Fallback determinístico técnico baseado nas tags rápidas
    v2_ings = []
    changes: list[str] = []
    prep_method = blend["prep_method"]
    temp_c = int(blend["temp_c"])
    dec_sec = int(blend["decoction_sec"])
    steep_sec = int(blend["steep_sec"])

    for ing in blend["ingredients"]:
        g = float(ing["dose_g"])
        jid = ing["id"]
        if any("aguado" in t or "fraco" in t for t in tags_low):
            g = round(min(2.5, g * 1.35), 2)
        elif any("forte" in t for t in tags_low):
            g = round(max(0.15, g * 0.78), 2)
        if any("especiaria" in t for t in tags_low) and jid.startswith("ESP_"):
            g = round(max(0.15, g * 0.70), 2)
        if any("floral" in t for t in tags_low) and jid.startswith("FLOR_"):
            g = round(max(0.1, g * 0.60), 2)
        v2_ings.append(
            {
                "ingredient_id": jid,
                "grams": g,
                "role": ing.get("role") or ing["group_type"].lower(),
                "prep_step": ing.get("prep_step") or "abafar",
            }
        )

    if any("aguado" in t or "fraco" in t for t in tags_low):
        if not blend["has_base"] and prep_method == "infusao":
            prep_method = "decoccao_leve"
            dec_sec = 240
            changes.append("Migrado de infusão simples para decocção leve de 4 min para aumentar corpo.")
        changes.append("Gramagem elevada em ~35% para extração mais intensa.")
    if any("amargou" in t for t in tags_low):
        temp_c = max(78, temp_c - 8)
        steep_sec = max(150, steep_sec - 60)
        changes.append(f"Temperatura reduzida para {temp_c}°C e tempo de abafamento encurtado para evitar taninos/amargor.")
    if any("especiaria" in t for t in tags_low):
        changes.append("Especiarias reduzidas em 30% para equilibrar o conjunto.")
    if any("floral" in t for t in tags_low):
        changes.append("Dose floral suavizada em 40% (especialmente lavanda/camomila).")
    if not changes:
        steep_sec = min(420, steep_sec + 60)
        changes.append("Ajuste fino de proporção e tempo de extração para elevar nota acima de 8,5.")

    next_ver = int(blend.get("version") or 1) + 1
    base_name = blend["name"].split(" (v")[0]
    fb_v2_raw = {
        "name": f"{base_name} (v{next_ver})",
        "tagline": f"Refinamento técnico v{next_ver} de {blend['name']}.",
        "has_base": blend["has_base"],
        "ingredients": v2_ings,
        "prep_method": prep_method,
        "water_ml": blend["water_ml"],
        "temp_c": temp_c,
        "decoction_sec": dec_sec,
        "steep_sec": steep_sec,
        "served_suggestion": blend["mode"],
        "why_it_works": "Correção direcionada com base nos defeitos sensoriais relatados na degustação anterior.",
        "diet_synergy": "Mantém zero calorias com maior palatabilidade.",
        "estimated_rarity": blend["rarity"],
    }
    fb_v2 = validate_and_ground_tea_recipe(
        fb_v2_raw,
        jars_map,
        force_zero_caffeine=False,
        modo_base="com_base" if blend["has_base"] else "sem_base_obrigatorio",
        maestri_db=maestri_db,
    )
    fb_v2["parent_blend_id"] = blend["id"]
    fb_v2["version"] = next_ver

    fallback = {
        "parent_blend_id": blend["id"],
        "parent_rating": blend["rating"],
        "diagnosis": (
            f"Análise da degustação ({', '.join(tags) or 'ajuste fino'}): "
            "calibramos gramagem e parâmetros térmicos para extrair dulçor e aroma sem defeitos."
        ),
        "changes_summary": changes,
        "v2_recipe": fb_v2,
    }

    user_prompt = json.dumps(
        {
            "task": "Diagnosticar os pontos fracos da versão atual e propor uma Versão 2 (v2) otimizada para superar a nota anterior em pelo menos +1.0 ponto.",
            "blend_atual": {
                "id": blend["id"],
                "name": blend["name"],
                "has_base": blend["has_base"],
                "prep_method": blend["prep_method"],
                "temp_c": blend["temp_c"],
                "decoction_sec": blend["decoction_sec"],
                "steep_sec": blend["steep_sec"],
                "ingredients": [{"ingredient_id": i["id"], "grams": i["dose_g"]} for i in blend["ingredients"]],
                "rating": blend["rating"],
                "aroma": blend["aroma"],
                "flavor": blend["flavor"],
                "satiety": blend["satiety"],
                "balance": blend["balance"],
                "quick_tags": tags,
                "notes": fb_text,
            },
            "estoque_disponivel": payload["estoque_disponivel"],
        },
        ensure_ascii=False,
    )

    res = await _execute_ai_feature(
        maestri_db=maestri_db,
        feature="chadex_refine_blend",
        model=cfg["model_fast"],
        system_prompt=ALCHEMIST_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        response_schema=REFINE_BLEND_SCHEMA,
        use_cache=False,
        fallback_data=fallback,
        temperature=0.45,
    )

    if res["ok"] and isinstance(res.get("data"), dict):
        d = res["data"]
        raw_v2 = d.get("v2_recipe") or fb_v2_raw
        grounded_v2 = validate_and_ground_tea_recipe(
            raw_v2,
            jars_map,
            force_zero_caffeine=False,
            modo_base="livre",
            maestri_db=maestri_db,
        )
        if f"(v{next_ver})" not in grounded_v2["name"]:
            grounded_v2["name"] = f"{grounded_v2['name']} (v{next_ver})"
        grounded_v2["parent_blend_id"] = blend["id"]
        grounded_v2["version"] = next_ver
        d["v2_recipe"] = grounded_v2
        d["parent_blend_id"] = blend["id"]
        d["parent_rating"] = blend["rating"]

    return res


# ---------- Fluxo 3: desafio_do_dia_inteligente ----------


SMART_CHALLENGE_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "challenge_type": {"type": "STRING"},
        "headline": {"type": "STRING"},
        "rationale": {"type": "STRING"},
        "catalog_blend_id": {"type": "STRING"},
        "custom_alchemy": ALCHEMY_RECIPE_SCHEMA,
    },
    "required": ["challenge_type", "headline", "rationale", "catalog_blend_id"],
}


async def desafio_do_dia_inteligente(
    base_db: Database,
    maestri_db: MaestriDB,
    goal: str = "",
    permitir_sem_base: bool = True,
) -> dict[str, Any]:
    """Fluxo 3: Evolução da Roleta — sorteia card bloqueado ou propõe Alquimia Inédita (inclusive sem base)."""
    payload = _build_chadex_ai_payload(base_db, maestri_db)
    cfg = get_ai_config(maestri_db)
    jars_map = get_tea_jars_map(maestri_db)

    from app.chadex_v3 import select_smart_album_candidates

    smart = select_smart_album_candidates(
        maestri_db,
        query_text=goal,
        only_locked=True,
        limit=24,
    )
    smart_cands = smart["candidates"]
    local_pick = spin_roulette(
        maestri_db,
        goal=goal,
        only_locked=True,
        only_in_stock=True,
        allow_base_free=permitir_sem_base,
        only_base_free=(permitir_sem_base and payload["corte_cafeina_ativo"] and not goal),
    )
    picked_blend = (smart_cands[0] if smart_cands else None) or local_pick.get("blend")
    fallback = {
        "challenge_type": "catalog_card" if picked_blend else "alquimia_inedita",
        "headline": f"Desafio do Dia: {picked_blend['name']}" if picked_blend else "Desafio Alquímico Sem Base",
        "rationale": local_pick.get("message") or "Blend ainda bloqueado no seu álbum, alinhado ao horário, paladar e estoque atual.",
        "catalog_blend_id": picked_blend["id"] if picked_blend else "",
        "blend": picked_blend,
        "alternatives": (smart_cands[1:4] if len(smart_cands) > 1 else (local_pick.get("alternatives") or [])),
        "caffeine_cutoff_active": payload["corte_cafeina_ativo"],
        "tannin_guard_active": payload["guardiao_ferro_ativo"],
    }

    seen_cids: set[str] = set()
    candidates: list[dict[str, Any]] = []
    for c in smart_cands + ([local_pick.get("blend")] if local_pick.get("blend") else []) + (local_pick.get("alternatives") or []):
        if c and c["id"] not in seen_cids:
            seen_cids.add(c["id"])
            candidates.append(c)
    compact_cands = [
        {
            "id": c["id"],
            "name": c["name"],
            "architecture": c.get("architecture"),
            "has_base": c["has_base"],
            "rarity": c["rarity"],
            "caffeine": c["caffeine"],
            "prep_method": c["prep_method"],
            "affinity": c["sommelier_affinity"],
            "high_stock_score": c["high_stock_score"],
            "ingredients": [i["short_name"] for i in (c.get("ingredients") or [])],
        }
        for c in candidates[:24]
    ]

    user_prompt = json.dumps(
        {
            "task": (
                "Propor o melhor Desafio do Dia a partir dos blends REAIS ainda bloqueados do álbum do usuário. "
                "PRIORIZE escolher 1 card de `candidatos_bloqueados` (`challenge_type: 'catalog_card'`, preenchendo `catalog_blend_id` com o ID exato — pode ser CHA-xxxx, CHA-SBxxx ou CHA-Lxxx). "
                "Só use `challenge_type: 'alquimia_inedita'` se nenhum candidato do álbum atender ao pedido específico."
            ),
            "objetivo": goal or "surpreender explorando todo o álbum de 1.119+ blends conforme horário, paladar e estoque alto",
            "permitir_sem_base": permitir_sem_base,
            "candidatos_bloqueados": compact_cands,
            "contexto": payload,
        },
        ensure_ascii=False,
    )

    res = await _execute_ai_feature(
        maestri_db=maestri_db,
        feature="chadex_smart_challenge",
        model=cfg["model_fast"],
        system_prompt=ALCHEMIST_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        response_schema=SMART_CHALLENGE_SCHEMA,
        use_cache=False,
        fallback_data=fallback,
        temperature=0.65,
    )

    if res["ok"] and isinstance(res.get("data"), dict):
        d = res["data"]
        cid = str(d.get("catalog_blend_id") or "").strip()
        resolved_blend = None
        if cid:
            try:
                resolved_blend = get_blend_by_id(maestri_db, cid)
            except KeyError:
                resolved_blend = None

        if d.get("challenge_type") == "catalog_card" and resolved_blend:
            d["blend"] = resolved_blend
            d["catalog_blend_id"] = resolved_blend["id"]
        elif d.get("custom_alchemy"):
            grounded = validate_and_ground_tea_recipe(
                d["custom_alchemy"],
                jars_map,
                force_zero_caffeine=bool(payload["corte_cafeina_ativo"]),
                modo_base="livre" if permitir_sem_base else "com_base",
                maestri_db=maestri_db,
            )
            # Se a alquimia proposta JÁ existe no álbum, aponta diretamente pro card oficial!
            if grounded.get("already_in_album") and grounded.get("duplicate_existing"):
                ex_id = grounded["duplicate_existing"]["id"]
                try:
                    d["blend"] = get_blend_by_id(maestri_db, ex_id)
                    d["catalog_blend_id"] = ex_id
                    d["challenge_type"] = "catalog_card"
                    d["custom_alchemy"] = None
                except KeyError:
                    d["custom_alchemy"] = grounded
                    d["blend"] = resolved_blend or picked_blend
            else:
                d["custom_alchemy"] = grounded
                d["blend"] = resolved_blend or picked_blend
        else:
            d["blend"] = resolved_blend or picked_blend
            if d["blend"]:
                d["catalog_blend_id"] = d["blend"]["id"]
        d["caffeine_cutoff_active"] = payload["corte_cafeina_ativo"]
        d["tannin_guard_active"] = payload["guardiao_ferro_ativo"]

    return res


# ---------- Fluxo 4: gerar_missoes_semanais ----------


WEEKLY_QUESTS_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "summary": {"type": "STRING"},
        "quests": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "title": {"type": "STRING"},
                    "description": {"type": "STRING"},
                    "metric": {"type": "STRING"},
                    "target": {"type": "INTEGER"},
                    "xp_reward": {"type": "INTEGER"},
                },
                "required": ["title", "description", "metric", "target", "xp_reward"],
            },
        },
    },
    "required": ["summary", "quests"],
}

VALID_QUEST_METRICS = {
    "base_free_unlocked_week",
    "refinements_count",
    "decoction_week",
    "cups_week",
    "unlocked_week",
    "ai_unlocked",
}


async def gerar_missoes_semanais(
    base_db: Database,
    maestri_db: MaestriDB,
    apply_to_db: bool = True,
) -> dict[str, Any]:
    """Fluxo 4: Gera 3 missões semanais verificáveis localmente (Sem Base, Refinamento v1->v2, Estoque Alto)."""
    payload = _build_chadex_ai_payload(base_db, maestri_db)
    cfg = get_ai_config(maestri_db)
    high_jars = sorted(payload["estoque_disponivel"], key=lambda j: -j["estoque_pct"])[:3]
    high_names = ", ".join(j["nome"] for j in high_jars) or "potes cheios"

    fallback_quests = [
        {
            "title": "Explorador de Tisanas Sem Base",
            "description": "Prepare e avalie 2 blends 100% sem folha base (frutas + especiarias em decocção).",
            "metric": "base_free_unlocked_week",
            "target": 2,
            "xp_reward": 100,
        },
        {
            "title": "Refinamento Técnico (v1 → v2)",
            "description": "Refine 1 receita já testada elevando a nota em pelo menos +1,0 ponto.",
            "metric": "refinements_count",
            "target": 1,
            "xp_reward": 100,
        },
        {
            "title": f"Ritual do Estoque Cheio ({high_names[:36]})",
            "description": f"Prepare 3 xícaras priorizando potes cheios ({high_names}) para girar o estoque sem desperdício.",
            "metric": "cups_week",
            "target": 3,
            "xp_reward": 100,
        },
    ]
    fallback = {
        "summary": "3 missões semanais geradas sob medida para equilibrar tisanas sem base, refinamento e giro de estoque.",
        "quests": fallback_quests,
    }

    user_prompt = json.dumps(
        {
            "task": (
                "Gerar EXATAMENTE 3 missões semanais sob medida: "
                "1 sobre Tisana Sem Base (`metric: 'base_free_unlocked_week'`), "
                "1 sobre Refinamento v1->v2 (`metric: 'refinements_count'`), "
                "1 sobre Decocção ou Giro de Estoque Alto (`metric: 'decoction_week'` ou `'cups_week'`). "
                "Use `xp_reward: 100`."
            ),
            "metricas_verificaveis": sorted(VALID_QUEST_METRICS),
            "contexto": payload,
        },
        ensure_ascii=False,
    )

    res = await _execute_ai_feature(
        maestri_db=maestri_db,
        feature="chadex_weekly_quests",
        model=cfg["model_fast"],
        system_prompt=ALCHEMIST_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        response_schema=WEEKLY_QUESTS_SCHEMA,
        use_cache=False,
        fallback_data=fallback,
        temperature=0.5,
    )

    quests_raw = (res.get("data") or {}).get("quests") or fallback_quests
    normalized: list[dict[str, Any]] = []
    for q in quests_raw[:3]:
        metric = str(q.get("metric") or "cups_week").strip()
        if metric not in VALID_QUEST_METRICS:
            metric = "cups_week"
        normalized.append(
            {
                "title": str(q.get("title") or "Missão Semanal").strip(),
                "description": str(q.get("description") or "").strip(),
                "quest_type": "semanal",
                "criteria": {"metric": metric},
                "target": max(1, min(10, int(q.get("target") or 2))),
                "xp_reward": max(35, min(150, int(q.get("xp_reward") or 100))),
            }
        )
    if apply_to_db and normalized:
        saved = save_generated_quests(maestri_db, normalized)
        res["data"]["saved_quests"] = saved
    return res


# ---------- Fluxo 5: analise_perfil_paladar ----------


PALATE_PROFILE_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "palate_archetype": {"type": "STRING"},
        "executive_summary": {"type": "STRING"},
        "strengths": {"type": "ARRAY", "items": {"type": "STRING"}},
        "error_patterns": {"type": "ARRAY", "items": {"type": "STRING"}},
        "best_cutting_anti_hunger": {"type": "ARRAY", "items": {"type": "STRING"}},
        "signature_recipes": {
            "type": "ARRAY",
            "items": ALCHEMY_RECIPE_SCHEMA,
        },
    },
    "required": [
        "palate_archetype", "executive_summary", "strengths",
        "error_patterns", "best_cutting_anti_hunger", "signature_recipes",
    ],
}


async def analise_perfil_paladar(
    base_db: Database,
    maestri_db: MaestriDB,
) -> dict[str, Any]:
    """Fluxo 5: Relatório analítico do paladar + 2 receitas autorais (ao menos 1 sem base) mirando Rank S+."""
    payload = _build_chadex_ai_payload(base_db, maestri_db)
    cfg = get_ai_config(maestri_db)
    jars_map = get_tea_jars_map(maestri_db)
    logs = list_tasting_logs(maestri_db, limit=60)

    fb_rec1 = validate_and_ground_tea_recipe(
        {
            "name": "Veludo de Cacau, Coco & Cardamomo",
            "tagline": "Tisana sem base em decocção calibrada para Rank S+ e controle de fome noturna.",
            "has_base": False,
            "ingredients": [
                {"ingredient_id": "ESP_CACAU", "grams": 1.5, "role": "corpo_chocolate", "prep_step": "ferver"},
                {"ingredient_id": "FRUT_COCO", "grams": 1.4, "role": "cremosidade", "prep_step": "ferver"},
                {"ingredient_id": "ESP_CANELA", "grams": 0.6, "role": "dulcor", "prep_step": "ferver"},
                {"ingredient_id": "ESP_CARDAMOMO", "grams": 0.25, "role": "aroma", "prep_step": "ferver"},
            ],
            "prep_method": "decoccao_leve",
            "water_ml": 250,
            "temp_c": 100,
            "decoction_sec": 300,
            "steep_sec": 180,
            "served_suggestion": "Quente",
            "why_it_works": "Sinergia clássica de chocolate tostado, coco e especiarias doces sem amargor.",
            "diet_synergy": "Zero açúcar e altíssima saciedade sensorial no cutting.",
            "estimated_rarity": "Alquimia",
        },
        jars_map,
        modo_base="sem_base_obrigatorio",
        maestri_db=maestri_db,
    )
    fb_rec2 = validate_and_ground_tea_recipe(
        {
            "name": "Brisa Cítrica de Hibisco & Hortelã",
            "tagline": "Infusão vibrante para tarde ou gelado com acidez equilibrada.",
            "has_base": True,
            "ingredients": [
                {"ingredient_id": "FLOR_HIBISCO", "grams": 1.5, "role": "base_acida", "prep_step": "abafar"},
                {"ingredient_id": "BASE_HORTELA", "grams": 0.7, "role": "frescor", "prep_step": "abafar"},
                {"ingredient_id": "FRUT_MORANGO", "grams": 0.8, "role": "frutado", "prep_step": "abafar"},
                {"ingredient_id": "FRUT_LARANJA", "grams": 0.6, "role": "dulcor_citrico", "prep_step": "abafar"},
            ],
            "prep_method": "infusao",
            "water_ml": 250,
            "temp_c": 95,
            "decoction_sec": 0,
            "steep_sec": 300,
            "served_suggestion": "Gelado",
            "why_it_works": "Equilíbrio entre acidez do hibisco, frescor da hortelã e dulçor do morango.",
            "diet_synergy": "Hidratação zero cafeína para tardes quentes.",
            "estimated_rarity": "Alquimia",
        },
        jars_map,
        modo_base="com_base",
        maestri_db=maestri_db,
    )

    fallback = {
        "palate_archetype": "Alquimista Sensorial em Evolução",
        "executive_summary": (
            f"Com {payload['perfil_paladar']['desbloqueados']} blends avaliados e {len(logs)} registros de degustação, "
            "seu perfil favorece notas aromáticas ricas, especiarias doces e infusões funcionais para o cutting."
        ),
        "strengths": [
            "Boa exploração de combinações aromáticas zero açúcar.",
            "Uso inteligente do corte de cafeína para preservar o sono.",
        ],
        "error_patterns": [
            "Tisanas sem base feitas apenas por infusão rápida podem ficar aguadas — prefira decocção leve de 4 min.",
            "Modere flores potentes como Lavanda acima de 0,20g e nunca ferva folhas delicadas.",
        ],
        "best_cutting_anti_hunger": [
            "CHA-L007 (Cacau & Coco Speculoos) — decocção 5 min",
            "BOSS-02 (Sobremesa Noturna) — camomila + coco + cacau + canela",
        ],
        "signature_recipes": [fb_rec1, fb_rec2],
    }

    user_prompt = json.dumps(
        {
            "task": (
                "Gerar relatório analítico do paladar do usuário + padrões de erro + melhores opções anti-fome "
                "e EXATAMENTE 2 receitas autorais inéditas em `signature_recipes` calibradas para virar Rank S+ "
                "(sendo PELO MENOS 1 obrigatoriamente SEM BASE `has_base: false`)."
            ),
            "contexto": payload,
            "ultimas_degustacoes": logs[:25],
        },
        ensure_ascii=False,
    )

    res = await _execute_ai_feature(
        maestri_db=maestri_db,
        feature="chadex_palate_profile",
        model=cfg["model_deep"],
        system_prompt=ALCHEMIST_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        response_schema=PALATE_PROFILE_SCHEMA,
        use_cache=False,
        fallback_data=fallback,
        temperature=0.55,
    )

    if res["ok"] and isinstance(res.get("data"), dict):
        d = res["data"]
        grounded_list = []
        for idx, rec in enumerate((d.get("signature_recipes") or [])[:2]):
            m_base = "sem_base_obrigatorio" if idx == 0 else "livre"
            grounded_list.append(
                validate_and_ground_tea_recipe(rec, jars_map, modo_base=m_base, maestri_db=maestri_db)
            )
        if not grounded_list:
            grounded_list = [fb_rec1, fb_rec2]
        d["signature_recipes"] = grounded_list

    return res


# ---------- Fluxo 6: sugerir_proxima_compra_granel ----------


RESTOCK_SUGGEST_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "summary": {"type": "STRING"},
        "restock_items": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "ingredient_id": {"type": "STRING"},
                    "name": {"type": "STRING"},
                    "suggested_grams": {"type": "INTEGER"},
                    "estimated_cost_brl": {"type": "NUMBER"},
                    "priority": {"type": "STRING"},
                    "reason": {"type": "STRING"},
                },
                "required": ["ingredient_id", "name", "suggested_grams", "estimated_cost_brl", "priority", "reason"],
            },
        },
        "new_ingredients_ideas": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "name": {"type": "STRING"},
                    "group": {"type": "STRING"},
                    "suggested_grams": {"type": "INTEGER"},
                    "why_expand": {"type": "STRING"},
                    "pairings_with_current_stock": {"type": "ARRAY", "items": {"type": "STRING"}},
                },
                "required": ["name", "group", "suggested_grams", "why_expand", "pairings_with_current_stock"],
            },
        },
    },
    "required": ["summary", "restock_items", "new_ingredients_ideas"],
}


async def sugerir_proxima_compra_granel(
    base_db: Database,
    maestri_db: MaestriDB,
) -> dict[str, Any]:
    """Fluxo 6: Sugere reposição econômica dos potes baixos (< 10g) + 2 ingredientes novos para expandir o bar."""
    payload = _build_chadex_ai_payload(base_db, maestri_db)
    cfg = get_ai_config(maestri_db)
    jars = list_tea_jars(maestri_db)
    low_jars = [j for j in jars if j["low_stock"]]
    if not low_jars:
        low_jars = sorted(jars, key=lambda j: j["stock_pct"])[:3]

    fb_restock = [
        {
            "ingredient_id": j["id"],
            "name": j["name"],
            "suggested_grams": 50,
            "estimated_cost_brl": round((50 / 1000.0) * j["price_per_kg"], 2),
            "priority": "Alta" if j["remaining_g"] < j["low_stock_alert_g"] else "Preventiva",
            "reason": f"Restam {j['remaining_g']}g ({j['stock_pct']}% do pote).",
        }
        for j in low_jars[:5]
    ]
    fallback = {
        "summary": (
            f"{len([j for j in jars if j['remaining_g'] < j['low_stock_alert_g']])} pote(s) abaixo de 10g. "
            "Lista de reposição enxuta na Casa do Grão + 2 adições de alto retorno aromático."
        ),
        "restock_items": fb_restock,
        "new_ingredients_ideas": [
            {
                "name": "Maçã Desidratada em Cubos",
                "group": "Fruta",
                "suggested_grams": 50,
                "why_expand": "Multiplica tisanas sem base estilo 'torta de maçã' com dulçor natural e corpo.",
                "pairings_with_current_stock": ["Canela em Pau", "Cravo", "Cardamomo", "Camomila", "Hibisco"],
            },
            {
                "name": "Rooibos Natural (Zero Cafeína)",
                "group": "Base",
                "suggested_grams": 50,
                "why_expand": "Base encorpada sul-africana 100% zero cafeína e zero taninos amargos — perfeita para noite.",
                "pairings_with_current_stock": ["Chips de Coco", "Nibs de Cacau", "Laranja Desidratada", "Canela"],
            },
        ],
    }

    user_prompt = json.dumps(
        {
            "task": (
                "Sugerir a próxima compra econômica na loja a granel: reposição dos potes mais baixos "
                "e EXATAMENTE 2 ingredientes novos opcionais (ex: maçã desidratada, rooibos, cúrcuma, casca de cacau) "
                "que multiplicariam as combinações favoritas do usuário."
            ),
            "contexto": payload,
            "potes_prioritarios": [
                {"id": j["id"], "nome": j["name"], "restante_g": j["remaining_g"], "pct": j["stock_pct"], "preco_kg": j["price_per_kg"]}
                for j in low_jars[:6]
            ],
        },
        ensure_ascii=False,
    )

    return await _execute_ai_feature(
        maestri_db=maestri_db,
        feature="chadex_restock_suggest",
        model=cfg["model_fast"],
        system_prompt=ALCHEMIST_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        response_schema=RESTOCK_SUGGEST_SCHEMA,
        use_cache=False,
        fallback_data=fallback,
        temperature=0.45,
    )


# ---------- Fluxo 7: revisar_blend_album (Revisão Técnica, Dicas & Edição 1-Clique) ----------


REVIEW_BLEND_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "review_summary": {"type": "STRING"},
        "harmony_verdict": {"type": "STRING"},
        "diet_and_timing_note": {"type": "STRING"},
        "prep_steps": {"type": "ARRAY", "items": {"type": "STRING"}},
        "practical_tips": {"type": "ARRAY", "items": {"type": "STRING"}},
        "suggested_prep_tips_short": {"type": "STRING"},
        "suggested_prep_method": {"type": "STRING"},
        "suggested_temp_c": {"type": "INTEGER"},
        "suggested_decoction_sec": {"type": "INTEGER"},
        "suggested_steep_sec": {"type": "INTEGER"},
    },
    "required": [
        "review_summary",
        "harmony_verdict",
        "diet_and_timing_note",
        "prep_steps",
        "practical_tips",
        "suggested_prep_tips_short",
        "suggested_prep_method",
        "suggested_temp_c",
        "suggested_decoction_sec",
        "suggested_steep_sec",
    ],
}


async def revisar_blend_album(
    base_db: Database,
    maestri_db: MaestriDB,
    blend_id: str,
    user_note: str = "",
) -> dict[str, Any]:
    """
    Fluxo 7: Revisa qualquer chá do álbum, entrega especificações passo a passo de preparo,
    dicas técnicas de barista/alquimista e um patch editável aplicável em 1 clique no álbum.
    """
    blend = get_blend_by_id(maestri_db, blend_id)
    payload = _build_chadex_ai_payload(base_db, maestri_db)
    cfg = get_ai_config(maestri_db)
    guide = blend.get("prep_guide") or build_prep_specifications(
        ingredients=blend["ingredients"],
        prep_method=blend["prep_method"],
        water_ml=blend["water_ml"],
        temp_c=blend["temp_c"],
        decoction_sec=blend["decoction_sec"],
        steep_sec=blend["steep_sec"],
        custom_tips=blend.get("prep_tips") or "",
    )

    fallback = {
        "blend_id": blend["id"],
        "blend_name": blend["name"],
        "review_summary": (
            f"{blend['name']} ({'Com Base' if blend['has_base'] else 'Sem Base'} • {blend['total_grams']}g / {blend['water_ml']}ml) "
            f"tem afinidade {blend['sommelier_affinity']}★ ({blend['sommelier_label']}) e custo de R$ {blend['cost_per_cup']:.2f}/xíc."
        ),
        "harmony_verdict": (
            "Equilíbrio aromático sólido — siga a ordem de extração para não amargar nem diluir o corpo."
            if blend["sommelier_affinity"] >= 3
            else "Combinação experimental — controle rigorosamente tempo e temperatura para suavizar contrastes."
        ),
        "diet_and_timing_note": (
            f"Cafeína: {blend['caffeine']} • Turno ideal: {blend['ideal_shift']}."
            + (" Evite em até 1h pós-almoço/jantar por conter taninos." if blend.get("tannin_warning") else " Liberado em qualquer janela alimentar.")
        ),
        "prep_steps": guide["steps"],
        "practical_tips": guide["tips"] or ["Mantenha a xícara ou panelinha tampada durante todo o tempo para reter os óleos essenciais."],
        "suggested_prep_tips_short": " ".join(guide["tips"][:2]) if guide["tips"] else "Tampe durante o preparo e coe imediatamente no tempo indicado.",
        "suggested_prep_method": blend["prep_method"],
        "suggested_temp_c": blend["temp_c"],
        "suggested_decoction_sec": blend["decoction_sec"],
        "suggested_steep_sec": blend["steep_sec"],
    }

    user_prompt = json.dumps(
        {
            "task": (
                "Revisar este chá específico do álbum do usuário e fornecer: diagnóstico sensorial/harmonia, "
                "sinergia com dieta/horário/taninos, passo a passo exato de preparo (`prep_steps`), "
                "3 a 4 dicas práticas (`practical_tips`) e sugestões técnicas de edição (`suggested_prep_tips_short`, "
                "`suggested_prep_method`, `suggested_temp_c`, `suggested_decoction_sec`, `suggested_steep_sec`)."
            ),
            "nota_usuario": user_note or "Revisão técnica completa e dicas de preparo para extrair o melhor sabor.",
            "blend": {
                "id": blend["id"],
                "name": blend["name"],
                "has_base": blend["has_base"],
                "architecture": blend["architecture"],
                "prep_method": blend["prep_method"],
                "water_ml": blend["water_ml"],
                "temp_c": blend["temp_c"],
                "decoction_sec": blend["decoction_sec"],
                "steep_sec": blend["steep_sec"],
                "caffeine": blend["caffeine"],
                "cost_per_cup": blend["cost_per_cup"],
                "rating": blend["rating"],
                "quick_tags": blend["quick_tags"],
                "ingredients": [
                    {"id": i["id"], "name": i["name"], "grams": i["dose_g"], "prep_step": i.get("prep_step")}
                    for i in blend["ingredients"]
                ],
            },
            "hora_atual": payload["hora_atual"],
            "corte_cafeina_ativo": payload["corte_cafeina_ativo"],
        },
        ensure_ascii=False,
    )

    res = await _execute_ai_feature(
        maestri_db=maestri_db,
        feature="chadex_review_blend",
        model=cfg["model_fast"],
        system_prompt=ALCHEMIST_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        response_schema=REVIEW_BLEND_SCHEMA,
        use_cache=False,
        fallback_data=fallback,
        temperature=0.4,
    )
    if res["ok"] and isinstance(res.get("data"), dict):
        d = res["data"]
        d["blend_id"] = blend["id"]
        d["blend_name"] = blend["name"]
        if d.get("suggested_prep_method") not in VALID_PREP_METHODS:
            d["suggested_prep_method"] = blend["prep_method"]
    return res


# ---------- Fluxo 8: sommelier_proativo_ia ("Sommelier Agora" aprofundado sob demanda) ----------


SOMMELIER_PROACTIVE_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "greeting_headline": {"type": "STRING"},
        "top_pick_blend_id": {"type": "STRING"},
        "why_now": {"type": "STRING"},
        "recommended_volume_ml": {"type": "INTEGER"},
        "recommended_style": {"type": "STRING"},
        "ritual_tip": {"type": "STRING"},
        "second_infusion_tip": {"type": "STRING"},
        "alternative_picks": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "blend_id": {"type": "STRING"},
                    "reason": {"type": "STRING"},
                },
                "required": ["blend_id", "reason"],
            },
        },
    },
    "required": [
        "greeting_headline",
        "top_pick_blend_id",
        "why_now",
        "recommended_volume_ml",
        "recommended_style",
        "ritual_tip",
        "second_infusion_tip",
        "alternative_picks",
    ],
}


async def sommelier_proativo_ia(
    base_db: Database,
    maestri_db: MaestriDB,
    weather: str = "ameno",
    room_temp_c: float | None = None,
) -> dict[str, Any]:
    """
    Fluxo 8: Sommelier IA que avalia 28 candidatos diversificados de TODO o álbum (1.119+ blends)
    cruzando horário, clima, treino do dia, dieta, taninos, estoque e paladar histórico —
    devolvendo 1 escolha principal + 2 alternativas reais do álbum com links diretos.
    """
    from app.chadex_v3 import get_sommelier_now, select_smart_album_candidates

    local_now = get_sommelier_now(maestri_db, weather=weather, room_temp_c=room_temp_c)
    smart = select_smart_album_candidates(
        maestri_db,
        weather=weather,
        room_temp_c=room_temp_c,
        limit=28,
    )
    album_pool = smart["candidates"]
    payload = _build_chadex_ai_payload(base_db, maestri_db)
    cfg = get_ai_config(maestri_db)

    picks = local_now.get("picks") or []
    top_pick = (picks[0]["blend"] if picks else None) or (album_pool[0] if album_pool else None)
    top_style = picks[0]["suggested_style"] if picks else (top_pick["prep_method"] if top_pick else "infusao")

    alt_fallback = [
        {"blend_id": p["blend"]["id"], "reason": p["slot_label"], "blend": p["blend"]}
        for p in picks[1:3]
    ]

    fallback = {
        "greeting_headline": local_now["headline"],
        "top_pick_blend_id": top_pick["id"] if top_pick else "",
        "top_pick_name": top_pick["name"] if top_pick else "Tisana Livre",
        "top_pick_blend": top_pick,
        "why_now": " • ".join(local_now.get("signals") or []) or "Recomendação calibrada para seu momento atual.",
        "recommended_volume_ml": 350 if local_now["weather"] == "calor" else 250,
        "recommended_style": top_style,
        "ritual_tip": (
            "No calor, faça Flash Brew (dose concentrada x1,35 em água quente e despeje direto sobre bastante gelo) para preservar aroma sem diluir."
            if local_now["weather"] == "calor"
            else "Tampe durante toda a extração e sinta o aroma antes do primeiro gole para calibrar sua avaliação sensorial."
        ),
        "second_infusion_tip": "Se usar folhas inteiras ou especiarias em pedaços, aproveite a 2ª infusão adicionando +45s (0g extra de estoque).",
        "alternative_picks": alt_fallback,
        "local_context": local_now,
    }

    compact_album_pool = [
        {
            "id": c["id"],
            "name": c["name"],
            "architecture": c.get("architecture"),
            "has_base": c["has_base"],
            "rarity": c["rarity"],
            "caffeine": c["caffeine"],
            "prep_method": c["prep_method"],
            "affinity": c["sommelier_affinity"],
            "unlocked": c["unlocked"],
            "rating": c.get("rating"),
            "high_stock_score": c["high_stock_score"],
            "ingredients": [i["short_name"] for i in (c.get("ingredients") or [])],
        }
        for c in album_pool
    ]

    user_prompt = json.dumps(
        {
            "task": (
                "Atue como Sommelier Proativo do CháDex analisando o álbum completo do usuário (1.119+ blends). "
                "Escolha a MELHOR opção principal (`top_pick_blend_id`) + 2 boas alternativas (`alternative_picks`) "
                "usando EXCLUSIVAMENTE IDs reais de `candidatos_do_album` (explore tanto CHA-xxxx com base quanto CHA-SBxxx sem base e CHA-Lxxx Boss — evite repetir sempre só Boss). "
                "Justifique com precisão usando clima, horário, treino de hoje, dieta/taninos, estoque alto e histórico de paladar."
            ),
            "clima": local_now["weather"],
            "temperatura_ambiente_c": room_temp_c,
            "sinais": local_now["signals"],
            "treino_hoje": local_now["trained_today"],
            "candidatos_do_album": compact_album_pool,
            "paladar": payload["perfil_paladar"],
        },
        ensure_ascii=False,
    )

    res = await _execute_ai_feature(
        maestri_db=maestri_db,
        feature="chadex_sommelier_proactive",
        model=cfg["model_fast"],
        system_prompt=ALCHEMIST_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        response_schema=SOMMELIER_PROACTIVE_SCHEMA,
        use_cache=False,
        fallback_data=fallback,
        temperature=0.55,
    )

    if res["ok"] and isinstance(res.get("data"), dict):
        d = res["data"]
        chosen_id = str(d.get("top_pick_blend_id") or "").strip()
        resolved_top = None
        if chosen_id:
            try:
                resolved_top = get_blend_by_id(maestri_db, chosen_id)
            except KeyError:
                resolved_top = None
        if not resolved_top and top_pick:
            resolved_top = top_pick
        if resolved_top:
            d["top_pick_blend_id"] = resolved_top["id"]
            d["top_pick_name"] = resolved_top["name"]
            d["top_pick_blend"] = resolved_top

        hydrated_alts: list[dict[str, Any]] = []
        seen_alt = {d.get("top_pick_blend_id")}
        for item in (d.get("alternative_picks") or [])[:4]:
            if not isinstance(item, dict):
                continue
            aid = str(item.get("blend_id") or "").strip()
            if not aid or aid in seen_alt:
                continue
            try:
                ab = get_blend_by_id(maestri_db, aid)
                seen_alt.add(aid)
                hydrated_alts.append({
                    "blend_id": ab["id"],
                    "reason": str(item.get("reason") or ab.get("ideal_shift") or "Opção do álbum"),
                    "blend": ab,
                })
            except KeyError:
                continue
            if len(hydrated_alts) >= 2:
                break
        d["alternative_picks"] = hydrated_alts or alt_fallback
        d["local_context"] = local_now

    return res
