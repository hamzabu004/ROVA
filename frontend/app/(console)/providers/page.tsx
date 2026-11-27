"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { Provider, ProviderKind, TestResult } from "@/lib/types";
import { ago } from "@/lib/words";
import { Notice, type NoticeData } from "@/components/Notice";
import { TestResultView } from "@/components/TestResultView";

const KIND_LABEL: Record<ProviderKind, string> = {
  nebius: "Nebius Token Factory",
  nvidia: "NVIDIA API",
  openai_compatible: "Private or local server",
};

interface Draft {
  id: number | null;
  name: string;
  kind: ProviderKind;
  base_url: string;
  api_key: string;
  clear_api_key: boolean;
  timeout_s: number;
  headers: { key: string; value: string }[];
  enabled: boolean;
  keyHint: string | null;
}

function emptyDraft(defaults: Record<string, string>): Draft {
  return {
    id: null, name: "", kind: "openai_compatible", base_url: defaults.openai_compatible ?? "", api_key: "",
    clear_api_key: false, timeout_s: 15, headers: [], enabled: true, keyHint: null,
  };
}

function toDraft(p: Provider): Draft {
  return {
    id: p.id, name: p.name, kind: p.kind, base_url: p.base_url, api_key: "", clear_api_key: false,
    timeout_s: p.timeout_s, headers: Object.entries(p.headers).map(([key, value]) => ({ key, value })),
    enabled: p.enabled, keyHint: p.api_key_hint,
  };
}

