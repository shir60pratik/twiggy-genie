'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { ArrowRight, Clock3, Loader2, MessageCircle, ReceiptText, RefreshCw, Store, UtensilsCrossed } from 'lucide-react';
import { PageHeader, PageScroll } from '@/components/AppShell';
import { StatusPill, orderRef, statusLabel } from '@/components/OrderTracker';
import { apiFetch, errorMessage } from '@/lib/api';
import { clockTime, dateTime, money } from '@/lib/format';
import type { Order } from '@/lib/types';

function isActive(o: Order): boolean {
  return o.status !== 'DELIVERED' && o.status !== 'CANCELLED';
}

export default function OrdersPage() {
  const [orders, setOrders] = useState<Order[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setError(null);
    try {
      const data = await apiFetch<{ orders: Order[] }>('/api/orders');
      setOrders(data.orders ?? []);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  // While there are live orders, poll so the list's status pills stay fresh even without opening the order.
  const hasActive = useMemo(() => (orders ?? []).some(isActive), [orders]);
  useEffect(() => {
    if (!hasActive) return;
    const t = window.setInterval(() => {
      void apiFetch<{ orders: Order[] }>('/api/orders')
        .then((data) => setOrders(data.orders ?? []))
        .catch(() => {
          /* keep last known list */
        });
    }, 8000);
    return () => window.clearInterval(t);
  }, [hasActive]);

  const active = (orders ?? []).filter(isActive);
  const past = (orders ?? []).filter((o) => !isActive(o));

  return (
    <PageScroll>
      <PageHeader
        title="Orders"
        subtitle="Follow every order from the kitchen to your door. Statuses update live while the restaurant and rider move ahead."
        actions={
          <button type="button" onClick={() => void load()} className="btn-secondary btn-sm">
            <RefreshCw className="h-3.5 w-3.5" /> Refresh
          </button>
        }
      />

      {loading && orders === null ? (
        <div className="space-y-3">
          {[0, 1, 2].map((i) => (
            <div key={i} className="skeleton h-28 rounded-3xl" />
          ))}
        </div>
      ) : error && orders === null ? (
        <div className="card p-8 text-center">
          <p className="text-[14px] font-semibold text-berry-700">{error}</p>
          <button type="button" onClick={() => void load()} className="btn-secondary btn-sm mt-4">
            <RefreshCw className="h-3.5 w-3.5" /> Try again
          </button>
        </div>
      ) : (orders ?? []).length === 0 ? (
        <div className="card flex flex-col items-center px-6 py-14 text-center">
          <span className="grid h-14 w-14 place-items-center rounded-2xl bg-brand-50 text-brand-600">
            <ReceiptText className="h-6 w-6" />
          </span>
          <h2 className="mt-5 text-[19px] font-extrabold tracking-[-0.02em] text-ink-950">No orders yet</h2>
          <p className="mx-auto mt-2 max-w-sm text-[13.5px] leading-relaxed text-ink-500">
            When you place your first order it will appear here with a live timeline you can follow all the way to delivery.
          </p>
          <Link href="/chat" className="btn-primary mt-6">
            <MessageCircle className="h-4 w-4" /> Ask Genie for a pick
          </Link>
        </div>
      ) : (
        <div className="space-y-8">
          {active.length > 0 ? (
            <section>
              <h2 className="mb-3 flex items-center gap-2 text-[13px] font-bold uppercase tracking-[0.12em] text-ink-400">
                <span className="relative flex h-2 w-2">
                  <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-brand-400 opacity-60" />
                  <span className="relative inline-flex h-2 w-2 rounded-full bg-brand-500" />
                </span>
                In progress · {active.length}
              </h2>
              <div className="grid gap-3.5 lg:grid-cols-2">
                {active.map((o) => (
                  <OrderRow key={orderRef(o)} order={o} />
                ))}
              </div>
            </section>
          ) : null}

          {past.length > 0 ? (
            <section>
              <h2 className="mb-3 text-[13px] font-bold uppercase tracking-[0.12em] text-ink-400">Past orders · {past.length}</h2>
              <div className="grid gap-3.5 lg:grid-cols-2">
                {past.map((o) => (
                  <OrderRow key={orderRef(o)} order={o} />
                ))}
              </div>
            </section>
          ) : null}
        </div>
      )}
    </PageScroll>
  );
}

function OrderRow({ order }: { order: Order }) {
  const ref = orderRef(order);
  const itemsCount = order.items_count ?? order.items.reduce((s, i) => s + i.quantity, 0);
  const latest = order.timeline?.[order.timeline.length - 1];
  const itemNames = order.items
    .slice(0, 2)
    .map((i) => `${i.name}${i.quantity > 1 ? ` ×${i.quantity}` : ''}`)
    .join(', ');
  const moreCount = order.items.length - 2;

  return (
    <Link
      href={`/orders/${encodeURIComponent(ref)}`}
      className="group card block p-4 transition hover:-translate-y-0.5 hover:border-brand-200 hover:shadow-lift sm:p-5"
    >
      <div className="flex items-start gap-3">
        <span className="grid h-11 w-11 shrink-0 place-items-center rounded-2xl bg-cream-100 text-ink-700">
          {order.restaurant ? <Store className="h-5 w-5" /> : <UtensilsCrossed className="h-5 w-5" />}
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-start justify-between gap-x-3 gap-y-1">
            <div className="min-w-0">
              <h3 className="truncate text-[15.5px] font-extrabold tracking-[-0.01em] text-ink-950">
                {order.restaurant?.name ?? 'Your order'}
              </h3>
              <p className="mt-0.5 text-[11.5px] font-medium text-ink-400">
                <span className="font-mono">{order.order_number}</span> · {dateTime(order.placed_at)}
              </p>
            </div>
            <StatusPill status={order.status} />
          </div>

          <p className="mt-2.5 line-clamp-1 text-[13px] text-ink-600">
            {itemNames}
            {moreCount > 0 ? ` +${moreCount} more` : ''}
          </p>

          <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1.5 text-[12.5px] text-ink-500">
            <span className="font-semibold text-ink-900">{money(order.totals?.total)}</span>
            <span>
              {itemsCount} {itemsCount === 1 ? 'item' : 'items'}
            </span>
            {isActive(order) ? (
              <span className="inline-flex items-center gap-1 font-semibold text-brand-700">
                <Clock3 className="h-3.5 w-3.5" />
                {order.estimated_delivery_at ? `ETA ${clockTime(order.estimated_delivery_at)}` : statusLabel(order.status)}
              </span>
            ) : (
              <span className="text-ink-400">
                {statusLabel(order.status)}
                {order.delivered_at ? ` · ${clockTime(order.delivered_at)}` : order.cancelled_at ? ` · ${clockTime(order.cancelled_at)}` : ''}
              </span>
            )}
            {isActive(order) ? <Loader2 className="ml-auto hidden h-3.5 w-3.5 animate-spin text-ink-300 sm:block" /> : null}
          </div>
          {latest && isActive(order) ? (
            <p className="mt-2 truncate rounded-lg bg-cream-50 px-2.5 py-1.5 text-[12px] font-medium text-ink-600">{latest.message}</p>
          ) : null}
        </div>
        <ArrowRight className="mt-1 hidden h-4 w-4 shrink-0 text-ink-300 transition group-hover:translate-x-0.5 group-hover:text-brand-600 sm:block" />
      </div>
    </Link>
  );
}
