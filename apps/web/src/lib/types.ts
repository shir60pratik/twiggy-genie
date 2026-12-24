// Shared response types for the Twiggy Genie backend (apps/api + apps/mcp-server).

export type Diet = 'veg' | 'jain' | 'eggetarian' | 'nonveg';

export interface Profile {
  diet: Diet;
  allergens: string[];
  city: string;
  budget: number | null;
  spice_preference: number | null;
  favourite_cuisines: string[];
}

export interface Address {
  id: string;
  label: string;
  line1: string;
  area: string;
  city: string;
  lat: number;
  lng: number;
  is_default: boolean;
}

export interface User {
  id: string;
  name: string;
  email: string;
  role: string;
  is_eval: boolean;
  created_at: string | null;
  profile: Profile | null;
  addresses: Address[];
}

export interface AuthResponse {
  token: string;
  token_type: string;
  user: User;
}

export interface SafetyVerdict {
  safe: boolean;
  codes: string[];
  reasons: string[];
  matched_allergens: string[];
  unverified: boolean;
}

export interface RestaurantBrief {
  id: string;
  name: string;
  city: string;
  cuisine: string;
  rating: number;
  is_open: boolean;
  price_band: string;
  description: string;
}

export interface DishCard {
  dish_id: string;
  name: string;
  veg_type: string;
  jain_friendly: boolean | null;
  spice_level: number;
  allergens: string[];
  price: number;
  rating: number;
  prep_minutes: number;
  category?: string;
  restaurant: RestaurantBrief;
  eta_minutes: number;
  total_for_one: number;
  match_score?: number;
  match_reasons?: string[];
  times_ordered?: number;
  last_ordered_at?: string | null;
}

export interface DiscoverySection {
  key: string;
  title: string;
  subtitle: string;
  items: DishCard[];
}

export interface DiscoveryResponse {
  ok: boolean;
  city: string;
  generated_at: string;
  safety: { diet: string; allergens_checked: string[]; note: string };
  sections: DiscoverySection[];
}

export interface RestaurantListItem {
  id: string;
  name: string;
  city: string;
  cuisine: string;
  description: string;
  rating: number;
  open_hours?: string;
  is_open: boolean;
  price_band: string;
  distance_km: number;
  eta_minutes: number;
  delivery_fee: number;
  safe_dish_count: number;
  veg_dish_count: number;
  cheapest_total_for_one: number;
  top_dish: {
    dish_id: string;
    name: string;
    price: number;
    rating: number;
    spice_level: number;
    total_for_one: number;
  };
  safety: { diet: string; allergens_checked: string[]; status: string };
}

export interface RestaurantsResponse {
  ok: boolean;
  city: string;
  count: number;
  restaurants: RestaurantListItem[];
}

export interface MenuDish {
  dish_id: string;
  name: string;
  veg_type: string;
  jain_friendly: boolean | null;
  spice_level: number;
  allergens: string[];
  price: number;
  rating: number;
  prep_minutes: number;
  category: string;
  eta_minutes: number;
  total_for_one: number;
  safety: SafetyVerdict;
  match_reasons?: string[];
}

export interface MenuResponse {
  ok: boolean;
  restaurant: RestaurantBrief & { is_accepting_orders: boolean; distance_km: number; open_hours?: string };
  dishes: MenuDish[];
  safe_dish_count: number;
  blocked_count: number;
  warning?: string;
  safety: { diet: string; allergens: string[]; note: string };
}

export interface Totals {
  subtotal: number;
  delivery_fee: number;
  tax: number;
  tax_rate: number;
  packaging_fee: number;
  total: number;
  free_delivery?: boolean;
  prep_minutes?: number;
  travel_minutes?: number;
  eta_minutes?: number;
  distance_km?: number;
  currency: string;
  estimate_note?: string;
}

export interface DeliveryEstimate {
  eta_minutes: number;
  prep_minutes: number;
  travel_minutes: number;
  distance_km: number;
  note: string;
}

export interface CartItem {
  dish_id: string;
  name: string;
  quantity: number;
  unit_price: number;
  line_total: number;
  veg_type: string;
  jain_friendly: boolean | null;
  spice_level: number;
  allergens: string[];
  prep_minutes: number;
  rating: number;
  safety: SafetyVerdict;
}

export interface CartView {
  cart_id: string;
  restaurant: (RestaurantBrief & { is_accepting_orders: boolean }) | null;
  items: CartItem[];
  totals: Totals | null;
  eta_minutes: number | null;
  delivery_estimate: DeliveryEstimate | null;
  budget_cap: number | null;
  budget: { cap: number | null; within_budget: boolean; over_by: number };
  safety: {
    status: string;
    diet: string;
    allergens_checked: string[];
    dishes_checked: number;
    engine?: string;
    rules_version?: string;
    all_items_safe?: boolean;
  };
  restaurant_open: boolean;
  can_preview: boolean;
  version: number;
}

export interface PreviewItem {
  dish_id: string;
  name: string;
  quantity: number;
  unit_price: number;
  line_total: number;
  veg_type: string;
  jain_friendly: boolean | null;
  spice_level: number;
  allergens: string[];
  safety?: SafetyVerdict;
}

