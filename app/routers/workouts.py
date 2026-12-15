from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.routers import get_base_db, get_maestri_db
from app.workouts import (
    create_equipment,
    create_exercise,
    create_session,
    create_template,
    delete_exercise,
    delete_session,
    delete_template,
    get_exercise_history,
    get_session,
    get_skill_trees,
    get_template,
    get_weekly_cross_dashboard,
    list_equipment,
    list_exercises,
    list_sessions,
    list_templates,
    set_exercise_status,
    update_equipment,
    update_exercise,
    update_session,
    update_template,
)

router = APIRouter(prefix="/api/maestri", tags=["Treinos"])


# ---------- Schemas: Equipment ----------


class EquipmentCreate(BaseModel):
    id: str | None = Field(default=None, max_length=60)
    name: str = Field(..., min_length=1, max_length=120)
    category: str = Field(default="band", max_length=40)
    band_tension_min_kg: float = Field(default=0.0, ge=0.0, le=300.0)
    band_tension_max_kg: float | None = Field(default=None, ge=0.0, le=300.0)
    band_color: str = Field(default="", max_length=30)
    available: bool = True


class EquipmentUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    category: str | None = Field(default=None, max_length=40)
    band_tension_min_kg: float | None = Field(default=None, ge=0.0, le=300.0)
    band_tension_max_kg: float | None = Field(default=None, ge=0.0, le=300.0)
    band_color: str | None = Field(default=None, max_length=30)
    available: bool | None = None


# ---------- Schemas: Exercises 2.0 ----------


class ExerciseCreate(BaseModel):
    id: str | None = Field(default=None, max_length=60)
    name: str = Field(..., min_length=1, max_length=140)
    modality: str = Field(default="calistenia")
    muscle_group: str = Field(default="", max_length=160)
    pattern: str = Field(default="puxada_vertical", max_length=60)
    primary_muscles: list[str] = Field(default_factory=list)
    secondary_muscles: list[str] = Field(default_factory=list)
    level: int = Field(default=2, ge=1, le=5)
    metric_type: str = Field(default="reps", max_length=30)
    equipment_required: list[str] = Field(default_factory=list)
    band_usage: str = Field(default="nenhum", max_length=30)
    band_anchor: str = Field(default="nenhum", max_length=60)
    progression_tree: str = Field(default="pullup", max_length=60)
    prev_exercise_id: str | None = Field(default=None, max_length=60)
    next_exercise_id: str | None = Field(default=None, max_length=60)
    default_tempo: str = Field(default="3-1-1-0", max_length=30)
    mastery_criteria: str = Field(default="3x10 E>=8", max_length=80)
    maestri_cues: str = Field(default="", max_length=500)
    status: str | None = None
    default_sets: int = Field(default=3, ge=1, le=20)
    default_reps: int = Field(default=10, ge=1, le=500)
    default_rest_sec: int = Field(default=90, ge=0, le=900)
    notes: str = Field(default="", max_length=500)


class ExerciseUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=140)
    modality: str | None = None
    muscle_group: str | None = Field(default=None, max_length=160)
    pattern: str | None = Field(default=None, max_length=60)
    primary_muscles: list[str] | None = None
    secondary_muscles: list[str] | None = None
    level: int | None = Field(default=None, ge=1, le=5)
    metric_type: str | None = Field(default=None, max_length=30)
    equipment_required: list[str] | None = None
    band_usage: str | None = Field(default=None, max_length=30)
    band_anchor: str | None = Field(default=None, max_length=60)
    progression_tree: str | None = Field(default=None, max_length=60)
    prev_exercise_id: str | None = Field(default=None, max_length=60)
    next_exercise_id: str | None = Field(default=None, max_length=60)
    default_tempo: str | None = Field(default=None, max_length=30)
    mastery_criteria: str | None = Field(default=None, max_length=80)
    maestri_cues: str | None = Field(default=None, max_length=500)
    status: str | None = None
    default_sets: int | None = Field(default=None, ge=1, le=20)
    default_reps: int | None = Field(default=None, ge=1, le=500)
    default_rest_sec: int | None = Field(default=None, ge=0, le=900)
    notes: str | None = Field(default=None, max_length=500)


class ExerciseStatusPatch(BaseModel):
    status: str = Field(..., min_length=1, max_length=40)


# ---------- Schemas: Templates 2.0 ----------


class TemplateExercisePayload(BaseModel):
    exercise_id: str = Field(..., min_length=1, max_length=80)
    sort_order: int | None = Field(default=None, ge=0, le=200)
    sets: int = Field(default=3, ge=1, le=20)
    target_min: int | None = Field(default=None, ge=1, le=600)
    target_max: int | None = Field(default=None, ge=1, le=600)
    rest_sec: int | None = Field(default=None, ge=0, le=900)
    target_p: float | None = Field(default=8.5, ge=1.0, le=10.0)
    target_e: float | None = Field(default=8.0, ge=1.0, le=10.0)
    suggested_band_mode: str = Field(default="nenhum", max_length=30)
    suggested_band_id: str | None = Field(default=None, max_length=60)
    notes: str = Field(default="", max_length=300)


