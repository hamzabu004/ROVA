export type DeviceState = "online" | "simulated" | "offline";

export interface DeviceStatus {
  type: "device_status";
  state: DeviceState;
  source: "phone" | "simulator" | null;
  device_id: string | null;
  last_seen_at: string | null;
  seconds_since_seen: number | null;
  battery_v: number | null;
  app_version: string | null;
  heartbeat_timeout_s: number;
}

export interface DoorResult {
  door_state: string;
  occupancy: string;
  occupant_count: number | null;
  whole_room_visible: boolean;
  lights: string;
  projector: string;
  confidence: number;
}

export interface RoomProgress {
  room_id: string;
  plate: string;
  status: "pending" | "in_progress" | "done" | "uncertain" | "skipped";
  plate_read: string | null;
  result: DoorResult | null;
  simulated: boolean;
}

export interface PatrolState {
  type: "patrol_state";
  simulated: boolean;
  patrol_id: string | null;
  state: string;
  control: "autonomous" | "manual";
  current_room_id: string | null;
  rooms: RoomProgress[];
}

export interface CarPosition {
  type: "car_position";
  simulated: boolean;
  x_m: number;
  y_m: number;
  heading_deg: number;
  corridor_length_m: number;
}

export interface LogEntry {
  at: string;
  level: "info" | "warn" | "error";
  source: string;
  message: string;
}

export interface Room {
  id: string;
  plate: string;
  position_m: number;
  door_side: "left" | "right";
}

export interface RoomsConfig {
  corridor_id: string;
  corridor_name: string;
  corridor_length_m: number;
  corridor_width_m: number;
  rooms: Room[];
}

export type ProviderKind = "nebius" | "nvidia" | "openai_compatible";

export interface Provider {
  id: number;
  name: string;
  kind: ProviderKind;
  base_url: string;
  has_api_key: boolean;
  api_key_hint: string | null;
  api_key_unreadable: boolean;
  timeout_s: number;
  headers: Record<string, string>;
  enabled: boolean;
  used_by_slots: string[];
  last_test: { ok: boolean | null; at: string | null; message: string | null; latency_ms: number | null };
}

export interface ModelSlot {
  slot: string;
  label: string;
  description: string;
  endpoint: "chat" | "embeddings";
  needs_image: boolean;
  suggested_model: string;
  provider_id: number | null;
  provider_name: string | null;
  model_id: string;
  temperature: number;
  max_tokens: number;
  timeout_s: number;
  updated_at: string;
  ready: boolean;
}

export interface TestResult {
  ok: boolean;
  message: string;
  latency_ms: number | null;
  reply?: string;
  tokens_in?: number | null;
  tokens_out?: number | null;
  dimensions?: number;
  sent_image?: boolean;
  model_count?: number;
  models?: string[];
}
