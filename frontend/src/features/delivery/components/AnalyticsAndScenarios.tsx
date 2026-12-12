import React from "react";
import { Activity, BarChart3, CheckCircle2, Play, Pause, Square, AlertOctagon, XCircle } from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { LiveSimState, RecoveryAnalytics, ScenarioMatrixResult } from "../types";

interface Props {
  analytics: RecoveryAnalytics | null;
  liveState: LiveSimState | null;
  scenarioResult: ScenarioMatrixResult | null;
  selectedScenario: string;
  selectedSeed: number;
  speedFactor: number;
  simLoading: boolean;
  onScenarioChange: (sc: string) => void;
  onSeedChange: (seed: number) => void;
  onSpeedChange: (speed: number) => void;
  onStartLiveSim: () => void;
  onPauseLiveSim: () => void;
  onStopLiveSim: () => void;
  onInjectIncident: (type: string) => void;
  onRunScenarioCompare: () => void;
}

export const AnalyticsAndScenarios: React.FC<Props> = ({
  analytics,
  liveState,
  scenarioResult,
  selectedScenario,
  selectedSeed,
  speedFactor,
  simLoading,
  onScenarioChange,
  onSeedChange,
  onSpeedChange,
  onStartLiveSim,
  onPauseLiveSim,
  onStopLiveSim,
  onInjectIncident,
  onRunScenarioCompare,
}) => {
  const workloadChartData = (analytics?.rider_workloads || []).slice(0, 15).map((r) => ({
    name: r.name.replace(/\s+#/, " #"),
    active: r.active_orders,
    minutes: r.workload_minutes,
  }));

  const compareChartData =
    scenarioResult?.scenarios.map((sc) => {
      const m = scenarioResult.summary[sc]?.modes || {};
      return {
        scenario: sc.replace("_", " "),
        baseline_time: m.baseline?.avg_delivery_time_min?.mean ?? 0,
        reroute_time: m.reroute_only?.avg_delivery_time_min?.mean ?? 0,
        proposed_time: m.proposed?.avg_delivery_time_min?.mean ?? 0,
        baseline_ontime: m.baseline?.on_time_rate_pct?.mean ?? 0,
        reroute_ontime: m.reroute_only?.on_time_rate_pct?.mean ?? 0,
        proposed_ontime: m.proposed?.on_time_rate_pct?.mean ?? 0,
      };
    }) || [];

  return (
    <div className="space-y-4">
      {/* Section E1: Live Simulation Control + Manual Incident Injection */}
      <div className="bg-white rounded-xl border border-slate-200 shadow-xs p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="font-semibold text-slate-900 text-sm flex items-center gap-2">
              <Activity className="w-4 h-4 text-indigo-600" />
              Live Operations Simulation &amp; Incident Injection
            </h3>
            <p className="text-xs text-slate-500">
              Status: <span className="font-semibold uppercase">{liveState?.status || "idle"}</span> · Tick{" "}
              {liveState?.tick_count ?? 0} · Demonstrates ORDER PACKED → RIDER A → DISRUPTION → HANDOVER → DELIVERED
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Live Scenario"
              value={selectedScenario}
              onChange={(e) => onScenarioChange(e.target.value)}
              className="text-xs border border-slate-300 rounded-lg px-2.5 py-1.5 bg-white"
            >
              <option value="heavy_traffic">heavy_traffic</option>
              <option value="vehicle_breakdown">vehicle_breakdown</option>
              <option value="road_closure">road_closure</option>
              <option value="rider_shortage">rider_shortage</option>
              <option value="multi_disruption">multi_disruption</option>
              <option value="normal">normal</option>
            </select>
            <input
              aria-label="Simulation Seed"
              type="number"
              value={selectedSeed}
              onChange={(e) => onSeedChange(Number(e.target.value) || 42)}
              className="w-20 text-xs border border-slate-300 rounded-lg px-2.5 py-1.5"
              title="Reproducible RNG seed"
            />
            <select
              aria-label="Speed Factor"
              value={speedFactor}
              onChange={(e) => onSpeedChange(Number(e.target.value))}
              className="text-xs border border-slate-300 rounded-lg px-2 py-1.5 bg-white"
            >
              <option value={5}>5x speed</option>
              <option value={10}>10x speed</option>
              <option value={25}>25x speed</option>
            </select>
            <button
              type="button"
              disabled={simLoading}
              onClick={onStartLiveSim}
              className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold"
            >
              <Play className="w-3.5 h-3.5" /> Start Live
            </button>
            <button
              type="button"
              disabled={simLoading}
              onClick={onPauseLiveSim}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-amber-100 hover:bg-amber-200 text-amber-900 text-xs font-semibold"
            >
              <Pause className="w-3.5 h-3.5" /> Pause
            </button>
            <button
              type="button"
              disabled={simLoading}
              onClick={onStopLiveSim}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-200 hover:bg-slate-300 text-slate-800 text-xs font-semibold"
            >
              <Square className="w-3.5 h-3.5" /> Stop
            </button>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 pt-1 border-t border-slate-100">
          <span className="text-xs font-medium text-slate-600 mr-1">Manual Disruption Injection:</span>
          <button
            type="button"
            disabled={simLoading}
            onClick={() => onInjectIncident("heavy_traffic")}
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-orange-50 hover:bg-orange-100 border border-orange-200 text-orange-800 text-xs font-medium"
          >
            <AlertOctagon className="w-3.5 h-3.5" /> Heavy Traffic Jam
          </button>
          <button
            type="button"
            disabled={simLoading}
            onClick={() => onInjectIncident("road_closure")}
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-red-50 hover:bg-red-100 border border-red-200 text-red-800 text-xs font-medium"
          >
            <AlertOctagon className="w-3.5 h-3.5" /> Road Closure
          </button>
          <button
            type="button"
            disabled={simLoading}
            onClick={() => onInjectIncident("breakdown")}
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-rose-50 hover:bg-rose-100 border border-rose-200 text-rose-800 text-xs font-medium"
          >
            <AlertOctagon className="w-3.5 h-3.5" /> Vehicle Breakdown
          </button>
        </div>

        {liveState && liveState.events_feed.length > 0 && (
          <div className="bg-slate-900 text-slate-100 rounded-lg p-3 max-h-36 overflow-y-auto font-mono text-[11px] space-y-1">
            {liveState.events_feed.slice(-6).map((ev, i) => (
              <div key={i}>
                <span className="text-emerald-400 font-semibold">[{ev.stage}]</span>{" "}
                <span className="text-slate-300">{ev.detail}</span>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Section D: Recovery Analytics + Rider Workload Chart */}
      {analytics && (
        <div className="bg-white rounded-xl border border-slate-200 shadow-xs p-4 space-y-4">
          <h3 className="font-semibold text-slate-900 text-sm flex items-center gap-2">
            <BarChart3 className="w-4 h-4 text-indigo-600" />
            Live Recovery Analytics &amp; Rider Workload Distribution
          </h3>
          <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-3">
            {[
              { label: "Disruptions", val: analytics.total_disruptions },
              { label: "Affected Orders", val: analytics.orders_affected },
              { label: "Recovered %", val: `${analytics.recovery_rate_pct}%` },
              { label: "SLA Breaches", val: analytics.sla_breaches },
              { label: "Avg Decision", val: `${analytics.avg_decision_latency_ms} ms` },
              { label: "Avg ETA Gain", val: `${(analytics.avg_eta_improvement_s / 60).toFixed(1)} m` },
              { label: "Reassignments", val: analytics.total_reassignments },
            ].map((k) => (
              <div key={k.label} className="bg-slate-50 rounded-lg p-2.5 border border-slate-200">
                <div className="text-[11px] text-slate-500">{k.label}</div>
                <div className="text-base font-bold text-slate-900">{k.val}</div>
              </div>
            ))}
          </div>

          {workloadChartData.length > 0 && (
            <div className="h-52 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={workloadChartData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="name" tick={{ fontSize: 10 }} />
                  <YAxis tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Legend />
                  <Bar dataKey="minutes" name="Workload (min)" fill="#4f46e5" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>
      )}

      {/* Section E2: Baseline vs Reroute-Only vs Proposed Scenario Comparison */}
      <div className="bg-white rounded-xl border border-slate-200 shadow-xs p-4 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="font-semibold text-slate-900 text-sm">
              Baseline vs Reroute-Only vs Proposed Scenario Comparison
            </h3>
            <p className="text-xs text-slate-500">
              Identical order stream, riders, road graph &amp; cost model · Seeds:{" "}
              {scenarioResult ? scenarioResult.seeds.join(", ") : selectedSeed}
            </p>
          </div>
          <button
            type="button"
            disabled={simLoading}
            onClick={onRunScenarioCompare}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 text-white text-xs font-semibold"
          >
            <Play className="w-3.5 h-3.5" />
            {simLoading ? "Running..." : `Run "${selectedScenario}" Comparison`}
          </button>
        </div>

        {scenarioResult?.scale_benchmark_500_orders && (
          <div className="rounded-lg bg-slate-50 border border-slate-200 px-3 py-2 text-xs flex flex-wrap gap-4">
            <span>
              <strong>520 Concurrent Active / 60 Simultaneous Burst:</strong>{" "}
              Persisted E2E Mean: <strong>{scenarioResult.scale_benchmark_500_orders.per_order_mean_ms} ms</strong> · Max:{" "}
              <strong>{scenarioResult.scale_benchmark_500_orders.per_order_max_ms} ms</strong>
              {scenarioResult.scale_benchmark_500_orders.compute_only_recovery && (
                <>
                  {" "}· Compute-Only Mean:{" "}
                  <strong>{scenarioResult.scale_benchmark_500_orders.compute_only_recovery.mean_ms} ms</strong>
                </>
              )}
              {scenarioResult.scale_benchmark_500_orders.initial_dispatch && (
                <>
                  {" "}· Initial Dispatch Mean:{" "}
                  <strong>{scenarioResult.scale_benchmark_500_orders.initial_dispatch.mean_ms} ms</strong>
                </>
              )}
              {" "}(&lt;2,000ms target:{" "}
              {scenarioResult.scale_benchmark_500_orders.target_under_2000ms_passed ? "PASS" : "FAIL"})
            </span>
          </div>
        )}

        {scenarioResult && compareChartData.length > 0 && (
          <>
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              <div className="h-56">
                <div className="text-xs font-semibold text-slate-700 mb-1">On-Time Rate (%) vs Baseline</div>
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={compareChartData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="scenario" tick={{ fontSize: 10 }} />
                    <YAxis domain={[0, 100]} tick={{ fontSize: 10 }} />
                    <Tooltip />
                    <Legend />
                    <Bar dataKey="baseline_ontime" name="Baseline %" fill="#94a3b8" />
                    <Bar dataKey="reroute_ontime" name="Reroute-Only %" fill="#38bdf8" />
                    <Bar dataKey="proposed_ontime" name="Proposed %" fill="#10b981" />
                  </BarChart>
                </ResponsiveContainer>
              </div>
              <div className="h-56">
                <div className="text-xs font-semibold text-slate-700 mb-1">Avg Delivery Time (min) vs Baseline</div>
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={compareChartData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="scenario" tick={{ fontSize: 10 }} />
                    <YAxis tick={{ fontSize: 10 }} />
                    <Tooltip />
                    <Legend />
                    <Bar dataKey="baseline_time" name="Baseline (m)" fill="#94a3b8" />
                    <Bar dataKey="reroute_time" name="Reroute-Only (m)" fill="#38bdf8" />
                    <Bar dataKey="proposed_time" name="Proposed (m)" fill="#4f46e5" />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left">
                <thead className="bg-slate-50 text-slate-600 uppercase text-[11px]">
                  <tr>
                    <th className="px-2.5 py-2">Scenario</th>
                    <th className="px-2.5 py-2">Time Delta</th>
                    <th className="px-2.5 py-2">On-Time Gain</th>
                    <th className="px-2.5 py-2">Proposed MAE</th>
                    <th className="px-2.5 py-2">Cost Delta</th>
                    <th className="px-2.5 py-2">Violations / Dups</th>
                    <th className="px-2.5 py-2">PS Target</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {scenarioResult.scenarios.map((sc) => {
                    const ps = scenarioResult.summary[sc]?.ps_vs_baseline;
                    const pm = scenarioResult.summary[sc]?.modes?.proposed;
                    if (!ps || !pm) return null;
                    return (
                      <tr key={sc} className="hover:bg-slate-50">
                        <td className="px-2.5 py-2 font-semibold">{sc}</td>
                        <td className="px-2.5 py-2 font-mono">-{ps.delivery_time_reduction_pct}%</td>
                        <td className="px-2.5 py-2 font-mono">+{ps.on_time_relative_gain_pct}%</td>
                        <td className="px-2.5 py-2 font-mono">{pm.eta_mae_min?.mean} m</td>
                        <td className="px-2.5 py-2 font-mono">{ps.cost_delta_pct}%</td>
                        <td className="px-2.5 py-2 font-mono">
                          {pm.safety_violations?.max} / {pm.duplicate_assignments?.max}
                        </td>
                        <td className="px-2.5 py-2">
                          {ps.overall_ps_kpi_pass ? (
                            <span className="inline-flex items-center gap-1 text-emerald-700 font-semibold">
                              <CheckCircle2 className="w-3.5 h-3.5" /> PASS
                            </span>
                          ) : (
                            <span className="inline-flex items-center gap-1 text-amber-700 font-semibold">
                              <XCircle className="w-3.5 h-3.5" /> BELOW TARGET
                            </span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </>
        )}
      </div>
    </div>
  );
};
