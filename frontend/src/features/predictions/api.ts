import { apiFetch, buildQueryString } from "../../api/client";
import type {
  CustomerCartResponse,
  CustomerRemindersResponse,
  DashboardOptionsResponse,
  DashboardOverviewResponse,
  InventoryForecastItem,
  PaginatedPredictionsResponse,
  ProductPatternResponse,
  ScenarioRunResponse,
} from "./types";

export const predictionsApi = {
  getOptions: () => apiFetch<DashboardOptionsResponse>("/api/predictions/dashboard/options"),

  getDashboardOverview: (params: {
    customer_id?: number;
    dark_store_id?: number;
    category?: string;
    sku?: string;
    horizon_hours?: 24 | 48;
    horizon_days?: number;
  }) =>
    apiFetch<DashboardOverviewResponse>(
      `/api/predictions/dashboard/overview${buildQueryString(params)}`
    ),

  getUpcomingPredictions: (params: {
    dark_store_id?: number;
    category?: string;
    sku?: string;
    customer_id?: number;
    horizon_days?: number;
    limit?: number;
  }) =>
    apiFetch<PaginatedPredictionsResponse>(
      `/api/predictions/upcoming${buildQueryString(params)}`
    ),

  getCustomerPredictions: (
    customerId: number,
    params: { category?: string; sku?: string; status?: string; limit?: number } = {}
  ) =>
    apiFetch<PaginatedPredictionsResponse>(
      `/api/predictions/customer/${customerId}${buildQueryString(params)}`
    ),

  getProductPattern: (productId: number) =>
    apiFetch<ProductPatternResponse>(`/api/predictions/product/${productId}`),

  generatePredictions: (customerId?: number) =>
    apiFetch<{
      total_predictions: number;
      created: number;
      updated: number;
      duration_ms: number;
    }>("/api/predictions/generate", {
      method: "POST",
      body: JSON.stringify({ customer_id: customerId ?? null, generate_reminders: true }),
    }),

  generateForecasts: (darkStoreId?: number) =>
    apiFetch<{
      total_forecasts: number;
      critical_count: number;
      watch_count: number;
      duration_ms: number;
    }>("/api/inventory/forecast/generate", {
      method: "POST",
      body: JSON.stringify({ dark_store_id: darkStoreId ?? null }),
    }),

  getStoreForecast: (
    darkStoreId: number,
    params: { horizon: 24 | 48; category?: string; sku?: string; risk_level?: string }
  ) =>
    apiFetch<{ total: number; items: InventoryForecastItem[] }>(
      `/api/inventory/forecast/${darkStoreId}${buildQueryString(params)}`
    ),

  getCustomerReminders: (customerId: number) =>
    apiFetch<CustomerRemindersResponse>(`/api/reminders/${customerId}`),

  snoozeReminder: (reminderId: number, days: number) =>
    apiFetch(`/api/reminders/${reminderId}/snooze`, {
      method: "POST",
      body: JSON.stringify({ days }),
    }),

  dismissReminder: (reminderId: number) =>
    apiFetch(`/api/reminders/${reminderId}/dismiss`, {
      method: "POST",
    }),

  disableReminder: (reminderId: number) =>
    apiFetch(`/api/reminders/${reminderId}/disable`, {
      method: "POST",
    }),

  updateReminderQuantity: (reminderId: number, quantity: number) =>
    apiFetch(`/api/reminders/${reminderId}/quantity`, {
      method: "PATCH",
      body: JSON.stringify({ quantity }),
    }),

  addPredictedToCart: (payload: {
    customer_id: number;
    product_id: number;
    quantity: number;
    reminder_id?: number;
    confirmed: boolean;
  }) =>
    apiFetch<{ message: string; order_created: boolean }>("/api/cart/add-predicted", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getCustomerCart: (customerId: number) =>
    apiFetch<CustomerCartResponse>(`/api/cart/${customerId}`),

  getLatestScenarios: () =>
    apiFetch<ScenarioRunResponse>("/api/predictions/scenarios/latest"),

  runScenarios: (payload: {
    seed: number;
    num_seeds?: number;
    scenario: "all" | "normal" | "demand_surge" | "disruption" | "surge_and_disruption";
    mode?: "all";
  }) =>
    apiFetch<ScenarioRunResponse>("/api/predictions/scenarios/run", {
      method: "POST",
      body: JSON.stringify({ num_seeds: 10, ...payload, mode: "all" }),
    }),
};
