from __future__ import annotations

from datetime import datetime, timezone
import json
import math
import random
import re
import unicodedata
from typing import Any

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

SOMMELIER_LABELS: dict[int, str] = {
    5: "Clássico",
    4: "Harmônico",
    3: "Equilibrado",
    2: "Ousado",
    1: "Experimental",
}

VALID_MODES = {"Quente", "Gelado", "Ambos"}
VALID_GROUP_TYPES = {"Base", "Flor/Base", "Flor", "Fruta", "Especiaria"}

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
    # Complementos entre si
    frozenset({"FRUT_MORANGO", "ESP_CACAU"}): 2,
    frozenset({"FRUT_COCO", "ESP_CACAU"}): 2,
    frozenset({"FRUT_COCO", "ESP_CANELA"}): 2,
    frozenset({"FRUT_LARANJA", "ESP_CANELA"}): 2,
    frozenset({"FRUT_LARANJA", "ESP_CRAVO"}): 2,
    frozenset({"FRUT_LARANJA", "FLOR_LAVANDA"}): 2,
    frozenset({"FRUT_LIMAO", "ESP_GENGIBRE"}): 2,
    frozenset({"FLOR_LAVANDA", "ESP_ERVADOCE"}): 1,
    frozenset({"FLOR_LAVANDA", "ESP_CRAVO"}): -2,
    frozenset({"FLOR_LAVANDA", "ESP_GENGIBRE"}): -1,
    frozenset({"FLOR_LAVANDA", "ESP_CACAU"}): -2,
    frozenset({"FLOR_HIBISCO", "FLOR_LAVANDA"}): -1,
    frozenset({"FRUT_LIMAO", "ESP_CACAU"}): -2,
    frozenset({"FRUT_LIMAO", "FRUT_COCO"}): -1,
    frozenset({"ESP_ANIS", "FRUT_MORANGO"}): -1,
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _norm_text(s: str) -> str:
    nfd = unicodedata.normalize("NFD", (s or "").lower().strip())
    return "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")


def _slug_upper(text: str, prefix: str = "JAR") -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "_", (text or "").strip().upper()).strip("_")
    return s or f"{prefix}_{random.randint(100, 999)}"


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
        # Mapear média [-2..+2] para [1..5]
        score = 3.0 + avg * 1.15
        if n == 4 and avg < 0.2:
            score -= 0.35  # quartetos sem sinergia tendem a ser mais experimentais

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


def compute_card_xp(xp_rarity: int, rating: float | None, times_drunk: int) -> int:
    """XP_card = XP_Raridade + (25 se rating >= 8.5) + 5 * max(0, times_drunk - 1)."""
    if rating is None:
        return 0
    bonus_master = 25 if float(rating) >= 8.5 else 0
    bonus_repeat = 5 * max(0, int(times_drunk) - 1)
    return int(xp_rarity) + bonus_master + bonus_repeat


