import type {
  AggStat,
  CustomerCartResponse,
  CustomerRemindersResponse,
  DashboardOptionsResponse,
  DashboardOverviewResponse,
  InventoryForecastItem,
  MultiSeedModeStats,
  PaginatedPredictionsResponse,
  PredictionItem,
  ProductPatternResponse,
  ReminderItem,
  ScenarioRunResponse,
} from "./types";

const stat = (mean: number, std = 0): AggStat => ({
  mean,
  std,
  min: Number((mean - std).toFixed(2)),
  max: Number((mean + std).toFixed(2)),
});

const modeStats = (
  orders: number,
  delivMin: number,
  sla: number,
  stockout: number,
  cost: number,
  loopMs: number
): MultiSeedModeStats => ({
  total_orders: stat(orders, 14),
  fulfilled_orders: stat(Math.round(orders * (1 - stockout)), 12),
  rerouted_orders: stat(Math.round(orders * 0.03), 3),
  cancelled_stockout_orders: stat(Math.round(orders * stockout), 4),
  stockout_rate: stat(stockout, 0.008),
  item_fill_rate: stat(1 - stockout, 0.006),
  avg_delivery_time_min: stat(delivMin, 0.45),
  p95_delivery_time_min: stat(delivMin * 1.48, 0.8),
  on_time_sla_rate: stat(sla, 0.015),
  orders_per_rider_hour: stat(3.4, 0.2),
  wastage_units: stat(11, 3),
  wastage_cost_inr: stat(640, 120),
  holding_cost_inr: stat(920, 95),
  replenishment_cost_inr: stat(2450, 180),
  cost_per_order_inr: stat(cost, 1.4),
  dispatch_loop_ms: stat(loopMs, 2.1),
});

export const dummyOptions: DashboardOptionsResponse = {
  dark_stores: [
    { id: 1, code: "BLR-IND-01", name: "Indiranagar 100ft Dark Store", city: "Bengaluru" },
    { id: 2, code: "BLR-KOR-02", name: "Koramangala 4th Block Hub", city: "Bengaluru" },
    { id: 3, code: "BLR-WFD-03", name: "Whitefield ITPL Micro-FC", city: "Bengaluru" },
  ],
  customers: [
    { id: 101, name: "Ananya Rao", primary_dark_store_id: 1, segment_tag: "High-Frequency Family" },
    { id: 102, name: "Rohan Verma", primary_dark_store_id: 1, segment_tag: "Morning Essentials" },
    { id: 103, name: "Priya Nair", primary_dark_store_id: 2, segment_tag: "Weekend Stock-up" },
    { id: 104, name: "Vikram Mehta", primary_dark_store_id: 3, segment_tag: "Express Snacker" },
    { id: 105, name: "Meera Krishnan", primary_dark_store_id: 2, segment_tag: "Daily Fresh Cook" },
    { id: 106, name: "Arjun Kapoor", primary_dark_store_id: 1, segment_tag: "Fitness & Hydration" },
    { id: 107, name: "Sneha Kulkarni", primary_dark_store_id: 3, segment_tag: "Bulk Household" },
    { id: 108, name: "Karthik Iyer", primary_dark_store_id: 2, segment_tag: "Late-Night Snacker" },
  ],
  categories: ["dairy", "bakery", "snacks", "staples", "beverages", "fresh_produce"],
  products: [
    { id: 1, sku: "DAI-MIL-001", name: "Full Cream Milk · 1 L", category: "dairy", is_seasonal: false },
    { id: 2, sku: "BAK-BRD-002", name: "Multigrain Brown Bread · 400 g", category: "bakery", is_seasonal: false },
    { id: 3, sku: "DAI-PAN-003", name: "Fresh Malai Paneer · 200 g", category: "dairy", is_seasonal: false },
    { id: 4, sku: "SNK-CHP-052", name: "Classic Salted Chips · 52 g", category: "snacks", is_seasonal: false },
    { id: 5, sku: "GRO-ATT-005", name: "Aashirvaad Atta · 5 kg", category: "staples", is_seasonal: false },
    { id: 6, sku: "BEV-COC-006", name: "Tender Coconut Water · 200 ml", category: "beverages", is_seasonal: true },
    { id: 7, sku: "VEG-TOM-007", name: "Hybrid Tomatoes · 500 g", category: "fresh_produce", is_seasonal: true },
    { id: 8, sku: "BEV-COF-008", name: "Cold Brew Coffee · 250 ml", category: "beverages", is_seasonal: false },
  ],
};

