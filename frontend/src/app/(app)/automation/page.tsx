"use client";

import * as React from "react";
import {
  ArrowRight, CalendarClock, CheckCircle2, ChevronRight, Cpu, FileJson, Play, RotateCcw, Webhook, XCircle, Zap,
} from "lucide-react";
import { api, useApi } from "@/lib/api";
import type { Appointment, Execution, Lead, Paged, Property, Workflow } from "@/lib/types";
import { cn, fmtDateTime, label, timeAgo } from "@/lib/utils";
import { Badge, Card, CardContent, CardHeader, CardTitle, EmptyState, ErrorState, Field, Modal, PageHeader, Select, Skeleton, Switch, Tabs } from "@/components/ui/primitives";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import { EngineBadge, ExecutionModal, StatusBadge } from "@/components/shared";
import { useSession } from "@/components/session";

interface WfList { engine: { n8n_configured: boolean; n8n_base_url_set: boolean; shared_secret_set: boolean; default_engine: string }; items: Workflow[] }
interface Template { key: string; name: string; description: string; trigger_event: string; steps: { id: string; name: string }[]; n8n_export: string }

export default function AutomationPage() {
  const { can } = useSession();
  const toast = useToast();
  const wfs = useApi<WfList>("/workflows");
  const [tab, setTab] = React.useState<"workflows" | "history" | "templates">("workflows");
  const [wfFilter, setWfFilter] = React.useState("");
  const [statusFilter, setStatusFilter] = React.useState("");
  const p = new URLSearchParams({ limit: "100" });
  if (wfFilter) p.set("workflow_id", wfFilter);
  if (statusFilter) p.set("status", statusFilter);
  const execs = useApi<Execution[]>(`/workflow-executions?${p}`);
  const templates = useApi<Template[]>(tab === "templates" ? "/workflows/templates" : null, [tab]);
  const [execId, setExecId] = React.useState<number | null>(null);
  const [runWf, setRunWf] = React.useState<Workflow | null>(null);

  const reloadRef = React.useRef(execs.reload);
  React.useEffect(() => { reloadRef.current = execs.reload; });
  const active = execs.data?.some((e) => ["queued", "running", "dispatched"].includes(e.status));
  React.useEffect(() => {
    if (!active) return;
    const t = setInterval(() => reloadRef.current(true), 2000);
    return () => clearInterval(t);
  }, [active]);

  const update = async (w: Workflow, body: Partial<Workflow>) => {
    try {
      await api(`/workflows/${w.id}`, { method: "PATCH", json: body });
      toast({ kind: "success", title: `${w.name} updated` });
      wfs.reload(true);
    } catch (e) { toast({ kind: "error", title: "Update failed", description: (e as Error).message }); }
  };

  const retry = async (e: Execution) => {
    try {
      const r = await api<{ execution_id: number }>(`/workflow-executions/${e.id}/retry`, { method: "POST" });
      toast({ kind: "info", title: `Retry started (run #${r.execution_id})` });
      execs.reload(true);
    } catch (err) { toast({ kind: "error", title: "Retry failed", description: (err as Error).message }); }
  };

  const eng = wfs.data?.engine;

  return (
    <>
      <PageHeader title="Automation Studio" description="Event-driven workflows connecting CRM, AI, WhatsApp, email and n8n." />

      {eng && (
        <div className={cn("mb-4 flex flex-wrap items-center gap-3 rounded-xl border px-4 py-3 text-sm", eng.n8n_configured ? "border-violet-200 bg-violet-50" : "border-amber-200 bg-amber-50")}>
          <Cpu className={cn("h-5 w-5", eng.n8n_configured ? "text-violet-600" : "text-amber-600")} />
          <div className="flex-1">
            <p className="font-medium">{eng.n8n_configured ? "Execution engine: n8n" : "Execution engine: local runner (simulation mode)"}</p>
            <p className="text-xs text-muted-foreground">
              {eng.n8n_configured
                ? `Workflows dispatch signed webhooks to n8n; n8n calls back step-by-step.${eng.shared_secret_set ? "" : " ⚠ N8N_SHARED_SECRET is not set — callbacks will be rejected."}`
                : "N8N_WEBHOOK_BASE_URL is not set, so workflows run in-process. CRM actions are real; outbound channels without credentials are recorded as simulated."}
            </p>
          </div>
        </div>
      )}

      <div className="mb-4"><Tabs value={tab} onChange={setTab} items={[{ value: "workflows", label: "Workflows" }, { value: "history", label: "Execution history" }, { value: "templates", label: "Templates & webhooks" }]} /></div>

      {tab === "workflows" && (wfs.error ? <ErrorState message={wfs.error} onRetry={() => wfs.reload()} /> : !wfs.data ? <Skeleton className="h-96 rounded-xl" /> : (
        <div className="grid gap-4 xl:grid-cols-2">
          {wfs.data.items.map((w) => {
            const total = Object.values(w.stats).reduce((a, b) => a + b, 0);
            return (
              <Card key={w.id} className={cn(!w.enabled && "opacity-70")}>
                <CardHeader>
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <CardTitle>{w.name}</CardTitle>
                      <EngineBadge engine={w.resolved_engine} />
                    </div>
                    <p className="mt-1 text-xs text-muted-foreground">{w.description}</p>
                  </div>
                  <Switch checked={w.enabled} disabled={!can("manager")} onChange={(v) => update(w, { enabled: v })} label={`Enable ${w.name}`} />
                </CardHeader>
                <CardContent>
                  <div className="flex flex-wrap items-center gap-1.5 text-xs">
                    <span className="flex items-center gap-1 rounded-md bg-navy px-2 py-1 font-medium text-white">
                      {w.trigger_type === "schedule" ? <CalendarClock className="h-3 w-3" /> : <Zap className="h-3 w-3" />}{w.trigger_event}
                    </span>
                    {w.steps.map((s) => (
                      <React.Fragment key={s.id}>
                        <ChevronRight className="h-3 w-3 text-slate-400" />
                        <span className="rounded-md border bg-slate-50 px-2 py-1">{s.name}</span>
                      </React.Fragment>
                    ))}
                  </div>
                  <div className="mt-4 flex flex-wrap items-center gap-3 border-t pt-3 text-xs">
                    <span className="flex items-center gap-1 text-emerald-700"><CheckCircle2 className="h-3.5 w-3.5" />{w.stats.succeeded ?? 0} succeeded</span>
                    <span className="flex items-center gap-1 text-red-700"><XCircle className="h-3.5 w-3.5" />{w.stats.failed ?? 0} failed</span>
                    <span className="text-muted-foreground">{total} runs · last {timeAgo(w.last_run_at)}</span>
                    <div className="ml-auto flex items-center gap-2">
                      {can("manager") && (
                        <Select className="h-8 w-auto text-xs" value={w.engine} onChange={(e) => update(w, { engine: e.target.value as Workflow["engine"] })} aria-label="Engine">
                          <option value="auto">Engine: auto</option><option value="n8n">Engine: n8n only</option><option value="local">Engine: local only</option>
                        </Select>
                      )}
                      <Button size="sm" variant="outline" onClick={() => { setWfFilter(String(w.id)); setTab("history"); }}>History</Button>
                      {can("agent") && <Button size="sm" disabled={!w.enabled} onClick={() => setRunWf(w)}><Play /> Run</Button>}
                    </div>
                  </div>
                </CardContent>
              </Card>
            );
          })}
        </div>
      ))}

      {tab === "history" && (
        <Card className="overflow-hidden">
          <div className="flex flex-wrap gap-2 border-b p-3">
            <Select className="w-auto" value={wfFilter} onChange={(e) => setWfFilter(e.target.value)} aria-label="Workflow"><option value="">All workflows</option>{wfs.data?.items.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}</Select>
            <Select className="w-auto" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} aria-label="Status"><option value="">All statuses</option>{["succeeded", "failed", "running", "dispatched", "queued"].map((s) => <option key={s} value={s}>{label(s)}</option>)}</Select>
            {active && <span className="self-center text-xs text-blue-700">Live — refreshing while runs are in progress…</span>}
          </div>
          {execs.error ? <div className="p-4"><ErrorState message={execs.error} /></div> : !execs.data ? <Skeleton className="m-4 h-64" /> : execs.data.length === 0 ? <div className="p-4"><EmptyState title="No executions" /></div> : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="bg-slate-50 text-left text-xs text-muted-foreground">
                  <tr>{["Run", "Workflow", "Status", "Steps", "Engine", "Trigger", "Started", "Duration", ""].map((h) => <th key={h} className="whitespace-nowrap px-4 py-2.5 font-medium">{h}</th>)}</tr>
                </thead>
                <tbody className="divide-y">
                  {execs.data.map((e) => (
                    <tr key={e.id} className="cursor-pointer hover:bg-slate-50" onClick={() => setExecId(e.id)}>
                      <td className="px-4 py-2.5 font-mono text-xs">#{e.id}{e.attempt > 1 && <span className="ml-1 text-muted-foreground">(try {e.attempt})</span>}</td>
                      <td className="px-4 py-2.5">{e.workflow}{e.is_demo && <Badge tone="amber" className="ml-2">Demo</Badge>}</td>
                      <td className="px-4 py-2.5"><StatusBadge status={e.status} /></td>
                      <td className="px-4 py-2.5">
                        <div className="flex gap-0.5">{e.step_summary.map((s, i) => (
                          <span key={i} title={`${s.name}: ${s.status}`} className={cn("h-2 w-5 rounded-sm",
                            s.status === "success" ? "bg-emerald-500" : s.status === "failed" ? "bg-red-500" : s.status === "simulated" ? "bg-amber-400" : s.status === "halted" ? "bg-amber-300" : "bg-slate-300")} />
                        ))}</div>
                      </td>
                      <td className="px-4 py-2.5"><EngineBadge engine={e.engine_used} /></td>
                      <td className="whitespace-nowrap px-4 py-2.5 text-xs">{label(e.triggered_by)}</td>
                      <td className="whitespace-nowrap px-4 py-2.5 text-xs text-muted-foreground">{fmtDateTime(e.created_at)}</td>
                      <td className="px-4 py-2.5 text-xs text-muted-foreground">{e.duration_ms != null ? `${e.duration_ms} ms` : "—"}</td>
                      <td className="px-4 py-2.5 text-right">
                        {e.status === "failed" && can("agent") && <Button size="sm" variant="outline" onClick={(ev) => { ev.stopPropagation(); retry(e); }}><RotateCcw /> Retry</Button>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p className="border-t px-4 py-2 text-[11px] text-muted-foreground">Step colours: green success · amber simulated/halted · red failed · grey skipped.</p>
            </div>
          )}
        </Card>
      )}

      {tab === "templates" && (
        <div className="grid gap-4 lg:grid-cols-3">
          <Card className="lg:col-span-2">
            <CardHeader><CardTitle>Workflow templates</CardTitle></CardHeader>
            <CardContent className="space-y-3">
              {templates.data?.map((t) => (
                <div key={t.key} className="rounded-lg border p-3">
                  <div className="flex items-center justify-between gap-2">
                    <p className="text-sm font-medium">{t.name}</p>
                    <code className="flex items-center gap-1 text-[11px] text-muted-foreground"><FileJson className="h-3 w-3" />{t.n8n_export}</code>
                  </div>
                  <p className="text-xs text-muted-foreground">{t.description}</p>
                  <p className="mt-1.5 flex flex-wrap items-center gap-1 text-[11px]"><Badge tone="navy">{t.trigger_event}</Badge>{t.steps.map((s) => <React.Fragment key={s.id}><ArrowRight className="h-3 w-3 text-slate-400" />{s.name}</React.Fragment>)}</p>
                </div>
              ))}
            </CardContent>
          </Card>
          <Card>
            <CardHeader><CardTitle className="flex items-center gap-2"><Webhook className="h-4 w-4" />n8n webhook configuration</CardTitle></CardHeader>
            <CardContent className="space-y-3 text-xs">
              <p className="text-muted-foreground">Import the JSON files from <code>n8n/workflows/</code> into n8n, then set these environment variables on the API:</p>
              <pre className="overflow-x-auto rounded-md bg-slate-950 p-3 text-[11px] text-slate-100">{`N8N_BASE_URL=http://n8n:5678
N8N_WEBHOOK_BASE_URL=http://n8n:5678/webhook
N8N_SHARED_SECRET=<random 32+ chars>
N8N_API_KEY=<optional, for health/listing>`}</pre>
              <p className="text-muted-foreground">Each workflow posts to <code>{"{N8N_WEBHOOK_BASE_URL}/{webhook path}"}</code>. Payloads are HMAC-SHA256 signed in <code>X-EstateFlow-Signature</code>; n8n signs its step and completion callbacks with the same secret.</p>
              <div className="space-y-1">
                {wfs.data?.items.map((w) => (
                  <div key={w.id} className="flex justify-between gap-2"><span>{w.name}</span><code className="text-muted-foreground">{w.n8n_webhook_path}</code></div>
                ))}
              </div>
              <p className="flex items-center gap-1.5">Status: {eng?.n8n_configured ? <Badge tone="green">configured</Badge> : <Badge tone="slate">not configured</Badge>}</p>
            </CardContent>
          </Card>
        </div>
      )}

      <RunModal wf={runWf} onClose={() => setRunWf(null)} onStarted={(id) => { setRunWf(null); setExecId(id); execs.reload(true); wfs.reload(true); }} />
      <ExecutionModal id={execId} onClose={() => { setExecId(null); execs.reload(true); wfs.reload(true); }} onRetried={(id) => { setExecId(id); execs.reload(true); }} />
    </>
  );
}

function RunModal(props: { wf: Workflow | null; onClose: () => void; onStarted: (id: number) => void }) {
  return props.wf ? <RunModalBody key={props.wf.id} {...props} /> : null;
}

function RunModalBody({ wf, onClose, onStarted }: { wf: Workflow | null; onClose: () => void; onStarted: (id: number) => void }) {
  const toast = useToast();
  const kind = wf?.entity_type;
  const leads = useApi<Paged<Lead>>(kind === "lead" ? "/leads?page_size=100&sort=newest" : null, [kind]);
  const props = useApi<Paged<Property>>(kind === "property" ? "/properties?page_size=100" : null, [kind]);
  const appts = useApi<Appointment[]>(kind === "appointment" ? "/appointments" : null, [kind]);
  const [entity, setEntity] = React.useState("");
  const [busy, setBusy] = React.useState(false);

  const options: { id: number; label: string }[] =
    kind === "lead" ? (leads.data?.items ?? []).map((l) => ({ id: l.id, label: `${l.name} — ${label(l.status)} · score ${l.score}${l.is_demo ? "" : " (recorded)"}` }))
      : kind === "property" ? (props.data?.items ?? []).map((p) => ({ id: p.id, label: `${p.reference} — ${p.title}` }))
        : kind === "appointment" ? (appts.data ?? []).filter((a) => ["requested", "confirmed"].includes(a.status)).map((a) => ({ id: a.id, label: `${a.customer_name} — ${a.property?.reference ?? ""} ${fmtDateTime(a.starts_at)}` }))
          : [];

  const run = async () => {
    if (!wf) return;
    setBusy(true);
    try {
      const r = await api<{ execution_id: number; engine_used: string }>(`/workflows/${wf.id}/run`, { method: "POST", json: { entity_id: entity ? Number(entity) : null } });
      toast({ kind: "info", title: `Run #${r.execution_id} started`, description: r.engine_used === "n8n" ? "Dispatched to n8n" : "Running on local runner" });
      onStarted(r.execution_id);
    } catch (e) { toast({ kind: "error", title: "Could not start", description: (e as Error).message }); }
    finally { setBusy(false); }
  };

  return (
    <Modal open={!!wf} onClose={onClose} title={`Run ${wf?.name ?? ""}`} description={kind ? `Choose the ${kind} to run this workflow against.` : "This workflow has no target record — it runs on workspace data."}
      footer={<><Button variant="outline" onClick={onClose}>Cancel</Button><Button onClick={run} loading={busy} disabled={!!kind && !entity}><Play /> Run now</Button></>}>
      {kind ? (
        <Field label={label(kind)}>
          <Select value={entity} onChange={(e) => setEntity(e.target.value)}>
            <option value="">Select…</option>
            {options.map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}
          </Select>
        </Field>
      ) : <p className="text-sm text-muted-foreground">Collects CRM statistics for the last 24 hours, generates a summary and distributes it to managers.</p>}
    </Modal>
  );
}
