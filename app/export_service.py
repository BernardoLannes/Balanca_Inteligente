from __future__ import annotations

import csv
from datetime import datetime, timezone
import io
import json
import math
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from app.biometrics import get_biometrics_summary
from app.database import Database
from app.maestri_db import MaestriDB


EXPORT_SCHEMA_VERSION = "1.0"

EXPORT_TABLE_ORDER: tuple[str, ...] = (
    "maestri_biometrics",
    "diet_modes",
    "foods",
    "micronutrient_targets",
    "bulk_stock",
    "meal_plan_items",
    "daily_meal_logs",
    "daily_hydration_logs",
    "prep_protocols",
    "exercises",
    "workout_templates",
    "workout_sessions",
    "workout_sets",
    "tea_jars",
    "tea_custom_blends",
    "tea_blend_logs",
    "tea_tasting_logs",
    "tea_quests",
    "tea_jar_purchases",
    "tea_cold_brews",
    "maestri_settings",
)

TABLE_COLUMNS: dict[str, tuple[str, ...]] = {
    "maestri_biometrics": (
        "id", "profile_id", "weight_source", "manual_weight_kg", "reference_weight_kg",
        "reference_date", "target_weight_kg", "goal_title", "goal_deadline", "height_cm",
        "age", "sex", "activity_level", "custom_activity_factor", "body_fat_pct",
        "water_ml_per_kg", "water_bonus_ml", "auto_scale_enabled", "updated_at",
    ),
    "diet_modes": (
        "id", "name", "cal_adjust_pct", "protein_g_per_kg", "fat_g_per_kg", "is_active", "sort_order",
    ),
    "foods": (
        "id", "name", "store", "unit", "price", "yield_factor", "unit_weight_g",
        "kcal", "protein", "carbs", "fat", "fiber", "omega3", "calcium", "iron",
        "magnesium", "potassium", "zinc", "sodium", "vit_c", "vit_d", "vit_b12",
        "vit_a", "folate", "vit_e",
    ),
    "micronutrient_targets": ("key", "name", "unit", "factor_per_kg", "ul_value", "sort_order"),
    "bulk_stock": ("food_id", "bought_g", "updated_at"),
    "meal_plan_items": (
        "id", "meal_key", "meal_name", "food_id", "base_qty", "qty_unit",
        "scale_rule", "is_extra", "enabled", "sort_order",
    ),
    "daily_meal_logs": ("log_date", "meal_key", "completed", "swapped_pts", "notes", "updated_at"),
    "daily_hydration_logs": ("log_date", "water_ml", "updated_at"),
    "prep_protocols": ("id", "title", "started_at", "state_json", "updated_at"),
    "exercises": (
        "id", "name", "modality", "muscle_group", "default_sets", "default_reps", "default_rest_sec", "notes",
    ),
    "workout_templates": ("id", "name", "modality", "exercise_ids_json"),
    "workout_sessions": (
        "id", "session_date", "modality", "title", "template_id", "duration_min",
        "distance_km", "pace_min_km", "avg_rpe_p", "avg_exec_e", "weather_rescheduled",
        "reschedule_note", "notes", "created_at",
    ),
    "workout_sets": (
        "id", "session_id", "exercise_id", "exercise_name", "set_number",
        "reps", "load_kg", "rpe_p", "exec_e", "notes",
    ),
    "tea_jars": (
        "id", "name", "group_type", "caffeine", "temp_c", "steep_min",
        "bought_g", "consumed_g", "price_per_kg", "dose_g", "base_dose_g",
        "can_act_as_base", "decoction_mode", "decoction_min", "dose_base_free_g",
        "low_stock_alert_g", "flavor_tags_json", "notes", "lot_code", "expires_at",
    ),
    "tea_custom_blends": (
        "id", "name", "rarity", "xp_rarity", "base_id", "ingredient_ids_json",
        "description", "is_boss", "created_at",
        "canonical_signature", "subtitle_description", "architecture", "has_base",
        "ingredients_json", "prep_method", "water_ml", "temp_c",
        "decoction_sec", "steep_sec", "ideal_shift", "version", "parent_blend_id", "is_favorite", "prep_tips",
    ),
    "tea_blend_logs": (
        "blend_id", "rating", "best_score", "aroma", "flavor", "satiety", "balance", "mode",
        "times_drunk", "unlocked_at", "notes", "quick_tags_json", "is_favorite",
        "refinement_xp_bonus", "version_tested", "prep_tips", "updated_at",
    ),
    "tea_tasting_logs": (
        "id", "blend_id", "version_tested", "brewed_at", "served_mode",
        "actual_temp_c", "actual_steep_sec", "used_decoction",
        "overall_score", "aroma_score", "flavor_score", "satiety_score", "balance_score",
        "quick_tags_json", "notes", "xp_awarded",
        "volume_ml", "infusion_number", "prep_style", "body_score", "sweetness_score", "acidity_score", "bitterness_score",
    ),
    "tea_quests": (
        "id", "title", "description", "quest_type", "criteria_json",
        "progress", "target", "xp_reward", "status", "expires_at", "created_at", "completed_at",
    ),
    "tea_jar_purchases": (
        "id", "jar_id", "purchased_at", "grams_added", "price_per_kg",
        "total_cost_brl", "source", "lot_code", "expires_at", "notes",
    ),
    "tea_cold_brews": (
        "id", "blend_id", "blend_name", "volume_ml", "started_at",
        "ready_at", "duration_hours", "status", "notes",
    ),
    "maestri_settings": ("key", "value"),
}

