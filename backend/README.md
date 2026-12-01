# Backend (FastAPI), MVP

Runs on the development PC. It serves the console API, stores model providers and API keys (encrypted), tracks whether the car is active, and runs the simulated car. Plan: [docs/BACKEND_MVP_PLAN.md](../docs/BACKEND_MVP_PLAN.md). The later, full backend is in [docs/BACKEND_IMPLEMENTATION_PLAN.md](../docs/BACKEND_IMPLEMENTATION_PLAN.md).

## Run (Windows PowerShell)

```powershell
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env      # then set ADMIN_PASSWORD (and API keys if you like)
python -m app               # listens on 0.0.0.0:8000
```

On Linux or macOS, use `source .venv/bin/activate` and `cp`. Check it with `http://localhost:8000/api/v1/health`. Interactive API docs are at `http://localhost:8000/docs`.

The first run creates `backend/data/` (git-ignored), which holds `rova.db` (SQLite), `secret.key` (encrypts API keys) and `device_token.txt`. Delete the folder to start fresh.

**Phone access.** The phone must use the PC's network address, not `localhost`; the console's Settings page shows it. On Windows, allow the port once from an admin PowerShell:

```powershell
New-NetFirewallRule -DisplayName "ROVA backend" -Direction Inbound -Protocol TCP -LocalPort 8000 -Action Allow -Profile Private
```

## Tests

```powershell
pip install -r requirements-dev.txt
python -m pytest
```

The tests use a fake OpenAI-compatible provider and never call a real model.

## What is in here

| Path | Purpose |
| --- | --- |
| `app/main.py` | App factory, CORS, routers |
| `app/routers/admin.py` | Providers (add/edit/delete, test connection, list models) and model slots (choose, test) |
| `app/routers/device.py` | Phone heartbeat, device status, simulated-car settings, settings info |
| `app/routers/commands.py` | `POST /api/v1/commands`: start/cancel patrol, takeover/handback, manual drive, stop, E-stop, return home |
| `app/routers/ws.py` | `/api/v1/ws/console`: live status, patrol state, car position and log |
| `app/carlink.py` | `CarLink` interface, `SimulatedCar`, and the `PhoneLink` placeholder |
| `app/providers.py` | One client for every OpenAI-compatible server (Nebius, NVIDIA, Ollama, vLLM, LM Studio) |
| `app/slots.py` | The AI jobs (plate reader, doorway inspector, …) that each point at a provider and model |
| `seed/rooms.json` | The pilot corridor: rooms, positions and door sides. Edit it to match your floor. |

## Status and commands

- **Active** means a heartbeat arrived within `HEARTBEAT_TIMEOUT_S` (default 5 s). The phone should send `POST /api/v1/device/heartbeat` every 2 s with `Authorization: Bearer <device token>`.
- **Simulated** means the simulated car is switched on in Settings. It is refused while the real phone is active, and switches itself off when the phone connects.
- **Commands with no car** return `409 {"error": "device_offline"}`.
- **Commands to the real phone** return `503 {"error": "not_ready"}` until the phone command channel is built (full plan, section 4.3). Heartbeats already work.