const allPredictions: PredictionItem[] = [
  // 101 - Ananya Rao (Indiranagar)
  {
    prediction_id: 1,
    customer_id: 101,
    customer_name: "Ananya Rao",
    product_id: 1,
    sku: "DAI-MIL-001",
    product_name: "Full Cream Milk · 1 L",
    category: "dairy",
    unit: "1 L",
    price_inr: 68,
    dark_store_id: 1,
    dark_store_code: "BLR-IND-01",
    last_purchase_date: "2026-12-11",
    predicted_next_purchase: "2026-12-13",
    window_start_date: "2026-12-13",
    window_end_date: "2026-12-14",
    average_interval_days: 2.0,
    interval_std_days: 0.3,
    purchase_count: 18,
    confidence_score: 0.94,
    confidence_label: "high",
    predicted_quantity: 2,
    prob_24h: 0.91,
    prob_48h: 0.98,
    status: "active",
    method: "weibull_rhythm_v2",
    explanation: "Bought every 2 days over 18 orders; morning slot preference (7–9 AM).",
    model_version: "f02-v2.4",
    as_of_date: "2026-12-13",
  },
  {
    prediction_id: 2,
    customer_id: 101,
    customer_name: "Ananya Rao",
    product_id: 2,
    sku: "BAK-BRD-002",
    product_name: "Multigrain Brown Bread · 400 g",
    category: "bakery",
    unit: "400 g",
    price_inr: 55,
    dark_store_id: 1,
    dark_store_code: "BLR-IND-01",
    last_purchase_date: "2026-12-09",
    predicted_next_purchase: "2026-12-13",
    window_start_date: "2026-12-13",
    window_end_date: "2026-12-14",
    average_interval_days: 4.1,
    interval_std_days: 0.6,
    purchase_count: 11,
    confidence_score: 0.87,
    confidence_label: "high",
    predicted_quantity: 1,
    prob_24h: 0.84,
    prob_48h: 0.94,
    status: "active",
    method: "weibull_rhythm_v2",
    explanation: "Consistent 4-day household breakfast replenishment cycle.",
    model_version: "f02-v2.4",
    as_of_date: "2026-12-13",
  },
  {
    prediction_id: 3,
    customer_id: 101,
    customer_name: "Ananya Rao",
    product_id: 3,
    sku: "DAI-PAN-003",
    product_name: "Fresh Malai Paneer · 200 g",
    category: "dairy",
    unit: "200 g",
    price_inr: 92,
    dark_store_id: 1,
    dark_store_code: "BLR-IND-01",
    last_purchase_date: "2026-12-07",
    predicted_next_purchase: "2026-12-14",
    window_start_date: "2026-12-13",
    window_end_date: "2026-12-15",
    average_interval_days: 6.5,
    interval_std_days: 1.2,
    purchase_count: 7,
    confidence_score: 0.72,
    confidence_label: "medium",
    predicted_quantity: 2,
    prob_24h: 0.48,
    prob_48h: 0.76,
    status: "active",
    method: "gamma_interval_v2",
    explanation: "Weekly weekend dinner prep pattern; moderate variance.",
    model_version: "f02-v2.4",
    as_of_date: "2026-12-13",
  },

  // 102 - Rohan Verma (Indiranagar)
  {
    prediction_id: 4,
    customer_id: 102,
    customer_name: "Rohan Verma",
    product_id: 6,
    sku: "BEV-COC-006",
    product_name: "Tender Coconut Water · 200 ml",
    category: "beverages",
    unit: "200 ml",
    price_inr: 45,
    dark_store_id: 1,
    dark_store_code: "BLR-IND-01",
    last_purchase_date: "2026-12-10",
    predicted_next_purchase: "2026-12-13",
    window_start_date: "2026-12-13",
    window_end_date: "2026-12-14",
    average_interval_days: 3.0,
    interval_std_days: 0.5,
    purchase_count: 14,
    confidence_score: 0.89,
    confidence_label: "high",
    predicted_quantity: 4,
    prob_24h: 0.86,
    prob_48h: 0.95,
    status: "active",
    method: "weibull_rhythm_v2",
    explanation: "Orders 4-pack every 3 days; elevated afternoon velocity.",
    model_version: "f02-v2.4",
    as_of_date: "2026-12-13",
  },
  {
    prediction_id: 5,
    customer_id: 102,
    customer_name: "Rohan Verma",
    product_id: 8,
    sku: "BEV-COF-008",
    product_name: "Cold Brew Coffee · 250 ml",
    category: "beverages",
    unit: "250 ml",
    price_inr: 110,
    dark_store_id: 1,
    dark_store_code: "BLR-IND-01",
    last_purchase_date: "2026-12-11",
    predicted_next_purchase: "2026-12-14",
    window_start_date: "2026-12-13",
    window_end_date: "2026-12-15",
    average_interval_days: 2.8,
    interval_std_days: 0.4,
    purchase_count: 12,
    confidence_score: 0.91,
    confidence_label: "high",
    predicted_quantity: 2,
    prob_24h: 0.74,
    prob_48h: 0.92,
    status: "active",
    method: "weibull_rhythm_v2",
    explanation: "Weekday morning caffeine cadence; high repeat regularity.",
    model_version: "f02-v2.4",
    as_of_date: "2026-12-13",
  },
  {
    prediction_id: 6,
    customer_id: 102,
    customer_name: "Rohan Verma",
    product_id: 7,
    sku: "VEG-TOM-007",
    product_name: "Hybrid Tomatoes · 500 g",
    category: "fresh_produce",
    unit: "500 g",
    price_inr: 34,
    dark_store_id: 1,
    dark_store_code: "BLR-IND-01",
    last_purchase_date: "2026-11-12",
    predicted_next_purchase: "2026-12-15",
    window_start_date: "2026-12-14",
    window_end_date: "2026-12-18",
    average_interval_days: 7.4,
    interval_std_days: 3.2,
    purchase_count: 3,
    confidence_score: 0.38,
    confidence_label: "low",
    predicted_quantity: 1,
    prob_24h: 0.18,
    prob_48h: 0.32,
    status: "lapsed",
    method: "ema_rhythm_v1",
    explanation: "No purchase in 31 days; suppressed from customer reminders.",
    model_version: "f02-v2.4",
    as_of_date: "2026-12-13",
  },

  // 103 - Priya Nair (Koramangala)
  {
    prediction_id: 7,
    customer_id: 103,
    customer_name: "Priya Nair",
    product_id: 5,
    sku: "GRO-ATT-005",
    product_name: "Aashirvaad Atta · 5 kg",
    category: "staples",
    unit: "5 kg",
    price_inr: 285,
    dark_store_id: 2,
    dark_store_code: "BLR-KOR-02",
    last_purchase_date: "2026-11-29",
    predicted_next_purchase: "2026-12-14",
    window_start_date: "2026-12-13",
    window_end_date: "2026-12-16",
    average_interval_days: 15.0,
    interval_std_days: 1.8,
    purchase_count: 6,
    confidence_score: 0.81,
    confidence_label: "high",
    predicted_quantity: 1,
    prob_24h: 0.54,
    prob_48h: 0.82,
    status: "active",
    method: "gamma_interval_v2",
    explanation: "Bi-weekly staple restock due within 48h window.",
    model_version: "f02-v2.4",
    as_of_date: "2026-12-13",
  },
  {
    prediction_id: 8,
    customer_id: 103,
    customer_name: "Priya Nair",
    product_id: 1,
    sku: "DAI-MIL-001",
    product_name: "Full Cream Milk · 1 L",
    category: "dairy",
    unit: "1 L",
    price_inr: 68,
    dark_store_id: 2,
    dark_store_code: "BLR-KOR-02",
    last_purchase_date: "2026-12-10",
    predicted_next_purchase: "2026-12-13",
    window_start_date: "2026-12-13",
    window_end_date: "2026-12-14",
    average_interval_days: 3.1,
    interval_std_days: 0.5,
    purchase_count: 10,
    confidence_score: 0.85,
    confidence_label: "high",
    predicted_quantity: 3,
    prob_24h: 0.82,
    prob_48h: 0.93,
    status: "active",
    method: "weibull_rhythm_v2",
    explanation: "3-pack dairy replenishment every 3 days.",
    model_version: "f02-v2.4",
    as_of_date: "2026-12-13",
  },

  // 104 - Vikram Mehta (Whitefield)
  {
    prediction_id: 9,
    customer_id: 104,
    customer_name: "Vikram Mehta",
    product_id: 4,
    sku: "SNK-CHP-052",
    product_name: "Classic Salted Chips · 52 g",
    category: "snacks",
    unit: "52 g",
    price_inr: 20,
    dark_store_id: 3,
    dark_store_code: "BLR-WFD-03",
    last_purchase_date: "2026-12-08",
    predicted_next_purchase: "2026-12-13",
    window_start_date: "2026-12-13",
    window_end_date: "2026-12-15",
    average_interval_days: 5.2,
    interval_std_days: 1.9,
    purchase_count: 5,
    confidence_score: 0.64,
    confidence_label: "medium",
    predicted_quantity: 3,
    prob_24h: 0.62,
    prob_48h: 0.79,
    status: "active",
    method: "ema_rhythm_v1",
    explanation: "Evening snacking spike on Fridays & weekends.",
    model_version: "f02-v2.4",
    as_of_date: "2026-12-13",
  },
  {
    prediction_id: 10,
    customer_id: 104,
    customer_name: "Vikram Mehta",
    product_id: 8,
    sku: "BEV-COF-008",
    product_name: "Cold Brew Coffee · 250 ml",
    category: "beverages",
    unit: "250 ml",
    price_inr: 110,
    dark_store_id: 3,
    dark_store_code: "BLR-WFD-03",
    last_purchase_date: "2026-12-09",
    predicted_next_purchase: "2026-12-14",
    window_start_date: "2026-12-13",
    window_end_date: "2026-12-15",
    average_interval_days: 4.5,
    interval_std_days: 0.9,
    purchase_count: 8,
    confidence_score: 0.78,
    confidence_label: "medium",
    predicted_quantity: 2,
    prob_24h: 0.65,
    prob_48h: 0.85,
    status: "active",
    method: "gamma_interval_v2",
    explanation: "Work-from-home afternoon coffee reorder cycle.",
    model_version: "f02-v2.4",
    as_of_date: "2026-12-13",
  },

  // 105 - Meera Krishnan (Koramangala)
  {
    prediction_id: 11,
    customer_id: 105,
    customer_name: "Meera Krishnan",
    product_id: 7,
    sku: "VEG-TOM-007",
    product_name: "Hybrid Tomatoes · 500 g",
    category: "fresh_produce",
    unit: "500 g",
    price_inr: 34,
    dark_store_id: 2,
    dark_store_code: "BLR-KOR-02",
    last_purchase_date: "2026-12-10",
    predicted_next_purchase: "2026-12-13",
    window_start_date: "2026-12-13",
    window_end_date: "2026-12-14",
    average_interval_days: 3.0,
    interval_std_days: 0.4,
    purchase_count: 15,
    confidence_score: 0.92,
    confidence_label: "high",
    predicted_quantity: 2,
    prob_24h: 0.89,
    prob_48h: 0.96,
    status: "active",
    method: "weibull_rhythm_v2",
    explanation: "Frequent fresh produce buyer; 3-day kitchen cycle.",
    model_version: "f02-v2.4",
    as_of_date: "2026-12-13",
  },
  {
    prediction_id: 12,
    customer_id: 105,
    customer_name: "Meera Krishnan",
    product_id: 3,
    sku: "DAI-PAN-003",
    product_name: "Fresh Malai Paneer · 200 g",
    category: "dairy",
    unit: "200 g",
    price_inr: 92,
    dark_store_id: 2,
    dark_store_code: "BLR-KOR-02",
    last_purchase_date: "2026-12-08",
    predicted_next_purchase: "2026-12-13",
    window_start_date: "2026-12-13",
    window_end_date: "2026-12-14",
    average_interval_days: 5.0,
    interval_std_days: 0.7,
    purchase_count: 9,
    confidence_score: 0.84,
    confidence_label: "high",
    predicted_quantity: 1,
    prob_24h: 0.81,
    prob_48h: 0.91,
    status: "active",
    method: "weibull_rhythm_v2",
    explanation: "5-day dinner cooking staple.",
    model_version: "f02-v2.4",
    as_of_date: "2026-12-13",
  },

  // 106 - Arjun Kapoor (Indiranagar)
  {
    prediction_id: 13,
    customer_id: 106,
    customer_name: "Arjun Kapoor",
    product_id: 6,
    sku: "BEV-COC-006",
    product_name: "Tender Coconut Water · 200 ml",
    category: "beverages",
    unit: "200 ml",
    price_inr: 45,
    dark_store_id: 1,
    dark_store_code: "BLR-IND-01",
    last_purchase_date: "2026-12-11",
    predicted_next_purchase: "2026-12-13",
    window_start_date: "2026-12-13",
    window_end_date: "2026-12-14",
    average_interval_days: 2.0,
    interval_std_days: 0.2,
    purchase_count: 22,
    confidence_score: 0.96,
    confidence_label: "high",
    predicted_quantity: 6,
    prob_24h: 0.94,
    prob_48h: 0.99,
    status: "active",
    method: "weibull_rhythm_v2",
    explanation: "Post-workout hydration pack every 48 hours.",
    model_version: "f02-v2.4",
    as_of_date: "2026-12-13",
  },

  // 107 - Sneha Kulkarni (Whitefield)
  {
    prediction_id: 14,
    customer_id: 107,
    customer_name: "Sneha Kulkarni",
    product_id: 5,
    sku: "GRO-ATT-005",
    product_name: "Aashirvaad Atta · 5 kg",
    category: "staples",
    unit: "5 kg",
    price_inr: 285,
    dark_store_id: 3,
    dark_store_code: "BLR-WFD-03",
    last_purchase_date: "2026-12-01",
    predicted_next_purchase: "2026-12-13",
    window_start_date: "2026-12-13",
    window_end_date: "2026-12-15",
    average_interval_days: 12.0,
    interval_std_days: 1.1,
    purchase_count: 9,
    confidence_score: 0.88,
    confidence_label: "high",
    predicted_quantity: 2,
    prob_24h: 0.79,
    prob_48h: 0.93,
    status: "active",
    method: "weibull_rhythm_v2",
    explanation: "Large-household 12-day flour replenishment.",
    model_version: "f02-v2.4",
    as_of_date: "2026-12-13",
  },
  {
    prediction_id: 15,
    customer_id: 107,
    customer_name: "Sneha Kulkarni",
    product_id: 2,
    sku: "BAK-BRD-002",
    product_name: "Multigrain Brown Bread · 400 g",
    category: "bakery",
    unit: "400 g",
    price_inr: 55,
    dark_store_id: 3,
    dark_store_code: "BLR-WFD-03",
    last_purchase_date: "2026-12-10",
    predicted_next_purchase: "2026-12-13",
    window_start_date: "2026-12-13",
    window_end_date: "2026-12-14",
    average_interval_days: 3.2,
    interval_std_days: 0.5,
    purchase_count: 13,
    confidence_score: 0.86,
    confidence_label: "high",
    predicted_quantity: 2,
    prob_24h: 0.85,
    prob_48h: 0.95,
    status: "active",
    method: "weibull_rhythm_v2",
    explanation: "School tiffin & breakfast cycle every 3 days.",
    model_version: "f02-v2.4",
    as_of_date: "2026-12-13",
  },

  // 108 - Karthik Iyer (Koramangala)
  {
    prediction_id: 16,
    customer_id: 108,
    customer_name: "Karthik Iyer",
    product_id: 4,
    sku: "SNK-CHP-052",
    product_name: "Classic Salted Chips · 52 g",
    category: "snacks",
    unit: "52 g",
    price_inr: 20,
    dark_store_id: 2,
    dark_store_code: "BLR-KOR-02",
    last_purchase_date: "2026-12-10",
    predicted_next_purchase: "2026-12-13",
    window_start_date: "2026-12-13",
    window_end_date: "2026-12-14",
    average_interval_days: 3.5,
    interval_std_days: 0.8,
    purchase_count: 11,
    confidence_score: 0.77,
    confidence_label: "medium",
    predicted_quantity: 4,
    prob_24h: 0.76,
    prob_48h: 0.89,
    status: "active",
    method: "gamma_interval_v2",
    explanation: "Late-evening snack orders every 3–4 days.",
    model_version: "f02-v2.4",
    as_of_date: "2026-12-13",
  },
];

