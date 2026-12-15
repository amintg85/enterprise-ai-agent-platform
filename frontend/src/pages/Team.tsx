import { Check, Minus, UserPlus, Users } from "lucide-react";
import { useEffect, useState } from "react";
import { Badge, Button, Card, CardHeader, ErrorNotice, Field, Input, Modal, PageHeader, Select, Spinner, Toggle, useToast } from "../components/ui";
import { api, ApiError } from "../lib/api";
import { useAuth } from "../lib/auth";
import { initials, timeAgo, plural } from "../lib/format";
import { useApi } from "../lib/hooks";
import type { Organization, Role, User } from "../lib/types";

const ROLES: Role[] = ["owner", "admin", "builder", "viewer"];
const MATRIX: [string, string, Role[]][] = [
  ["View dashboards, workflows, runs", "read", ["owner", "admin", "builder", "viewer"]],
  ["Build agents, workflows, knowledge", "agents:write", ["owner", "admin", "builder"]],
  ["Execute workflows", "runs:execute", ["owner", "admin", "builder"]],
  ["Decide human approvals", "approvals:decide", ["owner", "admin"]],
  ["Manage members & workspace", "members:manage", ["owner", "admin"]],
  ["Read the audit log", "audit:read", ["owner", "admin"]],
];

export default function TeamPage() {
  const { session, can, refresh } = useAuth();
  const toast = useToast();
  const members = useApi<User[]>("/org/members");
  const org = useApi<Organization>("/org");
  const [orgForm, setOrgForm] = useState({ name: "", monthly_budget_usd: 0 });
  const [inviting, setInviting] = useState(false);
  const [invite, setInvite] = useState({ name: "", email: "", role: "viewer" as Role, password: "" });
  const [inviteError, setInviteError] = useState<ApiError | null>(null);
  const manage = can("members:manage");
  useEffect(() => { if (org.data) setOrgForm({ name: org.data.name, monthly_budget_usd: org.data.monthly_budget_usd }); }, [org.data]);

  async function updateMember(m: User, change: Partial<Pick<User, "role" | "is_active">>) {
    try { await api(`/org/members/${m.id}`, { method: "PATCH", json: change }); toast("success", `${m.name} updated`); void members.reload(); }
    catch (err) { toast("error", (err as Error).message); }
  }
  async function saveOrg() {
    try { await api("/org", { method: "PATCH", json: orgForm }); toast("success", "Workspace settings saved"); void org.reload(); void refresh(); }
    catch (err) { toast("error", (err as Error).message); }
  }
  async function sendInvite() {
    try {
      await api("/org/members", { method: "POST", json: invite });
      toast("success", `${invite.name} added as ${invite.role}`);
      setInviting(false);
      setInvite({ name: "", email: "", role: "viewer", password: "" });
      void members.reload();
    } catch (err) { setInviteError(err as ApiError); }
  }

  return (
    <>
      <PageHeader eyebrow="Administration" title="Team & access" description="Members of this organization and what each role can do. Data is isolated per organization."
        actions={manage && <Button variant="primary" icon={UserPlus} onClick={() => setInviting(true)}>Add member</Button>} />
      <div className="grid gap-6 xl:grid-cols-3">
        <Card className="xl:col-span-2">
          <CardHeader title="Members" description={members.data ? plural(members.data.length, "person", "people") : undefined} />
          <ErrorNotice error={members.error} />
          {!members.data ? <Spinner /> : (
            <ul className="divide-y divide-line">
              {members.data.map((m) => {
                const self = m.id === session?.user.id;
                const locked = self || !manage || (m.role === "owner" && session?.user.role !== "owner");
                return (
                  <li key={m.id} className={`flex flex-wrap items-center gap-3 px-5 py-3 ${m.is_active ? "" : "opacity-60"}`}>
                    <div className="grid size-9 place-items-center rounded-full bg-accent-soft text-xs font-semibold text-accent">{initials(m.name)}</div>
                    <div className="min-w-0 flex-1">
                      <div className="text-sm font-medium">{m.name} {self && <Badge>You</Badge>} {!m.is_active && <Badge tone="red">Deactivated</Badge>}</div>
                      <div className="truncate text-xs text-muted">{m.email} · last sign-in {timeAgo(m.last_login_at)}</div>
                    </div>
                    <Select aria-label={`Role for ${m.name}`} value={m.role} disabled={locked} onChange={(e) => updateMember(m, { role: e.target.value as Role })} className="h-8 w-32 capitalize">
                      {ROLES.map((r) => <option key={r} value={r} disabled={r === "owner" && session?.user.role !== "owner"}>{r}</option>)}
                    </Select>
                    <Toggle label={`Active: ${m.name}`} checked={m.is_active} disabled={locked} onChange={(v) => updateMember(m, { is_active: v })} />
                  </li>
                );
              })}
            </ul>
          )}
        </Card>
        <div className="space-y-6">
          <Card>
            <CardHeader title="Workspace" description={org.data ? `Slug ${org.data.slug}` : undefined} />
            <div className="space-y-4 p-5">
              <Field label="Organization name"><Input disabled={!can("org:manage")} value={orgForm.name} onChange={(e) => setOrgForm({ ...orgForm, name: e.target.value })} /></Field>
              <Field label="Monthly AI budget (USD)" hint="Shown against month-to-date spend on the dashboard."><Input type="number" min={0} disabled={!can("org:manage")} value={orgForm.monthly_budget_usd} onChange={(e) => setOrgForm({ ...orgForm, monthly_budget_usd: Number(e.target.value) })} /></Field>
              {can("org:manage") && <Button variant="primary" onClick={saveOrg}>Save workspace</Button>}
            </div>
          </Card>
          <Card>
            <CardHeader title="Role permissions" description="Enforced by the API on every request" />
            <div className="overflow-x-auto p-3">
              <table className="w-full text-xs">
                <thead><tr className="text-muted"><th className="p-2 text-left font-medium">Capability</th>{ROLES.map((r) => <th key={r} className="p-2 font-medium capitalize">{r}</th>)}</tr></thead>
                <tbody>{MATRIX.map(([label, key, roles]) => (
                  <tr key={key} className="border-t border-line"><td className="p-2">{label}</td>
                    {ROLES.map((r) => <td key={r} className="p-2 text-center">{roles.includes(r) ? <Check aria-label="allowed" className="mx-auto size-3.5 text-emerald-600 dark:text-emerald-400" /> : <Minus aria-label="not allowed" className="mx-auto size-3.5 text-muted" />}</td>)}</tr>))}</tbody>
              </table>
            </div>
          </Card>
        </div>
      </div>
      <Modal open={inviting} onClose={() => setInviting(false)} title="Add a member" description="Creates an account in this organization with a temporary password to share securely."
        footer={<><Button onClick={() => setInviting(false)}>Cancel</Button><Button variant="primary" icon={Users} onClick={sendInvite}>Add member</Button></>}>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Name"><Input value={invite.name} onChange={(e) => setInvite({ ...invite, name: e.target.value })} /></Field>
          <Field label="Email"><Input type="email" value={invite.email} onChange={(e) => setInvite({ ...invite, email: e.target.value })} /></Field>
          <Field label="Role"><Select value={invite.role} onChange={(e) => setInvite({ ...invite, role: e.target.value as Role })} className="capitalize">
            {ROLES.filter((r) => r !== "owner" || session?.user.role === "owner").map((r) => <option key={r} value={r}>{r}</option>)}</Select></Field>
          <Field label="Temporary password" hint="10+ chars with letters and numbers/symbols"><Input type="password" value={invite.password} onChange={(e) => setInvite({ ...invite, password: e.target.value })} /></Field>
        </div>
        {inviteError && <div className="mt-4"><ErrorNotice error={inviteError} /></div>}
      </Modal>
    </>
  );
}
