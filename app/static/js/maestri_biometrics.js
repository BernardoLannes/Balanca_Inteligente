/* ==========================================================================
   Módulo 1: Biometria 2.0 (Single Source of Truth = Balança), Curva 30d + EMA,
   Hidratação 7d, Central Quíron AI Biométrica (TDEE Real & Simulador de Meta),
   Painel Semanal Cruzado & Exportação/Importação
   ========================================================================== */
(function () {
  "use strict";

  let _bio = null;
  let _weekly = null;
  let _bioChart = null;
  let _aiTrendResult = null;
  let _aiStrategyResult = null;
  let _busyAi = "";

  function container() {
    return document.getElementById("view-biometrics");
  }

  async function load() {
    const el = container();
    if (!el) return;
    if (!_bio) {
      el.innerHTML = `<div class="m-card m-loading">Carregando biometria e métricas da balança...</div>`;
    }
    const [bioRes, weeklyRes] = await Promise.allSettled([
      MaestriAPI.fetchJson("/api/maestri/biometrics"),
      MaestriAPI.fetchJson("/api/maestri/workouts/dashboard/weekly"),
    ]);
    if (bioRes.status !== "fulfilled") {
      el.innerHTML = `<div class="m-card"><div class="m-alert m-alert-danger">Erro ao carregar Biometria: ${MaestriAPI.esc(bioRes.reason?.message || "Falha")}</div></div>`;
      return;
    }
    _bio = bioRes.value;
    _weekly = weeklyRes.status === "fulfilled" ? weeklyRes.value : null;
    render();
  }

  function bmiBadgeClass(cat) {
    const c = String(cat || "").toLowerCase();
    if (c.includes("normal")) return "ok";
    if (c.includes("sobre") || c.includes("abaixo")) return "warn";
    return "err";
  }

  function render() {
    const el = container();
    if (!el || !_bio) return;

    const { esc, fmt, aiBtnAttrs } = MaestriAPI;
    const p = _bio.profile || {};
    const w = _bio.weight || {};
    const m = _bio.metrics || {};
    const opts = _bio.options || {};
    const cands = w.candidates || {};

    const sourcesMeta = [
      { key: "norm_7d", label: "Média 7d", desc: "Últimos 7 registros da balança" },
      { key: "ema_02", label: "EMA α=0,2", desc: "Suavização exponencial" },
      { key: "latest_raw", label: "Último Bruto", desc: w.latest_measured_at ? fmt.dateTime(w.latest_measured_at) : "Sem pesagens" },
      { key: "manual", label: "Manual", desc: "Override editável abaixo" },
    ];

    const waterTargetMl = Math.round((Number(m.water_target_l) || 3.5) * 1000);
    const waterTodayMl = Number(m.water_today_ml) || 0;
    const waterPct = Math.min(100, Math.round((waterTodayMl / Math.max(1, waterTargetMl)) * 100));
    const hyd7d = Array.isArray(m.hydration_history_7d) ? m.hydration_history_7d : [];

    const remKg = Number(m.remaining_to_target_kg);
    const remLabel = Number.isFinite(remKg)
      ? (remKg === 0 ? "Meta atingida!" : `${fmt.signed(remKg, 2, " kg")} até ${fmt.num(p.target_weight_kg, 2)} kg`)
      : "--";
    const daysLeft = m.days_to_deadline;
    const neededWeekly = (Number.isFinite(remKg) && daysLeft && daysLeft > 0)
      ? (remKg / (daysLeft / 7))
      : null;
    const goalPct = Number(m.goal_progress_pct ?? 0);

    const activeMode = m.active_diet_mode || {};
    const humanProfiles = opts.human_profiles || [];
    const activityFactors = opts.activity_factors || {};
    const hasChartPoints = Array.isArray(w.history_tail) && w.history_tail.length >= 2;

    el.innerHTML = `
      <div class="m-stack">
        <!-- Central Quíron AI Biométrica & Estratégia -->
        <div class="m-card" style="border-color:rgba(212,163,89,0.34);background:linear-gradient(155deg, rgba(212,163,89,0.06), rgba(18,21,26,0.98) 58%)">
          <div class="m-card-head" style="margin-bottom:10px">
            <div>
              <h2>Quíron AI — Inteligência Biométrica &amp; TDEE Real</h2>
              <div class="m-muted">Cruza pesagens (7d / EMA), TMB, GET, dieta e treinos para calibrar calorias, detectar platô e projetar sua meta.</div>
            </div>
            <div class="m-row" style="gap:6px;flex-wrap:wrap">
              <button type="button" class="btn-ai small" ${aiBtnAttrs("Analisar Tendência Biométrica")} onclick="MaestriBiometrics.runAiTrendAnalysis()">
                ${_busyAi === "trend" ? "Analisando..." : "Analisar Tendência & TDEE"}
              </button>
              <button type="button" class="small primary" onclick="MaestriBiometrics.openGoalStrategyModal()">
                Simular Meta
              </button>
              <button type="button" class="small" onclick="MaestriBiometrics.openQuironBioChat()">
                Conversar (Executivo)
              </button>
            </div>
          </div>

          <!-- Barra de Progresso até a Meta -->
          <div class="m-card-tight" style="margin-bottom:${(_aiTrendResult || _aiStrategyResult) ? "12px" : "0"}">
            <div class="m-row-between" style="margin-bottom:5px;gap:6px;flex-wrap:wrap">
              <span class="m-xs">
                <strong>${esc(p.goal_title || "Meta")}</strong> •
                Ref: <strong>${fmt.num(p.reference_weight_kg, 2)} kg</strong> → Atual: <strong style="color:var(--accent)">${fmt.num(m.active_weight_kg, 2)} kg</strong> → Meta: <strong style="color:var(--green)">${fmt.num(p.target_weight_kg, 2)} kg</strong>
              </span>
              <div class="m-row" style="gap:6px">
                <span class="m-badge info">${fmt.num(goalPct, 0)}% concluído</span>
                ${m.projected_eta_date ? `<span class="m-badge ok">ETA modo atual: ${fmt.date(m.projected_eta_date)} (~${fmt.num(m.projected_weeks_to_goal, 1)} sem)</span>` : ""}
                ${m.adaptive_tdee_kcal ? `<span class="m-badge purple" title="Gasto calórico real estimado pela variação da balança vs dieta">TDEE Real Est.: ~${fmt.int(m.adaptive_tdee_kcal)} kcal</span>` : ""}
              </div>
            </div>
            <div class="m-progress tall">
              <div class="m-progress-bar ok" style="width:${Math.max(2, Math.min(100, goalPct))}%"></div>
            </div>
          </div>

          ${_aiTrendResult ? renderAiTrendBox(_aiTrendResult) : ""}
          ${_aiStrategyResult ? renderAiStrategyBox(_aiStrategyResult) : ""}
        </div>

        <!-- Seletor da Fonte do Peso Ativo -->
        <div class="m-card">
          <div class="m-card-head">
            <div>
              <h2>⚖️ Fonte do Peso Ativo (Single Source of Truth)</h2>
              <div class="m-muted">Todas as fórmulas de TMB, GET, Auto-Escala e Micronutrientes usam o peso selecionado abaixo.</div>
            </div>
            <div class="m-row" style="gap:6px">
              <span class="m-badge info">${w.records_count || 0} pesagens</span>
              ${w.morning_evening_spread_kg !== null && w.morning_evening_spread_kg !== undefined
                ? `<span class="m-badge" title="Diferença média entre pesagens da noite e da manhã">Manhã↔Noite: ${fmt.signed(w.morning_evening_spread_kg, 2, " kg")}</span>`
                : ""}
              ${w.fallback_used ? `<span class="m-badge warn">Fallback Manual ativo</span>` : ""}
              <button type="button" class="small" onclick="MaestriBiometrics.load()">↻ Atualizar</button>
            </div>
          </div>
          <div class="m-source-grid">
            ${sourcesMeta.map((s) => {
              const val = cands[s.key];
              const isActive = w.selected_source === s.key;
              return `
                <button type="button" class="m-source-card ${isActive ? "active" : ""}" onclick="MaestriBiometrics.selectWeightSource('${s.key}')">
                  <div class="m-row-between" style="width:100%">
                    <span class="src-name">${esc(s.label)}</span>
                    ${isActive ? `<span class="m-badge info">ATIVO</span>` : ""}
                  </div>
                  <div class="src-val">${val !== null && val !== undefined ? `${fmt.num(val, 2)} kg` : "--"}</div>
                  <div class="src-desc">${esc(s.desc)}</div>
                </button>
              `;
            }).join("")}
          </div>
        </div>

        <!-- KPIs Principais -->
        <div class="m-grid-4">
          <div class="m-kpi">
            <span class="k-label">Peso Ativo</span>
            <span class="k-val" style="color:var(--accent)">${fmt.num(m.active_weight_kg, 2)} kg</span>
            <span class="k-sub">Ref (${fmt.date(p.reference_date)}): ${fmt.num(p.reference_weight_kg, 2)} kg • Δ ${fmt.signed(m.delta_from_reference_kg, 2, " kg")}</span>
          </div>

          <div class="m-kpi">
            <span class="k-label">IMC (OMS)</span>
            <span class="k-val">${fmt.num(m.bmi, 2)} <span class="m-badge ${bmiBadgeClass(m.bmi_category)}">${esc(m.bmi_category)}</span></span>
            <span class="k-sub">Faixa saudável: ${fmt.num(m.ideal_weight_min_kg, 1)} – ${fmt.num(m.ideal_weight_max_kg, 1)} kg</span>
          </div>

          <div class="m-kpi">
            <span class="k-label">TMB (Mifflin-St Jeor)</span>
            <span class="k-val">${fmt.int(m.tmb_kcal)} kcal</span>
            <span class="k-sub">${fmt.num(p.height_cm, 0)} cm • ${p.age} anos • Sexo ${esc(p.sex)}</span>
          </div>

          <div class="m-kpi">
            <span class="k-label">GET (Gasto Diário)</span>
            <span class="k-val">${fmt.int(m.get_kcal)} kcal</span>
            <span class="k-sub">Fator ${fmt.num(m.activity_factor, 3)} (${esc(m.activity_label)})${m.adaptive_tdee_kcal ? ` • Real ~${fmt.int(m.adaptive_tdee_kcal)}` : ""}</span>
          </div>

          <div class="m-kpi">
            <span class="k-label">Ritmo Semanal Estimado</span>
            <span class="k-val" style="color:${(m.estimated_weekly_rate_kg || 0) <= 0 ? "var(--green)" : "var(--amber)"}">${fmt.signed(m.estimated_weekly_rate_kg, 2, " kg/sem")}</span>
            <span class="k-sub">${esc(activeMode.name || "Dieta")} (${fmt.signed(m.delta_kcal_daily, 0, " kcal/d")} → ${fmt.int(m.target_kcal)} kcal)</span>
          </div>

          <div class="m-kpi">
            <span class="k-label">${esc(p.goal_title || "Meta")}</span>
            <span class="k-val">${daysLeft !== null && daysLeft !== undefined ? `${daysLeft} dias` : "--"}</span>
            <span class="k-sub">${esc(remLabel)}${neededWeekly !== null ? ` • Nec.: ${fmt.signed(neededWeekly, 2, " kg/sem")}` : ""}</span>
          </div>

          <div class="m-kpi">
            <span class="k-label">Massa Magra / Gordura</span>
            <span class="k-val">${m.lean_mass_kg !== null && m.lean_mass_kg !== undefined ? `${fmt.num(m.lean_mass_kg, 2)} kg` : "Preencha BF%"}</span>
            <span class="k-sub">${m.fat_mass_kg !== null && m.fat_mass_kg !== undefined ? `Gordura: ${fmt.num(m.fat_mass_kg, 2)} kg (${fmt.num(p.body_fat_pct, 1)}% BF)` : "Opcional no formulário de perfil"}</span>
          </div>

          <div class="m-kpi">
            <span class="k-label">Meta Hídrica Diária</span>
            <div class="m-row-between">
              <span class="k-val" style="color:var(--m-cyan)">${fmt.num(waterTodayMl / 1000, 2)} / ${fmt.num(m.water_target_l, 2)} L</span>
              <span class="m-badge ${waterPct >= 100 ? "ok" : waterPct >= 70 ? "info" : "warn"}">${waterPct}%</span>
            </div>
            <div class="m-progress" style="margin:4px 0 6px">
              <div class="m-progress-bar water" style="width:${waterPct}%"></div>
            </div>
            <div class="m-row" style="gap:4px">
              <button type="button" class="small primary" onclick="MaestriBiometrics.addWater(250)">+250</button>
              <button type="button" class="small primary" onclick="MaestriBiometrics.addWater(500)">+500</button>
              <button type="button" class="small" onclick="MaestriBiometrics.addWater(750)">+750</button>
              <button type="button" class="small" onclick="MaestriBiometrics.addWater(-250)" title="Corrigir">-250</button>
            </div>
          </div>
        </div>

        <!-- Curva Peso + EMA vs Meta & Hidratação 7d -->
        <div class="m-grid-2">
          <div class="m-card">
            <div class="m-card-head">
              <div>
                <h2>📈 Curva de Peso Real × EMA (α=0,2) × Meta</h2>
                <div class="m-xs">Últimas ${w.history_tail?.length || 0} pesagens • Ritmo real balança: <strong>${w.scale_weekly_delta_kg !== null && w.scale_weekly_delta_kg !== undefined ? fmt.signed(w.scale_weekly_delta_kg, 2, " kg/sem") : "--"}</strong></div>
              </div>
              <span class="m-badge">${fmt.num(w.scale_min_kg, 1)}–${fmt.num(w.scale_max_kg, 1)} kg</span>
            </div>
            ${hasChartPoints
              ? `<div style="position:relative;height:210px"><canvas id="bioWeightChart"></canvas></div>`
              : `<div class="m-muted">Registre ao menos 2 pesagens na balança para visualizar a curva EMA.</div>`}
          </div>

          <div class="m-card">
            <div class="m-card-head">
              <div>
                <h2>💧 Histórico de Hidratação (7 dias)</h2>
                <div class="m-xs">Média 7d: <strong>${fmt.num((m.hydration_avg_7d_ml || 0) / 1000, 2)} L/dia</strong> • Alvo: ${fmt.num(m.water_target_l, 2)} L</div>
              </div>
            </div>
            <div class="m-hyd-bars">
              ${hyd7d.map((d) => {
                const hPct = Math.min(100, Math.round(d.pct || 0));
                const lbl = String(d.date || "").slice(5);
                return `
                  <div class="m-hyd-col" title="${esc(d.date)}: ${d.water_ml} ml (${Math.round(d.pct || 0)}%)">
                    <div class="m-hyd-track">
                      <div class="m-hyd-fill ${d.pct >= 100 ? "ok" : ""}" style="height:${Math.max(4, hPct)}%"></div>
                    </div>
                    <span class="m-xs m-num">${d.water_ml > 0 ? `${(d.water_ml / 1000).toFixed(1)}L` : "–"}</span>
                    <span class="m-xs" style="color:var(--muted)">${esc(lbl)}</span>
                  </div>
                `;
              }).join("")}
            </div>
          </div>
        </div>

        <!-- Painel Semanal Cruzado -->
        ${renderWeeklyCrossPanel()}

        <!-- Formulário Editável do Perfil Biométrico -->
        <div class="m-card">
          <div class="m-card-head">
            <h2>🧬 Perfil Biométrico &amp; Parâmetros</h2>
            <span class="m-xs">Alterações recalculam Nutrição, Micros e Meta Hídrica automaticamente</span>
          </div>
          <form id="maestriBioForm" onsubmit="MaestriBiometrics.saveProfile(event)">
            <div class="form-grid" style="grid-template-columns:repeat(auto-fit,minmax(190px,1fr))">
              <div class="field">
                <label>Perfil da Balança Vinculado</label>
                <select id="bioProfileId">
                  <option value="">Automático (1º perfil humano)</option>
                  ${humanProfiles.map((hp) => `<option value="${hp.id}" ${Number(p.profile_id) === Number(hp.id) ? "selected" : ""}>${esc(hp.name)}</option>`).join("")}
                </select>
              </div>
              <div class="field">
                <label>Altura (cm)</label>
                <input type="number" step="0.5" id="bioHeight" value="${p.height_cm ?? 178}" required />
              </div>
              <div class="field">
                <label>Idade (anos)</label>
                <input type="number" id="bioAge" value="${p.age ?? 23}" required />
              </div>
              <div class="field">
                <label>Sexo (Mifflin-St Jeor)</label>
                <select id="bioSex">
                  <option value="M" ${p.sex === "M" ? "selected" : ""}>Masculino</option>
                  <option value="F" ${p.sex === "F" ? "selected" : ""}>Feminino</option>
                </select>
              </div>
              <div class="field">
                <label>Nível de Atividade</label>
                <select id="bioActivity">
                  ${Object.entries(activityFactors).map(([k, v]) =>
                    `<option value="${esc(k)}" ${p.activity_level === k ? "selected" : ""}>${esc(v.label)} (${v.factor}x)</option>`
                  ).join("")}
                </select>
              </div>
              <div class="field">
                <label>Fator Atividade Custom (opcional)</label>
                <input type="number" step="0.01" id="bioCustomAf" value="${p.custom_activity_factor ?? ""}" placeholder="Ex.: 1.55" />
              </div>
              <div class="field">
                <label>Gordura Corporal BF% (opcional)</label>
                <input type="number" step="0.1" id="bioBf" value="${p.body_fat_pct ?? ""}" placeholder="Ex.: 15.5" />
              </div>
              <div class="field">
                <label>Peso Manual Override (kg)</label>
                <input type="number" step="0.05" id="bioManualW" value="${p.manual_weight_kg ?? 77.75}" />
              </div>
              <div class="field">
                <label>Peso Inicial de Referência (kg)</label>
                <input type="number" step="0.05" id="bioRefW" value="${p.reference_weight_kg ?? 77.75}" />
              </div>
              <div class="field">
                <label>Data de Referência</label>
                <input type="text" id="bioRefDate" value="${esc(p.reference_date || "2026-12-11")}" placeholder="YYYY-MM-DD" />
              </div>
              <div class="field">
                <label>Peso Meta (kg)</label>
                <input type="number" step="0.05" id="bioTargetW" value="${p.target_weight_kg ?? 73.0}" />
              </div>
              <div class="field">
                <label>Prazo da Meta (YYYY-MM-DD)</label>
                <input type="text" id="bioDeadline" value="${esc(p.goal_deadline || "2027-02-09")}" />
              </div>
              <div class="field" style="grid-column:span 2">
                <label>Título da Meta</label>
                <input type="text" id="bioGoalTitle" value="${esc(p.goal_title || "")}" />
              </div>
              <div class="field">
                <label>Água base (ml/kg)</label>
                <input type="number" step="1" id="bioWaterKg" value="${p.water_ml_per_kg ?? 40}" />
              </div>
              <div class="field">
                <label>Água bônus treino (ml)</label>
                <input type="number" step="50" id="bioWaterBonus" value="${p.water_bonus_ml ?? 500}" />
              </div>
            </div>
            <div class="m-row-between" style="margin-top:14px">
              <span class="m-xs">Altura, sexo e meta sincronizam automaticamente com o perfil da balança vinculada.</span>
              <button type="submit" class="primary">Salvar Biometria</button>
            </div>
          </form>
        </div>

        <!-- Barra de Exportação & Importação -->
        <div class="m-card">
          <div class="m-card-head">
            <h2>📦 Backup, Exportação &amp; Importação (Quíron AI)</h2>
            <span class="m-xs">100% portável — JSON completo, Excel (.xlsx) com 7 abas e CSVs individuais</span>
          </div>
          <div class="m-row" style="gap:8px">
            <a class="btn primary" href="/api/maestri/export/json" download="quiron_backup.json">⬇️ Baixar JSON</a>
            <a class="btn btn-ok" href="/api/maestri/export/xlsx" download="quiron_dados.xlsx">📊 Baixar Excel (.xlsx)</a>
            <select id="bioCsvSelect" class="inline-select" style="height:36px">
              <option value="foods">CSV: Alimentos</option>
              <option value="shopping">CSV: Compras (7d)</option>
              <option value="workouts">CSV: Treinos</option>
              <option value="tea_jars">CSV: Estoque Chás</option>
              <option value="chadex">CSV: CháDex</option>
            </select>
            <button type="button" onclick="MaestriBiometrics.downloadCsv()">⬇️ Baixar CSV</button>
            <label class="btn" style="cursor:pointer;margin:0">
              ⬆️ Importar JSON
              <input type="file" accept=".json,application/json" style="display:none" onchange="MaestriBiometrics.importJson(event)" />
            </label>
          </div>
        </div>
      </div>
    `;

    if (hasChartPoints) {
      requestAnimationFrame(drawBioWeightChart);
    }
  }

  function renderAiTrendBox(res) {
    const { esc } = MaestriAPI;
    const d = res?.data || {};
    const actions = d.recommended_actions || [];
    return `
      <div class="m-card-tight" style="border-color:rgba(212,163,89,0.36);background:var(--surface-2);margin-bottom:8px">
        <div class="m-row-between" style="margin-bottom:6px;gap:6px;flex-wrap:wrap">
          <div class="m-row" style="gap:6px">
            <span class="m-badge purple">${esc(d.status_badge || "Diagnóstico")}</span>
            <strong>${esc(d.headline || "Análise Biométrica Quíron AI")}</strong>
          </div>
          <span class="m-xs">${res.offline ? "Análise Local" : esc(res.model_used || "Quíron AI")}</span>
        </div>
        <div class="m-grid-2" style="gap:8px;margin-bottom:8px">
          <div class="m-xs" style="color:var(--text-soft)"><strong>Tendência:</strong> ${esc(d.trend_diagnosis || "")}</div>
          <div class="m-xs" style="color:var(--text-soft)"><strong>TDEE / GET:</strong> ${esc(d.tdee_assessment || "")}</div>
          <div class="m-xs" style="color:var(--text-soft)"><strong>Viabilidade:</strong> ${esc(d.goal_feasibility || "")}</div>
          <div class="m-xs" style="color:var(--text-soft)"><strong>Hidratação:</strong> ${esc(d.hydration_note || "")}</div>
        </div>
        ${(d.practical_recommendations || []).length ? `
          <ul class="m-xs" style="margin:0 0 8px 18px;color:var(--text)">
            ${d.practical_recommendations.map((r) => `<li>${esc(r)}</li>`).join("")}
          </ul>
        ` : ""}
        ${actions.length ? `
          <div class="m-row" style="gap:6px;flex-wrap:wrap">
            ${actions.map((a, idx) => `
              <button type="button" class="small primary" onclick="MaestriBiometrics.applyAiTrendAction(${idx})">Aplicar: ${esc(a.label)}</button>
            `).join("")}
          </div>
        ` : ""}
      </div>
    `;
  }

  function renderAiStrategyBox(res) {
    const { esc, fmt } = MaestriAPI;
    const d = res?.data || {};
    const phases = d.phases || [];
    return `
      <div class="m-card-tight" style="border-color:rgba(78,163,120,0.4);background:var(--surface-2)">
        <div class="m-row-between" style="margin-bottom:6px;gap:6px;flex-wrap:wrap">
          <strong>${esc(d.strategy_name || "Estratégia Simulada")}</strong>
          <div class="m-row" style="gap:6px">
            <span class="m-badge info">Ritmo: ${fmt.signed(d.required_weekly_kg, 2, " kg/sem")}</span>
            <button type="button" class="small btn-ok" onclick="MaestriBiometrics.applySimulatedStrategy()">Aplicar na Biometria &amp; Dieta</button>
          </div>
        </div>
        <div class="m-xs" style="color:var(--text-soft);margin-bottom:8px">${esc(d.verdict || "")}</div>
        <div class="m-grid-2" style="gap:8px;margin-bottom:6px">
          ${phases.map((ph) => `
            <div class="m-card-tight" style="padding:8px 10px">
              <div class="m-row-between m-xs">
                <strong>${esc(ph.phase_name)}</strong>
                <span class="m-badge purple">${ph.duration_weeks} sem • ${esc(ph.mode_id)}</span>
              </div>
              <div class="m-xs" style="margin-top:4px;color:var(--text-soft)">${esc(ph.focus)}</div>
            </div>
          `).join("")}
        </div>
        ${(d.risk_warnings || []).length ? `<div class="m-xs" style="color:var(--m-gold)">Atenção: ${d.risk_warnings.map((w) => esc(w)).join(" • ")}</div>` : ""}
      </div>
    `;
  }

  function drawBioWeightChart() {
    const canvas = document.getElementById("bioWeightChart");
    if (!canvas || typeof Chart === "undefined" || !_bio) return;
    if (_bioChart) {
      _bioChart.destroy();
      _bioChart = null;
    }
    const tail = _bio.weight?.history_tail || [];
    const targetW = Number(_bio.profile?.target_weight_kg || 0);
    const labels = tail.map((pt) => {
      const d = new Date(pt.measured_at);
      return Number.isNaN(d.getTime()) ? String(pt.measured_at).slice(5, 10) : d.toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit" });
    });
    const rawVals = tail.map((pt) => pt.weight_kg);
    const emaVals = tail.map((pt) => pt.ema_kg ?? pt.weight_kg);
    const datasets = [
      {
        label: "Peso Bruto (kg)",
        data: rawVals,
        borderColor: "rgba(148, 163, 184, 0.55)",
        backgroundColor: "rgba(148, 163, 184, 0.12)",
        pointRadius: 3,
        borderWidth: 1.5,
        tension: 0.25,
      },
      {
        label: "Tendência EMA α=0,2",
        data: emaVals,
        borderColor: "#d4a359",
        backgroundColor: "rgba(212, 163, 89, 0.14)",
        pointRadius: 2,
        borderWidth: 2.6,
        tension: 0.35,
        fill: true,
      },
    ];
    if (targetW > 20) {
      datasets.push({
        label: `Meta (${targetW} kg)`,
        data: tail.map(() => targetW),
        borderColor: "#4ea378",
        borderDash: [6, 5],
        pointRadius: 0,
        borderWidth: 1.6,
      });
    }
    _bioChart = new Chart(canvas.getContext("2d"), {
      type: "line",
      data: { labels, datasets },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { labels: { color: "#cbd5e1", boxWidth: 12, font: { size: 11 } } },
        },
        scales: {
          x: { ticks: { color: "#94a3b8", font: { size: 10 } }, grid: { color: "rgba(148,163,184,0.08)" } },
          y: { ticks: { color: "#94a3b8", font: { size: 10 } }, grid: { color: "rgba(148,163,184,0.1)" } },
        },
      },
    });
  }

  function renderWeeklyCrossPanel() {
    const { esc, fmt } = MaestriAPI;
    if (!_weekly) {
      return `
        <div class="m-card">
          <div class="m-card-head">
            <h2>📊 Painel Semanal Cruzado (Treinos × Dieta × Peso)</h2>
            <span class="m-badge">Aguardando dados de treino</span>
          </div>
          <div class="m-muted">Assim que houver registros de treino, o cruzamento de 7 dias aparecerá aqui.</div>
        </div>
      `;
    }
    const byMod = _weekly.workouts_by_modality || {};
    const progs = _weekly.real_progressions || [];
    const alerts = _weekly.technical_alerts || [];

    return `
      <div class="m-card">
        <div class="m-card-head">
          <h2>📊 Painel Semanal Cruzado (7 dias)</h2>
          <div class="m-row">
            <span class="m-badge ok">🔥 Streak: ${_weekly.streak_weeks ?? 0} sem</span>
            ${_weekly.rain_rescheduled_count ? `<span class="m-badge info">🌧️ ${_weekly.rain_rescheduled_count} reagendamento(s) chuva</span>` : ""}
          </div>
        </div>
        <div class="m-grid-4">
          <button type="button" class="m-card-tight m-clickable-row" style="text-align:left;cursor:pointer" onclick="MaestriAPI.switchTab('workouts')">
            <div class="m-xs" style="text-transform:uppercase">Treinos (7d) →</div>
            <div class="m-num" style="font-size:1.35rem;font-weight:700;margin-top:3px">${_weekly.workouts_7d ?? 0} sessões</div>
            <div class="m-xs">Calis: ${byMod.calistenia || 0} • Corrida: ${byMod.corrida || 0} • Fut: ${byMod.futebol || 0}</div>
          </button>
          <button type="button" class="m-card-tight m-clickable-row" style="text-align:left;cursor:pointer" onclick="MaestriAPI.switchTab('nutrition')">
            <div class="m-xs" style="text-transform:uppercase">Adesão Dieta (7d) →</div>
            <div class="m-num" style="font-size:1.35rem;font-weight:700;margin-top:3px;color:${(_weekly.diet_adherence_7d_pct || 0) >= 80 ? "var(--green)" : "var(--amber)"}">${fmt.pct(_weekly.diet_adherence_7d_pct, 0)}</div>
            <div class="m-progress slim" style="margin-top:6px">
              <div class="m-progress-bar ${(_weekly.diet_adherence_7d_pct || 0) >= 80 ? "ok" : "warn"}" style="width:${Math.min(100, _weekly.diet_adherence_7d_pct || 0)}%"></div>
            </div>
          </button>
          <button type="button" class="m-card-tight m-clickable-row" style="text-align:left;cursor:pointer" onclick="MaestriAPI.switchTab('scale')">
            <div class="m-xs" style="text-transform:uppercase">Peso 7d / EMA →</div>
            <div class="m-num" style="font-size:1.35rem;font-weight:700;margin-top:3px">${fmt.num(_weekly.weight_7d_kg, 2)} / ${fmt.num(_weekly.weight_ema_kg, 2)} kg</div>
            <div class="m-xs">Variação 7d: ${fmt.signed(_weekly.weight_delta_7d, 2, " kg")}</div>
          </button>
          <button type="button" class="m-card-tight m-clickable-row" style="text-align:left;cursor:pointer" onclick="MaestriAPI.switchTab('workouts')">
            <div class="m-xs" style="text-transform:uppercase">Qualidade P/E →</div>
            <div class="m-num" style="font-size:1.35rem;font-weight:700;margin-top:3px">${progs.length} prog. • ${alerts.length} alert.</div>
            <div class="m-xs">${alerts.length ? "Atenção técnica em séries recentes" : "Execução técnica consistente"}</div>
          </button>
        </div>
        ${alerts.length ? `
          <div class="m-alert m-alert-danger" style="margin-top:10px">
            <div><strong>⚠️ Alertas Técnicos (P≥9 &amp; E≤6):</strong> ${alerts.slice(0, 3).map((a) => esc(typeof a === "string" ? a : (a.message || a.exercise_name || JSON.stringify(a)))).join(" • ")}</div>
          </div>
        ` : ""}
      </div>
    `;
  }

  /* ---------- AÇÕES QUÍRON AI BIOMETRIA ---------- */

  async function runAiTrendAnalysis() {
    _busyAi = "trend";
    render();
    try {
      _aiTrendResult = await MaestriAPI.fetchJson("/api/maestri/ai/biometrics/analyze", { method: "POST" });
      MaestriAPI.showToast("Diagnóstico biométrico concluído!", "ok");
    } catch (err) {
      MaestriAPI.showToast(`Análise IA: ${err.message}`, "err");
    } finally {
      _busyAi = "";
      render();
    }
  }

  async function applyAiTrendAction(idx) {
    const act = (_aiTrendResult?.data?.recommended_actions || [])[idx];
    if (!act) return;
    if (!confirm(`Confirmar alteração sugerida pelo Quíron AI?\n\n${act.label}`)) return;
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

  function openGoalStrategyModal() {
    const { esc } = MaestriAPI;
    const p = _bio?.profile || {};
    MaestriAPI.openModal({
      title: "🎯 Simulador de Estratégia de Meta (Quíron AI)",
      size: "sm",
      html: `
        <form id="bioStrategyForm">
          <div class="form-grid">
            <div class="field">
              <label>Peso Meta (kg)</label>
              <input type="number" step="0.1" id="stTargetW" required value="${p.target_weight_kg ?? 73.0}" />
            </div>
            <div class="field">
              <label>Prazo (YYYY-MM-DD)</label>
              <input type="date" id="stDeadline" required value="${esc(p.goal_deadline || "2027-02-09")}" />
            </div>
            <div class="field full">
              <label>Prioridade Estratégica</label>
              <select id="stPriority">
                <option value="definicao_preservando_forca">Definição máxima preservando força &amp; massa magra</option>
                <option value="perda_rapida_controlada">Secar mais rápido dentro do limite seguro</option>
                <option value="recomposicao_corporal">Recomposição corporal (perder gordura ganhando força)</option>
                <option value="ganho_limpo_massa">Ganho limpo de massa magra (Lean Bulking)</option>
              </select>
            </div>
          </div>
          <div class="m-row" style="justify-content:flex-end;margin-top:14px;gap:6px">
            <button type="button" onclick="MaestriAPI.closeModal()">Cancelar</button>
            <button type="submit" class="btn-ai">✨ Simular Plano em Fases</button>
          </div>
        </form>
      `,
      onMount(body, close) {
        body.querySelector("#bioStrategyForm").addEventListener("submit", async (ev) => {
          ev.preventDefault();
          const payload = {
            target_weight_kg: Number(body.querySelector("#stTargetW").value),
            goal_deadline: body.querySelector("#stDeadline").value,
            priority: body.querySelector("#stPriority").value,
          };
          close();
          _busyAi = "strategy";
          render();
          try {
            _aiStrategyResult = await MaestriAPI.fetchJson("/api/maestri/ai/biometrics/goal-strategy", {
              method: "POST",
              body: payload,
            });
            MaestriAPI.showToast("Estratégia em fases simulada!", "ok");
          } catch (err) {
            MaestriAPI.showToast(err.message, "err");
          } finally {
            _busyAi = "";
            render();
          }
        });
      },
    });
  }

  async function applySimulatedStrategy() {
    const d = _aiStrategyResult?.data;
    if (!d) return;
    if (!confirm(`Confirmar aplicação da estratégia "${d.strategy_name || "Simulada"}" na Biometria e Modo de Dieta?`)) return;
    const actions = [];
    if (d.apply_biometrics_patch) {
      actions.push({ type: "update_biometrics", params: d.apply_biometrics_patch });
    }
    if (d.recommended_mode_id) {
      actions.push({ type: "activate_diet_mode", params: { mode_id: d.recommended_mode_id } });
    }
    try {
      await MaestriAPI.fetchJson("/api/maestri/ai/chat/execute", {
        method: "POST",
        body: { actions },
      });
      MaestriAPI.markAllStale();
      MaestriAPI.showToast("Estratégia aplicada na Biometria e no Modo de Dieta!", "ok");
      await load();
    } catch (err) {
      MaestriAPI.showToast(`Erro ao aplicar estratégia: ${err.message}`, "err");
    }
  }

  function openQuironBioChat() {
    const m = _bio?.metrics || {};
    const prompt = `Analise minha biometria atual: peso ativo ${m.active_weight_kg} kg, GET ${Math.round(m.get_kcal || 0)} kcal, modo ${m.active_diet_mode?.name || "atual"} (${Math.round(m.target_kcal || 0)} kcal) e me diga se devo ajustar algo para atingir minha meta com qualidade.`;
    if (window.MaestriFab) {
      window.MaestriFab.open({ mode: "executivo", prompt });
    } else {
      MaestriAPI.switchTab("copilot");
    }
  }

  async function selectWeightSource(source) {
    try {
      _bio = await MaestriAPI.fetchJson("/api/maestri/biometrics", {
        method: "PUT",
        body: { weight_source: source },
      });
      MaestriAPI.markAllStale("biometrics");
      MaestriAPI.showToast(`Peso ativo alterado para ${source}.`, "ok");
      render();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  async function addWater(deltaMl) {
    try {
      const res = await MaestriAPI.fetchJson("/api/maestri/hydration", {
        method: "POST",
        body: { delta_ml: deltaMl },
      });
      if (_bio && _bio.metrics) {
        _bio.metrics.water_today_ml = res.water_ml;
      }
      MaestriAPI.showToast(`Hidratação atualizada: ${res.water_ml} ml`, "ok");
      await load();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  async function saveProfile(ev) {
    ev.preventDefault();
    const numVal = (id) => {
      const raw = document.getElementById(id).value;
      return raw === "" ? null : Number(raw);
    };
    const pidRaw = document.getElementById("bioProfileId").value;
    const payload = {
      profile_id: pidRaw ? Number(pidRaw) : null,
      height_cm: numVal("bioHeight"),
      age: parseInt(document.getElementById("bioAge").value, 10),
      sex: document.getElementById("bioSex").value,
      activity_level: document.getElementById("bioActivity").value,
      custom_activity_factor: numVal("bioCustomAf"),
      body_fat_pct: numVal("bioBf"),
      manual_weight_kg: numVal("bioManualW"),
      reference_weight_kg: numVal("bioRefW"),
      reference_date: document.getElementById("bioRefDate").value.trim() || "2026-12-11",
      target_weight_kg: numVal("bioTargetW"),
      goal_deadline: document.getElementById("bioDeadline").value.trim() || "2027-02-09",
      goal_title: document.getElementById("bioGoalTitle").value.trim(),
      water_ml_per_kg: numVal("bioWaterKg"),
      water_bonus_ml: numVal("bioWaterBonus"),
    };
    try {
      _bio = await MaestriAPI.fetchJson("/api/maestri/biometrics", {
        method: "PUT",
        body: payload,
      });
      MaestriAPI.markAllStale("biometrics");
      MaestriAPI.showToast("Biometria salva e sincronizada!", "ok");
      render();
    } catch (err) {
      MaestriAPI.showToast(`Erro ao salvar: ${err.message}`, "err");
    }
  }

  function downloadCsv() {
    const sel = document.getElementById("bioCsvSelect");
    const table = sel ? sel.value : "foods";
    window.location.href = `/api/maestri/export/csv?table=${encodeURIComponent(table)}`;
  }

  async function importJson(ev) {
    const file = ev.target.files && ev.target.files[0];
    ev.target.value = "";
    if (!file) return;
    if (!confirm(`Importar backup "${file.name}"? Os registros correspondentes serão atualizados/mesclados.`)) return;
    try {
      const text = await file.text();
      const parsed = JSON.parse(text);
      await MaestriAPI.fetchJson("/api/maestri/import/json", {
        method: "POST",
        body: parsed,
      });
      MaestriAPI.markAllStale();
      MaestriAPI.showToast("Backup JSON importado com sucesso!", "ok");
      await load();
    } catch (err) {
      MaestriAPI.showToast(`Falha na importação: ${err.message}`, "err");
    }
  }

  window.addEventListener("maestri:ai-status", () => {
    if (MaestriAPI.state.activeTab === "biometrics" && _bio) render();
  });

  window.MaestriBiometrics = {
    load,
    selectWeightSource,
    addWater,
    saveProfile,
    downloadCsv,
    importJson,
    runAiTrendAnalysis,
    applyAiTrendAction,
    openGoalStrategyModal,
    applySimulatedStrategy,
    openQuironBioChat,
  };
})();
