const $ = (id) => document.getElementById(id);
const sampleCode = `def calculate_total(prices, discount):
    total = 0
    for price in prices:
        total += round(price * (1 - discount), 2)
    return total`;
let lastReport = null;
let toastTimer = null;
let currentRepoId = null;
let currentRepo = null;
let currentFindingKey = null;
let currentPatchId = null;
let authUser = null;
// Authentication now travels in an httpOnly session cookie. A legacy bearer
// token from localStorage is deliberately no longer read (migration: sign in
// again; old tokens expire or can be revoked with logout-all).
try { localStorage.removeItem("patchpilot_token"); } catch {}

function readCookie(name) {
  const prefix = name + "=";
  const parts = String(document.cookie || "").split(";");
  for (const part of parts) {
    const trimmed = part.trim();
    if (trimmed.startsWith(prefix)) return decodeURIComponent(trimmed.slice(prefix.length));
  }
  return "";
}

function toast(message, isError = false) {
  const node = $("toast");
  node.textContent = message;
  node.classList.remove("hidden", "error");
  if (isError) node.classList.add("error");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => node.classList.add("hidden"), 3200);
}
function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (ch) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[ch]));
}
function fmtDate(value) {
  if (!value) return "—";
  try { return new Date(value).toLocaleString(); } catch { return String(value); }
}
async function api(path, options = {}) {
  const method = (options.method || "GET").toUpperCase();
  const headers = {"Content-Type": "application/json", ...(options.headers || {})};
  if (method !== "GET" && method !== "HEAD") {
    const csrf = readCookie("patchpilot_csrf");
    if (csrf) headers["X-CSRF-Token"] = csrf;
  }
  const res = await fetch(path, {credentials: "same-origin", headers, ...options});
  const text = await res.text();
  let data = null;
  try { data = text ? JSON.parse(text) : null; } catch { data = {raw: text}; }
  if (res.status === 401 && !path.startsWith("/api/auth/")) {
    authUser = null;
    showAuthGate();
  }
  if (!res.ok) throw new Error((data && (data.detail || data.message)) || `Request failed (${res.status})`);
  return data;
}

function showAuthGate() {
  const gate = $("auth-gate");
  if (gate) gate.classList.remove("hidden");
}
function hideAuthGate() {
  const gate = $("auth-gate");
  if (gate) gate.classList.add("hidden");
}
async function refreshAuth() {
  try {
    const data = await api("/api/auth/me");
    authUser = data.user;
    hideAuthGate();
    const el = $("auth-user-label");
    if (el) el.textContent = authUser.email;
    return true;
  } catch {
    authUser = null;
    showAuthGate();
    return false;
  }
}
async function handleAuthSubmit(event) {
  event.preventDefault();
  const mode = $("auth-mode").value;
  const email = $("auth-email").value.trim();
  const password = $("auth-password").value;
  const msg = $("auth-message");
  msg.textContent = ""; msg.classList.remove("error");
  try {
    const data = await api(`/api/auth/${mode}`, {method:"POST", body: JSON.stringify({email, password})});
    authUser = data.user;
    hideAuthGate();
    const el = $("auth-user-label"); if (el) el.textContent = authUser.email;
    toast(mode === "register" ? "Account created." : "Signed in.");
    loadDashboard();
  } catch (e) { msg.textContent = e.message; msg.classList.add("error"); }
}
async function logout() {
  try { await api("/api/auth/logout", {method:"POST"}); } catch {}
  authUser = null;
  showAuthGate();
}

/* Navigation */
function showView(viewId) {
  document.querySelectorAll(".view").forEach(v => v.classList.add("hidden"));
  document.querySelectorAll(".view").forEach(v => v.classList.remove("active-view"));
  const view = $(viewId);
  if (view) { view.classList.remove("hidden"); view.classList.add("active-view"); }
  document.querySelectorAll(".nav-item[data-view]").forEach(btn => btn.classList.toggle("active", btn.dataset.view === viewId));
  const labels = {"dashboard-view":"Dashboard","repositories-view":"Repositories","workspace-view":"Debug workspace"};
  $("crumb-current").textContent = labels[viewId] || "PatchPilot";
  if (viewId === "dashboard-view") loadDashboard();
  if (viewId === "repositories-view") { loadRepositories(); loadGithubStatus(); }
}

/* Dashboard */
async function loadDashboard() {
  $("dashboard-loading").classList.remove("hidden");
  $("dashboard-error").classList.add("hidden");
  $("dashboard-empty").classList.add("hidden");
  $("recent-scans-body").innerHTML = "";
  try {
    const data = await api("/api/dashboard");
    $("stat-repos").textContent = data.repositories ?? 0;
    $("stat-open").textContent = data.open_findings ?? 0;
    $("stat-critical").textContent = (data.open_by_severity?.CRITICAL || 0) + (data.open_by_severity?.HIGH || 0);
    $("stat-resolved").textContent = data.resolved_findings ?? 0;
    const scans = data.recent_scans || [];
    if (!scans.length) $("dashboard-empty").classList.remove("hidden");
    $("recent-scans-body").innerHTML = scans.map(s => `<tr>
      <td>${escapeHtml(s.repository_name)}</td>
      <td><span class="badge status-${escapeHtml((s.status||'').toLowerCase())}">${escapeHtml(s.status)}</span></td>
      <td>${escapeHtml(fmtDate(s.started_at))}</td>
      <td>${escapeHtml(fmtDate(s.completed_at))}</td>
      <td>${escapeHtml(String((s.findings_summary?.by_status?.OPEN ?? (s.findings_summary?.total ?? "—"))))}</td>
    </tr>`).join("");
  } catch (e) {
    $("dashboard-error").textContent = e.message;
    $("dashboard-error").classList.remove("hidden");
  } finally {
    $("dashboard-loading").classList.add("hidden");
  }
}

/* Repositories */
async function loadRepositories() {
  $("repos-loading").classList.remove("hidden");
  $("repos-error").classList.add("hidden");
  $("repos-empty").classList.add("hidden");
  $("repos-body").innerHTML = "";
  try {
    const data = await api("/api/repositories");
    const items = data.items || [];
    if (!items.length) $("repos-empty").classList.remove("hidden");
    $("repos-body").innerHTML = items.map(r => `<tr>
      <td><button class="link-btn" data-repo-id="${escapeHtml(r.id)}">${escapeHtml(r.name)}</button></td>
      <td class="mono-cell" title="${escapeHtml(r.path)}">${escapeHtml(r.path)}</td>
      <td>${escapeHtml(fmtDate(r.last_scanned_at))}</td>
      <td><button class="text-button danger-text" data-delete-repo="${escapeHtml(r.id)}">Remove</button></td>
    </tr>`).join("");
    $("repos-body").querySelectorAll("[data-repo-id]").forEach(btn => btn.addEventListener("click", () => openRepository(btn.dataset.repoId)));
    $("repos-body").querySelectorAll("[data-delete-repo]").forEach(btn => btn.addEventListener("click", () => removeRepository(btn.dataset.deleteRepo)));
  } catch (e) {
    $("repos-error").textContent = e.message;
    $("repos-error").classList.remove("hidden");
  } finally {
    $("repos-loading").classList.add("hidden");
  }
}

