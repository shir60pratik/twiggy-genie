'use client';

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { apiFetch } from '@/lib/api';
import type { ConversationSummary } from '@/lib/types';
import { useAuth } from './AuthProvider';

interface ChatSessionsContextValue {
  conversations: ConversationSummary[];
  loading: boolean;
  refreshConversations: () => Promise<void>;
  removeConversation: (id: string) => Promise<boolean>;
}

const ChatSessionsContext = createContext<ChatSessionsContextValue | null>(null);

export function ChatSessionsProvider({ children }: { children: React.ReactNode }) {
  const { user } = useAuth();
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [loading, setLoading] = useState(false);

  const refreshConversations = useCallback(async () => {
    try {
      const data = await apiFetch<{ conversations: ConversationSummary[] }>('/api/genie/conversations');
      setConversations(data.conversations ?? []);
    } catch {
      /* non-fatal */
    }
  }, []);

  useEffect(() => {
    if (!user?.id) {
      setConversations([]);
      return;
    }
    setLoading(true);
    void refreshConversations().finally(() => setLoading(false));
  }, [user?.id, refreshConversations]);

  const removeConversation = useCallback(
    async (id: string): Promise<boolean> => {
      try {
        await apiFetch(`/api/genie/conversations/${encodeURIComponent(id)}`, { method: 'DELETE' });
        setConversations((prev) => prev.filter((c) => c.id !== id));
        return true;
      } catch {
        return false;
      }
    },
    [],
  );

  const value = useMemo(
    () => ({ conversations, loading, refreshConversations, removeConversation }),
    [conversations, loading, refreshConversations, removeConversation],
  );

  return <ChatSessionsContext.Provider value={value}>{children}</ChatSessionsContext.Provider>;
}

export function useChatSessions(): ChatSessionsContextValue {
  const ctx = useContext(ChatSessionsContext);
  if (!ctx) throw new Error('useChatSessions must be used inside ChatSessionsProvider');
  return ctx;
}
