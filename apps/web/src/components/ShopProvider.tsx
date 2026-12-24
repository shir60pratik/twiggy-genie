'use client';

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { ApiError, apiFetch, errorMessage } from '@/lib/api';
import type { CartView, FavoriteItem, Preview } from '@/lib/types';
import { useAuth } from './AuthProvider';
import { useToast } from './ToastProvider';

interface AddOptions {
  quantity?: number;
  budget_cap?: number;
  replace_existing?: boolean;
  override_budget?: boolean;
  silent?: boolean;
}

interface ShopContextValue {
  cart: CartView | null;
  cartLoading: boolean;
  cartCount: number;
  cartOpen: boolean;
  setCartOpen: (open: boolean) => void;
  refreshCart: () => Promise<void>;
  setCartFromServer: (cart: CartView) => void;
  addItem: (dishId: string, dishName?: string, options?: AddOptions) => Promise<boolean>;
  updateQuantity: (dishId: string, quantity: number) => Promise<boolean>;
  removeItem: (dishId: string, dishName?: string) => Promise<boolean>;
  clearCart: () => Promise<boolean>;
  applyBudgetCap: (cap: number | null) => Promise<boolean>;
  preview: Preview | null;
  applyPreview: (preview: Preview | null) => void;
  favourites: FavoriteItem[];
  favouriteIds: Set<string>;
  refreshFavourites: () => Promise<void>;
  toggleFavourite: (dishId: string, dishName?: string) => Promise<boolean>;
}

const ShopContext = createContext<ShopContextValue | null>(null);

