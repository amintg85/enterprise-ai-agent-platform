import "@xyflow/react/dist/style.css";
import { Background, Controls, ReactFlow, ReactFlowProvider } from "@xyflow/react";
import clsx from "clsx";
import { ArrowLeft, ChevronDown, Coins, Cpu, FlaskConical, RotateCcw, Timer, XCircle } from "lucide-react";
import { useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ApprovalCard } from "../components/ApprovalCard";
import { AgentsContext, NODE_META, nodeTypes, toFlow, FitOnLoad } from "../components/flow";
import { Badge, Button, Card, CardHeader, ErrorNotice, JsonView, PageHeader, Spinner, StatTile, StatusBadge, useToast } from "../components/ui";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { fmtDateTime, fmtInt, fmtMs, fmtUsd } from "../lib/format";
import { useApi } from "../lib/hooks";
import { useTheme } from "../lib/theme";
import type { Agent, RunDetail, RunStep, RunSummary } from "../lib/types";

const LIVE = ["queued", "running"];

function StepRow({ step }: { step: RunStep }) {
  const [open, setOpen] = useState(step.status === "failed");
  const meta = NODE_META[step.node_type] ?? NODE_META.agent;
  return (
    <li className="border-b border-line last:border-0">
      <button onClick={() => setOpen(!open)} aria-expanded={open} className="flex w-full items-center gap-3 px-5 py-3 text-left hover:bg-subtle/60">
        <div className={`grid size-8 shrink-0 place-items-center rounded-lg ${meta.color}`}><meta.icon className="size-4" /></div>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2 text-sm font-medium">{step.label}
            {step.model && <Badge>{step.model}</Badge>}{step.simulated && <Badge tone="blue" icon={FlaskConical}>simulated</Badge>}
            {step.attempts > 1 && <Badge tone="amber">{step.attempts} attempts</Badge>}</div>
          <div className="text-xs text-muted">{meta.label} · {fmtDateTime(step.started_at)}</div>
        </div>
        <div className="hidden text-right text-xs tabular-nums text-muted sm:block">
          {step.node_type === "agent" && <div>{fmtInt(step.prompt_tokens + step.completion_tokens)} tok · {fmtUsd(step.cost_usd)}</div>}
          <div>{step.latency_ms ? fmtMs(step.latency_ms) : ""}</div>
        </div>
        <StatusBadge status={step.status} />
        <ChevronDown className={clsx("size-4 text-muted transition-transform", open && "rotate-180")} />
      </button>
      {open && (
        <div className="grid gap-3 bg-subtle/40 px-5 pb-4 pt-1 lg:grid-cols-2">
          {step.error && <div className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-xs text-rose-800 lg:col-span-2 dark:border-rose-500/30 dark:bg-rose-500/10 dark:text-rose-200">{step.error}</div>}
          <div><div className="mb-1 text-xs font-medium text-muted">Input</div><JsonView value={step.input} /></div>
          <div><div className="mb-1 text-xs font-medium text-muted">Output</div><JsonView value={step.output} /></div>
          {step.node_type === "agent" && <p className="text-xs text-muted lg:col-span-2">Prompt {fmtInt(step.prompt_tokens)} tokens · completion {fmtInt(step.completion_tokens)} tokens · {step.provider}</p>}
        </div>
      )}
    </li>
  );
}

export default function ExecutionDetailPage() {
  const { id } = useParams();
  const { can } = useAuth();
  const { resolved } = useTheme();
  const toast = useToast();
  const navigate = useNavigate();
  const run = useApi<RunDetail>(`/runs/${id}`, { poll: (d) => LIVE.includes(d.status), interval: 900 });
  const agents = useApi<{ items: Agent[] }>("/agents");
  const agentMap = useMemo(() => new Map((agents.data?.items ?? []).map((a) => [a.id, a])), [agents.data]);
  const r = run.data;
  const statuses = useMemo(() => Object.fromEntries((r?.steps ?? []).map((s) => [s.node_id, s.status])), [r]);
  const flow = useMemo(() => toFlow(r?.definition, statuses), [r?.definition, statuses]);

  async function retry() {
    try {
      const next = await api<RunSummary>(`/runs/${id}/retry`, { method: "POST" });
      navigate(`/executions/${next.id}`);
    } catch (err) { toast("error", (err as Error).message); }
  }
  async function cancel() {
    try { await api(`/runs/${id}/cancel`, { method: "POST" }); toast("success", "Run cancelled"); void run.reload(); }
    catch (err) { toast("error", (err as Error).message); }
  }

  if (run.error) return <ErrorNotice error={run.error} onRetry={run.reload} />;
  if (!r) return <Spinner />;
  const pending = r.approvals.find((a) => a.status === "pending");

  return (
    <>
      <Link to="/executions" className="mb-3 inline-flex items-center gap-1 text-sm text-muted hover:text-fg"><ArrowLeft className="size-4" />Executions</Link>
      <PageHeader title={`${r.workflow_name} · run #${r.id}`}
        description={<span className="flex flex-wrap items-center gap-2"><StatusBadge status={r.status} /><span>v{r.workflow_version} · {r.trigger} · started {fmtDateTime(r.started_at ?? r.created_at)}{r.finished_at && ` · finished ${fmtDateTime(r.finished_at)}`}</span>
          {r.simulated && <Badge tone="blue" icon={FlaskConical}>Simulated provider</Badge>}</span>}
        actions={<>
          {r.status === "waiting_approval" && can("runs:execute") && <Button icon={XCircle} onClick={cancel}>Cancel run</Button>}
          {["completed", "failed", "rejected", "cancelled"].includes(r.status) && can("runs:execute") && <Button icon={RotateCcw} onClick={retry}>Run again</Button>}
          <Button onClick={() => navigate(`/workflows/${r.workflow_id}`)}>Open workflow</Button>
        </>} />

      <div className="space-y-6">
        {r.error && <ErrorNotice error={{ message: r.error }} />}
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <StatTile label="Steps executed" icon={Cpu} value={r.steps.length} hint={`${r.steps.filter((s) => s.node_type === "agent").length} agent calls`} />
          <StatTile label="Tokens" icon={Cpu} value={fmtInt(r.total_tokens)} hint={`${fmtInt(r.prompt_tokens)} in · ${fmtInt(r.completion_tokens)} out`} />
          <StatTile label="Cost" icon={Coins} value={fmtUsd(r.cost_usd)} hint="priced at model list rates" />
          <StatTile label="Processing time" icon={Timer} value={fmtMs(r.latency_ms)} hint="sum of step latencies" />
        </div>

        {pending && <ApprovalCard approval={{ ...pending, workflow_name: r.workflow_name }} compact onDecided={run.reload} />}

        <div className="grid gap-6 xl:grid-cols-5">
          <Card className="overflow-hidden xl:col-span-3">
            <CardHeader title="Execution graph" description="Highlighted by step status; faded steps were not on this run's path" />
            <div className="h-[380px] bg-canvas">
              <AgentsContext.Provider value={agentMap}>
                <ReactFlowProvider>
                  <ReactFlow nodes={flow.nodes} edges={flow.edges} nodeTypes={nodeTypes} minZoom={0.2} fitView fitViewOptions={{ padding: "32px", maxZoom: 1 }}
                    nodesDraggable={false} nodesConnectable={false} elementsSelectable={false}>
                    <Background gap={20} size={1.2} color={resolved === "dark" ? "#263044" : "#d5dbe5"} />
                    <Controls showInteractive={false} />
              <FitOnLoad padding="32px" />
                  </ReactFlow>
                </ReactFlowProvider>
              </AgentsContext.Provider>
            </div>
          </Card>
          <Card className="xl:col-span-2">
            <CardHeader title="Result" description={r.status === "completed" ? "Final output of the run" : "Available when the run completes"} />
            <div className="space-y-4 p-5">
              <div><div className="mb-1 text-xs font-medium text-muted">Input</div><p className="text-sm leading-relaxed">{String(r.input.message ?? JSON.stringify(r.input))}</p></div>
              {r.output?.final ? (
                <div><div className="mb-1 text-xs font-medium text-muted">Final output</div><p className="rounded-lg border border-line bg-subtle/50 p-3 text-sm leading-relaxed">{r.output.final}</p></div>
              ) : LIVE.includes(r.status) ? <Spinner label="Executing…" /> : null}
              {r.output?.path && <div className="text-xs text-muted">Path: {r.output.path.join(" → ")}</div>}
            </div>
          </Card>
        </div>

        <Card>
          <CardHeader title="Step trace" description="Inputs, outputs, retries, tokens, cost and latency for every step" />
          <ul>{r.steps.map((s) => <StepRow key={s.id} step={s} />)}</ul>
        </Card>
        {r.approvals.filter((a) => a.status !== "pending").map((a) => <ApprovalCard key={a.id} approval={{ ...a, workflow_name: r.workflow_name }} compact onDecided={run.reload} />)}
      </div>
    </>
  );
}
