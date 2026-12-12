import { apiFetch } from "../../api/client";
import type { F06Results, F06Scenario, GatePickupStatus, PublicCode, ReplayResult, VerifyResult } from "./types";

export const gatePickupApi = {
  getStatus: () => apiFetch<GatePickupStatus>("/api/gate-pickup/status"),

  getResults: () => apiFetch<F06Results>("/api/gate-pickup/results"),

  replay: (payload: { seed: number; scenario: F06Scenario; store_id?: number | null }) =>
    apiFetch<ReplayResult>("/api/gate-pickup/replay", { method: "POST", body: JSON.stringify(payload) }),

  issueCode: (orderId: string, societyId: string) =>
    apiFetch<PublicCode & { notification: { code: string } }>("/api/gate-pickup/codes/issue", {
      method: "POST",
      body: JSON.stringify({ order_id: orderId, society_id: societyId }),
    }),

  parcelAtGate: (orderId: string) =>
    apiFetch<PublicCode>(`/api/gate-pickup/codes/${encodeURIComponent(orderId)}/at-gate`, { method: "POST" }),

  verifyCode: (orderId: string, societyId: string, code: string) =>
    apiFetch<VerifyResult>("/api/gate-pickup/codes/verify", {
      method: "POST",
      body: JSON.stringify({ order_id: orderId, society_id: societyId, code }),
    }),
};
