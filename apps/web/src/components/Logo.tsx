import Link from 'next/link';
import { cn } from '@/lib/format';

export function Logo({ compact = false, href = '/', light = false }: { compact?: boolean; href?: string; light?: boolean }) {
  return (
    <Link href={href} className="group inline-flex items-center gap-2.5" aria-label="Twiggy Genie home">
      <span className="relative grid h-9 w-9 place-items-center rounded-[14px] bg-gradient-to-br from-brand-400 via-brand-500 to-brand-700 text-white shadow-glow transition group-hover:scale-[1.03]">
        <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" aria-hidden="true">
          <path
            d="M12 2.5c.5 2.7 2.1 3.9 4.5 4.4-1 1.4-2.3 2.2-3.8 2.6 1.9 1.7 3.1 3.9 3.1 6.4a5.8 5.8 0 1 1-11.6 0c0-1 .2-1.9.7-2.8.7 1 1.7 1.6 2.8 1.8-.5-3.3.8-6.2 4.3-8.1-.5-1.4-.5-2.8 0-4.3Z"
            fill="currentColor"
            opacity="0.95"
          />
          <circle cx="12" cy="16" r="1.4" fill="#F96A1B" />
        </svg>
      </span>
      {!compact && (
        <span className="flex items-baseline gap-1.5">
          <span className={cn('text-[19px] font-extrabold tracking-tight', light ? 'text-cream-50' : 'text-ink-950')}>Twiggy</span>
          <span className="rounded-lg bg-brand-500/12 px-1.5 py-0.5 text-[10px] font-bold uppercase tracking-[0.14em] text-brand-700">Genie</span>
        </span>
      )}
    </Link>
  );
}