async function addRepository(event) {
  event.preventDefault();
  const msg = $("repo-form-message");
  msg.textContent = ""; msg.classList.remove("error");
  const name = $("repo-name").value.trim() || $("repo-path").value.trim().split(/[\\/]/).pop();
  const path = $("repo-path").value.trim();
  $("add-repo-btn").disabled = true;
  try {
    await api("/api/repositories", {method:"POST", body: JSON.stringify({name, path})});
    $("repo-name").value = ""; $("repo-path").value = "";
    toast("Repository added.");
    await loadRepositories();
  } catch (e) {
    msg.textContent = e.message; msg.classList.add("error");
  } finally { $("add-repo-btn").disabled = false; }
}

async function removeRepository(repoId) {
  if (!confirm("Remove this repository from PatchPilot? Scan history and findings in the local DB will be deleted.")) return;
  try {
    await api(`/api/repositories/${encodeURIComponent(repoId)}`, {method:"DELETE"});
    if (currentRepoId === repoId) { currentRepoId = null; $("repo-detail-panel").classList.add("hidden"); $("finding-detail-panel").classList.add("hidden"); }
    toast("Repository removed.");
    await loadRepositories();
    await loadDashboard();
  } catch (e) { toast(e.message, true); }
}

async function openRepository(repoId) {
  currentRepoId = repoId;
  $("finding-detail-panel").classList.add("hidden");
  try {
    currentRepo = await api(`/api/repositories/${encodeURIComponent(repoId)}`);
    $("repo-detail-panel").classList.remove("hidden");
    $("repo-detail-title").textContent = currentRepo.name;
    $("repo-detail-path").textContent = currentRepo.path;
    $("repo-last-scan").textContent = fmtDate(currentRepo.last_scanned_at);
    await Promise.all([loadRepoSummary(repoId), loadFindings(), loadHistory(repoId), loadInvestigations(repoId)]);
    await loadInventory(repoId);
    await loadScanSchedule(repoId);
    await loadHealthTrends(repoId);
    await loadPolicy(repoId);
    await loadNotifications(repoId);
  } catch (e) { toast(e.message, true); }
}

async function loadRepoSummary(repoId) {
  try {
    const data = await api(`/api/repositories/${encodeURIComponent(repoId)}/findings?status=OPEN&limit=1`);
    // Get severity counts by fetching open findings summary via dedicated calls is expensive; use dashboard or compute from findings list.
    const open = await api(`/api/repositories/${encodeURIComponent(repoId)}/findings?status=OPEN&limit=200`);
    const items = open.items || [];
    $("repo-open-count").textContent = open.total ?? items.length;
    $("repo-critical-count").textContent = items.filter(f => f.severity === "CRITICAL").length + (open.total > items.length ? "+" : "");
    $("repo-high-count").textContent = items.filter(f => f.severity === "HIGH").length + (open.total > items.length ? "+" : "");
  } catch (_) {}
}

async function runScan() {
  if (!currentRepoId) return;
  $("run-scan-btn").disabled = true;
  $("repo-detail-message").textContent = "Scan queued…";
  $("repo-detail-message").classList.remove("error");
  try {
    const body = {check_updates: $("scan-check-updates").checked, max_update_checks: 100};
    const data = await api(`/api/repositories/${encodeURIComponent(currentRepoId)}/scans`, {method:"POST", body: JSON.stringify(body)});
    const scanId = data.scan?.id;
    $("repo-detail-message").textContent = "Scan running…";
    await pollScan(scanId);
  } catch (e) {
    $("repo-detail-message").textContent = e.message;
    $("repo-detail-message").classList.add("error");
  } finally { $("run-scan-btn").disabled = false; }
}

async function pollScan(scanId) {
  for (let i=0; i<60; i++) {
    await new Promise(r => setTimeout(r, 1500));
    try {
      const scan = await api(`/api/scans/${encodeURIComponent(scanId)}`);
      if (scan.status === "COMPLETED") {
        $("repo-detail-message").textContent = `Scan completed at ${fmtDate(scan.completed_at)}.`;
        await openRepository(currentRepoId);
        await loadDashboard();
        return;
      }
      if (scan.status === "FAILED") {
        $("repo-detail-message").textContent = `Scan failed: ${scan.error || "unknown error"}`;
        $("repo-detail-message").classList.add("error");
        return;
      }
    } catch (e) { $("repo-detail-message").textContent = e.message; $("repo-detail-message").classList.add("error"); return; }
  }
  $("repo-detail-message").textContent = "Scan is still running; refresh later.";
}

async function loadFindings() {
  if (!currentRepoId) return;
  $("findings-loading").classList.remove("hidden");
  $("findings-error").classList.add("hidden");
  $("findings-empty").classList.add("hidden");
  $("findings-body").innerHTML = "";
  try {
    const params = new URLSearchParams();
    const status = $("finding-status-filter").value;
    const severity = $("finding-severity-filter").value;
    const q = $("finding-search").value.trim();
    if (status) params.set("status", status);
    if (severity) params.set("severity", severity);
    if (q) params.set("q", q);
    params.set("limit", "100");
    const data = await api(`/api/repositories/${encodeURIComponent(currentRepoId)}/findings?${params}`);
    const items = data.items || [];
    if (!items.length) $("findings-empty").classList.remove("hidden");
    $("findings-body").innerHTML = items.map(f => `<tr class="clickable-row" data-finding-key="${escapeHtml(f.finding_key)}">
      <td><span class="badge sev-${escapeHtml((f.severity||'').toLowerCase())}">${escapeHtml(f.severity)}</span></td>
      <td>${escapeHtml(f.category)}</td>
      <td class="mono-cell">${escapeHtml(f.affected_component)}</td>
      <td>${escapeHtml(f.title)}</td>
      <td><span class="badge status-${escapeHtml((f.status||'').toLowerCase())}">${escapeHtml(f.status)}</span></td>
    </tr>`).join("");
    $("findings-body").querySelectorAll("[data-finding-key]").forEach(row => row.addEventListener("click", () => openFinding(row.dataset.findingKey)));
  } catch (e) {
    $("findings-error").textContent = e.message; $("findings-error").classList.remove("hidden");
  } finally { $("findings-loading").classList.add("hidden"); }
}

