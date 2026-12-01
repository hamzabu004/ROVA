"use client";

import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { getToken, wsUrl } from "./api";
import type { CarPosition, DeviceStatus, LogEntry, PatrolState } from "./types";

interface Live {
  connected: boolean;
  device: DeviceStatus | null;
  patrol: PatrolState | null;
  position: CarPosition | null;
  logs: LogEntry[];
}

const LiveContext = createContext<Live>({ connected: false, device: null, patrol: null, position: null, logs: [] });

export function useLive() {
  return useContext(LiveContext);
}

const MAX_LOGS = 200;

export function LiveProvider({ children }: { children: ReactNode }) {
  const [live, setLive] = useState<Live>({ connected: false, device: null, patrol: null, position: null, logs: [] });
  const retry = useRef(0);

  useEffect(() => {
    let socket: WebSocket | null = null;
    let closedByUs = false;
    let pingTimer: ReturnType<typeof setInterval> | undefined;
    let retryTimer: ReturnType<typeof setTimeout> | undefined;

    const connect = () => {
      const token = getToken();
      if (!token) return;
      socket = new WebSocket(wsUrl("/ws/console", token));
      socket.onopen = () => {
        retry.current = 0;
        setLive((s) => ({ ...s, connected: true }));
        pingTimer = setInterval(() => socket?.readyState === WebSocket.OPEN && socket.send("ping"), 20000);
      };
      socket.onmessage = (event) => {
        const msg = JSON.parse(event.data);
        setLive((s) => {
          switch (msg.type) {
            case "device_status":
              return { ...s, device: msg };
            case "patrol_state":
              return { ...s, patrol: msg };
            case "car_position":
              return { ...s, position: msg };
            case "log_history":
              return { ...s, logs: [...msg.entries].reverse().slice(0, MAX_LOGS) };
            case "log": {
              const { type: _t, ...entry } = msg;
              return { ...s, logs: [entry as LogEntry, ...s.logs].slice(0, MAX_LOGS) };
            }
            default:
              return s;
          }
        });
      };
      socket.onclose = (event) => {
        clearInterval(pingTimer);
        setLive((s) => ({ ...s, connected: false }));
        if (event.code === 4401) {
          window.location.href = "/login";
          return;
        }
        if (!closedByUs) {
          const delay = Math.min(5000, 500 * 2 ** retry.current++);
          retryTimer = setTimeout(connect, delay);
        }
      };
    };

    connect();
    return () => {
      closedByUs = true;
      clearInterval(pingTimer);
      clearTimeout(retryTimer);
      socket?.close();
    };
  }, []);

  return <LiveContext.Provider value={live}>{children}</LiveContext.Provider>;
}
