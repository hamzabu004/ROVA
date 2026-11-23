# ROVA MVP plan: console, admin panel and simulated car

**Goal for the deadline.** A working web console on the local PC that:

1. Sends commands to the car (start patrol, manual drive, stop, return home).
2. Shows whether the car is **active** or **not active**. Until the phone app connects, a built-in **simulated car** can stand in for it. The simulation never calls a model.
3. Lets the operator **choose which model** does each job, and change it at any time.
4. Has an **admin panel** for model providers (Nebius, NVIDIA, or a private server on another PC by IP), where the API key, base URL and request settings are entered and a **Test** button shows whether the connection works.

All provider calls go **from the local PC**. API keys live only in the backend on the PC, never in the browser's storage and never on the phone.

This is a cut-down version of [BACKEND_IMPLEMENTATION_PLAN.md](BACKEND_IMPLEMENTATION_PLAN.md). Anything not listed here waits for that plan.

**Status (2026-11-28):** steps 1–6 are built. There are 16 backend tests (`backend/tests`), and the demo script in section 7 was run end to end in a browser against a stand-in private server.

---

## 1. Scope

| In the MVP | Left for later |
| --- | --- |
| Control page: device status, room picker, start/cancel patrol, manual drive pad, E-stop, live event log | Real perception during patrols (plate reading, inspection, verification) |
| Simulated car that walks through the patrol states with fake, clearly labelled results | Postgres, pgvector, RAG, embeddings |
| Device heartbeat endpoint, ready for the phone app | Phone app integration beyond the heartbeat (WebSocket commands) |
| Providers admin: add/edit/delete, API key, base URL or IP, timeout, **Test connection**, **List models** | Reports, review queue, corrections, WhatsApp, Langfuse |
| Model slots: choose provider + model per job, parameters, **Test slot** | Map editor (rooms come from a seed file) |
| Single admin password; everything on the local PC | Cloud hosting, HTTPS, multiple users |

---

## 2. Setup on the PC

```
 Browser (PC) ──▶ Next.js console :3000 ──HTTP + WebSocket──▶ FastAPI backend :8000 ──▶ data/rova.db (SQLite)
                                                                   │
 Phone app (later) ── heartbeat over Wi-Fi ──▶ <PC IP>:8000        ├──▶ Nebius / NVIDIA API (internet)
                                                                   └──▶ Private server, e.g. http://192.168.1.50:11434/v1
```

- **SQLite instead of Postgres.** Nothing needs installing (no Docker) and the file sits in `data/`, which is git-ignored. Postgres and pgvector come back with the full plan.
- Backend command: `uvicorn app.main:app --host 0.0.0.0 --port 8000`, so the phone can reach it later. Console: `npm run dev` in `frontend/`.
- **Stack:** FastAPI, Pydantic v2, SQLModel (on SQLite), httpx (one client for every OpenAI-compatible server), `cryptography` for key encryption. Next.js 16 (App Router) with plain CSS for the console.

---

## 3. Console pages

### 3.1 Control (home page)

```
┌ ROVA ─────────────────────────────── [● Car: NOT ACTIVE]  [Simulated car: off ◻] ┐
│                                                                                   │
│  Corridor view (SVG)                                    Rooms                     │
│  [HOME]──────[Lab 1]──────[Lab 2]──────[Lab 3]          ☑ Lab 1  ☑ Lab 3  ☐ Lab 2  │
│     🚗                                                   [ Start patrol ] [Cancel] │
│                                                                                   │
│  Patrol state: Idle            Control: Autonomous      Manual drive              │
│                                [ Take over ] [Hand back]      [ ▲ ]               │
│                                                         [ ◀ ] [ ■ ] [ ▶ ]         │
│  Event log                                                    [ ▼ ]               │
│  21:40:02 Car not active: start a simulated car       [ E-STOP ]  [ Return home ] │
│           or connect the phone                                                    │
└───────────────────────────────────────────────────────────────────────────────────┘
```

- **Status pill** (comes over the console WebSocket, never cached in the browser):
  - 🔴 **Not active**: no heartbeat in the last 5 s
  - 🟢 **Active**: the real phone is sending heartbeats, with "last seen 1 s ago" and battery level if reported
  - 🟡 **Simulated**: the simulated car is on
- **Sending a command while the car is not active:** the backend answers `409 device_offline`. The console shows *"Car is not active. Start the simulated car in Settings or connect the phone."* in a banner and adds it to the log. Buttons stay enabled so this path can be tested.
- **Simulated car active:** the car icon moves along the corridor and the state line updates (Section 5). Every simulated result is tagged **SIMULATED** in grey.
- **Manual drive:** holding a button sends a command roughly every 200 ms, and releasing it sends `stop`. In simulation, the icon moves left or right along the corridor. E-stop always sends immediately and clears the patrol.

### 3.2 Models

