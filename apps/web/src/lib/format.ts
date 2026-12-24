export function cn(...parts: Array<string | false | null | undefined>): string {
  return parts.filter(Boolean).join(' ');
}

const inr = new Intl.NumberFormat('en-IN', {
  style: 'currency',
  currency: 'INR',
  maximumFractionDigits: 0,
});

const inr2 = new Intl.NumberFormat('en-IN', {
  style: 'currency',
  currency: 'INR',
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

/** Format a rupee amount. Whole amounts render without decimals (₹343), others with two (₹343.50). */
export function money(value: number | null | undefined, opts: { exact?: boolean } = {}): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—';
  const whole = Math.abs(value - Math.round(value)) < 0.005;
  if (opts.exact || !whole) return inr2.format(value);
  return inr.format(Math.round(value));
}

export function titleCase(value: string): string {
  return value
    .replace(/_/g, ' ')
    .replace(/\b\w/g, (c) => c.toUpperCase());
}

export function allergenLabel(value: string): string {
  return value
    .replace(/_/g, ' ')
    .replace(/\b\w/g, (c) => c.toUpperCase());
}

export function dietLabel(diet: string | null | undefined): string {
  switch (diet) {
    case 'veg':
      return 'Vegetarian';
    case 'jain':
      return 'Jain';
    case 'eggetarian':
      return 'Eggetarian';
    case 'nonveg':
      return 'Non-veg';
    default:
      return diet || '—';
  }
}

export function dietEmoji(diet: string | null | undefined): string {
  switch (diet) {
    case 'veg':
      return '🥗';
    case 'jain':
      return '🌿';
    case 'eggetarian':
      return '🥚';
    case 'nonveg':
      return '🍗';
    default:
      return '🍽️';
  }
}

export function vegLabel(vegType: string | null | undefined): string {
  if (vegType === 'veg') return 'Veg';
  if (vegType === 'egg') return 'Egg';
  if (vegType === 'nonveg') return 'Non-veg';
  return '—';
}

export function timeAgo(iso: string | null | undefined): string {
  if (!iso) return '';
  const then = new Date(iso).getTime();
  if (Number.isNaN(then)) return '';
  const diff = Math.max(0, Date.now() - then);
  const mins = Math.floor(diff / 60000);
  if (mins < 1) return 'just now';
  if (mins < 60) return `${mins}m ago`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.floor(hours / 24);
  if (days < 7) return `${days}d ago`;
  return new Date(iso).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' });
}

export function clockTime(iso: string | null | undefined): string {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  return d.toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' });
}

export function dateTime(iso: string | null | undefined): string {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  return d.toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' });
}

export function clockFromNow(untilIso: string | null | undefined, now: number = Date.now()): string {
  if (!untilIso) return '';
  const target = new Date(untilIso).getTime();
  if (Number.isNaN(target)) return '';
  const diff = Math.max(0, Math.round((target - now) / 1000));
  const m = Math.floor(diff / 60);
  const s = diff % 60;
  return `${m}:${s.toString().padStart(2, '0')}`;
}

export const CITIES = ['Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Chennai', 'Pune'] as const;

/** Mirrors apps/api/app/pricing.py CITY_CENTERS so onboarding can move the default address with the city. */
export const CITY_CENTERS: Record<string, { lat: number; lng: number }> = {
  Bengaluru: { lat: 12.948, lng: 77.5271 },
  Mumbai: { lat: 19.05897, lng: 72.87822 },
  Delhi: { lat: 28.62248, lng: 77.21457 },
  Hyderabad: { lat: 17.38923, lng: 78.48036 },
  Chennai: { lat: 13.06893, lng: 80.27467 },
  Pune: { lat: 18.51159, lng: 73.87447 },
};

export const SPICE_LABELS: Record<number, string> = {
  0: 'No preference',
  1: 'Mild',
  2: 'Medium',
  3: 'Spicy',
  4: 'Very spicy',
  5: 'Fiery',
};

export const CUISINES = [
  'South Indian',
  'North Indian',
  'Chinese',
  'Street Food',
  'Healthy',
  'Seafood',
  'Biryani',
  'Desserts',
] as const;

export const ALLERGENS: { key: string; label: string }[] = [
  { key: 'dairy', label: 'Dairy' },
  { key: 'egg', label: 'Egg' },
  { key: 'gluten', label: 'Gluten' },
  { key: 'peanut', label: 'Peanut' },
  { key: 'tree_nut', label: 'Tree nuts' },
  { key: 'soy', label: 'Soy' },
  { key: 'shellfish', label: 'Shellfish' },
];

export const DIETS: { key: 'veg' | 'jain' | 'eggetarian' | 'nonveg'; label: string; blurb: string; emoji: string }[] = [
  { key: 'veg', label: 'Vegetarian', blurb: 'No meat, fish or egg.', emoji: '🥗' },
  { key: 'jain', label: 'Jain', blurb: 'Vegetarian and Jain-friendly: no root vegetables, onion or garlic.', emoji: '🌿' },
  { key: 'eggetarian', label: 'Eggetarian', blurb: 'Vegetarian plus egg dishes.', emoji: '🥚' },
  { key: 'nonveg', label: 'Non-veg', blurb: 'Everything is on the table, still allergen-checked.', emoji: '🍗' },
];

export const ORDER_STATUS_LABEL: Record<string, string> = {
  PLACED: 'Order placed',
  ACCEPTED: 'Restaurant accepted',
  PREPARING: 'Being prepared',
  OUT_FOR_DELIVERY: 'Out for delivery',
  DELIVERED: 'Delivered',
  CANCELLED: 'Cancelled',
};
