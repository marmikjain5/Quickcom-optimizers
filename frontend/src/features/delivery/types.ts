export interface Rider {
  rider_id: number;
  name: string;
  home_store_id: number;
  home_store_code: string | null;
  current_lat: number;
  current_lon: number;
  current_node_id: number | null;
  availability_status: string;
  operational_status: string;
  active_order_count: number;
  workload_minutes: number;
  shift_start: string;
  shift_end: string;
  ride_minutes_since_break: number;
  max_active_orders: number;
}

export interface ActiveDelivery {
  delivery_id: number;
  order_id: number;
  customer_id: number | null;
  customer_name: string | null;
  dark_store_id: number;
  store_code: string | null;
  assigned_rider_id: number | null;
  custody_rider_id: number | null;
  custody_rider_name: string | null;
  delivery_status: string;
  packed_at: string;
  dispatched_at: string | null;
  promised_delivery_at: string;
  current_eta: string | null;
  original_eta: string | null;
  eta_seconds_remaining: number | null;
  sla_seconds_remaining: number | null;
  is_at_risk: boolean;
  current_route: number[];
  route_coords: number[][];
  customer_lat: number | null;
  customer_lon: number | null;
  progress: number;
  version: number;
  reassignment_count: number;
}

export interface Incident {
  incident_id: number;
  dedupe_key: string;
  incident_type: string;
  severity: string;
  rider_id: number | null;
  segment_ids: number[];
  location: Record<string, unknown>;
  trigger_source: string;
  detection_latency_ms: number;
  detected_at: string;
  occurred_at: string;
  resolved_at: string | null;
  incident_status: string;
  affected_order_ids: number[];
}

export interface CandidateScore {
  rider_id: number;
  rider_name: string;
  handover_node_id: number;
  t_orig_to_handover_s: number | null;
  t_repl_to_handover_s: number | null;
  t_handover_to_customer_s: number | null;
  post_handover_eta_s: number | null;
  expected_improvement_s: number;
  extra_rider_km: number;
  delay_imposed_s: number;
  p_breach: number;
  eligible: boolean;
  ineligible_reason: string | null;
  score_breakdown: Record<string, number>;
  total_score: number | null;
  is_alternative_handover: boolean;
}

export interface EvaluateReassignmentResponse {
  order_id: number;
  decision: string;
  chosen_rider_id: number | null;
  handover_node_id: number | null;
  new_route: number[];
  original_keep_eta_s: number | null;
  original_reroute_eta_s: number | null;
  best_alternative_eta_s: number | null;
  expected_improvement_s: number;
  reason_text: string;
  decision_latency_ms: number;
  breach_in_progress: boolean;
  candidates: CandidateScore[];
}

export interface HandoverResponse {
  handover_id: number;
  order_id: number;
  original_rider_id: number;
  replacement_rider_id: number;
  handover_node_id: number;
  status: string;
  original_confirmed_at: string | null;
  replacement_confirmed_at: string | null;
  completed_at: string | null;
  abort_reason: string | null;
  updated_custody_rider_id: number | null;
  updated_eta: string | null;
  delivery_status: string | null;
}

export interface ReassignmentRecord {
  reassignment_id: number;
  order_id: number;
  previous_rider_id: number | null;
  new_rider_id: number;
  reason: string;
  original_eta: string | null;
  revised_eta: string | null;
  expected_improvement: number;
  handover_location: { node_id?: number; lat?: number; lon?: number } | null;
  handover_status: string;
  reassigned_at: string;
}

export interface RecoveryDecisionRecord {
  decision_id: number;
  incident_id: number | null;
  order_id: number;
  decided_at: string;
  decision: string;
  original_eta: string | null;
  best_alternative_eta: string | null;
  expected_improvement_s: number;
  candidates_json: CandidateScore[];
  chosen_rider_id: number | null;
  reason_text: string;
  decision_latency_ms: number;
}

export interface RecoveryAnalytics {
  total_disruptions: number;
  open_incidents: number;
  orders_affected: number;
  orders_recovered: number;
  recovery_rate_pct: number;
  sla_breaches: number;
  avg_detection_latency_ms: number;
  avg_decision_latency_ms: number;
  avg_eta_improvement_s: number;
  total_reassignments: number;
  active_deliveries_count: number;
  escalated_count: number;
  rider_workloads: Array<{
    rider_id: number;
    name: string;
    store_id: number;
    active_orders: number;
    workload_minutes: number;
    operational_status: string;
    availability_status: string;
  }>;
  decision_breakdown: Record<string, number>;
}

export interface NetworkSegment {
  segment_id: number;
  from_node: number;
  to_node: number;
  from_lat: number;
  from_lon: number;
  to_lat: number;
  to_lon: number;
  length_m: number;
  base_speed_kmph: number;
  road_type: string;
  road_status: string;
  traffic_multiplier: number;
  is_blocked: boolean;
}

export interface NetworkData {
  stores: Array<{
    id: number;
    code: string;
    name: string;
    city: string;
    lat: number;
    lon: number;
    hub_node_id: number | null;
  }>;
  nodes: Array<{
    node_id: number;
    dark_store_id: number | null;
    lat: number;
    lon: number;
    is_arterial_junction: boolean;
  }>;
  segments: NetworkSegment[];
  traffic_version: number;
}

export interface LiveSimState {
  status: string;
  scenario: string;
  seed: number;
  speed_factor: number;
  tick_count: number;
  demo_order_id: number | null;
  events_feed: Array<{ stage: string; detail: string; timestamp: string }>;
}

export interface ScenarioStat {
  mean: number;
  std: number;
  min: number;
  max: number;
}

export interface ScenarioMatrixResult {
  seeds: number[];
  rescue_delay_minutes: number;
  scenarios: string[];
  modes: string[];
  scale_benchmark_500_orders?: {
    concurrent_active_orders: number;
    simultaneous_burst_orders: number;
    initial_dispatch?: { mean_ms: number; p95_ms: number; max_ms: number };
    compute_only_recovery?: { mean_ms: number; p95_ms: number; max_ms: number };
    persisted_e2e_recovery?: { persisted_handovers: number; mean_ms: number; p95_ms: number; max_ms: number };
    per_order_mean_ms: number;
    per_order_p95_ms: number;
    per_order_max_ms: number;
    target_under_2000ms_passed: boolean;
  };
  summary: Record<
    string,
    {
      modes: Record<string, Record<string, ScenarioStat>>;
      ps_vs_baseline?: {
        delivery_time_reduction_pct: number;
        on_time_relative_gain_pct: number;
        on_time_pp_gain: number;
        cost_delta_pct: number;
        delivery_or_ontime_pass: boolean;
        cost_not_higher_pass: boolean;
        eta_mae_under_2min_pass: boolean;
        zero_violations_pass: boolean;
        overall_ps_kpi_pass: boolean;
      };
    }
  >;
}
