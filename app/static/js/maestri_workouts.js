/* ==========================================================================
   Módulo 3: Treinos 2.0 — Calistenia com Bands, Carga Efetiva (Balança),
   Maestria P/E + Mastery Gates, Skill Trees (7 Árvores / 73 Exercícios),
   Equipamentos (9), 8 Templates Detalhados e 5 Fluxos Quíron AI
   ========================================================================== */
(function () {
  "use strict";

  const TREE_LABELS = {
    pullup: "Puxada Vertical & Muscle-Up",
    front_lever: "Puxada Horizontal & Front Lever",
    pushup_planche: "Empurrada Horizontal & Planche",
    dips: "Mergulhos (Dips) & Tríceps",
    handstand: "Ombros & Handstand (HSPU)",
    squat_pistol: "Pernas (Joelho) & Pistol Squat",
    hinge_posterior: "Cadeia Posterior & Corrida",
    core_lsit_flag: "Core, L-Sit & Dragon/Human Flag",
    prehab_cardio: "Pré-Hab, Mobilidade & Cardio",
  };

  const STATUS_META = {
    dominado: { label: "★ Dominado", cls: "ok" },
    desbloqueado: { label: "🔓 Desbloqueado", cls: "info" },
    em_progresso: { label: "⚡ Em Progresso", cls: "warn" },
    bloqueado_meta_futura: { label: "🔒 Meta Futura", cls: "" },
  };

  const ZONE_META = {
    zona_maestri: { label: "★ Zona Ótima", cls: "zona_maestri" },
    pronto_evoluir: { label: "⬆ Evoluir", cls: "pronto_evoluir" },
    alerta_tecnico: { label: "⚠️ Alerta", cls: "alerta_tecnico" },
    controle: { label: "Controle", cls: "controle" },
  };

  const st = {
    subtab: "log", // log | trees | history | crud
    modality: "calistenia", // calistenia | circuito_chuva | mobilidade | corrida | futebol
    bodyweightKg: 77.75,
    equipment: [],
    exercises: [],
    templates: [],
    skillTrees: [],
    sessions: [],

    // Skill Trees filters
    activeTreeId: "pullup",
    treeViewMode: "visual", // visual | list
    treeStatusFilter: "",
    treeSearch: "",
    roadmapResult: null,
    roadmapSkillName: "",

    // History filters & chart
    historyFilterModality: "",
    selectedExId: "",
    selectedExHistory: null,
    exChart: null,

    // CRUD exercises filter
    crudExQuery: "",
    crudExPattern: "",

    // Active workout logger state
    sessionDate: null,
    selectedTemplateId: "",
    sessionTitle: "",
    sessionNotes: "",
    liveRationale: "",
    blocks: [],
    ghostCache: {},

    // Running / Football form values
    runDist: 5.0,
    runDur: 30,
    runP: 7,
    runSurface: "asfalto",
    runRain: false,
    runRainNote: "",
    runNotes: "",
    futDur: 60,
    futP: 8,
    futSurface: "society",
    futNotes: "",

    // Timers (timestamp-backed so reload / screen-lock never loses time)
    sessionElapsedSec: 0,
    sessionAccumulatedSec: 0,
    sessionStartedAt: null,
    sessionTimerRunning: false,
    restRemainingSec: 0,
    restEndsAt: null,
    lastCompletedSetAt: null,
    draftRestored: false,
    tickerId: null,

    // Post-session & AI outputs
    lastSavedSessionId: null,
    lastMasteryEvent: null, // { newly_mastered: [], newly_unlocked: [] }
    aiDebriefResult: null,
    aiWeeklyResult: null,
    aiRainResult: null,
  };

  const DRAFT_KEY = "quiron_active_workout_v1";

  function getElapsedSec() {
    const base = Math.max(0, Number(st.sessionAccumulatedSec) || 0);
    if (st.sessionTimerRunning && st.sessionStartedAt) {
      return base + Math.max(0, Math.floor((Date.now() - st.sessionStartedAt) / 1000));
    }
    return base;
  }

  function getRestRemainingSec() {
    if (!st.restEndsAt) return 0;
    return Math.max(0, Math.ceil((st.restEndsAt - Date.now()) / 1000));
  }

  function getCompletionStats() {
    let totalSets = 0;
    let doneSets = 0;
    let doneBlocks = 0;
    const restSamples = [];
    (st.blocks || []).forEach((b) => {
      const sets = b.sets || [];
      totalSets += sets.length;
      let blkDone = 0;
      sets.forEach((s) => {
        if (s.completed) {
          doneSets += 1;
          blkDone += 1;
          if (s.actual_rest_sec && s.actual_rest_sec > 0) restSamples.push(Number(s.actual_rest_sec));
        }
      });
      if (sets.length > 0 && blkDone === sets.length) doneBlocks += 1;
    });
    const pct = totalSets > 0 ? Math.round((doneSets / totalSets) * 100) : 0;
    const avgRestSec = restSamples.length ? Math.round(restSamples.reduce((a, c) => a + c, 0) / restSamples.length) : null;
    return { totalSets, doneSets, pct, avgRestSec, doneBlocks, totalBlocks: (st.blocks || []).length };
  }

  function isWorkoutActiveInProgress() {
    const stats = getCompletionStats();
    return Boolean(st.sessionTimerRunning || getElapsedSec() > 0 || getRestRemainingSec() > 0 || stats.doneSets > 0);
  }

  function saveDraft() {
    try {
      const payload = {
        savedAt: Date.now(),
        sessionDate: st.sessionDate,
        modality: st.modality,
        selectedTemplateId: st.selectedTemplateId,
        sessionTitle: st.sessionTitle,
        sessionNotes: st.sessionNotes,
        liveRationale: st.liveRationale,
        blocks: st.blocks,
        sessionAccumulatedSec: st.sessionAccumulatedSec,
        sessionStartedAt: st.sessionStartedAt,
        sessionTimerRunning: st.sessionTimerRunning,
        restEndsAt: st.restEndsAt,
        lastCompletedSetAt: st.lastCompletedSetAt,
        runDist: st.runDist,
        runDur: st.runDur,
        runP: st.runP,
        runSurface: st.runSurface,
        runRain: st.runRain,
        runRainNote: st.runRainNote,
        runNotes: st.runNotes,
        futDur: st.futDur,
        futP: st.futP,
        futSurface: st.futSurface,
        futNotes: st.futNotes,
      };
      localStorage.setItem(DRAFT_KEY, JSON.stringify(payload));
    } catch (_) {}
    syncGlobalWorkoutPill();
  }

  function clearDraft() {
    try { localStorage.removeItem(DRAFT_KEY); } catch (_) {}
    st.draftRestored = false;
    st.lastCompletedSetAt = null;
    syncGlobalWorkoutPill();
  }

  function loadDraftIfAny() {
    try {
      const raw = localStorage.getItem(DRAFT_KEY);
      if (!raw) return false;
      const d = JSON.parse(raw);
      if (!d || typeof d !== "object") return false;
      // Expire drafts older than 24 hours automatically
      if (d.savedAt && (Date.now() - Number(d.savedAt)) > 24 * 3600 * 1000) {
        localStorage.removeItem(DRAFT_KEY);
        return false;
      }
      const hasContent = (Array.isArray(d.blocks) && d.blocks.length > 0)
        || d.sessionTimerRunning
        || (Number(d.sessionAccumulatedSec) || 0) > 0
        || (d.restEndsAt && Number(d.restEndsAt) > Date.now());
      if (!hasContent) return false;

      if (d.sessionDate) st.sessionDate = d.sessionDate;
      if (d.modality) st.modality = d.modality;
      st.selectedTemplateId = d.selectedTemplateId || "";
      st.sessionTitle = d.sessionTitle || "";
      st.sessionNotes = d.sessionNotes || "";
      st.liveRationale = d.liveRationale || "";
      if (Array.isArray(d.blocks)) {
        st.blocks = d.blocks.map((b) => ({
          ...b,
          sets: (b.sets || []).map((s) => ({
            completed: false,
            completed_at: null,
            actual_rest_sec: null,
            ...s,
          })),
        }));
      }
      st.sessionAccumulatedSec = Math.max(0, Number(d.sessionAccumulatedSec) || 0);
      st.sessionStartedAt = d.sessionStartedAt ? Number(d.sessionStartedAt) : null;
      st.sessionTimerRunning = Boolean(d.sessionTimerRunning && st.sessionStartedAt);
      st.restEndsAt = d.restEndsAt && Number(d.restEndsAt) > Date.now() ? Number(d.restEndsAt) : null;
      st.lastCompletedSetAt = d.lastCompletedSetAt ? Number(d.lastCompletedSetAt) : null;
      if (d.runDist !== undefined) st.runDist = Number(d.runDist);
      if (d.runDur !== undefined) st.runDur = Number(d.runDur);
      if (d.runP !== undefined) st.runP = Number(d.runP);
      if (d.runSurface) st.runSurface = d.runSurface;
      if (d.runRain !== undefined) st.runRain = Boolean(d.runRain);
      if (d.runRainNote !== undefined) st.runRainNote = d.runRainNote;
      if (d.runNotes !== undefined) st.runNotes = d.runNotes;
      if (d.futDur !== undefined) st.futDur = Number(d.futDur);
      if (d.futP !== undefined) st.futP = Number(d.futP);
      if (d.futSurface) st.futSurface = d.futSurface;
      if (d.futNotes !== undefined) st.futNotes = d.futNotes;

      st.sessionElapsedSec = getElapsedSec();
      st.restRemainingSec = getRestRemainingSec();
      st.draftRestored = isWorkoutActiveInProgress();
      ensureTicker();
      syncGlobalWorkoutPill();
      return true;
    } catch (_) {
      return false;
    }
  }

  function playBeep(freq = 880, dur = 0.18) {
    try {
      const ctx = new (window.AudioContext || window.webkitAudioContext)();
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.value = freq;
      gain.gain.setValueAtTime(0.18, ctx.currentTime);
      gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + dur);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start();
      osc.stop(ctx.currentTime + dur);
    } catch (_) {}
  }

  function ensureTicker() {
    if (st.tickerId) return;
    st.tickerId = setInterval(() => {
      const prevRest = st.restRemainingSec;
      st.sessionElapsedSec = getElapsedSec();
      st.restRemainingSec = getRestRemainingSec();

      const sessEl = document.getElementById("wkSessionTimer");
      if (sessEl) sessEl.textContent = MaestriAPI.fmt.duration(st.sessionElapsedSec);

      const restEl = document.getElementById("wkRestTimer");
      if (restEl) {
        restEl.textContent = st.restRemainingSec > 0 ? MaestriAPI.fmt.duration(st.restRemainingSec) : "Pronto";
        restEl.classList.toggle("done", st.restRemainingSec === 0);
      }
      const hudBar = document.getElementById("wkTimerHud");
      if (hudBar) hudBar.classList.toggle("is-resting", st.restRemainingSec > 0);

      if (prevRest > 0 && st.restRemainingSec === 0) {
        st.restEndsAt = null;
        saveDraft();
        MaestriAPI.showToast("Descanso concluído! Próxima série.", "ok");
        playBeep(880, 0.22);
        if (MaestriAPI.state.activeTab === "workouts" && st.subtab === "log") {
          render();
        }
      }

      syncGlobalWorkoutPill();

      if (!st.sessionTimerRunning && !st.restEndsAt) {
        clearInterval(st.tickerId);
        st.tickerId = null;
      }
    }, 500);
  }

  function syncGlobalWorkoutPill() {
    const active = isWorkoutActiveInProgress();
    const onLiveTab = MaestriAPI.state.activeTab === "workouts" && st.subtab === "log";
    let pill = document.getElementById("quironWorkoutLivePill");
    if (!active || onLiveTab) {
      if (pill) pill.style.display = "none";
      return;
    }
    if (!pill) {
      pill = document.createElement("button");
      pill.id = "quironWorkoutLivePill";
      pill.type = "button";
      pill.className = "m-workout-live-pill";
      pill.addEventListener("click", () => {
        st.subtab = "log";
        MaestriAPI.switchTab("workouts");
        setTimeout(() => { render(); syncGlobalWorkoutPill(); }, 50);
      });
      document.body.appendChild(pill);
    }
    const stats = getCompletionStats();
    const restSec = getRestRemainingSec();
    const timerTxt = MaestriAPI.fmt.duration(getElapsedSec());
    const restTxt = restSec > 0 ? ` • Desc. ${MaestriAPI.fmt.duration(restSec)}` : "";
    pill.innerHTML = `<span class="m-workout-live-dot"></span><span>Treino ${timerTxt}${restTxt} • ${stats.doneSets}/${stats.totalSets} séries</span>`;
    pill.style.display = "inline-flex";
  }

  function container() {
    return document.getElementById("view-workouts");
  }

  function getBands() {
    return st.equipment.filter((e) => e.category === "band");
  }

  function findBand(bandId) {
    if (!bandId) return null;
    return st.equipment.find((e) => e.id === bandId) || null;
  }

  function computeEffectiveLoad(bandMode, bandId, extraLoadKg) {
    const bw = Number(st.bodyweightKg) || 77.75;
    const extra = Math.max(0, Number(extraLoadKg) || 0);
    const band = findBand(bandId);
    const tension = band
      ? (Number(band.band_tension_min_kg || 0) + Number(band.band_tension_max_kg || 0)) / 2
      : 0;
    if (bandMode === "assistencia") return Math.max(0, Math.round((bw - tension + extra) * 10) / 10);
    if (bandMode === "resistencia") return Math.round((bw + tension + extra) * 10) / 10;
    return Math.round((bw + extra) * 10) / 10;
  }

  function classifySetZone(p, e) {
    const pv = Number(p) || 0;
    const ev = Number(e) || 0;
    if (pv >= 9 && ev <= 6) return "alerta_tecnico";
    if (ev >= 9 && pv <= 7) return "pronto_evoluir";
    if (ev >= 8 && pv >= 7 && pv <= 9) return "zona_maestri";
    return "controle";
  }

  async function load() {
    if (!st.sessionDate) st.sessionDate = MaestriAPI.fmt.todayIso();
    const el = container();
    if (!el) return;
    if (!st.exercises.length) {
      el.innerHTML = `<div class="m-card m-loading">Carregando Quíron Treinos 2.0 (73 exercícios, bands e 7 árvores)...</div>`;
    }
    try {
      const [exs, tpls, sess, eqs, trees, bio] = await Promise.all([
        MaestriAPI.fetchJson("/api/maestri/workouts/exercises"),
        MaestriAPI.fetchJson("/api/maestri/workouts/templates"),
        MaestriAPI.fetchJson("/api/maestri/workouts/sessions?limit=50"),
        MaestriAPI.fetchJson("/api/maestri/workouts/equipment").catch(() => []),
        MaestriAPI.fetchJson("/api/maestri/workouts/skill-trees").catch(() => null),
        MaestriAPI.fetchJson("/api/maestri/biometrics").catch(() => null),
      ]);
      st.exercises = Array.isArray(exs) ? exs : [];
      st.templates = Array.isArray(tpls) ? tpls : [];
      st.sessions = Array.isArray(sess) ? sess : [];
      st.equipment = Array.isArray(eqs) ? eqs : [];
      if (bio && bio.metrics && bio.metrics.active_weight_kg) {
        st.bodyweightKg = Number(bio.metrics.active_weight_kg);
      }
      st.skillTrees = Array.isArray(trees) && trees.length ? trees : buildFallbackSkillTrees(st.exercises);

      if (!st.selectedExId && st.exercises.length) {
        const pref = st.exercises.find((e) => e.id === "pullup_strict") || st.exercises[0];
        st.selectedExId = pref.id;
      }
      if (!st.blocks.length) {
        const restored = loadDraftIfAny();
        if (!restored && st.templates.length) {
          await applyTemplate(st.templates[0].id, false, { silent: true });
        }
      }
      if (st.subtab === "history" && st.selectedExId) {
        await fetchExerciseHistory(st.selectedExId);
      }
      render();
      syncGlobalWorkoutPill();
    } catch (err) {
      el.innerHTML = `<div class="m-card"><div class="m-alert m-alert-danger">Erro ao carregar Treinos: ${MaestriAPI.esc(err.message)}</div></div>`;
    }
  }

  function buildFallbackSkillTrees(exercises) {
    const map = {};
    exercises.forEach((e) => {
      const tid = e.progression_tree || "geral";
      if (!map[tid]) {
        map[tid] = {
          tree_id: tid,
          label: TREE_LABELS[tid] || tid.replace(/_/g, " "),
          total: 0,
          unlocked: 0,
          mastered: 0,
          exercises: [],
        };
      }
      map[tid].total += 1;
      const status = e.status || (Number(e.level) >= 4 ? "bloqueado_meta_futura" : "desbloqueado");
      if (status === "dominado") {
        map[tid].mastered += 1;
        map[tid].unlocked += 1;
      } else if (status !== "bloqueado_meta_futura") {
        map[tid].unlocked += 1;
      }
      map[tid].exercises.push({ ...e, status });
    });
    return Object.values(map).map((t) => {
      t.exercises.sort((a, b) => (Number(a.level || 1) - Number(b.level || 1)) || String(a.name).localeCompare(String(b.name)));
      return t;
    });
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

  function buildBlockFromItem(item, exObj, ghostSets) {
    const ex = exObj || st.exercises.find((e) => e.id === item.exercise_id) || {
      id: item.exercise_id,
      name: item.exercise_name || item.exercise_id,
      metric_type: item.metric_type || "reps",
      default_sets: 3,
      default_reps: 10,
      default_rest_sec: 90,
      level: 2,
      pattern: "",
      default_tempo: "",
      mastery_criteria: "",
      maestri_cues: "",
    };
    const gSets = Array.isArray(ghostSets) ? ghostSets : [];
    const setsCount = Number(item.sets || gSets.length || ex.default_sets || 3);
    const defaultVal = Number(item.target_min || item.target_max || ex.default_reps || 10);
    const sugBandMode = item.suggested_band_mode || item.band_mode || (ex.band_usage === "obrigatorio" ? "resistencia" : "nenhum");
    const sugBandId = item.suggested_band_id || item.band_id || "";
    const targetP = Number(item.target_p || 8.0);
    const targetE = Number(item.target_e || 8.0);

    const sets = [];
    for (let s = 0; s < setsCount; s++) {
      const g = gSets[s];
      sets.push({
        reps_or_sec: g ? Number(g.reps_or_sec ?? g.reps ?? defaultVal) : defaultVal,
        band_mode: (g && g.band_mode) ? g.band_mode : sugBandMode,
        band_id: (g && g.band_id) ? g.band_id : (sugBandMode !== "nenhum" ? sugBandId : ""),
        extra_load_kg: g ? Number(g.extra_load_kg ?? g.load_kg ?? 0) : 0,
        rpe_p: g ? Number(g.rpe_p ?? targetP) : targetP,
        exec_e: g ? Number(g.exec_e ?? targetE) : targetE,
        technical_failure: false,
        completed: false,
        completed_at: null,
        actual_rest_sec: null,
      });
    }

    return {
      exercise_id: ex.id,
      exercise_name: item.exercise_name || ex.name,
      metric_type: item.metric_type || ex.metric_type || "reps",
      level: ex.level || 2,
      pattern: ex.pattern || ex.muscle_group || "",
      tempo: ex.default_tempo || "",
      mastery_criteria: ex.mastery_criteria || "",
      cues: item.notes || ex.maestri_cues || ex.notes || "",
      target_min: item.target_min || null,
      target_max: item.target_max || null,
      target_p: targetP,
      target_e: targetE,
      rest_sec: Number(item.rest_sec || ex.default_rest_sec || 90),
      ghost: gSets,
      sets,
    };
  }

  async function applyTemplate(tplId, shouldRender = true, opts = {}) {
    if (!opts.silent && isWorkoutActiveInProgress() && tplId !== st.selectedTemplateId) {
      if (!confirm("Você tem um treino em andamento com séries marcadas ou cronômetro ativo. Substituir pelo novo template?")) {
        if (shouldRender) render();
        return;
      }
      resetSessionTimer(true);
      stopRestTimer(true);
      clearDraft();
    }
    st.selectedTemplateId = tplId;
    st.liveRationale = "";
    const tpl = st.templates.find((t) => t.id === tplId);
    if (!tpl) {
      st.blocks = [];
      saveDraft();
      if (shouldRender) render();
      return;
    }
    st.sessionTitle = tpl.name;
    if (tpl.modality && ["calistenia", "circuito_chuva", "mobilidade"].includes(tpl.modality)) {
      st.modality = tpl.modality;
    }

    const detailedItems = Array.isArray(tpl.items) && tpl.items.length
      ? tpl.items
      : (Array.isArray(tpl.exercise_ids) ? tpl.exercise_ids.map((id) => ({ exercise_id: id })) : []);

    const ghosts = await Promise.all(detailedItems.map((it) => fetchGhost(it.exercise_id)));
    st.blocks = detailedItems.map((it, i) => {
      const gSets = (ghosts[i] && ghosts[i].ghost_last_session) || [];
      return buildBlockFromItem(it, null, gSets);
    });
    saveDraft();
    if (shouldRender) render();
  }

  async function loadLiveWorkout(workout) {
    if (!workout || !Array.isArray(workout.exercises) || !workout.exercises.length) return;
    if (!st.exercises.length) {
      await load();
    }
    st.subtab = "log";
    st.selectedTemplateId = "";
    st.sessionTitle = workout.name || "Treino Quíron AI";
    st.liveRationale = workout.rationale || "";
    const mod = String(workout.modality || "calistenia").toLowerCase();
    st.modality = ["calistenia", "circuito_chuva", "mobilidade"].includes(mod) ? mod : "calistenia";

    const ghosts = await Promise.all(workout.exercises.map((it) => fetchGhost(it.exercise_id)));
    st.blocks = workout.exercises.map((it, i) => {
      const gSets = (ghosts[i] && ghosts[i].ghost_last_session) || [];
      return buildBlockFromItem(it, null, gSets);
    });
    saveDraft();
    render();
    MaestriAPI.showToast(`Treino "${st.sessionTitle}" carregado para execução!`, "ok");
  }

  async function startTemplateNow(tplId) {
    st.subtab = "log";
    await applyTemplate(tplId, true);
    MaestriAPI.showToast("Template carregado na tela de execução!", "ok");
  }

  async function trainExerciseNow(exId) {
    const ex = st.exercises.find((e) => e.id === exId);
    if (!ex) return;
    st.subtab = "log";
    st.modality = ["calistenia", "circuito_chuva", "mobilidade"].includes(ex.modality) ? ex.modality : "calistenia";
    const hist = await fetchGhost(ex.id);
    const gSets = (hist && hist.ghost_last_session) || [];
    const exists = st.blocks.some((b) => b.exercise_id === ex.id);
    if (!exists) {
      st.blocks.unshift(buildBlockFromItem({ exercise_id: ex.id }, ex, gSets));
      saveDraft();
    }
    render();
    MaestriAPI.showToast(`"${ex.name}" adicionado ao treino atual!`, "ok");
  }

  async function switchSubtab(tab) {
    st.subtab = tab;
    if (tab === "history" && st.selectedExId) {
      await fetchExerciseHistory(st.selectedExId);
    }
    if (tab === "trees") {
      try {
        const trees = await MaestriAPI.fetchJson("/api/maestri/workouts/skill-trees");
        if (Array.isArray(trees) && trees.length) st.skillTrees = trees;
      } catch (_) {}
    }
    render();
    syncGlobalWorkoutPill();
  }

  function render() {
    const el = container();
    if (!el) return;
    const { esc, aiBtnAttrs } = MaestriAPI;

    const tabs = [
      { id: "log", label: "Executar Treino" },
      { id: "trees", label: `Skill Trees (${st.exercises.length})` },
      { id: "history", label: "Histórico & PRs" },
      { id: "crud", label: `Templates (${st.templates.length}) & Equip.` },
    ];

    let body = "";
    if (st.subtab === "log") body = renderLogTab();
    else if (st.subtab === "trees") body = renderSkillTreesTab();
    else if (st.subtab === "history") body = renderHistoryTab();
    else body = renderCrudTab();

    el.innerHTML = `
      <div class="m-coach-banner" style="margin-bottom:14px">
        <div>
          <strong style="font-size:0.95rem">Quíron AI • Treinos &amp; Progressão (P/E)</strong>
          <div class="m-xs">Peso corporal ativo: <strong>${MaestriAPI.fmt.num(st.bodyweightKg, 1)} kg</strong> • 7 árvores de calistenia • Adaptação, Debriefing, Roadmap e Troca ao vivo.</div>
        </div>
        <div class="m-row" style="gap:6px">
          <button type="button" class="small btn-ai" onclick="MaestriWorkouts.openAdaptModal()">Adaptar Treino Hoje</button>
          <button type="button" class="small" ${aiBtnAttrs("Revisão Semanal Treinos")} onclick="MaestriWorkouts.runWeeklyReview()">Revisão Semanal</button>
          <button type="button" class="small" onclick="MaestriWorkouts.openCoachChat('', false)">Chat Quíron Treinos</button>
        </div>
      </div>

      ${st.aiWeeklyResult ? `<div style="margin-bottom:14px">${MaestriAPI.renderAiResultHtml("Revisão Semanal Treino × Dieta × Peso (Quíron AI)", st.aiWeeklyResult)}</div>` : ""}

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
    } else if (st.subtab === "trees" && st.treeViewMode === "visual") {
      requestAnimationFrame(() => drawAllSkillTreeConnectors());
    }
  }

  /* ---------- SUB-ABA 1: EXECUTAR TREINO (BANDS + P/E + CARGA EFETIVA) ---------- */

  function renderLogTab() {
    const { esc, aiBtnAttrs, renderAiResultHtml } = MaestriAPI;

    const modalityChips = [
      { id: "calistenia", label: "💪 Calistenia" },
      { id: "circuito_chuva", label: "🌧️ Circuito Chuva" },
      { id: "mobilidade", label: "🧘 Mobilidade / Pré-Hab" },
      { id: "corrida", label: "🏃 Corrida (5 km)" },
      { id: "futebol", label: "⚽ Futebol" },
    ];

    const isStrengthFlow = ["calistenia", "circuito_chuva", "mobilidade"].includes(st.modality);
    const mEv = st.lastMasteryEvent;
    const hasMasteryUnlock = mEv && ((mEv.newly_mastered && mEv.newly_mastered.length) || (mEv.newly_unlocked && mEv.newly_unlocked.length));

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

      ${hasMasteryUnlock ? `
        <div class="m-mastery-banner">
          <div class="m-row-between">
            <div>
              <strong>🏆 MASTERY GATE DESBLOQUEADO!</strong>
              ${mEv.newly_mastered && mEv.newly_mastered.length ? `<div class="m-xs" style="color:#fef3c7;margin-top:3px">★ Dominado(s): <strong>${esc(mEv.newly_mastered.map((x) => x.name || x).join(", "))}</strong></div>` : ""}
              ${mEv.newly_unlocked && mEv.newly_unlocked.length ? `<div class="m-xs" style="color:#bbf7d0;margin-top:2px">🔓 Novo(s) exercício(s) liberado(s) na árvore: <strong>${esc(mEv.newly_unlocked.map((x) => x.name || x).join(", "))}</strong></div>` : ""}
            </div>
            <button type="button" class="small" onclick="MaestriWorkouts.switchSubtab('trees')">🌳 Ver Skill Trees</button>
          </div>
        </div>
      ` : ""}

      ${st.lastSavedSessionId ? `
        <div class="m-alert m-alert-ok">
          <div>
            <strong>✓ Sessão #${st.lastSavedSessionId} salva!</strong> Quer o debriefing cirúrgico de P/E e ajuste de bands?
          </div>
          <button type="button" class="small btn-ai" ${aiBtnAttrs("Debriefing Cirúrgico IA")} onclick="MaestriWorkouts.runAiDebrief(${st.lastSavedSessionId})">
            🔬 IA Debriefing Cirúrgico
          </button>
        </div>
      ` : ""}

      ${st.aiDebriefResult ? renderAiResultHtml("Debriefing Cirúrgico P/E (Quíron AI)", st.aiDebriefResult) : ""}

      ${isStrengthFlow ? renderStrengthLiveForm() : ""}
      ${st.modality === "corrida" ? renderRunningForm() : ""}
      ${st.modality === "futebol" ? renderFootballForm() : ""}
    `;
  }

  function renderStrengthLiveForm() {
    const { esc, fmt } = MaestriAPI;
    const bands = getBands();
    const anyAlert = st.blocks.some((b) => (b.sets || []).some((s) => classifySetZone(s.rpe_p, s.exec_e) === "alerta_tecnico"));
    const stats = getCompletionStats();
    const elapsedSec = getElapsedSec();
    const restSec = getRestRemainingSec();

    return `
      <!-- HUD Sticky Sempre Visível (Cronômetro + Descanso + Progresso + Salvar) -->
      <div class="m-timer-bar ${restSec > 0 ? "is-resting" : ""}" id="wkTimerHud">
        <div>
          <div class="m-xs m-hud-label" style="text-transform:uppercase">Sessão ${st.draftRestored ? `<span class="m-badge ok" style="margin-left:4px">Salvo automático</span>` : ""}</div>
          <div class="m-row" style="margin-top:2px;gap:5px">
            <span class="m-timer-display" id="wkSessionTimer">${fmt.duration(elapsedSec)}</span>
            <button type="button" class="small ${st.sessionTimerRunning ? "btn-warn" : "primary"}" onclick="MaestriWorkouts.toggleSessionTimer()">
              ${st.sessionTimerRunning ? "Pausar" : "Iniciar"}
            </button>
            <button type="button" class="small" title="Zerar cronômetro" onclick="MaestriWorkouts.resetSessionTimer()">↺</button>
          </div>
        </div>

        <div>
          <div class="m-xs m-hud-label" style="text-transform:uppercase">Descanso Regressivo</div>
          <div class="m-row" style="margin-top:2px;gap:4px">
            <span class="m-rest-display ${restSec === 0 ? "done" : ""}" id="wkRestTimer">
              ${restSec > 0 ? fmt.duration(restSec) : "Pronto"}
            </span>
            ${restSec > 0 ? `
              <button type="button" class="small" onclick="MaestriWorkouts.adjustRestTimer(-15)">-15s</button>
              <button type="button" class="small" onclick="MaestriWorkouts.adjustRestTimer(15)">+15s</button>
              <button type="button" class="small danger" onclick="MaestriWorkouts.stopRestTimer()">✕</button>
            ` : `
              <button type="button" class="small" onclick="MaestriWorkouts.startRestTimer(60)">60s</button>
              <button type="button" class="small" onclick="MaestriWorkouts.startRestTimer(90)">90s</button>
              <button type="button" class="small m-rest-presets-extra" onclick="MaestriWorkouts.startRestTimer(120)">120s</button>
              <button type="button" class="small m-rest-presets-extra" onclick="MaestriWorkouts.startRestTimer(150)">150s</button>
            `}
          </div>
        </div>

        <div class="m-hud-progress">
          <div class="m-hud-progress-bar-wrap">
            <div class="m-row-between m-xs">
              <span class="m-hud-label" style="text-transform:uppercase">Progresso</span>
              <strong class="m-num" id="wkHudProgressText">${stats.doneSets}/${stats.totalSets} (${stats.pct}%)</strong>
            </div>
            <div class="m-progress slim" style="margin-top:3px">
              <div class="m-progress-bar ok" style="width:${stats.pct}%"></div>
            </div>
          </div>
          <div class="m-row" style="gap:5px">
            <button type="button" class="small btn-ok" style="flex:1;justify-content:center" onclick="MaestriWorkouts.saveStrengthSession()">
              Finalizar${stats.doneSets > 0 ? ` (${stats.doneSets})` : ""}
            </button>
            ${isWorkoutActiveInProgress() ? `<button type="button" class="small danger" title="Descartar rascunho em andamento" onclick="MaestriWorkouts.discardDraft()">✕</button>` : ""}
          </div>
        </div>
      </div>

      <!-- Template & Adicionar Exercício -->
      <div class="m-card">
        <div class="form-grid" style="grid-template-columns:repeat(auto-fit,minmax(210px,1fr))">
          <div class="field">
            <label>Template (${st.templates.length} disponíveis)</label>
            <select onchange="MaestriWorkouts.applyTemplate(this.value)">
              <option value="">Personalizado / Montado pelo Quíron</option>
              ${st.templates.map((t) => `
                <option value="${esc(t.id)}" ${st.selectedTemplateId === t.id ? "selected" : ""}>
                  ${esc(t.name)}${t.estimated_duration_min ? ` (~${t.estimated_duration_min}m)` : ""}
                </option>
              `).join("")}
            </select>
          </div>
          <div class="field">
            <label>Título da Sessão</label>
            <input type="text" id="wkCalTitle" value="${esc(st.sessionTitle)}" placeholder="Ex.: Superiores Completo c/ Bands"
              oninput="MaestriWorkouts.setSessionField('sessionTitle', this.value)" />
          </div>
          <div class="field">
            <label>Adicionar Exercício (73 na base)</label>
            <div class="m-row" style="flex-wrap:nowrap">
              <select id="wkAddExSelect" style="flex:1">
                ${st.exercises.map((e) => `<option value="${esc(e.id)}">[Nv${e.level || 1}] ${esc(e.name)}</option>`).join("")}
              </select>
              <button type="button" class="small primary" onclick="MaestriWorkouts.addExerciseBlock()">+ Add</button>
            </div>
          </div>
        </div>

        ${st.liveRationale ? `
          <div class="m-alert m-alert-info" style="margin-top:10px">
            <div><strong>🏹 Racional Quíron AI:</strong> ${esc(st.liveRationale)}</div>
          </div>
        ` : ""}

        ${anyAlert ? `
          <div class="m-alert m-alert-danger" style="margin-top:10px">
            <div><strong>⚠️ Alerta Técnico (P ≥ 9 e E ≤ 6):</strong> Sobrecarga com perda técnica detectada. Reduza carga/use Band de assistência para restaurar E ≥ 8.</div>
          </div>
        ` : ""}
      </div>

      <!-- Blocos de Exercícios (Bands + Carga Efetiva + Ghost + Swap IA) -->
      <div class="m-stack">
        ${st.blocks.length ? st.blocks.map((blk, bIdx) => renderExerciseBlock(blk, bIdx, bands)).join("")
          : `<div class="m-card m-muted">Selecione um template, clique em "⚡ Adaptar Treino Hoje" ou adicione exercícios acima.</div>`}
      </div>

      <div class="m-card">
        <div class="field">
          <label>Notas da Sessão (sensação articular, fadiga, ajustes de band)</label>
          <textarea class="m-textarea" placeholder="Ex.: Ombro esquerdo ok com aquecimento; Pull-up quase fechando 4x10 E>=8..."
            oninput="MaestriWorkouts.setSessionField('sessionNotes', this.value)">${esc(st.sessionNotes)}</textarea>
        </div>
        <div class="m-row-between" style="margin-top:12px">
          <span class="m-xs">Mastery Gate: 2 sessões consecutivas no critério com E ≥ 8 → Dominado + desbloqueia próxima skill da árvore.</span>
          <button type="button" class="primary" onclick="MaestriWorkouts.saveStrengthSession()">💾 Finalizar &amp; Salvar Sessão</button>
        </div>
      </div>
    `;
  }

  function renderExerciseBlock(blk, bIdx, bands) {
    const { esc, fmt } = MaestriAPI;
    const isTime = blk.metric_type === "tempo_seg";
    const unitLbl = isTime ? "seg" : "reps";
    const targetRange = (blk.target_min && blk.target_max)
      ? `${blk.sets.length}×${blk.target_min === blk.target_max ? blk.target_max : `${blk.target_min}–${blk.target_max}`}${isTime ? "s" : ""}`
      : "";

    const ghostText = (blk.ghost && blk.ghost.length)
      ? blk.ghost.map((g, idx) => {
          const val = g.reps_or_sec ?? g.reps ?? 0;
          const bTag = (g.band_mode && g.band_mode !== "nenhum")
            ? ` [${g.band_mode === "assistencia" ? "Assist" : "Resist"}${g.band_id ? `:${g.band_id.replace("band_", "")}` : ""}]`
            : "";
          const eff = g.effective_load_kg ? ` ~${fmt.num(g.effective_load_kg, 0)}kg` : "";
          return `S${idx + 1}: ${val}${isTime ? "s" : "r"}${bTag}${eff} (P${g.rpe_p}/E${g.exec_e})`;
        }).join("  •  ")
      : "Sem sessão anterior (1ª referência)";

    const doneInBlock = (blk.sets || []).filter((s) => s.completed).length;
    const allDone = (blk.sets || []).length > 0 && doneInBlock === blk.sets.length;

    return `
      <div class="m-exercise-block ${allDone ? "is-all-done" : ""}">
        <div class="m-row-between">
          <div class="m-row" style="gap:6px">
            <span class="m-lvl-pill l${blk.level || 1}">Nv ${blk.level || 1}</span>
            <strong>${esc(blk.exercise_name)}</strong>
            <span class="m-badge ${allDone ? "ok" : doneInBlock > 0 ? "info" : ""}">${allDone ? "✓ Concluído" : `${doneInBlock}/${blk.sets.length} feitas`}</span>
            ${targetRange ? `<span class="m-badge info">${esc(targetRange)} • P${blk.target_p || 8} / E≥${blk.target_e || 8}</span>` : ""}
            ${blk.tempo && blk.tempo !== "0-0-0-0" ? `<span class="m-badge">Tempo ${esc(blk.tempo)}</span>` : ""}
          </div>
          <div class="m-row" style="gap:5px">
            <button type="button" class="small" title="Timer de descanso do exercício" onclick="MaestriWorkouts.startRestTimer(${blk.rest_sec || 90})">⏱ ${blk.rest_sec || 90}s</button>
            <button type="button" class="small btn-ai" title="Substituir exercício em tempo real com Quíron AI" onclick="MaestriWorkouts.openSwapModal(${bIdx})">Trocar</button>
            <button type="button" class="small" onclick="MaestriWorkouts.addSet(${bIdx})">+ Série</button>
            <button type="button" class="small danger" title="Remover exercício" onclick="MaestriWorkouts.removeBlock(${bIdx})">✕</button>
          </div>
        </div>

        ${blk.cues || blk.mastery_criteria ? `
          <div class="m-xs" style="margin-top:5px;color:var(--text-soft)">
            ${blk.cues ? `${esc(blk.cues)}` : ""}
            ${blk.mastery_criteria ? ` <span class="m-badge ok" style="margin-left:4px">Gate: ${esc(blk.mastery_criteria)}</span>` : ""}
          </div>
        ` : ""}

        <div class="m-ghost-box"><strong>Última sessão:</strong> ${esc(ghostText)}</div>

        <div class="m-set-row-v2" style="border-bottom:1px solid var(--border);padding-bottom:4px;font-size:0.68rem;color:var(--muted);text-transform:uppercase;font-weight:700">
          <span>Feito</span>
          <span>#</span>
          <span>${unitLbl}</span>
          <span class="m-set-hide-sm">Modo Band</span>
          <span class="m-set-hide-sm">Band</span>
          <span class="m-set-hide-sm">Extra kg</span>
          <span>P (1–10)</span>
          <span>E (1–10)</span>
          <span class="m-set-hide-sm">Efetivo</span>
          <span>Zona</span>
          <span></span>
        </div>

        ${blk.sets.map((s, sIdx) => {
          const zone = classifySetZone(s.rpe_p, s.exec_e);
          const zm = ZONE_META[zone] || ZONE_META.controle;
          const effKg = computeEffectiveLoad(s.band_mode, s.band_id, s.extra_load_kg);
          const bandObj = findBand(s.band_id);
          const isDone = Boolean(s.completed);
          const restHint = s.actual_rest_sec ? `Descanso real: ${fmt.duration(s.actual_rest_sec)}` : "Marcar série concluída (inicia descanso automático)";
          return `
            <div class="m-set-row-v2 zone-${zone} ${isDone ? "is-completed" : ""}">
              <button type="button" class="m-set-check-btn ${isDone ? "done" : ""}" title="${esc(restHint)}"
                onclick="MaestriWorkouts.toggleSetCompleted(${bIdx},${sIdx})">${isDone ? "✓" : ""}</button>
              <span class="m-xs mono" title="${s.actual_rest_sec ? `Descanso ${fmt.duration(s.actual_rest_sec)}` : ""}">#${sIdx + 1}</span>
              <input type="number" min="0" max="600" value="${s.reps_or_sec}" title="${unitLbl}"
                onchange="MaestriWorkouts.updateSet(${bIdx},${sIdx},'reps_or_sec',Number(this.value))" />
              <select class="m-set-hide-sm" onchange="MaestriWorkouts.updateSet(${bIdx},${sIdx},'band_mode',this.value)">
                <option value="nenhum" ${s.band_mode === "nenhum" ? "selected" : ""}>Livre</option>
                <option value="assistencia" ${s.band_mode === "assistencia" ? "selected" : ""}>Assist. (-)</option>
                <option value="resistencia" ${s.band_mode === "resistencia" ? "selected" : ""}>Resist. (+)</option>
              </select>
              <select class="m-set-hide-sm" ${s.band_mode === "nenhum" ? "disabled" : ""} onchange="MaestriWorkouts.updateSet(${bIdx},${sIdx},'band_id',this.value)">
                <option value="">Sem band</option>
                ${bands.map((b) => `
                  <option value="${esc(b.id)}" ${s.band_id === b.id ? "selected" : ""}>
                    ${esc(b.name)} (${b.band_tension_min_kg}-${b.band_tension_max_kg}kg)${!b.available ? " [indisp]" : ""}
                  </option>
                `).join("")}
              </select>
              <input class="m-set-hide-sm" type="number" step="0.5" min="0" max="150" value="${s.extra_load_kg}" title="Carga extra (kg)"
                onchange="MaestriWorkouts.updateSet(${bIdx},${sIdx},'extra_load_kg',Number(this.value))" />
              <input type="number" step="0.5" min="1" max="10" value="${s.rpe_p}" title="Esforço P (RPE)"
                onchange="MaestriWorkouts.updateSet(${bIdx},${sIdx},'rpe_p',Number(this.value))" />
              <input type="number" step="0.5" min="1" max="10" value="${s.exec_e}" title="Execução E"
                onchange="MaestriWorkouts.updateSet(${bIdx},${sIdx},'exec_e',Number(this.value))" />
              <span class="m-set-hide-sm m-xs m-num" style="display:inline-flex;align-items:center;gap:4px">
                ${bandObj && s.band_mode !== "nenhum" && bandObj.band_color ? `<span class="m-band-dot" style="background:${esc(bandObj.band_color)}"></span>` : ""}
                <strong>${fmt.num(effKg, 1)}kg</strong>
              </span>
              <span class="m-zone-pill ${zm.cls}">${isDone && s.actual_rest_sec ? `${zm.label} · ${fmt.duration(s.actual_rest_sec)}` : zm.label}</span>
              <button type="button" class="small danger" title="Remover série" onclick="MaestriWorkouts.removeSet(${bIdx},${sIdx})">✕</button>
            </div>
          `;
        }).join("")}
      </div>
    `;
  }

  function renderRunningForm() {
    const { esc, aiBtnAttrs, renderAiResultHtml } = MaestriAPI;
    const paceDec = st.runDist > 0 && st.runDur > 0 ? st.runDur / st.runDist : null;
    const paceStr = paceDec ? `${Math.floor(paceDec)}:${String(Math.round((paceDec % 1) * 60)).padStart(2, "0")} /km` : "--";

    return `
      <div class="m-card">
        <div class="m-card-head">
          <h2>🏃 Registrar Corrida (Meta 5 km • Cardio Log)</h2>
          <span class="m-badge info" id="wkPacePreview">Pace automático: ${paceStr}</span>
        </div>

        <div class="form-grid" style="grid-template-columns:repeat(auto-fit,minmax(160px,1fr))">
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
          <div class="field">
            <label>Superfície</label>
            <select onchange="MaestriWorkouts.updateRunField('runSurface', this.value)">
              ${["asfalto", "orla", "esteira", "trilha", "pista"].map((sf) => `<option value="${sf}" ${st.runSurface === sf ? "selected" : ""}>${sf}</option>`).join("")}
            </select>
          </div>
        </div>

        <div style="margin-top:12px;padding:11px 13px;border-radius:10px;background:rgba(212,163,89,0.06);border:1px solid rgba(212,163,89,0.26)">
          <div class="m-row-between">
            <label class="m-row" style="cursor:pointer">
              <input type="checkbox" ${st.runRain ? "checked" : ""} style="width:17px;height:17px;accent-color:var(--accent)"
                onchange="MaestriWorkouts.updateRunField('runRain', this.checked)" />
              <strong>🌧️ Chuva / Reagendamento (preserva streak semanal)</strong>
            </label>
            <div class="m-row" style="gap:6px">
              <button type="button" class="small" onclick="MaestriWorkouts.startTemplateNow('tpl_rainy_cardio')">🌧️ Abrir Plano B Indoor</button>
              <button type="button" class="small btn-ai" ${aiBtnAttrs("Reagendar 5km IA")} onclick="MaestriWorkouts.runAiRainReschedule()">
                ✨ IA Reagendar 5km
              </button>
            </div>
          </div>
          ${st.runRain ? `
            <div class="field" style="margin-top:10px">
              <label>Nota do Reagendamento</label>
              <input type="text" value="${esc(st.runRainNote)}" oninput="MaestriWorkouts.updateRunField('runRainNote', this.value)" placeholder="Ex.: Chuva forte — substituído por Circuito Indoor c/ Bands" />
            </div>
          ` : ""}
        </div>

        ${st.aiRainResult ? `<div style="margin-top:12px">${renderAiResultHtml("Reagendamento Inteligente 5km (Quíron AI)", st.aiRainResult)}</div>` : ""}

        <div class="field" style="margin-top:12px">
          <label>Notas da Corrida</label>
          <textarea class="m-textarea" oninput="MaestriWorkouts.updateRunField('runNotes', this.value)" placeholder="Percurso, respiração, canelite...">${esc(st.runNotes)}</textarea>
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
          <h2>⚽ Registrar Futebol (Cardio Log)</h2>
          <span class="m-xs">Computa desgaste de pernas e frequência semanal</span>
        </div>
        <div class="form-grid" style="grid-template-columns:repeat(auto-fit,minmax(160px,1fr))">
          <div class="field">
            <label>Duração (minutos)</label>
            <input type="number" step="5" min="5" value="${st.futDur}" oninput="MaestriWorkouts.setSessionField('futDur', Number(this.value))" />
          </div>
          <div class="field">
            <label>Intensidade P (RPE 1–10)</label>
            <input type="number" step="0.5" min="1" max="10" value="${st.futP}" oninput="MaestriWorkouts.setSessionField('futP', Number(this.value))" />
          </div>
          <div class="field">
            <label>Superfície</label>
            <select onchange="MaestriWorkouts.setSessionField('futSurface', this.value)">
              ${["society", "campo", "futsal", "areia"].map((sf) => `<option value="${sf}" ${st.futSurface === sf ? "selected" : ""}>${sf}</option>`).join("")}
            </select>
          </div>
          <div class="field full">
            <label>Notas</label>
            <textarea class="m-textarea" oninput="MaestriWorkouts.setSessionField('futNotes', this.value)" placeholder="Ritmo, sprints, desgaste posterior de coxa...">${esc(st.futNotes)}</textarea>
          </div>
        </div>
        <div class="m-row" style="justify-content:flex-end;margin-top:12px">
          <button type="button" class="primary" onclick="MaestriWorkouts.saveFootballSession()">💾 Salvar Futebol</button>
        </div>
      </div>
    `;
  }

  /* ---------- SUB-ABA 2: SKILL TREES (7 ÁRVORES • 73 EXERCÍCIOS) ---------- */

  function buildTreeLayers(exercises) {
    const byId = new Map(exercises.map((e) => [e.id, e]));
    const inTreeEdges = [];
    const connectedIds = new Set();

    for (const e of exercises) {
      if (e.prev_exercise_id && byId.has(e.prev_exercise_id)) {
        inTreeEdges.push({ from: e.prev_exercise_id, to: e.id });
        connectedIds.add(e.prev_exercise_id);
        connectedIds.add(e.id);
      } else if (e.next_exercise_id && byId.has(e.next_exercise_id)) {
        const dup = inTreeEdges.some((ed) => ed.from === e.id && ed.to === e.next_exercise_id);
        if (!dup) {
          inTreeEdges.push({ from: e.id, to: e.next_exercise_id });
          connectedIds.add(e.id);
          connectedIds.add(e.next_exercise_id);
        }
      }
    }
    // Também inclui arestas next_exercise_id que apontam para nós cujo prev aponta para outro pai (ramificações múltiplas)
    for (const e of exercises) {
      if (e.next_exercise_id && byId.has(e.next_exercise_id)) {
        const exists = inTreeEdges.some((ed) => ed.from === e.id && ed.to === e.next_exercise_id);
        if (!exists) {
          inTreeEdges.push({ from: e.id, to: e.next_exercise_id });
          connectedIds.add(e.id);
          connectedIds.add(e.next_exercise_id);
        }
      }
    }

    const mainNodes = exercises.filter((e) => connectedIds.has(e.id));
    const accessories = exercises.filter((e) => !connectedIds.has(e.id));

    // Calcula profundidade topológica (ou nível se não houver pai) para organizar camadas sem colisão
    const parentsOf = new Map();
    const childrenOf = new Map();
    for (const ed of inTreeEdges) {
      if (!parentsOf.has(ed.to)) parentsOf.set(ed.to, []);
      parentsOf.get(ed.to).push(ed.from);
      if (!childrenOf.has(ed.from)) childrenOf.set(ed.from, []);
      childrenOf.get(ed.from).push(ed.to);
    }

    const depthMap = new Map();
    const roots = mainNodes.filter((n) => !(parentsOf.get(n.id) || []).length);
    const queue = roots.map((r) => ({ id: r.id, depth: 0 }));
    for (const r of roots) depthMap.set(r.id, 0);

    let guard = 0;
    while (queue.length && guard < 400) {
      guard += 1;
      const cur = queue.shift();
      for (const ch of (childrenOf.get(cur.id) || [])) {
        const nextD = cur.depth + 1;
        if (!depthMap.has(ch) || nextD > depthMap.get(ch)) {
          depthMap.set(ch, nextD);
          queue.push({ id: ch, depth: nextD });
        }
      }
    }

    // Fallback para nós desconectados em ciclos
    for (const n of mainNodes) {
      if (!depthMap.has(n.id)) depthMap.set(n.id, Math.max(0, (n.level || 1) - 1));
    }

    const maxDepth = mainNodes.reduce((m, n) => Math.max(m, depthMap.get(n.id) || 0), 0);
    const layers = [];
    for (let d = 0; d <= maxDepth; d++) {
      const row = mainNodes.filter((n) => depthMap.get(n.id) === d);
      if (row.length) {
        row.sort((a, b) => (a.level || 1) - (b.level || 1) || String(a.name).localeCompare(String(b.name)));
        layers.push({ depth: d, nodes: row });
      }
    }

    return { layers, edges: inTreeEdges, accessories, byId };
  }

  function renderVisualSkillNode(e, treeId) {
    const { esc, fmt } = MaestriAPI;
    const status = e.status || "desbloqueado";
    const statusIcon = status === "dominado" ? "🏆" : (status === "em_progresso" ? "⚡" : (status === "bloqueado_meta_futura" ? "🔒" : "🔓"));
    const best = e.best_set;
    const unit = e.metric_type === "tempo_seg" ? "s" : "r";
    const hasBand = e.band_usage && e.band_usage !== "nenhum";

    return `
      <div class="m-st-node st-${esc(status)}" data-st-tree="${esc(treeId)}" data-st-node="${esc(e.id)}"
        onclick="MaestriWorkouts.openSkillNodeModal('${esc(e.id)}')">
        <div class="m-st-node-top">
          <span class="m-lvl-pill l${e.level || 1}">Nv ${e.level || 1}</span>
          <span class="m-st-status-ico" title="${esc((STATUS_META[status] || STATUS_META.desbloqueado).label)}">${statusIcon}</span>
        </div>
        <div class="m-st-node-name">${esc(e.name)}</div>
        <div class="m-st-node-meta">
          ${e.mastery_criteria ? `<span>🎯 ${esc(e.mastery_criteria)}</span>` : ""}
          ${hasBand ? `<span class="m-st-band-tag">🎗️ ${esc(e.band_usage)}</span>` : ""}
        </div>
        ${best ? `
          <div class="m-st-node-pr">
            PR <strong>${best.reps_or_sec ?? best.reps ?? 0}${unit}</strong>${e.avg_e ? ` • E ${fmt.num(e.avg_e, 1)}` : ""}
          </div>
        ` : ""}
        <div class="m-st-node-actions">
          <button type="button" class="small primary" title="Iniciar exercício agora"
            onclick="event.stopPropagation(); MaestriWorkouts.trainExerciseNow('${esc(e.id)}')">▶ Treinar</button>
          <button type="button" class="small btn-ai" title="Gerar Roadmap 4 Semanas com Quíron AI"
            onclick="event.stopPropagation(); MaestriWorkouts.runSkillRoadmap('${esc(e.id)}', '${esc(e.name)}')">🗺️</button>
        </div>
      </div>
    `;
  }

  function renderVisualTreeBlock(t, filteredIds) {
    const { esc } = MaestriAPI;
    const allEx = t.exercises || [];
    const { layers, edges, accessories } = buildTreeLayers(allEx);
    const hasFilter = filteredIds !== null;

    // Se todos os nós da árvore foram filtrados fora, oculta a árvore
    if (hasFilter && !allEx.some((e) => filteredIds.has(e.id))) return "";

    const edgesAttr = esc(JSON.stringify(edges));
    const treeId = t.tree_id;

    return `
      <div class="m-card m-st-card">
        <div class="m-card-head">
          <div>
            <h3>🌳 ${esc(t.label || TREE_LABELS[treeId] || treeId)}</h3>
            <div class="m-xs">Clique em qualquer nó para ver dicas técnicas, mudar status ou gerar Roadmap 4 semanas</div>
          </div>
          <div class="m-row" style="gap:6px">
            <span class="m-badge ok">🏆 ${t.mastered || 0} / ${t.total || 0} dominados</span>
            <span class="m-badge info">🔓 ${t.unlocked || 0} liberados</span>
          </div>
        </div>

        ${layers.length ? `
          <div class="m-st-scroll">
            <div class="m-st-canvas" data-st-canvas="${esc(treeId)}" data-st-edges="${edgesAttr}">
              <svg class="m-st-svg" aria-hidden="true"></svg>
              ${layers.map((layer) => `
                <div class="m-st-tier">
                  <div class="m-st-tier-tag">Etapa ${layer.depth + 1}</div>
                  <div class="m-st-tier-nodes">
                    ${layer.nodes.map((e) => {
                      const dimmed = hasFilter && !filteredIds.has(e.id);
                      return `<div class="${dimmed ? "m-st-dimmed" : ""}">${renderVisualSkillNode(e, treeId)}</div>`;
                    }).join("")}
                  </div>
                </div>
              `).join("")}
            </div>
          </div>
        ` : ""}

        ${accessories.length ? `
          <div class="m-st-accessories">
            <div class="m-xs" style="font-weight:700;text-transform:uppercase;margin-bottom:8px;color:var(--muted)">
              ⚡ Complementos &amp; Acessórios desta Árvore (${accessories.length})
            </div>
            <div class="m-st-acc-grid">
              ${accessories.filter((e) => !hasFilter || filteredIds.has(e.id)).map((e) => renderVisualSkillNode(e, treeId)).join("")}
            </div>
          </div>
        ` : ""}
      </div>
    `;
  }

  function drawAllSkillTreeConnectors() {
    const canvases = document.querySelectorAll(".m-st-canvas[data-st-canvas]");
    canvases.forEach((canvas) => {
      const svg = canvas.querySelector(".m-st-svg");
      if (!svg) return;
      let edges = [];
      try { edges = JSON.parse(canvas.getAttribute("data-st-edges") || "[]"); } catch (_) { edges = []; }
      const cRect = canvas.getBoundingClientRect();
      const w = Math.max(canvas.scrollWidth, cRect.width);
      const h = Math.max(canvas.scrollHeight, cRect.height);
      svg.setAttribute("width", String(w));
      svg.setAttribute("height", String(h));
      svg.setAttribute("viewBox", `0 0 ${w} ${h}`);

      const paths = [];
      for (const ed of edges) {
        const fromEl = canvas.querySelector(`[data-st-node="${CSS.escape(ed.from)}"]`);
        const toEl = canvas.querySelector(`[data-st-node="${CSS.escape(ed.to)}"]`);
        if (!fromEl || !toEl) continue;

        const r1 = fromEl.getBoundingClientRect();
        const r2 = toEl.getBoundingClientRect();
        const x1 = (r1.left - cRect.left) + r1.width / 2;
        const y1 = (r1.bottom - cRect.top);
        const x2 = (r2.left - cRect.left) + r2.width / 2;
        const y2 = (r2.top - cRect.top);

        const dy = Math.max(24, Math.abs(y2 - y1) * 0.55);
        const d = `M ${x1.toFixed(1)} ${y1.toFixed(1)} C ${x1.toFixed(1)} ${(y1 + dy).toFixed(1)}, ${x2.toFixed(1)} ${(y2 - dy).toFixed(1)}, ${x2.toFixed(1)} ${y2.toFixed(1)}`;

        const fromMastered = fromEl.classList.contains("st-dominado");
        const toLocked = toEl.classList.contains("st-bloqueado_meta_futura");
        let stroke = "rgba(212, 163, 89, 0.62)";
        let dash = "";
        let width = "2.2";
        if (fromMastered && !toLocked) {
          stroke = "#4ea378";
          width = "2.8";
        } else if (toLocked) {
          stroke = "rgba(154, 163, 178, 0.30)";
          dash = 'stroke-dasharray="5 5"';
          width = "1.8";
        }

        paths.push(`<path d="${d}" fill="none" stroke="${stroke}" stroke-width="${width}" ${dash} stroke-linecap="round" />`);
        paths.push(`<circle cx="${x1.toFixed(1)}" cy="${y1.toFixed(1)}" r="3.5" fill="${stroke}" />`);
        paths.push(`<circle cx="${x2.toFixed(1)}" cy="${y2.toFixed(1)}" r="4" fill="${stroke}" />`);
      }
      svg.innerHTML = paths.join("");
    });
  }

  function openSkillNodeModal(exId) {
    const { esc, fmt, openModal } = MaestriAPI;
    let node = null;
    for (const t of (st.skillTrees || [])) {
      const found = (t.exercises || []).find((e) => e.id === exId);
      if (found) { node = found; break; }
    }
    if (!node) node = st.exercises.find((e) => e.id === exId);
    if (!node) return;

    const status = node.status || "desbloqueado";
    const best = node.best_set;
    const unit = node.metric_type === "tempo_seg" ? "s" : " reps";
    const prevEx = node.prev_exercise_id ? st.exercises.find((e) => e.id === node.prev_exercise_id) : null;
    const nextEx = node.next_exercise_id ? st.exercises.find((e) => e.id === node.next_exercise_id) : null;

    openModal({
      title: `${node.name} (Nível ${node.level || 1})`,
      html: `
        <div class="m-stack">
          <div class="m-row-between">
            <div class="m-row" style="gap:6px">
              <span class="m-lvl-pill l${node.level || 1}">Nv ${node.level || 1}</span>
              <span class="m-badge info">${esc(node.metric_type === "tempo_seg" ? "Isometria (seg)" : "Repetições")}</span>
              ${node.default_tempo ? `<span class="m-badge">Cadência ${esc(node.default_tempo)}</span>` : ""}
            </div>
            <select id="stNodeStatusSel" class="inline-select">
              ${Object.entries(STATUS_META).map(([k, v]) =>
                `<option value="${k}" ${status === k ? "selected" : ""}>${v.label}</option>`
              ).join("")}
            </select>
          </div>

          ${node.mastery_criteria ? `
            <div class="m-card-tight">
              <div class="m-xs" style="text-transform:uppercase;font-weight:700;color:var(--accent)">Critério para Dominar (2 sessões consecutivas)</div>
              <div style="font-size:0.95rem;font-weight:700;margin-top:3px">${esc(node.mastery_criteria)}</div>
            </div>
          ` : ""}

          ${node.maestri_cues ? `
            <div class="m-card-tight">
              <div class="m-xs" style="text-transform:uppercase;font-weight:700;color:#86efac">✓ Dicas Técnicas</div>
              <div style="font-size:0.86rem;margin-top:4px;line-height:1.45">${esc(node.maestri_cues)}</div>
            </div>
          ` : ""}

          <div class="m-grid-2">
            <div class="m-card-tight">
              <div class="m-xs">Band &amp; Ancoragem</div>
              <div style="font-weight:600;margin-top:2px">${esc(node.band_usage || "nenhum")} • ${esc(node.band_anchor || "nenhum")}</div>
            </div>
            <div class="m-card-tight">
              <div class="m-xs">Melhor Registro (PR)</div>
              <div style="font-weight:600;margin-top:2px">
                ${best ? `${best.reps_or_sec ?? best.reps ?? 0}${unit} • Média E ${fmt.num(node.avg_e, 1)} / P ${fmt.num(node.avg_p, 1)}` : "Ainda sem registro"}
              </div>
            </div>
          </div>

          <div class="m-row-between m-xs" style="padding:4px 2px">
            <span>⬅ Regressão: <strong>${prevEx ? esc(prevEx.name) : "Base da árvore"}</strong></span>
            <span>Próximo: <strong>${nextEx ? esc(nextEx.name) : "Topo Elite 🏆"}</strong> ➡</span>
          </div>

          <div class="m-row" style="gap:8px;margin-top:4px">
            <button type="button" class="primary" style="flex:1;justify-content:center" id="stNodeTrainBtn">▶ Treinar Agora</button>
            <button type="button" class="btn-ai" style="flex:1;justify-content:center" id="stNodeRoadBtn">🗺️ Roadmap 4 Semanas (Quíron AI)</button>
          </div>
        </div>
      `,
      onMount(body, close) {
        body.querySelector("#stNodeStatusSel").addEventListener("change", async (ev) => {
          await changeExerciseStatus(node.id, ev.target.value);
        });
        body.querySelector("#stNodeTrainBtn").addEventListener("click", () => {
          close();
          trainExerciseNow(node.id);
        });
        body.querySelector("#stNodeRoadBtn").addEventListener("click", () => {
          close();
          runSkillRoadmap(node.id, node.name);
        });
      },
    });
  }

  function setTreeViewMode(mode) {
    st.treeViewMode = mode === "list" ? "list" : "visual";
    render();
  }

  function renderSkillTreesTab() {
    const { esc, fmt, renderAiResultHtml } = MaestriAPI;
    const trees = st.skillTrees || [];
    const activeTrees = st.activeTreeId === "all" ? trees : trees.filter((t) => t.tree_id === st.activeTreeId);
    const q = st.treeSearch.trim().toLowerCase();
    const hasFilter = Boolean(q || st.treeStatusFilter);
    const filteredIds = hasFilter ? new Set() : null;
    if (hasFilter) {
      for (const t of activeTrees) {
        for (const e of (t.exercises || [])) {
          if (st.treeStatusFilter && e.status !== st.treeStatusFilter) continue;
          if (q && !String(e.name || "").toLowerCase().includes(q) && !String(e.id || "").toLowerCase().includes(q)) continue;
          filteredIds.add(e.id);
        }
      }
    }

    return `
      <!-- Resumo & Seletor de Árvores -->
      <div class="m-card">
        <div class="m-card-head">
          <div>
            <h2>🌳 Árvores de Progressão Calistênica (${trees.length} Árvores)</h2>
            <div class="m-muted">Desbloqueio automático: 2 sessões consecutivas atingindo o critério com E ≥ 8 liberam o próximo nó da árvore.</div>
          </div>
          <div class="m-row" style="gap:6px">
            <button type="button" class="small ${st.treeViewMode === "visual" ? "primary" : ""}" onclick="MaestriWorkouts.setTreeViewMode('visual')">🌳 Árvore Visual</button>
            <button type="button" class="small ${st.treeViewMode === "list" ? "primary" : ""}" onclick="MaestriWorkouts.setTreeViewMode('list')">📋 Lista</button>
            <button type="button" class="small ${st.activeTreeId === "all" ? "primary" : ""}" onclick="MaestriWorkouts.selectTree('all')">Ver Todas</button>
          </div>
        </div>

        <div class="m-tree-summary-grid">
          ${trees.map((t) => {
            const pct = t.total > 0 ? Math.round(((t.mastered || 0) / t.total) * 100) : 0;
            return `
              <button type="button" class="m-tree-tab-card ${st.activeTreeId === t.tree_id ? "active" : ""}" onclick="MaestriWorkouts.selectTree('${esc(t.tree_id)}')">
                <strong style="font-size:0.84rem;color:var(--text)">${esc(t.label || TREE_LABELS[t.tree_id] || t.tree_id)}</strong>
                <div class="m-row-between m-xs" style="width:100%">
                  <span>🏆 ${t.mastered || 0}/${t.total || 0} dom.</span>
                  <span>🔓 ${t.unlocked || 0} lib.</span>
                </div>
                <div class="m-progress slim" style="width:100%">
                  <div class="m-progress-bar ok" style="width:${pct}%"></div>
                </div>
              </button>
            `;
          }).join("")}
        </div>

        <div class="m-filter-bar" style="margin-top:12px;margin-bottom:0">
          <input type="search" placeholder="Buscar skill ou exercício..." value="${esc(st.treeSearch)}"
            oninput="MaestriWorkouts.setTreeFilter('treeSearch', this.value)" />
          <select onchange="MaestriWorkouts.setTreeFilter('treeStatusFilter', this.value)">
            <option value="">Todos os Status</option>
            <option value="dominado" ${st.treeStatusFilter === "dominado" ? "selected" : ""}>🏆 Dominados</option>
            <option value="desbloqueado" ${st.treeStatusFilter === "desbloqueado" ? "selected" : ""}>🔓 Desbloqueados</option>
            <option value="em_progresso" ${st.treeStatusFilter === "em_progresso" ? "selected" : ""}>⚡ Em Progresso</option>
            <option value="bloqueado_meta_futura" ${st.treeStatusFilter === "bloqueado_meta_futura" ? "selected" : ""}>🔒 Metas Futuras (Nv 4–5)</option>
          </select>
        </div>
      </div>

      ${st.roadmapResult ? renderAiResultHtml(`Roadmap 4 Semanas — ${st.roadmapSkillName} (Quíron AI)`, st.roadmapResult) : ""}

      <!-- Legenda da Árvore -->
      ${st.treeViewMode === "visual" ? `
        <div class="m-row m-xs" style="gap:12px;padding:0 4px">
          <span><strong style="color:#4ea378">━━</strong> Caminho Dominado</span>
          <span><strong style="color:#d4a359">━━</strong> Liberado / Em Progresso</span>
          <span><strong style="color:#9aa3b2">╌╌</strong> Meta Futura (Bloqueada)</span>
        </div>
      ` : ""}

      <!-- Árvores Visuais ou Lista -->
      ${st.treeViewMode === "visual"
        ? activeTrees.map((t) => renderVisualTreeBlock(t, filteredIds)).join("")
        : activeTrees.map((t) => {
            const list = (t.exercises || []).filter((e) => !hasFilter || filteredIds.has(e.id));
            if (!list.length) return "";
            return `
              <div class="m-card">
                <div class="m-card-head">
                  <h3>${esc(t.label || TREE_LABELS[t.tree_id] || t.tree_id)} <span class="m-xs">(${list.length})</span></h3>
                  <span class="m-badge ok">🏆 ${t.mastered || 0} / ${t.total || 0} dominados</span>
                </div>
                <div class="m-tree-nodes">
                  ${list.map((e) => {
                    const status = e.status || "desbloqueado";
                    const best = e.best_set;
                    const unit = e.metric_type === "tempo_seg" ? "s" : "r";
                    return `
                      <div class="m-tree-node st-${esc(status)}">
                        <div>
                          <div class="m-row-between" style="margin-bottom:5px">
                            <span class="m-lvl-pill l${e.level || 1}">Nv ${e.level || 1}</span>
                            <select class="inline-select" style="font-size:0.71rem;padding:2px 6px" title="Alterar status manualmente"
                              onchange="MaestriWorkouts.changeExerciseStatus('${esc(e.id)}', this.value)">
                              ${Object.entries(STATUS_META).map(([k, v]) =>
                                `<option value="${k}" ${status === k ? "selected" : ""}>${v.label}</option>`
                              ).join("")}
                            </select>
                          </div>
                          <div style="font-weight:700;font-size:0.88rem">${esc(e.name)}</div>
                          <div class="m-xs" style="margin-top:3px">
                            ${e.mastery_criteria ? `🎯 Critério: <strong>${esc(e.mastery_criteria)}</strong>` : ""}
                            ${e.band_usage && e.band_usage !== "nenhum" ? ` • Band: ${esc(e.band_usage)}` : ""}
                          </div>
                          ${e.maestri_cues ? `<div class="m-xs" style="margin-top:3px;color:#cbd5e1">${esc(e.maestri_cues)}</div>` : ""}
                          ${best ? `
                            <div class="m-xs" style="margin-top:5px;color:var(--accent)">
                              PR: <strong>${best.reps_or_sec ?? best.reps ?? 0}${unit}</strong>
                              ${e.avg_e ? ` • Média E ${fmt.num(e.avg_e, 1)} / P ${fmt.num(e.avg_p, 1)}` : ""}
                            </div>
                          ` : ""}
                        </div>
                        <div class="m-row" style="gap:5px;margin-top:4px">
                          <button type="button" class="small primary" style="flex:1;justify-content:center" onclick="MaestriWorkouts.trainExerciseNow('${esc(e.id)}')">▶ Treinar</button>
                          <button type="button" class="small btn-ai" style="flex:1;justify-content:center" onclick="MaestriWorkouts.runSkillRoadmap('${esc(e.id)}', '${esc(e.name)}')">🗺️ Roadmap 4s</button>
                        </div>
                      </div>
                    `;
                  }).join("")}
                </div>
              </div>
            `;
          }).join("")
      }
    `;
  }

  /* ---------- SUB-ABA 3: HISTÓRICO, PRs & DEBRIEFING ---------- */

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
          <h2>📈 Evolução &amp; Maestria por Exercício</h2>
          <select class="inline-select" onchange="MaestriWorkouts.selectHistoryExercise(this.value)">
            ${st.exercises.map((e) => `<option value="${esc(e.id)}" ${st.selectedExId === e.id ? "selected" : ""}>[Nv${e.level || 1}] ${esc(e.name)}</option>`).join("")}
          </select>
        </div>

        <div class="m-grid-4" style="margin-bottom:12px">
          <div class="m-card-tight">
            <div class="m-xs" style="text-transform:uppercase">PR Reps / Seg</div>
            <div class="m-num" style="font-size:1.3rem;font-weight:700;color:var(--accent)">${pr.max_reps ?? pr.max_reps_or_sec ?? 0}</div>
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

      ${st.aiDebriefResult ? renderAiResultHtml("Debriefing Cirúrgico P/E (Quíron AI)", st.aiDebriefResult) : ""}

      <!-- Histórico de Sessões -->
      <div class="m-card">
        <div class="m-card-head">
          <h2>📋 Histórico de Sessões (${filteredSessions.length})</h2>
          <div class="chip-group">
            ${[["", "Todas"], ["calistenia", "Calistenia"], ["circuito_chuva", "Chuva"], ["mobilidade", "Mobilidade"], ["corrida", "Corrida"], ["futebol", "Futebol"]].map(([k, lbl]) => `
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
                <th>Duração / Peso</th>
                <th>P / E</th>
                <th>Status</th>
                <th>Ações</th>
              </tr>
            </thead>
            <tbody>
              ${filteredSessions.length ? filteredSessions.map((s) => {
                const detail = s.modality === "corrida"
                  ? `${s.distance_km ? `${fmt.num(s.distance_km, 2)} km` : "--"}${s.pace_label ? ` (${s.pace_label})` : ""}`
                  : `${fmt.num(s.duration_min, 0)} min${s.sets?.length ? ` • ${s.sets.length} séries` : ""}${s.completion_pct != null && s.planned_sets ? ` (${fmt.num(s.completion_pct, 0)}%)` : ""}${s.avg_rest_sec ? ` • desc. ${fmt.duration(s.avg_rest_sec)}` : ""}${s.bodyweight_kg ? ` • ${fmt.num(s.bodyweight_kg, 1)}kg` : ""}`;
                return `
                  <tr>
                    <td class="m-num">${fmt.date(s.session_date)}</td>
                    <td><span class="m-badge info">${esc(s.modality)}</span></td>
                    <td class="wrap">
                      <strong>${esc(s.title)}</strong>
                      ${s.notes ? `<div class="m-xs">${esc(s.notes)}</div>` : ""}
                      ${s.ai_debriefing ? `<div class="m-xs" style="color:var(--accent);margin-top:2px">Debriefing salvo</div>` : ""}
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
                        <button type="button" class="small" title="Editar sessão" onclick="MaestriWorkouts.openEditSessionModal(${s.id})">✎</button>
                        <button type="button" class="small btn-ai" title="Debriefing Cirúrgico IA" ${aiBtnAttrs("Debriefing Cirúrgico IA")} onclick="MaestriWorkouts.runAiDebrief(${s.id})">🔬</button>
                        <button type="button" class="small" title="Abrir no Quíron AI" onclick="MaestriWorkouts.discussSessionWithAi(${s.id})">💬</button>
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
            label: "Reps / Seg Totais",
            data: rows.map((r) => r.total_reps),
            borderColor: "#d4a359",
            backgroundColor: "rgba(212, 163, 89, 0.14)",
            fill: true,
            tension: 0.25,
            yAxisID: "y",
          },
          {
            label: "Média E (Execução)",
            data: rows.map((r) => r.avg_e),
            borderColor: "#4ea378",
            backgroundColor: "#4ea378",
            tension: 0.2,
            yAxisID: "y1",
          },
          {
            label: "Média P (RPE)",
            data: rows.map((r) => r.avg_p),
            borderColor: "#e09f3e",
            backgroundColor: "#e09f3e",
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
            title: { display: true, text: "Reps / Seg", color: "#d4a359" },
            ticks: { color: "#8b93a2" },
            grid: { color: "rgba(255,255,255,0.06)" },
          },
          y1: {
            position: "right",
            min: 1,
            max: 10,
            title: { display: true, text: "P / E (1–10)", color: "#4ea378" },
            ticks: { color: "#8b93a2" },
            grid: { drawOnChartArea: false },
          },
        },
      },
    });
  }

  /* ---------- SUB-ABA 4: TEMPLATES (8), EQUIPAMENTOS (9) & BASE CRUD ---------- */

  function renderCrudTab() {
    const { esc } = MaestriAPI;
    const q = st.crudExQuery.trim().toLowerCase();
    const filteredExs = st.exercises.filter((e) => {
      if (st.crudExPattern && e.pattern !== st.crudExPattern) return false;
      if (q && !String(e.name || "").toLowerCase().includes(q) && !String(e.id || "").toLowerCase().includes(q)) return false;
      return true;
    });
    const patterns = Array.from(new Set(st.exercises.map((e) => e.pattern).filter(Boolean))).sort();

    return `
      <!-- Inventário de Equipamentos & Bands -->
      <div class="m-card">
        <div class="m-card-head">
          <div>
            <h2>🎒 Inventário de Equipamentos &amp; Super Bands (${st.equipment.length})</h2>
            <div class="m-muted">Marque o que está disponível hoje — Quíron AI e o motor de Carga Efetiva respeitam suas bands ativas.</div>
          </div>
          <button type="button" class="small primary" onclick="MaestriWorkouts.openEquipmentModal()">+ Novo Equipamento</button>
        </div>
        <div class="m-equip-grid">
          ${st.equipment.map((eq) => {
            const avail = Boolean(eq.available);
            const isBand = eq.category === "band";
            return `
              <div class="m-equip-card ${avail ? "" : "unavailable"}">
                <div class="m-row-between">
                  <div class="m-row" style="gap:6px">
                    ${eq.band_color ? `<span class="m-band-dot" style="background:${esc(eq.band_color)}"></span>` : ""}
                    <strong style="font-size:0.86rem">${esc(eq.name)}</strong>
                  </div>
                  <label class="m-switch" title="Disponível para treinos">
                    <input type="checkbox" ${avail ? "checked" : ""} onchange="MaestriWorkouts.toggleEquipment('${esc(eq.id)}', this.checked)" />
                    <span class="m-switch-track"></span>
                  </label>
                </div>
                <div class="m-row-between m-xs">
                  <span>${esc(eq.category)}${isBand ? ` • ${eq.band_tension_min_kg}–${eq.band_tension_max_kg} kg` : ""}</span>
                  ${isBand ? `<button type="button" class="small" onclick="MaestriWorkouts.openEquipmentModal('${esc(eq.id)}')">✎</button>` : ""}
                </div>
              </div>
            `;
          }).join("")}
        </div>
      </div>

      <!-- Os 8 Templates Detalhados -->
      <div class="m-card">
        <div class="m-card-head">
          <h2>📋 Templates de Treino (${st.templates.length})</h2>
          <button type="button" class="small primary" onclick="MaestriWorkouts.openTemplateModal()">+ Novo Template</button>
        </div>
        <div class="m-grid-2">
          ${st.templates.map((t) => {
            const items = Array.isArray(t.items) && t.items.length
              ? t.items
              : (t.exercise_ids || []).map((id) => ({ exercise_id: id }));
            return `
              <div class="m-card-tight">
                <div class="m-row-between" style="margin-bottom:6px">
                  <div>
                    <strong>${esc(t.name)}</strong>
                    <div class="m-row" style="gap:5px;margin-top:3px">
                      <span class="m-badge info">${esc(t.modality || "calistenia")}</span>
                      ${t.goal_tag ? `<span class="m-badge purple">${esc(t.goal_tag)}</span>` : ""}
                      ${t.estimated_duration_min ? `<span class="m-badge">~${t.estimated_duration_min} min</span>` : ""}
                    </div>
                  </div>
                  <div class="m-row" style="gap:4px">
                    <button type="button" class="small primary" onclick="MaestriWorkouts.startTemplateNow('${esc(t.id)}')">▶ Iniciar</button>
                    <button type="button" class="small" onclick="MaestriWorkouts.openTemplateModal('${esc(t.id)}')">✎</button>
                    <button type="button" class="small danger" onclick="MaestriWorkouts.deleteTemplate('${esc(t.id)}')">🗑️</button>
                  </div>
                </div>
                <div class="m-xs" style="line-height:1.5">
                  ${items.map((it) => {
                    const ex = st.exercises.find((e) => e.id === it.exercise_id);
                    const nm = it.exercise_name || (ex ? ex.name : it.exercise_id);
                    const spec = it.sets ? ` (${it.sets}×${it.target_min || ""}${it.target_max && it.target_max !== it.target_min ? `–${it.target_max}` : ""})` : "";
                    return `${esc(nm)}${spec}`;
                  }).join(" • ") || "Sem exercícios"}
                </div>
              </div>
            `;
          }).join("")}
        </div>
      </div>

      <!-- Base Completa de Exercícios (CRUD) -->
      <div class="m-card">
        <div class="m-card-head">
          <h2>💪 Base de Exercícios (${filteredExs.length} de ${st.exercises.length})</h2>
          <button type="button" class="small primary" onclick="MaestriWorkouts.openExerciseModal()">+ Novo Exercício</button>
        </div>
        <div class="m-filter-bar">
          <input type="search" placeholder="Filtrar exercício..." value="${esc(st.crudExQuery)}" oninput="MaestriWorkouts.setCrudFilter('crudExQuery', this.value)" />
          <select onchange="MaestriWorkouts.setCrudFilter('crudExPattern', this.value)">
            <option value="">Todos os Padrões</option>
            ${patterns.map((p) => `<option value="${esc(p)}" ${st.crudExPattern === p ? "selected" : ""}>${esc(p)}</option>`).join("")}
          </select>
        </div>
        <div class="table-wrap">
          <table class="m-table-compact">
            <thead>
              <tr>
                <th>Nv</th>
                <th>Exercício</th>
                <th>Padrão / Árvore</th>
                <th>Band</th>
                <th>Critério Maestria</th>
                <th>Ações</th>
              </tr>
            </thead>
            <tbody>
              ${filteredExs.slice(0, 80).map((e) => `
                <tr>
                  <td><span class="m-lvl-pill l${e.level || 1}">Nv${e.level || 1}</span></td>
                  <td class="wrap"><strong>${esc(e.name)}</strong><div class="m-xs">${esc(e.muscle_group || "")}</div></td>
                  <td><span class="m-badge">${esc(e.pattern || e.modality)}</span></td>
                  <td class="m-xs">${esc(e.band_usage || "nenhum")}</td>
                  <td class="m-xs">${esc(e.mastery_criteria || `${e.default_sets}×${e.default_reps}`)}</td>
                  <td>
                    <div class="m-row" style="gap:4px;flex-wrap:nowrap">
                      <button type="button" class="small" onclick="MaestriWorkouts.openExerciseModal('${esc(e.id)}')">✎</button>
                      <button type="button" class="small danger" onclick="MaestriWorkouts.deleteExercise('${esc(e.id)}')">🗑️</button>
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

  /* ---------- TIMERS & MUTATIONS (PERSISTIDOS EM LOCALSTORAGE) ---------- */

  function toggleSessionTimer() {
    if (st.sessionTimerRunning) {
      st.sessionAccumulatedSec = getElapsedSec();
      st.sessionStartedAt = null;
      st.sessionTimerRunning = false;
    } else {
      st.sessionStartedAt = Date.now();
      st.sessionTimerRunning = true;
      ensureTicker();
    }
    st.sessionElapsedSec = getElapsedSec();
    saveDraft();
    render();
  }

  function resetSessionTimer(silent = false) {
    st.sessionTimerRunning = false;
    st.sessionStartedAt = null;
    st.sessionAccumulatedSec = 0;
    st.sessionElapsedSec = 0;
    if (!silent) {
      saveDraft();
      render();
    }
  }

  function startRestTimer(seconds) {
    const dur = Math.max(5, Number(seconds) || 90);
    st.restEndsAt = Date.now() + dur * 1000;
    st.restRemainingSec = dur;
    ensureTicker();
    saveDraft();
    render();
  }

  function adjustRestTimer(deltaSec) {
    const cur = getRestRemainingSec();
    const next = Math.max(0, cur + Number(deltaSec || 0));
    if (next <= 0) {
      stopRestTimer();
      return;
    }
    st.restEndsAt = Date.now() + next * 1000;
    st.restRemainingSec = next;
    ensureTicker();
    saveDraft();
    render();
  }

  function stopRestTimer(silent = false) {
    st.restEndsAt = null;
    st.restRemainingSec = 0;
    if (!silent) {
      saveDraft();
      render();
    }
  }

  function toggleSetCompleted(bIdx, sIdx) {
    const blk = st.blocks[bIdx];
    const s = blk && blk.sets[sIdx];
    if (!s) return;
    const now = Date.now();
    if (!s.completed) {
      s.completed = true;
      s.completed_at = new Date(now).toISOString();
      if (st.lastCompletedSetAt) {
        const diffSec = Math.round((now - st.lastCompletedSetAt) / 1000);
        if (diffSec >= 5 && diffSec <= 1800) {
          s.actual_rest_sec = diffSec;
        }
      }
      st.lastCompletedSetAt = now;
      // Inicia cronômetro da sessão automaticamente na primeira série concluída
      if (!st.sessionTimerRunning) {
        st.sessionStartedAt = now;
        st.sessionTimerRunning = true;
        ensureTicker();
      }
      // Inicia descanso regressivo automaticamente se ainda restarem séries
      const stats = getCompletionStats();
      if (stats.doneSets < stats.totalSets) {
        const restDur = Math.max(15, Number(blk.rest_sec) || 90);
        st.restEndsAt = now + restDur * 1000;
        st.restRemainingSec = restDur;
        ensureTicker();
      } else {
        st.restEndsAt = null;
        st.restRemainingSec = 0;
        MaestriAPI.showToast("Todas as séries concluídas! Pronto para finalizar a sessão.", "ok");
      }
    } else {
      s.completed = false;
      s.completed_at = null;
      s.actual_rest_sec = null;
    }
    saveDraft();
    render();
  }

  async function discardDraft() {
    if (!confirm("Descartar o treino em andamento e zerar os cronômetros?")) return;
    resetSessionTimer(true);
    stopRestTimer(true);
    clearDraft();
    st.sessionNotes = "";
    st.liveRationale = "";
    if (st.templates.length) {
      await applyTemplate(st.selectedTemplateId || st.templates[0].id, true, { silent: true });
    } else {
      st.blocks = [];
      render();
    }
    MaestriAPI.showToast("Treino em andamento descartado.", "info");
  }

  function setModality(mod) { st.modality = mod; saveDraft(); render(); }
  function setSessionDate(val) { st.sessionDate = val; saveDraft(); }
  function setSessionField(field, val) { st[field] = val; saveDraft(); }
  function selectTree(tid) { st.activeTreeId = tid; render(); }
  function setTreeFilter(field, val) { st[field] = val; render(); }
  function setCrudFilter(field, val) { st[field] = val; render(); }

  function updateRunField(field, val) {
    st[field] = typeof val === "boolean" ? val : (["runRainNote", "runNotes", "runSurface"].includes(field) ? val : Number(val));
    saveDraft();
    if (field === "runRain") { render(); return; }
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
    st.blocks.push(buildBlockFromItem({ exercise_id: ex.id }, ex, gSets));
    saveDraft();
    render();
  }

  function removeBlock(idx) { st.blocks.splice(idx, 1); saveDraft(); render(); }

  function addSet(bIdx) {
    const blk = st.blocks[bIdx];
    if (!blk) return;
    const last = blk.sets[blk.sets.length - 1] || { reps_or_sec: 10, band_mode: "nenhum", band_id: "", extra_load_kg: 0, rpe_p: 8, exec_e: 8 };
    blk.sets.push({ ...last, completed: false, completed_at: null, actual_rest_sec: null });
    saveDraft();
    render();
  }

  function removeSet(bIdx, sIdx) {
    const blk = st.blocks[bIdx];
    if (!blk) return;
    blk.sets.splice(sIdx, 1);
    saveDraft();
    render();
  }

  function updateSet(bIdx, sIdx, key, val) {
    const s = st.blocks[bIdx] && st.blocks[bIdx].sets[sIdx];
    if (!s) return;
    s[key] = val;
    if (key === "band_mode" && val === "nenhum") s.band_id = "";
    if (key === "band_mode" && val !== "nenhum" && !s.band_id) {
      const firstAvail = getBands().find((b) => b.available) || getBands()[0];
      if (firstAvail) s.band_id = firstAvail.id;
    }
    saveDraft();
    render();
  }

  async function _commitStrengthSession(onlyCompleted) {
    const stats = getCompletionStats();
    const flatSets = [];
    st.blocks.forEach((b) => {
      let setIdxOut = 0;
      b.sets.forEach((s) => {
        if (onlyCompleted && !s.completed) return;
        setIdxOut += 1;
        const val = Math.max(0, Math.round(Number(s.reps_or_sec) || 0));
        const extra = Math.max(0, Number(s.extra_load_kg) || 0);
        const rpe = Math.min(10, Math.max(1, Number(s.rpe_p) || 7));
        const exc = Math.min(10, Math.max(1, Number(s.exec_e) || 8));
        const bMode = s.band_mode || "nenhum";
        const bId = bMode !== "nenhum" && s.band_id ? s.band_id : null;
        flatSets.push({
          exercise_id: b.exercise_id,
          exercise_name: b.exercise_name,
          set_number: setIdxOut,
          reps: val,
          reps_or_sec: val,
          load_kg: extra,
          extra_load_kg: extra,
          band_mode: bMode,
          band_id: bId,
          rpe_p: rpe,
          exec_e: exc,
          technical_failure: rpe >= 9 && exc <= 6,
          completed: true,
          completed_at: s.completed_at || new Date().toISOString(),
          actual_rest_sec: s.actual_rest_sec || null,
        });
      });
    });
    if (!flatSets.length) {
      MaestriAPI.showToast("Nenhuma série para salvar.", "warn");
      return;
    }
    const elapsedSec = getElapsedSec();
    const durMin = elapsedSec > 0 ? Math.max(1, Math.round((elapsedSec / 60) * 10) / 10) : 40;
    const plannedCount = stats.totalSets;
    const completedCount = flatSets.length;
    const completionPct = plannedCount > 0 ? Math.round((completedCount / plannedCount) * 1000) / 10 : 100.0;
    try {
      const saved = await MaestriAPI.fetchJson("/api/maestri/workouts/sessions", {
        method: "POST",
        body: {
          session_date: st.sessionDate,
          modality: st.modality,
          title: st.sessionTitle || "Treino Quíron",
          template_id: st.selectedTemplateId || null,
          duration_min: durMin,
          planned_sets: plannedCount,
          completed_sets: completedCount,
          completion_pct: completionPct,
          avg_rest_sec: stats.avgRestSec,
          notes: st.sessionNotes,
          sets: flatSets,
        },
      });
      st.lastSavedSessionId = saved.id;
      st.lastMasteryEvent = {
        newly_mastered: saved.newly_mastered || [],
        newly_unlocked: saved.newly_unlocked || [],
      };
      st.ghostCache = {};
      st.sessionNotes = "";
      st.liveRationale = "";
      resetSessionTimer(true);
      stopRestTimer(true);
      clearDraft();
      // Desmarca checkboxes locais para próxima sessão limpa
      st.blocks.forEach((b) => (b.sets || []).forEach((s) => {
        s.completed = false;
        s.completed_at = null;
        s.actual_rest_sec = null;
      }));
      MaestriAPI.markAllStale("workouts");
      MaestriAPI.showToast(`Sessão salva (${completedCount}/${plannedCount} séries • ${durMin} min)!`, "ok");
      await load();
    } catch (err) {
      MaestriAPI.showToast(`Erro ao salvar sessão: ${err.message}`, "err");
    }
  }

  async function saveStrengthSession() {
    const stats = getCompletionStats();
    if (!stats.totalSets) {
      MaestriAPI.showToast("Adicione pelo menos uma série antes de salvar.", "warn");
      return;
    }
    // Se marcou algumas séries (mas não todas), confirma se quer salvar só as concluídas ou todas
    if (stats.doneSets > 0 && stats.doneSets < stats.totalSets) {
      const { fmt } = MaestriAPI;
      const elapsedSec = getElapsedSec();
      MaestriAPI.openModal({
        title: "Finalizar Sessão de Treino",
        size: "sm",
        html: `
          <div class="m-stack">
            <div class="m-card-tight">
              <div class="m-row-between">
                <span>Séries concluídas</span>
                <strong class="m-num">${stats.doneSets} / ${stats.totalSets} (${stats.pct}%)</strong>
              </div>
              <div class="m-row-between" style="margin-top:4px">
                <span>Duração cronometrada</span>
                <strong class="m-num">${elapsedSec > 0 ? fmt.duration(elapsedSec) : "40 min (est.)"}</strong>
              </div>
              ${stats.avgRestSec ? `
                <div class="m-row-between" style="margin-top:4px">
                  <span>Descanso médio real</span>
                  <strong class="m-num">${fmt.duration(stats.avgRestSec)}</strong>
                </div>
              ` : ""}
            </div>
            <div class="m-xs m-muted">Existem ${stats.totalSets - stats.doneSets} série(s) ainda não marcadas como feitas. Como deseja registrar?</div>
            <div class="m-stack" style="gap:8px;margin-top:4px">
              <button type="button" class="btn-ok" id="btnSaveOnlyDone">Salvar apenas as ${stats.doneSets} concluídas (Recomendado)</button>
              <button type="button" class="primary" id="btnSaveAllSets">Marcar todas e salvar (${stats.totalSets} séries)</button>
              <button type="button" onclick="MaestriAPI.closeModal()">Continuar treinando</button>
            </div>
          </div>
        `,
        onMount(body, close) {
          body.querySelector("#btnSaveOnlyDone").addEventListener("click", async () => {
            close();
            await _commitStrengthSession(true);
          });
          body.querySelector("#btnSaveAllSets").addEventListener("click", async () => {
            close();
            await _commitStrengthSession(false);
          });
        },
      });
      return;
    }
    await _commitStrengthSession(stats.doneSets > 0);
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
          title: st.runRain && dur === 0 ? "Corrida 5 km (Reagendada — Chuva)" : `Corrida ${dist || 5} km (${st.runSurface})`,
          duration_min: dur,
          distance_km: dist,
          avg_rpe_p: Number(st.runP || 7),
          surface: st.runSurface,
          weather_rescheduled: Boolean(st.runRain),
          reschedule_note: st.runRainNote,
          notes: st.runNotes,
        },
      });
      st.lastSavedSessionId = saved.id;
      st.runNotes = "";
      MaestriAPI.markAllStale("workouts");
      MaestriAPI.showToast(st.runRain ? "Reagendamento por chuva registrado!" : "Corrida salva!", "ok");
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
          title: `Futebol ${st.futSurface} (${st.futDur} min)`,
          duration_min: Number(st.futDur || 60),
          avg_rpe_p: Number(st.futP || 8),
          surface: st.futSurface,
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

  /* ---------- SKILL TREE & EQUIPMENT MUTATIONS ---------- */

  async function changeExerciseStatus(exId, status) {
    try {
      await MaestriAPI.fetchJson(`/api/maestri/workouts/exercises/${encodeURIComponent(exId)}/status`, {
        method: "PATCH",
        body: { status },
      });
      MaestriAPI.showToast("Status atualizado na árvore!", "ok");
      await load();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  async function toggleEquipment(eqId, available) {
    try {
      await MaestriAPI.fetchJson(`/api/maestri/workouts/equipment/${encodeURIComponent(eqId)}`, {
        method: "PUT",
        body: { available: Boolean(available) },
      });
      const item = st.equipment.find((e) => e.id === eqId);
      if (item) item.available = available ? 1 : 0;
      MaestriAPI.showToast(available ? "Equipamento marcado como disponível." : "Equipamento marcado como indisponível.", "ok");
      render();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  function openEquipmentModal(eqId = null) {
    const { esc } = MaestriAPI;
    const eq = eqId ? st.equipment.find((e) => e.id === eqId) : null;
    MaestriAPI.openModal({
      title: eq ? `Editar Equipamento: ${eq.name}` : "Novo Equipamento / Band",
      size: "sm",
      html: `
        <form id="wkEqForm">
          <div class="form-grid">
            <div class="field full">
              <label>Nome *</label>
              <input type="text" id="eqName" required value="${esc(eq?.name || "")}" placeholder="Ex.: Band Extra Forte" />
            </div>
            <div class="field">
              <label>Categoria</label>
              <select id="eqCat">
                ${["band", "barra", "apoio", "peso_corporal", "cardio"].map((c) => `<option value="${c}" ${(eq?.category || "band") === c ? "selected" : ""}>${c}</option>`).join("")}
              </select>
            </div>
            <div class="field">
              <label>Cor da Band (hex)</label>
              <input type="color" id="eqColor" value="${esc(eq?.band_color || "#d4a359")}" style="height:36px;padding:3px;width:100%" />
            </div>
            <div class="field">
              <label>Tensão Mín. (kg)</label>
              <input type="number" step="1" min="0" id="eqMin" value="${eq?.band_tension_min_kg ?? 10}" />
            </div>
            <div class="field">
              <label>Tensão Máx. (kg)</label>
              <input type="number" step="1" min="0" id="eqMax" value="${eq?.band_tension_max_kg ?? 25}" />
            </div>
          </div>
          <div class="m-row" style="justify-content:flex-end;margin-top:14px">
            <button type="button" onclick="MaestriAPI.closeModal()">Cancelar</button>
            <button type="submit" class="primary">Salvar</button>
          </div>
        </form>
      `,
      onMount(body, close) {
        body.querySelector("#wkEqForm").addEventListener("submit", async (ev) => {
          ev.preventDefault();
          const cat = body.querySelector("#eqCat").value;
          const payload = {
            name: body.querySelector("#eqName").value.trim(),
            category: cat,
            band_tension_min_kg: cat === "band" ? Number(body.querySelector("#eqMin").value || 0) : 0,
            band_tension_max_kg: cat === "band" ? Number(body.querySelector("#eqMax").value || 0) : 0,
            band_color: cat === "band" ? body.querySelector("#eqColor").value : "",
            available: eq ? Boolean(eq.available) : true,
          };
          try {
            if (eq) {
              await MaestriAPI.fetchJson(`/api/maestri/workouts/equipment/${encodeURIComponent(eq.id)}`, { method: "PUT", body: payload });
            } else {
              await MaestriAPI.fetchJson("/api/maestri/workouts/equipment", { method: "POST", body: payload });
            }
            close();
            MaestriAPI.showToast("Equipamento salvo!", "ok");
            await load();
          } catch (err) {
            MaestriAPI.showToast(err.message, "err");
          }
        });
      },
    });
  }

  /* ---------- 5 FLUXOS QUÍRON AI PARA TREINOS 2.0 ---------- */

  function openAdaptModal() {
    const presets = [
      "Tenho 30 min e quero treino express de superiores com bands",
      "Estou com fadiga nas pernas do futebol; foco superiores + core",
      "Dia de chuva — montar circuito metabólico indoor com bands (25 min)",
      "Foco técnico em Barra Fixa e Handstand com assistência de bands",
    ];
    MaestriAPI.openModal({
      title: "⚡ Adaptar Treino de Hoje (Quíron AI)",
      size: "md",
      html: `
        <div class="m-stack">
          <div class="m-xs">Descreva tempo disponível, energia ou restrição articular. Quíron AI gera um treino usando apenas seus equipamentos ativos e joga direto na execução.</div>
          <div class="m-row" style="gap:5px">
            ${presets.map((p) => `<button type="button" class="m-chat-chip" data-p="${MaestriAPI.esc(p)}">${MaestriAPI.esc(p)}</button>`).join("")}
          </div>
          <form id="wkAdaptForm" class="m-stack">
            <div class="form-grid">
              <div class="field full">
                <label>Pedido para o treino de hoje *</label>
                <textarea class="m-textarea" id="adReq" required placeholder="Ex.: Tenho 35 minutos, ombro direito sensível, foco em costas e pernas com band..."></textarea>
              </div>
              <div class="field">
                <label>Duração alvo (minutos)</label>
                <input type="number" min="10" max="120" id="adDur" value="40" />
              </div>
            </div>
            <div class="m-row" style="justify-content:flex-end">
              <button type="button" onclick="MaestriAPI.closeModal()">Cancelar</button>
              <button type="submit" class="btn-ai" id="adSubmitBtn">⚡ Gerar Treino Adaptado</button>
            </div>
          </form>
          <div id="adPreviewBox"></div>
        </div>
      `,
      onMount(body, close) {
        body.querySelectorAll(".m-chat-chip").forEach((btn) => {
          btn.addEventListener("click", () => {
            body.querySelector("#adReq").value = btn.dataset.p || "";
          });
        });
        body.querySelector("#wkAdaptForm").addEventListener("submit", async (ev) => {
          ev.preventDefault();
          const btn = body.querySelector("#adSubmitBtn");
          const prev = body.querySelector("#adPreviewBox");
          btn.disabled = true;
          btn.textContent = "⏳ Montando treino...";
          prev.innerHTML = `<div class="m-loading">Quíron AI selecionando exercícios e bands...</div>`;
          try {
            const res = await MaestriAPI.fetchJson("/api/maestri/ai/workout/adapt", {
              method: "POST",
              body: {
                request_text: body.querySelector("#adReq").value.trim(),
                duration_min: Number(body.querySelector("#adDur").value || 40),
              },
            });
            const data = (res && res.data) || res;
            const exs = Array.isArray(data.exercises) ? data.exercises : [];
            prev.innerHTML = `
              <div class="m-ai-output">
                <div class="m-row-between" style="margin-bottom:6px">
                  <h4>🏋️ ${MaestriAPI.esc(data.name || "Treino Adaptado")}</h4>
                  <span class="m-badge info">~${data.estimated_duration_min || 40} min</span>
                </div>
                ${data.rationale ? `<div class="m-ai-lead">${MaestriAPI.esc(data.rationale)}</div>` : ""}
                <ul class="m-ai-list">
                  ${exs.map((e) => `<li><strong>${MaestriAPI.esc(e.exercise_name || e.exercise_id)}</strong> — ${e.sets}×${e.target_min}–${e.target_max}${e.metric_type === "tempo_seg" ? "s" : ""} ${e.band_mode && e.band_mode !== "nenhum" ? `(${MaestriAPI.esc(e.band_mode)} ${MaestriAPI.esc(e.band_id || "")})` : ""}</li>`).join("")}
                </ul>
                <button type="button" class="primary" style="width:100%;justify-content:center;margin-top:10px" id="adLoadBtn">
                  ▶ Carregar na Execução Agora
                </button>
              </div>
            `;
            prev.querySelector("#adLoadBtn").addEventListener("click", async () => {
              close();
              await loadLiveWorkout(data);
            });
          } catch (err) {
            prev.innerHTML = `<div class="m-alert m-alert-danger">${MaestriAPI.esc(err.message)}</div>`;
          } finally {
            btn.disabled = false;
            btn.textContent = "⚡ Gerar Treino Adaptado";
          }
        });
      },
    });
  }

  function openSwapModal(blockIdx) {
    const blk = st.blocks[blockIdx];
    if (!blk) return;
    const reasons = [
      { id: "desconforto articular", label: "🩹 Desconforto articular" },
      { id: "sem barra disponível", label: "🚫 Sem barra disponível" },
      { id: "muito difícil — regredir com band", label: "⬇️ Muito difícil (regredir c/ band)" },
      { id: "muito fácil — progredir com band", label: "⬆️ Muito fácil (progredir c/ band)" },
    ];
    MaestriAPI.openModal({
      title: `🔄 Substituir em Tempo Real: ${blk.exercise_name}`,
      size: "md",
      html: `
        <div class="m-stack">
          <div class="m-xs">Quíron AI busca 3 substitutos válidos na sua base preservando o padrão de movimento (<code>${MaestriAPI.esc(blk.pattern || "mesmo padrão")}</code>).</div>
          <div class="m-row" style="gap:6px">
            ${reasons.map((r) => `<button type="button" class="small" data-reason="${MaestriAPI.esc(r.id)}">${r.label}</button>`).join("")}
          </div>
          <div class="m-row" style="gap:6px">
            <input type="text" id="swReasonInp" placeholder="Ou digite outro motivo..." style="flex:1" />
            <button type="button" class="btn-ai small" id="swGoBtn">✨ Sugerir 3 Trocas</button>
          </div>
          <div id="swResultsBox"></div>
        </div>
      `,
      onMount(body, close) {
        const resBox = body.querySelector("#swResultsBox");
        const runSwap = async (reason) => {
          resBox.innerHTML = `<div class="m-loading">Buscando substitutos equivalentes...</div>`;
          try {
            const res = await MaestriAPI.fetchJson("/api/maestri/ai/workout/swap-exercise", {
              method: "POST",
              body: { exercise_id: blk.exercise_id, reason },
            });
            const data = (res && res.data) || res;
            const opts = Array.isArray(data.substitutes) ? data.substitutes
              : (Array.isArray(data.alternatives) ? data.alternatives : (Array.isArray(data.options) ? data.options : []));
            if (!opts.length) {
              resBox.innerHTML = `<div class="m-alert m-alert-warn">Nenhum substituto encontrado.</div>`;
              return;
            }
            resBox.innerHTML = `
              <div class="m-stack" style="gap:8px">
                ${opts.map((o, idx) => `
                  <div class="m-ai-card-item">
                    <div class="m-row-between" style="margin-bottom:4px">
                      <strong>${MaestriAPI.esc(o.exercise_name || o.name || o.exercise_id)}</strong>
                      <button type="button" class="small primary" data-pick="${idx}">✓ Usar Este</button>
                    </div>
                    <div class="m-xs">${MaestriAPI.esc(o.reason || o.rationale || o.notes || "")}</div>
                    ${o.band_mode && o.band_mode !== "nenhum" ? `<div class="m-xs" style="color:var(--accent);margin-top:3px">Band sugerida: ${MaestriAPI.esc(o.band_mode)} ${MaestriAPI.esc(o.band_id || "")}</div>` : ""}
                  </div>
                `).join("")}
              </div>
            `;
            resBox.querySelectorAll("[data-pick]").forEach((btn) => {
              btn.addEventListener("click", async () => {
                const pick = opts[Number(btn.dataset.pick)];
                const exObj = st.exercises.find((e) => e.id === pick.exercise_id);
                const hist = await fetchGhost(pick.exercise_id);
                const gSets = (hist && hist.ghost_last_session) || [];
                st.blocks[blockIdx] = buildBlockFromItem({
                  exercise_id: pick.exercise_id,
                  exercise_name: pick.exercise_name || pick.name,
                  sets: blk.sets.length,
                  rest_sec: blk.rest_sec,
                  band_mode: pick.band_mode || "nenhum",
                  band_id: pick.band_id || "",
                  notes: pick.notes || pick.reason || "",
                }, exObj, gSets);
                saveDraft();
                close();
                render();
                MaestriAPI.showToast(`Exercício trocado para ${st.blocks[blockIdx].exercise_name}!`, "ok");
              });
            });
          } catch (err) {
            resBox.innerHTML = `<div class="m-alert m-alert-danger">${MaestriAPI.esc(err.message)}</div>`;
          }
        };

        body.querySelectorAll("[data-reason]").forEach((b) => {
          b.addEventListener("click", () => {
            body.querySelector("#swReasonInp").value = b.dataset.reason;
            runSwap(b.dataset.reason);
          });
        });
        body.querySelector("#swGoBtn").addEventListener("click", () => {
          const r = body.querySelector("#swReasonInp").value.trim() || "variação técnica";
          runSwap(r);
        });
      },
    });
  }

  async function runAiDebrief(sessionId) {
    try {
      MaestriAPI.showToast("Gerando debriefing cirúrgico P/E com Quíron AI...", "info");
      st.aiDebriefResult = await MaestriAPI.fetchJson("/api/maestri/ai/workout/debrief", {
        method: "POST",
        body: { session_id: sessionId },
      });
      render();
    } catch (err) {
      // Fallback para endpoint legado se necessário
      try {
        st.aiDebriefResult = await MaestriAPI.fetchJson("/api/maestri/ai/workout-coach", {
          method: "POST",
          body: { session_id: sessionId },
        });
        render();
      } catch (err2) {
        MaestriAPI.showToast(`Debriefing IA: ${err2.message}`, "err");
      }
    }
  }

  async function runSkillRoadmap(skillId, skillName) {
    try {
      MaestriAPI.showToast(`Montando roadmap 4 semanas para ${skillName}...`, "info");
      st.roadmapSkillName = skillName;
      st.roadmapResult = await MaestriAPI.fetchJson("/api/maestri/ai/workout/roadmap", {
        method: "POST",
        body: { skill_id: skillId },
      });
      render();
    } catch (err) {
      MaestriAPI.showToast(`Roadmap IA: ${err.message}`, "err");
    }
  }

  async function runWeeklyReview() {
    try {
      MaestriAPI.showToast("Cruzando peso 7d/EMA × P/E × dieta com Quíron AI...", "info");
      st.aiWeeklyResult = await MaestriAPI.fetchJson("/api/maestri/ai/workout/weekly-review", {
        method: "POST",
        body: { force_refresh: false },
      });
      render();
    } catch (err) {
      MaestriAPI.showToast(`Revisão Semanal: ${err.message}`, "err");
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

  /* ---------- HISTORY, SESSION EDIT, EXERCISE & TEMPLATE CRUD ---------- */

  async function selectHistoryExercise(exId) {
    st.selectedExId = exId;
    await fetchExerciseHistory(exId);
    render();
  }

  function setHistoryFilter(mod) { st.historyFilterModality = mod; render(); }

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
      size: "md",
      html: `
        <form id="wkExForm">
          <div class="form-grid">
            <div class="field full">
              <label>Nome *</label>
              <input type="text" id="exName" required value="${esc(ex?.name || "")}" placeholder="Ex.: Barra Australiana" />
            </div>
            <div class="field">
              <label>Padrão de Movimento</label>
              <input type="text" id="exPattern" value="${esc(ex?.pattern || "puxada_horizontal")}" />
            </div>
            <div class="field">
              <label>Árvore (progression_tree)</label>
              <select id="exTree">
                ${Object.entries(TREE_LABELS).map(([k, lbl]) => `<option value="${k}" ${(ex?.progression_tree || "pullup") === k ? "selected" : ""}>${lbl}</option>`).join("")}
              </select>
            </div>
            <div class="field">
              <label>Nível (1–5)</label>
              <input type="number" min="1" max="5" id="exLevel" value="${ex?.level ?? 2}" />
            </div>
            <div class="field">
              <label>Métrica</label>
              <select id="exMetric">
                <option value="reps" ${(ex?.metric_type || "reps") === "reps" ? "selected" : ""}>Repetições (reps)</option>
                <option value="tempo_seg" ${ex?.metric_type === "tempo_seg" ? "selected" : ""}>Isometria / Tempo (seg)</option>
              </select>
            </div>
            <div class="field">
              <label>Uso de Band</label>
              <select id="exBandUse">
                ${["nenhum", "assistencia", "resistencia", "ambos", "obrigatorio"].map((u) => `<option value="${u}" ${(ex?.band_usage || "nenhum") === u ? "selected" : ""}>${u}</option>`).join("")}
              </select>
            </div>
            <div class="field">
              <label>Grupo Muscular</label>
              <input type="text" id="exMuscle" value="${esc(ex?.muscle_group || "")}" />
            </div>
            <div class="field">
              <label>Séries / Reps / Descanso (s)</label>
              <div class="m-row" style="flex-wrap:nowrap;gap:5px">
                <input type="number" min="1" max="15" id="exSets" value="${ex?.default_sets ?? 4}" />
                <input type="number" min="1" max="300" id="exReps" value="${ex?.default_reps ?? 10}" />
                <input type="number" min="0" max="300" step="15" id="exRest" value="${ex?.default_rest_sec ?? 90}" />
              </div>
            </div>
            <div class="field">
              <label>Critério de Maestria</label>
              <input type="text" id="exCriteria" value="${esc(ex?.mastery_criteria || "")}" placeholder="Ex.: 4x10 E>=8" />
            </div>
            <div class="field full">
              <label>Cues Técnicos Quíron</label>
              <input type="text" id="exCues" value="${esc(ex?.maestri_cues || ex?.notes || "")}" />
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
          const cues = body.querySelector("#exCues").value.trim();
          const payload = {
            name: body.querySelector("#exName").value.trim(),
            modality: ex?.modality || "calistenia",
            pattern: body.querySelector("#exPattern").value.trim(),
            progression_tree: body.querySelector("#exTree").value,
            level: Number(body.querySelector("#exLevel").value),
            metric_type: body.querySelector("#exMetric").value,
            band_usage: body.querySelector("#exBandUse").value,
            muscle_group: body.querySelector("#exMuscle").value.trim(),
            default_sets: Number(body.querySelector("#exSets").value),
            default_reps: Number(body.querySelector("#exReps").value),
            default_rest_sec: Number(body.querySelector("#exRest").value),
            mastery_criteria: body.querySelector("#exCriteria").value.trim(),
            maestri_cues: cues,
            notes: cues,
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
    const existingIds = tpl
      ? (Array.isArray(tpl.items) && tpl.items.length ? tpl.items.map((i) => i.exercise_id) : (tpl.exercise_ids || []))
      : [];
    const selectedSet = new Set(existingIds);
    MaestriAPI.openModal({
      title: tpl ? `Editar Template: ${tpl.name}` : "Novo Template de Treino",
      size: "md",
      html: `
        <form id="wkTplForm">
          <div class="form-grid" style="margin-bottom:12px">
            <div class="field full">
              <label>Nome do Template *</label>
              <input type="text" id="tplName" required value="${esc(tpl?.name || "")}" placeholder="Ex.: Upper Foco Barra + Bands" />
            </div>
            <div class="field">
              <label>Modalidade</label>
              <select id="tplMod">
                ${["calistenia", "circuito_chuva", "mobilidade"].map((m) => `<option value="${m}" ${(tpl?.modality || "calistenia") === m ? "selected" : ""}>${m}</option>`).join("")}
              </select>
            </div>
            <div class="field">
              <label>Duração estimada (min)</label>
              <input type="number" min="10" max="180" id="tplDur" value="${tpl?.estimated_duration_min ?? 45}" />
            </div>
          </div>
          <div class="field">
            <label>Exercícios do Template</label>
            <div class="m-stack" style="gap:5px;max-height:260px;overflow-y:auto">
              ${st.exercises.map((e) => `
                <label class="m-check-row">
                  <input type="checkbox" name="tplEx" value="${esc(e.id)}" ${selectedSet.has(e.id) ? "checked" : ""} />
                  <span>[Nv${e.level || 1}] ${esc(e.name)} <span class="m-xs">(${esc(e.pattern || e.muscle_group || "")})</span></span>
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
            modality: body.querySelector("#tplMod").value,
            estimated_duration_min: Number(body.querySelector("#tplDur").value || 45),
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

  function openCoachChat(prefill = "", autoSend = false) {
    if (window.MaestriFab) {
      window.MaestriFab.open({
        mode: "treino",
        prefill,
        autoSend,
        focusContext: { tab: "workouts", template_id: st.selectedTemplateId },
        focusLabel: "Treinos 2.0 (Bands + P/E)",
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
              <textarea id="esNotes" class="m-textarea" rows="3">${esc(s.notes || "")}</textarea>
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
  window.addEventListener("resize", () => {
    if (MaestriAPI.state.activeTab === "workouts" && st.subtab === "trees" && st.treeViewMode === "visual") {
      drawAllSkillTreeConnectors();
    }
  });
  // Atualiza mini-pill global ao trocar de aba ou recarregar a página
  document.addEventListener("click", (e) => {
    if (e.target.closest("[data-maestri-tab], .maestri-tab-btn[data-tab], .maestri-bnav-btn[data-tab]")) {
      setTimeout(syncGlobalWorkoutPill, 40);
    }
  });
  // Restaura rascunho de treino ativo mesmo antes do usuário abrir a aba Treinos (para mostrar o pill flutuante)
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => { loadDraftIfAny(); });
  } else {
    setTimeout(() => { loadDraftIfAny(); }, 80);
  }

  window.MaestriWorkouts = {
    load,
    loadLiveWorkout,
    switchSubtab,
    setModality,
    setSessionDate,
    setSessionField,
    applyTemplate,
    startTemplateNow,
    trainExerciseNow,
    addExerciseBlock,
    removeBlock,
    addSet,
    removeSet,
    updateSet,
    toggleSetCompleted,
    toggleSessionTimer,
    resetSessionTimer,
    startRestTimer,
    adjustRestTimer,
    stopRestTimer,
    discardDraft,
    updateRunField,
    saveStrengthSession,
    saveCalisthenicsSession: saveStrengthSession,
    saveRunningSession,
    saveFootballSession,
    selectTree,
    setTreeViewMode,
    openSkillNodeModal,
    setTreeFilter,
    setCrudFilter,
    changeExerciseStatus,
    toggleEquipment,
    openEquipmentModal,
    openAdaptModal,
    openSwapModal,
    runAiDebrief,
    runAiCoach: runAiDebrief,
    runSkillRoadmap,
    runWeeklyReview,
    runAiRainReschedule,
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
  };
})();
