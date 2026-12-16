/* ==========================================================================
   Quíron AI — Assistente Contextual Flutuante com Confirmação Obrigatória
   Conversas isoladas por modo, pré-preenchimento contextual e aprovação
   explícita antes de qualquer alteração no banco de dados.
   ========================================================================== */
(function () {
  "use strict";

  const MODES = [
    { id: "geral", label: "Geral" },
    { id: "treino", label: "Treinos" },
    { id: "nutricao", label: "Alimentação" },
    { id: "chadex", label: "CháDex" },
    { id: "executivo", label: "Metas" },
  ];

  const MODE_LABELS = Object.fromEntries(MODES.map((m) => [m.id, m.label]));

  const MODE_PROMPTS = {
    geral: [
      { label: "Resumo de hoje", text: "Analise meus dados de hoje (peso, alimentação, treinos e chás) e aponte a principal prioridade." },
      { label: "+500 ml de água", text: "Prepare o registro de +500ml de água para minha confirmação." },
      { label: "Cadastrar alimento", text: "Quero cadastrar um novo alimento. O que você precisa saber?" },
    ],
    treino: [
      { label: "Montar treino hoje", text: "Monte um treino em casa com elásticos para hoje (~40 min) usando meus equipamentos disponíveis." },
      { label: "Treino dia de chuva", text: "Está chovendo hoje. Proponha um circuito em casa de 25 min pronto para começar." },
      { label: "Próximo passo", text: "Analise meus últimos treinos e minha evolução nos exercícios e diga o que priorizar agora." },
    ],
    nutricao: [
      { label: "Bater proteína", text: "Analise minha alimentação de hoje e sugira ajustes econômicos para bater a proteína sem passar das calorias." },
      { label: "Vitaminas baixas", text: "Quais vitaminas e minerais estão baixos hoje e o que posso ajustar gastando pouco?" },
      { label: "Cadastrar alimento", text: "Proponha o cadastro de Batata Doce Cozida (Feira, R$ 6,50/kg) para eu confirmar." },
    ],
    chadex: [
      { label: "Chá ideal agora", text: "Qual chá do meu álbum devo preparar agora respeitando horário e cafeína?" },
      { label: "Criar chá sem base", text: "Crie uma infusão sem folha base e sem cafeína com o que tenho em estoque (verificando se já existe no álbum) e peça confirmação para salvar." },
    ],
    executivo: [
      { label: "Avaliar ritmo", text: "Cruze meu peso recente, alimentação e treinos da semana para avaliar se devo manter o plano atual." },
      { label: "Previsão da meta", text: "Calcule quanto falta até minha meta e o ritmo semanal necessário." },
    ],
  };

  const TAB_TO_MODE = {
    scale: "geral",
    biometrics: "executivo",
    nutrition: "nutricao",
    workouts: "treino",
    chadex: "chadex",
    copilot: "geral",
  };

  const ACTION_KIND_LABEL = {
    create_: { label: "Criar", cls: "ok" },
    add_: { label: "Adicionar", cls: "ok" },
    update_: { label: "Editar", cls: "info" },
    set_: { label: "Ajustar", cls: "info" },
    toggle_: { label: "Alternar", cls: "info" },
    activate_: { label: "Ativar", cls: "info" },
    mark_: { label: "Marcar", cls: "info" },
    log_: { label: "Registrar", cls: "purple" },
    restock_: { label: "Repor", cls: "ok" },
    delete_: { label: "Remover", cls: "err" },
    remove_: { label: "Remover", cls: "err" },
    start_: { label: "Treino", cls: "purple" },
    override_: { label: "Só hoje", cls: "info" },
    rebalance_: { label: "Reequilibrar", cls: "ok" },
  };

  const st = {
    open: false,
    mode: "geral",
    busy: false,
    messagesByMode: { geral: [], treino: [], nutricao: [], chadex: [], executivo: [] },
    loadedByMode: {},
    focusContext: null,
    focusLabel: "",
  };

  function currentMessages() {
    if (!Array.isArray(st.messagesByMode[st.mode])) st.messagesByMode[st.mode] = [];
    return st.messagesByMode[st.mode];
  }

  function actionBadgeMeta(type) {
    const t = String(type || "").toLowerCase();
    for (const [prefix, meta] of Object.entries(ACTION_KIND_LABEL)) {
      if (t.startsWith(prefix)) return meta;
    }
    return { label: "Alteração", cls: "info" };
  }

  function summarizeParams(params) {
    if (!params || typeof params !== "object") return "";
    const parts = [];
    for (const [k, v] of Object.entries(params)) {
      if (v === null || v === undefined || v === "") continue;
      if (Array.isArray(v)) {
        parts.push(`${k}: ${v.length} item(ns)`);
      } else if (typeof v === "object") {
        continue;
      } else {
        const s = String(v);
        parts.push(`${k}: ${s.length > 42 ? s.slice(0, 42) + "…" : s}`);
      }
      if (parts.length >= 5) break;
    }
    return parts.join(" • ");
  }

  function extractLiveWorkout(res, msg) {
    const candidates = [res && res.live_workout, msg && msg.live_workout, msg && msg._live_workout];
    const actions = (msg && Array.isArray(msg.actions) ? msg.actions : []).concat(
      res && Array.isArray(res.results) ? res.results : []
    );
    for (const a of actions) {
      if (!a || typeof a !== "object") continue;
      if (a.type === "start_live_workout" || a.live_workout) {
        candidates.push(a.live_workout, a.result && a.result.live_workout, a.result, a.data, a.params);
      }
    }
    for (const c of candidates) {
      if (c && typeof c === "object" && Array.isArray(c.exercises) && c.exercises.length > 0) return c;
    }
    return null;
  }

  function ensureDom() {
    if (document.getElementById("maestriFabBtn")) return;

    const fab = document.createElement("button");
    fab.id = "maestriFabBtn";
    fab.type = "button";
    fab.className = "m-fab";
    const brandUrl = (window.MaestriAPI && MaestriAPI.brandIconUrl)
      ? MaestriAPI.brandIconUrl()
      : "/static/brand/quiron-light-sage.png?v=20261215e";
    fab.setAttribute("aria-label", "Abrir Quíron");
    fab.innerHTML = `
      <span class="q-avatar sm" style="border-color:rgba(255,255,255,0.25)"><img data-quiron-brand src="${brandUrl}" alt="" class="q-brand-img" /></span>
      <span>Quíron</span>
      <span class="m-fab-dot" data-ai-status-dot></span>
    `;
    fab.addEventListener("click", () => toggle());
    document.body.appendChild(fab);

    const backdrop = document.createElement("div");
    backdrop.id = "maestriDrawerBackdrop";
    backdrop.className = "m-drawer-backdrop";
    backdrop.addEventListener("click", (e) => { if (e.target === backdrop) close(); });

    const drawer = document.createElement("aside");
    drawer.id = "maestriDrawer";
    drawer.className = "m-drawer";
    drawer.setAttribute("role", "dialog");
    drawer.setAttribute("aria-label", "Quíron AI");
    backdrop.appendChild(drawer);
    document.body.appendChild(backdrop);

    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && st.open) close(); });
  }

  function refreshActiveModule() {
    if (!window.MaestriAPI) return;
    const curTab = MaestriAPI.state.activeTab || "scale";
    MaestriAPI.markAllStale(null);
    if (curTab === "biometrics" && window.MaestriBiometrics) window.MaestriBiometrics.load();
    else if (curTab === "nutrition" && window.MaestriNutrition) window.MaestriNutrition.load();
    else if (curTab === "workouts" && window.MaestriWorkouts) window.MaestriWorkouts.load();
    else if (curTab === "chadex" && window.MaestriChadex) window.MaestriChadex.load();
    else if (curTab === "copilot" && window.MaestriCopilot) window.MaestriCopilot.load();
    else if (curTab === "scale" && typeof window.refreshAll === "function") window.refreshAll();
  }

  async function loadHistory(mode = st.mode) {
    const targetMode = MODE_LABELS[mode] ? mode : "geral";
    try {
      const res = await MaestriAPI.fetchJson(`/api/maestri/ai/chat/history?mode=${encodeURIComponent(targetMode)}&limit=40`);
      const raw = Array.isArray(res.messages) ? res.messages : [];
      const filtered = raw.filter((m) => !m.mode || m.mode === targetMode);
      filtered.forEach((m) => {
        const lw = extractLiveWorkout(null, m);
        if (lw) m._live_workout = lw;
      });
      st.messagesByMode[targetMode] = filtered;
      st.loadedByMode[targetMode] = true;
    } catch (_) {
      st.messagesByMode[targetMode] = st.messagesByMode[targetMode] || [];
    }
  }

  async function open(opts = {}) {
    ensureDom();
    if (opts.mode && MODE_LABELS[opts.mode]) {
      st.mode = opts.mode;
    } else if (!st.open && window.MaestriAPI) {
      const curTab = MaestriAPI.state.activeTab || "scale";
      st.mode = TAB_TO_MODE[curTab] || "geral";
    }
    if (opts.focusContext !== undefined) {
      st.focusContext = opts.focusContext;
      st.focusLabel = opts.focusLabel || "";
    }
    st.open = true;
    const bd = document.getElementById("maestriDrawerBackdrop");
    const dr = document.getElementById("maestriDrawer");
    if (bd) bd.classList.add("open");
    if (dr) dr.classList.add("open");

    if (!st.loadedByMode[st.mode]) {
      render();
      await loadHistory(st.mode);
    }
    render();
    scrollBottom();

    const prefillText = opts.prefill || opts.prompt || "";
    const inp = document.getElementById("mDrawerInput");
    if (prefillText) {
      if (inp) {
        inp.value = prefillText;
        inp.focus();
      }
      if (opts.autoSend) {
        sendMessage(prefillText);
      }
    } else if (inp) {
      setTimeout(() => inp.focus(), 60);
    }
  }

  function close() {
    st.open = false;
    const bd = document.getElementById("maestriDrawerBackdrop");
    const dr = document.getElementById("maestriDrawer");
    if (bd) bd.classList.remove("open");
    if (dr) dr.classList.remove("open");
  }

  function toggle() {
    if (st.open) close();
    else open();
  }

  async function setMode(mode) {
    if (!MODE_LABELS[mode]) return;
    st.mode = mode;
    if (!st.loadedByMode[mode]) {
      render();
      await loadHistory(mode);
    }
    render();
    scrollBottom();
  }

  function clearFocus() { st.focusContext = null; st.focusLabel = ""; render(); }

  function scrollBottom() {
    setTimeout(() => {
      const box = document.getElementById("mDrawerMessages");
      if (box) box.scrollTop = box.scrollHeight;
    }, 30);
  }

  async function clearChat() {
    const modeName = MODE_LABELS[st.mode] || st.mode;
    if (!confirm(`Limpar o histórico da conversa "${modeName}"?`)) return;
    try {
      await MaestriAPI.fetchJson(`/api/maestri/ai/chat/history?mode=${encodeURIComponent(st.mode)}`, { method: "DELETE" });
      st.messagesByMode[st.mode] = [];
      st.loadedByMode[st.mode] = true;
      render();
      MaestriAPI.showToast(`Conversa de ${modeName} limpa.`, "ok");
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  async function openTeaInAlbum(blendId) {
    if (!blendId) return;
    close();
    if (window.MaestriAPI) MaestriAPI.switchTab("chadex");
    const openNow = async () => {
      if (window.MaestriChadex && typeof window.MaestriChadex.openBlendDetailModal === "function") {
        await window.MaestriChadex.openBlendDetailModal(blendId);
      }
    };
    setTimeout(openNow, 150);
  }

  async function brewTeaFromChat(blendId, prepStyle = "") {
    if (!blendId) return;
    close();
    if (window.MaestriAPI) MaestriAPI.switchTab("chadex");
    const startNow = async () => {
      if (window.MaestriChadex && typeof window.MaestriChadex.openTimerModal === "function") {
        await window.MaestriChadex.openTimerModal(blendId, prepStyle ? { prepStyle } : {});
      }
    };
    setTimeout(startNow, 150);
  }

  function extractMentionedBlendIds(text) {
    const out = [];
    const seen = new Set();
    const re = /\b(?:CHA-(?:SB\d{3}|L\d{3}|AI-[A-Z0-9-]+|USR-[A-Z0-9-]+|\d{4})|BOSS-\d{2})\b/gi;
    let match;
    while ((match = re.exec(String(text || ""))) !== null) {
      const id = match[0].toUpperCase();
      if (!seen.has(id)) {
        seen.add(id);
        out.push(id);
      }
      if (out.length >= 5) break;
    }
    return out;
  }

  async function launchLiveWorkout(msgIdx) {
    const msgs = currentMessages();
    const msg = msgs[msgIdx];
    const lw = msg && (msg._live_workout || extractLiveWorkout(null, msg));
    if (!lw) return;
    close();
    if (window.MaestriAPI) MaestriAPI.switchTab("workouts");
    if (window.MaestriWorkouts && typeof window.MaestriWorkouts.loadLiveWorkout === "function") {
      await window.MaestriWorkouts.loadLiveWorkout(lw);
    } else {
      setTimeout(() => {
        if (window.MaestriWorkouts && window.MaestriWorkouts.loadLiveWorkout) window.MaestriWorkouts.loadLiveWorkout(lw);
      }, 450);
    }
  }

  function cancelPendingActions(msgIdx) {
    const msgs = currentMessages();
    const msg = msgs[msgIdx];
    if (!msg || !Array.isArray(msg.actions)) return;
    msg.actions = msg.actions.map((a) => (a.pending && !a.executed ? { ...a, pending: false, cancelled: true } : a));
    render();
    MaestriAPI.showToast("Alterações descartadas. Nada foi modificado.", "info");
  }

  async function executePendingActions(msgIdx) {
    const msgs = currentMessages();
    const msg = msgs[msgIdx];
    if (!msg || !Array.isArray(msg.actions)) return;

    const checkedBoxes = document.querySelectorAll(`input[name="qAct_${msgIdx}"]:checked`);
    const selectedIndices = new Set(Array.from(checkedBoxes).map((el) => Number(el.value)));
    const toRun = msg.actions
      .map((a, i) => ({ a, i }))
      .filter(({ a, i }) => a.pending && !a.executed && (checkedBoxes.length === 0 || selectedIndices.has(i)));

    if (!toRun.length) {
      MaestriAPI.showToast("Selecione ao menos uma alteração para confirmar.", "warn");
      return;
    }

    try {
      MaestriAPI.showToast("Aplicando alterações confirmadas...", "info");
      const res = await MaestriAPI.fetchJson("/api/maestri/ai/chat/execute", {
        method: "POST",
        body: { actions: toRun.map((x) => x.a) },
      });
      const results = res.results || [];
      let rPtr = 0;
      msg.actions = msg.actions.map((a, i) => {
        if (!a.pending || a.executed) return a;
        if (checkedBoxes.length === 0 || selectedIndices.has(i)) {
          const out = results[rPtr++] || { ...a, pending: false, executed: true, ok: true };
          return out;
        }
        return { ...a, pending: false, cancelled: true };
      });

      const lw = extractLiveWorkout(res, msg);
      if (lw) msg._live_workout = lw;
      render();
      refreshActiveModule();
      const okCount = results.filter((r) => r.ok).length;
      MaestriAPI.showToast(`${okCount} alteração(ões) confirmada(s) e aplicada(s).`, "ok");
    } catch (err) {
      MaestriAPI.showToast(`Erro ao aplicar: ${err.message}`, "err");
    }
  }

  async function sendMessage(explicitText = null) {
    if (st.busy) return;
    const inp = document.getElementById("mDrawerInput");
    const text = (explicitText !== null ? explicitText : (inp ? inp.value : "")).trim();
    if (!text) return;

    const targetMode = st.mode;
    const msgs = currentMessages();
    if (inp) inp.value = "";
    st.busy = true;
    msgs.push({
      role: "user", mode: targetMode, content: text,
      actions: [], highlights: [], follow_ups: [], created_at: new Date().toISOString(),
    });
    render();
    scrollBottom();

    try {
      const res = await MaestriAPI.fetchJson("/api/maestri/ai/chat", {
        method: "POST",
        body: {
          message: text,
          mode: targetMode,
          auto_execute: false, // Confirmação obrigatória sempre!
          active_tab: (window.MaestriAPI && MaestriAPI.state.activeTab) || "scale",
          focus_context: st.focusContext,
        },
      });
      if (res && res.message) {
        if (res.error) res.message._error = res.error;
        if (res.offline) res.message._offline = true;
        if (Array.isArray(res.recommended_blends) && res.recommended_blends.length) {
          res.message._recommended_blends = res.recommended_blends;
        }
        const lw = extractLiveWorkout(res, res.message);
        if (lw) res.message._live_workout = lw;
        st.messagesByMode[targetMode].push(res.message);
      }
    } catch (err) {
      st.messagesByMode[targetMode].push({
        role: "assistant", mode: targetMode, content: `Não consegui concluir agora: ${err.message}`,
        actions: [], highlights: [], follow_ups: [], _offline: true,
      });
    } finally {
      st.busy = false;
      render();
      scrollBottom();
    }
  }

  function formatChatText(raw) {
    return MaestriAPI.esc(raw || "")
      .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
      .replace(/`([^`]+)`/g, "<code>$1</code>")
      .replace(/\b(CHA-(?:SB\d{3}|L\d{3}|AI-[A-Z0-9-]+|USR-[A-Z0-9-]+|\d{4})|BOSS-\d{2})\b/gi, (m) => {
        const id = m.toUpperCase();
        return `<button type="button" class="m-chat-tea-ref" onclick="MaestriFab.openTeaInAlbum('${id}')">${id}</button>`;
      });
  }

  function renderRecommendedTeasCard(blends, fallbackIds = []) {
    const { esc, fmt } = MaestriAPI;
    const list = Array.isArray(blends) && blends.length
      ? blends
      : (fallbackIds || []).map((id) => ({ id, name: id }));
    if (!list.length) return "";
    return `
      <div class="m-chat-tea-cards">
        <div class="m-xs" style="font-weight:700;color:var(--accent);text-transform:uppercase;letter-spacing:0.04em">Chás do seu Álbum</div>
        ${list.map((b) => `
          <div class="m-chat-tea-item">
            <div style="min-width:0;flex:1">
              <div class="m-row" style="gap:5px;flex-wrap:wrap">
                <strong style="font-size:0.83rem">${esc(b.name || b.id)}</strong>
                <span class="m-xs mono">${esc(b.id)}</span>
                ${b.rarity ? `<span class="m-badge">${esc(b.rarity)}</span>` : ""}
              </div>
              ${b.ingredients_summary ? `<div class="m-xs" style="margin-top:2px">${esc(b.ingredients_summary)}</div>` : ""}
              ${b.cost_per_cup !== undefined ? `<div class="m-xs" style="margin-top:2px">${esc(b.prep_method_label || b.prep_method || "Infusão")} • ${fmt.currency(b.cost_per_cup)} • Caf: ${esc(b.caffeine || "Zero")}</div>` : ""}
            </div>
            <div class="m-row" style="gap:5px;flex-shrink:0">
              <button type="button" class="small" onclick="MaestriFab.openTeaInAlbum('${esc(b.id)}')">Abrir no Álbum</button>
              <button type="button" class="small primary" onclick="MaestriFab.brewTeaFromChat('${esc(b.id)}', '${esc(b.prep_method || "")}')">Preparar</button>
            </div>
          </div>
        `).join("")}
      </div>
    `;
  }

  function renderLiveWorkoutCard(lw, idx) {
    const { esc } = MaestriAPI;
    const exs = Array.isArray(lw.exercises) ? lw.exercises : [];
    return `
      <div class="m-chat-workout-card">
        <div class="m-row-between">
          <strong style="font-size:0.84rem">${esc(lw.name || "Treino Quíron")}</strong>
          ${lw.estimated_duration_min ? `<span class="m-badge info">~${lw.estimated_duration_min} min</span>` : ""}
        </div>
        ${lw.rationale ? `<div class="m-xs">${esc(lw.rationale)}</div>` : ""}
        <ul class="m-chat-workout-list">
          ${exs.slice(0, 8).map((e) => {
            const target = (e.target_min && e.target_max && e.target_min !== e.target_max) ? `${e.target_min}–${e.target_max}` : (e.target_max || e.target_min || e.reps || 10);
            const unit = e.metric_type === "tempo_seg" ? "s" : "r";
            return `<li><strong>${esc(e.exercise_name || e.exercise_id)}</strong> — ${e.sets || 3}×${target}${unit}</li>`;
          }).join("")}
        </ul>
        <button type="button" class="primary small" style="width:100%;justify-content:center" onclick="MaestriFab.launchLiveWorkout(${idx})">
          Abrir na tela de Treinos
        </button>
      </div>
    `;
  }

  function renderMessage(m, idx, totalLen) {
    const { esc } = MaestriAPI;
    if (m.role === "user") {
      return `<div class="m-chat-msg is-user"><div class="m-chat-bubble">${esc(m.content)}</div></div>`;
    }

    const actions = Array.isArray(m.actions) ? m.actions : [];
    const highlights = Array.isArray(m.highlights) ? m.highlights : [];
    const followUps = Array.isArray(m.follow_ups) ? m.follow_ups : [];
    const hasPending = actions.some((a) => a.pending && !a.executed);
    const liveWorkout = !hasPending ? (m._live_workout || extractLiveWorkout(null, m)) : null;
    const recBlends = Array.isArray(m._recommended_blends) ? m._recommended_blends : [];
    const fallbackTeaIds = recBlends.length ? [] : extractMentionedBlendIds(m.content);
    const teaCardsHtml = renderRecommendedTeasCard(recBlends, fallbackTeaIds);

    const actionsHtml = actions.length ? `
      <div class="m-chat-actions-box">
        <div class="m-row-between" style="margin-bottom:2px">
          <span class="m-xs" style="font-weight:700;color:${hasPending ? "var(--accent)" : "var(--muted)"}">
            ${hasPending ? "Confirmação necessária antes de alterar:" : "Alterações:"}
          </span>
          ${hasPending ? `<span class="m-badge warn">${actions.filter((a) => a.pending).length} pendente(s)</span>` : ""}
        </div>

        ${actions.map((a, aIdx) => {
          const badge = actionBadgeMeta(a.type);
          const paramLine = summarizeParams(a.params);
          if (a.pending && !a.executed) {
            return `
              <label class="m-chat-act-check">
                <input type="checkbox" name="qAct_${idx}" value="${aIdx}" checked />
                <div style="flex:1;min-width:0">
                  <div class="m-row" style="gap:5px">
                    <span class="m-badge ${badge.cls}">${badge.label}</span>
                    <strong>${esc(a.summary || a.type)}</strong>
                  </div>
                  ${paramLine ? `<div class="m-chat-act-params">${esc(paramLine)}</div>` : ""}
                </div>
              </label>
            `;
          }
          const statusCls = a.cancelled ? "" : (a.ok ? "ok" : "err");
          const statusLbl = a.cancelled ? "Cancelada" : (a.ok ? "Aplicada" : "Erro");
          return `
            <div class="m-chat-act-chip ${statusCls}">
              <span class="m-badge ${statusCls}">${statusLbl}</span>
              <div>
                <div>${esc(a.summary || a.type)}</div>
                ${a.error ? `<div class="m-xs" style="color:var(--red)">${esc(a.error)}</div>` : ""}
              </div>
            </div>
          `;
        }).join("")}

        ${hasPending ? `
          <div class="m-row" style="gap:6px;margin-top:4px">
            <button type="button" class="small primary" style="flex:1;justify-content:center"
              onclick="MaestriFab.executePendingActions(${idx})">
              Confirmar e Aplicar
            </button>
            <button type="button" class="small" onclick="MaestriFab.cancelPendingActions(${idx})">
              Cancelar
            </button>
          </div>
        ` : ""}
      </div>
    ` : "";

    const hlHtml = highlights.length ? `<ul class="m-chat-hl">${highlights.map((h) => `<li>${esc(h)}</li>`).join("")}</ul>` : "";

    const fuHtml = (followUps.length && idx === totalLen - 1 && !st.busy) ? `
      <div class="m-chat-followups">
        ${followUps.map((f) => `<button type="button" class="m-chat-chip" data-prompt="${esc(f)}" onclick="MaestriFab.sendMessage(this.dataset.prompt)">${esc(f)}</button>`).join("")}
      </div>
    ` : "";

    return `
      <div class="m-chat-msg is-ai">
        <div class="m-chat-bubble">
          ${m._error ? `<div class="m-ai-notice" style="margin-bottom:6px">${esc(m._error)}</div>` : ""}
          <div style="white-space:pre-wrap;line-height:1.5">${formatChatText(m.content)}</div>
          ${hlHtml}
          ${teaCardsHtml}
          ${liveWorkout ? renderLiveWorkoutCard(liveWorkout, idx) : ""}
          ${actionsHtml}
          ${m.model_used ? `<div class="m-xs" style="margin-top:6px;opacity:0.65">${esc(m.model_used)}</div>` : ""}
        </div>
        ${fuHtml}
      </div>
    `;
  }

  function render() {
    const drawer = document.getElementById("maestriDrawer");
    if (!drawer) return;
    const prevBox = document.getElementById("mDrawerMessages");
    const prevScrollTop = prevBox ? prevBox.scrollTop : null;
    const prevInp = document.getElementById("mDrawerInput");
    const prevInputVal = prevInp ? prevInp.value : "";
    const hadInputFocus = Boolean(prevInp && document.activeElement === prevInp);

    const { esc } = MaestriAPI;
    const configured = Boolean(MaestriAPI.state.aiConfigured);
    const prompts = MODE_PROMPTS[st.mode] || MODE_PROMPTS.geral;
    const msgs = currentMessages();
    const modeLabel = MODE_LABELS[st.mode] || st.mode;

    const brandUrl = (window.MaestriAPI && MaestriAPI.brandIconUrl)
      ? MaestriAPI.brandIconUrl()
      : "/static/brand/quiron-light-sage.png?v=20261216a";

    drawer.innerHTML = `
      <div class="m-drawer-head">
        <div class="m-row" style="gap:8px">
          <span class="q-avatar"><img data-quiron-brand src="${brandUrl}" alt="Quíron" class="q-brand-img" /></span>
          <strong style="font-size:0.96rem">Quíron</strong>
          <span class="m-badge ${configured ? "ok" : "warn"}">
            ${configured ? "Online" : "Offline"}
          </span>
        </div>
        <div class="m-row" style="gap:5px">
          <button type="button" class="small ghost" title="Limpar conversa de ${esc(modeLabel)}" onclick="MaestriFab.clearChat()">Limpar</button>
          <button type="button" class="small ghost" title="Fechar (Esc)" onclick="MaestriFab.close()">Fechar</button>
        </div>
      </div>

      <div class="m-drawer-modes">
        ${MODES.map((m) => {
          const count = (st.messagesByMode[m.id] || []).length;
          return `
            <button type="button" class="m-drawer-mode-btn ${st.mode === m.id ? "active" : ""}" onclick="MaestriFab.setMode('${m.id}')">
              ${m.label}${count ? `<span class="m-drawer-mode-badge">(${count})</span>` : ""}
            </button>
          `;
        }).join("")}
      </div>

      ${st.focusLabel ? `
        <div class="m-drawer-focus">
          <span>Assunto: <strong>${esc(st.focusLabel)}</strong></span>
          <button type="button" class="small ghost" onclick="MaestriFab.clearFocus()">Limpar</button>
        </div>
      ` : ""}

      <div class="m-drawer-messages" id="mDrawerMessages">
        ${!st.loadedByMode[st.mode] ? `
          ${MaestriAPI.skeletonHtml(2)}
        ` : (msgs.length ? msgs.map((m, idx) => renderMessage(m, idx, msgs.length)).join("") : `
          <div class="m-drawer-welcome">
            <span class="q-avatar lg"><img data-quiron-brand src="${brandUrl}" alt="Quíron" class="q-brand-img" /></span>
            <div>
              <strong>Quíron · ${esc(modeLabel)}</strong>
              <p class="m-xs" style="margin:5px 0 0;line-height:1.5">
                Conversa dedicada a <strong>${esc(modeLabel)}</strong>. Qualquer alteração no app só é aplicada depois da sua confirmação.
              </p>
            </div>
          </div>
        `)}
        ${st.busy ? `<div class="m-chat-msg is-ai"><div class="m-chat-bubble m-muted">Analisando seus dados...</div></div>` : ""}
      </div>

      <div class="m-drawer-quick">
        ${prompts.map((p) => `
          <button type="button" class="m-chat-chip" ${st.busy ? "disabled" : ""}
            data-prompt="${esc(p.text)}" onclick="MaestriFab.sendMessage(this.dataset.prompt)">${esc(p.label)}</button>
        `).join("")}
      </div>

      <form class="m-drawer-form" onsubmit="event.preventDefault(); MaestriFab.sendMessage();">
        <button type="button" class="small" title="Ler cupom fiscal"
          onclick="MaestriFab.close(); if(window.MaestriCopilot) MaestriCopilot.openReceiptModal({ source: 'copilot' });">Nota</button>
        <input type="text" id="mDrawerInput" placeholder="Pergunte ou peça um ajuste (${esc(modeLabel)})..." ${st.busy ? "disabled" : ""} />
        <button type="submit" class="primary small" ${st.busy ? "disabled" : ""}>Enviar</button>
      </form>
    `;

    const newBox = document.getElementById("mDrawerMessages");
    if (newBox && prevScrollTop !== null) {
      newBox.scrollTop = prevScrollTop;
    }
    const newInp = document.getElementById("mDrawerInput");
    if (newInp && prevInputVal) {
      newInp.value = prevInputVal;
      if (hadInputFocus) newInp.focus();
    }
  }

  function init() {
    ensureDom();
    window.addEventListener("maestri:ai-status", () => { if (st.open) render(); });
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else setTimeout(init, 0);

  window.MaestriFab = {
    open,
    close,
    toggle,
    setMode,
    clearFocus,
    clearChat,
    sendMessage,
    executePendingActions,
    cancelPendingActions,
    launchLiveWorkout,
    openTeaInAlbum,
    brewTeaFromChat,
  };
})();
