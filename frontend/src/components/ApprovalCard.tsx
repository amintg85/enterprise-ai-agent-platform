import { Check, X } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { fmtDateTime, timeAgo } from "../lib/format";
import type { Approval } from "../lib/types";
import { Badge, Button, Card, StatusBadge, Textarea, useToast } from "./ui";

export function ApprovalCard({ approval, onDecided, compact }: { approval: Approval; onDecided: () => void; compact?: boolean }) {
  const { can } = useAuth();
  const toast = useToast();
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState<"approve" | "reject" | null>(null);
  const outputs = approval.payload.outputs ?? {};
  const draft = Object.values(outputs).map((o) => o?.draft).find(Boolean) as string | undefined;
  const review = Object.values(outputs).find((o) => o && "risk_score" in o) as { risk_score?: number; flags?: string[] } | undefined;

  async function decide(decision: "approve" | "reject") {
    setBusy(decision);
    try {
      await api(`/approvals/${approval.id}/decision`, { method: "POST", json: { decision, comment: comment || null } });
      toast("success", decision === "approve" ? `Approved; run #${approval.run_id} resumed` : `Rejected run #${approval.run_id}`);
      onDecided();
    } catch (err) {
      toast("error", (err as Error).message);
    } finally {
      setBusy(null);
    }
  }

  return (
    <Card className="p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2"><h3 className="font-semibold">{approval.title}</h3><StatusBadge status={approval.status} /></div>
          {!compact && <p className="mt-0.5 text-xs text-muted"><Link to={`/executions/${approval.run_id}`} className="text-accent hover:underline">Run #{approval.run_id}</Link> · {approval.workflow_name} · requested {timeAgo(approval.requested_at)}</p>}
        </div>
        {review && (
          <div className="flex flex-wrap items-center gap-1.5">
            <Badge tone={(review.risk_score ?? 0) >= 0.5 ? "red" : "amber"}>Risk {Math.round((review.risk_score ?? 0) * 100)}%</Badge>
            {review.flags?.map((f) => <Badge key={f}>{f}</Badge>)}
          </div>
        )}
      </div>
      {approval.instructions && <p className="mt-3 rounded-lg bg-subtle px-3 py-2 text-sm">{approval.instructions}</p>}
      <div className="mt-4 grid gap-4 md:grid-cols-2">
        <div><div className="mb-1 text-xs font-medium text-muted">Original request</div>
          <p className="text-sm leading-relaxed">{String(approval.payload.input?.message ?? "-")}</p></div>
        {draft && <div><div className="mb-1 text-xs font-medium text-muted">Proposed reply</div>
          <p className="rounded-lg border border-line p-3 text-sm leading-relaxed">{draft}</p></div>}
      </div>
      {approval.status === "pending" ? (
        can("approvals:decide") ? (
          <div className="mt-4 space-y-3 border-t border-line pt-4">
            <Textarea aria-label="Reviewer comment" rows={2} placeholder="Comment (recorded in the audit log)" value={comment} onChange={(e) => setComment(e.target.value)} />
            <div className="flex justify-end gap-2">
              <Button icon={X} loading={busy === "reject"} disabled={busy !== null} onClick={() => decide("reject")}>Reject</Button>
              <Button variant="primary" icon={Check} loading={busy === "approve"} disabled={busy !== null} onClick={() => decide("approve")}>Approve and resume</Button>
            </div>
          </div>
        ) : <p className="mt-4 border-t border-line pt-3 text-xs text-muted">Only owners and admins can decide approvals.</p>
      ) : (
        <p className="mt-4 border-t border-line pt-3 text-xs text-muted">{approval.status === "cancelled" ? "Cancelled" : `${approval.status === "approved" ? "Approved" : "Rejected"} by ${approval.decided_by ?? "unknown"}`} · {fmtDateTime(approval.decided_at)}
          {approval.comment && <> · "{approval.comment}"</>}</p>
      )}
    </Card>
  );
}
