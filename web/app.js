/**
 * 《指语连心》前端全链路主控脚本
 * 模型服务、隐私合规与根目录 api.json 配置
 */

const byId = id => document.getElementById(id);
const entities = { "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;" };
const esc = value => String(value ?? "").replace(/[&<>"']/g, ch => entities[ch]);

const state = {
  authorized: false,
  offline: false,
  pending: 0,
  scene: "hospital",
  copilotMode: "hospital_triage",
  bootstrap: null,
  apiConfig: null,
  lastResponses: {},
  cameraStream: null,
  visionTimer: null,
  avatarRenderer: null,
  lastAvatarTokens: null,
  avatarLoop: false,
  headNod: 0,
};

function showToast(msg) {
  const el = byId("toast");
  if (!el) return;
  el.textContent = msg;
  el.classList.add("show");
  clearTimeout(el._timer);
  el._timer = setTimeout(() => el.classList.remove("show"), 2600);
}

function openModal(id) {
  const el = byId(id);
  if (!el) return;
  if (el.classList.contains("intro")) {
    el.classList.remove("intro");
    document.body.append(el);
    el.setAttribute("role","dialog");
    el.setAttribute("aria-modal","true");
  }
  el.returnTo = document.activeElement;
  document.querySelector(".app-window").inert = true;
  el.classList.add("open");
  el.querySelector("button:not(.intro-only)").focus();
}

function closeModal(id) {
  const el = byId(id);
  if (!el) return;
  el.classList.remove("open");
  document.querySelector(".app-window").inert = false;
  el.returnTo?.focus();
}
window.closeModal = closeModal;
document.addEventListener("keydown", event => {
  const modal = document.querySelector(".modal-backdrop.open:not(.intro)");
  if (modal && event.key === "Escape") closeModal(modal.id);
});

async function apiFetch(url, options = {}) {
  const track = url.startsWith("/api/ai/");
  const clear = byId("btn-burn-session");
  if (track) {
    state.pending++;
    clear.disabled = true;
  }
  try {
    return await requestJSON(url, options);
  } finally {
    if (track) clear.disabled = --state.pending > 0;
  }
}

async function requestJSON(url, options) {
  const resp = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!resp.ok) {
    const text = await resp.text();
    throw new Error(`HTTP ${resp.status}: ${text}`);
  }
  return resp.json();
}

// -------------------- 导航与视图切换 --------------------

function setupNavigation() {
  document.querySelectorAll(".nav-item[data-view]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.dataset.view;
      document.querySelectorAll(".nav-item[data-view]").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      document.querySelectorAll(".view-section").forEach((s) => s.classList.remove("active"));
      const view = byId(`view-${target}`);
      if (view) view.classList.add("active");

      document.querySelector(".main-content").scrollTop = 0;
      if (target !== "dual-screen") stopCamera();
      if (target !== "text-to-sign") {
        cancelPendingSign();
        if (state.avatarRenderer?.currentIdx >= 0) pauseSign(true);
      }
      if (location.hash !== "#" + target) history.replaceState(null, "", "#" + target);
      if (target === "privacy-audit") refreshPrivacyStatus();
    });
  });

  // 场景切换（医院 / 政务）
  document.querySelectorAll("#scene-segment .segmented-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#scene-segment .segmented-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.scene = btn.dataset.scene;
      renderStaffTemplates();
      showToast(`已切换至「${state.scene === "hospital" ? "医院就医窗口" : "政务办事大厅"}」场景`);
    });
  });

  // 导诊 / 政务助手切换
  document.querySelectorAll("#copilot-mode-segment .segmented-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#copilot-mode-segment .segmented-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.copilotMode = btn.dataset.mode;
      const isHosp = state.copilotMode === "hospital_triage";
      byId("hospital-pain-panel").style.display = isHosp ? "block" : "none";
      byId("gov-docs-panel").style.display = isHosp ? "none" : "block";
      byId("copilot-user-input").value = isHosp
        ? "我胸口闷、发烧两天了，请问应该挂哪个科室？"
        : "依据《基本医疗保险跨省异地就医直接结算经办规程》，参保人员办理异地长期居住或临时外出就医备案，需核验有效身份证件及医保电子凭证并提交对应证明材料。";
    });
  });
}

// -------------------- 视图 1：双屏主控台 --------------------

function renderUplinkPresets() {
  const wrap = byId("uplink-preset-buttons");
  if (!wrap || !state.bootstrap) return;
  wrap.innerHTML = "";
  state.bootstrap.uplink_presets.forEach((preset) => {
    const btn = document.createElement("button");
    btn.className = "btn btn-secondary btn-sm";
    btn.textContent = preset.label;
    btn.addEventListener("click", () => {
      byId("uplink-gloss-input").value = preset.gloss_sequence.join(" ");
      ["brow_raise", "brow_furrow", "head_shake", "lip_tension"].forEach((k) => {
        const val = preset.nmf_features[k] ?? 0.1;
        byId(`nmf-${k}`).value = val;
        byId(`val-${k}`).textContent = Number(val).toFixed(2);
      });
      state.headNod = Number(preset.nmf_features.head_nod ?? 0);
      runUplinkDecode();
    });
    wrap.appendChild(btn);
  });
}

function renderStaffTemplates() {
  const wrap = byId("staff-template-buttons");
  if (!wrap || !state.bootstrap) return;
  wrap.innerHTML = "";
  state.bootstrap.staff_templates
    .filter((t) => t.id !== "high_risk_surgery")
    .forEach((tpl) => {
      const btn = document.createElement("button");
      btn.className = "btn btn-secondary btn-sm";
      btn.textContent = tpl.title;
      btn.addEventListener("click", () => {
        byId("staff-spoken-input").value = tpl.text;
        playInput();
      });
      wrap.appendChild(btn);
    });
}

function readExpressions() {
  return {
    brow_raise: parseFloat(byId("nmf-brow_raise").value),
    brow_furrow: parseFloat(byId("nmf-brow_furrow").value),
    head_shake: parseFloat(byId("nmf-head_shake").value),
    lip_tension: parseFloat(byId("nmf-lip_tension").value),
    head_nod: state.headNod || 0,
  };
}

