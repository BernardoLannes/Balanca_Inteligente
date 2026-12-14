/* ==========================================================================
   Módulo 4: ChaDex — Álbum (1.045 Blends), Estoque do Bar (19 Potinhos),
   Ranking & Conquistas (7 Reinos + 12 Badges), Roleta e Boss/Custom
   ========================================================================== */
(function () {
  "use strict";

  const st = {
    subtab: "album",
    overview: null,
    jars: [],
    blendsPage: { total: 0, items: [] },
    bossItems: [],
    filters: {
      q: "",
      base_id: "",
      rarity: "",
      caffeine: "",
      status: "",
      only_in_stock: false,
      limit: 60,
      offset: 0,
    },
    rouletteGoal: "",
    rouletteBlend: null,
    aiSuggestResult: null,
    aiBossResult: null,
    searchDebounce: null,
  };

  function container() {
    return document.getElementById("view-chadex");
  }

  async function load() {
    const el = container();
    if (!el) return;
    if (!st.overview) {
      el.innerHTML = `<div class="m-card m-loading">Carregando ChaDex, estoque do bar e conquistas...</div>`;
    }
    try {
      const [ov, jars] = await Promise.all([
        MaestriAPI.fetchJson("/api/maestri/chadex/overview"),
        MaestriAPI.fetchJson("/api/maestri/chadex/jars"),
      ]);
      st.overview = ov;
      st.jars = Array.isArray(jars) ? jars : (jars.items || jars.jars || []);
      await fetchBlends();
      if (st.subtab === "boss") await fetchBossBlends();
      render();
    } catch (err) {
      el.innerHTML = `<div class="m-card"><div class="m-alert m-alert-danger">Erro ao carregar ChaDex: ${MaestriAPI.esc(err.message)}</div></div>`;
    }
  }

  async function fetchBlends() {
    const qs = new URLSearchParams();
    if (st.filters.q.trim()) qs.set("q", st.filters.q.trim());
    if (st.filters.base_id) qs.set("base_id", st.filters.base_id);
    if (st.filters.rarity) qs.set("rarity", st.filters.rarity);
    if (st.filters.caffeine) qs.set("caffeine", st.filters.caffeine);
    if (st.filters.status) qs.set("status", st.filters.status);
    if (st.filters.only_in_stock) qs.set("only_in_stock", "true");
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

  function render() {
    const el = container();
    if (!el || !st.overview) return;
    const { esc, fmt } = MaestriAPI;

    const prof = st.overview.profile || {};
    const xpTotal = Number(prof.xp_total || 0);
    const nextXp = Number(prof.next_level_xp || Math.max(100, xpTotal + 100));
    const xpPct = Math.min(100, Math.round((xpTotal / Math.max(1, nextXp)) * 100));
    const cutoffActive = Boolean(st.overview.caffeine_cutoff_active);
    const curHour = st.overview.current_hour;

    const tabs = [
      { id: "album", label: `🍵 Álbum (${prof.total_catalog || 1045} Blends)` },
      { id: "jars", label: `🫙 Estoque do Bar (${st.jars.length} Potinhos)` },
      { id: "ranking", label: "🏆 Ranking & Conquistas" },
      { id: "boss", label: "👑 Boss & Custom" },
    ];

    let body = "";
    if (st.subtab === "album") body = renderAlbumTab();
    else if (st.subtab === "jars") body = renderJarsTab();
    else if (st.subtab === "ranking") body = renderRankingTab();
    else body = renderBossTab();

    el.innerHTML = `
      <div class="m-stack">
        <!-- Cabeçalho Gamificado -->
        <div class="m-chadex-hero">
          <div class="m-row-between" style="margin-bottom:10px">
            <div>
              <div class="m-row">
                <span class="m-badge purple">Nível ${prof.level ?? 1}</span>
                <strong style="font-size:1.08rem">${esc(prof.title || "Aprendiz de Infusões")}</strong>
              </div>
              <div class="m-xs" style="margin-top:3px">
                XP: <strong class="m-num">${fmt.int(xpTotal)}</strong> / ${fmt.int(nextXp)} •
                Desbloqueados: <strong class="m-num">${prof.unlocked_count ?? 0}/${prof.total_catalog ?? 1045}</strong> •
                Boss: <strong class="m-num">${prof.boss_unlocked ?? 0}</strong> •
                Xícaras: <strong class="m-num">${prof.cups_total ?? 0}</strong>
              </div>
            </div>
            <div class="m-row">
              ${cutoffActive
                ? `<span class="m-badge warn">🌙 Corte Cafeína Ativo (${curHour ?? 16}h+ • Prefira Zero Cafeína)</span>`
                : `<span class="m-badge ok">☀️ Cafeína Liberada (corte após 16h)</span>`
              }
            </div>
          </div>
          <div class="m-progress tall">
            <div class="m-progress-bar xp" style="width:${xpPct}%"></div>
          </div>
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

  /* ---------- SUB-ABA 1: ÁLBUM (1.045 BLENDS) ---------- */

  function renderAlbumTab() {
    const { esc, fmt, aiBtnAttrs, renderAiResultHtml } = MaestriAPI;
    const bases = st.jars.filter((j) => String(j.group_type || "").toLowerCase().includes("base"));
    const items = st.blendsPage.items || [];
    const total = st.blendsPage.total || 0;
    const pageNum = Math.floor(st.filters.offset / st.filters.limit) + 1;
    const totalPages = Math.max(1, Math.ceil(total / st.filters.limit));

    return `
      <!-- Roleta & Sommelier IA -->
      <div class="m-card">
        <div class="m-row-between">
          <div class="m-row">
            <select id="chadexGoalSel" class="inline-select" onchange="MaestriChadex.setRouletteGoal(this.value)">
              <option value="" ${st.rouletteGoal === "" ? "selected" : ""}>Qualquer objetivo</option>
              <option value="foco" ${st.rouletteGoal === "foco" ? "selected" : ""}>⚡ Foco / Energia</option>
              <option value="fome_noturna" ${st.rouletteGoal === "fome_noturna" ? "selected" : ""}>🌙 Fome Noturna (Zero Caf.)</option>
              <option value="relaxar" ${st.rouletteGoal === "relaxar" ? "selected" : ""}>🧘 Relaxar / Sono</option>
              <option value="gelado" ${st.rouletteGoal === "gelado" ? "selected" : ""}>🧊 Refrescante / Gelado</option>
              <option value="digestivo" ${st.rouletteGoal === "digestivo" ? "selected" : ""}>🌿 Digestivo</option>
            </select>
            <button type="button" class="primary small" onclick="MaestriChadex.spinRoulette()">🎲 Roleta Desafio do Dia</button>
            <button type="button" class="btn-ai small" ${aiBtnAttrs("Sugerir Blend Agora")} onclick="MaestriChadex.runAiSuggest()">✨ IA Sugerir Blend Agora</button>
          </div>
          <span class="m-xs">Exibindo ${items.length} de ${fmt.int(total)} blends filtrados</span>
        </div>

        ${st.rouletteBlend ? `
          <div class="m-alert m-alert-info" style="margin-top:10px">
            <div>
              <strong>🎲 Desafio Sorteado: ${esc(st.rouletteBlend.name)}</strong>
              <span class="m-rarity ${MaestriAPI.rarityClass(st.rouletteBlend.rarity)}" style="margin-left:6px">${esc(st.rouletteBlend.rarity)}</span>
              <div class="m-xs" style="margin-top:3px">
                Ingredientes: ${esc(formatIngredients(st.rouletteBlend))} • Custo: ${fmt.currency(st.rouletteBlend.cost_per_cup)} • Cafeína: ${esc(st.rouletteBlend.caffeine)}
              </div>
            </div>
            <div class="m-row" style="gap:5px">
              <button type="button" class="small btn-ok" onclick="MaestriChadex.drinkBlend('${esc(st.rouletteBlend.id)}')">☕ +1 Xícara</button>
              <button type="button" class="small primary" onclick="MaestriChadex.openRateModal('${esc(st.rouletteBlend.id)}')">★ Avaliar</button>
            </div>
          </div>
        ` : ""}

        ${st.aiSuggestResult ? `<div style="margin-top:10px">${renderAiResultHtml("Sommelier IA — Blends Recomendados", st.aiSuggestResult)}</div>` : ""}
      </div>

      <!-- Filtros do Álbum -->
      <div class="m-card">
        <div class="m-filter-bar" style="margin-bottom:0">
          <input type="search" placeholder="Buscar blend ou ingrediente..." value="${esc(st.filters.q)}"
            oninput="MaestriChadex.onSearchInput(this.value)" />
          <select onchange="MaestriChadex.setFilter('base_id', this.value)">
            <option value="">Todos os 7 Reinos (Bases)</option>
            ${bases.map((b) => `<option value="${esc(b.id)}" ${st.filters.base_id === b.id ? "selected" : ""}>${esc(b.name)}</option>`).join("")}
          </select>
          <select onchange="MaestriChadex.setFilter('rarity', this.value)">
            <option value="">Todas Raridades</option>
            ${["Comum", "Incomum", "Raro", "Épico", "Lendário"].map((r) => `<option value="${r}" ${st.filters.rarity === r ? "selected" : ""}>${r}</option>`).join("")}
          </select>
          <select onchange="MaestriChadex.setFilter('caffeine', this.value)">
            <option value="">Toda Cafeína</option>
            ${["Zero", "Baixa", "Média", "Alta"].map((c) => `<option value="${c}" ${st.filters.caffeine === c ? "selected" : ""}>Cafeína: ${c}</option>`).join("")}
          </select>
          <select onchange="MaestriChadex.setFilter('status', this.value)">
            <option value="">Todos Status</option>
            <option value="unlocked" ${st.filters.status === "unlocked" ? "selected" : ""}>Desbloqueados</option>
            <option value="locked" ${st.filters.status === "locked" ? "selected" : ""}>Bloqueados</option>
          </select>
          <label class="toggle-label">
            <input type="checkbox" ${st.filters.only_in_stock ? "checked" : ""} onchange="MaestriChadex.setFilter('only_in_stock', this.checked)" />
            Somente em estoque
          </label>
        </div>
      </div>

      <!-- Grid de Blends -->
      <div class="m-grid-auto">
        ${items.length ? items.map((b) => renderBlendCard(b)).join("") : `<div class="m-card empty-state" style="grid-column:1/-1">Nenhum blend encontrado com estes filtros.</div>`}
      </div>

      <!-- Paginação -->
      <div class="m-pagination">
        <button type="button" class="small" ${pageNum <= 1 ? "disabled" : ""} onclick="MaestriChadex.goPage(${pageNum - 1})">← Anterior</button>
        <span class="m-xs m-num">Página <strong>${pageNum}</strong> de ${totalPages} (${fmt.int(total)} blends)</span>
        <button type="button" class="small" ${pageNum >= totalPages ? "disabled" : ""} onclick="MaestriChadex.goPage(${pageNum + 1})">Próxima →</button>
      </div>
    `;
  }

  function formatIngredients(b) {
    if (Array.isArray(b.ingredient_names) && b.ingredient_names.length) return b.ingredient_names.join(" + ");
    if (Array.isArray(b.ingredients) && b.ingredients.length) {
      return b.ingredients.map((x) => (typeof x === "string" ? x : (x.name || x.id))).join(" + ");
    }
    if (Array.isArray(b.ingredient_ids) && b.ingredient_ids.length) {
      return b.ingredient_ids.map((id) => {
        const j = st.jars.find((jar) => jar.id === id);
        return j ? j.name : id;
      }).join(" + ");
    }
    return b.description || "--";
  }

  function renderBlendCard(b, allowDeleteCustom = false) {
    const { esc, fmt, rarityClass, rankBadgeHtml, starsHtml } = MaestriAPI;
    const unlocked = Boolean(b.unlocked || b.unlocked_at || (b.times_drunk && b.times_drunk > 0) || b.rating !== null && b.rating !== undefined);
    const inStock = b.in_stock !== false;
    const isBoss = Boolean(b.is_boss || String(b.id || "").startsWith("BOSS"));
    const caffCls = b.caffeine === "Zero" ? "ok" : b.caffeine === "Alta" ? "err" : "warn";

    return `
      <div class="m-blend-card ${unlocked ? "unlocked" : ""} ${isBoss ? "boss" : ""} ${!inStock ? "out-of-stock" : ""}">
        <div>
          <div class="m-row-between" style="margin-bottom:5px">
            <div class="m-row" style="gap:5px">
              <span class="m-rarity ${rarityClass(b.rarity)}">${esc(b.rarity || "Comum")}</span>
              ${b.rating !== null && b.rating !== undefined ? rankBadgeHtml(b.rating) : ""}
            </div>
            <span class="m-badge ${caffCls}">Caf: ${esc(b.caffeine || "Zero")}</span>
          </div>

          <div style="font-weight:700;font-size:0.9rem;line-height:1.25">${esc(b.name)}</div>
          <div class="m-xs" style="margin-top:3px;line-height:1.35">${esc(formatIngredients(b))}</div>
          ${b.description ? `<div class="m-xs" style="margin-top:4px;color:#cbd5e1">${esc(b.description)}</div>` : ""}
        </div>

        <div>
          <div class="m-row-between" style="margin:6px 0">
            <div>${starsHtml(b.affinity ?? b.affinity_stars ?? 3)}</div>
            <div class="m-xs m-num">
              ${fmt.currency(b.cost_per_cup)}/xíc • ${esc(b.ideal_shift || b.shift || "Qualquer")}
            </div>
          </div>

          <div class="m-row-between" style="margin-bottom:6px">
            <span class="m-xs">
              ${b.temp_c ? `${b.temp_c}°C • ${b.steep_min || 5}m` : ""}
              ${b.times_drunk ? ` • ☕ ${b.times_drunk}x` : ""}
              ${b.rating !== null && b.rating !== undefined ? ` • Nota ${fmt.num(b.rating, 1)}` : ""}
            </span>
            ${!inStock ? `<span class="m-badge err">Sem estoque</span>` : (unlocked ? `<span class="m-badge ok">✓ Desbl.</span>` : `<span class="m-badge">Bloq.</span>`)}
          </div>

          <div class="m-row" style="gap:5px">
            <button type="button" class="small btn-ok" style="flex:1;justify-content:center" ${!inStock ? "disabled" : ""}
              onclick="MaestriChadex.drinkBlend('${esc(b.id)}')">☕ +1 Xícara</button>
            <button type="button" class="small primary" style="flex:1;justify-content:center"
              onclick="MaestriChadex.openRateModal('${esc(b.id)}')">★ Avaliar</button>
            ${allowDeleteCustom && !b.is_boss ? `<button type="button" class="small danger" onclick="MaestriChadex.deleteCustomBlend('${esc(b.id)}')">🗑️</button>` : ""}
          </div>
        </div>
      </div>
    `;
  }

  /* ---------- SUB-ABA 2: ESTOQUE DO BAR (19 POTINHOS) ---------- */

  function renderJarsTab() {
    const { esc, fmt, aiBtnAttrs } = MaestriAPI;
    return `
      <div class="m-card">
        <div class="m-card-head">
          <div>
            <h2>🫙 Estoque do Bar de Chás (${st.jars.length} potinhos)</h2>
            <div class="m-muted">Cada "+1 Xícara" reduz automaticamente a dose de cada potinho usado no blend.</div>
          </div>
          <div class="m-row">
            <button type="button" class="small btn-ai" ${aiBtnAttrs("Importar Nota Fiscal")} onclick="MaestriCopilot && MaestriCopilot.openReceiptModal({ source: 'chadex' })">
              🧾 Importar Nota Fiscal
            </button>
            <button type="button" class="small primary" onclick="MaestriChadex.openJarModal()">+ Novo Potinho</button>
          </div>
        </div>

        <div class="m-grid-auto">
          ${st.jars.map((j) => {
            const bought = Number(j.bought_g || 0);
            const consumed = Number(j.consumed_g || 0);
            const rem = j.remaining_g !== undefined ? Number(j.remaining_g) : Math.max(0, bought - consumed);
            const pct = bought > 0 ? Math.min(100, Math.round((rem / bought) * 100)) : 0;
            const dose = Number(j.dose_g || 0.5);
            const cupsRem = j.cups_remaining !== undefined ? Number(j.cups_remaining) : (dose > 0 ? Math.floor(rem / dose) : 0);
            const barCls = pct <= 15 ? "err" : pct <= 35 ? "warn" : "ok";
            return `
              <div class="m-card-tight">
                <div class="m-row-between" style="margin-bottom:4px">
                  <span class="m-badge info">${esc(j.group_type)}</span>
                  <span class="m-badge ${j.caffeine === "Zero" ? "ok" : "warn"}">Caf: ${esc(j.caffeine)}</span>
                </div>
                <div style="font-weight:700;font-size:0.9rem">${esc(j.name)}</div>
                <div class="m-xs" style="margin:3px 0 8px">
                  ${j.temp_c}°C • ${j.steep_min} min • Dose ${fmt.num(dose, 2)}g${j.base_dose_g ? ` (base ${fmt.num(j.base_dose_g, 2)}g)` : ""} • ${fmt.currency(j.price_per_kg)}/kg
                </div>
                <div class="m-row-between m-xs" style="margin-bottom:4px">
                  <span class="m-num"><strong>${fmt.num(rem, 1)}g</strong> / ${fmt.num(bought, 1)}g (${pct}%)</span>
                  <span class="m-badge ${barCls}">~${cupsRem} xíc.</span>
                </div>
                <div class="m-progress slim" style="margin-bottom:8px">
                  <div class="m-progress-bar ${barCls}" style="width:${pct}%"></div>
                </div>
                <div class="m-row" style="justify-content:flex-end;gap:5px">
                  <button type="button" class="small" onclick="MaestriChadex.openJarModal('${esc(j.id)}')">✎ Editar / Repor</button>
                  <button type="button" class="small danger" onclick="MaestriChadex.deleteJar('${esc(j.id)}')">🗑️</button>
                </div>
              </div>
            `;
          }).join("")}
        </div>
      </div>
    `;
  }

  /* ---------- SUB-ABA 3: RANKING & CONQUISTAS ---------- */

  function renderRankingTab() {
    const { esc, fmt, rankBadgeHtml } = MaestriAPI;
    const hof = st.overview.hall_of_fame || [];
    const bl = st.overview.blacklist || [];
    const kingdoms = st.overview.kingdoms || [];
    const badges = st.overview.badges || [];

    return `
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
              </div>
              <span class="m-num" style="font-weight:700;color:var(--m-gold)">${fmt.num(b.rating, 1)} / 10</span>
            </div>
          `).join("") : `<div class="m-muted">Avalie seus primeiros blends para preencher o Hall da Fama.</div>`}
        </div>

        <!-- Lista Negra (5 Piores) -->
        <div class="m-card">
          <div class="m-card-head">
            <h2>☠️ Lista Negra (5 Piores)</h2>
            <span class="m-xs">Combinações a evitar</span>
          </div>
          ${bl.length ? bl.map((b, i) => `
            <div class="m-row-between" style="padding:7px 0;border-bottom:1px solid var(--border);font-size:0.83rem">
              <div class="m-row" style="gap:7px">
                <span class="m-xs mono">#${i + 1}</span>
                ${rankBadgeHtml(b.rating)}
                <strong>${esc(b.name)}</strong>
              </div>
              <span class="m-num" style="font-weight:700;color:var(--red)">${fmt.num(b.rating, 1)} / 10</span>
            </div>
          `).join("") : `<div class="m-muted">Nenhum blend na Lista Negra ainda.</div>`}
        </div>
      </div>

      <!-- Progresso nos 7 Reinos -->
      <div class="m-card">
        <div class="m-card-head">
          <h2>🗺️ Progresso nos 7 Reinos (Bases)</h2>
          <span class="m-xs">Cobertura do catálogo por base principal</span>
        </div>
        <div class="m-grid-2">
          ${kingdoms.map((k) => {
            const pct = k.total > 0 ? Math.round((k.unlocked / k.total) * 100) : 0;
            return `
              <div class="m-card-tight">
                <div class="m-row-between" style="margin-bottom:5px">
                  <strong>${esc(k.name || k.base_name || k.base_id)}</strong>
                  <span class="m-xs m-num">${k.unlocked ?? 0} / ${k.total ?? 0} (${pct}%)</span>
                </div>
                <div class="m-progress">
                  <div class="m-progress-bar accent" style="width:${pct}%"></div>
                </div>
              </div>
            `;
          }).join("")}
        </div>
      </div>

      <!-- Grade das 12 Badges -->
      <div class="m-card">
        <div class="m-card-head">
          <h2>🎖️ Conquistas &amp; Badges (${badges.filter((b) => b.unlocked).length} / ${badges.length || 12})</h2>
        </div>
        <div class="m-badges-grid">
          ${badges.map((bg) => `
            <div class="m-badge-tile ${bg.unlocked ? "" : "locked"}">
              <div class="m-row-between">
                <strong style="font-size:0.84rem">${esc(bg.icon || "🏅")} ${esc(bg.name || bg.title)}</strong>
                <span class="m-badge ${bg.unlocked ? "ok" : ""}">${bg.unlocked ? "✓" : "🔒"}</span>
              </div>
              <div class="m-xs">${esc(bg.description || "")}</div>
              ${bg.target ? `
                <div class="m-row-between m-xs" style="margin-top:3px">
                  <span class="m-num">${bg.progress ?? 0} / ${bg.target}</span>
                  <span class="m-num">${Math.round(bg.pct ?? 0)}%</span>
                </div>
                <div class="m-progress slim"><div class="m-progress-bar ${bg.unlocked ? "ok" : "accent"}" style="width:${Math.min(100, bg.pct ?? 0)}%"></div></div>
              ` : ""}
              ${bg.xp ? `<div class="m-xs" style="color:var(--m-gold)">+${bg.xp} XP</div>` : ""}
            </div>
          `).join("")}
        </div>
      </div>
    `;
  }

  /* ---------- SUB-ABA 4: BOSS & CUSTOM ---------- */

  function renderBossTab() {
    const { esc, aiBtnAttrs, renderAiResultHtml } = MaestriAPI;
    return `
      <div class="m-card">
        <div class="m-card-head">
          <div>
            <h2>👑 Boss Blends (Lendários • 120 XP) &amp; Blends Customizados</h2>
            <div class="m-muted">Crie receitas assinatura com 4–6 potinhos ou peça ao Sommelier IA para inventar um Boss Blend.</div>
          </div>
          <div class="m-row">
            <button type="button" class="small primary" onclick="MaestriChadex.openCustomBlendModal()">+ Criar Blend Custom</button>
            <button type="button" class="small btn-ai" ${aiBtnAttrs("Criar Boss Blend IA")} onclick="MaestriChadex.openAiBossModal()">✨ IA Criar Boss Blend</button>
          </div>
        </div>
        ${st.aiBossResult ? `<div style="margin-bottom:12px">${renderAiResultHtml("Novo Boss Blend (Sommelier IA)", st.aiBossResult)}</div>` : ""}
        <div class="m-grid-auto">
          ${st.bossItems.length
            ? st.bossItems.map((b) => renderBlendCard(b, true)).join("")
            : `<div class="m-muted">Carregando Boss Blends...</div>`}
        </div>
      </div>
    `;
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

  async function drinkBlend(blendId) {
    try {
      const res = await MaestriAPI.fetchJson(`/api/maestri/chadex/blends/${encodeURIComponent(blendId)}/drink`, {
        method: "POST",
        body: { cups: 1 },
      });
      MaestriAPI.showToast(res.message || "☕ +1 xícara registrada e estoque atualizado!", "ok");
      await load();
    } catch (err) {
      MaestriAPI.showToast(`Erro ao registrar xícara: ${err.message}`, "err");
    }
  }

  async function openRateModal(blendId) {
    const { esc } = MaestriAPI;
    let b = (st.blendsPage.items || []).find((x) => x.id === blendId) || (st.bossItems || []).find((x) => x.id === blendId);
    try {
      const fresh = await MaestriAPI.fetchJson(`/api/maestri/chadex/blends/${encodeURIComponent(blendId)}`);
      b = fresh.blend || fresh || b;
    } catch (_) {}
    if (!b) return;

    MaestriAPI.openModal({
      title: `★ Avaliar Blend: ${b.name}`,
      size: "sm",
      html: `
        <div class="m-xs" style="margin-bottom:10px">${esc(formatIngredients(b))}</div>
        <form id="chadexRateForm">
          <div class="form-grid">
            <div class="field">
              <label>Nota Geral (0–10) *</label>
              <input type="number" step="0.5" min="0" max="10" id="rtRating" required value="${b.rating ?? 8.5}" />
            </div>
            <div class="field">
              <label>Modo de Preparo</label>
              <select id="rtMode">
                ${["Quente", "Gelado", "Ambos"].map((m) => `<option value="${m}" ${(b.mode || "Quente") === m ? "selected" : ""}>${m}</option>`).join("")}
              </select>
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
            <div class="field" style="display:flex;align-items:flex-end">
              <label class="m-row" style="cursor:pointer;margin-bottom:6px">
                <input type="checkbox" id="rtLogCup" checked style="width:16px;height:16px;accent-color:var(--green)" />
                <span>+1 xícara (baixa estoque)</span>
              </label>
            </div>
            <div class="field full">
              <label>Notas de Degustação</label>
              <textarea class="m-textarea" id="rtNotes" placeholder="Equilíbrio, dulçor natural, amargor...">${esc(b.notes || "")}</textarea>
            </div>
          </div>
          <div class="m-row" style="justify-content:flex-end;margin-top:14px">
            <button type="button" onclick="MaestriAPI.closeModal()">Cancelar</button>
            <button type="submit" class="primary">Salvar Avaliação</button>
          </div>
        </form>
      `,
      onMount(body, close) {
        body.querySelector("#chadexRateForm").addEventListener("submit", async (ev) => {
          ev.preventDefault();
          const payload = {
            rating: Number(body.querySelector("#rtRating").value),
            aroma: Number(body.querySelector("#rtAroma").value),
            flavor: Number(body.querySelector("#rtFlavor").value),
            satiety: Number(body.querySelector("#rtSatiety").value),
            mode: body.querySelector("#rtMode").value,
            notes: body.querySelector("#rtNotes").value.trim(),
            log_cup: body.querySelector("#rtLogCup").checked,
          };
          try {
            await MaestriAPI.fetchJson(`/api/maestri/chadex/blends/${encodeURIComponent(blendId)}/rate`, {
              method: "POST",
              body: payload,
            });
            close();
            MaestriAPI.showToast("Avaliação salva no ChaDex!", "ok");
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
              <input type="text" id="jrName" required value="${esc(j?.name || "")}" placeholder="Ex.: Rooibos Baunilha" />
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
              <label>Dose / xícara (g)</label>
              <input type="number" step="0.05" min="0.05" id="jrDose" required value="${j?.dose_g ?? 0.5}" />
            </div>
            <div class="field">
              <label>Temp. água (°C)</label>
              <input type="number" min="60" max="100" id="jrTemp" value="${j?.temp_c ?? 95}" />
            </div>
            <div class="field">
              <label>Infusão (min)</label>
              <input type="number" min="1" max="15" id="jrSteep" value="${j?.steep_min ?? 5}" />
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
          const payload = {
            name: body.querySelector("#jrName").value.trim(),
            group_type: body.querySelector("#jrGroup").value,
            caffeine: body.querySelector("#jrCaf").value,
            bought_g: Number(body.querySelector("#jrBought").value),
            consumed_g: Number(body.querySelector("#jrConsumed").value),
            price_per_kg: Number(body.querySelector("#jrPrice").value),
            dose_g: Number(body.querySelector("#jrDose").value),
            temp_c: Number(body.querySelector("#jrTemp").value),
            steep_min: Number(body.querySelector("#jrSteep").value),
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

  function openCustomBlendModal() {
    const { esc } = MaestriAPI;
    const bases = st.jars.filter((j) => String(j.group_type || "").toLowerCase().includes("base"));
    MaestriAPI.openModal({
      title: "👑 Criar Blend Customizado / Boss",
      size: "sm",
      html: `
        <form id="customBlendForm">
          <div class="form-grid">
            <div class="field full">
              <label>Nome do Blend *</label>
              <input type="text" id="cbName" required placeholder="Ex.: Elixir Cítrico Noturno" />
            </div>
            <div class="field">
              <label>Base Principal *</label>
              <select id="cbBase" required>
                ${bases.map((b) => `<option value="${esc(b.id)}">${esc(b.name)}</option>`).join("")}
              </select>
            </div>
            <div class="field">
              <label>Raridade</label>
              <select id="cbRarity">
                <option value="Lendário">Lendário (Boss • 120 XP)</option>
                <option value="Épico">Épico</option>
                <option value="Raro">Raro</option>
              </select>
            </div>
            <div class="field full">
              <label>Ingredientes (selecione 2 a 6 potinhos)</label>
              <div class="m-stack" style="gap:5px;max-height:190px;overflow-y:auto">
                ${st.jars.map((j) => `
                  <label class="m-check-row">
                    <input type="checkbox" name="cbIng" value="${esc(j.id)}" />
                    <span>${esc(j.name)} <span class="m-xs">(${esc(j.group_type)} • Caf: ${esc(j.caffeine)})</span></span>
                  </label>
                `).join("")}
              </div>
            </div>
            <div class="field full">
              <label>Descrição / Notas</label>
              <textarea class="m-textarea" id="cbDesc" placeholder="Perfil sensorial e melhor horário..."></textarea>
            </div>
          </div>
          <div class="m-row" style="justify-content:flex-end;margin-top:14px">
            <button type="button" onclick="MaestriAPI.closeModal()">Cancelar</button>
            <button type="submit" class="primary">Criar Blend</button>
          </div>
        </form>
      `,
      onMount(body, close) {
        body.querySelector("#customBlendForm").addEventListener("submit", async (ev) => {
          ev.preventDefault();
          const baseId = body.querySelector("#cbBase").value;
          const checked = Array.from(body.querySelectorAll('input[name="cbIng"]:checked')).map((i) => i.value);
          const ingIds = Array.from(new Set([baseId, ...checked]));
          const payload = {
            name: body.querySelector("#cbName").value.trim(),
            base_id: baseId,
            rarity: body.querySelector("#cbRarity").value,
            ingredient_ids: ingIds,
            description: body.querySelector("#cbDesc").value.trim(),
            is_boss: body.querySelector("#cbRarity").value === "Lendário",
          };
          try {
            await MaestriAPI.fetchJson("/api/maestri/chadex/custom", { method: "POST", body: payload });
            close();
            MaestriAPI.showToast("Blend customizado criado!", "ok");
            await load();
            await fetchBossBlends();
            render();
          } catch (err) {
            MaestriAPI.showToast(err.message, "err");
          }
        });
      },
    });
  }

  async function deleteCustomBlend(blendId) {
    if (!confirm("Remover este blend customizado?")) return;
    try {
      await MaestriAPI.fetchJson(`/api/maestri/chadex/custom/${encodeURIComponent(blendId)}`, { method: "DELETE" });
      MaestriAPI.showToast("Blend customizado removido.", "ok");
      await load();
      await fetchBossBlends();
      render();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  /* ---------- AI SOMMELIER ACTIONS ---------- */

  async function runAiSuggest() {
    try {
      MaestriAPI.showToast("Consultando Sommelier IA...", "info");
      st.aiSuggestResult = await MaestriAPI.fetchJson("/api/maestri/ai/tea-suggest", {
        method: "POST",
        body: { goal: st.rouletteGoal || "equilíbrio e descoberta" },
      });
      render();
    } catch (err) {
      MaestriAPI.showToast(`IA Sommelier: ${err.message}`, "err");
    }
  }

  function openAiBossModal() {
    MaestriAPI.openModal({
      title: "✨ Criar Boss Blend Personalizado (Sommelier IA)",
      size: "sm",
      html: `
        <form id="aiBossForm">
          <div class="form-grid">
            <div class="field full">
              <label>Tema / Inspiração *</label>
              <input type="text" id="aibTheme" required placeholder="Ex.: Sobremesa de inverno sem açúcar, Pré-treino especiado..." />
            </div>
            <div class="field full">
              <label class="m-row" style="cursor:pointer">
                <input type="checkbox" id="aibZeroCaf" ${st.overview?.caffeine_cutoff_active ? "checked" : ""} style="width:16px;height:16px;accent-color:var(--green)" />
                <span>Somente ingredientes Zero Cafeína</span>
              </label>
            </div>
          </div>
          <div class="m-row" style="justify-content:flex-end;margin-top:14px">
            <button type="button" onclick="MaestriAPI.closeModal()">Cancelar</button>
            <button type="submit" class="btn-ai">✨ Gerar Boss Blend</button>
          </div>
        </form>
      `,
      onMount(body, close) {
        body.querySelector("#aiBossForm").addEventListener("submit", async (ev) => {
          ev.preventDefault();
          try {
            MaestriAPI.showToast("Criando Boss Blend com Gemini...", "info");
            st.aiBossResult = await MaestriAPI.fetchJson("/api/maestri/ai/tea-boss-create", {
              method: "POST",
              body: {
                theme: body.querySelector("#aibTheme").value.trim(),
                zero_caffeine: body.querySelector("#aibZeroCaf").checked,
              },
            });
            close();
            await load();
            await fetchBossBlends();
            render();
          } catch (err) {
            MaestriAPI.showToast(`IA Boss Blend: ${err.message}`, "err");
          }
        });
      },
    });
  }

  window.addEventListener("maestri:ai-status", () => {
    if (MaestriAPI.state.activeTab === "chadex" && st.overview) render();
  });

  window.MaestriChadex = {
    load,
    switchSubtab,
    onSearchInput,
    setFilter,
    goPage,
    setRouletteGoal,
    spinRoulette,
    drinkBlend,
    openRateModal,
    openJarModal,
    deleteJar,
    openCustomBlendModal,
    deleteCustomBlend,
    runAiSuggest,
    openAiBossModal,
  };
})();
