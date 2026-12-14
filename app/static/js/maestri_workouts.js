/* ==========================================================================
   Módulo 3: Treinos & Maestria de Execução (P / E), Cronômetros,
   Ghost Previous Session, Chart.js de Evolução e CRUD Exercícios/Templates
   ========================================================================== */
(function () {
  "use strict";

  const st = {
    subtab: "log",
    modality: "calistenia",
    exercises: [],
    templates: [],
    sessions: [],
    historyFilterModality: "",
    selectedExId: "",
    selectedExHistory: null,
    exChart: null,

    // Active calisthenics logger state
    sessionDate: null,
    selectedTemplateId: "",
    sessionTitle: "",
    sessionNotes: "",
    blocks: [], // [{ exercise_id, exercise_name, ghost: [], sets: [{ reps, load_kg, rpe_p, exec_e }] }]
    ghostCache: {},

    // Running / Football form values
    runDist: 5.0,
    runDur: 30,
    runP: 7,
    runRain: false,
    runRainNote: "",
    runNotes: "",
    futDur: 60,
    futP: 8,
    futNotes: "",

    // Timers
    sessionElapsedSec: 0,
    sessionTimerRunning: false,
    sessionTimerId: null,
    restRemainingSec: 0,
    restTimerId: null,

    // AI outputs
    lastSavedSessionId: null,
    aiCoachResult: null,
    aiRainResult: null,
  };

  function container() {
    return document.getElementById("view-workouts");
  }

  async function load() {
    if (!st.sessionDate) st.sessionDate = MaestriAPI.fmt.todayIso();
    const el = container();
    if (!el) return;
    if (!st.exercises.length) {
      el.innerHTML = `<div class="m-card m-loading">Carregando módulo de treinos e maestria P/E...</div>`;
    }
    try {
      const [exs, tpls, sess] = await Promise.all([
        MaestriAPI.fetchJson("/api/maestri/workouts/exercises"),
        MaestriAPI.fetchJson("/api/maestri/workouts/templates"),
        MaestriAPI.fetchJson("/api/maestri/workouts/sessions?limit=50"),
      ]);
      st.exercises = Array.isArray(exs) ? exs : [];
      st.templates = Array.isArray(tpls) ? tpls : [];
      st.sessions = Array.isArray(sess) ? sess : [];

      if (!st.selectedExId && st.exercises.length) {
        st.selectedExId = st.exercises[0].id;
      }
      if (!st.blocks.length && st.templates.length) {
        await applyTemplate(st.templates[0].id, false);
      }
      if (st.subtab === "history" && st.selectedExId) {
        await fetchExerciseHistory(st.selectedExId);
      }
      render();
    } catch (err) {
      el.innerHTML = `<div class="m-card"><div class="m-alert m-alert-danger">Erro ao carregar Treinos: ${MaestriAPI.esc(err.message)}</div></div>`;
    }
  }

  async function fetchGhost(exId) {
    if (st.ghostCache[exId]) return st.ghostCache[exId];
    try {
      const hist = await MaestriAPI.fetchJson(`/api/maestri/workouts/exercise/${encodeURIComponent(exId)}/history`);
      st.ghostCache[exId] = hist;
      return hist;
    } catch (_) {
      return null;
    }
  }

  async function fetchExerciseHistory(exId) {
    if (!exId) return;
    try {
      const hist = await MaestriAPI.fetchJson(`/api/maestri/workouts/exercise/${encodeURIComponent(exId)}/history`);
      st.selectedExHistory = hist;
      st.ghostCache[exId] = hist;
    } catch (err) {
      MaestriAPI.showToast(`Histórico: ${err.message}`, "err");
    }
  }

  async function applyTemplate(tplId, shouldRender = true) {
    st.selectedTemplateId = tplId;
    const tpl = st.templates.find((t) => t.id === tplId);
    if (!tpl) {
      st.blocks = [];
      if (shouldRender) render();
      return;
    }
    st.sessionTitle = tpl.name;
    const ids = Array.isArray(tpl.exercise_ids) ? tpl.exercise_ids : [];
    const ghosts = await Promise.all(ids.map((id) => fetchGhost(id)));

    st.blocks = ids.map((id, i) => {
      const ex = st.exercises.find((e) => e.id === id) || { id, name: id, default_sets: 3, default_reps: 10 };
      const gSets = (ghosts[i] && ghosts[i].ghost_last_session) || [];
      const count = gSets.length || ex.default_sets || 3;
      const sets = [];
      for (let s = 0; s < count; s++) {
        const g = gSets[s];
        sets.push({
          reps: g ? Number(g.reps) : Number(ex.default_reps || 10),
          load_kg: g ? Number(g.load_kg || 0) : 0,
          rpe_p: g ? Number(g.rpe_p || 7) : 7,
          exec_e: g ? Number(g.exec_e || 8) : 8,
        });
      }
      return {
        exercise_id: ex.id,
        exercise_name: ex.name,
        rest_sec: ex.default_rest_sec || 90,
        ghost: gSets,
        sets,
      };
    });
    if (shouldRender) render();
  }

  async function switchSubtab(tab) {
    st.subtab = tab;
    if (tab === "history" && st.selectedExId) {
      await fetchExerciseHistory(st.selectedExId);
    }
    render();
  }

  function render() {
    const el = container();
    if (!el) return;
    const { esc } = MaestriAPI;

    const tabs = [
      { id: "log", label: "🏋️ Registrar Sessão" },
      { id: "history", label: "📈 Histórico & Maestria" },
      { id: "crud", label: "🧩 Exercícios & Templates" },
    ];

    let body = "";
    if (st.subtab === "log") body = renderLogTab();
    else if (st.subtab === "history") body = renderHistoryTab();
    else body = renderCrudTab();

    el.innerHTML = `
      <div class="m-coach-banner" style="margin-bottom:14px">
        <div>
          <strong style="font-size:0.92rem">🏹 Quíron • Coach de Treino (Autônomo)</strong>
          <div class="m-xs">Acompanha sua maestria P/E, cria novos exercícios, altera templates e renomeia sessões direto pelo chat.</div>
        </div>
        <div class="m-row" style="gap:6px">
          <button type="button" class="small btn-ai" onclick="MaestriWorkouts.openCoachChat('Analise minhas últimas sessões (P e E) e monte o plano exato de repetições e foco técnico para o meu treino de hoje.', true)">✨ Planejar Treino Hoje</button>
          <button type="button" class="small" onclick="MaestriWorkouts.openCoachChat('Quero criar um novo exercício ou alterar um template de treino. Me pergunte qual foco quero trabalhar!', false)">➕ Mudar Treino / Exercício</button>
          <button type="button" class="small" onclick="MaestriWorkouts.openCoachChat('Faça uma análise completa da minha evolução recente em P e E e aponte onde devo consolidar técnica vs subir reps.', true)">📈 Evolução P/E</button>
        </div>
      </div>

      <div class="m-subtabs">
        ${tabs.map((t) => `
          <button type="button" class="m-subtab-btn ${st.subtab === t.id ? "active" : ""}" onclick="MaestriWorkouts.switchSubtab('${t.id}')">
            ${esc(t.label)}
          </button>
        `).join("")}
      </div>
      <div class="m-stack">${body}</div>
    `;

    if (st.subtab === "history") {
      renderExerciseChart();
    }
  }

  /* ---------- SUB-ABA 1: REGISTRAR SESSÃO ---------- */

  function analyzeBlockRealtime(block) {
    const sets = block.sets || [];
    const ghost = block.ghost || [];
    let techAlert = false;
    let totalReps = 0;
    let maxReps = 0;
    let sumE = 0;
    let vol = 0;

    sets.forEach((s) => {
      const r = Number(s.reps) || 0;
      const l = Number(s.load_kg) || 0;
      const p = Number(s.rpe_p) || 0;
      const e = Number(s.exec_e) || 0;
      if (p >= 9 && e <= 6) techAlert = true;
      totalReps += r;
      if (r > maxReps) maxReps = r;
      sumE += e;
      vol += r * (1 + l);
    });
    const avgE = sets.length ? sumE / sets.length : 0;

    let realProg = false;
    if (ghost.length && !techAlert && avgE >= 8) {
      const gTotal = ghost.reduce((acc, g) => acc + (Number(g.reps) || 0), 0);
      const gMax = ghost.reduce((acc, g) => Math.max(acc, Number(g.reps) || 0), 0);
      const gVol = ghost.reduce((acc, g) => acc + (Number(g.reps) || 0) * (1 + (Number(g.load_kg) || 0)), 0);
      if (maxReps > gMax || totalReps > gTotal || vol > gVol) {
        realProg = true;
      }
    }
    return { techAlert, realProg, avgE, totalReps };
  }

  function renderLogTab() {
    const { esc, fmt, aiBtnAttrs, renderAiResultHtml } = MaestriAPI;

    const modalityChips = [
      { id: "calistenia", label: "💪 Calistenia (P/E)" },
      { id: "corrida", label: "🏃 Corrida (5 km)" },
      { id: "futebol", label: "⚽ Futebol" },
    ];

    return `
      <!-- Seletor de Modalidade & Data -->
      <div class="m-card">
        <div class="m-row-between">
          <div class="chip-group">
            ${modalityChips.map((m) => `
              <button type="button" class="chip ${st.modality === m.id ? "active" : ""}" onclick="MaestriWorkouts.setModality('${m.id}')">
                ${m.label}
              </button>
            `).join("")}
          </div>
          <div class="m-row">
            <label class="m-xs" for="wkSessionDate">Data:</label>
            <input type="date" id="wkSessionDate" value="${esc(st.sessionDate)}" style="width:auto;padding:5px 9px"
              onchange="MaestriWorkouts.setSessionDate(this.value)" />
          </div>
        </div>
      </div>

      ${st.lastSavedSessionId ? `
        <div class="m-alert m-alert-ok">
          <div>
            <strong>✓ Sessão #${st.lastSavedSessionId} registrada!</strong> Deseja análise técnica de maestria P/E?
          </div>
          <button type="button" class="small btn-ai" ${aiBtnAttrs("Analisar Sessão IA")} onclick="MaestriWorkouts.runAiCoach(${st.lastSavedSessionId})">
            ✨ IA Analisar Sessão
          </button>
        </div>
      ` : ""}

      ${st.aiCoachResult ? renderAiResultHtml("Coach Técnico P/E (Gemini)", st.aiCoachResult) : ""}

      ${st.modality === "calistenia" ? renderCalisthenicsForm() : ""}
      ${st.modality === "corrida" ? renderRunningForm() : ""}
      ${st.modality === "futebol" ? renderFootballForm() : ""}
    `;
  }

  function renderCalisthenicsForm() {
    const { esc, fmt } = MaestriAPI;
    const anyAlert = st.blocks.some((b) => analyzeBlockRealtime(b).techAlert);

    return `
      <!-- Cronômetro de Sessão + Timer de Descanso -->
      <div class="m-timer-bar">
        <div>
          <div class="m-xs" style="text-transform:uppercase">Cronômetro da Sessão</div>
          <div class="m-row" style="margin-top:3px">
            <span class="m-timer-display" id="wkSessionTimer">${fmt.duration(st.sessionElapsedSec)}</span>
            <button type="button" class="small ${st.sessionTimerRunning ? "btn-warn" : "primary"}" onclick="MaestriWorkouts.toggleSessionTimer()">
              ${st.sessionTimerRunning ? "⏸ Pausar" : "▶ Iniciar"}
            </button>
            <button type="button" class="small" onclick="MaestriWorkouts.resetSessionTimer()">↺ Zerar</button>
          </div>
        </div>
        <div>
          <div class="m-xs" style="text-transform:uppercase">Descanso Regressivo</div>
          <div class="m-row" style="margin-top:3px">
            <span class="m-rest-display ${st.restRemainingSec === 0 ? "done" : ""}" id="wkRestTimer">
              ${st.restRemainingSec > 0 ? fmt.duration(st.restRemainingSec) : "Pronto"}
            </span>
            <button type="button" class="small" onclick="MaestriWorkouts.startRestTimer(60)">60s</button>
            <button type="button" class="small" onclick="MaestriWorkouts.startRestTimer(90)">90s</button>
            <button type="button" class="small" onclick="MaestriWorkouts.startRestTimer(120)">120s</button>
            ${st.restRemainingSec > 0 ? `<button type="button" class="small danger" onclick="MaestriWorkouts.stopRestTimer()">✕</button>` : ""}
          </div>
        </div>
      </div>

      <!-- Template & Adicionar Exercício -->
      <div class="m-card">
        <div class="form-grid" style="grid-template-columns:repeat(auto-fit,minmax(200px,1fr))">
          <div class="field">
            <label>Template de Calistenia</label>
            <select onchange="MaestriWorkouts.applyTemplate(this.value)">
              <option value="">Personalizado (vazio)</option>
              ${st.templates.map((t) => `<option value="${esc(t.id)}" ${st.selectedTemplateId === t.id ? "selected" : ""}>${esc(t.name)}</option>`).join("")}
            </select>
          </div>
          <div class="field">
            <label>Título da Sessão</label>
            <input type="text" id="wkCalTitle" value="${esc(st.sessionTitle)}" placeholder="Ex.: Superiores Completo + Core"
              oninput="MaestriWorkouts.setSessionField('sessionTitle', this.value)" />
          </div>
          <div class="field">
            <label>Adicionar Exercício</label>
            <div class="m-row" style="flex-wrap:nowrap">
              <select id="wkAddExSelect" style="flex:1">
                ${st.exercises.map((e) => `<option value="${esc(e.id)}">${esc(e.name)}</option>`).join("")}
              </select>
              <button type="button" class="small primary" onclick="MaestriWorkouts.addExerciseBlock()">+ Add</button>
            </div>
          </div>
        </div>

        ${anyAlert ? `
          <div class="m-alert m-alert-danger" style="margin-top:12px">
            <div><strong>⚠️ Alerta Técnico (P ≥ 9 e E ≤ 6):</strong> Sobrecarga com perda técnica detectada. Consolide execução limpa (E ≥ 8) antes de subir reps ou carga.</div>
          </div>
        ` : ""}
      </div>

      <!-- Blocos de Exercícios com Ghost Previous Session -->
      <div class="m-stack">
        ${st.blocks.length ? st.blocks.map((blk, bIdx) => {
          const ev = analyzeBlockRealtime(blk);
          const ghostText = blk.ghost.length
            ? blk.ghost.map((g, idx) => `S${idx + 1}: ${g.reps}r${g.load_kg > 0 ? `+${g.load_kg}kg` : ""} (P${g.rpe_p}/E${g.exec_e})`).join("  •  ")
            : "Sem sessão anterior registrada (1ª referência)";

          return `
            <div class="m-exercise-block">
              <div class="m-row-between">
                <div class="m-row">
                  <strong>${esc(blk.exercise_name)}</strong>
                  ${ev.techAlert ? `<span class="m-badge err">⚠️ Perda Técnica (P≥9, E≤6)</span>` : ""}
                  ${ev.realProg ? `<span class="m-badge ok">★ Progressão Real (E=${fmt.num(ev.avgE, 1)})</span>` : ""}
                </div>
                <div class="m-row" style="gap:5px">
                  <button type="button" class="small" onclick="MaestriWorkouts.startRestTimer(${blk.rest_sec || 90})">⏱ ${blk.rest_sec || 90}s</button>
                  <button type="button" class="small" onclick="MaestriWorkouts.addSet(${bIdx})">+ Série</button>
                  <button type="button" class="small danger" onclick="MaestriWorkouts.removeBlock(${bIdx})">✕</button>
                </div>
              </div>

              <div class="m-ghost-box">👻 <strong>Última sessão (Ghost):</strong> ${esc(ghostText)}</div>

              <div class="m-set-row" style="border-bottom:1px solid var(--border);padding-bottom:4px;font-size:0.71rem;color:var(--muted);text-transform:uppercase;font-weight:700">
                <span>Série</span><span>Reps</span><span>Carga (kg)</span><span>P (RPE 1–10)</span><span>E (Exec 1–10)</span><span></span>
              </div>

              ${blk.sets.map((s, sIdx) => {
                const isTechAlert = Number(s.rpe_p) >= 9 && Number(s.exec_e) <= 6;
                const gSet = blk.ghost[sIdx];
                const isRealProgSet = !isTechAlert && Number(s.exec_e) >= 8 && gSet && (Number(s.reps) > Number(gSet.reps) || Number(s.load_kg) > Number(gSet.load_kg));
                const rowCls = isTechAlert ? "alert-tech" : isRealProgSet ? "real-prog" : "";
                return `
                  <div class="m-set-row ${rowCls}">
                    <span class="m-xs mono">#${sIdx + 1}</span>
                    <input type="number" min="0" max="500" value="${s.reps}" onchange="MaestriWorkouts.updateSet(${bIdx},${sIdx},'reps',this.value)" />
                    <input type="number" step="0.5" min="0" max="200" value="${s.load_kg}" onchange="MaestriWorkouts.updateSet(${bIdx},${sIdx},'load_kg',this.value)" />
                    <input type="number" step="0.5" min="1" max="10" value="${s.rpe_p}" onchange="MaestriWorkouts.updateSet(${bIdx},${sIdx},'rpe_p',this.value)" />
                    <input type="number" step="0.5" min="1" max="10" value="${s.exec_e}" onchange="MaestriWorkouts.updateSet(${bIdx},${sIdx},'exec_e',this.value)" />
                    <button type="button" class="small danger" title="Remover série" onclick="MaestriWorkouts.removeSet(${bIdx},${sIdx})">✕</button>
                  </div>
                `;
              }).join("")}
            </div>
          `;
        }).join("") : `<div class="m-card m-muted">Selecione um template ou adicione exercícios acima para iniciar a sessão.</div>`}
      </div>

      <div class="m-card">
        <div class="field">
          <label>Notas da Sessão (opcional)</label>
          <textarea class="m-textarea" placeholder="Sensação articular, cadência, ajustes..." oninput="MaestriWorkouts.setSessionField('sessionNotes', this.value)">${esc(st.sessionNotes)}</textarea>
        </div>
        <div class="m-row-between" style="margin-top:12px">
          <span class="m-xs">P = Esforço/RPE (1–10) • E = Execução Técnica (1–10) • Progressão Real exige E ≥ 8</span>
          <button type="button" class="primary" onclick="MaestriWorkouts.saveCalisthenicsSession()">💾 Salvar Sessão de Calistenia</button>
        </div>
      </div>
    `;
  }

  function renderRunningForm() {
    const { esc, fmt, aiBtnAttrs, renderAiResultHtml } = MaestriAPI;
    const paceDec = st.runDist > 0 && st.runDur > 0 ? st.runDur / st.runDist : null;
    const paceStr = paceDec ? `${Math.floor(paceDec)}:${String(Math.round((paceDec % 1) * 60)).padStart(2, "0")} /km` : "--";

    return `
      <div class="m-card">
        <div class="m-card-head">
          <h2>🏃 Registrar Corrida (Meta 5 km)</h2>
          <span class="m-badge info" id="wkPacePreview">Pace automático: ${paceStr}</span>
        </div>

        <div class="form-grid" style="grid-template-columns:repeat(auto-fit,minmax(180px,1fr))">
          <div class="field">
            <label>Distância (km)</label>
            <input type="number" step="0.1" min="0" value="${st.runDist}" oninput="MaestriWorkouts.updateRunField('runDist', this.value)" />
          </div>
          <div class="field">
            <label>Tempo Total (minutos)</label>
            <input type="number" step="0.5" min="0" value="${st.runDur}" oninput="MaestriWorkouts.updateRunField('runDur', this.value)" />
          </div>
          <div class="field">
            <label>Intensidade P (RPE 1–10)</label>
            <input type="number" step="0.5" min="1" max="10" value="${st.runP}" oninput="MaestriWorkouts.updateRunField('runP', this.value)" />
          </div>
        </div>

        <div style="margin-top:12px;padding:11px 13px;border-radius:10px;background:rgba(56,189,248,0.08);border:1px solid rgba(56,189,248,0.28)">
          <div class="m-row-between">
            <label class="m-row" style="cursor:pointer">
              <input type="checkbox" ${st.runRain ? "checked" : ""} style="width:17px;height:17px;accent-color:var(--accent)"
                onchange="MaestriWorkouts.updateRunField('runRain', this.checked)" />
              <strong>🌧️ Chuva / Reagendamento (não pune o streak semanal)</strong>
            </label>
            <button type="button" class="small btn-ai" ${aiBtnAttrs("Reagendar 5km IA")} onclick="MaestriWorkouts.runAiRainReschedule()">
              ✨ IA Reagendar 5km
            </button>
          </div>
          ${st.runRain ? `
            <div class="field" style="margin-top:10px">
              <label>Nota do Reagendamento (ex.: movido para quinta 18h ou substituído por treino indoor)</label>
              <input type="text" value="${esc(st.runRainNote)}" oninput="MaestriWorkouts.updateRunField('runRainNote', this.value)" placeholder="Ex.: Chuva forte — reagendado para amanhã" />
            </div>
          ` : ""}
        </div>

        ${st.aiRainResult ? `<div style="margin-top:12px">${renderAiResultHtml("Reagendamento Inteligente 5km (Gemini)", st.aiRainResult)}</div>` : ""}

        <div class="field" style="margin-top:12px">
          <label>Notas da Corrida</label>
          <textarea class="m-textarea" oninput="MaestriWorkouts.updateRunField('runNotes', this.value)" placeholder="Percurso, respiração, terreno...">${esc(st.runNotes)}</textarea>
        </div>

        <div class="m-row" style="justify-content:flex-end;margin-top:12px">
          <button type="button" class="primary" onclick="MaestriWorkouts.saveRunningSession()">💾 Salvar Corrida</button>
        </div>
      </div>
    `;
  }

  function renderFootballForm() {
    const { esc } = MaestriAPI;
    return `
      <div class="m-card">
        <div class="m-card-head">
          <h2>⚽ Registrar Futebol</h2>
          <span class="m-xs">Conta na frequência semanal e cruzamento com dieta/peso</span>
        </div>
        <div class="form-grid">
          <div class="field">
            <label>Duração (minutos)</label>
            <input type="number" step="5" min="5" value="${st.futDur}" oninput="MaestriWorkouts.setSessionField('futDur', Number(this.value))" />
          </div>
          <div class="field">
            <label>Intensidade P (RPE 1–10)</label>
            <input type="number" step="0.5" min="1" max="10" value="${st.futP}" oninput="MaestriWorkouts.setSessionField('futP', Number(this.value))" />
          </div>
          <div class="field full">
            <label>Notas (society/campo, desgaste, hidratação)</label>
            <textarea class="m-textarea" oninput="MaestriWorkouts.setSessionField('futNotes', this.value)" placeholder="Ex.: Society 60min, ritmo forte...">${esc(st.futNotes)}</textarea>
          </div>
        </div>
        <div class="m-row" style="justify-content:flex-end;margin-top:12px">
          <button type="button" class="primary" onclick="MaestriWorkouts.saveFootballSession()">💾 Salvar Futebol</button>
        </div>
      </div>
    `;
  }

  /* ---------- SUB-ABA 2: HISTÓRICO & MAESTRIA ---------- */

  function renderHistoryTab() {
    const { esc, fmt, aiBtnAttrs, renderAiResultHtml } = MaestriAPI;
    const hist = st.selectedExHistory;
    const pr = (hist && hist.pr) || {};
    const ms = (hist && hist.mastery_summary) || {};
    const filteredSessions = st.sessions.filter((s) => !st.historyFilterModality || s.modality === st.historyFilterModality);

    return `
      <!-- Evolução por Exercício + Chart.js + PRs -->
      <div class="m-card">
        <div class="m-card-head">
          <h2>📈 Evolução &amp; Maestria por Exercício (Reps, Média E, Média P)</h2>
          <select class="inline-select" onchange="MaestriWorkouts.selectHistoryExercise(this.value)">
            ${st.exercises.map((e) => `<option value="${esc(e.id)}" ${st.selectedExId === e.id ? "selected" : ""}>${esc(e.name)}</option>`).join("")}
          </select>
        </div>

        <div class="m-grid-4" style="margin-bottom:12px">
          <div class="m-card-tight">
            <div class="m-xs" style="text-transform:uppercase">PR Reps (1 série)</div>
            <div class="m-num" style="font-size:1.3rem;font-weight:700;color:var(--accent)">${pr.max_reps ?? 0} reps</div>
          </div>
          <div class="m-card-tight">
            <div class="m-xs" style="text-transform:uppercase">PR Volume Sessão</div>
            <div class="m-num" style="font-size:1.3rem;font-weight:700">${fmt.num(pr.max_volume ?? 0, 1)}</div>
          </div>
          <div class="m-card-tight">
            <div class="m-xs" style="text-transform:uppercase">Melhor Execução (E)</div>
            <div class="m-num" style="font-size:1.3rem;font-weight:700;color:var(--green)">${pr.best_e ? fmt.num(pr.best_e, 1) : "--"} / 10</div>
          </div>
          <div class="m-card-tight">
            <div class="m-xs" style="text-transform:uppercase">Progressões / Alertas</div>
            <div class="m-num" style="font-size:1.3rem;font-weight:700">${ms.real_progressions_count ?? 0} ★ / ${ms.technical_alerts_count ?? 0} ⚠️</div>
          </div>
        </div>

        <div class="chart-wrap" style="height:260px">
          <canvas id="wkExerciseChart"></canvas>
        </div>
      </div>

      ${st.aiCoachResult ? renderAiResultHtml("Análise Pós-Treino (Gemini Coach)", st.aiCoachResult) : ""}

      <!-- Histórico de Sessões -->
      <div class="m-card">
        <div class="m-card-head">
          <h2>📋 Histórico de Sessões (${filteredSessions.length})</h2>
          <div class="chip-group">
            ${[["", "Todas"], ["calistenia", "Calistenia"], ["corrida", "Corrida"], ["futebol", "Futebol"]].map(([k, lbl]) => `
              <button type="button" class="chip ${st.historyFilterModality === k ? "active" : ""}" onclick="MaestriWorkouts.setHistoryFilter('${k}')">${lbl}</button>
            `).join("")}
          </div>
        </div>

        <div class="table-wrap">
          <table class="m-table-compact">
            <thead>
              <tr>
                <th>Data</th>
                <th>Modalidade</th>
                <th>Título / Detalhes</th>
                <th>Duração / Dist.</th>
                <th>P / E</th>
                <th>Status</th>
                <th>Ações</th>
              </tr>
            </thead>
            <tbody>
              ${filteredSessions.length ? filteredSessions.map((s) => {
                const detail = s.modality === "corrida"
                  ? `${s.distance_km ? `${fmt.num(s.distance_km, 2)} km` : "--"}${s.pace_label ? ` (${s.pace_label})` : ""}`
                  : `${fmt.num(s.duration_min, 0)} min${s.sets?.length ? ` • ${s.sets.length} séries` : ""}`;
                return `
                  <tr>
                    <td class="m-num">${fmt.date(s.session_date)}</td>
                    <td><span class="m-badge info">${esc(s.modality)}</span></td>
                    <td class="wrap">
                      <strong>${esc(s.title)}</strong>
                      ${s.notes ? `<div class="m-xs">${esc(s.notes)}</div>` : ""}
                    </td>
                    <td class="m-num">${esc(detail)}</td>
                    <td class="m-num">P ${s.avg_rpe_p !== null && s.avg_rpe_p !== undefined ? fmt.num(s.avg_rpe_p, 1) : "--"} / E ${s.avg_exec_e !== null && s.avg_exec_e !== undefined ? fmt.num(s.avg_exec_e, 1) : "--"}</td>
                    <td>
                      <div class="m-row" style="gap:4px">
                        ${s.weather_rescheduled ? `<span class="m-badge info">🌧️ Chuva</span>` : ""}
                        ${s.has_technical_alert ? `<span class="m-badge err">⚠️ Técnica</span>` : ""}
                        ${s.has_real_progression ? `<span class="m-badge ok">★ Prog. Real</span>` : ""}
                      </div>
                    </td>
                    <td>
                      <div class="m-row" style="gap:4px;flex-wrap:nowrap">
                        <button type="button" class="small" title="Editar título e notas" onclick="MaestriWorkouts.openEditSessionModal(${s.id})">✎</button>
                        <button type="button" class="small btn-ai" title="Análise técnica rápida" ${aiBtnAttrs("Analisar Sessão IA")} onclick="MaestriWorkouts.runAiCoach(${s.id})">✨ IA</button>
                        <button type="button" class="small" title="Abrir no chat do Coach IA" onclick="MaestriWorkouts.discussSessionWithAi(${s.id})">💬</button>
                        <button type="button" class="small danger" title="Excluir sessão" onclick="MaestriWorkouts.deleteSession(${s.id})">🗑️</button>
                      </div>
                    </td>
                  </tr>
                `;
              }).join("") : `<tr><td colspan="7" class="m-muted">Nenhuma sessão registrada ainda.</td></tr>`}
            </tbody>
          </table>
        </div>
      </div>
    `;
  }

  function renderExerciseChart() {
    const canvas = document.getElementById("wkExerciseChart");
    if (!canvas || typeof Chart === "undefined") return;
    if (st.exChart) { st.exChart.destroy(); st.exChart = null; }
    const rows = (st.selectedExHistory && st.selectedExHistory.history) || [];
    if (!rows.length) return;

    const labels = rows.map((r) => MaestriAPI.fmt.date(r.date));
    st.exChart = new Chart(canvas, {
      type: "line",
      data: {
        labels,
        datasets: [
          {
            label: "Reps Totais",
            data: rows.map((r) => r.total_reps),
            borderColor: "#38bdf8",
            backgroundColor: "rgba(56, 189, 248, 0.16)",
            fill: true,
            tension: 0.25,
            yAxisID: "y",
          },
          {
            label: "Média E (Execução)",
            data: rows.map((r) => r.avg_e),
            borderColor: "#22c55e",
            backgroundColor: "#22c55e",
            tension: 0.2,
            yAxisID: "y1",
          },
          {
            label: "Média P (RPE)",
            data: rows.map((r) => r.avg_p),
            borderColor: "#f59e0b",
            backgroundColor: "#f59e0b",
            borderDash: [5, 4],
            tension: 0.2,
            yAxisID: "y1",
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: "index", intersect: false },
        plugins: { legend: { labels: { color: "#cbd5e1", font: { size: 11 } } } },
        scales: {
          x: { ticks: { color: "#94a3b8" }, grid: { color: "rgba(148,163,184,0.1)" } },
          y: {
            position: "left",
            title: { display: true, text: "Reps", color: "#38bdf8" },
            ticks: { color: "#94a3b8" },
            grid: { color: "rgba(148,163,184,0.1)" },
          },
          y1: {
            position: "right",
            min: 1,
            max: 10,
            title: { display: true, text: "P / E (1–10)", color: "#22c55e" },
            ticks: { color: "#94a3b8" },
            grid: { drawOnChartArea: false },
          },
        },
      },
    });
  }

  /* ---------- SUB-ABA 3: EXERCÍCIOS & TEMPLATES (CRUD) ---------- */

  function renderCrudTab() {
    const { esc } = MaestriAPI;
    return `
      <div class="m-grid-2">
        <!-- Exercícios -->
        <div class="m-card">
          <div class="m-card-head">
            <h2>💪 Exercícios (${st.exercises.length})</h2>
            <button type="button" class="small primary" onclick="MaestriWorkouts.openExerciseModal()">+ Novo Exercício</button>
          </div>
          <div class="m-stack" style="gap:8px">
            ${st.exercises.map((e) => `
              <div class="m-card-tight m-row-between">
                <div>
                  <strong>${esc(e.name)}</strong>
                  <div class="m-xs">${esc(e.muscle_group || e.modality)} • ${e.default_sets}×${e.default_reps} • Descanso ${e.default_rest_sec}s</div>
                  ${e.notes ? `<div class="m-xs">${esc(e.notes)}</div>` : ""}
                </div>
                <div class="m-row" style="gap:4px">
                  <button type="button" class="small" onclick="MaestriWorkouts.openExerciseModal('${esc(e.id)}')">✎</button>
                  <button type="button" class="small danger" onclick="MaestriWorkouts.deleteExercise('${esc(e.id)}')">🗑️</button>
                </div>
              </div>
            `).join("")}
          </div>
        </div>

        <!-- Templates -->
        <div class="m-card">
          <div class="m-card-head">
            <h2>📋 Templates de Sessão (${st.templates.length})</h2>
            <button type="button" class="small primary" onclick="MaestriWorkouts.openTemplateModal()">+ Novo Template</button>
          </div>
          <div class="m-stack" style="gap:8px">
            ${st.templates.map((t) => {
              const exNames = (t.exercise_ids || []).map((id) => {
                const found = st.exercises.find((e) => e.id === id);
                return found ? found.name : id;
              });
              return `
                <div class="m-card-tight">
                  <div class="m-row-between" style="margin-bottom:6px">
                    <strong>${esc(t.name)}</strong>
                    <div class="m-row" style="gap:4px">
                      <button type="button" class="small" onclick="MaestriWorkouts.openTemplateModal('${esc(t.id)}')">✎</button>
                      <button type="button" class="small danger" onclick="MaestriWorkouts.deleteTemplate('${esc(t.id)}')">🗑️</button>
                    </div>
                  </div>
                  <div class="m-xs">${exNames.length ? esc(exNames.join(" • ")) : "Sem exercícios vinculados"}</div>
                </div>
              `;
            }).join("")}
          </div>
        </div>
      </div>
    `;
  }

  /* ---------- TIMERS & MUTATIONS ---------- */

  function toggleSessionTimer() {
    st.sessionTimerRunning = !st.sessionTimerRunning;
    clearInterval(st.sessionTimerId);
    if (st.sessionTimerRunning) {
      st.sessionTimerId = setInterval(() => {
        st.sessionElapsedSec += 1;
        const el = document.getElementById("wkSessionTimer");
        if (el) el.textContent = MaestriAPI.fmt.duration(st.sessionElapsedSec);
      }, 1000);
    }
    render();
  }

  function resetSessionTimer() {
    clearInterval(st.sessionTimerId);
    st.sessionTimerRunning = false;
    st.sessionElapsedSec = 0;
    render();
  }

  function startRestTimer(seconds) {
    clearInterval(st.restTimerId);
    st.restRemainingSec = Number(seconds) || 90;
    const updateDisp = () => {
      const el = document.getElementById("wkRestTimer");
      if (el) {
        el.textContent = st.restRemainingSec > 0 ? MaestriAPI.fmt.duration(st.restRemainingSec) : "Pronto!";
        el.classList.toggle("done", st.restRemainingSec === 0);
      }
    };
    render();
    st.restTimerId = setInterval(() => {
      st.restRemainingSec = Math.max(0, st.restRemainingSec - 1);
      updateDisp();
      if (st.restRemainingSec === 0) {
        clearInterval(st.restTimerId);
        MaestriAPI.showToast("⏱️ Descanso concluído! Próxima série.", "ok");
        try {
          const ctx = new (window.AudioContext || window.webkitAudioContext)();
          const osc = ctx.createOscillator();
          osc.type = "sine";
          osc.frequency.value = 880;
          osc.connect(ctx.destination);
          osc.start();
          osc.stop(ctx.currentTime + 0.18);
        } catch (_) {}
      }
    }, 1000);
  }

  function stopRestTimer() {
    clearInterval(st.restTimerId);
    st.restRemainingSec = 0;
    render();
  }

  function setModality(mod) {
    st.modality = mod;
    render();
  }

  function setSessionDate(val) { st.sessionDate = val; }
  function setSessionField(field, val) { st[field] = val; }

  function updateRunField(field, val) {
    st[field] = typeof val === "boolean" ? val : (field === "runRainNote" || field === "runNotes" ? val : Number(val));
    if (field === "runRain") {
      render();
      return;
    }
    const paceEl = document.getElementById("wkPacePreview");
    if (paceEl) {
      const p = st.runDist > 0 && st.runDur > 0 ? st.runDur / st.runDist : null;
      paceEl.textContent = `Pace automático: ${p ? `${Math.floor(p)}:${String(Math.round((p % 1) * 60)).padStart(2, "0")} /km` : "--"}`;
    }
  }

  async function addExerciseBlock() {
    const sel = document.getElementById("wkAddExSelect");
    if (!sel || !sel.value) return;
    const ex = st.exercises.find((e) => e.id === sel.value);
    if (!ex) return;
    const hist = await fetchGhost(ex.id);
    const gSets = (hist && hist.ghost_last_session) || [];
    const sets = [];
    const count = gSets.length || ex.default_sets || 3;
    for (let i = 0; i < count; i++) {
      const g = gSets[i];
      sets.push({
        reps: g ? Number(g.reps) : Number(ex.default_reps || 10),
        load_kg: g ? Number(g.load_kg || 0) : 0,
        rpe_p: g ? Number(g.rpe_p || 7) : 7,
        exec_e: g ? Number(g.exec_e || 8) : 8,
      });
    }
    st.blocks.push({
      exercise_id: ex.id,
      exercise_name: ex.name,
      rest_sec: ex.default_rest_sec || 90,
      ghost: gSets,
      sets,
    });
    render();
  }

  function removeBlock(idx) {
    st.blocks.splice(idx, 1);
    render();
  }

  function addSet(bIdx) {
    const blk = st.blocks[bIdx];
    if (!blk) return;
    const last = blk.sets[blk.sets.length - 1] || { reps: 10, load_kg: 0, rpe_p: 7, exec_e: 8 };
    blk.sets.push({ ...last });
    render();
  }

  function removeSet(bIdx, sIdx) {
    const blk = st.blocks[bIdx];
    if (!blk) return;
    blk.sets.splice(sIdx, 1);
    render();
  }

  function updateSet(bIdx, sIdx, key, val) {
    const s = st.blocks[bIdx] && st.blocks[bIdx].sets[sIdx];
    if (!s) return;
    s[key] = Number(val);
    render();
  }

  async function saveCalisthenicsSession() {
    const flatSets = [];
    st.blocks.forEach((b) => {
      b.sets.forEach((s, idx) => {
        flatSets.push({
          exercise_id: b.exercise_id,
          exercise_name: b.exercise_name,
          set_number: idx + 1,
          reps: Math.max(0, Math.round(Number(s.reps) || 0)),
          load_kg: Math.max(0, Number(s.load_kg) || 0),
          rpe_p: Math.min(10, Math.max(1, Number(s.rpe_p) || 7)),
          exec_e: Math.min(10, Math.max(1, Number(s.exec_e) || 8)),
        });
      });
    });
    if (!flatSets.length) {
      MaestriAPI.showToast("Adicione pelo menos uma série antes de salvar.", "warn");
      return;
    }
    const durMin = st.sessionElapsedSec > 0 ? Math.round((st.sessionElapsedSec / 60) * 10) / 10 : 40;
    try {
      const saved = await MaestriAPI.fetchJson("/api/maestri/workouts/sessions", {
        method: "POST",
        body: {
          session_date: st.sessionDate,
          modality: "calistenia",
          title: st.sessionTitle || "Calistenia",
          template_id: st.selectedTemplateId || null,
          duration_min: durMin,
          notes: st.sessionNotes,
          sets: flatSets,
        },
      });
      st.lastSavedSessionId = saved.id;
      st.ghostCache = {};
      st.sessionNotes = "";
      resetSessionTimer();
      MaestriAPI.markAllStale("workouts");
      MaestriAPI.showToast("Sessão de calistenia salva!", "ok");
      await load();
    } catch (err) {
      MaestriAPI.showToast(`Erro ao salvar sessão: ${err.message}`, "err");
    }
  }

  async function saveRunningSession() {
    try {
      const dist = st.runRain && st.runDur <= 0 ? null : Number(st.runDist || 0);
      const dur = st.runRain && st.runDur <= 0 ? 0 : Number(st.runDur || 0);
      const saved = await MaestriAPI.fetchJson("/api/maestri/workouts/sessions", {
        method: "POST",
        body: {
          session_date: st.sessionDate,
          modality: "corrida",
          title: st.runRain && dur === 0 ? "Corrida 5 km (Reagendada — Chuva)" : `Corrida ${dist || 5} km`,
          duration_min: dur,
          distance_km: dist,
          avg_rpe_p: Number(st.runP || 7),
          weather_rescheduled: Boolean(st.runRain),
          reschedule_note: st.runRainNote,
          notes: st.runNotes,
        },
      });
      st.lastSavedSessionId = saved.id;
      st.runNotes = "";
      MaestriAPI.markAllStale("workouts");
      MaestriAPI.showToast(st.runRain ? "Reagendamento por chuva registrado (streak preservado)!" : "Corrida salva!", "ok");
      await load();
    } catch (err) {
      MaestriAPI.showToast(`Erro ao salvar corrida: ${err.message}`, "err");
    }
  }

  async function saveFootballSession() {
    try {
      const saved = await MaestriAPI.fetchJson("/api/maestri/workouts/sessions", {
        method: "POST",
        body: {
          session_date: st.sessionDate,
          modality: "futebol",
          title: `Futebol (${st.futDur} min)`,
          duration_min: Number(st.futDur || 60),
          avg_rpe_p: Number(st.futP || 8),
          notes: st.futNotes,
        },
      });
      st.lastSavedSessionId = saved.id;
      st.futNotes = "";
      MaestriAPI.markAllStale("workouts");
      MaestriAPI.showToast("Sessão de futebol salva!", "ok");
      await load();
    } catch (err) {
      MaestriAPI.showToast(`Erro ao salvar futebol: ${err.message}`, "err");
    }
  }

  async function selectHistoryExercise(exId) {
    st.selectedExId = exId;
    await fetchExerciseHistory(exId);
    render();
  }

  function setHistoryFilter(mod) {
    st.historyFilterModality = mod;
    render();
  }

  async function deleteSession(sid) {
    if (!confirm(`Excluir a sessão #${sid}?`)) return;
    try {
      await MaestriAPI.fetchJson(`/api/maestri/workouts/sessions/${sid}`, { method: "DELETE" });
      st.ghostCache = {};
      MaestriAPI.markAllStale("workouts");
      MaestriAPI.showToast("Sessão excluída.", "ok");
      await load();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  function openExerciseModal(exId = null) {
    const { esc } = MaestriAPI;
    const ex = exId ? st.exercises.find((e) => e.id === exId) : null;
    MaestriAPI.openModal({
      title: ex ? `Editar Exercício: ${ex.name}` : "Novo Exercício",
      size: "sm",
      html: `
        <form id="wkExForm">
          <div class="form-grid">
            <div class="field full">
              <label>Nome *</label>
              <input type="text" id="exName" required value="${esc(ex?.name || "")}" placeholder="Ex.: Barra Australiana" />
            </div>
            <div class="field">
              <label>Grupo Muscular</label>
              <input type="text" id="exMuscle" value="${esc(ex?.muscle_group || "")}" placeholder="Ex.: Costas / Core" />
            </div>
            <div class="field">
              <label>Séries padrão</label>
              <input type="number" min="1" max="15" id="exSets" value="${ex?.default_sets ?? 4}" />
            </div>
            <div class="field">
              <label>Reps padrão</label>
              <input type="number" min="1" max="200" id="exReps" value="${ex?.default_reps ?? 10}" />
            </div>
            <div class="field">
              <label>Descanso padrão (s)</label>
              <input type="number" min="15" max="300" step="15" id="exRest" value="${ex?.default_rest_sec ?? 90}" />
            </div>
            <div class="field full">
              <label>Notas técnicas</label>
              <input type="text" id="exNotes" value="${esc(ex?.notes || "")}" />
            </div>
          </div>
          <div class="m-row" style="justify-content:flex-end;margin-top:14px">
            <button type="button" onclick="MaestriAPI.closeModal()">Cancelar</button>
            <button type="submit" class="primary">Salvar</button>
          </div>
        </form>
      `,
      onMount(body, close) {
        body.querySelector("#wkExForm").addEventListener("submit", async (ev) => {
          ev.preventDefault();
          const payload = {
            name: body.querySelector("#exName").value.trim(),
            modality: "calistenia",
            muscle_group: body.querySelector("#exMuscle").value.trim(),
            default_sets: Number(body.querySelector("#exSets").value),
            default_reps: Number(body.querySelector("#exReps").value),
            default_rest_sec: Number(body.querySelector("#exRest").value),
            notes: body.querySelector("#exNotes").value.trim(),
          };
          try {
            if (ex) {
              await MaestriAPI.fetchJson(`/api/maestri/workouts/exercises/${encodeURIComponent(ex.id)}`, { method: "PUT", body: payload });
            } else {
              await MaestriAPI.fetchJson("/api/maestri/workouts/exercises", { method: "POST", body: payload });
            }
            close();
            MaestriAPI.showToast("Exercício salvo!", "ok");
            await load();
          } catch (err) {
            MaestriAPI.showToast(err.message, "err");
          }
        });
      },
    });
  }

  async function deleteExercise(exId) {
    if (!confirm("Remover este exercício?")) return;
    try {
      await MaestriAPI.fetchJson(`/api/maestri/workouts/exercises/${encodeURIComponent(exId)}`, { method: "DELETE" });
      MaestriAPI.showToast("Exercício removido.", "ok");
      await load();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  function openTemplateModal(tplId = null) {
    const { esc } = MaestriAPI;
    const tpl = tplId ? st.templates.find((t) => t.id === tplId) : null;
    const selectedSet = new Set(tpl?.exercise_ids || []);
    MaestriAPI.openModal({
      title: tpl ? `Editar Template: ${tpl.name}` : "Novo Template de Calistenia",
      size: "sm",
      html: `
        <form id="wkTplForm">
          <div class="field" style="margin-bottom:12px">
            <label>Nome do Template *</label>
            <input type="text" id="tplName" required value="${esc(tpl?.name || "")}" placeholder="Ex.: Push / Pull" />
          </div>
          <div class="field">
            <label>Selecione os Exercícios</label>
            <div class="m-stack" style="gap:6px;max-height:240px;overflow-y:auto">
              ${st.exercises.map((e) => `
                <label class="m-check-row">
                  <input type="checkbox" name="tplEx" value="${esc(e.id)}" ${selectedSet.has(e.id) ? "checked" : ""} />
                  <span>${esc(e.name)} <span class="m-xs">(${esc(e.muscle_group || e.modality)})</span></span>
                </label>
              `).join("")}
            </div>
          </div>
          <div class="m-row" style="justify-content:flex-end;margin-top:14px">
            <button type="button" onclick="MaestriAPI.closeModal()">Cancelar</button>
            <button type="submit" class="primary">Salvar Template</button>
          </div>
        </form>
      `,
      onMount(body, close) {
        body.querySelector("#wkTplForm").addEventListener("submit", async (ev) => {
          ev.preventDefault();
          const ids = Array.from(body.querySelectorAll('input[name="tplEx"]:checked')).map((el) => el.value);
          const payload = {
            name: body.querySelector("#tplName").value.trim(),
            modality: "calistenia",
            exercise_ids: ids,
          };
          try {
            if (tpl) {
              await MaestriAPI.fetchJson(`/api/maestri/workouts/templates/${encodeURIComponent(tpl.id)}`, { method: "PUT", body: payload });
            } else {
              await MaestriAPI.fetchJson("/api/maestri/workouts/templates", { method: "POST", body: payload });
            }
            close();
            MaestriAPI.showToast("Template salvo!", "ok");
            await load();
          } catch (err) {
            MaestriAPI.showToast(err.message, "err");
          }
        });
      },
    });
  }

  async function deleteTemplate(tplId) {
    if (!confirm("Remover este template?")) return;
    try {
      await MaestriAPI.fetchJson(`/api/maestri/workouts/templates/${encodeURIComponent(tplId)}`, { method: "DELETE" });
      MaestriAPI.showToast("Template removido.", "ok");
      await load();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  /* ---------- AI ACTIONS ---------- */

  async function runAiCoach(sessionId) {
    try {
      MaestriAPI.showToast("Analisando técnica P/E com Gemini...", "info");
      st.aiCoachResult = await MaestriAPI.fetchJson("/api/maestri/ai/workout-coach", {
        method: "POST",
        body: { session_id: sessionId },
      });
      render();
    } catch (err) {
      MaestriAPI.showToast(`IA Coach: ${err.message}`, "err");
    }
  }

  async function runAiRainReschedule() {
    try {
      MaestriAPI.showToast("Gerando plano de reagendamento 5km...", "info");
      st.aiRainResult = await MaestriAPI.fetchJson("/api/maestri/ai/rain-reschedule", {
        method: "POST",
        body: { date: st.sessionDate, note: st.runRainNote || "Chuva no dia da corrida de 5 km" },
      });
      render();
    } catch (err) {
      MaestriAPI.showToast(`IA Chuva: ${err.message}`, "err");
    }
  }

  function openCoachChat(prefill = "", autoSend = false) {
    if (window.MaestriFab) {
      window.MaestriFab.open({
        mode: "treino",
        prefill,
        autoSend,
        focusContext: { tab: "workouts", template_id: st.selectedTemplateId },
        focusLabel: "Treinos (P & E)",
      });
    } else {
      MaestriAPI.switchTab("copilot");
    }
  }

  function discussSessionWithAi(sessionId) {
    const s = st.sessions.find((x) => Number(x.id) === Number(sessionId));
    if (!s || !window.MaestriFab) return;
    window.MaestriFab.open({
      mode: "treino",
      focusContext: { session_id: s.id, title: s.title, date: s.session_date, modality: s.modality },
      focusLabel: `Sessão #${s.id}: ${s.title || s.modality}`,
      prefill: `Sobre a sessão #${s.id} ("${s.title || s.modality}" em ${s.session_date}): `,
      autoSend: false,
    });
  }

  function openEditSessionModal(sessionId) {
    const s = st.sessions.find((x) => Number(x.id) === Number(sessionId));
    if (!s) return;
    const { esc, openModal } = MaestriAPI;
    openModal({
      title: `Editar Sessão #${s.id}`,
      html: `
        <form id="editSessionForm" class="m-stack">
          <div class="form-grid">
            <div class="field full">
              <label>Título da Sessão</label>
              <input type="text" id="esTitle" value="${esc(s.title || "")}" required />
            </div>
            <div class="field">
              <label>Data</label>
              <input type="date" id="esDate" value="${esc((s.session_date || "").slice(0, 10))}" required />
            </div>
            <div class="field">
              <label>Duração (min)</label>
              <input type="number" step="0.5" min="0" id="esDuration" value="${s.duration_min ?? 0}" />
            </div>
            ${s.modality === "corrida" ? `
              <div class="field">
                <label>Distância (km)</label>
                <input type="number" step="0.1" min="0" id="esDist" value="${s.distance_km ?? 5}" />
              </div>
              <div class="field">
                <label style="display:flex;align-items:center;gap:6px;margin-top:20px">
                  <input type="checkbox" id="esRain" ${s.weather_rescheduled ? "checked" : ""} /> Reagendada por chuva
                </label>
              </div>
            ` : ""}
            <div class="field full">
              <label>Observações</label>
              <textarea id="esNotes" rows="3">${esc(s.notes || "")}</textarea>
            </div>
          </div>
          <div class="m-row" style="justify-content:flex-end;margin-top:8px">
            <button type="button" onclick="MaestriAPI.closeModal()">Cancelar</button>
            <button type="submit" class="primary">Salvar Alterações</button>
          </div>
        </form>
      `,
      onMount(body, close) {
        body.querySelector("#editSessionForm").addEventListener("submit", async (ev) => {
          ev.preventDefault();
          const payload = {
            title: body.querySelector("#esTitle").value.trim(),
            session_date: body.querySelector("#esDate").value,
            duration_min: Number(body.querySelector("#esDuration").value || 0),
            notes: body.querySelector("#esNotes").value.trim(),
          };
          const distEl = body.querySelector("#esDist");
          if (distEl) payload.distance_km = Number(distEl.value || 0);
          const rainEl = body.querySelector("#esRain");
          if (rainEl) payload.weather_rescheduled = rainEl.checked;
          try {
            await MaestriAPI.fetchJson(`/api/maestri/workouts/sessions/${s.id}`, {
              method: "PUT",
              body: payload,
            });
            MaestriAPI.showToast("Sessão atualizada!", "ok");
            close();
            await load();
          } catch (err) {
            MaestriAPI.showToast(`Erro ao atualizar sessão: ${err.message}`, "err");
          }
        });
      },
    });
  }

  window.addEventListener("maestri:ai-status", () => {
    if (MaestriAPI.state.activeTab === "workouts") render();
  });

  window.MaestriWorkouts = {
    load,
    switchSubtab,
    setModality,
    setSessionDate,
    setSessionField,
    applyTemplate,
    addExerciseBlock,
    removeBlock,
    addSet,
    removeSet,
    updateSet,
    toggleSessionTimer,
    resetSessionTimer,
    startRestTimer,
    stopRestTimer,
    updateRunField,
    saveCalisthenicsSession,
    saveRunningSession,
    saveFootballSession,
    selectHistoryExercise,
    setHistoryFilter,
    deleteSession,
    openEditSessionModal,
    openCoachChat,
    discussSessionWithAi,
    openExerciseModal,
    deleteExercise,
    openTemplateModal,
    deleteTemplate,
    runAiCoach,
    runAiRainReschedule,
  };
})();
