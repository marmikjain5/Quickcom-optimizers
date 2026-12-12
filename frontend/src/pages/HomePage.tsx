import React from "react";
import { Link } from "react-router-dom";
import {
  ArrowRight,
  BarChart3,
  BellRing,
  Camera,
  CheckCircle2,
  Layers,
  Navigation,
  ScanLine,
} from "lucide-react";

const platformFeatures = [
  {
    id: "01",
    name: "Combining Nearby Orders",
    status: "Active",
    active: true,
    to: "/batching",
    description:
      "Groups same-society and nearby orders into single optimized rider trips with priority express bypass and consolidated society gate pickup stops.",
  },
  {
    id: "02",
    name: "Predicting Customer Needs",
    status: "Active",
    active: true,
    to: "/predictions",
    description:
      "Learns per-customer repeat-purchase rhythms, generates opt-in reminders (never auto-orders), and rolls demand into per-dark-store replenishment recommendations.",
  },
  {
    id: "03",
    name: "Product Photos Before Delivery",
    status: "Active",
    active: true,
    to: "/photos",
    description:
      "Links pre-dispatch pack-out photos to product barcodes so customer damage complaints are verified from visual evidence before refunding.",
  },
  {
    id: "04",
    name: "Automatic Delivery-Problem Handling",
    status: "Active",
    active: true,
    to: "/operations",
    description:
      "Monitors live deliveries, detects traffic/closures/breakdowns, evaluates road-ETA handover candidates, and recovers at-risk orders safely.",
  },
  {
    id: "05",
    name: "Easier Addresses for Riders",
    status: "Active",
    active: true,
    to: "/addresses",
    description:
      "Parses long free-text addresses into society, block, floor, flat, and landmark fields with confidence scoring before dispatch.",
  },
  {
    id: "06",
    name: "Priority Delivery & Society Gate Pickup",
    status: "Active",
    active: true,
    to: "/operations",
    description:
      "Adds express priority caps and society security-gate drop-offs with unique verification codes inside the Delivery Recovery operations console.",
  },
];

export const HomePage: React.FC = () => {
  return (
    <div className="space-y-6">
      <section className="bg-white rounded-2xl border border-slate-200 p-6 sm:p-8 shadow-xs">
        <div className="max-w-3xl space-y-3">
          <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-indigo-50 text-indigo-700 text-xs font-semibold">
            <Layers className="w-3.5 h-3.5" />
            HyperSpeed Quick Commerce Platform
          </div>
          <h1 className="text-2xl sm:text-3xl font-bold text-slate-900 tracking-tight">
            Unified 6-Feature Quick Commerce Operations Platform
          </h1>
          <p className="text-slate-600 text-sm sm:text-base leading-relaxed">
            All six proposals live in one platform: nearby order batching, repeat-purchase
            predictions &amp; reminders, pre-delivery photo verification, autonomous delivery
            recovery, rider-ready address parsing, and priority delivery with society gate pickup.
          </p>
          <div className="pt-2 flex flex-wrap gap-3">
            <Link
              to="/batching"
              className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-blue-600 text-white text-sm font-semibold hover:bg-blue-700 transition-colors"
            >
              <Layers className="w-4 h-4" />
              Open Order Batching Console
              <ArrowRight className="w-4 h-4" />
            </Link>
            <Link
              to="/predictions"
              className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-indigo-600 text-white text-sm font-semibold hover:bg-indigo-700 transition-colors"
            >
              <BarChart3 className="w-4 h-4" />
              Open Needs &amp; Demand Dashboard
              <ArrowRight className="w-4 h-4" />
            </Link>
            <Link
              to="/predictions/reminders"
              className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-white border border-slate-300 text-slate-800 text-sm font-semibold hover:bg-slate-50 transition-colors"
            >
              <BellRing className="w-4 h-4 text-indigo-600" />
              Open Customer Reminders View
            </Link>
            <Link
              to="/photos"
              className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-amber-600 text-white text-sm font-semibold hover:bg-amber-700 transition-colors"
            >
              <Camera className="w-4 h-4" />
              Photo Verification
            </Link>
            <Link
              to="/addresses"
              className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-violet-600 text-white text-sm font-semibold hover:bg-violet-700 transition-colors"
            >
              <ScanLine className="w-4 h-4" />
              Address Intelligence
            </Link>
            <Link
              to="/operations"
              className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-emerald-600 text-white text-sm font-semibold hover:bg-emerald-700 transition-colors"
            >
              <Navigation className="w-4 h-4" />
              Open Delivery Recovery Operations
              <ArrowRight className="w-4 h-4" />
            </Link>
          </div>
        </div>
      </section>

      <section className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
        {platformFeatures.map((feat) => (
          <Link
            key={feat.id}
            to={feat.to}
            className="block rounded-xl border p-5 bg-white border-indigo-200 shadow-xs hover:border-indigo-400 hover:shadow-sm transition-all"
          >
            <div className="flex items-center justify-between mb-2">
              <span className="text-xs font-bold uppercase tracking-wider text-slate-500">
                Feature {feat.id}
              </span>
              <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200">
                <CheckCircle2 className="w-3.5 h-3.5" />
                Live
              </span>
            </div>
            <h2 className="font-semibold text-slate-900">{feat.name}</h2>
            <p className="text-xs text-slate-600 mt-1.5 leading-relaxed">{feat.description}</p>
          </Link>
        ))}
      </section>
    </div>
  );
};
