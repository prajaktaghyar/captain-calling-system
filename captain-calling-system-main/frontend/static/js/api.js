/**
 * Shared frontend helper for talking to the FastAPI backend.
 * Uses a separate localStorage key per portal (admin, waiter, pos, kitchen)
 * so you can test multiple roles side-by-side in separate browser tabs.
 */
function createApiClient(portalName) {
    const tokenKey = `rms_${portalName}_token`;
    const userKey = `rms_${portalName}_user`;

    function getToken() {
        return localStorage.getItem(tokenKey);
    }

    function getUser() {
        const raw = localStorage.getItem(userKey);
        if (!raw) return null;
        try {
            return JSON.parse(raw);
        } catch {
            return null;
        }
    }

    function setSession(token, user) {
        localStorage.setItem(tokenKey, token);
        localStorage.setItem(userKey, JSON.stringify(user));
    }

    function clearSession() {
        localStorage.removeItem(tokenKey);
        localStorage.removeItem(userKey);
    }

    async function request(path, options = {}) {
        const headers = { ...(options.headers || {}) };
        if (options.body && !headers["Content-Type"]) {
            headers["Content-Type"] = "application/json";
        }
        const token = getToken();
        if (token) {
            headers["Authorization"] = `Bearer ${token}`;
        }

        const response = await fetch(path, {
            ...options,
            headers,
        });

        let data = null;
        const contentType = response.headers.get("content-type") || "";
        if (contentType.includes("application/json")) {
            data = await response.json();
        }

        if (!response.ok) {
            const detail = extractErrorMessage(data, response.statusText);
            const error = new Error(detail);
            error.status = response.status;
            throw error;
        }

        return data;
    }

    function extractErrorMessage(data, fallback) {
        if (!data) return fallback || "Request failed.";
        if (typeof data.detail === "string") return data.detail;
        if (Array.isArray(data.detail) && data.detail.length > 0) {
            return data.detail.map((err) => err.msg).join(" ");
        }
        return fallback || "Request failed.";
    }

    return { getToken, getUser, setSession, clearSession, request };
}

function escapeHtml(value) {
    if (value === null || value === undefined) return "";
    return String(value)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#39;");
}

function formatDateTime(isoString) {
    if (!isoString) return "";
    const date = new Date(isoString);
    return date.toLocaleString([], {
        month: "short",
        day: "numeric",
        hour: "2-digit",
        minute: "2-digit",
    });
}

function formatRequestType(type) {
    return String(type || "")
        .replace(/_/g, " ")
        .replace(/\b\w/g, (char) => char.toUpperCase());
}

function statusBadgeHtml(status) {
    const map = {
        pending: "bg-warning text-dark",
        accepted: "bg-primary",
        completed: "bg-success",
        cancelled: "bg-secondary",
    };
    const cls = map[status] || "bg-secondary";
    return `<span class="badge ${cls} text-uppercase">${escapeHtml(status)}</span>`;
}

/**
 * Shared auto-reconnecting WebSocket client used by all four dashboards.
 * Returns a controller object with a close() method for clean logout.
 */
function connectEventsSocket(getToken, { onEvent, onStatus, onUnauthorized } = {}) {
    let socket = null;
    let reconnectTimer = null;
    let stopped = false;

    function setStatus(text, badgeClass) {
        if (onStatus) onStatus(text, badgeClass);
    }

    function connect() {
        if (stopped) return;
        const token = getToken();
        if (!token) {
            setStatus("Offline", "bg-secondary");
            return;
        }

        const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
        const wsUrl = `${protocol}//${window.location.host}/ws/events?token=${encodeURIComponent(token)}`;
        setStatus("Connecting...", "bg-secondary");

        socket = new WebSocket(wsUrl);

        socket.addEventListener("open", () => {
            setStatus("Live", "bg-success");
        });

        socket.addEventListener("message", (event) => {
            try {
                const data = JSON.parse(event.data);
                if (onEvent) onEvent(data);
            } catch {
                // Ignore malformed messages
            }
        });

        socket.addEventListener("close", (event) => {
            if (stopped || !getToken()) {
                setStatus("Offline", "bg-secondary");
                return;
            }
            if (event.code === 1008) {
                stopped = true;
                if (onUnauthorized) onUnauthorized();
                return;
            }
            setStatus("Reconnecting...", "bg-warning text-dark");
            reconnectTimer = setTimeout(connect, 3000);
        });

        socket.addEventListener("error", () => {
            setStatus("Disconnected", "bg-danger");
        });
    }

    function close() {
        stopped = true;
        if (reconnectTimer) {
            clearTimeout(reconnectTimer);
            reconnectTimer = null;
        }
        if (socket) {
            socket.close();
            socket = null;
        }
    }

    connect();
    return { close };
}

/* ============================================================================
 * Shared Light / Dark Theme Controller (remembered per device in localStorage)
 * ============================================================================ */
const SG_THEME_KEY = "rms_theme";
const SG_SUN_SVG = `<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/></svg>`;
const SG_MOON_SVG = `<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/></svg>`;

function getCurrentTheme() {
    return localStorage.getItem(SG_THEME_KEY) === "dark" ? "dark" : "light";
}

function updateThemeButtons() {
    const isDark = document.documentElement.classList.contains("sg-dark");
    document.querySelectorAll("[data-theme-toggle]").forEach((btn) => {
        btn.innerHTML = isDark ? SG_SUN_SVG : SG_MOON_SVG;
        btn.setAttribute("title", isDark ? "Switch to Light Mode" : "Switch to Dark Mode");
        btn.setAttribute("aria-label", isDark ? "Switch to Light Mode" : "Switch to Dark Mode");
    });
}

function applyTheme(theme) {
    const isDark = theme === "dark";
    document.documentElement.classList.toggle("sg-dark", isDark);
    localStorage.setItem(SG_THEME_KEY, isDark ? "dark" : "light");
    updateThemeButtons();
}

function toggleTheme() {
    applyTheme(getCurrentTheme() === "dark" ? "light" : "dark");
}

// Apply saved theme immediately on load
applyTheme(getCurrentTheme());

document.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-theme-toggle]");
    if (btn) toggleTheme();
});

document.addEventListener("DOMContentLoaded", updateThemeButtons);