TABLE_PK: dict[str, tuple[str, ...]] = {
    "maestri_biometrics": ("id",),
    "diet_modes": ("id",),
    "foods": ("id",),
    "micronutrient_targets": ("key",),
    "bulk_stock": ("food_id",),
    "meal_plan_items": ("id",),
    "daily_meal_logs": ("log_date", "meal_key"),
    "daily_hydration_logs": ("log_date",),
    "prep_protocols": ("id",),
    "exercises": ("id",),
    "workout_templates": ("id",),
    "workout_sessions": ("id",),
    "workout_sets": ("id",),
    "tea_jars": ("id",),
    "tea_custom_blends": ("id",),
    "tea_blend_logs": ("blend_id",),
    "tea_tasting_logs": ("id",),
    "tea_quests": ("id",),
    "tea_jar_purchases": ("id",),
    "tea_cold_brews": ("id",),
    "maestri_settings": ("key",),
}

REQUIRED_FIELDS: dict[str, tuple[str, ...]] = {
    "diet_modes": ("id", "name"),
    "foods": ("id", "name"),
    "micronutrient_targets": ("key", "name"),
    "bulk_stock": ("food_id",),
    "meal_plan_items": ("meal_key", "meal_name", "food_id", "base_qty"),
    "daily_meal_logs": ("log_date", "meal_key"),
    "daily_hydration_logs": ("log_date",),
    "prep_protocols": ("id", "title"),
    "exercises": ("id", "name"),
    "workout_templates": ("id", "name"),
    "workout_sessions": ("session_date", "modality"),
    "workout_sets": ("session_id", "exercise_id", "exercise_name"),
    "tea_jars": ("id", "name", "group_type"),
    "tea_custom_blends": ("id", "name", "ingredient_ids_json"),
    "tea_blend_logs": ("blend_id",),
    "maestri_settings": ("key",),
}

VALID_CSV_TABLES: tuple[str, ...] = ("foods", "shopping", "workouts", "tea_jars", "chadex")


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


# ---------- Shared Data Builders (Shopping, Workouts, ChaDex) ----------


