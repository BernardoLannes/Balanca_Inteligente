from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, HTTPException, Query
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from app.agent_copilot import (
    AGENT_MODES,
    chat_with_copilot,
    clear_chat_messages,
    execute_agent_actions,
    list_chat_messages,
)
from app.bio_nutri_ai import (
    analisar_biometria_tendencia,
    auditar_plano_diario,
    otimizar_lista_compras,
    planejar_refeicao_ou_ajuste,
    simular_estrategia_meta,
)
from app.chadex_ai import (
    analise_perfil_paladar,
    criar_blend_alquimico,
    desafio_do_dia_inteligente,
    diagnosticar_e_melhorar_blend,
    gerar_missoes_semanais,
    revisar_blend_album,
    sommelier_proativo_ia,
    sugerir_proxima_compra_granel,
)
from app.export_service import (
    export_maestri_csv,
    export_maestri_json,
    export_maestri_xlsx,
    import_maestri_json,
)
from app.gemini_service import (
    adjust_salad_mix,
    analyze_receipt_image,
    analyze_workout_session,
    apply_receipt_updates,
    ask_copilot,
    create_custom_boss_blend,
    generate_weekly_briefing,
    get_ai_config,
    get_ai_usage_summary,
    night_hunger_assistant,
    optimize_micronutrients,
    suggest_nutrition_swap,
    suggest_rain_reschedule,
    suggest_tea_blends_now,
    update_ai_config,
)
from app.routers import get_base_db, get_maestri_db
from app.workout_ai import (
    debriefing_pos_treino,
    gerar_roadmap_skill,
    gerar_treino_adaptado,
    revisao_semanal_treino_dieta,
    substituir_exercicio_em_tempo_real,
)

router = APIRouter(prefix="/api/maestri", tags=["Quíron AI & Export"])


# ---------- Schemas ----------


class AIConfigUpdate(BaseModel):
    api_key: str | None = None
    model_fast: str | None = None
    model_deep: str | None = None
    caffeine_cutoff_hour: int | None = Field(default=None, ge=0, le=23)


class ReceiptOCRPayload(BaseModel):
    image_base64: str = Field(..., min_length=1)
    mime_type: str = Field(default="image/jpeg", max_length=60)
    model: str | None = None


class ReceiptUpdateItem(BaseModel):
    match_type: str = Field(..., pattern="^(food|tea_jar)$")
    match_id: str = Field(..., min_length=1, max_length=80)
    price: float | None = Field(default=None, ge=0.0, le=100000.0)
    add_stock_g: float | None = Field(default=None, ge=0.0, le=100000.0)


class ReceiptApplyPayload(BaseModel):
    updates: list[ReceiptUpdateItem] = Field(default_factory=list)


class NutritionSwapPayload(BaseModel):
    food_id: str = Field(..., min_length=1, max_length=80)
    reason: str = Field(default="", max_length=300)


class ForceRefreshPayload(BaseModel):
    force_refresh: bool = False


class CopilotAskPayload(BaseModel):
    question: str = Field(..., min_length=2, max_length=1200)


class SaladAdjustPayload(BaseModel):
    missing_food_ids: list[str] | None = None
    available_food_ids: list[str] | None = None
    meal_key: str = "almoco"