def compute_level_and_title(xp_total: int) -> dict[str, Any]:
    """
    Nivel = floor(sqrt(XP_Total / 50)) + 1
    6 Patentes:
      Nv 1-2: Aprendiz de Infusão
      Nv 3-4: Explorador de Ervas
      Nv 5-7: Alquimista do Granel
      Nv 8-10: Mestre dos Blends
      Nv 11-14: Grão-Sommelier
      Nv 15+: Lenda do Chá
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
    Gerador determinístico das EXATAS 1.040 combinações (CHA-0001 a CHA-1040):
    7 Bases x 5 Frutas (None+4) x (None+flores != base: 4 p/ 5 bases folha, 3 p/ 2 bases flor) x 8 Especiarias (None+7)
    = 5*5*4*8 + 2*5*3*8 = 800 + 240 = 1.040 blends.
    Distribuição de raridades:
      7 Puros (Comum, 15 XP)
      96 Duplas (Incomum, 30 XP)
      405 Trios (Raro, 50 XP)
      532 Quartetos (Épico, 80 XP)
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
                    items.append(
                        {
                            "id": blend_id,
                            "name": name,
                            "rarity": rarity,
                            "tier_label": tier_label,
                            "xp_rarity": xp_rarity,
                            "base_id": base_id,
                            "fruit_id": fruit_id,
                            "flower_id": flower_id,
                            "spice_id": spice_id,
                            "ingredient_ids": ing_ids,
                            "description": "",
                            "is_boss": False,
                            "is_custom": False,
                            "sommelier_affinity": stars,
                            "sommelier_label": sommelier_label,
                        }
                    )
    return items


STATIC_CATALOG: list[dict[str, Any]] = _build_static_catalog()
STATIC_CATALOG_MAP: dict[str, dict[str, Any]] = {b["id"]: b for b in STATIC_CATALOG}


# ---------- Tea Jars (19 Potinhos) CRUD ----------


def _enrich_jar(row: dict[str, Any]) -> dict[str, Any]:
    bought = max(0.0, float(row.get("bought_g") or 0.0))
    consumed = max(0.0, float(row.get("consumed_g") or 0.0))
    remaining = round(max(0.0, bought - consumed), 2)
    dose = max(0.01, float(row.get("dose_g") or 0.5))
    base_dose_raw = row.get("base_dose_g")
    base_dose = float(base_dose_raw) if (base_dose_raw is not None and float(base_dose_raw) > 0) else None
    price_kg = max(0.0, float(row.get("price_per_kg") or 0.0))

    primary_dose = base_dose if (row.get("group_type") == "Base" and base_dose) else dose
    cups_remaining = int(math.floor(remaining / primary_dose)) if primary_dose > 0 else 0
    cups_as_base = int(math.floor(remaining / base_dose)) if base_dose else None
    cups_as_complement = int(math.floor(remaining / dose)) if dose > 0 else 0
    stock_pct = round(min(100.0, (remaining / bought) * 100.0), 1) if bought > 0 else 0.0

    return {
        "id": row["id"],
        "name": row["name"],
        "short_name": SHORT_NAMES.get(row["id"], row["name"]),
        "group_type": row["group_type"],
        "caffeine": row["caffeine"],
        "temp_c": int(row["temp_c"]),
        "steep_min": int(row["steep_min"]),
        "bought_g": round(bought, 2),
        "consumed_g": round(consumed, 2),
        "remaining_g": remaining,
        "price_per_kg": round(price_kg, 2),
        "dose_g": round(dose, 2),
        "base_dose_g": round(base_dose, 2) if base_dose is not None else None,
        "cups_remaining": cups_remaining,
        "cups_as_base": cups_as_base,
        "cups_as_complement": cups_as_complement,
        "stock_pct": stock_pct,
        "low_stock": cups_remaining < 5,
        "in_stock": remaining >= dose,
        "cost_per_dose": round((dose / 1000.0) * price_kg, 4),
        "cost_per_base_dose": round((base_dose / 1000.0) * price_kg, 4) if base_dose is not None else None,
    }


def list_tea_jars(maestri_db: MaestriDB) -> list[dict[str, Any]]:
    group_rank = {"Base": 1, "Flor/Base": 2, "Flor": 3, "Fruta": 4, "Especiaria": 5}
    with maestri_db.connect() as conn:
        rows = conn.execute("SELECT * FROM tea_jars").fetchall()
    jars = [_enrich_jar(dict(r)) for r in rows]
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

    with maestri_db.connect() as conn:
        exists = conn.execute("SELECT id FROM tea_jars WHERE id = ?", (jar_id,)).fetchone()
        if exists:
            raise ValueError(f"Potinho '{jar_id}' já existe.")
        conn.execute(
            """
            INSERT INTO tea_jars (
                id, name, group_type, caffeine, temp_c, steep_min,
                bought_g, consumed_g, price_per_kg, dose_g, base_dose_g
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (jar_id, name, group_type, caffeine, temp_c, steep_min, bought_g, consumed_g, price_per_kg, dose_g, base_dose_g),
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
    for col in ("bought_g", "consumed_g", "price_per_kg"):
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

    # Suporte opcional a reposição incremental de estoque (add_bought_g)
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


# ---------- Custom & Boss Blends ----------


def _load_custom_blends(maestri_db: MaestriDB) -> list[dict[str, Any]]:
    with maestri_db.connect() as conn:
        rows = conn.execute(
            "SELECT * FROM tea_custom_blends ORDER BY is_boss DESC, id ASC"
        ).fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        try:
            ing_ids = json.loads(r["ingredient_ids_json"] or "[]")
        except Exception:
            ing_ids = []
        if not ing_ids and r["base_id"]:
            ing_ids = [r["base_id"]]
        is_boss = bool(r["is_boss"])
        stars, sommelier_label = compute_sommelier_affinity(ing_ids, is_boss=is_boss)
        out.append(
            {
                "id": r["id"],
                "name": r["name"],
                "rarity": r["rarity"] or "Lendário",
                "tier_label": "Boss" if is_boss else "Custom",
                "xp_rarity": int(r["xp_rarity"] or 120),
                "base_id": r["base_id"],
                "fruit_id": next((i for i in ing_ids if i.startswith("FRUT_")), None),
                "flower_id": next((i for i in ing_ids[1:] if i.startswith("FLOR_")), None),
                "spice_id": next((i for i in ing_ids if i.startswith("ESP_")), None),
                "ingredient_ids": ing_ids,
                "description": r["description"] or "",
                "is_boss": is_boss,
                "is_custom": not is_boss,
                "sommelier_affinity": stars,
                "sommelier_label": sommelier_label,
                "created_at": r["created_at"],
            }
        )
    return out


def create_custom_blend(maestri_db: MaestriDB, data: dict[str, Any]) -> dict[str, Any]:
    name = (data.get("name") or "").strip()
    if not name:
        raise ValueError("Nome do blend customizado é obrigatório.")
    ing_ids = [str(i).strip() for i in (data.get("ingredient_ids") or []) if str(i).strip()]
    # Remover duplicados preservando ordem
    dedup_ings: list[str] = []
    for i in ing_ids:
        if i not in dedup_ings:
            dedup_ings.append(i)
    if len(dedup_ings) < 2:
        raise ValueError("Informe ao menos 2 ingredientes para criar um blend customizado.")

    base_id = (data.get("base_id") or dedup_ings[0]).strip()
    if base_id not in dedup_ings:
        dedup_ings.insert(0, base_id)
    elif dedup_ings[0] != base_id:
        dedup_ings.remove(base_id)
        dedup_ings.insert(0, base_id)

    jars_map = get_tea_jars_map(maestri_db)
    missing = [i for i in dedup_ings if i not in jars_map]
    if missing:
        raise ValueError(f"Potinho(s) não encontrado(s): {', '.join(missing)}")

    is_boss = 1 if data.get("is_boss") else 0
    rarity = (data.get("rarity") or "Lendário").strip()
    xp_rarity = int(data.get("xp_rarity") or 120)
    description = (data.get("description") or "").strip()
    now = _now_iso()

    with maestri_db.connect() as conn:
        raw_id = (data.get("id") or "").strip().upper()
        if raw_id:
            blend_id = raw_id
        else:
            prefix = "BOSS" if is_boss else "CUSTOM"
            existing_ids = {
                r["id"]
                for r in conn.execute("SELECT id FROM tea_custom_blends").fetchall()
            }
            n = 1
            while f"{prefix}-{n:02d}" in existing_ids:
                n += 1
            blend_id = f"{prefix}-{n:02d}"

        if blend_id in STATIC_CATALOG_MAP:
            raise ValueError(f"ID '{blend_id}' é reservado do catálogo oficial.")
        exists = conn.execute("SELECT id FROM tea_custom_blends WHERE id = ?", (blend_id,)).fetchone()
        if exists:
            raise ValueError(f"Blend '{blend_id}' já existe.")

        conn.execute(
            """
            INSERT INTO tea_custom_blends (
                id, name, rarity, xp_rarity, base_id, ingredient_ids_json,
                description, is_boss, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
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
            ),
        )
    return get_blend_by_id(maestri_db, blend_id)


def delete_custom_blend(maestri_db: MaestriDB, blend_id: str) -> dict[str, Any]:
    with maestri_db.connect() as conn:
        cur = conn.execute("SELECT id FROM tea_custom_blends WHERE id = ?", (blend_id,)).fetchone()
        if not cur:
            raise KeyError(f"Blend customizado '{blend_id}' não encontrado.")
        conn.execute("DELETE FROM tea_custom_blends WHERE id = ?", (blend_id,))
        conn.execute("DELETE FROM tea_blend_logs WHERE blend_id = ?", (blend_id,))
    return {"deleted": True, "id": blend_id}


# ---------- Hydration of Blend Cards ----------


def _get_caffeine_cutoff(maestri_db: MaestriDB) -> tuple[int, int, bool]:
    settings = maestri_db.get_settings()
    try:
        cutoff_hour = int(settings.get("caffeine_cutoff_hour", "16"))
    except ValueError:
        cutoff_hour = 16
    current_hour = datetime.now(timezone.utc).astimezone().hour
    return cutoff_hour, current_hour, current_hour >= cutoff_hour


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
    - Base (`base_id`, primeiro ingrediente): usa `base_dose_g` se existir, senão `dose_g`.
    - Complementos: usa `dose_g`.
    """
    base_id = blend_def["base_id"]
    details: list[dict[str, Any]] = []
    for idx, jar_id in enumerate(blend_def["ingredient_ids"]):
        jar = jars_map.get(jar_id)
        is_base_slot = idx == 0 and jar_id == base_id
        if jar:
            dose_g = (
                float(jar["base_dose_g"])
                if (is_base_slot and jar.get("base_dose_g") is not None)
                else float(jar["dose_g"])
            )
            cost = round((dose_g / 1000.0) * float(jar["price_per_kg"]), 4)
            rem = float(jar["remaining_g"])
            details.append(
                {
                    "id": jar_id,
                    "name": jar["name"],
                    "short_name": jar["short_name"],
                    "group_type": jar["group_type"],
                    "is_base": is_base_slot,
                    "caffeine": jar["caffeine"],
                    "temp_c": jar["temp_c"],
                    "steep_min": jar["steep_min"],
                    "dose_g": round(dose_g, 2),
                    "cost": cost,
                    "remaining_g": rem,
                    "in_stock": rem >= dose_g,
                }
            )
        else:
            details.append(
                {
                    "id": jar_id,
                    "name": SHORT_NAMES.get(jar_id, jar_id),
                    "short_name": SHORT_NAMES.get(jar_id, jar_id),
                    "group_type": "Base" if is_base_slot else "Complemento",
                    "is_base": is_base_slot,
                    "caffeine": "Zero",
                    "temp_c": 95,
                    "steep_min": 5,
                    "dose_g": 1.5 if is_base_slot else 0.5,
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
) -> dict[str, Any]:
    ingredients = _compute_blend_doses(blend_def, jars_map)
    cost_per_cup = round(sum(i["cost"] for i in ingredients), 4)
    in_stock = bool(ingredients) and all(i["in_stock"] for i in ingredients)

    max_caf_rank = max((CAFFEINE_ORDER.get(i["caffeine"], 0) for i in ingredients), default=0)
    caffeine = CAFFEINE_BY_RANK.get(max_caf_rank, "Zero")
    has_caffeine = max_caf_rank > 0

    temp_c = min((i["temp_c"] for i in ingredients), default=95)
    steep_min = ingredients[0]["steep_min"] if ingredients else 5

    ing_set = set(blend_def["ingredient_ids"])
    if caffeine == "Alta":
        ideal_shift = f"Manhã / Pré-Treino (antes das {cutoff_hour:02d}h)"
    elif caffeine == "Média":
        ideal_shift = f"Manhã / Início da Tarde (antes das {cutoff_hour:02d}h)"
    elif caffeine == "Baixa":
        ideal_shift = f"Tarde (até {cutoff_hour:02d}h)"
    elif ing_set & {"FLOR_CAMOMILA", "FLOR_LAVANDA", "BASE_CAPIM", "ESP_ERVADOCE"}:
        ideal_shift = "Noite / Relaxante (Zero Cafeína)"
    else:
        ideal_shift = "Qualquer Horário (Zero Cafeína)"

    log = logs_map.get(blend_def["id"])
    rating = float(log["rating"]) if (log and log.get("rating") is not None) else None
    aroma = float(log["aroma"]) if (log and log.get("aroma") is not None) else None
    flavor = float(log["flavor"]) if (log and log.get("flavor") is not None) else None
    satiety = float(log["satiety"]) if (log and log.get("satiety") is not None) else None
    mode = (log.get("mode") or "Quente") if log else "Quente"
    times_drunk = int(log.get("times_drunk") or 0) if log else 0
    unlocked_at = log.get("unlocked_at") if log else None
    notes = (log.get("notes") or "") if log else ""

    unlocked = rating is not None
    rank = compute_rank(rating)
    xp_earned = compute_card_xp(blend_def["xp_rarity"], rating, times_drunk)

    base_jar = jars_map.get(blend_def["base_id"])
    base_name = base_jar["short_name"] if base_jar else SHORT_NAMES.get(blend_def["base_id"], blend_def["base_id"])

    return {
        "id": blend_def["id"],
        "name": blend_def["name"],
        "rarity": blend_def["rarity"],
        "tier_label": blend_def["tier_label"],
        "xp_rarity": blend_def["xp_rarity"],
        "base_id": blend_def["base_id"],
        "base_name": base_name,
        "fruit_id": blend_def.get("fruit_id"),
        "flower_id": blend_def.get("flower_id"),
        "spice_id": blend_def.get("spice_id"),
        "ingredient_ids": list(blend_def["ingredient_ids"]),
        "ingredients": ingredients,
        "description": blend_def.get("description") or "",
        "is_boss": bool(blend_def.get("is_boss")),
        "is_custom": bool(blend_def.get("is_custom")),
        "cost_per_cup": cost_per_cup,
        "caffeine": caffeine,
        "has_caffeine": has_caffeine,
        "ideal_shift": ideal_shift,
        "temp_c": temp_c,
        "steep_min": steep_min,
        "sommelier_affinity": blend_def["sommelier_affinity"],
        "sommelier_label": blend_def["sommelier_label"],
        "in_stock": in_stock,
        "unlocked": unlocked,
        "rating": rating,
        "aroma": aroma,
        "flavor": flavor,
        "satiety": satiety,
        "mode": mode,
        "times_drunk": times_drunk,
        "unlocked_at": unlocked_at,
        "notes": notes,
        "rank": rank,
        "xp_earned": xp_earned,
    }


def _all_hydrated_cards(maestri_db: MaestriDB) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]], int, int, bool]:
    jars_map = get_tea_jars_map(maestri_db)
    logs_map = _load_logs_map(maestri_db)
    cutoff_hour, current_hour, cutoff_active = _get_caffeine_cutoff(maestri_db)
    custom_defs = _load_custom_blends(maestri_db)
    all_defs = list(STATIC_CATALOG) + custom_defs
    cards = [_hydrate_card(d, jars_map, logs_map, cutoff_hour) for d in all_defs]
    return cards, jars_map, cutoff_hour, current_hour, cutoff_active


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
    cutoff_hour, _, _ = _get_caffeine_cutoff(maestri_db)
    return _hydrate_card(bdef, jars_map, logs_map, cutoff_hour)


