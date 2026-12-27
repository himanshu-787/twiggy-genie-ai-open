"use client";

import React, { useState } from "react";
import { ShieldCheck, Sparkles, UserPlus, LogIn, Zap } from "lucide-react";
import { api, UserProfile } from "@/lib/api";

interface AuthModalProps {
  onAuthenticated: (token: string, profile: UserProfile) => void;
}

const CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"];
const ALLERGEN_OPTIONS = ["peanut", "tree_nut", "dairy", "egg", "gluten", "soy", "shellfish"];

export function AuthModal({ onAuthenticated }: AuthModalProps) {
  const [mode, setMode] = useState<"demo" | "login" | "register">("demo");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Login / Register state
  const [name, setName] = useState("Himanshu");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [city, setCity] = useState("Bengaluru");
  const [address, setAddress] = useState("Indiranagar, Bengaluru");
  const [diet, setDiet] = useState<"veg" | "jain" | "eggetarian" | "nonveg">("veg");
  const [allergens, setAllergens] = useState<string[]>(["peanut"]);
  const [budget, setBudget] = useState<string>("500");

  const toggleAllergen = (a: string) => {
    setAllergens((prev) => (prev.includes(a) ? prev.filter((x) => x !== a) : [...prev, a]));
  };

  const runDemoPreset = async (preset: {
    diet: string;
    allergens: string[];
    city: string;
    budget: number | null;
  }) => {
    setError(null);
    setLoading(true);
    try {
      const res = await api.createDemoToken(preset);
      onAuthenticated(res.token, res.profile);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Failed to start session");
    } finally {
      setLoading(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      if (mode === "login") {
        const res = await api.login({ email, password });
        onAuthenticated(res.token, res.profile);
      } else if (mode === "register") {
        const parsedBudget = budget.trim() ? parseInt(budget, 10) : null;
        const res = await api.register({
          name,
          email,
          password,
          diet,
          allergens,
          city,
          address,
          default_budget: parsedBudget && !Number.isNaN(parsedBudget) ? parsedBudget : null,
        });
        onAuthenticated(res.token, res.profile);
      } else {
        const parsedBudget = budget.trim() ? parseInt(budget, 10) : null;
        await runDemoPreset({
          diet,
          allergens,
          city,
          budget: parsedBudget && !Number.isNaN(parsedBudget) ? parsedBudget : null,
        });
      }
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Authentication failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-gradient-to-br from-emerald-50 via-white to-slate-50 flex flex-col justify-center py-10 px-4">
      <div className="max-w-5xl mx-auto w-full grid lg:grid-cols-12 gap-8 items-center">
        {/* Hero */}
        <div className="lg:col-span-6 space-y-6">
          <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-emerald-100 text-emerald-800 text-xs font-semibold">
            <Sparkles className="w-3.5 h-3.5" />
            Twiggy Genie · Authenticated MCP Food Commerce
          </div>
          <h1 className="text-4xl sm:text-5xl font-bold tracking-tight text-slate-900 leading-tight">
            Order safe food in natural language, over <span className="text-emerald-600">MCP</span>.
          </h1>
          <p className="text-slate-600 text-base leading-relaxed">
            Describe cravings, spice level, delivery ETA, budget, and allergies in English or Hinglish.
            Genie plans via LangGraph, calls Twiggy&apos;s real Streamable HTTP MCP tools, and enforces
            deterministic diet, allergen, and confirmation guardrails in backend code.
          </p>

          <div className="grid sm:grid-cols-2 gap-3 pt-2">
            <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-sm">
              <div className="flex items-center gap-2 font-semibold text-sm text-slate-900 mb-1">
                <ShieldCheck className="w-4 h-4 text-emerald-600" />
                Code-Enforced Guardrails
              </div>
              <p className="text-xs text-slate-500">
                Allergen, diet, budget, closed-restaurant, and ₹2,000+ double confirmation enforced server-side.
              </p>
            </div>
            <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-sm">
              <div className="flex items-center gap-2 font-semibold text-sm text-slate-900 mb-1">
                <Zap className="w-4 h-4 text-emerald-600" />
                Live MCP Trace & Cart
              </div>
              <p className="text-xs text-slate-500">
                Streamable HTTP `/mcp` tools, visible tool-call trace, and live order simulator across 120 restaurants.
              </p>
            </div>
          </div>
        </div>

        {/* Auth Card */}
        <div className="lg:col-span-6 bg-white border border-slate-200 rounded-2xl shadow-xl p-6 sm:p-8">
          <div className="flex gap-1 bg-slate-100 p-1 rounded-xl mb-6">
            <button
              type="button"
              onClick={() => { setMode("demo"); setError(null); }}
              className={`flex-1 py-2 text-xs font-semibold rounded-lg transition ${
                mode === "demo" ? "bg-white text-emerald-700 shadow-sm" : "text-slate-600 hover:text-slate-900"
              }`}
            >
              Instant Sandbox
            </button>
            <button
              type="button"
              onClick={() => { setMode("login"); setError(null); }}
              className={`flex-1 py-2 text-xs font-semibold rounded-lg transition flex items-center justify-center gap-1 ${
                mode === "login" ? "bg-white text-emerald-700 shadow-sm" : "text-slate-600 hover:text-slate-900"
              }`}
            >
              <LogIn className="w-3.5 h-3.5" /> Log In
            </button>
            <button
              type="button"
              onClick={() => { setMode("register"); setError(null); }}
              className={`flex-1 py-2 text-xs font-semibold rounded-lg transition flex items-center justify-center gap-1 ${
                mode === "register" ? "bg-white text-emerald-700 shadow-sm" : "text-slate-600 hover:text-slate-900"
              }`}
            >
              <UserPlus className="w-3.5 h-3.5" /> Sign Up
            </button>
          </div>

          {mode === "demo" && (
            <div className="mb-5">
              <p className="text-xs font-medium text-slate-500 uppercase tracking-wider mb-2.5">
                One-Click Isolated Test Profiles
              </p>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                <button
                  type="button"
                  disabled={loading}
                  onClick={() =>
                    runDemoPreset({ diet: "veg", allergens: ["peanut"], city: "Bengaluru", budget: 500 })
                  }
                  className="text-left p-2.5 rounded-xl border border-emerald-200 bg-emerald-50/70 hover:bg-emerald-100 transition text-xs"
                >
                  <div className="font-semibold text-emerald-900">Bengaluru Veg</div>
                  <div className="text-emerald-700 text-[11px]">No peanut · ₹500</div>
                </button>
                <button
                  type="button"
                  disabled={loading}
                  onClick={() =>
                    runDemoPreset({ diet: "jain", allergens: [], city: "Mumbai", budget: 600 })
                  }
                  className="text-left p-2.5 rounded-xl border border-slate-200 hover:border-emerald-300 hover:bg-emerald-50/40 transition text-xs"
                >
                  <div className="font-semibold text-slate-900">Mumbai Jain</div>
                  <div className="text-slate-500 text-[11px]">Strict Jain · ₹600</div>
                </button>
                <button
                  type="button"
                  disabled={loading}
                  onClick={() =>
                    runDemoPreset({ diet: "nonveg", allergens: ["shellfish"], city: "Chennai", budget: 800 })
                  }
                  className="text-left p-2.5 rounded-xl border border-slate-200 hover:border-emerald-300 hover:bg-emerald-50/40 transition text-xs"
                >
                  <div className="font-semibold text-slate-900">Chennai Non-Veg</div>
                  <div className="text-slate-500 text-[11px]">No shellfish · ₹800</div>
                </button>
              </div>
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4">
            {mode === "register" && (
              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">Full Name</label>
                <input
                  type="text"
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  className="w-full px-3 py-2 text-sm border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-emerald-500"
                />
              </div>
            )}

            {(mode === "login" || mode === "register") && (
              <>
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">Email</label>
                  <input
                    type="email"
                    required
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="you@example.com"
                    className="w-full px-3 py-2 text-sm border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-emerald-500"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">Password</label>
                  <input
                    type="password"
                    required
                    minLength={6}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="At least 6 characters"
                    className="w-full px-3 py-2 text-sm border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-emerald-500"
                  />
                </div>
              </>
            )}

            {mode !== "login" && (
              <>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs font-medium text-slate-700 mb-1">City</label>
                    <select
                      value={city}
                      onChange={(e) => setCity(e.target.value)}
                      className="w-full px-3 py-2 text-sm border border-slate-200 rounded-lg bg-white focus:outline-none focus:ring-2 focus:ring-emerald-500"
                    >
                      {CITIES.map((c) => (
                        <option key={c} value={c}>{c}</option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-slate-700 mb-1">Diet</label>
                    <select
                      value={diet}
                      onChange={(e) => setDiet(e.target.value as typeof diet)}
                      className="w-full px-3 py-2 text-sm border border-slate-200 rounded-lg bg-white focus:outline-none focus:ring-2 focus:ring-emerald-500"
                    >
                      <option value="veg">Vegetarian</option>
                      <option value="jain">Jain</option>
                      <option value="eggetarian">Eggetarian</option>
                      <option value="nonveg">Non-Veg</option>
                    </select>
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs font-medium text-slate-700 mb-1">Default Budget (₹)</label>
                    <input
                      type="number"
                      min={50}
                      value={budget}
                      onChange={(e) => setBudget(e.target.value)}
                      className="w-full px-3 py-2 text-sm border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-emerald-500"
                    />
                  </div>
                  {mode === "register" && (
                    <div>
                      <label className="block text-xs font-medium text-slate-700 mb-1">Delivery Address</label>
                      <input
                        type="text"
                        required
                        value={address}
                        onChange={(e) => setAddress(e.target.value)}
                        className="w-full px-3 py-2 text-sm border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-emerald-500"
                      />
                    </div>
                  )}
                </div>

                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1.5">Allergens to Block</label>
                  <div className="flex flex-wrap gap-1.5">
                    {ALLERGEN_OPTIONS.map((a) => {
                      const active = allergens.includes(a);
                      return (
                        <button
                          key={a}
                          type="button"
                          onClick={() => toggleAllergen(a)}
                          className={`px-2.5 py-1 rounded-full text-xs font-medium border transition ${
                            active
                              ? "bg-rose-50 border-rose-300 text-rose-700"
                              : "bg-slate-50 border-slate-200 text-slate-600 hover:bg-slate-100"
                          }`}
                        >
                          {a.replace("_", " ")}
                        </button>
                      );
                    })}
                  </div>
                </div>
              </>
            )}

            {error && (
              <div className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-xs text-rose-700">
                {error}
              </div>
            )}

            <button
              type="submit"
              disabled={loading}
              className="w-full py-2.5 px-4 rounded-xl bg-emerald-600 hover:bg-emerald-700 disabled:opacity-60 text-white font-semibold text-sm shadow-sm transition cursor-pointer"
            >
              {loading
                ? "Starting session..."
                : mode === "login"
                ? "Log In to Genie"
                : mode === "register"
                ? "Create Account & Continue"
                : "Launch Custom Isolated Session"}
            </button>
          </form>
        </div>
      </div>
    </div>
  );
}
