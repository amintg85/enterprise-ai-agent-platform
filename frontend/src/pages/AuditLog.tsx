import { ChevronLeft, ChevronRight, ScrollText } from "lucide-react";
import { Fragment, useState } from "react";
import { Badge, Button, Card, EmptyState, ErrorNotice, JsonView, PageHeader, Select, Spinner } from "../components/ui";
import { fmtDateTime } from "../lib/format";
import { useApi } from "../lib/hooks";
import type { AuditEvent, Paged } from "../lib/types";

const PAGE = 30;
const FILTERS = [["", "All events"], ["auth", "Authentication"], ["run", "Executions"], ["approval", "Approvals"], ["workflow", "Workflows"],
  ["agent", "Agents"], ["knowledge", "Knowledge"], ["member", "Members"], ["org", "Organization"]];

export default function AuditLogPage() {
  const [action, setAction] = useState("");
  const [offset, setOffset] = useState(0);
  const [open, setOpen] = useState<number | null>(null);
  const { data, error, reload } = useApi<Paged<AuditEvent>>(`/audit?limit=${PAGE}&offset=${offset}${action ? `&action=${action}` : ""}`);
  const total = data?.total ?? 0;
  return (
    <>
      <PageHeader eyebrow="Governance" title="Audit log" description="Append-only record of sign-ins, configuration changes, executions and approval decisions, with actor, IP and request ID." />
      <div className="mb-4"><Select aria-label="Filter events" value={action} onChange={(e) => { setAction(e.target.value); setOffset(0); }} className="w-56">
        {FILTERS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</Select></div>
      <ErrorNotice error={error} onRetry={reload} />
      <Card className="overflow-hidden">
        {!data ? <Spinner /> : data.items.length === 0 ? <EmptyState icon={ScrollText} title="No events" /> : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead><tr className="border-b border-line text-left text-xs text-muted">
                <th className="px-5 py-2.5 font-medium">Time</th><th className="px-3 py-2.5 font-medium">Actor</th><th className="px-3 py-2.5 font-medium">Action</th>
                <th className="px-3 py-2.5 font-medium">Summary</th><th className="px-5 py-2.5 font-medium">Request</th></tr></thead>
              <tbody>{data.items.map((e) => (
                <Fragment key={e.id}>
                  <tr onClick={() => setOpen(open === e.id ? null : e.id)} className="cursor-pointer border-b border-line hover:bg-subtle/60">
                    <td className="whitespace-nowrap px-5 py-2.5 text-muted">{fmtDateTime(e.created_at)}</td>
                    <td className="whitespace-nowrap px-3 py-2.5">{e.actor_name}</td>
                    <td className="px-3 py-2.5"><Badge tone={e.action.includes("failed") || e.action.includes("reject") ? "red" : e.action.startsWith("approval") ? "amber" : "neutral"}>{e.action}</Badge></td>
                    <td className="px-3 py-2.5">{e.summary}</td>
                    <td className="px-5 py-2.5 font-mono text-[11px] text-muted">{e.request_id?.slice(0, 10) ?? "-"}</td>
                  </tr>
                  {open === e.id && <tr className="border-b border-line bg-subtle/40"><td colSpan={5} className="px-5 py-3">
                    <div className="mb-2 text-xs text-muted">Subject {e.subject_type} #{e.subject_id} · IP {e.ip_address ?? "n/a"} · request {e.request_id ?? "n/a"}</div>
                    <JsonView value={e.detail} /></td></tr>}
                </Fragment>
              ))}</tbody>
            </table>
          </div>
        )}
        <div className="flex items-center justify-between border-t border-line px-5 py-3 text-xs text-muted">
          <span>{total ? `${offset + 1}–${Math.min(offset + PAGE, total)} of ${total}` : "0 events"}</span>
          <div className="flex gap-1">
            <Button size="sm" variant="ghost" icon={ChevronLeft} disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>Previous</Button>
            <Button size="sm" variant="ghost" disabled={offset + PAGE >= total} onClick={() => setOffset(offset + PAGE)}>Next <ChevronRight className="size-4" /></Button>
          </div>
        </div>
      </Card>
    </>
  );
}
