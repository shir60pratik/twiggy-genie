import { Flame, Leaf, Star, ShieldCheck, Clock3 } from 'lucide-react';
import { cn } from '@/lib/format';

/** FSSAI-style veg / egg / non-veg mark. */
export function VegMark({ vegType, className }: { vegType: string | null | undefined; className?: string }) {
  const isVeg = vegType === 'veg';
  const isEgg = vegType === 'egg';
  const color = isVeg ? 'border-sage-600' : isEgg ? 'border-amber-500' : 'border-berry-600';
  const dot = isVeg ? 'bg-sage-600' : isEgg ? 'bg-amber-500' : 'bg-berry-600';
  return (
    <span
      className={cn('inline-grid h-4 w-4 shrink-0 place-items-center rounded-[4px] border-[1.5px] bg-white', color, className)}
      title={isVeg ? 'Vegetarian' : isEgg ? 'Contains egg' : 'Non-vegetarian'}
      aria-label={isVeg ? 'Vegetarian' : isEgg ? 'Contains egg' : 'Non-vegetarian'}
    >
      <span className={cn('block h-2 w-2 rounded-full', dot)} />
    </span>
  );
}

export function SpiceMeter({ level, showLabel = true }: { level: number; showLabel?: boolean }) {
  if (!level || level <= 0) {
    return (
      <span className="inline-flex items-center gap-1 text-[11px] font-medium text-ink-400">
        {showLabel ? 'Not spicy' : null}
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-0.5" title={`Spice level ${level} of 5`}>
      {Array.from({ length: Math.min(5, Math.max(1, level)) }).map((_, i) => (
        <Flame key={i} className={cn('h-3 w-3', i < level ? 'text-brand-500' : 'text-ink-200')} fill={i < level ? 'currentColor' : 'none'} />
      ))}
      {showLabel ? <span className="ml-1 text-[11px] font-medium text-ink-500">{level}/5</span> : null}
    </span>
  );
}

export function RatingBadge({ rating, className }: { rating: number; className?: string }) {
  return (
    <span className={cn('inline-flex items-center gap-1 rounded-md bg-sage-600 px-1.5 py-0.5 text-[11px] font-bold text-white', className)}>
      <Star className="h-3 w-3" fill="currentColor" />
      {Number(rating).toFixed(1)}
    </span>
  );
}

export function EtaChip({ minutes, className }: { minutes: number | null | undefined; className?: string }) {
  if (minutes === null || minutes === undefined) return null;
  return (
    <span className={cn('inline-flex items-center gap-1 text-xs font-medium text-ink-500', className)}>
      <Clock3 className="h-3.5 w-3.5 text-ink-400" />
      {minutes} min
    </span>
  );
}

export function SafetyChip({ diet, allergens, className }: { diet?: string | null; allergens?: string[]; className?: string }) {
  const clean = allergens && allergens.length > 0;
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 rounded-full border border-sage-200 bg-sage-50 px-2.5 py-1 text-[11px] font-semibold text-sage-700',
        className,
      )}
    >
      <ShieldCheck className="h-3.5 w-3.5" />
      {clean ? `Safety-checked · no ${allergens!.map((a) => a.replace(/_/g, ' ')).join(', ')}` : 'Safety-checked for your diet'}
      {diet ? <span className="sr-only">{diet}</span> : null}
    </span>
  );
}

export function JainChip({ className }: { className?: string }) {
  return (
    <span className={cn('inline-flex items-center gap-1 rounded-full bg-sage-50 px-2 py-0.5 text-[11px] font-semibold text-sage-700', className)}>
      <Leaf className="h-3 w-3" />
      Jain-friendly
    </span>
  );
}

export function AllergenChips({ allergens, max = 4 }: { allergens: string[]; max?: number }) {
  if (!allergens?.length) {
    return <span className="text-[11px] text-ink-400">No declared allergens</span>;
  }
  const shown = allergens.slice(0, max);
  const rest = allergens.length - shown.length;
  return (
    <span className="flex flex-wrap items-center gap-1">
      {shown.map((a) => (
        <span key={a} className="rounded-md bg-amber-50 px-1.5 py-0.5 text-[10.5px] font-medium text-amber-800">
          {a.replace(/_/g, ' ')}
        </span>
      ))}
      {rest > 0 ? <span className="text-[10.5px] text-ink-400">+{rest}</span> : null}
    </span>
  );
}

export function OpenBadge({ isOpen }: { isOpen: boolean }) {
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-semibold',
        isOpen ? 'bg-sage-50 text-sage-700' : 'bg-berry-50 text-berry-700',
      )}
    >
      <span className={cn('h-1.5 w-1.5 rounded-full', isOpen ? 'bg-sage-500' : 'bg-berry-500')} />
      {isOpen ? 'Open now' : 'Closed'}
    </span>
  );
}