async function openFinding(findingKey) {
  if (!currentRepoId) return;
  currentFindingKey = findingKey;
  try {
    const f = await api(`/api/repositories/${encodeURIComponent(currentRepoId)}/findings/${encodeURIComponent(findingKey)}`);
    $("finding-detail-panel").classList.remove("hidden");
    $("finding-detail-title").textContent = f.title;
    $("finding-detail-meta").textContent = `${f.category} · ${f.affected_component} · ${f.finding_key}`;
    $("finding-detail-description").textContent = f.description || "";
    $("fd-severity").textContent = f.severity || "-";
    $("fd-confidence").textContent = f.confidence || "-";
    $("fd-status").textContent = f.status || "-";
    $("fd-verification").textContent = f.verification_status || "-";
    $("finding-detail-evidence").textContent = JSON.stringify(f.evidence || [], null, 2);
    $("finding-detail-action").textContent = f.recommended_action || "No recommended action recorded.";
    await loadFindingInvestigations(findingKey);
    await loadFindingRepairPlans(findingKey);
    await loadPipeline(findingKey);
    $("investigate-btn").disabled = false;
    $("repair-plan-btn").disabled = false;
    currentPatchId = null;
    $("verify-patched-btn").disabled = true;
    $("verify-baseline-btn").disabled = true;
    $("approve-patch-btn").disabled = true;
    $("pr-dry-btn").disabled = true;
    $("pr-live-btn").disabled = true;
    $("pull-request-message").textContent = "Approval and PR actions unlock after a candidate patch is generated.";
    $("verification-message").textContent = "Generate a candidate patch first, then run verification.";
    $("verification-detail").textContent = "";
    $("repair-plan-message").textContent = "A deterministic plan derived from recorded evidence. Planning applies no changes and runs no verification.";
    $("investigation-compare-btn").disabled = true;
    $("investigation-message").textContent = "Run a deterministic investigation for this finding. AI explanations are grounded in the collected evidence and never claim verification.";
    $("investigation-explanation").textContent = "";
    $("investigation-compare-result").textContent = "";
    $("finding-detail-panel").scrollIntoView({behavior:"smooth", block:"start"});
  } catch (e) { toast(e.message, true); }
}

async function loadInventory(repoId) {
  try {
    const scans = await api(`/api/repositories/${encodeURIComponent(repoId)}/scans?limit=1`);
    const latest = (scans.items || [])[0];
    const body = $("inventory-body");
    body.innerHTML = "";
    if (!latest || !latest.inventory || !(latest.inventory.resolved_dependencies || []).length) {
      $("inventory-empty").classList.remove("hidden"); return;
    }
    $("inventory-empty").classList.add("hidden");
    const deps = latest.inventory.resolved_dependencies || [];
    body.innerHTML = deps.slice(0, 500).map(d => `<tr>
      <td>${escapeHtml(d.ecosystem || "")}</td>
      <td class="mono-cell">${escapeHtml(d.name || "")}</td>
      <td>${escapeHtml(d.resolved_version || "")}</td>
      <td><span class="badge scope-${escapeHtml((d.scope||'').toLowerCase())}">${escapeHtml(d.scope || "UNKNOWN")}</span></td>
      <td>${escapeHtml(d.constraint_assessment || "")}</td>
      <td class="mono-cell">${escapeHtml(d.lockfile || "")}</td>
    </tr>`).join("");
  } catch (_) {}
}

async function loadScanSchedule(repoId) {
  try {
    const schedule = await api(`/api/repositories/${encodeURIComponent(repoId)}/scan-schedule`);
    $("scan-schedule-enabled").checked = Boolean(schedule.enabled);
    $("scan-interval-hours").value = schedule.interval_hours || 24;
    $("scan-schedule-next").textContent = schedule.enabled ? `Next due: ${fmtDate(schedule.next_due_at)}` : "Scheduling off";
  } catch (_) {}
}

async function saveScanSchedule() {
  if (!currentRepoId) return;
  const msg = $("scan-schedule-message");
  msg.textContent = "Saving schedule…"; msg.classList.remove("error");
  try {
    const body = {enabled: $("scan-schedule-enabled").checked, interval_hours: Number($("scan-interval-hours").value || 24)};
    const schedule = await api(`/api/repositories/${encodeURIComponent(currentRepoId)}/scan-schedule`, {method:"PUT", body: JSON.stringify(body)});
    msg.textContent = schedule.enabled ? `Scheduled scans enabled every ${schedule.interval_hours}h. Next due: ${fmtDate(schedule.next_due_at)}.` : "Scheduled scans disabled.";
  } catch (e) { msg.textContent = e.message; msg.classList.add("error"); }
}

async function loadHealthTrends(repoId) {
  try {
    const trends = await api(`/api/repositories/${encodeURIComponent(repoId)}/health-trends?limit=10`);
    const lines = (trends.points || []).map(pt => `${fmtDate(pt.completed_at)} open=${pt.open} total=${pt.total}`);
    $("health-trends-detail").textContent = lines.length ? lines.join("\n") + `\nCurrent open: ${trends.current_open_total}` : "No completed scans yet.";
  } catch (_) {}
}

async function loadPolicy(repoId) {
  try {
    const policy = await api(`/api/repositories/${encodeURIComponent(repoId)}/maintenance-policy`);
    $("policy-min-severity").value = policy.notify_min_severity || "";
    $("policy-webhook-enabled").checked = Boolean(policy.webhook_enabled);
    $("policy-webhook-url").placeholder = policy.has_webhook_url ? `Saved (${policy.webhook_host || "configured"}); blank keeps it` : "Webhook URL (blank keeps saved)";
  } catch (_) {}
}

async function savePolicy() {
  if (!currentRepoId) return;
  const msg = $("policy-message");
  msg.textContent = "Saving policy…"; msg.classList.remove("error");
  try {
    const url = $("policy-webhook-url").value.trim();
    const body = {notify_min_severity: $("policy-min-severity").value || null, webhook_enabled: $("policy-webhook-enabled").checked};
    if (url) body.webhook_url = url;
    const policy = await api(`/api/repositories/${encodeURIComponent(currentRepoId)}/maintenance-policy`, {method:"PUT", body: JSON.stringify(body)});
    $("policy-webhook-url").value = "";
    msg.textContent = `Policy saved (notify at ${policy.notify_min_severity || "any severity"}; webhook ${policy.has_webhook_url ? policy.webhook_host : "not configured"}).`;
    await loadPolicy(currentRepoId);
  } catch (e) { msg.textContent = e.message; msg.classList.add("error"); }
}

async function loadNotifications(repoId) {
  try {
    const data = await api(`/api/repositories/${encodeURIComponent(repoId)}/notifications?limit=20`);
    const items = data.items || [];
    $("notifications-detail").textContent = items.length ? items.map(n => `${fmtDate(n.created_at)} [${n.event_type}/${n.severity || "-"}] ${n.title} (${n.status})`).join("\n") : "No notifications yet. Configure a policy and run a scan.";
  } catch (_) {}
}

