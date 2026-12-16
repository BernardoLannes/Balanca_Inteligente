from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from typing import Any

from app.chadex_seeds import (
    BOSS_BASE_UPGRADE_META,
    SEED_BOSS_BLENDS_BASE_FREE,
    TEA_JAR_V2_META,
)
from app.workout_seeds import (
    SEED_EQUIPMENT,
    SEED_EXERCISES_V2,
    SEED_WORKOUT_TEMPLATES_V2,
)


ACTIVITY_FACTORS: dict[str, dict[str, Any]] = {
    "sedentario": {"label": "Sedentário", "factor": 1.20},
    "leve": {"label": "Leve (1-3x/sem)", "factor": 1.375},
    "moderado": {"label": "Moderado (3-5x/sem)", "factor": 1.50},
    "ativo": {"label": "Ativo (5-6x/sem)", "factor": 1.65},
    "muito_ativo": {"label": "Muito Ativo", "factor": 1.80},
}

SEED_DIET_MODES: list[dict[str, Any]] = [
    {
        "id": "cutting_agressivo",
        "name": "Cutting Agressivo",
        "cal_adjust_pct": -30.0,
        "protein_g_per_kg": 2.20,
        "fat_g_per_kg": 0.70,
        "is_active": 0,
        "sort_order": 1,
    },
    {
        "id": "cutting_padrao",
        "name": "Cutting Padrão",
        "cal_adjust_pct": -27.0,
        "protein_g_per_kg": 2.00,
        "fat_g_per_kg": 0.75,
        "is_active": 1,
        "sort_order": 2,
    },
    {
        "id": "cutting_leve",
        "name": "Cutting Leve / Recomp",
        "cal_adjust_pct": -15.0,
        "protein_g_per_kg": 2.00,
        "fat_g_per_kg": 0.80,
        "is_active": 0,
        "sort_order": 3,
    },
    {
        "id": "manutencao",
        "name": "Manutenção",
        "cal_adjust_pct": 0.0,
        "protein_g_per_kg": 1.80,
        "fat_g_per_kg": 0.90,
        "is_active": 0,
        "sort_order": 4,
    },
    {
        "id": "lean_bulking",
        "name": "Lean Bulking",
        "cal_adjust_pct": 10.0,
        "protein_g_per_kg": 1.80,
        "fat_g_per_kg": 0.90,
        "is_active": 0,
        "sort_order": 5,
    },
    {
        "id": "bulking_classico",
        "name": "Bulking Clássico",
        "cal_adjust_pct": 18.0,
        "protein_g_per_kg": 1.80,
        "fat_g_per_kg": 1.00,
        "is_active": 0,
        "sort_order": 6,
    },
]

# Nutrientes por 100 g de alimento PRONTO (base TACO/TBCA). Preços 12/12/2026.
SEED_FOODS: list[dict[str, Any]] = [
    {"id": "frango", "name": "Filé de Peito de Frango", "store": "Mercado", "unit": "kg", "price": 14.88, "yield_factor": 0.70, "unit_weight_g": 1000.0, "kcal": 159.0, "protein": 32.0, "carbs": 0.0, "fat": 2.5, "fiber": 0.0, "omega3": 0.03, "calcium": 7.0, "iron": 0.4, "magnesium": 28.0, "potassium": 300.0, "zinc": 0.9, "sodium": 50.0, "vit_c": 0.0, "vit_d": 0.1, "vit_b12": 0.3, "vit_a": 6.0, "folate": 4.0, "vit_e": 0.3},
    {"id": "ovo", "name": "Ovo Branco Inteiro", "store": "Mercado", "unit": "un", "price": 0.5293, "yield_factor": 1.00, "unit_weight_g": 50.0, "kcal": 146.0, "protein": 13.3, "carbs": 0.6, "fat": 9.5, "fiber": 0.0, "omega3": 0.07, "calcium": 49.0, "iron": 1.5, "magnesium": 13.0, "potassium": 150.0, "zinc": 1.1, "sodium": 146.0, "vit_c": 0.0, "vit_d": 2.0, "vit_b12": 1.1, "vit_a": 140.0, "folate": 44.0, "vit_e": 1.0},
    {"id": "leite_po", "name": "Leite em Pó Integral Glória", "store": "Mercado", "unit": "kg", "price": 36.03, "yield_factor": 1.00, "unit_weight_g": 1000.0, "kcal": 497.0, "protein": 25.4, "carbs": 39.2, "fat": 26.9, "fiber": 0.0, "omega3": 0.20, "calcium": 890.0, "iron": 0.5, "magnesium": 85.0, "potassium": 1330.0, "zinc": 3.3, "sodium": 370.0, "vit_c": 8.6, "vit_d": 0.5, "vit_b12": 3.2, "vit_a": 260.0, "folate": 37.0, "vit_e": 0.6},
    {"id": "feijao", "name": "Feijão Carioca (cozido)", "store": "Mercado", "unit": "kg", "price": 8.99, "yield_factor": 2.60, "unit_weight_g": 1000.0, "kcal": 76.0, "protein": 4.8, "carbs": 13.6, "fat": 0.5, "fiber": 8.5, "omega3": 0.06, "calcium": 27.0, "iron": 1.3, "magnesium": 42.0, "potassium": 255.0, "zinc": 0.7, "sodium": 2.0, "vit_c": 0.0, "vit_d": 0.0, "vit_b12": 0.0, "vit_a": 0.0, "folate": 80.0, "vit_e": 0.2},
    {"id": "arroz", "name": "Arroz Branco (cozido)", "store": "Mercado", "unit": "kg", "price": 5.60, "yield_factor": 2.50, "unit_weight_g": 1000.0, "kcal": 128.0, "protein": 2.5, "carbs": 28.1, "fat": 0.2, "fiber": 1.6, "omega3": 0.01, "calcium": 4.0, "iron": 0.1, "magnesium": 2.0, "potassium": 15.0, "zinc": 0.5, "sodium": 1.0, "vit_c": 0.0, "vit_d": 0.0, "vit_b12": 0.0, "vit_a": 0.0, "folate": 3.0, "vit_e": 0.04},
    {"id": "flocao", "name": "Flocão de Milho (cuscuz seco)", "store": "Mercado", "unit": "kg", "price": 4.38, "yield_factor": 1.00, "unit_weight_g": 1000.0, "kcal": 360.0, "protein": 7.2, "carbs": 79.0, "fat": 1.4, "fiber": 4.0, "omega3": 0.02, "calcium": 5.0, "iron": 1.1, "magnesium": 35.0, "potassium": 140.0, "zinc": 0.5, "sodium": 2.0, "vit_c": 0.0, "vit_d": 0.0, "vit_b12": 0.0, "vit_a": 11.0, "folate": 25.0, "vit_e": 0.3},
    {"id": "repolho", "name": "Repolho Verde (cru)", "store": "Mercado", "unit": "kg", "price": 5.99, "yield_factor": 0.90, "unit_weight_g": 1000.0, "kcal": 17.0, "protein": 0.9, "carbs": 3.9, "fat": 0.1, "fiber": 1.9, "omega3": 0.02, "calcium": 35.0, "iron": 0.2, "magnesium": 9.0, "potassium": 150.0, "zinc": 0.2, "sodium": 4.0, "vit_c": 18.7, "vit_d": 0.0, "vit_b12": 0.0, "vit_a": 5.0, "folate": 43.0, "vit_e": 0.15},
    {"id": "cenoura", "name": "Cenoura (crua)", "store": "Mercado", "unit": "kg", "price": 7.99, "yield_factor": 0.90, "unit_weight_g": 1000.0, "kcal": 34.0, "protein": 1.3, "carbs": 7.7, "fat": 0.2, "fiber": 3.2, "omega3": 0.00, "calcium": 23.0, "iron": 0.2, "magnesium": 11.0, "potassium": 315.0, "zinc": 0.2, "sodium": 3.0, "vit_c": 5.1, "vit_d": 0.0, "vit_b12": 0.0, "vit_a": 835.0, "folate": 19.0, "vit_e": 0.66},
    {"id": "chuchu", "name": "Chuchu (cru)", "store": "Mercado", "unit": "kg", "price": 4.49, "yield_factor": 0.85, "unit_weight_g": 1000.0, "kcal": 17.0, "protein": 0.7, "carbs": 4.1, "fat": 0.1, "fiber": 1.3, "omega3": 0.00, "calcium": 12.0, "iron": 0.2, "magnesium": 7.0, "potassium": 125.0, "zinc": 0.1, "sodium": 2.0, "vit_c": 7.7, "vit_d": 0.0, "vit_b12": 0.0, "vit_a": 0.0, "folate": 93.0, "vit_e": 0.12},
    {"id": "abobrinha", "name": "Abobrinha (crua)", "store": "Mercado", "unit": "kg", "price": 14.99, "yield_factor": 0.90, "unit_weight_g": 1000.0, "kcal": 19.0, "protein": 1.1, "carbs": 4.3, "fat": 0.1, "fiber": 1.4, "omega3": 0.04, "calcium": 15.0, "iron": 0.2, "magnesium": 17.0, "potassium": 218.0, "zinc": 0.3, "sodium": 1.0, "vit_c": 17.9, "vit_d": 0.0, "vit_b12": 0.0, "vit_a": 10.0, "folate": 24.0, "vit_e": 0.12},
    {"id": "beterraba", "name": "Beterraba (crua)", "store": "Mercado", "unit": "kg", "price": 8.99, "yield_factor": 0.85, "unit_weight_g": 1000.0, "kcal": 49.0, "protein": 1.9, "carbs": 11.1, "fat": 0.1, "fiber": 3.4, "omega3": 0.00, "calcium": 18.0, "iron": 0.3, "magnesium": 17.0, "potassium": 375.0, "zinc": 0.4, "sodium": 10.0, "vit_c": 3.1, "vit_d": 0.0, "vit_b12": 0.0, "vit_a": 2.0, "folate": 109.0, "vit_e": 0.04},
    {"id": "molho", "name": "Molho Salada (Kenko/Granfino)", "store": "Mercado", "unit": "kg", "price": 30.89, "yield_factor": 1.00, "unit_weight_g": 1000.0, "kcal": 154.0, "protein": 1.5, "carbs": 12.0, "fat": 11.0, "fiber": 0.0, "omega3": 0.10, "calcium": 20.0, "iron": 0.1, "magnesium": 5.0, "potassium": 40.0, "zinc": 0.1, "sodium": 950.0, "vit_c": 0.0, "vit_d": 0.0, "vit_b12": 0.0, "vit_a": 5.0, "folate": 2.0, "vit_e": 0.8},
    {"id": "banana", "name": "Banana Prata/Nanica", "store": "Feira", "unit": "kg", "price": 5.50, "yield_factor": 0.70, "unit_weight_g": 1000.0, "kcal": 98.0, "protein": 1.3, "carbs": 26.0, "fat": 0.1, "fiber": 2.0, "omega3": 0.03, "calcium": 8.0, "iron": 0.4, "magnesium": 26.0, "potassium": 376.0, "zinc": 0.2, "sodium": 0.0, "vit_c": 21.6, "vit_d": 0.0, "vit_b12": 0.0, "vit_a": 3.0, "folate": 20.0, "vit_e": 0.1},
    {"id": "broto", "name": "Broto de Lentilha (caseiro)", "store": "Mercado", "unit": "kg", "price": 13.50, "yield_factor": 2.00, "unit_weight_g": 1000.0, "kcal": 106.0, "protein": 9.0, "carbs": 22.1, "fat": 0.5, "fiber": 4.0, "omega3": 0.04, "calcium": 25.0, "iron": 3.2, "magnesium": 37.0, "potassium": 322.0, "zinc": 1.5, "sodium": 11.0, "vit_c": 16.5, "vit_d": 0.0, "vit_b12": 0.0, "vit_a": 2.0, "folate": 100.0, "vit_e": 0.1},
    {"id": "limao", "name": "Limão Taiti (suco)", "store": "Feira", "unit": "un", "price": 0.25, "yield_factor": 1.00, "unit_weight_g": 40.0, "kcal": 30.0, "protein": 0.7, "carbs": 10.5, "fat": 0.2, "fiber": 0.4, "omega3": 0.00, "calcium": 33.0, "iron": 0.6, "magnesium": 6.0, "potassium": 102.0, "zinc": 0.1, "sodium": 2.0, "vit_c": 38.2, "vit_d": 0.0, "vit_b12": 0.0, "vit_a": 2.0, "folate": 8.0, "vit_e": 0.2},
    {"id": "aveia", "name": "Aveia Grossa", "store": "Granel", "unit": "kg", "price": 13.90, "yield_factor": 1.00, "unit_weight_g": 1000.0, "kcal": 394.0, "protein": 13.9, "carbs": 66.6, "fat": 8.5, "fiber": 9.1, "omega3": 0.11, "calcium": 48.0, "iron": 4.4, "magnesium": 119.0, "potassium": 336.0, "zinc": 2.6, "sodium": 5.0, "vit_c": 0.0, "vit_d": 0.0, "vit_b12": 0.0, "vit_a": 0.0, "folate": 56.0, "vit_e": 0.7},
    {"id": "girassol", "name": "Semente Girassol Natural s/Sal", "store": "Granel", "unit": "kg", "price": 49.90, "yield_factor": 1.00, "unit_weight_g": 1000.0, "kcal": 584.0, "protein": 20.8, "carbs": 20.0, "fat": 51.5, "fiber": 8.6, "omega3": 0.07, "calcium": 78.0, "iron": 5.2, "magnesium": 325.0, "potassium": 645.0, "zinc": 5.0, "sodium": 9.0, "vit_c": 1.4, "vit_d": 0.0, "vit_b12": 0.0, "vit_a": 3.0, "folate": 227.0, "vit_e": 35.2},
    {"id": "gergelim", "name": "Gergelim Integral c/ Casca", "store": "Granel", "unit": "kg", "price": 36.90, "yield_factor": 1.00, "unit_weight_g": 1000.0, "kcal": 573.0, "protein": 17.7, "carbs": 23.4, "fat": 49.7, "fiber": 11.8, "omega3": 0.38, "calcium": 975.0, "iron": 14.6, "magnesium": 351.0, "potassium": 468.0, "zinc": 7.8, "sodium": 11.0, "vit_c": 0.0, "vit_d": 0.0, "vit_b12": 0.0, "vit_a": 0.0, "folate": 97.0, "vit_e": 0.25},
    {"id": "linhaca", "name": "Farinha Linhaça Marrom", "store": "Granel", "unit": "kg", "price": 29.90, "yield_factor": 1.00, "unit_weight_g": 1000.0, "kcal": 534.0, "protein": 18.3, "carbs": 28.9, "fat": 42.2, "fiber": 27.3, "omega3": 22.80, "calcium": 255.0, "iron": 5.7, "magnesium": 392.0, "potassium": 813.0, "zinc": 4.3, "sodium": 30.0, "vit_c": 0.6, "vit_d": 0.0, "vit_b12": 0.0, "vit_a": 0.0, "folate": 87.0, "vit_e": 0.31},
    {"id": "pts", "name": "PTS Clara Natural Life (res.)", "store": "Mercado", "unit": "kg", "price": 32.48, "yield_factor": 1.00, "unit_weight_g": 1000.0, "kcal": 330.0, "protein": 50.0, "carbs": 30.0, "fat": 1.0, "fiber": 14.0, "omega3": 0.10, "calcium": 240.0, "iron": 9.0, "magnesium": 290.0, "potassium": 2380.0, "zinc": 4.5, "sodium": 15.0, "vit_c": 0.0, "vit_d": 0.0, "vit_b12": 0.0, "vit_a": 0.0, "folate": 300.0, "vit_e": 0.5},
]

