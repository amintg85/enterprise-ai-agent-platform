import "@xyflow/react/dist/style.css";
import { addEdge, Background, Controls, MiniMap, ReactFlow, ReactFlowProvider, useEdgesState, useNodesState, useReactFlow,
  type Connection, type Edge, type Node } from "@xyflow/react";
import { AlertTriangle, ArrowLeft, CheckCircle2, Play, Save, ShieldCheck, Trash2 } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState, type DragEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { AgentsContext, edgeDefaults, fromFlow, NODE_META, nodeTypes, toFlow, type FlowData, FitOnLoad } from "../components/flow";
import { RunDialog } from "../components/RunDialog";
import { Badge, Button, ErrorNotice, Field, Input, Select, Spinner, StatusBadge, Textarea, useToast } from "../components/ui";
import { api, ApiError } from "../lib/api";
import { useAuth } from "../lib/auth";
import { timeAgo } from "../lib/format";
import { useApi } from "../lib/hooks";
import { useTheme } from "../lib/theme";
import type { Agent, Paged, RunSummary, Workflow } from "../lib/types";

const DRAG_TYPE = "application/relayops-node";
const DEFAULT_DATA: Record<string, FlowData> = {
  trigger: { label: "Trigger" },
  agent: { label: "AI agent" },
  retrieval: { label: "Search knowledge", query: "{message}", topK: 4 },
  condition: { label: "Condition", operator: "equals", field: "", value: "" },
  approval: { label: "Human approval", title: "Approve before continuing", instructions: "" },
  output: { label: "Output" },
};

function Inspector({ node, nodes, agents, readOnly, onChange, onDelete }: {
  node: Node<FlowData>; nodes: Node<FlowData>[]; agents: Agent[]; readOnly: boolean;
  onChange: (data: FlowData) => void; onDelete: () => void;
}) {
  const data = node.data;
  const set = (key: string, value: unknown) => onChange({ ...data, [key]: value });
  const meta = NODE_META[node.type ?? "agent"];
  return (
    <div className="space-y-4 p-4">
      <div className="flex items-center gap-2.5">
        <div className={`grid size-8 place-items-center rounded-lg ${meta.color}`}><meta.icon className="size-4" /></div>
        <div><div className="text-sm font-semibold">{meta.label}</div><div className="text-xs text-muted">{meta.description}</div></div>
      </div>
      <fieldset disabled={readOnly} className="space-y-4">
        <Field label="Step name"><Input value={String(data.label ?? "")} onChange={(e) => set("label", e.target.value)} /></Field>
        {node.type === "agent" && (
          <Field label="Agent" hint={agents.length ? "Agents are configured on the AI agents page." : "Create an agent first."}>
            <Select value={String(data.agentId ?? "")} onChange={(e) => set("agentId", e.target.value ? Number(e.target.value) : undefined)}>
              <option value="">Select an agent…</option>
              {agents.map((a) => <option key={a.id} value={a.id} disabled={!a.enabled}>{a.name} ({a.model}){a.enabled ? "" : " · disabled"}</option>)}
            </Select>
          </Field>
        )}
        {node.type === "retrieval" && (
          <>
            <Field label="Search query" hint="{message} is replaced with the run input."><Textarea rows={2} value={String(data.query ?? "")} onChange={(e) => set("query", e.target.value)} /></Field>
            <Field label="Passages"><Input type="number" min={1} max={10} value={Number(data.topK ?? 4)} onChange={(e) => set("topK", Number(e.target.value))} /></Field>
          </>
        )}
        {node.type === "condition" && (
          <>
            <Field label="Read output of">
              <Select value={String(data.source ?? "")} onChange={(e) => set("source", e.target.value)}>
                <option value="">Select a step…</option>
                {nodes.filter((n) => n.id !== node.id && ["agent", "retrieval"].includes(n.type ?? "")).map((n) => <option key={n.id} value={n.id}>{String(n.data.label)} ({n.id})</option>)}
              </Select>
            </Field>
            <Field label="Field" hint="Dot path into the step's output, e.g. priority or risk_score."><Input value={String(data.field ?? "")} onChange={(e) => set("field", e.target.value)} /></Field>
            <div className="grid grid-cols-2 gap-2">
              <Field label="Operator">
                <Select value={String(data.operator ?? "equals")} onChange={(e) => set("operator", e.target.value)}>
                  {["equals", "not_equals", "contains", "gt", "gte", "lt", "lte", "is_true", "exists"].map((o) => <option key={o} value={o}>{o.replace("_", " ")}</option>)}
                </Select>
              </Field>
              {!["is_true", "exists"].includes(String(data.operator)) && <Field label="Value"><Input value={String(data.value ?? "")} onChange={(e) => set("value", e.target.value)} /></Field>}
            </div>
            <p className="text-xs text-muted">Connect the green handle for the true branch and the red handle for the false branch.</p>
          </>
        )}
        {node.type === "approval" && (
          <>
            <Field label="Approval title"><Input value={String(data.title ?? "")} onChange={(e) => set("title", e.target.value)} /></Field>
            <Field label="Reviewer instructions"><Textarea rows={3} value={String(data.instructions ?? "")} onChange={(e) => set("instructions", e.target.value)} /></Field>
          </>
        )}
      </fieldset>
      <div className="border-t border-line pt-3 text-xs text-muted">Step id <code className="rounded bg-subtle px-1">{node.id}</code></div>
      {!readOnly && <Button variant="ghost" size="sm" icon={Trash2} onClick={onDelete} className="text-rose-600 hover:text-rose-700">Remove step</Button>}
    </div>
  );
}

