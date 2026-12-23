let tdDevicesCache = [];
let tdTablesCache = [];
let tdHighlightedUids = new Map(); // uid -> timeoutId

const admin = initAdminPage({
    pageKey: "table_devices",
    pageTitle: "Table Devices",
    onReady: () => loadTableDevicesPage(),
    onRefresh: () => loadTableDevicesPage(),
    onWsEvent: (data) => {
        if (data.event === "table_device_updated") {
            if (data.action === "button_pressed" && data.device_uid) {
                highlightPressedDevice(data.device_uid);
                admin.showAlert(
                    `Button pressed on device ${data.device_uid} (${formatRequestType(data.request_type)}). Ready to assign!`,
                    "info"
                );
            } else if (data.action === "discovered" && data.device_uid) {
                admin.showAlert(`New ESP32 device discovered: ${data.device_uid}`, "success");
            }
            loadTableDevicesPage();
        }
    },
});

function highlightPressedDevice(uid) {
    const existing = tdHighlightedUids.get(uid);
    if (existing) clearTimeout(existing);
    const timer = setTimeout(() => {
        tdHighlightedUids.delete(uid);
        renderTableDevices();
    }, 20000);
    tdHighlightedUids.set(uid, timer);
}

async function loadTableDevicesPage() {
    try {
        const [devices, tables] = await Promise.all([
            admin.api.request("/api/devices/admin"),
            admin.api.request("/api/tables"),
        ]);
        tdDevicesCache = Array.isArray(devices) ? devices : [];
        tdTablesCache = Array.isArray(tables) ? tables.filter((t) => t.is_active) : [];

        renderManualTableSelect();
        renderStats();
        renderTableDevices();
    } catch (err) {
        if (!(await admin.handleAuthError(err))) {
            admin.showAlert(err.message, "danger");
        }
    }
}

function renderManualTableSelect() {
    const select = document.getElementById("manual-device-table");
    const current = select.value;
    const options = tdTablesCache
        .map((t) => {
            const zoneText = t.zone_name ? ` (${escapeHtml(t.zone_name)})` : "";
            return `<option value="${t.id}">${escapeHtml(t.table_number)}${zoneText}</option>`;
        })
        .join("");
    select.innerHTML = `<option value="">— Unassigned —</option>${options}`;
    select.value = current;
}

function renderStats() {
    const total = tdDevicesCache.length;
    const online = tdDevicesCache.filter((d) => d.is_online).length;
    const assigned = tdDevicesCache.filter((d) => d.table_id !== null).length;
    const unassigned = total - assigned;

    document.getElementById("td-stat-total").textContent = String(total);
    document.getElementById("td-stat-online").textContent = String(online);
    document.getElementById("td-stat-assigned").textContent = String(assigned);
    document.getElementById("td-stat-unassigned").textContent = String(unassigned);
}

function buildTableOptions(selectedTableId) {
    const opts = tdTablesCache.map((t) => {
        const selected = t.id === selectedTableId ? "selected" : "";
        const zoneText = t.zone_name ? ` (${escapeHtml(t.zone_name)})` : "";
        return `<option value="${t.id}" ${selected}>${escapeHtml(t.table_number)}${zoneText}</option>`;
    });
    const noneSelected = selectedTableId === null ? "selected" : "";
    return `<option value="" ${noneSelected}>— Unassigned —</option>${opts.join("")}`;
}

