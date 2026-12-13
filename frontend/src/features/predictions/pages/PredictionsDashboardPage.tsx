import React, { useCallback, useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  RefreshCw,
  RotateCcw,
  Sparkles,
  TrendingUp,
  AlertTriangle,
  PackageCheck,
  Play,
  Gauge,
} from "lucide-react";
import { predictionsApi } from "../api";
import type {
  DashboardOptionsResponse,
  DashboardOverviewResponse,
  PredictionItem,
  ProductPatternResponse,
  ScenarioRunResponse,
} from "../types";
import {
  ConfidenceBadge,
  PredictionStatusBadge,
  RiskBadge,
  SectionStateWrapper,
} from "../components/StatusBadges";

const CONFIDENCE_COLORS: Record<string, string> = {
  high: "#10B981",
  medium: "#F59E0B",
  low: "#F43F5E",
};

export const PredictionsDashboardPage: React.FC = () => {
  const [options, setOptions] = useState<DashboardOptionsResponse | null>(null);
  const [darkStoreId, setDarkStoreId] = useState<number | "">("");
  const [customerId, setCustomerId] = useState<number | "">("");
  const [category, setCategory] = useState<string>("");
  const [sku, setSku] = useState<string>("");
  const [period, setPeriod] = useState<"24h" | "48h" | "7d">("24h");

  const [overview, setOverview] = useState<DashboardOverviewResponse | null>(null);
  const [upcoming, setUpcoming] = useState<PredictionItem[]>([]);
  const [customerInsights, setCustomerInsights] = useState<PredictionItem[]>([]);
  const [selectedProductPattern, setSelectedProductPattern] = useState<ProductPatternResponse | null>(null);

  const [loadingOverview, setLoadingOverview] = useState(true);
  const [loadingUpcoming, setLoadingUpcoming] = useState(true);
  const [loadingCustomer, setLoadingCustomer] = useState(true);
  const [errorOverview, setErrorOverview] = useState<string | null>(null);
  const [errorUpcoming, setErrorUpcoming] = useState<string | null>(null);
  const [errorCustomer, setErrorCustomer] = useState<string | null>(null);

  const [actionMsg, setActionMsg] = useState<string | null>(null);
  const [generatingPreds, setGeneratingPreds] = useState(false);
  const [generatingForecasts, setGeneratingForecasts] = useState(false);

  const [simData, setSimData] = useState<ScenarioRunResponse | null>(null);
  const [simScenario, setSimScenario] = useState<
    "all" | "normal" | "demand_surge" | "disruption" | "surge_and_disruption"
  >("all");
  const [simSeed, setSimSeed] = useState<number>(100);
  const [simNumSeeds, setSimNumSeeds] = useState<number>(10);
  const [loadingSim, setLoadingSim] = useState(true);
  const [errorSim, setErrorSim] = useState<string | null>(null);

  const horizonHours: 24 | 48 = period === "48h" ? 48 : 24;
  const horizonDays = period === "24h" ? 1 : period === "48h" ? 2 : 7;

  // Load filter options once
  useEffect(() => {
    predictionsApi
      .getOptions()
      .then((opts) => {
        setOptions(opts);
        if (opts.customers.length > 0 && customerId === "") {
          setCustomerId(opts.customers[0].id);
        }
      })
      .catch((err) => setErrorOverview(err.message || "Failed to load filter options"));
  }, []);

  const loadOverview = useCallback(async () => {
    setLoadingOverview(true);
    setErrorOverview(null);
    try {
      const data = await predictionsApi.getDashboardOverview({
        customer_id: customerId === "" ? undefined : customerId,
        dark_store_id: darkStoreId === "" ? undefined : darkStoreId,
        category: category || undefined,
        sku: sku || undefined,
        horizon_hours: horizonHours,
        horizon_days: horizonDays,
      });
      setOverview(data);
    } catch (err: unknown) {
      setErrorOverview(err instanceof Error ? err.message : "Failed to load overview");
    } finally {
      setLoadingOverview(false);
    }
  }, [customerId, darkStoreId, category, sku, horizonHours, horizonDays]);

  const loadUpcoming = useCallback(async () => {
    setLoadingUpcoming(true);
    setErrorUpcoming(null);
    try {
      const res = await predictionsApi.getUpcomingPredictions({
        dark_store_id: darkStoreId === "" ? undefined : darkStoreId,
        category: category || undefined,
        sku: sku || undefined,
        customer_id: customerId === "" ? undefined : customerId,
        horizon_days: horizonDays,
        limit: 40,
      });
      setUpcoming(res.items);
    } catch (err: unknown) {
      setErrorUpcoming(err instanceof Error ? err.message : "Failed to load upcoming predictions");
    } finally {
      setLoadingUpcoming(false);
    }
  }, [darkStoreId, category, sku, customerId, horizonDays]);

  const loadCustomerInsights = useCallback(async () => {
    if (customerId === "") {
      setCustomerInsights([]);
      setLoadingCustomer(false);
      return;
    }
    setLoadingCustomer(true);
    setErrorCustomer(null);
    try {
      const res = await predictionsApi.getCustomerPredictions(Number(customerId), {
        category: category || undefined,
        sku: sku || undefined,
        limit: 25,
      });
      setCustomerInsights(res.items);
    } catch (err: unknown) {
      setErrorCustomer(err instanceof Error ? err.message : "Failed to load customer insights");
    } finally {
      setLoadingCustomer(false);
    }
  }, [customerId, category, sku]);

  useEffect(() => {
    loadOverview();
  }, [loadOverview]);

  useEffect(() => {
    loadUpcoming();
  }, [loadUpcoming]);

  useEffect(() => {
    loadCustomerInsights();
  }, [loadCustomerInsights]);

  const loadLatestSim = useCallback(async () => {
    setLoadingSim(true);
    setErrorSim(null);
    try {
      const res = await predictionsApi.getLatestScenarios();
      setSimData(res);
    } catch (err: unknown) {
      setErrorSim(err instanceof Error ? err.message : "Failed to load simulator results");
    } finally {
      setLoadingSim(false);
    }
  }, []);

  useEffect(() => {
    loadLatestSim();
  }, [loadLatestSim]);

  const handleRunSimulation = async () => {
    setLoadingSim(true);
    setErrorSim(null);
    try {
      const res = await predictionsApi.runScenarios({
        seed: simSeed,
        num_seeds: simNumSeeds,
        scenario: simScenario,
      });
      setSimData(res);
    } catch (err: unknown) {
      setErrorSim(err instanceof Error ? err.message : "Failed to run simulation");
    } finally {
      setLoadingSim(false);
    }
  };

  const handleInspectProduct = async (productId: number) => {
    try {
      const pattern = await predictionsApi.getProductPattern(productId);
      setSelectedProductPattern(pattern);
    } catch {
      // ignore
    }
  };

  const handleGeneratePredictions = async () => {
    setGeneratingPreds(true);
    setActionMsg(null);
    try {
      const res = await predictionsApi.generatePredictions();
      setActionMsg(
        `Generated ${res.total_predictions} predictions (${res.created} created, ${res.updated} updated) in ${res.duration_ms} ms.`
      );
      await Promise.all([loadOverview(), loadUpcoming(), loadCustomerInsights()]);
    } catch (err: unknown) {
      setActionMsg(err instanceof Error ? err.message : "Failed to generate predictions");
    } finally {
      setGeneratingPreds(false);
    }
  };

  const handleGenerateForecasts = async () => {
    setGeneratingForecasts(true);
    setActionMsg(null);
    try {
      const res = await predictionsApi.generateForecasts(
        darkStoreId === "" ? undefined : Number(darkStoreId)
      );
      setActionMsg(
        `Generated ${res.total_forecasts} store-SKU forecasts (${res.critical_count} critical, ${res.watch_count} watch) in ${res.duration_ms} ms.`
      );
      await loadOverview();
    } catch (err: unknown) {
      setActionMsg(err instanceof Error ? err.message : "Failed to generate forecasts");
    } finally {
      setGeneratingForecasts(false);
    }
  };

  const handleResetFilters = () => {
    setDarkStoreId("");
    setCategory("");
    setSku("");
    setPeriod("24h");
    if (options && options.customers.length > 0) {
      setCustomerId(options.customers[0].id);
    } else {
      setCustomerId("");
    }
  };

  const filteredProducts =
    options?.products.filter((p) => !category || p.category === category) || [];

  const filteredCustomers =
    options?.customers.filter(
      (c) => darkStoreId === "" || c.primary_dark_store_id === Number(darkStoreId)
    ) || [];

  const demandChartData = (overview?.demand_vs_stock || []).slice(0, 10).map((item) => ({
    name: item.sku,
    fullName: item.product_name,
    predictedDemand: item.predicted_demand,
    availableStock: Math.max(0, item.available_stock - item.reserved_stock),
    shortage: item.projected_shortage,
  }));

  return (
    <div className="space-y-6">
      {/* Header & Generate Actions */}
      <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
        <div>
          <p className="text-xs font-bold uppercase tracking-wider text-[#6D28D9]">
            Feature 02 · Needs &amp; Demand Intelligence
          </p>
          <h1 className="text-2xl font-extrabold text-[#1A1A1A] tracking-tight mt-0.5">
            Customer Needs &amp; Dark Store Demand Dashboard
          </h1>
          <p className="text-sm text-slate-600">
            Live repeat-purchase rhythm predictions, confidence distributions, and dark-store
            replenishment recommendations.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={handleGeneratePredictions}
            disabled={generatingPreds}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-[#F8CB46] text-[#1A1A1A] text-sm font-bold hover:bg-[#EAB308] disabled:opacity-60 transition-colors shadow-xs"
          >
            <Sparkles className={`w-4 h-4 ${generatingPreds ? "animate-spin" : ""}`} />
            {generatingPreds ? "Generating..." : "Generate Predictions"}
          </button>
          <button
            type="button"
            onClick={handleGenerateForecasts}
            disabled={generatingForecasts}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-[#6D28D9] text-white text-sm font-semibold hover:bg-[#5B21B6] disabled:opacity-60 transition-colors shadow-xs"
          >
            <RefreshCw className={`w-4 h-4 ${generatingForecasts ? "animate-spin" : ""}`} />
            {generatingForecasts ? "Forecasting..." : "Generate Forecasts"}
          </button>
        </div>
      </div>

      {actionMsg && (
        <div className="px-4 py-3 rounded-xl bg-[#F3E8FF] border border-[#DDD6FE] text-[#4C1D95] text-sm font-medium">
          {actionMsg}
        </div>
      )}

      {/* Filter Bar */}
      <section className="bg-white rounded-2xl border border-slate-200 p-4 shadow-xs">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-3 items-end">
          <div>
            <label htmlFor="filter-store" className="block text-xs font-semibold text-slate-600 mb-1">
              Dark Store
            </label>
            <select
              id="filter-store"
              value={darkStoreId}
              onChange={(e) => {
                const val = e.target.value ? Number(e.target.value) : "";
                setDarkStoreId(val);
              }}
              className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
            >
              <option value="">All Dark Stores</option>
              {options?.dark_stores.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.code} — {s.name}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="filter-customer" className="block text-xs font-semibold text-slate-600 mb-1">
              Customer
            </label>
            <select
              id="filter-customer"
              value={customerId}
              onChange={(e) => setCustomerId(e.target.value ? Number(e.target.value) : "")}
              className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
            >
              <option value="">All Customers</option>
              {filteredCustomers.map((c) => (
                <option key={c.id} value={c.id}>
                  #{c.id} {c.name}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="filter-category" className="block text-xs font-semibold text-slate-600 mb-1">
              Category
            </label>
            <select
              id="filter-category"
              value={category}
              onChange={(e) => {
                setCategory(e.target.value);
                setSku("");
              }}
              className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
            >
              <option value="">All Categories</option>
              {options?.categories.map((cat) => (
                <option key={cat} value={cat}>
                  {cat.replace("_", " ")}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="filter-sku" className="block text-xs font-semibold text-slate-600 mb-1">
              SKU
            </label>
            <select
              id="filter-sku"
              value={sku}
              onChange={(e) => setSku(e.target.value)}
              className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
            >
              <option value="">All SKUs</option>
              {filteredProducts.map((p) => (
                <option key={p.id} value={p.sku}>
                  {p.sku} — {p.name}
                </option>
              ))}
            </select>
          </div>

          <div>
            <span className="block text-xs font-semibold text-slate-600 mb-1">Prediction Period</span>
            <div className="inline-flex rounded-lg border border-slate-300 bg-slate-100 p-0.5 w-full">
              {(["24h", "48h", "7d"] as const).map((p) => (
                <button
                  key={p}
                  type="button"
                  onClick={() => setPeriod(p)}
                  className={`flex-1 py-1.5 text-xs font-semibold rounded-md transition-colors ${
                    period === p
                      ? "bg-[#F8CB46] text-[#1A1A1A] shadow-xs"
                      : "text-slate-600 hover:text-slate-900"
                  }`}
                >
                  {p}
                </button>
              ))}
            </div>
          </div>

          <div>
            <button
              type="button"
              onClick={handleResetFilters}
              className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg border border-slate-300 bg-white text-sm font-medium text-slate-700 hover:bg-slate-50"
            >
              <RotateCcw className="w-4 h-4" />
              Reset Filters
            </button>
          </div>
        </div>
      </section>

      {/* KPI Row */}
      {overview && (
        <section className="grid grid-cols-2 lg:grid-cols-4 gap-4">
          <div className="bg-white rounded-xl border border-slate-200 p-4">
            <div className="text-xs font-medium text-slate-500">Active Predictions</div>
            <div className="text-2xl font-bold text-slate-900 mt-1">
              {overview.kpis.active_predictions}
            </div>
            <div className="text-xs text-slate-500 mt-0.5">
              {overview.kpis.lapsed_predictions} lapsed suppressed
            </div>
          </div>
          <div className="bg-white rounded-xl border border-slate-200 p-4">
            <div className="text-xs font-medium text-slate-500">Upcoming ({period})</div>
            <div className="text-2xl font-bold text-[#6D28D9] mt-1">
              {overview.kpis.upcoming_in_horizon}
            </div>
            <div className="text-xs text-slate-500 mt-0.5">
              Avg confidence {Math.round(Number(overview.kpis.avg_confidence) * 100)}%
            </div>
          </div>
          <div className="bg-white rounded-xl border border-slate-200 p-4">
            <div className="text-xs font-medium text-slate-500">
              At-Risk SKUs ({horizonHours}h)
            </div>
            <div className="text-2xl font-bold text-rose-600 mt-1">
              {overview.kpis.critical_skus} Critical
            </div>
            <div className="text-xs text-amber-600 font-medium mt-0.5">
              {overview.kpis.watch_skus} Watch (inside safety stock)
            </div>
          </div>
          <div className="bg-white rounded-xl border border-slate-200 p-4">
            <div className="text-xs font-medium text-slate-500">
              Recommended Replenishment
            </div>
            <div className="text-2xl font-bold text-[#6D28D9] mt-1">
              {overview.kpis.total_recommended_units} units
            </div>
            <div className="text-xs text-slate-500 mt-0.5">Advisory only (no auto-PO)</div>
          </div>
        </section>
      )}

      {/* Section 1: Customer Purchase Insights */}
      <section className="bg-white rounded-2xl border border-slate-200 p-5 shadow-xs space-y-4">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-lg font-bold text-slate-900">1. Customer Purchase Insights</h2>
            <p className="text-xs text-slate-500">
              Recurring SKUs, learned intervals, and status for the selected customer.
            </p>
          </div>
          {customerId !== "" && (
            <span className="text-xs font-semibold px-2.5 py-1 rounded-lg bg-slate-100 text-slate-700">
              Customer #{customerId}
            </span>
          )}
        </div>
        <SectionStateWrapper
          loading={loadingCustomer}
          error={errorCustomer}
          empty={customerInsights.length === 0}
          emptyText="Select a customer above to inspect their recurring purchase patterns."
          onRetry={loadCustomerInsights}
        >
          <div className="overflow-x-auto">
            <table className="w-full text-sm text-left border-collapse">
              <thead>
                <tr className="border-b border-slate-200 text-xs uppercase text-slate-500">
                  <th className="py-2 pr-4">Product</th>
                  <th className="py-2 pr-4">Category</th>
                  <th className="py-2 pr-4">Count</th>
                  <th className="py-2 pr-4">Avg Interval</th>
                  <th className="py-2 pr-4">Last Purchase</th>
                  <th className="py-2 pr-4">Predicted Next</th>
                  <th className="py-2 pr-4">Qty</th>
                  <th className="py-2 pr-4">Confidence</th>
                  <th className="py-2 pr-4">Status</th>
                  <th className="py-2">Explanation</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {customerInsights.map((item) => (
                  <tr key={item.prediction_id} className="hover:bg-slate-50">
                    <td className="py-2.5 pr-4 font-medium text-slate-900">
                      <button
                        type="button"
                        onClick={() => handleInspectProduct(item.product_id)}
                        className="text-left hover:text-[#6D28D9] underline decoration-dotted"
                      >
                        {item.product_name}
                      </button>
                      <div className="text-xs text-slate-400">{item.sku}</div>
                    </td>
                    <td className="py-2.5 pr-4 capitalize text-slate-600">
                      {item.category.replace("_", " ")}
                    </td>
                    <td className="py-2.5 pr-4">{item.purchase_count}</td>
                    <td className="py-2.5 pr-4">
                      {item.average_interval_days}d (±{item.interval_std_days}d)
                    </td>
                    <td className="py-2.5 pr-4 text-slate-600">{item.last_purchase_date || "—"}</td>
                    <td className="py-2.5 pr-4 font-medium text-[#6D28D9]">
                      {item.predicted_next_purchase}
                    </td>
                    <td className="py-2.5 pr-4">{item.predicted_quantity}</td>
                    <td className="py-2.5 pr-4">
                      <ConfidenceBadge label={item.confidence_label} score={item.confidence_score} />
                    </td>
                    <td className="py-2.5 pr-4">
                      <PredictionStatusBadge status={item.status} />
                    </td>
                    <td className="py-2.5 text-xs text-slate-600 max-w-xs">{item.explanation}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </SectionStateWrapper>
      </section>

      {/* Product Pattern Drilldown Card (when clicked) */}
      {selectedProductPattern && (
        <section className="bg-[#F3E8FF]/70 rounded-2xl border border-[#DDD6FE] p-5 space-y-3">
          <div className="flex items-center justify-between">
            <div>
              <h3 className="font-bold text-[#4C1D95]">
                SKU Pattern Drilldown: {selectedProductPattern.name} ({selectedProductPattern.sku})
              </h3>
              <p className="text-xs text-[#5B21B6]">
                Buyers: {selectedProductPattern.buyer_count} ({selectedProductPattern.active_buyer_count} active,{" "}
                {selectedProductPattern.lapsed_buyer_count} lapsed) · Mean Interval:{" "}
                {selectedProductPattern.mean_interval_days}d · Seasonal Index: x
                {selectedProductPattern.seasonal_index}
              </p>
            </div>
            <button
              type="button"
              onClick={() => setSelectedProductPattern(null)}
              className="text-xs font-semibold text-[#6D28D9] hover:underline"
            >
              Close
            </button>
          </div>
          <div className="flex flex-wrap gap-2">
            {selectedProductPattern.interval_distribution.map((b) => (
              <div
                key={b.bucket}
                className="px-3 py-1.5 rounded-lg bg-white border border-[#DDD6FE] text-xs"
              >
                <span className="font-semibold text-slate-700">{b.bucket}:</span>{" "}
                <span className="text-[#6D28D9] font-bold">{b.count}</span> buyers
              </div>
            ))}
          </div>
        </section>
      )}

      {/* Section 2: Upcoming Predicted Purchases */}
      <section className="bg-white rounded-2xl border border-slate-200 p-5 shadow-xs space-y-4">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-lg font-bold text-slate-900">
              2. Upcoming Predicted Purchases ({period})
            </h2>
            <p className="text-xs text-slate-500">
              Sorted by predicted next purchase date across active customer-SKU pairs.
            </p>
          </div>
          <span className="text-xs font-semibold text-slate-500">{upcoming.length} shown</span>
        </div>
        <SectionStateWrapper
          loading={loadingUpcoming}
          error={errorUpcoming}
          empty={upcoming.length === 0}
          emptyText="No upcoming purchases predicted in this horizon for the active filters."
          onRetry={loadUpcoming}
        >
          <div className="overflow-x-auto max-h-80 overflow-y-auto">
            <table className="w-full text-sm text-left border-collapse">
              <thead className="sticky top-0 bg-white">
                <tr className="border-b border-slate-200 text-xs uppercase text-slate-500">
                  <th className="py-2 pr-4">Predicted Date</th>
                  <th className="py-2 pr-4">Customer</th>
                  <th className="py-2 pr-4">Store</th>
                  <th className="py-2 pr-4">Product</th>
                  <th className="py-2 pr-4">Qty</th>
                  <th className="py-2 pr-4">P(24h) / P(48h)</th>
                  <th className="py-2 pr-4">Confidence</th>
                  <th className="py-2">Window</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {upcoming.map((item) => (
                  <tr key={item.prediction_id} className="hover:bg-slate-50">
                    <td className="py-2 pr-4 font-semibold text-[#6D28D9]">
                      {item.predicted_next_purchase}
                    </td>
                    <td className="py-2 pr-4">{item.customer_name}</td>
                    <td className="py-2 pr-4 text-xs font-mono text-slate-600">
                      {item.dark_store_code}
                    </td>
                    <td className="py-2 pr-4">
                      <div className="font-medium text-slate-900">{item.product_name}</div>
                      <div className="text-xs text-slate-400">{item.sku}</div>
                    </td>
                    <td className="py-2 pr-4">{item.predicted_quantity}</td>
                    <td className="py-2 pr-4 text-xs text-slate-700">
                      {Math.round(item.prob_24h * 100)}% / {Math.round(item.prob_48h * 100)}%
                    </td>
                    <td className="py-2 pr-4">
                      <ConfidenceBadge label={item.confidence_label} score={item.confidence_score} />
                    </td>
                    <td className="py-2 text-xs text-slate-500">
                      {item.window_start_date} to {item.window_end_date}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </SectionStateWrapper>
      </section>

      {/* Sections 3 & 4: Charts */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <section className="lg:col-span-2 bg-white rounded-2xl border border-slate-200 p-5 shadow-xs space-y-3">
          <div className="flex items-center gap-2">
            <TrendingUp className="w-5 h-5 text-[#6D28D9]" />
            <div>
              <h2 className="text-lg font-bold text-slate-900">3. Product Purchase Frequency</h2>
              <p className="text-xs text-slate-500">
                Average monthly purchase frequency (orders per 30 days) by category.
              </p>
            </div>
          </div>
          <SectionStateWrapper
            loading={loadingOverview}
            error={errorOverview}
            empty={!overview || overview.product_frequency_distribution.length === 0}
            onRetry={loadOverview}
          >
            <div className="h-72 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={overview?.product_frequency_distribution || []}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                  <XAxis dataKey="category" tick={{ fontSize: 11 }} />
                  <YAxis tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Legend />
                  <Bar
                    dataKey="avg_freq_per_30d"
                    name="Purchases / 30d"
                    fill="#6D28D9"
                    radius={[6, 6, 0, 0]}
                  />
                  <Bar
                    dataKey="avg_interval_days"
                    name="Avg Interval (days)"
                    fill="#94A3B8"
                    radius={[6, 6, 0, 0]}
                  />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </SectionStateWrapper>
        </section>

        <section className="bg-white rounded-2xl border border-slate-200 p-5 shadow-xs space-y-3">
          <div>
            <h2 className="text-lg font-bold text-slate-900">4. Prediction Confidence</h2>
            <p className="text-xs text-slate-500">Distribution of High / Medium / Low confidence.</p>
          </div>
          <SectionStateWrapper
            loading={loadingOverview}
            error={errorOverview}
            empty={!overview || overview.confidence_distribution.every((c) => c.count === 0)}
            onRetry={loadOverview}
          >
            <div className="h-72 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={overview?.confidence_distribution || []}
                    dataKey="count"
                    nameKey="label"
                    cx="50%"
                    cy="48%"
                    innerRadius={50}
                    outerRadius={85}
                    paddingAngle={4}
                    label={({ name, value }) => `${name}: ${value}`}
                  >
                    {(overview?.confidence_distribution || []).map((entry) => (
                      <Cell
                        key={entry.label}
                        fill={CONFIDENCE_COLORS[entry.label] || "#64748B"}
                      />
                    ))}
                  </Pie>
                  <Tooltip />
                  <Legend />
                </PieChart>
              </ResponsiveContainer>
            </div>
          </SectionStateWrapper>
        </section>
      </div>

      {/* Section 5: Dark Store Demand Forecast */}
      <section className="bg-white rounded-2xl border border-slate-200 p-5 shadow-xs space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
          <div>
            <h2 className="text-lg font-bold text-slate-900">
              5. Dark Store Demand Forecast ({horizonHours}h Horizon)
            </h2>
            <p className="text-xs text-slate-500">
              Aggregated predicted SKU demand vs current net available stock (on_hand - reserved).
            </p>
          </div>
          <div className="inline-flex rounded-lg border border-slate-200 bg-slate-100 p-0.5">
            {([24, 48] as const).map((h) => (
              <button
                key={h}
                type="button"
                onClick={() => setPeriod(h === 24 ? "24h" : "48h")}
                className={`px-3 py-1 text-xs font-semibold rounded-md ${
                  horizonHours === h ? "bg-[#F8CB46] text-[#1A1A1A] shadow-xs" : "text-slate-600"
                }`}
              >
                {h}h Window
              </button>
            ))}
          </div>
        </div>
        <SectionStateWrapper
          loading={loadingOverview}
          error={errorOverview}
          empty={demandChartData.length === 0}
          onRetry={loadOverview}
        >
          <div className="h-72 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={demandChartData}>
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                <XAxis dataKey="name" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip />
                <Legend />
                <Bar
                  dataKey="predictedDemand"
                  name="Predicted Demand"
                  fill="#6D28D9"
                  radius={[6, 6, 0, 0]}
                />
                <Bar
                  dataKey="availableStock"
                  name="Available Stock"
                  fill="#F8CB46"
                  radius={[6, 6, 0, 0]}
                />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </SectionStateWrapper>
      </section>

      {/* Section 6: Low Stock Predictions */}
      <section className="bg-white rounded-2xl border border-slate-200 p-5 shadow-xs space-y-4">
        <div className="flex items-center gap-2">
          <AlertTriangle className="w-5 h-5 text-rose-600" />
          <div>
            <h2 className="text-lg font-bold text-slate-900">
              6. Low Stock Predictions ({horizonHours}h)
            </h2>
            <p className="text-xs text-slate-500">
              SKUs at Critical (shortfall) or Watch (inside safety stock) risk levels.
            </p>
          </div>
        </div>
        <SectionStateWrapper
          loading={loadingOverview}
          error={errorOverview}
          empty={!overview || overview.low_stock_predictions.length === 0}
          emptyText="All store SKUs are currently at OK stock levels for this horizon."
          onRetry={loadOverview}
        >
          <div className="overflow-x-auto max-h-80 overflow-y-auto">
            <table className="w-full text-sm text-left border-collapse">
              <thead className="sticky top-0 bg-white">
                <tr className="border-b border-slate-200 text-xs uppercase text-slate-500">
                  <th className="py-2 pr-4">Store</th>
                  <th className="py-2 pr-4">SKU / Product</th>
                  <th className="py-2 pr-4">Predicted Demand</th>
                  <th className="py-2 pr-4">On Hand</th>
                  <th className="py-2 pr-4">Reserved</th>
                  <th className="py-2 pr-4">Incoming</th>
                  <th className="py-2 pr-4">Safety</th>
                  <th className="py-2 pr-4">Shortage</th>
                  <th className="py-2">Risk</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {(overview?.low_stock_predictions || []).map((row) => (
                  <tr
                    key={row.forecast_id}
                    className={
                      row.risk_level === "critical" ? "bg-rose-50/40" : "bg-amber-50/30"
                    }
                  >
                    <td className="py-2 pr-4 font-mono text-xs">{row.dark_store_code}</td>
                    <td className="py-2 pr-4">
                      <div className="font-medium text-slate-900">{row.product_name}</div>
                      <div className="text-xs text-slate-400">{row.sku}</div>
                    </td>
                    <td className="py-2 pr-4 font-medium">
                      {row.predicted_demand}{" "}
                      <span className="text-xs text-slate-400">
                        ({row.demand_lower}–{row.demand_upper})
                      </span>
                    </td>
                    <td className="py-2 pr-4">{row.available_stock}</td>
                    <td className="py-2 pr-4">{row.reserved_stock}</td>
                    <td className="py-2 pr-4">{row.incoming_stock}</td>
                    <td className="py-2 pr-4">{row.safety_stock}</td>
                    <td className="py-2 pr-4 font-bold text-rose-700">{row.projected_shortage}</td>
                    <td className="py-2">
                      <RiskBadge risk={row.risk_level} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </SectionStateWrapper>
      </section>

      {/* Section 7: Recommended Replenishment */}
      <section className="bg-white rounded-2xl border border-slate-200 p-5 shadow-xs space-y-4">
        <div className="flex items-center gap-2">
          <PackageCheck className="w-5 h-5 text-[#6D28D9]" />
          <div>
            <h2 className="text-lg font-bold text-slate-900">
              7. Recommended Replenishment ({horizonHours}h)
            </h2>
            <p className="text-xs text-slate-500">
              Pack-rounded replenishment advisories (status: recommended; never creates supplier POs
              or alters stock).
            </p>
          </div>
        </div>
        <SectionStateWrapper
          loading={loadingOverview}
          error={errorOverview}
          empty={!overview || overview.recommended_replenishments.length === 0}
          emptyText="No replenishment needed for the selected filters."
          onRetry={loadOverview}
        >
          <div className="overflow-x-auto max-h-80 overflow-y-auto">
            <table className="w-full text-sm text-left border-collapse">
              <thead className="sticky top-0 bg-white">
                <tr className="border-b border-slate-200 text-xs uppercase text-slate-500">
                  <th className="py-2 pr-4">Store</th>
                  <th className="py-2 pr-4">Product</th>
                  <th className="py-2 pr-4">Recommended Qty</th>
                  <th className="py-2 pr-4">Pack Size</th>
                  <th className="py-2 pr-4">Status</th>
                  <th className="py-2 pr-4">Risk</th>
                  <th className="py-2">Reason Breakdown</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {(overview?.recommended_replenishments || []).map((row) => (
                  <tr key={row.forecast_id} className="hover:bg-slate-50">
                    <td className="py-2 pr-4 font-mono text-xs">{row.dark_store_code}</td>
                    <td className="py-2 pr-4">
                      <div className="font-medium text-slate-900">{row.product_name}</div>
                      <div className="text-xs text-slate-400">{row.sku}</div>
                    </td>
                    <td className="py-2 pr-4 font-bold text-[#6D28D9]">
                      +{row.recommended_replenishment} units
                    </td>
                    <td className="py-2 pr-4 text-slate-600">{row.pack_size}</td>
                    <td className="py-2 pr-4">
                      <span className="px-2 py-0.5 rounded-md bg-slate-100 text-slate-700 text-xs font-medium">
                        {row.status}
                      </span>
                    </td>
                    <td className="py-2 pr-4">
                      <RiskBadge risk={row.risk_level} />
                    </td>
                    <td className="py-2 text-xs text-slate-600 max-w-md">{row.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </SectionStateWrapper>
      </section>

      {/* Section 8: Baseline vs Predictive City-Zone Simulator Comparison (Phase 12) */}
      <section className="bg-white rounded-2xl border border-slate-200 p-5 shadow-xs space-y-5">
        <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
          <div className="flex items-start gap-2.5">
            <Gauge className="w-5 h-5 text-[#6D28D9] mt-0.5 shrink-0" />
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-lg font-bold text-slate-900">
                  8. Baseline vs Predictive Delivery KPIs (City-Zone Simulator)
                </h2>
                <span className="px-2 py-0.5 rounded-full text-xs font-semibold bg-amber-50 text-amber-800 border border-amber-200">
                  Simulated Evidence
                </span>
              </div>
              <p className="text-xs text-slate-500 mt-0.5">
                Multi-seed causal order streams drawn from real seeded customers; fair trailing-demand ROP
                Baseline vs Feature 02 Predictive pre-positioning.
                {simData?.batch_forecast_generation_ms
                  ? ` Batch forecast gen: ${simData.batch_forecast_generation_ms} ms.`
                  : ""}
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Simulation scenario"
              value={simScenario}
              onChange={(e) =>
                setSimScenario(
                  e.target.value as
                    | "all"
                    | "normal"
                    | "demand_surge"
                    | "disruption"
                    | "surge_and_disruption"
                )
              }
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm"
            >
              <option value="all">All 4 Scenarios</option>
              <option value="normal">Normal Day</option>
              <option value="demand_surge">Demand Surge (+60% Peak)</option>
              <option value="disruption">Disruption (Lead + Riders)</option>
              <option value="surge_and_disruption">Surge + Disruption</option>
            </select>

            <input
              type="number"
              aria-label="Simulation base seed"
              min={1}
              max={999999}
              value={simSeed}
              onChange={(e) => setSimSeed(Math.max(1, Number(e.target.value) || 42))}
              className="w-20 rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm"
            />

            <select
              aria-label="Number of seeds"
              value={simNumSeeds}
              onChange={(e) => setSimNumSeeds(Number(e.target.value))}
              className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm"
            >
              <option value={10}>10 seeds</option>
              <option value={5}>5 seeds</option>
              <option value={1}>1 seed</option>
            </select>

            <button
              type="button"
              onClick={handleRunSimulation}
              disabled={loadingSim}
              className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-lg bg-[#F8CB46] text-[#1A1A1A] text-sm font-bold hover:bg-[#EAB308] disabled:opacity-60"
            >
              <Play className="w-4 h-4" />
              {loadingSim ? "Simulating..." : "Run Simulation"}
            </button>
          </div>
        </div>

        <SectionStateWrapper
          loading={loadingSim}
          error={errorSim}
          empty={!simData || simData.scenarios.length === 0}
          onRetry={loadLatestSim}
        >
          {simData && (
            <div className="space-y-5">
              <div className="h-64 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart
                    data={simData.scenarios.map((s) => ({
                      scenario: s.scenario.replace(/_/g, " "),
                      baselineSla: Number(
                        ((s.baseline_stats?.on_time_sla_rate.mean ?? 0) * 100).toFixed(1)
                      ),
                      proactiveSla: Number(
                        ((s.store_level_proactive_stats?.on_time_sla_rate.mean ?? 0) * 100).toFixed(1)
                      ),
                      predictiveSla: Number(
                        ((s.predictive_stats?.on_time_sla_rate.mean ?? 0) * 100).toFixed(1)
                      ),
                    }))}
                  >
                    <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                    <XAxis dataKey="scenario" tick={{ fontSize: 11 }} />
                    <YAxis tick={{ fontSize: 11 }} />
                    <Tooltip />
                    <Legend />
                    <Bar
                      dataKey="baselineSla"
                      name="Baseline SLA (%)"
                      fill="#94A3B8"
                      radius={[6, 6, 0, 0]}
                    />
                    <Bar
                      dataKey="proactiveSla"
                      name="Store Proactive SLA (%)"
                      fill="#F8CB46"
                      radius={[6, 6, 0, 0]}
                    />
                    <Bar
                      dataKey="predictiveSla"
                      name="Predictive SLA (%)"
                      fill="#6D28D9"
                      radius={[6, 6, 0, 0]}
                    />
                  </BarChart>
                </ResponsiveContainer>
              </div>

              <div className="overflow-x-auto">
                <table className="w-full text-sm text-left border-collapse">
                  <thead>
                    <tr className="border-b border-slate-200 text-xs uppercase text-slate-500">
                      <th className="py-2 pr-3">Scenario ({simData.num_seeds} seeds)</th>
                      <th className="py-2 pr-3">Orders / Riders</th>
                      <th className="py-2 pr-3">Baseline Deliv / SLA</th>
                      <th className="py-2 pr-3">Store Proactive Deliv / SLA</th>
                      <th className="py-2 pr-3">Predictive Deliv / SLA</th>
                      <th className="py-2 pr-3">Δ Deliv (Pred vs Base)</th>
                      <th className="py-2 pr-3">Cost/Order (Base → Proact → Pred)</th>
                      <th className="py-2 pr-3">550-Order Lookup / Full-Day Sim Loop</th>
                      <th className="py-2">PS Target</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {simData.scenarios.map((sc) => (
                      <tr key={sc.scenario} className="hover:bg-slate-50">
                        <td className="py-2.5 pr-3 font-semibold text-slate-900">
                          {sc.scenario.replace(/_/g, " ")}
                        </td>
                        <td className="py-2.5 pr-3 text-xs text-slate-600">
                          {Math.round(sc.simulated_orders_stats.mean)} / {sc.riders}
                        </td>
                        <td className="py-2.5 pr-3 text-xs">
                          {sc.baseline_stats?.avg_delivery_time_min.mean.toFixed(2)}m ·{" "}
                          {((sc.baseline_stats?.on_time_sla_rate.mean ?? 0) * 100).toFixed(1)}%
                        </td>
                        <td className="py-2.5 pr-3 text-xs text-amber-700 font-medium">
                          {sc.store_level_proactive_stats?.avg_delivery_time_min.mean.toFixed(2)}m ·{" "}
                          {((sc.store_level_proactive_stats?.on_time_sla_rate.mean ?? 0) * 100).toFixed(1)}%
                        </td>
                        <td className="py-2.5 pr-3 text-xs font-semibold text-[#6D28D9]">
                          {sc.predictive_stats?.avg_delivery_time_min.mean.toFixed(2)}m ·{" "}
                          {((sc.predictive_stats?.on_time_sla_rate.mean ?? 0) * 100).toFixed(1)}%
                        </td>
                        <td className="py-2.5 pr-3 text-xs font-semibold text-emerald-700">
                          {sc.delta_stats?.avg_delivery_time_pct_change.mean.toFixed(1)}% ±{" "}
                          {sc.delta_stats?.avg_delivery_time_pct_change.std.toFixed(1)}%
                        </td>
                        <td className="py-2.5 pr-3 text-xs">
                          ₹{sc.baseline_stats?.cost_per_order_inr.mean.toFixed(2)} → ₹
                          {sc.store_level_proactive_stats?.cost_per_order_inr.mean.toFixed(2)} → ₹
                          {sc.predictive_stats?.cost_per_order_inr.mean.toFixed(2)}
                        </td>
                        <td className="py-2.5 pr-3 text-xs font-mono">
                          {sc.forecast_lookup_550_orders_ms.mean.toFixed(2)}ms /{" "}
                          {sc.predictive_stats?.dispatch_loop_ms.mean.toFixed(1)}ms
                        </td>
                        <td className="py-2.5">
                          <span
                            className={`px-2 py-0.5 rounded-full text-xs font-semibold border ${
                              sc.meets_ps_target_majority
                                ? "bg-emerald-50 text-emerald-700 border-emerald-200"
                                : "bg-amber-50 text-amber-800 border-amber-200"
                            }`}
                          >
                            {sc.ps_target_pass_count}/{sc.num_seeds}{" "}
                            {sc.meets_ps_target_majority ? "PASS" : "FAIL"}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </SectionStateWrapper>
      </section>
    </div>
  );
};
