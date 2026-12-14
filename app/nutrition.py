from __future__ import annotations

from datetime import datetime, timezone
import json
import math
import re
from typing import Any

from app.biometrics import get_biometrics_summary, resolve_active_weight
from app.database import Database
from app.maestri_db import MaestriDB


VALID_SCALE_RULES = {"fixo", "proteina", "carbo", "gordura", "calorias"}
VALID_QTY_UNITS = {"g", "un", "kg"}
VALID_FOOD_UNITS = {"kg", "un"}

MEAL_DEFAULT_ORDER: dict[str, tuple[int, str]] = {
    "cafe": (1, "Café da Manhã"),
    "almoco": (2, "Almoço"),
    "lanche": (3, "Lanche / Cuscuz"),
    "jantar": (4, "Jantar"),
    "ceia": (5, "Ceia / Extra"),
    "extra": (6, "Extra"),
}

MICRO_KEYS: tuple[str, ...] = (
    "omega3",
    "calcium",
    "iron",
    "magnesium",
    "potassium",
    "zinc",
    "sodium",
    "vit_c",
    "vit_d",
    "vit_b12",
    "vit_a",
    "folate",
    "vit_e",
)

EMERGENCY_SNACKS: list[dict[str, Any]] = [
    {
        "id": "emerg_ovo",
        "name": "1 Ovo Cozido / Mexido",
        "portion": "1 un (50 g)",
        "kcal": 73.0,
        "protein": 6.7,
        "carbs": 0.3,
        "fat": 4.8,
        "tip": "Alta saciedade com impacto calórico mínimo.",
    },
    {
        "id": "emerg_frango",
        "name": "60 g Filé de Peito de Frango",
        "portion": "60 g pronto",
        "kcal": 95.4,
        "protein": 19.2,
        "carbs": 0.0,
        "fat": 1.5,
        "tip": "Proteína pura para travar fome sem estourar carboidratos.",
    },
    {
        "id": "emerg_salada",
        "name": "150 g Salada Verde (Repolho / Cenoura / Chuchu)",
        "portion": "150 g",
        "kcal": 36.0,
        "protein": 1.5,
        "carbs": 7.2,
        "fat": 0.2,
        "tip": "Volume gástrico + fibras com apenas ~36 kcal.",
    },
    {
        "id": "emerg_leite_po",
        "name": "15 g Leite em Pó Integral Morno",
        "portion": "15 g em 150 ml água morna",
        "kcal": 74.6,
        "protein": 3.8,
        "carbs": 5.9,
        "fat": 4.0,
        "tip": "Conforto térmico + cálcio/triptofano para vontade de doce à noite.",
    },
]


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _today_str() -> str:
    return datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d")


def _slugify(text: str, fallback: str = "item") -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "_", (text or "").strip().lower()).strip("_")
    return s or fallback


def round_kitchen_qty(qty: float, qty_unit: str) -> float:
    """
    Arredondamento prático de cozinha:
    - gramas ('g'): múltiplos de 5 g (mínimo 5 g se > 0)
    - unidades ('un'): múltiplos de 0.5 un (mínimo 0.5 un se > 0)
    - kg ('kg'): múltiplos de 0.05 kg (mínimo 0.05 kg se > 0)
    """
    val = float(qty)
    if val <= 0:
        return 0.0
    if qty_unit == "un":
        return round(max(0.5, round(val * 2.0) / 2.0), 2)
    if qty_unit == "kg":
        return round(max(0.05, round(val * 20.0) / 20.0), 3)
    return float(max(5.0, round(val / 5.0) * 5.0))


def qty_to_grams(qty: float, qty_unit: str, food: dict[str, Any]) -> float:
    q = max(0.0, float(qty))
    if qty_unit == "un":
        unit_w = float(food.get("unit_weight_g") or 50.0)
        return q * unit_w
    if qty_unit == "kg":
        return q * 1000.0
    return q


def compute_item_cost(grams: float, food: dict[str, Any]) -> float:
    """Custo real do item considerando yield_factor (bruto = pronto / yield_factor)."""
    g = max(0.0, float(grams))
    if g <= 0:
        return 0.0
    yf = max(0.05, float(food.get("yield_factor") or 1.0))
    price = max(0.0, float(food.get("price") or 0.0))
    raw_g = g / yf
    if food.get("unit") == "un":
        unit_w = max(1.0, float(food.get("unit_weight_g") or 50.0))
        return round((raw_g / unit_w) * price, 4)
    return round((raw_g / 1000.0) * price, 4)


def compute_item_nutrients(grams: float, food: dict[str, Any]) -> dict[str, float]:
    factor = max(0.0, float(grams)) / 100.0
    res = {
        "kcal": float(food.get("kcal") or 0.0) * factor,
        "protein": float(food.get("protein") or 0.0) * factor,
        "carbs": float(food.get("carbs") or 0.0) * factor,
        "fat": float(food.get("fat") or 0.0) * factor,
        "fiber": float(food.get("fiber") or 0.0) * factor,
    }
    for mk in MICRO_KEYS:
        res[mk] = float(food.get(mk) or 0.0) * factor
    return res


def compute_macro_targets(weight_kg: float, get_kcal: float, mode: dict[str, Any]) -> dict[str, float]:
    """
    Calcula metas diárias para o modo de dieta:
    - Kcal_Meta = GET * (1 + cal_adjust_pct/100)
    - Prot_g = Peso_Ativo * protein_g_per_kg
    - Gord_g = Peso_Ativo * fat_g_per_kg
    - Carbo_g = max(50, (Kcal_Meta - Prot_g*4 - Gord_g*9) / 4)
    - Fibras_g = 14 * (Kcal_Meta / 1000)
    """
    w = max(20.0, float(weight_kg))
    cal_adj = float(mode.get("cal_adjust_pct") or 0.0)
    target_kcal = round(max(800.0, float(get_kcal) * (1.0 + cal_adj / 100.0)), 1)
    protein_g = round(w * float(mode.get("protein_g_per_kg") or 2.0), 1)
    fat_g = round(w * float(mode.get("fat_g_per_kg") or 0.75), 1)
    carbs_g = round(max(50.0, (target_kcal - protein_g * 4.0 - fat_g * 9.0) / 4.0), 1)
    fiber_g = round(14.0 * (target_kcal / 1000.0), 1)
    return {
        "kcal": target_kcal,
        "protein": protein_g,
        "carbs": carbs_g,
        "fat": fat_g,
        "fiber": fiber_g,
    }


def compute_scale_factors(
    plan_items: list[dict[str, Any]],
    foods_map: dict[str, dict[str, Any]],
    targets: dict[str, float],
) -> dict[str, float]:
    """
    Motor de Auto-Escala SEM referência circular:
    Calcula todos os fatores estritamente sobre `base_qty` dos itens ativos (`enabled=1`).
      Fator_prot = max(0.3, (Meta_Prot - Prot_Base_NaoEscalavel) / Prot_Base_Escalavel)
      Fator_carb = max(0.3, (Meta_Carb - Carb_Base_NaoEscalavel) / Carb_Base_Escalavel)
      Fator_gord = max(0.3, (Meta_Gord - Gord_Base_NaoEscalavel) / Gord_Base_Escalavel)
      Fator_kcal = max(0.3, Meta_Kcal / Kcal_Base_Total)
    """
    prot_esc = 0.0
    prot_non = 0.0
    carb_esc = 0.0
    carb_non = 0.0
    fat_esc = 0.0
    fat_non = 0.0
    kcal_total = 0.0

    for item in plan_items:
        if not item.get("enabled", 1):
            continue
        food = foods_map.get(item["food_id"])
        if not food:
            continue
        grams = qty_to_grams(float(item["base_qty"]), item.get("qty_unit") or "g", food)
        nut = compute_item_nutrients(grams, food)
        rule = (item.get("scale_rule") or "fixo").lower()

        kcal_total += nut["kcal"]
        if rule == "proteina":
            prot_esc += nut["protein"]
        else:
            prot_non += nut["protein"]

        if rule == "carbo":
            carb_esc += nut["carbs"]
        else:
            carb_non += nut["carbs"]

        if rule == "gordura":
            fat_esc += nut["fat"]
        else:
            fat_non += nut["fat"]

    fator_prot = (
        max(0.3, (targets["protein"] - prot_non) / prot_esc)
        if prot_esc > 0
        else 1.0
    )
    fator_carb = (
        max(0.3, (targets["carbs"] - carb_non) / carb_esc)
        if carb_esc > 0
        else 1.0
    )
    fator_gord = (
        max(0.3, (targets["fat"] - fat_non) / fat_esc)
        if fat_esc > 0
        else 1.0
    )
    fator_kcal = (
        max(0.3, targets["kcal"] / kcal_total)
        if kcal_total > 0
        else 1.0
    )

    return {
        "proteina": round(fator_prot, 4),
        "carbo": round(fator_carb, 4),
        "gordura": round(fator_gord, 4),
        "calorias": round(fator_kcal, 4),
    }


