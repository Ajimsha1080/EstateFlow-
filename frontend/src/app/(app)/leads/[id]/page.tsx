"use client";

import * as React from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import {
  ArrowLeft, Bot, CalendarPlus, Check, Mail, MessageCircle, Pencil, Phone, Play, RefreshCw, Sparkles, Trash2, X,
} from "lucide-react";
import { api, useApi } from "@/lib/api";
import type { Appointment, Lead, Workflow } from "@/lib/types";
import { beds, fmtAED, fmtDateTime, label, timeAgo } from "@/lib/utils";
import { Badge, Card, CardContent, CardHeader, CardTitle, ErrorState, Select, Skeleton, Textarea } from "@/components/ui/primitives";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import { ExecutionModal, ScoreBar, StatusBadge } from "@/components/shared";
import { LEAD_STATUSES, LeadFormModal } from "@/components/lead-form";
import { AppointmentFormModal } from "@/components/appointment-form";
import { useSession } from "@/components/session";

interface Detail {
  lead: Lead;
  activities: { id: number; type: string; title: string; description: string | null; actor_type: string; details: Record<string, unknown>; created_at: string }[];
  conversations: { id: number; channel: string; mode: string; handled_by: string; last_message_at: string | null; messages: number }[];
  appointments: Appointment[];
  duplicates: { id: number; name: string; email: string | null; phone: string | null }[];
}
const ACTOR = { ai: "violet", workflow: "cyan", user: "blue", customer: "green", system: "slate" } as const;

