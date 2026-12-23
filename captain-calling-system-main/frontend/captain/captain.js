const api = createApiClient("captain");
const DEVICE_TOKEN_KEY = "rms_device_token";

let currentUser = null;
let wsClient = null;
let swRegistration = null;
let workTimer = null;
let workState = {
    activeLoginMs: null,
    todayCompletedBaseSeconds: 0,
    activeBreakStartedMs: null,
    todayBreakBaseSeconds: 0,
};
let audioCtx = null;

// Elements
const loginView = document.getElementById("login-view");
const dashboardView = document.getElementById("dashboard-view");
const loginForm = document.getElementById("login-form");
const loginError = document.getElementById("login-error");
const dashboardAlert = document.getElementById("dashboard-alert");
const availabilityToggle = document.getElementById("availability-toggle");
const availabilityBadge = document.getElementById("availability-badge");
const availabilityHint = document.getElementById("availability-hint");
const wsStatusBadge = document.getElementById("ws-status-badge");
const deviceStatusBox = document.getElementById("device-status-box");
const pairSection = document.getElementById("pair-section");
const pairAlert = document.getElementById("pair-alert");
const enableAlertsBtn = document.getElementById("enable-alerts-btn");
const alertsStatusNote = document.getElementById("alerts-status-note");

function getDeviceToken() {
    return localStorage.getItem(DEVICE_TOKEN_KEY) || "";
}

function setDeviceToken(token) {
    localStorage.setItem(DEVICE_TOKEN_KEY, token);
}

function setWsBadge(text, badgeClass) {
    wsStatusBadge.textContent = text;
    wsStatusBadge.className = `badge ${badgeClass}`;
}

function showAlert(message, type = "success") {
    dashboardAlert.textContent = message;
    dashboardAlert.className = `alert alert-${type}`;
    setTimeout(() => dashboardAlert.classList.add("d-none"), 5000);
}

function showLoginError(message) {
    loginError.textContent = message;
    loginError.classList.remove("d-none");
}

function getGreeting(fullName) {
    const hour = new Date().getHours();
    let prefix = "Good Night";
    if (hour >= 5 && hour < 12) prefix = "Good Morning";
    else if (hour >= 12 && hour < 17) prefix = "Good Afternoon";
    else if (hour >= 17 && hour < 21) prefix = "Good Evening";
    const firstName = (fullName || "").trim().split(" ")[0] || "Captain";
    return `${prefix}, ${firstName}!`;
}

function formatDuration(totalSeconds, includeSeconds = true) {
    const safe = Math.max(0, Math.floor(totalSeconds || 0));
    const hrs = Math.floor(safe / 3600);
    const mins = Math.floor((safe % 3600) / 60);
    const secs = safe % 60;
    const hh = String(hrs).padStart(2, "0");
    const mm = String(mins).padStart(2, "0");
    if (!includeSeconds) return `${hh}h ${mm}m`;
    const ss = String(secs).padStart(2, "0");
    return `${hh}h ${mm}m ${ss}s`;
}

function updateAvailabilityUI(isAvailable) {
    availabilityToggle.checked = isAvailable;
    const toggleLabel = document.getElementById("availability-toggle-label");
    if (isAvailable) {
        availabilityBadge.textContent = "Online";
        availabilityBadge.className = "badge bg-success fs-6";
        availabilityHint.textContent = "Ready to attend zones and calls.";
        if (toggleLabel) toggleLabel.textContent = "Go Offline";
    } else {
        availabilityBadge.textContent = "Offline / Break";
        availabilityBadge.className = "badge bg-warning text-dark fs-6";
        availabilityHint.textContent = "Break timer is running. Switch on to go back online.";
        if (toggleLabel) toggleLabel.textContent = "Go Online";
    }
}

// --- Alerts: Notification + Vibration + Chime ---
async function registerServiceWorker() {
    if (!("serviceWorker" in navigator)) return null;
    try {
        swRegistration = await navigator.serviceWorker.register("/captain/sw.js");
        return swRegistration;
    } catch {
        return null;
    }
}

