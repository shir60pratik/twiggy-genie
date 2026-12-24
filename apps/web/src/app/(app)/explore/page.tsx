'use client';

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import {
  ArrowRight,
  Clock3,
  Compass,
  Loader2,
  MapPin,
  RefreshCw,
  Search,
  ShieldCheck,
  Sparkles,
  Star,
  Store,
  UtensilsCrossed,
  X,
} from 'lucide-react';
import { PageHeader, PageScroll } from '@/components/AppShell';
import { DishCard } from '@/components/DishCard';
import { OpenBadge } from '@/components/FoodBadge';
import { useAuth } from '@/components/AuthProvider';
import { useShop } from '@/components/ShopProvider';
import { apiFetch, errorMessage } from '@/lib/api';
import { CUISINES, cn, dietLabel, money } from '@/lib/format';
import type {
  DiscoveryResponse,
  DiscoverySection,
  MenuDish,
  MenuResponse,
  RestaurantListItem,
  RestaurantsResponse,
} from '@/lib/types';

type Tab = 'foryou' | 'restaurants';

function DiscoverySectionBlock({ section, onRestaurantClick }: { section: DiscoverySection; onRestaurantClick: (id: string, name: string) => void }) {
  if (!section.items?.length) return null;
  return (
    <section className="mt-8 first:mt-0">
      <div className="mb-3 flex flex-wrap items-end justify-between gap-2">
        <div>
          <h2 className="text-[19px] font-extrabold tracking-[-0.02em] text-ink-950 sm:text-[21px]">{section.title}</h2>
          {section.subtitle ? <p className="mt-0.5 text-[13px] text-ink-500">{section.subtitle}</p> : null}
        </div>
      </div>
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {section.items.map((dish) => (
          <DishCard
            key={`${section.key}-${dish.dish_id}`}
            dish={dish}
            restaurant={dish.restaurant}
            onRestaurantClick={onRestaurantClick}
            showReasons
          />
        ))}
      </div>
    </section>
  );
}

function RestaurantCard({ r, onOpen }: { r: RestaurantListItem; onOpen: () => void }) {
  return (
    <article className="card flex h-full flex-col p-5">
      <div className="flex items-start gap-3">
        <span className="grid h-11 w-11 shrink-0 place-items-center rounded-2xl bg-cream-100 text-ink-700">
          <Store className="h-5 w-5" />
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex items-start justify-between gap-2">
            <h3 className="text-[16px] font-extrabold leading-snug tracking-[-0.01em] text-ink-950">{r.name}</h3>
            <OpenBadge isOpen={r.is_open} />
          </div>
          <p className="mt-0.5 text-[12.5px] font-medium text-ink-500">
            {r.cuisine} · {r.city} · {r.price_band}
          </p>
        </div>
      </div>

      {r.description ? <p className="mt-3 line-clamp-2 text-[13px] leading-relaxed text-ink-500">{r.description}</p> : null}

      <div className="mt-3.5 flex flex-wrap items-center gap-x-3 gap-y-1.5 text-[12.5px] text-ink-600">
        <span className="inline-flex items-center gap-1 font-bold text-ink-900">
          <Star className="h-3.5 w-3.5 fill-amber-400 text-amber-400" /> {r.rating.toFixed(1)}
        </span>
        <span className="inline-flex items-center gap-1">
          <Clock3 className="h-3.5 w-3.5 text-ink-400" /> {r.eta_minutes} min
        </span>
        <span className="inline-flex items-center gap-1">
          <MapPin className="h-3.5 w-3.5 text-ink-400" /> {r.distance_km.toFixed(1)} km
        </span>
        <span className={cn('font-semibold', r.delivery_fee === 0 ? 'text-sage-700' : 'text-ink-500')}>
          {r.delivery_fee === 0 ? 'Free delivery' : `${money(r.delivery_fee)} delivery`}
        </span>
      </div>

      <div className="mt-4 rounded-2xl bg-cream-50 px-3.5 py-3">
        <p className="text-[10.5px] font-bold uppercase tracking-[0.12em] text-ink-400">Top pick for you</p>
        <div className="mt-1.5 flex items-center gap-2">
          <p className="min-w-0 flex-1 truncate text-[13.5px] font-bold text-ink-900">{r.top_dish.name}</p>
          <p className="shrink-0 text-[13.5px] font-extrabold text-ink-950">{money(r.top_dish.total_for_one)}</p>
        </div>
      </div>

      <div className="mt-4 flex items-center justify-between gap-3 border-t border-ink-900/[0.06] pt-4">
        <div className="min-w-0">
          <p className="inline-flex items-center gap-1.5 text-[12px] font-bold text-sage-700">
            <ShieldCheck className="h-3.5 w-3.5" /> {r.safe_dish_count} safe {r.safe_dish_count === 1 ? 'dish' : 'dishes'}
          </p>
          <p className="mt-0.5 text-[11.5px] text-ink-400">
            {r.veg_dish_count} veg · from {money(r.cheapest_total_for_one)}
          </p>
        </div>
        <button type="button" onClick={onOpen} className="btn-soft btn-sm shrink-0">
          View menu <ArrowRight className="h-3.5 w-3.5" />
        </button>
      </div>
    </article>
  );
}