export default function LeadDetailPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const toast = useToast();
  const { can } = useSession();
  const { data, error, loading, reload } = useApi<Detail>(`/leads/${id}`);
  const workflows = useApi<{ items: Workflow[] }>("/workflows");
  const [editOpen, setEditOpen] = React.useState(false);
  const [apptOpen, setApptOpen] = React.useState(false);
  const [busy, setBusy] = React.useState<string | null>(null);
  const [note, setNote] = React.useState("");
  const [noteType, setNoteType] = React.useState("note");
  const [execId, setExecId] = React.useState<number | null>(null);

  if (error) return <ErrorState message={error} onRetry={() => reload()} />;
  if (loading || !data) return <div className="space-y-4"><Skeleton className="h-10 w-64" /><Skeleton className="h-64 rounded-xl" /></div>;
  const l = data.lead;

  const act = async (key: string, fn: () => Promise<unknown>, ok: string) => {
    setBusy(key);
    try { await fn(); toast({ kind: "success", title: ok }); reload(true); }
    catch (e) { toast({ kind: "error", title: "Action failed", description: (e as Error).message }); }
    finally { setBusy(null); }
  };

  const runWorkflow = async (wf: Workflow) => {
    setBusy(wf.key);
    try {
      const r = await api<{ execution_id: number }>(`/workflows/${wf.id}/run`, { method: "POST", json: { entity_id: l.id } });
      setExecId(r.execution_id);
      setTimeout(() => reload(true), 800);
    } catch (e) { toast({ kind: "error", title: "Could not start workflow", description: (e as Error).message }); }
    finally { setBusy(null); }
  };

  const leadWorkflows = (workflows.data?.items ?? []).filter((w) => w.entity_type === "lead");

  return (
    <>
      <Link href="/leads" className="mb-3 inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground"><ArrowLeft className="h-3 w-3" /> All leads</Link>
      <div className="mb-6 flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-xl font-semibold">{l.name}</h1>
            <StatusBadge status={l.status} />
            {l.is_demo && <Badge tone="amber">DEMO DATA</Badge>}
          </div>
          <p className="mt-1 text-sm text-muted-foreground">
            {label(l.source)} lead · created {fmtDateTime(l.created_at)} · {l.assigned_agent ? `assigned to ${l.assigned_agent.full_name}` : "unassigned"}
          </p>
        </div>
        {can("agent") && (
          <div className="flex flex-wrap gap-2">
            <Select className="w-auto" value={l.status} aria-label="Change status"
              onChange={(e) => act("status", () => api(`/leads/${l.id}`, { method: "PATCH", json: { status: e.target.value } }), `Status → ${label(e.target.value)}`)}>
              {LEAD_STATUSES.map((s) => <option key={s} value={s}>{label(s)}</option>)}
            </Select>
            <Button variant="outline" size="sm" onClick={() => setApptOpen(true)}><CalendarPlus /> Book viewing</Button>
            <Button variant="outline" size="sm" onClick={() => setEditOpen(true)}><Pencil /> Edit</Button>
            {can("manager") && (
              <Button variant="outline" size="sm" className="text-red-700" loading={busy === "delete"} onClick={() => {
                if (confirm(`Delete ${l.name}? This cannot be undone.`)) act("delete", async () => { await api(`/leads/${l.id}`, { method: "DELETE" }); router.push("/leads"); }, "Lead deleted");
              }}><Trash2 /> Delete</Button>
            )}
          </div>
        )}
      </div>

      {data.duplicates.length > 0 && (
        <div className="mb-4 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
          Possible duplicate of {data.duplicates.map((d, i) => <span key={d.id}>{i > 0 && ", "}<Link className="font-medium underline" href={`/leads/${d.id}`}>{d.name}</Link></span>)}
          {can("manager") && data.duplicates.map((d) => (
            <Button key={d.id} size="sm" variant="outline" className="ml-3" loading={busy === `m${d.id}`}
              onClick={() => act(`m${d.id}`, () => api(`/leads/${l.id}/merge/${d.id}`, { method: "POST" }), `Merged ${d.name}`)}>Merge {d.name.split(" ")[0]} into this lead</Button>
          ))}
        </div>
      )}

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="space-y-4">
          <Card>
            <CardHeader className="pb-2"><CardTitle>Contact & requirements</CardTitle></CardHeader>
            <CardContent className="space-y-3 text-sm">
              <div className="space-y-1.5">
                <p className="flex items-center gap-2"><Mail className="h-3.5 w-3.5 text-slate-400" />{l.email ?? "—"}{l.email_opt_in && <Badge tone="green"><Check className="h-3 w-3" />consent</Badge>}</p>
                <p className="flex items-center gap-2"><Phone className="h-3.5 w-3.5 text-slate-400" />{l.phone ?? "—"}</p>
                <p className="flex items-center gap-2"><MessageCircle className="h-3.5 w-3.5 text-slate-400" />{l.whatsapp_number ?? "—"}
                  {l.whatsapp_opt_in ? <Badge tone="green"><Check className="h-3 w-3" />opt-in</Badge> : <Badge tone="slate"><X className="h-3 w-3" />no opt-in</Badge>}</p>
              </div>
              <dl className="grid grid-cols-2 gap-2 border-t pt-3 text-xs">
                {[["Budget", l.budget_min ? `${fmtAED(l.budget_min)} – ${fmtAED(l.budget_max)}` : fmtAED(l.budget_max)],
                  ["Location", l.preferred_location ?? "—"], ["Type", label(l.property_type)], ["Bedrooms", beds(l.bedrooms)],
                  ["Purpose", l.listing_type === "rent" ? "Rent" : l.listing_type === "sale" ? "Buy" : "—"],
                  ["Last contact", l.last_contact_at ? timeAgo(l.last_contact_at) : "Never"],
                  ["Next follow-up", l.next_follow_up_at ? fmtDateTime(l.next_follow_up_at) : "—"]].map(([k, v]) => (
                  <div key={k}><dt className="text-muted-foreground">{k}</dt><dd className="font-medium">{v}</dd></div>
                ))}
              </dl>
              {l.requirements && <p className="rounded-lg bg-slate-50 p-2 text-xs">{l.requirements}</p>}
              {l.notes && <p className="text-xs text-muted-foreground">Notes: {l.notes}</p>}
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-2">
              <CardTitle>Lead score</CardTitle>
              {can("agent") && <Button size="sm" variant="ghost" loading={busy === "score"} onClick={() => act("score", () => api(`/leads/${l.id}/qualify`, { method: "POST" }), "Lead re-scored")}><RefreshCw /> Re-score</Button>}
            </CardHeader>
            <CardContent>
              <div className="flex items-center gap-3"><span className="text-3xl font-semibold tabular-nums">{l.score}</span><span className="text-xs text-muted-foreground">/ 100 · qualifies at 60 with contact details</span></div>
              <div className="mt-2"><ScoreBar score={l.score} /></div>
              <ul className="mt-3 space-y-1 text-xs">
                {l.score_reasons.map((r, i) => <li key={i} className="flex justify-between gap-2"><span>{r.reason}</span><span className="font-medium tabular-nums text-emerald-700">+{r.points}</span></li>)}
                {l.score_reasons.length === 0 && <li className="text-muted-foreground">No scoring signals yet.</li>}
              </ul>
            </CardContent>
          </Card>

          {can("agent") && (
            <Card>
              <CardHeader className="pb-2"><CardTitle>Run automation on this lead</CardTitle></CardHeader>
              <CardContent className="space-y-2">
                {leadWorkflows.map((w) => (
                  <Button key={w.id} variant="outline" size="sm" className="w-full justify-start" disabled={!w.enabled} loading={busy === w.key} onClick={() => runWorkflow(w)}>
                    <Play /> {w.name}{!w.enabled && " (disabled)"}
                  </Button>
                ))}
              </CardContent>
            </Card>
          )}
        </div>

        <div className="space-y-4 lg:col-span-2">
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="flex items-center gap-2"><Sparkles className="h-4 w-4 text-violet-600" />AI summary</CardTitle>
              {can("agent") && <Button size="sm" variant="outline" loading={busy === "summary"} onClick={() => act("summary", () => api(`/leads/${l.id}/summary`, { method: "POST" }), "AI summary generated")}>
                <Bot /> {l.ai_summary ? "Regenerate" : "Generate"}</Button>}
            </CardHeader>
            <CardContent>
              {l.ai_summary ? <p className="whitespace-pre-wrap text-sm leading-relaxed">{l.ai_summary}</p>
                : <p className="text-sm text-muted-foreground">No summary yet. Generate one from the lead record and its activity history.</p>}
            </CardContent>
          </Card>

          {(data.appointments.length > 0 || data.conversations.length > 0) && (
            <div className="grid gap-4 md:grid-cols-2">
              <Card>
                <CardHeader className="pb-2"><CardTitle>Viewings</CardTitle></CardHeader>
                <CardContent className="space-y-2">
                  {data.appointments.length === 0 && <p className="text-xs text-muted-foreground">None</p>}
                  {data.appointments.map((a) => (
                    <Link key={a.id} href="/appointments" className="flex items-center justify-between gap-2 rounded-lg border px-3 py-2 text-xs hover:bg-muted">
                      <span><b>{a.property?.reference ?? "—"}</b> · {fmtDateTime(a.starts_at)}</span><StatusBadge status={a.status} />
                    </Link>
                  ))}
                </CardContent>
              </Card>
              <Card>
                <CardHeader className="pb-2"><CardTitle>Conversations</CardTitle></CardHeader>
                <CardContent className="space-y-2">
                  {data.conversations.length === 0 && <p className="text-xs text-muted-foreground">None</p>}
                  {data.conversations.map((c) => (
                    <Link key={c.id} href={c.channel === "whatsapp" ? `/whatsapp?c=${c.id}` : "/assistant"} className="flex items-center justify-between gap-2 rounded-lg border px-3 py-2 text-xs hover:bg-muted">
                      <span className="flex items-center gap-1.5">{c.channel === "whatsapp" ? <MessageCircle className="h-3.5 w-3.5 text-emerald-600" /> : <Bot className="h-3.5 w-3.5 text-violet-600" />}{label(c.channel)} · {c.messages} msgs</span>
                      {c.mode === "simulation" && <Badge tone="amber">Simulated</Badge>}
                    </Link>
                  ))}
                </CardContent>
              </Card>
            </div>
          )}

          <Card>
            <CardHeader className="pb-2"><CardTitle>Activity timeline</CardTitle></CardHeader>
            <CardContent>
              {can("agent") && (
                <form className="mb-4 space-y-2" onSubmit={(e) => {
                  e.preventDefault();
                  if (!note.trim()) return;
                  act("note", () => api(`/leads/${l.id}/activities`, { method: "POST", json: { text: note, type: noteType } }).then(() => setNote("")), "Activity logged");
                }}>
                  <Textarea rows={2} value={note} onChange={(e) => setNote(e.target.value)} placeholder="Log a call, email, meeting or note…" aria-label="Activity" />
                  <div className="flex justify-end gap-2">
                    <Select className="w-auto" value={noteType} onChange={(e) => setNoteType(e.target.value)} aria-label="Activity type">
                      <option value="note">Note</option><option value="call">Call</option><option value="email">Email</option><option value="meeting">Meeting</option>
                    </Select>
                    <Button size="sm" type="submit" loading={busy === "note"} disabled={!note.trim()}>Log activity</Button>
                  </div>
                </form>
              )}
              <ol className="relative space-y-4 border-l border-slate-200 pl-5">
                {data.activities.map((a) => (
                  <li key={a.id} className="relative">
                    <span className="absolute -left-[25px] top-1.5 h-2.5 w-2.5 rounded-full border-2 border-white bg-blue-500 ring-1 ring-slate-200" />
                    <div className="flex flex-wrap items-center gap-2">
                      <p className="text-sm font-medium">{a.title}</p>
                      <Badge tone={ACTOR[a.actor_type as keyof typeof ACTOR] ?? "slate"}>{label(a.actor_type)}</Badge>
                      <span className="text-[11px] text-muted-foreground">{fmtDateTime(a.created_at)}</span>
                    </div>
                    {a.description && <p className="mt-0.5 whitespace-pre-wrap text-xs text-muted-foreground">{a.description}</p>}
                  </li>
                ))}
              </ol>
            </CardContent>
          </Card>
        </div>
      </div>

      <LeadFormModal open={editOpen} onClose={() => setEditOpen(false)} lead={l} onSaved={() => reload(true)} />
      <AppointmentFormModal open={apptOpen} onClose={() => setApptOpen(false)} leadId={l.id} onSaved={() => reload(true)} />
      <ExecutionModal id={execId} onClose={() => { setExecId(null); reload(true); }} onRetried={setExecId} />
    </>
  );
}
