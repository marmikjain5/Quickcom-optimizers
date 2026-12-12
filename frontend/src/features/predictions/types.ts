export interface DarkStoreOption {
  id: number;
  code: string;
  name: string;
  city: string;
}

export interface CustomerOption {
  id: number;
  name: string;
  primary_dark_store_id: number;
  segment_tag?: string | null;
}

export interface ProductOption {
  id: number;
  sku: string;
  name: string;
  category: string;
  is_seasonal: boolean;
}

export interface DashboardOptionsResponse {
  dark_stores: DarkStoreOption[];
  customers: CustomerOption[];
  categories: string[];
  products: ProductOption[];
}

export interface PredictionItem {
  prediction_id: number;
  customer_id: number;
  customer_name: string;
  product_id: number;
  sku: string;
  product_name: string;
  category: string;
  unit: string;
  price_inr: number;
  image_url?: string | null;
  dark_store_id: number;
  dark_store_code: string;
  last_purchase_date?: string | null;
  predicted_next_purchase: string;
  window_start_date: string;
  window_end_date: string;
  average_interval_days: number;
  interval_std_days: number;
  purchase_count: number;
  confidence_score: number;
  confidence_label: "high" | "medium" | "low";
  predicted_quantity: number;
  prob_24h: number;
  prob_48h: number;
  status: "active" | "lapsed" | "insufficient_data";
  method: string;
  explanation: string;
  model_version: string;
  as_of_date: string;
}

export interface PaginatedPredictionsResponse {
  total: number;
  limit: number;
  offset: number;
  items: PredictionItem[];
}

export interface InventoryForecastItem {
  forecast_id: number;
  dark_store_id: number;
  dark_store_code: string;
  dark_store_name: string;
  product_id: number;
  sku: string;
  product_name: string;
  category: string;
  pack_size: number;
  horizon_hours: number;
  predicted_demand: number;
  demand_lower: number;
  demand_upper: number;
  available_stock: number;
  reserved_stock: number;
  incoming_stock: number;
  expected_wastage: number;
  safety_stock: number;
  projected_shortage: number;
  recommended_replenishment: number;
  risk_level: "ok" | "watch" | "critical";
  status: string;
  forecast_date: string;
  reason: string;
}

export interface FrequencyBucket {
  category: string;
  avg_interval_days: number;
  avg_freq_per_30d: number;
  prediction_count: number;
}

export interface ConfidenceDist {
  label: string;
  count: number;
}

export interface DashboardOverviewResponse {
  kpis: {
    total_predictions: number;
    active_predictions: number;
    lapsed_predictions: number;
    upcoming_in_horizon: number;
    avg_confidence: number;
    critical_skus: number;
    watch_skus: number;
    total_recommended_units: number;
  };
  product_frequency_distribution: FrequencyBucket[];
  confidence_distribution: ConfidenceDist[];
  demand_vs_stock: InventoryForecastItem[];
  low_stock_predictions: InventoryForecastItem[];
  recommended_replenishments: InventoryForecastItem[];
}

export interface ProductPatternResponse {
  product_id: number;
  sku: string;
  name: string;
  category: string;
  unit: string;
  pack_size: number;
  price_inr: number;
  is_seasonal: boolean;
  buyer_count: number;
  active_buyer_count: number;
  lapsed_buyer_count: number;
  mean_interval_days: number;
  median_interval_days: number;
  mean_frequency_per_30d: number;
  seasonal_index: number;
  interval_distribution: { bucket: string; count: number }[];
}

export interface ReminderItem {
  reminder_id: number;
  customer_id: number;
  product_id: number;
  prediction_id: number;
  product_name: string;
  sku: string;
  category: string;
  unit: string;
  price_inr: number;
  image_url?: string | null;
  last_purchase_date?: string | null;
  predicted_next_purchase: string;
  scheduled_date: string;
  confidence_score: number;
  confidence_label: string;
  suggested_quantity: number;
  availability_status: "in_stock" | "low_stock" | "out_of_stock";
  available_units: number;
  status: string;
  snoozed_until?: string | null;
  message: string;
  explanation: string;
}

export interface CustomerRemindersResponse {
  customer_id: number;
  customer_name: string;
  dark_store_id: number;
  dark_store_name: string;
  reminders: ReminderItem[];
  low_confidence_items: PredictionItem[];
}

export interface CustomerCartResponse {
  cart_id?: number | null;
  customer_id: number;
  dark_store_id: number;
  items: {
    product_id: number;
    sku: string;
    product_name: string;
    unit: string;
    price_inr: number;
    quantity: number;
    source: string;
    line_total_inr: number;
  }[];
  total_items: number;
  subtotal_inr: number;
}

export interface AggStat {
  mean: number;
  std: number;
  min: number;
  max: number;
}

export interface MultiSeedModeStats {
  total_orders: AggStat;
  fulfilled_orders: AggStat;
  rerouted_orders: AggStat;
  cancelled_stockout_orders: AggStat;
  stockout_rate: AggStat;
  item_fill_rate: AggStat;
  avg_delivery_time_min: AggStat;
  p95_delivery_time_min: AggStat;
  on_time_sla_rate: AggStat;
  orders_per_rider_hour: AggStat;
  wastage_units: AggStat;
  wastage_cost_inr: AggStat;
  holding_cost_inr: AggStat;
  replenishment_cost_inr: AggStat;
  cost_per_order_inr: AggStat;
  dispatch_loop_ms: AggStat;
}

export interface MultiSeedScenarioEntry {
  scenario: string;
  seeds: number[];
  num_seeds: number;
  stores: number;
  skus: number;
  riders: number;
  simulated_orders_stats: AggStat;
  unique_customers_stats: AggStat;
  forecast_lookup_550_orders_ms: AggStat;
  baseline_stats: MultiSeedModeStats | null;
  store_level_proactive_stats: MultiSeedModeStats | null;
  predictive_stats: MultiSeedModeStats | null;
  delta_stats: {
    avg_delivery_time_pct_change: AggStat;
    on_time_sla_pct_change: AggStat;
    stockout_rate_pct_change: AggStat;
    cost_per_order_pct_change: AggStat;
  } | null;
  ps_target_pass_count: number;
  ps_target_pass_rate: number;
  meets_ps_target_majority: boolean;
}

export interface ScenarioRunResponse {
  base_seed: number;
  seeds: number[];
  num_seeds: number;
  mode: string;
  batch_forecast_generation_ms?: number | null;
  scenarios: MultiSeedScenarioEntry[];
}
