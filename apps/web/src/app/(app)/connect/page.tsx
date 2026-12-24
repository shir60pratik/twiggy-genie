'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import {
  BadgeCheck,
  Check,
  Copy,
  Eye,
  EyeOff,
  KeyRound,
  LockKeyhole,
  Plug,
  Server,
  ShieldCheck,
  Sparkles,
  Terminal,
  TriangleAlert,
  Wrench,
} from 'lucide-react';
import { PageHeader, PageScroll } from '@/components/AppShell';
import { useAuth } from '@/components/AuthProvider';
import { useToast } from '@/components/ToastProvider';
import { API_URL, MCP_URL, apiFetch, getToken } from '@/lib/api';
import { cn } from '@/lib/format';
import type { EngineStatus } from '@/lib/types';

const TOOLS: { name: string; description: string; stage: string }[] = [
  {
    name: 'search_restaurants',
    description: 'Search dishes and restaurants that are safe for the token’s user — diet and allergens are filtered in backend code before ranking.',
    stage: 'Discover',
  },
  {
    name: 'get_menu',
    description: 'Fetch one restaurant’s menu, filtered to dishes that are safe for the user, with optional keyword and price filters.',
    stage: 'Discover',
  },
  {
    name: 'add_to_cart',
    description: 'Add, set or remove a dish in the user’s single active cart, optionally setting or clearing a hard budget cap.',
    stage: 'Cart',
  },
  {
    name: 'view_cart',
    description: 'View the live cart: items, totals, ETA, budget status and safety status. Bumps the cart version on every change.',
    stage: 'Cart',
  },
  {
    name: 'preview_order',
    description: 'Validate the cart and mint a single-use confirmation ID bound to this user, cart fingerprint, address and total (expires in 5 minutes).',
    stage: 'Confirm',
  },
  {
    name: 'place_order',
    description: 'Place the order using the latest confirmation ID. Re-checks ownership, expiry, cart match, safety, restaurant hours and high-value consent.',
    stage: 'Confirm',
  },
  {
    name: 'track_order',
    description: 'Track one of the user’s orders: status, timeline, ETA and whether it can still be cancelled.',
    stage: 'After',
  },
  {
    name: 'cancel_order',
    description: 'Cancel the user’s order while it is PLACED or ACCEPTED (before preparation starts).',
    stage: 'After',
  },
];

const STAGE_STYLES: Record<string, string> = {
  Discover: 'bg-sage-50 text-sage-700 border-sage-200',
  Cart: 'bg-cream-100 text-ink-600 border-ink-900/10',
  Confirm: 'bg-brand-50 text-brand-800 border-brand-200',
  After: 'bg-sky-50 text-sky-700 border-sky-200',
};

function CodeBlock({ code, label, onCopy, copied }: { code: string; label?: string; onCopy: () => void; copied: boolean }) {
  return (
    <div className="group relative overflow-hidden rounded-2xl bg-ink-950 ring-1 ring-ink-900/10">
      {label ? (
        <div className="flex items-center justify-between border-b border-white/[0.07] px-4 py-2">
          <span className="text-[10.5px] font-bold uppercase tracking-[0.14em] text-cream-300/55">{label}</span>
        </div>
      ) : null}
      <button
        type="button"
        onClick={onCopy}
        className="absolute right-2.5 top-2.5 z-10 inline-flex items-center gap-1 rounded-lg border border-white/10 bg-white/[0.07] px-2 py-1 text-[11px] font-bold text-cream-100 transition hover:bg-white/[0.15]"
        aria-label={`Copy ${label || 'snippet'}`}
      >
        {copied ? <Check className="h-3 w-3 text-sage-300" /> : <Copy className="h-3 w-3" />}
        {copied ? 'Copied' : 'Copy'}
      </button>
      <pre className="overflow-x-auto p-4 pt-10 font-mono text-[11.5px] leading-relaxed text-cream-100/90 sm:pt-4 sm:pr-20">{code}</pre>
    </div>
  );
}

