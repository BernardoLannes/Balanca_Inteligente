from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
import math
import random
import re
import unicodedata
from typing import Any

from app.chadex_seeds import AROMATIC_FAMILIES, MOOD_FILTERS, QUICK_TASTING_TAGS, TEA_JAR_V2_META
from app.chadex_v3 import (
    compute_flavor_wheel_stats,
    compute_method_seals,
    compute_secret_badges,
    compute_tea_streak,
    list_cold_brews,
    list_version_chains,
)
from app.maestri_db import MaestriDB


CATALOG_BASES: tuple[str, ...] = (
    "BASE_VERDE",
    "BASE_PRETO",
    "BASE_MATE",
    "BASE_CAPIM",
    "BASE_HORTELA",
    "FLOR_CAMOMILA",
    "FLOR_HIBISCO",
)

CATALOG_FRUITS: tuple[str | None, ...] = (
    None,
    "FRUT_MORANGO",
    "FRUT_LARANJA",
    "FRUT_LIMAO",
    "FRUT_COCO",
)

CATALOG_FLOWERS: tuple[str, ...] = (
    "FLOR_CAMOMILA",
    "FLOR_HIBISCO",
    "FLOR_LAVANDA",
)

CATALOG_SPICES: tuple[str | None, ...] = (
    None,
    "ESP_CANELA",
    "ESP_CRAVO",
    "ESP_ANIS",
    "ESP_CARDAMOMO",
    "ESP_GENGIBRE",
    "ESP_ERVADOCE",
    "ESP_CACAU",
)

TANNIN_RICH_JARS: frozenset[str] = frozenset({"BASE_VERDE", "BASE_PRETO"})
DELICATE_JARS: frozenset[str] = frozenset({"FLOR_CAMOMILA", "FLOR_LAVANDA", "BASE_VERDE", "FRUT_MORANGO"})

SHORT_NAMES: dict[str, str] = {
    "BASE_VERDE": "Chá Verde",
    "BASE_PRETO": "Chá Preto",
    "BASE_MATE": "Mate Tostado",
    "BASE_CAPIM": "Capim Limão",
    "BASE_HORTELA": "Hortelã",
    "FLOR_CAMOMILA": "Camomila",
    "FLOR_HIBISCO": "Hibisco",
    "FLOR_LAVANDA": "Lavanda",
    "FRUT_MORANGO": "Morango",
    "FRUT_LARANJA": "Laranja",
    "FRUT_LIMAO": "Limão",
    "FRUT_COCO": "Coco",
    "ESP_CANELA": "Canela",
    "ESP_CRAVO": "Cravo",
    "ESP_ANIS": "Anis Estrelado",
    "ESP_CARDAMOMO": "Cardamomo",
    "ESP_GENGIBRE": "Gengibre",
    "ESP_ERVADOCE": "Erva Doce",
    "ESP_CACAU": "Cacau",
}

CAFFEINE_ORDER: dict[str, int] = {
    "Zero": 0,
    "Baixa": 1,
    "Média": 2,
    "Alta": 3,
}

CAFFEINE_BY_RANK: dict[int, str] = {v: k for k, v in CAFFEINE_ORDER.items()}

RARITY_BY_COUNT: dict[int, tuple[str, str, int]] = {
    1: ("Comum", "Puro", 15),
    2: ("Incomum", "Dupla", 30),
    3: ("Raro", "Trio", 50),
    4: ("Épico", "Quarteto", 80),
}

BASE_FREE_RARITY_BY_COUNT: dict[int, tuple[str, str, int]] = {
    1: ("Comum", "Puro Sem Base", 20),
    2: ("Incomum", "Dupla Sem Base", 40),
    3: ("Raro", "Trio Sem Base", 65),
}

SOMMELIER_LABELS: dict[int, str] = {
    5: "Clássico",
    4: "Harmônico",
    3: "Equilibrado",
    2: "Ousado",
    1: "Experimental",
}

PREP_METHOD_LABELS: dict[str, str] = {
    "infusao": "Infusão",
    "decoccao_leve": "Decocção Leve",
    "infusao_dupla": "Infusão Dupla",
    "cold_brew": "Cold Brew",
}

IDEAL_SHIFT_LABELS: dict[str, str] = {
    "manha_pre_treino": "Manhã / Pré-Treino",
    "tarde_gelado": "Tarde / Gelado",
    "noite_zero": "Noite (Zero Cafeína)",
    "pos_refeicao_digestivo": "Pós-Refeição / Digestivo",
    "anti_fome_cutting": "Anti-Fome (Cutting)",
}

COMMERCIAL_CUP_BENCHMARK_BRL = 3.50
VALID_MODES = {"Quente", "Gelado", "Ambos"}
VALID_GROUP_TYPES = {"Base", "Flor/Base", "Flor", "Fruta", "Especiaria"}
VALID_PREP_METHODS = {"infusao", "decoccao_leve", "infusao_dupla", "cold_brew"}
VALID_ARCHITECTURES = {
    "estruturado_com_base",
    "tisana_sem_base",
    "boss_blend",
    "alquimia_ia",
    "custom_usuario",
}

# Pares de afinidade gastronômica (+2 clássico, +1 bom, -1 conflito leve, -2 experimental)
_PAIR_AFFINITY: dict[frozenset[str], int] = {
    # Chá Verde
    frozenset({"BASE_VERDE", "FRUT_LIMAO"}): 2,
    frozenset({"BASE_VERDE", "FRUT_MORANGO"}): 2,
    frozenset({"BASE_VERDE", "FRUT_LARANJA"}): 1,
    frozenset({"BASE_VERDE", "ESP_GENGIBRE"}): 2,
    frozenset({"BASE_VERDE", "FLOR_LAVANDA"}): 1,
    frozenset({"BASE_VERDE", "FLOR_CAMOMILA"}): 1,
    frozenset({"BASE_VERDE", "FLOR_HIBISCO"}): 1,
    frozenset({"BASE_VERDE", "ESP_CARDAMOMO"}): 1,
    frozenset({"BASE_VERDE", "ESP_CACAU"}): -1,
    frozenset({"BASE_VERDE", "ESP_CRAVO"}): -1,
    frozenset({"BASE_VERDE", "FRUT_COCO"}): -1,
    # Chá Preto
    frozenset({"BASE_PRETO", "ESP_CARDAMOMO"}): 2,
    frozenset({"BASE_PRETO", "ESP_CANELA"}): 2,
    frozenset({"BASE_PRETO", "ESP_CRAVO"}): 2,
    frozenset({"BASE_PRETO", "ESP_GENGIBRE"}): 2,
    frozenset({"BASE_PRETO", "ESP_ANIS"}): 2,
    frozenset({"BASE_PRETO", "FRUT_LARANJA"}): 2,
    frozenset({"BASE_PRETO", "FRUT_LIMAO"}): 1,
    frozenset({"BASE_PRETO", "ESP_CACAU"}): 2,
    frozenset({"BASE_PRETO", "FRUT_COCO"}): 1,
    frozenset({"BASE_PRETO", "FLOR_LAVANDA"}): 1,
    frozenset({"BASE_PRETO", "FLOR_CAMOMILA"}): -1,
    # Mate Tostado
    frozenset({"BASE_MATE", "FRUT_LIMAO"}): 2,
    frozenset({"BASE_MATE", "FRUT_LARANJA"}): 2,
    frozenset({"BASE_MATE", "FRUT_COCO"}): 2,
    frozenset({"BASE_MATE", "ESP_CACAU"}): 2,
    frozenset({"BASE_MATE", "ESP_CANELA"}): 2,
    frozenset({"BASE_MATE", "ESP_GENGIBRE"}): 2,
    frozenset({"BASE_MATE", "ESP_CRAVO"}): 1,
    frozenset({"BASE_MATE", "ESP_CARDAMOMO"}): 1,
    frozenset({"BASE_MATE", "FLOR_HIBISCO"}): 1,
    frozenset({"BASE_MATE", "FLOR_LAVANDA"}): -2,
    frozenset({"BASE_MATE", "FLOR_CAMOMILA"}): -1,
    # Capim Limão
    frozenset({"BASE_CAPIM", "FRUT_LIMAO"}): 2,
    frozenset({"BASE_CAPIM", "FRUT_LARANJA"}): 2,
    frozenset({"BASE_CAPIM", "ESP_GENGIBRE"}): 2,
    frozenset({"BASE_CAPIM", "FLOR_CAMOMILA"}): 2,
    frozenset({"BASE_CAPIM", "FLOR_LAVANDA"}): 2,
    frozenset({"BASE_CAPIM", "ESP_ERVADOCE"}): 1,
    frozenset({"BASE_CAPIM", "FRUT_MORANGO"}): 1,
    frozenset({"BASE_CAPIM", "FLOR_HIBISCO"}): 1,
    frozenset({"BASE_CAPIM", "ESP_CACAU"}): -2,
    frozenset({"BASE_CAPIM", "ESP_CRAVO"}): -1,
    # Hortelã
    frozenset({"BASE_HORTELA", "FRUT_LIMAO"}): 2,
    frozenset({"BASE_HORTELA", "FRUT_MORANGO"}): 2,
    frozenset({"BASE_HORTELA", "ESP_CACAU"}): 2,
    frozenset({"BASE_HORTELA", "FRUT_COCO"}): 2,
    frozenset({"BASE_HORTELA", "ESP_GENGIBRE"}): 2,
    frozenset({"BASE_HORTELA", "FLOR_HIBISCO"}): 2,
    frozenset({"BASE_HORTELA", "ESP_ERVADOCE"}): 1,
    frozenset({"BASE_HORTELA", "FLOR_CAMOMILA"}): 1,
    frozenset({"BASE_HORTELA", "ESP_CRAVO"}): -1,
    frozenset({"BASE_HORTELA", "ESP_ANIS"}): -1,
    # Camomila
    frozenset({"FLOR_CAMOMILA", "FLOR_LAVANDA"}): 2,
    frozenset({"FLOR_CAMOMILA", "ESP_ERVADOCE"}): 2,
    frozenset({"FLOR_CAMOMILA", "FRUT_LARANJA"}): 2,
    frozenset({"FLOR_CAMOMILA", "ESP_CANELA"}): 2,
    frozenset({"FLOR_CAMOMILA", "FRUT_COCO"}): 2,
    frozenset({"FLOR_CAMOMILA", "ESP_CACAU"}): 1,
    frozenset({"FLOR_CAMOMILA", "ESP_CARDAMOMO"}): 1,
    frozenset({"FLOR_CAMOMILA", "ESP_CRAVO"}): -2,
    frozenset({"FLOR_CAMOMILA", "ESP_GENGIBRE"}): 0,
    # Hibisco
    frozenset({"FLOR_HIBISCO", "FRUT_MORANGO"}): 2,
    frozenset({"FLOR_HIBISCO", "FRUT_LIMAO"}): 2,
    frozenset({"FLOR_HIBISCO", "FRUT_LARANJA"}): 2,
    frozenset({"FLOR_HIBISCO", "ESP_GENGIBRE"}): 2,
    frozenset({"FLOR_HIBISCO", "ESP_CANELA"}): 2,
    frozenset({"FLOR_HIBISCO", "ESP_CRAVO"}): 2,
    frozenset({"FLOR_HIBISCO", "ESP_ANIS"}): 1,
    frozenset({"FLOR_HIBISCO", "ESP_CACAU"}): -2,
    frozenset({"FLOR_HIBISCO", "FRUT_COCO"}): -1,
    # Complementos entre si (essencial para Tisanas Sem Base!)
    frozenset({"FRUT_MORANGO", "ESP_CACAU"}): 2,
    frozenset({"FRUT_MORANGO", "ESP_CANELA"}): 2,
    frozenset({"FRUT_MORANGO", "FRUT_COCO"}): 2,
    frozenset({"FRUT_COCO", "ESP_CACAU"}): 2,
    frozenset({"FRUT_COCO", "ESP_CANELA"}): 2,
    frozenset({"FRUT_COCO", "ESP_CARDAMOMO"}): 2,
    frozenset({"FRUT_LARANJA", "ESP_CANELA"}): 2,
    frozenset({"FRUT_LARANJA", "ESP_CRAVO"}): 2,
    frozenset({"FRUT_LARANJA", "ESP_GENGIBRE"}): 2,
    frozenset({"FRUT_LARANJA", "ESP_ANIS"}): 2,
    frozenset({"FRUT_LARANJA", "ESP_CARDAMOMO"}): 2,
    frozenset({"FRUT_LARANJA", "ESP_ERVADOCE"}): 2,
    frozenset({"FRUT_LARANJA", "FLOR_LAVANDA"}): 2,
    frozenset({"FRUT_LIMAO", "ESP_GENGIBRE"}): 2,
    frozenset({"FRUT_LIMAO", "ESP_ERVADOCE"}): 2,
    frozenset({"ESP_CANELA", "ESP_CARDAMOMO"}): 2,
    frozenset({"ESP_CANELA", "ESP_CRAVO"}): 2,
    frozenset({"ESP_CANELA", "ESP_GENGIBRE"}): 2,
    frozenset({"ESP_CANELA", "ESP_CACAU"}): 2,
    frozenset({"ESP_CARDAMOMO", "ESP_GENGIBRE"}): 2,
    frozenset({"ESP_CARDAMOMO", "ESP_CACAU"}): 2,
    frozenset({"ESP_ERVADOCE", "ESP_GENGIBRE"}): 1,
    frozenset({"FLOR_LAVANDA", "ESP_ERVADOCE"}): 1,
    frozenset({"FLOR_LAVANDA", "ESP_CARDAMOMO"}): 1,
    frozenset({"FLOR_LAVANDA", "ESP_CRAVO"}): -2,
    frozenset({"FLOR_LAVANDA", "ESP_GENGIBRE"}): -1,
    frozenset({"FLOR_LAVANDA", "ESP_CACAU"}): -2,
    frozenset({"FLOR_HIBISCO", "FLOR_LAVANDA"}): -1,
    frozenset({"FRUT_LIMAO", "ESP_CACAU"}): -2,
    frozenset({"FRUT_LIMAO", "FRUT_COCO"}): -1,
    frozenset({"ESP_ANIS", "FRUT_MORANGO"}): -1,
}


def _now_dt() -> datetime:
    return datetime.now(timezone.utc).astimezone()


def _now_iso() -> str:
    return _now_dt().isoformat(timespec="seconds")


def _norm_text(s: str) -> str:
    nfd = unicodedata.normalize("NFD", (s or "").lower().strip())
    return "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")


def _slug_upper(text: str, prefix: str = "JAR") -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "_", (text or "").strip().upper()).strip("_")
    return s or f"{prefix}_{random.randint(100, 999)}"


def compute_canonical_signature(ingredient_ids: list[str]) -> str:
    """Assinatura canônica ordenada dos IDs de ingredientes para evitar duplicatas."""
    cleaned = sorted({str(i).strip().upper() for i in (ingredient_ids or []) if str(i).strip()})
    return "|".join(cleaned)


