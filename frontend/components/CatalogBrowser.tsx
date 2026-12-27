"use client";

import React, { useEffect, useState } from "react";
import { Search, Star, Clock, ShieldAlert, Plus, ArrowLeft, Flame } from "lucide-react";
import { api, Cart, Dish, Restaurant, UserProfile } from "@/lib/api";

interface CatalogBrowserProps {
  token: string;
  profile: UserProfile;
  onCartChanged: (cart: Cart) => void;
}

export function CatalogBrowser({ token, profile, onCartChanged }: CatalogBrowserProps) {
  const [restaurants, setRestaurants] = useState<Restaurant[]>([]);
  const [selected, setSelected] = useState<{ rest: Restaurant; dishes: Dish[] } | null>(null);
  const [query, setQuery] = useState("");
  const [onlySafe, setOnlySafe] = useState(false);
  const [loading, setLoading] = useState(false);
  const [feedback, setFeedback] = useState<{ ok: boolean; msg: string } | null>(null);

  const loadRestaurants = async (searchQ = query) => {
    setLoading(true);
    setFeedback(null);
    try {
      const list = await api.searchRestaurants(token, {
        city: profile.city,
        query: searchQ || undefined,
        limit: 30,
      });
      setRestaurants(list);
    } catch (e: unknown) {
      setFeedback({ ok: false, msg: e instanceof Error ? e.message : "Failed to load" });
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadRestaurants("");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [profile.city, profile.diet, profile.allergens.join(",")]);

  const openMenu = async (r: Restaurant) => {
    setLoading(true);
    setFeedback(null);
    try {
      const m = await api.getMenu(token, r.id, onlySafe);
      setSelected({ rest: m.restaurant, dishes: m.dishes });
    } catch (e: unknown) {
      setFeedback({ ok: false, msg: e instanceof Error ? e.message : "Failed to open menu" });
    } finally {
      setLoading(false);
    }
  };

  const addToCart = async (dish: Dish) => {
    setFeedback(null);
    try {
      const res = await api.mutateCart(token, { dish_id: dish.id, quantity: 1, mode: "add" });
      onCartChanged(res.cart);
      setFeedback({ ok: res.success, msg: res.message });
    } catch (e: unknown) {
      setFeedback({ ok: false, msg: e instanceof Error ? e.message : "Add failed" });
    }
  };

  return (
    <div className="flex-1 overflow-y-auto p-5 bg-slate-50/70 scrollbar-thin">
      {feedback && (
        <div
          className={`mb-4 p-3 rounded-xl border text-xs font-medium ${
            feedback.ok
              ? "bg-emerald-50 border-emerald-200 text-emerald-800"
              : "bg-rose-50 border-rose-200 text-rose-700"
          }`}
        >
          {feedback.msg}
        </div>
      )}

      {selected ? (
        <div className="space-y-4">
          <button
            onClick={() => setSelected(null)}
            className="inline-flex items-center gap-1.5 text-xs font-semibold text-emerald-700 hover:underline"
          >
            <ArrowLeft className="w-3.5 h-3.5" /> Back to {profile.city} restaurants
          </button>

          <div className="bg-white border border-slate-200 rounded-2xl p-4 shadow-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="text-lg font-bold text-slate-900">{selected.rest.name}</h3>
                <p className="text-xs text-slate-500">
                  {selected.rest.cuisine} · {selected.rest.city} · ETA ~{selected.rest.estimated_eta_minutes} mins ({selected.rest.distance_km} km)
                </p>
              </div>
              <div className="flex items-center gap-2">
                <span className="px-2.5 py-1 rounded-full bg-amber-50 text-amber-800 text-xs font-semibold inline-flex items-center gap-1">
                  <Star className="w-3.5 h-3.5 fill-amber-400 text-amber-400" /> {selected.rest.rating}
                </span>
                <span
                  className={`px-2.5 py-1 rounded-full text-xs font-semibold ${
                    selected.rest.is_open ? "bg-emerald-100 text-emerald-800" : "bg-rose-100 text-rose-700"
                  }`}
                >
                  {selected.rest.is_open ? "Open" : "Closed"}
                </span>
              </div>
            </div>
            <p className="mt-2 text-xs text-slate-500 italic bg-slate-50 p-2 rounded-lg border border-slate-100">
              Catalog description (untrusted data): {selected.rest.description}
            </p>
          </div>

          <div className="grid sm:grid-cols-2 gap-3">
            {selected.dishes.map((d) => (
              <div
                key={d.id}
                className={`p-4 rounded-xl border bg-white flex flex-col justify-between gap-3 ${
                  d.safe_for_user ? "border-slate-200" : "border-rose-200/80 bg-rose-50/20"
                }`}
              >
                <div className="space-y-1.5">
                  <div className="flex items-start justify-between gap-2">
                    <h4 className="font-semibold text-sm text-slate-900">{d.name}</h4>
                    <span className="font-bold text-sm text-slate-900">₹{d.price}</span>
                  </div>
                  <div className="flex flex-wrap gap-1.5 text-[10px] font-medium">
                    <span className="px-2 py-0.5 rounded bg-slate-100 text-slate-700">{d.veg_type}</span>
                    {d.jain_friendly && (
                      <span className="px-2 py-0.5 rounded bg-emerald-100 text-emerald-800">Jain</span>
                    )}
                    <span className="px-2 py-0.5 rounded bg-orange-50 text-orange-700 inline-flex items-center gap-0.5">
                      <Flame className="w-2.5 h-2.5" /> Spice {d.spice_level}/5
                    </span>
                    <span className="px-2 py-0.5 rounded bg-slate-100 text-slate-600">
                      Prep {d.prep_minutes}m
                    </span>
                  </div>
                  {d.allergens && d.allergens.length > 0 && (
                    <div className="text-[11px] text-slate-500">
                      Allergens: {d.allergens.join(", ")}
                    </div>
                  )}
                  {!d.safe_for_user && d.safety_rejection_reason && (
                    <div className="text-[11px] text-rose-700 flex items-start gap-1">
                      <ShieldAlert className="w-3.5 h-3.5 shrink-0 mt-0.5" />
                      <span>{d.safety_rejection_reason}</span>
                    </div>
                  )}
                </div>

                <button
                  onClick={() => addToCart(d)}
                  className={`w-full py-1.5 rounded-lg text-xs font-semibold flex items-center justify-center gap-1 cursor-pointer ${
                    d.safe_for_user && selected.rest.is_open
                      ? "bg-emerald-600 hover:bg-emerald-700 text-white"
                      : "bg-slate-200 text-slate-600 hover:bg-slate-300"
                  }`}
                >
                  <Plus className="w-3.5 h-3.5" /> Add to Cart
                </button>
              </div>
            ))}
          </div>
        </div>
      ) : (
        <div className="space-y-4">
          <div className="flex flex-wrap gap-2 items-center">
            <div className="relative flex-1 min-w-[200px]">
              <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
              <input
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && loadRestaurants(query)}
                placeholder={`Search restaurants or dishes in ${profile.city}...`}
                className="w-full pl-9 pr-3 py-2 text-sm bg-white border border-slate-200 rounded-xl focus:outline-none focus:ring-2 focus:ring-emerald-500"
              />
            </div>
            <label className="flex items-center gap-1.5 text-xs font-medium text-slate-700 bg-white px-3 py-2 rounded-xl border border-slate-200 cursor-pointer">
              <input
                type="checkbox"
                checked={onlySafe}
                onChange={(e) => setOnlySafe(e.target.checked)}
              />
              Safe dishes only
            </label>
            <button
              onClick={() => loadRestaurants(query)}
              className="px-4 py-2 rounded-xl bg-emerald-600 text-white text-xs font-semibold hover:bg-emerald-700"
            >
              Search
            </button>
          </div>

          {loading ? (
            <div className="text-xs text-slate-500 py-8 text-center">Loading restaurants...</div>
          ) : (
            <div className="grid sm:grid-cols-2 gap-3">
              {restaurants.map((r) => (
                <div
                  key={r.id}
                  onClick={() => openMenu(r)}
                  className="bg-white border border-slate-200 hover:border-emerald-400 rounded-2xl p-4 shadow-xs cursor-pointer transition space-y-2"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <h4 className="font-bold text-sm text-slate-900">{r.name}</h4>
                      <p className="text-xs text-slate-500">
                        {r.cuisine} · {r.city}
                      </p>
                    </div>
                    <span
                      className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                        r.is_open ? "bg-emerald-100 text-emerald-800" : "bg-rose-100 text-rose-700"
                      }`}
                    >
                      {r.is_open ? "Open" : "Closed"}
                    </span>
                  </div>
                  <div className="flex items-center gap-3 text-xs text-slate-600">
                    <span className="inline-flex items-center gap-1 font-medium text-amber-700">
                      <Star className="w-3.5 h-3.5 fill-amber-400 text-amber-400" /> {r.rating}
                    </span>
                    <span className="inline-flex items-center gap-1">
                      <Clock className="w-3.5 h-3.5 text-slate-400" /> ~{r.estimated_eta_minutes}m
                    </span>
                    <span>{r.matching_dishes.length} matching safe dishes</span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
