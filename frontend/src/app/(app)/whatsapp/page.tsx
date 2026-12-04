"use client";

import * as React from "react";
import Link from "next/link";
import {
  AlertTriangle, Bot, Check, CheckCheck, Clock, FlaskConical, Hand, Info, MessageCircle, Radio, Send, ShieldCheck, User, X,
} from "lucide-react";
import { api, useApi, useQueryParam } from "@/lib/api";
import { cn, fmtTime, label, timeAgo } from "@/lib/utils";
import { Badge, Card, CardContent, CardHeader, CardTitle, EmptyState, Field, Input, Modal, Select, Tabs, Textarea } from "@/components/ui/primitives";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import { StatusBadge } from "@/components/shared";
import { useSession } from "@/components/session";

interface WaStatus { live_configured: boolean; mode: string; webhook_verify_configured: boolean; signature_verification: boolean; followup_template: string | null; api_version: string; webhook_url: string }
interface Conv {
  id: number; external_id: string; customer_name: string | null; lead_id: number | null;
  lead: { id: number; name: string; status: string; score: number } | null; status: string; handled_by: "ai" | "human"; mode: "live" | "simulation";
  is_demo: boolean; last_message_at: string | null; within_service_window: boolean; extracted: Record<string, unknown>;
  last_message: { body: string; sender: string; status: string } | null;
  messages?: { id: number; direction: string; sender: string; body: string; status: string; message_type: string; payload: Record<string, unknown>; error: string | null; external_id: string | null; created_at: string }[];
}

function DeliveryIcon({ status }: { status: string }) {
  if (status === "simulated") return <span className="inline-flex items-center gap-0.5 text-amber-600"><FlaskConical className="h-3 w-3" />simulated</span>;
  if (status === "failed") return <span className="inline-flex items-center gap-0.5 text-red-600"><AlertTriangle className="h-3 w-3" />failed</span>;
  if (status === "read") return <CheckCheck className="h-3.5 w-3.5 text-sky-500" aria-label="read" />;
  if (status === "delivered") return <CheckCheck className="h-3.5 w-3.5 text-slate-400" aria-label="delivered" />;
  if (status === "sent") return <Check className="h-3.5 w-3.5 text-slate-400" aria-label="sent" />;
  return <Clock className="h-3 w-3 text-slate-400" aria-label={status} />;
}