# ---------- Rate & Drink Actions (with Automatic Jar Stock Deduction) ----------


def _deduct_jars_for_blend(
    conn: Any,
    blend_def: dict[str, Any],
    jars_map: dict[str, dict[str, Any]],
    cups: int,
) -> list[dict[str, Any]]:
    doses = _compute_blend_doses(blend_def, jars_map)
    deducted: list[dict[str, Any]] = []
    for d in doses:
        jar_id = d["id"]
        if jar_id not in jars_map:
            continue
        used_g = round(float(d["dose_g"]) * int(cups), 4)
        conn.execute(
            "UPDATE tea_jars SET consumed_g = consumed_g + ? WHERE id = ?",
            (used_g, jar_id),
        )
        deducted.append({"jar_id": jar_id, "name": d["name"], "deducted_g": used_g})
    return deducted


def rate_blend(
    maestri_db: MaestriDB,
    blend_id: str,
    rating: float,
    aroma: float | None = None,
    flavor: float | None = None,
    satiety: float | None = None,
    mode: str = "Quente",
    notes: str | None = None,
    log_cup: bool = True,
) -> dict[str, Any]:
    bdef = _find_blend_def(maestri_db, blend_id)
    if not bdef:
        raise KeyError(f"Blend '{blend_id}' não encontrado.")

    r_val = float(rating)
    if not (0.0 <= r_val <= 10.0):
        raise ValueError("Nota Geral deve estar entre 0 e 10.")
    for field_name, fval in (("aroma", aroma), ("flavor", flavor), ("satiety", satiety)):
        if fval is not None and not (0.0 <= float(fval) <= 10.0):
            raise ValueError(f"{field_name} deve estar entre 0 e 10.")
    mode_clean = (mode or "Quente").strip()
    if mode_clean not in VALID_MODES:
        raise ValueError(f"Modo inválido: '{mode_clean}'. Use {sorted(VALID_MODES)}.")

    jars_map = get_tea_jars_map(maestri_db)
    now = _now_iso()
    deducted: list[dict[str, Any]] = []

    with maestri_db.connect() as conn:
        cur = conn.execute(
            "SELECT * FROM tea_blend_logs WHERE blend_id = ?", (blend_id,)
        ).fetchone()
        prev_times = int(cur["times_drunk"]) if cur else 0
        prev_unlocked = cur["unlocked_at"] if cur else None
        prev_aroma = cur["aroma"] if cur else None
        prev_flavor = cur["flavor"] if cur else None
        prev_satiety = cur["satiety"] if cur else None
        prev_notes = cur["notes"] if cur else ""

        should_deduct = bool(log_cup)
        new_times = prev_times + 1 if should_deduct else prev_times
        new_unlocked = prev_unlocked or now
        new_aroma = float(aroma) if aroma is not None else prev_aroma
        new_flavor = float(flavor) if flavor is not None else prev_flavor
        new_satiety = float(satiety) if satiety is not None else prev_satiety
        new_notes = str(notes) if notes is not None else prev_notes

        conn.execute(
            """
            INSERT INTO tea_blend_logs (
                blend_id, rating, aroma, flavor, satiety, mode,
                times_drunk, unlocked_at, notes, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(blend_id) DO UPDATE SET
                rating = excluded.rating,
                aroma = excluded.aroma,
                flavor = excluded.flavor,
                satiety = excluded.satiety,
                mode = excluded.mode,
                times_drunk = excluded.times_drunk,
                unlocked_at = excluded.unlocked_at,
                notes = excluded.notes,
                updated_at = excluded.updated_at
            """,
            (
                blend_id,
                round(r_val, 2),
                round(new_aroma, 2) if new_aroma is not None else None,
                round(new_flavor, 2) if new_flavor is not None else None,
                round(new_satiety, 2) if new_satiety is not None else None,
                mode_clean,
                new_times,
                new_unlocked,
                new_notes,
                now,
            ),
        )
        if should_deduct:
            deducted = _deduct_jars_for_blend(conn, bdef, jars_map, cups=1)

    card = get_blend_by_id(maestri_db, blend_id)
    return {"blend": card, "stock_deducted": deducted}


