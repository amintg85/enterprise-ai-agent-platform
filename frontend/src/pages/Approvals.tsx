import { ClipboardCheck } from "lucide-react";
import { useState } from "react";
import { ApprovalCard } from "../components/ApprovalCard";
import { Card, EmptyState, ErrorNotice, PageHeader, Spinner, Tabs } from "../components/ui";
import { useApi } from "../lib/hooks";
import type { Approval } from "../lib/types";

export default function ApprovalsPage() {
  const [tab, setTab] = useState<"pending" | "approved" | "rejected" | "all">("pending");
  const { data, error, reload } = useApi<{ items: Approval[] }>(`/approvals?status=${tab}`, { poll: () => tab === "pending", interval: 10000 });
  return (
    <>
      <PageHeader eyebrow="Operate" title="Approvals" description="Human-in-the-loop checkpoints. Runs pause at approval steps until an owner or admin decides; approving resumes the run from where it stopped." />
      <div className="mb-4"><Tabs value={tab} onChange={setTab} items={[{ value: "pending", label: "Pending" }, { value: "approved", label: "Approved" }, { value: "rejected", label: "Rejected" }, { value: "all", label: "All" }]} /></div>
      <ErrorNotice error={error} onRetry={reload} />
      {!data ? <Spinner /> : data.items.length === 0 ? (
        <Card><EmptyState icon={ClipboardCheck} title={tab === "pending" ? "Nothing waiting for review" : "No approvals here yet"}
          description={tab === "pending" ? "When a workflow reaches a human-approval step, it appears here." : undefined} /></Card>
      ) : (
        <div className="space-y-4">{data.items.map((a) => <ApprovalCard key={a.id} approval={a} onDecided={reload} />)}</div>
      )}
    </>
  );
}
