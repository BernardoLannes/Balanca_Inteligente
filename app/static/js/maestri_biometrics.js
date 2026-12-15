/* ==========================================================================
   Corpo & Metas — Peso de referência, cálculos diários, água e exportação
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
      el.innerHTML = MaestriAPI.skeletonHtml(3);
    }
    const [bioRes, weeklyRes] = await Promise.allSettled([
      MaestriAPI.fetchJson("/api/maestri/biometrics"),
      MaestriAPI.fetchJson("/api/maestri/workouts/dashboard/weekly"),
    ]);
    if (bioRes.status !== "fulfilled") {
      el.innerHTML = `<div class="m-card"><div class="m-alert m-alert-danger">${MaestriAPI.esc(bioRes.reason?.message || "Não foi possível carregar seus dados agora.")}</div></div>`;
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

    const { esc, fmt, aiBtnAttrs, icon } = MaestriAPI;
    const p = _bio.profile || {};
    const w = _bio.weight || {};
    const m = _bio.metrics || {};
    const opts = _bio.options || {};
    const cands = w.candidates || {};

    const sourcesMeta = [
      { key: "norm_7d", label: "Média 7 dias", desc: "Últimos 7 registros" },
      { key: "ema_02", label: "Tendência", desc: "Curva suavizada" },
      { key: "latest_raw", label: "Último peso", desc: w.latest_measured_at ? fmt.dateTime(w.latest_measured_at) : "Sem pesagens" },
      { key: "manual", label: "Manual", desc: "Valor definido abaixo" },
    ];
    const activeSourceLabel = (sourcesMeta.find((s) => s.key === w.selected_source) || sourcesMeta[0]).label;

    const waterTargetMl = Math.round((Number(m.water_target_l) || 3.5) * 1000);
    const waterTodayMl = Number(m.water_today_ml) || 0;
    const waterPct = Math.min(100, Math.round((waterTodayMl / Math.max(1, waterTargetMl)) * 100));
    const hyd7d = Array.isArray(m.hydration_history_7d) ? m.hydration_history_7d : [];

    const remKg = Number(m.remaining_to_target_kg);
    const remLabel = Number.isFinite(remKg)
      ? (Math.abs(remKg) < 0.05 ? "Meta atingida" : `${fmt.signed(remKg, 2, " kg")} até ${fmt.num(p.target_weight_kg, 2)} kg`)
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
        <!-- Ponto focal: Peso, Meta e Ações -->
        <div class="m-card">
          <div class="m-card-head" style="margin-bottom:14px">
            <div>
              <div class="q-metric-label">${esc(p.goal_title || "Meta atual")} · ${esc(activeSourceLabel)}</div>
              <div class="m-row" style="align-items:baseline;gap:12px;margin-top:4px">
                <span class="q-focal-metric">${fmt.num(m.active_weight_kg, 2)} kg</span>
                <span class="m-badge ok">${fmt.num(goalPct, 0)}% da meta</span>
                ${m.adaptive_tdee_kcal ? `<span class="m-badge">Gasto real ~${fmt.int(m.adaptive_tdee_kcal)} kcal/dia</span>` : ""}
              </div>
              <div class="m-xs" style="margin-top:4px">
                ${esc(remLabel)}${daysLeft != null ? ` · ${daysLeft} dias restantes` : ""}${m.projected_eta_date ? ` · Previsão ${fmt.date(m.projected_eta_date)}` : ""}
              </div>
            </div>
            <div class="m-row">
              <button type="button" class="btn-ai small" ${aiBtnAttrs("Analisar tendência")} onclick="MaestriBiometrics.runAiTrendAnalysis()">
                ${_busyAi === "trend" ? "Analisando..." : "Analisar tendência"}
              </button>
              <button type="button" class="small" onclick="MaestriBiometrics.openGoalStrategyModal()">
                Simular meta
              </button>
              <button type="button" class="small ghost" onclick="MaestriBiometrics.openQuironBioChat()">
                Perguntar ao Quíron
              </button>
            </div>
          </div>

          <div class="m-progress tall" style="margin-bottom:8px">
            <div class="m-progress-bar ok" style="width:${Math.max(2, Math.min(100, goalPct))}%"></div>
          </div>
          <div class="m-row-between m-xs">
            <span>Início (${fmt.date(p.reference_date)}): ${fmt.num(p.reference_weight_kg, 2)} kg</span>
            <span>Diferença: ${fmt.signed(m.delta_from_reference_kg, 2, " kg")}</span>
            <span>Meta: ${fmt.num(p.target_weight_kg, 2)} kg</span>
          </div>

          ${_aiTrendResult ? `<div class="q-divider"></div>${renderAiTrendBox(_aiTrendResult)}` : ""}
          ${_aiStrategyResult ? `<div class="q-divider"></div>${renderAiStrategyBox(_aiStrategyResult)}` : ""}
        </div>

        <!-- Água Hoje + Resumo Corporal -->
        <div class="m-grid-2">
          <div class="m-card">
            <div class="m-card-head" style="margin-bottom:10px">
              <div>
                <h2>Água hoje</h2>
                <div class="m-xs">Meta diária: ${fmt.num(m.water_target_l, 2)} L</div>
              </div>
              <span class="m-badge ${waterPct >= 100 ? "ok" : waterPct >= 70 ? "info" : "warn"}">${waterPct}%</span>
            </div>
            <div class="q-metric-val" style="font-size:1.55rem;margin-bottom:8px">${fmt.num(waterTodayMl / 1000, 2)} L</div>
            <div class="m-progress tall" style="margin-bottom:12px">
              <div class="m-progress-bar water" style="width:${waterPct}%"></div>
            </div>
            <div class="m-row">
              <button type="button" class="small primary" onclick="MaestriBiometrics.addWater(250)">+250 ml</button>
              <button type="button" class="small primary" onclick="MaestriBiometrics.addWater(500)">+500 ml</button>
              <button type="button" class="small" onclick="MaestriBiometrics.addWater(750)">+750 ml</button>
              <button type="button" class="small ghost" onclick="MaestriBiometrics.addWater(-250)" title="Subtrair 250 ml">-250</button>
            </div>
          </div>

          <div class="m-card">
            <div class="m-card-head" style="margin-bottom:12px">
              <h2>Referências do corpo</h2>
              <span class="m-xs">${fmt.num(p.height_cm, 0)} cm · ${p.age} anos</span>
            </div>
            <div class="q-metric-row" style="gap:18px 24px">
              <div class="q-metric-item">
                <span class="q-metric-label">IMC</span>
                <span class="q-metric-val">${fmt.num(m.bmi, 1)}</span>
                <span class="m-xs"><span class="m-badge ${bmiBadgeClass(m.bmi_category)}">${esc(m.bmi_category)}</span></span>
              </div>
              <div class="q-metric-item">
                <span class="q-metric-label">Gasto em repouso</span>
                <span class="q-metric-val">${fmt.int(m.tmb_kcal)} kcal</span>
                <span class="m-xs">Base diária</span>
              </div>
              <div class="q-metric-item">
                <span class="q-metric-label">Gasto diário</span>
                <span class="q-metric-val">${fmt.int(m.get_kcal)} kcal</span>
                <span class="m-xs">${esc(m.activity_label)}</span>
              </div>
              <div class="q-metric-item">
                <span class="q-metric-label">Ritmo previsto</span>
                <span class="q-metric-val" style="color:${(m.estimated_weekly_rate_kg || 0) <= 0 ? "var(--green)" : "var(--warning)"}">${fmt.signed(m.estimated_weekly_rate_kg, 2, " kg/sem")}</span>
                <span class="m-xs">${esc(activeMode.name || "Dieta")} (${fmt.int(m.target_kcal)} kcal)</span>
              </div>
              <div class="q-metric-item">
                <span class="q-metric-label">Massa magra</span>
                <span class="q-metric-val">${m.lean_mass_kg != null ? `${fmt.num(m.lean_mass_kg, 1)} kg` : "--"}</span>
                <span class="m-xs">${m.fat_mass_kg != null ? `${fmt.num(p.body_fat_pct, 1)}% gordura` : "Informe % nos ajustes"}</span>
              </div>
              ${neededWeekly != null ? `
                <div class="q-metric-item">
                  <span class="q-metric-label">Ritmo necessário</span>
                  <span class="q-metric-val">${fmt.signed(neededWeekly, 2, " kg/sem")}</span>
                  <span class="m-xs">Para cumprir o prazo</span>
                </div>
              ` : ""}
            </div>
          </div>
        </div>

        <!-- Curva de peso e Histórico de água -->
        <div class="m-grid-2">
          <div class="m-card">
            <div class="m-card-head">
              <div>
                <h2>Curva de peso e tendência</h2>
                <div class="m-xs">Últimas ${w.history_tail?.length || 0} pesagens · Ritmo recente: <strong>${w.scale_weekly_delta_kg != null ? fmt.signed(w.scale_weekly_delta_kg, 2, " kg/sem") : "--"}</strong></div>
              </div>
              ${w.scale_min_kg != null && w.scale_max_kg != null ? `<span class="m-badge">${fmt.num(w.scale_min_kg, 1)}–${fmt.num(w.scale_max_kg, 1)} kg</span>` : ""}
            </div>
            ${hasChartPoints
              ? `<div style="position:relative;height:210px"><canvas id="bioWeightChart"></canvas></div>`
              : `<div class="m-muted">Registre ao menos 2 pesagens para ver a curva de tendência.</div>`}
          </div>

          <div class="m-card">
            <div class="m-card-head">
              <div>
                <h2>Água nos últimos 7 dias</h2>
                <div class="m-xs">Média: <strong>${fmt.num((m.hydration_avg_7d_ml || 0) / 1000, 2)} L/dia</strong></div>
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
                    <span class="m-xs" style="color:var(--text-tertiary)">${esc(lbl)}</span>
                  </div>
                `;
              }).join("")}
            </div>
          </div>
        </div>

        <!-- Resumo da semana -->
        ${renderWeeklyCrossPanel()}

        <!-- Divulgação progressiva: Editar dados, metas e fonte de peso -->
        <details class="q-disclosure">
          <summary>
            <span>Editar dados, metas e peso de referência</span>
            <span class="m-xs">Usado nos cálculos de alimentação e água ${icon("chevronDown", "sm")}</span>
          </summary>
          <div class="q-disclosure-body">
            <div class="m-row-between" style="margin-bottom:10px">
              <div>
                <h3>Peso usado nos cálculos</h3>
                <div class="m-xs">${w.records_count || 0} pesagens na balança${w.morning_evening_spread_kg != null ? ` · Manhã vs noite: ${fmt.signed(w.morning_evening_spread_kg, 2, " kg")}` : ""}${w.fallback_used ? " · Usando valor manual" : ""}</div>
              </div>
              <button type="button" class="small ghost" onclick="MaestriBiometrics.load()">Atualizar</button>
            </div>
            <div class="m-source-grid" style="margin-bottom:18px">
              ${sourcesMeta.map((s) => {
                const val = cands[s.key];
                const isActive = w.selected_source === s.key;
                return `
                  <button type="button" class="m-source-card ${isActive ? "active" : ""}" onclick="MaestriBiometrics.selectWeightSource('${s.key}')">
                    <div class="m-row-between" style="width:100%">
                      <span class="src-name">${esc(s.label)}</span>
                      ${isActive ? `<span class="m-badge info">Ativo</span>` : ""}
                    </div>
                    <div class="src-val">${val !== null && val !== undefined ? `${fmt.num(val, 2)} kg` : "--"}</div>
                    <div class="src-desc">${esc(s.desc)}</div>
                  </button>
                `;
              }).join("")}
            </div>

            <div class="q-divider"></div>

            <form id="maestriBioForm" onsubmit="MaestriBiometrics.saveProfile(event)">
              <div class="form-grid" style="grid-template-columns:repeat(auto-fit,minmax(190px,1fr))">
                <div class="field">
                  <label>Perfil da balança</label>
                  <select id="bioProfileId">
                    <option value="">Automático</option>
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
                  <label>Sexo</label>
                  <select id="bioSex">
                    <option value="M" ${p.sex === "M" ? "selected" : ""}>Masculino</option>
                    <option value="F" ${p.sex === "F" ? "selected" : ""}>Feminino</option>
                  </select>
                </div>
                <div class="field">
                  <label>Nível de atividade</label>
                  <select id="bioActivity">
                    ${Object.entries(activityFactors).map(([k, v]) =>
                      `<option value="${esc(k)}" ${p.activity_level === k ? "selected" : ""}>${esc(v.label)} (${v.factor}x)</option>`
                    ).join("")}
                  </select>
                </div>
                <div class="field">
                  <label>Fator personalizado (opcional)</label>
                  <input type="number" step="0.01" id="bioCustomAf" value="${p.custom_activity_factor ?? ""}" placeholder="Ex.: 1.55" />
                </div>
                <div class="field">
                  <label>Gordura corporal % (opcional)</label>
                  <input type="number" step="0.1" id="bioBf" value="${p.body_fat_pct ?? ""}" placeholder="Ex.: 15.5" />
                </div>
                <div class="field">
                  <label>Peso manual (kg)</label>
                  <input type="number" step="0.05" id="bioManualW" value="${p.manual_weight_kg ?? 77.75}" />
                </div>
                <div class="field">
                  <label>Peso inicial (kg)</label>
                  <input type="number" step="0.05" id="bioRefW" value="${p.reference_weight_kg ?? 77.75}" />
                </div>
                <div class="field">
                  <label>Data inicial</label>
                  <input type="text" id="bioRefDate" value="${esc(p.reference_date || "2026-12-11")}" placeholder="YYYY-MM-DD" />
                </div>
                <div class="field">
                  <label>Peso meta (kg)</label>
                  <input type="number" step="0.05" id="bioTargetW" value="${p.target_weight_kg ?? 73.0}" />
                </div>
                <div class="field">
                  <label>Prazo da meta</label>
                  <input type="text" id="bioDeadline" value="${esc(p.goal_deadline || "2027-02-09")}" placeholder="YYYY-MM-DD" />
                </div>
                <div class="field" style="grid-column:span 2">
                  <label>Nome do objetivo</label>
                  <input type="text" id="bioGoalTitle" value="${esc(p.goal_title || "")}" />
                </div>
                <div class="field">
                  <label>Água por quilo (ml/kg)</label>
                  <input type="number" step="1" id="bioWaterKg" value="${p.water_ml_per_kg ?? 40}" />
                </div>
                <div class="field">
                  <label>Água extra treino/calor (ml)</label>
                  <input type="number" step="50" id="bioWaterBonus" value="${p.water_bonus_ml ?? 500}" />
                </div>
              </div>
              <div class="m-row-between" style="margin-top:16px">
                <span class="m-xs">Altura, sexo e meta sincronizam com o perfil da balança.</span>
                <button type="submit" class="primary">Salvar alterações</button>
              </div>
            </form>
          </div>
        </details>

        <!-- Divulgação progressiva: Backup, Exportação & Importação -->
        <details class="q-disclosure">
          <summary>
            <span>Exportar e importar dados</span>
            <span class="m-xs">JSON, Excel e planilhas CSV ${icon("chevronDown", "sm")}</span>
          </summary>
          <div class="q-disclosure-body">
            <div class="m-row" style="gap:8px">
              <a class="btn primary small" href="/api/maestri/export/json" download="quiron_backup.json">Baixar backup (JSON)</a>
              <a class="btn small" href="/api/maestri/export/xlsx" download="quiron_dados.xlsx">Baixar Excel (.xlsx)</a>
              <select id="bioCsvSelect" class="inline-select">
                <option value="foods">CSV: Alimentos</option>
                <option value="shopping">CSV: Compras (7 dias)</option>
                <option value="workouts">CSV: Treinos</option>
                <option value="tea_jars">CSV: Estoque de chás</option>
                <option value="chadex">CSV: CháDex</option>
              </select>
              <button type="button" class="small" onclick="MaestriBiometrics.downloadCsv()">Baixar CSV</button>
              <label class="btn small" style="cursor:pointer;margin:0">
                Importar backup JSON
                <input type="file" accept=".json,application/json" style="display:none" onchange="MaestriBiometrics.importJson(event)" />
              </label>
            </div>
          </div>
        </details>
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
      <div class="m-card-tight">
        <div class="m-row-between" style="margin-bottom:8px">
          <div class="m-row">
            <span class="m-badge info">${esc(d.status_badge || "Resumo")}</span>
            <strong>${esc(d.headline || "Análise da tendência")}</strong>
          </div>
          <span class="m-xs">${res.offline ? "Resumo local" : "Quíron"}</span>
        </div>
        <div class="m-grid-2" style="gap:8px;margin-bottom:8px">
          <div class="m-xs"><strong>Tendência:</strong> ${esc(d.trend_diagnosis || "")}</div>
          <div class="m-xs"><strong>Gasto diário:</strong> ${esc(d.tdee_assessment || "")}</div>
          <div class="m-xs"><strong>Prazo:</strong> ${esc(d.goal_feasibility || "")}</div>
          <div class="m-xs"><strong>Água:</strong> ${esc(d.hydration_note || "")}</div>
        </div>
        ${(d.practical_recommendations || []).length ? `
          <ul class="m-xs" style="margin:0 0 10px 18px;color:var(--text)">
            ${d.practical_recommendations.map((r) => `<li>${esc(r)}</li>`).join("")}
          </ul>
        ` : ""}
        ${actions.length ? `
          <div class="m-row">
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
      <div class="m-card-tight">
        <div class="m-row-between" style="margin-bottom:8px">
          <strong>${esc(d.strategy_name || "Plano simulado")}</strong>
          <div class="m-row">
            <span class="m-badge info">${fmt.signed(d.required_weekly_kg, 2, " kg/sem")}</span>
            <button type="button" class="small primary" onclick="MaestriBiometrics.applySimulatedStrategy()">Aplicar plano</button>
          </div>
        </div>
        <div class="m-xs" style="margin-bottom:10px">${esc(d.verdict || "")}</div>
        <div class="m-grid-2" style="gap:8px;margin-bottom:6px">
          ${phases.map((ph) => `
            <div style="padding:8px 10px;border-radius:var(--radius-sm);background:var(--surface)">
              <div class="m-row-between m-xs">
                <strong>${esc(ph.phase_name)}</strong>
                <span class="m-badge">${ph.duration_weeks} sem</span>
              </div>
              <div class="m-xs" style="margin-top:4px">${esc(ph.focus)}</div>
            </div>
          `).join("")}
        </div>
        ${(d.risk_warnings || []).length ? `<div class="m-xs" style="color:var(--warning)">Atenção: ${d.risk_warnings.map((w) => esc(w)).join(" · ")}</div>` : ""}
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
    const c = MaestriAPI.chartTheme();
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
        label: "Pesagens (kg)",
        data: rawVals,
        borderColor: c.muted,
        backgroundColor: "transparent",
        pointRadius: 3,
        borderWidth: 1.4,
        tension: 0.25,
      },
      {
        label: "Tendência",
        data: emaVals,
        borderColor: c.accent,
        backgroundColor: c.accentSoft,
        pointRadius: 2,
        borderWidth: 2.4,
        tension: 0.35,
        fill: true,
      },
    ];
    if (targetW > 20) {
      datasets.push({
        label: `Meta (${targetW} kg)`,
        data: tail.map(() => targetW),
        borderColor: c.warning,
        borderDash: [6, 5],
        pointRadius: 0,
        borderWidth: 1.5,
      });
    }
    _bioChart = new Chart(canvas.getContext("2d"), {
      type: "line",
      data: { labels, datasets },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { labels: { color: c.muted, boxWidth: 12, font: { size: 11 } } },
        },
        scales: {
          x: { ticks: { color: c.muted, font: { size: 10 } }, grid: { color: c.grid } },
          y: { ticks: { color: c.muted, font: { size: 10 } }, grid: { color: c.grid } },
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
            <h2>Resumo dos últimos 7 dias</h2>
          </div>
          <div class="m-muted">Registre treinos e refeições para ver o resumo semanal.</div>
        </div>
      `;
    }
    const byMod = _weekly.workouts_by_modality || {};
    const progs = _weekly.real_progressions || [];
    const alerts = _weekly.technical_alerts || [];

    return `
      <div class="m-card">
        <div class="m-card-head">
          <h2>Resumo dos últimos 7 dias</h2>
          <div class="m-row">
            <span class="m-badge ok">Sequência: ${_weekly.streak_weeks ?? 0} sem</span>
            ${_weekly.rain_rescheduled_count ? `<span class="m-badge">${_weekly.rain_rescheduled_count} reagendado(s) por chuva</span>` : ""}
          </div>
        </div>
        <div class="m-grid-4">
          <button type="button" class="m-card-tight m-clickable-row" style="text-align:left;cursor:pointer" onclick="MaestriAPI.switchTab('workouts')">
            <div class="q-metric-label">Treinos</div>
            <div class="q-metric-val" style="margin-top:4px">${_weekly.workouts_7d ?? 0} sessões</div>
            <div class="m-xs" style="margin-top:2px">Casa ${byMod.calistenia || 0} · Corrida ${byMod.corrida || 0} · Fut ${byMod.futebol || 0}</div>
          </button>
          <button type="button" class="m-card-tight m-clickable-row" style="text-align:left;cursor:pointer" onclick="MaestriAPI.switchTab('nutrition')">
            <div class="q-metric-label">Plano alimentar</div>
            <div class="q-metric-val" style="margin-top:4px;color:${(_weekly.diet_adherence_7d_pct || 0) >= 80 ? "var(--green)" : "var(--warning)"}">${fmt.pct(_weekly.diet_adherence_7d_pct, 0)}</div>
            <div class="m-progress slim" style="margin-top:6px">
              <div class="m-progress-bar ${(_weekly.diet_adherence_7d_pct || 0) >= 80 ? "ok" : "warn"}" style="width:${Math.min(100, _weekly.diet_adherence_7d_pct || 0)}%"></div>
            </div>
          </button>
          <button type="button" class="m-card-tight m-clickable-row" style="text-align:left;cursor:pointer" onclick="MaestriAPI.switchTab('scale')">
            <div class="q-metric-label">Média de peso</div>
            <div class="q-metric-val" style="margin-top:4px">${fmt.num(_weekly.weight_7d_kg, 2)} kg</div>
            <div class="m-xs" style="margin-top:2px">Variação: ${fmt.signed(_weekly.weight_delta_7d, 2, " kg")}</div>
          </button>
          <button type="button" class="m-card-tight m-clickable-row" style="text-align:left;cursor:pointer" onclick="MaestriAPI.switchTab('workouts')">
            <div class="q-metric-label">Qualidade técnica</div>
            <div class="q-metric-val" style="margin-top:4px">${progs.length} evoluções</div>
            <div class="m-xs" style="margin-top:2px">${alerts.length ? `${alerts.length} ponto(s) de atenção` : "Execução consistente"}</div>
          </button>
        </div>
        ${alerts.length ? `
          <div class="m-alert m-alert-danger" style="margin-top:12px">
            <div><strong>Pontos de atenção nos treinos:</strong> ${alerts.slice(0, 3).map((a) => esc(typeof a === "string" ? a : (a.message || a.exercise_name || JSON.stringify(a)))).join(" · ")}</div>
          </div>
        ` : ""}
      </div>
    `;
  }

  async function runAiTrendAnalysis() {
    _busyAi = "trend";
    render();
    try {
      _aiTrendResult = await MaestriAPI.fetchJson("/api/maestri/ai/biometrics/analyze", { method: "POST" });
      MaestriAPI.showToast("Análise concluída.", "ok");
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    } finally {
      _busyAi = "";
      render();
    }
  }

  async function applyAiTrendAction(idx) {
    const act = (_aiTrendResult?.data?.recommended_actions || [])[idx];
    if (!act) return;
    if (!confirm(`Aplicar alteração sugerida?\n\n${act.label}`)) return;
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

  function openGoalStrategyModal() {
    const { esc } = MaestriAPI;
    const p = _bio?.profile || {};
    MaestriAPI.openModal({
      title: "Simular meta",
      size: "sm",
      html: `
        <form id="bioStrategyForm">
          <div class="form-grid">
            <div class="field">
              <label>Peso meta (kg)</label>
              <input type="number" step="0.1" id="stTargetW" required value="${p.target_weight_kg ?? 73.0}" />
            </div>
            <div class="field">
              <label>Prazo</label>
              <input type="date" id="stDeadline" required value="${esc(p.goal_deadline || "2027-02-09")}" />
            </div>
            <div class="field full">
              <label>Prioridade</label>
              <select id="stPriority">
                <option value="definicao_preservando_forca">Definição mantendo força e massa magra</option>
                <option value="perda_rapida_controlada">Secar mais rápido dentro de um ritmo seguro</option>
                <option value="recomposicao_corporal">Recomposição (perder gordura ganhando força)</option>
                <option value="ganho_limpo_massa">Ganho limpo de massa magra</option>
              </select>
            </div>
          </div>
          <div class="m-row" style="justify-content:flex-end;margin-top:16px">
            <button type="button" onclick="MaestriAPI.closeModal()">Cancelar</button>
            <button type="submit" class="primary">Simular plano</button>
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
            MaestriAPI.showToast("Simulação pronta.", "ok");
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
    if (!confirm(`Aplicar "${d.strategy_name || "Plano simulado"}" nas metas e na alimentação?`)) return;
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
      MaestriAPI.showToast("Plano aplicado.", "ok");
      await load();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  function openQuironBioChat() {
    const m = _bio?.metrics || {};
    const prompt = `Analise meus números atuais: peso ${m.active_weight_kg} kg, gasto diário ${Math.round(m.get_kcal || 0)} kcal, plano ${m.active_diet_mode?.name || "atual"} (${Math.round(m.target_kcal || 0)} kcal) e me diga se devo ajustar algo para chegar na meta.`;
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
      MaestriAPI.showToast("Peso de referência atualizado.", "ok");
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
      MaestriAPI.showToast(`Água hoje: ${(res.water_ml / 1000).toFixed(2)} L`, "ok");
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
      MaestriAPI.showToast("Dados salvos.", "ok");
      render();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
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
    if (!confirm(`Importar backup "${file.name}"? Os dados correspondentes serão atualizados.`)) return;
    try {
      const text = await file.text();
      const parsed = JSON.parse(text);
      await MaestriAPI.fetchJson("/api/maestri/import/json", {
        method: "POST",
        body: parsed,
      });
      MaestriAPI.markAllStale();
      MaestriAPI.showToast("Backup importado.", "ok");
      await load();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  window.addEventListener("maestri:ai-status", () => {
    if (MaestriAPI.state.activeTab === "biometrics" && _bio) render();
  });

  window.addEventListener("quiron:theme-change", () => {
    if (MaestriAPI.state.activeTab === "biometrics" && _bio) {
      drawBioWeightChart();
    }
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
