import { AnnaAppRuntime } from "/static/anna-apps/_sdk/latest/index.js";

const TOOL_ID = "tool-amankhan1009-enterprise-support-agent-tcsnwrrh";
const STORAGE_KEY = "enterprise-support-agent:threads";

let anna = null;
let threads = [];
let activeThreadId = null;

const el = {
  threadSelect: document.getElementById("thread-select"),
  newThreadBtn: document.getElementById("new-thread-btn"),
  chatLog: document.getElementById("chat-log"),
  msgInput: document.getElementById("msg-input"),
  sendBtn: document.getElementById("send-btn"),
  hitlCard: document.getElementById("hitl-card"),
  hitlMeta: document.getElementById("hitl-meta"),
  hitlInput: document.getElementById("hitl-input"),
  hitlSubmitBtn: document.getElementById("hitl-submit-btn"),
  statusBar: document.getElementById("status-bar"),
  step1: document.getElementById("step-1"),
  step2: document.getElementById("step-2"),
  step3: document.getElementById("step-3"),
};

function applyTheme(theme) {
  const resolved = theme === "light" ? "light" : "dark";
  document.documentElement.setAttribute("data-theme", resolved);
}

function initThemeSync() {
  const params = new URLSearchParams(window.location.search);
  const urlTheme = params.get("theme");
  if (urlTheme === "light" || urlTheme === "dark") {
    applyTheme(urlTheme);
  } else if (window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches) {
    applyTheme("light");
  } else {
    applyTheme("dark");
  }

  window.addEventListener("message", (event) => {
    const data = event?.data;
    if (data && data.kind === "event" && data.event === "theme.changed" && data.payload?.theme) {
      applyTheme(data.payload.theme);
    }
  });
}

function setStepper(stage) {
  el.step1.className = "step";
  el.step2.className = "step";
  el.step3.className = "step";
  if (stage === "processing") {
    el.step1.classList.add("active");
  } else if (stage === "human") {
    el.step1.classList.add("done");
    el.step2.classList.add("warn");
  } else if (stage === "completed") {
    el.step1.classList.add("done");
    el.step2.classList.add("done");
    el.step3.classList.add("done");
  } else {
    el.step1.classList.add("active");
  }
}

function setStatus(text) {
  el.statusBar.textContent = text;
}

function generateThreadId() {
  return "ticket-" + Math.random().toString(36).slice(2, 8);
}

async function saveThreads() {
  if (!anna) return;
  try {
    await anna.storage.set({ key: STORAGE_KEY, value: threads });
  } catch (_) {
    // Non-fatal in standalone preview
  }
}

function renderThreadOptions() {
  el.threadSelect.innerHTML = "";
  for (const t of threads) {
    const opt = document.createElement("option");
    opt.value = t.thread_id;
    opt.textContent = t.title || t.thread_id;
    if (t.thread_id === activeThreadId) opt.selected = true;
    el.threadSelect.appendChild(opt);
  }
}

function renderMessages(messages, waitingForHuman, interruptData) {
  el.chatLog.innerHTML = "";
  if (!messages || messages.length === 0) {
    const empty = document.createElement("div");
    empty.className = "empty";
    empty.textContent = "Submit a support request or click a sample scenario above to begin.";
    el.chatLog.appendChild(empty);
    setStepper("idle");
  } else {
    for (const m of messages) {
      const div = document.createElement("div");
      div.className = "msg " + (m.role === "user" ? "user" : "assistant");
      div.textContent = m.content;
      el.chatLog.appendChild(div);
    }
    el.chatLog.scrollTop = el.chatLog.scrollHeight;
    setStepper(waitingForHuman ? "human" : "completed");
  }

  if (waitingForHuman) {
    el.hitlCard.classList.add("visible");
    const reason = interruptData?.escalation_reason || "sensitive_request";
    const intent = interruptData?.intent || "unknown";
    el.hitlMeta.textContent = `Intent: ${intent} | Reason: ${reason}`;
    el.msgInput.disabled = true;
    el.sendBtn.disabled = true;
  } else {
    el.hitlCard.classList.remove("visible");
    el.msgInput.disabled = false;
    el.sendBtn.disabled = false;
  }
}