def recommend_prep_method(
    ingredient_ids: list[str],
    has_base: bool,
    jars_map: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Determina método técnico ideal (infusão, decocção leve ou infusão dupla), temp e tempos."""
    ids = [str(i).strip().upper() for i in (ingredient_ids or []) if str(i).strip()]
    hard_decoction = False
    max_dec_min = 0
    has_delicate = False
    min_temp = 95
    base_steep_min = 5

    for idx, jid in enumerate(ids):
        jar = (jars_map or {}).get(jid)
        meta = TEA_JAR_V2_META.get(jid, {})
        d_mode = (jar.get("decoction_mode") if jar else None) or meta.get("decoction_mode", "nao")
        d_min = int((jar.get("decoction_min") if jar else None) or meta.get("decoction_min", 0))
        t_c = int((jar.get("temp_c") if jar else None) or (80 if jid in ("BASE_VERDE", "FLOR_CAMOMILA") else 85 if jid == "FLOR_LAVANDA" else 95))
        s_min = int((jar.get("steep_min") if jar else None) or 5)

        if idx == 0 and has_base:
            base_steep_min = s_min
        if t_c < min_temp:
            min_temp = t_c
        if jid in DELICATE_JARS or t_c <= 85:
            has_delicate = True
        if d_mode == "sim":
            hard_decoction = True
            if d_min > max_dec_min:
                max_dec_min = d_min

    if not has_base:
        if hard_decoction and has_delicate:
            return {
                "prep_method": "infusao_dupla",
                "temp_c": min(95, min_temp),
                "decoction_sec": max(180, (max_dec_min or 4) * 60),
                "steep_sec": 240,
            }
        if hard_decoction:
            return {
                "prep_method": "decoccao_leve",
                "temp_c": 100,
                "decoction_sec": max(180, (max_dec_min or 4) * 60),
                "steep_sec": 180,
            }
        return {
            "prep_method": "infusao",
            "temp_c": min_temp,
            "decoction_sec": 0,
            "steep_sec": 300 if not has_delicate else 240,
        }

    # Com base
    return {
        "prep_method": "infusao",
        "temp_c": min_temp,
        "decoction_sec": 0,
        "steep_sec": max(180, base_steep_min * 60),
    }


def compute_sommelier_affinity(ingredient_ids: list[str], is_boss: bool = False) -> tuple[int, str]:
    """Calcula afinidade Sommelier (1 a 5 estrelas) de forma determinística."""
    if is_boss:
        return 5, SOMMELIER_LABELS[5]
    n = len(ingredient_ids)
    if n <= 1:
        return 5, SOMMELIER_LABELS[5]

    score = 3.0
    pairs = 0
    total_pair_val = 0
    for i in range(n):
        for j in range(i + 1, n):
            pair = frozenset({ingredient_ids[i], ingredient_ids[j]})
            val = _PAIR_AFFINITY.get(pair, 0)
            total_pair_val += val
            pairs += 1

    if pairs > 0:
        avg = total_pair_val / pairs
        score = 3.0 + avg * 1.15
        if n == 4 and avg < 0.2:
            score -= 0.35

    stars = max(1, min(5, int(round(score))))
    return stars, SOMMELIER_LABELS[stars]


def compute_rank(rating: float | None) -> str | None:
    if rating is None:
        return None
    r = float(rating)
    if r >= 9.5:
        return "S+"
    if r >= 8.5:
        return "S"
    if r >= 7.5:
        return "A"
    if r >= 6.0:
        return "B"
    if r >= 4.5:
        return "C"
    return "D"


def compute_card_xp(
    xp_rarity: int,
    rating: float | None,
    times_drunk: int,
    refinement_bonus: int = 0,
) -> int:
    """
    XP_card:
      - Base: XP_Raridade (15..120)
      - Nota >= 9.5 (Obra-Prima S+): +50 XP
      - Nota >= 8.5 (Favorito S): +25 XP
      - Repetição consistente: +5 XP por xícara repetida
      - Refinamento (v1 -> v2 melhorando >= +1.0): +40 XP
    """
    if rating is None:
        return 0
    r = float(rating)
    if r >= 9.5:
        bonus_quality = 50
    elif r >= 8.5:
        bonus_quality = 25
    else:
        bonus_quality = 0
    bonus_repeat = 5 * max(0, int(times_drunk) - 1)
    return int(xp_rarity) + bonus_quality + bonus_repeat + max(0, int(refinement_bonus or 0))


def compute_level_and_title(xp_total: int) -> dict[str, Any]:
    """
    Nível = floor(sqrt(XP_Total / 50)) + 1
    7 Patentes:
      Nv 1-2: Aprendiz de Infusão
      Nv 3-4: Explorador de Ervas
      Nv 5-7: Alquimista do Granel
      Nv 8-10: Mestre dos Blends
      Nv 11-14: Grão-Sommelier
      Nv 15-19: Arquiteto de Tisanas
      Nv 20+: Lenda do Chá
    """
    xp = max(0, int(xp_total))
    level = int(math.floor(math.sqrt(xp / 50.0))) + 1
    current_level_xp = ((level - 1) ** 2) * 50
    next_level_xp = (level ** 2) * 50
    span = max(1, next_level_xp - current_level_xp)
    progress_pct = round(min(100.0, ((xp - current_level_xp) / span) * 100.0), 1)

    if level <= 2:
        title = "Aprendiz de Infusão"
    elif level <= 4:
        title = "Explorador de Ervas"
    elif level <= 7:
        title = "Alquimista do Granel"
    elif level <= 10:
        title = "Mestre dos Blends"
    elif level <= 14:
        title = "Grão-Sommelier"
    elif level <= 19:
        title = "Arquiteto de Tisanas"
    else:
        title = "Lenda do Chá"

    return {
        "xp_total": xp,
        "level": level,
        "title": title,
        "current_level_xp": current_level_xp,
        "next_level_xp": next_level_xp,
        "level_progress_pct": progress_pct,
    }


def _build_static_catalog() -> list[dict[str, Any]]:
    """
    Gerador determinístico das EXATAS 1.040 combinações Com Base (CHA-0001 a CHA-1040):
    7 Puros (Comum, 15 XP), 96 Duplas (Incomum, 30 XP), 405 Trios (Raro, 50 XP), 532 Quartetos (Épico, 80 XP).
    """
    items: list[dict[str, Any]] = []
    idx = 0
    for base_id in CATALOG_BASES:
        avail_flowers: list[str | None] = [None] + [f for f in CATALOG_FLOWERS if f != base_id]
        for fruit_id in CATALOG_FRUITS:
            for flower_id in avail_flowers:
                for spice_id in CATALOG_SPICES:
                    idx += 1
                    blend_id = f"CHA-{idx:04d}"
                    ing_ids = [base_id]
                    if fruit_id:
                        ing_ids.append(fruit_id)
                    if flower_id:
                        ing_ids.append(flower_id)
                    if spice_id:
                        ing_ids.append(spice_id)

                    rarity, tier_label, xp_rarity = RARITY_BY_COUNT[len(ing_ids)]
                    name = " + ".join(SHORT_NAMES.get(i, i) for i in ing_ids)
                    stars, sommelier_label = compute_sommelier_affinity(ing_ids, is_boss=False)
                    prep = recommend_prep_method(ing_ids, has_base=True)
                    items.append(
                        {
                            "id": blend_id,
                            "canonical_signature": compute_canonical_signature(ing_ids),
                            "name": name,
                            "subtitle_description": "",
                            "architecture": "estruturado_com_base",
                            "has_base": True,
                            "rarity": rarity,
                            "tier_label": tier_label,
                            "xp_rarity": xp_rarity,
                            "base_id": base_id,
                            "fruit_id": fruit_id,
                            "flower_id": flower_id,
                            "spice_id": spice_id,
                            "ingredient_ids": ing_ids,
                            "ingredients_spec": None,
                            "prep_method": prep["prep_method"],
                            "water_ml": 250,
                            "temp_c": prep["temp_c"],
                            "decoction_sec": prep["decoction_sec"],
                            "steep_sec": prep["steep_sec"],
                            "ideal_shift_override": "",
                            "description": "",
                            "is_boss": False,
                            "is_custom": False,
                            "version": 1,
                            "parent_blend_id": None,
                            "sommelier_affinity": stars,
                            "sommelier_label": sommelier_label,
                        }
                    )
    return items


def _build_base_free_catalog() -> list[dict[str, Any]]:
    """
    Gerador determinístico das EXATAS 79 Tisanas Puras Sem Base (CHA-SB001 a CHA-SB079):
    (0..1 Fruta x 0..1 Lavanda x 0..1 Especiaria) - vazio:
      - 12 Puros Sem Base (Comum — 20 XP)
      - 39 Duplas Sem Base (Incomum — 40 XP)
      - 28 Trios Sem Base (Raro — 65 XP)
    Zero sobreposição com os 1.040 blends com base.
    """
    items: list[dict[str, Any]] = []
    idx = 0
    for fruit_id in CATALOG_FRUITS:
        for flower_id in (None, "FLOR_LAVANDA"):
            for spice_id in CATALOG_SPICES:
                ing_ids = [i for i in (fruit_id, flower_id, spice_id) if i]
                if not ing_ids:
                    continue
                idx += 1
                blend_id = f"CHA-SB{idx:03d}"
                rarity, tier_label, xp_rarity = BASE_FREE_RARITY_BY_COUNT[len(ing_ids)]
                name = " + ".join(SHORT_NAMES.get(i, i) for i in ing_ids)
                stars, sommelier_label = compute_sommelier_affinity(ing_ids, is_boss=False)
                prep = recommend_prep_method(ing_ids, has_base=False)
                items.append(
                    {
                        "id": blend_id,
                        "canonical_signature": compute_canonical_signature(ing_ids),
                        "name": f"{name} (Sem Base)",
                        "subtitle_description": "Tisana pura sem folha/erva base.",
                        "architecture": "tisana_sem_base",
                        "has_base": False,
                        "rarity": rarity,
                        "tier_label": tier_label,
                        "xp_rarity": xp_rarity,
                        "base_id": None,
                        "fruit_id": fruit_id,
                        "flower_id": flower_id,
                        "spice_id": spice_id,
                        "ingredient_ids": ing_ids,
                        "ingredients_spec": None,
                        "prep_method": prep["prep_method"],
                        "water_ml": 250,
                        "temp_c": prep["temp_c"],
                        "decoction_sec": prep["decoction_sec"],
                        "steep_sec": prep["steep_sec"],
                        "ideal_shift_override": "",
                        "description": "",
                        "is_boss": False,
                        "is_custom": False,
                        "version": 1,
                        "parent_blend_id": None,
                        "sommelier_affinity": stars,
                        "sommelier_label": sommelier_label,
                    }
                )
    return items


STATIC_CATALOG: list[dict[str, Any]] = _build_static_catalog()
BASE_FREE_CATALOG: list[dict[str, Any]] = _build_base_free_catalog()
FULL_STATIC_CATALOG: list[dict[str, Any]] = STATIC_CATALOG + BASE_FREE_CATALOG
STATIC_CATALOG_MAP: dict[str, dict[str, Any]] = {b["id"]: b for b in FULL_STATIC_CATALOG}


# ---------- Tea Jars (19 Potinhos + Metadados CháDex 2.0) CRUD ----------


def _enrich_jar(row: dict[str, Any], purchases: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    bought = max(0.0, float(row.get("bought_g") or 0.0))
    consumed = max(0.0, float(row.get("consumed_g") or 0.0))
    remaining = round(max(0.0, bought - consumed), 2)
    dose = max(0.01, float(row.get("dose_g") or 0.5))
    base_dose_raw = row.get("base_dose_g")
    base_dose = float(base_dose_raw) if (base_dose_raw is not None and float(base_dose_raw) > 0) else None
    bf_dose_raw = row.get("dose_base_free_g")
    meta = TEA_JAR_V2_META.get(row["id"], {})
    if bf_dose_raw is not None and float(bf_dose_raw) > 0:
        dose_base_free = float(bf_dose_raw)
    elif meta.get("dose_base_free_g") is not None:
        dose_base_free = float(meta["dose_base_free_g"])
    else:
        dose_base_free = round(min(2.0, dose * 2.0), 2) if not ("Base" in str(row.get("group_type") or "")) else base_dose

    price_kg = max(0.0, float(row.get("price_per_kg") or 0.0))
    low_alert_g = max(1.0, float(row.get("low_stock_alert_g") or 10.0))
    can_act_as_base = bool(row.get("can_act_as_base")) or ("Base" in str(row.get("group_type") or ""))
    decoction_mode = str(row.get("decoction_mode") or meta.get("decoction_mode", "nao")).lower()
    decoction_min = int(row.get("decoction_min") or meta.get("decoction_min", 0))
    try:
        flavor_tags = json.loads(row.get("flavor_tags_json") or "[]")
        if not isinstance(flavor_tags, list):
            flavor_tags = []
    except Exception:
        flavor_tags = []
    if not flavor_tags and meta.get("flavor_tags"):
        flavor_tags = list(meta["flavor_tags"])

    # Validade & Lote (CháDex 3.0)
    lot_code = str(row.get("lot_code") or "").strip()
    expires_at = (str(row.get("expires_at") or "").strip() or None)
    days_to_expiry: int | None = None
    expiring_soon = False
    expired = False
    if expires_at:
        try:
            exp_date = date.fromisoformat(expires_at[:10])
            days_to_expiry = (exp_date - _now_dt().date()).days
            expired = days_to_expiry < 0
            expiring_soon = 0 <= days_to_expiry <= 30
        except ValueError:
            pass

    # Histórico de preços / compras (últimas 5)
    p_hist = list(purchases or [])[:5]
    last_price_delta_pct: float | None = None
    if len(p_hist) >= 2:
        p_latest = float(p_hist[0].get("price_per_kg") or 0.0)
        p_prev = float(p_hist[1].get("price_per_kg") or 0.0)
        if p_prev > 0:
            last_price_delta_pct = round(((p_latest - p_prev) / p_prev) * 100.0, 1)

    primary_dose = base_dose if (row.get("group_type") == "Base" and base_dose) else dose
    cups_remaining = int(math.floor(remaining / primary_dose)) if primary_dose > 0 else 0
    cups_as_base = int(math.floor(remaining / base_dose)) if base_dose else None
    cups_as_complement = int(math.floor(remaining / dose)) if dose > 0 else 0
    stock_pct = round(min(100.0, (remaining / bought) * 100.0), 1) if bought > 0 else 0.0
    low_stock = remaining < low_alert_g or cups_remaining < 5

    return {
        "id": row["id"],
        "name": row["name"],
        "short_name": SHORT_NAMES.get(row["id"], row["name"]),
        "group_type": row["group_type"],
        "can_act_as_base": can_act_as_base,
        "caffeine": row["caffeine"],
        "temp_c": int(row["temp_c"]),
        "steep_min": int(row["steep_min"]),
        "decoction_mode": decoction_mode,
        "needs_decoction_without_base": decoction_mode == "sim",
        "decoction_min": decoction_min,
        "bought_g": round(bought, 2),
        "consumed_g": round(consumed, 2),
        "remaining_g": remaining,
        "stock_current_g": remaining,
        "low_stock_alert_g": round(low_alert_g, 1),
        "price_per_kg": round(price_kg, 2),
        "dose_g": round(dose, 2),
        "dose_with_base_g": round(dose, 2),
        "base_dose_g": round(base_dose, 2) if base_dose is not None else None,
        "dose_base_free_g": round(dose_base_free, 2) if dose_base_free is not None else None,
        "flavor_tags": flavor_tags,
        "notes": str(row.get("notes") or meta.get("notes", "")),
        "lot_code": lot_code,
        "expires_at": expires_at,
        "days_to_expiry": days_to_expiry,
        "expiring_soon": expiring_soon,
        "expired": expired,
        "price_history": p_hist,
        "last_price_delta_pct": last_price_delta_pct,
        "cups_remaining": cups_remaining,
        "cups_as_base": cups_as_base,
        "cups_as_complement": cups_as_complement,
        "stock_pct": stock_pct,
        "low_stock": low_stock,
        "high_stock": stock_pct >= 65.0 and remaining >= 20.0,
        "in_stock": remaining >= dose,
        "cost_per_dose": round((dose / 1000.0) * price_kg, 4),
        "cost_per_base_dose": round((base_dose / 1000.0) * price_kg, 4) if base_dose is not None else None,
    }


def list_tea_jars(maestri_db: MaestriDB) -> list[dict[str, Any]]:
    group_rank = {"Base": 1, "Flor/Base": 2, "Flor": 3, "Fruta": 4, "Especiaria": 5}
    with maestri_db.connect() as conn:
        rows = conn.execute("SELECT * FROM tea_jars").fetchall()
        p_rows = conn.execute(
            "SELECT * FROM tea_jar_purchases ORDER BY purchased_at DESC, id DESC"
        ).fetchall()
    purchases_by_jar: dict[str, list[dict[str, Any]]] = {}
    for pr in p_rows:
        d = dict(pr)
        purchases_by_jar.setdefault(d["jar_id"], []).append(d)
    jars = [_enrich_jar(dict(r), purchases_by_jar.get(r["id"])) for r in rows]
    jars.sort(key=lambda j: (group_rank.get(j["group_type"], 9), j["name"]))
    return jars


def get_tea_jars_map(maestri_db: MaestriDB) -> dict[str, dict[str, Any]]:
    return {j["id"]: j for j in list_tea_jars(maestri_db)}


def create_tea_jar(maestri_db: MaestriDB, data: dict[str, Any]) -> dict[str, Any]:
    name = (data.get("name") or "").strip()
    if not name:
        raise ValueError("Nome do potinho é obrigatório.")
    jar_id = (data.get("id") or "").strip().upper() or _slug_upper(name, "JAR")
    group_type = (data.get("group_type") or "Especiaria").strip()
    if group_type not in VALID_GROUP_TYPES:
        raise ValueError(f"group_type inválido: '{group_type}'. Use {sorted(VALID_GROUP_TYPES)}.")
    caffeine = (data.get("caffeine") or "Zero").strip()
    if _norm_text(caffeine) == "media":
        caffeine = "Média"
    if caffeine not in CAFFEINE_ORDER:
        raise ValueError(f"Nível de cafeína inválido: '{caffeine}'. Use {list(CAFFEINE_ORDER.keys())}.")

    temp_c = int(data.get("temp_c", 95))
    steep_min = int(data.get("steep_min", 5))
    bought_g = max(0.0, float(data.get("bought_g", 0.0)))
    consumed_g = max(0.0, float(data.get("consumed_g", 0.0)))
    price_per_kg = max(0.0, float(data.get("price_per_kg", 0.0)))
    dose_g = float(data.get("dose_g", 0.5))
    if dose_g <= 0:
        raise ValueError("dose_g deve ser maior que zero.")
    base_dose_raw = data.get("base_dose_g")
    base_dose_g = float(base_dose_raw) if base_dose_raw is not None else None
    if base_dose_g is not None and base_dose_g <= 0:
        raise ValueError("base_dose_g deve ser maior que zero.")

    can_act_as_base = 1 if (data.get("can_act_as_base") if data.get("can_act_as_base") is not None else ("Base" in group_type)) else 0
    decoction_mode = str(data.get("decoction_mode") or "nao").strip().lower()
    if decoction_mode not in ("nao", "opcional", "sim"):
        decoction_mode = "nao"
    decoction_min = max(0, int(data.get("decoction_min") or (4 if decoction_mode == "sim" else 0)))
    bf_dose_raw = data.get("dose_base_free_g")
    dose_base_free_g = float(bf_dose_raw) if (bf_dose_raw is not None and float(bf_dose_raw) > 0) else None
    low_stock_alert_g = max(1.0, float(data.get("low_stock_alert_g") or 10.0))
    flavor_tags = [str(t).strip() for t in (data.get("flavor_tags") or []) if str(t).strip()]
    notes = str(data.get("notes") or "").strip()
    lot_code = str(data.get("lot_code") or "").strip()
    expires_at = str(data.get("expires_at") or "").strip() or None

    with maestri_db.connect() as conn:
        exists = conn.execute("SELECT id FROM tea_jars WHERE id = ?", (jar_id,)).fetchone()
        if exists:
            raise ValueError(f"Potinho '{jar_id}' já existe.")
        conn.execute(
            """
            INSERT INTO tea_jars (
                id, name, group_type, caffeine, temp_c, steep_min,
                bought_g, consumed_g, price_per_kg, dose_g, base_dose_g,
                can_act_as_base, decoction_mode, decoction_min, dose_base_free_g,
                low_stock_alert_g, flavor_tags_json, notes, lot_code, expires_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                jar_id, name, group_type, caffeine, temp_c, steep_min,
                bought_g, consumed_g, price_per_kg, dose_g, base_dose_g,
                can_act_as_base, decoction_mode, decoction_min, dose_base_free_g,
                low_stock_alert_g, json.dumps(flavor_tags, ensure_ascii=False), notes,
                lot_code, expires_at,
            ),
        )
        created = conn.execute("SELECT * FROM tea_jars WHERE id = ?", (jar_id,)).fetchone()
    return _enrich_jar(dict(created))


