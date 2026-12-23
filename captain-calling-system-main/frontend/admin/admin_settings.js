const admin = initAdminPage({
    pageKey: "settings",
    pageTitle: "Settings",
    onReady: () => loadSettingsPage(),
    onRefresh: () => loadSettingsPage(),
});

async function loadSettingsPage() {
    try {
        const data = await admin.api.request("/api/admin/settings");
        document.getElementById("setting-restaurant-name").value = data.restaurant_name || "";
        document.getElementById("setting-auto-release-logout").checked = Boolean(data.auto_release_zone_on_logout);
        document.getElementById("setting-escalation-seconds").value = data.escalation_seconds ?? 60;
        document.getElementById("setting-break-release-minutes").value = data.auto_release_break_minutes ?? 15;
    } catch (err) {
        if (!(await admin.handleAuthError(err))) admin.showAlert(err.message, "danger");
    }
}

document.getElementById("app-settings-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const payload = {
        restaurant_name: document.getElementById("setting-restaurant-name").value.trim(),
        auto_release_zone_on_logout: document.getElementById("setting-auto-release-logout").checked,
        escalation_seconds: Number(document.getElementById("setting-escalation-seconds").value),
        auto_release_break_minutes: Number(document.getElementById("setting-break-release-minutes").value),
    };
    try {
        const updated = await admin.api.request("/api/admin/settings", {
            method: "PATCH",
            body: JSON.stringify(payload),
        });
        admin.showAlert("Settings saved!", "success");
        const brandEl = document.getElementById("admin-brand-label");
        if (brandEl) brandEl.textContent = updated.restaurant_name;
        const loginTitle = document.getElementById("admin-login-brand");
        if (loginTitle) loginTitle.textContent = updated.restaurant_name;
    } catch (err) {
        if (!(await admin.handleAuthError(err))) admin.showAlert(err.message, "danger");
    }
});

async function downloadCsv(url, filename) {
    try {
        const token = admin.api.getToken();
        const res = await fetch(url, {
            headers: token ? { Authorization: `Bearer ${token}` } : {},
        });
        if (!res.ok) {
            if (res.status === 401) {
                await admin.handleAuthError({ status: 401 });
                return;
            }
            throw new Error(`Export failed (${res.status})`);
        }
        const blob = await res.blob();
        const link = document.createElement("a");
        link.href = URL.createObjectURL(blob);
        link.download = filename;
        document.body.appendChild(link);
        link.click();
        link.remove();
        URL.revokeObjectURL(link.href);
        admin.showAlert(`Downloaded ${filename}.`, "success");
    } catch (err) {
        admin.showAlert(err.message, "danger");
    }
}

document.getElementById("export-attendance-btn").addEventListener("click", () => {
    downloadCsv("/api/admin/export/attendance.csv", "attendance.csv");
});

document.getElementById("export-requests-btn").addEventListener("click", () => {
    downloadCsv("/api/admin/export/requests.csv", "table_requests.csv");
});