const allForecasts: InventoryForecastItem[] = [
  {
    forecast_id: 1001,
    dark_store_id: 1,
    dark_store_code: "BLR-IND-01",
    dark_store_name: "Indiranagar 100ft Dark Store",
    product_id: 1,
    sku: "DAI-MIL-001",
    product_name: "Full Cream Milk · 1 L",
    category: "dairy",
    pack_size: 12,
    horizon_hours: 24,
    predicted_demand: 148,
    demand_lower: 132,
    demand_upper: 164,
    available_stock: 84,
    reserved_stock: 14,
    incoming_stock: 24,
    expected_wastage: 2,
    safety_stock: 30,
    projected_shortage: 64,
    recommended_replenishment: 72,
    risk_level: "critical",
    status: "recommended",
    forecast_date: "2026-12-13",
    reason: "Morning dairy demand (148) exceeds net stock (84) + safety buffer (30); rounded to 6 crates (×12).",
  },
  {
    forecast_id: 1002,
    dark_store_id: 1,
    dark_store_code: "BLR-IND-01",
    dark_store_name: "Indiranagar 100ft Dark Store",
    product_id: 2,
    sku: "BAK-BRD-002",
    product_name: "Multigrain Brown Bread · 400 g",
    category: "bakery",
    pack_size: 10,
    horizon_hours: 24,
    predicted_demand: 92,
    demand_lower: 80,
    demand_upper: 104,
    available_stock: 68,
    reserved_stock: 6,
    incoming_stock: 10,
    expected_wastage: 3,
    safety_stock: 20,
    projected_shortage: 24,
    recommended_replenishment: 30,
    risk_level: "watch",
    status: "recommended",
    forecast_date: "2026-12-13",
    reason: "Stock dips inside 20-unit safety buffer during 8–10 AM breakfast peak.",
  },
  {
    forecast_id: 1007,
    dark_store_id: 1,
    dark_store_code: "BLR-IND-01",
    dark_store_name: "Indiranagar 100ft Dark Store",
    product_id: 6,
    sku: "BEV-COC-006",
    product_name: "Tender Coconut Water · 200 ml",
    category: "beverages",
    pack_size: 24,
    horizon_hours: 24,
    predicted_demand: 128,
    demand_lower: 112,
    demand_upper: 142,
    available_stock: 74,
    reserved_stock: 8,
    incoming_stock: 24,
    expected_wastage: 1,
    safety_stock: 24,
    projected_shortage: 54,
    recommended_replenishment: 72,
    risk_level: "critical",
    status: "recommended",
    forecast_date: "2026-12-13",
    reason: "Afternoon fitness cohort surge; 3 cases (×24) advised.",
  },
  {
    forecast_id: 1003,
    dark_store_id: 2,
    dark_store_code: "BLR-KOR-02",
    dark_store_name: "Koramangala 4th Block Hub",
    product_id: 6,
    sku: "BEV-COC-006",
    product_name: "Tender Coconut Water · 200 ml",
    category: "beverages",
    pack_size: 24,
    horizon_hours: 24,
    predicted_demand: 116,
    demand_lower: 102,
    demand_upper: 131,
    available_stock: 64,
    reserved_stock: 8,
    incoming_stock: 0,
    expected_wastage: 1,
    safety_stock: 24,
    projected_shortage: 52,
    recommended_replenishment: 72,
    risk_level: "critical",
    status: "recommended",
    forecast_date: "2026-12-13",
    reason: "High repeat velocity + weekend heat index; 3 cases (×24) advised.",
  },
  {
    forecast_id: 1004,
    dark_store_id: 2,
    dark_store_code: "BLR-KOR-02",
    dark_store_name: "Koramangala 4th Block Hub",
    product_id: 5,
    sku: "GRO-ATT-005",
    product_name: "Aashirvaad Atta · 5 kg",
    category: "staples",
    pack_size: 6,
    horizon_hours: 24,
    predicted_demand: 44,
    demand_lower: 38,
    demand_upper: 51,
    available_stock: 36,
    reserved_stock: 4,
    incoming_stock: 6,
    expected_wastage: 0,
    safety_stock: 12,
    projected_shortage: 8,
    recommended_replenishment: 12,
    risk_level: "watch",
    status: "recommended",
    forecast_date: "2026-12-13",
    reason: "Bi-weekly household restock cohort due over next 24h.",
  },
  {
    forecast_id: 1008,
    dark_store_id: 2,
    dark_store_code: "BLR-KOR-02",
    dark_store_name: "Koramangala 4th Block Hub",
    product_id: 7,
    sku: "VEG-TOM-007",
    product_name: "Hybrid Tomatoes · 500 g",
    category: "fresh_produce",
    pack_size: 10,
    horizon_hours: 24,
    predicted_demand: 86,
    demand_lower: 75,
    demand_upper: 98,
    available_stock: 60,
    reserved_stock: 6,
    incoming_stock: 10,
    expected_wastage: 4,
    safety_stock: 18,
    projected_shortage: 26,
    recommended_replenishment: 30,
    risk_level: "watch",
    status: "recommended",
    forecast_date: "2026-12-13",
    reason: "Daily fresh produce replenishment; 3 crates (×10) scheduled.",
  },
  {
    forecast_id: 1005,
    dark_store_id: 3,
    dark_store_code: "BLR-WFD-03",
    dark_store_name: "Whitefield ITPL Micro-FC",
    product_id: 4,
    sku: "SNK-CHP-052",
    product_name: "Classic Salted Chips · 52 g",
    category: "snacks",
    pack_size: 20,
    horizon_hours: 24,
    predicted_demand: 110,
    demand_lower: 95,
    demand_upper: 126,
    available_stock: 138,
    reserved_stock: 12,
    incoming_stock: 0,
    expected_wastage: 0,
    safety_stock: 25,
    projected_shortage: 0,
    recommended_replenishment: 0,
    risk_level: "ok",
    status: "adequate",
    forecast_date: "2026-12-13",
    reason: "Available stock covers predicted demand and safety stock.",
  },
  {
    forecast_id: 1006,
    dark_store_id: 3,
    dark_store_code: "BLR-WFD-03",
    dark_store_name: "Whitefield ITPL Micro-FC",
    product_id: 3,
    sku: "DAI-PAN-003",
    product_name: "Fresh Malai Paneer · 200 g",
    category: "dairy",
    pack_size: 10,
    horizon_hours: 24,
    predicted_demand: 76,
    demand_lower: 65,
    demand_upper: 88,
    available_stock: 52,
    reserved_stock: 5,
    incoming_stock: 10,
    expected_wastage: 2,
    safety_stock: 15,
    projected_shortage: 24,
    recommended_replenishment: 30,
    risk_level: "watch",
    status: "recommended",
    forecast_date: "2026-12-13",
    reason: "Evening dinner demand; 3 packs (×10) recommended before 5 PM.",
  },
  {
    forecast_id: 1009,
    dark_store_id: 3,
    dark_store_code: "BLR-WFD-03",
    dark_store_name: "Whitefield ITPL Micro-FC",
    product_id: 8,
    sku: "BEV-COF-008",
    product_name: "Cold Brew Coffee · 250 ml",
    category: "beverages",
    pack_size: 12,
    horizon_hours: 24,
    predicted_demand: 94,
    demand_lower: 82,
    demand_upper: 108,
    available_stock: 48,
    reserved_stock: 6,
    incoming_stock: 12,
    expected_wastage: 0,
    safety_stock: 18,
    projected_shortage: 46,
    recommended_replenishment: 48,
    risk_level: "critical",
    status: "recommended",
    forecast_date: "2026-12-13",
    reason: "ITPL tech-park afternoon coffee spike; 4 cases (×12) advised.",
  },
];

