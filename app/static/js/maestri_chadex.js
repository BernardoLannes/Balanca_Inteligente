/* ==========================================================================
   Módulo 4: CháDex 3.0 — Sommelier Agora, Roda de Sabores SVG, Modo Coleção,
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
    subtab: "album", // album | lab | jars | ranking | boss
    overview: null,
    jars: [],
    blendsPage: { total: 0, items: [] },
    bossItems: [],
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
      limit: 60,
      offset: 0,
    },
    viewMode: "standard", // standard | collector
    compareIds: [],
    weather: "ameno", // calor | ameno | frio | chuva
    sommelierNow: null,
    sommelierAiResult: null,
    showWheel: true,
    rouletteGoal: "",
    rouletteBlend: null,
    smartChallengeResult: null,
    // Alquimista IA (Lab)
    alchemyPrompt: "",
    alchemyMode: "livre", // livre | sem_base_obrigatorio | com_base
    alchemyZeroCaf: true,
    alchemyResult: null,
    // Laboratório Manual
    labItems: [], // [{ingredient_id, grams}]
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
    // Timer Interativo 3.0
    timer: {
      intervalId: null,
      blend: null,
      steps: [],
      stepIdx: 0,
      remainingSec: 0,
      running: false,
      finished: false,
      volumeMl: 250,
      prepStyle: "infusao",
      infusionNumber: 1,
      coldBrewHours: 8,
    },
  };

  function container() {
    return document.getElementById("view-chadex");
  }

  async function load() {
    const el = container();
    if (!el) return;
    if (!st.overview) {
      el.innerHTML = `<div class="m-card m-loading">Carregando CháDex 3.0, Sommelier contextual, estoque do bar e conquistas...</div>`;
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
      if (st.overview.caffeine_cutoff_active) {
        st.alchemyZeroCaf = true;
      }
      await fetchBlends();
      if (st.subtab === "boss") await fetchBossBlends();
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

  async function fetchBossBlends() {
    try {
      const [bossRes, customRes] = await Promise.allSettled([
        MaestriAPI.fetchJson("/api/maestri/chadex/boss"),
        MaestriAPI.fetchJson("/api/maestri/chadex/blends?status=custom&limit=100&offset=0"),
      ]);
      const map = new Map();
      const addList = (res) => {
        if (res.status !== "fulfilled") return;
        const arr = Array.isArray(res.value) ? res.value : (res.value?.items || []);
        arr.forEach((b) => map.set(b.id, b));
      };
      addList(bossRes);
      addList(customRes);
      st.bossItems = Array.from(map.values());
    } catch (_) {
      st.bossItems = [];
    }
  }

  async function switchSubtab(tab) {
    st.subtab = tab;
    if (tab === "boss") await fetchBossBlends();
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
      st.subtab = "album";
      st.filters.architecture = "tisana_sem_base";
      st.filters.caffeine = "Zero";
      st.filters.only_in_stock = true;
      st.filters.offset = 0;
      await fetchBlends();
      render();
      MaestriAPI.showToast("CháDex filtrado para Tisanas Sem Base Zero Cafeína (Anti-Fome).", "ok");
    }
  }

  function render() {
    const el = container();
    if (!el || !st.overview) return;
    const { esc, fmt } = MaestriAPI;

    const prof = st.overview.profile || {};
    const guard = st.overview.diet_guard || {};
    const xpTotal = Number(prof.xp_total || 0);
    const curLvlXp = Number(prof.current_level_xp || 0);
    const nextXp = Number(prof.next_level_xp || Math.max(100, xpTotal + 100));
    const xpPct = Number(prof.level_progress_pct ?? Math.min(100, Math.round(((xpTotal - curLvlXp) / Math.max(1, nextXp - curLvlXp)) * 100)));
    const cutoffActive = Boolean(st.overview.caffeine_cutoff_active);
    const curHour = st.overview.current_hour;
    const lowStockCount = (st.overview.analytics?.low_stock_jars || []).length;
    const streak = st.overview.streak || {};
    const totalBadges = (st.overview.badges || []).length || 24;

    const tabs = [
      { id: "album", label: `🍵 Álbum (${fmt.int(prof.total_catalog || 1119)})` },
      { id: "lab", label: "🧪 Laboratório & Alquimista IA" },
      { id: "jars", label: `🫙 Estoque (${st.jars.length})${lowStockCount ? ` ⚠️${lowStockCount}` : ""}` },
      { id: "ranking", label: `🏆 Missões, Streak & ${totalBadges} Badges` },
      { id: "boss", label: `👑 Boss (${prof.total_boss || 10}) & Alquimias` },
    ];

    let body = "";
    if (st.subtab === "album") body = renderAlbumTab();
    else if (st.subtab === "lab") body = renderLabTab();
    else if (st.subtab === "jars") body = renderJarsTab();
    else if (st.subtab === "ranking") body = renderRankingTab();
    else body = renderBossTab();

    el.innerHTML = `
      <div class="m-stack">
        <!-- Cabeçalho Gamificado CháDex 3.0 -->
        <div class="m-chadex-hero">
          <div class="m-row-between" style="margin-bottom:10px;gap:10px">
            <div>
              <div class="m-row" style="gap:7px;flex-wrap:wrap">
                <span class="m-badge purple">Nível ${prof.level ?? 1}</span>
                <strong style="font-size:1.08rem">${esc(prof.title || "Aprendiz de Infusão")}</strong>
                <span class="m-streak-badge" title="Streak flexível (permite 1 dia de folga a cada 7 dias). Maior recorde: ${streak.longest_streak_days || 0}d">
                  🔥 ${streak.current_streak_days || 0} dia(s)${streak.brewed_today ? " ✓" : ""}
                </span>
                ${prof.saved_brl > 0 ? `<span class="m-badge ok">💰 Economizado: ${fmt.currency(prof.saved_brl)}</span>` : ""}
              </div>
              <div class="m-xs" style="margin-top:4px">
                XP: <strong class="m-num">${fmt.int(xpTotal)}</strong> / ${fmt.int(nextXp)} •
                Desbloqueados: <strong class="m-num">${prof.unlocked_count ?? 0}/${fmt.int(prof.total_catalog ?? 1119)}</strong> •
                Sem Base: <strong class="m-num">${prof.base_free_unlocked ?? 0}/${prof.total_base_free_catalog ?? 79}</strong> •
                Boss: <strong class="m-num">${prof.boss_unlocked ?? 0}/${prof.total_boss ?? 10}</strong> •
                Xícaras: <strong class="m-num">${prof.cups_total ?? 0}</strong>
              </div>
            </div>
            <div class="m-row" style="gap:6px;flex-wrap:wrap">
              ${cutoffActive
                ? `<span class="m-badge warn">🌙 Corte Cafeína (${curHour ?? 16}h+ • Prefira Zero / Sem Base)</span>`
                : `<span class="m-badge ok">☀️ Cafeína Liberada (corte após ${st.overview.caffeine_cutoff_hour ?? 16}h)</span>`
              }
              ${guard.tannin_guard_active
                ? `<span class="m-badge err" title="${esc(guard.tannin_warning_message || "")}">🛡️ Guardião de Ferro (${guard.minutes_since_main_meal}m pós-refeição)</span>`
                : ""
              }
            </div>
          </div>
          <div class="m-progress tall">
            <div class="m-progress-bar xp" style="width:${xpPct}%"></div>
          </div>
          ${guard.tannin_guard_active ? `
            <div class="m-alert m-alert-warn" style="margin-top:10px;margin-bottom:0;font-size:0.8rem">
              <span>🛡️ ${esc(guard.tannin_warning_message)}</span>
              <button type="button" class="small" onclick="MaestriChadex.setFilter('architecture','tisana_sem_base')">Ver Tisanas Sem Base</button>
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

  /* ---------- SUB-ABA 1: ÁLBUM (SOMMELIER AGORA, RODA SVG, COLEÇÃO & COMPARADOR) ---------- */

  function renderSommelierNowCard() {
    const { esc, fmt, aiBtnAttrs } = MaestriAPI;
    const som = st.sommelierNow;
    const cbs = st.overview?.cold_brews || [];
    const weathers = [
      ["calor", "☀️ Calor"],
      ["ameno", "🌤️ Ameno"],
      ["frio", "❄️ Frio"],
      ["chuva", "🌧️ Chuva"],
    ];

    const cbBanner = cbs.length ? cbs.map((cb) => {
      const hrs = Math.floor((cb.remaining_sec || 0) / 3600);
      const mins = Math.floor(((cb.remaining_sec || 0) % 3600) / 60);
      const readyTxt = cb.is_ready ? "✅ PRONTO PARA COAR!" : `⏳ Faltam ${hrs}h ${mins}m`;
      return `
        <div class="m-coldbrew-banner">
          <div class="m-xs">
            <strong>❄️ Cold Brew na Geladeira:</strong> ${esc(cb.blend_name)} (${cb.volume_ml}ml) •
            <span style="color:${cb.is_ready ? "var(--green)" : "#7dd3fc"};font-weight:700">${readyTxt}</span>
          </div>
          <div class="m-row" style="gap:5px">
            <button type="button" class="small btn-ok" onclick="MaestriChadex.finishColdBrew(${cb.id}, '${esc(cb.blend_id)}', true)">✓ Concluir &amp; Avaliar</button>
            <button type="button" class="small" onclick="MaestriChadex.finishColdBrew(${cb.id}, '${esc(cb.blend_id)}', false)">Dispensar</button>
          </div>
        </div>
      `;
    }).join("") : "";

    if (!som) return cbBanner;

    const aiData = st.sommelierAiResult?.data || null;

    return `
      <div class="m-sommelier-hero">
        <div class="m-row-between" style="gap:8px;flex-wrap:wrap">
          <div>
            <div class="m-row" style="gap:6px;flex-wrap:wrap">
              <strong style="font-size:0.96rem">🎩 Sommelier Agora</strong>
              <span class="m-badge ok">⚡ Instantâneo (0 tokens)</span>
              ${som.room_temp_c !== null && som.room_temp_c !== undefined ? `<span class="m-badge info">🌡️ ${fmt.num(som.room_temp_c, 1)}°C</span>` : ""}
            </div>
            <div class="m-xs" style="margin-top:3px;color:#cbd5e1">${esc(som.headline || "")}</div>
          </div>
          <div class="m-row" style="gap:5px;flex-wrap:wrap">
            ${weathers.map(([wKey, wLbl]) => `
              <button type="button" class="small ${st.weather === wKey ? "primary" : ""}"
                onclick="MaestriChadex.setWeather('${wKey}')">${wLbl}</button>
            `).join("")}
            <button type="button" class="small btn-ai" ${aiBtnAttrs("Aprofundar Sommelier Agora")} onclick="MaestriChadex.runProactiveSommelierAi()">
              ${st.busyAction === "sommelier_ai" ? "⏳ Consultando..." : "✨ Aprofundar c/ Quíron AI"}
            </button>
          </div>
        </div>

        <div class="m-row" style="gap:5px;margin-top:7px;flex-wrap:wrap">
          ${(som.signals || []).map((sig) => `<span class="m-badge">${esc(sig)}</span>`).join("")}
        </div>

        <div class="m-sommelier-picks">
          ${(som.picks || []).map((pk) => {
            const b = pk.blend || {};
            return `
              <div class="m-sommelier-pick">
                <div>
                  <div class="m-row-between" style="gap:4px">
                    <span class="m-xs" style="color:#c4b5fd;font-weight:700">${esc(pk.slot_label)}</span>
                    <span class="m-xs m-num">${fmt.currency(b.cost_per_cup)}</span>
                  </div>
                  <div style="font-weight:700;font-size:0.86rem;margin-top:3px">${esc(b.name)}</div>
                  <div class="m-xs" style="color:var(--muted);margin-top:2px">${esc(formatIngredients(b, false))}</div>
                </div>
                <div class="m-row" style="gap:5px">
                  <button type="button" class="small primary" style="flex:1;justify-content:center"
                    onclick="MaestriChadex.openTimerModal('${esc(b.id)}', { prepStyle: '${esc(pk.suggested_style || b.prep_method || "infusao")}' })">
                    ⏱️ Preparar
                  </button>
                  <button type="button" class="small" onclick="MaestriChadex.openRateModal('${esc(b.id)}')">★</button>
                </div>
              </div>
            `;
          }).join("")}
        </div>

        ${aiData ? `
          <div class="m-card-tight" style="margin-top:10px;border-color:rgba(168,85,247,0.5);background:rgba(15,23,42,0.8)">
            <div class="m-row-between" style="margin-bottom:4px">
              <strong class="m-xs" style="color:#e9d5ff">✨ Recomendação Aprofundada: ${esc(aiData.top_pick_name || aiData.top_pick_blend_id)}</strong>
              <span class="m-badge purple">${st.sommelierAiResult.offline ? "Local" : esc(st.sommelierAiResult.model_used || "Quíron AI")}</span>
            </div>
            <div class="m-xs" style="color:#cbd5e1;line-height:1.45">
              ${esc(aiData.why_now || "")}<br/>
              <strong>Ritual (${aiData.recommended_volume_ml || 250}ml • ${esc(aiData.recommended_style || "infusao")}):</strong> ${esc(aiData.ritual_tip || "")}<br/>
              <strong>♻️ 2ª Infusão:</strong> ${esc(aiData.second_infusion_tip || "")}
            </div>
            ${aiData.top_pick_blend_id ? `
              <div class="m-row" style="justify-content:flex-end;margin-top:6px">
                <button type="button" class="small primary" onclick="MaestriChadex.openTimerModal('${esc(aiData.top_pick_blend_id)}', { volumeMl: ${Number(aiData.recommended_volume_ml || 250)}, prepStyle: '${esc(aiData.recommended_style || "infusao")}' })">
                  ⏱️ Preparar Esta Escolha (${aiData.recommended_volume_ml || 250}ml)
                </button>
              </div>
            ` : ""}
          </div>
        ` : ""}

        ${cbBanner}
      </div>
    `;
  }

  function renderFlavorWheelCard() {
    const { esc } = MaestriAPI;
    const wheel = st.overview?.flavor_wheel || [];
    const moods = st.overview?.mood_filters || [];
    const activeFam = st.filters.flavor_family || "";
    const activeMood = st.filters.mood || "";

    // Gera 8 fatias SVG clicáveis em torno de (100,100), raio interno 34, raio externo 88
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
      const opacity = activeFam && !isAct ? 0.35 : 0.88;
      return `
        <g class="m-wheel-slice ${isAct ? "active" : ""}" onclick="MaestriChadex.toggleFlavorFamily('${esc(fam.id)}')">
          <path d="${d}" fill="${esc(fam.color)}" fill-opacity="${opacity}" stroke="#0f172a" stroke-width="2">
            <title>${esc(fam.label)}: ${fam.unlocked_blends}/${fam.total_blends} desbloqueados (${esc(fam.mastery_label)})</title>
          </path>
          <text x="${tx.toFixed(1)}" y="${ty.toFixed(1)}" text-anchor="middle" dominant-baseline="central" font-size="15">${fam.icon}</text>
        </g>
      `;
    }).join("");

    return `
      <div class="m-card">
        <div class="m-row-between" style="margin-bottom:${st.showWheel ? "10px" : "0"};gap:8px;flex-wrap:wrap">
          <div class="m-row" style="gap:6px;flex-wrap:wrap">
            <strong style="font-size:0.9rem">🎨 Roda de Sabores &amp; Momentos</strong>
            ${activeFam ? `<span class="m-badge purple">Família: ${esc(wheel.find((w) => w.id === activeFam)?.label || activeFam)} <button type="button" style="border:none;background:none;color:inherit;padding:0 3px;cursor:pointer" onclick="MaestriChadex.toggleFlavorFamily('')">✕</button></span>` : ""}
            ${activeMood ? `<span class="m-badge info">Momento: ${esc(moods.find((m) => m.id === activeMood)?.label || activeMood)} <button type="button" style="border:none;background:none;color:inherit;padding:0 3px;cursor:pointer" onclick="MaestriChadex.toggleMoodFilter('')">✕</button></span>` : ""}
          </div>
          <button type="button" class="small" onclick="MaestriChadex.toggleWheelPanel()">
            ${st.showWheel ? "▲ Recolher Roda" : "▼ Mostrar Roda"}
          </button>
        </div>

        <!-- Mood / Momento chips sempre acessíveis -->
        <div class="m-row" style="gap:5px;flex-wrap:wrap;margin-bottom:${st.showWheel ? "12px" : "0"}">
          ${moods.map((m) => `
            <button type="button" class="small ${activeMood === m.id ? "primary" : ""}" title="${esc(m.desc)}"
              onclick="MaestriChadex.toggleMoodFilter('${esc(m.id)}')">
              ${m.icon} ${esc(m.label)}
            </button>
          `).join("")}
        </div>

        ${st.showWheel ? `
          <div class="m-wheel-layout">
            <svg viewBox="0 0 200 200" class="m-wheel-svg" aria-label="Roda de Sabores Aromáticos">
              ${slicesSvg}
              <circle cx="100" cy="100" r="30" fill="#0f172a" stroke="rgba(148,163,184,0.35)" stroke-width="1.5" style="cursor:pointer" onclick="MaestriChadex.toggleFlavorFamily('')" />
              <text x="100" y="96" text-anchor="middle" fill="#f8fafc" font-size="9.5" font-weight="700">${activeFam ? "LIMPAR" : "8 FAMÍLIAS"}</text>
              <text x="100" y="109" text-anchor="middle" fill="#94a3b8" font-size="8.5">${activeFam ? "clique p/ todos" : "clique p/ filtrar"}</text>
            </svg>
            <div class="m-wheel-legend">
              ${wheel.map((fam) => `
                <button type="button" class="m-wheel-chip ${activeFam === fam.id ? "active" : ""}"
                  onclick="MaestriChadex.toggleFlavorFamily('${esc(fam.id)}')">
                  <span class="m-row" style="gap:5px">
                    <span class="m-wheel-dot" style="background:${esc(fam.color)}"></span>
                    <span>${fam.icon} ${esc(fam.label)}</span>
                  </span>
                  <span class="m-xs m-num">${fam.unlocked_blends}</span>
                </button>
              `).join("")}
            </div>
          </div>
        ` : ""}
      </div>
    `;
  }

  function renderAlbumTab() {
    const { esc, fmt, aiBtnAttrs } = MaestriAPI;
    const bases = st.jars.filter((j) => j.can_act_as_base || String(j.group_type || "").toLowerCase().includes("base"));
    const items = st.blendsPage.items || [];
    const total = st.blendsPage.total || 0;
    const pageNum = Math.floor(st.filters.offset / st.filters.limit) + 1;
    const totalPages = Math.max(1, Math.ceil(total / st.filters.limit));

    return `
      ${renderSommelierNowCard()}

      ${renderFlavorWheelCard()}

      <!-- Roleta & Desafio Inteligente IA -->
      <div class="m-card">
        <div class="m-row-between" style="gap:8px;flex-wrap:wrap">
          <div class="m-row" style="gap:6px;flex-wrap:wrap">
            <select id="chadexGoalSel" class="inline-select" onchange="MaestriChadex.setRouletteGoal(this.value)">
              <option value="" ${st.rouletteGoal === "" ? "selected" : ""}>Qualquer objetivo</option>
              <option value="sem_base" ${st.rouletteGoal === "sem_base" ? "selected" : ""}>🧪 Tisana Sem Base / Decocção</option>
              <option value="fome_noturna" ${st.rouletteGoal === "fome_noturna" ? "selected" : ""}>🌙 Fome Noturna / Sobremesa</option>
              <option value="relaxar" ${st.rouletteGoal === "relaxar" ? "selected" : ""}>🧘 Relaxar / Sono</option>
              <option value="foco" ${st.rouletteGoal === "foco" ? "selected" : ""}>⚡ Foco / Pré-Treino</option>
              <option value="gelado" ${st.rouletteGoal === "gelado" ? "selected" : ""}>🧊 Refrescante / Gelado</option>
              <option value="digestivo" ${st.rouletteGoal === "digestivo" ? "selected" : ""}>🌿 Digestivo Pós-Refeição</option>
            </select>
            <button type="button" class="primary small" onclick="MaestriChadex.spinRoulette()">🎲 Roleta Desafio</button>
            <button type="button" class="btn-ai small" ${aiBtnAttrs("Desafio Inteligente IA")} onclick="MaestriChadex.runSmartChallenge()">
              ${st.busyAction === "challenge" ? "⏳ Sorteando..." : "✨ Desafio Inteligente IA"}
            </button>
          </div>
          <div class="m-row" style="gap:6px">
            <button type="button" class="small ${st.viewMode === "standard" ? "primary" : ""}" onclick="MaestriChadex.setViewMode('standard')">📋 Padrão</button>
            <button type="button" class="small ${st.viewMode === "collector" ? "primary" : ""}" onclick="MaestriChadex.setViewMode('collector')">🃏 Coleção</button>
            <span class="m-xs">Exibindo <strong>${items.length}</strong> de <strong>${fmt.int(total)}</strong></span>
          </div>
        </div>

        ${st.rouletteBlend ? `
          <div class="m-alert m-alert-info" style="margin-top:10px">
            <div>
              <strong>🎲 Desafio Sorteado: ${esc(st.rouletteBlend.name)}</strong>
              <span class="m-rarity ${MaestriAPI.rarityClass(st.rouletteBlend.rarity)}" style="margin-left:6px">${esc(st.rouletteBlend.rarity)}</span>
              ${!st.rouletteBlend.has_base ? `<span class="m-badge purple" style="margin-left:4px">🧪 Sem Base</span>` : ""}
              <div class="m-xs" style="margin-top:3px">
                ${esc(formatIngredients(st.rouletteBlend, true))} • ${esc(st.rouletteBlend.prep_method_label || "Infusão")} • Custo: ${fmt.currency(st.rouletteBlend.cost_per_cup)} • Caf: ${esc(st.rouletteBlend.caffeine)}
              </div>
            </div>
            <div class="m-row" style="gap:5px">
              <button type="button" class="small primary" onclick="MaestriChadex.openTimerModal('${esc(st.rouletteBlend.id)}')">⏱️ Preparar</button>
              <button type="button" class="small btn-ok" onclick="MaestriChadex.drinkBlend('${esc(st.rouletteBlend.id)}')">☕ +1</button>
              <button type="button" class="small" onclick="MaestriChadex.openRateModal('${esc(st.rouletteBlend.id)}')">★ Avaliar</button>
            </div>
          </div>
        ` : ""}

        ${st.smartChallengeResult ? renderSmartChallengeBanner(st.smartChallengeResult) : ""}
      </div>

      ${st.compareIds.length ? `
        <div class="m-compare-bar">
          <div class="m-xs">
            <strong>⚖️ Comparador Lado a Lado (${st.compareIds.length}/3):</strong> ${st.compareIds.map((id) => `<span class="m-badge info">${esc(id)}</span>`).join(" ")}
          </div>
          <div class="m-row" style="gap:6px">
            <button type="button" class="small primary" ${st.compareIds.length < 2 ? "disabled" : ""} onclick="MaestriChadex.openCompareModal()">⚖️ Comparar Agora</button>
            <button type="button" class="small" onclick="MaestriChadex.clearCompare()">Limpar</button>
          </div>
        </div>
      ` : ""}

      <!-- Filtros Rápidos de Arquitetura + Busca -->
      <div class="m-card">
        <div class="m-row" style="gap:6px;margin-bottom:10px;flex-wrap:wrap">
          ${[
            ["", "Todos (1.129+)"],
            ["estruturado_com_base", "🌿 Com Base (1.040)"],
            ["tisana_sem_base", "🧪 Sem Base (79+)"],
            ["boss_blend", "👑 Boss Blends (10)"],
            ["alquimia_ia", "🏹 Alquimia IA"],
            ["custom_usuario", "🛠️ Custom Lab"],
          ].map(([val, lbl]) => `
            <button type="button" class="small ${st.filters.architecture === val ? "primary" : ""}"
              onclick="MaestriChadex.setFilter('architecture', '${val}')">${lbl}</button>
          `).join("")}
        </div>

        <div class="m-filter-bar" style="margin-bottom:0">
          <input type="search" placeholder="Buscar blend ou ingrediente..." value="${esc(st.filters.q)}"
            oninput="MaestriChadex.onSearchInput(this.value)" />
          <select onchange="MaestriChadex.setFilter('base_id', this.value)">
            <option value="">Todos os Reinos</option>
            <option value="SEM_BASE" ${st.filters.base_id === "SEM_BASE" ? "selected" : ""}>🧪 Tisanas Sem Base</option>
            ${bases.map((b) => `<option value="${esc(b.id)}" ${st.filters.base_id === b.id ? "selected" : ""}>${esc(b.name)}</option>`).join("")}
          </select>
          <select onchange="MaestriChadex.setFilter('prep_method', this.value)">
            <option value="">Qualquer Preparo</option>
            <option value="infusao" ${st.filters.prep_method === "infusao" ? "selected" : ""}>💧 Infusão</option>
            <option value="decoccao" ${st.filters.prep_method === "decoccao" ? "selected" : ""}>🔥 Decocção / Dupla</option>
            <option value="cold_brew" ${st.filters.prep_method === "cold_brew" ? "selected" : ""}>🧊 Cold Brew</option>
          </select>
          <select onchange="MaestriChadex.setFilter('caffeine', this.value)">
            <option value="">Toda Cafeína</option>
            ${["Zero", "Baixa", "Média", "Alta"].map((c) => `<option value="${c}" ${st.filters.caffeine === c ? "selected" : ""}>Caf: ${c}</option>`).join("")}
          </select>
          <select onchange="MaestriChadex.setFilter('status', this.value)">
            <option value="">Todos Status</option>
            <option value="unlocked" ${st.filters.status === "unlocked" ? "selected" : ""}>Desbloqueados</option>
            <option value="locked" ${st.filters.status === "locked" ? "selected" : ""}>Bloqueados</option>
            <option value="favorite" ${st.filters.status === "favorite" ? "selected" : ""}>⭐ Favoritos</option>
            <option value="s+" ${st.filters.status === "s+" ? "selected" : ""}>💎 Rank S+</option>
          </select>
          <select onchange="MaestriChadex.setFilter('sort', this.value)">
            <option value="id" ${st.filters.sort === "id" ? "selected" : ""}>Ordem Catálogo</option>
            <option value="high_stock" ${st.filters.sort === "high_stock" ? "selected" : ""}>📦 Priorizar Estoque Alto</option>
            <option value="affinity" ${st.filters.sort === "affinity" ? "selected" : ""}>★ Afinidade Sommelier</option>
            <option value="rating_desc" ${st.filters.sort === "rating_desc" ? "selected" : ""}>🏆 Maior Nota</option>
            <option value="cost_asc" ${st.filters.sort === "cost_asc" ? "selected" : ""}>💰 Menor Custo</option>
            <option value="xp_desc" ${st.filters.sort === "xp_desc" ? "selected" : ""}>⚡ Maior XP</option>
          </select>
          <label class="toggle-label">
            <input type="checkbox" ${st.filters.only_in_stock ? "checked" : ""} onchange="MaestriChadex.setFilter('only_in_stock', this.checked)" />
            Em estoque
          </label>
          <label class="toggle-label" title="Prioriza potinhos com >= 65% de estoque disponível">
            <input type="checkbox" ${st.filters.high_stock_only ? "checked" : ""} onchange="MaestriChadex.setFilter('high_stock_only', this.checked)" />
            📦 Estoque Alto
          </label>
        </div>
      </div>

      <!-- Grid de Blends -->
      <div class="m-grid-auto">
        ${items.length ? items.map((b) => renderBlendCard(b, b.is_custom)).join("") : `<div class="m-card empty-state" style="grid-column:1/-1">Nenhum blend encontrado com estes filtros.</div>`}
      </div>

      <!-- Paginação -->
      <div class="m-pagination">
        <button type="button" class="small" ${pageNum <= 1 ? "disabled" : ""} onclick="MaestriChadex.goPage(${pageNum - 1})">← Anterior</button>
        <span class="m-xs m-num">Página <strong>${pageNum}</strong> de ${totalPages} (${fmt.int(total)} blends)</span>
        <button type="button" class="small" ${pageNum >= totalPages ? "disabled" : ""} onclick="MaestriChadex.goPage(${pageNum + 1})">Próxima →</button>
      </div>
    `;
  }

  function renderSmartChallengeBanner(res) {
    const { esc, fmt } = MaestriAPI;
    const d = res?.data || {};
    const alc = d.custom_alchemy;
    const blend = d.blend;
    return `
      <div class="m-card-tight" style="margin-top:10px;border-color:rgba(168,85,247,0.45);background:rgba(168,85,247,0.08)">
        <div class="m-row-between" style="margin-bottom:6px">
          <strong>✨ ${esc(d.headline || "Desafio Inteligente Quíron AI")}</strong>
          <span class="m-badge purple">${res.offline ? "Modo Local" : (res.model_used || "Quíron AI")}</span>
        </div>
        <div class="m-xs" style="margin-bottom:8px;color:#cbd5e1">${esc(d.rationale || "")}</div>
        ${alc ? renderAlchemyRecipePreviewCard(alc, "smart_challenge") : (blend ? `
          <div class="m-row-between">
            <span class="m-xs"><strong>${esc(blend.name)}</strong> • ${esc(formatIngredients(blend, true))} • ${fmt.currency(blend.cost_per_cup)}</span>
            <div class="m-row" style="gap:5px">
              <button type="button" class="small primary" onclick="MaestriChadex.openTimerModal('${esc(blend.id)}')">⏱️ Preparar Agora</button>
              <button type="button" class="small" onclick="MaestriChadex.openRateModal('${esc(blend.id)}')">★ Avaliar</button>
            </div>
          </div>
        ` : "")}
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
    if (Array.isArray(b.ingredient_names) && b.ingredient_names.length) return b.ingredient_names.join(" + ");
    if (Array.isArray(b.ingredient_ids) && b.ingredient_ids.length) {
      return b.ingredient_ids.map((id) => {
        const j = st.jars.find((jar) => jar.id === id);
        return j ? (j.short_name || j.name) : id;
      }).join(" + ");
    }
    return b.description || "--";
  }

  function prepBadgeHtml(b) {
    const pm = b.prep_method || "infusao";
    if (pm === "decoccao_leve") {
      const m = Math.max(1, Math.round((b.decoction_sec || 240) / 60));
      return `<span class="m-badge warn" title="Ferver itens duros por ${m} min">🔥 Decocção ${m}m</span>`;
    }
    if (pm === "infusao_dupla") {
      const m = Math.max(1, Math.round((b.decoction_sec || 240) / 60));
      return `<span class="m-badge purple" title="Ferver ${m}m, desligar e abafar itens delicados">🔥💧 Dupla ${m}m</span>`;
    }
    if (pm === "cold_brew") {
      return `<span class="m-badge info">🧊 Cold Brew</span>`;
    }
    return `<span class="m-badge">💧 ${b.temp_c || 95}°C • ${b.steep_min || 5}m</span>`;
  }

  function renderBlendCard(b, allowDeleteCustom = false) {
    const { esc, fmt, rarityClass, rankBadgeHtml, starsHtml } = MaestriAPI;
    const unlocked = Boolean(b.unlocked || b.unlocked_at || (b.rating !== null && b.rating !== undefined));
    const inStock = b.in_stock !== false;
    const isBoss = Boolean(b.is_boss);
    const hasBase = b.has_base !== false;
    const caffCls = b.caffeine === "Zero" ? "ok" : b.caffeine === "Alta" ? "err" : "warn";
    const needsRefine = unlocked && b.rating !== null && b.rating < 8.5;
    const isCompared = st.compareIds.includes(b.id);
    const isCollector = st.viewMode === "collector";

    // Modo Colecionador: cards bloqueados mostram silhueta misteriosa!
    if (isCollector && !unlocked) {
      return `
        <div class="m-blend-card collector-mode collector-locked ${!hasBase ? "base-free" : ""} ${!inStock ? "out-of-stock" : ""}">
          <div class="m-row-between">
            <span class="m-rarity ${rarityClass(b.rarity)}">${esc(b.rarity || "Comum")}</span>
            <span class="m-badge">+${b.xp_rarity} XP</span>
          </div>
          <div class="m-collector-silhouette">
            <div class="m-collector-icon">${isBoss ? "👑" : (!hasBase ? "🧪" : "🍵")}</div>
            <div style="font-weight:700;font-size:0.86rem;margin-top:4px;color:#cbd5e1">${esc(b.id)} • ${esc(b.name)}</div>
            <div class="m-xs" style="margin-top:3px">${(b.ingredient_ids || []).length} ingrediente(s) • ${!hasBase ? "Tisana Sem Base" : esc(b.base_name || "Com Base")}</div>
          </div>
          <div class="m-row" style="gap:5px">
            <button type="button" class="small primary" style="flex:1;justify-content:center" ${!inStock ? "disabled" : ""}
              onclick="MaestriChadex.openTimerModal('${esc(b.id)}')">🔓 Preparar &amp; Desbloquear</button>
            <button type="button" class="small ${isCompared ? "primary" : ""}" title="Comparar lado a lado"
              onclick="MaestriChadex.toggleCompare('${esc(b.id)}')">⚖️</button>
          </div>
        </div>
      `;
    }

    const rankCls = isCollector
      ? (b.rank === "S+" ? "collector-mode rank-splus" : b.rank === "S" ? "collector-mode rank-s" : b.rank === "A" ? "collector-mode rank-a" : "collector-mode")
      : "";

    return `
      <div class="m-blend-card ${unlocked ? "unlocked" : ""} ${isBoss ? "boss" : ""} ${!hasBase ? "base-free" : ""} ${!inStock ? "out-of-stock" : ""} ${rankCls}">
        <div>
          <div class="m-row-between" style="margin-bottom:5px;gap:4px">
            <div class="m-row" style="gap:4px;flex-wrap:wrap">
              <span class="m-rarity ${rarityClass(b.rarity)}">${esc(b.rarity || "Comum")}</span>
              ${!hasBase ? `<span class="m-badge purple">🧪 Sem Base</span>` : ""}
              ${b.architecture === "alquimia_ia" ? `<span class="m-badge info">🏹 IA</span>` : ""}
              ${(b.version || 1) > 1 ? `<span class="m-badge ok">v${b.version}</span>` : ""}
              ${b.rating !== null && b.rating !== undefined ? rankBadgeHtml(b.rating) : ""}
            </div>
            <div class="m-row" style="gap:4px">
              <button type="button" class="small ${isCompared ? "primary" : ""}" style="padding:2px 6px;font-size:0.78rem"
                title="${isCompared ? "Remover do comparador" : "Adicionar ao comparador (até 3)"}"
                onclick="MaestriChadex.toggleCompare('${esc(b.id)}')">⚖️</button>
              <button type="button" class="small" style="padding:2px 6px;border:none;background:transparent;font-size:0.95rem"
                title="${b.is_favorite ? "Remover dos favoritos" : "Favoritar blend"}"
                onclick="MaestriChadex.toggleFavorite('${esc(b.id)}', ${!b.is_favorite})">
                ${b.is_favorite ? "⭐" : "☆"}
              </button>
              <span class="m-badge ${caffCls}">Caf: ${esc(b.caffeine || "Zero")}</span>
            </div>
          </div>

          <div style="font-weight:700;font-size:0.91rem;line-height:1.25">${esc(b.name)}</div>
          <div class="m-xs" style="margin-top:3px;line-height:1.38">${esc(formatIngredients(b, true))}</div>
          ${b.description ? `<div class="m-xs" style="margin-top:4px;color:#cbd5e1">${esc(b.description)}</div>` : ""}
          ${b.prep_tips ? `<div class="m-xs" style="margin-top:4px;color:#93c5fd">💡 ${esc(b.prep_tips)}</div>` : ""}
          ${b.tannin_warning ? `<div class="m-badge err" style="margin-top:5px">🛡️ Taninos: aguarde 1h após refeição</div>` : ""}
        </div>

        <div>
          <div class="m-row-between" style="margin:6px 0;gap:4px;flex-wrap:wrap">
            <div class="m-row" style="gap:5px">
              ${starsHtml(b.sommelier_affinity ?? 3)}
              ${prepBadgeHtml(b)}
            </div>
            <div class="m-xs m-num">
              ${b.total_grams ? `${fmt.num(b.total_grams, 1)}g • ` : ""}${fmt.currency(b.cost_per_cup)}/xíc
            </div>
          </div>

          <div class="m-row-between" style="margin-bottom:6px">
            <span class="m-xs">
              ${esc(b.ideal_shift || "Qualquer")}
              ${b.times_drunk ? ` • ☕ ${b.times_drunk}x` : ""}
              ${b.rating !== null && b.rating !== undefined ? ` • <strong>${fmt.num(b.rating, 1)}</strong>` : ""}
            </span>
            ${!inStock ? `<span class="m-badge err">Sem estoque</span>` : (unlocked ? `<span class="m-badge ok">✓ +${b.xp_earned || b.xp_rarity}XP</span>` : `<span class="m-badge">+${b.xp_rarity} XP</span>`)}
          </div>

          <div class="m-row" style="gap:4px">
            <button type="button" class="small primary" style="flex:1;justify-content:center" ${!inStock ? "disabled" : ""}
              onclick="MaestriChadex.openTimerModal('${esc(b.id)}')">⏱️ Preparar</button>
            <button type="button" class="small btn-ok" title="+1 Xícara rápida" ${!inStock ? "disabled" : ""}
              onclick="MaestriChadex.drinkBlend('${esc(b.id)}')">☕ +1</button>
            <button type="button" class="small" style="flex:1;justify-content:center"
              onclick="MaestriChadex.openRateModal('${esc(b.id)}')">★ Avaliar</button>
            <button type="button" class="small btn-ai" title="Revisão técnica, passo a passo e dicas de preparo com Quíron AI"
              onclick="MaestriChadex.runReviewBlend('${esc(b.id)}')">📖</button>
            <button type="button" class="small" title="Editar blend / dicas de preparo"
              onclick="MaestriChadex.openEditBlendModal('${esc(b.id)}')">✎</button>
            ${needsRefine ? `<button type="button" class="small btn-ai" title="Melhorar receita com Quíron AI (Criar v2 → +40 XP)" onclick="MaestriChadex.runRefineBlend('${esc(b.id)}')">🔬 v2</button>` : ""}
            ${allowDeleteCustom && !b.is_boss ? `<button type="button" class="small danger" onclick="MaestriChadex.deleteCustomBlend('${esc(b.id)}')">🗑️</button>` : ""}
          </div>
        </div>
      </div>
    `;
  }

  /* ---------- SUB-ABA 2: LABORATÓRIO ALQUÍMICO & ALQUIMISTA IA ---------- */

  function renderLabTab() {
    const { esc, fmt, aiBtnAttrs } = MaestriAPI;
    const prev = st.labPreview;

    return `
      <!-- 1. Alquimista Quíron AI (Autonomia Total Sem Base) -->
      <div class="m-card" style="border-color:rgba(168,85,247,0.38)">
        <div class="m-card-head">
          <div>
            <h2>🏹 Alquimista Quíron AI — Criação Livre &amp; Tisanas Sem Base</h2>
            <div class="m-muted">A IA analisa seus 19 potinhos em estoque, horário e histórico de notas para criar receitas com gramas exatas e decocção — sem precisar de folha base.</div>
          </div>
          <span class="m-badge purple">+90 XP Alquimia</span>
        </div>

        <div class="m-row" style="gap:6px;margin-bottom:10px;flex-wrap:wrap">
          ${[
            ["livre", "✨ Livre (IA decide)"],
            ["sem_base_obrigatorio", "🧪 Sem Base Obrigatório"],
            ["com_base", "🌿 Com Folha Base"],
          ].map(([m, lbl]) => `
            <button type="button" class="small ${st.alchemyMode === m ? "primary" : ""}"
              onclick="MaestriChadex.setAlchemyField('alchemyMode', '${m}')">${lbl}</button>
          `).join("")}
          <label class="toggle-label" style="margin-left:auto">
            <input type="checkbox" ${st.alchemyZeroCaf ? "checked" : ""} onchange="MaestriChadex.setAlchemyField('alchemyZeroCaf', this.checked)" />
            🌙 Forçar Zero Cafeína
          </label>
        </div>

        <div class="m-row" style="gap:8px;margin-bottom:8px">
          <input type="text" style="flex:1;min-width:240px" value="${esc(st.alchemyPrompt)}"
            placeholder="Ex.: Tisana sobremesa cremosa sem base para fome noturna no cutting..."
            oninput="MaestriChadex.setAlchemyField('alchemyPrompt', this.value)" />
          <button type="button" class="btn-ai" ${aiBtnAttrs("Criar Blend Alquímico")} onclick="MaestriChadex.runCreateAlchemy()">
            ${st.busyAction === "alchemy" ? "⏳ Alquimizando..." : "✨ Criar Receita Alquímica"}
          </button>
        </div>

        <div class="m-row" style="gap:6px;flex-wrap:wrap;margin-bottom:${st.alchemyResult ? "12px" : "0"}">
          ${[
            "Tisana sobremesa sem base (cacau/coco/especiarias) anti-fome noturna",
            "Quentão zero açúcar em decocção com laranja e gengibre",
            "Elixir digestivo pós-almoço sem taninos e sem base",
            "Infusão refrescante gelada para tarde quente",
            "Chai de especiarias zero cafeína para noite fria",
          ].map((preset) => `
            <button type="button" class="small" data-preset="${esc(preset)}"
              onclick="MaestriChadex.useAlchemyPreset(this.dataset.preset)">💡 ${esc(preset.slice(0, 44))}...</button>
          `).join("")}
        </div>

        ${st.alchemyResult ? renderAlchemyRecipePreviewCard(st.alchemyResult.data, "alchemy", st.alchemyResult) : ""}
      </div>

      <!-- 2. Laboratório Alquímico Manual (Construtor Livre Sem Base Obrigatória) -->
      <div class="m-card">
        <div class="m-card-head">
          <div>
            <h2>🧪 Laboratório Alquímico Manual (Construtor Livre)</h2>
            <div class="m-muted">Clique em 1 a 6 potinhos (sem exigir folha base!), ajuste as gramas nos sliders e veja custo, cafeína, método e duplicatas em tempo real.</div>
          </div>
          ${st.labItems.length ? `<button type="button" class="small danger" onclick="MaestriChadex.clearLab()">Limpar Bancada</button>` : ""}
        </div>

        <!-- Seletor rápido de potinhos por grupo -->
        <div class="m-lab-jars-grid">
          ${st.jars.map((j) => {
            const active = st.labItems.some((x) => x.ingredient_id === j.id);
            const noStock = !j.in_stock;
            return `
              <button type="button" class="m-lab-jar-chip ${active ? "active" : ""} ${noStock ? "empty" : ""}"
                onclick="MaestriChadex.toggleLabJar('${esc(j.id)}')">
                <span class="m-lab-jar-name">${esc(j.short_name || j.name)}</span>
                <span class="m-xs">${esc(j.group_type)} • ${fmt.num(j.remaining_g, 0)}g${j.decoction_mode === "sim" ? " • 🔥" : ""}</span>
              </button>
            `;
          }).join("")}
        </div>

        ${st.labItems.length ? `
          <div class="m-grid-2" style="margin-top:14px">
            <!-- Sliders de gramagem -->
            <div class="m-card-tight">
              <strong style="font-size:0.86rem">⚖️ Dosagem Exata por Ingrediente (250 ml)</strong>
              <div class="m-stack" style="gap:10px;margin-top:10px">
                ${st.labItems.map((it, idx) => {
                  const jar = st.jars.find((j) => j.id === it.ingredient_id) || {};
                  return `
                    <div>
                      <div class="m-row-between m-xs" style="margin-bottom:3px">
                        <strong>${esc(jar.name || it.ingredient_id)} ${jar.decoction_mode === "sim" ? "🔥" : ""}</strong>
                        <span class="m-num"><strong>${fmt.num(it.grams, 2)} g</strong> (${fmt.currency((it.grams / 1000) * (jar.price_per_kg || 0))})</span>
                      </div>
                      <input type="range" min="0.1" max="3.0" step="0.05" value="${it.grams}" style="width:100%"
                        oninput="MaestriChadex.setLabGrams(${idx}, Number(this.value))" />
                    </div>
                  `;
                }).join("")}
              </div>
            </div>

            <!-- Telemetria em tempo real & Salvar -->
            <div class="m-card-tight">
              <strong style="font-size:0.86rem">📊 Telemetria em Tempo Real</strong>
              ${prev ? `
                <div class="m-row" style="gap:6px;margin:8px 0;flex-wrap:wrap">
                  <span class="m-badge ${prev.has_base ? "info" : "purple"}">${prev.has_base ? "🌿 Com Base" : "🧪 Tisana Sem Base"}</span>
                  <span class="m-badge ${prev.caffeine === "Zero" ? "ok" : "warn"}">Caf: ${esc(prev.caffeine)}</span>
                  <span class="m-badge ok">💰 ${fmt.currency(prev.cost_per_cup)}/xíc</span>
                  <span class="m-badge">${fmt.num(prev.total_grams, 2)} g total</span>
                  <span class="m-badge warn">${esc(prev.prep_method_label)} (${prev.temp_c}°C)</span>
                </div>
                ${prev.decoction_sec > 0 ? `<div class="m-xs" style="color:var(--m-gold);margin-bottom:6px">🔥 Sugestão técnica: ferver itens duros por ${Math.round(prev.decoction_sec / 60)} min e depois abafar ${Math.round(prev.steep_sec / 60)} min.</div>` : ""}
                ${prev.duplicate ? `
                  <div class="m-alert m-alert-warn" style="margin:6px 0;padding:8px 10px;font-size:0.78rem">
                    <span>⚠️ Combinação já existe no catálogo: <strong>${esc(prev.duplicate.name)}</strong> (${esc(prev.duplicate.id)}). Você ainda pode salvar como versão customizada com suas gramas exatas!</span>
                    <button type="button" class="small" onclick="MaestriChadex.openTimerModal('${esc(prev.duplicate.id)}')">Abrir Original</button>
                  </div>
                ` : `<div class="m-xs" style="color:var(--green);margin-bottom:8px">✓ Combinação inédita no seu CháDex!</div>`}
              ` : ""}

              <div class="form-grid" style="margin-top:8px">
                <div class="field full">
                  <label>Nome da Receita *</label>
                  <input type="text" value="${esc(st.labName)}" placeholder="Ex.: Decocção de Laranja, Coco & Cardamomo"
                    oninput="MaestriChadex.setLabField('labName', this.value)" />
                </div>
                <div class="field">
                  <label>Método de Preparo</label>
                  <select onchange="MaestriChadex.setLabField('labPrepMethod', this.value)">
                    <option value="">Automático (${esc(prev?.prep_method_label || "Infusão")})</option>
                    <option value="infusao" ${st.labPrepMethod === "infusao" ? "selected" : ""}>💧 Infusão</option>
                    <option value="decoccao_leve" ${st.labPrepMethod === "decoccao_leve" ? "selected" : ""}>🔥 Decocção Leve</option>
                    <option value="infusao_dupla" ${st.labPrepMethod === "infusao_dupla" ? "selected" : ""}>🔥💧 Infusão Dupla</option>
                    <option value="cold_brew" ${st.labPrepMethod === "cold_brew" ? "selected" : ""}>🧊 Cold Brew</option>
                  </select>
                </div>
                <div class="field">
                  <label>Água (ml)</label>
                  <input type="number" min="150" max="600" step="50" value="${st.labWaterMl}"
                    onchange="MaestriChadex.setLabField('labWaterMl', Number(this.value))" />
                </div>
                <div class="field full">
                  <label>Notas / Descrição</label>
                  <input type="text" value="${esc(st.labDesc)}" placeholder="Aroma, objetivo ou horário..."
                    oninput="MaestriChadex.setLabField('labDesc', this.value)" />
                </div>
              </div>
              <div class="m-row" style="justify-content:flex-end;margin-top:10px;gap:6px">
                <button type="button" class="primary" onclick="MaestriChadex.saveLabBlend(true)">💾 Salvar no CháDex &amp; Abrir Timer</button>
              </div>
            </div>
          </div>
        ` : `<div class="m-muted" style="margin-top:10px">Selecione acima de 1 a 6 potinhos para montar sua receita livre (com ou sem base).</div>`}
      </div>

      <!-- 3. Cadeias de Evolução v1 -> v2 -> v3 -->
      ${(st.overview?.version_chains || []).length ? `
        <div class="m-card">
          <div class="m-card-head">
            <div>
              <h2>🧬 Cadeias de Evolução (v1 → v2 → v3)</h2>
              <div class="m-xs">Acompanhe o ganho de nota e refinamento técnico das suas iterações de receita.</div>
            </div>
            <span class="m-badge ok">${st.overview.version_chains.length} linhagem(ns)</span>
          </div>
          <div class="m-stack" style="gap:10px">
            ${st.overview.version_chains.map((ch) => `
              <div class="m-card-tight">
                <div class="m-row-between" style="margin-bottom:6px">
                  <strong style="font-size:0.86rem">${esc(ch.root_name)}</strong>
                  ${ch.score_delta !== null && ch.score_delta !== undefined
                    ? `<span class="m-badge ${ch.score_delta >= 1.0 ? "ok" : ch.score_delta >= 0 ? "info" : "err"}">${ch.score_delta >= 0 ? "+" : ""}${fmt.num(ch.score_delta, 1)} pts</span>`
                    : `<span class="m-badge">Em teste</span>`
                  }
                </div>
                <div class="m-version-chain">
                  ${(ch.versions || []).map((v, idx) => `
                    ${idx > 0 ? `<span class="m-xs" style="color:var(--accent)">→</span>` : ""}
                    <div class="m-version-node ${idx === ch.versions.length - 1 ? "latest" : ""}">
                      <strong>v${v.version}</strong> ${v.rating !== null && v.rating !== undefined ? `★ ${fmt.num(v.rating, 1)} (${esc(v.rank || "-")})` : "⏳"}
                      <div class="m-xs" style="color:var(--muted)">${esc(v.prep_method_label || "")} • ${fmt.num(v.total_grams || 0, 1)}g</div>
                    </div>
                  `).join("")}
                </div>
              </div>
            `).join("")}
          </div>
        </div>
      ` : ""}
    `;
  }

  function renderAlchemyRecipePreviewCard(rec, sourceKey, metaRes = null) {
    if (!rec) return "";
    const { esc, fmt } = MaestriAPI;
    const decMin = Math.round((rec.decoction_sec || 0) / 60);
    const steepMin = Math.max(1, Math.round((rec.steep_sec || 300) / 60));

    return `
      <div class="m-card-tight" style="border-color:rgba(168,85,247,0.45);background:rgba(15,23,42,0.7)">
        <div class="m-row-between" style="margin-bottom:6px;gap:6px;flex-wrap:wrap">
          <div class="m-row" style="gap:6px">
            <strong style="font-size:0.98rem">🧪 ${esc(rec.name)}</strong>
            <span class="m-badge ${rec.has_base ? "info" : "purple"}">${rec.has_base ? "🌿 Com Base" : "🧪 Sem Base"}</span>
            <span class="m-badge ${rec.caffeine_level === "Zero" ? "ok" : "warn"}">Caf: ${esc(rec.caffeine_level || "Zero")}</span>
            <span class="m-badge ok">💰 ${fmt.currency(rec.cost_per_cup_brl)}/xíc</span>
          </div>
          ${metaRes ? `<span class="m-xs">${metaRes.offline ? "Fallback Local" : `✨ ${esc(metaRes.model_used || "Quíron AI")}`}</span>` : ""}
        </div>

        <div class="m-xs" style="color:#cbd5e1;margin-bottom:8px">${esc(rec.tagline || "")}</div>

        <div class="m-row" style="gap:6px;flex-wrap:wrap;margin-bottom:8px">
          ${(rec.ingredients || []).map((ing) => `
            <span class="m-badge ${ing.prep_step === "ferver" ? "warn" : "info"}">
              ${ing.prep_step === "ferver" ? "🔥" : "💧"} ${esc(ing.short_name || ing.name || ing.ingredient_id)}: <strong>${fmt.num(ing.grams, 2)}g</strong>
            </span>
          `).join("")}
        </div>

        <div class="m-xs" style="margin-bottom:8px;line-height:1.45">
          <strong>Preparo (${esc(rec.prep_method_label || rec.prep_method)}):</strong>
          ${rec.water_ml || 250} ml • ${rec.temp_c || 95}°C
          ${decMin > 0 ? ` • Ferver itens 🔥 por <strong>${decMin} min</strong>` : ""}
          • Abafar 💧 por <strong>${steepMin} min</strong> • Servir: <strong>${esc(rec.served_suggestion || "Quente")}</strong><br/>
          <strong>Por que funciona:</strong> ${esc(rec.why_it_works || "")}<br/>
          <strong>Sinergia Dieta:</strong> ${esc(rec.diet_synergy || "")}
          ${rec.prep_tips ? `<br/><strong style="color:#93c5fd">💡 Dica de Preparo:</strong> ${esc(rec.prep_tips)}` : ""}
        </div>

        ${(rec.prep_guide && Array.isArray(rec.prep_guide.steps) && rec.prep_guide.steps.length) ? `
          <div class="m-xs" style="padding:7px 9px;border-radius:8px;background:rgba(15,23,42,0.75);border:1px solid var(--border);margin-bottom:8px">
            <strong>📋 Especificação Passo a Passo:</strong>
            <ul style="margin:4px 0 0 16px;color:#cbd5e1">
              ${rec.prep_guide.steps.map((s) => `<li>${esc(s)}</li>`).join("")}
            </ul>
          </div>
        ` : ""}

        ${rec.duplicate_existing ? `
          <div class="m-alert m-alert-warn" style="margin-bottom:8px;padding:8px 10px;font-size:0.79rem">
            <span>📌 <strong>Este chá já está no álbum:</strong> ${esc(rec.duplicate_existing.id)} — ${esc(rec.duplicate_existing.name)} (${rec.duplicate_existing.unlocked ? `Desbloqueado ★ ${rec.duplicate_existing.rating ?? "-"}` : "Bloqueado"}). Em vez de duplicar, você pode abrir o original ou salvar apenas as dicas de preparo nele!</span>
          </div>
        ` : ""}

        <div class="m-row" style="gap:6px;justify-content:flex-end;flex-wrap:wrap">
          ${sourceKey === "alchemy" ? `<button type="button" class="small" onclick="MaestriChadex.runCreateAlchemy()">↻ Gerar Outra Inédita</button>` : ""}
          ${rec.duplicate_existing ? `
            <button type="button" class="small" onclick="MaestriChadex.openTimerModal('${esc(rec.duplicate_existing.id)}')">⏱️ Abrir Existente</button>
            <button type="button" class="small primary" onclick="MaestriChadex.saveAlchemyRecipe('${esc(sourceKey)}', true)">💾 Salvar Dicas no Existente</button>
          ` : `
            <button type="button" class="small primary" onclick="MaestriChadex.saveAlchemyRecipe('${esc(sourceKey)}', true)">💾 Adicionar ao Álbum &amp; Abrir Timer</button>
          `}
        </div>
      </div>
    `;
  }

  /* ---------- SUB-ABA 3: ESTOQUE & MAESTRIA DOS 19 POTINHOS ---------- */

  function renderJarsTab() {
    const { esc, fmt, aiBtnAttrs } = MaestriAPI;
    const masteryMap = new Map((st.overview.analytics?.jar_mastery || []).map((j) => [j.id, j]));
    const lowJars = st.overview.analytics?.low_stock_jars || [];

    return `
      <div class="m-card">
        <div class="m-card-head">
          <div>
            <h2>🫙 Estoque do Bar &amp; Maestria por Potinho (${st.jars.length} potinhos)</h2>
            <div class="m-muted">Baixa automática por gramas reais (com base, sem base ou decocção) + Nível de Maestria individual por ingrediente.</div>
          </div>
          <div class="m-row" style="gap:6px">
            <button type="button" class="small btn-ai" ${aiBtnAttrs("Sugerir Compra Granel")} onclick="MaestriChadex.runRestockSuggest()">
              ${st.busyAction === "restock" ? "⏳ Analisando..." : "🛒 IA Sugerir Compra Granel"}
            </button>
            <button type="button" class="small btn-ai" ${aiBtnAttrs("Importar Nota Fiscal")} onclick="MaestriCopilot && MaestriCopilot.openReceiptModal({ source: 'chadex' })">
              🧾 Nota Fiscal
            </button>
            <button type="button" class="small primary" onclick="MaestriChadex.openJarModal()">+ Novo Potinho</button>
          </div>
        </div>

        ${lowJars.length ? `
          <div class="m-alert m-alert-warn" style="margin-bottom:12px">
            <span>⚠️ <strong>${lowJars.length} potinho(s) com estoque baixo (&lt; 10g):</strong> ${lowJars.map((j) => `${esc(j.short_name)} (${fmt.num(j.remaining_g, 1)}g)`).join(", ")}</span>
            <button type="button" class="small btn-ai" onclick="MaestriChadex.runRestockSuggest()">🛒 Planejar Reposição</button>
          </div>
        ` : ""}

        ${st.restockAiResult ? renderRestockSuggestionBox(st.restockAiResult) : ""}

        <div class="m-grid-auto">
          ${st.jars.map((j) => {
            const m = masteryMap.get(j.id) || {};
            const bought = Number(j.bought_g || 0);
            const rem = Number(j.remaining_g ?? 0);
            const pct = Number(j.stock_pct ?? (bought > 0 ? Math.min(100, Math.round((rem / bought) * 100)) : 0));
            const cupsRem = Number(j.cups_remaining ?? 0);
            const barCls = j.low_stock ? "err" : pct <= 35 ? "warn" : "ok";
            const mLvl = m.mastery_level || 0;
            const mLbl = m.mastery_label || "Inexplorado";
            return `
              <div class="m-card-tight">
                <div class="m-row-between" style="margin-bottom:4px;gap:4px">
                  <div class="m-row" style="gap:4px">
                    <span class="m-badge info">${esc(j.group_type)}</span>
                    ${j.decoction_mode === "sim" ? `<span class="m-badge warn" title="Recomenda decocção sem base">🔥 Decocção ${j.decoction_min || 4}m</span>` : ""}
                  </div>
                  <span class="m-badge ${j.caffeine === "Zero" ? "ok" : "warn"}">Caf: ${esc(j.caffeine)}</span>
                </div>
                <div style="font-weight:700;font-size:0.9rem">${esc(j.name)}</div>
                <div class="m-xs" style="margin:3px 0 6px">
                  ${j.temp_c}°C • c/Base ${fmt.num(j.dose_g, 2)}g${j.dose_base_free_g ? ` • Sem Base <strong>${fmt.num(j.dose_base_free_g, 2)}g</strong>` : ""} • ${fmt.currency(j.price_per_kg)}/kg
                  ${j.last_price_delta_pct !== null && j.last_price_delta_pct !== undefined
                    ? `<span class="m-badge ${j.last_price_delta_pct > 0 ? "err" : "ok"}" style="margin-left:4px">${j.last_price_delta_pct > 0 ? "📈 +" : "📉 "}${fmt.num(j.last_price_delta_pct, 1)}%</span>`
                    : ""
                  }
                </div>
                ${(j.lot_code || j.expires_at) ? `
                  <div class="m-row" style="gap:5px;margin-bottom:6px;flex-wrap:wrap">
                    ${j.lot_code ? `<span class="m-badge">🏷️ ${esc(j.lot_code)}</span>` : ""}
                    ${j.expired
                      ? `<span class="m-badge err">⚠️ Vencido (${esc(j.expires_at)})</span>`
                      : (j.expiring_soon
                        ? `<span class="m-badge warn">⏳ Vence em ${j.days_to_expiry}d</span>`
                        : (j.expires_at ? `<span class="m-badge">📅 Val: ${esc(j.expires_at)}</span>` : ""))
                    }
                  </div>
                ` : ""}
                <div class="m-row-between m-xs" style="margin-bottom:3px">
                  <span class="m-num"><strong>${fmt.num(rem, 1)}g</strong> / ${fmt.num(bought, 1)}g (${pct}%)</span>
                  <span class="m-badge ${barCls}">~${cupsRem} xíc.</span>
                </div>
                <div class="m-progress slim" style="margin-bottom:8px">
                  <div class="m-progress-bar ${barCls}" style="width:${pct}%"></div>
                </div>

                <!-- Maestria Individual do Potinho -->
                <div style="padding:6px 8px;border-radius:8px;background:rgba(168,85,247,0.08);border:1px solid rgba(168,85,247,0.2);margin-bottom:8px">
                  <div class="m-row-between m-xs">
                    <span>🏅 <strong>Nv ${mLvl}</strong> ${esc(mLbl)}</span>
                    <span class="m-num">${m.blends_unlocked || 0}/${m.next_mastery_target || 1} blends${m.avg_rating ? ` • ★ ${fmt.num(m.avg_rating, 1)}` : ""}</span>
                  </div>
                  <div class="m-progress slim" style="margin-top:4px">
                    <div class="m-progress-bar xp" style="width:${m.mastery_pct || 0}%"></div>
                  </div>
                </div>

                ${(j.price_history && j.price_history.length) ? `
                  <details style="margin-bottom:8px">
                    <summary class="m-xs" style="cursor:pointer;color:var(--muted)">📜 Histórico de compras (${j.price_history.length})</summary>
                    <div class="m-xs" style="margin-top:4px;padding-left:6px;border-left:2px solid var(--border)">
                      ${j.price_history.map((ph) => `
                        <div>${esc(String(ph.purchased_at || "").slice(0, 10))}: +${fmt.num(ph.grams_added, 0)}g • ${fmt.currency(ph.price_per_kg)}/kg (${fmt.currency(ph.total_cost_brl)})</div>
                      `).join("")}
                    </div>
                  </details>
                ` : ""}

                <div class="m-row" style="justify-content:flex-end;gap:5px;flex-wrap:wrap">
                  <button type="button" class="small btn-ok" onclick="MaestriChadex.openRestockModal('${esc(j.id)}')">➕ Repor</button>
                  <button type="button" class="small" onclick="MaestriChadex.openJarModal('${esc(j.id)}')">✎ Editar</button>
                  <button type="button" class="small danger" onclick="MaestriChadex.deleteJar('${esc(j.id)}')">🗑️</button>
                </div>
              </div>
            `;
          }).join("")}
        </div>
      </div>
    `;
  }

  function renderRestockSuggestionBox(res) {
    const { esc, fmt } = MaestriAPI;
    const d = res?.data || {};
    return `
      <div class="m-card-tight" style="margin-bottom:14px;border-color:rgba(56,189,248,0.4);background:rgba(56,189,248,0.06)">
        <div class="m-row-between" style="margin-bottom:6px">
          <strong>🛒 Plano de Compra a Granel (Quíron AI)</strong>
          <span class="m-badge info">${res.offline ? "Análise Local" : esc(res.model_used || "Quíron AI")}</span>
        </div>
        <div class="m-xs" style="margin-bottom:8px;color:#cbd5e1">${esc(d.summary || "")}</div>
        <div class="m-grid-2">
          <div>
            <strong class="m-xs">Reposição Prioritária:</strong>
            ${(d.restock_items || []).map((it) => `
              <div class="m-row-between m-xs" style="padding:4px 0;border-bottom:1px solid var(--border)">
                <span><strong>${esc(it.name)}</strong> (${it.suggested_grams}g) — ${esc(it.reason)}</span>
                <span class="m-num">${fmt.currency(it.estimated_cost_brl)}</span>
              </div>
            `).join("")}
          </div>
          <div>
            <strong class="m-xs">✨ 2 Novos Ingredientes Sugeridos:</strong>
            ${(d.new_ingredients_ideas || []).map((nw) => `
              <div class="m-xs" style="padding:5px 0;border-bottom:1px solid var(--border)">
                <strong>${esc(nw.name)}</strong> (${esc(nw.group)} • ${nw.suggested_grams}g)<br/>
                <span style="color:#cbd5e1">${esc(nw.why_expand)}</span>
              </div>
            `).join("")}
          </div>
        </div>
      </div>
    `;
  }

  /* ---------- SUB-ABA 4: MISSÕES, STREAK, SELOS & 24 BADGES ---------- */

  function renderRankingTab() {
    const { esc, fmt, rankBadgeHtml, aiBtnAttrs } = MaestriAPI;
    const hof = st.overview.hall_of_fame || [];
    const bl = st.overview.blacklist || [];
    const kingdoms = st.overview.kingdoms || [];
    const badges = st.overview.badges || [];
    const quests = st.overview.quests || [];
    const an = st.overview.analytics || {};
    const eco = an.economy || {};
    const heat = an.hourly_heatmap || [];
    const maxHeat = Math.max(1, ...heat.map((h) => h.cups || 0));
    const streak = st.overview.streak || {};
    const seals = st.overview.method_seals || [];
    const wheel = st.overview.flavor_wheel || [];
    const visibleBadges = badges.filter((b) => !b.secret);
    const secretBadges = badges.filter((b) => b.secret);

    return `
      <!-- Streak Flexível & 5 Selos por Método -->
      <div class="m-card">
        <div class="m-card-head">
          <div>
            <h2>🔥 Constância (Streak Flexível) &amp; 5 Selos de Método</h2>
            <div class="m-xs">Streak diário com 1 dia de tolerância a cada 7 dias para preservar constância real sem punição injusta.</div>
          </div>
          <span class="m-streak-badge">🔥 ${streak.current_streak_days || 0} dia(s) • Recorde: ${streak.longest_streak_days || 0}d</span>
        </div>
        <div class="m-grid-4" style="margin-bottom:12px">
          <div class="m-kpi">
            <div class="m-kpi-label">🔥 Streak Atual</div>
            <div class="m-kpi-val" style="color:#fb923c">${streak.current_streak_days || 0}d</div>
            <div class="m-kpi-sub">${streak.brewed_today ? "✓ Ritual de hoje feito" : "Prepare 1 xícara hoje"}</div>
          </div>
          <div class="m-kpi">
            <div class="m-kpi-label">🏆 Maior Recorde</div>
            <div class="m-kpi-val">${streak.longest_streak_days || 0}d</div>
            <div class="m-kpi-sub">${streak.total_active_days || 0} dias totais ativos</div>
          </div>
          <div class="m-kpi">
            <div class="m-kpi-label">🛡️ Folga Semanal</div>
            <div class="m-kpi-val">${streak.grace_available_this_week ? "1/1" : "0/1"}</div>
            <div class="m-kpi-sub">${streak.grace_available_this_week ? "Tolerância disponível" : "Folga usada nos últimos 7d"}</div>
          </div>
          <div class="m-kpi">
            <div class="m-kpi-label">📅 Últimos 7 dias</div>
            <div class="m-kpi-val">${streak.days_brewed_7d || 0}/7</div>
            <div class="m-kpi-sub">dias com infusão</div>
          </div>
        </div>
        <div class="m-grid-auto" style="grid-template-columns:repeat(auto-fit,minmax(160px,1fr))">
          ${seals.map((s) => `
            <div class="m-card-tight">
              <div class="m-row-between" style="margin-bottom:4px">
                <strong class="m-xs">${s.icon} ${esc(s.label)}</strong>
                <span class="m-badge ${s.tier === "Ouro" ? "ok" : s.tier === "Prata" ? "purple" : s.tier === "Bronze" ? "warn" : ""}">${esc(s.tier)}</span>
              </div>
              <div class="m-row-between m-xs" style="margin-bottom:3px">
                <span>Preparos</span>
                <strong class="m-num">${s.cups}/${s.next_target}</strong>
              </div>
              <div class="m-progress slim"><div class="m-progress-bar xp" style="width:${Math.min(100, s.pct || 0)}%"></div></div>
            </div>
          `).join("")}
        </div>
      </div>

      <!-- Missão Rápida Diária (+35 XP) & Missões Semanais (+100 XP) -->
      <div class="m-card">
        <div class="m-card-head">
          <div>
            <h2>🎯 Missão Diária (+35 XP) &amp; Missões Semanais (+100 XP)</h2>
            <div class="m-xs">Ganhe XP extra com o Ritual Diário, Tisanas Sem Base, Refinamento v1 → v2 e Giro de Estoque.</div>
          </div>
          <button type="button" class="small btn-ai" ${aiBtnAttrs("Gerar Missões Semanais")} onclick="MaestriChadex.runGenerateQuests()">
            ${st.questsBusy ? "⏳ Gerando..." : "✨ Gerar 3 Missões c/ IA"}
          </button>
        </div>
        <div class="m-grid-3">
          ${quests.filter((q) => q.status !== "expirada").slice(0, 6).map((q) => `
            <div class="m-card-tight" style="${q.status === "concluida" ? "border-color:rgba(34,197,94,0.45);background:rgba(34,197,94,0.06)" : (q.quest_type === "diaria" ? "border-color:rgba(249,115,22,0.45);background:rgba(249,115,22,0.06)" : "")}">
              <div class="m-row-between" style="margin-bottom:4px">
                <strong style="font-size:0.86rem">${q.status === "concluida" ? "✅" : (q.quest_type === "diaria" ? "⚡" : "🎯")} ${esc(q.title)}</strong>
                <span class="m-badge ${q.status === "concluida" ? "ok" : (q.quest_type === "diaria" ? "warn" : "purple")}">+${q.xp_reward} XP</span>
              </div>
              <div class="m-xs" style="margin-bottom:8px;color:#cbd5e1">${esc(q.description)}</div>
              <div class="m-row-between m-xs" style="margin-bottom:3px">
                <span>${q.quest_type === "diaria" ? "Diária" : "Semanal"}</span>
                <strong class="m-num">${q.progress} / ${q.target} (${Math.round(q.pct || 0)}%)</strong>
              </div>
              <div class="m-progress slim"><div class="m-progress-bar ${q.status === "concluida" ? "ok" : "xp"}" style="width:${Math.min(100, q.pct || 0)}%"></div></div>
            </div>
          `).join("")}
        </div>
      </div>

      <!-- Maestria nas 8 Famílias Aromáticas -->
      <div class="m-card">
        <div class="m-card-head">
          <h2>🎨 Maestria nas 8 Famílias Aromáticas</h2>
          <span class="m-xs">Clique em qualquer família para filtrar no Álbum</span>
        </div>
        <div class="m-grid-4">
          ${wheel.map((fam) => `
            <div class="m-card-tight" style="cursor:pointer;border-left:3px solid ${esc(fam.color)}" onclick="MaestriChadex.jumpToFlavorFamily('${esc(fam.id)}')">
              <div class="m-row-between" style="margin-bottom:4px">
                <strong class="m-xs">${fam.icon} ${esc(fam.label)}</strong>
                <span class="m-badge">${esc(fam.mastery_label)}</span>
              </div>
              <div class="m-row-between m-xs" style="margin-bottom:4px">
                <span class="m-num">${fam.unlocked_blends} desbl.</span>
                <span>${fam.avg_rating ? `★ ${fmt.num(fam.avg_rating, 1)}` : "--"}</span>
              </div>
              <div class="m-progress slim"><div class="m-progress-bar accent" style="width:${Math.min(100, fam.pct || 0)}%;background:${esc(fam.color)}"></div></div>
            </div>
          `).join("")}
        </div>
      </div>

      <!-- Radar do Paladar & Economia Acumulada -->
      <div class="m-card">
        <div class="m-card-head">
          <div>
            <h2>📡 Radar do Paladar &amp; Estatísticas Analíticas</h2>
            <div class="m-xs">Economia real no granel vs chás comerciais (R$ 3,50/xíc), preferências e padrão horário.</div>
          </div>
          <button type="button" class="small btn-ai" ${aiBtnAttrs("Análise Perfil Paladar")} onclick="MaestriChadex.runPalateProfile()">
            ${st.busyAction === "palate" ? "⏳ Analisando..." : "🧠 Analisar Paladar + 2 Receitas S+"}
          </button>
        </div>

        <div class="m-grid-4" style="margin-bottom:12px">
          <div class="m-kpi">
            <div class="m-kpi-label">💰 Economia Acumulada</div>
            <div class="m-kpi-val" style="color:var(--green)">${fmt.currency(eco.saved_brl || 0)}</div>
            <div class="m-kpi-sub">Gasto real: ${fmt.currency(eco.real_cost_brl || 0)}</div>
          </div>
          <div class="m-kpi">
            <div class="m-kpi-label">☕ Custo Médio / Xícara</div>
            <div class="m-kpi-val">${fmt.currency(eco.avg_cost_per_cup_brl || 0)}</div>
            <div class="m-kpi-sub">vs R$ 3,50 comercial</div>
          </div>
          <div class="m-kpi">
            <div class="m-kpi-label">🧭 Descobertas (7 dias)</div>
            <div class="m-kpi-val">${an.discoveries_7d || 0}</div>
            <div class="m-kpi-sub">${an.total_tasting_logs || 0} degustações totais</div>
          </div>
          <div class="m-kpi">
            <div class="m-kpi-label">🧪 Sem Base Desbl.</div>
            <div class="m-kpi-val">${st.overview.profile?.base_free_unlocked || 0}</div>
            <div class="m-kpi-sub">de ${st.overview.profile?.total_base_free_catalog || 79} tisanas</div>
          </div>
        </div>

        <div class="m-grid-2" style="margin-bottom:12px">
          <div class="m-card-tight">
            <strong class="m-xs">⭐ Ingredientes Favoritos (Nota Média)</strong>
            ${(an.top_ingredients || []).length ? an.top_ingredients.map((j) => `
              <div class="m-row-between m-xs" style="padding:4px 0;border-bottom:1px solid var(--border)">
                <span>${esc(j.short_name)} (${j.blends_unlocked} blends)</span>
                <strong style="color:var(--m-gold)">★ ${fmt.num(j.avg_rating, 1)}</strong>
              </div>
            `).join("") : `<div class="m-xs m-muted" style="margin-top:6px">Avalie blends para mapear seus ingredientes favoritos.</div>`}
          </div>
          <div class="m-card-tight">
            <strong class="m-xs">🕒 Mapa de Calor de Horários &amp; Tags Sensoriais</strong>
            <div class="m-heatmap-row" title="Distribuição de xícaras por hora (0h–23h)">
              ${heat.map((h) => {
                const ht = h.cups > 0 ? Math.max(18, Math.round((h.cups / maxHeat) * 100)) : 8;
                return `<div class="m-heat-bar ${h.cups > 0 ? "active" : ""}" style="height:${ht}%" title="${String(h.hour).padStart(2, "0")}h: ${h.cups} xícara(s)"></div>`;
              }).join("")}
            </div>
            <div class="m-row-between m-xs" style="margin-top:3px;color:var(--muted)"><span>00h</span><span>08h</span><span>16h (corte)</span><span>23h</span></div>
            ${(an.top_quick_tags || []).length ? `
              <div class="m-row" style="gap:4px;margin-top:8px;flex-wrap:wrap">
                ${an.top_quick_tags.map((t) => `<span class="m-badge info">${esc(t.tag)} (${t.count})</span>`).join("")}
              </div>
            ` : ""}
          </div>
        </div>

        ${st.palateAiResult ? renderPalateProfileBox(st.palateAiResult) : ""}
      </div>

      <div class="m-grid-2">
        <!-- Hall da Fama Top 10 -->
        <div class="m-card">
          <div class="m-card-head">
            <h2>🏆 Hall da Fama (Top 10)</h2>
            <span class="m-xs">Maiores notas avaliadas</span>
          </div>
          ${hof.length ? hof.map((b, i) => `
            <div class="m-row-between" style="padding:7px 0;border-bottom:1px solid var(--border);font-size:0.83rem">
              <div class="m-row" style="gap:7px">
                <span class="m-xs mono">#${i + 1}</span>
                ${rankBadgeHtml(b.rating)}
                <strong>${esc(b.name)}</strong>
                ${!b.has_base ? `<span class="m-badge purple">Sem Base</span>` : ""}
              </div>
              <span class="m-num" style="font-weight:700;color:var(--m-gold)">${fmt.num(b.rating, 1)} / 10</span>
            </div>
          `).join("") : `<div class="m-muted">Avalie seus primeiros blends para preencher o Hall da Fama.</div>`}
        </div>

        <!-- Lista Negra (5 Piores) -->
        <div class="m-card">
          <div class="m-card-head">
            <h2>☠️ Lista Negra (5 Piores)</h2>
            <span class="m-xs">Use "🔬 v2" para resgatar com IA!</span>
          </div>
          ${bl.length ? bl.map((b, i) => `
            <div class="m-row-between" style="padding:7px 0;border-bottom:1px solid var(--border);font-size:0.83rem">
              <div class="m-row" style="gap:7px">
                <span class="m-xs mono">#${i + 1}</span>
                ${rankBadgeHtml(b.rating)}
                <strong>${esc(b.name)}</strong>
              </div>
              <div class="m-row" style="gap:6px">
                <span class="m-num" style="font-weight:700;color:var(--red)">${fmt.num(b.rating, 1)}</span>
                <button type="button" class="small btn-ai" onclick="MaestriChadex.runRefineBlend('${esc(b.id)}')">🔬 Melhorar v2</button>
              </div>
            </div>
          `).join("") : `<div class="m-muted">Nenhum blend na Lista Negra ainda.</div>`}
        </div>
      </div>

      <!-- Progresso nos 7 Reinos + Tisanas Sem Base -->
      <div class="m-card">
        <div class="m-card-head">
          <h2>🗺️ Progresso nos 7 Reinos + Tisanas Sem Base</h2>
          <span class="m-xs">Cobertura completa do catálogo</span>
        </div>
        <div class="m-grid-2">
          ${kingdoms.map((k) => {
            const pct = k.total > 0 ? Math.round((k.unlocked / k.total) * 100) : 0;
            return `
              <div class="m-card-tight">
                <div class="m-row-between" style="margin-bottom:5px">
                  <strong>${k.base_id === "SEM_BASE" ? "🧪 " : ""}${esc(k.base_name || k.base_id)}</strong>
                  <span class="m-xs m-num">${k.unlocked ?? 0} / ${k.total ?? 0} (${pct}%)</span>
                </div>
                <div class="m-progress">
                  <div class="m-progress-bar ${k.base_id === "SEM_BASE" ? "xp" : "accent"}" style="width:${pct}%"></div>
                </div>
              </div>
            `;
          }).join("")}
        </div>
      </div>

      <!-- Mural das 24 Conquistas (18 Visíveis + 6 Secretas) -->
      <div class="m-card">
        <div class="m-card-head">
          <h2>🎖️ Mural de Conquistas (${badges.filter((b) => b.unlocked).length} / ${badges.length || 24})</h2>
          <span class="m-xs">18 conquistas clássicas + 6 conquistas secretas misteriosas</span>
        </div>
        <div class="m-badges-grid">
          ${visibleBadges.map((bg) => `
            <div class="m-badge-tile ${bg.unlocked ? "" : "locked"}">
              <div class="m-row-between" style="gap:4px">
                <strong style="font-size:0.83rem">${esc(bg.icon || "🏅")} ${esc(bg.name)}</strong>
                <span class="m-badge ${bg.unlocked ? "ok" : ""}">${esc(bg.tier || "")} ${bg.unlocked ? "✓" : "🔒"}</span>
              </div>
              <div class="m-xs">${esc(bg.description || "")}</div>
              ${bg.target ? `
                <div class="m-row-between m-xs" style="margin-top:3px">
                  <span class="m-num">${bg.progress ?? 0} / ${bg.target}</span>
                  <span class="m-num">${Math.round(bg.pct ?? 0)}%</span>
                </div>
                <div class="m-progress slim"><div class="m-progress-bar ${bg.unlocked ? "ok" : "accent"}" style="width:${Math.min(100, bg.pct ?? 0)}%"></div></div>
              ` : ""}
            </div>
          `).join("")}
        </div>

        <h3 style="margin:14px 0 8px;font-size:0.88rem;color:#e9d5ff">🔮 Conquistas Secretas (${secretBadges.filter((b) => b.unlocked).length} / ${secretBadges.length})</h3>
        <div class="m-badges-grid">
          ${secretBadges.map((bg) => `
            <div class="m-badge-tile ${bg.unlocked ? "" : "secret-locked"}">
              <div class="m-row-between" style="gap:4px">
                <strong style="font-size:0.83rem">${esc(bg.icon || "❓")} ${esc(bg.name)}</strong>
                <span class="m-badge ${bg.unlocked ? "ok" : "purple"}">${bg.unlocked ? "Revelada ✓" : "Secreta"}</span>
              </div>
              <div class="m-xs" style="color:${bg.unlocked ? "#e2e8f0" : "#c4b5fd"}">${esc(bg.description || "")}</div>
              ${bg.target ? `
                <div class="m-row-between m-xs" style="margin-top:3px">
                  <span class="m-num">${bg.unlocked ? `${bg.progress}/${bg.target}` : (bg.progress > 0 ? "Em progresso..." : "???")}</span>
                  <span class="m-num">${bg.unlocked ? "100%" : `${Math.round(bg.pct ?? 0)}%`}</span>
                </div>
                <div class="m-progress slim"><div class="m-progress-bar ${bg.unlocked ? "ok" : "xp"}" style="width:${Math.min(100, bg.pct ?? 0)}%"></div></div>
              ` : ""}
            </div>
          `).join("")}
        </div>
      </div>
    `;
  }

  function renderPalateProfileBox(res) {
    const { esc } = MaestriAPI;
    const d = res?.data || {};
    const sigs = d.signature_recipes || [];
    return `
      <div class="m-card-tight" style="border-color:rgba(168,85,247,0.4);background:rgba(168,85,247,0.06)">
        <div class="m-row-between" style="margin-bottom:6px">
          <strong>🧠 Arquétipo: ${esc(d.palate_archetype || "Alquimista")}</strong>
          <span class="m-badge purple">${res.offline ? "Análise Local" : esc(res.model_used || "Quíron AI")}</span>
        </div>
        <div class="m-xs" style="color:#cbd5e1;margin-bottom:8px">${esc(d.executive_summary || "")}</div>
        <div class="m-grid-2" style="margin-bottom:10px">
          <div class="m-xs">
            <strong>Pontos Fortes:</strong>
            <ul style="margin:4px 0 0 16px">${(d.strengths || []).map((s) => `<li>${esc(s)}</li>`).join("")}</ul>
          </div>
          <div class="m-xs">
            <strong>Ajustes Técnicos &amp; Anti-Fome:</strong>
            <ul style="margin:4px 0 0 16px">${(d.error_patterns || []).map((s) => `<li>${esc(s)}</li>`).join("")}</ul>
          </div>
        </div>
        ${sigs.length ? `
          <strong class="m-xs">✨ 2 Receitas Autorais Calibradas para Rank S+:</strong>
          <div class="m-stack" style="gap:8px;margin-top:6px">
            ${sigs.map((rec, idx) => renderAlchemyRecipePreviewCard(rec, `palate_${idx}`)).join("")}
          </div>
        ` : ""}
      </div>
    `;
  }

  /* ---------- SUB-ABA 5: 10 BOSS BLENDS & ALQUIMIAS ---------- */

  function renderBossTab() {
    const { esc } = MaestriAPI;
    const bossBase = st.bossItems.filter((b) => b.is_boss && b.has_base);
    const bossFree = st.bossItems.filter((b) => b.is_boss && !b.has_base);
    const customAndAi = st.bossItems.filter((b) => !b.is_boss);

    return `
      <div class="m-stack">
        <div class="m-card">
          <div class="m-card-head">
            <div>
              <h2>👑 5 Boss Blends SEM BASE (Decocção &amp; Sabor Intenso • 120 XP)</h2>
              <div class="m-muted">Quentão Alquímico, Cacau &amp; Coco Speculoos, Chai Dourado Zero Cafeína, Elixir Cítrico e Cacau Morango Trufado.</div>
            </div>
            <button type="button" class="small btn-ai" onclick="MaestriChadex.switchSubtab('lab')">🧪 Criar Alquimia Sem Base</button>
          </div>
          <div class="m-grid-auto">
            ${bossFree.length ? bossFree.map((b) => renderBlendCard(b, false)).join("") : `<div class="m-muted">Carregando Boss Blends Sem Base...</div>`}
          </div>
        </div>

        <div class="m-card">
          <div class="m-card-head">
            <div>
              <h2>👑 5 Boss Blends Clássicos Com Base (120 XP)</h2>
              <div class="m-muted">Chai Masala Completo, Sobremesa Noturna, Frutas Vermelhas Gelado, Mate Chocomenta e Sonho de Lavanda.</div>
            </div>
          </div>
          <div class="m-grid-auto">
            ${bossBase.length ? bossBase.map((b) => renderBlendCard(b, false)).join("") : `<div class="m-muted">Carregando Boss Blends...</div>`}
          </div>
        </div>

        <div class="m-card">
          <div class="m-card-head">
            <div>
              <h2>🏹 Minhas Alquimias IA, Receitas do Lab &amp; Versões v2 (${customAndAi.length})</h2>
              <div class="m-muted">Todas as suas criações livres, versões refinadas (v1 → v2) e alquimias salvas.</div>
            </div>
            <button type="button" class="small primary" onclick="MaestriChadex.switchSubtab('lab')">+ Nova no Laboratório</button>
          </div>
          <div class="m-grid-auto">
            ${customAndAi.length ? customAndAi.map((b) => renderBlendCard(b, true)).join("") : `<div class="m-muted">Nenhuma alquimia ou receita custom salva ainda. Crie uma no Laboratório!</div>`}
          </div>
        </div>
      </div>
    `;
  }

  /* ---------- TIMER INTERATIVO 3.0 (ESCALA VOLUME, 2ª INFUSÃO, FLASH & COLD BREW) ---------- */

  function _timerDoseMultiplier() {
    const vol = Number(st.timer.volumeMl || 250);
    const inf = Number(st.timer.infusionNumber || 1);
    if (inf >= 2) return 0; // 2ª Infusão = 0g extra!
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
          title: `Flash Brew Concentrado (×1,35 dose • ${hotWater}ml quente + ${iceWeight}g gelo)`,
          instruction: `Infusione ${_formatScaledIngredients(blend)} em apenas ${hotWater} ml de água a ${temp}°C, tampado.`,
          seconds: Math.max(90, steepSec),
          isDecoction: false,
        },
        {
          title: "Choque Térmico sobre Gelo 🧊",
          instruction: `Coe a infusão concentrada diretamente sobre ${iceWeight} g de gelo em copo/jarra para travar o aroma sem aguá-lo!`,
          seconds: 30,
          isDecoction: false,
        },
      ];
    }
    if (style === "cold_brew") {
      return [
        {
          title: `Cold Brew na Geladeira (${st.timer.coldBrewHours || 8}h • ${vol}ml)`,
          instruction: `Coloque ${_formatScaledIngredients(blend)} em ${vol} ml de água filtrada gelada. Use o botão abaixo para iniciar o timer persistente de geladeira!`,
          seconds: Math.round((st.timer.coldBrewHours || 8) * 3600),
          isDecoction: false,
        },
      ];
    }
    if (style === "infusao_dupla" && decSec > 0 && infNum === 1) {
      return [
        {
          title: "Etapa 1/2 — Decocção Leve (Fogo Baixo)",
          instruction: `Ferva ${vol} ml de água com: ${boilItems.join(" + ") || "especiarias/frutas duras"}.`,
          seconds: decSec,
          isDecoction: true,
        },
        {
          title: `Etapa 2/2 — Desligar Fogo & Abafar (${temp}°C)`,
          instruction: `Desligue o fogo, adicione ${steepItems.join(" + ") || "os itens delicados"}, tampe e aguarde.`,
          seconds: steepSec,
          isDecoction: false,
        },
      ];
    }
    if (style === "decoccao_leve" && decSec > 0 && infNum === 1) {
      return [
        {
          title: "Etapa 1/2 — Decocção em Fogo Baixo (100°C)",
          instruction: `Ferva ${vol} ml com ${_formatScaledIngredients(blend)} em panelinha tampada.`,
          seconds: decSec,
          isDecoction: true,
        },
        {
          title: "Etapa 2/2 — Descanso Tampado (Sem Fogo)",
          instruction: "Desligue o fogo e deixe repousar tampado para concentrar o aroma antes de coar.",
          seconds: Math.max(60, steepSec),
          isDecoction: false,
        },
      ];
    }
    return [
      {
        title: `${infNum >= 2 ? `♻️ ${infNum}ª Infusão (+${extraSec}s • 0g estoque)` : `Infusão Tampada (${temp}°C)`}`,
        instruction: `Despeje ${vol} ml de água a ${temp}°C sobre ${_formatScaledIngredients(blend)} e tampe.`,
        seconds: Math.max(60, steepSec),
        isDecoction: false,
      },
    ];
  }

  function _stopTimerInterval() {
    if (st.timer.intervalId) {
      clearInterval(st.timer.intervalId);
      st.timer.intervalId = null;
    }
    st.timer.running = false;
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
    const totalStep = Math.max(1, step.seconds);
    const pct = Math.round(((totalStep - st.timer.remainingSec) / totalStep) * 100);
    const usedDec = st.timer.steps.some((s) => s.isDecoction);
    const mult = _timerDoseMultiplier();
    const scaledCost = Number(b.cost_per_cup || 0) * mult;
    const baseStyle = b.prep_method || "infusao";

    box.innerHTML = `
      <div class="m-stack" style="gap:10px">
        <div class="m-row-between" style="flex-wrap:wrap;gap:6px">
          <span class="m-badge ${b.has_base ? "info" : "purple"}">${b.has_base ? "🌿 Com Base" : "🧪 Sem Base"} • ${esc(b.prep_method_label || "Infusão")}</span>
          <span class="m-xs m-num">${st.timer.volumeMl} ml • ${mult === 0 ? "R$ 0,00 (2ª Infusão)" : `${fmt.currency(scaledCost)}`}</span>
        </div>

        <!-- Seletor de Volume (250 | 350 | 500 | 1L) -->
        <div class="m-row" style="gap:5px;flex-wrap:wrap">
          <span class="m-xs" style="color:var(--muted)">Volume:</span>
          ${[250, 350, 500, 1000].map((v) => `
            <button type="button" class="small ${st.timer.volumeMl === v ? "primary" : ""}"
              onclick="MaestriChadex.setTimerOption('volumeMl', ${v})">${v === 1000 ? "1L" : `${v}ml`}</button>
          `).join("")}
          <button type="button" class="small ${st.timer.infusionNumber >= 2 ? "btn-ok" : ""}" style="margin-left:auto"
            title="Reaproveitar folhas/especiarias com +45s e 0g debitado do estoque"
            onclick="MaestriChadex.setTimerOption('infusionNumber', ${st.timer.infusionNumber >= 2 ? 1 : 2})">
            ♻️ ${st.timer.infusionNumber >= 2 ? "2ª Infusão ATIVA (0g)" : "2ª Infusão (+45s)"}
          </button>
        </div>

        <!-- Seletor de Estilo (Padrão | Flash Brew | Cold Brew) -->
        <div class="m-row" style="gap:5px;flex-wrap:wrap">
          <span class="m-xs" style="color:var(--muted)">Estilo:</span>
          <button type="button" class="small ${st.timer.prepStyle === baseStyle ? "primary" : ""}"
            onclick="MaestriChadex.setTimerOption('prepStyle', '${esc(baseStyle)}')">🔥 Padrão</button>
          <button type="button" class="small ${st.timer.prepStyle === "flash_brew" ? "primary" : ""}"
            onclick="MaestriChadex.setTimerOption('prepStyle', 'flash_brew')">🧊 Flash Brew (Gelo ×1,35)</button>
          <button type="button" class="small ${st.timer.prepStyle === "cold_brew" ? "primary" : ""}"
            onclick="MaestriChadex.setTimerOption('prepStyle', 'cold_brew')">❄️ Cold Brew (Geladeira)</button>
        </div>

        <div class="m-row" style="gap:5px;flex-wrap:wrap">
          ${(b.ingredients || []).map((i) => {
            const gScaled = mult === 0 ? 0 : Number((Number(i.dose_g || 0) * mult).toFixed(2));
            return `<span class="m-badge ${i.prep_step === "ferver" ? "warn" : ""}">${i.prep_step === "ferver" ? "🔥" : "💧"} ${esc(i.short_name || i.name)}: ${mult === 0 ? "0g (reuso)" : `${fmt.num(gScaled, 2)}g`}</span>`;
          }).join("")}
        </div>

        ${st.timer.prepStyle === "cold_brew" ? `
          <div class="m-card-tight" style="border-color:rgba(56,189,248,0.45);background:rgba(56,189,248,0.08);text-align:center">
            <div style="font-weight:700;margin-bottom:6px">❄️ Cold Brew Persistente na Geladeira</div>
            <div class="m-xs" style="color:#cbd5e1;margin-bottom:8px">O timer sobrevive ao recarregar o app e avisa quando estiver pronto para coar.</div>
            <div class="m-row" style="justify-content:center;gap:6px;margin-bottom:10px">
              ${[6, 8, 10, 12].map((h) => `
                <button type="button" class="small ${st.timer.coldBrewHours === h ? "primary" : ""}"
                  onclick="MaestriChadex.setTimerOption('coldBrewHours', ${h})">${h} horas</button>
              `).join("")}
            </div>
            <button type="button" class="primary" onclick="MaestriChadex.startColdBrewFromTimer('${esc(b.id)}')">
              ❄️ Colocar na Geladeira (${st.timer.volumeMl}ml • ${st.timer.coldBrewHours}h)
            </button>
          </div>
        ` : `
          <div class="m-timer-stage ${st.timer.finished ? "done" : ""}">
            <div class="m-xs" style="text-transform:uppercase;letter-spacing:0.05em;color:var(--accent)">${esc(step.title)}</div>
            <div class="m-timer-clock">${st.timer.finished ? "✓ PRONTO" : _formatTimerClock(st.timer.remainingSec)}</div>
            <div class="m-xs" style="color:#cbd5e1;max-width:420px;margin:0 auto 10px">${esc(step.instruction)}</div>
            <div class="m-progress"><div class="m-progress-bar ${st.timer.finished ? "ok" : "xp"}" style="width:${st.timer.finished ? 100 : pct}%"></div></div>
          </div>
        `}

        ${(b.prep_guide && Array.isArray(b.prep_guide.tips) && b.prep_guide.tips.length) ? `
          <div class="m-xs" style="padding:8px 10px;border-radius:8px;background:rgba(56,189,248,0.07);border:1px solid rgba(56,189,248,0.22);line-height:1.4">
            <strong>💡 Dicas de Preparo:</strong>
            <ul style="margin:4px 0 0 16px;color:#cbd5e1">
              ${b.prep_guide.tips.map((t) => `<li>${esc(t)}</li>`).join("")}
            </ul>
          </div>
        ` : ""}

        ${st.timer.prepStyle !== "cold_brew" ? `
          <div class="m-row" style="justify-content:center;gap:8px;flex-wrap:wrap">
            ${!st.timer.finished ? `
              <button type="button" class="primary" onclick="MaestriChadex.toggleTimerRun()">
                ${st.timer.running ? "⏸ Pausar" : "▶ Iniciar Cronômetro"}
              </button>
              <button type="button" class="small" onclick="MaestriChadex.advanceTimerStep()">
                ${st.timer.stepIdx + 1 < st.timer.steps.length ? "⏭ Próxima Etapa" : "⏭ Pular p/ Coar"}
              </button>
            ` : ""}
            <button type="button" class="btn-ok" onclick="MaestriChadex.finishTimerAndRate('${esc(b.id)}', ${usedDec})">
              ★ Coar, Debitar &amp; Avaliar
            </button>
            <button type="button" class="small" onclick="MaestriChadex.finishTimerQuickDrink('${esc(b.id)}', ${usedDec})">
              ☕ Só Registrar (${st.timer.volumeMl}ml)
            </button>
          </div>
        ` : ""}
      </div>
    `;
  }

  function setTimerOption(key, val) {
    _stopTimerInterval();
    st.timer[key] = val;
    if (st.timer.blend) {
      const steps = _buildPrepSteps(st.timer.blend);
      st.timer.steps = steps;
      st.timer.stepIdx = 0;
      st.timer.remainingSec = steps[0].seconds;
      st.timer.finished = false;
    }
    _renderTimerModalContent();
  }

  async function openTimerModal(blendId, opts = {}) {
    _stopTimerInterval();
    let b = (st.blendsPage.items || []).find((x) => x.id === blendId) || (st.bossItems || []).find((x) => x.id === blendId);
    try {
      b = await MaestriAPI.fetchJson(`/api/maestri/chadex/blends/${encodeURIComponent(blendId)}`);
    } catch (_) {}
    if (!b) return;

    const vol = Number(opts.volumeMl || b.water_ml || 250);
    const style = opts.prepStyle || b.prep_method || "infusao";
    const infNum = Number(opts.infusionNumber || 1);
    st.timer = {
      intervalId: null,
      blend: b,
      steps: [],
      stepIdx: 0,
      remainingSec: 0,
      running: false,
      finished: false,
      volumeMl: vol,
      prepStyle: style,
      infusionNumber: infNum,
      coldBrewHours: 8,
    };
    const steps = _buildPrepSteps(b, { volumeMl: vol, prepStyle: style, infusionNumber: infNum });
    st.timer.steps = steps;
    st.timer.remainingSec = steps[0].seconds;

    MaestriAPI.openModal({
      title: `⏱️ Preparar: ${b.name}`,
      size: "md",
      html: `<div id="chadexTimerBody"></div>`,
      onMount() {
        _renderTimerModalContent();
      },
    });
  }

  function toggleTimerRun() {
    if (st.timer.finished) return;
    if (st.timer.running) {
      _stopTimerInterval();
      _renderTimerModalContent();
      return;
    }
    st.timer.running = true;
    st.timer.intervalId = setInterval(() => {
      st.timer.remainingSec -= 1;
      if (st.timer.remainingSec <= 0) {
        _playSoftBeep();
        if (st.timer.stepIdx + 1 < st.timer.steps.length) {
          st.timer.stepIdx += 1;
          st.timer.remainingSec = st.timer.steps[st.timer.stepIdx].seconds;
          MaestriAPI.showToast(`🔔 ${st.timer.steps[st.timer.stepIdx].title}`, "ok");
        } else {
          _stopTimerInterval();
          st.timer.remainingSec = 0;
          st.timer.finished = true;
          MaestriAPI.showToast("🍵 Infusão pronta! Coe e avalie para ganhar XP.", "ok");
        }
      }
      _renderTimerModalContent();
    }, 1000);
    _renderTimerModalContent();
  }

  function advanceTimerStep() {
    _stopTimerInterval();
    if (st.timer.stepIdx + 1 < st.timer.steps.length) {
      st.timer.stepIdx += 1;
      st.timer.remainingSec = st.timer.steps[st.timer.stepIdx].seconds;
    } else {
      st.timer.remainingSec = 0;
      st.timer.finished = true;
    }
    _renderTimerModalContent();
  }

  function finishTimerAndRate(blendId, usedDecoction) {
    const opts = {
      usedDecoction,
      volumeMl: st.timer.volumeMl || 250,
      infusionNumber: st.timer.infusionNumber || 1,
      prepStyle: st.timer.prepStyle || "infusao",
      mode: (st.timer.prepStyle === "flash_brew" || st.timer.prepStyle === "cold_brew") ? "Gelado" : "Quente",
    };
    _stopTimerInterval();
    MaestriAPI.closeModal();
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
    _stopTimerInterval();
    MaestriAPI.closeModal();
    await drinkBlend(blendId, opts);
  }

  async function startColdBrewFromTimer(blendId) {
    try {
      await MaestriAPI.fetchJson("/api/maestri/chadex/cold-brews/start", {
        method: "POST",
        body: {
          blend_id: blendId,
          volume_ml: st.timer.volumeMl || 500,
          duration_hours: st.timer.coldBrewHours || 8,
        },
      });
      _stopTimerInterval();
      MaestriAPI.closeModal();
      MaestriAPI.showToast(`❄️ Cold Brew (${st.timer.volumeMl}ml • ${st.timer.coldBrewHours}h) iniciado na geladeira!`, "ok");
      await load();
    } catch (err) {
      MaestriAPI.showToast(`Cold Brew: ${err.message}`, "err");
    }
  }

  async function finishColdBrew(cbId, blendId, openRateAfter = true) {
    try {
      await MaestriAPI.fetchJson(`/api/maestri/chadex/cold-brews/${cbId}/finish`, { method: "POST" });
      MaestriAPI.showToast("❄️ Cold Brew concluído!", "ok");
      await load();
      if (openRateAfter && blendId) {
        openRateModal(blendId, { mode: "Gelado", prepStyle: "cold_brew", logCup: false });
      }
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  /* ---------- ACTIONS & MODALS ---------- */

  function onSearchInput(val) {
    st.filters.q = val;
    st.filters.offset = 0;
    clearTimeout(st.searchDebounce);
    st.searchDebounce = setTimeout(async () => {
      await fetchBlends();
      render();
    }, 260);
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
      MaestriAPI.showToast(`Desafio sorteado: ${st.rouletteBlend.name}`, "ok");
      render();
    } catch (err) {
      MaestriAPI.showToast(`Roleta: ${err.message}`, "err");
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
      MaestriAPI.showToast(`Desafio IA: ${err.message}`, "err");
    } finally {
      st.busyAction = "";
      render();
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
        body: {
          request_text: st.alchemyPrompt,
          modo_base: st.alchemyMode,
          zero_caffeine: st.alchemyZeroCaf,
        },
      });
      MaestriAPI.showToast("Receita alquímica gerada!", "ok");
    } catch (err) {
      MaestriAPI.showToast(`Alquimista IA: ${err.message}`, "err");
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
    else if (sourceKey.startsWith("palate_")) {
      const idx = Number(sourceKey.split("_")[1] || 0);
      rec = (st.palateAiResult?.data?.signature_recipes || [])[idx];
    }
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
      MaestriAPI.showToast(
        created.already_existed_in_album
          ? `Já estava no álbum (${created.id}): dicas de preparo atualizadas sem duplicar!`
          : `Adicionado ao álbum: ${created.name} (${created.id})!`,
        "ok"
      );
      await load();
      if (openTimerAfter) {
        await openTimerModal(created.id);
      }
    } catch (err) {
      MaestriAPI.showToast(`Erro ao salvar alquimia: ${err.message}`, "err");
    }
  }

  /* ---------- Laboratório Manual ---------- */

  async function _refreshLabPreview() {
    if (!st.labItems.length) {
      st.labPreview = null;
      return;
    }
    try {
      st.labPreview = await MaestriAPI.fetchJson("/api/maestri/chadex/lab/preview", {
        method: "POST",
        body: {
          ingredients: st.labItems,
          prep_method: st.labPrepMethod || null,
          water_ml: st.labWaterMl || 250,
        },
      });
    } catch (_) {}
  }

  async function toggleLabJar(jarId) {
    const idx = st.labItems.findIndex((x) => x.ingredient_id === jarId);
    if (idx >= 0) {
      st.labItems.splice(idx, 1);
    } else {
      if (st.labItems.length >= 6) {
        MaestriAPI.showToast("Máximo de 6 ingredientes por receita.", "warn");
        return;
      }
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
    if (key === "labPrepMethod" || key === "labWaterMl") {
      await _refreshLabPreview();
      render();
    }
  }

  function clearLab() {
    st.labItems = [];
    st.labPreview = null;
    st.labName = "";
    st.labDesc = "";
    st.labPrepMethod = "";
    render();
  }

  async function saveLabBlend(openTimerAfter = true) {
    if (!st.labItems.length) {
      MaestriAPI.showToast("Selecione ao menos 1 potinho.", "warn");
      return;
    }
    const autoName = st.labItems.map((i) => {
      const j = st.jars.find((x) => x.id === i.ingredient_id);
      return j ? (j.short_name || j.name) : i.ingredient_id;
    }).join(" + ");
    const name = st.labName.trim() || `${autoName} (Lab)`;
    const prev = st.labPreview || {};
    const hasBase = Boolean(prev.has_base);
    const firstBase = hasBase ? st.labItems.find((i) => st.jars.find((j) => j.id === i.ingredient_id && j.can_act_as_base))?.ingredient_id : null;

    try {
      const created = await MaestriAPI.fetchJson("/api/maestri/chadex/custom", {
        method: "POST",
        body: {
          name,
          has_base: hasBase,
          base_id: firstBase || null,
          architecture: hasBase ? "custom_usuario" : "tisana_sem_base",
          ingredients: st.labItems,
          prep_method: st.labPrepMethod || prev.prep_method || null,
          water_ml: st.labWaterMl || 250,
          temp_c: prev.temp_c || 95,
          decoction_sec: prev.decoction_sec || 0,
          steep_sec: prev.steep_sec || 300,
          description: st.labDesc.trim(),
          rarity: hasBase ? "Épico" : "Sem Base",
        },
      });
      MaestriAPI.showToast(`Receita salva: ${created.name} (${created.id})!`, "ok");
      clearLab();
      await load();
      if (openTimerAfter) await openTimerModal(created.id);
    } catch (err) {
      MaestriAPI.showToast(`Erro ao salvar: ${err.message}`, "err");
    }
  }

  /* ---------- Refinamento v1 -> v2, Missões, Paladar & Reposição IA ---------- */

  async function runRefineBlend(blendId) {
    const { esc } = MaestriAPI;
    MaestriAPI.showToast("Diagnosticando receita para criar v2...", "info");
    try {
      const res = await MaestriAPI.fetchJson("/api/maestri/ai/chadex/refine-blend", {
        method: "POST",
        body: { blend_id: blendId },
      });
      st.refineResult = res;
      const d = res.data || {};
      MaestriAPI.openModal({
        title: "🔬 Refinamento Técnico (v1 → v2 • +40 XP)",
        size: "md",
        html: `
          <div class="m-stack" style="gap:10px">
            <div class="m-alert m-alert-info" style="margin:0">
              <span><strong>Diagnóstico:</strong> ${esc(d.diagnosis || "")}</span>
            </div>
            ${(d.changes_summary || []).length ? `
              <div class="m-xs">
                <strong>Ajustes aplicados na v2:</strong>
                <ul style="margin:4px 0 0 16px">${d.changes_summary.map((c) => `<li>${esc(c)}</li>`).join("")}</ul>
              </div>
            ` : ""}
            ${renderAlchemyRecipePreviewCard(d.v2_recipe, "refine", res)}
          </div>
        `,
      });
    } catch (err) {
      MaestriAPI.showToast(`Refinamento IA: ${err.message}`, "err");
    }
  }

  async function runGenerateQuests() {
    st.questsBusy = true;
    render();
    try {
      await MaestriAPI.fetchJson("/api/maestri/ai/chadex/weekly-quests", {
        method: "POST",
        body: { apply_to_db: true },
      });
      MaestriAPI.showToast("3 novas missões semanais geradas!", "ok");
      await load();
    } catch (err) {
      MaestriAPI.showToast(`Missões: ${err.message}`, "err");
    } finally {
      st.questsBusy = false;
      render();
    }
  }

  async function runPalateProfile() {
    st.busyAction = "palate";
    render();
    try {
      st.palateAiResult = await MaestriAPI.fetchJson("/api/maestri/ai/chadex/palate-profile", { method: "POST" });
      MaestriAPI.showToast("Relatório de Paladar + 2 receitas S+ gerados!", "ok");
    } catch (err) {
      MaestriAPI.showToast(`Perfil Paladar: ${err.message}`, "err");
    } finally {
      st.busyAction = "";
      render();
    }
  }

  async function runRestockSuggest() {
    st.busyAction = "restock";
    render();
    try {
      st.restockAiResult = await MaestriAPI.fetchJson("/api/maestri/ai/chadex/restock-suggest", { method: "POST" });
    } catch (err) {
      MaestriAPI.showToast(`Reposição: ${err.message}`, "err");
    } finally {
      st.busyAction = "";
      render();
    }
  }

  /* ---------- Drink, Favorite, Rate (com Quick Tags + Refinamento), Jar CRUD ---------- */

  async function drinkBlend(blendId, opts = null) {
    try {
      const body = { cups: 1 };
      if (typeof opts === "boolean") {
        body.used_decoction = opts;
      } else if (opts && typeof opts === "object") {
        if (opts.usedDecoction !== undefined && opts.usedDecoction !== null) body.used_decoction = Boolean(opts.usedDecoction);
        if (opts.volumeMl) body.volume_ml = Number(opts.volumeMl);
        if (opts.infusionNumber) body.infusion_number = Number(opts.infusionNumber);
        if (opts.prepStyle) body.prep_style = opts.prepStyle;
        if (opts.servedMode) body.served_mode = opts.servedMode;
      }
      await MaestriAPI.fetchJson(`/api/maestri/chadex/blends/${encodeURIComponent(blendId)}/drink`, {
        method: "POST",
        body,
      });
      const msg = (body.infusion_number || 1) >= 2
        ? "♻️ 2ª Infusão registrada (0g debitado do estoque)!"
        : `☕ +1 preparo (${body.volume_ml || 250}ml) registrado e estoque atualizado!`;
      MaestriAPI.showToast(msg, "ok");
      await load();
    } catch (err) {
      MaestriAPI.showToast(`Erro ao registrar xícara: ${err.message}`, "err");
    }
  }

  async function toggleFavorite(blendId, nextFav) {
    try {
      await MaestriAPI.fetchJson(`/api/maestri/chadex/blends/${encodeURIComponent(blendId)}/favorite`, {
        method: "POST",
        body: { is_favorite: Boolean(nextFav) },
      });
      await load();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  async function openRateModal(blendId, opts = {}) {
    const { esc } = MaestriAPI;
    let b = (st.blendsPage.items || []).find((x) => x.id === blendId) || (st.bossItems || []).find((x) => x.id === blendId);
    try {
      const fresh = await MaestriAPI.fetchJson(`/api/maestri/chadex/blends/${encodeURIComponent(blendId)}`);
      b = fresh.blend || fresh || b;
    } catch (_) {}
    if (!b) return;

    const existingTags = new Set(b.quick_tags || []);
    const defaultDec = opts.usedDecoction !== undefined
      ? Boolean(opts.usedDecoction)
      : (b.prep_method === "decoccao_leve" || b.prep_method === "infusao_dupla");
    const defaultVol = Number(opts.volumeMl || 250);
    const defaultInf = Number(opts.infusionNumber || 1);
    const defaultStyle = opts.prepStyle || b.prep_method || "infusao";
    const defaultMode = opts.mode || b.mode || "Quente";
    const defaultLogCup = opts.logCup !== undefined ? Boolean(opts.logCup) : true;

    MaestriAPI.openModal({
      title: `★ Avaliar & Diário Sensorial: ${b.name}`,
      size: "md",
      html: `
        <div class="m-xs" style="margin-bottom:10px">
          ${esc(formatIngredients(b, true))} • ${esc(b.prep_method_label || "Infusão")}
        </div>
        <form id="chadexRateForm">
          <div class="form-grid" style="grid-template-columns:repeat(auto-fit,minmax(125px,1fr))">
            <div class="field">
              <label>Nota Geral (0–10) *</label>
              <input type="number" step="0.5" min="0" max="10" id="rtRating" required value="${b.rating ?? 8.5}" />
            </div>
            <div class="field">
              <label>Aroma (0–10)</label>
              <input type="number" step="0.5" min="0" max="10" id="rtAroma" value="${b.aroma ?? 8}" />
            </div>
            <div class="field">
              <label>Sabor (0–10)</label>
              <input type="number" step="0.5" min="0" max="10" id="rtFlavor" value="${b.flavor ?? 8}" />
            </div>
            <div class="field">
              <label>Saciedade (0–10)</label>
              <input type="number" step="0.5" min="0" max="10" id="rtSatiety" value="${b.satiety ?? 8}" />
            </div>
            <div class="field">
              <label>Volume</label>
              <select id="rtVolume">
                ${[250, 350, 500, 1000].map((v) => `<option value="${v}" ${defaultVol === v ? "selected" : ""}>${v === 1000 ? "1L (1000ml)" : `${v} ml`}</option>`).join("")}
              </select>
            </div>
            <div class="field">
              <label>Passagem</label>
              <select id="rtInfusion">
                <option value="1" ${defaultInf === 1 ? "selected" : ""}>1ª Infusão (normal)</option>
                <option value="2" ${defaultInf >= 2 ? "selected" : ""}>♻️ 2ª Infusão (0g estoque)</option>
              </select>
            </div>
            <div class="field">
              <label>Estilo</label>
              <select id="rtStyle">
                <option value="infusao" ${defaultStyle === "infusao" ? "selected" : ""}>💧 Infusão</option>
                <option value="decoccao_leve" ${defaultStyle === "decoccao_leve" ? "selected" : ""}>🔥 Decocção</option>
                <option value="infusao_dupla" ${defaultStyle === "infusao_dupla" ? "selected" : ""}>🔥💧 Infusão Dupla</option>
                <option value="flash_brew" ${defaultStyle === "flash_brew" ? "selected" : ""}>🧊 Flash Brew</option>
                <option value="cold_brew" ${defaultStyle === "cold_brew" ? "selected" : ""}>❄️ Cold Brew</option>
              </select>
            </div>
            <div class="field">
              <label>Modo Servido</label>
              <select id="rtMode">
                ${["Quente", "Gelado", "Ambos"].map((m) => `<option value="${m}" ${defaultMode === m ? "selected" : ""}>${m}</option>`).join("")}
              </select>
            </div>
          </div>

          <!-- Diário Sensorial Guiado (Sliders 0-10) -->
          <div class="m-sensory-grid">
            ${[
              ["rtBody", "Corpo", 6],
              ["rtSweet", "Doçura", 5],
              ["rtAcid", "Acidez", 4],
              ["rtBitter", "Amargor", 3],
              ["rtBalance", "Equilíbrio", b.balance ?? 8],
            ].map(([id, lbl, defVal]) => `
              <div>
                <div class="m-row-between m-xs">
                  <span>${lbl}</span>
                  <strong class="m-num" id="${id}Val">${defVal}</strong>
                </div>
                <input type="range" id="${id}" min="0" max="10" step="0.5" value="${defVal}" style="width:100%"
                  oninput="document.getElementById('${id}Val').textContent=this.value" />
              </div>
            `).join("")}
          </div>

          <div style="margin-top:10px">
            <label class="m-xs" style="display:block;margin-bottom:5px"><strong>Tags Rápidas (1 toque — alimentam a IA no refinamento v2):</strong></label>
            <div class="m-row" style="gap:5px;flex-wrap:wrap">
              ${QUICK_TAGS.map((tg) => `
                <label class="m-tag-chip">
                  <input type="checkbox" name="rtTag" value="${esc(tg)}" ${existingTags.has(tg) ? "checked" : ""} />
                  <span>${esc(tg)}</span>
                </label>
              `).join("")}
            </div>
          </div>

          <div class="m-row" style="gap:14px;margin-top:10px;flex-wrap:wrap">
            <label class="m-row" style="cursor:pointer">
              <input type="checkbox" id="rtLogCup" ${defaultLogCup ? "checked" : ""} style="width:16px;height:16px;accent-color:var(--green)" />
              <span class="m-xs">+1 preparo (debita conforme volume/passagem)</span>
            </label>
            <label class="m-row" style="cursor:pointer">
              <input type="checkbox" id="rtDecoction" ${defaultDec ? "checked" : ""} style="width:16px;height:16px;accent-color:var(--m-gold)" />
              <span class="m-xs">🔥 Usou decocção</span>
            </label>
            <label class="m-row" style="cursor:pointer">
              <input type="checkbox" id="rtFav" ${b.is_favorite ? "checked" : ""} style="width:16px;height:16px;accent-color:var(--m-gold)" />
              <span class="m-xs">⭐ Favoritar</span>
            </label>
          </div>

          <div class="field full" style="margin-top:10px">
            <label>Notas de Degustação</label>
            <textarea class="m-textarea" id="rtNotes" placeholder="O que ajustar na próxima versão?">${esc(b.notes || "")}</textarea>
          </div>

          <div class="m-row-between" style="margin-top:14px">
            <button type="button" class="small btn-ai" onclick="MaestriAPI.closeModal(); MaestriChadex.runRefineBlend('${esc(blendId)}')">
              🔬 Melhorar c/ IA (Criar v2)
            </button>
            <div class="m-row" style="gap:6px">
              <button type="button" onclick="MaestriAPI.closeModal()">Cancelar</button>
              <button type="submit" class="primary">Salvar Degustação</button>
            </div>
          </div>
        </form>
      `,
      onMount(body, close) {
        body.querySelector("#chadexRateForm").addEventListener("submit", async (ev) => {
          ev.preventDefault();
          const quickTags = Array.from(body.querySelectorAll('input[name="rtTag"]:checked')).map((el) => el.value);
          const payload = {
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
            is_favorite: body.querySelector("#rtFav").checked,
            log_cup: body.querySelector("#rtLogCup").checked,
          };
          try {
            const res = await MaestriAPI.fetchJson(`/api/maestri/chadex/blends/${encodeURIComponent(blendId)}/rate`, {
              method: "POST",
              body: payload,
            });
            close();
            let msg = `Avaliação salva! Rank ${res.blend?.rank || "-"}`;
            if (res.xp_delta > 0) msg += ` • +${res.xp_delta} XP`;
            if (res.refinement_bonus_awarded > 0) msg += ` • +40 XP Refinamento!`;
            if ((res.newly_unlocked_badges || []).length) {
              msg += ` • 🏅 Nova badge: ${res.newly_unlocked_badges.map((x) => x.name).join(", ")}`;
            }
            MaestriAPI.showToast(msg, "ok");
            await load();
          } catch (err) {
            MaestriAPI.showToast(err.message, "err");
          }
        });
      },
    });
  }

  function openJarModal(jarId = null) {
    const { esc } = MaestriAPI;
    const j = jarId ? st.jars.find((x) => x.id === jarId) : null;
    MaestriAPI.openModal({
      title: j ? `Editar Potinho: ${j.name}` : "Novo Potinho do Bar de Chás",
      size: "sm",
      html: `
        <form id="chadexJarForm">
          <div class="form-grid">
            <div class="field full">
              <label>Nome *</label>
              <input type="text" id="jrName" required value="${esc(j?.name || "")}" placeholder="Ex.: Maçã Desidratada" />
            </div>
            <div class="field">
              <label>Grupo</label>
              <select id="jrGroup">
                ${["Base", "Flor/Base", "Flor", "Fruta", "Especiaria"].map((g) => `<option value="${g}" ${(j?.group_type || "Especiaria") === g ? "selected" : ""}>${g}</option>`).join("")}
              </select>
            </div>
            <div class="field">
              <label>Cafeína</label>
              <select id="jrCaf">
                ${["Zero", "Baixa", "Média", "Alta"].map((c) => `<option value="${c}" ${(j?.caffeine || "Zero") === c ? "selected" : ""}>${c}</option>`).join("")}
              </select>
            </div>
            <div class="field">
              <label>Comprado (g)</label>
              <input type="number" step="1" min="0" id="jrBought" required value="${j?.bought_g ?? 50}" />
            </div>
            <div class="field">
              <label>Consumido (g)</label>
              <input type="number" step="0.5" min="0" id="jrConsumed" required value="${j?.consumed_g ?? 0}" />
            </div>
            <div class="field">
              <label>Preço / kg (R$)</label>
              <input type="number" step="0.1" min="0" id="jrPrice" required value="${j?.price_per_kg ?? 99.9}" />
            </div>
            <div class="field">
              <label>Alerta Estoque (g)</label>
              <input type="number" step="1" min="1" id="jrAlert" value="${j?.low_stock_alert_g ?? 10}" />
            </div>
            <div class="field">
              <label>Dose c/ Base (g)</label>
              <input type="number" step="0.05" min="0.05" id="jrDose" required value="${j?.dose_g ?? 0.5}" />
            </div>
            <div class="field">
              <label>Dose Sem Base (g)</label>
              <input type="number" step="0.05" min="0.05" id="jrDoseBF" value="${j?.dose_base_free_g ?? ""}" placeholder="Opcional" />
            </div>
            <div class="field">
              <label>Decocção Sem Base?</label>
              <select id="jrDec">
                <option value="nao" ${(j?.decoction_mode || "nao") === "nao" ? "selected" : ""}>Não</option>
                <option value="opcional" ${j?.decoction_mode === "opcional" ? "selected" : ""}>Opcional</option>
                <option value="sim" ${j?.decoction_mode === "sim" ? "selected" : ""}>Sim (Ferver)</option>
              </select>
            </div>
            <div class="field">
              <label>Temp. água (°C)</label>
              <input type="number" min="60" max="100" id="jrTemp" value="${j?.temp_c ?? 95}" />
            </div>
            <div class="field">
              <label>Lote (Opcional)</label>
              <input type="text" id="jrLot" value="${esc(j?.lot_code || "")}" placeholder="Ex.: CG-1226" />
            </div>
            <div class="field">
              <label>Validade (Opcional)</label>
              <input type="date" id="jrExp" value="${esc(j?.expires_at || "")}" />
            </div>
          </div>
          <div class="m-row" style="justify-content:flex-end;margin-top:14px">
            <button type="button" onclick="MaestriAPI.closeModal()">Cancelar</button>
            <button type="submit" class="primary">Salvar Potinho</button>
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
            if (j) {
              await MaestriAPI.fetchJson(`/api/maestri/chadex/jars/${encodeURIComponent(j.id)}`, { method: "PUT", body: payload });
            } else {
              await MaestriAPI.fetchJson("/api/maestri/chadex/jars", { method: "POST", body: payload });
            }
            close();
            MaestriAPI.showToast("Potinho salvo!", "ok");
            await load();
          } catch (err) {
            MaestriAPI.showToast(err.message, "err");
          }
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
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  async function deleteCustomBlend(blendId) {
    if (!confirm("Remover este blend customizado?")) return;
    try {
      await MaestriAPI.fetchJson(`/api/maestri/chadex/custom/${encodeURIComponent(blendId)}`, { method: "DELETE" });
      MaestriAPI.showToast("Blend removido.", "ok");
      await load();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  /* ---------- REVISÃO TÉCNICA IA & EDIÇÃO DE CHÁS NO ÁLBUM ---------- */

  let _lastReviewData = null;

  async function runReviewBlend(blendId) {
    const { esc } = MaestriAPI;
    MaestriAPI.showToast("Revisando chá e especificações de preparo com Quíron AI...", "info");
    try {
      const res = await MaestriAPI.fetchJson("/api/maestri/ai/chadex/review-blend", {
        method: "POST",
        body: { blend_id: blendId },
      });
      const d = res.data || {};
      _lastReviewData = d;
      const decMin = Math.round((d.suggested_decoction_sec || 0) / 60);
      const steepMin = Math.max(1, Math.round((d.suggested_steep_sec || 300) / 60));

      MaestriAPI.openModal({
        title: `📖 Revisão & Preparo: ${d.blend_name || blendId}`,
        size: "md",
        html: `
          <div class="m-stack" style="gap:10px">
            <div class="m-alert m-alert-info" style="margin:0">
              <span>${esc(d.review_summary || "")}</span>
            </div>
            <div class="m-xs" style="color:#cbd5e1;line-height:1.45">
              <strong>Harmonia:</strong> ${esc(d.harmony_verdict || "")}<br/>
              <strong>Dieta &amp; Horário:</strong> ${esc(d.diet_and_timing_note || "")}<br/>
              <strong>Especificação recomendada:</strong> ${esc(d.suggested_prep_method || "infusao")} • ${d.suggested_temp_c || 95}°C${decMin > 0 ? ` • Ferver ${decMin} min` : ""} • Abafar ${steepMin} min
            </div>
            <div class="m-card-tight">
              <strong class="m-xs">📋 Passo a Passo de Preparo:</strong>
              <ul class="m-xs" style="margin:5px 0 0 16px;color:#e2e8f0">
                ${(d.prep_steps || []).map((s) => `<li>${esc(s)}</li>`).join("")}
              </ul>
            </div>
            <div class="m-card-tight" style="border-color:rgba(56,189,248,0.35)">
              <strong class="m-xs">💡 Dicas Técnicas de Preparo:</strong>
              <ul class="m-xs" style="margin:5px 0 0 16px;color:#bae6fd">
                ${(d.practical_tips || []).map((t) => `<li>${esc(t)}</li>`).join("")}
              </ul>
            </div>
            <div class="m-row-between" style="flex-wrap:wrap;gap:6px">
              <button type="button" class="small" onclick="MaestriChadex.openChatToEditBlend('${esc(blendId)}')">💬 Editar via Chat Quíron</button>
              <div class="m-row" style="gap:6px">
                <button type="button" class="small" onclick="MaestriAPI.closeModal(); MaestriChadex.openTimerModal('${esc(blendId)}')">⏱️ Abrir Timer</button>
                <button type="button" class="small primary" onclick="MaestriChadex.applyReviewTipsToAlbum()">💾 Salvar Dicas &amp; Preparo no Álbum</button>
              </div>
            </div>
          </div>
        `,
      });
    } catch (err) {
      MaestriAPI.showToast(`Revisão IA: ${err.message}`, "err");
    }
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
      MaestriAPI.showToast(`Dicas e preparo salvos em ${d.blend_name || d.blend_id}!`, "ok");
      await load();
    } catch (err) {
      MaestriAPI.showToast(`Erro ao salvar dicas: ${err.message}`, "err");
    }
  }

  function openChatToEditBlend(blendId) {
    MaestriAPI.closeModal();
    const prompt = `Revise o chá ${blendId} do meu álbum, me dê dicas técnicas de preparo e, se precisar ajustar gramas/temperatura/método, edite direto no álbum usando update_tea_blend.`;
    if (window.MaestriFab) {
      window.MaestriFab.open({ mode: "chadex", prompt });
    } else {
      MaestriAPI.switchTab("copilot");
    }
  }

  async function openEditBlendModal(blendId) {
    const { esc } = MaestriAPI;
    let b = null;
    try {
      b = await MaestriAPI.fetchJson(`/api/maestri/chadex/blends/${encodeURIComponent(blendId)}`);
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
      return;
    }
    const isEditableFull = Boolean(b.is_boss || b.is_custom);
    MaestriAPI.openModal({
      title: `✎ Editar no Álbum: ${b.name} (${b.id})`,
      size: "sm",
      html: `
        <form id="editBlendForm">
          <div class="form-grid">
            ${isEditableFull ? `
              <div class="field full">
                <label>Nome do Blend *</label>
                <input type="text" id="ebName" required value="${esc(b.name)}" />
              </div>
              <div class="field">
                <label>Método de Preparo</label>
                <select id="ebMethod">
                  <option value="infusao" ${b.prep_method === "infusao" ? "selected" : ""}>💧 Infusão</option>
                  <option value="decoccao_leve" ${b.prep_method === "decoccao_leve" ? "selected" : ""}>🔥 Decocção Leve</option>
                  <option value="infusao_dupla" ${b.prep_method === "infusao_dupla" ? "selected" : ""}>🔥💧 Infusão Dupla</option>
                  <option value="cold_brew" ${b.prep_method === "cold_brew" ? "selected" : ""}>🧊 Cold Brew</option>
                </select>
              </div>
              <div class="field">
                <label>Água (ml)</label>
                <input type="number" min="100" max="1000" step="50" id="ebWater" value="${b.water_ml || 250}" />
              </div>
              <div class="field">
                <label>Temperatura (°C)</label>
                <input type="number" min="50" max="100" id="ebTemp" value="${b.temp_c || 95}" />
              </div>
              <div class="field">
                <label>Decocção (seg)</label>
                <input type="number" min="0" max="1200" step="30" id="ebDec" value="${b.decoction_sec || 0}" />
              </div>
              <div class="field">
                <label>Abafamento (seg)</label>
                <input type="number" min="30" max="36000" step="30" id="ebSteep" value="${b.steep_sec || 300}" />
              </div>
              <div class="field full">
                <label>Descrição</label>
                <textarea class="m-textarea" id="ebDesc">${esc(b.description || "")}</textarea>
              </div>
            ` : `
              <div class="field full">
                <div class="m-xs" style="color:var(--muted)">Card oficial do catálogo (${esc(b.id)}). Você pode salvar dicas de preparo personalizadas e notas diretamente neste card.</div>
              </div>
            `}
            <div class="field full">
              <label>💡 Dicas &amp; Especificações de Preparo</label>
              <textarea class="m-textarea" id="ebTips" placeholder="Ex.: Esmagar o cardamomo, ferver 4 min tampado, desligar e abafar...">${esc(b.prep_tips || "")}</textarea>
            </div>
          </div>
          <div class="m-row" style="justify-content:flex-end;margin-top:14px;gap:6px">
            <button type="button" onclick="MaestriAPI.closeModal()">Cancelar</button>
            <button type="submit" class="primary">Salvar no Álbum</button>
          </div>
        </form>
      `,
      onMount(body, close) {
        body.querySelector("#editBlendForm").addEventListener("submit", async (ev) => {
          ev.preventDefault();
          const payload = {
            prep_tips: body.querySelector("#ebTips").value.trim(),
          };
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
            await MaestriAPI.fetchJson(`/api/maestri/chadex/blends/${encodeURIComponent(blendId)}`, {
              method: "PUT",
              body: payload,
            });
            close();
            MaestriAPI.showToast("Alterações salvas no álbum!", "ok");
            await load();
          } catch (err) {
            MaestriAPI.showToast(err.message, "err");
          }
        });
      },
    });
  }

  /* ---------- CHÁDEX 3.0: SOMMELIER, WHEEL, MOOD, COLEÇÃO, COMPARADOR & REPOSIÇÃO ---------- */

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
      MaestriAPI.showToast(`Sommelier IA: ${err.message}`, "err");
    } finally {
      st.busyAction = "";
      render();
    }
  }

  function toggleWheelPanel() {
    st.showWheel = !st.showWheel;
    render();
  }

  async function toggleFlavorFamily(famId) {
    st.filters.flavor_family = st.filters.flavor_family === famId ? "" : famId;
    st.filters.offset = 0;
    await fetchBlends();
    render();
  }

  async function jumpToFlavorFamily(famId) {
    st.subtab = "album";
    st.filters.flavor_family = famId;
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

  function setViewMode(mode) {
    st.viewMode = mode === "collector" ? "collector" : "standard";
    render();
  }

  function toggleCompare(blendId) {
    const idx = st.compareIds.indexOf(blendId);
    if (idx >= 0) {
      st.compareIds.splice(idx, 1);
    } else {
      if (st.compareIds.length >= 3) {
        MaestriAPI.showToast("Máximo de 3 blends no comparador simultâneo.", "warn");
        return;
      }
      st.compareIds.push(blendId);
    }
    render();
  }

  function clearCompare() {
    st.compareIds = [];
    render();
  }

  async function openCompareModal() {
    if (st.compareIds.length < 2) {
      MaestriAPI.showToast("Selecione 2 ou 3 blends para comparar.", "warn");
      return;
    }
    const { esc, fmt, rankBadgeHtml, starsHtml } = MaestriAPI;
    try {
      const res = await MaestriAPI.fetchJson("/api/maestri/chadex/compare", {
        method: "POST",
        body: { blend_ids: st.compareIds },
      });
      const list = res.blends || [];
      MaestriAPI.openModal({
        title: `⚖️ Comparador Lado a Lado (${list.length} blends)`,
        size: "lg",
        html: `
          <div class="table-wrap">
            <table class="m-table-compact">
              <thead>
                <tr>
                  <th>Critério</th>
                  ${list.map((b) => `<th>${esc(b.name)}<div class="m-xs mono">${esc(b.id)}</div></th>`).join("")}
                </tr>
              </thead>
              <tbody>
                <tr><td><strong>Arquitetura</strong></td>${list.map((b) => `<td>${b.has_base ? "🌿 Com Base" : "🧪 Sem Base"} • ${esc(b.rarity)}</td>`).join("")}</tr>
                <tr><td><strong>Ingredientes</strong></td>${list.map((b) => `<td class="wrap m-xs">${esc(formatIngredients(b, true))}</td>`).join("")}</tr>
                <tr><td><strong>Preparo</strong></td>${list.map((b) => `<td>${esc(b.prep_method_label)} (${b.temp_c}°C)</td>`).join("")}</tr>
                <tr><td><strong>Cafeína</strong></td>${list.map((b) => `<td>${esc(b.caffeine)}</td>`).join("")}</tr>
                <tr><td><strong>Custo / Xícara</strong></td>${list.map((b) => `<td class="m-num"><strong>${fmt.currency(b.cost_per_cup)}</strong> (${fmt.num(b.total_grams, 1)}g)</td>`).join("")}</tr>
                <tr><td><strong>Afinidade</strong></td>${list.map((b) => `<td>${starsHtml(b.sommelier_affinity ?? 3)}</td>`).join("")}</tr>
                <tr><td><strong>Nota / Rank</strong></td>${list.map((b) => `<td>${b.rating !== null && b.rating !== undefined ? `${rankBadgeHtml(b.rating)} <strong>${fmt.num(b.rating, 1)}</strong>` : "Bloqueado"}</td>`).join("")}</tr>
                <tr><td><strong>Sensorial (C/D/A/Am)</strong></td>${list.map((b) => {
                  const s = b.sensory_averages || {};
                  return `<td class="m-xs m-num">Corpo ${s.body_score ?? "-"} • Doce ${s.sweetness_score ?? "-"} • Ácid ${s.acidity_score ?? "-"} • Amarg ${s.bitterness_score ?? "-"}</td>`;
                }).join("")}</tr>
                <tr><td><strong>Ação</strong></td>${list.map((b) => `<td><button type="button" class="small primary" onclick="MaestriAPI.closeModal(); MaestriChadex.openTimerModal('${esc(b.id)}')">⏱️ Preparar</button></td>`).join("")}</tr>
              </tbody>
            </table>
          </div>
        `,
      });
    } catch (err) {
      MaestriAPI.showToast(`Comparador: ${err.message}`, "err");
    }
  }

  function openRestockModal(jarId) {
    const { esc } = MaestriAPI;
    const j = st.jars.find((x) => x.id === jarId);
    if (!j) return;
    MaestriAPI.openModal({
      title: `➕ Repor Estoque: ${j.name}`,
      size: "sm",
      html: `
        <form id="restockJarForm">
          <div class="form-grid">
            <div class="field">
              <label>Gramas Compradas (+) *</label>
              <input type="number" step="5" min="1" id="rsGrams" required value="50" />
            </div>
            <div class="field">
              <label>Novo Preço / kg (R$)</label>
              <input type="number" step="0.1" min="0" id="rsPrice" required value="${j.price_per_kg ?? 99.9}" />
            </div>
            <div class="field">
              <label>Lote (Opcional)</label>
              <input type="text" id="rsLot" value="${esc(j.lot_code || "")}" placeholder="Ex.: CG-0127" />
            </div>
            <div class="field">
              <label>Validade (Opcional)</label>
              <input type="date" id="rsExp" value="${esc(j.expires_at || "")}" />
            </div>
            <div class="field full">
              <label>Observação</label>
              <input type="text" id="rsNotes" placeholder="Ex.: Casa do Grão" />
            </div>
          </div>
          <div class="m-row" style="justify-content:flex-end;margin-top:14px;gap:6px">
            <button type="button" onclick="MaestriAPI.closeModal()">Cancelar</button>
            <button type="submit" class="btn-ok">Registrar Reposição</button>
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
                notes: body.querySelector("#rsNotes").value.trim(),
              },
            });
            close();
            MaestriAPI.showToast(`+${res.grams_added}g adicionados em ${j.name} (R$ ${res.total_cost_brl})!`, "ok");
            MaestriAPI.markAllStale("chadex");
            await load();
          } catch (err) {
            MaestriAPI.showToast(err.message, "err");
          }
        });
      },
    });
  }

  window.addEventListener("maestri:ai-status", () => {
    if (MaestriAPI.state.activeTab === "chadex") render();
  });

  window.MaestriChadex = {
    load,
    switchSubtab,
    openNightHungerShortcut,
    onSearchInput,
    setFilter,
    goPage,
    setWeather,
    runProactiveSommelierAi,
    toggleWheelPanel,
    toggleFlavorFamily,
    jumpToFlavorFamily,
    toggleMoodFilter,
    setViewMode,
    toggleCompare,
    clearCompare,
    openCompareModal,
    openRestockModal,
    setTimerOption,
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
