# DevSafar

From the repository root in PowerShell:

```powershell
.\dev.ps1
```

The launcher starts PostgreSQL and Redis through Docker Compose, applies migrations,
and runs the frontend at `http://localhost:5173` and API at `http://127.0.0.1:8011`.
Wait for Uvicorn to report that startup is complete, then open the frontend. Press
`Ctrl+C` to stop the development servers. PostgreSQL and Redis stay available.

If Vite is already running, start just the API with `.\backend\dev.ps1` from the
repository root or `.\dev.ps1` from `backend`. Both entry points use the project's
Python 3.12 environment and API port `8011` regardless of which `uvicorn` is on PATH.

For a fresh checkout, complete the one-time [backend setup](backend/README.md#prerequisites)
and install the [frontend dependencies](frontend/README.md#run-it) first. Use `-BackendOnly`
to launch just the API, or `-SkipDependencies` if your PostgreSQL and Redis are already running.
Use `-FrontendPort` or `-BackendPort` if a default port is busy. When starting both servers,
the launcher points Vite at the selected API port automatically.