let reminderState: Record<number, ReminderItem[]> = Object.fromEntries(
  dummyOptions.customers.map((c) => {
    const custPreds = allPredictions.filter(
      (p) => p.customer_id === c.id && p.status === "active"
    );
    return [
      c.id,
      custPreds.map((p, idx) => ({
        reminder_id: 500 + c.id * 10 + idx,
        customer_id: c.id,
        product_id: p.product_id,
        prediction_id: p.prediction_id,
        product_name: p.product_name,
        sku: p.sku,
        category: p.category,
        unit: p.unit,
        price_inr: p.price_inr,
        last_purchase_date: p.last_purchase_date,
        predicted_next_purchase: p.predicted_next_purchase,
        scheduled_date: p.predicted_next_purchase,
        confidence_score: p.confidence_score,
        confidence_label: p.confidence_label,
        suggested_quantity: p.predicted_quantity,
        availability_status: idx % 2 === 1 ? "low_stock" : "in_stock",
        available_units: idx % 2 === 1 ? 14 : 68,
        status: "due",
        message: `Time to restock ${p.product_name}? Suggested qty: ${p.predicted_quantity}.`,
        explanation: `${Math.round(p.confidence_score * 100)}% confidence based on ${p.purchase_count} repeat orders.`,
      })),
    ];
  })
);