async function runUplinkDecode() {
  const glossText = byId("uplink-gloss-input").value.trim();
  const glossSeq = glossText ? glossText.split(/\s+/) : [];
  const nmf = readExpressions();
  const btn = byId("btn-run-uplink");
  btn.disabled = true;
  btn.textContent = "解码中…";
  try {
    const res = await apiFetch("/api/ai/sign-nmf-decode", {
      method: "POST",
      body: JSON.stringify({
        gloss_sequence: glossSeq,
        nmf_features: nmf,
        scene: state.scene,
      }),
    });
    state.lastResponses["sign_nmf_translator"] = res;
    updateServiceModePill("sign_nmf_translator", res.mode);

    const d = res.data;
    byId("uplink-chinese-result").textContent = d.normalized_chinese || "（无输出）";
    byId("uplink-latency-text").textContent = `${res.latency_ms} ms · ${modeLabel(res.mode)}`;
    byId("uplink-explanation").textContent = d.explanation || "";

    const polarityMap = {
      statement: ["陈述句法", "pill-green"],
      question: ["疑问句法", "pill-blue"],
      negation: ["否定极性", "pill-orange"],
      urgent_question: ["否定 + 疑问复合", "pill-red"],
    };
    const [pLabel, pCls] = polarityMap[d.polarity] || ["已解码", "pill-blue"];
    const pEl = byId("uplink-polarity-pill");
    pEl.className = `pill ${pCls}`;
    pEl.textContent = pLabel + " · 候选待确认";

    const tagsEl = byId("uplink-nmf-tags");
    tagsEl.innerHTML = "";
    (d.nmf_tags || []).forEach((t) => {
      const s = document.createElement("span");
      s.className = "pill pill-blue";
      s.textContent = t;
      tagsEl.appendChild(s);
    });
    if (d.dialect_hits && d.dialect_hits.length) {
      d.dialect_hits.forEach((dh) => {
        const s = document.createElement("span");
        s.className = "pill pill-green";
        s.textContent = `命中方言热更新: ${dh}`;
        tagsEl.appendChild(s);
      });
    }
    refreshPrivacyStatus(true);
  } catch (err) {
    showToast(`上行解码失败：${err.message}`);
  } finally {
    btn.disabled = false;
    btn.textContent = "转成文字";
  }
}

// Local gesture examples only. Keep negated phrases together and show unmatched text verbatim.
const gestureWords = new RegExp("(" + [...signPoses.keys()].sort((a,b) => b.length-a.length).join("|") + ")");
function gestureTokens(text) {
  const tokens = [];
  for (const raw of text.split(/[，,。！？!?；;、\n]+/)) {
    const clause = raw.trim();
    const negative = /不|勿|未|没|别|无|免|拒|禁/.test(clause);
    let pos = 0;
    for (const part of negative ? [clause] : clause.split(gestureWords)) {
      const before = clause[pos-1] || "";
      pos += part.length;
      const word = part.trim();
      if (!word) continue;
      let sign = negative ? (clause.startsWith("禁止") ? "禁止" : null) : word;
      if (word === "二" && /[零一二三四五六七八九十百千万亿点0-9]/.test(before + (clause[pos] || ""))) sign = null;
      const chars = Array.from(word);
      for (let start = 0; start < chars.length; start += 16) {
        const line = chars.slice(start, start+16);
        const subtitle = line.join("");
        const pose = !start && signPoses.get(sign);
        tokens.push({gloss: pose ? sign : subtitle, subtitle,
          action_id: pose ? "pose." + pose : "text",
          duration_ms: Math.max(pose ? 1500 : 1050, line.length*245), coarticulation_ms: 0});
      }
    }
  }
  return tokens;
}

let typingTimer;
function cancelPendingSign() {
  clearTimeout(typingTimer);
}
function invalidatePlayback() {
  cancelPendingSign();
  state.avatarRenderer.stop();
  state.lastAvatarTokens = null;
  byId("btn-avatar-replay").disabled = true;
  byId("btn-avatar-pause").disabled = true;
  byId("btn-avatar-pause").textContent = "暂停";
  byId("avatar-state-pill").textContent = "等待输入";
  byId("sign-subtitle").textContent = "";
  byId("sign-progress").value = 0;
}

function showSign(index, token) {
  const mode = token.action_id === "text" ? "字幕" : "播放中";
  byId("avatar-state-pill").textContent = mode + "  " + (index+1) + " / " + state.lastAvatarTokens.length;
  byId("sign-subtitle").textContent = token.subtitle;
}
function pauseSign(paused) {
  const player = state.avatarRenderer;
  if (player.currentIdx < 0) return;
  player.paused = paused;
  player.lastTime = performance.now();
  byId("btn-avatar-pause").textContent = paused ? "继续" : "暂停";
  if (paused) byId("avatar-state-pill").textContent = "已暂停";
  else showSign(player.currentIdx, player.queue[player.currentIdx]);
}
function playAvatarTokens(tokens) {
  if (!tokens?.length) return;
  state.lastAvatarTokens = tokens;
  byId("btn-avatar-replay").disabled = false;
  byId("btn-avatar-pause").disabled = false;
  byId("btn-avatar-pause").textContent = "暂停";
  state.avatarRenderer.playGlossSequence(tokens, showSign, () => {
    if (state.avatarLoop) return playAvatarTokens(tokens);
    byId("btn-avatar-pause").disabled = true;
    byId("avatar-state-pill").textContent = "播放结束";
  });
}
function playInput() {
  invalidatePlayback();
  const tokens = gestureTokens(byId("staff-spoken-input").value);
  if (tokens.length) playAvatarTokens(tokens);
  else byId("avatar-state-pill").textContent = "请输入文字";
}

function setupSignPlayer() {
  const input = byId("staff-spoken-input");
  const player = state.avatarRenderer = new window.SignAvatarRenderer("avatar-canvas");
  const speed = byId("avatar-speed-select");
  player.setPlaybackSpeed(speed.value);
  speed.onchange = () => player.setPlaybackSpeed(speed.value);
  let composing = false;
  function edited(event) {
    invalidatePlayback();
    if (!composing && !event.isComposing && input.value.trim()) {
      typingTimer = setTimeout(() => { if (active() && !document.hidden) playInput(); }, 450);
    }
  }
  input.addEventListener("compositionstart", () => { composing = true; invalidatePlayback(); });
  input.addEventListener("compositionend", () => { composing = false; edited({}); });
  input.oninput = edited;
  input.onkeydown = e => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing && !composing && e.keyCode !== 229) {
      e.preventDefault();
      playInput();
    }
  };
  byId("btn-run-downlink").onclick = playInput;
  byId("sign-clear").onclick = () => {
    input.value = "";
    invalidatePlayback();
    input.focus();
  };
  document.querySelectorAll("[data-sign]").forEach(btn => btn.onclick = () => {
    input.value = btn.dataset.sign;
    playInput();
  });
  byId("btn-avatar-pause").onclick = () => pauseSign(!player.paused);
  byId("btn-avatar-replay").onclick = () => playAvatarTokens(state.lastAvatarTokens);
  byId("btn-avatar-loop").onclick = e => {
    state.avatarLoop = !state.avatarLoop;
    e.currentTarget.setAttribute("aria-pressed", String(state.avatarLoop));
  };
  const active = () => byId("view-text-to-sign").classList.contains("active");
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) pauseSign(true);
  });
  function frame(now) {
    if (active() && !document.hidden) {
      player.step(now);
      byId("sign-progress").value = player.progress;
    }
    requestAnimationFrame(frame);
  }
  requestAnimationFrame(frame);
}

