# Console (Next.js), MVP

The operator's web console. It runs on the development PC next to the backend.

| Page | What it does |
| --- | --- |
| Control | Car status, corridor floor plan with the car's position, room picker, start/cancel patrol, take over / hand back, drive pad (buttons or arrow keys), emergency stop, return home, event log |
| Models | Choose the provider and model for each AI job, set temperature, max tokens and timeout, and test each one |
| Providers | Add Nebius, NVIDIA or any OpenAI-compatible server by address (e.g. `http://192.168.1.50:11434/v1`), with API key, timeout and extra headers. Test the connection and list its models. |
| Settings | Simulated car on/off, speed, an "unreadable plate" room; the phone's backend address and device token; a heartbeat test command |

## Run

Start the backend first (see `backend/README.md`), then:

```powershell
cd frontend
npm install
npm run dev        # http://localhost:3000
```

For a faster production build: `npm run build`, then `npm start`.

The console calls the backend at `http://<same host>:8000`. To use another address, copy `.env.example` to `.env.local` and set `NEXT_PUBLIC_API_URL`. The login password is `ADMIN_PASSWORD` from `backend/.env` (default `rova-admin`).

API keys are typed into the Providers page and sent once to the backend, which stores them encrypted. The console only ever receives the last four characters.
