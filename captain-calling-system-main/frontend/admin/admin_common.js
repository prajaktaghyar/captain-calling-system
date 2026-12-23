/**
 * Shared Fresh Mint shell for all Admin webpages:
 *   - /admin/ (Zones & Overview)
 *   - /admin/staff.html (Staff & Availability)
 *   - /admin/requests.html (Waiter Requests)
 *   - /admin/devices.html (One-Time Smartphone Authorization)
 *   - /admin/settings.html (Settings & CSV Exports)
 */
const adminApi = createApiClient("admin");

const SG_SPARK_ICON = `
<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
    <path d="M12 3l1.9 5.8L20 11l-6.1 2.2L12 19l-1.9-5.8L4 11l6.1-2.2L12 3z"/>
</svg>`;

function formatAdminHours(totalSeconds) {
    const safe = Math.max(0, Math.floor(totalSeconds || 0));
    const hrs = Math.floor(safe / 3600);
    const mins = Math.floor((safe % 3600) / 60);
    const secs = safe % 60;
    if (hrs > 0) return `${String(hrs).padStart(2, "0")}h ${String(mins).padStart(2, "0")}m`;
    return `${String(mins).padStart(2, "0")}m ${String(secs).padStart(2, "0")}s`;
}

function initAdminPage({ pageKey, pageTitle, onReady, onWsEvent, onRefresh }) {
    const mount = document.getElementById("admin-shell-mount");
    const pageContent = document.getElementById("admin-page-content");
    let wsClient = null;
    let currentAdmin = null;

    const navItem = (key, href, label) => {
        const active = key === pageKey ? "btn-dark active" : "btn-outline-dark";
        return `<a href="${href}" class="btn ${active} text-start w-100 d-flex justify-content-between align-items-center"><span>${label}</span><span class="small opacity-50">&#8599;</span></a>`;
    };

    mount.innerHTML = `
        <!-- Login View -->
        <div id="admin-login-view" class="container sg-enter">
            <style>
                #admin-login-view .login-card { overflow: hidden; text-align: center; }
                #admin-login-view .awning { height: 3rem; background: repeating-linear-gradient(90deg, #0b7a3e 0 2.5rem, #f7f3e8 2.5rem 5rem); -webkit-mask: radial-gradient(1.25rem at 50% 0, #000 98%, #0000) 0 100% / 2.5rem 1.25rem repeat-x, linear-gradient(#000 0 0) top / 100% calc(100% - 1.25rem) no-repeat; mask: radial-gradient(1.25rem at 50% 0, #000 98%, #0000) 0 100% / 2.5rem 1.25rem repeat-x, linear-gradient(#000 0 0) top / 100% calc(100% - 1.25rem) no-repeat; }
                #admin-login-view .d-flex.gap-3 { flex-direction: column; }
                #admin-login-view h4 { font-family: Georgia, "Times New Roman", serif; font-size: 1.85rem; }
                #admin-login-view .form-label { display: block; text-align: left; }
                #admin-login-view .btn-dark { background: #0b7a3e !important; border-color: #0b7a3e !important; color: #fff !important; }
            </style>
            <div class="card shadow-sm login-card">
                <div class="awning" aria-hidden="true"></div>
                <div class="card-body p-4 p-md-5">
                    <div class="d-flex align-items-center gap-3 mb-4">
                        <span class="sg-logo-mark" aria-hidden="true">${SG_SPARK_ICON}</span>
                        <div>
                            <h4 class="fw-bold mb-0" id="admin-login-brand">Admin Dashboard</h4>
                            <p class="sg-muted small mb-0">Sign in with your administrator account.</p>
                        </div>
                    </div>
                    <div id="admin-login-error" class="alert alert-danger d-none" role="alert"></div>
                    <form id="admin-login-form">
                        <div class="mb-3">
                            <label for="admin-login-username" class="form-label small fw-semibold">Username</label>
                            <input type="text" id="admin-login-username" class="form-control" required autocomplete="username">
                        </div>
                        <div class="mb-4">
                            <label for="admin-login-password" class="form-label small fw-semibold">Password</label>
                            <input type="password" id="admin-login-password" class="form-control" required autocomplete="current-password">
                        </div>
                        <button type="submit" class="btn btn-dark btn-lg w-100">Sign In</button>
                    </form>
                    <div class="text-center mt-3">
                        <a href="/" class="small sg-muted text-decoration-none">&larr; Back to Main Portal</a>
                    </div>
                </div>
            </div>
        </div>

        <!-- Floating Pill Navbar + Right-Side Collapsible Menu -->
        <div id="admin-chrome" class="d-none">
            <nav class="navbar sg-navbar">
                <a href="/admin/" class="navbar-brand">
                    <span class="sg-logo-mark sg-logo-mark-sm" aria-hidden="true">${SG_SPARK_ICON}</span>
                    <span id="admin-brand-label">Waiter Calling System</span>
                    <span class="sg-navbar-sub d-none d-sm-inline">/ ${escapeHtml(pageTitle)}</span>
                </a>
                <div class="d-flex align-items-center gap-2">
                    <span id="ws-status-badge" class="badge bg-secondary">Connecting...</span>
                    <button type="button" class="sg-icon-btn" data-theme-toggle aria-label="Toggle dark mode"></button>
                    <button class="sg-icon-btn" type="button" data-bs-toggle="offcanvas" data-bs-target="#admin-menu" aria-controls="admin-menu" aria-label="Open menu">
                        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round">
                            <line x1="4" y1="7" x2="20" y2="7"/>
                            <line x1="4" y1="12" x2="20" y2="12"/>
                            <line x1="4" y1="17" x2="20" y2="17"/>
                        </svg>
                    </button>
                </div>
            </nav>

            <div class="offcanvas offcanvas-end" tabindex="-1" id="admin-menu" aria-labelledby="admin-menu-label" style="--bs-offcanvas-width: 310px;">
                <div class="offcanvas-header">
                    <div class="d-flex align-items-center gap-2">
                        <span class="sg-logo-mark sg-logo-mark-sm" aria-hidden="true">${SG_SPARK_ICON}</span>
                        <div>
                            <h5 class="offcanvas-title fw-bold mb-0" id="admin-menu-label">Admin Menu</h5>
                            <div class="small text-white-50">Signed in as <strong class="text-white" id="admin-menu-user"></strong></div>
                        </div>
                    </div>
                    <button type="button" class="btn-close btn-close-white" data-bs-dismiss="offcanvas" aria-label="Close"></button>
                </div>
                <div class="offcanvas-body d-flex flex-column gap-2 p-3">
                    ${navItem("zones", "/admin/", "Zones & Overview")}
                    ${navItem("staff", "/admin/staff.html", "Staff & Availability")}
                    ${navItem("requests", "/admin/requests.html", "Waiter Requests")}
                    ${navItem("table_devices", "/admin/table_devices.html", "Table Devices (ESP32)")}
                    ${navItem("devices", "/admin/devices.html", "Captain Phones")}
                    ${navItem("settings", "/admin/settings.html", "Settings")}

                    <hr class="my-2 opacity-25">

                    <a href="/" class="btn btn-outline-dark text-start w-100 d-flex justify-content-between align-items-center"><span>Main Portal</span><span class="small opacity-50">&#8599;</span></a>
                    <button type="button" id="admin-refresh-btn" class="btn btn-outline-primary w-100" data-bs-dismiss="offcanvas">Refresh Data</button>

                    <div class="mt-auto pt-3 border-top">
                        <button type="button" id="admin-logout-btn" class="btn btn-danger w-100 fw-semibold">Logout</button>
                    </div>
                </div>
            </div>

            <div class="container pb-2" style="max-width: 1200px;">
                <div id="admin-alert" class="alert d-none" role="alert"></div>
            </div>
        </div>
    `;

    const loginView = document.getElementById("admin-login-view");
    const chrome = document.getElementById("admin-chrome");
    const loginError = document.getElementById("admin-login-error");
    const alertBox = document.getElementById("admin-alert");
    const wsBadge = document.getElementById("ws-status-badge");

    function showAlert(message, type = "success") {
        alertBox.textContent = message;
        alertBox.className = `alert alert-${type}`;
        setTimeout(() => alertBox.classList.add("d-none"), 4500);
    }

    function showLoginError(message) {
        loginError.textContent = message;
        loginError.classList.remove("d-none");
    }

    function showLogin() {
        if (wsClient) {
            wsClient.close();
            wsClient = null;
        }
        currentAdmin = null;
        chrome.classList.add("d-none");
        pageContent.classList.add("d-none");
        loginView.classList.remove("d-none");
    }

    function showApp(user) {
        currentAdmin = user;
        document.getElementById("admin-menu-user").textContent = `${user.full_name} (${user.username})`;
        loginView.classList.add("d-none");
        chrome.classList.remove("d-none");
        pageContent.classList.remove("d-none");
        pageContent.classList.add("sg-enter");

        if (onReady) onReady(user);

        if (wsClient) wsClient.close();
        wsClient = connectEventsSocket(() => adminApi.getToken(), {
            onStatus: (text, cls) => {
                wsBadge.textContent = text;
                wsBadge.className = `badge ${cls}`;
            },
            onUnauthorized: () => {
                adminApi.clearSession();
                showLogin();
                showLoginError("Your session expired. Please sign in again.");
            },
            onEvent: (data) => {
                if (onWsEvent) onWsEvent(data);
            },
        });
    }

    async function handleAuthError(err) {
        if (err.status === 401) {
            adminApi.clearSession();
            showLogin();
            showLoginError("Your session expired. Please sign in again.");
            return true;
        }
        return false;
    }

    document.getElementById("admin-login-form").addEventListener("submit", async (e) => {
        e.preventDefault();
        loginError.classList.add("d-none");
        const username = document.getElementById("admin-login-username").value.trim();
        const password = document.getElementById("admin-login-password").value;
        try {
            const data = await adminApi.request("/api/auth/login", {
                method: "POST",
                body: JSON.stringify({ username, password }),
            });
            if (data.user.role.name !== "admin") {
                showLoginError("This portal is for administrators only.");
                return;
            }
            adminApi.setSession(data.access_token, data.user);
            e.target.reset();
            showApp(data.user);
        } catch (err) {
            showLoginError(err.message);
        }
    });

    document.getElementById("admin-refresh-btn").addEventListener("click", () => {
        if (onRefresh) onRefresh();
    });

    document.getElementById("admin-logout-btn").addEventListener("click", async () => {
        const menuEl = document.getElementById("admin-menu");
        if (menuEl && typeof bootstrap !== "undefined") {
            const drawer = bootstrap.Offcanvas.getInstance(menuEl);
            if (drawer) drawer.hide();
        }
        try {
            await adminApi.request("/api/auth/logout", { method: "POST" });
        } catch {
            // Ignore if token expired
        }
        adminApi.clearSession();
        showLogin();
    });

    // Sync Sun/Moon icon right after injecting navbar shell
    if (typeof updateThemeButtons === "function") updateThemeButtons();

    // Load public restaurant name branding on every Admin page
    fetch("/api/public/branding")
        .then((res) => (res.ok ? res.json() : null))
        .then((data) => {
            if (!data || !data.restaurant_name) return;
            const navBrand = document.getElementById("admin-brand-label");
            if (navBrand) navBrand.textContent = data.restaurant_name;
            const loginBrand = document.getElementById("admin-login-brand");
            if (loginBrand) loginBrand.textContent = data.restaurant_name;
        })
        .catch(() => {});

    (async function boot() {
        if (!adminApi.getToken()) {
            showLogin();
            return;
        }
        try {
            const user = await adminApi.request("/api/auth/me");
            if (user.role.name !== "admin") {
                adminApi.clearSession();
                showLogin();
                return;
            }
            showApp(user);
        } catch {
            adminApi.clearSession();
            showLogin();
        }
    })();

    return {
        api: adminApi,
        showAlert,
        handleAuthError,
        getCurrentAdmin: () => currentAdmin,
    };
}