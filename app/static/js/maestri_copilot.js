/* ==========================================================================
   Quíron — Conversas por assunto, resumo da semana, cupom fiscal e ajustes
   ========================================================================== */
(function () {
  "use strict";

  const st = {
    config: null,
    foods: [],
    jars: [],
    briefingResult: null,
    quickResultTitle: "",
    quickResult: null,
    lastQuickCall: null,
    askQuestion: "",
    askResult: null,
    receiptPreviewUrl: "",
    receiptBase64: "",
    receiptMime: "image/jpeg",
    receiptOcr: null,
    busyAction: "",
  };

  function container() {
    return document.getElementById("view-copilot");
  }

  async function load() {
    const el = container();
    if (!el) return;
    if (!st.config) {
      el.innerHTML = MaestriAPI.skeletonHtml(3);
    }
    try {
      const [cfg, foods, jars] = await Promise.all([
        MaestriAPI.fetchJson("/api/maestri/ai/config"),
        MaestriAPI.fetchJson("/api/maestri/nutrition/foods").catch(() => []),
        MaestriAPI.fetchJson("/api/maestri/chadex/jars").catch(() => []),
      ]);
      st.config = cfg;
      st.foods = Array.isArray(foods) ? foods : (foods.items || []);
      st.jars = Array.isArray(jars) ? jars : (jars.items || []);
      MaestriAPI.state.aiConfig = cfg;
      MaestriAPI.state.aiConfigured = Boolean(cfg && cfg.configured);
      window.dispatchEvent(new CustomEvent("maestri:ai-status", { detail: { configured: MaestriAPI.state.aiConfigured, config: cfg } }));
      render();
    } catch (err) {
      el.innerHTML = `<div class="m-card"><div class="m-alert m-alert-danger">${MaestriAPI.esc(err.message)}</div></div>`;
    }
  }

  function render() {
    const el = container();
    if (!el || !st.config) return;
    const { esc, aiBtnAttrs, renderAiResultHtml, icon } = MaestriAPI;
    const cfg = st.config;
    const configured = Boolean(cfg.configured);
    const rawModels = Array.isArray(cfg.available_models) && cfg.available_models.length
      ? cfg.available_models
      : [
          { id: "gemini-2.5-flash-lite", label: "Gemini 2.5 Flash-Lite — Ultra-econômico (~R$ 0,002/msg)" },
          { id: "gemini-3.5-flash-lite", label: "Gemini 3.5 Flash-Lite — Econômico recomendado (~R$ 0,006/msg)" },
          { id: "gemini-2.5-flash", label: "Gemini 2.5 Flash — Intermediário (~R$ 0,012/msg)" },
          { id: "gemini-3.5-flash", label: "Gemini 3.5 Flash — Mais capaz (~R$ 0,025/msg)" },
        ];
    const usage = cfg.usage || { today: { calls: 0, total_tokens: 0, est_cost_brl: 0 }, last_30d: { calls: 0, total_tokens: 0, est_cost_brl: 0 } };
    const isExpensive = (m) => /pro|hydrogen|neon|carbon|3\.5-flash$|3\.8-flash/i.test(String(m || ""));
    const usingExpensiveModel = isExpensive(cfg.model_fast) || isExpensive(cfg.model_deep);
    const fmtCost = (v) => `R$ ${Number(v || 0).toFixed(2).replace(".", ",")}`;

    const normalizeModels = (list, currentId) => {
      const seen = new Set();
      const out = [];
      for (const item of list) {
        const id = typeof item === "string" ? item : item.id;
        const label = typeof item === "string" ? item : (item.label || item.id);
        if (id && !seen.has(id)) {
          seen.add(id);
          out.push({ id, label });
        }
      }
      if (currentId && !seen.has(currentId)) {
        out.push({ id: currentId, label: `${currentId} (Personalizado)` });
      }
      return out;
    };
    const fastOpts = normalizeModels(rawModels, cfg.model_fast);
    const deepOpts = normalizeModels(rawModels, cfg.model_deep);

    el.innerHTML = `
      <div class="m-stack">
        <!-- 1. Conversas por assunto -->
        <div class="m-card">
          <div class="m-card-head">
            <div class="m-row" style="gap:12px;align-items:center">
              <span class="q-avatar lg"><img data-quiron-brand src="${MaestriAPI.brandIconUrl()}" alt="Quíron" class="q-brand-img" /></span>
              <div>
                <h2>Conversar com o Quíron</h2>
                <div class="m-xs">Cada assunto guarda sua própria conversa e sempre pede confirmação antes de alterar qualquer dado.</div>
              </div>
            </div>
            <div class="m-row">
              ${configured
                ? `<span class="m-badge ok">Conectado</span>`
                : `<span class="m-badge warn">Sem chave configurada</span>`
              }
            </div>
          </div>

          ${!configured ? `
            <div class="m-alert m-alert-warn" style="margin-bottom:14px">
              <div>Adicione sua chave nas configurações abaixo para ativar as respostas do assistente. Enquanto isso, todo o restante do aplicativo segue funcionando normalmente.</div>
            </div>
          ` : ""}

          <div class="m-row" style="gap:8px">
            <button type="button" class="primary" onclick="MaestriFab && MaestriFab.open({ mode: 'geral' })">Conversa geral</button>
            <button type="button" onclick="MaestriFab && MaestriFab.open({ mode: 'treino' })">Treinos</button>
            <button type="button" onclick="MaestriFab && MaestriFab.open({ mode: 'nutricao' })">Alimentação</button>
            <button type="button" onclick="MaestriFab && MaestriFab.open({ mode: 'chadex' })">CháDex</button>
            <button type="button" onclick="MaestriFab && MaestriFab.open({ mode: 'executivo' })">Metas e corpo</button>
          </div>
        </div>

        <!-- 2. Resumo da semana + Ler cupom fiscal -->
        <div class="m-grid-2">
          <div class="m-card">
            <div class="m-card-head">
              <div>
                <h2>Resumo da semana</h2>
                <div class="m-xs">Cruza peso, alimentação, gastos e treinos dos últimos 7 dias</div>
              </div>
            </div>
            <div class="m-row" style="margin-bottom:12px">
              <button type="button" class="primary" ${aiBtnAttrs("Gerar resumo")} onclick="MaestriCopilot.runWeeklyBriefing(false)">
                ${st.busyAction === "weekly" ? "Gerando..." : "Gerar resumo da semana"}
              </button>
              <button type="button" class="small ghost" ${aiBtnAttrs("Atualizar resumo")} onclick="MaestriCopilot.runWeeklyBriefing(true)">
                Atualizar
              </button>
            </div>
            ${st.briefingResult
              ? renderAiResultHtml("Resumo da semana", st.briefingResult, { retryOnClick: "MaestriCopilot.runWeeklyBriefing(true)" })
              : `<div class="m-muted">Gere um resumo para ver o que está funcionando e 1 a 3 ajustes simples para a próxima semana.</div>`
            }
          </div>

          <div class="m-card">
            <div class="m-card-head">
              <div>
                <h2>Ler cupom fiscal</h2>
                <div class="m-xs">Atualize preços e estoque a partir de uma foto da nota</div>
              </div>
            </div>
            <div class="m-dropzone" onclick="MaestriCopilot.openReceiptModal({ source: 'copilot' })">
              <div style="margin-bottom:6px;color:var(--accent)">${icon("camera", "lg")}</div>
              <div style="font-weight:600;font-size:13.5px">Enviar foto ou fotografar nota</div>
              <div class="m-xs" style="margin-top:3px">Mercado, feira ou loja a granel</div>
            </div>
            <div class="m-row" style="justify-content:flex-end;margin-top:12px">
              <button type="button" class="small" ${aiBtnAttrs("Ler cupom fiscal")} onclick="MaestriCopilot.openReceiptModal({ source: 'copilot' })">
                Abrir leitor de nota
              </button>
            </div>
          </div>
        </div>

        <!-- 3. Atalhos rápidos (divulgação progressiva) -->
        <details class="q-disclosure" ${st.quickResult ? "open" : ""}>
          <summary>
            <span>Consultas rápidas</span>
            <span class="m-xs">Troca de alimentos, vitaminas, fome à noite e chás ${icon("chevronDown", "sm")}</span>
          </summary>
          <div class="q-disclosure-body">
            <div class="m-grid-4" style="margin-bottom:${st.quickResult ? "14px" : "0"}">
              <div class="m-card-tight m-stack" style="gap:8px">
                <strong style="font-size:13px">Troca de alimento</strong>
                <select id="cpSwapFoodSel">
                  ${st.foods.map((f) => `<option value="${esc(f.id)}">${esc(f.name)}</option>`).join("")}
                </select>
                <input type="text" id="cpSwapReason" placeholder="Motivo (opcional)" value="economizar mantendo proteína" />
                <button type="button" class="small" ${aiBtnAttrs("Sugerir troca")} onclick="MaestriCopilot.runQuickSwap()">
                  Sugerir troca
                </button>
              </div>

              <div class="m-card-tight m-stack" style="gap:8px;justify-content:space-between">
                <div>
                  <strong style="font-size:13px">Vitaminas e minerais</strong>
                  <div class="m-xs" style="margin-top:4px">Sugere ajustes simples para os nutrientes abaixo da meta.</div>
                </div>
                <button type="button" class="small" ${aiBtnAttrs("Revisar nutrientes")} onclick="MaestriCopilot.runAction('micro-optimize', { force_refresh: false }, 'Vitaminas e minerais')">
                  Revisar nutrientes
                </button>
              </div>

              <div class="m-card-tight m-stack" style="gap:8px;justify-content:space-between">
                <div>
                  <strong style="font-size:13px">Fome à noite</strong>
                  <input type="text" id="cpNightCtx" placeholder="Ex.: 22h, vontade de doce" style="margin-top:6px" />
                </div>
                <button type="button" class="small" ${aiBtnAttrs("Sugestão para fome")} onclick="MaestriCopilot.runQuickNight()">
                  Pedir sugestão
                </button>
              </div>

              <div class="m-card-tight m-stack" style="gap:8px;justify-content:space-between">
                <div>
                  <strong style="font-size:13px">Sugestão de chá</strong>
                  <input type="text" id="cpTeaGoal" placeholder="Ex.: foco, relaxar, gelado" style="margin-top:6px" />
                </div>
                <button type="button" class="small" ${aiBtnAttrs("Sugerir chá")} onclick="MaestriCopilot.runQuickTea()">
                  Sugerir chá
                </button>
              </div>
            </div>

            ${st.quickResult ? renderAiResultHtml(st.quickResultTitle || "Resposta do Quíron", st.quickResult, { retryOnClick: "MaestriCopilot.retryLastQuick()" }) : ""}
          </div>
        </details>

        <!-- 4. Configurações técnicas do assistente (recolhido quando já conectado) -->
        <details class="q-disclosure" ${!configured ? "open" : ""}>
          <summary>
            <span>Configurações do assistente</span>
            <span class="m-xs">${configured ? `Chave salva (${esc(cfg.key_masked || "ativa")}) · 30d: ${fmtCost(usage.last_30d?.est_cost_brl)}` : "Configurar chave"} ${icon("chevronDown", "sm")}</span>
          </summary>
          <div class="q-disclosure-body">
            ${configured ? `
              <div class="m-row-between" style="flex-wrap:wrap;gap:10px;padding:10px 12px;border-radius:var(--radius-md);background:var(--surface-subtle);margin-bottom:14px">
                <div class="m-row" style="gap:16px;flex-wrap:wrap">
                  <div>
                    <div class="m-xs">Gasto estimado hoje</div>
                    <strong class="num" style="font-size:13.5px">${fmtCost(usage.today?.est_cost_brl)}</strong>
                    <span class="m-xs">(${usage.today?.calls || 0} chamadas)</span>
                  </div>
                  <div>
                    <div class="m-xs">Últimos 30 dias</div>
                    <strong class="num" style="font-size:13.5px">${fmtCost(usage.last_30d?.est_cost_brl)}</strong>
                    <span class="m-xs">(${usage.last_30d?.calls || 0} chamadas)</span>
                  </div>
                </div>
                ${usingExpensiveModel ? `
                  <button type="button" class="small" onclick="MaestriCopilot.applyEconomicMode()">Usar modo econômico (Flash-Lite)</button>
                ` : `<span class="m-badge ok">Modo econômico ativo</span>`}
              </div>
            ` : ""}
            <form id="copilotCfgForm" onsubmit="MaestriCopilot.saveConfig(event)">
              <div class="form-grid" style="grid-template-columns:repeat(auto-fit,minmax(200px,1fr))">
                <div class="field" style="grid-column:span 2">
                  <label>Chave da API Gemini (deixe vazio para manter a atual)</label>
                  <input type="password" id="cpApiKey" autocomplete="new-password" placeholder="AIza..." />
                </div>
                <div class="field">
                  <label>Modelo para respostas rápidas</label>
                  <select id="cpModelFast">
                    ${fastOpts.map((m) => `<option value="${esc(m.id)}" ${cfg.model_fast === m.id ? "selected" : ""}>${esc(m.label)}</option>`).join("")}
                  </select>
                </div>
                <div class="field">
                  <label>Modelo para análises completas</label>
                  <select id="cpModelDeep">
                    ${deepOpts.map((m) => `<option value="${esc(m.id)}" ${cfg.model_deep === m.id ? "selected" : ""}>${esc(m.label)}</option>`).join("")}
                  </select>
                </div>
                <div class="field">
                  <label>Outro modelo (opcional)</label>
                  <input type="text" id="cpCustomModel" placeholder="Ex.: gemini-2.5-flash-lite" />
                </div>
                <div class="field">
                  <label>Horário limite para cafeína (0–23h)</label>
                  <input type="number" min="0" max="23" id="cpCutoffHour" value="${cfg.caffeine_cutoff_hour ?? 16}" />
                </div>
              </div>
              <div class="m-row-between" style="margin-top:14px">
                <span class="m-xs">A chave fica armazenada apenas no seu servidor. Os valores em R$ são estimativas por uso.</span>
                <div class="m-row">
                  ${configured && cfg.source !== "env" ? `<button type="button" class="small danger" onclick="MaestriCopilot.clearApiKey()">Remover chave</button>` : ""}
                  <button type="submit" class="primary">Salvar</button>
                </div>
              </div>
            </form>
          </div>
        </details>
      </div>
    `;
  }

  async function saveConfig(ev) {
    ev.preventDefault();
    const keyVal = document.getElementById("cpApiKey").value.trim();
    const customModel = document.getElementById("cpCustomModel").value.trim();
    const payload = {
      model_fast: customModel || document.getElementById("cpModelFast").value,
      model_deep: document.getElementById("cpModelDeep").value,
      caffeine_cutoff_hour: Number(document.getElementById("cpCutoffHour").value),
    };
    if (keyVal) payload.api_key = keyVal;

    try {
      st.config = await MaestriAPI.fetchJson("/api/maestri/ai/config", {
        method: "PUT",
        body: payload,
      });
      await MaestriAPI.refreshAiStatus();
      MaestriAPI.showToast("Configurações salvas.", "ok");
      render();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  async function applyEconomicMode() {
    try {
      st.config = await MaestriAPI.fetchJson("/api/maestri/ai/config", {
        method: "PUT",
        body: {
          model_fast: "gemini-3.5-flash-lite",
          model_deep: "gemini-3.5-flash-lite",
        },
      });
      await MaestriAPI.refreshAiStatus();
      MaestriAPI.showToast("Modo econômico ativado (Gemini 3.5 Flash-Lite).", "ok");
      render();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  async function clearApiKey() {
    if (!confirm("Remover a chave salva?")) return;
    try {
      st.config = await MaestriAPI.fetchJson("/api/maestri/ai/config", {
        method: "PUT",
        body: { api_key: "" },
      });
      await MaestriAPI.refreshAiStatus();
      MaestriAPI.showToast("Chave removida.", "ok");
      render();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  async function runAction(actionKey, payload = {}, title = "Quíron") {
    if (!MaestriAPI.state.aiConfigured) {
      MaestriAPI.showToast("Configure a chave na aba Quíron primeiro.", "warn");
      return null;
    }
    const endpointMap = {
      "weekly-briefing": "/api/maestri/ai/weekly-briefing",
      "nutrition-swap": "/api/maestri/ai/nutrition-swap",
      "micro-optimize": "/api/maestri/ai/micro-optimize",
      "night-hunger": "/api/maestri/ai/night-hunger",
      "workout-coach": "/api/maestri/ai/workout-coach",
      "rain-reschedule": "/api/maestri/ai/rain-reschedule",
      "tea-suggest": "/api/maestri/ai/tea-suggest",
      "tea-boss-create": "/api/maestri/ai/tea-boss-create",
    };
    const url = endpointMap[actionKey] || `/api/maestri/ai/${actionKey}`;
    st.lastQuickCall = { actionKey, payload, title };
    st.busyAction = actionKey;
    if (MaestriAPI.state.activeTab === "copilot") render();
    try {
      MaestriAPI.showToast(`Consultando ${title}...`, "info");
      const res = await MaestriAPI.fetchJson(url, { method: "POST", body: payload });
      st.quickResultTitle = title;
      st.quickResult = res;
      if (res && res.ok === false && res.offline) {
        MaestriAPI.showToast("Assistente ocupado — exibindo sugestão local.", "warn");
      }
      return res;
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
      throw err;
    } finally {
      st.busyAction = "";
      if (MaestriAPI.state.activeTab === "copilot") render();
    }
  }

  async function retryLastQuick() {
    if (!st.lastQuickCall) return;
    const { actionKey, payload, title } = st.lastQuickCall;
    await runAction(actionKey, { ...(payload || {}), force_refresh: true }, title);
  }

  async function runAsk(ev) {
    if (ev) ev.preventDefault();
    const input = document.getElementById("cpAskInput");
    const q = (input ? input.value : st.askQuestion || "").trim();
    if (!q) return;
    st.askQuestion = q;
    st.busyAction = "ask";
    render();
    try {
      st.askResult = await MaestriAPI.fetchJson("/api/maestri/ai/ask", {
        method: "POST",
        body: { question: q },
      });
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    } finally {
      st.busyAction = "";
      render();
    }
  }

  async function quickAsk(question) {
    st.askQuestion = question;
    const input = document.getElementById("cpAskInput");
    if (input) input.value = question;
    await runAsk(null);
  }

  async function retryAsk() {
    if (st.askQuestion) await runAsk(null);
  }

  async function runWeeklyBriefing(forceRefresh = false) {
    if (!MaestriAPI.state.aiConfigured) {
      MaestriAPI.showToast("Configure a chave na aba Quíron para gerar o resumo.", "warn");
      return;
    }
    st.busyAction = "weekly";
    render();
    try {
      st.briefingResult = await MaestriAPI.fetchJson("/api/maestri/ai/weekly-briefing", {
        method: "POST",
        body: { force_refresh: Boolean(forceRefresh) },
      });
      MaestriAPI.showToast("Resumo da semana pronto.", "ok");
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    } finally {
      st.busyAction = "";
      render();
    }
  }

  async function runQuickSwap() {
    const foodId = document.getElementById("cpSwapFoodSel")?.value;
    const reason = document.getElementById("cpSwapReason")?.value.trim() || "";
    if (!foodId) return;
    await runAction("nutrition-swap", { food_id: foodId, reason }, "Troca de alimento");
  }

  async function runQuickNight() {
    const contextNote = document.getElementById("cpNightCtx")?.value.trim() || "";
    await runAction("night-hunger", { context_note: contextNote }, "Fome à noite");
  }

  async function runQuickTea() {
    const goal = document.getElementById("cpTeaGoal")?.value.trim() || "";
    await runAction("tea-suggest", { goal }, "Sugestão de chá");
  }

  /* ---------- LEITOR DE CUPOM FISCAL ---------- */

  async function openReceiptModal(opts = {}) {
    if (!MaestriAPI.state.aiConfigured) {
      MaestriAPI.showToast("Configure a chave na aba Quíron para ler cupons fiscais.", "warn");
      return;
    }
    if (!st.foods.length || !st.jars.length) {
      const [foods, jars] = await Promise.all([
        MaestriAPI.fetchJson("/api/maestri/nutrition/foods").catch(() => []),
        MaestriAPI.fetchJson("/api/maestri/chadex/jars").catch(() => []),
      ]);
      st.foods = Array.isArray(foods) ? foods : (foods.items || []);
      st.jars = Array.isArray(jars) ? jars : (jars.items || []);
    }

    st.receiptPreviewUrl = "";
    st.receiptBase64 = "";
    st.receiptOcr = null;

    MaestriAPI.openModal({
      title: "Ler cupom fiscal",
      size: "lg",
      html: `
        <div class="m-stack">
          <label class="m-dropzone" id="rcpDropzone">
            <div style="margin-bottom:6px;color:var(--accent)">${MaestriAPI.icon("camera", "lg")}</div>
            <div style="font-weight:600">Escolher ou fotografar cupom fiscal</div>
            <div class="m-xs" style="margin-top:3px">Os itens são associados automaticamente aos seus alimentos e chás</div>
            <input type="file" id="rcpFileInput" accept="image/*" capture="environment" style="display:none" />
          </label>
          <div id="rcpPreviewBox" style="text-align:center;display:none"></div>
          <div class="m-row" style="justify-content:flex-end">
            <button type="button" class="primary" id="rcpAnalyzeBtn" disabled>Ler cupom</button>
          </div>
          <div id="rcpResultBox"></div>
        </div>
      `,
      onMount(body, close) {
        const fileInp = body.querySelector("#rcpFileInput");
        const prevBox = body.querySelector("#rcpPreviewBox");
        const analyzeBtn = body.querySelector("#rcpAnalyzeBtn");
        const resBox = body.querySelector("#rcpResultBox");

        fileInp.addEventListener("change", () => {
          const file = fileInp.files && fileInp.files[0];
          if (!file) return;
          st.receiptMime = file.type || "image/jpeg";
          const reader = new FileReader();
          reader.onload = () => {
            const dataUrl = String(reader.result || "");
            st.receiptPreviewUrl = dataUrl;
            const commaIdx = dataUrl.indexOf(",");
            st.receiptBase64 = commaIdx >= 0 ? dataUrl.slice(commaIdx + 1) : dataUrl;
            prevBox.style.display = "block";
            prevBox.innerHTML = `<img src="${dataUrl}" class="m-receipt-preview" alt="Prévia do cupom" />`;
            analyzeBtn.disabled = false;
          };
          reader.readAsDataURL(file);
        });

        analyzeBtn.addEventListener("click", async () => {
          if (!st.receiptBase64) return;
          analyzeBtn.disabled = true;
          analyzeBtn.textContent = "Lendo cupom...";
          resBox.innerHTML = MaestriAPI.skeletonHtml(2);
          try {
            const ocr = await MaestriAPI.fetchJson("/api/maestri/ai/receipt-ocr", {
              method: "POST",
              body: {
                image_base64: st.receiptBase64,
                mime_type: st.receiptMime,
              },
            });
            st.receiptOcr = ocr;
            renderReceiptItems(resBox, ocr, opts, close);
          } catch (err) {
            resBox.innerHTML = `<div class="m-alert m-alert-danger">${MaestriAPI.esc(err.message)}</div>`;
          } finally {
            analyzeBtn.disabled = false;
            analyzeBtn.textContent = "Ler cupom";
          }
        });
      },
    });
  }

  function renderReceiptItems(resBox, ocr, opts, close) {
    const { esc, fmt } = MaestriAPI;
    const items = Array.isArray(ocr.items) ? ocr.items : [];
    if (!items.length) {
      resBox.innerHTML = `<div class="m-alert m-alert-warn">Nenhum item reconhecido. Tente uma foto mais nítida e iluminada.</div>`;
      return;
    }

    const matchOptions = [
      `<option value="">-- Ignorar --</option>`,
      `<optgroup label="Alimentos">${st.foods.map((f) => `<option value="food:${esc(f.id)}">${esc(f.name)}</option>`).join("")}</optgroup>`,
      `<optgroup label="CháDex">${st.jars.map((j) => `<option value="tea_jar:${esc(j.id)}">${esc(j.name)}</option>`).join("")}</optgroup>`,
    ].join("");

    resBox.innerHTML = `
      <div class="m-stack" style="gap:10px">
        ${ocr.summary ? `<div class="m-alert m-alert-info"><div>${esc(typeof ocr.summary === "string" ? ocr.summary : JSON.stringify(ocr.summary))}</div></div>` : ""}
        <div class="table-wrap">
          <table class="m-table-compact">
            <thead>
              <tr>
                <th></th>
                <th>Item na nota</th>
                <th>Associar a</th>
                <th>Preço (R$/kg ou un)</th>
                <th>+ Estoque (g)</th>
              </tr>
            </thead>
            <tbody>
              ${items.map((it, idx) => {
                const matchedVal = it.match_type && it.match_id ? `${it.match_type}:${it.match_id}` : "";
                const unitPrice = it.unit_price ?? it.price ?? "";
                let stockG = "";
                if (it.unit && String(it.unit).toLowerCase() === "g" && it.qty) stockG = Number(it.qty);
                else if (it.unit && String(it.unit).toLowerCase() === "kg" && it.qty) stockG = Math.round(Number(it.qty) * 1000);
                return `
                  <tr data-rcp-row="${idx}">
                    <td><input type="checkbox" class="rcp-chk" ${matchedVal ? "checked" : ""} /></td>
                    <td class="wrap">
                      <strong>${esc(it.raw_name || "Item")}</strong>
                      <div class="m-xs">${it.qty ?? ""} ${esc(it.unit || "")} · Total: ${it.total_price ? fmt.currency(it.total_price) : "--"}</div>
                    </td>
                    <td>
                      <select class="rcp-match" style="min-width:170px">${matchOptions}</select>
                    </td>
                    <td><input type="number" step="0.01" min="0" class="rcp-price" value="${unitPrice}" style="width:92px" /></td>
                    <td><input type="number" step="1" min="0" class="rcp-stock" value="${stockG}" placeholder="opcional" style="width:86px" /></td>
                  </tr>
                `;
              }).join("")}
            </tbody>
          </table>
        </div>
        <div class="m-row-between">
          <span class="m-xs">Revise os itens marcados antes de atualizar preços e estoque.</span>
          <button type="button" class="primary" id="rcpApplyBtn">Atualizar selecionados</button>
        </div>
      </div>
    `;

    items.forEach((it, idx) => {
      const row = resBox.querySelector(`tr[data-rcp-row="${idx}"]`);
      if (!row) return;
      const sel = row.querySelector(".rcp-match");
      if (it.match_type && it.match_id) {
        sel.value = `${it.match_type}:${it.match_id}`;
      }
    });

    resBox.querySelector("#rcpApplyBtn").addEventListener("click", async () => {
      const updates = [];
      resBox.querySelectorAll("tr[data-rcp-row]").forEach((row) => {
        if (!row.querySelector(".rcp-chk").checked) return;
        const matchVal = row.querySelector(".rcp-match").value;
        if (!matchVal || !matchVal.includes(":")) return;
        const [match_type, match_id] = matchVal.split(":");
        const pRaw = row.querySelector(".rcp-price").value;
        const sRaw = row.querySelector(".rcp-stock").value;
        const entry = { match_type, match_id };
        if (pRaw !== "") entry.price = Number(pRaw);
        if (sRaw !== "") entry.add_stock_g = Number(sRaw);
        updates.push(entry);
      });
      if (!updates.length) {
        MaestriAPI.showToast("Selecione ao menos um item.", "warn");
        return;
      }
      try {
        await MaestriAPI.fetchJson("/api/maestri/ai/receipt-apply", {
          method: "POST",
          body: { updates },
        });
        MaestriAPI.markAllStale();
        MaestriAPI.showToast(`${updates.length} item(ns) atualizados.`, "ok");
        close();
        if (opts.source === "nutrition" && window.MaestriNutrition) window.MaestriNutrition.load();
        if (opts.source === "chadex" && window.MaestriChadex) window.MaestriChadex.load();
      } catch (err) {
        MaestriAPI.showToast(err.message, "err");
      }
    });
  }

  window.MaestriCopilot = {
    load,
    saveConfig,
    applyEconomicMode,
    clearApiKey,
    runAction,
    runWeeklyBriefing,
    runQuickSwap,
    runQuickNight,
    runQuickTea,
    runAsk,
    quickAsk,
    retryAsk,
    retryLastQuick,
    openReceiptModal,
  };
})();
