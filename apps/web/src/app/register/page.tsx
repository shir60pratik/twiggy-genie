'use client';

import { useEffect, useState, type FormEvent } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { ArrowRight, Check, Eye, EyeOff, Loader2, LockKeyhole, Mail, TriangleAlert, UserRound } from 'lucide-react';
import { AuthShell } from '@/components/AuthShell';
import { useAuth } from '@/components/AuthProvider';
import { errorMessage } from '@/lib/api';
import { CITIES } from '@/lib/format';

export default function RegisterPage() {
  const { register, user, ready } = useAuth();
  const router = useRouter();

  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [city, setCity] = useState<string>('Bengaluru');
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [touched, setTouched] = useState(false);

  useEffect(() => {
    // While a registration request is in flight (or just succeeded) we navigate to onboarding ourselves.
    if (ready && user && !submitting) router.replace('/chat');
  }, [ready, user, submitting, router]);

  const hasLetter = /[A-Za-z]/.test(password);
  const hasNumber = /\d/.test(password);
  const longEnough = password.length >= 8;
  const matches = password.length > 0 && password === confirm;
  const passwordOk = hasLetter && hasNumber && longEnough;

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (submitting) return;
    setError(null);
    setTouched(true);
    if (!name.trim()) {
      setError('Tell us what to call you.');
      return;
    }
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) {
      setError('Enter a valid email address.');
      return;
    }
    if (!passwordOk) {
      setError('Your password needs at least 8 characters, including a letter and a number.');
      return;
    }
    if (!matches) {
      setError('The two passwords don’t match yet.');
      return;
    }
    setSubmitting(true);
    try {
      await register({ name: name.trim(), email: email.trim(), password, city });
      router.replace('/onboarding');
    } catch (err) {
      setError(errorMessage(err));
      setSubmitting(false);
    }
  };

  return (
    <AuthShell
      title="Create your account"
      subtitle="One minute to set up. Next you’ll pick your diet, allergies and city so Genie only ever shows you food that’s safe for you."
      footer={
        <>
          Already have an account?{' '}
          <Link href="/login" className="font-bold text-brand-700 underline-offset-2 hover:underline">
            Sign in
          </Link>
        </>
      }
    >
      <form onSubmit={onSubmit} className="space-y-4" noValidate>
        {error ? (
          <div role="alert" className="flex items-start gap-2.5 rounded-2xl border border-berry-200 bg-berry-50 px-3.5 py-3 text-[13px] font-medium text-berry-700">
            <TriangleAlert className="mt-0.5 h-4 w-4 shrink-0" />
            <span>{error}</span>
          </div>
        ) : null}

        <div>
          <label htmlFor="reg-name" className="label">
            Your name
          </label>
          <div className="relative">
            <UserRound className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-400" />
            <input
              id="reg-name"
              type="text"
              autoComplete="name"
              className="input pl-10"
              placeholder="e.g. Ananya Sharma"
              value={name}
              onChange={(e) => setName(e.target.value)}
              maxLength={80}
              required
            />
          </div>
        </div>

        <div>
          <label htmlFor="reg-email" className="label">
            Email address
          </label>
          <div className="relative">
            <Mail className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-400" />
            <input
              id="reg-email"
              type="email"
              autoComplete="email"
              inputMode="email"
              className="input pl-10"
              placeholder="you@example.com"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
            />
          </div>
        </div>

        <div>
          <label htmlFor="reg-city" className="label">
            Delivery city
          </label>
          <select id="reg-city" className="input" value={city} onChange={(e) => setCity(e.target.value)}>
            {CITIES.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
          <p className="mt-1.5 text-[11.5px] text-ink-400">We currently deliver in these six cities. You can change this later.</p>
        </div>

        <div>
          <label htmlFor="reg-password" className="label">
            Password
          </label>
          <div className="relative">
            <LockKeyhole className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-400" />
            <input
              id="reg-password"
              type={showPassword ? 'text' : 'password'}
              autoComplete="new-password"
              className="input px-10"
              placeholder="At least 8 characters"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
            <button
              type="button"
              onClick={() => setShowPassword((s) => !s)}
              className="absolute right-2.5 top-1/2 grid h-8 w-8 -translate-y-1/2 place-items-center rounded-lg text-ink-400 transition hover:bg-cream-100 hover:text-ink-700"
              aria-label={showPassword ? 'Hide password' : 'Show password'}
            >
              {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
            </button>
          </div>
          <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1">
            {[
              { ok: longEnough, label: '8+ characters' },
              { ok: hasLetter, label: 'A letter' },
              { ok: hasNumber, label: 'A number' },
            ].map((r) => (
              <span
                key={r.label}
                className={`inline-flex items-center gap-1 text-[11.5px] font-semibold transition ${r.ok ? 'text-sage-700' : 'text-ink-400'}`}
              >
                <span
                  className={`grid h-3.5 w-3.5 place-items-center rounded-full transition ${r.ok ? 'bg-sage-100 text-sage-700' : 'bg-ink-100 text-ink-300'}`}
                >
                  <Check className="h-2.5 w-2.5" strokeWidth={3.5} />
                </span>
                {r.label}
              </span>
            ))}
          </div>
        </div>

        <div>
          <label htmlFor="reg-confirm" className="label">
            Confirm password
          </label>
          <div className="relative">
            <LockKeyhole className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-400" />
            <input
              id="reg-confirm"
              type={showPassword ? 'text' : 'password'}
              autoComplete="new-password"
              className="input pl-10"
              placeholder="Type it once more"
              value={confirm}
              onChange={(e) => setConfirm(e.target.value)}
              required
            />
          </div>
          {touched && confirm.length > 0 && !matches ? (
            <p className="mt-1.5 text-[11.5px] font-medium text-berry-600">Passwords don’t match yet.</p>
          ) : null}
        </div>

        <button type="submit" disabled={submitting} className="btn-primary btn-lg mt-2 w-full">
          {submitting ? (
            <>
              <Loader2 className="h-4 w-4 animate-spin" /> Creating your account…
            </>
          ) : (
            <>
              Continue to preferences <ArrowRight className="h-4 w-4" />
            </>
          )}
        </button>
      </form>
    </AuthShell>
  );
}
