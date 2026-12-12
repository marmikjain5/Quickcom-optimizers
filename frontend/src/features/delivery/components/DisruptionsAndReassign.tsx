import React from "react";
import { AlertTriangle, CheckCircle2, RefreshCw, ShieldAlert, Truck } from "lucide-react";
import type {
  ActiveDelivery,
  EvaluateReassignmentResponse,
  HandoverResponse,
  Incident,
} from "../types";

interface Props {
  incidents: Incident[];
  deliveries: ActiveDelivery[];
  selectedOrderId: number | null;
  evaluation: EvaluateReassignmentResponse | null;
  lastHandover: HandoverResponse | null;
  actionLoading: boolean;
  onSelectOrder: (orderId: number) => void;
  onEvaluateOrder: (orderId: number) => void;
  onExecuteReassign: (
    orderId: number,
    riderId?: number | null,
    handoverNodeId?: number | null,
    overrideEscalated?: boolean
  ) => void;
  onResolveIncident: (incidentId: number) => void;
}

const SEV_STYLE: Record<string, string> = {
  critical: "bg-red-100 text-red-800 border-red-200",
  high: "bg-orange-100 text-orange-800 border-orange-200",
  medium: "bg-amber-100 text-amber-800 border-amber-200",
  low: "bg-slate-100 text-slate-700 border-slate-200",
};

