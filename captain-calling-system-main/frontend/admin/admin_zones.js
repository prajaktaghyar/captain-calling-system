let zonesCache = [];
let tablesCache = [];
let selectedTableIds = new Set();

const admin = initAdminPage({
    pageKey: "zones",
    pageTitle: "Admin Dashboard",
    onReady: () => loadZonesOverview(),
    onRefresh: () => loadZonesOverview(),
    onWsEvent: (data) => {
        if (
            data.event === "zone_updated" ||
            data.event === "waiter_request_updated" ||
            data.event === "availability_updated"
        ) {
            if (data.event === "zone_updated" && data.action === "auto_released_break") {
                admin.showAlert(
                    `Auto-released zone(s) from ${data.captain_name} due to long break.`,
                    "warning"
                );
            }
            loadZonesOverview();
        } else if (data.event === "waiter_request_escalated" && data.request) {
            admin.showAlert(
                `ESCALATED: Table ${data.request.table.table_number} (${formatRequestType(data.request.request_type)}) is unanswered!`,
                "danger"
            );
            loadZonesOverview();
        }
    },
});

async function loadZonesOverview() {
    try {
        const [stats, zones, tables, workHours] = await Promise.all([
            admin.api.request("/api/admin/stats"),
            admin.api.request("/api/zones"),
            admin.api.request("/api/tables"),
            admin.api.request("/api/admin/work-hours"),
        ]);
        zonesCache = zones;
        tablesCache = tables;
        renderStats(stats, workHours);
        renderZonesGrid(zones);
        renderZonesManager(zones, tables);
    } catch (err) {
        if (!(await admin.handleAuthError(err))) {
            admin.showAlert(err.message, "danger");
        }
    }
}

function renderStats(stats, workHours = []) {
    const total = stats.total_requests || 0;
    const pending = stats.pending_requests || 0;
    const completed = stats.completed_requests || 0;

    document.getElementById("stat-total-requests").textContent = total;
    document.getElementById("stat-tables-summary").textContent = `${stats.total_tables} active tables`;
    document.getElementById("stat-pending-requests").textContent = pending;
    document.getElementById("stat-accepted-requests").textContent = stats.accepted_requests;
    document.getElementById("stat-completed-requests").textContent = completed;

    // Tick bars & arc gauge
    const totalBar = document.getElementById("tick-total");
    if (totalBar) totalBar.style.width = `${total > 0 ? Math.min(100, Math.max(18, total * 8)) : 0}%`;

    const pendingPct = total > 0 ? Math.round((pending / total) * 100) : 0;
    const pendingBar = document.getElementById("tick-pending");
    if (pendingBar) pendingBar.style.width = `${pending > 0 ? Math.max(15, pendingPct) : 0}%`;

    const completedPct = total > 0 ? Math.round((completed / total) * 100) : 0;
    const arcEl = document.getElementById("gauge-completed-arc");
    const pctEl = document.getElementById("gauge-completed-pct");
    if (arcEl) {
        const arcLen = 157;
        arcEl.style.strokeDashoffset = String(arcLen - (arcLen * completedPct) / 100);
    }
    if (pctEl) pctEl.textContent = `${completedPct}%`;

    // Glowing Mint Insight Card
    const onlineEl = document.getElementById("insight-online-line");
    if (onlineEl) {
        onlineEl.textContent = `${stats.available_waiters} captain${stats.available_waiters === 1 ? "" : "s"} online`;
    }
    document.getElementById("stat-staff-summary").textContent = `${stats.total_staff} staff registered`;

    const avgEl = document.getElementById("insight-avg-response");
    if (avgEl) {
        const withResp = (workHours || []).filter((r) => r.avg_response_seconds !== null && r.avg_response_seconds !== undefined);
        if (withResp.length === 0) {
            avgEl.textContent = "Avg response: —";
        } else {
            const avg = Math.round(withResp.reduce((sum, r) => sum + Number(r.avg_response_seconds), 0) / withResp.length);
            avgEl.textContent = `Avg response: ${avg < 60 ? `${avg}s` : `${Math.floor(avg / 60)}m ${avg % 60}s`}`;
        }
    }

    const resetNote = document.getElementById("stats-reset-note");
    if (resetNote) {
        resetNote.textContent = stats.stats_reset_at
            ? `Counting calls since ${formatDateTime(stats.stats_reset_at)}`
            : "Showing all calls (not reset yet)";
    }
}

