import React, { useCallback, useEffect, useMemo, useState } from "react";
import { CircleMarker, MapContainer, TileLayer, Tooltip, useMap } from "react-leaflet";
import { AlertTriangle, CheckCircle2, Clock, KeyRound, Lock, Pause, Play, ShieldCheck, Zap } from "lucide-react";
import { gatePickupApi } from "./api";
import type {
  CodeStatus,
  F06Mode,
  F06Results,
  F06Scenario,
  GatePickupStatus,
  ModeSummary,
  ReplayResult,
  VerifyResult,
} from "./types";

/* Categorical slots 1-3 of the shared reference palette (validated all-pairs, light mode).
   Contrast vs white is < 3:1 for slots 2-3, so every color always sits next to a text label. */
const MODE_META: Record<F06Mode, { label: string; color: string }> = {
  baseline: { label: "Baseline", color: "#257de0" },
  proposed: { label: "Proposed (no #6)", color: "#f47230" },
  proposed_f06: { label: "Proposed + #6", color: "#00b894" },
};
const MODES: F06Mode[] = ["baseline", "proposed", "proposed_f06"];
const GATE_COLOR = "#257de0"; // gate handover with parcels waiting
const PRIORITY_COLOR = "#f47230"; // active priority order
const SOCIETY_COLOR = "#94a3b8"; // gated society with guard desk (recessive context)

const STATUS_META: Record<CodeStatus, { label: string; cls: string; icon: React.ReactNode }> = {
  GENERATED: { label: "Generated", cls: "bg-slate-100 text-slate-700", icon: <KeyRound className="w-3 h-3" /> },
  SENT: { label: "Sent", cls: "bg-slate-100 text-slate-700", icon: <KeyRound className="w-3 h-3" /> },
  PARCEL_AT_GATE: { label: "At gate", cls: "bg-sky-50 text-sky-800", icon: <Clock className="w-3 h-3" /> },
  COLLECTED: { label: "Collected", cls: "bg-emerald-50 text-emerald-800", icon: <CheckCircle2 className="w-3 h-3" /> },
  EXPIRED: { label: "Expired", cls: "bg-amber-50 text-amber-900", icon: <AlertTriangle className="w-3 h-3" /> },
  LOCKED: { label: "Locked", cls: "bg-red-50 text-red-800", icon: <Lock className="w-3 h-3" /> },
  CANCELLED: { label: "Cancelled", cls: "bg-slate-100 text-slate-500", icon: <KeyRound className="w-3 h-3" /> },
};

interface KpiRow {
  label: string;
  get: (m: ModeSummary) => number | null;
  digits?: number;
  better: "lower" | "higher" | "none";
}

const cls = (m: ModeSummary, c: "normal" | "priority" | "gate_pickup", k: "avg_min" | "p90_min" | "on_time_pct") =>
  m.delivery_by_class[c].count.mean > 0 ? m.delivery_by_class[c][k].mean : null;

const KPI_ROWS: KpiRow[] = [
  { label: "Avg delivery time (min)", get: (m) => m.avg_delivery_time_min.mean, better: "lower" },
  { label: "P90 delivery time (min)", get: (m) => m.p90_delivery_time_min.mean, better: "lower" },
  { label: "  Avg: normal orders", get: (m) => cls(m, "normal", "avg_min"), better: "lower" },
  { label: "  Avg: priority orders", get: (m) => cls(m, "priority", "avg_min"), better: "lower" },
  { label: "  Avg: gate-pickup orders", get: (m) => cls(m, "gate_pickup", "avg_min"), better: "lower" },
  { label: "  P90: priority orders", get: (m) => cls(m, "priority", "p90_min"), better: "lower" },
  { label: "  P90: gate-pickup orders", get: (m) => cls(m, "gate_pickup", "p90_min"), better: "lower" },
  { label: "On-time within SLA (%)", get: (m) => m.on_time_rate_pct.mean, digits: 1, better: "higher" },
  { label: "Cost / order, gross (INR)", get: (m) => m.cost_per_order_inr.mean, better: "lower" },
  { label: "Cost / order, net of priority fee (INR)", get: (m) => m.cost_per_order_net_of_priority_fee_inr.mean, better: "lower" },
  { label: "Orders per scheduled rider-hour", get: (m) => m.orders_per_rider_hour.mean, better: "none" },
  { label: "Orders per busy rider-hour", get: (m) => m.orders_per_busy_rider_hour?.mean ?? null, better: "higher" },
  { label: "Rider utilisation (%)", get: (m) => m.rider_utilization_pct.mean, digits: 1, better: "none" },
  { label: "Avg stops per trip", get: (m) => m.avg_stops_per_trip.mean, better: "none" },
  { label: "Rider minutes saved by gate handovers", get: (m) => m.rider_minutes_saved_by_gate_handover.mean, digits: 0, better: "higher" },
  { label: "Priority share of orders (%)", get: (m) => m.priority_share_pct.mean, digits: 1, better: "none" },
  { label: "Customer gate collection wait (min)", get: (m) => m.customer_gate_collect_wait_avg_min.mean, digits: 1, better: "none" },
  { label: "Safety violations", get: (m) => m.safety_violations.mean, digits: 0, better: "lower" },
];

