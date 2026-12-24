'use client';

import { useEffect, useRef, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import {
  AlertCircle,
  BadgeCheck,
  Bike,
  BookOpen,
  Check,
  ChevronDown,
  Loader2,
  ReceiptText,
  Search,
  ShoppingBag,
  Wrench,
  XCircle,
  type LucideIcon,
} from 'lucide-react';
import { cn } from '@/lib/format';

export interface ToolStep {
  id: string;
  tool: string;
  args?: Record<string, unknown>;
  status: 'running' | 'ok' | 'error';
  ms?: number;
  summary?: string;
  error?: string;
}

const TOOL_META: Record<string, { label: string; icon: LucideIcon }> = {
  search_restaurants: { label: 'Searching safe dishes', icon: Search },
  get_menu: { label: 'Reading the menu', icon: BookOpen },
  add_to_cart: { label: 'Updating your cart', icon: ShoppingBag },
  view_cart: { label: 'Checking your cart', icon: ShoppingBag },
  preview_order: { label: 'Preparing order preview', icon: ReceiptText },
  place_order: { label: 'Placing your order', icon: BadgeCheck },
  track_order: { label: 'Tracking your order', icon: Bike },
  cancel_order: { label: 'Cancelling your order', icon: XCircle },
};

function metaFor(tool: string) {
  return TOOL_META[tool] ?? { label: tool.replace(/_/g, ' '), icon: Wrench };
}

function argsPreview(args?: Record<string, unknown>): string {
  if (!args) return '';
  const parts: string[] = [];
  for (const [k, v] of Object.entries(args)) {
    if (v === null || v === undefined || v === '' || v === false) continue;
    const val = Array.isArray(v) ? `[${v.join(', ')}]` : typeof v === 'object' ? JSON.stringify(v) : String(v);
    parts.push(`${k.replace(/_/g, ' ')}: ${val.length > 42 ? val.slice(0, 40) + '…' : val}`);
    if (parts.length >= 3) break;
  }
  return parts.join(' · ');
}

export function ToolActivity({
  steps,
  live = false,
  defaultOpen,
  className,
}: {
  steps: ToolStep[];
  live?: boolean;
  defaultOpen?: boolean;
  className?: string;
}) {
  const [open, setOpen] = useState<boolean>(defaultOpen ?? live);
  const touched = useRef(false);
  const prevLive = useRef(live);

  useEffect(() => {
    if (prevLive.current !== live) {
      prevLive.current = live;
      if (!touched.current) setOpen(live);
    }
  }, [live]);

  if (!steps.length) return null;

  const totalMs = steps.reduce((sum, s) => sum + (s.ms ?? 0), 0);
  const running = steps.find((s) => s.status === 'running');
  const failed = steps.filter((s) => s.status === 'error').length;
  const lastStep = steps[steps.length - 1];
  const headerLabel = live
    ? running
      ? metaFor(running.tool).label + '…'
      : 'Genie is working…'
    : `${steps.length} step${steps.length === 1 ? '' : 's'}${failed ? ` · ${failed} blocked` : ''} · ${totalMs < 1000 ? `${totalMs} ms` : `${(totalMs / 1000).toFixed(1)} s`}`;
  const HeaderIcon = live ? Loader2 : failed ? AlertCircle : BadgeCheck;

  return (
    <div className={cn('rounded-2xl border border-ink-900/[0.06] bg-cream-50/80', className)}>
      <button
        type="button"
        onClick={() => {
          touched.current = true;
          setOpen((v) => !v);
        }}
        className="flex w-full items-center gap-2 px-3 py-2 text-left"
        aria-expanded={open}
      >
        <HeaderIcon
          className={cn(
            'h-3.5 w-3.5 shrink-0',
            live ? 'animate-spin text-brand-500' : failed ? 'text-berry-600' : 'text-sage-600',
          )}
        />
        <span className={cn('min-w-0 flex-1 truncate text-xs font-semibold', live ? 'text-ink-700' : 'text-ink-600')}>
          {headerLabel}
          {!live && lastStep ? (
            <span className="ml-1.5 font-normal text-ink-400">· via MCP</span>
          ) : null}
        </span>
        <span className="hidden shrink-0 items-center gap-1 text-[10px] font-medium uppercase tracking-wider text-ink-400 sm:inline-flex">
          {live ? 'live' : 'details'}
        </span>
        <ChevronDown className={cn('h-3.5 w-3.5 shrink-0 text-ink-400 transition', open && 'rotate-180')} />
      </button>
      <AnimatePresence initial={false}>
        {open ? (
          <motion.div
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: 'auto', opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={{ duration: 0.18 }}
            className="overflow-hidden"
          >
            <ul className="space-y-1.5 border-t border-ink-900/[0.05] px-3 py-2.5">
              {steps.map((step) => {
                const meta = metaFor(step.tool);
                const Icon = meta.icon;
                const preview = argsPreview(step.args);
                return (
                  <li key={step.id} className="flex items-start gap-2.5 text-xs">
                    <span
                      className={cn(
                        'mt-0.5 grid h-6 w-6 shrink-0 place-items-center rounded-lg',
                        step.status === 'running' && 'bg-brand-50 text-brand-600',
                        step.status === 'ok' && 'bg-sage-50 text-sage-700',
                        step.status === 'error' && 'bg-berry-50 text-berry-600',
                      )}
                    >
                      <Icon className="h-3.5 w-3.5" />
                    </span>
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-x-1.5 gap-y-0.5">
                        <span className="font-semibold text-ink-800">{meta.label}</span>
                        <code className="rounded bg-ink-900/[0.05] px-1 py-0.5 font-mono text-[10px] text-ink-500">{step.tool}</code>
                        {step.status === 'running' ? (
                          <span className="inline-flex items-center gap-1 text-[10.5px] font-medium text-brand-600">
                            <Loader2 className="h-3 w-3 animate-spin" /> running
                          </span>
                        ) : step.status === 'ok' ? (
                          <span className="inline-flex items-center gap-0.5 text-[10.5px] font-medium text-sage-700">
                            <Check className="h-3 w-3" /> {step.ms ?? 0} ms
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-0.5 text-[10.5px] font-medium text-berry-600">
                            <AlertCircle className="h-3 w-3" /> {step.error || 'blocked'}
                          </span>
                        )}
                      </div>
                      {preview ? <p className="mt-0.5 truncate font-mono text-[10.5px] text-ink-400">{preview}</p> : null}
                      {step.summary ? <p className="mt-0.5 text-[11.5px] leading-snug text-ink-500">{step.summary}</p> : null}
                    </div>
                  </li>
                );
              })}
            </ul>
          </motion.div>
        ) : null}
      </AnimatePresence>
    </div>
  );
}
