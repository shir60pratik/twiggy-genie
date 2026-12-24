'use client';

import Link from 'next/link';
import { motion } from 'framer-motion';
import {
  ArrowRight,
  BadgeCheck,
  Bike,
  Check,
  ChefHat,
  Clock3,
  Heart,
  Languages,
  LockKeyhole,
  MapPin,
  MessageCircle,
  Plug,
  Search,
  ShieldCheck,
  ShoppingBag,
  Sparkles,
  Store,
  UtensilsCrossed,
  Wrench,
  type LucideIcon,
} from 'lucide-react';
import { useAuth } from '@/components/AuthProvider';
import { Logo } from '@/components/Logo';

const STATS = [
  { value: '120', label: 'restaurants' },
  { value: '3,000', label: 'dishes' },
  { value: '6', label: 'cities' },
  { value: '8', label: 'MCP tools' },
];

const FEATURES: { icon: LucideIcon; tint: string; title: string; body: string; bullets: string[] }[] = [
  {
    icon: ShieldCheck,
    tint: 'bg-sage-50 text-sage-700 ring-sage-200',
    title: 'Food Safety Shield',
    body: 'Backend code — not the AI — screens every dish against your diet and allergies, using structured allergen data only.',
    bullets: ['Veg, Jain, eggetarian & non-veg', 'Allergens from structured fields only', 'Missing allergen data is excluded'],
  },
  {
    icon: LockKeyhole,
    tint: 'bg-brand-50 text-brand-700 ring-brand-200',
    title: 'Confirmation-secured ordering',
    body: 'Genie can plan, but it can never place an order on its own. A one-time confirmation ID locks your cart and total.',
    bullets: ['Expires in 5 minutes', 'Single-use & bound to your cart', 'Extra yes for orders over ₹2,000'],
  },
  {
    icon: Plug,
    tint: 'bg-ink-900 text-cream-50 ring-ink-700',
    title: 'One Genie, every client',
    body: 'The same safety-checked commerce engine is exposed over an authenticated MCP server with eight tools, ready for any AI client.',
    bullets: ['Streamable HTTP at /mcp', 'Per-user bearer tokens', 'Search → cart → preview → order'],
  },
];

const STEPS: { icon: LucideIcon; title: string; body: string }[] = [
  { icon: MessageCircle, title: 'Tell Genie what you crave', body: '“Spicy dinner under ₹300, no peanuts” — in English, Hindi or Hinglish.' },
  { icon: Search, title: 'It searches & screens', body: 'Real menus are filtered by the Food Safety Shield before Genie recommends anything.' },
  { icon: ShoppingBag, title: 'Review your cart', body: 'Adjust quantities, add a budget cap or delivery notes — the cart is always live.' },
  { icon: BadgeCheck, title: 'You confirm, it orders', body: 'Preview the bill, tap confirm, then track the order from kitchen to doorstep.' },
];

const MCP_TOOLS = [
  'search_restaurants',
  'get_menu',
  'add_to_cart',
  'view_cart',
  'preview_order',
  'place_order',
  'track_order',
  'cancel_order',
];

