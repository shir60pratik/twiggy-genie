'use client';

import { useState } from 'react';
import Link from 'next/link';
import { AnimatePresence, motion } from 'framer-motion';
import {
  ArrowRight,
  Bike,
  Check,
  ChefHat,
  ClipboardList,
  Clock3,
  PackageCheck,
  Store,
  XCircle,
  type LucideIcon,
} from 'lucide-react';
import { ApiError, apiFetch, errorMessage } from '@/lib/api';
import { ORDER_STATUS_LABEL, clockTime, cn, money } from '@/lib/format';
import type { Order, OrderStatus } from '@/lib/types';
import { useToast } from './ToastProvider';

const STEP_META: Record<string, { label: string; short: string; icon: LucideIcon }> = {
  PLACED: { label: 'Order placed', short: 'Placed', icon: ClipboardList },
  ACCEPTED: { label: 'Restaurant accepted', short: 'Accepted', icon: Store },
  PREPARING: { label: 'Being prepared', short: 'Preparing', icon: ChefHat },
  OUT_FOR_DELIVERY: { label: 'Out for delivery', short: 'On the way', icon: Bike },
  DELIVERED: { label: 'Delivered', short: 'Delivered', icon: PackageCheck },
};

export const DEFAULT_LIFECYCLE: OrderStatus[] = ['PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED'];

export function orderRef(order: Order): string {
  return order.order_id || order.id || order.order_number;
}

export function statusLabel(status: string): string {
  return ORDER_STATUS_LABEL[status] ?? order_status_fallback(status);
}

function order_status_fallback(status: string): string {
  return status
    .toLowerCase()
    .split('_')
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(' ');
}

export function StatusPill({ status, className }: { status: string; className?: string }) {
  const styles: Record<string, string> = {
    PLACED: 'bg-brand-50 text-brand-700 border-brand-200',
    ACCEPTED: 'bg-amber-50 text-amber-800 border-amber-200',
    PREPARING: 'bg-amber-50 text-amber-800 border-amber-200',
    OUT_FOR_DELIVERY: 'bg-sky-50 text-sky-700 border-sky-200',
    DELIVERED: 'bg-sage-50 text-sage-700 border-sage-200',
    CANCELLED: 'bg-berry-50 text-berry-700 border-berry-200',
  };
  const live = status === 'OUT_FOR_DELIVERY' || status === 'PREPARING';
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11.5px] font-bold',
        styles[status] ?? 'border-ink-200 bg-cream-50 text-ink-600',
        className,
      )}
    >
      <span className={cn('h-1.5 w-1.5 rounded-full bg-current', live && 'animate-pulse-soft')} />
      {statusLabel(status)}
    </span>
  );
}

interface OrderTrackerProps {
  order: Order;
  compact?: boolean;
  onUpdated?: (order: Order) => void;
  className?: string;
}

