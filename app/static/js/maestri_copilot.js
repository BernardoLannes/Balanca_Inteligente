/* ==========================================================================
   Módulo 5: Co-Piloto Maestri (Gemini API — Offline-First),
   Configuração Segura de Chave/Modelos, Leitor de Cupom Fiscal (Multimodal),
   Revisão Semanal Maestri e Consultas Rápidas Contextuais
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
      el.innerHTML = `<div class="m-card m-loading">Carregando Co-Piloto Maestri (Gemini)...</div>`;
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
      el.innerHTML = `<div class="m-card"><div class="m-alert m-alert-danger">Erro ao carregar Co-Piloto IA: ${MaestriAPI.esc(err.message)}</div></div>`;
    }
  }

  function render() {
    const el = container();
    if (!el || !st.config) return;
    const { esc, aiBtnAttrs, renderAiResultHtml } = MaestriAPI;
    const cfg = st.config;
    const configured = Boolean(cfg.configured);
    const models = Array.isArray(cfg.available_models) && cfg.available_models.length
      ? cfg.available_models
      : ["gemini-3.5-flash-lite", "gemini-2.5-flash", "gemini-2.5-pro"];

    const ensureOption = (list, current) => {
      const set = new Set(list);
      if (current) set.add(current);
      return Array.from(set);
    };
    const fastOpts = ensureOption(models, cfg.model_fast);
    const deepOpts = ensureOption(models, cfg.model_deep);

    el.innerHTML = `
      <div class="m-stack">
        <!-- Status & Configuração Gemini -->
        <div class="m-card">
          <div class="m-card-head">
            <div>
              <h2>🤖 Co-Piloto Maestri (Gemini API • Offline-First)</h2>
              <div class="m-muted">Chave nunca exibida em texto plano. Sem internet ou sem chave, todo o app continua 100% funcional localmente.</div>
            </div>
            <div class="m-row">
              ${configured
                ? `<span class="m-badge ok">● Conectado (${esc(cfg.key_masked || "configurada")} • ${esc(cfg.source || "settings")})</span>`
                : `<span class="m-badge warn">○ Offline / Sem chave Gemini</span>`
              }
            </div>
          </div>

          ${!configured ? `
            <div class="m-alert m-alert-warn" style="margin-bottom:12px">
              <div><strong>Modo Offline-First ativo:</strong> Cole sua chave da Gemini API abaixo (ou defina a variável de ambiente <code>GEMINI_API_KEY</code>) para habilitar os recursos de IA em todas as abas.</div>
            </div>
          ` : ""}

          <form id="copilotCfgForm" onsubmit="MaestriCopilot.saveConfig(event)">
            <div class="form-grid" style="grid-template-columns:repeat(auto-fit,minmax(200px,1fr))">
              <div class="field" style="grid-column:span 2">
                <label>Nova Chave Gemini API (deixe vazio para manter a atual${cfg.key_masked ? `: ${esc(cfg.key_masked)}` : ""})</label>
                <input type="password" id="cpApiKey" autocomplete="new-password" placeholder="AIza... (nunca é exposta após salvar)" />
              </div>
              <div class="field">
                <label>Modelo Rápido (OCR / Trocas / Sommelier)</label>
                <select id="cpModelFast">
                  ${fastOpts.map((m) => `<option value="${esc(m)}" ${cfg.model_fast === m ? "selected" : ""}>${esc(m)}</option>`).join("")}
                </select>
              </div>
              <div class="field">
                <label>Modelo Profundo (Revisão Semanal)</label>
                <select id="cpModelDeep">
                  ${deepOpts.map((m) => `<option value="${esc(m)}" ${cfg.model_deep === m ? "selected" : ""}>${esc(m)}</option>`).join("")}
                </select>
              </div>
              <div class="field">
                <label>Modelo Customizado (opcional — sobrescreve Rápido)</label>
                <input type="text" id="cpCustomModel" placeholder="Ex.: gemini-2.5-flash-lite" />
              </div>
              <div class="field">
                <label>Hora de Corte de Cafeína (0–23h)</label>
                <input type="number" min="0" max="23" id="cpCutoffHour" value="${cfg.caffeine_cutoff_hour ?? 16}" />
              </div>
            </div>
            <div class="m-row-between" style="margin-top:12px">
              <span class="m-xs">Respostas pesadas usam cache local SQLite (<code>ai_cache</code>) por data e contexto.</span>
              <div class="m-row">
                ${configured && cfg.source !== "env" ? `<button type="button" class="small danger" onclick="MaestriCopilot.clearApiKey()">Remover Chave</button>` : ""}
                <button type="submit" class="primary">Salvar Configuração IA</button>
              </div>
            </div>
          </form>
        </div>

        <!-- Briefing Executivo + Leitor de Cupom Fiscal -->
        <div class="m-grid-2">
          <!-- Revisão Semanal Maestri -->
          <div class="m-card">
            <div class="m-card-head">
              <div>
                <h2>📋 Revisão Semanal Maestri</h2>
                <div class="m-xs">Cruza peso 7d/EMA, adesão dieta, custo real, treinos e P/E → 1–3 ajustes práticos</div>
              </div>
            </div>
            <div class="m-row" style="margin-bottom:12px">
              <button type="button" class="btn-ai" ${aiBtnAttrs("Revisão Semanal Maestri")} onclick="MaestriCopilot.runWeeklyBriefing(false)">
                ${st.busyAction === "weekly" ? "⏳ Gerando..." : "✨ Gerar Briefing Executivo"}
              </button>
              <button type="button" class="small" ${aiBtnAttrs("Atualizar Briefing")} onclick="MaestriCopilot.runWeeklyBriefing(true)">
                ↻ Forçar Novo (sem cache)
              </button>
            </div>
            ${st.briefingResult
              ? renderAiResultHtml("Briefing Executivo Semanal", st.briefingResult)
              : `<div class="m-muted">Clique em "Gerar Briefing Executivo" para sintetizar sua semana completa.</div>`
            }
          </div>

          <!-- Leitor de Cupom Fiscal -->
          <div class="m-card">
            <div class="m-card-head">
              <div>
                <h2>🧾 Leitor de Cupom Fiscal (Multimodal Foto)</h2>
                <div class="m-xs">Extrai itens, peso/qtd e preços → faz match automático com Alimentos &amp; Chás → aplica em 1 clique</div>
              </div>
            </div>
            <div class="m-dropzone" onclick="MaestriCopilot.openReceiptModal({ source: 'copilot' })">
              <div style="font-size:1.5rem;margin-bottom:4px">📸</div>
              <div style="font-weight:600;font-size:0.9rem">Enviar Foto ou Abrir Câmera do Cupom Fiscal</div>
              <div class="m-xs" style="margin-top:3px">Suporta Mercado, Feira e Loja a Granel / Casa do Grão</div>
            </div>
            <div class="m-row" style="justify-content:flex-end;margin-top:10px">
              <button type="button" class="btn-ai small" ${aiBtnAttrs("Leitor de Cupom Fiscal")} onclick="MaestriCopilot.openReceiptModal({ source: 'copilot' })">
                🧾 Abrir Leitor de Cupom
              </button>
            </div>
          </div>
        </div>

        <!-- Atalhos de Consultas Rápidas -->
        <div class="m-card">
          <div class="m-card-head">
            <h2>⚡ Consultas Rápidas Contextuais</h2>
            <span class="m-xs">Resultados estruturados com base nos dados reais do banco SQLite</span>
          </div>

          <div class="m-grid-4" style="margin-bottom:12px">
            <div class="m-card-tight m-stack" style="gap:8px">
              <strong style="font-size:0.86rem">💸 Troca Econômica</strong>
              <select id="cpSwapFoodSel">
                ${st.foods.map((f) => `<option value="${esc(f.id)}">${esc(f.name)}</option>`).join("")}
              </select>
              <input type="text" id="cpSwapReason" placeholder="Motivo (opcional)" value="economizar mantendo proteína" />
              <button type="button" class="btn-ai small" ${aiBtnAttrs("Troca Econômica")} onclick="MaestriCopilot.runQuickSwap()">
                ✨ Sugerir Troca
              </button>
            </div>

            <div class="m-card-tight m-stack" style="gap:8px;justify-content:space-between">
              <div>
                <strong style="font-size:0.86rem">🧪 Otimizar Micros</strong>
                <div class="m-xs" style="margin-top:4px">Analisa os 13 micronutrientes &lt;75% e sugere ajustes baratos e práticos.</div>
              </div>
              <button type="button" class="btn-ai small" ${aiBtnAttrs("Otimizar Micros")} onclick="MaestriCopilot.runAction('micro-optimize', { force_refresh: false }, 'Otimizar Micronutrientes')">
                ✨ Otimizar Micros
              </button>
            </div>

            <div class="m-card-tight m-stack" style="gap:8px;justify-content:space-between">
              <div>
                <strong style="font-size:0.86rem">🌙 Fome Noturna</strong>
                <input type="text" id="cpNightCtx" placeholder="Contexto (ex.: 22h, vontade doce)" style="margin-top:6px" />
              </div>
              <button type="button" class="btn-ai small" ${aiBtnAttrs("Fome Noturna IA")} onclick="MaestriCopilot.runQuickNight()">
                ✨ Resolver Fome Noturna
              </button>
            </div>

            <div class="m-card-tight m-stack" style="gap:8px;justify-content:space-between">
              <div>
                <strong style="font-size:0.86rem">🍵 Sommelier IA (ChaDex)</strong>
                <input type="text" id="cpTeaGoal" placeholder="Objetivo (foco, relaxar, gelado)" style="margin-top:6px" />
              </div>
              <button type="button" class="btn-ai small" ${aiBtnAttrs("Sommelier IA")} onclick="MaestriCopilot.runQuickTea()">
                ✨ Sugerir Blend Agora
              </button>
            </div>
          </div>

          ${st.quickResult ? renderAiResultHtml(st.quickResultTitle || "Resposta Co-Piloto", st.quickResult) : ""}
        </div>
      </div>
    `;
  }

  /* ---------- CONFIG ACTIONS ---------- */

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
      MaestriAPI.showToast("Configuração do Co-Piloto Gemini salva!", "ok");
      render();
    } catch (err) {
      MaestriAPI.showToast(`Erro ao salvar config: ${err.message}`, "err");
    }
  }

  async function clearApiKey() {
    if (!confirm("Remover a chave Gemini salva localmente?")) return;
    try {
      st.config = await MaestriAPI.fetchJson("/api/maestri/ai/config", {
        method: "PUT",
        body: { api_key: "" },
      });
      await MaestriAPI.refreshAiStatus();
      MaestriAPI.showToast("Chave removida. Modo offline-first ativo.", "ok");
      render();
    } catch (err) {
      MaestriAPI.showToast(err.message, "err");
    }
  }

  /* ---------- GLOBAL ACTION RUNNER ---------- */

  async function runAction(actionKey, payload = {}, title = "Co-Piloto Maestri") {
    if (!MaestriAPI.state.aiConfigured) {
      MaestriAPI.showToast("Configure a chave Gemini na aba Co-Piloto IA primeiro.", "warn");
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
    try {
      MaestriAPI.showToast(`Consultando ${title}...`, "info");
      const res = await MaestriAPI.fetchJson(url, { method: "POST", body: payload });
      st.quickResultTitle = title;
      st.quickResult = res;
      if (MaestriAPI.state.activeTab === "copilot") render();
      return res;
    } catch (err) {
      MaestriAPI.showToast(`Erro IA (${title}): ${err.message}`, "err");
      throw err;
    }
  }

  async function runWeeklyBriefing(forceRefresh = false) {
    if (!MaestriAPI.state.aiConfigured) {
      MaestriAPI.showToast("Configure a chave Gemini para gerar o Briefing Semanal.", "warn");
      return;
    }
    st.busyAction = "weekly";
    render();
    try {
      st.briefingResult = await MaestriAPI.fetchJson("/api/maestri/ai/weekly-briefing", {
        method: "POST",
        body: { force_refresh: Boolean(forceRefresh) },
      });
      MaestriAPI.showToast("Briefing Semanal gerado!", "ok");
    } catch (err) {
      MaestriAPI.showToast(`Briefing: ${err.message}`, "err");
    } finally {
      st.busyAction = "";
      render();
    }
  }

  async function runQuickSwap() {
    const foodId = document.getElementById("cpSwapFoodSel")?.value;
    const reason = document.getElementById("cpSwapReason")?.value.trim() || "";
    if (!foodId) return;
    await runAction("nutrition-swap", { food_id: foodId, reason }, "Troca Econômica");
  }

  async function runQuickNight() {
    const contextNote = document.getElementById("cpNightCtx")?.value.trim() || "";
    await runAction("night-hunger", { context_note: contextNote }, "Assistente Fome Noturna");
  }

  async function runQuickTea() {
    const goal = document.getElementById("cpTeaGoal")?.value.trim() || "";
    await runAction("tea-suggest", { goal }, "Sommelier IA");
  }

  /* ---------- RECEIPT OCR MODAL (USADO POR NUTRIÇÃO, CHADEX E COPILOT) ---------- */

  async function openReceiptModal(opts = {}) {
    if (!MaestriAPI.state.aiConfigured) {
      MaestriAPI.showToast("Leitor de Cupom Fiscal requer chave Gemini configurada na aba Co-Piloto IA.", "warn");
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
      title: "🧾 Leitor de Cupom Fiscal (Gemini Vision)",
      size: "lg",
      html: `
        <div class="m-stack">
          <label class="m-dropzone" id="rcpDropzone">
            <div style="font-size:1.5rem">📷</div>
            <div style="font-weight:600">Clique para escolher foto ou tirar foto do cupom fiscal</div>
            <div class="m-xs">JPG, PNG ou WebP • Os itens são extraídos e associados automaticamente a Alimentos e Potinhos de Chá</div>
            <input type="file" id="rcpFileInput" accept="image/*" capture="environment" style="display:none" />
          </label>
          <div id="rcpPreviewBox" style="text-align:center;display:none"></div>
          <div class="m-row" style="justify-content:flex-end">
            <button type="button" class="btn-ai" id="rcpAnalyzeBtn" disabled>✨ Ler Cupom com Gemini</button>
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
          analyzeBtn.textContent = "⏳ Extraindo itens do cupom...";
          resBox.innerHTML = `<div class="m-loading">Processando imagem no Gemini Vision...</div>`;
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
            resBox.innerHTML = `<div class="m-alert m-alert-danger">Erro na leitura do cupom: ${MaestriAPI.esc(err.message)}</div>`;
          } finally {
            analyzeBtn.disabled = false;
            analyzeBtn.textContent = "✨ Ler Cupom com Gemini";
          }
        });
      },
    });
  }

  function renderReceiptItems(resBox, ocr, opts, close) {
    const { esc, fmt } = MaestriAPI;
    const items = Array.isArray(ocr.items) ? ocr.items : [];
    if (!items.length) {
      resBox.innerHTML = `<div class="m-alert m-alert-warn">Nenhum item reconhecido na imagem. Tente uma foto mais nítida e bem iluminada.</div>`;
      return;
    }

    const matchOptions = [
      `<option value="">-- Ignorar item --</option>`,
      `<optgroup label="Alimentos (Nutrição)">${st.foods.map((f) => `<option value="food:${esc(f.id)}">${esc(f.name)}</option>`).join("")}</optgroup>`,
      `<optgroup label="Potinhos de Chá (ChaDex)">${st.jars.map((j) => `<option value="tea_jar:${esc(j.id)}">${esc(j.name)}</option>`).join("")}</optgroup>`,
    ].join("");

    resBox.innerHTML = `
      <div class="m-stack" style="gap:10px">
        ${ocr.summary ? `<div class="m-alert m-alert-info"><div>${esc(typeof ocr.summary === "string" ? ocr.summary : JSON.stringify(ocr.summary))}</div></div>` : ""}
        <div class="table-wrap">
          <table class="m-table-compact">
            <thead>
              <tr>
                <th>✓</th>
                <th>Item Detectado</th>
                <th>Match Automático</th>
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
                    <td><input type="checkbox" class="rcp-chk" ${matchedVal ? "checked" : ""} style="accent-color:var(--green)" /></td>
                    <td class="wrap">
                      <strong>${esc(it.raw_name || "Item")}</strong>
                      <div class="m-xs">${it.qty ?? ""} ${esc(it.unit || "")} • Total: ${it.total_price ? fmt.currency(it.total_price) : "--"}${it.confidence ? ` • Conf. ${Math.round(Number(it.confidence) * 100)}%` : ""}</div>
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
          <span class="m-xs">Revise os matches e clique para atualizar preços e estoque em 1 clique.</span>
          <button type="button" class="primary" id="rcpApplyBtn">✅ Aplicar Selecionados em 1 Clique</button>
        </div>
      </div>
    `;

    // Set initial match selections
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
        MaestriAPI.showToast("Selecione ao menos 1 item com match válido.", "warn");
        return;
      }
      try {
        await MaestriAPI.fetchJson("/api/maestri/ai/receipt-apply", {
          method: "POST",
          body: { updates },
        });
        MaestriAPI.markAllStale();
        MaestriAPI.showToast(`${updates.length} item(ns) atualizados com sucesso!`, "ok");
        close();
        if (opts.source === "nutrition" && window.MaestriNutrition) window.MaestriNutrition.load();
        if (opts.source === "chadex" && window.MaestriChadex) window.MaestriChadex.load();
      } catch (err) {
        MaestriAPI.showToast(`Erro ao aplicar cupom: ${err.message}`, "err");
      }
    });
  }

  window.MaestriCopilot = {
    load,
    saveConfig,
    clearApiKey,
    runAction,
    runWeeklyBriefing,
    runQuickSwap,
    runQuickNight,
    runQuickTea,
    openReceiptModal,
  };
})();