function playChime() {
    try {
        if (!audioCtx) {
            const Ctx = window.AudioContext || window.webkitAudioContext;
            if (!Ctx) return;
            audioCtx = new Ctx();
        }
        if (audioCtx.state === "suspended") audioCtx.resume();
        const osc = audioCtx.createOscillator();
        const gain = audioCtx.createGain();
        osc.type = "sine";
        osc.frequency.setValueAtTime(880, audioCtx.currentTime);
        gain.gain.setValueAtTime(0.15, audioCtx.currentTime);
        gain.gain.exponentialRampToValueAtTime(0.001, audioCtx.currentTime + 0.35);
        osc.connect(gain);
        gain.connect(audioCtx.destination);
        osc.start();
        osc.stop(audioCtx.currentTime + 0.35);
    } catch {
        // Ignore if audio blocked before user gesture
    }
}

function triggerVibration(pattern = [250, 100, 250, 100, 250]) {
    if ("vibrate" in navigator) {
        try {
            navigator.vibrate(pattern);
        } catch {
            // Ignore unsupported devices
        }
    }
}

async function notifyNewRequest(req) {
    const title = `Table ${req.table.table_number}: ${formatRequestType(req.request_type)}`;
    const body = req.notes || "A customer is calling for assistance.";

    triggerVibration();
    playChime();

    if (!("Notification" in window) || Notification.permission !== "granted") return;
    const options = {
        body,
        tag: `captain-req-${req.id}`,
        renotify: true,
        vibrate: [250, 100, 250, 100, 250],
    };
    try {
        if (swRegistration && swRegistration.showNotification) {
            await swRegistration.showNotification(title, options);
        } else {
            new Notification(title, options);
        }
    } catch {
        // Fallback already fired
    }
}

function updateAlertsNote() {
    const isSecure = window.isSecureContext;
    if (!("Notification" in window)) {
        alertsStatusNote.textContent = "Browser notifications unavailable. Sound & vibration stay active.";
        enableAlertsBtn.textContent = "Test Sound/Vibrate";
        return;
    }
    if (!isSecure) {
        alertsStatusNote.textContent =
            "Mobile browsers require HTTPS (or localhost) for OS notifications. Sound & vibration work while open.";
        enableAlertsBtn.textContent = "Enable Sound/Vibrate";
        return;
    }
    if (Notification.permission === "granted") {
        alertsStatusNote.textContent = "Notifications & vibration enabled.";
        enableAlertsBtn.className = "btn btn-success";
        enableAlertsBtn.textContent = "Alerts On";
    } else if (Notification.permission === "denied") {
        alertsStatusNote.textContent = "Notifications blocked in browser settings.";
        enableAlertsBtn.textContent = "Alerts Blocked";
    } else {
        alertsStatusNote.textContent = "Tap 'Enable Alerts' for notification & vibration on new calls.";
        enableAlertsBtn.textContent = "Enable Alerts";
    }
}

// --- Working Hours & Breaks ---
function renderWorkTimerTick() {
    if (!workState.activeLoginMs) {
        document.getElementById("shift-elapsed").textContent = "00h 00m 00s";
        document.getElementById("today-total-hours").textContent = formatDuration(
            workState.todayCompletedBaseSeconds,
            false
        );
    } else {
        const elapsed = Math.max(0, Math.floor((Date.now() - workState.activeLoginMs) / 1000));
        document.getElementById("shift-elapsed").textContent = formatDuration(elapsed, true);
        document.getElementById("today-total-hours").textContent = formatDuration(
            workState.todayCompletedBaseSeconds + elapsed,
            false
        );
    }

    const activeBreakWrap = document.getElementById("active-break-wrap");
    if (workState.activeBreakStartedMs) {
        const brkElapsed = Math.max(0, Math.floor((Date.now() - workState.activeBreakStartedMs) / 1000));
        document.getElementById("active-break-elapsed").textContent = formatDuration(brkElapsed, true);
        document.getElementById("today-break-time").textContent = formatDuration(
            workState.todayBreakBaseSeconds + brkElapsed,
            true
        );
        if (activeBreakWrap) activeBreakWrap.classList.remove("d-none");
    } else {
        document.getElementById("today-break-time").textContent = formatDuration(
            workState.todayBreakBaseSeconds,
            true
        );
        if (activeBreakWrap) activeBreakWrap.classList.add("d-none");
    }
}

