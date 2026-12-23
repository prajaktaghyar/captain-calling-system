let staffCache = [];
let editStaffModal = null;
let deleteStaffModal = null;
let resetPwModal = null;

const admin = initAdminPage({
    pageKey: "staff",
    pageTitle: "Staff & Availability",
    onReady: () => loadStaffPage(),
    onRefresh: () => loadStaffPage(),
    onWsEvent: (data) => {
        if (data.event === "availability_updated" || data.event === "zone_updated") {
            loadStaffPage();
        }
    },
});

async function loadStaffPage() {
    try {
        const [staff, workHours] = await Promise.all([
            admin.api.request("/api/auth/users"),
            admin.api.request("/api/admin/work-hours"),
        ]);
        renderStaff(staff, workHours);
    } catch (err) {
        if (!(await admin.handleAuthError(err))) admin.showAlert(err.message, "danger");
    }
}

function formatResponseTime(seconds) {
    if (seconds === null || seconds === undefined) return "—";
    const s = Math.round(Number(seconds));
    if (s < 60) return `${s}s`;
    const mins = Math.floor(s / 60);
    const rem = s % 60;
    return `${mins}m ${rem}s`;
}

function renderStaff(staffList, workHoursList = []) {
    staffCache = staffList;
    const currentAdmin = admin.getCurrentAdmin();
    const tbody = document.getElementById("staff-table-body");
    if (staffList.length === 0) {
        tbody.innerHTML = `<tr><td colspan="8" class="text-center text-muted py-3">No staff accounts found.</td></tr>`;
        return;
    }

    const hoursByUserId = new Map(workHoursList.map((row) => [row.user_id, row]));

    tbody.innerHTML = staffList.map((user) => {
        const hoursInfo = hoursByUserId.get(user.id);
        const totalHoursText = hoursInfo ? formatAdminHours(hoursInfo.today_total_seconds) : "00m 00s";
        const activeHoursText = hoursInfo ? formatAdminHours(hoursInfo.today_active_seconds) : "00m 00s";
        const breakText = hoursInfo ? formatAdminHours(hoursInfo.today_break_seconds) : "00m 00s";
        const breakCount = hoursInfo ? hoursInfo.break_count_today : 0;
        const avgRespText = hoursInfo ? formatResponseTime(hoursInfo.avg_response_seconds) : "—";
        const acceptedCount = hoursInfo ? (hoursInfo.accepted_count || 0) : 0;
        const onShiftTag = hoursInfo && hoursInfo.is_on_shift
            ? ` <span class="badge bg-info text-dark">On shift</span>`
            : "";
        const onBreakTag = hoursInfo && hoursInfo.is_on_break
            ? ` <span class="badge bg-warning text-dark">On break</span>`
            : "";
        const statusBadge = user.is_available
            ? `<span class="badge bg-success-subtle text-success border border-success-subtle">Online</span>`
            : `<span class="badge bg-warning-subtle text-warning-emphasis border border-warning-subtle">Offline</span>`;

        const deleteBtn = !currentAdmin || user.id !== currentAdmin.id
            ? `<button type="button" class="btn btn-outline-danger btn-sm delete-staff-btn" data-user-id="${user.id}">Delete</button>`
            : "";

        return `
            <tr>
                <td class="fw-semibold">${escapeHtml(user.username)}</td>
                <td>
                    <div>${escapeHtml(user.full_name)}</div>
                    <div class="small text-muted">${escapeHtml(user.email || "—")}</div>
                </td>
                <td><span class="badge bg-dark text-uppercase">${escapeHtml(user.role.name)}</span></td>
                <td>
                    <div class="fw-semibold">${totalHoursText}${onShiftTag}</div>
                    <div class="small text-muted">Active: ${activeHoursText}</div>
                </td>
                <td>
                    <div class="fw-semibold">${breakText}${onBreakTag}</div>
                    <div class="small text-muted">${breakCount} break${breakCount === 1 ? "" : "s"} today</div>
                </td>
                <td>
                    <div class="fw-semibold">${avgRespText}</div>
                    <div class="small text-muted">${acceptedCount} call${acceptedCount === 1 ? "" : "s"}</div>
                </td>
                <td>${statusBadge}</td>
                <td class="text-nowrap">
                    <button type="button" class="btn btn-outline-primary btn-sm edit-staff-btn me-1" data-user-id="${user.id}">Edit</button>
                    <button type="button" class="btn btn-outline-warning btn-sm reset-pw-btn me-1" data-user-id="${user.id}">Password</button>
                    ${deleteBtn}
                </td>
            </tr>
        `;
    }).join("");
}