export default function ProvidersPage() {
  const [providers, setProviders] = useState<Provider[]>([]);
  const [defaults, setDefaults] = useState<Record<string, string>>({});
  const [draft, setDraft] = useState<Draft | null>(null);
  const [showKey, setShowKey] = useState(false);
  const [notice, setNotice] = useState<NoticeData | null>(null);
  const [tests, setTests] = useState<Record<number, TestResult | "busy">>({});
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    try {
      const res = await api<{ providers: Provider[]; kind_default_urls: Record<string, string> }>("/admin/providers");
      setProviders(res.providers);
      setDefaults(res.kind_default_urls);
    } catch (e) {
      setNotice({ kind: "error", text: (e as Error).message });
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  function setKind(kind: ProviderKind) {
    if (!draft) return;
    const urlIsDefault = !draft.base_url || Object.values(defaults).includes(draft.base_url);
    setDraft({ ...draft, kind, base_url: urlIsDefault ? defaults[kind] ?? "" : draft.base_url });
  }

  async function save(event: React.FormEvent) {
    event.preventDefault();
    if (!draft) return;
    setSaving(true);
    const body = {
      name: draft.name,
      kind: draft.kind,
      base_url: draft.base_url,
      api_key: draft.api_key || null,
      clear_api_key: draft.clear_api_key,
      timeout_s: draft.timeout_s,
      headers: Object.fromEntries(draft.headers.filter((h) => h.key.trim()).map((h) => [h.key.trim(), h.value])),
      enabled: draft.enabled,
    };
    try {
      const saved = await api<Provider>(draft.id ? `/admin/providers/${draft.id}` : "/admin/providers", {
        method: draft.id ? "PUT" : "POST",
        body,
      });
      setNotice({ kind: "ok", text: `Saved ${saved.name}. Run Test connection to check it.` });
      setDraft(null);
      setShowKey(false);
      await load();
    } catch (e) {
      setNotice({ kind: "error", text: (e as Error).message });
    } finally {
      setSaving(false);
    }
  }

  async function test(p: Provider) {
    setTests((t) => ({ ...t, [p.id]: "busy" }));
    try {
      const result = await api<TestResult>(`/admin/providers/${p.id}/test`, { method: "POST" });
      setTests((t) => ({ ...t, [p.id]: result }));
    } catch (e) {
      setTests((t) => ({ ...t, [p.id]: { ok: false, message: (e as Error).message, latency_ms: null } }));
    }
    load();
  }

  async function remove(p: Provider) {
    if (!window.confirm(`Delete the provider "${p.name}"? Its saved API key is removed too.`)) return;
    try {
      await api(`/admin/providers/${p.id}`, { method: "DELETE" });
      setNotice({ kind: "ok", text: `Deleted ${p.name}.` });
      load();
    } catch (e) {
      setNotice({ kind: "error", text: (e as Error).message });
    }
  }

  return (
    <>
      <Notice notice={notice} onClose={() => setNotice(null)} />

      <section className="panel">
        <div className="panel-head">
          <div>
            <h2>Model providers</h2>
            <p>Where the backend on this PC sends model requests. Keys are stored encrypted on this PC and never shown in full.</p>
          </div>
          <button className="primary" onClick={() => { setDraft(emptyDraft(defaults)); setShowKey(false); }} disabled={draft !== null}>
            Add provider
          </button>
        </div>

        {draft && (
          <form className="item" onSubmit={save} aria-label={draft.id ? `Edit ${draft.name}` : "New provider"}>
            <h3>{draft.id ? `Edit ${draft.name}` : "New provider"}</h3>
            <div className="grid-2">
              <label className="field">
                Name
                <input type="text" required value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} placeholder="Lab PC (vLLM)" />
              </label>
              <label className="field">
                Type
                <select value={draft.kind} onChange={(e) => setKind(e.target.value as ProviderKind)}>
                  {(Object.keys(KIND_LABEL) as ProviderKind[]).map((k) => (
                    <option key={k} value={k}>{KIND_LABEL[k]}</option>
                  ))}
                </select>
              </label>
            </div>
            <label className="field">
              Base URL
              <input
                type="text"
                required={draft.kind === "openai_compatible"}
                value={draft.base_url}
                onChange={(e) => setDraft({ ...draft, base_url: e.target.value })}
                placeholder="http://192.168.1.50:11434/v1"
                inputMode="url"
              />
              <span className="hint">
                {draft.kind === "openai_compatible"
                  ? "Any OpenAI-compatible server: use its address on your network, e.g. http://192.168.1.50:11434/v1 for Ollama or http://192.168.1.50:8000/v1 for vLLM."
                  : "Prefilled with the usual address. Check it against your provider dashboard."}
              </span>
            </label>
            <label className="field">
              API key
              <div className="row" style={{ flexWrap: "nowrap" }}>
                <input
                  type={showKey ? "text" : "password"}
                  value={draft.api_key}
                  onChange={(e) => setDraft({ ...draft, api_key: e.target.value, clear_api_key: false })}
                  placeholder={draft.keyHint ? `Saved (${draft.keyHint}). Leave empty to keep it.` : draft.kind === "openai_compatible" ? "Optional for most private servers" : "Paste the key"}
                  autoComplete="off"
                  spellCheck={false}
                />
                <button type="button" onClick={() => setShowKey((v) => !v)}>{showKey ? "Hide" : "Show"}</button>
              </div>
              {draft.keyHint && (
                <span className="check hint">
                  <input type="checkbox" checked={draft.clear_api_key} onChange={(e) => setDraft({ ...draft, clear_api_key: e.target.checked, api_key: "" })} />
                  Remove the saved key
                </span>
              )}
            </label>
            <div className="grid-2">
              <label className="field">
                Timeout (seconds)
                <input type="number" min={1} max={120} value={draft.timeout_s} onChange={(e) => setDraft({ ...draft, timeout_s: Number(e.target.value) })} />
              </label>
              <label className="field">
                Status
                <span className="check">
                  <input type="checkbox" checked={draft.enabled} onChange={(e) => setDraft({ ...draft, enabled: e.target.checked })} />
                  Enabled (can be chosen on the Models page)
                </span>
              </label>
            </div>
            <fieldset className="field" style={{ border: 0, padding: 0, margin: 0, display: "grid", gap: "0.4rem" }}>
              <legend style={{ fontWeight: 700, fontSize: "var(--step--1)", marginBottom: "0.3rem" }}>Extra headers (optional)</legend>
              {draft.headers.map((h, i) => (
                <div className="row" key={i} style={{ flexWrap: "nowrap" }}>
                  <input type="text" aria-label="Header name" value={h.key} placeholder="X-Org-Id" onChange={(e) => {
                    const headers = [...draft.headers]; headers[i] = { ...h, key: e.target.value }; setDraft({ ...draft, headers });
                  }} />
                  <input type="text" aria-label="Header value" value={h.value} onChange={(e) => {
                    const headers = [...draft.headers]; headers[i] = { ...h, value: e.target.value }; setDraft({ ...draft, headers });
                  }} />
                  <button type="button" onClick={() => setDraft({ ...draft, headers: draft.headers.filter((_, j) => j !== i) })}>Remove</button>
                </div>
              ))}
              <div>
                <button type="button" className="link" onClick={() => setDraft({ ...draft, headers: [...draft.headers, { key: "", value: "" }] })}>
                  Add a header
                </button>
              </div>
              <span className="hint small">Headers are stored in plain text, so keep secrets in the API key field.</span>
            </fieldset>
            <div className="row">
              <button className="primary" type="submit" disabled={saving}>{saving ? "Saving…" : "Save provider"}</button>
              <button type="button" onClick={() => setDraft(null)}>Cancel</button>
            </div>
          </form>
        )}

        <div className="list">
          {providers.length === 0 && <p className="muted">No providers yet. Add Nebius, NVIDIA or a server on your network.</p>}
          {providers.map((p) => {
            const t = tests[p.id];
            const last = p.last_test;
            return (
              <article className="item" key={p.id} aria-labelledby={`p${p.id}`}>
                <div className="item-head">
                  <div>
                    <div className="title">
                      <span className={`light ${last.ok === true ? "ok" : last.ok === false ? "fail" : ""}`} aria-hidden />
                      <h3 id={`p${p.id}`}>{p.name}</h3>
                      {!p.enabled && <span className="muted small">(disabled)</span>}
                    </div>
                  </div>
                  <div className="row">
                    <button className="primary" onClick={() => test(p)} disabled={t === "busy"}>Test connection</button>
                    <button onClick={() => { setDraft(toDraft(p)); setShowKey(false); window.scrollTo({ top: 0, behavior: "smooth" }); }}>Edit</button>
                    <button className="danger" onClick={() => remove(p)}>Delete</button>
                  </div>
                </div>
                <div className="meta">
                  <span>{KIND_LABEL[p.kind]}</span>
                  <span><b>{p.base_url}</b></span>
                  <span>Key: <b>{p.api_key_unreadable ? "saved but unreadable, enter it again" : p.api_key_hint ?? "none"}</b></span>
                  <span>Timeout {p.timeout_s} s</span>
                  {p.used_by_slots.length > 0 && <span>Used by {p.used_by_slots.length} model slot{p.used_by_slots.length > 1 ? "s" : ""}</span>}
                </div>
                {t && t !== "busy" ? (
                  <>
                    <TestResultView result={t} busy={false} />
                    {t.models && t.models.length > 0 && (
                      <details>
                        <summary className="small">Models on this provider ({t.models.length})</summary>
                        <ul className="models-list">{t.models.map((m) => <li key={m}>{m}</li>)}</ul>
                      </details>
                    )}
                  </>
                ) : t === "busy" ? (
                  <TestResultView result={null} busy />
                ) : last.at ? (
                  <p className="small muted">Last test {ago(last.at)}: {last.message}</p>
                ) : (
                  <p className="small muted">Not tested yet.</p>
                )}
              </article>
            );
          })}
        </div>
      </section>
    </>
  );
}