export function OrderTracker({ order, compact = false, onUpdated, className }: OrderTrackerProps) {
  const toast = useToast();
  const [confirming, setConfirming] = useState(false);
  const [reason, setReason] = useState('');
  const [cancelling, setCancelling] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const lifecycle = (order.lifecycle?.length ? order.lifecycle : DEFAULT_LIFECYCLE) as OrderStatus[];
  const ref = orderRef(order);
  const eventsByStatus = new Map<string, { at: string; message: string }>();
  for (const ev of order.timeline ?? []) {
    if (!eventsByStatus.has(ev.status)) eventsByStatus.set(ev.status, { at: ev.at, message: ev.message });
  }
  const cancelled = order.status === 'CANCELLED';
  const currentIndex = cancelled ? -1 : lifecycle.indexOf(order.status);
  const canCancel = (order.can_cancel ?? order.tracking?.can_cancel ?? false) && !cancelled && order.status !== 'DELIVERED';
  const latestEvent = (order.timeline ?? [])[order.timeline?.length - 1];

  const doCancel = async () => {
    setCancelling(true);
    setError(null);
    try {
      const updated = await apiFetch<Order>(`/api/orders/${encodeURIComponent(ref)}/cancel`, {
        method: 'POST',
        body: { reason: reason.trim() || undefined },
      });
      setConfirming(false);
      toast.push({ kind: 'info', message: 'Your order has been cancelled.' });
      onUpdated?.(updated);
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : errorMessage(err);
      setError(msg);
    } finally {
      setCancelling(false);
    }
  };

  if (compact) {
    const pct = cancelled ? 0 : Math.round(((currentIndex + 1) / lifecycle.length) * 100);
    return (
      <div className={cn('mt-3 rounded-2xl border border-ink-900/[0.07] bg-white p-3.5 shadow-soft', className)}>
        <div className="flex items-center justify-between gap-2">
          <div className="min-w-0">
            <p className="truncate text-[13px] font-bold text-ink-950">
              {order.restaurant?.name ?? 'Your order'}
              <span className="ml-1.5 font-mono text-[10.5px] font-medium text-ink-400">{order.order_number}</span>
            </p>
            <p className="mt-0.5 text-[11.5px] text-ink-500">
              {latestEvent?.message ?? statusLabel(order.status)}
            </p>
          </div>
          <StatusPill status={order.status} />
        </div>
        {!cancelled && order.status !== 'DELIVERED' ? (
          <div className="mt-2.5 h-1.5 overflow-hidden rounded-full bg-cream-200">
            <motion.div
              className="h-full rounded-full bg-gradient-to-r from-brand-400 to-brand-600"
              initial={{ width: 0 }}
              animate={{ width: `${Math.max(8, pct)}%` }}
              transition={{ duration: 0.5, ease: 'easeOut' }}
            />
          </div>
        ) : null}
        <div className="mt-2.5 flex items-center justify-between gap-2">
          <span className="inline-flex items-center gap-1 text-[11.5px] font-medium text-ink-500">
            <Clock3 className="h-3.5 w-3.5 text-ink-400" />
            {order.status === 'DELIVERED'
              ? `Delivered ${clockTime(order.delivered_at)}`
              : cancelled
                ? 'Order cancelled'
                : `ETA ${order.eta_minutes} min${order.estimated_delivery_at ? ` · ~${clockTime(order.estimated_delivery_at)}` : ''}`}
          </span>
          <Link
            href={`/orders/${encodeURIComponent(ref)}`}
            className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-[12px] font-bold text-brand-700 transition hover:bg-brand-50"
          >
            Track order <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div className={className}>
      {/* Stepper */}
      {cancelled ? (
        <div className="flex items-start gap-3 rounded-2xl border border-berry-200 bg-berry-50 p-4">
          <XCircle className="mt-0.5 h-5 w-5 shrink-0 text-berry-600" />
          <div>
            <p className="text-sm font-bold text-berry-700">Order cancelled</p>
            <p className="mt-0.5 text-xs text-berry-700/80">
              {order.cancel_reason || 'This order was cancelled.'}
              {order.cancelled_at ? ` · ${clockTime(order.cancelled_at)}` : ''}
            </p>
          </div>
        </div>
      ) : (
        <div className="relative">
          <div className="absolute left-[10%] right-[10%] top-5 h-0.5 rounded-full bg-cream-300" aria-hidden />
          <motion.div
            className="absolute left-[10%] top-5 h-0.5 origin-left rounded-full bg-gradient-to-r from-sage-500 to-brand-500"
            initial={{ width: 0 }}
            animate={{ width: `${currentIndex <= 0 ? 0 : (currentIndex / (lifecycle.length - 1)) * 80}%` }}
            transition={{ duration: 0.6, ease: 'easeOut' }}
            aria-hidden
          />
          <ol className="relative flex items-start justify-between">
            {lifecycle.map((step, idx) => {
              const meta = STEP_META[step] ?? { label: statusLabel(step), short: statusLabel(step), icon: Check };
              const Icon = meta.icon;
              const done = idx < currentIndex || order.status === 'DELIVERED';
              const current = idx === currentIndex && order.status !== 'DELIVERED';
              const ev = eventsByStatus.get(step);
              return (
                <li key={step} className="flex w-1/5 flex-col items-center px-0.5 text-center">
                  <span
                    className={cn(
                      'relative z-10 grid h-10 w-10 place-items-center rounded-full border-2 transition-colors duration-500',
                      done && 'border-sage-500 bg-sage-500 text-white',
                      current && 'border-brand-500 bg-brand-500 text-white shadow-glow',
                      !done && !current && 'border-cream-300 bg-cream-50 text-ink-300',
                    )}
                  >
                    <Icon className="h-[18px] w-[18px]" />
                    {current ? (
                      <span className="absolute inset-0 -z-10 animate-ping rounded-full bg-brand-400/40" aria-hidden />
                    ) : null}
                  </span>
                  <span
                    className={cn(
                      'mt-2 text-[11.5px] font-semibold leading-tight',
                      current ? 'text-brand-700' : done ? 'text-ink-800' : 'text-ink-400',
                    )}
                  >
                    <span className="hidden sm:inline">{meta.label}</span>
                    <span className="sm:hidden">{meta.short}</span>
                  </span>
                  <span className="mt-0.5 text-[10.5px] text-ink-400">{ev ? clockTime(ev.at) : current ? 'now' : ''}</span>
                </li>
              );
            })}
          </ol>
        </div>
      )}

      {/* Latest status message */}
      {!cancelled && latestEvent ? (
        <div className="mt-5 flex items-start gap-2.5 rounded-2xl bg-cream-50 px-4 py-3">
          <span className="mt-0.5 grid h-6 w-6 shrink-0 place-items-center rounded-full bg-brand-500/10 text-brand-600">
            <Check className="h-3.5 w-3.5" />
          </span>
          <div className="min-w-0 flex-1">
            <p className="text-[13px] font-semibold text-ink-800">{latestEvent.message}</p>
            <p className="text-[11px] text-ink-400">
              {clockTime(latestEvent.at)}
              {order.status !== 'DELIVERED'
                ? ` · estimated arrival ${clockTime(order.estimated_delivery_at)} (${order.eta_minutes} min ETA)`
                : ''}
            </p>
          </div>
        </div>
      ) : null}

      {/* Cancel flow */}
      {canCancel ? (
        <div className="mt-4">
          <AnimatePresence mode="wait" initial={false}>
            {!confirming ? (
              <motion.div key="cancel-btn" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
                <button type="button" className="btn-danger btn-sm" onClick={() => setConfirming(true)}>
                  <XCircle className="h-3.5 w-3.5" /> Cancel order
                </button>
                <p className="mt-1.5 text-[11px] text-ink-400">You can cancel while the order is Placed or Accepted.</p>
              </motion.div>
            ) : (
              <motion.div
                key="cancel-form"
                initial={{ opacity: 0, y: 4 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0 }}
                className="rounded-2xl border border-berry-200 bg-berry-50/60 p-3.5"
              >
                <p className="text-[13px] font-bold text-ink-900">Cancel this order?</p>
                <p className="mt-0.5 text-xs text-ink-500">This can&apos;t be undone. You won&apos;t be charged.</p>
                <input
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                  maxLength={200}
                  placeholder="Reason (optional)"
                  className="input mt-2.5 bg-white py-2 text-[13px]"
                />
                {error ? <p className="mt-2 text-xs font-medium text-berry-700">{error}</p> : null}
                <div className="mt-3 flex flex-wrap gap-2">
                  <button type="button" className="btn-danger btn-sm" onClick={() => void doCancel()} disabled={cancelling}>
                    {cancelling ? 'Cancelling…' : 'Yes, cancel order'}
                  </button>
                  <button
                    type="button"
                    className="btn-secondary btn-sm"
                    onClick={() => {
                      setConfirming(false);
                      setError(null);
                    }}
                    disabled={cancelling}
                  >
                    Keep order
                  </button>
                </div>
              </motion.div>
            )}
          </AnimatePresence>
        </div>
      ) : null}
    </div>
  );
}