async function loadWorkHours() {
    try {
        const data = await api.request("/api/auth/me/work-hours");
        if (data.active_login_at) {
            workState.activeLoginMs = new Date(data.active_login_at).getTime();
            document.getElementById("shift-started").textContent = formatDateTime(data.active_login_at);
            workState.todayCompletedBaseSeconds = Math.max(
                0,
                data.today_total_seconds - data.active_elapsed_seconds
            );
        } else {
            workState.activeLoginMs = null;
            document.getElementById("shift-started").textContent = "—";
            workState.todayCompletedBaseSeconds = data.today_total_seconds;
        }

        if (data.active_break_started_at) {
            workState.activeBreakStartedMs = new Date(data.active_break_started_at).getTime();
            workState.todayBreakBaseSeconds = Math.max(
                0,
                (data.today_break_seconds || 0) - (data.active_break_elapsed_seconds || 0)
            );
        } else {
            workState.activeBreakStartedMs = null;
            workState.todayBreakBaseSeconds = data.today_break_seconds || 0;
        }
        renderWorkTimerTick();

        const tbody = document.getElementById("shift-history-body");
        if (!data.recent_sessions || data.recent_sessions.length === 0) {
            tbody.innerHTML = `<tr><td colspan="3" class="text-center text-muted py-2">No shifts yet.</td></tr>`;
        } else {
            tbody.innerHTML = data.recent_sessions.map((s) => `
                <tr>
                    <td>${formatDateTime(s.login_at)}</td>
                    <td>${s.logout_at ? formatDateTime(s.logout_at) : `<span class="badge bg-success">Active</span>`}</td>
                    <td class="text-end fw-semibold">${formatDuration(s.duration_seconds, false)}</td>
                </tr>
            `).join("");
        }
    } catch (err) {
        await handleAuthError(err);
    }
}

// --- Zones (FCFS) ---
async function loadZones() {
    if (!currentUser) return;
    try {
        const zones = await api.request("/api/zones");
        renderZones(zones);
    } catch (err) {
        if (!(await handleAuthError(err))) showAlert(err.message, "danger");
    }
}

function renderZones(zones) {
    const grid = document.getElementById("zones-grid");
    const myCount = zones.filter((z) => z.captain_id === currentUser.id).length;
    document.getElementById("my-zones-badge").textContent = `${myCount} claimed`;

    if (!zones || zones.length === 0) {
        grid.innerHTML = `<div class="col-12 text-muted small">No zones configured yet. Ask Admin to add zones.</div>`;
        return;
    }

    grid.innerHTML = zones.map((zone) => {
        const isMine = zone.captain_id === currentUser.id;
        const isClaimedByOther = zone.captain_id !== null && !isMine;

        const tablesText = zone.tables && zone.tables.length > 0
            ? zone.tables.map((t) => escapeHtml(t.table_number)).join(", ")
            : "No tables";

        let zoneCardCls = "sg-zone-free";
        let statusHtml = `<span class="badge bg-success">Free</span>`;
        let actionHtml = `<button type="button" class="btn btn-mint btn-sm w-100 claim-zone-btn" data-zone-id="${zone.id}">Claim Zone</button>`;

        if (isMine) {
            zoneCardCls = "sg-zone-claimed";
            statusHtml = `<span class="badge bg-primary">Yours</span>`;
            actionHtml = `<button type="button" class="btn btn-outline-danger btn-sm w-100 release-zone-btn" data-zone-id="${zone.id}">Release</button>`;
        } else if (isClaimedByOther) {
            zoneCardCls = "sg-zone-locked";
            const ownerName = zone.captain ? zone.captain.full_name : "Another captain";
            statusHtml = `<span class="badge bg-secondary">Taken</span>`;
            actionHtml = `<div class="small sg-muted text-center fw-semibold py-1">Attended by ${escapeHtml(ownerName)}</div>`;
        }

        return `
            <div class="col-sm-6 col-md-4">
                <div class="card sg-zone-card h-100 ${zoneCardCls}">
                    <div class="card-body d-flex flex-column py-3 px-3">
                        <div class="d-flex justify-content-between align-items-center mb-1">
                            <h6 class="fw-bold mb-0">${escapeHtml(zone.name)}</h6>
                            ${statusHtml}
                        </div>
                        <div class="small sg-muted mb-3 flex-grow-1">Tables: ${tablesText}</div>
                        ${actionHtml}
                    </div>
                </div>
            </div>
        `;
    }).join("");
}

