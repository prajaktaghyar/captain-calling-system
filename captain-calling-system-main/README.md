# Waiter Calling System — Version 1

A focused, offline-ready **Waiter Calling System** built with **FastAPI**, **PostgreSQL**, **SQLAlchemy**, **WebSockets**, **Bootstrap 5** (bundled locally), and **ESP32** physical table-calling buttons.

Designed to run locally on a Windows 11 laptop over your restaurant's Wi-Fi — no internet connection required during operation.

## Applications

| Application | URL | Allowed Roles |
| ----------- | --- | ------------- |
| Home Portal | `http://localhost:8000/` | All (portal launcher) |
| Admin Dashboard (Zones & Overview) | `http://localhost:8000/admin/` | `admin` |
| Admin — Staff & Availability | `http://localhost:8000/admin/staff.html` | `admin` |
| Admin — Waiter Requests | `http://localhost:8000/admin/requests.html` | `admin` |
| Admin — Devices (One-Time Code) | `http://localhost:8000/admin/devices.html` | `admin` |
| Captain Dashboard (FCFS Zones) | `http://localhost:8000/captain/` | `captain` |
| Swagger API Docs | `http://localhost:8000/docs` | Public docs (JWT required for protected routes) |
| Health Check | `http://localhost:8000/api/health` | Public |

## Project Structure

```text
waiter calling system/
├── backend/
│   ├── main.py              # FastAPI app, routes, WebSockets, static mounts
│   ├── config.py            # Environment variable settings (.env)
│   ├── database.py          # SQLAlchemy engine & session helper
│   ├── seed.py              # Creates roles (admin/waiter/captain), tables, initial admin
│   ├── models/              # Role, User, RestaurantTable, WaiterRequest
│   ├── schemas/             # Pydantic validation schemas
│   ├── services/            # Security, auth/RBAC, waiter requests, WebSockets
│   └── routes/              # REST API routes, /api/devices/*, /ws/events
├── frontend/
│   ├── index.html           # Home Portal launcher (Admin & Waiter)
│   ├── admin/               # Admin Dashboard (Staff, Requests, Stats)
│   ├── waiter/              # Waiter Dashboard (Assigned/Open calls, Availability)
│   └── static/              # Local offline Bootstrap 5, shared CSS & api.js
├── esp32/
│   ├── waiter_caller/       # Arduino IDE sketch + secrets.example.h
│   └── README.md            # Wiring table & flashing guide
├── tests/                   # Automated pytest suites
├── requirements.txt
├── pytest.ini
├── .env.example
└── README.md
```

## Windows 11 Setup Instructions

### 1. Create and Activate a Virtual Environment

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

### 2. Install Dependencies

```powershell
pip install -r requirements.txt
```

### 3. Configure PostgreSQL

1. Ensure `postgresql-x64-19` is running in `services.msc`.
2. Create the database:
   ```powershell
   & "C:\Program Files\PostgreSQL\19\bin\psql.exe" -U postgres -c "CREATE DATABASE restaurant_db;"
   ```

### 4. Configure `.env`

```powershell
Copy-Item .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Fill in `DATABASE_URL`, `SECRET_KEY`, `INITIAL_ADMIN_PASSWORD`, and `DEVICE_API_KEY` in `.env`. Never commit `.env` to Git.

### 5. Seed the Database (first time only)

```powershell
.\venv\Scripts\python.exe -m backend.seed
```

### 6. Start the Server

```powershell
.\venv\Scripts\uvicorn.exe backend.main:app --reload --host 0.0.0.0 --port 8000
```

Open `http://localhost:8000/` in your browser.

## Running on Your Local Restaurant Wi-Fi (Phones / Tablets / ESP32)

1. **Find your laptop's IPv4 address:**
   ```powershell
   ipconfig
   ```
2. **Allow port 8000 through Windows Firewall** (run PowerShell as **Administrator** once):
   ```powershell
   New-NetFirewallRule -DisplayName "Restaurant Management System (Port 8000)" -Direction Inbound -Protocol TCP -LocalPort 8000 -Action Allow -Profile Private
   ```
   *(If your hotspot/Wi-Fi is marked Public in Windows Settings, either switch it to Private or use `-Profile Any` on a trusted hotspot.)*
3. **Open on any smartphone/tablet on the same Wi-Fi:** `http://<YOUR-IP>:8000/` and tap **Admin** or **Waiter**.
4. **Flash your ESP32 table devices:** see [esp32/README.md](esp32/README.md).

## API & WebSocket Summary

| Method | Endpoint | Access | Purpose |
| ------ | -------- | ------ | ------- |
| `GET` | `/api/health` | Public | Verify server and PostgreSQL connection |
| `GET` | `/api/info` | Public | API version and dashboard URLs |
| `POST` | `/api/auth/login` | Public | JSON login returning JWT |
| `POST` | `/api/auth/token` | Public | OAuth2 form login for Swagger UI |
| `GET` | `/api/auth/me` | Authenticated | Current user profile and role |
| `PATCH` | `/api/auth/me/availability` | Authenticated | Update availability (`availability_updated` WS event) |
| `GET` | `/api/auth/roles` | Authenticated | List roles |
| `GET` | `/api/auth/waiters` | Admin/Captain | List active waiters and availability |
| `POST` | `/api/auth/users` | Admin | Create staff account (`waiter` / `captain`) |
| `GET` | `/api/auth/users` | Admin | List all staff accounts |
| `GET` | `/api/tables` | Authenticated | List active restaurant tables |
| `GET` | `/api/waiter-requests` | Admin/Captain/Waiter | List waiter requests (role-scoped) |
| `POST` | `/api/waiter-requests` | Admin/Captain/Waiter | Create request (`waiter_request_updated` WS) |
| `PATCH` | `/api/waiter-requests/{id}/assign` | Admin/Captain | Assign request (`waiter_request_updated` WS) |
| `PATCH` | `/api/waiter-requests/{id}/accept` | Admin/Captain/Waiter | Accept request (`waiter_request_updated` WS) |
| `PATCH` | `/api/waiter-requests/{id}/complete` | Admin/Captain/Waiter | Complete request (`waiter_request_updated` WS) |
| `PATCH` | `/api/waiter-requests/{id}/cancel` | Admin/Captain | Cancel request (`waiter_request_updated` WS) |
| `POST` | `/api/devices/call` | `X-Device-Key` | ESP32 button press call (`waiter_request_updated` WS) |
| `GET` | `/api/devices/tables/{table_number}/status` | `X-Device-Key` | Latest request status for ESP32 LED/vibration feedback |
| `GET` | `/api/admin/stats` | Admin | Waiter-call, staff & table stats |
| `WS` | `/ws/events?token=<JWT>` | Authenticated | Live events channel |

## Running Automated Tests

Tests use an isolated temporary SQLite database and never modify PostgreSQL:

```powershell
.\venv\Scripts\pytest.exe -v
```