def drink_blend(maestri_db: MaestriDB, blend_id: str, cups: int = 1) -> dict[str, Any]:
    bdef = _find_blend_def(maestri_db, blend_id)
    if not bdef:
        raise KeyError(f"Blend '{blend_id}' não encontrado.")
    c = int(cups)
    if c < 1 or c > 50:
        raise ValueError("Número de xícaras deve estar entre 1 e 50.")

    jars_map = get_tea_jars_map(maestri_db)
    now = _now_iso()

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
                ) VALUES (?, NULL, NULL, NULL, NULL, 'Quente', ?, NULL, '', ?)
                """,
                (blend_id, c, now),
            )
        deducted = _deduct_jars_for_blend(conn, bdef, jars_map, cups=c)

    card = get_blend_by_id(maestri_db, blend_id)
    return {"blend": card, "cups_added": c, "stock_deducted": deducted}


# ---------- 12 Badges, 7 Kingdoms, Profile, Hall of Fame, Blacklist ----------


def compute_badges(unlocked_cards: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    Exatamente as 12 Badges especificadas no ChaDex:
      1. Primeira Xícara (1 desbloqueado)
      2. Explorador do Granel (10 desbloqueados)
      3. Alquimista das 50 (50 desbloqueados)
      4. Centurião do Chá (100 desbloqueados)
      5. Mestre dos 7 Reinos (ao menos 1 blend de cada uma das 7 bases)
      6. Caçador de Obra-Prima (1 blend Rank S+, nota >= 9.5)
      7. Quarteto Fantástico (10 Épicos desbloqueados)
      8. Mestre Zen Noturno (15 blends Zero Cafeína desbloqueados)
      9. Combustível Pré-Treino (15 blends Com Cafeína desbloqueados)
      10. Barista do Chá Gelado (10 blends com modo Gelado ou Ambos)
      11. Anti-Fome no Cutting (5 blends com Saciedade >= 9.0)
      12. Domador da Lavanda (5 blends com FLOR_LAVANDA e Nota >= 7.0)
    """
    n_unlocked = len(unlocked_cards)
    bases_hit = {c["base_id"] for c in unlocked_cards if c["base_id"] in CATALOG_BASES}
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

    specs = [
        ("primeira_xicara", "Primeira Xícara", "Desbloqueie 1 blend no ChaDex", n_unlocked, 1),
        ("explorador_granel", "Explorador do Granel", "Desbloqueie 10 blends no ChaDex", n_unlocked, 10),
        ("alquimista_50", "Alquimista das 50", "Desbloqueie 50 blends no ChaDex", n_unlocked, 50),
        ("centuriao_cha", "Centurião do Chá", "Desbloqueie 100 blends no ChaDex", n_unlocked, 100),
        ("mestre_7_reinos", "Mestre dos 7 Reinos", "Desbloqueie ao menos 1 blend de cada uma das 7 bases", len(bases_hit), 7),
        ("cacador_obra_prima", "Caçador de Obra-Prima", "Encontre 1 blend Rank S+ (nota ≥ 9,5)", s_plus_count, 1),
        ("quarteto_fantastico", "Quarteto Fantástico", "Desbloqueie 10 blends Épicos (Quartetos)", epic_count, 10),
        ("mestre_zen_noturno", "Mestre Zen Noturno", "Desbloqueie 15 blends Zero Cafeína", zero_caf_count, 15),
        ("combustivel_pre_treino", "Combustível Pré-Treino", "Desbloqueie 15 blends Com Cafeína", with_caf_count, 15),
        ("barista_cha_gelado", "Barista do Chá Gelado", "Desbloqueie 10 blends no modo Gelado ou Ambos", iced_count, 10),
        ("anti_fome_cutting", "Anti-Fome no Cutting", "Avalie 5 blends com Saciedade ≥ 9,0", satiety_9_count, 5),
        ("domador_lavanda", "Domador da Lavanda", "Avalie 5 blends com Lavanda e Nota ≥ 7,0", lavender_7_count, 5),
    ]

    badges: list[dict[str, Any]] = []
    for bid, name, desc, prog, target in specs:
        clamped = min(prog, target)
        badges.append(
            {
                "id": bid,
                "name": name,
                "description": desc,
                "unlocked": prog >= target,
                "progress": prog,
                "target": target,
                "pct": round((clamped / target) * 100.0, 1) if target > 0 else 100.0,
            }
        )
    return badges