export function ShopProvider({ children }: { children: React.ReactNode }) {
  const { user } = useAuth();
  const toast = useToast();
  const [cart, setCart] = useState<CartView | null>(null);
  const [cartLoading, setCartLoading] = useState(false);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [favourites, setFavourites] = useState<FavoriteItem[]>([]);
  const [cartOpen, setCartOpen] = useState(false);

  const cartRef = useRef<CartView | null>(null);
  const previewRef = useRef<Preview | null>(null);
  const previewVersionRef = useRef<number | null>(null);

  const applyPreview = useCallback((next: Preview | null) => {
    previewRef.current = next;
    previewVersionRef.current = next ? cartRef.current?.version ?? null : null;
    setPreview(next);
  }, []);

  const setCartFromServer = useCallback(
    (next: CartView) => {
      cartRef.current = next;
      setCart(next);
      // Any cart mutation bumps the version and supersedes server-side confirmations.
      if (previewRef.current && previewVersionRef.current !== null && next.version !== previewVersionRef.current) {
        previewRef.current = null;
        previewVersionRef.current = null;
        setPreview(null);
      }
    },
    [],
  );

  const refreshCart = useCallback(async () => {
    setCartLoading(true);
    try {
      const data = await apiFetch<CartView>('/api/cart');
      setCartFromServer(data);
    } catch (err) {
      if (!(err instanceof ApiError && err.status === 401)) {
        // Non-fatal: the cart panel shows a retry state.
      }
    } finally {
      setCartLoading(false);
    }
  }, [setCartFromServer]);

  const refreshFavourites = useCallback(async () => {
    try {
      const data = await apiFetch<{ favorites: FavoriteItem[] }>('/api/users/me/favorites');
      setFavourites(data.favorites ?? []);
    } catch {
      /* non-fatal */
    }
  }, []);

  useEffect(() => {
    if (user?.id) {
      void refreshCart();
      void refreshFavourites();
    } else {
      cartRef.current = null;
      previewRef.current = null;
      previewVersionRef.current = null;
      setCart(null);
      setPreview(null);
      setFavourites([]);
      setCartOpen(false);
    }
  }, [user?.id, refreshCart, refreshFavourites]);

  const addItem = useCallback(
    async (dishId: string, dishName?: string, options: AddOptions = {}): Promise<boolean> => {
      try {
        const data = await apiFetch<CartView>('/api/cart/items', {
          method: 'POST',
          body: {
            dish_id: dishId,
            quantity: options.quantity ?? 1,
            mode: 'add',
            budget_cap: options.budget_cap,
            replace_existing: options.replace_existing ?? false,
            override_budget: options.override_budget ?? false,
          },
        });
        setCartFromServer(data);
        if (!options.silent) {
          toast.push({
            kind: 'success',
            message: `${dishName ? dishName + ' added' : 'Added'} to your cart.`,
            actionLabel: 'View cart',
            onAction: () => setCartOpen(true),
          });
        }
        return true;
      } catch (err) {
        if (err instanceof ApiError && err.code === 'CART_RESTAURANT_MISMATCH') {
          const current = String(err.details?.current_restaurant && (err.details.current_restaurant as { name?: string }).name ? (err.details.current_restaurant as { name?: string }).name : 'another restaurant');
          const requested = String(err.details?.requested_restaurant && (err.details.requested_restaurant as { name?: string }).name ? (err.details.requested_restaurant as { name?: string }).name : 'this restaurant');
          toast.push({
            kind: 'error',
            message: `Your cart has items from ${current}. Start a new cart from ${requested}?`,
            actionLabel: 'Replace cart',
            onAction: () => {
              void addItem(dishId, dishName, { ...options, replace_existing: true });
            },
          });
        } else if (err instanceof ApiError && err.code === 'BUDGET_EXCEEDED') {
          toast.push({ kind: 'error', message: err.message, duration: 7000 });
        } else {
          toast.push({ kind: 'error', message: errorMessage(err), duration: 6500 });
        }
        return false;
      }
    },
    [setCartFromServer, toast],
  );

  const updateQuantity = useCallback(
    async (dishId: string, quantity: number): Promise<boolean> => {
      try {
        const data = await apiFetch<CartView>(`/api/cart/items/${encodeURIComponent(dishId)}`, {
          method: 'PATCH',
          body: { quantity },
        });
        setCartFromServer(data);
        return true;
      } catch (err) {
        toast.push({ kind: 'error', message: errorMessage(err) });
        return false;
      }
    },
    [setCartFromServer, toast],
  );

  const removeItem = useCallback(
    async (dishId: string, dishName?: string): Promise<boolean> => {
      try {
        const data = await apiFetch<CartView>(`/api/cart/items/${encodeURIComponent(dishId)}`, { method: 'DELETE' });
        setCartFromServer(data);
        if (dishName) toast.push({ kind: 'info', message: `${dishName} removed from cart.` });
        return true;
      } catch (err) {
        toast.push({ kind: 'error', message: errorMessage(err) });
        return false;
      }
    },
    [setCartFromServer, toast],
  );

  const clearCart = useCallback(async (): Promise<boolean> => {
    try {
      const data = await apiFetch<CartView>('/api/cart', { method: 'DELETE' });
      setCartFromServer(data);
      toast.push({ kind: 'info', message: 'Cart cleared.' });
      return true;
    } catch (err) {
      toast.push({ kind: 'error', message: errorMessage(err) });
      return false;
    }
  }, [setCartFromServer, toast]);

  const applyBudgetCap = useCallback(
    async (cap: number | null): Promise<boolean> => {
      const current = cartRef.current;
      const first = current?.items?.[0];
      if (!current || !first) return false;
      try {
        const data = await apiFetch<CartView>('/api/cart/items', {
          method: 'POST',
          body: {
            dish_id: first.dish_id,
            quantity: first.quantity,
            mode: 'set',
            budget_cap: cap ?? undefined,
            clear_budget_cap: cap === null,
          },
        });
        setCartFromServer(data);
        toast.push({ kind: 'success', message: cap === null ? 'Budget cap removed.' : `Budget cap set to ${cap}.` });
        return true;
      } catch (err) {
        toast.push({ kind: 'error', message: errorMessage(err), duration: 7000 });
        return false;
      }
    },
    [setCartFromServer, toast],
  );

  const toggleFavourite = useCallback(
    async (dishId: string, dishName?: string): Promise<boolean> => {
      const isFav = favourites.some((f) => f.dish_id === dishId);
      try {
        const data = await apiFetch<{ favorites: FavoriteItem[] }>(
          isFav ? `/api/users/me/favorites/${encodeURIComponent(dishId)}` : '/api/users/me/favorites',
          isFav ? { method: 'DELETE' } : { method: 'POST', body: { dish_id: dishId } },
        );
        setFavourites(data.favorites ?? []);
        toast.push({
          kind: isFav ? 'info' : 'success',
          message: isFav ? `${dishName || 'Dish'} removed from favourites.` : `${dishName || 'Dish'} saved to favourites.`,
        });
        return true;
      } catch (err) {
        toast.push({ kind: 'error', message: errorMessage(err) });
        return false;
      }
    },
    [favourites, toast],
  );

  const favouriteIds = useMemo(() => new Set(favourites.map((f) => f.dish_id)), [favourites]);
  const cartCount = useMemo(() => (cart?.items ?? []).reduce((sum, item) => sum + item.quantity, 0), [cart]);

  const value = useMemo<ShopContextValue>(
    () => ({
      cart,
      cartLoading,
      cartCount,
      cartOpen,
      setCartOpen,
      refreshCart,
      setCartFromServer,
      addItem,
      updateQuantity,
      removeItem,
      clearCart,
      applyBudgetCap,
      preview,
      applyPreview,
      favourites,
      favouriteIds,
      refreshFavourites,
      toggleFavourite,
    }),
    [
      cart,
      cartLoading,
      cartCount,
      cartOpen,
      refreshCart,
      setCartFromServer,
      addItem,
      updateQuantity,
      removeItem,
      clearCart,
      applyBudgetCap,
      preview,
      applyPreview,
      favourites,
      favouriteIds,
      refreshFavourites,
      toggleFavourite,
    ],
  );

  return <ShopContext.Provider value={value}>{children}</ShopContext.Provider>;
}

export function useShop(): ShopContextValue {
  const ctx = useContext(ShopContext);
  if (!ctx) throw new Error('useShop must be used inside ShopProvider');
  return ctx;
}
