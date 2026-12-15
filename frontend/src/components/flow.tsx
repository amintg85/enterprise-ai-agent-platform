import clsx from "clsx";
import { Bot, CheckCircle2, ClipboardCheck, Flag, GitFork, Loader2, PauseCircle, Search, XCircle, Zap, type LucideIcon } from "lucide-react";
import { createContext, useContext, useEffect } from "react";
import { Handle, MarkerType, Position, useNodesInitialized, useReactFlow, type Edge, type Node, type NodeProps } from "@xyflow/react";
import type { Agent, Definition } from "../lib/types";

export const NODE_META: Record<string, { label: string; icon: LucideIcon; color: string; description: string }> = {
  trigger: { label: "Trigger", icon: Zap, color: "text-sky-600 bg-sky-50 dark:text-sky-300 dark:bg-sky-500/10", description: "Where each run starts; receives the input payload" },
  agent: { label: "AI agent", icon: Bot, color: "text-violet-600 bg-violet-50 dark:text-violet-300 dark:bg-violet-500/10", description: "Calls an LLM agent with upstream context" },
  retrieval: { label: "Knowledge search", icon: Search, color: "text-teal-700 bg-teal-50 dark:text-teal-300 dark:bg-teal-500/10", description: "Vector search over the knowledge base" },
  condition: { label: "Condition", icon: GitFork, color: "text-amber-700 bg-amber-50 dark:text-amber-300 dark:bg-amber-500/10", description: "Branch on any upstream output" },
  approval: { label: "Human approval", icon: ClipboardCheck, color: "text-rose-600 bg-rose-50 dark:text-rose-300 dark:bg-rose-500/10", description: "Pause until a reviewer approves" },
  output: { label: "Output", icon: Flag, color: "text-emerald-700 bg-emerald-50 dark:text-emerald-300 dark:bg-emerald-500/10", description: "Final result of the run" },
};

export const AgentsContext = createContext<Map<number, Agent>>(new Map());

export type FlowData = Record<string, unknown> & { label?: string; status?: string };

const OPERATOR_TEXT: Record<string, string> = { equals: "=", not_equals: "≠", contains: "contains", gt: ">", gte: "≥", lt: "<", lte: "≤", is_true: "is true", exists: "exists" };

function subtitle(type: string, data: FlowData, agents: Map<number, Agent>): string {
  switch (type) {
    case "agent": {
      const agent = agents.get(Number(data.agentId));
      return agent ? `${agent.name} · ${agent.model}` : "Select an agent";
    }
    case "retrieval": return `Top ${data.topK ?? 4} · "${String(data.query ?? "{message}").slice(0, 28)}"`;
    case "condition": return data.source ? `${data.source}.${data.field ?? "?"} ${OPERATOR_TEXT[String(data.operator ?? "equals")]} ${["is_true", "exists"].includes(String(data.operator)) ? "" : String(data.value ?? "")}` : "Configure condition";
    case "approval": return String(data.title ?? "Reviewer sign-off");
    case "trigger": return "Manual / API";
    default: return "Run result";
  }
}

const STATUS_STYLE: Record<string, { ring: string; icon?: LucideIcon }> = {
  completed: { ring: "ring-2 ring-emerald-500/70", icon: CheckCircle2 },
  failed: { ring: "ring-2 ring-rose-500/80", icon: XCircle },
  rejected: { ring: "ring-2 ring-rose-500/80", icon: XCircle },
  running: { ring: "ring-2 ring-sky-500 running-pulse", icon: Loader2 },
  waiting: { ring: "ring-2 ring-amber-500", icon: PauseCircle },
  cancelled: { ring: "ring-2 ring-slate-400" },
};

function FlowNode({ type, data, selected }: NodeProps<Node<FlowData>>) {
  const agents = useContext(AgentsContext);
  const meta = NODE_META[type] ?? NODE_META.agent;
  const status = data.status ? STATUS_STYLE[data.status] : undefined;
  const StatusIcon = status?.icon;
  const skipped = data.status === "skipped";
  return (
    <div className={clsx("w-56 rounded-xl border bg-surface shadow-sm transition-shadow", selected ? "border-accent shadow-md" : "border-line", status?.ring, skipped && "opacity-40")}>
      {type !== "trigger" && <Handle type="target" position={Position.Left} />}
      <div className="flex items-center gap-2.5 px-3 py-2.5">
        <div className={clsx("grid size-8 shrink-0 place-items-center rounded-lg", meta.color)}><meta.icon className="size-4" /></div>
        <div className="min-w-0 flex-1">
          <div className="truncate text-[13px] font-semibold text-fg">{String(data.label ?? meta.label)}</div>
          <div className="truncate text-[11px] text-muted">{subtitle(type, data, agents)}</div>
        </div>
        {StatusIcon && <StatusIcon className={clsx("size-4 shrink-0", data.status === "running" && "animate-spin text-sky-500",
          data.status === "completed" && "text-emerald-500", (data.status === "failed" || data.status === "rejected") && "text-rose-500", data.status === "waiting" && "text-amber-500")} />}
      </div>
      {type === "condition" ? (
        <>
          <div className="flex justify-end gap-3 border-t border-line px-3 py-1 text-[10px] font-medium uppercase tracking-wide text-muted"><span>true ▲</span><span>false ▼</span></div>
          <Handle id="true" type="source" position={Position.Right} style={{ top: "38%", background: "#059669" }} />
          <Handle id="false" type="source" position={Position.Right} style={{ top: "78%", background: "#e11d48" }} />
        </>
      ) : type !== "output" && <Handle type="source" position={Position.Right} />}
    </div>
  );
}

export const nodeTypes = Object.fromEntries(Object.keys(NODE_META).map((k) => [k, FlowNode]));

export const edgeDefaults = { type: "smoothstep", markerEnd: { type: MarkerType.ArrowClosed, width: 16, height: 16 } } as const;

export function toFlow(defn: Definition | null | undefined, statuses?: Record<string, string>): { nodes: Node<FlowData>[]; edges: Edge[] } {
  const nodes = (defn?.nodes ?? []).map((n) => ({
    id: n.id, type: n.type, position: n.position ?? { x: 0, y: 0 },
    data: { ...n.data, ...(statuses ? { status: statuses[n.id] ?? "skipped" } : {}) } as FlowData,
  }));
  const edges = (defn?.edges ?? []).map((e) => ({
    ...edgeDefaults, id: e.id, source: e.source, target: e.target, sourceHandle: e.sourceHandle ?? undefined,
    label: e.sourceHandle ?? e.label, animated: Boolean(statuses && statuses[e.target] === "running"),
  }));
  return { nodes, edges };
}

export function fromFlow(nodes: Node<FlowData>[], edges: Edge[]): Definition {
  return {
    nodes: nodes.map((n) => {
      const { status: _status, ...data } = n.data;
      void _status;
      return { id: n.id, type: n.type ?? "agent", position: { x: Math.round(n.position.x), y: Math.round(n.position.y) }, data };
    }),
    edges: edges.map((e) => ({ id: e.id, source: e.source, target: e.target, sourceHandle: e.sourceHandle ?? null, ...(e.sourceHandle ? { label: e.sourceHandle } : {}) })),
  };
}

/** Re-fit the viewport once React Flow has measured the nodes (fitView on mount can run before sizes are known). */
export function FitOnLoad({ padding = "40px" }: { padding?: `${number}px` }) {
  const ready = useNodesInitialized();
  const { fitView } = useReactFlow();
  useEffect(() => { if (ready) void fitView({ padding, maxZoom: 1 }); }, [ready, fitView, padding]);
  return null;
}
