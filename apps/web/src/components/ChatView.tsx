'use client';

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import { AnimatePresence, motion } from 'framer-motion';
import {
  AlertCircle,
  ArrowDown,
  ArrowUp,
  Flame,
  IceCreamCone,
  Leaf,
  LockKeyhole,
  ShieldCheck,
  Soup,
  Sparkles,
  Square,
  Store,
  UtensilsCrossed,
  type LucideIcon,
} from 'lucide-react';
import { ApiError, apiFetch, apiRequest, errorMessage, readSse } from '@/lib/api';
import { cn, dietLabel } from '@/lib/format';
import type {
  CartView,
  ChatMessage,
  ChatToolStep,
  ConversationDetail,
  ConversationSummary,
  EngineStatus,
  GenieSuggestion,
  Order,
  Preview,
  SuggestionsResponse,
} from '@/lib/types';
import { useAuth } from './AuthProvider';
import { useChatSessions } from './ChatSessionsProvider';
import { useShop } from './ShopProvider';
import { useToast } from './ToastProvider';
import { FormattedText } from './FormattedText';
import { ToolActivity } from './ToolActivity';
import { RecommendationCards } from './RecommendationCards';
import { PreviewCard } from './PreviewCard';
import { OrderTracker } from './OrderTracker';
import { CartPanel } from './CartPanel';

const SUGGESTION_ICONS: Record<string, LucideIcon> = {
  flame: Flame,
  leaf: Leaf,
  utensils: UtensilsCrossed,
  soup: Soup,
  'ice-cream': IceCreamCone,
  store: Store,
};

const FALLBACK_SUGGESTIONS: GenieSuggestion[] = [
  { label: 'Spicy under ₹300', text: 'Something spicy for dinner under ₹300, no peanuts', icon: 'flame' },
  { label: 'Light Jain lunch', text: 'Light Jain lunch that arrives within 30 minutes', icon: 'leaf' },
  { label: 'Paneer butter masala for two', text: 'Order paneer butter masala for two', icon: 'utensils' },
  { label: 'Chinese without soy', text: 'Chinese dinner without soy', icon: 'soup' },
  { label: 'Dessert under ₹150', text: 'A dessert under ₹150, no tree nuts', icon: 'ice-cream' },
  { label: 'Order from Spice House', text: 'Order from Spice House, whatever they recommend', icon: 'store' },
];

const DONE_ERROR = 'Something went wrong while Genie was working on that. Please try again.';

function makeLiveMessage(content: string, created?: string): ChatMessage {
  return { id: `u-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`, role: 'user', content, created_at: created };
}

function TypingDots() {
  return (
    <span className="flex items-center gap-1.5 px-0.5 py-1.5" aria-label="Genie is typing">
      <span className="typing-dot h-2 w-2 rounded-full bg-brand-500" />
      <span className="typing-dot h-2 w-2 rounded-full bg-brand-500" />
      <span className="typing-dot h-2 w-2 rounded-full bg-brand-500" />
    </span>
  );
}

function mapHistory(detail: ConversationDetail): ChatMessage[] {
  const msgs: ChatMessage[] = (detail.messages ?? []).map((m, i) => ({
    ...m,
    id: m.id || `hist-${i}`,
    cards: m.cards ?? [],
    toolSteps: (m.tool_trace ?? []).map((t, j) => ({
      id: t.id || `hist-t-${i}-${j}`,
      tool: t.tool,
      args: t.args,
      status: t.ok ? 'ok' : 'error',
      ms: t.ms,
      summary: t.summary,
      error: t.error?.code || t.error?.message || (t.blocked_by_guard ? 'blocked' : undefined),
    })),
  }));

  if (detail.last_order) {
    let target = -1;
    for (let i = msgs.length - 1; i >= 0; i--) {
      const m = msgs[i];
      if (m.role === 'assistant' && m.toolSteps?.some((s) => s.tool === 'place_order' || s.tool === 'cancel_order')) {
        target = i;
        break;
      }
    }
    if (target === -1) {
      for (let i = msgs.length - 1; i >= 0; i--) {
        if (msgs[i].role === 'assistant') {
          target = i;
          break;
        }
      }
    }
    if (target >= 0) msgs[target] = { ...msgs[target], orderPlaced: detail.last_order };
  }

  if (detail.preview) {
    for (let i = msgs.length - 1; i >= 0; i--) {
      if (msgs[i].role === 'assistant') {
        msgs[i] = { ...msgs[i], preview: detail.preview };
        break;
      }
    }
  }
  return msgs;
}