async function loadHistory(repoId) {
  try {
    const data = await api(`/api/repositories/${encodeURIComponent(repoId)}/scans?limit=20`);
    const items = data.items || [];
    $("history-body").innerHTML = "";
    if (!items.length) { $("history-empty").classList.remove("hidden"); return; }
    $("history-empty").classList.add("hidden");
    $("history-body").innerHTML = items.map(s => `<tr>
      <td class="mono-cell">${escapeHtml(s.id)}</td>
      <td><span class="badge status-${escapeHtml((s.status||'').toLowerCase())}">${escapeHtml(s.status)}</span></td>
      <td>${escapeHtml(fmtDate(s.started_at))}</td>
      <td>${escapeHtml(fmtDate(s.completed_at))}</td>
      <td>${escapeHtml(String(s.files_inspected ?? ""))}</td>
      <td>${escapeHtml(String(s.findings_summary?.by_status?.OPEN ?? "—"))}</td>
    </tr>`).join("");
  } catch (_) {}
}

async function loadInvestigations(repoId) {
  const listBody = $("investigations-body");
  const loading = $("investigations-loading");
  const error = $("investigations-error");
  const empty = $("investigations-empty");
  if (!listBody) return;
  listBody.innerHTML = "";
  if (loading) loading.classList.remove("hidden");
  if (error) error.classList.add("hidden");
  if (empty) empty.classList.add("hidden");
  try {
    const data = await api(`/api/repositories/${encodeURIComponent(repoId)}/investigations?limit=200`);
    const items = data.items || [];
    if (!items.length) { if (loading) loading.classList.add("hidden"); if (empty) empty.classList.remove("hidden"); return; }
    if (empty) empty.classList.add("hidden");
    if (loading) loading.classList.add("hidden");
    listBody.innerHTML = items.map(inv => `<tr class="clickable-row" data-finding-key="${escapeHtml(inv.finding_key || "")}">
      <td class="mono-cell">${escapeHtml(inv.finding_key || "—")}</td>
      <td>${escapeHtml(inv.summary || "")}</td>
      <td><span class="badge">${escapeHtml(inv.confidence || "—")}</span></td>
      <td>${escapeHtml(fmtDate(inv.created_at))}</td>
    </tr>`).join("");
    listBody.querySelectorAll("[data-finding-key]").forEach(row => row.addEventListener("click", () => openFinding(row.dataset.findingKey)));
  } catch (e) {
    if (loading) loading.classList.add("hidden");
    if (error) { error.textContent = e.message; error.classList.remove("hidden"); }
  }
}

async function loadFindingInvestigations(findingKey) {
  const body = $("finding-investigations-body");
  const loading = $("finding-investigations-loading");
  const error = $("finding-investigations-error");
  const empty = $("finding-investigations-empty");
  if (!body) return;
  body.innerHTML = "";
  if (loading) loading.classList.remove("hidden");
  if (error) error.classList.add("hidden");
  if (empty) empty.classList.add("hidden");
  try {
    const data = await api(`/api/repositories/${encodeURIComponent(currentRepoId)}/investigations?finding_key=${encodeURIComponent(findingKey)}&limit=50`);
    const items = data.items || [];
    if (!items.length) { if (loading) loading.classList.add("hidden"); if (empty) empty.classList.remove("hidden"); return; }
    if (empty) empty.classList.add("hidden");
    if (loading) loading.classList.add("hidden");
    body.innerHTML = items.map(inv => `<tr>
      <td>${escapeHtml(fmtDate(inv.created_at))}</td>
      <td class="mono-cell">${escapeHtml(inv.finding_key || "")}</td>
      <td><span class="badge">${escapeHtml(inv.confidence || "—")}</span></td>
      <td>${escapeHtml(inv.summary || "")}</td>
      <td><button class="text-button" data-investigation-explain="${escapeHtml(inv.id)}">Explain</button></td>
    </tr>`).join("");
    body.querySelectorAll("[data-investigation-explain]").forEach(btn => btn.addEventListener("click", () => explainInvestigation(btn.dataset.investigationExplain)));
    $("investigation-compare-btn").disabled = items.length < 2;
  } catch (e) {
    if (loading) loading.classList.add("hidden");
    if (error) { error.textContent = e.message; error.classList.remove("hidden"); }
  }
}

async function runInvestigation(findingKey) {
  if (!currentRepoId) return;
  const msg = $("investigation-message");
  msg.textContent = "Running investigation…"; msg.classList.remove("error");
  try {
    const inv = await api(`/api/repositories/${encodeURIComponent(currentRepoId)}/findings/${encodeURIComponent(findingKey)}/investigations`, {method:"POST"});
    msg.textContent = `Investigation ${inv.id} recorded. Review the evidence below.`;
    await loadFindingInvestigations(findingKey);
  } catch (e) { msg.textContent = e.message; msg.classList.add("error"); }
}

async function explainInvestigation(investigationId) {
  const box = $("investigation-explanation");
  box.textContent = "Requesting AI explanation grounded in collected evidence…";
  try {
    const data = await api(`/api/repositories/${encodeURIComponent(currentRepoId)}/investigations/${encodeURIComponent(investigationId)}/explanation`, {method:"POST"});
    const grounding = data.grounding || {};
    box.innerHTML = `<p>${escapeHtml(data.explanation)}</p><p class="muted-text">Grounded in: ${escapeHtml((grounding.sources || []).join(", "))} · Model: ${escapeHtml(String(data.model || ""))} · Verification: ${escapeHtml(String((data.verification || {}).label || "NOT RUN"))}</p>`;
  } catch (e) { box.textContent = "AI explanation unavailable: " + e.message; }
}

async function compareInvestigation(findingKey) {
  const resultBox = $("investigation-compare-result");
  resultBox.textContent = "Comparing investigations…";
  try {
    const data = await api(`/api/repositories/${encodeURIComponent(currentRepoId)}/investigations/compare?finding_key=${encodeURIComponent(findingKey)}`);
    if (!data.has_comparison) { resultBox.textContent = data.summary || "No comparison available yet."; return; }
    const diff = data.diff || {};
    resultBox.innerHTML = `<p>${escapeHtml(data.summary)}</p><p>Changed: ${data.changed ? "yes" : "no"} · Facts ${diff.facts_before ?? 0} → ${diff.facts_after ?? 0} · Evidence ${diff.evidence_before ?? 0} → ${diff.evidence_after ?? 0} · Hypotheses ${diff.hypotheses_before ?? 0} → ${diff.hypotheses_after ?? 0}</p>`;
  } catch (e) { resultBox.textContent = e.message; }
}