// -------------------- 视图 2：场景助手 --------------------

function setupCopilotView() {
  document.querySelectorAll("#body-parts-picker .body-part-btn").forEach((b) => {
    b.addEventListener("click", () => b.classList.toggle("selected"));
  });
  document.querySelectorAll("#gov-docs-picker .body-part-btn").forEach((b) => {
    b.addEventListener("click", () => b.classList.toggle("selected"));
  });
  const slider = byId("pain-level-slider");
  slider.addEventListener("input", () => {
    const v = Number(slider.value);
    const desc = v === 0 ? "无痛" : v <= 3 ? "轻度疼痛" : v <= 6 ? "中度疼痛" : "重度疼痛";
    byId("pain-level-val").textContent = `${v} · ${desc}`;
  });

  byId("btn-copilot-sample").addEventListener("click", () => {
    const isHosp = state.copilotMode === "hospital_triage";
    byId("copilot-user-input").value = isHosp
      ? "昨晚突然头晕胸闷，有高血压病史，今天早上忘记吃降压药了"
      : "参保人申请门诊慢特病认定及残疾人证到期换领，需携二级及以上医院近一年诊断证明、身份证及2寸白底免冠照片前往综合受理窗口核验。";
  });

  byId("btn-run-copilot").addEventListener("click", async () => {
    const painParts = [...document.querySelectorAll("#body-parts-picker .body-part-btn.selected")].map((b) => b.dataset.part);
    const docs = [...document.querySelectorAll("#gov-docs-picker .body-part-btn.selected")].map((b) => b.dataset.doc);
    const text = byId("copilot-user-input").value.trim();
    const painLevel = Number(byId("pain-level-slider").value);

    const btn = byId("btn-run-copilot");
    btn.disabled = true;
    btn.textContent = "生成中…";
    try {
      const res = await apiFetch("/api/ai/triage-policy", {
        method: "POST",
        body: JSON.stringify({
          mode: state.copilotMode,
          user_input: text,
          pain_parts: painParts,
          pain_level: painLevel,
          submitted_docs: docs,
        }),
      });
      state.lastResponses["triage_policy_copilot"] = res;
      updateServiceModePill("triage_policy_copilot", res.mode);
      byId("copilot-latency").textContent = `${res.latency_ms} ms · ${modeLabel(res.mode)}`;
      const d = res.data;
      byId("copilot-result-box").innerHTML = `
        <div class="card-elevated">
          <div class="row-flex space-between">
            <span class="pill pill-blue">${esc(d.recommended_department || "推荐窗口")}</span>
            <span class="text-small text-muted">${esc(d.floor_guide || "")}</span>
          </div>
          <div style="margin-top:8px;color:var(--text-primary);font-weight:500;">${esc(d.summary || "")}</div>
        </div>
        <div class="mt-12">
          <div class="field-label">听障友好短句白话手语话术</div>
          <div class="list-group">
            ${(d.plain_sign_script || []).map((s, i) => `<div class="list-row"><span>${i + 1}. ${esc(s)}</span></div>`).join("")}
          </div>
        </div>
        <div class="mt-12">
          <div class="field-label">核验清单（已齐 / 待补）</div>
          <div class="list-group">
            ${(d.checklist || []).map((c) => `
              <div class="list-row">
                <span>${esc(c.item)}</span>
                <span class="pill ${c.status === "已齐" ? "pill-green" : "pill-orange"}">${esc(c.status)}</span>
              </div>
            `).join("")}
          </div>
        </div>
      `;
    } catch (err) {
      showToast(`导诊/政务助手调用失败：${err.message}`);
    } finally {
      btn.disabled = false;
      btn.textContent = "生成建议";
    }
  });
}

// -------------------- 视图 3：译文校验 --------------------

function loadLabPreset(type) {
  byId("lab-source-text").value = "阿莫西林克拉维酸钾，饭后口服，一次两片，青霉素过敏禁用";
  if (type === "safe") {
    byId("lab-gloss-text").value = "阿莫西林克拉维酸钾， 饭后口服， 一次两片， 青霉素过敏禁用";
    byId("lab-nmf-text").value = "平稳 平稳 强调 否定";
  } else if (type === "dose") {
    byId("lab-gloss-text").value = "阿莫西林克拉维酸钾， 饭后口服， 一次四片， 青霉素过敏禁用";
    byId("lab-nmf-text").value = "平稳 平稳 强调 否定";
  } else {
    byId("lab-gloss-text").value = "阿莫西林克拉维酸钾， 饭后口服， 一次两片， 青霉素过敏";
    byId("lab-nmf-text").value = "平稳 平稳 强调 平稳";
  }
  runLabAudit();
}
window.loadLabPreset = loadLabPreset;

async function runLabAudit() {
  const source = byId("lab-source-text").value.trim();
  const gloss = byId("lab-gloss-text").value.trim().split(/\s+/).filter(Boolean);
  const nmf = byId("lab-nmf-text").value.trim().split(/\s+/).filter(Boolean);
  try {
    const res = await apiFetch("/api/ai/anti-hallucination", {
      method: "POST",
      body: JSON.stringify({ source_text: source, gloss_tokens: gloss, nmf_markers: nmf, scene: state.scene }),
    });
    state.lastResponses["anti_hallucination_auditor"] = res;
    updateServiceModePill("anti_hallucination_auditor", res.mode);
    byId("lab-latency").textContent = `${res.latency_ms} ms · ${modeLabel(res.mode)}`;
    const d = res.data;
    const rows = (d.slot_checks || []).map((s) => `
      <tr>
        <td>${esc(s.slot)}</td>
        <td class="mono">${esc(s.source_val)}</td>
        <td class="mono">${esc(s.gloss_val)}</td>
        <td><span class="pill ${s.match ? "pill-green" : "pill-red"}">${s.match ? "一致" : "异常阻断"}</span></td>
      </tr>
    `).join("");

    byId("lab-result-box").innerHTML = `
      <div class="${d.passed ? "safe-pass-box" : "red-block-alert"}">
        <div class="row-flex space-between">
          <strong style="color:${d.passed ? "var(--color-system-green)" : "var(--color-system-red)"};">
            ${d.require_human_fallback ? "需现场人员核对" : d.passed ? "字面对照一致 · 不代表授权播放" : "内容不一致 · 已拦截"}
          </strong>
          <span class="pill ${d.polarity_consistent ? "pill-green" : "pill-red"}">
            否定极性：${d.polarity_consistent ? "一致" : "发生翻转"}
          </span>
        </div>
        <div class="text-small mono mt-8">${esc(d.back_translation)}</div>
        ${d.block_reason ? `<div class="text-small mt-8"><strong>阻断依据：</strong>${esc(d.block_reason)}</div>` : ""}
      </div>
      <table class="data-table mt-12">
        <thead><tr><th>关键实体槽位</th><th>原文提取</th><th>目标 Gloss</th><th>核验结果</th></tr></thead>
        <tbody>${rows}</tbody>
      </table>
    `;
  } catch (err) {
    showToast(`实验室校验失败：${err.message}`);
  }
}

