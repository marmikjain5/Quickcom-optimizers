import { apiFetch, buildQueryString } from "../../api/client";
import type {
  ActiveDelivery,
  EvaluateReassignmentResponse,
  HandoverResponse,
  Incident,
  LiveSimState,
  NetworkData,
  NetworkSegment,
  ReassignmentRecord,
  RecoveryAnalytics,
  RecoveryDecisionRecord,
  Rider,
  ScenarioMatrixResult,
} from "./types";

export const deliveryApi = {
  getRiders: (params?: { store_id?: number; status?: string }) =>
    apiFetch<Rider[]>(`/api/riders${buildQueryString(params || {})}`),

  getActiveDeliveries: (params?: { store?: number; status?: string; at_risk?: boolean }) =>
    apiFetch<ActiveDelivery[]>(`/api/deliveries/active${buildQueryString(params || {})}`),

  getIncidents: (params?: { status?: string }) =>
    apiFetch<Incident[]>(`/api/incidents${buildQueryString(params || {})}`),

  createIncident: (payload: {
    incident_type: string;
    rider_id?: number | null;
    segment_ids?: number[];
    severity?: string;
    duration_minutes?: number;
    road_status?: string;
    auto_recover?: boolean;
  }) =>
    apiFetch<{ incident: Incident | null; decisions_count: number; message?: string }>(
      "/api/incidents/create",
      { method: "POST", body: JSON.stringify(payload) }
    ),

  resolveIncident: (incidentId: number) =>
    apiFetch<Incident>(`/api/incidents/${incidentId}/resolve`, { method: "POST" }),

  evaluateReassignment: (orderId: number) =>
    apiFetch<EvaluateReassignmentResponse>(`/api/deliveries/${orderId}/evaluate-reassignment`, {
      method: "POST",
    }),

  reassignDelivery: (
    orderId: number,
    payload: {
      replacement_rider_id?: number | null;
      handover_node_id?: number | null;
      incident_id?: number | null;
      override_escalated?: boolean;
      reason?: string;
    }
  ) =>
    apiFetch<HandoverResponse>(`/api/deliveries/${orderId}/reassign`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  confirmHandover: (
    orderId: number,
    payload: { handover_id?: number; actor?: string; abort_reason?: string }
  ) =>
    apiFetch<HandoverResponse>(`/api/deliveries/${orderId}/confirm-handover`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getReassignmentHistory: () => apiFetch<ReassignmentRecord[]>("/api/reassignments/history"),

  getDecisions: (params?: { order_id?: number }) =>
    apiFetch<RecoveryDecisionRecord[]>(`/api/decisions${buildQueryString(params || {})}`),

  getRecoveryAnalytics: () => apiFetch<RecoveryAnalytics>("/api/analytics/recovery"),

  getNetwork: (storeId?: number) =>
    apiFetch<NetworkData>(`/api/network${buildQueryString({ store_id: storeId })}`),

  updateSegmentStatus: (segmentId: number, roadStatus: string) =>
    apiFetch<NetworkSegment>(`/api/network/segments/${segmentId}/status`, {
      method: "POST",
      body: JSON.stringify({ road_status: roadStatus }),
    }),

  startLiveSim: (payload: { scenario: string; seed: number; speed_factor: number }) =>
    apiFetch<LiveSimState>("/api/delivery-sim/live/start", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  pauseLiveSim: () => apiFetch<LiveSimState>("/api/delivery-sim/live/pause", { method: "POST" }),

  stopLiveSim: () => apiFetch<LiveSimState>("/api/delivery-sim/live/stop", { method: "POST" }),

  getLiveSimState: () => apiFetch<LiveSimState>("/api/delivery-sim/live/state"),

  runScenarios: (payload: {
    scenario: string;
    seed: number;
    modes?: string[];
    rescue_delay_minutes?: number;
  }) =>
    apiFetch<ScenarioMatrixResult>("/api/delivery-sim/scenarios/run", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getLatestScenarios: () => apiFetch<ScenarioMatrixResult>("/api/delivery-sim/scenarios/latest"),
};
