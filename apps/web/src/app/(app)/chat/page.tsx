import { Suspense } from 'react';
import type { Metadata } from 'next';
import { Loader2 } from 'lucide-react';
import { ChatView, ChatCartPane } from '@/components/ChatView';

export const metadata: Metadata = { title: 'Chat with Genie · Twiggy Genie' };

export default function ChatPage() {
  return (
    <div className="flex h-full min-h-0">
      <div className="min-w-0 flex-1">
        <Suspense
          fallback={
            <div className="grid h-full place-items-center">
              <div className="flex items-center gap-2 text-sm font-medium text-ink-500">
                <Loader2 className="h-4 w-4 animate-spin text-brand-500" /> Waking up Genie…
              </div>
            </div>
          }
        >
          <ChatView />
        </Suspense>
      </div>
      <ChatCartPane />
    </div>
  );
}
