import { Suspense } from 'react';
import type { Metadata } from 'next';
import { Loader2 } from 'lucide-react';
import { LoginForm } from './LoginForm';

export const metadata: Metadata = { title: 'Sign in · Twiggy Genie' };

export default function LoginPage() {
  return (
    <Suspense
      fallback={
        <div className="bg-warm-mesh grid min-h-screen place-items-center">
          <Loader2 className="h-5 w-5 animate-spin text-brand-500" />
        </div>
      }
    >
      <LoginForm />
    </Suspense>
  );
}
