import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, ApiError } from "../lib/api";
import type { RunSummary } from "../lib/types";
import { Button, ErrorNotice, Field, Input, Modal, Textarea, Toggle } from "./ui";

const SAMPLES = [
  "We were double charged $1,240 on invoice INV-2291. Please refund the duplicate immediately.",
  "The tracking API has returned 500 errors for 20 minutes and our warehouse is blocked. Critical!",
  "Shipment 77310 to Austin is two days late and the tracking page hasn't updated.",
  "How do I export last month's delivery report?",
];

export function RunDialog({ workflowId, workflowName, onClose }: { workflowId: number; workflowName: string; onClose: () => void }) {
  const navigate = useNavigate();
  const [message, setMessage] = useState(SAMPLES[0]);
  const [chaos, setChaos] = useState(false);
  const [failures, setFailures] = useState(1);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);

  async function start() {
    setBusy(true);
    setError(null);
    try {
      const input: Record<string, unknown> = { message };
      if (chaos) input.simulate = { transient_failures: failures };
      const run = await api<RunSummary>("/runs", { method: "POST", json: { workflow_id: workflowId, input } });
      navigate(`/executions/${run.id}`);
    } catch (err) {
      setError(err as ApiError);
      setBusy(false);
    }
  }

  return (
    <Modal open onClose={onClose} title={`Run "${workflowName}"`} description="Starts an execution you can watch step by step."
      footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" loading={busy} disabled={message.trim().length < 2} onClick={start}>Start run</Button></>}>
      <div className="space-y-4">
        <Field label="Input message" hint="Available to every step as {message}.">
          <Textarea rows={4} value={message} onChange={(e) => setMessage(e.target.value)} />
        </Field>
        <div>
          <div className="mb-1.5 text-xs font-medium">Sample requests</div>
          <div className="flex flex-wrap gap-1.5">
            {SAMPLES.map((s) => (
              <button key={s} type="button" onClick={() => setMessage(s)} className="max-w-full truncate rounded-md border border-line px-2 py-1 text-left text-xs text-muted hover:bg-subtle hover:text-fg">
                {s.slice(0, 48)}…
              </button>
            ))}
          </div>
        </div>
        <div className="rounded-lg border border-line p-3">
          <div className="flex items-center justify-between">
            <div><div className="text-sm font-medium">Inject transient provider errors</div>
              <div className="text-xs text-muted">Chaos test: each agent step fails this many times before succeeding, exercising retries.</div></div>
            <Toggle label="Inject transient errors" checked={chaos} onChange={setChaos} />
          </div>
          {chaos && <div className="mt-3 w-32"><Field label="Failures per step"><Input type="number" min={1} max={6} value={failures} onChange={(e) => setFailures(Number(e.target.value))} /></Field></div>}
        </div>
        {error && <ErrorNotice error={{ message: error.issues.length ? `${error.message}: ${error.issues.join("; ")}` : error.message }} />}
      </div>
    </Modal>
  );
}
