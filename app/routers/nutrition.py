from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.nutrition import (
    activate_diet_mode,
    apply_day_meal_override,
    apply_salad_portion_adjustments,
    create_diet_mode,
    create_food,
    create_meal_plan_item,
    create_off_diet_log,
    delete_diet_mode,
    delete_food,
    delete_meal_plan_item,
    delete_off_diet_log,
    estimate_off_diet_with_ai,
    get_micros_overview,
    get_night_hunger_assistant,
    get_nutrition_overview,
    get_shopping_list,
    list_diet_modes,
    list_foods,
    list_meal_plan_items,
    list_off_diet_logs,
    list_prep_protocols,
    rebalance_open_meals_for_day,
    set_all_salad_availability,
    set_auto_scale,
    set_salad_item_availability,
    update_bulk_stock,
    update_diet_mode,
    update_food,
    update_meal_plan_item,
    update_micronutrient_target,
    update_prep_protocol,
    upsert_daily_meal_log,
)
from app.routers import get_base_db, get_maestri_db

router = APIRouter(prefix="/api/maestri/nutrition", tags=["Nutrição"])


# ---------- Schemas ----------


class DietModeCreate(BaseModel):
    id: str | None = Field(default=None, max_length=60)
    name: str = Field(..., min_length=1, max_length=80)
    cal_adjust_pct: float = Field(default=0.0, ge=-60.0, le=60.0)
    protein_g_per_kg: float = Field(default=2.0, gt=0.4, le=5.0)
    fat_g_per_kg: float = Field(default=0.8, gt=0.2, le=3.0)
    is_active: bool = False
    sort_order: int | None = None


class DietModeUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    cal_adjust_pct: float | None = Field(default=None, ge=-60.0, le=60.0)
    protein_g_per_kg: float | None = Field(default=None, gt=0.4, le=5.0)
    fat_g_per_kg: float | None = Field(default=None, gt=0.2, le=3.0)
    is_active: bool | None = None
    sort_order: int | None = None


class AutoScalePayload(BaseModel):
    enabled: bool


class FoodCreate(BaseModel):
    id: str | None = Field(default=None, max_length=60)
    name: str = Field(..., min_length=1, max_length=120)
    store: str = Field(default="Mercado", max_length=40)
    unit: str = Field(default="kg", pattern="^(kg|un)$")
    price: float = Field(default=0.0, ge=0.0)
    yield_factor: float = Field(default=1.0, gt=0.0, le=10.0)
    unit_weight_g: float | None = Field(default=None, gt=0.0, le=10000.0)
    kcal: float = Field(default=0.0, ge=0.0)
    protein: float = Field(default=0.0, ge=0.0)
    carbs: float = Field(default=0.0, ge=0.0)
    fat: float = Field(default=0.0, ge=0.0)
    fiber: float = Field(default=0.0, ge=0.0)
    omega3: float = Field(default=0.0, ge=0.0)
    calcium: float = Field(default=0.0, ge=0.0)
    iron: float = Field(default=0.0, ge=0.0)
    magnesium: float = Field(default=0.0, ge=0.0)
    potassium: float = Field(default=0.0, ge=0.0)
    zinc: float = Field(default=0.0, ge=0.0)
    sodium: float = Field(default=0.0, ge=0.0)
    vit_c: float = Field(default=0.0, ge=0.0)
    vit_d: float = Field(default=0.0, ge=0.0)
    vit_b12: float = Field(default=0.0, ge=0.0)
    vit_a: float = Field(default=0.0, ge=0.0)
    folate: float = Field(default=0.0, ge=0.0)
    vit_e: float = Field(default=0.0, ge=0.0)


class FoodUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    store: str | None = Field(default=None, max_length=40)
    unit: str | None = Field(default=None, pattern="^(kg|un)$")
    price: float | None = Field(default=None, ge=0.0)
    yield_factor: float | None = Field(default=None, gt=0.0, le=10.0)
    unit_weight_g: float | None = Field(default=None, gt=0.0, le=10000.0)
    kcal: float | None = Field(default=None, ge=0.0)
    protein: float | None = Field(default=None, ge=0.0)
    carbs: float | None = Field(default=None, ge=0.0)
    fat: float | None = Field(default=None, ge=0.0)
    fiber: float | None = Field(default=None, ge=0.0)
    omega3: float | None = Field(default=None, ge=0.0)
    calcium: float | None = Field(default=None, ge=0.0)
    iron: float | None = Field(default=None, ge=0.0)
    magnesium: float | None = Field(default=None, ge=0.0)
    potassium: float | None = Field(default=None, ge=0.0)
    zinc: float | None = Field(default=None, ge=0.0)
    sodium: float | None = Field(default=None, ge=0.0)
    vit_c: float | None = Field(default=None, ge=0.0)
    vit_d: float | None = Field(default=None, ge=0.0)
    vit_b12: float | None = Field(default=None, ge=0.0)
    vit_a: float | None = Field(default=None, ge=0.0)
    folate: float | None = Field(default=None, ge=0.0)
    vit_e: float | None = Field(default=None, ge=0.0)


class MealPlanItemCreate(BaseModel):
    meal_key: str = Field(..., min_length=1, max_length=40)
    meal_name: str | None = Field(default=None, max_length=80)
    food_id: str = Field(..., min_length=1, max_length=60)
    base_qty: float = Field(..., gt=0.0, le=5000.0)
    qty_unit: str = Field(default="g", pattern="^(g|un|kg)$")
    scale_rule: str = Field(default="fixo", pattern="^(fixo|proteina|carbo|gordura|calorias)$")
    is_extra: bool = False
    enabled: bool = True
    sort_order: int | None = None


class MealPlanItemUpdate(BaseModel):
    meal_key: str | None = Field(default=None, min_length=1, max_length=40)
    meal_name: str | None = Field(default=None, max_length=80)
    food_id: str | None = Field(default=None, min_length=1, max_length=60)
    base_qty: float | None = Field(default=None, gt=0.0, le=5000.0)
    qty_unit: str | None = Field(default=None, pattern="^(g|un|kg)$")
    scale_rule: str | None = Field(default=None, pattern="^(fixo|proteina|carbo|gordura|calorias)$")
    is_extra: bool | None = None
    enabled: bool | None = None
    sort_order: int | None = None


class DailyMealLogPayload(BaseModel):
    log_date: str | None = None
    meal_key: str = Field(..., min_length=1, max_length=40)
    completed: bool | None = None
    completed_at: str | None = Field(default=None, max_length=20)
    swapped_pts: bool | None = None
    notes: str | None = Field(default=None, max_length=500)


class DayOverridePayload(BaseModel):
    action: str = Field(..., min_length=1, max_length=40)
    log_date: str | None = None
    meal_key: str | None = Field(default=None, max_length=40)
    item_id: int | None = None
    food_id: str | None = Field(default=None, max_length=60)
    enabled: bool | None = None
    qty: float | None = Field(default=None, gt=0.0, le=5000.0)
    qty_unit: str | None = Field(default=None, pattern="^(g|un|kg)$")
    added_id: str | None = Field(default=None, max_length=60)
    sync_open_meals_by_food_id: bool = False


class OffDietCreatePayload(BaseModel):
    log_date: str | None = None
    eaten_at: str | None = Field(default=None, max_length=20)
    name: str = Field(default="", max_length=120)
    food_id: str | None = Field(default=None, max_length=60)
    grams: float | None = Field(default=None, gt=0.0, le=5000.0)
    qty_desc: str = Field(default="", max_length=80)
    kcal: float = Field(default=0.0, ge=0.0, le=10000.0)
    protein: float = Field(default=0.0, ge=0.0, le=1000.0)
    carbs: float = Field(default=0.0, ge=0.0, le=1000.0)
    fat: float = Field(default=0.0, ge=0.0, le=1000.0)
    fiber: float = Field(default=0.0, ge=0.0, le=500.0)
    cost: float = Field(default=0.0, ge=0.0, le=10000.0)
    notes: str = Field(default="", max_length=400)
    source: str = Field(default="manual", max_length=30)


