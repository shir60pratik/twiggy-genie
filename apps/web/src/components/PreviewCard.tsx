'use client';

import { useEffect, useMemo, useState } from 'react';
import { useRouter } from 'next/navigation';
import { AnimatePresence, motion } from 'framer-motion';
import {
  AlertTriangle,
  ArrowLeft,
  Check,
  Clock3,
  MapPin,
  ReceiptText,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  TriangleAlert,
} from 'lucide-react';
import { ApiError, apiFetch, errorMessage } from '@/lib/api';
import { clockFromNow, cn, money } from '@/lib/format';
import type { Order, Preview } from '@/lib/types';
import { useShop } from './ShopProvider';
import { useToast } from './ToastProvider';
import { VegMark } from './FoodBadge';

const STALE_CODES = new Set([
  'CONFIRMATION_EXPIRED',
  'CONFIRMATION_SUPERSEDED',
  'CONFIRMATION_CART_CHANGED',
  'CONFIRMATION_ALREADY_USED',
  'CONFIRMATION_NOT_FOUND',
  'EMPTY_CART',
]);

function previewTotal(p: Preview): number {
  return typeof p.totals?.total === 'number' ? p.totals.total : typeof p.total === 'number' ? p.total : 0;
}

export function PreviewCard({
  preview,
  onPlaced,
  onDismiss,
  className,
  hideDismiss = false,
}: {
  preview: Preview;
  onPlaced?: (order: Order) => void;
  onDismiss?: () => void;
  className?: string;
  hideDismiss?: boolean;
}) {
  const router = useRouter();
  const toast = useToast();
  const { applyPreview, refreshCart, setCartOpen } = useShop();

  const [now, setNow] = useState(() => Date.now());
  const [step, setStep] = useState<'idle' | 'extra'>('idle');
  const [highAck, setHighAck] = useState(false);
  const [budgetAck, setBudgetAck] = useState(false);
  const [placing, setPlacing] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [staleMsg, setStaleMsg] = useState<string | null>(null);

  // Reset per-confirmation local state whenever a new confirmation arrives.
  useEffect(() => {
    setStep('idle');
    setHighAck(false);
    setBudgetAck(false);
    setError(null);
    setStaleMsg(null);
  }, [preview.confirmation_id]);

  const expiresAt = useMemo(() => new Date(preview.expires_at).getTime(), [preview.expires_at]);
  const remainingMs = expiresAt - now;
  const expired = Number.isFinite(expiresAt) && remainingMs <= 0;

  useEffect(() => {
    if (expired) return;
    const t = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(t);
  }, [expired]);

  const total = previewTotal(preview);
  const highValue = Boolean(preview.high_value || preview.requires_high_value_confirmation);
  const overBudget = Boolean(preview.budget?.over_budget || preview.budget?.requires_budget_override_ack);
  const threshold = preview.high_value_threshold || 2000;
  const address = preview.address || preview.delivery_address || null;
  const needsExtra = highValue || overBudget;
  const frozen = expired || Boolean(staleMsg);

  const place = async (withAcks: boolean) => {
    if (placing || frozen) return;
    setPlacing(true);
    setError(null);
    try {
      const order = await apiFetch<Order>('/api/orders', {
        method: 'POST',
        body: {
          confirmation_id: preview.confirmation_id,
          acknowledge_high_value: withAcks && highValue,
          acknowledge_budget_override: withAcks && overBudget,
        },
      });
      applyPreview(null);
      toast.push({ kind: 'success', message: `Order ${order.order_number} placed. We're on it!` });
      void refreshCart();
      setCartOpen(false);
      onPlaced?.(order);
      router.push(`/orders/${encodeURIComponent(order.order_id)}`);
    } catch (err) {
      const code = err instanceof ApiError ? err.code : '';
      const msg = err instanceof ApiError ? err.message : errorMessage(err);
      if (STALE_CODES.has(code)) {
        setStaleMsg(msg);
        setStep('idle');
      } else {
        setError(msg);
      }
    } finally {
      setPlacing(false);
    }
  };

  const refreshPreview = async () => {
    if (refreshing) return;
    setRefreshing(true);
    setError(null);
    try {
      const fresh = await apiFetch<Preview>('/api/orders/preview', {
        method: 'POST',
        body: {
          address_id: address?.id ?? undefined,
          delivery_instructions: preview.delivery_instructions ?? undefined,
          accept_budget_override: overBudget,
        },
      });
      applyPreview(fresh);
      toast.push({ kind: 'info', message: 'Fresh preview created. Please confirm again.' });
    } catch (err) {
      setStaleMsg(err instanceof ApiError ? err.message : errorMessage(err));
    } finally {
      setRefreshing(false);
    }
  };

  const confirmDisabled = placing || frozen || (step === 'extra' && ((highValue && !highAck) || (overBudget && !budgetAck)));

  return (
    <motion.div
      layout
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      className={cn('overflow-hidden rounded-3xl border border-ink-900/[0.07] bg-white shadow-lift', className)}
    >
      {/* Header */}
      <div className="flex items-center gap-2.5 border-b border-ink-900/[0.05] bg-gradient-to-r from-cream-50 to-white px-4 py-3">
        <span className="grid h-8 w-8 place-items-center rounded-xl bg-brand-500/10 text-brand-600">
          <ReceiptText className="h-4 w-4" />
        </span>
        <div className="min-w-0 flex-1">
          <p className="text-[13.5px] font-extrabold tracking-tight text-ink-950">Order preview</p>
          <p className="truncate text-[11px] text-ink-500">{preview.restaurant?.name}</p>
        </div>
        <span
          className={cn(
            'inline-flex shrink-0 items-center gap-1 rounded-full border px-2 py-1 text-[11px] font-bold tabular-nums',
            expired ? 'border-berry-200 bg-berry-50 text-berry-700' : remainingMs < 60000 ? 'border-amber-200 bg-amber-50 text-amber-800' : 'border-ink-200 bg-white text-ink-600',
          )}
          title="This confirmation is single-use and expires"
        >
          <Clock3 className="h-3 w-3" />
          {expired ? 'Expired' : clockFromNow(preview.expires_at, now)}
        </span>
      </div>

      <div className="space-y-3.5 px-4 py-4">
        {/* Warnings */}
        {overBudget ? (
          <div className="flex items-start gap-2 rounded-2xl border border-amber-200 bg-amber-50 px-3 py-2.5 text-[12px] leading-snug text-amber-900">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
            <span>
              This order is <strong>{money(preview.budget.over_by ?? Math.max(0, total - (preview.budget.cap ?? total)))} over</strong> your{' '}
              {money(preview.budget.cap)} budget cap. You&apos;ll confirm the override explicitly below.
            </span>
          </div>
        ) : null}
        {highValue ? (
          <div className="flex items-start gap-2 rounded-2xl border border-amber-200 bg-amber-50 px-3 py-2.5 text-[12px] leading-snug text-amber-900">
            <TriangleAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
            <span>
              <strong>High-value order.</strong> Totals above {money(threshold)} need a second explicit confirmation before Genie places it.
            </span>
          </div>
        ) : null}

        {/* Items */}
        <ul className="space-y-2">
          {(preview.items ?? []).map((item) => (
            <li key={item.dish_id} className="flex items-start gap-2 text-[13px]">
              <span className="mt-0.5 grid h-5 min-w-5 place-items-center rounded-md bg-cream-100 px-1 text-[11px] font-bold text-ink-600">
                {item.quantity}×
              </span>
              <VegMark vegType={item.veg_type} className="mt-0.5" />
              <span className="min-w-0 flex-1 font-medium leading-snug text-ink-800">{item.name}</span>
              <span className="shrink-0 font-semibold tabular-nums text-ink-900">{money(item.line_total)}</span>
            </li>
          ))}
        </ul>

        {/* Bill */}
        <div className="rounded-2xl bg-cream-50 px-3.5 py-3 text-[12.5px]">
          <div className="flex justify-between text-ink-600">
            <span>Item total</span>
            <span className="tabular-nums">{money(preview.totals.subtotal)}</span>
          </div>
          <div className="mt-1 flex justify-between text-ink-600">
            <span>Delivery fee {preview.totals.free_delivery ? '· free over ₹599' : preview.totals.distance_km ? `· ${preview.totals.distance_km} km` : ''}</span>
            <span className="tabular-nums">{preview.totals.delivery_fee <= 0 ? 'FREE' : money(preview.totals.delivery_fee)}</span>
          </div>
          <div className="mt-1 flex justify-between text-ink-600">
            <span>GST ({Math.round((preview.totals.tax_rate ?? 0.05) * 100)}%)</span>
            <span className="tabular-nums">{money(preview.totals.tax, { exact: true })}</span>
          </div>
          <div className="mt-1 flex justify-between text-ink-600">
            <span>Packaging</span>
            <span className="tabular-nums">{money(preview.totals.packaging_fee)}</span>
          </div>
          <div className="mt-2 flex items-baseline justify-between border-t border-ink-900/10 pt-2">
            <span className="text-[13px] font-bold text-ink-900">To pay</span>
            <span className="text-[17px] font-extrabold tracking-tight text-ink-950 tabular-nums">{money(total, { exact: true })}</span>
          </div>
        </div>

        {/* Delivery */}
        <div className="flex items-start gap-2 text-[12px] text-ink-500">
          <MapPin className="mt-0.5 h-3.5 w-3.5 shrink-0 text-ink-400" />
          <div className="min-w-0">
            <p className="font-semibold text-ink-700">
              {address ? `${address.label ? address.label + ' · ' : ''}${address.line1}${address.area ? ', ' + address.area : ''}, ${address.city}` : 'Default delivery address'}
            </p>
            <p className="mt-0.5">
              Arrives in about <strong className="text-ink-700">{preview.eta_minutes} min</strong>
              {preview.delivery_estimate?.distance_km ? ` · ${preview.delivery_estimate.distance_km} km` : ''}
              {preview.delivery_instructions ? ` · “${preview.delivery_instructions}”` : ''}
            </p>
          </div>
        </div>

        <p className="flex items-start gap-1.5 text-[11.5px] leading-snug text-sage-700">
          <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          Every item was re-validated against your diet and allergen profile. This confirmation is bound to this exact cart and works once.
        </p>

        {/* Stale / expired */}
        <AnimatePresence initial={false}>
          {frozen ? (
            <motion.div
              initial={{ opacity: 0, height: 0 }}
              animate={{ opacity: 1, height: 'auto' }}
              exit={{ opacity: 0, height: 0 }}
              className="overflow-hidden"
            >
              <div className="rounded-2xl border border-berry-200 bg-berry-50 p-3 text-[12.5px] leading-snug text-berry-700">
                <p className="font-semibold">{staleMsg || 'This confirmation has expired.'}</p>
                <p className="mt-0.5 text-berry-700/80">Nothing was ordered. Refresh the preview to get a fresh confirmation — your cart is unchanged.</p>
                <div className="mt-2.5 flex flex-wrap gap-2">
                  <button
                    type="button"
                    onClick={() => void refreshPreview()}
                    disabled={refreshing}
                    className="btn-dark btn-sm"
                  >
                    {refreshing ? <RefreshCw className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
                    Refresh preview
                  </button>
                  {onDismiss ? (
                    <button
                      type="button"
                      className="btn-secondary btn-sm"
                      onClick={() => {
                        applyPreview(null);
                        onDismiss();
                      }}
                    >
                      Back to cart
                    </button>
                  ) : null}
                </div>
              </div>
            </motion.div>
          ) : null}
        </AnimatePresence>

        {/* Extra confirmation panel */}
        <AnimatePresence initial={false} mode="wait">
          {!frozen && step === 'extra' ? (
            <motion.div
              key="extra"
              initial={{ opacity: 0, y: 6 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -4 }}
              className="rounded-2xl border border-amber-300 bg-amber-50/80 p-3.5"
            >
              <p className="text-[13px] font-extrabold text-ink-950">One more confirmation, please</p>
              <p className="mt-1 text-[12px] leading-snug text-ink-600">
                {highValue
                  ? `This order totals ${money(total, { exact: true })}, which is above ${money(threshold)}. `
                  : ''}
                {overBudget ? `It is also ${money(Math.max(0, total - (preview.budget.cap ?? total)))} over your ${money(preview.budget.cap)} budget cap. ` : ''}
                Tick to confirm and tap the button to place it.
              </p>
              <div className="mt-2.5 space-y-2">
                {highValue ? (
                  <label className="flex cursor-pointer items-start gap-2 text-[12.5px] font-medium text-ink-800">
                    <input
                      type="checkbox"
                      checked={highAck}
                      onChange={(e) => setHighAck(e.target.checked)}
                      className="mt-0.5 h-4 w-4 rounded border-ink-300 accent-brand-600"
                    />
                    <span>I confirm this high-value total of {money(total, { exact: true })}.</span>
                  </label>
                ) : null}
                {overBudget ? (
                  <label className="flex cursor-pointer items-start gap-2 text-[12.5px] font-medium text-ink-800">
                    <input
                      type="checkbox"
                      checked={budgetAck}
                      onChange={(e) => setBudgetAck(e.target.checked)}
                      className="mt-0.5 h-4 w-4 rounded border-ink-300 accent-brand-600"
                    />
                    <span>I understand this exceeds my {money(preview.budget.cap)} budget cap and want to proceed anyway.</span>
                  </label>
                ) : null}
              </div>
              {error ? <p className="mt-2 rounded-xl bg-berry-50 px-2.5 py-2 text-[12px] font-medium text-berry-700">{error}</p> : null}
              <div className="mt-3 flex flex-wrap items-center gap-2">
                <button type="button" className="btn-primary flex-1" disabled={confirmDisabled} onClick={() => void place(true)}>
                  {placing ? 'Placing order…' : `Yes, place this order · ${money(total, { exact: true })}`}
                </button>
                <button
                  type="button"
                  className="btn-secondary"
                  disabled={placing}
                  onClick={() => {
                    setStep('idle');
                    setError(null);
                  }}
                >
                  <ArrowLeft className="h-3.5 w-3.5" /> Back
                </button>
              </div>
            </motion.div>
          ) : null}
        </AnimatePresence>

        {/* Primary action */}
        {!frozen && step === 'idle' ? (
          <div>
            {error ? <p className="mb-2 rounded-xl bg-berry-50 px-2.5 py-2 text-[12px] font-medium text-berry-700">{error}</p> : null}
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                className="btn-primary flex-1"
                disabled={placing || expired}
                onClick={() => (needsExtra ? setStep('extra') : void place(true))}
              >
                {placing ? (
                  'Placing order…'
                ) : needsExtra ? (
                  <>
                    <Sparkles className="h-4 w-4" /> Continue to confirm
                  </>
                ) : (
                  <>
                    <Check className="h-4 w-4" strokeWidth={2.6} /> Confirm &amp; place order
                  </>
                )}
              </button>
              {!hideDismiss && onDismiss ? (
                <button type="button" className="btn-ghost" disabled={placing} onClick={() => { applyPreview(null); onDismiss(); }}>
                  Keep editing
                </button>
              ) : null}
            </div>
            <p className="mt-2 text-center text-[11px] text-ink-400">
              Nothing is ordered until you confirm. Payment is simulated — no real charge.
            </p>
          </div>
        ) : null}
      </div>
    </motion.div>
  );
}
