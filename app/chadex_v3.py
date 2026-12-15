from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import unicodedata
from typing import Any

from app.chadex_seeds import AROMATIC_FAMILIES, MOOD_FILTERS
from app.maestri_db import MaestriDB


def _now_dt() -> datetime:
    return datetime.now(timezone.utc).astimezone()


def _now_iso() -> str:
    return _now_dt().isoformat(timespec="seconds")


# ---------- 1. Flexible Tea Streak (1 grace day per rolling 7 days) ----------


def compute_tea_streak(tasting_logs: list[dict[str, Any]]) -> dict[str, Any]:
    """
    Streak diário flexível de chá:
    Permite 1 dia de tolerância (grace day) a cada 7 dias sem quebrar o streak.
    """
    active_dates: set[date] = set()
    for lg in tasting_logs or []:
        ts = str(lg.get("brewed_at") or "")
        if len(ts) >= 10:
            try:
                active_dates.add(date.fromisoformat(ts[:10]))
            except ValueError:
                pass

    today = _now_dt().date()
    brewed_today = today in active_dates
    if not active_dates:
        return {
            "current_streak_days": 0,
            "longest_streak_days": 0,
            "brewed_today": False,
            "grace_days_used_this_week": 0,
            "grace_available_this_week": True,
            "total_active_days": 0,
        }

    # Calcula streak atual andando para trás com tolerância de 1 falta a cada 7 dias
    cursor = today if brewed_today else (today - timedelta(days=1))
    streak = 0
    missed_dates: list[date] = []

    if cursor in active_dates or (today - timedelta(days=1)) in active_dates:
        for _ in range(365):
            if cursor in active_dates:
                streak += 1
            else:
                # Verifica quantas faltas já houve nos últimos 6 dias antes de cursor
                recent_misses = [d for d in missed_dates if abs((d - cursor).days) < 7]
                if len(recent_misses) == 0 and (cursor - timedelta(days=1)) in active_dates:
                    missed_dates.append(cursor)
                else:
                    break
            cursor -= timedelta(days=1)

    # Calcula maior streak histórico (simples, permitindo 1 falta isolada a cada 7 dias)
    sorted_days = sorted(active_dates)
    longest = 1
    run = 1
    last_grace_day: date | None = None
    for i in range(1, len(sorted_days)):
        gap = (sorted_days[i] - sorted_days[i - 1]).days
        if gap == 1:
            run += 1
        elif gap == 2 and (last_grace_day is None or (sorted_days[i] - last_grace_day).days >= 7):
            run += 1
            last_grace_day = sorted_days[i - 1] + timedelta(days=1)
        else:
            run = 1
        if run > longest:
            longest = run

    week_start = today - timedelta(days=6)
    days_brewed_7d = sum(1 for d in active_dates if week_start <= d <= today)
    grace_used_week = len([d for d in missed_dates if week_start <= d <= today])

    return {
        "current_streak_days": streak,
        "longest_streak_days": max(longest, streak),
        "brewed_today": brewed_today,
        "days_brewed_7d": days_brewed_7d,
        "grace_days_used_this_week": grace_used_week,
        "grace_available_this_week": grace_used_week == 0,
        "total_active_days": len(active_dates),
    }


# ---------- 2. 6 Secret Achievements ----------


