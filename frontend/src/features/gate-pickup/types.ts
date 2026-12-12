export type F06Mode = "baseline" | "proposed" | "proposed_f06";
export type F06Scenario = "normal" | "surge_and_disruption";
export type CodeStatus =
  | "GENERATED"
  | "SENT"
  | "PARCEL_AT_GATE"
  | "COLLECTED"
  | "EXPIRED"
  | "LOCKED"
  | "CANCELLED";

export interface GatePickupStatus {
  feature: string;
  flag_env_var: string;
  enabled: boolean;
  code_mode: "simulation" | "production";
  code_length: number;
  code_expiry_min: number;
  code_max_failed_attempts: number;
  priority_fee_inr: number;
  priority_cap_pct: number;
  priority_cap_window_min: number;
  doorstep_handover_min: [number, number];
  gate_handover_min: [number, number];
  scenarios: F06Scenario[];
  results_available: boolean;
}

export interface Stat {
  mean: number;
  std: number;
  min: number;
  max: number;
}

export interface ClassStats {
  count: Stat;
  avg_min: Stat;
  p90_min: Stat;
  on_time_pct: Stat;
}

export type ModeSummary = Record<string, Stat> & {
  delivery_by_class: Record<"normal" | "priority" | "gate_pickup", ClassStats>;
};

export interface PsEvaluation {
  delivery_time_reduction_pct: number;
  on_time_relative_gain_pct: number;
  on_time_pp_gain: number;
  cost_delta_pct: number;
  overall_ps_kpi_pass: boolean;
}

export interface ScenarioSummary {
  modes: Record<F06Mode, ModeSummary>;
  proposed_vs_baseline: PsEvaluation;
  f06_vs_baseline: PsEvaluation;
  f06_vs_proposed: PsEvaluation;
  sla_breaches_avoided_by_f06: Record<string, Stat>;
}

export interface F06Results {
  seeds: number[];
  scenarios: F06Scenario[];
  modes: F06Mode[];
  summary: Record<F06Scenario, ScenarioSummary>;
  decision_latency_benchmark: { active_orders: number; mean_ms: number; p95_ms: number; max_ms: number; pass: boolean };
}

export interface PublicCode {
  order_id: string;
  society_id: string;
  status: CodeStatus;
  code: string;
  failed_attempts: number;
  ops_flagged: boolean;
  custody_rider_id: number | null;
  created_at_min: number;
  at_gate_at_min: number | null;
  expires_at_min: number | null;
  collected_at_min: number | null;
  cancel_reason: string | null;
}

export interface GateWithParcels {
  society_id: string;
  name: string;
  store_id: number;
  lat: number;
  lon: number;
  parcels_waiting: number;
}

export interface ActivePriorityOrder {
  order_id: string;
  store_id: number;
  lat: number;
  lon: number;
  status: string;
  action: string | null;
}

export interface Snapshot {
  t_min: number;
  clock: string;
  active_orders: number;
  riders_on_trip: number;
  code_status_counts: Record<CodeStatus, number>;
  gates_with_parcels: GateWithParcels[];
  priority_orders_active: ActivePriorityOrder[];
  recent_codes: PublicCode[];
}

export interface Society {
  society_id: string;
  dark_store_id: number;
  name: string;
  is_gated: boolean;
  has_guard_desk: boolean;
  gate_lat: number;
  gate_lon: number;
  avg_walk_min: number;
}

export interface ReplayResult {
  mode: F06Mode;
  feature_flag_effective: boolean;
  seed: number;
  scenario: F06Scenario;
  avg_delivery_time_min: number;
  on_time_rate_pct: number;
  gate_codes: Record<CodeStatus, number>;
  snapshots: Snapshot[];
  societies: Society[];
  stores: { store_id: number; name: string; lat: number; lon: number }[];
}

export interface VerifyResult {
  ok: boolean;
  status: CodeStatus;
  reason: string;
  attempts_left: number;
}
