import { Copy, GitBranch, Plus, Search } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { Badge, Button, Card, EmptyState, ErrorNotice, Field, Input, Modal, PageHeader, Spinner, StatusBadge, Tabs, Textarea, useToast } from "../components/ui";
import { api, ApiError } from "../lib/api";
import { useAuth } from "../lib/auth";
import { timeAgo } from "../lib/format";
import { useApi } from "../lib/hooks";
import type { Workflow } from "../lib/types";

const STARTER = {
  nodes: [
    { id: "trigger", type: "trigger", position: { x: 0, y: 120 }, data: { label: "Request received" } },
    { id: "output", type: "output", position: { x: 520, y: 120 }, data: { label: "Deliver result" } },
  ],
  edges: [],
};

export default function WorkflowsPage() {
  const { can } = useAuth();
  const navigate = useNavigate();
  const toast = useToast();
  const [params, setParams] = useSearchParams();
  const { data, error, reload } = useApi<{ items: Workflow[] }>("/workflows");
  const [filter, setFilter] = useState<"all" | "active" | "draft" | "archived">("all");
  const [query, setQuery] = useState("");
  const [creating, setCreating] = useState(false);
  const [form, setForm] = useState({ name: "", description: "" });
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState<ApiError | null>(null);

  useEffect(() => { if (params.get("new") && can("workflows:write")) { setCreating(true); setParams({}, { replace: true }); } }, [params, setParams, can]);

  const items = useMemo(() => (data?.items ?? []).filter((w) => (filter === "all" || w.status === filter) &&
    (w.name + w.description).toLowerCase().includes(query.toLowerCase())), [data, filter, query]);
  const count = (s: string) => data?.items.filter((w) => w.status === s).length ?? 0;

  async function create() {
    setBusy(true);
    try {
      const wf = await api<Workflow>("/workflows", { method: "POST", json: { ...form, status: "draft", definition: STARTER } });
      navigate(`/workflows/${wf.id}`);
    } catch (err) { setFormError(err as ApiError); } finally { setBusy(false); }
  }
  async function duplicate(wf: Workflow) {
    try {
      const copy = await api<Workflow>(`/workflows/${wf.id}/duplicate`, { method: "POST" });
      toast("success", `Created "${copy.name}"`);
      void reload();
    } catch (err) { toast("error", (err as Error).message); }
  }

  return (
    <>
      <PageHeader eyebrow="Build" title="Workflows" description="Visual multi-agent automations. Open one to edit it in the builder, test it, and inspect its runs."
        actions={can("workflows:write") && <Button variant="primary" icon={Plus} onClick={() => setCreating(true)}>New workflow</Button>} />
      <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <Tabs value={filter} onChange={setFilter} items={[{ value: "all", label: "All", count: data?.items.length ?? 0 }, { value: "active", label: "Active", count: count("active") },
          { value: "draft", label: "Drafts", count: count("draft") }, { value: "archived", label: "Archived", count: count("archived") }]} />
        <div className="relative sm:w-72"><Search className="pointer-events-none absolute left-3 top-2.5 size-4 text-muted" />
          <Input aria-label="Search workflows" placeholder="Search workflows" value={query} onChange={(e) => setQuery(e.target.value)} className="pl-9" /></div>
      </div>
      <ErrorNotice error={error} onRetry={reload} />
      {!data ? <Spinner /> : items.length === 0 ? (
        <Card><EmptyState icon={GitBranch} title={data.items.length ? "No workflows match" : "No workflows yet"} description="Workflows chain agents, knowledge retrieval, conditions and human approvals."
          action={can("workflows:write") && !data.items.length && <Button variant="primary" icon={Plus} onClick={() => setCreating(true)}>Create workflow</Button>} /></Card>
      ) : (
        <Card className="overflow-hidden">
          <ul className="divide-y divide-line">
            {items.map((wf) => (
              <li key={wf.id} className="flex flex-col gap-3 px-5 py-4 hover:bg-subtle/50 sm:flex-row sm:items-center">
                <Link to={`/workflows/${wf.id}`} className="flex min-w-0 flex-1 items-center gap-4">
                  <div className="grid size-10 shrink-0 place-items-center rounded-xl bg-accent-soft text-accent"><GitBranch className="size-5" /></div>
                  <div className="min-w-0">
                    <div className="flex items-center gap-2"><span className="truncate font-medium">{wf.name}</span><StatusBadge status={wf.status} /><Badge>v{wf.version}</Badge>
                      {wf.issues.length > 0 && <Badge tone="amber">{wf.issues.length} issue{wf.issues.length > 1 ? "s" : ""}</Badge>}</div>
                    <p className="mt-0.5 truncate text-sm text-muted">{wf.description || "No description"}</p>
                  </div>
                </Link>
                <div className="flex items-center gap-6 text-xs text-muted sm:justify-end">
                  <div><span className="font-semibold text-fg">{wf.agent_count}</span> agents · <span className="font-semibold text-fg">{wf.node_count}</span> steps</div>
                  <div className="w-32"><span className="font-semibold text-fg">{wf.stats.runs}</span> runs · {timeAgo(wf.stats.last_run_at)}</div>
                  {can("workflows:write") && <button aria-label={`Duplicate ${wf.name}`} title="Duplicate" onClick={() => duplicate(wf)} className="rounded-md p-1.5 hover:bg-subtle hover:text-fg"><Copy className="size-4" /></button>}
                </div>
              </li>
            ))}
          </ul>
        </Card>
      )}
      <Modal open={creating} onClose={() => setCreating(false)} title="New workflow" description="Starts as a draft with a trigger and an output; add steps in the builder."
        footer={<><Button onClick={() => setCreating(false)}>Cancel</Button><Button variant="primary" loading={busy} disabled={form.name.trim().length < 2} onClick={create}>Create and open builder</Button></>}>
        <div className="space-y-4">
          <Field label="Name"><Input autoFocus value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="e.g. Invoice dispute resolution" /></Field>
          <Field label="Description"><Textarea rows={3} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></Field>
          <ErrorNotice error={formError} />
        </div>
      </Modal>
    </>
  );
}