# Plano Alimentar Base (4 refeições principais)
SEED_MEAL_PLAN: list[dict[str, Any]] = [
    # Café da Manhã
    {"meal_key": "cafe", "meal_name": "Café da Manhã", "food_id": "banana", "base_qty": 100.0, "qty_unit": "g", "scale_rule": "carbo", "sort_order": 1},
    {"meal_key": "cafe", "meal_name": "Café da Manhã", "food_id": "aveia", "base_qty": 15.0, "qty_unit": "g", "scale_rule": "carbo", "sort_order": 2},
    {"meal_key": "cafe", "meal_name": "Café da Manhã", "food_id": "leite_po", "base_qty": 30.0, "qty_unit": "g", "scale_rule": "fixo", "sort_order": 3},
    {"meal_key": "cafe", "meal_name": "Café da Manhã", "food_id": "gergelim", "base_qty": 10.0, "qty_unit": "g", "scale_rule": "fixo", "sort_order": 4},
    {"meal_key": "cafe", "meal_name": "Café da Manhã", "food_id": "linhaca", "base_qty": 10.0, "qty_unit": "g", "scale_rule": "fixo", "sort_order": 5},
    {"meal_key": "cafe", "meal_name": "Café da Manhã", "food_id": "ovo", "base_qty": 2.0, "qty_unit": "un", "scale_rule": "fixo", "sort_order": 6},
    # Almoço
    {"meal_key": "almoco", "meal_name": "Almoço", "food_id": "frango", "base_qty": 130.0, "qty_unit": "g", "scale_rule": "proteina", "sort_order": 10},
    {"meal_key": "almoco", "meal_name": "Almoço", "food_id": "arroz", "base_qty": 80.0, "qty_unit": "g", "scale_rule": "carbo", "sort_order": 11},
    {"meal_key": "almoco", "meal_name": "Almoço", "food_id": "feijao", "base_qty": 130.0, "qty_unit": "g", "scale_rule": "carbo", "sort_order": 12},
    {"meal_key": "almoco", "meal_name": "Almoço", "food_id": "repolho", "base_qty": 80.0, "qty_unit": "g", "scale_rule": "fixo", "sort_order": 13},
    {"meal_key": "almoco", "meal_name": "Almoço", "food_id": "cenoura", "base_qty": 20.0, "qty_unit": "g", "scale_rule": "fixo", "sort_order": 14},
    {"meal_key": "almoco", "meal_name": "Almoço", "food_id": "chuchu", "base_qty": 20.0, "qty_unit": "g", "scale_rule": "fixo", "sort_order": 15},
    {"meal_key": "almoco", "meal_name": "Almoço", "food_id": "abobrinha", "base_qty": 20.0, "qty_unit": "g", "scale_rule": "fixo", "sort_order": 16},
    {"meal_key": "almoco", "meal_name": "Almoço", "food_id": "beterraba", "base_qty": 15.0, "qty_unit": "g", "scale_rule": "fixo", "sort_order": 17},
    {"meal_key": "almoco", "meal_name": "Almoço", "food_id": "broto", "base_qty": 15.0, "qty_unit": "g", "scale_rule": "fixo", "sort_order": 18},
    {"meal_key": "almoco", "meal_name": "Almoço", "food_id": "molho", "base_qty": 8.0, "qty_unit": "g", "scale_rule": "fixo", "sort_order": 19},
    {"meal_key": "almoco", "meal_name": "Almoço", "food_id": "girassol", "base_qty": 15.0, "qty_unit": "g", "scale_rule": "fixo", "sort_order": 20},
    {"meal_key": "almoco", "meal_name": "Almoço", "food_id": "limao", "base_qty": 0.5, "qty_unit": "un", "scale_rule": "fixo", "sort_order": 21},
    # Lanche / Cuscuz
    {"meal_key": "lanche", "meal_name": "Lanche / Cuscuz", "food_id": "flocao", "base_qty": 60.0, "qty_unit": "g", "scale_rule": "carbo", "sort_order": 30},
    {"meal_key": "lanche", "meal_name": "Lanche / Cuscuz", "food_id": "ovo", "base_qty": 2.0, "qty_unit": "un", "scale_rule": "fixo", "sort_order": 31},
    # Jantar
    {"meal_key": "jantar", "meal_name": "Jantar", "food_id": "frango", "base_qty": 130.0, "qty_unit": "g", "scale_rule": "proteina", "sort_order": 40},
    {"meal_key": "jantar", "meal_name": "Jantar", "food_id": "arroz", "base_qty": 80.0, "qty_unit": "g", "scale_rule": "carbo", "sort_order": 41},
    {"meal_key": "jantar", "meal_name": "Jantar", "food_id": "feijao", "base_qty": 130.0, "qty_unit": "g", "scale_rule": "carbo", "sort_order": 42},
    {"meal_key": "jantar", "meal_name": "Jantar", "food_id": "repolho", "base_qty": 80.0, "qty_unit": "g", "scale_rule": "fixo", "sort_order": 43},
    {"meal_key": "jantar", "meal_name": "Jantar", "food_id": "cenoura", "base_qty": 20.0, "qty_unit": "g", "scale_rule": "fixo", "sort_order": 44},
    {"meal_key": "jantar", "meal_name": "Jantar", "food_id": "chuchu", "base_qty": 20.0, "qty_unit": "g", "scale_rule": "fixo", "sort_order": 45},
    {"meal_key": "jantar", "meal_name": "Jantar", "food_id": "abobrinha", "base_qty": 20.0, "qty_unit": "g", "scale_rule": "fixo", "sort_order": 46},
    {"meal_key": "jantar", "meal_name": "Jantar", "food_id": "beterraba", "base_qty": 15.0, "qty_unit": "g", "scale_rule": "fixo", "sort_order": 47},
    {"meal_key": "jantar", "meal_name": "Jantar", "food_id": "broto", "base_qty": 15.0, "qty_unit": "g", "scale_rule": "fixo", "sort_order": 48},
    {"meal_key": "jantar", "meal_name": "Jantar", "food_id": "molho", "base_qty": 8.0, "qty_unit": "g", "scale_rule": "fixo", "sort_order": 49},
    {"meal_key": "jantar", "meal_name": "Jantar", "food_id": "limao", "base_qty": 0.5, "qty_unit": "un", "scale_rule": "fixo", "sort_order": 50},
]