export default function WhatsAppPage() {
  const { can } = useSession();
  const toast = useToast();
  const status = useApi<WaStatus>("/whatsapp/status");
  const [filter, setFilter] = React.useState<"all" | "live" | "simulation" | "human">("all");
  const q = filter === "human" ? "?handled_by=human" : filter === "all" ? "" : `?mode=${filter}`;
  const list = useApi<{ items: Conv[]; outbound_status_counts: Record<string, number> }>(`/whatsapp/conversations${q}`);
  const urlConv = useQueryParam("c");
  const [picked, setSelected] = React.useState<number | null>(null);
  const selected = picked ?? (urlConv ? Number(urlConv) : null);
  const thread = useApi<Conv>(selected ? `/whatsapp/conversations/${selected}` : null, [selected]);
  const [reply, setReply] = React.useState("");
  const [sending, setSending] = React.useState(false);
  const [sim, setSim] = React.useState({ from_number: "+971505550199", name: "Hamdan Test", text: "Hi, do you have a 2 bedroom apartment in Downtown for sale under 3M?" });
  const [simBusy, setSimBusy] = React.useState(false);
  const [tplOpen, setTplOpen] = React.useState(false);
  const endRef = React.useRef<HTMLDivElement>(null);

  React.useEffect(() => { endRef.current?.scrollIntoView({ block: "end" }); }, [thread.data?.messages?.length]);
  // poll so live webhook traffic and delivery receipts appear
  const reloaders = React.useRef({ list: list.reload, thread: thread.reload });
  React.useEffect(() => { reloaders.current = { list: list.reload, thread: thread.reload }; });
  React.useEffect(() => {
    const t = setInterval(() => { reloaders.current.list(true); if (selected) reloaders.current.thread(true); }, 6000);
    return () => clearInterval(t);
  }, [selected]);

  const simulate = async () => {
    setSimBusy(true);
    try {
      const c = await api<Conv>("/whatsapp/simulate/inbound", { method: "POST", json: sim });
      setSelected(c.id);
      thread.setData(c);
      list.reload(true);
      setSim((s) => ({ ...s, text: "" }));
    } catch (e) { toast({ kind: "error", title: "Simulation failed", description: (e as Error).message }); }
    finally { setSimBusy(false); }
  };

  const sendReply = async () => {
    if (!selected || !reply.trim()) return;
    setSending(true);
    try {
      const r = await api<{ status: string; error: string | null }>(`/whatsapp/conversations/${selected}/messages`, { method: "POST", json: { body: reply } });
      if (r.status === "failed") toast({ kind: "error", title: "Not sent", description: r.error ?? undefined });
      else if (r.status === "simulated") toast({ kind: "warning", title: "Recorded as simulated", description: "Simulation conversation or WhatsApp not configured — nothing was sent to Meta." });
      else toast({ kind: "success", title: "Accepted by WhatsApp Cloud API", description: "Delivery status will update from webhooks." });
      setReply("");
      thread.reload(true);
    } catch (e) { toast({ kind: "error", title: "Send failed", description: (e as Error).message }); }
    finally { setSending(false); }
  };

  const setHandler = async (h: "ai" | "human") => {
    if (!selected) return;
    try {
      await api(`/whatsapp/conversations/${selected}/handoff`, { method: "POST", json: { handled_by: h } });
      toast({ kind: "success", title: h === "human" ? "You took over — AI paused" : "Conversation returned to AI" });
      thread.reload(true);
      list.reload(true);
    } catch (e) { toast({ kind: "error", title: "Failed", description: (e as Error).message }); }
  };

  const s = status.data;
  const c = thread.data;
  const counts = list.data?.outbound_status_counts ?? {};

  return (
    <>
      <div className="mb-4 flex flex-col gap-3 lg:flex-row lg:items-end lg:justify-between">
        <div>
          <h1 className="text-xl font-semibold">WhatsApp Automation</h1>
          <p className="mt-1 text-sm text-muted-foreground">Official WhatsApp Business Cloud API — AI replies, lead capture, human handoff and delivery tracking.</p>
        </div>
        {s && (
          <div className={cn("flex items-center gap-2 rounded-xl border px-3 py-2 text-xs", s.live_configured ? "border-emerald-200 bg-emerald-50" : "border-amber-200 bg-amber-50")}>
            {s.live_configured ? <Radio className="h-4 w-4 text-emerald-600" /> : <FlaskConical className="h-4 w-4 text-amber-600" />}
            <div>
              <p className="font-semibold">{s.live_configured ? "Live — Cloud API configured" : "Simulation mode — WhatsApp credentials not configured"}</p>
              <p className="text-muted-foreground">
                {s.live_configured ? `Graph API ${s.api_version} · signature check ${s.signature_verification ? "on" : "OFF"}` : "Simulated messages are never sent to Meta and never shown as delivered."}
                {" "}<Link href="/integrations" className="text-primary underline">Configure</Link>
              </p>
            </div>
          </div>
        )}
      </div>

      <div className="mb-3 flex flex-wrap gap-2 text-xs">
        {Object.entries(counts).map(([k, v]) => <span key={k} className="flex items-center gap-1 rounded-md border bg-white px-2 py-1"><StatusBadge status={k} />{v}</span>)}
        {Object.keys(counts).length > 0 && <span className="self-center text-muted-foreground">outbound message states</span>}
      </div>

      <div className="grid h-[calc(100vh-14rem)] min-h-[520px] gap-4 lg:grid-cols-[300px_1fr_320px]">
        <Card className="flex min-h-0 flex-col overflow-hidden">
          <div className="border-b p-2">
            <Tabs value={filter} onChange={setFilter} items={[{ value: "all", label: "All" }, { value: "live", label: "Live" }, { value: "simulation", label: "Simulated" }, { value: "human", label: "Agent" }]} />
          </div>
          <div className="flex-1 overflow-y-auto scrollbar-thin">
            {list.data?.items.length === 0 && <p className="p-4 text-xs text-muted-foreground">No conversations. Use the simulator to send a customer message.</p>}
            {list.data?.items.map((x) => (
              <button key={x.id} onClick={() => setSelected(x.id)} className={cn("w-full border-b px-3 py-2.5 text-left hover:bg-muted/60", selected === x.id && "bg-blue-50")}>
                <div className="flex items-center gap-1.5">
                  <span className="truncate text-sm font-medium">{x.customer_name ?? `+${x.external_id}`}</span>
                  {x.mode === "simulation" ? <Badge tone="amber">Sim</Badge> : <Badge tone="green">Live</Badge>}
                  {x.handled_by === "human" && <Badge tone="blue">Agent</Badge>}
                  <span className="ml-auto shrink-0 text-[10px] text-muted-foreground">{timeAgo(x.last_message_at)}</span>
                </div>
                <p className="mt-0.5 truncate text-xs text-muted-foreground">{x.last_message?.sender === "customer" ? "" : "You: "}{x.last_message?.body}</p>
              </button>
            ))}
          </div>
        </Card>

        <Card className="flex min-h-0 flex-col overflow-hidden">
          {!c ? <div className="flex flex-1 items-center justify-center p-6"><EmptyState icon={MessageCircle} title="Select a conversation" description="Or simulate an inbound customer message from the panel on the right." /></div> : (
            <>
              <div className="flex flex-wrap items-center gap-2 border-b px-4 py-2.5">
                <div className="min-w-0">
                  <p className="truncate text-sm font-semibold">{c.customer_name ?? "Unknown"} <span className="font-normal text-muted-foreground">+{c.external_id}</span></p>
                  <p className="text-[11px] text-muted-foreground">
                    {c.within_service_window ? "Inside 24h service window — free-form replies allowed" : "Outside 24h window — approved template required (live mode)"}
                  </p>
                </div>
                <div className="ml-auto flex items-center gap-2">
                  {c.lead && <Link href={`/leads/${c.lead.id}`} className="text-xs text-primary hover:underline">Lead · score {c.lead.score}</Link>}
                  {can("agent") && (c.handled_by === "ai"
                    ? <Button size="sm" variant="outline" onClick={() => setHandler("human")}><Hand /> Take over</Button>
                    : <Button size="sm" variant="outline" onClick={() => setHandler("ai")}><Bot /> Return to AI</Button>)}
                </div>
              </div>
              {c.handled_by === "human" && <div className="bg-blue-50 px-4 py-1.5 text-xs text-blue-800">Human handoff active — the AI will not auto-reply in this conversation.</div>}
              <div className="flex-1 space-y-2 overflow-y-auto bg-[#efeae2] px-4 py-4 scrollbar-thin">
                {c.messages?.map((m) => (
                  <div key={m.id} className={cn("flex", m.direction === "outbound" ? "justify-end" : "justify-start")}>
                    <div className={cn("max-w-[78%] rounded-lg px-3 py-1.5 text-sm shadow-sm", m.direction === "outbound" ? "bg-[#d9fdd3]" : "bg-white")}>
                      {m.direction === "outbound" && (
                        <p className="mb-0.5 flex items-center gap-1 text-[10px] font-medium text-slate-500">
                          {m.sender === "ai" ? <><Bot className="h-3 w-3" />AI assistant</> : m.sender === "agent" ? <><User className="h-3 w-3" />{String(m.payload?.agent ?? "Agent")}</> : <>Automation</>}
                          {m.message_type === "template" && <Badge tone="violet" className="ml-1">template</Badge>}
                        </p>
                      )}
                      <p className="whitespace-pre-wrap">{m.body}</p>
                      <div className="mt-0.5 flex items-center justify-end gap-1 text-[10px] text-slate-500">
                        {fmtTime(m.created_at)}
                        {m.direction === "outbound" && <DeliveryIcon status={m.status} />}
                      </div>
                      {m.error && <p className="mt-1 rounded bg-red-50 px-1.5 py-1 text-[11px] text-red-700">{m.error}</p>}
                    </div>
                  </div>
                ))}
                <div ref={endRef} />
              </div>
              {can("agent") && (
                <form className="flex gap-2 border-t bg-white p-3" onSubmit={(e) => { e.preventDefault(); sendReply(); }}>
                  <Input value={reply} onChange={(e) => setReply(e.target.value)} placeholder="Reply as agent…" maxLength={4096} aria-label="Reply" />
                  <Button type="button" variant="outline" onClick={() => setTplOpen(true)}>Template</Button>
                  <Button type="submit" loading={sending} disabled={!reply.trim()}><Send /></Button>
                </form>
              )}
            </>
          )}
        </Card>

        <div className="min-h-0 space-y-3 overflow-y-auto scrollbar-thin">
          <Card>
            <CardHeader className="pb-2"><CardTitle className="flex items-center gap-2"><FlaskConical className="h-4 w-4 text-amber-600" />Customer simulator</CardTitle></CardHeader>
            <CardContent className="space-y-2">
              <p className="text-[11px] text-muted-foreground">Runs the real inbound pipeline (intent → extraction → property search → reply → CRM → automations). Replies are stored as <b>simulated</b>.</p>
              <div className="grid grid-cols-2 gap-2">
                <Field label="From number"><Input value={sim.from_number} onChange={(e) => setSim({ ...sim, from_number: e.target.value })} /></Field>
                <Field label="Profile name"><Input value={sim.name} onChange={(e) => setSim({ ...sim, name: e.target.value })} /></Field>
              </div>
              <Textarea rows={3} value={sim.text} onChange={(e) => setSim({ ...sim, text: e.target.value })} placeholder="Customer message…" aria-label="Customer message" />
              <Button className="w-full" onClick={simulate} loading={simBusy} disabled={!can("agent") || !sim.text.trim()}><Send /> Send as customer</Button>
              <div className="flex flex-wrap gap-1">
                {["Can I view the first one?", "My email is hamdan@example.com", "I want to talk to a real agent"].map((t) => (
                  <button key={t} onClick={() => setSim({ ...sim, text: t })} className="rounded-md border px-2 py-1 text-[11px] hover:bg-muted">{t}</button>
                ))}
              </div>
            </CardContent>
          </Card>
          {c && Object.keys(c.extracted ?? {}).length > 0 && (
            <Card>
              <CardHeader className="pb-2"><CardTitle>AI-extracted requirements</CardTitle></CardHeader>
              <CardContent className="space-y-1 text-xs">
                {Object.entries(c.extracted).filter(([k]) => !["last_recommendations", "listing_type_inferred", "seed"].includes(k)).map(([k, v]) => (
                  <div key={k} className="flex justify-between gap-2"><span className="text-muted-foreground">{label(k)}</span><span className="text-right font-medium">{Array.isArray(v) ? v.join(", ") : String(v)}</span></div>
                ))}
              </CardContent>
            </Card>
          )}
          {s && (
            <Card>
              <CardHeader className="pb-2"><CardTitle className="flex items-center gap-2"><ShieldCheck className="h-4 w-4 text-emerald-600" />Compliance</CardTitle></CardHeader>
              <CardContent className="space-y-1.5 text-xs text-muted-foreground">
                <p className="flex gap-1.5"><Info className="mt-0.5 h-3 w-3 shrink-0" />Free-form messages only within 24h of the customer&apos;s last message; otherwise an approved template is required.</p>
                <p className="flex gap-1.5"><Info className="mt-0.5 h-3 w-3 shrink-0" />Automated follow-ups require recorded WhatsApp opt-in on the lead.</p>
                <p className="flex gap-1.5">{s.signature_verification ? <Check className="mt-0.5 h-3 w-3 shrink-0 text-emerald-600" /> : <X className="mt-0.5 h-3 w-3 shrink-0 text-red-600" />}Webhook signature (X-Hub-Signature-256) verification</p>
                <p className="break-all">Webhook URL: <code>{s.webhook_url}</code></p>
              </CardContent>
            </Card>
          )}
        </div>
      </div>
      <TemplateModal open={tplOpen} onClose={() => setTplOpen(false)} conversationId={selected} defaultName={s?.followup_template ?? ""} onSent={() => thread.reload(true)} />
    </>
  );
}

