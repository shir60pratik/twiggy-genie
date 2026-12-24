import Link from 'next/link';
import { Compass, MessageCircle } from 'lucide-react';
import { Logo } from '@/components/Logo';

export default function NotFound() {
  return (
    <div className="bg-warm-mesh flex min-h-screen flex-col items-center justify-center px-6 py-16 text-center">
      <Logo />
      <p className="mt-10 text-[13px] font-bold uppercase tracking-[0.2em] text-brand-600">404 · Off the menu</p>
      <h1 className="mt-3 max-w-xl text-balance text-4xl font-extrabold tracking-[-0.03em] text-ink-950 sm:text-5xl">
        This page slipped off the plate.
      </h1>
      <p className="mt-4 max-w-md text-[15px] leading-relaxed text-ink-500">
        The link you followed doesn&apos;t exist — but Genie can still find you something delicious.
      </p>
      <div className="mt-8 flex flex-wrap items-center justify-center gap-3">
        <Link href="/chat" className="btn-primary btn-lg">
          <MessageCircle className="h-4 w-4" /> Ask Genie
        </Link>
        <Link href="/" className="btn-secondary btn-lg">
          <Compass className="h-4 w-4" /> Back to home
        </Link>
      </div>
    </div>
  );
}