function renderZonesGrid(zones) {
    const grid = document.getElementById("zones-grid");
    if (!zones || zones.length === 0) {
        grid.innerHTML = `
            <div class="col-12">
                <div class="card shadow-sm">
                    <div class="card-body text-center text-muted py-4">
                        No zones configured yet. Click <strong>Manage Zones &amp; Tables</strong> above to add zones.
                    </div>
                </div>
            </div>
        `;
        return;
    }

    grid.innerHTML = zones.map((zone) => {
        const hasCaptain = Boolean(zone.captain);
        const captainStatus = hasCaptain
            ? (zone.captain.is_available
                ? `<span class="badge bg-success">Online</span>`
                : `<span class="badge bg-warning text-dark">On Break</span>`)
            : `<span class="badge bg-secondary">Unclaimed</span>`;

        const captainLine = hasCaptain
            ? `<div class="fs-5 fw-bold text-primary">${escapeHtml(zone.captain.full_name)}</div>
               <div class="small text-muted">@${escapeHtml(zone.captain.username)} ${captainStatus}</div>`
            : `<div class="fs-6 text-muted">No captain assigned yet</div>`;

        const tablesHtml = zone.tables && zone.tables.length > 0
            ? zone.tables.map((t) => `<span class="badge bg-light text-dark border me-1 mb-1">Table ${escapeHtml(t.table_number)}</span>`).join("")
            : `<span class="small text-muted">No tables in this zone</span>`;

        const releaseBtn = hasCaptain
            ? `<button type="button" class="btn btn-outline-danger btn-sm release-zone-btn" data-zone-id="${zone.id}">Release Zone</button>`
            : "";

        return `
            <div class="col-md-6 col-lg-4">
                <div class="card sg-zone-card h-100 ${hasCaptain ? "sg-zone-claimed" : "sg-zone-free"}">
                    <div class="card-body d-flex flex-column">
                        <div class="d-flex justify-content-between align-items-start mb-3">
                            <h5 class="card-title fw-bold mb-0">${escapeHtml(zone.name)}</h5>
                            ${captainStatus}
                        </div>
                        <div class="mb-3">
                            <div class="small sg-muted text-uppercase fw-semibold" style="font-size:0.72rem;letter-spacing:0.05em;">Attending Captain</div>
                            ${captainLine}
                        </div>
                        <div class="mb-3 flex-grow-1">
                            <div class="small sg-muted text-uppercase fw-semibold mb-1" style="font-size:0.72rem;letter-spacing:0.05em;">Tables (${zone.tables.length})</div>
                            <div>${tablesHtml}</div>
                        </div>
                        ${releaseBtn ? `<div class="mt-auto">${releaseBtn}</div>` : ""}
                    </div>
                </div>
            </div>
        `;
    }).join("");
}

