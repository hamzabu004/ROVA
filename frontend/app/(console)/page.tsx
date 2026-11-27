"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { useLive } from "@/lib/live";
import type { RoomsConfig } from "@/lib/types";
import { describeState, resultFacts, roomStatusText } from "@/lib/words";
import { CorridorPlan } from "@/components/CorridorPlan";
import { DrivePad, type Direction } from "@/components/DrivePad";
import { EventLog } from "@/components/EventLog";
import { Notice, type NoticeData } from "@/components/Notice";

const ENDED = new Set(["Idle", "Completed", "Cancelled", "Failed"]);

export default function ControlPage() {
  const { device, patrol, position, logs, connected } = useLive();
  const [rooms, setRooms] = useState<RoomsConfig | null>(null);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [notice, setNotice] = useState<NoticeData | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  useEffect(() => {
    api<RoomsConfig>("/rooms")
      .then((cfg) => {
        setRooms(cfg);
        setSelected(new Set(cfg.rooms.map((r) => r.id)));
      })
      .catch((e) => setNotice({ kind: "error", text: (e as Error).message }));
  }, []);

  const carPresent = device?.state === "online" || device?.state === "simulated";
  const state = patrol?.state ?? "Idle";
  const running = !ENDED.has(state);
  const manual = patrol?.control === "manual";
  const roomName = useMemo(() => {
    const r = rooms?.rooms.find((x) => x.id === patrol?.current_room_id);
    return r?.plate ?? null;
  }, [rooms, patrol?.current_room_id]);

  async function send(body: Record<string, unknown>, quiet = false): Promise<boolean> {
    try {
      await api("/commands", { method: "POST", body });
      if (!quiet) setNotice(null);
      return true;
    } catch (e) {
      const err = e as ApiError;
      setNotice({ kind: err.code === "device_offline" ? "error" : "warn", text: err.message });
      return false;
    }
  }

  async function action(name: string, body: Record<string, unknown>) {
    setBusy(name);
    await send(body);
    setBusy(null);
  }

  function toggle(id: string) {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  const orderedRooms = rooms ? [...rooms.rooms].sort((a, b) => a.position_m - b.position_m) : [];
  const progressById = new Map((patrol?.rooms ?? []).map((r) => [r.room_id, r]));

  return (
    <>
      <Notice notice={notice} onClose={() => setNotice(null)} />

      {connected && device?.state === "offline" && (
        <div className="notice warn">
          <span>
            No car is connected. Commands will be refused until the phone app connects or you{" "}
            <Link href="/settings">switch on the simulated car</Link>.
          </span>
        </div>
      )}

      <section className="panel" aria-labelledby="plan-title">
        <div className="panel-head">
          <div>
            <h2 id="plan-title" className="plan-state">
              {carPresent ? describeState(state, roomName) : "No car connected"}
            </h2>
            <p>
              {rooms?.corridor_name ?? "Corridor"}
              {patrol?.patrol_id ? `, patrol ${patrol.patrol_id}` : ""}
              {device?.state === "simulated" ? ". Simulated car: positions and results are not real." : ""}
            </p>
          </div>
        </div>
        {rooms && (
          <CorridorPlan rooms={rooms} patrol={patrol} position={position} selected={running ? new Set() : selected} carPresent={carPresent} />
        )}
      </section>

      <div className="cols">
        <section className="panel" aria-labelledby="patrol-title">
          <div className="panel-head">
            <h2 id="patrol-title">Patrol</h2>
            <p>The car visits rooms in corridor order and returns home.</p>
          </div>

          <ul className="rooms">
            {orderedRooms.map((room) => {
              const p = progressById.get(room.id);
              const current = running && patrol?.current_room_id === room.id;
              return (
                <li key={room.id} className={current ? "current" : undefined}>
                  <input
                    type="checkbox"
                    aria-label={`Include ${room.plate}`}
                    checked={selected.has(room.id)}
                    disabled={running}
                    onChange={() => toggle(room.id)}
                    className="check"
                  />
                  <div>
                    <span className="name">{room.plate}</span>{" "}
                    <span className="muted small">
                      {room.position_m} m, door on the {room.door_side}
                    </span>
                  </div>
                  {p && (
                    <div className="facts">
                      <span className={p.status === "uncertain" ? "tag-review" : undefined}>{roomStatusText(p)}</span>
                      {p.result &&
                        resultFacts(p.result).map((f) => (
                          <span key={f.label} className={f.unknown ? "unknown" : undefined}>
                            <b>{f.label}</b> {f.value}
                          </span>
                        ))}
                      {p.result && <span className="muted">confidence {Math.round(p.result.confidence * 100)}%</span>}
                      {p.simulated && p.status !== "pending" && <span className="tag-sim">Simulated</span>}
                    </div>
                  )}
                </li>
              );
            })}
          </ul>

          <div className="row">
            <button
              className="primary"
              disabled={running || selected.size === 0 || busy !== null}
              onClick={() => action("start", { type: "start_patrol", room_ids: [...selected] })}
            >
              {busy === "start" ? "Starting…" : `Start patrol (${selected.size} room${selected.size === 1 ? "" : "s"})`}
            </button>
            <button disabled={!running || busy !== null} onClick={() => action("cancel", { type: "cancel_patrol" })}>
              Cancel patrol
            </button>
            <button disabled={busy !== null} onClick={() => action("home", { type: "return_home" })}>
              Return home
            </button>
          </div>
        </section>

        <section className="panel" aria-labelledby="drive-title">
          <div className="panel-head">
            <h2 id="drive-title">Driving</h2>
            <p className={manual ? "control-mode manual" : "control-mode"}>
              {manual ? "You are driving" : running ? "The car is driving itself" : "Car is idle"}
            </p>
          </div>

          <div className="row">
            <button disabled={!running || manual || busy !== null} onClick={() => action("takeover", { type: "takeover" })}>
              Take over
            </button>
            <button disabled={!manual || busy !== null} onClick={() => action("handback", { type: "handback" })}>
              Hand back
            </button>
          </div>

          <DrivePad
            disabled={running && !manual}
            onDrive={(direction: Direction) => send({ type: "manual_drive", direction }, true)}
            onStop={() => void send({ type: "stop" }, true)}
          />
          <p className="small muted">
            {running && !manual ? "Take over to drive during a patrol. " : ""}Hold a button, or focus the pad and hold an arrow key.
          </p>

          <button className="estop" onClick={() => action("estop", { type: "estop" })}>
            Emergency stop
          </button>
        </section>
      </div>

      <section className="panel" aria-labelledby="log-title">
        <div className="panel-head">
          <h2 id="log-title">Event log</h2>
          <p>Newest first. Commands, car status and settings changes.</p>
        </div>
        <EventLog entries={logs} />
      </section>
    </>
  );
}
