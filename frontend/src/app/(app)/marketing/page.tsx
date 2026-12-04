"use client";

import * as React from "react";
import Link from "next/link";
import { Check, Copy, Info, Pencil, Sparkles, Trash2, Workflow as WfIcon, X } from "lucide-react";
import { api, useApi, useQueryParam } from "@/lib/api";
import type { Content, Paged, Property } from "@/lib/types";
import { cn, fmtDateTime, label } from "@/lib/utils";
import { Badge, Card, CardContent, CardHeader, CardTitle, EmptyState, ErrorState, Field, Modal, PageHeader, Select, Skeleton, Tabs, Textarea } from "@/components/ui/primitives";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import { StatusBadge } from "@/components/shared";
import { useSession } from "@/components/session";

interface Options { content_types: { key: string; platform: string; label: string }[]; tones: string[]; languages: { code: string; label: string }[]; publishing: string }

export default function MarketingPage() {
  const { can } = useSession();
  const toast = useToast();
  const opts = useApi<Options>("/marketing/options");
  const props = useApi<Paged<Property>>("/properties?page_size=100&sort=newest");
  const [f, setF] = React.useState({ property_id: "", content_type: "instagram_caption", tone: "luxury", language: "en" });
  const [busy, setBusy] = React.useState(false);
  const [latest, setLatest] = React.useState<Content | null>(null);
  const [tab, setTab] = React.useState<"draft" | "approved" | "rejected" | "all">("draft");
  const lib = useApi<Content[]>(`/marketing/content${tab === "all" ? "" : `?status=${tab}`}`);
  const [editing, setEditing] = React.useState<Content | null>(null);

  const urlProperty = useQueryParam("property");
  // Explicit choice > ?property= deep link > first listing.
  const propertyId = f.property_id || urlProperty || (props.data?.items[0] ? String(props.data.items[0].id) : "");

  const generate = async () => {
    setBusy(true);
    try {
      const c = await api<Content>("/marketing/generate", { method: "POST", json: { ...f, property_id: Number(propertyId) } });
      setLatest(c);
      toast({ kind: "success", title: "Draft saved", description: "Awaiting manager approval in the library." });
      lib.reload(true);
    } catch (e) { toast({ kind: "error", title: "Generation failed", description: (e as Error).message }); }
    finally { setBusy(false); }
  };

  const review = async (c: Content, decision: "approved" | "rejected" | "draft") => {
    try {
      const r = await api<Content>(`/marketing/content/${c.id}/review`, { method: "POST", json: { decision } });
      toast({ kind: "success", title: `Content ${label(decision)}` });
      if (latest?.id === c.id) setLatest(r);
      lib.reload(true);
    } catch (e) { toast({ kind: "error", title: "Review failed", description: (e as Error).message }); }
  };

  const remove = async (c: Content) => {
    if (!confirm("Delete this content?")) return;
    try { await api(`/marketing/content/${c.id}`, { method: "DELETE" }); if (latest?.id === c.id) setLatest(null); lib.reload(true); }
    catch (e) { toast({ kind: "error", title: "Delete failed", description: (e as Error).message }); }
  };

  const copy = async (c: Content) => {
    const tags = c.details.hashtags?.length ? `\n\n${c.details.hashtags.join(" ")}` : "";
    await navigator.clipboard.writeText(c.body + tags);
    toast({ kind: "success", title: "Copied to clipboard" });
  };

  const prop = props.data?.items.find((p) => String(p.id) === propertyId);

  return (
    <>
      <PageHeader title="AI Marketing Studio" description="Listing-grounded copy for every channel, in English and Arabic, with an approval workflow." />
      {opts.data && (
        <p className="-mt-3 mb-5 flex items-center gap-1.5 text-xs text-muted-foreground"><Info className="h-3.5 w-3.5" />{opts.data.publishing}</p>
      )}
      <div className="grid gap-4 lg:grid-cols-[360px_1fr]">
        <Card className="h-fit">
          <CardHeader><CardTitle className="flex items-center gap-2"><Sparkles className="h-4 w-4 text-violet-600" />Generate content</CardTitle></CardHeader>
          <CardContent className="space-y-3">
            <Field label="Property">
              <Select value={propertyId} onChange={(e) => setF({ ...f, property_id: e.target.value })}>
                {props.data?.items.map((p) => <option key={p.id} value={p.id}>{p.reference} — {p.title}</option>)}
              </Select>
            </Field>
            {prop && <p className="-mt-1 text-[11px] text-muted-foreground">{prop.location} · {label(prop.status)} · {prop.amenities.slice(0, 3).join(", ")}</p>}
            <Field label="Content type">
              <Select value={f.content_type} onChange={(e) => setF({ ...f, content_type: e.target.value })}>
                {opts.data?.content_types.map((c) => <option key={c.key} value={c.key}>{c.label} ({label(c.platform)})</option>)}
              </Select>
            </Field>
            <div className="grid grid-cols-2 gap-2">
              <Field label="Tone"><Select value={f.tone} onChange={(e) => setF({ ...f, tone: e.target.value })}>{opts.data?.tones.map((t) => <option key={t} value={t}>{label(t)}</option>)}</Select></Field>
              <Field label="Language"><Select value={f.language} onChange={(e) => setF({ ...f, language: e.target.value })}>{opts.data?.languages.map((l) => <option key={l.code} value={l.code}>{l.label}</option>)}</Select></Field>
            </div>
            <Button className="w-full" onClick={generate} loading={busy} disabled={!can("agent") || !propertyId}><Sparkles /> Generate draft</Button>
            {latest && (
              <div className="rounded-lg border bg-slate-50 p-3">
                <div className="mb-2 flex items-center justify-between gap-2"><p className="truncate text-xs font-semibold">{latest.title}</p><StatusBadge status={latest.status} /></div>
                <p dir={latest.language === "ar" ? "rtl" : "ltr"} className="whitespace-pre-wrap text-sm">{latest.body}</p>
                {latest.details.hashtags && latest.details.hashtags.length > 0 && <p className="mt-2 text-xs text-blue-700">{latest.details.hashtags.join(" ")}</p>}
                <div className="mt-3 flex gap-2">
                  <Button size="sm" variant="outline" onClick={() => copy(latest)}><Copy /> Copy</Button>
                  {can("manager") && latest.status === "draft" && <Button size="sm" variant="success" onClick={() => review(latest, "approved")}><Check /> Approve</Button>}
                </div>
                <p className="mt-2 text-[10px] text-muted-foreground">{latest.provider === "mock" ? "Deterministic demo template (no AI credentials configured)" : `Generated by ${latest.provider}`}</p>
              </div>
            )}
          </CardContent>
        </Card>

        <div>
          <div className="mb-3 flex items-center justify-between">
            <Tabs value={tab} onChange={setTab} items={[{ value: "draft", label: "Awaiting review" }, { value: "approved", label: "Approved" }, { value: "rejected", label: "Rejected" }, { value: "all", label: "All" }]} />
          </div>
          {lib.error ? <ErrorState message={lib.error} onRetry={() => lib.reload()} /> : !lib.data ? <Skeleton className="h-96 rounded-xl" /> : lib.data.length === 0 ? (
            <EmptyState title="Nothing here yet" description="Generate content, or add a listing — the Marketing Content Automation drafts copy for every new property." />
          ) : (
            <div className="grid gap-3 xl:grid-cols-2">
              {lib.data.map((c) => (
                <Card key={c.id} className="flex flex-col p-4">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <Badge tone="navy">{label(c.content_type)}</Badge>
                    <Badge>{label(c.tone)}</Badge>
                    <Badge>{c.language.toUpperCase()}</Badge>
                    {c.workflow_execution_id && <Badge tone="cyan"><WfIcon className="h-3 w-3" />automation</Badge>}
                    {c.is_demo && <Badge tone="amber">Demo</Badge>}
                    <StatusBadge status={c.status} className="ml-auto" />
                  </div>
                  <p className="mt-2 text-sm font-medium">{c.title}</p>
                  {c.property && <Link href={`/properties/${c.property.id}`} className="text-[11px] text-primary hover:underline">{c.property.reference} · {c.property.location}</Link>}
                  <p dir={c.language === "ar" ? "rtl" : "ltr"} className={cn("mt-2 line-clamp-6 whitespace-pre-wrap text-xs text-slate-700")}>{c.body}</p>
                  {c.details.hashtags && c.details.hashtags.length > 0 && <p className="mt-1 truncate text-[11px] text-blue-700">{c.details.hashtags.join(" ")}</p>}
                  <div className="mt-auto flex flex-wrap items-center gap-1.5 pt-3">
                    <span className="text-[11px] text-muted-foreground">{fmtDateTime(c.created_at)}</span>
                    <div className="ml-auto flex gap-1.5">
                      <Button size="icon" variant="ghost" onClick={() => copy(c)} aria-label="Copy" title="Copy"><Copy /></Button>
                      {can("agent") && c.status !== "approved" && <Button size="icon" variant="ghost" onClick={() => setEditing(c)} aria-label="Edit" title="Edit"><Pencil /></Button>}
                      {can("agent") && <Button size="icon" variant="ghost" onClick={() => remove(c)} aria-label="Delete" title="Delete"><Trash2 /></Button>}
                      {can("manager") && c.status === "draft" && <>
                        <Button size="sm" variant="outline" onClick={() => review(c, "rejected")}><X /> Reject</Button>
                        <Button size="sm" variant="success" onClick={() => review(c, "approved")}><Check /> Approve</Button>
                      </>}
                      {can("manager") && c.status !== "draft" && <Button size="sm" variant="outline" onClick={() => review(c, "draft")}>Back to draft</Button>}
                    </div>
                  </div>
                </Card>
              ))}
            </div>
          )}
        </div>
      </div>
      <EditContent c={editing} onClose={() => setEditing(null)} onSaved={() => lib.reload(true)} />
    </>
  );
}

function EditContent(props: { c: Content | null; onClose: () => void; onSaved: () => void }) {
  return props.c ? <EditContentBody key={props.c.id} {...props} /> : null;
}

function EditContentBody({ c, onClose, onSaved }: { c: Content | null; onClose: () => void; onSaved: () => void }) {
  const toast = useToast();
  const [body, setBody] = React.useState(c?.body ?? "");
  const [busy, setBusy] = React.useState(false);
  const save = async () => {
    if (!c) return;
    setBusy(true);
    try { await api(`/marketing/content/${c.id}`, { method: "PATCH", json: { body } }); toast({ kind: "success", title: "Saved" }); onSaved(); onClose(); }
    catch (e) { toast({ kind: "error", title: "Save failed", description: (e as Error).message }); }
    finally { setBusy(false); }
  };
  return (
    <Modal open={!!c} onClose={onClose} size="lg" title="Edit draft" footer={<><Button variant="outline" onClick={onClose}>Cancel</Button><Button onClick={save} loading={busy}>Save</Button></>}>
      <Textarea dir={c?.language === "ar" ? "rtl" : "ltr"} rows={12} value={body} onChange={(e) => setBody(e.target.value)} aria-label="Content body" />
    </Modal>
  );
}
