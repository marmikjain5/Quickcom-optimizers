import React, { useCallback, useEffect, useState } from "react";
import {
  BellOff,
  BellRing,
  Check,
  Clock,
  Minus,
  Plus,
  RefreshCw,
  ShoppingCart,
  X,
} from "lucide-react";
import { predictionsApi } from "../api";
import type {
  CustomerCartResponse,
  CustomerOption,
  CustomerRemindersResponse,
  ReminderItem,
} from "../types";
import {
  AvailabilityBadge,
  ConfidenceBadge,
  SectionStateWrapper,
} from "../components/StatusBadges";

export const CustomerRemindersPage: React.FC = () => {
  const [customers, setCustomers] = useState<CustomerOption[]>([]);
  const [selectedCustomerId, setSelectedCustomerId] = useState<number | null>(null);
  const [data, setData] = useState<CustomerRemindersResponse | null>(null);
  const [cart, setCart] = useState<CustomerCartResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ type: "ok" | "err"; text: string } | null>(null);
  const [confirmTarget, setConfirmTarget] = useState<ReminderItem | null>(null);
  const [customSnoozeDays, setCustomSnoozeDays] = useState<Record<number, number>>({});
  const [refreshing, setRefreshing] = useState(false);

  useEffect(() => {
    predictionsApi
      .getOptions()
      .then((opts) => {
        setCustomers(opts.customers);
        if (opts.customers.length > 0) {
          setSelectedCustomerId(opts.customers[0].id);
        }
      })
      .catch((err) => setError(err.message || "Failed to load customers"));
  }, []);

  const loadCustomerView = useCallback(async () => {
    if (selectedCustomerId === null) return;
    setLoading(true);
    setError(null);
    try {
      const [remRes, cartRes] = await Promise.all([
        predictionsApi.getCustomerReminders(selectedCustomerId),
        predictionsApi.getCustomerCart(selectedCustomerId),
      ]);
      setData(remRes);
      setCart(cartRes);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to load reminders");
    } finally {
      setLoading(false);
    }
  }, [selectedCustomerId]);

  useEffect(() => {
    loadCustomerView();
  }, [loadCustomerView]);

  const handleGenerateForCustomer = async () => {
    if (selectedCustomerId === null) return;
    setRefreshing(true);
    setFeedback(null);
    try {
      await predictionsApi.generatePredictions(selectedCustomerId);
      await loadCustomerView();
      setFeedback({ type: "ok", text: "Refreshed predictions and reminders for customer." });
    } catch (err: unknown) {
      setFeedback({
        type: "err",
        text: err instanceof Error ? err.message : "Failed to refresh reminders",
      });
    } finally {
      setRefreshing(false);
    }
  };

  const handleStepQuantity = async (rem: ReminderItem, delta: number) => {
    const nextQty = Math.max(1, Math.min(50, rem.suggested_quantity + delta));
    if (nextQty === rem.suggested_quantity) return;
    setFeedback(null);
    try {
      await predictionsApi.updateReminderQuantity(rem.reminder_id, nextQty);
      await loadCustomerView();
      setFeedback({
        type: "ok",
        text: `Saved default suggested quantity (${nextQty}) for ${rem.product_name}.`,
      });
    } catch (err: unknown) {
      setFeedback({
        type: "err",
        text: err instanceof Error ? err.message : "Could not update quantity",
      });
    }
  };

  const handleSnooze = async (rem: ReminderItem, days: number) => {
    setFeedback(null);
    try {
      await predictionsApi.snoozeReminder(rem.reminder_id, days);
      await loadCustomerView();
      setFeedback({
        type: "ok",
        text: `Snoozed ${rem.product_name} reminder for ${days} day(s).`,
      });
    } catch (err: unknown) {
      setFeedback({
        type: "err",
        text: err instanceof Error ? err.message : "Could not snooze reminder",
      });
    }
  };

  const handleDismiss = async (rem: ReminderItem) => {
    setFeedback(null);
    try {
      await predictionsApi.dismissReminder(rem.reminder_id);
      await loadCustomerView();
      setFeedback({ type: "ok", text: `Dismissed reminder for ${rem.product_name}.` });
    } catch (err: unknown) {
      setFeedback({
        type: "err",
        text: err instanceof Error ? err.message : "Could not dismiss reminder",
      });
    }
  };

  const handleDisable = async (rem: ReminderItem) => {
    setFeedback(null);
    try {
      await predictionsApi.disableReminder(rem.reminder_id);
      await loadCustomerView();
      setFeedback({
        type: "ok",
        text: `Disabled future reminders for ${rem.product_name}.`,
      });
    } catch (err: unknown) {
      setFeedback({
        type: "err",
        text: err instanceof Error ? err.message : "Could not disable reminders",
      });
    }
  };

  const handleConfirmAddToCart = async () => {
    if (!confirmTarget) return;
    setFeedback(null);
    try {
      const res = await predictionsApi.addPredictedToCart({
        customer_id: confirmTarget.customer_id,
        product_id: confirmTarget.product_id,
        quantity: confirmTarget.suggested_quantity,
        reminder_id: confirmTarget.reminder_id,
        confirmed: true,
      });
      setConfirmTarget(null);
      await loadCustomerView();
      setFeedback({ type: "ok", text: res.message });
    } catch (err: unknown) {
      setConfirmTarget(null);
      setFeedback({
        type: "err",
        text: err instanceof Error ? err.message : "Failed to add to cart",
      });
    }
  };

  return (
    <div className="space-y-6">
      {/* Header & Customer Switcher */}
      <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4 bg-white rounded-2xl border border-slate-200 p-5 shadow-xs">
        <div>
          <h1 className="text-2xl font-bold text-slate-900 tracking-tight">
            Customer Restock Reminders
          </h1>
          <p className="text-sm text-slate-600">
            Opt-in predictions with explicit customer confirmation required to add items to cart
            (never auto-orders).
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Select customer"
            value={selectedCustomerId ?? ""}
            onChange={(e) => setSelectedCustomerId(Number(e.target.value))}
            className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm font-medium"
          >
            {customers.map((c) => (
              <option key={c.id} value={c.id}>
                #{c.id} {c.name} ({c.segment_tag?.replace(/_/g, " ") || "customer"})
              </option>
            ))}
          </select>

          <button
            type="button"
            onClick={handleGenerateForCustomer}
            disabled={refreshing || selectedCustomerId === null}
            className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl bg-indigo-600 text-white text-sm font-semibold hover:bg-indigo-700 disabled:opacity-60"
          >
            <RefreshCw className={`w-4 h-4 ${refreshing ? "animate-spin" : ""}`} />
            Refresh
          </button>
        </div>
      </div>

      {feedback && (
        <div
          className={`px-4 py-3 rounded-xl border text-sm font-medium ${
            feedback.type === "ok"
              ? "bg-emerald-50 border-emerald-200 text-emerald-900"
              : "bg-rose-50 border-rose-200 text-rose-900"
          }`}
        >
          {feedback.text}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 items-start">
        {/* Reminders List */}
        <div className="lg:col-span-2 space-y-6">
          <section className="bg-white rounded-2xl border border-slate-200 p-5 shadow-xs space-y-4">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <BellRing className="w-5 h-5 text-indigo-600" />
                <h2 className="text-lg font-bold text-slate-900">
                  Upcoming Reminders {data ? `for ${data.customer_name}` : ""}
                </h2>
              </div>
              {data && (
                <span className="text-xs text-slate-500">Store: {data.dark_store_name}</span>
              )}
            </div>

            <SectionStateWrapper
              loading={loading}
              error={error}
              empty={!data || data.reminders.length === 0}
              emptyText="No active reminders due for this customer right now."
              onRetry={loadCustomerView}
            >
              <div className="space-y-4">
                {(data?.reminders || []).map((rem) => (
                  <article
                    key={rem.reminder_id}
                    className="rounded-xl border border-slate-200 p-4 flex flex-col sm:flex-row gap-4 hover:border-indigo-200 transition-colors"
                  >
                    <img
                      src={rem.image_url || `/products/${rem.category}.svg`}
                      alt={rem.product_name}
                      className="w-16 h-16 rounded-xl border border-slate-200 bg-slate-50 object-contain shrink-0"
                    />
                    <div className="flex-1 space-y-2">
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div>
                          <h3 className="font-semibold text-slate-900">{rem.product_name}</h3>
                          <p className="text-xs text-slate-500">
                            {rem.unit} · ₹{rem.price_inr.toFixed(0)} · Last bought:{" "}
                            {rem.last_purchase_date || "—"} · Predicted:{" "}
                            <span className="font-semibold text-indigo-700">
                              {rem.predicted_next_purchase}
                            </span>
                          </p>
                        </div>
                        <div className="flex flex-wrap items-center gap-1.5">
                          <ConfidenceBadge
                            label={rem.confidence_label}
                            score={rem.confidence_score}
                          />
                          <AvailabilityBadge
                            status={rem.availability_status}
                            units={rem.available_units}
                          />
                        </div>
                      </div>

                      <p className="text-sm text-slate-700 bg-slate-50 rounded-lg px-3 py-2 border border-slate-100">
                        {rem.message}
                        {rem.status === "snoozed" && rem.snoozed_until && (
                          <span className="block text-xs text-amber-700 font-medium mt-1">
                            Snoozed until {rem.snoozed_until}
                          </span>
                        )}
                      </p>

                      {/* Quantity Stepper + Actions */}
                      <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
                        <div className="flex items-center gap-2">
                          <span className="text-xs font-medium text-slate-600">Suggested Qty:</span>
                          <div className="inline-flex items-center rounded-lg border border-slate-300 bg-white">
                            <button
                              type="button"
                              aria-label="Decrease quantity"
                              onClick={() => handleStepQuantity(rem, -1)}
                              className="p-1.5 text-slate-600 hover:bg-slate-100 rounded-l-lg"
                            >
                              <Minus className="w-3.5 h-3.5" />
                            </button>
                            <span className="px-3 text-sm font-semibold">
                              {rem.suggested_quantity}
                            </span>
                            <button
                              type="button"
                              aria-label="Increase quantity"
                              onClick={() => handleStepQuantity(rem, 1)}
                              className="p-1.5 text-slate-600 hover:bg-slate-100 rounded-r-lg"
                            >
                              <Plus className="w-3.5 h-3.5" />
                            </button>
                          </div>
                        </div>

                        <div className="flex flex-wrap items-center gap-2">
                          <button
                            type="button"
                            disabled={rem.availability_status === "out_of_stock"}
                            onClick={() => setConfirmTarget(rem)}
                            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-indigo-600 text-white text-xs font-semibold hover:bg-indigo-700 disabled:opacity-50"
                          >
                            <ShoppingCart className="w-3.5 h-3.5" />
                            Add to Cart
                          </button>

                          <button
                            type="button"
                            onClick={() => handleSnooze(rem, 1)}
                            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-slate-300 text-xs font-medium text-slate-700 hover:bg-slate-50"
                          >
                            <Clock className="w-3.5 h-3.5" />
                            Snooze 1d
                          </button>

                          <button
                            type="button"
                            onClick={() => handleSnooze(rem, 3)}
                            className="px-2.5 py-1.5 rounded-lg border border-slate-300 text-xs font-medium text-slate-700 hover:bg-slate-50"
                          >
                            3d
                          </button>

                          <div className="inline-flex items-center gap-1">
                            <input
                              type="number"
                              min={1}
                              max={30}
                              aria-label="Custom snooze days"
                              value={customSnoozeDays[rem.reminder_id] ?? 2}
                              onChange={(e) =>
                                setCustomSnoozeDays((prev) => ({
                                  ...prev,
                                  [rem.reminder_id]: Math.max(1, Number(e.target.value) || 1),
                                }))
                              }
                              className="w-12 rounded-lg border border-slate-300 px-1.5 py-1 text-xs text-center"
                            />
                            <button
                              type="button"
                              onClick={() =>
                                handleSnooze(rem, customSnoozeDays[rem.reminder_id] ?? 2)
                              }
                              className="px-2 py-1.5 rounded-lg border border-slate-300 text-xs font-medium text-slate-700 hover:bg-slate-50"
                            >
                              Set
                            </button>
                          </div>

                          <button
                            type="button"
                            onClick={() => handleDismiss(rem)}
                            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-slate-300 text-xs font-medium text-slate-600 hover:bg-slate-100"
                          >
                            <X className="w-3.5 h-3.5" />
                            Dismiss
                          </button>

                          <button
                            type="button"
                            onClick={() => handleDisable(rem)}
                            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-rose-200 text-xs font-medium text-rose-700 hover:bg-rose-50"
                          >
                            <BellOff className="w-3.5 h-3.5" />
                            Disable
                          </button>
                        </div>
                      </div>
                    </div>
                  </article>
                ))}
              </div>
            </SectionStateWrapper>
          </section>

          {/* Low-Confidence Items Clearly Flagged */}
          <section className="bg-white rounded-2xl border border-slate-200 p-5 shadow-xs space-y-3">
            <div>
              <h2 className="text-base font-bold text-slate-900">
                Low-Confidence Early Signals (No Reminder Sent)
              </h2>
              <p className="text-xs text-slate-500">
                Products with insufficient or irregular history (confidence &lt; 40%) are surfaced
                transparently without sending push reminders.
              </p>
            </div>
            {data && data.low_confidence_items.length > 0 ? (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                {data.low_confidence_items.map((item) => (
                  <div
                    key={item.prediction_id}
                    className="rounded-xl border border-orange-200 bg-orange-50/40 p-3 text-xs space-y-1"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold text-slate-900">{item.product_name}</span>
                      <span className="px-2 py-0.5 rounded-full bg-orange-100 text-orange-800 font-semibold">
                        Low Confidence
                      </span>
                    </div>
                    <div className="text-slate-600">
                      Est. next: {item.predicted_next_purchase} · {item.explanation}
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-xs text-slate-500">No low-confidence items for this customer.</p>
            )}
          </section>
        </div>

        {/* Live Cart Preview */}
        <aside className="bg-white rounded-2xl border border-slate-200 p-5 shadow-xs space-y-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <ShoppingCart className="w-5 h-5 text-indigo-600" />
              <h2 className="text-lg font-bold text-slate-900">Active Cart</h2>
            </div>
            <span className="text-xs font-semibold px-2 py-0.5 rounded-full bg-indigo-50 text-indigo-700">
              {cart?.total_items ?? 0} items
            </span>
          </div>

          {cart && cart.items.length > 0 ? (
            <div className="space-y-3">
              {cart.items.map((ci) => (
                <div
                  key={ci.product_id}
                  className="flex items-center justify-between gap-2 text-sm border-b border-slate-100 pb-2"
                >
                  <div>
                    <div className="font-medium text-slate-900">{ci.product_name}</div>
                    <div className="text-xs text-slate-500">
                      {ci.quantity} × ₹{ci.price_inr.toFixed(0)} · {ci.source.replace("_", " ")}
                    </div>
                  </div>
                  <div className="font-semibold text-slate-900">
                    ₹{ci.line_total_inr.toFixed(0)}
                  </div>
                </div>
              ))}
              <div className="pt-1 flex items-center justify-between font-bold text-slate-900">
                <span>Subtotal</span>
                <span>₹{cart.subtotal_inr.toFixed(0)}</span>
              </div>
              <p className="text-xs text-slate-500">
                Items sit in cart awaiting manual checkout — predictions never place orders.
              </p>
            </div>
          ) : (
            <p className="text-sm text-slate-500 py-4 text-center border border-dashed border-slate-200 rounded-xl">
              Cart is empty. Confirm a reminder to add items here.
            </p>
          )}
        </aside>
      </div>

      {/* Explicit Confirmation Modal */}
      {confirmTarget && (
        <div
          role="dialog"
          aria-modal="true"
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4"
        >
          <div className="bg-white rounded-2xl max-w-md w-full p-6 space-y-4 shadow-xl border border-slate-200">
            <h3 className="text-lg font-bold text-slate-900">Confirm Add to Cart</h3>
            <p className="text-sm text-slate-600">
              Add{" "}
              <span className="font-semibold text-slate-900">
                {confirmTarget.suggested_quantity} × {confirmTarget.product_name}
              </span>{" "}
              (₹{(confirmTarget.suggested_quantity * confirmTarget.price_inr).toFixed(0)}) to your
              cart?
            </p>
            <div className="text-xs text-indigo-800 bg-indigo-50 border border-indigo-200 rounded-lg p-3">
              Customer confirmation required: this adds the item to your cart only. No order is
              placed and no payment is charged.
            </div>
            <div className="flex items-center justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setConfirmTarget(null)}
                className="px-4 py-2 rounded-xl border border-slate-300 text-sm font-medium text-slate-700 hover:bg-slate-50"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleConfirmAddToCart}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-indigo-600 text-white text-sm font-semibold hover:bg-indigo-700"
              >
                <Check className="w-4 h-4" />
                Confirm Add to Cart
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