async function loadFindingRepairPlans(findingKey) {
  const body = $("repair-plans-body");
  const loading = $("repair-plans-loading");
  const error = $("repair-plans-error");
  const empty = $("repair-plans-empty");
  if (!body) return;
  body.innerHTML = "";
  $("repair-plan-detail").textContent = "";
  if (loading) loading.classList.remove("hidden");
  if (error) error.classList.add("hidden");
  if (empty) empty.classList.add("hidden");
  try {
    const data = await api(`/api/repositories/${encodeURIComponent(currentRepoId)}/repair-plans?finding_key=${encodeURIComponent(findingKey)}&limit=50`);
    const items = data.items || [];
    if (!items.length) { if (loading) loading.classList.add("hidden"); if (empty) empty.classList.remove("hidden"); return; }
    if (empty) empty.classList.add("hidden");
    if (loading) loading.classList.add("hidden");
    body.innerHTML = items.map(plan => `<tr>
      <td>${escapeHtml(fmtDate(plan.created_at))}</td>
      <td><span class="badge">${escapeHtml(plan.strategy || "—")}</span></td>
      <td>${escapeHtml(plan.status || "—")}</td>
      <td>${plan.actionable ? "yes" : "no"}</td>
      <td><button class="text-button" data-repair-plan-view="${escapeHtml(plan.id)}">View</button> <button class="text-button" data-repair-plan-patch="${escapeHtml(plan.id)}">Generate patch</button></td>
    </tr>`).join("");
    body.querySelectorAll("[data-repair-plan-view]").forEach(btn => btn.addEventListener("click", () => showRepairPlan(btn.dataset.repairPlanView)));
    body.querySelectorAll("[data-repair-plan-patch]").forEach(btn => btn.addEventListener("click", () => generateCandidatePatch(btn.dataset.repairPlanPatch)));
  } catch (e) {
    if (loading) loading.classList.add("hidden");
    if (error) { error.textContent = e.message; error.classList.remove("hidden"); }
  }
}

async function showRepairPlan(planId) {
  try {
    const plan = await api(`/api/repositories/${encodeURIComponent(currentRepoId)}/repair-plans/${encodeURIComponent(planId)}`);
    $("repair-plan-detail").textContent = JSON.stringify(plan, null, 2);
  } catch (e) { toast(e.message, true); }
}

async function generateCandidatePatch(planId) {
  const msg = $("repair-plan-message");
  msg.textContent = "Generating candidate patch (read-only; source tree is not modified)…"; msg.classList.remove("error");
  try {
    const patch = await api(`/api/repositories/${encodeURIComponent(currentRepoId)}/repair-plans/${encodeURIComponent(planId)}/candidate-patches`, {method:"POST"});
    currentPatchId = patch.id;
    $("verify-patched-btn").disabled = false;
    $("verify-baseline-btn").disabled = false;
    $("approve-patch-btn").disabled = false;
    $("pr-dry-btn").disabled = false;
    $("pr-live-btn").disabled = false;
    msg.textContent = `Candidate patch ${patch.id} generated (${patch.status}, sha256 ${patch.patch_sha256}). Verification is NOT RUN.`;
    $("repair-plan-detail").textContent = JSON.stringify(patch, null, 2);
  } catch (e) { msg.textContent = e.message; msg.classList.add("error"); }
}

async function runVerification(mode) {
  if (!currentRepoId || !currentPatchId) return;
  const msg = $("verification-message");
  msg.textContent = `Running allowlisted pytest verification (${mode}) in a disposable copy…`; msg.classList.remove("error");
  try {
    const run = await api(`/api/repositories/${encodeURIComponent(currentRepoId)}/candidate-patches/${encodeURIComponent(currentPatchId)}/verifications`, {method:"POST", body: JSON.stringify({check_name:"pytest", mode})});
    msg.textContent = `Verification ${run.id}: ${run.status} (runner ${run.runner_kind}, exit ${run.exit_code ?? "n/a"}).`;
    $("verification-detail").textContent = JSON.stringify(run, null, 2);
  } catch (e) { msg.textContent = e.message; msg.classList.add("error"); }
}

async function loadPipeline(findingKey) {
  const msg = $("pipeline-message");
  try {
    const pipeline = await api(`/api/repositories/${encodeURIComponent(currentRepoId)}/findings/${encodeURIComponent(findingKey)}/pipeline`);
    msg.textContent = `Current stage: ${pipeline.current_stage}. Next: ${(pipeline.next_actions || []).join(" ")}`;
    $("pipeline-detail").textContent = JSON.stringify(pipeline, null, 2);
  } catch (e) { msg.textContent = e.message; }
}

async function approvePatch() {
  if (!currentRepoId || !currentPatchId) return;
  const msg = $("pull-request-message");
  msg.textContent = "Recording approval…"; msg.classList.remove("error");
  try {
    const approval = await api(`/api/repositories/${encodeURIComponent(currentRepoId)}/candidate-patches/${encodeURIComponent(currentPatchId)}/approvals`, {method:"POST", body: JSON.stringify({decision:"APPROVED", note:"Approved from PatchPilot UI after reviewing recorded verification."})});
    msg.textContent = `Approval ${approval.id} recorded against verification ${approval.verification_run_id}.`;
    $("verification-detail").textContent = JSON.stringify(approval, null, 2);
  } catch (e) { msg.textContent = e.message; msg.classList.add("error"); }
}

async function createPullRequest(dryRun) {
  if (!currentRepoId || !currentPatchId) return;
  const msg = $("pull-request-message");
  msg.textContent = dryRun ? "Planning pull request (no GitHub changes)…" : "Creating pull request on GitHub…"; msg.classList.remove("error");
  try {
    const record = await api(`/api/repositories/${encodeURIComponent(currentRepoId)}/candidate-patches/${encodeURIComponent(currentPatchId)}/pull-requests`, {method:"POST", body: JSON.stringify({dry_run: dryRun})});
    msg.textContent = dryRun ? `Dry-run planned: ${record.head_branch} -> ${record.base_branch} (${record.status}).` : `Pull request opened: ${record.pr_url || record.head_branch}`;
    $("verification-detail").textContent = JSON.stringify(record, null, 2);
  } catch (e) { msg.textContent = e.message; msg.classList.add("error"); }
}

async function createRepairPlan(findingKey) {
  if (!currentRepoId) return;
  const msg = $("repair-plan-message");
  msg.textContent = "Creating repair plan…"; msg.classList.remove("error");
  try {
    const plan = await api(`/api/repositories/${encodeURIComponent(currentRepoId)}/findings/${encodeURIComponent(findingKey)}/repair-plans`, {method:"POST", body: JSON.stringify({})});
    msg.textContent = `Repair plan ${plan.id} created (${plan.strategy}${plan.actionable ? ", actionable" : ", needs review"}). Planning applies no changes; verification is NOT RUN.`;
    await loadFindingRepairPlans(findingKey);
    $("repair-plan-detail").textContent = JSON.stringify(plan, null, 2);
  } catch (e) { msg.textContent = e.message; msg.classList.add("error"); }
}