// --- Device Authorization Check ---
async function checkDeviceStatus() {
    try {
        const token = getDeviceToken();
        const headers = token ? { "X-Device-Token": token } : {};
        const status = await api.request("/api/security/device-status", { headers });

        if (status.authorized) {
            deviceStatusBox.innerHTML = `<span class="badge bg-success">Device Authorized</span> <strong>${escapeHtml(status.device_name)}</strong>`;
            pairSection.classList.add("d-none");
        } else if (status.require_authorized_device) {
            deviceStatusBox.innerHTML = `<span class="badge bg-danger">Device Not Authorized</span> Enter the one-time code from Admin below.`;
            pairSection.classList.remove("d-none");
        } else {
            deviceStatusBox.innerHTML = `<span class="badge bg-secondary">Authorization Optional</span> You can authorize this phone below with a one-time code.`;
            pairSection.classList.remove("d-none");
        }
    } catch {
        deviceStatusBox.textContent = "Ready to sign in.";
    }
}

function showLogin() {
    if (wsClient) {
        wsClient.close();
        wsClient = null;
    }
    if (workTimer) {
        clearInterval(workTimer);
        workTimer = null;
    }
    currentUser = null;
    dashboardView.classList.add("d-none");
    loginView.classList.remove("d-none");
    checkDeviceStatus();
}

function showDashboard(user) {
    currentUser = user;
    document.getElementById("captain-name").textContent = `${user.full_name} (${user.role.name})`;
    document.getElementById("greeting-heading").textContent = getGreeting(user.full_name);
    document.getElementById("retention-days-input").value = user.history_retention_days || 15;
    updateAvailabilityUI(user.is_available);
    loginView.classList.add("d-none");
    dashboardView.classList.remove("d-none");

    registerServiceWorker();
    updateAlertsNote();
    loadZones();
    loadRequests();
    loadWorkHours();

    if (!workTimer) {
        workTimer = setInterval(() => {
            renderWorkTimerTick();
            if (currentUser) {
                document.getElementById("greeting-heading").textContent = getGreeting(currentUser.full_name);
            }
        }, 1000);
    }

    if (wsClient) wsClient.close();
    wsClient = connectEventsSocket(() => api.getToken(), {
        onStatus: setWsBadge,
        onUnauthorized: () => {
            api.clearSession();
            showLogin();
            showLoginError("Your session expired. Please sign in again.");
        },
        onEvent: (data) => {
            if (data.event === "zone_updated") {
                if (data.action === "auto_released_break") {
                    showAlert(
                        `Zone auto-released from ${data.captain_name} due to long break.`,
                        "warning"
                    );
                }
                loadZones();
            } else if (data.event === "waiter_request_escalated" && data.request) {
                loadRequests();
                const req = data.request;
                if (req.assigned_waiter_id === null || req.assigned_waiter_id === currentUser.id) {
                    showAlert(
                        `URGENT OVERDUE: Table ${req.table.table_number} (${formatRequestType(req.request_type)}) needs attention!`,
                        "danger"
                    );
                    triggerVibration([400, 150, 400, 150, 400]);
                    notifyNewRequest(req);
                }
            } else if (data.event === "waiter_request_updated") {
                loadRequests();
                if (data.action === "created" && data.request) {
                    const req = data.request;
                    const isMineOrOpen =
                        req.assigned_waiter_id === null ||
                        req.assigned_waiter_id === currentUser.id;
                    if (isMineOrOpen) {
                        showAlert(
                            `New call: ${formatRequestType(req.request_type)} for Table ${req.table.table_number}!`,
                            "warning"
                        );
                        notifyNewRequest(req);
                    }
                }
            }
        },
    });
}

async function handleAuthError(err) {
    if (err.status === 401) {
        api.clearSession();
        showLogin();
        showLoginError("Your session expired. Please sign in again.");
        return true;
    }
    return false;
}

function buildRequestCard(req) {
    let actionButton = "";
    if (req.status === "pending") {
        actionButton = `<button class="btn btn-primary btn-sm accept-btn" data-request-id="${req.id}">Accept</button>`;
    } else if (req.status === "accepted") {
        actionButton = `<button class="btn btn-success btn-sm complete-btn" data-request-id="${req.id}">Mark Completed</button>`;
    }

    const isEscalated = req.status === "pending" && Boolean(req.escalated_at);
    const cardExtraCls = isEscalated ? "border border-danger border-2 bg-danger-subtle" : "";
    const overdueBadge = isEscalated ? `<span class="badge bg-danger ms-1">OVERDUE</span>` : "";

    return `
        <div class="card request-card status-${escapeHtml(req.status)} ${cardExtraCls} shadow-sm">
            <div class="card-body py-3">
                <div class="d-flex justify-content-between align-items-start gap-2">
                    <div>
                        <h6 class="mb-1">
                            Table ${escapeHtml(req.table.table_number)}
                            <span class="ms-2">${statusBadgeHtml(req.status)}</span>${overdueBadge}
                        </h6>
                        <div class="fw-semibold text-dark">${escapeHtml(formatRequestType(req.request_type))}</div>
                        ${req.notes ? `<div class="small text-muted mt-1">${escapeHtml(req.notes)}</div>` : ""}
                        <div class="small text-muted mt-1">${formatDateTime(req.created_at)}</div>
                    </div>
                    <div>${actionButton}</div>
                </div>
            </div>
        </div>
    `;
}

