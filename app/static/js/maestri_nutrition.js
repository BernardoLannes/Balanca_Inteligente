/* ==========================================================================
   Alimentação — Hoje, Cardápio fixo, Vitaminas, Compras e Alimentos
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
    foodQuery: "",
    foodStore: "",
    microFilter: "all",
    aiMicroResult: null,
    aiNightResult: null,
    aiSwapResult: null,
    aiSaladResult: null,
    aiAuditResult: null,
    aiSmartMealResult: null,
    aiShoppingResult: null,
    aiBusy: "",
    aiSaladBusy: false,
    rebalanceBusy: false,
    expandedSalads: {},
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

  const SCALE_RULE_LABELS = {
    fixo: "Fixo",
    proteina: "Proteína",
    carbo: "Carboidrato",
    gordura: "Gordura",
    calorias: "Calorias",
  };

  function container() {
    return document.getElementById("view-nutrition");
  }

  async function load() {
    if (!st.date) st.date = MaestriAPI.fmt.todayIso();
    const el = container();
    if (!el) return;
    if (!st.overview) {
      el.innerHTML = MaestriAPI.skeletonHtml(3);
    }
    try {
      const [ov, foods] = await Promise.all([
        MaestriAPI.fetchJson(`/api/maestri/nutrition/overview?date=${encodeURIComponent(st.date)}`),
        MaestriAPI.fetchJson("/api/maestri/nutrition/foods").catch(() => []),
      ]);
      st.overview = ov;
      st.foods = Array.isArray(foods) ? foods : (foods.items || foods.foods || []);
      if (st.subtab === "shopping") await fetchShopping();
      render();
    } catch (err) {
      el.innerHTML = `<div class="m-card"><div class="m-alert m-alert-danger">${MaestriAPI.esc(err.message)}</div></div>`;
    }
  }

  async function fetchShopping() {
    try {
      st.shopping = await MaestriAPI.fetchJson(`/api/maestri/nutrition/shopping?days=${st.shoppingDays}`);
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  async function switchSubtab(tab) {
    st.subtab = tab === "prep" ? "plan" : tab;
    if (st.subtab === "shopping" && !st.shopping) await fetchShopping();
    render();
  }

  function render() {
    const el = container();
    if (!el || !st.overview) return;
    const { esc } = MaestriAPI;

    const tabs = [
      { id: "plan", label: "Hoje" },
      { id: "template", label: "Cardápio" },
      { id: "micros", label: "Vitaminas" },
      { id: "shopping", label: "Compras" },
      { id: "foods", label: "Alimentos" },
    ];
    if (!tabs.some((t) => t.id === st.subtab)) st.subtab = "plan";

    let content = "";
    if (st.subtab === "plan") content = renderPlanTab();
    else if (st.subtab === "template") content = renderTemplateTab();
    else if (st.subtab === "micros") content = renderMicrosTab();
    else if (st.subtab === "shopping") content = renderShoppingTab();
    else if (st.subtab === "foods") content = renderFoodsTab();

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
  }

  /* ---------- SUB-ABA 1: HOJE ---------- */

  function renderPlanTab() {
    const { esc, fmt, aiBtnAttrs, renderAiResultHtml } = MaestriAPI;
    const ov = st.overview;
    const activeMode = ov.active_mode || {};
    const targets = ov.targets || {};
    const totals = ov.totals || {};
    const consumed = ov.consumed_totals || { kcal: 0, protein: 0, carbs: 0, fat: 0, fiber: 0, cost_daily: 0 };
    const remaining = ov.remaining_to_target || {};
    const projDiff = ov.projected_diff || {};
    const offDietItems = ov.off_diet_items || [];
    const offDietTot = ov.off_diet_totals || { kcal: 0, protein: 0, carbs: 0, fat: 0 };
    const meals = ov.meals || [];
    const nh = ov.night_hunger || {};
    const autoOn = Boolean(ov.auto_scale_enabled);
    const todayIso = fmt.todayIso();
    const isToday = st.date === todayIso;
    const openCount = Number(ov.open_meals_count ?? meals.filter((m) => !m.completed).length);
    const projKcalDiff = Math.round(Number(projDiff.kcal ?? (Number(totals.kcal || 0) - Number(targets.kcal || 0))));
    const needsRebalance = openCount > 0 && Math.abs(projKcalDiff) >= 80;

    const macroCards = [
      { label: "Calorias", eaten: consumed.kcal, proj: totals.kcal, tgt: targets.kcal, rem: remaining.kcal, unit: "kcal", dec: 0 },
      { label: "Proteína", eaten: consumed.protein, proj: totals.protein, tgt: targets.protein, rem: remaining.protein, unit: "g", dec: 1 },
      { label: "Carboidratos", eaten: consumed.carbs, proj: totals.carbs, tgt: targets.carbs, rem: remaining.carbs, unit: "g", dec: 1 },
      { label: "Gorduras", eaten: consumed.fat, proj: totals.fat, tgt: targets.fat, rem: remaining.fat, unit: "g", dec: 1 },
      { label: "Fibras", eaten: consumed.fiber, proj: totals.fiber, tgt: targets.fiber, rem: remaining.fiber, unit: "g", dec: 1 },
    ];

    return `
      <!-- Resumo do Dia -->
      <div class="m-card">
        <div class="m-row-between" style="margin-bottom:14px;gap:10px">
          <div class="m-row" style="gap:8px;flex-wrap:wrap">
            <div class="q-date-nav">
              <button type="button" class="small ghost" title="Dia anterior" onclick="MaestriNutrition.shiftDate(-1)">&lsaquo;</button>
              <input type="date" id="nutDateInput" value="${esc(st.date)}" aria-label="Data" onchange="MaestriNutrition.changeDate(this.value)" />
              <button type="button" class="small ghost" title="Próximo dia" onclick="MaestriNutrition.shiftDate(1)">&rsaquo;</button>
              ${!isToday ? `<button type="button" class="small" onclick="MaestriNutrition.goToday()">Hoje</button>` : ""}
            </div>
            <span class="m-badge ${ov.adherence_pct >= 75 ? "ok" : ""}">
              ${ov.completed_meals || 0}/${ov.total_meals || 0} feitas
            </span>
            <button type="button" class="chip" title="Mudar modo no Cardápio" onclick="MaestriNutrition.switchSubtab('template')">
              ${esc(activeMode.name || "Plano")} · ${fmt.currency(totals.cost_daily)}/dia
            </button>
          </div>
          <div class="m-row" style="gap:6px">
            <button type="button" class="small primary" onclick="MaestriNutrition.openOffDietModal()">+ Fora da dieta</button>
            <button type="button" class="small" onclick="MaestriNutrition.openQuironTodayChat()">Falar sobre hoje</button>
            <button type="button" class="small ghost" ${aiBtnAttrs("Avaliar dia")} onclick="MaestriNutrition.runAiDailyAudit()">
              ${st.aiBusy === "audit" ? "Avaliando..." : "Avaliar dia"}
            </button>
          </div>
        </div>

        <!-- Macros: Consumido (sólido) + Previsto nas abertas (suave) vs Meta -->
        <div class="m-grid-5">
          ${macroCards.map((mc) => {
            const tgt = Math.max(1, Number(mc.tgt || 0));
            const eatenPct = Math.min(100, Math.max(0, Math.round((Number(mc.eaten || 0) / tgt) * 100)));
            const projPct = Math.min(100, Math.max(0, Math.round((Number(mc.proj || 0) / tgt) * 100)));
            const over = Number(mc.proj || 0) > tgt * 1.12 && mc.label !== "Fibras";
            const lowProt = Number(mc.proj || 0) < tgt * 0.82 && mc.label === "Proteína";
            const stateCls = over ? "err" : (lowProt ? "warn" : "");
            const remVal = Number(mc.rem ?? (tgt - Number(mc.eaten || 0)));
            return `
              <div class="m-card-tight">
                <div class="m-row-between">
                  <span class="q-metric-label">${mc.label}</span>
                  <span class="m-xs m-num">${Math.round((Number(mc.eaten || 0) / tgt) * 100)}%</span>
                </div>
                <div class="m-num" style="font-size:1.05rem;font-weight:650;margin:4px 0 2px">
                  ${fmt.num(mc.eaten, mc.dec)} <span class="m-xs">/ ${fmt.num(mc.tgt, mc.dec)} ${mc.unit}</span>
                </div>
                <div class="m-xs m-num" style="margin-bottom:6px">
                  ${remVal > 0 ? `Falta ${fmt.num(remVal, mc.dec)}` : `Passou ${fmt.num(Math.abs(remVal), mc.dec)}`} · Prev. ${fmt.num(mc.proj, mc.dec)}
                </div>
                <div class="q-dual-progress" title="Sólido: já consumido · Claro: previsto com refeições abertas">
                  <div class="q-dual-projected ${stateCls}" style="width:${projPct}%"></div>
                  <div class="q-dual-consumed ${stateCls}" style="width:${eatenPct}%"></div>
                </div>
              </div>
            `;
          }).join("")}
        </div>

        <div class="q-day-summary-strip">
          <div>
            <strong>Consumido:</strong> <span class="m-num">${fmt.int(consumed.kcal)} kcal</span> (P ${fmt.num(consumed.protein, 0)}g)
            ${offDietItems.length ? ` · <span style="color:var(--warning)">Fora da dieta: +${fmt.int(offDietTot.kcal)} kcal</span>` : ""}
            · <strong>Previsto do dia:</strong> <span class="m-num">${fmt.int(totals.kcal)} kcal</span>
            (${projKcalDiff >= 0 ? "+" : ""}${projKcalDiff} kcal vs meta)
          </div>
          <div class="m-row" style="gap:6px">
            ${openCount > 0 ? `
              <button type="button" class="small ${needsRebalance ? "primary" : ""}" ${st.rebalanceBusy ? "disabled" : ""}
                onclick="MaestriNutrition.rebalanceToday()">
                ${st.rebalanceBusy ? "Reajustando..." : "Reequilibrar refeições abertas"}
              </button>
            ` : ""}
            <button type="button" class="small ghost" onclick="MaestriNutrition.openSmartMealModal()">Montar refeição</button>
          </div>
        </div>

        ${st.aiAuditResult ? `<div class="q-divider"></div>${renderAiAuditBox(st.aiAuditResult)}` : ""}
        ${st.aiSmartMealResult ? `<div class="q-divider"></div>${renderAiSmartMealBox(st.aiSmartMealResult)}` : ""}
        ${st.aiSwapResult && st.subtab === "plan" ? `<div class="q-divider"></div>${MaestriAPI.renderAiResultHtml("Sugestão de troca", st.aiSwapResult)}` : ""}
      </div>

      <!-- Refeições do Dia -->
      <div class="m-row-between">
        <div>
          <h2>Refeições de ${isToday ? "hoje" : esc(st.date)}</h2>
          <div class="m-xs">Desmarcar ou editar aqui vale só para hoje e nunca muda refeições já concluídas.</div>
        </div>
        <button type="button" class="small" onclick="MaestriNutrition.switchSubtab('template')">Editar cardápio fixo</button>
      </div>

      <div class="m-grid-2">
        ${meals.map((meal) => renderMealCard(meal, autoOn)).join("")}
      </div>

      ${st.aiSaladResult ? `
        <div id="saladAiResultBox">
          ${MaestriAPI.renderAiResultHtml("Ajuste da salada", st.aiSaladResult, {
            retryOnClick: "MaestriNutrition.runAiSaladAdjust('almoco')",
            applySaladOnClick: "MaestriNutrition.applyAiSaladAdjustments()",
          })}
        </div>
      ` : ""}

      <!-- Fora da dieta (Hoje) -->
      <div class="m-card">
        <div class="m-card-head">
          <div>
            <h2>Fora da dieta</h2>
            <div class="m-xs">Registre o que saiu do plano hoje para acompanhar o saldo real e reequilibrar o resto do dia.</div>
          </div>
          <div class="m-row" style="gap:6px">
            ${offDietItems.length ? `<span class="m-badge warn">+${fmt.int(offDietTot.kcal)} kcal</span>` : ""}
            <button type="button" class="small primary" onclick="MaestriNutrition.openOffDietModal()">+ Registrar</button>
          </div>
        </div>

        ${offDietItems.length ? `
          <div>
            ${offDietItems.map((od) => `
              <div class="q-offdiet-row">
                <div style="min-width:0;flex:1">
                  <div class="m-row" style="gap:6px">
                    ${od.eaten_at ? `<span class="q-meal-time-pill">${esc(od.eaten_at)}</span>` : ""}
                    <strong>${esc(od.name)}</strong>
                    ${od.qty_desc ? `<span class="m-xs">(${esc(od.qty_desc)})</span>` : ""}
                  </div>
                  <div class="m-xs m-num" style="margin-top:2px">
                    ${fmt.int(od.kcal)} kcal · P ${fmt.num(od.protein, 1)}g · C ${fmt.num(od.carbs, 1)}g · G ${fmt.num(od.fat, 1)}g
                    ${od.notes ? ` · ${esc(od.notes)}` : ""}
                  </div>
                </div>
                <button type="button" class="small danger" title="Remover" onclick="MaestriNutrition.deleteOffDiet(${Number(od.id)})">&times;</button>
              </div>
            `).join("")}
          </div>
          <div class="m-row-between" style="margin-top:12px;padding-top:10px;border-top:1px solid var(--border)">
            <span class="m-xs m-num">
              Total fora da dieta: <strong>${fmt.int(offDietTot.kcal)} kcal</strong> · P ${fmt.num(offDietTot.protein, 1)}g · C ${fmt.num(offDietTot.carbs, 1)}g · G ${fmt.num(offDietTot.fat, 1)}g
            </span>
            <div class="m-row" style="gap:6px">
              ${openCount > 0 ? `<button type="button" class="small" onclick="MaestriNutrition.rebalanceToday()">Reequilibrar abertas</button>` : ""}
              <button type="button" class="small btn-ai" onclick="MaestriNutrition.openQuironTodayChat()">Ajustar com Quíron</button>
            </div>
          </div>
        ` : `
          <div class="m-row-between" style="gap:10px">
            <span class="m-muted" style="font-size:13px">Nenhum item fora da dieta registrado neste dia.</span>
            <button type="button" class="small ghost" onclick="MaestriNutrition.openQuironTodayChat()">Contar ao Quíron no chat</button>
          </div>
        `}
      </div>

      <!-- Fome à noite (discreto, recolhido) -->
      <details class="q-disclosure" ${st.aiNightResult ? "open" : ""}>
        <summary>
          <span>Fome à noite</span>
          <span class="m-xs">Chás sem cafeína e opções leves</span>
        </summary>
        <div class="q-disclosure-body">
          <div class="m-grid-2" style="margin-bottom:12px">
            <div>
              <div class="q-metric-label" style="margin-bottom:6px">1. Chá sem cafeína</div>
              <div class="m-xs" style="line-height:1.5;margin-bottom:8px">
                ${(nh.recommended_teas || []).length
                  ? (nh.recommended_teas || []).slice(0, 3).map((t) => esc(typeof t === "string" ? t : (t.name || t.blend_name || ""))).join(" · ")
                  : "Sobremesa Noturna, Camomila com Erva-Doce ou Capim-Limão com Hortelã."}
              </div>
              <button type="button" class="small" onclick="MaestriChadex && MaestriChadex.openNightHungerShortcut(false)">Ver chás anti-fome</button>
            </div>
            <div>
              <div class="q-metric-label" style="margin-bottom:6px">2. Opções leves</div>
              <div class="m-xs" style="line-height:1.55">
                ${(nh.emergency_snacks || []).length
                  ? (nh.emergency_snacks || []).map((sn) => `${esc(sn.name || sn.label || sn)}${sn.kcal ? ` (${sn.kcal} kcal)` : ""}`).join(" · ")
                  : "1 ovo cozido (~73 kcal) · 100g salada com limão (~20 kcal) · 15g leite em pó morno (~75 kcal)"}
              </div>
            </div>
          </div>
          <div class="m-row" style="gap:8px">
            <input type="text" id="nightHungerContext" placeholder="Ex.: Vontade de doce depois do jantar, 22h30..." style="flex:1;min-width:200px" />
            <button type="button" class="small btn-ai" ${aiBtnAttrs("Pedir sugestão")} onclick="MaestriNutrition.runAiNightHunger()">Pedir sugestão</button>
          </div>
          ${st.aiNightResult ? `<div style="margin-top:12px">${renderAiResultHtml("Sugestão para fome à noite", st.aiNightResult)}</div>` : ""}
        </div>
      </details>
    `;
  }

  function renderSingleMealItem(it, autoOn, meal) {
    const { esc, fmt, icon } = MaestriAPI;
    const isOn = it.enabled !== false;
    const isCompleted = Boolean(meal && meal.completed);
    const effQty = it.qty ?? it.scaled_qty ?? it.base_qty;
    const unit = it.qty_unit || "g";
    const foodLabel = it.food_name || it.name || it.food_id;

    if (isCompleted) {
      if (!isOn) return "";
      return `
        <div class="q-meal-item-static">
          <div style="min-width:0">
            <div class="m-meal-item-title">
              ${esc(foodLabel)}
              ${it.day_only ? `<span class="m-badge">Só hoje</span>` : ""}
            </div>
            <div class="m-xs m-num">
              ${fmt.int(it.kcal)} kcal · P ${fmt.num(it.protein, 1)}g · C ${fmt.num(it.carbs, 1)}g · G ${fmt.num(it.fat, 1)}g
            </div>
          </div>
          <div class="m-num" style="font-weight:600;white-space:nowrap">
            ${fmt.num(effQty, unit === "un" ? 1 : 0)} ${esc(unit)}
          </div>
        </div>
      `;
    }

    const changed = autoOn && !it.day_edited && it.scale_rule !== "fixo" && Math.abs(Number(effQty) - Number(it.base_qty)) > 0.05;
    const ruleLabel = it.day_only ? "Só hoje" : (it.day_edited ? "Ajustado hoje" : (SCALE_RULE_LABELS[it.scale_rule] || "Fixo"));

    return `
      <div class="m-meal-item ${isOn ? "" : "is-missing"}">
        ${it.day_only ? `
          <div class="m-meal-item-check" style="cursor:default">
            <div style="min-width:0">
              <div class="m-meal-item-title">
                ${esc(foodLabel)} <span class="m-badge info">Só hoje</span>
              </div>
              <div class="m-xs m-num">
                ${fmt.int(it.kcal)} kcal · P ${fmt.num(it.protein, 1)}g · C ${fmt.num(it.carbs, 1)}g · G ${fmt.num(it.fat, 1)}g
              </div>
            </div>
          </div>
        ` : `
          <label class="m-meal-item-check" title="${isOn ? "Desmarcar só hoje" : "Marcar novamente hoje"}">
            <input type="checkbox" ${isOn ? "checked" : ""}
              onchange="MaestriNutrition.toggleTodayItem('${esc(meal.meal_key)}', ${Number(it.id)}, this.checked)" />
            <div style="min-width:0">
              <div class="m-meal-item-title">
                ${esc(foodLabel)}
                ${it.day_edited ? `<span class="m-badge info">Só hoje</span>` : ""}
                ${!isOn ? `<span class="m-badge warn">Sem hoje</span>` : ""}
              </div>
              <div class="m-xs m-num">
                ${fmt.int(it.kcal)} kcal · P ${fmt.num(it.protein, 1)}g · C ${fmt.num(it.carbs, 1)}g · G ${fmt.num(it.fat, 1)}g
              </div>
            </div>
          </label>
        `}
        <div class="m-num" style="text-align:right;font-weight:600;white-space:nowrap">
          ${fmt.num(effQty, unit === "un" ? 1 : 0)} ${esc(unit)}
          <div class="m-xs" style="font-weight:400">${changed ? `base ${fmt.num(it.base_qty, unit === "un" ? 1 : 0)}${esc(unit)} · ` : ""}${esc(ruleLabel)}</div>
        </div>
        <div class="m-row" style="gap:3px;flex-wrap:nowrap">
          ${it.day_only ? `
            <button type="button" class="small danger" title="Remover de hoje" onclick="MaestriNutrition.removeTodayAddedItem('${esc(meal.meal_key)}', '${esc(it.day_added_id)}')">${icon("x", "sm")}</button>
          ` : `
            ${!isOn
              ? `<button type="button" class="small btn-ai" title="Pedir substituição ao Quíron" data-food="${esc(foodLabel)}" data-meal="${esc(meal.meal_name)}" data-qty="${fmt.num(effQty, unit === "un" ? 1 : 0)}${esc(unit)}" onclick="MaestriNutrition.askAiMissingItem(this.dataset.food, this.dataset.meal, this.dataset.qty)">Substituir</button>`
              : `<button type="button" class="small ghost" title="Editar só hoje ou no cardápio" onclick="MaestriNutrition.openMealItemModal(${Number(it.id)}, { defaultScope: 'today', mealKey: '${esc(meal.meal_key)}' })">${icon("edit", "sm")}</button>`}
          `}
        </div>
      </div>
    `;
  }

  function renderSaladMixGroup(meal, saladItems, autoOn) {
    const { esc, fmt, icon } = MaestriAPI;
    const mealKey = meal.meal_key;
    const isCompleted = Boolean(meal.completed);
    const expanded = Boolean(st.expandedSalads[mealKey]);
    const availableItems = saladItems.filter((it) => it.enabled !== false);
    const missingItems = saladItems.filter((it) => it.enabled === false);
    const agg = availableItems.reduce(
      (acc, it) => {
        const g = Number(it.grams ?? it.qty ?? it.scaled_qty ?? it.base_qty ?? 0);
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
      ? `${fmt.int(agg.vegG)}g + ${fmt.int(agg.dressingG)}g molho`
      : (availableItems.length ? "Lote pronto" : "Sem itens");

    const countBadge = missingItems.length > 0
      ? `<span class="m-badge warn">${availableItems.length}/${saladItems.length} (${missingItems.length} sem hoje)</span>`
      : `<span class="m-badge ok">${availableItems.length}/${saladItems.length}</span>`;

    return `
      <div class="m-salad-group ${expanded ? "open" : ""} ${missingItems.length > 0 ? "has-missing" : ""}">
        <button type="button" class="m-salad-head" aria-expanded="${expanded ? "true" : "false"}" onclick="MaestriNutrition.toggleSaladGroup('${esc(mealKey)}')">
          <div style="text-align:left">
            <div style="font-weight:600;display:flex;align-items:center;gap:6px;flex-wrap:wrap">
              <span>Salada pronta</span>
              ${countBadge}
            </div>
            <div class="m-xs m-num">
              ${fmt.int(agg.kcal)} kcal · P ${fmt.num(agg.protein, 1)}g · C ${fmt.num(agg.carbs, 1)}g · Fib ${fmt.num(agg.fiber, 1)}g
            </div>
          </div>
          <div class="m-num" style="text-align:right;font-weight:600">
            ${fmt.int(agg.grams)} g
            <div class="m-xs">${weightSub}</div>
          </div>
          <span class="m-salad-chevron" aria-hidden="true">${expanded ? icon("chevronDown", "sm") : icon("chevronRight", "sm")}</span>
        </button>
        ${expanded ? `
          <div class="m-salad-children">
            ${isCompleted ? `
              ${availableItems.map((it) => `
                <div class="q-meal-item-static">
                  <span>${esc(it.food_name || it.food_id)}</span>
                  <span class="m-num">${fmt.int(it.qty ?? it.base_qty)} g</span>
                </div>
              `).join("")}
            ` : `
              <div class="m-xs" style="margin:2px 0 8px">
                Desmarcar aplica só nas refeições abertas de hoje (não altera refeições concluídas nem amanhã).
              </div>
              ${saladItems.map((it) => {
                const isOn = it.enabled !== false;
                const effQty = it.qty ?? it.scaled_qty ?? it.base_qty;
                return `
                  <div class="m-salad-check-row ${isOn ? "" : "is-missing"}">
                    <label class="m-row" style="gap:8px;cursor:pointer;flex:1;min-width:0">
                      <input type="checkbox" ${isOn ? "checked" : ""}
                        onchange="MaestriNutrition.toggleTodaySaladItem('${esc(it.food_id)}', this.checked, '${esc(mealKey)}')" />
                      <div style="min-width:0">
                        <div class="m-salad-item-name">
                          ${esc(it.food_name || it.food_id)}
                          ${!isOn ? `<span class="m-badge warn" style="margin-left:4px">Sem hoje</span>` : ""}
                        </div>
                        <div class="m-xs m-num">
                          ${fmt.int(it.kcal)} kcal · Fib ${fmt.num(it.fiber, 1)}g
                        </div>
                      </div>
                    </label>
                    <div class="m-num" style="font-weight:600;white-space:nowrap">${fmt.int(effQty)} g</div>
                    <button type="button" class="small ghost" title="Editar porção" onclick="MaestriNutrition.openMealItemModal(${Number(it.id)}, { defaultScope: 'today', mealKey: '${esc(mealKey)}' })">${icon("edit", "sm")}</button>
                  </div>
                `;
              }).join("")}
              <div class="m-salad-actions">
                <button type="button" class="small btn-ai" onclick="MaestriNutrition.runAiSaladAdjust('${esc(mealKey)}')">
                  ${st.aiSaladBusy ? "Analisando..." : (missingItems.length > 0 ? `Ajustar salada (${missingItems.length} em falta)` : "Otimizar salada")}
                </button>
                ${missingItems.length > 0 ? `
                  <button type="button" class="small" onclick="MaestriNutrition.restoreTodaySalad()">Marcar todos hoje</button>
                ` : ""}
              </div>
            `}
          </div>
        ` : ""}
      </div>
    `;
  }

  function renderMealCard(meal, autoOn) {
    const { esc, fmt } = MaestriAPI;
    const mt = meal.totals || {};
    const items = meal.items || [];
    const hasChickenOrPts = items.some((i) => i.original_food_id === "frango" || i.food_id === "frango" || i.food_id === "pts") || meal.meal_key === "almoco" || meal.meal_key === "jantar";

    const saladItems = items.filter((i) => SALAD_MIX_IDS.has(i.food_id));
    const shouldGroupSalad = saladItems.length >= 2;
    let saladRendered = false;
    const renderedRows = [];
    for (const it of items) {
      if (shouldGroupSalad && SALAD_MIX_IDS.has(it.food_id)) {
        if (!saladRendered) {
          renderedRows.push(renderSaladMixGroup(meal, saladItems, autoOn));
          saladRendered = true;
        }
        continue;
      }
      renderedRows.push(renderSingleMealItem(it, autoOn, meal));
    }

    return `
      <div class="m-meal-card ${meal.completed ? "completed" : ""}">
        <div class="m-row-between" style="margin-bottom:8px;gap:6px">
          <div class="m-row" style="gap:8px;flex-wrap:wrap">
            <label class="m-row" style="cursor:pointer;gap:8px">
              <input type="checkbox" ${meal.completed ? "checked" : ""}
                onchange="MaestriNutrition.toggleMealLog('${esc(meal.meal_key)}', { completed: this.checked })" />
              <strong style="font-size:0.95rem">${esc(meal.meal_name)}</strong>
            </label>
            ${meal.completed ? `
              <label class="q-meal-time-pill" title="Horário em que foi feita (clique para ajustar)">
                <span>Feito às</span>
                <input type="time" class="q-meal-time-input" value="${esc(meal.completed_at || "")}"
                  onchange="MaestriNutrition.updateMealTime('${esc(meal.meal_key)}', this.value)" />
              </label>
            ` : (meal.has_day_overrides ? `<span class="m-badge info">Editado só hoje</span>` : "")}
          </div>

          <div class="m-row" style="gap:5px">
            ${meal.completed ? `
              <span class="m-xs" title="Valores congelados no momento da conclusão — edições no cardápio só valem para próximas refeições">Registrada</span>
            ` : `
              ${meal.has_day_overrides ? `
                <button type="button" class="small ghost" title="Voltar ao cardápio padrão só hoje"
                  onclick="MaestriNutrition.restoreTodayMeal('${esc(meal.meal_key)}')">Restaurar</button>
              ` : ""}
              ${hasChickenOrPts ? `
                <button type="button" class="small ${meal.swapped_pts ? "primary" : ""}" title="Trocar frango por proteína de soja (PTS) hoje"
                  onclick="MaestriNutrition.toggleMealLog('${esc(meal.meal_key)}', { swapped_pts: ${!meal.swapped_pts} })">
                  ${meal.swapped_pts ? "PTS hoje" : "Usar PTS"}
                </button>
              ` : ""}
              <button type="button" class="small" onclick="MaestriNutrition.openAddTodayItemModal('${esc(meal.meal_key)}', '${esc(meal.meal_name)}')">+ Só hoje</button>
            `}
          </div>
        </div>

        <div class="m-xs m-num" style="margin-bottom:10px">
          <strong>${fmt.int(mt.kcal)} kcal</strong> · Prot ${fmt.num(mt.protein, 1)}g · Carb ${fmt.num(mt.carbs, 1)}g · Gord ${fmt.num(mt.fat, 1)}g${mt.cost !== undefined ? ` · ${fmt.currency(mt.cost)}` : ""}
        </div>

        <div>
          ${renderedRows.length ? renderedRows.join("") : `<div class="m-muted" style="padding:8px 0">Nenhum item nesta refeição.</div>`}
        </div>
      </div>
    `;
  }

  /* ---------- SUB-ABA 2: CARDÁPIO FIXO ---------- */

  function renderTemplateTab() {
    const { esc, fmt, icon } = MaestriAPI;
    const ov = st.overview;
    const modes = ov.modes || [];
    const activeMode = ov.active_mode || {};
    const autoOn = Boolean(ov.auto_scale_enabled);
    const sf = ov.scale_factors || {};
    const tplMeals = ov.template_meals || ov.meals || [];
    const tplTot = ov.template_totals || ov.totals || {};
    const targets = ov.targets || {};

    return `
      <div class="m-card">
        <div class="m-card-head">
          <div>
            <h2>Cardápio fixo e modo de dieta</h2>
            <div class="m-xs">Alterações aqui valem para refeições abertas e próximos dias. Refeições já concluídas hoje permanecem intactas.</div>
          </div>
          <label class="m-switch" title="Ajusta automaticamente as porções conforme o modo e peso atual">
            <input type="checkbox" ${autoOn ? "checked" : ""} onchange="MaestriNutrition.toggleAutoScale(this.checked)" />
            <span class="m-switch-track"></span>
            <span>${autoOn ? "Ajuste automático" : "Porções fixas"}</span>
          </label>
        </div>

        <div class="chip-group" style="margin-bottom:12px">
          ${modes.map((m) => `
            <button type="button" class="chip ${m.id === activeMode.id ? "active" : ""}" onclick="MaestriNutrition.activateMode('${esc(m.id)}')">
              <span>${esc(m.name)}</span>
              <span class="m-xs">(${m.cal_adjust_pct > 0 ? "+" : ""}${fmt.num(m.cal_adjust_pct, 0)}%)</span>
            </button>
          `).join("")}
          <button type="button" class="chip" onclick="MaestriNutrition.openModeModal()">+ Modo</button>
          ${activeMode.id ? `<button type="button" class="chip" title="Editar modo ativo" onclick="MaestriNutrition.openModeModal('${esc(activeMode.id)}')">${icon("edit", "sm")}</button>` : ""}
        </div>

        <div class="m-row-between m-xs" style="padding-top:10px;border-top:1px solid var(--border)">
          <span class="m-num">
            Total do cardápio: <strong>${fmt.int(tplTot.kcal)} / ${fmt.int(targets.kcal)} kcal</strong> ·
            P ${fmt.num(tplTot.protein, 1)}g · C ${fmt.num(tplTot.carbs, 1)}g · G ${fmt.num(tplTot.fat, 1)}g · ${fmt.currency(tplTot.cost_daily)}/dia
          </span>
          ${autoOn ? `<span class="m-num">Escala: Prot ×${fmt.num(sf.proteina ?? 1, 2)} · Carb ×${fmt.num(sf.carbo ?? 1, 2)} · Gord ×${fmt.num(sf.gordura ?? 1, 2)}</span>` : ""}
        </div>
        ${st.aiSwapResult && st.subtab === "template" ? `<div class="q-divider"></div>${MaestriAPI.renderAiResultHtml("Sugestão de troca", st.aiSwapResult)}` : ""}
      </div>

      <div class="m-row-between">
        <h2>Refeições recorrentes</h2>
        <button type="button" class="small primary" onclick="MaestriNutrition.openMealItemModal(null, { defaultScope: 'template', isExtra: false })">+ Novo item no cardápio</button>
      </div>

      <div class="m-grid-2">
        ${tplMeals.map((meal) => {
          const mt = meal.totals || {};
          return `
            <div class="m-meal-card">
              <div class="m-row-between" style="margin-bottom:8px">
                <strong style="font-size:0.95rem">${esc(meal.meal_name)}</strong>
                <button type="button" class="small" onclick="MaestriNutrition.openMealItemModal(null, { defaultScope: 'template', mealKey: '${esc(meal.meal_key)}', mealName: '${esc(meal.meal_name)}' })">+ Item</button>
              </div>
              <div class="m-xs m-num" style="margin-bottom:10px">
                <strong>${fmt.int(mt.kcal)} kcal</strong> · P ${fmt.num(mt.protein, 1)}g · C ${fmt.num(mt.carbs, 1)}g · G ${fmt.num(mt.fat, 1)}g · ${fmt.currency(mt.cost)}
              </div>
              <div>
                ${(meal.items || []).map((it) => {
                  const unit = it.qty_unit || "g";
                  const isOn = it.enabled !== false;
                  const effQty = it.scaled_qty ?? it.qty ?? it.base_qty;
                  const ruleLbl = SCALE_RULE_LABELS[it.scale_rule] || "Fixo";
                  return `
                    <div class="m-meal-item ${isOn ? "" : "is-missing"}">
                      <label class="m-meal-item-check" title="${isOn ? "Desativar no cardápio fixo" : "Reativar no cardápio fixo"}">
                        <input type="checkbox" ${isOn ? "checked" : ""}
                          onchange="MaestriNutrition.toggleMealItemEnabled(${Number(it.id)}, this.checked)" />
                        <div style="min-width:0">
                          <div class="m-meal-item-title">
                            ${esc(it.food_name || it.food_id)}
                            ${!isOn ? `<span class="m-badge warn">Desativado</span>` : ""}
                          </div>
                          <div class="m-xs m-num">${fmt.int(it.kcal)} kcal · P ${fmt.num(it.protein, 1)}g · C ${fmt.num(it.carbs, 1)}g · G ${fmt.num(it.fat, 1)}g</div>
                        </div>
                      </label>
                      <div class="m-num" style="text-align:right;font-weight:600;white-space:nowrap">
                        ${fmt.num(effQty, unit === "un" ? 1 : 0)} ${esc(unit)}
                        <div class="m-xs" style="font-weight:400">base ${fmt.num(it.base_qty, unit === "un" ? 1 : 0)}${esc(unit)} · ${esc(ruleLbl)}</div>
                      </div>
                      <div class="m-row" style="gap:3px;flex-wrap:nowrap">
                        <button type="button" class="small ghost" title="Sugerir troca" onclick="MaestriNutrition.runAiSwap('${esc(it.food_id)}')">${icon("swap", "sm")}</button>
                        <button type="button" class="small ghost" title="Editar" onclick="MaestriNutrition.openMealItemModal(${Number(it.id)}, { defaultScope: 'today' })">${icon("edit", "sm")}</button>
                        <button type="button" class="small danger" title="Remover do cardápio" onclick="MaestriNutrition.deleteMealItem(${Number(it.id)})">${icon("x", "sm")}</button>
                      </div>
                    </div>
                  `;
                }).join("")}
              </div>
            </div>
          `;
        }).join("")}
      </div>
    `;
  }

  /* ---------- SUB-ABA 3: VITAMINAS E MINERAIS ---------- */

  function setMicroFilter(f) {
    st.microFilter = f || "all";
    render();
  }

  function renderMicrosTab() {
    const { esc, fmt, aiBtnAttrs, renderAiResultHtml, icon } = MaestriAPI;
    const ov = st.overview;
    const micros = ov.micros || [];
    const alerts = ov.smart_alerts || [];

    const statusInfo = (status) => {
      const s = String(status || "").toUpperCase();
      if (s.includes("OTIMO") || s.includes("ÓTIMO")) return { cls: "otimo", bar: "", label: "Ótimo" };
      if (s.includes("ADEQ")) return { cls: "adequado", bar: "", label: "Adequado" };
      if (s.includes("UL") || s.includes("ACIMA")) return { cls: "acima_ul", bar: "err", label: "Acima do limite" };
      return { cls: "atencao", bar: "warn", label: "Baixo" };
    };

    const catLabel = (cat) => {
      if (cat === "vitamina") return "Vitamina";
      if (cat === "acido_graxo") return "Ácido graxo";
      return "Mineral";
    };

    const fmtMicroAmt = (val, unit) => {
      const n = Number(val || 0);
      const dec = unit === "g" ? 2 : (Math.abs(n) >= 100 ? 0 : 1);
      return `${fmt.num(n, dec)} ${unit}`;
    };

    const countOtimo = micros.filter((m) => statusInfo(m.status).cls === "otimo").length;
    const countAdeq = micros.filter((m) => statusInfo(m.status).cls === "adequado").length;
    const countAttn = micros.filter((m) => statusInfo(m.status).cls === "atencao").length;
    const countUl = micros.filter((m) => statusInfo(m.status).cls === "acima_ul").length;

    const dangerAlerts = alerts.filter((a) => (a.severity || "").toLowerCase() === "danger");
    const infoNotes = alerts.filter((a) => ["sodium_salt", "vit_d_sun", "iron_tannins_caffeine"].includes(a.id));

    const filtered = micros.filter((mc) => {
      if (st.microFilter === "attention") {
        const c = statusInfo(mc.status).cls;
        return c === "atencao" || c === "acima_ul";
      }
      if (st.microFilter === "mineral") return mc.category === "mineral";
      if (st.microFilter === "vitamina") return mc.category === "vitamina" || mc.category === "acido_graxo";
      return true;
    });

    const filters = [
      { id: "all", label: `Todos (${micros.length})` },
      { id: "attention", label: `Em atenção (${countAttn + countUl})` },
      { id: "mineral", label: "Minerais" },
      { id: "vitamina", label: "Vitaminas e Ômega-3" },
    ];

    return `
      <div class="m-card">
        <div class="m-card-head" style="margin-bottom:14px">
          <div>
            <h2>Vitaminas e minerais</h2>
            <div class="m-xs">
              Metas para ${fmt.num(ov.weight_kg, 2)} kg em ${esc(ov.date || st.date)} ·
              ${ov.completed_meals || 0}/${ov.total_meals || 0} refeições feitas
            </div>
          </div>
          <div class="m-row" style="gap:6px">
            <button type="button" class="small btn-ai" ${aiBtnAttrs("Sugerir ajustes")} onclick="MaestriNutrition.runAiMicroOptimize()">
              Sugerir ajustes
            </button>
            <button type="button" class="small" onclick="MaestriNutrition.askAiFixAttentionMicros()">
              Corrigir no chat
            </button>
          </div>
        </div>

        <!-- Resumo de Cobertura -->
        <div class="m-grid-4" style="margin-bottom:14px">
          <div class="m-card-tight">
            <div class="q-metric-label">Na meta (≥ 95%)</div>
            <div class="m-num" style="font-size:1.25rem;font-weight:700;margin-top:4px;color:var(--accent)">
              ${countOtimo} <span class="m-xs">/ ${micros.length}</span>
            </div>
          </div>
          <div class="m-card-tight">
            <div class="q-metric-label">Adequados (75–94%)</div>
            <div class="m-num" style="font-size:1.25rem;font-weight:700;margin-top:4px">${countAdeq}</div>
          </div>
          <div class="m-card-tight">
            <div class="q-metric-label">Em atenção (&lt; 75%)</div>
            <div class="m-num" style="font-size:1.25rem;font-weight:700;margin-top:4px;${countAttn > 0 ? "color:var(--warning)" : ""}">${countAttn}</div>
          </div>
          <div class="m-card-tight">
            <div class="q-metric-label">Acima do limite</div>
            <div class="m-num" style="font-size:1.25rem;font-weight:700;margin-top:4px;${countUl > 0 ? "color:var(--danger)" : ""}">${countUl}</div>
          </div>
        </div>

        ${dangerAlerts.length ? `
          <div class="m-stack" style="gap:8px;margin-bottom:14px">
            ${dangerAlerts.map((al) => `
              <div class="m-alert m-alert-danger"><div><strong>${esc(al.title)}:</strong> ${esc(al.message)}</div></div>
            `).join("")}
          </div>
        ` : ""}

        ${st.aiMicroResult ? `<div style="margin-bottom:14px">${renderAiResultHtml("Sugestão para vitaminas e minerais", st.aiMicroResult)}</div>` : ""}

        <!-- Filtros + Legenda -->
        <div class="m-row-between" style="margin-bottom:12px;gap:10px">
          <div class="chip-group">
            ${filters.map((f) => `
              <button type="button" class="chip ${st.microFilter === f.id ? "active" : ""}" onclick="MaestriNutrition.setMicroFilter('${f.id}')">
                ${esc(f.label)}
              </button>
            `).join("")}
          </div>
          <div class="m-xs">Barra sólida: já consumido · Clara: previsto no dia</div>
        </div>

        <div class="table-wrap">
          <table class="m-table-compact q-micro-table">
            <thead>
              <tr>
                <th>Nutriente e principais fontes</th>
                <th>Previsto / Consumido</th>
                <th>Meta e teto</th>
                <th style="min-width:175px">Cobertura</th>
                <th>Situação</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              ${filtered.length ? filtered.map((mc) => {
                const si = statusInfo(mc.status);
                const pct = Number(mc.pct || 0);
                const eatenPct = Number(mc.eaten_pct || 0);
                const diff = Number(mc.deficit || 0);
                const sources = Array.isArray(mc.top_sources) ? mc.top_sources : [];
                const srcText = sources.length
                  ? sources.map((s) => `${esc(s.food_name)} (${fmtMicroAmt(s.amount, mc.unit)})`).join(" · ")
                  : "Sem fonte ativa no plano hoje";
                const diffText = diff >= 0
                  ? `+${fmtMicroAmt(diff, mc.unit)}`
                  : `Falta ${fmtMicroAmt(Math.abs(diff), mc.unit)}`;

                return `
                  <tr>
                    <td class="wrap">
                      <div class="m-row" style="gap:6px">
                        <strong>${esc(mc.name)}</strong>
                        <span class="m-xs" style="opacity:0.7">${catLabel(mc.category)}</span>
                      </div>
                      <div class="m-xs q-micro-sources">${srcText}</div>
                      ${mc.context_note ? `<div class="m-xs q-micro-note">${esc(mc.context_note)}</div>` : ""}
                    </td>
                    <td class="m-num">
                      <div style="font-weight:650">${fmtMicroAmt(mc.consumed, mc.unit)}</div>
                      <div class="m-xs">Feito: ${fmtMicroAmt(mc.eaten ?? 0, mc.unit)}</div>
                    </td>
                    <td class="m-num">
                      <div>${fmtMicroAmt(mc.target, mc.unit)}</div>
                      <div class="m-xs">Máx. ${fmtMicroAmt(mc.ul, mc.unit)}</div>
                    </td>
                    <td>
                      <div class="m-row" style="gap:8px;flex-wrap:nowrap;margin-bottom:4px">
                        <div class="q-dual-progress" style="flex:1" title="Sólido: consumido (${fmt.num(eatenPct, 0)}%) · Claro: previsto (${fmt.num(pct, 0)}%)">
                          <div class="q-dual-projected ${si.bar}" style="width:${Math.min(100, Math.max(0, pct))}%"></div>
                          <div class="q-dual-consumed ${si.bar}" style="width:${Math.min(100, Math.max(0, eatenPct))}%"></div>
                        </div>
                        <span class="m-num m-xs" style="min-width:38px;text-align:right;font-weight:600">${fmt.num(pct, 0)}%</span>
                      </div>
                      <div class="m-xs m-num" style="color:${diff < 0 && si.cls === "atencao" ? "var(--warning)" : "var(--text-tertiary)"}">
                        ${diffText}
                      </div>
                    </td>
                    <td><span class="m-badge ${si.cls}">${si.label}</span></td>
                    <td>
                      <button type="button" class="small ghost" title="Editar meta de ${esc(mc.name)}" onclick="MaestriNutrition.openMicroEditModal('${esc(mc.key)}')">${icon("edit", "sm")}</button>
                    </td>
                  </tr>
                `;
              }).join("") : `
                <tr><td colspan="6" class="m-muted" style="text-align:center;padding:24px">Nenhum nutriente neste filtro.</td></tr>
              `}
            </tbody>
          </table>
        </div>
      </div>

      ${infoNotes.length ? `
        <div class="m-grid-3">
          ${infoNotes.map((al) => `
            <div class="m-card-tight">
              <div class="q-metric-label" style="margin-bottom:5px">${esc(al.title)}</div>
              <div class="m-xs" style="line-height:1.5;color:var(--text-secondary)">${esc(al.message)}</div>
            </div>
          `).join("")}
        </div>
      ` : ""}
    `;
  }

  /* ---------- SUB-ABA 3: COMPRAS ---------- */

  function renderShoppingTab() {
    const { esc, fmt, aiBtnAttrs } = MaestriAPI;
    const sh = st.shopping;
    if (!sh) return MaestriAPI.skeletonHtml(2);

    const market = sh.market_items || [];
    const bulk = sh.bulk_items || [];
    const teaRestock = sh.tea_restock_items || [];

    return `
      <div class="m-card">
        <div class="m-row-between">
          <div class="m-row">
            ${[7, 15, 30].map((d) => `
              <button type="button" class="chip ${st.shoppingDays === d ? "active" : ""}" onclick="MaestriNutrition.setShoppingDays(${d})">${d} dias</button>
            `).join("")}
            <span class="m-xs" style="margin-left:6px">
              Mercado ${fmt.currency(sh.market_total_cost)} · Granel ${fmt.currency(sh.bulk_total_cost)} · <strong>Total ${fmt.currency(sh.grand_total_cost)}</strong>
            </span>
          </div>
          <div class="m-row">
            <button type="button" class="btn-ai small" ${aiBtnAttrs("Otimizar compras")} onclick="MaestriNutrition.runAiOptimizeShopping()">
              ${st.aiBusy === "shopping" ? "Analisando..." : "Otimizar compras"}
            </button>
            <button type="button" class="small" ${aiBtnAttrs("Ler cupom fiscal")} onclick="MaestriCopilot && MaestriCopilot.openReceiptModal({ source: 'nutrition' })">
              Ler cupom fiscal
            </button>
          </div>
        </div>
        ${st.aiShoppingResult ? `<div class="q-divider"></div>${renderAiShoppingBox(st.aiShoppingResult)}` : ""}
      </div>

      <!-- Mercado e Feira -->
      <div class="m-card">
        <div class="m-card-head">
          <div>
            <h2>Mercado e feira (${sh.days} dias)</h2>
            <div class="m-xs">Quantidades já ajustadas para o peso de compra</div>
          </div>
        </div>
        <div class="table-wrap">
          <table class="m-table-compact">
            <thead>
              <tr>
                <th>Alimento</th>
                <th>Local</th>
                <th>Por dia</th>
                <th>Rendimento</th>
                <th>Comprar (${sh.days}d)</th>
                <th>Preço</th>
                <th>Custo est.</th>
              </tr>
            </thead>
            <tbody>
              ${market.length ? market.map((it) => `
                <tr>
                  <td><strong>${esc(it.name || it.food_name)}</strong></td>
                  <td><span class="m-badge">${esc(it.store || "Mercado")}</span></td>
                  <td class="m-num">${fmt.num(it.daily_ready_g ?? it.daily_qty ?? it.daily_g, 1)} ${esc(it.daily_unit || "g")}</td>
                  <td class="m-num m-muted">${fmt.num(it.yield_factor, 2)}x</td>
                  <td class="m-num" style="font-weight:650;color:var(--accent)">${fmt.num(it.suggested_qty ?? it.buy_qty ?? it.to_buy, it.unit === "un" ? 0 : 1)} ${esc(it.unit || "kg")}</td>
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
          <div>
            <h2>Granel e estoque</h2>
            <div class="m-xs">Informe quanto você comprou para acompanhar quantos dias ainda dura</div>
          </div>
        </div>
        <div class="table-wrap">
          <table class="m-table-compact">
            <thead>
              <tr>
                <th>Item</th>
                <th>Uso/dia</th>
                <th>Necessário (${sh.days}d)</th>
                <th>Estoque em casa (g)</th>
                <th>Dura</th>
                <th>Comprar</th>
                <th>Custo est.</th>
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
                        <input type="number" step="50" min="0" value="${Number(it.bought_g ?? it.stock_g ?? 0)}" id="bulkStock_${esc(it.food_id)}" style="width:86px;padding:4px 7px" />
                        <button type="button" class="small" onclick="MaestriNutrition.saveBulkStock('${esc(it.food_id)}')">Salvar</button>
                      </div>
                    </td>
                    <td>${dur !== null && dur !== undefined ? `<span class="m-badge ${durCls}">${fmt.num(dur, 0)} dias</span>` : "--"}</td>
                    <td class="m-num">${fmt.num(it.suggested_g ?? it.to_buy_g ?? it.buy_g ?? 0, 0)} g</td>
                    <td class="m-num"><strong>${fmt.currency(it.cost ?? it.estimated_cost)}</strong></td>
                  </tr>
                `;
              }).join("") : `<tr><td colspan="7" class="m-muted">Nenhum item a granel no plano atual.</td></tr>`}
            </tbody>
          </table>
        </div>
      </div>

      <!-- Reposição de Chás (CháDex) -->
      <div class="m-card">
        <div class="m-card-head">
          <div>
            <h2>Reposição de chás (CháDex)</h2>
            <div class="m-xs">Potes com pouco estoque ou perto do vencimento</div>
          </div>
          <div class="m-row">
            ${teaRestock.length
              ? `<span class="m-badge warn">${teaRestock.length} item(ns) · ${fmt.currency(sh.tea_restock_total_cost || 0)}</span>`
              : `<span class="m-badge ok">Tudo abastecido</span>`
            }
            <button type="button" class="small ghost" onclick="MaestriAPI.switchTab('chadex')">Abrir CháDex</button>
          </div>
        </div>
        ${teaRestock.length ? `
          <div class="table-wrap">
            <table class="m-table-compact">
              <thead>
                <tr>
                  <th>Pote</th>
                  <th>Motivo</th>
                  <th>Restante</th>
                  <th>Sugestão</th>
                  <th>Custo est.</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                ${teaRestock.map((t) => `
                  <tr>
                    <td><strong>${esc(t.name)}</strong> <span class="m-xs">(${esc(t.group_type)})</span></td>
                    <td><span class="m-badge warn">${esc(t.reason)}</span></td>
                    <td class="m-num">${fmt.num(t.remaining_g, 1)} g</td>
                    <td class="m-num">+${fmt.num(t.suggested_g || 50, 0)} g</td>
                    <td class="m-num"><strong>${fmt.currency(t.estimated_cost)}</strong></td>
                    <td>
                      <button type="button" class="small primary" onclick="MaestriNutrition.restockTeaJarQuick('${esc(t.jar_id)}', ${Number(t.suggested_g || 50)})">
                        Repor +${fmt.num(t.suggested_g || 50, 0)}g
                      </button>
                    </td>
                  </tr>
                `).join("")}
              </tbody>
            </table>
          </div>
        ` : `<div class="m-xs">Todos os potes do CháDex estão abastecidos.</div>`}
      </div>
    `;
  }

  /* ---------- SUB-ABA 4: ALIMENTOS ---------- */

  function renderFoodsTab() {
    const { esc, fmt, aiBtnAttrs, renderAiResultHtml, icon } = MaestriAPI;
    const q = st.foodQuery.trim().toLowerCase();
    const filtered = st.foods.filter((f) => {
      if (st.foodStore && f.store !== st.foodStore) return false;
      if (q && !String(f.name || "").toLowerCase().includes(q) && !String(f.id || "").toLowerCase().includes(q)) return false;
      return true;
    });

    return `
      <div class="m-card">
        <div class="m-card-head">
          <h2>Alimentos (${filtered.length})</h2>
          <button type="button" class="primary small" onclick="MaestriNutrition.openFoodModal()">+ Novo alimento</button>
        </div>

        <div class="m-filter-bar">
          <input type="search" placeholder="Buscar alimento..." value="${esc(st.foodQuery)}"
            oninput="MaestriNutrition.setFoodFilter(this.value, null)" />
          <select onchange="MaestriNutrition.setFoodFilter(null, this.value)">
            <option value="">Todos os locais</option>
            <option value="Mercado" ${st.foodStore === "Mercado" ? "selected" : ""}>Mercado</option>
            <option value="Feira" ${st.foodStore === "Feira" ? "selected" : ""}>Feira</option>
            <option value="Granel" ${st.foodStore === "Granel" ? "selected" : ""}>Granel</option>
          </select>
        </div>

        ${st.aiSwapResult ? `<div style="margin-bottom:14px">${renderAiResultHtml("Sugestão de troca", st.aiSwapResult)}</div>` : ""}

        <div class="table-wrap">
          <table class="m-table-compact">
            <thead>
              <tr>
                <th>Alimento</th>
                <th>Local</th>
                <th>Preço</th>
                <th>Rend.</th>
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
                  <td class="wrap"><strong>${esc(f.name)}</strong></td>
                  <td><span class="m-badge">${esc(f.store)}</span></td>
                  <td class="m-num">${fmt.currency(f.price)}/${esc(f.unit)}</td>
                  <td class="m-num">${fmt.num(f.yield_factor, 2)}x</td>
                  <td class="m-num">${fmt.num(f.kcal, 0)}</td>
                  <td class="m-num">${fmt.num(f.protein, 1)}g</td>
                  <td class="m-num">${fmt.num(f.carbs, 1)}g</td>
                  <td class="m-num">${fmt.num(f.fat, 1)}g</td>
                  <td class="m-num">${fmt.num(f.fiber, 1)}g</td>
                  <td>
                    <div class="m-row" style="gap:4px;flex-wrap:nowrap">
                      <button type="button" class="small ghost" title="Sugerir troca" ${aiBtnAttrs("Sugerir troca")} onclick="MaestriNutrition.runAiSwap('${esc(f.id)}')">Troca</button>
                      <button type="button" class="small ghost" title="Editar" onclick="MaestriNutrition.openFoodModal('${esc(f.id)}')">${icon("edit", "sm")}</button>
                      <button type="button" class="small danger" title="Remover" onclick="MaestriNutrition.deleteFood('${esc(f.id)}')">${icon("trash", "sm")}</button>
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

  /* ---------- AÇÕES E MODAIS ---------- */

  async function changeDate(dateStr) {
    st.date = dateStr || MaestriAPI.fmt.todayIso();
    await load();
  }

  async function shiftDate(deltaDays) {
    const base = st.date ? new Date(`${st.date}T12:00:00`) : new Date();
    base.setDate(base.getDate() + Number(deltaDays || 0));
    const y = base.getFullYear();
    const m = String(base.getMonth() + 1).padStart(2, "0");
    const d = String(base.getDate()).padStart(2, "0");
    st.date = `${y}-${m}-${d}`;
    await load();
  }

  async function goToday() {
    st.date = MaestriAPI.fmt.todayIso();
    await load();
  }

  async function updateMealTime(mealKey, hhmm) {
    if (!hhmm) return;
    try {
      await MaestriAPI.fetchJson("/api/maestri/nutrition/daily-log", {
        method: "POST",
        body: { log_date: st.date, meal_key: mealKey, completed: true, completed_at: hhmm },
      });
      MaestriAPI.showToast(`Horário salvo (${hhmm}).`, "ok");
      await load();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  function openToggleScopeModal({ label, enabled, onToday, onAllDays }) {
    const { esc } = MaestriAPI;
    const verb = enabled ? "Reativar" : "Desativar";
    let handled = false;
    MaestriAPI.openModal({
      title: `${verb} · ${label}`,
      size: "sm",
      html: `
        <div class="m-stack" style="gap:12px">
          <div style="font-size:13.5px;line-height:1.5;color:var(--text-secondary)">
            Deseja ${enabled ? "reativar" : "desativar"} <strong>${esc(label)}</strong> apenas hoje ou para todos os dias no cardápio fixo?
          </div>
          <div class="m-xs">
            Os macros e porções das refeições abertas serão recalculados automaticamente. Refeições já concluídas hoje permanecem intactas.
          </div>
          <div class="m-stack" style="gap:8px;margin-top:4px">
            <button type="button" class="primary" style="justify-content:center" id="tgScopeToday">
              Só hoje (${esc(st.date)} · refeições abertas)
            </button>
            <button type="button" style="justify-content:center" id="tgScopeAll">
              Todos os dias (cardápio fixo)
            </button>
            <button type="button" class="ghost" style="justify-content:center" id="tgScopeCancel">
              Cancelar
            </button>
          </div>
        </div>
      `,
      onMount(body, close) {
        const done = () => { handled = true; close(); };
        body.querySelector("#tgScopeToday").addEventListener("click", async () => {
          done();
          await onToday();
        });
        body.querySelector("#tgScopeAll").addEventListener("click", async () => {
          done();
          await onAllDays();
        });
        body.querySelector("#tgScopeCancel").addEventListener("click", () => {
          done();
          render();
        });
        // Se o modal for fechado pelo X/Esc sem escolher, re-renderiza para restaurar o checkbox
        const bd = document.querySelector(".m-modal-backdrop");
        if (bd) {
          const obs = new MutationObserver(() => {
            if (!document.body.contains(bd)) {
              obs.disconnect();
              if (!handled) render();
            }
          });
          obs.observe(document.body, { childList: true });
        }
      },
    });
  }

  async function toggleTodayItem(mealKey, itemId, enabled) {
    const found = findMealItemById(itemId);
    const label = found?.item?.food_name || found?.item?.food_id || "item";
    openToggleScopeModal({
      label,
      enabled: Boolean(enabled),
      onToday: async () => {
        try {
          await MaestriAPI.fetchJson("/api/maestri/nutrition/day-override", {
            method: "POST",
            body: {
              action: "toggle_item",
              log_date: st.date,
              meal_key: mealKey,
              item_id: Number(itemId),
              enabled: Boolean(enabled),
            },
          });
          MaestriAPI.showToast(
            enabled ? `${label} reativado só hoje — recalculado.` : `${label} desativado só hoje — recalculado.`,
            enabled ? "ok" : "info"
          );
          await load();
        } catch (err) {
          MaestriAPI.showToast(err.message, "err");
          render();
        }
      },
      onAllDays: async () => {
        try {
          await MaestriAPI.fetchJson(`/api/maestri/nutrition/meal-plan/${Number(itemId)}`, {
            method: "PUT",
            body: { enabled: Boolean(enabled) },
          });
          await MaestriAPI.fetchJson("/api/maestri/nutrition/day-override", {
            method: "POST",
            body: {
              action: "clear_toggle_for_open",
              log_date: st.date,
              item_id: Number(itemId),
            },
          });
          st.shopping = null;
          MaestriAPI.showToast(
            enabled ? `${label} reativado no cardápio fixo — recalculado.` : `${label} desativado no cardápio fixo — recalculado.`,
            enabled ? "ok" : "info"
          );
          await load();
        } catch (err) {
          MaestriAPI.showToast(err.message, "err");
          render();
        }
      },
    });
  }

  async function toggleTodaySaladItem(foodId, enabled, mealKey) {
    const food = st.foods.find((f) => f.id === foodId);
    const label = food?.name || foodId;
    openToggleScopeModal({
      label: `${label} (salada)`,
      enabled: Boolean(enabled),
      onToday: async () => {
        try {
          const res = await MaestriAPI.fetchJson("/api/maestri/nutrition/day-override", {
            method: "POST",
            body: {
              action: "toggle_item",
              log_date: st.date,
              meal_key: mealKey,
              food_id: foodId,
              enabled: Boolean(enabled),
              sync_open_meals_by_food_id: true,
            },
          });
          const nOpen = (res.affected_meals || []).length;
          MaestriAPI.showToast(
            enabled ? `${label} reativado nas abertas de hoje.` : `${label} desativado em ${nOpen} refeição(ões) aberta(s) de hoje.`,
            enabled ? "ok" : "info"
          );
          await load();
        } catch (err) {
          MaestriAPI.showToast(err.message, "err");
          render();
        }
      },
      onAllDays: async () => {
        try {
          await MaestriAPI.fetchJson("/api/maestri/nutrition/salad/availability", {
            method: "POST",
            body: { food_id: foodId, enabled: Boolean(enabled), meal_key: mealKey, sync_all_meals: true },
          });
          await MaestriAPI.fetchJson("/api/maestri/nutrition/day-override", {
            method: "POST",
            body: {
              action: "clear_toggle_for_open",
              log_date: st.date,
              food_id: foodId,
            },
          });
          st.shopping = null;
          MaestriAPI.showToast(
            enabled ? `${label} reativado na salada para todos os dias.` : `${label} desativado na salada para todos os dias.`,
            enabled ? "ok" : "info"
          );
          await load();
        } catch (err) {
          MaestriAPI.showToast(err.message, "err");
          render();
        }
      },
    });
  }

  async function restoreTodayMeal(mealKey) {
    try {
      await MaestriAPI.fetchJson("/api/maestri/nutrition/day-override", {
        method: "POST",
        body: { action: "reset_meal", log_date: st.date, meal_key: mealKey },
      });
      MaestriAPI.showToast("Refeição restaurada ao padrão.", "ok");
      await load();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  async function restoreTodaySalad() {
    try {
      await Promise.all(
        Array.from(SALAD_MIX_IDS).map((fid) =>
          MaestriAPI.fetchJson("/api/maestri/nutrition/day-override", {
            method: "POST",
            body: {
              action: "toggle_item",
              log_date: st.date,
              food_id: fid,
              enabled: true,
              sync_open_meals_by_food_id: true,
            },
          })
        )
      );
      st.aiSaladResult = null;
      MaestriAPI.showToast("Salada restaurada para as refeições abertas de hoje.", "ok");
      await load();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  async function removeTodayAddedItem(mealKey, addedId) {
    try {
      await MaestriAPI.fetchJson("/api/maestri/nutrition/day-override", {
        method: "POST",
        body: { action: "remove_added_item", log_date: st.date, meal_key: mealKey, added_id: addedId },
      });
      MaestriAPI.showToast("Item removido de hoje.", "ok");
      await load();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  function openAddTodayItemModal(mealKey, mealName) {
    const { esc } = MaestriAPI;
    MaestriAPI.openModal({
      title: `Adicionar só hoje · ${mealName}`,
      size: "sm",
      html: `
        <form id="todayAddItemForm">
          <div class="m-xs" style="margin-bottom:10px">
            Este item entra apenas nesta refeição de ${esc(st.date)} e não altera seu cardápio fixo.
          </div>
          <div class="form-grid">
            <div class="field full">
              <label>Alimento *</label>
              <select id="taFood" required>
                ${st.foods.map((f) => `<option value="${esc(f.id)}">${esc(f.name)} (${Math.round(f.kcal)} kcal/100g)</option>`).join("")}
              </select>
            </div>
            <div class="field">
              <label>Quantidade *</label>
              <input type="number" step="0.5" min="0.5" id="taQty" required value="50" />
            </div>
            <div class="field">
              <label>Unidade</label>
              <select id="taUnit">
                <option value="g">g (gramas)</option>
                <option value="un">un (unidades)</option>
              </select>
            </div>
          </div>
          <div class="m-row" style="justify-content:flex-end;margin-top:16px">
            <button type="button" onclick="MaestriAPI.closeModal()">Cancelar</button>
            <button type="submit" class="primary">Adicionar hoje</button>
          </div>
        </form>
      `,
      onMount(body, close) {
        body.querySelector("#todayAddItemForm").addEventListener("submit", async (ev) => {
          ev.preventDefault();
          try {
            await MaestriAPI.fetchJson("/api/maestri/nutrition/day-override", {
              method: "POST",
              body: {
                action: "add_item",
                log_date: st.date,
                meal_key: mealKey,
                food_id: body.querySelector("#taFood").value,
                qty: Number(body.querySelector("#taQty").value),
                qty_unit: body.querySelector("#taUnit").value,
              },
            });
            close();
            MaestriAPI.showToast("Item adicionado só hoje.", "ok");
            await load();
          } catch (err) {
            MaestriAPI.showToast(err.message, "err");
          }
        });
      },
    });
  }

  function openOffDietModal() {
    const { esc, fmt } = MaestriAPI;
    const now = new Date();
    const nowHm = `${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")}`;
    let tab = "ai";
    let aiEst = null;
    let aiLoading = false;

    MaestriAPI.openModal({
      title: "Registrar fora da dieta",
      size: "md",
      html: `<div id="offDietModalRoot"></div>`,
      onMount(body, close) {
        const root = body.querySelector("#offDietModalRoot");

        const renderInner = () => {
          root.innerHTML = `
            <div class="q-scope-bar">
              <button type="button" class="q-scope-btn ${tab === "ai" ? "active" : ""}" id="odTabAi">Descrever (Quíron calcula)</button>
              <button type="button" class="q-scope-btn ${tab === "manual" ? "active" : ""}" id="odTabManual">Digitar / Catálogo</button>
            </div>

            ${tab === "ai" ? `
              <form id="odAiForm">
                <div class="field" style="margin-bottom:10px">
                  <label>O que você comeu fora do plano?</label>
                  <textarea id="odDesc" rows="2" placeholder="Ex.: 2 fatias de pizza calabresa e 1 sorvete casquinha às 14:30" required></textarea>
                </div>
                <div class="m-row-between">
                  <span class="m-xs">O Quíron estima calorias e macros e você revisa antes de salvar.</span>
                  <button type="submit" class="primary small" ${aiLoading ? "disabled" : ""}>
                    ${aiLoading ? "Calculando..." : "Calcular macros"}
                  </button>
                </div>
              </form>

              ${aiEst ? `
                <div class="q-divider"></div>
                ${aiEst.coach_tip ? `<div class="m-alert m-alert-info" style="margin-bottom:10px">${esc(aiEst.coach_tip)}</div>` : ""}
                <div class="m-stack" style="gap:8px" id="odEstList">
                  ${(aiEst.items || []).map((it, idx) => `
                    <div class="m-card-tight" data-idx="${idx}">
                      <div class="form-grid" style="grid-template-columns:2fr 1fr 90px">
                        <div class="field"><label>Item</label><input type="text" class="od-e-name" value="${esc(it.name)}" /></div>
                        <div class="field"><label>Porção</label><input type="text" class="od-e-qty" value="${esc(it.qty_desc || "")}" /></div>
                        <div class="field"><label>Hora</label><input type="time" class="od-e-time" value="${esc(it.eaten_at || nowHm)}" /></div>
                      </div>
                      <div class="form-grid" style="grid-template-columns:repeat(4,1fr);margin-top:6px">
                        <div class="field"><label>Kcal</label><input type="number" step="1" class="od-e-kcal" value="${it.kcal}" /></div>
                        <div class="field"><label>Prot (g)</label><input type="number" step="0.5" class="od-e-p" value="${it.protein}" /></div>
                        <div class="field"><label>Carb (g)</label><input type="number" step="0.5" class="od-e-c" value="${it.carbs}" /></div>
                        <div class="field"><label>Gord (g)</label><input type="number" step="0.5" class="od-e-g" value="${it.fat}" /></div>
                      </div>
                    </div>
                  `).join("")}
                </div>
                <div class="m-row" style="justify-content:flex-end;margin-top:14px;gap:8px">
                  <button type="button" id="odSaveOnly">Registrar no dia</button>
                  <button type="button" class="primary" id="odSaveRebal">Registrar e reequilibrar abertas</button>
                </div>
              ` : ""}
            ` : `
              <form id="odManualForm">
                <div class="form-grid">
                  <div class="field full">
                    <label>Puxar do catálogo (opcional)</label>
                    <select id="odCatSel">
                      <option value="">— Digitar livremente —</option>
                      ${st.foods.map((f) => `<option value="${esc(f.id)}">${esc(f.name)} (${Math.round(f.kcal)} kcal/100g)</option>`).join("")}
                    </select>
                  </div>
                  <div class="field">
                    <label>Nome *</label>
                    <input type="text" id="odMName" required placeholder="Ex.: Pão de queijo" />
                  </div>
                  <div class="field">
                    <label>Horário</label>
                    <input type="time" id="odMTime" value="${nowHm}" />
                  </div>
                  <div class="field">
                    <label>Porção / gramas</label>
                    <input type="text" id="odMQty" placeholder="Ex.: 2 unidades ou 100g" />
                  </div>
                  <div class="field">
                    <label>Calorias (kcal) *</label>
                    <input type="number" step="1" min="0" id="odMKcal" required value="250" />
                  </div>
                  <div class="field"><label>Proteína (g)</label><input type="number" step="0.5" min="0" id="odMP" value="8" /></div>
                  <div class="field"><label>Carboidrato (g)</label><input type="number" step="0.5" min="0" id="odMC" value="30" /></div>
                  <div class="field"><label>Gordura (g)</label><input type="number" step="0.5" min="0" id="odMG" value="10" /></div>
                  <div class="field"><label>Observação</label><input type="text" id="odMNotes" placeholder="Opcional" /></div>
                </div>
                <div class="m-row" style="justify-content:flex-end;margin-top:14px;gap:8px">
                  <button type="button" onclick="MaestriAPI.closeModal()">Cancelar</button>
                  <button type="submit" class="primary">Salvar no dia</button>
                </div>
              </form>
            `}
          `;

          root.querySelector("#odTabAi")?.addEventListener("click", () => { tab = "ai"; renderInner(); });
          root.querySelector("#odTabManual")?.addEventListener("click", () => { tab = "manual"; renderInner(); });

          const aiForm = root.querySelector("#odAiForm");
          if (aiForm) {
            aiForm.addEventListener("submit", async (ev) => {
              ev.preventDefault();
              const desc = root.querySelector("#odDesc").value.trim();
              if (!desc) return;
              aiLoading = true;
              renderInner();
              try {
                aiEst = await MaestriAPI.fetchJson("/api/maestri/nutrition/off-diet/estimate-ai", {
                  method: "POST",
                  body: { description: desc, log_date: st.date },
                });
              } catch (err) {
                MaestriAPI.showToast(err.message, "err");
              } finally {
                aiLoading = false;
                renderInner();
                const dEl = root.querySelector("#odDesc");
                if (dEl) dEl.value = desc;
              }
            });
          }

          const saveEstimated = async (doRebal) => {
            const cards = Array.from(root.querySelectorAll("#odEstList [data-idx]"));
            try {
              for (const card of cards) {
                await MaestriAPI.fetchJson("/api/maestri/nutrition/off-diet", {
                  method: "POST",
                  body: {
                    log_date: st.date,
                    name: card.querySelector(".od-e-name").value.trim(),
                    qty_desc: card.querySelector(".od-e-qty").value.trim(),
                    eaten_at: card.querySelector(".od-e-time").value || nowHm,
                    kcal: Number(card.querySelector(".od-e-kcal").value || 0),
                    protein: Number(card.querySelector(".od-e-p").value || 0),
                    carbs: Number(card.querySelector(".od-e-c").value || 0),
                    fat: Number(card.querySelector(".od-e-g").value || 0),
                    source: "ai_estimate",
                  },
                });
              }
              if (doRebal) {
                const rb = await MaestriAPI.fetchJson("/api/maestri/nutrition/rebalance-today", {
                  method: "POST",
                  body: { log_date: st.date },
                });
                MaestriAPI.showToast(rb.message || "Registrado e reequilibrado.", "ok");
              } else {
                MaestriAPI.showToast(`${cards.length} item(ns) registrado(s) hoje.`, "ok");
              }
              close();
              await load();
            } catch (err) {
              MaestriAPI.showToast(err.message, "err");
            }
          };

          root.querySelector("#odSaveOnly")?.addEventListener("click", () => saveEstimated(false));
          root.querySelector("#odSaveRebal")?.addEventListener("click", () => saveEstimated(true));

          const catSel = root.querySelector("#odCatSel");
          if (catSel) {
            catSel.addEventListener("change", () => {
              const f = st.foods.find((x) => x.id === catSel.value);
              if (!f) return;
              root.querySelector("#odMName").value = f.name;
              root.querySelector("#odMQty").value = "100g";
              root.querySelector("#odMKcal").value = Math.round(f.kcal);
              root.querySelector("#odMP").value = f.protein;
              root.querySelector("#odMC").value = f.carbs;
              root.querySelector("#odMG").value = f.fat;
            });
          }

          const manForm = root.querySelector("#odManualForm");
          if (manForm) {
            manForm.addEventListener("submit", async (ev) => {
              ev.preventDefault();
              try {
                await MaestriAPI.fetchJson("/api/maestri/nutrition/off-diet", {
                  method: "POST",
                  body: {
                    log_date: st.date,
                    food_id: root.querySelector("#odCatSel").value || null,
                    name: root.querySelector("#odMName").value.trim(),
                    eaten_at: root.querySelector("#odMTime").value || nowHm,
                    qty_desc: root.querySelector("#odMQty").value.trim(),
                    kcal: Number(root.querySelector("#odMKcal").value || 0),
                    protein: Number(root.querySelector("#odMP").value || 0),
                    carbs: Number(root.querySelector("#odMC").value || 0),
                    fat: Number(root.querySelector("#odMG").value || 0),
                    notes: root.querySelector("#odMNotes").value.trim(),
                    source: "manual",
                  },
                });
                close();
                MaestriAPI.showToast("Registrado fora da dieta.", "ok");
                await load();
              } catch (err) {
                MaestriAPI.showToast(err.message, "err");
              }
            });
          }
        };

        renderInner();
      },
    });
  }

  async function deleteOffDiet(entryId) {
    if (!confirm("Remover este registro fora da dieta?")) return;
    try {
      await MaestriAPI.fetchJson(`/api/maestri/nutrition/off-diet/${Number(entryId)}`, { method: "DELETE" });
      MaestriAPI.showToast("Registro removido.", "ok");
      await load();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  async function rebalanceToday() {
    st.rebalanceBusy = true;
    render();
    try {
      const res = await MaestriAPI.fetchJson("/api/maestri/nutrition/rebalance-today", {
        method: "POST",
        body: { log_date: st.date },
      });
      MaestriAPI.showToast(res.message || "Refeições abertas reequilibradas.", res.ok ? "ok" : "warn");
      await load();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    } finally {
      st.rebalanceBusy = false;
      render();
    }
  }

  function openQuironTodayChat() {
    const ov = st.overview || {};
    const c = ov.consumed_totals || {};
    const r = ov.remaining_to_target || {};
    const off = ov.off_diet_items || [];
    const offTxt = off.length
      ? ` Comi fora da dieta: ${off.map((x) => `${x.name} (${Math.round(x.kcal)} kcal)`).join(", ")}.`
      : "";
    const prompt = `Sobre minha alimentação de hoje (${st.date}): já consumi ${Math.round(c.kcal || 0)} kcal (${Number(c.protein || 0).toFixed(0)}g P) e faltam ${Math.round(r.kcal || 0)} kcal (${Number(r.protein || 0).toFixed(0)}g P) nas ${ov.open_meals_count ?? 0} refeições abertas.${offTxt} Como devo ajustar o restante do dia sem alterar o cardápio fixo?`;
    if (window.MaestriFab) {
      window.MaestriFab.open({
        mode: "nutricao",
        focusLabel: `Dieta de ${st.date}`,
        focusContext: { date: st.date, consumed: c, remaining: r, off_diet_count: off.length },
        prefill: prompt,
      });
    } else {
      MaestriAPI.switchTab("copilot");
    }
  }

  async function activateMode(modeId) {
    try {
      await MaestriAPI.fetchJson(`/api/maestri/nutrition/modes/${encodeURIComponent(modeId)}/activate`, { method: "POST" });
      MaestriAPI.markAllStale("nutrition");
      MaestriAPI.showToast("Modo ativado.", "ok");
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
      MaestriAPI.showToast(enabled ? "Ajuste automático ligado." : "Porções fixas ativadas.", "ok");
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
      title: mode ? `Editar modo: ${mode.name}` : "Novo modo",
      size: "sm",
      html: `
        <form id="nutModeForm">
          <div class="form-grid">
            <div class="field full">
              <label>Nome *</label>
              <input type="text" id="nmName" required value="${esc(mode?.name || "")}" placeholder="Ex.: Secar leve" />
            </div>
            <div class="field">
              <label>Ajuste calórico (%)</label>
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
          <div class="m-row-between" style="margin-top:16px">
            ${mode ? `<button type="button" class="danger" id="nmDelBtn">Excluir</button>` : `<span></span>`}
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
            MaestriAPI.showToast("Modo salvo.", "ok");
            await load();
          } catch (err) {
            MaestriAPI.showToast(err.message, "err");
          }
        });
        const del = body.querySelector("#nmDelBtn");
        if (del) {
          del.addEventListener("click", async () => {
            if (!confirm(`Excluir "${mode.name}"?`)) return;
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
    for (const src of [st.overview?.meals || [], st.overview?.template_meals || []]) {
      for (const m of src) {
        const found = (m.items || []).find((i) => Number(i.id) === Number(itemId));
        if (found) return { item: found, meal: m };
      }
    }
    return null;
  }

  function openMealItemModal(itemId = null, defaults = {}) {
    const { esc } = MaestriAPI;
    const found = itemId ? findMealItemById(itemId) : null;
    const it = found ? found.item : null;
    const mealKey = it?.meal_key || defaults.mealKey || (defaults.isExtra ? "extra" : "almoco");
    const mealName = it?.meal_name || found?.meal?.meal_name || defaults.mealName || (defaults.isExtra ? "Refeição Extra" : "Almoço");
    let scope = it ? (defaults.defaultScope || "today") : (defaults.defaultScope || "template");
    if (it && defaults.defaultScope !== "template") scope = "today";

    MaestriAPI.openModal({
      title: it ? `Editar · ${it.food_name || it.food_id}` : "Adicionar item no cardápio",
      size: "sm",
      html: `
        <form id="nutMealItemForm">
          ${it ? `
            <div class="q-scope-bar">
              <button type="button" class="q-scope-btn ${scope === "today" ? "active" : ""}" id="miScopeToday">Só hoje (${esc(st.date)})</button>
              <button type="button" class="q-scope-btn ${scope === "template" ? "active" : ""}" id="miScopeTpl">Cardápio fixo</button>
            </div>
            <div class="m-xs" id="miScopeHint" style="margin-bottom:10px">
              ${scope === "today"
                ? "Altera apenas esta refeição aberta hoje, sem mudar amanhã."
                : "Altera o cardápio recorrente (refeições já concluídas hoje permanecem intactas)."}
            </div>
          ` : ""}
          <div class="form-grid">
            <div class="field mi-tpl-only" ${scope === "today" && it ? 'style="display:none"' : ""}>
              <label>Refeição (código)</label>
              <input type="text" id="miKey" required value="${esc(mealKey)}" placeholder="cafe, almoco, lanche, jantar" />
            </div>
            <div class="field mi-tpl-only" ${scope === "today" && it ? 'style="display:none"' : ""}>
              <label>Nome da refeição</label>
              <input type="text" id="miName" required value="${esc(mealName)}" />
            </div>
            <div class="field full mi-tpl-only" ${scope === "today" && it ? 'style="display:none"' : ""}>
              <label>Alimento *</label>
              <select id="miFood" required>
                ${st.foods.map((f) => `<option value="${esc(f.id)}" ${((it?.original_food_id || it?.food_id) === f.id) ? "selected" : ""}>${esc(f.name)} (${Math.round(f.kcal)} kcal/100g)</option>`).join("")}
              </select>
            </div>
            <div class="field">
              <label id="miQtyLbl">${scope === "today" && it ? "Quantidade hoje *" : "Quantidade base *"}</label>
              <input type="number" step="0.5" min="0.5" id="miQty" required value="${scope === "today" && it ? (it.qty ?? it.scaled_qty ?? it.base_qty) : (it?.base_qty ?? 100)}" />
            </div>
            <div class="field">
              <label>Unidade</label>
              <select id="miUnit">
                <option value="g" ${(it?.qty_unit || "g") === "g" ? "selected" : ""}>g (gramas)</option>
                <option value="un" ${it?.qty_unit === "un" ? "selected" : ""}>un (unidades)</option>
              </select>
            </div>
            <div class="field mi-tpl-only" ${scope === "today" && it ? 'style="display:none"' : ""}>
              <label>Ajuste automático</label>
              <select id="miRule">
                ${["fixo", "proteina", "carbo", "gordura", "calorias"].map((r) =>
                  `<option value="${r}" ${(it?.scale_rule || "fixo") === r ? "selected" : ""}>${SCALE_RULE_LABELS[r] || r}</option>`
                ).join("")}
              </select>
            </div>
            <div class="field mi-tpl-only" ${scope === "today" && it ? 'style="display:none"' : ""}>
              <label>Tipo</label>
              <select id="miExtra">
                <option value="0" ${!(it?.is_extra || defaults.isExtra) ? "selected" : ""}>Plano fixo</option>
                <option value="1" ${(it?.is_extra || defaults.isExtra) ? "selected" : ""}>Extra</option>
              </select>
            </div>
          </div>
          <div class="m-row" style="justify-content:flex-end;margin-top:16px">
            <button type="button" onclick="MaestriAPI.closeModal()">Cancelar</button>
            <button type="submit" class="primary" id="miSaveBtn">${scope === "today" && it ? "Salvar só hoje" : "Salvar no cardápio"}</button>
          </div>
        </form>
      `,
      onMount(body, close) {
        const syncScopeUi = () => {
          body.querySelector("#miScopeToday")?.classList.toggle("active", scope === "today");
          body.querySelector("#miScopeTpl")?.classList.toggle("active", scope === "template");
          body.querySelectorAll(".mi-tpl-only").forEach((el) => {
            el.style.display = (scope === "today" && it) ? "none" : "";
          });
          const hint = body.querySelector("#miScopeHint");
          if (hint) {
            hint.textContent = scope === "today"
              ? "Altera apenas esta refeição aberta hoje, sem mudar amanhã."
              : "Altera o cardápio recorrente (refeições já concluídas hoje permanecem intactas).";
          }
          const lbl = body.querySelector("#miQtyLbl");
          if (lbl) lbl.textContent = scope === "today" && it ? "Quantidade hoje *" : "Quantidade base *";
          const btn = body.querySelector("#miSaveBtn");
          if (btn) btn.textContent = scope === "today" && it ? "Salvar só hoje" : "Salvar no cardápio";
          if (it) {
            body.querySelector("#miQty").value = scope === "today" ? (it.qty ?? it.scaled_qty ?? it.base_qty) : it.base_qty;
          }
        };
        body.querySelector("#miScopeToday")?.addEventListener("click", () => { scope = "today"; syncScopeUi(); });
        body.querySelector("#miScopeTpl")?.addEventListener("click", () => { scope = "template"; syncScopeUi(); });

        body.querySelector("#nutMealItemForm").addEventListener("submit", async (ev) => {
          ev.preventDefault();
          try {
            if (it && scope === "today") {
              await MaestriAPI.fetchJson("/api/maestri/nutrition/day-override", {
                method: "POST",
                body: {
                  action: "set_qty",
                  log_date: st.date,
                  meal_key: mealKey,
                  item_id: Number(it.id),
                  qty: Number(body.querySelector("#miQty").value),
                  qty_unit: body.querySelector("#miUnit").value,
                },
              });
              close();
              MaestriAPI.showToast("Porção ajustada só para hoje.", "ok");
              await load();
              return;
            }
            const payload = {
              meal_key: body.querySelector("#miKey").value.trim(),
              meal_name: body.querySelector("#miName").value.trim(),
              food_id: body.querySelector("#miFood").value,
              base_qty: Number(body.querySelector("#miQty").value),
              qty_unit: body.querySelector("#miUnit").value,
              scale_rule: body.querySelector("#miRule").value,
              is_extra: body.querySelector("#miExtra").value === "1",
            };
            if (it) {
              await MaestriAPI.fetchJson(`/api/maestri/nutrition/meal-plan/${it.id}`, { method: "PUT", body: payload });
            } else {
              await MaestriAPI.fetchJson("/api/maestri/nutrition/meal-plan", { method: "POST", body: payload });
            }
            st.shopping = null;
            close();
            MaestriAPI.showToast("Cardápio atualizado (refeições já concluídas hoje preservadas).", "ok");
            await load();
          } catch (err) {
            MaestriAPI.showToast(err.message, "err");
          }
        });
      },
    });
  }

  async function deleteMealItem(itemId) {
    if (!confirm("Remover este item da refeição?")) return;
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
      title: `Editar meta: ${mc.name}`,
      size: "sm",
      html: `
        <form id="microEditForm">
          <div class="form-grid">
            <div class="field">
              <label>Por quilo (${MaestriAPI.esc(mc.unit)}/kg)</label>
              <input type="number" step="0.001" id="mcFactor" required value="${mc.factor_per_kg ?? (mc.target / (st.overview.weight_kg || 77.75)).toFixed(3)}" />
            </div>
            <div class="field">
              <label>Limite seguro (${MaestriAPI.esc(mc.unit)})</label>
              <input type="number" step="0.1" id="mcUl" required value="${mc.ul ?? mc.ul_value ?? 0}" />
            </div>
          </div>
          <div class="m-row" style="justify-content:flex-end;margin-top:16px">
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
            MaestriAPI.showToast("Meta atualizada.", "ok");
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
      MaestriAPI.showToast("Estoque atualizado.", "ok");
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
      title: f ? `Editar: ${f.name}` : "Novo alimento (por 100g pronto)",
      size: "lg",
      html: `
        <form id="foodCrudForm">
          <div class="form-grid" style="grid-template-columns:repeat(auto-fit,minmax(160px,1fr))">
            <div class="field" style="grid-column:span 2">
              <label>Nome *</label>
              <input type="text" id="fdName" required value="${esc(f?.name || "")}" />
            </div>
            <div class="field">
              <label>Código (opcional)</label>
              <input type="text" id="fdId" value="${esc(f?.id || "")}" ${f ? "readonly" : ""} placeholder="Gerado automaticamente" />
            </div>
            <div class="field">
              <label>Local</label>
              <select id="fdStore">
                ${["Mercado", "Feira", "Granel"].map((s) => `<option value="${s}" ${(f?.store || "Mercado") === s ? "selected" : ""}>${s}</option>`).join("")}
              </select>
            </div>
            <div class="field">
              <label>Unidade de compra</label>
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
              <label>Rendimento após preparo</label>
              <input type="number" step="0.05" id="fdYield" required value="${f?.yield_factor ?? 1}" />
            </div>
            <div class="field">
              <label>Peso de 1 unidade (g)</label>
              <input type="number" step="1" id="fdUnitW" required value="${f?.unit_weight_g ?? 1000}" />
            </div>
            <div class="field"><label>Calorias / 100g</label><input type="number" step="0.1" id="fdKcal" value="${f?.kcal ?? 0}" /></div>
            <div class="field"><label>Proteína (g)</label><input type="number" step="0.1" id="fdProt" value="${f?.protein ?? 0}" /></div>
            <div class="field"><label>Carboidrato (g)</label><input type="number" step="0.1" id="fdCarb" value="${f?.carbs ?? 0}" /></div>
            <div class="field"><label>Gordura (g)</label><input type="number" step="0.1" id="fdFat" value="${f?.fat ?? 0}" /></div>
            <div class="field"><label>Fibras (g)</label><input type="number" step="0.1" id="fdFiber" value="${f?.fiber ?? 0}" /></div>
          </div>

          <details style="margin-top:14px">
            <summary style="cursor:pointer;font-size:13px;color:var(--accent);font-weight:600">Vitaminas e minerais por 100g (opcional)</summary>
            <div class="form-grid" style="grid-template-columns:repeat(auto-fit,minmax(140px,1fr));margin-top:10px">
              ${microFields.map(([k, lbl]) => `
                <div class="field">
                  <label>${lbl}</label>
                  <input type="number" step="0.01" id="fd_${k}" value="${f?.[k] ?? 0}" />
                </div>
              `).join("")}
            </div>
          </details>

          <div class="m-row" style="justify-content:flex-end;margin-top:16px">
            <button type="button" onclick="MaestriAPI.closeModal()">Cancelar</button>
            <button type="submit" class="primary">Salvar</button>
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
            MaestriAPI.showToast("Alimento salvo.", "ok");
            await load();
          } catch (err) {
            MaestriAPI.showToast(err.message, "err");
          }
        });
      },
    });
  }

  async function deleteFood(foodId) {
    if (!confirm("Remover este alimento? Itens no plano que usam ele também podem sair.")) return;
    try {
      await MaestriAPI.fetchJson(`/api/maestri/nutrition/foods/${encodeURIComponent(foodId)}`, { method: "DELETE" });
      st.shopping = null;
      MaestriAPI.showToast("Alimento removido.", "ok");
      await load();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  /* ---------- SUGESTÕES DO ASSISTENTE ---------- */

  async function runAiMicroOptimize() {
    try {
      MaestriAPI.showToast("Analisando vitaminas e minerais...", "info");
      st.aiMicroResult = await MaestriAPI.fetchJson("/api/maestri/ai/micro-optimize", {
        method: "POST",
        body: { force_refresh: false },
      });
      render();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  async function runAiSwap(foodId) {
    const { esc } = MaestriAPI;
    const food = st.foods.find((f) => f.id === foodId);
    const foodName = food?.name || foodId;
    const quickReasons = [
      "Economizar mantendo macros",
      "Enjoei desse alimento",
      "Em falta em casa hoje",
      "Mais proteína por caloria",
    ];
    MaestriAPI.openModal({
      title: `Sugerir troca · ${foodName}`,
      size: "sm",
      html: `
        <form id="aiSwapReasonForm">
          <div class="field" style="margin-bottom:10px">
            <label>Motivo da troca (opcional)</label>
            <input type="text" id="aiSwapReasonInput" value="Economizar mantendo macros" placeholder="Ex.: preço alto, enjoei, em falta..." />
          </div>
          <div class="chip-group" style="margin-bottom:14px">
            ${quickReasons.map((r) => `<button type="button" class="chip ai-swap-preset" data-r="${esc(r)}">${esc(r)}</button>`).join("")}
          </div>
          <div class="m-row" style="justify-content:flex-end;gap:8px">
            <button type="button" onclick="MaestriAPI.closeModal()">Cancelar</button>
            <button type="submit" class="primary">Buscar alternativas</button>
          </div>
        </form>
      `,
      onMount(body, close) {
        const inp = body.querySelector("#aiSwapReasonInput");
        body.querySelectorAll(".ai-swap-preset").forEach((btn) => {
          btn.addEventListener("click", () => {
            inp.value = btn.dataset.r || "";
            inp.focus();
          });
        });
        body.querySelector("#aiSwapReasonForm").addEventListener("submit", async (ev) => {
          ev.preventDefault();
          const reason = (inp.value || "").trim();
          close();
          try {
            MaestriAPI.showToast("Buscando alternativas...", "info");
            st.aiSwapResult = await MaestriAPI.fetchJson("/api/maestri/ai/nutrition-swap", {
              method: "POST",
              body: { food_id: foodId, reason },
            });
            render();
          } catch (err) {
            MaestriAPI.showToast(err.message, "err");
          }
        });
      },
    });
  }

  async function runAiNightHunger() {
    const ctx = document.getElementById("nightHungerContext")?.value.trim() || "";
    try {
      MaestriAPI.showToast("Consultando Quíron...", "info");
      st.aiNightResult = await MaestriAPI.fetchJson("/api/maestri/ai/night-hunger", {
        method: "POST",
        body: { context_note: ctx },
      });
      render();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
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
      await MaestriAPI.fetchJson("/api/maestri/nutrition/day-override", {
        method: "POST",
        body: { action: "clear_toggle_for_open", log_date: st.date, item_id: Number(itemId) },
      });
      st.shopping = null;
      MaestriAPI.showToast(enabled ? "Item reativado no cardápio — recalculado." : "Item desativado no cardápio — recalculado.", enabled ? "ok" : "info");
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
      MaestriAPI.showToast("Itens restaurados.", "ok");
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
        prefill: `Não tenho ${foodName} (${qtyLabel}) para o ${mealName} hoje. Sugira uma troca econômica com o que tenho cadastrado ou ajuste a refeição.`,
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
      MaestriAPI.showToast(enabled ? "Item disponível na salada." : "Item em falta — salada recalculada.", enabled ? "ok" : "warn");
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
      MaestriAPI.showToast("Todos os itens da salada marcados.", "ok");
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
      MaestriAPI.showToast("Analisando salada...", "info");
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
      MaestriAPI.showToast(err.message, "err");
    } finally {
      st.aiSaladBusy = false;
      render();
    }
  }

  async function applyAiSaladAdjustments() {
    const adjs = st.aiSaladResult && st.aiSaladResult.data && st.aiSaladResult.data.portion_adjustments;
    if (!Array.isArray(adjs) || !adjs.length) {
      MaestriAPI.showToast("Nenhum ajuste para aplicar.", "warn");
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
      MaestriAPI.showToast(`Porções atualizadas (${res.applied_count} itens).`, "ok");
      await load();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  function renderAiAuditBox(res) {
    const { esc, fmt } = MaestriAPI;
    const d = res?.data || {};
    const actions = d.recommended_actions || [];
    const sc = Number(d.day_score || 0);
    return `
      <div class="m-card-tight">
        <div class="m-row-between" style="margin-bottom:8px">
          <div class="m-row">
            <span class="m-badge ${sc >= 8.5 ? "ok" : sc >= 7 ? "info" : "warn"}">Nota ${fmt.num(sc, 1)}/10</span>
            <strong>${esc(d.headline || "Avaliação do dia")}</strong>
          </div>
          <span class="m-xs">${res.offline ? "Resumo local" : "Quíron"}</span>
        </div>
        <div class="m-xs" style="margin-bottom:8px;line-height:1.55">
          <strong>Macros:</strong> ${esc(d.macro_verdict || "")}<br/>
          <strong>Proteína:</strong> ${esc(d.protein_distribution_note || "")}<br/>
          <strong>Custo:</strong> ${esc(d.cost_efficiency_note || "")}
        </div>
        ${(d.gaps_and_risks || []).length ? `
          <ul class="m-xs" style="margin:0 0 10px 18px;color:var(--warning)">
            ${d.gaps_and_risks.map((g) => `<li>${esc(g)}</li>`).join("")}
          </ul>
        ` : ""}
        ${actions.length ? `
          <div class="m-row">
            ${actions.map((a, idx) => `
              <button type="button" class="small primary" onclick="MaestriNutrition.applyAiAuditAction(${idx})">Aplicar: ${esc(a.label)}</button>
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
      <div class="m-card-tight">
        <div class="m-row-between" style="margin-bottom:8px">
          <div class="m-row">
            <strong>${esc(d.meal_title || "Refeição sugerida")}</strong>
            <span class="m-badge">${fmt.int(tot.kcal)} kcal</span>
            <span class="m-badge ok">P ${fmt.num(tot.protein, 1)}g</span>
            <span class="m-badge">C ${fmt.num(tot.carbs, 1)}g</span>
            <span class="m-badge">${fmt.currency(tot.cost)}</span>
          </div>
          <button type="button" class="small primary" onclick="MaestriNutrition.applySmartMealToPlan()">Adicionar ao plano</button>
        </div>
        <div class="m-xs" style="margin-bottom:8px">${esc(d.rationale || "")}</div>
        <div class="m-row" style="gap:6px;margin-bottom:8px">
          ${items.map((it) => `
            <span class="m-badge">${esc(it.food_name)}: <strong>${fmt.num(it.qty, it.qty_unit === "un" ? 1 : 0)} ${esc(it.qty_unit)}</strong></span>
          `).join("")}
        </div>
        ${d.prep_instructions ? `<div class="m-xs"><strong>Preparo:</strong> ${esc(d.prep_instructions)}</div>` : ""}
      </div>
    `;
  }

  function renderAiShoppingBox(res) {
    const { esc, fmt } = MaestriAPI;
    const d = res?.data || {};
    return `
      <div class="m-card-tight">
        <div class="m-row-between" style="margin-bottom:8px">
          <strong>${esc(d.headline || "Sugestões de economia")}</strong>
          ${d.estimated_savings_brl ? `<span class="m-badge ok">Economia ~${fmt.currency(d.estimated_savings_brl)}</span>` : ""}
        </div>
        <div class="m-grid-2" style="gap:12px">
          <div class="m-xs">
            <strong>Onde economizar</strong>
            <ul style="margin:4px 0 0 16px">
              ${(d.top_cost_drivers || []).map((x) => `<li>${esc(x)}</li>`).join("")}
              ${(d.saving_tips || []).map((x) => `<li style="color:var(--green)">${esc(x)}</li>`).join("")}
            </ul>
          </div>
          <div class="m-xs">
            <strong>Estoque e preparo</strong>
            <ul style="margin:4px 0 0 16px">
              ${(d.bulk_stock_alerts || []).map((x) => `<li style="color:var(--warning)">${esc(x)}</li>`).join("")}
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
      MaestriAPI.showToast("Avaliação pronta.", "ok");
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    } finally {
      st.aiBusy = "";
      render();
    }
  }

  async function applyAiAuditAction(idx) {
    const act = (st.aiAuditResult?.data?.recommended_actions || [])[idx];
    if (!act) return;
    if (!confirm(`Aplicar ajuste sugerido?\n\n${act.label}`)) return;
    try {
      await MaestriAPI.fetchJson("/api/maestri/ai/chat/execute", {
        method: "POST",
        body: { actions: [{ type: act.type, params: act.params }] },
      });
      MaestriAPI.markAllStale();
      MaestriAPI.showToast(`Aplicado: ${act.label}`, "ok");
      await load();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  function openSmartMealModal() {
    MaestriAPI.openModal({
      title: "Montar refeição",
      size: "sm",
      html: `
        <form id="smartMealForm">
          <div class="form-grid">
            <div class="field full">
              <label>O que você precisa?</label>
              <input type="text" id="smPrompt" placeholder="Ex.: Fechar 30g de proteína gastando até R$ 4,00..." />
            </div>
            <div class="field">
              <label>Onde adicionar</label>
              <select id="smMealKey">
                <option value="extra">Refeição extra</option>
                <option value="lanche">Lanche / Cuscuz</option>
                <option value="cafe">Café da Manhã</option>
                <option value="almoco">Almoço</option>
                <option value="jantar">Jantar</option>
              </select>
            </div>
            <div class="field">
              <label>Valor máximo (R$, opcional)</label>
              <input type="number" step="0.5" min="1" id="smBudget" placeholder="Ex.: 5.00" />
            </div>
          </div>
          <div class="m-row" style="justify-content:flex-end;margin-top:16px">
            <button type="button" onclick="MaestriAPI.closeModal()">Cancelar</button>
            <button type="submit" class="primary">Montar</button>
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
            MaestriAPI.showToast("Refeição montada.", "ok");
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
    if (!confirm(`Adicionar ${d.items.length} item(ns) de "${d.meal_title || "Refeição sugerida"}" ao plano?`)) return;
    const mkey = d.target_meal_key || "extra";
    const mealNameMap = {
      cafe: "Café da Manhã",
      almoco: "Almoço",
      lanche: "Lanche / Cuscuz",
      jantar: "Jantar",
      extra: d.meal_title || "Refeição Extra",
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
      MaestriAPI.showToast(`${actions.length} item(ns) adicionados.`, "ok");
      st.aiSmartMealResult = null;
      await load();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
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
      MaestriAPI.showToast("Análise de compras pronta.", "ok");
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    } finally {
      st.aiBusy = "";
      render();
    }
  }

  async function restockTeaJarQuick(jarId, grams = 50) {
    try {
      await MaestriAPI.fetchJson(`/api/maestri/chadex/jars/${encodeURIComponent(jarId)}/restock`, {
        method: "POST",
        body: { grams_added: Number(grams || 50), source: "shopping_list", notes: "Reposição pela lista de compras" },
      });
      MaestriAPI.showToast(`Pote reposto (+${grams}g).`, "ok");
      MaestriAPI.markAllStale("nutrition");
      await fetchShopping();
      render();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  function openQuironNutriChat() {
    const ov = st.overview || {};
    const prompt = `Estou no modo ${ov.active_mode?.name || "atual"} com ${Math.round(ov.totals?.kcal || 0)}/${Math.round(ov.targets?.kcal || 0)} kcal e ${Number(ov.totals?.protein || 0).toFixed(1)}/${Number(ov.targets?.protein || 0).toFixed(1)}g de proteína (R$ ${Number(ov.totals?.cost_daily || 0).toFixed(2)}/dia). Como posso melhorar meu plano hoje?`;
    if (window.MaestriFab) {
      window.MaestriFab.open({ mode: "nutricao", prompt });
    } else {
      MaestriAPI.switchTab("copilot");
    }
  }

  function askAiFixAttentionMicros() {
    const micros = (st.overview && st.overview.micros) || [];
    const low = micros.filter((m) => String(m.status || "").toUpperCase().includes("ATEN"));
    const listStr = low.map((m) => `${m.name} (${Math.round(m.pct || 0)}%)`).join(", ") || "vitaminas e minerais abaixo da meta";
    const prompt = `Os nutrientes abaixo da meta hoje são: ${listStr}. Sugira ajustes econômicos com alimentos acessíveis sem passar das calorias.`;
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
    shiftDate,
    goToday,
    updateMealTime,
    activateMode,
    toggleAutoScale,
    toggleMealLog,
    toggleTodayItem,
    toggleTodaySaladItem,
    restoreTodayMeal,
    restoreTodaySalad,
    removeTodayAddedItem,
    openAddTodayItemModal,
    openOffDietModal,
    deleteOffDiet,
    rebalanceToday,
    openQuironTodayChat,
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
    setMicroFilter,
    setShoppingDays,
    saveBulkStock,
    setFoodFilter,
    openFoodModal,
    deleteFood,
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