const cartState: Record<number, CustomerCartResponse> = {};

function filterPredictions(params: {
  customer_id?: number;
  dark_store_id?: number;
  category?: string;
  sku?: string;
}): PredictionItem[] {
  return allPredictions.filter((p) => {
    if (params.customer_id && p.customer_id !== params.customer_id) return false;
    if (params.dark_store_id && p.dark_store_id !== params.dark_store_id) return false;
    if (params.category && p.category !== params.category) return false;
    if (params.sku && p.sku !== params.sku) return false;
    return true;
  });
}

function filterForecasts(params: {
  dark_store_id?: number;
  category?: string;
  sku?: string;
  horizon_hours?: 24 | 48;
}): InventoryForecastItem[] {
  const mult = params.horizon_hours === 48 ? 1.85 : 1;
  return allForecasts
    .filter((f) => {
      if (params.dark_store_id && f.dark_store_id !== params.dark_store_id) return false;
      if (params.category && f.category !== params.category) return false;
      if (params.sku && f.sku !== params.sku) return false;
      return true;
    })
    .map((f) => ({
      ...f,
      horizon_hours: params.horizon_hours ?? 24,
      predicted_demand: Math.round(f.predicted_demand * mult),
      projected_shortage: Math.max(0, Math.round(f.predicted_demand * mult) - f.available_stock),
      recommended_replenishment:
        Math.round(f.recommended_replenishment * (params.horizon_hours === 48 ? 1.5 : 1)),
    }));
}

