import React, { useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowRight,
  BarChart3,
  BellRing,
  Camera,
  CheckCircle2,
  Layers,
  MapPinned,
  Navigation,
  ShieldCheck,
} from "lucide-react";

type FeatureNode = {
  id: string;
  name: string;
  status: string;
  to: string;
  tier: "Apex" | "Core Engine" | "Foundation";
  icon: React.ComponentType<{ className?: string }>;
  description: string;
  metric: string;
};

const topTier: FeatureNode[] = [
  {
    id: "01",
    name: "Combining Nearby Orders",
    status: "Live",
    to: "/batching",
    tier: "Apex",
    icon: Layers,
    metric: "Up to 38% fewer rider trips",
    description:
      "Groups same-society and nearby orders into single optimized rider trips with priority express bypass and consolidated society gate pickup stops.",
  },
];

const middleTier: FeatureNode[] = [
  {
    id: "02",
    name: "Predicting Customer Needs",
    status: "Live",
    to: "/predictions",
    tier: "Core Engine",
    icon: BarChart3,
    metric: "24h / 48h dark-store restock",
    description:
      "Learns per-customer repeat-purchase rhythms, generates opt-in reminders (never auto-orders), and rolls demand into per-dark-store replenishment recommendations.",
  },
  {
    id: "04",
    name: "Automatic Delivery-Problem Handling",
    status: "Live",
    to: "/operations",
    tier: "Core Engine",
    icon: Navigation,
    metric: "Real-time ETA handover recovery",
    description:
      "Monitors live deliveries, detects traffic/closures/breakdowns, evaluates road-ETA handover candidates, and recovers at-risk orders safely.",
  },
];

const bottomTier: FeatureNode[] = [
  {
    id: "03",
    name: "Product Photos Before Delivery",
    status: "Live",
    to: "/photo-verification",
    tier: "Foundation",
    icon: Camera,
    metric: "Barcode-linked pack-out proof",
    description:
      "Links pre-dispatch pack-out photos to item barcodes and SKUs so damage complaints are resolved from verifiable evidence.",
  },
  {
    id: "05",
    name: "Easier Addresses for Riders",
    status: "Live",
    to: "/address-intelligence",
    tier: "Foundation",
    icon: MapPinned,
    metric: "Society · Block · Floor · Flat",
    description:
      "Parses unstructured delivery instructions into clean society, block, floor, flat, and landmark fields for faster doorstep handoffs.",
  },
  {
    id: "06",
    name: "Priority Delivery & Society Gate Pickup",
    status: "Integrated",
    to: "/operations",
    tier: "Foundation",
    icon: ShieldCheck,
    metric: "Express bypass & gate stops",
    description:
      "Supports express bypass routing and consolidated society gate pickup stops across batching and live delivery operations.",
  },
];