def _compute_shopping_rows(maestri_db: MaestriDB, days: int = 7) -> list[dict[str, Any]]:
    """Calcula a lista de compras (Mercado/Feira vs Granel) para N dias a partir do plano alimentar."""
    d_mult = max(1, int(days))
    with maestri_db.connect() as conn:
        foods = {r["id"]: dict(r) for r in conn.execute("SELECT * FROM foods").fetchall()}
        plan = conn.execute(
            "SELECT * FROM meal_plan_items WHERE enabled = 1 AND is_extra = 0 ORDER BY sort_order ASC"
        ).fetchall()
        stock_map = {
            r["food_id"]: float(r["bought_g"])
            for r in conn.execute("SELECT food_id, bought_g FROM bulk_stock").fetchall()
        }

    daily_ready_g: dict[str, float] = {}
    daily_units: dict[str, float] = {}
    for item in plan:
        fid = item["food_id"]
        f = foods.get(fid)
        if not f:
            continue
        qty = float(item["base_qty"])
        if item["qty_unit"] == "un":
            daily_units[fid] = daily_units.get(fid, 0.0) + qty
            daily_ready_g[fid] = daily_ready_g.get(fid, 0.0) + qty * float(f.get("unit_weight_g") or 50.0)
        else:
            daily_ready_g[fid] = daily_ready_g.get(fid, 0.0) + qty

    rows: list[dict[str, Any]] = []
    for fid, ready_day_g in sorted(daily_ready_g.items(), key=lambda kv: (foods[kv[0]]["store"], foods[kv[0]]["name"])):
        f = foods[fid]
        store = f["store"]
        unit = f["unit"]
        price = float(f["price"])
        yf = max(0.1, float(f.get("yield_factor") or 1.0))
        ready_period_g = round(ready_day_g * d_mult, 1)

        if store.lower() == "granel":
            # Loja a granel: arredonda de 50 em 50 g
            raw_period_g = ready_period_g / yf
            buy_g = math.ceil(raw_period_g / 50.0) * 50.0
            buy_qty = round(buy_g, 0)
            buy_unit = "g"
            est_cost = round((buy_g / 1000.0) * price, 2)
            stock_g = round(stock_map.get(fid, 0.0), 1)
            daily_raw_g = ready_day_g / yf
            days_left = round(stock_g / daily_raw_g, 1) if daily_raw_g > 0 else None
        elif unit == "un":
            units_period = daily_units.get(fid, ready_period_g / max(1.0, float(f.get("unit_weight_g") or 50.0))) * d_mult if fid in daily_units else (ready_period_g / max(1.0, float(f.get("unit_weight_g") or 50.0)))
            buy_qty = float(math.ceil(units_period))
            buy_unit = "un"
            est_cost = round(buy_qty * price, 2)
            stock_g = None
            days_left = None
        else:
            # Mercado / Feira (kg): aplica yield_factor e arredonda para cima em 0.1 kg
            raw_kg = (ready_period_g / yf) / 1000.0
            buy_qty = round(math.ceil(raw_kg * 10.0) / 10.0, 2)
            buy_unit = "kg"
            est_cost = round(buy_qty * price, 2)
            stock_g = None
            days_left = None

        rows.append(
            {
                "food_id": fid,
                "name": f["name"],
                "store": store,
                "days": d_mult,
                "ready_period_g": ready_period_g,
                "yield_factor": yf,
                "buy_qty": buy_qty,
                "buy_unit": buy_unit,
                "unit_price": price,
                "estimated_cost_brl": est_cost,
                "stock_g": stock_g,
                "stock_days_remaining": days_left,
            }
        )
    return rows


def _fetch_flattened_workouts(maestri_db: MaestriDB) -> list[dict[str, Any]]:
    with maestri_db.connect() as conn:
        sessions = conn.execute(
            "SELECT * FROM workout_sessions ORDER BY session_date DESC, id DESC"
        ).fetchall()
        sets_rows = conn.execute(
            "SELECT * FROM workout_sets ORDER BY session_id DESC, set_number ASC, id ASC"
        ).fetchall()

    sets_by_sid: dict[int, list[dict[str, Any]]] = {}
    for st in sets_rows:
        sets_by_sid.setdefault(int(st["session_id"]), []).append(dict(st))

    flat: list[dict[str, Any]] = []
    for s in sessions:
        sd = dict(s)
        sid = int(sd["id"])
        st_list = sets_by_sid.get(sid, [])
        if not st_list:
            flat.append(
                {
                    "session_id": sid,
                    "session_date": sd["session_date"],
                    "modality": sd["modality"],
                    "title": sd["title"],
                    "duration_min": sd["duration_min"],
                    "distance_km": sd["distance_km"],
                    "pace_min_km": sd["pace_min_km"],
                    "avg_rpe_p": sd["avg_rpe_p"],
                    "avg_exec_e": sd["avg_exec_e"],
                    "weather_rescheduled": bool(sd["weather_rescheduled"]),
                    "reschedule_note": sd["reschedule_note"],
                    "exercise_id": "",
                    "exercise_name": "",
                    "set_number": "",
                    "reps": "",
                    "load_kg": "",
                    "rpe_p": "",
                    "exec_e": "",
                    "notes": sd["notes"],
                }
            )
        else:
            for st in st_list:
                flat.append(
                    {
                        "session_id": sid,
                        "session_date": sd["session_date"],
                        "modality": sd["modality"],
                        "title": sd["title"],
                        "duration_min": sd["duration_min"],
                        "distance_km": sd["distance_km"],
                        "pace_min_km": sd["pace_min_km"],
                        "avg_rpe_p": sd["avg_rpe_p"],
                        "avg_exec_e": sd["avg_exec_e"],
                        "weather_rescheduled": bool(sd["weather_rescheduled"]),
                        "reschedule_note": sd["reschedule_note"],
                        "exercise_id": st["exercise_id"],
                        "exercise_name": st["exercise_name"],
                        "set_number": st["set_number"],
                        "reps": st["reps"],
                        "load_kg": st["load_kg"],
                        "rpe_p": st["rpe_p"],
                        "exec_e": st["exec_e"],
                        "notes": st["notes"] or sd["notes"],
                    }
                )
    return flat


