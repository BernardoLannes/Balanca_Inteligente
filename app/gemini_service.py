from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import difflib
import hashlib
import itertools
import json
import os
import re
from typing import Any
import unicodedata

import httpx

from app.biometrics import get_biometrics_summary
from app.database import Database
from app.maestri_db import MaestriDB
from app.workouts import get_session, get_weekly_cross_dashboard, list_sessions


GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
DEFAULT_MODEL_FAST = "gemini-3.5-flash-lite"
DEFAULT_MODEL_DEEP = "gemini-3.5-flash-lite"
MODEL_NAME_RE = re.compile(r"^[a-zA-Z0-9._-]{3,80}$")

# Estimativa de preço (USD por 1M tokens: input, output/thinking) para controle de gastos
USD_TO_BRL = 5.80
MODEL_PRICING_USD_PER_1M: dict[str, tuple[float, float]] = {
    "gemini-2.5-flash-lite": (0.10, 0.40),
    "gemini-3.1-flash-lite": (0.25, 1.50),
    "gemini-3.1-flash-lite-preview": (0.25, 1.50),
    "gemini-3.5-flash-lite": (0.25, 1.50),
    "gemini-flash-lite-latest": (0.25, 1.50),
    "gemini-2.5-flash": (0.30, 2.50),
    "gemini-flash-latest": (0.30, 2.50),
    "gemini-3.5-flash": (0.75, 3.75),
    "gemini-3.6-flash": (0.75, 3.75),
    "gemini-3.7-flash": (0.75, 3.75),
    "gemini-3.8-flash": (0.75, 3.75),
    "gemini-4-hydrogen": (1.50, 7.50),
    "gemini-2.5-pro": (1.25, 10.00),
    "gemini-3.1-pro-preview": (2.00, 12.00),
    "gemini-pro-latest": (2.00, 12.00),
    "gemini-4-neon": (3.00, 15.00),
    "gemini-4-carbon": (4.00, 20.00),
}

AVAILABLE_MODELS: list[dict[str, str]] = [
    {
        "id": "gemini-2.5-flash-lite",
        "label": "Gemini 2.5 Flash-Lite — Ultra-econômico (~R$ 0,002/msg)",
        "tier": "fast",
    },
    {
        "id": "gemini-3.5-flash-lite",
        "label": "Gemini 3.5 Flash-Lite — Econômico recomendado (~R$ 0,006/msg)",
        "tier": "fast",
    },
    {
        "id": "gemini-3.1-flash-lite",
        "label": "Gemini 3.1 Flash-Lite — Econômico alternativo (~R$ 0,006/msg)",
        "tier": "fast",
    },
    {
        "id": "gemini-2.5-flash",
        "label": "Gemini 2.5 Flash — Intermediário (~R$ 0,012/msg)",
        "tier": "deep",
    },
    {
        "id": "gemini-3.5-flash",
        "label": "Gemini 3.5 Flash — Mais capaz / custo médio (~R$ 0,025/msg)",
        "tier": "deep",
    },
    {
        "id": "gemini-2.5-pro",
        "label": "Gemini 2.5 Pro — Análise pesada / custo alto (~R$ 0,08+/msg)",
        "tier": "deep",
    },
    {
        "id": "gemini-4-hydrogen",
        "label": "Gemini 4 Hydrogen — Avançado / custo alto (~R$ 0,06+/msg)",
        "tier": "deep",
    },
]

FALLBACK_MODEL_CHAIN: list[str] = [
    "gemini-3.5-flash-lite",
    "gemini-2.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-2.5-flash",
]

# Palavras-chave para ajudar o match de cupons fiscais abreviados (PT-BR)
RECEIPT_KEYWORD_ALIASES: dict[str, tuple[str, list[str]]] = {
    "frango": ("food", ["frango", "peito", "file peito", "sassami", "avicola"]),
    "ovo": ("food", ["ovo", "ovos", "bandeja ovo", "cartela ovo", "granfino ovo"]),
    "leite_po": ("food", ["leite po", "leite em po", "gloria", "ninho", "itambe po"]),
    "feijao": ("food", ["feijao", "carioca", "preto feijao"]),
    "arroz": ("food", ["arroz", "agulhinha", "tipo 1"]),
    "flocao": ("food", ["flocao", "cuscuz", "milho floc"]),
    "repolho": ("food", ["repolho"]),
    "cenoura": ("food", ["cenoura"]),
    "chuchu": ("food", ["chuchu"]),
    "abobrinha": ("food", ["abobrinha", "abob"]),
    "beterraba": ("food", ["beterraba"]),
    "molho": ("food", ["molho salada", "kenko", "granfino"]),
    "banana": ("food", ["banana", "prata", "nanica"]),
    "broto": ("food", ["lentilha", "broto"]),
    "limao": ("food", ["limao", "taiti"]),
    "aveia": ("food", ["aveia", "flocos aveia"]),
    "girassol": ("food", ["girassol", "sem girassol"]),
    "gergelim": ("food", ["gergelim"]),
    "linhaca": ("food", ["linhaca", "far linhaca"]),
    "pts": ("food", ["pts", "proteina soja", "soja texturizada"]),
    "BASE_VERDE": ("tea_jar", ["cha verde", "verde imp"]),
    "BASE_PRETO": ("tea_jar", ["cha preto"]),
    "BASE_MATE": ("tea_jar", ["mate", "cha mate"]),
    "BASE_CAPIM": ("tea_jar", ["capim limao", "capim santo", "cidreira"]),
    "BASE_HORTELA": ("tea_jar", ["hortela", "menta"]),
    "FLOR_CAMOMILA": ("tea_jar", ["camomila"]),
    "FLOR_HIBISCO": ("tea_jar", ["hibisco"]),
    "FLOR_LAVANDA": ("tea_jar", ["lavanda", "alfazema"]),
    "FRUT_MORANGO": ("tea_jar", ["morango desid", "morango"]),
    "FRUT_LARANJA": ("tea_jar", ["laranja desid", "laranja"]),
    "FRUT_LIMAO": ("tea_jar", ["limao desid", "limao rodelas"]),
    "FRUT_COCO": ("tea_jar", ["chips coco", "coco chips", "coco s acucar"]),
    "ESP_CANELA": ("tea_jar", ["canela"]),
    "ESP_CRAVO": ("tea_jar", ["cravo"]),
    "ESP_ANIS": ("tea_jar", ["anis", "estrelado"]),
    "ESP_CARDAMOMO": ("tea_jar", ["cardamomo"]),
    "ESP_GENGIBRE": ("tea_jar", ["gengibre"]),
    "ESP_ERVADOCE": ("tea_jar", ["erva doce"]),
    "ESP_CACAU": ("tea_jar", ["nibs", "cacau"]),
}


def _now_local() -> datetime:
    return datetime.now(timezone.utc).astimezone()


def _now_iso() -> str:
    return _now_local().isoformat(timespec="seconds")


def _today_iso() -> str:
    return _now_local().strftime("%Y-%m-%d")


def _normalize_text(text: str) -> str:
    norm = unicodedata.normalize("NFKD", str(text or ""))
    ascii_str = norm.encode("ascii", "ignore").decode("ascii").lower()
    ascii_str = re.sub(r"[^a-z0-9\s]", " ", ascii_str)
    return re.sub(r"\s+", " ", ascii_str).strip()


# ---------- API Key Security & Config ----------


def mask_api_key(api_key: str | None) -> str:
    """Nunca expõe a chave em texto plano; retorna apenas máscara tipo '...ABCD'."""
    key = (api_key or "").strip()
    if not key:
        return ""
    if len(key) <= 4:
        return "..." + "*" * len(key)
    return f"...{key[-4:]}"


def _resolve_api_key(maestri_db: MaestriDB) -> tuple[str, str]:
    env_key = os.getenv("GEMINI_API_KEY", "").strip()
    if env_key:
        return env_key, "env"
    settings = maestri_db.get_settings()
    db_key = (settings.get("gemini_api_key") or "").strip()
    if db_key:
        return db_key, "settings"
    return "", "none"


def _sanitize_error_message(message: str, api_key: str = "") -> str:
    msg = str(message or "")
    if api_key and api_key in msg:
        msg = msg.replace(api_key, "[REDACTED]")
    msg = re.sub(r"(key=)[^&\s]+", r"\1[REDACTED]", msg)
    return msg


def _validate_model_name(model: str) -> str:
    clean = str(model or "").strip()
    if not clean or not MODEL_NAME_RE.match(clean):
        raise ValueError(f"Nome de modelo Gemini inválido: {model}")
    return clean


def estimate_call_cost(
    model: str,
    prompt_tokens: int,
    output_tokens: int,
    thought_tokens: int = 0,
) -> tuple[float, float]:
    """Estima custo em (USD, BRL) com base na tabela de preços por 1M tokens."""
    low = (model or "").strip().lower()
    in_rate, out_rate = MODEL_PRICING_USD_PER_1M.get(low, (0.75, 3.75))
    if low not in MODEL_PRICING_USD_PER_1M:
        if "flash-lite" in low:
            in_rate, out_rate = (0.25, 1.50)
        elif "flash" in low:
            in_rate, out_rate = (0.50, 3.00)
        elif "pro" in low or "neon" in low or "carbon" in low:
            in_rate, out_rate = (2.00, 12.00)
    billable_out = max(0, int(output_tokens)) + max(0, int(thought_tokens))
    usd = (max(0, int(prompt_tokens)) * in_rate + billable_out * out_rate) / 1_000_000.0
    brl = usd * USD_TO_BRL
    return round(usd, 6), round(brl, 4)