def update_tea_jar(maestri_db: MaestriDB, jar_id: str, data: dict[str, Any]) -> dict[str, Any]:
    clean: dict[str, Any] = {}
    if "name" in data and data["name"] is not None:
        val = str(data["name"]).strip()
        if not val:
            raise ValueError("Nome do potinho não pode ser vazio.")
        clean["name"] = val
    if "group_type" in data and data["group_type"] is not None:
        gt = str(data["group_type"]).strip()
        if gt not in VALID_GROUP_TYPES:
            raise ValueError(f"group_type inválido: '{gt}'.")
        clean["group_type"] = gt
    if "caffeine" in data and data["caffeine"] is not None:
        caf = str(data["caffeine"]).strip()
        if _norm_text(caf) == "media":
            caf = "Média"
        if caf not in CAFFEINE_ORDER:
            raise ValueError(f"caffeine inválido: '{caf}'.")
        clean["caffeine"] = caf
    if "temp_c" in data and data["temp_c"] is not None:
        clean["temp_c"] = int(data["temp_c"])
    if "steep_min" in data and data["steep_min"] is not None:
        clean["steep_min"] = int(data["steep_min"])
    for col in ("bought_g", "consumed_g", "price_per_kg", "low_stock_alert_g"):
        if col in data and data[col] is not None:
            val = float(data[col])
            if val < 0:
                raise ValueError(f"'{col}' não pode ser negativo.")
            clean[col] = val
    if "dose_g" in data and data["dose_g"] is not None:
        val = float(data["dose_g"])
        if val <= 0:
            raise ValueError("dose_g deve ser maior que zero.")
        clean["dose_g"] = val
    if "base_dose_g" in data:
        val = data["base_dose_g"]
        if val is None:
            clean["base_dose_g"] = None
        else:
            fval = float(val)
            if fval <= 0:
                raise ValueError("base_dose_g deve ser maior que zero.")
            clean["base_dose_g"] = fval
    if "dose_base_free_g" in data:
        val = data["dose_base_free_g"]
        clean["dose_base_free_g"] = float(val) if (val is not None and float(val) > 0) else None
    if "can_act_as_base" in data and data["can_act_as_base"] is not None:
        clean["can_act_as_base"] = 1 if data["can_act_as_base"] else 0
    if "decoction_mode" in data and data["decoction_mode"] is not None:
        dm = str(data["decoction_mode"]).strip().lower()
        if dm in ("nao", "opcional", "sim"):
            clean["decoction_mode"] = dm
    if "decoction_min" in data and data["decoction_min"] is not None:
        clean["decoction_min"] = max(0, int(data["decoction_min"]))
    if "flavor_tags" in data and data["flavor_tags"] is not None:
        clean["flavor_tags_json"] = json.dumps([str(t).strip() for t in data["flavor_tags"] if str(t).strip()], ensure_ascii=False)
    if "notes" in data and data["notes"] is not None:
        clean["notes"] = str(data["notes"]).strip()
    if "lot_code" in data and data["lot_code"] is not None:
        clean["lot_code"] = str(data["lot_code"]).strip()
    if "expires_at" in data:
        val = data["expires_at"]
        clean["expires_at"] = (str(val).strip() or None) if val is not None else None

    add_bought = data.get("add_bought_g")

    with maestri_db.connect() as conn:
        cur = conn.execute("SELECT * FROM tea_jars WHERE id = ?", (jar_id,)).fetchone()
        if not cur:
            raise KeyError(f"Potinho '{jar_id}' não encontrado.")
        if add_bought is not None:
            delta = float(add_bought)
            base_bought = clean.get("bought_g", float(cur["bought_g"]))
            clean["bought_g"] = max(0.0, base_bought + delta)
        if clean:
            sets = ", ".join(f"{c} = ?" for c in clean.keys())
            conn.execute(
                f"UPDATE tea_jars SET {sets} WHERE id = ?",
                [*clean.values(), jar_id],
            )
        updated = conn.execute("SELECT * FROM tea_jars WHERE id = ?", (jar_id,)).fetchone()
    return _enrich_jar(dict(updated))


def delete_tea_jar(maestri_db: MaestriDB, jar_id: str) -> dict[str, Any]:
    with maestri_db.connect() as conn:
        cur = conn.execute("SELECT id FROM tea_jars WHERE id = ?", (jar_id,)).fetchone()
        if not cur:
            raise KeyError(f"Potinho '{jar_id}' não encontrado.")
        conn.execute("DELETE FROM tea_jars WHERE id = ?", (jar_id,))
    return {"deleted": True, "id": jar_id}


# ---------- Custom, Base-Free, AI Alchemy & Boss Blends ----------


def _load_custom_blends(maestri_db: MaestriDB) -> list[dict[str, Any]]:
    with maestri_db.connect() as conn:
        rows = conn.execute(
            "SELECT * FROM tea_custom_blends ORDER BY is_boss DESC, id ASC"
        ).fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        rd = dict(r)
        try:
            ing_spec = json.loads(rd.get("ingredients_json") or "[]")
            if not isinstance(ing_spec, list):
                ing_spec = []
        except Exception:
            ing_spec = []
        try:
            ing_ids = json.loads(rd.get("ingredient_ids_json") or "[]")
        except Exception:
            ing_ids = []
        if not ing_ids and ing_spec:
            ing_ids = [str(item.get("ingredient_id") or item.get("id") or "").strip() for item in ing_spec if item.get("ingredient_id") or item.get("id")]
        if not ing_ids and rd.get("base_id"):
            ing_ids = [rd["base_id"]]

        is_boss = bool(rd.get("is_boss"))
        has_base = bool(rd.get("has_base")) if rd.get("has_base") is not None else bool(rd.get("base_id"))
        base_id_val = (rd.get("base_id") or "").strip() or None
        if not has_base:
            base_id_val = None
        arch = (rd.get("architecture") or ("boss_blend" if is_boss else ("tisana_sem_base" if not has_base else "custom_usuario"))).strip()
        sig = (rd.get("canonical_signature") or "").strip() or compute_canonical_signature(ing_ids)
        stars, sommelier_label = compute_sommelier_affinity(ing_ids, is_boss=is_boss)

        tier_lbl = "Boss Sem Base" if (is_boss and not has_base) else ("Boss" if is_boss else ("Alquimia IA" if arch == "alquimia_ia" else ("Tisana Sem Base" if not has_base else "Custom")))

        out.append(
            {
                "id": rd["id"],
                "canonical_signature": sig,
                "name": rd["name"],
                "subtitle_description": rd.get("subtitle_description") or "",
                "architecture": arch,
                "has_base": has_base,
                "rarity": rd.get("rarity") or ("Alquimia" if arch == "alquimia_ia" else "Lendário"),
                "tier_label": tier_lbl,
                "xp_rarity": int(rd.get("xp_rarity") or (120 if is_boss else (90 if arch == "alquimia_ia" else 65))),
                "base_id": base_id_val,
                "fruit_id": next((i for i in ing_ids if i.startswith("FRUT_")), None),
                "flower_id": next((i for i in ing_ids if i.startswith("FLOR_") and i != base_id_val), None),
                "spice_id": next((i for i in ing_ids if i.startswith("ESP_")), None),
                "ingredient_ids": ing_ids,
                "ingredients_spec": ing_spec if ing_spec else None,
                "prep_method": (rd.get("prep_method") or "infusao").strip(),
                "water_ml": int(rd.get("water_ml") or 250),
                "temp_c": int(rd.get("temp_c") or 95),
                "decoction_sec": int(rd.get("decoction_sec") or 0),
                "steep_sec": int(rd.get("steep_sec") or 300),
                "ideal_shift_override": (rd.get("ideal_shift") or "").strip(),
                "description": rd.get("description") or "",
                "prep_tips": rd.get("prep_tips") or "",
                "is_boss": is_boss,
                "is_custom": not is_boss,
                "version": int(rd.get("version") or 1),
                "parent_blend_id": rd.get("parent_blend_id"),
                "is_favorite_def": bool(rd.get("is_favorite")),
                "sommelier_affinity": stars,
                "sommelier_label": sommelier_label,
                "created_at": rd.get("created_at"),
            }
        )
    return out


def find_duplicate_by_signature(maestri_db: MaestriDB, ingredient_ids: list[str]) -> dict[str, Any] | None:
    """Detecta instantaneamente se já existe um blend com os mesmos ingredientes no CháDex."""
    sig = compute_canonical_signature(ingredient_ids)
    if not sig:
        return None
    for b in FULL_STATIC_CATALOG:
        if b["canonical_signature"] == sig:
            return get_blend_by_id(maestri_db, b["id"])
    for c in _load_custom_blends(maestri_db):
        if c["canonical_signature"] == sig:
            return get_blend_by_id(maestri_db, c["id"])
    return None


def check_blend_in_album(
    maestri_db: MaestriDB,
    ingredient_ids: list[str],
    name: str | None = None,
) -> dict[str, Any]:
    """
    Verifica se um chá já existe no álbum (1.040 com base + 79 sem base + 10 Boss + Custom/IA)
    por assinatura canônica exata de ingredientes ou por nome normalizado.
    """
    sig = compute_canonical_signature(ingredient_ids)
    by_sig = find_duplicate_by_signature(maestri_db, ingredient_ids) if sig else None
    if by_sig:
        return {
            "exists": True,
            "match_reason": "ingredients_signature",
            "canonical_signature": sig,
            "existing_blend": {
                "id": by_sig["id"],
                "name": by_sig["name"],
                "architecture": by_sig["architecture"],
                "rarity": by_sig["rarity"],
                "has_base": by_sig["has_base"],
                "unlocked": by_sig["unlocked"],
                "rating": by_sig["rating"],
                "prep_method": by_sig["prep_method"],
                "prep_method_label": by_sig["prep_method_label"],
            },
        }
    norm_n = _norm_text(name or "")
    if norm_n:
        for c in _load_custom_blends(maestri_db):
            if _norm_text(c["name"]) == norm_n:
                full = get_blend_by_id(maestri_db, c["id"])
                return {
                    "exists": True,
                    "match_reason": "name",
                    "canonical_signature": sig,
                    "existing_blend": {
                        "id": full["id"],
                        "name": full["name"],
                        "architecture": full["architecture"],
                        "rarity": full["rarity"],
                        "has_base": full["has_base"],
                        "unlocked": full["unlocked"],
                        "rating": full["rating"],
                        "prep_method": full["prep_method"],
                        "prep_method_label": full["prep_method_label"],
                    },
                }
    return {"exists": False, "match_reason": None, "canonical_signature": sig, "existing_blend": None}


def build_prep_specifications(
    ingredients: list[dict[str, Any]],
    prep_method: str,
    water_ml: int,
    temp_c: int,
    decoction_sec: int,
    steep_sec: int,
    custom_tips: str = "",
) -> dict[str, Any]:
    """Gera especificações técnicas passo a passo e dicas práticas de preparo para qualquer blend."""
    boil_items = [i for i in ingredients if i.get("prep_step") == "ferver"]
    steep_items = [i for i in ingredients if i.get("prep_step") != "ferver"]
    dec_min = max(1, int(round(decoction_sec / 60.0))) if decoction_sec > 0 else 0
    steep_min = max(1, int(round(steep_sec / 60.0)))

    steps: list[str] = []
    if prep_method == "infusao_dupla" and dec_min > 0:
        boil_txt = ", ".join(f"{i.get('short_name') or i['name']} ({i.get('dose_g') or i.get('grams')}g)" for i in boil_items) or "especiarias e frutas duras"
        steep_txt = ", ".join(f"{i.get('short_name') or i['name']} ({i.get('dose_g') or i.get('grams')}g)" for i in steep_items) or "flores e folhas delicadas"
        steps.append(f"1. Ferva {water_ml} ml de água em fogo baixo tampado com {boil_txt} por {dec_min} min.")
        steps.append(f"2. Desligue o fogo (aguarde baixar para ~{temp_c}°C), adicione {steep_txt}, tampe e abafe por {steep_min} min.")
        steps.append("3. Coe fino imediatamente para preservar aroma e evitar adstringência.")
    elif prep_method == "decoccao_leve" and dec_min > 0:
        all_txt = ", ".join(f"{i.get('short_name') or i['name']} ({i.get('dose_g') or i.get('grams')}g)" for i in ingredients)
        steps.append(f"1. Leve {water_ml} ml de água com {all_txt} ao fogo baixo tampado por {dec_min} min em fervura branda.")
        steps.append(f"2. Desligue o fogo e deixe descansar tampado por mais {steep_min} min para concentrar corpo e óleos essenciais.")
        steps.append("3. Coe fino e sirva quente (ou resfrie com gelo se desejar gelado).")
    elif prep_method == "cold_brew":
        all_txt = ", ".join(f"{i.get('short_name') or i['name']} ({i.get('dose_g') or i.get('grams')}g)" for i in ingredients)
        steps.append(f"1. Coloque {all_txt} em {water_ml} ml de água filtrada gelada dentro de jarra tampada.")
        steps.append("2. Leve à geladeira por 6 a 10 horas (extração limpa sem amargor).")
        steps.append("3. Coe e sirva com gelo.")
    else:
        all_txt = ", ".join(f"{i.get('short_name') or i['name']} ({i.get('dose_g') or i.get('grams')}g)" for i in ingredients)
        steps.append(f"1. Aqueça {water_ml} ml de água até {temp_c}°C (não ferva se houver Chá Verde, Camomila ou Lavanda).")
        steps.append(f"2. Despeje sobre {all_txt}, tampe bem para reter óleos voláteis e abafe por {steep_min} min.")
        steps.append("3. Coe assim que o tempo encerrar.")

    auto_tips: list[str] = []
    ids = {str(i.get("id") or i.get("ingredient_id") or "").upper() for i in ingredients}
    if "ESP_CARDAMOMO" in ids:
        auto_tips.append("Esmague levemente a vagem de cardamomo antes de colocar na água para liberar o aroma.")
    if "BASE_VERDE" in ids:
        auto_tips.append("Chá Verde: respeite 80°C e 3 min exatos para não extrair taninos amargos.")
    if "FLOR_LAVANDA" in ids:
        auto_tips.append("Lavanda: nunca ferva e mantenha dose baixa (0,15g–0,25g) para não ficar perfumado demais.")
    if "ESP_CACAU" in ids or "FRUT_COCO" in ids:
        auto_tips.append("Cacau/Coco: a decocção tampada libera dulçor natural e corpo de sobremesa sem calorias.")
    if "BASE_VERDE" in ids or "BASE_PRETO" in ids:
        auto_tips.append("Atenção ao Ferro: evite tomar em até 1h após almoço/jantar rico em feijão ou lentilha.")
    if custom_tips.strip():
        auto_tips.insert(0, custom_tips.strip())

    return {
        "method": prep_method,
        "method_label": PREP_METHOD_LABELS.get(prep_method, prep_method),
        "water_ml": water_ml,
        "temp_c": temp_c,
        "decoction_min": dec_min,
        "steep_min": steep_min,
        "steps": steps,
        "tips": auto_tips[:4],
    }


def preview_custom_recipe(
    maestri_db: MaestriDB,
    ingredients: list[dict[str, Any]],
    prep_method: str | None = None,
    water_ml: int = 250,
) -> dict[str, Any]:
    """Preview em tempo real para o Laboratório Alquímico Manual (sem exigir base)."""
    jars_map = get_tea_jars_map(maestri_db)
    norm_items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for it in ingredients or []:
        jid = str(it.get("ingredient_id") or it.get("id") or "").strip().upper()
        if not jid or jid in seen or jid not in jars_map:
            continue
        seen.add(jid)
        jar = jars_map[jid]
        grams = float(it.get("grams") or jar.get("dose_base_free_g") or jar.get("dose_g") or 0.5)
        grams = round(max(0.05, min(15.0, grams)), 2)
        norm_items.append(
            {
                "ingredient_id": jid,
                "name": jar["name"],
                "short_name": jar["short_name"],
                "group_type": jar["group_type"],
                "grams": grams,
                "role": str(it.get("role") or jar["group_type"].lower()),
                "prep_step": str(it.get("prep_step") or ("ferver" if jar["decoction_mode"] == "sim" else "abafar")),
                "caffeine": jar["caffeine"],
                "cost": round((grams / 1000.0) * jar["price_per_kg"], 4),
                "remaining_g": jar["remaining_g"],
                "in_stock": jar["remaining_g"] >= grams,
            }
        )

    ing_ids = [x["ingredient_id"] for x in norm_items]
    has_base = any(jars_map[i]["can_act_as_base"] and jars_map[i]["group_type"] in ("Base", "Flor/Base") for i in ing_ids)
    # Se nenhum item for Base pura (só Fruta/Especiaria/Lavanda), é sem base!
    has_leaf_base = any(jars_map[i]["group_type"] == "Base" for i in ing_ids)
    if not has_leaf_base and not any(jars_map[i]["group_type"] == "Flor/Base" for i in ing_ids):
        has_base = False

    rec = recommend_prep_method(ing_ids, has_base=has_base, jars_map=jars_map)
    method = prep_method if prep_method in VALID_PREP_METHODS else rec["prep_method"]
    max_caf = max((CAFFEINE_ORDER.get(x["caffeine"], 0) for x in norm_items), default=0)
    caffeine = CAFFEINE_BY_RANK.get(max_caf, "Zero")
    total_g = round(sum(x["grams"] for x in norm_items), 2)
    cost = round(sum(x["cost"] for x in norm_items), 4)
    sig = compute_canonical_signature(ing_ids)
    dup = find_duplicate_by_signature(maestri_db, ing_ids) if ing_ids else None
    stars, som_label = compute_sommelier_affinity(ing_ids, is_boss=False)

    return {
        "canonical_signature": sig,
        "has_base": has_base,
        "architecture": "custom_usuario" if has_base else "tisana_sem_base",
        "ingredients": norm_items,
        "total_grams": total_g,
        "water_ml": max(100, min(1000, int(water_ml or 250))),
        "cost_per_cup": cost,
        "caffeine": caffeine,
        "has_caffeine": max_caf > 0,
        "prep_method": method,
        "prep_method_label": PREP_METHOD_LABELS.get(method, method),
        "temp_c": rec["temp_c"],
        "decoction_sec": rec["decoction_sec"] if method in ("decoccao_leve", "infusao_dupla") else 0,
        "steep_sec": rec["steep_sec"],
        "in_stock": bool(norm_items) and all(x["in_stock"] for x in norm_items),
        "sommelier_affinity": stars,
        "sommelier_label": som_label,
        "duplicate": {
            "id": dup["id"],
            "name": dup["name"],
            "rarity": dup["rarity"],
            "unlocked": dup["unlocked"],
            "rating": dup["rating"],
        } if dup else None,
    }


