'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import { useRouter } from 'next/navigation';
import { AnimatePresence, motion } from 'framer-motion';
import {
  ArrowLeft,
  ArrowRight,
  Check,
  ChefHat,
  Heart,
  Loader2,
  MapPin,
  ShieldCheck,
  Sparkles,
  TriangleAlert,
  Wallet,
} from 'lucide-react';
import { useAuth } from '@/components/AuthProvider';
import { ApiError, apiFetch, errorMessage } from '@/lib/api';
import { ALLERGENS, CITIES, CITY_CENTERS, CUISINES, DIETS, SPICE_LABELS, cn, dietEmoji, dietLabel } from '@/lib/format';
import type { Address, Diet, User } from '@/lib/types';

const STEP_META = [
  { title: 'Where should we deliver?', subtitle: 'Pick your city and how you eat. Genie uses this as the baseline for every search.' },
  { title: 'Anything we should avoid?', subtitle: 'Allergies are enforced from structured dish data in backend code. Dishes without verified allergen data are never shown.' },
  { title: 'Fine-tune your taste', subtitle: 'Optional — a typical budget and cuisines you love help Genie rank better. You can change any of this later.' },
];

function toggle<T>(list: T[], value: T): T[] {
  return list.includes(value) ? list.filter((x) => x !== value) : [...list, value];
}

