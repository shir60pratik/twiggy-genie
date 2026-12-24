import Link from 'next/link';
import { ShieldCheck, Sparkles, BadgeCheck, Languages } from 'lucide-react';
import { Logo } from './Logo';

const POINTS = [
  {
    icon: ShieldCheck,
    title: 'Diet & allergen checks in code, not vibes',
    body: 'Every dish is validated against your profile by the Food Safety Shield before you ever see it.',
  },
  {
    icon: BadgeCheck,
    title: 'You confirm every order',
    body: 'Genie previews the bill with a one-time confirmation. Nothing is placed until you say yes.',
  },
  {
    icon: Languages,
    title: 'English, Hindi or Hinglish',
    body: '“Kuch spicy chahiye under ₹300” works just as well as a full sentence.',
  },
];

export function AuthShell({
  title,
  subtitle,
  children,
  footer,
}: {
  title: string;
  subtitle?: string;
  children: React.ReactNode;
  footer?: React.ReactNode;
}) {
  return (
    <div className="bg-warm-mesh min-h-screen lg:grid lg:grid-cols-[minmax(0,1fr)_minmax(0,1.05fr)]">
      {/* Brand panel */}
      <aside className="relative hidden overflow-hidden bg-ink-950 p-10 text-cream-50 lg:flex lg:flex-col xl:p-14">
        <div
          className="pointer-events-none absolute inset-0 opacity-70"
          style={{
            backgroundImage:
              'radial-gradient(38rem 28rem at 110% 0%, rgba(249,106,27,0.42), transparent 62%), radial-gradient(30rem 24rem at -10% 100%, rgba(71,138,80,0.32), transparent 60%)',
          }}
          aria-hidden
        />
        <div className="bg-dots pointer-events-none absolute inset-0 opacity-[0.07]" aria-hidden />
        <div className="relative">
          <Logo light />
        </div>

        <div className="relative mt-auto max-w-lg">
          <span className="inline-flex items-center gap-1.5 rounded-full border border-white/15 bg-white/[0.07] px-3 py-1 text-[11.5px] font-bold uppercase tracking-[0.14em] text-brand-200">
            <Sparkles className="h-3.5 w-3.5" /> Your food genie
          </span>
          <h2 className="mt-5 text-balance text-[34px] font-extrabold leading-[1.08] tracking-[-0.03em] xl:text-[40px]">
            Food that listens. <span className="text-brand-300">Safety that doesn&apos;t budge.</span>
          </h2>
          <p className="mt-4 max-w-md text-[14.5px] leading-relaxed text-cream-300/80">
            Tell Genie what you crave. It searches 120 real kitchens across 6 cities, checks every dish against your diet and
            allergies, and only places the order after you confirm.
          </p>

          <ul className="mt-9 space-y-5">
            {POINTS.map((p) => {
              const Icon = p.icon;
              return (
                <li key={p.title} className="flex gap-3.5">
                  <span className="mt-0.5 grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-white/[0.08] text-brand-300 ring-1 ring-white/10">
                    <Icon className="h-[18px] w-[18px]" />
                  </span>
                  <div>
                    <p className="text-[14px] font-bold text-cream-50">{p.title}</p>
                    <p className="mt-0.5 text-[12.5px] leading-relaxed text-cream-300/65">{p.body}</p>
                  </div>
                </li>
              );
            })}
          </ul>
        </div>

        <p className="relative mt-12 text-[11.5px] text-cream-300/45">
          120 restaurants · 3,000 dishes · 6 cities · 8 MCP tools
        </p>
      </aside>

      {/* Form panel */}
      <main className="flex min-h-screen flex-col px-5 py-7 sm:px-10 lg:px-14 lg:py-10">
        <div className="flex items-center justify-between lg:hidden">
          <Logo />
        </div>
        <div className="mx-auto flex w-full max-w-md flex-1 flex-col justify-center py-10">
          <div className="mb-7 lg:hidden">
            <p className="text-[11.5px] font-bold uppercase tracking-[0.16em] text-brand-600">Twiggy Genie</p>
          </div>
          <h1 className="text-[30px] font-extrabold tracking-[-0.03em] text-ink-950 sm:text-[34px]">{title}</h1>
          {subtitle ? <p className="mt-2 text-[14px] leading-relaxed text-ink-500">{subtitle}</p> : null}
          <div className="mt-8">{children}</div>
          {footer ? <div className="mt-7 text-center text-[13.5px] text-ink-500">{footer}</div> : null}
        </div>
        <div className="mx-auto flex w-full max-w-md items-center justify-between text-[11.5px] text-ink-400">
          <span>© {new Date().getFullYear()} Twiggy Genie</span>
          <Link href="/" className="font-semibold text-ink-500 transition hover:text-brand-700">
            ← Back to home
          </Link>
        </div>
      </main>
    </div>
  );
}