def create_custom_blend(maestri_db: MaestriDB, data: dict[str, Any]) -> dict[str, Any]:
    name = (data.get("name") or "").strip()
    if not name:
        raise ValueError("Nome do blend é obrigatório.")

    jars_map = get_tea_jars_map(maestri_db)
    raw_ingredients_spec = data.get("ingredients") or []
    ing_spec: list[dict[str, Any]] = []
    dedup_ings: list[str] = []

    if isinstance(raw_ingredients_spec, list) and raw_ingredients_spec:
        for item in raw_ingredients_spec:
            if not isinstance(item, dict):
                continue
            jid = str(item.get("ingredient_id") or item.get("id") or "").strip().upper()
            if not jid or jid in dedup_ings:
                continue
            dedup_ings.append(jid)
            grams = float(item.get("grams") or 0.0)
            ing_spec.append(
                {
                    "ingredient_id": jid,
                    "grams": round(max(0.05, grams), 2) if grams > 0 else None,
                    "role": str(item.get("role") or "").strip(),
                    "prep_step": str(item.get("prep_step") or "").strip(),
                }
            )
    else:
        for i in (data.get("ingredient_ids") or []):
            jid = str(i).strip().upper()
            if jid and jid not in dedup_ings:
                dedup_ings.append(jid)

    if len(dedup_ings) < 1 or len(dedup_ings) > 6:
        raise ValueError("Informe entre 1 e 6 ingredientes para criar um blend.")

    missing = [i for i in dedup_ings if i not in jars_map]
    if missing:
        raise ValueError(f"Potinho(s) não encontrado(s): {', '.join(missing)}")

    # Determina has_base e base_id (BASE NÃO É MAIS OBRIGATÓRIA!)
    raw_base_id = (data.get("base_id") or "").strip().upper()
    explicit_has_base = data.get("has_base")
    if explicit_has_base is False or raw_base_id == "":
        if explicit_has_base is False:
            has_base = False
            base_id = ""
        else:
            # Infere: se o primeiro item ou algum item é Base/Flor-Base E não pediu explicitamente sem base
            first_is_base = jars_map[dedup_ings[0]]["can_act_as_base"] if dedup_ings else False
            has_base = bool(first_is_base)
            base_id = dedup_ings[0] if has_base else ""
    else:
        if raw_base_id not in jars_map:
            raise ValueError(f"base_id '{raw_base_id}' não encontrado.")
        has_base = True
        base_id = raw_base_id
        if base_id not in dedup_ings:
            dedup_ings.insert(0, base_id)
        elif dedup_ings[0] != base_id:
            dedup_ings.remove(base_id)
            dedup_ings.insert(0, base_id)

    # Preenche gramas ausentes em ing_spec quando fornecido
    if ing_spec:
        for item in ing_spec:
            jar = jars_map[item["ingredient_id"]]
            if item["grams"] is None:
                if has_base and item["ingredient_id"] == base_id and jar.get("base_dose_g"):
                    item["grams"] = float(jar["base_dose_g"])
                elif not has_base and jar.get("dose_base_free_g"):
                    item["grams"] = float(jar["dose_base_free_g"])
                else:
                    item["grams"] = float(jar["dose_g"])
            if not item["role"]:
                item["role"] = "base" if (has_base and item["ingredient_id"] == base_id) else jar["group_type"].lower()
            if not item["prep_step"]:
                item["prep_step"] = "ferver" if (not has_base and jar["decoction_mode"] == "sim") else "abafar"

    is_boss = 1 if data.get("is_boss") else 0
    arch = str(data.get("architecture") or "").strip().lower()
    if arch not in VALID_ARCHITECTURES:
        if is_boss:
            arch = "boss_blend"
        elif not has_base:
            arch = "tisana_sem_base"
        else:
            arch = "custom_usuario"

    rarity = (data.get("rarity") or "").strip()
    if not rarity:
        if is_boss:
            rarity = "Lendário"
        elif arch == "alquimia_ia":
            rarity = "Alquimia"
        elif not has_base:
            rarity = "Sem Base"
        else:
            rarity = "Lendário"

    xp_rarity_raw = data.get("xp_rarity")
    if xp_rarity_raw is not None:
        xp_rarity = int(xp_rarity_raw)
    elif is_boss:
        xp_rarity = 120
    elif arch == "alquimia_ia":
        xp_rarity = 90
    elif not has_base:
        xp_rarity = 65 if len(dedup_ings) >= 3 else (40 if len(dedup_ings) == 2 else 20)
    else:
        xp_rarity = 80

    rec_prep = recommend_prep_method(dedup_ings, has_base=has_base, jars_map=jars_map)
    prep_method = str(data.get("prep_method") or rec_prep["prep_method"]).strip().lower()
    if prep_method not in VALID_PREP_METHODS:
        prep_method = rec_prep["prep_method"]
    water_ml = max(100, min(1000, int(data.get("water_ml") or 250)))
    temp_c = max(50, min(100, int(data.get("temp_c") or rec_prep["temp_c"])))
    decoction_sec = max(0, min(1200, int(data.get("decoction_sec") if data.get("decoction_sec") is not None else rec_prep["decoction_sec"])))
    steep_sec = max(30, min(36000, int(data.get("steep_sec") if data.get("steep_sec") is not None else rec_prep["steep_sec"])))
    ideal_shift = str(data.get("ideal_shift") or "").strip()
    subtitle_description = str(data.get("subtitle_description") or "").strip()
    description = str(data.get("description") or "").strip()
    prep_tips = str(data.get("prep_tips") or "").strip()
    parent_blend_id = (str(data.get("parent_blend_id")).strip() if data.get("parent_blend_id") else None)
    version = max(1, int(data.get("version") or 1))
    if parent_blend_id and version == 1:
        version = 2

    sig = compute_canonical_signature(dedup_ings)
    allow_duplicate = bool(data.get("allow_duplicate")) or bool(parent_blend_id)
    upsert_if_exists = bool(data.get("upsert_if_exists"))

    if not allow_duplicate:
        existing = find_duplicate_by_signature(maestri_db, dedup_ings)
        if existing:
            if upsert_if_exists:
                patch: dict[str, Any] = {}
                if prep_tips:
                    patch["prep_tips"] = prep_tips
                if description and existing.get("is_custom"):
                    patch["description"] = description
                if patch:
                    updated = update_tea_blend(maestri_db, existing["id"], patch)
                    updated["already_existed_in_album"] = True
                    return updated
                existing["already_existed_in_album"] = True
                return existing
            raise ValueError(
                f"Este chá já existe no álbum como '{existing['name']}' ({existing['id']}). "
                "Edite o blend existente ou salve como refinamento (v2) indicando parent_blend_id."
            )

    now = _now_iso()

    with maestri_db.connect() as conn:
        raw_id = (data.get("id") or "").strip().upper()
        if raw_id:
            blend_id = raw_id
        else:
            if is_boss:
                prefix = "CHA-L"
            elif arch == "alquimia_ia":
                prefix = "CHA-AI-"
            else:
                prefix = "CHA-USR-"
            existing_ids = {
                r["id"]
                for r in conn.execute("SELECT id FROM tea_custom_blends").fetchall()
            }
            n = 11 if prefix == "CHA-L" else 1
            fmt_width = 3 if prefix == "CHA-L" else 4
            while f"{prefix}{n:0{fmt_width}d}" in existing_ids:
                n += 1
            blend_id = f"{prefix}{n:0{fmt_width}d}"

        if blend_id in STATIC_CATALOG_MAP:
            raise ValueError(f"ID '{blend_id}' é reservado do catálogo oficial.")
        exists = conn.execute("SELECT id FROM tea_custom_blends WHERE id = ?", (blend_id,)).fetchone()
        if exists:
            raise ValueError(f"Blend '{blend_id}' já existe.")

        conn.execute(
            """
            INSERT INTO tea_custom_blends (
                id, name, rarity, xp_rarity, base_id, ingredient_ids_json,
                description, is_boss, created_at,
                canonical_signature, subtitle_description, architecture, has_base,
                ingredients_json, prep_method, water_ml, temp_c,
                decoction_sec, steep_sec, ideal_shift, version, parent_blend_id, prep_tips
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                blend_id,
                name,
                rarity,
                xp_rarity,
                base_id,
                json.dumps(dedup_ings, ensure_ascii=False),
                description,
                is_boss,
                now,
                sig,
                subtitle_description,
                arch,
                1 if has_base else 0,
                json.dumps(ing_spec, ensure_ascii=False),
                prep_method,
                water_ml,
                temp_c,
                decoction_sec,
                steep_sec,
                ideal_shift,
                version,
                parent_blend_id,
                prep_tips,
            ),
        )
    return get_blend_by_id(maestri_db, blend_id)


def update_tea_blend(maestri_db: MaestriDB, blend_id: str, data: dict[str, Any]) -> dict[str, Any]:
    """
    Edita qualquer chá do álbum:
    - Para blends em `tea_custom_blends` (Boss, Alquimia IA, Custom): atualiza nome, descrição,
      ingredientes/gramas, método de preparo, temperaturas, tempos e `prep_tips` no banco.
    - Para cards fixos do catálogo (`CHA-0001..1040`, `CHA-SB001..079`): salva `prep_tips` e `notes`
      no card oficial (em `tea_blend_logs`) sem perder avaliações; se ingredientes/método forem alterados,
      também permite criar versão customizada v2 vinculada.
    """
    bid = str(blend_id or "").strip()
    if not bid:
        raise ValueError("blend_id é obrigatório.")
    now = _now_iso()

    with maestri_db.connect() as conn:
        row = conn.execute("SELECT * FROM tea_custom_blends WHERE id = ?", (bid,)).fetchone()

    if row is not None:
        jars_map = get_tea_jars_map(maestri_db)
        rd = dict(row)
        updates: dict[str, Any] = {}

        if "name" in data and data["name"] is not None:
            nm = str(data["name"]).strip()
            if not nm:
                raise ValueError("Nome do blend não pode ser vazio.")
            updates["name"] = nm
        for txt_col in ("subtitle_description", "description", "prep_tips", "ideal_shift", "rarity"):
            if txt_col in data and data[txt_col] is not None:
                updates[txt_col] = str(data[txt_col]).strip()
        if "prep_method" in data and data["prep_method"] is not None:
            pm = str(data["prep_method"]).strip().lower()
            if pm in VALID_PREP_METHODS:
                updates["prep_method"] = pm
        if "water_ml" in data and data["water_ml"] is not None:
            updates["water_ml"] = max(100, min(1000, int(data["water_ml"])))
        if "temp_c" in data and data["temp_c"] is not None:
            updates["temp_c"] = max(50, min(100, int(data["temp_c"])))
        if "decoction_sec" in data and data["decoction_sec"] is not None:
            updates["decoction_sec"] = max(0, min(1200, int(data["decoction_sec"])))
        if "steep_sec" in data and data["steep_sec"] is not None:
            updates["steep_sec"] = max(30, min(36000, int(data["steep_sec"])))
        if "has_base" in data and data["has_base"] is not None:
            updates["has_base"] = 1 if data["has_base"] else 0
            if not data["has_base"]:
                updates["base_id"] = ""
        if "base_id" in data and data["base_id"] is not None:
            b_val = str(data["base_id"]).strip().upper()
            updates["base_id"] = b_val
            if b_val:
                updates["has_base"] = 1

        # Atualização opcional de ingredientes/gramas
        if ("ingredients" in data and data["ingredients"]) or ("ingredient_ids" in data and data["ingredient_ids"]):
            raw_spec = data.get("ingredients") or []
            dedup_ings: list[str] = []
            ing_spec: list[dict[str, Any]] = []
            if isinstance(raw_spec, list) and raw_spec:
                for it in raw_spec:
                    if not isinstance(it, dict):
                        continue
                    jid = str(it.get("ingredient_id") or it.get("id") or "").strip().upper()
                    if not jid or jid in dedup_ings or jid not in jars_map:
                        continue
                    dedup_ings.append(jid)
                    g = float(it.get("grams") or jars_map[jid].get("dose_base_free_g") or jars_map[jid]["dose_g"] or 0.5)
                    ing_spec.append(
                        {
                            "ingredient_id": jid,
                            "grams": round(max(0.05, g), 2),
                            "role": str(it.get("role") or jars_map[jid]["group_type"].lower()),
                            "prep_step": str(it.get("prep_step") or ("ferver" if jars_map[jid]["decoction_mode"] == "sim" else "abafar")),
                        }
                    )
            else:
                for i in (data.get("ingredient_ids") or []):
                    jid = str(i).strip().upper()
                    if jid and jid not in dedup_ings and jid in jars_map:
                        dedup_ings.append(jid)
            if not dedup_ings:
                raise ValueError("Informe ao menos 1 ingrediente válido do estoque.")
            updates["ingredient_ids_json"] = json.dumps(dedup_ings, ensure_ascii=False)
            updates["canonical_signature"] = compute_canonical_signature(dedup_ings)
            if ing_spec:
                updates["ingredients_json"] = json.dumps(ing_spec, ensure_ascii=False)

        if updates:
            sets = ", ".join(f"{k} = ?" for k in updates.keys())
            with maestri_db.connect() as conn:
                conn.execute(
                    f"UPDATE tea_custom_blends SET {sets} WHERE id = ?",
                    [*updates.values(), bid],
                )
        return get_blend_by_id(maestri_db, bid)

    # Caso contrário, verifica se é um card do catálogo estático (1.040 com base ou 79 sem base)
    if bid not in STATIC_CATALOG_MAP:
        raise KeyError(f"Blend '{bid}' não encontrado no álbum.")

    prep_tips = data.get("prep_tips")
    notes = data.get("notes") if data.get("notes") is not None else data.get("description")
    with maestri_db.connect() as conn:
        cur = conn.execute("SELECT * FROM tea_blend_logs WHERE blend_id = ?", (bid,)).fetchone()
        if cur:
            new_tips = str(prep_tips).strip() if prep_tips is not None else (cur["prep_tips"] or "")
            new_notes = str(notes).strip() if notes is not None else (cur["notes"] or "")
            conn.execute(
                "UPDATE tea_blend_logs SET prep_tips = ?, notes = ?, updated_at = ? WHERE blend_id = ?",
                (new_tips, new_notes, now, bid),
            )
        else:
            conn.execute(
                """
                INSERT INTO tea_blend_logs (
                    blend_id, rating, mode, times_drunk, notes, prep_tips, updated_at
                ) VALUES (?, NULL, 'Quente', 0, ?, ?, ?)
                """,
                (bid, str(notes or "").strip(), str(prep_tips or "").strip(), now),
            )
    return get_blend_by_id(maestri_db, bid)


def delete_custom_blend(maestri_db: MaestriDB, blend_id: str) -> dict[str, Any]:
    with maestri_db.connect() as conn:
        cur = conn.execute("SELECT id FROM tea_custom_blends WHERE id = ?", (blend_id,)).fetchone()
        if not cur:
            raise KeyError(f"Blend customizado '{blend_id}' não encontrado.")
        conn.execute("DELETE FROM tea_custom_blends WHERE id = ?", (blend_id,))
        conn.execute("DELETE FROM tea_blend_logs WHERE blend_id = ?", (blend_id,))
        conn.execute("DELETE FROM tea_tasting_logs WHERE blend_id = ?", (blend_id,))
    return {"deleted": True, "id": blend_id}


# ---------- Hydration of Blend Cards ----------


def _get_caffeine_cutoff(maestri_db: MaestriDB) -> tuple[int, int, bool]:
    settings = maestri_db.get_settings()
    try:
        cutoff_hour = int(settings.get("caffeine_cutoff_hour", "16"))
    except ValueError:
        cutoff_hour = 16
    current_hour = _now_dt().hour
    return cutoff_hour, current_hour, current_hour >= cutoff_hour


def get_diet_tea_guard(maestri_db: MaestriDB) -> dict[str, Any]:
    """
    Guardião de Ferro (Taninos) integrado à Dieta:
    Verifica se Almoço ou Jantar (feijão/broto de lentilha) foi concluído há menos de 60 minutos.
    """
    now = _now_dt()
    today_str = now.strftime("%Y-%m-%d")
    cutoff_hour, current_hour, cutoff_active = _get_caffeine_cutoff(maestri_db)
    tannin_active = False
    minutes_since_meal: int | None = None
    last_meal_key: str | None = None
    all_meals_done = False

    with maestri_db.connect() as conn:
        rows = conn.execute(
            "SELECT meal_key, completed, updated_at FROM daily_meal_logs WHERE log_date = ?",
            (today_str,),
        ).fetchall()

    completed_keys = [r["meal_key"] for r in rows if int(r["completed"] or 0) == 1]
    all_meals_done = len(completed_keys) >= 4

    for r in rows:
        if r["meal_key"] not in ("almoco", "jantar") or int(r["completed"] or 0) != 1:
            continue
        ts_raw = r["updated_at"]
        if not ts_raw:
            continue
        try:
            dt = datetime.fromisoformat(str(ts_raw))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=now.tzinfo)
            diff_min = int((now - dt).total_seconds() // 60)
            if 0 <= diff_min < 60:
                if minutes_since_meal is None or diff_min < minutes_since_meal:
                    minutes_since_meal = diff_min
                    last_meal_key = r["meal_key"]
                    tannin_active = True
        except Exception:
            continue

    return {
        "tannin_guard_active": tannin_active,
        "minutes_since_main_meal": minutes_since_meal,
        "last_main_meal": last_meal_key,
        "tannin_warning_message": (
            f"Guardião de Ferro: {('Almoço' if last_meal_key == 'almoco' else 'Jantar')} concluído há {minutes_since_meal} min. "
            "Evite Chá Verde/Preto por 1h (taninos reduzem absorção de ferro) — prefira uma tisana sem base!"
            if tannin_active
            else None
        ),
        "caffeine_cutoff_active": cutoff_active,
        "caffeine_cutoff_hour": cutoff_hour,
        "current_hour": current_hour,
        "all_meals_done_today": all_meals_done,
    }


def _load_logs_map(maestri_db: MaestriDB) -> dict[str, dict[str, Any]]:
    with maestri_db.connect() as conn:
        rows = conn.execute("SELECT * FROM tea_blend_logs").fetchall()
    return {r["blend_id"]: dict(r) for r in rows}


def _compute_blend_doses(
    blend_def: dict[str, Any],
    jars_map: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """
    Calcula dose real por ingrediente:
    1. Se `ingredients_spec` com `grams` explícito existe (Boss Sem Base, Alquimia IA, Lab Custom, v2): usa gramas exatas!
    2. Se `has_base == False` (79 tisanas estruturadas sem base): usa `dose_base_free_g` (escalado suavemente se trio).
    3. Se `has_base == True`: base usa `base_dose_g`, complementos usam `dose_g`.
    """
    has_base = bool(blend_def.get("has_base", True))
    base_id = blend_def.get("base_id") if has_base else None
    spec_list = blend_def.get("ingredients_spec") or []
    spec_by_id = {
        str(s.get("ingredient_id") or s.get("id") or "").upper(): s
        for s in spec_list
        if isinstance(s, dict)
    }
    ing_ids = list(blend_def["ingredient_ids"])
    trio_scale = 0.85 if (not has_base and not spec_by_id and len(ing_ids) >= 3) else 1.0

    details: list[dict[str, Any]] = []
    for idx, jar_id in enumerate(ing_ids):
        jar = jars_map.get(jar_id)
        spec_item = spec_by_id.get(jar_id)
        is_base_slot = bool(has_base and idx == 0 and jar_id == base_id)

        if jar:
            if spec_item and spec_item.get("grams") is not None and float(spec_item["grams"]) > 0:
                dose_g = float(spec_item["grams"])
            elif is_base_slot and jar.get("base_dose_g") is not None:
                dose_g = float(jar["base_dose_g"])
            elif not has_base and jar.get("dose_base_free_g") is not None:
                dose_g = round(float(jar["dose_base_free_g"]) * trio_scale, 2)
            else:
                dose_g = float(jar["dose_g"])

            cost = round((dose_g / 1000.0) * float(jar["price_per_kg"]), 4)
            rem = float(jar["remaining_g"])
            prep_step = (
                (spec_item.get("prep_step") if spec_item else None)
                or ("ferver" if (not has_base and jar["decoction_mode"] == "sim") else "abafar")
            )
            role = (
                (spec_item.get("role") if spec_item else None)
                or ("base" if is_base_slot else jar["group_type"].lower())
            )
            details.append(
                {
                    "id": jar_id,
                    "ingredient_id": jar_id,
                    "name": jar["name"],
                    "short_name": jar["short_name"],
                    "group_type": jar["group_type"],
                    "is_base": is_base_slot,
                    "role": role,
                    "prep_step": prep_step,
                    "caffeine": jar["caffeine"],
                    "temp_c": jar["temp_c"],
                    "steep_min": jar["steep_min"],
                    "decoction_mode": jar["decoction_mode"],
                    "dose_g": round(dose_g, 2),
                    "grams": round(dose_g, 2),
                    "cost": cost,
                    "remaining_g": rem,
                    "in_stock": rem >= dose_g,
                }
            )
        else:
            fallback_g = float(spec_item["grams"]) if (spec_item and spec_item.get("grams")) else (1.5 if is_base_slot else 0.5)
            details.append(
                {
                    "id": jar_id,
                    "ingredient_id": jar_id,
                    "name": SHORT_NAMES.get(jar_id, jar_id),
                    "short_name": SHORT_NAMES.get(jar_id, jar_id),
                    "group_type": "Base" if is_base_slot else "Complemento",
                    "is_base": is_base_slot,
                    "role": "base" if is_base_slot else "complemento",
                    "prep_step": "abafar",
                    "caffeine": "Zero",
                    "temp_c": 95,
                    "steep_min": 5,
                    "decoction_mode": "nao",
                    "dose_g": round(fallback_g, 2),
                    "grams": round(fallback_g, 2),
                    "cost": 0.0,
                    "remaining_g": 0.0,
                    "in_stock": False,
                }
            )
    return details


def _hydrate_card(
    blend_def: dict[str, Any],
    jars_map: dict[str, dict[str, Any]],
    logs_map: dict[str, dict[str, Any]],
    cutoff_hour: int,
    tannin_guard_active: bool = False,
) -> dict[str, Any]:
    ingredients = _compute_blend_doses(blend_def, jars_map)
    total_grams = round(sum(i["dose_g"] for i in ingredients), 2)
    cost_per_cup = round(sum(i["cost"] for i in ingredients), 4)
    in_stock = bool(ingredients) and all(i["in_stock"] for i in ingredients)

    max_caf_rank = max((CAFFEINE_ORDER.get(i["caffeine"], 0) for i in ingredients), default=0)
    caffeine = CAFFEINE_BY_RANK.get(max_caf_rank, "Zero")
    has_caffeine = max_caf_rank > 0
    has_base = bool(blend_def.get("has_base", True))
    ing_set = set(blend_def["ingredient_ids"])
    tannin_warning = bool(tannin_guard_active and (ing_set & TANNIN_RICH_JARS))

    prep_method = blend_def.get("prep_method") or "infusao"
    temp_c = int(blend_def.get("temp_c") or min((i["temp_c"] for i in ingredients), default=95))
    decoction_sec = int(blend_def.get("decoction_sec") or 0)
    steep_sec = int(blend_def.get("steep_sec") or ((ingredients[0]["steep_min"] if ingredients else 5) * 60))
    steep_min = max(1, int(round(steep_sec / 60.0)))
    water_ml = int(blend_def.get("water_ml") or 250)

    override_shift = blend_def.get("ideal_shift_override") or ""
    if override_shift:
        ideal_shift_key = override_shift
        ideal_shift = IDEAL_SHIFT_LABELS.get(override_shift, override_shift)
    elif caffeine == "Alta":
        ideal_shift_key = "manha_pre_treino"
        ideal_shift = f"Manhã / Pré-Treino (antes das {cutoff_hour:02d}h)"
    elif caffeine == "Média":
        ideal_shift_key = "manha_pre_treino"
        ideal_shift = f"Manhã / Início da Tarde (antes das {cutoff_hour:02d}h)"
    elif caffeine == "Baixa" and (ing_set & {"FRUT_COCO", "ESP_CANELA", "FRUT_MORANGO"}):
        ideal_shift_key = "anti_fome_cutting"
        ideal_shift = "Anti-Fome / Sobremesa (Cacau • Baixa Caf.)"
    elif caffeine == "Baixa":
        ideal_shift_key = "tarde_gelado"
        ideal_shift = f"Tarde (até {cutoff_hour:02d}h)"
    elif ing_set & {"FRUT_COCO", "ESP_CANELA"} and not has_base:
        ideal_shift_key = "anti_fome_cutting"
        ideal_shift = "Noite / Anti-Fome (Zero Cafeína)"
    elif ing_set & {"FLOR_CAMOMILA", "FLOR_LAVANDA", "BASE_CAPIM", "ESP_ERVADOCE"}:
        ideal_shift_key = "noite_zero"
        ideal_shift = "Noite / Relaxante (Zero Cafeína)"
    elif ing_set & {"ESP_GENGIBRE", "FRUT_LIMAO", "BASE_HORTELA"}:
        ideal_shift_key = "pos_refeicao_digestivo"
        ideal_shift = "Pós-Refeição / Digestivo (Zero Cafeína)"
    else:
        ideal_shift_key = "noite_zero"
        ideal_shift = "Qualquer Horário (Zero Cafeína)"

    log = logs_map.get(blend_def["id"])
    rating = float(log["rating"]) if (log and log.get("rating") is not None) else None
    best_score = float(log["best_score"]) if (log and log.get("best_score") is not None) else rating
    aroma = float(log["aroma"]) if (log and log.get("aroma") is not None) else None
    flavor = float(log["flavor"]) if (log and log.get("flavor") is not None) else None
    satiety = float(log["satiety"]) if (log and log.get("satiety") is not None) else None
    balance = float(log["balance"]) if (log and log.get("balance") is not None) else None
    mode = (log.get("mode") or "Quente") if log else "Quente"
    times_drunk = int(log.get("times_drunk") or 0) if log else 0
    unlocked_at = log.get("unlocked_at") if log else None
    notes = (log.get("notes") or "") if log else ""
    prep_tips = ((log.get("prep_tips") or "") if log else "") or (blend_def.get("prep_tips") or "")
    prep_guide = build_prep_specifications(
        ingredients=ingredients,
        prep_method=prep_method,
        water_ml=water_ml,
        temp_c=temp_c,
        decoction_sec=decoction_sec,
        steep_sec=steep_sec,
        custom_tips=prep_tips,
    )
    refinement_bonus = int(log.get("refinement_xp_bonus") or 0) if log else 0
    is_favorite = bool((log.get("is_favorite") if log else 0) or blend_def.get("is_favorite_def"))
    try:
        quick_tags = json.loads((log.get("quick_tags_json") or "[]") if log else "[]")
        if not isinstance(quick_tags, list):
            quick_tags = []
    except Exception:
        quick_tags = []

    unlocked = rating is not None
    rank = compute_rank(rating)
    xp_earned = compute_card_xp(blend_def["xp_rarity"], rating, times_drunk, refinement_bonus=refinement_bonus)

    base_id = blend_def.get("base_id") if has_base else None
    if base_id:
        base_jar = jars_map.get(base_id)
        base_name = base_jar["short_name"] if base_jar else SHORT_NAMES.get(base_id, base_id)
    else:
        base_name = "Sem Base"

    high_stock_score = (
        round(sum(jars_map[i]["stock_pct"] for i in blend_def["ingredient_ids"] if i in jars_map) / max(1, len(blend_def["ingredient_ids"])), 1)
    )

    return {
        "id": blend_def["id"],
        "canonical_signature": blend_def.get("canonical_signature") or compute_canonical_signature(blend_def["ingredient_ids"]),
        "name": blend_def["name"],
        "subtitle_description": blend_def.get("subtitle_description") or "",
        "architecture": blend_def.get("architecture") or ("estruturado_com_base" if has_base else "tisana_sem_base"),
        "has_base": has_base,
        "rarity": blend_def["rarity"],
        "tier_label": blend_def["tier_label"],
        "xp_rarity": blend_def["xp_rarity"],
        "base_id": base_id,
        "base_name": base_name,
        "fruit_id": blend_def.get("fruit_id"),
        "flower_id": blend_def.get("flower_id"),
        "spice_id": blend_def.get("spice_id"),
        "ingredient_ids": list(blend_def["ingredient_ids"]),
        "ingredients": ingredients,
        "total_grams": total_grams,
        "prep_method": prep_method,
        "prep_method_label": PREP_METHOD_LABELS.get(prep_method, prep_method),
        "water_ml": water_ml,
        "temp_c": temp_c,
        "decoction_sec": decoction_sec,
        "steep_sec": steep_sec,
        "steep_min": steep_min,
        "prep_tips": prep_tips,
        "prep_guide": prep_guide,
        "description": blend_def.get("description") or blend_def.get("subtitle_description") or "",
        "is_boss": bool(blend_def.get("is_boss")),
        "is_custom": bool(blend_def.get("is_custom")),
        "version": int(blend_def.get("version") or 1),
        "parent_blend_id": blend_def.get("parent_blend_id"),
        "is_favorite": is_favorite,
        "cost_per_cup": cost_per_cup,
        "cost_per_cup_brl": cost_per_cup,
        "caffeine": caffeine,
        "has_caffeine": has_caffeine,
        "ideal_shift": ideal_shift,
        "ideal_shift_key": ideal_shift_key,
        "tannin_warning": tannin_warning,
        "sommelier_affinity": blend_def["sommelier_affinity"],
        "sommelier_label": blend_def["sommelier_label"],
        "in_stock": in_stock,
        "high_stock_score": high_stock_score,
        "unlocked": unlocked,
        "rating": rating,
        "best_score": best_score,
        "latest_score": rating,
        "aroma": aroma,
        "flavor": flavor,
        "satiety": satiety,
        "balance": balance,
        "quick_tags": quick_tags,
        "mode": mode,
        "times_drunk": times_drunk,
        "cups_brewed": times_drunk,
        "unlocked_at": unlocked_at,
        "notes": notes,
        "rank": rank,
        "refinement_xp_bonus": refinement_bonus,
        "xp_earned": xp_earned,
    }


def _all_hydrated_cards(maestri_db: MaestriDB) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]], dict[str, Any]]:
    jars_map = get_tea_jars_map(maestri_db)
    logs_map = _load_logs_map(maestri_db)
    guard = get_diet_tea_guard(maestri_db)
    custom_defs = _load_custom_blends(maestri_db)
    all_defs = list(FULL_STATIC_CATALOG) + custom_defs
    cards = [
        _hydrate_card(d, jars_map, logs_map, guard["caffeine_cutoff_hour"], guard["tannin_guard_active"])
        for d in all_defs
    ]
    return cards, jars_map, guard


def _find_blend_def(maestri_db: MaestriDB, blend_id: str) -> dict[str, Any] | None:
    if blend_id in STATIC_CATALOG_MAP:
        return STATIC_CATALOG_MAP[blend_id]
    for d in _load_custom_blends(maestri_db):
        if d["id"] == blend_id:
            return d
    return None


def get_blend_by_id(maestri_db: MaestriDB, blend_id: str) -> dict[str, Any]:
    bdef = _find_blend_def(maestri_db, blend_id)
    if not bdef:
        raise KeyError(f"Blend '{blend_id}' não encontrado.")
    jars_map = get_tea_jars_map(maestri_db)
    logs_map = _load_logs_map(maestri_db)
    guard = get_diet_tea_guard(maestri_db)
    card = _hydrate_card(bdef, jars_map, logs_map, guard["caffeine_cutoff_hour"], guard["tannin_guard_active"])
    card["tasting_history"] = list_tasting_logs(maestri_db, blend_id=blend_id, limit=15)
    return card


def list_tasting_logs(
    maestri_db: MaestriDB,
    blend_id: str | None = None,
    limit: int = 30,
) -> list[dict[str, Any]]:
    with maestri_db.connect() as conn:
        if blend_id:
            rows = conn.execute(
                "SELECT * FROM tea_tasting_logs WHERE blend_id = ? ORDER BY brewed_at DESC, id DESC LIMIT ?",
                (blend_id, int(limit)),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM tea_tasting_logs ORDER BY brewed_at DESC, id DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        d = dict(r)
        try:
            d["quick_tags"] = json.loads(d.pop("quick_tags_json", "[]") or "[]")
        except Exception:
            d["quick_tags"] = []
        d["used_decoction"] = bool(d.get("used_decoction"))
        out.append(d)
    return out


# ---------- Rate & Drink Actions (with Exact Stock Deduction, Tasting History & Refinement XP) ----------


def _deduct_jars_for_blend(
    conn: Any,
    blend_def: dict[str, Any],
    jars_map: dict[str, dict[str, Any]],
    cups: int,
    volume_ml: int = 250,
    infusion_number: int = 1,
    prep_style: str = "infusao",
) -> list[dict[str, Any]]:
    # 2ª Infusão (re-infusão): 0g extra debitado dos potinhos!
    if int(infusion_number or 1) >= 2:
        return []
    vol = max(100, min(2000, int(volume_ml or 250)))
    vol_factor = vol / 250.0
    style_factor = 1.35 if str(prep_style or "").strip().lower() == "flash_brew" else 1.0
    total_mult = float(cups) * vol_factor * style_factor

    doses = _compute_blend_doses(blend_def, jars_map)
    deducted: list[dict[str, Any]] = []
    for d in doses:
        jar_id = d["id"]
        if jar_id not in jars_map:
            continue
        used_g = round(float(d["dose_g"]) * total_mult, 4)
        conn.execute(
            "UPDATE tea_jars SET consumed_g = consumed_g + ? WHERE id = ?",
            (used_g, jar_id),
        )
        deducted.append({"jar_id": jar_id, "name": d["name"], "deducted_g": used_g})
    return deducted


def toggle_favorite_blend(maestri_db: MaestriDB, blend_id: str, is_favorite: bool) -> dict[str, Any]:
    bdef = _find_blend_def(maestri_db, blend_id)
    if not bdef:
        raise KeyError(f"Blend '{blend_id}' não encontrado.")
    now = _now_iso()
    fav_int = 1 if is_favorite else 0
    with maestri_db.connect() as conn:
        cur = conn.execute("SELECT blend_id FROM tea_blend_logs WHERE blend_id = ?", (blend_id,)).fetchone()
        if cur:
            conn.execute(
                "UPDATE tea_blend_logs SET is_favorite = ?, updated_at = ? WHERE blend_id = ?",
                (fav_int, now, blend_id),
            )
        else:
            conn.execute(
                """
                INSERT INTO tea_blend_logs (
                    blend_id, rating, mode, times_drunk, is_favorite, notes, updated_at
                ) VALUES (?, NULL, 'Quente', 0, ?, '', ?)
                """,
                (blend_id, fav_int, now),
            )
        conn.execute("UPDATE tea_custom_blends SET is_favorite = ? WHERE id = ?", (fav_int, blend_id))
    return get_blend_by_id(maestri_db, blend_id)


def rate_blend(
    maestri_db: MaestriDB,
    blend_id: str,
    rating: float,
    aroma: float | None = None,
    flavor: float | None = None,
    satiety: float | None = None,
    balance: float | None = None,
    mode: str = "Quente",
    notes: str | None = None,
    quick_tags: list[str] | None = None,
    used_decoction: bool | None = None,
    actual_temp_c: int | None = None,
    actual_steep_sec: int | None = None,
    is_favorite: bool | None = None,
    log_cup: bool = True,
    volume_ml: int = 250,
    infusion_number: int = 1,
    prep_style: str | None = None,
    body_score: float | None = None,
    sweetness_score: float | None = None,
    acidity_score: float | None = None,
    bitterness_score: float | None = None,
) -> dict[str, Any]:
    bdef = _find_blend_def(maestri_db, blend_id)
    if not bdef:
        raise KeyError(f"Blend '{blend_id}' não encontrado.")

    r_val = float(rating)
    if not (0.0 <= r_val <= 10.0):
        raise ValueError("Nota Geral deve estar entre 0 e 10.")
    for field_name, fval in (
        ("aroma", aroma),
        ("flavor", flavor),
        ("satiety", satiety),
        ("balance", balance),
        ("body_score", body_score),
        ("sweetness_score", sweetness_score),
        ("acidity_score", acidity_score),
        ("bitterness_score", bitterness_score),
    ):
        if fval is not None and not (0.0 <= float(fval) <= 10.0):
            raise ValueError(f"{field_name} deve estar entre 0 e 10.")
    mode_clean = (mode or "Quente").strip()
    if mode_clean not in VALID_MODES:
        raise ValueError(f"Modo inválido: '{mode_clean}'. Use {sorted(VALID_MODES)}.")

    vol_clean = max(100, min(2000, int(volume_ml or 250)))
    inf_num = max(1, min(10, int(infusion_number or 1)))
    p_style = (str(prep_style or "").strip().lower() or str(bdef.get("prep_method") or "infusao"))
    if p_style not in ("infusao", "decoccao_leve", "infusao_dupla", "flash_brew", "cold_brew"):
        p_style = "infusao"

    before_ov = get_chadex_overview(maestri_db)
    before_unlocked_badges = {b["id"] for b in before_ov["badges"] if b["unlocked"]}
    before_xp = int(before_ov["profile"]["xp_total"])

    jars_map = get_tea_jars_map(maestri_db)
    now = _now_iso()
    deducted: list[dict[str, Any]] = []
    tags_clean = [str(t).strip() for t in (quick_tags or []) if str(t).strip()][:10]
    decoction_flag = (
        bool(used_decoction)
        if used_decoction is not None
        else (bdef.get("prep_method") in ("decoccao_leve", "infusao_dupla"))
    )
    version_tested = int(bdef.get("version") or 1)
    refinement_bonus_awarded = 0

    with maestri_db.connect() as conn:
        cur = conn.execute(
            "SELECT * FROM tea_blend_logs WHERE blend_id = ?", (blend_id,)
        ).fetchone()
        prev_times = int(cur["times_drunk"]) if cur else 0
        prev_unlocked = cur["unlocked_at"] if cur else None
        prev_rating = float(cur["rating"]) if (cur and cur["rating"] is not None) else None
        prev_best = float(cur["best_score"]) if (cur and cur["best_score"] is not None) else prev_rating
        prev_aroma = cur["aroma"] if cur else None
        prev_flavor = cur["flavor"] if cur else None
        prev_satiety = cur["satiety"] if cur else None
        prev_balance = cur["balance"] if cur else None
        prev_notes = cur["notes"] if cur else ""
        prev_fav = int(cur["is_favorite"] or 0) if cur else 0
        prev_ref_bonus = int(cur["refinement_xp_bonus"] or 0) if cur else 0

        # Verifica bônus de Refinamento (+40 XP) se v2+ superou parent v1 em >= +1.0 ou se re-avaliação melhorou >= +1.0
        new_ref_bonus = prev_ref_bonus
        parent_id = bdef.get("parent_blend_id")
        if new_ref_bonus == 0:
            if parent_id:
                prow = conn.execute(
                    "SELECT rating, best_score FROM tea_blend_logs WHERE blend_id = ?",
                    (parent_id,),
                ).fetchone()
                if prow and prow["rating"] is not None:
                    base_score = float(prow["rating"])
                    if r_val >= base_score + 1.0:
                        new_ref_bonus = 40
                        refinement_bonus_awarded = 40
            elif prev_rating is not None and r_val >= prev_rating + 1.0:
                new_ref_bonus = 40
                refinement_bonus_awarded = 40

        should_deduct = bool(log_cup)
        new_times = prev_times + 1 if should_deduct else prev_times
        new_unlocked = prev_unlocked or now
        new_best = max(r_val, prev_best) if prev_best is not None else r_val
        new_aroma = float(aroma) if aroma is not None else prev_aroma
        new_flavor = float(flavor) if flavor is not None else prev_flavor
        new_satiety = float(satiety) if satiety is not None else prev_satiety
        new_balance = float(balance) if balance is not None else prev_balance
        new_notes = str(notes) if notes is not None else prev_notes
        new_fav = (1 if is_favorite else 0) if is_favorite is not None else prev_fav
        tags_json = json.dumps(tags_clean, ensure_ascii=False) if quick_tags is not None else (cur["quick_tags_json"] if cur else "[]")

        conn.execute(
            """
            INSERT INTO tea_blend_logs (
                blend_id, rating, best_score, aroma, flavor, satiety, balance, mode,
                times_drunk, unlocked_at, notes, quick_tags_json, is_favorite,
                refinement_xp_bonus, version_tested, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(blend_id) DO UPDATE SET
                rating = excluded.rating,
                best_score = excluded.best_score,
                aroma = excluded.aroma,
                flavor = excluded.flavor,
                satiety = excluded.satiety,
                balance = excluded.balance,
                mode = excluded.mode,
                times_drunk = excluded.times_drunk,
                unlocked_at = excluded.unlocked_at,
                notes = excluded.notes,
                quick_tags_json = excluded.quick_tags_json,
                is_favorite = excluded.is_favorite,
                refinement_xp_bonus = excluded.refinement_xp_bonus,
                version_tested = excluded.version_tested,
                updated_at = excluded.updated_at
            """,
            (
                blend_id,
                round(r_val, 2),
                round(new_best, 2),
                round(new_aroma, 2) if new_aroma is not None else None,
                round(new_flavor, 2) if new_flavor is not None else None,
                round(new_satiety, 2) if new_satiety is not None else None,
                round(new_balance, 2) if new_balance is not None else None,
                mode_clean,
                new_times,
                new_unlocked,
                new_notes,
                tags_json,
                new_fav,
                new_ref_bonus,
                version_tested,
                now,
            ),
        )

        # Grava histórico de degustação (TeaTastingLog)
        conn.execute(
            """
            INSERT INTO tea_tasting_logs (
                blend_id, version_tested, brewed_at, served_mode,
                actual_temp_c, actual_steep_sec, used_decoction,
                overall_score, aroma_score, flavor_score, satiety_score, balance_score,
                quick_tags_json, notes, xp_awarded,
                volume_ml, infusion_number, prep_style,
                body_score, sweetness_score, acidity_score, bitterness_score
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                blend_id,
                version_tested,
                now,
                mode_clean,
                actual_temp_c if actual_temp_c is not None else int(bdef.get("temp_c") or 95),
                actual_steep_sec if actual_steep_sec is not None else int(bdef.get("steep_sec") or 300),
                1 if decoction_flag else 0,
                round(r_val, 2),
                round(new_aroma, 2) if new_aroma is not None else None,
                round(new_flavor, 2) if new_flavor is not None else None,
                round(new_satiety, 2) if new_satiety is not None else None,
                round(new_balance, 2) if new_balance is not None else None,
                json.dumps(tags_clean, ensure_ascii=False),
                new_notes,
                refinement_bonus_awarded,
                vol_clean,
                inf_num,
                p_style,
                round(float(body_score), 2) if body_score is not None else None,
                round(float(sweetness_score), 2) if sweetness_score is not None else None,
                round(float(acidity_score), 2) if acidity_score is not None else None,
                round(float(bitterness_score), 2) if bitterness_score is not None else None,
            ),
        )

        if should_deduct:
            deducted = _deduct_jars_for_blend(
                conn,
                bdef,
                jars_map,
                cups=1,
                volume_ml=vol_clean,
                infusion_number=inf_num,
                prep_style=p_style,
            )

    sync_quests_progress(maestri_db)
    after_ov = get_chadex_overview(maestri_db)
    new_badges = [b for b in after_ov["badges"] if b["unlocked"] and b["id"] not in before_unlocked_badges]
    xp_delta = max(0, int(after_ov["profile"]["xp_total"]) - before_xp)
    card = get_blend_by_id(maestri_db, blend_id)

    return {
        "blend": card,
        "stock_deducted": deducted,
        "xp_delta": xp_delta,
        "refinement_bonus_awarded": refinement_bonus_awarded,
        "newly_unlocked_badges": new_badges,
    }


def drink_blend(
    maestri_db: MaestriDB,
    blend_id: str,
    cups: int = 1,
    used_decoction: bool | None = None,
    served_mode: str = "Quente",
    volume_ml: int = 250,
    infusion_number: int = 1,
    prep_style: str | None = None,
) -> dict[str, Any]:
    bdef = _find_blend_def(maestri_db, blend_id)
    if not bdef:
        raise KeyError(f"Blend '{blend_id}' não encontrado.")
    c = int(cups)
    if c < 1 or c > 50:
        raise ValueError("Número de xícaras deve estar entre 1 e 50.")

    vol_clean = max(100, min(2000, int(volume_ml or 250)))
    inf_num = max(1, min(10, int(infusion_number or 1)))
    p_style = (str(prep_style or "").strip().lower() or str(bdef.get("prep_method") or "infusao"))
    if p_style not in ("infusao", "decoccao_leve", "infusao_dupla", "flash_brew", "cold_brew"):
        p_style = "infusao"

    jars_map = get_tea_jars_map(maestri_db)
    now = _now_iso()
    decoction_flag = (
        bool(used_decoction)
        if used_decoction is not None
        else (p_style in ("decoccao_leve", "infusao_dupla"))
    )

    with maestri_db.connect() as conn:
        cur = conn.execute(
            "SELECT * FROM tea_blend_logs WHERE blend_id = ?", (blend_id,)
        ).fetchone()
        if cur:
            new_times = int(cur["times_drunk"] or 0) + c
            conn.execute(
                "UPDATE tea_blend_logs SET times_drunk = ?, updated_at = ? WHERE blend_id = ?",
                (new_times, now, blend_id),
            )
        else:
            conn.execute(
                """
                INSERT INTO tea_blend_logs (
                    blend_id, rating, aroma, flavor, satiety, mode,
                    times_drunk, unlocked_at, notes, updated_at
                ) VALUES (?, NULL, NULL, NULL, NULL, ?, ?, NULL, '', ?)
                """,
                (blend_id, served_mode if served_mode in VALID_MODES else "Quente", c, now),
            )
        for _ in range(min(c, 5)):
            conn.execute(
                """
                INSERT INTO tea_tasting_logs (
                    blend_id, version_tested, brewed_at, served_mode,
                    actual_temp_c, actual_steep_sec, used_decoction,
                    notes, xp_awarded, volume_ml, infusion_number, prep_style
                ) VALUES (?, ?, ?, ?, ?, ?, ?, '', 5, ?, ?, ?)
                """,
                (
                    blend_id,
                    int(bdef.get("version") or 1),
                    now,
                    served_mode if served_mode in VALID_MODES else "Quente",
                    int(bdef.get("temp_c") or 95),
                    int(bdef.get("steep_sec") or 300),
                    1 if decoction_flag else 0,
                    vol_clean,
                    inf_num,
                    p_style,
                ),
            )
        deducted = _deduct_jars_for_blend(
            conn,
            bdef,
            jars_map,
            cups=c,
            volume_ml=vol_clean,
            infusion_number=inf_num,
            prep_style=p_style,
        )

    sync_quests_progress(maestri_db)
    card = get_blend_by_id(maestri_db, blend_id)
    return {
        "blend": card,
        "cups_added": c,
        "volume_ml": vol_clean,
        "infusion_number": inf_num,
        "prep_style": p_style,
        "stock_deducted": deducted,
    }


# ---------- Dynamic Quests (TeaQuest) ----------


def _current_week_key() -> str:
    now = _now_dt()
    iso_year, iso_week, _ = now.isocalendar()
    return f"{iso_year}-W{iso_week:02d}"


def ensure_default_weekly_quests(maestri_db: MaestriDB) -> list[dict[str, Any]]:
    """Garante 1 missão rápida diária (+35 XP) e 3 missões semanais ativas (+100 XP)."""
    wk = _current_week_key()
    now = _now_dt()
    today_key = now.strftime("%Y-%m-%d")
    daily_id = f"QST-DAY-{today_key}"
    daily_expires = now.replace(hour=23, minute=59, second=59).isoformat(timespec="seconds")
    days_until_sun = 6 - now.weekday()
    expires = (now + timedelta(days=max(1, days_until_sun))).replace(hour=23, minute=59, second=59).isoformat(timespec="seconds")
    now_iso = now.isoformat(timespec="seconds")

    with maestri_db.connect() as conn:
        # Expira missões diárias de dias anteriores ainda ativas e garante a de hoje
        conn.execute(
            "UPDATE tea_quests SET status = 'expirada' WHERE quest_type = 'diaria' AND status = 'ativa' AND id != ?",
            (daily_id,),
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO tea_quests (
                id, title, description, quest_type, criteria_json,
                progress, target, xp_reward, status, expires_at, created_at, completed_at
            ) VALUES (?, ?, ?, 'diaria', ?, 0, 1, 35, 'ativa', ?, ?, NULL)
            """,
            (
                daily_id,
                "Ritual Diário (+35 XP)",
                "Prepare e registre pelo menos 1 xícara hoje para manter seu streak ativo.",
                json.dumps({"metric": "cups_today", "target": 1}),
                daily_expires,
                now_iso,
            ),
        )

        active_weekly = conn.execute(
            "SELECT * FROM tea_quests WHERE status = 'ativa' AND quest_type = 'semanal' ORDER BY created_at DESC"
        ).fetchall()
        if not active_weekly:
            defaults = [
                (
                    f"QST-{wk}-SB",
                    "Tisana Pura Sem Base",
                    "Prepare e avalie 2 blends sem base (frutas + especiarias/flores) nesta semana.",
                    "semanal",
                    json.dumps({"metric": "base_free_unlocked_week", "target": 2}),
                    0,
                    2,
                    100,
                    "ativa",
                    expires,
                    now_iso,
                    None,
                ),
                (
                    f"QST-{wk}-REF",
                    "Refinamento Técnico (v1 → v2)",
                    "Refine 1 blend já avaliado (ou ajuste preparo/gramas) melhorando a nota em +1,0 ponto.",
                    "semanal",
                    json.dumps({"metric": "refinements_count", "target": 1}),
                    0,
                    1,
                    100,
                    "ativa",
                    expires,
                    now_iso,
                    None,
                ),
                (
                    f"QST-{wk}-DEC",
                    "Ritual de Decocção & Estoque Alto",
                    "Prepare 3 xícaras (priorizando decocção leve ou potinhos com estoque acima de 65%).",
                    "semanal",
                    json.dumps({"metric": "cups_week", "target": 3}),
                    0,
                    3,
                    100,
                    "ativa",
                    expires,
                    now_iso,
                    None,
                ),
            ]
            for q in defaults:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO tea_quests (
                        id, title, description, quest_type, criteria_json,
                        progress, target, xp_reward, status, expires_at, created_at, completed_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    q,
                )
        rows = conn.execute(
            "SELECT * FROM tea_quests WHERE status IN ('ativa', 'concluida') ORDER BY CASE WHEN quest_type='diaria' THEN 0 ELSE 1 END, status ASC, created_at DESC LIMIT 12"
        ).fetchall()
    return [dict(r) for r in rows]


def save_generated_quests(maestri_db: MaestriDB, quests: list[dict[str, Any]]) -> list[dict[str, Any]]:
    now = _now_dt()
    expires = (now + timedelta(days=7)).replace(hour=23, minute=59, second=59).isoformat(timespec="seconds")
    now_iso = now.isoformat(timespec="seconds")
    with maestri_db.connect() as conn:
        # Expira antigas ativas semanais para substituir pelo novo conjunto
        conn.execute("UPDATE tea_quests SET status = 'expirada' WHERE status = 'ativa' AND quest_type = 'semanal'")
        for idx, q in enumerate(quests[:5], start=1):
            qid = str(q.get("id") or f"QST-{_current_week_key()}-AI-{idx}-{random.randint(10,99)}")
            conn.execute(
                """
                INSERT OR REPLACE INTO tea_quests (
                    id, title, description, quest_type, criteria_json,
                    progress, target, xp_reward, status, expires_at, created_at, completed_at
                ) VALUES (?, ?, ?, ?, ?, 0, ?, ?, 'ativa', ?, ?, NULL)
                """,
                (
                    qid,
                    str(q.get("title") or "Missão Alquímica")[:120],
                    str(q.get("description") or "")[:300],
                    str(q.get("quest_type") or "semanal"),
                    json.dumps(q.get("criteria") or {"metric": "cups_week"}, ensure_ascii=False),
                    max(1, int(q.get("target") or 1)),
                    max(25, int(q.get("xp_reward") or 100)),
                    expires,
                    now_iso,
                ),
            )
    return sync_quests_progress(maestri_db)


def sync_quests_progress(maestri_db: MaestriDB) -> list[dict[str, Any]]:
    """Recalcula progresso local de todas as TeaQuests ativas de forma determinística."""
    ensure_default_weekly_quests(maestri_db)
    now = _now_dt()
    week_ago = (now - timedelta(days=7)).isoformat(timespec="seconds")
    cards, _, _ = _all_hydrated_cards(maestri_db)
    tasting_logs = list_tasting_logs(maestri_db, limit=300)

    week_logs = [lg for lg in tasting_logs if str(lg.get("brewed_at") or "") >= week_ago]
    today_prefix = now.strftime("%Y-%m-%d")
    cups_today = sum(1 for lg in tasting_logs if str(lg.get("brewed_at") or "").startswith(today_prefix))
    base_free_unlocked_week = sum(
        1 for c in cards if c["unlocked"] and not c["has_base"] and str(c.get("unlocked_at") or "") >= week_ago
    )
    ai_unlocked = sum(1 for c in cards if c["unlocked"] and c["architecture"] == "alquimia_ia")
    refinements_count = sum(1 for c in cards if c.get("refinement_xp_bonus", 0) > 0)
    decoction_week = sum(1 for lg in week_logs if lg.get("used_decoction"))
    cups_week = len(week_logs)
    unlocked_week = sum(1 for c in cards if c["unlocked"] and str(c.get("unlocked_at") or "") >= week_ago)

    metrics = {
        "cups_today": cups_today,
        "base_free_unlocked_week": base_free_unlocked_week,
        "base_free_unlocked_total": sum(1 for c in cards if c["unlocked"] and not c["has_base"]),
        "refinements_count": refinements_count,
        "decoction_week": decoction_week,
        "cups_week": cups_week,
        "unlocked_week": unlocked_week,
        "ai_unlocked": ai_unlocked,
    }

    now_iso = now.isoformat(timespec="seconds")
    with maestri_db.connect() as conn:
        rows = conn.execute("SELECT * FROM tea_quests ORDER BY status ASC, created_at DESC LIMIT 12").fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            d = dict(r)
            try:
                crit = json.loads(d.get("criteria_json") or "{}")
            except Exception:
                crit = {}
            metric_key = str(crit.get("metric") or "cups_week")
            target = max(1, int(d.get("target") or 1))
            if d["status"] == "ativa":
                prog = int(metrics.get(metric_key, cups_week))
                new_status = "concluida" if prog >= target else "ativa"
                comp_at = now_iso if new_status == "concluida" else None
                if prog != d["progress"] or new_status != d["status"]:
                    conn.execute(
                        "UPDATE tea_quests SET progress = ?, status = ?, completed_at = COALESCE(completed_at, ?) WHERE id = ?",
                        (min(prog, target), new_status, comp_at, d["id"]),
                    )
                    d["progress"] = min(prog, target)
                    d["status"] = new_status
                    d["completed_at"] = comp_at or d.get("completed_at")
            d["criteria"] = crit
            d["pct"] = round(min(100.0, (int(d["progress"]) / target) * 100.0), 1)
            out.append(d)
    return out


# ---------- Jar Mastery, 18 Badges, Palate Radar & Economy ----------


def compute_jar_mastery(
    jars: list[dict[str, Any]],
    unlocked_cards: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """
    Maestria Individual dos 19 Potinhos:
      Nv 1 Curioso (1+ blend) -> Nv 2 Familiar (5+) ->
      Nv 3 Especialista (12+) -> Nv 4 Mestre do Ingrediente (25+ e média >= 7.5)
    """
    out: list[dict[str, Any]] = []
    for j in jars:
        jid = j["id"]
        matching = [c for c in unlocked_cards if jid in c["ingredient_ids"]]
        n = len(matching)
        ratings = [c["rating"] for c in matching if c["rating"] is not None]
        avg_r = round(sum(ratings) / len(ratings), 2) if ratings else None

        if n >= 25 and (avg_r or 0.0) >= 7.5:
            lvl, lbl, next_target = 4, "Mestre do Ingrediente", 25
        elif n >= 12:
            lvl, lbl, next_target = 3, "Especialista", 25
        elif n >= 5:
            lvl, lbl, next_target = 2, "Familiar", 12
        elif n >= 1:
            lvl, lbl, next_target = 1, "Curioso", 5
        else:
            lvl, lbl, next_target = 0, "Inexplorado", 1

        pct = round(min(100.0, (n / max(1, next_target)) * 100.0), 1)
        out.append(
            {
                **j,
                "mastery_level": lvl,
                "mastery_label": lbl,
                "blends_unlocked": n,
                "avg_rating": avg_r,
                "next_mastery_target": next_target,
                "mastery_pct": pct,
            }
        )
    return out


def compute_economy_stats(cards: list[dict[str, Any]]) -> dict[str, Any]:
    total_cups = sum(int(c["times_drunk"] or 0) for c in cards)
    real_cost = round(sum(int(c["times_drunk"] or 0) * float(c["cost_per_cup"] or 0.0) for c in cards), 2)
    commercial_cost = round(total_cups * COMMERCIAL_CUP_BENCHMARK_BRL, 2)
    saved_brl = round(max(0.0, commercial_cost - real_cost), 2)
    avg_cost = round(real_cost / total_cups, 2) if total_cups > 0 else 0.0
    return {
        "total_cups": total_cups,
        "real_cost_brl": real_cost,
        "commercial_equivalent_brl": commercial_cost,
        "saved_brl": saved_brl,
        "avg_cost_per_cup_brl": avg_cost,
        "benchmark_cup_brl": COMMERCIAL_CUP_BENCHMARK_BRL,
    }


def compute_badges(
    unlocked_cards: list[dict[str, Any]],
    all_cards: list[dict[str, Any]] | None = None,
    tasting_logs: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """
    18 Conquistas Automáticas (12 clássicas + 6 CháDex 2.0):
      1-12: originais preservadas
      13. Alquimista Sem Base (5 sem base)
      14. Mestre das Tisanas Puras (15 sem base com média >= 8.0)
      15. Mestre da Decocção (10 preparos com decocção)
      16. Cientista do Sabor (3 refinamentos v1->v2 com +1.0)
      17. Chef de Alquimia IA (5 receitas da IA aprovadas >= 8.0)
      18. Economista do Granel (R$ 100 economizados vs R$ 3,50/xíc)
    """
    cards_all = all_cards if all_cards is not None else unlocked_cards
    logs = tasting_logs if tasting_logs is not None else []

    n_unlocked = len(unlocked_cards)
    bases_hit = {c["base_id"] for c in unlocked_cards if c.get("base_id") in CATALOG_BASES}
    s_plus_count = sum(1 for c in unlocked_cards if c["rating"] is not None and c["rating"] >= 9.5)
    epic_count = sum(1 for c in unlocked_cards if _norm_text(c["rarity"]) == "epico")
    zero_caf_count = sum(1 for c in unlocked_cards if not c["has_caffeine"])
    with_caf_count = sum(1 for c in unlocked_cards if c["has_caffeine"])
    iced_count = sum(1 for c in unlocked_cards if c["mode"] in ("Gelado", "Ambos"))
    satiety_9_count = sum(1 for c in unlocked_cards if c["satiety"] is not None and c["satiety"] >= 9.0)
    lavender_7_count = sum(
        1
        for c in unlocked_cards
        if "FLOR_LAVANDA" in c["ingredient_ids"] and c["rating"] is not None and c["rating"] >= 7.0
    )

    # 6 novas conquistas CháDex 2.0
    base_free_unlocked = [c for c in unlocked_cards if not c.get("has_base", True)]
    base_free_count = len(base_free_unlocked)
    base_free_avg = (
        sum(c["rating"] for c in base_free_unlocked if c["rating"] is not None) / base_free_count
        if base_free_count > 0
        else 0.0
    )
    base_free_master_prog = base_free_count if base_free_avg >= 8.0 else min(base_free_count, 14)

    decoction_from_logs = sum(1 for lg in logs if lg.get("used_decoction"))
    decoction_from_cards = sum(
        int(c["times_drunk"] or 0)
        for c in cards_all
        if c.get("prep_method") in ("decoccao_leve", "infusao_dupla")
    )
    decoction_count = max(decoction_from_logs, decoction_from_cards)

    refinement_count = sum(1 for c in unlocked_cards if int(c.get("refinement_xp_bonus") or 0) > 0)
    ai_approved_count = sum(
        1
        for c in unlocked_cards
        if c.get("architecture") == "alquimia_ia" and c["rating"] is not None and c["rating"] >= 8.0
    )
    economy = compute_economy_stats(cards_all)
    saved_int = int(round(economy["saved_brl"]))

    specs = [
        ("primeira_xicara", "Primeira Xícara", "Bronze", "🍵", "Desbloqueie 1 blend no CháDex", n_unlocked, 1),
        ("explorador_granel", "Explorador do Granel", "Bronze", "🧭", "Desbloqueie 10 blends no CháDex", n_unlocked, 10),
        ("alquimista_50", "Alquimista das 50", "Prata", "⚗️", "Desbloqueie 50 blends no CháDex", n_unlocked, 50),
        ("centuriao_cha", "Centurião do Chá", "Ouro", "🏛️", "Desbloqueie 100 blends no CháDex", n_unlocked, 100),
        ("mestre_7_reinos", "Mestre dos 7 Reinos", "Prata", "🗺️", "Desbloqueie ao menos 1 blend de cada uma das 7 bases", len(bases_hit), 7),
        ("cacador_obra_prima", "Caçador de Obra-Prima", "Ouro", "💎", "Encontre 1 blend Rank S+ (nota ≥ 9,5)", s_plus_count, 1),
        ("quarteto_fantastico", "Quarteto Fantástico", "Prata", "✨", "Desbloqueie 10 blends Épicos (Quartetos)", epic_count, 10),
        ("mestre_zen_noturno", "Mestre Zen Noturno", "Prata", "🌙", "Desbloqueie 15 blends Zero Cafeína", zero_caf_count, 15),
        ("combustivel_pre_treino", "Combustível Pré-Treino", "Prata", "⚡", "Desbloqueie 15 blends Com Cafeína", with_caf_count, 15),
        ("barista_cha_gelado", "Barista do Chá Gelado", "Prata", "🧊", "Desbloqueie 10 blends no modo Gelado ou Ambos", iced_count, 10),
        ("anti_fome_cutting", "Anti-Fome no Cutting", "Ouro", "🛡️", "Avalie 5 blends com Saciedade ≥ 9,0", satiety_9_count, 5),
        ("domador_lavanda", "Domador da Lavanda", "Prata", "🪻", "Avalie 5 blends com Lavanda e Nota ≥ 7,0", lavender_7_count, 5),
        # 6 Novas CháDex 2.0
        ("alquimista_sem_base", "Alquimista Sem Base", "Prata", "🧪", "Desbloqueie 5 blends sem base (tisanas puras)", base_free_count, 5),
        ("mestre_tisanas_puras", "Mestre das Tisanas Puras", "Ouro", "👑", "Desbloqueie 15 blends sem base com média ≥ 8,0", base_free_master_prog, 15),
        ("mestre_decoccao", "Mestre da Decocção", "Prata", "🔥", "Prepare 10 chás usando método de decocção", decoction_count, 10),
        ("cientista_sabor", "Cientista do Sabor", "Ouro", "🔬", "Refine 3 blends (v1 → v2) elevando a nota em ≥ +1,0", refinement_count, 3),
        ("chef_alquimia_ia", "Chef de Alquimia IA", "Prata", "🏹", "Aprove (nota ≥ 8,0) 5 receitas inéditas da Quíron AI", ai_approved_count, 5),
        ("economista_granel", "Economista do Granel", "Ouro", "💰", "Economize R$ 100,00 vs chás comerciais (R$ 3,50/xíc)", saved_int, 100),
    ]

    badges: list[dict[str, Any]] = []
    for bid, name, tier, icon, desc, prog, target in specs:
        clamped = min(prog, target)
        badges.append(
            {
                "id": bid,
                "name": name,
                "tier": tier,
                "icon": icon,
                "description": desc,
                "secret": False,
                "unlocked": prog >= target,
                "progress": prog,
                "target": target,
                "pct": round((clamped / target) * 100.0, 1) if target > 0 else 100.0,
            }
        )
    # 6 Conquistas Secretas (total 24 badges)
    badges.extend(compute_secret_badges(cards_all, logs))
    return badges


def get_palate_analytics(
    maestri_db: MaestriDB,
    cards: list[dict[str, Any]] | None = None,
    jars: list[dict[str, Any]] | None = None,
    tasting_logs: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Radar do Paladar & Estatísticas Analíticas do CháDex 2.0."""
    if cards is None or jars is None:
        cards, jars_map, _ = _all_hydrated_cards(maestri_db)
        jars = list(jars_map.values())
    if tasting_logs is None:
        tasting_logs = list_tasting_logs(maestri_db, limit=500)

    unlocked = [c for c in cards if c["unlocked"]]
    jar_mastery = compute_jar_mastery(jars, unlocked)

    rated_jars = [j for j in jar_mastery if j["blends_unlocked"] > 0 and j["avg_rating"] is not None]
    top_ingredients = sorted(rated_jars, key=lambda j: (-j["avg_rating"], -j["blends_unlocked"]))[:6]
    critical_ingredients = sorted(rated_jars, key=lambda j: (j["avg_rating"], -j["blends_unlocked"]))[:4]

    # Descobertas nos últimos 7 dias
    week_ago = (_now_dt() - timedelta(days=7)).isoformat(timespec="seconds")
    discoveries_7d = sum(1 for c in unlocked if str(c.get("unlocked_at") or "") >= week_ago)

    # Mapa de calor por hora (0..23)
    hourly_map: dict[int, int] = {h: 0 for h in range(24)}
    tag_counts: dict[str, int] = {}
    for lg in tasting_logs:
        ts = str(lg.get("brewed_at") or "")
        try:
            dt = datetime.fromisoformat(ts)
            hourly_map[dt.hour] = hourly_map.get(dt.hour, 0) + 1
        except Exception:
            pass
        for t in (lg.get("quick_tags") or []):
            tag_counts[t] = tag_counts.get(t, 0) + 1

    hourly_heatmap = [{"hour": h, "cups": hourly_map[h]} for h in range(24)]
    top_tags = [
        {"tag": k, "count": v}
        for k, v in sorted(tag_counts.items(), key=lambda kv: -kv[1])[:8]
    ]

    low_stock_jars = [j for j in jar_mastery if j["remaining_g"] < j["low_stock_alert_g"]]
    high_stock_jars = sorted(jar_mastery, key=lambda j: (-j["stock_pct"], -j["remaining_g"]))[:6]
    economy = compute_economy_stats(cards)

    return {
        "economy": economy,
        "discoveries_7d": discoveries_7d,
        "total_tasting_logs": len(tasting_logs),
        "top_ingredients": top_ingredients,
        "critical_ingredients": critical_ingredients,
        "jar_mastery": jar_mastery,
        "low_stock_jars": low_stock_jars,
        "high_stock_jars": high_stock_jars,
        "hourly_heatmap": hourly_heatmap,
        "top_quick_tags": top_tags,
        "quick_tasting_tags_catalog": list(QUICK_TASTING_TAGS),
    }


def get_chadex_overview(maestri_db: MaestriDB) -> dict[str, Any]:
    cards, jars_map, guard = _all_hydrated_cards(maestri_db)
    tasting_logs = list_tasting_logs(maestri_db, limit=500)
    quests = sync_quests_progress(maestri_db) if False else _read_quests_readonly(maestri_db)

    catalog_base_cards = [c for c in cards if c["architecture"] == "estruturado_com_base"]
    catalog_bf_cards = [c for c in cards if c["architecture"] == "tisana_sem_base"]
    catalog_cards = catalog_base_cards + catalog_bf_cards
    boss_cards = [c for c in cards if c["is_boss"]]
    custom_cards = [c for c in cards if c["is_custom"]]
    ai_cards = [c for c in cards if c["architecture"] == "alquimia_ia"]

    unlocked_cards = [c for c in cards if c["unlocked"]]
    unlocked_catalog = [c for c in catalog_cards if c["unlocked"]]
    unlocked_bf = [c for c in unlocked_cards if not c["has_base"]]
    boss_unlocked = sum(1 for c in boss_cards if c["unlocked"])
    custom_unlocked = sum(1 for c in custom_cards if c["unlocked"])

    quest_xp = sum(int(q.get("xp_reward") or 0) for q in quests if q.get("status") == "concluida")
    xp_total = sum(c["xp_earned"] for c in unlocked_cards) + quest_xp
    cups_total = sum(c["times_drunk"] for c in cards)
    level_info = compute_level_and_title(xp_total)
    economy = compute_economy_stats(cards)

    profile = {
        **level_info,
        "unlocked_count": len(unlocked_cards),
        "unlocked_catalog_count": len(unlocked_catalog),
        "total_catalog": len(catalog_cards),          # 1.119 (1.040 com base + 79 sem base)
        "total_base_catalog": len(catalog_base_cards),  # 1.040
        "total_base_free_catalog": len(catalog_bf_cards),  # 79
        "base_free_unlocked": len(unlocked_bf),
        "boss_unlocked": boss_unlocked,
        "total_boss": len(boss_cards),                # 10 (5 com base + 5 sem base)
        "custom_unlocked": custom_unlocked,
        "total_custom": len(custom_cards),
        "ai_alchemy_count": len(ai_cards),
        "cups_total": cups_total,
        "saved_brl": economy["saved_brl"],
        "quest_xp": quest_xp,
    }

    badges = compute_badges(unlocked_cards, all_cards=cards, tasting_logs=tasting_logs)

    # Progresso nos 7 Reinos + 8º Reino: Tisanas Sem Base
    kingdoms: list[dict[str, Any]] = []
    for base_id in CATALOG_BASES:
        k_cards = [c for c in catalog_base_cards if c["base_id"] == base_id]
        k_unlocked = [c for c in k_cards if c["unlocked"]]
        avg_rating = (
            round(sum(c["rating"] for c in k_unlocked if c["rating"] is not None) / len(k_unlocked), 2)
            if k_unlocked
            else None
        )
        jar = jars_map.get(base_id)
        kingdoms.append(
            {
                "base_id": base_id,
                "base_name": jar["short_name"] if jar else SHORT_NAMES.get(base_id, base_id),
                "caffeine": jar["caffeine"] if jar else "Zero",
                "unlocked": len(k_unlocked),
                "total": len(k_cards),
                "pct": round((len(k_unlocked) / len(k_cards)) * 100.0, 1) if k_cards else 0.0,
                "avg_rating": avg_rating,
                "remaining_g": jar["remaining_g"] if jar else 0.0,
            }
        )
    # Adiciona o domínio das Tisanas Sem Base
    bf_unlocked = [c for c in catalog_bf_cards if c["unlocked"]]
    bf_avg = (
        round(sum(c["rating"] for c in bf_unlocked if c["rating"] is not None) / len(bf_unlocked), 2)
        if bf_unlocked
        else None
    )
    kingdoms.append(
        {
            "base_id": "SEM_BASE",
            "base_name": "Tisanas Sem Base",
            "caffeine": "Zero",
            "unlocked": len(bf_unlocked),
            "total": len(catalog_bf_cards),
            "pct": round((len(bf_unlocked) / len(catalog_bf_cards)) * 100.0, 1) if catalog_bf_cards else 0.0,
            "avg_rating": bf_avg,
            "remaining_g": None,
        }
    )

    hall_of_fame = sorted(
        unlocked_cards,
        key=lambda c: (-(c["rating"] or 0.0), -c["times_drunk"], c["id"]),
    )[:10]

    blacklist = sorted(
        [c for c in unlocked_cards if c["rating"] is not None and c["rating"] < 6.0],
        key=lambda c: (c["rating"] or 0.0, c["id"]),
    )[:5]

    analytics = get_palate_analytics(maestri_db, cards=cards, jars=list(jars_map.values()), tasting_logs=tasting_logs)
    streak = compute_tea_streak(tasting_logs)
    method_seals = compute_method_seals(cards, tasting_logs)
    flavor_wheel = compute_flavor_wheel_stats(cards)
    cold_brews = list_cold_brews(maestri_db, active_only=True)
    version_chains = list_version_chains(cards)

    return {
        "profile": profile,
        "badges": badges,
        "kingdoms": kingdoms,
        "hall_of_fame": hall_of_fame,
        "blacklist": blacklist,
        "boss_blends": boss_cards,
        "quests": quests,
        "analytics": analytics,
        "streak": streak,
        "method_seals": method_seals,
        "flavor_wheel": flavor_wheel,
        "mood_filters": list(MOOD_FILTERS),
        "cold_brews": cold_brews,
        "version_chains": version_chains,
        "diet_guard": guard,
        "caffeine_cutoff_active": guard["caffeine_cutoff_active"],
        "caffeine_cutoff_hour": guard["caffeine_cutoff_hour"],
        "current_hour": guard["current_hour"],
        "tannin_guard_active": guard["tannin_guard_active"],
        "quick_tasting_tags": list(QUICK_TASTING_TAGS),
    }


def _read_quests_readonly(maestri_db: MaestriDB) -> list[dict[str, Any]]:
    ensure_default_weekly_quests(maestri_db)
    with maestri_db.connect() as conn:
        rows = conn.execute(
            "SELECT * FROM tea_quests WHERE status IN ('ativa', 'concluida') ORDER BY CASE WHEN quest_type='diaria' THEN 0 ELSE 1 END, status ASC, created_at DESC LIMIT 12"
        ).fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        d = dict(r)
        try:
            d["criteria"] = json.loads(d.get("criteria_json") or "{}")
        except Exception:
            d["criteria"] = {}
        target = max(1, int(d.get("target") or 1))
        d["pct"] = round(min(100.0, (int(d.get("progress") or 0) / target) * 100.0), 1)
        out.append(d)
    return out


# ---------- Filtering & Search ----------


def query_blends(
    maestri_db: MaestriDB,
    q: str | None = None,
    base_id: str | None = None,
    rarity: str | None = None,
    caffeine: str | None = None,
    status: str | None = None,
    architecture: str | None = None,
    has_base: bool | None = None,
    prep_method: str | None = None,
    flavor_family: str | None = None,
    mood: str | None = None,
    only_in_stock: bool = False,
    high_stock_only: bool = False,
    sort: str = "id",
    limit: int = 60,
    offset: int = 0,
) -> dict[str, Any]:
    cards, _, _ = _all_hydrated_cards(maestri_db)

    filtered = cards
    if q and q.strip():
        needle = _norm_text(q)
        filtered = [
            c
            for c in filtered
            if needle in _norm_text(c["id"])
            or needle in _norm_text(c["name"])
            or needle in _norm_text(c["description"])
            or any(needle in _norm_text(ing["name"]) for ing in c["ingredients"])
        ]

    if base_id and base_id.strip():
        bid = base_id.strip().upper()
        if bid in ("SEM_BASE", "NONE", "BASE_FREE"):
            filtered = [c for c in filtered if not c["has_base"]]
        else:
            filtered = [c for c in filtered if c["base_id"] == bid]

    if has_base is not None:
        filtered = [c for c in filtered if bool(c["has_base"]) == bool(has_base)]

    if architecture and architecture.strip():
        an = _norm_text(architecture)
        if an in ("sem_base", "tisana_sem_base", "base_free"):
            filtered = [c for c in filtered if not c["has_base"]]
        elif an in ("alquimia", "alquimia_ia", "ia"):
            filtered = [c for c in filtered if c["architecture"] == "alquimia_ia"]
        else:
            filtered = [c for c in filtered if _norm_text(c["architecture"]) == an]

    if prep_method and prep_method.strip():
        pm = _norm_text(prep_method)
        if pm == "decoccao":
            filtered = [c for c in filtered if c["prep_method"] in ("decoccao_leve", "infusao_dupla")]
        else:
            filtered = [c for c in filtered if _norm_text(c["prep_method"]) == pm]

    if rarity and rarity.strip():
        rn = _norm_text(rarity)
        if rn == "boss":
            filtered = [c for c in filtered if c["is_boss"]]
        elif rn == "custom":
            filtered = [c for c in filtered if c["is_custom"]]
        elif rn in ("sem base", "sem_base"):
            filtered = [c for c in filtered if not c["has_base"]]
        elif rn in ("alquimia", "alquimia_ia"):
            filtered = [c for c in filtered if c["architecture"] == "alquimia_ia"]
        else:
            filtered = [
                c
                for c in filtered
                if _norm_text(c["rarity"]) == rn or _norm_text(c["tier_label"]) == rn
            ]

    if caffeine and caffeine.strip():
        cn = _norm_text(caffeine)
        if cn in ("zero", "sem", "sem_cafeina", "zero_cafeina"):
            filtered = [c for c in filtered if not c["has_caffeine"]]
        elif cn in ("com", "com_cafeina", "with"):
            filtered = [c for c in filtered if c["has_caffeine"]]
        else:
            filtered = [c for c in filtered if _norm_text(c["caffeine"]) == cn]

    if status and status.strip():
        st = _norm_text(status)
        if st == "unlocked":
            filtered = [c for c in filtered if c["unlocked"]]
        elif st == "locked":
            filtered = [c for c in filtered if not c["unlocked"]]
        elif st == "boss":
            filtered = [c for c in filtered if c["is_boss"]]
        elif st == "custom":
            filtered = [c for c in filtered if c["is_custom"]]
        elif st == "favorite":
            filtered = [c for c in filtered if c["is_favorite"]]
        elif st in ("s+", "s_plus", "masterpiece"):
            filtered = [c for c in filtered if c["rank"] == "S+"]
        elif st in ("s", "top"):
            filtered = [c for c in filtered if c["rank"] in ("S+", "S")]

    if only_in_stock:
        filtered = [c for c in filtered if c["in_stock"]]

    if high_stock_only:
        filtered = [c for c in filtered if c["in_stock"] and c["high_stock_score"] >= 65.0]

    if flavor_family and flavor_family.strip():
        ff = _norm_text(flavor_family)
        fam_obj = next((f for f in AROMATIC_FAMILIES if _norm_text(f["id"]) == ff), None)
        if fam_obj:
            fam_jars = set(fam_obj["jars"])
            filtered = [c for c in filtered if set(c["ingredient_ids"]) & fam_jars]

    if mood and mood.strip():
        md = _norm_text(mood)
        mood_obj = next((m for m in MOOD_FILTERS if _norm_text(m["id"]) == md), None)
        if mood_obj:
            m_jars = set(mood_obj.get("jars") or [])
            if mood_obj.get("zero_caffeine"):
                filtered = [c for c in filtered if not c["has_caffeine"]]
            elif mood_obj.get("with_caffeine"):
                filtered = [c for c in filtered if c["has_caffeine"]]
            if m_jars:
                filtered = [c for c in filtered if set(c["ingredient_ids"]) & m_jars]

    sort_key = (sort or "id").lower()
    if sort_key == "affinity":
        filtered.sort(key=lambda c: (-c["sommelier_affinity"], c["cost_per_cup"], c["id"]))
    elif sort_key == "cost_asc":
        filtered.sort(key=lambda c: (c["cost_per_cup"], c["id"]))
    elif sort_key == "cost_desc":
        filtered.sort(key=lambda c: (-c["cost_per_cup"], c["id"]))
    elif sort_key == "rating_desc":
        filtered.sort(key=lambda c: (-(c["rating"] if c["rating"] is not None else -1.0), -c["times_drunk"], c["id"]))
    elif sort_key == "times_drunk":
        filtered.sort(key=lambda c: (-c["times_drunk"], -(c["rating"] if c["rating"] is not None else -1.0), c["id"]))
    elif sort_key == "xp_desc":
        filtered.sort(key=lambda c: (-c["xp_rarity"], -c["sommelier_affinity"], c["id"]))
    elif sort_key == "high_stock":
        filtered.sort(key=lambda c: (-c["high_stock_score"], -c["sommelier_affinity"], c["id"]))
    else:
        arch_order = {
            "estruturado_com_base": 0,
            "tisana_sem_base": 1,
            "boss_blend": 2,
            "alquimia_ia": 3,
            "custom_usuario": 4,
        }
        filtered.sort(key=lambda c: (arch_order.get(c["architecture"], 5), c["id"]))

    total = len(filtered)
    off = max(0, int(offset))
    lim = max(1, min(1200, int(limit)))
    page = filtered[off : off + lim]

    return {
        "total": total,
        "limit": lim,
        "offset": off,
        "items": page,
    }


# ---------- Roulette & Night Hunger Tea Recommendations ----------


def spin_roulette(
    maestri_db: MaestriDB,
    goal: str | None = None,
    only_locked: bool = True,
    only_in_stock: bool = True,
    ignore_cutoff: bool = False,
    allow_base_free: bool = True,
    only_base_free: bool = False,
) -> dict[str, Any]:
    cards, _, guard = _all_hydrated_cards(maestri_db)
    cutoff_active = guard["caffeine_cutoff_active"]
    cutoff_hour = guard["caffeine_cutoff_hour"]
    current_hour = guard["current_hour"]
    enforce_zero_caffeine = cutoff_active and not ignore_cutoff

    goal_norm = _norm_text(goal or "")
    pool = list(cards)
    if only_base_free:
        pool = [c for c in pool if not c["has_base"]]
    elif not allow_base_free:
        pool = [c for c in pool if c["has_base"]]

    if only_in_stock:
        in_stock_pool = [c for c in pool if c["in_stock"]]
        if in_stock_pool:
            pool = in_stock_pool
    if only_locked:
        locked_pool = [c for c in pool if not c["unlocked"]]
        if locked_pool:
            pool = locked_pool

    note_parts: list[str] = []
    if enforce_zero_caffeine:
        pool = [c for c in pool if not c["has_caffeine"]]
        note_parts.append(f"Corte de cafeína ativo ({current_hour:02d}h ≥ {cutoff_hour:02d}h): filtrando Zero Cafeína e Tisanas Sem Base.")
    if guard["tannin_guard_active"]:
        no_tannin = [c for c in pool if not c["tannin_warning"]]
        if no_tannin:
            pool = no_tannin
            note_parts.append("Guardião de Ferro ativo (< 60 min após refeição): evitando Chá Verde/Preto.")

    goal_pool = pool
    if goal_norm in ("relaxar", "sono", "noite", "zen"):
        goal_pool = [
            c
            for c in pool
            if not c["has_caffeine"]
            and (set(c["ingredient_ids"]) & {"FLOR_CAMOMILA", "FLOR_LAVANDA", "BASE_CAPIM", "ESP_ERVADOCE"})
        ]
    elif goal_norm in ("energia", "foco", "pre_treino", "pre-treino", "treino"):
        if enforce_zero_caffeine:
            goal_pool = [
                c
                for c in pool
                if set(c["ingredient_ids"]) & {"BASE_HORTELA", "ESP_GENGIBRE", "FRUT_LIMAO", "FLOR_HIBISCO"}
            ]
            note_parts.append("Após o corte das 16h, priorizando infusões revigorantes sem cafeína.")
        else:
            goal_pool = [c for c in pool if c["caffeine"] in ("Média", "Alta")]
    elif goal_norm in ("anti_fome", "anti-fome", "fome_noturna", "doce", "cutting", "saciedade", "sobremesa"):
        goal_pool = [
            c
            for c in pool
            if set(c["ingredient_ids"]) & {"FRUT_COCO", "ESP_CANELA", "ESP_ERVADOCE", "FRUT_MORANGO", "ESP_CACAU"}
        ]
    elif goal_norm in ("gelado", "refrescante", "calor"):
        goal_pool = [
            c
            for c in pool
            if set(c["ingredient_ids"]) & {"FLOR_HIBISCO", "BASE_HORTELA", "FRUT_LIMAO", "FRUT_MORANGO", "BASE_CAPIM"}
        ]
    elif goal_norm in ("digestivo", "pos_refeicao", "pos-refeicao"):
        goal_pool = [
            c
            for c in pool
            if set(c["ingredient_ids"]) & {"BASE_HORTELA", "ESP_ERVADOCE", "ESP_GENGIBRE", "BASE_CAPIM", "FLOR_CAMOMILA", "FRUT_LIMAO"}
        ]
    elif goal_norm in ("sem_base", "tisana", "decoccao"):
        goal_pool = [c for c in pool if not c["has_base"]]

    if goal_pool:
        pool = goal_pool

    good_pool = [c for c in pool if c["sommelier_affinity"] >= 3]
    if good_pool:
        pool = good_pool

    if not pool:
        return {
            "blend": None,
            "alternatives": [],
            "goal": goal or "aleatorio",
            "caffeine_cutoff_active": cutoff_active,
            "caffeine_cutoff_hour": cutoff_hour,
            "current_hour": current_hour,
            "message": "Nenhum blend disponível com os filtros atuais (verifique o estoque dos potinhos).",
        }

    chosen = random.choice(pool)
    others = [c for c in pool if c["id"] != chosen["id"]]
    alternatives = random.sample(others, min(3, len(others))) if others else []

    return {
        "blend": chosen,
        "alternatives": alternatives,
        "goal": goal or "aleatorio",
        "caffeine_cutoff_active": cutoff_active,
        "caffeine_cutoff_hour": cutoff_hour,
        "current_hour": current_hour,
        "message": " ".join(note_parts) if note_parts else "Desafio do Dia sorteado no CháDex!",
    }


def get_night_hunger_tea_recommendations(maestri_db: MaestriDB, limit: int = 5) -> list[dict[str, Any]]:
    """
    Recomenda blends Zero Cafeína (incluindo Boss Blends Sem Base e tisanas "sobremesa")
    para o Assistente de Fome Noturna da Dieta.
    """
    cards, _, _ = _all_hydrated_cards(maestri_db)
    zero_in_stock = [c for c in cards if not c["has_caffeine"] and c["in_stock"]]
    if not zero_in_stock:
        zero_in_stock = [c for c in cards if not c["has_caffeine"]]

    night_fav_ingredients = {"FLOR_CAMOMILA", "ESP_CANELA", "FRUT_COCO", "ESP_ERVADOCE", "FLOR_LAVANDA", "BASE_CAPIM", "BASE_HORTELA", "FRUT_LARANJA", "ESP_CARDAMOMO"}

    def _night_score(c: dict[str, Any]) -> tuple[int, float, int, float, str]:
        sat = c["satiety"] if c["satiety"] is not None else 0.0
        boss_bonus = 3 if c["is_boss"] else (1 if not c["has_base"] else 0)
        ing_match = len(set(c["ingredient_ids"]) & night_fav_ingredients)
        return (
            -(boss_bonus + (1 if sat >= 8.5 else 0)),
            -sat,
            -(c["sommelier_affinity"] + min(2, ing_match)),
            c["cost_per_cup"],
            c["id"],
        )

    ranked = sorted(zero_in_stock, key=_night_score)
    picked: list[dict[str, Any]] = []
    seen_bases: dict[str, int] = {}
    for c in ranked:
        b = c["base_id"] or "SEM_BASE"
        if seen_bases.get(b, 0) >= 2 and len(picked) < limit:
            continue
        picked.append(
            {
                "id": c["id"],
                "name": c["name"],
                "rarity": c["rarity"],
                "has_base": c["has_base"],
                "prep_method": c["prep_method"],
                "prep_method_label": c["prep_method_label"],
                "caffeine": c["caffeine"],
                "cost_per_cup": c["cost_per_cup"],
                "temp_c": c["temp_c"],
                "steep_min": c["steep_min"],
                "decoction_sec": c["decoction_sec"],
                "sommelier_affinity": c["sommelier_affinity"],
                "sommelier_label": c["sommelier_label"],
                "in_stock": c["in_stock"],
                "satiety": c["satiety"],
                "description": c["description"] or c["ideal_shift"],
            }
        )
        seen_bases[b] = seen_bases.get(b, 0) + 1
        if len(picked) >= limit:
            break
    return picked