def _fetch_tea_jars_rows(maestri_db: MaestriDB) -> list[dict[str, Any]]:
    with maestri_db.connect() as conn:
        rows = conn.execute("SELECT * FROM tea_jars ORDER BY group_type ASC, name ASC").fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        d = dict(r)
        bought = float(d["bought_g"] or 0.0)
        consumed = float(d["consumed_g"] or 0.0)
        remaining = round(max(0.0, bought - consumed), 2)
        pct_rem = round((remaining / bought) * 100.0, 1) if bought > 0 else 0.0
        dose = float(d["dose_g"] or 0.5)
        cups_left = int(remaining // dose) if dose > 0 else 0
        out.append(
            {
                **d,
                "remaining_g": remaining,
                "remaining_pct": pct_rem,
                "estimated_cups_left": cups_left,
            }
        )
    return out


def _fetch_chadex_rows(maestri_db: MaestriDB) -> list[dict[str, Any]]:
    static_map: dict[str, dict[str, Any]] = {}
    try:
        from app.chadex import STATIC_CATALOG as _CHADEX_CATALOG  # type: ignore[import-not-found]
        static_map = {b["id"]: b for b in _CHADEX_CATALOG}
    except Exception:
        static_map = {}

    with maestri_db.connect() as conn:
        custom_map = {
            r["id"]: dict(r)
            for r in conn.execute("SELECT * FROM tea_custom_blends").fetchall()
        }
        logs = conn.execute(
            "SELECT * FROM tea_blend_logs ORDER BY rating DESC, times_drunk DESC, blend_id ASC"
        ).fetchall()

    seen_ids: set[str] = set()
    rows: list[dict[str, Any]] = []
    for log in logs:
        bid = log["blend_id"]
        seen_ids.add(bid)
        cb = custom_map.get(bid)
        sb = static_map.get(bid)
        rows.append(
            {
                "blend_id": bid,
                "name": cb["name"] if cb else (sb["name"] if sb else bid),
                "rarity": cb["rarity"] if cb else (sb["rarity"] if sb else "Desbloqueado"),
                "is_boss": bool(cb["is_boss"]) if cb else False,
                "status": "Desbloqueado",
                "rating": log["rating"],
                "aroma": log["aroma"],
                "flavor": log["flavor"],
                "satiety": log["satiety"],
                "mode": log["mode"],
                "times_drunk": log["times_drunk"],
                "unlocked_at": log["unlocked_at"],
                "notes": log["notes"],
            }
        )

    for bid, cb in custom_map.items():
        if bid in seen_ids:
            continue
        rows.append(
            {
                "blend_id": bid,
                "name": cb["name"],
                "rarity": cb["rarity"],
                "is_boss": bool(cb["is_boss"]),
                "status": "Bloqueado",
                "rating": None,
                "aroma": None,
                "flavor": None,
                "satiety": None,
                "mode": "Quente",
                "times_drunk": 0,
                "unlocked_at": None,
                "notes": cb["description"],
            }
        )
    return rows


# ---------- 1. Complete JSON Export & Idempotent Import ----------


def export_maestri_json(base_db: Database, maestri_db: MaestriDB) -> dict[str, Any]:
    """
    Exporta backup completo de todos os módulos Maestri em JSON.
    Por segurança, NUNCA exporta `gemini_api_key` em texto plano.
    """
    tables: dict[str, list[dict[str, Any]]] = {}
    with maestri_db.connect() as conn:
        for tbl in EXPORT_TABLE_ORDER:
            rows = conn.execute(f"SELECT * FROM {tbl}").fetchall()
            cleaned: list[dict[str, Any]] = []
            for r in rows:
                d = dict(r)
                if tbl == "maestri_settings" and d.get("key") == "gemini_api_key":
                    continue
                cleaned.append(d)
            tables[tbl] = cleaned

    bio_summary = get_biometrics_summary(base_db, maestri_db)
    return {
        "schema_version": EXPORT_SCHEMA_VERSION,
        "exported_at": _now_iso(),
        "biometrics_summary": bio_summary.get("metrics"),
        "tables": tables,
    }


def _validate_import_payload(payload: Any) -> dict[str, list[dict[str, Any]]]:
    if not isinstance(payload, dict):
        raise ValueError("Payload JSON de importação deve ser um objeto.")

    raw_tables = payload.get("tables") if isinstance(payload.get("tables"), dict) else payload
    if not isinstance(raw_tables, dict):
        raise ValueError("Estrutura 'tables' inválida no JSON de importação.")

    recognized: dict[str, list[dict[str, Any]]] = {}
    for tbl in EXPORT_TABLE_ORDER:
        if tbl not in raw_tables:
            continue
        rows = raw_tables[tbl]
        if not isinstance(rows, list):
            raise ValueError(f"Tabela '{tbl}' deve ser uma lista de registros.")
        req = REQUIRED_FIELDS.get(tbl, ())
        for idx, row in enumerate(rows):
            if not isinstance(row, dict):
                raise ValueError(f"Registro #{idx} da tabela '{tbl}' deve ser um objeto JSON.")
            for field in req:
                if row.get(field) is None or (isinstance(row.get(field), str) and not row[field].strip()):
                    raise ValueError(f"Campo obrigatório '{field}' ausente em '{tbl}[{idx}]'.")
        recognized[tbl] = rows

    if not recognized:
        raise ValueError("Nenhuma tabela reconhecida encontrada no JSON de importação.")
    return recognized


def import_maestri_json(maestri_db: MaestriDB, payload: dict[str, Any]) -> dict[str, Any]:
    """
    Importa JSON completo do Ecossistema Maestri de forma idempotente e transacional.
    Valida antes de persistir e protege `gemini_api_key` de sobrescrita acidental.
    """
    tables = _validate_import_payload(payload)
    now = _now_iso()
    counts: dict[str, int] = {}

    with maestri_db.connect() as conn:
        for tbl in EXPORT_TABLE_ORDER:
            rows = tables.get(tbl)
            if not rows:
                continue

            allowed_cols = TABLE_COLUMNS[tbl]
            pk_cols = TABLE_PK[tbl]
            imported_tbl = 0

            for raw_row in rows:
                if tbl == "maestri_settings" and raw_row.get("key") == "gemini_api_key":
                    val = str(raw_row.get("value") or "").strip()
                    if not val or val.startswith("..."):
                        continue

                row = {k: v for k, v in raw_row.items() if k in allowed_cols}

                # Normaliza timestamps padrão se omitidos
                if "updated_at" in allowed_cols and not row.get("updated_at"):
                    row["updated_at"] = now
                if "created_at" in allowed_cols and not row.get("created_at"):
                    row["created_at"] = now

                # Caso especial: maestri_biometrics sempre mantém id=1
                if tbl == "maestri_biometrics":
                    row["id"] = 1

                # Garante JSON serializado se alguém passar lista/dict em colunas *_json
                for json_col in ("state_json", "exercise_ids_json", "ingredient_ids_json"):
                    if json_col in row and not isinstance(row[json_col], str):
                        row[json_col] = json.dumps(row[json_col], ensure_ascii=False)

                # Verifica se todas as PKs estão presentes para upsert idempotente
                has_full_pk = all(row.get(pk) is not None for pk in pk_cols)

                if has_full_pk:
                    cols = list(row.keys())
                    placeholders = ", ".join("?" for _ in cols)
                    non_pk = [c for c in cols if c not in pk_cols]
                    if non_pk:
                        update_clause = ", ".join(f"{c} = excluded.{c}" for c in non_pk)
                        sql = (
                            f"INSERT INTO {tbl} ({', '.join(cols)}) VALUES ({placeholders}) "
                            f"ON CONFLICT({', '.join(pk_cols)}) DO UPDATE SET {update_clause}"
                        )
                    else:
                        sql = f"INSERT OR IGNORE INTO {tbl} ({', '.join(cols)}) VALUES ({placeholders})"
                    conn.execute(sql, [row[c] for c in cols])
                    imported_tbl += 1
                else:
                    # Tabelas autoincrement sem ID explícito: evita duplicação em meal_plan_items
                    if tbl == "meal_plan_items":
                        existing = conn.execute(
                            """
                            SELECT id FROM meal_plan_items
                            WHERE meal_key = ? AND food_id = ? AND is_extra = ? AND sort_order = ?
                            LIMIT 1
                            """,
                            (
                                row.get("meal_key"),
                                row.get("food_id"),
                                int(row.get("is_extra") or 0),
                                int(row.get("sort_order") or 0),
                            ),
                        ).fetchone()
                        if existing:
                            upd_cols = [c for c in row.keys() if c != "id"]
                            sets_sql = ", ".join(f"{c} = ?" for c in upd_cols)
                            conn.execute(
                                f"UPDATE meal_plan_items SET {sets_sql} WHERE id = ?",
                                [row[c] for c in upd_cols] + [existing["id"]],
                            )
                            imported_tbl += 1
                            continue

                    cols = [c for c in row.keys() if c != "id"]
                    placeholders = ", ".join("?" for _ in cols)
                    conn.execute(
                        f"INSERT INTO {tbl} ({', '.join(cols)}) VALUES ({placeholders})",
                        [row[c] for c in cols],
                    )
                    imported_tbl += 1

            counts[tbl] = imported_tbl

    return {
        "ok": True,
        "imported_counts": counts,
        "total_rows": sum(counts.values()),
    }


# ---------- 2. CSV Export by Table ----------


def _dicts_to_csv(rows: list[dict[str, Any]], headers: list[str]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    for r in rows:
        writer.writerow(["" if r.get(h) is None else r.get(h) for h in headers])
    return buf.getvalue()


def export_maestri_csv(
    base_db: Database,
    maestri_db: MaestriDB,
    table: str,
    days: int = 7,
) -> tuple[str, str]:
    """
    Exporta tabela individual em CSV (`foods`, `shopping`, `workouts`, `tea_jars`, `chadex`).
    Retorna `(filename, csv_content)`.
    """
    del base_db
    tbl = (table or "").strip().lower()
    if tbl not in VALID_CSV_TABLES:
        raise ValueError(f"Tabela CSV inválida: '{table}'. Use: {', '.join(VALID_CSV_TABLES)}")

    if tbl == "foods":
        with maestri_db.connect() as conn:
            rows = [dict(r) for r in conn.execute("SELECT * FROM foods ORDER BY store ASC, name ASC").fetchall()]
        headers = list(TABLE_COLUMNS["foods"])
        return "quiron_alimentos.csv", _dicts_to_csv(rows, headers)

    if tbl == "shopping":
        rows = _compute_shopping_rows(maestri_db, days=days)
        headers = [
            "food_id", "name", "store", "days", "ready_period_g", "yield_factor",
            "buy_qty", "buy_unit", "unit_price", "estimated_cost_brl", "stock_g", "stock_days_remaining",
        ]
        return f"quiron_compras_{days}d.csv", _dicts_to_csv(rows, headers)

    if tbl == "workouts":
        rows = _fetch_flattened_workouts(maestri_db)
        headers = [
            "session_id", "session_date", "modality", "title", "duration_min", "distance_km",
            "pace_min_km", "avg_rpe_p", "avg_exec_e", "weather_rescheduled", "reschedule_note",
            "exercise_id", "exercise_name", "set_number", "reps", "load_kg", "rpe_p", "exec_e", "notes",
        ]
        return "quiron_treinos.csv", _dicts_to_csv(rows, headers)

    if tbl == "tea_jars":
        rows = _fetch_tea_jars_rows(maestri_db)
        headers = [
            "id", "name", "group_type", "caffeine", "temp_c", "steep_min",
            "bought_g", "consumed_g", "remaining_g", "remaining_pct", "price_per_kg",
            "dose_g", "base_dose_g", "estimated_cups_left",
        ]
        return "quiron_estoque_chas.csv", _dicts_to_csv(rows, headers)

    # chadex
    rows = _fetch_chadex_rows(maestri_db)
    headers = [
        "blend_id", "name", "rarity", "is_boss", "status", "rating",
        "aroma", "flavor", "satiety", "mode", "times_drunk", "unlocked_at", "notes",
    ]
    return "quiron_chadex.csv", _dicts_to_csv(rows, headers)


# ---------- 3. Excel (.xlsx) Export via openpyxl ----------


def _style_sheet(ws: Any, headers: list[str], rows: list[list[Any]]) -> None:
    header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    zebra_fill = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")
    thin_side = Side(border_style="thin", color="CBD5E1")
    cell_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

    ws.append(headers)
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = cell_border

    for r_idx, row_vals in enumerate(rows, start=2):
        ws.append(row_vals)
        is_zebra = (r_idx % 2 == 1)
        for col_idx in range(1, len(headers) + 1):
            cell = ws.cell(row=r_idx, column=col_idx)
            cell.border = cell_border
            if is_zebra:
                cell.fill = zebra_fill

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(max(1, len(headers)))}{max(1, len(rows) + 1)}"

    # Ajuste automático de largura das colunas
    for col_idx in range(1, len(headers) + 1):
        col_letter = get_column_letter(col_idx)
        max_len = len(str(headers[col_idx - 1]))
        for r_vals in rows:
            if col_idx - 1 < len(r_vals) and r_vals[col_idx - 1] is not None:
                val_len = len(str(r_vals[col_idx - 1]))
                if val_len > max_len:
                    max_len = val_len
        ws.column_dimensions[col_letter].width = max(12, min(42, max_len + 3))


def export_maestri_xlsx(base_db: Database, maestri_db: MaestriDB) -> bytes:
    """
    Gera planilha Excel `.xlsx` formatada com 7 abas:
    Biometria, Alimentos, Plano Alimentar, Compras, Treinos, Estoque Chas, ChaDex.
    """
    wb = Workbook()

    # 1. Biometria
    ws_bio = wb.active
    ws_bio.title = "Biometria"
    bio = get_biometrics_summary(base_db, maestri_db)
    prof = bio.get("profile") or {}
    met = bio.get("metrics") or {}
    wt = bio.get("weight") or {}
    cand = wt.get("candidates") or {}
    bio_rows = [
        ["Objetivo", prof.get("goal_title"), "Prazo", prof.get("goal_deadline")],
        ["Peso Ativo (kg)", met.get("active_weight_kg"), "Fonte Selecionada", wt.get("selected_source_label")],
        ["Peso Normalizado 7d (kg)", cand.get("norm_7d"), "Tendência EMA (α=0.2) (kg)", cand.get("ema_02")],
        ["Peso Referência (kg)", prof.get("reference_weight_kg"), "Meta de Peso (kg)", prof.get("target_weight_kg")],
        ["Altura (cm)", prof.get("height_cm"), "Idade / Sexo", f"{prof.get('age')} / {prof.get('sex')}"],
        ["IMC", met.get("bmi"), "Categoria OMS", met.get("bmi_category")],
        ["TMB Mifflin (kcal)", met.get("tmb_kcal"), "GET (kcal)", met.get("get_kcal")],
        ["Modo Dieta Ativo", (met.get("active_diet_mode") or {}).get("name"), "Meta Calórica (kcal)", met.get("target_kcal")],
        ["Delta Calórico Diário", met.get("delta_kcal_daily"), "Ritmo Estimado (kg/sem)", met.get("estimated_weekly_rate_kg")],
        ["Meta Hídrica (L)", met.get("water_target_l"), "Hidratação Hoje (ml)", met.get("water_today_ml")],
        ["Massa Magra (kg)", met.get("lean_mass_kg"), "Massa Gorda (kg)", met.get("fat_mass_kg")],
    ]
    _style_sheet(ws_bio, ["Indicador", "Valor", "Indicador Complementar", "Valor Complementar"], bio_rows)

    with maestri_db.connect() as conn:
        foods_rows = [dict(r) for r in conn.execute("SELECT * FROM foods ORDER BY store ASC, name ASC").fetchall()]
        plan_rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT mpi.*, f.name AS food_name, f.kcal, f.protein, f.carbs, f.fat
                FROM meal_plan_items mpi
                LEFT JOIN foods f ON f.id = mpi.food_id
                ORDER BY mpi.sort_order ASC, mpi.id ASC
                """
            ).fetchall()
        ]

    # 2. Alimentos
    ws_foods = wb.create_sheet("Alimentos")
    food_headers = [
        "ID", "Alimento", "Local", "Unidade", "Preço (R$)", "Yield", "Peso Un (g)",
        "Kcal/100g", "Prot", "Carbo", "Gord", "Fibra", "Ômega-3", "Cálcio", "Ferro",
        "Magnésio", "Potássio", "Zinco", "Sódio", "Vit C", "Vit D", "Vit B12", "Vit A", "Folato", "Vit E",
    ]
    food_data = [
        [
            r["id"], r["name"], r["store"], r["unit"], r["price"], r["yield_factor"], r["unit_weight_g"],
            r["kcal"], r["protein"], r["carbs"], r["fat"], r["fiber"], r["omega3"], r["calcium"], r["iron"],
            r["magnesium"], r["potassium"], r["zinc"], r["sodium"], r["vit_c"], r["vit_d"], r["vit_b12"],
            r["vit_a"], r["folate"], r["vit_e"],
        ]
        for r in foods_rows
    ]
    _style_sheet(ws_foods, food_headers, food_data)

    # 3. Plano Alimentar
    ws_plan = wb.create_sheet("Plano Alimentar")
    plan_headers = [
        "ID", "Refeição", "Chave", "Alimento", "Food ID", "Qtd Base", "Unidade",
        "Regra Escala", "Extra", "Ativo", "Ordem",
    ]
    plan_data = [
        [
            r["id"], r["meal_name"], r["meal_key"], r["food_name"], r["food_id"], r["base_qty"],
            r["qty_unit"], r["scale_rule"], "Sim" if r["is_extra"] else "Não",
            "Sim" if r["enabled"] else "Não", r["sort_order"],
        ]
        for r in plan_rows
    ]
    _style_sheet(ws_plan, plan_headers, plan_data)

    # 4. Compras
    ws_shop = wb.create_sheet("Compras")
    shop_rows = _compute_shopping_rows(maestri_db, days=7)
    shop_headers = [
        "Alimento", "Local", "Qtd Pronta 7d (g)", "Yield", "Comprar (7d)", "Unidade",
        "Preço Unit. (R$)", "Custo 7d (R$)", "Estoque Granel (g)", "Duração Estoque (dias)",
    ]
    shop_data = [
        [
            r["name"], r["store"], r["ready_period_g"], r["yield_factor"], r["buy_qty"], r["buy_unit"],
            r["unit_price"], r["estimated_cost_brl"], r["stock_g"], r["stock_days_remaining"],
        ]
        for r in shop_rows
    ]
    _style_sheet(ws_shop, shop_headers, shop_data)

    # 5. Treinos
    ws_wk = wb.create_sheet("Treinos")
    wk_rows = _fetch_flattened_workouts(maestri_db)
    wk_headers = [
        "Sessão ID", "Data", "Modalidade", "Título", "Duração (min)", "Distância (km)",
        "Pace (min/km)", "Média P", "Média E", "Chuva Reag.", "Exercício", "Série",
        "Reps", "Carga (kg)", "P (RPE)", "E (Exec.)", "Notas",
    ]
    wk_data = [
        [
            r["session_id"], r["session_date"], r["modality"], r["title"], r["duration_min"],
            r["distance_km"], r["pace_min_km"], r["avg_rpe_p"], r["avg_exec_e"],
            "Sim" if r["weather_rescheduled"] else "Não", r["exercise_name"], r["set_number"],
            r["reps"], r["load_kg"], r["rpe_p"], r["exec_e"], r["notes"],
        ]
        for r in wk_rows
    ]
    _style_sheet(ws_wk, wk_headers, wk_data)

    # 6. Estoque Chas
    ws_tea = wb.create_sheet("Estoque Chas")
    tea_rows = _fetch_tea_jars_rows(maestri_db)
    tea_headers = [
        "ID", "Pote / Ingrediente", "Grupo", "Cafeína", "Temp (°C)", "Infusão (min)",
        "Comprado (g)", "Consumido (g)", "Restante (g)", "% Restante", "Preço/kg (R$)",
        "Dose (g)", "Xícaras Est.",
    ]
    tea_data = [
        [
            r["id"], r["name"], r["group_type"], r["caffeine"], r["temp_c"], r["steep_min"],
            r["bought_g"], r["consumed_g"], r["remaining_g"], r["remaining_pct"],
            r["price_per_kg"], r["dose_g"], r["estimated_cups_left"],
        ]
        for r in tea_rows
    ]
    _style_sheet(ws_tea, tea_headers, tea_data)

    # 7. ChaDex
    ws_cdx = wb.create_sheet("ChaDex")
    cdx_rows = _fetch_chadex_rows(maestri_db)
    cdx_headers = [
        "Blend ID", "Nome", "Raridade", "Boss", "Status", "Nota Geral",
        "Aroma", "Sabor", "Saciedade", "Modo", "Vezes Preparado", "Desbloqueado em", "Notas",
    ]
    cdx_data = [
        [
            r["blend_id"], r["name"], r["rarity"], "Sim" if r["is_boss"] else "Não",
            r["status"], r["rating"], r["aroma"], r["flavor"], r["satiety"],
            r["mode"], r["times_drunk"], r["unlocked_at"], r["notes"],
        ]
        for r in cdx_rows
    ]
    _style_sheet(ws_cdx, cdx_headers, cdx_data)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
