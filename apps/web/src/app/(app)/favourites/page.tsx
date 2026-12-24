'use client';

import { useEffect, useMemo } from 'react';
import Link from 'next/link';
import { Heart, MessageCircle, RefreshCw, ShieldCheck, TriangleAlert } from 'lucide-react';
import { PageHeader, PageScroll } from '@/components/AppShell';
import { DishCard, type DishCardLike } from '@/components/DishCard';
import { useAuth } from '@/components/AuthProvider';
import { useShop } from '@/components/ShopProvider';
import { dietLabel } from '@/lib/format';

export default function FavouritesPage() {
  const { user } = useAuth();
  const { favourites, refreshFavourites } = useShop();

  useEffect(() => {
    void refreshFavourites();
  }, [refreshFavourites]);

  const safeCount = useMemo(() => favourites.filter((f) => f.safety?.safe).length, [favourites]);
  const blockedCount = favourites.length - safeCount;
  const profile = user?.profile;

  return (
    <PageScroll>
      <PageHeader
        title="Favourites"
        subtitle={
          profile?.allergens?.length
            ? `Dishes you’ve saved, re-checked against your ${dietLabel(profile.diet)} profile and ${profile.allergens.map((a) => a.replace(/_/g, ' ')).join(', ')} allergy.`
            : `Dishes you’ve saved, re-checked against your ${dietLabel(profile?.diet)} profile every time.`
        }
        actions={
          <button type="button" onClick={() => void refreshFavourites()} className="btn-secondary btn-sm">
            <RefreshCw className="h-3.5 w-3.5" /> Refresh checks
          </button>
        }
      />

      {favourites.length === 0 ? (
        <div className="card flex flex-col items-center px-6 py-14 text-center">
          <span className="grid h-14 w-14 place-items-center rounded-2xl bg-brand-50 text-brand-600">
            <Heart className="h-6 w-6" />
          </span>
          <h2 className="mt-5 text-[19px] font-extrabold tracking-[-0.02em] text-ink-950">No favourites yet</h2>
          <p className="mx-auto mt-2 max-w-sm text-[13.5px] leading-relaxed text-ink-500">
            Tap the heart on any dish in chat or Explore and it’ll be waiting here — with a fresh safety check every time you visit.
          </p>
          <div className="mt-6 flex flex-wrap justify-center gap-2.5">
            <Link href="/explore" className="btn-primary">
              Explore dishes
            </Link>
            <Link href="/chat" className="btn-secondary">
              <MessageCircle className="h-4 w-4" /> Ask Genie
            </Link>
          </div>
        </div>
      ) : (
        <>
          <div className="mb-5 flex flex-wrap items-center gap-x-4 gap-y-2 rounded-2xl border border-sage-200 bg-sage-50/80 px-4 py-3">
            <span className="inline-flex items-center gap-2 text-[12.5px] font-bold text-sage-800">
              <ShieldCheck className="h-4 w-4" /> {safeCount} safe for you right now
            </span>
            {blockedCount > 0 ? (
              <span className="inline-flex items-center gap-1.5 text-[12.5px] font-semibold text-amber-800">
                <TriangleAlert className="h-3.5 w-3.5" /> {blockedCount} blocked by your safety profile and can’t be added
              </span>
            ) : null}
          </div>

          {blockedCount > 0 ? (
            <p className="mb-5 text-[12px] leading-relaxed text-ink-500">
              When your diet or allergen profile changes, saved dishes are re-evaluated by the Food Safety Shield. Blocked dishes stay
              in your list so you can see why, but they can never be added to a cart.
            </p>
          ) : null}

          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {favourites.map((f) => {
              const dish: DishCardLike = {
                dish_id: f.dish_id,
                name: f.name,
                veg_type: f.veg_type,
                jain_friendly: f.jain_friendly,
                spice_level: f.spice_level,
                allergens: f.allergens,
                price: f.price,
                rating: f.rating,
                safety: f.safety,
              };
              return (
                <DishCard
                  key={f.dish_id}
                  dish={dish}
                  restaurant={f.restaurant}
                  showAllergens
                />
              );
            })}
          </div>
        </>
      )}
    </PageScroll>
  );
}
