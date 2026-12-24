'use client';

import type { User } from './types';

export const API_URL = (process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000').replace(/\/+$/, '');
export const MCP_URL = process.env.NEXT_PUBLIC_MCP_URL || 'http://localhost:8001/mcp';

const TOKEN_KEY = 'twiggy.token';
const USER_KEY = 'twiggy.user';

export class ApiError extends Error {
  status: number;
  code: string;
  details?: Record<string, unknown>;

  constructor(status: number, code: string, message: string, details?: Record<string, unknown>) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

function hasStorage(): boolean {
  return typeof window !== 'undefined';
}

export function getToken(): string | null {
  return hasStorage() ? window.localStorage.getItem(TOKEN_KEY) : null;
}

export function setToken(token: string | null): void {
  if (!hasStorage()) return;
  if (token) window.localStorage.setItem(TOKEN_KEY, token);
  else window.localStorage.removeItem(TOKEN_KEY);
}

export function getStoredUser(): User | null {
  if (!hasStorage()) return null;
  try {
    const raw = window.localStorage.getItem(USER_KEY);
    return raw ? (JSON.parse(raw) as User) : null;
  } catch {
    return null;
  }
}

export function setStoredUser(user: User | null): void {
  if (!hasStorage()) return;
  if (user) window.localStorage.setItem(USER_KEY, JSON.stringify(user));
  else window.localStorage.removeItem(USER_KEY);
  window.dispatchEvent(new Event('twiggy-auth-changed'));
}

export function clearAuth(): void {
  if (!hasStorage()) return;
  window.localStorage.removeItem(TOKEN_KEY);
  window.localStorage.removeItem(USER_KEY);
  window.dispatchEvent(new Event('twiggy-auth-changed'));
}

export function errorMessage(err: unknown): string {
  if (err instanceof ApiError) return err.message;
  if (err instanceof Error) return err.message;
  return 'Something went wrong. Please try again.';
}

async function parseError(res: Response): Promise<ApiError> {
  let payload: unknown = null;
  try {
    payload = await res.json();
  } catch {
    /* non-JSON body */
  }
  const env = (payload as { error?: { code?: string; message?: string; details?: Record<string, unknown> } } | null)?.error;
  return new ApiError(
    res.status,
    typeof env?.code === 'string' ? env.code : `HTTP_${res.status}`,
    typeof env?.message === 'string' ? env.message : `Request failed with HTTP ${res.status}`,
    env?.details && typeof env.details === 'object' ? env.details : undefined,
  );
}

export interface ApiOptions {
  method?: string;
  body?: unknown;
  auth?: boolean;
  signal?: AbortSignal;
  headers?: Record<string, string>;
}

/** Raw fetch against the Twiggy API. Attaches the bearer token and throws ApiError on failure. */
export async function apiRequest(path: string, options: ApiOptions = {}): Promise<Response> {
  const { method = 'GET', body, auth = true, signal, headers: extra } = options;
  const headers: Record<string, string> = { Accept: 'application/json', ...(extra ?? {}) };
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  if (auth) {
    const token = getToken();
    if (token) headers.Authorization = `Bearer ${token}`;
  }

  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal,
      cache: 'no-store',
    });
  } catch (err) {
    if ((err as Error).name === 'AbortError') throw err;
    throw new ApiError(0, 'NETWORK_ERROR', `Could not reach the Twiggy API at ${API_URL}. Is the backend running?`);
  }

  if (res.status === 401 && auth) {
    // Token rejected: clear local credentials and let the AuthProvider redirect.
    clearAuth();
    throw await parseError(res);
  }
  if (!res.ok) throw await parseError(res);
  return res;
}

export async function apiFetch<T = unknown>(path: string, options: ApiOptions = {}): Promise<T> {
  const res = await apiRequest(path, options);
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  if (!text) return undefined as T;
  return JSON.parse(text) as T;
}

/**
 * Reads a Server-Sent Events response, invoking `onEvent(eventName, parsedData)` per frame.
 * Handles CRLF, multi-line data fields, comments (keep-alive) and chunk boundaries.
 */
export async function readSse(
  res: Response,
  onEvent: (event: string, data: unknown) => void,
  signal?: AbortSignal,
): Promise<void> {
  if (!res.body) throw new ApiError(500, 'SSE_UNSUPPORTED', 'Streaming responses are not supported in this browser.');
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';

  const flushFrame = (frame: string) => {
    if (!frame.trim()) return;
    let eventName = 'message';
    const dataLines: string[] = [];
    for (const rawLine of frame.split('\n')) {
      const line = rawLine.endsWith('\r') ? rawLine.slice(0, -1) : rawLine;
      if (!line || line.startsWith(':')) continue;
      if (line.startsWith('event:')) eventName = line.slice(6).trim();
      else if (line.startsWith('data:')) dataLines.push(line.slice(5).trimStart());
    }
    if (dataLines.length === 0) return;
    const raw = dataLines.join('\n');
    let parsed: unknown = raw;
    try {
      parsed = JSON.parse(raw);
    } catch {
      /* keep as text */
    }
    onEvent(eventName, parsed);
  };

  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, '\n');
      let idx: number;
      while ((idx = buffer.indexOf('\n\n')) >= 0) {
        const frame = buffer.slice(0, idx);
        buffer = buffer.slice(idx + 2);
        flushFrame(frame);
      }
    }
    if (buffer.trim()) flushFrame(buffer);
  } catch (err) {
    if ((err as Error).name === 'AbortError' || signal?.aborted) return;
    throw err;
  }
}
