"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Copy, Download, KanbanSquare, List, Plus, Search, Upload } from "lucide-react";
import { api, download, useApi } from "@/lib/api";
import type { Lead, Paged } from "@/lib/types";
import { cn, fmtAED, label, timeAgo } from "@/lib/utils";
import { Badge, Card, EmptyState, ErrorState, Input, Modal, PageHeader, Select, Skeleton, Tabs } from "@/components/ui/primitives";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import { ScoreBar, StatusBadge } from "@/components/shared";
import { LEAD_SOURCES, LEAD_STATUSES, LeadFormModal, useAgents } from "@/components/lead-form";
import { useSession } from "@/components/session";

type Column = { status: string; count: number; pipeline_value: number; leads: Lead[] };

function useDebounced<T>(v: T, ms = 300) {
  const [d, setD] = React.useState(v);
  React.useEffect(() => { const t = setTimeout(() => setD(v), ms); return () => clearTimeout(t); }, [v, ms]);
  return d;
}

export default function LeadsPage() {
  const { can } = useSession();
  const toast = useToast();
  const router = useRouter();
  const agents = useAgents();
  const [view, setView] = React.useState<"table" | "kanban">("table");
  const [q, setQ] = React.useState("");
  const [status, setStatus] = React.useState("");
  const [source, setSource] = React.useState("");
  const [agent, setAgent] = React.useState("");
  const [sort, setSort] = React.useState("newest");
  const [page, setPage] = React.useState(1);
  const dq = useDebounced(q);
  const [formOpen, setFormOpen] = React.useState(false);
  const [importOpen, setImportOpen] = React.useState(false);
  const [dupOpen, setDupOpen] = React.useState(false);

  const params = new URLSearchParams({ sort, page: String(page), page_size: "25" });
  if (dq) params.set("q", dq);
  if (status) params.set("status", status);
  if (source) params.set("source", source);
  if (agent) params.set("agent_id", agent);
  const list = useApi<Paged<Lead>>(view === "table" ? `/leads?${params}` : null);
  const kp = new URLSearchParams();
  if (dq) kp.set("q", dq);
  if (agent) kp.set("agent_id", agent);
  const board = useApi<Column[]>(view === "kanban" ? `/leads/pipeline?${kp}` : null);

  const exportCsv = async () => {
    const p = new URLSearchParams();
    if (dq) p.set("q", dq);
    if (status) p.set("status", status);
    if (source) p.set("source", source);
    try { await download(`/leads/export.csv?${p}`, "estateflow-leads.csv"); } catch (e) { toast({ kind: "error", title: (e as Error).message }); }
  };

  const reload = () => (view === "table" ? list.reload(true) : board.reload(true));

  return (
    <>
      <PageHeader title="Lead Management" description="CRM pipeline with automatic scoring, duplicate detection and AI summaries."
        actions={<>
          <Button variant="outline" size="sm" onClick={() => setDupOpen(true)}><Copy /> Duplicates</Button>
          {can("agent") && <Button variant="outline" size="sm" onClick={() => setImportOpen(true)}><Upload /> Import CSV</Button>}
          <Button variant="outline" size="sm" onClick={exportCsv}><Download /> Export CSV</Button>
          {can("agent") && <Button size="sm" onClick={() => setFormOpen(true)}><Plus /> New lead</Button>}
        </>} />

      <div className="mb-4 flex flex-wrap items-center gap-2">
        <Tabs value={view} onChange={setView} items={[{ value: "table", label: <><List className="h-3.5 w-3.5" />Table</> }, { value: "kanban", label: <><KanbanSquare className="h-3.5 w-3.5" />Pipeline</> }]} />
        <div className="relative w-full sm:w-64">
          <Search className="absolute left-2.5 top-2.5 h-4 w-4 text-slate-400" />
          <Input className="pl-8" placeholder="Search name, email, phone, area…" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} aria-label="Search leads" />
        </div>
        {view === "table" && (
          <>
            <Select className="w-auto" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }} aria-label="Status"><option value="">All statuses</option>{LEAD_STATUSES.map((s) => <option key={s} value={s}>{label(s)}</option>)}</Select>
            <Select className="w-auto" value={source} onChange={(e) => { setSource(e.target.value); setPage(1); }} aria-label="Source"><option value="">All sources</option>{LEAD_SOURCES.map((s) => <option key={s} value={s}>{label(s)}</option>)}</Select>
          </>
        )}
        <Select className="w-auto" value={agent} onChange={(e) => { setAgent(e.target.value); setPage(1); }} aria-label="Agent"><option value="">All agents</option>{agents.data?.filter((a) => a.role !== "viewer").map((a) => <option key={a.id} value={a.id}>{a.full_name}</option>)}</Select>
        {view === "table" && (
          <Select className="w-auto" value={sort} onChange={(e) => { setSort(e.target.value); setPage(1); }} aria-label="Sort">
            <option value="newest">Newest</option><option value="score">Highest score</option><option value="follow_up">Next follow-up</option><option value="budget">Highest budget</option><option value="name">Name</option>
          </Select>
        )}
      </div>

      {view === "table" ? <LeadTable state={list} page={page} setPage={setPage} onOpen={(id) => router.push(`/leads/${id}`)} /> :
        <Kanban state={board} canEdit={can("agent")} onMoved={() => board.reload(true)} />}

      <LeadFormModal open={formOpen} onClose={() => setFormOpen(false)} onSaved={(l) => { reload(); router.push(`/leads/${l.id}`); }} />
      <ImportModal open={importOpen} onClose={() => setImportOpen(false)} onDone={reload} />
      <DuplicatesModal open={dupOpen} onClose={() => setDupOpen(false)} canMerge={can("manager")} onMerged={reload} />
    </>
  );
}