export function getDummyOverview(params: {
  customer_id?: number;
  dark_store_id?: number;
  category?: string;
  sku?: string;
  horizon_hours?: 24 | 48;
}): DashboardOverviewResponse {
  const scopedPreds = filterPredictions({
    customer_id: params.customer_id,
    dark_store_id: params.dark_store_id,
    category: params.category,
    sku: params.sku,
  });
  const activePreds = scopedPreds.filter((p) => p.status === "active");
  const lapsedPreds = scopedPreds.filter((p) => p.status === "lapsed");
  const forecasts = filterForecasts(params);

  const avgConfidence =
    activePreds.length > 0
      ? activePreds.reduce((sum, p) => sum + p.confidence_score, 0) / activePreds.length
      : 0;

  // Build frequency distribution from the currently filtered predictions
  const catMap = new Map<string, { intervals: number[]; count: number }>();
  for (const p of scopedPreds) {
    const entry = catMap.get(p.category) ?? { intervals: [], count: 0 };
    entry.intervals.push(p.average_interval_days);
    entry.count += p.purchase_count;
    catMap.set(p.category, entry);
  }
  const product_frequency_distribution = Array.from(catMap.entries()).map(([cat, data]) => {
    const avgInt =
      data.intervals.reduce((a, b) => a + b, 0) / Math.max(1, data.intervals.length);
    return {
      category: cat,
      avg_interval_days: Number(avgInt.toFixed(1)),
      avg_freq_per_30d: Number((30 / Math.max(1, avgInt)).toFixed(1)),
      prediction_count: data.count,
    };
  });

  return {
    kpis: {
      total_predictions: scopedPreds.length,
      active_predictions: activePreds.length,
      lapsed_predictions: lapsedPreds.length,
      upcoming_in_horizon: activePreds.length,
      avg_confidence: Number(avgConfidence.toFixed(2)),
      critical_skus: forecasts.filter((f) => f.risk_level === "critical").length,
      watch_skus: forecasts.filter((f) => f.risk_level === "watch").length,
      total_recommended_units: forecasts.reduce((s, f) => s + f.recommended_replenishment, 0),
    },
    product_frequency_distribution,
    confidence_distribution: [
      { label: "high", count: scopedPreds.filter((p) => p.confidence_label === "high").length },
      { label: "medium", count: scopedPreds.filter((p) => p.confidence_label === "medium").length },
      { label: "low", count: scopedPreds.filter((p) => p.confidence_label === "low").length },
    ],
    demand_vs_stock: forecasts,
    low_stock_predictions: forecasts.filter((f) => f.risk_level !== "ok"),
    recommended_replenishments: forecasts.filter((f) => f.recommended_replenishment > 0),
  };
}