# 13 Micronutrientes vinculados ao peso (Meta = Peso_Ativo * factor_per_kg)
SEED_MICRONUTRIENT_TARGETS: list[dict[str, Any]] = [
    {"key": "omega3", "name": "Ômega-3", "unit": "g", "factor_per_kg": 0.021, "ul_value": 5.0, "sort_order": 1},
    {"key": "calcium", "name": "Cálcio", "unit": "mg", "factor_per_kg": 13.0, "ul_value": 2500.0, "sort_order": 2},
    {"key": "iron", "name": "Ferro", "unit": "mg", "factor_per_kg": 0.11, "ul_value": 45.0, "sort_order": 3},
    {"key": "magnesium", "name": "Magnésio", "unit": "mg", "factor_per_kg": 5.4, "ul_value": 900.0, "sort_order": 4},
    {"key": "potassium", "name": "Potássio", "unit": "mg", "factor_per_kg": 44.0, "ul_value": 6000.0, "sort_order": 5},
    {"key": "zinc", "name": "Zinco", "unit": "mg", "factor_per_kg": 0.15, "ul_value": 40.0, "sort_order": 6},
    {"key": "sodium", "name": "Sódio", "unit": "mg", "factor_per_kg": 26.0, "ul_value": 3000.0, "sort_order": 7},
    {"key": "vit_c", "name": "Vitamina C", "unit": "mg", "factor_per_kg": 1.2, "ul_value": 2000.0, "sort_order": 8},
    {"key": "vit_d", "name": "Vitamina D", "unit": "mcg", "factor_per_kg": 0.20, "ul_value": 100.0, "sort_order": 9},
    {"key": "vit_b12", "name": "Vitamina B12", "unit": "mcg", "factor_per_kg": 0.031, "ul_value": 1000.0, "sort_order": 10},
    {"key": "vit_a", "name": "Vitamina A", "unit": "mcg", "factor_per_kg": 11.6, "ul_value": 3000.0, "sort_order": 11},
    {"key": "folate", "name": "Folato (B9)", "unit": "mcg", "factor_per_kg": 5.2, "ul_value": 1000.0, "sort_order": 12},
    {"key": "vit_e", "name": "Vitamina E", "unit": "mg", "factor_per_kg": 0.20, "ul_value": 1000.0, "sort_order": 13},
]

# Estoque inicial de granel (editável pelo usuário)
SEED_BULK_STOCK: list[dict[str, Any]] = [
    {"food_id": "aveia", "bought_g": 500.0},
    {"food_id": "girassol", "bought_g": 300.0},
    {"food_id": "gergelim", "bought_g": 200.0},
    {"food_id": "linhaca", "bought_g": 200.0},
]

# Exercícios iniciais de Calistenia
SEED_EXERCISES: list[dict[str, Any]] = [
    {"id": "barra_fixa", "name": "Barra Fixa (Pull-up)", "modality": "calistenia", "muscle_group": "Costas / Bíceps", "default_sets": 4, "default_reps": 8, "default_rest_sec": 120, "notes": "Amplitude completa, queixo acima da barra, descida controlada."},
    {"id": "flexao_declinada", "name": "Flexão Declinada", "modality": "calistenia", "muscle_group": "Peito Superior / Ombro", "default_sets": 4, "default_reps": 12, "default_rest_sec": 90, "notes": "Pés elevados, core travado sem quebrar lombar."},
    {"id": "flexao_pike", "name": "Flexão Pike", "modality": "calistenia", "muscle_group": "Ombros / Tríceps", "default_sets": 3, "default_reps": 10, "default_rest_sec": 90, "notes": "Quadril alto em V invertido, cabeça à frente das mãos."},
    {"id": "flexao_tradicional", "name": "Flexão Tradicional", "modality": "calistenia", "muscle_group": "Peito / Tríceps", "default_sets": 4, "default_reps": 15, "default_rest_sec": 90, "notes": "Peito toca o chão, cotovelos a ~45°."},
    {"id": "mergulho_dips", "name": "Mergulho (Dips)", "modality": "calistenia", "muscle_group": "Peito Inferior / Tríceps", "default_sets": 3, "default_reps": 10, "default_rest_sec": 120, "notes": "Ombros deprimidos, descer até 90° com controle."},
    {"id": "afundo_reverso", "name": "Afundo Reverso", "modality": "calistenia", "muscle_group": "Quadríceps / Glúteos", "default_sets": 4, "default_reps": 12, "default_rest_sec": 90, "notes": "Joelho de trás controla o toque; tronco firme."},
    {"id": "elevacao_perna", "name": "Elevação de Perna (Core)", "modality": "calistenia", "muscle_group": "Core / Abdômen", "default_sets": 3, "default_reps": 12, "default_rest_sec": 60, "notes": "Na barra ou solo, sem balanço (momentum zero)."},
]

SEED_WORKOUT_TEMPLATES: list[dict[str, Any]] = [
    {
        "id": "superiores_core",
        "name": "Superiores Completo + Core",
        "modality": "calistenia",
        "exercise_ids": ["barra_fixa", "flexao_declinada", "flexao_pike", "mergulho_dips", "elevacao_perna"],
    },
    {
        "id": "inferiores_core",
        "name": "Inferiores + Core",
        "modality": "calistenia",
        "exercise_ids": ["afundo_reverso", "elevacao_perna"],
    },
    {
        "id": "full_body",
        "name": "Full Body",
        "modality": "calistenia",
        "exercise_ids": ["barra_fixa", "flexao_tradicional", "afundo_reverso", "flexao_pike", "elevacao_perna"],
    },
]