function renderTableDevices() {
    const container = document.getElementById("table-devices-list");
    if (tdDevicesCache.length === 0) {
        container.innerHTML = `
            <div class="text-center sg-muted py-4">
                No ESP32 table devices detected yet.<br>
                <span class="small">Power on an ESP32 board on the same Wi-Fi, or click <strong>+ Add Device Manually</strong> above.</span>
            </div>
        `;
        return;
    }

    container.innerHTML = tdDevicesCache.map((d) => {
        const isHighlighted = tdHighlightedUids.has(d.device_uid);
        const onlineBadge = d.is_online
            ? `<span class="badge bg-success">Online</span>`
            : `<span class="badge bg-secondary">Offline</span>`;
        const assignBadge = d.table_number
            ? `<span class="badge bg-primary">Table ${escapeHtml(d.table_number)}</span>`
            : `<span class="badge bg-warning text-dark">Needs Table</span>`;
        const pressedBadge = isHighlighted
            ? `<span class="badge bg-danger sg-pulse">Just pressed!</span>`
            : "";

        const borderClass = isHighlighted
            ? "border-danger border-2 shadow-sm"
            : d.table_id === null
                ? "border-warning border-2"
                : "";

        const lastSeenText = d.last_seen_at ? formatDateTime(d.last_seen_at) : "Never connected";
        const lastBtnText = d.last_button_at
            ? `Last button: ${escapeHtml(formatRequestType(d.last_button_type || "press"))} (${formatDateTime(d.last_button_at)})`
            : "No button press yet";

        const fwText = d.firmware_version ? ` · v${escapeHtml(d.firmware_version)}` : "";

        return `
            <div class="card ${borderClass} sg-lift" data-device-row="${d.id}">
                <div class="card-body">
                    <div class="d-flex justify-content-between align-items-start flex-wrap gap-2 mb-3">
                        <div>
                            <div class="d-flex align-items-center flex-wrap gap-2">
                                <span class="font-monospace fw-bold fs-6">${escapeHtml(d.device_uid)}</span>
                                ${onlineBadge}
                                ${assignBadge}
                                ${pressedBadge}
                            </div>
                            <div class="small sg-muted mt-1">
                                Last seen: ${lastSeenText}${fwText} &middot; ${lastBtnText}
                            </div>
                        </div>
                        <button type="button" class="btn btn-outline-danger btn-sm td-delete-btn" data-device-id="${d.id}" data-device-uid="${escapeHtml(d.device_uid)}">
                            Remove
                        </button>
                    </div>

                    <div class="row g-2 align-items-end">
                        <div class="col-md-4">
                            <label class="form-label small fw-semibold mb-1">Label (Optional)</label>
                            <input type="text" class="form-control form-control-sm td-label-input" data-device-id="${d.id}" value="${escapeHtml(d.label || "")}" placeholder="e.g. Patio Box" maxlength="100">
                        </div>
                        <div class="col-md-5">
                            <label class="form-label small fw-semibold mb-1">Assigned Table</label>
                            <select class="form-select form-select-sm td-table-select" data-device-id="${d.id}">
                                ${buildTableOptions(d.table_id)}
                            </select>
                        </div>
                        <div class="col-md-3">
                            <button type="button" class="btn btn-dark btn-sm w-100 td-save-btn" data-device-id="${d.id}">
                                Save / Assign
                            </button>
                        </div>
                    </div>
                </div>
            </div>
        `;
    }).join("");
}

document.getElementById("manual-device-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const uid = document.getElementById("manual-device-uid").value.trim().toUpperCase();
    const label = document.getElementById("manual-device-label").value.trim();
    const tableVal = document.getElementById("manual-device-table").value;

    const payload = {
        device_uid: uid,
        label: label || null,
        table_id: tableVal ? Number(tableVal) : null,
    };

    try {
        await admin.api.request("/api/devices/admin", {
            method: "POST",
            body: JSON.stringify(payload),
        });
        e.target.reset();
        const collapseEl = document.getElementById("add-device-collapse");
        if (collapseEl && typeof bootstrap !== "undefined") {
            const inst = bootstrap.Collapse.getInstance(collapseEl);
            if (inst) inst.hide();
        }
        admin.showAlert(`Added ESP32 device ${uid}.`, "success");
        await loadTableDevicesPage();
    } catch (err) {
        if (!(await admin.handleAuthError(err))) {
            admin.showAlert(err.message, "danger");
        }
    }
});

document.getElementById("table-devices-list").addEventListener("click", async (e) => {
    const saveBtn = e.target.closest(".td-save-btn");
    if (saveBtn) {
        const deviceId = Number(saveBtn.dataset.deviceId);
        const row = saveBtn.closest(`[data-device-row="${deviceId}"]`);
        const label = row.querySelector(".td-label-input").value.trim();
        const tableVal = row.querySelector(".td-table-select").value;
        const payload = {
            label: label || null,
            table_id: tableVal ? Number(tableVal) : null,
        };
        try {
            const updated = await admin.api.request(`/api/devices/admin/${deviceId}`, {
                method: "PATCH",
                body: JSON.stringify(payload),
            });
            const msg = updated.table_number
                ? `Device ${updated.device_uid} assigned to Table ${updated.table_number}.`
                : `Device ${updated.device_uid} unassigned.`;
            admin.showAlert(msg, "success");
            await loadTableDevicesPage();
        } catch (err) {
            if (!(await admin.handleAuthError(err))) {
                admin.showAlert(err.message, "danger");
            }
        }
        return;
    }

    const delBtn = e.target.closest(".td-delete-btn");
    if (delBtn) {
        const deviceId = Number(delBtn.dataset.deviceId);
        const uid = delBtn.dataset.deviceUid;
        if (!window.confirm(`Remove device ${uid}? It can re-appear automatically if powered on again.`)) {
            return;
        }
        try {
            await admin.api.request(`/api/devices/admin/${deviceId}`, {
                method: "DELETE",
            });
            admin.showAlert(`Removed device ${uid}.`, "warning");
            await loadTableDevicesPage();
        } catch (err) {
            if (!(await admin.handleAuthError(err))) {
                admin.showAlert(err.message, "danger");
            }
        }
    }
});

// Keep online/offline badges accurate even without pressing refresh
setInterval(() => {
    if (!document.hidden && admin.api.getToken()) {
        loadTableDevicesPage();
    }
}, 20000);