export function ChatView() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const activeId = searchParams.get('c');
  const { user } = useAuth();
  const { conversations, refreshConversations } = useChatSessions();
  const { applyPreview, preview, setCartFromServer, refreshCart } = useShop();
  const toast = useToast();

  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [loadingConversation, setLoadingConversation] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [input, setInput] = useState('');
  const [streaming, setStreaming] = useState(false);
  const [suggestions, setSuggestions] = useState<GenieSuggestion[]>(FALLBACK_SUGGESTIONS);
  const [greeting, setGreeting] = useState<string>('');
  const [suggestionsLoaded, setSuggestionsLoaded] = useState(false);
  const [engineInfo, setEngineInfo] = useState<{ engine: string; model?: string; provider?: string } | null>(null);
  const [showJump, setShowJump] = useState(false);

  const scrollRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const atBottomRef = useRef(true);
  const streamAbortRef = useRef<AbortController | null>(null);
  const activeIdRef = useRef<string | null>(activeId);
  const currentConvIdRef = useRef<string | null>(null);
  const hydratedRef = useRef(false);
  const urlConvIdRef = useRef<string | null>(activeId);

  const activeConversation: ConversationSummary | undefined = useMemo(
    () => conversations.find((c) => c.id === activeId),
    [conversations, activeId],
  );

  // --- load conversation when the URL conversation changes --------------------------------
  useEffect(() => {
    const target = activeId;
    activeIdRef.current = target;
    urlConvIdRef.current = target;

    // The URL just caught up with the conversation we are already showing / streaming.
    if (target && target === currentConvIdRef.current && hydratedRef.current) {
      return;
    }

    // Switching conversations or starting a new chat: stop any in-flight stream.
    if (streamAbortRef.current) {
      streamAbortRef.current.abort();
      streamAbortRef.current = null;
      setStreaming(false);
    }

    currentConvIdRef.current = target;
    hydratedRef.current = false;
    setMessages([]);
    setLoadError(null);
    setShowJump(false);
    atBottomRef.current = true;

    if (!target) {
      hydratedRef.current = true;
      setLoadingConversation(false);
      return;
    }

    let cancelled = false;
    setLoadingConversation(true);
    apiFetch<ConversationDetail>(`/api/genie/conversations/${encodeURIComponent(target)}`)
      .then((detail) => {
        if (cancelled) return;
        setMessages(mapHistory(detail));
        if (detail.preview) applyPreview(detail.preview);
        hydratedRef.current = true;
        atBottomRef.current = true;
      })
      .catch((err) => {
        if (cancelled) return;
        if (err instanceof ApiError && err.status === 404) {
          currentConvIdRef.current = null;
          setLoadError('That conversation no longer exists.');
          router.replace('/chat');
          return;
        }
        setLoadError(errorMessage(err));
        hydratedRef.current = true;
      })
      .finally(() => {
        if (!cancelled) {
          setLoadingConversation(false);
          void refreshConversations();
        }
      });

    return () => {
      cancelled = true;
    };
  }, [activeId, applyPreview, refreshConversations, router]);

  // Abort an in-flight stream on unmount.
  useEffect(() => {
    return () => {
      streamAbortRef.current?.abort();
    };
  }, []);

  // --- suggestions + engine status ---------------------------------------------------------
  useEffect(() => {
    let cancelled = false;
    apiFetch<SuggestionsResponse>('/api/genie/suggestions')
      .then((data) => {
        if (cancelled) return;
        if (data.suggestions?.length) setSuggestions(data.suggestions);
        if (data.greeting) setGreeting(data.greeting);
      })
      .catch(() => {
        /* keep fallback suggestions */
      })
      .finally(() => {
        if (!cancelled) setSuggestionsLoaded(true);
      });
    apiFetch<EngineStatus>('/api/genie/status')
      .then((data) => {
        if (!cancelled) setEngineInfo({ engine: data.engine, model: data.model, provider: data.provider });
      })
      .catch(() => {
        /* optional */
      });
    return () => {
      cancelled = true;
    };
  }, []);

  // --- scroll behaviour ---------------------------------------------------------------------
  const scrollToBottom = useCallback((behavior: ScrollBehavior = 'auto') => {
    const el = scrollRef.current;
    if (!el) return;
    atBottomRef.current = true;
    setShowJump(false);
    el.scrollTo({ top: el.scrollHeight, behavior });
  }, []);

  const handleScroll = useCallback(() => {
    const el = scrollRef.current;
    if (!el) return;
    const near = el.scrollHeight - el.scrollTop - el.clientHeight < 100;
    atBottomRef.current = near;
    setShowJump(!near);
  }, []);

  useEffect(() => {
    if (!atBottomRef.current) return;
    const raf = requestAnimationFrame(() => {
      const el = scrollRef.current;
      if (el) el.scrollTop = el.scrollHeight;
    });
    return () => cancelAnimationFrame(raf);
  }, [messages]);

  useEffect(() => {
    if (!loadingConversation) {
      const raf = requestAnimationFrame(() => scrollToBottom('auto'));
      return () => cancelAnimationFrame(raf);
    }
  }, [loadingConversation, activeId, scrollToBottom]);

  // --- textarea auto-grow + focus bridge from the cart's empty state -----------------------
  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${Math.min(el.scrollHeight, 140)}px`;
  }, [input]);

  useEffect(() => {
    const focus = () => textareaRef.current?.focus();
    window.addEventListener('twiggy:focus-composer', focus);
    return () => window.removeEventListener('twiggy:focus-composer', focus);
  }, []);

  // --- streaming turn ------------------------------------------------------------------------
  const updateAssistant = useCallback((id: string, updater: (m: ChatMessage) => ChatMessage) => {
    setMessages((prev) => prev.map((m) => (m.id === id ? updater(m) : m)));
  }, []);

  const send = useCallback(
    async (rawText: string) => {
      const text = rawText.trim();
      if (!text || streaming) return;
      setInput('');
      atBottomRef.current = true;

      const userMsg: ChatMessage = makeLiveMessage(text, new Date().toISOString());
      const assistantId = `a-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
      const assistantMsg: ChatMessage = {
        id: assistantId,
        role: 'assistant',
        content: '',
        pending: true,
        streaming: true,
        toolSteps: [],
        cards: [],
      };
      setMessages((prev) => [...prev, userMsg, assistantMsg]);
      setStreaming(true);

      const ac = new AbortController();
      streamAbortRef.current = ac;
      let doneReceived = false;

      const handleEvent = (event: string, raw: unknown) => {
        const d = (raw ?? {}) as Record<string, unknown>;
        switch (event) {
          case 'meta': {
            const cid = typeof d.conversation_id === 'string' ? d.conversation_id : '';
            if (cid) {
              activeIdRef.current = cid;
              currentConvIdRef.current = cid;
              hydratedRef.current = true;
              if (urlConvIdRef.current !== cid) {
                urlConvIdRef.current = cid;
                router.replace(`/chat?c=${encodeURIComponent(cid)}`, { scroll: false });
              }
            }
            if (typeof d.engine === 'string') {
              setEngineInfo({ engine: d.engine, model: typeof d.model === 'string' ? d.model : undefined });
              updateAssistant(assistantId, (m) => ({ ...m, engine: d.engine as string }));
            }
            void refreshConversations();
            break;
          }
          case 'token': {
            const chunk = typeof d.text === 'string' ? d.text : '';
            if (chunk) {
              updateAssistant(assistantId, (m) => ({ ...m, content: m.content + chunk, pending: false }));
            }
            break;
          }
          case 'tool_start': {
            const step: ChatToolStep = {
              id: String(d.id ?? Math.random()),
              tool: String(d.tool ?? 'tool'),
              args: (d.args as Record<string, unknown>) ?? {},
              status: 'running',
            };
            updateAssistant(assistantId, (m) => {
              const steps = m.toolSteps ?? [];
              if (steps.some((s) => s.id === step.id)) return m;
              return { ...m, toolSteps: [...steps, step], pending: steps.length === 0 ? true : m.pending };
            });
            break;
          }
          case 'tool_end': {
            const id = String(d.id ?? '');
            const ok = Boolean(d.ok);
            const err = d.error as { code?: string; message?: string } | undefined;
            updateAssistant(assistantId, (m) => {
              const steps = m.toolSteps ?? [];
              const exists = steps.some((s) => s.id === id);
              const nextStep: ChatToolStep = {
                id,
                tool: String(d.tool ?? steps.find((s) => s.id === id)?.tool ?? 'tool'),
                args: steps.find((s) => s.id === id)?.args,
                status: ok ? 'ok' : 'error',
                ms: typeof d.ms === 'number' ? d.ms : undefined,
                summary: typeof d.summary === 'string' ? d.summary : undefined,
                error: ok ? undefined : err?.code || err?.message || 'failed',
              };
              return {
                ...m,
                toolSteps: exists ? steps.map((s) => (s.id === id ? { ...s, ...nextStep } : s)) : [...steps, nextStep],
              };
            });
            break;
          }
          case 'cards': {
            const items = Array.isArray(d.items) ? d.items : [];
            updateAssistant(assistantId, (m) => ({
              ...m,
              cards: items as ChatMessage['cards'],
              cardsTotal: typeof d.total_eligible === 'number' ? d.total_eligible : undefined,
              cardsQuery: typeof d.query === 'string' ? d.query : undefined,
            }));
            break;
          }
          case 'cart': {
            setCartFromServer(d as unknown as CartView);
            break;
          }
          case 'preview': {
            const p = d as unknown as Preview;
            applyPreview(p);
            updateAssistant(assistantId, (m) => ({ ...m, preview: p }));
            break;
          }
          case 'tracking': {
            const order = (d.order ?? d) as Order;
            updateAssistant(assistantId, (m) => ({ ...m, trackingOrder: order }));
            break;
          }
          case 'order': {
            const order = d as unknown as Order;
            const oid = order.order_id || order.id;
            applyPreview(null);
            void refreshCart();
            setMessages((prev) => {
              let found = false;
              const next = prev.map((m) => {
                if (found) return m;
                const samePlaced = m.orderPlaced && (m.orderPlaced.order_id || m.orderPlaced.id) === oid;
                const sameTracked = m.trackingOrder && (m.trackingOrder.order_id || m.trackingOrder.id) === oid;
                if (samePlaced || sameTracked) {
                  found = true;
                  return {
                    ...m,
                    orderPlaced: m.orderPlaced ? order : m.orderPlaced,
                    trackingOrder: m.trackingOrder ? order : m.trackingOrder,
                  };
                }
                return m;
              });
              if (found) return next;
              return next.map((m) => (m.id === assistantId ? { ...m, orderPlaced: order } : m));
            });
            break;
          }
          case 'error': {
            const message = typeof d.message === 'string' ? d.message : DONE_ERROR;
            updateAssistant(assistantId, (m) => ({ ...m, error: message, pending: false }));
            break;
          }
          case 'done': {
            doneReceived = true;
            const finalText = typeof d.message === 'string' ? d.message : '';
            const cid = typeof d.conversation_id === 'string' ? d.conversation_id : '';
            if (cid) {
              activeIdRef.current = cid;
              currentConvIdRef.current = cid;
              hydratedRef.current = true;
            }
            if (typeof d.engine === 'string') {
              setEngineInfo({ engine: d.engine, model: typeof d.model === 'string' ? d.model : undefined });
            }
            updateAssistant(assistantId, (m) => {
              const content = m.content || (m.error && finalText === m.error ? '' : finalText) || (m.error ? '' : '');
              const steps = m.toolSteps && m.toolSteps.length > 0
                ? m.toolSteps
                : ((d.tool_trace as ChatMessage['tool_trace']) ?? []).map((t) => ({
                    id: t.id,
                    tool: t.tool,
                    args: t.args,
                    status: t.ok ? ('ok' as const) : ('error' as const),
                    ms: t.ms,
                    summary: t.summary,
                    error: t.ok ? undefined : t.error?.code || t.error?.message || 'failed',
                  }));
              return { ...m, content, streaming: false, pending: false, toolSteps: steps };
            });
            void refreshConversations();
            break;
          }
          default:
            break;
        }
      };

      try {
        const res = await apiRequest('/api/genie/chat', {
          method: 'POST',
          body: { conversation_id: activeIdRef.current, message: text },
          signal: ac.signal,
          headers: { Accept: 'text/event-stream' },
        });
        await readSse(res, handleEvent, ac.signal);
        if (!doneReceived) {
          updateAssistant(assistantId, (m) => {
            if (m.content) return { ...m, streaming: false, pending: false };
            return {
              ...m,
              streaming: false,
              pending: false,
              content: ac.signal.aborted ? 'Stopped.' : 'The reply ended before Genie finished. Please try again.',
            };
          });
        }
      } catch (err) {
        if (!(err as Error).name || ((err as Error).name !== 'AbortError' && !ac.signal.aborted)) {
          const msg = err instanceof ApiError ? err.message : errorMessage(err);
          updateAssistant(assistantId, (m) => ({ ...m, streaming: false, pending: false, error: msg, content: m.content || (ac.signal.aborted ? 'Stopped.' : '') }));
          if (err instanceof ApiError && err.status === 0) toast.push({ kind: 'error', message: msg });
        }
      } finally {
        if (streamAbortRef.current === ac) {
          streamAbortRef.current = null;
          setStreaming(false);
        }
      }
    },
    [streaming, router, refreshConversations, updateAssistant, setCartFromServer, applyPreview, refreshCart, toast],
  );

  const stop = useCallback(() => {
    streamAbortRef.current?.abort();
  }, []);

  const onKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      if (!streaming) void send(input);
    }
  };

  // --- derived rendering data ----------------------------------------------------------------
  const previewInline = useMemo(() => {
    if (!preview) return false;
    return messages.some((m) => m.preview && m.preview.confirmation_id === preview.confirmation_id);
  }, [messages, preview]);

  const title = useMemo(() => {
    if (activeConversation?.title) return activeConversation.title;
    const firstUser = messages.find((m) => m.role === 'user');
    if (firstUser?.content) return firstUser.content.length > 56 ? `${firstUser.content.slice(0, 56)}…` : firstUser.content;
    return 'New conversation';
  }, [activeConversation, messages]);

  const profile = user?.profile;
  const engineLabel = engineInfo
    ? engineInfo.engine === 'llm'
      ? `LLM${engineInfo.model ? ` · ${engineInfo.model}` : ''}`
      : 'Local planner'
    : 'Genie';
  const greetingText = greeting || `Hi ${(user?.name || 'there').split(' ')[0]}! What are you craving today?`;

  return (
    <div className="flex h-full min-h-0 flex-col pb-[calc(62px+env(safe-area-inset-bottom))] lg:pb-0">
      {/* Chat header */}
      <div className="flex h-[54px] shrink-0 items-center gap-2.5 border-b border-ink-900/[0.06] bg-cream-100/85 px-4 backdrop-blur sm:px-6">
        <span className="grid h-8 w-8 shrink-0 place-items-center rounded-xl bg-gradient-to-br from-brand-400 to-brand-600 text-white shadow-glow">
          <Sparkles className="h-4 w-4" />
        </span>
        <div className="min-w-0 flex-1">
          <p className="truncate text-[13.5px] font-extrabold tracking-tight text-ink-950">{title}</p>
          <p className="flex items-center gap-1.5 text-[11px] text-ink-500">
            <span className={cn('h-1.5 w-1.5 rounded-full', engineInfo?.engine === 'llm' ? 'bg-violet-500' : 'bg-sage-500')} />
            {engineLabel} · 8 MCP tools · safety enforced server-side
          </p>
        </div>
        {profile ? (
          <div className="hidden items-center gap-1.5 rounded-full border border-sage-200 bg-sage-50 px-2.5 py-1 text-[11px] font-semibold text-sage-700 md:inline-flex">
            <ShieldCheck className="h-3.5 w-3.5" />
            {dietLabel(profile.diet)} · {profile.allergens.length ? `no ${profile.allergens.map((a) => a.replace(/_/g, ' ')).join(', ')}` : 'allergen-checked'}
          </div>
        ) : null}
        <Link
          href="/explore"
          className="inline-flex shrink-0 items-center gap-1.5 rounded-full border border-ink-900/10 bg-white px-2.5 py-1.5 text-[11.5px] font-bold text-ink-700 shadow-soft transition hover:border-brand-200 hover:text-brand-700"
        >
          <Store className="h-3.5 w-3.5" /> Explore
        </Link>
      </div>

      {/* Messages */}
      <div className="relative min-h-0 flex-1">
        <div ref={scrollRef} onScroll={handleScroll} className="h-full overflow-y-auto">
          <div className="mx-auto flex w-full max-w-[860px] flex-col gap-5 px-4 py-5 sm:px-6 sm:py-6">
            {loadingConversation ? (
              <div className="space-y-5">
                <div className="flex justify-end"><div className="skeleton h-11 w-52 rounded-3xl" /></div>
                <div className="flex gap-3">
                  <div className="skeleton h-8 w-8 rounded-xl" />
                  <div className="skeleton h-28 flex-1 rounded-3xl" />
                </div>
                <div className="flex justify-end"><div className="skeleton h-11 w-40 rounded-3xl" /></div>
                <div className="flex gap-3">
                  <div className="skeleton h-8 w-8 rounded-xl" />
                  <div className="skeleton h-20 flex-1 rounded-3xl" />
                </div>
              </div>
            ) : loadError ? (
              <div className="mx-auto mt-10 max-w-sm rounded-3xl border border-berry-200 bg-berry-50 p-5 text-center">
                <AlertCircle className="mx-auto h-6 w-6 text-berry-600" />
                <p className="mt-2 text-sm font-bold text-berry-700">{loadError}</p>
                <Link href="/chat" className="btn-dark btn-sm mt-3">Start a new chat</Link>
              </div>
            ) : messages.length === 0 ? (
              <div className="mx-auto w-full max-w-[700px] pb-4 pt-3 sm:pt-8">
                <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.35 }}>
                  <span className="inline-flex items-center gap-1.5 rounded-full border border-sage-200 bg-sage-50 px-3 py-1 text-[11.5px] font-bold text-sage-700">
                    <ShieldCheck className="h-3.5 w-3.5" /> Safe by design · you confirm every order
                  </span>
                  <h1 className="mt-4 text-balance text-[30px] font-extrabold leading-[1.08] tracking-[-0.03em] text-ink-950 sm:text-[40px]">
                    {greetingText.split('!')[0]}!{' '}
                    <span className="bg-gradient-to-r from-brand-500 to-brand-700 bg-clip-text text-transparent">What are you craving?</span>
                  </h1>
                  <p className="mt-3 max-w-[560px] text-[14px] leading-relaxed text-ink-500 sm:text-[15px]">
                    Describe a dish, a mood or a budget. Genie searches real menus, filters every dish against your{' '}
                    <strong className="font-semibold text-ink-700">{dietLabel(profile?.diet)}</strong> diet and{' '}
                    {profile?.allergens?.length ? <strong className="font-semibold text-ink-700">no {profile.allergens.map((a) => a.replace(/_/g, ' ')).join(', ')}</strong> : 'allergen profile'}, then builds a preview for you to confirm.
                  </p>

                  <div className="mt-6 grid gap-2.5 sm:grid-cols-2">
                    {!suggestionsLoaded
                      ? Array.from({ length: 6 }).map((_, i) => <div key={i} className="skeleton h-[60px] rounded-2xl" />)
                      : suggestions.map((s, i) => {
                          const Icon = SUGGESTION_ICONS[s.icon] ?? Sparkles;
                          return (
                            <motion.button
                              key={s.label}
                              type="button"
                              initial={{ opacity: 0, y: 8 }}
                              animate={{ opacity: 1, y: 0 }}
                              transition={{ delay: 0.05 + i * 0.04, duration: 0.25 }}
                              whileHover={{ y: -2 }}
                              onClick={() => void send(s.text)}
                              disabled={streaming}
                              className="group flex items-start gap-3 rounded-2xl border border-ink-900/[0.07] bg-white px-3.5 py-3 text-left shadow-soft transition hover:border-brand-300 hover:shadow-lift disabled:opacity-60"
                            >
                              <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-brand-50 text-brand-600 transition group-hover:bg-brand-500 group-hover:text-white">
                                <Icon className="h-4 w-4" />
                              </span>
                              <span className="min-w-0 flex-1">
                                <span className="block text-[13px] font-bold text-ink-900">{s.label}</span>
                                <span className="mt-0.5 block text-[11.5px] leading-snug text-ink-500">{s.text}</span>
                              </span>
                              <ArrowUp className="mt-1 h-3.5 w-3.5 shrink-0 rotate-45 text-ink-300 transition group-hover:text-brand-500" />
                            </motion.button>
                          );
                        })}
                  </div>

                  <div className="mt-6 flex flex-wrap items-center gap-x-4 gap-y-2 text-[11.5px] text-ink-400">
                    <span className="inline-flex items-center gap-1.5"><Store className="h-3.5 w-3.5 text-ink-300" /> 120 real restaurants · 3,000 dishes</span>
                    <span className="inline-flex items-center gap-1.5"><ShieldCheck className="h-3.5 w-3.5 text-sage-500" /> Diet &amp; allergen checks in backend code</span>
                    <span className="inline-flex items-center gap-1.5"><LockKeyhole className="h-3.5 w-3.5 text-ink-300" /> Single-use confirmation before ordering</span>
                  </div>
                </motion.div>
              </div>
            ) : (
              messages.map((msg) => {
                if (msg.role === 'user') {
                  return (
                    <motion.div
                      key={msg.id}
                      initial={{ opacity: 0, y: 6 }}
                      animate={{ opacity: 1, y: 0 }}
                      transition={{ duration: 0.2 }}
                      className="flex justify-end"
                    >
                      <div className="max-w-[86%] rounded-3xl rounded-br-lg bg-ink-900 px-4 py-2.5 text-[14.5px] leading-relaxed text-cream-50 shadow-soft sm:max-w-[75%]">
                        <p className="whitespace-pre-wrap break-words">{msg.content}</p>
                      </div>
                    </motion.div>
                  );
                }
                const steps = msg.toolSteps ?? [];
                const liveTools = Boolean(msg.streaming) && steps.some((s) => s.status === 'running');
                const showBubble = Boolean(msg.pending) || Boolean(msg.content) || Boolean(msg.error);
                const inlinePreview = msg.preview && preview && msg.preview.confirmation_id === preview.confirmation_id;
                return (
                  <motion.div
                    key={msg.id}
                    initial={{ opacity: 0, y: 6 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ duration: 0.2 }}
                    className="flex items-start gap-2.5 sm:gap-3"
                  >
                    <div className="grid h-8 w-8 shrink-0 place-items-center rounded-xl bg-gradient-to-br from-brand-400 to-brand-600 text-white shadow-glow">
                      <Sparkles className="h-4 w-4" />
                    </div>
                    <div className="min-w-0 flex-1 sm:max-w-[720px]">
                      {steps.length > 0 ? (
                        <ToolActivity
                          steps={steps}
                          live={liveTools}
                          defaultOpen={Boolean(msg.streaming)}
                          className={showBubble || (msg.cards?.length ?? 0) > 0 || msg.trackingOrder || msg.orderPlaced || inlinePreview ? 'mb-2.5' : ''}
                        />
                      ) : null}

                      {showBubble ? (
                        <div
                          className={cn(
                            'inline-block max-w-full rounded-3xl rounded-tl-lg border px-4 py-3 shadow-soft',
                            msg.error && !msg.streaming ? 'border-berry-200 bg-berry-50/70' : 'border-ink-900/[0.06] bg-white',
                          )}
                        >
                          {msg.pending && !msg.content ? <TypingDots /> : null}
                          {msg.content ? (
                            <FormattedText
                              content={msg.content}
                              className="space-y-2 whitespace-pre-line break-words text-[14.5px] leading-relaxed text-ink-800"
                            />
                          ) : null}
                          {msg.streaming && msg.content ? (
                            <span className="mt-1.5 flex items-center gap-1.5 text-[11px] font-medium text-ink-400">
                              <span className="h-1.5 w-1.5 animate-pulse-soft rounded-full bg-brand-500" /> writing…
                            </span>
                          ) : null}
                          {msg.error ? (
                            <p className={cn('flex items-start gap-1.5 rounded-xl bg-berry-50 px-2.5 py-2 text-[12px] font-medium leading-snug text-berry-700', msg.content ? 'mt-2' : '')}>
                              <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" /> {msg.error}
                            </p>
                          ) : null}
                        </div>
                      ) : null}

                      {msg.trackingOrder ? <OrderTracker order={msg.trackingOrder} compact /> : null}
                      {msg.orderPlaced ? <OrderTracker order={msg.orderPlaced} compact /> : null}

                      {msg.cards && msg.cards.length > 0 ? (
                        <RecommendationCards items={msg.cards} totalEligible={msg.cardsTotal} query={msg.cardsQuery} />
                      ) : null}

                      {inlinePreview && preview ? (
                        <PreviewCard preview={preview} className="mt-3 max-w-[540px]" hideDismiss />
                      ) : null}
                    </div>
                  </motion.div>
                );
              })
            )}

            {/* Preview created outside the conversation (e.g. from the cart panel) or refreshed */}
            {preview && !previewInline ? (
              <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className="flex items-start gap-2.5 sm:gap-3">
                <div className="hidden h-8 w-8 shrink-0 sm:block" />
                <div className="min-w-0 flex-1 sm:max-w-[560px]">
                  <PreviewCard preview={preview} hideDismiss />
                </div>
              </motion.div>
            ) : null}

            {/* streaming placeholder when the last assistant message has no content yet but pending card state */}
            <div className="h-1" />
          </div>
        </div>

        {/* Jump to latest */}
        <AnimatePresence>
          {showJump && !loadingConversation ? (
            <motion.button
              type="button"
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: 8 }}
              onClick={() => scrollToBottom('smooth')}
              className="absolute bottom-4 left-1/2 z-10 inline-flex -translate-x-1/2 items-center gap-1.5 rounded-full border border-ink-900/10 bg-white/95 px-3 py-1.5 text-[11.5px] font-bold text-ink-700 shadow-lift backdrop-blur transition hover:text-brand-700"
            >
              <ArrowDown className="h-3.5 w-3.5" /> Jump to latest
            </motion.button>
          ) : null}
        </AnimatePresence>
      </div>

      {/* Composer */}
      <div className="shrink-0 border-t border-ink-900/[0.06] bg-cream-50/90 px-3 py-3 backdrop-blur sm:px-6 sm:py-4">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (!streaming) void send(input);
          }}
          className="mx-auto w-full max-w-[780px]"
        >
          <div className="flex items-end gap-2 rounded-[22px] border border-ink-900/10 bg-white p-2 pl-4 shadow-soft transition focus-within:border-brand-300 focus-within:ring-4 focus-within:ring-brand-500/10">
            <textarea
              ref={textareaRef}
              rows={1}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={onKeyDown}
              maxLength={2000}
              placeholder={streaming ? 'Genie is replying…' : 'Craving something? Ask Genie…'}
              aria-label="Message Genie"
              className="max-h-[140px] min-h-[24px] flex-1 resize-none bg-transparent py-2 text-[14.5px] leading-relaxed text-ink-900 placeholder:text-ink-400 focus:outline-none"
            />
            {streaming ? (
              <button
                type="button"
                onClick={stop}
                className="grid h-10 w-10 shrink-0 place-items-center rounded-2xl bg-ink-900 text-cream-50 transition hover:bg-ink-800"
                aria-label="Stop Genie"
                title="Stop"
              >
                <Square className="h-3.5 w-3.5" fill="currentColor" />
              </button>
            ) : (
              <button
                type="submit"
                disabled={!input.trim() || loadingConversation}
                className="grid h-10 w-10 shrink-0 place-items-center rounded-2xl bg-brand-500 text-white shadow-glow transition hover:bg-brand-600 disabled:bg-ink-200 disabled:text-ink-400 disabled:shadow-none"
                aria-label="Send message"
              >
                <ArrowUp className="h-4 w-4" strokeWidth={2.6} />
              </button>
            )}
          </div>
          <p className="mt-2 hidden items-center justify-center gap-1.5 text-center text-[11px] text-ink-400 sm:flex">
            <LockKeyhole className="h-3 w-3" />
            Genie checks diet &amp; allergens in backend code and never places an order without your explicit yes.
          </p>
        </form>
      </div>
    </div>
  );
}

/** Right-hand live cart pane on wide screens. */
export function ChatCartPane() {
  const focusComposer = () => {
    window.dispatchEvent(new CustomEvent('twiggy:focus-composer'));
  };
  return (
    <aside className="hidden h-full min-h-0 w-[352px] shrink-0 border-l border-ink-900/[0.06] xl:block 2xl:w-[372px]">
      <CartPanel onStartChat={focusComposer} />
    </aside>
  );
}
