"use client";

import React, { useState } from "react";
import { X, Save, Copy, Check, Terminal } from "lucide-react";
import { api, getMcpEndpoint, UserProfile } from "@/lib/api";

interface ProfileDrawerProps {
  token: string;
  profile: UserProfile;
  onClose: () => void;
  onUpdated: (profile: UserProfile) => void;
}

const CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"];
const ALLERGEN_OPTIONS = ["peanut", "tree_nut", "dairy", "egg", "gluten", "soy", "shellfish"];

export function ProfileDrawer({ token, profile, onClose, onUpdated }: ProfileDrawerProps) {
  const [name, setName] = useState(profile.name);
  const [city, setCity] = useState(profile.city);
  const [address, setAddress] = useState(profile.address);
  const [diet, setDiet] = useState(profile.diet);
  const [allergens, setAllergens] = useState<string[]>(profile.allergens);
  const [budget, setBudget] = useState<string>(profile.default_budget ? String(profile.default_budget) : "");
  const [saving, setSaving] = useState(false);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const toggleAllergen = (a: string) => {
    setAllergens((prev) => (prev.includes(a) ? prev.filter((x) => x !== a) : [...prev, a]));
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      const parsed = budget.trim() ? parseInt(budget, 10) : null;
      const updated = await api.updateProfile(token, {
        name,
        city,
        address,
        diet,
        allergens,
        default_budget: parsed && !Number.isNaN(parsed) ? parsed : null,
        clear_budget: !budget.trim(),
      });
      onUpdated(updated);
      onClose();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to save profile");
    } finally {
      setSaving(false);
    }
  };

  const mcpSnippet = JSON.stringify(
    {
      mcpServers: {
        "twiggy-genie": {
          url: getMcpEndpoint(),
          headers: {
            Authorization: `Bearer ${token}`,
          },
        },
      },
    },
    null,
    2
  );

  const copyConfig = () => {
    navigator.clipboard.writeText(mcpSnippet);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <div className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-xs flex justify-end">
      <div className="w-full max-w-md bg-white h-full shadow-2xl border-l border-slate-200 flex flex-col">
        <div className="flex items-center justify-between px-5 py-4 border-b border-slate-200">
          <div>
            <h2 className="font-bold text-slate-900 text-base">Dietary Profile & MCP Config</h2>
            <p className="text-xs text-slate-500">{profile.email}</p>
          </div>
          <button
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-500 hover:bg-slate-100"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <form onSubmit={handleSave} className="flex-1 overflow-y-auto p-5 space-y-4">
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Display Name</label>
            <input
              type="text"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="w-full px-3 py-2 text-sm border border-slate-200 rounded-lg"
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">City</label>
              <select
                value={city}
                onChange={(e) => setCity(e.target.value)}
                className="w-full px-3 py-2 text-sm border border-slate-200 rounded-lg bg-white"
              >
                {CITIES.map((c) => (
                  <option key={c} value={c}>{c}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Diet Rule</label>
              <select
                value={diet}
                onChange={(e) => setDiet(e.target.value as typeof diet)}
                className="w-full px-3 py-2 text-sm border border-slate-200 rounded-lg bg-white"
              >
                <option value="veg">Vegetarian</option>
                <option value="jain">Jain</option>
                <option value="eggetarian">Eggetarian</option>
                <option value="nonveg">Non-Veg</option>
              </select>
            </div>
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Delivery Address</label>
            <input
              type="text"
              required
              value={address}
              onChange={(e) => setAddress(e.target.value)}
              className="w-full px-3 py-2 text-sm border border-slate-200 rounded-lg"
            />
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Default Budget (₹, blank for none)</label>
            <input
              type="number"
              min={50}
              value={budget}
              onChange={(e) => setBudget(e.target.value)}
              placeholder="e.g. 500"
              className="w-full px-3 py-2 text-sm border border-slate-200 rounded-lg"
            />
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1.5">Blocked Allergens</label>
            <div className="flex flex-wrap gap-1.5">
              {ALLERGEN_OPTIONS.map((a) => {
                const active = allergens.includes(a);
                return (
                  <button
                    key={a}
                    type="button"
                    onClick={() => toggleAllergen(a)}
                    className={`px-2.5 py-1 rounded-full text-xs font-medium border ${
                      active
                        ? "bg-rose-50 border-rose-300 text-rose-700"
                        : "bg-slate-50 border-slate-200 text-slate-600"
                    }`}
                  >
                    {a.replace("_", " ")}
                  </button>
                );
              })}
            </div>
          </div>

          {error && (
            <div className="p-2.5 rounded-lg bg-rose-50 border border-rose-200 text-xs text-rose-700">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={saving}
            className="w-full py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-sm font-semibold flex items-center justify-center gap-2 cursor-pointer"
          >
            <Save className="w-4 h-4" />
            {saving ? "Saving..." : "Save Safety Profile"}
          </button>

          {/* External MCP Client Integration */}
          <div className="pt-4 border-t border-slate-200 space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-slate-700 flex items-center gap-1.5">
                <Terminal className="w-3.5 h-3.5 text-emerald-600" />
                Connect Cursor / Claude / MCP Inspector
              </span>
              <button
                type="button"
                onClick={copyConfig}
                className="text-xs text-emerald-700 hover:underline flex items-center gap-1"
              >
                {copied ? <Check className="w-3 h-3" /> : <Copy className="w-3 h-3" />}
                {copied ? "Copied" : "Copy"}
              </button>
            </div>
            <pre className="p-3 rounded-lg bg-slate-900 text-emerald-300 text-[11px] overflow-x-auto font-mono">
              {mcpSnippet}
            </pre>
          </div>
        </form>
      </div>
    </div>
  );
}
