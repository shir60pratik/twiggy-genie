'use client';

import { useState } from 'react';
import Link from 'next/link';
import { AnimatePresence, motion } from 'framer-motion';
import {
  AlertTriangle,
  ArrowRight,
  Check,
  ChevronDown,
  Clock3,
  Edit3,
  Loader2,
  Minus,
  Plus,
  ReceiptText,
  ShieldCheck,
  ShoppingBag,
  Sparkles,
  Trash2,
  Wallet,
  X,
} from 'lucide-react';
import { ApiError, apiFetch, errorMessage } from '@/lib/api';
import { cn, dietLabel, money } from '@/lib/format';
import type { Preview } from '@/lib/types';
import { useShop } from './ShopProvider';
import { useToast } from './ToastProvider';
import { PreviewCard } from './PreviewCard';
import { OpenBadge, VegMark } from './FoodBadge';

export function CartPanel({ onStartChat, onClose }: { onStartChat?: () => void; onClose?: () => void }) {
  const {
    cart,
    cartLoading,
    cartCount,
    preview,
    applyPreview,
    refreshCart,
    updateQuantity,
    removeItem,
    clearCart,
    applyBudgetCap,
    setCartOpen,
  } = useShop();
  const toast = useToast();

  const [busyId, setBusyId] = useState<string | null>(null);
  const [clearArmed, setClearArmed] = useState(false);
  const [budgetEditing, setBudgetEditing] = useState(false);
  const [capInput, setCapInput] = useState('');
  const [capBusy, setCapBusy] = useState(false);
  const [instructions, setInstructions] = useState('');
  const [previewBusy, setPreviewBusy] = useState(false);
  const [overrideOpen, setOverrideOpen] = useState(false);
  const [showInstructions, setShowInstructions] = useState(false);

  const items = cart?.items ?? [];
  const empty = !cart || items.length === 0;

  const armClear = () => {
    if (!clearArmed) {
      setClearArmed(true);
      window.setTimeout(() => setClearArmed(false), 3500);
      return;
    }
    setClearArmed(false);
    void clearCart();
  };

  const changeQty = async (dishId: string, next: number) => {
    if (busyId) return;
    setBusyId(dishId);
    if (next <= 0) await removeItem(dishId);
    else await updateQuantity(dishId, next);
    setBusyId(null);
  };

  const submitCap = async () => {
    const parsed = Number(capInput);
    if (!capInput.trim() || !Number.isFinite(parsed) || parsed <= 0) {
      toast.push({ kind: 'error', message: 'Enter a budget cap greater than ₹0.' });
      return;
    }
    setCapBusy(true);
    const ok = await applyBudgetCap(Math.round(parsed));
    setCapBusy(false);
    if (ok) {
      setBudgetEditing(false);
      setCapInput('');
    }
  };

  const removeCap = async () => {
    setCapBusy(true);
    await applyBudgetCap(null);
    setCapBusy(false);
  };

  const requestPreview = async (acceptOverride: boolean) => {
    if (!cart || previewBusy) return;
    setPreviewBusy(true);
    try {
      const data = await apiFetch<Preview>('/api/orders/preview', {
        method: 'POST',
        body: {
          delivery_instructions: instructions.trim() || undefined,
          accept_budget_override: acceptOverride,
        },
      });
      applyPreview(data);
      setOverrideOpen(false);
    } catch (err) {
      toast.push({ kind: 'error', message: err instanceof ApiError ? err.message : errorMessage(err), duration: 6500 });
    } finally {
      setPreviewBusy(false);
    }
  };

  const overBudget = Boolean(cart && cart.budget_cap !== null && cart.budget && !cart.budget.within_budget);
  const budgetPct = cart?.budget_cap && cart?.totals ? Math.min(100, Math.round((cart.totals.total / cart.budget_cap) * 100)) : 0;

  return (
    <div className="flex h-full min-h-0 flex-col bg-cream-50">
      {/* Header */}
      <div className="flex items-center gap-2.5 border-b border-ink-900/[0.06] px-4 py-3.5">
        <span className="grid h-8 w-8 place-items-center rounded-xl bg-ink-900 text-cream-50">
          <ShoppingBag className="h-4 w-4" />
        </span>
        <div className="min-w-0 flex-1">
          <p className="text-[14px] font-extrabold tracking-tight text-ink-950">
            {preview ? 'Confirm your order' : 'Your cart'}
            {cartCount > 0 && !preview ? (
              <span className="ml-1.5 rounded-full bg-brand-500/10 px-1.5 py-0.5 text-[11px] font-bold text-brand-700">{cartCount}</span>
            ) : null}
          </p>
          <p className="truncate text-[11.5px] text-ink-500">
            {preview ? 'Review the details, then confirm' : cart?.restaurant ? `${cart.restaurant.name} · ${cart.restaurant.cuisine}` : 'Live basket, safety-checked'}
          </p>
        </div>
        {empty && !preview && onClose ? (
          <button type="button" onClick={onClose} className="btn-ghost -mr-1.5 h-8 w-8 rounded-lg p-0" aria-label="Close cart">
            <X className="h-4 w-4" />
          </button>
        ) : null}
        {!empty && !preview ? (
          <button
            type="button"
            onClick={armClear}
            className={cn(
              'inline-flex shrink-0 items-center gap-1 rounded-lg px-2 py-1.5 text-[11.5px] font-semibold transition',
              clearArmed ? 'bg-berry-600 text-white' : 'text-ink-400 hover:bg-berry-50 hover:text-berry-700',
            )}
            title="Clear cart"
          >
            <Trash2 className="h-3.5 w-3.5" />
            {clearArmed ? 'Tap to confirm' : 'Clear'}
          </button>
        ) : null}
      </div>

      {/* Body */}
      <div className="min-h-0 flex-1 overflow-y-auto px-4 py-4">
        {cartLoading && !cart ? (
          <div className="space-y-3">
            {[0, 1, 2].map((i) => (
              <div key={i} className="skeleton h-16 rounded-2xl" />
            ))}
          </div>
        ) : preview ? (
          <div className="space-y-3">
            <PreviewCard preview={preview} onDismiss={() => applyPreview(null)} hideDismiss={false} />
            <button type="button" className="btn-ghost mx-auto flex text-xs" onClick={() => applyPreview(null)}>
              <Edit3 className="h-3.5 w-3.5" /> Edit cart instead
            </button>
          </div>
        ) : empty ? (
          <div className="flex h-full flex-col items-center justify-center px-4 pb-8 text-center">
            <div className="relative mb-4 grid h-20 w-20 place-items-center rounded-[28px] bg-white shadow-soft">
              <ShoppingBag className="h-8 w-8 text-brand-400" />
              <span className="absolute -right-1.5 -top-1.5 grid h-7 w-7 place-items-center rounded-full bg-sage-100 text-sage-700">
                <ShieldCheck className="h-4 w-4" />
              </span>
            </div>
            <p className="text-[15px] font-extrabold text-ink-950">Your cart is feeling light</p>
            <p className="mt-1 max-w-[230px] text-[12.5px] leading-relaxed text-ink-500">
              Tell Genie what you&apos;re craving — it finds safe dishes, adds them here and confirms before ordering.
            </p>
            <div className="mt-4 flex w-full max-w-[240px] flex-col gap-2">
              {onStartChat ? (
                <button type="button" className="btn-primary" onClick={onStartChat}>
                  <Sparkles className="h-4 w-4" /> Ask Genie for ideas
                </button>
              ) : (
                <Link href="/chat" className="btn-primary" onClick={() => setCartOpen(false)}>
                  <Sparkles className="h-4 w-4" /> Chat with Genie
                </Link>
              )}
              <Link href="/explore" className="btn-secondary" onClick={() => setCartOpen(false)}>
                Browse safe picks
              </Link>
            </div>
            <div className="mt-6 flex items-center gap-1.5 text-[11px] text-ink-400">
              <ShieldCheck className="h-3.5 w-3.5 text-sage-500" />
              Every dish is checked against your diet &amp; allergens
            </div>
          </div>
        ) : (
          <div className="space-y-4">
            {/* Restaurant + safety */}
            {cart?.restaurant ? (
              <div className="flex items-center justify-between gap-2 rounded-2xl border border-ink-900/[0.06] bg-white px-3 py-2.5">
                <div className="min-w-0">
                  <p className="truncate text-[13px] font-bold text-ink-900">{cart.restaurant.name}</p>
                  <p className="text-[11px] text-ink-500">
                    {cart.restaurant.cuisine} · ★ {cart.restaurant.rating}
                  </p>
                </div>
                <OpenBadge isOpen={cart.restaurant_open} />
              </div>
            ) : null}

            {cart && !cart.restaurant_open ? (
              <div className="flex items-start gap-2 rounded-2xl border border-berry-200 bg-berry-50 px-3 py-2.5 text-[12px] leading-snug text-berry-700">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                <span>This restaurant is closed right now and can&apos;t accept orders. Remove the items or try again later.</span>
              </div>
            ) : null}

            <div className="flex items-start gap-2 rounded-2xl border border-sage-200/70 bg-sage-50 px-3 py-2.5 text-[11.5px] leading-snug text-sage-800">
              <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-sage-600" />
              <span>
                <strong className="font-bold">Food Safety Shield</strong> · {cart?.safety.dishes_checked ?? items.length} item
                {(cart?.safety.dishes_checked ?? items.length) === 1 ? '' : 's'} re-checked for {dietLabel(cart?.safety.diet)}
                {cart?.safety.allergens_checked?.length
                  ? ` and no ${cart.safety.allergens_checked.map((a) => a.replace(/_/g, ' ')).join(', ')}`
                  : ''}
                .
              </span>
            </div>

            {/* Items */}
            <ul className="space-y-2.5">
              <AnimatePresence initial={false}>
                {items.map((item) => (
                  <motion.li
                    key={item.dish_id}
                    layout
                    initial={{ opacity: 0, y: 6 }}
                    animate={{ opacity: 1, y: 0 }}
                    exit={{ opacity: 0, x: -12, height: 0, marginTop: 0 }}
                    transition={{ duration: 0.18 }}
                    className="rounded-2xl border border-ink-900/[0.06] bg-white p-3"
                  >
                    <div className="flex items-start gap-2">
                      <VegMark vegType={item.veg_type} className="mt-0.5" />
                      <div className="min-w-0 flex-1">
                        <p className="text-[13px] font-bold leading-snug text-ink-950">{item.name}</p>
                        <p className="mt-0.5 text-[11px] text-ink-500">
                          {money(item.unit_price)} each
                          {item.jain_friendly ? ' · Jain-friendly' : ''}
                        </p>
                        {item.allergens.length ? (
                          <p className="mt-0.5 text-[10.5px] text-ink-400">Contains: {item.allergens.map((a) => a.replace(/_/g, ' ')).join(', ')}</p>
                        ) : null}
                      </div>
                      <button
                        type="button"
                        onClick={() => void changeQty(item.dish_id, 0)}
                        disabled={busyId === item.dish_id}
                        className="rounded-lg p-1.5 text-ink-300 transition hover:bg-berry-50 hover:text-berry-600 disabled:opacity-40"
                        aria-label={`Remove ${item.name}`}
                      >
                        <X className="h-3.5 w-3.5" />
                      </button>
                    </div>
                    <div className="mt-2.5 flex items-center justify-between">
                      <div className="inline-flex items-center rounded-xl border border-ink-900/10 bg-cream-50 p-0.5">
                        <button
                          type="button"
                          onClick={() => void changeQty(item.dish_id, item.quantity - 1)}
                          disabled={busyId === item.dish_id}
                          className="grid h-7 w-7 place-items-center rounded-lg text-ink-600 transition hover:bg-white disabled:opacity-40"
                          aria-label={`Decrease ${item.name} quantity`}
                        >
                          {busyId === item.dish_id ? <Loader2 className="h-3 w-3 animate-spin" /> : <Minus className="h-3.5 w-3.5" />}
                        </button>
                        <span className="w-7 text-center text-[13px] font-bold tabular-nums text-ink-900">{item.quantity}</span>
                        <button
                          type="button"
                          onClick={() => void changeQty(item.dish_id, item.quantity + 1)}
                          disabled={busyId === item.dish_id || item.quantity >= 20}
                          className="grid h-7 w-7 place-items-center rounded-lg text-ink-600 transition hover:bg-white disabled:opacity-40"
                          aria-label={`Increase ${item.name} quantity`}
                        >
                          <Plus className="h-3.5 w-3.5" />
                        </button>
                      </div>
                      <span className="text-[13.5px] font-extrabold tabular-nums text-ink-950">{money(item.line_total)}</span>
                    </div>
                  </motion.li>
                ))}
              </AnimatePresence>
            </ul>

            {/* Budget cap */}
            <div className="rounded-2xl border border-ink-900/[0.06] bg-white p-3">
              <div className="flex items-center gap-2">
                <Wallet className="h-4 w-4 text-ink-400" />
                <span className="flex-1 text-[12.5px] font-semibold text-ink-700">Budget cap</span>
                {cart?.budget_cap !== null && cart?.budget_cap !== undefined && !budgetEditing ? (
                  <div className="flex items-center gap-1">
                    <button type="button" onClick={() => { setBudgetEditing(true); setCapInput(String(cart.budget_cap)); }} className="rounded-md px-1.5 py-0.5 text-[11.5px] font-bold text-brand-700 hover:bg-brand-50">
                      {money(cart.budget_cap)}
                    </button>
                    <button type="button" onClick={() => void removeCap()} disabled={capBusy} className="rounded-md p-1 text-ink-300 hover:bg-ink-50 hover:text-ink-600" aria-label="Remove budget cap">
                      <X className="h-3.5 w-3.5" />
                    </button>
                  </div>
                ) : !budgetEditing ? (
                  <button type="button" onClick={() => setBudgetEditing(true)} className="rounded-lg px-2 py-1 text-[11.5px] font-bold text-brand-700 hover:bg-brand-50">
                    Set a cap
                  </button>
                ) : null}
              </div>

              {budgetEditing ? (
                <div className="mt-2 flex items-center gap-2">
                  <div className="relative flex-1">
                    <span className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[13px] font-semibold text-ink-400">₹</span>
                    <input
                      type="number"
                      inputMode="numeric"
                      min={1}
                      value={capInput}
                      onChange={(e) => setCapInput(e.target.value)}
                      onKeyDown={(e) => { if (e.key === 'Enter') void submitCap(); }}
                      placeholder="e.g. 500"
                      className="input py-2 pl-7 text-[13px]"
                    />
                  </div>
                  <button type="button" className="btn-dark btn-sm" onClick={() => void submitCap()} disabled={capBusy}>
                    {capBusy ? 'Saving…' : 'Save'}
                  </button>
                  <button type="button" className="btn-ghost btn-sm" onClick={() => { setBudgetEditing(false); setCapInput(''); }}>
                    Cancel
                  </button>
                </div>
              ) : cart?.budget_cap !== null && cart?.budget_cap !== undefined && cart?.totals ? (
                <div className="mt-2">
                  <div className="h-1.5 overflow-hidden rounded-full bg-cream-200">
                    <div
                      className={cn('h-full rounded-full transition-all duration-500', overBudget ? 'bg-amber-500' : 'bg-sage-500')}
                      style={{ width: `${Math.max(6, Math.min(100, budgetPct))}%` }}
                    />
                  </div>
                  <p className={cn('mt-1.5 text-[11px] font-medium', overBudget ? 'text-amber-800' : 'text-ink-500')}>
                    {overBudget
                      ? `Over budget by ${money(cart.budget.over_by)} — review with an explicit override below.`
                      : `${money(Math.max(0, cart.budget_cap - cart.totals.total))} left of your ${money(cart.budget_cap)} cap.`}
                  </p>
                </div>
              ) : (
                <p className="mt-1 text-[11px] text-ink-400">Optional. Cap the all-in total (food + delivery + taxes). Genie asks before exceeding it.</p>
              )}
            </div>

            {/* Totals */}
            {cart?.totals ? (
              <div className="rounded-2xl border border-ink-900/[0.06] bg-white p-3.5">
                <div className="space-y-1.5 text-[12.5px] text-ink-600">
                  <div className="flex justify-between">
                    <span>Item total</span>
                    <span className="tabular-nums">{money(cart.totals.subtotal)}</span>
                  </div>
                  <div className="flex justify-between">
                    <span>Delivery fee</span>
                    <span className="tabular-nums">{cart.totals.delivery_fee <= 0 ? <span className="font-semibold text-sage-700">FREE</span> : money(cart.totals.delivery_fee)}</span>
                  </div>
                  <div className="flex justify-between">
                    <span>GST ({Math.round((cart.totals.tax_rate ?? 0.05) * 100)}%)</span>
                    <span className="tabular-nums">{money(cart.totals.tax, { exact: true })}</span>
                  </div>
                  <div className="flex justify-between">
                    <span>Packaging</span>
                    <span className="tabular-nums">{money(cart.totals.packaging_fee)}</span>
                  </div>
                </div>
                <div className="mt-2.5 flex items-baseline justify-between border-t border-ink-900/10 pt-2.5">
                  <span className="text-[13px] font-bold text-ink-900">Total</span>
                  <span className="text-[19px] font-extrabold tracking-tight tabular-nums text-ink-950">{money(cart.totals.total, { exact: true })}</span>
                </div>
                <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-ink-500">
                  <span className="inline-flex items-center gap-1">
                    <Clock3 className="h-3.5 w-3.5 text-ink-400" /> ~{cart.eta_minutes} min (prep {cart.delivery_estimate?.prep_minutes ?? '—'} + travel {cart.delivery_estimate?.travel_minutes ?? '—'})
                  </span>
                  {cart.delivery_estimate?.distance_km !== undefined ? <span>{cart.delivery_estimate.distance_km} km away</span> : null}
                </div>
                {!cart.totals.free_delivery && cart.totals.subtotal < 599 ? (
                  <p className="mt-2 rounded-xl bg-cream-50 px-2.5 py-1.5 text-[11px] text-ink-500">
                    Add {money(599 - cart.totals.subtotal)} more for free delivery.
                  </p>
                ) : null}
              </div>
            ) : null}

            {/* Delivery instructions */}
            <div>
              <button
                type="button"
                onClick={() => setShowInstructions((v) => !v)}
                className="flex w-full items-center justify-between rounded-xl px-1 py-1 text-[12px] font-semibold text-ink-500 hover:text-ink-800"
              >
                <span>Delivery instructions (optional)</span>
                <ChevronDown className={cn('h-3.5 w-3.5 transition', showInstructions && 'rotate-180')} />
              </button>
              <AnimatePresence initial={false}>
                {showInstructions ? (
                  <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: 'auto', opacity: 1 }} exit={{ height: 0, opacity: 0 }} className="overflow-hidden">
                    <textarea
                      value={instructions}
                      onChange={(e) => setInstructions(e.target.value)}
                      maxLength={300}
                      rows={2}
                      placeholder="e.g. Leave at the door, ring the bell once"
                      className="input mt-1.5 resize-none text-[13px]"
                    />
                  </motion.div>
                ) : null}
              </AnimatePresence>
            </div>
          </div>
        )}
      </div>

      {/* Footer CTA */}
      {!preview && !empty && cart ? (
        <div className="border-t border-ink-900/[0.06] bg-white/80 px-4 py-3.5 backdrop-blur">
          {overrideOpen ? (
            <div className="rounded-2xl border border-amber-300 bg-amber-50 p-3">
              <p className="text-[12.5px] font-bold text-ink-900">Go over your {money(cart.budget_cap)} budget?</p>
              <p className="mt-0.5 text-[11.5px] leading-snug text-ink-600">
                Your cart totals {money(cart.totals?.total)} — {money(cart.budget.over_by)} over the cap. You&apos;ll be asked to confirm the override again before placing the order.
              </p>
              <div className="mt-2.5 flex gap-2">
                <button type="button" className="btn-dark btn-sm flex-1" disabled={previewBusy} onClick={() => void requestPreview(true)}>
                  {previewBusy ? 'Preparing…' : 'Yes, review anyway'}
                </button>
                <button type="button" className="btn-secondary btn-sm" disabled={previewBusy} onClick={() => setOverrideOpen(false)}>
                  Cancel
                </button>
              </div>
            </div>
          ) : (
            <>
              {cart.can_preview ? (
                <button type="button" className="btn-primary btn-lg w-full" disabled={previewBusy} onClick={() => void requestPreview(false)}>
                  {previewBusy ? <Loader2 className="h-4 w-4 animate-spin" /> : <ReceiptText className="h-4 w-4" />}
                  {previewBusy ? 'Preparing preview…' : 'Review order'}
                  {!previewBusy && cart.totals ? <span className="ml-1 font-extrabold">{money(cart.totals.total, { exact: true })}</span> : null}
                </button>
              ) : overBudget ? (
                <>
                  <div className="mb-2 flex items-start gap-2 text-[11.5px] leading-snug text-amber-800">
                    <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                    <span>Your cart is {money(cart.budget.over_by)} over the {money(cart.budget_cap)} cap. Reviewing needs your explicit override.</span>
                  </div>
                  <button type="button" className="btn-dark btn-lg w-full" disabled={previewBusy} onClick={() => setOverrideOpen(true)}>
                    <Wallet className="h-4 w-4" /> Review with budget override
                  </button>
                </>
              ) : (
                <button type="button" className="btn-primary btn-lg w-full" disabled>
                  <ReceiptText className="h-4 w-4" /> Review order
                </button>
              )}
              <p className="mt-2 flex items-center justify-center gap-1.5 text-center text-[11px] text-ink-400">
                <Check className="h-3 w-3 text-sage-600" /> Preview first — nothing is ordered until you confirm.
              </p>
            </>
          )}
        </div>
      ) : null}
    </div>
  );
}