// -------------------- 视图 4：方言词库 --------------------

function renderDialectRegistry(list) {
  const wrap = byId("dialect-registry-list");
  if (!wrap) return;
  wrap.innerHTML = "";
  (list || []).forEach((item) => {
    const row = document.createElement("div");
    row.className = "list-row";
    row.innerHTML = `
      <div>
        <div style="font-weight:500;">${esc(item.term_name)}</div>
        <div class="text-small text-muted">${esc(item.region_dialect)} · 映射: <span class="mono">${esc(item.canonical_gloss)}</span></div>
      </div>
      <div class="row-flex">
        <span class="pill mono">${esc(item.sample_count)} 样本</span>
        <span class="pill pill-green">${esc(item.status || "示例 · 未审核")}</span>
      </div>
    `;
    wrap.appendChild(row);
  });
}

async function runDialectAdapt() {
  const term = byId("dialect-term").value.trim();
  const region = byId("dialect-region").value;
  const samples = Number(byId("dialect-samples").value);
  if (!Number.isInteger(samples) || samples < 5 || samples > 16) return showToast("样本数需为 5 到 16 的整数");
  const desc = byId("dialect-desc").value.trim();
  if (!term) {
    showToast("请输入新增地方词或科室名");
    return;
  }
  const btn = byId("btn-run-dialect");
  btn.disabled = true;
  btn.textContent = "增量适配中…";
  try {
    const res = await apiFetch("/api/ai/dialect-adapt", {
      method: "POST",
      body: JSON.stringify({
        term_name: term,
        region_dialect: region,
        sample_count: samples,
        gesture_description: desc,
      }),
    });
    state.lastResponses["dialect_fewshot_adapter"] = res;
    updateServiceModePill("dialect_fewshot_adapter", res.mode);
    renderDialectRegistry(res.dialect_registry);
    const out = byId("dialect-ai-output");
    out.style.display = "block";
    out.textContent = JSON.stringify(res.data, null, 2);
    showToast(`「${term}」为文字草案，未登记或训练`);
  } catch (err) {
    showToast(`方言适配失败：${err.message}`);
  } finally {
    btn.disabled = false;
    btn.textContent = "预览映射草案";
  }
}

// -------------------- 视图 5：隐私与延迟审计 --------------------

function applyPrivacyStatus(st) {
  const revoked = state.authorized && !st.consent_signed;
  state.authorized = st.consent_signed;
  state.offline = st.offline_mode;
  if (revoked) stopCamera();
  byId("btn-consent-decline").textContent = state.authorized ? "撤回授权" : "仅使用本地功能";
  byId("toolbar-privacy-pill").textContent = st.disk_audit.verified_at === "未扫描" ? "本机识别" : st.disk_audit.zero_retention_verified ? "未检出媒体文件" : "请核查媒体文件";
  // 侧边栏状态同步
  const dot = byId("sidebar-consent-dot");
  dot.className = `status-dot ${st.consent_signed ? "status-green" : "status-orange"}`;
  byId("sidebar-consent-text").textContent = st.consent_signed ? "已单独授权" : "待授权";
  byId("sidebar-latency").textContent = `${st.uplink_avg_ms} / ${st.downlink_avg_ms} ms`;

  // 离线按钮状态
  byId("offline-label").textContent = st.offline_mode ? "断网离线中" : "端云协同";
  byId("offline-dot").className = `status-dot ${st.offline_mode ? "status-orange" : "status-blue"}`;

  // KPI
  const da = st.disk_audit;
  byId("kpi-zero-media").textContent = `${da.raw_video_count} / ${da.raw_face_image_count} / ${da.raw_audio_count}`;
  byId("kpi-uplink-ms").textContent = `${st.uplink_avg_ms} ms`;
  byId("kpi-downlink-ms").textContent = `${st.downlink_avg_ms} ms`;
  byId("kpi-ram-count").textContent = `${st.ram_session_count} 条`;

  byId("disk-audit-json").textContent = JSON.stringify(da, null, 2);

  const logList = byId("pia-logs-list");
  logList.innerHTML = (st.pia_logs || []).length
    ? st.pia_logs.map((l) => `
      <div class="list-row">
        <div>
          <div class="mono text-small">${esc(l.event)} <span class="text-muted">${esc(l.timestamp)}</span></div>
          <div class="text-small text-muted">${esc(l.detail)}</div>
        </div>
        <span class="pill ${l.risk === "blocked" ? "pill-red" : l.risk === "warning" ? "pill-orange" : "pill-green"}">${esc(l.risk)}</span>
      </div>
    `).join("")
    : `<div class="list-row"><span class="text-muted">暂无审计事件</span></div>`;
}

async function refreshPrivacyStatus(silent = false) {
  try {
    const st = await apiFetch("/api/privacy/status");
    applyPrivacyStatus(st);
    if (!silent) showToast("隐私状态与延迟指标已刷新");
  } catch (err) {
    if (!silent) showToast(`刷新审计状态失败：${err.message}`);
  }
}

async function runPrivacyDiskScan() {
  const btn = byId("btn-refresh-audit");
  if (btn.disabled) return;
  btn.disabled = true;
  btn.textContent = "扫描中…";
  try {
    const st = await apiFetch("/api/privacy/scan", { method: "POST" });
    applyPrivacyStatus(st);
    const da = st.disk_audit;
    showToast(`扫描完成：检查 ${da.scanned_files} 个文件，${da.zero_retention_verified ? "未检出残留媒体" : "请核查媒体列表"}`);
  } catch (err) {
    showToast(`目录扫描失败：${err.message}`);
  } finally {
    btn.disabled = false;
    btn.textContent = "重新扫描";
  }
}

