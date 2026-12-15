/* ==========================================================================
   Módulo 4: CháDex — Fluxo Linear (Hoje → Catálogo → Laboratório → Bar & Progresso)
   Sem labirintos, Ficha Única do Blend, Sommelier Contextual, Roda SVG,
   Escala de Volume, 2ª Infusão, Flash/Cold Brew, Comparador, Streak & 24 Badges
   ========================================================================== */
(function () {
  "use strict";

  const QUICK_TAGS = [
    "Perfeito",
    "Aguado/Fraco",
    "Forte Demais",
    "Amargou",
    "Doce Natural",
    "Especiaria Dominou",
    "Floral Demais",
    "Segurou Fome",
    "Refrescante",
    "Relaxante",
  ];

  const st = {
    subtab: "today", // today | catalog | lab | bar
    overview: null,
    jars: [],
    blendsPage: { total: 0, items: [] },
    filters: {
      q: "",
      base_id: "",
      architecture: "",
      prep_method: "",
      rarity: "",
      caffeine: "",
      status: "",
      flavor_family: "",
      mood: "",
      only_in_stock: false,
      high_stock_only: false,
      sort: "id",
      limit: 48,
      offset: 0,
    },
    showAdvancedFilters: false,
    viewMode: "standard", // standard | collector
    compareIds: [],
    weather: "ameno", // calor | ameno | frio | chuva
    sommelierNow: null,
    sommelierAiResult: null,
    rouletteGoal: "",
    rouletteBlend: null,
    smartChallengeResult: null,
    // Alquimista IA (Lab)
    alchemyPrompt: "",
    alchemyMode: "livre", // livre | sem_base_obrigatorio | com_base
    alchemyZeroCaf: true,
    alchemyResult: null,
    // Bancada Manual
    labItems: [],
    labName: "",
    labDesc: "",
    labPrepMethod: "",
    labWaterMl: 250,
    labPreview: null,
    // Outros fluxos IA
    refineResult: null,
    palateAiResult: null,
    restockAiResult: null,
    questsBusy: false,
    busyAction: "",
    searchDebounce: null,
    // Timer Interativo & Sessão de Preparo Persistente (localStorage + timestamps reais)
    timer: {
      tickerId: null,
      blend: null,
      steps: [],
      stepIdx: 0,
      remainingSec: 0,
      stepEndsAt: null,
      startedAt: null,
      accumulatedSec: 0,
      running: false,
      finished: false,
      volumeMl: 250,
      prepStyle: "infusao",
      infusionNumber: 1,
      coldBrewHours: 8,
      ingredientsChecked: {},
      draftRestored: false,
    },
  };

  const BREW_DRAFT_KEY = "quiron_active_brew_v1";

  function getBrewRemainingSec() {
    if (st.timer.finished) return 0;
    if (st.timer.running && st.timer.stepEndsAt) {
      return Math.max(0, Math.ceil((st.timer.stepEndsAt - Date.now()) / 1000));
    }
    return Math.max(0, Math.floor(Number(st.timer.remainingSec) || 0));
  }

  function getBrewElapsedSec() {
    const step = st.timer.steps[st.timer.stepIdx];
    const stepElapsed = step ? Math.max(0, Number(step.seconds || 0) - getBrewRemainingSec()) : 0;
    const prevDone = st.timer.steps.slice(0, st.timer.stepIdx).reduce((acc, s) => acc + Number(s.actualSec || s.seconds || 0), 0);
    return Math.max(10, Math.round(prevDone + stepElapsed));
  }

  function saveBrewDraft() {
    try {
      if (!st.timer.blend) {
        localStorage.removeItem(BREW_DRAFT_KEY);
        syncGlobalBrewPill();
        return;
      }
      const payload = {
        savedAt: Date.now(),
        blend: st.timer.blend,
        steps: st.timer.steps,
        stepIdx: st.timer.stepIdx,
        remainingSec: getBrewRemainingSec(),
        stepEndsAt: st.timer.stepEndsAt,
        startedAt: st.timer.startedAt,
        accumulatedSec: st.timer.accumulatedSec,
        running: st.timer.running,
        finished: st.timer.finished,
        volumeMl: st.timer.volumeMl,
        prepStyle: st.timer.prepStyle,
        infusionNumber: st.timer.infusionNumber,
        coldBrewHours: st.timer.coldBrewHours,
        ingredientsChecked: st.timer.ingredientsChecked || {},
      };
      localStorage.setItem(BREW_DRAFT_KEY, JSON.stringify(payload));
    } catch (_) {}
    syncGlobalBrewPill();
  }

  function clearBrewDraft() {
    if (st.timer.tickerId) {
      clearInterval(st.timer.tickerId);
      st.timer.tickerId = null;
    }
    st.timer = {
      tickerId: null,
      blend: null,
      steps: [],
      stepIdx: 0,
      remainingSec: 0,
      stepEndsAt: null,
      startedAt: null,
      accumulatedSec: 0,
      running: false,
      finished: false,
      volumeMl: 250,
      prepStyle: "infusao",
      infusionNumber: 1,
      coldBrewHours: 8,
      ingredientsChecked: {},
      draftRestored: false,
    };
    try { localStorage.removeItem(BREW_DRAFT_KEY); } catch (_) {}
    syncGlobalBrewPill();
  }

  function loadBrewDraftIfAny() {
    try {
      const raw = localStorage.getItem(BREW_DRAFT_KEY);
      if (!raw) return false;
      const d = JSON.parse(raw);
      if (!d || !d.blend || !Array.isArray(d.steps) || !d.steps.length) return false;
      if (d.savedAt && (Date.now() - Number(d.savedAt)) > 12 * 3600 * 1000) {
        localStorage.removeItem(BREW_DRAFT_KEY);
        return false;
      }
      st.timer.blend = d.blend;
      st.timer.steps = d.steps;
      st.timer.stepIdx = Math.min(Number(d.stepIdx) || 0, d.steps.length - 1);
      st.timer.stepEndsAt = d.stepEndsAt ? Number(d.stepEndsAt) : null;
      st.timer.startedAt = d.startedAt ? Number(d.startedAt) : null;
      st.timer.accumulatedSec = Number(d.accumulatedSec) || 0;
      st.timer.running = Boolean(d.running && st.timer.stepEndsAt);
      st.timer.finished = Boolean(d.finished);
      st.timer.remainingSec = getBrewRemainingSec();
      st.timer.volumeMl = Number(d.volumeMl || d.blend.water_ml || 250);
      st.timer.prepStyle = d.prepStyle || d.blend.prep_method || "infusao";
      st.timer.infusionNumber = Number(d.infusionNumber || 1);
      st.timer.coldBrewHours = Number(d.coldBrewHours || 8);
      st.timer.ingredientsChecked = d.ingredientsChecked || {};
      st.timer.draftRestored = true;

      // Se terminou enquanto a página estava fechada/recarregada, avança/finaliza certinho
      if (st.timer.running && st.timer.remainingSec <= 0) {
        _handleBrewStepComplete(false);
      } else if (st.timer.running) {
        ensureBrewTicker();
      }
      syncGlobalBrewPill();
      return true;
    } catch (_) {
      return false;
    }
  }

  function _handleBrewStepComplete(notify = true) {
    const curStep = st.timer.steps[st.timer.stepIdx];
    if (curStep) {
      curStep.completed = true;
      curStep.completedAt = new Date().toISOString();
      curStep.actualSec = curStep.seconds;
    }
    if (notify) _playSoftBeep();
    if (st.timer.stepIdx + 1 < st.timer.steps.length) {
      st.timer.stepIdx += 1;
      const nextStep = st.timer.steps[st.timer.stepIdx];
      st.timer.remainingSec = nextStep.seconds;
      st.timer.stepEndsAt = Date.now() + nextStep.seconds * 1000;
      st.timer.running = true;
      if (notify) MaestriAPI.showToast(`Próxima etapa: ${nextStep.title}`, "ok");
    } else {
      st.timer.running = false;
      st.timer.stepEndsAt = null;
      st.timer.remainingSec = 0;
      st.timer.finished = true;
      if (st.timer.tickerId) { clearInterval(st.timer.tickerId); st.timer.tickerId = null; }
      if (notify) MaestriAPI.showToast(`${st.timer.blend?.name || "Chá"} pronto! Coe e avalie para registrar.`, "ok");
    }
    saveBrewDraft();
    _syncBrewHudDom();
    if (document.getElementById("chadexTimerBody")) _renderTimerModalContent();
  }

  function ensureBrewTicker() {
    if (st.timer.tickerId) return;
    st.timer.tickerId = setInterval(() => {
      if (!st.timer.blend || !st.timer.running) {
        clearInterval(st.timer.tickerId);
        st.timer.tickerId = null;
        return;
      }
      const rem = getBrewRemainingSec();
      st.timer.remainingSec = rem;
      if (rem <= 0) {
        _handleBrewStepComplete(true);
        return;
      }
      _syncBrewHudDom();
      const modalClock = document.getElementById("chadexModalBrewClock");
      if (modalClock) modalClock.textContent = _formatTimerClock(rem);
      const modalBar = document.getElementById("chadexModalBrewBar");
      const curStep = st.timer.steps[st.timer.stepIdx];
      if (modalBar && curStep) {
        const pct = Math.min(100, Math.round(((Math.max(1, curStep.seconds) - rem) / Math.max(1, curStep.seconds)) * 100));
        modalBar.style.width = `${pct}%`;
      }
      syncGlobalBrewPill();
    }, 500);
  }

  function _syncBrewHudDom() {
    const hud = document.getElementById("chadexBrewHud");
    if (!hud || !st.timer.blend) return;
    const rem = getBrewRemainingSec();
    const clk = document.getElementById("chadexHudClock");
    if (clk) clk.textContent = st.timer.finished ? "PRONTO" : _formatTimerClock(rem);
    const bar = document.getElementById("chadexHudBar");
    const step = st.timer.steps[st.timer.stepIdx];
    if (bar && step) {
      const pct = st.timer.finished ? 100 : Math.min(100, Math.round(((Math.max(1, step.seconds) - rem) / Math.max(1, step.seconds)) * 100));
      bar.style.width = `${pct}%`;
    }
    hud.classList.toggle("is-finished", Boolean(st.timer.finished));
  }

  function syncGlobalBrewPill() {
    const active = Boolean(st.timer.blend);
    const onChadex = window.MaestriAPI && MaestriAPI.state.activeTab === "chadex";
    let pill = document.getElementById("quironBrewLivePill");
    if (!active || onChadex) {
      if (pill) pill.style.display = "none";
      return;
    }
    if (!pill) {
      pill = document.createElement("button");
      pill.id = "quironBrewLivePill";
      pill.type = "button";
      pill.className = "m-brew-live-pill";
      pill.addEventListener("click", () => {
        if (window.MaestriAPI) MaestriAPI.switchTab("chadex");
        setTimeout(() => {
          reopenActiveBrewModal();
          syncGlobalBrewPill();
        }, 80);
      });
      document.body.appendChild(pill);
    }
    const wkPill = document.getElementById("quironWorkoutLivePill");
    const hasWkPill = Boolean(wkPill && wkPill.style.display !== "none");
    pill.classList.toggle("has-workout-pill", hasWkPill);
    pill.classList.toggle("is-finished", Boolean(st.timer.finished));
    const rem = getBrewRemainingSec();
    const clk = st.timer.finished ? "Pronto!" : _formatTimerClock(rem);
    const shortName = String(st.timer.blend?.name || "Chá").slice(0, 22);
    pill.innerHTML = `<span class="m-brew-live-dot"></span><span>Chá: ${MaestriAPI.esc(shortName)} • ${clk} (${st.timer.stepIdx + 1}/${st.timer.steps.length})</span>`;
    pill.style.display = "inline-flex";
  }

  function renderActiveBrewHud() {
    if (!st.timer.blend) return "";
    const { esc } = MaestriAPI;
    const b = st.timer.blend;
    const step = st.timer.steps[st.timer.stepIdx] || st.timer.steps[0] || { title: "Preparo", seconds: 180 };
    const rem = getBrewRemainingSec();
    const pct = st.timer.finished ? 100 : Math.min(100, Math.round(((Math.max(1, step.seconds) - rem) / Math.max(1, step.seconds)) * 100));
    const totalIngs = (b.ingredients || []).length;
    const checkedIngs = (b.ingredients || []).filter((i) => st.timer.ingredientsChecked[i.id]).length;
    const usedDec = st.timer.steps.some((s) => s.isDecoction);

    return `
      <div class="m-brew-hud ${st.timer.finished ? "is-finished" : ""}" id="chadexBrewHud">
        <div style="min-width:180px;flex:1">
          <div class="m-row" style="gap:6px;flex-wrap:wrap">
            <span class="m-badge ${st.timer.finished ? "ok" : "warn"}">${st.timer.finished ? "Pronto para coar" : `Etapa ${st.timer.stepIdx + 1}/${st.timer.steps.length}`}</span>
            <strong style="font-size:0.9rem;cursor:pointer" onclick="MaestriChadex.reopenActiveBrewModal()">${esc(b.name)}</strong>
            <span class="m-xs mono">${st.timer.volumeMl}ml • ${st.timer.infusionNumber >= 2 ? `${st.timer.infusionNumber}ª inf.` : `${b.temp_c || 95}°C`}</span>
            ${totalIngs ? `<span class="m-xs">• ${checkedIngs}/${totalIngs} pesados</span>` : ""}
          </div>
          <div class="m-xs" style="margin-top:3px">${esc(step.title)}</div>
          <div class="m-progress slim" style="margin-top:5px">
            <div class="m-progress-bar ${st.timer.finished ? "ok" : "xp"}" id="chadexHudBar" style="width:${pct}%"></div>
          </div>
        </div>

        <div class="m-row" style="gap:6px;flex-wrap:wrap;align-items:center">
          <span class="m-brew-clock-sm" id="chadexHudClock">${st.timer.finished ? "PRONTO" : _formatTimerClock(rem)}</span>
          ${!st.timer.finished ? `
            <button type="button" class="small ${st.timer.running ? "btn-warn" : "primary"}" onclick="MaestriChadex.toggleTimerRun()">
              ${st.timer.running ? "Pausar" : "Iniciar"}
            </button>
            <button type="button" class="small" onclick="MaestriChadex.adjustBrewTimer(-30)">-30s</button>
            <button type="button" class="small" onclick="MaestriChadex.adjustBrewTimer(30)">+30s</button>
            <button type="button" class="small" onclick="MaestriChadex.advanceTimerStep()">${st.timer.stepIdx + 1 < st.timer.steps.length ? "Próx. etapa" : "Concluir"}</button>
          ` : ""}
          <button type="button" class="small" onclick="MaestriChadex.reopenActiveBrewModal()">Checklist</button>
          <button type="button" class="small btn-ok" onclick="MaestriChadex.finishTimerAndRate('${esc(b.id)}', ${usedDec})">Coar e Avaliar</button>
          <button type="button" class="small danger" title="Descartar preparo" onclick="MaestriChadex.discardBrewSession()">✕</button>
        </div>
      </div>
    `;
  }

  let _lastReviewData = null;

  function container() {
    return document.getElementById("view-chadex");
  }

  async function load() {
    const el = container();
    if (!el) return;
    if (!st.overview) {
      el.innerHTML = `<div class="m-card m-loading">Carregando CháDex, estoque do bar e recomendações...</div>`;
    }
    try {
      const [ov, jars, som] = await Promise.all([
        MaestriAPI.fetchJson("/api/maestri/chadex/overview"),
        MaestriAPI.fetchJson("/api/maestri/chadex/jars"),
        MaestriAPI.fetchJson(`/api/maestri/chadex/sommelier-now?weather=${encodeURIComponent(st.weather)}`).catch(() => null),
      ]);
      st.overview = ov;
      st.jars = Array.isArray(jars) ? jars : (jars.items || jars.jars || []);
      if (som) st.sommelierNow = som;
      if (st.overview.caffeine_cutoff_active) st.alchemyZeroCaf = true;
      await fetchBlends();
      render();
    } catch (err) {
      el.innerHTML = `<div class="m-card"><div class="m-alert m-alert-danger">Erro ao carregar CháDex: ${MaestriAPI.esc(err.message)}</div></div>`;
    }
  }

  async function fetchBlends() {
    const qs = new URLSearchParams();
    if (st.filters.q.trim()) qs.set("q", st.filters.q.trim());
    if (st.filters.base_id) qs.set("base_id", st.filters.base_id);
    if (st.filters.architecture) qs.set("architecture", st.filters.architecture);
    if (st.filters.prep_method) qs.set("prep_method", st.filters.prep_method);
    if (st.filters.rarity) qs.set("rarity", st.filters.rarity);
    if (st.filters.caffeine) qs.set("caffeine", st.filters.caffeine);
    if (st.filters.status) qs.set("status", st.filters.status);
    if (st.filters.flavor_family) qs.set("flavor_family", st.filters.flavor_family);
    if (st.filters.mood) qs.set("mood", st.filters.mood);
    if (st.filters.only_in_stock) qs.set("only_in_stock", "true");
    if (st.filters.high_stock_only) qs.set("high_stock_only", "true");
    if (st.filters.sort && st.filters.sort !== "id") qs.set("sort", st.filters.sort);
    qs.set("limit", String(st.filters.limit));
    qs.set("offset", String(st.filters.offset));
    const res = await MaestriAPI.fetchJson(`/api/maestri/chadex/blends?${qs.toString()}`);
    st.blendsPage = {
      total: Number(res.total || 0),
      items: Array.isArray(res.items) ? res.items : [],
    };
  }

  async function switchSubtab(tab) {
    const mapLegacy = { album: "catalog", jars: "bar", ranking: "bar", boss: "catalog" };
    st.subtab = mapLegacy[tab] || tab;
    if (tab === "boss") {
      resetFilters(false);
      st.filters.architecture = "boss_blend";
      await fetchBlends();
    }
    render();
  }

  function resetFilters(shouldFetch = true) {
    st.filters = {
      q: "",
      base_id: "",
      architecture: "",
      prep_method: "",
      rarity: "",
      caffeine: "",
      status: "",
      flavor_family: "",
      mood: "",
      only_in_stock: false,
      high_stock_only: false,
      sort: "id",
      limit: 48,
      offset: 0,
    };
    if (shouldFetch) {
      fetchBlends().then(render);
    }
  }

  async function openCatalogWithFilter(patch = {}) {
    resetFilters(false);
    Object.assign(st.filters, patch);
    st.subtab = "catalog";
    await fetchBlends();
    render();
  }

  // Atalho vindo da tela de Dieta (Assistente de Fome Noturna)
  async function openNightHungerShortcut(triggerAiDessert = false) {
    MaestriAPI.switchTab("chadex");
    if (!st.overview) await load();
    if (triggerAiDessert) {
      st.subtab = "lab";
      st.alchemyMode = "sem_base_obrigatorio";
      st.alchemyZeroCaf = true;
      st.alchemyPrompt = "Tisana sobremesa quente sem base, zero calorias e alta saciedade para cortar fome noturna no cutting";
      render();
      await runCreateAlchemy();
    } else {
      await openCatalogWithFilter({ architecture: "tisana_sem_base", caffeine: "Zero", only_in_stock: true });
      MaestriAPI.showToast("Catálogo filtrado para Tisanas Sem Base Zero Cafeína.", "ok");
    }
  }

  function activeFilterChips() {
    const chips = [];
    const wheel = st.overview?.flavor_wheel || [];
    const moods = st.overview?.mood_filters || [];
    if (st.filters.q.trim()) chips.push({ key: "q", label: `Busca: "${st.filters.q.trim()}"` });
    if (st.filters.base_id) {
      const lbl = st.filters.base_id === "SEM_BASE"
        ? "Sem Base"
        : (st.jars.find((j) => j.id === st.filters.base_id)?.short_name || st.filters.base_id);
      chips.push({ key: "base_id", label: `Reino: ${lbl}` });
    }
    if (st.filters.flavor_family) {
      const f = wheel.find((w) => w.id === st.filters.flavor_family);
      chips.push({ key: "flavor_family", label: `Família: ${f ? f.label : st.filters.flavor_family}` });
    }
    if (st.filters.mood) {
      const m = moods.find((x) => x.id === st.filters.mood);
      chips.push({ key: "mood", label: `Momento: ${m ? m.label : st.filters.mood}` });
    }
    if (st.filters.prep_method) chips.push({ key: "prep_method", label: `Preparo: ${st.filters.prep_method}` });
    if (st.filters.caffeine) chips.push({ key: "caffeine", label: `Cafeína: ${st.filters.caffeine}` });
    if (st.filters.status && st.filters.status !== "favorite") chips.push({ key: "status", label: `Status: ${st.filters.status}` });
    if (st.filters.only_in_stock) chips.push({ key: "only_in_stock", label: "Em estoque" });
    if (st.filters.high_stock_only) chips.push({ key: "high_stock_only", label: "Estoque alto" });
    return chips;
  }

  function render() {
    const el = container();
    if (!el || !st.overview) return;
    const { esc, fmt } = MaestriAPI;

    const prof = st.overview.profile || {};
    const guard = st.overview.diet_guard || {};
    const streak = st.overview.streak || {};
    const xpTotal = Number(prof.xp_total || 0);
    const nextXp = Number(prof.next_level_xp || Math.max(100, xpTotal + 100));
    const xpPct = Number(prof.level_progress_pct ?? 0);
    const lowStockCount = (st.overview.analytics?.low_stock_jars || []).length;

    const tabs = [
      { id: "today", label: "Hoje" },
      { id: "catalog", label: `Álbum (${fmt.int(prof.total_catalog || 1119)})` },
      { id: "lab", label: "Laboratório" },
      { id: "bar", label: `Bar & Progresso${lowStockCount ? ` (${lowStockCount} alerta)` : ""}` },
    ];

    let body = "";
    if (st.subtab === "today") body = renderTodayTab();
    else if (st.subtab === "catalog") body = renderCatalogTab();
    else if (st.subtab === "lab") body = renderLabTab();
    else body = renderBarTab();

    el.innerHTML = `
      <div class="m-stack">
        ${renderActiveBrewHud()}

        <!-- Cabeçalho compacto e limpo -->
        <div class="m-chadex-hero">
          <div class="m-row-between" style="margin-bottom:10px;gap:10px">
            <div>
              <div class="m-row" style="gap:8px;flex-wrap:wrap">
                <span class="m-badge purple">Nível ${prof.level ?? 1}</span>
                <strong style="font-size:1.06rem;font-family:var(--font-display)">${esc(prof.title || "Aprendiz de Infusão")}</strong>
                <span class="m-streak-badge" title="Streak flexível (1 folga/semana). Recorde: ${streak.longest_streak_days || 0}d">
                  Sequência: ${streak.current_streak_days || 0}d${streak.brewed_today ? " ✓" : ""}
                </span>
                ${prof.saved_brl > 0 ? `<span class="m-badge ok">Economia: ${fmt.currency(prof.saved_brl)}</span>` : ""}
              </div>
              <div class="m-xs" style="margin-top:4px">
                <span class="m-num">${fmt.int(xpTotal)} / ${fmt.int(nextXp)} XP</span> •
                ${prof.unlocked_count ?? 0} desbloqueados •
                ${prof.base_free_unlocked ?? 0} sem base •
                ${prof.cups_total ?? 0} preparos
              </div>
            </div>
            <div class="m-row" style="gap:6px;flex-wrap:wrap">
              ${st.overview.caffeine_cutoff_active
                ? `<span class="m-badge warn">Pós-corte (${st.overview.current_hour ?? 16}h+): prefira Zero Cafeína</span>`
                : `<span class="m-badge ok">Cafeína liberada até ${st.overview.caffeine_cutoff_hour ?? 16}h</span>`
              }
              ${guard.tannin_guard_active
                ? `<span class="m-badge err">Guardião de Ferro (${guard.minutes_since_main_meal}m pós-refeição)</span>`
                : ""
              }
            </div>
          </div>
          <div class="m-progress slim">
            <div class="m-progress-bar xp" style="width:${xpPct}%"></div>
          </div>
          ${guard.tannin_guard_active ? `
            <div class="m-alert m-alert-warn" style="margin-top:10px;margin-bottom:0;font-size:0.79rem">
              <span>${esc(guard.tannin_warning_message)}</span>
              <button type="button" class="small" onclick="MaestriChadex.openCatalogWithFilter({ architecture: 'tisana_sem_base', caffeine: 'Zero' })">Ver Tisanas Sem Base</button>
            </div>
          ` : ""}
        </div>

        <div class="m-subtabs">
          ${tabs.map((t) => `
            <button type="button" class="m-subtab-btn ${st.subtab === t.id ? "active" : ""}" onclick="MaestriChadex.switchSubtab('${t.id}')">
              ${esc(t.label)}
            </button>
          `).join("")}
        </div>

        ${body}
      </div>
    `;
  }

  /* ---------- SUB-ABA 1: HOJE (SOMMELIER, COLD BREW, ROLETA & MISSÕES) ---------- */

  function renderTodayTab() {
    const { esc, fmt, aiBtnAttrs } = MaestriAPI;
    const som = st.sommelierNow;
    const cbs = st.overview?.cold_brews || [];
    const quests = (st.overview?.quests || []).filter((q) => q.status !== "expirada").slice(0, 4);
    const weathers = [
      ["calor", "Calor"],
      ["ameno", "Ameno"],
      ["frio", "Frio"],
      ["chuva", "Chuva"],
    ];
    const aiData = st.sommelierAiResult?.data || null;

    return `
      <!-- Cold Brew ativo na geladeira -->
      ${cbs.length ? cbs.map((cb) => {
        const hrs = Math.floor((cb.remaining_sec || 0) / 3600);
        const mins = Math.floor(((cb.remaining_sec || 0) % 3600) / 60);
        const readyTxt = cb.is_ready ? "Pronto para coar" : `Faltam ${hrs}h ${mins}m`;
        return `
          <div class="m-coldbrew-banner" style="margin-top:0">
            <div class="m-xs">
              <strong>Cold Brew na geladeira:</strong> ${esc(cb.blend_name)} (${cb.volume_ml} ml) —
              <span style="color:${cb.is_ready ? "var(--green)" : "var(--info)"};font-weight:700">${readyTxt}</span>
            </div>
            <div class="m-row" style="gap:6px">
              <button type="button" class="small btn-ok" onclick="MaestriChadex.finishColdBrew(${cb.id}, '${esc(cb.blend_id)}', true)">Concluir e avaliar</button>
              <button type="button" class="small" onclick="MaestriChadex.finishColdBrew(${cb.id}, '${esc(cb.blend_id)}', false)">Dispensar</button>
            </div>
          </div>
        `;
      }).join("") : ""}

      <!-- Sommelier do Momento -->
      <div class="m-sommelier-hero">
        <div class="m-row-between" style="gap:10px;flex-wrap:wrap">
          <div>
            <div class="m-row" style="gap:8px">
              <strong style="font-size:1rem;font-family:var(--font-display)">Sugestão para agora</strong>
              ${som?.room_temp_c !== null && som?.room_temp_c !== undefined ? `<span class="m-badge info">${fmt.num(som.room_temp_c, 1)}°C</span>` : ""}
            </div>
            <div class="m-xs" style="margin-top:3px">${esc(som?.headline || "Recomendações baseadas no horário, estoque e dieta.")}</div>
          </div>
          <div class="m-row" style="gap:6px;flex-wrap:wrap">
            <div class="m-seg-bar">
              ${weathers.map(([wKey, wLbl]) => `
                <button type="button" class="m-seg-btn ${st.weather === wKey ? "active" : ""}" onclick="MaestriChadex.setWeather('${wKey}')">${wLbl}</button>
              `).join("")}
            </div>
            <button type="button" class="small btn-ai" ${aiBtnAttrs("Consultar Sommelier Quíron")} onclick="MaestriChadex.runProactiveSommelierAi()">
              ${st.busyAction === "sommelier_ai" ? "Consultando..." : "Aprofundar com Quíron"}
            </button>
          </div>
        </div>

        ${som?.signals?.length ? `
          <div class="m-row" style="gap:5px;margin-top:8px;flex-wrap:wrap">
            ${som.signals.map((sig) => `<span class="m-badge">${esc(sig)}</span>`).join("")}
          </div>
        ` : ""}

        <div class="m-sommelier-picks">
          ${(som?.picks || []).map((pk) => {
            const b = pk.blend || {};
            return `
              <div class="m-sommelier-pick">
                <div>
                  <div class="m-row-between" style="gap:6px">
                    <span class="m-xs" style="color:var(--accent);font-weight:700">${esc(pk.slot_label)}</span>
                    <span class="m-xs m-num">${fmt.currency(b.cost_per_cup)}</span>
                  </div>
                  <div style="font-weight:700;font-size:0.9rem;margin-top:4px">${esc(b.name)}</div>
                  <div class="m-xs" style="margin-top:3px">${esc(formatIngredients(b, false))}</div>
                </div>
                <div class="m-row" style="gap:6px;margin-top:4px">
                  <button type="button" class="small primary" style="flex:1;justify-content:center"
                    onclick="MaestriChadex.openTimerModal('${esc(b.id)}', { prepStyle: '${esc(pk.suggested_style || b.prep_method || "infusao")}' })">
                    Preparar
                  </button>
                  <button type="button" class="small" onclick="MaestriChadex.openBlendDetailModal('${esc(b.id)}')">Detalhes</button>
                </div>
              </div>
            `;
          }).join("")}
        </div>

        ${aiData ? `
          <div class="m-card-tight" style="margin-top:12px;border-color:rgba(212,163,89,0.4)">
            <div class="m-row-between" style="margin-bottom:5px;gap:6px;flex-wrap:wrap">
              <div class="m-row" style="gap:6px;flex-wrap:wrap">
                <strong class="m-xs" style="color:var(--accent)">Recomendação Quíron: ${esc(aiData.top_pick_name || aiData.top_pick_blend_id)}</strong>
                ${aiData.top_pick_blend_id ? `<span class="m-xs mono">${esc(aiData.top_pick_blend_id)}</span>` : ""}
              </div>
              <span class="m-xs">${st.sommelierAiResult.offline ? "Modo local" : esc(st.sommelierAiResult.model_used || "")}</span>
            </div>
            ${aiData.top_pick_blend ? `<div class="m-xs" style="margin-bottom:5px">${esc(formatIngredients(aiData.top_pick_blend, false))} • ${fmt.currency(aiData.top_pick_blend.cost_per_cup)}</div>` : ""}
            <div class="m-xs" style="color:var(--text);line-height:1.5">
              ${esc(aiData.why_now || "")}<br/>
              <strong>Ritual (${aiData.recommended_volume_ml || 250} ml):</strong> ${esc(aiData.ritual_tip || "")}<br/>
              <strong>2ª Infusão:</strong> ${esc(aiData.second_infusion_tip || "")}
            </div>
            ${aiData.top_pick_blend_id ? `
              <div class="m-row" style="justify-content:flex-end;margin-top:8px;gap:6px;flex-wrap:wrap">
                <button type="button" class="small" onclick="MaestriChadex.openBlendDetailModal('${esc(aiData.top_pick_blend_id)}')">Abrir no Álbum</button>
                <button type="button" class="small primary" onclick="MaestriChadex.openTimerModal('${esc(aiData.top_pick_blend_id)}', { volumeMl: ${Number(aiData.recommended_volume_ml || 250)}, prepStyle: '${esc(aiData.recommended_style || "infusao")}' })">
                  Preparar (${aiData.recommended_volume_ml || 250} ml)
                </button>
              </div>
            ` : ""}
            ${Array.isArray(aiData.alternative_picks) && aiData.alternative_picks.length ? `
              <div style="margin-top:10px;padding-top:9px;border-top:1px solid var(--border)">
                <div class="m-xs" style="font-weight:700;margin-bottom:6px">Outras escolhas inteligentes do Álbum:</div>
                <div class="m-grid-2" style="gap:8px">
                  ${aiData.alternative_picks.map((alt) => {
                    const ab = alt.blend || {};
                    const aid = alt.blend_id || ab.id || "";
                    if (!aid) return "";
                    return `
                      <div class="m-card-tight m-clickable-row" onclick="MaestriChadex.openBlendDetailModal('${esc(aid)}')">
                        <div class="m-row-between" style="gap:5px">
                          <strong class="m-xs" style="color:var(--text)">${esc(ab.name || aid)}</strong>
                          <span class="m-xs mono">${esc(aid)}</span>
                        </div>
                        <div class="m-xs" style="margin-top:3px">${esc(alt.reason || formatIngredients(ab, false))}</div>
                        <div class="m-row" style="gap:5px;margin-top:6px">
                          <button type="button" class="small" onclick="event.stopPropagation(); MaestriChadex.openBlendDetailModal('${esc(aid)}')">Abrir</button>
                          <button type="button" class="small primary" onclick="event.stopPropagation(); MaestriChadex.openTimerModal('${esc(aid)}')">Preparar</button>
                        </div>
                      </div>
                    `;
                  }).join("")}
                </div>
              </div>
            ` : ""}
          </div>
        ` : ""}
      </div>

      <!-- Roleta Rápida + Acesso ao Catálogo & Lab -->
      <div class="m-card">
        <div class="m-row-between" style="gap:8px;flex-wrap:wrap">
          <div class="m-row" style="gap:6px;flex-wrap:wrap">
            <strong style="font-size:0.9rem;margin-right:4px">Sortear descoberta</strong>
            <select id="chadexGoalSel" class="inline-select" onchange="MaestriChadex.setRouletteGoal(this.value)">
              <option value="" ${st.rouletteGoal === "" ? "selected" : ""}>Qualquer objetivo</option>
              <option value="sem_base" ${st.rouletteGoal === "sem_base" ? "selected" : ""}>Tisana Sem Base</option>
              <option value="fome_noturna" ${st.rouletteGoal === "fome_noturna" ? "selected" : ""}>Fome Noturna / Sobremesa</option>
              <option value="relaxar" ${st.rouletteGoal === "relaxar" ? "selected" : ""}>Relaxar / Sono</option>
              <option value="foco" ${st.rouletteGoal === "foco" ? "selected" : ""}>Foco / Pré-Treino</option>
              <option value="gelado" ${st.rouletteGoal === "gelado" ? "selected" : ""}>Refrescante / Gelado</option>
              <option value="digestivo" ${st.rouletteGoal === "digestivo" ? "selected" : ""}>Digestivo Pós-Refeição</option>
            </select>
            <button type="button" class="small primary" onclick="MaestriChadex.spinRoulette()">Sortear</button>
            <button type="button" class="small btn-ai" ${aiBtnAttrs("Desafio Inteligente")} onclick="MaestriChadex.runSmartChallenge()">
              ${st.busyAction === "challenge" ? "Sorteando..." : "Desafio Quíron"}
            </button>
          </div>
          <div class="m-row" style="gap:6px">
            <button type="button" class="small" onclick="MaestriChadex.switchSubtab('catalog')">Explorar catálogo</button>
            <button type="button" class="small" onclick="MaestriChadex.switchSubtab('lab')">Criar receita</button>
          </div>
        </div>

        ${st.rouletteBlend ? `
          <div class="m-alert m-alert-info" style="margin-top:10px;margin-bottom:0">
            <div>
              <strong>${esc(st.rouletteBlend.name)}</strong>
              <span class="m-rarity ${MaestriAPI.rarityClass(st.rouletteBlend.rarity)}" style="margin-left:6px">${esc(st.rouletteBlend.rarity)}</span>
              <div class="m-xs" style="margin-top:3px">
                ${esc(formatIngredients(st.rouletteBlend, true))} • ${esc(st.rouletteBlend.prep_method_label || "Infusão")} • ${fmt.currency(st.rouletteBlend.cost_per_cup)}
              </div>
            </div>
            <div class="m-row" style="gap:5px">
              <button type="button" class="small primary" onclick="MaestriChadex.openTimerModal('${esc(st.rouletteBlend.id)}')">Preparar</button>
              <button type="button" class="small" onclick="MaestriChadex.openBlendDetailModal('${esc(st.rouletteBlend.id)}')">Detalhes</button>
            </div>
          </div>
        ` : ""}

        ${st.smartChallengeResult ? renderSmartChallengeBanner(st.smartChallengeResult) : ""}
      </div>

      <!-- Missões Ativas -->
      <div class="m-card">
        <div class="m-card-head">
          <div>
            <h2>Missões Ativas</h2>
            <div class="m-xs">1 missão rápida diária (+35 XP) e 3 desafios semanais (+100 XP).</div>
          </div>
          <button type="button" class="small btn-ai" ${aiBtnAttrs("Gerar Missões Semanais")} onclick="MaestriChadex.runGenerateQuests()">
            ${st.questsBusy ? "Gerando..." : "Renovar semanais"}
          </button>
        </div>
        <div class="m-grid-2">
          ${quests.map((q) => `
            <div class="m-card-tight" style="${q.status === "concluida" ? "border-color:rgba(78,163,120,0.45)" : ""}">
              <div class="m-row-between" style="margin-bottom:4px">
                <strong style="font-size:0.85rem">${q.status === "concluida" ? "✓ " : ""}${esc(q.title)}</strong>
                <span class="m-badge ${q.status === "concluida" ? "ok" : (q.quest_type === "diaria" ? "warn" : "purple")}">+${q.xp_reward} XP</span>
              </div>
              <div class="m-xs" style="margin-bottom:7px">${esc(q.description)}</div>
              <div class="m-row-between m-xs" style="margin-bottom:3px">
                <span>${q.quest_type === "diaria" ? "Diária" : "Semanal"}</span>
                <strong class="m-num">${q.progress} / ${q.target}</strong>
              </div>
              <div class="m-progress slim"><div class="m-progress-bar ${q.status === "concluida" ? "ok" : "xp"}" style="width:${Math.min(100, q.pct || 0)}%"></div></div>
            </div>
          `).join("")}
        </div>
      </div>
    `;
  }

  /* ---------- SUB-ABA 2: CATÁLOGO UNIFICADO (COM BASE, SEM BASE, BOSS, ALQUIMIAS) ---------- */

  function renderCatalogTab() {
    const { esc, fmt } = MaestriAPI;
    const bases = st.jars.filter((j) => j.can_act_as_base || String(j.group_type || "").toLowerCase().includes("base"));
    const items = st.blendsPage.items || [];
    const total = st.blendsPage.total || 0;
    const pageNum = Math.floor(st.filters.offset / st.filters.limit) + 1;
    const totalPages = Math.max(1, Math.ceil(total / st.filters.limit));
    const chips = activeFilterChips();

    const segKey = st.filters.status === "favorite"
      ? "favorite"
      : (st.filters.architecture || "all");

    return `
      <!-- Barra principal do Catálogo -->
      <div class="m-card">
        <div class="m-row-between" style="gap:8px;flex-wrap:wrap;margin-bottom:10px">
          <div class="m-seg-bar" style="flex-wrap:wrap">
            ${[
              ["all", "Todos"],
              ["tisana_sem_base", "Sem Base"],
              ["boss_blend", "Boss (10)"],
              ["alquimia_ia", "Alquimias IA"],
              ["custom_usuario", "Minhas Receitas"],
              ["favorite", "Favoritos"],
            ].map(([val, lbl]) => `
              <button type="button" class="m-seg-btn ${segKey === val ? "active" : ""}"
                onclick="MaestriChadex.selectCatalogSegment('${val}')">${lbl}</button>
            `).join("")}
          </div>

          <div class="m-row" style="gap:6px">
            <div class="m-seg-bar">
              <button type="button" class="m-seg-btn ${st.viewMode === "standard" ? "active" : ""}" onclick="MaestriChadex.setViewMode('standard')">Cards</button>
              <button type="button" class="m-seg-btn ${st.viewMode === "collector" ? "active" : ""}" onclick="MaestriChadex.setViewMode('collector')">Coleção</button>
            </div>
            <button type="button" class="small ${st.showAdvancedFilters ? "primary" : ""}" onclick="MaestriChadex.toggleAdvancedFilters()">
              ${st.showAdvancedFilters ? "Ocultar filtros" : "Filtros & Roda"}
            </button>
          </div>
        </div>

        <!-- Busca + Ordenação direta -->
        <div class="m-filter-bar" style="margin-bottom:${(st.showAdvancedFilters || chips.length) ? "10px" : "0"}">
          <input type="search" placeholder="Buscar por nome, código ou ingrediente..." value="${esc(st.filters.q)}"
            oninput="MaestriChadex.onSearchInput(this.value)" />
          <select onchange="MaestriChadex.setFilter('sort', this.value)" style="max-width:210px">
            <option value="id" ${st.filters.sort === "id" ? "selected" : ""}>Ordem do catálogo</option>
            <option value="affinity" ${st.filters.sort === "affinity" ? "selected" : ""}>Maior afinidade</option>
            <option value="rating_desc" ${st.filters.sort === "rating_desc" ? "selected" : ""}>Maior nota</option>
            <option value="high_stock" ${st.filters.sort === "high_stock" ? "selected" : ""}>Priorizar estoque alto</option>
            <option value="cost_asc" ${st.filters.sort === "cost_asc" ? "selected" : ""}>Menor custo</option>
            <option value="xp_desc" ${st.filters.sort === "xp_desc" ? "selected" : ""}>Maior XP</option>
          </select>
          <label class="toggle-label">
            <input type="checkbox" ${st.filters.only_in_stock ? "checked" : ""} onchange="MaestriChadex.setFilter('only_in_stock', this.checked)" />
            Em estoque
          </label>
          <span class="m-xs" style="margin-left:auto"><strong>${items.length}</strong> de <strong>${fmt.int(total)}</strong></span>
        </div>

        <!-- Chips de filtros ativos (saída rápida garantida!) -->
        ${chips.length ? `
          <div class="m-row" style="gap:6px;margin-bottom:${st.showAdvancedFilters ? "12px" : "0"};flex-wrap:wrap">
            ${chips.map((c) => `
              <span class="m-badge purple">${esc(c.label)}
                <button type="button" style="border:none;background:none;color:inherit;padding:0 3px;cursor:pointer"
                  onclick="MaestriChadex.clearSingleFilter('${esc(c.key)}')">×</button>
              </span>
            `).join("")}
            <button type="button" class="small" onclick="MaestriChadex.resetFilters(true)">Limpar tudo</button>
          </div>
        ` : ""}

        <!-- Painel recolhível de Filtros Avançados + Roda de Sabores SVG -->
        ${st.showAdvancedFilters ? `
          <div style="border-top:1px solid var(--border);padding-top:12px;margin-top:4px" class="m-stack">
            <div class="m-filter-bar" style="margin-bottom:0">
              <select onchange="MaestriChadex.setFilter('base_id', this.value)">
                <option value="">Todos os reinos</option>
                <option value="SEM_BASE" ${st.filters.base_id === "SEM_BASE" ? "selected" : ""}>Tisanas Sem Base</option>
                ${bases.map((b) => `<option value="${esc(b.id)}" ${st.filters.base_id === b.id ? "selected" : ""}>${esc(b.name)}</option>`).join("")}
              </select>
              <select onchange="MaestriChadex.setFilter('prep_method', this.value)">
                <option value="">Qualquer método</option>
                <option value="infusao" ${st.filters.prep_method === "infusao" ? "selected" : ""}>Infusão</option>
                <option value="decoccao" ${st.filters.prep_method === "decoccao" ? "selected" : ""}>Decocção / Dupla</option>
                <option value="cold_brew" ${st.filters.prep_method === "cold_brew" ? "selected" : ""}>Cold Brew</option>
              </select>
              <select onchange="MaestriChadex.setFilter('caffeine', this.value)">
                <option value="">Toda cafeína</option>
                ${["Zero", "Baixa", "Média", "Alta"].map((c) => `<option value="${c}" ${st.filters.caffeine === c ? "selected" : ""}>Cafeína: ${c}</option>`).join("")}
              </select>
              <select onchange="MaestriChadex.setFilter('status', this.value)">
                <option value="">Todos os status</option>
                <option value="unlocked" ${st.filters.status === "unlocked" ? "selected" : ""}>Desbloqueados</option>
                <option value="locked" ${st.filters.status === "locked" ? "selected" : ""}>Bloqueados</option>
                <option value="s+" ${st.filters.status === "s+" ? "selected" : ""}>Rank S+</option>
              </select>
            </div>
            ${renderFlavorWheelInner()}
          </div>
        ` : ""}
      </div>

      ${st.compareIds.length ? `
        <div class="m-compare-bar">
          <div class="m-xs">
            <strong>Comparador (${st.compareIds.length}/3):</strong> ${st.compareIds.map((id) => `<span class="m-badge">${esc(id)}</span>`).join(" ")}
          </div>
          <div class="m-row" style="gap:6px">
            <button type="button" class="small primary" ${st.compareIds.length < 2 ? "disabled" : ""} onclick="MaestriChadex.openCompareModal()">Comparar agora</button>
            <button type="button" class="small" onclick="MaestriChadex.clearCompare()">Limpar</button>
          </div>
        </div>
      ` : ""}

      <!-- Grade limpa de Blends -->
      <div class="m-grid-auto">
        ${items.length ? items.map((b) => renderBlendCard(b)).join("") : `
          <div class="m-card empty-state" style="grid-column:1/-1">
            Nenhum blend encontrado com estes filtros.
            <div style="margin-top:10px">
              <button type="button" class="small primary" onclick="MaestriChadex.resetFilters(true)">Mostrar todos os blends</button>
            </div>
          </div>
        `}
      </div>

      ${totalPages > 1 ? `
        <div class="m-pagination">
          <button type="button" class="small" ${pageNum <= 1 ? "disabled" : ""} onclick="MaestriChadex.goPage(${pageNum - 1})">Anterior</button>
          <span class="m-xs m-num">Página <strong>${pageNum}</strong> de ${totalPages}</span>
          <button type="button" class="small" ${pageNum >= totalPages ? "disabled" : ""} onclick="MaestriChadex.goPage(${pageNum + 1})">Próxima</button>
        </div>
      ` : ""}
    `;
  }

  function renderFlavorWheelInner() {
    const { esc } = MaestriAPI;
    const wheel = st.overview?.flavor_wheel || [];
    const moods = st.overview?.mood_filters || [];
    const activeFam = st.filters.flavor_family || "";
    const activeMood = st.filters.mood || "";

    const n = wheel.length || 8;
    const cx = 100, cy = 100, rIn = 34, rOut = 88;
    const slicesSvg = wheel.map((fam, idx) => {
      const a0 = (idx * 2 * Math.PI) / n - Math.PI / 2;
      const a1 = ((idx + 1) * 2 * Math.PI) / n - Math.PI / 2;
      const aMid = (a0 + a1) / 2;
      const x1 = cx + rOut * Math.cos(a0), y1 = cy + rOut * Math.sin(a0);
      const x2 = cx + rOut * Math.cos(a1), y2 = cy + rOut * Math.sin(a1);
      const x3 = cx + rIn * Math.cos(a1), y3 = cy + rIn * Math.sin(a1);
      const x4 = cx + rIn * Math.cos(a0), y4 = cy + rIn * Math.sin(a0);
      const d = `M ${x1.toFixed(1)} ${y1.toFixed(1)} A ${rOut} ${rOut} 0 0 1 ${x2.toFixed(1)} ${y2.toFixed(1)} L ${x3.toFixed(1)} ${y3.toFixed(1)} A ${rIn} ${rIn} 0 0 0 ${x4.toFixed(1)} ${y4.toFixed(1)} Z`;
      const tx = cx + 62 * Math.cos(aMid), ty = cy + 62 * Math.sin(aMid);
      const isAct = activeFam === fam.id;
      const opacity = activeFam && !isAct ? 0.35 : 0.85;
      return `
        <g class="m-wheel-slice ${isAct ? "active" : ""}" onclick="MaestriChadex.toggleFlavorFamily('${esc(fam.id)}')">
          <path d="${d}" fill="${esc(fam.color)}" fill-opacity="${opacity}" stroke="#12151a" stroke-width="2">
            <title>${esc(fam.label)}: ${fam.unlocked_blends}/${fam.total_blends} desbloqueados</title>
          </path>
          <text x="${tx.toFixed(1)}" y="${ty.toFixed(1)}" text-anchor="middle" dominant-baseline="central" font-size="13">${fam.icon}</text>
        </g>
      `;
    }).join("");

    return `
      <div>
        <div class="m-row" style="gap:5px;flex-wrap:wrap;margin-bottom:10px">
          ${moods.map((m) => `
            <button type="button" class="small ${activeMood === m.id ? "primary" : ""}" onclick="MaestriChadex.toggleMoodFilter('${esc(m.id)}')">
              ${esc(m.label)}
            </button>
          `).join("")}
        </div>
        <div class="m-wheel-layout">
          <svg viewBox="0 0 200 200" class="m-wheel-svg" aria-label="Roda de Sabores">
            ${slicesSvg}
            <circle cx="100" cy="100" r="30" fill="#12151a" stroke="rgba(242,239,233,0.18)" stroke-width="1.5" style="cursor:pointer" onclick="MaestriChadex.toggleFlavorFamily('')" />
            <text x="100" y="96" text-anchor="middle" fill="#f2efe9" font-size="9" font-weight="700">${activeFam ? "LIMPAR" : "SABORES"}</text>
            <text x="100" y="109" text-anchor="middle" fill="#98958e" font-size="8">${activeFam ? "ver todos" : "8 famílias"}</text>
          </svg>
          <div class="m-wheel-legend">
            ${wheel.map((fam) => `
              <button type="button" class="m-wheel-chip ${activeFam === fam.id ? "active" : ""}" onclick="MaestriChadex.toggleFlavorFamily('${esc(fam.id)}')">
                <span class="m-row" style="gap:6px">
                  <span class="m-wheel-dot" style="background:${esc(fam.color)}"></span>
                  <span>${esc(fam.label)}</span>
                </span>
                <span class="m-xs m-num">${fam.unlocked_blends}</span>
              </button>
            `).join("")}
          </div>
        </div>
      </div>
    `;
  }

  function renderBlendCard(b) {
    const { esc, fmt, rarityClass, rankBadgeHtml, starsHtml } = MaestriAPI;
    const unlocked = Boolean(b.unlocked || b.unlocked_at || (b.rating !== null && b.rating !== undefined));
    const inStock = b.in_stock !== false;
    const isBoss = Boolean(b.is_boss);
    const hasBase = b.has_base !== false;
    const isCompared = st.compareIds.includes(b.id);
    const isCollector = st.viewMode === "collector";

    if (isCollector && !unlocked) {
      return `
        <div class="m-blend-card is-clickable collector-mode collector-locked ${!hasBase ? "base-free" : ""} ${!inStock ? "out-of-stock" : ""}"
          onclick="MaestriChadex.openBlendDetailModal('${esc(b.id)}')">
          <div class="m-row-between">
            <span class="m-rarity ${rarityClass(b.rarity)}">${esc(b.rarity || "Comum")}</span>
            <span class="m-xs m-num">+${b.xp_rarity} XP</span>
          </div>
          <div class="m-collector-silhouette">
            <div style="font-weight:700;font-size:0.88rem;color:var(--text)">${esc(b.name)}</div>
            <div class="m-xs" style="margin-top:4px">${esc(b.id)} • ${(b.ingredient_ids || []).length} ingred. • ${!hasBase ? "Sem Base" : esc(b.base_name || "Com Base")}</div>
          </div>
          <div class="m-row" style="gap:6px">
            <button type="button" class="small primary" style="flex:1;justify-content:center" ${!inStock ? "disabled" : ""}
              onclick="event.stopPropagation(); MaestriChadex.openTimerModal('${esc(b.id)}')">Preparar</button>
            <button type="button" class="small" onclick="event.stopPropagation(); MaestriChadex.openBlendDetailModal('${esc(b.id)}')">Abrir</button>
          </div>
        </div>
      `;
    }

    const rankCls = isCollector
      ? (b.rank === "S+" ? "collector-mode rank-splus" : b.rank === "S" ? "collector-mode rank-s" : b.rank === "A" ? "collector-mode rank-a" : "collector-mode")
      : "";

    return `
      <div class="m-blend-card is-clickable ${unlocked ? "unlocked" : ""} ${isBoss ? "boss" : ""} ${!hasBase ? "base-free" : ""} ${!inStock ? "out-of-stock" : ""} ${rankCls}"
        onclick="MaestriChadex.openBlendDetailModal('${esc(b.id)}')">
        <div>
          <div class="m-row-between" style="margin-bottom:6px;gap:6px">
            <div class="m-row" style="gap:5px;flex-wrap:wrap">
              <span class="m-rarity ${rarityClass(b.rarity)}">${esc(b.rarity || "Comum")}</span>
              <span class="m-xs mono">${esc(b.id)}</span>
              ${!hasBase ? `<span class="m-badge purple">Sem Base</span>` : ""}
              ${(b.version || 1) > 1 ? `<span class="m-badge ok">v${b.version}</span>` : ""}
              ${b.rating !== null && b.rating !== undefined ? rankBadgeHtml(b.rating) : ""}
            </div>
            <div class="m-row" style="gap:4px">
              <button type="button" class="small ${isCompared ? "primary" : ""}" style="padding:2px 6px" title="Comparar (até 3)"
                onclick="event.stopPropagation(); MaestriChadex.toggleCompare('${esc(b.id)}')">Cmp</button>
              <button type="button" class="small" style="padding:2px 6px;border:none;background:transparent;font-size:0.95rem"
                title="${b.is_favorite ? "Remover dos favoritos" : "Favoritar"}"
                onclick="event.stopPropagation(); MaestriChadex.toggleFavorite('${esc(b.id)}', ${!b.is_favorite})">
                ${b.is_favorite ? "★" : "☆"}
              </button>
            </div>
          </div>

          <div style="font-weight:700;font-size:0.92rem;line-height:1.25">
            ${esc(b.name)}
          </div>
          <div class="m-xs" style="margin-top:4px;line-height:1.4">${esc(formatIngredients(b, false))}</div>
          ${b.tannin_warning ? `<div class="m-badge err" style="margin-top:6px">Taninos: aguarde 1h pós-refeição</div>` : ""}
        </div>

        <div>
          <div class="m-row-between m-xs" style="margin:8px 0">
            <span class="m-row" style="gap:6px">${starsHtml(b.sommelier_affinity ?? 3)} <span>${esc(b.prep_method_label || "Infusão")}</span></span>
            <span class="m-num">${fmt.currency(b.cost_per_cup)} • Caf: ${esc(b.caffeine)}</span>
          </div>

          <div class="m-row" style="gap:6px">
            <button type="button" class="small primary" style="flex:1;justify-content:center" ${!inStock ? "disabled" : ""}
              onclick="event.stopPropagation(); MaestriChadex.openTimerModal('${esc(b.id)}')">Preparar</button>
            <button type="button" class="small" style="flex:1;justify-content:center"
              onclick="event.stopPropagation(); MaestriChadex.openBlendDetailModal('${esc(b.id)}')">Abrir</button>
          </div>
        </div>
      </div>
    `;
  }

  /* ---------- FICHA COMPLETA DO BLEND (PONTO CENTRAL — ZERO BECOS SEM SAÍDA!) ---------- */

  async function openBlendDetailModal(blendId) {
    const { esc, fmt, rarityClass, rankBadgeHtml, starsHtml } = MaestriAPI;
    let b = null;
    try {
      b = await MaestriAPI.fetchJson(`/api/maestri/chadex/blends/${encodeURIComponent(blendId)}`);
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
      return;
    }
    const unlocked = Boolean(b.unlocked);
    const inStock = b.in_stock !== false;
    const guide = b.prep_guide || {};
    const hist = Array.isArray(b.tasting_history) ? b.tasting_history : [];

    const pageItems = st.blendsPage.items || [];
    const curIdx = pageItems.findIndex((x) => x.id === b.id);
    const prevId = curIdx > 0 ? pageItems[curIdx - 1].id : null;
    const nextId = (curIdx >= 0 && curIdx + 1 < pageItems.length) ? pageItems[curIdx + 1].id : null;

    MaestriAPI.openModal({
      title: `${b.name}`,
      size: "md",
      html: `
        <div class="m-stack" style="gap:12px">
          ${curIdx >= 0 ? `
            <div class="m-row-between m-xs" style="padding-bottom:6px;border-bottom:1px solid var(--border)">
              <button type="button" class="small" ${!prevId ? "disabled" : ""} onclick="MaestriChadex.openBlendDetailModal('${esc(prevId || "")}')">← Anterior</button>
              <span class="m-num">Card ${curIdx + 1} de ${pageItems.length} nesta página</span>
              <button type="button" class="small" ${!nextId ? "disabled" : ""} onclick="MaestriChadex.openBlendDetailModal('${esc(nextId || "")}')">Próximo →</button>
            </div>
          ` : ""}
          <div class="m-row-between" style="flex-wrap:wrap;gap:6px">
            <div class="m-row" style="gap:6px;flex-wrap:wrap">
              <span class="m-xs mono">${esc(b.id)}</span>
              <span class="m-rarity ${rarityClass(b.rarity)}">${esc(b.rarity)}</span>
              <span class="m-badge ${b.has_base ? "info" : "purple"}">${b.has_base ? "Com Base" : "Tisana Sem Base"}</span>
              ${(b.version || 1) > 1 ? `<span class="m-badge ok">v${b.version}</span>` : ""}
              ${b.rating !== null && b.rating !== undefined ? `${rankBadgeHtml(b.rating)} <strong class="m-num">${fmt.num(b.rating, 1)}/10</strong>` : `<span class="m-badge">Bloqueado • +${b.xp_rarity} XP</span>`}
            </div>
            <div class="m-row" style="gap:6px">
              ${starsHtml(b.sommelier_affinity ?? 3)}
              <span class="m-badge ${b.caffeine === "Zero" ? "ok" : "warn"}">Caf: ${esc(b.caffeine)}</span>
            </div>
          </div>

          ${b.description ? `<div class="m-xs" style="color:var(--text);line-height:1.5">${esc(b.description)}</div>` : ""}

          <!-- Ingredientes & Custos -->
          <div class="m-card-tight">
            <div class="m-row-between m-xs" style="margin-bottom:6px">
              <strong>Composição (${fmt.num(b.total_grams, 2)} g / ${b.water_ml || 250} ml)</strong>
              <strong class="m-num">${fmt.currency(b.cost_per_cup)} / xícara</strong>
            </div>
            <div class="m-row" style="gap:6px;flex-wrap:wrap">
              ${(b.ingredients || []).map((i) => `
                <span class="m-badge ${i.in_stock ? "" : "err"}">
                  ${esc(i.short_name || i.name)}: <strong>${fmt.num(i.dose_g, 2)}g</strong>${i.prep_step === "ferver" ? " (ferver)" : ""}
                </span>
              `).join("")}
            </div>
          </div>

          <!-- Passo a Passo Técnico -->
          ${(guide.steps && guide.steps.length) ? `
            <div class="m-card-tight">
              <div class="m-row-between m-xs" style="margin-bottom:5px">
                <strong>Preparo: ${esc(b.prep_method_label || "Infusão")} • ${b.temp_c || 95}°C</strong>
                <span>${esc(b.ideal_shift || "")}</span>
              </div>
              <ol class="m-xs" style="margin:4px 0 0 18px;color:var(--text);line-height:1.5">
                ${guide.steps.map((s) => `<li>${esc(s.replace(/^\d+\.\s*/, ""))}</li>`).join("")}
              </ol>
              ${(guide.tips && guide.tips.length) ? `
                <div class="m-xs" style="margin-top:8px;padding-top:7px;border-top:1px solid var(--border);color:var(--accent)">
                  <strong>Dicas:</strong> ${guide.tips.map((t) => esc(t)).join(" • ")}
                </div>
              ` : ""}
            </div>
          ` : ""}

          <!-- Histórico recente de degustações -->
          ${hist.length ? `
            <div class="m-card-tight">
              <strong class="m-xs">Últimas degustações (${hist.length})</strong>
              <div class="m-stack" style="gap:4px;margin-top:6px">
                ${hist.slice(0, 4).map((h) => `
                  <div class="m-row-between m-xs" style="border-bottom:1px solid var(--border);padding-bottom:4px">
                    <span>${fmt.dateTime(h.brewed_at)} • ${h.volume_ml || 250}ml${(h.infusion_number || 1) >= 2 ? " • 2ª Infusão" : ""}</span>
                    <strong>${h.overall_score !== null && h.overall_score !== undefined ? `Nota ${fmt.num(h.overall_score, 1)}` : "Preparo"}</strong>
                  </div>
                `).join("")}
              </div>
            </div>
          ` : ""}

          <!-- Ações claras e lineares -->
          <div class="m-row" style="gap:6px;flex-wrap:wrap">
            <button type="button" class="primary" ${!inStock ? "disabled" : ""} onclick="MaestriAPI.closeModal(); MaestriChadex.openTimerModal('${esc(b.id)}')">
              Preparar com Timer
            </button>
            <button type="button" class="btn-ok" onclick="MaestriAPI.closeModal(); MaestriChadex.openRateModal('${esc(b.id)}')">
              Avaliar / Registrar
            </button>
            <button type="button" class="btn-ai" onclick="MaestriChadex.runReviewBlend('${esc(b.id)}')">
              Revisar preparo (IA)
            </button>
            ${unlocked ? `<button type="button" class="btn-ai" onclick="MaestriChadex.runRefineBlend('${esc(b.id)}')">Refinar v${(b.version || 1) + 1} (+40 XP)</button>` : ""}
            <button type="button" onclick="MaestriAPI.closeModal(); MaestriChadex.openEditBlendModal('${esc(b.id)}')">Editar</button>
            <button type="button" onclick="MaestriChadex.openChatToEditBlend('${esc(b.id)}')">Conversar no Quíron</button>
            ${b.is_custom && !b.is_boss ? `<button type="button" class="danger" onclick="MaestriAPI.closeModal(); MaestriChadex.deleteCustomBlend('${esc(b.id)}')">Excluir</button>` : ""}
          </div>
        </div>
      `,
    });
  }

  /* ---------- SUB-ABA 3: LABORATÓRIO (ALQUIMISTA IA + BANCADA MANUAL + LINHAGENS) ---------- */

  function renderLabTab() {
    const { esc, fmt, aiBtnAttrs } = MaestriAPI;
    const prev = st.labPreview;
    const chains = st.overview?.version_chains || [];

    return `
      <!-- 1. Alquimista Quíron AI -->
      <div class="m-card" style="border-color:rgba(212,163,89,0.34)">
        <div class="m-card-head">
          <div>
            <h2>Alquimista Quíron — Criação Sob Medida</h2>
            <div class="m-xs">Cria blends com ou sem folha base usando apenas seus potinhos em estoque, sem duplicar receitas existentes.</div>
          </div>
          <span class="m-badge purple">+90 XP</span>
        </div>

        <div class="m-row-between" style="gap:8px;margin-bottom:10px;flex-wrap:wrap">
          <div class="m-seg-bar">
            ${[
              ["livre", "Livre"],
              ["sem_base_obrigatorio", "Sem Base"],
              ["com_base", "Com Base"],
            ].map(([m, lbl]) => `
              <button type="button" class="m-seg-btn ${st.alchemyMode === m ? "active" : ""}"
                onclick="MaestriChadex.setAlchemyField('alchemyMode', '${m}')">${lbl}</button>
            `).join("")}
          </div>
          <label class="toggle-label">
            <input type="checkbox" ${st.alchemyZeroCaf ? "checked" : ""} onchange="MaestriChadex.setAlchemyField('alchemyZeroCaf', this.checked)" />
            Zero cafeína
          </label>
        </div>

        <div class="m-row" style="gap:8px;margin-bottom:8px">
          <input type="text" style="flex:1;min-width:220px" value="${esc(st.alchemyPrompt)}"
            placeholder="Descreva o que deseja (ex.: sobremesa quente sem base para fome noturna)..."
            oninput="MaestriChadex.setAlchemyField('alchemyPrompt', this.value)" />
          <button type="button" class="primary" ${aiBtnAttrs("Criar Receita")} onclick="MaestriChadex.runCreateAlchemy()">
            ${st.busyAction === "alchemy" ? "Criando..." : "Gerar Receita"}
          </button>
        </div>

        <div class="m-row" style="gap:6px;flex-wrap:wrap;margin-bottom:${st.alchemyResult ? "12px" : "0"}">
          ${[
            ["Sobremesa anti-fome", "Tisana sobremesa sem base (cacau/coco/canela) anti-fome noturna"],
            ["Quentão sem açúcar", "Quentão zero açúcar em decocção com laranja e gengibre"],
            ["Digestivo pós-almoço", "Elixir digestivo pós-almoço sem taninos e sem base"],
            ["Gelado refrescante", "Infusão refrescante gelada para tarde quente"],
          ].map(([lbl, preset]) => `
            <button type="button" class="small" data-preset="${esc(preset)}" onclick="MaestriChadex.useAlchemyPreset(this.dataset.preset)">${esc(lbl)}</button>
          `).join("")}
        </div>

        ${st.alchemyResult ? renderAlchemyRecipePreviewCard(st.alchemyResult.data, "alchemy", st.alchemyResult) : ""}
      </div>

      <!-- 2. Bancada Manual -->
      <div class="m-card">
        <div class="m-card-head">
          <div>
            <h2>Bancada Manual</h2>
            <div class="m-xs">Combine 1 a 6 potinhos (com ou sem base) com cálculo de custo, método e detecção de duplicata.</div>
          </div>
          ${st.labItems.length ? `<button type="button" class="small danger" onclick="MaestriChadex.clearLab()">Limpar</button>` : ""}
        </div>

        <div class="m-lab-jars-grid">
          ${st.jars.map((j) => {
            const active = st.labItems.some((x) => x.ingredient_id === j.id);
            return `
              <button type="button" class="m-lab-jar-chip ${active ? "active" : ""} ${!j.in_stock ? "empty" : ""}"
                onclick="MaestriChadex.toggleLabJar('${esc(j.id)}')">
                <span class="m-lab-jar-name">${esc(j.short_name || j.name)}</span>
                <span class="m-xs">${esc(j.group_type)} • ${fmt.num(j.remaining_g, 0)}g</span>
              </button>
            `;
          }).join("")}
        </div>

        ${st.labItems.length ? `
          <div class="m-grid-2" style="margin-top:14px">
            <div class="m-card-tight">
              <strong class="m-xs">Dosagem (250 ml)</strong>
              <div class="m-stack" style="gap:10px;margin-top:10px">
                ${st.labItems.map((it, idx) => {
                  const jar = st.jars.find((j) => j.id === it.ingredient_id) || {};
                  return `
                    <div>
                      <div class="m-row-between m-xs" style="margin-bottom:3px">
                        <strong>${esc(jar.name || it.ingredient_id)}</strong>
                        <span class="m-num"><strong>${fmt.num(it.grams, 2)} g</strong></span>
                      </div>
                      <input type="range" min="0.1" max="3.0" step="0.05" value="${it.grams}" style="width:100%"
                        oninput="MaestriChadex.setLabGrams(${idx}, Number(this.value))" />
                    </div>
                  `;
                }).join("")}
              </div>
            </div>

            <div class="m-card-tight">
              <strong class="m-xs">Resumo da Receita</strong>
              ${prev ? `
                <div class="m-row" style="gap:6px;margin:8px 0;flex-wrap:wrap">
                  <span class="m-badge ${prev.has_base ? "info" : "purple"}">${prev.has_base ? "Com Base" : "Sem Base"}</span>
                  <span class="m-badge ok">${fmt.currency(prev.cost_per_cup)}/xíc</span>
                  <span class="m-badge">${fmt.num(prev.total_grams, 2)}g</span>
                  <span class="m-badge warn">${esc(prev.prep_method_label)} (${prev.temp_c}°C)</span>
                </div>
                ${prev.duplicate ? `
                  <div class="m-alert m-alert-warn" style="margin:6px 0;padding:8px 10px;font-size:0.78rem">
                    <span>Já existe no catálogo: <strong>${esc(prev.duplicate.name)}</strong> (${esc(prev.duplicate.id)}).</span>
                    <button type="button" class="small" onclick="MaestriChadex.openBlendDetailModal('${esc(prev.duplicate.id)}')">Ver Ficha</button>
                  </div>
                ` : `<div class="m-xs" style="color:var(--green);margin-bottom:8px">Combinação inédita no catálogo.</div>`}
              ` : ""}

              <div class="form-grid" style="margin-top:8px">
                <div class="field full">
                  <label>Nome *</label>
                  <input type="text" value="${esc(st.labName)}" placeholder="Ex.: Laranja, Coco & Cardamomo"
                    oninput="MaestriChadex.setLabField('labName', this.value)" />
                </div>
                <div class="field">
                  <label>Método</label>
                  <select onchange="MaestriChadex.setLabField('labPrepMethod', this.value)">
                    <option value="">Automático (${esc(prev?.prep_method_label || "Infusão")})</option>
                    <option value="infusao" ${st.labPrepMethod === "infusao" ? "selected" : ""}>Infusão</option>
                    <option value="decoccao_leve" ${st.labPrepMethod === "decoccao_leve" ? "selected" : ""}>Decocção Leve</option>
                    <option value="infusao_dupla" ${st.labPrepMethod === "infusao_dupla" ? "selected" : ""}>Infusão Dupla</option>
                    <option value="cold_brew" ${st.labPrepMethod === "cold_brew" ? "selected" : ""}>Cold Brew</option>
                  </select>
                </div>
                <div class="field">
                  <label>Água (ml)</label>
                  <input type="number" min="150" max="600" step="50" value="${st.labWaterMl}"
                    onchange="MaestriChadex.setLabField('labWaterMl', Number(this.value))" />
                </div>
                <div class="field full">
                  <label>Notas</label>
                  <input type="text" value="${esc(st.labDesc)}" placeholder="Aroma, objetivo..."
                    oninput="MaestriChadex.setLabField('labDesc', this.value)" />
                </div>
              </div>
              <div class="m-row" style="justify-content:flex-end;margin-top:10px">
                <button type="button" class="primary" onclick="MaestriChadex.saveLabBlend(true)">Salvar e Preparar</button>
              </div>
            </div>
          </div>
        ` : `<div class="m-muted" style="margin-top:10px">Selecione acima de 1 a 6 potinhos para montar sua receita.</div>`}
      </div>

      <!-- 3. Cadeias de Evolução v1 -> v2 -> v3 (todos clicáveis!) -->
      ${chains.length ? `
        <div class="m-card">
          <div class="m-card-head">
            <h2>Cadeias de Refinamento (v1 → v2 → v3)</h2>
            <span class="m-xs">Clique em qualquer versão para abrir a ficha</span>
          </div>
          <div class="m-stack" style="gap:10px">
            ${chains.map((ch) => `
              <div class="m-card-tight">
                <div class="m-row-between" style="margin-bottom:6px">
                  <strong style="font-size:0.86rem">${esc(ch.root_name)}</strong>
                  ${ch.score_delta !== null && ch.score_delta !== undefined
                    ? `<span class="m-badge ${ch.score_delta >= 1.0 ? "ok" : "info"}">${ch.score_delta >= 0 ? "+" : ""}${fmt.num(ch.score_delta, 1)} pts</span>`
                    : `<span class="m-badge">Em teste</span>`
                  }
                </div>
                <div class="m-version-chain">
                  ${(ch.versions || []).map((v, idx) => `
                    ${idx > 0 ? `<span class="m-xs" style="color:var(--accent)">→</span>` : ""}
                    <button type="button" class="m-version-node ${idx === ch.versions.length - 1 ? "latest" : ""}"
                      onclick="MaestriChadex.openBlendDetailModal('${esc(v.id)}')">
                      <strong>v${v.version}</strong> ${v.rating !== null && v.rating !== undefined ? `${fmt.num(v.rating, 1)} (${esc(v.rank || "-")})` : "—"}
                    </button>
                  `).join("")}
                </div>
              </div>
            `).join("")}
          </div>
        </div>
      ` : ""}
    `;
  }

  /* ---------- SUB-ABA 4: BAR & PROGRESSO (ESTOQUE + REINOS + HALL + SELOS + 24 BADGES) ---------- */

  function renderBarTab() {
    const { esc, fmt, rankBadgeHtml, aiBtnAttrs } = MaestriAPI;
    const masteryMap = new Map((st.overview.analytics?.jar_mastery || []).map((j) => [j.id, j]));
    const lowJars = st.overview.analytics?.low_stock_jars || [];
    const hof = st.overview.hall_of_fame || [];
    const bl = st.overview.blacklist || [];
    const kingdoms = st.overview.kingdoms || [];
    const badges = st.overview.badges || [];
    const seals = st.overview.method_seals || [];
    const wheel = st.overview.flavor_wheel || [];
    const an = st.overview.analytics || {};
    const eco = an.economy || {};
    const visibleBadges = badges.filter((b) => !b.secret);
    const secretBadges = badges.filter((b) => b.secret);

    return `
      <!-- 1. Estoque do Bar -->
      <div class="m-card">
        <div class="m-card-head">
          <div>
            <h2>Estoque do Bar (${st.jars.length} potinhos)</h2>
            <div class="m-xs">Baixa automática por volume e passagem. Clique em "Blends" para ver todas as receitas com o ingrediente.</div>
          </div>
          <div class="m-row" style="gap:6px">
            <button type="button" class="small btn-ai" ${aiBtnAttrs("Planejar Reposição")} onclick="MaestriChadex.runRestockSuggest()">
              ${st.busyAction === "restock" ? "Analisando..." : "Sugerir compra (IA)"}
            </button>
            <button type="button" class="small" ${aiBtnAttrs("Nota Fiscal")} onclick="MaestriCopilot && MaestriCopilot.openReceiptModal({ source: 'chadex' })">
              Nota Fiscal
            </button>
            <button type="button" class="small primary" onclick="MaestriChadex.openJarModal()">+ Potinho</button>
          </div>
        </div>

        ${lowJars.length ? `
          <div class="m-alert m-alert-warn" style="margin-bottom:12px">
            <span><strong>${lowJars.length} potinho(s) em estoque baixo:</strong> ${lowJars.map((j) => `${esc(j.short_name)} (${fmt.num(j.remaining_g, 1)}g)`).join(", ")}</span>
            <button type="button" class="small" onclick="MaestriAPI.switchTab('nutrition')">Ver na Lista de Compras</button>
          </div>
        ` : ""}

        ${st.restockAiResult ? renderRestockSuggestionBox(st.restockAiResult) : ""}

        <div class="m-grid-auto">
          ${st.jars.map((j) => {
            const m = masteryMap.get(j.id) || {};
            const rem = Number(j.remaining_g ?? 0);
            const bought = Number(j.bought_g || 0);
            const pct = Number(j.stock_pct ?? (bought > 0 ? Math.min(100, Math.round((rem / bought) * 100)) : 0));
            const barCls = j.low_stock ? "err" : pct <= 35 ? "warn" : "ok";
            return `
              <div class="m-card-tight">
                <div class="m-row-between" style="margin-bottom:4px">
                  <span class="m-badge info">${esc(j.group_type)}</span>
                  <span class="m-xs m-num">Nv ${m.mastery_level || 0} • ${m.blends_unlocked || 0} blends</span>
                </div>
                <div style="font-weight:700;font-size:0.9rem">${esc(j.name)}</div>
                <div class="m-xs" style="margin:3px 0 6px">
                  ${fmt.currency(j.price_per_kg)}/kg
                  ${j.last_price_delta_pct !== null && j.last_price_delta_pct !== undefined
                    ? `<span class="m-badge ${j.last_price_delta_pct > 0 ? "err" : "ok"}" style="margin-left:4px">${j.last_price_delta_pct > 0 ? "+" : ""}${fmt.num(j.last_price_delta_pct, 1)}%</span>`
                    : ""
                  }
                  ${j.expired ? ` • <span style="color:var(--red)">Vencido</span>` : (j.expiring_soon ? ` • <span style="color:var(--amber)">Vence em ${j.days_to_expiry}d</span>` : "")}
                </div>
                <div class="m-row-between m-xs" style="margin-bottom:3px">
                  <span class="m-num"><strong>${fmt.num(rem, 1)}g</strong> / ${fmt.num(bought, 0)}g</span>
                  <span class="m-badge ${barCls}">~${j.cups_remaining ?? 0} xíc.</span>
                </div>
                <div class="m-progress slim" style="margin-bottom:8px">
                  <div class="m-progress-bar ${barCls}" style="width:${pct}%"></div>
                </div>
                <div class="m-row" style="gap:5px;justify-content:space-between">
                  <button type="button" class="small" onclick="MaestriChadex.openCatalogWithFilter({ q: '${esc(j.short_name || j.name)}' })">Blends</button>
                  <div class="m-row" style="gap:5px">
                    <button type="button" class="small btn-ok" onclick="MaestriChadex.openRestockModal('${esc(j.id)}')">Repor</button>
                    <button type="button" class="small" onclick="MaestriChadex.openJarModal('${esc(j.id)}')">Editar</button>
                  </div>
                </div>
              </div>
            `;
          }).join("")}
        </div>
      </div>

      <!-- 2. Hall da Fama & Lista Negra (Clicáveis!) -->
      <div class="m-grid-2">
        <div class="m-card">
          <div class="m-card-head">
            <h2>Hall da Fama (Top 10)</h2>
            <span class="m-xs">Clique para abrir a ficha</span>
          </div>
          ${hof.length ? hof.map((b, i) => `
            <div class="m-row-between m-clickable-row" style="border-bottom:1px solid var(--border);font-size:0.83rem"
              onclick="MaestriChadex.openBlendDetailModal('${esc(b.id)}')">
              <div class="m-row" style="gap:7px">
                <span class="m-xs mono">#${i + 1}</span>
                ${rankBadgeHtml(b.rating)}
                <strong>${esc(b.name)}</strong>
              </div>
              <span class="m-num" style="font-weight:700;color:var(--accent)">${fmt.num(b.rating, 1)}</span>
            </div>
          `).join("") : `<div class="m-muted">Avalie seus primeiros blends para preencher o Hall da Fama.</div>`}
        </div>

        <div class="m-card">
          <div class="m-card-head">
            <h2>Lista Negra (Resgate v2)</h2>
            <span class="m-xs">Clique para revisar ou refinar</span>
          </div>
          ${bl.length ? bl.map((b, i) => `
            <div class="m-row-between m-clickable-row" style="border-bottom:1px solid var(--border);font-size:0.83rem"
              onclick="MaestriChadex.openBlendDetailModal('${esc(b.id)}')">
              <div class="m-row" style="gap:7px">
                <span class="m-xs mono">#${i + 1}</span>
                ${rankBadgeHtml(b.rating)}
                <strong>${esc(b.name)}</strong>
              </div>
              <span class="m-num" style="font-weight:700;color:var(--red)">${fmt.num(b.rating, 1)}</span>
            </div>
          `).join("") : `<div class="m-muted">Nenhum blend abaixo de 6,0.</div>`}
        </div>
      </div>

      <!-- 3. Reinos + Famílias + Economia & Paladar -->
      <div class="m-card">
        <div class="m-card-head">
          <div>
            <h2>Cobertura do Álbum, Selos &amp; Paladar</h2>
            <div class="m-xs">Economia acumulada: <strong>${fmt.currency(eco.saved_brl || 0)}</strong> (média ${fmt.currency(eco.avg_cost_per_cup_brl || 0)}/xíc). Clique em um reino ou família para filtrar.</div>
          </div>
          <button type="button" class="small btn-ai" ${aiBtnAttrs("Analisar Paladar")} onclick="MaestriChadex.runPalateProfile()">
            ${st.busyAction === "palate" ? "Analisando..." : "Análise de Paladar (IA)"}
          </button>
        </div>

        ${st.palateAiResult ? `<div style="margin-bottom:12px">${renderPalateProfileBox(st.palateAiResult)}</div>` : ""}

        <div class="m-grid-4" style="margin-bottom:12px">
          ${kingdoms.map((k) => {
            const pct = k.total > 0 ? Math.round((k.unlocked / k.total) * 100) : 0;
            return `
              <div class="m-card-tight" style="cursor:pointer" onclick="MaestriChadex.openCatalogWithFilter({ base_id: '${esc(k.base_id)}' })">
                <div class="m-row-between m-xs" style="margin-bottom:4px">
                  <strong>${esc(k.base_name || k.base_id)}</strong>
                  <span class="m-num">${k.unlocked}/${k.total}</span>
                </div>
                <div class="m-progress slim"><div class="m-progress-bar accent" style="width:${pct}%"></div></div>
              </div>
            `;
          }).join("")}
        </div>

        <div class="m-grid-5">
          ${seals.map((s) => `
            <div class="m-card-tight">
              <div class="m-row-between m-xs" style="margin-bottom:4px">
                <strong>${esc(s.label)}</strong>
                <span class="m-badge">${esc(s.tier)}</span>
              </div>
              <div class="m-progress slim"><div class="m-progress-bar ok" style="width:${Math.min(100, s.pct || 0)}%"></div></div>
            </div>
          `).join("")}
        </div>

        <div class="m-grid-4" style="margin-top:12px">
          ${wheel.map((fam) => `
            <div class="m-card-tight" style="cursor:pointer;border-left:3px solid ${esc(fam.color)}" onclick="MaestriChadex.openCatalogWithFilter({ flavor_family: '${esc(fam.id)}' })">
              <div class="m-row-between m-xs" style="margin-bottom:3px">
                <strong>${esc(fam.label)}</strong>
                <span>${esc(fam.mastery_label)}</span>
              </div>
              <div class="m-progress slim"><div class="m-progress-bar" style="width:${Math.min(100, fam.pct || 0)}%;background:${esc(fam.color)}"></div></div>
            </div>
          `).join("")}
        </div>
      </div>

      <!-- 4. Mural de 24 Conquistas (18 + 6 Secretas) -->
      <div class="m-card">
        <div class="m-card-head">
          <h2>Conquistas (${badges.filter((b) => b.unlocked).length} / ${badges.length || 24})</h2>
          <span class="m-xs">18 conquistas + 6 secretas</span>
        </div>
        <div class="m-badges-grid">
          ${visibleBadges.map((bg) => `
            <div class="m-badge-tile ${bg.unlocked ? "" : "locked"}">
              <div class="m-row-between" style="gap:4px">
                <strong style="font-size:0.82rem">${esc(bg.name)}</strong>
                <span class="m-badge ${bg.unlocked ? "ok" : ""}">${bg.unlocked ? "✓" : `${bg.progress}/${bg.target}`}</span>
              </div>
              <div class="m-xs">${esc(bg.description || "")}</div>
              <div class="m-progress slim"><div class="m-progress-bar ${bg.unlocked ? "ok" : "accent"}" style="width:${Math.min(100, bg.pct ?? 0)}%"></div></div>
            </div>
          `).join("")}
        </div>

        <h3 style="margin:14px 0 8px;font-size:0.85rem;color:var(--accent)">Conquistas Secretas (${secretBadges.filter((b) => b.unlocked).length} / ${secretBadges.length})</h3>
        <div class="m-badges-grid">
          ${secretBadges.map((bg) => `
            <div class="m-badge-tile ${bg.unlocked ? "" : "secret-locked"}">
              <div class="m-row-between" style="gap:4px">
                <strong style="font-size:0.82rem">${esc(bg.name)}</strong>
                <span class="m-badge ${bg.unlocked ? "ok" : "purple"}">${bg.unlocked ? "Revelada" : "Secreta"}</span>
              </div>
              <div class="m-xs">${esc(bg.description || "")}</div>
            </div>
          `).join("")}
        </div>
      </div>
    `;
  }

  /* ---------- HELPERS DE RENDERIZAÇÃO ---------- */

  function renderSmartChallengeBanner(res) {
    const { esc, fmt } = MaestriAPI;
    const d = res?.data || {};
    const alc = d.custom_alchemy;
    const blend = d.blend;
    return `
      <div class="m-card-tight" style="margin-top:10px;border-color:rgba(212,163,89,0.42)">
        <div class="m-row-between" style="margin-bottom:5px">
          <strong>${esc(d.headline || "Desafio Quíron")}</strong>
          <span class="m-badge purple">${res.offline ? "Local" : esc(res.model_used || "Quíron AI")}</span>
        </div>
        <div class="m-xs" style="margin-bottom:8px">${esc(d.rationale || "")}</div>
        ${alc ? renderAlchemyRecipePreviewCard(alc, "smart_challenge") : (blend ? `
          <div class="m-row-between" style="flex-wrap:wrap;gap:6px">
            <span class="m-xs"><strong>${esc(blend.name)}</strong> <span class="mono">${esc(blend.id)}</span> • ${fmt.currency(blend.cost_per_cup)}</span>
            <div class="m-row" style="gap:5px">
              <button type="button" class="small primary" onclick="MaestriChadex.openTimerModal('${esc(blend.id)}')">Preparar</button>
              <button type="button" class="small" onclick="MaestriChadex.openBlendDetailModal('${esc(blend.id)}')">Abrir no Álbum</button>
            </div>
          </div>
        ` : "")}
      </div>
    `;
  }

  function renderAlchemyRecipePreviewCard(rec, sourceKey, metaRes = null) {
    if (!rec) return "";
    const { esc, fmt } = MaestriAPI;
    const decMin = Math.round((rec.decoction_sec || 0) / 60);
    const steepMin = Math.max(1, Math.round((rec.steep_sec || 300) / 60));

    return `
      <div class="m-card-tight" style="border-color:rgba(212,163,89,0.42)">
        <div class="m-row-between" style="margin-bottom:6px;gap:6px;flex-wrap:wrap">
          <div class="m-row" style="gap:6px">
            <strong style="font-size:0.96rem">${esc(rec.name)}</strong>
            <span class="m-badge ${rec.has_base ? "info" : "purple"}">${rec.has_base ? "Com Base" : "Sem Base"}</span>
            <span class="m-badge ok">${fmt.currency(rec.cost_per_cup_brl)}/xíc</span>
          </div>
          ${metaRes ? `<span class="m-xs">${metaRes.offline ? "Modo local" : esc(metaRes.model_used || "")}</span>` : ""}
        </div>

        <div class="m-xs" style="margin-bottom:8px">${esc(rec.tagline || "")}</div>
        <div class="m-row" style="gap:5px;flex-wrap:wrap;margin-bottom:8px">
          ${(rec.ingredients || []).map((ing) => `
            <span class="m-badge ${ing.prep_step === "ferver" ? "warn" : ""}">
              ${esc(ing.short_name || ing.name || ing.ingredient_id)}: <strong>${fmt.num(ing.grams, 2)}g</strong>
            </span>
          `).join("")}
        </div>
        <div class="m-xs" style="margin-bottom:8px;line-height:1.45;color:var(--text)">
          <strong>Preparo:</strong> ${esc(rec.prep_method_label || rec.prep_method)} • ${rec.water_ml || 250} ml • ${rec.temp_c || 95}°C${decMin > 0 ? ` • Ferver ${decMin} min` : ""} • Abafar ${steepMin} min<br/>
          ${rec.why_it_works ? `${esc(rec.why_it_works)}` : ""}
          ${rec.prep_tips ? `<br/><span style="color:var(--accent)">Dica: ${esc(rec.prep_tips)}</span>` : ""}
        </div>

        ${rec.duplicate_existing ? `
          <div class="m-alert m-alert-warn" style="margin-bottom:8px;padding:8px 10px;font-size:0.79rem">
            <span>Este chá já está no álbum: <strong>${esc(rec.duplicate_existing.name)}</strong> (${esc(rec.duplicate_existing.id)}).</span>
          </div>
        ` : ""}

        <div class="m-row" style="gap:6px;justify-content:flex-end;flex-wrap:wrap">
          ${sourceKey === "alchemy" ? `<button type="button" class="small" onclick="MaestriChadex.runCreateAlchemy()">Gerar outra</button>` : ""}
          ${rec.duplicate_existing ? `
            <button type="button" class="small" onclick="MaestriChadex.openBlendDetailModal('${esc(rec.duplicate_existing.id)}')">Abrir existente</button>
            <button type="button" class="small primary" onclick="MaestriChadex.saveAlchemyRecipe('${esc(sourceKey)}', true)">Salvar dicas no existente</button>
          ` : `
            <button type="button" class="small primary" onclick="MaestriChadex.saveAlchemyRecipe('${esc(sourceKey)}', true)">Salvar no Álbum e Preparar</button>
          `}
        </div>
      </div>
    `;
  }

  function renderRestockSuggestionBox(res) {
    const { esc, fmt } = MaestriAPI;
    const d = res?.data || {};
    return `
      <div class="m-card-tight" style="margin-bottom:14px;border-color:rgba(212,163,89,0.4)">
        <div class="m-row-between" style="margin-bottom:6px">
          <strong>Plano de Compra a Granel</strong>
          <span class="m-xs">${res.offline ? "Análise local" : esc(res.model_used || "")}</span>
        </div>
        <div class="m-xs" style="margin-bottom:8px">${esc(d.summary || "")}</div>
        <div class="m-grid-2">
          <div>
            <strong class="m-xs">Reposição Prioritária</strong>
            ${(d.restock_items || []).map((it) => `
              <div class="m-row-between m-xs" style="padding:4px 0;border-bottom:1px solid var(--border)">
                <span><strong>${esc(it.name)}</strong> (${it.suggested_grams}g)</span>
                <span class="m-num">${fmt.currency(it.estimated_cost_brl)}</span>
              </div>
            `).join("")}
          </div>
          <div>
            <strong class="m-xs">Sugestões de Novos Ingredientes</strong>
            ${(d.new_ingredients_ideas || []).map((nw) => `
              <div class="m-xs" style="padding:4px 0;border-bottom:1px solid var(--border)">
                <strong>${esc(nw.name)}</strong> (${esc(nw.group)} • ${nw.suggested_grams}g) — ${esc(nw.why_expand)}
              </div>
            `).join("")}
          </div>
        </div>
      </div>
    `;
  }

  function renderPalateProfileBox(res) {
    const { esc } = MaestriAPI;
    const d = res?.data || {};
    const sigs = d.signature_recipes || [];
    return `
      <div class="m-card-tight" style="border-color:rgba(212,163,89,0.4)">
        <div class="m-row-between" style="margin-bottom:6px">
          <strong>Perfil de Paladar: ${esc(d.palate_archetype || "Alquimista")}</strong>
          <span class="m-xs">${res.offline ? "Local" : esc(res.model_used || "")}</span>
        </div>
        <div class="m-xs" style="margin-bottom:8px;color:var(--text)">${esc(d.executive_summary || "")}</div>
        ${sigs.length ? `
          <div class="m-stack" style="gap:8px;margin-top:6px">
            ${sigs.map((rec, idx) => renderAlchemyRecipePreviewCard(rec, `palate_${idx}`)).join("")}
          </div>
        ` : ""}
      </div>
    `;
  }

  function formatIngredients(b, withGrams = false) {
    if (Array.isArray(b.ingredients) && b.ingredients.length) {
      return b.ingredients.map((x) => {
        if (typeof x === "string") return x;
        const nm = x.short_name || x.name || x.ingredient_id || x.id;
        const g = x.dose_g ?? x.grams;
        return withGrams && g ? `${nm} (${g}g)` : nm;
      }).join(" + ");
    }
    if (Array.isArray(b.ingredient_ids) && b.ingredient_ids.length) {
      return b.ingredient_ids.map((id) => {
        const j = st.jars.find((jar) => jar.id === id);
        return j ? (j.short_name || j.name) : id;
      }).join(" + ");
    }
    return b.description || "--";
  }

  /* ---------- TIMER INTERATIVO (VOLUME, 2ª INFUSÃO, FLASH & COLD BREW) ---------- */

  function _timerDoseMultiplier() {
    const vol = Number(st.timer.volumeMl || 250);
    const inf = Number(st.timer.infusionNumber || 1);
    if (inf >= 2) return 0;
    const styleMult = st.timer.prepStyle === "flash_brew" ? 1.35 : 1.0;
    return (vol / 250.0) * styleMult;
  }

  function _formatScaledIngredients(blend) {
    const mult = _timerDoseMultiplier();
    const { fmt } = MaestriAPI;
    return (blend.ingredients || []).map((i) => {
      const g = mult === 0 ? 0 : Number((Number(i.dose_g || 0) * mult).toFixed(2));
      return `${i.short_name || i.name} (${mult === 0 ? "mesmas folhas" : `${fmt.num(g, 2)}g`})`;
    }).join(" + ");
  }

  function _buildPrepSteps(blend, opts = {}) {
    const style = opts.prepStyle || st.timer.prepStyle || blend.prep_method || "infusao";
    const vol = Number(opts.volumeMl || st.timer.volumeMl || blend.water_ml || 250);
    const infNum = Number(opts.infusionNumber || st.timer.infusionNumber || 1);
    const extraSec = infNum >= 2 ? 45 * (infNum - 1) : 0;
    const temp = blend.temp_c || 95;
    const decSec = Number(blend.decoction_sec || 0);
    const steepSec = Number(blend.steep_sec || ((blend.steep_min || 5) * 60)) + extraSec;
    const mult = _timerDoseMultiplier();
    const boilItems = (blend.ingredients || []).filter((i) => i.prep_step === "ferver").map((i) => `${i.short_name || i.name} (${mult === 0 ? "reuso" : `${Number((i.dose_g * mult).toFixed(2))}g`})`);
    const steepItems = (blend.ingredients || []).filter((i) => i.prep_step !== "ferver").map((i) => `${i.short_name || i.name} (${mult === 0 ? "reuso" : `${Number((i.dose_g * mult).toFixed(2))}g`})`);

    if (style === "flash_brew") {
      const hotWater = Math.round(vol * 0.55);
      const iceWeight = vol - hotWater;
      return [
        {
          title: `Flash Brew (${hotWater}ml quente + ${iceWeight}g gelo)`,
          instruction: `Infusione ${_formatScaledIngredients(blend)} em ${hotWater} ml de água a ${temp}°C, tampado.`,
          seconds: Math.max(90, steepSec),
          isDecoction: false,
        },
        {
          title: "Choque Térmico sobre Gelo",
          instruction: `Coe diretamente sobre ${iceWeight} g de gelo para resfriar sem diluir o aroma.`,
          seconds: 30,
          isDecoction: false,
        },
      ];
    }
    if (style === "cold_brew") {
      return [{
        title: `Cold Brew (${st.timer.coldBrewHours || 8}h • ${vol} ml)`,
        instruction: `Misture ${_formatScaledIngredients(blend)} em ${vol} ml de água filtrada gelada e inicie o timer persistente abaixo.`,
        seconds: Math.round((st.timer.coldBrewHours || 8) * 3600),
        isDecoction: false,
      }];
    }
    if (style === "infusao_dupla" && decSec > 0 && infNum === 1) {
      return [
        { title: "Etapa 1/2 — Decocção Leve", instruction: `Ferva ${vol} ml com ${boilItems.join(" + ") || "especiarias/frutas duras"}.`, seconds: decSec, isDecoction: true },
        { title: `Etapa 2/2 — Abafar (${temp}°C)`, instruction: `Desligue o fogo, adicione ${steepItems.join(" + ") || "itens delicados"} e tampe.`, seconds: steepSec, isDecoction: false },
      ];
    }
    if (style === "decoccao_leve" && decSec > 0 && infNum === 1) {
      return [
        { title: "Etapa 1/2 — Decocção em Fogo Baixo", instruction: `Ferva ${vol} ml com ${_formatScaledIngredients(blend)} tampado.`, seconds: decSec, isDecoction: true },
        { title: "Etapa 2/2 — Descanso Tampado", instruction: "Desligue o fogo e deixe repousar tampado antes de coar.", seconds: Math.max(60, steepSec), isDecoction: false },
      ];
    }
    return [{
      title: infNum >= 2 ? `${infNum}ª Infusão (+${extraSec}s • 0g estoque)` : `Infusão Tampada (${temp}°C)`,
      instruction: `Despeje ${vol} ml de água a ${temp}°C sobre ${_formatScaledIngredients(blend)} e tampe.`,
      seconds: Math.max(60, steepSec),
      isDecoction: false,
    }];
  }

  function _stopTimerInterval() {
    if (st.timer.tickerId) { clearInterval(st.timer.tickerId); st.timer.tickerId = null; }
    if (st.timer.running) {
      st.timer.remainingSec = getBrewRemainingSec();
      st.timer.stepEndsAt = null;
      st.timer.running = false;
    }
  }

  function _playSoftBeep() {
    try {
      const ctx = new (window.AudioContext || window.webkitAudioContext)();
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.setValueAtTime(660, ctx.currentTime);
      osc.frequency.exponentialRampToValueAtTime(880, ctx.currentTime + 0.18);
      gain.gain.setValueAtTime(0.12, ctx.currentTime);
      gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.45);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start();
      osc.stop(ctx.currentTime + 0.46);
    } catch (_) {}
  }

  function _formatTimerClock(sec) {
    const s = Math.max(0, Math.floor(sec));
    const hh = Math.floor(s / 3600);
    const mm = Math.floor((s % 3600) / 60);
    const ss = s % 60;
    if (hh > 0) return `${String(hh).padStart(2, "0")}:${String(mm).padStart(2, "0")}:${String(ss).padStart(2, "0")}`;
    return `${String(mm).padStart(2, "0")}:${String(ss).padStart(2, "0")}`;
  }

  function _renderTimerModalContent() {
    const box = document.getElementById("chadexTimerBody");
    if (!box || !st.timer.blend) return;
    const { esc, fmt } = MaestriAPI;
    const b = st.timer.blend;
    const step = st.timer.steps[st.timer.stepIdx] || st.timer.steps[0];
    const rem = getBrewRemainingSec();
    const totalStep = Math.max(1, step.seconds);
    const pct = st.timer.finished ? 100 : Math.min(100, Math.round(((totalStep - rem) / totalStep) * 100));
    const usedDec = st.timer.steps.some((s) => s.isDecoction);
    const mult = _timerDoseMultiplier();
    const scaledCost = Number(b.cost_per_cup || 0) * mult;
    const baseStyle = b.prep_method || "infusao";
    const ings = b.ingredients || [];
    const checkedCount = ings.filter((i) => st.timer.ingredientsChecked[i.id]).length;

    box.innerHTML = `
      <div class="m-stack" style="gap:11px">
        <div class="m-row-between" style="flex-wrap:wrap;gap:6px">
          <div class="m-seg-bar">
            ${[250, 350, 500, 1000].map((v) => `
              <button type="button" class="m-seg-btn ${st.timer.volumeMl === v ? "active" : ""}"
                onclick="MaestriChadex.setTimerOption('volumeMl', ${v})">${v === 1000 ? "1L" : `${v}ml`}</button>
            `).join("")}
          </div>
          <button type="button" class="small ${st.timer.infusionNumber >= 2 ? "btn-ok" : ""}"
            onclick="MaestriChadex.setTimerOption('infusionNumber', ${st.timer.infusionNumber >= 2 ? 1 : 2})">
            ${st.timer.infusionNumber >= 2 ? "2ª Infusão ativa (0g)" : "2ª Infusão (+45s)"}
          </button>
        </div>

        <div class="m-row-between" style="flex-wrap:wrap;gap:6px">
          <div class="m-seg-bar">
            <button type="button" class="m-seg-btn ${st.timer.prepStyle === baseStyle ? "active" : ""}" onclick="MaestriChadex.setTimerOption('prepStyle', '${esc(baseStyle)}')">Padrão</button>
            <button type="button" class="m-seg-btn ${st.timer.prepStyle === "flash_brew" ? "active" : ""}" onclick="MaestriChadex.setTimerOption('prepStyle', 'flash_brew')">Flash Brew</button>
            <button type="button" class="m-seg-btn ${st.timer.prepStyle === "cold_brew" ? "active" : ""}" onclick="MaestriChadex.setTimerOption('prepStyle', 'cold_brew')">Cold Brew</button>
          </div>
          <span class="m-xs m-num">${mult === 0 ? "R$ 0,00 (reuso)" : fmt.currency(scaledCost)}</span>
        </div>

        <!-- Checklist tátil de pesagem dos ingredientes -->
        <div class="m-card-tight">
          <div class="m-row-between m-xs" style="margin-bottom:6px">
            <strong>Pesagem dos ingredientes (${checkedCount}/${ings.length})</strong>
            <span class="m-xs">Toque ao pesar na balança</span>
          </div>
          <div class="m-row" style="gap:6px;flex-wrap:wrap">
            ${ings.map((i) => {
              const gScaled = mult === 0 ? 0 : Number((Number(i.dose_g || 0) * mult).toFixed(2));
              const isDone = Boolean(st.timer.ingredientsChecked[i.id]);
              return `
                <button type="button" class="m-brew-ing-check ${isDone ? "done" : ""}"
                  onclick="MaestriChadex.toggleBrewIngredient('${esc(i.id)}')">
                  <span>${isDone ? "✓" : "○"}</span>
                  <span>${esc(i.short_name || i.name)}: <strong>${mult === 0 ? "mesmas folhas" : `${fmt.num(gScaled, 2)}g`}</strong></span>
                </button>
              `;
            }).join("")}
          </div>
        </div>

        ${st.timer.prepStyle === "cold_brew" ? `
          <div class="m-card-tight" style="text-align:center;border-color:rgba(108,155,194,0.45)">
            <div style="font-weight:700;margin-bottom:6px">Cold Brew na Geladeira</div>
            <div class="m-xs" style="margin-bottom:10px">O cronômetro continua contando no servidor mesmo após fechar o aplicativo.</div>
            <div class="m-row" style="justify-content:center;gap:6px;margin-bottom:10px">
              ${[6, 8, 10, 12].map((h) => `
                <button type="button" class="small ${st.timer.coldBrewHours === h ? "primary" : ""}"
                  onclick="MaestriChadex.setTimerOption('coldBrewHours', ${h})">${h}h</button>
              `).join("")}
            </div>
            <button type="button" class="primary" onclick="MaestriChadex.startColdBrewFromTimer('${esc(b.id)}')">
              Iniciar Cold Brew (${st.timer.volumeMl}ml • ${st.timer.coldBrewHours}h)
            </button>
          </div>
        ` : `
          <div class="m-timer-stage ${st.timer.finished ? "done" : ""}">
            <div class="m-xs" style="text-transform:uppercase;letter-spacing:0.06em;color:var(--accent)">${esc(step.title)}</div>
            <div class="m-timer-clock" id="chadexModalBrewClock">${st.timer.finished ? "PRONTO" : _formatTimerClock(rem)}</div>
            <div class="m-xs" style="max-width:440px;margin:0 auto 10px">${esc(step.instruction)}</div>
            <div class="m-progress"><div class="m-progress-bar ${st.timer.finished ? "ok" : "xp"}" id="chadexModalBrewBar" style="width:${pct}%"></div></div>
          </div>

          <!-- Timeline das etapas -->
          <div class="m-stack" style="gap:5px">
            ${st.timer.steps.map((sItem, idx) => {
              const isCur = !st.timer.finished && idx === st.timer.stepIdx;
              const isDone = Boolean(sItem.completed) || st.timer.finished || idx < st.timer.stepIdx;
              return `
                <div class="m-brew-step-row ${isCur ? "active" : ""} ${isDone ? "done" : ""}">
                  <div>
                    <strong>${isDone ? "✓ " : isCur ? "▶ " : `${idx + 1}. `}${esc(sItem.title)}</strong>
                    <div class="m-xs">${esc(sItem.instruction)}</div>
                  </div>
                  <span class="m-xs mono">${_formatTimerClock(sItem.seconds)}</span>
                </div>
              `;
            }).join("")}
          </div>

          <div class="m-row" style="justify-content:center;gap:6px;flex-wrap:wrap">
            ${!st.timer.finished ? `
              <button type="button" class="${st.timer.running ? "btn-warn" : "primary"}" onclick="MaestriChadex.toggleTimerRun()">${st.timer.running ? "Pausar" : "Iniciar"}</button>
              <button type="button" class="small" onclick="MaestriChadex.adjustBrewTimer(-30)">-30s</button>
              <button type="button" class="small" onclick="MaestriChadex.adjustBrewTimer(30)">+30s</button>
              <button type="button" class="small" onclick="MaestriChadex.advanceTimerStep()">${st.timer.stepIdx + 1 < st.timer.steps.length ? "Próxima etapa" : "Concluir etapa"}</button>
            ` : ""}
            <button type="button" class="btn-ok" onclick="MaestriChadex.finishTimerAndRate('${esc(b.id)}', ${usedDec})">Coar e Avaliar</button>
            <button type="button" class="small" onclick="MaestriChadex.finishTimerQuickDrink('${esc(b.id)}', ${usedDec})">Só Registrar</button>
            <button type="button" class="small danger" onclick="MaestriChadex.discardBrewSession()">Descartar</button>
          </div>
          <div class="m-xs" style="text-align:center">Você pode fechar esta janela ou trocar de aba — o preparo continua salvo e ativo no topo.</div>
        `}
      </div>
    `;
  }

  function toggleBrewIngredient(ingId) {
    if (!st.timer.blend) return;
    st.timer.ingredientsChecked[ingId] = !st.timer.ingredientsChecked[ingId];
    saveBrewDraft();
    _renderTimerModalContent();
    if (MaestriAPI.state.activeTab === "chadex") render();
  }

  function adjustBrewTimer(deltaSec) {
    if (!st.timer.blend || st.timer.finished) return;
    const next = Math.max(5, getBrewRemainingSec() + Number(deltaSec || 0));
    st.timer.remainingSec = next;
    if (st.timer.running) {
      st.timer.stepEndsAt = Date.now() + next * 1000;
    }
    saveBrewDraft();
    _syncBrewHudDom();
    _renderTimerModalContent();
  }

  function setTimerOption(key, val) {
    _stopTimerInterval();
    st.timer[key] = val;
    if (st.timer.blend) {
      const steps = _buildPrepSteps(st.timer.blend);
      st.timer.steps = steps;
      st.timer.stepIdx = 0;
      st.timer.remainingSec = steps[0].seconds;
      st.timer.stepEndsAt = null;
      st.timer.finished = false;
    }
    saveBrewDraft();
    _renderTimerModalContent();
    if (MaestriAPI.state.activeTab === "chadex") render();
  }

  function reopenActiveBrewModal() {
    if (!st.timer.blend) return;
    MaestriAPI.openModal({
      title: `Preparo: ${st.timer.blend.name}`,
      size: "md",
      html: `<div id="chadexTimerBody"></div>`,
      onMount() { _renderTimerModalContent(); },
    });
  }

  async function openTimerModal(blendId, opts = {}) {
    // Se já está preparando o MESMO chá, apenas reabre o painel sem zerar!
    if (st.timer.blend && st.timer.blend.id === blendId && !opts.forceReset) {
      reopenActiveBrewModal();
      return;
    }
    // Se há outro chá em preparo ativo, pede confirmação antes de substituir
    if (st.timer.blend && st.timer.blend.id !== blendId) {
      if (!confirm(`Você já tem "${st.timer.blend.name}" em preparo. Deseja substituir pelo novo chá?`)) {
        return;
      }
      clearBrewDraft();
    }

    let b = null;
    try {
      b = await MaestriAPI.fetchJson(`/api/maestri/chadex/blends/${encodeURIComponent(blendId)}`);
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
      return;
    }
    const vol = Number(opts.volumeMl || b.water_ml || 250);
    const style = opts.prepStyle || b.prep_method || "infusao";
    const infNum = Number(opts.infusionNumber || 1);
    const steps = _buildPrepSteps(b, { volumeMl: vol, prepStyle: style, infusionNumber: infNum });

    st.timer = {
      tickerId: null,
      blend: b,
      steps,
      stepIdx: 0,
      remainingSec: steps[0].seconds,
      stepEndsAt: null,
      startedAt: Date.now(),
      accumulatedSec: 0,
      running: false,
      finished: false,
      volumeMl: vol,
      prepStyle: style,
      infusionNumber: infNum,
      coldBrewHours: 8,
      ingredientsChecked: {},
      draftRestored: false,
    };
    saveBrewDraft();
    if (MaestriAPI.state.activeTab === "chadex" && st.overview) render();

    MaestriAPI.openModal({
      title: `Preparo: ${b.name}`,
      size: "md",
      html: `<div id="chadexTimerBody"></div>`,
      onMount() { _renderTimerModalContent(); },
    });
  }

  function toggleTimerRun() {
    if (!st.timer.blend || st.timer.finished) return;
    if (st.timer.running) {
      _stopTimerInterval();
    } else {
      const rem = Math.max(1, getBrewRemainingSec());
      st.timer.running = true;
      st.timer.stepEndsAt = Date.now() + rem * 1000;
      ensureBrewTicker();
    }
    saveBrewDraft();
    _renderTimerModalContent();
    if (MaestriAPI.state.activeTab === "chadex" && st.overview) render();
  }

  function advanceTimerStep() {
    if (!st.timer.blend) return;
    const curStep = st.timer.steps[st.timer.stepIdx];
    if (curStep) {
      curStep.completed = true;
      curStep.completedAt = new Date().toISOString();
      curStep.actualSec = Math.max(5, Number(curStep.seconds || 0) - getBrewRemainingSec());
    }
    _stopTimerInterval();
    if (st.timer.stepIdx + 1 < st.timer.steps.length) {
      st.timer.stepIdx += 1;
      st.timer.remainingSec = st.timer.steps[st.timer.stepIdx].seconds;
      st.timer.stepEndsAt = null;
    } else {
      st.timer.remainingSec = 0;
      st.timer.stepEndsAt = null;
      st.timer.finished = true;
    }
    saveBrewDraft();
    _renderTimerModalContent();
    if (MaestriAPI.state.activeTab === "chadex" && st.overview) render();
  }

  function discardBrewSession() {
    if (!st.timer.blend) return;
    if (!confirm(`Descartar o preparo atual de "${st.timer.blend.name}"?`)) return;
    clearBrewDraft();
    MaestriAPI.closeModal();
    if (MaestriAPI.state.activeTab === "chadex" && st.overview) render();
    MaestriAPI.showToast("Preparo descartado.", "info");
  }

  function finishTimerAndRate(blendId, usedDecoction) {
    const opts = {
      usedDecoction,
      volumeMl: st.timer.volumeMl || 250,
      infusionNumber: st.timer.infusionNumber || 1,
      prepStyle: st.timer.prepStyle || "infusao",
      actualSteepSec: getBrewElapsedSec(),
      actualTempC: st.timer.blend?.temp_c || 95,
      mode: (st.timer.prepStyle === "flash_brew" || st.timer.prepStyle === "cold_brew") ? "Gelado" : "Quente",
    };
    clearBrewDraft();
    MaestriAPI.closeModal();
    if (MaestriAPI.state.activeTab === "chadex" && st.overview) render();
    openRateModal(blendId, opts);
  }

  async function finishTimerQuickDrink(blendId, usedDecoction) {
    const opts = {
      usedDecoction,
      volumeMl: st.timer.volumeMl || 250,
      infusionNumber: st.timer.infusionNumber || 1,
      prepStyle: st.timer.prepStyle || "infusao",
      servedMode: (st.timer.prepStyle === "flash_brew" || st.timer.prepStyle === "cold_brew") ? "Gelado" : "Quente",
    };
    clearBrewDraft();
    MaestriAPI.closeModal();
    await drinkBlend(blendId, opts);
  }

  async function startColdBrewFromTimer(blendId) {
    try {
      await MaestriAPI.fetchJson("/api/maestri/chadex/cold-brews/start", {
        method: "POST",
        body: { blend_id: blendId, volume_ml: st.timer.volumeMl || 500, duration_hours: st.timer.coldBrewHours || 8 },
      });
      const volDone = st.timer.volumeMl || 500;
      const hrsDone = st.timer.coldBrewHours || 8;
      clearBrewDraft();
      MaestriAPI.closeModal();
      st.subtab = "today";
      MaestriAPI.showToast(`Cold Brew (${volDone}ml • ${hrsDone}h) iniciado!`, "ok");
      await load();
    } catch (err) {
      MaestriAPI.showToast(`Cold Brew: ${err.message}`, "err");
    }
  }

  async function finishColdBrew(cbId, blendId, openRateAfter = true) {
    try {
      await MaestriAPI.fetchJson(`/api/maestri/chadex/cold-brews/${cbId}/finish`, { method: "POST" });
      MaestriAPI.showToast("Cold Brew concluído.", "ok");
      await load();
      if (openRateAfter && blendId) {
        openRateModal(blendId, { mode: "Gelado", prepStyle: "cold_brew", logCup: false });
      }
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  /* ---------- FILTERS, ROULETTE, AI, LAB & CRUD ACTIONS ---------- */

  function selectCatalogSegment(seg) {
    st.filters.architecture = "";
    st.filters.status = "";
    if (seg === "favorite") st.filters.status = "favorite";
    else if (seg !== "all") st.filters.architecture = seg;
    st.filters.offset = 0;
    fetchBlends().then(render);
  }

  function toggleAdvancedFilters() {
    st.showAdvancedFilters = !st.showAdvancedFilters;
    render();
  }

  function clearSingleFilter(key) {
    if (key === "only_in_stock" || key === "high_stock_only") st.filters[key] = false;
    else st.filters[key] = "";
    st.filters.offset = 0;
    fetchBlends().then(render);
  }

  function onSearchInput(val) {
    st.filters.q = val;
    st.filters.offset = 0;
    clearTimeout(st.searchDebounce);
    st.searchDebounce = setTimeout(async () => { await fetchBlends(); render(); }, 240);
  }

  async function setFilter(key, val) {
    st.filters[key] = val;
    st.filters.offset = 0;
    await fetchBlends();
    render();
  }

  async function goPage(page) {
    st.filters.offset = Math.max(0, (page - 1) * st.filters.limit);
    await fetchBlends();
    render();
  }

  function setRouletteGoal(g) { st.rouletteGoal = g; }

  async function spinRoulette() {
    try {
      const qs = st.rouletteGoal ? `?goal=${encodeURIComponent(st.rouletteGoal)}` : "";
      const res = await MaestriAPI.fetchJson(`/api/maestri/chadex/roulette${qs}`);
      st.rouletteBlend = res.blend || res;
      render();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  async function runSmartChallenge() {
    st.busyAction = "challenge";
    render();
    try {
      st.smartChallengeResult = await MaestriAPI.fetchJson("/api/maestri/ai/chadex/smart-challenge", {
        method: "POST",
        body: { goal: st.rouletteGoal, permitir_sem_base: true },
      });
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    } finally {
      st.busyAction = "";
      render();
    }
  }

  async function setWeather(w) {
    st.weather = w;
    st.sommelierAiResult = null;
    try {
      st.sommelierNow = await MaestriAPI.fetchJson(`/api/maestri/chadex/sommelier-now?weather=${encodeURIComponent(w)}`);
    } catch (_) {}
    render();
  }

  async function runProactiveSommelierAi() {
    st.busyAction = "sommelier_ai";
    render();
    try {
      st.sommelierAiResult = await MaestriAPI.fetchJson("/api/maestri/ai/chadex/sommelier-proactive", {
        method: "POST",
        body: { weather: st.weather },
      });
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    } finally {
      st.busyAction = "";
      render();
    }
  }

  async function toggleFlavorFamily(famId) {
    st.filters.flavor_family = st.filters.flavor_family === famId ? "" : famId;
    st.filters.offset = 0;
    await fetchBlends();
    render();
  }

  async function toggleMoodFilter(moodId) {
    st.filters.mood = st.filters.mood === moodId ? "" : moodId;
    st.filters.offset = 0;
    await fetchBlends();
    render();
  }

  function setViewMode(mode) { st.viewMode = mode === "collector" ? "collector" : "standard"; render(); }

  function toggleCompare(blendId) {
    const idx = st.compareIds.indexOf(blendId);
    if (idx >= 0) st.compareIds.splice(idx, 1);
    else {
      if (st.compareIds.length >= 3) { MaestriAPI.showToast("Máximo de 3 blends no comparador.", "warn"); return; }
      st.compareIds.push(blendId);
    }
    render();
  }

  function clearCompare() { st.compareIds = []; render(); }

  async function openCompareModal() {
    if (st.compareIds.length < 2) return;
    const { esc, fmt, rankBadgeHtml, starsHtml } = MaestriAPI;
    try {
      const res = await MaestriAPI.fetchJson("/api/maestri/chadex/compare", { method: "POST", body: { blend_ids: st.compareIds } });
      const list = res.blends || [];
      MaestriAPI.openModal({
        title: `Comparador (${list.length} blends)`,
        size: "lg",
        html: `
          <div class="table-wrap">
            <table class="m-table-compact">
              <thead><tr><th>Critério</th>${list.map((b) => `<th>${esc(b.name)}</th>`).join("")}</tr></thead>
              <tbody>
                <tr><td>Arquitetura</td>${list.map((b) => `<td>${b.has_base ? "Com Base" : "Sem Base"} • ${esc(b.rarity)}</td>`).join("")}</tr>
                <tr><td>Ingredientes</td>${list.map((b) => `<td class="wrap m-xs">${esc(formatIngredients(b, true))}</td>`).join("")}</tr>
                <tr><td>Preparo</td>${list.map((b) => `<td>${esc(b.prep_method_label)} (${b.temp_c}°C)</td>`).join("")}</tr>
                <tr><td>Cafeína</td>${list.map((b) => `<td>${esc(b.caffeine)}</td>`).join("")}</tr>
                <tr><td>Custo</td>${list.map((b) => `<td class="m-num"><strong>${fmt.currency(b.cost_per_cup)}</strong></td>`).join("")}</tr>
                <tr><td>Afinidade</td>${list.map((b) => `<td>${starsHtml(b.sommelier_affinity ?? 3)}</td>`).join("")}</tr>
                <tr><td>Nota</td>${list.map((b) => `<td>${b.rating !== null && b.rating !== undefined ? `${rankBadgeHtml(b.rating)} ${fmt.num(b.rating, 1)}` : "Bloqueado"}</td>`).join("")}</tr>
                <tr><td>Sensorial</td>${list.map((b) => {
                  const s = b.sensory_averages || {};
                  return `<td class="m-xs m-num">C:${s.body_score ?? "-"} D:${s.sweetness_score ?? "-"} A:${s.acidity_score ?? "-"} Am:${s.bitterness_score ?? "-"}</td>`;
                }).join("")}</tr>
                <tr><td>Ação</td>${list.map((b) => `<td><button type="button" class="small primary" onclick="MaestriAPI.closeModal(); MaestriChadex.openTimerModal('${esc(b.id)}')">Preparar</button></td>`).join("")}</tr>
              </tbody>
            </table>
          </div>
        `,
      });
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  function setAlchemyField(key, val) {
    st[key] = val;
    if (key === "alchemyMode" || key === "alchemyZeroCaf") render();
  }

  function useAlchemyPreset(text) {
    st.alchemyPrompt = text;
    if (text.toLowerCase().includes("sem base")) st.alchemyMode = "sem_base_obrigatorio";
    render();
    runCreateAlchemy();
  }

  async function runCreateAlchemy() {
    st.busyAction = "alchemy";
    render();
    try {
      st.alchemyResult = await MaestriAPI.fetchJson("/api/maestri/ai/chadex/create-alchemy", {
        method: "POST",
        body: { request_text: st.alchemyPrompt, modo_base: st.alchemyMode, zero_caffeine: st.alchemyZeroCaf },
      });
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    } finally {
      st.busyAction = "";
      render();
    }
  }

  async function saveAlchemyRecipe(sourceKey, openTimerAfter = true) {
    let rec = null;
    if (sourceKey === "alchemy") rec = st.alchemyResult?.data;
    else if (sourceKey === "smart_challenge") rec = st.smartChallengeResult?.data?.custom_alchemy;
    else if (sourceKey === "refine") rec = st.refineResult?.data?.v2_recipe;
    else if (sourceKey.startsWith("palate_")) rec = (st.palateAiResult?.data?.signature_recipes || [])[Number(sourceKey.split("_")[1] || 0)];
    if (!rec) return;

    try {
      const created = await MaestriAPI.fetchJson("/api/maestri/chadex/custom", {
        method: "POST",
        body: {
          name: rec.name,
          subtitle_description: rec.tagline || "",
          has_base: Boolean(rec.has_base),
          base_id: rec.has_base ? rec.base_id : null,
          architecture: rec.parent_blend_id ? (rec.has_base ? "custom_usuario" : "tisana_sem_base") : "alquimia_ia",
          ingredients: (rec.ingredients || []).map((i) => ({
            ingredient_id: i.ingredient_id || i.id,
            grams: Number(i.grams || 0.5),
            role: i.role || "",
            prep_step: i.prep_step || "abafar",
          })),
          prep_method: rec.prep_method,
          water_ml: rec.water_ml || 250,
          temp_c: rec.temp_c || 95,
          decoction_sec: rec.decoction_sec || 0,
          steep_sec: rec.steep_sec || 300,
          description: `${rec.why_it_works || ""} ${rec.diet_synergy || ""}`.trim(),
          prep_tips: rec.prep_tips || "",
          rarity: rec.estimated_rarity || "Alquimia",
          xp_rarity: rec.xp_rarity || 90,
          version: rec.version || 1,
          parent_blend_id: rec.parent_blend_id || null,
          upsert_if_exists: !rec.parent_blend_id,
        },
      });
      MaestriAPI.showToast(created.already_existed_in_album ? `Dicas atualizadas em ${created.name}.` : `Salvo no catálogo: ${created.name}.`, "ok");
      await load();
      if (openTimerAfter) await openTimerModal(created.id);
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  async function _refreshLabPreview() {
    if (!st.labItems.length) { st.labPreview = null; return; }
    try {
      st.labPreview = await MaestriAPI.fetchJson("/api/maestri/chadex/lab/preview", {
        method: "POST",
        body: { ingredients: st.labItems, prep_method: st.labPrepMethod || null, water_ml: st.labWaterMl || 250 },
      });
    } catch (_) {}
  }

  async function toggleLabJar(jarId) {
    const idx = st.labItems.findIndex((x) => x.ingredient_id === jarId);
    if (idx >= 0) st.labItems.splice(idx, 1);
    else {
      if (st.labItems.length >= 6) { MaestriAPI.showToast("Máximo de 6 ingredientes.", "warn"); return; }
      const jar = st.jars.find((j) => j.id === jarId);
      const defaultG = jar ? (jar.dose_base_free_g || jar.base_dose_g || jar.dose_g || 0.7) : 0.7;
      st.labItems.push({ ingredient_id: jarId, grams: Number(defaultG) });
    }
    await _refreshLabPreview();
    render();
  }

  async function setLabGrams(idx, grams) {
    if (!st.labItems[idx]) return;
    st.labItems[idx].grams = grams;
    await _refreshLabPreview();
    render();
  }

  async function setLabField(key, val) {
    st[key] = val;
    if (key === "labPrepMethod" || key === "labWaterMl") { await _refreshLabPreview(); render(); }
  }

  function clearLab() {
    st.labItems = []; st.labPreview = null; st.labName = ""; st.labDesc = ""; st.labPrepMethod = "";
    render();
  }

  async function saveLabBlend(openTimerAfter = true) {
    if (!st.labItems.length) return;
    const autoName = st.labItems.map((i) => st.jars.find((x) => x.id === i.ingredient_id)?.short_name || i.ingredient_id).join(" + ");
    const name = st.labName.trim() || `${autoName} (Lab)`;
    const prev = st.labPreview || {};
    const hasBase = Boolean(prev.has_base);
    const firstBase = hasBase ? st.labItems.find((i) => st.jars.find((j) => j.id === i.ingredient_id && j.can_act_as_base))?.ingredient_id : null;
    try {
      const created = await MaestriAPI.fetchJson("/api/maestri/chadex/custom", {
        method: "POST",
        body: {
          name, has_base: hasBase, base_id: firstBase || null,
          architecture: hasBase ? "custom_usuario" : "tisana_sem_base",
          ingredients: st.labItems, prep_method: st.labPrepMethod || prev.prep_method || null,
          water_ml: st.labWaterMl || 250, temp_c: prev.temp_c || 95,
          decoction_sec: prev.decoction_sec || 0, steep_sec: prev.steep_sec || 300,
          description: st.labDesc.trim(), rarity: hasBase ? "Épico" : "Sem Base",
        },
      });
      MaestriAPI.showToast(`Receita salva: ${created.name}.`, "ok");
      clearLab();
      await load();
      if (openTimerAfter) await openTimerModal(created.id);
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  async function runRefineBlend(blendId) {
    const { esc } = MaestriAPI;
    MaestriAPI.showToast("Analisando receita para gerar próxima versão...", "info");
    try {
      const res = await MaestriAPI.fetchJson("/api/maestri/ai/chadex/refine-blend", { method: "POST", body: { blend_id: blendId } });
      st.refineResult = res;
      const d = res.data || {};
      MaestriAPI.openModal({
        title: "Refinamento Técnico (+40 XP)",
        size: "md",
        html: `
          <div class="m-stack" style="gap:10px">
            <div class="m-alert m-alert-info" style="margin:0"><span>${esc(d.diagnosis || "")}</span></div>
            ${(d.changes_summary || []).length ? `<ul class="m-xs" style="margin:0 0 0 16px">${d.changes_summary.map((c) => `<li>${esc(c)}</li>`).join("")}</ul>` : ""}
            ${renderAlchemyRecipePreviewCard(d.v2_recipe, "refine", res)}
          </div>
        `,
      });
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  async function runGenerateQuests() {
    st.questsBusy = true; render();
    try {
      await MaestriAPI.fetchJson("/api/maestri/ai/chadex/weekly-quests", { method: "POST", body: { apply_to_db: true } });
      MaestriAPI.showToast("Missões semanais renovadas.", "ok");
      await load();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    } finally {
      st.questsBusy = false; render();
    }
  }

  async function runPalateProfile() {
    st.busyAction = "palate"; render();
    try {
      st.palateAiResult = await MaestriAPI.fetchJson("/api/maestri/ai/chadex/palate-profile", { method: "POST" });
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    } finally {
      st.busyAction = ""; render();
    }
  }

  async function runRestockSuggest() {
    st.busyAction = "restock"; render();
    try {
      st.restockAiResult = await MaestriAPI.fetchJson("/api/maestri/ai/chadex/restock-suggest", { method: "POST" });
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    } finally {
      st.busyAction = ""; render();
    }
  }

  async function drinkBlend(blendId, opts = null) {
    try {
      const body = { cups: 1 };
      if (typeof opts === "boolean") body.used_decoction = opts;
      else if (opts && typeof opts === "object") {
        if (opts.usedDecoction !== undefined && opts.usedDecoction !== null) body.used_decoction = Boolean(opts.usedDecoction);
        if (opts.volumeMl) body.volume_ml = Number(opts.volumeMl);
        if (opts.infusionNumber) body.infusion_number = Number(opts.infusionNumber);
        if (opts.prepStyle) body.prep_style = opts.prepStyle;
        if (opts.servedMode) body.served_mode = opts.servedMode;
      }
      await MaestriAPI.fetchJson(`/api/maestri/chadex/blends/${encodeURIComponent(blendId)}/drink`, { method: "POST", body });
      MaestriAPI.showToast((body.infusion_number || 1) >= 2 ? "2ª Infusão registrada (0g debitado)." : `Preparo (${body.volume_ml || 250}ml) registrado.`, "ok");
      await load();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  async function toggleFavorite(blendId, nextFav) {
    try {
      await MaestriAPI.fetchJson(`/api/maestri/chadex/blends/${encodeURIComponent(blendId)}/favorite`, {
        method: "POST", body: { is_favorite: Boolean(nextFav) },
      });
      await load();
    } catch (err) { MaestriAPI.showToast(err.message, "err"); }
  }

  async function openRateModal(blendId, opts = {}) {
    const { esc } = MaestriAPI;
    let b = null;
    try { b = await MaestriAPI.fetchJson(`/api/maestri/chadex/blends/${encodeURIComponent(blendId)}`); } catch (_) { return; }

    const existingTags = new Set(b.quick_tags || []);
    const defaultDec = opts.usedDecoction !== undefined ? Boolean(opts.usedDecoction) : (b.prep_method === "decoccao_leve" || b.prep_method === "infusao_dupla");
    const defaultVol = Number(opts.volumeMl || 250);
    const defaultInf = Number(opts.infusionNumber || 1);
    const defaultStyle = opts.prepStyle || b.prep_method || "infusao";
    const defaultMode = opts.mode || b.mode || "Quente";
    const defaultLogCup = opts.logCup !== undefined ? Boolean(opts.logCup) : true;

    MaestriAPI.openModal({
      title: `Avaliar: ${b.name}`,
      size: "md",
      html: `
        <form id="chadexRateForm">
          <div class="form-grid" style="grid-template-columns:repeat(auto-fit,minmax(125px,1fr))">
            <div class="field"><label>Nota Geral (0–10) *</label><input type="number" step="0.5" min="0" max="10" id="rtRating" required value="${b.rating ?? 8.5}" /></div>
            <div class="field"><label>Aroma (0–10)</label><input type="number" step="0.5" min="0" max="10" id="rtAroma" value="${b.aroma ?? 8}" /></div>
            <div class="field"><label>Sabor (0–10)</label><input type="number" step="0.5" min="0" max="10" id="rtFlavor" value="${b.flavor ?? 8}" /></div>
            <div class="field"><label>Saciedade (0–10)</label><input type="number" step="0.5" min="0" max="10" id="rtSatiety" value="${b.satiety ?? 8}" /></div>
            <div class="field"><label>Volume</label><select id="rtVolume">${[250, 350, 500, 1000].map((v) => `<option value="${v}" ${defaultVol === v ? "selected" : ""}>${v === 1000 ? "1L" : `${v}ml`}</option>`).join("")}</select></div>
            <div class="field"><label>Passagem</label><select id="rtInfusion"><option value="1" ${defaultInf === 1 ? "selected" : ""}>1ª Infusão</option><option value="2" ${defaultInf >= 2 ? "selected" : ""}>2ª Infusão (0g)</option></select></div>
            <div class="field"><label>Estilo</label><select id="rtStyle">
              <option value="infusao" ${defaultStyle === "infusao" ? "selected" : ""}>Infusão</option>
              <option value="decoccao_leve" ${defaultStyle === "decoccao_leve" ? "selected" : ""}>Decocção</option>
              <option value="infusao_dupla" ${defaultStyle === "infusao_dupla" ? "selected" : ""}>Infusão Dupla</option>
              <option value="flash_brew" ${defaultStyle === "flash_brew" ? "selected" : ""}>Flash Brew</option>
              <option value="cold_brew" ${defaultStyle === "cold_brew" ? "selected" : ""}>Cold Brew</option>
            </select></div>
            <div class="field"><label>Temperatura</label><select id="rtMode">${["Quente", "Gelado", "Ambos"].map((m) => `<option value="${m}" ${defaultMode === m ? "selected" : ""}>${m}</option>`).join("")}</select></div>
          </div>

          <div class="m-sensory-grid">
            ${[["rtBody", "Corpo", 6], ["rtSweet", "Doçura", 5], ["rtAcid", "Acidez", 4], ["rtBitter", "Amargor", 3], ["rtBalance", "Equilíbrio", b.balance ?? 8]].map(([id, lbl, defVal]) => `
              <div>
                <div class="m-row-between m-xs"><span>${lbl}</span><strong class="m-num" id="${id}Val">${defVal}</strong></div>
                <input type="range" id="${id}" min="0" max="10" step="0.5" value="${defVal}" style="width:100%" oninput="document.getElementById('${id}Val').textContent=this.value" />
              </div>
            `).join("")}
          </div>

          <div style="margin-top:10px">
            <div class="m-xs" style="margin-bottom:5px"><strong>Tags rápidas</strong></div>
            <div class="m-row" style="gap:5px;flex-wrap:wrap">
              ${QUICK_TAGS.map((tg) => `<label class="m-tag-chip"><input type="checkbox" name="rtTag" value="${esc(tg)}" ${existingTags.has(tg) ? "checked" : ""} /><span>${esc(tg)}</span></label>`).join("")}
            </div>
          </div>

          <div class="m-row" style="gap:14px;margin-top:10px;flex-wrap:wrap">
            <label class="m-row" style="cursor:pointer"><input type="checkbox" id="rtLogCup" ${defaultLogCup ? "checked" : ""} /> <span class="m-xs">Debitar estoque</span></label>
            <label class="m-row" style="cursor:pointer"><input type="checkbox" id="rtDecoction" ${defaultDec ? "checked" : ""} /> <span class="m-xs">Usou decocção</span></label>
            <label class="m-row" style="cursor:pointer"><input type="checkbox" id="rtFav" ${b.is_favorite ? "checked" : ""} /> <span class="m-xs">Favorito</span></label>
          </div>

          <div class="field full" style="margin-top:10px">
            <label>Notas</label>
            <textarea class="m-textarea" id="rtNotes" placeholder="Observações sensoriais ou ajustes...">${esc(b.notes || "")}</textarea>
          </div>

          <div class="m-row-between" style="margin-top:14px">
            <button type="button" class="small" onclick="MaestriAPI.closeModal(); MaestriChadex.openBlendDetailModal('${esc(blendId)}')">Voltar à ficha</button>
            <div class="m-row" style="gap:6px">
              <button type="button" onclick="MaestriAPI.closeModal()">Cancelar</button>
              <button type="submit" class="primary">Salvar avaliação</button>
            </div>
          </div>
        </form>
      `,
      onMount(body, close) {
        body.querySelector("#chadexRateForm").addEventListener("submit", async (ev) => {
          ev.preventDefault();
          const quickTags = Array.from(body.querySelectorAll('input[name="rtTag"]:checked')).map((el) => el.value);
          try {
            const res = await MaestriAPI.fetchJson(`/api/maestri/chadex/blends/${encodeURIComponent(blendId)}/rate`, {
              method: "POST",
              body: {
                rating: Number(body.querySelector("#rtRating").value),
                aroma: Number(body.querySelector("#rtAroma").value),
                flavor: Number(body.querySelector("#rtFlavor").value),
                satiety: Number(body.querySelector("#rtSatiety").value),
                balance: Number(body.querySelector("#rtBalance").value),
                body_score: Number(body.querySelector("#rtBody").value),
                sweetness_score: Number(body.querySelector("#rtSweet").value),
                acidity_score: Number(body.querySelector("#rtAcid").value),
                bitterness_score: Number(body.querySelector("#rtBitter").value),
                volume_ml: Number(body.querySelector("#rtVolume").value),
                infusion_number: Number(body.querySelector("#rtInfusion").value),
                prep_style: body.querySelector("#rtStyle").value,
                mode: body.querySelector("#rtMode").value,
                notes: body.querySelector("#rtNotes").value.trim(),
                quick_tags: quickTags,
                used_decoction: body.querySelector("#rtDecoction").checked,
                actual_steep_sec: opts.actualSteepSec ? Number(opts.actualSteepSec) : null,
                actual_temp_c: opts.actualTempC ? Number(opts.actualTempC) : null,
                is_favorite: body.querySelector("#rtFav").checked,
                log_cup: body.querySelector("#rtLogCup").checked,
              },
            });
            close();
            let msg = `Avaliado! Rank ${res.blend?.rank || "-"}`;
            if (res.xp_delta > 0) msg += ` (+${res.xp_delta} XP)`;
            if ((res.newly_unlocked_badges || []).length) msg += ` • Nova conquista: ${res.newly_unlocked_badges.map((x) => x.name).join(", ")}`;
            MaestriAPI.showToast(msg, "ok");
            await load();
          } catch (err) {
            MaestriAPI.showToast(err.message, "err");
          }
        });
      },
    });
  }

  function openRestockModal(jarId) {
    const { esc } = MaestriAPI;
    const j = st.jars.find((x) => x.id === jarId);
    if (!j) return;
    MaestriAPI.openModal({
      title: `Repor: ${j.name}`,
      size: "sm",
      html: `
        <form id="restockJarForm">
          <div class="form-grid">
            <div class="field"><label>Gramas (+) *</label><input type="number" step="5" min="1" id="rsGrams" required value="50" /></div>
            <div class="field"><label>Preço / kg (R$)</label><input type="number" step="0.1" min="0" id="rsPrice" required value="${j.price_per_kg ?? 99.9}" /></div>
            <div class="field"><label>Lote</label><input type="text" id="rsLot" value="${esc(j.lot_code || "")}" /></div>
            <div class="field"><label>Validade</label><input type="date" id="rsExp" value="${esc(j.expires_at || "")}" /></div>
          </div>
          <div class="m-row" style="justify-content:flex-end;margin-top:14px;gap:6px">
            <button type="button" onclick="MaestriAPI.closeModal()">Cancelar</button>
            <button type="submit" class="primary">Registrar reposição</button>
          </div>
        </form>
      `,
      onMount(body, close) {
        body.querySelector("#restockJarForm").addEventListener("submit", async (ev) => {
          ev.preventDefault();
          const expRaw = body.querySelector("#rsExp").value.trim();
          try {
            const res = await MaestriAPI.fetchJson(`/api/maestri/chadex/jars/${encodeURIComponent(jarId)}/restock`, {
              method: "POST",
              body: {
                grams_added: Number(body.querySelector("#rsGrams").value),
                price_per_kg: Number(body.querySelector("#rsPrice").value),
                lot_code: body.querySelector("#rsLot").value.trim() || null,
                expires_at: expRaw || null,
                source: "manual",
              },
            });
            close();
            MaestriAPI.showToast(`+${res.grams_added}g adicionados em ${j.name}.`, "ok");
            MaestriAPI.markAllStale("chadex");
            await load();
          } catch (err) { MaestriAPI.showToast(err.message, "err"); }
        });
      },
    });
  }

  function openJarModal(jarId = null) {
    const { esc } = MaestriAPI;
    const j = jarId ? st.jars.find((x) => x.id === jarId) : null;
    MaestriAPI.openModal({
      title: j ? `Editar: ${j.name}` : "Novo Potinho",
      size: "sm",
      html: `
        <form id="chadexJarForm">
          <div class="form-grid">
            <div class="field full"><label>Nome *</label><input type="text" id="jrName" required value="${esc(j?.name || "")}" /></div>
            <div class="field"><label>Grupo</label><select id="jrGroup">${["Base", "Flor/Base", "Flor", "Fruta", "Especiaria"].map((g) => `<option value="${g}" ${(j?.group_type || "Especiaria") === g ? "selected" : ""}>${g}</option>`).join("")}</select></div>
            <div class="field"><label>Cafeína</label><select id="jrCaf">${["Zero", "Baixa", "Média", "Alta"].map((c) => `<option value="${c}" ${(j?.caffeine || "Zero") === c ? "selected" : ""}>${c}</option>`).join("")}</select></div>
            <div class="field"><label>Comprado (g)</label><input type="number" step="1" min="0" id="jrBought" required value="${j?.bought_g ?? 50}" /></div>
            <div class="field"><label>Consumido (g)</label><input type="number" step="0.5" min="0" id="jrConsumed" required value="${j?.consumed_g ?? 0}" /></div>
            <div class="field"><label>Preço / kg (R$)</label><input type="number" step="0.1" min="0" id="jrPrice" required value="${j?.price_per_kg ?? 99.9}" /></div>
            <div class="field"><label>Alerta (g)</label><input type="number" step="1" min="1" id="jrAlert" value="${j?.low_stock_alert_g ?? 10}" /></div>
            <div class="field"><label>Dose c/ Base (g)</label><input type="number" step="0.05" min="0.05" id="jrDose" required value="${j?.dose_g ?? 0.5}" /></div>
            <div class="field"><label>Dose Sem Base (g)</label><input type="number" step="0.05" min="0.05" id="jrDoseBF" value="${j?.dose_base_free_g ?? ""}" /></div>
            <div class="field"><label>Decocção</label><select id="jrDec"><option value="nao" ${(j?.decoction_mode || "nao") === "nao" ? "selected" : ""}>Não</option><option value="opcional" ${j?.decoction_mode === "opcional" ? "selected" : ""}>Opcional</option><option value="sim" ${j?.decoction_mode === "sim" ? "selected" : ""}>Sim</option></select></div>
            <div class="field"><label>Temp. (°C)</label><input type="number" min="60" max="100" id="jrTemp" value="${j?.temp_c ?? 95}" /></div>
            <div class="field"><label>Lote</label><input type="text" id="jrLot" value="${esc(j?.lot_code || "")}" /></div>
            <div class="field"><label>Validade</label><input type="date" id="jrExp" value="${esc(j?.expires_at || "")}" /></div>
          </div>
          <div class="m-row-between" style="margin-top:14px">
            ${j ? `<button type="button" class="small danger" onclick="MaestriAPI.closeModal(); MaestriChadex.deleteJar('${esc(j.id)}')">Excluir</button>` : `<span></span>`}
            <div class="m-row" style="gap:6px">
              <button type="button" onclick="MaestriAPI.closeModal()">Cancelar</button>
              <button type="submit" class="primary">Salvar</button>
            </div>
          </div>
        </form>
      `,
      onMount(body, close) {
        body.querySelector("#chadexJarForm").addEventListener("submit", async (ev) => {
          ev.preventDefault();
          const bfRaw = body.querySelector("#jrDoseBF").value.trim();
          const expRaw = body.querySelector("#jrExp").value.trim();
          const payload = {
            name: body.querySelector("#jrName").value.trim(),
            group_type: body.querySelector("#jrGroup").value,
            caffeine: body.querySelector("#jrCaf").value,
            bought_g: Number(body.querySelector("#jrBought").value),
            consumed_g: Number(body.querySelector("#jrConsumed").value),
            price_per_kg: Number(body.querySelector("#jrPrice").value),
            low_stock_alert_g: Number(body.querySelector("#jrAlert").value),
            dose_g: Number(body.querySelector("#jrDose").value),
            dose_base_free_g: bfRaw ? Number(bfRaw) : null,
            decoction_mode: body.querySelector("#jrDec").value,
            temp_c: Number(body.querySelector("#jrTemp").value),
            lot_code: body.querySelector("#jrLot").value.trim(),
            expires_at: expRaw || null,
          };
          try {
            if (j) await MaestriAPI.fetchJson(`/api/maestri/chadex/jars/${encodeURIComponent(j.id)}`, { method: "PUT", body: payload });
            else await MaestriAPI.fetchJson("/api/maestri/chadex/jars", { method: "POST", body: payload });
            close();
            MaestriAPI.showToast("Potinho salvo.", "ok");
            await load();
          } catch (err) { MaestriAPI.showToast(err.message, "err"); }
        });
      },
    });
  }

  async function deleteJar(jarId) {
    if (!confirm("Remover este potinho do estoque?")) return;
    try {
      await MaestriAPI.fetchJson(`/api/maestri/chadex/jars/${encodeURIComponent(jarId)}`, { method: "DELETE" });
      MaestriAPI.showToast("Potinho removido.", "ok");
      await load();
    } catch (err) { MaestriAPI.showToast(err.message, "err"); }
  }

  async function deleteCustomBlend(blendId) {
    if (!confirm("Remover este blend customizado?")) return;
    try {
      await MaestriAPI.fetchJson(`/api/maestri/chadex/custom/${encodeURIComponent(blendId)}`, { method: "DELETE" });
      MaestriAPI.showToast("Blend removido.", "ok");
      await load();
    } catch (err) { MaestriAPI.showToast(err.message, "err"); }
  }

  async function runReviewBlend(blendId) {
    const { esc } = MaestriAPI;
    MaestriAPI.showToast("Revisando especificações de preparo...", "info");
    try {
      const res = await MaestriAPI.fetchJson("/api/maestri/ai/chadex/review-blend", { method: "POST", body: { blend_id: blendId } });
      const d = res.data || {};
      _lastReviewData = d;
      MaestriAPI.openModal({
        title: `Revisão Técnica: ${d.blend_name || blendId}`,
        size: "md",
        html: `
          <div class="m-stack" style="gap:10px">
            <div class="m-alert m-alert-info" style="margin:0"><span>${esc(d.review_summary || "")}</span></div>
            <div class="m-xs" style="line-height:1.5;color:var(--text)">
              <strong>Harmonia:</strong> ${esc(d.harmony_verdict || "")}<br/>
              <strong>Dieta &amp; Horário:</strong> ${esc(d.diet_and_timing_note || "")}
            </div>
            <div class="m-card-tight">
              <strong class="m-xs">Passo a passo</strong>
              <ol class="m-xs" style="margin:5px 0 0 18px;color:var(--text)">${(d.prep_steps || []).map((s) => `<li>${esc(s.replace(/^\d+\.\s*/, ""))}</li>`).join("")}</ol>
            </div>
            <div class="m-card-tight">
              <strong class="m-xs">Dicas práticas</strong>
              <ul class="m-xs" style="margin:5px 0 0 16px;color:var(--accent)">${(d.practical_tips || []).map((t) => `<li>${esc(t)}</li>`).join("")}</ul>
            </div>
            <div class="m-row-between" style="flex-wrap:wrap;gap:6px">
              <button type="button" class="small" onclick="MaestriChadex.openBlendDetailModal('${esc(blendId)}')">Voltar à ficha</button>
              <div class="m-row" style="gap:6px">
                <button type="button" class="small" onclick="MaestriAPI.closeModal(); MaestriChadex.openTimerModal('${esc(blendId)}')">Preparar</button>
                <button type="button" class="small primary" onclick="MaestriChadex.applyReviewTipsToAlbum()">Salvar dicas no álbum</button>
              </div>
            </div>
          </div>
        `,
      });
    } catch (err) { MaestriAPI.showToast(err.message, "err"); }
  }

  async function applyReviewTipsToAlbum() {
    if (!_lastReviewData || !_lastReviewData.blend_id) return;
    const d = _lastReviewData;
    try {
      await MaestriAPI.fetchJson(`/api/maestri/chadex/blends/${encodeURIComponent(d.blend_id)}`, {
        method: "PUT",
        body: {
          prep_tips: d.suggested_prep_tips_short || (d.practical_tips || []).slice(0, 2).join(" "),
          prep_method: d.suggested_prep_method,
          temp_c: d.suggested_temp_c,
          decoction_sec: d.suggested_decoction_sec,
          steep_sec: d.suggested_steep_sec,
        },
      });
      MaestriAPI.closeModal();
      MaestriAPI.showToast("Dicas e preparo salvos no álbum.", "ok");
      await load();
    } catch (err) { MaestriAPI.showToast(err.message, "err"); }
  }

  function openChatToEditBlend(blendId) {
    MaestriAPI.closeModal();
    const prompt = `Revise o chá ${blendId} do meu álbum, me dê dicas técnicas de preparo e proponha ajustes (aguardando minha confirmação antes de editar).`;
    if (window.MaestriFab) window.MaestriFab.open({ mode: "chadex", prefill: prompt });
    else MaestriAPI.switchTab("copilot");
  }

  async function openEditBlendModal(blendId) {
    const { esc } = MaestriAPI;
    let b = null;
    try { b = await MaestriAPI.fetchJson(`/api/maestri/chadex/blends/${encodeURIComponent(blendId)}`); } catch (err) { MaestriAPI.showToast(err.message, "err"); return; }
    const isEditableFull = Boolean(b.is_boss || b.is_custom);
    MaestriAPI.openModal({
      title: `Editar: ${b.name}`,
      size: "sm",
      html: `
        <form id="editBlendForm">
          <div class="form-grid">
            ${isEditableFull ? `
              <div class="field full"><label>Nome *</label><input type="text" id="ebName" required value="${esc(b.name)}" /></div>
              <div class="field"><label>Método</label><select id="ebMethod">
                <option value="infusao" ${b.prep_method === "infusao" ? "selected" : ""}>Infusão</option>
                <option value="decoccao_leve" ${b.prep_method === "decoccao_leve" ? "selected" : ""}>Decocção Leve</option>
                <option value="infusao_dupla" ${b.prep_method === "infusao_dupla" ? "selected" : ""}>Infusão Dupla</option>
                <option value="cold_brew" ${b.prep_method === "cold_brew" ? "selected" : ""}>Cold Brew</option>
              </select></div>
              <div class="field"><label>Água (ml)</label><input type="number" min="100" max="1000" step="50" id="ebWater" value="${b.water_ml || 250}" /></div>
              <div class="field"><label>Temp. (°C)</label><input type="number" min="50" max="100" id="ebTemp" value="${b.temp_c || 95}" /></div>
              <div class="field"><label>Decocção (s)</label><input type="number" min="0" max="1200" step="30" id="ebDec" value="${b.decoction_sec || 0}" /></div>
              <div class="field"><label>Abafamento (s)</label><input type="number" min="30" max="36000" step="30" id="ebSteep" value="${b.steep_sec || 300}" /></div>
              <div class="field full"><label>Descrição</label><textarea class="m-textarea" id="ebDesc">${esc(b.description || "")}</textarea></div>
            ` : `<div class="field full m-xs">Card do catálogo oficial (${esc(b.id)}). Você pode gravar dicas de preparo personalizadas abaixo.</div>`}
            <div class="field full"><label>Dicas de Preparo</label><textarea class="m-textarea" id="ebTips">${esc(b.prep_tips || "")}</textarea></div>
          </div>
          <div class="m-row-between" style="margin-top:14px">
            <button type="button" class="small" onclick="MaestriAPI.closeModal(); MaestriChadex.openBlendDetailModal('${esc(blendId)}')">Voltar à ficha</button>
            <div class="m-row" style="gap:6px">
              <button type="button" onclick="MaestriAPI.closeModal()">Cancelar</button>
              <button type="submit" class="primary">Salvar</button>
            </div>
          </div>
        </form>
      `,
      onMount(body, close) {
        body.querySelector("#editBlendForm").addEventListener("submit", async (ev) => {
          ev.preventDefault();
          const payload = { prep_tips: body.querySelector("#ebTips").value.trim() };
          if (isEditableFull) {
            payload.name = body.querySelector("#ebName").value.trim();
            payload.prep_method = body.querySelector("#ebMethod").value;
            payload.water_ml = Number(body.querySelector("#ebWater").value);
            payload.temp_c = Number(body.querySelector("#ebTemp").value);
            payload.decoction_sec = Number(body.querySelector("#ebDec").value);
            payload.steep_sec = Number(body.querySelector("#ebSteep").value);
            payload.description = body.querySelector("#ebDesc").value.trim();
          }
          try {
            await MaestriAPI.fetchJson(`/api/maestri/chadex/blends/${encodeURIComponent(blendId)}`, { method: "PUT", body: payload });
            close();
            MaestriAPI.showToast("Alterações salvas.", "ok");
            await load();
          } catch (err) { MaestriAPI.showToast(err.message, "err"); }
        });
      },
    });
  }

  window.addEventListener("maestri:ai-status", () => {
    if (MaestriAPI.state.activeTab === "chadex") render();
  });
  document.addEventListener("click", (e) => {
    if (e.target.closest("[data-maestri-tab], .maestri-tab-btn[data-tab], .maestri-bnav-btn[data-tab]")) {
      setTimeout(syncGlobalBrewPill, 45);
    }
  });
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => { loadBrewDraftIfAny(); });
  } else {
    setTimeout(() => { loadBrewDraftIfAny(); }, 90);
  }

  window.MaestriChadex = {
    load,
    switchSubtab,
    resetFilters,
    openCatalogWithFilter,
    openNightHungerShortcut,
    openBlendDetailModal,
    selectCatalogSegment,
    toggleAdvancedFilters,
    clearSingleFilter,
    onSearchInput,
    setFilter,
    goPage,
    setWeather,
    runProactiveSommelierAi,
    toggleFlavorFamily,
    toggleMoodFilter,
    setViewMode,
    toggleCompare,
    clearCompare,
    openCompareModal,
    openRestockModal,
    setTimerOption,
    toggleBrewIngredient,
    adjustBrewTimer,
    reopenActiveBrewModal,
    discardBrewSession,
    startColdBrewFromTimer,
    finishColdBrew,
    setRouletteGoal,
    spinRoulette,
    runSmartChallenge,
    setAlchemyField,
    useAlchemyPreset,
    runCreateAlchemy,
    saveAlchemyRecipe,
    toggleLabJar,
    setLabGrams,
    setLabField,
    clearLab,
    saveLabBlend,
    runRefineBlend,
    runReviewBlend,
    applyReviewTipsToAlbum,
    openChatToEditBlend,
    openEditBlendModal,
    runGenerateQuests,
    runPalateProfile,
    runRestockSuggest,
    openTimerModal,
    toggleTimerRun,
    advanceTimerStep,
    finishTimerAndRate,
    finishTimerQuickDrink,
    drinkBlend,
    toggleFavorite,
    openRateModal,
    openJarModal,
    deleteJar,
    deleteCustomBlend,
  };
})();
