import { apiFetch, buildQueryString } from "../../api/client";
import {
  addDummyToCart,
  dummyOptions,
  getDummyCart,
  getDummyCustomerReminders,
  getDummyOverview,
  getDummyPredictions,
  getDummyProductPattern,
  getDummyScenarios,
  updateDummyReminder,
} from "./dummyData";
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

async function withDummyFallback<T>(
  request: () => Promise<T>,
  fallback: () => T
): Promise<T> {
  try {
    return await request();
  } catch {
    return fallback();
  }
}

export const predictionsApi = {
  getOptions: () =>
    withDummyFallback(
      () => apiFetch<DashboardOptionsResponse>("/api/predictions/dashboard/options"),
      () => dummyOptions
    ),

  getDashboardOverview: (params: {
    customer_id?: number;
    dark_store_id?: number;
    category?: string;
    sku?: string;
    horizon_hours?: 24 | 48;
    horizon_days?: number;
  }) =>
    withDummyFallback(
      () =>
        apiFetch<DashboardOverviewResponse>(
          `/api/predictions/dashboard/overview${buildQueryString(params)}`
        ),
      () => getDummyOverview(params)
    ),

  getUpcomingPredictions: (params: {
    dark_store_id?: number;
    category?: string;
    sku?: string;
    customer_id?: number;
    horizon_days?: number;
    limit?: number;
  }) =>
    withDummyFallback(
      () =>
        apiFetch<PaginatedPredictionsResponse>(
          `/api/predictions/upcoming${buildQueryString(params)}`
        ),
      () => getDummyPredictions(params)
    ),

  getCustomerPredictions: (
    customerId: number,
    params: { category?: string; sku?: string; status?: string; limit?: number } = {}
  ) =>
    withDummyFallback(
      () =>
        apiFetch<PaginatedPredictionsResponse>(
          `/api/predictions/customer/${customerId}${buildQueryString(params)}`
        ),
      () => getDummyPredictions({ customer_id: customerId, ...params })
    ),

  getProductPattern: (productId: number) =>
    withDummyFallback(
      () => apiFetch<ProductPatternResponse>(`/api/predictions/product/${productId}`),
      () => getDummyProductPattern(productId)
    ),

  generatePredictions: (customerId?: number) =>
    withDummyFallback(
      () =>
        apiFetch<{
          total_predictions: number;
          created: number;
          updated: number;
          duration_ms: number;
        }>("/api/predictions/generate", {
          method: "POST",
          body: JSON.stringify({ customer_id: customerId ?? null, generate_reminders: true }),
        }),
      () => ({
        total_predictions: 7,
        created: 2,
        updated: 5,
        duration_ms: 14,
      })
    ),

  generateForecasts: (darkStoreId?: number) =>
    withDummyFallback(
      () =>
        apiFetch<{
          total_forecasts: number;
          critical_count: number;
          watch_count: number;
          duration_ms: number;
        }>("/api/inventory/forecast/generate", {
          method: "POST",
          body: JSON.stringify({ dark_store_id: darkStoreId ?? null }),
        }),
      () => ({
        total_forecasts: 6,
        critical_count: 2,
        watch_count: 3,
        duration_ms: 19,
      })
    ),

  getStoreForecast: (
    darkStoreId: number,
    params: { horizon: 24 | 48; category?: string; sku?: string; risk_level?: string }
  ) =>
    apiFetch<{ total: number; items: InventoryForecastItem[] }>(
      `/api/inventory/forecast/${darkStoreId}${buildQueryString(params)}`
    ),

  getCustomerReminders: (customerId: number) =>
    withDummyFallback(
      () => apiFetch<CustomerRemindersResponse>(`/api/reminders/${customerId}`),
      () => getDummyCustomerReminders(customerId)
    ),

  snoozeReminder: (reminderId: number, days: number) =>
    withDummyFallback(
      () =>
        apiFetch(`/api/reminders/${reminderId}/snooze`, {
          method: "POST",
          body: JSON.stringify({ days }),
        }),
      () => {
        updateDummyReminder(reminderId, "snooze", days);
        return { ok: true };
      }
    ),

  dismissReminder: (reminderId: number) =>
    withDummyFallback(
      () =>
        apiFetch(`/api/reminders/${reminderId}/dismiss`, {
          method: "POST",
        }),
      () => {
        updateDummyReminder(reminderId, "dismiss");
        return { ok: true };
      }
    ),

  disableReminder: (reminderId: number) =>
    withDummyFallback(
      () =>
        apiFetch(`/api/reminders/${reminderId}/disable`, {
          method: "POST",
        }),
      () => {
        updateDummyReminder(reminderId, "disable");
        return { ok: true };
      }
    ),

  updateReminderQuantity: (reminderId: number, quantity: number) =>
    withDummyFallback(
      () =>
        apiFetch(`/api/reminders/${reminderId}/quantity`, {
          method: "PATCH",
          body: JSON.stringify({ quantity }),
        }),
      () => {
        updateDummyReminder(reminderId, "qty", quantity);
        return { ok: true };
      }
    ),

  addPredictedToCart: (payload: {
    customer_id: number;
    product_id: number;
    quantity: number;
    reminder_id?: number;
    confirmed: boolean;
  }) =>
    withDummyFallback(
      () =>
        apiFetch<{ message: string; order_created: boolean }>("/api/cart/add-predicted", {
          method: "POST",
          body: JSON.stringify(payload),
        }),
      () => addDummyToCart(payload)
    ),

  getCustomerCart: (customerId: number) =>
    withDummyFallback(
      () => apiFetch<CustomerCartResponse>(`/api/cart/${customerId}`),
      () => getDummyCart(customerId)
    ),

  getLatestScenarios: () =>
    withDummyFallback(
      () => apiFetch<ScenarioRunResponse>("/api/predictions/scenarios/latest"),
      () => getDummyScenarios("all", 100, 10)
    ),

  runScenarios: (payload: {
    seed: number;
    num_seeds?: number;
    scenario: "all" | "normal" | "demand_surge" | "disruption" | "surge_and_disruption";
    mode?: "all";
  }) =>
    withDummyFallback(
      () =>
        apiFetch<ScenarioRunResponse>("/api/predictions/scenarios/run", {
          method: "POST",
          body: JSON.stringify({ num_seeds: 10, ...payload, mode: "all" }),
        }),
      () => getDummyScenarios(payload.scenario, payload.seed, payload.num_seeds ?? 10)
    ),
};