# 19 Potinhos de Chá (Nota Casa do Grão — 12/12/2026)
SEED_TEA_JARS: list[dict[str, Any]] = [
    {"id": "BASE_VERDE", "name": "Chá Verde Importado", "group_type": "Base", "caffeine": "Média", "temp_c": 80, "steep_min": 3, "bought_g": 56.0, "price_per_kg": 76.90, "dose_g": 1.50, "base_dose_g": 1.50},
    {"id": "BASE_PRETO", "name": "Chá Preto", "group_type": "Base", "caffeine": "Alta", "temp_c": 95, "steep_min": 4, "bought_g": 48.0, "price_per_kg": 135.90, "dose_g": 1.50, "base_dose_g": 1.50},
    {"id": "BASE_MATE", "name": "Chá Mate Tostado", "group_type": "Base", "caffeine": "Alta", "temp_c": 95, "steep_min": 4, "bought_g": 52.0, "price_per_kg": 59.90, "dose_g": 1.50, "base_dose_g": 1.50},
    {"id": "BASE_CAPIM", "name": "Chá Capim Limão", "group_type": "Base", "caffeine": "Zero", "temp_c": 95, "steep_min": 5, "bought_g": 52.0, "price_per_kg": 49.80, "dose_g": 1.50, "base_dose_g": 1.50},
    {"id": "BASE_HORTELA", "name": "Hortelã em Flocos", "group_type": "Base", "caffeine": "Zero", "temp_c": 95, "steep_min": 5, "bought_g": 56.0, "price_per_kg": 38.90, "dose_g": 1.50, "base_dose_g": 1.50},
    {"id": "FLOR_CAMOMILA", "name": "Chá Camomila em Flor", "group_type": "Flor/Base", "caffeine": "Zero", "temp_c": 80, "steep_min": 5, "bought_g": 50.0, "price_per_kg": 99.90, "dose_g": 0.35, "base_dose_g": 1.50},
    {"id": "FLOR_HIBISCO", "name": "Chá Hibisco em Flor", "group_type": "Flor/Base", "caffeine": "Zero", "temp_c": 95, "steep_min": 5, "bought_g": 52.0, "price_per_kg": 99.90, "dose_g": 0.40, "base_dose_g": 1.50},
    {"id": "FLOR_LAVANDA", "name": "Chá Alfazema / Lavanda", "group_type": "Flor", "caffeine": "Zero", "temp_c": 85, "steep_min": 4, "bought_g": 36.0, "price_per_kg": 164.90, "dose_g": 0.15, "base_dose_g": None},
    {"id": "FRUT_MORANGO", "name": "Morango Desidratado", "group_type": "Fruta", "caffeine": "Zero", "temp_c": 95, "steep_min": 5, "bought_g": 40.0, "price_per_kg": 128.90, "dose_g": 0.70, "base_dose_g": None},
    {"id": "FRUT_LARANJA", "name": "Laranja Desidratada s/Aç.", "group_type": "Fruta", "caffeine": "Zero", "temp_c": 95, "steep_min": 5, "bought_g": 34.0, "price_per_kg": 129.90, "dose_g": 0.70, "base_dose_g": None},
    {"id": "FRUT_LIMAO", "name": "Limão Desidratado Rodelas", "group_type": "Fruta", "caffeine": "Zero", "temp_c": 95, "steep_min": 5, "bought_g": 34.0, "price_per_kg": 109.08, "dose_g": 0.70, "base_dose_g": None},
    {"id": "FRUT_COCO", "name": "Chips de Coco s/ Açúcar", "group_type": "Fruta", "caffeine": "Zero", "temp_c": 95, "steep_min": 5, "bought_g": 34.0, "price_per_kg": 139.90, "dose_g": 0.70, "base_dose_g": None},
    {"id": "ESP_CANELA", "name": "Canela em Pau 6cm", "group_type": "Especiaria", "caffeine": "Zero", "temp_c": 95, "steep_min": 5, "bought_g": 30.0, "price_per_kg": 128.90, "dose_g": 0.25, "base_dose_g": None},
    {"id": "ESP_CRAVO", "name": "Cravo em Grão", "group_type": "Especiaria", "caffeine": "Zero", "temp_c": 95, "steep_min": 5, "bought_g": 28.0, "price_per_kg": 149.90, "dose_g": 0.15, "base_dose_g": None},
    {"id": "ESP_ANIS", "name": "Anis Estrelado", "group_type": "Especiaria", "caffeine": "Zero", "temp_c": 95, "steep_min": 5, "bought_g": 34.0, "price_per_kg": 149.80, "dose_g": 0.20, "base_dose_g": None},
    {"id": "ESP_CARDAMOMO", "name": "Cardamomo em Grão", "group_type": "Especiaria", "caffeine": "Zero", "temp_c": 95, "steep_min": 5, "bought_g": 40.0, "price_per_kg": 389.90, "dose_g": 0.15, "base_dose_g": None},
    {"id": "ESP_GENGIBRE", "name": "Gengibre Raiz", "group_type": "Especiaria", "caffeine": "Zero", "temp_c": 95, "steep_min": 5, "bought_g": 36.0, "price_per_kg": 99.90, "dose_g": 0.30, "base_dose_g": None},
    {"id": "ESP_ERVADOCE", "name": "Erva Doce Importada", "group_type": "Especiaria", "caffeine": "Zero", "temp_c": 95, "steep_min": 5, "bought_g": 64.0, "price_per_kg": 59.90, "dose_g": 0.35, "base_dose_g": None},
    {"id": "ESP_CACAU", "name": "Nibs de Cacau", "group_type": "Especiaria", "caffeine": "Baixa", "temp_c": 95, "steep_min": 5, "bought_g": 30.0, "price_per_kg": 174.90, "dose_g": 0.50, "base_dose_g": None},
]

# 5 Boss Blends pré-cadastrados (Lendário — 120 XP)
SEED_BOSS_BLENDS: list[dict[str, Any]] = [
    {
        "id": "BOSS-01",
        "name": "Chai Masala Completo",
        "rarity": "Lendário",
        "xp_rarity": 120,
        "base_id": "BASE_PRETO",
        "ingredient_ids": ["BASE_PRETO", "ESP_CARDAMOMO", "ESP_CANELA", "ESP_CRAVO", "ESP_ANIS", "ESP_GENGIBRE"],
        "description": "Clássico indiano aromático e termogênico. Ideal pela manhã ou pré-treino.",
        "is_boss": 1,
    },
    {
        "id": "BOSS-02",
        "name": "Sobremesa Noturna",
        "rarity": "Lendário",
        "xp_rarity": 120,
        "base_id": "FLOR_CAMOMILA",
        "ingredient_ids": ["FLOR_CAMOMILA", "FRUT_COCO", "ESP_CACAU", "ESP_CANELA"],
        "description": "Doce natural sem açúcar, alta saciedade para cortar vontade de doce à noite.",
        "is_boss": 1,
    },
    {
        "id": "BOSS-03",
        "name": "Frutas Vermelhas Gelado",
        "rarity": "Lendário",
        "xp_rarity": 120,
        "base_id": "FLOR_HIBISCO",
        "ingredient_ids": ["FLOR_HIBISCO", "FRUT_MORANGO", "FRUT_LIMAO", "BASE_HORTELA"],
        "description": "Refrescante, ácido e zero cafeína — perfeito gelado no calor.",
        "is_boss": 1,
    },
    {
        "id": "BOSS-04",
        "name": "Mate Chocomenta",
        "rarity": "Lendário",
        "xp_rarity": 120,
        "base_id": "BASE_MATE",
        "ingredient_ids": ["BASE_MATE", "BASE_HORTELA", "ESP_CACAU", "FRUT_COCO"],
        "description": "Energia limpa de mate tostado com toque refrescante de hortelã e cacau.",
        "is_boss": 1,
    },
    {
        "id": "BOSS-05",
        "name": "Sonho de Lavanda",
        "rarity": "Lendário",
        "xp_rarity": 120,
        "base_id": "FLOR_CAMOMILA",
        "ingredient_ids": ["FLOR_CAMOMILA", "FRUT_LARANJA", "FLOR_LAVANDA", "ESP_ERVADOCE", "ESP_CANELA"],
        "description": "Infusão relaxante floral-cítrica para desacelerar antes de dormir.",
        "is_boss": 1,
    },
]

MAESTRI_DEFAULT_SETTINGS: dict[str, str] = {
    "gemini_api_key": "",
    "gemini_model_fast": "gemini-3.5-flash-lite",
    "gemini_model_deep": "gemini-3.5-flash-lite",
    "caffeine_cutoff_hour": "16",
}


