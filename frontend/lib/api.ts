const RAW_API_URL = process.env.NEXT_PUBLIC_API_URL;
export const API_BASE = (
  RAW_API_URL !== undefined
    ? RAW_API_URL
    : typeof window !== "undefined" &&
        !["localhost", "127.0.0.1"].includes(window.location.hostname)
      ? ""
      : "http://localhost:8000"
).replace(/\/$/, "");

export function getMcpEndpoint(): string {
  const configured = process.env.NEXT_PUBLIC_MCP_URL;
  if (configured) return configured;
  if (typeof window !== "undefined") {
    return API_BASE ? `${API_BASE}/mcp` : `${window.location.origin}/mcp`;
  }
  return `${API_BASE || ""}/mcp`;
}

export const MCP_ENDPOINT =
  process.env.NEXT_PUBLIC_MCP_URL || `${API_BASE}/mcp`;

export interface UserProfile {
  user_id: string;
  email: string;
  name: string;
  diet: "veg" | "jain" | "eggetarian" | "nonveg";
  allergens: string[];
  city: string;
  address: string;
  lat: number;
  lng: number;
  default_budget: number | null;
}

export interface Dish {
  id: string;
  restaurant_id: string;
  name: string;
  veg_type: string | null;
  jain_friendly: boolean | null;
  spice_level: number;
  allergens: string[] | null;
  allergens_known: boolean;
  price: number;
  prep_minutes: number;
  rating: number;
  is_available: boolean;
  safe_for_user: boolean;
  safety_rejection_reason: string | null;
}

export interface Restaurant {
  id: string;
  name: string;
  city: string;
  cuisine: string;
  description: string;
  rating: number;
  open_hours: string;
  is_open: boolean;
  price_band: number;
  distance_km: number;
  estimated_travel_minutes: number;
  estimated_eta_minutes: number;
  matching_dishes: Dish[];
}

export interface MenuResponse {
  restaurant: Restaurant;
  dishes: Dish[];
  total_dishes: number;
  safe_dishes_count: number;
}

export interface CartItem {
  dish_id: string;
  dish_name: string;
  veg_type: string | null;
  jain_friendly: boolean | null;
  spice_level: number;
  allergens: string[] | null;
  unit_price: number;
  quantity: number;
  line_total: number;
  prep_minutes: number;
}

export interface Cart {
  cart_id: string;
  version: number;
  restaurant_id: string | null;
  restaurant_name: string | null;
  restaurant_is_open: boolean | null;
  items: CartItem[];
  item_count: number;
  subtotal: number;
  fees: {
    delivery_fee: number;
    platform_fee: number;
    taxes: number;
    total_fees: number;
    fee_note: string;
  };
  total_amount: number;
  estimated_eta_minutes: number | null;
  exceeds_high_value_threshold: boolean;
  constraints: {
    diet: string;
    allergens: string[];
    city: string;
    default_budget: number | null;
    high_value_confirmation_threshold: number;
  };
}

export interface ToolTrace {
  tool_name: string;
  arguments: Record<string, unknown>;
  status: string;
  summary: string;
  duration_ms: number;
  output_preview?: Record<string, unknown>;
}

export interface OrderEvent {
  status: string;
  note: string;
  created_at: string;
}

export interface OrderItem {
  dish_id: string;
  dish_name: string;
  unit_price: number;
  quantity: number;
  line_total: number;
}

export interface Order {
  id: string;
  restaurant_id: string;
  restaurant_name: string;
  status: string;
  delivery_address: string;
  delivery_city: string;
  subtotal: number;
  total_amount: number;
  eta_minutes: number;
  cancelled_reason: string | null;
  placed_at: string;
  updated_at: string;
  items: OrderItem[];
  events: OrderEvent[];
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  tool_calls?: ToolTrace[] | null;
  latency_ms?: number | null;
  created_at?: string;
}

export interface Conversation {
  id: string;
  title: string;
  agent_state: Record<string, unknown>;
  messages: ChatMessage[];
  updated_at: string;
}

async function apiFetch<T>(
  path: string,
  token: string | null,
  options: RequestInit = {}
): Promise<T> {
  const headers: Record<string, string> = {
    ...(options.headers as Record<string, string>),
  };
  if (!(options.body instanceof FormData)) {
    headers["Content-Type"] = headers["Content-Type"] || "application/json";
  }
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const res = await fetch(`${API_BASE}${path}`, { ...options, headers });
  if (!res.ok) {
    let errText = `HTTP ${res.status}`;
    try {
      const data = await res.json();
      errText = data?.detail?.message || data?.detail || data?.message || errText;
    } catch {
      errText = await res.text();
    }
    throw new Error(typeof errText === "string" ? errText : JSON.stringify(errText));
  }
  return res.json();
}