async function runPiaAiAudit() {
  const btn = byId("btn-run-pia-ai");
  btn.disabled = true;
  btn.textContent = "研判中…";
  try {
    const res = await apiFetch("/api/ai/privacy-pia", {
      method: "POST",
      body: JSON.stringify({ scene: state.scene }),
    });
    state.lastResponses["privacy_pia_compliance_ai"] = res;
    updateServiceModePill("privacy_pia_compliance_ai", res.mode);
    const d = res.data;
    const complianceLabel =
      d.pia_compliant === true
        ? "规则检查通过"
        : d.pia_compliant === false
          ? "存在待整改项"
          : "规则辅助提示（不出具合规证明）";
    byId("pia-ai-result").innerHTML = `
      <div class="${d.escalate_to_human_interpreter ? "red-block-alert" : "safe-pass-box"}">
        <div class="row-flex space-between">
          <strong>隐私检查：${complianceLabel}</strong>
          <span class="pill ${d.escalate_to_human_interpreter ? "pill-red" : "pill-green"}">
            ${d.escalate_to_human_interpreter ? "需联系真人译员" : "辅助范围内"}
          </span>
        </div>
        <div class="text-small mt-8">${esc(d.escalation_reason)}</div>
        <div class="text-small text-muted mt-8">${esc(d.retention_note)}</div>
      </div>
    `;
    refreshPrivacyStatus(true);
  } catch (err) {
    showToast(`隐私影响评估失败：${err.message}`);
  } finally {
    btn.disabled = false;
    btn.textContent = "隐私影响评估";
  }
}

// -------------------- 视图 6：Ollama 配置中心 (api.json) --------------------

async function loadOllamaConfigView() {
  try {
    const res = await apiFetch("/api/config");
    state.apiConfig = res.config;
    byId("config-file-path").textContent = res.path;
    byId("cfg-default-endpoint").value = res.config.default_ollama_endpoint || "";
    byId("cfg-default-key").value = "";
    byId("cfg-clear-key").checked = false;

    const grid = byId("ollama-services-grid");
    grid.innerHTML = "";
    let configuredCount = 0;
    const services = res.config.ai_services || {};
    Object.entries(services).forEach(([sid, svc], idx) => {
      const effEp = (svc.endpoint || "").trim() || (res.config.default_ollama_endpoint || "").trim();
      const isCfg = Boolean(effEp && (svc.model || "").trim());
      if (isCfg) configuredCount++;
      const localReady = Boolean(state.bootstrap?.services?.[sid]?.local_model_available);
      updateServiceModePill(sid, isCfg ? "configured" : (localReady ? "local_model" : "simulation_fallback"));
      const statusText = isCfg ? "已连接" : (localReady ? "本地模型" : "未配置");

      const card = document.createElement("div");
      card.className = "card";
      card.innerHTML = `
        <div class="card-header">
          <div>
            <div class="card-title">服务 ${idx + 1} · ${esc(svc.name)}</div>
            <div class="card-subtitle mono">${esc(sid)}</div>
          </div>
          <span class="pill ${isCfg || localReady ? "pill-green" : "pill-orange"}">${statusText}</span>
        </div>
        <div class="text-small text-muted" style="line-height:1.5;">
          <strong style="color:var(--text-primary);">服务说明：</strong>${esc(svc.purpose)}
        </div>
        <div class="grid-2">
          <div>
            <label class="field-label">服务地址</label>
            <input class="input input-mono" aria-label="服务 ${idx + 1} 地址" data-sid="${esc(sid)}" data-field="endpoint" value="${esc(svc.endpoint || "")}" placeholder="如 http://127.0.0.1:11434" />
          </div>
          <div>
            <label class="field-label">模型名称</label>
            <input class="input input-mono" aria-label="服务 ${idx + 1} 模型名" data-sid="${esc(sid)}" data-field="model" value="${esc(svc.model || "")}" placeholder="如 qwen2.5:7b" />
          </div>
        </div>
        <div class="grid-2">
          <div>
            <label class="field-label">接口路径</label>
            <input class="input input-mono" aria-label="服务 ${idx + 1} 接口路径" data-sid="${esc(sid)}" data-field="api_path" value="${esc(svc.api_path || "/api/chat")}" />
          </div>
          <div>
            <label class="field-label">温度</label>
            <input class="input input-mono" type="number" step="0.05" min="0" max="1" aria-label="服务 ${idx + 1} 温度" data-sid="${esc(sid)}" data-field="temperature" value="${esc(svc.temperature ?? 0.2)}" />
          </div>
        </div>
        <div class="row-flex space-between">
          <button class="btn btn-ghost btn-sm" data-inspect="${esc(sid)}">查看数据与接口规范</button>
          <button class="btn btn-secondary btn-sm" data-test-sid="${esc(sid)}">测试 Ollama 连通性</button>
        </div>
        <div class="text-small mono text-muted" id="test-res-${esc(sid)}"></div>
      `;
      grid.appendChild(card);
    });

    byId("nav-ai-count").textContent = `${configuredCount}/${Object.keys(services).length}`;

    grid.querySelectorAll("[data-inspect]").forEach(btn => {
      btn.onclick = () => openAiInspectModal(btn.dataset.inspect);
    });
    grid.querySelectorAll("[data-test-sid]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const sid = btn.dataset.testSid;
        if (state.offline) return showToast("离线模式无法测试连接");
        const out = byId(`test-res-${sid}`);
        if (hasUnsavedOllamaEdits()) {
          if (!await saveOllamaConfig(true)) return;
          out.style.color = "var(--color-system-orange)";
          out.textContent = "配置已保存并重置授权，请先在「隐私授权管理」确认接收方后再测试。";
          return;
        }
        out.style.color = "var(--text-secondary)";
        out.textContent = "正在探测 Ollama /api/tags …";
        btn.disabled = true;
        try {
          const r = await apiFetch(`/api/ai/test/${sid}`, { method: "POST" });
          out.style.color = r.ok ? "var(--color-system-green)" : "var(--color-system-orange)";
          out.textContent = r.message || (r.ok ? "连通成功" : "测试未通过");
        } catch (err) {
          out.style.color = "var(--color-system-red)";
          out.textContent = `测试失败：${err.message}`;
        } finally {
          btn.disabled = false;
        }
      });
    });
  } catch (err) {
    showToast(`读取 api.json 失败：${err.message}`);
  }
}

function hasUnsavedOllamaEdits() {
  if (!state.apiConfig) return false;
  if (byId("cfg-default-endpoint").value.trim() !== (state.apiConfig.default_ollama_endpoint || "")) return true;
  if (byId("cfg-default-key").value.trim() || byId("cfg-clear-key").checked) return true;
  for (const input of document.querySelectorAll("#ollama-services-grid [data-sid]")) {
    const svc = state.apiConfig.ai_services?.[input.dataset.sid];
    if (!svc) continue;
    const field = input.dataset.field;
    if (field === "temperature") {
      if (parseFloat(input.value || "0.2") !== Number(svc.temperature ?? 0.2)) return true;
    } else if (input.value.trim() !== String(svc[field] ?? (field === "api_path" ? "/api/chat" : ""))) {
      return true;
    }
  }
  return false;
}