export default function OnboardingPage() {
  const { user, ready, updateUser, refreshUser } = useAuth();
  const router = useRouter();

  const [step, setStep] = useState(0);
  const [direction, setDirection] = useState(1);
  const [hydrated, setHydrated] = useState(false);

  const [city, setCity] = useState<string>('Bengaluru');
  const [diet, setDiet] = useState<Diet>('nonveg');
  const [allergens, setAllergens] = useState<string[]>([]);
  const [spice, setSpice] = useState<number>(0);
  const [budget, setBudget] = useState<string>('');
  const [cuisines, setCuisines] = useState<string[]>([]);

  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const initRef = useRef(false);

  useEffect(() => {
    if (ready && !user) {
      router.replace('/login?next=%2Fonboarding');
    }
  }, [ready, user, router]);

  useEffect(() => {
    if (!user || initRef.current) return;
    initRef.current = true;
    const p = user.profile;
    if (p) {
      setCity(p.city || 'Bengaluru');
      setDiet((p.diet as Diet) || 'nonveg');
      setAllergens(p.allergens ?? []);
      setSpice(p.spice_preference ?? 0);
      setBudget(p.budget ? String(Math.round(p.budget)) : '');
      setCuisines(p.favourite_cuisines ?? []);
    }
    setHydrated(true);
  }, [user]);

  const budgetNumber = useMemo(() => {
    const trimmed = budget.trim();
    if (!trimmed) return null;
    const n = Number(trimmed);
    return Number.isFinite(n) ? n : NaN;
  }, [budget]);

  const budgetValid = budgetNumber === null || (budgetNumber > 0 && budgetNumber <= 100000);

  const goNext = () => {
    if (step < 2) {
      setError(null);
      setDirection(1);
      setStep((s) => s + 1);
    }
  };
  const goBack = () => {
    if (step > 0) {
      setError(null);
      setDirection(-1);
      setStep((s) => s - 1);
    }
  };

  const finish = async () => {
    if (saving || !user) return;
    setError(null);
    if (!budgetValid) {
      setError('Budget should be a positive amount up to ₹1,00,000, or left blank.');
      return;
    }
    setSaving(true);
    try {
      const body: Record<string, unknown> = {
        city,
        diet,
        allergens,
        favourite_cuisines: cuisines,
      };
      if (budgetNumber !== null) body.budget = budgetNumber;
      else if (user.profile?.budget) body.clear_budget = true;
      if (spice > 0) body.spice_preference = spice;

      await apiFetch<User>('/api/users/me', { method: 'PATCH', body });

      // Keep the default delivery address in step with the chosen city so searches and ETAs are accurate.
      const currentCity = user.profile?.city;
      const defaultAddr: Address | undefined = user.addresses.find((a) => a.is_default) ?? user.addresses[0];
      if (currentCity !== city) {
        const center = CITY_CENTERS[city];
        const addressBody = {
          city,
          area: city,
          line1: `Central ${city}`,
          lat: center?.lat,
          lng: center?.lng,
        };
        if (defaultAddr && defaultAddr.city !== city) {
          await apiFetch<Address>(`/api/users/me/addresses/${encodeURIComponent(defaultAddr.id)}`, {
            method: 'PATCH',
            body: { ...addressBody, is_default: true },
          });
        } else if (!defaultAddr) {
          await apiFetch<Address>('/api/users/me/addresses', {
            method: 'POST',
            body: { ...addressBody, label: 'Home', is_default: true },
          });
        }
      }

      const fresh = await refreshUser();
      if (fresh) updateUser(fresh);
      router.replace('/chat');
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        router.replace('/login?next=%2Fonboarding');
        return;
      }
      setError(errorMessage(err));
      setSaving(false);
    }
  };

  if (!ready || !user || !hydrated) {
    return (
      <div className="bg-warm-mesh grid min-h-screen place-items-center">
        <div className="flex items-center gap-2 text-sm font-medium text-ink-500">
          <Loader2 className="h-4 w-4 animate-spin text-brand-500" /> Setting the table…
        </div>
      </div>
    );
  }

  const firstName = user.name.split(' ')[0] || 'there';

  return (
    <div className="bg-warm-mesh flex min-h-screen flex-col">
      <header className="mx-auto flex w-full max-w-3xl items-center justify-between px-5 pb-2 pt-6 sm:px-8">
        <div className="inline-flex items-center gap-2.5">
          <span className="grid h-9 w-9 place-items-center rounded-[14px] bg-gradient-to-br from-brand-400 via-brand-500 to-brand-700 text-white shadow-glow">
            <Sparkles className="h-4 w-4" />
          </span>
          <span className="text-[15px] font-extrabold tracking-tight text-ink-950">
            Twiggy <span className="text-brand-600">Genie</span>
          </span>
        </div>
        <button
          type="button"
          onClick={() => router.replace('/chat')}
          className="rounded-lg px-2.5 py-1.5 text-[12.5px] font-semibold text-ink-500 transition hover:bg-white hover:text-ink-800"
        >
          Skip for now
        </button>
      </header>

      <main className="mx-auto flex w-full max-w-3xl flex-1 flex-col px-5 pb-10 pt-6 sm:px-8">
        {/* Progress */}
        <div className="flex items-center gap-2" aria-label={`Step ${step + 1} of 3`}>
          {[0, 1, 2].map((i) => (
            <div key={i} className="flex flex-1 items-center gap-2">
              <span
                className={cn(
                  'grid h-7 w-7 shrink-0 place-items-center rounded-full text-[12px] font-extrabold transition',
                  i < step
                    ? 'bg-sage-500 text-white'
                    : i === step
                      ? 'bg-ink-900 text-cream-50'
                      : 'bg-white text-ink-400 ring-1 ring-ink-900/10',
                )}
              >
                {i < step ? <Check className="h-3.5 w-3.5" strokeWidth={3} /> : i + 1}
              </span>
              {i < 2 ? (
                <span className={cn('h-1 flex-1 rounded-full transition', i < step ? 'bg-sage-400' : 'bg-ink-900/[0.08]')} />
              ) : null}
            </div>
          ))}
        </div>

        <div className="mt-8">
          <p className="text-[12px] font-bold uppercase tracking-[0.16em] text-brand-600">
            Step {step + 1} of 3 · Hi {firstName}
          </p>
          <h1 className="mt-2 text-balance text-[28px] font-extrabold tracking-[-0.03em] text-ink-950 sm:text-[34px]">
            {STEP_META[step].title}
          </h1>
          <p className="mt-2 max-w-xl text-[14px] leading-relaxed text-ink-500">{STEP_META[step].subtitle}</p>
        </div>

        {error ? (
          <div role="alert" className="mt-5 flex items-start gap-2.5 rounded-2xl border border-berry-200 bg-berry-50 px-3.5 py-3 text-[13px] font-medium text-berry-700">
            <TriangleAlert className="mt-0.5 h-4 w-4 shrink-0" />
            <span>{error}</span>
          </div>
        ) : null}

        <div className="relative mt-7 flex-1">
          <AnimatePresence mode="wait" initial={false}>
            <motion.div
              key={step}
              initial={{ opacity: 0, x: direction * 24 }}
              animate={{ opacity: 1, x: 0 }}
              exit={{ opacity: 0, x: direction * -24 }}
              transition={{ duration: 0.22 }}
            >
              {step === 0 ? (
                <div className="space-y-8">
                  <section>
                    <h2 className="mb-3 flex items-center gap-2 text-[13.5px] font-extrabold text-ink-900">
                      <MapPin className="h-4 w-4 text-brand-600" /> Your city
                    </h2>
                    <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3">
                      {CITIES.map((c) => {
                        const active = city === c;
                        return (
                          <button
                            key={c}
                            type="button"
                            onClick={() => setCity(c)}
                            aria-pressed={active}
                            className={cn(
                              'flex items-center justify-between gap-2 rounded-2xl border px-4 py-3.5 text-left text-[14px] font-bold transition',
                              active
                                ? 'border-brand-400 bg-brand-50 text-brand-900 shadow-soft ring-2 ring-brand-500/15'
                                : 'border-ink-900/[0.08] bg-white text-ink-700 hover:border-ink-900/20 hover:bg-cream-50',
                            )}
                          >
                            {c}
                            <span
                              className={cn(
                                'grid h-5 w-5 place-items-center rounded-full border transition',
                                active ? 'border-brand-500 bg-brand-500 text-white' : 'border-ink-200 text-transparent',
                              )}
                            >
                              <Check className="h-3 w-3" strokeWidth={3.5} />
                            </span>
                          </button>
                        );
                      })}
                    </div>
                  </section>

                  <section>
                    <h2 className="mb-3 flex items-center gap-2 text-[13.5px] font-extrabold text-ink-900">
                      <ChefHat className="h-4 w-4 text-brand-600" /> How do you eat?
                    </h2>
                    <div className="grid gap-2.5 sm:grid-cols-2">
                      {DIETS.map((d) => {
                        const active = diet === d.key;
                        return (
                          <button
                            key={d.key}
                            type="button"
                            onClick={() => setDiet(d.key)}
                            aria-pressed={active}
                            className={cn(
                              'flex items-start gap-3 rounded-2xl border p-4 text-left transition',
                              active
                                ? 'border-brand-400 bg-brand-50 shadow-soft ring-2 ring-brand-500/15'
                                : 'border-ink-900/[0.08] bg-white hover:border-ink-900/20 hover:bg-cream-50',
                            )}
                          >
                            <span className="text-[22px] leading-none" aria-hidden>
                              {d.emoji}
                            </span>
                            <span className="min-w-0 flex-1">
                              <span className={cn('flex items-center justify-between text-[14px] font-extrabold', active ? 'text-brand-900' : 'text-ink-900')}>
                                {d.label}
                                {active ? <Check className="h-4 w-4 text-brand-600" strokeWidth={3} /> : null}
                              </span>
                              <span className="mt-0.5 block text-[12px] leading-relaxed text-ink-500">{d.blurb}</span>
                            </span>
                          </button>
                        );
                      })}
                    </div>
                    <p className="mt-3 flex items-start gap-2 rounded-xl bg-sage-50 px-3 py-2.5 text-[12px] leading-relaxed text-sage-800">
                      <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                      <span>
                        Genie can never loosen this: even if you ask for something outside your diet, the backend refuses it and
                        explains why.
                      </span>
                    </p>
                  </section>
                </div>
              ) : null}

              {step === 1 ? (
                <div className="space-y-8">
                  <section>
                    <h2 className="mb-1 flex items-center gap-2 text-[13.5px] font-extrabold text-ink-900">
                      <ShieldCheck className="h-4 w-4 text-sage-600" /> Allergies &amp; intolerances
                    </h2>
                    <p className="mb-3 text-[12.5px] text-ink-500">Select everything you need to avoid. Leave empty if none.</p>
                    <div className="flex flex-wrap gap-2">
                      {ALLERGENS.map((a) => {
                        const active = allergens.includes(a.key);
                        return (
                          <button
                            key={a.key}
                            type="button"
                            onClick={() => setAllergens((cur) => toggle(cur, a.key))}
                            aria-pressed={active}
                            className={cn(
                              'inline-flex items-center gap-1.5 rounded-full border px-3.5 py-2 text-[13px] font-semibold transition',
                              active
                                ? 'border-berry-500/40 bg-berry-50 text-berry-700 shadow-soft'
                                : 'border-ink-900/[0.1] bg-white text-ink-600 hover:border-ink-900/25 hover:bg-cream-50',
                            )}
                          >
                            <span
                              className={cn(
                                'grid h-4 w-4 place-items-center rounded-full border transition',
                                active ? 'border-berry-500 bg-berry-500 text-white' : 'border-ink-200 text-transparent',
                              )}
                            >
                              <Check className="h-2.5 w-2.5" strokeWidth={3.5} />
                            </span>
                            {a.label}
                          </button>
                        );
                      })}
                    </div>
                    {allergens.length > 0 ? (
                      <p className="mt-3 text-[12px] leading-relaxed text-ink-500">
                        We&apos;ll hide any dish that contains <span className="font-semibold text-ink-700">{allergens.join(', ').replace(/_/g, ' ')}</span>{' '}
                        or whose allergen data isn&apos;t verified.
                      </p>
                    ) : null}
                  </section>

                  <section className="rounded-3xl border border-ink-900/[0.07] bg-white p-5 shadow-soft">
                    <div className="flex items-start justify-between gap-3">
                      <div>
                        <h2 className="text-[13.5px] font-extrabold text-ink-900">Spice preference</h2>
                        <p className="mt-0.5 text-[12.5px] text-ink-500">Used to rank recommendations. You can always ask for milder or spicier.</p>
                      </div>
                      <span className="shrink-0 rounded-full bg-brand-50 px-3 py-1 text-[12px] font-bold text-brand-800">
                        {SPICE_LABELS[spice]}
                      </span>
                    </div>
                    <input
                      type="range"
                      min={0}
                      max={5}
                      step={1}
                      value={spice}
                      onChange={(e) => setSpice(Number(e.target.value))}
                      className="mt-5 h-2 w-full cursor-pointer appearance-none rounded-full bg-gradient-to-r from-sage-300 via-amber-300 to-berry-500 accent-brand-500"
                      aria-label="Spice preference from no preference to fiery"
                    />
                    <div className="mt-2 flex justify-between text-[11px] font-semibold text-ink-400">
                      <span>No preference</span>
                      <span>Mild</span>
                      <span>Medium</span>
                      <span>Spicy</span>
                      <span>Fiery</span>
                    </div>
                  </section>
                </div>
              ) : null}

              {step === 2 ? (
                <div className="space-y-8">
                  <section className="rounded-3xl border border-ink-900/[0.07] bg-white p-5 shadow-soft">
                    <h2 className="flex items-center gap-2 text-[13.5px] font-extrabold text-ink-900">
                      <Wallet className="h-4 w-4 text-brand-600" /> Typical budget per order <span className="font-medium text-ink-400">(optional)</span>
                    </h2>
                    <p className="mt-1 text-[12.5px] leading-relaxed text-ink-500">
                      A gentle guide for suggestions. You can still set a hard cap on any cart later.
                    </p>
                    <div className="relative mt-4 max-w-xs">
                      <span className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-[14px] font-bold text-ink-400">₹</span>
                      <input
                        type="number"
                        inputMode="numeric"
                        min={1}
                        max={100000}
                        step={10}
                        className={cn('input pl-8', !budgetValid && 'border-berry-500 focus:border-berry-500 focus:ring-berry-500/20')}
                        placeholder="e.g. 400"
                        value={budget}
                        onChange={(e) => setBudget(e.target.value)}
                        aria-label="Typical budget in rupees"
                      />
                    </div>
                    {!budgetValid ? (
                      <p className="mt-1.5 text-[12px] font-medium text-berry-600">Enter a positive amount up to ₹1,00,000.</p>
                    ) : null}
                    <div className="mt-3 flex flex-wrap gap-2">
                      {[250, 400, 600, 1000].map((amt) => (
                        <button
                          key={amt}
                          type="button"
                          onClick={() => setBudget(String(amt))}
                          className={cn(
                            'rounded-full border px-3 py-1.5 text-[12px] font-semibold transition',
                            budget === String(amt)
                              ? 'border-brand-400 bg-brand-50 text-brand-800'
                              : 'border-ink-900/10 bg-cream-50 text-ink-600 hover:border-ink-900/25',
                          )}
                        >
                          ₹{amt}
                        </button>
                      ))}
                      {budget ? (
                        <button
                          type="button"
                          onClick={() => setBudget('')}
                          className="rounded-full px-2.5 py-1.5 text-[12px] font-semibold text-ink-400 transition hover:text-ink-700"
                        >
                          Clear
                        </button>
                      ) : null}
                    </div>
                  </section>

                  <section>
                    <h2 className="mb-1 flex items-center gap-2 text-[13.5px] font-extrabold text-ink-900">
                      <Heart className="h-4 w-4 text-berry-500" /> Favourite cuisines <span className="font-medium text-ink-400">(optional)</span>
                    </h2>
                    <p className="mb-3 text-[12.5px] text-ink-500">Pick a few and Genie will lean towards them when ranking.</p>
                    <div className="flex flex-wrap gap-2">
                      {CUISINES.map((c) => {
                        const active = cuisines.includes(c);
                        return (
                          <button
                            key={c}
                            type="button"
                            onClick={() => setCuisines((cur) => toggle(cur, c))}
                            aria-pressed={active}
                            className={cn(
                              'inline-flex items-center gap-1.5 rounded-full border px-3.5 py-2 text-[13px] font-semibold transition',
                              active
                                ? 'border-brand-400 bg-brand-50 text-brand-800 shadow-soft'
                                : 'border-ink-900/[0.1] bg-white text-ink-600 hover:border-ink-900/25 hover:bg-cream-50',
                            )}
                          >
                            {active ? <Check className="h-3.5 w-3.5" strokeWidth={3} /> : null}
                            {c}
                          </button>
                        );
                      })}
                    </div>
                  </section>

                  <div className="rounded-3xl border border-sage-200 bg-sage-50/70 p-4">
                    <p className="text-[12px] font-bold uppercase tracking-[0.12em] text-sage-700">Your safety profile</p>
                    <div className="mt-2.5 flex flex-wrap gap-2">
                      <span className="chip border border-sage-200 bg-white font-semibold text-sage-800">
                        {dietEmoji(diet)} {dietLabel(diet)}
                      </span>
                      <span className="chip border border-sage-200 bg-white font-semibold text-sage-800">
                        <MapPin className="h-3 w-3" /> {city}
                      </span>
                      <span className="chip border border-sage-200 bg-white font-semibold text-sage-800">
                        <ShieldCheck className="h-3 w-3" />{' '}
                        {allergens.length ? `Avoids ${allergens.map((a) => a.replace(/_/g, ' ')).join(', ')}` : 'No allergies listed'}
                      </span>
                      {spice > 0 ? (
                        <span className="chip border border-sage-200 bg-white font-semibold text-sage-800">Spice · {SPICE_LABELS[spice]}</span>
                      ) : null}
                      {budgetNumber && budgetValid ? (
                        <span className="chip border border-sage-200 bg-white font-semibold text-sage-800">Typical budget · ₹{Math.round(budgetNumber)}</span>
                      ) : null}
                    </div>
                  </div>
                </div>
              ) : null}
            </motion.div>
          </AnimatePresence>
        </div>

        {/* Footer nav */}
        <div className="mt-9 flex items-center justify-between gap-3">
          {step > 0 ? (
            <button type="button" onClick={goBack} className="btn-secondary btn-lg" disabled={saving}>
              <ArrowLeft className="h-4 w-4" /> Back
            </button>
          ) : (
            <span />
          )}
          {step < 2 ? (
            <button type="button" onClick={goNext} className="btn-primary btn-lg">
              Continue <ArrowRight className="h-4 w-4" />
            </button>
          ) : (
            <button type="button" onClick={() => void finish()} disabled={saving || !budgetValid} className="btn-primary btn-lg">
              {saving ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" /> Saving your profile…
                </>
              ) : (
                <>
                  Start chatting with Genie <ArrowRight className="h-4 w-4" />
                </>
              )}
            </button>
          )}
        </div>
      </main>
    </div>
  );
}
