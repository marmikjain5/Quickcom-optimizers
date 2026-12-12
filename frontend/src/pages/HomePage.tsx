import React from "react";
import { Link } from "react-router-dom";
import { ArrowRight, BarChart3, BellRing, CheckCircle2, Layers, Navigation } from "lucide-react";

const platformFeatures = [
  {
    id: "01",
    name: "Combining Nearby Orders",
    status: "Active",
    active: true,
    description:
      "Groups same-society and nearby orders into single optimized rider trips with priority express bypass and consolidated society gate pickup stops.",
  },
  {
    id: "02",
    name: "Predicting Customer Needs",
    status: "Active",
    active: true,
    description:
      "Learns per-customer repeat-purchase rhythms, generates opt-in reminders (never auto-orders), and rolls demand into per-dark-store replenishment recommendations.",
  },
  { id: "03", name: "Product Photos Before Delivery", status: "Team Slot", active: false },
  {
    id: "04",
    name: "Automatic Delivery-Problem Handling",
    status: "Active",
    active: true,
    description:
      "Monitors live deliveries, detects traffic/closures/breakdowns, evaluates road-ETA handover candidates, and recovers at-risk orders safely.",
  },
  { id: "05", name: "Easier Addresses for Riders", status: "Team Slot", active: false },
  { id: "06", name: "Priority Delivery & Society Gate Pickup", status: "Team Slot", active: false },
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
            Predictive Restock &amp; Dark Store Demand Intelligence
          </h1>
          <p className="text-slate-600 text-sm sm:text-base leading-relaxed">
            Explore Feature 02 end to end: inspect customer repeat-purchase predictions, manage
            customer-confirmed reminders without auto-ordering, and review dark-store inventory
            replenishment recommendations.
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
          <div
            key={feat.id}
            className={`rounded-xl border p-5 ${
              feat.active
                ? "bg-white border-indigo-200 shadow-xs"
                : "bg-slate-100/70 border-slate-200 opacity-75"
            }`}
          >
            <div className="flex items-center justify-between mb-2">
              <span className="text-xs font-bold uppercase tracking-wider text-slate-500">
                Feature {feat.id}
              </span>
              {feat.active ? (
                <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200">
                  <CheckCircle2 className="w-3.5 h-3.5" />
                  Live
                </span>
              ) : (
                <span className="px-2 py-0.5 rounded-full text-xs font-medium bg-slate-200 text-slate-600">
                  {feat.status}
                </span>
              )}
            </div>
            <h2 className="font-semibold text-slate-900">{feat.name}</h2>
            {feat.description && (
              <p className="text-xs text-slate-600 mt-1.5 leading-relaxed">{feat.description}</p>
            )}
          </div>
        ))}
      </section>
    </div>
  );
};
