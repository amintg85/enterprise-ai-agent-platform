import clsx from "clsx";
import { CheckCircle2, ExternalLink, Monitor, Moon, Sun, XCircle } from "lucide-react";
import { Badge, Card, CardHeader, PageHeader, Spinner } from "../components/ui";
import { useAuth } from "../lib/auth";
import { fmtDateTime } from "../lib/format";
import { useApi } from "../lib/hooks";
import { useTheme, type ThemePreference } from "../lib/theme";

interface Providers {
  llm_mode: string; embedder: string; embedding_dim: number;
  providers: Record<string, { configured: boolean; simulated: boolean; models: string[] }>;
  pricing_per_mtok: Record<string, { input: number; output: number }>;
}
interface Ready { status: string; checks: Record<string, string>; llm_mode: string; embedder: string; environment: string }

export default function SettingsPage() {
  const { preference, setPreference } = useTheme();
  const { session } = useAuth();
  const providers = useApi<Providers>("/system/providers");
  const ready = useApi<Ready>("/health/ready");
  const themes: [ThemePreference, string, typeof Sun][] = [["light", "Light", Sun], ["dark", "Dark", Moon], ["system", "System", Monitor]];

  return (
    <>
      <PageHeader eyebrow="Workspace" title="Settings" description="Appearance, LLM provider configuration and platform health." />
      <div className="grid gap-6 xl:grid-cols-2">
        <Card>
          <CardHeader title="Appearance" description="Stored in this browser" />
          <div className="grid grid-cols-3 gap-3 p-5">
            {themes.map(([value, label, Icon]) => (
              <button key={value} onClick={() => setPreference(value)} aria-pressed={preference === value}
                className={clsx("flex flex-col items-center gap-2 rounded-xl border p-4 text-sm transition-colors", preference === value ? "border-accent bg-accent-soft text-accent" : "border-line hover:bg-subtle")}>
                <Icon className="size-5" />{label}
              </button>
            ))}
          </div>
        </Card>
        <Card>
          <CardHeader title="Platform health" description="Live readiness probe (/api/health/ready)" />
          {!ready.data ? <Spinner /> : (
            <dl className="divide-y divide-line">
              {Object.entries(ready.data.checks).map(([k, v]) => (
                <div key={k} className="flex items-center justify-between px-5 py-3 text-sm">
                  <dt className="capitalize">{k}</dt>
                  <dd className="flex items-center gap-2 text-muted">{v.startsWith("ok") ? <CheckCircle2 className="size-4 text-emerald-600 dark:text-emerald-400" /> : <XCircle className="size-4 text-amber-600" />}{v}</dd>
                </div>
              ))}
              <div className="flex items-center justify-between px-5 py-3 text-sm"><dt>Environment</dt><dd className="text-muted">{ready.data.environment}</dd></div>
            </dl>
          )}
        </Card>
        <Card className="xl:col-span-2">
          <CardHeader title="LLM providers" description="Keys are read from server environment variables (RELAYOPS_ANTHROPIC_API_KEY, RELAYOPS_OPENAI_API_KEY) and never sent to the browser." />
          {!providers.data ? <Spinner /> : (
            <div className="space-y-5 p-5">
              <div className="flex flex-wrap gap-2 text-sm">
                <Badge tone="accent">Mode: {providers.data.llm_mode}</Badge>
                <Badge>Embeddings: {providers.data.embedder} ({providers.data.embedding_dim}d)</Badge>
              </div>
              <div className="grid gap-4 md:grid-cols-2">
                {Object.entries(providers.data.providers).map(([name, p]) => (
                  <div key={name} className="rounded-xl border border-line p-4">
                    <div className="flex items-center justify-between"><span className="font-semibold capitalize">{name}</span>
                      {p.configured ? <Badge tone="green">API key configured</Badge> : <Badge tone="blue">Simulated (no key)</Badge>}</div>
                    <table className="mt-3 w-full text-xs">
                      <thead><tr className="text-muted"><th className="py-1 text-left font-medium">Model</th><th className="py-1 text-right font-medium">Input / 1M</th><th className="py-1 text-right font-medium">Output / 1M</th></tr></thead>
                      <tbody>{p.models.map((m) => <tr key={m} className="border-t border-line"><td className="py-1.5 font-mono">{m}</td>
                        <td className="py-1.5 text-right tabular-nums">${providers.data!.pricing_per_mtok[m]?.input.toFixed(2)}</td>
                        <td className="py-1.5 text-right tabular-nums">${providers.data!.pricing_per_mtok[m]?.output.toFixed(2)}</td></tr>)}</tbody>
                    </table>
                  </div>
                ))}
              </div>
              <p className="text-xs text-muted">In <b>auto</b> mode an agent calls its provider live when that provider's key is configured; otherwise the deterministic simulator answers (no network, no charge) and the run is labelled simulated.
                Override prices with RELAYOPS_MODEL_PRICING_JSON.</p>
            </div>
          )}
        </Card>
        <Card className="xl:col-span-2">
          <CardHeader title="Session & API" />
          <div className="grid gap-4 p-5 text-sm sm:grid-cols-3">
            <div><div className="text-xs text-muted">Signed in as</div><div className="font-medium">{session?.user.email}</div></div>
            <div><div className="text-xs text-muted">Role</div><div className="font-medium capitalize">{session?.user.role}</div></div>
            <div><div className="text-xs text-muted">Member since</div><div className="font-medium">{fmtDateTime(session?.user.created_at)}</div></div>
            <a href="/docs" target="_blank" rel="noreferrer" className="inline-flex items-center gap-1.5 text-accent hover:underline sm:col-span-3">Interactive API documentation (OpenAPI) <ExternalLink className="size-3.5" /></a>
          </div>
        </Card>
      </div>
    </>
  );
}