class MaestriDB:
    """
    Camada de persistência idempotente dos 5 módulos do Ecossistema Maestri.
    Compartilha o mesmo arquivo SQLite WAL (`balanca.db`) sem quebrar nenhuma tabela existente.
    """

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def _ensure_column(self, conn: sqlite3.Connection, table: str, col_name: str, col_def: str) -> None:
        cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        if col_name not in cols:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_def}")

    def _init_schema(self) -> None:
        now = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
        with self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS maestri_biometrics (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    profile_id INTEGER,
                    weight_source TEXT NOT NULL DEFAULT 'norm_7d',
                    manual_weight_kg REAL NOT NULL DEFAULT 77.75,
                    reference_weight_kg REAL NOT NULL DEFAULT 77.75,
                    reference_date TEXT NOT NULL DEFAULT '2026-12-11',
                    target_weight_kg REAL NOT NULL DEFAULT 73.00,
                    goal_title TEXT NOT NULL DEFAULT 'Físico seco, atlético e definido (Carnaval 2027)',
                    goal_deadline TEXT NOT NULL DEFAULT '2027-02-09',
                    height_cm REAL NOT NULL DEFAULT 178.0,
                    age INTEGER NOT NULL DEFAULT 23,
                    sex TEXT NOT NULL DEFAULT 'M',
                    activity_level TEXT NOT NULL DEFAULT 'moderado',
                    custom_activity_factor REAL,
                    body_fat_pct REAL,
                    water_ml_per_kg REAL NOT NULL DEFAULT 40.0,
                    water_bonus_ml REAL NOT NULL DEFAULT 500.0,
                    auto_scale_enabled INTEGER NOT NULL DEFAULT 1,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS diet_modes (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    cal_adjust_pct REAL NOT NULL,
                    protein_g_per_kg REAL NOT NULL,
                    fat_g_per_kg REAL NOT NULL,
                    is_active INTEGER NOT NULL DEFAULT 0,
                    sort_order INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS foods (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    store TEXT NOT NULL DEFAULT 'Mercado',
                    unit TEXT NOT NULL DEFAULT 'kg',
                    price REAL NOT NULL DEFAULT 0.0,
                    yield_factor REAL NOT NULL DEFAULT 1.0,
                    unit_weight_g REAL NOT NULL DEFAULT 1000.0,
                    kcal REAL NOT NULL DEFAULT 0.0,
                    protein REAL NOT NULL DEFAULT 0.0,
                    carbs REAL NOT NULL DEFAULT 0.0,
                    fat REAL NOT NULL DEFAULT 0.0,
                    fiber REAL NOT NULL DEFAULT 0.0,
                    omega3 REAL NOT NULL DEFAULT 0.0,
                    calcium REAL NOT NULL DEFAULT 0.0,
                    iron REAL NOT NULL DEFAULT 0.0,
                    magnesium REAL NOT NULL DEFAULT 0.0,
                    potassium REAL NOT NULL DEFAULT 0.0,
                    zinc REAL NOT NULL DEFAULT 0.0,
                    sodium REAL NOT NULL DEFAULT 0.0,
                    vit_c REAL NOT NULL DEFAULT 0.0,
                    vit_d REAL NOT NULL DEFAULT 0.0,
                    vit_b12 REAL NOT NULL DEFAULT 0.0,
                    vit_a REAL NOT NULL DEFAULT 0.0,
                    folate REAL NOT NULL DEFAULT 0.0,
                    vit_e REAL NOT NULL DEFAULT 0.0
                );

                CREATE TABLE IF NOT EXISTS meal_plan_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    meal_key TEXT NOT NULL,
                    meal_name TEXT NOT NULL,
                    food_id TEXT NOT NULL REFERENCES foods(id) ON DELETE CASCADE,
                    base_qty REAL NOT NULL,
                    qty_unit TEXT NOT NULL DEFAULT 'g',
                    scale_rule TEXT NOT NULL DEFAULT 'fixo',
                    is_extra INTEGER NOT NULL DEFAULT 0,
                    enabled INTEGER NOT NULL DEFAULT 1,
                    sort_order INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS daily_meal_logs (
                    log_date TEXT NOT NULL,
                    meal_key TEXT NOT NULL,
                    completed INTEGER NOT NULL DEFAULT 0,
                    swapped_pts INTEGER NOT NULL DEFAULT 0,
                    notes TEXT NOT NULL DEFAULT '',
                    completed_at TEXT,
                    snapshot_json TEXT,
                    day_override_json TEXT,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (log_date, meal_key)
                );

                CREATE TABLE IF NOT EXISTS daily_off_diet_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    log_date TEXT NOT NULL,
                    eaten_at TEXT NOT NULL DEFAULT '',
                    name TEXT NOT NULL,
                    food_id TEXT,
                    qty_desc TEXT NOT NULL DEFAULT '',
                    kcal REAL NOT NULL DEFAULT 0.0,
                    protein REAL NOT NULL DEFAULT 0.0,
                    carbs REAL NOT NULL DEFAULT 0.0,
                    fat REAL NOT NULL DEFAULT 0.0,
                    fiber REAL NOT NULL DEFAULT 0.0,
                    cost REAL NOT NULL DEFAULT 0.0,
                    notes TEXT NOT NULL DEFAULT '',
                    source TEXT NOT NULL DEFAULT 'manual',
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_off_diet_date
                    ON daily_off_diet_logs(log_date, id);

                CREATE TABLE IF NOT EXISTS daily_hydration_logs (
                    log_date TEXT PRIMARY KEY,
                    water_ml INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS micronutrient_targets (
                    key TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    unit TEXT NOT NULL,
                    factor_per_kg REAL NOT NULL,
                    ul_value REAL NOT NULL,
                    sort_order INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS bulk_stock (
                    food_id TEXT PRIMARY KEY REFERENCES foods(id) ON DELETE CASCADE,
                    bought_g REAL NOT NULL DEFAULT 0.0,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS prep_protocols (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    started_at TEXT,
                    state_json TEXT NOT NULL DEFAULT '{}',
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS exercises (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    modality TEXT NOT NULL DEFAULT 'calistenia',
                    muscle_group TEXT NOT NULL DEFAULT '',
                    default_sets INTEGER NOT NULL DEFAULT 3,
                    default_reps INTEGER NOT NULL DEFAULT 10,
                    default_rest_sec INTEGER NOT NULL DEFAULT 90,
                    notes TEXT NOT NULL DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS workout_templates (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    modality TEXT NOT NULL DEFAULT 'calistenia',
                    exercise_ids_json TEXT NOT NULL DEFAULT '[]'
                );

                CREATE TABLE IF NOT EXISTS workout_sessions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_date TEXT NOT NULL,
                    modality TEXT NOT NULL,
                    title TEXT NOT NULL DEFAULT '',
                    template_id TEXT,
                    duration_min REAL NOT NULL DEFAULT 0.0,
                    distance_km REAL,
                    pace_min_km REAL,
                    avg_rpe_p REAL,
                    avg_exec_e REAL,
                    weather_rescheduled INTEGER NOT NULL DEFAULT 0,
                    reschedule_note TEXT NOT NULL DEFAULT '',
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_workout_sessions_date
                    ON workout_sessions(session_date DESC);

                CREATE TABLE IF NOT EXISTS workout_sets (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id INTEGER NOT NULL REFERENCES workout_sessions(id) ON DELETE CASCADE,
                    exercise_id TEXT NOT NULL,
                    exercise_name TEXT NOT NULL,
                    set_number INTEGER NOT NULL DEFAULT 1,
                    reps INTEGER NOT NULL DEFAULT 0,
                    load_kg REAL NOT NULL DEFAULT 0.0,
                    rpe_p REAL NOT NULL DEFAULT 7.0,
                    exec_e REAL NOT NULL DEFAULT 8.0,
                    notes TEXT NOT NULL DEFAULT ''
                );

                CREATE INDEX IF NOT EXISTS idx_workout_sets_exercise
                    ON workout_sets(exercise_id, session_id);

                CREATE TABLE IF NOT EXISTS tea_jars (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    group_type TEXT NOT NULL,
                    caffeine TEXT NOT NULL DEFAULT 'Zero',
                    temp_c INTEGER NOT NULL DEFAULT 95,
                    steep_min INTEGER NOT NULL DEFAULT 5,
                    bought_g REAL NOT NULL DEFAULT 0.0,
                    consumed_g REAL NOT NULL DEFAULT 0.0,
                    price_per_kg REAL NOT NULL DEFAULT 0.0,
                    dose_g REAL NOT NULL DEFAULT 0.5,
                    base_dose_g REAL
                );

                CREATE TABLE IF NOT EXISTS tea_custom_blends (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    rarity TEXT NOT NULL DEFAULT 'Lendário',
                    xp_rarity INTEGER NOT NULL DEFAULT 120,
                    base_id TEXT NOT NULL,
                    ingredient_ids_json TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    is_boss INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS tea_blend_logs (
                    blend_id TEXT PRIMARY KEY,
                    rating REAL,
                    aroma REAL,
                    flavor REAL,
                    satiety REAL,
                    mode TEXT NOT NULL DEFAULT 'Quente',
                    times_drunk INTEGER NOT NULL DEFAULT 0,
                    unlocked_at TEXT,
                    notes TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS maestri_settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS ai_cache (
                    cache_key TEXT PRIMARY KEY,
                    feature TEXT NOT NULL,
                    cache_date TEXT NOT NULL,
                    response_json TEXT NOT NULL,
                    model_used TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS copilot_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    mode TEXT NOT NULL DEFAULT 'geral',
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    actions_json TEXT NOT NULL DEFAULT '[]',
                    highlights_json TEXT NOT NULL DEFAULT '[]',
                    follow_ups_json TEXT NOT NULL DEFAULT '[]',
                    model_used TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_copilot_messages_created
                    ON copilot_messages(id DESC);

                CREATE TABLE IF NOT EXISTS ai_usage_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    feature TEXT NOT NULL,
                    model TEXT NOT NULL,
                    prompt_tokens INTEGER NOT NULL DEFAULT 0,
                    output_tokens INTEGER NOT NULL DEFAULT 0,
                    thought_tokens INTEGER NOT NULL DEFAULT 0,
                    total_tokens INTEGER NOT NULL DEFAULT 0,
                    est_cost_usd REAL NOT NULL DEFAULT 0.0,
                    est_cost_brl REAL NOT NULL DEFAULT 0.0,
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_ai_usage_created
                    ON ai_usage_logs(created_at DESC);

                CREATE TABLE IF NOT EXISTS equipment (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT 'peso_corporal',
                    band_tension_min_kg REAL NOT NULL DEFAULT 0.0,
                    band_tension_max_kg REAL NOT NULL DEFAULT 0.0,
                    band_color TEXT NOT NULL DEFAULT '',
                    available INTEGER NOT NULL DEFAULT 1
                );

                CREATE TABLE IF NOT EXISTS template_exercises (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    template_id TEXT NOT NULL REFERENCES workout_templates(id) ON DELETE CASCADE,
                    sort_order INTEGER NOT NULL DEFAULT 0,
                    exercise_id TEXT NOT NULL,
                    sets INTEGER NOT NULL DEFAULT 3,
                    target_min INTEGER NOT NULL DEFAULT 8,
                    target_max INTEGER NOT NULL DEFAULT 12,
                    rest_sec INTEGER NOT NULL DEFAULT 90,
                    target_p REAL NOT NULL DEFAULT 8.5,
                    target_e REAL NOT NULL DEFAULT 8.0,
                    suggested_band_mode TEXT NOT NULL DEFAULT 'nenhum',
                    suggested_band_id TEXT,
                    notes TEXT NOT NULL DEFAULT ''
                );

                CREATE INDEX IF NOT EXISTS idx_template_exercises_tpl
                    ON template_exercises(template_id, sort_order);

                CREATE TABLE IF NOT EXISTS cardio_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id INTEGER NOT NULL REFERENCES workout_sessions(id) ON DELETE CASCADE,
                    distance_km REAL NOT NULL DEFAULT 0.0,
                    duration_sec INTEGER NOT NULL DEFAULT 0,
                    pace_min_km REAL,
                    avg_p REAL,
                    surface TEXT NOT NULL DEFAULT 'rua',
                    notes TEXT NOT NULL DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS tea_tasting_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    blend_id TEXT NOT NULL,
                    version_tested INTEGER NOT NULL DEFAULT 1,
                    brewed_at TEXT NOT NULL,
                    served_mode TEXT NOT NULL DEFAULT 'Quente',
                    actual_temp_c INTEGER,
                    actual_steep_sec INTEGER,
                    used_decoction INTEGER NOT NULL DEFAULT 0,
                    overall_score REAL,
                    aroma_score REAL,
                    flavor_score REAL,
                    satiety_score REAL,
                    balance_score REAL,
                    quick_tags_json TEXT NOT NULL DEFAULT '[]',
                    notes TEXT NOT NULL DEFAULT '',
                    xp_awarded INTEGER NOT NULL DEFAULT 0
                );

                CREATE INDEX IF NOT EXISTS idx_tea_tasting_logs_blend
                    ON tea_tasting_logs(blend_id, brewed_at DESC);

                CREATE TABLE IF NOT EXISTS tea_quests (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    description TEXT NOT NULL,
                    quest_type TEXT NOT NULL DEFAULT 'semanal',
                    criteria_json TEXT NOT NULL DEFAULT '{}',
                    progress INTEGER NOT NULL DEFAULT 0,
                    target INTEGER NOT NULL DEFAULT 1,
                    xp_reward INTEGER NOT NULL DEFAULT 100,
                    status TEXT NOT NULL DEFAULT 'ativa',
                    expires_at TEXT,
                    created_at TEXT NOT NULL,
                    completed_at TEXT
                );

                CREATE TABLE IF NOT EXISTS tea_jar_purchases (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    jar_id TEXT NOT NULL,
                    purchased_at TEXT NOT NULL,
                    grams_added REAL NOT NULL DEFAULT 0.0,
                    price_per_kg REAL NOT NULL DEFAULT 0.0,
                    total_cost_brl REAL NOT NULL DEFAULT 0.0,
                    source TEXT NOT NULL DEFAULT 'manual',
                    lot_code TEXT NOT NULL DEFAULT '',
                    expires_at TEXT,
                    notes TEXT NOT NULL DEFAULT ''
                );

                CREATE INDEX IF NOT EXISTS idx_tea_jar_purchases_jar
                    ON tea_jar_purchases(jar_id, purchased_at DESC);

                CREATE TABLE IF NOT EXISTS tea_cold_brews (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    blend_id TEXT NOT NULL,
                    blend_name TEXT NOT NULL DEFAULT '',
                    volume_ml INTEGER NOT NULL DEFAULT 500,
                    started_at TEXT NOT NULL,
                    ready_at TEXT NOT NULL,
                    duration_hours REAL NOT NULL DEFAULT 8.0,
                    status TEXT NOT NULL DEFAULT 'em_infusao',
                    notes TEXT NOT NULL DEFAULT ''
                );
                """
            )

            # Migrações idempotentes do Módulo de Treinos 2.0 (Calistenia + Bands + Skill Tree)
            self._ensure_column(conn, "exercises", "pattern", "TEXT NOT NULL DEFAULT 'puxada_vertical'")
            self._ensure_column(conn, "exercises", "primary_muscles_json", "TEXT NOT NULL DEFAULT '[]'")
            self._ensure_column(conn, "exercises", "secondary_muscles_json", "TEXT NOT NULL DEFAULT '[]'")
            self._ensure_column(conn, "exercises", "level", "INTEGER NOT NULL DEFAULT 2")
            self._ensure_column(conn, "exercises", "metric_type", "TEXT NOT NULL DEFAULT 'reps'")
            self._ensure_column(conn, "exercises", "equipment_required_json", "TEXT NOT NULL DEFAULT '[]'")
            self._ensure_column(conn, "exercises", "band_usage", "TEXT NOT NULL DEFAULT 'nenhum'")
            self._ensure_column(conn, "exercises", "band_anchor", "TEXT NOT NULL DEFAULT 'nenhum'")
            self._ensure_column(conn, "exercises", "progression_tree", "TEXT NOT NULL DEFAULT 'pullup'")
            self._ensure_column(conn, "exercises", "prev_exercise_id", "TEXT")
            self._ensure_column(conn, "exercises", "next_exercise_id", "TEXT")
            self._ensure_column(conn, "exercises", "default_tempo", "TEXT NOT NULL DEFAULT '3-1-1-0'")
            self._ensure_column(conn, "exercises", "mastery_criteria", "TEXT NOT NULL DEFAULT '3x10 E>=8'")
            self._ensure_column(conn, "exercises", "maestri_cues", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(conn, "exercises", "status", "TEXT NOT NULL DEFAULT 'desbloqueado'")

            self._ensure_column(conn, "workout_templates", "goal_tag", "TEXT NOT NULL DEFAULT 'hipertrofia'")
            self._ensure_column(conn, "workout_templates", "estimated_duration_min", "INTEGER NOT NULL DEFAULT 45")
            self._ensure_column(conn, "workout_templates", "recommended_modes_json", "TEXT NOT NULL DEFAULT '[\"qualquer\"]'")

            self._ensure_column(conn, "workout_sessions", "bodyweight_kg", "REAL")
            self._ensure_column(conn, "workout_sessions", "ai_debriefing", "TEXT NOT NULL DEFAULT ''")

            self._ensure_column(conn, "workout_sets", "reps_or_sec", "INTEGER NOT NULL DEFAULT 0")
            self._ensure_column(conn, "workout_sets", "band_id", "TEXT")
            self._ensure_column(conn, "workout_sets", "band_mode", "TEXT NOT NULL DEFAULT 'nenhum'")
            self._ensure_column(conn, "workout_sets", "extra_load_kg", "REAL NOT NULL DEFAULT 0.0")
            self._ensure_column(conn, "workout_sets", "effective_load_kg", "REAL")
            self._ensure_column(conn, "workout_sets", "technical_failure", "INTEGER NOT NULL DEFAULT 0")

            # Migrações idempotentes do CháDex 2.0 (Sem Base, Decocção, Versionamento v1->v2, Paladar)
            self._ensure_column(conn, "tea_jars", "can_act_as_base", "INTEGER NOT NULL DEFAULT 0")
            self._ensure_column(conn, "tea_jars", "decoction_mode", "TEXT NOT NULL DEFAULT 'nao'")
            self._ensure_column(conn, "tea_jars", "decoction_min", "INTEGER NOT NULL DEFAULT 0")
            self._ensure_column(conn, "tea_jars", "dose_base_free_g", "REAL")
            self._ensure_column(conn, "tea_jars", "low_stock_alert_g", "REAL NOT NULL DEFAULT 10.0")
            self._ensure_column(conn, "tea_jars", "flavor_tags_json", "TEXT NOT NULL DEFAULT '[]'")
            self._ensure_column(conn, "tea_jars", "notes", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(conn, "tea_jars", "lot_code", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(conn, "tea_jars", "expires_at", "TEXT")

            self._ensure_column(conn, "tea_tasting_logs", "volume_ml", "INTEGER NOT NULL DEFAULT 250")
            self._ensure_column(conn, "tea_tasting_logs", "infusion_number", "INTEGER NOT NULL DEFAULT 1")
            self._ensure_column(conn, "tea_tasting_logs", "prep_style", "TEXT NOT NULL DEFAULT 'infusao'")
            self._ensure_column(conn, "tea_tasting_logs", "body_score", "REAL")
            self._ensure_column(conn, "tea_tasting_logs", "sweetness_score", "REAL")
            self._ensure_column(conn, "tea_tasting_logs", "acidity_score", "REAL")
            self._ensure_column(conn, "tea_tasting_logs", "bitterness_score", "REAL")

            self._ensure_column(conn, "tea_custom_blends", "canonical_signature", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(conn, "tea_custom_blends", "subtitle_description", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(conn, "tea_custom_blends", "architecture", "TEXT NOT NULL DEFAULT 'custom_usuario'")
            self._ensure_column(conn, "tea_custom_blends", "has_base", "INTEGER NOT NULL DEFAULT 1")
            self._ensure_column(conn, "tea_custom_blends", "ingredients_json", "TEXT NOT NULL DEFAULT '[]'")
            self._ensure_column(conn, "tea_custom_blends", "prep_method", "TEXT NOT NULL DEFAULT 'infusao'")
            self._ensure_column(conn, "tea_custom_blends", "water_ml", "INTEGER NOT NULL DEFAULT 250")
            self._ensure_column(conn, "tea_custom_blends", "temp_c", "INTEGER NOT NULL DEFAULT 95")
            self._ensure_column(conn, "tea_custom_blends", "decoction_sec", "INTEGER NOT NULL DEFAULT 0")
            self._ensure_column(conn, "tea_custom_blends", "steep_sec", "INTEGER NOT NULL DEFAULT 300")
            self._ensure_column(conn, "tea_custom_blends", "ideal_shift", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(conn, "tea_custom_blends", "version", "INTEGER NOT NULL DEFAULT 1")
            self._ensure_column(conn, "tea_custom_blends", "parent_blend_id", "TEXT")
            self._ensure_column(conn, "tea_custom_blends", "is_favorite", "INTEGER NOT NULL DEFAULT 0")
            self._ensure_column(conn, "tea_custom_blends", "prep_tips", "TEXT NOT NULL DEFAULT ''")

            self._ensure_column(conn, "tea_blend_logs", "balance", "REAL")
            self._ensure_column(conn, "tea_blend_logs", "best_score", "REAL")
            self._ensure_column(conn, "tea_blend_logs", "quick_tags_json", "TEXT NOT NULL DEFAULT '[]'")
            self._ensure_column(conn, "tea_blend_logs", "is_favorite", "INTEGER NOT NULL DEFAULT 0")
            self._ensure_column(conn, "tea_blend_logs", "refinement_xp_bonus", "INTEGER NOT NULL DEFAULT 0")
            self._ensure_column(conn, "tea_blend_logs", "version_tested", "INTEGER NOT NULL DEFAULT 1")
            self._ensure_column(conn, "tea_blend_logs", "prep_tips", "TEXT NOT NULL DEFAULT ''")

            # Migrações idempotentes de telemetria ao vivo de treinos (séries concluídas, descanso real, aderência)
            self._ensure_column(conn, "workout_sessions", "planned_sets", "INTEGER")
            self._ensure_column(conn, "workout_sessions", "completed_sets", "INTEGER")
            self._ensure_column(conn, "workout_sessions", "completion_pct", "REAL")
            self._ensure_column(conn, "workout_sessions", "avg_rest_sec", "INTEGER")
            self._ensure_column(conn, "workout_sets", "completed", "INTEGER NOT NULL DEFAULT 1")
            self._ensure_column(conn, "workout_sets", "completed_at", "TEXT")
            self._ensure_column(conn, "workout_sets", "actual_rest_sec", "INTEGER")

            # Migrações idempotentes do diário alimentar (hora feita, snapshot congelado e edições só do dia)
            self._ensure_column(conn, "daily_meal_logs", "completed_at", "TEXT")
            self._ensure_column(conn, "daily_meal_logs", "snapshot_json", "TEXT")
            self._ensure_column(conn, "daily_meal_logs", "day_override_json", "TEXT")

            # Seed Maestri biometrics (row id=1)
            conn.execute(
                """
                INSERT OR IGNORE INTO maestri_biometrics (
                    id, weight_source, manual_weight_kg, reference_weight_kg, reference_date,
                    target_weight_kg, goal_title, goal_deadline, height_cm, age, sex,
                    activity_level, water_ml_per_kg, water_bonus_ml, auto_scale_enabled, updated_at
                ) VALUES (
                    1, 'norm_7d', 77.75, 77.75, '2026-12-11',
                    73.00, 'Físico seco, atlético e definido (Carnaval 2027)', '2027-02-09',
                    178.0, 23, 'M', 'moderado', 40.0, 500.0, 1, ?
                )
                """,
                (now,),
            )

            # Auto-link first human profile if available and not yet linked
            bio_row = conn.execute("SELECT profile_id FROM maestri_biometrics WHERE id = 1").fetchone()
            if bio_row and bio_row["profile_id"] is None:
                try:
                    human = conn.execute(
                        "SELECT id FROM profiles WHERE profile_type = 'human' ORDER BY id ASC LIMIT 1"
                    ).fetchone()
                    if human:
                        conn.execute(
                            "UPDATE maestri_biometrics SET profile_id = ? WHERE id = 1",
                            (human["id"],),
                        )
                except sqlite3.OperationalError:
                    pass

            for m in SEED_DIET_MODES:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO diet_modes (id, name, cal_adjust_pct, protein_g_per_kg, fat_g_per_kg, is_active, sort_order)
                    VALUES (:id, :name, :cal_adjust_pct, :protein_g_per_kg, :fat_g_per_kg, :is_active, :sort_order)
                    """,
                    m,
                )

            for f in SEED_FOODS:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO foods (
                        id, name, store, unit, price, yield_factor, unit_weight_g,
                        kcal, protein, carbs, fat, fiber, omega3, calcium, iron,
                        magnesium, potassium, zinc, sodium, vit_c, vit_d, vit_b12,
                        vit_a, folate, vit_e
                    ) VALUES (
                        :id, :name, :store, :unit, :price, :yield_factor, :unit_weight_g,
                        :kcal, :protein, :carbs, :fat, :fiber, :omega3, :calcium, :iron,
                        :magnesium, :potassium, :zinc, :sodium, :vit_c, :vit_d, :vit_b12,
                        :vit_a, :folate, :vit_e
                    )
                    """,
                    f,
                )

            # Seed meal plan only if table is completely empty
            meal_count = conn.execute("SELECT COUNT(*) AS c FROM meal_plan_items").fetchone()["c"]
            if meal_count == 0:
                for item in SEED_MEAL_PLAN:
                    conn.execute(
                        """
                        INSERT INTO meal_plan_items (meal_key, meal_name, food_id, base_qty, qty_unit, scale_rule, is_extra, enabled, sort_order)
                        VALUES (:meal_key, :meal_name, :food_id, :base_qty, :qty_unit, :scale_rule, 0, 1, :sort_order)
                        """,
                        item,
                    )

            for mt in SEED_MICRONUTRIENT_TARGETS:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO micronutrient_targets (key, name, unit, factor_per_kg, ul_value, sort_order)
                    VALUES (:key, :name, :unit, :factor_per_kg, :ul_value, :sort_order)
                    """,
                    mt,
                )

            for bs in SEED_BULK_STOCK:
                conn.execute(
                    "INSERT OR IGNORE INTO bulk_stock (food_id, bought_g, updated_at) VALUES (?, ?, ?)",
                    (bs["food_id"], bs["bought_g"], now),
                )

            # Seed prep protocols
            default_preps = [
                (
                    "broto_lentilha",
                    "Germinação do Broto de Lentilha (100g → 200g)",
                    json.dumps(
                        {
                            "target_hours": 54,
                            "steps": [
                                {"id": "molho", "label": "Molho inicial 8–12h (100 g lentilha seca)", "done": False},
                                {"id": "enxague_1", "label": "Dia 1: enxágue 2–3x/dia fora da geladeira", "done": False},
                                {"id": "enxague_2", "label": "Dia 2: enxágue 2–3x/dia (48–60h total)", "done": False},
                                {"id": "dividir", "label": "Dividir em 2 lotes: 100g na salada (dias 1-4) + 100g pote com papel-toalha na geladeira (dia 5)", "done": False},
                            ],
                        },
                        ensure_ascii=False,
                    ),
                ),
                (
                    "salada_semanal",
                    "Lote Semanal de Salada (~1,25 kg / 10–12 porções)",
                    json.dumps(
                        {
                            "items": [
                                "1/2 repolho verde (~700 g)",
                                "1 cenoura média (~150 g)",
                                "1/2 beterraba (~100 g)",
                                "1/2 chuchu (~180 g)",
                                "1/2 abobrinha (~180 g)",
                            ],
                            "done": False,
                        },
                        ensure_ascii=False,
                    ),
                ),
                (
                    "mix_matinal",
                    "Mix Matinal Refrigerado (20 g/dia)",
                    json.dumps(
                        {
                            "items": [
                                "Farinha de Linhaça Marrom + Gergelim Integral em pote vedado na geladeira",
                                "Proporção 1:1 (10g + 10g por dia)",
                            ],
                            "done": False,
                        },
                        ensure_ascii=False,
                    ),
                ),
            ]
            for pid, title, state_json in default_preps:
                conn.execute(
                    "INSERT OR IGNORE INTO prep_protocols (id, title, started_at, state_json, updated_at) VALUES (?, ?, NULL, ?, ?)",
                    (pid, title, state_json, now),
                )

            for eq in SEED_EQUIPMENT:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO equipment (
                        id, name, category, band_tension_min_kg, band_tension_max_kg, band_color, available
                    ) VALUES (
                        :id, :name, :category, :band_tension_min_kg, :band_tension_max_kg, :band_color, :available
                    )
                    """,
                    eq,
                )

            # Seed completo das 7 árvores (73 exercícios com bands, critérios e grafo prev/next)
            for ex in SEED_EXERCISES_V2:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO exercises (
                        id, name, modality, muscle_group, pattern,
                        primary_muscles_json, secondary_muscles_json, level, metric_type,
                        equipment_required_json, band_usage, band_anchor, progression_tree,
                        prev_exercise_id, next_exercise_id, default_tempo, mastery_criteria,
                        maestri_cues, status, default_sets, default_reps, default_rest_sec, notes
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        ex["id"],
                        ex["name"],
                        ex["modality"],
                        ex["muscle_group"],
                        ex["pattern"],
                        json.dumps(ex["primary_muscles"], ensure_ascii=False),
                        json.dumps(ex["secondary_muscles"], ensure_ascii=False),
                        ex["level"],
                        ex["metric_type"],
                        json.dumps(ex["equipment_required"], ensure_ascii=False),
                        ex["band_usage"],
                        ex["band_anchor"],
                        ex["progression_tree"],
                        ex["prev_exercise_id"],
                        ex["next_exercise_id"],
                        ex["default_tempo"],
                        ex["mastery_criteria"],
                        ex["maestri_cues"],
                        ex["status"],
                        ex["default_sets"],
                        ex["default_reps"],
                        ex["default_rest_sec"],
                        ex["notes"],
                    ),
                )

            # Remove os 3 templates legados iniciais se ainda não foram referenciados em sessões
            for legacy_tpl in ("superiores_core", "inferiores_core", "full_body"):
                used = conn.execute(
                    "SELECT COUNT(*) AS c FROM workout_sessions WHERE template_id = ?",
                    (legacy_tpl,),
                ).fetchone()["c"]
                if used == 0:
                    conn.execute("DELETE FROM workout_templates WHERE id = ?", (legacy_tpl,))

            # Remove os 7 exercícios legados iniciais se não foram referenciados em séries
            for legacy_ex in (
                "barra_fixa",
                "flexao_declinada",
                "flexao_pike",
                "flexao_tradicional",
                "mergulho_dips",
                "afundo_reverso",
                "elevacao_perna",
            ):
                used = conn.execute(
                    "SELECT COUNT(*) AS c FROM workout_sets WHERE exercise_id = ?",
                    (legacy_ex,),
                ).fetchone()["c"]
                if used == 0:
                    conn.execute("DELETE FROM exercises WHERE id = ?", (legacy_ex,))

            # Seed dos 8 Templates + template_exercises
            conn.execute(
                "UPDATE workout_templates SET name = 'Superiores Completo + Core (c/ Bands)' WHERE id = 'tpl_upper_maestri' AND name LIKE '%Maestri%'"
            )
            for tpl in SEED_WORKOUT_TEMPLATES_V2:
                ex_ids = [te["exercise_id"] for te in tpl["exercises"]]
                conn.execute(
                    """
                    INSERT OR IGNORE INTO workout_templates (
                        id, name, modality, exercise_ids_json, goal_tag, estimated_duration_min, recommended_modes_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        tpl["id"],
                        tpl["name"],
                        tpl["modality"],
                        json.dumps(ex_ids, ensure_ascii=False),
                        tpl["goal_tag"],
                        tpl["estimated_duration_min"],
                        json.dumps(tpl["recommended_modes"], ensure_ascii=False),
                    ),
                )
                te_count = conn.execute(
                    "SELECT COUNT(*) AS c FROM template_exercises WHERE template_id = ?",
                    (tpl["id"],),
                ).fetchone()["c"]
                if te_count == 0:
                    for order_idx, te in enumerate(tpl["exercises"], start=1):
                        conn.execute(
                            """
                            INSERT INTO template_exercises (
                                template_id, sort_order, exercise_id, sets, target_min, target_max,
                                rest_sec, target_p, target_e, suggested_band_mode, suggested_band_id, notes
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                tpl["id"],
                                order_idx,
                                te["exercise_id"],
                                te["sets"],
                                te["target_min"],
                                te["target_max"],
                                te["rest_sec"],
                                te["target_p"],
                                te["target_e"],
                                te["suggested_band_mode"],
                                te["suggested_band_id"],
                                te["notes"],
                            ),
                        )

            for jar in SEED_TEA_JARS:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO tea_jars (
                        id, name, group_type, caffeine, temp_c, steep_min,
                        bought_g, consumed_g, price_per_kg, dose_g, base_dose_g
                    ) VALUES (
                        :id, :name, :group_type, :caffeine, :temp_c, :steep_min,
                        :bought_g, 0.0, :price_per_kg, :dose_g, :base_dose_g
                    )
                    """,
                    jar,
                )

            # Backfill idempotente dos metadados CháDex 2.0 nos 19 potinhos (sem tocar em bought_g/consumed_g)
            for jid, meta in TEA_JAR_V2_META.items():
                conn.execute(
                    """
                    UPDATE tea_jars
                    SET can_act_as_base = ?,
                        decoction_mode = CASE WHEN decoction_mode = 'nao' THEN ? ELSE decoction_mode END,
                        decoction_min = CASE WHEN decoction_min = 0 THEN ? ELSE decoction_min END,
                        dose_base_free_g = COALESCE(dose_base_free_g, ?),
                        flavor_tags_json = CASE WHEN flavor_tags_json = '[]' OR flavor_tags_json = '' THEN ? ELSE flavor_tags_json END,
                        notes = CASE WHEN notes = '' THEN ? ELSE notes END
                    WHERE id = ?
                    """,
                    (
                        1 if meta["can_act_as_base"] else 0,
                        meta["decoction_mode"],
                        int(meta["decoction_min"]),
                        meta["dose_base_free_g"],
                        json.dumps(meta["flavor_tags"], ensure_ascii=False),
                        meta["notes"],
                        jid,
                    ),
                )

            for boss in SEED_BOSS_BLENDS:
                sig = "|".join(sorted(set(boss["ingredient_ids"])))
                bmeta = BOSS_BASE_UPGRADE_META.get(boss["id"], {})
                conn.execute(
                    """
                    INSERT OR IGNORE INTO tea_custom_blends (
                        id, name, rarity, xp_rarity, base_id, ingredient_ids_json,
                        description, is_boss, created_at,
                        canonical_signature, architecture, has_base, prep_method,
                        water_ml, temp_c, decoction_sec, steep_sec, ideal_shift
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        boss["id"],
                        boss["name"],
                        boss["rarity"],
                        boss["xp_rarity"],
                        boss["base_id"],
                        json.dumps(boss["ingredient_ids"]),
                        boss["description"],
                        boss["is_boss"],
                        now,
                        sig,
                        bmeta.get("architecture", "boss_blend"),
                        int(bmeta.get("has_base", 1)),
                        bmeta.get("prep_method", "infusao"),
                        int(bmeta.get("water_ml", 250)),
                        int(bmeta.get("temp_c", 95)),
                        int(bmeta.get("decoction_sec", 0)),
                        int(bmeta.get("steep_sec", 300)),
                        bmeta.get("ideal_shift", ""),
                    ),
                )
                # Backfill de assinatura e preparo nos Boss Blends existentes
                conn.execute(
                    """
                    UPDATE tea_custom_blends
                    SET canonical_signature = CASE WHEN canonical_signature = '' THEN ? ELSE canonical_signature END,
                        architecture = CASE WHEN is_boss = 1 THEN 'boss_blend' ELSE architecture END,
                        prep_method = CASE WHEN prep_method = 'infusao' AND ? != 'infusao' THEN ? ELSE prep_method END,
                        temp_c = CASE WHEN temp_c = 95 AND ? != 95 THEN ? ELSE temp_c END,
                        decoction_sec = CASE WHEN decoction_sec = 0 AND ? > 0 THEN ? ELSE decoction_sec END,
                        steep_sec = CASE WHEN steep_sec = 300 AND ? != 300 THEN ? ELSE steep_sec END,
                        ideal_shift = CASE WHEN ideal_shift = '' THEN ? ELSE ideal_shift END
                    WHERE id = ?
                    """,
                    (
                        sig,
                        bmeta.get("prep_method", "infusao"),
                        bmeta.get("prep_method", "infusao"),
                        int(bmeta.get("temp_c", 95)),
                        int(bmeta.get("temp_c", 95)),
                        int(bmeta.get("decoction_sec", 0)),
                        int(bmeta.get("decoction_sec", 0)),
                        int(bmeta.get("steep_sec", 300)),
                        int(bmeta.get("steep_sec", 300)),
                        bmeta.get("ideal_shift", ""),
                        boss["id"],
                    ),
                )

            # Seed dos 5 novos Boss Blends SEM BASE (CHA-L006 a CHA-L010)
            for bf_boss in SEED_BOSS_BLENDS_BASE_FREE:
                ing_ids = [item["ingredient_id"] for item in bf_boss["ingredients"]]
                sig = "|".join(sorted(set(ing_ids)))
                conn.execute(
                    """
                    INSERT OR IGNORE INTO tea_custom_blends (
                        id, name, rarity, xp_rarity, base_id, ingredient_ids_json,
                        description, is_boss, created_at,
                        canonical_signature, subtitle_description, architecture, has_base,
                        ingredients_json, prep_method, water_ml, temp_c,
                        decoction_sec, steep_sec, ideal_shift
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        bf_boss["id"],
                        bf_boss["name"],
                        bf_boss["rarity"],
                        bf_boss["xp_rarity"],
                        bf_boss["base_id"],
                        json.dumps(ing_ids, ensure_ascii=False),
                        bf_boss["description"],
                        bf_boss["is_boss"],
                        now,
                        sig,
                        bf_boss["subtitle_description"],
                        bf_boss["architecture"],
                        bf_boss["has_base"],
                        json.dumps(bf_boss["ingredients"], ensure_ascii=False),
                        bf_boss["prep_method"],
                        bf_boss["water_ml"],
                        bf_boss["temp_c"],
                        bf_boss["decoction_sec"],
                        bf_boss["steep_sec"],
                        bf_boss["ideal_shift"],
                    ),
                )

            # Backfill best_score em tea_blend_logs existentes
            conn.execute(
                "UPDATE tea_blend_logs SET best_score = rating WHERE best_score IS NULL AND rating IS NOT NULL"
            )

            for k, v in MAESTRI_DEFAULT_SETTINGS.items():
                conn.execute(
                    "INSERT OR IGNORE INTO maestri_settings (key, value) VALUES (?, ?)",
                    (k, v),
                )
            # Migra modelos 2.5 aposentados automaticamente para a família 3.x funcional
            conn.execute(
                "UPDATE maestri_settings SET value = 'gemini-3.5-flash-lite' WHERE key = 'gemini_model_fast' AND value IN ('gemini-2.5-flash', 'gemini-2.5-flash-lite', 'gemini-2.0-flash')"
            )
            conn.execute(
                "UPDATE maestri_settings SET value = 'gemini-3.1-flash-lite' WHERE key = 'gemini_model_deep' AND value IN ('gemini-2.5-pro', 'gemini-2.5-flash')"
            )

    def get_settings(self) -> dict[str, str]:
        with self.connect() as conn:
            rows = conn.execute("SELECT key, value FROM maestri_settings").fetchall()
        merged = dict(MAESTRI_DEFAULT_SETTINGS)
        for r in rows:
            merged[r["key"]] = r["value"]
        return merged

    def set_setting(self, key: str, value: str) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO maestri_settings (key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                (key, value),
            )