/* Existing debug workspace logic */
function setStatus(label, type = "neutral") {
  const node = $("result-state");
  node.className = `state-pill ${type}`;
  node.innerHTML = '<span class="state-dot"></span>' + escapeHtml(label);
}
function updateEditorMeta() {
  const code = $("source-code").value;
  $("char-count").textContent = `${code.length.toLocaleString()} chars`;
  $("line-numbers").innerHTML = Array.from({length: Math.max(1, code.split("\n").length)}, (_, i) => i + 1).join("<br>");
}
function showResultView(view) {
  $("empty-state").classList.toggle("hidden", view !== "empty");
  $("loading-state").classList.toggle("hidden", view !== "loading");
  $("report").classList.toggle("hidden", view !== "report");
}
function loadExample() {
  $("bug-description").value = "The checkout total is wrong when a discount is applied to a cart with multiple items. The total should apply the discount to the subtotal and round only the final amount.";
  $("language").value = "python";
  $("source-code").value = sampleCode;
  $("mode").value = "demo";
  $("mode-note").textContent = "Demo output is illustrative. It does not call an AI model or execute tests.";
  $("privacy-label").innerHTML = '<span class="privacy-dot"></span> Demo stays local';
  $("source-privacy-note").innerHTML = '<span class="mini-dot"></span> Source stays in this browser for Demo mode';
  updateEditorMeta();
  showResultView("empty");
  setStatus("AWAITING INPUT");
}
function openSettings() { $("settings-message").textContent = ""; $("settings-message").classList.remove("error"); $("settings-modal").classList.remove("hidden"); $("api-key").focus(); }
function closeSettings() { $("settings-modal").classList.add("hidden"); }
async function refreshConfig() {
  try {
    const data = await api("/api/config");
    const runtimeConfigAllowed = data.runtime_config_allowed !== false;
    const liveInferenceAllowed = data.live_inference_allowed !== false;
    const liveOption = $("mode").querySelector('option[value="live"]');
    if (liveOption) liveOption.disabled = !liveInferenceAllowed;
    if (!liveInferenceAllowed && $("mode").value === "live") $("mode").value = "demo";
    $("open-settings").disabled = !runtimeConfigAllowed || !liveInferenceAllowed;
    $("top-settings").classList.toggle("hidden", !runtimeConfigAllowed || !liveInferenceAllowed);
    $("connection-title").textContent = !liveInferenceAllowed ? "Demo-only deployment" : (data.configured ? "Model connected" : (runtimeConfigAllowed ? "Demo mode" : "Demo-only deployment"));
    $("connection-subtitle").textContent = !liveInferenceAllowed ? "Live model requests disabled here" : (data.configured ? data.model : (runtimeConfigAllowed ? "Connect a compatible model" : "Live setup disabled here"));
    $("connection-dot").classList.toggle("connected", Boolean(data.configured) && liveInferenceAllowed);
    if (data.base_url) $("base-url").value = data.base_url;
    if (data.model) $("model-id").value = data.model;
    const note = $("mode-note");
    if (note) note.textContent = data.provider && data.provider.provider ? `Provider: ${data.provider.label || data.provider.provider}` : note.textContent;
  } catch (_) {
    if (!authUser) { $("connection-title").textContent = "Sign in required"; $("connection-subtitle").textContent = "Model settings unlock after sign-in"; }
    else { $("connection-title").textContent = "Server unavailable"; $("connection-subtitle").textContent = "Check the local backend"; }
  }
}
async function saveSettings(event) {
  event.preventDefault();
  const button = $("save-settings"); button.disabled = true; button.textContent = "Saving…";
  const message = $("settings-message"); message.classList.remove("error");
  try {
    const data = await api("/api/config", {method:"POST", body: JSON.stringify({api_key: $("api-key").value || null, base_url: $("base-url").value.trim(), model: $("model-id").value.trim()})});
    message.textContent = "AI connection saved for your account (encrypted at rest). Run a small live test to verify access.";
    $("api-key").value = ""; await refreshConfig(); toast("Connection settings saved.");
  } catch (error) { message.textContent = error.message; message.classList.add("error"); }
  finally { button.disabled = false; button.innerHTML = 'Save connection <span>→</span>'; }
}
async function testConnection() {
  const button = $("test-connection"); const message = $("settings-message");
  button.disabled = true; button.textContent = "Testing…"; message.classList.remove("error"); message.textContent = "Sending one small live request to the configured model…";
  try {
    const data = await api("/api/config/test", {method:"POST"});
    message.textContent = `Live request succeeded · ${data.model} · ${data.latency_ms} ms. Preview: ${data.response_preview || "(empty response)"}. This proves connectivity only, not code correctness.`;
    toast("Live model connection verified."); await refreshConfig();
  } catch (error) { message.textContent = error.message; message.classList.add("error"); }
  finally { button.disabled = false; button.textContent = "Test live call"; }
}
async function clearSettings() {
  try {
    await api("/api/config", {method:"POST", body: JSON.stringify({clear: true})});
    $("api-key").value = ""; $("model-id").value = ""; $("settings-message").textContent = "Your saved AI connection was cleared.";
    await refreshConfig(); toast("Connection cleared.");
  } catch (error) { $("settings-message").textContent = error.message; $("settings-message").classList.add("error"); }
}
async function runAnalysis() {
  const description = $("bug-description").value.trim();
  const code = $("source-code").value;
  const mode = $("mode").value;
  if (description.length < 5) { toast("Add a more detailed bug report first.", true); $("bug-description").focus(); return; }
  if (!code.trim()) { toast("Add the relevant source code first.", true); $("source-code").focus(); return; }
  if (!authUser) { showAuthGate(); toast("Sign in to use the debug workspace and model settings.", true); return; }
  $("analyze").disabled = true; $("analyze").innerHTML = '<span class="loader-small"></span> Analyzing…';
  setStatus("ANALYZING"); showResultView("loading");
  $("loading-caption").textContent = mode === "live" ? "Requesting analysis from your configured model" : "Preparing clearly labeled illustrative output";
  const started = performance.now();
  try {
    const data = await api("/api/analyze", {method:"POST", body: JSON.stringify({description, code, language: $("language").value, mode, challenge: $("challenge-pass").checked})});
    data.elapsed_ms = data.elapsed_ms || Math.round(performance.now() - started);
    lastReport = {input: {description, code, language: $("language").value}, ...data};
    renderReport(data); showResultView("report"); setStatus("REPORT READY", "ready");
  } catch (error) { showResultView("empty"); setStatus("REQUEST FAILED", "error"); toast(error.message, true); }
  finally { $("analyze").disabled = false; $("analyze").innerHTML = '<span class="button-icon">✳</span> Analyze bug <span class="button-arrow">↗</span>'; }
}
function renderReport(data) {
  $("model-badge").textContent = data.mode === "live" ? "LIVE · " + (data.model || "CONNECTED MODEL") : "DEMO · SIMULATED";
  $("elapsed").textContent = `${data.elapsed_ms || 0} ms`;
  $("analysis-text").textContent = data.analysis || "No root-cause explanation returned.";
  $("patch-text").textContent = data.patch || "# No patch proposed. More source context may be needed.";
  $("test-text").textContent = data.regression_test || "# No regression test proposed.";
  const review = data.patch_review || {status: "UNAVAILABLE", warning_count: 0, added_lines_checked: 0, findings: [], limitations: "Preflight data was not returned."};
  const reviewStatus = $("patch-review-status");
  reviewStatus.textContent = review.status || "UNAVAILABLE";
  reviewStatus.className = "guard-status " + (review.warning_count ? "warning" : (review.status === "NO HEURISTIC FLAGS" ? "clear" : "neutral"));
  $("patch-review-summary").textContent = `${review.added_lines_checked || 0} added diff lines inspected · ${review.warning_count || 0} warning(s). ${review.limitations || ""}`;
  const findings = Array.isArray(review.findings) ? review.findings : [];
  $("patch-review-findings").innerHTML = findings.length ? findings.map(item => '<li><strong>' + escapeHtml(item.severity || "info").toUpperCase() + ' · ' + escapeHtml(item.id || "finding") + '</strong>: ' + escapeHtml(item.message || "Review this item.") + '</li>').join("") : '<li>No heuristic flags were triggered. This does not mean the patch is correct or safe.</li>';
  const challenge = data.challenge_review || {status: "UNAVAILABLE", verdict: "UNASSESSED", findings: ["No second-pass review data returned."], missing_tests: []};
  const verdictNode = $("challenge-verdict");
  verdictNode.textContent = challenge.verdict || challenge.status || "UNASSESSED";
  verdictNode.className = "guard-status " + (challenge.verdict === "REVISE" ? "warning" : (challenge.verdict === "APPROVE_WITH_CAUTION" ? "clear" : "neutral"));
  $("challenge-rationale").textContent = challenge.rationale || (challenge.status === "COMPLETED" ? "A separate second pass reviewed the proposed patch skeptically. Read each finding; this is still model opinion, not execution evidence." : (challenge.findings || ["Review was not performed."]).join(" "));
  const challengeFindings = Array.isArray(challenge.findings) ? challenge.findings : [];
  $("challenge-findings").innerHTML = challengeFindings.length ? challengeFindings.map(item => '<li>' + escapeHtml(item) + '</li>').join("") : "<li>No specific findings returned.</li>";
  const missingTests = Array.isArray(challenge.missing_tests) ? challenge.missing_tests : [];
  $("challenge-tests").innerHTML = missingTests.length ? missingTests.map(item => '<li>' + escapeHtml(item) + '</li>').join("") : "<li>No additional cases listed; design tests for your own edge cases.</li>";
  const provenance = data.provenance;
  $("provenance-text").textContent = provenance ? `Input SHA-256: ${provenance.input_sha256 || "unavailable"}\nPatch SHA-256: ${provenance.patch_sha256 || "unavailable"}\nMode: ${provenance.mode || data.mode} · Model: ${provenance.model || data.model || "none"}\nChallenge: ${provenance.challenge_status || "unavailable"} · Verification: ${provenance.verification_status || "NOT RUN"}\n${provenance.note || ""}` : "No provenance metadata returned for this report.";
  const risks = [...(Array.isArray(data.assumptions) ? data.assumptions.map(x => "Assumption: " + x) : []), ...(Array.isArray(data.risks) ? data.risks : []), ...(Array.isArray(data.next_steps) ? data.next_steps.map(x => "Next: " + x) : [])];
  if (!risks.length) risks.push("Model output can be incorrect; review the diff and test independently.");
  $("risks-list").innerHTML = risks.map(item => '<li>' + escapeHtml(item) + '</li>').join("");
}
async function copyText(text, label) {
  try { await navigator.clipboard.writeText(text); toast(label + " copied."); }
  catch (_) { const area = document.createElement("textarea"); area.value = text; document.body.appendChild(area); area.select(); document.execCommand("copy"); area.remove(); toast(label + " copied."); }
}
function exportReport() {
  if (!lastReport) return;
  const blob = new Blob([JSON.stringify(lastReport, null, 2)], {type: "application/json"});
  const url = URL.createObjectURL(blob); const a = document.createElement("a");
  a.href = url; a.download = "patchpilot-evidence-report.json"; a.click(); URL.revokeObjectURL(url); toast("Evidence report exported.");
}