async function loadRequests() {
    if (!currentUser) return;
    try {
        const requests = await api.request("/api/waiter-requests");

        const assignedActive = requests.filter(
            (r) => r.assigned_waiter_id === currentUser.id && (r.status === "pending" || r.status === "accepted")
        );
        const openUnassigned = requests.filter(
            (r) => r.assigned_waiter_id === null && r.status === "pending"
        );
        const completed = requests.filter((r) => r.status === "completed");

        document.getElementById("assigned-count").textContent = assignedActive.length;
        document.getElementById("open-count").textContent = openUnassigned.length;
        document.getElementById("completed-count").textContent = completed.length;

        document.getElementById("assigned-requests").innerHTML = assignedActive.length > 0
            ? assignedActive.map(buildRequestCard).join("")
            : `<p class="text-muted mb-0">No active assigned requests.</p>`;

        document.getElementById("open-requests").innerHTML = openUnassigned.length > 0
            ? openUnassigned.map(buildRequestCard).join("")
            : `<p class="text-muted mb-0">No open requests right now.</p>`;

        const completedBody = document.getElementById("completed-table-body");
        completedBody.innerHTML = completed.length > 0
            ? completed.map((r) => `
                <tr>
                    <td class="fw-semibold">T${escapeHtml(String(r.table.table_number).replace(/^T/i, ""))}</td>
                    <td>
                        <div>${escapeHtml(formatRequestType(r.request_type))}</div>
                        ${r.notes ? `<div class="text-muted">${escapeHtml(r.notes)}</div>` : ""}
                    </td>
                    <td class="text-muted text-nowrap">${formatDateTime(r.updated_at)}</td>
                </tr>
            `).join("")
            : `<tr><td colspan="3" class="text-center text-muted py-2">No completed requests yet.</td></tr>`;
    } catch (err) {
        if (!(await handleAuthError(err))) showAlert(err.message, "danger");
    }
}

// Event listeners
document.getElementById("pair-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    pairAlert.classList.add("d-none");
    const code = document.getElementById("pair-code-input").value.trim().toUpperCase();
    try {
        const res = await api.request("/api/security/pair", {
            method: "POST",
            body: JSON.stringify({ code }),
        });
        setDeviceToken(res.device_token);
        document.getElementById("pair-code-input").value = "";
        await checkDeviceStatus();
    } catch (err) {
        pairAlert.textContent = err.message;
        pairAlert.classList.remove("d-none");
    }
});

loginForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    loginError.classList.add("d-none");
    const username = document.getElementById("login-username").value.trim();
    const password = document.getElementById("login-password").value;
    const deviceToken = getDeviceToken();
    const headers = deviceToken ? { "X-Device-Token": deviceToken } : {};

    try {
        const data = await api.request("/api/auth/login", {
            method: "POST",
            headers,
            body: JSON.stringify({ username, password }),
        });
        if (!["captain", "waiter"].includes(data.user.role.name)) {
            showLoginError("This dashboard is for captain accounts only.");
            return;
        }
        api.setSession(data.access_token, data.user);
        loginForm.reset();
        showDashboard(data.user);
    } catch (err) {
        showLoginError(err.message);
    }
});

document.getElementById("logout-btn").addEventListener("click", async () => {
    const menuEl = document.getElementById("captain-menu");
    if (menuEl && typeof bootstrap !== "undefined") {
        const drawer = bootstrap.Offcanvas.getInstance(menuEl);
        if (drawer) drawer.hide();
    }
    try {
        await api.request("/api/auth/logout", { method: "POST" });
    } catch {
        // Ignore if expired
    }
    api.clearSession();
    showLogin();
});

document.getElementById("refresh-btn").addEventListener("click", () => {
    loadZones();
    loadRequests();
    loadWorkHours();
});

