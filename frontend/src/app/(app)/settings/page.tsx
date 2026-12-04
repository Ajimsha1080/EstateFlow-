"use client";

import * as React from "react";
import { Bot, Plus, Shield, UserCog } from "lucide-react";
import { api, useApi } from "@/lib/api";
import type { Role, User } from "@/lib/types";
import { fmtDateTime, label, timeAgo } from "@/lib/utils";
import { Badge, Card, CardContent, CardDescription, CardHeader, CardTitle, ErrorState, Field, Input, Modal, PageHeader, Select, Skeleton, Tabs } from "@/components/ui/primitives";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import { useSession } from "@/components/session";

interface Audit { id: number; action: string; entity_type: string | null; entity_id: number | null; user: string | null; ip_address: string | null; details: Record<string, unknown>; created_at: string }
const ROLE_DESC: Record<Role, string> = {
  admin: "Everything, incl. users and workspace settings",
  manager: "Approve content, configure workflows, test integrations, delete records, view audit log",
  agent: "Work leads, properties, conversations, appointments; run workflows",
  viewer: "Read-only access",
};

export default function SettingsPage() {
  const { user, workspace, ai, can } = useSession();
  const toast = useToast();
  const [tab, setTab] = React.useState<"workspace" | "users" | "audit">("workspace");
  const users = useApi<User[]>("/users");
  const audit = useApi<Audit[]>(tab === "audit" && can("manager") ? "/audit-logs?limit=200" : null, [tab]);
  const [name, setName] = React.useState(workspace.name);
  const [saving, setSaving] = React.useState(false);
  const [newOpen, setNewOpen] = React.useState(false);

  const saveName = async () => {
    setSaving(true);
    try { await api("/settings", { method: "PATCH", json: { name } }); toast({ kind: "success", title: "Workspace renamed", description: "Reload to update the sidebar." }); }
    catch (e) { toast({ kind: "error", title: "Save failed", description: (e as Error).message }); }
    finally { setSaving(false); }
  };

  const updateUser = async (u: User, body: Partial<User>) => {
    try { await api(`/users/${u.id}`, { method: "PATCH", json: body }); toast({ kind: "success", title: `${u.full_name} updated` }); users.reload(true); }
    catch (e) { toast({ kind: "error", title: "Update failed", description: (e as Error).message }); }
  };

  return (
    <>
      <PageHeader title="Settings" description="Workspace, team access and security audit trail." />
      <div className="mb-4"><Tabs value={tab} onChange={setTab} items={[{ value: "workspace", label: "Workspace" }, { value: "users", label: "Users & roles" }, { value: "audit", label: "Audit log" }]} /></div>

      {tab === "workspace" && (
        <div className="grid gap-4 lg:grid-cols-2">
          <Card>
            <CardHeader><div><CardTitle>Workspace</CardTitle><CardDescription>Tenant-isolated: every record is scoped to this workspace.</CardDescription></div></CardHeader>
            <CardContent className="space-y-3">
              <Field label="Name"><Input value={name} onChange={(e) => setName(e.target.value)} disabled={!can("admin")} /></Field>
              <div className="grid grid-cols-2 gap-3 text-xs">
                <div><p className="text-muted-foreground">Slug</p><p className="font-mono">{workspace.slug}</p></div>
                <div><p className="text-muted-foreground">Timezone</p><p>{workspace.timezone} (GST, UTC+4)</p></div>
                <div><p className="text-muted-foreground">Data</p><p>{workspace.is_demo ? <Badge tone="amber">DEMO DATA workspace</Badge> : "Production"}</p></div>
                <div><p className="text-muted-foreground">Signed in as</p><p>{user.full_name} · {label(user.role)}</p></div>
              </div>
              {can("admin") && <Button size="sm" onClick={saveName} loading={saving} disabled={name.trim().length < 2 || name === workspace.name}>Save</Button>}
            </CardContent>
          </Card>
          <Card>
            <CardHeader><div><CardTitle className="flex items-center gap-2"><Bot className="h-4 w-4" />AI configuration</CardTitle><CardDescription>Set via AI_PROVIDER and the provider&apos;s API key on the server.</CardDescription></div></CardHeader>
            <CardContent className="space-y-2 text-sm">
              <p>Active provider: <Badge tone={ai.live ? "green" : "slate"}>{ai.live ? `${ai.provider} (live)` : "Deterministic demo (mock)"}</Badge></p>
              <p>Embedding model: <code className="text-xs">{ai.embedding_model}</code></p>
              <p className="text-xs text-muted-foreground">
                {ai.live ? "Assistant, summaries and marketing copy call the live model with JSON-schema structured output. Failures are shown as errors — never replaced with canned answers."
                  : "No AI credentials configured: responses come from deterministic, database-grounded templates and hashing embeddings so the demo runs offline. Configure Gemini or OpenAI to switch to live models."}
              </p>
            </CardContent>
          </Card>
          <Card className="lg:col-span-2">
            <CardHeader><CardTitle className="flex items-center gap-2"><Shield className="h-4 w-4" />Security controls in place</CardTitle></CardHeader>
            <CardContent className="grid gap-2 text-xs text-muted-foreground sm:grid-cols-2">
              {["JWT sessions in httpOnly, SameSite=Strict cookies (PBKDF2-SHA256 password hashing)", "Role-based access control enforced on every API route",
                "Workspace isolation: cross-tenant lookups return 404", "Secrets only in environment variables; never returned by the API or logged (log redaction)",
                "Meta webhook X-Hub-Signature-256 and n8n HMAC-SHA256 signature verification", "Rate limiting on login, AI and webhook endpoints (Redis-backed when configured)",
                "Input validation with Pydantic on all request bodies", "Audit log of logins, data changes, exports, sends and configuration changes"].map((t) => (
                <p key={t} className="flex gap-2"><span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-emerald-500" />{t}</p>
              ))}
            </CardContent>
          </Card>
        </div>
      )}

      {tab === "users" && (
        <Card className="overflow-hidden">
          <div className="flex items-center justify-between border-b px-4 py-3">
            <p className="text-sm font-semibold">Team ({users.data?.length ?? 0})</p>
            {can("admin") && <Button size="sm" onClick={() => setNewOpen(true)}><Plus /> Add user</Button>}
          </div>
          {users.error ? <div className="p-4"><ErrorState message={users.error} /></div> : !users.data ? <Skeleton className="m-4 h-40" /> : (
            <table className="w-full text-sm">
              <thead className="bg-slate-50 text-left text-xs text-muted-foreground"><tr>{["User", "Role", "Open leads", "Last login", "Active"].map((h) => <th key={h} className="px-4 py-2.5 font-medium">{h}</th>)}</tr></thead>
              <tbody className="divide-y">
                {users.data.map((u) => (
                  <tr key={u.id}>
                    <td className="px-4 py-2.5"><p className="font-medium">{u.full_name}</p><p className="text-xs text-muted-foreground">{u.email}</p></td>
                    <td className="px-4 py-2.5">
                      {can("admin") && u.id !== user.id ? (
                        <Select className="h-8 w-32 text-xs" value={u.role} onChange={(e) => updateUser(u, { role: e.target.value as Role })} aria-label="Role">
                          {(["admin", "manager", "agent", "viewer"] as Role[]).map((r) => <option key={r} value={r}>{label(r)}</option>)}
                        </Select>
                      ) : <Badge tone="navy">{label(u.role)}</Badge>}
                    </td>
                    <td className="px-4 py-2.5 tabular-nums">{u.open_leads}</td>
                    <td className="px-4 py-2.5 text-xs text-muted-foreground">{u.last_login_at ? timeAgo(u.last_login_at) : "Never"}</td>
                    <td className="px-4 py-2.5">
                      {can("admin") && u.id !== user.id
                        ? <Button size="sm" variant="outline" onClick={() => updateUser(u, { is_active: !u.is_active })}>{u.is_active ? "Deactivate" : "Activate"}</Button>
                        : <Badge tone={u.is_active ? "green" : "slate"}>{u.is_active ? "Active" : "Inactive"}</Badge>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          <div className="grid gap-2 border-t bg-slate-50/60 p-4 text-xs sm:grid-cols-2">
            {(Object.keys(ROLE_DESC) as Role[]).map((r) => <p key={r}><UserCog className="mr-1 inline h-3 w-3" /><b>{label(r)}:</b> <span className="text-muted-foreground">{ROLE_DESC[r]}</span></p>)}
          </div>
        </Card>
      )}

      {tab === "audit" && (!can("manager") ? <ErrorState message="The audit log requires the manager role or higher." /> : (
        <Card className="overflow-hidden">
          {!audit.data ? <Skeleton className="m-4 h-64" /> : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="bg-slate-50 text-left text-xs text-muted-foreground"><tr>{["When", "User", "Action", "Entity", "IP", "Details"].map((h) => <th key={h} className="px-4 py-2.5 font-medium">{h}</th>)}</tr></thead>
                <tbody className="divide-y">
                  {audit.data.map((a) => (
                    <tr key={a.id}>
                      <td className="whitespace-nowrap px-4 py-2 text-xs">{fmtDateTime(a.created_at)}</td>
                      <td className="px-4 py-2 text-xs">{a.user ?? "—"}</td>
                      <td className="px-4 py-2"><code className="text-xs">{a.action}</code></td>
                      <td className="px-4 py-2 text-xs">{a.entity_type ? `${a.entity_type} #${a.entity_id}` : "—"}</td>
                      <td className="px-4 py-2 font-mono text-xs text-muted-foreground">{a.ip_address ?? "—"}</td>
                      <td className="max-w-xs truncate px-4 py-2 font-mono text-[11px] text-muted-foreground">{Object.keys(a.details).length ? JSON.stringify(a.details) : ""}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      ))}
      <NewUserModal open={newOpen} onClose={() => setNewOpen(false)} onSaved={() => users.reload(true)} />
    </>
  );
}

function NewUserModal(props: { open: boolean; onClose: () => void; onSaved: () => void }) {
  return props.open ? <NewUserBody {...props} /> : null;
}

function NewUserBody({ open, onClose, onSaved }: { open: boolean; onClose: () => void; onSaved: () => void }) {
  const toast = useToast();
  const [f, setF] = React.useState({ full_name: "", email: "", role: "agent", password: "" });
  const [busy, setBusy] = React.useState(false);
  const [err, setErr] = React.useState<string | null>(null);
  const save = async () => {
    setBusy(true); setErr(null);
    try { await api("/users", { method: "POST", json: f }); toast({ kind: "success", title: `${f.full_name} added` }); onSaved(); onClose(); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <Modal open={open} onClose={onClose} title="Add user" footer={<><Button variant="outline" onClick={onClose}>Cancel</Button><Button onClick={save} loading={busy}>Create user</Button></>}>
      {err && <p className="mb-3 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{err}</p>}
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Full name"><Input value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} /></Field>
        <Field label="Email"><Input type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></Field>
        <Field label="Role"><Select value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })}>{["admin", "manager", "agent", "viewer"].map((r) => <option key={r} value={r}>{label(r)}</option>)}</Select></Field>
        <Field label="Initial password" hint="Minimum 10 characters"><Input type="password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} /></Field>
      </div>
    </Modal>
  );
}