async function saveOllamaConfig(silent = false) {
  if (!state.apiConfig) return false;
  const updates = JSON.parse(JSON.stringify(state.apiConfig));
  updates.default_ollama_endpoint = byId("cfg-default-endpoint").value.trim();
  const key = byId("cfg-default-key").value.trim();
  if (byId("cfg-clear-key").checked) updates.default_api_key = "";
  else if (key) updates.default_api_key = key;

  for (const input of document.querySelectorAll("#ollama-services-grid [data-sid]")) {
    const sid = input.dataset.sid;
    const field = input.dataset.field;
    if (updates.ai_services?.[sid]) {
      if (field === "temperature") {
        const temp = parseFloat(input.value === "" ? "0.2" : input.value);
        if (!Number.isFinite(temp) || temp < 0 || temp > 1) {
          showToast("温度必须在 0 至 1 之间");
          input.focus();
          return false;
        }
        updates.ai_services[sid][field] = temp;
      } else {
        updates.ai_services[sid][field] = input.value.trim();
      }
    }
  }

  try {
    const saved = await apiFetch("/api/config", {
      method: "POST",
      body: JSON.stringify(updates),
    });
    state.apiConfig = saved.config || updates;
    byId("cfg-default-key").value = "";
    byId("cfg-clear-key").checked = false;
    await refreshPrivacyStatus(true);
    if (!silent) {
      showToast("已保存至根目录 api.json");
      loadOllamaConfigView();
    }
    return true;
  } catch (err) {
    showToast(`保存失败：${err.message}`);
    return false;
  }
}

function modeLabel(mode) {
  if (mode === "ollama_live") return "Ollama 在线";
  if (mode === "local_model") return "本地模型";
  if (mode === "local_model_fallback") return "本地模型回退";
  if (mode === "offline_edge_engine") return "离线引擎";
  if (mode === "configured") return "待调用";
  return "本地引擎";
}

function updateServiceModePill(serviceId, mode) {
  const el = byId(`mode-pill-${serviceId}`);
  if (!el) return;
  if (mode === "ollama_live") {
    el.className = "ai-mode-pill live";
    el.textContent = "Ollama 实时";
  } else if (mode === "local_model" || mode === "local_model_fallback") {
    el.className = "ai-mode-pill live";
    el.textContent = mode === "local_model" ? "本地模型" : "本地模型回退";
  } else if (mode === "offline_edge_engine") {
    el.className = "ai-mode-pill sim";
    el.textContent = "端侧离线引擎";
  } else {
    el.className = "ai-mode-pill sim";
    el.textContent = mode === "configured" ? "已配置 · 待调用" : "未配置 · 本地引擎";
  }
}

function openAiInspectModal(serviceId) {
  const svc = state.bootstrap?.services?.[serviceId] || state.apiConfig?.ai_services?.[serviceId];
  if (!svc) return;
  const last = state.lastResponses[serviceId];
  const tg = svc.training_guide || {};
  byId("inspect-title").textContent = svc.name || serviceId;
  byId("inspect-body").innerHTML = `
    <div class="text-small"><strong>服务说明：</strong>${esc(svc.purpose)}</div>
    <div class="text-small"><strong>调用节点：</strong>${esc((svc.call_points || []).join("；") || "主控台")}</div>
    <div class="card-elevated text-small">
      <div class="field-label">模型配置建议</div>
      <div><strong>参考数据集：</strong>${esc((tg.recommended_datasets || []).join("、"))}</div>
      <div class="mt-8"><strong>调优建议：</strong>${esc(tg.fine_tuning_strategy || "")}</div>
      <div class="mt-8"><strong>输入格式：</strong><span class="mono">${esc(tg.input_format || "")}</span></div>
      <div class="mt-8"><strong>输出格式：</strong><span class="mono">${esc(tg.output_format || "")}</span></div>
    </div>
    <div>
      <div class="field-label">请求示例（POST /api/chat）</div>
      <div class="code-block">${esc(JSON.stringify(last?.ai_meta?.ollama_request_preview || {
        model: svc.model || "<未配置>",
        messages: [{ role: "system", content: "..." }, { role: "user", content: "{...}" }],
        stream: false,
        format: "json",
      }, null, 2))}</div>
    </div>
  `;
  openModal("ai-inspect-modal");
}
window.openAiInspectModal = openAiInspectModal;

// -------------------- 隐私控制 & 摄像头脱敏 --------------------

// One source and at most one outstanding frame per view. Never send the video itself.
const feed = byId("hidden-camera-video");
const frame = document.createElement("canvas");
frame.width = frame.height = 128;
const pixels = frame.getContext("2d", {alpha:false});
const captureButton = byId("btn-vision-recognize");
let source = "", blobURL = "", epoch = 0, pendingFrame = null;

function displayResult(message, result) {
  byId("vision-status").textContent = message;
  byId("vision-letter").textContent = result?.label || "?";
  byId("vision-conf").textContent = result ? "首选置信度 " + (result.confidence*100).toFixed(1)+"%" : "尚无字母候选";
  document.querySelectorAll(".ranks > div").forEach((row, i) => {
    const item = result?.top3[i];
    const score = item ? (item.confidence*100).toFixed(1)+"%" : "0%";
    row.querySelector("b").textContent = item?.label || "—";
    row.querySelector("i").style.width = score;
    row.querySelector("output").textContent = item ? score : "—";
  });
}

function stopCamera() {
  ++epoch;
  source = "";
  clearInterval(state.visionTimer);
  pendingFrame?.abort();
  pendingFrame = null;
  feed.onerror = feed.onloadeddata = feed.onseeked = null;
  feed.pause();
  state.cameraStream?.getTracks().forEach(track => track.stop());
  state.cameraStream = null;
  feed.srcObject = null;
  feed.removeAttribute("src");
  feed.load();
  if (blobURL) URL.revokeObjectURL(blobURL);
  blobURL = "";
  pixels.clearRect(0,0,128,128);
  byId("capture-cover").hidden = false;
  feed.hidden = byId("release-video").hidden = captureButton.disabled = true;
  byId("btn-camera-toggle").querySelector("span").textContent = "开启摄像头";
  byId("feed-status").lastChild.textContent = "等待导入";
  displayResult("等待识别");
}

function failFeed(message) {
  stopCamera();
  displayResult(message);
  showToast(message);
}

function connectFeed(kind, label, url) {
  const current = epoch;
  source = kind;
  byId("capture-cover").hidden = true;
  feed.hidden = byId("release-video").hidden = false;
  byId("feed-status").lastChild.textContent = label;
  feed.controls = kind !== "camera";
  feed.onerror = () => {
    if (current === epoch && feed.error) failFeed("无法播放，请换用 MP4 或 WebM");
  };
  feed.onloadeddata = () => {
    if (current !== epoch || feed.readyState < 2) return;
    feed.onloadeddata = null;
    captureButton.disabled = false;
    recognizeVisionFrame();
    state.visionTimer = setInterval(() => {
      if (!feed.paused && !feed.ended) recognizeVisionFrame();
    }, 650);
  };
  feed.onseeked = () => {
    pendingFrame?.abort();
    pendingFrame = null;
    recognizeVisionFrame();
  };
  if (kind === "camera") feed.srcObject = state.cameraStream;
  else feed.src = url;
  feed.play().catch(() => {
    if (current === epoch && !feed.error && feed.paused) {
      if (kind === "camera") failFeed("摄像头预览失败，请重试");
      else showToast("请点击视频播放");
    }
  });
}

