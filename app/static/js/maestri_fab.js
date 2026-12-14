/* ==========================================================================
   Quíron AI — Co-Piloto Agêntico Flutuante (FAB + Drawer com Chat Isolado
   por Modo + Autonomia + Ação start_live_workout direto na aba Treinos)
   ========================================================================== */
(function () {
  "use strict";

  const MODES = [
    { id: "geral", icon: "🧠", label: "Geral" },
    { id: "treino", icon: "🏋️", label: "Treino" },
    { id: "nutricao", icon: "🥗", label: "Nutrição" },
    { id: "chadex", icon: "🍵", label: "CháDex" },
    { id: "executivo", icon: "📊", label: "Metas" },
  ];

  const MODE_LABELS = Object.fromEntries(MODES.map((m) => [m.id, m.label]));

  const MODE_PROMPTS = {
    geral: [
      { label: "📊 Panorama do dia", text: "Faça um diagnóstico rápido do meu dia hoje (peso, dieta, treinos e chás) e me diga a prioridade #1." },
      { label: "💧 +500ml água", text: "Registra +500ml de água agora para mim." },
      { label: "🥗 Cadastrar alimento", text: "Quero cadastrar um novo alimento na base. Pergunte qual ou me diga o que precisa." },
    ],
    treino: [
      { label: "⚡ Montar treino agora", text: "Monte um treino de calistenia com bands adaptado para hoje (~40 min) usando meus equipamentos disponíveis e abra na tela de execução." },
      { label: "🌧️ Plano B Dia de Chuva", text: "Está chovendo hoje. Monte um circuito indoor de 25 min com bands e abra pronto para eu executar agora." },
      { label: "🌳 Evoluir nas Skill Trees", text: "Analise minhas 7 árvores de progressão e últimas sessões (P e E) e sugira qual skill devo priorizar nas próximas 4 semanas." },
      { label: "📈 Revisão P/E vs Dieta", text: "Cruze minha curva de peso normalizado, adesão à dieta e performance (P/E e volume) desta semana." },
    ],
    nutricao: [
      { label: "🍠 Cadastrar novo alimento", text: "Cadastre Batata Doce Cozida (Feira, R$ 6,50/kg) com macros TACO/TBCA na base de alimentos." },
      { label: "💸 Bater proteína barato", text: "Analise minha dieta de hoje e sugira ajustes econômicos para bater proteína gastando menos." },
      { label: "🧪 Corrigir micros em atenção", text: "Quais micronutrientes estão abaixo de 75% hoje e qual microajuste barato resolve?" },
    ],
    chadex: [
      { label: "🍵 Blend ideal agora", text: "Qual blend do meu estoque devo preparar agora respeitando o horário e o corte de cafeína?" },
      { label: "👑 Criar Boss Blend novo", text: "Crie e salve no meu CháDex um Boss Blend inédito zero cafeína usando os potinhos que tenho em estoque." },
    ],
    executivo: [
      { label: "⚖️ Avaliar ritmo do cutting", text: "Cruze minha curva de peso 7d/EMA, adesão à dieta e treinos da semana e diga se devo manter ou ajustar o modo de dieta." },
      { label: "🎯 Revisar meta Carnaval 2027", text: "Analise meu saldo até a meta de 73 kg para o Carnaval 2027 e o ritmo semanal necessário." },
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

  const st = {
    open: false,
    mode: "geral",
    autoExecute: true,
    busy: false,
    messagesByMode: {
      geral: [],
      treino: [],
      nutricao: [],
      chadex: [],
      executivo: [],
    },
    loadedByMode: {},
    focusContext: null,
    focusLabel: "",
  };

  function currentMessages() {
    if (!Array.isArray(st.messagesByMode[st.mode])) {
      st.messagesByMode[st.mode] = [];
    }
    return st.messagesByMode[st.mode];
  }

  function extractLiveWorkout(res, msg) {
    const candidates = [
      res && res.live_workout,
      msg && msg.live_workout,
      msg && msg._live_workout,
    ];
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
      if (c && typeof c === "object" && Array.isArray(c.exercises) && c.exercises.length > 0) {
        return c;
      }
    }
    return null;
  }

  function ensureDom() {
    if (document.getElementById("maestriFabBtn")) return;

    const fab = document.createElement("button");
    fab.id = "maestriFabBtn";
    fab.type = "button";
    fab.className = "m-fab";
    fab.setAttribute("aria-label", "Abrir Quíron AI");
    fab.innerHTML = `
      <span class="m-fab-ico">🏹</span>
      <span class="m-fab-text">Quíron AI</span>
      <span class="m-fab-dot" data-ai-status-dot></span>
    `;
    fab.addEventListener("click", () => toggle());
    document.body.appendChild(fab);

    const backdrop = document.createElement("div");
    backdrop.id = "maestriDrawerBackdrop";
    backdrop.className = "m-drawer-backdrop";
    backdrop.addEventListener("click", (e) => {
      if (e.target === backdrop) close();
    });

    const drawer = document.createElement("aside");
    drawer.id = "maestriDrawer";
    drawer.className = "m-drawer";
    drawer.setAttribute("role", "dialog");
    drawer.setAttribute("aria-label", "Quíron AI");
    backdrop.appendChild(drawer);
    document.body.appendChild(backdrop);

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && st.open) close();
    });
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
      const res = await MaestriAPI.fetchJson(
        `/api/maestri/ai/chat/history?mode=${encodeURIComponent(targetMode)}&limit=40`
      );
      const raw = Array.isArray(res.messages) ? res.messages : [];
      // Isola defensivamente apenas mensagens do modo selecionado caso o backend antigo retorne mista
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
    if (bd) bd.classList.add("open");

    if (!st.loadedByMode[st.mode]) {
      render();
      await loadHistory(st.mode);
    }
    render();
    scrollBottom();

    if (opts.prefill) {
      const inp = document.getElementById("mDrawerInput");
      if (inp) {
        inp.value = opts.prefill;
        inp.focus();
      }
      if (opts.autoSend) {
        sendMessage(opts.prefill);
      }
    } else {
      const inp = document.getElementById("mDrawerInput");
      if (inp) setTimeout(() => inp.focus(), 60);
    }
  }

  function close() {
    st.open = false;
    const bd = document.getElementById("maestriDrawerBackdrop");
    if (bd) bd.classList.remove("open");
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

  function toggleAutoExecute() {
    st.autoExecute = !st.autoExecute;
    render();
  }

  function clearFocus() {
    st.focusContext = null;
    st.focusLabel = "";
    render();
  }

  function scrollBottom() {
    setTimeout(() => {
      const box = document.getElementById("mDrawerMessages");
      if (box) box.scrollTop = box.scrollHeight;
    }, 30);
  }

  async function clearChat() {
    const modeName = MODE_LABELS[st.mode] || st.mode;
    if (!confirm(`Limpar apenas o histórico da conversa "${modeName}" do Quíron AI?`)) return;
    try {
      await MaestriAPI.fetchJson(`/api/maestri/ai/chat/history?mode=${encodeURIComponent(st.mode)}`, {
        method: "DELETE",
      });
      st.messagesByMode[st.mode] = [];
      st.loadedByMode[st.mode] = true;
      render();
      MaestriAPI.showToast(`Conversa de ${modeName} limpa.`, "ok");
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  async function launchLiveWorkout(msgIdx) {
    const msgs = currentMessages();
    const msg = msgs[msgIdx];
    const lw = msg && (msg._live_workout || extractLiveWorkout(null, msg));
    if (!lw) {
      MaestriAPI.showToast("Treino não encontrado nesta mensagem.", "warn");
      return;
    }
    close();
    if (window.MaestriAPI) {
      MaestriAPI.switchTab("workouts");
    }
    if (window.MaestriWorkouts && typeof window.MaestriWorkouts.loadLiveWorkout === "function") {
      await window.MaestriWorkouts.loadLiveWorkout(lw);
    } else {
      MaestriAPI.showToast("Módulo de Treinos carregando...", "info");
      setTimeout(() => {
        if (window.MaestriWorkouts && window.MaestriWorkouts.loadLiveWorkout) {
          window.MaestriWorkouts.loadLiveWorkout(lw);
        }
      }, 450);
    }
  }

  async function executePendingActions(msgIdx) {
    const msgs = currentMessages();
    const msg = msgs[msgIdx];
    if (!msg || !Array.isArray(msg.actions)) return;
    const pending = msg.actions.filter((a) => a.pending && !a.executed);
    if (!pending.length) return;
    try {
      MaestriAPI.showToast("Executando ações no Quíron...", "info");
      const res = await MaestriAPI.fetchJson("/api/maestri/ai/chat/execute", {
        method: "POST",
        body: { actions: pending },
      });
      msg.actions = res.results || msg.actions;
      const lw = extractLiveWorkout(res, msg);
      if (lw) msg._live_workout = lw;
      render();
      refreshActiveModule();
      const okCount = (res.results || []).filter((r) => r.ok).length;
      MaestriAPI.showToast(`${okCount} ação(ões) executada(s) com sucesso!`, "ok");
    } catch (err) {
      MaestriAPI.showToast(`Erro ao executar ações: ${err.message}`, "err");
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
      role: "user",
      mode: targetMode,
      content: text,
      actions: [],
      highlights: [],
      follow_ups: [],
      created_at: new Date().toISOString(),
    });
    render();
    scrollBottom();

    try {
      const res = await MaestriAPI.fetchJson("/api/maestri/ai/chat", {
        method: "POST",
        body: {
          message: text,
          mode: targetMode,
          auto_execute: st.autoExecute,
          active_tab: (window.MaestriAPI && MaestriAPI.state.activeTab) || "scale",
          focus_context: st.focusContext,
        },
      });
      if (res && res.message) {
        if (res.error) res.message._error = res.error;
        if (res.offline) res.message._offline = true;
        const lw = extractLiveWorkout(res, res.message);
        if (lw) res.message._live_workout = lw;
        st.messagesByMode[targetMode].push(res.message);
      }
      if (res && res.mutated) {
        refreshActiveModule();
        const okCount = ((res.message && res.message.actions) || []).filter((a) => a.ok && a.executed).length;
        if (okCount > 0) {
          MaestriAPI.showToast(`🏹 Quíron AI executou ${okCount} alteração(ões)!`, "ok");
        }
      }
      if (res && extractLiveWorkout(res, res.message)) {
        MaestriAPI.showToast("🏋️ Treino montado pelo Quíron AI! Clique em 'Iniciar Treino Agora'.", "ok");
      }
    } catch (err) {
      st.messagesByMode[targetMode].push({
        role: "assistant",
        mode: targetMode,
        content: `Não consegui concluir agora: ${err.message}`,
        actions: [],
        highlights: [],
        follow_ups: [],
        _offline: true,
      });
    } finally {
      st.busy = false;
      render();
      scrollBottom();
    }
  }

  function formatChatText(raw) {
    const safe = MaestriAPI.esc(raw || "");
    return safe
      .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
      .replace(/`([^`]+)`/g, "<code>$1</code>");
  }

  function renderLiveWorkoutCard(lw, idx) {
    const { esc } = MaestriAPI;
    const exs = Array.isArray(lw.exercises) ? lw.exercises : [];
    return `
      <div class="m-chat-workout-card">
        <div class="m-row-between">
          <strong style="font-size:0.84rem;color:#e0f2fe">🏋️ ${esc(lw.name || "Treino Quíron")}</strong>
          ${lw.estimated_duration_min ? `<span class="m-badge info">~${lw.estimated_duration_min} min</span>` : ""}
        </div>
        ${lw.rationale ? `<div class="m-xs" style="color:#cbd5e1">${esc(lw.rationale)}</div>` : ""}
        <ul class="m-chat-workout-list">
          ${exs.slice(0, 8).map((e) => {
            const target = (e.target_min && e.target_max && e.target_min !== e.target_max)
              ? `${e.target_min}–${e.target_max}`
              : (e.target_max || e.target_min || e.reps || 10);
            const unit = e.metric_type === "tempo_seg" ? "s" : "r";
            const bandTxt = (e.band_mode && e.band_mode !== "nenhum")
              ? ` • ${e.band_mode}${e.band_id ? ` (${e.band_id})` : ""}`
              : "";
            return `<li><strong>${esc(e.exercise_name || e.exercise_id)}</strong> — ${e.sets || 3}×${target}${unit}${esc(bandTxt)}</li>`;
          }).join("")}
          ${exs.length > 8 ? `<li>+${exs.length - 8} exercício(s)...</li>` : ""}
        </ul>
        <button type="button" class="primary small" style="width:100%;justify-content:center;font-weight:700"
          onclick="MaestriFab.launchLiveWorkout(${idx})">
          ▶ Iniciar Treino Agora
        </button>
      </div>
    `;
  }

  function renderMessage(m, idx, totalLen) {
    const { esc } = MaestriAPI;
    const isUser = m.role === "user";
    if (isUser) {
      return `
        <div class="m-chat-msg is-user">
          <div class="m-chat-bubble">${esc(m.content)}</div>
        </div>
      `;
    }

    const actions = Array.isArray(m.actions) ? m.actions : [];
    const highlights = Array.isArray(m.highlights) ? m.highlights : [];
    const followUps = Array.isArray(m.follow_ups) ? m.follow_ups : [];
    const hasPending = actions.some((a) => a.pending && !a.executed);
    const liveWorkout = m._live_workout || extractLiveWorkout(null, m);

    const actionsHtml = actions.length ? `
      <div class="m-chat-actions-box">
        <div class="m-xs" style="font-weight:700;color:#c4b5fd;margin-bottom:4px">
          ${hasPending ? "⚡ Ações propostas (aguardando confirmação):" : "⚡ Ações executadas automaticamente:"}
        </div>
        ${actions.map((a) => {
          const ico = a.pending && !a.executed ? "🕒" : (a.ok ? "✅" : "⚠️");
          const cls = a.pending && !a.executed ? "pending" : (a.ok ? "ok" : "err");
          return `
            <div class="m-chat-act-chip ${cls}">
              <span>${ico}</span>
              <div>
                <div>${esc(a.summary || a.type)}</div>
                ${a.error ? `<div class="m-xs" style="color:#fca5a5">${esc(a.error)}</div>` : ""}
              </div>
            </div>
          `;
        }).join("")}
        ${hasPending ? `
          <button type="button" class="small btn-ok" style="margin-top:6px;width:100%;justify-content:center"
            onclick="MaestriFab.executePendingActions(${idx})">
            ⚡ Aprovar e Executar Agora
          </button>
        ` : ""}
      </div>
    ` : "";

    const hlHtml = highlights.length ? `
      <ul class="m-chat-hl">
        ${highlights.map((h) => `<li>${esc(h)}</li>`).join("")}
      </ul>
    ` : "";

    const fuHtml = (followUps.length && idx === totalLen - 1 && !st.busy) ? `
      <div class="m-chat-followups">
        ${followUps.map((f) => `
          <button type="button" class="m-chat-chip" data-prompt="${esc(f)}" onclick="MaestriFab.sendMessage(this.dataset.prompt)">${esc(f)}</button>
        `).join("")}
      </div>
    ` : "";

    return `
      <div class="m-chat-msg is-ai">
        <div class="m-chat-bubble">
          ${m._error ? `<div class="m-ai-notice" style="margin-bottom:6px">${esc(m._error)}</div>` : ""}
          <div style="white-space:pre-wrap;line-height:1.48">${formatChatText(m.content)}</div>
          ${hlHtml}
          ${liveWorkout ? renderLiveWorkoutCard(liveWorkout, idx) : ""}
          ${actionsHtml}
          ${m.model_used ? `<div class="m-xs" style="margin-top:6px;opacity:0.75">✨ ${esc(m.model_used)}</div>` : ""}
        </div>
        ${fuHtml}
      </div>
    `;
  }

  function render() {
    const drawer = document.getElementById("maestriDrawer");
    if (!drawer) return;
    const { esc } = MaestriAPI;
    const configured = Boolean(MaestriAPI.state.aiConfigured);
    const prompts = MODE_PROMPTS[st.mode] || MODE_PROMPTS.geral;
    const msgs = currentMessages();
    const modeLabel = MODE_LABELS[st.mode] || st.mode;

    drawer.innerHTML = `
      <div class="m-drawer-head">
        <div class="m-row" style="gap:8px">
          <strong style="font-size:0.98rem">🏹 Quíron AI</strong>
          <span class="m-badge ${configured ? "ok" : "warn"}" style="font-size:0.68rem">
            ${configured ? "● Online" : "○ Sem Chave"}
          </span>
        </div>
        <div class="m-row" style="gap:5px">
          <button type="button" class="small ${st.autoExecute ? "btn-ok" : ""}"
            title="Quando ativo, o Quíron AI executa criações e edições automaticamente no banco"
            onclick="MaestriFab.toggleAutoExecute()">
            ${st.autoExecute ? "⚡ Autônomo" : "👁️ Sugerir"}
          </button>
          <button type="button" class="small" title="Limpar conversa de ${esc(modeLabel)}" onclick="MaestriFab.clearChat()">🗑️</button>
          <button type="button" class="small" title="Fechar (Esc)" onclick="MaestriFab.close()">✕</button>
        </div>
      </div>

      <div class="m-drawer-modes">
        ${MODES.map((m) => {
          const count = (st.messagesByMode[m.id] || []).length;
          return `
            <button type="button" class="m-drawer-mode-btn ${st.mode === m.id ? "active" : ""}"
              onclick="MaestriFab.setMode('${m.id}')">
              ${m.icon} ${m.label}${count ? `<span class="m-drawer-mode-badge">(${count})</span>` : ""}
            </button>
          `;
        }).join("")}
      </div>

      ${st.focusLabel ? `
        <div class="m-drawer-focus">
          <span>🎯 Contexto ativo: <strong>${esc(st.focusLabel)}</strong></span>
          <button type="button" class="small" onclick="MaestriFab.clearFocus()">✕</button>
        </div>
      ` : ""}

      <div class="m-drawer-messages" id="mDrawerMessages">
        ${!st.loadedByMode[st.mode] ? `
          <div class="m-loading">Carregando conversa isolada (${esc(modeLabel)})...</div>
        ` : (msgs.length ? msgs.map((m, idx) => renderMessage(m, idx, msgs.length)).join("") : `
          <div class="m-drawer-welcome">
            <div style="font-size:1.5rem;margin-bottom:6px">🏹</div>
            <strong>Quíron AI • Modo ${esc(modeLabel)}</strong>
            <p class="m-xs" style="margin:6px 0 0;line-height:1.5">
              Conversa 100% isolada para <strong>${esc(modeLabel)}</strong>. Peça análises, crie/edite registros ou monte um treino ao vivo com bands para iniciar agora.
            </p>
          </div>
        `)}
        ${st.busy ? `
          <div class="m-chat-msg is-ai">
            <div class="m-chat-bubble m-muted">⏳ Pensando e verificando seus dados de ${esc(modeLabel)}...</div>
          </div>
        ` : ""}
      </div>

      <div class="m-drawer-quick">
        ${prompts.map((p) => `
          <button type="button" class="m-chat-chip" ${st.busy ? "disabled" : ""}
            data-prompt="${esc(p.text)}" onclick="MaestriFab.sendMessage(this.dataset.prompt)">${esc(p.label)}</button>
        `).join("")}
      </div>

      <form class="m-drawer-form" onsubmit="event.preventDefault(); MaestriFab.sendMessage();">
        <button type="button" class="small" title="Importar Cupom Fiscal (Foto)"
          onclick="MaestriFab.close(); if(window.MaestriCopilot) MaestriCopilot.openReceiptModal({ source: 'copilot' });">📸</button>
        <input type="text" id="mDrawerInput" placeholder="Pergunte ou peça uma ação ao Quíron (${esc(modeLabel)})..." ${st.busy ? "disabled" : ""} />
        <button type="submit" class="primary small" ${st.busy ? "disabled" : ""}>Enviar</button>
      </form>
    `;
  }

  function init() {
    ensureDom();
    window.addEventListener("maestri:ai-status", () => {
      if (st.open) render();
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    setTimeout(init, 0);
  }

  window.MaestriFab = {
    open,
    close,
    toggle,
    setMode,
    toggleAutoExecute,
    clearFocus,
    clearChat,
    sendMessage,
    executePendingActions,
    launchLiveWorkout,
  };
})();
