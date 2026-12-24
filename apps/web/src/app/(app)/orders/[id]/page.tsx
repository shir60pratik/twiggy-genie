'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { useParams } from 'next/navigation';
import {
  ArrowLeft,
  Bike,
  Check,
  Clock3,
  MapPin,
  MessageCircle,
  NotebookPen,
  ReceiptText,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Store,
  Wifi,
  WifiOff,
} from 'lucide-react';
import { PageScroll } from '@/components/AppShell';
import { OrderTracker, StatusPill, orderRef, statusLabel } from '@/components/OrderTracker';
import { VegMark } from '@/components/FoodBadge';
import { ApiError, apiFetch, apiRequest, errorMessage, readSse } from '@/lib/api';
import { clockTime, cn, dateTime, money } from '@/lib/format';
import type { Order, OrderStatus } from '@/lib/types';

const TERMINAL: OrderStatus[] = ['DELIVERED', 'CANCELLED'];

function isTerminal(order: Order | null): boolean {
  return Boolean(order && TERMINAL.includes(order.status));
}

export default function OrderDetailPage() {
  const params = useParams<{ id: string }>();
  const rawId = Array.isArray(params?.id) ? params.id[0] : params?.id;
  const orderId = rawId ? decodeURIComponent(rawId) : '';

  const [order, setOrder] = useState<Order | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [notFound, setNotFound] = useState(false);
  const [live, setLive] = useState<'connecting' | 'live' | 'offline'>('connecting');

  const load = useCallback(async () => {
    if (!orderId) return;
    setLoadError(null);
    setNotFound(false);
    try {
      const data = await apiFetch<Order>(`/api/orders/${encodeURIComponent(orderId)}`);
      setOrder(data);
    } catch (err) {
      if (err instanceof ApiError && (err.status === 404 || err.code === 'ORDER_NOT_FOUND')) {
        setNotFound(true);
      } else {
        setLoadError(errorMessage(err));
      }
    } finally {
      setLoading(false);
    }
  }, [orderId]);

  useEffect(() => {
    setLoading(true);
    setOrder(null);
    void load();
  }, [load]);

  const terminal = isTerminal(order);
  const streamKey = order ? order.order_id : '';

  // Subscribe to live order events once the order is loaded and while it is still in progress.
  useEffect(() => {
    if (!streamKey || terminal || !orderId) return;
    const controller = new AbortController();
    let stopped = false;
    let attempts = 0;
    setLive('connecting');

    (async () => {
      while (!stopped && !controller.signal.aborted && attempts < 60) {
        attempts += 1;
        try {
          const res = await apiRequest(`/api/orders/${encodeURIComponent(orderId)}/events`, {
            headers: { Accept: 'text/event-stream' },
            signal: controller.signal,
          });
          setLive('live');
          await readSse(
            res,
            (event, data) => {
              if (event !== 'order') return;
              const next = data as Order;
              if (!next?.order_id) return;
              setOrder((prev) => {
                // Never move an order backwards if an older poll response arrives late.
                if (prev && prev.order_id === next.order_id) {
                  const prevLen = prev.timeline?.length ?? 0;
                  const nextLen = next.timeline?.length ?? 0;
                  if (nextLen < prevLen && !TERMINAL.includes(next.status)) return prev;
                }
                return next;
              });
              if (TERMINAL.includes(next.status)) {
                stopped = true;
              }
            },
            controller.signal,
          );
        } catch (err) {
          if ((err as Error).name === 'AbortError' || controller.signal.aborted || stopped) return;
          // Network hiccup — mark offline and retry below.
        }
        if (stopped || controller.signal.aborted) return;
        setLive('offline');
        await new Promise((resolve) => window.setTimeout(resolve, 1500));
        // Refresh once in case the stream ended after a terminal transition we did not receive.
        try {
          const fresh = await apiFetch<Order>(`/api/orders/${encodeURIComponent(orderId)}`);
          if (controller.signal.aborted) return;
          setOrder(fresh);
          if (TERMINAL.includes(fresh.status)) {
            stopped = true;
            return;
          }
        } catch {
          /* retry stream */
        }
      }
      if (!stopped) setLive('offline');
    })();

    return () => {
      stopped = true;
      controller.abort();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [streamKey, terminal, orderId]);

  const timeline = useMemo(() => {
    if (!order) return [];
    return [...(order.timeline ?? [])].sort((a, b) => new Date(a.at).getTime() - new Date(b.at).getTime());
  }, [order]);

  const itemsCount = useMemo(() => (order?.items ?? []).reduce((s, i) => s + i.quantity, 0), [order]);

  if (loading) {
    return (
      <PageScroll>
        <div className="skeleton mb-5 h-8 w-40 rounded-lg" />
        <div className="skeleton mb-6 h-16 rounded-2xl" />
        <div className="grid gap-5 lg:grid-cols-[minmax(0,1.25fr)_minmax(0,0.9fr)]">
          <div className="skeleton h-72 rounded-3xl" />
          <div className="skeleton h-72 rounded-3xl" />
        </div>
      </PageScroll>
    );
  }

  if (notFound || (!order && !loadError)) {
    return (
      <PageScroll>
        <div className="card mx-auto mt-6 max-w-lg p-10 text-center">
          <span className="mx-auto grid h-14 w-14 place-items-center rounded-2xl bg-cream-100 text-ink-500">
            <ReceiptText className="h-6 w-6" />
          </span>
          <h1 className="mt-4 text-[21px] font-extrabold tracking-[-0.02em] text-ink-950">Order not found</h1>
          <p className="mx-auto mt-2 max-w-sm text-[13.5px] leading-relaxed text-ink-500">
            We couldn&apos;t find that order on your account. It may belong to a different user or the link may be mistyped.
          </p>
          <Link href="/orders" className="btn-primary mt-6">
            <ArrowLeft className="h-4 w-4" /> Back to orders
          </Link>
        </div>
      </PageScroll>
    );
  }

  if (loadError || !order) {
    return (
      <PageScroll>
        <div className="card mx-auto mt-6 max-w-lg p-10 text-center">
          <span className="mx-auto grid h-14 w-14 place-items-center rounded-2xl bg-berry-50 text-berry-600">
            <WifiOff className="h-6 w-6" />
          </span>
          <h1 className="mt-4 text-[21px] font-extrabold tracking-[-0.02em] text-ink-950">Couldn&apos;t load this order</h1>
          <p className="mx-auto mt-2 max-w-sm text-[13.5px] leading-relaxed text-ink-500">{loadError || 'Please try again.'}</p>
          <button type="button" onClick={() => void load()} className="btn-primary mt-6">
            <RefreshCw className="h-4 w-4" /> Try again
          </button>
        </div>
      </PageScroll>
    );
  }

  const ref = orderRef(order);
  const cancelled = order.status === 'CANCELLED';
  const delivered = order.status === 'DELIVERED';
  const addr = order.delivery_address;
  const addressLine = [addr?.line1, addr?.area, addr?.city].filter(Boolean).join(', ');

  return (
    <PageScroll>
      <Link
        href="/orders"
        className="mb-4 inline-flex items-center gap-1.5 rounded-lg px-1 py-1 text-[13px] font-bold text-ink-500 transition hover:text-brand-700"
      >
        <ArrowLeft className="h-4 w-4" /> All orders
      </Link>

      {/* Header */}
      <div className="mb-5 flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-[24px] font-extrabold tracking-[-0.025em] text-ink-950 sm:text-[28px]">
              {order.restaurant?.name ?? 'Your order'}
            </h1>
            <StatusPill status={order.status} />
          </div>
          <p className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-[12.5px] text-ink-500">
            <span>
              Order <span className="font-mono font-semibold text-ink-700">{order.order_number}</span>
            </span>
            <span className="text-ink-300">·</span>
            <span>Placed {dateTime(order.placed_at)}</span>
            {order.restaurant?.city ? (
              <>
                <span className="text-ink-300">·</span>
                <span>{order.restaurant.city}</span>
              </>
            ) : null}
          </p>
        </div>
        <div className="flex items-center gap-2">
          {!terminal ? (
            <span
              className={cn(
                'inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11.5px] font-bold',
                live === 'live'
                  ? 'border-sage-200 bg-sage-50 text-sage-700'
                  : live === 'offline'
                    ? 'border-amber-200 bg-amber-50 text-amber-800'
                    : 'border-ink-200 bg-white text-ink-500',
              )}
            >
              {live === 'live' ? <Wifi className="h-3.5 w-3.5" /> : <WifiOff className="h-3.5 w-3.5" />}
              {live === 'live' ? 'Live updates on' : live === 'offline' ? 'Reconnecting…' : 'Connecting…'}
            </span>
          ) : (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-ink-200 bg-white px-2.5 py-1 text-[11.5px] font-bold text-ink-500">
              <Check className="h-3.5 w-3.5" /> Final status
            </span>
          )}
          <Link href="/chat" className="btn-secondary btn-sm">
            <MessageCircle className="h-3.5 w-3.5" /> Ask Genie
          </Link>
        </div>
      </div>

      <div className="grid gap-5 lg:grid-cols-[minmax(0,1.3fr)_minmax(0,0.85fr)]">
        {/* Left: tracker + timeline */}
        <div className="space-y-5">
          <section className="card p-5 sm:p-6">
            <div className="mb-5 flex items-center justify-between gap-3">
              <div>
                <h2 className="text-[16px] font-extrabold tracking-[-0.01em] text-ink-950">Live tracking</h2>
                <p className="mt-0.5 text-[12.5px] text-ink-500">
                  {delivered
                    ? `Delivered at ${clockTime(order.delivered_at)}. Hope it was delicious!`
                    : cancelled
                      ? 'This order was cancelled and will not be delivered.'
                      : `Arriving in about ${order.eta_minutes} min${order.estimated_delivery_at ? ` · around ${clockTime(order.estimated_delivery_at)}` : ''}.`}
                </p>
              </div>
              <span className="hidden h-11 w-11 shrink-0 place-items-center rounded-2xl bg-brand-50 text-brand-600 sm:grid">
                <Bike className="h-5 w-5" />
              </span>
            </div>

            <OrderTracker order={order} onUpdated={(next) => setOrder(next)} />

            {order.is_simulated ? (
              <p className="mt-4 flex items-start gap-2 rounded-xl bg-cream-50 px-3 py-2.5 text-[11.5px] leading-relaxed text-ink-500">
                <Sparkles className="mt-0.5 h-3.5 w-3.5 shrink-0 text-brand-500" />
                <span>{order.tracking_note || 'Status is advanced by the order lifecycle simulator.'}</span>
              </p>
            ) : null}
          </section>

          <section className="card p-5 sm:p-6">
            <h2 className="text-[16px] font-extrabold tracking-[-0.01em] text-ink-950">Order journey</h2>
            <p className="mt-0.5 text-[12.5px] text-ink-500">Every status change, straight from the backend.</p>
            <ol className="relative mt-5 space-y-4 before:absolute before:bottom-2 before:left-[11px] before:top-2 before:w-px before:bg-ink-900/[0.08]">
              {timeline.map((ev, i) => {
                const latestEv = i === timeline.length - 1;
                const isCancel = ev.status === 'CANCELLED';
                return (
                  <li key={`${ev.status}-${ev.at}-${i}`} className="relative flex gap-3.5">
                    <span
                      className={cn(
                        'relative z-10 mt-0.5 grid h-[23px] w-[23px] shrink-0 place-items-center rounded-full ring-4 ring-white',
                        isCancel ? 'bg-berry-500 text-white' : latestEv && !delivered ? 'bg-brand-500 text-white' : 'bg-sage-500 text-white',
                      )}
                    >
                      <Check className="h-3 w-3" strokeWidth={3.5} />
                    </span>
                    <div className="min-w-0 flex-1 pb-0.5">
                      <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5">
                        <p className={cn('text-[13.5px] font-bold', isCancel ? 'text-berry-700' : 'text-ink-900')}>
                          {statusLabel(ev.status)}
                        </p>
                        <span className="text-[11.5px] font-medium text-ink-400">{clockTime(ev.at)}</span>
                      </div>
                      <p className="mt-0.5 text-[12.5px] leading-relaxed text-ink-500">{ev.message}</p>
                    </div>
                  </li>
                );
              })}
            </ol>
          </section>
        </div>

        {/* Right: items, bill, address */}
        <div className="space-y-5">
          <section className="card p-5 sm:p-6">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-[16px] font-extrabold tracking-[-0.01em] text-ink-950">Items</h2>
              <span className="text-[12px] font-semibold text-ink-400">
                {itemsCount} {itemsCount === 1 ? 'item' : 'items'}
              </span>
            </div>
            <ul className="mt-4 space-y-3">
              {order.items.map((it) => (
                <li key={it.dish_id} className="flex items-start gap-2.5">
                  <VegMark vegType={it.veg_type} className="mt-1" />
                  <div className="min-w-0 flex-1">
                    <p className="text-[13.5px] font-bold leading-snug text-ink-900">{it.name}</p>
                    <p className="mt-0.5 text-[11.5px] text-ink-400">
                      {money(it.unit_price)} × {it.quantity}
                    </p>
                  </div>
                  <p className="shrink-0 text-[13.5px] font-extrabold text-ink-950">{money(it.line_total)}</p>
                </li>
              ))}
            </ul>

            <div className="mt-5 space-y-2 border-t border-dashed border-ink-900/10 pt-4 text-[13px]">
              <div className="flex justify-between text-ink-600">
                <span>Item subtotal</span>
                <span className="font-semibold text-ink-800">{money(order.totals.subtotal)}</span>
              </div>
              <div className="flex justify-between text-ink-600">
                <span>Delivery fee</span>
                <span className={cn('font-semibold', order.totals.delivery_fee === 0 ? 'text-sage-700' : 'text-ink-800')}>
                  {order.totals.delivery_fee === 0 ? 'FREE' : money(order.totals.delivery_fee)}
                </span>
              </div>
              <div className="flex justify-between text-ink-600">
                <span>Packaging</span>
                <span className="font-semibold text-ink-800">{money(order.totals.packaging_fee)}</span>
              </div>
              <div className="flex justify-between text-ink-600">
                <span>GST ({Math.round((order.totals.tax_rate ?? 0.05) * 100)}%)</span>
                <span className="font-semibold text-ink-800">{money(order.totals.tax)}</span>
              </div>
              <div className="mt-3 flex items-baseline justify-between border-t border-ink-900/[0.08] pt-3">
                <span className="text-[14px] font-extrabold text-ink-950">Total paid</span>
                <span className="text-[19px] font-extrabold tracking-tight text-ink-950">{money(order.totals.total)}</span>
              </div>
            </div>

            {order.high_value || order.budget_overridden || order.budget_cap ? (
              <div className="mt-4 flex flex-wrap gap-1.5">
                {order.high_value ? (
                  <span className="chip bg-brand-50 text-[11px] font-semibold text-brand-800">High-value · double-confirmed</span>
                ) : null}
                {order.budget_overridden ? (
                  <span className="chip bg-amber-50 text-[11px] font-semibold text-amber-800">Budget cap overridden with your consent</span>
                ) : order.budget_cap ? (
                  <span className="chip bg-sage-50 text-[11px] font-semibold text-sage-700">Within your {money(order.budget_cap)} budget cap</span>
                ) : null}
              </div>
            ) : null}
          </section>

          <section className="card p-5 sm:p-6">
            <h2 className="text-[16px] font-extrabold tracking-[-0.01em] text-ink-950">Delivery details</h2>
            <div className="mt-4 flex items-start gap-3">
              <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-cream-100 text-ink-600">
                <MapPin className="h-4 w-4" />
              </span>
              <div className="min-w-0">
                <p className="text-[13px] font-bold text-ink-900">{addr?.label || 'Delivery address'}</p>
                <p className="mt-0.5 text-[12.5px] leading-relaxed text-ink-500">{addressLine || 'Saved address'}</p>
              </div>
            </div>
            {order.delivery_instructions ? (
              <div className="mt-3.5 flex items-start gap-3">
                <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-cream-100 text-ink-600">
                  <NotebookPen className="h-4 w-4" />
                </span>
                <div className="min-w-0">
                  <p className="text-[13px] font-bold text-ink-900">Instructions</p>
                  <p className="mt-0.5 text-[12.5px] leading-relaxed text-ink-500">{order.delivery_instructions}</p>
                </div>
              </div>
            ) : null}
            <div className="mt-4 flex items-start gap-3 border-t border-ink-900/[0.06] pt-4">
              <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-sage-50 text-sage-700">
                <ShieldCheck className="h-4 w-4" />
              </span>
              <div className="min-w-0">
                <p className="text-[13px] font-bold text-ink-900">Safety-checked at checkout</p>
                <p className="mt-0.5 text-[12px] leading-relaxed text-ink-500">
                  Every item was validated against your diet and allergy profile before the order was accepted, and the
                  confirmation ID was verified as yours, unexpired, single-use and bound to this exact cart.
                </p>
              </div>
            </div>
            {order.restaurant ? (
              <div className="mt-4 flex items-start gap-3 border-t border-ink-900/[0.06] pt-4">
                <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-cream-100 text-ink-600">
                  <Store className="h-4 w-4" />
                </span>
                <div className="min-w-0">
                  <p className="text-[13px] font-bold text-ink-900">{order.restaurant.name}</p>
                  <p className="mt-0.5 text-[12.5px] text-ink-500">
                    {order.restaurant.cuisine} · {order.restaurant.city}
                  </p>
                </div>
              </div>
            ) : null}
          </section>

          <div className="flex items-center gap-2 px-1 text-[11.5px] text-ink-400">
            <Clock3 className="h-3.5 w-3.5" />
            <span>
              Reference <span className="font-mono font-semibold text-ink-500">{ref}</span>
            </span>
          </div>
        </div>
      </div>
    </PageScroll>
  );
}