export default function ConnectPage() {
  const { user } = useAuth();
  const toast = useToast();
  const [token, setToken] = useState<string | null>(null);
  const [showToken, setShowToken] = useState(false);
  const [tokenCopied, setTokenCopied] = useState(false);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);
  const [status, setStatus] = useState<EngineStatus | null>(null);
  const [statusError, setStatusError] = useState<string | null>(null);

  useEffect(() => {
    setToken(getToken());
  }, []);

  const loadStatus = useCallback(async () => {
    setStatusError(null);
    try {
      const data = await apiFetch<EngineStatus>('/api/genie/status');
      setStatus(data);
    } catch {
      setStatusError('Could not read engine status from the API.');
    }
  }, []);

  useEffect(() => {
    void loadStatus();
  }, [loadStatus]);

  const copy = useCallback(
    async (key: string, text: string, successMessage = 'Copied to clipboard.') => {
      try {
        if (navigator.clipboard?.writeText) {
          await navigator.clipboard.writeText(text);
        } else {
          throw new Error('Clipboard unavailable');
        }
        setCopiedKey(key);
        if (key === 'token') setTokenCopied(true);
        toast.push({ kind: 'success', message: successMessage });
        window.setTimeout(() => {
          setCopiedKey((cur) => (cur === key ? null : cur));
          if (key === 'token') setTokenCopied(false);
        }, 1800);
      } catch {
        toast.push({ kind: 'error', message: 'Couldn’t copy automatically — select the text and copy it manually.' });
      }
    },
    [toast],
  );

  const maskedToken = useMemo(() => {
    if (!token) return '';
    if (showToken) return token;
    if (token.length <= 16) return '•'.repeat(token.length);
    return `${token.slice(0, 8)}${'•'.repeat(28)}${token.slice(-6)}`;
  }, [token, showToken]);

  const bearer = token || '<your-token>';

  const inspectorCmd = `npx @modelcontextprotocol/inspector`;
  const inspectorSteps = `1. Run: npx @modelcontextprotocol/inspector
2. Transport: Streamable HTTP
3. URL: ${MCP_URL}
4. Connection header: Authorization: Bearer ${bearer}
5. Open Tools → list tools (8) → run view_cart or search_restaurants`;

  const clientConfig = `{
  "mcpServers": {
    "twiggy-genie": {
      "type": "http",
      "url": "${MCP_URL}",
      "headers": {
        "Authorization": "Bearer ${bearer}"
      }
    }
  }
}`;

  const curlSearch = `curl -s ${MCP_URL} \\
  -H "Authorization: Bearer ${bearer}" \\
  -H "Content-Type: application/json" \\
  -H "Accept: application/json, text/event-stream" \\
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}'`;

  const evalCurl = `curl -s -X POST ${API_URL}/api/eval/token \\
  -H "Content-Type: application/json" \\
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":400}'`;

  const evalNote = `# Returns {"token":"..."} — a fresh isolated user with those exact preferences.
# Use that token as the Authorization: Bearer value against the MCP server.
# Each call creates a brand-new user; tokens from one call never see another's cart or orders.`;

  return (
    <PageScroll>
      <PageHeader
        title="Connect MCP"
        subtitle="Twiggy Genie speaks the Model Context Protocol over Streamable HTTP. Point any MCP-compatible AI client at the endpoint below with your bearer token and it gets the same safety-checked commerce tools as the chat."
        actions={
          <span
            className={cn(
              'inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-[12px] font-bold',
              status ? 'border-sage-200 bg-sage-50 text-sage-700' : 'border-amber-200 bg-amber-50 text-amber-800',
            )}
          >
            <span className={cn('h-1.5 w-1.5 rounded-full', status ? 'bg-sage-500' : 'bg-amber-500')} />
            {status ? `Chat engine: ${status.engine}${status.model ? ` · ${status.model}` : ''}` : 'Checking engine…'}
          </span>
        }
      />

      {/* Endpoint + auth */}
      <div className="grid gap-5 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,0.9fr)]">
        <section className="card relative overflow-hidden p-5 sm:p-6">
          <div className="flex items-start gap-3">
            <span className="grid h-11 w-11 shrink-0 place-items-center rounded-2xl bg-gradient-to-br from-brand-400 to-brand-600 text-white shadow-glow">
              <Plug className="h-5 w-5" />
            </span>
            <div className="min-w-0 flex-1">
              <h2 className="text-[17px] font-extrabold tracking-[-0.015em] text-ink-950">Server endpoint</h2>
              <p className="mt-0.5 text-[12.5px] leading-relaxed text-ink-500">
                Authenticated with your user bearer token. Every tool call runs as you and sees only your cart, favourites and orders.
              </p>
            </div>
          </div>

          <div className="mt-5 flex items-stretch gap-2">
            <code className="min-w-0 flex-1 select-all truncate rounded-xl border border-ink-900/10 bg-cream-50 px-3.5 py-3 font-mono text-[12.5px] font-semibold text-ink-800">
              {MCP_URL}
            </code>
            <button type="button" onClick={() => void copy('url', MCP_URL, 'MCP endpoint copied.')} className="btn-secondary shrink-0 px-3.5" aria-label="Copy MCP endpoint">
              {copiedKey === 'url' ? <Check className="h-4 w-4 text-sage-600" /> : <Copy className="h-4 w-4" />}
            </button>
          </div>

          <div className="mt-4 grid gap-2 sm:grid-cols-3">
            {[
              { icon: LockKeyhole, label: 'Bearer auth', note: 'Validated on every request' },
              { icon: Server, label: 'Streamable HTTP', note: 'JSON responses, stateless' },
              { icon: ShieldCheck, label: 'Same backend', note: 'Same safety & confirmations' },
            ].map((f) => {
              const Icon = f.icon;
              return (
                <div key={f.label} className="rounded-xl bg-cream-50 px-3 py-2.5">
                  <p className="flex items-center gap-1.5 text-[12px] font-bold text-ink-800">
                    <Icon className="h-3.5 w-3.5 text-brand-600" /> {f.label}
                  </p>
                  <p className="mt-0.5 text-[11px] text-ink-400">{f.note}</p>
                </div>
              );
            })}
          </div>

          {status ? (
            <p className="mt-4 flex items-start gap-2 rounded-xl bg-cream-50 px-3 py-2.5 text-[11.5px] leading-relaxed text-ink-500">
              <Sparkles className="mt-0.5 h-3.5 w-3.5 shrink-0 text-brand-500" />
              <span>
                The built-in chat is currently using the <span className="font-bold text-ink-700">{status.engine}</span> engine
                {status.llm_configured ? ' (an LLM provider is configured)' : ' — no LLM provider key is configured in this environment, so the deterministic planner handles chat and the MCP tools are what an external LLM client calls'}.
                {status.mcp_server_url ? (
                  <>
                    {' '}Server-side MCP URL: <span className="font-mono font-semibold text-ink-700">{status.mcp_server_url}</span>.
                  </>
                ) : null}
              </span>
            </p>
          ) : statusError ? (
            <p className="mt-4 flex items-start gap-2 rounded-xl bg-amber-50 px-3 py-2.5 text-[11.5px] text-amber-800">
              <TriangleAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" /> {statusError}
            </p>
          ) : null}
        </section>

        <section className="card p-5 sm:p-6">
          <div className="flex items-start gap-3">
            <span className="grid h-11 w-11 shrink-0 place-items-center rounded-2xl bg-ink-900 text-cream-50">
              <KeyRound className="h-5 w-5" />
            </span>
            <div className="min-w-0 flex-1">
              <h2 className="text-[17px] font-extrabold tracking-[-0.015em] text-ink-950">Your bearer token</h2>
              <p className="mt-0.5 text-[12.5px] leading-relaxed text-ink-500">
                Signed in as <span className="font-semibold text-ink-700">{user?.email}</span>. Treat this like a password — it grants
                full access to your Twiggy account.
              </p>
            </div>
          </div>

          {token ? (
            <>
              <div className="mt-5 rounded-xl border border-ink-900/10 bg-cream-50 p-3">
                <div className="flex items-center gap-2">
                  <code className="min-w-0 flex-1 break-all font-mono text-[11.5px] leading-relaxed text-ink-800">{maskedToken}</code>
                </div>
                <div className="mt-3 flex flex-wrap gap-2">
                  <button type="button" onClick={() => setShowToken((s) => !s)} className="btn-secondary btn-sm">
                    {showToken ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
                    {showToken ? 'Hide token' : 'Reveal token'}
                  </button>
                  <button type="button" onClick={() => void copy('token', token, 'Bearer token copied. Keep it secret!')} className="btn-primary btn-sm">
                    {tokenCopied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
                    {tokenCopied ? 'Copied' : 'Copy token'}
                  </button>
                </div>
              </div>
              <p className="mt-3 flex items-start gap-1.5 text-[11.5px] leading-relaxed text-ink-400">
                <BadgeCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-sage-600" />
                Tokens are scoped to your user ID. Signing out clears this browser&apos;s token; signing in again issues a fresh one.
              </p>
            </>
          ) : (
            <p className="mt-5 rounded-xl bg-amber-50 px-3 py-2.5 text-[12.5px] text-amber-800">No token found in this browser session.</p>
          )}
        </section>
      </div>

      {/* Eval token */}
      <section className="card mt-5 p-5 sm:p-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex items-start gap-3">
            <span className="grid h-11 w-11 shrink-0 place-items-center rounded-2xl bg-sage-50 text-sage-700">
              <Sparkles className="h-5 w-5" />
            </span>
            <div className="min-w-0">
              <h2 className="text-[17px] font-extrabold tracking-[-0.015em] text-ink-950">Test tokens for evaluations</h2>
              <p className="mt-0.5 max-w-2xl text-[12.5px] leading-relaxed text-ink-500">
                Need a clean, isolated user with a specific diet, allergen, city and budget profile? Mint one with a single call.
                Every call creates a fresh user with its own cart, addresses and orders — perfect for reproducible tests.
              </p>
            </div>
          </div>
        </div>

        <div className="mt-5 grid gap-4 lg:grid-cols-2">
          <CodeBlock
            code={evalCurl}
            label="POST /api/eval/token"
            onCopy={() => void copy('eval-curl', evalCurl, 'Eval token request copied.')}
            copied={copiedKey === 'eval-curl'}
          />
          <div className="rounded-2xl border border-ink-900/[0.07] bg-cream-50 p-4">
            <p className="text-[11px] font-bold uppercase tracking-[0.14em] text-ink-400">Request body</p>
            <pre className="mt-2 overflow-x-auto font-mono text-[11.5px] leading-relaxed text-ink-700">
{`{
  "diet": "veg",              // veg | jain | eggetarian | nonveg
  "allergens": ["peanut"],    // dairy, egg, gluten, peanut,
                              // tree_nut, soy, shellfish
  "city": "Bengaluru",        // one of the six supported cities
  "budget": 400               // optional all-in cap in INR
}`}
            </pre>
            <p className="mt-3 text-[12px] leading-relaxed text-ink-500">
              Response: <code className="rounded bg-white px-1.5 py-0.5 font-mono text-[11px] font-semibold text-ink-800">{'{"token": "..."}'}</code>. Use it
              immediately as <code className="rounded bg-white px-1.5 py-0.5 font-mono text-[11px] font-semibold text-ink-800">Authorization: Bearer &lt;token&gt;</code> against
              the MCP server or REST API. The user is flagged as an evaluation account and is never mixed with real customers.
            </p>
          </div>
        </div>
        <pre className="mt-4 whitespace-pre-wrap rounded-2xl bg-white p-4 font-mono text-[11.5px] leading-relaxed text-ink-500 ring-1 ring-ink-900/[0.06]">{evalNote}</pre>
      </section>

      {/* Tools */}
      <section className="mt-5">
        <div className="mb-3 flex flex-wrap items-end justify-between gap-2">
          <div>
            <h2 className="flex items-center gap-2 text-[19px] font-extrabold tracking-[-0.02em] text-ink-950">
              <Wrench className="h-[18px] w-[18px] text-brand-600" /> Eight tools, one safety net
            </h2>
            <p className="mt-0.5 text-[13px] text-ink-500">
              Tools are thin wrappers over the same REST endpoints the web app uses. Safety, budgets and confirmations are enforced server-side.
            </p>
          </div>
          <span className="rounded-full border border-ink-900/10 bg-white px-3 py-1 text-[11.5px] font-bold text-ink-500">/mcp · 8 tools</span>
        </div>

        <div className="grid gap-3 sm:grid-cols-2">
          {TOOLS.map((t, i) => (
            <article key={t.name} className="card-flat flex items-start gap-3 p-4">
              <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-cream-100 font-mono text-[11px] font-extrabold text-ink-600">
                {String(i + 1).padStart(2, '0')}
              </span>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="font-mono text-[13px] font-extrabold text-ink-950">{t.name}</h3>
                  <span className={cn('rounded-full border px-2 py-0.5 text-[10.5px] font-bold', STAGE_STYLES[t.stage])}>{t.stage}</span>
                </div>
                <p className="mt-1.5 text-[12.5px] leading-relaxed text-ink-500">{t.description}</p>
              </div>
            </article>
          ))}
        </div>
      </section>

      {/* Inspector + config */}
      <section className="mt-5 grid gap-5 lg:grid-cols-2">
        <div className="card p-5 sm:p-6">
          <div className="flex items-center gap-2.5">
            <span className="grid h-9 w-9 place-items-center rounded-xl bg-cream-100 text-ink-700">
              <Terminal className="h-4 w-4" />
            </span>
            <div>
              <h2 className="text-[16px] font-extrabold tracking-[-0.01em] text-ink-950">Try it with MCP Inspector</h2>
              <p className="text-[12px] text-ink-500">A quick way to list tools and call them by hand.</p>
            </div>
          </div>
          <div className="mt-4 space-y-3">
            <CodeBlock
              code={inspectorSteps}
              label="Inspector · Streamable HTTP"
              onCopy={() => void copy('inspector', inspectorSteps, 'Inspector steps copied.')}
              copied={copiedKey === 'inspector'}
            />
            <div className="flex items-center gap-2 rounded-xl bg-cream-50 px-3 py-2.5">
              <code className="min-w-0 flex-1 truncate font-mono text-[11.5px] font-semibold text-ink-700">{inspectorCmd}</code>
              <button
                type="button"
                onClick={() => void copy('inspector-cmd', inspectorCmd, 'Command copied.')}
                className="rounded-lg p-1.5 text-ink-400 transition hover:bg-white hover:text-ink-800"
                aria-label="Copy Inspector command"
              >
                {copiedKey === 'inspector-cmd' ? <Check className="h-3.5 w-3.5 text-sage-600" /> : <Copy className="h-3.5 w-3.5" />}
              </button>
            </div>
          </div>
        </div>

        <div className="card p-5 sm:p-6">
          <div className="flex items-center gap-2.5">
            <span className="grid h-9 w-9 place-items-center rounded-xl bg-cream-100 text-ink-700">
              <Server className="h-4 w-4" />
            </span>
            <div>
              <h2 className="text-[16px] font-extrabold tracking-[-0.01em] text-ink-950">Client configuration</h2>
              <p className="text-[12px] text-ink-500">Drop this into an MCP-compatible client that supports Streamable HTTP servers.</p>
            </div>
          </div>
          <div className="mt-4 space-y-3">
            <CodeBlock
              code={clientConfig}
              label="mcpServers config"
              onCopy={() => void copy('client-config', clientConfig.replace(bearer, token || '<your-token>'), 'Client config copied.')}
              copied={copiedKey === 'client-config'}
            />
            {!token ? (
              <p className="flex items-start gap-1.5 text-[11.5px] text-amber-700">
                <TriangleAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" /> Sign in again to fill in your real token automatically.
              </p>
            ) : null}
          </div>
        </div>
      </section>

      <section className="mt-5 grid gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,0.75fr)]">
        <div className="card p-5 sm:p-6">
          <h2 className="text-[16px] font-extrabold tracking-[-0.01em] text-ink-950">How an MCP session should flow</h2>
          <ol className="mt-4 space-y-3">
            {[
              { tool: 'search_restaurants', note: 'Find safe dishes for the user’s profile, city and budget.' },
              { tool: 'get_menu', note: 'Optionally inspect a restaurant’s full safe menu before choosing.' },
              { tool: 'add_to_cart', note: 'Add the chosen dish; set budget_cap if the user gave a budget.' },
              { tool: 'preview_order', note: 'Show the bill and confirm with the user. This mints the confirmation_id.' },
              { tool: 'place_order', note: 'Call with the confirmation_id only after the user explicitly says yes. Above ₹2,000 ask a second time and set acknowledge_high_value.' },
              { tool: 'track_order / cancel_order', note: 'Follow the order, or cancel while it is PLACED or ACCEPTED.' },
            ].map((s, i) => (
              <li key={s.tool} className="flex items-start gap-3">
                <span className="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-ink-900 text-[11px] font-extrabold text-cream-50">{i + 1}</span>
                <p className="text-[13px] leading-relaxed text-ink-600">
                  <span className="font-mono text-[12px] font-bold text-ink-900">{s.tool}</span> — {s.note}
                </p>
              </li>
            ))}
          </ol>
        </div>

        <div className="space-y-5">
          <div className="card p-5 sm:p-6">
            <h2 className="flex items-center gap-2 text-[15px] font-extrabold tracking-[-0.01em] text-ink-950">
              <ShieldCheck className="h-4 w-4 text-sage-600" /> What the server guarantees
            </h2>
            <ul className="mt-3 space-y-2.5 text-[12.5px] leading-relaxed text-ink-600">
              {[
                'The token identifies exactly one user; carts and orders are never shared or visible across users.',
                'Diet and allergen filtering happens in backend code from structured dish data — an LLM prompt cannot bypass it.',
                'place_order rejects missing, expired, reused, superseded or mismatched confirmation IDs.',
                'A confirmation is invalidated the moment the cart, address or total changes.',
                'Closed restaurants never accept orders, even with a valid confirmation.',
                'Tool errors return structured codes (e.g. ALLERGEN_CONFLICT, CONFIRMATION_EXPIRED) so the client can explain them.',
              ].map((s) => (
                <li key={s} className="flex items-start gap-2">
                  <Check className="mt-0.5 h-3.5 w-3.5 shrink-0 text-sage-600" strokeWidth={3} />
                  <span>{s}</span>
                </li>
              ))}
            </ul>
          </div>

          <div className="card p-5 sm:p-6">
            <h2 className="text-[15px] font-extrabold tracking-[-0.01em] text-ink-950">Raw JSON-RPC check</h2>
            <p className="mt-1 text-[12px] text-ink-500">A quick curl to confirm your token works and list the tools.</p>
            <div className="mt-3">
              <CodeBlock
                code={curlSearch}
                label="tools/list"
                onCopy={() => void copy('curl-search', curlSearch.replace(bearer, token || '<your-token>'), 'cURL command copied.')}
                copied={copiedKey === 'curl-search'}
              />
            </div>
          </div>
        </div>
      </section>

      <div className="mt-6 flex flex-wrap items-center justify-center gap-x-5 gap-y-2 text-[12.5px] text-ink-400">
        <span>
          Full API, MCP and security documentation lives in <code className="rounded bg-white px-1.5 py-0.5 font-mono text-[11px] font-semibold text-ink-600">README.md</code> and{' '}
          <code className="rounded bg-white px-1.5 py-0.5 font-mono text-[11px] font-semibold text-ink-600">docs/</code>.
        </span>
        <Link href="/chat" className="font-bold text-brand-700 underline-offset-2 hover:underline">
          ← Back to Genie
        </Link>
      </div>
    </PageScroll>
  );
}
