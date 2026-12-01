# ROVA backend implementation plan (local PC first)

**Target outcome.** A FastAPI backend runs on the development PC. The robot's phone reaches it over Wi-Fi, and the web console reaches it on the same PC. The backend assigns patrols, relays operator control, proxies perception to the configured models, stores the map, evidence and observations, and builds reviewable reports. Hosting on Render and Supabase comes later and uses the same API.

This plan implements the **local live** route in [PHASE1_CONTRACTS.md](PHASE1_CONTRACTS.md#local-first-cloud-later) and the backend side of [MOBILE_IMPLEMENTATION_PLAN.md](MOBILE_IMPLEMENTATION_PLAN.md) Phases 4–6. Where it differs from [PROPOSAL_v2.md](PROPOSAL_v2.md) Section 9 (Render, Supabase, Vercel), this plan takes precedence for Assignment 3. The cloud deployment stays the target for Assignment 4.

---

## 1. Deployment topology

```
                    ┌──────────────────────── Development PC ────────────────────────┐
                    │                                                                 │
 Operator browser ──┼─▶ Console (Next.js, :3000) ──HTTP/WS──▶ Backend (FastAPI, :8000)│
  (same PC)         │                                         │   │   │              │
                    │       Postgres 16 + pgvector (:5432) ◀──┘   │   └─▶ data/evidence/
                    │       (Docker)                               │                  │
                    │                Local model server (optional, :11434 / :8001) ◀─┤
                    └──────────────────────────────────────────────┼──────────────────┘
                                                                   │ HTTPS (cloud perception only)
 Robot phone ──Wi-Fi/hotspot──▶ http://<PC LAN IP>:8000            ▼
     │  BLE / USB-C OTG                               Nebius Token Factory · NVIDIA API · WhatsApp
     ▼
   ESP32 (safety loop is independent of the PC)
```

| Part | Runs where | Notes |
| --- | --- | --- |
| Backend (FastAPI + Uvicorn) | PC, bound to `0.0.0.0:8000` | Only process the phone talks to |
| Database | PC, Docker `pgvector/pgvector:pg16` | Same SQL as Supabase, so migrations carry over unchanged |
| Evidence photos | PC, `data/evidence/` (git-ignored) | Behind a storage interface; Supabase Storage later |
| Console | PC, `localhost:3000` | Calls the backend at `localhost:8000` |
| Model-call log | PC, `perception_calls` table + JSONL | Langfuse is an optional export when online (Section 8) |
| Perception models | Cloud API called *from the PC*, or a local model server on the PC's GPU | Route is chosen by configuration and recorded per result |

### 1.1 How the phone reaches the PC

`localhost` on the phone is the phone itself, so the app must use the PC's LAN address. There are two ways to connect:

| Situation | Method | Phone URL |
| --- | --- | --- |
| **On the car (live)** | Phone and PC on the same network. Use the **phone's hotspot** with the PC joined, or a personal router or Windows Mobile Hotspot. | `http://<PC IP>:8000`, e.g. `http://192.168.43.20:8000` |
| **At the desk (debugging)** | USB cable plus `adb reverse tcp:8000 tcp:8000` | `http://127.0.0.1:8000` (localhost does work in this case) |

`adb reverse` only works while the phone is cabled to the PC. Don't use it on the moving car, where the USB-C port may also be carrying the ESP32 OTG link.

**University Wi-Fi.** Campus networks often block device-to-device traffic (client isolation), so the phone may not be able to reach the PC even when both are connected. Test this on day 0. A hotspot avoids it entirely.

**PC setup (Windows):**

1. Run `ipconfig` and note the IPv4 address of the Wi-Fi adapter. Set the network profile to *Private*.
2. Open the firewall port once (admin PowerShell):
   `New-NetFirewallRule -DisplayName "ROVA backend" -Direction Inbound -Protocol TCP -LocalPort 8000 -Action Allow -Profile Private`
3. Start the backend with `--host 0.0.0.0`. The default `127.0.0.1` is unreachable from the phone.
4. Hotspot addresses change between sessions, so the phone gets the URL from a settings field or a pairing QR code (Section 4.1). Never hard-code it.

### 1.2 Android changes this requires

The current manifest has no network access. Add:

- `android.permission.INTERNET` and `ACCESS_NETWORK_STATE`.
- Cleartext HTTP **in the debug build only**: a `src/debug/res/xml/network_security_config.xml` plus a debug-only manifest overlay. Release builds stay HTTPS-only, as the contracts require.
- A settings screen for `backend_base_url`, `device_token`, `execution_mode` and `perception_provider`, with a **Test connection** button that calls `/api/v1/health`.
- A `BackendClient` (OkHttp: REST + WebSocket) and a persisted outbox for observations and evidence uploads while disconnected.

---

## 2. Configuration and route labelling

Every request and stored result carries the effective route, and the backend never changes the route on its own.

```env
# backend/.env   (extends the root .env.example)
EXECUTION_MODE=local                 # replay | local | cloud
PERCEPTION_PROVIDER=cloud            # recorded | local | cloud | specialist
STORAGE_BACKEND=local                # local | supabase
DATABASE_URL=postgresql+psycopg://rova:rova@localhost:5432/rova
EVIDENCE_DIR=./data/evidence
DEVICE_TOKEN=<random 32+ bytes>      # phone → backend
OPERATOR_TOKEN=<random 32+ bytes>    # console → backend
LOCAL_VLM_BASE_URL=http://localhost:11434/v1   # Ollama or vLLM, OpenAI-compatible
LOCAL_VLM_MODEL=
PRIMARY_VLM=nemotron-3.5-super-vl
FALLBACK_VLM=cosmos-3-nano-reasoner  # same route class only
EMBEDDING_MODEL=qwen3-embedding-8b
EMBEDDING_DIM=1024                   # see Section 5 note on pgvector limits
LANGFUSE_ENABLED=false
WHATSAPP_ENABLED=false
```

**Route rules**

- `PERCEPTION_PROVIDER=cloud` from the local PC is still *cloud perception*. Images leave the building, so the phone must display that before a patrol starts (contracts, "Face blur setting").
- Fallback only stays within a route class (cloud → cloud, local → local). If the local model is down, the result is `status: "unavailable"`, which the phone treats as cannot-determine or asks the operator. It is never a silent cloud call.
- Routes can only change while no patrol is active. `PUT /api/v1/config/route` returns `409` during a patrol.
- `GET /api/v1/health` reports which providers are actually reachable, so the phone and console can show *"Route: local backend → cloud perception (Nebius)"*.

---

## 3. Code layout

```
backend/
  pyproject.toml            # uv-managed; Python 3.12
  docker-compose.yml        # postgres+pgvector (and optional ollama)
  app/
    main.py                 # FastAPI app, CORS (localhost:3000), routers, lifespan
    config.py               # pydantic-settings
    auth.py                 # device + operator bearer tokens
    schemas/                # Pydantic models mirroring PHASE1_CONTRACTS §5 (wire format)
      control.py            # assign_patrol, takeover, handback, manual_drive, cancel, ack
      perception.py         # read_plate / verify_place / inspect_door request + result
      observation.py        # stop_observation, evidence metadata, corrections
      maps.py               # nodes, edges, map versions
    api/
      health.py  maps.py  patrols.py  perception.py  evidence.py
      observations.py  review.py  reports.py  ws_device.py  ws_console.py
    core/
      patrol_registry.py    # active patrol, seq counter, control_session allocator
      control_relay.py      # console → device fan-out, TTL stamping, ack tracking
      clock.py              # phone clock-offset estimate (Section 4.3)
    perception/
      base.py               # PerceptionProvider protocol
      openai_compat.py      # one client for Nebius, NVIDIA, Ollama, vLLM
      recorded.py           # replay fixtures
      specialist.py         # OCR, person detector, brightness (RQ1 baselines)
      validate.py           # JSON-schema check, one retry, fallback, abstention
      prompts/              # read_plate/v1.md, verify_place/v1.md, inspect_door/v1.md
    retrieval/
      embed.py              # embedding adapter
      verify.py             # odometry-only | plate-text match | RAG + VLM choice
    storage/
      db.py                 # SQLAlchemy 2 + psycopg 3
      evidence_local.py     # disk store; evidence_supabase.py later
    reports/
      builder.py            # deterministic report table
      summary.py            # VLM summary + check against table
      whatsapp.py           # outbox sender
    observability/
      calllog.py            # perception_calls rows + JSONL; optional Langfuse export
  scripts/
    migrate.py              # applies supabase/migrations/*.sql in order
    seed_map.py             # loads a corridor map from YAML
  tests/
contracts/                  # shared JSON examples, validated by both pytest and Kotlin tests
supabase/migrations/        # 0001_init.sql, ... (plain Postgres SQL)
```

**Libraries:** FastAPI, Uvicorn, Pydantic v2, pydantic-settings, SQLAlchemy 2 + psycopg 3, `pgvector`, `openai` (one SDK for every OpenAI-compatible endpoint), httpx, Pillow, `qrcode`; tests with pytest, pytest-asyncio and `httpx.AsyncClient`; lint with ruff.

---

## 4. API surface

All paths are under `/api/v1`. The phone sends `Authorization: Bearer <DEVICE_TOKEN>` and the console sends `OPERATOR_TOKEN`. Field names and enum values follow PHASE1_CONTRACTS §5 exactly, in snake_case on the wire.

### 4.1 Setup and health

| Method | Path | Caller | Purpose |
| --- | --- | --- | --- |
| GET | `/health` | phone, console | Version, `execution_mode`, provider reachability, DB status, server time |
| GET | `/pairing/qr` | console | QR encoding `{backend_base_url, device_token}` for the phone to scan |
| GET/PUT | `/config/route` | console | Read or change the route (rejected during a patrol) |

### 4.2 Maps

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/maps/{map_id}/latest` | Pinned version, nodes, edges, plate text, door side, distances and headings (phone cache) |
| GET | `/maps/{map_id}/versions/{v}` | Exact version, for replay and reconciliation |
| POST | `/maps/{map_id}/draft` · PUT `/nodes/{id}` · PUT `/edges/{id}` | Console editing |
| POST | `/maps/{map_id}/publish` | Freezes a new version and computes node embeddings |

Published versions are immutable. A patrol references `(map_id, map_version)`.

### 4.3 Live control (WebSockets)

| Socket | Direction | Messages |
| --- | --- | --- |
| `/ws/device` | backend → phone | `assign_patrol`, `takeover`, `handback`, `manual_drive`, `cancel_patrol`, `ping` |
| | phone → backend | `ack`, `state_update` (state, stop, control session), `esp32_status` (battery, last interruption), `pong` |
| `/ws/console` | backend → console | Patrol state, stop results as they land, connection and route status, takeover prompts |
| | console → backend | `manual_drive` (joystick), `estop_request` |

The backend owns `seq` (monotonic per patrol) and allocates `control_session_id`. The phone owns the patrol state, and the backend mirrors whatever `state_update` reports.

- **Ack timeout.** If `assign_patrol` isn't acked within 5 s, the console shows "phone did not accept" and the patrol stays `pending`.
- **Manual drive.** This is the only latency-critical path: console → backend → phone → BLE → ESP32. The backend relays each message immediately without queueing. If the phone isn't connected, it drops the message and tells the console. It never buffers drive commands.
- **Clock skew.** `issued_at_ms` + `ttl_ms` (400 ms) only works if the phone and PC clocks agree, and they can easily differ by more than 400 ms. On each `/ws/device` connect, the backend runs a few ping/pong rounds and the phone keeps the median `offset_ms`. The phone checks expiry against `issued_at_ms + offset`. If no offset is known, it falls back to receive time + TTL. The ESP32's 500 ms watchdog stays the final guard.
- **Reconnect.** The phone sends `{patrol_id, state, control_session_id}` on hello. The backend answers with its current session and any newer commands. Queued manual drive commands are never replayed, as the contracts require.

REST equivalents for console actions, which are easier to test: `POST /patrols` (selected room IDs → patrol + `assign_patrol`), `POST /patrols/{id}/cancel`, `/takeover`, `/handback` (body: `confirmed_node_id`, `resume_action`).

### 4.4 Frames, perception and observations (phone → backend)

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/frames` | Multipart JPEG + `{frame_id, patrol_id, stop_id, face_blur_enabled, privacy_applied, captured_at_ms}` → `evidence_ref`, `sha256`. Idempotent on `frame_id`. |
| POST | `/perception/read-plate` | `{request_id, frame_id \| image_b64, control_session_id, ...}` → validated plate result |
| POST | `/perception/verify-place` | Plate text, odometry estimate, method → candidates + chosen node or `none` |
| POST | `/perception/inspect-door` | → door state, occupancy, count, `whole_room_visible`, lights, projector, confidence |
| PUT | `/patrols/{pid}/stops/{sid}/observation` | Idempotent upsert keyed by `(patrol_id, stop_id)` |

**Recommended contract change.** The phone uploads each frame once to `/frames`, then perception requests reference `frame_id`. That way the stored evidence is byte-for-byte what the model saw, and no image is sent twice over a weak hotspot. `image_b64` stays accepted for compatibility with §5.3.

Each perception response includes `status` (`ok | cannot_determine | unavailable | failed`), `model_used`, `prompt_version`, `route`, `latency_ms`, `tokens_in`/`tokens_out` and `cost_usd`. Requests carrying an outdated `control_session_id` still get processed and logged, but the response is flagged `stale: true`. The phone discards it either way.

### 4.5 Review and reports (console)

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/patrols` · `/patrols/{id}` | History and live detail |
| GET | `/review/queue` | Uncertain location, low confidence, abstentions and failures |
| POST | `/observations/{id}/corrections` | Operator correction (field, old → new, note). Kept alongside, never overwritten. |
| GET | `/patrols/{id}/report` | Report table + summary + evidence URLs |
| GET | `/evidence/{ref}` | Serves the photo (operator token) |
| POST | `/patrols/{id}/report/send` | Puts the WhatsApp summary in the outbox; `deferred` while offline |

---

## 5. Data model (`supabase/migrations/0001_init.sql`)

| Table | Key columns |
| --- | --- |
| `devices` | id, name, token_hash, last_seen_at |
| `maps`, `map_versions` | map_id, version, published_at, frozen JSON snapshot |
| `nodes` | map_id, version, node_id, kind (`home \| door \| junction`), plate_text, door_side, view_description, `embedding vector(EMBEDDING_DIM)` |
| `edges` | map_id, version, from_node, to_node, distance_m, heading_deg |
| `patrols` | patrol_id, map_id, map_version, selected_room_ids, status, execution_mode, perception_provider, face_blur_enabled, created/finished_at |
| `patrol_events` | patrol_id, seq, type, payload JSONB, at (append-only, so a patrol can be replayed and audited) |
| `stops` | patrol_id, stop_id, requested_room_id, verified_room_id, verification_method, odometry_estimate |
| `frames` | frame_id, patrol_id, stop_id, evidence_ref, sha256, face_blur_enabled, privacy_applied, captured_at |
| `perception_calls` | request_id, operation, provider, model, prompt_version, route, frame_id, status, latency_ms, tokens, cost_usd, raw_output, error, stale |
| `observations` | patrol_id, stop_id (unique), door_state, occupancy, occupant_count, whole_room_visible, lights, projector, confidence, needs_review |
| `corrections` | observation_id, field, old_value, new_value, operator, at |
| `outbox` | id, channel, payload, status (`pending \| sent \| deferred \| failed`), attempts |

**Enum values, frozen here and in `contracts/`:**

- `door_state`: `open | ajar | closed | cannot_determine`
- `occupancy`: `occupied | no_one_visible | empty | cannot_determine`. `empty` requires `whole_room_visible = true` (DB check constraint plus Pydantic validator).
- `lights`: `on | off | light_under_door | cannot_determine`
- `projector`: `on | off | cannot_determine`

**pgvector note.** Qwen3-Embedding-8B outputs 4096 dimensions, but pgvector's HNSW and IVFFlat indexes only support up to 2000 for the `vector` type. A corridor has only tens of nodes, so an exact scan with no index is instant, and any dimension works. Request a reduced dimension (e.g. 1024) if the endpoint supports it, or store 4096 and skip the index. Decide once, before the first `publish`, because changing it later means re-embedding every node.

---

## 6. Perception pipeline

```
frame_id ─▶ load evidence ─▶ provider.call(prompt vN, JSON schema) ─▶ validate
                                   │ timeout 10 s                       │ invalid → retry once
                                   │                                    │ still invalid → fallback (same route class)
                                   ▼                                    ▼ still invalid → status cannot_determine / failed
                             perception_calls row  ◀────────────────── result + metadata
```

- **One client for every model.** Nebius, the NVIDIA API, Ollama and vLLM all expose OpenAI-compatible chat completions. `openai_compat.py` takes `(base_url, api_key, model)`, so adding a model is a config change.
- **Prompts** live in `perception/prompts/<op>/vN.md`, with few-shot examples taken only from development doors (proposal §7). Prompts are frozen before test runs, and `prompt_version` is logged with every call.
- **Abstention is a valid answer.** The schema allows `cannot_determine` everywhere. Code also applies the doorway table from proposal §3: closed door → occupancy and projector forced to `cannot_determine`, and lights limited to `light_under_door | cannot_determine`.
- **Plate text is data.** It only enters verification as a string compared against map candidates. Prompts say so explicitly, and the agent's tools come from a fixed registry (prompt-injection safeguard).
- **Specialist baselines (RQ1)** run on the PC: an OCR engine for plates, a pretrained person detector for occupancy, and brightness thresholds for lights and the projector screen region. They implement the same `PerceptionProvider` interface, so the eval harness treats them like any other model. Check each library's licence before picking it (some popular detectors are AGPL).
- **Local VLM (extended, E8).** Point `LOCAL_VLM_BASE_URL` at Ollama or vLLM running a small open VLM that fits the 20 GB GPU. No code changes are needed beyond config, so this can wait until the cloud route works.

### 6.1 Place verification (RQ2)

`POST /perception/verify-place` takes `method` so all three RQ2 conditions run through one endpoint:

1. `odometry_only`: the nearest door node to the odometry estimate on the current edge.
2. `plate_text`: normalised plate text (case, spaces, "Lab 3" vs "LAB-03") compared against nodes inside the odometry window.
3. `rag_vlm`: embed `plate_text + short view description`, take the top-k (default 3) nodes **within the odometry window**, put them in the verification prompt, and let the VLM pick one or `none`. Code accepts the pick only if it is inside the window.

The response always includes the candidates and the method, and the stop row stores `verification_method`, so research runs can be compared afterwards.

---

## 7. Reports and WhatsApp

- `builder.py` builds the report table from `observations` (+ `corrections`) without a model: room, verified?, door, occupancy, lights, projector, confidence, evidence link, needs-review flag.
- `summary.py` asks the VLM for a short summary, then checks every count and room name in it against the table. If anything doesn't match, the deterministic template summary is used instead.
- WhatsApp sends from the `outbox` table. With `WHATSAPP_ENABLED=false` or no internet, messages stay `deferred` and a retry task sends them once online. Messages carry only the summary and a link. The link points at the PC's LAN URL during the pilot, so it opens only on the same network. Say so in the message, or wait for the hosted console.

---

## 8. Observability without the cloud

- **Source of truth:** the `perception_calls` table plus a daily JSONL file in `data/logs/`. The eval harness reads from these, so results don't depend on an external service.
- **Langfuse:** with `LANGFUSE_ENABLED=true`, the same records are also sent to Langfuse Cloud (or a self-hosted instance). Failures to send never block a patrol.
- **Cost:** computed from logged tokens × a price table in config (proposal §8 prices). Free-trial endpoints are logged as `cost_usd: null`.
- **Redaction:** request logs store `frame_id`, never `image_b64`. API keys are never logged.

---

## 9. Security on a LAN

- Device and operator tokens are separate, so a leaked phone token can't drive the console's admin actions (map publish, route change).
- Provider API keys live only in `backend/.env` on the PC, never on the phone. This is a key benefit of the proxy design.
- CORS allows only `http://localhost:3000`. Evidence is served only with the operator token.
- Plain HTTP is acceptable only on the private hotspot during development (debug builds only). For anything beyond that, put Caddy in front with a local certificate, or move to the hosted HTTPS backend.

---

## 10. Testing

| Layer | What is tested |
| --- | --- |
| Contract | Every JSON example in `contracts/` parses into the Pydantic models, and the Kotlin tests parse the same files. A change on either side breaks CI. |
| Unit | Validation and retry/fallback rules, the closed-door table, `empty` ⇒ `whole_room_visible`, plate normalisation, the odometry window, the summary-vs-table check |
| API | Idempotent `/frames` and observation upserts (same key twice → one row), stale `control_session_id`, route change rejected during a patrol, auth failures |
| WebSocket | Assign → ack; takeover during `inspect_door` gives a new session and a stale late reply; manual drive dropped when the phone is offline; reconnect reconciliation; clock-offset estimate |
| Perception | A fake provider that returns malformed JSON, times out, or abstains. No real API calls in CI. |
| Replay | A recorded patrol (`patrol_events` + frames + recorded provider) re-run end to end without the car |

CI: add `.github/workflows/backend.yml` (ruff + pytest with a Postgres+pgvector service container), alongside the existing mobile workflow.

---

## 11. Milestones

Each milestone ends with a check on the real phone over the real network, not just tests on the PC. If time is short, M0–M3 are the minimum for a live demo. M4–M5 deliver the report and RQ1 results.

| # | Milestone | Main work | Exit check |
| --- | --- | --- | --- |
| **M0** | Skeleton and network proof | `pyproject`, `docker-compose` (Postgres+pgvector), `migrate.py`, `/health`, tokens, firewall rule; Android INTERNET permission, debug cleartext, settings screen | The phone on the hotspot shows `/health` from the PC's LAN IP. `adb reverse` also works at the desk. |
| **M1** | Map and plate read (*mobile Phase 4 "first live test"*) | Map tables + `seed_map.py` + `GET /maps/.../latest`; `/frames`; `read-plate` via cloud provider from the PC; `perception_calls` log | A stationary phone photographs a plate; the backend returns validated text plus latency/tokens; the phone matches it against its cached map. Pulling the PC's internet gives `unavailable`, not a crash. |
| **M2** | Full stop perception | `inspect-door` (both VLMs, schema + fallback); `verify-place` with `odometry_only` and `plate_text`; observation upsert | One stop produces one observation linked to its frame and verified room. A closed door gives `cannot_determine`. Duplicate uploads give one row. |
| **M3** | Live control | `/ws/device`, `/ws/console`, `POST /patrols`, cancel/takeover/handback, manual-drive relay with clock offset | From the console: start a patrol, take over, drive with the joystick (wheels raised), hand back. A late perception reply after takeover is ignored. A phone disconnect stops relaying. |
| **M4** | Review and report | Review queue, corrections, report builder, checked summary, WhatsApp outbox | The console shows the 2–3 room report with photos; corrections are kept; WhatsApp sends to the test number (or shows `deferred` offline). |
| **M5** | Evaluation hooks (RQ1) | Specialist providers; `eval/run_rq1.py` running every provider over DoorPlates/DoorwayViews from the DB/JSONL; false-claim and abstention per error type; 3 repeats | A results table regenerated by one command, with model IDs, prompt versions and dates. |
| M6 | RAG verification (RQ2) | Embeddings on publish, `rag_vlm` method, k ablation | Offline NodeStops comparison across all three methods |
| M7 | Local VLM (E8) | Ollama/vLLM config on the 20 GB GPU | Same RQ1 runner with `PERCEPTION_PROVIDER=local` |
| M8 | Cloud promotion (Assignment 4) | Dockerfile, `STORAGE_BACKEND=supabase`, Render deploy, HTTPS | The phone switches `backend_base_url` while idle and repeats M1–M4 unchanged |

---

## 12. Inconsistencies to fix before M1

These came up while checking the existing docs and code against each other:

1. **`light_under_door` is missing in Kotlin.** The proposal's doorway table and contracts §4 use it, but `Visibility` in `mobile/src/main/kotlin/rova/Patrol.kt` has only `On | Off | CannotDetermine`. Add it to the lights type (lights only).
2. **Manual drive shape.** Contracts §3 lists discrete commands (`forward`, `turn_left`, …), while the §5.1 example uses `linear_vel` / `angular_vel`. Pick one. Velocities work better with a console joystick; the ESP32 then clamps them to its speed limit.
3. **Wire enum casing.** Kotlin enums are CamelCase and the JSON is snake_case. Fix the mapping with `@SerialName` and freeze the values in `contracts/`.
4. **TTL and clock skew.** Contracts check `issued_at_ms + ttl_ms` without saying whose clock. Adopt the offset rule in Section 4.3.
5. **Frame upload vs `image_b64`.** Adopt the upload-once flow in Section 4.4, or record that both are supported.
6. **Docs.** `backend/README.md` and the root README still say Render, and `frontend/README.md` says Vercel. Add "local PC first; hosted in Assignment 4" and link this plan.
7. **Docker on Windows.** The local database needs Docker Desktop (WSL 2). If that isn't available, install native PostgreSQL 16 with the pgvector extension, which is more awkward on Windows. Confirm on day 0.
