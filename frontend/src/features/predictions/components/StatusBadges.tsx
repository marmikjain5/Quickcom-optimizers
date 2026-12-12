import React from "react";

export const ConfidenceBadge: React.FC<{ label: string; score: number }> = ({ label, score }) => {
  const styles: Record<string, string> = {
    high: "bg-emerald-50 text-emerald-700 border-emerald-200",
    medium: "bg-amber-50 text-amber-700 border-amber-200",
    low: "bg-rose-50 text-rose-700 border-rose-200",
  };
  return (
    <span
      className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-medium border ${
        styles[label] || styles.low
      }`}
    >
      <span className="capitalize">{label}</span>
      <span className="opacity-75">({Math.round(score * 100)}%)</span>
    </span>
  );
};

export const RiskBadge: React.FC<{ risk: "ok" | "watch" | "critical" }> = ({ risk }) => {
  const styles: Record<string, string> = {
    ok: "bg-emerald-50 text-emerald-700 border-emerald-200",
    watch: "bg-amber-50 text-amber-700 border-amber-200",
    critical: "bg-rose-50 text-rose-700 border-rose-200",
  };
  return (
    <span
      className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold uppercase tracking-wide border ${
        styles[risk] || styles.ok
      }`}
    >
      {risk}
    </span>
  );
};

export const AvailabilityBadge: React.FC<{
  status: "in_stock" | "low_stock" | "out_of_stock";
  units: number;
}> = ({ status, units }) => {
  const config: Record<string, { label: string; cls: string }> = {
    in_stock: {
      label: `In Stock (${units})`,
      cls: "bg-emerald-50 text-emerald-700 border-emerald-200",
    },
    low_stock: {
      label: `Low Stock (${units})`,
      cls: "bg-amber-50 text-amber-700 border-amber-200",
    },
    out_of_stock: {
      label: "Out of Stock",
      cls: "bg-rose-50 text-rose-700 border-rose-200",
    },
  };
  const item = config[status] || config.out_of_stock;
  return (
    <span className={`inline-flex items-center px-2 py-0.5 rounded-md text-xs font-medium border ${item.cls}`}>
      {item.label}
    </span>
  );
};

export const PredictionStatusBadge: React.FC<{ status: string }> = ({ status }) => {
  const styles: Record<string, string> = {
    active: "bg-indigo-50 text-indigo-700 border-indigo-200",
    lapsed: "bg-slate-100 text-slate-600 border-slate-300",
    insufficient_data: "bg-orange-50 text-orange-700 border-orange-200",
  };
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded-md text-xs font-medium border ${
        styles[status] || styles.active
      }`}
    >
      {status.replace("_", " ")}
    </span>
  );
};

export const SectionStateWrapper: React.FC<{
  loading: boolean;
  error: string | null;
  empty: boolean;
  emptyText?: string;
  onRetry?: () => void;
  children: React.ReactNode;
}> = ({ loading, error, empty, emptyText = "No records match the selected filters.", onRetry, children }) => {
  if (loading) {
    return (
      <div className="py-10 flex items-center justify-center text-sm text-slate-500">
        <div className="w-5 h-5 border-2 border-indigo-600 border-t-transparent rounded-full animate-spin mr-2" />
        Loading data from API...
      </div>
    );
  }
  if (error) {
    return (
      <div className="p-4 rounded-lg bg-rose-50 border border-rose-200 text-rose-800 text-sm flex items-center justify-between gap-4">
        <span>{error}</span>
        {onRetry && (
          <button
            type="button"
            onClick={onRetry}
            className="px-3 py-1.5 rounded-md bg-rose-600 text-white text-xs font-medium hover:bg-rose-700"
          >
            Retry
          </button>
        )}
      </div>
    );
  }
  if (empty) {
    return (
      <div className="py-10 text-center text-sm text-slate-500 bg-slate-50 rounded-lg border border-dashed border-slate-200">
        {emptyText}
      </div>
    );
  }
  return <>{children}</>;
};