class AgentChatPayload(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    mode: str = "geral"
    auto_execute: bool = False
    active_tab: str = ""
    focus_context: dict[str, Any] | None = None


class AgentExecutePayload(BaseModel):
    actions: list[dict[str, Any]] = Field(default_factory=list)


class NightHungerPayload(BaseModel):
    context_note: str = Field(default="", max_length=400)


class WorkoutCoachPayload(BaseModel):
    session_id: int = Field(..., ge=1)
    force_refresh: bool = False


class RainReschedulePayload(BaseModel):
    date: str | None = None
    note: str = Field(default="", max_length=400)


class TeaSuggestPayload(BaseModel):
    goal: str = Field(default="", max_length=300)


class TeaBossCreatePayload(BaseModel):
    theme: str = Field(default="", max_length=300)
    zero_caffeine: bool | None = None


class WorkoutAdaptPayload(BaseModel):
    request_text: str = Field(..., min_length=1, max_length=1200)
    duration_min: int | None = Field(default=None, ge=10, le=180)


class WorkoutDebriefPayload(BaseModel):
    session_id: int = Field(..., ge=1)


class WorkoutRoadmapPayload(BaseModel):
    skill_id: str = Field(..., min_length=1, max_length=80)


class WorkoutSwapExercisePayload(BaseModel):
    exercise_id: str = Field(..., min_length=1, max_length=80)
    reason: str = Field(default="", max_length=400)


# ---------- Co-Piloto IA Routes ----------


@router.get("/ai/config")
def api_get_ai_config():
    return get_ai_config(get_maestri_db())


@router.get("/ai/status")
def api_get_ai_status():
    return get_ai_config(get_maestri_db())


@router.put("/ai/config")
def api_update_ai_config(payload: AIConfigUpdate):
    try:
        return update_ai_config(get_maestri_db(), payload.model_dump(exclude_unset=True))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/ai/usage")
def api_get_ai_usage():
    return get_ai_usage_summary(get_maestri_db())


@router.post("/ai/receipt-ocr")
async def api_receipt_ocr(payload: ReceiptOCRPayload):
    try:
        return await analyze_receipt_image(
            get_base_db(),
            get_maestri_db(),
            image_base64=payload.image_base64,
            mime_type=payload.mime_type,
            model=payload.model,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/ai/receipt-apply")
def api_receipt_apply(payload: ReceiptApplyPayload):
    return apply_receipt_updates(
        get_maestri_db(),
        [u.model_dump() for u in payload.updates],
    )


@router.post("/ai/nutrition-swap")
async def api_nutrition_swap(payload: NutritionSwapPayload):
    try:
        return await suggest_nutrition_swap(
            get_base_db(),
            get_maestri_db(),
            food_id=payload.food_id,
            reason=payload.reason,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/ai/micro-optimize")
async def api_micro_optimize(
    payload: ForceRefreshPayload | None = Body(default=None),
):
    p = payload or ForceRefreshPayload()
    return await optimize_micronutrients(
        get_base_db(),
        get_maestri_db(),
        force_refresh=p.force_refresh,
    )


@router.post("/ai/night-hunger")
async def api_night_hunger(
    payload: NightHungerPayload | None = Body(default=None),
):
    p = payload or NightHungerPayload()
    return await night_hunger_assistant(
        get_base_db(),
        get_maestri_db(),
        context_note=p.context_note,
    )


@router.post("/ai/workout-coach")
async def api_workout_coach(payload: WorkoutCoachPayload):
    try:
        return await analyze_workout_session(
            get_base_db(),
            get_maestri_db(),
            session_id=payload.session_id,
            force_refresh=payload.force_refresh,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/ai/rain-reschedule")
async def api_rain_reschedule(
    payload: RainReschedulePayload | None = Body(default=None),
):
    p = payload or RainReschedulePayload()
    return await suggest_rain_reschedule(
        get_base_db(),
        get_maestri_db(),
        date_str=p.date,
        note=p.note,
    )


@router.post("/ai/tea-suggest")
async def api_tea_suggest(
    payload: TeaSuggestPayload | None = Body(default=None),
):
    p = payload or TeaSuggestPayload()
    return await suggest_tea_blends_now(
        get_base_db(),
        get_maestri_db(),
        goal=p.goal,
    )


@router.post("/ai/tea-boss-create")
async def api_tea_boss_create(
    payload: TeaBossCreatePayload | None = Body(default=None),
):
    p = payload or TeaBossCreatePayload()
    return await create_custom_boss_blend(
        get_base_db(),
        get_maestri_db(),
        theme=p.theme,
        zero_caffeine=p.zero_caffeine,
    )


@router.post("/ai/weekly-briefing")
async def api_weekly_briefing(
    payload: ForceRefreshPayload | None = Body(default=None),
):
    p = payload or ForceRefreshPayload()
    return await generate_weekly_briefing(
        get_base_db(),
        get_maestri_db(),
        force_refresh=p.force_refresh,
    )


@router.post("/ai/ask")
async def api_copilot_ask(payload: CopilotAskPayload):
    try:
        return await ask_copilot(
            get_base_db(),
            get_maestri_db(),
            question=payload.question,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/ai/salad-adjust")
async def api_salad_adjust(payload: SaladAdjustPayload | None = Body(default=None)):
    p = payload or SaladAdjustPayload()
    return await adjust_salad_mix(
        get_base_db(),
        get_maestri_db(),
        missing_food_ids=p.missing_food_ids,
        available_food_ids=p.available_food_ids,
        meal_key=p.meal_key,
    )


@router.get("/ai/chat/history")
def api_chat_history(
    mode: str | None = Query(default=None),
    limit: int = Query(default=40, ge=1, le=200),
):
    return {
        "mode": mode,
        "modes": list(AGENT_MODES.values()),
        "messages": list_chat_messages(get_maestri_db(), mode=mode, limit=limit),
    }


@router.delete("/ai/chat/history")
def api_clear_chat_history(mode: str | None = Query(default=None)):
    return clear_chat_messages(get_maestri_db(), mode=mode)


@router.post("/ai/chat")
async def api_agent_chat(payload: AgentChatPayload):
    try:
        return await chat_with_copilot(
            get_base_db(),
            get_maestri_db(),
            message=payload.message,
            mode=payload.mode,
            auto_execute=payload.auto_execute,
            active_tab=payload.active_tab,
            focus_context=payload.focus_context,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/ai/chat/execute")
def api_agent_execute(payload: AgentExecutePayload):
    results = execute_agent_actions(get_base_db(), get_maestri_db(), payload.actions)
    live_workout = None
    for r in results:
        if r.get("ok") and r.get("type") == "start_live_workout" and isinstance(r.get("live_workout"), dict):
            live_workout = r["live_workout"]
    return {
        "ok": all(r.get("ok") for r in results) if results else True,
        "live_workout": live_workout,
        "results": results,
    }


# ---------- Treinos 2.0 IA Routes ----------


@router.post("/ai/workout/adapt")
async def api_workout_adapt(payload: WorkoutAdaptPayload):
    try:
        return await gerar_treino_adaptado(
            get_base_db(),
            get_maestri_db(),
            request_text=payload.request_text,
            duration_min=payload.duration_min,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/ai/workout/debrief")
async def api_workout_debrief(payload: WorkoutDebriefPayload):
    try:
        return await debriefing_pos_treino(
            get_base_db(),
            get_maestri_db(),
            session_id=payload.session_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/ai/workout/roadmap")
async def api_workout_roadmap(payload: WorkoutRoadmapPayload):
    try:
        return await gerar_roadmap_skill(
            get_base_db(),
            get_maestri_db(),
            skill_id=payload.skill_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/ai/workout/swap-exercise")
async def api_workout_swap_exercise(payload: WorkoutSwapExercisePayload):
    try:
        return await substituir_exercicio_em_tempo_real(
            get_base_db(),
            get_maestri_db(),
            exercise_id=payload.exercise_id,
            reason=payload.reason,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/ai/workout/weekly-review")
async def api_workout_weekly_review(
    payload: ForceRefreshPayload | None = Body(default=None),
):
    p = payload or ForceRefreshPayload()
    return await revisao_semanal_treino_dieta(
        get_base_db(),
        get_maestri_db(),
        force_refresh=p.force_refresh,
    )


# ---------- CháDex 2.0: 6 Fluxos Alquimista Quíron AI ----------


class ChadexAlchemyCreatePayload(BaseModel):
    request_text: str = Field(default="", max_length=600)
    modo_base: str = Field(default="livre", pattern="^(livre|sem_base_obrigatorio|com_base)$")
    zero_caffeine: bool | None = None


class ChadexRefinePayload(BaseModel):
    blend_id: str = Field(..., min_length=1, max_length=40)
    feedback: str = Field(default="", max_length=600)
    quick_tags: list[str] | None = None


class ChadexSmartChallengePayload(BaseModel):
    goal: str = Field(default="", max_length=120)
    permitir_sem_base: bool = True


class ChadexWeeklyQuestsPayload(BaseModel):
    apply_to_db: bool = True


@router.post("/ai/chadex/create-alchemy")
async def api_chadex_create_alchemy(
    payload: ChadexAlchemyCreatePayload | None = Body(default=None),
):
    p = payload or ChadexAlchemyCreatePayload()
    return await criar_blend_alquimico(
        get_base_db(),
        get_maestri_db(),
        request_text=p.request_text,
        modo_base=p.modo_base,
        zero_caffeine=p.zero_caffeine,
    )


@router.post("/ai/chadex/refine-blend")
async def api_chadex_refine_blend(payload: ChadexRefinePayload):
    try:
        return await diagnosticar_e_melhorar_blend(
            get_base_db(),
            get_maestri_db(),
            blend_id=payload.blend_id,
            feedback=payload.feedback,
            quick_tags=payload.quick_tags,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/ai/chadex/smart-challenge")
async def api_chadex_smart_challenge(
    payload: ChadexSmartChallengePayload | None = Body(default=None),
):
    p = payload or ChadexSmartChallengePayload()
    return await desafio_do_dia_inteligente(
        get_base_db(),
        get_maestri_db(),
        goal=p.goal,
        permitir_sem_base=p.permitir_sem_base,
    )


@router.post("/ai/chadex/weekly-quests")
async def api_chadex_weekly_quests(
    payload: ChadexWeeklyQuestsPayload | None = Body(default=None),
):
    p = payload or ChadexWeeklyQuestsPayload()
    return await gerar_missoes_semanais(
        get_base_db(),
        get_maestri_db(),
        apply_to_db=p.apply_to_db,
    )


@router.post("/ai/chadex/palate-profile")
async def api_chadex_palate_profile():
    return await analise_perfil_paladar(get_base_db(), get_maestri_db())


class ChadexReviewPayload(BaseModel):
    blend_id: str = Field(..., min_length=1, max_length=40)
    user_note: str = Field(default="", max_length=600)


class ChadexSommelierProactivePayload(BaseModel):
    weather: str = Field(default="ameno", max_length=20)
    room_temp_c: float | None = Field(default=None, ge=-10.0, le=55.0)


@router.post("/ai/chadex/restock-suggest")
async def api_chadex_restock_suggest():
    return await sugerir_proxima_compra_granel(get_base_db(), get_maestri_db())


@router.post("/ai/chadex/review-blend")
async def api_chadex_review_blend(payload: ChadexReviewPayload):
    try:
        return await revisar_blend_album(
            get_base_db(),
            get_maestri_db(),
            blend_id=payload.blend_id,
            user_note=payload.user_note,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/ai/chadex/sommelier-proactive")
async def api_chadex_sommelier_proactive(
    payload: ChadexSommelierProactivePayload | None = Body(default=None),
):
    p = payload or ChadexSommelierProactivePayload()
    return await sommelier_proativo_ia(
        get_base_db(),
        get_maestri_db(),
        weather=p.weather,
        room_temp_c=p.room_temp_c,
    )


# ---------- Biometria & Nutrição: 5 Fluxos Quíron AI ----------


class BioGoalStrategyPayload(BaseModel):
    target_weight_kg: float | None = Field(default=None, gt=25, lt=250)
    goal_deadline: str | None = Field(default=None, max_length=20)
    priority: str = Field(default="definicao_preservando_forca", max_length=120)


class NutritionAuditPayload(BaseModel):
    date: str | None = Field(default=None, max_length=20)


class NutritionSmartMealPayload(BaseModel):
    goal_prompt: str = Field(default="", max_length=600)
    meal_key: str = Field(default="extra", max_length=40)
    budget_max_brl: float | None = Field(default=None, gt=0, le=200)


class NutritionOptimizeShoppingPayload(BaseModel):
    days: int = Field(default=7, ge=1, le=90)
    budget_brl: float | None = Field(default=None, gt=0, le=5000)


@router.post("/ai/biometrics/analyze")
async def api_bio_analyze():
    return await analisar_biometria_tendencia(get_base_db(), get_maestri_db())


@router.post("/ai/biometrics/goal-strategy")
async def api_bio_goal_strategy(payload: BioGoalStrategyPayload | None = Body(default=None)):
    p = payload or BioGoalStrategyPayload()
    return await simular_estrategia_meta(
        get_base_db(),
        get_maestri_db(),
        target_weight_kg=p.target_weight_kg,
        goal_deadline=p.goal_deadline,
        priority=p.priority,
    )


@router.post("/ai/nutrition/audit-day")
async def api_nutrition_audit_day(payload: NutritionAuditPayload | None = Body(default=None)):
    p = payload or NutritionAuditPayload()
    return await auditar_plano_diario(get_base_db(), get_maestri_db(), date_str=p.date)


@router.post("/ai/nutrition/smart-meal")
async def api_nutrition_smart_meal(payload: NutritionSmartMealPayload | None = Body(default=None)):
    p = payload or NutritionSmartMealPayload()
    return await planejar_refeicao_ou_ajuste(
        get_base_db(),
        get_maestri_db(),
        goal_prompt=p.goal_prompt,
        meal_key=p.meal_key,
        budget_max_brl=p.budget_max_brl,
    )


@router.post("/ai/nutrition/optimize-shopping")
async def api_nutrition_optimize_shopping(payload: NutritionOptimizeShoppingPayload | None = Body(default=None)):
    p = payload or NutritionOptimizeShoppingPayload()
    return await otimizar_lista_compras(
        get_base_db(),
        get_maestri_db(),
        days=p.days,
        budget_brl=p.budget_brl,
    )


# ---------- Export & Import Routes ----------


@router.get("/export/json")
def api_export_json():
    data = export_maestri_json(get_base_db(), get_maestri_db())
    return JSONResponse(
        content=data,
        headers={"Content-Disposition": 'attachment; filename="quiron_backup.json"'},
    )


@router.post("/import/json")
def api_import_json(payload: dict[str, Any]):
    try:
        return import_maestri_json(get_maestri_db(), payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/export/csv")
def api_export_csv(
    table: str = Query(default="foods"),
    days: int = Query(default=7, ge=1, le=90),
):
    try:
        filename, csv_content = export_maestri_csv(
            get_base_db(),
            get_maestri_db(),
            table=table,
            days=days,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return StreamingResponse(
        iter([csv_content]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/export/xlsx")
def api_export_xlsx():
    xlsx_bytes = export_maestri_xlsx(get_base_db(), get_maestri_db())
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="quiron_dados.xlsx"'},
    )
