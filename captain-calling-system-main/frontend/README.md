# Captain Calling: React frontend

## Run (Windows PowerShell)
Terminal 1, project root (set up `.env` and PostgreSQL as before):

    python -m venv .venv
    .\.venv\Scripts\Activate.ps1
    pip install -r requirements.txt
    uvicorn backend.main:app --host 0.0.0.0 --port 8000

Terminal 2 (Node 18+):

    cd frontend-react
    npm install
    npm run dev

Open http://localhost:5173

## Production
FastAPI only serves the old `frontend/` folders, so serve the build separately (includes the API/WebSocket proxy and SPA fallback):

    npm run build
    npm run preview -- --host

Open http://<PC-IP>:5173 on phones. ESP32 boards keep using port 8000.