const fmt = (v: number | null, d = 2) => (v === null || Number.isNaN(v) ? "-" : v.toFixed(d));

const FitStore: React.FC<{ center: [number, number] }> = ({ center }) => {
  const map = useMap();
  useEffect(() => {
    map.setView(center, 14);
  }, [center, map]);
  return null;
};

const ModeDot: React.FC<{ mode: F06Mode }> = ({ mode }) => (
  <span className="inline-flex items-center gap-1.5">
    <span className="inline-block w-2.5 h-2.5 rounded-full" style={{ background: MODE_META[mode].color }} />
    {MODE_META[mode].label}
  </span>
);

export const GatePickupPanel: React.FC<{ storeId: number | null }> = ({ storeId }) => {
  const [status, setStatus] = useState<GatePickupStatus | null>(null);
  const [results, setResults] = useState<F06Results | null>(null);
  const [scenario, setScenario] = useState<F06Scenario>("surge_and_disruption");
  const [seed, setSeed] = useState<number>(300);
  const [replay, setReplay] = useState<ReplayResult | null>(null);
  const [frame, setFrame] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [loadingReplay, setLoadingReplay] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Guard desk demo
  const [demoOrder, setDemoOrder] = useState("DEMO-1");
  const [demoSociety, setDemoSociety] = useState("S1-0203");
  const [demoCode, setDemoCode] = useState("");
  const [demoSent, setDemoSent] = useState<string | null>(null);
  const [demoMsg, setDemoMsg] = useState<string | null>(null);

  useEffect(() => {
    gatePickupApi.getStatus().then(setStatus).catch(() => setStatus(null));
    gatePickupApi.getResults().then(setResults).catch(() => setResults(null));
  }, []);

  const runReplay = useCallback(async () => {
    setLoadingReplay(true);
    setPlaying(false);
    try {
      const r = await gatePickupApi.replay({ seed, scenario, store_id: storeId });
      setReplay(r);
      setFrame(Math.min(r.snapshots.length - 1, Math.floor(r.snapshots.length * 0.75)));
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Replay failed");
    } finally {
      setLoadingReplay(false);
    }
  }, [seed, scenario, storeId]);

  // Load the default replay once (cached server-side) so the live panel is populated on arrival.
  const [autoLoaded, setAutoLoaded] = useState(false);
  useEffect(() => {
    if (autoLoaded || storeId === null) return;
    setAutoLoaded(true);
    runReplay();
  }, [autoLoaded, storeId, runReplay]);

  useEffect(() => {
    if (!playing || !replay) return;
    const id = window.setInterval(() => {
      setFrame((f) => (f + 1 < replay.snapshots.length ? f + 1 : f));
    }, 700);
    return () => window.clearInterval(id);
  }, [playing, replay]);

  const snap = replay?.snapshots[frame];
  const summary = results?.summary[scenario];
  const store = replay?.stores.find((s) => s.store_id === storeId) ?? replay?.stores[0];
  const center = useMemo<[number, number]>(() => (store ? [store.lat, store.lon] : [12.9352, 77.6245]), [store]);
  const deskSocieties = (replay?.societies ?? []).filter((s) => s.is_gated && s.has_guard_desk);

  const demo = async (step: "issue" | "gate" | "verify") => {
    try {
      if (step === "issue") {
        const r = await gatePickupApi.issueCode(demoOrder, demoSociety);
        setDemoSent(r.notification.code);
        setDemoMsg(`Code sent to customer (simulated SMS). Status: ${r.status}`);
      } else if (step === "gate") {
        const r = await gatePickupApi.parcelAtGate(demoOrder);
        setDemoMsg(`Parcel handed to guard. Status: ${r.status}; expires at +${fmt(r.expires_at_min, 0)} min`);
      } else {
        const r: VerifyResult = await gatePickupApi.verifyCode(demoOrder, demoSociety, demoCode);
        setDemoMsg(`${r.ok ? "Released" : "Refused"}: ${r.reason} (${r.status}, ${r.attempts_left} attempts left)`);
      }
    } catch (e) {
      setDemoMsg(e instanceof Error ? e.message : "Request failed");
    }
  };

  return (
    <section className="bg-white rounded-xl border border-slate-200 p-4 shadow-xs space-y-4" aria-label="Feature 06 Priority and Gate Pickup">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold text-slate-900">Priority Delivery &amp; Society Gate Pickup</h2>
          <p className="text-xs text-slate-500">
            Feature 06 · priority fee + cap with SLA/cost-aware dispatch, merged gate handovers with verification codes
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span
            className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-semibold border ${
              status?.enabled ? "bg-emerald-50 text-emerald-800 border-emerald-200" : "bg-amber-50 text-amber-900 border-amber-200"
            }`}
          >
            <ShieldCheck className="w-3.5 h-3.5" />
            {status ? `${status.flag_env_var}=${status.enabled ? "on" : "off"}` : "flag unknown"}
          </span>
          <select
            aria-label="Feature 06 scenario"
            value={scenario}
            onChange={(e) => setScenario(e.target.value as F06Scenario)}
            className="text-xs border border-slate-300 rounded-lg px-2.5 py-1.5 bg-white"
          >
            <option value="surge_and_disruption">Surge + rain + disruptions</option>
            <option value="normal">Normal day</option>
          </select>
          <input
            aria-label="Seed"
            type="number"
            value={seed}
            onChange={(e) => setSeed(Number(e.target.value))}
            className="w-20 text-xs border border-slate-300 rounded-lg px-2 py-1.5"
          />
          <button
            type="button"
            onClick={runReplay}
            disabled={loadingReplay}
            className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-700 disabled:opacity-60 text-white text-xs font-semibold"
          >
            <Zap className="w-3.5 h-3.5" /> {loadingReplay ? "Simulating day..." : "Replay day"}
          </button>
        </div>
      </div>

      {error && <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-800">{error}</div>}

      {/* KPI comparison */}
      {summary ? (
        <div className="space-y-2">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h3 className="text-sm font-semibold text-slate-800">
              KPIs side by side · seeds {results.seeds[0]}-{results.seeds[results.seeds.length - 1]} (mean)
            </h3>
            <p className="text-xs text-slate-600">
              #6 vs baseline: delivery time {(-summary.f06_vs_baseline.delivery_time_reduction_pct).toFixed(1)}%, on-time{" "}
              {summary.f06_vs_baseline.on_time_relative_gain_pct >= 0 ? "+" : ""}
              {summary.f06_vs_baseline.on_time_relative_gain_pct.toFixed(1)}% (rel), cost{" "}
              {summary.f06_vs_baseline.cost_delta_pct >= 0 ? "+" : ""}
              {summary.f06_vs_baseline.cost_delta_pct.toFixed(1)}% ·{" "}
              <span className={`font-semibold ${summary.f06_vs_baseline.overall_ps_kpi_pass ? "text-emerald-700" : "text-red-700"}`}>
                PS target {summary.f06_vs_baseline.overall_ps_kpi_pass ? "PASS" : "FAIL"}
              </span>
            </p>
          </div>
          <div className="overflow-x-auto rounded-lg border border-slate-200">
            <table className="min-w-full text-xs">
              <thead className="bg-slate-50 text-slate-600">
                <tr>
                  <th className="text-left px-3 py-2 font-semibold">KPI</th>
                  {MODES.map((m) => (
                    <th key={m} className="text-right px-3 py-2 font-semibold whitespace-nowrap">
                      <ModeDot mode={m} />
                    </th>
                  ))}
                  <th className="text-right px-3 py-2 font-semibold whitespace-nowrap">#6 vs baseline</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-slate-800">
                {KPI_ROWS.map((row) => {
                  const vals = MODES.map((m) => row.get(summary.modes[m]));
                  const b = vals[0];
                  const f = vals[2];
                  const delta = b !== null && f !== null && b !== 0 ? (100 * (f - b)) / Math.abs(b) : null;
                  const good =
                    delta === null || row.better === "none" ? null : row.better === "lower" ? delta < 0 : delta > 0;
                  return (
                    <tr key={row.label} className="hover:bg-slate-50">
                      <td className="px-3 py-1.5 whitespace-pre text-slate-700">{row.label}</td>
                      {vals.map((v, i) => (
                        <td key={MODES[i]} className="px-3 py-1.5 text-right tabular-nums">
                          {fmt(v, row.digits ?? 2)}
                        </td>
                      ))}
                      <td
                        className={`px-3 py-1.5 text-right tabular-nums font-medium ${
                          good === null ? "text-slate-500" : good ? "text-emerald-700" : "text-red-700"
                        }`}
                      >
                        {delta === null ? "-" : `${delta > 0 ? "+" : ""}${delta.toFixed(1)}%`}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <p className="text-xs text-slate-500">
            SLA breaches avoided by #6 (same orders vs proposed): priority{" "}
            {fmt(summary.sla_breaches_avoided_by_f06.priority_breaches_avoided.mean, 1)} avoided /{" "}
            {fmt(summary.sla_breaches_avoided_by_f06.priority_new_breaches.mean, 1)} new per day · decision latency @
            {results.decision_latency_benchmark.active_orders} active orders: max {results.decision_latency_benchmark.max_ms} ms
          </p>
        </div>
      ) : (
        <p className="text-xs text-slate-500">
          No comparison results yet - run <code>python scripts/run_scenarios_feature06.py</code> in <code>backend/</code>.
        </p>
      )}

      {/* Live replay */}
      {replay && snap && (
        <div className="grid grid-cols-1 xl:grid-cols-3 gap-4">
          <div className="xl:col-span-2 space-y-2">
            <div className="flex items-center gap-3">
              <button
                type="button"
                aria-label={playing ? "Pause replay" : "Play replay"}
                onClick={() => setPlaying((p) => !p)}
                className="inline-flex items-center justify-center w-8 h-8 rounded-lg bg-slate-100 hover:bg-slate-200"
              >
                {playing ? <Pause className="w-4 h-4" /> : <Play className="w-4 h-4" />}
              </button>
              <input
                aria-label="Replay time"
                type="range"
                min={0}
                max={replay.snapshots.length - 1}
                value={frame}
                onChange={(e) => setFrame(Number(e.target.value))}
                className="flex-1"
              />
              <span className="text-xs font-semibold text-slate-700 tabular-nums w-28 text-right">
                {snap.clock} · {replay.feature_flag_effective ? "with #6" : "#6 off"}
              </span>
            </div>
            <div className="h-80 rounded-lg overflow-hidden border border-slate-200">
              <MapContainer center={center} zoom={14} style={{ height: "100%", width: "100%" }} scrollWheelZoom={false}>
                <FitStore center={center} />
                <TileLayer
                  attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
                  url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
                />
                {deskSocieties.map((s) => (
                  <CircleMarker
                    key={s.society_id}
                    center={[s.gate_lat, s.gate_lon]}
                    radius={5}
                    pathOptions={{ color: SOCIETY_COLOR, weight: 1.5, fillOpacity: 0 }}
                  >
                    <Tooltip>
                      {s.name} · gated, guard desk · walk {s.avg_walk_min} min
                    </Tooltip>
                  </CircleMarker>
                ))}
                {snap.gates_with_parcels.map((g) => (
                  <CircleMarker
                    key={`g-${g.society_id}`}
                    center={[g.lat, g.lon]}
                    radius={6 + Math.min(8, g.parcels_waiting * 2)}
                    pathOptions={{ color: "#ffffff", weight: 2, fillColor: GATE_COLOR, fillOpacity: 0.9 }}
                  >
                    <Tooltip>
                      {g.name}: {g.parcels_waiting} parcel(s) waiting at gate
                    </Tooltip>
                  </CircleMarker>
                ))}
                {snap.priority_orders_active.map((p) => (
                  <CircleMarker
                    key={p.order_id}
                    center={[p.lat, p.lon]}
                    radius={6}
                    pathOptions={{ color: "#ffffff", weight: 2, fillColor: PRIORITY_COLOR, fillOpacity: 0.95 }}
                  >
                    <Tooltip>
                      {p.order_id} · priority · {p.status} · {p.action ?? "pending"}
                    </Tooltip>
                  </CircleMarker>
                ))}
              </MapContainer>
            </div>
            <div className="flex flex-wrap gap-4 text-xs text-slate-700" aria-label="Map legend">
              <span className="inline-flex items-center gap-1.5">
                <span className="inline-block w-3 h-3 rounded-full" style={{ background: GATE_COLOR }} /> Gate handover, parcels waiting (size = count)
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="inline-block w-3 h-3 rounded-full" style={{ background: PRIORITY_COLOR }} /> Active priority order
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="inline-block w-3 h-3 rounded-full border-2" style={{ borderColor: SOCIETY_COLOR }} /> Gated society with guard desk
              </span>
            </div>
          </div>

          <div className="space-y-3">
            <div className="grid grid-cols-2 gap-2">
              <div className="rounded-lg border border-slate-200 p-2">
                <div className="text-[11px] text-slate-500">Parcels waiting at gates</div>
                <div className="text-xl font-bold text-slate-900 tabular-nums">{snap.code_status_counts.PARCEL_AT_GATE}</div>
              </div>
              <div className="rounded-lg border border-slate-200 p-2">
                <div className="text-[11px] text-slate-500">Active codes (sent)</div>
                <div className="text-xl font-bold text-slate-900 tabular-nums">{snap.code_status_counts.SENT + snap.code_status_counts.GENERATED}</div>
              </div>
              <div className="rounded-lg border border-slate-200 p-2">
                <div className="text-[11px] text-slate-500">Active priority orders</div>
                <div className="text-xl font-bold text-slate-900 tabular-nums">{snap.priority_orders_active.length}</div>
              </div>
              <div className="rounded-lg border border-slate-200 p-2">
                <div className="text-[11px] text-slate-500">Expired / locked (ops)</div>
                <div className="text-xl font-bold text-slate-900 tabular-nums">
                  {snap.code_status_counts.EXPIRED} / {snap.code_status_counts.LOCKED}
                </div>
              </div>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {(Object.keys(STATUS_META) as CodeStatus[]).map((s) => (
                <span key={s} className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium ${STATUS_META[s].cls}`}>
                  {STATUS_META[s].icon}
                  {STATUS_META[s].label} {snap.code_status_counts[s]}
                </span>
              ))}
            </div>
            <div className="max-h-56 overflow-y-auto rounded-lg border border-slate-200">
              <table className="min-w-full text-[11px]">
                <thead className="bg-slate-50 text-slate-600 sticky top-0">
                  <tr>
                    <th className="text-left px-2 py-1">Order</th>
                    <th className="text-left px-2 py-1">Society</th>
                    <th className="text-left px-2 py-1">Code</th>
                    <th className="text-left px-2 py-1">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {snap.recent_codes.map((c) => (
                    <tr key={c.order_id}>
                      <td className="px-2 py-1 tabular-nums">{c.order_id}</td>
                      <td className="px-2 py-1">{c.society_id}</td>
                      <td className="px-2 py-1 font-mono">{c.code}</td>
                      <td className="px-2 py-1">
                        <span className={`inline-flex items-center gap-1 px-1.5 rounded ${STATUS_META[c.status].cls}`}>
                          {STATUS_META[c.status].icon}
                          {STATUS_META[c.status].label}
                          {c.failed_attempts > 0 ? ` · ${c.failed_attempts} wrong` : ""}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* Guard desk demo */}
      <div className="rounded-lg border border-slate-200 p-3 space-y-2">
        <h3 className="text-sm font-semibold text-slate-800">Guard desk demo (simulated)</h3>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <input aria-label="Order id" value={demoOrder} onChange={(e) => setDemoOrder(e.target.value)} className="border border-slate-300 rounded px-2 py-1 w-28" />
          <input aria-label="Society id" value={demoSociety} onChange={(e) => setDemoSociety(e.target.value)} className="border border-slate-300 rounded px-2 py-1 w-28" />
          <button type="button" onClick={() => demo("issue")} className="px-2.5 py-1 rounded bg-slate-100 hover:bg-slate-200 font-semibold">1. Issue &amp; send code</button>
          <button type="button" onClick={() => demo("gate")} className="px-2.5 py-1 rounded bg-slate-100 hover:bg-slate-200 font-semibold">2. Parcel at gate</button>
          <input aria-label="Code entered by guard" placeholder="code" value={demoCode} onChange={(e) => setDemoCode(e.target.value)} className="border border-slate-300 rounded px-2 py-1 w-20 font-mono" />
          <button type="button" onClick={() => demo("verify")} className="px-2.5 py-1 rounded bg-slate-100 hover:bg-slate-200 font-semibold">3. Guard verifies</button>
        </div>
        {demoSent && <p className="text-xs text-slate-600">Customer SMS (demo): your gate pickup code is <span className="font-mono font-semibold">{demoSent}</span></p>}
        {demoMsg && <p className="text-xs text-slate-800">{demoMsg}</p>}
      </div>
    </section>
  );
};
