const API = "";
const PAGE_SIZE = 10;
const S = {
  token: sessionStorage.getItem("novastore_token"),
  user: null,
  page: 1,
  pages: 1,
  total: 0,
  bucket: "all",
  tickets: [],
  active: null,
  timer: null,
  view: "overview",
  followUps: [],
  aiTimer: null
};
const $ = id => document.getElementById(id);
const role = () => S.user?.role || "";
const isStaff = () => ["Admin", "Agent"].includes(role());
const headers = extra => ({ ...extra, ...(S.token ? { Authorization: `Bearer ${S.token}` } : {}) });

async function request(path, opts = {}) {
  const h = headers(opts.headers || {});
  if (opts.body) h["Content-Type"] = "application/json";
  const r = await fetch(API + path, { ...opts, headers: h });
  if (r.status === 401) {
    logout();
    throw Error("Session expired. Please sign in again.");
  }
  if (r.status === 204) return null;
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw Error(d.detail || d.message || "Request failed.");
  return d;
}

function esc(v) {
  return String(v ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function slug(v) { return String(v || "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, ""); }
function pill(v, t) { return `<span class="pill ${t}-${slug(v)}">${esc(v || "—")}</span>`; }
function notice(msg, type = "error") { $("notice").textContent = msg; $("notice").className = `notice ${type}`; }
function clearNotice() { $("notice").classList.add("hidden"); }

function setAuthMode(mode) {
  const signup = mode === "signup";
  document.body.classList.toggle("deep-galaxy", signup);
  $("loginForm").classList.toggle("hidden", signup);
  $("registerForm").classList.toggle("hidden", !signup);
  $("showSignIn").classList.toggle("active", !signup);
  $("showSignUp").classList.toggle("active", signup);
  $("loginError").textContent = "";
  $("registerError").textContent = "";
}
function showLogin() {
  $("loginView").classList.remove("hidden");
  $("appView").classList.add("hidden");
  setAuthMode("signin");
}
function logout() {
  sessionStorage.removeItem("novastore_token");
  S.token = null;
  S.user = null;
  showLogin();
}

function navItems() {
  const items = role() === "Customer"
    ? [["overview", "◫", "My tickets"], ["create", "＋", "Submit a ticket"]]
    : role() === "Agent"
      ? [["overview", "▤", "My queue"], ["create", "＋", "Create ticket"]]
      : [["overview", "◫", "All tickets"], ["create", "＋", "Create ticket"], ["ai", "✦", "AI insights"]];
  $("navigation").innerHTML = items.map(([id, ic, label]) =>
    `<button class="nav-item ${S.view === id ? "active" : ""}" data-view="${id}"><span>${ic}</span>${label}</button>`
  ).join("");
}

function setView(view) {
  S.view = view;
  S.page = 1;
  navItems();
  const customer = role() === "Customer";
  const aiView = view === "ai";
  $("pageCrumb").textContent = aiView ? "AI insights" : view === "create" ? "New ticket" : customer ? "My tickets" : role() === "Agent" ? "My queue" : "All tickets";
  $("pageTitle").textContent = aiView ? "AI insights" : view === "create" ? "Submit a ticket" : customer ? "My tickets" : role() === "Agent" ? "Agent workspace" : "Support overview";
  $("pageDescription").textContent = aiView ? "Audit every AI operation: model, tokens, latency and failures." : view === "create" ? "Create a request and our team will follow up." : customer ? "Track the progress of your support requests." : role() === "Agent" ? "Review and resolve tickets assigned to you." : "Monitor requests and coordinate your support team.";
  $("sectionEyebrow").textContent = role().toUpperCase() + " WORKSPACE";
  $("ticketSection").classList.toggle("hidden", view === "create" || aiView);
  $("createSection").classList.toggle("hidden", view !== "create");
  $("aiSection").classList.toggle("hidden", !aiView);
  $("newTicketBtn").classList.toggle("hidden", view === "create" || aiView || role() === "Agent");
  $("stats").classList.toggle("hidden", view === "create" || customer || aiView);
  $("customerIdField").classList.toggle("hidden", !isStaff());
  $("listTitle").textContent = customer ? "Your requests" : role() === "Agent" ? "Assigned tickets" : "All support tickets";
  $("listSubtitle").textContent = customer ? "Your submitted support requests." : role() === "Agent" ? "Tickets assigned to your agent account." : "Review, assign, and manage customer requests.";
  if (view === "overview") loadTickets();
  if (aiView) loadAiRuns();
}

function renderUser() {
  const name = S.user.full_name || S.user.email || "User";
  $("userName").textContent = name;
  $("userRole").textContent = role();
  $("avatar").textContent = name[0].toUpperCase();
  navItems();
}

async function activateSession(token) {
  S.token = token;
  sessionStorage.setItem("novastore_token", token);
  S.user = await request("/auth/me");
  $("loginView").classList.add("hidden");
  $("appView").classList.remove("hidden");
  renderUser();
  setView("overview");
}
async function login(email, password) {
  const r = await fetch("/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password })
  });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw Error(d.detail || d.message || "Sign in failed.");
  await activateSession(d.access_token);
}

function query() {
  // Newest ticket first: the list is ordered by creation
  // time, not by ID, so freshly opened tickets land on top.
  const p = new URLSearchParams({ page: String(S.page), page_size: String(PAGE_SIZE), sort_by: "created_at", sort_order: "desc" });
  if ($("search").value.trim()) p.set("keyword", $("search").value.trim());
  if (S.bucket !== "all") p.set("bucket", S.bucket);
  if ($("priorityFilter").value) p.set("priority", $("priorityFilter").value);
  return p.toString();
}
async function loadTickets() {
  if (S.view !== "overview") return;
  clearNotice();
  $("ticketRows").innerHTML = '<tr><td colspan="6" class="empty">Loading requests...</td></tr>';
  try {
    const d = await request(`/tickets/?${query()}`);
    S.tickets = d.items || [];
    S.total = d.total || 0;
    S.page = d.page || 1;
    S.pages = Math.max(1, d.total_pages || 1);
    renderTabs(d.buckets);
    renderTickets();
  } catch (e) {
    $("ticketRows").innerHTML = `<tr><td colspan="6" class="empty">${esc(e.message)}</td></tr>`;
    notice(e.message);
  }
}
async function loadAiRuns() {
  $("aiRunRows").innerHTML = '<tr><td colspan="7" class="empty">Loading AI runs...</td></tr>';
  $("followUpRows").innerHTML = '<tr><td colspan="6" class="empty">Loading follow-ups...</td></tr>';
  $("aiStats").innerHTML = "";
  try {
    const [summary, runs, followUps] = await Promise.all([
      request("/ai/runs/summary"),
      request("/ai/runs?limit=50"),
      request("/ai/follow-ups").catch(() => ({ items: [], count: 0 }))
    ]);
    const cards = [
      ["Total AI runs", summary.total_runs, "✦", "All operations"],
      ["Errors", summary.total_errors, "⚠", "Failed model calls"],
      ["Tokens in", summary.total_input_tokens, "↓", "Prompt tokens"],
      ["Tokens out", summary.total_output_tokens, "↑", "Completion tokens"]
    ];
    $("aiStats").innerHTML = cards.map(([l, n, i, sub]) =>
      `<article class="stat"><div class="stat-top">${l}<span class="stat-icon">${i}</span></div><strong>${Number(n || 0).toLocaleString()}</strong><small>${sub}</small></article>`
    ).join("");
    const rows = (runs.items || []).map(r => `
      <tr>
        <td>${esc((r.created_at || "").replace("T", " "))}</td>
        <td>${esc(r.operation)}</td>
        <td>${r.ticket_id ? `#${r.ticket_id}` : "—"}</td>
        <td>${esc(r.model || "—")}</td>
        <td>${r.success ? '<span class="pill status-resolved">OK</span>' : `<span class="pill priority-urgent" title="${esc(r.error || "")}">ERROR</span>`}</td>
        <td>${r.input_tokens ?? "—"} / ${r.output_tokens ?? "—"}</td>
        <td>${r.latency_ms}ms${r.steps ? ` · ${r.steps} steps · ${r.tool_calls || 0} tools` : ""}</td>
      </tr>`).join("");
    $("aiRunRows").innerHTML = rows ||
      '<tr><td colspan="7" class="empty">No AI calls recorded yet.</td></tr>';

    renderFollowUps(followUps.items || []);
  } catch (e) {
    $("aiRunRows").innerHTML = `<tr><td colspan="7" class="empty">${esc(e.message)}</td></tr>`;
    $("followUpRows").innerHTML = `<tr><td colspan="6" class="empty">${esc(e.message)}</td></tr>`;
  }
}

// --------------------------------------------------
// FOLLOW-UP DRAFTS (watcher output)
// --------------------------------------------------

function fuStatePill(state) {
  if (state === "ready") return pill("Ready", "status");
  if (state === "pending") return pill("Pending", "status");
  return pill("Error", "status");
}

function renderFollowUps(items) {
  S.followUps = items;
  if (!items.length) {
    $("followUpRows").innerHTML =
      '<tr><td colspan="6" class="empty">No follow-up drafts yet — the watcher creates one for every open ticket without recent activity.</td></tr>';
    return;
  }
  $("followUpRows").innerHTML = items.map((f, i) => `
    <tr data-id="${Number(f.ticket_id)}">
      <td><span class="id">#${Number(f.ticket_id)}</span><div class="subject">${esc(f.subject)}</div></td>
      <td>${pill(f.priority, "priority")}</td>
      <td>${fuStatePill(f.state)}</td>
      <td><div class="fu-content">${esc((f.content || f.error || "—").replace(/\s+/g, " ").slice(0, 160))}</div></td>
      <td>${esc((f.created_at || "").replace("T", " "))}</td>
      <td>${f.state === "ready" ? `<button class="secondary fu-copy" data-i="${i}">Copy</button>` : ""}</td>
    </tr>`).join("");
}

$("followUpRows").onclick = async e => {
  const b = e.target.closest(".fu-copy");
  if (b) {
    e.stopPropagation();
    const content = (S.followUps || [])[Number(b.dataset.i)]?.content || "";
    try {
      await navigator.clipboard.writeText(content);
      b.textContent = "Copied ✓";
    } catch { b.textContent = "Select & copy"; }
    setTimeout(() => (b.textContent = "Copy"), 1500);
    return;
  }
  const tr = e.target.closest("[data-id]");
  if (tr) openTicket(tr.dataset.id);
};

// Tab counts come from the API — one query covers all
// four buckets with the same scope/search/priority
// filters as the list itself.
function renderTabs(buckets) {
  const b = buckets || {};
  const all = ["new", "working", "replied", "closed"]
    .reduce((sum, key) => sum + (Number(b[key]) || 0), 0);

  document.querySelectorAll("#ticketTabs .tab").forEach(tab => {
    const key = tab.dataset.bucket;
    tab.classList.toggle("active", key === S.bucket);
    tab.querySelector(".tab-count").textContent =
      key === "all" ? all : (Number(b[key]) || 0);
    // The "New" tab glows while unanswered tickets wait.
    tab.classList.toggle("tab-alert", key === "new" && Number(b.new) > 0);
  });
}

function renderTickets() {
  const c = { open: 0, progress: 0, resolved: 0, closed: 0 };
  S.tickets.forEach(t => {
    if (t.status === "Open") c.open++;
    if (t.status === "In Progress") c.progress++;
    if (t.status === "Resolved") c.resolved++;
    if (t.status === "Closed") c.closed++;
  });
  $("stats").innerHTML = [["Total tickets", S.total, "◫"], ["Open", c.open, "◷"], ["In progress", c.progress, "↗"], ["Resolved", c.resolved, "✓"]]
    .map(([l, n, i]) => `<article class="stat"><div class="stat-top">${l}<span class="stat-icon">${i}</span></div><strong>${n}</strong><small>${l === "Total tickets" ? "Across all matching requests" : "On this page"}</small></article>`).join("");
  $("pageInfo").textContent = `Page ${S.page} of ${S.pages} · ${S.total} tickets`;
  $("prev").disabled = S.page <= 1;
  $("next").disabled = S.page >= S.pages;
  if (!S.tickets.length) {
    $("ticketRows").innerHTML = '<tr><td colspan="6" class="empty">No requests found for these filters.</td></tr>';
    return;
  }
  $("ticketRows").innerHTML = S.tickets.map(t => `<tr data-id="${Number(t.ticket_id)}"><td><span class="id">#${Number(t.ticket_id)}</span>${t.created_at ? `<span class="minor"> · ${esc(String(t.created_at).slice(0, 16))}</span>` : ""}<div class="subject">${esc(t.subject)}${t.ai_suggestion?.state === "ready" ? '<span class="ai-flag" title="AI triage suggestion ready — open to review">✦</span>' : ""}${t.ai_reply?.state === "ready" ? '<span class="ai-flag ai-flag-reply" title="Suggested reply ready — open to review">✎</span>' : ""}</div></td><td>${esc(t.customer?.full_name || "—")}<div class="minor">${esc(t.customer?.email || "")}</div></td><td>${pill(t.priority, "priority")}</td><td>${pill(t.status, "status")}</td><td>${esc(t.assigned_agent?.full_name || "Unassigned")}</td><td>›</td></tr>`).join("");
}
function detail(label, value, full = false) { return `<div class="detail ${full ? "full" : ""}"><label>${esc(label)}</label><p>${esc(value || "—")}</p></div>`; }

function renderDetails(t) {
  let html = detail("Subject", t.subject) + detail("Customer", t.customer?.full_name) + detail("Email", t.customer?.email) + detail("Priority", t.priority) + detail("Status", t.status) + detail("Assigned agent", t.assigned_agent?.full_name || "Unassigned") + detail("Description", t.description, true);

  // The conversation after the original request: staff
  // answers in green, customer replies in blue. The
  // description above is always the first message.
  const msgs = t.messages || [];

  if (msgs.length) {
    html += '<div class="detail full thread-title"><label>Conversation</label></div>';
    html += msgs.map(m => {
      const staff = m.sender_role === "staff";
      const who = staff ? "Reply from our team" : (t.customer?.full_name || "Customer");
      const when = m.sent_at ? " · " + esc(String(m.sent_at).slice(0, 16).replace("T", " ")) : "";
      return `<div class="detail full sent-reply${staff ? "" : " msg-customer"}"><label>${esc(who)}${when}</label><p>${esc(m.content)}</p></div>`;
    }).join("");
  } else if (t.reply?.content) {
    // Older tickets may have a reply without thread rows.
    html += `<div class="detail full sent-reply"><label>Reply from our team${t.reply.sent_at ? " · " + esc(String(t.reply.sent_at).slice(0, 16).replace("T", " ")) : ""}</label><p>${esc(t.reply.content)}</p></div>`;
  }

  $("details").innerHTML = html;
}

async function openTicket(id) {
  try {
    const t = await request(`/tickets/${id}`);
    stopAiPoll();
    S.active = t;
    S.aiTriage = null;
    $("aiPanel").classList.add("hidden");
    $("aiPanel").innerHTML = "";
    $("replyPanel").classList.add("hidden");
    $("replyPanel").innerHTML = "";
    $("modalTitle").textContent = `Ticket #${t.ticket_id}`;
    renderDetails(t);
    renderActions(t);
    $("ticketModal").classList.remove("hidden");
    maybeShowAiSuggestion(t);
  } catch (e) { notice(e.message); }
}
function renderActions(t) {
  if (!isStaff()) { renderCustomerComposer(t); return; }
  if (t.status === "Closed") { $("actions").innerHTML = '<p class="muted">This ticket is closed and cannot be changed.</p>'; return; }
  const statuses = ["Open", "In Progress", "Resolved", "Closed"];
  const priorities = ["Low", "Medium", "High", "Urgent"];
  let html = `<label>Status<select id="actionStatus">${statuses.map(x => `<option ${x === t.status ? "selected" : ""}>${x}</option>`).join("")}</select></label><label>Priority<select id="actionPriority">${priorities.map(x => `<option ${x === t.priority ? "selected" : ""}>${x}</option>`).join("")}</select></label><button id="saveChanges" class="primary">Save changes</button>`;
  if (role() === "Admin") html += `<button id="assignAgent" class="secondary">Assign agent</button>`;
  html += `<button id="aiTriage" class="secondary">✨ AI triage</button><button id="aiDraft" class="secondary">✎ Draft reply</button>`;
  // Manual reply: works with or without the AI layer.
  html += `<button id="manualReply" class="secondary">✉ Reply to customer</button>`;
  html += '<p id="actionMessage" class="action-message"></p>';
  $("actions").innerHTML = html;
  $("saveChanges").onclick = saveChanges;
  if ($("assignAgent")) $("assignAgent").onclick = showAssign;
  $("aiTriage").onclick = runAiTriage;
  $("aiDraft").onclick = runAiDraftReply;
  $("manualReply").onclick = showManualReply;
}
// Customer side of the thread: answer the team inside the
// same ticket instead of opening a new one.
function renderCustomerComposer(t) {
  const open = t.status === "Open" || t.status === "In Progress";

  if (!open) {
    $("actions").innerHTML = '<p class="muted">This request has been resolved. Open a new ticket if you still need help.</p>';
    return;
  }

  $("actions").innerHTML = `
    <p class="muted full">Continue the conversation here — no new ticket needed.</p>
    <label class="full">Your reply<textarea id="customerReplyText" class="ai-reply composer" rows="3" placeholder="Add to this conversation..."></textarea></label>
    <button id="customerReplySend" class="primary">Send reply</button>
    <p id="customerReplyMessage" class="action-message"></p>`;
  $("customerReplySend").onclick = sendCustomerReply;
}

async function sendCustomerReply() {
  const t = S.active, b = $("customerReplySend"), m = $("customerReplyMessage");
  const text = $("customerReplyText").value.trim();

  if (!text) { m.textContent = "Write your reply before sending."; return; }

  b.disabled = true;
  m.textContent = "";
  m.className = "action-message";

  try {
    const d = await request(`/tickets/${t.ticket_id}/messages`, {
      method: "POST",
      body: JSON.stringify({ content: text })
    });

    // Re-render the thread and refresh the list: the
    // ticket moves back to the New tab until we answer.
    S.active = d.ticket;
    renderDetails(d.ticket);
    renderActions(d.ticket);
    await loadTickets();

    // renderActions rebuilt the message node, so look it
    // up again instead of writing to the detached one.
    const msg = $("customerReplyMessage");

    if (msg) {
      msg.textContent = "Reply sent — we'll get back to you here.";
      msg.className = "action-message ok";
    }
  } catch (e) {
    m.textContent = e.message || "Could not send your reply.";
    m.className = "action-message";
    b.disabled = false;
  }
}

async function saveChanges() {
  const t = S.active, b = $("saveChanges"), m = $("actionMessage");
  b.disabled = true;
  try {
    const st = $("actionStatus").value, pr = $("actionPriority").value;
    if (st !== t.status) await request(`/tickets/${t.ticket_id}/status`, { method: "PATCH", body: JSON.stringify({ status: st }) });
    if (pr !== t.priority) await request(`/tickets/${t.ticket_id}/priority`, { method: "PATCH", body: JSON.stringify({ priority: pr }) });
    $("ticketModal").classList.add("hidden");
    await loadTickets();
    notice("Ticket updated.", "success");
  } catch (e) { m.textContent = e.message; b.disabled = false; }
}
function showAssign() {
  $("actions").innerHTML = `<label>Agent ID<input id="agentId" type="number" min="1" placeholder="Existing agent ID" required></label><button id="confirmAssign" class="primary">Assign agent</button><p id="actionMessage" class="action-message"></p>`;
  $("confirmAssign").onclick = async () => {
    const agentId = Number($("agentId").value);
    if (!Number.isInteger(agentId) || agentId < 1) { $("actionMessage").textContent = "Enter a valid agent ID."; return; }
    try {
      await request(`/tickets/${S.active.ticket_id}/agent`, { method: "PUT", body: JSON.stringify({ agent_id: agentId }) });
      $("ticketModal").classList.add("hidden");
      await loadTickets();
      notice("Agent assigned.", "success");
    } catch (e) { $("actionMessage").textContent = e.message; }
  };
}

function aiPanelShow(html) {
  $("aiPanel").innerHTML = html;
  $("aiPanel").classList.remove("hidden");
}
function aiPanelError(title, message) {
  aiPanelShow(`<div class="ai-head"><span class="ai-badge">${title}</span></div><p class="ai-error">${esc(message)}</p><div class="ai-actions"><button id="aiClose" class="secondary">Close</button></div>`);
  $("aiClose").onclick = () => $("aiPanel").classList.add("hidden");
}

async function runAiTriage() {
  const t = S.active, b = $("aiTriage");
  b.disabled = true;
  stopAiPoll();
  aiPanelShow('<div class="ai-head"><span class="ai-badge">AI TRIAGE</span></div><p class="ai-loading">Analyzing this ticket with the model…</p>');
  try {
    const d = await request(`/tickets/${t.ticket_id}/ai/triage`, { method: "POST" });
    renderTriagePanel(d);
  } catch (e) {
    aiPanelError("AI TRIAGE", e.message);
  } finally {
    b.disabled = false;
  }
}

function renderTriagePanel(d) {
  S.aiTriage = d;
  const changed = (cur, sug) => cur !== sug ? ` <span class="minor">(now: ${esc(cur)})</span>` : "";
  const badge = d.auto ? "AI TRIAGE · AUTO" : "AI TRIAGE";
  const meta = `${esc(d.model)} · ${Math.round(d.confidence * 100)}% confidence${d.auto ? " · background run" : ""}`;
  aiPanelShow(`
    <div class="ai-head"><span class="ai-badge">${badge}</span><span class="ai-model">${meta}</span></div>
    <div class="ai-grid">
      <div class="ai-cell"><label>SUGGESTED PRIORITY</label><p>${pill(d.suggested_priority, "priority")}${changed(d.current_priority, d.suggested_priority)}</p></div>
      <div class="ai-cell"><label>SUGGESTED STATUS</label><p>${pill(d.suggested_status, "status")}${changed(d.current_status, d.suggested_status)}</p></div>
      <div class="ai-cell"><label>DEPARTMENT</label><p>${esc(d.department)}</p></div>
      <div class="ai-cell"><label>CURRENT PRIORITY</label><p>${pill(d.current_priority, "priority")}</p></div>
    </div>
    <p class="ai-reasoning">${esc(d.reasoning)}</p>
    <div class="ai-actions"><button id="aiApply" class="primary">Apply suggestions</button><button id="aiDismiss" class="secondary">Dismiss</button></div>
    <p id="aiMessage" class="action-message"></p>`);
  $("aiApply").onclick = applyAiTriage;
  $("aiDismiss").onclick = async () => {
    if (d.auto) await forgetAiSuggestion(d.ticket_id);
    $("aiPanel").classList.add("hidden");
  };
}

async function forgetAiSuggestion(ticketId) {
  if (!ticketId) return;
  try {
    await request(`/tickets/${ticketId}/ai/suggestion`, { method: "DELETE" });
    if (S.active && S.active.ticket_id === ticketId) S.active.ai_suggestion = null;
  } catch { /* the suggestion can be re-dismissed later */ }
}

// --------------------------------------------------
// BACKGROUND (AUTO) TRIAGE + REPLY DISPLAY
// --------------------------------------------------

function aiReplyPanelShow(html) {
  $("replyPanel").innerHTML = html;
  $("replyPanel").classList.remove("hidden");
}

function maybeShowAiSuggestion(t) {
  if (!isStaff()) return;

  const s = t.ai_suggestion;
  const r = t.ai_reply;

  if (s && s.state === "ready") showStoredTriage(t, s);
  else if (s && s.state === "pending")
    aiPanelShow('<div class="ai-head"><span class="ai-badge">AI TRIAGE · AUTO</span><span class="ai-model">background run</span></div><p class="ai-loading">✨ The AI is triaging this ticket in the background…</p>');
  else if (s && s.state === "error")
    aiPanelShow('<div class="ai-head"><span class="ai-badge">AI TRIAGE · AUTO</span><span class="ai-model">failed</span></div><p class="ai-error">The model could not triage this ticket (provider error). Nothing was changed — set priority and status yourself below.</p>');

  if (r && r.state === "ready") showStoredReply(t, r);
  else if (r && r.state === "pending")
    aiReplyPanelShow('<div class="ai-head"><span class="ai-badge">AI REPLY · AUTO</span><span class="ai-model">background run</span></div><p class="ai-loading">✎ Drafting a grounded first reply…</p>');
  else if (r && r.state === "error")
    aiReplyPanelShow('<div class="ai-head"><span class="ai-badge">AI REPLY · AUTO</span><span class="ai-model">failed</span></div><p class="ai-error">The model could not draft a reply (provider error). Write your own with «✉ Reply to customer» — the AI is optional.</p>');

  const waiting = [s, r].some(x => x && x.state === "pending");

  if (waiting) startAiPoll(t.ticket_id);
}

function showStoredTriage(t, s) {
  renderTriagePanel({
    ticket_id: t.ticket_id,
    suggested_priority: s.priority,
    suggested_status: s.status,
    department: s.department,
    reasoning: s.reasoning,
    confidence: s.confidence,
    model: s.model || "auto-triage",
    current_priority: t.priority,
    current_status: t.status,
    auto: true
  });
}

function showStoredReply(t, r) {
  const sources = (r.sources || [])
    .map(src => `<span class="ai-source">${esc(src)}</span>`)
    .join("");

  aiReplyPanelShow(`
    <div class="ai-head"><span class="ai-badge">AI REPLY · AUTO</span><span class="ai-model">${esc(r.model || "auto-reply")} · background run</span></div>
    <p class="ai-reply-label">SUGGESTED FIRST REPLY — EDIT BEFORE SENDING</p>
    <textarea id="aiReplyText" class="ai-reply" rows="7">${esc(r.content || "")}</textarea>
    ${sources ? `<div class="ai-sources">${sources}</div>` : ""}
    <p class="ai-reply-note">Nothing is sent automatically. Review, edit if needed, then send it yourself.</p>
    <div class="ai-actions"><button id="aiSendReply" class="primary">Send to customer</button><button id="aiDismissReply" class="secondary">Dismiss</button></div>
    <p id="replyMessage" class="action-message"></p>`);

  $("aiSendReply").onclick = sendAiReply;
  $("aiDismissReply").onclick = dismissAiReply;
}

async function sendAiReply() {
  await deliverReply({
    textId: "aiReplyText",
    btnId: "aiSendReply",
    msgId: "replyMessage",
    btnLabel: "Send to customer"
  });
}

// Manual reply: the operator writes the answer themselves.
// Same endpoint, no AI involved - available even when the
// model is down or the draft failed.
function showManualReply() {
  const existing = S.active?.reply?.content || "";

  aiReplyPanelShow(`
    <div class="ai-head"><span class="ai-badge">REPLY TO CUSTOMER</span><span class="ai-model">written by you</span></div>
    <p class="ai-reply-label">YOUR REPLY</p>
    <textarea id="manualReplyText" class="ai-reply" rows="7" placeholder="Write the answer for the customer...">${esc(existing)}</textarea>
    <p class="ai-reply-note">Sent to the customer only when you click Send.</p>
    <div class="ai-actions"><button id="manualSendReply" class="primary">Send to customer</button><button id="manualCancelReply" class="secondary">Cancel</button></div>
    <p id="replyMessage" class="action-message"></p>`);

  $("manualSendReply").onclick = () => deliverReply({
    textId: "manualReplyText",
    btnId: "manualSendReply",
    msgId: "replyMessage",
    btnLabel: "Send to customer"
  });

  $("manualCancelReply").onclick = () => {
    $("replyPanel").classList.add("hidden");
    $("replyPanel").innerHTML = "";
  };

  $("manualReplyText").focus();
}

async function deliverReply({ textId, btnId, msgId, btnLabel }) {
  const ticketId = S.active?.ticket_id;
  const content = $(textId)?.value.trim() || "";
  const b = $(btnId);
  const m = $(msgId);

  if (!content) {
    m.textContent = "Write the reply before sending.";
    m.className = "action-message";
    return;
  }

  b.disabled = true;
  b.textContent = "Sending…";

  try {
    const res = await request(`/tickets/${ticketId}/replies`, {
      method: "POST",
      body: JSON.stringify({ content })
    });

    S.active = res.ticket;
    stopAiPoll();

    // Close whichever panel the send came from.
    $("aiPanel").classList.add("hidden");
    $("replyPanel").classList.add("hidden");

    renderDetails(S.active);
    renderActions(S.active);
    loadTickets();

    $("replyPanel").classList.remove("hidden");
    $("replyPanel").innerHTML =
      '<div class="ai-head"><span class="ai-badge">REPLY SENT</span></div>' +
      '<p class="ai-reply-note">The customer can now see this reply on the ticket.</p>';
    notice("Reply sent to the customer.", "success");
  } catch (error) {
    b.disabled = false;
    b.textContent = btnLabel;
    m.textContent = error.message || "Could not send the reply.";
    m.className = "action-message";
  }
}

async function dismissAiReply() {
  const ticketId = S.active?.ticket_id;
  if (!ticketId) return;

  try {
    await request(`/tickets/${ticketId}/ai/reply`, { method: "DELETE" });
    if (S.active && S.active.ticket_id === ticketId) S.active.ai_reply = null;
  } catch { /* can be dismissed again later */ }

  $("replyPanel").classList.add("hidden");
}

function pollStillValid(ticketId) {
  return !$("ticketModal").classList.contains("hidden")
    && S.active
    && S.active.ticket_id === ticketId;
}

function stopAiPoll() {
  if (S.aiTimer) { clearTimeout(S.aiTimer); S.aiTimer = null; }
}

// One shared poll refreshes both background panels with a
// single request, bounded at 6 tries x 2 seconds.
function startAiPoll(ticketId) {
  stopAiPoll();
  let tries = 0;

  const step = async () => {
    tries++;
    if (!pollStillValid(ticketId)) { S.aiTimer = null; return; }

    let fresh;
    try {
      fresh = await request(`/tickets/${ticketId}`);
    } catch {
      if (tries < 6) S.aiTimer = setTimeout(step, 2000);
      return;
    }

    if (!pollStillValid(ticketId)) { S.aiTimer = null; return; }

    S.active = fresh;
    const s = fresh.ai_suggestion;
    const r = fresh.ai_reply;
    let stillWaiting = false;

    if (s && s.state === "ready") showStoredTriage(fresh, s);
    else if (s && s.state === "pending") stillWaiting = true;

    if (r && r.state === "ready") showStoredReply(fresh, r);
    else if (r && r.state === "pending") stillWaiting = true;

    // On error, show the explanation instead of hiding it -
    // the operator must know the AI is unavailable.
    if (s && s.state === "error") maybeShowAiSuggestion(fresh);
    if (r && r.state === "error") maybeShowAiSuggestion(fresh);

    if (stillWaiting && tries < 6) S.aiTimer = setTimeout(step, 2000);
    else S.aiTimer = null;
  };

  S.aiTimer = setTimeout(step, 2000);
}

async function applyAiTriage() {
  const d = S.aiTriage;
  if (!d) return;
  const b = $("aiApply");
  b.disabled = true;
  $("actionStatus").value = d.suggested_status;
  $("actionPriority").value = d.suggested_priority;
  await saveChanges();
  const applied = $("ticketModal").classList.contains("hidden");
  // The ticket changed (or already matched): drop the
  // stored suggestion so it never re-appears.
  if (d.auto && applied) await forgetAiSuggestion(d.ticket_id);
  if (!applied) b.disabled = false;
}

async function runAiDraftReply() {
  const t = S.active, b = $("aiDraft");
  b.disabled = true;
  stopAiPoll();
  aiPanelShow('<div class="ai-head"><span class="ai-badge">DRAFT REPLY</span></div><p class="ai-loading">Retrieving knowledge and drafting a reply…</p>');
  try {
    const d = await request(`/tickets/${t.ticket_id}/ai/draft-reply`, { method: "POST" });
    aiPanelShow(`
      <div class="ai-head"><span class="ai-badge">DRAFT REPLY</span><span class="ai-model">${esc(d.model)} · ${d.latency_ms}ms</span></div>
      <p class="ai-reply-label">DRAFT — EDIT BEFORE SENDING</p>
      <textarea id="aiDraftText" class="ai-reply" rows="7">${esc(d.reply)}</textarea>
      ${d.sources.length ? `<div class="ai-sources">${d.sources.map(s => `<span class="ai-source">${esc(s)}</span>`).join("")}</div>` : '<p class="ai-error">No knowledge base match — a human should write this reply.</p>'}
      <p class="ai-reply-note">Nothing is sent automatically. Review, edit if needed, then send it yourself.</p>
      <div class="ai-actions"><button id="aiDraftSend" class="primary">Send to customer</button><button id="aiDraftCopy" class="secondary">Copy</button><button id="aiDismiss" class="secondary">Dismiss</button></div>
      <p id="aiMessage" class="action-message"></p>`);
    // Same delivery path as every other reply: the draft
    // only reaches the customer when the operator clicks Send.
    $("aiDraftSend").onclick = () => deliverReply({
      textId: "aiDraftText",
      btnId: "aiDraftSend",
      msgId: "aiMessage",
      btnLabel: "Send to customer"
    });
    $("aiDraftCopy").onclick = async () => {
      try {
        await navigator.clipboard.writeText($("aiDraftText").value);
        $("aiMessage").textContent = "Copied to clipboard.";
        $("aiMessage").style.color = "#8fe3ff";
      } catch { $("aiMessage").textContent = "Select the text and copy manually."; }
    };
    $("aiDismiss").onclick = () => $("aiPanel").classList.add("hidden");
  } catch (e) {
    aiPanelError("DRAFT REPLY", e.message);
  } finally {
    b.disabled = false;
  }
}

$("showSignIn").onclick = () => setAuthMode("signin");
$("showSignUp").onclick = () => setAuthMode("signup");
$("loginForm").onsubmit = async e => {
  e.preventDefault();
  $("loginError").textContent = "";
  const b = e.submitter; b.disabled = true;
  try { await login($("loginEmail").value.trim(), $("loginPassword").value); }
  catch (err) { $("loginError").textContent = err.message; }
  finally { b.disabled = false; }
};
$("registerForm").onsubmit = async e => {
  e.preventDefault();
  $("registerError").textContent = "";
  const b = e.submitter; b.disabled = true;
  try {
    const data = await fetch("/auth/register", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ full_name: $("registerName").value.trim(), email: $("registerEmail").value.trim(), password: $("registerPassword").value })
    });
    const result = await data.json().catch(() => ({}));
    if (!data.ok) throw Error(result.detail || result.message || "Registration failed.");
    $("registerForm").reset();
    setAuthMode("signin");
    $("loginEmail").value = result.email || "";
    $("loginError").textContent = "Account created. Sign in with your new credentials.";
    $("loginError").classList.add("success-text");
  } catch (err) { $("registerError").textContent = err.message; }
  finally { b.disabled = false; }
};

$("navigation").onclick = e => { const b = e.target.closest("[data-view]"); if (b) setView(b.dataset.view); };
$("logoutBtn").onclick = logout;
$("refreshBtn").onclick = () => S.view === "ai" ? loadAiRuns() : loadTickets();
$("newTicketBtn").onclick = () => setView("create");
$("prev").onclick = () => { if (S.page > 1) { S.page--; loadTickets(); } };
$("next").onclick = () => { if (S.page < S.pages) { S.page++; loadTickets(); } };
$("ticketRows").onclick = e => { const tr = e.target.closest("[data-id]"); if (tr) openTicket(tr.dataset.id); };
$("ticketTabs").onclick = e => {
  const tab = e.target.closest("[data-bucket]");
  if (!tab || tab.dataset.bucket === S.bucket) return;
  S.bucket = tab.dataset.bucket;
  S.page = 1;
  loadTickets();
};
$("priorityFilter").onchange = () => { S.page = 1; loadTickets(); };
$("search").oninput = () => { clearTimeout(S.timer); S.timer = setTimeout(() => { S.page = 1; loadTickets(); }, 350); };
$("ticketModal").onclick = e => { if (e.target.hasAttribute("data-close")) $("ticketModal").classList.add("hidden"); };
document.onkeydown = e => { if (e.key === "Escape") $("ticketModal").classList.add("hidden"); };

$("createForm").onsubmit = async e => {
  e.preventDefault();
  $("createError").textContent = "";
  const body = {
    ticket_id: Number($("createId").value),
    subject: $("createSubject").value.trim(),
    description: $("createDescription").value.trim(),
    priority: $("createPriority").value
  };
  if (isStaff()) {
    const customerId = Number($("createCustomerId").value);
    if (!Number.isInteger(customerId) || customerId < 1) { $("createError").textContent = "Enter a valid existing Customer ID."; return; }
    body.customer_id = customerId;
  }
  const b = e.submitter; b.disabled = true;
  try {
    await request("/tickets/", { method: "POST", body: JSON.stringify(body) });
    $("createForm").reset();
    notice("Ticket submitted successfully.", "success");
    setView("overview");
    // Open the new ticket so the background AI triage can
    // be watched live (hint → suggestion → Apply).
    openTicket(body.ticket_id);
  } catch (err) { $("createError").textContent = err.message; }
  finally { b.disabled = false; }
};

async function init() {
  if (!S.token) return showLogin();
  try {
    S.user = await request("/auth/me");
    $("loginView").classList.add("hidden");
    $("appView").classList.remove("hidden");
    renderUser();
    setView("overview");
  } catch { logout(); }
}
init();
