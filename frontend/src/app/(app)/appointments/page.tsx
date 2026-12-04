"use client";

import * as React from "react";
import Link from "next/link";
import { CalendarDays, ChevronLeft, ChevronRight, List, Plus } from "lucide-react";
import { api, useApi } from "@/lib/api";
import type { Appointment, User } from "@/lib/types";
import { cn, fmtDateTime, fmtTime, gstInputToISO, isoToGstInput, label } from "@/lib/utils";
import { Badge, Card, EmptyState, ErrorState, Field, Input, Modal, PageHeader, Select, Skeleton, Tabs } from "@/components/ui/primitives";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import { StatusBadge } from "@/components/shared";
import { AppointmentFormModal } from "@/components/appointment-form";
import { useSession } from "@/components/session";

const HOURS = Array.from({ length: 11 }, (_, i) => 9 + i); // 09:00–19:00 starts
const GST_MS = 4 * 3600 * 1000;
const STATUS_BG: Record<string, string> = {
  requested: "border-amber-300 bg-amber-50", confirmed: "border-emerald-300 bg-emerald-50", completed: "border-blue-300 bg-blue-50",
  cancelled: "border-slate-200 bg-slate-50 opacity-60 line-through", no_show: "border-red-300 bg-red-50",
};

/** Monday 00:00 GST of the week containing `d`, as a UTC Date. */
function weekStart(d: Date) {
  const g = new Date(d.getTime() + GST_MS);
  const dow = (g.getUTCDay() + 6) % 7;
  g.setUTCDate(g.getUTCDate() - dow);
  g.setUTCHours(0, 0, 0, 0);
  return new Date(g.getTime() - GST_MS);
}
const gstParts = (iso: string) => { const g = new Date(new Date(iso).getTime() + GST_MS); return { day: g.getUTCDay(), date: g.getUTCDate(), hour: g.getUTCHours(), min: g.getUTCMinutes() }; };