export const HomePage: React.FC = () => {
  const [hoveredId, setHoveredId] = useState<string | null>(null);

  const renderCard = (feat: FeatureNode, index: number, isApex = false) => {
    const Icon = feat.icon;
    const isHovered = hoveredId === feat.id;
    const isDimmed = hoveredId !== null && !isHovered;

    return (
      <Link
        key={feat.id}
        to={feat.to}
        onMouseEnter={() => setHoveredId(feat.id)}
        onMouseLeave={() => setHoveredId(null)}
        onFocus={() => setHoveredId(feat.id)}
        onBlur={() => setHoveredId(null)}
        style={{ animationDelay: `${index * 0.45}s` }}
        className={`pyramid-float group relative flex flex-col justify-between rounded-2xl border bg-white p-5 transition-all duration-300 ${
          isApex
            ? "border-[#F8CB46] ring-2 ring-[#F8CB46]/35 shadow-md"
            : "border-slate-200 shadow-sm"
        } ${
          isHovered
            ? "-translate-y-2.5 scale-[1.02] border-[#6D28D9] ring-4 ring-[#6D28D9]/15 shadow-xl shadow-[#6D28D9]/15 z-10"
            : isDimmed
            ? "opacity-75 scale-[0.99]"
            : "hover:-translate-y-2 hover:border-[#6D28D9] hover:shadow-xl"
        }`}
      >
        {/* Top accent bar */}
        <div
          className={`absolute inset-x-0 top-0 h-1.5 rounded-t-2xl transition-colors duration-300 ${
            isHovered
              ? "bg-gradient-to-r from-[#F8CB46] via-[#EAB308] to-[#6D28D9]"
              : isApex
              ? "bg-[#F8CB46]"
              : "bg-slate-200 group-hover:bg-[#6D28D9]"
          }`}
        />

        <div>
          <div className="flex items-center justify-between gap-2 mb-3 pt-1">
            <div className="flex items-center gap-2.5">
              <div
                className={`w-9 h-9 rounded-xl flex items-center justify-center transition-colors duration-300 ${
                  isHovered || isApex
                    ? "bg-[#F8CB46] text-[#1A1A1A]"
                    : "bg-[#F3E8FF] text-[#6D28D9] group-hover:bg-[#F8CB46] group-hover:text-[#1A1A1A]"
                }`}
              >
                <Icon className="w-4 h-4" />
              </div>
              <div>
                <span className="text-[11px] font-bold uppercase tracking-wider text-[#6D28D9] block leading-none">
                  Proposal {feat.id}
                </span>
                <span className="text-[10px] font-semibold text-slate-400 uppercase tracking-wide">
                  {feat.tier}
                </span>
              </div>
            </div>

            <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-[#F3E8FF] text-[#6D28D9] border border-[#DDD6FE]">
              <CheckCircle2 className="w-3 h-3" />
              {feat.status}
            </span>
          </div>

          <h2 className="text-base font-extrabold text-[#1A1A1A] group-hover:text-[#6D28D9] transition-colors">
            {feat.name}
          </h2>
          <p className="text-xs text-slate-600 mt-1.5 leading-relaxed">{feat.description}</p>
        </div>

        <div className="mt-4 pt-3 border-t border-slate-100 flex items-center justify-between gap-2">
          <span className="text-[11px] font-semibold text-slate-500">{feat.metric}</span>
          <span className="inline-flex items-center gap-1 text-xs font-bold text-[#6D28D9] group-hover:translate-x-0.5 transition-transform">
            Explore
            <ArrowRight className="w-3.5 h-3.5" />
          </span>
        </div>
      </Link>
    );
  };

  return (
    <div className="space-y-8">
      {/* Interactive 1-2-3 Proposal Pyramid */}
      <section className="relative rounded-3xl border border-slate-200/80 bg-gradient-to-b from-[#FEF9C3]/35 via-white to-[#F3E8FF]/35 p-5 sm:p-8 shadow-xs overflow-hidden">
        <div className="text-center max-w-xl mx-auto mb-7">
          <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-[#FEF9C3] border border-[#FDE047] text-[#1A1A1A] text-[11px] font-bold uppercase tracking-wider">
            6-Proposal Architecture Pyramid
          </span>
          <h2 className="mt-2 text-xl sm:text-2xl font-extrabold text-[#1A1A1A] tracking-tight">
            Hover any layer to inspect &amp; launch
          </h2>
        </div>

        <div className="space-y-6">
          {/* Layer 1: 1 block (Apex) */}
          <div className="max-w-md mx-auto">
            {topTier.map((feat, idx) => renderCard(feat, idx, true))}
          </div>

          {/* Subtle connector */}
          <div className="hidden md:flex items-center justify-center gap-2">
            <span className="h-px w-16 bg-gradient-to-r from-transparent to-[#F8CB46]" />
            <span className="w-2 h-2 rounded-full bg-[#F8CB46] ring-4 ring-[#FEF9C3]" />
            <span className="h-px w-16 bg-gradient-to-l from-transparent to-[#F8CB46]" />
          </div>

          {/* Layer 2: 2 blocks */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-5 max-w-4xl mx-auto">
            {middleTier.map((feat, idx) => renderCard(feat, idx + 1))}
          </div>

          {/* Subtle connector */}
          <div className="hidden md:flex items-center justify-center gap-2">
            <span className="h-px w-24 bg-gradient-to-r from-transparent to-[#6D28D9]/40" />
            <span className="w-2 h-2 rounded-full bg-[#6D28D9] ring-4 ring-[#F3E8FF]" />
            <span className="h-px w-24 bg-gradient-to-l from-transparent to-[#6D28D9]/40" />
          </div>

          {/* Layer 3: 3 blocks (Base) */}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
            {bottomTier.map((feat, idx) => renderCard(feat, idx + 3))}
          </div>
        </div>
      </section>
    </div>
  );
};