# ---------- Diet Modes CRUD ----------


def list_diet_modes(maestri_db: MaestriDB) -> list[dict[str, Any]]:
    with maestri_db.connect() as conn:
        rows = conn.execute(
            "SELECT * FROM diet_modes ORDER BY sort_order ASC, name ASC"
        ).fetchall()
    return [{**dict(r), "is_active": bool(r["is_active"])} for r in rows]


def get_active_diet_mode(maestri_db: MaestriDB) -> dict[str, Any]:
    modes = list_diet_modes(maestri_db)
    for m in modes:
        if m["is_active"]:
            return m
    if modes:
        return modes[0]
    return {
        "id": "cutting_padrao",
        "name": "Cutting Padrão",
        "cal_adjust_pct": -27.0,
        "protein_g_per_kg": 2.0,
        "fat_g_per_kg": 0.75,
        "is_active": True,
        "sort_order": 1,
    }


def create_diet_mode(maestri_db: MaestriDB, data: dict[str, Any]) -> dict[str, Any]:
    name = (data.get("name") or "").strip()
    if not name:
        raise ValueError("Nome do modo de dieta é obrigatório.")
    mode_id = (data.get("id") or "").strip() or _slugify(name, "modo")
    cal_adjust_pct = float(data.get("cal_adjust_pct", 0.0))
    protein_g_per_kg = float(data.get("protein_g_per_kg", 2.0))
    fat_g_per_kg = float(data.get("fat_g_per_kg", 0.8))
    is_active = 1 if data.get("is_active") else 0

    with maestri_db.connect() as conn:
        exists = conn.execute("SELECT id FROM diet_modes WHERE id = ?", (mode_id,)).fetchone()
        if exists:
            raise ValueError(f"Modo de dieta '{mode_id}' já existe.")
        if data.get("sort_order") is not None:
            sort_order = int(data["sort_order"])
        else:
            row = conn.execute("SELECT COALESCE(MAX(sort_order), 0) AS mx FROM diet_modes").fetchone()
            sort_order = int(row["mx"]) + 1
        if is_active:
            conn.execute("UPDATE diet_modes SET is_active = 0")
        conn.execute(
            """
            INSERT INTO diet_modes (id, name, cal_adjust_pct, protein_g_per_kg, fat_g_per_kg, is_active, sort_order)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (mode_id, name, cal_adjust_pct, protein_g_per_kg, fat_g_per_kg, is_active, sort_order),
        )
        created = conn.execute("SELECT * FROM diet_modes WHERE id = ?", (mode_id,)).fetchone()
    return {**dict(created), "is_active": bool(created["is_active"])}


def update_diet_mode(maestri_db: MaestriDB, mode_id: str, data: dict[str, Any]) -> dict[str, Any]:
    allowed = {"name", "cal_adjust_pct", "protein_g_per_kg", "fat_g_per_kg", "is_active", "sort_order"}
    clean: dict[str, Any] = {}
    for k, v in data.items():
        if k not in allowed or v is None:
            continue
        if k == "is_active":
            clean[k] = 1 if bool(v) else 0
        elif k == "name":
            val = str(v).strip()
            if not val:
                raise ValueError("Nome do modo não pode ser vazio.")
            clean[k] = val
        elif k == "sort_order":
            clean[k] = int(v)
        else:
            clean[k] = float(v)

    with maestri_db.connect() as conn:
        cur = conn.execute("SELECT * FROM diet_modes WHERE id = ?", (mode_id,)).fetchone()
        if not cur:
            raise KeyError(f"Modo de dieta '{mode_id}' não encontrado.")
        if clean.get("is_active") == 1:
            conn.execute("UPDATE diet_modes SET is_active = 0")
        if clean:
            sets = ", ".join(f"{col} = ?" for col in clean.keys())
            conn.execute(
                f"UPDATE diet_modes SET {sets} WHERE id = ?",
                [*clean.values(), mode_id],
            )
        updated = conn.execute("SELECT * FROM diet_modes WHERE id = ?", (mode_id,)).fetchone()
    return {**dict(updated), "is_active": bool(updated["is_active"])}


def activate_diet_mode(maestri_db: MaestriDB, mode_id: str) -> dict[str, Any]:
    with maestri_db.connect() as conn:
        cur = conn.execute("SELECT id FROM diet_modes WHERE id = ?", (mode_id,)).fetchone()
        if not cur:
            raise KeyError(f"Modo de dieta '{mode_id}' não encontrado.")
        conn.execute("UPDATE diet_modes SET is_active = 0")
        conn.execute("UPDATE diet_modes SET is_active = 1 WHERE id = ?", (mode_id,))
        row = conn.execute("SELECT * FROM diet_modes WHERE id = ?", (mode_id,)).fetchone()
    return {**dict(row), "is_active": bool(row["is_active"])}


def delete_diet_mode(maestri_db: MaestriDB, mode_id: str) -> dict[str, Any]:
    with maestri_db.connect() as conn:
        cur = conn.execute("SELECT * FROM diet_modes WHERE id = ?", (mode_id,)).fetchone()
        if not cur:
            raise KeyError(f"Modo de dieta '{mode_id}' não encontrado.")
        total = conn.execute("SELECT COUNT(*) AS c FROM diet_modes").fetchone()["c"]
        if total <= 1:
            raise ValueError("Não é possível excluir o único modo de dieta restante.")
        was_active = bool(cur["is_active"])
        conn.execute("DELETE FROM diet_modes WHERE id = ?", (mode_id,))
        if was_active:
            nxt = conn.execute("SELECT id FROM diet_modes ORDER BY sort_order ASC LIMIT 1").fetchone()
            if nxt:
                conn.execute("UPDATE diet_modes SET is_active = 1 WHERE id = ?", (nxt["id"],))
    return {"deleted": True, "id": mode_id}


def set_auto_scale(maestri_db: MaestriDB, enabled: bool) -> dict[str, Any]:
    val = 1 if bool(enabled) else 0
    now = _now_iso()
    with maestri_db.connect() as conn:
        conn.execute(
            "UPDATE maestri_biometrics SET auto_scale_enabled = ?, updated_at = ? WHERE id = 1",
            (val, now),
        )
    return {"auto_scale_enabled": bool(val)}


# ---------- Foods CRUD ----------


FOOD_NUMERIC_FIELDS = (
    "price",
    "yield_factor",
    "unit_weight_g",
    "kcal",
    "protein",
    "carbs",
    "fat",
    "fiber",
    *MICRO_KEYS,
)


def list_foods(maestri_db: MaestriDB) -> list[dict[str, Any]]:
    with maestri_db.connect() as conn:
        rows = conn.execute(
            "SELECT * FROM foods ORDER BY store ASC, name ASC"
        ).fetchall()
    return [dict(r) for r in rows]


def get_foods_map(maestri_db: MaestriDB) -> dict[str, dict[str, Any]]:
    return {f["id"]: f for f in list_foods(maestri_db)}


def create_food(maestri_db: MaestriDB, data: dict[str, Any]) -> dict[str, Any]:
    name = (data.get("name") or "").strip()
    if not name:
        raise ValueError("Nome do alimento é obrigatório.")
    food_id = (data.get("id") or "").strip() or _slugify(name, "alimento")
    store = (data.get("store") or "Mercado").strip() or "Mercado"
    unit = (data.get("unit") or "kg").strip().lower()
    if unit not in VALID_FOOD_UNITS:
        raise ValueError(f"Unidade inválida: '{unit}'. Use 'kg' ou 'un'.")

    row_data: dict[str, Any] = {
        "id": food_id,
        "name": name,
        "store": store,
        "unit": unit,
    }
    for col in FOOD_NUMERIC_FIELDS:
        default = 1.0 if col == "yield_factor" else (1000.0 if col == "unit_weight_g" and unit == "kg" else (50.0 if col == "unit_weight_g" else 0.0))
        val = float(data.get(col, default) if data.get(col) is not None else default)
        if col in ("yield_factor", "unit_weight_g") and val <= 0:
            raise ValueError(f"Campo '{col}' deve ser maior que zero.")
        if val < 0:
            raise ValueError(f"Campo '{col}' não pode ser negativo.")
        row_data[col] = val

    cols = list(row_data.keys())
    placeholders = ", ".join(f":{c}" for c in cols)
    with maestri_db.connect() as conn:
        exists = conn.execute("SELECT id FROM foods WHERE id = ?", (food_id,)).fetchone()
        if exists:
            raise ValueError(f"Alimento '{food_id}' já existe.")
        conn.execute(
            f"INSERT INTO foods ({', '.join(cols)}) VALUES ({placeholders})",
            row_data,
        )
        created = conn.execute("SELECT * FROM foods WHERE id = ?", (food_id,)).fetchone()
    return dict(created)


def update_food(maestri_db: MaestriDB, food_id: str, data: dict[str, Any]) -> dict[str, Any]:
    clean: dict[str, Any] = {}
    if "name" in data and data["name"] is not None:
        val = str(data["name"]).strip()
        if not val:
            raise ValueError("Nome do alimento não pode ser vazio.")
        clean["name"] = val
    if "store" in data and data["store"] is not None:
        clean["store"] = str(data["store"]).strip() or "Mercado"
    if "unit" in data and data["unit"] is not None:
        u = str(data["unit"]).strip().lower()
        if u not in VALID_FOOD_UNITS:
            raise ValueError(f"Unidade inválida: '{u}'. Use 'kg' ou 'un'.")
        clean["unit"] = u
    for col in FOOD_NUMERIC_FIELDS:
        if col in data and data[col] is not None:
            val = float(data[col])
            if col in ("yield_factor", "unit_weight_g") and val <= 0:
                raise ValueError(f"Campo '{col}' deve ser maior que zero.")
            if val < 0:
                raise ValueError(f"Campo '{col}' não pode ser negativo.")
            clean[col] = val

    with maestri_db.connect() as conn:
        cur = conn.execute("SELECT id FROM foods WHERE id = ?", (food_id,)).fetchone()
        if not cur:
            raise KeyError(f"Alimento '{food_id}' não encontrado.")
        if clean:
            sets = ", ".join(f"{c} = ?" for c in clean.keys())
            conn.execute(
                f"UPDATE foods SET {sets} WHERE id = ?",
                [*clean.values(), food_id],
            )
        updated = conn.execute("SELECT * FROM foods WHERE id = ?", (food_id,)).fetchone()
    return dict(updated)


def delete_food(maestri_db: MaestriDB, food_id: str) -> dict[str, Any]:
    with maestri_db.connect() as conn:
        cur = conn.execute("SELECT id FROM foods WHERE id = ?", (food_id,)).fetchone()
        if not cur:
            raise KeyError(f"Alimento '{food_id}' não encontrado.")
        conn.execute("DELETE FROM foods WHERE id = ?", (food_id,))
    return {"deleted": True, "id": food_id}


# ---------- Meal Plan CRUD & Daily Logs ----------


def list_meal_plan_items(maestri_db: MaestriDB) -> list[dict[str, Any]]:
    with maestri_db.connect() as conn:
        rows = conn.execute(
            "SELECT * FROM meal_plan_items ORDER BY sort_order ASC, id ASC"
        ).fetchall()
    return [
        {**dict(r), "is_extra": bool(r["is_extra"]), "enabled": bool(r["enabled"])}
        for r in rows
    ]


def create_meal_plan_item(maestri_db: MaestriDB, data: dict[str, Any]) -> dict[str, Any]:
    meal_key = _slugify(data.get("meal_key") or "extra", "extra")
    default_meal_name = MEAL_DEFAULT_ORDER.get(meal_key, (99, meal_key.replace("_", " ").title()))[1]
    meal_name = (data.get("meal_name") or default_meal_name).strip() or default_meal_name
    food_id = (data.get("food_id") or "").strip()
    if not food_id:
        raise ValueError("food_id é obrigatório.")

    base_qty = float(data.get("base_qty", 0.0))
    if base_qty <= 0:
        raise ValueError("base_qty deve ser maior que zero.")

    qty_unit = (data.get("qty_unit") or "g").strip().lower()
    if qty_unit not in VALID_QTY_UNITS:
        raise ValueError(f"qty_unit inválido: '{qty_unit}'. Use 'g', 'un' ou 'kg'.")

    scale_rule = (data.get("scale_rule") or "fixo").strip().lower()
    if scale_rule not in VALID_SCALE_RULES:
        raise ValueError(f"scale_rule inválido: '{scale_rule}'. Use {sorted(VALID_SCALE_RULES)}.")

    is_extra = 1 if data.get("is_extra") else 0
    enabled = 0 if data.get("enabled") is False else 1

    with maestri_db.connect() as conn:
        food = conn.execute("SELECT id FROM foods WHERE id = ?", (food_id,)).fetchone()
        if not food:
            raise ValueError(f"Alimento '{food_id}' não encontrado.")
        if data.get("sort_order") is not None:
            sort_order = int(data["sort_order"])
        else:
            mx = conn.execute(
                "SELECT COALESCE(MAX(sort_order), 0) AS mx FROM meal_plan_items WHERE meal_key = ?",
                (meal_key,),
            ).fetchone()["mx"]
            if mx == 0:
                mx = conn.execute(
                    "SELECT COALESCE(MAX(sort_order), 0) AS mx FROM meal_plan_items"
                ).fetchone()["mx"]
            sort_order = int(mx) + 1
        cur = conn.execute(
            """
            INSERT INTO meal_plan_items (
                meal_key, meal_name, food_id, base_qty, qty_unit,
                scale_rule, is_extra, enabled, sort_order
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (meal_key, meal_name, food_id, base_qty, qty_unit, scale_rule, is_extra, enabled, sort_order),
        )
        created = conn.execute("SELECT * FROM meal_plan_items WHERE id = ?", (cur.lastrowid,)).fetchone()
    return {**dict(created), "is_extra": bool(created["is_extra"]), "enabled": bool(created["enabled"])}


def update_meal_plan_item(maestri_db: MaestriDB, item_id: int, data: dict[str, Any]) -> dict[str, Any]:
    clean: dict[str, Any] = {}
    if "meal_key" in data and data["meal_key"] is not None:
        clean["meal_key"] = _slugify(str(data["meal_key"]), "extra")
    if "meal_name" in data and data["meal_name"] is not None:
        val = str(data["meal_name"]).strip()
        if val:
            clean["meal_name"] = val
    if "food_id" in data and data["food_id"] is not None:
        clean["food_id"] = str(data["food_id"]).strip()
    if "base_qty" in data and data["base_qty"] is not None:
        val = float(data["base_qty"])
        if val <= 0:
            raise ValueError("base_qty deve ser maior que zero.")
        clean["base_qty"] = val
    if "qty_unit" in data and data["qty_unit"] is not None:
        u = str(data["qty_unit"]).strip().lower()
        if u not in VALID_QTY_UNITS:
            raise ValueError(f"qty_unit inválido: '{u}'.")
        clean["qty_unit"] = u
    if "scale_rule" in data and data["scale_rule"] is not None:
        r = str(data["scale_rule"]).strip().lower()
        if r not in VALID_SCALE_RULES:
            raise ValueError(f"scale_rule inválido: '{r}'.")
        clean["scale_rule"] = r
    if "is_extra" in data and data["is_extra"] is not None:
        clean["is_extra"] = 1 if bool(data["is_extra"]) else 0
    if "enabled" in data and data["enabled"] is not None:
        clean["enabled"] = 1 if bool(data["enabled"]) else 0
    if "sort_order" in data and data["sort_order"] is not None:
        clean["sort_order"] = int(data["sort_order"])

    with maestri_db.connect() as conn:
        cur = conn.execute("SELECT * FROM meal_plan_items WHERE id = ?", (item_id,)).fetchone()
        if not cur:
            raise KeyError(f"Item de plano #{item_id} não encontrado.")
        if "food_id" in clean:
            f = conn.execute("SELECT id FROM foods WHERE id = ?", (clean["food_id"],)).fetchone()
            if not f:
                raise ValueError(f"Alimento '{clean['food_id']}' não encontrado.")
        if clean:
            sets = ", ".join(f"{c} = ?" for c in clean.keys())
            conn.execute(
                f"UPDATE meal_plan_items SET {sets} WHERE id = ?",
                [*clean.values(), item_id],
            )
        updated = conn.execute("SELECT * FROM meal_plan_items WHERE id = ?", (item_id,)).fetchone()
    return {**dict(updated), "is_extra": bool(updated["is_extra"]), "enabled": bool(updated["enabled"])}


def delete_meal_plan_item(maestri_db: MaestriDB, item_id: int) -> dict[str, Any]:
    with maestri_db.connect() as conn:
        cur = conn.execute("SELECT id FROM meal_plan_items WHERE id = ?", (item_id,)).fetchone()
        if not cur:
            raise KeyError(f"Item de plano #{item_id} não encontrado.")
        conn.execute("DELETE FROM meal_plan_items WHERE id = ?", (item_id,))
    return {"deleted": True, "id": item_id}


def get_daily_meal_logs(maestri_db: MaestriDB, log_date: str | None = None) -> dict[str, dict[str, Any]]:
    date_str = log_date or _today_str()
    with maestri_db.connect() as conn:
        rows = conn.execute(
            "SELECT * FROM daily_meal_logs WHERE log_date = ?", (date_str,)
        ).fetchall()
    return {
        r["meal_key"]: {
            "log_date": r["log_date"],
            "meal_key": r["meal_key"],
            "completed": bool(r["completed"]),
            "swapped_pts": bool(r["swapped_pts"]),
            "notes": r["notes"] or "",
            "updated_at": r["updated_at"],
        }
        for r in rows
    }


def upsert_daily_meal_log(
    maestri_db: MaestriDB,
    meal_key: str,
    log_date: str | None = None,
    completed: bool | None = None,
    swapped_pts: bool | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    date_str = log_date or _today_str()
    mkey = _slugify(meal_key, "extra")
    now = _now_iso()
    with maestri_db.connect() as conn:
        cur = conn.execute(
            "SELECT * FROM daily_meal_logs WHERE log_date = ? AND meal_key = ?",
            (date_str, mkey),
        ).fetchone()
        cur_completed = int(cur["completed"]) if cur else 0
        cur_swapped = int(cur["swapped_pts"]) if cur else 0
        cur_notes = (cur["notes"] or "") if cur else ""

        new_completed = (1 if completed else 0) if completed is not None else cur_completed
        new_swapped = (1 if swapped_pts else 0) if swapped_pts is not None else cur_swapped
        new_notes = str(notes) if notes is not None else cur_notes

        conn.execute(
            """
            INSERT INTO daily_meal_logs (log_date, meal_key, completed, swapped_pts, notes, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(log_date, meal_key) DO UPDATE SET
                completed = excluded.completed,
                swapped_pts = excluded.swapped_pts,
                notes = excluded.notes,
                updated_at = excluded.updated_at
            """,
            (date_str, mkey, new_completed, new_swapped, new_notes, now),
        )
    return {
        "log_date": date_str,
        "meal_key": mkey,
        "completed": bool(new_completed),
        "swapped_pts": bool(new_swapped),
        "notes": new_notes,
        "updated_at": now,
    }


# ---------- Micronutrients & Smart Alerts ----------


def list_micronutrient_targets(maestri_db: MaestriDB) -> list[dict[str, Any]]:
    with maestri_db.connect() as conn:
        rows = conn.execute(
            "SELECT * FROM micronutrient_targets ORDER BY sort_order ASC, key ASC"
        ).fetchall()
    return [dict(r) for r in rows]


def update_micronutrient_target(
    maestri_db: MaestriDB,
    key: str,
    data: dict[str, Any],
) -> dict[str, Any]:
    clean: dict[str, Any] = {}
    if "name" in data and data["name"] is not None:
        val = str(data["name"]).strip()
        if val:
            clean["name"] = val
    if "unit" in data and data["unit"] is not None:
        val = str(data["unit"]).strip()
        if val:
            clean["unit"] = val
    if "factor_per_kg" in data and data["factor_per_kg"] is not None:
        val = float(data["factor_per_kg"])
        if val <= 0:
            raise ValueError("factor_per_kg deve ser maior que zero.")
        clean["factor_per_kg"] = val
    if "ul_value" in data and data["ul_value"] is not None:
        val = float(data["ul_value"])
        if val <= 0:
            raise ValueError("ul_value deve ser maior que zero.")
        clean["ul_value"] = val
    if "sort_order" in data and data["sort_order"] is not None:
        clean["sort_order"] = int(data["sort_order"])

    with maestri_db.connect() as conn:
        cur = conn.execute("SELECT key FROM micronutrient_targets WHERE key = ?", (key,)).fetchone()
        if not cur:
            raise KeyError(f"Micronutriente '{key}' não encontrado.")
        if clean:
            sets = ", ".join(f"{c} = ?" for c in clean.keys())
            conn.execute(
                f"UPDATE micronutrient_targets SET {sets} WHERE key = ?",
                [*clean.values(), key],
            )
        updated = conn.execute("SELECT * FROM micronutrient_targets WHERE key = ?", (key,)).fetchone()
    return dict(updated)


def compute_micronutrients_report(
    maestri_db: MaestriDB,
    weight_kg: float,
    consumed_micros: dict[str, float],
) -> list[dict[str, Any]]:
    """
    Calcula os 13 micronutrientes vinculados ao Peso Ativo:
      Meta = Peso_Ativo * factor_per_kg
      Status: ACIMA UL (> ul_value), OTIMO (>= 95%), ADEQUADO (>= 75%), ATENCAO (< 75%)
    """
    targets = list_micronutrient_targets(maestri_db)
    report: list[dict[str, Any]] = []
    w = max(20.0, float(weight_kg))

    status_labels = {
        "ACIMA UL": "Acima do UL",
        "OTIMO": "Ótimo",
        "ADEQUADO": "Adequado",
        "ATENCAO": "Atenção",
    }

    for mt in targets:
        key = mt["key"]
        target_val = round(w * float(mt["factor_per_kg"]), 2)
        ul_val = float(mt["ul_value"])
        consumed = round(float(consumed_micros.get(key, 0.0)), 2)
        pct = round((consumed / target_val) * 100.0, 1) if target_val > 0 else 0.0
        deficit = round(consumed - target_val, 2)

        if ul_val > 0 and consumed > ul_val:
            status = "ACIMA UL"
        elif pct >= 95.0:
            status = "OTIMO"
        elif pct >= 75.0:
            status = "ADEQUADO"
        else:
            status = "ATENCAO"

        report.append(
            {
                "key": key,
                "name": mt["name"],
                "unit": mt["unit"],
                "factor_per_kg": float(mt["factor_per_kg"]),
                "consumed": consumed,
                "target": target_val,
                "ul": ul_val,
                "pct": pct,
                "deficit": deficit,
                "status": status,
                "status_label": status_labels[status],
            }
        )
    return report


def build_smart_alerts(
    micros_report: list[dict[str, Any]],
    caffeine_cutoff_hour: int = 16,
) -> list[dict[str, Any]]:
    by_key = {m["key"]: m for m in micros_report}
    alerts: list[dict[str, Any]] = []

    # 1. Sódio intrínseco + ~3g de sal
    na = by_key.get("sodium")
    if na:
        intrinsic_mg = na["consumed"]
        est_with_salt = round(intrinsic_mg + 1170.0, 0)  # ~3g sal refinado ≈ 1170 mg Na
        alerts.append(
            {
                "id": "sodium_salt",
                "type": "sodium",
                "severity": "info",
                "title": "Sódio Intrínseco + Sal de Cozinha (~3 g/dia)",
                "message": (
                    f"O plano fornece ~{intrinsic_mg:.0f} mg de sódio intrínseco dos alimentos "
                    f"(meta {na['target']:.0f} mg). Somando ~3 g de sal no preparo (~1.170 mg Na), "
                    f"o total fica em ~{est_with_salt:.0f} mg — dentro da faixa segura (UL {na['ul']:.0f} mg)."
                ),
                "related_micros": ["sodium"],
            }
        )

    # 2. Vitamina D + exposição solar
    vit_d = by_key.get("vit_d")
    if vit_d:
        alerts.append(
            {
                "id": "vit_d_sun",
                "type": "vitamin_d",
                "severity": "warning" if vit_d["pct"] < 75.0 else "info",
                "title": "Vitamina D — Exposição Solar Estratégica",
                "message": (
                    f"Ingestão alimentar em {vit_d['consumed']:.1f} {vit_d['unit']} ({vit_d['pct']:.0f}% da meta "
                    f"de {vit_d['target']:.1f} {vit_d['unit']}). Recomenda-se 15–20 min de sol direto "
                    f"3–4x/semana (braços/pernas) para síntese endógena adequada."
                ),
                "related_micros": ["vit_d"],
            }
        )

    # 3. Ferro + Taninos + Limão + Corte Cafeína
    iron = by_key.get("iron")
    vit_c = by_key.get("vit_c")
    iron_msg = ""
    if iron:
        iron_msg = f"Ferro diário em {iron['consumed']:.1f} mg ({iron['pct']:.0f}% da meta). "
    alerts.append(
        {
            "id": "iron_tannins_caffeine",
            "type": "absorption",
            "severity": "info",
            "title": "Ferro + Taninos & Corte de Cafeína",
            "message": (
                f"{iron_msg}Use suco de limão no prato (Vitamina C potencializa absorção do ferro vegetal), "
                f"evite chá verde/preto em janela de 1h antes/após almoço e jantar (taninos reduzem absorção) "
                f"e respeite o corte de cafeína após {caffeine_cutoff_hour:02d}h."
            ),
            "related_micros": ["iron", "vit_c"] if vit_c else ["iron"],
        }
    )

    # 4. Alertas dinâmicos para qualquer micro ACIMA UL ou outros em ATENÇÃO
    for m in micros_report:
        if m["status"] == "ACIMA UL":
            alerts.append(
                {
                    "id": f"ul_{m['key']}",
                    "type": "ul_exceeded",
                    "severity": "danger",
                    "title": f"{m['name']} Acima do Limite Seguro (UL)",
                    "message": (
                        f"Consumo atual de {m['consumed']:.1f} {m['unit']} ultrapassa o UL de "
                        f"{m['ul']:.1f} {m['unit']}. Revise porções ou suplementação."
                    ),
                    "related_micros": [m["key"]],
                }
            )

    low_others = [
        m for m in micros_report
        if m["status"] == "ATENCAO" and m["key"] not in ("sodium", "vit_d")
    ]
    if low_others:
        names = ", ".join(f"{m['name']} ({m['pct']:.0f}%)" for m in low_others)
        alerts.append(
            {
                "id": "low_micros_summary",
                "type": "deficit",
                "severity": "warning",
                "title": "Micronutrientes em Atenção (< 75%)",
                "message": f"Pontos para reforçar no plano: {names}.",
                "related_micros": [m["key"] for m in low_others],
            }
        )

    return alerts


# ---------- Plan Evaluation & Overview ----------


def _evaluate_plan(
    base_db: Database,
    maestri_db: MaestriDB,
    log_date: str | None = None,
    apply_daily_swaps: bool = True,
) -> dict[str, Any]:
    date_str = log_date or _today_str()
    bio_summary = get_biometrics_summary(base_db, maestri_db)
    weight_info = resolve_active_weight(base_db, maestri_db)
    active_weight_kg = float(weight_info["active_weight_kg"])
    get_kcal = float(bio_summary["metrics"]["get_kcal"])
    auto_scale_enabled = bool(bio_summary["profile"].get("auto_scale_enabled", True))

    modes = list_diet_modes(maestri_db)
    active_mode = next((m for m in modes if m["is_active"]), modes[0] if modes else get_active_diet_mode(maestri_db))
    targets = compute_macro_targets(active_weight_kg, get_kcal, active_mode)

    foods_map = get_foods_map(maestri_db)
    plan_items = list_meal_plan_items(maestri_db)
    scale_factors = compute_scale_factors(plan_items, foods_map, targets)
    daily_logs = get_daily_meal_logs(maestri_db, date_str) if apply_daily_swaps else {}
    pts_food = foods_map.get("pts")

    # Agrupar por refeição preservando ordem canônica
    meals_buckets: dict[str, dict[str, Any]] = {}
    for item in plan_items:
        is_enabled = bool(item["enabled"])
        food = foods_map.get(item["food_id"])
        if not food:
            continue

        mkey = item["meal_key"]
        if mkey not in meals_buckets:
            log = daily_logs.get(mkey, {})
            meals_buckets[mkey] = {
                "meal_key": mkey,
                "meal_name": item["meal_name"],
                "completed": bool(log.get("completed", False)),
                "swapped_pts": bool(log.get("swapped_pts", False)),
                "notes": log.get("notes", ""),
                "can_swap_pts": False,
                "items": [],
                "totals": {"kcal": 0.0, "protein": 0.0, "carbs": 0.0, "fat": 0.0, "fiber": 0.0, "cost": 0.0},
            }

        bucket = meals_buckets[mkey]
        rule = (item.get("scale_rule") or "fixo").lower()
        qty_unit = (item.get("qty_unit") or "g").lower()
        base_qty = float(item["base_qty"])

        if auto_scale_enabled and rule != "fixo":
            factor = scale_factors.get(rule, 1.0)
            scaled_qty = round_kitchen_qty(base_qty * factor, qty_unit)
        else:
            factor = 1.0
            scaled_qty = base_qty

        effective_food = food
        effective_qty = scaled_qty
        effective_unit = qty_unit
        is_swapped_pts = False

        if item["food_id"] == "frango":
            bucket["can_swap_pts"] = True
            if apply_daily_swaps and bucket["swapped_pts"] and pts_food and float(pts_food.get("protein") or 0) > 0:
                frango_grams = qty_to_grams(scaled_qty, qty_unit, food)
                frango_prot = frango_grams * (float(food.get("protein") or 0.0) / 100.0)
                pts_raw_g = (frango_prot / (float(pts_food["protein"]) / 100.0)) if frango_prot > 0 else 0.0
                effective_qty = round_kitchen_qty(pts_raw_g, "g")
                effective_unit = "g"
                effective_food = pts_food
                is_swapped_pts = True

        grams = qty_to_grams(effective_qty, effective_unit, effective_food)
        nut = compute_item_nutrients(grams, effective_food)
        cost = compute_item_cost(grams, effective_food)

        item_out = {
            "id": item["id"],
            "meal_key": mkey,
            "meal_name": item["meal_name"],
            "food_id": effective_food["id"],
            "food_name": effective_food["name"],
            "original_food_id": item["food_id"],
            "original_food_name": food["name"],
            "store": effective_food["store"],
            "base_qty": base_qty,
            "scaled_qty": scaled_qty,
            "qty": effective_qty,
            "qty_unit": effective_unit,
            "grams": round(grams, 1),
            "scale_rule": rule,
            "scale_factor_applied": round(factor, 3),
            "is_extra": bool(item["is_extra"]),
            "enabled": is_enabled,
            "is_swapped_pts": is_swapped_pts,
            "sort_order": item["sort_order"],
            "kcal": round(nut["kcal"], 1),
            "protein": round(nut["protein"], 1),
            "carbs": round(nut["carbs"], 1),
            "fat": round(nut["fat"], 1),
            "fiber": round(nut["fiber"], 1),
            "cost": round(cost, 2),
        }
        bucket["items"].append(item_out)
        if is_enabled:
            bucket["totals"]["kcal"] += nut["kcal"]
            bucket["totals"]["protein"] += nut["protein"]
            bucket["totals"]["carbs"] += nut["carbs"]
            bucket["totals"]["fat"] += nut["fat"]
            bucket["totals"]["fiber"] += nut["fiber"]
            bucket["totals"]["cost"] += cost

    # Ordenar refeições: canônicas primeiro, depois extras por ordem de aparição
    def _meal_sort_key(mk: str) -> tuple[int, str]:
        if mk in MEAL_DEFAULT_ORDER:
            return (MEAL_DEFAULT_ORDER[mk][0], mk)
        return (50, mk)

    meals_list: list[dict[str, Any]] = []
    totals = {"kcal": 0.0, "protein": 0.0, "carbs": 0.0, "fat": 0.0, "fiber": 0.0, "cost_daily": 0.0}
    consumed_micros: dict[str, float] = {k: 0.0 for k in MICRO_KEYS}

    for mkey in sorted(meals_buckets.keys(), key=_meal_sort_key):
        m = meals_buckets[mkey]
        # Acumular micros precisos apenas dos itens ativos (disponíveis) na refeição
        for it in m["items"]:
            if not it.get("enabled", True):
                continue
            ef = foods_map.get(it["food_id"])
            if ef:
                nut = compute_item_nutrients(it["grams"], ef)
                for mk in MICRO_KEYS:
                    consumed_micros[mk] += nut[mk]
        totals["kcal"] += m["totals"]["kcal"]
        totals["protein"] += m["totals"]["protein"]
        totals["carbs"] += m["totals"]["carbs"]
        totals["fat"] += m["totals"]["fat"]
        totals["fiber"] += m["totals"]["fiber"]
        totals["cost_daily"] += m["totals"]["cost"]

        m["totals"] = {
            "kcal": round(m["totals"]["kcal"], 1),
            "protein": round(m["totals"]["protein"], 1),
            "carbs": round(m["totals"]["carbs"], 1),
            "fat": round(m["totals"]["fat"], 1),
            "fiber": round(m["totals"]["fiber"], 1),
            "cost": round(m["totals"]["cost"], 2),
        }
        meals_list.append(m)

    totals = {
        "kcal": round(totals["kcal"], 1),
        "protein": round(totals["protein"], 1),
        "carbs": round(totals["carbs"], 1),
        "fat": round(totals["fat"], 1),
        "fiber": round(totals["fiber"], 1),
        "cost_daily": round(totals["cost_daily"], 2),
    }

    total_meals = len(meals_list)
    completed_meals = sum(1 for m in meals_list if m["completed"])
    adherence_pct = round((completed_meals / total_meals) * 100.0, 1) if total_meals > 0 else 0.0

    return {
        "date": date_str,
        "weight_kg": active_weight_kg,
        "get_kcal": get_kcal,
        "auto_scale_enabled": auto_scale_enabled,
        "active_mode": active_mode,
        "modes": modes,
        "targets": targets,
        "scale_factors": scale_factors,
        "meals": meals_list,
        "totals": totals,
        "completed_meals": completed_meals,
        "total_meals": total_meals,
        "adherence_pct": adherence_pct,
        "consumed_micros": consumed_micros,
        "foods_map": foods_map,
    }


def get_night_hunger_assistant(
    base_db: Database,
    maestri_db: MaestriDB,
    log_date: str | None = None,
    meals_override: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    if meals_override is None:
        ev = _evaluate_plan(base_db, maestri_db, log_date=log_date, apply_daily_swaps=True)
        meals = ev["meals"]
        date_str = ev["date"]
    else:
        meals = meals_override
        date_str = log_date or _today_str()

    pending = [m["meal_name"] for m in meals if not m["completed"]]
    all_meals_done = len(meals) > 0 and len(pending) == 0

    # Recomendações de chás zero cafeína do ChaDex (import lazy sem circularidade)
    recommended_teas: list[dict[str, Any]] = []
    try:
        from app.chadex import get_night_hunger_tea_recommendations

        recommended_teas = get_night_hunger_tea_recommendations(maestri_db, limit=5)
    except Exception:
        recommended_teas = []

    if all_meals_done:
        guidance = (
            "Todas as refeições do plano foram concluídas! Comece com um chá zero cafeína "
            "do ChaDex (efeito térmico + saciedade) e aguarde 15 minutos. Se a fome real persistir, "
            "escolha uma das opções de emergência controlada abaixo."
        )
    else:
        guidance = (
            f"Ainda há refeição(ões) pendente(s) hoje ({', '.join(pending)}). "
            "Priorize concluir seu plano antes de usar opções de emergência; se for tarde, "
            "um chá zero cafeína ajuda no controle."
        )

    return {
        "date": date_str,
        "all_meals_done": all_meals_done,
        "pending_meals": pending,
        "guidance": guidance,
        "recommended_teas": recommended_teas,
        "emergency_snacks": EMERGENCY_SNACKS,
    }


def get_nutrition_overview(
    base_db: Database,
    maestri_db: MaestriDB,
    log_date: str | None = None,
) -> dict[str, Any]:
    ev = _evaluate_plan(base_db, maestri_db, log_date=log_date, apply_daily_swaps=True)
    settings = maestri_db.get_settings()
    try:
        cutoff_hour = int(settings.get("caffeine_cutoff_hour", "16"))
    except ValueError:
        cutoff_hour = 16

    micros = compute_micronutrients_report(maestri_db, ev["weight_kg"], ev["consumed_micros"])
    smart_alerts = build_smart_alerts(micros, caffeine_cutoff_hour=cutoff_hour)
    night_hunger = get_night_hunger_assistant(
        base_db, maestri_db, log_date=ev["date"], meals_override=ev["meals"]
    )

    return {
        "date": ev["date"],
        "weight_kg": ev["weight_kg"],
        "get_kcal": ev["get_kcal"],
        "auto_scale_enabled": ev["auto_scale_enabled"],
        "active_mode": ev["active_mode"],
        "modes": ev["modes"],
        "targets": ev["targets"],
        "scale_factors": ev["scale_factors"],
        "meals": ev["meals"],
        "totals": ev["totals"],
        "completed_meals": ev["completed_meals"],
        "total_meals": ev["total_meals"],
        "adherence_pct": ev["adherence_pct"],
        "micros": micros,
        "smart_alerts": smart_alerts,
        "night_hunger": night_hunger,
    }


def get_micros_overview(
    base_db: Database,
    maestri_db: MaestriDB,
    log_date: str | None = None,
) -> dict[str, Any]:
    ev = _evaluate_plan(base_db, maestri_db, log_date=log_date, apply_daily_swaps=True)
    settings = maestri_db.get_settings()
    try:
        cutoff_hour = int(settings.get("caffeine_cutoff_hour", "16"))
    except ValueError:
        cutoff_hour = 16
    micros = compute_micronutrients_report(maestri_db, ev["weight_kg"], ev["consumed_micros"])
    smart_alerts = build_smart_alerts(micros, caffeine_cutoff_hour=cutoff_hour)
    return {
        "date": ev["date"],
        "weight_kg": ev["weight_kg"],
        "micros": micros,
        "smart_alerts": smart_alerts,
    }


# ---------- Dynamic Shopping Lists & Bulk Stock ----------


def set_salad_item_availability(
    maestri_db: MaestriDB,
    food_id: str,
    enabled: bool,
    meal_key: str | None = None,
    sync_all_meals: bool = True,
) -> dict[str, Any]:
    """
    Marca/desmarca disponibilidade de um ingrediente (ex.: item da Salada Mix).
    Quando sync_all_meals=True, sincroniza entre Almoço e Jantar (pois a salada é feita toda junta).
    """
    fid = str(food_id or "").strip()
    if not fid:
        raise ValueError("food_id é obrigatório.")
    flag = 1 if enabled else 0
    with maestri_db.connect() as conn:
        if sync_all_meals or not meal_key:
            cur = conn.execute(
                "UPDATE meal_plan_items SET enabled = ? WHERE food_id = ?",
                (flag, fid),
            )
        else:
            cur = conn.execute(
                "UPDATE meal_plan_items SET enabled = ? WHERE food_id = ? AND meal_key = ?",
                (flag, fid, meal_key),
            )
        updated = cur.rowcount
    return {"food_id": fid, "enabled": bool(flag), "updated_rows": updated}


def set_all_salad_availability(
    maestri_db: MaestriDB,
    food_ids: list[str],
    enabled: bool = True,
) -> dict[str, Any]:
    flag = 1 if enabled else 0
    clean = [str(f).strip() for f in food_ids if str(f).strip()]
    updated = 0
    with maestri_db.connect() as conn:
        for fid in clean:
            cur = conn.execute(
                "UPDATE meal_plan_items SET enabled = ? WHERE food_id = ?",
                (flag, fid),
            )
            updated += cur.rowcount
    return {"enabled": bool(flag), "updated_rows": updated}


def apply_salad_portion_adjustments(
    maestri_db: MaestriDB,
    adjustments: list[dict[str, Any]],
) -> dict[str, Any]:
    """Aplica ajustes de gramagem sugeridos pela IA nos itens da salada (Almoço e Jantar)."""
    applied = 0
    details: list[dict[str, Any]] = []
    with maestri_db.connect() as conn:
        for adj in adjustments:
            fid = str(adj.get("food_id") or "").strip()
            raw_qty = adj.get("new_base_qty", adj.get("suggested_qty_g"))
            if not fid or raw_qty is None:
                continue
            qty = max(5.0, float(round_kitchen_qty(float(raw_qty), "g")))
            cur = conn.execute(
                "UPDATE meal_plan_items SET base_qty = ?, enabled = 1 WHERE food_id = ?",
                (qty, fid),
            )
            if cur.rowcount > 0:
                applied += 1
                details.append({"food_id": fid, "new_base_qty": qty, "updated_rows": cur.rowcount})
    return {"ok": True, "applied_count": applied, "details": details}


def get_bulk_stock_map(maestri_db: MaestriDB) -> dict[str, dict[str, Any]]:
    with maestri_db.connect() as conn:
        rows = conn.execute("SELECT * FROM bulk_stock").fetchall()
    return {r["food_id"]: dict(r) for r in rows}


def update_bulk_stock(maestri_db: MaestriDB, food_id: str, bought_g: float) -> dict[str, Any]:
    qty = max(0.0, float(bought_g))
    now = _now_iso()
    with maestri_db.connect() as conn:
        food = conn.execute("SELECT id, name FROM foods WHERE id = ?", (food_id,)).fetchone()
        if not food:
            raise KeyError(f"Alimento '{food_id}' não encontrado.")
        conn.execute(
            """
            INSERT INTO bulk_stock (food_id, bought_g, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(food_id) DO UPDATE SET
                bought_g = excluded.bought_g,
                updated_at = excluded.updated_at
            """,
            (food_id, qty, now),
        )
    return {"food_id": food_id, "name": food["name"], "bought_g": qty, "updated_at": now}


def get_shopping_list(
    base_db: Database,
    maestri_db: MaestriDB,
    days: int = 7,
) -> dict[str, Any]:
    """
    Lista de compras dinâmica para 7, 15 ou 30 dias (ou qualquer período):
    - Mercado/Feira: aplica yield_factor (bruto = pronto / yield_factor),
      arredonda sugestão para cima em 0.1 kg ou 1 un, calcula custo.
    - Loja a Granel: gramas exatas, sugestão arredondada de 50 em 50 g,
      cruza com bulk_stock (bought_g) e calcula previsão de duração em dias.
    """
    period_days = max(1, min(90, int(days)))
    ev = _evaluate_plan(base_db, maestri_db, apply_daily_swaps=False)
    foods_map = ev["foods_map"]
    stock_map = get_bulk_stock_map(maestri_db)

    daily_ready_by_food: dict[str, float] = {}
    for meal in ev["meals"]:
        for it in meal["items"]:
            fid = it["food_id"]
            daily_ready_by_food[fid] = daily_ready_by_food.get(fid, 0.0) + float(it["grams"])

    market_items: list[dict[str, Any]] = []
    bulk_items: list[dict[str, Any]] = []
    market_total_cost = 0.0
    bulk_total_cost = 0.0
    market_exact_cost = 0.0
    bulk_exact_cost = 0.0

    # Incluir todos os alimentos usados no plano + eventuais itens de granel com estoque registrado
    all_food_ids = set(daily_ready_by_food.keys()) | {
        fid for fid, f in foods_map.items() if (f.get("store") or "").lower() == "granel" and fid in stock_map
    }

    for fid in sorted(all_food_ids, key=lambda x: (foods_map.get(x, {}).get("store", ""), foods_map.get(x, {}).get("name", x))):
        food = foods_map.get(fid)
        if not food:
            continue
        daily_ready_g = daily_ready_by_food.get(fid, 0.0)
        yf = max(0.05, float(food.get("yield_factor") or 1.0))
        daily_raw_g = daily_ready_g / yf
        period_ready_g = daily_ready_g * period_days
        period_raw_g = daily_raw_g * period_days
        price = float(food.get("price") or 0.0)
        store = food.get("store") or "Mercado"

        if store.lower() == "granel":
            exact_g = round(period_raw_g, 1)
            suggested_g = float(math.ceil(exact_g / 50.0) * 50) if exact_g > 0 else 0.0
            est_cost = round((suggested_g / 1000.0) * price, 2)
            ex_cost = round((exact_g / 1000.0) * price, 2)
            stock_entry = stock_map.get(fid)
            bought_g = float(stock_entry["bought_g"]) if stock_entry else 0.0
            days_duration = round(bought_g / daily_raw_g, 1) if daily_raw_g > 0 else None

            bulk_total_cost += est_cost
            bulk_exact_cost += ex_cost
            bulk_items.append(
                {
                    "food_id": fid,
                    "name": food["name"],
                    "store": store,
                    "price_per_kg": price,
                    "daily_g": round(daily_raw_g, 1),
                    "exact_g": exact_g,
                    "suggested_g": suggested_g,
                    "estimated_cost": est_cost,
                    "exact_cost": ex_cost,
                    "bought_g": bought_g,
                    "days_remaining": days_duration,
                    "needs_restock": bool(days_duration is not None and days_duration < period_days),
                }
            )
        else:
            if daily_ready_g <= 0:
                continue
            unit = food.get("unit") or "kg"
            if unit == "un":
                unit_w = max(1.0, float(food.get("unit_weight_g") or 50.0))
                exact_qty = round(period_raw_g / unit_w, 2)
                suggested_qty = float(max(1, math.ceil(exact_qty)))
                est_cost = round(suggested_qty * price, 2)
                ex_cost = round(exact_qty * price, 2)
                qty_unit = "un"
            else:
                exact_qty = round(period_raw_g / 1000.0, 3)
                suggested_qty = round(max(0.1, math.ceil(exact_qty * 10.0) / 10.0), 1)
                est_cost = round(suggested_qty * price, 2)
                ex_cost = round(exact_qty * price, 2)
                qty_unit = "kg"

            market_total_cost += est_cost
            market_exact_cost += ex_cost
            market_items.append(
                {
                    "food_id": fid,
                    "name": food["name"],
                    "store": store,
                    "unit": qty_unit,
                    "price": price,
                    "yield_factor": yf,
                    "daily_ready_g": round(daily_ready_g, 1),
                    "period_ready_g": round(period_ready_g, 1),
                    "period_raw_g": round(period_raw_g, 1),
                    "exact_qty": exact_qty,
                    "suggested_qty": suggested_qty,
                    "estimated_cost": est_cost,
                    "exact_cost": ex_cost,
                }
            )

    market_total_cost = round(market_total_cost, 2)
    bulk_total_cost = round(bulk_total_cost, 2)
    grand_total_cost = round(market_total_cost + bulk_total_cost, 2)

    from app.chadex_v3 import get_tea_restock_shopping_items
    tea_restock_items = get_tea_restock_shopping_items(maestri_db)
    tea_restock_total_cost = round(sum(float(x.get("estimated_cost") or 0.0) for x in tea_restock_items), 2)

    return {
        "days": period_days,
        "weight_kg": ev["weight_kg"],
        "active_mode": ev["active_mode"]["name"],
        "auto_scale_enabled": ev["auto_scale_enabled"],
        "market_items": market_items,
        "market_total_cost": market_total_cost,
        "market_exact_cost": round(market_exact_cost, 2),
        "bulk_items": bulk_items,
        "bulk_total_cost": bulk_total_cost,
        "bulk_exact_cost": round(bulk_exact_cost, 2),
        "grand_total_cost": grand_total_cost,
        "grand_exact_cost": round(market_exact_cost + bulk_exact_cost, 2),
        "daily_cost_exact": ev["totals"]["cost_daily"],
        "tea_restock_items": tea_restock_items,
        "tea_restock_total_cost": tea_restock_total_cost,
    }


# ---------- Prep Protocols & Germination Timer ----------


def _enrich_prep_row(row: dict[str, Any]) -> dict[str, Any]:
    try:
        state = json.loads(row.get("state_json") or "{}")
    except Exception:
        state = {}

    started_at = row.get("started_at")
    timer_info: dict[str, Any] | None = None
    target_hours = state.get("target_hours")

    if target_hours is not None or row["id"] == "broto_lentilha":
        target_h = float(target_hours or 54.0)
        min_h = float(state.get("min_hours", 48.0))
        max_h = float(state.get("max_hours", 60.0))
        elapsed_h = 0.0
        window_status = "nao_iniciado"
        if started_at:
            try:
                st_dt = datetime.fromisoformat(started_at)
                now_dt = datetime.now(timezone.utc).astimezone()
                if st_dt.tzinfo is None:
                    st_dt = st_dt.replace(tzinfo=now_dt.tzinfo)
                elapsed_h = max(0.0, (now_dt - st_dt).total_seconds() / 3600.0)
                if elapsed_h < min_h:
                    window_status = "em_andamento"
                elif elapsed_h <= max_h:
                    window_status = "pronto_para_colher"
                else:
                    window_status = "passou_janela"
            except Exception:
                window_status = "em_andamento"

        timer_info = {
            "started_at": started_at,
            "elapsed_hours": round(elapsed_h, 1),
            "target_hours": target_h,
            "min_hours": min_h,
            "max_hours": max_h,
            "remaining_to_min_hours": round(max(0.0, min_h - elapsed_h), 1) if started_at else min_h,
            "remaining_to_target_hours": round(max(0.0, target_h - elapsed_h), 1) if started_at else target_h,
            "progress_pct": round(min(100.0, (elapsed_h / target_h) * 100.0), 1) if (started_at and target_h > 0) else 0.0,
            "window_status": window_status,
            "is_ready": window_status in ("pronto_para_colher", "passou_janela"),
        }

    return {
        "id": row["id"],
        "title": row["title"],
        "started_at": started_at,
        "state": state,
        "timer": timer_info,
        "updated_at": row["updated_at"],
    }


def list_prep_protocols(maestri_db: MaestriDB) -> list[dict[str, Any]]:
    with maestri_db.connect() as conn:
        rows = conn.execute("SELECT * FROM prep_protocols ORDER BY id ASC").fetchall()
    return [_enrich_prep_row(dict(r)) for r in rows]


def update_prep_protocol(
    maestri_db: MaestriDB,
    prep_id: str,
    started_at: str | None = None,
    reset_timer: bool = False,
    start_now: bool = False,
    state: dict[str, Any] | None = None,
    title: str | None = None,
) -> dict[str, Any]:
    now = _now_iso()
    with maestri_db.connect() as conn:
        cur = conn.execute("SELECT * FROM prep_protocols WHERE id = ?", (prep_id,)).fetchone()
        if not cur:
            # Permite criar protocolo novo de forma idempotente se vier título
            if not title:
                raise KeyError(f"Protocolo de preparo '{prep_id}' não encontrado.")
            init_started = now if start_now else (None if reset_timer else started_at)
            state_json = json.dumps(state or {}, ensure_ascii=False)
            conn.execute(
                """
                INSERT INTO prep_protocols (id, title, started_at, state_json, updated_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (prep_id, title.strip(), init_started, state_json, now),
            )
            created = conn.execute("SELECT * FROM prep_protocols WHERE id = ?", (prep_id,)).fetchone()
            return _enrich_prep_row(dict(created))

        new_title = title.strip() if (title is not None and title.strip()) else cur["title"]
        if reset_timer:
            new_started = None
        elif start_now:
            new_started = now
        elif started_at is not None:
            new_started = started_at if started_at != "" else None
        else:
            new_started = cur["started_at"]

        if state is not None:
            try:
                old_state = json.loads(cur["state_json"] or "{}")
            except Exception:
                old_state = {}
            merged_state = {**old_state, **state}
            new_state_json = json.dumps(merged_state, ensure_ascii=False)
        else:
            new_state_json = cur["state_json"]

        conn.execute(
            """
            UPDATE prep_protocols
            SET title = ?, started_at = ?, state_json = ?, updated_at = ?
            WHERE id = ?
            """,
            (new_title, new_started, new_state_json, now, prep_id),
        )
        updated = conn.execute("SELECT * FROM prep_protocols WHERE id = ?", (prep_id,)).fetchone()
    return _enrich_prep_row(dict(updated))
