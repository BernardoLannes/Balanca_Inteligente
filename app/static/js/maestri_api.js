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
    return `disabled title="${esc(featureLabel)} indisponível: configure a chave Gemini na aba Co-Piloto IA"`;
  }

  function renderAiResultHtml(title, data) {
    if (!data) return `<div class="m-ai-output"><h4>${esc(title)}</h4><p class="m-muted">Sem retorno.</p></div>`;
    if (typeof data === "string") {
      return `<div class="m-ai-output"><h4>✨ ${esc(title)}</h4><p style="white-space:pre-wrap;margin:0">${esc(data)}</p></div>`;
    }
    const payload = data.result && typeof data.result === "object" ? data.result : data;
    const meta = [];
    if (data.model_used) meta.push(`Modelo: ${data.model_used}`);
    if (data.cached) meta.push("Cache local");
    const parts = [];

    const renderVal = (val) => {
      if (val === null || val === undefined || val === "") return "";
      if (Array.isArray(val)) {
        if (!val.length) return "";
        return `<ul>${val.map((item) => {
          if (typeof item === "object" && item !== null) {
            const line = Object.entries(item)
              .filter(([, v]) => v !== null && v !== undefined && v !== "")
              .map(([k, v]) => `<strong>${esc(k)}:</strong> ${esc(typeof v === "object" ? JSON.stringify(v) : v)}`)
              .join(" • ");
            return `<li>${line}</li>`;
          }
          return `<li>${esc(item)}</li>`;
        }).join("")}</ul>`;
      }
      if (typeof val === "object") {
        return `<div class="m-stack" style="gap:6px;margin-top:4px">${Object.entries(val).map(([k, v]) =>
          `<div><strong>${esc(k)}:</strong> ${renderVal(v)}</div>`
        ).join("")}</div>`;
      }
      return `<span style="white-space:pre-wrap">${esc(val)}</span>`;
    };

    const skipKeys = new Set(["model_used", "cached", "cache_key", "feature", "created_at"]);
    for (const [k, v] of Object.entries(payload)) {
      if (skipKeys.has(k) || v === null || v === undefined || v === "") continue;
      const label = k.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
      parts.push(`<div style="margin-top:8px"><div class="m-xs" style="text-transform:uppercase;color:#c4b5fd;font-weight:700">${esc(label)}</div><div>${renderVal(v)}</div></div>`);
    }

    return `
      <div class="m-ai-output">
        <div class="m-row-between">
          <h4>✨ ${esc(title)}</h4>
          ${meta.length ? `<span class="m-badge purple">${esc(meta.join(" • "))}</span>` : ""}
        </div>
        ${parts.join("") || `<p class="m-muted">Resposta vazia.</p>`}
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
