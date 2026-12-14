from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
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


# ---------- 7. Proactive Local Contextual Sommelier ("Sommelier Agora") ----------


def get_sommelier_now(
    maestri_db: MaestriDB,
    weather: str = "ameno",
    room_temp_c: float | None = None,
) -> dict[str, Any]:
    """
    Motor 100% local (zero tokens!) para o card "Sommelier Agora" no topo do CháDex:
    Cruza horário + corte cafeína + Guardião de Ferro (última refeição) + treino de hoje + clima.
    """
    from app.chadex import _all_hydrated_cards

    cards, _, guard = _all_hydrated_cards(maestri_db)
    now = _now_dt()
    today_str = now.strftime("%Y-%m-%d")
    w_norm = (weather or "ameno").strip().lower()
    if room_temp_c is not None:
        if room_temp_c >= 27.0 and w_norm == "ameno":
            w_norm = "calor"
        elif room_temp_c <= 19.0 and w_norm == "ameno":
            w_norm = "frio"

    # Verifica se houve treino hoje
    with maestri_db.connect() as conn:
        wk_row = conn.execute(
            "SELECT modality, title, duration_min FROM workout_sessions WHERE session_date = ? ORDER BY id DESC LIMIT 1",
            (today_str,),
        ).fetchone()
    trained_today = dict(wk_row) if wk_row else None

    pool = [c for c in cards if c["in_stock"]]
    if not pool:
        pool = list(cards)
    if guard["caffeine_cutoff_active"]:
        zero_pool = [c for c in pool if not c["has_caffeine"]]
        if zero_pool:
            pool = zero_pool
    if guard["tannin_guard_active"]:
        no_tan = [c for c in pool if not c["tannin_warning"]]
        if no_tan:
            pool = no_tan

    # Constrói sinais contextuais legíveis
    signals: list[str] = []
    if guard["caffeine_cutoff_active"]:
        signals.append(f"🌙 Pós-corte ({guard['current_hour']}h ≥ {guard['caffeine_cutoff_hour']}h): Zero Cafeína")
    else:
        signals.append(f"☀️ {guard['current_hour']}h: Cafeína liberada")
    if guard["tannin_guard_active"]:
        signals.append(f"🛡️ {guard['minutes_since_main_meal']}m pós-refeição: Sem Taninos")
    if trained_today:
        signals.append(f"🏋️ Treinou hoje ({trained_today['title'] or trained_today['modality']})")
    if guard["all_meals_done_today"]:
        signals.append("🍽️ Dieta do dia concluída (foco anti-fome)")
    weather_lbls = {"calor": "☀️ Calor", "ameno": "🌤️ Ameno", "frio": "❄️ Frio", "chuva": "🌧️ Chuva"}
    signals.append(weather_lbls.get(w_norm, "🌤️ Ameno") + (f" ({room_temp_c:.1f}°C)" if room_temp_c is not None else ""))

    def _pick_best(subpool: list[dict[str, Any]], pref_jars: set[str], prefer_base_free: bool = False) -> dict[str, Any] | None:
        if not subpool:
            return None
        scored = sorted(
            subpool,
            key=lambda c: (
                -(3 if c["is_boss"] else 0)
                - (2 if (prefer_base_free and not c["has_base"]) else 0)
                - len(set(c["ingredient_ids"]) & pref_jars) * 2
                - c["sommelier_affinity"]
                - (1 if not c["unlocked"] else 0),
                c["cost_per_cup"],
                c["id"],
            ),
        )
        return scored[0]

    picks: list[dict[str, Any]] = []
    used_ids: set[str] = set()

    def _add_pick(slot_label: str, style_hint: str, pref: set[str], base_free: bool = False) -> None:
        cand_pool = [c for c in pool if c["id"] not in used_ids and (not base_free or not c["has_base"])]
        if not cand_pool:
            cand_pool = [c for c in pool if c["id"] not in used_ids]
        chosen = _pick_best(cand_pool, pref, prefer_base_free=base_free)
        if chosen:
            used_ids.add(chosen["id"])
            picks.append(
                {
                    "slot_label": slot_label,
                    "suggested_style": style_hint,
                    "blend": chosen,
                }
            )

    if w_norm == "calor":
        _add_pick("🧊 Flash Brew Refrescante", "flash_brew", {"FLOR_HIBISCO", "BASE_HORTELA", "FRUT_LIMAO", "FRUT_MORANGO"}, base_free=False)
        _add_pick("🧪 Tisana Cítrica Sem Base", "flash_brew", {"FRUT_LIMAO", "FRUT_LARANJA", "ESP_GENGIBRE", "ESP_ERVADOCE"}, base_free=True)
    elif w_norm in ("frio", "chuva"):
        _add_pick("🔥 Decocção Aquecedora Sem Base", "decoccao_leve", {"FRUT_LARANJA", "ESP_GENGIBRE", "ESP_CANELA", "ESP_CRAVO", "ESP_CARDAMOMO"}, base_free=True)
        _add_pick("🍫 Sobremesa Quente Anti-Fome", "decoccao_leve", {"FRUT_COCO", "ESP_CANELA", "ESP_CACAU", "FLOR_CAMOMILA"}, base_free=False)
    elif guard["all_meals_done_today"] or guard["caffeine_cutoff_active"]:
        _add_pick("🌙 Sobremesa Anti-Fome Sem Base", "decoccao_leve", {"FRUT_COCO", "ESP_CANELA", "ESP_ERVADOCE", "FRUT_MORANGO"}, base_free=True)
        _add_pick("🧘 Relaxante Noturno", "infusao", {"FLOR_CAMOMILA", "FLOR_LAVANDA", "BASE_CAPIM", "ESP_ERVADOCE"}, base_free=False)
    else:
        _add_pick("⚡ Energia & Foco Agora", "infusao", {"BASE_MATE", "BASE_PRETO", "BASE_VERDE", "ESP_GENGIBRE"}, base_free=False)
        _add_pick("🧪 Tisana Sem Base do Momento", "decoccao_leve", {"FRUT_LARANJA", "ESP_CARDAMOMO", "ESP_CANELA", "FRUT_COCO"}, base_free=True)

    # 3º slot: Pós-refeição/Digestivo ou Descoberta em Estoque Alto
    if guard["tannin_guard_active"]:
        _add_pick("🛡️ Digestivo Zero Taninos", "infusao", {"ESP_ERVADOCE", "ESP_GENGIBRE", "FRUT_LIMAO", "BASE_HORTELA"}, base_free=True)
    else:
        high_pool = sorted([c for c in pool if c["id"] not in used_ids and not c["unlocked"]], key=lambda c: (-c["high_stock_score"], -c["sommelier_affinity"]))
        if high_pool:
            picks.append(
                {
                    "slot_label": "📦 Descoberta (Estoque Alto)",
                    "suggested_style": high_pool[0]["prep_method"],
                    "blend": high_pool[0],
                }
            )

    headline = (
        "Clima quente: priorize Flash Brew sobre gelo ou Cold Brew refrescante."
        if w_norm == "calor"
        else ("Clima frio/chuva: hora perfeita para decocção quente de especiarias sem base."
              if w_norm in ("frio", "chuva")
              else ("Noite & Pós-Corte: tisanas zero cafeína com foco em saciedade e sono."
                    if guard["caffeine_cutoff_active"]
                    else "Janela ideal para explorar blends aromáticos ou tisanas sem base."))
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
