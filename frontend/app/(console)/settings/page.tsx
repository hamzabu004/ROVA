"use client";

import { useEffect, useState } from "react";
import { api, apiBase } from "@/lib/api";
import { useLive } from "@/lib/live";
import type { RoomsConfig } from "@/lib/types";
import { ago } from "@/lib/words";
import { Notice, type NoticeData } from "@/components/Notice";

interface SimSettings {
  enabled: boolean;
  speed: number;
  unreadable_room_id: string | null;
}

interface Info {
  version: string;
  phone_urls: string[];
  device_token: string;
  heartbeat_timeout_s: number;
  admin_password_is_default: boolean;
  data_dir: string;
  simulator: SimSettings;
}

export default function SettingsPage() {
  const { device } = useLive();
  const [info, setInfo] = useState<Info | null>(null);
  const [rooms, setRooms] = useState<RoomsConfig | null>(null);
  const [sim, setSim] = useState<SimSettings | null>(null);
  const [showToken, setShowToken] = useState(false);
  const [notice, setNotice] = useState<NoticeData | null>(null);

  useEffect(() => {
    Promise.all([api<Info>("/settings"), api<RoomsConfig>("/rooms")])
      .then(([i, r]) => {
        setInfo(i);
        setSim(i.simulator);
        setRooms(r);
      })
      .catch((e) => setNotice({ kind: "error", text: (e as Error).message }));
  }, []);

  async function updateSim(next: SimSettings) {
    const previous = sim;
    setSim(next);
    try {
      const saved = await api<SimSettings>("/simulator", { method: "PUT", body: next });
      setSim(saved);
      if (previous && previous.enabled !== saved.enabled) {
        setNotice({ kind: "ok", text: saved.enabled ? "Simulated car switched on." : "Simulated car switched off." });
      }
    } catch (e) {
      setSim(previous);
      setNotice({ kind: "error", text: (e as Error).message });
    }
  }

  function copy(text: string, what: string) {
    navigator.clipboard?.writeText(text).then(
      () => setNotice({ kind: "ok", text: `Copied the ${what}.` }),
      () => setNotice({ kind: "warn", text: "Copying is blocked in this browser. Select the text and copy it instead." }),
    );
  }

  const phoneUrl = info?.phone_urls[0] ?? "http://<PC address>:8000";
  const token = showToken ? info?.device_token ?? "" : "<device token>";
  const body = '{"device_id":"test-phone","battery_v":7.6}';
  const psCommand = `Invoke-RestMethod -Method Post -Uri ${phoneUrl}/api/v1/device/heartbeat -Headers @{Authorization="Bearer ${token}"} -ContentType "application/json" -Body '${body}'`;
  const curlCommand = `curl -X POST ${phoneUrl}/api/v1/device/heartbeat -H 'Authorization: Bearer ${token}' -H 'Content-Type: application/json' -d '${body}'`;

  return (
    <>
      <Notice notice={notice} onClose={() => setNotice(null)} />

      {info?.admin_password_is_default && (
        <div className="notice warn">
          <span>The console uses the default password. Set ADMIN_PASSWORD in backend/.env and restart the backend.</span>
        </div>
      )}

      <section className="panel" aria-labelledby="sim-title">
        <div className="panel-head">
          <div>
            <h2 id="sim-title">Simulated car</h2>
            <p>Stands in for the robot until the phone app connects. It moves on the floor plan and returns made-up results labelled Simulated. It never calls a model.</p>
          </div>
        </div>
        {sim && (
          <>
            <label className="check">
              <input
                type="checkbox"
                checked={sim.enabled}
                onChange={(e) => updateSim({ ...sim, enabled: e.target.checked })}
                disabled={device?.state === "online"}
              />
              Use the simulated car
            </label>
            {device?.state === "online" && <p className="small muted">The real phone is connected, so the simulated car is unavailable.</p>}
            <div className="grid-2">
              <label className="field">
                Speed
                <select value={sim.speed} onChange={(e) => updateSim({ ...sim, speed: Number(e.target.value) })}>
                  <option value={1}>Real time</option>
                  <option value={2}>2× faster</option>
                  <option value={5}>5× faster</option>
                </select>
              </label>
              <label className="field">
                Unreadable plate
                <select
                  value={sim.unreadable_room_id ?? ""}
                  onChange={(e) => updateSim({ ...sim, unreadable_room_id: e.target.value || null })}
                >
                  <option value="">None: every plate reads correctly</option>
                  {rooms?.rooms.map((r) => (
                    <option key={r.id} value={r.id}>{r.plate}: plate can't be read</option>
                  ))}
                </select>
                <span className="hint">Use this to see how an uncertain room looks in the console.</span>
              </label>
            </div>
          </>
        )}
      </section>

      <section className="panel" aria-labelledby="phone-title">
        <div className="panel-head">
          <div>
            <h2 id="phone-title">Phone connection</h2>
            <p>
              The phone cannot use localhost to reach this PC. Put the phone and the PC on the same network (a phone hotspot works best) and enter this address in the app.
            </p>
          </div>
        </div>
        {info && (
          <>
            <div className="list">
              {info.phone_urls.length === 0 && <p className="muted">No network address found. Is this PC connected to Wi-Fi?</p>}
              {info.phone_urls.map((url) => (
                <div className="row" key={url}>
                  <code style={{ fontSize: "var(--step-1)" }}>{url}</code>
                  <button onClick={() => copy(url, "address")}>Copy</button>
                </div>
              ))}
            </div>
            <label className="field">
              Device token
              <div className="row" style={{ flexWrap: "nowrap" }}>
                <input type={showToken ? "text" : "password"} readOnly value={info.device_token} />
                <button type="button" onClick={() => setShowToken((v) => !v)}>{showToken ? "Hide" : "Show"}</button>
                <button type="button" onClick={() => copy(info.device_token, "device token")}>Copy</button>
              </div>
              <span className="hint">The phone sends this with every heartbeat. It is separate from the console password.</span>
            </label>
            <div className="field" style={{ display: "grid", gap: "0.4rem" }}>
              <span style={{ fontWeight: 700, fontSize: "var(--step--1)" }}>Test the status light without the phone</span>
              <p className="small muted">
                Run this from any computer on the network. The car shows as active for {info.heartbeat_timeout_s} seconds after each call; the phone app will send one every 2 seconds.
              </p>
              <span className="small muted">PowerShell (Windows)</span>
              <pre className="cmd">{psCommand}</pre>
              <span className="small muted">curl (Linux, macOS, Git Bash)</span>
              <pre className="cmd">{curlCommand}</pre>
              <span className="small muted">Click Show next to the device token to put the real token into these commands.</span>
            </div>
            <p className="small muted">
              Last heartbeat: {device?.last_seen_at ? `${ago(device.last_seen_at)} from ${device.device_id}` : "never"}.
            </p>
          </>
        )}
      </section>

      <section className="panel" aria-labelledby="about-title">
        <h2 id="about-title">This backend</h2>
        {info && (
          <div className="meta">
            <span>Address <b>{apiBase()}</b></span>
            <span>Version <b>{info.version}</b></span>
            <span>Data folder <b>{info.data_dir}</b></span>
            {rooms && <span>Map <b>{rooms.corridor_name}, {rooms.rooms.length} rooms</b></span>}
          </div>
        )}
      </section>
    </>
  );
}
