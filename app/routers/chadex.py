from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.chadex import (
    create_custom_blend,
    create_tea_jar,
    delete_custom_blend,
    delete_tea_jar,
    drink_blend,
    get_blend_by_id,
    get_chadex_overview,
    list_tea_jars,
    query_blends,
    rate_blend,
    spin_roulette,
    update_tea_jar,
)
from app.routers import get_maestri_db

router = APIRouter(prefix="/api/maestri/chadex", tags=["Maestri ChaDex"])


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


class RateBlendPayload(BaseModel):
    rating: float = Field(..., ge=0.0, le=10.0)
    aroma: float | None = Field(default=None, ge=0.0, le=10.0)
    flavor: float | None = Field(default=None, ge=0.0, le=10.0)
    satiety: float | None = Field(default=None, ge=0.0, le=10.0)
    mode: str = Field(default="Quente", pattern="^(Quente|Gelado|Ambos)$")
    notes: str | None = Field(default=None, max_length=1000)
    log_cup: bool = True


class DrinkBlendPayload(BaseModel):
    cups: int = Field(default=1, ge=1, le=50)


class CustomBlendCreate(BaseModel):
    id: str | None = Field(default=None, max_length=40)
    name: str = Field(..., min_length=1, max_length=120)
    base_id: str | None = Field(default=None, max_length=40)
    ingredient_ids: list[str] = Field(..., min_length=2, max_length=8)
    rarity: str = Field(default="Lendário", max_length=40)
    xp_rarity: int = Field(default=120, ge=10, le=500)
    description: str = Field(default="", max_length=500)
    is_boss: bool = False


# ---------- Overview & Profile ----------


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
        "caffeine_cutoff_active": ov["caffeine_cutoff_active"],
        "caffeine_cutoff_hour": ov["caffeine_cutoff_hour"],
        "current_hour": ov["current_hour"],
    }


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


# ---------- Blends Catalog, Rate, Drink, Custom, Roulette ----------


@router.get("/blends")
def api_query_blends(
    q: str | None = Query(default=None),
    base_id: str | None = Query(default=None),
    rarity: str | None = Query(default=None),
    caffeine: str | None = Query(default=None),
    status: str | None = Query(default=None),
    only_in_stock: bool = Query(default=False),
    sort: str = Query(default="id"),
    limit: int = Query(default=60, ge=1, le=1100),
    offset: int = Query(default=0, ge=0),
):
    return query_blends(
        get_maestri_db(),
        q=q,
        base_id=base_id,
        rarity=rarity,
        caffeine=caffeine,
        status=status,
        only_in_stock=only_in_stock,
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
            mode=payload.mode,
            notes=payload.notes,
            log_cup=payload.log_cup,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/blends/{blend_id}/drink")
def api_drink_blend(blend_id: str, payload: DrinkBlendPayload | None = None):
    cups = payload.cups if payload is not None else 1
    try:
        return drink_blend(get_maestri_db(), blend_id=blend_id, cups=cups)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/custom", status_code=201)
def api_create_custom_blend(payload: CustomBlendCreate):
    try:
        return create_custom_blend(get_maestri_db(), payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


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
):
    return spin_roulette(
        get_maestri_db(),
        goal=goal,
        only_locked=only_locked,
        only_in_stock=only_in_stock,
        ignore_cutoff=ignore_cutoff,
    )
