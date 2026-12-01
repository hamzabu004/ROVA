"use client";

import { useEffect, useRef, useState } from "react";

export type Direction = "forward" | "backward" | "left" | "right";

const KEYS: Record<string, Direction> = {
  ArrowUp: "forward",
  ArrowDown: "backward",
  ArrowLeft: "left",
  ArrowRight: "right",
};
const REPEAT_MS = 200;

interface Props {
  disabled: boolean;
  /** Returns false when the command was refused, so holding stops sending. */
  onDrive: (direction: Direction) => Promise<boolean>;
  onStop: () => void;
}

export function DrivePad({ disabled, onDrive, onStop }: Props) {
  const [held, setHeld] = useState<Direction | null>(null);
  const timer = useRef<ReturnType<typeof setInterval> | null>(null);
  const heldRef = useRef<Direction | null>(null);

  function release(sendStop = true) {
    if (timer.current) clearInterval(timer.current);
    timer.current = null;
    if (heldRef.current && sendStop) onStop();
    heldRef.current = null;
    setHeld(null);
  }

  async function press(direction: Direction) {
    if (disabled || heldRef.current) return;
    heldRef.current = direction;
    setHeld(direction);
    const ok = await onDrive(direction);
    if (!ok) return release(false);
    timer.current = setInterval(async () => {
      if (heldRef.current !== direction) return;
      if (!(await onDrive(direction))) release(false);
    }, REPEAT_MS);
  }

  useEffect(() => () => release(false), []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (disabled) release(false);
  }, [disabled]); // eslint-disable-line react-hooks/exhaustive-deps

  function button(direction: Direction, cls: string, label: string, glyph: string) {
    return (
      <button
        type="button"
        className={`${cls} ${held === direction ? "held" : ""}`}
        aria-label={label}
        disabled={disabled}
        onPointerDown={(e) => {
          e.currentTarget.setPointerCapture(e.pointerId);
          press(direction);
        }}
        onPointerUp={() => release()}
        onPointerCancel={() => release()}
        onKeyDown={(e) => {
          if ((e.key === "Enter" || e.key === " ") && !e.repeat) {
            e.preventDefault();
            press(direction);
          }
        }}
        onKeyUp={(e) => {
          if (e.key === "Enter" || e.key === " ") release();
        }}
      >
        <span aria-hidden>{glyph}</span>
      </button>
    );
  }

  return (
    <div
      className="pad"
      role="group"
      aria-label="Drive the car. Hold a button or an arrow key."
      onKeyDown={(e) => {
        const d = KEYS[e.key];
        if (d) {
          e.preventDefault();
          if (!e.repeat) press(d);
        }
      }}
      onKeyUp={(e) => {
        if (KEYS[e.key]) release();
      }}
    >
      {button("forward", "up", "Forward", "▲")}
      {button("left", "left", "Turn left", "◀")}
      <button type="button" className="stop" disabled={disabled} onClick={() => { release(false); onStop(); }}>
        Stop
      </button>
      {button("right", "right", "Turn right", "▶")}
      {button("backward", "down", "Backward", "▼")}
    </div>
  );
}