def log_ai_usage(
    maestri_db: MaestriDB,
    *,
    feature: str,
    model: str,
    prompt_tokens: int,
    output_tokens: int,
    thought_tokens: int = 0,
    total_tokens: int = 0,
) -> dict[str, Any]:
    usd, brl = estimate_call_cost(model, prompt_tokens, output_tokens, thought_tokens)
    tot = int(total_tokens) or (int(prompt_tokens) + int(output_tokens) + int(thought_tokens))
    now = _now_iso()
    try:
        with maestri_db.connect() as conn:
            conn.execute(
                """
                INSERT INTO ai_usage_logs (
                    feature, model, prompt_tokens, output_tokens, thought_tokens,
                    total_tokens, est_cost_usd, est_cost_brl, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    feature,
                    model,
                    int(prompt_tokens),
                    int(output_tokens),
                    int(thought_tokens),
                    tot,
                    usd,
                    brl,
                    now,
                ),
            )
    except Exception:
        pass
    return {
        "prompt_tokens": int(prompt_tokens),
        "output_tokens": int(output_tokens),
        "thought_tokens": int(thought_tokens),
        "total_tokens": tot,
        "est_cost_usd": usd,
        "est_cost_brl": brl,
    }


def get_ai_usage_summary(maestri_db: MaestriDB) -> dict[str, Any]:
    """Retorna resumo de chamadas, tokens e estimativa em R$ (hoje e últimos 30 dias)."""
    today = _today_iso()
    try:
        with maestri_db.connect() as conn:
            row_today = conn.execute(
                """
                SELECT COUNT(*) AS calls,
                       COALESCE(SUM(prompt_tokens), 0) AS prompt_tokens,
                       COALESCE(SUM(output_tokens + thought_tokens), 0) AS output_tokens,
                       COALESCE(SUM(total_tokens), 0) AS total_tokens,
                       COALESCE(SUM(est_cost_brl), 0.0) AS est_cost_brl
                FROM ai_usage_logs
                WHERE substr(created_at, 1, 10) = ?
                """,
                (today,),
            ).fetchone()
            row_30d = conn.execute(
                """
                SELECT COUNT(*) AS calls,
                       COALESCE(SUM(prompt_tokens), 0) AS prompt_tokens,
                       COALESCE(SUM(output_tokens + thought_tokens), 0) AS output_tokens,
                       COALESCE(SUM(total_tokens), 0) AS total_tokens,
                       COALESCE(SUM(est_cost_brl), 0.0) AS est_cost_brl
                FROM ai_usage_logs
                WHERE created_at >= datetime('now', '-30 days')
                """,
            ).fetchone()
            by_model = conn.execute(
                """
                SELECT model,
                       COUNT(*) AS calls,
                       COALESCE(SUM(total_tokens), 0) AS total_tokens,
                       COALESCE(SUM(est_cost_brl), 0.0) AS est_cost_brl
                FROM ai_usage_logs
                WHERE created_at >= datetime('now', '-30 days')
                GROUP BY model
                ORDER BY est_cost_brl DESC
                """,
            ).fetchall()
    except Exception:
        return {
            "today": {"calls": 0, "prompt_tokens": 0, "output_tokens": 0, "total_tokens": 0, "est_cost_brl": 0.0},
            "last_30d": {"calls": 0, "prompt_tokens": 0, "output_tokens": 0, "total_tokens": 0, "est_cost_brl": 0.0},
            "by_model": [],
        }

    def _pack(r: Any) -> dict[str, Any]:
        return {
            "calls": int(r["calls"] or 0),
            "prompt_tokens": int(r["prompt_tokens"] or 0),
            "output_tokens": int(r["output_tokens"] or 0),
            "total_tokens": int(r["total_tokens"] or 0),
            "est_cost_brl": round(float(r["est_cost_brl"] or 0.0), 4),
        }

    return {
        "today": _pack(row_today),
        "last_30d": _pack(row_30d),
        "by_model": [
            {
                "model": r["model"],
                "calls": int(r["calls"] or 0),
                "total_tokens": int(r["total_tokens"] or 0),
                "est_cost_brl": round(float(r["est_cost_brl"] or 0.0), 4),
            }
            for r in by_model
        ],
    }


def get_ai_config(maestri_db: MaestriDB) -> dict[str, Any]:
    """Retorna configuração do Co-Piloto IA sem nunca vazar a chave em texto plano."""
    settings = maestri_db.get_settings()
    key, source = _resolve_api_key(maestri_db)
    model_fast = (settings.get("gemini_model_fast") or DEFAULT_MODEL_FAST).strip()
    model_deep = (settings.get("gemini_model_deep") or DEFAULT_MODEL_DEEP).strip()
    try:
        cutoff_hour = int(settings.get("caffeine_cutoff_hour", "16"))
    except Exception:
        cutoff_hour = 16
    cutoff_hour = max(0, min(23, cutoff_hour))

    return {
        "configured": bool(key),
        "key_masked": mask_api_key(key),
        "source": source,
        "model_fast": model_fast,
        "model_deep": model_deep,
        "available_models": AVAILABLE_MODELS,
        "caffeine_cutoff_hour": cutoff_hour,
        "usage": get_ai_usage_summary(maestri_db),
    }


def update_ai_config(maestri_db: MaestriDB, updates: dict[str, Any]) -> dict[str, Any]:
    if "api_key" in updates and updates["api_key"] is not None:
        raw_key = str(updates["api_key"]).strip()
        maestri_db.set_setting("gemini_api_key", raw_key)
    if "model_fast" in updates and updates["model_fast"] is not None:
        maestri_db.set_setting("gemini_model_fast", _validate_model_name(updates["model_fast"]))
    if "model_deep" in updates and updates["model_deep"] is not None:
        maestri_db.set_setting("gemini_model_deep", _validate_model_name(updates["model_deep"]))
    if "caffeine_cutoff_hour" in updates and updates["caffeine_cutoff_hour"] is not None:
        h = int(updates["caffeine_cutoff_hour"])
        if not (0 <= h <= 23):
            raise ValueError("caffeine_cutoff_hour deve estar entre 0 e 23.")
        maestri_db.set_setting("caffeine_cutoff_hour", str(h))
    return get_ai_config(maestri_db)


# ---------- Pure Parseable / Testable Helpers ----------


def parse_gemini_json_response(raw_payload: dict[str, Any] | str) -> Any:
    """
    Função pura para extrair e parsear JSON de respostas REST da Gemini API
    (suporta payload completo `candidates[0].content.parts`, blocos markdown ```json```, ou string JSON direta).
    """
    if isinstance(raw_payload, str):
        text = raw_payload.strip()
    elif isinstance(raw_payload, dict):
        if "error" in raw_payload and "candidates" not in raw_payload:
            err = raw_payload["error"]
            detail = err.get("message") if isinstance(err, dict) else str(err)
            raise ValueError(f"Erro da API Gemini: {detail}")

        candidates = raw_payload.get("candidates")
        if not candidates or not isinstance(candidates, list):
            raise ValueError("Resposta Gemini sem candidatos válidos.")

        first = candidates[0] or {}
        finish_reason = first.get("finishReason")
        content = first.get("content") or {}
        parts = content.get("parts") or []
        text_chunks = [str(p.get("text", "")) for p in parts if isinstance(p, dict) and p.get("text") is not None]
        text = "".join(text_chunks).strip()
        if not text:
            raise ValueError(f"Resposta Gemini vazia (finishReason={finish_reason}).")
    else:
        raise ValueError("Formato de resposta Gemini inválido.")

    # Remove cercas markdown ```json ... ``` se presentes
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", text, flags=re.IGNORECASE)
    if fence_match:
        text = fence_match.group(1).strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # Tenta extrair o primeiro objeto ou array JSON balanceado
        obj_start = text.find("{")
        obj_end = text.rfind("}")
        arr_start = text.find("[")
        arr_end = text.rfind("]")

        candidates_slices: list[str] = []
        if obj_start != -1 and obj_end > obj_start:
            candidates_slices.append(text[obj_start : obj_end + 1])
        if arr_start != -1 and arr_end > arr_start:
            candidates_slices.append(text[arr_start : arr_end + 1])

        for candidate_str in candidates_slices:
            try:
                return json.loads(candidate_str)
            except json.JSONDecodeError:
                continue

        raise ValueError("Não foi possível decodificar JSON estruturado da resposta Gemini.")


def _score_text_match(query_norm: str, target_norm: str, alias_phrases: list[str] | None = None) -> float:
    if not query_norm or not target_norm:
        return 0.0
    if query_norm == target_norm:
        return 1.0

    q_tokens = set(query_norm.split())
    t_tokens = set(target_norm.split())
    stop = {"de", "da", "do", "em", "com", "sem", "c", "s", "para", "un", "kg", "gr", "g"}
    q_sig = {t for t in q_tokens if t not in stop and len(t) > 1} or q_tokens
    t_sig = {t for t in t_tokens if t not in stop and len(t) > 1} or t_tokens

    # Substring direta
    score = difflib.SequenceMatcher(None, query_norm, target_norm).ratio()
    if target_norm in query_norm or query_norm in target_norm:
        score = max(score, 0.84)

    # Sobreposição de tokens significativos
    if q_sig and t_sig:
        overlap = len(q_sig & t_sig)
        if overlap > 0:
            precision = overlap / len(q_sig)
            recall = overlap / len(t_sig)
            f1 = (2.0 * precision * recall) / (precision + recall)
            score = max(score, 0.45 + 0.50 * f1)

    # Aliases específicos de cupom fiscal
    if alias_phrases:
        for phrase in alias_phrases:
            p_norm = _normalize_text(phrase)
            if not p_norm:
                continue
            if p_norm in query_norm:
                # Match forte de frase-chave; penaliza levemente termos curtos de 1 palavra ambíguos
                boost = 0.90 if " " in p_norm or len(p_norm) >= 6 else 0.82
                score = max(score, boost)
            else:
                p_tokens = set(p_norm.split())
                if p_tokens and p_tokens.issubset(q_tokens):
                    score = max(score, 0.86)

    return round(min(1.0, score), 2)


def match_receipt_items(
    extracted_items: list[dict[str, Any]],
    foods: list[dict[str, Any]],
    tea_jars: list[dict[str, Any]],
    min_confidence: float = 0.48,
) -> list[dict[str, Any]]:
    """
    Função pura para cruzar itens extraídos de cupom fiscal contra `foods` e `tea_jars`.
    Retorna lista normalizada com `match_type` ('food' | 'tea_jar' | 'none'), `match_id`, `match_name` e `confidence`.
    """
    catalog: list[dict[str, Any]] = []
    for f in foods:
        fid = str(f.get("id") or "")
        alias_info = RECEIPT_KEYWORD_ALIASES.get(fid)
        aliases = alias_info[1] if (alias_info and alias_info[0] == "food") else []
        catalog.append(
            {
                "match_type": "food",
                "match_id": fid,
                "match_name": str(f.get("name") or fid),
                "norm_name": _normalize_text(str(f.get("name") or "")),
                "norm_id": _normalize_text(fid.replace("_", " ")),
                "aliases": aliases,
            }
        )
    for j in tea_jars:
        jid = str(j.get("id") or "")
        alias_info = RECEIPT_KEYWORD_ALIASES.get(jid)
        aliases = alias_info[1] if (alias_info and alias_info[0] == "tea_jar") else []
        catalog.append(
            {
                "match_type": "tea_jar",
                "match_id": jid,
                "match_name": str(j.get("name") or jid),
                "norm_name": _normalize_text(str(j.get("name") or "")),
                "norm_id": _normalize_text(jid.replace("_", " ")),
                "aliases": aliases,
            }
        )

    matched: list[dict[str, Any]] = []
    for item in extracted_items:
        raw_name = str(item.get("raw_name") or item.get("name") or "").strip()
        q_norm = _normalize_text(raw_name)

        qty = item.get("qty")
        try:
            qty_val = round(float(qty), 3) if qty is not None else 1.0
        except Exception:
            qty_val = 1.0

        unit = str(item.get("unit") or "un").strip().lower()
        unit_price = item.get("unit_price")
        total_price = item.get("total_price")
        try:
            unit_price_val = round(float(unit_price), 2) if unit_price is not None else None
        except Exception:
            unit_price_val = None
        try:
            total_price_val = round(float(total_price), 2) if total_price is not None else None
        except Exception:
            total_price_val = None

        if unit_price_val is None and total_price_val is not None and qty_val > 0:
            unit_price_val = round(total_price_val / qty_val, 2)
        if total_price_val is None and unit_price_val is not None and qty_val > 0:
            total_price_val = round(unit_price_val * qty_val, 2)

        best_entry: dict[str, Any] | None = None
        best_score = 0.0

        for entry in catalog:
            sc_name = _score_text_match(q_norm, entry["norm_name"], entry["aliases"])
            sc_id = _score_text_match(q_norm, entry["norm_id"])
            sc = max(sc_name, sc_id)

            # Desempate: se o cupom mencionar explicitamente "cha", "desid", "flor", "grao", favorece tea_jar
            is_tea_hint = any(tok in q_norm for tok in ("cha", "desid", "flor", "rodela", "nibs", "grao"))
            if is_tea_hint and entry["match_type"] == "tea_jar" and sc >= 0.45:
                sc = min(1.0, round(sc + 0.08, 2))
            elif not is_tea_hint and "limao" in q_norm and entry["match_id"] == "limao":
                sc = min(1.0, round(sc + 0.06, 2))

            if sc > best_score:
                best_score = sc
                best_entry = entry

        if best_entry and best_score >= min_confidence:
            m_type = best_entry["match_type"]
            m_id = best_entry["match_id"]
            m_name = best_entry["match_name"]
            conf = round(best_score, 2)
        else:
            m_type = "none"
            m_id = None
            m_name = None
            conf = round(best_score, 2)

        matched.append(
            {
                "raw_name": raw_name,
                "qty": qty_val,
                "unit": unit,
                "unit_price": unit_price_val,
                "total_price": total_price_val,
                "match_type": m_type,
                "match_id": m_id,
                "match_name": m_name,
                "confidence": conf,
            }
        )

    return matched


# ---------- SQLite Cache (`ai_cache`) ----------


def compute_cache_key(
    feature: str,
    context_obj: Any,
    cache_date: str | None = None,
    model: str = "",
) -> tuple[str, str]:
    date_str = cache_date or _today_iso()
    canonical = json.dumps(context_obj, sort_keys=True, ensure_ascii=False, default=str)
    digest = hashlib.sha256(f"{feature}|{date_str}|{model}|{canonical}".encode("utf-8")).hexdigest()
    return f"{feature}:{date_str}:{digest[:24]}", date_str


def get_cached_ai_response(maestri_db: MaestriDB, cache_key: str) -> dict[str, Any] | None:
    with maestri_db.connect() as conn:
        row = conn.execute(
            "SELECT response_json, model_used, created_at FROM ai_cache WHERE cache_key = ?",
            (cache_key,),
        ).fetchone()
    if not row:
        return None
    try:
        data = json.loads(row["response_json"])
    except Exception:
        return None
    return {
        "data": data,
        "model_used": row["model_used"],
        "created_at": row["created_at"],
    }


def save_cached_ai_response(
    maestri_db: MaestriDB,
    cache_key: str,
    feature: str,
    cache_date: str,
    response_data: Any,
    model_used: str,
) -> None:
    now = _now_iso()
    payload = json.dumps(response_data, ensure_ascii=False)
    with maestri_db.connect() as conn:
        conn.execute(
            """
            INSERT INTO ai_cache (cache_key, feature, cache_date, response_json, model_used, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(cache_key) DO UPDATE SET
                response_json = excluded.response_json,
                model_used = excluded.model_used,
                created_at = excluded.created_at
            """,
            (cache_key, feature, cache_date, payload, model_used, now),
        )


# ---------- Compact Dynamic User Context ----------


def _compute_nutrition_snapshot(maestri_db: MaestriDB, bio_summary: dict[str, Any]) -> dict[str, Any]:
    """Calcula resumo compacto de dieta, metas, custo diário e micros em atenção direto do SQLite."""
    metrics = bio_summary.get("metrics") or {}
    active_w = float(metrics.get("active_weight_kg") or 77.75)
    active_mode = metrics.get("active_diet_mode") or {}
    target_kcal = float(metrics.get("target_kcal") or 2000.0)
    target_protein = round(active_w * float(active_mode.get("protein_g_per_kg") or 2.0), 1)
    target_fat = round(active_w * float(active_mode.get("fat_g_per_kg") or 0.75), 1)
    target_carbs = round(max(50.0, (target_kcal - target_protein * 4.0 - target_fat * 9.0) / 4.0), 1)
    target_fiber = round(14.0 * (target_kcal / 1000.0), 1)

    today = _today_iso()
    with maestri_db.connect() as conn:
        food_rows = conn.execute("SELECT * FROM foods").fetchall()
        foods_map = {r["id"]: dict(r) for r in food_rows}
        plan_rows = conn.execute(
            "SELECT * FROM meal_plan_items WHERE enabled = 1 ORDER BY sort_order ASC, id ASC"
        ).fetchall()
        micro_rows = conn.execute("SELECT * FROM micronutrient_targets ORDER BY sort_order ASC").fetchall()
        today_logs = conn.execute(
            "SELECT meal_key, completed, swapped_pts FROM daily_meal_logs WHERE log_date = ?",
            (today,),
        ).fetchall()

    today_log_map = {r["meal_key"]: dict(r) for r in today_logs}

    # Calcula totais planejados e custo diário
    totals = {"kcal": 0.0, "protein": 0.0, "carbs": 0.0, "fat": 0.0, "fiber": 0.0, "cost_daily": 0.0}
    micro_totals: dict[str, float] = {r["key"]: 0.0 for r in micro_rows}
    base_meal_keys: set[str] = set()

    for item in plan_rows:
        f = foods_map.get(item["food_id"])
        if not f:
            continue
        if not item["is_extra"]:
            base_meal_keys.add(item["meal_key"])
        qty = float(item["base_qty"])
        if item["qty_unit"] == "un":
            ready_g = qty * float(f.get("unit_weight_g") or 50.0)
        else:
            ready_g = qty
        factor_100g = ready_g / 100.0

        totals["kcal"] += float(f["kcal"]) * factor_100g
        totals["protein"] += float(f["protein"]) * factor_100g
        totals["carbs"] += float(f["carbs"]) * factor_100g
        totals["fat"] += float(f["fat"]) * factor_100g
        totals["fiber"] += float(f["fiber"]) * factor_100g

        # Custo diário aproximado considerando yield_factor
        yf = max(0.1, float(f.get("yield_factor") or 1.0))
        if f["unit"] == "un":
            units_bought = ready_g / max(1.0, float(f.get("unit_weight_g") or 50.0))
            totals["cost_daily"] += units_bought * float(f["price"])
        else:
            raw_kg = (ready_g / yf) / 1000.0
            totals["cost_daily"] += raw_kg * float(f["price"])

        for mk in micro_totals:
            micro_totals[mk] += float(f.get(mk) or 0.0) * factor_100g

    micros_attention: list[dict[str, Any]] = []
    for mt in micro_rows:
        key = mt["key"]
        target_val = round(active_w * float(mt["factor_per_kg"]), 2)
        consumed_val = round(micro_totals.get(key, 0.0), 2)
        pct = round((consumed_val / target_val) * 100.0, 1) if target_val > 0 else 100.0
        if pct < 75.0:
            micros_attention.append(
                {
                    "key": key,
                    "name": mt["name"],
                    "unit": mt["unit"],
                    "consumed": consumed_val,
                    "target": target_val,
                    "pct": pct,
                    "deficit": round(max(0.0, target_val - consumed_val), 2),
                }
            )

    completed_today = sum(1 for k in base_meal_keys if today_log_map.get(k, {}).get("completed"))
    total_base_meals = max(1, len(base_meal_keys))

    return {
        "active_mode": {
            "id": active_mode.get("id"),
            "name": active_mode.get("name"),
            "cal_adjust_pct": active_mode.get("cal_adjust_pct"),
            "protein_g_per_kg": active_mode.get("protein_g_per_kg"),
            "fat_g_per_kg": active_mode.get("fat_g_per_kg"),
        },
        "targets": {
            "kcal": round(target_kcal, 1),
            "protein": target_protein,
            "carbs": target_carbs,
            "fat": target_fat,
            "fiber": target_fiber,
        },
        "planned_totals": {k: round(v, 2) for k, v in totals.items()},
        "today_meals_completed": completed_today,
        "today_meals_total": total_base_meals,
        "all_meals_done_today": completed_today >= total_base_meals,
        "micros_attention": micros_attention,
    }


def _compute_chadex_snapshot(maestri_db: MaestriDB, caffeine_cutoff_hour: int, current_hour: int) -> dict[str, Any]:
    caffeine_cutoff_active = current_hour >= caffeine_cutoff_hour
    with maestri_db.connect() as conn:
        jar_rows = conn.execute("SELECT * FROM tea_jars ORDER BY group_type ASC, name ASC").fetchall()
        custom_rows = conn.execute("SELECT * FROM tea_custom_blends").fetchall()
        log_rows = conn.execute("SELECT * FROM tea_blend_logs ORDER BY rating DESC, times_drunk DESC").fetchall()

    jars_in_stock: list[dict[str, Any]] = []
    jars_low_stock: list[dict[str, Any]] = []
    jar_map: dict[str, dict[str, Any]] = {}

    for r in jar_rows:
        d = dict(r)
        remaining = round(max(0.0, float(d["bought_g"]) - float(d["consumed_g"])), 2)
        d["remaining_g"] = remaining
        jar_map[d["id"]] = d
        if remaining > 0:
            jars_in_stock.append(
                {
                    "id": d["id"],
                    "name": d["name"],
                    "group_type": d["group_type"],
                    "caffeine": d["caffeine"],
                    "remaining_g": remaining,
                    "temp_c": d["temp_c"],
                    "steep_min": d["steep_min"],
                }
            )
            if remaining <= 10.0:
                jars_low_stock.append({"id": d["id"], "name": d["name"], "remaining_g": remaining})

    unlocked_ids = {r["blend_id"] for r in log_rows}
    hall_of_fame = [
        {
            "blend_id": r["blend_id"],
            "rating": r["rating"],
            "mode": r["mode"],
            "times_drunk": r["times_drunk"],
            "notes": r["notes"],
        }
        for r in log_rows
        if r["rating"] is not None and float(r["rating"]) >= 8.5
    ][:10]

    # Gera amostra de blends bloqueados elegíveis (em estoque e respeitando corte de cafeína)
    def _is_caffeine_allowed(jar: dict[str, Any]) -> bool:
        if not caffeine_cutoff_active:
            return True
        return str(jar.get("caffeine") or "Zero").strip().lower() == "zero"

    locked_candidates: list[dict[str, Any]] = []
    # Boss blends bloqueados primeiro
    for cb in custom_rows:
        bid = cb["id"]
        if bid in unlocked_ids:
            continue
        try:
            ing_ids = json.loads(cb["ingredient_ids_json"])
        except Exception:
            ing_ids = []
        if not ing_ids:
            continue
        if all(iid in jar_map and jar_map[iid]["remaining_g"] > 0 and _is_caffeine_allowed(jar_map[iid]) for iid in ing_ids):
            temps = [int(jar_map[iid]["temp_c"]) for iid in ing_ids]
            steeps = [int(jar_map[iid]["steep_min"]) for iid in ing_ids]
            locked_candidates.append(
                {
                    "blend_id": bid,
                    "name": cb["name"],
                    "base_id": cb["base_id"],
                    "ingredient_ids": ing_ids,
                    "temp_c": min(temps),
                    "steep_min": max(steeps),
                    "rarity": cb["rarity"],
                }
            )

    # Tenta usar o catálogo real CHA-0001..CHA-1040 do ChaDex (com fallback standalone se indisponível)
    static_catalog: list[dict[str, Any]] | None = None
    try:
        from app.chadex import STATIC_CATALOG as _CHADEX_CATALOG  # type: ignore[import-not-found]
        static_catalog = _CHADEX_CATALOG
    except Exception:
        static_catalog = None

    if static_catalog:
        ranked_catalog = sorted(
            static_catalog,
            key=lambda b: (int(b.get("sommelier_affinity") or 0), len(b.get("ingredient_ids") or [])),
            reverse=True,
        )
        for b in ranked_catalog:
            bid = b["id"]
            if bid in unlocked_ids:
                continue
            ing_ids = b.get("ingredient_ids") or []
            if len(ing_ids) < 2:
                continue
            if all(
                iid in jar_map
                and jar_map[iid]["remaining_g"] >= float(jar_map[iid].get("dose_g") or 0.15)
                and _is_caffeine_allowed(jar_map[iid])
                for iid in ing_ids
            ):
                temps = [int(jar_map[iid]["temp_c"]) for iid in ing_ids]
                steeps = [int(jar_map[iid]["steep_min"]) for iid in ing_ids]
                locked_candidates.append(
                    {
                        "blend_id": bid,
                        "name": b["name"],
                        "base_id": b["base_id"],
                        "ingredient_ids": ing_ids,
                        "temp_c": min(temps),
                        "steep_min": max(steeps),
                        "rarity": b["rarity"],
                    }
                )
                if len(locked_candidates) >= 24:
                    break
    else:
        eligible_bases = [
            j for j in jar_map.values()
            if j["remaining_g"] >= float(j.get("base_dose_g") or j.get("dose_g") or 1.0)
            and "Base" in j["group_type"]
            and _is_caffeine_allowed(j)
        ]
        eligible_complements = [
            j for j in jar_map.values()
            if j["remaining_g"] >= float(j.get("dose_g") or 0.15)
            and _is_caffeine_allowed(j)
        ]

        for base in eligible_bases:
            comps = [c for c in eligible_complements if c["id"] != base["id"]]
            for comp in comps[:6]:
                bid = f"{base['id']}+{comp['id']}"
                if bid in unlocked_ids:
                    continue
                locked_candidates.append(
                    {
                        "blend_id": bid,
                        "name": f"{base['name']} + {comp['name']}",
                        "base_id": base["id"],
                        "ingredient_ids": [base["id"], comp["id"]],
                        "temp_c": min(int(base["temp_c"]), int(comp["temp_c"])),
                        "steep_min": max(int(base["steep_min"]), int(comp["steep_min"])),
                        "rarity": "Incomum",
                    }
                )
                if len(locked_candidates) >= 24:
                    break
            if len(locked_candidates) >= 24:
                break

        if len(locked_candidates) < 12:
            for base in eligible_bases[:3]:
                comps = [c for c in eligible_complements if c["id"] != base["id"]][:5]
                for c1, c2 in itertools.combinations(comps, 2):
                    bid = f"{base['id']}+{c1['id']}+{c2['id']}"
                    if bid in unlocked_ids:
                        continue
                    locked_candidates.append(
                        {
                            "blend_id": bid,
                            "name": f"{base['name']} + {c1['name']} + {c2['name']}",
                            "base_id": base["id"],
                            "ingredient_ids": [base["id"], c1["id"], c2["id"]],
                            "temp_c": min(int(base["temp_c"]), int(c1["temp_c"]), int(c2["temp_c"])),
                            "steep_min": max(int(base["steep_min"]), int(c1["steep_min"]), int(c2["steep_min"])),
                            "rarity": "Raro",
                        }
                    )
                    if len(locked_candidates) >= 24:
                        break

    return {
        "caffeine_cutoff_hour": caffeine_cutoff_hour,
        "caffeine_cutoff_active": caffeine_cutoff_active,
        "jars_in_stock_count": len(jars_in_stock),
        "jars_in_stock": jars_in_stock,
        "jars_low_stock": jars_low_stock,
        "hall_of_fame": hall_of_fame,
        "unlocked_count": len(unlocked_ids),
        "locked_candidates": locked_candidates[:20],
    }


def build_maestri_context(
    base_db: Database,
    maestri_db: MaestriDB,
    *,
    include_chadex: bool = True,
    include_chadex_candidates: bool = True,
) -> dict[str, Any]:
    """
    Constrói contexto dinâmico compacto do usuário para o Co-Piloto IA:
    peso 7d/EMA, tendência, modo dieta, metas/consumo, micros em atenção,
    último treino P/E, hora atual e (opcionalmente) estoque de chás.
    """
    now = _now_local()
    settings = maestri_db.get_settings()
    try:
        cutoff_hour = max(0, min(23, int(settings.get("caffeine_cutoff_hour", "16"))))
    except Exception:
        cutoff_hour = 16

    bio = get_biometrics_summary(base_db, maestri_db)
    metrics = bio.get("metrics") or {}
    weight_info = bio.get("weight") or {}
    candidates = weight_info.get("candidates") or {}

    nutrition = _compute_nutrition_snapshot(maestri_db, bio)
    weekly = get_weekly_cross_dashboard(base_db, maestri_db)
    recent_sessions = list_sessions(maestri_db, limit=3)
    latest_session = None
    if recent_sessions:
        s0 = recent_sessions[0]
        latest_session = {
            "id": s0["id"],
            "date": s0["session_date"],
            "modality": s0["modality"],
            "title": s0["title"],
            "duration_min": s0["duration_min"],
            "distance_km": s0.get("distance_km"),
            "pace_label": s0.get("pace_label"),
            "avg_rpe_p": s0.get("avg_rpe_p"),
            "avg_exec_e": s0.get("avg_exec_e"),
            "has_real_progression": s0["session_mastery"]["has_real_progression"],
            "has_technical_alert": s0["session_mastery"]["has_technical_alert"],
        }

    chadex: dict[str, Any] = {
        "caffeine_cutoff_hour": cutoff_hour,
        "caffeine_cutoff_active": now.hour >= cutoff_hour,
    }
    if include_chadex:
        chadex = _compute_chadex_snapshot(maestri_db, cutoff_hour, now.hour)
        if not include_chadex_candidates:
            chadex.pop("locked_candidates", None)

    return {
        "current_time_iso": now.isoformat(timespec="seconds"),
        "current_date": now.strftime("%Y-%m-%d"),
        "current_hour": now.hour,
        "caffeine_cutoff_hour": cutoff_hour,
        "caffeine_cutoff_active": now.hour >= cutoff_hour,
        "biometrics": {
            "active_weight_kg": metrics.get("active_weight_kg"),
            "weight_7d_kg": candidates.get("norm_7d"),
            "weight_ema_kg": candidates.get("ema_02"),
            "weight_weekly_delta_kg": weight_info.get("scale_weekly_delta_kg"),
            "target_weight_kg": bio.get("profile", {}).get("target_weight_kg"),
            "remaining_to_target_kg": metrics.get("remaining_to_target_kg"),
            "goal_title": bio.get("profile", {}).get("goal_title"),
            "goal_deadline": bio.get("profile", {}).get("goal_deadline"),
            "days_to_deadline": metrics.get("days_to_deadline"),
            "tmb_kcal": metrics.get("tmb_kcal"),
            "get_kcal": metrics.get("get_kcal"),
            "water_target_l": metrics.get("water_target_l"),
            "water_today_ml": metrics.get("water_today_ml"),
        },
        "nutrition": nutrition,
        "workouts": {
            "latest_session": latest_session,
            "weekly": {
                "workouts_7d": weekly["workouts_7d"],
                "workouts_by_modality": weekly["workouts_by_modality"],
                "streak_weeks": weekly["streak_weeks"],
                "rain_rescheduled_count": weekly["rain_rescheduled_count"],
                "diet_adherence_7d_pct": weekly["diet_adherence_7d_pct"],
                "real_progressions_count": len(weekly["real_progressions"]),
                "technical_alerts_count": len(weekly["technical_alerts"]),
                "real_progressions": weekly["real_progressions"][:5],
                "technical_alerts": weekly["technical_alerts"][:5],
            },
        },
        "chadex": chadex,
    }


# ---------- Gemini Async REST Transport ----------


class _GeminiHTTPError(RuntimeError):
    def __init__(self, status_code: int, message: str, raw_status: str = "") -> None:
        super().__init__(message)
        self.status_code = status_code
        self.raw_status = raw_status


def _format_friendly_gemini_error(status_code: int, raw_text: str, api_key: str = "") -> tuple[str, str]:
    api_status = ""
    api_msg = ""
    try:
        parsed = json.loads(raw_text)
        err = parsed.get("error") if isinstance(parsed, dict) else None
        if isinstance(err, dict):
            api_status = str(err.get("status") or "")
            api_msg = str(err.get("message") or "")
    except Exception:
        api_msg = raw_text[:220]

    api_msg = _sanitize_error_message(api_msg, api_key)

    if status_code == 503 or api_status == "UNAVAILABLE":
        return (
            "Pico temporário de demanda nos servidores do Gemini (HTTP 503). Tente novamente em alguns segundos.",
            api_status or "UNAVAILABLE",
        )
    if status_code == 429 or api_status == "RESOURCE_EXHAUSTED":
        return (
            "Limite temporário de requisições da chave Gemini atingido (HTTP 429). Aguarde um instante e tente novamente.",
            api_status or "RESOURCE_EXHAUSTED",
        )
    if status_code in (401, 403):
        return (
            "Chave Gemini inválida ou sem permissão para este modelo (HTTP 403). Revise sua chave na aba Quíron AI.",
            api_status or "PERMISSION_DENIED",
        )
    if status_code == 404:
        return (
            f"Modelo não disponível para esta conta (HTTP 404). {api_msg[:140]}",
            api_status or "NOT_FOUND",
        )
    return (f"Erro HTTP {status_code} na API Gemini: {api_msg[:160]}", api_status)


def _rewrite_fallback_for_configured_outage(data: Any) -> Any:
    """Ajusta dicas genéricas de 'configure a chave' quando a chave já está configurada mas a API oscilou."""
    if isinstance(data, dict):
        out: dict[str, Any] = {}
        for k, v in data.items():
            if isinstance(v, str) and "configure a chave gemini" in v.lower():
                out[k] = "Chave Gemini ativa, mas houve oscilação temporária na API — clique em 'Tentar novamente' em alguns segundos."
            else:
                out[k] = _rewrite_fallback_for_configured_outage(v)
        return out
    if isinstance(data, list):
        return [_rewrite_fallback_for_configured_outage(x) for x in data]
    return data


def _default_thinking_budget(model: str, explicit_budget: int | None) -> int | None:
    """
    Controla thinking tokens (cobrados como output tokens caros!).
    Por padrão desativa thinking (0) nos modelos Flash/Lite para economizar 70–85% em custo.
    """
    if explicit_budget is not None:
        return max(0, int(explicit_budget))
    low = (model or "").strip().lower()
    if "pro" in low or "gemini-4" in low:
        return 256
    return 0


async def _call_gemini_structured_with_usage(
    *,
    api_key: str,
    model: str,
    contents: list[dict[str, Any]],
    response_schema: dict[str, Any],
    system_prompt: str,
    temperature: float = 0.25,
    timeout_sec: float = 35.0,
    max_output_tokens: int = 1600,
    thinking_budget: int | None = None,
) -> tuple[Any, dict[str, int]]:
    url = f"{GEMINI_API_BASE}/{model}:generateContent"
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
    }
    gen_cfg: dict[str, Any] = {
        "responseMimeType": "application/json",
        "responseSchema": response_schema,
        "temperature": temperature,
        "maxOutputTokens": max(256, min(4096, int(max_output_tokens))),
    }
    tb = _default_thinking_budget(model, thinking_budget)
    if tb is not None:
        gen_cfg["thinkingConfig"] = {"thinkingBudget": tb}

    body: dict[str, Any] = {
        "contents": contents,
        "generationConfig": gen_cfg,
    }
    if system_prompt:
        body["systemInstruction"] = {"parts": [{"text": system_prompt}]}

    async with httpx.AsyncClient(timeout=timeout_sec) as client:
        resp = await client.post(url, headers=headers, json=body)
        # Se um modelo não aceitar thinkingConfig/thinkingBudget (HTTP 400), tenta novamente sem ele
        if resp.status_code == 400 and "thinkingConfig" in gen_cfg and "thinking" in resp.text.lower():
            gen_cfg.pop("thinkingConfig", None)
            resp = await client.post(url, headers=headers, json=body)
        if resp.status_code >= 400:
            friendly, raw_status = _format_friendly_gemini_error(resp.status_code, resp.text, api_key)
            raise _GeminiHTTPError(resp.status_code, friendly, raw_status)
        raw_json = resp.json()

    usage_raw = raw_json.get("usageMetadata") if isinstance(raw_json, dict) else {}
    usage_raw = usage_raw if isinstance(usage_raw, dict) else {}
    usage = {
        "prompt_tokens": int(usage_raw.get("promptTokenCount") or 0),
        "output_tokens": int(usage_raw.get("candidatesTokenCount") or 0),
        "thought_tokens": int(usage_raw.get("thoughtsTokenCount") or 0),
        "total_tokens": int(usage_raw.get("totalTokenCount") or 0),
    }
    return parse_gemini_json_response(raw_json), usage


async def _call_gemini_structured(
    *,
    api_key: str,
    model: str,
    contents: list[dict[str, Any]],
    response_schema: dict[str, Any],
    system_prompt: str,
    temperature: float = 0.25,
    timeout_sec: float = 35.0,
    max_output_tokens: int = 1600,
    thinking_budget: int | None = None,
) -> Any:
    parsed, _usage = await _call_gemini_structured_with_usage(
        api_key=api_key,
        model=model,
        contents=contents,
        response_schema=response_schema,
        system_prompt=system_prompt,
        temperature=temperature,
        timeout_sec=timeout_sec,
        max_output_tokens=max_output_tokens,
        thinking_budget=thinking_budget,
    )
    return parsed


async def _execute_ai_feature(
    *,
    maestri_db: MaestriDB,
    feature: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    response_schema: dict[str, Any],
    cache_context: Any | None = None,
    use_cache: bool = True,
    force_refresh: bool = False,
    extra_parts: list[dict[str, Any]] | None = None,
    fallback_data: dict[str, Any] | None = None,
    temperature: float = 0.25,
    max_output_tokens: int = 1600,
    thinking_budget: int | None = None,
) -> dict[str, Any]:
    api_key, _source = _resolve_api_key(maestri_db)
    cache_key = ""
    cache_date = _today_iso()

    if use_cache and cache_context is not None:
        cache_key, cache_date = compute_cache_key(feature, cache_context, model=model)
        if not force_refresh:
            cached = get_cached_ai_response(maestri_db, cache_key)
            if cached is not None:
                return {
                    "ok": True,
                    "offline": False,
                    "configured": bool(api_key),
                    "cached": True,
                    "model_used": cached.get("model_used") or model,
                    "cached_at": cached.get("created_at"),
                    "data": cached["data"],
                }

    if not api_key:
        return {
            "ok": False,
            "offline": True,
            "configured": False,
            "cached": False,
            "model_used": None,
            "error": (
                "Chave GEMINI_API_KEY não configurada. O Quíron AI continua 100% funcional offline; "
                "configure sua chave na aba Quíron AI para habilitar respostas generativas."
            ),
            "data": fallback_data or {},
        }

    parts: list[dict[str, Any]] = []
    if extra_parts:
        parts.extend(extra_parts)
    parts.append({"text": user_prompt})
    contents = [{"role": "user", "parts": parts}]

    # Monta fila de tentativa: modelo selecionado (+ 1 retry em 503/429) e modelos econômicos em caso de 503/429/404
    candidates: list[str] = [model]
    for fb_m in FALLBACK_MODEL_CHAIN:
        if fb_m not in candidates:
            candidates.append(fb_m)
    candidates = candidates[:3]

    last_err = "Falha temporária de conexão com o Gemini."
    for idx, cand_model in enumerate(candidates):
        attempts = 2 if idx == 0 else 1
        for attempt in range(attempts):
            try:
                parsed, raw_usage = await _call_gemini_structured_with_usage(
                    api_key=api_key,
                    model=cand_model,
                    contents=contents,
                    response_schema=response_schema,
                    system_prompt=system_prompt,
                    temperature=temperature,
                    max_output_tokens=max_output_tokens,
                    thinking_budget=thinking_budget,
                )
                logged_usage = log_ai_usage(
                    maestri_db,
                    feature=feature,
                    model=cand_model,
                    prompt_tokens=raw_usage["prompt_tokens"],
                    output_tokens=raw_usage["output_tokens"],
                    thought_tokens=raw_usage["thought_tokens"],
                    total_tokens=raw_usage["total_tokens"],
                )
                if use_cache and cache_key:
                    save_cached_ai_response(maestri_db, cache_key, feature, cache_date, parsed, cand_model)
                return {
                    "ok": True,
                    "offline": False,
                    "configured": True,
                    "cached": False,
                    "model_used": cand_model,
                    "fallback_model_used": cand_model != model,
                    "usage": logged_usage,
                    "data": parsed,
                }
            except _GeminiHTTPError as exc:
                last_err = str(exc)
                # Erro de autenticação não melhora tentando outro modelo
                if exc.status_code in (401, 403):
                    break
                if exc.status_code in (503, 429) and attempt + 1 < attempts:
                    await asyncio.sleep(1.2)
                    continue
                if exc.status_code in (503, 429, 404):
                    break
                break
            except Exception as exc:
                last_err = _sanitize_error_message(str(exc), api_key)
                if attempt + 1 < attempts:
                    await asyncio.sleep(0.8)
                    continue
                break
        if "HTTP 403" in last_err or "HTTP 401" in last_err:
            break

    clean_fallback = _rewrite_fallback_for_configured_outage(fallback_data or {})
    return {
        "ok": False,
        "offline": True,
        "configured": True,
        "cached": False,
        "model_used": model,
        "error": f"{last_err} Exibindo orientação local enquanto o serviço estabiliza.",
        "data": clean_fallback,
    }


# ---------- Feature 1: Receipt OCR & 1-Click Apply ----------


RECEIPT_OCR_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "store_name": {"type": "STRING"},
        "receipt_date": {"type": "STRING"},
        "items": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "raw_name": {"type": "STRING"},
                    "qty": {"type": "NUMBER"},
                    "unit": {"type": "STRING"},
                    "unit_price": {"type": "NUMBER"},
                    "total_price": {"type": "NUMBER"},
                },
                "required": ["raw_name", "qty", "unit", "unit_price", "total_price"],
            },
        },
        "notes": {"type": "STRING"},
    },
    "required": ["store_name", "receipt_date", "items", "notes"],
}


def _strip_data_url_prefix(image_base64: str, default_mime: str = "image/jpeg") -> tuple[str, str]:
    raw = (image_base64 or "").strip()
    mime = (default_mime or "image/jpeg").strip()
    if raw.startswith("data:") and "," in raw:
        header, b64 = raw.split(",", 1)
        m = re.match(r"data:([^;]+);base64", header, flags=re.IGNORECASE)
        if m:
            mime = m.group(1)
        return b64.strip(), mime
    return raw, mime


async def analyze_receipt_image(
    base_db: Database,
    maestri_db: MaestriDB,
    image_base64: str,
    mime_type: str = "image/jpeg",
    model: str | None = None,
) -> dict[str, Any]:
    """
    Lê foto de cupom fiscal (multimodal inlineData base64), extrai itens/qtd/preços
    e realiza match automático contra `foods` e `tea_jars`.
    """
    del base_db  # assinatura consistente com os demais endpoints IA
    clean_b64, resolved_mime = _strip_data_url_prefix(image_base64, mime_type)
    if not clean_b64:
        raise ValueError("image_base64 é obrigatório.")

    cfg = get_ai_config(maestri_db)
    use_model = _validate_model_name(model) if model else cfg["model_fast"]

    with maestri_db.connect() as conn:
        foods = [dict(r) for r in conn.execute("SELECT id, name, store, unit, price FROM foods").fetchall()]
        tea_jars = [dict(r) for r in conn.execute("SELECT id, name, group_type, price_per_kg, bought_g FROM tea_jars").fetchall()]

    system_prompt = (
        "Você é um leitor especialista de cupons fiscais brasileiros (NFC-e / supermercado / loja a granel / casa de chás). "
        "Extraia cada item com precisão numérica. Converta vírgulas decimais para ponto. "
        "Em 'unit', normalize para 'kg', 'g' ou 'un'. Em 'unit_price', informe o preço por kg (quando pesável) ou por unidade."
    )
    user_prompt = (
        "Leia esta imagem de cupom fiscal e extraia todos os produtos comprados, quantidade, unidade, preço unitário e valor total. "
        "Retorne estritamente no JSON especificado."
    )

    res = await _execute_ai_feature(
        maestri_db=maestri_db,
        feature="receipt_ocr",
        model=use_model,
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_schema=RECEIPT_OCR_SCHEMA,
        use_cache=False,
        extra_parts=[{"inlineData": {"mimeType": resolved_mime, "data": clean_b64}}],
        fallback_data={"store_name": "", "receipt_date": _today_iso(), "items": [], "notes": "OCR indisponível offline."},
        temperature=0.1,
    )

    data = res.get("data") or {}
    raw_items = data.get("items") or []
    matched_items = match_receipt_items(raw_items, foods, tea_jars)

    matched_foods = sum(1 for x in matched_items if x["match_type"] == "food")
    matched_teas = sum(1 for x in matched_items if x["match_type"] == "tea_jar")
    total_value = round(sum(float(x.get("total_price") or 0.0) for x in matched_items), 2)

    return {
        "ok": res["ok"],
        "offline": res["offline"],
        "configured": res["configured"],
        "model_used": res["model_used"],
        "error": res.get("error"),
        "items": matched_items,
        "summary": {
            "store_name": data.get("store_name") or "",
            "receipt_date": data.get("receipt_date") or _today_iso(),
            "total_items": len(matched_items),
            "matched_foods": matched_foods,
            "matched_teas": matched_teas,
            "unmatched": len(matched_items) - matched_foods - matched_teas,
            "total_value": total_value,
            "notes": data.get("notes") or "",
        },
    }


def apply_receipt_updates(maestri_db: MaestriDB, updates: list[dict[str, Any]]) -> dict[str, Any]:
    """
    Aplica em 1 clique as atualizações de preço e adição de estoque (em gramas)
    em `foods` / `bulk_stock` e `tea_jars`. Funciona 100% offline.
    """
    now = _now_iso()
    updated_foods: list[dict[str, Any]] = []
    updated_tea_jars: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []

    with maestri_db.connect() as conn:
        for upd in updates:
            m_type = str(upd.get("match_type") or "").strip().lower()
            m_id = str(upd.get("match_id") or "").strip()
            price = upd.get("price")
            add_stock_g = upd.get("add_stock_g")

            if not m_id or m_type not in ("food", "tea_jar"):
                skipped.append({"item": upd, "reason": "match_type ou match_id inválido"})
                continue

            if m_type == "food":
                row = conn.execute("SELECT id, name, price FROM foods WHERE id = ?", (m_id,)).fetchone()
                if not row:
                    skipped.append({"item": upd, "reason": f"Alimento {m_id} não encontrado"})
                    continue
                new_price = float(row["price"])
                if price is not None and float(price) > 0:
                    new_price = round(float(price), 4)
                    conn.execute("UPDATE foods SET price = ? WHERE id = ?", (new_price, m_id))

                added_g = 0.0
                if add_stock_g is not None and float(add_stock_g) > 0:
                    added_g = round(float(add_stock_g), 2)
                    conn.execute(
                        """
                        INSERT INTO bulk_stock (food_id, bought_g, updated_at)
                        VALUES (?, ?, ?)
                        ON CONFLICT(food_id) DO UPDATE SET
                            bought_g = bought_g + excluded.bought_g,
                            updated_at = excluded.updated_at
                        """,
                        (m_id, added_g, now),
                    )
                updated_foods.append(
                    {"id": m_id, "name": row["name"], "price": new_price, "added_stock_g": added_g}
                )

            elif m_type == "tea_jar":
                row = conn.execute("SELECT id, name, price_per_kg, bought_g FROM tea_jars WHERE id = ?", (m_id,)).fetchone()
                if not row:
                    skipped.append({"item": upd, "reason": f"Pote de chá {m_id} não encontrado"})
                    continue
                new_price = float(row["price_per_kg"])
                new_bought = float(row["bought_g"])
                if price is not None and float(price) > 0:
                    new_price = round(float(price), 2)
                added_g = 0.0
                if add_stock_g is not None and float(add_stock_g) > 0:
                    added_g = round(float(add_stock_g), 2)
                    new_bought = round(new_bought + added_g, 2)
                conn.execute(
                    "UPDATE tea_jars SET price_per_kg = ?, bought_g = ? WHERE id = ?",
                    (new_price, new_bought, m_id),
                )
                updated_tea_jars.append(
                    {
                        "id": m_id,
                        "name": row["name"],
                        "price_per_kg": new_price,
                        "added_stock_g": added_g,
                        "new_bought_g": new_bought,
                    }
                )

    return {
        "ok": True,
        "applied_count": len(updated_foods) + len(updated_tea_jars),
        "updated_foods": updated_foods,
        "updated_tea_jars": updated_tea_jars,
        "skipped": skipped,
    }


# ---------- Feature 2: Nutrition Swaps, Micros Optimization, Night Hunger ----------


NUTRITION_SWAP_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "original_food": {"type": "STRING"},
        "swaps": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "name": {"type": "STRING"},
                    "portion_g": {"type": "NUMBER"},
                    "estimated_cost_brl": {"type": "NUMBER"},
                    "kcal_diff": {"type": "NUMBER"},
                    "protein_diff": {"type": "NUMBER"},
                    "pros": {"type": "STRING"},
                    "how_to_prepare": {"type": "STRING"},
                },
                "required": ["name", "portion_g", "estimated_cost_brl", "kcal_diff", "protein_diff", "pros", "how_to_prepare"],
            },
        },
        "tip": {"type": "STRING"},
    },
    "required": ["original_food", "swaps", "tip"],
}


async def suggest_nutrition_swap(
    base_db: Database,
    maestri_db: MaestriDB,
    food_id: str,
    reason: str = "",
) -> dict[str, Any]:
    with maestri_db.connect() as conn:
        food_row = conn.execute("SELECT * FROM foods WHERE id = ?", (food_id,)).fetchone()
    if not food_row:
        raise ValueError(f"Alimento não encontrado: {food_id}")
    food = dict(food_row)
    ctx = build_maestri_context(base_db, maestri_db)
    cfg = get_ai_config(maestri_db)

    fallback = {
        "original_food": food["name"],
        "swaps": [
            {
                "name": "PTS Clara Hidratada" if food["protein"] >= 15 else "Arroz / Batata Cozida",
                "portion_g": 100,
                "estimated_cost_brl": 1.5,
                "kcal_diff": 0,
                "protein_diff": 0,
                "pros": "Alternativa econômica compatível com o plano base.",
                "how_to_prepare": "Hidrate/cozinhe e tempere com limão e especiarias.",
            }
        ],
        "tip": "Configure a chave Gemini para receber substituições personalizadas com cálculo fino de custo e macros.",
    }

    system_prompt = (
        "Você é nutricionista esportivo brasileiro focado em custo-benefício (alimentos acessíveis no Brasil, TACO/TBCA) "
        "e aderência a cutting/recomp. Sugira 3 substituições práticas preservando proteína e calorias."
    )
    user_prompt = json.dumps(
        {
            "task": "Sugerir 3 substituições econômicas e práticas para o alimento abaixo.",
            "food": {
                "id": food["id"],
                "name": food["name"],
                "price": food["price"],
                "unit": food["unit"],
                "kcal_100g": food["kcal"],
                "protein_100g": food["protein"],
                "carbs_100g": food["carbs"],
                "fat_100g": food["fat"],
            },
            "reason": reason or "variar cardápio mantendo custo baixo",
            "diet_mode": ctx["nutrition"]["active_mode"],
            "targets": ctx["nutrition"]["targets"],
        },
        ensure_ascii=False,
    )

    return await _execute_ai_feature(
        maestri_db=maestri_db,
        feature="nutrition_swap",
        model=cfg["model_fast"],
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_schema=NUTRITION_SWAP_SCHEMA,
        cache_context={"food_id": food_id, "reason": reason, "mode": ctx["nutrition"]["active_mode"]["id"]},
        fallback_data=fallback,
    )


MICRO_OPTIMIZE_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "deficit_summary": {"type": "STRING"},
        "recommendations": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "nutrient": {"type": "STRING"},
                    "food_suggestion": {"type": "STRING"},
                    "portion": {"type": "STRING"},
                    "estimated_weekly_cost_brl": {"type": "NUMBER"},
                    "synergy_tip": {"type": "STRING"},
                },
                "required": ["nutrient", "food_suggestion", "portion", "estimated_weekly_cost_brl", "synergy_tip"],
            },
        },
        "iron_tannin_note": {"type": "STRING"},
    },
    "required": ["deficit_summary", "recommendations", "iron_tannin_note"],
}


async def optimize_micronutrients(
    base_db: Database,
    maestri_db: MaestriDB,
    force_refresh: bool = False,
) -> dict[str, Any]:
    ctx = build_maestri_context(base_db, maestri_db)
    cfg = get_ai_config(maestri_db)
    micros_att = ctx["nutrition"]["micros_attention"]

    fallback = {
        "deficit_summary": (
            f"{len(micros_att)} micronutriente(s) abaixo de 75% da meta diária vinculada ao peso."
            if micros_att
            else "Todos os 13 micronutrientes estão >= 75% da meta."
        ),
        "recommendations": [
            {
                "nutrient": m["name"],
                "food_suggestion": "Ajuste com exposição solar 15-20min/dia" if m["key"] == "vit_d" else "Reforçar vegetais/sementes da base",
                "portion": "1 porção diária",
                "estimated_weekly_cost_brl": 0.0 if m["key"] == "vit_d" else 5.0,
                "synergy_tip": "Use limão nas refeições principais para potencializar ferro não-heme.",
            }
            for m in micros_att[:4]
        ],
        "iron_tannin_note": "Mantenha chá verde/preto pelo menos 1h longe do almoço/jantar e mantenha o corte de cafeína após 16h.",
    }

    system_prompt = (
        "Você é nutricionista clínico e esportivo no Brasil. Otimize os micronutrientes abaixo de 75% com soluções baratas, "
        "sem estourar o déficit calórico, respeitando interações nutricionais (ex.: Ferro + Vitamina C do limão, taninos de chás, Vitamina D solar)."
    )
    user_prompt = json.dumps(
        {
            "task": "Otimizar micronutrientes em atenção (<75%) com menor impacto calórico e financeiro.",
            "active_weight_kg": ctx["biometrics"]["active_weight_kg"],
            "diet_mode": ctx["nutrition"]["active_mode"],
            "micros_attention": micros_att,
        },
        ensure_ascii=False,
    )

    return await _execute_ai_feature(
        maestri_db=maestri_db,
        feature="micro_optimize",
        model=cfg["model_fast"],
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_schema=MICRO_OPTIMIZE_SCHEMA,
        cache_context={"micros_attention": micros_att, "weight": ctx["biometrics"]["active_weight_kg"]},
        force_refresh=force_refresh,
        fallback_data=fallback,
    )


NIGHT_HUNGER_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "step_1_tea": {
            "type": "OBJECT",
            "properties": {
                "name": {"type": "STRING"},
                "ingredients": {"type": "ARRAY", "items": {"type": "STRING"}},
                "prep_note": {"type": "STRING"},
                "why": {"type": "STRING"},
            },
            "required": ["name", "ingredients", "prep_note", "why"],
        },
        "step_2_emergency_snacks": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "name": {"type": "STRING"},
                    "portion": {"type": "STRING"},
                    "kcal": {"type": "NUMBER"},
                    "protein_g": {"type": "NUMBER"},
                    "impact_on_deficit": {"type": "STRING"},
                },
                "required": ["name", "portion", "kcal", "protein_g", "impact_on_deficit"],
            },
        },
        "coaching_note": {"type": "STRING"},
    },
    "required": ["step_1_tea", "step_2_emergency_snacks", "coaching_note"],
}


async def night_hunger_assistant(
    base_db: Database,
    maestri_db: MaestriDB,
    context_note: str = "",
) -> dict[str, Any]:
    ctx = build_maestri_context(base_db, maestri_db)
    cfg = get_ai_config(maestri_db)
    zero_caf_jars = [
        j for j in ctx["chadex"]["jars_in_stock"]
        if str(j.get("caffeine") or "Zero").strip().lower() == "zero"
    ]

    fallback_tea_ings = [j["name"] for j in zero_caf_jars[:3]] or ["Camomila em Flor", "Canela em Pau"]
    fallback = {
        "step_1_tea": {
            "name": "Infusão Noturna Zero Cafeína",
            "ingredients": fallback_tea_ings,
            "prep_note": "95°C por 5 min (ou 80°C se usar Camomila). Beba devagar antes de decidir comer.",
            "why": "Líquido quente aromático com 0 kcal reduz fome hedônica e protege o sono.",
        },
        "step_2_emergency_snacks": [
            {
                "name": "Ovo cozido com pitada de sal",
                "portion": "2 unidades (~100g)",
                "kcal": 146,
                "protein_g": 13.3,
                "impact_on_deficit": "Baixo impacto (~146 kcal) e alta saciedade proteica.",
            },
            {
                "name": "Salada crocante de repolho + limão",
                "portion": "150 g",
                "kcal": 30,
                "protein_g": 1.5,
                "impact_on_deficit": "Impacto quase nulo, alto volume gástrico.",
            },
        ],
        "coaching_note": "Passo 1: tome o chá zero cafeína e aguarde 15 min. Só avance ao Passo 2 se a fome física persistir.",
    }

    system_prompt = (
        "Você é coach de aderência nutricional. Protocolo anti-fome noturna em 2 passos: "
        "Passo 1 SEMPRE recomenda um chá 100% ZERO cafeína usando os potes disponíveis em estoque do usuário; "
        "Passo 2 traz 2 opções de emergência de baixa caloria e alta saciedade compatíveis com a geladeira do usuário."
    )
    user_prompt = json.dumps(
        {
            "task": "Protocolo anti-fome noturna personalizado.",
            "current_hour": ctx["current_hour"],
            "all_meals_done_today": ctx["nutrition"]["all_meals_done_today"],
            "diet_mode": ctx["nutrition"]["active_mode"],
            "zero_caffeine_jars_in_stock": zero_caf_jars,
            "context_note": context_note or "Vontade de beliscar à noite após o jantar.",
        },
        ensure_ascii=False,
    )

    return await _execute_ai_feature(
        maestri_db=maestri_db,
        feature="night_hunger",
        model=cfg["model_fast"],
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_schema=NIGHT_HUNGER_SCHEMA,
        cache_context={"note": context_note, "all_done": ctx["nutrition"]["all_meals_done_today"], "mode": ctx["nutrition"]["active_mode"]["id"]},
        fallback_data=fallback,
    )


# ---------- Feature 3: Workout Coach (P/E) & Rain Reschedule ----------


WORKOUT_COACH_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "headline": {"type": "STRING"},
        "progression_verdict": {"type": "STRING"},
        "technical_warnings": {"type": "ARRAY", "items": {"type": "STRING"}},
        "next_session_targets": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "exercise": {"type": "STRING"},
                    "target_sets_reps": {"type": "STRING"},
                    "focus_cue": {"type": "STRING"},
                },
                "required": ["exercise", "target_sets_reps", "focus_cue"],
            },
        },
        "recovery_tip": {"type": "STRING"},
    },
    "required": ["headline", "progression_verdict", "technical_warnings", "next_session_targets", "recovery_tip"],
}


async def analyze_workout_session(
    base_db: Database,
    maestri_db: MaestriDB,
    session_id: int,
    force_refresh: bool = False,
) -> dict[str, Any]:
    session = get_session(maestri_db, session_id)
    if not session:
        raise ValueError(f"Sessão de treino não encontrada: {session_id}")

    ctx = build_maestri_context(base_db, maestri_db)
    cfg = get_ai_config(maestri_db)
    sm = session["session_mastery"]

    fallback_warnings = [a["message"] for a in sm["technical_alerts"]]
    fallback = {
        "headline": f"Análise local — {session['title']} ({session['session_date']})",
        "progression_verdict": (
            f"{len(sm['real_progressions'])} progressão(ões) real(is) detectada(s) com E >= 8.0."
            if sm["has_real_progression"]
            else "Sessão registrada; continue priorizando execução E >= 8 antes de aumentar reps."
        ),
        "technical_warnings": fallback_warnings,
        "next_session_targets": [
            {
                "exercise": em["exercise_name"],
                "target_sets_reps": (
                    f"Consolidar {em['max_reps']} reps com E >= 8"
                    if em["technical_alert"]
                    else f"Tentar +1 rep mantendo E >= 8 (atual máx: {em['max_reps']})"
                ),
                "focus_cue": "Controle excêntrico e amplitude completa sem compensar postura.",
            }
            for em in session.get("exercise_mastery", [])[:5]
        ],
        "recovery_tip": "Garanta meta proteica do dia, hidratação e sono de qualidade.",
    }

    system_prompt = (
        "Você é treinador técnico de calistenia, corrida 5km e preparação física (método P/E). "
        "P = RPE/esforço (1-10), E = qualidade técnica de execução (1-10). "
        "Progressão Real só ocorre quando reps/volume sobem com E >= 8.0. Se P >= 9 e E <= 6, priorize consolidação técnica."
    )
    user_prompt = json.dumps(
        {
            "task": "Analisar a sessão de treino concluída e prescrever metas práticas para a próxima sessão.",
            "session": {
                "id": session["id"],
                "date": session["session_date"],
                "modality": session["modality"],
                "title": session["title"],
                "duration_min": session["duration_min"],
                "distance_km": session.get("distance_km"),
                "pace_label": session.get("pace_label"),
                "avg_rpe_p": session.get("avg_rpe_p"),
                "avg_exec_e": session.get("avg_exec_e"),
                "exercise_mastery": [
                    {
                        "exercise_name": em["exercise_name"],
                        "total_reps": em["total_reps"],
                        "max_reps": em["max_reps"],
                        "volume": em["volume"],
                        "avg_p": em["avg_p"],
                        "avg_e": em["avg_e"],
                        "real_progression": em["real_progression"],
                        "technical_alert": em["technical_alert"],
                    }
                    for em in session.get("exercise_mastery", [])
                ],
                "notes": session.get("notes"),
            },
            "diet_mode": ctx["nutrition"]["active_mode"]["name"],
        },
        ensure_ascii=False,
    )

    return await _execute_ai_feature(
        maestri_db=maestri_db,
        feature="workout_coach",
        model=cfg["model_fast"],
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_schema=WORKOUT_COACH_SCHEMA,
        cache_context={"session_id": session_id, "avg_p": session.get("avg_rpe_p"), "avg_e": session.get("avg_exec_e"), "sets": len(session["sets"])},
        force_refresh=force_refresh,
        fallback_data=fallback,
    )


RAIN_RESCHEDULE_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "original_date": {"type": "STRING"},
        "recommended_slot": {"type": "STRING"},
        "alternative_indoor_workout": {"type": "STRING"},
        "weekly_schedule_adjustment": {"type": "ARRAY", "items": {"type": "STRING"}},
        "streak_note": {"type": "STRING"},
    },
    "required": ["original_date", "recommended_slot", "alternative_indoor_workout", "weekly_schedule_adjustment", "streak_note"],
}


async def suggest_rain_reschedule(
    base_db: Database,
    maestri_db: MaestriDB,
    date_str: str | None = None,
    note: str = "",
) -> dict[str, Any]:
    target_date = (date_str or _today_iso())[:10]
    ctx = build_maestri_context(base_db, maestri_db)
    cfg = get_ai_config(maestri_db)

    fallback = {
        "original_date": target_date,
        "recommended_slot": "Encaixar a corrida de 5 km em 24–48h em horário seco (manhã cedo ou fim da tarde).",
        "alternative_indoor_workout": "Hoje: 20 min de mobilidade + Core (Elevação de Perna) + 3 séries técnicas de Flexão (E >= 9).",
        "weekly_schedule_adjustment": [
            "Registre a sessão de corrida com a flag 'Reagendado por Chuva' para proteger seu streak semanal.",
            "Evite acumular corrida 5 km intensa imediatamente antes de Futebol para poupar articulações.",
        ],
        "streak_note": "Seu streak semanal permanece intacto quando o reagendamento climático é registrado.",
    }

    system_prompt = (
        "Você é treinador de corrida 5km e calistenia. Quando chove no dia da corrida, reagende os 5km de forma inteligente "
        "na semana do usuário, evitando fadiga acumulada com futebol ou treino pesado de pernas, e proponha alternativa indoor."
    )
    user_prompt = json.dumps(
        {
            "task": "Reagendar corrida 5 km por chuva preservando streak semanal e recuperação.",
            "rain_date": target_date,
            "note": note or "Chuva impediu a corrida externa de 5 km.",
            "weekly_workouts": ctx["workouts"]["weekly"],
            "latest_session": ctx["workouts"]["latest_session"],
        },
        ensure_ascii=False,
    )

    return await _execute_ai_feature(
        maestri_db=maestri_db,
        feature="rain_reschedule",
        model=cfg["model_fast"],
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_schema=RAIN_RESCHEDULE_SCHEMA,
        cache_context={"date": target_date, "note": note, "workouts_7d": ctx["workouts"]["weekly"]["workouts_7d"]},
        fallback_data=fallback,
    )


# ---------- Feature 4: ChaDex AI Sommelier ----------


TEA_SUGGEST_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "suggestions": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "blend_id": {"type": "STRING"},
                    "name": {"type": "STRING"},
                    "base_id": {"type": "STRING"},
                    "ingredient_ids": {"type": "ARRAY", "items": {"type": "STRING"}},
                    "temp_c": {"type": "INTEGER"},
                    "steep_min": {"type": "INTEGER"},
                    "mode": {"type": "STRING"},
                    "reason": {"type": "STRING"},
                    "flavor_profile": {"type": "STRING"},
                },
                "required": ["blend_id", "name", "base_id", "ingredient_ids", "temp_c", "steep_min", "mode", "reason", "flavor_profile"],
            },
        },
        "sommelier_note": {"type": "STRING"},
    },
    "required": ["suggestions", "sommelier_note"],
}


async def suggest_tea_blends_now(
    base_db: Database,
    maestri_db: MaestriDB,
    goal: str = "",
) -> dict[str, Any]:
    """
    Sugere 2-3 blends bloqueados no ChaDex respeitando corte de cafeína (padrão 16h),
    objetivo atual, potes com estoque positivo e histórico do Hall da Fama.
    """
    ctx = build_maestri_context(base_db, maestri_db)
    cfg = get_ai_config(maestri_db)
    chadex = ctx["chadex"]
    cutoff_active = bool(chadex["caffeine_cutoff_active"])
    locked = chadex["locked_candidates"]
    in_stock_map = {j["id"]: j for j in chadex["jars_in_stock"]}

    fallback_suggestions = [
        {
            "blend_id": c["blend_id"],
            "name": c["name"],
            "base_id": c["base_id"],
            "ingredient_ids": c["ingredient_ids"],
            "temp_c": c["temp_c"],
            "steep_min": c["steep_min"],
            "mode": "Quente",
            "reason": (
                "Blend bloqueado em estoque e 100% zero cafeína (pós-corte)."
                if cutoff_active
                else "Blend bloqueado disponível em estoque para expandir sua ChaDex."
            ),
            "flavor_profile": "Aromático e equilibrado",
        }
        for c in locked[:3]
    ]
    fallback = {
        "caffeine_cutoff_active": cutoff_active,
        "current_hour": ctx["current_hour"],
        "suggestions": fallback_suggestions,
        "sommelier_note": (
            f"Corte de cafeína ativo ({ctx['current_hour']}h >= {chadex['caffeine_cutoff_hour']}h): apenas blends zero cafeína."
            if cutoff_active
            else "Seleção local de blends bloqueados com ingredientes disponíveis em estoque."
        ),
    }

    system_prompt = (
        "Você é um Sommelier de Chás especialista no catálogo ChaDex do usuário. "
        "Escolha EXATAMENTE 2 ou 3 blends da lista `locked_candidates` fornecida, usando exatamente seus `blend_id`, `base_id` e `ingredient_ids`. "
        "NUNCA sugira ingredientes com cafeína quando `caffeine_cutoff_active` for true."
    )
    user_prompt = json.dumps(
        {
            "task": "Sugerir 2 a 3 blends bloqueados para preparar agora.",
            "goal": goal or ("relaxamento e controle de fome noturna" if cutoff_active else "foco e saciedade"),
            "current_hour": ctx["current_hour"],
            "caffeine_cutoff_active": cutoff_active,
            "hall_of_fame": chadex["hall_of_fame"],
            "locked_candidates": locked[:15],
        },
        ensure_ascii=False,
    )

    res = await _execute_ai_feature(
        maestri_db=maestri_db,
        feature="tea_suggest",
        model=cfg["model_fast"],
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_schema=TEA_SUGGEST_SCHEMA,
        cache_context={"goal": goal, "cutoff": cutoff_active, "unlocked": chadex["unlocked_count"]},
        fallback_data=fallback,
    )

    # Pós-validação de segurança: garante que sugestões respeitem estoque e corte de cafeína
    if res["ok"] and isinstance(res.get("data"), dict):
        valid_suggestions = []
        for s in res["data"].get("suggestions") or []:
            ings = [str(i) for i in (s.get("ingredient_ids") or [])]
            if not ings or not all(i in in_stock_map for i in ings):
                continue
            if cutoff_active and any(str(in_stock_map[i].get("caffeine") or "Zero").lower() != "zero" for i in ings):
                continue
            valid_suggestions.append(s)
        if not valid_suggestions:
            valid_suggestions = fallback_suggestions
        res["data"]["suggestions"] = valid_suggestions[:3]
        res["data"]["caffeine_cutoff_active"] = cutoff_active
        res["data"]["current_hour"] = ctx["current_hour"]

    return res


BOSS_BLEND_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "name": {"type": "STRING"},
        "base_id": {"type": "STRING"},
        "ingredient_ids": {"type": "ARRAY", "items": {"type": "STRING"}},
        "temp_c": {"type": "INTEGER"},
        "steep_min": {"type": "INTEGER"},
        "mode": {"type": "STRING"},
        "harmonization_notes": {"type": "STRING"},
        "tasting_profile": {"type": "STRING"},
    },
    "required": ["name", "base_id", "ingredient_ids", "temp_c", "steep_min", "mode", "harmonization_notes", "tasting_profile"],
}


async def create_custom_boss_blend(
    base_db: Database,
    maestri_db: MaestriDB,
    theme: str = "",
    zero_caffeine: bool | None = None,
) -> dict[str, Any]:
    """
    Cria receita autoral de Boss Blend (4 a 6 potes em estoque) com harmonização,
    temperatura e tempo de infusão, pronta para ser salva na ChaDex.
    """
    ctx = build_maestri_context(base_db, maestri_db)
    cfg = get_ai_config(maestri_db)
    chadex = ctx["chadex"]

    enforce_zero = bool(zero_caffeine) if zero_caffeine is not None else bool(chadex["caffeine_cutoff_active"])
    eligible_jars = [
        j for j in chadex["jars_in_stock"]
        if (not enforce_zero or str(j.get("caffeine") or "Zero").lower() == "zero")
    ]
    jar_map = {j["id"]: j for j in eligible_jars}

    bases = [j for j in eligible_jars if "Base" in j["group_type"]]
    non_bases = [j for j in eligible_jars if j not in bases]
    fb_base = bases[0] if bases else (eligible_jars[0] if eligible_jars else None)
    fb_ings = ([fb_base["id"]] + [j["id"] for j in non_bases[:4]]) if fb_base else []
    fb_temps = [int(jar_map[i]["temp_c"]) for i in fb_ings if i in jar_map] or [95]
    fb_steeps = [int(jar_map[i]["steep_min"]) for i in fb_ings if i in jar_map] or [5]

    fallback = {
        "name": f"Boss Quíron: {theme.strip().title()}" if theme.strip() else "Boss Quíron Alquimia Noturna",
        "theme": theme or "Equilíbrio aromático",
        "base_id": fb_base["id"] if fb_base else "",
        "ingredient_ids": fb_ings,
        "ingredient_names": [jar_map[i]["name"] for i in fb_ings if i in jar_map],
        "temp_c": min(fb_temps),
        "steep_min": max(fb_steeps),
        "mode": "Quente",
        "harmonization_notes": "Combinação balanceada de base + notas aromáticas disponíveis no seu estoque.",
        "tasting_profile": "Complexo, perfumado e com final limpo.",
        "caffeine_level": "Zero" if enforce_zero else (fb_base["caffeine"] if fb_base else "Zero"),
        "suggested_rarity": "Lendário",
        "suggested_xp": 120,
    }

    system_prompt = (
        "Você é um mestre criador de Boss Blends (infusões lendárias com 4 a 6 potes). "
        "Use APENAS IDs exatos presentes na lista `eligible_jars`. O primeiro item de `ingredient_ids` deve ser `base_id`. "
        "Inclua temperatura ideal (`temp_c`, usando a menor temperatura entre os ingredientes sensíveis como chá verde/camomila) e tempo (`steep_min`)."
    )
    user_prompt = json.dumps(
        {
            "task": "Criar 1 Boss Blend exclusivo (4 a 6 potes) com harmonização sensorial.",
            "theme": theme or "Aromático sofisticado de alta saciedade",
            "zero_caffeine_required": enforce_zero,
            "hall_of_fame": chadex["hall_of_fame"],
            "eligible_jars": eligible_jars,
        },
        ensure_ascii=False,
    )

    res = await _execute_ai_feature(
        maestri_db=maestri_db,
        feature="tea_boss_create",
        model=cfg["model_fast"],
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_schema=BOSS_BLEND_SCHEMA,
        use_cache=False,
        fallback_data=fallback,
        temperature=0.6,
    )

    if res["ok"] and isinstance(res.get("data"), dict):
        d = res["data"]
        valid_ids = [i for i in (d.get("ingredient_ids") or []) if i in jar_map]
        # Garante 4-6 potes válidos em estoque
        dedup_ids: list[str] = []
        for i in valid_ids:
            if i not in dedup_ids:
                dedup_ids.append(i)
        if len(dedup_ids) < 4:
            for j in eligible_jars:
                if j["id"] not in dedup_ids:
                    dedup_ids.append(j["id"])
                if len(dedup_ids) >= 4:
                    break
        dedup_ids = dedup_ids[:6]
        base_id = d.get("base_id") if d.get("base_id") in dedup_ids else (dedup_ids[0] if dedup_ids else "")
        if base_id and dedup_ids and dedup_ids[0] != base_id:
            dedup_ids.remove(base_id)
            dedup_ids.insert(0, base_id)

        caff_levels = [str(jar_map[i]["caffeine"]) for i in dedup_ids if i in jar_map]
        if "Alta" in caff_levels:
            caff = "Alta"
        elif "Média" in caff_levels:
            caff = "Média"
        elif "Baixa" in caff_levels:
            caff = "Baixa"
        else:
            caff = "Zero"

        temps = [int(jar_map[i]["temp_c"]) for i in dedup_ids if i in jar_map] or [int(d.get("temp_c") or 95)]
        steeps = [int(jar_map[i]["steep_min"]) for i in dedup_ids if i in jar_map] or [int(d.get("steep_min") or 5)]

        d["base_id"] = base_id
        d["ingredient_ids"] = dedup_ids
        d["ingredient_names"] = [jar_map[i]["name"] for i in dedup_ids if i in jar_map]
        d["temp_c"] = min(temps)
        d["steep_min"] = max(steeps)
        d["theme"] = theme
        d["caffeine_level"] = caff
        d["suggested_rarity"] = "Lendário"
        d["suggested_xp"] = 120

    return res


# ---------- Feature 5: Weekly Executive Briefing ----------


WEEKLY_BRIEFING_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "period_label": {"type": "STRING"},
        "executive_summary": {"type": "STRING"},
        "weight_analysis": {"type": "STRING"},
        "nutrition_analysis": {"type": "STRING"},
        "training_analysis": {"type": "STRING"},
        "practical_adjustments": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "priority": {"type": "INTEGER"},
                    "area": {"type": "STRING"},
                    "action": {"type": "STRING"},
                    "expected_impact": {"type": "STRING"},
                },
                "required": ["priority", "area", "action", "expected_impact"],
            },
        },
    },
    "required": [
        "period_label",
        "executive_summary",
        "weight_analysis",
        "nutrition_analysis",
        "training_analysis",
        "practical_adjustments",
    ],
}


async def generate_weekly_briefing(
    base_db: Database,
    maestri_db: MaestriDB,
    force_refresh: bool = False,
) -> dict[str, Any]:
    """
    Revisão Semanal Maestri (Briefing Executivo): cruza peso 7d/EMA, adesão à dieta,
    custo diário e treinos P/E -> gera 1 a 3 ajustes práticos acionáveis.
    Usa `model_deep` (padrão gemini-2.5-pro) com cache em `ai_cache`.
    """
    ctx = build_maestri_context(base_db, maestri_db)
    cfg = get_ai_config(maestri_db)
    bio = ctx["biometrics"]
    nut = ctx["nutrition"]
    wk = ctx["workouts"]["weekly"]

    adjustments_fb = [
        {
            "priority": 1,
            "area": "Nutrição",
            "action": f"Manter adesão acima de 85% (atual 7d: {wk['diet_adherence_7d_pct']}%) no modo {nut['active_mode']['name']}.",
            "expected_impact": "Consistência no ritmo semanal até a meta de peso.",
        },
        {
            "priority": 2,
            "area": "Treinos P/E",
            "action": (
                "Corrigir alertas técnicos (P >= 9 e E <= 6) consolidando execução antes de subir reps."
                if wk["technical_alerts_count"] > 0
                else "Buscar 1 progressão real com E >= 8.0 na próxima sessão de calistenia."
            ),
            "expected_impact": "Preservação de massa magra e evolução técnica segura.",
        },
    ]

    fallback = {
        "period_label": f"Últimos 7 dias (até {ctx['current_date']})",
        "executive_summary": (
            f"Peso ativo: {bio['active_weight_kg']} kg (meta {bio['target_weight_kg']} kg) | "
            f"Adesão dieta 7d: {wk['diet_adherence_7d_pct']}% | Treinos 7d: {wk['workouts_7d']} (streak {wk['streak_weeks']} sem)."
        ),
        "weight_analysis": (
            f"Peso 7d: {bio['weight_7d_kg']} kg, EMA: {bio['weight_ema_kg']} kg, "
            f"ritmo semanal balança: {bio['weight_weekly_delta_kg']} kg/sem."
        ),
        "nutrition_analysis": (
            f"Modo {nut['active_mode']['name']} ({nut['targets']['kcal']} kcal/d), custo estimado "
            f"R$ {nut['planned_totals']['cost_daily']:.2f}/dia, {len(nut['micros_attention'])} micro(s) em atenção."
        ),
        "training_analysis": (
            f"Total 7d: {wk['workouts_7d']} sessões ({wk['workouts_by_modality']}), "
            f"{wk['real_progressions_count']} progressão(ões) real(is), {wk['technical_alerts_count']} alerta(s) técnico(s)."
        ),
        "practical_adjustments": adjustments_fb,
    }

    system_prompt = (
        "Você é Quíron, mentor executivo pessoal (saúde, recomposição corporal, finanças alimentares e treino P/E). "
        "Analise os dados reais dos últimos 7 dias com objetividade e entregue de 1 a 3 ajustes práticos, específicos e mensuráveis."
    )
    user_prompt = json.dumps(
        {
            "task": "Gerar Briefing Executivo Semanal com 1 a 3 ajustes práticos.",
            "context": {
                "biometrics": bio,
                "nutrition": nut,
                "workouts_weekly": wk,
                "latest_session": ctx["workouts"]["latest_session"],
            },
        },
        ensure_ascii=False,
    )

    cache_ctx = {
        "weight": bio["active_weight_kg"],
        "ema": bio["weight_ema_kg"],
        "mode": nut["active_mode"]["id"],
        "adherence": wk["diet_adherence_7d_pct"],
        "workouts_7d": wk["workouts_7d"],
        "alerts": wk["technical_alerts_count"],
        "progs": wk["real_progressions_count"],
    }

    res = await _execute_ai_feature(
        maestri_db=maestri_db,
        feature="weekly_briefing",
        model=cfg["model_deep"],
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_schema=WEEKLY_BRIEFING_SCHEMA,
        cache_context=cache_ctx,
        force_refresh=force_refresh,
        fallback_data=fallback,
    )
    if res["ok"] and isinstance(res.get("data"), dict):
        adjs = res["data"].get("practical_adjustments") or []
        res["data"]["practical_adjustments"] = adjs[:3]
    return res


# ---------- Feature 6: Interactive Free-Form Co-Piloto Ask ----------


COPILOT_ASK_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "answer": {"type": "STRING"},
        "highlights": {
            "type": "ARRAY",
            "items": {"type": "STRING"},
        },
        "next_action": {"type": "STRING"},
    },
    "required": ["answer", "highlights", "next_action"],
}


async def ask_copilot(
    base_db: Database,
    maestri_db: MaestriDB,
    question: str,
) -> dict[str, Any]:
    """Pergunta livre ao Co-Piloto Maestri com contexto real de balança, dieta, treinos e CháDex."""
    q = (question or "").strip()
    if not q:
        raise ValueError("Digite uma pergunta para Quíron.")

    cfg = get_ai_config(maestri_db)
    ctx = build_maestri_context(base_db, maestri_db)
    bio = ctx["biometrics"]
    nut = ctx["nutrition"]
    wk = ctx["workouts"]["weekly"]

    fallback = {
        "answer": (
            f"Resumo local atual — Peso ativo: {bio['active_weight_kg']} kg (meta {bio['target_weight_kg']} kg), "
            f"dieta em {nut['active_mode']['name']} ({nut['targets']['kcal']} kcal / {nut['targets']['protein']}g P), "
            f"treinos 7d: {wk['workouts_7d']}."
        ),
        "highlights": [
            f"Micros em atenção: {len(nut['micros_attention'])}",
            f"Corte de cafeína após {ctx['caffeine_cutoff_hour']}h ({'ativo agora' if ctx['caffeine_cutoff_active'] else 'liberado'})",
        ],
        "next_action": "Tente novamente em alguns segundos para resposta completa com IA.",
    }

    system_prompt = (
        "Você é Quíron, o mentor pessoal do usuário (inspirado no centauro mestre de força física, ervas e estratégia). Tom direto, técnico, econômico e orientado a constância e execução. "
        "Responda em português do Brasil usando os números reais do contexto (balança, dieta, micros, treinos P/E e CháDex). "
        "Nunca invente dados que não estejam no contexto."
    )
    user_prompt = json.dumps(
        {
            "question": q,
            "context": ctx,
        },
        ensure_ascii=False,
    )

    return await _execute_ai_feature(
        maestri_db=maestri_db,
        feature="copilot_ask",
        model=cfg["model_fast"],
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_schema=COPILOT_ASK_SCHEMA,
        use_cache=False,
        fallback_data=fallback,
        temperature=0.35,
    )


# ---------- Feature 7: Smart Salad Mix Adjustment (Missing Items) ----------


SALAD_ADJUST_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "summary": {"type": "STRING"},
        "micro_impact": {
            "type": "ARRAY",
            "items": {"type": "STRING"},
        },
        "portion_adjustments": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "food_id": {"type": "STRING"},
                    "food_name": {"type": "STRING"},
                    "current_qty_g": {"type": "NUMBER"},
                    "suggested_qty_g": {"type": "NUMBER"},
                    "reason": {"type": "STRING"},
                },
                "required": ["food_id", "food_name", "current_qty_g", "suggested_qty_g", "reason"],
            },
        },
        "substitutions": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "missing_item": {"type": "STRING"},
                    "substitute": {"type": "STRING"},
                    "portion_g": {"type": "NUMBER"},
                    "estimated_cost_brl": {"type": "NUMBER"},
                    "reason": {"type": "STRING"},
                },
                "required": ["missing_item", "substitute", "portion_g", "estimated_cost_brl", "reason"],
            },
        },
        "prep_tip": {"type": "STRING"},
    },
    "required": ["summary", "micro_impact", "portion_adjustments", "substitutions", "prep_tip"],
}


async def adjust_salad_mix(
    base_db: Database,
    maestri_db: MaestriDB,
    missing_food_ids: list[str] | None = None,
    available_food_ids: list[str] | None = None,
    meal_key: str = "almoco",
) -> dict[str, Any]:
    """
    Analisa os ingredientes disponíveis e em falta na Salada Mix do usuário,
    sugere redistribuição exata das gramas nos itens que ele JÁ TEM em casa
    e trocas baratas de feira para preservar volume, fibras e micronutrientes.
    """
    cfg = get_ai_config(maestri_db)
    ctx = build_maestri_context(base_db, maestri_db)
    salad_ids = ["repolho", "cenoura", "chuchu", "abobrinha", "beterraba", "broto", "molho"]

    with maestri_db.connect() as conn:
        foods = {
            r["id"]: dict(r)
            for r in conn.execute("SELECT * FROM foods").fetchall()
        }
        plan_rows = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM meal_plan_items WHERE meal_key = ? ORDER BY sort_order ASC",
                (meal_key or "almoco",),
            ).fetchall()
        ]

    salad_rows = [r for r in plan_rows if r["food_id"] in salad_ids]
    if missing_food_ids is None:
        missing_set = {r["food_id"] for r in salad_rows if not r["enabled"]}
    else:
        missing_set = {str(x).strip() for x in missing_food_ids if str(x).strip()}

    if available_food_ids is None:
        avail_rows = [r for r in salad_rows if r["food_id"] not in missing_set]
    else:
        avail_set = {str(x).strip() for x in available_food_ids if str(x).strip()}
        avail_rows = [r for r in salad_rows if r["food_id"] in avail_set]

    missing_rows = [r for r in salad_rows if r["food_id"] in missing_set]

    # Fallback local inteligente: redistribui gramas faltantes proporcionalmente nos vegetais disponíveis (exceto molho)
    missing_veg_g = sum(float(r["base_qty"]) for r in missing_rows if r["food_id"] != "molho")
    avail_veg_rows = [r for r in avail_rows if r["food_id"] != "molho"]
    avail_veg_total = sum(float(r["base_qty"]) for r in avail_veg_rows)

    fb_adjustments: list[dict[str, Any]] = []
    if missing_veg_g > 0 and avail_veg_rows and avail_veg_total > 0:
        for r in avail_veg_rows:
            cur_g = float(r["base_qty"])
            extra = missing_veg_g * (cur_g / avail_veg_total)
            sug_g = max(5.0, round((cur_g + extra) / 5.0) * 5.0)
            if sug_g != cur_g:
                fname = foods.get(r["food_id"], {}).get("name", r["food_id"])
                fb_adjustments.append(
                    {
                        "food_id": r["food_id"],
                        "food_name": fname,
                        "current_qty_g": cur_g,
                        "suggested_qty_g": sug_g,
                        "reason": "Compensa proporcionalmente o volume e fibras dos vegetais em falta.",
                    }
                )

    missing_names = [foods.get(r["food_id"], {}).get("name", r["food_id"]) for r in missing_rows]
    fb_subs = [
        {
            "missing_item": nm,
            "substitute": "Pepino, Tomate ou Couve picada fina",
            "portion_g": 25.0,
            "estimated_cost_brl": 0.35,
            "reason": "Mantém crocância, potássio e fibras gastando pouco na feira.",
        }
        for nm in missing_names[:3]
    ]

    fallback = {
        "summary": (
            f"Faltam {len(missing_rows)} item(ns) na Salada Mix ({', '.join(missing_names)}). "
            f"Você pode redistribuir +{int(missing_veg_g)}g nos vegetais disponíveis para manter o prato cheio e as fibras."
            if missing_rows
            else "Todos os itens da Salada Mix estão disponíveis! Lote equilibrado para fibras, Vitamina A, C e Folato."
        ),
        "micro_impact": [
            f"Sem {', '.join(missing_names)}: verifique Folato (B9), Potássio e Vitamina C na aba Micronutrientes."
        ] if missing_rows else ["Cobertura de micros da salada completa."],
        "portion_adjustments": fb_adjustments,
        "substitutions": fb_subs,
        "prep_tip": "Mantenha o lote semanal seco com papel-toalha no fundo do pote para durar 5-6 dias crocante.",
    }

    system_prompt = (
        "Você é Quíron, mentor nutricional analítico do usuário. O usuário faz uma Salada Mix em lote semanal único (usada no Almoço e Jantar) "
        "e marcou quais ingredientes estão disponíveis e quais estão em falta em casa. "
        "1) Proponha ajustes práticos de porção (em múltiplos de 5g) APENAS nos food_ids disponíveis na lista `available_items` "
        "(use exatamente os `food_id` fornecidos!) para manter saciedade, fibras e micros sem estourar calorias. "
        "2) Sugira substituições baratas de feira/mercado para os itens em falta. "
        "Seja objetivo, técnico e econômico em português do Brasil."
    )
    user_prompt = json.dumps(
        {
            "task": "Ajustar Salada Mix considerando itens em falta vs disponíveis",
            "available_items": [
                {
                    "food_id": r["food_id"],
                    "name": foods.get(r["food_id"], {}).get("name", r["food_id"]),
                    "current_qty_g": float(r["base_qty"]),
                    "price_per_kg": foods.get(r["food_id"], {}).get("price", 0),
                }
                for r in avail_rows
            ],
            "missing_items": [
                {
                    "food_id": r["food_id"],
                    "name": foods.get(r["food_id"], {}).get("name", r["food_id"]),
                    "normal_qty_g": float(r["base_qty"]),
                }
                for r in missing_rows
            ],
            "diet_mode": ctx["nutrition"]["active_mode"],
            "micros_in_attention": ctx["nutrition"]["micros_attention"][:6],
        },
        ensure_ascii=False,
    )

    return await _execute_ai_feature(
        maestri_db=maestri_db,
        feature="salad_adjust",
        model=cfg["model_fast"],
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_schema=SALAD_ADJUST_SCHEMA,
        use_cache=False,
        fallback_data=fallback,
        temperature=0.3,
    )