function LeadTable({ state, page, setPage, onOpen }: { state: ReturnType<typeof useApi<Paged<Lead>>>; page: number; setPage: (n: number) => void; onOpen: (id: number) => void }) {
  if (state.error) return <ErrorState message={state.error} onRetry={() => state.reload()} />;
  if (state.loading && !state.data) return <Skeleton className="h-96 rounded-xl" />;
  const d = state.data!;
  if (d.items.length === 0) return <EmptyState title="No leads match these filters" description="Try clearing filters, or create a lead." />;
  const pages = Math.ceil(d.total / d.page_size);
  return (
    <Card className="overflow-hidden">
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="bg-slate-50 text-left text-xs text-muted-foreground">
            <tr>{["Lead", "Requirement", "Budget", "Source", "Status", "Score", "Agent", "Follow-up"].map((h) => <th key={h} className="whitespace-nowrap px-4 py-2.5 font-medium">{h}</th>)}</tr>
          </thead>
          <tbody className="divide-y">
            {d.items.map((l) => {
              const overdue = l.next_follow_up_at && new Date(l.next_follow_up_at) < new Date() && !["converted", "lost"].includes(l.status);
              return (
                <tr key={l.id} onClick={() => onOpen(l.id)} className="cursor-pointer hover:bg-slate-50">
                  <td className="px-4 py-2.5">
                    <Link href={`/leads/${l.id}`} className="font-medium hover:text-primary" onClick={(e) => e.stopPropagation()}>{l.name}</Link>
                    <p className="text-xs text-muted-foreground">{l.email ?? l.phone ?? "—"}</p>
                  </td>
                  <td className="max-w-56 px-4 py-2.5"><p className="truncate text-xs">{l.requirements ?? l.preferred_location ?? "—"}</p></td>
                  <td className="whitespace-nowrap px-4 py-2.5 text-xs">{fmtAED(l.budget_max, l.listing_type === "rent")}</td>
                  <td className="whitespace-nowrap px-4 py-2.5 text-xs">{label(l.source)}</td>
                  <td className="px-4 py-2.5"><StatusBadge status={l.status} /></td>
                  <td className="px-4 py-2.5"><ScoreBar score={l.score} /></td>
                  <td className="whitespace-nowrap px-4 py-2.5 text-xs">{l.assigned_agent?.full_name ?? <span className="text-muted-foreground">Unassigned</span>}</td>
                  <td className={cn("whitespace-nowrap px-4 py-2.5 text-xs", overdue ? "font-medium text-red-700" : "text-muted-foreground")}>
                    {l.next_follow_up_at ? (overdue ? `Overdue ${timeAgo(l.next_follow_up_at)}` : timeAgo(l.next_follow_up_at)) : "—"}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <div className="flex items-center justify-between border-t px-4 py-2.5 text-xs text-muted-foreground">
        <span>{d.total} leads</span>
        <div className="flex items-center gap-2">
          <Button size="sm" variant="outline" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button>
          <span>Page {page} of {pages}</span>
          <Button size="sm" variant="outline" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</Button>
        </div>
      </div>
    </Card>
  );
}

function Kanban({ state, canEdit, onMoved }: { state: ReturnType<typeof useApi<Column[]>>; canEdit: boolean; onMoved: () => void }) {
  const toast = useToast();
  const [over, setOver] = React.useState<string | null>(null);
  if (state.error) return <ErrorState message={state.error} onRetry={() => state.reload()} />;
  if (state.loading && !state.data) return <Skeleton className="h-96 rounded-xl" />;

  const drop = async (e: React.DragEvent, status: string) => {
    e.preventDefault();
    setOver(null);
    const id = Number(e.dataTransfer.getData("text/lead"));
    const from = e.dataTransfer.getData("text/status");
    if (!id || from === status) return;
    // optimistic move
    state.setData((cols) => {
      if (!cols) return cols;
      const lead = cols.flatMap((c) => c.leads).find((l) => l.id === id);
      if (!lead) return cols;
      return cols.map((c) => c.status === from ? { ...c, count: c.count - 1, leads: c.leads.filter((l) => l.id !== id) }
        : c.status === status ? { ...c, count: c.count + 1, leads: [{ ...lead, status }, ...c.leads] } : c);
    });
    try {
      await api(`/leads/${id}`, { method: "PATCH", json: { status } });
      toast({ kind: "success", title: `Moved to ${label(status)}` });
    } catch (err) {
      toast({ kind: "error", title: "Could not move lead", description: (err as Error).message });
    }
    onMoved();
  };

  return (
    <div className="flex gap-3 overflow-x-auto pb-4 scrollbar-thin">
      {state.data!.map((c) => (
        <div key={c.status}
          onDragOver={(e) => { if (canEdit) { e.preventDefault(); setOver(c.status); } }}
          onDragLeave={() => setOver(null)}
          onDrop={(e) => drop(e, c.status)}
          className={cn("flex w-64 shrink-0 flex-col rounded-xl bg-slate-100/80 p-2", over === c.status && "ring-2 ring-blue-400")}>
          <div className="flex items-center justify-between px-1.5 pb-2 pt-1">
            <div className="flex items-center gap-2"><StatusBadge status={c.status} /><span className="text-xs text-muted-foreground">{c.count}</span></div>
            <span className="text-[11px] text-muted-foreground" title="Sum of max budgets">{fmtAED(c.pipeline_value)}</span>
          </div>
          <div className="max-h-[65vh] space-y-2 overflow-y-auto scrollbar-thin">
            {c.leads.map((l) => (
              <Link key={l.id} href={`/leads/${l.id}`} draggable={canEdit}
                onDragStart={(e) => { e.dataTransfer.setData("text/lead", String(l.id)); e.dataTransfer.setData("text/status", c.status); }}
                className="block rounded-lg border bg-white p-3 shadow-sm hover:border-blue-300">
                <div className="flex items-start justify-between gap-2">
                  <p className="truncate text-sm font-medium">{l.name}</p>
                  {l.is_demo && <Badge tone="amber" className="text-[9px]">Demo</Badge>}
                </div>
                <p className="mt-0.5 truncate text-xs text-muted-foreground">{l.requirements ?? l.preferred_location ?? "No requirements yet"}</p>
                <div className="mt-2 flex items-center justify-between">
                  <ScoreBar score={l.score} />
                  <span className="text-[11px] text-muted-foreground">{l.assigned_agent?.full_name.split(" ")[0] ?? "—"}</span>
                </div>
              </Link>
            ))}
            {c.leads.length === 0 && <p className="px-2 py-6 text-center text-xs text-muted-foreground">Drop leads here</p>}
          </div>
        </div>
      ))}
    </div>
  );
}

function ImportModal(props: { open: boolean; onClose: () => void; onDone: () => void }) {
  return props.open ? <ImportBody {...props} /> : null;
}

function ImportBody({ open, onClose, onDone }: { open: boolean; onClose: () => void; onDone: () => void }) {
  const [file, setFile] = React.useState<File | null>(null);
  const [busy, setBusy] = React.useState(false);
  const [result, setResult] = React.useState<{ created: number; duplicates_skipped: { row: number; name: string }[]; errors: { row: number; error: string }[] } | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const upload = async () => {
    if (!file) return;
    setBusy(true);
    setError(null);
    const fd = new FormData();
    fd.append("file", file);
    try {
      const r = await api<typeof result>("/leads/import", { method: "POST", body: fd });
      setResult(r);
      onDone();
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <Modal open={open} onClose={onClose} title="Import leads from CSV"
      description="UTF-8 CSV with a header row. Columns: name (required), email, phone, whatsapp_number, budget_min, budget_max, preferred_location, property_type, bedrooms, listing_type, requirements, source, status, whatsapp_opt_in, email_opt_in."
      footer={<><Button variant="outline" onClick={onClose}>Close</Button><Button onClick={upload} loading={busy} disabled={!file || !!result}>Import</Button></>}>
      <input type="file" accept=".csv,text/csv" onChange={(e) => setFile(e.target.files?.[0] ?? null)} className="text-sm" aria-label="CSV file" />
      {error && <p className="mt-3 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}
      {result && (
        <div className="mt-4 space-y-2 text-sm">
          <p className="font-medium text-emerald-700">{result.created} lead(s) imported and scored.</p>
          {result.duplicates_skipped.length > 0 && <p className="text-amber-800">{result.duplicates_skipped.length} skipped as duplicates (rows {result.duplicates_skipped.map((d) => d.row).join(", ")}).</p>}
          {result.errors.length > 0 && (
            <div className="rounded-lg bg-red-50 p-2 text-xs text-red-800">
              {result.errors.map((e) => <p key={e.row}>Row {e.row}: {e.error}</p>)}
            </div>
          )}
        </div>
      )}
    </Modal>
  );
}

function DuplicatesModal({ open, onClose, canMerge, onMerged }: { open: boolean; onClose: () => void; canMerge: boolean; onMerged: () => void }) {
  const groups = useApi<Lead[][]>(open ? "/leads/duplicates" : null, [open]);
  const toast = useToast();
  const merge = async (keep: Lead, drop: Lead) => {
    try {
      await api(`/leads/${keep.id}/merge/${drop.id}`, { method: "POST" });
      toast({ kind: "success", title: `Merged ${drop.name} into ${keep.name}` });
      groups.reload(true);
      onMerged();
    } catch (e) { toast({ kind: "error", title: "Merge failed", description: (e as Error).message }); }
  };
  return (
    <Modal open={open} onClose={onClose} size="lg" title="Duplicate detection" description="Leads sharing an email address or phone number (last 9 digits).">
      {groups.loading ? <Skeleton className="h-24" /> : groups.data?.length === 0 ? <EmptyState title="No duplicates found" /> : (
        <div className="space-y-3">
          {groups.data?.map((g, i) => (
            <div key={i} className="rounded-lg border p-3">
              {g.map((l, j) => (
                <div key={l.id} className="flex items-center gap-3 py-1 text-sm">
                  <Link href={`/leads/${l.id}`} className="font-medium hover:text-primary">{l.name}</Link>
                  <span className="text-xs text-muted-foreground">{l.email ?? "—"} · {l.phone ?? "—"}</span>
                  <StatusBadge status={l.status} />
                  {canMerge && j > 0 && <Button size="sm" variant="outline" className="ml-auto" onClick={() => merge(g[0], l)}>Merge into {g[0].name.split(" ")[0]}</Button>}
                </div>
              ))}
            </div>
          ))}
        </div>
      )}
    </Modal>
  );
}