def compute_secret_badges(
    all_cards: list[dict[str, Any]],
    tasting_logs: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """
    6 Conquistas Secretas (só revelam nome e critério exato ao desbloquear):
      19. Madrugador do Granel (chá entre 04h e 07h)
      20. Alquimista da Meia-Noite (chá zero cafeína entre 23h e 03h)
      21. Mestre da 2ª Infusão (5 re-infusões sem desperdiçar folhas)
      22. Senhor do Gelo (5 Flash Brews ou Cold Brews)
      23. Litragem Alquímica (preparar jarra de 1.000 ml)
      24. Perfeccionista (versão v3+ ou 3 blends com nota >= 9.0)
    """
    card_map = {c["id"]: c for c in all_cards}
    early_bird = 0
    midnight_zen = 0
    reinfusions = 0
    iced_master = 0
    one_liter = 0

    for lg in tasting_logs or []:
        ts = str(lg.get("brewed_at") or "")
        hour = None
        try:
            hour = datetime.fromisoformat(ts).hour
        except Exception:
            pass
        if hour is not None:
            if 4 <= hour <= 7:
                early_bird += 1
            if hour >= 23 or hour <= 3:
                c = card_map.get(lg.get("blend_id"))
                if not c or not c.get("has_caffeine"):
                    midnight_zen += 1
        if int(lg.get("infusion_number") or 1) >= 2:
            reinfusions += 1
        if str(lg.get("prep_style") or "").lower() in ("flash_brew", "cold_brew"):
            iced_master += 1
        if int(lg.get("volume_ml") or 250) >= 1000:
            one_liter += 1

    has_v3 = any(int(c.get("version") or 1) >= 3 for c in all_cards)
    high_9_count = sum(1 for c in all_cards if c.get("unlocked") and (c.get("rating") or 0) >= 9.0)
    perf_prog = 3 if has_v3 else high_9_count

    specs = [
        (
            "secret_madrugador",
            "Madrugador do Granel",
            "Prepare uma xícara entre 04h e 07h da manhã.",
            "Dica: o aroma da primeira infusão antes do sol alto...",
            "🌅",
            early_bird,
            1,
        ),
        (
            "secret_meia_noite",
            "Alquimista da Meia-Noite",
            "Prepare uma tisana zero cafeína entre 23h e 03h.",
            "Dica: quando o silêncio da madrugada pede uma infusão calma...",
            "🌌",
            midnight_zen,
            1,
        ),
        (
            "secret_segunda_passagem",
            "Mestre da 2ª Infusão",
            "Registre 5 re-infusões (2ª passagem) aproveitando ao máximo as folhas.",
            "Dica: boas folhas merecem uma segunda vida sem gastar estoque...",
            "♻️",
            reinfusions,
            5,
        ),
        (
            "secret_senhor_gelo",
            "Senhor do Gelo",
            "Prepare 5 blends usando Flash Brew sobre gelo ou Cold Brew.",
            "Dica: nem toda alquimia precisa sair fumegando...",
            "❄️",
            iced_master,
            5,
        ),
        (
            "secret_litragem",
            "Litragem Alquímica",
            "Prepare uma jarra completa de 1 Litro (1000 ml).",
            "Dica: escale o ritual para abastecer o dia inteiro...",
            "🏺",
            one_liter,
            1,
        ),
        (
            "secret_perfeccionista",
            "Perfeccionista",
            "Alcance uma versão v3 ou conquiste 3 blends com nota ≥ 9,0.",
            "Dica: itere até a maestria absoluta do sabor...",
            "💠",
            perf_prog,
            3,
        ),
    ]

    out: list[dict[str, Any]] = []
    for bid, name, desc, hint, icon, prog, target in specs:
        unlocked = prog >= target
        clamped = min(prog, target)
        out.append(
            {
                "id": bid,
                "name": name if unlocked else "??? (Conquista Secreta)",
                "tier": "Secreto",
                "icon": icon if unlocked else "❓",
                "description": desc if unlocked else hint,
                "secret": True,
                "unlocked": unlocked,
                "progress": clamped if unlocked else (1 if prog > 0 else 0),
                "target": target,
                "pct": round((clamped / target) * 100.0, 1) if unlocked else (round((clamped / target) * 100.0, 1) if prog > 0 else 0.0),
            }
        )
    return out


# ---------- 3. Method Seals & Interactive Flavor Wheel (8 Families) ----------


def compute_method_seals(
    all_cards: list[dict[str, Any]],
    tasting_logs: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    counts = {
        "infusao": 0,
        "decoccao_leve": 0,
        "infusao_dupla": 0,
        "flash_brew": 0,
        "cold_brew": 0,
    }
    for lg in tasting_logs or []:
        ps = str(lg.get("prep_style") or "infusao").lower()
        if ps in counts:
            counts[ps] += 1
        elif lg.get("used_decoction"):
            counts["decoccao_leve"] += 1
        else:
            counts["infusao"] += 1

    # Fallback para xícaras antigas antes de tea_tasting_logs existir
    if sum(counts.values()) == 0:
        for c in all_cards:
            t = int(c.get("times_drunk") or 0)
            if t > 0:
                pm = c.get("prep_method") or "infusao"
                counts[pm if pm in counts else "infusao"] += t

    meta = [
        ("infusao", "Infusão Clássica", "💧"),
        ("decoccao_leve", "Decocção Leve", "🔥"),
        ("infusao_dupla", "Infusão Dupla", "🔥💧"),
        ("flash_brew", "Flash Brew (Gelo)", "🧊"),
        ("cold_brew", "Cold Brew (Geladeira)", "❄️"),
    ]
    seals: list[dict[str, Any]] = []
    for key, label, icon in meta:
        n = counts[key]
        if n >= 25:
            tier, nxt = "Ouro", 25
        elif n >= 10:
            tier, nxt = "Prata", 25
        elif n >= 3:
            tier, nxt = "Bronze", 10
        else:
            tier, nxt = "Iniciante", 3
        seals.append(
            {
                "id": key,
                "label": label,
                "icon": icon,
                "cups": n,
                "tier": tier,
                "next_target": nxt,
                "pct": round(min(100.0, (n / max(1, nxt)) * 100.0), 1),
            }
        )
    return seals


def compute_flavor_wheel_stats(all_cards: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Estatísticas das 8 famílias aromáticas para a Roda de Sabores SVG & Maestria por Família."""
    out: list[dict[str, Any]] = []
    for fam in AROMATIC_FAMILIES:
        fam_jars = set(fam["jars"])
        matching = [c for c in all_cards if set(c.get("ingredient_ids") or []) & fam_jars]
        unlocked = [c for c in matching if c.get("unlocked")]
        ratings = [c["rating"] for c in unlocked if c.get("rating") is not None]
        avg_r = round(sum(ratings) / len(ratings), 2) if ratings else None
        n_u = len(unlocked)
        if n_u >= 20 and (avg_r or 0) >= 8.0:
            lvl, lbl, nxt = 4, "Grão-Mestre", 20
        elif n_u >= 10:
            lvl, lbl, nxt = 3, "Especialista", 20
        elif n_u >= 4:
            lvl, lbl, nxt = 2, "Apreciador", 10
        elif n_u >= 1:
            lvl, lbl, nxt = 1, "Explorador", 4
        else:
            lvl, lbl, nxt = 0, "Novo", 1

        out.append(
            {
                "id": fam["id"],
                "label": fam["label"],
                "icon": fam["icon"],
                "color": fam["color"],
                "jars": list(fam["jars"]),
                "total_blends": len(matching),
                "unlocked_blends": n_u,
                "avg_rating": avg_r,
                "mastery_level": lvl,
                "mastery_label": lbl,
                "next_target": nxt,
                "pct": round(min(100.0, (n_u / max(1, nxt)) * 100.0), 1),
            }
        )
    return out


# ---------- 4. Persistent Fridge Cold Brew Manager ----------


def list_cold_brews(maestri_db: MaestriDB, active_only: bool = False) -> list[dict[str, Any]]:
    now = _now_dt()
    with maestri_db.connect() as conn:
        if active_only:
            rows = conn.execute(
                "SELECT * FROM tea_cold_brews WHERE status IN ('em_infusao', 'pronto') ORDER BY started_at DESC"
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM tea_cold_brews ORDER BY started_at DESC LIMIT 20"
            ).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            d = dict(r)
            rem_sec = 0
            try:
                ready_dt = datetime.fromisoformat(d["ready_at"])
                if ready_dt.tzinfo is None:
                    ready_dt = ready_dt.replace(tzinfo=now.tzinfo)
                rem_sec = max(0, int((ready_dt - now).total_seconds()))
                if d["status"] == "em_infusao" and rem_sec == 0:
                    conn.execute("UPDATE tea_cold_brews SET status = 'pronto' WHERE id = ?", (d["id"],))
                    d["status"] = "pronto"
            except Exception:
                pass
            d["remaining_sec"] = rem_sec
            d["is_ready"] = d["status"] == "pronto"
            out.append(d)
    return out


def start_cold_brew(
    maestri_db: MaestriDB,
    blend_id: str,
    volume_ml: int = 500,
    duration_hours: float = 8.0,
    notes: str = "",
) -> dict[str, Any]:
    from app.chadex import drink_blend, get_blend_by_id

    blend = get_blend_by_id(maestri_db, blend_id)
    vol = max(250, min(2000, int(volume_ml or 500)))
    hrs = max(4.0, min(18.0, float(duration_hours or 8.0)))
    now = _now_dt()
    ready = now + timedelta(hours=hrs)

    # Debita gramas proporcionais ao volume na hora que coloca na geladeira
    drink_blend(
        maestri_db,
        blend_id,
        cups=1,
        used_decoction=False,
        served_mode="Gelado",
        volume_ml=vol,
        infusion_number=1,
        prep_style="cold_brew",
    )

    with maestri_db.connect() as conn:
        cur = conn.execute(
            """
            INSERT INTO tea_cold_brews (
                blend_id, blend_name, volume_ml, started_at, ready_at, duration_hours, status, notes
            ) VALUES (?, ?, ?, ?, ?, ?, 'em_infusao', ?)
            """,
            (
                blend["id"],
                blend["name"],
                vol,
                now.isoformat(timespec="seconds"),
                ready.isoformat(timespec="seconds"),
                hrs,
                str(notes or "").strip(),
            ),
        )
        cb_id = cur.lastrowid
        row = conn.execute("SELECT * FROM tea_cold_brews WHERE id = ?", (cb_id,)).fetchone()
    d = dict(row)
    d["remaining_sec"] = int(hrs * 3600)
    d["is_ready"] = False
    return d


def finish_cold_brew(maestri_db: MaestriDB, cold_brew_id: int) -> dict[str, Any]:
    with maestri_db.connect() as conn:
        row = conn.execute("SELECT * FROM tea_cold_brews WHERE id = ?", (int(cold_brew_id),)).fetchone()
        if not row:
            raise KeyError(f"Cold Brew #{cold_brew_id} não encontrado.")
        conn.execute("UPDATE tea_cold_brews SET status = 'concluido' WHERE id = ?", (int(cold_brew_id),))
        updated = conn.execute("SELECT * FROM tea_cold_brews WHERE id = ?", (int(cold_brew_id),)).fetchone()
    return dict(updated)


# ---------- 5. Jar Restock, Price History & Nutrition Shopping Integration ----------


def list_jar_purchases(maestri_db: MaestriDB, jar_id: str | None = None, limit: int = 30) -> list[dict[str, Any]]:
    with maestri_db.connect() as conn:
        if jar_id:
            rows = conn.execute(
                "SELECT * FROM tea_jar_purchases WHERE jar_id = ? ORDER BY purchased_at DESC, id DESC LIMIT ?",
                (jar_id, int(limit)),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM tea_jar_purchases ORDER BY purchased_at DESC, id DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
    return [dict(r) for r in rows]


def restock_tea_jar(
    maestri_db: MaestriDB,
    jar_id: str,
    grams_added: float,
    price_per_kg: float | None = None,
    lot_code: str | None = None,
    expires_at: str | None = None,
    source: str = "manual",
    notes: str = "",
) -> dict[str, Any]:
    from app.chadex import update_tea_jar

    g = float(grams_added)
    if g <= 0:
        raise ValueError("grams_added deve ser maior que zero.")

    with maestri_db.connect() as conn:
        cur = conn.execute("SELECT * FROM tea_jars WHERE id = ?", (jar_id,)).fetchone()
        if not cur:
            raise KeyError(f"Potinho '{jar_id}' não encontrado.")
        eff_price = float(price_per_kg) if (price_per_kg is not None and float(price_per_kg) >= 0) else float(cur["price_per_kg"])

    upd_payload: dict[str, Any] = {
        "add_bought_g": g,
        "price_per_kg": eff_price,
    }
    if lot_code is not None:
        upd_payload["lot_code"] = str(lot_code).strip()
    if expires_at is not None:
        upd_payload["expires_at"] = str(expires_at).strip() or None

    updated_jar = update_tea_jar(maestri_db, jar_id, upd_payload)
    total_cost = round((g / 1000.0) * eff_price, 2)
    now = _now_iso()

    with maestri_db.connect() as conn:
        cur = conn.execute(
            """
            INSERT INTO tea_jar_purchases (
                jar_id, purchased_at, grams_added, price_per_kg, total_cost_brl, source, lot_code, expires_at, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                jar_id,
                now,
                round(g, 2),
                round(eff_price, 2),
                total_cost,
                source,
                str(lot_code or updated_jar.get("lot_code") or ""),
                updated_jar.get("expires_at"),
                str(notes or "").strip(),
            ),
        )
        purchase_id = cur.lastrowid

    return {
        "jar": updated_jar,
        "purchase_id": purchase_id,
        "grams_added": round(g, 2),
        "price_per_kg": round(eff_price, 2),
        "total_cost_brl": total_cost,
    }


def get_tea_restock_shopping_items(maestri_db: MaestriDB) -> list[dict[str, Any]]:
    """Retorna potinhos de chá com estoque baixo (< alerta) ou vencendo em <= 30d para integrar à Lista de Compras."""
    from app.chadex import list_tea_jars

    jars = list_tea_jars(maestri_db)
    items: list[dict[str, Any]] = []
    for j in jars:
        reasons: list[str] = []
        if j["remaining_g"] < j["low_stock_alert_g"]:
            reasons.append(f"Estoque baixo ({j['remaining_g']}g < {j['low_stock_alert_g']}g)")
        if j.get("expired"):
            reasons.append("Lote vencido")
        elif j.get("expiring_soon"):
            reasons.append(f"Vence em {j['days_to_expiry']}d")
        if not reasons:
            continue
        suggested_g = 50.0
        est_cost = round((suggested_g / 1000.0) * float(j["price_per_kg"] or 0.0), 2)
        items.append(
            {
                "jar_id": j["id"],
                "name": j["name"],
                "group_type": j["group_type"],
                "remaining_g": j["remaining_g"],
                "low_stock_alert_g": j["low_stock_alert_g"],
                "expires_at": j.get("expires_at"),
                "days_to_expiry": j.get("days_to_expiry"),
                "suggested_g": suggested_g,
                "price_per_kg": j["price_per_kg"],
                "estimated_cost": est_cost,
                "reason": " • ".join(reasons),
            }
        )
    return items


# ---------- 6. Side-by-Side Blend Comparator & Version Lineage (v1 -> v2 -> v3) ----------


def compare_blends(maestri_db: MaestriDB, blend_ids: list[str]) -> dict[str, Any]:
    from app.chadex import get_blend_by_id

    ids = [str(i).strip() for i in (blend_ids or []) if str(i).strip()][:3]
    blends: list[dict[str, Any]] = []
    for bid in ids:
        try:
            b = get_blend_by_id(maestri_db, bid)
            logs = b.get("tasting_history") or []
            sensory = {}
            for key in ("body_score", "sweetness_score", "acidity_score", "bitterness_score"):
                vals = [float(x[key]) for x in logs if x.get(key) is not None]
                sensory[key] = round(sum(vals) / len(vals), 1) if vals else None
            b["sensory_averages"] = sensory
            blends.append(b)
        except KeyError:
            continue
    return {"count": len(blends), "blends": blends}


def list_version_chains(all_cards: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Agrupa todas as cadeias de refinamento v1 -> v2 -> v3 existentes no álbum."""
    by_id = {c["id"]: c for c in all_cards}
    children_of: dict[str, list[dict[str, Any]]] = {}
    for c in all_cards:
        pid = c.get("parent_blend_id")
        if pid and pid in by_id:
            children_of.setdefault(pid, []).append(c)

    roots = [
        by_id[pid]
        for pid in children_of.keys()
        if not by_id[pid].get("parent_blend_id") or by_id[pid].get("parent_blend_id") not in by_id
    ]
    chains: list[dict[str, Any]] = []
    for root in roots:
        steps = [root]
        cur = root
        guard = 0
        while cur["id"] in children_of and guard < 10:
            guard += 1
            nxt_list = sorted(children_of[cur["id"]], key=lambda x: (x.get("version") or 1, x["id"]))
            cur = nxt_list[-1]
            steps.append(cur)
        if len(steps) >= 2:
            first_r = steps[0].get("rating")
            last_r = steps[-1].get("rating")
            delta_r = round(float(last_r) - float(first_r), 2) if (first_r is not None and last_r is not None) else None
            chains.append(
                {
                    "root_id": root["id"],
                    "root_name": root["name"],
                    "depth": len(steps),
                    "score_delta": delta_r,
                    "versions": [
                        {
                            "id": s["id"],
                            "name": s["name"],
                            "version": s.get("version") or 1,
                            "rating": s.get("rating"),
                            "rank": s.get("rank"),
                            "prep_method_label": s.get("prep_method_label"),
                            "total_grams": s.get("total_grams"),
                            "refinement_xp_bonus": s.get("refinement_xp_bonus") or 0,
                        }
                        for s in steps
                    ],
                }
            )
    return chains


# ---------- 7. Smart Album Candidate Selector & Proactive Contextual Sommelier ----------


def _norm_ascii(text: str) -> str:
    raw = unicodedata.normalize("NFKD", str(text or "").lower())
    return "".join(ch for ch in raw if not unicodedata.combining(ch))


_INGREDIENT_KEYWORDS: dict[str, tuple[str, ...]] = {
    "BASE_VERDE": ("verde", "cha verde", "green"),
    "BASE_PRETO": ("preto", "cha preto", "black", "chai"),
    "BASE_MATE": ("mate", "tostado"),
    "BASE_CAPIM": ("capim", "cidreira", "lemongrass"),
    "BASE_HORTELA": ("hortela", "menta", "mint"),
    "FLOR_CAMOMILA": ("camomila", "sono", "dormir", "calma"),
    "FLOR_HIBISCO": ("hibisco", "vermelho", "vermelhas"),
    "FLOR_LAVANDA": ("lavanda", "alfazema"),
    "FRUT_MORANGO": ("morango", "vermelhas"),
    "FRUT_LARANJA": ("laranja", "citrico", "citrica"),
    "FRUT_LIMAO": ("limao", "citrico", "citrica"),
    "FRUT_COCO": ("coco", "cremoso", "sobremesa"),
    "ESP_CANELA": ("canela", "quentao", "doce", "sobremesa"),
    "ESP_CRAVO": ("cravo", "quentao", "chai"),
    "ESP_ANIS": ("anis", "estrelado", "alcacuz"),
    "ESP_CARDAMOMO": ("cardamomo", "chai", "indiano"),
    "ESP_GENGIBRE": ("gengibre", "picante", "termogenico", "quentao"),
    "ESP_ERVADOCE": ("erva doce", "erva-doce", "digestivo", "funcho"),
    "ESP_CACAU": ("cacau", "chocolate", "nibs", "sobremesa"),
}


def select_smart_album_candidates(
    maestri_db: MaestriDB,
    *,
    query_text: str = "",
    weather: str = "ameno",
    room_temp_c: float | None = None,
    only_locked: bool = False,
    respect_caffeine_cutoff: bool = True,
    respect_tannin_guard: bool = True,
    limit: int = 30,
) -> dict[str, Any]:
    """
    Motor inteligente que vasculha TODOS os 1.119+ blends do álbum (1.040 com base,
    79 sem base, 10 Boss e alquimias/custom) cruzando:
    - pedido livre do usuário (ingredientes, famílias, humor, método, sem base)
    - horário / corte de cafeína / Guardião de Ferro (taninos)
    - clima / temperatura / treino hoje / dieta concluída
    - histórico de paladar (top ingredientes vs ingredientes evitados)
    - anti-repetição (penaliza chás bebidos nos últimos 3 dias)
    - estoque alto & variedade estratificada por arquitetura
    """
    from app.chadex import _all_hydrated_cards, get_palate_analytics, list_tasting_logs

    cards, _, guard = _all_hydrated_cards(maestri_db)
    now = _now_dt()
    today_str = now.strftime("%Y-%m-%d")
    hour_bucket = now.hour // 3  # rotaciona suavemente a cada 3h
    q_norm = _norm_ascii(query_text)

    w_norm = (weather or "ameno").strip().lower()
    if room_temp_c is not None and w_norm == "ameno":
        if room_temp_c >= 27.0:
            w_norm = "calor"
        elif room_temp_c <= 19.0:
            w_norm = "frio"

    # Verifica treino de hoje e degustações recentes (anti-repetição)
    with maestri_db.connect() as conn:
        wk_row = conn.execute(
            "SELECT modality, title, duration_min FROM workout_sessions WHERE session_date = ? ORDER BY id DESC LIMIT 1",
            (today_str,),
        ).fetchone()
    trained_today = dict(wk_row) if wk_row else None

    recent_logs = list_tasting_logs(maestri_db, limit=25)
    cutoff_recent = (now - timedelta(days=3)).isoformat()
    recent_blend_ids = {
        str(lg.get("blend_id") or "")
        for lg in recent_logs
        if str(lg.get("brewed_at") or "") >= cutoff_recent
    }

    # Paladar histórico do usuário
    try:
        analytics = get_palate_analytics(maestri_db)
    except Exception:
        analytics = {}
    top_ing_ids = {
        x["id"] for x in (analytics.get("top_ingredients") or [])[:5]
        if (x.get("avg_rating") or 0) >= 7.5
    }
    avoid_ing_ids = {
        x["id"] for x in (analytics.get("critical_ingredients") or [])[:4]
        if x.get("avg_rating") is not None and float(x["avg_rating"]) < 6.5
    }

    # Detecta intenções na query
    explicit_caffeine = any(k in q_norm for k in ("cafeina", "pre-treino", "pre treino", "foco", "energia", "mate", "cha preto", "cha verde", "acordar"))
    explicit_base_free = any(k in q_norm for k in ("sem base", "tisana", "frutas e especiarias", "decoccao", "sobremesa", "fome noturna"))
    explicit_cold = any(k in q_norm for k in ("gelado", "frio", "calor", "refrescante", "flash", "cold brew", "gelo"))
    explicit_warm = any(k in q_norm for k in ("quente", "aquecer", "chuva", "inverno", "quentao", "aconcheg"))
    explicit_sweet = any(k in q_norm for k in ("doce", "sobremesa", "fome", "cutting", "chocolate", "cacau", "coco"))
    explicit_relax = any(k in q_norm for k in ("relax", "sono", "dormir", "calma", "ansied", "noite"))
    explicit_digest = any(k in q_norm for k in ("digest", "estomago", "pos-almoco", "pos almoco", "pos-jantar", "refeicao"))
    explicit_locked = only_locked or any(k in q_norm for k in ("novo", "inedito", "desbloquear", "descobrir", "nunca tomei", "diferente"))

    matched_ing_ids: set[str] = set()
    for jid, kws in _INGREDIENT_KEYWORDS.items():
        if any(kw in q_norm for kw in kws):
            matched_ing_ids.add(jid)

    # Filtro base de elegibilidade
    pool = [c for c in cards if c["in_stock"]] or list(cards)
    if explicit_locked:
        locked_pool = [c for c in pool if not c["unlocked"]]
        if locked_pool:
            pool = locked_pool
    if respect_caffeine_cutoff and guard["caffeine_cutoff_active"] and not explicit_caffeine:
        zero_pool = [c for c in pool if not c["has_caffeine"]]
        if zero_pool:
            pool = zero_pool
    if respect_tannin_guard and guard["tannin_guard_active"] and not any(k in q_norm for k in ("cha verde", "cha preto")):
        no_tan = [c for c in pool if not c["tannin_warning"]]
        if no_tan:
            pool = no_tan

    # Preferências contextuais por clima/momento
    context_pref_jars: set[str] = set()
    if explicit_cold or w_norm == "calor":
        context_pref_jars |= {"FLOR_HIBISCO", "BASE_HORTELA", "FRUT_LIMAO", "FRUT_MORANGO", "BASE_CAPIM"}
    elif explicit_warm or w_norm in ("frio", "chuva"):
        context_pref_jars |= {"FRUT_LARANJA", "ESP_GENGIBRE", "ESP_CANELA", "ESP_CRAVO", "ESP_CARDAMOMO"}
    if explicit_sweet or guard["all_meals_done_today"]:
        context_pref_jars |= {"FRUT_COCO", "ESP_CANELA", "ESP_CACAU", "ESP_ERVADOCE", "FRUT_MORANGO"}
    if explicit_relax or (guard["caffeine_cutoff_active"] and not explicit_caffeine):
        context_pref_jars |= {"FLOR_CAMOMILA", "FLOR_LAVANDA", "BASE_CAPIM", "ESP_ERVADOCE"}
    if explicit_digest or guard["tannin_guard_active"]:
        context_pref_jars |= {"ESP_ERVADOCE", "ESP_GENGIBRE", "BASE_HORTELA", "FRUT_LIMAO"}
    if explicit_caffeine or (trained_today and not guard["caffeine_cutoff_active"]):
        context_pref_jars |= {"BASE_MATE", "BASE_VERDE", "BASE_PRETO", "ESP_GENGIBRE", "FRUT_LIMAO"}

    def _variety_jitter(blend_id: str) -> float:
        h = hashlib.md5(f"{today_str}:{hour_bucket}:{blend_id}".encode("utf-8")).hexdigest()
        return (int(h[:6], 16) % 1000) / 1000.0 * 3.2

    scored_rows: list[tuple[float, dict[str, Any]]] = []
    for c in pool:
        score = float(c.get("sommelier_affinity") or 3) * 1.4
        ing_set = set(c.get("ingredient_ids") or [])
        c_name_norm = _norm_ascii(c.get("name") or "")
        c_id_norm = _norm_ascii(c.get("id") or "")

        # Match direto da query do usuário
        if q_norm:
            if c_id_norm and c_id_norm in q_norm:
                score += 40.0
            if matched_ing_ids:
                hits = len(ing_set & matched_ing_ids)
                score += hits * 11.5
            for tok in q_norm.split():
                if len(tok) >= 4 and tok in c_name_norm:
                    score += 5.5
            if explicit_base_free and not c["has_base"]:
                score += 6.5
            if explicit_cold and c["prep_method"] in ("cold_brew", "infusao"):
                score += 2.5
            if explicit_warm and c["prep_method"] in ("decoccao_leve", "infusao_dupla"):
                score += 3.5

        # Afinidade contextual (clima, hora, dieta, treino)
        score += len(ing_set & context_pref_jars) * 2.2

        # Paladar histórico aprendido
        score += len(ing_set & top_ing_ids) * 2.4
        score -= len(ing_set & avoid_ing_ids) * 4.5

        # Estoque alto (evita desperdício) + frescor/anti-repetição
        score += float(c.get("high_stock_score") or 0.0) * 2.0
        if c["id"] in recent_blend_ids:
            score -= 6.5
        if not c["unlocked"]:
            score += 1.8
        elif (c.get("rating") or 0) >= 8.5:
            score += 1.6
        elif c.get("rating") is not None and float(c["rating"]) < 6.0:
            score -= 5.0

        # Pequeno bônus suave para Boss/Alquimia (sem dominar o catálogo inteiro!)
        if c.get("is_boss"):
            score += 0.9

        # Rotação diária determinística para explorar TODO o álbum de 1.119+ blends
        score += _variety_jitter(c["id"])
        scored_rows.append((score, c))

    scored_rows.sort(key=lambda pair: (-pair[0], pair[1]["cost_per_cup"], pair[1]["id"]))

    # Seleção estratificada garantindo cobertura real de TODAS as arquiteturas do álbum
    selected: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    def _take(predicate, count: int) -> None:
        taken = 0
        for _, card in scored_rows:
            if card["id"] in seen_ids:
                continue
            if predicate(card):
                selected.append(card)
                seen_ids.add(card["id"])
                taken += 1
                if taken >= count or len(selected) >= limit:
                    break

    # 1) Se houve pedido específico, garante os melhores matches diretos primeiro
    if q_norm:
        _take(lambda c: True, min(10, limit))
    # 2) Estruturados com base (1.040 blends: CHA-0001..CHA-1040) — garante variedade real de bases!
    used_bases: set[str] = set()
    for _, card in scored_rows:
        if len(selected) >= limit or len(used_bases) >= 5:
            break
        if card["id"] in seen_ids or card.get("architecture") != "estruturado_com_base":
            continue
        bid_base = card.get("base_id") or ""
        if bid_base and bid_base not in used_bases:
            selected.append(card)
            seen_ids.add(card["id"])
            used_bases.add(bid_base)
    _take(lambda c: c.get("architecture") == "estruturado_com_base", max(6, limit // 3))
    # 3) Tisanas estruturadas sem base (79 blends: CHA-SB001..CHA-SB079)
    _take(lambda c: c.get("architecture") == "tisana_sem_base", max(5, limit // 4))
    # 4) Boss Blends & Alquimias IA/Custom
    _take(lambda c: c.get("architecture") in ("boss_blend", "alquimia_ia", "custom_usuario"), 5)
    # 5) Favoritos já comprovados (se houver)
    _take(lambda c: (c.get("rating") or 0) >= 8.5, 3)
    # 6) Completa até `limit` com o topo geral restante
    _take(lambda c: True, limit)

    return {
        "candidates": selected[:limit],
        "weather": w_norm,
        "room_temp_c": room_temp_c,
        "trained_today": trained_today,
        "guard": guard,
        "total_eligible": len(pool),
        "total_album": len(cards),
    }


def get_sommelier_now(
    maestri_db: MaestriDB,
    weather: str = "ameno",
    room_temp_c: float | None = None,
) -> dict[str, Any]:
    """
    Motor 100% local (zero tokens!) para o card 'Sugestão para agora' no topo do CháDex:
    Usa select_smart_album_candidates para explorar os 1.119+ blends do álbum com
    rotação inteligente (sem ficar travado sempre nos mesmos 2 Boss Blends).
    """
    smart = select_smart_album_candidates(
        maestri_db,
        weather=weather,
        room_temp_c=room_temp_c,
        limit=40,
    )
    pool = smart["candidates"]
    guard = smart["guard"]
    w_norm = smart["weather"]
    trained_today = smart["trained_today"]

    signals: list[str] = []
    if guard["caffeine_cutoff_active"]:
        signals.append(f"Pós-corte ({guard['current_hour']}h ≥ {guard['caffeine_cutoff_hour']}h): Zero Cafeína")
    else:
        signals.append(f"{guard['current_hour']}h: Cafeína liberada")
    if guard["tannin_guard_active"]:
        signals.append(f"{guard['minutes_since_main_meal']}m pós-refeição: Sem Taninos")
    if trained_today:
        signals.append(f"Treino hoje: {trained_today['title'] or trained_today['modality']}")
    if guard["all_meals_done_today"]:
        signals.append("Dieta do dia concluída (foco anti-fome)")
    weather_lbls = {"calor": "Clima quente", "ameno": "Clima ameno", "frio": "Clima frio", "chuva": "Dia de chuva"}
    signals.append(weather_lbls.get(w_norm, "Clima ameno") + (f" ({room_temp_c:.1f}°C)" if room_temp_c is not None else ""))

    picks: list[dict[str, Any]] = []
    used_ids: set[str] = set()

    def _pick_slot(slot_label: str, style_hint: str, predicate) -> None:
        chosen = next((c for c in pool if c["id"] not in used_ids and predicate(c)), None)
        if not chosen:
            chosen = next((c for c in pool if c["id"] not in used_ids), None)
        if chosen:
            used_ids.add(chosen["id"])
            picks.append(
                {
                    "slot_label": slot_label,
                    "suggested_style": style_hint if style_hint else chosen.get("prep_method", "infusao"),
                    "blend": chosen,
                }
            )

    if w_norm == "calor":
        _pick_slot("Flash Brew do Álbum", "flash_brew", lambda c: c.get("has_base"))
        _pick_slot("Tisana Cítrica Sem Base", "flash_brew", lambda c: not c.get("has_base"))
    elif w_norm in ("frio", "chuva"):
        _pick_slot("Decocção Sem Base", "decoccao_leve", lambda c: not c.get("has_base"))
        _pick_slot("Blend Aquecedor", "infusao", lambda c: c.get("has_base"))
    elif guard["all_meals_done_today"] or guard["caffeine_cutoff_active"]:
        _pick_slot("Anti-Fome Sem Base", "decoccao_leve", lambda c: not c.get("has_base"))
        _pick_slot("Relaxante do Álbum", "infusao", lambda c: c.get("architecture") == "estruturado_com_base")
    else:
        _pick_slot("Foco & Ritmo Agora", "infusao", lambda c: c.get("architecture") == "estruturado_com_base")
        _pick_slot("Tisana Sem Base", "decoccao_leve", lambda c: not c.get("has_base"))

    # 3º slot: Descoberta bloqueada priorizando estoque alto em qualquer ponto do álbum
    _pick_slot(
        "Descoberta do Álbum (Estoque Alto)",
        "",
        lambda c: (not c.get("unlocked")) and c.get("architecture") in ("estruturado_com_base", "tisana_sem_base"),
    )

    headline = (
        "Clima quente: priorize Flash Brew sobre gelo ou Cold Brew refrescante."
        if w_norm == "calor"
        else ("Clima frio/chuva: decocção quente de especiarias sem base ou blend aromático."
              if w_norm in ("frio", "chuva")
              else ("Noite & Pós-Corte: tisanas zero cafeína escolhidas entre os 1.119+ blends do álbum."
                    if guard["caffeine_cutoff_active"]
                    else "Sugestões rotativas selecionadas entre todo o seu álbum de 1.119+ blends."))
    )

    return {
        "weather": w_norm,
        "room_temp_c": room_temp_c,
        "headline": headline,
        "signals": signals,
        "trained_today": trained_today,
        "picks": picks,
        "diet_guard": guard,
    }