type TplProps = { open: boolean; onClose: () => void; conversationId: number | null; defaultName: string; onSent: () => void };

function TemplateModal(props: TplProps) {
  return props.open ? <TemplateBody {...props} /> : null;
}

function TemplateBody({ open, onClose, conversationId, defaultName, onSent }: TplProps) {
  const toast = useToast();
  const [f, setF] = React.useState({ template_name: defaultName, language: "en", params: "", preview_text: "" });
  const [busy, setBusy] = React.useState(false);
  const send = async () => {
    if (!conversationId) return;
    setBusy(true);
    try {
      const r = await api<{ status: string; error: string | null }>(`/whatsapp/conversations/${conversationId}/template`, {
        method: "POST", json: { template_name: f.template_name, language: f.language, body_params: f.params.split("|").map((x) => x.trim()).filter(Boolean), preview_text: f.preview_text },
      });
      toast({ kind: r.status === "failed" ? "error" : r.status === "simulated" ? "warning" : "success", title: `Template ${r.status}`, description: r.error ?? undefined });
      onSent();
      onClose();
    } catch (e) { toast({ kind: "error", title: "Template send failed", description: (e as Error).message }); }
    finally { setBusy(false); }
  };
  return (
    <Modal open={open} onClose={onClose} title="Send approved template" description="Template names must match a template approved in your WhatsApp Business Manager."
      footer={<><Button variant="outline" onClick={onClose}>Cancel</Button><Button onClick={send} loading={busy} disabled={!/^[a-z0-9_]+$/.test(f.template_name)}>Send template</Button></>}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Template name"><Input value={f.template_name} onChange={(e) => setF({ ...f, template_name: e.target.value })} placeholder="property_followup" /></Field>
        <Field label="Language code"><Select value={f.language} onChange={(e) => setF({ ...f, language: e.target.value })}><option value="en">en</option><option value="en_US">en_US</option><option value="ar">ar</option></Select></Field>
        <Field label="Body parameters (separate with |)" className="sm:col-span-2"><Input value={f.params} onChange={(e) => setF({ ...f, params: e.target.value })} placeholder="Sarah | Dubai Marina" /></Field>
        <Field label="Preview text stored in the conversation" className="sm:col-span-2"><Textarea rows={2} value={f.preview_text} onChange={(e) => setF({ ...f, preview_text: e.target.value })} /></Field>
      </div>
    </Modal>
  );
}
