import React, { useEffect, useState } from "react";
import {
  cancelOrder,
  clearCart,
  confirmOrder,
  previewOrder,
  removeCartItem,
  updateCartItem,
  processMockPayment,
} from "../services/api";

const ORDER_STEPS = [
  "PLACED",
  "ACCEPTED",
  "PREPARING",
  "OUT_FOR_DELIVERY",
  "DELIVERED",
];

const STATUS_BADGE_STYLES = {
  PLACED: "bg-blue-50 text-blue-700 border-blue-200",
  ACCEPTED: "bg-indigo-50 text-indigo-700 border-indigo-200",
  PREPARING: "bg-amber-50 text-amber-800 border-amber-200",
  OUT_FOR_DELIVERY: "bg-orange-50 text-orange-700 border-orange-200",
  DELIVERED: "bg-emerald-50 text-emerald-700 border-emerald-200",
  CANCELLED: "bg-red-50 text-red-700 border-red-200",
};

const TERMINAL_STATUSES = new Set(["DELIVERED", "CANCELLED"]);

export default function CartSidebar({ token, cart, orders, onRefresh }) {
  const [preview, setPreview] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [paymentMethod, setPaymentMethod] = useState("UPI");
  const [simulateOutcome, setSimulateOutcome] = useState("SUCCESS");
  const [paymentResult, setPaymentResult] = useState(null);
  const [paymentError, setPaymentError] = useState("");
  const [orderNotice, setOrderNotice] = useState("");
  const [orderError, setOrderError] = useState("");
  const [cancellingId, setCancellingId] = useState(null);

  // Poll order status only while at least one non-terminal order exists
  const hasActiveOrders = Boolean(
    orders?.some((o) => !TERMINAL_STATUSES.has(o.status))
  );

  useEffect(() => {
    if (!token || !hasActiveOrders) return undefined;
    const timer = setInterval(() => {
      onRefresh?.();
    }, 5000);
    return () => clearInterval(timer);
  }, [token, hasActiveOrders, onRefresh]);

  const handleCancelOrder = async (orderId) => {
    setOrderNotice("");
    setOrderError("");
    setCancellingId(orderId);
    try {
      await cancelOrder(token, orderId);
      setOrderNotice(`Order #${orderId} cancelled.`);
      await onRefresh?.();
    } catch (err) {
      setOrderError(err.message || "Unable to cancel order.");
    } finally {
      setCancellingId(null);
    }
  };

  const handleQty = async (itemId, nextQty) => {
    setError("");
    setBusy(true);
    try {
      if (nextQty <= 0) {
        await removeCartItem(token, itemId);
      } else {
        await updateCartItem(token, itemId, nextQty);
      }
      setPreview(null);
      setPaymentResult(null);
      await onRefresh();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleClear = async () => {
    setError("");
    setBusy(true);
    try {
      await clearCart(token);
      setPreview(null);
      setPaymentResult(null);
      await onRefresh();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handlePreview = async () => {
    setError("");
    setPaymentError("");
    setPaymentResult(null);
    setBusy(true);
    try {
      const data = await previewOrder(token);
      setPreview(data);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handlePlaceOrder = async () => {
    if (!preview?.confirmation_id) return;

    setError("");
    setPaymentError("");
    setBusy(true);

    try {
      let payment = paymentResult;

      if (!payment || payment.status === "FAILED") {
        payment = await processMockPayment(
          token,
          preview.confirmation_id,
          paymentMethod,
          paymentMethod === "COD" ? "SUCCESS" : simulateOutcome
        );

        setPaymentResult(payment);

        if (payment.status === "FAILED") {
          setPaymentError("Payment failed. Please try again.");
          return;
        }
      }

      await confirmOrder(token, preview.confirmation_id);

      setPreview(null);
      setPaymentResult(null);
      setPaymentError("");
      await onRefresh();
    } catch (err) {
      setPaymentError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const formatAmount = (amount) =>
    `₹${Number(amount || 0).toFixed(2)}`;

  return (
    <div className="space-y-4">
      <div className="bg-white rounded-2xl border border-slate-200 shadow-sm p-4">
        <div className="flex items-center justify-between mb-3">
          <div>
            <h2 className="font-semibold text-slate-800">Live Cart</h2>
            <p className="text-xs text-slate-500">
              {cart?.restaurant_name || cart?.restaurant_id
                ? `Restaurant: ${cart.restaurant_name || cart.restaurant_id}`
                : "No restaurant selected"}
            </p>
          </div>

          {cart?.items?.length > 0 && (
            <button
              type="button"
              disabled={busy}
              onClick={handleClear}
              className="text-xs text-red-600 hover:underline"
            >
              Clear
            </button>
          )}
        </div>

        {error && (
          <div className="mb-3 rounded-lg bg-red-50 border border-red-200 px-3 py-2 text-xs text-red-700">
            {error}
          </div>
        )}

        {!cart?.items?.length ? (
          <p className="text-sm text-slate-400 py-6 text-center">
            Your cart is empty.
          </p>
        ) : (
          <div className="space-y-2.5">
            {cart.items.map((item) => (
              <div
                key={item.id}
                className="flex items-center justify-between border-b border-slate-100 pb-2 text-sm"
              >
                <div className="min-w-0 pr-2">
                  <p className="font-medium text-slate-800 truncate">
                    {item.dish_name}
                  </p>
                  <p className="text-xs text-slate-500">
                    {formatAmount(item.unit_price)} × {item.quantity} ={" "}
                    {formatAmount(item.line_total)}
                  </p>
                </div>

                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => handleQty(item.id, item.quantity - 1)}
                    className="w-6 h-6 rounded border border-slate-300 text-xs hover:bg-slate-100"
                  >
                    -
                  </button>

                  <span className="w-5 text-center text-xs font-medium">
                    {item.quantity}
                  </span>

                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => handleQty(item.id, item.quantity + 1)}
                    className="w-6 h-6 rounded border border-slate-300 text-xs hover:bg-slate-100"
                  >
                    +
                  </button>
                </div>
              </div>
            ))}

            <div className="flex items-center justify-between pt-2 font-semibold text-slate-900">
              <span>Total</span>
              <span>{formatAmount(cart.total_amount)}</span>
            </div>

            {!preview ? (
              <button
                type="button"
                disabled={busy}
                onClick={handlePreview}
                className="w-full mt-2 rounded-xl bg-slate-900 hover:bg-slate-800 text-white py-2 text-sm font-medium transition"
              >
                {busy ? "Loading..." : "Preview Order"}
              </button>
            ) : (
              <div className="mt-3 rounded-xl bg-amber-50 border border-amber-200 p-3 space-y-3 text-xs">
                <div>
                  <p className="font-semibold text-amber-900">
                    Checkout: {preview.restaurant_name}
                  </p>

                  <p className="text-amber-800 mt-1">
                    Total: {formatAmount(preview.total_amount)} · ETA:{" "}
                    {preview.estimated_eta_minutes} mins
                  </p>

                  <p className="font-mono text-[10px] text-amber-700 break-all mt-1">
                    Confirmation ID: {preview.confirmation_id}
                  </p>
                </div>

                {!paymentResult || paymentResult.status === "FAILED" ? (
                  <>
                    <div className="border-t border-amber-200 pt-3">
                      <p className="font-semibold text-amber-900 mb-2">
                        Select Payment Method
                      </p>

                      <div className="grid grid-cols-3 gap-2">
                        {[
                          { id: "UPI", label: "UPI", icon: "📱" },
                          { id: "CARD", label: "Card", icon: "💳" },
                          { id: "COD", label: "Cash", icon: "💵" },
                        ].map((method) => (
                          <button
                            key={method.id}
                            type="button"
                            disabled={busy}
                            onClick={() => {
                              setPaymentMethod(method.id);
                              setPaymentError("");
                            }}
                            className={`rounded-lg border p-2 text-center transition ${
                              paymentMethod === method.id
                                ? "border-orange-500 bg-orange-100 text-orange-900"
                                : "border-amber-200 bg-white text-slate-700"
                            }`}
                          >
                            <span className="block text-lg">{method.icon}</span>
                            <span className="font-medium">{method.label}</span>
                          </button>
                        ))}
                      </div>
                    </div>

                    {paymentMethod !== "COD" && (
                      <div>
                        <label className="block font-medium text-amber-900 mb-1">
                          Simulate Payment Result
                        </label>
                        <select
                          value={simulateOutcome}
                          onChange={(e) => setSimulateOutcome(e.target.value)}
                          disabled={busy}
                          className="w-full rounded-lg border border-amber-300 bg-white p-2 text-slate-800"
                        >
                          <option value="SUCCESS">Successful Payment</option>
                          <option value="FAILURE">Failed Payment</option>
                        </select>
                      </div>
                    )}

                    {paymentError && (
                      <div className="rounded-lg bg-red-50 border border-red-200 p-2 text-red-700">
                        {paymentError}
                      </div>
                    )}

                    <p className="text-[10px] text-amber-800">
                      Demo gateway only. No real money is charged. Do not enter
                      actual card details, CVV or UPI PIN.
                    </p>

                    <button
                      type="button"
                      disabled={busy}
                      onClick={handlePlaceOrder}
                      className="w-full rounded-lg bg-orange-600 hover:bg-orange-700 disabled:opacity-50 text-white py-2 font-medium"
                    >
                      {busy
                        ? "Processing..."
                        : paymentMethod === "COD"
                          ? "Place Order (Cash on Delivery)"
                          : "Pay & Place Order"}
                    </button>
                  </>
                ) : (
                  <div className="space-y-2">
                    <div className="rounded-lg bg-emerald-50 border border-emerald-200 p-3 text-emerald-800">
                      <p className="font-semibold">
                        {paymentResult.status === "PAID"
                          ? "✓ Payment Successful"
                          : "✓ Cash on Delivery Selected"}
                      </p>
                      <p className="mt-1">
                        Method: {paymentResult.method}
                      </p>
                      <p>
                        Amount: {formatAmount(paymentResult.amount)}
                      </p>
                      {paymentResult.transaction_reference && (
                        <p className="break-all mt-1 font-mono text-[10px]">
                          Reference: {paymentResult.transaction_reference}
                        </p>
                      )}
                      <p className="mt-1 text-[10px]">
                        Payment Status: {paymentResult.status}
                      </p>
                    </div>

                    {paymentError && (
                      <div className="rounded-lg bg-red-50 border border-red-200 p-2 text-red-700">
                        {paymentError}
                      </div>
                    )}

                    <button
                      type="button"
                      disabled={busy}
                      onClick={handlePlaceOrder}
                      className="w-full rounded-lg bg-orange-600 hover:bg-orange-700 disabled:opacity-50 text-white py-2 font-medium"
                    >
                      {busy ? "Placing Order..." : "Confirm & Place Order"}
                    </button>
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </div>

      {orders?.length > 0 && (
        <div className="bg-white rounded-2xl border border-slate-200 shadow-sm p-4">
          <div className="flex items-center justify-between mb-3">
            <h3 className="font-semibold text-slate-800 text-sm">
              Recent Orders
            </h3>
            {hasActiveOrders && (
              <span className="text-[11px] text-orange-600 font-medium">
                Live tracking
              </span>
            )}
          </div>

          {orderNotice && (
            <div className="mb-2.5 rounded-lg bg-emerald-50 border border-emerald-200 px-3 py-2 text-xs text-emerald-700">
              {orderNotice}
            </div>
          )}

          {orderError && (
            <div className="mb-2.5 rounded-lg bg-red-50 border border-red-200 px-3 py-2 text-xs text-red-700">
              {orderError}
            </div>
          )}

          <div className="space-y-3">
            {orders.slice(0, 5).map((o) => {
              const isTerminal = TERMINAL_STATUSES.has(o.status);
              const stepIdx = ORDER_STEPS.indexOf(o.status);
              const badgeStyle =
                STATUS_BADGE_STYLES[o.status] ||
                "bg-slate-100 text-slate-700 border-slate-200";

              return (
                <div
                  key={o.id}
                  className="rounded-xl border border-slate-100 bg-slate-50/70 p-3 text-xs space-y-2"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="min-w-0">
                      <span className="font-semibold text-slate-800">
                        Order #{o.id}
                      </span>
                      <span className="block text-[11px] text-slate-500 truncate">
                        {o.restaurant_name || o.restaurant_id}
                      </span>
                    </div>

                    <div className="flex items-center gap-2">
                      <span
                        className={`inline-block px-2 py-0.5 rounded-full border font-medium ${badgeStyle}`}
                      >
                        {o.status.replaceAll("_", " ")}
                      </span>
                      <span className="font-semibold text-slate-700">
                        {formatAmount(o.total_amount)}
                      </span>
                    </div>
                  </div>

                  {o.status !== "CANCELLED" && (
                    <div className="grid grid-cols-5 gap-1 pt-0.5" aria-label="Order progress">
                      {ORDER_STEPS.map((step, idx) => (
                        <div key={step} className="flex flex-col items-center gap-1">
                          <div
                            className={`h-1.5 w-full rounded-full ${
                              stepIdx >= idx ? "bg-orange-500" : "bg-slate-200"
                            }`}
                          />
                        </div>
                      ))}
                    </div>
                  )}

                  {!isTerminal && (
                    <div className="flex justify-end pt-1">
                      <button
                        type="button"
                        disabled={cancellingId === o.id}
                        onClick={() => handleCancelOrder(o.id)}
                        className="text-[11px] px-2.5 py-1 rounded-lg border border-red-200 bg-white text-red-600 hover:bg-red-50 disabled:opacity-50 transition"
                      >
                        {cancellingId === o.id ? "Cancelling..." : "Cancel Order"}
                      </button>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