function MenuDrawer({
  restaurantId,
  restaurantName,
  onClose,
}: {
  restaurantId: string;
  restaurantName: string;
  onClose: () => void;
}) {
  const { user } = useAuth();
  const [menu, setMenu] = useState<MenuResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState('');

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await apiFetch<MenuResponse>(`/api/restaurants/${encodeURIComponent(restaurantId)}/menu`);
      setMenu(data);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [restaurantId]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    const prev = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      window.removeEventListener('keydown', onKey);
      document.body.style.overflow = prev;
    };
  }, [onClose]);

  const dishes: MenuDish[] = useMemo(() => {
    const all = menu?.dishes ?? [];
    const q = query.trim().toLowerCase();
    if (!q) return all;
    return all.filter((d) => d.name.toLowerCase().includes(q) || (d.category || '').toLowerCase().includes(q));
  }, [menu, query]);

  const profile = user?.profile;

  return (
    <div className="fixed inset-0 z-[70]">
      <motion.div
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0 }}
        className="absolute inset-0 bg-ink-950/45 backdrop-blur-[2px]"
        onClick={onClose}
        aria-hidden
      />
      <motion.aside
        initial={{ x: '100%' }}
        animate={{ x: 0 }}
        exit={{ x: '100%' }}
        transition={{ type: 'spring', damping: 34, stiffness: 360 }}
        className="absolute inset-y-0 right-0 flex w-full max-w-[560px] flex-col bg-cream-50 shadow-pop"
        role="dialog"
        aria-modal="true"
        aria-label={`${restaurantName} menu`}
      >
        <header className="flex items-start gap-3 border-b border-ink-900/[0.07] bg-white px-5 py-4">
          <div className="min-w-0 flex-1">
            <p className="text-[11px] font-bold uppercase tracking-[0.14em] text-brand-600">Menu</p>
            <h2 className="mt-0.5 truncate text-[19px] font-extrabold tracking-[-0.02em] text-ink-950">
              {menu?.restaurant?.name || restaurantName}
            </h2>
            {menu ? (
              <div className="mt-1.5 flex flex-wrap items-center gap-2 text-[12px] text-ink-500">
                <span className="font-semibold text-ink-700">{menu.restaurant.cuisine}</span>
                <span>·</span>
                <span className="inline-flex items-center gap-1">
                  <Star className="h-3 w-3 fill-amber-400 text-amber-400" /> {menu.restaurant.rating.toFixed(1)}
                </span>
                <span>·</span>
                <span>{menu.restaurant.distance_km?.toFixed(1)} km</span>
                <OpenBadge isOpen={menu.restaurant.is_accepting_orders} />
              </div>
            ) : null}
          </div>
          <button
            type="button"
            onClick={onClose}
            className="grid h-9 w-9 shrink-0 place-items-center rounded-xl text-ink-500 transition hover:bg-cream-100 hover:text-ink-900"
            aria-label="Close menu"
          >
            <X className="h-5 w-5" />
          </button>
        </header>

        <div className="min-h-0 flex-1 overflow-y-auto px-4 pb-28 pt-4 sm:px-5">
          {loading ? (
            <div className="space-y-3">
              {[0, 1, 2, 3].map((i) => (
                <div key={i} className="skeleton h-32 rounded-2xl" />
              ))}
            </div>
          ) : error ? (
            <div className="rounded-2xl border border-berry-200 bg-berry-50 p-5 text-center">
              <p className="text-[13.5px] font-semibold text-berry-700">{error}</p>
              <button type="button" onClick={() => void load()} className="btn-secondary btn-sm mt-3">
                <RefreshCw className="h-3.5 w-3.5" /> Try again
              </button>
            </div>
          ) : menu ? (
            <>
              {menu.restaurant.description ? (
                <p className="rounded-2xl bg-white px-4 py-3 text-[13px] leading-relaxed text-ink-600 ring-1 ring-ink-900/[0.05]">
                  {menu.restaurant.description}
                </p>
              ) : null}

              {menu.warning ? (
                <p className="mt-3 rounded-2xl border border-amber-200 bg-amber-50 px-4 py-3 text-[12.5px] font-medium text-amber-800">
                  {menu.warning}
                </p>
              ) : null}

              <div className="mt-3 flex flex-wrap items-center gap-2 rounded-2xl border border-sage-200 bg-sage-50 px-4 py-3">
                <ShieldCheck className="h-4 w-4 shrink-0 text-sage-700" />
                <p className="text-[12.5px] leading-relaxed text-sage-800">
                  <span className="font-bold">{menu.safe_dish_count}</span> dishes safe for your {dietLabel(profile?.diet)} profile
                  {profile?.allergens?.length ? ` · avoiding ${profile.allergens.map((a) => a.replace(/_/g, ' ')).join(', ')}` : ''}.
                  {menu.blocked_count > 0 ? (
                    <span className="text-sage-700/80"> {menu.blocked_count} hidden by the Food Safety Shield.</span>
                  ) : null}
                </p>
              </div>

              <div className="relative mt-4">
                <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-400" />
                <input
                  type="search"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="Search this menu…"
                  className="input pl-10"
                  aria-label="Search this menu"
                />
              </div>

              {dishes.length === 0 ? (
                <div className="mt-8 rounded-2xl border border-dashed border-ink-900/15 bg-white/60 p-8 text-center">
                  <p className="text-[14px] font-bold text-ink-800">No safe dishes match “{query}”.</p>
                  <p className="mt-1 text-[12.5px] text-ink-500">Try a different keyword, or ask Genie for close alternatives.</p>
                </div>
              ) : (
                <div className="mt-4 grid gap-3 sm:grid-cols-2">
                  {dishes.map((d) => (
                    <DishCard
                      key={d.dish_id}
                      dish={d}
                      restaurant={{ ...menu.restaurant, is_open: menu.restaurant.is_accepting_orders }}
                      showAllergens
                      compact
                    />
                  ))}
                </div>
              )}
            </>
          ) : null}
        </div>
      </motion.aside>
    </div>
  );
}