class TemplateCreate(BaseModel):
    id: str | None = Field(default=None, max_length=60)
    name: str = Field(..., min_length=1, max_length=140)
    modality: str = Field(default="calistenia")
    goal_tag: str = Field(default="hipertrofia", max_length=40)
    estimated_duration_min: int = Field(default=45, ge=5, le=300)
    recommended_modes: list[str] = Field(default_factory=lambda: ["qualquer"])
    exercise_ids: list[str] = Field(default_factory=list)
    items: list[TemplateExercisePayload] | None = None


class TemplateUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=140)
    modality: str | None = None
    goal_tag: str | None = Field(default=None, max_length=40)
    estimated_duration_min: int | None = Field(default=None, ge=5, le=300)
    recommended_modes: list[str] | None = None
    exercise_ids: list[str] | None = None
    items: list[TemplateExercisePayload] | None = None


# ---------- Schemas: Sessions 2.0 ----------


class WorkoutSetPayload(BaseModel):
    exercise_id: str | None = None
    exercise_name: str | None = None
    set_number: int | None = Field(default=None, ge=1, le=50)
    reps: int | None = Field(default=None, ge=0, le=1000)
    reps_or_sec: int | None = Field(default=None, ge=0, le=3600)
    load_kg: float | None = Field(default=None, ge=0.0, le=500.0)
    extra_load_kg: float | None = Field(default=None, ge=0.0, le=500.0)
    band_id: str | None = Field(default=None, max_length=60)
    band_mode: str = Field(default="nenhum", max_length=30)
    effective_load_kg: float | None = Field(default=None, ge=0.0, le=600.0)
    rpe_p: float = Field(default=7.0, ge=1.0, le=10.0)
    exec_e: float = Field(default=8.0, ge=1.0, le=10.0)
    technical_failure: bool = False
    completed: bool = True
    completed_at: str | None = Field(default=None, max_length=60)
    actual_rest_sec: int | None = Field(default=None, ge=0, le=7200)
    notes: str = Field(default="", max_length=300)


class WorkoutSessionCreate(BaseModel):
    session_date: str | None = None
    modality: str = Field(default="calistenia")
    title: str = Field(default="", max_length=150)
    template_id: str | None = None
    duration_min: float = Field(default=0.0, ge=0.0, le=1440.0)
    distance_km: float | None = Field(default=None, ge=0.0, le=200.0)
    pace_min_km: float | None = Field(default=None, gt=0.0, le=60.0)
    avg_rpe_p: float | None = Field(default=None, ge=1.0, le=10.0)
    avg_exec_e: float | None = Field(default=None, ge=1.0, le=10.0)
    rpe_p: float | None = Field(default=None, ge=1.0, le=10.0)
    exec_e: float | None = Field(default=None, ge=1.0, le=10.0)
    bodyweight_kg: float | None = Field(default=None, gt=20.0, lt=300.0)
    surface: str = Field(default="", max_length=60)
    ai_debriefing: str = Field(default="", max_length=4000)
    weather_rescheduled: bool = False
    reschedule_note: str = Field(default="", max_length=300)
    planned_sets: int | None = Field(default=None, ge=0, le=500)
    completed_sets: int | None = Field(default=None, ge=0, le=500)
    completion_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    avg_rest_sec: int | None = Field(default=None, ge=0, le=7200)
    notes: str = Field(default="", max_length=1000)
    sets: list[WorkoutSetPayload] = Field(default_factory=list)


# ---------- Equipment Routes ----------


@router.get("/workouts/equipment")
def api_list_equipment(
    category: str | None = Query(default=None),
    only_available: bool = Query(default=False),
):
    return list_equipment(get_maestri_db(), category=category, only_available=only_available)


