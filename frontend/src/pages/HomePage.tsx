import React from "react";
import { Link } from "react-router-dom";
import { ArrowRight, BarChart3, BellRing, Camera, Layers, MapPinned, Navigation, ShieldCheck } from "lucide-react";

const features = [
  { id: "01", title: "Combining Nearby Orders", to: "/batching", icon: Layers, metric: "Spatial and society batching", detail: "Groups nearby deliveries into optimized rider trips." },
  { id: "02", title: "Predicting Customer Needs", to: "/predictions", icon: BarChart3, metric: "Restock forecasts", detail: "Predicts repeat purchases and store replenishment needs." },
  { id: "03", title: "Product Photos Before Delivery", to: "/photos", icon: Camera, metric: "Barcode-linked proof", detail: "Links pack-out photos to products for complaint checks." },
  { id: "04", title: "Automatic Delivery Recovery", to: "/operations", icon: Navigation, metric: "Live delivery recovery", detail: "Responds to delivery disruptions and at-risk orders." },
  { id: "05", title: "Easier Addresses for Riders", to: "/addresses", icon: MapPinned, metric: "Society · Block · Floor · Flat", detail: "Structures address details for easier last-mile handoffs." },
  { id: "06", title: "Priority & Gate Pickup", to: "/operations", icon: ShieldCheck, metric: "Express and gate handoff", detail: "Supports priority delivery and verified society gate pickup." },
];

export const HomePage: React.FC = () => <section className="relative overflow-hidden rounded-3xl border border-slate-200/80 bg-gradient-to-b from-[#FEF9C3]/35 via-white to-[#F3E8FF]/35 p-5 sm:p-8 shadow-xs">
  <div className="mb-7 text-center"><span className="inline-flex rounded-full bg-[#FEF9C3] border border-[#FDE047] px-3 py-1 text-[11px] font-bold uppercase tracking-wider">Quickcom operations</span><h1 className="mt-2 text-xl sm:text-2xl font-extrabold">Six connected proposals</h1><p className="mt-1 text-sm text-slate-600">Select a feature to open its workflow.</p></div>
  <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">{features.map(({ id, title, to, icon: Icon, metric, detail }) => <Link key={id} to={to} className="group relative rounded-2xl border border-slate-200 bg-white p-5 shadow-sm transition hover:-translate-y-1 hover:border-[#6D28D9] hover:shadow-lg"><div className="mb-3 flex items-center justify-between"><span className="text-[11px] font-bold uppercase tracking-wider text-[#6D28D9]">Proposal {id}</span><span className="grid h-9 w-9 place-items-center rounded-xl bg-[#F3E8FF] text-[#6D28D9] group-hover:bg-[#F8CB46] group-hover:text-[#1A1A1A]"><Icon size={17}/></span></div><h2 className="font-extrabold">{title}</h2><p className="mt-1.5 text-xs leading-relaxed text-slate-600">{detail}</p><div className="mt-4 flex items-center justify-between border-t border-slate-100 pt-3 text-[11px] font-semibold text-slate-500"><span>{metric}</span><ArrowRight size={15} className="text-[#6D28D9]"/></div></Link>)}</div>
  <div className="mt-4 flex flex-wrap gap-2"><Link to="/predictions/reminders" className="inline-flex items-center gap-2 rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm font-semibold hover:bg-[#F3E8FF]"><BellRing size={15} className="text-[#6D28D9]"/>Customer Reminders</Link></div>
</section>;
