'use client';

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { ApiError, apiFetch, clearAuth, getStoredUser, getToken, setStoredUser, setToken } from '@/lib/api';
import type { AuthResponse, User } from '@/lib/types';

interface AuthContextValue {
  user: User | null;
  ready: boolean;
  login: (email: string, password: string) => Promise<User>;
  register: (payload: {
    name: string;
    email: string;
    password: string;
    city?: string;
    diet?: string;
    allergens?: string[];
    budget?: number | null;
  }) => Promise<User>;
  logout: () => void;
  refreshUser: () => Promise<User | null>;
  updateUser: (user: User) => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [ready, setReady] = useState(false);

  const applyUser = useCallback((next: User | null) => {
    setUser(next);
    setStoredUser(next);
  }, []);

  const refreshUser = useCallback(async (): Promise<User | null> => {
    if (!getToken()) return null;
    try {
      const me = await apiFetch<User>('/api/auth/me');
      applyUser(me);
      return me;
    } catch (err) {
      // Network failures keep the cached session; a 401 has already cleared credentials in apiRequest.
      if (err instanceof ApiError && err.status !== 0 && !getToken()) applyUser(null);
      return null;
    }
  }, [applyUser]);

  useEffect(() => {
    const token = getToken();
    if (!token) {
      setReady(true);
      return;
    }
    const cached = getStoredUser();
    if (cached) setUser(cached);
    let cancelled = false;
    (async () => {
      if (getToken()) {
        try {
          const me = await apiFetch<User>('/api/auth/me');
          if (!cancelled) {
            setUser(me);
            setStoredUser(me);
          }
        } catch {
          if (!cancelled && !getToken()) {
            setUser(null);
            setStoredUser(null);
          }
        }
      }
      if (!cancelled) setReady(true);
    })();

    const onAuthChanged = () => {
      if (!getToken()) setUser(null);
    };
    window.addEventListener('twiggy-auth-changed', onAuthChanged);
    return () => {
      cancelled = true;
      window.removeEventListener('twiggy-auth-changed', onAuthChanged);
    };
  }, []);

  const login = useCallback(
    async (email: string, password: string): Promise<User> => {
      const data = await apiFetch<AuthResponse>('/api/auth/login', {
        method: 'POST',
        auth: false,
        body: { email, password },
      });
      setToken(data.token);
      applyUser(data.user);
      return data.user;
    },
    [applyUser],
  );

  const register = useCallback(
    async (payload: {
      name: string;
      email: string;
      password: string;
      city?: string;
      diet?: string;
      allergens?: string[];
      budget?: number | null;
    }): Promise<User> => {
      const body: Record<string, unknown> = {
        name: payload.name,
        email: payload.email,
        password: payload.password,
      };
      if (payload.city) body.city = payload.city;
      if (payload.diet) body.diet = payload.diet;
      if (payload.allergens?.length) body.allergens = payload.allergens;
      if (payload.budget) body.budget = payload.budget;
      const data = await apiFetch<AuthResponse>('/api/auth/register', {
        method: 'POST',
        auth: false,
        body,
      });
      setToken(data.token);
      applyUser(data.user);
      return data.user;
    },
    [applyUser],
  );

  const logout = useCallback(() => {
    clearAuth();
    setUser(null);
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({ user, ready, login, register, logout, refreshUser, updateUser: applyUser }),
    [user, ready, login, register, logout, refreshUser, applyUser],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
}