class OffDietEstimatePayload(BaseModel):
    description: str = Field(..., min_length=2, max_length=600)
    log_date: str | None = None


class RebalanceDayPayload(BaseModel):
    log_date: str | None = None


class MicronutrientTargetUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    unit: str | None = Field(default=None, min_length=1, max_length=16)
    factor_per_kg: float | None = Field(default=None, gt=0.0)
    ul_value: float | None = Field(default=None, gt=0.0)
    sort_order: int | None = None


class BulkStockUpdate(BaseModel):
    bought_g: float = Field(..., ge=0.0, le=100000.0)


class PrepProtocolUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=160)
    started_at: str | None = None
    start_now: bool = False
    reset_timer: bool = False
    state: dict[str, Any] | None = None


class SaladAvailabilityPayload(BaseModel):
    food_id: str | None = None
    food_ids: list[str] | None = None
    enabled: bool = True
    meal_key: str | None = None
    sync_all_meals: bool = True


class SaladAdjustmentItem(BaseModel):
    food_id: str
    new_base_qty: float = Field(..., gt=0, le=1000)


class SaladApplyAdjustmentsPayload(BaseModel):
    adjustments: list[SaladAdjustmentItem] = Field(default_factory=list)


# ---------- Overview ----------


@router.get("/overview")
def api_nutrition_overview(date: str | None = Query(default=None)):
    return get_nutrition_overview(get_base_db(), get_maestri_db(), log_date=date)


# ---------- Diet Modes ----------


@router.get("/modes")
def api_list_diet_modes():
    return list_diet_modes(get_maestri_db())