enableAlertsBtn.addEventListener("click", async () => {
    playChime();
    triggerVibration([200, 100, 200]);
    if ("Notification" in window && window.isSecureContext && Notification.permission === "default") {
        try {
            await Notification.requestPermission();
        } catch {
            // Ignore
        }
    }
    updateAlertsNote();
    showAlert("Alert sound & vibration tested!", "info");
});

availabilityToggle.addEventListener("change", async () => {
    const desired = availabilityToggle.checked;
    try {
        const updatedUser = await api.request("/api/auth/me/availability", {
            method: "PATCH",
            body: JSON.stringify({ is_available: desired }),
        });
        currentUser = updatedUser;
        api.setSession(api.getToken(), updatedUser);
        updateAvailabilityUI(updatedUser.is_available);
        await loadWorkHours();
        showAlert(
            updatedUser.is_available
                ? "You are back Online. Break timer stopped."
                : "You are Offline (On Break). Break timer started.",
            updatedUser.is_available ? "success" : "warning"
        );
    } catch (err) {
        updateAvailabilityUI(!desired);
        if (!(await handleAuthError(err))) showAlert(err.message, "danger");
    }
});

document.getElementById("retention-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const days = Number(document.getElementById("retention-days-input").value);
    try {
        const updatedUser = await api.request("/api/auth/me/retention", {
            method: "PATCH",
            body: JSON.stringify({ history_retention_days: days }),
        });
        currentUser = updatedUser;
        api.setSession(api.getToken(), updatedUser);
        showAlert(`Completed requests will auto-clear after ${days} day(s).`, "success");
        await loadRequests();
    } catch (err) {
        if (!(await handleAuthError(err))) showAlert(err.message, "danger");
    }
});

document.getElementById("zones-grid").addEventListener("click", async (e) => {
    const zoneId = e.target.dataset.zoneId;
    if (!zoneId) return;

    if (e.target.classList.contains("claim-zone-btn")) {
        e.target.disabled = true;
        try {
            const z = await api.request(`/api/zones/${zoneId}/claim`, { method: "POST" });
            showAlert(`You are now attending ${z.name}!`, "success");
            await loadZones();
        } catch (err) {
            showAlert(err.message, "warning");
            await loadZones();
        }
    }

    if (e.target.classList.contains("release-zone-btn")) {
        e.target.disabled = true;
        try {
            const z = await api.request(`/api/zones/${zoneId}/release`, { method: "POST" });
            showAlert(`Released ${z.name}.`, "info");
            await loadZones();
        } catch (err) {
            showAlert(err.message, "danger");
            await loadZones();
        }
    }
});

dashboardView.addEventListener("click", async (e) => {
    if (e.target.classList.contains("accept-btn")) {
        const requestId = e.target.dataset.requestId;
        try {
            await api.request(`/api/waiter-requests/${requestId}/accept`, { method: "PATCH" });
            showAlert(`Accepted request #${requestId}.`, "primary");
            await loadRequests();
        } catch (err) {
            if (!(await handleAuthError(err))) showAlert(err.message, "danger");
        }
    }

    if (e.target.classList.contains("complete-btn")) {
        const requestId = e.target.dataset.requestId;
        try {
            await api.request(`/api/waiter-requests/${requestId}/complete`, { method: "PATCH" });
            showAlert(`Completed request #${requestId}.`, "success");
            await loadRequests();
        } catch (err) {
            if (!(await handleAuthError(err))) showAlert(err.message, "danger");
        }
    }
});

fetch("/api/public/branding")
    .then((res) => (res.ok ? res.json() : null))
    .then((data) => {
        if (!data || !data.restaurant_name) return;
        const loginBrand = document.getElementById("captain-login-brand");
        if (loginBrand) loginBrand.textContent = data.restaurant_name;
        const navBrand = document.getElementById("captain-nav-brand");
        if (navBrand) navBrand.textContent = data.restaurant_name;
        document.title = `${data.restaurant_name} — Captain`;
    })
    .catch(() => {});

(async function init() {
    if (!api.getToken()) {
        showLogin();
        return;
    }
    try {
        const user = await api.request("/api/auth/me");
        if (!["captain", "waiter"].includes(user.role.name)) {
            api.clearSession();
            showLogin();
            return;
        }
        showDashboard(user);
    } catch {
        api.clearSession();
        showLogin();
    }
})();
