import React from "react";
import { NavLink, Outlet } from "react-router-dom";
import { BarChart3, BellRing, Home, Layers, Navigation, Zap } from "lucide-react";

const navItems = [
  { to: "/", label: "Platform Home", icon: Home, end: true },
  { to: "/batching", label: "Order Batching", icon: Layers, end: false },
  { to: "/predictions", label: "Needs & Demand Dashboard", icon: BarChart3, end: true },
  { to: "/predictions/reminders", label: "Customer Reminders", icon: BellRing, end: false },
  { to: "/operations", label: "Delivery Recovery", icon: Navigation, end: false },
];

export const Layout: React.FC = () => {
  return (
    <div className="min-h-screen flex flex-col bg-slate-50 text-slate-900">
      <header className="sticky top-0 z-30 bg-white border-b border-slate-200 shadow-xs">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-xl bg-indigo-600 text-white flex items-center justify-center shadow-xs">
              <Zap className="w-5 h-5" />
            </div>
            <div>
              <div className="font-bold text-slate-900 tracking-tight leading-tight">
                HyperSpeed Quick Commerce
              </div>
              <div className="text-xs text-slate-500">
                CODERED&apos;26 · Features 01, 02 &amp; 04 Operations Platform
              </div>
            </div>
          </div>

          <nav className="flex items-center gap-1 sm:gap-2" aria-label="Primary navigation">
            {navItems.map(({ to, label, icon: Icon, end }) => (
              <NavLink
                key={to}
                to={to}
                end={end}
                className={({ isActive }) =>
                  `inline-flex items-center gap-2 px-3 py-2 rounded-lg text-sm font-medium transition-colors ${
                    isActive
                      ? "bg-indigo-50 text-indigo-700 border border-indigo-200"
                      : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                  }`
                }
              >
                <Icon className="w-4 h-4 shrink-0" />
                <span className="hidden md:inline">{label}</span>
              </NavLink>
            ))}
          </nav>
        </div>
      </header>

      <main className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-6">
        <Outlet />
      </main>
    </div>
  );
};
