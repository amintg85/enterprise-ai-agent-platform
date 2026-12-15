import { Bot, BookOpenText, Pencil, Plus, Power, Trash2 } from "lucide-react";
import { useState } from "react";
import { Badge, Button, Card, EmptyState, ErrorNotice, Field, Input, Modal, PageHeader, Select, Spinner, Textarea, Toggle, useToast } from "../components/ui";
import { api, ApiError } from "../lib/api";
import { useAuth } from "../lib/auth";
import { fmtCompact, fmtMs, fmtUsd, humanize, timeAgo } from "../lib/format";
import { useApi } from "../lib/hooks";
import type { Agent, AgentInput, Catalog } from "../lib/types";

const BLANK: AgentInput = {
  name: "", description: "", capability: "general", provider: "anthropic", model: "claude-opus-5-5", system_prompt: "",
  use_knowledge: false, knowledge_top_k: 4, max_tokens: 16000, max_retries: 2, timeout_seconds: 60, enabled: true,
};

function AgentForm({ initial, catalog, onClose, onSaved }: { initial: Agent | null; catalog: Catalog; onClose: () => void; onSaved: () => void }) {
  const [form, setForm] = useState<AgentInput>(initial ? { ...BLANK, ...initial } : BLANK);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const toast = useToast();
  const set = <K extends keyof AgentInput>(key: K, value: AgentInput[K]) => setForm((f) => ({ ...f, [key]: value }));
  const models = catalog.models[form.provider] ?? [];

  async function save() {
    setBusy(true);
    setError(null);
    try {
      const payload = { ...form };
      if (initial) await api(`/agents/${initial.id}`, { method: "PUT", json: payload });
      else await api("/agents", { method: "POST", json: payload });
      toast("success", `Agent "${form.name}" ${initial ? "updated" : "created"}`);
      onSaved();
      onClose();
    } catch (err) {
      setError(err as ApiError);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal open wide onClose={onClose} title={initial ? `Edit ${initial.name}` : "New AI agent"}
      description="Agents are reusable workers that workflows orchestrate. Changes apply to future runs."
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={busy} onClick={save} disabled={form.name.trim().length < 2}>{initial ? "Save changes" : "Create agent"}</Button></>}>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Name"><Input value={form.name} onChange={(e) => set("name", e.target.value)} placeholder="e.g. Refund Specialist" /></Field>
        <Field label="Capability" hint={catalog.capabilities[form.capability]}>
          <Select value={form.capability} onChange={(e) => set("capability", e.target.value)}>
            {Object.keys(catalog.capabilities).map((c) => <option key={c} value={c}>{humanize(c)}</option>)}
          </Select>
        </Field>
        <div className="sm:col-span-2"><Field label="Description"><Input value={form.description} onChange={(e) => set("description", e.target.value)} placeholder="What this agent is responsible for" /></Field></div>
        <Field label="Provider" hint={catalog.providers[form.provider]?.configured ? "API key configured: live calls" : "No API key: runs use the simulator"}>
          <Select value={form.provider} onChange={(e) => { const p = e.target.value as Agent["provider"]; set("provider", p); set("model", catalog.models[p]?.[0]?.id ?? ""); }}>
            <option value="anthropic">Anthropic</option><option value="openai">OpenAI</option>
          </Select>
        </Field>
        <Field label="Model" hint={(() => { const m = models.find((x) => x.id === form.model); return m?.input_per_mtok != null ? `$${m.input_per_mtok} in / $${m.output_per_mtok} out per 1M tokens` : "Custom model id (unpriced)"; })()}>
          <Input list="model-options" value={form.model} onChange={(e) => set("model", e.target.value)} />
          <datalist id="model-options">{models.map((m) => <option key={m.id} value={m.id} />)}</datalist>
        </Field>
        <div className="sm:col-span-2"><Field label="System prompt"><Textarea rows={4} value={form.system_prompt} onChange={(e) => set("system_prompt", e.target.value)} placeholder="Role, constraints and tone for this agent" /></Field></div>
        <div className="flex items-center justify-between rounded-lg border border-line px-3 py-2.5 sm:col-span-2">
          <div><div className="text-sm font-medium">Ground answers in the knowledge base</div><div className="text-xs text-muted">Retrieves the top passages for the task input before every call.</div></div>
          <Toggle label="Use knowledge base" checked={form.use_knowledge} onChange={(v) => set("use_knowledge", v)} />
        </div>
        {form.use_knowledge && <Field label="Passages to retrieve"><Input type="number" min={1} max={10} value={form.knowledge_top_k} onChange={(e) => set("knowledge_top_k", Number(e.target.value))} /></Field>}
        <Field label="Max output tokens"><Input type="number" min={256} max={64000} value={form.max_tokens} onChange={(e) => set("max_tokens", Number(e.target.value))} /></Field>
        <Field label="Retries on transient errors" hint="Rate limits, timeouts and 5xx responses back off exponentially."><Input type="number" min={0} max={5} value={form.max_retries} onChange={(e) => set("max_retries", Number(e.target.value))} /></Field>
        <Field label="Timeout per call (seconds)"><Input type="number" min={5} max={600} value={form.timeout_seconds} onChange={(e) => set("timeout_seconds", Number(e.target.value))} /></Field>
      </div>
      {error && <div className="mt-4"><ErrorNotice error={error} /></div>}
    </Modal>
  );
}