@router.post("/workouts/equipment", status_code=201)
def api_create_equipment(payload: EquipmentCreate):
    try:
        return create_equipment(get_maestri_db(), payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.put("/workouts/equipment/{eq_id}")
def api_update_equipment(eq_id: str, payload: EquipmentUpdate):
    try:
        updated = update_equipment(get_maestri_db(), eq_id, payload.model_dump(exclude_unset=True))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not updated:
        raise HTTPException(status_code=404, detail="Equipamento não encontrado.")
    return updated


# ---------- Exercises Routes ----------


@router.get("/workouts/exercises")
def api_list_exercises(
    modality: str | None = Query(default=None),
    pattern: str | None = Query(default=None),
    tree: str | None = Query(default=None),
    level: int | None = Query(default=None, ge=1, le=5),
    status: str | None = Query(default=None),
    q: str | None = Query(default=None),
):
    try:
        return list_exercises(
            get_maestri_db(),
            modality=modality,
            pattern=pattern,
            tree=tree,
            level=level,
            status=status,
            q=q,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/workouts/exercises", status_code=201)
def api_create_exercise(payload: ExerciseCreate):
    try:
        return create_exercise(get_maestri_db(), payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.put("/workouts/exercises/{ex_id}")
def api_update_exercise(ex_id: str, payload: ExerciseUpdate):
    try:
        updated = update_exercise(get_maestri_db(), ex_id, payload.model_dump(exclude_unset=True))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not updated:
        raise HTTPException(status_code=404, detail="Exercício não encontrado.")
    return updated


@router.patch("/workouts/exercises/{ex_id}/status")
def api_patch_exercise_status(ex_id: str, payload: ExerciseStatusPatch):
    try:
        updated = set_exercise_status(get_maestri_db(), ex_id, payload.status)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not updated:
        raise HTTPException(status_code=404, detail="Exercício não encontrado.")
    return updated


@router.delete("/workouts/exercises/{ex_id}")
def api_delete_exercise(ex_id: str):
    if not delete_exercise(get_maestri_db(), ex_id):
        raise HTTPException(status_code=404, detail="Exercício não encontrado.")
    return {"deleted": True, "id": ex_id}


# ---------- Skill Trees Route ----------


@router.get("/workouts/skill-trees")
def api_get_skill_trees():
    return get_skill_trees(get_maestri_db())


# ---------- Templates Routes ----------


@router.get("/workouts/templates")
def api_list_templates(modality: str | None = Query(default=None)):
    try:
        return list_templates(get_maestri_db(), modality=modality)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/workouts/templates/{tpl_id}")
def api_get_template(tpl_id: str):
    tpl = get_template(get_maestri_db(), tpl_id)
    if not tpl:
        raise HTTPException(status_code=404, detail="Template não encontrado.")
    return tpl


@router.post("/workouts/templates", status_code=201)
def api_create_template(payload: TemplateCreate):
    try:
        return create_template(get_maestri_db(), payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.put("/workouts/templates/{tpl_id}")
def api_update_template(tpl_id: str, payload: TemplateUpdate):
    try:
        updated = update_template(get_maestri_db(), tpl_id, payload.model_dump(exclude_unset=True))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not updated:
        raise HTTPException(status_code=404, detail="Template não encontrado.")
    return updated


@router.delete("/workouts/templates/{tpl_id}")
def api_delete_template(tpl_id: str):
    if not delete_template(get_maestri_db(), tpl_id):
        raise HTTPException(status_code=404, detail="Template não encontrado.")
    return {"deleted": True, "id": tpl_id}


# ---------- Sessions Routes ----------


@router.get("/workouts/sessions")
def api_list_sessions(
    limit: int = Query(default=50, ge=1, le=500),
    modality: str | None = Query(default=None),
):
    try:
        return list_sessions(get_maestri_db(), limit=limit, modality=modality)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/workouts/sessions/{session_id}")
def api_get_session(session_id: int):
    session = get_session(get_maestri_db(), session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Sessão de treino não encontrada.")
    return session


@router.post("/workouts/sessions", status_code=201)
def api_create_session(payload: WorkoutSessionCreate):
    try:
        return create_session(get_maestri_db(), payload.model_dump(), base_db=get_base_db())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


class WorkoutSessionUpdate(BaseModel):
    session_date: str | None = None
    modality: str | None = None
    title: str | None = Field(default=None, max_length=140)
    duration_min: float | None = Field(default=None, ge=0.0, le=600.0)
    distance_km: float | None = Field(default=None, ge=0.0, le=200.0)
    pace_min_km: float | None = Field(default=None, ge=1.0, le=30.0)
    avg_rpe_p: float | None = Field(default=None, ge=1.0, le=10.0)
    avg_exec_e: float | None = Field(default=None, ge=1.0, le=10.0)
    weather_rescheduled: bool | None = None
    reschedule_note: str | None = Field(default=None, max_length=300)
    notes: str | None = Field(default=None, max_length=1200)
    ai_debriefing: str | None = None


@router.put("/workouts/sessions/{session_id}")
def api_update_session(session_id: int, payload: WorkoutSessionUpdate):
    try:
        updated = update_session(get_maestri_db(), session_id, payload.model_dump(exclude_unset=True))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not updated:
        raise HTTPException(status_code=404, detail="Sessão de treino não encontrada.")
    return updated


@router.delete("/workouts/sessions/{session_id}")
def api_delete_session(session_id: int):
    if not delete_session(get_maestri_db(), session_id):
        raise HTTPException(status_code=404, detail="Sessão de treino não encontrada.")
    return {"deleted": True, "id": session_id}


# ---------- History & Weekly Cross-Dashboard Routes ----------


@router.get("/workouts/exercise/{ex_id}/history")
def api_exercise_history(ex_id: str):
    return get_exercise_history(get_maestri_db(), ex_id)


@router.get("/workouts/dashboard/weekly")
def api_workouts_weekly_dashboard(ref_date: str | None = Query(default=None)):
    return get_weekly_cross_dashboard(get_base_db(), get_maestri_db(), ref_date_str=ref_date)


@router.get("/workouts/summary")
def api_workouts_summary(ref_date: str | None = Query(default=None)):
    return get_weekly_cross_dashboard(get_base_db(), get_maestri_db(), ref_date_str=ref_date)


@router.get("/dashboard/weekly")
def api_global_weekly_dashboard(ref_date: str | None = Query(default=None)):
    return get_weekly_cross_dashboard(get_base_db(), get_maestri_db(), ref_date_str=ref_date)
