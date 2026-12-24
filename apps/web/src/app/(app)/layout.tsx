'use client';

import { ShopProvider } from '@/components/ShopProvider';
import { ChatSessionsProvider } from '@/components/ChatSessionsProvider';
import { AppShell } from '@/components/AppShell';

export default function AppLayout({ children }: { children: React.ReactNode }) {
  return (
    <ShopProvider>
      <ChatSessionsProvider>
        <AppShell>{children}</AppShell>
      </ChatSessionsProvider>
    </ShopProvider>
  );
}
