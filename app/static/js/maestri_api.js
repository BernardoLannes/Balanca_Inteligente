/* ==========================================================================
   MaestriAPI — Core HTTP Helper, Formatters, Tab Router & Generic Modal
   ========================================================================== */
(function () {
  "use strict";

  const VIEW_IDS = {
    scale: "view-scale",
    biometrics: "view-biometrics",
    nutrition: "view-nutrition",
    workouts: "view-workouts",
    chadex: "view-chadex",
    copilot: "view-copilot",
  };

  const state = {
    aiConfigured: false,
    aiConfig: null,
    activeTab: "scale",
    loadedTabs: { scale: true },
  };

  function esc(val) {
    if (val === null || val === undefined) return "";
    return String(val).replace(/[&<>"']/g, (c) => (
      { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]
    ));
  }

  function showToast(msg, kind = "info") {
    let el = document.getElementById("toast");
    if (!el) {
      el = document.createElement("div");
      el.id = "toast";
      el.className = "toast";
      document.body.appendChild(el);
    }
    el.textContent = msg;
    const borderMap = {
      ok: "var(--green)",
      err: "var(--red)",
      warn: "var(--amber)",
      info: "var(--accent)",
    };
    el.style.borderColor = borderMap[kind] || borderMap.info;
    el.classList.add("show");
    clearTimeout(el._t);
    el._t = setTimeout(() => el.classList.remove("show"), 4000);
  }

  async function fetchJson(url, opts = {}) {
    const fetchOpts = { ...opts };
    const headers = { ...(opts.headers || {}) };
    if (
      fetchOpts.body !== undefined &&
      fetchOpts.body !== null &&
      !(fetchOpts.body instanceof FormData) &&
      typeof fetchOpts.body !== "string"
    ) {
      fetchOpts.body = JSON.stringify(fetchOpts.body);
      if (!headers["Content-Type"]) headers["Content-Type"] = "application/json";
    } else if (typeof fetchOpts.body === "string" && !headers["Content-Type"]) {
      headers["Content-Type"] = "application/json";
    }
    fetchOpts.headers = headers;

    const res = await fetch(url, fetchOpts);
    if (res.status === 401) {
      window.location.href = "/login";
      throw new Error("Sessão expirada");
    }
    const contentType = res.headers.get("content-type") || "";
    const isJson = contentType.includes("application/json");
    if (!res.ok) {
      let detail = `Erro HTTP ${res.status}`;
      try {
        if (isJson) {
          const errData = await res.json();
          if (typeof errData.detail === "string") {
            detail = errData.detail;
          } else if (Array.isArray(errData.detail)) {
            detail = errData.detail.map((d) => `${(d.loc || []).slice(-1)[0] || "campo"}: ${d.msg}`).join("; ");
          } else if (errData.message) {
            detail = errData.message;
          }
        } else {
          const txt = await res.text();
          if (txt) detail = txt.slice(0, 240);
        }
      } catch (_) {}
      throw new Error(detail);
    }
    if (res.status === 204) return null;
    return isJson ? res.json() : res.text();
  }

  const fmt = {
    num(v, dec = 1) {
      if (v === null || v === undefined || Number.isNaN(Number(v))) return "--";
      return Number(v).toLocaleString("pt-BR", {
        minimumFractionDigits: dec,
        maximumFractionDigits: dec,
      });
    },
    int(v) {
      if (v === null || v === undefined || Number.isNaN(Number(v))) return "--";
      return Math.round(Number(v)).toLocaleString("pt-BR");
    },
    currency(v) {
      if (v === null || v === undefined || Number.isNaN(Number(v))) return "R$ --";
      return Number(v).toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
    },
    pct(v, dec = 0) {
      if (v === null || v === undefined || Number.isNaN(Number(v))) return "--";
      return `${fmt.num(v, dec)}%`;
    },
    signed(v, dec = 2, suffix = "") {
      if (v === null || v === undefined || Number.isNaN(Number(v))) return "--";
      const n = Number(v);
      const sign = n > 0 ? "+" : "";
      return `${sign}${fmt.num(n, dec)}${suffix}`;
    },
    date(iso) {
      if (!iso) return "--";
      if (/^\d{4}-\d{2}-\d{2}$/.test(iso)) {
        const [y, m, d] = iso.split("-");
        return `${d}/${m}/${y}`;
      }
      const dt = new Date(iso);
      if (Number.isNaN(dt.getTime())) return String(iso);
      return dt.toLocaleDateString("pt-BR");
    },
    dateTime(iso) {
      if (!iso) return "--";
      const dt = new Date(iso);
      if (Number.isNaN(dt.getTime())) return String(iso);
      return dt.toLocaleString("pt-BR", {
        day: "2-digit", month: "2-digit", year: "2-digit",
        hour: "2-digit", minute: "2-digit",
      });
    },
    todayIso() {
      const d = new Date();
      const y = d.getFullYear();
      const m = String(d.getMonth() + 1).padStart(2, "0");
      const day = String(d.getDate()).padStart(2, "0");
      return `${y}-${m}-${day}`;
    },
    duration(totalSec) {
      const s = Math.max(0, Math.floor(Number(totalSec) || 0));
      const h = Math.floor(s / 3600);
      const m = Math.floor((s % 3600) / 60);
      const sec = s % 60;
      const mm = String(m).padStart(2, "0");
      const ss = String(sec).padStart(2, "0");
      return h > 0 ? `${String(h).padStart(2, "0")}:${mm}:${ss}` : `${mm}:${ss}`;
    },
  };

  function rarityClass(rarity) {
    const k = String(rarity || "comum")
      .toLowerCase()
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "");
    if (k.includes("lend")) return "m-rarity-lendario";
    if (k.includes("epic")) return "m-rarity-epico";
    if (k.includes("incom")) return "m-rarity-incomum";
    if (k.includes("rar")) return "m-rarity-raro";
    return "m-rarity-comum";
  }

  function rankFromRating(rating) {
    if (rating === null || rating === undefined || Number.isNaN(Number(rating))) return null;
    const r = Number(rating);
    if (r >= 9.5) return { label: "S+", cls: "m-rank-sp" };
    if (r >= 8.5) return { label: "S", cls: "m-rank-s" };
    if (r >= 7.5) return { label: "A", cls: "m-rank-a" };
    if (r >= 6.0) return { label: "B", cls: "m-rank-b" };
    if (r >= 4.5) return { label: "C", cls: "m-rank-c" };
    return { label: "D", cls: "m-rank-d" };
  }

  function rankBadgeHtml(rating) {
    const rk = rankFromRating(rating);
    if (!rk) return "";
    return `<span class="m-rank ${rk.cls}">${rk.label}</span>`;
  }

  function starsHtml(val, max = 5) {
    const n = Math.max(0, Math.min(max, Math.round(Number(val) || 0)));
    return `<span class="m-stars" title="Afinidade ${n}/${max}">${"★".repeat(n)}<span class="dim">${"★".repeat(max - n)}</span></span>`;
  }

  function aiBtnAttrs(featureLabel = "Recurso IA") {
    if (state.aiConfigured) return "";
    return `disabled title="${esc(featureLabel)} indisponível: configure a chave Gemini na aba Quíron AI"`;
  }

  const AI_FIELD_LABELS = {
    original_food: "Alimento original",
    portion_g: "Porção (g)",
    estimated_cost_brl: "Custo estimado",
    kcal_diff: "Diferença kcal",
    protein_diff: "Diferença proteína",
    pros: "Por que funciona",
    how_to_prepare: "Preparo rápido",
    tip: "Dica Quíron AI",
    summary: "Resumo",
    executive_summary: "Resumo Executivo",
    weight_analysis: "Tendência de Peso",
    nutrition_analysis: "Nutrição & Custo",
    training_analysis: "Treinos & Maestria (P/E)",
    practical_adjustments: "Ajustes Práticos",
    next_action: "Próximo Passo",
    recommended_action: "Ação Recomendada",
    verdict: "Veredito Técnico",
    overall_assessment: "Avaliação Geral",
    suggested_day: "Dia Sugerido",
    recovery_note: "Recuperação",
    notes: "Observações",
  };

  function _deltaBadge(val, suffix, invert = false) {
    if (val === null || val === undefined || Number.isNaN(Number(val))) return "";
    const n = Number(val);
    const sign = n > 0 ? "+" : "";
    const cls = n === 0 ? "" : ((n > 0) !== invert ? "ok" : "warn");
    return `<span class="m-badge ${cls}">${sign}${fmt.num(n, suffix === " kcal" ? 0 : 1)}${suffix}</span>`;
  }

  function renderAiResultHtml(title, data, opts = {}) {
    if (!data) return `<div class="m-ai-output"><h4>${esc(title)}</h4><p class="m-muted">Sem retorno.</p></div>`;
    if (typeof data === "string") {
      return `<div class="m-ai-output"><h4>${esc(title)}</h4><p style="white-space:pre-wrap;margin:0">${esc(data)}</p></div>`;
    }

    const isEnvelope = typeof data === "object" && (
      "data" in data || "offline" in data || "ok" in data || "error" in data
    );
    const ok = isEnvelope ? data.ok !== false : true;
    const offline = Boolean(isEnvelope && data.offline);
    const cached = Boolean(data.cached);
    const modelUsed = data.model_used || "";
    const errText = isEnvelope && data.error ? String(data.error) : "";
    const payload = (isEnvelope && data.data && typeof data.data === "object")
      ? data.data
      : (data.result && typeof data.result === "object" ? data.result : data);

    // Status pills no cabeçalho
    const pills = [];
    if (ok && !offline) {
      pills.push(`<span class="m-badge ok">● Gemini${modelUsed ? ` · ${esc(modelUsed)}` : ""}</span>`);
      if (data.fallback_model_used) {
        pills.push(`<span class="m-badge info">Auto-fallback</span>`);
      }
    } else if (offline) {
      pills.push(`<span class="m-badge warn">⚡ Orientação Local</span>`);
    }
    if (cached) {
      pills.push(`<span class="m-badge purple">Cache</span>`);
    }

    const retryBtn = opts.retryOnClick
      ? `<button type="button" class="small" onclick="${esc(opts.retryOnClick)}">↻ Tentar novamente</button>`
      : "";

    const noticeBanner = (!ok || errText)
      ? `<div class="m-ai-notice">${esc(errText || "Serviço Gemini temporariamente indisponível — exibindo orientação local.")}</div>`
      : "";

    let bodyHtml = "";

    // 1) Substituições Econômicas (swaps)
    if (Array.isArray(payload.swaps)) {
      const orig = payload.original_food ? `<div class="m-ai-subhead">Alternativas para <strong>${esc(payload.original_food)}</strong></div>` : "";
      const cards = payload.swaps.map((sw) => `
        <div class="m-ai-card-item">
          <div class="m-row-between" style="gap:8px;margin-bottom:6px">
            <strong style="font-size:0.92rem;color:var(--text)">${esc(sw.name || sw.food_name || "Opção")}</strong>
            <div class="m-row" style="gap:5px">
              ${sw.portion_g !== undefined ? `<span class="m-badge info">${fmt.int(sw.portion_g)} g</span>` : ""}
              ${sw.estimated_cost_brl !== undefined ? `<span class="m-badge ok">${fmt.currency(sw.estimated_cost_brl)}</span>` : ""}
            </div>
          </div>
          <div class="m-row" style="gap:5px;margin-bottom:6px">
            ${_deltaBadge(sw.kcal_diff, " kcal", true)}
            ${_deltaBadge(sw.protein_diff, "g P", false)}
          </div>
          ${sw.pros ? `<div class="m-ai-line">✓ ${esc(sw.pros)}</div>` : ""}
          ${sw.how_to_prepare ? `<div class="m-ai-prep">👨‍🍳 ${esc(sw.how_to_prepare)}</div>` : ""}
        </div>
      `).join("");
      const tip = payload.tip ? `<div class="m-ai-tip">💡 ${esc(payload.tip)}</div>` : "";
      bodyHtml = `${orig}<div class="m-ai-cards-grid">${cards || `<div class="m-muted">Nenhuma troca retornada.</div>`}</div>${tip}`;
    }
    // 2) Briefing Semanal Executivo (executive_summary + practical_adjustments)
    else if (payload.executive_summary || Array.isArray(payload.practical_adjustments)) {
      const period = payload.period_label ? `<div class="m-xs" style="margin-bottom:6px">${esc(payload.period_label)}</div>` : "";
      const execBox = payload.executive_summary
        ? `<div class="m-ai-lead">${esc(payload.executive_summary)}</div>`
        : "";
      const pillars = [
        { k: "weight_analysis", ico: "⚖️", label: "Peso" },
        { k: "nutrition_analysis", ico: "🥗", label: "Nutrição" },
        { k: "training_analysis", ico: "🏋️", label: "Treinos (P/E)" },
      ].filter((p) => payload[p.k]).map((p) => `
        <div class="m-ai-card-item">
          <div class="m-xs" style="font-weight:700;text-transform:uppercase;color:var(--accent);margin-bottom:4px">${p.label}</div>
          <div class="m-ai-line">${esc(payload[p.k])}</div>
        </div>
      `).join("");
      const adjs = Array.isArray(payload.practical_adjustments) && payload.practical_adjustments.length
        ? `<div class="m-ai-subhead" style="margin-top:10px">Ajustes práticos para a próxima semana</div>
           <div class="m-stack" style="gap:7px">
             ${payload.practical_adjustments.map((a, idx) => `
               <div class="m-ai-card-item">
                 <div class="m-row-between" style="margin-bottom:4px">
                   <strong>${idx + 1}. ${esc(a.area || a.title || "Ajuste")}</strong>
                   ${a.expected_impact ? `<span class="m-badge ok">${esc(a.expected_impact)}</span>` : ""}
                 </div>
                 <div class="m-ai-line">${esc(a.action || a.recommendation || "")}</div>
               </div>
             `).join("")}
           </div>`
        : "";
      bodyHtml = `${period}${execBox}${pillars ? `<div class="m-ai-cards-grid" style="margin-top:8px">${pillars}</div>` : ""}${adjs}`;
    }
    // 3) Pergunta Livre Co-Piloto (answer)
    else if (typeof payload.answer === "string") {
      const hl = Array.isArray(payload.highlights) && payload.highlights.length
        ? `<ul class="m-ai-list">${payload.highlights.map((h) => `<li>${esc(h)}</li>`).join("")}</ul>`
        : "";
      const nextAct = payload.next_action
        ? `<div class="m-ai-tip">🎯 <strong>Próximo passo:</strong> ${esc(payload.next_action)}</div>`
        : "";
      bodyHtml = `<div class="m-ai-lead" style="white-space:pre-wrap">${esc(payload.answer)}</div>${hl}${nextAct}`;
    }
    // 4) Sommelier IA (suggestions)
    else if (Array.isArray(payload.suggestions) && payload.suggestions.length && (payload.suggestions[0].blend_id || payload.suggestions[0].blend_name)) {
      const intro = payload.note || payload.summary || "";
      const cards = payload.suggestions.map((s) => `
        <div class="m-ai-card-item">
          <div class="m-row-between" style="margin-bottom:5px">
            <strong>🍵 ${esc(s.blend_name || s.name || s.blend_id)}</strong>
            <div class="m-row" style="gap:5px">
              ${s.blend_id ? `<span class="m-badge purple">${esc(s.blend_id)}</span>` : ""}
              ${s.caffeine ? `<span class="m-badge ${String(s.caffeine).toLowerCase() === "zero" ? "ok" : "warn"}">${esc(s.caffeine)}</span>` : ""}
            </div>
          </div>
          ${s.reason || s.why ? `<div class="m-ai-line">${esc(s.reason || s.why)}</div>` : ""}
          ${s.serve_mode || s.serving_tip ? `<div class="m-ai-prep">☕ ${esc(s.serve_mode || s.serving_tip)}</div>` : ""}
        </div>
      `).join("");
      bodyHtml = `${intro ? `<div class="m-ai-lead">${esc(intro)}</div>` : ""}<div class="m-ai-cards-grid">${cards}</div>`;
    }
    // 5) Otimizar Micronutrientes (adjustments / recommendations)
    else if (Array.isArray(payload.adjustments)) {
      const intro = payload.summary ? `<div class="m-ai-lead">${esc(payload.summary)}</div>` : "";
      const cards = payload.adjustments.map((a) => `
        <div class="m-ai-card-item">
          <div class="m-row-between" style="margin-bottom:5px">
            <strong>${esc(a.nutrient || a.micro || "Micronutriente")}</strong>
            <div class="m-row" style="gap:5px">
              ${a.priority ? `<span class="m-badge ${String(a.priority).toLowerCase().includes("alt") ? "err" : "info"}">${esc(a.priority)}</span>` : ""}
              ${a.estimated_daily_cost_brl !== undefined ? `<span class="m-badge ok">${fmt.currency(a.estimated_daily_cost_brl)}/dia</span>` : ""}
            </div>
          </div>
          ${a.suggestion || a.food_suggestion ? `<div class="m-ai-line"><strong>Ajuste:</strong> ${esc(a.suggestion || a.food_suggestion)}${a.portion ? ` (${esc(a.portion)})` : ""}</div>` : ""}
          ${a.rationale || a.reason ? `<div class="m-ai-prep">${esc(a.rationale || a.reason)}</div>` : ""}
        </div>
      `).join("");
      const tip = payload.tip ? `<div class="m-ai-tip">💡 ${esc(payload.tip)}</div>` : "";
      bodyHtml = `${intro}<div class="m-ai-cards-grid">${cards}</div>${tip}`;
    }
    // 6) Coach Técnico de Treino / Debriefing / Roadmap 4 Semanas / Swap
    else if (Array.isArray(payload.weeks) && payload.weeks.length) {
      const head = payload.skill_name || payload.goal || payload.title || "";
      const summary = payload.summary || payload.rationale || payload.current_status || "";
      const weeksHtml = payload.weeks.map((w, idx) => `
        <div class="m-ai-card-item">
          <div class="m-row-between" style="margin-bottom:4px">
            <strong>Semana ${w.week ?? idx + 1}${w.focus ? ` — ${esc(w.focus)}` : ""}</strong>
            ${w.target_p || w.target_e ? `<span class="m-badge info">P ${esc(w.target_p ?? "--")} • E≥${esc(w.target_e ?? 8)}</span>` : ""}
          </div>
          ${w.band_guidance ? `<div class="m-xs" style="color:var(--accent);margin-bottom:4px">Band: ${esc(w.band_guidance)}</div>` : ""}
          ${Array.isArray(w.drills) ? `<ul class="m-ai-list">${w.drills.map((d) => `<li>${esc(typeof d === "string" ? d : `${d.exercise_name || d.exercise_id || ""}: ${d.sets || ""}×${d.reps_or_sec || d.target || ""} ${d.notes || ""}`)}</li>`).join("")}</ul>` : ""}
          ${w.prescription ? `<div class="m-ai-line">${esc(w.prescription)}</div>` : ""}
          ${w.checkpoint ? `<div class="m-ai-prep">✓ Checkpoint: ${esc(w.checkpoint)}</div>` : ""}
        </div>
      `).join("");
      const tip = payload.safety_note || payload.tip ? `<div class="m-ai-tip">🛡️ ${esc(payload.safety_note || payload.tip)}</div>` : "";
      bodyHtml = `${head ? `<div class="m-ai-subhead">Meta: <strong>${esc(head)}</strong></div>` : ""}${summary ? `<div class="m-ai-lead">${esc(summary)}</div>` : ""}<div class="m-ai-cards-grid">${weeksHtml}</div>${tip}`;
    }
    else if (Array.isArray(payload.next_session_targets)) {
      const verdict = payload.summary || payload.overall_assessment || payload.verdict || "";
      const rows = payload.next_session_targets.map((t) => `
        <div class="m-ai-card-item">
          <div class="m-row-between" style="margin-bottom:4px">
            <strong>${esc(t.exercise || t.exercise_name || "Exercício")}</strong>
            ${t.target_reps || t.goal ? `<span class="m-badge info">${esc(t.target_reps || t.goal)}</span>` : ""}
          </div>
          ${t.technical_focus || t.focus ? `<div class="m-ai-line">🎯 ${esc(t.technical_focus || t.focus)}</div>` : ""}
        </div>
      `).join("");
      const highlights = Array.isArray(payload.highlights) && payload.highlights.length
        ? `<ul class="m-ai-list">${payload.highlights.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : "";
      const warnings = Array.isArray(payload.warnings) && payload.warnings.length
        ? `<div class="m-ai-notice">${payload.warnings.map((w) => esc(w)).join(" • ")}</div>` : "";
      bodyHtml = `${verdict ? `<div class="m-ai-lead">${esc(verdict)}</div>` : ""}${warnings}${highlights}<div class="m-ai-cards-grid" style="margin-top:8px">${rows}</div>`;
    }
    // 6b) Ajuste Inteligente da Salada Mix (portion_adjustments / substitutions)
    else if (Array.isArray(payload.portion_adjustments) || Array.isArray(payload.substitutions)) {
      const sumBox = payload.summary ? `<div class="m-ai-lead">${esc(payload.summary)}</div>` : "";
      const impacts = Array.isArray(payload.micro_impact) && payload.micro_impact.length
        ? `<ul class="m-ai-list" style="margin-bottom:8px">${payload.micro_impact.map((m) => `<li>${esc(m)}</li>`).join("")}</ul>`
        : "";
      const adjs = Array.isArray(payload.portion_adjustments) && payload.portion_adjustments.length
        ? `
          <div class="m-row-between" style="margin:8px 0 6px">
            <div class="m-ai-subhead" style="margin:0">⚖️ Ajustes nos itens que você tem</div>
            ${opts.applySaladOnClick ? `<button type="button" class="small btn-ok" onclick="${esc(opts.applySaladOnClick)}">⚡ Aplicar porções (Almoço + Jantar)</button>` : ""}
          </div>
          <div class="m-ai-cards-grid">
            ${payload.portion_adjustments.map((a) => `
              <div class="m-ai-card-item">
                <div class="m-row-between" style="margin-bottom:4px">
                  <strong>${esc(a.food_name || a.food_id)}</strong>
                  <span class="m-badge info">${fmt.int(a.current_qty_g)}g → <strong>${fmt.int(a.suggested_qty_g)}g</strong></span>
                </div>
                <div class="m-ai-line">${esc(a.reason || "")}</div>
              </div>
            `).join("")}
          </div>
        `
        : "";
      const subs = Array.isArray(payload.substitutions) && payload.substitutions.length
        ? `
          <div class="m-ai-subhead" style="margin-top:10px">🛒 Substituições baratas (se for à feira/mercado)</div>
          <div class="m-ai-cards-grid">
            ${payload.substitutions.map((s) => `
              <div class="m-ai-card-item">
                <div class="m-row-between" style="margin-bottom:4px">
                  <strong>${esc(s.substitute || "Opção")}</strong>
                  <div class="m-row" style="gap:4px">
                    ${s.portion_g !== undefined ? `<span class="m-badge">${fmt.int(s.portion_g)} g</span>` : ""}
                    ${s.estimated_cost_brl !== undefined ? `<span class="m-badge ok">${fmt.currency(s.estimated_cost_brl)}</span>` : ""}
                  </div>
                </div>
                <div class="m-xs" style="margin-bottom:3px">No lugar de: ${esc(s.missing_item || "")}</div>
                <div class="m-ai-line">${esc(s.reason || "")}</div>
              </div>
            `).join("")}
          </div>
        `
        : "";
      const prepTip = payload.prep_tip ? `<div class="m-ai-tip">🥗 ${esc(payload.prep_tip)}</div>` : "";
      bodyHtml = `${sumBox}${impacts}${adjs}${subs}${prepTip}`;
    }
    // 7) Fallback estruturado limpo em PT-BR (nunca imprime chaves de envelope cruas)
    else {
      const skipKeys = new Set(["ok", "offline", "configured", "error", "model_used", "fallback_model_used", "cached", "cached_at", "cache_key", "feature", "created_at"]);
      const renderVal = (val) => {
        if (val === null || val === undefined || val === "") return "";
        if (Array.isArray(val)) {
          if (!val.length) return "";
          return `<ul class="m-ai-list">${val.map((item) => {
            if (typeof item === "object" && item !== null) {
              const line = Object.entries(item)
                .filter(([, v]) => v !== null && v !== undefined && v !== "")
                .map(([k, v]) => `<strong>${esc(AI_FIELD_LABELS[k] || k.replace(/_/g, " "))}:</strong> ${esc(typeof v === "object" ? JSON.stringify(v) : v)}`)
                .join(" • ");
              return `<li>${line}</li>`;
            }
            return `<li>${esc(item)}</li>`;
          }).join("")}</ul>`;
        }
        if (typeof val === "object") {
          return `<div class="m-ai-card-item">${Object.entries(val)
            .filter(([, v]) => v !== null && v !== undefined && v !== "")
            .map(([k, v]) => `<div class="m-ai-line"><strong>${esc(AI_FIELD_LABELS[k] || k.replace(/_/g, " "))}:</strong> ${renderVal(v)}</div>`)
            .join("")}</div>`;
        }
        return `<span style="white-space:pre-wrap">${esc(val)}</span>`;
      };
      const blocks = [];
      for (const [k, v] of Object.entries(payload)) {
        if (skipKeys.has(k) || v === null || v === undefined || v === "") continue;
        const label = AI_FIELD_LABELS[k] || k.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
        blocks.push(`<div class="m-ai-block"><div class="m-xs" style="text-transform:uppercase;color:var(--accent);font-weight:700;margin-bottom:3px">${esc(label)}</div><div>${renderVal(v)}</div></div>`);
      }
      bodyHtml = blocks.join("") || `<p class="m-muted">Resposta vazia.</p>`;
    }

    return `
      <div class="m-ai-output ${offline ? "is-offline" : ""}">
        <div class="m-row-between" style="gap:8px;margin-bottom:8px">
          <h4 style="margin:0">${esc(title)}</h4>
          <div class="m-row" style="gap:6px">${pills.join("")}${retryBtn}</div>
        </div>
        ${noticeBanner}
        ${bodyHtml}
      </div>
    `;
  }

  /* ---------- Generic Reusable Modal ---------- */

  function ensureModal() {
    let bd = document.getElementById("maestriModalBackdrop");
    if (!bd) {
      bd = document.createElement("div");
      bd.id = "maestriModalBackdrop";
      bd.className = "m-modal-backdrop";
      bd.innerHTML = `
        <div class="m-modal" id="maestriModalDialog" role="dialog" aria-modal="true">
          <div class="modal-head">
            <h3 id="maestriModalTitle"></h3>
            <button type="button" class="small" id="maestriModalClose" aria-label="Fechar">✕</button>
          </div>
          <div id="maestriModalBody"></div>
        </div>
      `;
      document.body.appendChild(bd);
      bd.addEventListener("click", (e) => {
        if (e.target === bd) closeModal();
      });
      document.getElementById("maestriModalClose").addEventListener("click", closeModal);
      document.addEventListener("keydown", (e) => {
        if (e.key === "Escape" && bd.classList.contains("open")) closeModal();
      });
    }
    return bd;
  }

  function openModal({ title = "", html = "", size = "", onMount = null } = {}) {
    const bd = ensureModal();
    const dlg = document.getElementById("maestriModalDialog");
    dlg.className = `m-modal${size ? " " + size : ""}`;
    document.getElementById("maestriModalTitle").textContent = title;
    const body = document.getElementById("maestriModalBody");
    body.innerHTML = html;
    bd.classList.add("open");
    if (typeof onMount === "function") {
      try { onMount(body, closeModal); } catch (err) { console.error("Modal onMount error:", err); }
    }
  }

  function closeModal() {
    const bd = document.getElementById("maestriModalBackdrop");
    if (bd) bd.classList.remove("open");
  }

  /* ---------- AI Status Sync ---------- */

  async function refreshAiStatus() {
    try {
      const cfg = await fetchJson("/api/maestri/ai/config");
      state.aiConfig = cfg;
      state.aiConfigured = Boolean(cfg && cfg.configured);
    } catch (_) {
      state.aiConfigured = false;
    }
    document.querySelectorAll("[data-ai-status-dot]").forEach((dot) => {
      dot.classList.toggle("offline", !state.aiConfigured);
    });
    window.dispatchEvent(new CustomEvent("maestri:ai-status", { detail: { configured: state.aiConfigured, config: state.aiConfig } }));
    return state.aiConfigured;
  }

  /* ---------- Tab Router (Lazy Loading) ---------- */

  function getModuleLoader(tab) {
    const map = {
      biometrics: () => window.MaestriBiometrics && window.MaestriBiometrics.load,
      nutrition: () => window.MaestriNutrition && window.MaestriNutrition.load,
      workouts: () => window.MaestriWorkouts && window.MaestriWorkouts.load,
      chadex: () => window.MaestriChadex && window.MaestriChadex.load,
      copilot: () => window.MaestriCopilot && window.MaestriCopilot.load,
    };
    return map[tab] ? map[tab]() : null;
  }

  function switchTab(tab, opts = {}) {
    const target = VIEW_IDS[tab] ? tab : "scale";
    state.activeTab = target;

    Object.entries(VIEW_IDS).forEach(([key, id]) => {
      const el = document.getElementById(id);
      if (!el) return;
      const isActive = key === target;
      el.classList.toggle("active", isActive);
      el.style.display = isActive ? "block" : "none";
    });

    document.querySelectorAll("[data-tab], [data-maestri-tab]").forEach((btn) => {
      const bTab = btn.getAttribute("data-tab") || btn.getAttribute("data-maestri-tab");
      btn.classList.toggle("active", bTab === target);
    });

    if (opts.updateHash !== false) {
      const nextHash = target === "scale" ? "#scale" : `#${target}`;
      if (window.location.hash !== nextHash) {
        try { history.replaceState(null, "", nextHash); } catch (_) {}
      }
    }

    const loader = getModuleLoader(target);
    if (loader && (opts.force || !state.loadedTabs[target])) {
      state.loadedTabs[target] = true;
      Promise.resolve(loader({ force: Boolean(opts.force) })).catch((err) => {
        console.error(`Erro ao carregar aba ${target}:`, err);
        showToast(`Erro ao carregar ${target}: ${err.message}`, "err");
      });
    }

    if (target === "scale" && typeof window.refreshMeasurements === "function" && opts.force) {
      window.refreshMeasurements().catch(() => {});
    }
  }

  function markAllStale(exceptTab = null) {
    Object.keys(VIEW_IDS).forEach((k) => {
      if (k !== "scale" && k !== exceptTab) state.loadedTabs[k] = false;
    });
  }

  function init() {
    // Bind any top/bottom nav buttons that declare data-tab or data-maestri-tab
    document.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-maestri-tab], .maestri-tab-btn[data-tab], .maestri-bnav-btn[data-tab]");
      if (!btn) return;
      const tab = btn.getAttribute("data-maestri-tab") || btn.getAttribute("data-tab");
      if (tab && VIEW_IDS[tab]) {
        e.preventDefault();
        switchTab(tab);
      }
    });

    refreshAiStatus();

    const hashTab = (window.location.hash || "").replace(/^#/, "").trim();
    if (hashTab && VIEW_IDS[hashTab] && document.getElementById(VIEW_IDS[hashTab])) {
      switchTab(hashTab, { updateHash: false });
    } else if (document.getElementById("view-scale")) {
      switchTab("scale", { updateHash: false });
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    setTimeout(init, 0);
  }

  window.MaestriAPI = {
    state,
    fetchJson,
    showToast,
    esc,
    fmt,
    rarityClass,
    rankFromRating,
    rankBadgeHtml,
    starsHtml,
    aiBtnAttrs,
    renderAiResultHtml,
    openModal,
    closeModal,
    switchTab,
    markAllStale,
    refreshAiStatus,
  };

  // Global shortcut if HTML uses onclick="switchTab('nutrition')"
  window.switchTab = switchTab;
})();
