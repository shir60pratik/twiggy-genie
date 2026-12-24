'use client';

import { ShieldCheck } from 'lucide-react';
import type { DishCard as DishCardType } from '@/lib/types';
import { DishCard } from './DishCard';

export function RecommendationCards({
  items,
  totalEligible,
  query,
  onRestaurantClick,
}: {
  items: DishCardType[];
  totalEligible?: number;
  query?: string;
  onRestaurantClick?: (restaurantId: string, restaurantName: string) => void;
}) {
  if (!items?.length) return null;
  const shown = items.slice(0, 4);
  return (
    <div className="mt-3">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-1.5 px-0.5">
        <p className="inline-flex items-center gap-1.5 text-[11.5px] font-semibold text-sage-700">
          <ShieldCheck className="h-3.5 w-3.5" />
          {totalEligible && totalEligible > shown.length
            ? `Top ${shown.length} of ${totalEligible} safe matches`
            : `Safe for your profile${query ? ` · “${query}”` : ''}`}
        </p>
        {totalEligible && totalEligible > shown.length ? (
          <span className="text-[11px] text-ink-400">Ask Genie to see more or refine</span>
        ) : null}
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        {shown.map((dish) => (
          <DishCard
            key={dish.dish_id}
            dish={dish}
            restaurant={dish.restaurant}
            showReasons
            showAllergens={false}
            onRestaurantClick={onRestaurantClick}
          />
        ))}
      </div>
    </div>
  );
}
