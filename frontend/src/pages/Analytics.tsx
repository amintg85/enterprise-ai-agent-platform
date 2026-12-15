import { BarChart3, Table2 } from "lucide-react";
import { useState } from "react";
import { BudgetMeter, CostByModelChart, RunsPerDayChart, TrendChart } from "../components/charts";
import { Badge, Button, Card, CardHeader, EmptyState, ErrorNotice, PageHeader, Select, Spinner, StatTile, Tabs } from "../components/ui";
import { fmtCompact, fmtDay, fmtInt, fmtMs, fmtPct, fmtUsd, humanize, plural } from "../lib/format";
import { useApi } from "../lib/hooks";
import type { Analytics } from "../lib/types";
import { Activity, Coins, Cpu, Timer } from "lucide-react";

export default function AnalyticsPage() {
  const [days, setDays] = useState(14);
  const [view, setView] = useState<"charts" | "table">("charts");
  const { data: a, error, reload } = useApi<Analytics>(`/analytics/overview?days=${days}`);

  return (
    <>
      <PageHeader eyebrow="Observability" title="Analytics" description="Volume, reliability, token usage, latency and spend, computed from execution records."
        actions={<>
          <Tabs value={view} onChange={setView} items={[{ value: "charts", label: "Charts" }, { value: "table", label: "Data table" }]} />
          <Select aria-label="Time window" value={days} onChange={(e) => setDays(Number(e.target.value))} className="w-36">
            {[7, 14, 30, 90].map((d) => <option key={d} value={d}>Last {d} days</option>)}
          </Select>
        </>} />
      <ErrorNotice error={error} onRetry={reload} />
      {!a ? <Spinner /> : (
        <div className="space-y-6">
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <StatTile label="Executions" icon={Activity} value={fmtInt(a.totals.runs)} hint={`Success rate ${fmtPct(a.totals.success_rate)}`} />
            <StatTile label="Tokens" icon={Cpu} value={fmtCompact(a.totals.tokens)} hint={`${fmtCompact(a.totals.runs ? a.totals.tokens / a.totals.runs : 0)} per run`} />
            <StatTile label="Spend" icon={Coins} value={fmtUsd(a.totals.cost_usd)} hint={`${fmtUsd(a.totals.avg_cost_per_run)} per run`} />
            <StatTile label="Latency p50 / p95" icon={Timer} value={`${fmtMs(a.totals.p50_latency_ms)}`} hint={`p95 ${fmtMs(a.totals.p95_latency_ms)}`} />
          </div>

          {view === "table" ? (
            <Card>
              <CardHeader title="Daily figures" description="The data behind every chart on this page" actions={<Table2 className="size-4 text-muted" />} />
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead><tr className="border-b border-line text-left text-xs text-muted">
                    {["Date", "Runs", "Completed", "Failed", "Tokens", "Spend"].map((h, i) => <th key={h} className={`px-5 py-2.5 font-medium ${i ? "text-right" : ""}`}>{h}</th>)}
                  </tr></thead>
                  <tbody>{a.series.map((d) => (
                    <tr key={d.date} className="border-b border-line last:border-0">
                      <td className="px-5 py-2">{fmtDay(d.date)}</td><td className="px-5 py-2 text-right tabular-nums">{d.runs}</td>
                      <td className="px-5 py-2 text-right tabular-nums">{d.completed}</td><td className="px-5 py-2 text-right tabular-nums">{d.failed}</td>
                      <td className="px-5 py-2 text-right tabular-nums">{fmtInt(d.tokens)}</td><td className="px-5 py-2 text-right tabular-nums">{fmtUsd(d.cost_usd)}</td>
                    </tr>))}</tbody>
                </table>
              </div>
            </Card>
          ) : (
            <>
              <Card>
                <CardHeader title="Executions per day" description="Stacked by outcome" />
                <div className="p-4"><RunsPerDayChart data={a.series} height={280} /></div>
              </Card>
              <div className="grid gap-6 lg:grid-cols-2">
                <Card><CardHeader title="Token usage" description="Prompt + completion tokens per day" />
                  <div className="p-4"><TrendChart data={a.series} dataKey="tokens" name="Tokens" format={(v) => fmtInt(v)} /></div></Card>
                <Card><CardHeader title="AI spend" description="Estimated USD per day" />
                  <div className="p-4"><TrendChart data={a.series} dataKey="cost_usd" name="Spend" format={(v) => fmtUsd(v)} /></div></Card>
              </div>
            </>
          )}

          <div className="grid gap-6 lg:grid-cols-3">
            <Card className="lg:col-span-2">
              <CardHeader title="Spend by model" description="Agent calls priced at each model's per-token rate" />
              <div className="p-4">{a.models.length ? <CostByModelChart data={a.models} /> : <EmptyState icon={BarChart3} title="No model usage in this window" />}</div>
            </Card>
            <Card>
              <CardHeader title="Budget" description="Month to date" />
              <div className="space-y-4 p-5">
                <BudgetMeter spent={a.budget.month_to_date_usd} budget={a.budget.monthly_budget_usd} />
                <div className="space-y-2 border-t border-line pt-4">
                  {a.status_breakdown.map((s) => (
                    <div key={s.status} className="flex items-center justify-between text-sm">
                      <span className="text-muted">{humanize(s.status)}</span><span className="font-medium tabular-nums">{s.count}</span>
                    </div>
                  ))}
                </div>
              </div>
            </Card>
          </div>

          <Card>
            <CardHeader title="Agent performance" description="Per-agent reliability, retries, latency and cost" />
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead><tr className="border-b border-line text-left text-xs text-muted">
                  {["Agent", "Model", "Calls", "Failures", "Retries", "Tokens", "p50", "p95", "Spend"].map((h, i) =>
                    <th key={h} className={`px-4 py-2.5 font-medium ${i > 1 ? "text-right" : ""}`}>{h}</th>)}
                </tr></thead>
                <tbody>{a.agents.map((ag) => (
                  <tr key={ag.agent_id} className="border-b border-line last:border-0 hover:bg-subtle/60">
                    <td className="px-4 py-2.5 font-medium">{ag.name}</td><td className="px-4 py-2.5"><Badge>{ag.model}</Badge></td>
                    <td className="px-4 py-2.5 text-right tabular-nums">{fmtInt(ag.calls)}</td>
                    <td className="px-4 py-2.5 text-right tabular-nums">{ag.failed ? <Badge tone="red">{ag.failed}</Badge> : 0}</td>
                    <td className="px-4 py-2.5 text-right tabular-nums">{ag.retries}</td>
                    <td className="px-4 py-2.5 text-right tabular-nums">{fmtCompact(ag.tokens)}</td>
                    <td className="px-4 py-2.5 text-right tabular-nums">{fmtMs(ag.p50_latency_ms)}</td>
                    <td className="px-4 py-2.5 text-right tabular-nums">{fmtMs(ag.p95_latency_ms)}</td>
                    <td className="px-4 py-2.5 text-right tabular-nums">{fmtUsd(ag.cost_usd)}</td>
                  </tr>))}</tbody>
              </table>
              {!a.agents.length && <EmptyState icon={BarChart3} title="No agent calls in this window" />}
            </div>
          </Card>
          <p className="text-xs text-muted">Generated {new Date(a.generated_at).toLocaleTimeString()}{a.cached ? " (cached, refreshes every 20s)" : ""}.
            {a.totals.simulated_runs > 0 && ` ${plural(a.totals.simulated_runs, "run")} used the simulated provider; their tokens are estimated and latency is simulated.`}
            <Button size="sm" variant="ghost" className="ml-2" onClick={reload}>Refresh</Button></p>
        </div>
      )}
    </>
  );
}