export function getDummyPredictions(params: {
  customer_id?: number;
  dark_store_id?: number;
  category?: string;
  sku?: string;
  limit?: number;
}): PaginatedPredictionsResponse {
  const items = filterPredictions(params).slice(0, params.limit ?? 50);
  return { total: items.length, limit: params.limit ?? 50, offset: 0, items };
}

export function getDummyProductPattern(productId: number): ProductPatternResponse {
  const prod =
    dummyOptions.products.find((p) => p.id === productId) ?? dummyOptions.products[0];
  return {
    product_id: prod.id,
    sku: prod.sku,
    name: prod.name,
    category: prod.category,
    unit: "1 unit",
    pack_size: 12,
    price_inr: 68,
    is_seasonal: prod.is_seasonal,
    buyer_count: 148,
    active_buyer_count: 131,
    lapsed_buyer_count: 17,
    mean_interval_days: 3.4,
    median_interval_days: 3.0,
    mean_frequency_per_30d: 8.8,
    seasonal_index: prod.is_seasonal ? 1.24 : 1.02,
    interval_distribution: [
      { bucket: "1-2d", count: 44 },
      { bucket: "3-4d", count: 52 },
      { bucket: "5-7d", count: 24 },
      { bucket: "8-14d", count: 11 },
    ],
  };
}

export function getDummyCustomerReminders(customerId: number): CustomerRemindersResponse {
  const customer =
    dummyOptions.customers.find((c) => c.id === customerId) ?? dummyOptions.customers[0];
  const store =
    dummyOptions.dark_stores.find((s) => s.id === customer.primary_dark_store_id) ??
    dummyOptions.dark_stores[0];
  return {
    customer_id: customer.id,
    customer_name: customer.name,
    dark_store_id: store.id,
    dark_store_name: store.name,
    reminders: reminderState[customer.id] ?? [],
    low_confidence_items: allPredictions.filter(
      (p) => p.customer_id === customer.id && p.confidence_label === "low"
    ),
  };
}

export function updateDummyReminder(
  reminderId: number,
  action: "snooze" | "dismiss" | "disable" | "qty",
  value?: number
) {
  for (const cid of Object.keys(reminderState)) {
    const numCid = Number(cid);
    const list = reminderState[numCid];
    const idx = list.findIndex((r) => r.reminder_id === reminderId);
    if (idx !== -1) {
      if (action === "qty" && value !== undefined) {
        list[idx] = { ...list[idx], suggested_quantity: value };
      } else {
        reminderState[numCid] = list.filter((r) => r.reminder_id !== reminderId);
      }
      return;
    }
  }
}

export function addDummyToCart(payload: {
  customer_id: number;
  product_id: number;
  quantity: number;
  reminder_id?: number;
}) {
  const customer =
    dummyOptions.customers.find((c) => c.id === payload.customer_id) ?? dummyOptions.customers[0];
  const prod =
    dummyOptions.products.find((p) => p.id === payload.product_id) ?? dummyOptions.products[0];
  const current = cartState[customer.id] ?? {
    cart_id: 900 + customer.id,
    customer_id: customer.id,
    dark_store_id: customer.primary_dark_store_id,
    items: [],
    total_items: 0,
    subtotal_inr: 0,
  };
  const price = 68;
  const existing = current.items.find((i) => i.product_id === prod.id);
  if (existing) {
    existing.quantity += payload.quantity;
    existing.line_total_inr = existing.quantity * existing.price_inr;
  } else {
    current.items.push({
      product_id: prod.id,
      sku: prod.sku,
      product_name: prod.name,
      unit: "1 unit",
      price_inr: price,
      quantity: payload.quantity,
      source: "predicted_reminder",
      line_total_inr: payload.quantity * price,
    });
  }
  current.total_items = current.items.reduce((s, i) => s + i.quantity, 0);
  current.subtotal_inr = current.items.reduce((s, i) => s + i.line_total_inr, 0);
  cartState[customer.id] = { ...current };
  if (payload.reminder_id) {
    updateDummyReminder(payload.reminder_id, "dismiss");
  }
  return { message: `Added ${prod.name} to cart.`, order_created: false };
}