export default function AppointmentsPage() {
  const { can } = useSession();
  const [view, setView] = React.useState<"week" | "list">("week");
  const [start, setStart] = React.useState(() => weekStart(new Date()));
  const [agent, setAgent] = React.useState("");
  const [status, setStatus] = React.useState("");
  const end = new Date(start.getTime() + 7 * 86400000);
  const p = new URLSearchParams();
  if (view === "week") { p.set("start", start.toISOString()); p.set("end", end.toISOString()); }
  if (agent) p.set("agent_id", agent);
  if (status) p.set("status", status);
  const appts = useApi<Appointment[]>(`/appointments?${p}`);
  const agents = useApi<User[]>("/users");
  const [createAt, setCreateAt] = React.useState<string | null>(null);
  const [open, setOpen] = React.useState<Appointment | null>(null);

  const days = Array.from({ length: 7 }, (_, i) => new Date(start.getTime() + i * 86400000));
  const todayKey = isoToGstInput(new Date().toISOString()).slice(0, 10);

  return (
    <>
      <PageHeader title="Appointments" description="Property viewings across the team. All times in Gulf Standard Time (UTC+4)."
        actions={can("agent") && <Button size="sm" onClick={() => setCreateAt("")}><Plus /> Book viewing</Button>} />
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <Tabs value={view} onChange={setView} items={[{ value: "week", label: <><CalendarDays className="h-3.5 w-3.5" />Week</> }, { value: "list", label: <><List className="h-3.5 w-3.5" />All</> }]} />
        {view === "week" && (
          <div className="flex items-center gap-1">
            <Button size="icon" variant="outline" onClick={() => setStart(new Date(start.getTime() - 7 * 86400000))} aria-label="Previous week"><ChevronLeft /></Button>
            <Button size="sm" variant="outline" onClick={() => setStart(weekStart(new Date()))}>This week</Button>
            <Button size="icon" variant="outline" onClick={() => setStart(new Date(start.getTime() + 7 * 86400000))} aria-label="Next week"><ChevronRight /></Button>
            <span className="ml-2 text-sm font-medium">
              {new Date(start.getTime() + GST_MS).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" })} – {new Date(end.getTime() - 86400000 + GST_MS).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" })}
            </span>
          </div>
        )}
        <Select className="ml-auto w-auto" value={agent} onChange={(e) => setAgent(e.target.value)} aria-label="Agent"><option value="">All agents</option>{agents.data?.filter((a) => a.role !== "viewer").map((a) => <option key={a.id} value={a.id}>{a.full_name}</option>)}</Select>
        <Select className="w-auto" value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Status"><option value="">All statuses</option>{["requested", "confirmed", "completed", "cancelled", "no_show"].map((s) => <option key={s} value={s}>{label(s)}</option>)}</Select>
      </div>

      {appts.error ? <ErrorState message={appts.error} onRetry={() => appts.reload()} /> : !appts.data ? <Skeleton className="h-[600px] rounded-xl" /> : view === "week" ? (
        <Card className="overflow-x-auto">
          <div className="grid min-w-[840px] grid-cols-[56px_repeat(7,1fr)]">
            <div />
            {days.map((d) => {
              const g = gstParts(d.toISOString());
              const isToday = isoToGstInput(d.toISOString()).slice(0, 10) === todayKey;
              return (
                <div key={d.toISOString()} className={cn("border-b border-l px-2 py-2 text-center text-xs", isToday && "bg-blue-50")}>
                  <p className="text-muted-foreground">{new Date(d.getTime() + GST_MS).toLocaleDateString("en-GB", { weekday: "short", timeZone: "UTC" })}</p>
                  <p className={cn("text-base font-semibold", isToday && "text-primary")}>{g.date}</p>
                </div>
              );
            })}
            {HOURS.map((h) => (
              <React.Fragment key={h}>
                <div className="border-b px-2 py-1 text-right text-[11px] text-muted-foreground">{String(h).padStart(2, "0")}:00</div>
                {days.map((d) => {
                  const cellStart = new Date(d.getTime() + h * 3600000);
                  const items = appts.data!.filter((a) => {
                    const t = new Date(a.starts_at).getTime();
                    return t >= cellStart.getTime() && t < cellStart.getTime() + 3600000;
                  });
                  return (
                    <div key={d.toISOString() + h}
                      onClick={() => can("agent") && items.length === 0 && setCreateAt(isoToGstInput(cellStart.toISOString()))}
                      className={cn("min-h-14 border-b border-l p-1", can("agent") && items.length === 0 && "cursor-pointer hover:bg-blue-50/50")}>
                      {items.map((a) => (
                        <button key={a.id} onClick={(e) => { e.stopPropagation(); setOpen(a); }}
                          className={cn("mb-1 w-full rounded-md border-l-4 px-1.5 py-1 text-left text-[11px] leading-tight", STATUS_BG[a.status])}>
                          <p className="font-semibold">{fmtTime(a.starts_at)} {a.customer_name}</p>
                          <p className="truncate text-muted-foreground">{a.property?.reference ?? "—"} · {a.agent?.full_name.split(" ")[0] ?? "—"}</p>
                        </button>
                      ))}
                    </div>
                  );
                })}
              </React.Fragment>
            ))}
          </div>
          <div className="flex flex-wrap gap-3 px-4 py-2 text-[11px] text-muted-foreground">
            {Object.keys(STATUS_BG).map((s) => <span key={s} className="flex items-center gap-1"><StatusBadge status={s} /></span>)}
            <span>Click an empty slot to book.</span>
          </div>
        </Card>
      ) : appts.data.length === 0 ? <EmptyState title="No appointments" /> : (
        <Card className="overflow-hidden">
          <table className="w-full text-sm">
            <thead className="bg-slate-50 text-left text-xs text-muted-foreground">
              <tr>{["When (GST)", "Customer", "Property", "Agent", "Status", "Confirmation"].map((h) => <th key={h} className="px-4 py-2.5 font-medium">{h}</th>)}</tr>
            </thead>
            <tbody className="divide-y">
              {[...appts.data].reverse().map((a) => (
                <tr key={a.id} className="cursor-pointer hover:bg-slate-50" onClick={() => setOpen(a)}>
                  <td className="whitespace-nowrap px-4 py-2.5">{fmtDateTime(a.starts_at)}</td>
                  <td className="px-4 py-2.5">{a.customer_name}{a.is_demo && <Badge tone="amber" className="ml-2">Demo</Badge>}</td>
                  <td className="px-4 py-2.5 text-xs">{a.property ? `${a.property.reference} · ${a.property.location}` : "—"}</td>
                  <td className="px-4 py-2.5 text-xs">{a.agent?.full_name ?? "—"}</td>
                  <td className="px-4 py-2.5"><StatusBadge status={a.status} /></td>
                  <td className="px-4 py-2.5 text-xs">{a.confirmation_status ? <StatusBadge status={a.confirmation_status} /> : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}

      <AppointmentFormModal open={createAt !== null} onClose={() => setCreateAt(null)} defaultStart={createAt || undefined} onSaved={() => appts.reload(true)} />
      <AppointmentDetail a={open} agents={agents.data ?? []} canEdit={can("agent")} onClose={() => setOpen(null)} onChanged={() => { appts.reload(true); }} />
    </>
  );
}

type DetailProps = { a: Appointment | null; agents: User[]; canEdit: boolean; onClose: () => void; onChanged: () => void };

function AppointmentDetail(props: DetailProps) {
  return props.a ? <AppointmentDetailBody key={props.a.id} {...props} a={props.a} /> : null;
}

function AppointmentDetailBody({ a, agents, canEdit, onClose, onChanged }: DetailProps & { a: Appointment }) {
  const toast = useToast();
  const [when, setWhen] = React.useState(() => isoToGstInput(a.starts_at));
  const [agentId, setAgentId] = React.useState(String(a.agent_id ?? ""));
  const [busy, setBusy] = React.useState<string | null>(null);
  const [cur, setCur] = React.useState<Appointment>(a);

  const patch = async (key: string, body: Record<string, unknown>, ok: string) => {
    setBusy(key);
    try { const r = await api<Appointment>(`/appointments/${cur.id}`, { method: "PATCH", json: body }); setCur(r); toast({ kind: "success", title: ok }); onChanged(); }
    catch (e) { toast({ kind: "error", title: "Update failed", description: (e as Error).message }); }
    finally { setBusy(null); }
  };
  const confirmViaAutomation = async () => {
    setBusy("confirm");
    try {
      await api(`/appointments/${cur.id}/confirm`, { method: "POST" });
      toast({ kind: "info", title: "Appointment Automation started", description: "Checking slot, confirming and notifying — see Automation Studio." });
      setTimeout(onChanged, 800);
      onClose();
    } catch (e) { toast({ kind: "error", title: "Failed", description: (e as Error).message }); }
    finally { setBusy(null); }
  };
  const remove = async () => {
    if (!confirm("Delete this appointment?")) return;
    try { await api(`/appointments/${cur.id}`, { method: "DELETE" }); toast({ kind: "success", title: "Appointment deleted" }); onChanged(); onClose(); }
    catch (e) { toast({ kind: "error", title: "Delete failed", description: (e as Error).message }); }
  };
  const active = ["requested", "confirmed"].includes(cur.status);

  return (
    <Modal open={!!a} onClose={onClose} title={`Viewing — ${cur.customer_name}`} description={`${fmtDateTime(cur.starts_at)} GST`}
      footer={canEdit ? <Button variant="ghost" className="mr-auto text-red-700" onClick={remove}>Delete</Button> : undefined}>
      <div className="space-y-4 text-sm">
        <div className="flex flex-wrap items-center gap-2">
          <StatusBadge status={cur.status} />
          {cur.confirmation_status && <span className="text-xs text-muted-foreground">Confirmation: <StatusBadge status={cur.confirmation_status} /></span>}
          {cur.is_demo && <Badge tone="amber">DEMO DATA</Badge>}
        </div>
        <dl className="grid grid-cols-2 gap-3 text-xs">
          <div><dt className="text-muted-foreground">Property</dt><dd className="font-medium">{cur.property ? <Link className="hover:text-primary" href={`/properties/${cur.property.id}`}>{cur.property.reference} — {cur.property.title}</Link> : "—"}</dd></div>
          <div><dt className="text-muted-foreground">Lead</dt><dd className="font-medium">{cur.lead ? <Link className="hover:text-primary" href={`/leads/${cur.lead.id}`}>{cur.lead.name}</Link> : "—"}</dd></div>
          <div><dt className="text-muted-foreground">Phone</dt><dd>{cur.customer_phone ?? "—"}</dd></div>
          <div><dt className="text-muted-foreground">Email</dt><dd>{cur.customer_email ?? "—"}</dd></div>
          {cur.notes && <div className="col-span-2"><dt className="text-muted-foreground">Notes</dt><dd>{cur.notes}</dd></div>}
        </dl>
        {canEdit && (
          <>
            <div className="flex flex-wrap gap-2 border-t pt-4">
              {cur.status === "requested" && <Button size="sm" onClick={confirmViaAutomation} loading={busy === "confirm"}>Confirm via automation</Button>}
              {active && <Button size="sm" variant="outline" loading={busy === "completed"} onClick={() => patch("completed", { status: "completed" }, "Marked completed")}>Mark completed</Button>}
              {active && <Button size="sm" variant="outline" loading={busy === "no_show"} onClick={() => patch("no_show", { status: "no_show" }, "Marked no-show")}>No-show</Button>}
              {active && <Button size="sm" variant="outline" className="text-red-700" loading={busy === "cancelled"} onClick={() => patch("cancelled", { status: "cancelled" }, "Appointment cancelled")}>Cancel</Button>}
            </div>
            {active && (
              <div className="grid gap-2 border-t pt-4 sm:grid-cols-[1fr_1fr_auto] sm:items-end">
                <Field label="Reschedule (GST)"><Input type="datetime-local" value={when} onChange={(e) => setWhen(e.target.value)} /></Field>
                <Field label="Agent"><Select value={agentId} onChange={(e) => setAgentId(e.target.value)}>{agents.filter((x) => x.role !== "viewer").map((x) => <option key={x.id} value={x.id}>{x.full_name}</option>)}</Select></Field>
                <Button size="sm" loading={busy === "resched"} onClick={() => patch("resched", { starts_at: gstInputToISO(when), agent_id: Number(agentId) }, "Appointment updated")}>Save</Button>
              </div>
            )}
          </>
        )}
      </div>
    </Modal>
  );
}
