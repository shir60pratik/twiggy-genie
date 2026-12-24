'use client';

import { Suspense, useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { usePathname, useRouter, useSearchParams } from 'next/navigation';
import { AnimatePresence, motion } from 'framer-motion';
import {
  Compass,
  Heart,
  Loader2,
  LogOut,
  Menu,
  MessageCircle,
  Plus,
  Plug,
  ReceiptText,
  ShoppingBag,
  Trash2,
  UserRound,
  X,
  type LucideIcon,
} from 'lucide-react';
import { useAuth } from './AuthProvider';
import { useChatSessions } from './ChatSessionsProvider';
import { useShop } from './ShopProvider';
import { CartSheet } from './CartPanel';
import { Logo } from './Logo';
import { cn, dietLabel, money, timeAgo } from '@/lib/format';

const NAV: { href: string; label: string; icon: LucideIcon }[] = [
  { href: '/chat', label: 'Chat with Genie', icon: MessageCircle },
  { href: '/explore', label: 'Explore', icon: Compass },
  { href: '/favourites', label: 'Favourites', icon: Heart },
  { href: '/orders', label: 'Orders', icon: ReceiptText },
  { href: '/profile', label: 'Profile', icon: UserRound },
  { href: '/connect', label: 'Connect MCP', icon: Plug },
];

const MOBILE_NAV: { href: string; label: string; icon: LucideIcon }[] = [
  { href: '/chat', label: 'Genie', icon: MessageCircle },
  { href: '/explore', label: 'Explore', icon: Compass },
  { href: '/favourites', label: 'Saved', icon: Heart },
  { href: '/orders', label: 'Orders', icon: ReceiptText },
  { href: '/profile', label: 'Profile', icon: UserRound },
];

function ConversationList({ onNavigate }: { onNavigate?: () => void }) {
  const { conversations, loading, refreshConversations, removeConversation } = useChatSessions();
  const router = useRouter();
  const searchParams = useSearchParams();
  const activeId = searchParams.get('c');
  const [busyId, setBusyId] = useState<string | null>(null);

  useEffect(() => {
    void refreshConversations();
  }, [refreshConversations]);

  const newChat = () => {
    onNavigate?.();
    router.push('/chat');
  };

  const open = (id: string) => {
    onNavigate?.();
    router.push(`/chat?c=${encodeURIComponent(id)}`);
  };

  const remove = async (e: React.MouseEvent, id: string) => {
    e.stopPropagation();
    setBusyId(id);
    const ok = await removeConversation(id);
    setBusyId(null);
    if (ok && activeId === id) router.replace('/chat');
  };

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex items-center justify-between px-3 pb-1.5 pt-4">
        <span className="section-title">Recent chats</span>
        <button
          type="button"
          onClick={newChat}
          className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-[11.5px] font-bold text-brand-700 transition hover:bg-brand-50"
        >
          <Plus className="h-3.5 w-3.5" /> New
        </button>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto px-2 pb-2">
        {!activeId ? (
          <div className="mb-1 flex items-center gap-2 rounded-xl bg-brand-50 px-3 py-2 text-[12.5px] font-semibold text-brand-800">
            <MessageCircle className="h-3.5 w-3.5 text-brand-600" /> New conversation
          </div>
        ) : null}
        {loading && conversations.length === 0 ? (
          <div className="space-y-2 px-1 pt-1">
            {[0, 1, 2].map((i) => (
              <div key={i} className="skeleton h-11 rounded-xl" />
            ))}
          </div>
        ) : conversations.length === 0 ? (
          <p className="px-2 pt-1 text-[11.5px] leading-relaxed text-ink-400">
            No chats yet. Ask Genie for a safe dinner pick and it&apos;ll show up here.
          </p>
        ) : (
          <ul className="space-y-0.5">
            {conversations.map((c) => {
              const active = activeId === c.id;
              return (
                <li key={c.id} className="group relative">
                  <button
                    type="button"
                    onClick={() => open(c.id)}
                    className={cn(
                      'flex w-full items-start gap-2 rounded-xl px-2.5 py-2 pr-8 text-left transition',
                      active ? 'bg-brand-50 text-brand-900' : 'text-ink-700 hover:bg-cream-100',
                    )}
                  >
                    <MessageCircle className={cn('mt-0.5 h-3.5 w-3.5 shrink-0', active ? 'text-brand-600' : 'text-ink-300')} />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-[12.5px] font-semibold">{c.title}</span>
                      <span className="mt-0.5 flex items-center gap-1.5 text-[10.5px] text-ink-400">
                        <span className="truncate">{c.last_message || 'No messages yet'}</span>
                      </span>
                    </span>
                    <span className="absolute right-2 top-2 hidden text-[10px] text-ink-400 group-hover:hidden sm:block">
                      {timeAgo(c.updated_at)}
                    </span>
                  </button>
                  <button
                    type="button"
                    onClick={(e) => void remove(e, c.id)}
                    disabled={busyId === c.id}
                    className="absolute right-1.5 top-1.5 hidden rounded-md p-1 text-ink-300 transition hover:bg-berry-50 hover:text-berry-600 group-hover:block"
                    aria-label={`Delete conversation ${c.title}`}
                    title="Delete chat"
                  >
                    {busyId === c.id ? <Loader2 className="h-3 w-3 animate-spin" /> : <Trash2 className="h-3 w-3" />}
                  </button>
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </div>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const { user, ready, logout } = useAuth();
  const { cartCount, cart, setCartOpen } = useShop();
  const router = useRouter();
  const pathname = usePathname() || '';
  const [drawerOpen, setDrawerOpen] = useState(false);
  const chatPage = pathname.startsWith('/chat');

  useEffect(() => {
    if (ready && !user) {
      const next = pathname && pathname !== '/' ? `?next=${encodeURIComponent(pathname)}` : '';
      router.replace(`/login${next}`);
    }
  }, [ready, user, router, pathname]);

  useEffect(() => {
    setDrawerOpen(false);
  }, [pathname]);

  const signOut = useCallback(() => {
    logout();
    router.replace('/login');
  }, [logout, router]);

  const openCart = () => setCartOpen(true);
  const total = cart?.totals?.total ?? 0;

  const sidebar = (
    <div className="flex h-full min-h-0 flex-col bg-white">
      <div className="flex items-center justify-between px-5 py-4">
        <Logo />
        <button
          type="button"
          className="rounded-lg p-1.5 text-ink-500 hover:bg-ink-100 lg:hidden"
          onClick={() => setDrawerOpen(false)}
          aria-label="Close menu"
        >
          <X className="h-5 w-5" />
        </button>
      </div>

      <nav className="space-y-0.5 px-3">
        {NAV.map((item) => {
          const Icon = item.icon;
          const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
          return (
            <Link
              key={item.href}
              href={item.href}
              onClick={() => setDrawerOpen(false)}
              className={cn(
                'flex items-center gap-3 rounded-xl px-3 py-2.5 text-[13.5px] font-semibold transition',
                active ? 'bg-brand-50 text-brand-800' : 'text-ink-600 hover:bg-cream-100 hover:text-ink-950',
              )}
            >
              <Icon className={cn('h-[18px] w-[18px]', active ? 'text-brand-600' : 'text-ink-400')} />
              {item.label}
              {item.href === '/orders' && chatPage ? null : null}
            </Link>
          );
        })}
      </nav>

      {chatPage ? (
        <Suspense fallback={<div className="px-3 pt-4"><div className="skeleton h-20 rounded-xl" /></div>}>
          <ConversationList onNavigate={() => setDrawerOpen(false)} />
        </Suspense>
      ) : (
        <div className="min-h-0 flex-1" />
      )}

      <div className="border-t border-ink-900/[0.06] p-3">
        {user ? (
          <div className="flex items-center gap-2.5 rounded-2xl bg-cream-50 px-2.5 py-2.5">
            <div className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-ink-900 text-sm font-bold text-cream-50">
              {user.name.slice(0, 1).toUpperCase()}
            </div>
            <div className="min-w-0 flex-1">
              <p className="truncate text-[13px] font-bold text-ink-950">{user.name}</p>
              <p className="truncate text-[11px] text-ink-500">
                {dietLabel(user.profile?.diet)} · {user.profile?.city}
              </p>
            </div>
            <button
              type="button"
              onClick={signOut}
              className="rounded-lg p-2 text-ink-400 transition hover:bg-white hover:text-ink-800"
              title="Sign out"
              aria-label="Sign out"
            >
              <LogOut className="h-4 w-4" />
            </button>
          </div>
        ) : null}
      </div>
    </div>
  );

  if (!ready || !user) {
    return (
      <div className="bg-warm-mesh grid min-h-screen place-items-center">
        <div className="flex items-center gap-2 text-sm font-medium text-ink-500">
          <Loader2 className="h-4 w-4 animate-spin text-brand-500" /> Setting the table…
        </div>
      </div>
    );
  }

  return (
    <div className="flex h-[100dvh] overflow-hidden bg-cream-100">
      {/* Desktop sidebar */}
      <aside className="hidden w-[264px] shrink-0 border-r border-ink-900/[0.06] lg:block">{sidebar}</aside>

      {/* Mobile drawer */}
      <AnimatePresence>
        {drawerOpen ? (
          <div className="fixed inset-0 z-[60] lg:hidden">
            <motion.div
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              className="absolute inset-0 bg-ink-950/45 backdrop-blur-[2px]"
              onClick={() => setDrawerOpen(false)}
              aria-hidden
            />
            <motion.aside
              initial={{ x: '-100%' }}
              animate={{ x: 0 }}
              exit={{ x: '-100%' }}
              transition={{ type: 'spring', damping: 34, stiffness: 380 }}
              className="absolute inset-y-0 left-0 flex w-[290px] max-w-[86vw] flex-col shadow-pop"
            >
              {sidebar}
            </motion.aside>
          </div>
        ) : null}
      </AnimatePresence>

      <div className="flex min-h-0 min-w-0 flex-1 flex-col">
        {/* Mobile top bar */}
        <header className="flex h-14 shrink-0 items-center gap-2 border-b border-ink-900/[0.06] bg-cream-50/90 px-3 backdrop-blur lg:hidden">
          <button
            type="button"
            onClick={() => setDrawerOpen(true)}
            className="rounded-xl p-2 text-ink-600 transition hover:bg-ink-900/[0.05]"
            aria-label="Open menu"
          >
            <Menu className="h-5 w-5" />
          </button>
          <Logo />
          <div className="ml-auto">
            <button
              type="button"
              onClick={openCart}
              className="relative inline-flex h-10 items-center gap-1.5 rounded-xl border border-ink-900/10 bg-white px-3 text-[12.5px] font-bold text-ink-800 shadow-soft"
              aria-label={`Open cart, ${cartCount} items`}
            >
              <ShoppingBag className="h-4 w-4 text-brand-600" />
              {cartCount > 0 ? <span>{money(total)}</span> : <span>Cart</span>}
              {cartCount > 0 ? (
                <span className="absolute -right-1.5 -top-1.5 grid h-5 min-w-5 place-items-center rounded-full bg-brand-500 px-1 text-[10px] font-extrabold text-white shadow">
                  {cartCount}
                </span>
              ) : null}
            </button>
          </div>
        </header>

        <main className="min-h-0 flex-1 overflow-hidden">{children}</main>

        {/* Bottom nav (mobile) */}
        <nav className="safe-bottom fixed inset-x-0 bottom-0 z-40 border-t border-ink-900/[0.07] bg-white/95 backdrop-blur lg:hidden" aria-label="Primary">
          <div className="grid grid-cols-5">
            {MOBILE_NAV.map((item) => {
              const Icon = item.icon;
              const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  className={cn(
                    'flex flex-col items-center gap-0.5 py-2.5 text-[10.5px] font-semibold transition',
                    active ? 'text-brand-700' : 'text-ink-400 hover:text-ink-700',
                  )}
                >
                  <span className={cn('grid h-7 w-12 place-items-center rounded-full transition', active && 'bg-brand-50')}>
                    <Icon className="h-[18px] w-[18px]" />
                  </span>
                  {item.label}
                </Link>
              );
            })}
          </div>
        </nav>
      </div>

      {/* Desktop floating cart button on non-chat pages */}
      {!chatPage ? (
        <button
          type="button"
          onClick={openCart}
          className="fixed bottom-6 right-6 z-40 hidden items-center gap-2.5 rounded-2xl bg-ink-900 px-4 py-3 text-sm font-bold text-cream-50 shadow-lift transition hover:bg-ink-800 lg:inline-flex"
        >
          <span className="relative">
            <ShoppingBag className="h-4 w-4" />
            {cartCount > 0 ? (
              <span className="absolute -right-2 -top-2 grid h-4 min-w-4 place-items-center rounded-full bg-brand-500 px-0.5 text-[9px] font-extrabold text-white">
                {cartCount}
              </span>
            ) : null}
          </span>
          {cartCount > 0 ? `Cart · ${money(total)}` : 'Cart'}
        </button>
      ) : null}

      <CartSheet
        chatPage={chatPage}
        onStartChat={() => {
          if (chatPage) window.dispatchEvent(new CustomEvent('twiggy:focus-composer'));
          else router.push('/chat');
        }}
      />
    </div>
  );
}

/** Standard scroll container + max width for non-chat app pages. */
export function PageScroll({ children, className }: { children: React.ReactNode; className?: string }) {
  return (
    <div className={cn('h-full overflow-y-auto', className)}>
      <div className="mx-auto w-full max-w-6xl px-4 pb-28 pt-5 sm:px-6 lg:px-9 lg:pb-14 lg:pt-9">{children}</div>
    </div>
  );
}

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: string; actions?: React.ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
      <div className="min-w-0">
        <h1 className="text-[26px] font-extrabold tracking-[-0.02em] text-ink-950 sm:text-[30px]">{title}</h1>
        {subtitle ? <p className="mt-1 max-w-2xl text-[13.5px] leading-relaxed text-ink-500">{subtitle}</p> : null}
      </div>
      {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
    </div>
  );
}
