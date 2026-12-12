import React from "react";
import { NavLink, Outlet } from "react-router-dom";
import { BarChart3, BellRing, Home, Layers, Navigation, Camera, MapPinned } from "lucide-react";

const navItems = [
  { to: "/", label: "Home", icon: Home, end: true },
  { to: "/batching", label: "Batching", icon: Layers, end: false },
  { to: "/predictions", label: "Forecasts", icon: BarChart3, end: true },
  { to: "/predictions/reminders", label: "Reminders", icon: BellRing, end: false },
  { to: "/operations", label: "Delivery", icon: Navigation, end: false },
  { to: "/photo-verification", label: "Photos", icon: Camera, end: false },
  { to: "/address-intelligence", label: "Addresses", icon: MapPinned, end: false },
];

export const Layout: React.FC = () => {
  return (
    <div className="min-h-screen flex flex-col bg-[#F7F8FA] text-[#1A1A1A]">
      <header className="sticky top-0 z-30 bg-white border-b border-slate-200 border-t-4 border-t-[#F8CB46] shadow-xs">
        <div className="max-w-[1440px] mx-auto px-4 sm:px-6 h-16 flex items-center justify-between gap-3">
          <div className="shrink-0">
            <div className="font-extrabold text-[#1A1A1A] tracking-tight leading-tight text-base whitespace-nowrap">
              Quickcom <span className="text-[#6D28D9]">optimized</span>
            </div>
            <div className="text-[11px] text-slate-500 font-medium whitespace-nowrap">
              CODERED&apos;26 · Quick Commerce Platform
            </div>
          </div>

          <nav className="flex flex-nowrap items-center justify-end gap-1" aria-label="Primary navigation">
            {navItems.map(({ to, label, icon: Icon, end }) => (
              <NavLink
                key={to}
                to={to}
                end={end}
                className={({ isActive }) =>
                  `inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-semibold whitespace-nowrap transition-colors border ${
                    isActive
                      ? "bg-[#F8CB46] text-[#1A1A1A] border-[#EAB308] shadow-xs"
                      : "text-slate-600 border-transparent hover:bg-[#F3E8FF] hover:text-[#6D28D9]"
                  }`
                }
              >
                <Icon className="w-3.5 h-3.5 shrink-0" />
                <span className="hidden lg:inline">{label}</span>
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
