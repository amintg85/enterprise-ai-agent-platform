export type Role = "owner" | "admin" | "builder" | "viewer";
export type RunStatus = "queued" | "running" | "waiting_approval" | "completed" | "failed" | "rejected" | "cancelled";

export interface User {
  id: number; name: string; email: string; role: Role; organization_id: number; is_active: boolean;
  created_at: string; last_login_at: string | null;
}
export interface Organization {
  id: number; name: string; slug: string; plan: string; is_demo: boolean; monthly_budget_usd: number; created_at: string;
}
export interface Session { access_token: string; expires_in: number; user: User; organization: Organization; permissions: string[] }

export interface AgentUsage { calls: number; tokens: number; cost_usd: number; avg_latency_ms: number; last_used_at: string | null; failures: number }
export interface Agent {
  id: number; name: string; description: string; capability: string; provider: "anthropic" | "openai"; model: string;
  system_prompt: string; use_knowledge: boolean; knowledge_top_k: number; max_tokens: number; max_retries: number;
  timeout_seconds: number; enabled: boolean; created_at: string; updated_at: string; usage?: AgentUsage;
}
export type AgentInput = Omit<Agent, "id" | "created_at" | "updated_at" | "usage">;

export interface Catalog {
  capabilities: Record<string, string>;
  llm_mode: string;
  providers: Record<string, { configured: boolean; simulated: boolean; models: string[] }>;
  models: Record<string, { id: string; input_per_mtok: number | null; output_per_mtok: number | null }[]>;
}

export interface FlowNode { id: string; type: string; position: { x: number; y: number }; data: Record<string, unknown> }
export interface FlowEdge { id: string; source: string; target: string; sourceHandle?: string | null; label?: string }
export interface Definition { nodes: FlowNode[]; edges: FlowEdge[] }

export interface Workflow {
  id: number; name: string; description: string; status: "draft" | "active" | "archived"; definition: Definition; version: number;
  created_at: string; updated_at: string; agent_count: number; node_count: number; issues: string[];
  stats: { runs: number; completed: number; last_run_at: string | null };
}

export interface RunSummary {
  id: number; workflow_id: number; workflow_name: string | null; workflow_version: number; status: RunStatus; trigger: string;
  input: Record<string, unknown>; error: string | null; prompt_tokens: number; completion_tokens: number; total_tokens: number;
  cost_usd: number; latency_ms: number; simulated: boolean; pending_node_id: string | null; created_at: string;
  started_at: string | null; finished_at: string | null;
}
export interface RunStep {
  id: number; node_id: string; node_type: string; label: string; agent_id: number | null; provider: string | null; model: string | null;
  simulated: boolean; status: string; input: Record<string, unknown>; output: Record<string, unknown> | null; prompt_tokens: number;
  completion_tokens: number; cost_usd: number; latency_ms: number; attempts: number; error: string | null; started_at: string;
  finished_at: string | null;
}
export interface Approval {
  id: number; run_id: number; node_id: string; title: string; instructions: string; status: string; requested_at: string;
  decided_at: string | null; decided_by: string | null; comment: string | null; workflow_name: string | null;
  payload: { input?: Record<string, unknown>; outputs?: Record<string, Record<string, unknown>> };
}
export interface RunDetail extends RunSummary {
  output: { final?: string | null; artifacts?: Record<string, unknown>; path?: string[] } | null;
  definition: Definition | null; steps: RunStep[]; approvals: Approval[];
}

export interface DocumentItem {
  id: number; title: string; source: string; mime_type: string; char_count: number; chunk_count: number;
  embedding_model: string; status: string; created_at: string;
}
export interface Passage { chunk_id: number; document_id: number; document: string; content: string; score: number }

export interface AuditEvent {
  id: number; actor_id: number | null; actor_name: string; action: string; subject_type: string; subject_id: string;
  summary: string; detail: Record<string, unknown>; ip_address: string | null; request_id: string | null; created_at: string;
}

export interface Analytics {
  window_days: number; generated_at: string; cached: boolean;
  totals: {
    runs: number; completed: number; failed: number; rejected: number; waiting_approval: number; running: number;
    success_rate: number | null; tokens: number; cost_usd: number; avg_cost_per_run: number; p50_latency_ms: number;
    p95_latency_ms: number; simulated_runs: number;
  };
  budget: { monthly_budget_usd: number; month_to_date_usd: number };
  inventory: { active_workflows: number; agents: number; documents: number; pending_approvals: number };
  series: { date: string; runs: number; completed: number; failed: number; tokens: number; cost_usd: number }[];
  status_breakdown: { status: string; count: number }[];
  workflows: { workflow_id: number; name: string; runs: number; completed: number; failed: number; cost_usd: number; p50_latency_ms: number; success_rate: number | null }[];
  agents: { agent_id: number; name: string; model: string | null; calls: number; failed: number; retries: number; tokens: number; cost_usd: number; p50_latency_ms: number; p95_latency_ms: number }[];
  models: { model: string; calls: number; prompt_tokens: number; completion_tokens: number; cost_usd: number }[];
  activity: AuditEvent[];
}

export interface Paged<T> { items: T[]; total: number; limit?: number; offset?: number }
