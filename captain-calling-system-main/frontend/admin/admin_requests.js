let captainsCache = [];

const admin = initAdminPage({
    pageKey: "requests",
    pageTitle: "Waiter Requests",
    onReady: () => loadRequestsPage(),
    onRefresh: () => loadRequestsPage(),
    onWsEvent: (data) => {
        if (data.event === "waiter_request_updated" || data.event === "availability_updated") {
            loadRequestsPage();
        } else if (data.event === "waiter_request_escalated" && data.request) {
            admin.showAlert(
                `ESCALATED: Table ${data.request.table.table_number} (${formatRequestType(data.request.request_type)}) is unanswered!`,
                "danger"
            );
            loadRequestsPage();
        }
    },
});

async function loadRequestsPage() {
    try {
        const [captains, requests, retention] = await Promise.all([
            admin.api.request("/api/auth/waiters"),
            admin.api.request("/api/waiter-requests"),
            admin.api.request("/api/admin/retention"),
        ]);
        captainsCache = captains;
        renderRequests(requests);
        const retentionInput = document.getElementById("admin-retention-days");
        if (retentionInput && document.activeElement !== retentionInput) {
            retentionInput.value = retention.request_retention_days;
        }
    } catch (err) {
        if (!(await admin.handleAuthError(err))) admin.showAlert(err.message, "danger");
    }
}

function renderRequests(requests) {
    document.getElementById("requests-count").textContent = requests.length;
    const tbody = document.getElementById("requests-table-body");
    if (requests.length === 0) {
        tbody.innerHTML = `<tr><td colspan="5" class="text-center text-muted py-3">No table requests yet.</td></tr>`;
        return;
    }

    tbody.innerHTML = requests.map((req) => {
        const canModify = req.status === "pending" || req.status === "accepted";
        const options = captainsCache.map((c) => {
            const selected = req.assigned_waiter_id === c.id ? "selected" : "";
            return `<option value="${c.id}" ${selected}>${escapeHtml(c.full_name)}</option>`;
        }).join("");

        const assignCell = canModify
            ? `
                <div class="d-flex gap-1">
                    <select class="form-select form-select-sm assign-select" data-request-id="${req.id}">
                        <option value="">Unassigned</option>
                        ${options}
                    </select>
                    <button class="btn btn-outline-primary btn-sm assign-btn" data-request-id="${req.id}">Assign</button>
                </div>
            `
            : escapeHtml(req.assigned_waiter ? req.assigned_waiter.full_name : "—");

        const actionCell = canModify
            ? `<button class="btn btn-outline-danger btn-sm cancel-btn" data-request-id="${req.id}">Cancel</button>`
            : `<span class="small text-muted">${formatDateTime(req.updated_at)}</span>`;

        const isEscalated = req.status === "pending" && Boolean(req.escalated_at);
        const rowClass = isEscalated ? "table-danger" : "";
        const escalatedBadge = isEscalated
            ? ` <span class="badge bg-danger ms-1">ESCALATED</span>`
            : "";

        return `
            <tr class="${rowClass}">
                <td class="fw-semibold">Table ${escapeHtml(req.table.table_number)}</td>
                <td>
                    <div>${escapeHtml(formatRequestType(req.request_type))}${escalatedBadge}</div>
                    ${req.notes ? `<div class="small text-muted">${escapeHtml(req.notes)}</div>` : ""}
                </td>
                <td>${statusBadgeHtml(req.status)}</td>
                <td>${assignCell}</td>
                <td>${actionCell}</td>
            </tr>
        `;
    }).join("");
}

document.getElementById("admin-retention-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const days = Number(document.getElementById("admin-retention-days").value);
    try {
        const res = await admin.api.request("/api/admin/retention", {
            method: "PATCH",
            body: JSON.stringify({ request_retention_days: days }),
        });
        const purgedMsg = res.deleted_count > 0 ? ` Deleted ${res.deleted_count} expired request(s).` : "";
        admin.showAlert(`Auto-delete set to ${res.request_retention_days} day(s).${purgedMsg}`, "success");
        await loadRequestsPage();
    } catch (err) {
        if (!(await admin.handleAuthError(err))) admin.showAlert(err.message, "danger");
    }
});

document.getElementById("requests-table-body").addEventListener("click", async (e) => {
    if (e.target.classList.contains("assign-btn")) {
        const requestId = e.target.dataset.requestId;
        const select = document.querySelector(`.assign-select[data-request-id="${requestId}"]`);
        if (!select || !select.value) {
            admin.showAlert("Select a captain first.", "warning");
            return;
        }
        try {
            await admin.api.request(`/api/waiter-requests/${requestId}/assign`, {
                method: "PATCH",
                body: JSON.stringify({ waiter_id: Number(select.value) }),
            });
            admin.showAlert(`Request #${requestId} assigned.`, "success");
            await loadRequestsPage();
        } catch (err) {
            if (!(await admin.handleAuthError(err))) admin.showAlert(err.message, "danger");
        }
    }

    if (e.target.classList.contains("cancel-btn")) {
        const requestId = e.target.dataset.requestId;
        try {
            await admin.api.request(`/api/waiter-requests/${requestId}/cancel`, { method: "PATCH" });
            admin.showAlert(`Request #${requestId} cancelled.`, "secondary");
            await loadRequestsPage();
        } catch (err) {
            if (!(await admin.handleAuthError(err))) admin.showAlert(err.message, "danger");
        }
    }
});