/** Mobile / overlay cart drawer rendered by AppShell. Hidden on xl screens when chat pane is visible. */
export function CartSheet({ chatPage, onStartChat }: { chatPage: boolean; onStartChat?: () => void }) {
  const { cartOpen, setCartOpen } = useShop();
  return (
    <AnimatePresence>
      {cartOpen ? (
        <div className={cn('fixed inset-0 z-[70]', chatPage ? 'xl:hidden' : '')}>
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="absolute inset-0 bg-ink-950/45 backdrop-blur-[2px]"
            onClick={() => setCartOpen(false)}
            aria-hidden
          />
          <motion.aside
            initial={{ x: '100%' }}
            animate={{ x: 0 }}
            exit={{ x: '100%' }}
            transition={{ type: 'spring', damping: 32, stiffness: 360 }}
            className="absolute inset-y-0 right-0 flex w-full max-w-[400px] flex-col shadow-pop"
            role="dialog"
            aria-label="Your cart"
          >
            <button
              type="button"
              onClick={() => setCartOpen(false)}
              className="absolute left-[-52px] top-4 hidden h-10 w-10 place-items-center rounded-full bg-white text-ink-700 shadow-lift sm:grid"
              aria-label="Close cart"
            >
              <X className="h-4 w-4" />
            </button>
            <CartPanel
              onClose={() => setCartOpen(false)}
              onStartChat={
                onStartChat
                  ? () => {
                      setCartOpen(false);
                      onStartChat();
                    }
                  : undefined
              }
            />
          </motion.aside>
        </div>
      ) : null}
    </AnimatePresence>
  );
}
