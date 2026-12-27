"use client";

import React, { useState } from "react";
import { ChevronDown, ChevronRight, Wrench, CheckCircle2, ShieldAlert, Loader2 } from "lucide-react";
import { ToolTrace } from "@/lib/api";

interface ToolTraceCardProps {
  traces: ToolTrace[];
  activeTool?: string | null;
}

export function ToolTraceCard({ traces, activeTool }: ToolTraceCardProps) {
  const [expanded, setExpanded] = useState(false);

  if (!traces.length && !activeTool) return null;

  return (
    <div className="mb-2.5 rounded-xl border border-slate-200 bg-slate-50/90 text-xs overflow-hidden">
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        className="w-full px-3 py-2 flex items-center justify-between text-left hover:bg-slate-100/70 transition"
      >
        <div className="flex items-center gap-2 font-medium text-slate-700">
          <Wrench className="w-3.5 h-3.5 text-emerald-600" />
          <span>
            {activeTool
              ? `Running MCP tool: ${activeTool}...`
              : `${traces.length} MCP tool call${traces.length > 1 ? "s" : ""} executed`}
          </span>
        </div>
        {expanded ? (
          <ChevronDown className="w-3.5 h-3.5 text-slate-400" />
        ) : (
          <ChevronRight className="w-3.5 h-3.5 text-slate-400" />
        )}
      </button>

      {(expanded || activeTool) && (
        <div className="border-t border-slate-200 divide-y divide-slate-200/70 bg-white">
          {traces.map((t, idx) => (
            <div key={idx} className="px-3 py-2 space-y-1">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-1.5 font-mono font-semibold text-slate-800">
                  {t.status === "blocked" || t.status === "error" ? (
                    <ShieldAlert className="w-3.5 h-3.5 text-amber-600" />
                  ) : (
                    <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
                  )}
                  <span>{t.tool_name}</span>
                </div>
                <span className="text-[10px] font-mono text-slate-400">{t.duration_ms}ms</span>
              </div>
              <div className="text-slate-600">{t.summary}</div>
              {Object.keys(t.arguments || {}).length > 0 && (
                <div className="text-[11px] font-mono text-slate-500 bg-slate-50 px-2 py-1 rounded truncate">
                  args: {JSON.stringify(t.arguments)}
                </div>
              )}
            </div>
          ))}
          {activeTool && (
            <div className="px-3 py-2 flex items-center gap-2 text-emerald-700 font-mono">
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
              <span>Calling {activeTool} over /mcp...</span>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
