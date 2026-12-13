import React, { useCallback, useEffect, useState } from "react";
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
import { Gauge, Play } from "lucide-react";
import { predictionsApi } from "../api";
import type { ScenarioRunResponse } from "../types";
import { SectionStateWrapper } from "../components/StatusBadges";

export const SimulationPage: React.FC = () => {
  const [simData, setSimData] = useState<ScenarioRunResponse | null>(null);
  const [simScenario, setSimScenario] = useState<
    "all" | "normal" | "demand_surge" | "disruption" | "surge_and_disruption"
  >("all");
  const [simSeed, setSimSeed] = useState(100);
  const [simNumSeeds, setSimNumSeeds] = useState(10);
  const [loadingSim, setLoadingSim] = useState(true);
  const [errorSim, setErrorSim] = useState<string | null>(null);

  const loadLatestSim = useCallback(async () => {
    setLoadingSim(true);
    setErrorSim(null);
    try {
      setSimData(await predictionsApi.getLatestScenarios());
    } catch (err) {
      setErrorSim(err instanceof Error ? err.message : "Failed to load simulator results");
    } finally {
      setLoadingSim(false);
    }
  }, []);

  useEffect(() => { void loadLatestSim(); }, [loadLatestSim]);

  const handleRunSimulation = async () => {
    setLoadingSim(true);
    setErrorSim(null);
    try {
      setSimData(await predictionsApi.runScenarios({
        seed: simSeed,
        num_seeds: simNumSeeds,
        scenario: simScenario,
      }));
    } catch (err) {
      setErrorSim(err instanceof Error ? err.message : "Failed to run simulation");
    } finally {
      setLoadingSim(false);
    }
  };

  const averageSla = (mode: "baseline_stats" | "store_level_proactive_stats" | "predictive_stats") => {
    const values = (simData?.scenarios ?? [])
      .map((scenario) => scenario[mode]?.on_time_sla_rate.mean)
      .filter((value): value is number => typeof value === "number");
    return values.length ? values.reduce((sum, value) => sum + value, 0) / values.length : 0;
  };

  return (
    <div className="space-y-6">
      <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
        <div className="flex items-start gap-3">
          <div className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-violet-50 text-violet-700"><Gauge className="h-5 w-5" /></div>
          <div>
            <p className="text-xs font-bold uppercase tracking-wider text-violet-700">Operations planning</p>
            <h1 className="mt-0.5 text-xl font-bold text-slate-900">Simulation workspace</h1>
            <p className="mt-1 text-sm text-slate-600">Compare baseline, store-level proactive, and predictive inventory strategies across demand and disruption scenarios.</p>
          </div>
        </div>
      </section>

      <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
        <div className="mb-4">
          <h2 className="text-lg font-bold text-slate-900">Delivery performance pyramid</h2>
          <p className="text-sm text-slate-500">Average on-time SLA across the scenarios currently shown below.</p>
        </div>
        <div className="mx-auto max-w-2xl">
          <svg viewBox="0 0 400 270" role="img" aria-label="Performance pyramid comparing baseline, store proactive, and predictive on-time SLA" className="h-auto w-full">
            <polygon points="158,18 242,18 280,94 120,94" fill="#6D28D9" />
            <polygon points="120,99 280,99 320,175 80,175" fill="#F8CB46" />
            <polygon points="80,180 320,180 365,256 35,256" fill="#334155" />
            <text x="200" y="54" textAnchor="middle" fill="white" fontSize="13" fontWeight="700">PREDICTIVE</text>
            <text x="200" y="75" textAnchor="middle" fill="white" fontSize="17" fontWeight="800">{(averageSla("predictive_stats") * 100).toFixed(1)}% SLA</text>
            <text x="200" y="132" textAnchor="middle" fill="#1E1B2E" fontSize="13" fontWeight="700">STORE PROACTIVE</text>
            <text x="200" y="154" textAnchor="middle" fill="#1E1B2E" fontSize="17" fontWeight="800">{(averageSla("store_level_proactive_stats") * 100).toFixed(1)}% SLA</text>
            <text x="200" y="213" textAnchor="middle" fill="white" fontSize="13" fontWeight="700">BASELINE</text>
            <text x="200" y="236" textAnchor="middle" fill="white" fontSize="17" fontWeight="800">{(averageSla("baseline_stats") * 100).toFixed(1)}% SLA</text>
          </svg>
        </div>
      </section>

      {/* Baseline vs predictive city-zone simulation */}
      <section className="bg-white rounded-2xl border border-slate-200 p-5 shadow-xs space-y-5">
        <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
          <div className="flex items-start gap-2.5">
            <Gauge className="w-5 h-5 text-[#6D28D9] mt-0.5 shrink-0" />
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-lg font-bold text-slate-900">
                  Baseline vs Predictive Delivery KPIs (City-Zone Simulator)
                </h2>
                <span className="px-2 py-0.5 rounded-full text-xs font-semibold bg-amber-50 text-amber-800 border border-amber-200">
                  Simulated Evidence
                </span>
              </div>
              <p className="text-xs text-slate-500 mt-0.5">
                Multi-seed causal order streams drawn from real seeded customers; fair trailing-demand ROP
                Baseline vs Feature 02 Predictive pre-positioning.
                {simData?.batch_forecast_generation_ms
                  ? ` Batch forecast gen: ${simData.batch_forecast_generation_ms} ms.`
                  : ""}
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Simulation scenario"
              value={simScenario}
              onChange={(e) =>
                setSimScenario(
                  e.target.value as
                    | "all"
                    | "normal"
                    | "demand_surge"
                    | "disruption"
                    | "surge_and_disruption"
                )
              }
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm"
            >
              <option value="all">All 4 Scenarios</option>
              <option value="normal">Normal Day</option>
              <option value="demand_surge">Demand Surge (+60% Peak)</option>
              <option value="disruption">Disruption (Lead + Riders)</option>
              <option value="surge_and_disruption">Surge + Disruption</option>
            </select>

            <input
              type="number"
              aria-label="Simulation base seed"
              min={1}
              max={999999}
              value={simSeed}
              onChange={(e) => setSimSeed(Math.max(1, Number(e.target.value) || 42))}
              className="w-20 rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm"
            />

            <select
              aria-label="Number of seeds"
              value={simNumSeeds}
              onChange={(e) => setSimNumSeeds(Number(e.target.value))}
              className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm"
            >
              <option value={10}>10 seeds</option>
              <option value={5}>5 seeds</option>
              <option value={1}>1 seed</option>
            </select>

            <button
              type="button"
              onClick={handleRunSimulation}
              disabled={loadingSim}
              className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-lg bg-[#F8CB46] text-[#1A1A1A] text-sm font-bold hover:bg-[#EAB308] disabled:opacity-60"
            >
              <Play className="w-4 h-4" />
              {loadingSim ? "Simulating..." : "Run Simulation"}
            </button>
          </div>
        </div>

        <SectionStateWrapper
          loading={loadingSim}
          error={errorSim}
          empty={!simData || simData.scenarios.length === 0}
          onRetry={loadLatestSim}
        >
          {simData && (
            <div className="space-y-5">
              <div className="h-64 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart
                    data={simData.scenarios.map((s) => ({
                      scenario: s.scenario.replace(/_/g, " "),
                      baselineSla: Number(
                        ((s.baseline_stats?.on_time_sla_rate.mean ?? 0) * 100).toFixed(1)
                      ),
                      proactiveSla: Number(
                        ((s.store_level_proactive_stats?.on_time_sla_rate.mean ?? 0) * 100).toFixed(1)
                      ),
                      predictiveSla: Number(
                        ((s.predictive_stats?.on_time_sla_rate.mean ?? 0) * 100).toFixed(1)
                      ),
                    }))}
                  >
                    <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                    <XAxis dataKey="scenario" tick={{ fontSize: 11 }} />
                    <YAxis tick={{ fontSize: 11 }} />
                    <Tooltip />
                    <Legend />
                    <Bar
                      dataKey="baselineSla"
                      name="Baseline SLA (%)"
                      fill="#94A3B8"
                      radius={[6, 6, 0, 0]}
                    />
                    <Bar
                      dataKey="proactiveSla"
                      name="Store Proactive SLA (%)"
                      fill="#F8CB46"
                      radius={[6, 6, 0, 0]}
                    />
                    <Bar
                      dataKey="predictiveSla"
                      name="Predictive SLA (%)"
                      fill="#6D28D9"
                      radius={[6, 6, 0, 0]}
                    />
                  </BarChart>
                </ResponsiveContainer>
              </div>

              <div className="overflow-x-auto">
                <table className="w-full text-sm text-left border-collapse">
                  <thead>
                    <tr className="border-b border-slate-200 text-xs uppercase text-slate-500">
                      <th className="py-2 pr-3">Scenario ({simData.num_seeds} seeds)</th>
                      <th className="py-2 pr-3">Orders / Riders</th>
                      <th className="py-2 pr-3">Baseline Deliv / SLA</th>
                      <th className="py-2 pr-3">Store Proactive Deliv / SLA</th>
                      <th className="py-2 pr-3">Predictive Deliv / SLA</th>
                      <th className="py-2 pr-3">Δ Deliv (Pred vs Base)</th>
                      <th className="py-2 pr-3">Cost/Order (Base → Proact → Pred)</th>
                      <th className="py-2 pr-3">550-Order Lookup / Full-Day Sim Loop</th>
                      <th className="py-2">PS Target</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {simData.scenarios.map((sc) => (
                      <tr key={sc.scenario} className="hover:bg-slate-50">
                        <td className="py-2.5 pr-3 font-semibold text-slate-900">
                          {sc.scenario.replace(/_/g, " ")}
                        </td>
                        <td className="py-2.5 pr-3 text-xs text-slate-600">
                          {Math.round(sc.simulated_orders_stats.mean)} / {sc.riders}
                        </td>
                        <td className="py-2.5 pr-3 text-xs">
                          {sc.baseline_stats?.avg_delivery_time_min.mean.toFixed(2)}m ·{" "}
                          {((sc.baseline_stats?.on_time_sla_rate.mean ?? 0) * 100).toFixed(1)}%
                        </td>
                        <td className="py-2.5 pr-3 text-xs text-amber-700 font-medium">
                          {sc.store_level_proactive_stats?.avg_delivery_time_min.mean.toFixed(2)}m ·{" "}
                          {((sc.store_level_proactive_stats?.on_time_sla_rate.mean ?? 0) * 100).toFixed(1)}%
                        </td>
                        <td className="py-2.5 pr-3 text-xs font-semibold text-[#6D28D9]">
                          {sc.predictive_stats?.avg_delivery_time_min.mean.toFixed(2)}m ·{" "}
                          {((sc.predictive_stats?.on_time_sla_rate.mean ?? 0) * 100).toFixed(1)}%
                        </td>
                        <td className="py-2.5 pr-3 text-xs font-semibold text-emerald-700">
                          {sc.delta_stats?.avg_delivery_time_pct_change.mean.toFixed(1)}% ±{" "}
                          {sc.delta_stats?.avg_delivery_time_pct_change.std.toFixed(1)}%
                        </td>
                        <td className="py-2.5 pr-3 text-xs">
                          ₹{sc.baseline_stats?.cost_per_order_inr.mean.toFixed(2)} → ₹
                          {sc.store_level_proactive_stats?.cost_per_order_inr.mean.toFixed(2)} → ₹
                          {sc.predictive_stats?.cost_per_order_inr.mean.toFixed(2)}
                        </td>
                        <td className="py-2.5 pr-3 text-xs font-mono">
                          {sc.forecast_lookup_550_orders_ms.mean.toFixed(2)}ms /{" "}
                          {sc.predictive_stats?.dispatch_loop_ms.mean.toFixed(1)}ms
                        </td>
                        <td className="py-2.5">
                          <span
                            className={`px-2 py-0.5 rounded-full text-xs font-semibold border ${
                              sc.meets_ps_target_majority
                                ? "bg-emerald-50 text-emerald-700 border-emerald-200"
                                : "bg-amber-50 text-amber-800 border-amber-200"
                            }`}
                          >
                            {sc.ps_target_pass_count}/{sc.num_seeds}{" "}
                            {sc.meets_ps_target_majority ? "PASS" : "FAIL"}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </SectionStateWrapper>
      </section>
    </div>
  );
};

export default SimulationPage;