document.getElementById("add-staff-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const payload = {
        username: document.getElementById("staff-username").value.trim(),
        full_name: document.getElementById("staff-full-name").value.trim(),
        email: document.getElementById("staff-email").value.trim() || null,
        role_name: document.getElementById("staff-role").value,
        password: document.getElementById("staff-password").value,
    };
    try {
        const created = await admin.api.request("/api/auth/users", {
            method: "POST",
            body: JSON.stringify(payload),
        });
        e.target.reset();
        const collapseEl = document.getElementById("add-staff-collapse");
        if (collapseEl && typeof bootstrap !== "undefined") {
            const inst = bootstrap.Collapse.getInstance(collapseEl);
            if (inst) inst.hide();
        }
        admin.showAlert(`Created ${created.role.name} account '${created.username}'.`, "success");
        await loadStaffPage();
    } catch (err) {
        if (!(await admin.handleAuthError(err))) admin.showAlert(err.message, "danger");
    }
});

document.getElementById("staff-table-body").addEventListener("click", (e) => {
    if (e.target.classList.contains("edit-staff-btn")) {
        const userId = Number(e.target.dataset.userId);
        const user = staffCache.find((u) => u.id === userId);
        if (!user) return;
        document.getElementById("edit-staff-id").value = user.id;
        document.getElementById("edit-staff-username").value = user.username;
        document.getElementById("edit-staff-full-name").value = user.full_name;
        const roleSelect = document.getElementById("edit-staff-role");
        roleSelect.value = user.role.name === "admin" ? "admin" : "captain";
        if (!editStaffModal) {
            editStaffModal = new bootstrap.Modal(document.getElementById("edit-staff-modal"));
        }
        editStaffModal.show();
    }

    if (e.target.classList.contains("delete-staff-btn")) {
        const userId = Number(e.target.dataset.userId);
        const user = staffCache.find((u) => u.id === userId);
        if (!user) return;
        document.getElementById("delete-staff-id").value = user.id;
        document.getElementById("delete-staff-label").textContent = `${user.full_name} (${user.username})`;
        document.getElementById("delete-admin-password").value = "";
        document.getElementById("delete-staff-error").classList.add("d-none");
        if (!deleteStaffModal) {
            deleteStaffModal = new bootstrap.Modal(document.getElementById("delete-staff-modal"));
        }
        deleteStaffModal.show();
    }

    if (e.target.classList.contains("reset-pw-btn")) {
        const userId = Number(e.target.dataset.userId);
        const user = staffCache.find((u) => u.id === userId);
        if (!user) return;
        document.getElementById("reset-pw-user-id").value = user.id;
        document.getElementById("reset-pw-label").textContent = `${user.full_name} (${user.username})`;
        document.getElementById("reset-pw-new").value = "";
        document.getElementById("reset-pw-admin").value = "";
        document.getElementById("reset-pw-error").classList.add("d-none");
        if (!resetPwModal) {
            resetPwModal = new bootstrap.Modal(document.getElementById("reset-pw-modal"));
        }
        resetPwModal.show();
    }
});

document.getElementById("edit-staff-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const userId = document.getElementById("edit-staff-id").value;
    try {
        const updated = await admin.api.request(`/api/auth/users/${userId}`, {
            method: "PATCH",
            body: JSON.stringify({
                full_name: document.getElementById("edit-staff-full-name").value.trim(),
                role_name: document.getElementById("edit-staff-role").value,
            }),
        });
        if (editStaffModal) editStaffModal.hide();
        admin.showAlert(`Updated '${updated.username}'.`, "success");
        await loadStaffPage();
    } catch (err) {
        if (!(await admin.handleAuthError(err))) admin.showAlert(err.message, "danger");
    }
});

document.getElementById("delete-staff-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const errorBox = document.getElementById("delete-staff-error");
    errorBox.classList.add("d-none");
    const userId = document.getElementById("delete-staff-id").value;
    const adminPassword = document.getElementById("delete-admin-password").value;
    try {
        const res = await admin.api.request(`/api/auth/users/${userId}/delete`, {
            method: "POST",
            body: JSON.stringify({ admin_password: adminPassword }),
        });
        if (deleteStaffModal) deleteStaffModal.hide();
        admin.showAlert(`Deleted staff account '${res.username}'.`, "warning");
        await loadStaffPage();
    } catch (err) {
        errorBox.textContent = err.message || "Incorrect admin password.";
        errorBox.classList.remove("d-none");
    }
});

document.getElementById("reset-pw-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const errorBox = document.getElementById("reset-pw-error");
    errorBox.classList.add("d-none");
    const userId = document.getElementById("reset-pw-user-id").value;
    const newPassword = document.getElementById("reset-pw-new").value;
    const adminPassword = document.getElementById("reset-pw-admin").value;
    try {
        const res = await admin.api.request(`/api/auth/users/${userId}/reset-password`, {
            method: "POST",
            body: JSON.stringify({ admin_password: adminPassword, new_password: newPassword }),
        });
        if (resetPwModal) resetPwModal.hide();
        admin.showAlert(`Password updated for '${res.username}'.`, "success");
    } catch (err) {
        errorBox.textContent = err.message || "Failed to reset password.";
        errorBox.classList.remove("d-none");
    }
});
