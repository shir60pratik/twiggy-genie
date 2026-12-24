'use client';

import { useState } from 'react';
import { motion } from 'framer-motion';
import { Check, Heart, Loader2, Plus, ShieldCheck, Store } from 'lucide-react';
import { cn, money } from '@/lib/format';
import type { SafetyVerdict } from '@/lib/types';
import { useShop } from './ShopProvider';
import { EtaChip, JainChip, RatingBadge, SpiceMeter, VegMark } from './FoodBadge';

export interface DishCardLike {
  dish_id: string;
  name: string;
  veg_type: string;
  jain_friendly: boolean | null;
  spice_level: number;
  allergens: string[];
  price: number;
  rating: number;
  prep_minutes?: number;
  eta_minutes?: number;
  total_for_one?: number;
  match_reasons?: string[];
  category?: string;
  safety?: SafetyVerdict;
}

export interface DishRestaurant {
  id: string;
  name: string;
  city?: string;
  cuisine?: string;
  rating?: number;
  is_open?: boolean;
}

interface DishCardProps {
  dish: DishCardLike;
  restaurant?: DishRestaurant;
  showReasons?: boolean;
  showAllergens?: boolean;
  onRestaurantClick?: (restaurantId: string, restaurantName: string) => void;
  className?: string;
  compact?: boolean;
}

