import { Activity, ArrowRight, Bot, CheckCircle2, ClipboardCheck, Coins, Cpu, FlaskConical, GitBranch, Plus, Timer } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";
import { BudgetMeter, RunsPerDayChart } from "../components/charts";
import { Badge, Button, Card, CardHeader, EmptyState, ErrorNotice, PageHeader, Spinner, StatTile, StatusBadge } from "../components/ui";
import { useAuth } from "../lib/auth";
import { fmtCompact, fmtMs, fmtPct, fmtUsd, timeAgo } from "../lib/format";
import { useApi } from "../lib/hooks";
import type { Analytics, Paged, RunSummary } from "../lib/types";

export default function Dashboard() {
  const { session, can } = useAuth();
  const navigate = useNavigate();
  const analytics = useApi<Analytics>("/analytics/overview?days=14", { poll: () => true, interval: 20000 });
  const runs = useApi<Paged<RunSummary>>("/runs?limit=6", { poll: (d) => d.items.some((r) => r.status === "running" || r.status === "queued") });
  const a = analytics.data;
  const hour = new Date().getHours();
  const greeting = hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";

  return (
    <>
      <PageHeader
        eyebrow="Operations overview"
        title={`${greeting}, ${session?.user.name.split(" ")[0]}`}
        description="Live health of your AI workflows over the last 14 days. Every figure is computed from recorded executions."
        actions={can("workflows:write") && <Button variant="primary" icon={Plus} onClick={() => navigate("/workflows?new=1")}>New workflow</Button>}
      />
      <ErrorNotice error={analytics.error} onRetry={analytics.reload} />
      {!a ? <Spinner /> : (
        <div className="space-y-6">
          {a.totals.simulated_runs > 0 && (
            <div className="flex items-start gap-3 rounded-xl border border-sky-200 bg-sky-50 px-4 py-3 text-sm text-sky-900 dark:border-sky-500/30 dark:bg-sky-500/10 dark:text-sky-100">
              <FlaskConical className="mt-0.5 size-4 shrink-0" />
              <p><span className="font-medium">{a.totals.simulated_runs} of {a.totals.runs} runs used the simulated provider</span> (no API keys configured). Token counts are
                estimated from prompt size and costs are priced at each agent's configured model rates. <Link to="/settings" className="underline">Provider settings</Link></p>
            </div>
          )}
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-3 xl:grid-cols-6">
            <StatTile label="Executions" icon={Activity} value={fmtCompact(a.totals.runs)} hint={`${a.totals.running} in progress`} />
            <StatTile label="Success rate" icon={CheckCircle2} value={fmtPct(a.totals.success_rate)} hint={`${a.totals.failed} failed · ${a.totals.rejected} rejected`} />
            <StatTile label="Tokens" icon={Cpu} value={fmtCompact(a.totals.tokens)} hint="prompt + completion" />
            <StatTile label="AI spend" icon={Coins} value={fmtUsd(a.totals.cost_usd)} hint={`${fmtUsd(a.totals.avg_cost_per_run)} per run`} />
            <StatTile label="p95 latency" icon={Timer} value={fmtMs(a.totals.p95_latency_ms)} hint={`p50 ${fmtMs(a.totals.p50_latency_ms)}`} />
            <StatTile label="Awaiting approval" icon={ClipboardCheck} value={a.inventory.pending_approvals}
              hint={<Link to="/approvals" className="text-accent hover:underline">Review queue</Link>} />
          </div>

          <div className="grid gap-6 xl:grid-cols-3">
            <Card className="xl:col-span-2">
              <CardHeader title="Executions per day" description="Outcome of every workflow run, by day started" actions={<Link to="/analytics" className="text-xs font-medium text-accent hover:underline">Full analytics</Link>} />
              <div className="p-4"><RunsPerDayChart data={a.series} /></div>
            </Card>
            <Card>
              <CardHeader title="Month-to-date spend" description="Against the workspace budget" />
              <div className="space-y-5 p-5">
                <BudgetMeter spent={a.budget.month_to_date_usd} budget={a.budget.monthly_budget_usd} />
                <div className="grid grid-cols-3 gap-3 border-t border-line pt-4 text-center">
                  <div><div className="text-lg font-semibold">{a.inventory.active_workflows}</div><div className="text-xs text-muted">Active workflows</div></div>
                  <div><div className="text-lg font-semibold">{a.inventory.agents}</div><div className="text-xs text-muted">Agents</div></div>
                  <div><div className="text-lg font-semibold">{a.inventory.documents}</div><div className="text-xs text-muted">Documents</div></div>
                </div>
              </div>
            </Card>
          </div>

          <div className="grid gap-6 xl:grid-cols-3">
            <Card className="xl:col-span-2">
              <CardHeader title="Recent executions" actions={<Link to="/executions" className="flex items-center gap-1 text-xs font-medium text-accent hover:underline">View all <ArrowRight className="size-3" /></Link>} />
              {runs.data?.items.length ? (
                <ul className="divide-y divide-line">
                  {runs.data.items.map((r) => (
                    <li key={r.id}>
                      <Link to={`/executions/${r.id}`} className="flex items-center gap-4 px-5 py-3 hover:bg-subtle/60">
                        <div className="grid size-8 place-items-center rounded-lg bg-subtle text-muted"><GitBranch className="size-4" /></div>
                        <div className="min-w-0 flex-1">
                          <div className="truncate text-sm font-medium">{r.workflow_name} <span className="text-muted">#{r.id}</span></div>
                          <div className="truncate text-xs text-muted">{String(r.input.message ?? "")}</div>
                        </div>
                        <div className="hidden text-right text-xs text-muted sm:block"><div>{fmtCompact(r.total_tokens)} tokens</div><div>{fmtUsd(r.cost_usd)}</div></div>
                        <div className="w-36 text-right"><StatusBadge status={r.status} /><div className="mt-1 text-xs text-muted">{timeAgo(r.created_at)}</div></div>
                      </Link>
                    </li>
                  ))}
                </ul>
              ) : <EmptyState icon={Activity} title="No executions yet" description="Run a workflow to see its trace here." />}
            </Card>
            <Card>
              <CardHeader title="Activity" description="Latest audited events" />
              <ul className="space-y-0 px-5 py-2">
                {a.activity.map((e) => (
                  <li key={e.id} className="flex gap-3 border-b border-line py-3 last:border-0">
                    <div className="mt-1 size-1.5 shrink-0 rounded-full bg-accent" />
                    <div className="min-w-0 text-sm">
                      <div className="text-fg">{e.summary}</div>
                      <div className="mt-0.5 text-xs text-muted">{e.actor_name} · {timeAgo(e.created_at)}</div>
                    </div>
                  </li>
                ))}
              </ul>
            </Card>
          </div>

          <Card>
            <CardHeader title="Workflow performance" description="Last 14 days" />
            {a.workflows.length ? (
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead><tr className="border-b border-line text-left text-xs text-muted">
                    <th className="px-5 py-2.5 font-medium">Workflow</th><th className="px-3 py-2.5 text-right font-medium">Runs</th>
                    <th className="px-3 py-2.5 text-right font-medium">Success</th><th className="px-3 py-2.5 text-right font-medium">p50 latency</th>
                    <th className="px-5 py-2.5 text-right font-medium">Spend</th></tr></thead>
                  <tbody>
                    {a.workflows.map((w) => (
                      <tr key={w.workflow_id} className="border-b border-line last:border-0 hover:bg-subtle/60">
                        <td className="px-5 py-3"><Link to={`/workflows/${w.workflow_id}`} className="font-medium hover:text-accent">{w.name}</Link></td>
                        <td className="px-3 py-3 text-right tabular-nums">{w.runs}</td>
                        <td className="px-3 py-3 text-right tabular-nums">{w.success_rate === null ? <Badge>n/a</Badge> : fmtPct(w.success_rate)}</td>
                        <td className="px-3 py-3 text-right tabular-nums">{fmtMs(w.p50_latency_ms)}</td>
                        <td className="px-5 py-3 text-right tabular-nums">{fmtUsd(w.cost_usd)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : <EmptyState icon={Bot} title="No workflow activity in this window" />}
          </Card>
        </div>
      )}
    </>
  );
}