def get_chadex_overview(maestri_db: MaestriDB) -> dict[str, Any]:
    cards, jars_map, cutoff_hour, current_hour, cutoff_active = _all_hydrated_cards(maestri_db)

    catalog_cards = [c for c in cards if not c["is_boss"] and not c["is_custom"]]
    boss_cards = [c for c in cards if c["is_boss"]]
    custom_cards = [c for c in cards if c["is_custom"]]

    unlocked_cards = [c for c in cards if c["unlocked"]]
    unlocked_catalog = [c for c in catalog_cards if c["unlocked"]]
    boss_unlocked = sum(1 for c in boss_cards if c["unlocked"])
    custom_unlocked = sum(1 for c in custom_cards if c["unlocked"])

    xp_total = sum(c["xp_earned"] for c in unlocked_cards)
    cups_total = sum(c["times_drunk"] for c in cards)
    level_info = compute_level_and_title(xp_total)

    profile = {
        **level_info,
        "unlocked_count": len(unlocked_cards),
        "unlocked_catalog_count": len(unlocked_catalog),
        "total_catalog": len(catalog_cards),  # 1040
        "boss_unlocked": boss_unlocked,
        "total_boss": len(boss_cards),
        "custom_unlocked": custom_unlocked,
        "total_custom": len(custom_cards),
        "cups_total": cups_total,
    }

    badges = compute_badges(unlocked_cards)

    # Progresso nos 7 Reinos (sobre os 1.040 blends oficiais + inclui info de cafeína)
    kingdoms: list[dict[str, Any]] = []
    for base_id in CATALOG_BASES:
        k_cards = [c for c in catalog_cards if c["base_id"] == base_id]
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

    # Hall da Fama (Top 10 desbloqueados)
    hall_of_fame = sorted(
        unlocked_cards,
        key=lambda c: (-(c["rating"] or 0.0), -c["times_drunk"], c["id"]),
    )[:10]

    # Lista Negra (5 Piores — notas < 6.0 / Ranks C e D; ordenados do pior ao menos pior)
    blacklist = sorted(
        [c for c in unlocked_cards if c["rating"] is not None and c["rating"] < 6.0],
        key=lambda c: (c["rating"] or 0.0, c["id"]),
    )[:5]

    return {
        "profile": profile,
        "badges": badges,
        "kingdoms": kingdoms,
        "hall_of_fame": hall_of_fame,
        "blacklist": blacklist,
        "boss_blends": boss_cards,
        "caffeine_cutoff_active": cutoff_active,
        "caffeine_cutoff_hour": cutoff_hour,
        "current_hour": current_hour,
    }


