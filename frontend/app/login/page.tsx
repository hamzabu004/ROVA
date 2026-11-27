"use client";

import { useState } from "react";
import { api, apiBase, setToken } from "@/lib/api";

export default function LoginPage() {
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await api<{ token: string }>("/auth/login", { method: "POST", body: { password }, auth: false });
      setToken(res.token);
      window.location.href = "/";
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  return (
    <main className="login">
      <form className="panel" onSubmit={submit}>
        <h1>ROVA</h1>
        <p className="muted">Log in to control the car and manage model settings.</p>
        <label className="field">
          Console password
          <input type="password" autoFocus value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" />
          <span className="hint">Set ADMIN_PASSWORD in backend/.env. Without it, the password is rova-admin.</span>
        </label>
        {error && <div className="notice error" role="alert">{error}</div>}
        <button className="primary" type="submit" disabled={busy || !password}>
          {busy ? "Logging in…" : "Log in"}
        </button>
        <p className="small muted">Backend: {apiBase()}</p>
      </form>
    </main>
  );
}