function HeroVisual() {
  return (
    <div className="relative mx-auto w-full max-w-[460px]">
      <div className="absolute -left-6 top-16 hidden animate-float rounded-2xl border border-ink-900/[0.06] bg-white/95 px-3.5 py-2.5 shadow-lift backdrop-blur sm:block">
        <p className="flex items-center gap-2 text-[11.5px] font-bold text-ink-800">
          <span className="grid h-6 w-6 place-items-center rounded-lg bg-sage-100 text-sage-700">
            <ShieldCheck className="h-3.5 w-3.5" />
          </span>
          Allergen check passed
        </p>
      </div>
      <div
        className="absolute -right-4 bottom-24 z-10 hidden animate-float rounded-2xl border border-ink-900/[0.06] bg-white/95 px-3.5 py-2.5 shadow-lift backdrop-blur sm:block"
        style={{ animationDelay: '1.2s' }}
      >
        <p className="flex items-center gap-2 text-[11.5px] font-bold text-ink-800">
          <span className="grid h-6 w-6 place-items-center rounded-lg bg-brand-100 text-brand-700">
            <LockKeyhole className="h-3.5 w-3.5" />
          </span>
          Confirmation locked · 4:58
        </p>
      </div>

      <div className="relative overflow-hidden rounded-[34px] border border-ink-900/[0.08] bg-white p-3 shadow-lift">
        {/* Window chrome */}
        <div className="flex items-center gap-2.5 rounded-3xl bg-cream-50 px-3.5 py-3">
          <span className="grid h-9 w-9 place-items-center rounded-2xl bg-gradient-to-br from-brand-400 to-brand-600 text-white shadow-glow">
            <Sparkles className="h-4 w-4" />
          </span>
          <div className="min-w-0 flex-1">
            <p className="text-[13px] font-extrabold tracking-tight text-ink-950">Genie</p>
            <p className="flex items-center gap-1 text-[10.5px] font-medium text-sage-700">
              <span className="h-1.5 w-1.5 rounded-full bg-sage-500" /> Online · checks every dish in code
            </p>
          </div>
          <span className="rounded-full bg-white px-2 py-1 text-[10px] font-bold text-ink-500 ring-1 ring-ink-900/[0.06]">Bengaluru</span>
        </div>

        <div className="space-y-3 px-1.5 pb-2 pt-4">
          {/* User bubble */}
          <div className="flex justify-end">
            <p className="max-w-[82%] rounded-2xl rounded-br-md bg-ink-900 px-3.5 py-2.5 text-[12.5px] font-medium leading-relaxed text-cream-50">
              Spicy dinner under ₹300, no peanuts 🌶️
            </p>
          </div>

          {/* Tool steps */}
          <div className="rounded-2xl border border-ink-900/[0.06] bg-cream-50/70 p-2.5">
            <p className="mb-1.5 px-1 text-[9.5px] font-bold uppercase tracking-[0.14em] text-ink-400">Tool activity</p>
            <div className="space-y-1">
              {[
                { icon: Search, label: 'search_restaurants', meta: '6 safe matches' },
                { icon: ShoppingBag, label: 'add_to_cart', meta: 'D0184 × 1' },
                { icon: LockKeyhole, label: 'preview_order', meta: '₹292 total' },
              ].map((s) => {
                const Icon = s.icon;
                return (
                  <div key={s.label} className="flex items-center gap-2 rounded-xl bg-white px-2.5 py-1.5 ring-1 ring-ink-900/[0.04]">
                    <span className="grid h-5 w-5 place-items-center rounded-md bg-sage-100 text-sage-700">
                      <Check className="h-3 w-3" strokeWidth={3} />
                    </span>
                    <Icon className="h-3 w-3 text-ink-400" />
                    <span className="font-mono text-[10.5px] font-semibold text-ink-700">{s.label}</span>
                    <span className="ml-auto text-[10.5px] text-ink-400">{s.meta}</span>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Assistant reply */}
          <div className="flex gap-2.5">
            <span className="mt-0.5 grid h-7 w-7 shrink-0 place-items-center rounded-xl bg-gradient-to-br from-brand-400 to-brand-600 text-white">
              <Sparkles className="h-3.5 w-3.5" />
            </span>
            <div className="min-w-0 flex-1 space-y-2">
              <p className="text-[12.5px] leading-relaxed text-ink-700">
                Found a fiery, peanut-free pick for you. Want me to add it and preview the bill?
              </p>
              <div className="rounded-2xl border border-ink-900/[0.07] bg-white p-3 shadow-soft">
                <div className="flex items-start gap-2">
                  <span className="mt-1 grid h-3.5 w-3.5 place-items-center rounded-[4px] border-[1.5px] border-sage-600">
                    <span className="h-1.5 w-1.5 rounded-full bg-sage-600" />
                  </span>
                  <div className="min-w-0 flex-1">
                    <p className="text-[13px] font-bold leading-tight text-ink-950">Fiery Paneer Tikka Bowl</p>
                    <p className="mt-0.5 flex items-center gap-1 text-[10.5px] text-ink-500">
                      <Store className="h-3 w-3" /> Namma Kitchen · South Indian
                    </p>
                  </div>
                  <p className="text-[13px] font-extrabold text-ink-950">₹292</p>
                </div>
                <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
                  <span className="chip bg-sage-50 text-[10.5px] font-semibold text-sage-700">
                    <ShieldCheck className="h-3 w-3" /> Safe for you
                  </span>
                  <span className="chip bg-cream-100 text-[10.5px] font-medium text-ink-500">🌶️ Spice 4</span>
                  <span className="chip bg-cream-100 text-[10.5px] font-medium text-ink-500">
                    <Clock3 className="h-3 w-3" /> 26 min
                  </span>
                </div>
              </div>
            </div>
          </div>
        </div>

        {/* Composer mock */}
        <div className="mt-1 flex items-center gap-2 rounded-2xl border border-ink-900/[0.08] bg-cream-50 px-3.5 py-2.5">
          <span className="flex-1 text-[12px] text-ink-400">Ask Genie for something tasty…</span>
          <span className="grid h-8 w-8 place-items-center rounded-xl bg-brand-500 text-white shadow-glow">
            <ArrowRight className="h-4 w-4" />
          </span>
        </div>
      </div>

      {/* Delivery tracker mini card */}
      <div className="absolute -bottom-7 left-1/2 hidden w-[86%] -translate-x-1/2 items-center gap-3 rounded-2xl border border-ink-900/[0.07] bg-white px-4 py-3 shadow-lift sm:flex">
        <span className="grid h-9 w-9 place-items-center rounded-xl bg-sage-100 text-sage-700">
          <Bike className="h-4 w-4" />
        </span>
        <div className="min-w-0 flex-1">
          <p className="text-[12px] font-extrabold text-ink-950">Out for delivery</p>
          <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-cream-200">
            <div className="h-full w-[72%] rounded-full bg-gradient-to-r from-brand-400 to-brand-600" />
          </div>
        </div>
        <span className="text-[11.5px] font-bold text-ink-500">8 min</span>
      </div>
    </div>
  );
}

export default function LandingPage() {
  const { user, ready } = useAuth();
  const authed = ready && Boolean(user);

  return (
    <div className="min-h-screen overflow-x-hidden bg-cream-100 text-ink-900">
      {/* Header */}
      <header className="sticky top-0 z-50 border-b border-ink-900/[0.05] bg-cream-50/80 backdrop-blur-xl">
        <div className="mx-auto flex h-16 w-full max-w-6xl items-center gap-4 px-4 sm:px-6">
          <Logo />
          <nav className="ml-6 hidden items-center gap-1 md:flex" aria-label="Landing">
            <a href="#safety" className="rounded-lg px-3 py-2 text-[13.5px] font-semibold text-ink-600 transition hover:bg-ink-900/[0.04] hover:text-ink-950">
              Safety
            </a>
            <a href="#how" className="rounded-lg px-3 py-2 text-[13.5px] font-semibold text-ink-600 transition hover:bg-ink-900/[0.04] hover:text-ink-950">
              How it works
            </a>
            <a href="#mcp" className="rounded-lg px-3 py-2 text-[13.5px] font-semibold text-ink-600 transition hover:bg-ink-900/[0.04] hover:text-ink-950">
              MCP
            </a>
          </nav>
          <div className="ml-auto flex items-center gap-2">
            {authed ? (
              <>
                <Link href="/explore" className="btn-ghost hidden sm:inline-flex">
                  Explore
                </Link>
                <Link href="/chat" className="btn-primary">
                  <MessageCircle className="h-4 w-4" /> Open Genie
                </Link>
              </>
            ) : (
              <>
                <Link href="/login" className="btn-ghost">
                  Sign in
                </Link>
                <Link href="/register" className="btn-primary">
                  Get started <ArrowRight className="h-4 w-4" />
                </Link>
              </>
            )}
          </div>
        </div>
      </header>

      {/* Hero */}
      <section className="bg-warm-mesh relative">
        <div className="mx-auto grid w-full max-w-6xl items-center gap-14 px-4 pb-24 pt-14 sm:px-6 lg:grid-cols-[minmax(0,1.05fr)_minmax(0,0.95fr)] lg:gap-10 lg:pb-32 lg:pt-20">
          <motion.div initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.5 }}>
            <span className="inline-flex items-center gap-2 rounded-full border border-brand-200 bg-white/80 px-3.5 py-1.5 text-[12px] font-bold text-brand-800 shadow-soft">
              <Sparkles className="h-3.5 w-3.5 text-brand-500" />
              An AI food concierge that refuses to guess
            </span>
            <h1 className="mt-6 text-balance text-[40px] font-extrabold leading-[1.04] tracking-[-0.035em] text-ink-950 sm:text-[56px] lg:text-[62px]">
              Tell Genie what you crave.
              <span className="relative mt-1 block text-brand-600">
                We&apos;ll handle the rest.
                <svg className="absolute -bottom-2 left-0 h-3 w-[68%] text-brand-300" viewBox="0 0 300 12" fill="none" preserveAspectRatio="none" aria-hidden>
                  <path d="M2 9C60 3 140 2 298 6" stroke="currentColor" strokeWidth="4" strokeLinecap="round" />
                </svg>
              </span>
            </h1>
            <p className="mt-7 max-w-xl text-[16px] leading-relaxed text-ink-600 sm:text-[17px]">
              Twiggy Genie is a food concierge that searches real kitchens across India, screens every dish against your diet
              and allergies in backend code, and places your order only after you confirm.
            </p>

            <div className="mt-8 flex flex-wrap items-center gap-3">
              <Link href={authed ? '/chat' : '/register'} className="btn-primary btn-lg">
                {authed ? 'Open Genie' : 'Start chatting free'} <ArrowRight className="h-4 w-4" />
              </Link>
              <Link href={authed ? '/explore' : '/login'} className="btn-secondary btn-lg">
                {authed ? 'Explore dishes' : 'I already have an account'}
              </Link>
            </div>

            <ul className="mt-8 flex flex-wrap gap-x-6 gap-y-2.5 text-[12.5px] font-semibold text-ink-500">
              <li className="inline-flex items-center gap-1.5">
                <span className="grid h-[18px] w-[18px] place-items-center rounded-full bg-sage-100 text-sage-700">
                  <Check className="h-3 w-3" strokeWidth={3} />
                </span>
                Diet &amp; allergy safe by construction
              </li>
              <li className="inline-flex items-center gap-1.5">
                <span className="grid h-[18px] w-[18px] place-items-center rounded-full bg-sage-100 text-sage-700">
                  <Check className="h-3 w-3" strokeWidth={3} />
                </span>
                No surprise orders — ever
              </li>
              <li className="inline-flex items-center gap-1.5">
                <span className="grid h-[18px] w-[18px] place-items-center rounded-full bg-sage-100 text-sage-700">
                  <Check className="h-3 w-3" strokeWidth={3} />
                </span>
                English · हिंदी · Hinglish
              </li>
            </ul>
          </motion.div>

          <motion.div
            initial={{ opacity: 0, y: 24, scale: 0.97 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            transition={{ duration: 0.6, delay: 0.12 }}
            className="relative px-2 pb-12 sm:px-6 lg:px-0 lg:pb-10"
          >
            <div className="absolute inset-x-10 top-8 -z-0 h-[80%] rounded-[44px] bg-gradient-to-br from-brand-300/40 via-brand-200/30 to-sage-200/50 blur-2xl" aria-hidden />
            <div className="relative z-[1]">
              <HeroVisual />
            </div>
          </motion.div>
        </div>
      </section>

      {/* Stats strip */}
      <section className="border-y border-ink-900/[0.06] bg-white">
        <div className="mx-auto grid w-full max-w-6xl grid-cols-2 gap-y-6 px-4 py-8 sm:grid-cols-4 sm:px-6">
          {STATS.map((s) => (
            <div key={s.label} className="text-center">
              <p className="text-[30px] font-extrabold tracking-[-0.03em] text-ink-950">{s.value}</p>
              <p className="mt-0.5 text-[12.5px] font-semibold uppercase tracking-[0.1em] text-ink-400">{s.label}</p>
            </div>
          ))}
        </div>
      </section>

      {/* Features */}
      <section id="safety" className="mx-auto w-full max-w-6xl scroll-mt-20 px-4 py-20 sm:px-6 lg:py-24">
        <div className="mx-auto max-w-2xl text-center">
          <p className="text-[12px] font-bold uppercase tracking-[0.18em] text-brand-600">Built to be trusted</p>
          <h2 className="mt-3 text-balance text-[32px] font-extrabold tracking-[-0.03em] text-ink-950 sm:text-[40px]">
            A genie that&apos;s helpful on the surface and strict underneath
          </h2>
          <p className="mt-4 text-[15px] leading-relaxed text-ink-500">
            The charming part is the conversation. The dependable part is the engine underneath — deterministic rules that an AI
            can&apos;t sweet-talk past.
          </p>
        </div>

        <div className="mt-12 grid gap-5 lg:grid-cols-3">
          {FEATURES.map((f, i) => {
            const Icon = f.icon;
            return (
              <motion.article
                key={f.title}
                initial={{ opacity: 0, y: 18 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true, margin: '-60px' }}
                transition={{ duration: 0.45, delay: i * 0.08 }}
                className="card flex flex-col p-6 lg:p-7"
              >
                <span className={`grid h-12 w-12 place-items-center rounded-2xl ring-1 ${f.tint}`}>
                  <Icon className="h-[22px] w-[22px]" />
                </span>
                <h3 className="mt-5 text-[19px] font-extrabold tracking-[-0.02em] text-ink-950">{f.title}</h3>
                <p className="mt-2 text-[13.5px] leading-relaxed text-ink-500">{f.body}</p>
                <ul className="mt-5 space-y-2.5 border-t border-ink-900/[0.06] pt-5">
                  {f.bullets.map((b) => (
                    <li key={b} className="flex items-start gap-2 text-[13px] font-medium text-ink-700">
                      <span className="mt-0.5 grid h-4 w-4 shrink-0 place-items-center rounded-full bg-sage-100 text-sage-700">
                        <Check className="h-2.5 w-2.5" strokeWidth={3.5} />
                      </span>
                      {b}
                    </li>
                  ))}
                </ul>
              </motion.article>
            );
          })}
        </div>
      </section>

      {/* How it works */}
      <section id="how" className="scroll-mt-20 bg-white py-20 lg:py-24">
        <div className="mx-auto w-full max-w-6xl px-4 sm:px-6">
          <div className="flex flex-wrap items-end justify-between gap-4">
            <div className="max-w-xl">
              <p className="text-[12px] font-bold uppercase tracking-[0.18em] text-brand-600">From craving to doorstep</p>
              <h2 className="mt-3 text-balance text-[32px] font-extrabold tracking-[-0.03em] text-ink-950 sm:text-[40px]">
                Four steps. Zero guesswork.
              </h2>
            </div>
            <p className="max-w-sm text-[14px] leading-relaxed text-ink-500">
              Chat naturally, or plug any MCP-compatible AI client into the same engine. The flow is identical either way.
            </p>
          </div>

          <ol className="mt-12 grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
            {STEPS.map((s, i) => {
              const Icon = s.icon;
              return (
                <motion.li
                  key={s.title}
                  initial={{ opacity: 0, y: 16 }}
                  whileInView={{ opacity: 1, y: 0 }}
                  viewport={{ once: true, margin: '-60px' }}
                  transition={{ duration: 0.4, delay: i * 0.07 }}
                  className="relative rounded-3xl border border-ink-900/[0.07] bg-cream-50 p-6"
                >
                  <div className="flex items-center justify-between">
                    <span className="grid h-11 w-11 place-items-center rounded-2xl bg-white text-brand-600 shadow-soft ring-1 ring-ink-900/[0.05]">
                      <Icon className="h-5 w-5" />
                    </span>
                    <span className="text-[32px] font-extrabold tracking-tight text-ink-900/[0.08]">0{i + 1}</span>
                  </div>
                  <h3 className="mt-5 text-[16px] font-extrabold tracking-[-0.01em] text-ink-950">{s.title}</h3>
                  <p className="mt-1.5 text-[13px] leading-relaxed text-ink-500">{s.body}</p>
                </motion.li>
              );
            })}
          </ol>

          <div className="mt-12 flex flex-wrap items-center justify-center gap-x-8 gap-y-3 rounded-2xl border border-ink-900/[0.06] bg-cream-50 px-6 py-4 text-[12.5px] font-semibold text-ink-500">
            <span className="inline-flex items-center gap-2"><ShieldCheck className="h-4 w-4 text-sage-600" /> Allergen filtering</span>
            <span className="inline-flex items-center gap-2"><UtensilsCrossed className="h-4 w-4 text-brand-600" /> Jain &amp; veg friendly</span>
            <span className="inline-flex items-center gap-2"><Heart className="h-4 w-4 text-berry-500" /> Favourites &amp; usuals</span>
            <span className="inline-flex items-center gap-2"><MapPin className="h-4 w-4 text-ink-500" /> 6 Indian cities</span>
            <span className="inline-flex items-center gap-2"><Bike className="h-4 w-4 text-ink-500" /> Live order tracking</span>
          </div>
        </div>
      </section>

      {/* MCP section */}
      <section id="mcp" className="scroll-mt-20 px-4 py-20 sm:px-6 lg:py-24">
        <div className="mx-auto w-full max-w-6xl overflow-hidden rounded-[36px] bg-ink-950 text-cream-50 shadow-lift">
          <div className="relative grid gap-10 p-7 sm:p-10 lg:grid-cols-[minmax(0,1fr)_minmax(0,0.9fr)] lg:p-14">
            <div
              className="pointer-events-none absolute inset-0 opacity-80"
              style={{
                backgroundImage:
                  'radial-gradient(34rem 26rem at 100% 0%, rgba(249,106,27,0.35), transparent 60%), radial-gradient(26rem 20rem at 0% 100%, rgba(71,138,80,0.28), transparent 60%)',
              }}
              aria-hidden
            />
            <div className="relative">
              <span className="inline-flex items-center gap-2 rounded-full border border-white/15 bg-white/[0.06] px-3 py-1 text-[11px] font-bold uppercase tracking-[0.16em] text-brand-200">
                <Plug className="h-3.5 w-3.5" /> Powered by MCP
              </span>
              <h2 className="mt-5 text-balance text-[30px] font-extrabold leading-[1.1] tracking-[-0.03em] sm:text-[38px]">
                Bring your own AI client. Keep the same safety net.
              </h2>
              <p className="mt-4 max-w-lg text-[14.5px] leading-relaxed text-cream-300/75">
                The authenticated MCP server exposes the exact same commerce backend over Streamable HTTP. Every user gets an
                isolated bearer token, and every order still needs a server-minted confirmation ID.
              </p>
              <div className="mt-7 flex flex-wrap gap-x-5 gap-y-2 text-[12.5px] font-semibold text-cream-300/80">
                <span className="inline-flex items-center gap-1.5"><LockKeyhole className="h-3.5 w-3.5 text-brand-300" /> Bearer-authenticated /mcp</span>
                <span className="inline-flex items-center gap-1.5"><Wrench className="h-3.5 w-3.5 text-brand-300" /> 8 focused tools</span>
                <span className="inline-flex items-center gap-1.5"><ChefHat className="h-3.5 w-3.5 text-brand-300" /> Same rules as the app</span>
              </div>
              <div className="mt-8 flex flex-wrap gap-3">
                <Link href={authed ? '/connect' : '/register'} className="btn-primary btn-lg">
                  Connect your client <ArrowRight className="h-4 w-4" />
                </Link>
                <Link href={authed ? '/chat' : '/login'} className="btn inline-flex items-center justify-center gap-2 rounded-2xl border border-white/15 bg-white/[0.06] px-5 py-3 text-[15px] font-semibold text-cream-50 transition hover:bg-white/[0.12]">
                  Try the chat
                </Link>
              </div>
            </div>

            <div className="relative">
              <div className="rounded-3xl border border-white/10 bg-white/[0.05] p-5 backdrop-blur">
                <div className="flex items-center justify-between">
                  <p className="text-[11px] font-bold uppercase tracking-[0.16em] text-cream-300/55">MCP tools</p>
                  <span className="rounded-full bg-sage-500/20 px-2 py-0.5 text-[10.5px] font-bold text-sage-300">/mcp · Streamable HTTP</span>
                </div>
                <ul className="mt-4 grid grid-cols-1 gap-2 sm:grid-cols-2">
                  {MCP_TOOLS.map((t, i) => (
                    <li key={t} className="flex items-center gap-2 rounded-xl border border-white/[0.07] bg-ink-900/60 px-3 py-2">
                      <span className="font-mono text-[10px] font-bold text-brand-300">{String(i + 1).padStart(2, '0')}</span>
                      <span className="truncate font-mono text-[11.5px] font-semibold text-cream-100">{t}</span>
                    </li>
                  ))}
                </ul>
                <div className="mt-4 overflow-x-auto rounded-2xl bg-ink-950/80 p-4 ring-1 ring-white/[0.06]">
                  <pre className="font-mono text-[11px] leading-relaxed text-cream-200/90">
{`{
  "mcpServers": {
    "twiggy-genie": {
      "type": "http",
      "url": "http://localhost:8001/mcp",
      "headers": {
        "Authorization": "Bearer <your-token>"
      }
    }
  }
}`}
                  </pre>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Final CTA */}
      <section className="bg-warm-mesh border-t border-ink-900/[0.05]">
        <div className="mx-auto w-full max-w-3xl px-4 py-20 text-center sm:px-6 lg:py-24">
          <span className="mx-auto grid h-14 w-14 place-items-center rounded-2xl bg-gradient-to-br from-brand-400 via-brand-500 to-brand-700 text-white shadow-glow">
            <Sparkles className="h-6 w-6" />
          </span>
          <h2 className="mt-6 text-balance text-[34px] font-extrabold tracking-[-0.03em] text-ink-950 sm:text-[44px]">
            Hungry? Your Genie is already listening.
          </h2>
          <p className="mx-auto mt-4 max-w-lg text-[15.5px] leading-relaxed text-ink-500">
            Set your diet, allergies and city once. Every recommendation, cart and order after that is checked for you.
          </p>
          <div className="mt-8 flex flex-wrap items-center justify-center gap-3">
            <Link href={authed ? '/chat' : '/register'} className="btn-primary btn-lg">
              {authed ? 'Open Genie' : 'Create your free account'} <ArrowRight className="h-4 w-4" />
            </Link>
            {!authed ? (
              <Link href="/login" className="btn-secondary btn-lg">
                Sign in
              </Link>
            ) : null}
          </div>
        </div>
      </section>

      {/* Footer */}
      <footer className="border-t border-ink-900/[0.06] bg-cream-50">
        <div className="mx-auto flex w-full max-w-6xl flex-col items-center justify-between gap-4 px-4 py-7 text-[12.5px] text-ink-400 sm:flex-row sm:px-6">
          <Logo />
          <p className="text-center sm:text-right">
            Food safety checks run in backend code. Orders are confirmed by you. Built for the Twiggy Genie challenge.
          </p>
        </div>
      </footer>
    </div>
  );
}