function renderZonesManager(zones, tables) {
    const zoneSelect = document.getElementById("bulk-target-zone");
    const prevZoneVal = zoneSelect.value;
    zoneSelect.innerHTML = `<option value="">— No Zone (Unassign) —</option>` +
        zones.map((z) => `<option value="${z.id}">${escapeHtml(z.name)}</option>`).join("");
    if (prevZoneVal && zones.some((z) => String(z.id) === String(prevZoneVal))) {
        zoneSelect.value = prevZoneVal;
    }

    const listEl = document.getElementById("zones-manage-list");
    if (zones.length === 0) {
        listEl.innerHTML = `<div class="text-muted small">No zones yet.</div>`;
    } else {
        listEl.innerHTML = zones.map((z) => `
            <div class="d-flex gap-2 align-items-center">
                <input type="text" class="form-control form-control-sm rename-zone-input" data-zone-id="${z.id}" value="${escapeHtml(z.name)}">
                <button type="button" class="btn btn-outline-primary btn-sm rename-zone-btn" data-zone-id="${z.id}">Save</button>
                <button type="button" class="btn btn-outline-danger btn-sm delete-zone-btn" data-zone-id="${z.id}">Delete</button>
            </div>
        `).join("");
    }

    // Keep only still-existing IDs selected
    const validIds = new Set(tables.map((t) => t.id));
    selectedTableIds = new Set([...selectedTableIds].filter((id) => validIds.has(id)));

    const zoneNameById = new Map(zones.map((z) => [z.id, z.name]));
    const grid = document.getElementById("tables-checkbox-grid");
    if (tables.length === 0) {
        grid.innerHTML = `<div class="col-12 text-muted small">No tables yet. Enter a number above and click "+ Add Tables".</div>`;
    } else {
        const sortedTables = [...tables].sort((a, b) =>
            a.table_number.localeCompare(b.table_number, undefined, { numeric: true })
        );
        grid.innerHTML = sortedTables.map((t) => {
            const checked = selectedTableIds.has(t.id) ? "checked" : "";
            const zoneLabel = t.zone_id && zoneNameById.has(t.zone_id)
                ? `<span class="badge bg-primary-subtle text-primary fs-6 ms-2">${escapeHtml(zoneNameById.get(t.zone_id))}</span>`
                : `<span class="badge bg-light text-muted border fs-6 ms-2">Unassigned</span>`;
            return `
                <div class="col-6">
                    <div class="sg-table-chip px-3 py-2 d-flex align-items-center justify-content-between h-100">
                        <div class="d-flex align-items-center gap-2">
                            <input class="form-check-input table-select-cb m-0" style="width: 1.25rem; height: 1.25rem;" type="checkbox" id="tb-cb-${t.id}" data-table-id="${t.id}" ${checked}>
                            <label class="form-check-label fs-5 fw-bold mb-0" for="tb-cb-${t.id}" style="cursor:pointer;">
                                ${escapeHtml(t.table_number)}${zoneLabel}
                            </label>
                        </div>
                        <button type="button" class="btn btn-link text-danger fs-5 p-0 ms-2 lh-1 text-decoration-none delete-table-btn" data-table-id="${t.id}" title="Delete table">&times;</button>
                    </div>
                </div>
            `;
        }).join("");
    }
}

document.getElementById("reset-calls-btn").addEventListener("click", async () => {
    if (!confirm("Reset the daily call counters on this dashboard to 0? Past requests will remain safely saved in Waiter Requests history.")) {
        return;
    }
    try {
        await admin.api.request("/api/admin/stats/reset", { method: "POST" });
        admin.showAlert("Daily call counters reset to 0.", "info");
        await loadZonesOverview();
    } catch (err) {
        if (!(await admin.handleAuthError(err))) admin.showAlert(err.message, "danger");
    }
});

document.getElementById("add-zone-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const name = document.getElementById("new-zone-name").value.trim();
    try {
        await admin.api.request("/api/zones", {
            method: "POST",
            body: JSON.stringify({ name }),
        });
        document.getElementById("new-zone-name").value = "";
        admin.showAlert(`Created zone '${name}'.`, "success");
        await loadZonesOverview();
    } catch (err) {
        if (!(await admin.handleAuthError(err))) admin.showAlert(err.message, "danger");
    }
});

