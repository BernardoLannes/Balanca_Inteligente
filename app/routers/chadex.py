from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.chadex import (
    check_blend_in_album,
    create_custom_blend,
    create_tea_jar,
    delete_custom_blend,
    delete_tea_jar,
    drink_blend,
    get_blend_by_id,
    get_chadex_overview,
    get_palate_analytics,
    list_tasting_logs,
    list_tea_jars,
    preview_custom_recipe,
    query_blends,
    rate_blend,
    spin_roulette,
    sync_quests_progress,
    toggle_favorite_blend,
    update_tea_blend,
    update_tea_jar,
)
from app.chadex_v3 import (
    compare_blends,
    finish_cold_brew,
    get_sommelier_now,
    list_cold_brews,
    list_jar_purchases,
    restock_tea_jar,
    start_cold_brew,
)
from app.routers import get_base_db, get_maestri_db

router = APIRouter(prefix="/api/maestri/chadex", tags=["CháDex"])


# ---------- Schemas ----------


class TeaJarCreate(BaseModel):
    id: str | None = Field(default=None, max_length=40)
    name: str = Field(..., min_length=1, max_length=120)
    group_type: str = Field(default="Especiaria", pattern="^(Base|Flor/Base|Flor|Fruta|Especiaria)$")
    caffeine: str = Field(default="Zero", pattern="^(Zero|Baixa|Média|Media|Alta)$")
    temp_c: int = Field(default=95, ge=50, le=100)
    steep_min: int = Field(default=5, ge=1, le=30)
    bought_g: float = Field(default=0.0, ge=0.0, le=50000.0)
    consumed_g: float = Field(default=0.0, ge=0.0, le=50000.0)
    price_per_kg: float = Field(default=0.0, ge=0.0, le=10000.0)
    dose_g: float = Field(default=0.5, gt=0.0, le=50.0)
    base_dose_g: float | None = Field(default=None, gt=0.0, le=50.0)
    dose_base_free_g: float | None = Field(default=None, gt=0.0, le=50.0)
    can_act_as_base: bool | None = None
    decoction_mode: str = Field(default="nao", pattern="^(nao|opcional|sim)$")
    decoction_min: int = Field(default=0, ge=0, le=30)
    low_stock_alert_g: float = Field(default=10.0, ge=1.0, le=500.0)
    flavor_tags: list[str] = Field(default_factory=list)
    notes: str = Field(default="", max_length=500)
    lot_code: str = Field(default="", max_length=80)
    expires_at: str | None = Field(default=None, max_length=20)


class TeaJarUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    group_type: str | None = Field(default=None, pattern="^(Base|Flor/Base|Flor|Fruta|Especiaria)$")
    caffeine: str | None = Field(default=None, pattern="^(Zero|Baixa|Média|Media|Alta)$")
    temp_c: int | None = Field(default=None, ge=50, le=100)
    steep_min: int | None = Field(default=None, ge=1, le=30)
    bought_g: float | None = Field(default=None, ge=0.0, le=50000.0)
    add_bought_g: float | None = Field(default=None, ge=-50000.0, le=50000.0)
    consumed_g: float | None = Field(default=None, ge=0.0, le=50000.0)
    price_per_kg: float | None = Field(default=None, ge=0.0, le=10000.0)
    dose_g: float | None = Field(default=None, gt=0.0, le=50.0)
    base_dose_g: float | None = Field(default=None, gt=0.0, le=50.0)
    dose_base_free_g: float | None = Field(default=None, gt=0.0, le=50.0)
    can_act_as_base: bool | None = None
    decoction_mode: str | None = Field(default=None, pattern="^(nao|opcional|sim)$")
    decoction_min: int | None = Field(default=None, ge=0, le=30)
    low_stock_alert_g: float | None = Field(default=None, ge=1.0, le=500.0)
    flavor_tags: list[str] | None = None
    notes: str | None = Field(default=None, max_length=500)
    lot_code: str | None = Field(default=None, max_length=80)
    expires_at: str | None = Field(default=None, max_length=20)