async function toggleCamera(localOnly = false) {
  if (source === "camera" || source === "request") return stopCamera();
  if (!state.authorized && localOnly !== true) return openModal("consent-modal");
  stopCamera();
  const current = epoch;
  source = "request";
  byId("btn-camera-toggle").querySelector("span").textContent = "取消开启";
  try {
    const stream = await navigator.mediaDevices.getUserMedia({video:true, audio:false});
    if (current !== epoch || document.hidden) {
      stream.getTracks().forEach(track => track.stop());
      return;
    }
    state.cameraStream = stream;
    stream.getVideoTracks()[0].onended = () => {
      if (current === epoch) failFeed("摄像头已断开");
    };
    byId("btn-camera-toggle").querySelector("span").textContent = "关闭摄像头";
    connectFeed("camera", "摄像头 · 本机");
  } catch (e) {
    if (current === epoch) failFeed(e.name === "NotAllowedError" ? "未获摄像头权限" : "摄像头不可用，请检查设备");
  }
}

async function recognizeVisionFrame() {
  if (pendingFrame || !source || feed.readyState < 2 || feed.seeking) return;
  const side = Math.min(feed.videoWidth,feed.videoHeight);
  if (!side) return;
  const job = pendingFrame = new AbortController();
  const timer = setTimeout(() => job.abort(), 30000);
  captureButton.disabled = true;
  if (byId("vision-letter").textContent === "?") displayResult("本机分析中…");
  try {
    pixels.drawImage(feed,(feed.videoWidth-side)/2,(feed.videoHeight-side)/2,side,side,0,0,128,128);
    const result = await requestJSON("/api/ai/vision-recognize",{
      method:"POST", signal:job.signal,
      body:JSON.stringify({image:frame.toDataURL("image/jpeg",.9)})
    });
    if (pendingFrame === job) displayResult(result.data.confidence < .7 ? "把握较低，请核对" : "候选字母",result.data);
  } catch {
    if (pendingFrame === job) {
      clearInterval(state.visionTimer);
      displayResult("识别失败，请点按重试");
    }
  } finally {
    clearTimeout(timer);
    if (pendingFrame === job) {
      pendingFrame = null;
      captureButton.disabled = false;
    }
  }
}

byId("import-video").onclick = () => byId("video-file").click();
byId("video-file").onchange = event => {
  const file = event.target.files[0];
  event.target.value = "";
  if (!file) return;
  stopCamera();
  blobURL = URL.createObjectURL(file);
  connectFeed("file","本地视频",blobURL);
};
document.querySelectorAll("[data-sample]").forEach(btn => {
  btn.onclick = () => {
    stopCamera();
    connectFeed("sample","样片 · "+btn.textContent,"/api/samples/"+btn.dataset.sample);
  };
});
byId("release-video").onclick = stopCamera;
byId("btn-consent-device").onclick = () => {
  closeModal("consent-modal");
  toggleCamera(true);
};
byId("privacy-details").onclick = () => openModal("consent-modal");
window.addEventListener("pagehide",stopCamera);
document.addEventListener("visibilitychange", () => { if (document.hidden && source) stopCamera(); });

// -------------------- 初始化入口 --------------------

// The landing film is a bundled asset; it never enters the camera/recognition pipeline.
function setupWelcome() {
  const welcome = byId("welcome");
  const workspace = document.querySelector(".app-window");
  const film = byId("welcome-film");
  const motion = byId("entry-motion");
  const nav = byId("entry-nav");
  const toggle = byId("entry-toggle");
  const extra = byId("entry-extra");
  const more = byId("extra-toggle");
  const compact = matchMedia("(max-width: 1023px)");
  const reduce = matchMedia("(prefers-reduced-motion: reduce)");
  const buttons = new Map([...document.querySelectorAll(".nav-item[data-view]")].map(b => [b.dataset.view, b]));
  let paused = reduce.matches;

  const seek = byId("film-seek");
  const bars = Array.from({length:58}, (_, i) => {
    const bar = document.createElement("i");
    const texture = .5 + .5 * Math.abs(Math.sin(i*1.27) * Math.cos(i*.63));
    bar.style.height = Math.round(16 + Math.sin(i/57 * Math.PI) * texture * 80) + "%";
    byId("wave-bars").appendChild(bar);
    return bar;
  });
  function clock(seconds) {
    return Math.floor(seconds / 60) + ":" + String(Math.floor(seconds % 60)).padStart(2, "0");
  }
  function updateTime() {
    if (!Number.isFinite(film.duration) || !film.duration) return;
    const progress = film.currentTime / film.duration;
    seek.value = Math.round(progress * 1000);
    seek.setAttribute("aria-valuetext", clock(film.currentTime) + " / " + clock(film.duration));
    byId("film-time").textContent = clock(film.currentTime);
    byId("film-length").textContent = clock(film.duration);
    bars.forEach((bar,i) => bar.classList.toggle("elapsed", i <= progress * 57));
  }
  film.ontimeupdate = film.onloadedmetadata = updateTime;
  function reflectMotion() {
    const label = film.paused ? "播放短片" : "暂停短片";
    motion.title = label;
    motion.setAttribute("aria-label", label);
    motion.classList.toggle("paused", film.paused);
    byId("film-status").textContent = film.ended ? "已结束" : film.paused ? "已暂停" : "播放中";
    welcome.classList.toggle("still", film.paused);
  }
  function syncFilm() {
    if (!welcome.hidden && !film.hasAttribute("src")) {
      film.preload = "metadata";
      film.src = "/static/hands.webm";
    }
    if (paused || document.hidden || welcome.hidden) film.pause();
    else film.play().catch(reflectMotion);
    reflectMotion();
  }
  film.onplay = film.onpause = reflectMotion;
  film.onended = () => { paused = true; reflectMotion(); };
  film.onerror = () => {
    welcome.classList.add("still");
    byId("film-status").textContent = "短片不可用";
    welcome.querySelectorAll(".film-card button,.film-card input").forEach(el => el.disabled = true);
  };
  function jump(to) {
    if (!Number.isFinite(film.duration)) return;
    film.currentTime = Math.max(0, Math.min(to, film.duration));
    updateTime();
  }
  seek.oninput = () => jump(film.duration * seek.value / 1000);
  byId("film-back").onclick = () => jump(film.currentTime - 2);
  byId("film-next").onclick = () => jump(film.currentTime + 2);
  byId("film-restart").onclick = () => { jump(0); paused = false; syncFilm(); };
  byId("film-loop").onclick = e => {
    film.loop = !film.loop;
    e.currentTarget.setAttribute("aria-pressed", String(film.loop));
  };
  byId("film-rate").onclick = e => {
    film.playbackRate = film.playbackRate === 1 ? .5 : 1;
    e.currentTarget.textContent = "速度　" + film.playbackRate + "×";
  };
  motion.onclick = () => { paused = !film.paused; syncFilm(); };
  reduce.onchange = () => { paused = reduce.matches; syncFilm(); };
  document.addEventListener("visibilitychange", syncFilm);

  function showMore(open) {
    extra.hidden = !open && !compact.matches;
    more.setAttribute("aria-expanded", String(open));
  }
  function menu(open) {
    showMore(false);
    welcome.classList.toggle("expanded", open);
    toggle.setAttribute("aria-expanded", String(open));
    toggle.setAttribute("aria-label", open ? "关闭菜单" : "打开菜单");
    nav.inert = compact.matches && !open;
    byId("entry-content").inert = open;
  }
  compact.onchange = () => menu(false);
  toggle.onclick = () => {
    const open = !welcome.classList.contains("expanded");
    menu(open);
    if (open) nav.querySelector("button").focus({preventScroll:true});
  };
  more.onclick = () => showMore(extra.hidden);
  byId("entry-shade").onclick = () => { menu(false); toggle.focus(); };
  welcome.addEventListener("click", e => {
    if (!e.target.closest(".extra-links")) showMore(false);
    const btn = e.target.closest("[data-open]");
    if (!btn) return;
    history.pushState(null, "", "#" + btn.dataset.open);
    route();
  });
  welcome.addEventListener("keydown", e => {
    if (e.key !== "Escape") return;
    if (compact.matches) { menu(false); toggle.focus(); }
    else if (!extra.hidden) { showMore(false); more.focus(); }
  });
  function route() {
    const key = location.hash.slice(1);
    const target = buttons.get(key);
    menu(false);
    if (welcome.hidden !== !!target) window.scrollTo(0, 0);
    welcome.hidden = !!target;
    workspace.hidden = !target;
    syncFilm();
    if (target) {
      target.click();
      const heading = document.querySelector(".view-section.active h1");
      if (heading) { heading.tabIndex = -1; heading.focus({preventScroll:true}); }
      target.scrollIntoView({block:"nearest",inline:"nearest"});
    } else {
      stopCamera();
      cancelPendingSign();
      pauseSign(true);
      if (byId("ai-drawer").open) byId("ai-drawer").close();
      document.querySelectorAll(".modal-backdrop.open:not(.intro)").forEach(el => closeModal(el.id));
    }
  }
  byId("go-home").onclick = () => {
    history.pushState(null, "", location.pathname + location.search);
    route();
    byId("entry-start").focus({preventScroll:true});
  };
  window.addEventListener("hashchange", route);
  route();
}