export default function ExplorePage() {
  const { user } = useAuth();
  const { cart, setCartOpen, cartCount } = useShop();
  const [tab, setTab] = useState<Tab>('foryou');

  // For you (discovery)
  const [discovery, setDiscovery] = useState<DiscoveryResponse | null>(null);
  const [discLoading, setDiscLoading] = useState(true);
  const [discError, setDiscError] = useState<string | null>(null);

  // Restaurants
  const [q, setQ] = useState('');
  const [cuisine, setCuisine] = useState('');
  const [openNow, setOpenNow] = useState(true);
  const [restaurants, setRestaurants] = useState<RestaurantListItem[]>([]);
  const [restLoading, setRestLoading] = useState(false);
  const [restError, setRestError] = useState<string | null>(null);
  const [restLoaded, setRestLoaded] = useState(false);

  // Menu drawer
  const [menuTarget, setMenuTarget] = useState<{ id: string; name: string } | null>(null);

  const loadDiscovery = useCallback(async () => {
    setDiscLoading(true);
    setDiscError(null);
    try {
      const data = await apiFetch<DiscoveryResponse>('/api/discovery');
      setDiscovery(data);
    } catch (err) {
      setDiscError(errorMessage(err));
    } finally {
      setDiscLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadDiscovery();
  }, [loadDiscovery]);

  const restRequestRef = useRef(0);
  const loadRestaurants = useCallback(async () => {
    const reqId = ++restRequestRef.current;
    setRestLoading(true);
    setRestError(null);
    try {
      const params = new URLSearchParams();
      if (user?.profile?.city) params.set('city', user.profile.city);
      if (cuisine) params.set('cuisine', cuisine);
      if (q.trim()) params.set('q', q.trim());
      params.set('open_now', openNow ? 'true' : 'false');
      params.set('limit', '30');
      const data = await apiFetch<RestaurantsResponse>(`/api/restaurants?${params.toString()}`);
      if (reqId !== restRequestRef.current) return;
      setRestaurants(data.restaurants ?? []);
      setRestLoaded(true);
    } catch (err) {
      if (reqId !== restRequestRef.current) return;
      setRestError(errorMessage(err));
    } finally {
      if (reqId === restRequestRef.current) setRestLoading(false);
    }
  }, [user?.profile?.city, cuisine, q, openNow]);

  // Load restaurants when the tab is first opened or filters change (debounced for text search).
  useEffect(() => {
    if (tab !== 'restaurants') return;
    const t = window.setTimeout(() => void loadRestaurants(), q ? 300 : 0);
    return () => window.clearTimeout(t);
  }, [tab, loadRestaurants, q]);

  const openRestaurant = useCallback((id: string, name: string) => {
    setMenuTarget({ id, name });
  }, []);

  const sections = (discovery?.sections ?? []).filter((s) => s.items?.length);

  return (
    <PageScroll>
      <PageHeader
        title="Explore"
        subtitle={
          profileLine(user?.profile?.diet, user?.profile?.allergens, user?.profile?.city)
        }
        actions={
          <div className="inline-flex rounded-2xl border border-ink-900/[0.08] bg-white p-1 shadow-soft">
            {(
              [
                { key: 'foryou', label: 'For you', icon: Sparkles },
                { key: 'restaurants', label: 'Restaurants', icon: Store },
              ] as const
            ).map((t) => {
              const Icon = t.icon;
              return (
                <button
                  key={t.key}
                  type="button"
                  onClick={() => setTab(t.key)}
                  className={cn(
                    'inline-flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-[13px] font-bold transition',
                    tab === t.key ? 'bg-ink-900 text-cream-50 shadow-soft' : 'text-ink-500 hover:bg-cream-100 hover:text-ink-900',
                  )}
                >
                  <Icon className="h-3.5 w-3.5" /> {t.label}
                </button>
              );
            })}
          </div>
        }
      />

      {tab === 'foryou' ? (
        discLoading && !discovery ? (
          <div className="space-y-8">
            {[0, 1].map((i) => (
              <div key={i}>
                <div className="skeleton h-6 w-52 rounded-lg" />
                <div className="mt-4 grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
                  {[0, 1, 2].map((j) => (
                    <div key={j} className="skeleton h-60 rounded-3xl" />
                  ))}
                </div>
              </div>
            ))}
          </div>
        ) : discError && !discovery ? (
          <div className="card p-8 text-center">
            <p className="text-[14px] font-semibold text-berry-700">{discError}</p>
            <button type="button" onClick={() => void loadDiscovery()} className="btn-secondary btn-sm mt-4">
              <RefreshCw className="h-3.5 w-3.5" /> Try again
            </button>
          </div>
        ) : (
          <>
            {discovery ? (
              <div className="mb-6 flex flex-wrap items-center gap-x-4 gap-y-2 rounded-2xl border border-sage-200 bg-sage-50/80 px-4 py-3">
                <span className="inline-flex items-center gap-2 text-[12.5px] font-bold text-sage-800">
                  <ShieldCheck className="h-4 w-4" /> Food Safety Shield is on
                </span>
                <span className="text-[12.5px] text-sage-800/80">{discovery.safety.note}</span>
                <button
                  type="button"
                  onClick={() => void loadDiscovery()}
                  className="ml-auto inline-flex items-center gap-1 rounded-lg px-2 py-1 text-[12px] font-bold text-sage-800 transition hover:bg-white"
                >
                  <RefreshCw className={cn('h-3.5 w-3.5', discLoading && 'animate-spin')} /> Refresh
                </button>
              </div>
            ) : null}

            {sections.length === 0 ? (
              <div className="card p-10 text-center">
                <span className="mx-auto grid h-12 w-12 place-items-center rounded-2xl bg-cream-100 text-ink-500">
                  <Compass className="h-5 w-5" />
                </span>
                <h2 className="mt-4 text-[17px] font-extrabold text-ink-950">Nothing to show here yet</h2>
                <p className="mx-auto mt-1.5 max-w-sm text-[13px] leading-relaxed text-ink-500">
                  We couldn&apos;t find open restaurants matching your diet and allergy profile in {discovery?.city ?? user?.profile?.city ?? 'your city'} right now.
                </p>
              </div>
            ) : (
              sections.map((s) => <DiscoverySectionBlock key={s.key} section={s} onRestaurantClick={openRestaurant} />)
            )}
          </>
        )
      ) : (
        <>
          {/* Filters */}
          <div className="card mb-5 p-4 sm:p-5">
            <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_200px_auto] sm:items-end">
              <div>
                <label htmlFor="rest-search" className="label">
                  Search
                </label>
                <div className="relative">
                  <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-400" />
                  <input
                    id="rest-search"
                    type="search"
                    className="input pl-10"
                    placeholder="Restaurant name, cuisine or dish…"
                    value={q}
                    onChange={(e) => setQ(e.target.value)}
                  />
                </div>
              </div>
              <div>
                <label htmlFor="rest-cuisine" className="label">
                  Cuisine
                </label>
                <select id="rest-cuisine" className="input" value={cuisine} onChange={(e) => setCuisine(e.target.value)}>
                  <option value="">All cuisines</option>
                  {CUISINES.map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </select>
              </div>
              <label className="flex cursor-pointer select-none items-center gap-2.5 rounded-xl border border-ink-900/10 bg-cream-50 px-3.5 py-2.5 text-[13px] font-semibold text-ink-700">
                <input
                  type="checkbox"
                  checked={openNow}
                  onChange={(e) => setOpenNow(e.target.checked)}
                  className="h-4 w-4 rounded border-ink-300 accent-brand-500"
                />
                Open now only
              </label>
            </div>
            <p className="mt-3 text-[12px] text-ink-400">
              Showing restaurants in <span className="font-semibold text-ink-600">{user?.profile?.city}</span>. Dishes are
              pre-filtered to your {dietLabel(user?.profile?.diet)} profile{user?.profile?.allergens?.length ? ' and allergies' : ''}.
            </p>
          </div>

          {restLoading && !restLoaded ? (
            <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
              {[0, 1, 2, 3, 4, 5].map((i) => (
                <div key={i} className="skeleton h-72 rounded-3xl" />
              ))}
            </div>
          ) : restError ? (
            <div className="card p-8 text-center">
              <p className="text-[14px] font-semibold text-berry-700">{restError}</p>
              <button type="button" onClick={() => void loadRestaurants()} className="btn-secondary btn-sm mt-4">
                <RefreshCw className="h-3.5 w-3.5" /> Try again
              </button>
            </div>
          ) : restaurants.length === 0 ? (
            <div className="card p-10 text-center">
              <span className="mx-auto grid h-12 w-12 place-items-center rounded-2xl bg-cream-100 text-ink-500">
                <UtensilsCrossed className="h-5 w-5" />
              </span>
              <h2 className="mt-4 text-[17px] font-extrabold text-ink-950">No restaurants match those filters</h2>
              <p className="mx-auto mt-1.5 max-w-sm text-[13px] leading-relaxed text-ink-500">
                Try clearing the search, picking another cuisine, or unticking “Open now only”. Some kitchens close on certain days.
              </p>
            </div>
          ) : (
            <>
              <div className="mb-3 flex items-center justify-between text-[12.5px] text-ink-500">
                <span>
                  <span className="font-bold text-ink-900">{restaurants.length}</span> {restaurants.length === 1 ? 'restaurant' : 'restaurants'}
                </span>
                {restLoading ? (
                  <span className="inline-flex items-center gap-1.5 text-[12px] text-ink-400">
                    <Loader2 className="h-3.5 w-3.5 animate-spin" /> Updating…
                  </span>
                ) : null}
              </div>
              <div className={cn('grid gap-4 sm:grid-cols-2 xl:grid-cols-3', restLoading && 'opacity-70 transition')}>
                {restaurants.map((r) => (
                  <RestaurantCard key={r.id} r={r} onOpen={() => openRestaurant(r.id, r.name)} />
                ))}
              </div>
            </>
          )}
        </>
      )}

      <AnimatePresence>
        {menuTarget ? (
          <MenuDrawer key={menuTarget.id} restaurantId={menuTarget.id} restaurantName={menuTarget.name} onClose={() => setMenuTarget(null)} />
        ) : null}
      </AnimatePresence>

      {/* Mobile/tablet: quick cart pill when items exist */}
      {cartCount > 0 ? (
        <button
          type="button"
          onClick={() => setCartOpen(true)}
          className="fixed bottom-[76px] right-4 z-30 inline-flex items-center gap-2 rounded-2xl bg-ink-900 px-4 py-3 text-[13px] font-bold text-cream-50 shadow-lift lg:hidden"
        >
          View cart · {money(cart?.totals?.total ?? 0)}
        </button>
      ) : null}
    </PageScroll>
  );
}

function profileLine(diet?: string, allergens?: string[], city?: string): string {
  const parts: string[] = [];
  parts.push(`Safe picks for your ${dietLabel(diet)} profile`);
  if (allergens?.length) parts.push(`avoiding ${allergens.map((a) => a.replace(/_/g, ' ')).join(', ')}`);
  if (city) parts.push(`in ${city}`);
  return parts.join(' · ') + '.';
}