export function DishCard({ dish, restaurant, showReasons = false, showAllergens = false, onRestaurantClick, className, compact = false }: DishCardProps) {
  const { addItem, toggleFavourite, favouriteIds } = useShop();
  const [adding, setAdding] = useState(false);
  const [justAdded, setJustAdded] = useState(false);
  const [favBusy, setFavBusy] = useState(false);
  const isFav = favouriteIds.has(dish.dish_id);
  const unsafe = dish.safety ? !dish.safety.safe : false;
  const closed = restaurant?.is_open === false;
  const disabled = unsafe || closed || adding;

  const onAdd = async () => {
    if (disabled) return;
    setAdding(true);
    const ok = await addItem(dish.dish_id, dish.name);
    setAdding(false);
    if (ok) {
      setJustAdded(true);
      window.setTimeout(() => setJustAdded(false), 1600);
    }
  };

  const onFav = async () => {
    if (favBusy) return;
    setFavBusy(true);
    await toggleFavourite(dish.dish_id, dish.name);
    setFavBusy(false);
  };

  const reasons = (dish.match_reasons ?? []).filter((r) => !/^Rs \d+ all-in/.test(r) || showReasons).slice(0, 2);

  return (
    <motion.article
      whileHover={{ y: -2 }}
      transition={{ duration: 0.16 }}
      className={cn(
        'group relative flex h-full flex-col rounded-3xl border border-ink-900/[0.07] bg-white p-4 shadow-soft transition hover:border-brand-200 hover:shadow-lift',
        compact && 'rounded-2xl p-3.5',
        className,
      )}
    >
      <div className="flex items-start gap-2">
        <VegMark vegType={dish.veg_type} className="mt-1" />
        <div className="min-w-0 flex-1">
          <h3 className="text-[15px] font-bold leading-snug tracking-[-0.01em] text-ink-950">{dish.name}</h3>
          <div className="mt-1 flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-xs text-ink-500">
            {restaurant ? (
              onRestaurantClick && restaurant.id ? (
                <button
                  type="button"
                  onClick={() => onRestaurantClick(restaurant.id, restaurant.name)}
                  className="inline-flex max-w-full items-center gap-1 truncate font-medium text-ink-700 underline-offset-2 hover:text-brand-700 hover:underline"
                >
                  <Store className="h-3 w-3 shrink-0 text-ink-400" />
                  <span className="truncate">{restaurant.name}</span>
                </button>
              ) : (
                <span className="inline-flex max-w-full items-center gap-1 truncate">
                  <Store className="h-3 w-3 shrink-0 text-ink-400" />
                  <span className="truncate">{restaurant.name}</span>
                </span>
              )
            ) : null}
            {restaurant?.cuisine ? <span className="text-ink-300">·</span> : null}
            {restaurant?.cuisine ? <span>{restaurant.cuisine}</span> : null}
          </div>
        </div>
        <button
          type="button"
          onClick={onFav}
          className={cn(
            'grid h-8 w-8 shrink-0 place-items-center rounded-full border transition',
            isFav
              ? 'border-brand-200 bg-brand-50 text-brand-600'
              : 'border-transparent text-ink-300 hover:border-ink-200 hover:bg-cream-50 hover:text-brand-500',
          )}
          aria-label={isFav ? `Remove ${dish.name} from favourites` : `Save ${dish.name} to favourites`}
          aria-pressed={isFav}
        >
          {favBusy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Heart className={cn('h-4 w-4', isFav && 'fill-current')} />}
        </button>
      </div>

      <div className="mt-2.5 flex flex-wrap items-center gap-x-2.5 gap-y-1.5">
        <RatingBadge rating={dish.rating} />
        <EtaChip minutes={dish.eta_minutes} />
        <SpiceMeter level={dish.spice_level} />
      </div>

      {(dish.jain_friendly === true && dish.veg_type === 'veg') || dish.category ? (
        <div className="mt-2 flex flex-wrap items-center gap-1.5">
          {dish.jain_friendly === true && dish.veg_type === 'veg' ? <JainChip /> : null}
          {dish.category && dish.category !== 'other' ? (
            <span className="rounded-full bg-cream-100 px-2 py-0.5 text-[11px] font-medium capitalize text-ink-500">{dish.category}</span>
          ) : null}
        </div>
      ) : null}

      {showReasons && reasons.length > 0 ? (
        <ul className="mt-2.5 space-y-1">
          {reasons.map((reason) => (
            <li key={reason} className="flex items-start gap-1.5 text-[11.5px] leading-snug text-ink-500">
              <ShieldCheck className="mt-[1px] h-3 w-3 shrink-0 text-sage-600" />
              <span>{reason}</span>
            </li>
          ))}
        </ul>
      ) : null}

      {unsafe && dish.safety ? (
        <p className="mt-2.5 rounded-xl bg-berry-50 px-2.5 py-2 text-[11.5px] font-medium leading-snug text-berry-700">
          {dish.safety.reasons[0] || 'Not safe for your current profile.'}
        </p>
      ) : null}
      {closed && !unsafe ? (
        <p className="mt-2.5 rounded-xl bg-cream-100 px-2.5 py-2 text-[11.5px] font-medium text-ink-600">
          This restaurant is closed right now.
        </p>
      ) : null}

      <div className="mt-auto flex items-end justify-between gap-2 pt-3.5">
        <div className="min-w-0">
          <p className="text-[15px] font-extrabold tracking-tight text-ink-950">
            {money(dish.price)}
            <span className="ml-1 text-[11px] font-medium text-ink-400">dish price</span>
          </p>
          {dish.total_for_one !== undefined ? (
            <p className="text-[11px] font-medium text-ink-500">{money(dish.total_for_one)} all-in for one</p>
          ) : dish.prep_minutes !== undefined ? (
            <p className="text-[11px] text-ink-400">Ready in ~{dish.prep_minutes} min</p>
          ) : null}
          {showAllergens ? (
            <p className="mt-1 text-[10.5px] text-ink-400">
              {dish.allergens.length ? `Contains: ${dish.allergens.map((a) => a.replace(/_/g, ' ')).join(', ')}` : 'No declared allergens'}
            </p>
          ) : null}
        </div>
        <button
          type="button"
          onClick={onAdd}
          disabled={disabled}
          className={cn(
            'inline-flex h-9 shrink-0 items-center gap-1.5 rounded-xl px-3.5 text-[13px] font-bold transition',
            justAdded
              ? 'bg-sage-600 text-white'
              : 'bg-brand-500 text-white shadow-glow hover:bg-brand-600 active:scale-[0.98] disabled:bg-ink-200 disabled:text-ink-400 disabled:shadow-none',
          )}
          aria-label={`Add ${dish.name} to cart`}
        >
          {adding ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
          ) : justAdded ? (
            <Check className="h-3.5 w-3.5" />
          ) : (
            <Plus className="h-3.5 w-3.5" strokeWidth={2.6} />
          )}
          {justAdded ? 'Added' : 'Add'}
        </button>
      </div>
    </motion.article>
  );
}
