'use client';

import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import {
  BadgeCheck,
  Check,
  Heart,
  Loader2,
  LogOut,
  Mail,
  MapPin,
  Pencil,
  Plus,
  Save,
  ShieldCheck,
  Sparkles,
  Star,
  Trash2,
  TriangleAlert,
  UserRound,
  Wallet,
  X,
} from 'lucide-react';
import { PageHeader, PageScroll } from '@/components/AppShell';
import { useAuth } from '@/components/AuthProvider';
import { useToast } from '@/components/ToastProvider';
import { ApiError, apiFetch, errorMessage } from '@/lib/api';
import { ALLERGENS, CITIES, CITY_CENTERS, CUISINES, DIETS, SPICE_LABELS, cn, dietEmoji, dietLabel } from '@/lib/format';
import type { Address, Diet, User } from '@/lib/types';

function toggle<T>(list: T[], value: T): T[] {
  return list.includes(value) ? list.filter((x) => x !== value) : [...list, value];
}

function sameSet(a: string[], b: string[]): boolean {
  if (a.length !== b.length) return false;
  const sa = [...a].sort();
  const sb = [...b].sort();
  return sa.every((v, i) => v === sb[i]);
}

export default function ProfilePage() {
  const { user, ready, logout, updateUser, refreshUser } = useAuth();
  const toast = useToast();
  const router = useRouter();

  // ---- Profile form state ----
  const [name, setName] = useState('');
  const [city, setCity] = useState<string>('Bengaluru');
  const [diet, setDiet] = useState<Diet>('nonveg');
  const [allergens, setAllergens] = useState<string[]>([]);
  const [budget, setBudget] = useState('');
  const [spice, setSpice] = useState(0);
  const [cuisines, setCuisines] = useState<string[]>([]);
  const [hydratedFor, setHydratedFor] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const resetForm = useCallback((u: User) => {
    const p = u.profile;
    setName(u.name || '');
    setCity(p?.city || 'Bengaluru');
    setDiet((p?.diet as Diet) || 'nonveg');
    setAllergens(p?.allergens ?? []);
    setBudget(p?.budget ? String(Math.round(p.budget)) : '');
    setSpice(p?.spice_preference ?? 0);
    setCuisines(p?.favourite_cuisines ?? []);
    setFormError(null);
  }, []);

  useEffect(() => {
    if (ready && !user) router.replace('/login?next=%2Fprofile');
  }, [ready, user, router]);

  useEffect(() => {
    if (user && hydratedFor !== user.id) {
      resetForm(user);
      setHydratedFor(user.id);
    }
  }, [user, hydratedFor, resetForm]);

  const budgetNumber = useMemo(() => {
    const t = budget.trim();
    if (!t) return null;
    const n = Number(t);
    return Number.isFinite(n) ? n : NaN;
  }, [budget]);
  const budgetValid = budgetNumber === null || (budgetNumber > 0 && budgetNumber <= 100000);

  const dirty = useMemo(() => {
    if (!user) return false;
    const p = user.profile;
    if (name.trim() !== (user.name || '')) return true;
    if (city !== (p?.city || 'Bengaluru')) return true;
    if (diet !== ((p?.diet as Diet) || 'nonveg')) return true;
    if (!sameSet(allergens, p?.allergens ?? [])) return true;
    if ((budgetNumber ?? null) !== (p?.budget ? Math.round(p.budget) : null)) return true;
    if (spice !== (p?.spice_preference ?? 0)) return true;
    if (!sameSet(cuisines, p?.favourite_cuisines ?? [])) return true;
    return false;
  }, [user, name, city, diet, allergens, budgetNumber, spice, cuisines]);

  const saveProfile = async () => {
    if (!user || saving) return;
    setFormError(null);
    if (!name.trim()) {
      setFormError('Your name cannot be empty.');
      return;
    }
    if (!budgetValid) {
      setFormError('Budget should be a positive amount up to ₹1,00,000, or left blank.');
      return;
    }
    setSaving(true);
    const prevCity = user.profile?.city;
    try {
      const body: Record<string, unknown> = {
        name: name.trim(),
        city,
        diet,
        allergens,
        spice_preference: spice,
        favourite_cuisines: cuisines,
      };
      if (budgetNumber !== null) body.budget = budgetNumber;
      else if (user.profile?.budget) body.clear_budget = true;

      await apiFetch<User>('/api/users/me', { method: 'PATCH', body });

      let movedAddress = false;
      if (prevCity !== city) {
        const center = CITY_CENTERS[city];
        const defaultAddr = user.addresses.find((a) => a.is_default) ?? user.addresses[0];
        if (defaultAddr && defaultAddr.city !== city) {
          await apiFetch<Address>(`/api/users/me/addresses/${encodeURIComponent(defaultAddr.id)}`, {
            method: 'PATCH',
            body: { city, area: city, line1: `Central ${city}`, lat: center?.lat, lng: center?.lng, is_default: true },
          });
          movedAddress = true;
        } else if (!defaultAddr) {
          await apiFetch<Address>('/api/users/me/addresses', {
            method: 'POST',
            body: { label: 'Home', city, area: city, line1: `Central ${city}`, is_default: true },
          });
          movedAddress = true;
        }
      }

      const fresh = await refreshUser();
      if (fresh) {
        updateUser(fresh);
        resetForm(fresh);
      }
      toast.push({
        kind: 'success',
        message: movedAddress
          ? `Profile saved. Your default address moved to central ${city} — edit it below for exact ETAs.`
          : 'Profile saved. Genie will use these preferences right away.',
        duration: 6000,
      });
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        router.replace('/login?next=%2Fprofile');
        return;
      }
      setFormError(errorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  const discard = () => {
    if (user) resetForm(user);
  };

  // ---- Address state ----
  const [addrEditingId, setAddrEditingId] = useState<string | null>(null);
  const [addrFormOpen, setAddrFormOpen] = useState(false);
  const [addrLabel, setAddrLabel] = useState('Home');
  const [addrLine1, setAddrLine1] = useState('');
  const [addrArea, setAddrArea] = useState('');
  const [addrCity, setAddrCity] = useState<string>('Bengaluru');
  const [addrDefault, setAddrDefault] = useState(false);
  const [addrSaving, setAddrSaving] = useState(false);
  const [addrError, setAddrError] = useState<string | null>(null);
  const [pendingDeleteId, setPendingDeleteId] = useState<string | null>(null);
  const [addrBusyId, setAddrBusyId] = useState<string | null>(null);

  const openAddAddress = () => {
    setAddrEditingId(null);
    setAddrLabel('Home');
    setAddrLine1('');
    setAddrArea('');
    setAddrCity(user?.profile?.city || 'Bengaluru');
    setAddrDefault(false);
    setAddrError(null);
    setAddrFormOpen(true);
  };

  const openEditAddress = (a: Address) => {
    setAddrEditingId(a.id);
    setAddrLabel(a.label || 'Home');
    setAddrLine1(a.line1 || '');
    setAddrArea(a.area || '');
    setAddrCity(a.city || 'Bengaluru');
    setAddrDefault(Boolean(a.is_default));
    setAddrError(null);
    setPendingDeleteId(null);
    setAddrFormOpen(true);
  };

  const closeAddressForm = () => {
    setAddrFormOpen(false);
    setAddrEditingId(null);
    setAddrError(null);
  };

  const submitAddress = async (e: FormEvent) => {
    e.preventDefault();
    if (addrSaving || !user) return;
    setAddrError(null);
    if (addrLabel.trim().length === 0) {
      setAddrError('Give this address a short label, like Home or Work.');
      return;
    }
    if (addrLine1.trim().length < 3) {
      setAddrError('Please enter a full street address (at least 3 characters).');
      return;
    }
    setAddrSaving(true);
    try {
      if (addrEditingId) {
        const original = user.addresses.find((a) => a.id === addrEditingId);
        const body: Record<string, unknown> = {
          label: addrLabel.trim(),
          line1: addrLine1.trim(),
          area: addrArea.trim(),
          city: addrCity,
          is_default: addrDefault,
        };
        // Re-centre coordinates when the city changes (the form does not ask for lat/lng).
        if (original && original.city !== addrCity) {
          const center = CITY_CENTERS[addrCity];
          if (center) {
            body.lat = center.lat;
            body.lng = center.lng;
          }
        }
        await apiFetch<Address>(`/api/users/me/addresses/${encodeURIComponent(addrEditingId)}`, { method: 'PATCH', body });
        toast.push({ kind: 'success', message: 'Address updated.' });
      } else {
        await apiFetch<Address>('/api/users/me/addresses', {
          method: 'POST',
          body: {
            label: addrLabel.trim(),
            line1: addrLine1.trim(),
            area: addrArea.trim(),
            city: addrCity,
            is_default: addrDefault,
          },
        });
        toast.push({ kind: 'success', message: 'Address added.' });
      }
      const fresh = await refreshUser();
      if (fresh) updateUser(fresh);
      closeAddressForm();
    } catch (err) {
      setAddrError(errorMessage(err));
    } finally {
      setAddrSaving(false);
    }
  };

  const makeDefault = async (a: Address) => {
    if (addrBusyId) return;
    setAddrBusyId(a.id);
    try {
      await apiFetch<Address>(`/api/users/me/addresses/${encodeURIComponent(a.id)}`, {
        method: 'PATCH',
        body: { is_default: true },
      });
      const fresh = await refreshUser();
      if (fresh) updateUser(fresh);
      toast.push({ kind: 'success', message: `${a.label || 'Address'} is now your default delivery address.` });
    } catch (err) {
      toast.push({ kind: 'error', message: errorMessage(err) });
    } finally {
      setAddrBusyId(null);
    }
  };

  const removeAddress = async (a: Address) => {
    if (addrBusyId) return;
    setAddrBusyId(a.id);
    try {
      await apiFetch<{ ok: boolean }>(`/api/users/me/addresses/${encodeURIComponent(a.id)}`, { method: 'DELETE' });
      const fresh = await refreshUser();
      if (fresh) updateUser(fresh);
      setPendingDeleteId(null);
      toast.push({ kind: 'info', message: 'Address removed.' });
    } catch (err) {
      toast.push({ kind: 'error', message: errorMessage(err) });
    } finally {
      setAddrBusyId(null);
    }
  };

  const signOut = () => {
    logout();
    router.replace('/login');
  };

  if (!ready || !user || hydratedFor !== user.id) {
    return (
      <div className="grid h-full place-items-center">
        <div className="flex items-center gap-2 text-sm font-medium text-ink-500">
          <Loader2 className="h-4 w-4 animate-spin text-brand-500" /> Loading your profile…
        </div>
      </div>
    );
  }

  const profile = user.profile;
  const addresses = user.addresses ?? [];

  return (
    <PageScroll>
      <PageHeader
        title="Profile"
        subtitle="Your diet, allergies, city and addresses. The backend enforces these on every search, cart change and order — for the app and for MCP clients alike."
        actions={
          <>
            {dirty ? (
              <button type="button" onClick={discard} disabled={saving} className="btn-ghost btn-sm">
                Discard
              </button>
            ) : null}
            <button type="button" onClick={() => void saveProfile()} disabled={!dirty || saving || !budgetValid} className="btn-primary btn-sm">
              {saving ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Save className="h-3.5 w-3.5" />}
              {saving ? 'Saving…' : dirty ? 'Save changes' : 'Saved'}
            </button>
          </>
        }
      />

      {formError ? (
        <div role="alert" className="mb-5 flex items-start gap-2.5 rounded-2xl border border-berry-200 bg-berry-50 px-4 py-3 text-[13px] font-medium text-berry-700">
          <TriangleAlert className="mt-0.5 h-4 w-4 shrink-0" />
          <span>{formError}</span>
        </div>
      ) : null}

      <div className="grid gap-5 lg:grid-cols-[minmax(0,1.35fr)_minmax(0,0.8fr)]">
        {/* LEFT */}
        <div className="space-y-5">
          {/* Account */}
          <section className="card p-5 sm:p-6">
            <div className="flex items-center gap-2.5">
              <span className="grid h-9 w-9 place-items-center rounded-xl bg-cream-100 text-ink-700">
                <UserRound className="h-4 w-4" />
              </span>
              <div>
                <h2 className="text-[16px] font-extrabold tracking-[-0.01em] text-ink-950">Account</h2>
                <p className="text-[12px] text-ink-500">How Genie greets you and where receipts would go.</p>
              </div>
            </div>
            <div className="mt-5 grid gap-4 sm:grid-cols-2">
              <div>
                <label htmlFor="profile-name" className="label">
                  Name
                </label>
                <input
                  id="profile-name"
                  type="text"
                  className="input"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  maxLength={80}
                  autoComplete="name"
                />
              </div>
              <div>
                <label htmlFor="profile-email" className="label">
                  Email
                </label>
                <div className="relative">
                  <Mail className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-400" />
                  <input id="profile-email" type="email" className="input cursor-not-allowed bg-cream-50 pl-10 text-ink-500" value={user.email} readOnly disabled />
                </div>
                <p className="mt-1.5 text-[11.5px] text-ink-400">Your sign-in email can&apos;t be changed here.</p>
              </div>
            </div>
          </section>

          {/* Preferences */}
          <section className="card p-5 sm:p-6">
            <div className="flex items-center gap-2.5">
              <span className="grid h-9 w-9 place-items-center rounded-xl bg-sage-50 text-sage-700">
                <ShieldCheck className="h-4 w-4" />
              </span>
              <div>
                <h2 className="text-[16px] font-extrabold tracking-[-0.01em] text-ink-950">Diet, allergies &amp; taste</h2>
                <p className="text-[12px] text-ink-500">Changes take effect the moment you save — existing carts are re-checked too.</p>
              </div>
            </div>

            <div className="mt-5 space-y-6">
              <div>
                <label htmlFor="profile-city" className="label">
                  Delivery city
                </label>
                <div className="max-w-xs">
                  <select id="profile-city" className="input" value={city} onChange={(e) => setCity(e.target.value)}>
                    {CITIES.map((c) => (
                      <option key={c} value={c}>
                        {c}
                      </option>
                    ))}
                  </select>
                </div>
                {city !== profile?.city ? (
                  <p className="mt-1.5 flex items-start gap-1.5 text-[11.5px] font-medium text-amber-700">
                    <MapPin className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                    When you save, your default address also moves to central {city}. Edit it below for precise ETAs.
                  </p>
                ) : null}
              </div>

              <div>
                <span className="label">Diet</span>
                <div className="grid gap-2 sm:grid-cols-2">
                  {DIETS.map((d) => {
                    const active = diet === d.key;
                    return (
                      <button
                        key={d.key}
                        type="button"
                        onClick={() => setDiet(d.key)}
                        aria-pressed={active}
                        className={cn(
                          'flex items-start gap-2.5 rounded-2xl border p-3 text-left transition',
                          active
                            ? 'border-brand-400 bg-brand-50 ring-2 ring-brand-500/15'
                            : 'border-ink-900/[0.08] bg-white hover:border-ink-900/20 hover:bg-cream-50',
                        )}
                      >
                        <span className="text-[18px] leading-none" aria-hidden>
                          {d.emoji}
                        </span>
                        <span className="min-w-0 flex-1">
                          <span className={cn('flex items-center justify-between text-[13.5px] font-extrabold', active ? 'text-brand-900' : 'text-ink-900')}>
                            {d.label}
                            {active ? <Check className="h-3.5 w-3.5 text-brand-600" strokeWidth={3} /> : null}
                          </span>
                          <span className="mt-0.5 block text-[11.5px] leading-snug text-ink-500">{d.blurb}</span>
                        </span>
                      </button>
                    );
                  })}
                </div>
              </div>

              <div>
                <span className="label">Allergies &amp; intolerances</span>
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
                          'inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-[12.5px] font-semibold transition',
                          active
                            ? 'border-berry-500/40 bg-berry-50 text-berry-700'
                            : 'border-ink-900/[0.1] bg-white text-ink-600 hover:border-ink-900/25 hover:bg-cream-50',
                        )}
                      >
                        {active ? <Check className="h-3 w-3" strokeWidth={3} /> : null}
                        {a.label}
                      </button>
                    );
                  })}
                </div>
                <p className="mt-2 text-[11.5px] leading-relaxed text-ink-400">
                  Dishes containing these allergens — or missing verified allergen data — are hidden from you everywhere.
                </p>
              </div>

              <div className="grid gap-6 sm:grid-cols-2">
                <div>
                  <label htmlFor="profile-budget" className="label">
                    Typical budget per order
                  </label>
                  <div className="relative">
                    <span className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-[14px] font-bold text-ink-400">₹</span>
                    <input
                      id="profile-budget"
                      type="number"
                      inputMode="numeric"
                      min={1}
                      max={100000}
                      step={10}
                      className={cn('input pl-8', !budgetValid && 'border-berry-500')}
                      placeholder="No preference"
                      value={budget}
                      onChange={(e) => setBudget(e.target.value)}
                    />
                  </div>
                  {!budgetValid ? (
                    <p className="mt-1.5 text-[11.5px] font-medium text-berry-600">Enter an amount between ₹1 and ₹1,00,000, or leave blank.</p>
                  ) : (
                    <p className="mt-1.5 flex items-start gap-1.5 text-[11.5px] leading-relaxed text-ink-400">
                      <Wallet className="mt-0.5 h-3 w-3 shrink-0" /> A hint for suggestions — set a hard cap on any cart separately.
                    </p>
                  )}
                </div>

                <div>
                  <div className="mb-1.5 flex items-center justify-between gap-2">
                    <span className="label mb-0">Spice preference</span>
                    <span className="rounded-full bg-brand-50 px-2.5 py-0.5 text-[11.5px] font-bold text-brand-800">{SPICE_LABELS[spice]}</span>
                  </div>
                  <input
                    type="range"
                    min={0}
                    max={5}
                    step={1}
                    value={spice}
                    onChange={(e) => setSpice(Number(e.target.value))}
                    className="h-2 w-full cursor-pointer appearance-none rounded-full bg-gradient-to-r from-sage-300 via-amber-300 to-berry-500 accent-brand-500"
                    aria-label="Spice preference"
                  />
                  <div className="mt-1.5 flex justify-between text-[10.5px] font-semibold text-ink-400">
                    <span>None</span>
                    <span>Mild</span>
                    <span>Medium</span>
                    <span>Spicy</span>
                    <span>Fiery</span>
                  </div>
                </div>
              </div>

              <div>
                <span className="label">Favourite cuisines</span>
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
                          'inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-[12.5px] font-semibold transition',
                          active
                            ? 'border-brand-400 bg-brand-50 text-brand-800'
                            : 'border-ink-900/[0.1] bg-white text-ink-600 hover:border-ink-900/25 hover:bg-cream-50',
                        )}
                      >
                        {active ? <Check className="h-3 w-3" strokeWidth={3} /> : <Heart className="h-3 w-3 opacity-50" />}
                        {c}
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-ink-900/[0.06] pt-5">
                <p className="text-[12px] text-ink-400">
                  {dirty ? 'You have unsaved changes.' : 'Everything here is up to date.'}
                </p>
                <div className="flex items-center gap-2">
                  {dirty ? (
                    <button type="button" onClick={discard} disabled={saving} className="btn-ghost btn-sm">
                      Discard
                    </button>
                  ) : null}
                  <button type="button" onClick={() => void saveProfile()} disabled={!dirty || saving || !budgetValid} className="btn-primary btn-sm">
                    {saving ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Save className="h-3.5 w-3.5" />}
                    {saving ? 'Saving…' : 'Save changes'}
                  </button>
                </div>
              </div>
            </div>
          </section>

          {/* Addresses */}
          <section className="card p-5 sm:p-6">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="flex items-center gap-2.5">
                <span className="grid h-9 w-9 place-items-center rounded-xl bg-brand-50 text-brand-700">
                  <MapPin className="h-4 w-4" />
                </span>
                <div>
                  <h2 className="text-[16px] font-extrabold tracking-[-0.01em] text-ink-950">Delivery addresses</h2>
                  <p className="text-[12px] text-ink-500">The default address is used for previews, ETAs and new orders.</p>
                </div>
              </div>
              {!addrFormOpen ? (
                <button type="button" onClick={openAddAddress} className="btn-soft btn-sm">
                  <Plus className="h-3.5 w-3.5" /> Add address
                </button>
              ) : null}
            </div>

            <ul className="mt-5 space-y-3">
              {addresses.map((a) => {
                const busy = addrBusyId === a.id;
                const confirmingDelete = pendingDeleteId === a.id;
                return (
                  <li
                    key={a.id}
                    className={cn(
                      'rounded-2xl border p-4 transition',
                      a.is_default ? 'border-sage-200 bg-sage-50/60' : 'border-ink-900/[0.08] bg-white',
                    )}
                  >
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <p className="text-[14px] font-extrabold text-ink-950">{a.label}</p>
                          {a.is_default ? (
                            <span className="inline-flex items-center gap-1 rounded-full border border-sage-200 bg-white px-2 py-0.5 text-[10.5px] font-bold text-sage-700">
                              <BadgeCheck className="h-3 w-3" /> Default
                            </span>
                          ) : null}
                        </div>
                        <p className="mt-1 text-[13px] leading-relaxed text-ink-700">{a.line1}</p>
                        <p className="text-[12.5px] text-ink-500">
                          {[a.area, a.city].filter(Boolean).join(', ')}
                        </p>
                      </div>
                      <div className="flex flex-wrap items-center gap-1.5">
                        {!a.is_default ? (
                          <button type="button" onClick={() => void makeDefault(a)} disabled={busy} className="btn-secondary btn-sm">
                            {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Star className="h-3.5 w-3.5" />}
                            Set default
                          </button>
                        ) : null}
                        <button type="button" onClick={() => openEditAddress(a)} className="btn-ghost btn-sm" disabled={busy}>
                          <Pencil className="h-3.5 w-3.5" /> Edit
                        </button>
                        {addresses.length > 1 ? (
                          <button
                            type="button"
                            onClick={() => setPendingDeleteId(confirmingDelete ? null : a.id)}
                            className="btn-ghost btn-sm text-berry-600 hover:bg-berry-50 hover:text-berry-700"
                            disabled={busy}
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        ) : null}
                      </div>
                    </div>
                    {confirmingDelete ? (
                      <div className="mt-3 flex flex-wrap items-center gap-2 rounded-xl border border-berry-200 bg-berry-50 px-3 py-2.5">
                        <p className="min-w-0 flex-1 text-[12.5px] font-semibold text-berry-700">Remove “{a.label}” from your addresses?</p>
                        <button type="button" onClick={() => void removeAddress(a)} disabled={busy} className="btn-danger btn-sm">
                          {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : null} Remove
                        </button>
                        <button type="button" onClick={() => setPendingDeleteId(null)} disabled={busy} className="btn-secondary btn-sm">
                          Keep
                        </button>
                      </div>
                    ) : null}
                  </li>
                );
              })}
              {addresses.length <= 1 ? (
                <li className="text-[11.5px] text-ink-400">You need at least one address, so the last one can&apos;t be removed.</li>
              ) : null}
            </ul>

            {addrFormOpen ? (
              <form onSubmit={submitAddress} className="mt-5 rounded-2xl border border-brand-200 bg-brand-50/40 p-4 sm:p-5">
                <div className="flex items-center justify-between gap-2">
                  <h3 className="text-[14px] font-extrabold text-ink-950">{addrEditingId ? 'Edit address' : 'New address'}</h3>
                  <button type="button" onClick={closeAddressForm} className="rounded-lg p-1.5 text-ink-400 transition hover:bg-white hover:text-ink-800" aria-label="Close address form">
                    <X className="h-4 w-4" />
                  </button>
                </div>

                {addrError ? (
                  <p role="alert" className="mt-3 flex items-start gap-2 rounded-xl border border-berry-200 bg-berry-50 px-3 py-2 text-[12.5px] font-medium text-berry-700">
                    <TriangleAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" /> {addrError}
                  </p>
                ) : null}

                <div className="mt-4 grid gap-3.5 sm:grid-cols-2">
                  <div>
                    <label htmlFor="addr-label" className="label">
                      Label
                    </label>
                    <input
                      id="addr-label"
                      type="text"
                      className="input"
                      value={addrLabel}
                      onChange={(e) => setAddrLabel(e.target.value)}
                      placeholder="Home, Work…"
                      maxLength={40}
                      required
                    />
                  </div>
                  <div>
                    <label htmlFor="addr-city" className="label">
                      City
                    </label>
                    <select id="addr-city" className="input" value={addrCity} onChange={(e) => setAddrCity(e.target.value)}>
                      {CITIES.map((c) => (
                        <option key={c} value={c}>
                          {c}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="sm:col-span-2">
                    <label htmlFor="addr-line1" className="label">
                      Street address
                    </label>
                    <input
                      id="addr-line1"
                      type="text"
                      className="input"
                      value={addrLine1}
                      onChange={(e) => setAddrLine1(e.target.value)}
                      placeholder="Flat / house no., building, street"
                      maxLength={200}
                      required
                    />
                  </div>
                  <div className="sm:col-span-2">
                    <label htmlFor="addr-area" className="label">
                      Area / landmark <span className="font-medium normal-case tracking-normal text-ink-400">(optional)</span>
                    </label>
                    <input
                      id="addr-area"
                      type="text"
                      className="input"
                      value={addrArea}
                      onChange={(e) => setAddrArea(e.target.value)}
                      placeholder="e.g. Indiranagar, near the metro station"
                      maxLength={120}
                    />
                  </div>
                </div>

                <label className="mt-4 flex cursor-pointer select-none items-center gap-2.5 text-[13px] font-semibold text-ink-700">
                  <input
                    type="checkbox"
                    checked={addrDefault}
                    onChange={(e) => setAddrDefault(e.target.checked)}
                    className="h-4 w-4 rounded border-ink-300 accent-brand-500"
                  />
                  Use as my default delivery address
                </label>
                <p className="mt-1.5 text-[11.5px] text-ink-400">
                  Without exact map coordinates we place this address at the city centre, so ETAs are estimates.
                </p>

                <div className="mt-4 flex flex-wrap gap-2">
                  <button type="submit" disabled={addrSaving} className="btn-primary btn-sm">
                    {addrSaving ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Save className="h-3.5 w-3.5" />}
                    {addrSaving ? 'Saving…' : addrEditingId ? 'Save address' : 'Add address'}
                  </button>
                  <button type="button" onClick={closeAddressForm} disabled={addrSaving} className="btn-secondary btn-sm">
                    Cancel
                  </button>
                </div>
              </form>
            ) : null}
          </section>
        </div>

        {/* RIGHT */}
        <div className="space-y-5">
          <section className="overflow-hidden rounded-3xl bg-ink-950 p-6 text-cream-50 shadow-lift">
            <span className="inline-flex items-center gap-1.5 rounded-full border border-white/15 bg-white/[0.07] px-2.5 py-1 text-[10.5px] font-bold uppercase tracking-[0.14em] text-brand-200">
              <Sparkles className="h-3 w-3" /> Safety summary
            </span>
            <p className="mt-4 text-[19px] font-extrabold leading-snug tracking-[-0.02em]">
              Hi {user.name.split(' ')[0] || 'there'}, here&apos;s what Genie enforces for you.
            </p>
            <ul className="mt-5 space-y-3 text-[13px]">
              <li className="flex items-start gap-2.5">
                <span className="mt-0.5 grid h-5 w-5 shrink-0 place-items-center rounded-md bg-white/10 text-brand-300">
                  <ShieldCheck className="h-3.5 w-3.5" />
                </span>
                <span>
                  <span className="font-bold">{dietLabel(diet)}</span>
                  <span className="text-cream-300/70"> — {DIETS.find((d) => d.key === diet)?.blurb}</span>
                </span>
              </li>
              <li className="flex items-start gap-2.5">
                <span className="mt-0.5 grid h-5 w-5 shrink-0 place-items-center rounded-md bg-white/10 text-brand-300">
                  <TriangleAlert className="h-3.5 w-3.5" />
                </span>
                <span>
                  {allergens.length ? (
                    <>
                      <span className="font-bold">Avoiding {allergens.map((a) => a.replace(/_/g, ' ')).join(', ')}</span>
                      <span className="text-cream-300/70"> — plus any dish with unverified allergen data.</span>
                    </>
                  ) : (
                    <>
                      <span className="font-bold">No allergies listed</span>
                      <span className="text-cream-300/70"> — add any you have so dishes with missing allergen data are hidden too.</span>
                    </>
                  )}
                </span>
              </li>
              <li className="flex items-start gap-2.5">
                <span className="mt-0.5 grid h-5 w-5 shrink-0 place-items-center rounded-md bg-white/10 text-brand-300">
                  <MapPin className="h-3.5 w-3.5" />
                </span>
                <span>
                  <span className="font-bold">Delivering in {city}</span>
                  <span className="text-cream-300/70"> — {addresses.length} saved {addresses.length === 1 ? 'address' : 'addresses'}.</span>
                </span>
              </li>
              <li className="flex items-start gap-2.5">
                <span className="mt-0.5 grid h-5 w-5 shrink-0 place-items-center rounded-md bg-white/10 text-brand-300">
                  <Wallet className="h-3.5 w-3.5" />
                </span>
                <span>
                  <span className="font-bold">{budgetNumber && budgetValid ? `Typical budget ₹${Math.round(budgetNumber)}` : 'No typical budget set'}</span>
                  <span className="text-cream-300/70"> — a guide only; hard caps are set per cart.</span>
                </span>
              </li>
            </ul>
            <Link
              href="/onboarding"
              className="mt-6 inline-flex items-center gap-1.5 rounded-xl border border-white/15 bg-white/[0.07] px-3 py-2 text-[12.5px] font-bold text-cream-50 transition hover:bg-white/[0.14]"
            >
              <Sparkles className="h-3.5 w-3.5 text-brand-300" /> Re-run the setup guide
            </Link>
          </section>

          <section className="card p-5 sm:p-6">
            <h2 className="text-[15px] font-extrabold tracking-[-0.01em] text-ink-950">Account details</h2>
            <dl className="mt-3 space-y-2 text-[12.5px]">
              <div className="flex items-center justify-between gap-3">
                <dt className="text-ink-400">Email</dt>
                <dd className="truncate font-semibold text-ink-700">{user.email}</dd>
              </div>
              <div className="flex items-center justify-between gap-3">
                <dt className="text-ink-400">Account type</dt>
                <dd className="font-semibold text-ink-700">{user.is_eval ? 'Evaluation user' : 'Customer'}</dd>
              </div>
              {user.created_at ? (
                <div className="flex items-center justify-between gap-3">
                  <dt className="text-ink-400">Member since</dt>
                  <dd className="font-semibold text-ink-700">
                    {new Date(user.created_at).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })}
                  </dd>
                </div>
              ) : null}
            </dl>
            <button type="button" onClick={signOut} className="btn-danger btn-sm mt-5 w-full">
              <LogOut className="h-3.5 w-3.5" /> Sign out
            </button>
          </section>
        </div>
      </div>
    </PageScroll>
  );
}
