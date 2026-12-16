/* ==========================================================================
   Quíron Core — Temas (4), Ícones Lucide, HTTP Helper, Formatadores & Modal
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

  const THEME_STORAGE_KEY = "quiron_theme";
  const THEMES = [
    { id: "light-sage", label: "Claro · Sálvia", mode: "light", bg: "#f7f7f5", accent: "#1e825e" },
    { id: "light-sand", label: "Claro · Areia", mode: "light", bg: "#f6f3ee", accent: "#ad5e26" },
    { id: "dark-graphite", label: "Escuro · Grafite", mode: "dark", bg: "#111214", accent: "#3eb489" },
    { id: "dark-amber", label: "Escuro · Âmbar", mode: "dark", bg: "#121110", accent: "#c9954e" },
  ];

  const ICONS = {
    scale: '<path d="M4 7h16v12a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V7z"/><path d="M9 11a3 3 0 0 1 6 0"/><path d="M12 11l1.5-1.5"/>',
    body: '<path d="M3 12h4l3-7 4 14 3-7h4"/>',
    nutrition: '<path d="M11 20A7 7 0 0 1 9.8 6.1C15.5 5 17 4.48 19 2c1 2 2 4.18 2 8 0 5.5-4.78 10-10 10z"/><path d="M2 21c0-3 1.85-5.36 5.08-6C9.5 14.52 12 13 13 12"/>',
    workouts: '<path d="M6.5 6.5v11M17.5 6.5v11M3 9.5v5M21 9.5v5M6.5 12h11"/>',
    tea: '<path d="M17 8h1a4 4 0 1 1 0 8h-1"/><path d="M3 8h14v9a4 4 0 0 1-4 4H7a4 4 0 0 1-4-4V8z"/><path d="M6 2v3M10 2v3M14 2v3"/>',
    assistant: '<path d="M18.36 10.64A7.5 7.5 0 1 1 13.36 5.64"/><path d="M12 12l6.5-6.5"/><path d="M15 5.5h3.5V9"/><path d="M15.5 15.5L19 19"/>',
    message: '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
    more: '<circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/><circle cx="5" cy="12" r="1"/>',
    settings: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9c.26.6.85 1 1.51 1H21a2 2 0 0 1 0 4h-.09c-.66 0-1.25.4-1.51 1z"/>',
    sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/>',
    moon: '<path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/>',
    check: '<polyline points="20 6 9 17 4 12"/>',
    plus: '<line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/>',
    x: '<line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/>',
    edit: '<path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/><path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/>',
    trash: '<polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6M14 11v6"/><path d="M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2"/>',
    refresh: '<polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/>',
    clock: '<circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>',
    play: '<polygon points="5 3 19 12 5 21 5 3"/>',
    pause: '<rect x="6" y="4" width="4" height="16"/><rect x="14" y="4" width="4" height="16"/>',
    droplet: '<path d="M12 2.69l5.66 5.66a8 8 0 1 1-11.31 0z"/>',
    camera: '<path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z"/><circle cx="12" cy="13" r="4"/>',
    download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/>',
    upload: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" y1="3" x2="12" y2="15"/>',
    user: '<path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>',
    sliders: '<line x1="4" y1="21" x2="4" y2="14"/><line x1="4" y1="10" x2="4" y2="3"/><line x1="12" y1="21" x2="12" y2="12"/><line x1="12" y1="8" x2="12" y2="3"/><line x1="20" y1="21" x2="20" y2="16"/><line x1="20" y1="12" x2="20" y2="3"/><line x1="1" y1="14" x2="7" y2="14"/><line x1="9" y1="8" x2="15" y2="8"/><line x1="17" y1="16" x2="23" y2="16"/>',
    logout: '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><polyline points="16 17 21 12 16 7"/><line x1="21" y1="12" x2="9" y2="12"/>',
    chevronDown: '<polyline points="6 9 12 15 18 9"/>',
    chevronRight: '<polyline points="9 18 15 12 9 6"/>',
    chevronLeft: '<polyline points="15 18 9 12 15 6"/>',
    swap: '<polyline points="17 1 21 5 17 9"/><path d="M3 11V9a4 4 0 0 1 4-4h14"/><polyline points="7 23 3 19 7 15"/><path d="M21 13v2a4 4 0 0 1-4 4H3"/>',
    alert: '<circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="12"/><line x1="12" y1="16" x2="12.01" y2="16"/>',
  };

  function icon(name, cls = "") {
    const body = ICONS[name] || ICONS.info || ICONS.alert;
    return `<svg class="q-ico${cls ? " " + cls : ""}" viewBox="0 0 24 24" aria-hidden="true">${body}</svg>`;
  }

  function getTheme() {
    try {
      const saved = localStorage.getItem(THEME_STORAGE_KEY);
      if (THEMES.some((t) => t.id === saved)) return saved;
    } catch (_) {}
    return "light-sage";
  }

  const BRAND_VER = "20261215e";

  function brandIconUrl(themeId) {
    const id = THEMES.some((t) => t.id === themeId) ? themeId : getTheme();
    return `/static/brand/quiron-${id}.png?v=${BRAND_VER}`;
  }

  function faviconUrl(themeId) {
    const id = THEMES.some((t) => t.id === themeId) ? themeId : getTheme();
    return `/static/brand/favicon-${id}.png?v=${BRAND_VER}`;
  }

  function setTheme(themeId) {
    const target = THEMES.find((t) => t.id === themeId) || THEMES[0];
    document.documentElement.setAttribute("data-theme", target.id);
    try { localStorage.setItem(THEME_STORAGE_KEY, target.id); } catch (_) {}
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", target.bg);
    const fav = document.querySelector('link[rel="icon"]');
    if (fav) fav.setAttribute("href", faviconUrl(target.id));
    const apple = document.querySelector('link[rel="apple-touch-icon"]');
    if (apple) apple.setAttribute("href", brandIconUrl(target.id));
    const bUrl = brandIconUrl(target.id);
    document.querySelectorAll("img[data-quiron-brand]").forEach((img) => {
      if (img.getAttribute("src") !== bUrl) img.setAttribute("src", bUrl);
    });
    document.querySelectorAll("[data-theme-opt]").forEach((btn) => {
      btn.classList.toggle("active", btn.getAttribute("data-theme-opt") === target.id);
    });
    window.dispatchEvent(new CustomEvent("quiron:theme-change", { detail: target }));
    return target;
  }

  function chartTheme() {
    const cs = getComputedStyle(document.documentElement);
    const val = (k, fb) => (cs.getPropertyValue(k) || "").trim() || fb;
    const isDark = getTheme().startsWith("dark-");
    return {
      isDark,
      text: val("--text", isDark ? "#f0f1f2" : "#141618"),
      muted: val("--text-secondary", isDark ? "rgba(255,255,255,0.64)" : "rgba(17,20,18,0.64)"),
      grid: val("--border", isDark ? "rgba(255,255,255,0.08)" : "rgba(17,20,18,0.08)"),
      accent: val("--accent", "#1e825e"),
      accentSoft: val("--accent-soft", "rgba(30,130,94,0.12)"),
      warning: val("--warning", "#b37319"),
      danger: val("--danger", "#c4453d"),
      green: val("--green", "#1e825e"),
      surface: val("--surface", isDark ? "#181a1d" : "#ffffff"),
    };
  }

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

  function humanError(err) {
    const raw = String((err && err.message) || err || "").trim();
    const low = raw.toLowerCase();
    if (!raw) return "Algo não saiu como esperado. Tente novamente.";
    if (low.includes("503") || low.includes("unavailable") || low.includes("high demand")) {
      return "O assistente está temporariamente ocupado. Tente novamente em instantes.";
    }
    if (low.includes("failed to fetch") || low.includes("networkerror")) {
      return "Sem conexão com o servidor no momento. Verifique sua rede.";
    }
    if (low.includes("401") || low.includes("sessão expirada")) {
      return "Sua sessão expirou. Faça login novamente.";
    }
    if (low.includes("404")) {
      return "Item não encontrado. Atualize a tela e tente novamente.";
    }
    if (low.includes("500")) {
      return "O servidor encontrou um problema ao processar isso. Tente novamente.";
    }
    return raw.replace(/^Erro HTTP \d+:?\s*/i, "");
  }

  function skeletonHtml(blocks = 3) {
    const items = [];
    for (let i = 0; i < blocks; i++) {
      items.push(`<div class="q-skeleton block"></div>`);
    }
    return `<div class="m-stack" aria-busy="true">${items.join("")}</div>`;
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
      ok: "var(--accent)",
      err: "var(--danger)",
      warn: "var(--warning)",
      info: "var(--accent)",
    };
    el.style.borderLeftColor = borderMap[kind] || borderMap.info;
    el.classList.add("show");
    clearTimeout(el._t);
    el._t = setTimeout(() => el.classList.remove("show"), 3800);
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
          if (txt) detail = txt.slice(0, 200);
        }
      } catch (_) {}
      throw new Error(humanError(detail));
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
    if (k.includes("lend") || k.includes("espec")) return "m-rarity-lendario";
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
    return `<span class="m-stars" title="Combinação ${n}/${max}">${"★".repeat(n)}<span class="dim">${"★".repeat(max - n)}</span></span>`;
  }

  function aiBtnAttrs(featureLabel = "Assistente") {
    if (state.aiConfigured) return "";
    return `disabled title="${esc(featureLabel)} indisponível: configure a chave na aba Quíron"`;
  }

  const AI_FIELD_LABELS = {
    original_food: "Alimento original",
    portion_g: "Porção (g)",
    estimated_cost_brl: "Custo estimado",
    kcal_diff: "Diferença de calorias",
    protein_diff: "Diferença de proteína",
    pros: "Por que funciona",
    how_to_prepare: "Preparo rápido",
    tip: "Dica",
    summary: "Resumo",
    executive_summary: "Resumo da semana",
    weight_analysis: "Peso",
    nutrition_analysis: "Alimentação e custo",
    training_analysis: "Treinos",
    practical_adjustments: "Ajustes sugeridos",
    next_action: "Próximo passo",
    recommended_action: "Sugestão",
    verdict: "Avaliação",
    overall_assessment: "Avaliação geral",
    suggested_day: "Dia sugerido",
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
    const errText = isEnvelope && data.error ? humanError(data.error) : "";
    const payload = (isEnvelope && data.data && typeof data.data === "object")
      ? data.data
      : (data.result && typeof data.result === "object" ? data.result : data);

    const pills = [];
    if (offline) {
      pills.push(`<span class="m-badge warn">Sugestão local</span>`);
    }

    const retryBtn = opts.retryOnClick
      ? `<button type="button" class="small" onclick="${esc(opts.retryOnClick)}">Atualizar</button>`
      : "";

    const noticeBanner = (!ok || errText)
      ? `<div class="m-ai-notice">${esc(errText || "Assistente temporariamente ocupado — exibindo sugestão local.")}</div>`
      : "";

    let bodyHtml = "";

    if (Array.isArray(payload.swaps)) {
      const orig = payload.original_food ? `<div class="m-ai-subhead">Alternativas para <strong>${esc(payload.original_food)}</strong></div>` : "";
      const cards = payload.swaps.map((sw) => `
        <div class="m-ai-card-item">
          <div class="m-row-between" style="gap:8px;margin-bottom:6px">
            <strong>${esc(sw.name || sw.food_name || "Opção")}</strong>
            <div class="m-row" style="gap:5px">
              ${sw.portion_g !== undefined ? `<span class="m-badge">${fmt.int(sw.portion_g)} g</span>` : ""}
              ${sw.estimated_cost_brl !== undefined ? `<span class="m-badge ok">${fmt.currency(sw.estimated_cost_brl)}</span>` : ""}
            </div>
          </div>
          <div class="m-row" style="gap:5px;margin-bottom:6px">
            ${_deltaBadge(sw.kcal_diff, " kcal", true)}
            ${_deltaBadge(sw.protein_diff, "g prot.", false)}
          </div>
          ${sw.pros ? `<div class="m-ai-line">${esc(sw.pros)}</div>` : ""}
          ${sw.how_to_prepare ? `<div class="m-ai-prep">${esc(sw.how_to_prepare)}</div>` : ""}
        </div>
      `).join("");
      const tip = payload.tip ? `<div class="m-ai-tip">${esc(payload.tip)}</div>` : "";
      bodyHtml = `${orig}<div class="m-ai-cards-grid">${cards || `<div class="m-muted">Nenhuma troca sugerida.</div>`}</div>${tip}`;
    } else if (payload.executive_summary || Array.isArray(payload.practical_adjustments)) {
      const period = payload.period_label ? `<div class="m-xs" style="margin-bottom:6px">${esc(payload.period_label)}</div>` : "";
      const execBox = payload.executive_summary ? `<div class="m-ai-lead">${esc(payload.executive_summary)}</div>` : "";
      const pillars = [
        { k: "weight_analysis", label: "Peso" },
        { k: "nutrition_analysis", label: "Alimentação" },
        { k: "training_analysis", label: "Treinos" },
      ].filter((p) => payload[p.k]).map((p) => `
        <div class="m-ai-card-item">
          <div class="m-xs" style="font-weight:600;color:var(--accent);margin-bottom:4px">${p.label}</div>
          <div class="m-ai-line">${esc(payload[p.k])}</div>
        </div>
      `).join("");
      const adjs = Array.isArray(payload.practical_adjustments) && payload.practical_adjustments.length
        ? `<div class="m-ai-subhead" style="margin-top:10px">Ajustes para a próxima semana</div>
           <div class="m-stack" style="gap:8px">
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
    } else if (typeof payload.answer === "string") {
      const hl = Array.isArray(payload.highlights) && payload.highlights.length
        ? `<ul class="m-ai-list">${payload.highlights.map((h) => `<li>${esc(h)}</li>`).join("")}</ul>`
        : "";
      const nextAct = payload.next_action
        ? `<div class="m-ai-tip"><strong>Próximo passo:</strong> ${esc(payload.next_action)}</div>`
        : "";
      bodyHtml = `<div class="m-ai-lead" style="white-space:pre-wrap">${esc(payload.answer)}</div>${hl}${nextAct}`;
    } else if (Array.isArray(payload.suggestions) && payload.suggestions.length && (payload.suggestions[0].blend_id || payload.suggestions[0].blend_name)) {
      const intro = payload.note || payload.summary || "";
      const cards = payload.suggestions.map((s) => `
        <div class="m-ai-card-item">
          <div class="m-row-between" style="margin-bottom:5px">
            <strong>${esc(s.blend_name || s.name || s.blend_id)}</strong>
            <div class="m-row" style="gap:5px">
              ${s.blend_id ? `<span class="m-xs mono">${esc(s.blend_id)}</span>` : ""}
              ${s.caffeine ? `<span class="m-badge ${String(s.caffeine).toLowerCase() === "zero" ? "ok" : "warn"}">${esc(s.caffeine)}</span>` : ""}
            </div>
          </div>
          ${s.reason || s.why ? `<div class="m-ai-line">${esc(s.reason || s.why)}</div>` : ""}
          ${s.serve_mode || s.serving_tip ? `<div class="m-ai-prep">${esc(s.serve_mode || s.serving_tip)}</div>` : ""}
        </div>
      `).join("");
      bodyHtml = `${intro ? `<div class="m-ai-lead">${esc(intro)}</div>` : ""}<div class="m-ai-cards-grid">${cards}</div>`;
    } else if (Array.isArray(payload.adjustments)) {
      const intro = payload.summary ? `<div class="m-ai-lead">${esc(payload.summary)}</div>` : "";
      const cards = payload.adjustments.map((a) => `
        <div class="m-ai-card-item">
          <div class="m-row-between" style="margin-bottom:5px">
            <strong>${esc(a.nutrient || a.micro || "Nutriente")}</strong>
            <div class="m-row" style="gap:5px">
              ${a.priority ? `<span class="m-badge ${String(a.priority).toLowerCase().includes("alt") ? "err" : ""}">${esc(a.priority)}</span>` : ""}
              ${a.estimated_daily_cost_brl !== undefined ? `<span class="m-badge ok">${fmt.currency(a.estimated_daily_cost_brl)}/dia</span>` : ""}
            </div>
          </div>
          ${a.suggestion || a.food_suggestion ? `<div class="m-ai-line"><strong>Ajuste:</strong> ${esc(a.suggestion || a.food_suggestion)}${a.portion ? ` (${esc(a.portion)})` : ""}</div>` : ""}
          ${a.rationale || a.reason ? `<div class="m-ai-prep">${esc(a.rationale || a.reason)}</div>` : ""}
        </div>
      `).join("");
      const tip = payload.tip ? `<div class="m-ai-tip">${esc(payload.tip)}</div>` : "";
      bodyHtml = `${intro}<div class="m-ai-cards-grid">${cards}</div>${tip}`;
    } else if (Array.isArray(payload.weeks) && payload.weeks.length) {
      const head = payload.skill_name || payload.goal || payload.title || "";
      const summary = payload.summary || payload.rationale || payload.current_status || "";
      const weeksHtml = payload.weeks.map((w, idx) => `
        <div class="m-ai-card-item">
          <div class="m-row-between" style="margin-bottom:4px">
            <strong>Semana ${w.week ?? idx + 1}${w.focus ? ` — ${esc(w.focus)}` : ""}</strong>
            ${w.target_p || w.target_e ? `<span class="m-badge">Esforço ${esc(w.target_p ?? "--")} · Execução ≥${esc(w.target_e ?? 8)}</span>` : ""}
          </div>
          ${w.band_guidance ? `<div class="m-xs" style="color:var(--accent);margin-bottom:4px">Elástico: ${esc(w.band_guidance)}</div>` : ""}
          ${Array.isArray(w.drills) ? `<ul class="m-ai-list">${w.drills.map((d) => `<li>${esc(typeof d === "string" ? d : `${d.exercise_name || d.exercise_id || ""}: ${d.sets || ""}×${d.reps_or_sec || d.target || ""} ${d.notes || ""}`)}</li>`).join("")}</ul>` : ""}
          ${w.prescription ? `<div class="m-ai-line">${esc(w.prescription)}</div>` : ""}
          ${w.checkpoint ? `<div class="m-ai-prep">Marco: ${esc(w.checkpoint)}</div>` : ""}
        </div>
      `).join("");
      const tip = payload.safety_note || payload.tip ? `<div class="m-ai-tip">${esc(payload.safety_note || payload.tip)}</div>` : "";
      bodyHtml = `${head ? `<div class="m-ai-subhead">Meta: <strong>${esc(head)}</strong></div>` : ""}${summary ? `<div class="m-ai-lead">${esc(summary)}</div>` : ""}<div class="m-ai-cards-grid">${weeksHtml}</div>${tip}`;
    } else if (Array.isArray(payload.next_session_targets)) {
      const verdict = payload.summary || payload.overall_assessment || payload.verdict || "";
      const rows = payload.next_session_targets.map((t) => `
        <div class="m-ai-card-item">
          <div class="m-row-between" style="margin-bottom:4px">
            <strong>${esc(t.exercise || t.exercise_name || "Exercício")}</strong>
            ${t.target_reps || t.goal ? `<span class="m-badge">${esc(t.target_reps || t.goal)}</span>` : ""}
          </div>
          ${t.technical_focus || t.focus ? `<div class="m-ai-line">${esc(t.technical_focus || t.focus)}</div>` : ""}
        </div>
      `).join("");
      const highlights = Array.isArray(payload.highlights) && payload.highlights.length
        ? `<ul class="m-ai-list">${payload.highlights.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : "";
      const warnings = Array.isArray(payload.warnings) && payload.warnings.length
        ? `<div class="m-ai-notice">${payload.warnings.map((w) => esc(w)).join(" · ")}</div>` : "";
      bodyHtml = `${verdict ? `<div class="m-ai-lead">${esc(verdict)}</div>` : ""}${warnings}${highlights}<div class="m-ai-cards-grid" style="margin-top:8px">${rows}</div>`;
    } else if (Array.isArray(payload.portion_adjustments) || Array.isArray(payload.substitutions)) {
      const sumBox = payload.summary ? `<div class="m-ai-lead">${esc(payload.summary)}</div>` : "";
      const impacts = Array.isArray(payload.micro_impact) && payload.micro_impact.length
        ? `<ul class="m-ai-list" style="margin-bottom:8px">${payload.micro_impact.map((m) => `<li>${esc(m)}</li>`).join("")}</ul>`
        : "";
      const adjs = Array.isArray(payload.portion_adjustments) && payload.portion_adjustments.length
        ? `
          <div class="m-row-between" style="margin:8px 0 6px">
            <div class="m-ai-subhead" style="margin:0">Ajustes nos itens disponíveis</div>
            ${opts.applySaladOnClick ? `<button type="button" class="small primary" onclick="${esc(opts.applySaladOnClick)}">Aplicar no almoço e jantar</button>` : ""}
          </div>
          <div class="m-ai-cards-grid">
            ${payload.portion_adjustments.map((a) => `
              <div class="m-ai-card-item">
                <div class="m-row-between" style="margin-bottom:4px">
                  <strong>${esc(a.food_name || a.food_id)}</strong>
                  <span class="m-badge">${fmt.int(a.current_qty_g)}g → <strong>${fmt.int(a.suggested_qty_g)}g</strong></span>
                </div>
                <div class="m-ai-line">${esc(a.reason || "")}</div>
              </div>
            `).join("")}
          </div>
        `
        : "";
      const subs = Array.isArray(payload.substitutions) && payload.substitutions.length
        ? `
          <div class="m-ai-subhead" style="margin-top:10px">Substituições para a próxima compra</div>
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
      const prepTip = payload.prep_tip ? `<div class="m-ai-tip">${esc(payload.prep_tip)}</div>` : "";
      bodyHtml = `${sumBox}${impacts}${adjs}${subs}${prepTip}`;
    } else {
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
                .join(" · ");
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
        blocks.push(`<div class="m-ai-block"><div class="m-xs" style="font-weight:600;color:var(--accent);margin-bottom:3px">${esc(label)}</div><div>${renderVal(v)}</div></div>`);
      }
      bodyHtml = blocks.join("") || `<p class="m-muted">Sem dados para exibir.</p>`;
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
            <button type="button" class="small ghost" id="maestriModalClose" aria-label="Fechar">${icon("x", "sm")}</button>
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
        showToast(humanError(err), "err");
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
    setTheme(getTheme());

    document.addEventListener("click", (e) => {
      const themeBtn = e.target.closest("[data-theme-opt]");
      if (themeBtn) {
        e.preventDefault();
        setTheme(themeBtn.getAttribute("data-theme-opt"));
        return;
      }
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
    THEMES,
    getTheme,
    setTheme,
    brandIconUrl,
    faviconUrl,
    chartTheme,
    icon,
    skeletonHtml,
    humanError,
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

  window.switchTab = switchTab;
})();
