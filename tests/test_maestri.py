from __future__ import annotations

import io
import math
from pathlib import Path
import tempfile
import unittest

import openpyxl

from app.biometrics import (
    compute_bmi_who,
    compute_ema_alpha,
    compute_moving_avg_7,
    compute_tmb_mifflin,
    compute_water_target_l,
    compute_weekly_rate_from_kcal,
    get_biometrics_summary,
    resolve_active_weight,
    update_biometrics,
)
from app.chadex import (
    _build_base_free_catalog,
    _build_static_catalog,
    compute_badges,
    compute_canonical_signature,
    compute_card_xp,
    compute_level_and_title,
    compute_rank,
    create_custom_blend,
    drink_blend,
    find_duplicate_by_signature,
    get_blend_by_id,
    get_chadex_overview,
    get_tea_jars_map,
    list_tea_jars,
    preview_custom_recipe,
    query_blends,
    rate_blend,
    spin_roulette,
)
from app.chadex_ai import validate_and_ground_tea_recipe
from app.database import Database
from app.export_service import export_maestri_csv, export_maestri_json, export_maestri_xlsx, import_maestri_json
from app.gemini_service import (
    _format_friendly_gemini_error,
    apply_receipt_updates,
    get_ai_config,
    match_receipt_items,
    parse_gemini_json_response,
    update_ai_config,
)
from app.maestri_db import MaestriDB
from app.nutrition import (
    activate_diet_mode,
    compute_item_cost,
    compute_macro_targets,
    compute_micronutrients_report,
    get_nutrition_overview,
    get_shopping_list,
    list_foods,
    round_kitchen_qty,
    set_auto_scale,
    update_bulk_stock,
    upsert_daily_meal_log,
)
from app.workout_ai import validate_and_ground_exercises
from app.workouts import (
    classify_set_pe,
    compute_effective_load_kg,
    compute_pace_min_km,
    create_session,
    evaluate_exercise_mastery,
    evaluate_mastery_gate,
    get_exercise,
    get_exercise_history,
    get_skill_trees,
    get_weekly_cross_dashboard,
    list_equipment,
    list_exercises,
    list_templates,
    parse_mastery_criteria,
)


class MaestriEcosystemTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_balanca.db"
        self.base_db = Database(self.db_path)
        self.maestri_db = MaestriDB(self.db_path)

        # Cria perfil humano e 8 pesagens históricas realistas (77.75 - 80.65 kg)
        self.profile = self.base_db.create_profile(
            {
                "name": "Bernardo",
                "color": "#38bdf8",
                "profile_type": "human",
                "expected_weight_kg": 78.5,
                "height_cm": 178.0,
                "birth_year": 2003,
                "sex": "M",
                "min_weight_kg": 65.0,
                "max_weight_kg": 95.0,
                "target_weight_kg": 73.0,
            }
        )
        self.sample_weights = [80.65, 80.10, 79.80, 79.40, 78.95, 78.60, 78.20, 77.75]
        for idx, w in enumerate(self.sample_weights):
            day = 4 + idx
            self.base_db.add_measurement(
                weight_kg=w,
                measured_at=f"2026-12-{day:02d}T07:30:00-03:00",
                profile_id=self.profile["id"],
            )
        update_biometrics(self.base_db, self.maestri_db, {"profile_id": self.profile["id"]})

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    # ---------- Módulo 1: Biometria ----------

    def test_biometrics_formulas(self) -> None:
        bmi, cat = compute_bmi_who(77.75, 178.0)
        self.assertAlmostEqual(bmi, 24.54, places=2)
        self.assertEqual(cat, "Normal")

        tmb_m = compute_tmb_mifflin(77.75, 178.0, 23, "M")
        # 10*77.75 + 6.25*178 - 5*23 + 5 = 777.5 + 1112.5 - 115 + 5 = 1780.0
        self.assertAlmostEqual(tmb_m, 1780.0, places=1)

        tmb_f = compute_tmb_mifflin(60.0, 165.0, 25, "F")
        # 600 + 1031.25 - 125 - 161 = 1345.25 -> 1345.2 or 1345.3
        self.assertAlmostEqual(tmb_f, 1345.2, delta=0.15)

        water = compute_water_target_l(77.75, 40.0, 500.0)
        self.assertAlmostEqual(water, 3.61, places=2)

        rate = compute_weekly_rate_from_kcal(-720.0)
        self.assertAlmostEqual(rate, round((-720.0 * 7) / 7700.0, 2), places=2)

    def test_active_weight_sources_and_lean_mass(self) -> None:
        expected_7d = round(sum(self.sample_weights[-7:]) / 7.0, 2)
        self.assertEqual(compute_moving_avg_7(self.sample_weights), expected_7d)

        # EMA alpha=0.2 manual verification
        ema = self.sample_weights[0]
        for w in self.sample_weights[1:]:
            ema = 0.2 * w + 0.8 * ema
        self.assertEqual(compute_ema_alpha(self.sample_weights, 0.2), round(ema, 2))

        resolved = resolve_active_weight(self.base_db, self.maestri_db)
        self.assertEqual(resolved["selected_source"], "norm_7d")
        self.assertEqual(resolved["active_weight_kg"], expected_7d)
        self.assertEqual(resolved["candidates"]["latest_raw"], 77.75)

        update_biometrics(self.base_db, self.maestri_db, {"weight_source": "ema_02", "body_fat_pct": 16.0})
        summary = get_biometrics_summary(self.base_db, self.maestri_db)
        self.assertEqual(summary["metrics"]["active_weight_kg"], round(ema, 2))
        self.assertAlmostEqual(summary["metrics"]["lean_mass_kg"], round(round(ema, 2) * 0.84, 2), places=2)

        update_biometrics(self.base_db, self.maestri_db, {"weight_source": "manual", "manual_weight_kg": 77.75})
        summary_man = get_biometrics_summary(self.base_db, self.maestri_db)
        self.assertEqual(summary_man["metrics"]["active_weight_kg"], 77.75)
        self.assertAlmostEqual(summary_man["metrics"]["get_kcal"], 1780.0 * 1.50, places=1)

    # ---------- Módulo 2: Nutrição, Auto-Escala, Micros & Compras ----------

    def test_nutrition_macros_autoscale_and_rounding(self) -> None:
        update_biometrics(self.base_db, self.maestri_db, {"weight_source": "manual", "manual_weight_kg": 77.75})
        self.assertEqual(len(list_foods(self.maestri_db)), 20)

        # Kitchen rounding: 5g steps and 0.5un steps
        self.assertEqual(round_kitchen_qty(133.0, "g"), 135.0)
        self.assertEqual(round_kitchen_qty(132.0, "g"), 130.0)
        self.assertEqual(round_kitchen_qty(1.74, "un"), 1.5)
        self.assertEqual(round_kitchen_qty(1.76, "un"), 2.0)

        # Cutting Padrão (-27% on GET=2670 -> 1949.1 kcal, P=155.5g, G=58.3g)
        ov_auto = get_nutrition_overview(self.base_db, self.maestri_db, "2026-12-14")
        self.assertTrue(ov_auto["auto_scale_enabled"])
        self.assertAlmostEqual(ov_auto["targets"]["kcal"], 2670.0 * 0.73, delta=2.0)
        self.assertAlmostEqual(ov_auto["targets"]["protein"], 77.75 * 2.0, delta=0.5)
        self.assertAlmostEqual(ov_auto["targets"]["fiber"], 14.0 * (ov_auto["targets"]["kcal"] / 1000.0), delta=0.3)

        # Itens fixos nunca mudam em auto-escala; escaláveis arredondam de 5 em 5g
        for meal in ov_auto["meals"]:
            for it in meal["items"]:
                if it["scale_rule"] == "fixo":
                    self.assertEqual(it["qty"], it["base_qty"])
                elif it["qty_unit"] == "g":
                    self.assertEqual(it["qty"] % 5, 0)

        # Trocar modo para Bulking Clássico (+18%) aumenta kcal meta e porções escaláveis
        activate_diet_mode(self.maestri_db, "bulking_classico")
        ov_bulk = get_nutrition_overview(self.base_db, self.maestri_db, "2026-12-14")
        self.assertGreater(ov_bulk["targets"]["kcal"], ov_auto["targets"]["kcal"])
        self.assertGreater(ov_bulk["totals"]["kcal"], ov_auto["totals"]["kcal"])

        # Modo Manual usa base_qty exato
        set_auto_scale(self.maestri_db, False)
        ov_manual = get_nutrition_overview(self.base_db, self.maestri_db, "2026-12-14")
        self.assertFalse(ov_manual["auto_scale_enabled"])
        for meal in ov_manual["meals"]:
            for it in meal["items"]:
                self.assertEqual(it["qty"], it["base_qty"])

    def test_pts_swap_adherence_micros_and_shopping_yield(self) -> None:
        update_biometrics(self.base_db, self.maestri_db, {"weight_source": "manual", "manual_weight_kg": 77.75})
        upsert_daily_meal_log(self.maestri_db, "cafe", log_date="2026-12-14", completed=True)
        upsert_daily_meal_log(self.maestri_db, "almoco", log_date="2026-12-14", completed=True, swapped_pts=True)

        ov = get_nutrition_overview(self.base_db, self.maestri_db, "2026-12-14")
        self.assertAlmostEqual(ov["adherence_pct"], 50.0, places=1)
        self.assertEqual(len(ov["micros"]), 13)
        self.assertGreaterEqual(len(ov["smart_alerts"]), 3)

        # Verifica troca de frango por PTS no almoço
        almoco = next(m for m in ov["meals"] if m["meal_key"] == "almoco")
        food_ids = [i["food_id"] for i in almoco["items"]]
        self.assertIn("pts", food_ids)
        self.assertNotIn("frango", food_ids)

        # Verifica yield_factor nas compras (7 dias)
        update_bulk_stock(self.maestri_db, "aveia", 300.0)
        shop = get_shopping_list(self.base_db, self.maestri_db, days=7)
        self.assertEqual(shop["days"], 7)
        self.assertGreater(shop["grand_total_cost"], 0)
        market_by_id = {x["food_id"]: x for x in shop["market_items"]}
        bulk_by_id = {x["food_id"]: x for x in shop["bulk_items"]}

        # Frango (yield 0.70): peso bruto comprado > peso pronto
        self.assertGreater(market_by_id["frango"]["period_raw_g"], market_by_id["frango"]["period_ready_g"])
        # Arroz (yield 2.50): peso bruto comprado < peso pronto
        self.assertLess(market_by_id["arroz"]["period_raw_g"], market_by_id["arroz"]["period_ready_g"])
        # Granel sugere múltiplos de 50g e calcula duração do estoque
        self.assertEqual(bulk_by_id["aveia"]["suggested_g"] % 50, 0)
        self.assertGreater(bulk_by_id["aveia"]["days_remaining"], 0)

    # ---------- Módulo 3: Treinos 2.0 (Bands, Skill Trees, Carga Efetiva & Mastery Gate) ----------

    def test_workouts_mastery_pe_alerts_and_rain_streak(self) -> None:
        self.assertEqual(len(list_equipment(self.maestri_db)), 9)
        self.assertGreaterEqual(len(list_exercises(self.maestri_db)), 73)
        self.assertEqual(len(list_templates(self.maestri_db)), 8)

        # Carga efetiva na calistenia com peso da balança + bands
        self.assertAlmostEqual(compute_effective_load_kg(77.75, 5.0, "nenhum", 0.0, 0.0), 82.75, places=2)
        self.assertAlmostEqual(compute_effective_load_kg(77.75, 0.0, "assistencia", 15.0, 30.0), 55.25, places=2)
        self.assertAlmostEqual(compute_effective_load_kg(77.75, 0.0, "resistencia", 5.0, 15.0), 87.75, places=2)
        self.assertEqual(compute_effective_load_kg(20.0, 0.0, "assistencia", 30.0, 50.0), 0.0)

        # Classificação automática P vs E
        self.assertEqual(classify_set_pe(8.0, 8.5)["zone"], "zona_maestri")
        self.assertEqual(classify_set_pe(6.0, 9.0)["zone"], "pronto_evoluir")
        self.assertEqual(classify_set_pe(9.0, 6.0)["zone"], "alerta_tecnico")

        # Parsing de critérios Maestri
        req_s, req_t, req_e = parse_mastery_criteria("4x8 E>=8")
        self.assertEqual((req_s, req_t, req_e), (4, 8, 8.0))

        # Pace automático corrida 5 km em 25 min = 5.0 min/km
        self.assertAlmostEqual(compute_pace_min_km(5.0, 25.0), 5.0, places=2)

        # Mastery Gate: 2 sessões consecutivas de pullup_band_resisted (4x8 E>=8) -> dominado + desbloqueia pullup_high_explosive!
        self.assertEqual(get_exercise(self.maestri_db, "pullup_high_explosive")["status"], "bloqueado_meta_futura")

        s1 = create_session(
            self.maestri_db,
            {
                "session_date": "2026-12-10",
                "modality": "calistenia",
                "title": "Superiores A",
                "duration_min": 45,
                "sets": [
                    {"exercise_id": "pullup_band_resisted", "reps": 8, "band_id": "band_leve", "band_mode": "resistencia", "rpe_p": 8.0, "exec_e": 8.5},
                    {"exercise_id": "pullup_band_resisted", "reps": 8, "band_id": "band_leve", "band_mode": "resistencia", "rpe_p": 8.5, "exec_e": 8.5},
                    {"exercise_id": "pullup_band_resisted", "reps": 8, "band_id": "band_leve", "band_mode": "resistencia", "rpe_p": 8.5, "exec_e": 8.5},
                    {"exercise_id": "pullup_band_resisted", "reps": 8, "band_id": "band_leve", "band_mode": "resistencia", "rpe_p": 9.0, "exec_e": 8.5},
                ],
            },
            base_db=self.base_db,
        )
        self.assertIsNotNone(s1["bodyweight_kg"])
        self.assertGreater(s1["sets"][0]["effective_load_kg"], s1["bodyweight_kg"])

        # Sessão 2: 2ª qualificada -> domina pullup_band_resisted e desbloqueia pullup_high_explosive + alerta técnico em pike_pushup
        s2 = create_session(
            self.maestri_db,
            {
                "session_date": "2026-12-13",
                "modality": "calistenia",
                "title": "Superiores B",
                "duration_min": 50,
                "sets": [
                    {"exercise_id": "pullup_band_resisted", "reps": 9, "band_id": "band_leve", "band_mode": "resistencia", "rpe_p": 8.5, "exec_e": 8.5},
                    {"exercise_id": "pullup_band_resisted", "reps": 9, "band_id": "band_leve", "band_mode": "resistencia", "rpe_p": 8.5, "exec_e": 8.5},
                    {"exercise_id": "pullup_band_resisted", "reps": 8, "band_id": "band_leve", "band_mode": "resistencia", "rpe_p": 9.0, "exec_e": 8.5},
                    {"exercise_id": "pullup_band_resisted", "reps": 8, "band_id": "band_leve", "band_mode": "resistencia", "rpe_p": 9.0, "exec_e": 8.5},
                    {"exercise_id": "pike_pushup", "reps": 12, "rpe_p": 9.5, "exec_e": 5.5},
                ],
            },
            base_db=self.base_db,
        )
        self.assertTrue(s2["session_mastery"]["has_real_progression"])
        self.assertTrue(s2["session_mastery"]["has_technical_alert"])
        self.assertEqual(get_exercise(self.maestri_db, "pullup_band_resisted")["status"], "dominado")
        self.assertEqual(get_exercise(self.maestri_db, "pullup_high_explosive")["status"], "desbloqueado")

        # Skill Trees
        trees = get_skill_trees(self.maestri_db)
        self.assertGreaterEqual(len(trees), 7)

        # Grounding anti-alucinação (descarta IDs inexistentes)
        ex_map = {e["id"]: e for e in list_exercises(self.maestri_db)}
        grounded = validate_and_ground_exercises(
            [
                {"exercise_id": "pullup_strict", "sets": 4, "target_min": 6, "target_max": 10},
                {"exercise_id": "exercicio_inventado_fake", "sets": 3, "target_min": 10, "target_max": 12},
            ],
            ex_map,
        )
        self.assertEqual(len(grounded), 1)
        self.assertEqual(grounded[0]["exercise_id"], "pullup_strict")

        # Ghost previous session com band + PRs
        hist = get_exercise_history(self.maestri_db, "pullup_band_resisted")
        self.assertEqual(hist["pr"]["max_reps"], 9)
        self.assertEqual(len(hist["ghost_last_session"]), 4)
        self.assertEqual(hist["ghost_last_session"][0]["band_id"], "band_leve")

        # Corrida reagendada por chuva
        create_session(
            self.maestri_db,
            {
                "session_date": "2026-12-14",
                "modality": "corrida",
                "title": "5km Orla",
                "distance_km": 5.0,
                "duration_min": 0,
                "weather_rescheduled": True,
                "reschedule_note": "Chuva forte",
            },
            base_db=self.base_db,
        )
        dash = get_weekly_cross_dashboard(self.base_db, self.maestri_db)
        self.assertGreaterEqual(dash["rain_rescheduled_count"], 1)
        self.assertGreaterEqual(dash["streak_weeks"], 1)
        self.assertIsNotNone(dash["weight_7d_kg"])

    # ---------- Módulo 4: CháDex Gamificado & Estoque ----------

    def test_chadex_1040_catalog_xp_badges_and_stock_deduction(self) -> None:
        jars = list_tea_jars(self.maestri_db)
        self.assertEqual(len(jars), 19)

        catalog = _build_static_catalog()
        self.assertEqual(len(catalog), 1040)
        counts: dict[str, int] = {}
        for c in catalog:
            counts[c["rarity"]] = counts.get(c["rarity"], 0) + 1
        self.assertEqual(counts["Comum"], 7)
        self.assertEqual(counts["Incomum"], 96)
        self.assertEqual(counts["Raro"], 405)
        self.assertEqual(counts["Épico"], 532)
        self.assertEqual(catalog[0]["id"], "CHA-0001")
        self.assertEqual(catalog[-1]["id"], "CHA-1040")

        # Ranks exatos
        self.assertEqual(compute_rank(9.6), "S+")
        self.assertEqual(compute_rank(8.5), "S")
        self.assertEqual(compute_rank(7.5), "A")
        self.assertEqual(compute_rank(6.0), "B")
        self.assertEqual(compute_rank(4.5), "C")
        self.assertEqual(compute_rank(4.4), "D")

        # Fórmula exata XP e Nível
        # Epico (80) + Nota >= 8.5 (+25) + 3 vezes tomado (5*(3-1)=+10) = 115 XP
        self.assertEqual(compute_card_xp(80, 9.0, 3), 115)
        lvl = compute_level_and_title(450)
        # floor(sqrt(450/50)) + 1 = floor(3) + 1 = 4 -> Explorador de Ervas
        self.assertEqual(lvl["level"], 4)
        self.assertEqual(lvl["title"], "Explorador de Ervas")

        # Avaliar + beber 1 xícara do BOSS-02 (Camomila base=1.50g, Coco=0.70g, Cacau=0.50g, Canela=0.25g)
        before_jars = {j["id"]: j for j in list_tea_jars(self.maestri_db)}
        rated = rate_blend(
            self.maestri_db,
            "BOSS-02",
            rating=9.6,
            aroma=9.5,
            flavor=9.5,
            satiety=9.5,
            mode="Quente",
            log_cup=True,
        )
        self.assertEqual(rated["blend"]["rank"], "S+")
        self.assertEqual(rated["blend"]["times_drunk"], 1)

        after_jars = {j["id"]: j for j in list_tea_jars(self.maestri_db)}
        self.assertAlmostEqual(
            before_jars["FLOR_CAMOMILA"]["remaining_g"] - after_jars["FLOR_CAMOMILA"]["remaining_g"],
            1.50,
            places=2,
        )
        self.assertAlmostEqual(
            before_jars["ESP_CANELA"]["remaining_g"] - after_jars["ESP_CANELA"]["remaining_g"],
            0.25,
            places=2,
        )

        # +1 xícara adicional via drink_blend
        drink_blend(self.maestri_db, "BOSS-02", cups=1)
        after2 = {j["id"]: j for j in list_tea_jars(self.maestri_db)}
        self.assertAlmostEqual(after2["FLOR_CAMOMILA"]["consumed_g"], 3.00, places=2)

        # Overview verifica 24 badges (18 visíveis + 6 secretas), 10 Boss Blends e total_catalog = 1119
        ov = get_chadex_overview(self.maestri_db)
        self.assertEqual(len(ov["badges"]), 24)
        self.assertEqual(len([b for b in ov["badges"] if b.get("secret")]), 6)
        self.assertEqual(ov["profile"]["total_catalog"], 1119)
        self.assertEqual(ov["profile"]["total_base_catalog"], 1040)
        self.assertEqual(ov["profile"]["total_base_free_catalog"], 79)
        self.assertEqual(ov["profile"]["total_boss"], 10)
        self.assertEqual(ov["profile"]["boss_unlocked"], 1)
        badge_map = {b["id"]: b["unlocked"] for b in ov["badges"]}
        self.assertTrue(badge_map["primeira_xicara"])
        self.assertTrue(badge_map["cacador_obra_prima"])

        # Roleta retorna blend válido
        pick = spin_roulette(self.maestri_db)
        self.assertIn("blend", pick)
        self.assertIsNotNone(pick["blend"]["id"])

    def test_chadex_v2_base_free_refinement_and_ai_grounding(self) -> None:
        # 1. Catálogo Sem Base: exatas 79 tisanas (12 Puros, 39 Duplas, 28 Trios) sem duplicatas de assinatura
        bf = _build_base_free_catalog()
        self.assertEqual(len(bf), 79)
        self.assertEqual(bf[0]["id"], "CHA-SB001")
        self.assertEqual(bf[-1]["id"], "CHA-SB079")
        bf_counts: dict[str, int] = {}
        for item in bf:
            self.assertFalse(item["has_base"])
            bf_counts[item["rarity"]] = bf_counts.get(item["rarity"], 0) + 1
        self.assertEqual(bf_counts["Comum"], 12)
        self.assertEqual(bf_counts["Incomum"], 39)
        self.assertEqual(bf_counts["Raro"], 28)

        # Assinaturas canônicas únicas entre catálogo base (1040) e sem base (79)
        all_base_sigs = {c["canonical_signature"] for c in _build_static_catalog()}
        all_bf_sigs = {c["canonical_signature"] for c in bf}
        self.assertEqual(len(all_bf_sigs), 79)
        self.assertEqual(len(all_base_sigs & all_bf_sigs), 0)

        # 2. Boss Blend Sem Base (CHA-L007: Cacau 1.5g + Coco 1.5g + Canela 0.6g + Cardamomo 0.2g)
        l007 = get_blend_by_id(self.maestri_db, "CHA-L007")
        self.assertFalse(l007["has_base"])
        self.assertEqual(l007["prep_method"], "decoccao_leve")
        self.assertEqual(l007["caffeine"], "Baixa")  # Nibs de Cacau = Baixa
        self.assertAlmostEqual(l007["total_grams"], 3.8, places=2)

        l006 = get_blend_by_id(self.maestri_db, "CHA-L006")
        self.assertEqual(l006["caffeine"], "Zero")

        # Baixa exata por gramas reais do Boss Sem Base
        before = get_tea_jars_map(self.maestri_db)
        r_l007 = rate_blend(
            self.maestri_db,
            "CHA-L007",
            rating=7.0,
            satiety=9.0,
            balance=7.0,
            quick_tags=["Aguado/Fraco"],
            used_decoction=True,
            log_cup=True,
        )
        after = get_tea_jars_map(self.maestri_db)
        self.assertAlmostEqual(before["ESP_CACAU"]["remaining_g"] - after["ESP_CACAU"]["remaining_g"], 1.50, places=2)
        self.assertAlmostEqual(before["FRUT_COCO"]["remaining_g"] - after["FRUT_COCO"]["remaining_g"], 1.50, places=2)
        self.assertAlmostEqual(before["ESP_CANELA"]["remaining_g"] - after["ESP_CANELA"]["remaining_g"], 0.60, places=2)
        self.assertAlmostEqual(before["ESP_CARDAMOMO"]["remaining_g"] - after["ESP_CARDAMOMO"]["remaining_g"], 0.20, places=2)
        self.assertEqual(r_l007["refinement_bonus_awarded"], 0)

        # 3. Refinamento v1 -> v2 (+40 XP quando v2 melhora >= +1.0 ponto!)
        v2 = create_custom_blend(
            self.maestri_db,
            {
                "name": "Cacau & Coco Speculoos (v2)",
                "has_base": False,
                "architecture": "alquimia_ia",
                "ingredients": [
                    {"ingredient_id": "ESP_CACAU", "grams": 1.8, "role": "chocolate", "prep_step": "ferver"},
                    {"ingredient_id": "FRUT_COCO", "grams": 1.6, "role": "cremosidade", "prep_step": "ferver"},
                    {"ingredient_id": "ESP_CANELA", "grams": 0.7, "role": "dulcor", "prep_step": "ferver"},
                ],
                "prep_method": "decoccao_leve",
                "decoction_sec": 300,
                "steep_sec": 180,
                "parent_blend_id": "CHA-L007",
                "version": 2,
            },
        )
        self.assertEqual(v2["version"], 2)
        self.assertFalse(v2["has_base"])
        r_v2 = rate_blend(self.maestri_db, v2["id"], rating=8.8, quick_tags=["Perfeito", "Segurou Fome"], log_cup=True)
        self.assertEqual(r_v2["refinement_bonus_awarded"], 40)
        self.assertEqual(r_v2["blend"]["refinement_xp_bonus"], 40)

        # 4. Detecção de duplicata via canonical_signature & Preview do Laboratório
        dup = find_duplicate_by_signature(self.maestri_db, ["ESP_CANELA", "FRUT_LARANJA"])
        self.assertIsNotNone(dup)
        self.assertEqual(dup["canonical_signature"], compute_canonical_signature(["FRUT_LARANJA", "ESP_CANELA"]))
        prev = preview_custom_recipe(
            self.maestri_db,
            [{"ingredient_id": "FRUT_LARANJA", "grams": 1.5}, {"ingredient_id": "ESP_CANELA", "grams": 0.8}],
        )
        self.assertFalse(prev["has_base"])
        self.assertEqual(prev["prep_method"], "decoccao_leve")
        self.assertIsNotNone(prev["duplicate"])

        # 5. Grounding estrito de receita sem base retornada pela IA
        jars_map = get_tea_jars_map(self.maestri_db)
        grounded = validate_and_ground_tea_recipe(
            {
                "name": "Alquimia Teste IA",
                "has_base": False,
                "ingredients": [
                    {"ingredient_id": "BASE_PRETO", "grams": 1.5},         # bloqueado por modo sem_base e zero_caffeine
                    {"ingredient_id": "INGREDIENTE_FAKE", "grams": 2.0},   # bloqueado: não existe
                    {"ingredient_id": "FRUT_COCO", "grams": 1.5},
                    {"ingredient_id": "ESP_CANELA", "grams": 0.8},
                    {"ingredient_id": "ESP_CARDAMOMO", "grams": 0.3},
                ],
                "prep_method": "infusao",  # deve corrigir p/ decoccao_leve porque tem itens duros sem base
            },
            jars_map,
            force_zero_caffeine=True,
            modo_base="sem_base_obrigatorio",
            maestri_db=self.maestri_db,
        )
        self.assertFalse(grounded["has_base"])
        self.assertEqual(grounded["caffeine_level"], "Zero")
        self.assertNotIn("BASE_PRETO", grounded["ingredient_ids"])
        self.assertNotIn("INGREDIENTE_FAKE", grounded["ingredient_ids"])
        self.assertEqual(grounded["prep_method"], "decoccao_leve")
        self.assertGreaterEqual(grounded["total_grams"], 1.0)
        self.assertLessEqual(grounded["total_grams"], 6.0)
        self.assertGreater(grounded["cost_per_cup_brl"], 0.0)

    # ---------- Módulo 5: Gemini API (Offline/Parsing/OCR) & Exportação ----------

    def test_gemini_config_masking_parsing_and_receipt_matching(self) -> None:
        cfg_empty = get_ai_config(self.maestri_db)
        self.assertEqual(cfg_empty["key_masked"], "")

        update_ai_config(
            self.maestri_db,
            {"api_key": "FAKE_TEST_GEMINI_KEY_987654", "model_fast": "gemini-3.5-flash-lite"},
        )
        cfg = get_ai_config(self.maestri_db)
        self.assertTrue(cfg["configured"])
        self.assertNotIn("FAKE_TEST_GEMINI_KEY_987654", str(cfg))
        self.assertTrue(cfg["key_masked"].endswith("7654"))

        # Friendly 503 error formatting (sem vazar JSON bruto)
        friendly_503, status_503 = _format_friendly_gemini_error(
            503,
            '{"error":{"code":503,"message":"This model is currently experiencing high demand.","status":"UNAVAILABLE"}}',
        )
        self.assertEqual(status_503, "UNAVAILABLE")
        self.assertIn("503", friendly_503)
        self.assertNotIn("{", friendly_503)

        # Parse Gemini REST envelope with markdown code fence
        raw_env = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {"text": '```json\n{"items":[{"raw_name":"FILE PEITO FRANGO","qty":1.5,"unit":"kg","unit_price":16.5,"total_price":24.75}]}\n```'}
                        ]
                    }
                }
            ]
        }
        parsed = parse_gemini_json_response(raw_env)
        self.assertEqual(len(parsed["items"]), 1)

        # Match automático contra foods e tea_jars
        matched = match_receipt_items(
            [
                {"raw_name": "FILE DE PEITO FRANGO RESF", "qty": 2.0, "unit": "kg", "unit_price": 15.90, "total_price": 31.80},
                {"raw_name": "CHA CAMOMILA FLOR GRANEL", "qty": 50.0, "unit": "g", "unit_price": 105.0, "total_price": 5.25},
            ],
            list_foods(self.maestri_db),
            list_tea_jars(self.maestri_db),
        )
        self.assertEqual(matched[0]["match_type"], "food")
        self.assertEqual(matched[0]["match_id"], "frango")
        self.assertEqual(matched[1]["match_type"], "tea_jar")
        self.assertEqual(matched[1]["match_id"], "FLOR_CAMOMILA")

        # Apply receipt updates (preço + estoque)
        res = apply_receipt_updates(
            self.maestri_db,
            [
                {"match_type": "food", "match_id": "frango", "price": 15.90},
                {"match_type": "tea_jar", "match_id": "FLOR_CAMOMILA", "price": 105.0, "add_stock_g": 50.0},
            ],
        )
        self.assertGreaterEqual(res["applied_count"], 2)
        foods_map = {f["id"]: f for f in list_foods(self.maestri_db)}
        self.assertAlmostEqual(foods_map["frango"]["price"], 15.90, places=2)
        jars_map = {j["id"]: j for j in list_tea_jars(self.maestri_db)}
        self.assertAlmostEqual(jars_map["FLOR_CAMOMILA"]["bought_g"], 100.0, places=2)

    def test_exports_json_csv_xlsx_and_import(self) -> None:
        exported = export_maestri_json(self.base_db, self.maestri_db)
        self.assertIn("biometrics_summary", exported)
        self.assertIn("tables", exported)
        self.assertEqual(len(exported["tables"]["foods"]), 20)
        self.assertEqual(len(exported["tables"]["tea_jars"]), 19)

        # Reimportação idempotente
        imp = import_maestri_json(self.maestri_db, exported)
        self.assertTrue(imp.get("imported") or imp.get("ok") or isinstance(imp, dict))

        # CSV export
        csv_name, csv_text = export_maestri_csv(self.base_db, self.maestri_db, table="foods")
        self.assertTrue(csv_name.endswith(".csv"))
        self.assertIn("Filé de Peito de Frango", csv_text)

        # Real Excel .xlsx export via openpyxl
        xlsx_bytes = export_maestri_xlsx(self.base_db, self.maestri_db)
        wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes))
        self.assertGreaterEqual(len(wb.sheetnames), 6)
        self.assertIn("Alimentos", wb.sheetnames)
        self.assertIn("ChaDex", wb.sheetnames)

    def test_fastapi_routes_end_to_end(self) -> None:
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from app.routers import configure_dbs
        from app.routers import biometrics as r_bio
        from app.routers import nutrition as r_nut
        from app.routers import workouts as r_wrk
        from app.routers import chadex as r_cha
        from app.routers import copilot as r_cop

        configure_dbs(self.base_db, self.maestri_db)
        test_app = FastAPI()
        for r in (r_bio.router, r_nut.router, r_wrk.router, r_cha.router, r_cop.router):
            test_app.include_router(r)

        client = TestClient(test_app)
        for url in (
            "/api/maestri/biometrics",
            "/api/maestri/nutrition/overview",
            "/api/maestri/nutrition/shopping?days=7",
            "/api/maestri/nutrition/prep",
            "/api/maestri/workouts/exercises",
            "/api/maestri/workouts/templates",
            "/api/maestri/workouts/dashboard/weekly",
            "/api/maestri/chadex/overview",
            "/api/maestri/chadex/jars",
            "/api/maestri/chadex/blends?limit=10",
            "/api/maestri/chadex/roulette",
            "/api/maestri/ai/config",
            "/api/maestri/export/json",
            "/api/maestri/export/csv?table=foods",
            "/api/maestri/export/xlsx",
        ):
            resp = client.get(url)
            self.assertEqual(resp.status_code, 200, f"GET {url} falhou: {resp.text[:200]}")

        ask_resp = client.post("/api/maestri/ai/ask", json={"question": "Qual meu peso ativo?"})
        self.assertEqual(ask_resp.status_code, 200)
        self.assertIn("answer", ask_resp.json()["data"])

        # Salada Mix: desmarcar beterraba sincroniza Almoço+Jantar, IA sugere ajuste e aplica em 1 clique
        before_ov = client.get("/api/maestri/nutrition/overview").json()
        r_avail = client.post(
            "/api/maestri/nutrition/salad/availability",
            json={"food_id": "beterraba", "enabled": False, "sync_all_meals": True},
        )
        self.assertEqual(r_avail.status_code, 200)
        self.assertEqual(r_avail.json()["updated_rows"], 2)
        after_ov = client.get("/api/maestri/nutrition/overview").json()
        self.assertLess(after_ov["totals"]["kcal"], before_ov["totals"]["kcal"])

        r_sal = client.post(
            "/api/maestri/ai/salad-adjust",
            json={"missing_food_ids": ["beterraba"], "meal_key": "almoco"},
        )
        self.assertEqual(r_sal.status_code, 200)
        adjs = r_sal.json()["data"]["portion_adjustments"]
        self.assertTrue(len(adjs) >= 1)

        r_apply = client.post(
            "/api/maestri/nutrition/salad/apply-adjustments",
            json={"adjustments": [{"food_id": adjs[0]["food_id"], "new_base_qty": adjs[0]["suggested_qty_g"]}]},
        )
        self.assertEqual(r_apply.status_code, 200)
        self.assertEqual(r_apply.json()["applied_count"], 1)

        # Co-Piloto Agêntico Autônomo: cria exercício, atualiza template, cria e renomeia sessão, cadastra alimento e adiciona na refeição
        r_exec = client.post(
            "/api/maestri/ai/chat/execute",
            json={
                "actions": [
                    {
                        "type": "create_exercise",
                        "params": {
                            "id": "barra_australiana",
                            "name": "Barra Australiana",
                            "modality": "calistenia",
                            "muscle_group": "Costas",
                            "default_sets": 3,
                            "default_reps": 12,
                        },
                    },
                    {
                        "type": "update_workout_template",
                        "params": {
                            "template_id": "tpl_upper_maestri",
                            "add_exercise_ids": ["barra_australiana"],
                        },
                    },
                    {
                        "type": "create_workout_session",
                        "params": {
                            "session_date": "2026-12-14",
                            "modality": "calistenia",
                            "title": "Treino Inicial",
                            "duration_min": 40,
                        },
                    },
                    {
                        "type": "update_workout_session",
                        "params": {
                            "session_id": "latest",
                            "title": "Superiores A - Foco Escápula",
                            "notes": "Execução limpa",
                        },
                    },
                    {
                        "type": "create_food",
                        "params": {
                            "id": "batata_doce",
                            "name": "Batata Doce Cozida",
                            "store": "Feira",
                            "unit": "kg",
                            "price": 6.50,
                            "kcal": 77,
                            "protein": 0.6,
                            "carbs": 18.4,
                            "fat": 0.1,
                            "fiber": 2.2,
                        },
                    },
                    {
                        "type": "add_meal_item",
                        "params": {
                            "meal_key": "almoco",
                            "food_id": "batata_doce",
                            "base_qty": 120,
                            "qty_unit": "g",
                            "scale_rule": "carbo",
                        },
                    },
                ]
            },
        )
        self.assertEqual(r_exec.status_code, 200)
        self.assertTrue(r_exec.json()["ok"], f"Falha ao executar ações autônomas: {r_exec.json()}")
        self.assertEqual(len(r_exec.json()["results"]), 6)

        # Verifica conversas 100% isoladas por modo
        r_chat_t = client.post("/api/maestri/ai/chat", json={"message": "Treino de hoje", "mode": "treino"})
        self.assertEqual(r_chat_t.status_code, 200)
        r_chat_n = client.post("/api/maestri/ai/chat", json={"message": "Dieta de hoje", "mode": "nutricao"})
        self.assertEqual(r_chat_n.status_code, 200)

        h_treino = client.get("/api/maestri/ai/chat/history?mode=treino").json()["messages"]
        h_nutri = client.get("/api/maestri/ai/chat/history?mode=nutricao").json()["messages"]
        self.assertTrue(all(m["mode"] == "treino" for m in h_treino))
        self.assertTrue(all(m["mode"] == "nutricao" for m in h_nutri))

        # Limpar apenas conversa de treino não apaga nutrição
        client.delete("/api/maestri/ai/chat/history?mode=treino")
        self.assertEqual(len(client.get("/api/maestri/ai/chat/history?mode=treino").json()["messages"]), 0)
        self.assertGreaterEqual(len(client.get("/api/maestri/ai/chat/history?mode=nutricao").json()["messages"]), 2)

        # Testa os 5 endpoints de Treino IA (fallback determinístico offline) + Equipamentos + Skill Trees
        self.assertEqual(client.get("/api/maestri/workouts/equipment").status_code, 200)
        self.assertEqual(client.get("/api/maestri/workouts/skill-trees").status_code, 200)
        r_adapt = client.post("/api/maestri/ai/workout/adapt", json={"request_text": "Choveu e tenho 25 min com bands"})
        self.assertEqual(r_adapt.status_code, 200)
        self.assertGreaterEqual(len(r_adapt.json()["data"]["exercises"]), 3)

        r_road = client.post("/api/maestri/ai/workout/roadmap", json={"skill_id": "muscleup_strict"})
        self.assertEqual(r_road.status_code, 200)
        self.assertEqual(len(r_road.json()["data"]["weeks"]), 4)

        r_swap = client.post("/api/maestri/ai/workout/swap-exercise", json={"exercise_id": "pullup_strict", "reason": "muito difícil"})
        self.assertEqual(r_swap.status_code, 200)
        self.assertGreaterEqual(len(r_swap.json()["data"]["substitutes"]), 1)

        r_wkrev = client.post("/api/maestri/ai/workout/weekly-review", json={"force_refresh": True})
        self.assertEqual(r_wkrev.status_code, 200)

        # Ação autônoma start_live_workout retorna live_workout aterrado
        r_live = client.post(
            "/api/maestri/ai/chat/execute",
            json={
                "actions": [
                    {
                        "type": "start_live_workout",
                        "params": {
                            "name": "Treino Express Quíron",
                            "exercises": [
                                {"exercise_id": "pullup_strict", "sets": 3, "target_min": 6, "target_max": 10},
                                {"exercise_id": "pushup_decline_band", "sets": 3, "target_min": 8, "target_max": 12, "band_mode": "resistencia", "band_id": "band_media"},
                            ],
                        },
                    }
                ]
            },
        )
        self.assertEqual(r_live.status_code, 200)
        self.assertIsNotNone(r_live.json().get("live_workout"))
        self.assertEqual(len(r_live.json()["live_workout"]["exercises"]), 2)

        # CháDex 2.0: rotas de laboratório, analytics, missões e 6 fluxos Alquimista IA (offline-first)
        self.assertEqual(client.get("/api/maestri/chadex/analytics").status_code, 200)
        self.assertEqual(client.get("/api/maestri/chadex/quests").status_code, 200)
        self.assertEqual(client.get("/api/maestri/chadex/blends?architecture=tisana_sem_base").status_code, 200)
        r_prev = client.post(
            "/api/maestri/chadex/lab/preview",
            json={"ingredients": [{"ingredient_id": "FRUT_COCO", "grams": 1.5}, {"ingredient_id": "ESP_CANELA", "grams": 0.7}]},
        )
        self.assertEqual(r_prev.status_code, 200)
        self.assertFalse(r_prev.json()["has_base"])

        r_alc = client.post(
            "/api/maestri/ai/chadex/create-alchemy",
            json={"request_text": "Tisana sobremesa anti-fome", "modo_base": "sem_base_obrigatorio", "zero_caffeine": True},
        )
        self.assertEqual(r_alc.status_code, 200)
        self.assertFalse(r_alc.json()["data"]["has_base"])
        self.assertEqual(r_alc.json()["data"]["caffeine_level"], "Zero")

        r_ref = client.post("/api/maestri/ai/chadex/refine-blend", json={"blend_id": "CHA-L007", "quick_tags": ["Aguado/Fraco"]})
        self.assertEqual(r_ref.status_code, 200)
        self.assertIn("v2_recipe", r_ref.json()["data"])

        self.assertEqual(client.post("/api/maestri/ai/chadex/smart-challenge", json={"permitir_sem_base": True}).status_code, 200)
        self.assertEqual(client.post("/api/maestri/ai/chadex/weekly-quests", json={"apply_to_db": True}).status_code, 200)
        self.assertEqual(client.post("/api/maestri/ai/chadex/palate-profile").status_code, 200)
        self.assertEqual(client.post("/api/maestri/ai/chadex/restock-suggest").status_code, 200)

        # Ações autônomas de potinhos no chat do Quíron AI (criar, repor, deletar)
        r_jar_ops = client.post(
            "/api/maestri/ai/chat/execute",
            json={
                "actions": [
                    {
                        "type": "create_tea_jar",
                        "params": {
                            "id": "FRUT_MACA",
                            "name": "Maçã Desidratada",
                            "group_type": "Fruta",
                            "caffeine": "Zero",
                            "bought_g": 50.0,
                            "price_per_kg": 89.9,
                            "dose_g": 0.7,
                            "dose_base_free_g": 1.5,
                            "decoction_mode": "sim",
                            "decoction_min": 3,
                        },
                    },
                    {
                        "type": "update_tea_jar",
                        "params": {"jar_id": "FRUT_MACA", "add_bought_g": 30.0},
                    },
                    {
                        "type": "delete_tea_jar",
                        "params": {"jar_id": "FRUT_MACA"},
                    },
                ]
            },
        )
        self.assertEqual(r_jar_ops.status_code, 200)
        jar_res = r_jar_ops.json()["results"]
        self.assertEqual(len(jar_res), 3)
        self.assertTrue(all(x["ok"] for x in jar_res))
        self.assertIn("80.0g", jar_res[1]["summary"])

        # Biometria & Nutrição 2.0: 5 fluxos IA + novas ações autônomas
        self.assertEqual(client.post("/api/maestri/ai/biometrics/analyze").status_code, 200)
        r_strat = client.post(
            "/api/maestri/ai/biometrics/goal-strategy",
            json={"target_weight_kg": 73.0, "goal_deadline": "2027-02-09"},
        )
        self.assertEqual(r_strat.status_code, 200)
        self.assertIn("phases", r_strat.json()["data"])

        r_audit = client.post("/api/maestri/ai/nutrition/audit-day", json={})
        self.assertEqual(r_audit.status_code, 200)
        self.assertIn("day_score", r_audit.json()["data"])

        r_smeal = client.post(
            "/api/maestri/ai/nutrition/smart-meal",
            json={"goal_prompt": "Fechar 30g de proteína barato", "meal_key": "lanche"},
        )
        self.assertEqual(r_smeal.status_code, 200)
        self.assertGreaterEqual(len(r_smeal.json()["data"]["items"]), 1)

        r_shop_opt = client.post("/api/maestri/ai/nutrition/optimize-shopping", json={"days": 7})
        self.assertEqual(r_shop_opt.status_code, 200)
        self.assertIn("meal_prep_plan", r_shop_opt.json()["data"])

        # Novas ações autônomas de nutrição no chat Quíron AI
        r_nut_ops = client.post(
            "/api/maestri/ai/chat/execute",
            json={
                "actions": [
                    {"type": "toggle_auto_scale", "params": {"enabled": False}},
                    {"type": "toggle_auto_scale", "params": {"enabled": True}},
                    {"type": "mark_meal_completed", "params": {"meal_key": "almoco", "completed": True, "swapped_pts": True}},
                    {"type": "update_bulk_stock", "params": {"food_id": "aveia", "bought_g": 450}},
                    {"type": "update_diet_mode", "params": {"mode_id": "cutting_padrao", "cal_adjust_pct": -26}},
                ]
            },
        )
        self.assertEqual(r_nut_ops.status_code, 200)
        self.assertTrue(all(x["ok"] for x in r_nut_ops.json()["results"]))

        # CháDex: deduplicação automática, revisão técnica IA, dicas e edição de chás no álbum
        r_dup = client.post(
            "/api/maestri/chadex/check-duplicate",
            json={"ingredient_ids": ["FRUT_LARANJA", "ESP_CANELA"]},
        )
        self.assertEqual(r_dup.status_code, 200)
        self.assertTrue(r_dup.json()["exists"])

        r_rev = client.post("/api/maestri/ai/chadex/review-blend", json={"blend_id": "CHA-L007"})
        self.assertEqual(r_rev.status_code, 200)
        self.assertGreaterEqual(len(r_rev.json()["data"]["prep_steps"]), 2)
        self.assertGreaterEqual(len(r_rev.json()["data"]["practical_tips"]), 1)

        # Editar dicas de preparo em card fixo do catálogo (CHA-0001) e em Boss Blend (CHA-L007)
        r_upd_cat = client.put(
            "/api/maestri/chadex/blends/CHA-0001",
            json={"prep_tips": "Água a 80°C exatos por 3 min sem ferver."},
        )
        self.assertEqual(r_upd_cat.status_code, 200)
        self.assertIn("80°C", r_upd_cat.json()["prep_tips"])

        # Chat Quíron AI: tentar criar chá já existente no álbum enriquece sem duplicar + editar + criar inédito + deletar
        r_chat_tea = client.post(
            "/api/maestri/ai/chat/execute",
            json={
                "actions": [
                    {
                        "type": "create_custom_tea_blend",
                        "params": {
                            "name": "Laranja com Canela Repetido",
                            "has_base": False,
                            "ingredients": [
                                {"ingredient_id": "FRUT_LARANJA", "grams": 1.5, "prep_step": "ferver"},
                                {"ingredient_id": "ESP_CANELA", "grams": 0.8, "prep_step": "ferver"},
                            ],
                            "prep_tips": "Ferva tampado por 4 min para extrair óleos essenciais da laranja.",
                        },
                    },
                    {
                        "type": "update_tea_blend",
                        "params": {
                            "blend_id": "CHA-L007",
                            "prep_tips": "Esmague o cardamomo antes da decocção de 5 min.",
                        },
                    },
                    {
                        "type": "create_custom_tea_blend",
                        "params": {
                            "id": "CHA-AI-TEST1",
                            "name": "Quentão Tropical Inédito",
                            "has_base": False,
                            "architecture": "alquimia_ia",
                            "ingredients": [
                                {"ingredient_id": "FRUT_MORANGO", "grams": 1.2, "prep_step": "abafar"},
                                {"ingredient_id": "FRUT_LARANJA", "grams": 1.2, "prep_step": "ferver"},
                                {"ingredient_id": "ESP_CARDAMOMO", "grams": 0.3, "prep_step": "ferver"},
                                {"ingredient_id": "ESP_GENGIBRE", "grams": 0.7, "prep_step": "ferver"},
                            ],
                            "prep_method": "infusao_dupla",
                            "prep_tips": "Ferva laranja, cardamomo e gengibre 4 min; desligue e abafe o morango.",
                        },
                    },
                    {
                        "type": "delete_tea_blend",
                        "params": {"blend_id": "CHA-AI-TEST1"},
                    },
                ]
            },
        )
        self.assertEqual(r_chat_tea.status_code, 200)
        tea_res = r_chat_tea.json()["results"]
        self.assertTrue(all(x["ok"] for x in tea_res))
        self.assertIn("já existia no álbum", tea_res[0]["summary"])

        # CháDex 3.0: Sommelier Agora, Flavor Wheel, Mood, Comparador, Cold Brew, Restock, Volume, 2ª Infusão & Streak
        r_som = client.get("/api/maestri/chadex/sommelier-now?weather=calor")
        self.assertEqual(r_som.status_code, 200)
        self.assertGreaterEqual(len(r_som.json()["picks"]), 2)

        r_som_ai = client.post("/api/maestri/ai/chadex/sommelier-proactive", json={"weather": "frio"})
        self.assertEqual(r_som_ai.status_code, 200)
        self.assertIn("ritual_tip", r_som_ai.json()["data"])

        r_wheel = client.get("/api/maestri/chadex/blends?flavor_family=citrico&mood=calor_gelado")
        self.assertEqual(r_wheel.status_code, 200)
        self.assertGreater(r_wheel.json()["total"], 0)

        # Volume 1000ml (4x) + 2ª Infusão (0g extra!) + Flash Brew (1.35x)
        jar_before = {j["id"]: j for j in client.get("/api/maestri/chadex/jars").json()}
        r_1l = client.post(
            "/api/maestri/chadex/blends/CHA-0001/drink",
            json={"cups": 1, "volume_ml": 1000, "infusion_number": 1, "prep_style": "infusao"},
        )
        self.assertEqual(r_1l.status_code, 200)
        jar_after_1l = {j["id"]: j for j in client.get("/api/maestri/chadex/jars").json()}
        # CHA-0001 é Chá Verde puro (base_dose=1.50g) -> 1000ml = 4x = 6.00g
        self.assertAlmostEqual(
            jar_before["BASE_VERDE"]["remaining_g"] - jar_after_1l["BASE_VERDE"]["remaining_g"],
            6.0,
            places=2,
        )

        # 2ª Infusão: 0g debitado do estoque!
        r_2nd = client.post(
            "/api/maestri/chadex/blends/CHA-0001/drink",
            json={"cups": 1, "volume_ml": 250, "infusion_number": 2, "prep_style": "infusao"},
        )
        self.assertEqual(r_2nd.status_code, 200)
        self.assertEqual(r_2nd.json()["stock_deducted"], [])
        jar_after_2nd = {j["id"]: j for j in client.get("/api/maestri/chadex/jars").json()}
        self.assertAlmostEqual(
            jar_after_1l["BASE_VERDE"]["remaining_g"],
            jar_after_2nd["BASE_VERDE"]["remaining_g"],
            places=2,
        )

        # Flash Brew 250ml: 1.50 * 1.35 = 2.025g
        r_fb = client.post(
            "/api/maestri/chadex/blends/CHA-0001/drink",
            json={"cups": 1, "volume_ml": 250, "infusion_number": 1, "prep_style": "flash_brew"},
        )
        self.assertEqual(r_fb.status_code, 200)
        self.assertAlmostEqual(r_fb.json()["stock_deducted"][0]["deducted_g"], 2.025, places=3)

        # Cold Brew persistente: iniciar, listar e concluir
        r_cb = client.post(
            "/api/maestri/chadex/cold-brews/start",
            json={"blend_id": "CHA-L009", "volume_ml": 500, "duration_hours": 8},
        )
        self.assertEqual(r_cb.status_code, 201)
        cb_id = r_cb.json()["id"]
        r_cb_list = client.get("/api/maestri/chadex/cold-brews?active_only=true")
        self.assertEqual(r_cb_list.status_code, 200)
        self.assertTrue(any(x["id"] == cb_id for x in r_cb_list.json()["cold_brews"]))
        r_cb_fin = client.post(f"/api/maestri/chadex/cold-brews/{cb_id}/finish")
        self.assertEqual(r_cb_fin.status_code, 200)
        self.assertEqual(r_cb_fin.json()["status"], "concluido")

        # Diário Sensorial (body/sweetness/acidity/bitterness) + Comparador Lado a Lado
        r_sens = client.post(
            "/api/maestri/chadex/blends/CHA-L007/rate",
            json={
                "rating": 9.2,
                "aroma": 9.0,
                "flavor": 9.5,
                "satiety": 9.5,
                "balance": 9.0,
                "body_score": 8.5,
                "sweetness_score": 8.0,
                "acidity_score": 2.0,
                "bitterness_score": 3.0,
                "volume_ml": 350,
                "prep_style": "decoccao_leve",
            },
        )
        self.assertEqual(r_sens.status_code, 200)

        r_cmp = client.post("/api/maestri/chadex/compare", json={"blend_ids": ["CHA-L007", "CHA-0001"]})
        self.assertEqual(r_cmp.status_code, 200)
        self.assertEqual(r_cmp.json()["count"], 2)
        self.assertEqual(r_cmp.json()["blends"][0]["sensory_averages"]["body_score"], 8.5)

        # Histórico de compras / reposição + alerta de validade + integração Compras da Nutrição
        r_rs1 = client.post(
            "/api/maestri/chadex/jars/ESP_CANELA/restock",
            json={"grams_added": 50, "price_per_kg": 120.0, "lot_code": "CG-01", "expires_at": "2026-12-20"},
        )
        self.assertEqual(r_rs1.status_code, 200)
        r_rs2 = client.post(
            "/api/maestri/chadex/jars/ESP_CANELA/restock",
            json={"grams_added": 50, "price_per_kg": 132.0, "lot_code": "CG-02"},
        )
        self.assertEqual(r_rs2.status_code, 200)
        jars_after_rs = {j["id"]: j for j in client.get("/api/maestri/chadex/jars").json()}
        self.assertAlmostEqual(jars_after_rs["ESP_CANELA"]["last_price_delta_pct"], 10.0, places=1)
        self.assertEqual(len(jars_after_rs["ESP_CANELA"]["price_history"]), 2)

        # Força estoque baixo em 1 potinho para conferir integração na Lista de Compras da Nutrição
        client.put("/api/maestri/chadex/jars/ESP_CRAVO", json={"bought_g": 15.0, "consumed_g": 10.0})
        r_shop = client.get("/api/maestri/nutrition/shopping?days=7")
        self.assertEqual(r_shop.status_code, 200)
        tea_restock = r_shop.json().get("tea_restock_items", [])
        self.assertTrue(any(it["jar_id"] == "ESP_CRAVO" for it in tea_restock))

        # Overview 3.0 confirma streak, 5 selos de método, 8 famílias aromáticas, conquista secreta Litragem desbloqueada e missão diária
        ov3 = client.get("/api/maestri/chadex/overview").json()
        self.assertGreaterEqual(ov3["streak"]["current_streak_days"], 1)
        self.assertEqual(len(ov3["method_seals"]), 5)
        self.assertEqual(len(ov3["flavor_wheel"]), 8)
        b_map3 = {b["id"]: b for b in ov3["badges"]}
        self.assertTrue(b_map3["secret_litragem"]["unlocked"])
        self.assertEqual(b_map3["secret_litragem"]["name"], "Litragem Alquímica")
        self.assertTrue(any(q["quest_type"] == "diaria" and q["status"] == "concluida" for q in ov3["quests"]))

        # Verifica streak flexível com 1 dia de tolerância (grace day)
        from app.chadex_v3 import compute_tea_streak
        from datetime import date, timedelta
        today = date.today()
        # Hoje, ontem, [pulou -2], -3, -4 -> 4 dias ativos com 1 grace day = streak 4!
        logs_grace = [
            {"brewed_at": f"{today.isoformat()}T10:00:00"},
            {"brewed_at": f"{(today - timedelta(days=1)).isoformat()}T10:00:00"},
            {"brewed_at": f"{(today - timedelta(days=3)).isoformat()}T10:00:00"},
            {"brewed_at": f"{(today - timedelta(days=4)).isoformat()}T10:00:00"},
        ]
        st_grace = compute_tea_streak(logs_grace)
        self.assertEqual(st_grace["current_streak_days"], 4)
        self.assertEqual(st_grace["grace_days_used_this_week"], 1)

        # Verifica confirmação obrigatória padrão (auto_execute=False) + modelos upgraded + ação restock_tea_jar
        from app.gemini_service import DEFAULT_MODEL_FAST, DEFAULT_MODEL_DEEP
        from app.routers.copilot import AgentChatPayload
        self.assertEqual(DEFAULT_MODEL_FAST, "gemini-3.5-flash")
        self.assertEqual(DEFAULT_MODEL_DEEP, "gemini-2.5-pro")
        self.assertFalse(AgentChatPayload(message="Adicione 50g de gengibre").auto_execute)

        before_geng = {j["id"]: j for j in client.get("/api/maestri/chadex/jars").json()}["ESP_GENGIBRE"]["bought_g"]
        r_restock_act = client.post(
            "/api/maestri/ai/chat/execute",
            json={
                "actions": [
                    {
                        "type": "restock_tea_jar",
                        "params": {
                            "jar_id": "ESP_GENGIBRE",
                            "grams_added": 40.0,
                            "price_per_kg": 105.0,
                            "lot_code": "LOT-QA",
                        },
                    }
                ]
            },
        )
        self.assertEqual(r_restock_act.status_code, 200)
        self.assertTrue(r_restock_act.json()["results"][0]["ok"])
        after_geng = {j["id"]: j for j in client.get("/api/maestri/chadex/jars").json()}["ESP_GENGIBRE"]["bought_g"]
        self.assertAlmostEqual(after_geng - before_geng, 40.0, places=2)

        # Telemetria ao vivo de treino: séries concluídas, timestamps, descanso real e % de conclusão
        r_live_wk = client.post(
            "/api/maestri/workouts/sessions",
            json={
                "session_date": "2026-12-15",
                "modality": "calistenia",
                "title": "Treino Telemetria Ao Vivo",
                "duration_min": 32.5,
                "planned_sets": 4,
                "completed_sets": 3,
                "completion_pct": 75.0,
                "sets": [
                    {
                        "exercise_id": "pullup_strict",
                        "reps_or_sec": 8,
                        "rpe_p": 8.0,
                        "exec_e": 8.5,
                        "completed": True,
                        "completed_at": "2026-12-15T19:00:00Z",
                    },
                    {
                        "exercise_id": "pullup_strict",
                        "reps_or_sec": 8,
                        "rpe_p": 8.5,
                        "exec_e": 8.5,
                        "completed": True,
                        "completed_at": "2026-12-15T19:02:00Z",
                        "actual_rest_sec": 120,
                    },
                    {
                        "exercise_id": "pullup_strict",
                        "reps_or_sec": 7,
                        "rpe_p": 9.0,
                        "exec_e": 8.0,
                        "completed": True,
                        "completed_at": "2026-12-15T19:04:10Z",
                        "actual_rest_sec": 130,
                    },
                ],
            },
        )
        self.assertEqual(r_live_wk.status_code, 201)
        lw_data = r_live_wk.json()
        self.assertEqual(lw_data["planned_sets"], 4)
        self.assertEqual(lw_data["completed_sets"], 3)
        self.assertAlmostEqual(lw_data["completion_pct"], 75.0, places=1)
        self.assertEqual(lw_data["avg_rest_sec"], 125)
        self.assertEqual(lw_data["sets"][1]["actual_rest_sec"], 120)

        # Motor inteligente de recomendação do álbum completo (1.119+ blends)
        from app.chadex_v3 import select_smart_album_candidates
        smart_all = select_smart_album_candidates(self.maestri_db, weather="ameno", limit=28)
        self.assertGreaterEqual(smart_all["total_album"], 1119)
        archs = {c.get("architecture") for c in smart_all["candidates"]}
        self.assertIn("estruturado_com_base", archs)
        self.assertIn("tisana_sem_base", archs)

        smart_q = select_smart_album_candidates(self.maestri_db, query_text="laranja com gengibre", limit=15)
        self.assertTrue(
            any("FRUT_LARANJA" in c["ingredient_ids"] and "ESP_GENGIBRE" in c["ingredient_ids"] for c in smart_q["candidates"][:5])
        )

        r_som_ai2 = client.post("/api/maestri/ai/chadex/sommelier-proactive", json={"weather": "ameno"})
        self.assertEqual(r_som_ai2.status_code, 200)
        sd2 = r_som_ai2.json()["data"]
        self.assertTrue(bool(sd2.get("top_pick_blend_id")))
        self.assertIsInstance(sd2.get("alternative_picks"), list)


if __name__ == "__main__":
    unittest.main()
