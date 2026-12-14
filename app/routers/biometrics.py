from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.biometrics import get_biometrics_summary, log_hydration, update_biometrics
from app.routers import get_base_db, get_maestri_db

router = APIRouter(prefix="/api/maestri", tags=["Maestri Biometria"])


class BiometricsUpdate(BaseModel):
    profile_id: int | None = None
    weight_source: str | None = None
    manual_weight_kg: float | None = Field(default=None, gt=20, lt=300)
    reference_weight_kg: float | None = Field(default=None, gt=20, lt=300)
    reference_date: str | None = None
    target_weight_kg: float | None = Field(default=None, gt=20, lt=300)
    goal_title: str | None = None
    goal_deadline: str | None = None
    height_cm: float | None = Field(default=None, gt=100, lt=250)
    age: int | None = Field(default=None, ge=10, le=120)
    sex: str | None = None
    activity_level: str | None = None
    custom_activity_factor: float | None = Field(default=None, gt=1.0, lt=2.8)
    body_fat_pct: float | None = Field(default=None, ge=3.0, le=65.0)
    water_ml_per_kg: float | None = Field(default=None, ge=15.0, le=80.0)
    water_bonus_ml: float | None = Field(default=None, ge=0.0, le=3000.0)
    auto_scale_enabled: bool | None = None


class HydrationPayload(BaseModel):
    log_date: str | None = None
    water_ml: int = Field(default=0, ge=0, le=15000)
    delta_ml: int | None = Field(default=None, ge=-5000, le=5000)


@router.get("/biometrics")
def api_get_biometrics():
    return get_biometrics_summary(get_base_db(), get_maestri_db())


@router.put("/biometrics")
def api_update_biometrics(payload: BiometricsUpdate):
    try:
        updates = payload.model_dump(exclude_unset=True)
        return update_biometrics(get_base_db(), get_maestri_db(), updates)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/hydration")
def api_log_hydration(payload: HydrationPayload):
    return log_hydration(
        get_maestri_db(),
        log_date=payload.log_date,
        water_ml=payload.water_ml,
        delta_ml=payload.delta_ml,
    )
