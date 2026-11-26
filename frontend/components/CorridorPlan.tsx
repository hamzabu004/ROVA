"use client";

import type { CarPosition, PatrolState, RoomsConfig } from "@/lib/types";
import { roomStatusText } from "@/lib/words";

const W = 1000;
const X0 = 70;
const BEHIND_HOME = 34;
const USABLE = 900;
const ROOM_DEPTH = 125;
const TOP = 30;
const DOOR_M = 0.9;
const ROOM_HALF_M = 1.6;
const LOOKING = new Set(["ReadingPlate", "VerifyingPlace", "InspectingDoor"]);

interface Props {
  rooms: RoomsConfig;
  patrol: PatrolState | null;
  position: CarPosition | null;
  selected: Set<string>;
  carPresent: boolean;
}

export function CorridorPlan({ rooms, patrol, position, selected, carPresent }: Props) {
  const s = USABLE / rooms.corridor_length_m;
  const cw = rooms.corridor_width_m * s;
  const wallTop = TOP + ROOM_DEPTH;
  const wallBottom = wallTop + cw;
  const cy = wallTop + cw / 2;
  const xEnd = X0 + USABLE;
  const xStart = X0 - BEHIND_HOME;
  const H = wallBottom + ROOM_DEPTH + 55;
  const px = (m: number) => X0 + m * s;

  const progress = new Map((patrol?.rooms ?? []).map((r) => [r.room_id, r]));

  // Corridor walls with gaps for the doors on each side.
  function wallSegments(side: "left" | "right") {
    const gaps = rooms.rooms
      .filter((r) => r.door_side === side)
      .map((r) => [px(r.position_m - DOOR_M / 2), px(r.position_m + DOOR_M / 2)] as const)
      .sort((a, b) => a[0] - b[0]);
    const segs: [number, number][] = [];
    let start = xStart;
    for (const [a, b] of gaps) {
      segs.push([start, a]);
      start = b;
    }
    segs.push([start, xEnd]);
    return segs;
  }

  const car = position ?? { x_m: 0, y_m: 0, heading_deg: 0 };
  const carX = px(car.x_m);
  const carY = cy - car.y_m * s;
  const looking = patrol ? LOOKING.has(patrol.state) : false;

  const ticks = [];
  for (let m = 0; m <= rooms.corridor_length_m; m += 2) ticks.push(m);

  return (
    <svg className="plan" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Floor plan of ${rooms.corridor_name} with the car's position`}>
      <defs>
        <pattern id="hatch" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
          <rect width="8" height="8" fill="#f8faf9" />
          <line x1="0" y1="0" x2="0" y2="8" stroke="#ccd5d9" strokeWidth="3" />
        </pattern>
      </defs>

      <rect className="floor" x={xStart} y={wallTop} width={xEnd - xStart} height={cw} />
      {ticks.map((m) => (
        <line key={`g${m}`} className="gridline" x1={px(m)} x2={px(m)} y1={wallTop} y2={wallBottom} />
      ))}

      {rooms.rooms.map((room) => {
        const top = room.door_side === "left";
        const y = top ? TOP : wallBottom;
        const x = px(room.position_m - ROOM_HALF_M);
        const w = ROOM_HALF_M * 2 * s;
        const p = progress.get(room.id);
        const cls = p ? p.status : selected.has(room.id) ? "selected" : "";
        const hinge = px(room.position_m - DOOR_M / 2);
        const doorWall = top ? wallTop : wallBottom;
        const leafEnd = top ? doorWall - DOOR_M * s : doorWall + DOOR_M * s;
        const sweep = top ? 1 : 0;
        const labelY = top ? TOP + 30 : wallBottom + ROOM_DEPTH - 36;
        return (
          <g key={room.id}>
            <rect className={`room ${cls}`} x={x} y={y} width={w} height={ROOM_DEPTH} />
            <path
              className="partition"
              d={top ? `M${x},${doorWall} V${TOP} H${x + w} V${doorWall}` : `M${x},${doorWall} V${y + ROOM_DEPTH} H${x + w} V${doorWall}`}
            />
            <line className="leaf" x1={hinge} y1={doorWall} x2={hinge} y2={leafEnd} />
            <path className="swing" d={`M${hinge},${leafEnd} A${DOOR_M * s},${DOOR_M * s} 0 0 ${sweep} ${hinge + DOOR_M * s},${doorWall}`} />
            <text className="roomlabel" x={x + w / 2} y={labelY} textAnchor="middle">{room.plate}</text>
            <text className="roomstate" x={x + w / 2} y={labelY + 22} textAnchor="middle">
              {p ? roomStatusText(p) : selected.has(room.id) ? "Selected" : ""}
            </text>
          </g>
        );
      })}

      {wallSegments("left").map(([a, b], i) => (
        <line key={`wl${i}`} className="wall" x1={a} x2={b} y1={wallTop} y2={wallTop} />
      ))}
      {wallSegments("right").map(([a, b], i) => (
        <line key={`wr${i}`} className="wall" x1={a} x2={b} y1={wallBottom} y2={wallBottom} />
      ))}
      <line className="wall" x1={xStart} x2={xStart} y1={wallTop} y2={wallBottom} />
      <line className="wall" x1={xEnd} x2={xEnd} y1={wallTop} y2={wallBottom} />

      <g aria-hidden>
        <circle className="home" cx={px(0)} cy={cy} r={17} />
        <line className="home" x1={px(0) - 12} x2={px(0) + 12} y1={cy} y2={cy} />
        <line className="home" x1={px(0)} x2={px(0)} y1={cy - 12} y2={cy + 12} />
        <text className="dim" x={px(0)} y={wallBottom - 10} textAnchor="middle">Home</text>
      </g>

      <g
        className={carPresent ? "car" : "car absent"}
        style={{ transform: `translate(${carX}px, ${carY}px) rotate(${-car.heading_deg}deg)` }}
      >
        <path className={looking ? "cone looking" : "cone"} d="M14,0 L80,-38 A76,76 0 0 1 80,38 Z" />
        <rect className="car-wheel" x={-16} y={-17} width={11} height={5} rx={1.5} />
        <rect className="car-wheel" x={5} y={-17} width={11} height={5} rx={1.5} />
        <rect className="car-wheel" x={-16} y={12} width={11} height={5} rx={1.5} />
        <rect className="car-wheel" x={5} y={12} width={11} height={5} rx={1.5} />
        <rect className="car-body" x={-19} y={-13} width={38} height={26} rx={5} />
        <rect x={6} y={-6} width={8} height={12} rx={2} fill="#f8faf9" />
      </g>

      {ticks.map((m) => (
        <g key={`t${m}`}>
          <line stroke="#9aa9b3" x1={px(m)} x2={px(m)} y1={H - 30} y2={H - 22} />
          <text className="dim" x={px(m)} y={H - 6} textAnchor="middle">{m} m</text>
        </g>
      ))}
      <line stroke="#9aa9b3" x1={X0} x2={xEnd} y1={H - 26} y2={H - 26} />
    </svg>
  );
}