/* GitHub */
async function loadGithubStatus() {
  const statusEl = $("github-status");
  const body = $("github-repos-body");
  if (!statusEl || !body) return;
  try {
    const data = await api("/api/github/status");
    const connected = data.connected;
    statusEl.textContent = connected ? `Connected (${(data.connections||[]).filter(c=>c.status==="active").map(c=>c.github_login||c.provider).join(", ")})` : "Not connected.";
    statusEl.classList.remove("error");
    if (connected) await loadGithubRepos();
    else body.innerHTML = '<tr><td colspan="5" class="muted-text">Connect GitHub to list repositories.</td></tr>';
  } catch (e) {
    statusEl.textContent = e.message; statusEl.classList.add("error");
  }
}
async function loadGithubRepos() {
  const body = $("github-repos-body");
  if (!body) return;
  try {
    const data = await api("/api/github/repos?provider=pat");
    const items = data.items || [];
    if (!items.length) { body.innerHTML = '<tr><td colspan="5" class="muted-text">No repositories synced. Click Sync repositories.</td></tr>'; return; }
    body.innerHTML = items.map(r => `<tr>
      <td>${escapeHtml(r.full_name || "")}</td>
      <td>${escapeHtml(r.default_branch || "-")}</td>
      <td>${r.private ? "private" : "public"}</td>
      <td>${escapeHtml(r.sync_status || "idle")}</td>
      <td><input type="checkbox" data-gh-select="${escapeHtml(r.id)}" ${r.selected ? "checked" : ""}></td>
    </tr>`).join("");
    body.querySelectorAll("[data-gh-select]").forEach(cb => cb.addEventListener("change", async (ev) => {
      try { await api(`/api/github/repos/${encodeURIComponent(ev.target.dataset.ghSelect)}/select?selected=${ev.target.checked}`, {method:"POST"}); }
      catch (e) { toast(e.message, true); ev.target.checked = !ev.target.checked; }
    }));
  } catch (e) { body.innerHTML = `<tr><td colspan="5" class="muted-text">${escapeHtml(e.message)}</td></tr>`; }
}
async function connectGithubPat(event) {
  event.preventDefault();
  const msg = $("github-form-message"); msg.textContent = ""; msg.classList.remove("error");
  const token = $("github-pat").value.trim();
  if (!token) { msg.textContent = "Enter a token."; msg.classList.add("error"); return; }
  try {
    await api("/api/github/connect/pat", {method:"POST", body: JSON.stringify({token, provider:"pat"})});
    $("github-pat").value = ""; toast("GitHub connected."); await loadGithubStatus();
  } catch (e) { msg.textContent = e.message; msg.classList.add("error"); }
}
async function startGithubOAuth() {
  const msg = $("github-form-message"); msg.textContent = ""; msg.classList.remove("error");
  try {
    const data = await api("/api/github/oauth/start", {method:"POST"});
    window.open(data.url, "_blank", "noopener");
    msg.textContent = "OAuth started. Complete it in the opened tab, then refresh.";
  } catch (e) { msg.textContent = e.message; msg.classList.add("error"); }
}
async function disconnectGithub() {
  if (!confirm("Disconnect GitHub? Stored tokens will be removed.")) return;
  try { await api("/api/github/disconnect?provider=pat", {method:"POST"}); toast("GitHub disconnected."); await loadGithubStatus(); }
  catch (e) { toast(e.message, true); }
}
async function syncGithubRepos() {
  const msg = $("github-form-message"); msg.textContent = ""; msg.classList.remove("error");
  try { await api("/api/github/repos/sync?provider=pat", {method:"POST"}); toast("GitHub repositories synced."); await loadGithubRepos(); }
  catch (e) { msg.textContent = e.message; msg.classList.add("error"); }
}
/* Events */
document.querySelectorAll(".nav-item[data-view]").forEach(btn => btn.addEventListener("click", () => showView(btn.dataset.view)));
$("refresh-dashboard").addEventListener("click", loadDashboard);
$("refresh-repos").addEventListener("click", loadRepositories);
$("add-repo-form").addEventListener("submit", addRepository);
$("refresh-github")?.addEventListener("click", loadGithubStatus);
$("github-pat-form")?.addEventListener("submit", connectGithubPat);
$("github-oauth-btn")?.addEventListener("click", startGithubOAuth);
$("github-disconnect-btn")?.addEventListener("click", disconnectGithub);
$("github-sync-btn")?.addEventListener("click", syncGithubRepos);
$("run-scan-btn").addEventListener("click", runScan);
$("save-scan-schedule-btn").addEventListener("click", saveScanSchedule);
$("save-policy-btn").addEventListener("click", savePolicy);
$("refresh-findings").addEventListener("click", loadFindings);
$("close-finding-detail").addEventListener("click", () => $("finding-detail-panel").classList.add("hidden"));
$("investigate-btn").addEventListener("click", () => { if (currentRepoId && currentFindingKey) runInvestigation(currentFindingKey); });
$("investigation-compare-btn").addEventListener("click", () => { if (currentRepoId && currentFindingKey) compareInvestigation(currentFindingKey); });
$("repair-plan-btn").addEventListener("click", () => { if (currentRepoId && currentFindingKey) createRepairPlan(currentFindingKey); });
$("verify-patched-btn").addEventListener("click", () => runVerification("patched"));
$("verify-baseline-btn").addEventListener("click", () => runVerification("baseline"));
$("approve-patch-btn").addEventListener("click", approvePatch);
$("pr-dry-btn").addEventListener("click", () => createPullRequest(true));
$("pr-live-btn").addEventListener("click", () => createPullRequest(false));
$("pipeline-refresh-btn").addEventListener("click", () => { if (currentRepoId && currentFindingKey) loadPipeline(currentFindingKey); });
document.querySelectorAll(".subtab").forEach(btn => btn.addEventListener("click", () => {
  document.querySelectorAll(".subtab").forEach(b => b.classList.remove("active"));
  document.querySelectorAll(".subtab-panel").forEach(p => p.classList.add("hidden"));
  btn.classList.add("active"); $(btn.dataset.subtab).classList.remove("hidden");
}));