async function initApp() {
  setupNavigation();
  setupCopilotView();

  setupSignPlayer();
  setupWelcome();

  // NMF 滑块联动
  ["brow_raise", "brow_furrow", "head_shake", "lip_tension"].forEach((k) => {
    const el = byId(`nmf-${k}`);
    el.addEventListener("input", () => {
      if (k === "head_shake" && Number(el.value) >= 0.55) state.headNod = 0;
      byId(`val-${k}`).textContent = Number(el.value).toFixed(2);
    });
  });
  byId("uplink-gloss-input").addEventListener("input", () => { state.headNod = 0; });

  // 按钮绑定
  byId("btn-run-uplink").addEventListener("click", runUplinkDecode);
  byId("btn-run-lab-audit").addEventListener("click", runLabAudit);
  byId("btn-run-dialect").addEventListener("click", runDialectAdapt);
  byId("btn-refresh-audit").addEventListener("click", runPrivacyDiskScan);
  byId("btn-run-pia-ai").addEventListener("click", runPiaAiAudit);
  byId("btn-reload-config").addEventListener("click", loadOllamaConfigView);
  byId("btn-save-config").addEventListener("click", () => saveOllamaConfig(false));
  byId("btn-camera-toggle").addEventListener("click", toggleCamera);
  byId("btn-vision-recognize").addEventListener("click", recognizeVisionFrame);
  byId("btn-call-interpreter").addEventListener("click", () => openModal("interpreter-modal"));
  byId("btn-open-consent").addEventListener("click", () => openModal("consent-modal"));
  // 会话即焚
  byId("btn-burn-session").addEventListener("click", async () => {
    stopCamera();
    invalidatePlayback();
    byId("staff-spoken-input").value = "";
    try {
      await apiFetch("/api/privacy/burn", { method: "POST" });
      history.replaceState(null, "", "#dual-screen");
      location.reload();
    } catch (err) {
      showToast(`清空会话失败：${err.message}`);
    }
  });

  // 离线模式切换
  byId("btn-offline-toggle").addEventListener("click", async () => {
    const btn = byId("btn-offline-toggle");
    btn.disabled = true;
    try {
      const st = await apiFetch("/api/privacy/status");
      const next = !st.offline_mode;
      await apiFetch("/api/privacy/offline", { method: "POST", body: JSON.stringify({ offline: next }) });
      await refreshPrivacyStatus(true);
      showToast(next ? "已切换至离线模式" : "已恢复在线服务");
    } catch (err) {
      showToast(`切换离线模式失败：${err.message}`);
    } finally {
      btn.disabled = false;
    }
  });

  // 知情同意弹窗
  async function consent(signed) {
    if (!signed) stopCamera();
    try {
      await apiFetch("/api/privacy/consent", { method: "POST", body: JSON.stringify({signed}) });
      state.authorized = signed;
      closeModal("consent-modal");
      await refreshPrivacyStatus(true);
    } catch {
      showToast("更新授权状态失败，请重试");
    }
  }
  byId("btn-consent-agree").onclick = () => consent(true);
  byId("btn-consent-decline").onclick = () => consent(false);

  // 拉取初始化数据
  try {
    state.bootstrap = await apiFetch("/api/bootstrap");
    renderUplinkPresets();
    renderStaffTemplates();
    renderDialectRegistry(state.bootstrap.dialect_registry);
    await loadOllamaConfigView();
    await refreshPrivacyStatus(true);

    // 首次进入弹出《个保法》第28条知情同意
    if (!state.bootstrap.privacy_status.consent_signed) {
      const intro = byId("consent-modal");
      intro.removeAttribute("role");
      intro.removeAttribute("aria-modal");
      byId("consent-slot").append(intro);
      intro.classList.add("open","intro");
    }
  } catch (err) {
    showToast(`后端连接异常：${err.message}`);
  }
}

document.addEventListener("DOMContentLoaded", initApp);
