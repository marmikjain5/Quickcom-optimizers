import React, { useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import {
  BarChart3,
  BellRing,
  Camera,
  Gauge,
  LayoutGrid,
  Layers,
  Menu,
  Navigation,
  ScanLine,
  Search,
  X,
} from "lucide-react";

const navItems = [
  { to: "/", label: "Overview", group: "Ops", icon: LayoutGrid, end: true },
  { to: "/simulation", label: "Simulation", group: "Ops", icon: Gauge, end: true },
  { to: "/batching", label: "Order Batching", group: "Dispatch", icon: Layers, end: false },
  { to: "/operations", label: "Delivery & Gate", group: "Dispatch", icon: Navigation, end: false },
  { to: "/predictions", label: "Demand & Stock", group: "Inventory", icon: BarChart3, end: true },
  { to: "/predictions/reminders", label: "Reminders", group: "Inventory", icon: BellRing, end: false },
  { to: "/photos", label: "Photo Proof", group: "Quality", icon: Camera, end: false },
  { to: "/addresses", label: "Address Parser", group: "Quality", icon: ScanLine, end: false },
];

const ROUTE_TITLES: Record<string, { title: string; subtitle: string }> = {
  "/": { title: "HyperSpeed Ops", subtitle: "Live quick-commerce command center" },
  "/simulation": { title: "Simulation", subtitle: "Baseline and predictive operations scenarios" },
  "/batching": { title: "Order Batching", subtitle: "Feature 01 · Combining nearby orders" },
  "/predictions": { title: "Demand & Restock", subtitle: "Feature 02 · Predictive inventory" },
  "/predictions/reminders": { title: "Customer Reminders", subtitle: "Feature 02 · Opt-in reorders" },
  "/photos": { title: "Photo Evidence", subtitle: "Feature 03 · Pre-dispatch verification" },
  "/addresses": { title: "Address Intelligence", subtitle: "Feature 05 · Rider-ready parsing" },
  "/operations": { title: "Delivery & Gate Pickup", subtitle: "Features 04 & 06 · Live recovery" },
};

export const Layout: React.FC = () => {
  const { pathname } = useLocation();
  const [mobileOpen, setMobileOpen] = useState(false);
  const meta = ROUTE_TITLES[pathname] ?? ROUTE_TITLES["/"];

  return (
    <div className="min-h-screen flex bg-[#F3F4F4] text-[#222026]">
      {/* Mobile backdrop */}
      {mobileOpen && (
        <div
          className="fixed inset-0 z-40 bg-[#222026]/40 backdrop-blur-[2px] lg:hidden"
          onClick={() => setMobileOpen(false)}
        />
      )}

      {/* Slim Left Icon-Rail Sidebar (matches Dribbble reference) */}
      <aside
        className={`fixed lg:sticky top-0 left-0 z-50 h-screen bg-white border-r border-[#E5E7E7] flex flex-col justify-between transition-transform duration-200 ${
          mobileOpen ? "translate-x-0 w-60" : "-translate-x-full lg:translate-x-0 lg:w-[76px]"
        }`}
      >
        <div className="flex flex-col items-center py-5 px-3 gap-6">
          {/* Brand Logo Mark */}
          <div className="w-full flex items-center justify-between lg:justify-center">
            <NavLink
              to="/"
              onClick={() => setMobileOpen(false)}
              className="w-11 h-11 rounded-2xl bg-[#FC3708] text-white flex items-center justify-center font-extrabold text-xl tracking-tight shadow-sm hover:bg-[#E02F05] transition-colors shrink-0"
              title="HyperSpeed Quick Commerce"
            >
              H
            </NavLink>
            <button
              className="lg:hidden p-2 rounded-xl text-[#222026] hover:bg-[#F3F4F4]"
              onClick={() => setMobileOpen(false)}
              aria-label="Close menu"
            >
              <X className="w-5 h-5" />
            </button>
          </div>

          {/* Navigation Icons */}
          <nav className="w-full flex flex-col gap-1.5" aria-label="Primary navigation">
            {navItems.map(({ to, label, icon: Icon, end }) => (
              <NavLink
                key={to}
                to={to}
                end={end}
                onClick={() => setMobileOpen(false)}
                title={label}
                className={({ isActive }) =>
                  `group relative flex items-center lg:justify-center gap-3 px-3 py-2.5 rounded-2xl text-sm font-medium transition-all ${
                    isActive
                      ? "bg-[#222026] text-white shadow-sm"
                      : "text-[#6D6D75] hover:bg-[#F3F4F4] hover:text-[#222026]"
                  }`
                }
              >
                <Icon className="w-[19px] h-[19px] shrink-0" />
                <span className="lg:hidden truncate">{label}</span>
                {/* Hover tooltip on desktop rail */}
                <span className="hidden lg:block pointer-events-none opacity-0 group-hover:opacity-100 transition-opacity absolute left-14 z-50 whitespace-nowrap rounded-xl bg-[#222026] px-2.5 py-1.5 text-xs font-medium text-white shadow-lg">
                  {label}
                </span>
              </NavLink>
            ))}
          </nav>
        </div>

        {/* Bottom Operator Dot */}
        <div className="p-3 pb-5 flex flex-col items-center gap-2">
          <div
            className="w-10 h-10 rounded-full bg-[#222026] text-white text-xs font-bold flex items-center justify-center ring-2 ring-[#F3F4F4]"
            title="Operations Control"
          >
            OC
          </div>
          <span className="hidden lg:block text-[10px] font-semibold text-[#76767E] uppercase tracking-wider">
            Live
          </span>
        </div>
      </aside>

      {/* Main Content Area */}
      <div className="flex-1 min-w-0 flex flex-col">
        {/* Clean Airy Topbar */}
        <header className="sticky top-0 z-30 h-[72px] bg-[#F3F4F4]/90 backdrop-blur-md border-b border-[#E5E7E7]/80 px-4 sm:px-7 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3 min-w-0">
            <button
              className="lg:hidden p-2 rounded-xl bg-white border border-[#E5E7E7] text-[#222026]"
              onClick={() => setMobileOpen(true)}
              aria-label="Open menu"
            >
              <Menu className="w-5 h-5" />
            </button>
            <div className="min-w-0">
              <div className="text-[18px] sm:text-[20px] font-bold tracking-tight text-[#222026] leading-tight truncate">
                {meta.title}
              </div>
              <div className="text-xs text-[#76767E] truncate">{meta.subtitle}</div>
            </div>
          </div>

          <div className="flex items-center gap-2.5 sm:gap-3 shrink-0">
            <div className="hidden md:flex items-center gap-2 rounded-full bg-white border border-[#E5E7E7] px-3.5 py-2 text-xs text-[#76767E]">
              <Search className="w-3.5 h-3.5" />
              <span>6 features active</span>
            </div>
            <div className="hidden sm:inline-flex items-center gap-2 rounded-full bg-white border border-[#E5E7E7] px-3.5 py-2 text-xs font-semibold text-[#222026]">
              <span className="w-2 h-2 rounded-full bg-[#FC3708] animate-pulse" />
              BLR · INR
            </div>
            <div className="w-9 h-9 rounded-full bg-white border border-[#E5E7E7] text-[#222026] font-bold text-xs flex items-center justify-center">
              VQ
            </div>
          </div>
        </header>

        <main className="hs-content flex-1 w-full max-w-[1440px] mx-auto px-4 sm:px-7 py-6">
          <Outlet />
        </main>
      </div>
    </div>
  );
};