export default function AgentsPage() {
  const { can } = useAuth();
  const toast = useToast();
  const agents = useApi<{ items: Agent[] }>("/agents");
  const catalog = useApi<Catalog>("/agents/catalog");
  const [editing, setEditing] = useState<Agent | "new" | null>(null);
  const writable = can("agents:write");

  async function toggleEnabled(agent: Agent) {
    try {
      await api(`/agents/${agent.id}`, { method: "PUT", json: { ...BLANK, ...agent, enabled: !agent.enabled } });
      toast("success", `${agent.name} ${agent.enabled ? "disabled" : "enabled"}`);
      void agents.reload();
    } catch (err) { toast("error", (err as Error).message); }
  }
  async function remove(agent: Agent) {
    if (!confirm(`Delete agent "${agent.name}"? This cannot be undone.`)) return;
    try {
      await api(`/agents/${agent.id}`, { method: "DELETE" });
      toast("success", `${agent.name} deleted`);
      void agents.reload();
    } catch (err) { toast("error", (err as Error).message); }
  }

  return (
    <>
      <PageHeader eyebrow="Build" title="AI agents" description="Configure the models, prompts, knowledge access and reliability policy for each agent."
        actions={writable && <Button variant="primary" icon={Plus} onClick={() => setEditing("new")} disabled={!catalog.data}>New agent</Button>} />
      <ErrorNotice error={agents.error} onRetry={agents.reload} />
      {!agents.data ? <Spinner /> : agents.data.items.length === 0 ? (
        <Card><EmptyState icon={Bot} title="No agents yet" description="Create an agent, then drop it into a workflow." action={writable && <Button variant="primary" icon={Plus} onClick={() => setEditing("new")}>New agent</Button>} /></Card>
      ) : (
        <div className="grid gap-4 md:grid-cols-2 2xl:grid-cols-3">
          {agents.data.items.map((agent) => (
            <Card key={agent.id} className={`flex flex-col p-5 ${agent.enabled ? "" : "opacity-60"}`}>
              <div className="flex items-start justify-between gap-3">
                <div className="flex items-center gap-3">
                  <div className="grid size-10 place-items-center rounded-xl bg-accent-soft text-accent"><Bot className="size-5" /></div>
                  <div>
                    <h3 className="font-semibold">{agent.name}</h3>
                    <div className="mt-0.5 flex flex-wrap gap-1"><Badge tone="violet">{humanize(agent.capability)}</Badge>
                      {agent.use_knowledge && <Badge tone="accent" icon={BookOpenText}>RAG</Badge>}
                      {!agent.enabled && <Badge>Disabled</Badge>}</div>
                  </div>
                </div>
                {writable && (
                  <div className="flex gap-0.5">
                    <button aria-label={`Edit ${agent.name}`} onClick={() => setEditing(agent)} className="rounded-md p-1.5 text-muted hover:bg-subtle hover:text-fg"><Pencil className="size-4" /></button>
                    <button aria-label={`${agent.enabled ? "Disable" : "Enable"} ${agent.name}`} onClick={() => toggleEnabled(agent)} className="rounded-md p-1.5 text-muted hover:bg-subtle hover:text-fg"><Power className="size-4" /></button>
                    <button aria-label={`Delete ${agent.name}`} onClick={() => remove(agent)} className="rounded-md p-1.5 text-muted hover:bg-rose-50 hover:text-rose-600 dark:hover:bg-rose-500/10"><Trash2 className="size-4" /></button>
                  </div>
                )}
              </div>
              <p className="mt-3 line-clamp-2 min-h-10 text-sm text-muted">{agent.description || "No description"}</p>
              <div className="mt-3 flex items-center gap-2 text-xs">
                <span className="rounded-md bg-subtle px-2 py-1 font-mono">{agent.provider}/{agent.model}</span>
                {catalog.data?.providers[agent.provider]?.simulated && <Badge tone="blue">Simulated</Badge>}
              </div>
              <dl className="mt-4 grid grid-cols-4 gap-2 border-t border-line pt-4 text-center">
                <div><dt className="text-[11px] text-muted">Calls</dt><dd className="text-sm font-semibold tabular-nums">{fmtCompact(agent.usage?.calls)}</dd></div>
                <div><dt className="text-[11px] text-muted">Tokens</dt><dd className="text-sm font-semibold tabular-nums">{fmtCompact(agent.usage?.tokens)}</dd></div>
                <div><dt className="text-[11px] text-muted">Avg latency</dt><dd className="text-sm font-semibold tabular-nums">{fmtMs(agent.usage?.avg_latency_ms)}</dd></div>
                <div><dt className="text-[11px] text-muted">Spend</dt><dd className="text-sm font-semibold tabular-nums">{fmtUsd(agent.usage?.cost_usd)}</dd></div>
              </dl>
              <div className="mt-3 text-xs text-muted">Retries {agent.max_retries} · timeout {agent.timeout_seconds}s · last used {timeAgo(agent.usage?.last_used_at)}</div>
            </Card>
          ))}
        </div>
      )}
      {editing && catalog.data && <AgentForm initial={editing === "new" ? null : editing} catalog={catalog.data} onClose={() => setEditing(null)} onSaved={agents.reload} />}
    </>
  );
}
