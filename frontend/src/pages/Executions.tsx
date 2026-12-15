import { Activity, ChevronLeft, ChevronRight, FlaskConical } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Badge, Button, Card, EmptyState, ErrorNotice, PageHeader, Select, Spinner, StatusBadge } from "../components/ui";
import { fmtCompact, fmtDateTime, fmtMs, fmtUsd } from "../lib/format";
import { useApi } from "../lib/hooks";
import type { Paged, RunSummary, Workflow } from "../lib/types";

const PAGE = 20;
const STATUSES = ["", "running", "waiting_approval", "completed", "failed", "rejected", "cancelled"];

export default function ExecutionsPage() {
  const [status, setStatus] = useState("");
  const [workflowId, setWorkflowId] = useState("");
  const [offset, setOffset] = useState(0);
  const workflows = useApi<{ items: Workflow[] }>("/workflows");
  const qs = new URLSearchParams({ limit: String(PAGE), offset: String(offset), ...(status && { status }), ...(workflowId && { workflow_id: workflowId }) });
  const runs = useApi<Paged<RunSummary>>(`/runs?${qs}`, { poll: (d) => d.items.some((r) => ["queued", "running"].includes(r.status)) });
  const total = runs.data?.total ?? 0;

  return (
    <>
      <PageHeader eyebrow="Operate" title="Executions" description="Every workflow run with its outcome, token usage, cost and latency. Open a run for its full step trace." />
      <div className="mb-4 flex flex-wrap gap-2">
        <Select aria-label="Filter by status" value={status} onChange={(e) => { setStatus(e.target.value); setOffset(0); }} className="w-48">
          {STATUSES.map((s) => <option key={s} value={s}>{s ? s.replace("_", " ") : "All statuses"}</option>)}
        </Select>
        <Select aria-label="Filter by workflow" value={workflowId} onChange={(e) => { setWorkflowId(e.target.value); setOffset(0); }} className="w-64">
          <option value="">All workflows</option>
          {workflows.data?.items.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
        </Select>
      </div>
      <ErrorNotice error={runs.error} onRetry={runs.reload} />
      <Card className="overflow-hidden">
        {!runs.data ? <Spinner /> : runs.data.items.length === 0 ? (
          <EmptyState icon={Activity} title="No executions match these filters" />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead><tr className="border-b border-line text-left text-xs text-muted">
                <th className="px-5 py-2.5 font-medium">Run</th><th className="px-3 py-2.5 font-medium">Status</th><th className="px-3 py-2.5 font-medium">Input</th>
                <th className="px-3 py-2.5 text-right font-medium">Tokens</th><th className="px-3 py-2.5 text-right font-medium">Cost</th>
                <th className="px-3 py-2.5 text-right font-medium">Latency</th><th className="px-5 py-2.5 text-right font-medium">Started</th>
              </tr></thead>
              <tbody>
                {runs.data.items.map((r) => (
                  <tr key={r.id} className="border-b border-line last:border-0 hover:bg-subtle/60">
                    <td className="px-5 py-3"><Link to={`/executions/${r.id}`} className="font-medium hover:text-accent">{r.workflow_name}</Link>
                      <div className="text-xs text-muted">#{r.id} · v{r.workflow_version} · {r.trigger}</div></td>
                    <td className="px-3 py-3"><StatusBadge status={r.status} /></td>
                    <td className="max-w-xs px-3 py-3"><div className="truncate text-muted">{String(r.input.message ?? JSON.stringify(r.input))}</div></td>
                    <td className="px-3 py-3 text-right tabular-nums">{fmtCompact(r.total_tokens)}</td>
                    <td className="px-3 py-3 text-right tabular-nums">{fmtUsd(r.cost_usd)} {r.simulated && <Badge tone="blue" icon={FlaskConical} className="ml-1">sim</Badge>}</td>
                    <td className="px-3 py-3 text-right tabular-nums">{fmtMs(r.latency_ms)}</td>
                    <td className="whitespace-nowrap px-5 py-3 text-right text-muted">{fmtDateTime(r.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <div className="flex items-center justify-between border-t border-line px-5 py-3 text-xs text-muted">
          <span>{total ? `${offset + 1}–${Math.min(offset + PAGE, total)} of ${total}` : "0 results"}</span>
          <div className="flex gap-1">
            <Button size="sm" variant="ghost" icon={ChevronLeft} disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>Previous</Button>
            <Button size="sm" variant="ghost" disabled={offset + PAGE >= total} onClick={() => setOffset(offset + PAGE)}>Next <ChevronRight className="size-4" /></Button>
          </div>
        </div>
      </Card>
    </>
  );
}
