import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowUpRight,
  BarChart3,
  Camera,
  Layers,
  Navigation,
  ScanLine,
  ShieldCheck,
  TrendingUp,
} from "lucide-react";
import {
  Bar,
  BarChart,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { batchingApi } from "../features/order-batching/api";
import type { BatchingMetrics } from "../types";

const PERIOD_OPTIONS = ["All time", "Weekly", "Monthly"] as const;
type Period = (typeof PERIOD_OPTIONS)[number];

const ORDER_TREND_DATA = [
  { label: "Jan", batched: 42, solo: 18 },
  { label: "Feb", batched: 51, solo: 22 },
  { label: "Mar", batched: 48, solo: 19 },
  { label: "Apr", batched: 63, solo: 24 },
  { label: "May", batched: 58, solo: 21 },
  { label: "Jun", batched: 76, solo: 25 },
  { label: "Jul", batched: 68, solo: 20 },
  { label: "Aug", batched: 71, solo: 22 },
  { label: "Sep", batched: 65, solo: 17 },
  { label: "Oct", batched: 79, solo: 23 },
  { label: "Nov", batched: 84, solo: 21 },
  { label: "Dec", batched: 91, solo: 19 },
];

const MIX_BY_PERIOD: Record<Period, { name: string; value: number; color: string }[]> = {
  "All time": [
    { name: "Dairy & Fresh", value: 36, color: "#FC3708" },
    { name: "Produce", value: 26, color: "#222026" },
    { name: "Snacks & Drinks", value: 21, color: "#8B8D92" },
    { name: "Staples", value: 17, color: "#D8DBDB" },
  ],
  Weekly: [
    { name: "Dairy & Fresh", value: 41, color: "#FC3708" },
    { name: "Produce", value: 24, color: "#222026" },
    { name: "Snacks & Drinks", value: 19, color: "#8B8D92" },
    { name: "Staples", value: 16, color: "#D8DBDB" },
  ],
  Monthly: [
    { name: "Dairy & Fresh", value: 33, color: "#FC3708" },
    { name: "Produce", value: 29, color: "#222026" },
    { name: "Snacks & Drinks", value: 23, color: "#8B8D92" },
    { name: "Staples", value: 15, color: "#D8DBDB" },
  ],
};

const STORE_PERF = [
  { store: "BLR-K", sla: 96, color: "#222026" },
  { store: "BLR-I", sla: 91, color: "#FC3708" },
  { store: "MUM-B", sla: 88, color: "#222026" },
  { store: "DEL-H", sla: 84, color: "#8B8D92" },
  { store: "HYD-J", sla: 89, color: "#222026" },
];

const CAPABILITIES = [
  {
    id: "01",
    name: "Combining Nearby Orders",
    area: "Dispatch",
    detail: "Two-phase society & spatial batching",
    metric: "Up to 64% km saved",
    to: "/batching",
    icon: Layers,
    badgeBg: "bg-[#222026] text-white",
  },
  {
    id: "02",
    name: "Predicting Customer Needs",
    area: "Inventory",
    detail: "Repeat rhythms & opt-in reminders",
    metric: "150 customers seeded",
    to: "/predictions",
    icon: BarChart3,
    badgeBg: "bg-[#FC3708] text-white",
  },
  {
    id: "03",
    name: "Product Photos Before Delivery",
    area: "Quality",
    detail: "Barcode-linked pack-out evidence",
    metric: "Instant refund check",
    to: "/photos",
    icon: Camera,
    badgeBg: "bg-[#E6E8E8] text-[#222026]",
  },
  {
    id: "04",
    name: "Delivery Problem Recovery",
    area: "Dispatch",
    detail: "Live WS incidents & rider handover",
    metric: "40 riders · 15 active",
    to: "/operations",
    icon: Navigation,
    badgeBg: "bg-[#222026] text-white",
  },
  {
    id: "05",
    name: "Easier Rider Addresses",
    area: "Quality",
    detail: "Society, block, floor & flat parser",
    metric: "Confidence scoring",
    to: "/addresses",
    icon: ScanLine,
    badgeBg: "bg-[#E6E8E8] text-[#222026]",
  },
  {
    id: "06",
    name: "Priority & Gate Pickup",
    area: "Dispatch",
    detail: "Express caps & security gate codes",
    metric: "Integrated in Ops",
    to: "/operations",
    icon: ShieldCheck,
    badgeBg: "bg-[#FC3708] text-white",
  },
];

export const HomePage: React.FC = () => {
  const [period, setPeriod] = useState<Period>("Monthly");
  const [batchMetrics, setBatchMetrics] = useState<BatchingMetrics | null>(null);
  const [activeDeliveries, setActiveDeliveries] = useState<number>(15);
  const [darkStoresCount, setDarkStoresCount] = useState<number>(5);

  useEffect(() => {
    batchingApi.getMetrics().then(setBatchMetrics).catch(() => {});
    fetch("/api/deliveries/active")
      .then((r) => (r.ok ? r.json() : []))
      .then((list) => Array.isArray(list) && setActiveDeliveries(list.length))
      .catch(() => {});
    fetch("/api/predictions/dashboard/options")
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => d?.dark_stores?.length && setDarkStoresCount(d.dark_stores.length))
      .catch(() => {});
  }, []);

  const totalOrders = batchMetrics?.totalOrders ?? 11;
  const ridersSaved = batchMetrics?.ridersSaved ?? 7;
  const distanceSavedPct = batchMetrics?.distanceSavedPercent ?? 61.2;
  const distanceSavedKm = batchMetrics?.distanceSavedKm ?? 8.4;
  const mix = MIX_BY_PERIOD[period];

  return (
    <div className="grid grid-cols-1 xl:grid-cols-12 gap-5 items-start">
      {/* Left Main Column (8/12) */}
      <div className="xl:col-span-9 space-y-5">
        {/* Signature 3 Hero KPI Cards (Obsidian / Orange / Stone) */}
        <section className="grid grid-cols-1 md:grid-cols-3 gap-4">
          {/* Card 1: Obsidian Dark */}
          <Link
            to="/batching"
            className="group rounded-[26px] bg-[#222026] text-white p-6 flex flex-col justify-between min-h-[192px] shadow-sm hover:-translate-y-0.5 transition-transform"
          >
            <div className="flex items-start justify-between">
              <div>
                <div className="text-xs font-medium text-white/65">Batching Orders</div>
                <div className="mt-1.5 text-[38px] font-bold tracking-tight leading-none">
                  {totalOrders.toLocaleString("en-IN")}
                </div>
              </div>
              <span className="w-8 h-8 rounded-full bg-white/10 flex items-center justify-center group-hover:bg-[#FC3708] transition-colors">
                <ArrowUpRight className="w-4 h-4" />
              </span>
            </div>

            <div className="mt-4 flex items-end justify-between gap-3">
              <div className="text-[11px] text-white/60">
                <span className="inline-flex items-center gap-1 text-white font-semibold mr-1">
                  <TrendingUp className="w-3 h-3 text-[#FC3708]" /> {activeDeliveries} live
                </span>
                deliveries tracked
              </div>
              <div className="flex items-end gap-1 h-9">
                {[38, 62, 48, 82, 68, 96].map((h, i) => (
                  <span
                    key={i}
                    style={{ height: `${h}%` }}
                    className={`w-2 rounded-full ${i === 5 ? "bg-[#FC3708]" : "bg-white/25"}`}
                  />
                ))}
              </div>
            </div>
          </Link>

          {/* Card 2: Electric Orange */}
          <Link
            to="/operations"
            className="group rounded-[26px] bg-[#FC3708] text-white p-6 flex flex-col justify-between min-h-[192px] shadow-sm hover:-translate-y-0.5 transition-transform"
          >
            <div className="flex items-start justify-between">
              <div>
                <div className="text-xs font-medium text-white/85">Riders Saved</div>
                <div className="mt-1.5 text-[38px] font-bold tracking-tight leading-none">
                  {ridersSaved}
                </div>
              </div>
              <span className="w-8 h-8 rounded-full bg-white/20 flex items-center justify-center group-hover:bg-[#222026] transition-colors">
                <ArrowUpRight className="w-4 h-4" />
              </span>
            </div>

            <div className="mt-5 space-y-2">
              <div className="flex items-center gap-1.5 h-7">
                <div className="h-full w-[28%] rounded-xl bg-white text-[#222026] text-[11px] font-bold flex items-center justify-center">
                  28%
                </div>
                <div className="h-full flex-1 rounded-xl bg-[#222026] text-white text-[11px] font-bold flex items-center justify-center">
                  72% batched
                </div>
              </div>
              <div className="flex justify-between text-[11px] text-white/85">
                <span>Solo express</span>
                <span>Combined trips</span>
              </div>
            </div>
          </Link>

          {/* Card 3: Soft Stone Gray */}
          <Link
            to="/predictions"
            className="group rounded-[26px] bg-[#E5E7E7] text-[#222026] p-6 flex flex-col justify-between min-h-[192px] hover:-translate-y-0.5 transition-transform"
          >
            <div className="flex items-start justify-between">
              <div>
                <div className="text-xs font-medium text-[#5A5A62]">Distance Saved</div>
                <div className="mt-1.5 text-[38px] font-bold tracking-tight leading-none">
                  {distanceSavedKm.toFixed(1)}
                  <span className="text-lg font-semibold text-[#5A5A62] ml-1">km</span>
                </div>
              </div>
              <span className="w-8 h-8 rounded-full bg-white flex items-center justify-center group-hover:bg-[#222026] group-hover:text-white transition-colors">
                <ArrowUpRight className="w-4 h-4" />
              </span>
            </div>

            <div className="mt-4 flex items-end justify-between gap-3">
              <span className="rounded-full bg-[#222026] text-white text-[11px] font-bold px-2.5 py-1">
                -{distanceSavedPct}% km
              </span>
              <div className="flex items-end gap-1.5 h-10">
                {[45, 72, 58, 92, 65, 84, 52].map((h, i) => (
                  <span
                    key={i}
                    style={{ height: `${h}%` }}
                    className={`w-2.5 rounded-full ${
                      i === 3 ? "bg-[#FC3708]" : i % 2 === 0 ? "bg-[#222026]" : "bg-[#BFC2C2]"
                    }`}
                  />
                ))}
              </div>
            </div>
          </Link>
        </section>

        {/* Center Stage Chart Card */}
        <section className="rounded-[26px] bg-white border border-[#E5E7E7] p-6">
          <div className="flex flex-wrap items-center justify-between gap-3 mb-5">
            <div>
              <h2 className="text-lg font-bold tracking-tight text-[#222026]">
                Orders &amp; Batching Efficiency
              </h2>
              <p className="text-xs text-[#76767E] mt-0.5">
                Combined trips vs solo express dispatches across {darkStoresCount} dark stores
              </p>
            </div>
            <div className="flex items-center gap-4 text-xs font-medium text-[#5A5A62]">
              <span className="inline-flex items-center gap-1.5">
                <i className="w-2.5 h-2.5 rounded-full bg-[#222026] inline-block" /> Batched
              </span>
              <span className="inline-flex items-center gap-1.5">
                <i className="w-2.5 h-2.5 rounded-full bg-[#FC3708] inline-block" /> Express Solo
              </span>
            </div>
          </div>

          <div className="h-[250px] w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={ORDER_TREND_DATA} barGap={4}>
                <XAxis
                  dataKey="label"
                  axisLine={false}
                  tickLine={false}
                  tick={{ fill: "#76767E", fontSize: 12 }}
                />
                <YAxis
                  axisLine={false}
                  tickLine={false}
                  tick={{ fill: "#76767E", fontSize: 12 }}
                  width={32}
                />
                <Tooltip
                  cursor={{ fill: "rgba(34,32,38,0.04)", radius: 10 }}
                  contentStyle={{
                    backgroundColor: "#222026",
                    border: "none",
                    borderRadius: 14,
                    color: "#fff",
                    fontSize: 12,
                  }}
                  itemStyle={{ color: "#fff" }}
                />
                <Bar dataKey="batched" name="Batched Orders" fill="#222026" radius={[6, 6, 0, 0]} maxBarSize={18} />
                <Bar dataKey="solo" name="Express Solo" fill="#FC3708" radius={[6, 6, 0, 0]} maxBarSize={18} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </section>

        {/* Bottom Platform Modules Table (All 6 Features) */}
        <section className="rounded-[26px] bg-white border border-[#E5E7E7] p-6">
          <div className="flex items-center justify-between mb-4">
            <div>
              <h2 className="text-lg font-bold tracking-tight text-[#222026]">
                Platform Capabilities
              </h2>
              <p className="text-xs text-[#76767E]">All 6 quick-commerce optimizers connected &amp; live</p>
            </div>
            <span className="rounded-full bg-[#FFF1EC] text-[#FC3708] text-xs font-bold px-3 py-1">
              6 / 6 Live
            </span>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="text-[11px] font-semibold uppercase tracking-wider text-[#76767E] border-b border-[#EFEFEF]">
                  <th className="py-3 pr-4">Feature</th>
                  <th className="py-3 pr-4">Area</th>
                  <th className="py-3 pr-4">Capability</th>
                  <th className="py-3 pr-4">Status</th>
                  <th className="py-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody>
                {CAPABILITIES.map((cap) => {
                  const Icon = cap.icon;
                  return (
                    <tr
                      key={cap.id}
                      className="border-b border-[#F3F4F4] last:border-b-0 hover:bg-[#FAFAFA] transition-colors"
                    >
                      <td className="py-3.5 pr-4">
                        <div className="flex items-center gap-3">
                          <span
                            className={`w-9 h-9 rounded-xl flex items-center justify-center shrink-0 ${cap.badgeBg}`}
                          >
                            <Icon className="w-4 h-4" />
                          </span>
                          <div>
                            <div className="text-sm font-semibold text-[#222026]">{cap.name}</div>
                            <div className="text-[11px] text-[#76767E]">Feature {cap.id}</div>
                          </div>
                        </div>
                      </td>
                      <td className="py-3.5 pr-4 text-xs font-medium text-[#5A5A62]">{cap.area}</td>
                      <td className="py-3.5 pr-4 text-xs text-[#5A5A62]">{cap.detail}</td>
                      <td className="py-3.5 pr-4">
                        <span className="inline-flex items-center gap-1.5 rounded-full bg-[#F3F4F4] px-2.5 py-1 text-[11px] font-semibold text-[#222026]">
                          <span className="w-1.5 h-1.5 rounded-full bg-[#FC3708]" />
                          {cap.metric}
                        </span>
                      </td>
                      <td className="py-3.5 text-right">
                        <Link
                          to={cap.to}
                          className="inline-flex items-center gap-1 rounded-full bg-[#222026] text-white text-xs font-semibold px-3 py-1.5 hover:bg-[#FC3708] transition-colors"
                        >
                          Open
                          <ArrowUpRight className="w-3.5 h-3.5" />
                        </Link>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>
      </div>

      {/* Right Analytics Column (3/12) */}
      <div className="xl:col-span-3 space-y-5">
        {/* Donut Card: Top Categories */}
        <section className="rounded-[26px] bg-white border border-[#E5E7E7] p-6">
          <div className="flex items-center justify-between mb-3">
            <h2 className="text-base font-bold text-[#222026]">Top Categories</h2>
            <ArrowUpRight className="w-4 h-4 text-[#76767E]" />
          </div>

          <div className="h-[190px] w-full">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={mix}
                  dataKey="value"
                  nameKey="name"
                  innerRadius={48}
                  outerRadius={76}
                  paddingAngle={3}
                  stroke="none"
                >
                  {mix.map((entry) => (
                    <Cell key={entry.name} fill={entry.color} />
                  ))}
                </Pie>
                <Tooltip
                  contentStyle={{
                    backgroundColor: "#222026",
                    border: "none",
                    borderRadius: 12,
                    color: "#fff",
                    fontSize: 12,
                  }}
                />
              </PieChart>
            </ResponsiveContainer>
          </div>

          <div className="grid grid-cols-2 gap-2 mt-2 mb-4">
            {mix.map((item) => (
              <div key={item.name} className="flex items-center gap-1.5 text-[11px] text-[#5A5A62]">
                <i className="w-2 h-2 rounded-full shrink-0" style={{ background: item.color }} />
                <span className="truncate">{item.name}</span>
              </div>
            ))}
          </div>

          <div className="grid grid-cols-3 gap-1 bg-[#F3F4F4] p-1 rounded-full">
            {PERIOD_OPTIONS.map((p) => (
              <button
                key={p}
                type="button"
                onClick={() => setPeriod(p)}
                className={`rounded-full py-1.5 text-[11px] font-semibold transition-colors ${
                  period === p
                    ? "bg-[#FC3708] text-white"
                    : "text-[#5A5A62] hover:text-[#222026]"
                }`}
              >
                {p}
              </button>
            ))}
          </div>
        </section>

        {/* Bar Card: Dark Store SLA */}
        <section className="rounded-[26px] bg-white border border-[#E5E7E7] p-6 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-bold text-[#222026]">Dark Store SLA</h2>
            <span className="text-xs font-semibold text-[#FC3708]">{darkStoresCount} hubs</span>
          </div>

          <div className="h-[175px] w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={STORE_PERF}>
                <XAxis
                  dataKey="store"
                  axisLine={false}
                  tickLine={false}
                  tick={{ fill: "#76767E", fontSize: 11 }}
                />
                <Tooltip
                  cursor={{ fill: "rgba(34,32,38,0.05)" }}
                  contentStyle={{
                    backgroundColor: "#222026",
                    border: "none",
                    borderRadius: 12,
                    color: "#fff",
                    fontSize: 12,
                  }}
                />
                <Bar dataKey="sla" name="On-time %" radius={[8, 8, 0, 0]} maxBarSize={26}>
                  {STORE_PERF.map((entry) => (
                    <Cell key={entry.store} fill={entry.color} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>

          <Link
            to="/batching"
            className="w-full inline-flex items-center justify-center rounded-full bg-[#222026] text-white text-sm font-semibold py-3 hover:bg-[#FC3708] transition-colors"
          >
            Run Batch Optimizer
          </Link>
        </section>
      </div>
    </div>
  );
};