export const api = {
  register: (payload: {
    name: string;
    email: string;
    password: string;
    diet: string;
    allergens: string[];
    city: string;
    address: string;
    default_budget: number | null;
  }) =>
    apiFetch<{ token: string; profile: UserProfile }>("/api/auth/register", null, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  login: (payload: { email: string; password: string }) =>
    apiFetch<{ token: string; profile: UserProfile }>("/api/auth/login", null, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  createDemoToken: (payload: {
    diet: string;
    allergens: string[];
    city: string;
    budget: number | null;
  }) =>
    apiFetch<{ token: string; user_id: string; profile: UserProfile }>("/api/eval/token", null, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  logout: (token: string) =>
    apiFetch<{ success: boolean }>("/api/auth/logout", token, { method: "POST" }),

  getProfile: (token: string) => apiFetch<UserProfile>("/api/profile", token),

  updateProfile: (
    token: string,
    payload: Partial<{
      name: string;
      diet: string;
      allergens: string[];
      city: string;
      address: string;
      default_budget: number | null;
      clear_budget: boolean;
    }>
  ) =>
    apiFetch<UserProfile>("/api/profile", token, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  searchRestaurants: (
    token: string,
    params: Record<string, string | number | boolean | undefined>
  ) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== "" && v !== null) qs.set(k, String(v));
    });
    return apiFetch<Restaurant[]>(`/api/restaurants?${qs.toString()}`, token);
  },

  getMenu: (token: string, restaurantId: string, onlySafe = false) =>
    apiFetch<MenuResponse>(`/api/restaurants/${restaurantId}/menu?only_safe=${onlySafe}`, token),

  getCart: (token: string) => apiFetch<Cart>("/api/cart", token),

  mutateCart: (
    token: string,
    payload: { dish_id: string; quantity: number; mode?: string; replace_cart?: boolean }
  ) =>
    apiFetch<{ success: boolean; error_code?: string; message: string; cart: Cart }>(
      "/api/cart/items",
      token,
      { method: "POST", body: JSON.stringify(payload) }
    ),

  clearCart: (token: string) =>
    apiFetch<Cart>("/api/cart", token, { method: "DELETE" }),

  previewOrder: (token: string) =>
    apiFetch<{
      success: boolean;
      error_code?: string;
      message: string;
      confirmation_id?: string;
      requires_high_value_confirmation: boolean;
      warnings: string[];
      cart: Cart;
    }>("/api/cart/preview", token, { method: "POST" }),

  placeOrder: (token: string, confirmationId: string, highValueConfirmed = false) =>
    apiFetch<{ success: boolean; error_code?: string; message: string; order?: Order }>(
      "/api/orders",
      token,
      {
        method: "POST",
        body: JSON.stringify({
          confirmation_id: confirmationId,
          high_value_confirmed: highValueConfirmed,
        }),
      }
    ),

  listOrders: (token: string) => apiFetch<Order[]>("/api/orders", token),

  trackOrder: (token: string, orderId: string) =>
    apiFetch<{ success: boolean; order: Order }>(`/api/orders/${orderId}`, token),

  cancelOrder: (token: string, orderId: string, reason = "Cancelled by user") =>
    apiFetch<{ success: boolean; message: string; order?: Order }>(
      `/api/orders/${orderId}/cancel`,
      token,
      { method: "POST", body: JSON.stringify({ reason }) }
    ),

  listConversations: (token: string) => apiFetch<Conversation[]>("/api/conversations", token),

  deleteConversation: (token: string, id: string) =>
    apiFetch<{ success: boolean }>(`/api/conversations/${id}`, token, { method: "DELETE" }),

  transcribeVoice: (token: string, audioBlob: Blob) => {
    const fd = new FormData();
    fd.append("audio", audioBlob, "voice.webm");
    return apiFetch<{ text: string }>("/api/voice/transcribe", token, {
      method: "POST",
      body: fd,
    });
  },
};

export interface ChatStreamHandlers {
  onSession?: (conversationId: string) => void;
  onStatus?: (stage: string) => void;
  onToolStart?: (tool: { tool_name: string; arguments: Record<string, unknown> }) => void;
  onToolResult?: (trace: ToolTrace) => void;
  onCart?: (cart: Cart) => void;
  onOrderPlaced?: (order: Order) => void;
  onToken?: (delta: string) => void;
  onDone?: (payload: {
    conversation_id: string;
    message_id: string;
    reply: string;
    tool_calls: ToolTrace[];
    cart: Cart;
    latency_ms: number;
    session_state: Record<string, unknown>;
  }) => void;
  onError?: (err: string) => void;
}

export async function streamChat(
  token: string,
  payload: { message: string; conversation_id?: string | null },
  handlers: ChatStreamHandlers
): Promise<void> {
  const res = await fetch(`${API_BASE}/api/chat`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify(payload),
  });

  if (!res.ok || !res.body) {
    const errText = await res.text();
    throw new Error(errText || `Chat stream failed (${res.status})`);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    const blocks = buffer.split("\n\n");
    buffer = blocks.pop() || "";

    for (const block of blocks) {
      if (!block.trim()) continue;
      let eventName = "message";
      const dataLines: string[] = [];
      for (const line of block.split("\n")) {
        if (line.startsWith("event:")) {
          eventName = line.slice(6).trim();
        } else if (line.startsWith("data:")) {
          dataLines.push(line.slice(5).trim());
        }
      }
      if (!dataLines.length) continue;
      try {
        const parsed = JSON.parse(dataLines.join("\n"));
        if (eventName === "session") handlers.onSession?.(parsed.conversation_id);
        else if (eventName === "status") handlers.onStatus?.(parsed.stage);
        else if (eventName === "tool_start") handlers.onToolStart?.(parsed);
        else if (eventName === "tool_result") handlers.onToolResult?.(parsed);
        else if (eventName === "cart") handlers.onCart?.(parsed);
        else if (eventName === "order_placed") handlers.onOrderPlaced?.(parsed);
        else if (eventName === "token") handlers.onToken?.(parsed.delta || "");
        else if (eventName === "done") handlers.onDone?.(parsed);
        else if (eventName === "error") handlers.onError?.(parsed.error || "Unknown error");
      } catch {
        // ignore partial JSON frames
      }
    }
  }
}