One row per job the AI does. Each row picks a provider and a model:

| Slot | Used for | Default |
| --- | --- | --- |
| `plate_reader` | Reading door plates | Nemotron 3.5 Super VL @ Nebius |
| `doorway_inspector` | Door, occupancy, lights, projector | Nemotron 3.5 Super VL @ Nebius |
| `comparison_vlm` | The second VLM for RQ1 | Cosmos 3 Nano Reasoner @ NVIDIA |
| `place_verifier` | Choosing the matching room | Nemotron 3.5 Super VL @ Nebius |
| `summary_writer` | Report summary | Nemotron 3.5 Super VL @ Nebius |
| `embedding` | Map retrieval (later) | Qwen3-Embedding-8B @ Nebius |

Each row has:

- Provider dropdown (from the Providers page), plus a model dropdown filled by **List models**. A free-text model name is also allowed, since some servers don't list their models.
- Parameters: temperature (default 0), max tokens, timeout (default 10 s), and "needs image" (on for vision slots).
- **Test slot**: sends a fixed prompt (*Reply with the word OK*). Vision slots also send a small bundled test image with the question *what colour is this square?* The result shows reply, latency and token counts, or the error.
- **Save** stores the selection on the backend. The change takes effect on the next request with no restart, and the row shows when it was last changed.

### 3.3 Providers (admin)

A list of providers, each with an add/edit form:

| Field | Notes |
| --- | --- |
| Name | e.g. "Nebius", "NVIDIA", "Lab PC (vLLM)" |
| Type | `nebius` · `nvidia` · `openai_compatible` (any private or local server: Ollama, vLLM, LM Studio, …) |
| Base URL | Prefilled for Nebius and NVIDIA from `.env.example`; check against your provider dashboard. For a private server, type the address, e.g. `http://192.168.1.50:11434/v1`. |
| API key | Password field. Optional for private servers. After saving, the console only ever shows `••••••3f9a`, and editing replaces the key rather than revealing it. |
| Timeout, extra headers | Optional; headers as key/value rows |
| Enabled | Disabled providers can't be chosen in a slot |

Buttons:

- **Test connection**: calls `GET {base_url}/models` with the key. It reports reachable / auth failed / timed out / wrong URL, the latency, and the number of models found. The error message is specific: *"Connection refused at 192.168.1.50:11434: is the server running and bound to 0.0.0.0?"* is more useful than *"Error"*.
- **List models**: returns the model IDs used by the Models page.
- The last test result and time stay visible on the list (green/red dot).

### 3.4 Settings

- **Simulated car**: on/off, plus speed (×1, ×2, ×5).
- **Admin password**: required for the Providers and Models pages and for sending commands.
- **Phone connection**: shows the PC's LAN addresses and the URL to type into the phone app (e.g. `http://192.168.43.20:8000`). It also shows the device token with a copy button, ready for when the app connects.
- **Rooms**: read-only list from `backend/seed/rooms.json` (3 rooms).

---

## 4. Backend API (minimum)