document.getElementById("bulk-add-tables-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const count = Number(document.getElementById("bulk-table-count").value);
    try {
        const created = await admin.api.request("/api/tables/bulk", {
            method: "POST",
            body: JSON.stringify({ count, prefix: "T" }),
        });
        admin.showAlert(`Added ${created.length} table(s). Select them below to assign a zone.`, "success");
        await loadZonesOverview();
    } catch (err) {
        if (!(await admin.handleAuthError(err))) admin.showAlert(err.message, "danger");
    }
});

document.getElementById("select-all-tables-btn").addEventListener("click", () => {
    selectedTableIds = new Set(tablesCache.map((t) => t.id));
    renderZonesManager(zonesCache, tablesCache);
});

document.getElementById("clear-tables-btn").addEventListener("click", () => {
    selectedTableIds.clear();
    renderZonesManager(zonesCache, tablesCache);
});

document.getElementById("tables-checkbox-grid").addEventListener("change", (e) => {
    if (!e.target.classList.contains("table-select-cb")) return;
    const tableId = Number(e.target.dataset.tableId);
    if (e.target.checked) selectedTableIds.add(tableId);
    else selectedTableIds.delete(tableId);
});

document.getElementById("tables-checkbox-grid").addEventListener("click", async (e) => {
    if (!e.target.classList.contains("delete-table-btn")) return;
    const tableId = e.target.dataset.tableId;
    try {
        await admin.api.request(`/api/tables/${tableId}`, { method: "DELETE" });
        selectedTableIds.delete(Number(tableId));
        admin.showAlert("Table deleted.", "warning");
        await loadZonesOverview();
    } catch (err) {
        if (!(await admin.handleAuthError(err))) admin.showAlert(err.message, "danger");
    }
});

document.getElementById("bulk-assign-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (selectedTableIds.size === 0) {
        admin.showAlert("Select at least one table checkbox first.", "warning");
        return;
    }
    const zoneVal = document.getElementById("bulk-target-zone").value;
    try {
        const updated = await admin.api.request("/api/tables/bulk-assign", {
            method: "POST",
            body: JSON.stringify({
                table_ids: Array.from(selectedTableIds),
                zone_id: zoneVal ? Number(zoneVal) : null,
            }),
        });
        selectedTableIds.clear();
        admin.showAlert(`Assigned ${updated.length} table(s) to the selected zone.`, "success");
        await loadZonesOverview();
    } catch (err) {
        if (!(await admin.handleAuthError(err))) admin.showAlert(err.message, "danger");
    }
});

document.getElementById("zones-grid").addEventListener("click", async (e) => {
    if (!e.target.classList.contains("release-zone-btn")) return;
    const zoneId = e.target.dataset.zoneId;
    try {
        await admin.api.request(`/api/zones/${zoneId}/release`, { method: "POST" });
        admin.showAlert("Zone released and is now free to claim.", "info");
        await loadZonesOverview();
    } catch (err) {
        if (!(await admin.handleAuthError(err))) admin.showAlert(err.message, "danger");
    }
});

document.getElementById("zones-manage-list").addEventListener("click", async (e) => {
    const zoneId = e.target.dataset.zoneId;
    if (!zoneId) return;

    if (e.target.classList.contains("rename-zone-btn")) {
        const input = document.querySelector(`.rename-zone-input[data-zone-id="${zoneId}"]`);
        const name = input ? input.value.trim() : "";
        try {
            await admin.api.request(`/api/zones/${zoneId}`, {
                method: "PATCH",
                body: JSON.stringify({ name }),
            });
            admin.showAlert("Zone renamed.", "success");
            await loadZonesOverview();
        } catch (err) {
            if (!(await admin.handleAuthError(err))) admin.showAlert(err.message, "danger");
        }
    }

    if (e.target.classList.contains("delete-zone-btn")) {
        try {
            await admin.api.request(`/api/zones/${zoneId}`, { method: "DELETE" });
            admin.showAlert("Zone deleted (its tables are now unassigned).", "warning");
            await loadZonesOverview();
        } catch (err) {
            if (!(await admin.handleAuthError(err))) admin.showAlert(err.message, "danger");
        }
    }
});
