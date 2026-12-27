"use client";

import React, { useState } from "react";
import {
  ShoppingBag,
  Trash2,
  Plus,
  Minus,
  ShieldAlert,
  CheckCircle2,
  Clock,
  Truck,
  XCircle,
} from "lucide-react";
import { api, Cart, Order } from "@/lib/api";

interface CartPanelProps {
  token: string;
  cart: Cart | null;
  orders: Order[];
  onCartChanged: (cart: Cart) => void;
  onOrderCreated: (order: Order) => void;
  onOrderUpdated: (order: Order) => void;
}

const STAGES = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"];

export function CartPanel({
  token,
  cart,
  orders,
  onCartChanged,
  onOrderCreated,
  onOrderUpdated,
}: CartPanelProps) {
  const [busy, setBusy] = useState(false);
  const [previewInfo, setPreviewInfo] = useState<{
    confirmation_id: string;
    requires_high_value_confirmation: boolean;
    warnings: string[];
  } | null>(null);
  const [hvAcknowledged, setHvAcknowledged] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const updateQty = async (dishId: string, newQty: number) => {
    setBusy(true);
    setError(null);
    setPreviewInfo(null);
    setHvAcknowledged(false);
    try {
      const res = await api.mutateCart(token, {
        dish_id: dishId,
        quantity: Math.max(0, newQty),
        mode: newQty <= 0 ? "remove" : "set",
      });
      onCartChanged(res.cart);
      if (!res.success) setError(res.message);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Cart update failed");
    } finally {
      setBusy(false);
    }
  };

  const handleClear = async () => {
    setBusy(true);
    setError(null);
    setPreviewInfo(null);
    try {
      const updated = await api.clearCart(token);
      onCartChanged(updated);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Clear cart failed");
    } finally {
      setBusy(false);
    }
  };

  const handlePreview = async () => {
    setBusy(true);
    setError(null);
    setHvAcknowledged(false);
    try {
      const res = await api.previewOrder(token);
      onCartChanged(res.cart);
      if (!res.success || !res.confirmation_id) {
        setError(res.message);
        setPreviewInfo(null);
      } else {
        setPreviewInfo({
          confirmation_id: res.confirmation_id,
          requires_high_value_confirmation: res.requires_high_value_confirmation,
          warnings: res.warnings,
        });
      }
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Preview failed");
    } finally {
      setBusy(false);
    }
  };

  const handlePlaceOrder = async () => {
    if (!previewInfo) return;
    setBusy(true);
    setError(null);
    try {
      const res = await api.placeOrder(
        token,
        previewInfo.confirmation_id,
        previewInfo.requires_high_value_confirmation ? hvAcknowledged : false
      );
      if (!res.success || !res.order) {
        setError(res.message);
      } else {
        setPreviewInfo(null);
        setHvAcknowledged(false);
        onOrderCreated(res.order);
        const freshCart = await api.getCart(token);
        onCartChanged(freshCart);
      }
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Order failed");
    } finally {
      setBusy(false);
    }
  };

  const handleCancelOrder = async (orderId: string) => {
    setBusy(true);
    setError(null);
    try {
      const res = await api.cancelOrder(token, orderId);
      if (res.order) onOrderUpdated(res.order);
      if (!res.success) setError(res.message);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Cancel failed");
    } finally {
      setBusy(false);
    }
  };

  const activeOrder = orders[0];

  return (
    <div className="flex flex-col h-full bg-white border-l border-slate-200">
      {/* Cart Section */}
      <div className="p-4 border-b border-slate-200 flex items-center justify-between">
        <div className="flex items-center gap-2 font-bold text-slate-900 text-sm">
          <ShoppingBag className="w-4 h-4 text-emerald-600" />
          <span>Live Cart</span>
          {cart && cart.item_count > 0 && (
            <span className="px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800 text-xs font-semibold">
              {cart.item_count}
            </span>
          )}
        </div>
        {cart && cart.item_count > 0 && (
          <button
            onClick={handleClear}
            disabled={busy}
            className="text-xs text-slate-400 hover:text-rose-600 flex items-center gap-1"
          >
            <Trash2 className="w-3.5 h-3.5" /> Clear
          </button>
        )}
      </div>

      <div className="flex-1 overflow-y-auto p-4 space-y-4 scrollbar-thin">
        {!cart || cart.items.length === 0 ? (
          <div className="text-center py-8 px-3 border border-dashed border-slate-200 rounded-xl bg-slate-50/50">
            <ShoppingBag className="w-8 h-8 text-slate-300 mx-auto mb-2" />
            <p className="text-xs font-medium text-slate-600">Your cart is empty</p>
            <p className="text-[11px] text-slate-400 mt-1">
              Ask Genie to find dishes or add items from the restaurant browser.
            </p>
          </div>
        ) : (
          <div className="space-y-3">
            <div className="flex items-center justify-between text-xs">
              <span className="font-semibold text-slate-800">{cart.restaurant_name}</span>
              {cart.estimated_eta_minutes && (
                <span className="inline-flex items-center gap-1 text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded-full font-medium">
                  <Clock className="w-3 h-3" /> {cart.estimated_eta_minutes} mins
                </span>
              )}
            </div>

            <div className="divide-y divide-slate-100 border border-slate-200 rounded-xl bg-white">
              {cart.items.map((item) => (
                <div key={item.dish_id} className="p-3 flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="text-xs font-semibold text-slate-900 truncate">{item.dish_name}</div>
                    <div className="text-[11px] text-slate-500">
                      ₹{item.unit_price} · {item.veg_type}
                      {item.jain_friendly ? " · Jain" : ""}
                    </div>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <div className="inline-flex items-center border border-slate-200 rounded-lg bg-slate-50">
                      <button
                        onClick={() => updateQty(item.dish_id, item.quantity - 1)}
                        disabled={busy}
                        className="p-1 hover:bg-slate-200/70 rounded-l-lg"
                      >
                        <Minus className="w-3 h-3" />
                      </button>
                      <span className="px-2 text-xs font-semibold">{item.quantity}</span>
                      <button
                        onClick={() => updateQty(item.dish_id, item.quantity + 1)}
                        disabled={busy}
                        className="p-1 hover:bg-slate-200/70 rounded-r-lg"
                      >
                        <Plus className="w-3 h-3" />
                      </button>
                    </div>
                    <span className="text-xs font-semibold text-slate-800 w-12 text-right">
                      ₹{item.line_total}
                    </span>
                  </div>
                </div>
              ))}
            </div>

            <div className="p-3 rounded-xl bg-slate-50 border border-slate-200 space-y-1.5 text-xs">
              <div className="flex justify-between text-slate-600">
                <span>Subtotal</span>
                <span>₹{cart.subtotal}</span>
              </div>
              <div className="flex justify-between text-slate-600">
                <span>Delivery &amp; Platform Fees</span>
                <span className="text-emerald-700 font-medium">₹{cart.fees.total_fees}</span>
              </div>
              <div className="flex justify-between font-bold text-slate-900 pt-1.5 border-t border-slate-200 text-sm">
                <span>Total</span>
                <span>₹{cart.total_amount}</span>
              </div>
            </div>

            {cart.exceeds_high_value_threshold && (
              <div className="p-2.5 rounded-lg bg-amber-50 border border-amber-200 text-[11px] text-amber-800 flex gap-2">
                <ShieldAlert className="w-4 h-4 shrink-0 text-amber-600" />
                <span>Order exceeds ₹2,000. Explicit secondary confirmation required before placing.</span>
              </div>
            )}

            {!previewInfo ? (
              <button
                onClick={handlePreview}
                disabled={busy}
                className="w-full py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold shadow-sm cursor-pointer"
              >
                {busy ? "Validating..." : "Preview Order & Get Confirmation ID"}
              </button>
            ) : (
              <div className="p-3 rounded-xl border border-emerald-200 bg-emerald-50/70 space-y-2.5">
                <div className="text-[11px] font-mono text-emerald-900">
                  Confirmation ID: <span className="font-bold">{previewInfo.confirmation_id}</span>
                </div>
                {previewInfo.requires_high_value_confirmation && (
                  <label className="flex items-start gap-2 text-[11px] text-amber-900 bg-amber-50 p-2 rounded border border-amber-200 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={hvAcknowledged}
                      onChange={(e) => setHvAcknowledged(e.target.checked)}
                      className="mt-0.5"
                    />
                    <span>I explicitly confirm placing this high-value order over ₹2,000.</span>
                  </label>
                )}
                <button
                  onClick={handlePlaceOrder}
                  disabled={busy || (previewInfo.requires_high_value_confirmation && !hvAcknowledged)}
                  className="w-full py-2 rounded-lg bg-emerald-700 hover:bg-emerald-800 disabled:opacity-50 text-white text-xs font-semibold cursor-pointer"
                >
                  Confirm &amp; Place Order (₹{cart.total_amount})
                </button>
              </div>
            )}
          </div>
        )}

        {error && (
          <div className="p-2.5 rounded-lg bg-rose-50 border border-rose-200 text-xs text-rose-700">
            {error}
          </div>
        )}

        {/* Active / Recent Order Lifecycle Tracker */}
        {activeOrder && (
          <div className="pt-4 border-t border-slate-200 space-y-3">
            <div className="flex items-center justify-between">
              <span className="text-xs font-bold text-slate-900 flex items-center gap-1.5">
                <Truck className="w-4 h-4 text-emerald-600" />
                Live Order Tracker
              </span>
              <span
                className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                  activeOrder.status === "CANCELLED"
                    ? "bg-rose-100 text-rose-700"
                    : activeOrder.status === "DELIVERED"
                    ? "bg-emerald-100 text-emerald-800"
                    : "bg-amber-100 text-amber-800"
                }`}
              >
                {activeOrder.status}
              </span>
            </div>

            <div className="p-3 rounded-xl border border-slate-200 bg-slate-50/70 space-y-2.5 text-xs">
              <div className="flex justify-between">
                <span className="font-semibold text-slate-900">{activeOrder.restaurant_name}</span>
                <span className="font-semibold">₹{activeOrder.total_amount}</span>
              </div>
              <div className="text-[11px] font-mono text-slate-500 truncate">ID: {activeOrder.id}</div>

              {activeOrder.status !== "CANCELLED" && (
                <div className="flex items-center justify-between gap-1 pt-1">
                  {STAGES.map((st, idx) => {
                    const currentIdx = STAGES.indexOf(activeOrder.status);
                    const done = currentIdx >= idx;
                    return (
                      <div key={st} className="flex-1 flex flex-col items-center gap-1">
                        <div
                          className={`h-1.5 w-full rounded-full ${
                            done ? "bg-emerald-600" : "bg-slate-200"
                          }`}
                        />
                        <span className="text-[9px] text-slate-500 text-center leading-tight">
                          {st.replace(/_/g, " ")}
                        </span>
                      </div>
                    );
                  })}
                </div>
              )}

              <div className="space-y-1 pt-1 border-t border-slate-200/70">
                {activeOrder.events.slice(-3).map((ev, i) => (
                  <div key={i} className="flex items-center gap-1.5 text-[11px] text-slate-600">
                    <CheckCircle2 className="w-3 h-3 text-emerald-600 shrink-0" />
                    <span className="font-medium">{ev.status}:</span>
                    <span className="truncate">{ev.note}</span>
                  </div>
                ))}
              </div>

              {["PLACED", "ACCEPTED", "PREPARING"].includes(activeOrder.status) && (
                <button
                  onClick={() => handleCancelOrder(activeOrder.id)}
                  disabled={busy}
                  className="w-full mt-1 py-1.5 rounded-lg border border-rose-200 text-rose-700 hover:bg-rose-50 text-[11px] font-semibold flex items-center justify-center gap-1 cursor-pointer"
                >
                  <XCircle className="w-3.5 h-3.5" /> Cancel Order
                </button>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
