"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { ModelSlot, Provider, TestResult } from "@/lib/types";
import { ago } from "@/lib/words";
import { Notice, type NoticeData } from "@/components/Notice";
import { TestResultView } from "@/components/TestResultView";

type Edit = Pick<ModelSlot, "provider_id" | "model_id" | "temperature" | "max_tokens" | "timeout_s">;

function pick(s: ModelSlot): Edit {
  return { provider_id: s.provider_id, model_id: s.model_id, temperature: s.temperature, max_tokens: s.max_tokens, timeout_s: s.timeout_s };
}

function SlotRow({
  slot, providers, modelLists, onLoadModels, onSaved,
}: {
  slot: ModelSlot;
  providers: Provider[];
  modelLists: Record<number, string[] | string>;
  onLoadModels: (providerId: number) => void;
  onSaved: (s: ModelSlot) => void;
}) {
  const [edit, setEdit] = useState<Edit>(pick(slot));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [test, setTest] = useState<TestResult | null>(null);
  const [testing, setTesting] = useState(false);

  useEffect(() => setEdit(pick(slot)), [slot]);

  const dirty = JSON.stringify(edit) !== JSON.stringify(pick(slot));
  const list = edit.provider_id != null ? modelLists[edit.provider_id] : undefined;
  const listId = `models-${slot.slot}`;
  const usable = providers.filter((p) => p.enabled || p.id === slot.provider_id);

  async function save() {
    setSaving(true);
    setError(null);
    try {
      const saved = await api<ModelSlot>(`/admin/model-slots/${slot.slot}`, { method: "PUT", body: edit });
      onSaved(saved);
      setTest(null);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSaving(false);
    }
  }

  async function runTest() {
    setTesting(true);
    setError(null);
    try {
      setTest(await api<TestResult>(`/admin/model-slots/${slot.slot}/test`, { method: "POST" }));
    } catch (e) {
      setTest({ ok: false, message: (e as Error).message, latency_ms: null });
    } finally {
      setTesting(false);
    }
  }

  return (
    <article className="item" aria-labelledby={`slot-${slot.slot}`}>
      <div className="item-head">
        <div>
          <div className="title">
            <span className={`light ${slot.ready ? "ok" : ""}`} aria-hidden />
            <h3 id={`slot-${slot.slot}`}>{slot.label}</h3>
          </div>
          <p className="small muted">
            {slot.description} {slot.needs_image ? "Needs a vision model." : ""}
          </p>
        </div>
        <div className="row">
          <button className="primary" onClick={save} disabled={!dirty || saving}>{saving ? "Saving…" : "Save"}</button>
          <button onClick={runTest} disabled={dirty || testing || !slot.ready} title={dirty ? "Save first" : undefined}>
            Test
          </button>
        </div>
      </div>

      <div className="grid-2">
        <label className="field">
          Provider
          <select
            value={edit.provider_id ?? ""}
            onChange={(e) => setEdit({ ...edit, provider_id: e.target.value ? Number(e.target.value) : null })}
          >
            <option value="">Not set</option>
            {usable.map((p) => (
              <option key={p.id} value={p.id}>{p.name}</option>
            ))}
          </select>
        </label>
        <label className="field">
          Model
          <input
            type="text"
            list={listId}
            value={edit.model_id}
            onChange={(e) => setEdit({ ...edit, model_id: e.target.value })}
            placeholder={`e.g. ${slot.suggested_model}`}
            spellCheck={false}
          />
          <datalist id={listId}>
            {Array.isArray(list) && list.map((m) => <option key={m} value={m} />)}
          </datalist>
          <span className="hint">
            Suggested: {slot.suggested_model}.{" "}
            {edit.provider_id != null && (
              list === "loading" ? "Loading models…" :
              typeof list === "string" ? <span className="tag-review">{list}</span> :
              Array.isArray(list) ? `${list.length} models available to pick from.` :
              <button type="button" className="link" onClick={() => onLoadModels(edit.provider_id!)}>Load the model list</button>
            )}
          </span>
        </label>
      </div>

      <div className="grid-3">
        {slot.endpoint === "chat" && (
          <>
            <label className="field">
              Temperature
              <input type="number" step={0.1} min={0} max={2} value={edit.temperature} onChange={(e) => setEdit({ ...edit, temperature: Number(e.target.value) })} />
            </label>
            <label className="field">
              Max tokens
              <input type="number" min={1} max={8192} value={edit.max_tokens} onChange={(e) => setEdit({ ...edit, max_tokens: Number(e.target.value) })} />
            </label>
          </>
        )}
        <label className="field">
          Timeout (seconds)
          <input type="number" min={1} max={120} value={edit.timeout_s} onChange={(e) => setEdit({ ...edit, timeout_s: Number(e.target.value) })} />
        </label>
      </div>

      {error && <div className="notice error" role="alert">{error}</div>}
      <TestResultView result={test} busy={testing} />
      <p className="small muted">
        {slot.ready ? `In use: ${slot.model_id} on ${slot.provider_name}.` : "Not ready: choose a provider and a model, then save."} Changed {ago(slot.updated_at)}.
      </p>
    </article>
  );
}

export default function ModelsPage() {
  const [slots, setSlots] = useState<ModelSlot[]>([]);
  const [providers, setProviders] = useState<Provider[]>([]);
  const [modelLists, setModelLists] = useState<Record<number, string[] | string>>({});
  const [notice, setNotice] = useState<NoticeData | null>(null);

  const load = useCallback(async () => {
    try {
      const [s, p] = await Promise.all([
        api<{ slots: ModelSlot[] }>("/admin/model-slots"),
        api<{ providers: Provider[] }>("/admin/providers"),
      ]);
      setSlots(s.slots);
      setProviders(p.providers);
    } catch (e) {
      setNotice({ kind: "error", text: (e as Error).message });
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function loadModels(providerId: number) {
    setModelLists((m) => ({ ...m, [providerId]: "loading" }));
    try {
      const res = await api<{ models: string[] }>(`/admin/providers/${providerId}/models`);
      setModelLists((m) => ({ ...m, [providerId]: res.models }));
    } catch (e) {
      setModelLists((m) => ({ ...m, [providerId]: (e as Error).message }));
    }
  }

  return (
    <>
      <Notice notice={notice} onClose={() => setNotice(null)} />
      <section className="panel">
        <div className="panel-head">
          <div>
            <h2>Which model does each job</h2>
            <p>
              Changes take effect on the next request, with no restart. Add or fix connections on the <Link href="/providers">Providers</Link> page.
            </p>
          </div>
        </div>
        <div className="list">
          {slots.map((slot) => (
            <SlotRow
              key={slot.slot}
              slot={slot}
              providers={providers}
              modelLists={modelLists}
              onLoadModels={loadModels}
              onSaved={(saved) => {
                setSlots((all) => all.map((s) => (s.slot === saved.slot ? saved : s)));
                setNotice({ kind: "ok", text: `${saved.label} now uses ${saved.model_id || "no model"}${saved.provider_name ? ` on ${saved.provider_name}` : ""}.` });
              }}
            />
          ))}
        </div>
      </section>
    </>
  );
}