class RestockJarPayload(BaseModel):
    grams_added: float = Field(..., gt=0.0, le=10000.0)
    price_per_kg: float | None = Field(default=None, ge=0.0, le=10000.0)
    lot_code: str | None = Field(default=None, max_length=80)
    expires_at: str | None = Field(default=None, max_length=20)
    source: str = Field(default="manual", max_length=40)
    notes: str = Field(default="", max_length=300)


class RateBlendPayload(BaseModel):
    rating: float = Field(..., ge=0.0, le=10.0)
    aroma: float | None = Field(default=None, ge=0.0, le=10.0)
    flavor: float | None = Field(default=None, ge=0.0, le=10.0)
    satiety: float | None = Field(default=None, ge=0.0, le=10.0)
    balance: float | None = Field(default=None, ge=0.0, le=10.0)
    body_score: float | None = Field(default=None, ge=0.0, le=10.0)
    sweetness_score: float | None = Field(default=None, ge=0.0, le=10.0)
    acidity_score: float | None = Field(default=None, ge=0.0, le=10.0)
    bitterness_score: float | None = Field(default=None, ge=0.0, le=10.0)
    mode: str = Field(default="Quente", pattern="^(Quente|Gelado|Ambos)$")
    notes: str | None = Field(default=None, max_length=1000)
    quick_tags: list[str] | None = None
    used_decoction: bool | None = None
    actual_temp_c: int | None = Field(default=None, ge=50, le=100)
    actual_steep_sec: int | None = Field(default=None, ge=10, le=36000)
    is_favorite: bool | None = None
    log_cup: bool = True
    volume_ml: int = Field(default=250, ge=100, le=2000)
    infusion_number: int = Field(default=1, ge=1, le=10)
    prep_style: str | None = Field(default=None, max_length=30)


class DrinkBlendPayload(BaseModel):
    cups: int = Field(default=1, ge=1, le=50)
    used_decoction: bool | None = None
    served_mode: str = Field(default="Quente", pattern="^(Quente|Gelado|Ambos)$")
    volume_ml: int = Field(default=250, ge=100, le=2000)
    infusion_number: int = Field(default=1, ge=1, le=10)
    prep_style: str | None = Field(default=None, max_length=30)


class StartColdBrewPayload(BaseModel):
    blend_id: str = Field(..., min_length=1, max_length=40)
    volume_ml: int = Field(default=500, ge=250, le=2000)
    duration_hours: float = Field(default=8.0, ge=4.0, le=18.0)
    notes: str = Field(default="", max_length=300)


class CompareBlendsPayload(BaseModel):
    blend_ids: list[str] = Field(default_factory=list, min_length=1, max_length=3)


class FavoritePayload(BaseModel):
    is_favorite: bool = True


class BlendIngredientSpec(BaseModel):
    ingredient_id: str = Field(..., min_length=1, max_length=40)
    grams: float | None = Field(default=None, gt=0.0, le=20.0)
    role: str = Field(default="", max_length=60)
    prep_step: str = Field(default="", max_length=40)


class LabPreviewPayload(BaseModel):
    ingredients: list[BlendIngredientSpec] = Field(default_factory=list, max_length=6)
    prep_method: str | None = None
    water_ml: int = Field(default=250, ge=100, le=1000)


class CustomBlendCreate(BaseModel):
    id: str | None = Field(default=None, max_length=40)
    name: str = Field(..., min_length=1, max_length=120)
    subtitle_description: str = Field(default="", max_length=300)
    base_id: str | None = Field(default=None, max_length=40)
    has_base: bool | None = None
    architecture: str | None = Field(default=None, max_length=40)
    ingredient_ids: list[str] = Field(default_factory=list, max_length=6)
    ingredients: list[BlendIngredientSpec] = Field(default_factory=list, max_length=6)
    prep_method: str | None = Field(default=None, max_length=30)
    water_ml: int = Field(default=250, ge=100, le=1000)
    temp_c: int | None = Field(default=None, ge=50, le=100)
    decoction_sec: int | None = Field(default=None, ge=0, le=1200)
    steep_sec: int | None = Field(default=None, ge=30, le=36000)
    ideal_shift: str = Field(default="", max_length=60)
    rarity: str | None = Field(default=None, max_length=40)
    xp_rarity: int | None = Field(default=None, ge=10, le=500)
    description: str = Field(default="", max_length=600)
    prep_tips: str = Field(default="", max_length=800)
    is_boss: bool = False
    version: int = Field(default=1, ge=1, le=20)
    parent_blend_id: str | None = Field(default=None, max_length=40)
    allow_duplicate: bool = False
    upsert_if_exists: bool = False