export const DisruptionsAndReassign: React.FC<Props> = ({
  incidents,
  deliveries,
  selectedOrderId,
  evaluation,
  lastHandover,
  actionLoading,
  onSelectOrder,
  onEvaluateOrder,
  onExecuteReassign,
  onResolveIncident,
}) => {
  const selectedDelivery = deliveries.find((d) => d.order_id === selectedOrderId) || null;

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
      {/* Section B: Active Disruptions + Active Deliveries */}
      <div className="space-y-4">
        <div className="bg-white rounded-xl border border-slate-200 shadow-xs p-4">
          <div className="flex items-center justify-between mb-3">
            <h3 className="font-semibold text-slate-900 text-sm flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 text-amber-600" />
              Active &amp; Recent Disruptions ({incidents.length})
            </h3>
          </div>
          {incidents.length === 0 ? (
            <div className="text-xs text-slate-500 py-6 text-center bg-slate-50 rounded-lg border border-dashed border-slate-200">
              No disruptions detected yet. Use Incident Injection or Start Live Sim above.
            </div>
          ) : (
            <div className="overflow-x-auto max-h-60 overflow-y-auto">
              <table className="w-full text-xs text-left">
                <thead className="bg-slate-50 text-slate-600 uppercase text-[11px]">
                  <tr>
                    <th className="px-2.5 py-2">ID</th>
                    <th className="px-2.5 py-2">Type</th>
                    <th className="px-2.5 py-2">Severity</th>
                    <th className="px-2.5 py-2">Affected</th>
                    <th className="px-2.5 py-2">Status</th>
                    <th className="px-2.5 py-2 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {incidents.slice(0, 12).map((inc) => (
                    <tr key={inc.incident_id} className="hover:bg-slate-50">
                      <td className="px-2.5 py-2 font-mono">#{inc.incident_id}</td>
                      <td className="px-2.5 py-2 font-medium">{inc.incident_type}</td>
                      <td className="px-2.5 py-2">
                        <span
                          className={`px-2 py-0.5 rounded-full border text-[11px] font-semibold ${
                            SEV_STYLE[inc.severity] || SEV_STYLE.low
                          }`}
                        >
                          {inc.severity}
                        </span>
                      </td>
                      <td className="px-2.5 py-2">
                        {inc.affected_order_ids.length > 0 ? (
                          <button
                            type="button"
                            onClick={() => onSelectOrder(inc.affected_order_ids[0])}
                            className="text-indigo-600 hover:underline font-medium"
                          >
                            Orders: {inc.affected_order_ids.join(", ")}
                          </button>
                        ) : (
                          <span className="text-slate-400">0 orders</span>
                        )}
                      </td>
                      <td className="px-2.5 py-2 font-medium">{inc.incident_status}</td>
                      <td className="px-2.5 py-2 text-right">
                        {inc.incident_status !== "resolved" && (
                          <button
                            type="button"
                            disabled={actionLoading}
                            onClick={() => onResolveIncident(inc.incident_id)}
                            className="px-2 py-1 rounded bg-slate-100 hover:bg-slate-200 text-slate-700 font-medium"
                          >
                            Resolve
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {/* Active Deliveries selector table */}
        <div className="bg-white rounded-xl border border-slate-200 shadow-xs p-4">
          <h3 className="font-semibold text-slate-900 text-sm flex items-center gap-2 mb-3">
            <Truck className="w-4 h-4 text-indigo-600" />
            Active Deliveries ({deliveries.length})
          </h3>
          {deliveries.length === 0 ? (
            <div className="text-xs text-slate-500 py-6 text-center bg-slate-50 rounded-lg border border-dashed border-slate-200">
              No active deliveries right now. Start Live Sim to dispatch a batch.
            </div>
          ) : (
            <div className="overflow-x-auto max-h-60 overflow-y-auto">
              <table className="w-full text-xs text-left">
                <thead className="bg-slate-50 text-slate-600 uppercase text-[11px]">
                  <tr>
                    <th className="px-2.5 py-2">Order</th>
                    <th className="px-2.5 py-2">Store</th>
                    <th className="px-2.5 py-2">Custody Rider</th>
                    <th className="px-2.5 py-2">Status</th>
                    <th className="px-2.5 py-2">ETA / SLA</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {deliveries.map((d) => {
                    const sel = d.order_id === selectedOrderId;
                    return (
                      <tr
                        key={d.delivery_id}
                        onClick={() => onSelectOrder(d.order_id)}
                        className={`cursor-pointer ${
                          sel ? "bg-indigo-50" : "hover:bg-slate-50"
                        }`}
                      >
                        <td className="px-2.5 py-2 font-mono font-semibold">
                          #{d.order_id}
                          {d.is_at_risk && (
                            <span className="ml-1.5 px-1.5 py-0.5 rounded bg-red-100 text-red-700 text-[10px]">
                              RISK
                            </span>
                          )}
                        </td>
                        <td className="px-2.5 py-2">{d.store_code}</td>
                        <td className="px-2.5 py-2">{d.custody_rider_name || "-"}</td>
                        <td className="px-2.5 py-2">{d.delivery_status}</td>
                        <td className="px-2.5 py-2 font-mono">
                          {d.eta_seconds_remaining !== null
                            ? `${(d.eta_seconds_remaining / 60).toFixed(1)}m`
                            : "-"}
                          {" / "}
                          {d.sla_seconds_remaining !== null
                            ? `${(d.sla_seconds_remaining / 60).toFixed(1)}m`
                            : "-"}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>

      {/* Section C: Candidate Reassignment & Safe Handover Panel */}
      <div className="bg-white rounded-xl border border-slate-200 shadow-xs p-4 flex flex-col gap-3">
        <div className="flex items-center justify-between">
          <h3 className="font-semibold text-slate-900 text-sm flex items-center gap-2">
            <ShieldAlert className="w-4 h-4 text-indigo-600" />
            Recovery Decision &amp; Safe Handover Panel
          </h3>
          {selectedDelivery && (
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={actionLoading}
                onClick={() => onEvaluateOrder(selectedDelivery.order_id)}
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-800 text-xs font-semibold"
              >
                <RefreshCw className="w-3.5 h-3.5" />
                Evaluate
              </button>
              <button
                type="button"
                disabled={actionLoading || !evaluation || !evaluation.chosen_rider_id}
                onClick={() =>
                  onExecuteReassign(
                    selectedDelivery.order_id,
                    evaluation?.chosen_rider_id,
                    evaluation?.handover_node_id,
                    selectedDelivery.delivery_status === "escalated"
                  )
                }
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 text-white text-xs font-semibold"
              >
                <CheckCircle2 className="w-3.5 h-3.5" />
                {selectedDelivery.delivery_status === "escalated"
                  ? "Operator Override Reassign"
                  : "Execute Handover"}
              </button>
            </div>
          )}
        </div>

        {!selectedDelivery ? (
          <div className="text-xs text-slate-500 py-10 text-center bg-slate-50 rounded-lg border border-dashed border-slate-200">
            Select an active order from the table or map to evaluate recovery candidates and handover options.
          </div>
        ) : (
          <>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 bg-slate-50 rounded-lg p-3 text-xs border border-slate-200">
              <div>
                <div className="text-slate-500">Order</div>
                <div className="font-bold text-slate-900">#{selectedDelivery.order_id}</div>
              </div>
              <div>
                <div className="text-slate-500">Current Rider</div>
                <div className="font-semibold text-slate-900">
                  {selectedDelivery.custody_rider_name || "Unassigned"}
                </div>
              </div>
              <div>
                <div className="text-slate-500">Status / Reassigns</div>
                <div className="font-semibold text-slate-900">
                  {selectedDelivery.delivery_status} ({selectedDelivery.reassignment_count})
                </div>
              </div>
              <div>
                <div className="text-slate-500">Current ETA</div>
                <div className="font-semibold text-slate-900">
                  {selectedDelivery.eta_seconds_remaining !== null
                    ? `${(selectedDelivery.eta_seconds_remaining / 60).toFixed(1)} min`
                    : "N/A"}
                </div>
              </div>
            </div>

            {evaluation && (
              <div className="rounded-lg border border-indigo-200 bg-indigo-50/70 p-3 text-xs space-y-1">
                <div className="flex items-center justify-between">
                  <span className="font-bold text-indigo-900 uppercase">
                    Decision: {evaluation.decision}
                  </span>
                  <span className="font-mono text-indigo-700">
                    {evaluation.decision_latency_ms.toFixed(2)} ms · Improv:{" "}
                    {(evaluation.expected_improvement_s / 60).toFixed(1)} min
                  </span>
                </div>
                <div className="text-indigo-900">{evaluation.reason_text}</div>
              </div>
            )}

            {lastHandover && lastHandover.order_id === selectedDelivery.order_id && (
              <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-xs space-y-1">
                <div className="font-bold text-emerald-900">
                  Handover #{lastHandover.handover_id} · {lastHandover.status.toUpperCase()}
                </div>
                <div className="text-emerald-800">
                  Rider #{lastHandover.original_rider_id} → Rider #{lastHandover.replacement_rider_id} at node{" "}
                  {lastHandover.handover_node_id} · New custody: Rider #{lastHandover.updated_custody_rider_id}
                </div>
              </div>
            )}

            {evaluation && evaluation.candidates.length > 0 && (
              <div className="overflow-x-auto max-h-60 overflow-y-auto">
                <table className="w-full text-xs text-left">
                  <thead className="bg-slate-50 text-slate-600 uppercase text-[11px]">
                    <tr>
                      <th className="px-2 py-1.5">Candidate</th>
                      <th className="px-2 py-1.5">Gate</th>
                      <th className="px-2 py-1.5">Post-ETA</th>
                      <th className="px-2 py-1.5">Improv</th>
                      <th className="px-2 py-1.5">Score</th>
                      <th className="px-2 py-1.5 text-right">Pick</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {evaluation.candidates.map((c) => (
                      <tr key={c.rider_id} className="hover:bg-slate-50">
                        <td className="px-2 py-1.5 font-medium">
                          {c.rider_name}
                          <div className="text-[10px] text-slate-500">
                            Node {c.handover_node_id} · +{c.extra_rider_km.toFixed(2)}km
                          </div>
                        </td>
                        <td className="px-2 py-1.5">
                          {c.eligible ? (
                            <span className="text-emerald-700 font-semibold">ELIGIBLE</span>
                          ) : (
                            <span className="text-red-600">{c.ineligible_reason}</span>
                          )}
                        </td>
                        <td className="px-2 py-1.5 font-mono">
                          {c.post_handover_eta_s !== null
                            ? `${(c.post_handover_eta_s / 60).toFixed(1)}m`
                            : "-"}
                        </td>
                        <td className="px-2 py-1.5 font-mono">
                          {(c.expected_improvement_s / 60).toFixed(1)}m
                        </td>
                        <td className="px-2 py-1.5 font-mono">
                          {c.total_score !== null ? c.total_score.toFixed(1) : "-"}
                        </td>
                        <td className="px-2 py-1.5 text-right">
                          {c.eligible && (
                            <button
                              type="button"
                              disabled={actionLoading}
                              onClick={() =>
                                onExecuteReassign(
                                  selectedDelivery.order_id,
                                  c.rider_id,
                                  c.handover_node_id,
                                  true
                                )
                              }
                              className="px-2 py-0.5 rounded bg-indigo-100 hover:bg-indigo-200 text-indigo-800 font-medium"
                            >
                              Assign
                            </button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
};