# ---------- Filtering & Search ----------


def query_blends(
    maestri_db: MaestriDB,
    q: str | None = None,
    base_id: str | None = None,
    rarity: str | None = None,
    caffeine: str | None = None,
    status: str | None = None,
    only_in_stock: bool = False,
    sort: str = "id",
    limit: int = 60,
    offset: int = 0,
) -> dict[str, Any]:
    cards, _, _, _, _ = _all_hydrated_cards(maestri_db)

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
        filtered = [c for c in filtered if c["base_id"] == bid]

    if rarity and rarity.strip():
        rn = _norm_text(rarity)
        if rn == "boss":
            filtered = [c for c in filtered if c["is_boss"]]
        elif rn == "custom":
            filtered = [c for c in filtered if c["is_custom"]]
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
        elif st in ("s+", "s_plus", "masterpiece"):
            filtered = [c for c in filtered if c["rank"] == "S+"]
        elif st in ("s", "top"):
            filtered = [c for c in filtered if c["rank"] in ("S+", "S")]

    if only_in_stock:
        filtered = [c for c in filtered if c["in_stock"]]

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
    else:
        # Boss & Custom depois ou antes? Ordem natural: CHA-0001..CHA-1040, BOSS-01..05, CUSTOM-01..
        filtered.sort(key=lambda c: (1 if c["is_boss"] else (2 if c["is_custom"] else 0), c["id"]))

    total = len(filtered)
    off = max(0, int(offset))
    lim = max(1, min(1100, int(limit)))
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
) -> dict[str, Any]:
    cards, _, cutoff_hour, current_hour, cutoff_active = _all_hydrated_cards(maestri_db)
    enforce_zero_caffeine = cutoff_active and not ignore_cutoff

    goal_norm = _norm_text(goal or "")
    pool = list(cards)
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
        note_parts.append(f"Corte de cafeína ativo ({current_hour:02d}h ≥ {cutoff_hour:02d}h): filtrando apenas Zero Cafeína.")

    # Filtragem por objetivo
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
    elif goal_norm in ("anti_fome", "anti-fome", "doce", "cutting", "saciedade"):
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
            if set(c["ingredient_ids"]) & {"BASE_HORTELA", "ESP_ERVADOCE", "ESP_GENGIBRE", "BASE_CAPIM", "FLOR_CAMOMILA"}
        ]

    if goal_pool:
        pool = goal_pool

    # Prioriza combinações com boa afinidade Sommelier (>= 3 estrelas) quando disponíveis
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
        "message": " ".join(note_parts) if note_parts else "Desafio do Dia sorteado no ChaDex!",
    }


