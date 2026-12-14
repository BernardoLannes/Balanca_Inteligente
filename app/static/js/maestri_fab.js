/* ==========================================================================
   Co-Piloto Agêntico Flutuante Maestri (FAB + Drawer Multi-Modo + Autonomia)
   Disponível em todas as abas; executa ações reais em Treinos, Nutrição,
   Biometria e CháDex e atualiza a tela instantaneamente.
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

  const MODE_PROMPTS = {
    geral: [
      { label: "📊 Panorama do dia", text: "Faça um diagnóstico rápido do meu dia hoje (peso, dieta, treinos e chás) e me diga a prioridade #1." },
      { label: "💧 +500ml água", text: "Registra +500ml de água agora para mim." },
      { label: "🥗 Cadastrar alimento", text: "Quero cadastrar um novo alimento na base. Pergunte qual ou me diga o que precisa." },
    ],
    treino: [
      { label: "🏋️ Planejar treino de hoje", text: "Analise minhas últimas sessões (P e E) e monte o foco exato de repetições e execução para o meu treino de hoje." },
      { label: "➕ Novo exercício + template", text: "Crie o exercício Barra Australiana (3x12, costas/bíceps, foco escapular) e adicione no template Superiores Completo + Core." },
      { label: "✏️ Renomear última sessão", text: "Analise minha última sessão registrada e sugira/atualize um título mais descritivo refletindo o foco técnico dela." },
      { label: "🔄 Evoluir meu template", text: "Revise meus templates de calistenia e sugira ajustes ou novos exercícios para melhorar equilíbrio muscular e maestria." },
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
    loaded: false,
    messages: [],
    focusContext: null,
    focusLabel: "",
  };

  function ensureDom() {
    if (document.getElementById("maestriFabBtn")) return;

    const fab = document.createElement("button");
    fab.id = "maestriFabBtn";
    fab.type = "button";
    fab.className = "m-fab";
    fab.setAttribute("aria-label", "Abrir Quíron");
    fab.innerHTML = `
      <span class="m-fab-ico">🏹</span>
      <span class="m-fab-text">Quíron</span>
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
    drawer.setAttribute("aria-label", "Quíron");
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

  async function loadHistory() {
    try {
      const res = await MaestriAPI.fetchJson("/api/maestri/ai/chat/history?limit=40");
      st.messages = Array.isArray(res.messages) ? res.messages : [];
      st.loaded = true;
    } catch (_) {
      st.messages = [];
    }
  }

  async function open(opts = {}) {
    ensureDom();
    if (opts.mode) {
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
    if (!st.loaded) await loadHistory();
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

  function setMode(mode) {
    st.mode = mode;
    render();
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
    if (!confirm("Limpar o histórico da conversa com Quíron?")) return;
    try {
      await MaestriAPI.fetchJson("/api/maestri/ai/chat/history", { method: "DELETE" });
      st.messages = [];
      render();
      MaestriAPI.showToast("Conversa limpa.", "ok");
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  async function executePendingActions(msgIdx) {
    const msg = st.messages[msgIdx];
    if (!msg || !Array.isArray(msg.actions)) return;
    const pending = msg.actions.filter((a) => a.pending && !a.executed);
    if (!pending.length) return;
    try {
      MaestriAPI.showToast("Executando ações...", "info");
      const res = await MaestriAPI.fetchJson("/api/maestri/ai/chat/execute", {
        method: "POST",
        body: { actions: pending },
      });
      msg.actions = res.results || msg.actions;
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

    if (inp) inp.value = "";
    st.busy = true;
    st.messages.push({
      role: "user",
      mode: st.mode,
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
          mode: st.mode,
          auto_execute: st.autoExecute,
          active_tab: (window.MaestriAPI && MaestriAPI.state.activeTab) || "scale",
          focus_context: st.focusContext,
        },
      });
      if (res && res.message) {
        if (res.error) res.message._error = res.error;
        if (res.offline) res.message._offline = true;
        st.messages.push(res.message);
      }
      if (res && res.mutated) {
        refreshActiveModule();
        const okCount = ((res.message && res.message.actions) || []).filter((a) => a.ok && a.executed).length;
        if (okCount > 0) {
          MaestriAPI.showToast(`🏹 Quíron executou ${okCount} alteração(ões) no app!`, "ok");
        }
      }
    } catch (err) {
      st.messages.push({
        role: "assistant",
        mode: st.mode,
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

  function renderMessage(m, idx) {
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

    const fuHtml = (followUps.length && idx === st.messages.length - 1 && !st.busy) ? `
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

    drawer.innerHTML = `
      <div class="m-drawer-head">
        <div class="m-row" style="gap:8px">
          <strong style="font-size:0.98rem">🏹 Quíron</strong>
          <span class="m-badge ${configured ? "ok" : "warn"}" style="font-size:0.68rem">
            ${configured ? "● Online" : "○ Sem Chave"}
          </span>
        </div>
        <div class="m-row" style="gap:5px">
          <button type="button" class="small ${st.autoExecute ? "btn-ok" : ""}"
            title="Quando ativo, a IA executa criações e edições automaticamente no banco"
            onclick="MaestriFab.toggleAutoExecute()">
            ${st.autoExecute ? "⚡ Autônomo" : "👁️ Sugerir"}
          </button>
          <button type="button" class="small" title="Limpar conversa" onclick="MaestriFab.clearChat()">🗑️</button>
          <button type="button" class="small" title="Fechar (Esc)" onclick="MaestriFab.close()">✕</button>
        </div>
      </div>

      <div class="m-drawer-modes">
        ${MODES.map((m) => `
          <button type="button" class="m-drawer-mode-btn ${st.mode === m.id ? "active" : ""}"
            onclick="MaestriFab.setMode('${m.id}')">
            ${m.icon} ${m.label}
          </button>
        `).join("")}
      </div>

      ${st.focusLabel ? `
        <div class="m-drawer-focus">
          <span>🎯 Contexto ativo: <strong>${esc(st.focusLabel)}</strong></span>
          <button type="button" class="small" onclick="MaestriFab.clearFocus()">✕</button>
        </div>
      ` : ""}

      <div class="m-drawer-messages" id="mDrawerMessages">
        ${st.messages.length ? st.messages.map((m, idx) => renderMessage(m, idx)).join("") : `
          <div class="m-drawer-welcome">
            <div style="font-size:1.5rem;margin-bottom:6px">🏹</div>
            <strong>Quíron — Mentor &amp; Estrategista</strong>
            <p class="m-xs" style="margin:6px 0 0;line-height:1.5">
              Treinador de maestria P &amp; E, nutricionista analítico e sommelier de ervas. Posso criar exercícios, alterar templates, renomear sessões, cadastrar novas comidas, ajustar metas e sugerir blends — tudo direto por aqui.
            </p>
          </div>
        `}
        ${st.busy ? `
          <div class="m-chat-msg is-ai">
            <div class="m-chat-bubble m-muted">⏳ Pensando e verificando seus dados...</div>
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
        <input type="text" id="mDrawerInput" placeholder="Ex.: Cria Barra Australiana no template, ou cadastra Batata Doce..." ${st.busy ? "disabled" : ""} />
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
  };
})();