export function getDummyCart(customerId: number): CustomerCartResponse {
  const customer =
    dummyOptions.customers.find((c) => c.id === customerId) ?? dummyOptions.customers[0];
  return (
    cartState[customer.id] ?? {
      cart_id: 900 + customer.id,
      customer_id: customer.id,
      dark_store_id: customer.primary_dark_store_id,
      items: [],
      total_items: 0,
      subtotal_inr: 0,
    }
  );
}

export function getDummyScenarios(
  scenarioFilter: "all" | "normal" | "demand_surge" | "disruption" | "surge_and_disruption" = "all",
  seed = 100,
  numSeeds = 10
): ScenarioRunResponse {
  const all = [
    {
      scenario: "normal",
      seeds: Array.from({ length: numSeeds }, (_, i) => seed + i),
      num_seeds: numSeeds,
      stores: 3,
      skus: 24,
      riders: 18,
      simulated_orders_stats: stat(548, 19),
      unique_customers_stats: stat(312, 11),
      forecast_lookup_550_orders_ms: stat(1.42, 0.2),
      baseline_stats: modeStats(548, 14.8, 0.842, 0.068, 42.4, 8.2),
      store_level_proactive_stats: modeStats(548, 12.6, 0.905, 0.036, 38.9, 9.4),
      predictive_stats: modeStats(548, 11.2, 0.958, 0.014, 35.8, 10.6),
      delta_stats: {
        avg_delivery_time_pct_change: stat(-24.3, 1.8),
        on_time_sla_pct_change: stat(13.8, 1.2),
        stockout_rate_pct_change: stat(-79.4, 4.1),
        cost_per_order_pct_change: stat(-15.6, 1.5),
      },
      ps_target_pass_count: numSeeds,
      ps_target_pass_rate: 1.0,
      meets_ps_target_majority: true,
    },
    {
      scenario: "demand_surge",
      seeds: Array.from({ length: numSeeds }, (_, i) => seed + i),
      num_seeds: numSeeds,
      stores: 3,
      skus: 24,
      riders: 18,
      simulated_orders_stats: stat(864, 28),
      unique_customers_stats: stat(446, 14),
      forecast_lookup_550_orders_ms: stat(1.56, 0.25),
      baseline_stats: modeStats(864, 18.4, 0.724, 0.142, 48.2, 11.4),
      store_level_proactive_stats: modeStats(864, 15.1, 0.836, 0.072, 42.6, 12.8),
      predictive_stats: modeStats(864, 12.9, 0.924, 0.026, 37.9, 13.9),
      delta_stats: {
        avg_delivery_time_pct_change: stat(-29.9, 2.2),
        on_time_sla_pct_change: stat(27.6, 2.4),
        stockout_rate_pct_change: stat(-81.7, 3.8),
        cost_per_order_pct_change: stat(-21.4, 1.9),
      },
      ps_target_pass_count: numSeeds,
      ps_target_pass_rate: 1.0,
      meets_ps_target_majority: true,
    },
    {
      scenario: "disruption",
      seeds: Array.from({ length: numSeeds }, (_, i) => seed + i),
      num_seeds: numSeeds,
      stores: 3,
      skus: 24,
      riders: 14,
      simulated_orders_stats: stat(540, 16),
      unique_customers_stats: stat(304, 10),
      forecast_lookup_550_orders_ms: stat(1.48, 0.21),
      baseline_stats: modeStats(540, 17.6, 0.761, 0.098, 46.5, 9.8),
      store_level_proactive_stats: modeStats(540, 14.9, 0.848, 0.051, 41.8, 10.9),
      predictive_stats: modeStats(540, 12.8, 0.918, 0.022, 38.2, 11.8),
      delta_stats: {
        avg_delivery_time_pct_change: stat(-27.3, 2.0),
        on_time_sla_pct_change: stat(20.6, 1.9),
        stockout_rate_pct_change: stat(-77.5, 4.5),
        cost_per_order_pct_change: stat(-17.8, 1.7),
      },
      ps_target_pass_count: Math.max(1, numSeeds - 1),
      ps_target_pass_rate: 0.9,
      meets_ps_target_majority: true,
    },
    {
      scenario: "surge_and_disruption",
      seeds: Array.from({ length: numSeeds }, (_, i) => seed + i),
      num_seeds: numSeeds,
      stores: 3,
      skus: 24,
      riders: 14,
      simulated_orders_stats: stat(842, 24),
      unique_customers_stats: stat(432, 16),
      forecast_lookup_550_orders_ms: stat(1.62, 0.28),
      baseline_stats: modeStats(842, 21.2, 0.648, 0.184, 53.4, 13.2),
      store_level_proactive_stats: modeStats(842, 17.4, 0.782, 0.094, 46.1, 14.5),
      predictive_stats: modeStats(842, 14.3, 0.886, 0.038, 40.4, 15.8),
      delta_stats: {
        avg_delivery_time_pct_change: stat(-32.5, 2.5),
        on_time_sla_pct_change: stat(36.7, 2.9),
        stockout_rate_pct_change: stat(-79.3, 3.6),
        cost_per_order_pct_change: stat(-24.3, 2.1),
      },
      ps_target_pass_count: Math.max(1, numSeeds - 1),
      ps_target_pass_rate: 0.9,
      meets_ps_target_majority: true,
    },
  ];
  return {
    base_seed: seed,
    seeds: Array.from({ length: numSeeds }, (_, i) => seed + i),
    num_seeds: numSeeds,
    mode: "all",
    batch_forecast_generation_ms: 18.4,
    scenarios:
      scenarioFilter === "all"
        ? all
        : all.filter((s) => s.scenario === scenarioFilter),
  };
}
