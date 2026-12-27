"use client";

import React, { useEffect, useRef, useState } from "react";
import {
  Send,
  Sparkles,
  MessageSquarePlus,
  User,
  LogOut,
  Store,
  MessageSquare,
  Mic,
  MicOff,
  Trash2,
  ShieldCheck,
  ShoppingBag,
  Menu,
  X,
} from "lucide-react";
import {
  api,
  Cart,
  ChatMessage,
  Conversation,
  Order,
  streamChat,
  ToolTrace,
  UserProfile,
} from "@/lib/api";
import { AuthModal } from "@/components/AuthModal";
import { ProfileDrawer } from "@/components/ProfileDrawer";
import { ToolTraceCard } from "@/components/ToolTraceCard";
import { CartPanel } from "@/components/CartPanel";
import { CatalogBrowser } from "@/components/CatalogBrowser";

const SUGGESTED_PROMPTS = [
  "Order something spicy under ₹300 that arrives in 30 minutes, no peanuts",
  "Get me a light Jain lunch",
  "Ek plate veg biryani ya paneer dish order karo under ₹350",
  "Make it two",
  "Show me my usual",
];

const STORAGE_TOKEN_KEY = "twiggy_genie_token";

export default function HomePage() {
  const [token, setToken] = useState<string | null>(null);
  const [profile, setProfile] = useState<UserProfile | null>(null);
  const [booting, setBooting] = useState(true);

  const [tab, setTab] = useState<"chat" | "browse">("chat");
  const [showProfileDrawer, setShowProfileDrawer] = useState(false);
  const [showMobileCart, setShowMobileCart] = useState(false);
  const [showMobileSidebar, setShowMobileSidebar] = useState(false);

  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeConvId, setActiveConvId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);

  const [cart, setCart] = useState<Cart | null>(null);
  const [orders, setOrders] = useState<Order[]>([]);

  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [streamReply, setStreamReply] = useState("");
  const [activeTool, setActiveTool] = useState<string | null>(null);
  const [liveTraces, setLiveTraces] = useState<ToolTrace[]>([]);
  const [chatError, setChatError] = useState<string | null>(null);

  // Bonus voice recording state
  const [recording, setRecording] = useState(false);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const audioChunksRef = useRef<Blob[]>([]);

  const messagesEndRef = useRef<HTMLDivElement>(null);

  const loadWorkspace = async (authTok: string) => {
    const [prof, crt, ords, convs] = await Promise.all([
      api.getProfile(authTok),
      api.getCart(authTok),
      api.listOrders(authTok),
      api.listConversations(authTok),
    ]);
    setProfile(prof);
    setCart(crt);
    setOrders(ords);
    setConversations(convs);
    if (convs.length > 0 && !activeConvId) {
      setActiveConvId(convs[0].id);
      setMessages(convs[0].messages || []);
    }
  };

  useEffect(() => {
    const saved = typeof window !== "undefined" ? localStorage.getItem(STORAGE_TOKEN_KEY) : null;
    if (!saved) {
      setBooting(false);
      return;
    }
    loadWorkspace(saved)
      .then(() => setToken(saved))
      .catch(() => {
        localStorage.removeItem(STORAGE_TOKEN_KEY);
      })
      .finally(() => setBooting(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Poll active non-terminal order lifecycle updates cleanly every 4 seconds
  useEffect(() => {
    if (!token || orders.length === 0) return;
    const latest = orders[0];
    if (!latest || ["DELIVERED", "CANCELLED"].includes(latest.status)) return;

    const timer = setInterval(async () => {
      try {
        const fresh = await api.listOrders(token);
        setOrders(fresh);
      } catch {
        // ignore transient poll error
      }
    }, 4000);
    return () => clearInterval(timer);
  }, [token, orders]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, streamReply, liveTraces]);

  const handleAuthenticated = async (newTok: string, newProf: UserProfile) => {
    localStorage.setItem(STORAGE_TOKEN_KEY, newTok);
    setToken(newTok);
    setProfile(newProf);
    setActiveConvId(null);
    setMessages([]);
    await loadWorkspace(newTok);
  };

  const handleLogout = async () => {
    if (token) {
      try {
        await api.logout(token);
      } catch {
        // ignore
      }
    }
    localStorage.removeItem(STORAGE_TOKEN_KEY);
    setToken(null);
    setProfile(null);
    setCart(null);
    setOrders([]);
    setConversations([]);
    setMessages([]);
    setActiveConvId(null);
  };

  const startNewChat = () => {
    setActiveConvId(null);
    setMessages([]);
    setChatError(null);
    setTab("chat");
    setShowMobileSidebar(false);
  };

  const selectConversation = (conv: Conversation) => {
    setActiveConvId(conv.id);
    setMessages(conv.messages || []);
    setChatError(null);
    setTab("chat");
    setShowMobileSidebar(false);
  };

  const deleteConversation = async (id: string, e: React.MouseEvent) => {
    e.stopPropagation();
    if (!token) return;
    await api.deleteConversation(token, id);
    setConversations((prev) => prev.filter((c) => c.id !== id));
    if (activeConvId === id) {
      setActiveConvId(null);
      setMessages([]);
    }
  };

  const sendMessage = async (textToSend?: string) => {
    const content = (textToSend ?? input).trim();
    if (!content || !token || sending) return;

    if (!textToSend) setInput("");
    setTab("chat");
    setSending(true);
    setChatError(null);
    setStreamReply("");
    setLiveTraces([]);
    setActiveTool(null);

    const tempUserMsg: ChatMessage = {
      id: `local-${Date.now()}`,
      role: "user",
      content,
    };
    setMessages((prev) => [...prev, tempUserMsg]);

    let finalConvId = activeConvId;

    try {
      await streamChat(
        token,
        { message: content, conversation_id: activeConvId },
        {
          onSession: (cid) => {
            finalConvId = cid;
            setActiveConvId(cid);
          },
          onToolStart: (tool) => {
            setActiveTool(tool.tool_name);
          },
          onToolResult: (trace) => {
            setActiveTool(null);
            setLiveTraces((prev) => [...prev, trace]);
          },
          onCart: (updatedCart) => {
            setCart(updatedCart);
          },
          onOrderPlaced: async () => {
            const freshOrders = await api.listOrders(token);
            setOrders(freshOrders);
          },
          onToken: (delta) => {
            setStreamReply((prev) => prev + delta);
          },
          onDone: async (payload) => {
            setActiveTool(null);
            setStreamReply("");
            setLiveTraces([]);
            setCart(payload.cart);
            setMessages((prev) => [
              ...prev,
              {
                id: payload.message_id,
                role: "assistant",
                content: payload.reply,
                tool_calls: payload.tool_calls,
                latency_ms: payload.latency_ms,
              },
            ]);
            const [convs, freshOrders] = await Promise.all([
              api.listConversations(token),
              api.listOrders(token),
            ]);
            setConversations(convs);
            setOrders(freshOrders);
            if (!finalConvId) setActiveConvId(payload.conversation_id);
          },
          onError: (err) => {
            setChatError(err);
          },
        }
      );
    } catch (err: unknown) {
      setChatError(err instanceof Error ? err.message : "Failed to get response from Genie");
    } finally {
      setSending(false);
      setActiveTool(null);
    }
  };

  const toggleVoice = async () => {
    if (!token) return;
    if (recording) {
      mediaRecorderRef.current?.stop();
      setRecording(false);
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const rec = new MediaRecorder(stream);
      audioChunksRef.current = [];
      rec.ondataavailable = (ev) => {
        if (ev.data.size > 0) audioChunksRef.current.push(ev.data);
      };
      rec.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop());
        const blob = new Blob(audioChunksRef.current, { type: "audio/webm" });
        try {
          const res = await api.transcribeVoice(token, blob);
          if (res.text) setInput((prev) => (prev ? `${prev} ${res.text}` : res.text));
        } catch (e: unknown) {
          setChatError(e instanceof Error ? e.message : "Voice transcription failed");
        }
      };
      mediaRecorderRef.current = rec;
      rec.start();
      setRecording(true);
    } catch {
      setChatError("Microphone access denied or unavailable.");
    }
  };

  if (booting) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-50 text-sm text-slate-500">
        Loading Twiggy Genie...
      </div>
    );
  }

  if (!token || !profile) {
    return <AuthModal onAuthenticated={handleAuthenticated} />;
  }

  return (
    <div className="h-screen flex flex-col bg-slate-50 overflow-hidden">
      {/* Top Navbar */}
      <header className="h-14 bg-white border-b border-slate-200 px-4 flex items-center justify-between shrink-0">
        <div className="flex items-center gap-3">
          <button
            onClick={() => setShowMobileSidebar((v) => !v)}
            className="lg:hidden p-1.5 rounded-lg text-slate-600 hover:bg-slate-100"
          >
            <Menu className="w-5 h-5" />
          </button>
          <div className="flex items-center gap-2">
            <div className="w-8 h-8 rounded-xl bg-emerald-600 flex items-center justify-center text-white font-bold shadow-xs">
              <Sparkles className="w-4 h-4" />
            </div>
            <div>
              <span className="font-bold text-slate-900 text-sm tracking-tight">Twiggy Genie</span>
              <span className="hidden sm:inline-block ml-2 px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 text-[10px] font-semibold border border-emerald-200">
                MCP /mcp
              </span>
            </div>
          </div>

          <div className="hidden md:flex items-center gap-1 ml-4 bg-slate-100 p-1 rounded-xl">
            <button
              onClick={() => setTab("chat")}
              className={`px-3 py-1 rounded-lg text-xs font-semibold flex items-center gap-1.5 transition ${
                tab === "chat" ? "bg-white text-emerald-700 shadow-xs" : "text-slate-600"
              }`}
            >
              <MessageSquare className="w-3.5 h-3.5" /> Genie Chat
            </button>
            <button
              onClick={() => setTab("browse")}
              className={`px-3 py-1 rounded-lg text-xs font-semibold flex items-center gap-1.5 transition ${
                tab === "browse" ? "bg-white text-emerald-700 shadow-xs" : "text-slate-600"
              }`}
            >
              <Store className="w-3.5 h-3.5" /> Restaurants ({profile.city})
            </button>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={() => setShowProfileDrawer(true)}
            className="flex items-center gap-2 px-3 py-1.5 rounded-xl border border-slate-200 bg-white hover:bg-slate-50 text-xs transition cursor-pointer"
          >
            <User className="w-3.5 h-3.5 text-emerald-600" />
            <span className="font-semibold text-slate-800 hidden sm:inline">{profile.city}</span>
            <span className="px-1.5 py-0.5 rounded bg-emerald-100 text-emerald-800 font-semibold uppercase text-[10px]">
              {profile.diet}
            </span>
            {profile.allergens.length > 0 && (
              <span className="hidden md:inline px-1.5 py-0.5 rounded bg-rose-100 text-rose-700 font-semibold text-[10px]">
                No {profile.allergens.join(", ")}
              </span>
            )}
          </button>

          <button
            onClick={() => setShowMobileCart(true)}
            className="lg:hidden relative p-2 rounded-xl border border-slate-200 bg-white text-slate-700"
          >
            <ShoppingBag className="w-4 h-4" />
            {cart && cart.item_count > 0 && (
              <span className="absolute -top-1 -right-1 px-1.5 rounded-full bg-emerald-600 text-white text-[10px] font-bold">
                {cart.item_count}
              </span>
            )}
          </button>

          <button
            onClick={handleLogout}
            title="Log out"
            className="p-2 rounded-xl border border-slate-200 bg-white hover:bg-rose-50 hover:text-rose-600 text-slate-500 transition cursor-pointer"
          >
            <LogOut className="w-4 h-4" />
          </button>
        </div>
      </header>

      {/* Main 3-Pane Workspace */}
      <div className="flex-1 flex overflow-hidden relative">
        {/* Left Sidebar: Conversations & Safety Summary */}
        <aside
          className={`${
            showMobileSidebar ? "fixed inset-y-0 left-0 z-40 flex" : "hidden"
          } lg:static lg:flex w-64 bg-white border-r border-slate-200 flex-col shrink-0`}
        >
          <div className="p-3 border-b border-slate-200 flex items-center gap-2">
            <button
              onClick={startNewChat}
              className="flex-1 py-2 px-3 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold flex items-center justify-center gap-1.5 cursor-pointer"
            >
              <MessageSquarePlus className="w-3.5 h-3.5" /> New Order Chat
            </button>
            {showMobileSidebar && (
              <button
                onClick={() => setShowMobileSidebar(false)}
                className="lg:hidden p-1.5 text-slate-500"
              >
                <X className="w-4 h-4" />
              </button>
            )}
          </div>

          <div className="flex-1 overflow-y-auto p-2 space-y-1 scrollbar-thin">
            <div className="px-2 py-1 text-[10px] font-semibold text-slate-400 uppercase tracking-wider">
              History
            </div>
            {conversations.length === 0 ? (
              <p className="px-2 py-3 text-xs text-slate-400">No conversations yet.</p>
            ) : (
              conversations.map((c) => (
                <div
                  key={c.id}
                  onClick={() => selectConversation(c)}
                  className={`group px-2.5 py-2 rounded-lg text-xs cursor-pointer flex items-center justify-between gap-2 ${
                    activeConvId === c.id
                      ? "bg-emerald-50 text-emerald-900 font-semibold"
                      : "text-slate-700 hover:bg-slate-100"
                  }`}
                >
                  <span className="truncate">{c.title}</span>
                  <button
                    onClick={(e) => deleteConversation(c.id, e)}
                    className="opacity-0 group-hover:opacity-100 text-slate-400 hover:text-rose-600"
                  >
                    <Trash2 className="w-3 h-3" />
                  </button>
                </div>
              ))
            )}
          </div>

          <div className="p-3 border-t border-slate-200 bg-slate-50/70 text-[11px] space-y-1">
            <div className="font-semibold text-slate-700 flex items-center gap-1.5">
              <ShieldCheck className="w-3.5 h-3.5 text-emerald-600" />
              Active Guardrails
            </div>
            <div className="text-slate-500">
              Diet: <span className="font-medium text-slate-800">{profile.diet}</span> · Budget:{" "}
              <span className="font-medium text-slate-800">
                {profile.default_budget ? `₹${profile.default_budget}` : "None"}
              </span>
            </div>
            <div className="text-slate-500 truncate">
              Allergens: {profile.allergens.length ? profile.allergens.join(", ") : "None"}
            </div>
          </div>
        </aside>

        {/* Center Pane: Streaming Chat or Catalog Browser */}
        <main className="flex-1 flex flex-col min-w-0 bg-white">
          <div className="md:hidden flex border-b border-slate-200 bg-slate-50 px-3 py-1.5 gap-2">
            <button
              onClick={() => setTab("chat")}
              className={`flex-1 py-1.5 rounded-lg text-xs font-semibold ${
                tab === "chat" ? "bg-white text-emerald-700 shadow-xs" : "text-slate-600"
              }`}
            >
              Genie Chat
            </button>
            <button
              onClick={() => setTab("browse")}
              className={`flex-1 py-1.5 rounded-lg text-xs font-semibold ${
                tab === "browse" ? "bg-white text-emerald-700 shadow-xs" : "text-slate-600"
              }`}
            >
              Browse Restaurants
            </button>
          </div>

          {tab === "browse" ? (
            <CatalogBrowser token={token} profile={profile} onCartChanged={setCart} />
          ) : (
            <>
              <div className="flex-1 overflow-y-auto p-4 sm:p-6 space-y-5 scrollbar-thin">
                {messages.length === 0 && !sending && (
                  <div className="max-w-xl mx-auto py-8 text-center space-y-5">
                    <div className="w-12 h-12 rounded-2xl bg-emerald-100 text-emerald-700 flex items-center justify-center mx-auto">
                      <Sparkles className="w-6 h-6" />
                    </div>
                    <div className="space-y-1.5">
                      <h2 className="text-xl font-bold text-slate-900">
                        What are you craving in {profile.city}?
                      </h2>
                      <p className="text-xs text-slate-500">
                        Genie searches menus, filters out allergens &amp; closed kitchens, shows a full
                        preview, and waits for your explicit confirmation.
                      </p>
                    </div>
                    <div className="flex flex-wrap justify-center gap-2">
                      {SUGGESTED_PROMPTS.map((p) => (
                        <button
                          key={p}
                          onClick={() => sendMessage(p)}
                          className="px-3 py-2 rounded-xl border border-slate-200 hover:border-emerald-400 hover:bg-emerald-50/50 text-xs text-slate-700 text-left transition cursor-pointer"
                        >
                          {p}
                        </button>
                      ))}
                    </div>
                  </div>
                )}

                {messages.map((m) => (
                  <div
                    key={m.id}
                    className={`flex ${m.role === "user" ? "justify-end" : "justify-start"}`}
                  >
                    <div
                      className={`max-w-[85%] sm:max-w-[75%] ${
                        m.role === "user"
                          ? "bg-emerald-600 text-white rounded-2xl rounded-br-xs px-4 py-2.5 text-sm shadow-xs"
                          : "w-full"
                      }`}
                    >
                      {m.role === "assistant" && m.tool_calls && m.tool_calls.length > 0 && (
                        <ToolTraceCard traces={m.tool_calls} />
                      )}
                      {m.role === "assistant" ? (
                        <div className="bg-slate-100/80 border border-slate-200/80 text-slate-800 rounded-2xl rounded-tl-xs px-4 py-3 text-sm whitespace-pre-wrap leading-relaxed">
                          {m.content}
                          {m.latency_ms && (
                            <div className="mt-2 text-[10px] text-slate-400 font-mono">
                              MCP + Genie · {m.latency_ms}ms
                            </div>
                          )}
                        </div>
                      ) : (
                        <div className="whitespace-pre-wrap">{m.content}</div>
                      )}
                    </div>
                  </div>
                ))}

                {sending && (
                  <div className="flex justify-start">
                    <div className="max-w-[85%] sm:max-w-[75%] w-full">
                      <ToolTraceCard traces={liveTraces} activeTool={activeTool} />
                      <div className="bg-slate-100/80 border border-slate-200/80 text-slate-800 rounded-2xl rounded-tl-xs px-4 py-3 text-sm whitespace-pre-wrap">
                        {streamReply || (
                          <span className="text-slate-400 italic">
                            Genie is checking restaurants &amp; safety constraints...
                          </span>
                        )}
                      </div>
                    </div>
                  </div>
                )}

                {chatError && (
                  <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-xs text-rose-700">
                    {chatError}
                  </div>
                )}
                <div ref={messagesEndRef} />
              </div>

              {/* Input Bar */}
              <div className="p-3 sm:p-4 border-t border-slate-200 bg-white">
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    sendMessage();
                  }}
                  className="flex items-center gap-2 max-w-4xl mx-auto"
                >
                  <button
                    type="button"
                    onClick={toggleVoice}
                    title={recording ? "Stop recording" : "Voice input (English/Hinglish)"}
                    className={`p-2.5 rounded-xl border transition cursor-pointer ${
                      recording
                        ? "bg-rose-600 border-rose-600 text-white animate-pulse"
                        : "bg-slate-50 border-slate-200 text-slate-600 hover:bg-slate-100"
                    }`}
                  >
                    {recording ? <MicOff className="w-4 h-4" /> : <Mic className="w-4 h-4" />}
                  </button>
                  <input
                    type="text"
                    value={input}
                    onChange={(e) => setInput(e.target.value)}
                    disabled={sending}
                    placeholder="Ask Genie: e.g. 'Spicy veg under ₹300 in 30 mins, no peanuts' or 'yes'..."
                    className="flex-1 px-4 py-2.5 text-sm border border-slate-200 rounded-xl bg-slate-50 focus:bg-white focus:outline-none focus:ring-2 focus:ring-emerald-500"
                  />
                  <button
                    type="submit"
                    disabled={sending || !input.trim()}
                    className="px-4 py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white font-semibold text-sm flex items-center gap-1.5 cursor-pointer"
                  >
                    <Send className="w-4 h-4" />
                    <span className="hidden sm:inline">Send</span>
                  </button>
                </form>
              </div>
            </>
          )}
        </main>

        {/* Right Pane: Live Cart & Order Tracking */}
        <aside
          className={`${
            showMobileCart ? "fixed inset-y-0 right-0 z-40 flex" : "hidden"
          } lg:static lg:flex w-80 xl:w-96 flex-col shrink-0`}
        >
          {showMobileCart && (
            <div className="lg:hidden p-2 bg-white border-b border-l border-slate-200 flex justify-end">
              <button
                onClick={() => setShowMobileCart(false)}
                className="p-1 text-slate-500"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
          )}
          <CartPanel
            token={token}
            cart={cart}
            orders={orders}
            onCartChanged={setCart}
            onOrderCreated={(o) => setOrders((prev) => [o, ...prev])}
            onOrderUpdated={(o) =>
              setOrders((prev) => prev.map((existing) => (existing.id === o.id ? o : existing)))
            }
          />
        </aside>
      </div>

      {showProfileDrawer && (
        <ProfileDrawer
          token={token}
          profile={profile}
          onClose={() => setShowProfileDrawer(false)}
          onUpdated={(p) => setProfile(p)}
        />
      )}
    </div>
  );
}