$("source-code").addEventListener("input", updateEditorMeta);
$("new-analysis").addEventListener("click", () => { showView("workspace-view"); loadExample(); $("bug-description").focus(); });
$("load-example").addEventListener("click", () => { showView("workspace-view"); loadExample(); });
$("try-example").addEventListener("click", () => { showView("workspace-view"); loadExample(); runAnalysis(); });
$("reset-code").addEventListener("click", () => { $("source-code").value = sampleCode; updateEditorMeta(); });
$("analyze").addEventListener("click", runAnalysis);
$("mode").addEventListener("change", () => {
  const live = $("mode").value === "live";
  $("mode-note").textContent = live ? "Live mode sends your bug report and source code to the configured model provider. Check the provider's data policy before submitting private code." : "Demo output is illustrative. It does not call an AI model or execute tests.";
  $("mode-note").style.color = live ? "#a8c7ff" : "";
  $("privacy-label").innerHTML = '<span class="privacy-dot"></span> ' + (live ? "External model API on submit" : "Demo stays local");
  $("source-privacy-note").innerHTML = '<span class="mini-dot"></span> ' + (live ? "Bug report and source code will be sent to your configured model provider" : "Source stays in this browser for Demo mode");
});
$("open-settings").addEventListener("click", openSettings);
$("top-settings").addEventListener("click", openSettings);
$("close-settings").addEventListener("click", closeSettings);
$("settings-modal").addEventListener("click", (event) => { if (event.target === $("settings-modal")) closeSettings(); });
$("settings-form").addEventListener("submit", saveSettings);
$("clear-settings").addEventListener("click", clearSettings);
$("test-connection").addEventListener("click", testConnection);
$("copy-patch").addEventListener("click", () => copyText($("patch-text").textContent, "Patch"));
$("copy-test").addEventListener("click", () => copyText($("test-text").textContent, "Test"));
$("export-report").addEventListener("click", exportReport);
$("new-run").addEventListener("click", () => { showResultView("empty"); $("bug-description").focus(); });
$("auth-form").addEventListener("submit", handleAuthSubmit);
$("logout-btn").addEventListener("click", logout);
document.addEventListener("keydown", (event) => {
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") { event.preventDefault(); showView("workspace-view"); loadExample(); $("bug-description").focus(); }
  if (event.key === "Escape") closeSettings();
});

updateEditorMeta();
refreshConfig();
refreshAuth().then((ok) => { if (ok) { loadDashboard(); } });