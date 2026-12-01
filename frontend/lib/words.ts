import type { DoorResult, RoomProgress } from "./types";

/** Plain-language patrol states for the operator. Keys are the contract state names. */
export function describeState(state: string, room?: string | null): string {
  const at = room ? ` ${room}` : "";
  const map: Record<string, string> = {
    Idle: "Waiting at the home spot",
    SyncingMap: "Loading the corridor map",
    MovingToDoor: `Driving to${at || " the next door"}`,
    ArrivedEstimate: `Arrived near${at || " the door"}`,
    ReadingPlate: `Reading the door plate${room ? ` at ${room}` : ""}`,
    VerifyingPlace: "Checking this is the right room",
    UncertainLocation: "Not sure which room this is",
    InspectingDoor: `Checking${at || " the room"} from the doorway`,
    RecordingEvidence: "Saving the result",
    NextOrHome: "Choosing the next stop",
    ReturningHome: "Returning to the home spot",
    ManualTakeover: "You are driving",
    ObstacleWait: "Waiting for the path to clear",
    Completed: "Patrol finished",
    Cancelled: "Patrol stopped",
    Failed: "Patrol failed",
  };
  return map[state] ?? state;
}

const words: Record<string, string> = {
  open: "open",
  ajar: "half open",
  closed: "closed",
  occupied: "occupied",
  no_one_visible: "no one visible",
  empty: "empty",
  cannot_determine: "can't tell",
  on: "on",
  off: "off",
  light_under_door: "light under the door",
};

export function w(value: string): string {
  return words[value] ?? value.replace(/_/g, " ");
}

export function resultFacts(r: DoorResult): { label: string; value: string; unknown: boolean }[] {
  const occupancy = r.occupancy === "occupied" && r.occupant_count ? `occupied, ${r.occupant_count} people` : w(r.occupancy);
  return [
    { label: "Door", value: w(r.door_state), unknown: r.door_state === "cannot_determine" },
    { label: "People", value: occupancy, unknown: r.occupancy === "cannot_determine" },
    { label: "Lights", value: w(r.lights), unknown: r.lights === "cannot_determine" },
    { label: "Projector", value: w(r.projector), unknown: r.projector === "cannot_determine" },
  ];
}

export function roomStatusText(room: RoomProgress): string {
  switch (room.status) {
    case "pending":
      return "Waiting";
    case "in_progress":
      return "Checking now";
    case "done":
      return "Checked";
    case "uncertain":
      return room.plate_read ? `Plate read as "${room.plate_read}", needs review` : "Plate unreadable, needs review";
    case "skipped":
      return "Skipped";
  }
}

export function timeOf(iso: string | null | undefined): string {
  if (!iso) return "";
  return new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

export function ago(iso: string | null | undefined): string {
  if (!iso) return "never";
  const s = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 1000));
  if (s < 60) return `${s} s ago`;
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  return new Date(iso).toLocaleString();
}