@router.post("/modes", status_code=201)
def api_create_diet_mode(payload: DietModeCreate):
    try:
        return create_diet_mode(get_maestri_db(), payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.put("/modes/{mode_id}")
def api_update_diet_mode(mode_id: str, payload: DietModeUpdate):
    try:
        return update_diet_mode(get_maestri_db(), mode_id, payload.model_dump(exclude_unset=True))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/modes/{mode_id}/activate")
def api_activate_diet_mode(mode_id: str):
    try:
        return activate_diet_mode(get_maestri_db(), mode_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.delete("/modes/{mode_id}")
def api_delete_diet_mode(mode_id: str):
    try:
        return delete_diet_mode(get_maestri_db(), mode_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/auto-scale")
def api_set_auto_scale(payload: AutoScalePayload):
    return set_auto_scale(get_maestri_db(), payload.enabled)


# ---------- Foods ----------


@router.get("/foods")
def api_list_foods():
    return list_foods(get_maestri_db())


@router.post("/foods", status_code=201)
def api_create_food(payload: FoodCreate):
    try:
        return create_food(get_maestri_db(), payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.put("/foods/{food_id}")
def api_update_food(food_id: str, payload: FoodUpdate):
    try:
        return update_food(get_maestri_db(), food_id, payload.model_dump(exclude_unset=True))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.delete("/foods/{food_id}")
def api_delete_food(food_id: str):
    try:
        return delete_food(get_maestri_db(), food_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


# ---------- Meal Plan & Daily Logs ----------


@router.get("/meal-plan")
def api_list_meal_plan():
    return list_meal_plan_items(get_maestri_db())


@router.post("/meal-plan", status_code=201)
def api_create_meal_plan_item(payload: MealPlanItemCreate):
    try:
        return create_meal_plan_item(get_maestri_db(), payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.put("/meal-plan/{item_id}")
def api_update_meal_plan_item(item_id: int, payload: MealPlanItemUpdate):
    try:
        return update_meal_plan_item(get_maestri_db(), item_id, payload.model_dump(exclude_unset=True))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.delete("/meal-plan/{item_id}")
def api_delete_meal_plan_item(item_id: int):
    try:
        return delete_meal_plan_item(get_maestri_db(), item_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/daily-log")
def api_upsert_daily_meal_log(payload: DailyMealLogPayload):
    return upsert_daily_meal_log(
        get_maestri_db(),
        meal_key=payload.meal_key,
        log_date=payload.log_date,
        completed=payload.completed,
        completed_at=payload.completed_at,
        swapped_pts=payload.swapped_pts,
        notes=payload.notes,
        base_db=get_base_db(),
    )


@router.post("/day-override")
def api_day_meal_override(payload: DayOverridePayload):
    try:
        return apply_day_meal_override(
            get_maestri_db(),
            action=payload.action,
            log_date=payload.log_date,
            meal_key=payload.meal_key,
            item_id=payload.item_id,
            food_id=payload.food_id,
            enabled=payload.enabled,
            qty=payload.qty,
            qty_unit=payload.qty_unit,
            added_id=payload.added_id,
            sync_open_meals_by_food_id=payload.sync_open_meals_by_food_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/off-diet")
def api_list_off_diet(date: str | None = Query(default=None)):
    return list_off_diet_logs(get_maestri_db(), log_date=date)


@router.post("/off-diet", status_code=201)
def api_create_off_diet(payload: OffDietCreatePayload):
    try:
        return create_off_diet_log(get_maestri_db(), payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.delete("/off-diet/{entry_id}")
def api_delete_off_diet(entry_id: int):
    try:
        return delete_off_diet_log(get_maestri_db(), entry_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/off-diet/estimate-ai")
async def api_estimate_off_diet(payload: OffDietEstimatePayload):
    try:
        return await estimate_off_diet_with_ai(
            get_base_db(),
            get_maestri_db(),
            description=payload.description,
            log_date=payload.log_date,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/rebalance-today")
def api_rebalance_today(payload: RebalanceDayPayload | None = None):
    p = payload or RebalanceDayPayload()
    return rebalance_open_meals_for_day(get_base_db(), get_maestri_db(), log_date=p.log_date)


# ---------- Micronutrients ----------


@router.get("/micros")
def api_get_micros(date: str | None = Query(default=None)):
    return get_micros_overview(get_base_db(), get_maestri_db(), log_date=date)


@router.put("/micros/{key}")
def api_update_micro_target(key: str, payload: MicronutrientTargetUpdate):
    try:
        return update_micronutrient_target(
            get_maestri_db(), key, payload.model_dump(exclude_unset=True)
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


# ---------- Shopping & Bulk Stock ----------


@router.get("/shopping")
def api_get_shopping(days: int = Query(default=7, ge=1, le=90)):
    return get_shopping_list(get_base_db(), get_maestri_db(), days=days)


@router.put("/bulk-stock/{food_id}")
def api_update_bulk_stock(food_id: str, payload: BulkStockUpdate):
    try:
        return update_bulk_stock(get_maestri_db(), food_id, payload.bought_g)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


# ---------- Prep Protocols & Night Hunger ----------


@router.get("/prep")
def api_list_prep():
    return list_prep_protocols(get_maestri_db())


@router.put("/prep/{prep_id}")
def api_update_prep(prep_id: str, payload: PrepProtocolUpdate):
    try:
        return update_prep_protocol(
            get_maestri_db(),
            prep_id=prep_id,
            started_at=payload.started_at,
            reset_timer=payload.reset_timer,
            start_now=payload.start_now,
            state=payload.state,
            title=payload.title,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/night-hunger")
def api_night_hunger(date: str | None = Query(default=None)):
    return get_night_hunger_assistant(get_base_db(), get_maestri_db(), log_date=date)


@router.post("/salad/availability")
def api_salad_availability(payload: SaladAvailabilityPayload):
    try:
        if payload.food_ids:
            return set_all_salad_availability(get_maestri_db(), payload.food_ids, enabled=payload.enabled)
        if not payload.food_id:
            raise ValueError("Informe food_id ou food_ids.")
        return set_salad_item_availability(
            get_maestri_db(),
            food_id=payload.food_id,
            enabled=payload.enabled,
            meal_key=payload.meal_key,
            sync_all_meals=payload.sync_all_meals,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/salad/apply-adjustments")
def api_salad_apply_adjustments(payload: SaladApplyAdjustmentsPayload):
    return apply_salad_portion_adjustments(
        get_maestri_db(),
        [a.model_dump() for a in payload.adjustments],
    )