def get_night_hunger_tea_recommendations(maestri_db: MaestriDB, limit: int = 5) -> list[dict[str, Any]]:
    """
    Recomenda blends estritamente Zero Cafeína em estoque para o Assistente de Fome Noturna
    do Módulo 2 (priorizando blends relaxantes/doce natural/alta saciedade).
    """
    cards, _, _, _, _ = _all_hydrated_cards(maestri_db)
    zero_in_stock = [c for c in cards if not c["has_caffeine"] and c["in_stock"]]
    if not zero_in_stock:
        zero_in_stock = [c for c in cards if not c["has_caffeine"]]

    night_fav_ingredients = {"FLOR_CAMOMILA", "ESP_CANELA", "FRUT_COCO", "ESP_ERVADOCE", "FLOR_LAVANDA", "BASE_CAPIM", "BASE_HORTELA"}

    def _night_score(c: dict[str, Any]) -> tuple[int, float, int, float, str]:
        sat = c["satiety"] if c["satiety"] is not None else 0.0
        boss_bonus = 2 if c["is_boss"] else 0
        ing_match = len(set(c["ingredient_ids"]) & night_fav_ingredients)
        return (
            -(boss_bonus + (1 if sat >= 8.5 else 0)),
            -sat,
            -(c["sommelier_affinity"] + min(2, ing_match)),
            c["cost_per_cup"],
            c["id"],
        )

    ranked = sorted(zero_in_stock, key=_night_score)
    # Garantir diversidade de bases nas recomendações
    picked: list[dict[str, Any]] = []
    seen_bases: dict[str, int] = {}
    for c in ranked:
        b = c["base_id"]
        if seen_bases.get(b, 0) >= 2 and len(picked) < limit:
            continue
        picked.append(
            {
                "id": c["id"],
                "name": c["name"],
                "rarity": c["rarity"],
                "caffeine": c["caffeine"],
                "cost_per_cup": c["cost_per_cup"],
                "temp_c": c["temp_c"],
                "steep_min": c["steep_min"],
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