function Builder({ workflow, agents, onSaved }: { workflow: Workflow; agents: Agent[]; onSaved: (wf: Workflow) => void }) {
  const { can } = useAuth();
  const { resolved } = useTheme();
  const toast = useToast();
  const navigate = useNavigate();
  const readOnly = !can("workflows:write");
  const initial = useMemo(() => toFlow(workflow.definition), [workflow.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const [nodes, setNodes, onNodesChange] = useNodesState<Node<FlowData>>(initial.nodes);
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>(initial.edges);
  const [meta, setMeta] = useState({ name: workflow.name, description: workflow.description, status: workflow.status });
  const [savedSnapshot, setSavedSnapshot] = useState(() => JSON.stringify({ d: fromFlow(initial.nodes, initial.edges), m: { name: workflow.name, description: workflow.description, status: workflow.status } }));
  const [issues, setIssues] = useState<string[]>(workflow.issues);
  const [saving, setSaving] = useState(false);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const wrapper = useRef<HTMLDivElement>(null);
  const flow = useReactFlow();
  const agentMap = useMemo(() => new Map(agents.map((a) => [a.id, a])), [agents]);
  const recent = useApi<Paged<RunSummary>>(`/runs?workflow_id=${workflow.id}&limit=5`);

  const definition = fromFlow(nodes, edges);
  const dirty = JSON.stringify({ d: definition, m: meta }) !== savedSnapshot;
  const selected = nodes.find((n) => n.selected);

  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => { if (dirty) e.preventDefault(); };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  const onConnect = useCallback((c: Connection) => setEdges((eds) => addEdge({ ...c, ...edgeDefaults, id: `e-${c.source}-${c.sourceHandle ?? "out"}-${c.target}`, label: c.sourceHandle ?? undefined }, eds)), [setEdges]);
  const isValidConnection = useCallback((c: Connection | Edge) => {
    if (c.source === c.target) return false;
    const target = nodes.find((n) => n.id === c.target);
    return target?.type !== "trigger";
  }, [nodes]);

  function addNode(type: string, position?: { x: number; y: number }) {
    const id = `${type}-${Math.random().toString(36).slice(2, 7)}`;
    const center = wrapper.current?.getBoundingClientRect();
    const pos = position ?? flow.screenToFlowPosition({ x: (center?.left ?? 0) + (center?.width ?? 600) / 2 - 110, y: (center?.top ?? 0) + (center?.height ?? 400) / 2 - 30 });
    setNodes((nds) => [...nds.map((n) => ({ ...n, selected: false })), { id, type, position: pos, data: { ...DEFAULT_DATA[type] }, selected: true }]);
  }
  function onDrop(e: DragEvent) {
    e.preventDefault();
    const type = e.dataTransfer.getData(DRAG_TYPE);
    if (type) addNode(type, flow.screenToFlowPosition({ x: e.clientX - 110, y: e.clientY - 28 }));
  }

  async function save(statusOverride?: Workflow["status"]) {
    setSaving(true);
    setError(null);
    const body = { ...meta, status: statusOverride ?? meta.status, definition: { ...definition, viewport: flow.getViewport() } };
    try {
      const wf = await api<Workflow>(`/workflows/${workflow.id}`, { method: "PUT", json: body });
      setIssues(wf.issues);
      setMeta({ name: wf.name, description: wf.description, status: wf.status });
      setSavedSnapshot(JSON.stringify({ d: definition, m: { name: wf.name, description: wf.description, status: wf.status } }));
      onSaved(wf);
      toast("success", `Saved "${wf.name}" (v${wf.version})`);
      return true;
    } catch (err) {
      const e = err as ApiError;
      setError(e);
      if (e.issues.length) setIssues(e.issues);
      return false;
    } finally {
      setSaving(false);
    }
  }

  async function runNow() {
    if (dirty && !(await save())) return;
    setRunning(true);
  }

  return (
    <AgentsContext.Provider value={agentMap}>
      <div className="-mx-4 -my-6 flex h-[calc(100vh-4rem)] flex-col sm:-mx-6 lg:-mx-8 lg:-my-8">
        <div className="flex flex-wrap items-center gap-3 border-b border-line bg-surface px-4 py-3">
          <Link to="/workflows" aria-label="Back to workflows" className="rounded-md p-1.5 text-muted hover:bg-subtle"><ArrowLeft className="size-4" /></Link>
          <Input aria-label="Workflow name" value={meta.name} disabled={readOnly} onChange={(e) => setMeta({ ...meta, name: e.target.value })} className="h-8 w-64 font-medium" />
          <Select aria-label="Workflow status" value={meta.status} disabled={readOnly} onChange={(e) => setMeta({ ...meta, status: e.target.value as Workflow["status"] })} className="h-8 w-32">
            <option value="draft">Draft</option><option value="active">Active</option><option value="archived">Archived</option>
          </Select>
          <Badge>v{workflow.version}</Badge>
          {dirty ? <Badge tone="amber">Unsaved changes</Badge> : <Badge tone="green" icon={CheckCircle2}>Saved</Badge>}
          {readOnly && <Badge tone="blue" icon={ShieldCheck}>Read-only</Badge>}
          <div className="ml-auto flex items-center gap-2">
            {!readOnly && <Button size="sm" icon={Save} loading={saving} disabled={!dirty} onClick={() => save()}>Save</Button>}
            {can("runs:execute") && <Button size="sm" variant="primary" icon={Play} disabled={meta.status === "archived"} onClick={runNow}>Test run</Button>}
          </div>
        </div>
        <div className="flex min-h-0 flex-1">
          {!readOnly && (
            <aside className="hidden w-56 shrink-0 overflow-y-auto border-r border-line bg-surface p-3 md:block" aria-label="Step palette">
              <p className="mb-2 px-1 text-xs font-semibold uppercase tracking-wide text-muted">Steps</p>
              <p className="mb-3 px-1 text-xs text-muted">Drag onto the canvas, or click to add.</p>
              <div className="space-y-1.5">
                {Object.entries(NODE_META).map(([type, m]) => (
                  <button key={type} draggable onDragStart={(e) => { e.dataTransfer.setData(DRAG_TYPE, type); e.dataTransfer.effectAllowed = "move"; }}
                    onClick={() => addNode(type)} className="flex w-full cursor-grab items-center gap-2.5 rounded-lg border border-line bg-surface p-2 text-left hover:border-accent/50 hover:bg-subtle active:cursor-grabbing">
                    <div className={`grid size-7 shrink-0 place-items-center rounded-md ${m.color}`}><m.icon className="size-3.5" /></div>
                    <div className="min-w-0"><div className="text-xs font-medium">{m.label}</div><div className="truncate text-[11px] text-muted">{m.description}</div></div>
                  </button>
                ))}
              </div>
            </aside>
          )}
          <div ref={wrapper} className="relative min-w-0 flex-1 bg-canvas" onDragOver={(e) => { e.preventDefault(); e.dataTransfer.dropEffect = "move"; }} onDrop={onDrop}>
            <ReactFlow nodes={nodes} edges={edges} onNodesChange={onNodesChange} onEdgesChange={onEdgesChange} onConnect={onConnect}
              isValidConnection={isValidConnection} nodeTypes={nodeTypes} minZoom={0.2} fitView fitViewOptions={{ padding: "48px", maxZoom: 1 }}
              nodesDraggable={!readOnly} nodesConnectable={!readOnly} elementsSelectable deleteKeyCode={readOnly ? null : ["Backspace", "Delete"]}
              defaultEdgeOptions={edgeDefaults}>
              <Background gap={20} size={1.2} color={resolved === "dark" ? "#263044" : "#d5dbe5"} />
              <Controls showInteractive={false} />
              <FitOnLoad padding="48px" />
              <MiniMap pannable zoomable className="!hidden lg:!block" />
            </ReactFlow>
          </div>
          <aside className="hidden w-80 shrink-0 overflow-y-auto border-l border-line bg-surface lg:block" aria-label="Inspector">
            {selected ? (
              <Inspector node={selected} nodes={nodes} agents={agents} readOnly={readOnly}
                onChange={(data) => setNodes((nds) => nds.map((n) => (n.id === selected.id ? { ...n, data } : n)))}
                onDelete={() => { setNodes((nds) => nds.filter((n) => n.id !== selected.id)); setEdges((eds) => eds.filter((e) => e.source !== selected.id && e.target !== selected.id)); }} />
            ) : (
              <div className="space-y-5 p-4">
                <Field label="Description"><Textarea rows={3} disabled={readOnly} value={meta.description} onChange={(e) => setMeta({ ...meta, description: e.target.value })} /></Field>
                <div>
                  <div className="mb-2 flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-muted">Validation</div>
                  {issues.length ? (
                    <ul className="space-y-1.5">{issues.map((i) => <li key={i} className="flex gap-2 text-xs text-amber-800 dark:text-amber-300"><AlertTriangle className="mt-0.5 size-3.5 shrink-0" />{i}</li>)}</ul>
                  ) : <p className="flex items-center gap-2 text-xs text-emerald-700 dark:text-emerald-400"><CheckCircle2 className="size-3.5" />Ready to run (as of last save)</p>}
                </div>
                <div>
                  <div className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted">Recent runs</div>
                  {recent.data?.items.length ? (
                    <ul className="space-y-1">{recent.data.items.map((r) => (
                      <li key={r.id}><button onClick={() => navigate(`/executions/${r.id}`)} className="flex w-full items-center justify-between rounded-md px-2 py-1.5 text-left text-xs hover:bg-subtle">
                        <span>#{r.id} · {timeAgo(r.created_at)}</span><StatusBadge status={r.status} /></button></li>))}</ul>
                  ) : <p className="text-xs text-muted">No runs yet.</p>}
                </div>
                <p className="text-xs text-muted">Select a step to configure it. Press Delete to remove the selected step or connection.</p>
              </div>
            )}
            {error && <div className="p-4 pt-0"><ErrorNotice error={error} /></div>}
          </aside>
        </div>
      </div>
      {running && <RunDialog workflowId={workflow.id} workflowName={meta.name} onClose={() => setRunning(false)} />}
    </AgentsContext.Provider>
  );
}

export default function WorkflowBuilderPage() {
  const { id } = useParams();
  const workflow = useApi<Workflow>(`/workflows/${id}`);
  const agents = useApi<{ items: Agent[] }>("/agents");
  if (workflow.error) return <ErrorNotice error={workflow.error} onRetry={workflow.reload} />;
  if (!workflow.data || !agents.data) return <Spinner label="Loading builder…" />;
  return (
    <ReactFlowProvider>
      <Builder key={workflow.data.id} workflow={workflow.data} agents={agents.data.items} onSaved={(wf) => workflow.setData(wf)} />
    </ReactFlowProvider>
  );
}