class BlendUpdatePayload(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    subtitle_description: str | None = Field(default=None, max_length=300)
    description: str | None = Field(default=None, max_length=600)
    prep_tips: str | None = Field(default=None, max_length=800)
    notes: str | None = Field(default=None, max_length=1000)
    has_base: bool | None = None
    base_id: str | None = Field(default=None, max_length=40)
    ingredient_ids: list[str] | None = None
    ingredients: list[BlendIngredientSpec] | None = None
    prep_method: str | None = Field(default=None, max_length=30)
    water_ml: int | None = Field(default=None, ge=100, le=1000)
    temp_c: int | None = Field(default=None, ge=50, le=100)
    decoction_sec: int | None = Field(default=None, ge=0, le=1200)
    steep_sec: int | None = Field(default=None, ge=30, le=36000)
    ideal_shift: str | None = Field(default=None, max_length=60)
    rarity: str | None = Field(default=None, max_length=40)


class CheckDuplicatePayload(BaseModel):
    ingredient_ids: list[str] = Field(default_factory=list, max_length=8)
    name: str | None = Field(default=None, max_length=120)


# ---------- Overview, Profile, Analytics & Quests ----------


@router.get("/overview")
def api_chadex_overview():
    return get_chadex_overview(get_maestri_db())


@router.get("/profile")
def api_chadex_profile():
    ov = get_chadex_overview(get_maestri_db())
    return {
        "profile": ov["profile"],
        "badges": ov["badges"],
        "kingdoms": ov["kingdoms"],
        "quests": ov["quests"],
        "diet_guard": ov["diet_guard"],
        "caffeine_cutoff_active": ov["caffeine_cutoff_active"],
        "caffeine_cutoff_hour": ov["caffeine_cutoff_hour"],
        "current_hour": ov["current_hour"],
    }


@router.get("/analytics")
def api_chadex_analytics():
    return get_palate_analytics(get_maestri_db())


@router.get("/quests")
def api_chadex_quests():
    return {"quests": sync_quests_progress(get_maestri_db())}


@router.get("/tasting-logs")
def api_tasting_logs(
    blend_id: str | None = Query(default=None),
    limit: int = Query(default=30, ge=1, le=200),
):
    return {"logs": list_tasting_logs(get_maestri_db(), blend_id=blend_id, limit=limit)}


@router.get("/hall-of-fame")
def api_chadex_hall_of_fame():
    ov = get_chadex_overview(get_maestri_db())
    return {
        "hall_of_fame": ov["hall_of_fame"],
        "blacklist": ov["blacklist"],
    }


@router.get("/boss")
def api_chadex_boss():
    return query_blends(get_maestri_db(), status="boss", limit=100, offset=0)


# ---------- Tea Jars (19 Potinhos) ----------


@router.get("/jars")
def api_list_tea_jars():
    return list_tea_jars(get_maestri_db())


@router.post("/jars", status_code=201)
def api_create_tea_jar(payload: TeaJarCreate):
    try:
        return create_tea_jar(get_maestri_db(), payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.put("/jars/{jar_id}")
def api_update_tea_jar(jar_id: str, payload: TeaJarUpdate):
    try:
        return update_tea_jar(get_maestri_db(), jar_id, payload.model_dump(exclude_unset=True))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.delete("/jars/{jar_id}")
def api_delete_tea_jar(jar_id: str):
    try:
        return delete_tea_jar(get_maestri_db(), jar_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/jars/{jar_id}/restock")
def api_restock_tea_jar(jar_id: str, payload: RestockJarPayload):
    try:
        return restock_tea_jar(
            get_maestri_db(),
            jar_id=jar_id,
            grams_added=payload.grams_added,
            price_per_kg=payload.price_per_kg,
            lot_code=payload.lot_code,
            expires_at=payload.expires_at,
            source=payload.source,
            notes=payload.notes,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/jars/{jar_id}/purchases")
def api_jar_purchases(jar_id: str, limit: int = Query(default=20, ge=1, le=100)):
    return {"jar_id": jar_id, "purchases": list_jar_purchases(get_maestri_db(), jar_id=jar_id, limit=limit)}


# ---------- Blends Catalog, Lab Preview, Rate, Drink, Favorite, Custom, Roulette ----------


@router.post("/lab/preview")
def api_lab_preview(payload: LabPreviewPayload):
    return preview_custom_recipe(
        get_maestri_db(),
        ingredients=[x.model_dump() for x in payload.ingredients],
        prep_method=payload.prep_method,
        water_ml=payload.water_ml,
    )


@router.get("/blends")
def api_query_blends(
    q: str | None = Query(default=None),
    base_id: str | None = Query(default=None),
    rarity: str | None = Query(default=None),
    caffeine: str | None = Query(default=None),
    status: str | None = Query(default=None),
    architecture: str | None = Query(default=None),
    has_base: bool | None = Query(default=None),
    prep_method: str | None = Query(default=None),
    flavor_family: str | None = Query(default=None),
    mood: str | None = Query(default=None),
    only_in_stock: bool = Query(default=False),
    high_stock_only: bool = Query(default=False),
    sort: str = Query(default="id"),
    limit: int = Query(default=60, ge=1, le=1200),
    offset: int = Query(default=0, ge=0),
):
    return query_blends(
        get_maestri_db(),
        q=q,
        base_id=base_id,
        rarity=rarity,
        caffeine=caffeine,
        status=status,
        architecture=architecture,
        has_base=has_base,
        prep_method=prep_method,
        flavor_family=flavor_family,
        mood=mood,
        only_in_stock=only_in_stock,
        high_stock_only=high_stock_only,
        sort=sort,
        limit=limit,
        offset=offset,
    )


@router.get("/blends/{blend_id}")
def api_get_blend(blend_id: str):
    try:
        return get_blend_by_id(get_maestri_db(), blend_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/blends/{blend_id}/rate")
def api_rate_blend(blend_id: str, payload: RateBlendPayload):
    try:
        return rate_blend(
            get_maestri_db(),
            blend_id=blend_id,
            rating=payload.rating,
            aroma=payload.aroma,
            flavor=payload.flavor,
            satiety=payload.satiety,
            balance=payload.balance,
            mode=payload.mode,
            notes=payload.notes,
            quick_tags=payload.quick_tags,
            used_decoction=payload.used_decoction,
            actual_temp_c=payload.actual_temp_c,
            actual_steep_sec=payload.actual_steep_sec,
            is_favorite=payload.is_favorite,
            log_cup=payload.log_cup,
            volume_ml=payload.volume_ml,
            infusion_number=payload.infusion_number,
            prep_style=payload.prep_style,
            body_score=payload.body_score,
            sweetness_score=payload.sweetness_score,
            acidity_score=payload.acidity_score,
            bitterness_score=payload.bitterness_score,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/blends/{blend_id}/drink")
def api_drink_blend(blend_id: str, payload: DrinkBlendPayload | None = None):
    cups = payload.cups if payload is not None else 1
    used_dec = payload.used_decoction if payload is not None else None
    served_mode = payload.served_mode if payload is not None else "Quente"
    vol_ml = payload.volume_ml if payload is not None else 250
    inf_num = payload.infusion_number if payload is not None else 1
    p_style = payload.prep_style if payload is not None else None
    try:
        return drink_blend(
            get_maestri_db(),
            blend_id=blend_id,
            cups=cups,
            used_decoction=used_dec,
            served_mode=served_mode,
            volume_ml=vol_ml,
            infusion_number=inf_num,
            prep_style=p_style,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/blends/{blend_id}/favorite")
def api_toggle_favorite(blend_id: str, payload: FavoritePayload):
    try:
        return toggle_favorite_blend(get_maestri_db(), blend_id, payload.is_favorite)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/custom", status_code=201)
def api_create_custom_blend(payload: CustomBlendCreate):
    try:
        return create_custom_blend(get_maestri_db(), payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.put("/blends/{blend_id}")
def api_update_tea_blend(blend_id: str, payload: BlendUpdatePayload):
    try:
        return update_tea_blend(get_maestri_db(), blend_id, payload.model_dump(exclude_unset=True))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/check-duplicate")
def api_check_duplicate(payload: CheckDuplicatePayload):
    return check_blend_in_album(get_maestri_db(), payload.ingredient_ids, name=payload.name)


@router.delete("/custom/{blend_id}")
def api_delete_custom_blend(blend_id: str):
    try:
        return delete_custom_blend(get_maestri_db(), blend_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/roulette")
def api_spin_roulette(
    goal: str | None = Query(default=None),
    only_locked: bool = Query(default=True),
    only_in_stock: bool = Query(default=True),
    ignore_cutoff: bool = Query(default=False),
    allow_base_free: bool = Query(default=True),
    only_base_free: bool = Query(default=False),
):
    return spin_roulette(
        get_maestri_db(),
        goal=goal,
        only_locked=only_locked,
        only_in_stock=only_in_stock,
        ignore_cutoff=ignore_cutoff,
        allow_base_free=allow_base_free,
        only_base_free=only_base_free,
    )


# ---------- CháDex 3.0: Sommelier Agora, Comparator & Persistent Cold Brew ----------


def _try_fetch_ha_temp() -> float | None:
    """Tenta ler temperatura ambiente do Home Assistant (se configurado), timeout curto 1.5s."""
    try:
        base_db = get_base_db()
        if hasattr(base_db, "get_setting"):
            ha_url = (base_db.get_setting("ha_url") or "").strip().rstrip("/")
            ha_token = (base_db.get_setting("ha_token") or "").strip()
            ha_temp_entity = (base_db.get_setting("ha_temp_entity") or "").strip()
        else:
            return None
        if not ha_url or not ha_token or not ha_temp_entity:
            return None
        import urllib.request
        import json as _json
        req = urllib.request.Request(
            f"{ha_url}/api/states/{ha_temp_entity}",
            headers={"Authorization": f"Bearer {ha_token}"},
        )
        with urllib.request.urlopen(req, timeout=1.5) as resp:
            data = _json.loads(resp.read().decode("utf-8"))
            val = float(data.get("state"))
            if -10.0 <= val <= 55.0:
                return val
    except Exception:
        return None
    return None


@router.get("/sommelier-now")
def api_sommelier_now(
    weather: str = Query(default="ameno"),
    room_temp_c: float | None = Query(default=None),
):
    temp_val = room_temp_c if room_temp_c is not None else _try_fetch_ha_temp()
    return get_sommelier_now(get_maestri_db(), weather=weather, room_temp_c=temp_val)


@router.post("/compare")
def api_compare_blends(payload: CompareBlendsPayload):
    return compare_blends(get_maestri_db(), payload.blend_ids)


@router.get("/cold-brews")
def api_list_cold_brews(active_only: bool = Query(default=True)):
    return {"cold_brews": list_cold_brews(get_maestri_db(), active_only=active_only)}


@router.post("/cold-brews/start", status_code=201)
def api_start_cold_brew(payload: StartColdBrewPayload):
    try:
        return start_cold_brew(
            get_maestri_db(),
            blend_id=payload.blend_id,
            volume_ml=payload.volume_ml,
            duration_hours=payload.duration_hours,
            notes=payload.notes,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/cold-brews/{cold_brew_id}/finish")
def api_finish_cold_brew(cold_brew_id: int):
    try:
        return finish_cold_brew(get_maestri_db(), cold_brew_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