export interface Preview {
  ok: boolean;
  confirmation_id: string;
  status: string;
  created_at: string;
  expires_at: string;
  expires_in_seconds: number;
  high_value: boolean;
  requires_high_value_confirmation: boolean;
  high_value_threshold: number;
  budget: {
    cap: number | null;
    over_budget: boolean;
    override_used: boolean;
    requires_budget_override_ack: boolean;
    over_by: number;
  };
  restaurant: RestaurantBrief & { is_accepting_orders?: boolean };
  address: Address;
  delivery_instructions: string | null;
  items: PreviewItem[];
  totals: Totals;
  total?: number;
  eta_minutes: number;
  delivery_estimate?: DeliveryEstimate;
  safety?: { status: string; diet: string; allergens_checked: string[]; dishes_checked?: number; engine?: string; note?: string };
  next_step?: string;
  confirmation_required?: boolean;
  item_count?: number;
  delivery_address?: Address;
}

export type OrderStatus = 'PLACED' | 'ACCEPTED' | 'PREPARING' | 'OUT_FOR_DELIVERY' | 'DELIVERED' | 'CANCELLED';

export interface OrderItem {
  dish_id: string;
  name: string;
  quantity: number;
  unit_price: number;
  line_total: number;
  veg_type: string;
  jain_friendly: boolean | null;
  spice_level: number;
  allergens: string[];
}

export interface TimelineEvent {
  status: OrderStatus;
  message: string;
  at: string;
}

export interface Order {
  ok: boolean;
  order_id: string;
  id?: string;
  order_number: string;
  status: OrderStatus;
  status_label?: string;
  restaurant: {
    id: string;
    name: string;
    cuisine: string;
    city: string;
    rating: number;
    description?: string;
    is_open?: boolean;
  } | null;
  items: OrderItem[];
  totals: Totals;
  eta_minutes: number;
  distance_km: number;
  prep_minutes: number;
  placed_at: string;
  estimated_delivery_at: string | null;
  accepted_at: string | null;
  preparing_at: string | null;
  out_for_delivery_at: string | null;
  delivered_at: string | null;
  cancelled_at: string | null;
  cancel_reason: string | null;
  delivery_address: {
    label?: string;
    line1?: string;
    area?: string;
    city?: string;
    lat?: number;
    lng?: number;
  } | null;
  delivery_instructions: string | null;
  timeline: TimelineEvent[];
  status_history: string[];
  lifecycle: string[];
  current_step: number;
  high_value: boolean;
  budget_cap: number | null;
  budget_overridden: boolean;
  can_cancel: boolean;
  confirmation_id: string;
  is_simulated: boolean;
  tracking_note: string;
  tracking?: {
    is_terminal: boolean;
    can_cancel: boolean;
    progress_percent: number;
    estimated_delivery_at: string | null;
    note: string;
  };
  items_count?: number;
}

export interface FavoriteItem {
  dish_id: string;
  name: string;
  price: number;
  veg_type: string;
  jain_friendly: boolean | null;
  spice_level: number;
  allergens: string[];
  rating: number;
  restaurant: {
    id: string;
    name: string;
    city: string;
    cuisine: string;
    is_open: boolean;
    rating: number;
  };
  safety: SafetyVerdict;
}

export interface ToolError {
  code?: string;
  message?: string;
  details?: Record<string, unknown>;
}

export interface ToolStartEvent {
  id: string;
  tool: string;
  args: Record<string, unknown>;
}

export interface ToolEndEvent {
  id: string;
  tool: string;
  ok: boolean;
  ms: number;
  summary: string;
  error?: ToolError;
}

export interface ToolTraceEntry {
  id: string;
  tool: string;
  args?: Record<string, unknown>;
  ok: boolean;
  ms: number;
  summary: string;
  error?: ToolError;
  blocked_by_guard?: boolean;
}

export interface ChatToolStep {
  id: string;
  tool: string;
  args?: Record<string, unknown>;
  status: 'running' | 'ok' | 'error';
  ms?: number;
  summary?: string;
  error?: string;
}

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  tool_trace?: ToolTraceEntry[];
  cards?: DishCard[];
  created_at?: string;
  /** Client-only attachments derived from SSE events for the live turn. */
  toolSteps?: ChatToolStep[];
  cardsTotal?: number;
  cardsQuery?: string;
  trackingOrder?: Order;
  orderPlaced?: Order;
  preview?: Preview | null;
  streaming?: boolean;
  pending?: boolean;
  engine?: string;
  error?: string;
}

export interface ConversationSummary {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  last_message?: string | null;
}

export interface ConversationDetail {
  conversation: ConversationSummary;
  messages: ChatMessage[];
  preview: Preview | null;
  last_order: Order | null;
  pending_confirmation: boolean;
  pending_cart_replacement: boolean;
}

export interface GenieSuggestion {
  label: string;
  text: string;
  icon: string;
}

export interface SuggestionsResponse {
  greeting: string;
  city: string;
  diet: string;
  suggestions: GenieSuggestion[];
}

export interface EngineStatus {
  ok: boolean;
  engine: string;
  model?: string;
  provider?: string;
  llm_configured?: boolean;
  configured_provider?: string;
  tools: string[];
  mcp_server_url: string;
}