async function invokeTool(method, args) {
  const out = await anna.tools.invoke({
    tool_id: TOOL_ID,
    method,
    args,
  });
  if (out && out.success === false) {
    throw new Error(out.error || "Tool invocation failed");
  }
  return out?.data ?? out;
}

async function loadThread(threadId) {
  activeThreadId = threadId;
  renderThreadOptions();
  setStatus(`Loading ${threadId}…`);
  try {
    const hist = await invokeTool("get_history", { thread_id: threadId });
    renderMessages(hist.messages, hist.waiting_for_human, hist.interrupt_data);
    setStatus(`Ready (${threadId})`);
  } catch (e) {
    setStatus("Error loading history: " + e.message);
  }
}

async function handleSend(prefillText = null) {
  const message = (prefillText ?? el.msgInput.value).trim();
  if (!message || !activeThreadId) return;
  if (!prefillText) el.msgInput.value = "";

  setStepper("processing");
  setStatus("Running LangGraph workflow…");
  el.sendBtn.disabled = true;

  try {
    const t = threads.find((x) => x.thread_id === activeThreadId);
    if (t && t.title === "New Ticket") {
      t.title = message.slice(0, 32);
      await saveThreads();
      renderThreadOptions();
    }

    const res = await invokeTool("submit_support", {
      thread_id: activeThreadId,
      message,
    });
    await loadThread(activeThreadId);
    if (res.status === "human_review_required") {
      setStatus("Paused at interrupt() — awaiting human confirmation.");
    } else {
      setStatus(`Completed (${res.intent || "resolved"} via ${res.routing_source || "graph"})`);
    }
  } catch (e) {
    setStatus("Error: " + e.message);
    el.sendBtn.disabled = false;
  }
}

async function handleResume() {
  const decision = el.hitlInput.value.trim();
  if (!decision || !activeThreadId) return;

  el.hitlSubmitBtn.disabled = true;
  setStatus("Resuming workflow via Command(resume=...)…");
  try {
    await invokeTool("resume_support", {
      thread_id: activeThreadId,
      human_response: decision,
    });
    el.hitlInput.value = "";
    await loadThread(activeThreadId);
    setStatus("Workflow resumed and completed.");
  } catch (e) {
    setStatus("Resume error: " + e.message);
  } finally {
    el.hitlSubmitBtn.disabled = false;
  }
}

async function main() {
  initThemeSync();
  try {
    anna = await AnnaAppRuntime.connect();
    await anna.window.set_title({ title: "Enterprise Support Agent" });
    if (anna.theme) applyTheme(anna.theme);
    if (typeof anna.on === "function") {
      anna.on("theme.changed", (payload) => {
        if (payload?.theme) applyTheme(payload.theme);
      });
    }
  } catch (e) {
    setStatus("Standalone preview (no Anna host detected). Run `anna-app dev`.");
    return;
  }

  try {
    const saved = await anna.storage.get({ key: STORAGE_KEY });
    if (saved?.exists && Array.isArray(saved.value) && saved.value.length > 0) {
      threads = saved.value;
    }
  } catch (_) {}

  if (threads.length === 0) {
    threads = [{ thread_id: generateThreadId(), title: "New Ticket" }];
    await saveThreads();
  }

  el.threadSelect.addEventListener("change", () => loadThread(el.threadSelect.value));
  el.newThreadBtn.addEventListener("click", async () => {
    const tid = generateThreadId();
    threads.unshift({ thread_id: tid, title: "New Ticket" });
    await saveThreads();
    await loadThread(tid);
  });
  el.sendBtn.addEventListener("click", () => handleSend());
  el.msgInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter") handleSend();
  });
  el.hitlSubmitBtn.addEventListener("click", handleResume);

  for (const chip of document.querySelectorAll(".chip")) {
    chip.addEventListener("click", () => {
      if (!el.msgInput.disabled) handleSend(chip.dataset.prompt);
    });
  }

  await loadThread(threads[0].thread_id);
}

main();
