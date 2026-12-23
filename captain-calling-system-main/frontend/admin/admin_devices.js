const admin = initAdminPage({
    pageKey: "devices",
    pageTitle: "Devices",
    onReady: () => loadDevicesPage(),
    onRefresh: () => loadDevicesPage(),
});

async function loadDevicesPage() {
    try {
        const [settings, devices] = await Promise.all([
            admin.api.request("/api/security/settings"),
            admin.api.request("/api/security/devices"),
        ]);
        document.getElementById("net-require-device").checked = Boolean(settings.require_authorized_device);
        renderDevices(devices);
    } catch (err) {
        if (!(await admin.handleAuthError(err))) admin.showAlert(err.message, "danger");
    }
}

function renderDevices(devices) {
    const tbody = document.getElementById("devices-table-body");
    if (!devices || devices.length === 0) {
        tbody.innerHTML = `<tr><td colspan="5" class="text-center text-muted py-3">No authorized smartphones yet.</td></tr>`;
        return;
    }

    tbody.innerHTML = devices.map((d) => {
        const badge = d.is_active
            ? `<span class="badge bg-success">Authorized</span>`
            : `<span class="badge bg-secondary">Revoked</span>`;
        const action = d.is_active
            ? `<button class="btn btn-outline-danger btn-sm revoke-device-btn" data-device-id="${d.id}">Revoke</button>`
            : `—`;
        return `
            <tr>
                <td class="fw-semibold">${escapeHtml(d.device_name)}</td>
                <td class="small text-muted">${formatDateTime(d.authorized_at)}</td>
                <td class="small text-muted">${d.last_seen_at ? formatDateTime(d.last_seen_at) : "Never"}</td>
                <td>${badge}</td>
                <td>${action}</td>
            </tr>
        `;
    }).join("");
}

document.getElementById("device-rule-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
        await admin.api.request("/api/security/settings", {
            method: "PATCH",
            body: JSON.stringify({
                network_name: "Restaurant Wi-Fi",
                allowed_subnets: "",
                require_authorized_network: false,
                require_authorized_device: document.getElementById("net-require-device").checked,
            }),
        });
        admin.showAlert("Smartphone authorization setting saved.", "success");
    } catch (err) {
        if (!(await admin.handleAuthError(err))) admin.showAlert(err.message, "danger");
    }
});

document.getElementById("pairing-code-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const deviceName = document.getElementById("pair-device-name").value.trim();
    try {
        const res = await admin.api.request("/api/security/pairing-codes", {
            method: "POST",
            body: JSON.stringify({ device_name: deviceName, expires_minutes: 15 }),
        });
        document.getElementById("pair-device-name").value = "";
        document.getElementById("generated-code-value").textContent = res.code;
        document.getElementById("generated-code-expiry").textContent =
            `For "${res.device_name}" — expires at ${formatDateTime(res.expires_at)}`;
        document.getElementById("generated-code-box").classList.remove("d-none");
    } catch (err) {
        if (!(await admin.handleAuthError(err))) admin.showAlert(err.message, "danger");
    }
});

document.getElementById("devices-table-body").addEventListener("click", async (e) => {
    if (!e.target.classList.contains("revoke-device-btn")) return;
    const deviceId = e.target.dataset.deviceId;
    try {
        await admin.api.request(`/api/security/devices/${deviceId}`, { method: "DELETE" });
        admin.showAlert(`Revoked device #${deviceId}.`, "warning");
        await loadDevicesPage();
    } catch (err) {
        if (!(await admin.handleAuthError(err))) admin.showAlert(err.message, "danger");
    }
});
