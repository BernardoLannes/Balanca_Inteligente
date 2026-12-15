/* ==========================================================================
   Módulo 2: Nutrição, Auto-Escala, 13 Micronutrientes, Compras 7/15/30d,
   Alimentos (CRUD) e Protocolos de Preparo & Fome Noturna
   ========================================================================== */
(function () {
  "use strict";

  const st = {
    subtab: "plan",
    date: null,
    overview: null,
    foods: [],
    shoppingDays: 7,
    shopping: null,
    prep: [],
    foodQuery: "",
    foodStore: "",
    aiMicroResult: null,
    aiNightResult: null,
    aiSwapResult: null,
    aiSaladResult: null,
    aiAuditResult: null,
    aiSmartMealResult: null,
    aiShoppingResult: null,
    aiBusy: "",
    aiSaladBusy: false,
    expandedSalads: {},
    prepTimerId: null,
  };

  const SALAD_MIX_IDS = new Set([
    "repolho",
    "cenoura",
    "chuchu",
    "abobrinha",
    "beterraba",
    "broto",
    "molho",
  ]);

  function container() {
    return document.getElementById("view-nutrition");
  }

  async function load() {
    if (!st.date) st.date = MaestriAPI.fmt.todayIso();
    const el = container();
    if (!el) return;
    if (!st.overview) {
      el.innerHTML = `<div class="m-card m-loading">Carregando motor nutricional e auto-escala...</div>`;
    }
    try {
      const [ov, foods] = await Promise.all([
        MaestriAPI.fetchJson(`/api/maestri/nutrition/overview?date=${encodeURIComponent(st.date)}`),
        MaestriAPI.fetchJson("/api/maestri/nutrition/foods").catch(() => []),
      ]);
      st.overview = ov;
      st.foods = Array.isArray(foods) ? foods : (foods.items || foods.foods || []);
      if (st.subtab === "shopping") await fetchShopping();
      if (st.subtab === "prep") await fetchPrep();
      render();
    } catch (err) {
      el.innerHTML = `<div class="m-card"><div class="m-alert m-alert-danger">Erro ao carregar Nutrição: ${MaestriAPI.esc(err.message)}</div></div>`;
    }
  }

  async function fetchShopping() {
    try {
      st.shopping = await MaestriAPI.fetchJson(`/api/maestri/nutrition/shopping?days=${st.shoppingDays}`);
    } catch (err) {
      MaestriAPI.showToast(`Erro ao carregar compras: ${err.message}`, "err");
    }
  }

  async function fetchPrep() {
    try {
      const res = await MaestriAPI.fetchJson("/api/maestri/nutrition/prep");
      st.prep = Array.isArray(res) ? res : (res.items || res.protocols || []);
    } catch (err) {
      MaestriAPI.showToast(`Erro ao carregar protocolos: ${err.message}`, "err");
    }
  }

  async function switchSubtab(tab) {
    st.subtab = tab;
    if (tab === "shopping" && !st.shopping) await fetchShopping();
    if (tab === "prep" && !st.prep.length) await fetchPrep();
    render();
  }

  function render() {
    const el = container();
    if (!el || !st.overview) return;
    const { esc } = MaestriAPI;

    const tabs = [
      { id: "plan", label: "Plano Diário" },
      { id: "micros", label: "Micronutrientes" },
      { id: "shopping", label: "Compras (7/15/30d)" },
      { id: "foods", label: "Alimentos" },
      { id: "prep", label: "Preparo & Fome Noturna" },
    ];

    let content = "";
    if (st.subtab === "plan") content = renderPlanTab();
    else if (st.subtab === "micros") content = renderMicrosTab();
    else if (st.subtab === "shopping") content = renderShoppingTab();
    else if (st.subtab === "foods") content = renderFoodsTab();
    else if (st.subtab === "prep") content = renderPrepTab();

    el.innerHTML = `
      <div class="m-subtabs">
        ${tabs.map((t) => `
          <button type="button" class="m-subtab-btn ${st.subtab === t.id ? "active" : ""}" onclick="MaestriNutrition.switchSubtab('${t.id}')">
            ${esc(t.label)}
          </button>
        `).join("")}
      </div>
      <div class="m-stack">${content}</div>
    `;

    managePrepTimer();
  }

  /* ---------- SUB-ABA 1: PLANO DIÁRIO ---------- */

  function renderPlanTab() {
    const { esc, fmt, aiBtnAttrs } = MaestriAPI;
    const ov = st.overview;
    const modes = ov.modes || [];
    const activeMode = ov.active_mode || {};
    const targets = ov.targets || {};
    const totals = ov.totals || {};
    const sf = ov.scale_factors || {};
    const meals = ov.meals || [];
    const autoOn = Boolean(ov.auto_scale_enabled);
    const kcalDiff = Math.round(Number(totals.kcal || 0) - Number(targets.kcal || 0));
    const protDiff = Number((Number(totals.protein || 0) - Number(targets.protein || 0)).toFixed(1));
    const costPer100Prot = Number(totals.protein || 0) > 0 ? (Number(totals.cost_daily || 0) / Number(totals.protein)) * 100 : 0;

    const macroCards = [
      { label: "Calorias", cur: totals.kcal, tgt: targets.kcal, unit: "kcal", dec: 0, cls: "accent" },
      { label: "Proteína", cur: totals.protein, tgt: targets.protein, unit: "g", dec: 1, cls: "ok" },
      { label: "Carboidratos", cur: totals.carbs, tgt: targets.carbs, unit: "g", dec: 1, cls: "warn" },
      { label: "Gorduras", cur: totals.fat, tgt: targets.fat, unit: "g", dec: 1, cls: "pink" },
      { label: "Fibras", cur: totals.fiber, tgt: targets.fiber, unit: "g", dec: 1, cls: "ok" },
    ];

    return `
      <!-- Controles de Modo, Auto-Escala e Data -->
      <div class="m-card">
        <div class="m-row-between" style="margin-bottom:12px">
          <div class="m-row">
            <label class="m-xs" for="nutDateInput">Data:</label>
            <input type="date" id="nutDateInput" value="${esc(st.date)}" style="width:auto;padding:5px 9px" onchange="MaestriNutrition.changeDate(this.value)" />
            <span class="m-badge info">Peso base: ${fmt.num(ov.weight_kg, 2)} kg</span>
            <span class="m-badge ${ov.adherence_pct >= 75 ? "ok" : "warn"}">Adesão: ${fmt.pct(ov.adherence_pct, 0)}</span>
            <span class="m-badge">Custo/dia: ${fmt.currency(totals.cost_daily)}</span>
            <span class="m-badge purple" title="Eficiência financeira proteica do plano">R$ ${fmt.num(costPer100Prot, 2)} / 100g Prot</span>
          </div>
          <div class="m-row">
            <label class="m-switch" title="Recalcula automaticamente as porções escaláveis sobre base_qty">
              <input type="checkbox" ${autoOn ? "checked" : ""} onchange="MaestriNutrition.toggleAutoScale(this.checked)" />
              <span class="m-switch-track"></span>
              <span>${autoOn ? "AUTO-ESCALA ON" : "MANUAL"}</span>
            </label>
            <button type="button" class="small" onclick="MaestriNutrition.openModeModal()">+ Modo</button>
            ${activeMode.id ? `<button type="button" class="small" onclick="MaestriNutrition.openModeModal('${esc(activeMode.id)}')">✎ Editar Modo</button>` : ""}
          </div>
        </div>

        <div class="chip-group" style="margin-bottom:12px">
          ${modes.map((m) => `
            <button type="button" class="chip ${m.id === activeMode.id ? "active" : ""}" onclick="MaestriNutrition.activateMode('${esc(m.id)}')">
              <span>${esc(m.name)}</span>
              <span class="m-xs">(${m.cal_adjust_pct > 0 ? "+" : ""}${fmt.num(m.cal_adjust_pct, 0)}%)</span>
            </button>
          `).join("")}
        </div>

        <!-- Macros Summary -->
        <div class="m-grid-5">
          ${macroCards.map((mc) => {
            const pct = mc.tgt > 0 ? Math.round((Number(mc.cur || 0) / Number(mc.tgt)) * 100) : 0;
            const barW = Math.min(100, Math.max(0, pct));
            return `
              <div class="m-card-tight">
                <div class="m-row-between">
                  <span class="m-xs" style="text-transform:uppercase;font-weight:700">${mc.label}</span>
                  <span class="m-xs m-num">${pct}%</span>
                </div>
                <div class="m-num" style="font-size:1.1rem;font-weight:700;margin:4px 0">
                  ${fmt.num(mc.cur, mc.dec)} <span class="m-xs">/ ${fmt.num(mc.tgt, mc.dec)} ${mc.unit}</span>
                </div>
                <div class="m-progress slim">
                  <div class="m-progress-bar ${pct > 115 ? "err" : mc.cls}" style="width:${barW}%"></div>
                </div>
              </div>
            `;
          }).join("")}
        </div>

        ${autoOn ? `
          <div class="m-row-between" style="margin-top:10px">
            <span class="m-xs">Fatores de Auto-Escala ativos:</span>
            <div class="m-scale-pills">
              <span class="m-scale-pill">Prot ×${fmt.num(sf.proteina ?? 1, 2)}</span>
              <span class="m-scale-pill">Carb ×${fmt.num(sf.carbo ?? 1, 2)}</span>
              <span class="m-scale-pill">Gord ×${fmt.num(sf.gordura ?? 1, 2)}</span>
              <span class="m-scale-pill">Kcal ×${fmt.num(sf.calorias ?? 1, 2)}</span>
            </div>
          </div>
        ` : ""}
      </div>

      <!-- Painel Quíron AI — Comando Nutricional do Dia -->
      <div class="m-card" style="border-color:rgba(212,163,89,0.32)">
        <div class="m-row-between" style="gap:8px;flex-wrap:wrap">
          <div>
            <strong style="font-size:0.95rem">Quíron AI — Comando Nutricional</strong>
            <div class="m-xs" style="margin-top:2px">
              Saldo hoje:
              <span class="m-badge ${Math.abs(kcalDiff) <= 120 ? "ok" : "warn"}">${kcalDiff >= 0 ? "+" : ""}${kcalDiff} kcal</span>
              <span class="m-badge ${protDiff >= -5 ? "ok" : "err"}">${protDiff >= 0 ? "+" : ""}${fmt.num(protDiff, 1)}g Prot</span>
            </div>
          </div>
          <div class="m-row" style="gap:6px;flex-wrap:wrap">
            <button type="button" class="small btn-ai" ${aiBtnAttrs("Auditar Plano Diário")} onclick="MaestriNutrition.runAiDailyAudit()">
              ${st.aiBusy === "audit" ? "Auditando..." : "Auditar Dia"}
            </button>
            <button type="button" class="small primary" onclick="MaestriNutrition.openSmartMealModal()">
              Montar Refeição IA
            </button>
            <button type="button" class="small" onclick="MaestriNutrition.openQuironNutriChat()">
              Chat Nutrição
            </button>
          </div>
        </div>
        ${st.aiAuditResult ? renderAiAuditBox(st.aiAuditResult) : ""}
        ${st.aiSmartMealResult ? renderAiSmartMealBox(st.aiSmartMealResult) : ""}
        ${st.aiSwapResult && st.subtab === "plan" ? `<div style="margin-top:10px">${MaestriAPI.renderAiResultHtml("Troca Econômica (Quíron AI)", st.aiSwapResult)}</div>` : ""}
      </div>

      <!-- Cards por Refeição -->
      <div class="m-row-between">
        <h3 style="margin:0;font-size:0.98rem">Refeições do Dia</h3>
        <button type="button" class="small primary" onclick="MaestriNutrition.openMealItemModal(null, { isExtra: true })">+ Refeição / Item Extra</button>
      </div>

      <div class="m-grid-2">
        ${meals.map((meal) => renderMealCard(meal, autoOn)).join("")}
      </div>

      ${st.aiSaladResult ? `
        <div id="saladAiResultBox" style="margin-top:4px">
          ${MaestriAPI.renderAiResultHtml("Ajuste Inteligente da Salada Mix", st.aiSaladResult, {
            retryOnClick: "MaestriNutrition.runAiSaladAdjust('almoco')",
            applySaladOnClick: "MaestriNutrition.applyAiSaladAdjustments()",
          })}
        </div>
      ` : ""}
    `;
  }

  function renderSingleMealItem(it, autoOn) {
    const { esc, fmt } = MaestriAPI;
    const isOn = it.enabled !== false;
    const effQty = it.scaled_qty ?? it.effective_qty ?? it.qty ?? it.base_qty;
    const unit = it.qty_unit || "g";
    const changed = autoOn && it.scale_rule !== "fixo" && Math.abs(Number(effQty) - Number(it.base_qty)) > 0.05;
    const foodLabel = it.food_name || it.name || it.food_id;
    return `
      <div class="m-meal-item ${isOn ? "" : "is-missing"}">
        <label class="m-meal-item-check" title="${isOn ? "Desmarcar se não tiver em casa" : "Marcar como disponível"}">
          <input type="checkbox" ${isOn ? "checked" : ""} style="width:16px;height:16px;accent-color:var(--green);flex-shrink:0"
            onchange="MaestriNutrition.toggleMealItemEnabled(${Number(it.id)}, this.checked)" />
          <div style="min-width:0">
            <div class="m-meal-item-title">
              ${esc(foodLabel)}
              ${it.is_extra ? `<span class="m-badge purple">Extra</span>` : ""}
              ${!isOn ? `<span class="m-badge warn" style="font-size:0.62rem">Em falta</span>` : ""}
            </div>
            <div class="m-xs">
              ${fmt.int(it.kcal)} kcal • P ${fmt.num(it.protein, 1)}g • C ${fmt.num(it.carbs, 1)}g • G ${fmt.num(it.fat, 1)}g
            </div>
          </div>
        </label>
        <div class="m-num" style="text-align:right;font-weight:700">
          ${fmt.num(effQty, unit === "un" ? 1 : 0)} ${esc(unit)}
          ${changed ? `<div class="m-xs">base ${fmt.num(it.base_qty, unit === "un" ? 1 : 0)}${esc(unit)}</div>` : ""}
        </div>
        <span class="m-badge" style="font-size:0.66rem">${esc(it.scale_rule || "fixo")}</span>
        <div class="m-row" style="gap:4px">
          ${!isOn ? `<button type="button" class="small btn-ai" title="Pedir ajuste/substituição ao Quíron AI" data-food="${esc(foodLabel)}" data-meal="${esc(it.meal_name || it.meal_key)}" data-qty="${fmt.num(effQty, unit === "un" ? 1 : 0)}${esc(unit)}" onclick="MaestriNutrition.askAiMissingItem(this.dataset.food, this.dataset.meal, this.dataset.qty)">🏹</button>` : `<button type="button" class="small" title="Sugerir troca econômica com Quíron AI" onclick="MaestriNutrition.runAiSwap('${esc(it.food_id)}')">🔄</button>`}
          <button type="button" class="small" title="Editar" onclick="MaestriNutrition.openMealItemModal(${Number(it.id)})">✎</button>
          <button type="button" class="small danger" title="Remover" onclick="MaestriNutrition.deleteMealItem(${Number(it.id)})">✕</button>
        </div>
      </div>
    `;
  }

  function renderSaladMixGroup(mealKey, saladItems, autoOn) {
    const { esc, fmt } = MaestriAPI;
    const expanded = Boolean(st.expandedSalads[mealKey]);
    const availableItems = saladItems.filter((it) => it.enabled !== false);
    const missingItems = saladItems.filter((it) => it.enabled === false);
    const agg = availableItems.reduce(
      (acc, it) => {
        const g = Number(it.grams ?? it.scaled_qty ?? it.qty ?? it.base_qty ?? 0);
        acc.grams += g;
        if (it.food_id === "molho") acc.dressingG += g;
        else acc.vegG += g;
        acc.kcal += Number(it.kcal || 0);
        acc.protein += Number(it.protein || 0);
        acc.carbs += Number(it.carbs || 0);
        acc.fat += Number(it.fat || 0);
        acc.fiber += Number(it.fiber || 0);
        acc.cost += Number(it.cost || 0);
        return acc;
      },
      { grams: 0, vegG: 0, dressingG: 0, kcal: 0, protein: 0, carbs: 0, fat: 0, fiber: 0, cost: 0 }
    );
    const weightSub = agg.dressingG > 0
      ? `${fmt.int(agg.vegG)}g lote + ${fmt.int(agg.dressingG)}g molho`
      : (availableItems.length ? `Lote semanal pronto` : `Todos em falta`);

    const countBadge = missingItems.length > 0
      ? `<span class="m-badge warn" style="font-size:0.66rem">${availableItems.length}/${saladItems.length} • ${missingItems.length} em falta</span>`
      : `<span class="m-badge ok" style="font-size:0.66rem">${availableItems.length}/${saladItems.length} disponíveis</span>`;

    return `
      <div class="m-salad-group ${expanded ? "open" : ""} ${missingItems.length > 0 ? "has-missing" : ""}">
        <button type="button" class="m-salad-head" aria-expanded="${expanded ? "true" : "false"}" onclick="MaestriNutrition.toggleSaladGroup('${esc(mealKey)}')">
          <div style="text-align:left">
            <div style="font-weight:700;display:flex;align-items:center;gap:6px;flex-wrap:wrap">
              <span>🥗 Salada Mix</span>
              ${countBadge}
            </div>
            <div class="m-xs">
              ${fmt.int(agg.kcal)} kcal • P ${fmt.num(agg.protein, 1)}g • C ${fmt.num(agg.carbs, 1)}g • G ${fmt.num(agg.fat, 1)}g • Fib ${fmt.num(agg.fiber, 1)}g • ${fmt.currency(agg.cost)}
            </div>
          </div>
          <div class="m-num" style="text-align:right;font-weight:700">
            ${fmt.int(agg.grams)} g
            <div class="m-xs">${weightSub}</div>
          </div>
          <span class="m-salad-chevron" aria-hidden="true">${expanded ? "▴" : "▾"}</span>
        </button>
        ${expanded ? `
          <div class="m-salad-children">
            <div class="m-xs" style="margin:2px 0 6px;color:var(--muted)">
              Desmarque o que não tiver em casa — recalcula Almoço, Jantar e micronutrientes na hora:
            </div>
            ${saladItems.map((it) => {
              const isOn = it.enabled !== false;
              const effQty = it.scaled_qty ?? it.effective_qty ?? it.qty ?? it.base_qty;
              return `
                <div class="m-salad-check-row ${isOn ? "" : "is-missing"}">
                  <label class="m-row" style="gap:8px;cursor:pointer;flex:1;min-width:0">
                    <input type="checkbox" ${isOn ? "checked" : ""} style="width:16px;height:16px;accent-color:var(--green);flex-shrink:0"
                      onchange="MaestriNutrition.toggleSaladItem('${esc(it.food_id)}', this.checked, '${esc(mealKey)}')" />
                    <div style="min-width:0">
                      <div class="m-salad-item-name">
                        ${esc(it.food_name || it.food_id)}
                        ${!isOn ? `<span class="m-badge warn" style="font-size:0.62rem;margin-left:4px">Em falta</span>` : ""}
                      </div>
                      <div class="m-xs">
                        ${fmt.int(it.kcal)} kcal • Fib ${fmt.num(it.fiber, 1)}g • ${fmt.currency(it.cost)}
                      </div>
                    </div>
                  </label>
                  <div class="m-num" style="font-weight:700;font-size:0.84rem;white-space:nowrap">${fmt.int(effQty)} g</div>
                  <div class="m-row" style="gap:3px">
                    <button type="button" class="small" title="Editar porção" onclick="MaestriNutrition.openMealItemModal(${Number(it.id)})">✎</button>
                    <button type="button" class="small danger" title="Remover" onclick="MaestriNutrition.deleteMealItem(${Number(it.id)})">✕</button>
                  </div>
                </div>
              `;
            }).join("")}
            <div class="m-salad-actions">
              <button type="button" class="small btn-ai" onclick="MaestriNutrition.runAiSaladAdjust('${esc(mealKey)}')">
                ${st.aiSaladBusy
                  ? "⏳ Analisando salada..."
                  : (missingItems.length > 0
                    ? `🏹 Quíron AI Ajustar (${missingItems.length} em falta)`
                    : "🏹 Quíron AI Otimizar Salada")}
              </button>
              ${missingItems.length > 0 ? `
                <button type="button" class="small" onclick="MaestriNutrition.restoreAllSaladItems()">↺ Marcar todos</button>
              ` : ""}
            </div>
          </div>
        ` : ""}
      </div>
    `;
  }

  function renderMealCard(meal, autoOn) {
    const { esc, fmt } = MaestriAPI;
    const mt = meal.totals || {};
    const items = meal.items || [];
    const hasChickenOrPts = items.some((i) => i.food_id === "frango" || i.food_id === "pts") || meal.meal_key === "almoco" || meal.meal_key === "jantar";
    const missingNonSalad = items.filter((i) => !SALAD_MIX_IDS.has(i.food_id) && i.enabled === false);

    // Agrupa os itens da salada pronta num único bloco expansível quando houver >= 2 ingredientes da salada
    const saladItems = items.filter((i) => SALAD_MIX_IDS.has(i.food_id));
    const shouldGroupSalad = saladItems.length >= 2;
    let saladRendered = false;
    const renderedRows = [];
    for (const it of items) {
      if (shouldGroupSalad && SALAD_MIX_IDS.has(it.food_id)) {
        if (!saladRendered) {
          renderedRows.push(renderSaladMixGroup(meal.meal_key, saladItems, autoOn));
          saladRendered = true;
        }
        continue;
      }
      renderedRows.push(renderSingleMealItem(it, autoOn));
    }

    return `
      <div class="m-meal-card ${meal.completed ? "completed" : ""}">
        <div class="m-row-between" style="margin-bottom:8px">
          <label class="m-row" style="cursor:pointer;gap:8px">
            <input type="checkbox" ${meal.completed ? "checked" : ""} style="width:17px;height:17px;accent-color:var(--green)"
              onchange="MaestriNutrition.toggleMealLog('${esc(meal.meal_key)}', { completed: this.checked })" />
            <strong style="font-size:0.96rem">${esc(meal.meal_name)}</strong>
          </label>
          <div class="m-row" style="gap:5px">
            ${missingNonSalad.length > 0 ? `
              <button type="button" class="small" title="Marcar todos os itens desta refeição como disponíveis"
                onclick="MaestriNutrition.restoreMealItems('${esc(meal.meal_key)}')">↺ Restaurar (${missingNonSalad.length})</button>
            ` : ""}
            ${hasChickenOrPts ? `
              <button type="button" class="small ${meal.swapped_pts ? "btn-ok" : ""}" title="Alternar frango por PTS Clara equivalente"
                onclick="MaestriNutrition.toggleMealLog('${esc(meal.meal_key)}', { swapped_pts: ${!meal.swapped_pts} })">
                🔄 ${meal.swapped_pts ? "PTS Ativo" : "Trocar PTS"}
              </button>
            ` : ""}
            <button type="button" class="small" onclick="MaestriNutrition.openMealItemModal(null, { mealKey: '${esc(meal.meal_key)}', mealName: '${esc(meal.meal_name)}' })">+ Item</button>
          </div>
        </div>

        <div class="m-row" style="gap:6px;margin-bottom:8px">
          <span class="m-badge info">${fmt.int(mt.kcal)} kcal</span>
          <span class="m-badge ok">P ${fmt.num(mt.protein, 1)}g</span>
          <span class="m-badge warn">C ${fmt.num(mt.carbs, 1)}g</span>
          <span class="m-badge pink">G ${fmt.num(mt.fat, 1)}g</span>
          ${mt.cost !== undefined ? `<span class="m-badge">${fmt.currency(mt.cost)}</span>` : ""}
        </div>

        <div>
          ${renderedRows.length ? renderedRows.join("") : `<div class="m-muted" style="padding:8px 0">Nenhum item nesta refeição.</div>`}
        </div>
      </div>
    `;
  }

  /* ---------- SUB-ABA 2: MICRONUTRIENTES ---------- */

  function renderMicrosTab() {
    const { esc, fmt, aiBtnAttrs, renderAiResultHtml } = MaestriAPI;
    const ov = st.overview;
    const micros = ov.micros || [];
    const alerts = ov.smart_alerts || [];

    const badgeForStatus = (status) => {
      const s = String(status || "").toUpperCase();
      if (s.includes("OTIMO") || s.includes("ÓTIMO")) return "otimo";
      if (s.includes("ADEQ")) return "adequado";
      if (s.includes("UL") || s.includes("ACIMA")) return "acima_ul";
      return "atencao";
    };

    return `
      <div class="m-card">
        <div class="m-card-head">
          <div>
            <h2>🧪 13 Micronutrientes (Vinculados ao Peso Ativo: ${fmt.num(ov.weight_kg, 2)} kg)</h2>
            <div class="m-muted">ÓTIMO ≥95% • ADEQUADO ≥75% • ATENÇÃO &lt;75% • ACIMA UL &gt; Limite Superior</div>
          </div>
          <div class="m-row" style="gap:6px">
            <button type="button" class="btn-ai" ${aiBtnAttrs("Otimizar Micronutrientes")} onclick="MaestriNutrition.runAiMicroOptimize()">
              ✨ IA Otimizar Micros
            </button>
            <button type="button" class="small" onclick="MaestriNutrition.askAiFixAttentionMicros()">
              💬 Corrigir Déficits no Chat
            </button>
          </div>
        </div>

        ${alerts.length ? `
          <div class="m-stack" style="gap:8px;margin-bottom:14px">
            ${alerts.map((al) => {
              const sev = (al.severity || al.level || "warn").toLowerCase();
              const cls = sev === "danger" || sev === "err" ? "m-alert-danger" : sev === "info" ? "m-alert-info" : "m-alert-warn";
              const title = al.title ? `<strong>${esc(al.title)}:</strong> ` : "";
              const msg = typeof al === "string" ? al : (al.message || al.detail || "");
              return `<div class="m-alert ${cls}"><div>${title}${esc(msg)}</div></div>`;
            }).join("")}
          </div>
        ` : ""}

        ${st.aiMicroResult ? `<div style="margin-bottom:14px">${renderAiResultHtml("Otimização de Micronutrientes (Gemini)", st.aiMicroResult)}</div>` : ""}

        <div class="table-wrap">
          <table class="m-table-compact">
            <thead>
              <tr>
                <th>Micronutriente</th>
                <th>Consumido</th>
                <th>Meta</th>
                <th>UL</th>
                <th style="min-width:160px">Cobertura</th>
                <th>Status</th>
                <th>Editar Meta</th>
              </tr>
            </thead>
            <tbody>
              ${micros.map((mc) => {
                const stCls = badgeForStatus(mc.status);
                const barCls = stCls === "otimo" ? "ok" : stCls === "adequado" ? "accent" : stCls === "acima_ul" ? "err" : "warn";
                const pct = Number(mc.pct || 0);
                return `
                  <tr>
                    <td><strong>${esc(mc.name)}</strong></td>
                    <td class="m-num">${fmt.num(mc.consumed, 2)} ${esc(mc.unit)}</td>
                    <td class="m-num">${fmt.num(mc.target, 2)} ${esc(mc.unit)}</td>
                    <td class="m-num m-muted">${fmt.num(mc.ul, 1)} ${esc(mc.unit)}</td>
                    <td>
                      <div class="m-row" style="gap:8px;flex-wrap:nowrap">
                        <div class="m-progress slim" style="flex:1">
                          <div class="m-progress-bar ${barCls}" style="width:${Math.min(100, Math.max(0, pct))}%"></div>
                        </div>
                        <span class="m-num m-xs" style="min-width:38px;text-align:right">${fmt.num(pct, 0)}%</span>
                      </div>
                    </td>
                    <td><span class="m-badge ${stCls}">${esc(mc.status)}</span></td>
                    <td><button type="button" class="small" onclick="MaestriNutrition.openMicroEditModal('${esc(mc.key)}')">✎</button></td>
                  </tr>
                `;
              }).join("")}
            </tbody>
          </table>
        </div>
      </div>
    `;
  }

  /* ---------- SUB-ABA 3: COMPRAS (7 / 15 / 30 DIAS) ---------- */

  function renderShoppingTab() {
    const { esc, fmt, aiBtnAttrs } = MaestriAPI;
    const sh = st.shopping;
    if (!sh) return `<div class="m-card m-loading">Calculando listas de compras...</div>`;

    const market = sh.market_items || [];
    const bulk = sh.bulk_items || [];

    return `
      <div class="m-card">
        <div class="m-row-between">
          <div class="m-row">
            <strong style="margin-right:4px">Horizonte:</strong>
            ${[7, 15, 30].map((d) => `
              <button type="button" class="chip ${st.shoppingDays === d ? "active" : ""}" onclick="MaestriNutrition.setShoppingDays(${d})">${d} dias</button>
            `).join("")}
          </div>
          <div class="m-row">
            <span class="m-badge info">Mercado: ${fmt.currency(sh.market_total_cost)}</span>
            <span class="m-badge purple">Granel: ${fmt.currency(sh.bulk_total_cost)}</span>
            <span class="m-badge ok">Total (${sh.days}d): ${fmt.currency(sh.grand_total_cost)}</span>
            <button type="button" class="btn-ai small" ${aiBtnAttrs("Otimizar Compras IA")} onclick="MaestriNutrition.runAiOptimizeShopping()">
              ${st.aiBusy === "shopping" ? "⏳ Analisando..." : "💸 IA Otimizar Compras & Prep"}
            </button>
            <button type="button" class="btn-ai small" ${aiBtnAttrs("Importar Nota Fiscal")} onclick="MaestriCopilot && MaestriCopilot.openReceiptModal({ source: 'nutrition' })">
              🧾 Nota Fiscal (Foto)
            </button>
          </div>
        </div>
        ${st.aiShoppingResult ? renderAiShoppingBox(st.aiShoppingResult) : ""}
      </div>

      <!-- Mercado / Feira -->
      <div class="m-card">
        <div class="m-card-head">
          <h2>🥬 Mercado &amp; Feira (${sh.days} dias)</h2>
          <span class="m-xs">Já aplica fator de rendimento (yield_factor) e arredondamento de compra (0,1 kg / 1 un)</span>
        </div>
        <div class="table-wrap">
          <table class="m-table-compact">
            <thead>
              <tr>
                <th>Alimento</th>
                <th>Loja</th>
                <th>Consumo/dia</th>
                <th>Rendimento</th>
                <th>Comprar (${sh.days}d)</th>
                <th>Preço Unit.</th>
                <th>Custo Est.</th>
              </tr>
            </thead>
            <tbody>
              ${market.length ? market.map((it) => `
                <tr>
                  <td><strong>${esc(it.name || it.food_name)}</strong></td>
                  <td><span class="m-badge">${esc(it.store || "Mercado")}</span></td>
                  <td class="m-num">${fmt.num(it.daily_ready_g ?? it.daily_qty ?? it.daily_g, 1)} ${esc(it.daily_unit || "g")}</td>
                  <td class="m-num m-muted">${fmt.num(it.yield_factor, 2)}x</td>
                  <td class="m-num" style="font-weight:700;color:var(--accent)">${fmt.num(it.suggested_qty ?? it.buy_qty ?? it.to_buy, it.unit === "un" ? 0 : 1)} ${esc(it.unit || "kg")}</td>
                  <td class="m-num">${fmt.currency(it.price)}/${esc(it.unit || "kg")}</td>
                  <td class="m-num"><strong>${fmt.currency(it.cost ?? it.estimated_cost)}</strong></td>
                </tr>
              `).join("") : `<tr><td colspan="7" class="m-muted">Nenhum item de mercado no plano atual.</td></tr>`}
            </tbody>
          </table>
        </div>
      </div>

      <!-- Loja a Granel -->
      <div class="m-card">
        <div class="m-card-head">
          <h2>🌾 Loja a Granel (Estoque &amp; Previsão de Duração)</h2>
          <span class="m-xs">Arredondado de 50 em 50 g • Edite o estoque comprado para atualizar quantos dias dura</span>
        </div>
        <div class="table-wrap">
          <table class="m-table-compact">
            <thead>
              <tr>
                <th>Item Granel</th>
                <th>Uso/dia</th>
                <th>Necessário (${sh.days}d)</th>
                <th>Estoque Comprado (g)</th>
                <th>Duração Est.</th>
                <th>Falta Comprar</th>
                <th>Custo Período</th>
              </tr>
            </thead>
            <tbody>
              ${bulk.length ? bulk.map((it) => {
                const dur = it.stock_days ?? it.days_remaining;
                const durCls = dur !== null && dur !== undefined ? (dur <= 5 ? "err" : dur <= 12 ? "warn" : "ok") : "";
                return `
                  <tr>
                    <td><strong>${esc(it.name || it.food_name)}</strong></td>
                    <td class="m-num">${fmt.num(it.daily_g ?? it.daily_qty, 0)} g</td>
                    <td class="m-num">${fmt.num(it.exact_g ?? it.needed_g ?? it.buy_g, 0)} g</td>
                    <td>
                      <div class="m-row" style="gap:5px;flex-wrap:nowrap">
                        <input type="number" step="50" min="0" value="${Number(it.bought_g ?? it.stock_g ?? 0)}" id="bulkStock_${esc(it.food_id)}" style="width:90px;padding:4px 7px" />
                        <button type="button" class="small primary" onclick="MaestriNutrition.saveBulkStock('${esc(it.food_id)}')">Salvar</button>
                      </div>
                    </td>
                    <td>${dur !== null && dur !== undefined ? `<span class="m-badge ${durCls}">${fmt.num(dur, 0)} dias</span>` : "--"}</td>
                    <td class="m-num">${fmt.num(it.suggested_g ?? it.to_buy_g ?? it.buy_g ?? 0, 0)} g</td>
                    <td class="m-num"><strong>${fmt.currency(it.cost ?? it.estimated_cost)}</strong></td>
                  </tr>
                `;
              }).join("") : `<tr><td colspan="7" class="m-muted">Nenhum item de loja a granel no plano atual.</td></tr>`}
            </tbody>
          </table>
        </div>
      </div>

      <!-- Reposição Automática Bar de Chás (CháDex) -->
      <div class="m-card" style="border-color:rgba(78,163,120,0.32)">
        <div class="m-card-head">
          <div>
            <h2>🍵 Reposição Bar de Chás (Casa do Grão)</h2>
            <div class="m-xs">Potinhos abaixo do alerta de estoque ou com validade próxima (&le; 30d) vindos automaticamente do CháDex.</div>
          </div>
          <div class="m-row" style="gap:6px">
            ${(sh.tea_restock_items || []).length
              ? `<span class="m-badge warn">${sh.tea_restock_items.length} item(ns) • Est. ${fmt.currency(sh.tea_restock_total_cost || 0)}</span>`
              : `<span class="m-badge ok">✓ Bar de Chás abastecido</span>`
            }
            <button type="button" class="small" onclick="MaestriAPI.switchTab('chadex')">Abrir CháDex</button>
          </div>
        </div>
        ${(sh.tea_restock_items || []).length ? `
          <div class="table-wrap">
            <table class="m-table-compact">
              <thead>
                <tr>
                  <th>Potinho</th>
                  <th>Motivo</th>
                  <th>Restante</th>
                  <th>Sugestão</th>
                  <th>Custo Est.</th>
                  <th>Ação</th>
                </tr>
              </thead>
              <tbody>
                ${(sh.tea_restock_items || []).map((t) => `
                  <tr>
                    <td><strong>${esc(t.name)}</strong> <span class="m-xs">(${esc(t.group_type)})</span></td>
                    <td><span class="m-badge warn">${esc(t.reason)}</span></td>
                    <td class="m-num">${fmt.num(t.remaining_g, 1)} g</td>
                    <td class="m-num">+${fmt.num(t.suggested_g || 50, 0)} g</td>
                    <td class="m-num"><strong>${fmt.currency(t.estimated_cost)}</strong></td>
                    <td>
                      <button type="button" class="small btn-ok" onclick="MaestriNutrition.restockTeaJarQuick('${esc(t.jar_id)}', ${Number(t.suggested_g || 50)})">
                        ✓ Reposto (+${fmt.num(t.suggested_g || 50, 0)}g)
                      </button>
                    </td>
                  </tr>
                `).join("")}
              </tbody>
            </table>
          </div>
        ` : `<div class="m-xs m-muted">Todos os potinhos do CháDex estão acima do estoque mínimo e dentro da validade!</div>`}
      </div>
    `;
  }

  /* ---------- SUB-ABA 4: ALIMENTOS (CRUD) ---------- */

  function renderFoodsTab() {
    const { esc, fmt, aiBtnAttrs, renderAiResultHtml } = MaestriAPI;
    const q = st.foodQuery.trim().toLowerCase();
    const filtered = st.foods.filter((f) => {
      if (st.foodStore && f.store !== st.foodStore) return false;
      if (q && !String(f.name || "").toLowerCase().includes(q) && !String(f.id || "").toLowerCase().includes(q)) return false;
      return true;
    });

    return `
      <div class="m-card">
        <div class="m-card-head">
          <h2>📦 Base de Alimentos TACO/TBCA (${filtered.length} de ${st.foods.length})</h2>
          <button type="button" class="primary small" onclick="MaestriNutrition.openFoodModal()">+ Novo Alimento</button>
        </div>

        <div class="m-filter-bar">
          <input type="search" placeholder="Buscar alimento por nome ou ID..." value="${esc(st.foodQuery)}"
            oninput="MaestriNutrition.setFoodFilter(this.value, null)" />
          <select onchange="MaestriNutrition.setFoodFilter(null, this.value)">
            <option value="">Todas as lojas</option>
            <option value="Mercado" ${st.foodStore === "Mercado" ? "selected" : ""}>Mercado</option>
            <option value="Feira" ${st.foodStore === "Feira" ? "selected" : ""}>Feira</option>
            <option value="Granel" ${st.foodStore === "Granel" ? "selected" : ""}>Granel</option>
          </select>
        </div>

        ${st.aiSwapResult ? `<div style="margin-bottom:12px">${renderAiResultHtml("Sugestão Econômica / Substituição (Gemini)", st.aiSwapResult)}</div>` : ""}

        <div class="table-wrap">
          <table class="m-table-compact">
            <thead>
              <tr>
                <th>Alimento</th>
                <th>Loja</th>
                <th>Preço</th>
                <th>Yield</th>
                <th>Kcal</th>
                <th>Prot</th>
                <th>Carb</th>
                <th>Gord</th>
                <th>Fibra</th>
                <th>Ações</th>
              </tr>
            </thead>
            <tbody>
              ${filtered.map((f) => `
                <tr>
                  <td class="wrap"><strong>${esc(f.name)}</strong><div class="m-xs mono">${esc(f.id)}</div></td>
                  <td><span class="m-badge">${esc(f.store)}</span></td>
                  <td class="m-num">${fmt.currency(f.price)}/${esc(f.unit)}</td>
                  <td class="m-num">${fmt.num(f.yield_factor, 2)}</td>
                  <td class="m-num">${fmt.num(f.kcal, 0)}</td>
                  <td class="m-num">${fmt.num(f.protein, 1)}g</td>
                  <td class="m-num">${fmt.num(f.carbs, 1)}g</td>
                  <td class="m-num">${fmt.num(f.fat, 1)}g</td>
                  <td class="m-num">${fmt.num(f.fiber, 1)}g</td>
                  <td>
                    <div class="m-row" style="gap:4px;flex-wrap:nowrap">
                      <button type="button" class="small btn-ai" ${aiBtnAttrs("Sugerir Substituição")} onclick="MaestriNutrition.runAiSwap('${esc(f.id)}')">✨ Troca</button>
                      <button type="button" class="small" onclick="MaestriNutrition.openFoodModal('${esc(f.id)}')">✎</button>
                      <button type="button" class="small danger" onclick="MaestriNutrition.deleteFood('${esc(f.id)}')">🗑️</button>
                    </div>
                  </td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      </div>
    `;
  }

  /* ---------- SUB-ABA 5: PREPARO & FOME NOTURNA ---------- */

  function renderPrepTab() {
    const { esc, fmt, aiBtnAttrs, renderAiResultHtml } = MaestriAPI;
    const nh = (st.overview && st.overview.night_hunger) || {};
    const broto = st.prep.find((p) => p.id === "broto_lentilha");
    const others = st.prep.filter((p) => p.id !== "broto_lentilha");

    const brotoState = broto ? (broto.state || safeJsonParse(broto.state_json, {})) : {};
    const brotoSteps = brotoState.steps || [];
    const targetHours = Number(brotoState.target_hours || 54);
    const elapsedHours = broto && broto.started_at
      ? Math.max(0, (Date.now() - new Date(broto.started_at).getTime()) / 3600000)
      : 0;
    const brotoPct = Math.min(100, Math.round((elapsedHours / 60) * 100));
    const brotoReady = elapsedHours >= 48;

    return `
      <div class="m-grid-2">
        <!-- Germinação Broto de Lentilha -->
        <div class="m-card">
          <div class="m-card-head">
            <div>
              <h2>🌱 ${esc(broto ? broto.title : "Germinação Broto de Lentilha (48–60h)")}</h2>
              <div class="m-xs">100 g lentilha seca → ~200 g broto pronto • 2 lotes (dias 1–4 e dia 5)</div>
            </div>
            <span class="m-badge ${brotoReady ? "ok" : broto && broto.started_at ? "info" : ""}" id="brotoStatusBadge">
              ${broto && broto.started_at ? (brotoReady ? "PRONTO P/ COLHEITA" : `${fmt.num(elapsedHours, 1)}h / 48–60h`) : "Parado"}
            </span>
          </div>

          <div class="m-row-between" style="margin-bottom:8px">
            <div class="m-timer-display" id="brotoTimerDisplay" style="font-size:1.3rem">
              ${broto && broto.started_at ? fmt.duration(elapsedHours * 3600) : "00:00:00"}
            </div>
            <div class="m-row" style="gap:6px">
              <button type="button" class="small primary" onclick="MaestriNutrition.startBrotoBatch()">▶ Iniciar Lote</button>
              <button type="button" class="small" onclick="MaestriNutrition.resetBrotoBatch()">↺ Zerar</button>
            </div>
          </div>

          <div class="m-progress tall" style="margin-bottom:12px">
            <div class="m-progress-bar ${brotoReady ? "ok" : "accent"}" id="brotoProgressBar" style="width:${brotoPct}%"></div>
          </div>
          <div class="m-xs" style="margin-bottom:10px">Janela ideal: 48h a 60h (alvo ${targetHours}h)${broto && broto.started_at ? ` • Iniciado em ${fmt.dateTime(broto.started_at)}` : ""}</div>

          <div class="m-stack" style="gap:6px">
            ${brotoSteps.map((step, idx) => `
              <label class="m-check-row ${step.done ? "done" : ""}">
                <input type="checkbox" ${step.done ? "checked" : ""} onchange="MaestriNutrition.toggleBrotoStep(${idx}, this.checked)" />
                <span>${esc(step.label)}</span>
              </label>
            `).join("")}
          </div>
        </div>

        <!-- Salada Semanal & Mix Matinal -->
        <div class="m-stack">
          ${others.map((pr) => {
            const pState = pr.state || safeJsonParse(pr.state_json, {});
            const items = pState.items || [];
            const done = Boolean(pState.done);
            return `
              <div class="m-card">
                <div class="m-card-head">
                  <h3>🥗 ${esc(pr.title)}</h3>
                  <label class="m-row" style="cursor:pointer">
                    <input type="checkbox" ${done ? "checked" : ""} style="accent-color:var(--green);width:16px;height:16px"
                      onchange="MaestriNutrition.togglePrepDone('${esc(pr.id)}', this.checked)" />
                    <span class="m-badge ${done ? "ok" : ""}">${done ? "Pronto" : "Pendente"}</span>
                  </label>
                </div>
                <ul style="margin:0;padding-left:18px;font-size:0.83rem;color:var(--muted);line-height:1.55">
                  ${items.map((line) => `<li>${esc(line)}</li>`).join("")}
                </ul>
              </div>
            `;
          }).join("")}
        </div>
      </div>

      <!-- Assistente de Fome Noturna -->
      <div class="m-card">
        <div class="m-card-head">
          <div>
            <h2>🌙 Assistente de Fome Noturna</h2>
            <div class="m-muted">Protocolo: 1º Infusão Zero Cafeína (ChaDex) → 2º Opções de emergência de baixo impacto calórico</div>
          </div>
          <span class="m-badge ${nh.all_meals_done ? "ok" : "warn"}">
            ${nh.all_meals_done ? "Todas as refeições do plano concluídas" : "Ainda há refeições pendentes no plano"}
          </span>
        </div>

        <div class="m-grid-2" style="margin-bottom:12px">
          <div class="m-card-tight">
            <div class="m-xs" style="text-transform:uppercase;font-weight:700;margin-bottom:6px">🍵 1º Passo — Chás Zero Cafeína</div>
            ${(nh.recommended_teas || []).length ? (nh.recommended_teas || []).map((t) => `
              <div class="m-row-between" style="padding:5px 0;border-bottom:1px solid var(--border);font-size:0.83rem">
                <span>${esc(typeof t === "string" ? t : (t.name || t.blend_name || ""))}</span>
                <span class="m-badge ok">Zero Cafeína</span>
              </div>
            `).join("") : `
              <div class="m-muted">BOSS-02 Sobremesa Noturna (Camomila + Coco + Cacau + Canela), Camomila + Erva-Doce ou Capim-Limão + Hortelã.</div>
            `}
            <div class="m-row" style="margin-top:8px;gap:6px;flex-wrap:wrap">
              <button type="button" class="small primary" onclick="MaestriChadex && MaestriChadex.openNightHungerShortcut(false)">🧪 Tisanas Sem Base Anti-Fome</button>
              <button type="button" class="small btn-ai" ${aiBtnAttrs("Tisana Sobremesa Sem Base")} onclick="MaestriChadex && MaestriChadex.openNightHungerShortcut(true)">✨ IA Criar Tisana Sobremesa</button>
            </div>
          </div>

          <div class="m-card-tight">
            <div class="m-xs" style="text-transform:uppercase;font-weight:700;margin-bottom:6px">🥣 2º Passo — Emergência Controlada</div>
            ${(nh.emergency_snacks || []).length ? (nh.emergency_snacks || []).map((sn) => `
              <div style="padding:5px 0;border-bottom:1px solid var(--border);font-size:0.83rem">
                <strong>${esc(typeof sn === "string" ? sn : (sn.name || sn.label || ""))}</strong>
                ${sn.kcal ? ` <span class="m-badge info">${sn.kcal} kcal</span>` : ""}
                ${sn.note ? `<div class="m-xs">${esc(sn.note)}</div>` : ""}
              </div>
            `).join("") : `
              <div class="m-muted">• 1 ovo cozido (~73 kcal, alta saciedade)<br>• 100g repolho + limão + sal (~20 kcal)<br>• 200 ml água com gás + limão (0 kcal)</div>
            `}
          </div>
        </div>

        <div class="m-row" style="gap:8px">
          <input type="text" id="nightHungerContext" placeholder="Ex.: Vontade forte de doce após jantar, 22h30..." style="flex:1;min-width:200px" />
          <button type="button" class="btn-ai" ${aiBtnAttrs("Assistente Fome Noturna IA")} onclick="MaestriNutrition.runAiNightHunger()">
            🏹 Consultar Quíron AI
          </button>
        </div>
        ${st.aiNightResult ? `<div style="margin-top:12px">${renderAiResultHtml("Quíron AI — Fome Noturna", st.aiNightResult)}</div>` : ""}
      </div>
    `;
  }

  function safeJsonParse(raw, fallback) {
    if (raw && typeof raw === "object") return raw;
    try { return JSON.parse(raw || "{}"); } catch (_) { return fallback; }
  }

  function managePrepTimer() {
    clearInterval(st.prepTimerId);
    if (st.subtab !== "prep") return;
    const broto = st.prep.find((p) => p.id === "broto_lentilha");
    if (!broto || !broto.started_at) return;
    st.prepTimerId = setInterval(() => {
      const disp = document.getElementById("brotoTimerDisplay");
      if (!disp) { clearInterval(st.prepTimerId); return; }
      const sec = Math.max(0, (Date.now() - new Date(broto.started_at).getTime()) / 1000);
      disp.textContent = MaestriAPI.fmt.duration(sec);
      const bar = document.getElementById("brotoProgressBar");
      if (bar) bar.style.width = `${Math.min(100, Math.round((sec / 3600 / 60) * 100))}%`;
    }, 1000);
  }

  /* ---------- ACTIONS & MODALS ---------- */

  async function changeDate(dateStr) {
    st.date = dateStr || MaestriAPI.fmt.todayIso();
    await load();
  }

  async function activateMode(modeId) {
    try {
      await MaestriAPI.fetchJson(`/api/maestri/nutrition/modes/${encodeURIComponent(modeId)}/activate`, { method: "POST" });
      MaestriAPI.markAllStale("nutrition");
      MaestriAPI.showToast("Modo de dieta ativado!", "ok");
      st.shopping = null;
      await load();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  async function toggleAutoScale(enabled) {
    try {
      await MaestriAPI.fetchJson("/api/maestri/nutrition/auto-scale", {
        method: "POST",
        body: { enabled: Boolean(enabled) },
      });
      st.shopping = null;
      MaestriAPI.showToast(enabled ? "Auto-Escala ativada." : "Modo Manual ativado.", "ok");
      await load();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  async function toggleMealLog(mealKey, patch) {
    try {
      await MaestriAPI.fetchJson("/api/maestri/nutrition/daily-log", {
        method: "POST",
        body: { log_date: st.date, meal_key: mealKey, ...patch },
      });
      await load();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  function openModeModal(modeId = null) {
    const { esc } = MaestriAPI;
    const mode = modeId ? (st.overview?.modes || []).find((m) => m.id === modeId) : null;
    MaestriAPI.openModal({
      title: mode ? `Editar Modo: ${mode.name}` : "Novo Modo de Dieta",
      size: "sm",
      html: `
        <form id="nutModeForm">
          <div class="form-grid">
            <div class="field full">
              <label>Nome do Modo *</label>
              <input type="text" id="nmName" required value="${esc(mode?.name || "")}" placeholder="Ex.: Cutting Pré-Verão" />
            </div>
            <div class="field">
              <label>Ajuste Calórico (%)</label>
              <input type="number" step="1" id="nmCal" required value="${mode?.cal_adjust_pct ?? -20}" />
            </div>
            <div class="field">
              <label>Proteína (g/kg)</label>
              <input type="number" step="0.05" id="nmProt" required value="${mode?.protein_g_per_kg ?? 2.0}" />
            </div>
            <div class="field full">
              <label>Gordura (g/kg)</label>
              <input type="number" step="0.05" id="nmFat" required value="${mode?.fat_g_per_kg ?? 0.75}" />
            </div>
          </div>
          <div class="m-row-between" style="margin-top:14px">
            ${mode ? `<button type="button" class="danger" id="nmDelBtn">Excluir Modo</button>` : `<span></span>`}
            <div class="m-row">
              <button type="button" onclick="MaestriAPI.closeModal()">Cancelar</button>
              <button type="submit" class="primary">Salvar</button>
            </div>
          </div>
        </form>
      `,
      onMount(body, close) {
        body.querySelector("#nutModeForm").addEventListener("submit", async (ev) => {
          ev.preventDefault();
          const payload = {
            name: body.querySelector("#nmName").value.trim(),
            cal_adjust_pct: Number(body.querySelector("#nmCal").value),
            protein_g_per_kg: Number(body.querySelector("#nmProt").value),
            fat_g_per_kg: Number(body.querySelector("#nmFat").value),
          };
          try {
            if (mode) {
              await MaestriAPI.fetchJson(`/api/maestri/nutrition/modes/${encodeURIComponent(mode.id)}`, { method: "PUT", body: payload });
            } else {
              await MaestriAPI.fetchJson("/api/maestri/nutrition/modes", { method: "POST", body: payload });
            }
            close();
            MaestriAPI.showToast("Modo salvo!", "ok");
            await load();
          } catch (err) {
            MaestriAPI.showToast(err.message, "err");
          }
        });
        const del = body.querySelector("#nmDelBtn");
        if (del) {
          del.addEventListener("click", async () => {
            if (!confirm(`Excluir modo "${mode.name}"?`)) return;
            try {
              await MaestriAPI.fetchJson(`/api/maestri/nutrition/modes/${encodeURIComponent(mode.id)}`, { method: "DELETE" });
              close();
              MaestriAPI.showToast("Modo excluído.", "ok");
              await load();
            } catch (err) {
              MaestriAPI.showToast(err.message, "err");
            }
          });
        }
      },
    });
  }

  function findMealItemById(itemId) {
    for (const m of (st.overview?.meals || [])) {
      const found = (m.items || []).find((i) => Number(i.id) === Number(itemId));
      if (found) return { item: found, meal: m };
    }
    return null;
  }

  function openMealItemModal(itemId = null, defaults = {}) {
    const { esc } = MaestriAPI;
    const found = itemId ? findMealItemById(itemId) : null;
    const it = found ? found.item : null;
    const mealKey = it?.meal_key || defaults.mealKey || (defaults.isExtra ? "extra" : "almoco");
    const mealName = it?.meal_name || found?.meal?.meal_name || defaults.mealName || (defaults.isExtra ? "Refeição Extra" : "Almoço");

    MaestriAPI.openModal({
      title: it ? "Editar Item do Plano" : "Adicionar Item ao Plano",
      size: "sm",
      html: `
        <form id="nutMealItemForm">
          <div class="form-grid">
            <div class="field">
              <label>Chave da Refeição</label>
              <input type="text" id="miKey" required value="${esc(mealKey)}" placeholder="cafe, almoco, extra..." />
            </div>
            <div class="field">
              <label>Nome da Refeição</label>
              <input type="text" id="miName" required value="${esc(mealName)}" />
            </div>
            <div class="field full">
              <label>Alimento *</label>
              <select id="miFood" required>
                ${st.foods.map((f) => `<option value="${esc(f.id)}" ${(it?.food_id === f.id) ? "selected" : ""}>${esc(f.name)} (${f.kcal} kcal/100g)</option>`).join("")}
              </select>
            </div>
            <div class="field">
              <label>Quantidade Base *</label>
              <input type="number" step="0.5" min="0.5" id="miQty" required value="${it?.base_qty ?? 100}" />
            </div>
            <div class="field">
              <label>Unidade</label>
              <select id="miUnit">
                <option value="g" ${(it?.qty_unit || "g") === "g" ? "selected" : ""}>g (gramas)</option>
                <option value="un" ${it?.qty_unit === "un" ? "selected" : ""}>un (unidades)</option>
              </select>
            </div>
            <div class="field">
              <label>Regra de Auto-Escala</label>
              <select id="miRule">
                ${["fixo", "proteina", "carbo", "gordura", "calorias"].map((r) =>
                  `<option value="${r}" ${(it?.scale_rule || "fixo") === r ? "selected" : ""}>${r}</option>`
                ).join("")}
              </select>
            </div>
            <div class="field">
              <label>Item Extra?</label>
              <select id="miExtra">
                <option value="0" ${!(it?.is_extra || defaults.isExtra) ? "selected" : ""}>Não (Plano Fixo)</option>
                <option value="1" ${(it?.is_extra || defaults.isExtra) ? "selected" : ""}>Sim (Extra)</option>
              </select>
            </div>
          </div>
          <div class="m-row" style="justify-content:flex-end;margin-top:14px">
            <button type="button" onclick="MaestriAPI.closeModal()">Cancelar</button>
            <button type="submit" class="primary">Salvar Item</button>
          </div>
        </form>
      `,
      onMount(body, close) {
        body.querySelector("#nutMealItemForm").addEventListener("submit", async (ev) => {
          ev.preventDefault();
          const payload = {
            meal_key: body.querySelector("#miKey").value.trim(),
            meal_name: body.querySelector("#miName").value.trim(),
            food_id: body.querySelector("#miFood").value,
            base_qty: Number(body.querySelector("#miQty").value),
            qty_unit: body.querySelector("#miUnit").value,
            scale_rule: body.querySelector("#miRule").value,
            is_extra: body.querySelector("#miExtra").value === "1",
          };
          try {
            if (it) {
              await MaestriAPI.fetchJson(`/api/maestri/nutrition/meal-plan/${it.id}`, { method: "PUT", body: payload });
            } else {
              await MaestriAPI.fetchJson("/api/maestri/nutrition/meal-plan", { method: "POST", body: payload });
            }
            st.shopping = null;
            close();
            MaestriAPI.showToast("Item do plano salvo!", "ok");
            await load();
          } catch (err) {
            MaestriAPI.showToast(err.message, "err");
          }
        });
      },
    });
  }

  async function deleteMealItem(itemId) {
    if (!confirm("Remover este item do plano alimentar?")) return;
    try {
      await MaestriAPI.fetchJson(`/api/maestri/nutrition/meal-plan/${itemId}`, { method: "DELETE" });
      st.shopping = null;
      MaestriAPI.showToast("Item removido.", "ok");
      await load();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  function openMicroEditModal(key) {
    const mc = (st.overview?.micros || []).find((m) => m.key === key);
    if (!mc) return;
    MaestriAPI.openModal({
      title: `Editar Meta: ${mc.name}`,
      size: "sm",
      html: `
        <form id="microEditForm">
          <div class="form-grid">
            <div class="field">
              <label>Fator por kg (${MaestriAPI.esc(mc.unit)}/kg)</label>
              <input type="number" step="0.001" id="mcFactor" required value="${mc.factor_per_kg ?? (mc.target / (st.overview.weight_kg || 77.75)).toFixed(3)}" />
            </div>
            <div class="field">
              <label>Limite Superior UL (${MaestriAPI.esc(mc.unit)})</label>
              <input type="number" step="0.1" id="mcUl" required value="${mc.ul ?? mc.ul_value ?? 0}" />
            </div>
          </div>
          <div class="m-row" style="justify-content:flex-end;margin-top:14px">
            <button type="button" onclick="MaestriAPI.closeModal()">Cancelar</button>
            <button type="submit" class="primary">Salvar</button>
          </div>
        </form>
      `,
      onMount(body, close) {
        body.querySelector("#microEditForm").addEventListener("submit", async (ev) => {
          ev.preventDefault();
          try {
            await MaestriAPI.fetchJson(`/api/maestri/nutrition/micros/${encodeURIComponent(key)}`, {
              method: "PUT",
              body: {
                factor_per_kg: Number(body.querySelector("#mcFactor").value),
                ul_value: Number(body.querySelector("#mcUl").value),
              },
            });
            close();
            MaestriAPI.showToast("Meta de micronutriente atualizada!", "ok");
            await load();
          } catch (err) {
            MaestriAPI.showToast(err.message, "err");
          }
        });
      },
    });
  }

  async function setShoppingDays(days) {
    st.shoppingDays = days;
    await fetchShopping();
    render();
  }

  async function saveBulkStock(foodId) {
    const inp = document.getElementById(`bulkStock_${foodId}`);
    if (!inp) return;
    try {
      await MaestriAPI.fetchJson(`/api/maestri/nutrition/bulk-stock/${encodeURIComponent(foodId)}`, {
        method: "PUT",
        body: { bought_g: Number(inp.value) },
      });
      MaestriAPI.showToast("Estoque de granel atualizado!", "ok");
      await fetchShopping();
      render();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  function setFoodFilter(query, store) {
    if (query !== null) st.foodQuery = query;
    if (store !== null) st.foodStore = store;
    render();
  }

  function openFoodModal(foodId = null) {
    const { esc } = MaestriAPI;
    const f = foodId ? st.foods.find((x) => x.id === foodId) : null;
    const microFields = [
      ["omega3", "Ômega-3 (g)"], ["calcium", "Cálcio (mg)"], ["iron", "Ferro (mg)"],
      ["magnesium", "Magnésio (mg)"], ["potassium", "Potássio (mg)"], ["zinc", "Zinco (mg)"],
      ["sodium", "Sódio (mg)"], ["vit_c", "Vit. C (mg)"], ["vit_d", "Vit. D (mcg)"],
      ["vit_b12", "Vit. B12 (mcg)"], ["vit_a", "Vit. A (mcg)"], ["folate", "Folato (mcg)"],
      ["vit_e", "Vit. E (mg)"],
    ];
    MaestriAPI.openModal({
      title: f ? `Editar Alimento: ${f.name}` : "Novo Alimento (por 100g pronto)",
      size: "lg",
      html: `
        <form id="foodCrudForm">
          <div class="form-grid" style="grid-template-columns:repeat(auto-fit,minmax(160px,1fr))">
            <div class="field" style="grid-column:span 2">
              <label>Nome *</label>
              <input type="text" id="fdName" required value="${esc(f?.name || "")}" />
            </div>
            <div class="field">
              <label>ID (slug)</label>
              <input type="text" id="fdId" value="${esc(f?.id || "")}" ${f ? "readonly" : ""} placeholder="auto se vazio" />
            </div>
            <div class="field">
              <label>Loja</label>
              <select id="fdStore">
                ${["Mercado", "Feira", "Granel"].map((s) => `<option value="${s}" ${(f?.store || "Mercado") === s ? "selected" : ""}>${s}</option>`).join("")}
              </select>
            </div>
            <div class="field">
              <label>Unidade Compra</label>
              <select id="fdUnit">
                <option value="kg" ${(f?.unit || "kg") === "kg" ? "selected" : ""}>kg</option>
                <option value="un" ${f?.unit === "un" ? "selected" : ""}>un</option>
              </select>
            </div>
            <div class="field">
              <label>Preço (R$)</label>
              <input type="number" step="0.01" id="fdPrice" required value="${f?.price ?? 0}" />
            </div>
            <div class="field">
              <label>Fator Rendimento (yield)</label>
              <input type="number" step="0.05" id="fdYield" required value="${f?.yield_factor ?? 1}" />
            </div>
            <div class="field">
              <label>Peso por unidade (g)</label>
              <input type="number" step="1" id="fdUnitW" required value="${f?.unit_weight_g ?? 1000}" />
            </div>
            <div class="field"><label>Kcal / 100g</label><input type="number" step="0.1" id="fdKcal" value="${f?.kcal ?? 0}" /></div>
            <div class="field"><label>Proteína (g)</label><input type="number" step="0.1" id="fdProt" value="${f?.protein ?? 0}" /></div>
            <div class="field"><label>Carboidrato (g)</label><input type="number" step="0.1" id="fdCarb" value="${f?.carbs ?? 0}" /></div>
            <div class="field"><label>Gordura (g)</label><input type="number" step="0.1" id="fdFat" value="${f?.fat ?? 0}" /></div>
            <div class="field"><label>Fibras (g)</label><input type="number" step="0.1" id="fdFiber" value="${f?.fiber ?? 0}" /></div>
          </div>

          <details style="margin-top:12px">
            <summary style="cursor:pointer;font-size:0.84rem;color:var(--accent);font-weight:600">Micronutrientes por 100g (opcional)</summary>
            <div class="form-grid" style="grid-template-columns:repeat(auto-fit,minmax(140px,1fr));margin-top:10px">
              ${microFields.map(([k, lbl]) => `
                <div class="field">
                  <label>${lbl}</label>
                  <input type="number" step="0.01" id="fd_${k}" value="${f?.[k] ?? 0}" />
                </div>
              `).join("")}
            </div>
          </details>

          <div class="m-row" style="justify-content:flex-end;margin-top:14px">
            <button type="button" onclick="MaestriAPI.closeModal()">Cancelar</button>
            <button type="submit" class="primary">Salvar Alimento</button>
          </div>
        </form>
      `,
      onMount(body, close) {
        body.querySelector("#foodCrudForm").addEventListener("submit", async (ev) => {
          ev.preventDefault();
          const payload = {
            id: body.querySelector("#fdId").value.trim() || undefined,
            name: body.querySelector("#fdName").value.trim(),
            store: body.querySelector("#fdStore").value,
            unit: body.querySelector("#fdUnit").value,
            price: Number(body.querySelector("#fdPrice").value),
            yield_factor: Number(body.querySelector("#fdYield").value),
            unit_weight_g: Number(body.querySelector("#fdUnitW").value),
            kcal: Number(body.querySelector("#fdKcal").value),
            protein: Number(body.querySelector("#fdProt").value),
            carbs: Number(body.querySelector("#fdCarb").value),
            fat: Number(body.querySelector("#fdFat").value),
            fiber: Number(body.querySelector("#fdFiber").value),
          };
          microFields.forEach(([k]) => {
            payload[k] = Number(body.querySelector(`#fd_${k}`).value || 0);
          });
          try {
            if (f) {
              await MaestriAPI.fetchJson(`/api/maestri/nutrition/foods/${encodeURIComponent(f.id)}`, { method: "PUT", body: payload });
            } else {
              await MaestriAPI.fetchJson("/api/maestri/nutrition/foods", { method: "POST", body: payload });
            }
            st.shopping = null;
            close();
            MaestriAPI.showToast("Alimento salvo!", "ok");
            await load();
          } catch (err) {
            MaestriAPI.showToast(err.message, "err");
          }
        });
      },
    });
  }

  async function deleteFood(foodId) {
    if (!confirm("Remover este alimento da base? Itens no plano vinculados a ele também podem ser removidos.")) return;
    try {
      await MaestriAPI.fetchJson(`/api/maestri/nutrition/foods/${encodeURIComponent(foodId)}`, { method: "DELETE" });
      st.shopping = null;
      MaestriAPI.showToast("Alimento removido.", "ok");
      await load();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  async function startBrotoBatch() {
    const broto = st.prep.find((p) => p.id === "broto_lentilha");
    const pState = broto ? (broto.state || safeJsonParse(broto.state_json, {})) : {};
    if (Array.isArray(pState.steps)) pState.steps.forEach((s) => { s.done = false; });
    try {
      await MaestriAPI.fetchJson("/api/maestri/nutrition/prep/broto_lentilha", {
        method: "PUT",
        body: { started_at: new Date().toISOString(), state: pState },
      });
      MaestriAPI.showToast("Lote de germinação iniciado (48–60h)!", "ok");
      await fetchPrep();
      render();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  async function resetBrotoBatch() {
    const broto = st.prep.find((p) => p.id === "broto_lentilha");
    const pState = broto ? (broto.state || safeJsonParse(broto.state_json, {})) : {};
    if (Array.isArray(pState.steps)) pState.steps.forEach((s) => { s.done = false; });
    try {
      await MaestriAPI.fetchJson("/api/maestri/nutrition/prep/broto_lentilha", {
        method: "PUT",
        body: { reset_timer: true, started_at: null, state: pState },
      });
      await fetchPrep();
      render();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  async function toggleBrotoStep(idx, checked) {
    const broto = st.prep.find((p) => p.id === "broto_lentilha");
    if (!broto) return;
    const pState = broto.state || safeJsonParse(broto.state_json, {});
    if (pState.steps && pState.steps[idx]) pState.steps[idx].done = checked;
    try {
      await MaestriAPI.fetchJson("/api/maestri/nutrition/prep/broto_lentilha", {
        method: "PUT",
        body: { started_at: broto.started_at, state: pState },
      });
      await fetchPrep();
      render();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  async function togglePrepDone(prepId, checked) {
    const pr = st.prep.find((p) => p.id === prepId);
    if (!pr) return;
    const pState = pr.state || safeJsonParse(pr.state_json, {});
    pState.done = checked;
    try {
      await MaestriAPI.fetchJson(`/api/maestri/nutrition/prep/${encodeURIComponent(prepId)}`, {
        method: "PUT",
        body: { state: pState },
      });
      await fetchPrep();
      render();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  /* ---------- AI SHORTCUTS ---------- */

  async function runAiMicroOptimize() {
    try {
      MaestriAPI.showToast("Analisando micronutrientes com Gemini...", "info");
      st.aiMicroResult = await MaestriAPI.fetchJson("/api/maestri/ai/micro-optimize", {
        method: "POST",
        body: { force_refresh: false },
      });
      render();
    } catch (err) {
      MaestriAPI.showToast(`IA Micros: ${err.message}`, "err");
    }
  }

  async function runAiSwap(foodId) {
    const reason = prompt("Motivo da troca (opcional, ex.: preço alto, enjoei, sem estoque):", "economizar mantendo macros");
    if (reason === null) return;
    try {
      MaestriAPI.showToast("Consultando substituição econômica...", "info");
      st.aiSwapResult = await MaestriAPI.fetchJson("/api/maestri/ai/nutrition-swap", {
        method: "POST",
        body: { food_id: foodId, reason: reason.trim() },
      });
      render();
    } catch (err) {
      MaestriAPI.showToast(`IA Troca: ${err.message}`, "err");
    }
  }

  async function runAiNightHunger() {
    const ctx = document.getElementById("nightHungerContext")?.value.trim() || "";
    try {
      MaestriAPI.showToast("Consultando Quíron AI sobre Fome Noturna...", "info");
      st.aiNightResult = await MaestriAPI.fetchJson("/api/maestri/ai/night-hunger", {
        method: "POST",
        body: { context_note: ctx },
      });
      render();
    } catch (err) {
      MaestriAPI.showToast(`IA Fome Noturna: ${err.message}`, "err");
    }
  }

  function toggleSaladGroup(mealKey) {
    st.expandedSalads[mealKey] = !st.expandedSalads[mealKey];
    render();
  }

  async function toggleMealItemEnabled(itemId, enabled) {
    try {
      await MaestriAPI.fetchJson(`/api/maestri/nutrition/meal-plan/${itemId}`, {
        method: "PUT",
        body: { enabled: Boolean(enabled) },
      });
      MaestriAPI.showToast(
        enabled ? "Item marcado como disponível." : "Item marcado como em falta — macros e micros recalculados.",
        enabled ? "ok" : "warn"
      );
      await load();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  async function restoreMealItems(mealKey) {
    const meals = (st.overview && st.overview.meals) || [];
    const meal = meals.find((m) => m.meal_key === mealKey);
    if (!meal) return;
    const disabled = (meal.items || []).filter((i) => !SALAD_MIX_IDS.has(i.food_id) && i.enabled === false);
    if (!disabled.length) return;
    try {
      await Promise.all(
        disabled.map((i) =>
          MaestriAPI.fetchJson(`/api/maestri/nutrition/meal-plan/${i.id}`, {
            method: "PUT",
            body: { enabled: true },
          })
        )
      );
      MaestriAPI.showToast("Itens da refeição restaurados!", "ok");
      await load();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  function askAiMissingItem(foodName, mealName, qtyLabel) {
    if (window.MaestriFab) {
      window.MaestriFab.open({
        mode: "nutricao",
        focusContext: { missing_food: foodName, meal: mealName, qty: qtyLabel },
        focusLabel: `Sem ${foodName} (${mealName})`,
        prefill: `Não tenho ${foodName} (${qtyLabel}) para o ${mealName} hoje. Sugira uma substituição econômica com o que tenho na base ou ajuste a refeição para manter minhas metas de macros e micros.`,
        autoSend: true,
      });
    } else {
      MaestriAPI.switchTab("copilot");
    }
  }

  async function toggleSaladItem(foodId, enabled, mealKey) {
    try {
      await MaestriAPI.fetchJson("/api/maestri/nutrition/salad/availability", {
        method: "POST",
        body: { food_id: foodId, enabled: Boolean(enabled), meal_key: mealKey, sync_all_meals: true },
      });
      MaestriAPI.showToast(
        enabled ? "Item marcado como disponível na salada." : "Item marcado como em falta — macros e micros recalculados.",
        enabled ? "ok" : "warn"
      );
      await load();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  async function restoreAllSaladItems() {
    try {
      await MaestriAPI.fetchJson("/api/maestri/nutrition/salad/availability", {
        method: "POST",
        body: { food_ids: Array.from(SALAD_MIX_IDS), enabled: true, sync_all_meals: true },
      });
      st.aiSaladResult = null;
      MaestriAPI.showToast("Todos os itens da Salada Mix marcados como disponíveis!", "ok");
      await load();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  async function runAiSaladAdjust(mealKey = "almoco") {
    const meals = (st.overview && st.overview.meals) || [];
    const targetMeal = meals.find((m) => m.meal_key === mealKey) || meals.find((m) => m.meal_key === "almoco") || meals[0];
    const saladItems = ((targetMeal && targetMeal.items) || []).filter((i) => SALAD_MIX_IDS.has(i.food_id));
    const missingIds = saladItems.filter((i) => i.enabled === false).map((i) => i.food_id);
    const availIds = saladItems.filter((i) => i.enabled !== false).map((i) => i.food_id);

    st.aiSaladBusy = true;
    render();
    try {
      MaestriAPI.showToast("Analisando Salada Mix com Quíron AI...", "info");
      st.aiSaladResult = await MaestriAPI.fetchJson("/api/maestri/ai/salad-adjust", {
        method: "POST",
        body: { missing_food_ids: missingIds, available_food_ids: availIds, meal_key: mealKey },
      });
      render();
      setTimeout(() => {
        const box = document.getElementById("saladAiResultBox");
        if (box) box.scrollIntoView({ behavior: "smooth", block: "nearest" });
      }, 60);
    } catch (err) {
      MaestriAPI.showToast(`IA Salada: ${err.message}`, "err");
    } finally {
      st.aiSaladBusy = false;
      render();
    }
  }

  async function applyAiSaladAdjustments() {
    const adjs = st.aiSaladResult && st.aiSaladResult.data && st.aiSaladResult.data.portion_adjustments;
    if (!Array.isArray(adjs) || !adjs.length) {
      MaestriAPI.showToast("Nenhum ajuste de porção para aplicar.", "warn");
      return;
    }
    const payload = adjs
      .filter((a) => a.food_id && Number(a.suggested_qty_g) > 0)
      .map((a) => ({ food_id: a.food_id, new_base_qty: Number(a.suggested_qty_g) }));
    try {
      const res = await MaestriAPI.fetchJson("/api/maestri/nutrition/salad/apply-adjustments", {
        method: "POST",
        body: { adjustments: payload },
      });
      MaestriAPI.showToast(`Porções atualizadas em Almoço e Jantar (${res.applied_count} itens)!`, "ok");
      await load();
    } catch (err) {
      MaestriAPI.showToast(`Erro ao aplicar ajustes: ${err.message}`, "err");
    }
  }

  /* ---------- NOVOS FLUXOS QUÍRON AI (AUDITORIA, REFEIÇÃO IA, COMPRAS IA) ---------- */

  function renderAiAuditBox(res) {
    const { esc, fmt } = MaestriAPI;
    const d = res?.data || {};
    const actions = d.recommended_actions || [];
    const sc = Number(d.day_score || 0);
    return `
      <div class="m-card-tight" style="margin-top:10px;border-color:rgba(212,163,89,0.36);background:var(--surface-2)">
        <div class="m-row-between" style="margin-bottom:6px;gap:6px;flex-wrap:wrap">
          <div class="m-row" style="gap:6px">
            <span class="m-badge ${sc >= 8.5 ? "ok" : sc >= 7 ? "info" : "warn"}">Nota do Dia: ${fmt.num(sc, 1)}/10</span>
            <strong>${esc(d.headline || "Auditoria Diária Quíron AI")}</strong>
          </div>
          <span class="m-xs">${res.offline ? "Análise Local" : esc(res.model_used || "Quíron AI")}</span>
        </div>
        <div class="m-xs" style="color:var(--text-soft);margin-bottom:6px">
          <strong>Macros:</strong> ${esc(d.macro_verdict || "")}<br/>
          <strong>Proteína/Refeição:</strong> ${esc(d.protein_distribution_note || "")}<br/>
          <strong>Custo-Benefício:</strong> ${esc(d.cost_efficiency_note || "")}
        </div>
        ${(d.gaps_and_risks || []).length ? `
          <ul class="m-xs" style="margin:0 0 8px 18px;color:var(--m-gold)">
            ${d.gaps_and_risks.map((g) => `<li>${esc(g)}</li>`).join("")}
          </ul>
        ` : ""}
        ${actions.length ? `
          <div class="m-row" style="gap:6px;flex-wrap:wrap">
            ${actions.map((a, idx) => `
              <button type="button" class="small primary" onclick="MaestriNutrition.applyAiAuditAction(${idx})">⚡ ${esc(a.label)}</button>
            `).join("")}
          </div>
        ` : ""}
      </div>
    `;
  }

  function renderAiSmartMealBox(res) {
    const { esc, fmt } = MaestriAPI;
    const d = res?.data || {};
    const items = d.items || [];
    const tot = d.totals || {};
    return `
      <div class="m-card-tight" style="margin-top:10px;border-color:rgba(78,163,120,0.4);background:var(--surface-2)">
        <div class="m-row-between" style="margin-bottom:6px;gap:6px;flex-wrap:wrap">
          <div class="m-row" style="gap:6px">
            <strong>🍽️ ${esc(d.meal_title || "Refeição Sugerida")}</strong>
            <span class="m-badge info">${fmt.int(tot.kcal)} kcal</span>
            <span class="m-badge ok">P ${fmt.num(tot.protein, 1)}g</span>
            <span class="m-badge warn">C ${fmt.num(tot.carbs, 1)}g</span>
            <span class="m-badge">💰 ${fmt.currency(tot.cost)}</span>
          </div>
          <button type="button" class="small btn-ok" onclick="MaestriNutrition.applySmartMealToPlan()">➕ Adicionar direto na Refeição (${esc(d.target_meal_key || "extra")})</button>
        </div>
        <div class="m-xs" style="color:#cbd5e1;margin-bottom:6px">${esc(d.rationale || "")}</div>
        <div class="m-row" style="gap:5px;flex-wrap:wrap;margin-bottom:6px">
          ${items.map((it) => `
            <span class="m-badge">${esc(it.food_name)}: <strong>${fmt.num(it.qty, it.qty_unit === "un" ? 1 : 0)} ${esc(it.qty_unit)}</strong> (${fmt.num(it.protein, 1)}g P • ${fmt.currency(it.cost)})</span>
          `).join("")}
        </div>
        <div class="m-xs"><strong>Preparo:</strong> ${esc(d.prep_instructions || "")}</div>
      </div>
    `;
  }

  function renderAiShoppingBox(res) {
    const { esc, fmt } = MaestriAPI;
    const d = res?.data || {};
    return `
      <div class="m-card-tight" style="margin-top:10px;border-color:rgba(212,163,89,0.36);background:var(--surface-2)">
        <div class="m-row-between" style="margin-bottom:6px">
          <strong>💸 ${esc(d.headline || "Otimização de Compras (Quíron AI)")}</strong>
          ${d.estimated_savings_brl ? `<span class="m-badge ok">Economia est.: ~${fmt.currency(d.estimated_savings_brl)}</span>` : ""}
        </div>
        <div class="m-grid-2" style="gap:10px">
          <div class="m-xs">
            <strong>Maiores custos &amp; Dicas de Economia:</strong>
            <ul style="margin:4px 0 0 16px;color:#cbd5e1">
              ${(d.top_cost_drivers || []).map((x) => `<li>${esc(x)}</li>`).join("")}
              ${(d.saving_tips || []).map((x) => `<li style="color:#86efac">${esc(x)}</li>`).join("")}
            </ul>
          </div>
          <div class="m-xs">
            <strong>Alertas Granel &amp; Roteiro Meal Prep:</strong>
            <ul style="margin:4px 0 0 16px;color:#cbd5e1">
              ${(d.bulk_stock_alerts || []).map((x) => `<li style="color:var(--m-gold)">${esc(x)}</li>`).join("")}
              ${(d.meal_prep_plan || []).map((x) => `<li>${esc(x)}</li>`).join("")}
            </ul>
          </div>
        </div>
      </div>
    `;
  }

  async function runAiDailyAudit() {
    st.aiBusy = "audit";
    render();
    try {
      st.aiAuditResult = await MaestriAPI.fetchJson("/api/maestri/ai/nutrition/audit-day", {
        method: "POST",
        body: { date: st.date },
      });
      MaestriAPI.showToast("Auditoria do dia concluída!", "ok");
    } catch (err) {
      MaestriAPI.showToast(`Auditoria IA: ${err.message}`, "err");
    } finally {
      st.aiBusy = "";
      render();
    }
  }

  async function applyAiAuditAction(idx) {
    const act = (st.aiAuditResult?.data?.recommended_actions || [])[idx];
    if (!act) return;
    if (!confirm(`Confirmar ajuste sugerido pelo Quíron AI?\n\n${act.label}`)) return;
    try {
      await MaestriAPI.fetchJson("/api/maestri/ai/chat/execute", {
        method: "POST",
        body: { actions: [{ type: act.type, params: act.params }] },
      });
      MaestriAPI.markAllStale();
      MaestriAPI.showToast(`Ajuste aplicado: ${act.label}`, "ok");
      await load();
    } catch (err) {
      MaestriAPI.showToast(`Erro ao aplicar ajuste: ${err.message}`, "err");
    }
  }

  function openSmartMealModal() {
    MaestriAPI.openModal({
      title: "🍽️ Montar Refeição / Fechar Macros (Quíron AI)",
      size: "sm",
      html: `
        <form id="smartMealForm">
          <div class="form-grid">
            <div class="field full">
              <label>O que você precisa?</label>
              <input type="text" id="smPrompt" placeholder="Ex.: Fechar 30g de proteína gastando até R$ 4,00..." />
            </div>
            <div class="field">
              <label>Refeição destino</label>
              <select id="smMealKey">
                <option value="extra">Refeição Extra / Pré-Pós Treino</option>
                <option value="lanche">Lanche / Cuscuz</option>
                <option value="cafe">Café da Manhã</option>
                <option value="almoco">Almoço</option>
                <option value="jantar">Jantar</option>
              </select>
            </div>
            <div class="field">
              <label>Orçamento máximo (R$, opcional)</label>
              <input type="number" step="0.5" min="1" id="smBudget" placeholder="Ex.: 5.00" />
            </div>
          </div>
          <div class="m-row" style="justify-content:flex-end;margin-top:14px;gap:6px">
            <button type="button" onclick="MaestriAPI.closeModal()">Cancelar</button>
            <button type="submit" class="btn-ai">✨ Montar com Base Real</button>
          </div>
        </form>
      `,
      onMount(body, close) {
        body.querySelector("#smartMealForm").addEventListener("submit", async (ev) => {
          ev.preventDefault();
          const bRaw = body.querySelector("#smBudget").value.trim();
          const payload = {
            goal_prompt: body.querySelector("#smPrompt").value.trim(),
            meal_key: body.querySelector("#smMealKey").value,
            budget_max_brl: bRaw ? Number(bRaw) : null,
          };
          close();
          st.aiBusy = "smart_meal";
          render();
          try {
            st.aiSmartMealResult = await MaestriAPI.fetchJson("/api/maestri/ai/nutrition/smart-meal", {
              method: "POST",
              body: payload,
            });
            MaestriAPI.showToast("Refeição montada com sua base real!", "ok");
          } catch (err) {
            MaestriAPI.showToast(err.message, "err");
          } finally {
            st.aiBusy = "";
            render();
          }
        });
      },
    });
  }

  async function applySmartMealToPlan() {
    const d = st.aiSmartMealResult?.data;
    if (!d || !Array.isArray(d.items) || !d.items.length) return;
    if (!confirm(`Confirmar adição de ${d.items.length} item(ns) da refeição "${d.meal_title || "Sugerida"}" ao plano alimentar?`)) return;
    const mkey = d.target_meal_key || "extra";
    const mealNameMap = {
      cafe: "Café da Manhã",
      almoco: "Almoço",
      lanche: "Lanche / Cuscuz",
      jantar: "Jantar",
      extra: d.meal_title || "Extra Quíron AI",
    };
    const actions = d.items.map((it) => ({
      type: "add_meal_item",
      params: {
        meal_key: mkey,
        meal_name: mealNameMap[mkey] || mkey,
        food_id: it.food_id,
        base_qty: it.qty,
        qty_unit: it.qty_unit || "g",
        scale_rule: "fixo",
        is_extra: mkey === "extra",
      },
    }));
    try {
      await MaestriAPI.fetchJson("/api/maestri/ai/chat/execute", {
        method: "POST",
        body: { actions },
      });
      MaestriAPI.markAllStale();
      MaestriAPI.showToast(`${actions.length} item(ns) adicionados ao plano alimentar!`, "ok");
      st.aiSmartMealResult = null;
      await load();
    } catch (err) {
      MaestriAPI.showToast(`Erro ao adicionar refeição: ${err.message}`, "err");
    }
  }

  async function runAiOptimizeShopping() {
    st.aiBusy = "shopping";
    render();
    try {
      st.aiShoppingResult = await MaestriAPI.fetchJson("/api/maestri/ai/nutrition/optimize-shopping", {
        method: "POST",
        body: { days: st.shoppingDays },
      });
      MaestriAPI.showToast("Lista de compras analisada pelo Quíron AI!", "ok");
    } catch (err) {
      MaestriAPI.showToast(`Compras IA: ${err.message}`, "err");
    } finally {
      st.aiBusy = "";
      render();
    }
  }

  async function restockTeaJarQuick(jarId, grams = 50) {
    try {
      await MaestriAPI.fetchJson(`/api/maestri/chadex/jars/${encodeURIComponent(jarId)}/restock`, {
        method: "POST",
        body: { grams_added: Number(grams || 50), source: "shopping_list", notes: "Reposição rápida pela Lista de Compras" },
      });
      MaestriAPI.showToast(`Potinho reposto (+${grams}g) no CháDex!`, "ok");
      MaestriAPI.markAllStale("nutrition");
      await loadShopping();
      render();
    } catch (err) {
      MaestriAPI.showToast(`Erro ao repor potinho: ${err.message}`, "err");
    }
  }

  function openQuironNutriChat() {
    const ov = st.overview || {};
    const prompt = `Estou no modo ${ov.active_mode?.name || "atual"} com ${Math.round(ov.totals?.kcal || 0)}/${Math.round(ov.targets?.kcal || 0)} kcal e ${Number(ov.totals?.protein || 0).toFixed(1)}/${Number(ov.targets?.protein || 0).toFixed(1)}g de proteína (R$ ${Number(ov.totals?.cost_daily || 0).toFixed(2)}/dia). Como posso otimizar meu plano hoje?`;
    if (window.MaestriFab) {
      window.MaestriFab.open({ mode: "nutricao", prompt });
    } else {
      MaestriAPI.switchTab("copilot");
    }
  }

  function askAiFixAttentionMicros() {
    const micros = (st.overview && st.overview.micros) || [];
    const low = micros.filter((m) => String(m.status || "").toUpperCase().includes("ATEN"));
    const listStr = low.map((m) => `${m.name} (${Math.round(m.pct || 0)}%)`).join(", ") || "micronutrientes abaixo da meta";
    const prompt = `Meus micronutrientes em ATENÇÃO hoje são: ${listStr}. Sugira ajustes baratos (ou cadastre e adicione alimentos econômicos da feira/granel) sem estourar minhas calorias.`;
    if (window.MaestriFab) {
      window.MaestriFab.open({ mode: "nutricao", prompt });
    } else {
      MaestriAPI.switchTab("copilot");
    }
  }

  window.addEventListener("maestri:ai-status", () => {
    if (MaestriAPI.state.activeTab === "nutrition" && st.overview) render();
  });

  window.MaestriNutrition = {
    load,
    switchSubtab,
    changeDate,
    activateMode,
    toggleAutoScale,
    toggleMealLog,
    toggleMealItemEnabled,
    restoreMealItems,
    askAiMissingItem,
    toggleSaladGroup,
    toggleSaladItem,
    restoreAllSaladItems,
    runAiSaladAdjust,
    applyAiSaladAdjustments,
    openModeModal,
    openMealItemModal,
    deleteMealItem,
    openMicroEditModal,
    setShoppingDays,
    saveBulkStock,
    setFoodFilter,
    openFoodModal,
    deleteFood,
    startBrotoBatch,
    resetBrotoBatch,
    toggleBrotoStep,
    togglePrepDone,
    runAiMicroOptimize,
    runAiSwap,
    runAiNightHunger,
    runAiDailyAudit,
    applyAiAuditAction,
    openSmartMealModal,
    applySmartMealToPlan,
    runAiOptimizeShopping,
    openQuironNutriChat,
    askAiFixAttentionMicros,
    restockTeaJarQuick,
  };
})();