All routes are under `/api/v1`. Console routes need `Authorization: Bearer <session>` from `POST /auth/login` (admin password). The phone heartbeat uses the device token.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health` | Backend up, version, server time |
| POST | `/auth/login` | Admin password → session token (kept in memory; restarting the backend logs you out) |
| GET | `/rooms` | Seed rooms for the picker and corridor view |
| GET | `/device/status` | `{state: offline \| online \| simulated, last_seen_at, battery_v, source}` |
| POST | `/device/heartbeat` | **Phone.** `{device_id, battery_v?, app_version}` every 2 s |
| PUT | `/simulator` | `{enabled, speed}` |
| POST | `/commands` | `{type, ...}`, where `type` is one of `start_patrol` (`room_ids`), `cancel_patrol`, `takeover`, `handback`, `manual_drive` (`direction`), `stop`, `estop`, `return_home`. Returns `202 {command_id}` or `409 {error: "device_offline"}`. |
| WS | `/ws/console` | Server → console: `device_status`, `patrol_state`, `car_position`, `log`, `command_result` |
| GET/POST | `/admin/providers` | List (keys masked) / create |
| PUT/DELETE | `/admin/providers/{id}` | Update (empty key field = keep the current key) / delete. Deleting a provider that a slot uses is refused. |
| POST | `/admin/providers/{id}/test` | Connection test as in Section 3.3 |
| GET | `/admin/providers/{id}/models` | Model IDs from the provider |
| GET | `/admin/model-slots` · PUT `/admin/model-slots/{slot}` | Read or change slot assignments |
| POST | `/admin/model-slots/{slot}/test` | The fixed test prompt from Section 3.2 |

**Status rule.** "Online" means a heartbeat arrived within the last 5 s. A background task checks every second and pushes `device_status` to the console only when it changes. If the real phone's heartbeat is arriving, the simulated car can't be switched on, so the two never fight over one status.

**Where commands go.** The backend has a single `CarLink` interface with two implementations: `SimulatedCar` now, and `PhoneLink` (WebSocket to the phone, full plan Section 4.3) later. `/commands` hands the command to whichever is active, or returns 409 if neither is. Until the phone channel exists, `PhoneLink` answers `503 not_ready`, so an active phone is reported honestly rather than silently ignoring commands. The console code stays the same when the real phone arrives.

### 4.1 SQLite tables

| Table | Columns |
| --- | --- |
| `providers` | id, name, kind, base_url, api_key, timeout_s, headers_json, enabled, last_test_ok, last_test_at, last_test_msg, last_latency_ms |
| `model_slots` | slot (PK), provider_id, model_id, temperature, max_tokens, timeout_s, updated_at |
| `devices` | device_id, token_hash, last_seen_at, battery_v, app_version |
| `command_log` | id, type, payload_json, result (`accepted \| device_offline \| rejected`), target (`simulated \| phone`), created_at |

**Keys on disk.** API keys are stored encrypted (Fernet) using `ROVA_SECRET_KEY` from `backend/.env`. That stops them showing up in plain text if `data/rova.db` is copied, though the key and the database still sit on the same PC. No API response ever returns a full key. Logs never contain keys.

---

## 5. The simulated car

It runs inside the backend and sends the **same state names as the real patrol** (contracts §2), so the console's display logic carries over unchanged:

```
start_patrol [Lab 1, Lab 3]
  SyncingMap (0.5 s)
  → MovingToDoor Lab 1 (car_position animates over ~3 s)
  → ArrivedEstimate → ReadingPlate (1 s, plate "Lab 1" SIMULATED)
  → VerifyingPlace (0.5 s) → InspectingDoor (1 s)
  → RecordingEvidence (fake: door open, no one visible, lights on; SIMULATED)
  → MovingToDoor Lab 3 → … → ReturningHome → Completed
```

- `takeover` pauses the sequence and enters `ManualTakeover`. Manual drive moves `car_position` by 0.1 m per command, limited to the corridor's ends. `handback` resumes the step it was on, driving on from wherever you left the car.
- `cancel_patrol` / `estop` stop the sequence immediately (`Cancelled`).
- **No model calls** in simulation. To exercise the "something went wrong" UI, a settings checkbox makes Lab 2's plate come back unreadable, which leads to `UncertainLocation`.

---

## 6. Build order

| Step | Work | Done when |
| --- | --- | --- |
| 1 | Backend skeleton: config, SQLite, `/health`, login, `/rooms`, seed file, CORS for `localhost:3000` | `curl /health` works from the PC and from the phone's browser on the hotspot |
| 2 | **Providers admin** API + page: CRUD, masked encrypted keys, Test connection, List models | A real Nebius key tests green; a wrong key shows "auth failed"; a private-server IP that's off shows "connection refused" |
| 3 | **Model slots** API + page with Test slot | Changing the `doorway_inspector` model and pressing Test gives a reply from the new model |
| 4 | Device status + heartbeat + console WebSocket + status pill | The pill turns green when `curl -X POST /device/heartbeat` is called every 2 s and red within 5 s of stopping |
| 5 | `/commands` + `CarLink` + simulated car + Control page (corridor SVG, room picker, manual pad, log) | Offline command → "Car is not active" banner; simulated car completes a 2-room patrol on screen; takeover/handback/E-stop work |
| 6 | Polish and demo check: error messages, loading states, a README section with run commands | The demo script below runs cleanly from a fresh start |

Steps 2–3 (admin and models) don't depend on the car and can be shown even if steps 4–5 slip. Steps 4–5 don't need any API key.

---

## 7. Demo script

1. Start the backend and console, then log in.
2. **Providers:** add Nebius with a key → Test (green, N models). Add "Lab PC" at `http://<ip>:11434/v1` → Test (green if running, otherwise a clear red reason).
3. **Models:** switch `doorway_inspector` from Nebius to Lab PC → Test slot → reply and latency shown. Switch back.
4. **Control:** pill is red. Press Start patrol → "Car is not active."
5. Switch on the simulated car → pill yellow → Start patrol on Lab 1 + Lab 3 → car moves, states update, SIMULATED results appear → returns home.
6. Start again, Take over mid-way, drive with the pad, Hand back → patrol finishes. Press E-stop on a third run → Cancelled.

---

## 8. Moving on to the full plan afterwards

- `PhoneLink` replaces `SimulatedCar` behind `CarLink`. The phone keeps the same heartbeat endpoint and adds the WebSocket from the full plan Section 4.3.
- Perception endpoints read their provider, model and parameters from `model_slots`. The admin panel built here becomes the configuration for every real call.
- SQLite tables move into the Postgres migrations unchanged, apart from types.
