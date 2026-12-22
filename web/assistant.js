// One in-memory conversation shared by the full page and the quick drawer.
(() => {
  const el = id => document.getElementById(id);
  const drawer = el("ai-drawer"), panel = el("ai-panel"), field = el("ai-question");
  const thread = el("ai-thread"), messages = el("ai-messages");
  const select = el("ai-select"), send = el("ai-send"), status = el("ai-status");
  const nav = key => document.querySelector('.nav-item[data-view="'+key+'"]');
  const current = () => document.querySelector(".nav-item.active").dataset.view;
  const labels = {
    ask:["今天想问什么？","自由提问与追问","M3 4h18v13H9l-5 4v-4H3z M8 10h.1M12 10h.1M16 10h.1"],
    clarify:["哪里还没说清楚？","揪出模糊的说法","M15 15l6 6M18 10a8 8 0 1 1-16 0 8 8 0 1 1 16 0M8 8q1-4 4-1t-2 4m0 2h.1"],
    plain:["把长句拆开，一行说一件事","长句拆成短行","M3 5h18M3 10h10M3 15h13M3 20h8"],
    reverse:["换个角度，确认理解是否一致","替对方复述一遍","M3 7h18l-5-5M21 17H3l5 5"],
    rehearse:["下一轮对话，先在这里练一遍","模拟真实对话","M2 4h14v10H8l-4 3v-3H2z M19 9h3v10h-3v3l-4-3h-5v-2"],
    dialect:["这句方言可能是什么意思？","理解方言再求证","M3 9v6m4-10v14m5-17v20m5-16v12m4-9v6"],
    compare:["原句和转述，哪里不一样？","核对数字和否定","M3 4h6v16H3zM15 4h6v16h-6z M6 9h.1m12 4h.1"],
    reply:["准备三句可以直接展示的回复","确认、重说、追问","M10 4l-8 8 8 8v-5q7-1 12 5Q20 8 10 9z"]
  };
  let catalog, task="ask", origin="dual-screen", offset=0, job=null, turns=[];
  const idle = "Ctrl + Enter 发送 · 仅在本机处理";
  const sourceGuide = () => {
    if (origin==="dual-screen") return "uplink-sign";
    if (origin==="text-to-sign") return "downlink-asr";
    if (origin==="triage-policy") return state.copilotMode==="gov_policy" ? "gov-plain" : "medical-triage";
    return origin;
  };
  function sourceValue() {
    switch (origin) {
      case "dual-screen": return el("uplink-gloss-input").value;
      case "text-to-sign": return el("staff-spoken-input").value;
      case "triage-policy": return el("copilot-user-input").value;
      case "anti-hallucination": return "原句："+el("lab-source-text").value+"\n转述："+el("lab-gloss-text").value;
      case "dialect-studio": return [el("dialect-region").value,el("dialect-term").value,el("dialect-desc").value].map(v=>v.trim()).filter(Boolean).join(" · ");
      default: return "";
    }
  }
  function originLabel() {
    const title=nav(origin).querySelector(".nav-item-left span").textContent;
    const restricted = ["privacy-audit","ollama-config"].includes(origin);
    el("ai-back").textContent="返回"+title;
    el("ai-origin").textContent=restricted ? "来自"+title+" · 不读取设置或审计记录" : "来自"+title+" · 仅手动带入内容";
    el("ai-import").hidden=restricted;
    el("ai-other").hidden=origin!=="text-to-sign";
    el("ai-import").textContent=origin==="text-to-sign" ? "带入对方原话" : "带入原文";
  }
  function fill(text) {
    if (job) return;
    if (!text.trim()) { status.textContent="没有可带入的原文，请先在来源页填写。"; return; }
    const next=field.value.trim() ? field.value.trimEnd()+"\n"+text : text;
    if (next.length>field.maxLength) { status.textContent="内容太长，请手动复制一段。"; return; }
    field.value=next;
    field.focus();
    field.setSelectionRange(next.length,next.length);
    status.textContent="已填入，确认或编辑后再发送。";
  }
  function choose(key) {
    if (!catalog || job) return;
    task=key;
    const item=catalog.tasks.find(x=>x.key===key);
    el("ai-title").textContent=item.title;
    el("ai-lead").textContent=labels[key][0];
    el("ai-example").textContent="试一试："+item.example+"  ↗";
    select.value=key;
    document.querySelectorAll("[data-ai-task]").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.aiTask===key)));
    if (turns.length) status.textContent=item.title+" · 只接续同一任务的最近三轮";
  }
  function controls(busy) {
    send.textContent=busy ? "停止生成" : "发送";
    field.readOnly=busy;
    for (const b of document.querySelectorAll("[data-ai-task],#ai-select,#ai-inspire,#ai-import,#ai-other,#ai-example")) b.disabled=busy;
  }
  function reset() {
    stop();
    turns=[];
    field.value="";
    messages.replaceChildren();
    el("ai-welcome").hidden=false;
    el("ai-copy").hidden=true;
    choose("ask");
    status.textContent=idle;
  }
  function stop() {
    if (!job) return;
    const pending=job;
    job=null;
    pending.abort.abort();
    field.value=pending.q;
    pending.row.remove();
    el("ai-welcome").hidden=turns.length>0;
    controls(false);
    status.textContent="已停止，原问题已保留。";
  }
  function line(parent, tag, text) {
    const node=document.createElement(tag);
    node.textContent=text;
    parent.append(node);
    return node;
  }
  function latest() { thread.scrollTop=thread.scrollHeight; }
  async function ask() {
    if (job) { stop(); return; }
    const q=field.value.trim();
    if (!q) { status.textContent="请输入问题，或选择一条示例。"; field.focus(); return; }
    if (!catalog) { await load(); if (!catalog || field.value.trim()!==q) return; }
    if (job) return;
    const row=line(messages,"article","");
    const token=job={row,q,abort:new AbortController()};
    const mode=task;
    const history=turns.filter(t=>t.mode===mode).slice(-3).map(({question,answer})=>({question,answer}));
    el("ai-welcome").hidden=true;
    line(row,"h4",el("ai-title").textContent+" · 我");
    line(row,"p",q);
    line(row,"h4","指语助手");
    const answer=line(row,"p","正在本机生成…");
    field.value="";
    controls(true);
    status.textContent="正在本机生成，可随时停止。";
    latest();
    try {
      const resp=await fetch("/api/assistant/answer",{
        method:"POST", headers:{"Content-Type":"application/json"},
        body:JSON.stringify({task:mode,question:q,history,local_only:true}),signal:token.abort.signal
      });
      if (!resp.ok) throw Error("本机助手没有响应，请重新启动网页版。");
      const reader=resp.body.getReader(), decoder=new TextDecoder();
      let tail="";
      for (;;) {
        const {done,value}=await reader.read();
        if (job!==token) return;
        if (done) throw Error("生成中断，请重试。");
        const parts=(tail+decoder.decode(value,{stream:true})).split("\n");
        tail=parts.pop();
        for (const part of parts) {
          if (!part) continue;
          const msg=JSON.parse(part);
          if (msg.kind==="error") throw Error(msg.text);
          answer.textContent=msg.text;
          latest();
          if (msg.kind==="answer") {
            line(row,"small",msg.note);
            turns.push({mode,question:q,answer:msg.text});
            if (turns.length>24) { turns.shift(); messages.firstChild.remove(); }
            job=null;
            controls(false);
            el("ai-copy").hidden=false;
            status.textContent="回答已生成，可继续追问。";
            latest();
            return;
          }
        }
      }
    } catch (e) {
      if (job!==token) return;
      stop();
      status.textContent=e instanceof TypeError ? "连接中断，请检查网页版服务。" : e.message;
    }
  }
  function attach() {
    if (drawer.open) drawer.close();
    el("ai-place").append(panel);
    originLabel();
    latest();
  }
  // Never send a question or page data while preparing local weights.
  let warming;
  function prepare() {
    if (!warming) warming = requestJSON("/api/assistant/warm",{method:"POST"})
      .then(data=>{ if (!data.ready) warming=null; })
      .catch(()=>{ warming=null; });
  }
  function open(taskKey) {
    if (document.querySelector(".modal-backdrop.open:not(.intro)")) return;
    prepare();
    if (current()!=="ai-hub") {
      origin=current();
      originLabel();
      el("ai-dock").append(panel);
      if (!drawer.open) drawer.showModal();
    }
    if (taskKey && !job) { if (catalog) choose(taskKey); else task=taskKey; }
    field.focus();
    latest();
  }
  let loading;
  function load() {
    if (loading) return loading;
    loading=requestJSON("/api/assistant/tasks",{}).then(data=>{
      catalog=data;
      for (const item of data.tasks) {
        const [,summary,path]=labels[item.key];
        const b=document.createElement("button");
        b.dataset.aiTask=item.key;
        b.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="'+path+'"/></svg>';
        line(b,"b",item.title);
        line(b,"small",summary);
        b.onclick=()=>{choose(item.key);if (innerWidth<800) field.focus();};
        el("ai-tools").append(b);
        select.add(new Option(item.title,item.key));
      }
      choose(task);
      controls(false);
      status.textContent=idle;
    }).catch(()=>{
      loading=null;
      status.textContent="本机助手未连接。请重启网页版或点击发送重试。";
    });
    return loading;
  }
  document.addEventListener("click",event=>{
    const button=event.target.closest(".nav-item[data-view]");
    if (!button) return;
    if (button.dataset.view==="ai-hub") {
      if (current()!=="ai-hub") {
        origin=current();
        offset=document.querySelector(".main-content").scrollTop;
      }
      prepare();
      attach();
      if (!catalog) load();
    }
  },true);
  el("ai-back").onclick=()=>{
    nav(origin).click();
    document.querySelector(".main-content").scrollTop=offset;
  };
  el("ai-open").onclick=()=>open();
  el("ai-close").onclick=()=>drawer.close();
  el("ai-expand").onclick=()=>{drawer.close();nav("ai-hub").click();field.focus({preventScroll:true});if (innerWidth<1041) panel.scrollIntoView({block:"start"});};
  drawer.addEventListener("close",()=>{if (!drawer.open) attach();});
  select.onchange=()=>choose(select.value);
  el("ai-inspire").onclick=()=>{
    if (!catalog) return;
    const [key,question]=catalog.guides[sourceGuide()];
    choose(key);fill(question);
  };
  el("ai-example").onclick=()=>{if (!catalog) return; const item=catalog.tasks.find(t=>t.key===task); if (item) fill(item.example);};
  el("ai-import").onclick=()=>fill(sourceValue());
  el("ai-other").onclick=()=>fill(el("uplink-gloss-input").value);
  el("ai-new").onclick=reset;
  el("ai-copy").onclick=async()=>{
    if (!turns.length) return;
    try { await navigator.clipboard.writeText(turns.at(-1).answer); status.textContent="已复制最后一条回答。"; }
    catch { status.textContent="请选中回答后手动复制。"; }
  };
  send.onclick=ask;
  field.addEventListener("keydown",e=>{
    if ((e.ctrlKey || e.metaKey) && e.key==="Enter" && !e.isComposing && !job) {e.preventDefault();ask();}
  });
  document.addEventListener("keydown",e=>{
    if (e.key==="F2" || ((e.ctrlKey || e.metaKey) && e.key.toLowerCase()==="k")) {
      e.preventDefault();
      if (drawer.open) drawer.close();else open();
    }
  });
  for (const id of ["btn-consent-decline","btn-burn-session"]) el(id).addEventListener("click", reset);
  for (const id of ["btn-consent-agree","btn-offline-toggle"]) el(id).addEventListener("click",stop);
  window.addEventListener("pagehide",reset);
  const modes = {
    sign_nmf_translator:"clarify",
    triage_policy_copilot:"rehearse", anti_hallucination_auditor:"compare",
    dialect_fewshot_adapter:"dialect", privacy_pia_compliance_ai:"ask"
  };
  for (const [key,mode] of Object.entries(modes)) {
    const bar=el("mode-pill-"+key)?.closest(".ai-purpose-bar");
    if (!bar) continue;
    const button=document.createElement("button");
    button.className="btn btn-sm";
    button.textContent="问 Qwen";
    button.dataset.quickAi=mode;
    bar.append(button);
  }
  document.querySelectorAll("[data-quick-ai]").forEach(b=>b.onclick=()=>open(b.dataset.quickAi));
  document.querySelectorAll("[data-prompt]").forEach(b=>b.onclick=()=>{
    open(b.dataset.prompt);
    fill(b.querySelector("span").textContent);
  });
  originLabel();
  controls(true);
  send.textContent="发送";
  load();
})();
